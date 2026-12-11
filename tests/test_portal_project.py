"""專案以平台入口登入（AUTH_MODE=portal）：進入、每次請求向入口確認、成員名單同步、身分確認、登出、救援連結、
還原、健康檢查與主機指令。入口內部 API 用 FakeTransport（tests/conftest.py project_portal_app）。

進入票的驗證規則（簽章、時間、對象等）在 test_portal_ticket.py。
"""

import json
from datetime import datetime, timedelta

import pytest

from conftest import PORTAL_TEST_URL

pytestmark = pytest.mark.usefixtures("project_portal_app")


@pytest.fixture
def papp(project_portal_app):
    return project_portal_app


@pytest.fixture
def fake(papp):
    return papp.extensions["portal_client"]


def _ctx(app):
    return app.app_context()


def _rows(app, model, **flt):
    with _ctx(app):
        return [r for r in model.query.filter_by(**flt).all()]


def _audits(app, action):
    from app.models import AuditLog

    with _ctx(app):
        return [(a.target, a.detail) for a in AuditLog.query.filter_by(action=action).order_by(AuditLog.id)]


def _user(app, username):
    from app.models import User

    with _ctx(app):
        u = User.query.filter_by(username=username).first()
        if u is not None:
            from app import db

            db.session.expunge(u)
        return u


def _member(sub, usr, role="first_line", sa=False, kind="ad", name=None, email=""):
    return {"sub": sub, "usr": usr, "name": name or usr, "email": email, "kind": kind, "role": role, "sa": sa}


def _sync(app, fake, members, rev=2, force=False):
    from app import members as mm

    fake.set("members", {"rev": rev, "members": members})
    with _ctx(app):
        return mm.sync(force=force)


def _q(loc):
    """轉址網址的查詢參數 {名稱: 值}。"""
    from urllib.parse import parse_qs, urlsplit

    return {k: v[0] for k, v in parse_qs(urlsplit(loc).query).items()}


def _clear_cache(app):
    from app.portal import client

    with app.test_request_context():
        client.clear_cache()


# ---------------------------------------------------------------- 進入


def test_entry_creates_portal_session(papp, portal_browser):
    from app.models import UserSession

    b = portal_browser()
    r = b.enter(role="second_line", bo=True, psid="psid-abc", gver=7, idle=1800, grace=120)
    assert r.status_code == 303 and r.headers["Location"] == "/reports"  # 後台身分、不是系統管理員：日報清單
    rows = _rows(papp, UserSession)
    assert len(rows) == 1
    s = rows[0]
    assert (s.via, s.psid, s.backoffice, s.gver, s.idle_s, s.grace_s) == ("portal", "psid-abc", True, 7, 1800, 120)
    assert s.abs_until > datetime.now() and s.portal_ok_at is not None
    with b.c.session_transaction() as sess:
        assert sess["front_only"] is False and "portal_state" not in sess
    u = _user(papp, "wang.xiaoming")
    assert (u.portal_uid, u.role, u.display_name, u.email) == (1, "second_line", "王小明", "wang.xiaoming@example.internal")
    assert u.synced_at is not None and u.last_login is not None
    [(target, detail)] = _audits(papp, "portal_enter")
    assert target == "wang.xiaoming" and "後台" in detail and "jti " in detail and "psid psid-abc" in detail
    assert "王小明" in b.get("/")


def test_entry_front_only_and_next(papp, portal_browser):
    b = portal_browser()
    r = b.enter(role="file_manager", sa=True, next="/archive")
    assert r.status_code == 303 and r.headers["Location"] == "/archive"
    with b.c.session_transaction() as sess:
        assert sess["front_only"] is True
    html = b.get("/archive")
    assert "你以一般身分進入，只有一線使用者權限" in html and "以後台身分重新進入" in html
    assert "/portal/start?bo=1" in html.replace("&amp;", "&")
    # 後台：帳號是檔案管理員・系統管理員
    b2 = portal_browser()
    r = b2.enter(role="file_manager", sa=True, bo=True, next="/admin/settings/")
    assert r.headers["Location"] == "/admin/settings/"
    assert "系統狀態" in b2.get("/admin/settings/")
    # 卡片「後台」沒有指定頁面：系統管理員直接到系統設定
    b3 = portal_browser()
    r = b3.enter(role="file_manager", sa=True, bo=True)
    assert r.status_code == 303 and r.headers["Location"] == "/admin/settings/"


def test_start_redirects_to_portal_with_nonce(papp, portal_browser):
    from app.portal import tickets

    b = portal_browser()
    state, loc = b.start(bo=True, next="/reports")
    assert loc.startswith(f"{PORTAL_TEST_URL}/go/t1?") and f"n={tickets.nonce_for(state)}" in loc and "bo=1" in loc
    assert state not in loc
    with b.c.session_transaction() as sess:
        assert sess["portal_state"]["next"] == "/reports" and sess["portal_state"]["bo"] is True


@pytest.mark.parametrize("bad", ["//evil.example", "/\\evil.example", "https://evil.example/x", "/\tevil"])
def test_start_next_open_redirect(papp, portal_browser, bad):
    """/portal/start（已登入的人改以另一種身分重新進入）：next 不是站內路徑時丟掉。"""
    b = portal_browser()
    b.enter(role="second_line")
    r = b.c.get("/portal/start", query_string={"bo": "0", "next": bad})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?")
    with b.c.session_transaction() as sess:
        state = sess["portal_state"]["s"]
        assert sess["portal_state"]["next"] == ""
    r = b.c.post("/portal/enter", data={"t": b.mint("t1", state=state, role="second_line")},
                 headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303 and r.headers["Location"] == "/"


def test_gate_next_drops_open_redirect(papp, portal_browser):
    """沒有登入的請求：閘門記住的是這個請求自己的路徑（safe_next），不會是外部網址。"""
    b = portal_browser()
    r = b.c.get("/reports", query_string={"next": "//evil.example"})
    assert r.status_code == 303
    with b.c.session_transaction() as sess:
        assert sess["portal_state"]["next"] == "/reports?next=//evil.example"
    r = b.c.get("/", environ_overrides={"PATH_INFO": "//evil.example/x"})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?")
    with b.c.session_transaction() as sess:
        assert sess["portal_state"]["next"] == "/evil.example/x"  # 只剩站內路徑


# ---------------------------------------------------------------- 來源檢查與 CSRF


def test_enter_origin_rules(papp, portal_browser):
    """/portal/enter 只接受 Origin 完全等於入口網址；其他來源沒有登入 → 閘門轉到入口並記「疑似異常連線」。"""
    for origin, extra in (("http://localhost", {}), ("https://t2.drs.test", {}), ("null", {}),
                          (None, {"Sec-Fetch-Site": "cross-site"}), (None, {}), ("https://drs.test.evil", {})):
        b = portal_browser()
        state, _ = b.start()
        token = b.mint("t1", state=state)
        headers = dict(extra)
        if origin:
            headers["Origin"] = origin
        ip = f"10.0.0.{len(headers) + (len(origin) if origin else 0)}"
        r = b.c.post("/portal/enter", data={"t": token}, headers=headers, environ_base={"REMOTE_ADDR": ip})
        # 跨來源（其他網站觸發）的 POST 不寫 session，直接到入口乾淨的登入頁；沒有 Origin 的照常建立 state
        cross = origin not in (None, "http://localhost") or extra  # 測試用戶端的網址是 http://localhost
        want = f"{PORTAL_TEST_URL}/login" if cross else f"{PORTAL_TEST_URL}/go/t1?"
        assert r.status_code == 303 and r.headers["Location"].startswith(want), (origin, extra)
    assert _rows(papp, __import__("app.models", fromlist=["UserSession"]).UserSession) == []
    rows = [d for _, d in _audits(papp, "suspicious_access") if "POST /portal/enter" in d]
    assert rows and all("未完成登入的 cookie" in d for d in rows)


def test_portal_origin_refused_on_other_posts(papp, portal_browser):
    b = portal_browser()
    b.enter(role="second_line", bo=True)
    b.get("/")
    for url in ("/logout", "/reports/new", "/admin/members/alert"):
        r = b.post(url, {}, headers={"Origin": PORTAL_TEST_URL})
        assert r.status_code == 403, url


def test_only_enter_is_csrf_exempt(papp):
    from app import csrf

    exempt = [ep for ep, fn in papp.view_functions.items() if f"{fn.__module__}.{fn.__name__}" in csrf._exempt_views]
    assert exempt == ["portal_entry.enter"]
    assert not csrf._exempt_blueprints


def test_enter_and_start_404_outside_portal_mode(app):
    c = app.test_client()
    assert c.get("/portal/start").status_code == 404
    assert c.get("/portal/enter?g=x").status_code == 404
    assert c.post("/portal/enter", data={"t": "x"}).status_code in (403, 404)


# ---------------------------------------------------------------- 移除與移到入口的頁面


def _state(client):
    with client.session_transaction() as sess:
        return dict(sess.get("portal_state") or {})


def test_login_pages_redirect_to_portal(papp, portal_browser):
    """沒有登入：本專案的 /login、/admin 與任何頁面都轉到入口 /go/t1（state 記住原本的頁面）；不接受密碼。"""
    c = papp.test_client()
    go = f"{PORTAL_TEST_URL}/go/t1?"
    r = c.get("/login?next=/archive")
    assert r.status_code == 303 and r.headers["Location"].startswith(go) and _q(r.headers["Location"])["bo"] == "0"
    assert _state(c)["next"] == "/archive"  # 舊的 /login?next= 書籤：進入後到那一頁
    r = c.get("/admin")
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "1" and _state(c)["next"] == ""
    r = c.post("/login", data={"username": "x", "password": "y"})
    assert r.status_code == 303 and r.headers["Location"].startswith(go)  # 不接受密碼
    r = c.get("/admin/settings/backup")
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "1"
    assert _state(c)["next"] == "/admin/settings/backup" and _state(c)["bo"] is True
    r = c.get("/reports")
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "0"
    r = c.get("/reports", headers={"Accept": "application/json"})
    assert r.status_code == 401 and r.get_json() == {"ok": False, "error": "請回入口重新登入",
                                                    "login": f"{PORTAL_TEST_URL}/login"}


def test_login_pages_for_logged_in_users(papp, portal_browser):
    """已登入：/login 到戰情室；/admin 以後台身分登入時到後台首頁，一般身分時回入口以後台身分重新進入。"""
    b = portal_browser()
    b.enter(role="second_line", bo=True)
    r = b.c.get("/login")
    assert r.status_code == 303 and r.headers["Location"] == "/"
    r = b.c.get("/admin")
    assert r.status_code == 302 and not r.headers["Location"].startswith(PORTAL_TEST_URL)
    f = portal_browser()
    f.enter(role="second_line", sub=2, usr="li.dahua", psid="psid-2")
    r = f.c.get("/admin?next=/admin/settings/")
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "1"
    assert _state(f.c)["next"] == "/admin/settings/" and _state(f.c)["bo"] is True


def test_moved_routes_404_and_tabs_hidden(papp, portal_browser):
    b = portal_browser()
    b.enter(role="second_line", sa=True, bo=True)
    html = b.get("/admin/settings/")
    assert "AD 驗證" not in html and "登入安全" not in html and "專案成員" in html
    assert "登入方式" in html and "平台入口（https://drs.test）" in html
    for url in ("/admin/settings/ldap", "/admin/settings/security"):
        assert b.c.get(url).status_code == 404, url
    for url in ("/admin/settings/ldap", "/admin/settings/ldap/test", "/admin/settings/security",
                "/admin/settings/security/unlock", "/admin/settings/security/revoke", "/admin/settings/local/create",
                "/admin/settings/local/1/password", "/admin/settings/local/1/disable", "/admin/users"):
        assert b.post(url, {"user_id": "1", "role": "viewer"}).status_code == 404, url


def test_members_page_read_only(papp, portal_browser, fake):
    _sync(papp, fake, [_member(1, "wang.xiaoming", "second_line", sa=True), _member(2, "li.dahua", "viewer")])
    b = portal_browser()
    b.enter(role="second_line", sa=True, bo=True)
    html = b.get("/admin/users")
    assert "專案成員" in html and "li.dahua" in html and "到入口管理帳號" in html
    assert f"{PORTAL_TEST_URL}/admin/accounts?project=t1" in html
    assert "調整角色、指派系統管理員、緊急帳號與 AD／登入設定由平台管理員在入口管理。" in html
    # 權限說明用入口版：專案的系統管理員不能調整角色、管理緊急帳號（在入口）；本機登入版的說法不出現
    assert "調整角色、指派系統管理員（在入口由平台管理員設定）" in html and "緊急帳號、AD 驗證與登入安全（在入口由平台管理員設定）" in html
    assert "本機緊急帳號（新增、改密碼、停用）" not in html and "請系統管理員開通" not in html
    assert "平台管理員在入口「帳號管理」指派的檔案管理員" in html
    assert 'name="role"' not in html and "/admin/settings/local" not in html and "強制登出（本專案）" not in html  # 只有自己登入
    # 另一個成員也登入 → 可以強制登出（只影響本專案）
    b2 = portal_browser()
    b2.enter(role="viewer", sub=2, usr="li.dahua", psid="psid-li")
    html = b.get("/admin/users")
    assert "強制登出（本專案）" in html
    import re

    ref = re.search(r'name="ref" value="([0-9a-f]+)"', html).group(1)
    r = b.post("/admin/members/revoke", {"ref": ref})
    assert r.status_code == 302
    assert b2.c.get("/archive").status_code == 303  # 回入口重新進入
    assert _audits(papp, "session_revoke")[-1][0] == "li.dahua"
    assert fake.calls_to("logout") == []  # 入口的登入不受影響
    # Teams 通知開關
    r = b.post("/admin/members/alert", {"present": "1"})
    assert r.status_code == 302
    from app import sysconf

    with _ctx(papp):
        assert sysconf.get("portal_alert_teams") is False
    # 不是系統管理員：403
    b3 = portal_browser()
    b3.enter(role="second_line", sub=3, usr="chen", psid="psid-c", bo=True)
    assert b3.c.get("/admin/users").status_code == 403


def test_no_waiting_guest_banner(papp, portal_browser, fake):
    from app import db
    from app.models import User

    with _ctx(papp):
        g = User(username="guest.one")
        g.set_role("guest")
        db.session.add(g)
        db.session.commit()
    b = portal_browser()
    b.enter(role="second_line", sa=True, bo=True)
    assert "等待開通" not in b.get("/") and "等待開通" not in b.get("/reports")


def test_guest_page_text(papp, portal_browser, fake):
    from app import db
    from app.models import User

    b = portal_browser()
    b.enter(role="viewer")
    with _ctx(papp):
        from sqlalchemy import update

        db.session.execute(update(User).where(User.username == "wang.xiaoming").values(role="guest"))
        db.session.commit()
    html = b.get("/welcome")
    assert "你在" in html and "沒有權限，或權限已被移除。請洽平台管理員。" in html and "回入口" in html


# ---------------------------------------------------------------- 每次請求向入口確認


@pytest.mark.parametrize("reason", ["logged_out", "expired", "disabled", "grant_removed", "gver_changed", "restored"])
def test_check_invalid_reenters(papp, portal_browser, fake, reason):
    from app.models import UserSession

    b = portal_browser()
    b.enter(role="second_line", bo=True)
    b.get("/")
    _clear_cache(papp)
    fake.set("check", {"valid": False, "reason": reason, "gver": 2, "rev": 1})
    r = b.c.get("/archive?x=1")
    assert r.status_code == 303
    loc = r.headers["Location"]
    # 後台的工作階段在一般頁面被撤銷：仍以後台身分重新進入；GET 不顯示「權限已變更」（內容沒有遺失）
    assert loc.startswith(f"{PORTAL_TEST_URL}/go/t1?") and _q(loc)["bo"] == "1"
    st = _state(b.c)
    assert st["next"] == "/archive?x=1" and st["bo"] is True and st["why"] == ""
    assert _rows(papp, UserSession) == []
    [(target, detail)] = _audits(papp, "portal_revoke")
    assert target == "wang.xiaoming" and reason in detail
    [(ip, detail)] = _audits(papp, "session_expired")
    assert ip == "127.0.0.1" and "入口已撤銷" in detail and "GET /archive（含查詢字串）" in detail
    # 只有這個瀏覽器第一次（沒有任何 cookie）進來那一次算疑似異常
    assert [d for _, d in _audits(papp, "suspicious_access") if "/archive" in d] == []


def test_check_invalid_post_and_xhr(papp, portal_browser, fake):
    b = portal_browser()
    b.enter(role="first_line")
    b.get("/")
    _clear_cache(papp)
    fake.set("check", {"valid": False, "reason": "gver_changed", "gver": 2, "rev": 1})
    r = b.post("/reports/new", {"report_date": "2026-12-01"})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?")
    st = _state(b.c)
    assert st["why"] == "changed" and st["next"] == ""
    # 重新進入後顯示「權限已變更」
    state = st["s"]
    fake.set("check", {"valid": True, "reason": "", "gver": 2, "rev": 1})
    _clear_cache(papp)
    r = b.c.post("/portal/enter", data={"t": b.mint("t1", state=state, gver=2)}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303
    assert "權限已變更，請重新操作。" in b.get("/")
    # XHR
    b2 = portal_browser()
    b2.enter(role="first_line", sub=2, usr="li.dahua", psid="psid-2")
    _clear_cache(papp)
    fake.set("check", {"valid": False, "reason": "logged_out", "gver": 1, "rev": 1})
    r = b2.c.get("/archive", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 401 and r.get_json() == {"ok": False, "error": "請回入口重新登入",
                                                    "login": f"{PORTAL_TEST_URL}/login"}
    assert "Set-Cookie" not in r.headers


def test_check_cache_two_seconds(papp, portal_browser, fake, monkeypatch):
    from app.portal import client

    t = [1000.0]
    monkeypatch.setattr(client, "_now", lambda: t[0])
    b = portal_browser()
    b.enter()
    _clear_cache(papp)
    n0 = len(fake.calls_to("check"))
    b.get("/archive")
    b.get("/archive")
    assert len(fake.calls_to("check")) == n0 + 1
    body = fake.calls_to("check")[-1]
    assert body == {"psid": "psid-test-0001", "sub": 1, "gver": 1}
    t[0] += 2.5
    b.get("/archive")
    assert len(fake.calls_to("check")) == n0 + 2


def test_grace_then_503(papp, portal_browser, fake):
    from app import db
    from app.models import UserSession

    b = portal_browser()
    b.enter(grace=300)
    _clear_cache(papp)
    fake.down = True
    html = b.get("/archive")
    assert "入口暫時無法連線。你已登入的工作階段可使用到" in html
    with _ctx(papp):
        row = UserSession.query.one()
        row.portal_ok_at = datetime.now() - timedelta(seconds=301)
        db.session.commit()
    r = b.c.get("/archive")
    assert r.status_code == 503 and "入口暫時無法確認登入狀態，請稍後再試。" in r.get_data(as_text=True)
    assert "重試" in r.get_data(as_text=True)
    assert len(_rows(papp, UserSession)) == 1  # 不刪除
    fake.down = False
    assert b.c.get("/archive").status_code == 200  # 入口恢復後繼續使用


def test_grace_timestamp_lag_is_bounded(papp, portal_browser, fake):
    """寬限時間從最後一次寫入的確認時間起算：寫入間隔最多寬限時間的 1/10，短寬限不會一停就登出。"""
    from app import db
    from app.models import UserSession

    b = portal_browser()
    b.enter(grace=30)
    with _ctx(papp):
        row = UserSession.query.one()
        row.portal_ok_at = datetime.now() - timedelta(seconds=5)
        db.session.commit()
    _clear_cache(papp)
    b.get("/archive")  # 確認成功：5 秒前的時間已超過 3 秒（30 // 10），更新
    with _ctx(papp):
        assert (datetime.now() - UserSession.query.one().portal_ok_at).total_seconds() < 2
    _clear_cache(papp)
    fake.down = True
    assert "入口暫時無法連線。你已登入的工作階段可使用到" in b.get("/archive")


def test_grace_zero_fails_closed(papp, portal_browser, fake):
    b = portal_browser()
    b.enter(grace=0)
    _clear_cache(papp)
    fake.down = True
    assert b.c.get("/archive").status_code == 503


def test_rev_change_requests_sync(papp, portal_browser, fake):
    from app import sysconf

    b = portal_browser()
    b.enter()
    _clear_cache(papp)
    fake.set("check", {"valid": True, "reason": "", "gver": 1, "rev": 5})
    b.get("/archive")
    with _ctx(papp):
        assert sysconf.get("portal_sync_request")


def test_portal_limits_from_ticket(papp, portal_browser):
    from app import db
    from app.models import UserSession

    b = portal_browser()
    b.enter(idle=600)
    with _ctx(papp):
        row = UserSession.query.one()
        row.last_seen = datetime.now() - timedelta(seconds=601)
        db.session.commit()
    assert b.c.get("/archive").status_code == 303
    b.enter(idle=600)
    with _ctx(papp):
        row = UserSession.query.one()
        row.abs_until = datetime.now() - timedelta(seconds=1)
        db.session.commit()
    assert b.c.get("/archive").status_code == 303


# ---------------------------------------------------------------- 成員名單同步


def test_roster_create_update_rename_and_demote(papp, fake):
    from app.models import User

    r = _sync(papp, fake, [_member(1, "wang.xiaoming", "second_line", sa=True, name="王小明", email="w@example.internal"),
                           _member(2, "li.dahua", "first_line"), _member(3, "chen", "viewer")], rev=3)
    assert r["ok"] and r["created"] == 3 and r["members"] == 3
    u = _user(papp, "wang.xiaoming")
    assert (u.portal_uid, u.role, u.sys_admin, u.display_name, u.email) == (1, "second_line", True, "王小明", "w@example.internal")
    from app import sysconf

    with _ctx(papp):
        assert sysconf.get("portal_rev_seen") == 3
    # 更新；同一個編號換了帳號名稱：不改名、不轉移（解除舊列的連結，另建新列）；移除 → 訪客
    r = _sync(papp, fake, [_member(1, "wang.xiaoming", "file_manager", sa=False, name="王小明"),
                           _member(2, "li.dahua2", "first_line"), _member(3, "chen", "viewer")], rev=4)
    assert r["ok"] and r["changed"] == 1 and r["created"] == 1 and r["demoted"] == 1
    old = _user(papp, "li.dahua")
    assert old.portal_uid is None and old.role == "guest" and _user(papp, "li.dahua2").portal_uid == 2
    assert old.id != _user(papp, "li.dahua2").id
    assert _user(papp, "wang.xiaoming").role == "file_manager" and not _user(papp, "wang.xiaoming").sys_admin
    r = _sync(papp, fake, [_member(1, "wang.xiaoming", "file_manager"), _member(2, "li.dahua2", "first_line")], rev=5)
    assert r["demoted"] == 1 and _user(papp, "chen").role == "guest"
    details = [d for _, d in _audits(papp, "portal_sync")]
    assert any("入口同步" in d and "訪客" in d for d in details)
    with _ctx(papp):
        assert User.query.filter_by(username="chen").count() == 1  # 不刪除


def test_roster_link_by_username_then_uid_and_conflict(papp, fake):
    from app import db
    from app.models import User

    with _ctx(papp):
        old = User(username="li.dahua", display_name="舊名")
        old.set_role("viewer")
        db.session.add(old)
        db.session.commit()
        old_id = old.id
    _sync(papp, fake, [_member(20, "li.dahua", "first_line")])
    u = _user(papp, "li.dahua")
    assert u.id == old_id and u.portal_uid == 20 and u.role == "first_line"
    # 另一個入口帳號用同一個名稱：衝突，不套用
    r = _sync(papp, fake, [_member(20, "li.dahua", "first_line"), _member(21, "li.dahua", "second_line")], rev=3)
    assert r["conflicts"] and "li.dahua" in r["conflicts"][0]
    assert _user(papp, "li.dahua").role == "first_line"


def test_reused_portal_uid_never_transfers_a_user(papp, fake, portal_browser):
    """入口還原或重新安裝後編號重複使用：專案的列不改名、資料不轉給另一個人；原本的人回來時依帳號名稱接回自己的列。"""
    from app.models import AuditLog

    _sync(papp, fake, [_member(11, "lee", "second_line"), _member(12, "wang", "first_line")], rev=2)
    lee_id = _user(papp, "lee").id
    # 進入票：入口的 11 號現在是 chen
    b = portal_browser()
    r = b.enter(sub=11, usr="chen", name="陳", role="first_line")
    assert r.status_code == 303
    lee, chen = _user(papp, "lee"), _user(papp, "chen")
    assert lee.id == lee_id and lee.portal_uid is None and lee.role == "second_line"
    assert chen.portal_uid == 11 and chen.id != lee_id
    assert any("解除與本帳號的連結" in d for t, d in _audits(papp, "portal_sync") if t == "lee")
    # lee 以新的編號回來：依帳號名稱接回原本的列
    _sync(papp, fake, [_member(11, "chen", "first_line"), _member(12, "wang", "first_line"),
                       _member(13, "lee", "second_line")], rev=3)
    assert _user(papp, "lee").id == lee_id and _user(papp, "lee").portal_uid == 13
    with _ctx(papp):
        assert AuditLog.query.filter(AuditLog.detail.contains("帳號改名")).count() == 0


def test_roster_epoch_change_relinks_by_username(papp, fake):
    """入口的帳號編號世代改變（還原、重新安裝）：先清除所有連結，再依帳號名稱重新連結（編號互換也不會錯接）。"""
    from app import members as mm, sysconf

    def sync(ms, rev, epoch):
        fake.set("members", {"rev": rev, "epoch": epoch, "members": ms})
        with _ctx(papp):
            return mm.sync()

    r = sync([_member(5, "lee", "second_line"), _member(6, "wang", "first_line")], 2, "e1")
    ids = {n: _user(papp, n).id for n in ("lee", "wang")}
    with _ctx(papp):
        assert sysconf.get("portal_epoch_seen") == "e1"
    r = sync([_member(6, "lee", "second_line"), _member(5, "wang", "first_line")], 3, "e2")
    assert r["ok"] and r["relinked"] == 2 and not r["conflicts"]
    assert _user(papp, "lee").id == ids["lee"] and _user(papp, "lee").portal_uid == 6
    assert _user(papp, "wang").id == ids["wang"] and _user(papp, "wang").portal_uid == 5
    assert _user(papp, "lee").role == "second_line"
    # 同一個世代沒有清除
    r = sync([_member(6, "lee", "second_line"), _member(5, "wang", "first_line")], 4, "e2")
    assert r["relinked"] == 0


def test_link_conflict_at_entry_requests_sync(papp, fake, portal_browser):
    from app import db, sysconf

    _sync(papp, fake, [_member(20, "li.dahua", "first_line")])
    with _ctx(papp):
        sysconf.put("portal_sync_request", "")
        db.session.commit()
    r = portal_browser().enter(sub=21, usr="li.dahua", role="first_line")
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=fail"
    with _ctx(papp):
        assert sysconf.get("portal_sync_request")


def test_project_local_accounts_not_demoted(papp, fake):
    """專案自己的本機緊急帳號（有密碼、沒有連結入口）不受入口名單影響，退回本機登入時仍可使用。"""
    from werkzeug.security import generate_password_hash

    from app import db
    from app.models import User

    with _ctx(papp):
        u = User(username="sysadmin", password_hash=generate_password_hash("a-very-long-pass"))
        u.set_role("admin")
        db.session.add(u)
        db.session.commit()
    r = _sync(papp, fake, [_member(1, "wang", "first_line")])
    assert r["ok"] and r["demoted"] == 0 and _user(papp, "sysadmin").role == "admin"


def test_disable_demotes_hashless_admin_rows_and_ad_login_refused(papp, fake, monkeypatch):
    """入口名單與救援連結建立的 admin 列沒有本機密碼：退回本機登入時改為訪客，同名的 AD 帳號也不能接手成系統管理員。"""
    from app import auth, db
    from app.models import User
    from app.portal_entry import create_rescue_link

    _sync(papp, fake, [_member(1, "platform-admin", "admin", kind="local"), _member(2, "wang", "second_line")])
    with papp.test_request_context():
        create_rescue_link(None, True, 10, issued_by="root")
    assert _user(papp, "platform-admin").role == "admin" and _user(papp, "rescue#host").role == "admin"
    # 切回本機登入之前（重新啟動與 portal-cutover 之間）：AD 登入也拒絕這些列
    papp.config["AUTH_MODE"] = "ldap"
    monkeypatch.setattr(auth, "ad_authenticate", lambda u, p, *a, **k: ("AD 同名", "x@example.internal"))
    with papp.test_request_context():
        assert auth._ad_login("platform-admin", "pw") is None
        assert auth._ad_login("rescue#host", "pw") is None
        assert auth._ad_login("wang", "pw").username == "wang"  # 一般 AD 帳號照常
        db.session.rollback()
    r = papp.test_cli_runner().invoke(args=["portal-cutover", "--disable"])
    assert r.exit_code == 0 and "platform-admin" in r.output
    for name in ("platform-admin", "rescue#host"):
        u = _user(papp, name)
        assert u.role == "guest" and not u.is_admin, name
    assert _user(papp, "wang").role == "second_line"
    with papp.test_request_context():
        u = auth._ad_login("platform-admin", "pw")
        assert u is not None and not u.is_admin  # 訪客：等系統管理員設定角色
        db.session.rollback()
    with _ctx(papp):
        assert User.query.filter(User.role == "admin", User.password_hash.is_(None)).count() == 0


def test_roster_admin_only_local_and_bad_rows(papp, fake):
    r = _sync(papp, fake, [_member(1, "ops", "admin", kind="ad"), _member(2, "sysops", "admin", kind="local"),
                           _member(3, "Bad User", "first_line"), _member(4, "g", "guest"), {"sub": "x"}])
    assert r["created"] == 1 and len(r["skipped"]) == 4
    assert _user(papp, "sysops").role == "admin" and _user(papp, "ops") is None


def test_roster_mass_demotion_guard(papp, fake):
    from app import sysconf

    _sync(papp, fake, [_member(i, f"user{i}", "first_line") for i in range(1, 6)], rev=2)
    r = _sync(papp, fake, [_member(1, "user1", "first_line")], rev=3)
    assert not r["ok"] and r["paused"] == 4 and "已暫停套用" in r["error"]
    assert _user(papp, "user2").role == "first_line"
    with _ctx(papp):
        assert sysconf.get("portal_rev_seen") == 2
        from app import doctor

        items = {i["name"]: i for i in doctor.run()}
    assert items["成員同步"]["status"] == "danger" and "portal-sync --force" in items["成員同步"]["fix"]
    r = _sync(papp, fake, [_member(1, "user1", "first_line")], rev=3, force=True)
    assert r["ok"] and r["demoted"] == 4 and _user(papp, "user2").role == "guest"


def test_roster_dlg08_and_session_revocation(papp, fake, portal_browser):
    from app import db
    from app.models import ApprovalDelegation, User, UserSession

    _sync(papp, fake, [_member(1, "wang.xiaoming", "file_manager"), _member(2, "li.dahua", "second_line")])
    with _ctx(papp):
        fm = User.query.filter_by(username="wang.xiaoming").one()
        sl = User.query.filter_by(username="li.dahua").one()
        db.session.add(ApprovalDelegation(principal_id=fm.id, delegate_id=sl.id, created_by_id=fm.id,
                                          start_date=datetime.now().date()))
        db.session.commit()
    b = portal_browser()
    b.enter(role="second_line", sub=2, usr="li.dahua", psid="psid-li")
    assert len(_rows(papp, UserSession)) == 1
    _sync(papp, fake, [_member(1, "wang.xiaoming", "file_manager"), _member(2, "li.dahua", "first_line")], rev=3)
    with _ctx(papp):
        assert ApprovalDelegation.query.one().revoked_at is not None
    assert _rows(papp, UserSession) == []  # 角色變更撤銷工作階段（security._on_flush）
    assert any("角色變更，自動撤銷代理" in d for _, d in _audits(papp, "delegation"))


def test_pickers_include_synced_members_and_exclude_guests(papp, fake):
    from app import approval, teams, xlsx_import

    _sync(papp, fake, [_member(1, "fm", "file_manager", email="fm@example.internal"),
                       _member(2, "sl", "second_line", email="sl@example.internal"),
                       _member(3, "fl", "first_line"), _member(4, "gone", "first_line")])
    _sync(papp, fake, [_member(1, "fm", "file_manager", email="fm@example.internal"),
                       _member(2, "sl", "second_line", email="sl@example.internal"), _member(3, "fl", "first_line")],
          rev=3)
    with _ctx(papp):
        assert [u.username for u in approval.approvers()] == ["fm"]
        assert [e for _, e in teams.mention_list()] == ["sl@example.internal"]
        assert xlsx_import._match_author("fl").username == "fl"
        assert xlsx_import._match_author("gone") is None


def test_elevation_alert(papp, fake):
    from app import db, teams
    from app.models import TeamsMessage

    with _ctx(papp):
        teams.set_webhook("https://example.internal/workflow")
        db.session.commit()
    _sync(papp, fake, [_member(1, "wang", "first_line")])
    assert _audits(papp, "portal_privilege") == []
    _sync(papp, fake, [_member(1, "wang", "second_line", sa=True)], rev=3)
    [(target, detail)] = _audits(papp, "portal_privilege")
    assert target == "wang" and "一線使用者 → 二線管理員・系統管理員" in detail
    with _ctx(papp):
        [m] = TeamsMessage.query.all()
        assert m.event == "portal_alert" and "入口變更權限" in json.loads(m.values)["text"]
    _sync(papp, fake, [_member(1, "wang", "second_line", sa=True), _member(2, "boss", "admin", kind="local")], rev=4)
    assert len(_audits(papp, "portal_privilege")) == 2


def test_teams_fixed_event_sends(papp, monkeypatch):
    from app import db, teams

    sent = []
    monkeypatch.setattr(teams, "post", lambda url, payload: sent.append(payload))
    with _ctx(papp):
        teams.set_webhook("https://example.internal/workflow")
        teams.enqueue_text("入口權限提升", "入口變更權限：王小明")
        db.session.commit()
        assert teams.flush() == 1
    assert "入口變更權限：王小明" in json.dumps(sent, ensure_ascii=False)


def test_maint_tick_syncs_every_five_minutes(papp, fake):
    from app import maint, sysconf
    from app.models import EntryTicket

    fake.set("members", {"rev": 9, "members": [_member(1, "wang", "first_line")]})
    now = datetime.now()
    with _ctx(papp):
        from app import db

        db.session.add(EntryTicket(jti="a" * 22, exp=now - timedelta(days=2)))
        db.session.add(EntryTicket(jti="b" * 22, exp=now))
        db.session.commit()
        assert maint.portal_tick(now) is True
        assert sysconf.get("portal_rev_seen") == 9
        assert maint.portal_tick(now + timedelta(minutes=1)) is False
        assert maint.portal_tick(now + timedelta(minutes=6)) is True
        assert [t.jti for t in EntryTicket.query.all()] == ["b" * 22]


# ---------------------------------------------------------------- 身分確認（入口）


def _closed_report(app):
    from app import db
    from app.models import Report, User

    with _ctx(app):
        u = User.query.filter_by(username="wang.xiaoming").one()
        r = Report(report_date=datetime(2026, 11, 2).date(), doc_no="DOC-T1-001", contractor_doc_no="C-001",
                   status="closed", author_id=u.id)
        db.session.add(r)
        db.session.commit()
        return r.id


@pytest.mark.parametrize("answer,text,audited", [
    ({"ok": False, "error": "bad"}, "帳號或密碼錯誤，未刪除任何檔案。", "帳號或密碼錯誤"),
    ({"ok": False, "error": "locked", "minutes": 7}, "嘗試次數過多，請 7 分鐘後再試。", None),
    ({"ok": False, "error": "not_self"}, "帳號必須是目前登入的您本人", "帳號必須是"),
    ("down", "入口暫時無法連線，無法確認身分，操作未執行。", "入口無法連線"),
])
def test_reauth_failures(papp, portal_browser, fake, answer, text, audited):
    b = portal_browser()
    b.enter(role="file_manager", sa=True, bo=True)
    rid = _closed_report(papp)
    b.get(f"/reports/{rid}")
    if answer == "down":
        from app.portal.client import PortalUnavailable

        fake.set("reauth", PortalUnavailable("down"))
    else:
        fake.set("reauth", answer)
    r = b.post(f"/reports/{rid}/delete", {"auth_username": "wang.xiaoming", "auth_password": "pw"})
    assert r.status_code == 302
    html = b.get(f"/reports/{rid}")
    assert text in html
    rows = _audits(papp, "delete_auth_fail")
    if audited:
        assert rows and audited in rows[-1][1]
    else:
        assert rows == []
    body = fake.calls_to("reauth")[-1]
    assert body["purpose"] == "delete_report" and body["psid"] == "psid-test-0001" and body["username"] == "wang.xiaoming"


def test_reauth_ok_and_self_check(papp, portal_browser, fake):
    b = portal_browser()
    b.enter(role="file_manager", sa=True, bo=True)
    rid = _closed_report(papp)
    html = b.get(f"/reports/{rid}")
    assert "請輸入你本人的帳號與密碼（AD 帳號用 AD 密碼；平台緊急帳號用入口的本機密碼）" in html
    r = b.post(f"/reports/{rid}/delete", {"auth_username": "someone.else", "auth_password": "pw"})
    assert fake.calls_to("reauth") == []  # 不是本人：不送到入口
    assert "帳號必須是目前登入的您本人" in b.get(f"/reports/{rid}")
    r = b.post(f"/reports/{rid}/delete", {"auth_username": "wang.xiaoming", "auth_password": "pw"})
    assert r.status_code == 302
    from app.models import Report

    assert _rows(papp, Report, id=rid) == []


def test_reauth_refused_for_rescue(papp, portal_browser):
    from app.portal_entry import create_rescue_link

    with papp.test_request_context():
        url, row, user = create_rescue_link(admin=True, minutes=10, issued_by="tester")
    token = url.rsplit("/", 1)[1]
    b = portal_browser()
    b.get(f"/portal/rescue/{token}")
    r = b.post(f"/portal/rescue/{token}")
    assert r.status_code == 303
    html = b.get("/admin/settings/backup")
    import re

    assert re.search("主機救援登入（由主機管理員以 root 指令產生），\\d\\d:\\d\\d 自動登出。", html)
    with papp.test_request_context():
        from flask import g

        from app.auth import confirm_identity

        g.session_via = "rescue"
        err = confirm_identity("還原", "restore_auth_fail")
    assert err.startswith("救援登入不能執行需要確認身分的操作；還原請改用主機指令 sudo rallydrs --project t1 restore")


# ---------------------------------------------------------------- 登出


def test_global_logout(papp, portal_browser, fake):
    from app.models import UserSession

    b = portal_browser()
    b.enter(role="second_line", bo=True)
    html = b.get("/")
    assert f'href="{PORTAL_TEST_URL}/">入口</a>' in html
    r = b.post("/logout")
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/admin?m=bye"
    assert fake.calls_to("logout") == [{"psid": "psid-test-0001"}]
    assert _rows(papp, UserSession) == []
    b2 = portal_browser()
    b2.enter(role="first_line", sub=2, usr="li", psid="psid-2")
    b2.get("/")
    fake.down = True
    r = b2.post("/logout")  # 入口連不上也要登出本專案
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=bye"


# ---------------------------------------------------------------- 主機救援連結


def test_rescue_link_flow(papp, portal_browser, fake):
    from app import db
    from app.models import RescueToken, UserSession
    from app.portal_entry import create_rescue_link

    with papp.test_request_context():
        url, row, user = create_rescue_link(minutes=10, issued_by="tester")
        assert url.startswith("https://t1.drs.test/portal/rescue/") and user.username == "rescue#host"
        with pytest.raises(ValueError):
            create_rescue_link(minutes=61)
        with pytest.raises(ValueError):
            create_rescue_link(username="nobody")
    token = url.rsplit("/", 1)[1]
    with _ctx(papp):
        stored = RescueToken.query.one()
        assert stored.token_hash != token and len(stored.token_hash) == 64
    b = portal_browser()
    for _ in range(2):  # GET 不消耗
        html = b.get(f"/portal/rescue/{token}")
        assert "主機救援登入：以 主機救援登入 進入" in html and "此連結只能使用一次" in html
    r = b.post(f"/portal/rescue/{token}")
    assert r.status_code == 303
    fake.down = True  # 救援工作階段不向入口確認
    n = len(fake.calls)
    html = b.get("/")
    assert "主機救援登入（由主機管理員以 root 指令產生）" in html and len(fake.calls) == n
    [s] = _rows(papp, UserSession)
    assert s.via == "rescue" and s.backoffice is False and s.abs_until <= datetime.now() + timedelta(minutes=10)
    # 第二次使用：無效（沒有登入 → 閘門轉到入口並記錄；token 不出現在紀錄中）
    b2 = portal_browser()
    b2.get(f"/portal/rescue/{token}", status=303)
    b2.get("/csrf-token", status=303)
    assert b2.c.post(f"/portal/rescue/{token}", data={"csrf_token": "x"}).status_code == 303
    assert not any(token in d for _, d in _audits(papp, "suspicious_access"))
    assert any("/portal/rescue/…" in d for _, d in _audits(papp, "suspicious_access"))
    # 已登入的人開用過的連結：說明頁
    b.get(f"/portal/rescue/{token}", status=400)
    assert [t for t, _ in _audits(papp, "rescue_link")] == ["rescue#host"]
    assert len(_audits(papp, "rescue_login")) == 1
    # 到期
    with _ctx(papp):
        s = UserSession.query.one()
        s.abs_until = datetime.now() - timedelta(seconds=1)
        db.session.commit()
    assert b.c.get("/archive").status_code == 303
    # 過期的連結
    with papp.test_request_context():
        url2, _, _ = create_rescue_link(minutes=1, issued_by="tester")
    with _ctx(papp):
        RescueToken.query.filter(RescueToken.used_at.is_(None)).update(
            {"expires_at": datetime.now() - timedelta(seconds=1)})
        db.session.commit()
    portal_browser().get("/portal/rescue/" + url2.rsplit("/", 1)[1], status=303)


def test_rescue_link_works_in_ldap_mode(app):
    from app.portal_entry import create_rescue_link

    with app.test_request_context():
        url, row, user = create_rescue_link(admin=True, minutes=5, issued_by="tester")
    token = url.rsplit("/", 1)[1]
    c = app.test_client()
    html = c.get(f"/portal/rescue/{token}").get_data(as_text=True)
    import re

    tok = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = c.post(f"/portal/rescue/{token}", data={"csrf_token": tok})
    assert r.status_code == 303 and r.headers["Location"] == "/admin/settings/"
    assert c.get("/admin/settings/").status_code == 200


# ---------------------------------------------------------------- 還原、健康檢查、主機指令


def test_restore_requests_sync_and_wipes(papp, fake, tmp_path):
    from app import backup, db, sysconf
    from app.models import EntryTicket

    runner = papp.test_cli_runner()
    with _ctx(papp):
        name, _ = backup.create("manual", None)
        db.session.add(EntryTicket(jti="c" * 22, exp=datetime.now()))
        sysconf.put("portal_sync_request", "")
        db.session.commit()
    r = runner.invoke(args=["restore-backup", name])
    assert r.exit_code == 0, r.output
    with _ctx(papp):
        assert sysconf.get("portal_sync_request")
        assert EntryTicket.query.count() == 0


def test_doctor_items(papp, fake, portal_keys):
    from app import doctor, sysconf

    _sync(papp, fake, [_member(1, "wang", "second_line", sa=True)])
    with _ctx(papp):
        items = {i["name"]: i for i in doctor.run()}
    assert items["驗證模式"]["status"] == "ok" and "平台入口" in items["驗證模式"]["detail"]
    assert items["入口金鑰"]["status"] == "ok" and portal_keys["t1"].kid in items["入口金鑰"]["detail"]
    assert items["入口連線"]["status"] == "ok"
    assert items["成員同步"]["status"] == "ok"
    assert items["系統管理員"]["status"] == "ok"
    assert items["入口網域"]["status"] == "ok"
    assert items["入口授權異動"]["status"] == "event"
    assert "AD 設定" not in items
    fake.set("hello", {"protocols": [2], "version": "9"})
    with _ctx(papp):
        sysconf.put("portal_last_sync", (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds"))
        sysconf.put("portal_last_sync_result", {"ok": True, "at": (datetime.now() - timedelta(hours=2)).isoformat(),
                                                "conflicts": ["x：衝突"]})
        items = {i["name"]: i for i in doctor.run()}
    assert items["入口連線"]["status"] == "fail" and items["成員同步"]["status"] == "alert"
    assert items["帳號連結衝突"]["status"] == "alert"
    fake.down = True
    portal_keys.pub_file("t1").with_name("leak.key").write_text("-----BEGIN PRIVATE KEY-----\nx\n")
    with _ctx(papp):
        items = {i["name"]: i for i in doctor.run()}
    assert items["入口連線"]["status"] == "fail" and items["入口金鑰"]["status"] == "fail"
    assert "sudo rallydrs portal rotate-key --project t1" in items["入口金鑰"]["fix"]
    portal_keys.pub_file("t1").with_name("leak.key").unlink()
    portal_keys.pub_file("t1").write_text("not a key\n")
    with _ctx(papp):
        items = {i["name"]: i for i in doctor.run()}
    assert items["入口金鑰"]["status"] == "fail" and items["入口金鑰"]["fix"] == "sudo rallydrs portal enroll --project t1"


def test_cli_portal_info_and_exports(papp):
    from app import db
    from app.models import User
    from werkzeug.security import generate_password_hash

    runner = papp.test_cli_runner()
    info = json.loads(runner.invoke(args=["portal-info"]).output)
    assert info["code"] == "t1" and info["protocols"] == [1] and info["auth_mode"] == "portal"
    assert info["install_id"] == "test-install-id" and "member" not in info["ROLE_LABELS"]
    assert "guest" in info["ASSIGNABLE_ROLES"] and info["PERMISSION_MATRIX"] and info["MATRIX_ROLES"]
    cfg = json.loads(runner.invoke(args=["export-login-config"]).output)
    assert {"ldap_url", "login_fail_user", "session_max_hours"} <= set(cfg)
    with _ctx(papp):
        u = User(username="sysadmin", password_hash=generate_password_hash("a-very-long-pass"))
        u.set_role("admin")
        d = User(username="old#disabled", password_hash=generate_password_hash("x" * 12))
        d.set_role("admin")
        db.session.add_all([u, d])
        db.session.commit()
    acc = {a["username"]: a for a in json.loads(runner.invoke(args=["export-accounts"]).output)["accounts"]}
    assert acc["sysadmin"]["kind"] == "local" and acc["sysadmin"]["password_hash"].startswith(("scrypt:", "pbkdf2:"))
    assert acc["old#disabled"]["password_hash"] is None


def test_cli_cutover_sync_and_refusals(papp, fake, portal_browser):
    from app import sysconf
    from app.models import UserSession

    b = portal_browser()
    b.enter()
    runner = papp.test_cli_runner()
    r = runner.invoke(args=["portal-cutover", "--enable"])
    assert r.exit_code == 0 and "1 筆" in r.output
    assert _rows(papp, UserSession) == []
    with _ctx(papp):
        assert sysconf.get("portal_sync_request")
    assert _audits(papp, "auth_mode")[-1][0] == "portal"
    fake.set("members", {"rev": 2, "members": [_member(1, "wang", "first_line")]})
    r = runner.invoke(args=["portal-sync"])
    assert r.exit_code == 0 and "成員 1 位" in r.output
    fake.down = True
    r = runner.invoke(args=["portal-sync"])
    assert r.exit_code != 0 and "入口無法連線" in r.output
    r = runner.invoke(args=["portal-sync", "--queue"])
    assert r.exit_code == 0
    for args in (["create-admin", "--username", "x", "--password", "a-very-long-pass"], ["grant-admin", "--username", "wang"]):
        r = runner.invoke(args=args)
        assert r.exit_code != 0 and "已移到入口：sudo rallydrs portal flask" in r.output
    r = runner.invoke(args=["create-admin", "--if-missing", "--password", "a-very-long-pass"])
    assert r.exit_code == 0 and "已移到入口" in r.output
    r = runner.invoke(args=["audit-host", "--action", "key_rotate", "--detail", "kid abc"])
    assert r.exit_code == 0 and _audits(papp, "key_rotate")


def test_cli_rescue_link_and_entries(papp, portal_browser):
    runner = papp.test_cli_runner()
    r = runner.invoke(args=["rescue-link", "--minutes", "5"])
    assert r.exit_code == 0 and "https://t1.drs.test/portal/rescue/" in r.output
    r = runner.invoke(args=["rescue-link", "--minutes", "61"])
    assert r.exit_code != 0
    b = portal_browser()
    b.enter()
    out = runner.invoke(args=["portal-entries", "--since", "2000-01-01T00:00:00"]).output.strip().splitlines()
    assert len(out) == 1 and len(out[0].split("\t")[1]) == 32


def test_healthz_reports_protocols(papp):
    assert papp.test_client().get("/healthz").get_json() == {"status": "ok", "project": "t1",
                                                              "portal_protocols": [1], "auth_mode": "portal"}


# ---------------------------------------------------------------- 啟動檢查


@pytest.mark.parametrize("env,missing", [
    ({"DR_PORTAL_URL": ""}, "DR_PORTAL_URL"),
    ({"DR_PORTAL_URL": "http://drs.test"}, "DR_PORTAL_URL"),
    ({"DR_PORTAL_URL": "https://drs.test/path"}, "DR_PORTAL_URL"),
    ({"DR_PORTAL_PUBKEY_FILE": "/nonexistent/portal.pub"}, "找不到入口公鑰檔"),
    ({"DR_PORTAL_SOCKET": ""}, "DR_PORTAL_SOCKET"),
])
def test_startup_guard(papp, monkeypatch, env, missing):
    from app import create_app

    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(RuntimeError) as e:
        create_app()
    assert "AUTH_MODE=portal 需要 DR_PORTAL_URL、DR_PORTAL_PUBKEY_FILE、DR_PORTAL_SOCKET" in str(e.value)
    assert missing in str(e.value) and "portal-enable" in str(e.value)


def test_portal_matrix_wording():
    """入口版權限表：「日報」各列與本機登入版完全相同，只改寫「系統」各列與附註；專案角色在入口設定，所有角色都不能在專案調整。"""
    from app import approval as perm

    local, portal = dict(perm.PERMISSION_MATRIX), dict(perm.PORTAL_PERMISSION_MATRIX)
    assert list(local) == list(portal) and local["日報"] == portal["日報"]
    rows = dict(portal["系統"])
    assert rows["調整角色、指派系統管理員（在入口由平台管理員設定）"] == "nnnnnn"
    assert rows["緊急帳號、AD 驗證與登入安全（在入口由平台管理員設定）"] == "nnnnnn"
    assert all(len(v) == len(perm.MATRIX_ROLES) for _, v in portal["系統"])
    assert len(perm.PORTAL_MATRIX_NOTES) == len(perm.MATRIX_NOTES)
    assert not any("本機緊急帳號" in n or "請系統管理員開通" in n for n in perm.PORTAL_MATRIX_NOTES)
