"""系統設定 → 教學影片（只有系統管理員；與其他分頁共用 settings blueprint 的權限閘門）。

上傳 mp4 與字幕、章節（WebVTT），設定標題、說明、對象角色、錄製時的系統版本與順序；可以改設定、換字幕、刪除。
檔案存在 instance/tutorials/（完整備份會包含）；每一項變更都記稽核紀錄。
"""

from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from . import db
from . import tutorials as tu
from .models import TutorialVideo
from .settings_views import _audit, bp


def _form_meta(video=None):
    """表單的標題、說明、對象、錄製版本；不合格時丟 UploadError。"""
    title = (request.form.get("title") or "").strip()[:tu.MAX_TITLE]
    if not title:
        raise tu.UploadError("請填寫標題。")
    audience = tu.parse_audience(request.form.getlist("audience"))
    if not audience:
        raise tu.UploadError("至少要勾選一種對象角色。")
    version = (request.form.get("recorded_version") or "").strip().lstrip("v")
    if version and not tu.version_tuple(version):
        raise tu.UploadError("錄製版本請填 X.Y.Z（例如 5.9.0），或留白。")
    return title, (request.form.get("description") or "").strip()[:tu.MAX_DESC], ",".join(audience), version


@bp.route("/tutorials")
def tutorials():
    from .backup import semver

    current = semver()
    videos = TutorialVideo.query.order_by(TutorialVideo.order, TutorialVideo.id).all()
    return render_template("admin_tutorials.html", tab="tutorials", videos=videos, audiences=tu.AUDIENCES,
                           audience_text=tu.audience_text, clock=tu.clock, current=current,
                           stale={v.id for v in videos if tu.stale(v, current)},
                           limit_mb=_limit_mb())


def _limit_mb():
    from .sysconf import UPLOAD_CEILING_MB

    return UPLOAD_CEILING_MB


@bp.route("/tutorials/upload", methods=["POST"])
def tutorial_upload():
    saved = []
    try:
        title, desc, audience, version = _form_meta()
        subs = tu.read_vtt(request.files.get("subs"), "字幕")
        chap = tu.read_vtt(request.files.get("chapters"), "章節")
        name, size, sha, duration = tu.save_video(request.files.get("video"))
        saved.append(name)
        subs_name = tu.save_vtt(subs) if subs else None
        chap_name = tu.save_vtt(chap) if chap else None
        saved += [n for n in (subs_name, chap_name) if n]
    except (tu.UploadError, OSError) as e:
        for n in saved:
            tu._remove(n)
        flash(str(e) if isinstance(e, tu.UploadError) else f"存檔失敗：{e}", "error")
        return redirect(url_for("settings.tutorials"))
    last = db.session.query(db.func.max(TutorialVideo.order)).scalar() or 0
    v = TutorialVideo(title=title, description=desc, audience=audience, video_file=name, subs_file=subs_name,
                      chapters_file=chap_name, original_name=(request.files["video"].filename or "")[:256], size=size,
                      sha256=sha, duration=duration, recorded_version=version, order=last + 10,
                      uploaded_by_id=current_user.id)
    try:
        db.session.add(v)
        db.session.flush()
        _audit("tutorial_upload", f"教學影片 #{v.id}",
               f"{title}（{tu.audience_text(v)}；{size / 1048576:.1f} MB；{'有' if subs_name else '沒有'}字幕、"
               f"{'有' if chap_name else '沒有'}章節；錄製版本 {version or '未填'}）")
        db.session.commit()
    except Exception:
        db.session.rollback()
        for n in saved:  # 資料庫寫入失敗：剛存的檔案不留下（否則每份備份都會帶著）
            tu._remove(n)
        raise
    tu.mark_seen(current_user)  # 上傳的人不需要「先看教學影片」的提示
    flash(f"已上傳「{title}」。", "success")
    return redirect(url_for("settings.tutorials"))


@bp.route("/tutorials/<int:vid>/edit", methods=["POST"])
def tutorial_edit(vid):
    v = db.session.get(TutorialVideo, vid) or abort(404)
    new_files, old_files = [], []
    try:
        title, desc, audience, version = _form_meta(v)
        subs = tu.read_vtt(request.files.get("subs"), "字幕")
        chap = tu.read_vtt(request.files.get("chapters"), "章節")
        changes = []
        for attr, value, label in (("title", title, "標題"), ("description", desc, "說明"),
                                   ("audience", audience, "對象"), ("recorded_version", version, "錄製版本")):
            if (getattr(v, attr) or "") != value:
                setattr(v, attr, value)
                changes.append(label)
        for attr, text, label in (("subs_file", subs, "字幕"), ("chapters_file", chap, "章節")):
            if text is not None:
                name = tu.save_vtt(text)
                new_files.append(name)
                old_files.append(getattr(v, attr))
                setattr(v, attr, name)
                changes.append(f"換{label}")
            elif request.form.get(f"drop_{attr}") == "1" and getattr(v, attr):
                old_files.append(getattr(v, attr))
                setattr(v, attr, None)
                changes.append(f"移除{label}")
    except (tu.UploadError, OSError) as e:
        db.session.rollback()
        for n in new_files:
            tu._remove(n)
        flash(str(e) if isinstance(e, tu.UploadError) else f"存檔失敗：{e}", "error")
        return redirect(url_for("settings.tutorials") + f"#t{vid}")
    if not changes:
        flash("沒有變更。", "info")
        return redirect(url_for("settings.tutorials") + f"#t{vid}")
    v.updated_at = datetime.now()
    try:
        _audit("tutorial_edit", f"教學影片 #{v.id}", f"{v.title}：{'、'.join(changes)}（{tu.audience_text(v)}）")
        db.session.commit()
    except Exception:
        db.session.rollback()
        for n in new_files:
            tu._remove(n)
        raise
    for n in old_files:
        tu._remove(n)
    flash(f"已更新「{v.title}」：{'、'.join(changes)}。", "success")
    return redirect(url_for("settings.tutorials") + f"#t{vid}")


@bp.route("/tutorials/<int:vid>/move", methods=["POST"])
def tutorial_move(vid):
    rows = TutorialVideo.query.order_by(TutorialVideo.order, TutorialVideo.id).all()
    idx = next((i for i, r in enumerate(rows) if r.id == vid), None)
    if idx is None:
        abort(404)
    j = idx - 1 if request.form.get("dir") == "up" else idx + 1
    if 0 <= j < len(rows):
        rows[idx], rows[j] = rows[j], rows[idx]
        for n, r in enumerate(rows, 1):
            r.order = n * 10
        _audit("tutorial_edit", f"教學影片 #{vid}", f"{rows[j].title}：順序{'往前' if j < idx else '往後'}")
        db.session.commit()
    return redirect(url_for("settings.tutorials") + f"#t{vid}")


@bp.route("/tutorials/<int:vid>/delete", methods=["POST"])
def tutorial_delete(vid):
    v = db.session.get(TutorialVideo, vid) or abort(404)
    title = v.title
    _audit("tutorial_delete", f"教學影片 #{v.id}", f"{title}（{tu.audience_text(v)}；{(v.size or 0) / 1048576:.1f} MB）")
    db.session.delete(v)
    db.session.commit()
    tu.remove_files(v)
    flash(f"已刪除「{title}」。刪除前已做過的完整備份仍包含這支影片。", "success")
    return redirect(url_for("settings.tutorials"))
