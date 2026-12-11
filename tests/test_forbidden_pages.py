"""403 / 404 一律是中文說明頁（不出現 Werkzeug 的英文頁面），背景請求回簡短的 JSON。

- 入口後台（帳號管理、AD 驗證等）：以一般身分（前台 /login）登入的平台管理員 → 轉到後台登入頁，登入後回到原本的頁面；
  不是平台管理員 → 403 說明頁（說明誰是平台管理員、怎麼取得權限；不列出任何群組或帳號）。
- 專案（入口登入）：沒有權限的頁面 403、不存在的網址 404，都是中文說明頁。
"""

import re

import pytest

from test_portal_app import P, _mk

ENGLISH = ("Forbidden", "You don't have the permission", "Not Found", "The requested URL was not found")
PLATFORM_ONLY = ("帳號管理、AD 設定等入口後台功能只限平台管理員", "平台緊急帳號", "平台管理員群組",
                 "入口後台 → AD 驗證 → 平台管理員群組", "個別指定", "入口後台 → 帳號管理",
                 "sudo rallydrs portal platform-admin add &lt;帳號&gt;")


def _no_english(html):
    for s in ENGLISH:
        assert s not in html, s


# ---------------------------------------------------------------- 入口


def test_front_only_platform_admin_goes_to_admin_login_and_back(portal_app):
    """以前台登入的平台管理員開「到入口管理帳號」（/admin/accounts?project=…）：303 到後台登入頁，
    後台登入頁顯示登入表單（不會轉回去形成迴圈），登入後回到原本要開的頁面。"""
    _mk(portal_app, "li.dahua", sa=True, name="李大華")
    f = P(portal_app)
    assert f.login("li.dahua", front=True).status_code == 302
    r = f.c.get("/admin/accounts?project=t1")
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    with f.c.session_transaction() as s:
        assert s["login_return"]["k"] == "path" and s["login_return"]["path"] == "/admin/accounts?project=t1"
    html = f.page("/admin")  # 200：登入表單（前台的工作階段不會被當成後台直接轉走）
    assert 'name="password"' in html and "以後台身分重新登入" in html
    r = f.post("/admin", {"username": "li.dahua", "password": "x", "method": "ad"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/accounts?project=t1"), r.headers.get("Location")
    html = f.page("/admin/accounts?project=t1")
    assert "李大華" in html
    # 入口後台的其他頁面（系統設定的分頁、稽核紀錄）也一樣
    g = P(portal_app)
    g.login("li.dahua", front=True)
    for url in ("/admin/settings/ldap", "/admin/audit", "/admin/settings/projects"):
        r = g.c.get(url)
        assert r.status_code == 303 and r.headers["Location"] == "/admin", url


def test_front_only_platform_admin_post_is_zh_403(portal_app):
    """以前台登入的平台管理員送出入口後台的表單：不重送內容，403 中文說明（請以後台身分重新登入）。"""
    _mk(portal_app, "li.dahua", sa=True)
    f = P(portal_app)
    f.login("li.dahua", front=True)
    f.page("/")
    r = f.post("/admin/accounts/grant", {"user_id": "1", "project": "t1", "role": "viewer"})
    html = r.get_data(as_text=True)
    assert r.status_code == 403 and "後台身分" in html and 'href="/admin"' in html
    _no_english(html)
    with f.c.session_transaction() as s:
        assert "login_return" not in s


@pytest.mark.parametrize("front", [True, False])
def test_member_gets_platform_admin_only_notice(portal_app, front):
    """不是平台管理員（前台登入的一般帳號、以後台登入的專案系統管理員）：403 中文說明頁，
    有「我的專案」與「後台登入」按鈕，不列出任何群組或帳號名稱。"""
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("file_manager", True)}, name="王小明")
    _mk(portal_app, "li.dahua", sa=True, name="李大華")
    _mk(portal_app, "platform-admin", local=True)
    b = P(portal_app)
    b.login("wang.xiaoming", front=front)
    for url in ("/admin/accounts?project=t1", "/admin/settings/ldap", "/admin/audit", "/admin/settings/"):
        r = b.c.get(url)
        html = r.get_data(as_text=True)
        assert r.status_code == 403, url
        for s in PLATFORM_ONLY:
            assert s in html, (url, s)
        assert "/admin" in html and ">我的專案<" in html
        card = html.split('<section class="card">', 1)[1]
        if front:  # 以一般身分登入：直接到後台登入頁
            assert '<a class="button secondary" href="/admin">後台登入</a>' in card
            assert "data-logout" not in card and "登出並改由後台登入" not in card
        else:  # 以後台身分登入的人開 /admin 會回到卡片頁：先以 POST 登出（data-logout）再到後台登入頁
            assert '<a class="button secondary" href="/logout?to=admin" data-logout>登出並改由後台登入</a>' in card
        # 不列出任何帳號（平台緊急帳號預設名稱 platform-admin 與主機指令 rallydrs portal platform-admin 同名，先去掉指令）
        bare = html.replace("rallydrs portal platform-admin add", "")
        assert "li.dahua" not in bare and "李大華" not in bare and "platform-admin" not in bare
        _no_english(html)
        with b.c.session_transaction() as s:
            assert "login_return" not in s


PAGE_LOAD = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}


def _return_and_flashes(client):
    with client.session_transaction() as s:
        return (s.get("login_return") or {}).get("path"), list(s.get("_flashes") or [])


def test_front_only_admin_background_requests_not_remembered(portal_app):
    """版本紀錄頁每 3 秒讀一次升級進度（舊版 upgrade.js 的 fetch 沒有 Accept / X-Requested-With）、HEAD、
    頁面裡的子資源：403 JSON 或只轉到後台登入頁，不記住成登入後要回去的頁面、不累積提示；
    使用者開啟的頁面才記住，同一則提示只有一則。"""
    _mk(portal_app, "li.dahua", sa=True)
    f = P(portal_app)
    f.login("li.dahua", front=True)
    for _ in range(4):
        r = f.c.get("/admin/settings/upgrade/status.json")
        assert r.status_code == 403 and r.get_json()["login"] == "/admin" and "後台身分" in r.get_json()["error"]
    r = f.c.get("/admin/settings/upgrade/status.json", headers={"Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"})
    assert r.status_code == 403 and r.is_json
    assert _return_and_flashes(f.c) == (None, [])
    r = f.c.head("/admin/accounts")
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    r = f.c.get("/admin/accounts", headers={"Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "image"})
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    r = f.c.get("/admin/settings/sysinfo.json", headers=PAGE_LOAD)  # 點了下載連結：到後台登入頁，登入後不回到原始資料
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    assert _return_and_flashes(f.c) == (None, [])
    for url in ("/admin/accounts", "/admin/audit", "/admin/settings/versions"):  # 開了幾個頁面才去登入：一則提示
        r = f.c.get(url, headers=PAGE_LOAD)
        assert r.status_code == 303 and r.headers["Location"] == "/admin"
    path, flashes = _return_and_flashes(f.c)
    assert path == "/admin/settings/versions" and len(flashes) == 1 and flashes[0][0] == "warn"
    f.c.get("/admin/settings/upgrade/status.json")  # 頁面開著時的背景輪詢不蓋掉要回去的頁面
    assert _return_and_flashes(f.c)[0] == "/admin/settings/versions"
    card = f.page("/admin").split('class="login-card admin"', 1)[1]  # 登入卡片裡的訊息（頁首的同一份以 CSS 隱藏）
    assert card.count("入口後台需要以後台身分重新登入") == 1
    r = f.post("/admin", {"username": "li.dahua", "password": "x", "method": "ad"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/settings/versions"), r.headers.get("Location")
    r = f.c.get("/admin/settings/upgrade/status.json")
    assert r.status_code == 200 and "running_version" in r.get_json()


def test_upgrade_js_polls_as_json(app):
    """升級進度以 Accept: application/json 讀取，沒有權限或登入過期時拿到 JSON 說明，不是登入頁。"""
    js = app.test_client().get("/static/upgrade.js").get_data(as_text=True)
    assert 'Accept: "application/json"' in js and "r.status === 401 || r.status === 403" in js


def test_back_office_denied_db_error_is_zh_403(portal_app, monkeypatch):
    """讀資料庫中的身分失敗（例如資料庫暫時無法使用）：仍是 403 中文，不變成 500。"""
    from app.portal import grants

    _mk(portal_app, "li.dahua", sa=True)
    f = P(portal_app)
    f.login("li.dahua", front=True)

    def boom(user):
        raise RuntimeError("db down")

    monkeypatch.setattr(grants, "real_platform_admin_label", boom)
    r = f.c.get("/admin/settings/")
    assert r.status_code == 403 and "沒有權限" in r.get_data(as_text=True)
    _no_english(r.get_data(as_text=True))
    r = f.c.get("/admin/settings/", headers={"Accept": "application/json"})
    assert r.status_code == 403 and r.get_json()["ok"] is False


CROSS_SITE_IMAGE = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "image"}


def test_cross_site_unattended_errors_set_no_cookie(portal_app, app):
    """其他網站的圖片等請求（不是使用者開啟的）：404 / 405 純文字中文，不寫 session、不發 cookie；
    使用者開啟的頁面仍是說明頁。"""
    for a in (portal_app, app):
        c = a.test_client()
        r = c.get("/no-such-page", headers=CROSS_SITE_IMAGE)
        assert r.status_code == 404 and "找不到這個頁面" in r.get_data(as_text=True)
        assert r.mimetype == "text/plain" and not r.headers.getlist("Set-Cookie")
        r = c.get("/logout", headers=CROSS_SITE_IMAGE)
        assert r.status_code == 405 and r.mimetype == "text/plain" and not r.headers.getlist("Set-Cookie")
        r = c.get("/no-such-page", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                            "Sec-Fetch-Dest": "document"})
        assert r.status_code == 404 and '<section class="card">' in r.get_data(as_text=True)


def test_405_is_zh(portal_app, app):
    """不接受的操作方式（例如沒有 JavaScript 時按「登出」變成 GET /logout）：405 中文說明頁，Allow 標頭不變。"""
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    r = b.c.get("/logout")
    html = r.get_data(as_text=True)
    assert r.status_code == 405 and "不能直接開啟" in html and "登出請按頁面上的「登出」按鈕" in html
    assert "POST" in r.headers["Allow"]
    _no_english(html)
    assert "Method Not Allowed" not in html
    with b.c.session_transaction() as s:
        assert s.get("_user_id")  # 沒有被登出
    r = b.c.get("/logout", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 405 and r.get_json()["ok"] is False and "POST" in r.headers["Allow"]
    r = app.test_client().put("/login")
    html = r.get_data(as_text=True)
    assert r.status_code == 405 and "不能直接開啟" in html and "Method Not Allowed" not in html
    assert "登出請按" not in html and "GET" in r.headers["Allow"]


def test_portal_404_is_zh(portal_app):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    for url in ("/no-such-page", "/reports", "/admin/no-such-page"):
        r = b.c.get(url)
        html = r.get_data(as_text=True)
        assert r.status_code == 404 and "找不到這個頁面" in html, url
        _no_english(html)
    r = portal_app.test_client().get("/no-such-page")  # 沒有登入也一樣
    assert r.status_code == 404 and "找不到這個頁面" in r.get_data(as_text=True)


def test_portal_background_requests_get_json(portal_app):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    _mk(portal_app, "li.dahua", sa=True)
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    r = b.c.get("/admin/accounts", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 403 and r.is_json
    d = r.get_json()
    assert d["ok"] is False and "平台管理員" in d["error"]
    r = b.c.get("/no-such-page", headers={"Accept": "application/json"})
    assert r.status_code == 404 and r.get_json()["ok"] is False and "找不到" in r.get_json()["error"]
    f = P(portal_app)
    f.login("li.dahua", front=True)
    r = f.c.get("/admin/accounts", headers={"Accept": "application/json"})
    assert r.status_code == 403 and r.get_json()["login"] == "/admin"
    with f.c.session_transaction() as s:
        assert "login_return" not in s


# ---------------------------------------------------------------- 專案（入口登入）


def test_project_viewer_forbidden_is_zh(portal_browser):
    b = portal_browser()
    b.enter(role="viewer")
    for url in ("/admin/settings/", "/reports/new"):
        r = b.c.get(url)
        html = r.get_data(as_text=True)
        assert r.status_code == 403 and "沒有權限" in html, url
        _no_english(html)
    r = b.c.get("/admin/settings/", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 403 and r.get_json()["ok"] is False and "權限" in r.get_json()["error"]


def test_project_unknown_path_is_zh_404(portal_browser):
    b = portal_browser()
    b.enter(role="first_line")
    r = b.c.get("/no-such-page")
    html = r.get_data(as_text=True)
    assert r.status_code == 404 and "找不到這個頁面" in html
    _no_english(html)
    r = b.c.get("/admin/settings/ldap")  # 入口登入時移到入口的頁面（PORTAL_DENY）
    assert r.status_code == 404 and "找不到這個頁面" in r.get_data(as_text=True)
    r = b.c.get("/no-such-page", headers={"Accept": "application/json"})
    assert r.status_code == 404 and r.get_json()["ok"] is False


def test_project_front_admin_403_suggests_backoffice(portal_browser):
    """以一般身分進入專案的管理員開後台頁：403 說明改從入口以後台身分進入。"""
    b = portal_browser()
    b.enter(role="second_line", sa=True, bo=False)
    r = b.c.get("/admin/settings/")
    html = r.get_data(as_text=True)
    card = html.split('<section class="card">', 1)[1]
    assert r.status_code == 403 and "後台功能需要以後台身分進入" in card
    assert 'class="button" href="/portal/start?bo=1&amp;next=/admin/settings/"' in card  # 回入口以後台身分重新進入
    _no_english(html)


def test_members_page_link_hint(portal_browser):
    b = portal_browser()
    b.enter(role="second_line", sa=True, bo=True)
    html = b.get("/admin/users")
    assert "到入口管理帳號" in html and re.search(r"需要平台管理員[^<]*後台", html)


# ---------------------------------------------------------------- 一般專案（不經入口）


def test_dev_project_errors_are_zh(app):
    c = app.test_client()
    r = c.get("/no-such-page")
    assert r.status_code == 404 and "找不到這個頁面" in r.get_data(as_text=True)
    _no_english(r.get_data(as_text=True))
    # 跨站送來的請求：403 中文，不寫 session（不發 cookie）
    r = c.post("/logout", headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and "跨站請求已拒絕" in r.get_data(as_text=True)
    assert not r.headers.getlist("Set-Cookie")
