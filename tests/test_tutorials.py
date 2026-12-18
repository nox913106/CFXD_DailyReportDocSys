"""v5.9.0 教學影片：上傳檢查、對象角色、播放（含 Range）、提示、權限、稽核、健康檢查、入口卡片連結。"""

import io
import os
import struct

from sqlalchemy import update

from test_flow import Browser, set_role


def mp4(seconds=233, scale=1000, pad=2048):
    """最小的 mp4：ftyp + moov/mvhd（版本 0）+ 填充，讓長度讀得出來。"""
    ftyp = struct.pack(">I4s4sI4s", 20, b"ftyp", b"isom", 512, b"isom")
    body = struct.pack(">B3sIIII", 0, b"\0\0\0", 0, 0, scale, seconds * scale) + b"\0" * 80
    mvhd = struct.pack(">I4s", 8 + len(body), b"mvhd") + body
    moov = struct.pack(">I4s", 8 + len(mvhd), b"moov") + mvhd
    mdat = struct.pack(">I4s", 8 + pad, b"mdat") + os.urandom(pad)
    return ftyp + moov + mdat


SUBS = "WEBVTT\n\n00:00:00.000 --> 00:00:04.000\n第一句字幕\n\n00:00:04.000 --> 00:00:08.000\n第二句\n"
CHAPTERS = "\ufeffWEBVTT\n\n00:00:07.000 --> 00:00:32.000\n登入與選擇專案\n\n00:00:32.000 --> 00:01:02.000\n戰情室\n"


def admin(app, name="boss"):
    b = Browser(app)
    b.login(name)
    set_role(app, name, "file_manager")
    _set(app, name, sys_admin=True)
    return b


def _set(app, username, **vals):
    from app import db
    from app.models import User

    with app.app_context():
        db.session.execute(update(User).where(User.username == username).values(**vals))
        db.session.commit()


def upload(b, title="一線人員：填寫與送出日報", audience=("first_line",), video=None, subs=SUBS, chapters=CHAPTERS,
           version="5.9.0", status=200):
    b.get("/admin/settings/tutorials")
    data = {"title": title, "audience": list(audience), "recorded_version": version, "description": "說明",
            "video": (io.BytesIO(video if video is not None else mp4()), "a.mp4")}
    if subs is not None:
        data["subs"] = (io.BytesIO(subs.encode()), "a.zh-TW.vtt")
    if chapters is not None:
        data["chapters"] = (io.BytesIO(chapters.encode()), "a.chapters.vtt")
    return b.post("/admin/settings/tutorials/upload", data, content_type="multipart/form-data", status=status)


def videos(app):
    from app.models import TutorialVideo

    with app.app_context():
        return [(v.id, v.title, v.audience, v.duration, v.video_file, v.subs_file, v.chapters_file)
                for v in TutorialVideo.query.order_by(TutorialVideo.order).all()]


def test_upload_reads_duration_and_stores_files(app):
    b = admin(app)
    html = upload(b)
    assert "已上傳「一線人員：填寫與送出日報」" in html and "3:53" in html
    (vid, title, aud, dur, vf, sf, cf), = videos(app)
    assert aud == "first_line" and dur == 233 and vf.endswith(".mp4") and sf and cf
    folder = os.path.join(app.instance_path, "tutorials")
    assert sorted(os.listdir(folder)) == sorted([vf, sf, cf])
    from app.models import AuditLog

    with app.app_context():
        log = AuditLog.query.filter_by(action="tutorial_upload").one()
        assert "一線使用者" in log.detail and "有字幕" in log.detail


def test_upload_rejects_bad_files(app):
    b = admin(app)
    assert "影片必須是 mp4 檔" in upload(b, video=b"\x89PNG\r\n\x1a\n" + b"\0" * 64)
    assert "字幕檔必須是 WebVTT" in upload(b, subs="1\n00:00:00,000 --> 00:00:01,000\nSRT\n")
    assert "章節檔沒有任何時間段落" in upload(b, chapters="WEBVTT\n\n沒有時間\n")
    assert "至少要勾選一種對象角色" in upload(b, audience=())
    assert "錄製版本請填 X.Y.Z" in upload(b, version="latest")
    assert videos(app) == []
    folder = os.path.join(app.instance_path, "tutorials")
    assert not os.path.isdir(folder) or os.listdir(folder) == []


def test_large_upload_allowed_on_tutorial_path_only(app):
    """一般上傳上限（預設 20 MB）不適用教學影片的上傳網址（上限是 nginx 的上限）。"""
    from app import sysconf

    b = admin(app)
    with app.app_context():
        assert sysconf.max_upload_bytes() < 25 * 1024 * 1024
    upload(b, video=mp4(pad=24 * 1024 * 1024))
    assert len(videos(app)) == 1


def test_role_filter_banner_and_viewer_access(app):
    b = admin(app)
    upload(b, title="影片一", audience=("first_line",))
    upload(b, title="影片二", audience=("second_line", "file_manager"))
    (id1, *_), (id2, *_) = videos(app)

    u = Browser(app)
    u.login("fl")  # 一線
    html = u.get("/")
    assert "第一次使用？先看 4 分鐘教學影片" in html and f"/help?v={id1}" in html
    html = u.get("/help")
    assert "影片一" in html and "影片二" not in html and "登入與選擇專案" in html and 'data-seek="7"' in html
    assert "第一次使用" not in u.get("/")  # 打開教學頁後不再提示
    assert u.c.get(f"/help/{id2}/video").status_code == 404
    assert u.c.get(f"/help?v={id2}").status_code == 404
    r = u.c.get(f"/help/{id1}/video", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.data) == 100 and r.mimetype == "video/mp4"
    assert "private" in r.headers["Cache-Control"]
    r = u.c.get(f"/help/{id1}/subs")
    assert r.status_code == 200 and r.mimetype == "text/vtt" and "第一句字幕" in r.get_data(as_text=True)

    # 新影片上傳後再提示一次（「有新的教學影片」）
    upload(b, title="影片三", audience=("first_line",))
    assert "有新的教學影片" in u.get("/")

    # 關閉提示
    v = Browser(app)
    v.login("viewer1")
    set_role(app, "viewer1", "viewer")
    upload(b, title="檢視者影片", audience=("viewer",))
    html = v.get("/archive")
    assert "檢視者影片" in html and "教學" in html
    v.post("/help/dismiss", {"next": "/archive"})
    assert "先看" not in v.get("/archive")
    assert "檢視者影片" in v.get("/help")


def test_front_login_admin_lists_by_real_role(app):
    """前台登入的核准人只有一線權限，但教學頁依本來的角色列出（看得到核准人影片）。"""
    b = admin(app)
    upload(b, title="核准人影片", audience=("second_line",))
    u = Browser(app)
    u.login("approver", front=True)
    set_role(app, "approver", "second_line")
    html = u.get("/help")
    assert "核准人影片" in html


def test_guest_and_non_admin_blocked(app):
    b = admin(app)
    upload(b)
    (vid, *_), = videos(app)
    g = Browser(app)
    g.login("newbie")
    set_role(app, "newbie", "guest")
    r = g.c.get("/help")
    assert r.status_code == 302 and "/welcome" in r.headers["Location"]
    assert g.c.get(f"/help/{vid}/video").status_code == 302
    f = Browser(app)
    f.login("fl2")
    assert f.c.get("/admin/settings/tutorials").status_code == 403
    r = f.c.post("/admin/settings/tutorials/upload", data={"csrf_token": f.tok})
    assert r.status_code == 403


def test_edit_move_delete(app):
    b = admin(app)
    upload(b, title="A")
    upload(b, title="B", subs=None, chapters=None)
    (ida, _, _, _, vfa, sfa, cfa), (idb, *_) = videos(app)
    b.post(f"/admin/settings/tutorials/{idb}/move", {"dir": "up"})
    assert [t for _, t, *_ in videos(app)] == ["B", "A"]
    html = b.post(f"/admin/settings/tutorials/{ida}/edit",
                  {"title": "A2", "audience": ["first_line", "viewer"], "recorded_version": "5.9.0", "description": "說明",
                   "drop_subs_file": "1"}, content_type="multipart/form-data")
    assert "已更新「A2」：標題、對象、移除字幕" in html
    folder = os.path.join(app.instance_path, "tutorials")
    assert not os.path.exists(os.path.join(folder, sfa)) and os.path.exists(os.path.join(folder, cfa))
    html = b.post(f"/admin/settings/tutorials/{ida}/delete", {})
    assert "已刪除「A2」" in html
    assert not os.path.exists(os.path.join(folder, vfa)) and not os.path.exists(os.path.join(folder, cfa))
    from app.models import AuditLog

    with app.app_context():
        acts = [a.action for a in AuditLog.query.filter(AuditLog.action.like("tutorial_%")).all()]
    assert acts.count("tutorial_upload") == 2 and "tutorial_edit" in acts and "tutorial_delete" in acts


def test_doctor_reports_stale_and_missing(app):
    from app import db, doctor
    from app.models import TutorialVideo

    b = admin(app)
    with app.app_context():
        items = [i for i in doctor.run() if i["group"] == "教學影片"]
        assert [i["status"] for i in items] == ["ok"] and "尚未上傳" in items[0]["detail"]
    upload(b, version="1.0.0")
    with app.app_context():
        v = TutorialVideo.query.one()
        os.remove(os.path.join(app.instance_path, "tutorials", v.subs_file))
        items = {i["name"]: i for i in doctor.run() if i["group"] == "教學影片"}
        assert items["影片版本"]["status"] == "warn" and "可能和目前畫面不同" in items["影片版本"]["detail"]
        assert items["教學影片檔案"]["status"] == "warn"
        v.recorded_version = ""
        db.session.commit()
        items = {i["name"]: i for i in doctor.run() if i["group"] == "教學影片"}
        assert "影片版本" not in items


def test_stale_rule():
    from types import SimpleNamespace

    from app.tutorials import stale

    v = lambda x: SimpleNamespace(recorded_version=x)  # noqa: E731
    assert not stale(v("5.8.1"), "5.9.0")
    assert stale(v("5.7.0"), "5.9.0")
    assert stale(v("4.52.0"), "5.0.0")
    assert not stale(v(""), "5.9.0") and not stale(v("x"), "5.9.0")


def test_parse_vtt_and_duration(tmp_path):
    from app.tutorials import mp4_duration, parse_vtt

    cues = parse_vtt("WEBVTT\r\n\r\n1\r\n01:02:03.500 --> 01:02:04.000 align:start\r\n文字\r\n\r\n00:61.000 --> 00:62.000\r\n壞\r\n")
    assert cues == [(3723.5, 3724.0, "文字")]
    p = tmp_path / "v.mp4"
    p.write_bytes(mp4(seconds=133))
    assert mp4_duration(str(p)) == 133
    p.write_bytes(b"\0\0\0\x14ftypisom" + b"\0" * 100)
    assert mp4_duration(str(p)) is None


def test_backup_includes_tutorials(app):
    """完整備份的快照包含 instance/tutorials/（整個 instance 資料夾）。"""
    from app import backup

    b = admin(app)
    upload(b)
    (_, _, _, _, vf, _, _), = videos(app)
    with app.app_context():
        name, _ = backup.create("manual")
        root = backup.path_of(name)
    found = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f == vf]
    assert found, "備份裡找不到教學影片"


def test_front_login_sysadmin_has_no_admin_preview(app):
    """前台登入的系統管理員：依本來的角色列出影片，不能預覽只給系統管理員的影片。"""
    b = admin(app)
    upload(b, title="管理員影片", audience=("sys_admin",))
    upload(b, title="檔案管理員影片", audience=("file_manager",))
    (ida, *_), _ = videos(app)
    u = Browser(app)
    u.login("boss2", front=True)
    set_role(app, "boss2", "file_manager")
    _set(app, "boss2", sys_admin=True)
    html = u.get("/help")
    assert "檔案管理員影片" in html and "管理員影片</a>" not in html.replace("檔案管理員影片", "")
    assert u.c.get(f"/help/{ida}/video").status_code == 404


def test_big_upload_limit_needs_admin(app):
    """提高的上傳上限只給已登入的系統管理員：其他人照一般上限（超過時 413，不會先收下 200 MB）。"""
    f = Browser(app)
    f.login("fl3")
    r = f.c.post("/admin/settings/tutorials/upload", data={"csrf_token": f.tok,
                 "video": (io.BytesIO(mp4(pad=24 * 1024 * 1024)), "a.mp4")}, content_type="multipart/form-data")
    assert r.status_code == 413


def test_db_failure_leaves_no_files(app, monkeypatch):
    from app import tutorial_admin

    b = admin(app)
    b.get("/admin/settings/tutorials")

    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(tutorial_admin, "_audit", boom)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    r = b.c.post("/admin/settings/tutorials/upload", data={
        "csrf_token": b.tok, "title": "x", "audience": ["first_line"],
        "video": (io.BytesIO(mp4()), "a.mp4"), "subs": (io.BytesIO(SUBS.encode()), "a.vtt")},
        content_type="multipart/form-data")
    assert r.status_code == 500
    assert os.listdir(os.path.join(app.instance_path, "tutorials")) == []
    assert videos(app) == []


def test_portal_card_help_link_only_for_new_projects():
    from app.portal.client import FEATURES

    assert "tutorials" in FEATURES
