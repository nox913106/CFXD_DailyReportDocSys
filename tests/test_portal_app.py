"""平台入口本身（DR_KIND=portal）：沒有文件格式設定檔、只開放 PORTAL_ENDPOINTS（url_map 逐一檢查）、
登入（平台帳號、停用、平台管理員群組、後台資格）、專案卡片、進入專案（/go → 進入票 → 專案接受）、
帳號管理（權限、版本號、保護、稽核）、維護服務不做專案工作、匯入帳號與登入設定、主機指令。
"""

import json
import re
from datetime import datetime, timedelta

import pytest
from werkzeug.security import generate_password_hash

from conftest import PORTAL_TEST_IID, PORTAL_TEST_URL, make_project_portal_app, registry_fragment, write_fragment

PW = "a-very-long-pass"


# ---------------------------------------------------------------- 共用


class P:
    """入口的瀏覽器。"""

    def __init__(self, app):
        self.app = app
        self.c = app.test_client()
        self.tok = None

    def page(self, url, status=200):
        r = self.c.get(url, follow_redirects=False)
        assert r.status_code == status, (url, r.status_code, r.headers.get("Location"))
        html = r.get_data(as_text=True)
        m = re.search(r'name="csrf-token" content="([^"]+)"', html)
        if m:
            self.tok = m.group(1)
        return html

    def post(self, url, data=None, **kw):
        if self.tok is None:
            self.page("/login")
        data = dict(data or {})
        data.setdefault("csrf_token", self.tok)
        return self.c.post(url, data=data, **kw)

    def login(self, username, front=False, local=False, password=PW):
        url = "/login" if front else "/admin"
        self.page(url)
        data = {"username": username, "password": password}
        if not front:
            data["method"] = "local" if local else "ad"
        return self.post(url, data)

    def reauth(self, username, password=PW):
        return {"auth_username": username, "auth_password": password}


def _ctx(app):
    return app.app_context()


def _mk(app, username, role="member", sa=False, local=False, grants=None, name=None, disabled=False):
    """建立入口帳號；grants = {專案: (角色, 系統管理員)}。回傳 id。"""
    from app import db
    from app.models import PortalGrant, User

    with _ctx(app):
        u = User(username=username, display_name=name or username, kind="local" if local else "ad")
        u.set_role("admin" if local else role)
        u.sys_admin = sa
        if local:
            u.password_hash = generate_password_hash(PW)
        if disabled:
            u.disabled_at = datetime.now()
        db.session.add(u)
        db.session.flush()
        for code, (r, s) in (grants or {}).items():
            db.session.add(PortalGrant(user_id=u.id, project=code, role=r, sys_admin=s))
        db.session.commit()
        return u.id


def _audits(app, action):
    from app.models import AuditLog

    with _ctx(app):
        return [(a.target, a.detail) for a in AuditLog.query.filter_by(action=action).order_by(AuditLog.id)]


def _grant(app, uid, code):
    from app.models import PortalGrant

    with _ctx(app):
        g = PortalGrant.query.filter_by(user_id=uid, project=code).first()
        return None if g is None else (g.role, g.sys_admin, g.gver)


def _rev(app, code):
    from app import db
    from app.models import PortalProject

    with _ctx(app):
        row = db.session.get(PortalProject, code)
        return row.rev if row else 1


def _user(app, username):
    from app import db
    from app.models import User

    with _ctx(app):
        u = User.query.filter_by(username=username).first()
        if u is not None:
            db.session.expunge(u)
        return u


def _touch(app, code):
    """專案最近有連線（卡片不顯示「狀態未知」）。"""
    from app import db
    from app.models import PortalProject

    with _ctx(app):
        row = db.session.get(PortalProject, code) or PortalProject(code=code)
        row.last_check_at = datetime.now()
        db.session.add(row)
        db.session.commit()


@pytest.fixture
def admin(portal_app):
    """平台管理員（AD 群組成員），以後台身分登入。"""
    _mk(portal_app, "li.dahua", sa=True, name="李大華")
    b = P(portal_app)
    r = b.login("li.dahua")
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/settings/"), r.headers.get("Location")
    return b


# ---------------------------------------------------------------- 啟動與頁面範圍


def test_boots_without_profile(portal_app, tmp_path, make_database, portal_keys, monkeypatch):
    from app import create_app

    assert portal_app.extensions["profile"] is None and portal_app.jinja_env.globals["PROFILE"] is None
    r = portal_app.test_client().get("/healthz")
    assert r.get_json() == {"status": "ok", "project": "portal", "kind": "portal"}
    # 設定檔代號不存在也能啟動（入口不載入設定檔）；專案則拒絕
    url = make_database()
    for k, v in {"DR_KIND": "portal", "DR_PROJECT": "portal", "AUTH_MODE": "dev", "FLASK_DEBUG": "1",
                 "DATABASE_URL": url, "DR_PROFILE": "nosuchprofile"}.items():
        monkeypatch.setenv(k, v)
    app = create_app()
    with app.app_context():
        from app import naming, sysconf
        from app.seed import run_seed

        assert naming.project_name() == "平台入口"
        assert sysconf.get("mail_subject") == sysconf.DEFAULTS["mail_subject"]  # 設定檔預設值改用 DEFAULTS
        assert run_seed() == [] or all("install_id" in d for d in run_seed())
    monkeypatch.setenv("DR_KIND", "project")
    monkeypatch.setenv("DR_PROJECT", "t9")
    with pytest.raises(Exception):
        create_app()
    # 入口不能用 AUTH_MODE=portal；保留代號不能當專案
    monkeypatch.setenv("DR_KIND", "portal")
    monkeypatch.setenv("DR_PROJECT", "portal")
    monkeypatch.setenv("AUTH_MODE", "portal")
    with pytest.raises(RuntimeError):
        create_app()


def _url_for_rule(rule):
    args = {}
    for name, conv in rule._converters.items():
        args[name] = 1 if type(conv).__name__ in ("IntegerConverter", "_Int4Converter") else "x"
    return rule.build(args, append_unknown=False)[1]


def test_allowlist_sweep(portal_app, admin):
    """入口只開放 PORTAL_ENDPOINTS：url_map 上其他每一個頁面（每一種方法）都是 404，即使是平台管理員。"""
    from app.portal import PORTAL_ENDPOINTS, allowed

    portal_app.config["WTF_CSRF_ENABLED"] = False
    checked, leaks = 0, []
    for rule in portal_app.url_map.iter_rules():
        if allowed(rule.endpoint):
            continue
        url = _url_for_rule(rule)
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            try:  # 同一個網址由入口的頁面處理（例如 / → portal.cards）：不算專案頁面
                hit = portal_app.url_map.bind("localhost").match(url, method=method)[0]
            except Exception:
                hit = rule.endpoint
            if allowed(hit):
                continue
            r = admin.c.open(url, method=method)
            checked += 1
            if r.status_code != 404:
                leaks.append((rule.endpoint, method, url, r.status_code))
    assert not leaks, leaks
    assert checked > 60
    # 專案的頁面都在 url_map 中（重用的樣板 url_for 不會失敗），但不在允許清單
    eps = {r.endpoint for r in portal_app.url_map.iter_rules()}
    assert {"views.warroom", "views.users", "editors.edit_basic", "settings.pdf", "portal_entry.enter",
            "portal_entry.start"} <= eps | {"editors.edit_basic"}
    assert not {"views.warroom", "views.users", "settings.pdf", "settings.delivery_test", "settings.warroom",
                "portal_entry.enter", "portal_entry.start", "views.index"} & set(PORTAL_ENDPOINTS)
    # 開放的分頁可以開（§9.3 的 13 個分頁）
    for url in ("/admin/settings/", "/admin/settings/ldap", "/admin/settings/security", "/admin/audit",
                "/admin/settings/backup", "/admin/settings/tls", "/admin/accounts", "/admin/settings/projects",
                "/admin/settings/delegations-overview", "/admin/settings/delivery", "/admin/settings/ai",
                "/admin/settings/sysinfo", "/admin/settings/versions", "/"):
        admin.page(url)


def test_project_routes_404_even_anonymous(portal_app):
    c = portal_app.test_client()
    for url in ("/reports", "/admin/users", "/welcome", "/portal/start", "/admin/settings/pdf", "/archive"):
        assert c.get(url).status_code == 404, url
    assert c.post("/portal/enter", data={"t": "x"}).status_code in (403, 404)


# ---------------------------------------------------------------- 登入


def test_front_login_creates_member_and_pending_page(portal_app):
    from app.models import User

    b = P(portal_app)
    r = b.login("wang.xiaoming", front=True)
    assert r.status_code == 302
    u = _user(portal_app, "wang.xiaoming")
    assert u.role == "member" and u.kind == "ad" and not u.sys_admin
    html = b.page("/")
    assert "帳號已建立，等待平台管理員開通專案權限。" in html
    with _ctx(portal_app):
        assert User.query.filter_by(username="wang.xiaoming").one().role_label == "平台帳號"
    # 登出：入口登入頁顯示「已登出所有專案。」
    r = b.post("/logout")
    assert r.status_code == 303 and r.headers["Location"] == "/login"  # 乾淨網址；提示用 flash
    assert "已登出所有專案。" in b.page(r.headers["Location"])


def test_disabled_account_refused(portal_app):
    _mk(portal_app, "wang.xiaoming", disabled=True, grants={"t1": ("first_line", False)})
    b = P(portal_app)
    r = b.login("wang.xiaoming", front=True)
    assert r.status_code == 200 and "帳號已停用，請洽平台管理員。" in r.get_data(as_text=True)
    assert any("帳號已停用" in d for _, d in _audits(portal_app, "login_fail"))
    r = b.login("wang.xiaoming")
    assert "帳號已停用" in r.get_data(as_text=True)


def _fake_ad(monkeypatch, app, member):
    """假的 AD：member = {帳號: {群組 DN（小寫）}}；Connection 依搜尋條件中的群組回答。"""
    from app import auth, db, sysconf

    class Entry:
        displayName = mail = None

    class FakeConn:
        def __init__(self, server, user=None, password=None, auto_bind=False):
            self.user, self.entries = (user or "").split("@")[0], []
            if password == "wrong":
                from ldap3.core.exceptions import LDAPBindError

                raise LDAPBindError("invalidCredentials")

        def search(self, base, flt, scope, attributes=None):
            groups = {g.lower() for g in re.findall(r"1941:=([^)]*)\)", flt)}
            ok = not groups or groups & member.get(self.user, set())
            self.entries = [Entry()] if ok else []

        def unbind(self):
            pass

    monkeypatch.setattr(auth, "Connection", FakeConn)
    import socket

    class FakeSock:
        def close(self):
            pass

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: FakeSock())
    app.config["AUTH_MODE"] = "ldap"
    with _ctx(app):
        for k, v in {"ldap_url": "ldaps://dc.ad.test:636", "ad_domain": "ad.test", "ldap_base_dn": "DC=ad,DC=test",
                     "ldap_required_group": ""}.items():
            sysconf.put(k, v)
        db.session.commit()


G1 = "CN=DRS-Platform-Admins,OU=Groups,DC=ad,DC=test"
G2 = "CN=Other-Admins,OU=Groups,DC=ad,DC=test"


def test_platform_group_sets_sys_admin(portal_app, monkeypatch):
    from app import db, sysconf
    from app.models import UserSession

    member = {"li.dahua": {G1.lower()}, "wang.xiaoming": set()}
    _fake_ad(monkeypatch, portal_app, member)
    with _ctx(portal_app):
        sysconf.put("platform_admin_group", [G1])
        db.session.commit()
    a = P(portal_app)
    r = a.login("li.dahua")
    assert r.headers["Location"].endswith("/admin/settings/")
    assert _user(portal_app, "li.dahua").sys_admin
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    assert not _user(portal_app, "wang.xiaoming").sys_admin
    # 離開群組：下一次登入不再是平台管理員，其他工作階段撤銷
    member["li.dahua"] = set()
    c = P(portal_app)
    r = c.login("li.dahua")
    assert "你沒有後台權限。" in r.get_data(as_text=True)
    c.login("li.dahua", front=True)
    assert not _user(portal_app, "li.dahua").sys_admin
    with _ctx(portal_app):
        assert UserSession.query.filter_by(user_id=_user(portal_app, "li.dahua").id).count() == 1
    assert a.c.get("/admin/settings/").status_code == 303  # 舊的後台工作階段已失效


def test_platform_group_cleared_or_changed_removes_ad_admins(portal_app, monkeypatch):
    """群組清除或改變後，原本的 AD 平台管理員不再是平台管理員（後台工作階段撤銷；重新登入時依新群組判斷）。"""
    from app import db, sysconf
    from app.models import User

    member = {"li.dahua": {G1.lower()}, "wang.xiaoming": {G1.lower(), G2.lower()}}
    _fake_ad(monkeypatch, portal_app, member)
    with _ctx(portal_app):
        sysconf.put("platform_admin_group", [G1])
        db.session.commit()
    _mk(portal_app, "platform-admin", local=True)
    li, wang = P(portal_app), P(portal_app)
    assert li.login("li.dahua").headers["Location"].endswith("/admin/settings/")
    assert wang.login("wang.xiaoming").headers["Location"].endswith("/admin/settings/")
    # 平台緊急帳號把群組改成 G2：li.dahua 立即失去後台；wang.xiaoming 重新登入後依 G2 恢復
    e = P(portal_app)
    e.login("platform-admin", local=True)
    e.page("/admin/settings/ldap")
    form = {"ldap_url": "ldaps://dc.ad.test:636", "ad_domain": "ad.test", "ldap_base_dn": "DC=ad,DC=test",
            "ldap_required_group": "", "ldap_timeout": "5", "login_suffix": "", "platform_admin_group": G2}
    r = e.post("/admin/settings/ldap", {**form, **e.reauth("platform-admin")})
    assert r.status_code == 302
    assert not _user(portal_app, "li.dahua").sys_admin and not _user(portal_app, "wang.xiaoming").sys_admin
    assert li.c.get("/admin/settings/").status_code == 303 and wang.c.get("/admin/settings/").status_code == 303
    assert any("2 位 AD 平台管理員需重新登入" in d for _, d in _audits(portal_app, "platform_group"))
    assert "你沒有後台權限。" in P(portal_app).login("li.dahua").get_data(as_text=True)
    assert P(portal_app).login("wang.xiaoming").headers["Location"].endswith("/admin/settings/")
    # 清除群組：AD 帳號一律不是平台管理員（即使登入時沒有群組可比對）
    r = e.post("/admin/settings/ldap", {**form, "platform_admin_group": "", **e.reauth("platform-admin")})
    assert r.status_code == 302
    with _ctx(portal_app):
        assert sysconf.get("platform_admin_group") == []
        u = User.query.filter_by(username="wang.xiaoming").one()
        u.sys_admin = True  # 例如舊版留下的旗標
        db.session.commit()
    assert "你沒有後台權限。" in P(portal_app).login("wang.xiaoming").get_data(as_text=True)
    assert not _user(portal_app, "wang.xiaoming").sys_admin


def test_reserved_and_hashless_admin_rows_refuse_ad_login(portal_app, monkeypatch):
    """rescue#host（主機救援帳號，role admin、沒有密碼）與含 # 的帳號不能用同名的 AD 帳號登入。"""
    from app.portal_entry import create_rescue_link

    _fake_ad(monkeypatch, portal_app, {"rescue#host": set(), "x#y": set()})
    with portal_app.test_request_context():
        create_rescue_link(None, True, 10, issued_by="root")
    assert _user(portal_app, "rescue#host").role == "admin" and not _user(portal_app, "rescue#host").password_hash
    for name in ("rescue#host", "x#y"):
        for front in (True, False):
            r = P(portal_app).login(name, front=front)
            assert r.status_code == 200, (name, front)
    assert _user(portal_app, "x#y") is None


def test_platform_group_change_guards(portal_app, monkeypatch):
    """變更平台管理員群組：需要再次確認身分；以 AD 帳號操作、儲存後不再是成員時拒絕。"""
    from app import db, sysconf

    _fake_ad(monkeypatch, portal_app, {"li.dahua": {G1.lower()}})
    with _ctx(portal_app):
        sysconf.put("platform_admin_group", [G1])
        db.session.commit()
    a = P(portal_app)
    a.login("li.dahua")
    a.page("/admin/settings/ldap")
    form = {"ldap_url": "ldaps://dc.ad.test:636", "ad_domain": "ad.test", "ldap_base_dn": "DC=ad,DC=test",
            "ldap_required_group": "", "ldap_timeout": "5", "login_suffix": "", "platform_admin_group": G2}
    r = a.post("/admin/settings/ldap", form)
    assert "請輸入您的帳號與密碼" in r.get_data(as_text=True)
    r = a.post("/admin/settings/ldap", {**form, **a.reauth("li.dahua")})
    assert "儲存後你將不再是平台管理員，已取消。" in r.get_data(as_text=True)
    with _ctx(portal_app):
        assert sysconf.get("platform_admin_group") == [G1]
    r = a.post("/admin/settings/ldap", {**form, "platform_admin_group": f"{G1}\n{G2}", **a.reauth("li.dahua")})
    assert r.status_code == 302
    with _ctx(portal_app):
        assert sysconf.get("platform_admin_group") == [G1, G2]
    assert _audits(portal_app, "platform_group")
    # 測試：顯示平台管理員群組的成員身分
    html = a.post("/admin/settings/ldap/test", {**form, "platform_admin_group": G1, "test_user": "li.dahua",
                                                "test_password": "x"}).get_data(as_text=True)
    assert "是平台管理員群組的成員（DRS-Platform-Admins）" in html
    r = a.post("/admin/settings/ldap", {**form, "platform_admin_group": "not a dn", **a.reauth("li.dahua")})
    assert "不是群組 DN" in r.get_data(as_text=True)


def test_admin_login_eligibility(portal_app):
    _mk(portal_app, "first.only", grants={"t1": ("first_line", False)})
    _mk(portal_app, "second.line", grants={"t1": ("second_line", False)})
    _mk(portal_app, "fm.sa", grants={"t2": ("file_manager", True)})
    _mk(portal_app, "nobody")
    _mk(portal_app, "platform-admin", local=True)
    _mk(portal_app, "li.dahua", sa=True)
    for name in ("first.only", "nobody"):
        r = P(portal_app).login(name)
        assert r.status_code == 200 and "你沒有後台權限。" in r.get_data(as_text=True), name
    assert any("不是管理員" in d for t, d in _audits(portal_app, "login_fail") if t == "nobody")
    for name, home in (("second.line", "/"), ("fm.sa", "/"), ("li.dahua", "/admin/settings/")):
        r = P(portal_app).login(name)
        assert r.status_code == 302 and r.headers["Location"].endswith(home), (name, r.headers.get("Location"))
    r = P(portal_app).login("platform-admin", local=True)
    assert r.headers["Location"].endswith("/admin/settings/")
    # 平台緊急帳號不能從前台登入
    r = P(portal_app).login("platform-admin", front=True)
    assert r.status_code == 200


def test_back_office_pages_need_platform_admin(portal_app):
    """專案的系統管理員、一般帳號不能開入口後台；平台管理員以一般身分登入時也不行；未登入到後台登入頁。"""
    _mk(portal_app, "fm.sa", grants={"t1": ("file_manager", True)})
    _mk(portal_app, "li.dahua", sa=True)
    b = P(portal_app)
    b.login("fm.sa")
    for url in ("/admin/accounts", "/admin/settings/", "/admin/settings/ldap", "/admin/audit", "/admin/settings/projects"):
        assert b.c.get(url).status_code == 403, url
    assert b.post("/admin/accounts/grant", {"user_id": "1", "project": "t1", "role": "viewer"}).status_code == 403
    f = P(portal_app)
    f.login("li.dahua", front=True)
    r = f.c.get("/admin/accounts")  # 以一般身分登入的平台管理員：到後台登入頁重新登入（tests/test_forbidden_pages.py）
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    assert "你以一般身分登入入口" in f.page("/")
    assert f.post("/admin/accounts/grant", {"user_id": "1", "project": "t1", "role": "viewer"}).status_code == 403
    anon = portal_app.test_client()
    r = anon.get("/admin/accounts")
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    with anon.session_transaction() as sess:
        assert sess["login_return"]["k"] == "path" and sess["login_return"]["path"] == "/admin/accounts"


# ---------------------------------------------------------------- 卡片


def test_cards_per_grant_and_state(portal_app):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False), "t2": ("second_line", True)})
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    html = b.page("/")
    assert "我的專案" in html and "專案T1" in html and "專案T2" in html
    assert "一線使用者" in html and "二線管理員・系統管理員" in html
    assert 'href="/go/t1?bo=0"' in html and 'href="/go/t2?bo=1"' in html
    assert 'href="/go/t1?bo=1"' not in html  # 一線使用者沒有「後台」
    assert "/portal/start" not in html
    assert html.count("狀態未知") == 2  # 還沒有任何專案連線
    _touch(portal_app, "t1")
    _touch(portal_app, "t2")
    assert "狀態未知" not in b.page("/")
    reg = portal_app.registry_dir
    keys = portal_app.portal_keys
    write_fragment(reg, "t1", registry_fragment("t1", keys["t1"].kid, auth_mode="ldap"))
    write_fragment(reg, "t2", registry_fragment("t2", keys["t2"].kid, protocols=[99]))
    html = b.page("/")
    assert "此專案尚未改用入口登入" in html and "到原網址登入" in html
    assert "此專案版本與入口不相容，請洽平台管理員。" in html
    assert "/portal/start" not in html
    # 「教學」連結只給回報 tutorials 的專案（v5.9 起；入口先升級時，舊版專案沒有 /help）
    assert "to=/help" not in html
    write_fragment(reg, "t1", registry_fragment("t1", keys["t1"].kid, features=["start_pass", "tutorials"]))
    assert 'href="/go/t1?bo=0&amp;to=/help"' in b.page("/")
    # 格式錯誤的登記資料：不出現在卡片
    write_fragment(reg, "t2", "{not json")
    assert "專案T2" not in b.page("/")


def test_emergency_sees_every_project_and_pending_count(portal_app):
    _mk(portal_app, "platform-admin", local=True)
    _mk(portal_app, "new.person")
    b = P(portal_app)
    b.login("platform-admin", local=True)
    html = b.page("/")
    assert "專案T1" in html and "專案T2" in html and "系統管理員（本機緊急帳號）" in html
    assert "1 位等待開通" in html


# ---------------------------------------------------------------- 進入專案（/go）


N = "A" * 43


def test_go_redirects_and_refusals(portal_app):
    from app.models import UserSession

    anon = portal_app.test_client()
    r = anon.get(f"/go/t1?n={N}&bo=0")
    assert r.status_code == 303 and r.headers["Location"] == "/login"
    r = anon.get(f"/go/t1?n={N}&bo=1")
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    assert anon.get("/go/t1?n=short").status_code == 400

    _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    r = b.c.get(f"/go/t1?n={N}&bo=1")  # 一般身分登入的入口工作階段：以後台身分進入要重新登入後台
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    r = b.c.get(f"/go/t2?n={N}&bo=0")
    assert r.status_code == 403 and "你沒有此專案的權限，請洽平台管理員。" in r.get_data(as_text=True)
    assert _audits(portal_app, "project_enter_denied")[-1][0] == "t2"
    assert b.c.get(f"/go/nosuch?n={N}").status_code == 404

    _mk(portal_app, "second.line", grants={"t1": ("viewer", False), "t2": ("second_line", False)})
    s = P(portal_app)
    s.login("second.line")
    r = s.c.get(f"/go/t1?n={N}&bo=1")
    html = r.get_data(as_text=True)
    assert r.status_code == 403 and "你在此專案沒有後台權限。" in html and "以一般身分進入" in html
    assert f"/go/t1?n={N}&amp;bo=0" in html

    reg, keys = portal_app.registry_dir, portal_app.portal_keys
    write_fragment(reg, "t2", registry_fragment("t2", keys["t2"].kid, auth_mode="ldap"))
    r = s.c.get(f"/go/t2?n={N}&bo=0")
    assert "此專案尚未改用入口登入" in r.get_data(as_text=True) and "https://t2.drs.test/" in r.get_data(as_text=True)
    write_fragment(reg, "t2", registry_fragment("t2", keys["t2"].kid, protocols=[7]))
    assert "此專案版本與入口不相容" in s.c.get(f"/go/t2?n={N}&bo=0").get_data(as_text=True)

    # 停用的帳號（工作階段還在時）：沒有權限
    from app import db
    from app.models import User

    with _ctx(portal_app):
        u = User.query.filter_by(username="wang.xiaoming").one()
        db.session.execute(db.update(User).where(User.id == u.id).values(disabled_at=datetime.now()))
        db.session.commit()
        assert UserSession.query.filter_by(user_id=u.id).count() == 1
    r = b.c.get(f"/go/t1?n={N}&bo=0")
    assert r.status_code in (302, 403)


def test_go_success_mints_ticket(portal_app):
    from app.models import TicketIssue
    from app.portal import tickets

    uid = _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("second_line", True)})
    b = P(portal_app)
    b.login("wang.xiaoming")
    r = b.c.get(f"/go/t1?n={N}&bo=1")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "正在進入 專案T1…" in html and "繼續" in html
    assert 'action="https://t1.drs.test/portal/enter"' in html
    csp = r.headers["Content-Security-Policy"]
    assert "form-action https://t1.drs.test;" in csp and "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "base-uri 'none'" in csp and "style-src 'self'" in csp and "'self'" not in csp.split("form-action")[1].split(";")[0]
    m = re.search(r"script-src 'nonce-([^']+)'", csp)
    assert m and f'nonce="{m.group(1)}"' in html
    assert r.headers["Cache-Control"] == "no-store" and r.headers["Referrer-Policy"] == "strict-origin"
    # 文件的 meta 會蓋過 nginx 統一送的 Referrer-Policy；no-referrer / same-origin 會讓瀏覽器跨網域 POST 時送 Origin: null
    metas = re.findall(r'<meta name="referrer" content="([^"]+)"', html)
    assert metas == ["strict-origin"]
    token = re.search(r'name="t" value="([^"]+)"', html).group(1)
    assert token not in (r.headers.get("Location") or "")
    claims = tickets.verify(token, tickets.load_pubkeys(portal_app.portal_keys["t1"].pub_file), iss=PORTAL_TEST_URL,
                            aud="t1", iid=PORTAL_TEST_IID)
    assert claims["sub"] == uid and claims["usr"] == "wang.xiaoming" and claims["name"] == "王小明"
    assert claims["role"] == "second_line" and claims["sa"] is True and claims["bo"] is True and claims["amr"] == "ad"
    assert claims["nonce"] == N and claims["gver"] == 1 and claims["exp"] - claims["iat"] == 30
    assert claims["grace"] == 300 and claims["idle"] == 120 * 60
    tickets.check_roles(claims)
    with _ctx(portal_app):
        row = TicketIssue.query.one()
        assert row.jti == claims["jti"] and row.project == "t1" and row.psid == claims["psid"] and row.bo
    assert _audits(portal_app, "project_enter")[-1][0] == "t1"
    # 鍵在 t2 的公鑰下無法驗證
    with pytest.raises(tickets.TicketError):
        tickets.verify(token, tickets.load_pubkeys(portal_app.portal_keys["t2"].pub_file), iss=PORTAL_TEST_URL,
                       aud="t1", iid=PORTAL_TEST_IID)


def test_go_emergency_account_ticket(portal_app):
    from app.portal import tickets

    _mk(portal_app, "platform-admin", local=True)
    b = P(portal_app)
    b.login("platform-admin", local=True)
    html = b.c.get(f"/go/t2?n={N}&bo=1").get_data(as_text=True)
    token = re.search(r'name="t" value="([^"]+)"', html).group(1)
    claims = tickets.verify(token, tickets.load_pubkeys(portal_app.portal_keys["t2"].pub_file), iss=PORTAL_TEST_URL,
                            aud="t2", iid=PORTAL_TEST_IID)
    assert claims["role"] == "admin" and claims["amr"] == "local" and claims["gver"] == 0 and claims["bo"]


def test_go_missing_key(portal_app):
    import shutil

    _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    shutil.rmtree(portal_app.portal_keys.keys_dir / "t1")
    r = b.c.get(f"/go/t1?n={N}&bo=0")
    assert r.status_code == 503 and "金鑰無法使用" in r.get_data(as_text=True)


def test_end_to_end_ticket_accepted_by_t1_rejected_by_t2(portal_app, project_portal_app, make_database, monkeypatch,
                                                         tmp_path, portal_keys):
    """入口 /go/t1 簽發的票：專案 t1 接受（同一個測試、程序內）；同一張票再送一次、送到 t2 都拒絕。"""
    from urllib.parse import urlsplit

    from app.models import User

    _mk(portal_app, "wang.xiaoming", name="王小明", grants={"t1": ("second_line", True), "t2": ("first_line", False)})
    portal = P(portal_app)
    portal.login("wang.xiaoming")

    def hand_off(project_client, code, bo):
        r = project_client.get("/admin/settings/" if bo else "/")  # 沒有登入：閘門轉到入口
        assert r.status_code == 303
        loc = urlsplit(r.headers["Location"])
        assert f"{loc.scheme}://{loc.netloc}" == PORTAL_TEST_URL and loc.path == f"/go/{code}"
        html = portal.page(f"{loc.path}?{loc.query}")
        return re.search(r'name="t" value="([^"]+)"', html).group(1)

    p1 = project_portal_app.test_client()
    token = hand_off(p1, "t1", True)
    r = p1.post("/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303 and r.headers["Location"].endswith("/admin/settings/"), r.get_data(as_text=True)[:300]
    with project_portal_app.app_context():
        u = User.query.filter_by(username="wang.xiaoming").one()
        assert u.role == "second_line" and u.sys_admin and u.display_name == "王小明"
    assert p1.get("/admin/settings/").status_code == 200
    # 同一張票再送一次（另一個瀏覽器也不行：state 綁定這個瀏覽器）
    r = p1.post("/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=fail"
    # 專案 t2：同一張票被拒絕
    t2 = make_project_portal_app(monkeypatch, tmp_path, make_database(), portal_keys, "t2")
    p2 = t2.test_client()
    p2.get("/")
    r = p2.post("/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=fail"
    with t2.app_context():
        assert User.query.filter_by(username="wang.xiaoming").first() is None
    # t2 自己的票：一般身分進入
    token2 = hand_off(p2, "t2", False)
    r = p2.post("/portal/enter", data={"t": token2}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303
    with t2.app_context():
        assert User.query.filter_by(username="wang.xiaoming").one().role == "first_line"


# ---------------------------------------------------------------- 帳號管理


def test_grant_set_bumps_versions_and_audits(portal_app, admin):
    uid = _mk(portal_app, "wang.xiaoming")
    html = admin.page("/admin/accounts")
    assert "等待開通（1）" in html and "wang.xiaoming" in html
    rev0 = _rev(portal_app, "t1")
    r = admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "first_line"})
    assert r.status_code == 302
    assert _grant(portal_app, uid, "t1") == ("first_line", False, 1)
    assert _rev(portal_app, "t1") == rev0 + 1
    admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "second_line"})
    assert _grant(portal_app, uid, "t1") == ("second_line", False, 2)
    assert _rev(portal_app, "t1") == rev0 + 2
    # 沒有變更：版本不動
    admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "second_line"})
    assert _grant(portal_app, uid, "t1")[2] == 2
    # 不存在的角色、不存在的專案
    r = admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "admin"})
    assert _grant(portal_app, uid, "t1")[0] == "second_line"
    assert admin.post("/admin/accounts/grant", {"user_id": uid, "project": "zz", "role": "viewer"}).status_code == 404
    # 系統管理員：表格中不能直接改，需要再次確認身分
    r = admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "second_line", "sa": "1"})
    assert not _grant(portal_app, uid, "t1")[1]
    r = admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "second_line", "sa": "1",
                                             **admin.reauth("li.dahua")})
    assert _grant(portal_app, uid, "t1") == ("second_line", True, 3)
    # 改成一線使用者會移除系統管理員：表格送出被擋（需要確認身分）
    r = admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "first_line"})
    assert r.status_code == 302 and "/admin/accounts/" in r.headers["Location"]
    assert _grant(portal_app, uid, "t1")[0] == "second_line"
    # 最後一位系統管理員（入口登入的專案）：需要勾選確認
    data = {"user_id": uid, "project": "t1", "role": "second_line", "sa": "0", **admin.reauth("li.dahua")}
    admin.post("/admin/accounts/grant", data)
    assert _grant(portal_app, uid, "t1")[1]
    html = admin.page(f"/admin/accounts/{uid}")
    assert "我了解 專案T1 將沒有系統管理員（只能由平台緊急帳號或主機指令管理）" in html
    admin.post("/admin/accounts/grant", {**data, "confirm_no_sa": "1"})
    assert _grant(portal_app, uid, "t1") == ("second_line", False, 4)
    admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": ""})
    assert _grant(portal_app, uid, "t1") is None
    texts = [d for t, d in _audits(portal_app, "grant_set") if t == "wang.xiaoming"]
    assert texts == ["專案T1：新增權限（一線使用者）", "專案T1：一線使用者 → 二線管理員", "專案T1：新增系統管理員",
                     "專案T1：移除系統管理員", "專案T1：移除權限"]
    assert _audits(portal_app, "admin_auth_fail") == []


def test_reauth_failure_for_local_admin(portal_app):
    """平台緊急帳號操作系統管理員：密碼錯誤 → 拒絕並記稽核。"""
    _mk(portal_app, "platform-admin", local=True)
    uid = _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    b = P(portal_app)
    b.login("platform-admin", local=True)
    b.page("/admin/accounts")
    data = {"user_id": uid, "project": "t1", "role": "second_line", "sa": "1"}
    b.post("/admin/accounts/grant", {**data, **b.reauth("platform-admin", "wrong-password")})
    assert not _grant(portal_app, uid, "t1")[1]
    assert _audits(portal_app, "admin_auth_fail")
    b.post("/admin/accounts/grant", {**data, **b.reauth("wang.xiaoming")})  # 不是本人
    assert not _grant(portal_app, uid, "t1")[1]
    b.post("/admin/accounts/grant", {**data, **b.reauth("platform-admin")})
    assert _grant(portal_app, uid, "t1")[1]


def test_disable_enable_and_sessions(portal_app, admin):
    from app.models import UserSession

    uid = _mk(portal_app, "wang.xiaoming", grants={"t1": ("first_line", False), "t2": ("viewer", False)})
    w = P(portal_app)
    w.login("wang.xiaoming", front=True)
    revs = _rev(portal_app, "t1"), _rev(portal_app, "t2")
    me = _user(portal_app, "li.dahua")
    admin.page(f"/admin/accounts/{me.id}")
    r = admin.post(f"/admin/accounts/{me.id}/disable", {"on": "1"})
    assert _user(portal_app, "li.dahua").disabled_at is None
    admin.page(f"/admin/accounts/{uid}")
    admin.post(f"/admin/accounts/{uid}/disable", {"on": "1"})
    assert _user(portal_app, "wang.xiaoming").disabled_at is not None
    with _ctx(portal_app):
        assert UserSession.query.filter_by(user_id=uid).count() == 0
    assert (_rev(portal_app, "t1"), _rev(portal_app, "t2")) == (revs[0] + 1, revs[1] + 1)
    assert _audits(portal_app, "user_disable")[-1][0] == "wang.xiaoming"
    assert w.c.get("/").status_code == 302  # 已被登出
    html = admin.page("/admin/accounts?disabled=1")
    assert "wang.xiaoming" in html and "li.dahua</a>" not in html
    admin.post(f"/admin/accounts/{uid}/disable", {"on": "0"})
    assert _user(portal_app, "wang.xiaoming").disabled_at is None
    assert _audits(portal_app, "user_enable")


def test_force_logout_portal_session(portal_app, admin):
    from app import security
    from app.models import UserSession

    uid = _mk(portal_app, "wang.xiaoming")
    w = P(portal_app)
    w.login("wang.xiaoming", front=True)
    with _ctx(portal_app):
        row = UserSession.query.filter_by(user_id=uid).one()
        assert row.psid and row.backoffice is False
        ref = security.session_ref(row.id)
    admin.page(f"/admin/accounts/{uid}")
    admin.post(f"/admin/accounts/{uid}/revoke", {"ref": ref})
    with _ctx(portal_app):
        assert UserSession.query.filter_by(user_id=uid).count() == 0
    assert _audits(portal_app, "session_revoke")


def test_precreate_copy_and_filters(portal_app, admin):
    admin.page("/admin/accounts")
    r = admin.post("/admin/accounts/precreate", {"username": "CORP\\Chen.Yi", "display_name": "陳一"})
    u = _user(portal_app, "chen.yi")
    assert u is not None and u.role == "member" and u.kind == "ad" and u.display_name == "陳一"
    assert _audits(portal_app, "user_create")
    assert "已存在" in admin.post("/admin/accounts/precreate", {"username": "chen.yi"}, follow_redirects=True
                                ).get_data(as_text=True)
    src = _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", True), "t2": ("viewer", False)})
    # 複製帳號的權限：需要確認身分
    admin.post("/admin/accounts/copy", {"mode": "user", "from_user": "wang.xiaoming", "to_user": "chen.yi"})
    assert _grant(portal_app, u.id, "t1") is None
    admin.post("/admin/accounts/copy", {"mode": "user", "from_user": "wang.xiaoming", "to_user": "chen.yi",
                                        **admin.reauth("li.dahua")})
    assert _grant(portal_app, u.id, "t1")[:2] == ("second_line", True) and _grant(portal_app, u.id, "t2")[0] == "viewer"
    # 複製專案的權限（t1 → t2）：已有的只在覆蓋時改寫
    admin.post("/admin/accounts/copy", {"mode": "project", "from_project": "t1", "to_project": "t2",
                                        **admin.reauth("li.dahua")})
    assert _grant(portal_app, src, "t2")[0] == "viewer"
    admin.post("/admin/accounts/copy", {"mode": "project", "from_project": "t1", "to_project": "t2", "overwrite": "1",
                                        **admin.reauth("li.dahua")})
    assert _grant(portal_app, src, "t2")[:2] == ("second_line", True)
    assert len(_audits(portal_app, "grant_copy")) == 3
    html = admin.page("/admin/accounts?project=t1&role=second_line")
    assert "wang.xiaoming" in html and "chen.yi" in html
    html = admin.page("/admin/accounts?pending=1")
    assert "wang.xiaoming</a>" not in html


def test_local_accounts_reused(portal_app):
    from app.models import User

    _mk(portal_app, "platform-admin", local=True)
    b = P(portal_app)
    b.login("platform-admin", local=True)
    html = b.page("/admin/accounts")
    assert "平台緊急帳號" in html and 'id="local"' in html
    data = {"username": "backup-admin", "display_name": "", "password": PW, "password2": PW}
    r = b.post("/admin/settings/local/create", data)
    assert r.headers["Location"].endswith("/admin/accounts#local")
    assert _user(portal_app, "backup-admin") is None  # 沒有確認身分
    b.post("/admin/settings/local/create", {**data, **b.reauth("platform-admin")})
    u = _user(portal_app, "backup-admin")
    assert u.role == "admin" and u.kind == "local" and u.password_hash
    assert "新增平台緊急帳號" in _audits(portal_app, "local_account")[-1][1]
    me = _user(portal_app, "platform-admin")
    b.post(f"/admin/settings/local/{me.id}/disable", b.reauth("platform-admin"))
    assert _user(portal_app, "platform-admin").password_hash  # 不能停用自己
    b.post(f"/admin/settings/local/{u.id}/disable", b.reauth("platform-admin"))
    with _ctx(portal_app):
        gone = User.query.filter(User.username.like("backup-admin#%")).one()
        assert gone.role == "member" and not gone.password_hash


def test_matrix_escapes_registry_text(portal_app, admin):
    reg, keys = portal_app.registry_dir, portal_app.portal_keys
    evil = "<script>alert(1)</script>"
    frag = registry_fragment("t2", keys["t2"].kid, name=f"T2{evil}",
                             PERMISSION_MATRIX=[["群組" + evil, [["動作" + evil, "yyyynn"]]]],
                             MATRIX_NOTES=["附註" + evil])
    write_fragment(reg, "t2", frag)
    html = admin.page("/admin/accounts")
    assert evil not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    # 太大、格式錯誤的權限表：整份登記資料視為錯誤（不出現在帳號管理）
    write_fragment(reg, "t2", registry_fragment("t2", keys["t2"].kid, PERMISSION_MATRIX=[["x", [["y", "yy"]]]]))
    html = admin.page("/admin/accounts")
    assert "T2" not in html.split("權限說明")[0].split("<table")[1] or "專案T2" not in html
    html = admin.page("/admin/settings/projects")
    assert "登記資料錯誤" in html and "PERMISSION_MATRIX" in html


def test_registry_validation(portal_app):
    from app.portal import registry

    good = registry_fragment("t1")
    assert registry.parse("t1", good).ok
    for bad in ({**good, "code": "t2"}, {**good, "url": "http://t1.drs.test"}, {**good, "url": "https://t1.drs.test/x"},
                {**good, "protocols": ["1"]}, {**good, "auth_mode": "x"}, {**good, "kid": "XYZ"},
                {**good, "ASSIGNABLE_ROLES": ["root"]}, {**good, "ROLE_LABELS": {"Bad Role": "x"}}):
        with pytest.raises(registry.RegistryError):
            registry.parse("t1", bad)
    write_fragment(portal_app.registry_dir, "portal", registry_fragment("portal"))  # 保留代號：不列出
    (portal_app.registry_dir / "big.json").write_text(json.dumps({**good, "code": "big", "x": "a" * 70000}))
    with _ctx(portal_app):
        registry.clear_cache()
        allp = registry.load_all()
        assert "portal" not in allp and allp["big"].error and registry.get("big") is None
        assert registry.get("t1").grant_roles == ("file_manager", "second_line", "first_line", "viewer")


# ---------------------------------------------------------------- 維護服務、健康檢查


def test_maint_tick_runs_no_project_jobs(portal_app, monkeypatch):
    from app import db, delivery, maint
    from app.models import TicketIssue

    called = []
    for name in ("tick", "send_reminder", "reminder_due", "recover_interrupted"):
        monkeypatch.setattr(delivery, name, lambda *a, _n=name, **k: called.append(_n))
    from app import ocr

    monkeypatch.setattr(ocr, "enabled", lambda *a, **k: called.append("ocr") or False, raising=False)
    with _ctx(portal_app):
        db.session.add(TicketIssue(jti="a" * 22, project="t1", issued_at=datetime.now() - timedelta(days=31)))
        db.session.add(TicketIssue(jti="b" * 22, project="t1", issued_at=datetime.now()))
        db.session.commit()
        maint.tick()
        maint._run_worker(once=True)
        assert [t.jti for t in TicketIssue.query.all()] == ["b" * 22]
    assert not {"tick", "send_reminder", "reminder_due", "recover_interrupted"} & set(called), called


def test_doctor_portal_items(portal_app):
    from app import doctor

    _mk(portal_app, "new.person")
    with _ctx(portal_app):
        items = doctor.run()
    names = {(i["group"], i["name"]): i for i in items}
    assert names[("平台入口", "平台管理員")]["status"] == "fail"
    assert names[("平台入口", "平台緊急帳號")]["status"] == "alert"
    assert names[("平台入口", "專案T1 金鑰")]["status"] == "ok"
    assert names[("平台入口", "專案T1 連線")]["status"] == "warn"
    assert names[("平台入口", "等待開通")]["status"] == "event"
    assert not any(i["group"] in ("PDF 輸出", "結案與發送", "背景工作") for i in items)
    _mk(portal_app, "platform-admin", local=True)
    with _ctx(portal_app):
        items = doctor.run()
    names = {(i["group"], i["name"]): i for i in items}
    # 只有平台緊急帳號（沒有 AD 帳號的平台管理員）：注意（v5.5.0 起併入「平台管理員」，見 test_portal_platform_admin.py）
    assert names[("平台入口", "平台管理員")]["status"] == "warn"
    assert ("平台入口", "平台管理員群組") not in names


# ---------------------------------------------------------------- 匯入與主機指令


def _export(*rows):
    return json.dumps({"accounts": [dict(zip(("username", "display_name", "email", "role", "sys_admin", "kind",
                                              "password_hash"), r)) for r in rows]}, ensure_ascii=False)


def test_import_accounts(portal_app):
    from app.models import PortalGrant, User

    h1 = generate_password_hash("emergency-pass-1")
    _mk(portal_app, "sysadmin", local=True)  # 入口已有同名、不同密碼的本機帳號
    _mk(portal_app, "same-hash", local=True)
    with _ctx(portal_app):
        same = User.query.filter_by(username="same-hash").one().password_hash
    _mk(portal_app, "kind.clash", local=True)
    data = _export(
        ("wang.xiaoming", "王小明", "w@example.internal", "second_line", True, "ad", None),
        ("li.dahua", "李大華", "", "first_line", False, "ad", None),
        ("new.guest", "", "", "guest", False, "ad", None),
        ("sysadmin", "System Administrator", "", "admin", False, "local", h1),
        ("same-hash", "", "", "admin", False, "local", same),
        ("kind.clash", "", "", "first_line", False, "ad", None),
        ("old#停用3", "", "", "first_line", False, "local", None),
        ("noemergency", "", "", "admin", False, "local", None),
    )
    runner = portal_app.test_cli_runner()
    r = runner.invoke(args=["import-accounts", "--project", "t1", "--dry-run"], input=data)
    assert r.exit_code == 0, r.output
    assert "（試算，未寫入）" in r.output and "帳號\t類型\t角色\t系統管理員\t動作" in r.output
    # 沒有 --emergency-accounts：專案的本機帳號不會成為平台緊急帳號（平台管理員）
    assert "sysadmin\t平台緊急帳號\t系統管理員（本機緊急帳號）\t\t略過：本機緊急帳號（要成為平台緊急帳號請加 --emergency-accounts）" in r.output
    with _ctx(portal_app):
        assert User.query.filter_by(username="wang.xiaoming").first() is None and PortalGrant.query.count() == 0
    r = runner.invoke(args=["import-accounts", "--project", "t1", "--emergency-accounts"], input=data)
    assert r.exit_code == 0, r.output
    out = r.output
    assert "略過：入口已有同名的平台緊急帳號（本機帳號）" in out  # kind.clash
    assert "合併：入口已有同名、同密碼的平台緊急帳號" in out
    assert "改名為 sysadmin-t1" in out and "old#停用3\t平台緊急帳號\t一線使用者\t\t略過：帳號名稱格式不正確" in out and "略過：本機帳號沒有密碼（已停用）" in out
    assert "新增（等待開通）" in out
    assert "以下專案系統管理員不是平台管理員" in out and "wang.xiaoming" in out.split("以下專案系統管理員")[1]
    with _ctx(portal_app):
        w = User.query.filter_by(username="wang.xiaoming").one()
        assert w.role == "member" and w.kind == "ad" and w.display_name == "王小明"
        g = PortalGrant.query.filter_by(user_id=w.id, project="t1").one()
        assert (g.role, g.sys_admin) == ("second_line", True)
        e = User.query.filter_by(username="sysadmin-t1").one()
        assert e.role == "admin" and e.kind == "local" and e.password_hash == h1
        guest = User.query.filter_by(username="new.guest").one()
        assert PortalGrant.query.filter_by(user_id=guest.id).count() == 0
    assert _audits(portal_app, "import_accounts")
    # 可重複執行；--overwrite 改寫已有的權限
    r = runner.invoke(args=["import-accounts", "--project", "t1", "--emergency-accounts"], input=data)
    assert "已有權限" in r.output and "略過：sysadmin-t1 已存在" in r.output
    data2 = _export(("li.dahua", "", "", "viewer", False, "ad", None))
    runner.invoke(args=["import-accounts", "--project", "t1", "--overwrite"], input=data2)
    with _ctx(portal_app):
        li = User.query.filter_by(username="li.dahua").one()
        assert PortalGrant.query.filter_by(user_id=li.id, project="t1").one().role == "viewer"
    # v5.2 以前的專案（沒有進入票格式）：拒絕
    write_fragment(portal_app.registry_dir, "t2", {"code": "t2", "name": "T2", "url": "https://t2.drs.test",
                                                   "protocols": [], "auth_mode": "ldap"})
    r = runner.invoke(args=["import-accounts", "--project", "t2"], input=data2)
    assert r.exit_code != 0 and "請先升級此專案到 v5.2.0 以上" in r.output


def test_import_login_config(portal_app):
    from app import security, sysconf

    runner = portal_app.test_cli_runner()
    cfg = {"ldap_url": "ldaps://dc01.example.internal:636", "ad_domain": "example.internal",
           "ldap_base_dn": "DC=example,DC=internal", "ldap_required_group": "", "ldap_ca_pem": "", "ldap_timeout": 7,
           "login_suffix": "", "login_fail_user": 6, "login_fail_ip": 30, "login_lock_minutes": 20,
           "session_idle_minutes": 60, "session_max_hours": 10}
    r = runner.invoke(args=["import-login-config", "--from", "t1"], input=json.dumps(cfg))
    assert r.exit_code == 0, r.output
    with _ctx(portal_app):
        assert sysconf.get("ad_domain") == "example.internal" and sysconf.get("ldap_timeout") == 7
        assert security.setting("session_idle_minutes") == 60
    assert _audits(portal_app, "import_login_config")
    r = runner.invoke(args=["import-login-config", "--from", "t1"], input=json.dumps({**cfg, "login_fail_user": 0}))
    assert r.exit_code != 0


def test_host_commands(portal_app):
    import hashlib

    from app import db
    from app.models import TicketIssue

    uid = _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False), "t2": ("first_line", False)})
    runner = portal_app.test_cli_runner()
    r = runner.invoke(args=["grant-admin", "--username", "wang.xiaoming"])
    assert r.exit_code != 0 and "--project" in r.output
    r = runner.invoke(args=["grant-admin", "--username", "wang.xiaoming", "--project", "t2"])
    assert r.exit_code != 0 and "檔案管理員或二線管理員" in r.output
    r = runner.invoke(args=["grant-admin", "--username", "wang.xiaoming", "--project", "t1"])
    assert r.exit_code == 0, r.output
    assert _grant(portal_app, uid, "t1") == ("second_line", True, 2)
    r = runner.invoke(args=["create-admin", "--username", "platform-admin"], env={"DR_ADMIN_PASSWORD": PW})
    assert r.exit_code == 0 and "平台緊急帳號" in r.output
    assert _user(portal_app, "platform-admin").kind == "local"
    with _ctx(portal_app):
        db.session.add(TicketIssue(jti="j" * 22, user_id=uid, project="t1", issued_at=datetime.now()))
        db.session.commit()
    r = runner.invoke(args=["ticket-log", "--project", "t1", "--since", "2000-01-01T00:00:00"])
    assert hashlib.sha256(("j" * 22).encode()).hexdigest()[:32] in r.output and "wang.xiaoming" in r.output
    # 第一行：發出紀錄從何時起完整（保留 30 天；入口還原後從還原時間起）
    first = r.output.splitlines()[0].split("\t")
    assert first[0] == "#complete" and datetime.fromisoformat(first[1]) < datetime.now() - timedelta(days=29)
    with _ctx(portal_app):
        from app import sysconf

        sysconf.put("ticket_log_since", datetime.now().isoformat(timespec="seconds"))
        db.session.commit()
    r = runner.invoke(args=["ticket-log", "--project", "t1", "--since", "2000-01-01T00:00:00"])
    assert datetime.fromisoformat(r.output.splitlines()[0].split("\t")[1]) > datetime.now()
    r = runner.invoke(args=["rescue-link", "--user", "wang.xiaoming"])
    assert r.exit_code != 0 and "不是平台管理員" in r.output
    r = runner.invoke(args=["rescue-link", "--user", "platform-admin", "--admin"])
    assert r.exit_code == 0 and "/portal/rescue/" in r.output


# ================================================================ S5：入口後台的其他模組（§9.3）
# 每個模組：非平台管理員 403、儲存後立即生效、稽核紀錄、錯誤輸入的訊息。

S5_PAGES = ("/admin/settings/delivery", "/admin/settings/ai", "/admin/settings/tls", "/admin/settings/sysinfo",
            "/admin/settings/sysinfo.json", "/admin/settings/versions", "/admin/settings/backup",
            "/admin/settings/projects", "/admin/settings/delegations-overview", "/admin/settings/providers/new")
S5_POSTS = ("/admin/settings/delivery", "/admin/settings/delivery/test-teams", "/admin/settings/delivery/test-mail",
            "/admin/settings/delivery/preview", "/admin/settings/general", "/admin/settings/prompt",
            "/admin/settings/tls/upload", "/admin/settings/tls/self-signed", "/admin/settings/backup/now")


def _flash(html):
    return re.findall(r'<div class="flash (?:error|success)">([^<]*)</div>', html)


def test_s5_pages_need_platform_admin(portal_app):
    """專案的系統管理員（可以進專案後台）：入口後台的每一頁、每個動作都是 403；以一般身分登入的平台管理員：
    每一頁到後台登入頁重新登入（.json 資料網址 403 JSON）、每個動作 403；未登入到後台登入頁。"""
    _mk(portal_app, "fm.sa", grants={"t1": ("file_manager", True)})
    _mk(portal_app, "li.dahua", sa=True)
    b = P(portal_app)
    b.login("fm.sa")
    f = P(portal_app)
    f.login("li.dahua", front=True)
    for who in (b, f):
        for url in S5_PAGES:
            r = who.c.get(url)
            if who is f and url.endswith(".json"):  # 資料網址：403 JSON（不轉址、不記住；tests/test_forbidden_pages.py）
                assert r.status_code == 403 and r.get_json()["login"] == "/admin", url
            elif who is f:
                assert r.status_code == 303 and r.headers["Location"] == "/admin", url
            else:
                assert r.status_code == 403, url
        for url in S5_POSTS:
            assert who.post(url, {"teams_health_times": "", "mode": "full"}).status_code == 403, url
    anon = portal_app.test_client()
    for url in S5_PAGES:
        r = anon.get(url)
        assert r.status_code == 303 and r.headers["Location"] == "/admin", url


# ---------------------------------------------------------------- 通知（NTF）


def _notify_form(**over):
    from app import teams

    data = {"teams_health_times": "08:30,17:30", "graph_tenant_id": "", "graph_client_id": "", "mail_sender": "",
            "mail_to": "", "mail_cc": ""}
    for ev, d in teams.PORTAL_EVENTS.items():
        data[teams.key(ev, "title")] = d["title"]
        data[teams.key(ev, "text")] = d["text"]
    data.update(over)
    return data


def _queued(app, event=None):
    from app.models import TeamsMessage

    with _ctx(app):
        q = TeamsMessage.query
        if event:
            q = q.filter_by(event=event)
        return [(m.event, json.loads(m.values or "{}")) for m in q.order_by(TeamsMessage.id)]


def test_notify_page_is_portal_subset_and_defaults_off(portal_app, admin):
    from app import sysconf, teams

    html = admin.page("/admin/settings/delivery")
    assert "內部通知（Microsoft Teams）" in html and "Microsoft 365 寄信" in html
    for gone in ("SharePoint", "日報 Mail", "每日提醒", "測試 SharePoint 連線", "追蹤"):
        assert gone not in html, gone
    for d in teams.PORTAL_EVENTS.values():
        assert d["label"] in html
    with _ctx(portal_app):
        assert not any(sysconf.get(teams.key(ev, "on")) for ev in teams.PORTAL_EVENTS)  # 預設全部關閉
        assert not set(teams.portal_defaults()) & set(teams.defaults())  # 專案的預設值（golden 傾印）不變
    # 專案的 SharePoint 測試在入口不存在
    assert admin.post("/admin/settings/delivery/test", _notify_form()).status_code == 404


def test_notify_save_applies_and_audits(portal_app, admin):
    from app import sysconf, teams

    r = admin.post("/admin/settings/delivery", _notify_form(**{
        "teams_webhook": "https://hooks.example.internal/workflows/abc", "teams_p_locked_on": "1",
        "teams_health_times": "08:30，17:30", "mail_sender": "noreply@example.internal",
        "graph_tenant_id": "tenant", "graph_client_id": "client", "graph_client_secret": "s3cret"}))
    assert r.status_code == 302
    with _ctx(portal_app):
        assert sysconf.get("teams_p_locked_on") is True and sysconf.get("teams_p_health_on") is False
        assert sysconf.get("teams_health_times") == "08:30,17:30"
        assert teams.webhook() == "https://hooks.example.internal/workflows/abc"
    (target, detail), = _audits(portal_app, "sys_settings")
    assert target == "通知" and "Teams Workflow 網址" in detail and "用戶端密碼" in detail and "teams_p_locked_on" in detail
    assert "hooks.example.internal" not in detail and "s3cret" not in detail
    assert "已設定" in admin.page("/admin/settings/delivery")


@pytest.mark.parametrize("over,msg", [
    ({"teams_health_times": "25:00"}, "健康檢查推送時間「25:00」格式應為 HH:MM"),
    ({"teams_p_locked_title": ""}, "Teams「登入鎖定」的標題不能空白"),
    ({"mail_sender": "not-an-email"}, "寄件信箱：「not-an-email」不是 email 地址"),
    ({"mail_sender": "a@example.internal, b@example.internal"}, "寄件信箱只能填一個"),
    ({"teams_webhook": "http://hooks.example.internal/x"}, "Teams Workflow 網址應以 https:// 開頭"),
])
def test_notify_bad_input(portal_app, admin, over, msg):
    r = admin.post("/admin/settings/delivery", _notify_form(**over))
    assert r.status_code == 400 and msg in r.get_data(as_text=True)
    assert not _audits(portal_app, "sys_settings")


def test_notify_test_preview_and_card(portal_app, admin, monkeypatch):
    from app import graph, teams

    sent = []
    monkeypatch.setattr(teams, "post", lambda url, payload: sent.append((url, payload)))
    html = admin.post("/admin/settings/delivery/test-teams", _notify_form(
        teams_webhook="https://hooks.example.internal/wf", test_event="p_sys_admin")).get_data(as_text=True)
    assert "已傳送" in html and "還沒有儲存" in html
    (url, payload), = sent
    content = payload["attachments"][0]["content"]
    assert content["body"][0]["text"].startswith("[測試] 【專案系統管理員】專案一：wang.xiaoming")
    assert content["actions"][0] == {"type": "Action.OpenUrl", "title": "開啟入口後台", "url": f"{PORTAL_TEST_URL}/admin/settings/"}
    assert admin.post("/admin/settings/delivery/test-teams", _notify_form(test_event="reminder")).status_code == 400
    html = admin.post("/admin/settings/delivery/test-teams", _notify_form(test_event="p_locked")).get_data(as_text=True)
    assert "還沒填 Teams Workflow 網址" in html
    html = admin.post("/admin/settings/delivery/preview", _notify_form()).get_data(as_text=True)
    assert "預覽（範例資料，未送出）" in html and "【平台入口健康檢查】" in html and "寄信測試" in html
    mails = []
    monkeypatch.setattr(graph, "send_mail", lambda c, to, subject, body: mails.append((to, subject, body)))
    html = admin.post("/admin/settings/delivery/test-mail", _notify_form(
        graph_tenant_id="t", graph_client_id="c", graph_client_secret="s", mail_sender="noreply@example.internal",
        test_to="li.dahua@example.internal")).get_data(as_text=True)
    assert "已由 noreply@example.internal 寄給 li.dahua@example.internal" in html
    (to, subject, body), = mails
    assert subject.startswith("[測試] ") and "寄信測試" in subject and "<b>" in body
    html = admin.post("/admin/settings/delivery/test-mail", _notify_form(test_to="x@example.internal")).get_data(as_text=True)
    assert "還沒填" in html and "租用戶 ID" in html


def _enable(app, *events):
    from app import db, sysconf, teams

    with _ctx(app):
        teams.set_webhook("https://hooks.example.internal/wf")
        for ev in events:
            sysconf.put(teams.key(ev, "on"), True)
        db.session.commit()


def test_notify_events_queued_only_when_enabled(portal_app, admin, monkeypatch):
    from app import maint, teams
    from app.models import MaintJob

    uid = _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    # 未啟用：不排入
    admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "second_line", "sa": "1",
                                         **admin.reauth("li.dahua")})
    assert _grant(portal_app, uid, "t1")[1] is True and not _queued(portal_app)
    _enable(portal_app, *teams.PORTAL_EVENTS)
    admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "second_line", "sa": "0",
                                         "confirm_no_sa": "1", **admin.reauth("li.dahua")})
    (ev, v), = _queued(portal_app, "p_sys_admin")
    assert v["project"] == "專案T1" and v["username"] == "wang.xiaoming" and "移除系統管理員" in v["detail"]
    assert v["actor"] == "李大華"
    # 平台緊急帳號：新增（平台管理員變更）、登入
    admin.post("/admin/settings/local/create", {"username": "platform-admin", "password": PW, "password2": PW,
                                                **admin.reauth("li.dahua")})
    assert [v["username"] for _, v in _queued(portal_app, "p_platform_admin")] == ["platform-admin"]
    e = P(portal_app)
    assert e.login("platform-admin", local=True).status_code == 302
    (_, v), = _queued(portal_app, "p_emergency")
    assert v["username"] == "platform-admin" and v["ip"]
    # 登入鎖定（達到門檻時一次）
    x = P(portal_app)
    for _ in range(12):
        x.login("someone", local=True, password="wrong-password")
    assert [v["username"] for _, v in _queued(portal_app, "p_locked")] == ["someone"]
    # 背景工作失敗
    with _ctx(portal_app):
        from app import db

        job = MaintJob(kind="nonsense", trigger="manual")
        db.session.add(job)
        db.session.commit()
        assert maint._run_job(job) is False
    (_, v), = _queued(portal_app, "p_job_failed")
    assert "不認得的工作" in v["error"]
    # 維護服務送出：卡片是入口的連結，結果顯示在設定頁
    sent = []
    monkeypatch.setattr(teams, "post", lambda url, payload: sent.append(payload))
    with _ctx(portal_app):
        assert teams.flush() == len(_queued(portal_app))
    titles = [p["attachments"][0]["content"]["body"][0]["text"] for p in sent]
    assert "【入口登入鎖定】someone" in titles and "【平台緊急帳號登入】platform-admin" in titles
    assert all(p["attachments"][0]["content"]["actions"][0]["title"] == "開啟入口後台" for p in sent)
    assert "最近一次 Teams 通知" in admin.page("/admin/settings/delivery")


def test_notify_health_push_uses_portal_event(portal_app, monkeypatch):
    from app import db, sysconf, teams

    now = datetime(2026, 12, 10, 9, 0)
    with _ctx(portal_app):
        sysconf.put("teams_health_times", "08:30")
        db.session.commit()
        assert teams.health_event() == "p_health" and teams.health_due(now) is None  # 預設關閉
    _enable(portal_app, "p_health")
    sent = []
    monkeypatch.setattr(teams, "post", lambda url, payload: sent.append(payload))
    with _ctx(portal_app):
        assert teams.health_due(now) is not None
        ok, _ = teams.push_health(now)
    assert ok and sent[0]["attachments"][0]["content"]["body"][0]["text"].startswith("【平台入口健康檢查】")


def test_notify_health_items(portal_app):
    from app import db, doctor, sysconf

    def items():
        with _ctx(portal_app):
            return {i["name"]: i for i in doctor.run() if i["group"] in ("通知與 AI", "HTTPS")}

    it = items()
    assert it["Teams 通知"]["status"] == "ok" and "未啟用" in it["Teams 通知"]["detail"]
    assert it["M365 寄信"]["detail"] == "未設定"
    with _ctx(portal_app):
        sysconf.put("teams_p_locked_on", True)
        sysconf.put("graph_tenant_id", "t")
        sysconf.put("graph_client_secret_enc", "not-a-fernet-token")
        db.session.commit()
    it = items()
    assert it["Teams 通知"]["status"] == "warn" and "入口後台 → 通知" in it["Teams 通知"]["fix"]
    assert it["M365 寄信"]["status"] == "fail" and "無法解密" in it["M365 寄信"]["detail"]


# ---------------------------------------------------------------- AI 設定（預設關閉）


def test_ai_tab_default_off_saves_and_audits(portal_app, admin):
    from app import ai_providers as prov
    from app import doctor

    html = admin.page("/admin/settings/ai")
    assert "AI 設定" in html and "未啟用" in html and "入口目前沒有使用 AI 的功能" in html
    assert "檢查結果.md 匯出位置" not in html and "送審時自動產生" not in html
    assert prov.PORTAL_SYSTEM_PROMPT in html
    with _ctx(portal_app):
        assert {i["name"]: i for i in doctor.run()}["AI 設定"]["detail"].startswith("未啟用")
        before = prov.settings()
    r = admin.post("/admin/settings/general", {"ai_enabled": "1", "ai_allow_external": "1", "ai_timeout": "60"})
    assert "允許外部 AI 服務前，請勾選確認資料會送到公司外部。" in _flash(admin.page(r.headers["Location"]))
    with _ctx(portal_app):
        assert prov.settings()["ai_enabled"] is False
    admin.post("/admin/settings/general", {"ai_enabled": "1", "ai_timeout": "60", "ai_temperature": "0.5"})
    with _ctx(portal_app):
        s = prov.settings()
        assert s["ai_enabled"] is True and s["ai_timeout"] == 60
        assert s["ai_context_reports"] == before["ai_context_reports"] and s["ai_auto_on_submit"] == before["ai_auto_on_submit"]
        item = {i["name"]: i for i in doctor.run()}["AI 設定"]
        assert item["status"] == "fail" and "可用服務 0/0" in item["detail"]  # 啟用但沒有可用服務
    (target, detail), = _audits(portal_app, "ai_settings")
    assert target == "一般設定" and "ai_enabled=True" in detail and "ai_timeout=60" in detail
    assert "提供者" not in admin.page("/admin/settings/providers/new?preset=ollama")[:0]  # 新增服務頁可以開


# ---------------------------------------------------------------- HTTPS 憑證（U6：上傳 → 要求檔 → root 套用）


def _cert(names, days=(-1, 90), key=None):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = key or ec.generate_private_key(ec.SECP256R1())
    now = datetime.now()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now + timedelta(days=days[0]))
            .not_valid_after(now + timedelta(days=days[1]))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
            .sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    kpem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return pem, kpem, cert, key


@pytest.fixture
def tls_dirs(portal_app, tmp_path):
    state = tmp_path / "upgrade_state"
    state.mkdir()
    portal_app.config["UPGRADE_STATE_DIR"] = str(state)
    return state


def test_tls_upload_checks_and_request(portal_app, admin, tls_dirs):
    import os
    import stat

    from cryptography.hazmat.primitives import serialization

    from app import tls

    with _ctx(portal_app):
        assert tls.required_hosts() == ["drs.test", "t1.drs.test", "t2.drs.test", "zz-probe.drs.test"]
        req = tls.request_dir()
    html = admin.page("/admin/settings/tls")
    assert "更換憑證" in html and "t2.drs.test" in html and "改回自簽憑證" in html
    good, gkey, cert, _ = _cert(["drs.test", "*.drs.test"])

    def up(c, k, **extra):
        r = admin.post("/admin/settings/tls/upload", {"cert_pem": c.decode(), "key_pem": k.decode(), **extra})
        assert r.status_code == 302
        return _flash(admin.page("/admin/settings/tls"))

    _, other_key, _, _ = _cert(["drs.test", "*.drs.test"])
    assert any("私鑰與憑證不配對" in m for m in up(good, other_key))
    old, okey, _, _ = _cert(["drs.test", "*.drs.test"], days=(-30, -1))
    assert any("憑證已過期" in m for m in up(old, okey))
    narrow, nkey, _, _ = _cert(["drs.test", "t1.drs.test"])
    assert any("憑證沒有涵蓋：t2.drs.test" in m for m in up(narrow, nkey))
    der = cert.public_bytes(serialization.Encoding.DER)
    assert any("不是 PEM 格式" in m for m in up(der.hex().encode(), gkey))
    _, _, _, key = _cert(["x"])
    enc = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.BestAvailableEncryption(b"pw"))
    assert any("私鑰有密碼保護" in m for m in up(good, enc))
    import io

    r = admin.post("/admin/settings/tls/upload", {"cert_file": (io.BytesIO(good + b"#" * tls.MAX_CERT), "big.pem"),
                                                  "key_pem": gkey.decode()}, content_type="multipart/form-data")
    assert r.status_code == 302 and any("憑證檔太大（上限 512 KB）" in m for m in _flash(admin.page("/admin/settings/tls")))
    assert any("請輸入您的帳號與密碼" in m for m in up(good, gkey))  # 沒有再次確認身分
    assert not os.path.exists(os.path.join(req, "request.json"))
    assert not _audits(portal_app, "tls_request")
    # 通過：寫要求檔（0700），request.json 最後產生
    assert any("已送出更換要求" in m for m in up(good, gkey, **admin.reauth("li.dahua")))
    assert stat.S_IMODE(os.stat(req).st_mode) == 0o700
    assert open(os.path.join(req, "cert.pem"), "rb").read() == good
    assert open(os.path.join(req, "key.pem"), "rb").read() == gkey
    meta = json.load(open(os.path.join(req, "request.json")))
    assert meta["action"] == "custom" and meta["by"] == "li.dahua"
    (target, detail), = _audits(portal_app, "tls_request")
    assert "主體 drs.test" in detail and "到期" in detail
    html = admin.page("/admin/settings/tls")
    assert "套用中" in html
    assert any("上一個更換要求還在處理中" in m for m in up(good, gkey, **admin.reauth("li.dahua")))
    # 主機處理完：刪除要求、寫結果；失敗結果顯示在頁面與健康檢查
    for fn in ("request.json", "cert.pem", "key.pem"):
        os.unlink(os.path.join(req, fn))
    (tls_dirs / "tls_status.json").write_text(json.dumps({"ok": False, "at": "2026-12-10 10:00", "message": "nginx -t 失敗，已還原"}))
    html = admin.page("/admin/settings/tls")
    assert "失敗" in html and "nginx -t 失敗，已還原" in html
    from app import doctor

    with _ctx(portal_app):
        item = {i["name"]: i for i in doctor.run()}["最近一次憑證更換"]
    assert item["status"] == "warn" and "nginx -t 失敗" in item["detail"]


def test_tls_self_signed_and_project_cannot_upload(portal_app, admin, tls_dirs, app):
    import os

    from app import tls

    r = admin.post("/admin/settings/tls/self-signed", {})
    assert any("請輸入您的帳號與密碼" in m for m in _flash(admin.page(r.headers["Location"])))
    admin.post("/admin/settings/tls/self-signed", admin.reauth("li.dahua"))
    with _ctx(portal_app):
        req = tls.request_dir()
    assert json.load(open(os.path.join(req, "request.json")))["action"] == "self-signed"
    assert not os.path.exists(os.path.join(req, "cert.pem"))
    assert [d for _, d in _audits(portal_app, "tls_request")] == ["改回自簽憑證"]
    # 專案：唯讀，上傳的網址不存在
    from test_flow import _admin_browser

    b = _admin_browser(app)
    assert "更換憑證（主機管理員）" in b.get("/admin/settings/tls")
    assert b.c.post("/admin/settings/tls/upload", data={"csrf_token": b.tok}).status_code == 404
    assert b.c.post("/admin/settings/tls/self-signed", data={"csrf_token": b.tok}).status_code == 404


# ---------------------------------------------------------------- 備份還原（金鑰不進備份；還原清除工作階段、名單版本 + 1）


@pytest.mark.skipif(not __import__("os").path.isdir(__import__("conftest").PG_BIN), reason="需要與資料庫相同版本的 PostgreSQL 用戶端工具")
def test_portal_backup_excludes_keys_and_restore_wipes_sessions(portal_app, admin):
    import os

    from app import backup, db, maint
    from app.models import MaintJob, UserSession

    html = admin.page("/admin/settings/backup")
    assert "簽章金鑰不包含在備份中" in html
    # 設定錯誤時（金鑰資料夾在 instance 底下）私鑰也不會被複製進備份
    keys = os.path.join(portal_app.instance_path, "keys")
    os.makedirs(os.path.join(keys, "t1"), exist_ok=True)
    with open(os.path.join(keys, "t1", "k1.key"), "w") as fh:
        fh.write("-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----\n")
    with open(os.path.join(portal_app.instance_path, "note.txt"), "w") as fh:
        fh.write("x")
    portal_app.config["DR_PORTAL_KEYS_DIR"] = keys
    _touch(portal_app, "t1")  # 備份中 t1 的名單版本是 1
    with _ctx(portal_app):
        name, _ = backup.create("manual")
        path = backup.path_of(name)
    files = [os.path.relpath(os.path.join(d, f), path) for d, _, fs in os.walk(path) for f in fs]
    assert "files/note.txt" in files and not any("keys" in f or f.endswith(".key") for f in files), files
    assert "PRIVATE KEY" not in open(os.path.join(path, "SHA256SUMS")).read()
    # 備份之後名單版本變成 2（專案已看過 2）：還原後是 max(2, 1) + 1 = 3，不會剛好等於專案看過的版本
    uid = _mk(portal_app, "wang.xiaoming")
    admin.post("/admin/accounts/grant", {"user_id": uid, "project": "t1", "role": "first_line"})
    assert _rev(portal_app, "t1") == 2
    with _ctx(portal_app):
        assert UserSession.query.count() >= 1
        job = MaintJob(kind="restore", trigger="manual", param=name)
        db.session.add(job)
        db.session.commit()
        assert maint._run_job(job) is True
        assert UserSession.query.count() == 0
        done = MaintJob.query.filter_by(kind="restore").order_by(MaintJob.id.desc()).first()
        assert "所有人需重新登入" in done.message
    assert _rev(portal_app, "t1") == 3 and _rev(portal_app, "t2") == 2  # 沒有紀錄的專案也一定改變
    assert _audits(portal_app, "restore")
    r = admin.c.get("/admin/settings/backup")
    assert r.status_code == 303 and r.headers["Location"] == "/admin"  # 工作階段已清除


# ---------------------------------------------------------------- 系統資訊、版本紀錄


def test_sysinfo_portal_services_and_export(portal_app, admin):
    from app import sysinfo

    with _ctx(portal_app):
        units = sysinfo.units()
    assert units == ("rallydrs-web@portal", "rallydrs-maint@portal", "rallydrs-portal-api.service",
                     "rallydrs-upgrade@portal.path", "rallydrs-tls.path", "nginx", "postgresql")
    html = admin.page("/admin/settings/sysinfo")
    assert "PDF 字型" not in html and "OCR 模型" not in html and "rallydrs-portal-api.service" in html
    r = admin.c.get("/admin/settings/sysinfo.json")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    data = json.loads(r.get_data(as_text=True))
    assert "fonts" not in data and "ocr_models" not in data and data["services"]
    assert _audits(portal_app, "sysinfo_export")
    assert "版本紀錄" in admin.page("/admin/settings/versions")


# ---------------------------------------------------------------- 專案、代理權限總覽、手機版面


def test_projects_tab_and_delegations_overview(portal_app, admin):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    _touch(portal_app, "t1")
    html = admin.page("/admin/settings/projects")
    assert "專案T1" in html and "名單版本" in html and 'data-label="金鑰"' in html
    assert portal_app.portal_keys["t1"].kid in html
    assert '/admin/accounts?project=t1">1</a>' in html and 'href="/go/t1?bo=1"' in html
    html = admin.page("/admin/settings/delegations-overview")
    assert "代理權限屬於各專案的簽核流程，請到各專案設定。" in html
    assert 'href="/go/t1?bo=1&amp;to=/delegations"' in html


def test_mobile_layout(portal_app, admin):
    import os

    _mk(portal_app, "new.person")
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    html = admin.page("/")
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in html
    assert 'class="m-menu"' in html  # 選單按鈕（使用者、導覽、登出）
    m = re.search(r'<nav class="m-only m-tiles">(.*?)</nav>', html, re.S)
    assert m and "<b>1</b>等待開通" in m.group(1)
    html = admin.page("/admin/accounts")
    assert 'data-label="帳號"' in html and 'data-label="專案T1"' in html
    assert 'class="list cards"' in admin.page("/admin/settings/projects")
    css = open(os.path.join(portal_app.static_folder, "portal.css"), encoding="utf-8").read()
    assert "(hover: none) and (pointer: coarse)" in css and "table.list.cards.accounts-grid td" in css
    assert "font-size: 16px" in css
    mobile = css.split("(hover: none) and (pointer: coarse)")[1]
    assert ".apply-bar { position: fixed;" in mobile  # 「套用變更」固定在畫面底部


def test_login_security_grace_and_ticket_ttl(portal_app):
    """入口的登入安全頁另有「入口無法連線時的寬限」與「進入票有效時間」（U4：0–30 分鐘），儲存立即生效並記稽核。"""
    from app import sysconf

    _mk(portal_app, "li.dahua", sa=True)
    a = P(portal_app)
    a.login("li.dahua")
    html = a.page("/admin/settings/security")
    assert "入口無法連線時的寬限" in html and "進入票有效時間" in html
    form = {"login_fail_user": "5", "login_fail_ip": "20", "login_lock_minutes": "15", "session_idle_minutes": "120",
            "session_max_hours": "12", "portal_grace_seconds": "600", "ticket_ttl_seconds": "45"}
    r = a.post("/admin/settings/security", {**form, "portal_grace_seconds": "1801"})
    assert r.status_code == 400 and "入口無法連線時的寬限必須介於 0–1800 秒" in r.get_data(as_text=True)
    assert a.post("/admin/settings/security", form).status_code == 302
    with _ctx(portal_app):
        assert sysconf.int_setting("portal_grace_seconds") == 600
        assert sysconf.int_setting("ticket_ttl_seconds") == 45
    assert any("入口無法連線時的寬限 300 → 600" in (d or "") for _t, d in _audits(portal_app, "sys_settings"))


def test_project_login_security_has_no_portal_fields(app):
    """專案的登入安全頁沒有入口專用的兩項。"""
    from app import security

    with app.app_context():
        assert security.settings_table() is security.SETTINGS


# ---------------------------------------------------------------- 直接訪問轉到入口：乾淨的登入網址與登入後回原頁面


def _ret(client):
    with client.session_transaction() as sess:
        return sess.get("login_return")


def _follow(client, url, limit=10):
    """跟著同一個入口內的轉址走；回傳 (最後的回應, 經過的 Location)。"""
    seen = []
    r = client.get(url)
    while r.status_code in (301, 302, 303) and limit:
        loc = r.headers["Location"]
        seen.append(loc)
        if loc.startswith("http") and not loc.startswith(PORTAL_TEST_URL):
            break
        r = client.get(loc[len(PORTAL_TEST_URL):] if loc.startswith(PORTAL_TEST_URL) else loc)
        limit -= 1
    return r, seen


def test_go_not_logged_in_remembers_registered_project(portal_app):
    anon = P(portal_app)
    r = anon.c.get(f"/go/t1?n={N}&bo=0")
    assert r.status_code == 303 and r.headers["Location"] == "/login"
    ret = _ret(anon.c)
    assert ret["k"] == "go" and ret["code"] == "t1" and ret["n"] == N and ret["bo"] is False
    r = anon.c.get(f"/go/t1?n={N}&bo=1")
    assert r.status_code == 303 and r.headers["Location"] == "/admin" and _ret(anon.c)["bo"] is True
    other = P(portal_app)
    assert other.c.get(f"/go/nosuch?n={N}&bo=0").status_code in (303, 404)
    assert _ret(other.c) is None  # 沒有登記的專案：什麼都不記
    # 卡片、Teams 連結（沒有 n）：to 只接受站內路徑
    for to, kept in (("/reports/1", "/reports/1"), ("//evil.example", None), ("https://x.example/", None),
                     ("/" + "a" * 600, None)):
        c = P(portal_app)
        r = c.c.get("/go/t1", query_string={"bo": "0", "to": to})
        assert r.status_code == 303 and r.headers["Location"] == "/login"
        assert _ret(c.c).get("to") == kept and "n" not in _ret(c.c)


def test_go_login_return_after_login(portal_app):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    b = P(portal_app)
    b.c.get(f"/go/t1?n={N}&bo=0")
    r = b.login("wang.xiaoming", front=True)
    assert r.status_code == 302 and r.headers["Location"] in (f"/go/t1?n={N}&bo=0", f"/go/t1?bo=0&n={N}")
    html = b.page(r.headers["Location"])
    assert 'action="https://t1.drs.test/portal/enter"' in html and 'name="t"' in html
    assert _ret(b.c) is None
    # 登入失敗時保留，之後成功再回去
    _mk(portal_app, "stopped", disabled=True)
    b2 = P(portal_app)
    b2.c.get(f"/go/t1?n={N}&bo=0")
    assert b2.login("stopped", front=True).status_code == 200
    assert _ret(b2.c) is not None
    r = b2.login("wang.xiaoming", front=True)
    assert r.status_code == 302 and r.headers["Location"].startswith("/go/t1?")


def test_go_login_return_too_old_goes_to_cards(portal_app):
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    b = P(portal_app)
    b.c.get(f"/go/t1?n={N}&bo=0")
    with b.c.session_transaction() as sess:
        ret = sess["login_return"]
        ret["at"] -= 541
        sess["login_return"] = ret
    r = b.login("wang.xiaoming", front=True)
    assert r.status_code == 302 and r.headers["Location"] == "/"


def test_go_login_return_revalidated(portal_app):
    """session 中的 login_return 被改成未登記的專案或外部路徑：一律不採用。"""
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    for ret, home in (({"k": "go", "code": "evil", "bo": False}, "/"),
                      ({"k": "go", "code": "t1", "n": "short", "bo": False}, "/"),
                      ({"k": "go", "code": "t1", "bo": False, "to": "//evil.example"}, "/go/t1?bo=0"),  # to 丟掉
                      ({"k": "path", "path": "https://evil.example/"}, "/"),
                      ({"k": "path", "path": "//evil.example"}, "/")):
        b = P(portal_app)
        b.page("/login")
        with b.c.session_transaction() as sess:
            sess["login_return"] = {**ret, "at": int(datetime.now().timestamp())}
        r = b.login("wang.xiaoming", front=True)
        assert r.status_code == 302 and r.headers["Location"] == home, ret


def test_legacy_next_and_notice_codes(portal_app):
    _mk(portal_app, "li.dahua", sa=True)
    a = P(portal_app)
    r = a.c.get("/admin?next=/portal/accounts")
    assert r.status_code == 303 and r.headers["Location"] == "/admin"
    assert _ret(a.c) == {"k": "path", "path": "/portal/accounts", "at": _ret(a.c)["at"]}
    r = a.login("li.dahua")
    assert r.status_code == 302 and r.headers["Location"] == "/portal/accounts"
    c = P(portal_app)
    r = c.c.get("/admin?next=https://evil.example/")
    assert r.status_code == 303 and r.headers["Location"] == "/admin" and _ret(c.c) is None
    for url, text in (("/login?bye=1", "已登出所有專案。"), ("/login?m=bye", "已登出所有專案。"),
                      ("/login?m=fail", "登入連結無效或已過期，請重新進入。"),
                      ("/admin?m=fail", "登入連結無效或已過期，請重新進入。")):
        c = P(portal_app)
        r = c.c.get(url)
        bare = url.split("?")[0]
        assert r.status_code == 303 and r.headers["Location"] == bare, url
        assert text in c.page(bare)
    # 不認得的代碼：照常顯示登入頁（不轉址、不顯示任何提示）
    c = P(portal_app)
    html = c.page("/login?m=https://evil.example/")
    assert "已登出所有專案。" not in html and "登入連結無效" not in html
    # 已登入：提示後到卡片
    r = a.c.get("/login?m=bye")
    assert r.status_code == 303 and r.headers["Location"] == "/"


def test_login_forms_post_to_bare_url(portal_app):
    c = P(portal_app)
    c.c.get(f"/go/t1?n={N}&bo=0")
    assert 'action="/login"' in c.page("/login")
    assert 'action="/admin"' in c.page("/admin")


def test_deep_link_chain_ends_on_clean_login(portal_app, project_portal_app):
    """專案網址（沒有登入）→ 入口 /go → 入口登入頁：網址列最後是乾淨的 https://<網域>/login；登入後回到原頁面。"""
    from urllib.parse import urlsplit

    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", False)})
    proj = project_portal_app.test_client()
    r = proj.get("/reports/5?x=1")
    assert r.status_code == 303
    portal = P(portal_app)
    last, seen = _follow(portal.c, r.headers["Location"][len(PORTAL_TEST_URL):])
    assert last.status_code == 200 and seen[-1] == "/login"
    assert f"{PORTAL_TEST_URL}{seen[-1]}" == f"{PORTAL_TEST_URL}/login"
    r = portal.login("wang.xiaoming", front=True)
    html = portal.page(r.headers["Location"])
    token = re.search(r'name="t" value="([^"]+)"', html).group(1)
    r = proj.post("/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303 and urlsplit(r.headers["Location"]).path == "/reports/5"
    assert r.headers["Location"].endswith("/reports/5?x=1")
    # /admin 開頭：停在乾淨的 /admin
    proj2 = project_portal_app.test_client()
    r = proj2.get("/admin/settings/backup")
    last, seen = _follow(P(portal_app).c, r.headers["Location"][len(PORTAL_TEST_URL):])
    assert last.status_code == 200 and seen[-1] == "/admin"


def test_go_without_nonce_mints_start_pass(portal_app, project_portal_app):
    """入口卡片 /go/<p>?bo=… → 專案 /portal/enter?g=<進入通行證> → 入口 /go?n=… → 進入票 → 專案首頁。"""
    import base64
    from urllib.parse import parse_qs, urlsplit

    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", True)})
    b = P(portal_app)
    b.login("wang.xiaoming", front=True)
    r = b.c.get("/go/t1", query_string={"bo": "0", "to": "/reports/1"})
    assert r.status_code == 303 and r.headers["Location"].startswith("https://t1.drs.test/portal/enter?g=")
    assert r.headers["Cache-Control"] == "no-store"
    g = parse_qs(urlsplit(r.headers["Location"]).query)["g"][0]
    payload = g.split(".")[2]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert set(claims) == {"typ", "iss", "aud", "iid", "iat", "exp", "jti", "bo", "next"}
    assert claims["typ"] == "start" and claims["aud"] == "t1" and claims["iss"] == PORTAL_TEST_URL
    assert claims["iid"] == PORTAL_TEST_IID and claims["exp"] - claims["iat"] <= 60
    assert claims["bo"] is False and claims["next"] == "/reports/1"
    assert len(_audits(portal_app, "project_enter")) == 1
    # 專案接受通行證 → 回入口 /go?n= → 進入票（不再重複記錄 project_enter）
    proj = project_portal_app.test_client()
    r = proj.get(r.headers["Location"][len("https://t1.drs.test"):])
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    html = b.page(r.headers["Location"][len(PORTAL_TEST_URL):])
    token = re.search(r'name="t" value="([^"]+)"', html).group(1)
    assert len(_audits(portal_app, "project_enter")) == 1
    r = proj.post("/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303 and r.headers["Location"].endswith("/reports/1")
    with project_portal_app.app_context():
        from app.models import AuditLog

        assert AuditLog.query.filter_by(action="suspicious_access").count() == 0
    # 後台卡片：bo=1
    r = b.c.get("/go/t1", query_string={"bo": "1"})
    assert r.status_code == 303  # 一般身分登入入口：以後台身分要重新登入後台
    assert r.headers["Location"] == "/admin"


def test_go_falls_back_to_start_for_v52_project(portal_app):
    """入口先升級（文件的順序）、專案還是 v5.2（沒有回報 start_pass）：卡片與後台連結用專案的 /portal/start，
    不送專案不認得的進入通行證（v5.2 的 GET /portal/enter 回 405）。"""
    reg, keys = portal_app.registry_dir, portal_app.portal_keys
    write_fragment(reg, "t1", registry_fragment("t1", keys["t1"].kid, version="5.2.3", features=[]))
    _mk(portal_app, "wang.xiaoming", grants={"t1": ("second_line", True)})
    b = P(portal_app)
    b.login("wang.xiaoming")
    r = b.c.get("/go/t1", query_string={"bo": "1", "to": "/delegations"})
    assert r.status_code == 303
    assert r.headers["Location"] == "https://t1.drs.test/portal/start?bo=1&next=%2Fdelegations"
    assert _audits(portal_app, "project_enter") == []  # 進入紀錄在簽發進入票那一步
    r = b.c.get("/go/t1", query_string={"bo": "0"})
    assert r.headers["Location"] == "https://t1.drs.test/portal/start?bo=0"
    # 回報 start_pass 的專案（v5.3 起）：進入通行證
    write_fragment(reg, "t1", registry_fragment("t1", keys["t1"].kid))
    r = b.c.get("/go/t1", query_string={"bo": "0"})
    assert r.headers["Location"].startswith("https://t1.drs.test/portal/enter?g=")


def test_portal_info_reports_start_pass(project_portal_app):
    from app.portal import registry

    r = project_portal_app.test_cli_runner().invoke(args=["portal-info"])
    data = json.loads(r.output.strip().splitlines()[-1])
    assert data["features"] == ["start_pass", "tutorials"]
    proj = registry.parse("t1", {**data, "code": "t1", "url": "https://t1.drs.test"})
    assert proj.start_pass and proj.tutorials
    with pytest.raises(registry.RegistryError):
        registry.parse("t1", {**data, "code": "t1", "url": "https://t1.drs.test", "features": ["Bad-Feature"]})


def test_login_pages_csp_allow_project_redirect(portal_app):
    """登入表單送出 → /go/<專案>?bo=&to=（沒有 n）→ 303 專案的 /portal/enter?g=：瀏覽器對表單送出後的轉址也檢查
    form-action，所以入口的頁面允許 https://*.<入口網域>（只有這個網域）；交接頁仍由 /go 自己指定只允許該專案。"""
    from conftest import PORTAL_TEST_DOMAIN

    for url in ("/login", "/admin"):
        r = P(portal_app).c.get(url)
        assert r.status_code == 200
        fa = r.headers["Content-Security-Policy"].split("form-action", 1)[1].split(";", 1)[0].split()
        assert fa == ["'self'", f"https://*.{PORTAL_TEST_DOMAIN}"]
