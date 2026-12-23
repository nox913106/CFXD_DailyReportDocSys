"""專案卡片 Logo：只有平台管理員能上傳，只有能進該專案的人看得到；只收點陣圖，重新編碼後存在入口資料目錄。"""

import io
import os

from PIL import Image

from test_portal_app import P, _audits, _mk, _touch, admin  # noqa: F401  fixtures


def _image(fmt="PNG", size=(900, 300), color=(10, 80, 120, 255)):
    buf = io.BytesIO()
    im = Image.new("RGBA", size, color)
    (im.convert("RGB") if fmt == "JPEG" else im).save(buf, fmt)
    return buf.getvalue()


def _upload(browser, code, data, name="logo.png"):
    return browser.post(f"/admin/settings/projects/{code}/logo", {"logo": (io.BytesIO(data), name)},
                        content_type="multipart/form-data")


def _file(app, code):
    return os.path.join(app.instance_path, "logos", code + ".png")


def test_upload_reencodes_shows_on_card_and_remove(portal_app, admin):
    from app import db
    from app.models import PortalGrant, User

    _touch(portal_app, "t1")
    with portal_app.app_context():  # 有授權才看得到卡片（沒有任何授權是歡迎頁）
        uid = User.query.filter_by(username="li.dahua").one().id
        db.session.add(PortalGrant(user_id=uid, project="t1", role="second_line", sys_admin=False))
        db.session.commit()
    html = admin.page("/")
    assert 'class="initials">T1<' in html and "/logo/t1" not in html
    r = _upload(admin, "t1", _image("JPEG"), "客戶.jpg")
    assert r.status_code == 303
    with Image.open(_file(portal_app, "t1")) as im:
        assert im.format == "PNG" and im.width <= 640 and im.height <= 240
    assert "/logo/t1?v=" in admin.page("/")
    assert "/logo/t1?v=" in admin.page("/admin/settings/projects")
    r = admin.c.get("/logo/t1")
    assert r.status_code == 200 and r.mimetype == "image/png" and "private" in r.headers["Cache-Control"]
    r = admin.post("/admin/settings/projects/t1/logo", {"remove": "1"})
    assert r.status_code == 303 and not os.path.exists(_file(portal_app, "t1"))
    assert admin.c.get("/logo/t1").status_code == 404
    assert [d for t, d in _audits(portal_app, "project_logo")] == ["上傳", "移除"]


def test_rejects_svg_junk_and_oversize(portal_app, admin):
    for data, name in ((b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "x.svg"),
                       (b"not an image", "x.png"), (b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 10), "big.png"),
                       (_image("GIF", (10, 10)), "x.gif")):
        assert _upload(admin, "t1", data, name).status_code == 303
        assert not os.path.exists(_file(portal_app, "t1")), name
    assert _upload(admin, "nosuch", _image()).status_code == 404
    assert _audits(portal_app, "project_logo") == []


def test_only_members_of_the_project_can_see_it(portal_app, admin):
    _upload(admin, "t1", _image())
    _mk(portal_app, "wang.yi", grants={"t1": ("first_line", False)})
    _mk(portal_app, "chen.er", grants={"t2": ("first_line", False)})
    a, b = P(portal_app), P(portal_app)
    a.login("wang.yi", front=True)
    b.login("chen.er", front=True)
    assert a.c.get("/logo/t1").status_code == 200
    assert b.c.get("/logo/t1").status_code == 404  # 專案之間不互相看得到
    assert portal_app.test_client().get("/logo/t1").status_code == 404
    assert a.c.get("/logo/..%2f..%2fapp").status_code == 404
    r = _upload(a, "t1", _image(color=(200, 0, 0, 255)))
    assert r.status_code != 200
    with Image.open(_file(portal_app, "t1")) as im:
        assert im.convert("RGBA").getpixel((0, 0)) == (10, 80, 120, 255)
