"""教學影片（v5.9.0）：每個專案各自上傳自己的影片，存在 instance/tutorials/（完整備份會包含）。

- 系統管理員在「系統設定 → 教學影片」上傳 mp4（H.264）與字幕、章節（WebVTT），設定標題、給哪些角色看、排列順序。
- 使用者從上方選單「教學」觀看：只列出跟自己角色有關的影片（系統管理員看得到全部）。
  前台登入而只有一線權限的管理員，仍依本來的角色列出（例如核准人看得到「核准人」影片，學怎麼從後台進入）。
- 第一次進入專案時（或有新影片時）每一頁上方提示「先看教學影片」，關閉或打開教學頁後不再提示。
- 影片記錄錄製時的系統版本；版本差太多時健康檢查提醒「教學影片可能和目前畫面不同」。
"""

import hashlib
import math
import os
import re
import secrets
import struct
from datetime import datetime

from flask import Blueprint, abort, current_app, g, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required

from . import db
from .models import TutorialVideo, User

bp = Blueprint("tutorials", __name__, url_prefix="/help")

# 影片對象（代號, 名稱）。系統管理員（sys_admin）是指派的系統管理員與本機緊急帳號
AUDIENCES = (
    ("first_line", "一線使用者"),
    ("second_line", "二線管理員"),
    ("file_manager", "檔案管理員"),
    ("viewer", "檢視者"),
    ("sys_admin", "系統管理員"),
)
AUDIENCE_LABELS = dict(AUDIENCES)
MAX_VTT_BYTES = 1024 * 1024
MAX_TITLE = 128
MAX_DESC = 512
STALE_MINOR_GAP = 2  # 錄製版本與目前版本相差 2 個功能版本（Y）以上，或核心版本（X）不同：健康檢查提醒
_VERSION = re.compile(r"^v?(\d{1,3})\.(\d{1,4})\.(\d{1,5})$")
_TS = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})$")


# ---------- 檔案 ----------


def folder(create=True):
    path = os.path.join(current_app.instance_path, "tutorials")
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def file_path(name):
    return os.path.join(folder(create=False), name) if name else None


def _new_name(ext):
    return f"{secrets.token_hex(16)}{ext}"


def remove_files(video):
    for name in (video.video_file, video.subs_file, video.chapters_file):
        _remove(name)


def _remove(name):
    if not name:
        return
    try:
        os.remove(file_path(name))
    except OSError:
        pass


class UploadError(ValueError):
    pass


def save_video(storage):
    """把上傳的 mp4 存進 instance/tutorials/：檢查檔頭（ftyp）、計算大小與 SHA-256、讀出長度。
    回傳 (檔名, 大小, sha256, 秒數或 None)；不合格時丟 UploadError（已寫入的暫存檔會刪除）。"""
    if storage is None or not storage.filename:
        raise UploadError("請選擇影片檔（mp4）。")
    head = storage.stream.read(12)
    if len(head) < 12 or head[4:8] != b"ftyp":
        raise UploadError("影片必須是 mp4 檔（H.264 視訊、AAC 音訊，瀏覽器都能播放）。")
    _sweep_parts()
    name = _new_name(".mp4")
    path = os.path.join(folder(), name)
    digest, size = hashlib.sha256(head), len(head)
    tmp = path + ".part"
    try:
        with open(tmp, "wb") as fh:
            fh.write(head)
            while True:
                chunk = storage.stream.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        os.replace(tmp, path)
    except OSError as e:
        _remove(os.path.basename(tmp))
        raise UploadError(f"影片存檔失敗：{e.strerror or e}") from e
    return name, size, digest.hexdigest(), mp4_duration(path)


def _sweep_parts(max_age=3600):
    """上傳中斷（服務重啟等）留下的 *.part：超過一小時的刪除，不讓備份一直帶著。"""
    import time

    d = folder()
    for n in os.listdir(d):
        p = os.path.join(d, n)
        try:
            if n.endswith(".part") and time.time() - os.path.getmtime(p) > max_age:
                os.remove(p)
        except OSError:
            pass


def read_vtt(storage, what):
    """讀上傳的 WebVTT（字幕或章節）：UTF-8、第一行 WEBVTT、至少一段、不超過 1 MB。回傳文字；沒有選檔時 None。"""
    if storage is None or not storage.filename:
        return None
    data = storage.stream.read(MAX_VTT_BYTES + 1)
    if len(data) > MAX_VTT_BYTES:
        raise UploadError(f"{what}檔超過 1 MB。")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise UploadError(f"{what}檔必須是 UTF-8 編碼的 WebVTT（.vtt）。") from e
    if not text.startswith("WEBVTT") or (len(text) > 6 and text[6] not in " \t\r\n"):
        raise UploadError(f"{what}檔必須是 WebVTT 格式（第一行是 WEBVTT）。")
    if not parse_vtt(text):
        raise UploadError(f"{what}檔沒有任何時間段落（00:00:00.000 --> 00:00:05.000）。")
    return text


def save_vtt(text):
    name = _new_name(".vtt")
    with open(os.path.join(folder(), name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")
    return name


def _ts(value):
    m = _TS.match(value.strip())
    if not m:
        return None
    h, mi, s, ms = (int(x) if x else 0 for x in m.groups())
    if mi > 59 or s > 59:
        return None
    return h * 3600 + mi * 60 + s + ms / 1000


def parse_vtt(text):
    """WebVTT 的段落：[(開始秒, 結束秒, 文字)]。格式不對的段落略過。"""
    cues, lines, i = [], text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 0
    while i < len(lines):
        line = lines[i]
        if "-->" in line:
            start, _, rest = line.partition("-->")
            a, b = _ts(start), _ts((rest.strip().split() or [""])[0])
            i += 1
            body = []
            while i < len(lines) and lines[i].strip():
                body.append(lines[i].strip())
                i += 1
            if a is not None and b is not None and b >= a:
                cues.append((a, b, " ".join(body)))
        i += 1
    return cues


def chapters(video):
    """章節清單 [{start, label, title}]；沒有章節檔或讀不到時是空清單。"""
    path = file_path(video.chapters_file)
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            cues = parse_vtt(fh.read())
    except OSError:
        return []
    return [{"start": int(a), "label": clock(a), "title": t[:120] or f"第 {n} 段"} for n, (a, _b, t) in enumerate(cues, 1)]


def clock(seconds):
    seconds = int(seconds or 0)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}" if seconds >= 3600 else \
        f"{seconds // 60}:{seconds % 60:02d}"


def mp4_duration(path):
    """mp4 的長度（秒，取整數）：讀 moov/mvhd 的 timescale 與 duration；讀不到時 None（不影響播放）。"""
    try:
        with open(path, "rb") as fh:
            size = os.fstat(fh.fileno()).st_size
            return _find_mvhd(fh, 0, size, depth=0)
    except (OSError, struct.error, ValueError):
        return None


def _find_mvhd(fh, start, end, depth):
    pos = start
    while pos + 8 <= end:
        fh.seek(pos)
        box_size, box_type = struct.unpack(">I4s", fh.read(8))
        header = 8
        if box_size == 1:
            box_size = struct.unpack(">Q", fh.read(8))[0]
            header = 16
        elif box_size == 0:
            box_size = end - pos
        if box_size < header or pos + box_size > end:
            return None
        if box_type == b"moov" and depth == 0:
            return _find_mvhd(fh, pos + header, pos + box_size, depth=1)
        if box_type == b"mvhd" and depth == 1:
            version = fh.read(1)[0]
            fh.read(3)
            if version == 1:
                _c, _m, scale, dur = struct.unpack(">QQIQ", fh.read(28))
            else:
                _c, _m, scale, dur = struct.unpack(">IIII", fh.read(16))
            return int(round(dur / scale)) if scale else None
        pos += box_size
    return None


# ---------- 對象與版本 ----------


def parse_audience(values):
    return [code for code, _label in AUDIENCES if code in set(values or ())]


def audience_text(video):
    return "、".join(AUDIENCE_LABELS.get(c, c) for c in (video.audience or "").split(",") if c) or "（沒有對象）"


def real_identity(user):
    """使用者本來的角色與系統管理員身分（資料庫裡的值；前台登入時畫面上的權限是一線，但影片依本來的角色列出）。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return None, False
    row = db.session.query(User.role, User.sys_admin).filter(User.id == user.id).first()
    if row is None:
        return None, False
    role, sys_admin = row
    from .models import ADMIN_ELIGIBLE_ROLES

    if g.get("front_user_id") == user.id:  # 前台登入：依本來的角色列出，但沒有系統管理員的預覽（看全部影片）
        return role, False
    return role, role == "admin" or bool(sys_admin and role in ADMIN_ELIGIBLE_ROLES)


def visible_videos(user):
    """這位使用者看得到的影片（依順序）。系統管理員看得到全部；訪客沒有。"""
    cached = g.get("_tutorials_visible")
    if cached is not None and g.get("_tutorials_uid") == getattr(user, "id", None):
        return cached
    role, admin = real_identity(user)
    if role in (None, "guest"):
        out = []
    else:
        videos = TutorialVideo.query.order_by(TutorialVideo.order, TutorialVideo.id).all()
        mine = {role} | ({"sys_admin"} if admin else set())
        out = videos if admin else [v for v in videos if mine & set((v.audience or "").split(","))]
    g._tutorials_visible, g._tutorials_uid = out, getattr(user, "id", None)
    return out


def for_me(video, user):
    """這支影片的對象是否包含這位使用者（系統管理員看全部影片，但只有對象包含自己的才算「給我的」）。"""
    role, admin = real_identity(user)
    mine = {role} | ({"sys_admin"} if admin else set())
    return bool(mine & set((video.audience or "").split(",")))


def hint(user):
    """每一頁上方的提示：有沒看過的影片時回傳 {title, minutes, first}；不提示時 None。"""
    if not getattr(user, "is_authenticated", False):
        return None
    seen = db.session.query(User.tutorial_seen_at).filter(User.id == user.id).scalar()
    videos = [v for v in visible_videos(user) if for_me(v, user)]
    fresh = [v for v in videos if seen is None or (v.created_at and v.created_at > seen)]
    if not fresh:
        return None
    total = sum(v.duration or 0 for v in fresh[:1])
    return {"title": fresh[0].title, "minutes": max(1, math.ceil(total / 60)) if total else None,
            "first": seen is None, "id": fresh[0].id}


def version_tuple(text):
    m = _VERSION.match((text or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def stale(video, current):
    """錄製版本與目前版本：核心版本（X）不同，或功能版本（Y）相差 STALE_MINOR_GAP 以上。版本空白或格式不對時不判斷。"""
    a, b = version_tuple(video.recorded_version), version_tuple(current)
    if not a or not b:
        return False
    return a[0] != b[0] or abs(b[1] - a[1]) >= STALE_MINOR_GAP


def mark_seen(user):
    db.session.query(User).filter(User.id == user.id).update({"tutorial_seen_at": datetime.now()},
                                                             synchronize_session=False)
    db.session.commit()


# ---------- 頁面 ----------


@bp.route("")
@login_required
def index():
    videos = visible_videos(current_user)
    selected = None
    want = request.args.get("v", type=int)
    if want is not None:
        selected = next((v for v in videos if v.id == want), None)
        if selected is None:
            abort(404)
    elif videos:
        selected = next((v for v in videos if for_me(v, current_user)), videos[0])
    mark_seen(current_user)
    from .backup import semver

    current = semver()
    return render_template("help.html", videos=videos, selected=selected,
                           chapters=chapters(selected) if selected else [],
                           mine={v.id for v in videos if for_me(v, current_user)},
                           audience_text=audience_text, clock=clock,
                           stale={v.id for v in videos if stale(v, current)})


@bp.route("/<int:vid>/<kind>")
@login_required
def media(vid, kind):
    video = next((v for v in visible_videos(current_user) if v.id == vid), None)
    if video is None or kind not in ("video", "subs", "chapters"):
        abort(404)
    name = {"video": video.video_file, "subs": video.subs_file, "chapters": video.chapters_file}[kind]
    if not name or not os.path.isfile(file_path(name)):
        abort(404)
    mimetype = "video/mp4" if kind == "video" else "text/vtt"
    resp = send_from_directory(folder(create=False), name, mimetype=mimetype, conditional=True, max_age=3600)
    resp.cache_control.private = True
    resp.cache_control.public = False
    return resp


@bp.route("/dismiss", methods=["POST"])
@login_required
def dismiss():
    from .security import safe_next

    mark_seen(current_user)
    return redirect(safe_next(request.form.get("next")) or url_for("views.warroom"), 303)
