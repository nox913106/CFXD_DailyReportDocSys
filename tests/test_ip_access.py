"""IP 備援入口（DNS 無法使用時，主機 rallydrs ip-access）：https://<IP>/ 是平台入口、https://<IP>:<連接埠>/ 是各專案。

規則與網域相同（沒有入口簽發的工作階段一律轉到入口、記「疑似異常連線」），轉址、進入票的 iss 與 Origin、CSP 都依
這次請求的網址種類（網域或 IP）選擇，兩種不混用；工作階段綁定網址種類；從 IP 登入入口另記「IP 備援入口登入」。
測試只用文件用的位址（192.0.2.x）。"""

import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import PORTAL_TEST_IID, PORTAL_TEST_URL, registry_fragment, write_fragment

IP = "192.0.2.10"
IP_PORTAL = f"https://{IP}"
IP_T1 = f"https://{IP}:11443"
CLIENT = "198.51.100.7"
ENV = {"REMOTE_ADDR": CLIENT}
N = "A" * 43
PW = "a-very-long-pass"


def _q(loc):
    return {k: v[0] for k, v in parse_qs(urlsplit(loc).query).items()}


def _audits(app, action):
    from app.models import AuditLog

    with app.app_context():
        return [(a.target, a.detail) for a in AuditLog.query.filter_by(action=action).order_by(AuditLog.id)]


@pytest.fixture
def papp(project_portal_app):
    """專案 t1（入口登入），開啟 IP 備援入口：專案 https://192.0.2.10:11443，入口 https://192.0.2.10。"""
    project_portal_app.config.update(DR_IP_URL=IP_T1 + "/", DR_PORTAL_IP_URL=IP_PORTAL)
    return project_portal_app


# ---------------------------------------------------------------- 網址


@pytest.mark.parametrize("raw,want", [
    ("https://192.0.2.10", "https://192.0.2.10"),
    ("https://192.0.2.10/", "https://192.0.2.10"),
    ("https://192.0.2.10:443", "https://192.0.2.10"),
    ("https://192.0.2.10:11443", "https://192.0.2.10:11443"),
    ("http://192.0.2.10", ""),
    ("https://192.0.2.10/x", ""),
    ("https://192.0.2.10?x=1", ""),
    ("https://u@192.0.2.10", ""),
    ("https://drs.example.internal", ""),
    ("https://127.0.0.1", ""),
    ("https://0.0.0.0", ""),
    ("https://192.0.2.010", ""),
    ("https://[2001:db8::1]", ""),
    ("https://192.0.2.10:99999", ""),
    ("", ""),
])
def test_valid_ip_url(raw, want):
    from app.naming import valid_ip_url

    assert valid_ip_url(raw) == want


def test_variant_helpers(papp):
    from app import naming

    with papp.test_request_context("/", base_url=IP_T1):
        assert naming.ip_url() == IP_T1 and naming.ip_host() == f"{IP}:11443"
        assert naming.via_ip() and naming.host_variant() == "ip"
        assert naming.portal_url_here() == IP_PORTAL
    with papp.test_request_context("/", base_url=f"https://{IP}:12443"):  # 其他連接埠（另一個專案）：不是這個專案的 IP 網址
        assert not naming.via_ip() and naming.portal_url_here() == PORTAL_TEST_URL
    with papp.test_request_context("/", base_url="https://t1.drs.test"):
        assert not naming.via_ip() and naming.host_variant() == "dom"
        assert naming.portal_url_here() == PORTAL_TEST_URL
    papp.config["DR_IP_URL"] = "https://not-an-ip.example"
    with papp.test_request_context("/", base_url=IP_T1):
        assert naming.ip_url() == "" and not naming.via_ip() and naming.portal_url_here() == PORTAL_TEST_URL


# ---------------------------------------------------------------- 閘門：從 IP 直接訪問專案


@pytest.mark.parametrize("path,bo", [("/", False), ("/reports/5?x=1", False), ("/login", False), ("/admin", True),
                                     ("/admin/settings/backup", True), ("/static/style.css", False),
                                     ("/portal/enter", False)])
def test_gate_on_ip_redirects_to_ip_portal(papp, path, bo):
    c = papp.test_client()
    r = c.get(IP_T1 + path, environ_base=ENV)
    assert r.status_code == 303, (path, r.status_code)
    loc = r.headers["Location"]
    assert loc.startswith(f"{IP_PORTAL}/go/t1?n="), loc
    assert _q(loc)["bo"] == ("1" if bo else "0")
    [(target, detail)] = _audits(papp, "suspicious_access")
    assert target == CLIENT and "疑似異常連線" in detail and f"來源 {CLIENT}" in detail
    assert f"經 IP 備援入口 {IP_T1}" in detail


def test_gate_on_domain_unchanged(papp):
    r = papp.test_client().get("https://t1.drs.test/reports/5", environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    [(_target, detail)] = _audits(papp, "suspicious_access")
    assert "IP 備援入口" not in detail


@pytest.mark.parametrize("path,bo", [("/reports/5", False), ("/admin/settings/backup", True)])
def test_gate_on_ip_xhr_401(papp, path, bo):
    r = papp.test_client().get(IP_T1 + path, headers={"X-Requested-With": "XMLHttpRequest"}, environ_base=ENV)
    assert r.status_code == 401
    assert r.get_json()["login"] == f"{IP_PORTAL}/{'admin' if bo else 'login'}"
    assert r.headers.getlist("Set-Cookie") == []


def test_gate_on_ip_cross_site_goes_to_clean_ip_login(papp):
    r = papp.test_client().post(IP_T1 + "/reports/new", data={"x": "1"}, environ_base=ENV,
                                headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                         "Sec-Fetch-Dest": "document"})
    assert r.status_code == 303 and r.headers["Location"] == f"{IP_PORTAL}/login"


# ---------------------------------------------------------------- 進入票：網域與 IP 不混用


def _start(c, base):
    r = c.get(base + "/reports/5")
    assert r.status_code == 303
    with c.session_transaction(base_url=base) as s:
        return s["portal_state"]["s"]


def _enter(c, base, token, origin):
    return c.post(base + "/portal/enter", data={"t": token}, headers={"Origin": origin} if origin else {})


def test_ip_ticket_accepted_on_ip_and_binds_session(papp, mint_ticket):
    from app import security

    c = papp.test_client()
    state = _start(c, IP_T1)
    r = _enter(c, IP_T1, mint_ticket("t1", state=state, iss=IP_PORTAL), IP_PORTAL)
    assert r.status_code == 303 and r.headers["Location"] in ("/reports/5", f"{IP_T1}/reports/5"), r.headers["Location"]
    with c.session_transaction(base_url=IP_T1) as s:
        assert s[security.HOST_VARIANT] == "ip"
    assert c.get(IP_T1 + "/reports").status_code == 200
    [(_, detail)] = _audits(papp, "portal_enter")
    assert f"IP 備援入口 {IP_T1}" in detail


@pytest.mark.parametrize("iss,origin", [
    (PORTAL_TEST_URL, IP_PORTAL),   # 網域入口簽的票送到 IP：iss 不符
    (IP_PORTAL, PORTAL_TEST_URL),   # Origin 是網域入口：不接受（從 IP 連線只接受 IP 入口）
    (IP_PORTAL, f"https://{IP}:12443"),  # 同一個 IP 的其他連接埠（另一個專案）
    (IP_PORTAL, None),
])
def test_ip_enter_refuses_other_variant(papp, mint_ticket, iss, origin):
    from app.models import UserSession

    c = papp.test_client()
    state = _start(c, IP_T1)
    r = _enter(c, IP_T1, mint_ticket("t1", state=state, iss=iss), origin)
    assert r.status_code in (303, 403)
    if r.status_code == 303:
        assert r.headers["Location"].startswith(f"{IP_PORTAL}/"), r.headers["Location"]
    with papp.app_context():
        assert UserSession.query.count() == 0


@pytest.mark.parametrize("iss,origin", [(IP_PORTAL, IP_PORTAL), (IP_PORTAL, PORTAL_TEST_URL),
                                        (PORTAL_TEST_URL, IP_PORTAL)])
def test_domain_enter_refuses_ip_ticket_or_origin(papp, mint_ticket, iss, origin):
    from app.models import UserSession

    c = papp.test_client()
    dom = "https://t1.drs.test"
    state = _start(c, dom)
    r = _enter(c, dom, mint_ticket("t1", state=state, iss=iss), origin)
    assert r.status_code in (303, 403)
    if r.status_code == 303:
        assert r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/")
    with papp.app_context():
        assert UserSession.query.count() == 0


def test_session_cookie_replayed_on_other_variant(papp, mint_ticket):
    """網域登入的 cookie 複製到 IP（或反過來）：工作階段刪除、轉到入口、記「疑似異常連線」。"""
    from app.models import UserSession

    c = papp.test_client()
    dom = "https://t1.drs.test"
    state = _start(c, dom)
    assert _enter(c, dom, mint_ticket("t1", state=state), PORTAL_TEST_URL).status_code == 303
    assert c.get(dom + "/reports").status_code == 200
    name = papp.config["SESSION_COOKIE_NAME"]
    value = c.get_cookie(name, domain="t1.drs.test").value
    thief = papp.test_client()
    thief.set_cookie(name, value, domain=IP)
    # 同一個來源剛有過一筆「沒有 cookie」：一般的紀錄會合併（節流），被複製的 cookie 仍一定記一筆
    assert papp.test_client().get(IP_T1 + "/reports", environ_base=ENV).status_code == 303
    r = thief.get(IP_T1 + "/reports", environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{IP_PORTAL}/go/t1?n=")
    rows = _audits(papp, "suspicious_access")
    assert rows and "另一種網址" in rows[-1][1], rows
    with papp.app_context():
        assert UserSession.query.count() == 0  # 原本網域上的登入也一併結束
    assert c.get(dom + "/reports").status_code == 303


def test_logout_on_ip_goes_to_ip_portal(papp, mint_ticket):
    c = papp.test_client()
    state = _start(c, IP_T1)
    assert _enter(c, IP_T1, mint_ticket("t1", state=state, iss=IP_PORTAL), IP_PORTAL).status_code == 303
    html = c.get(IP_T1 + "/reports").get_data(as_text=True)
    tok = re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)
    r = c.post(IP_T1 + "/logout", data={"csrf_token": tok}, headers={"Origin": IP_T1, "Referer": IP_T1 + "/reports"})
    assert r.status_code == 303 and r.headers["Location"] == f"{IP_PORTAL}/login?m=bye"


def test_csp_form_action_follows_variant(papp, mint_ticket):
    c = papp.test_client()
    state = _start(c, IP_T1)
    _enter(c, IP_T1, mint_ticket("t1", state=state, iss=IP_PORTAL), IP_PORTAL)
    csp = c.get(IP_T1 + "/reports").headers["Content-Security-Policy"]
    assert f"form-action 'self' {IP_PORTAL};" in csp
    assert "Strict-Transport-Security" not in c.get(IP_T1 + "/reports").headers


def test_healthz_reports_cookie_names_for_doctor(papp):
    c = papp.test_client()
    c.set_cookie("rallydrs_t1", "x", domain=IP)
    c.set_cookie("other", "y", domain=IP)
    r = c.get(IP_T1 + "/healthz", headers={"X-Rallydrs-Doctor": "1"})
    assert r.status_code == 200 and r.get_json()["cookies"] == ["other", "rallydrs_t1"]
    assert "cookies" not in c.get(IP_T1 + "/healthz").get_json()


# ---------------------------------------------------------------- 入口：登記資料、卡片、進入、登入紀錄


def test_registry_ip_url():
    from app.portal import registry

    p = registry.parse("t1", registry_fragment("t1", ip_url=IP_T1))
    assert p.ip_url == IP_T1 and p.url == "https://t1.drs.test"
    assert registry.parse("t1", registry_fragment("t1")).ip_url == ""
    for bad in ("http://192.0.2.10:11443", "https://192.0.2.10:11443/x", "https://t1.drs.test", "https://192.0.2.010:1"):
        with pytest.raises(registry.RegistryError):
            registry.parse("t1", registry_fragment("t1", ip_url=bad))


def _mk(app, username, grants, local=False):
    from werkzeug.security import generate_password_hash

    from app import db
    from app.models import PortalGrant, User

    with app.app_context():
        u = User(username=username, display_name=username, kind="local" if local else "ad")
        u.set_role("admin" if local else "member")
        if local:
            u.password_hash = generate_password_hash(PW)
        db.session.add(u)
        db.session.flush()
        for code, (r, s) in grants.items():
            db.session.add(PortalGrant(user_id=u.id, project=code, role=r, sys_admin=s))
        db.session.commit()
        return u.id


class Browser:
    def __init__(self, app, base):
        self.c = app.test_client()
        self.base = base
        self.tok = None

    def page(self, path, status=200):
        r = self.c.get(self.base + path, environ_base=ENV)
        assert r.status_code == status, (path, r.status_code, r.headers.get("Location"))
        html = r.get_data(as_text=True)
        m = re.search(r'name="csrf-token" content="([^"]+)"', html)
        if m:
            self.tok = m.group(1)
        return html

    def login(self, username, front=False, local=False):
        url = "/login" if front else "/admin"
        self.page(url)
        data = {"username": username, "password": PW, "csrf_token": self.tok}
        if not front:
            data["method"] = "local" if local else "ad"
        return self.c.post(self.base + url, data=data, environ_base=ENV,
                           headers={"Origin": self.base, "Referer": self.base + url})


@pytest.fixture
def ipportal(portal_app, portal_keys):
    portal_app.config["DR_IP_URL"] = IP_PORTAL
    write_fragment(portal_app.registry_dir, "t1", registry_fragment("t1", portal_keys["t1"].kid, ip_url=IP_T1))
    return portal_app


def test_portal_ip_login_go_uses_ip_url(ipportal):
    from app.portal import tickets

    _mk(ipportal, "wang.xiaoming", {"t1": ("second_line", True), "t2": ("first_line", False)})
    b = Browser(ipportal, IP_PORTAL)
    r = b.login("wang.xiaoming")
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    [(target, detail)] = _audits(ipportal, "ip_login")
    assert target == "wang.xiaoming" and "IP 備援入口登入：後台" in detail and f"來源 {CLIENT}" in detail
    html = b.page("/")
    assert f"IP 備援：{IP}:11443" in html
    r = b.c.get(f"{IP_PORTAL}/go/t1?n={N}&bo=1", environ_base=ENV)
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert f'action="{IP_T1}/portal/enter"' in html
    assert f"form-action {IP_T1};" in r.headers["Content-Security-Policy"]
    token = re.search(r'name="t" value="([^"]+)"', html).group(1)
    claims = tickets.verify(token, tickets.load_pubkeys(ipportal.portal_keys["t1"].pub_file), iss=IP_PORTAL,
                            aud="t1", iid=PORTAL_TEST_IID)
    assert claims["usr"] == "wang.xiaoming"
    assert "IP 備援入口" in _audits(ipportal, "project_enter")[-1][1]
    # 卡片、後台連結（沒有 n）：進入通行證轉到專案的 IP 網址
    r = b.c.get(f"{IP_PORTAL}/go/t1?bo=0", environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{IP_T1}/portal/enter?g=")
    # 沒有 IP 網址的專案：不改送到網域（不混用）
    r = b.c.get(f"{IP_PORTAL}/go/t2?n={N}&bo=0", environ_base=ENV)
    assert r.status_code == 400 and "還沒有 IP 備援網址" in r.get_data(as_text=True)
    # 入口頁面的 CSP：表單送出後可以轉到這個 IP 的專案連接埠
    csp = b.c.get(f"{IP_PORTAL}/", environ_base=ENV).headers["Content-Security-Policy"]
    assert f"form-action 'self' {IP_PORTAL}:*;" in csp


def test_portal_domain_login_unchanged(ipportal):
    _mk(ipportal, "wang.xiaoming", {"t1": ("second_line", True)})
    b = Browser(ipportal, PORTAL_TEST_URL)
    assert b.login("wang.xiaoming").status_code == 302
    assert _audits(ipportal, "ip_login") == []
    html = b.c.get(f"{PORTAL_TEST_URL}/go/t1?n={N}&bo=1", environ_base=ENV).get_data(as_text=True)
    assert 'action="https://t1.drs.test/portal/enter"' in html
    csp = b.c.get(f"{PORTAL_TEST_URL}/", environ_base=ENV).headers["Content-Security-Policy"]
    assert "form-action 'self' https://*.drs.test;" in csp


def test_portal_session_bound_to_variant(ipportal):
    _mk(ipportal, "wang.xiaoming", {"t1": ("second_line", True)})
    b = Browser(ipportal, PORTAL_TEST_URL)
    assert b.login("wang.xiaoming").status_code == 302
    assert b.c.get(f"{PORTAL_TEST_URL}/", environ_base=ENV).status_code == 200
    name = ipportal.config["SESSION_COOKIE_NAME"]
    value = b.c.get_cookie(name, domain="drs.test").value
    thief = ipportal.test_client()
    thief.set_cookie(name, value, domain=IP)
    r = thief.get(f"{IP_PORTAL}/", environ_base=ENV)
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    rows = _audits(ipportal, "suspicious_access")
    assert rows and "另一種網址" in rows[-1][1]


def test_end_to_end_ip_portal_to_project(ipportal, papp):
    """IP 入口登入 → 專案 IP 連接埠被轉到 IP 入口 → 簽票 → 專案接受（Origin、iss 都是 IP）。"""
    _mk(ipportal, "wang.xiaoming", {"t1": ("second_line", True)})
    portal = Browser(ipportal, IP_PORTAL)
    assert portal.login("wang.xiaoming").status_code == 302
    p1 = papp.test_client()
    r = p1.get(IP_T1 + "/admin/settings/", environ_base=ENV)
    loc = urlsplit(r.headers["Location"])
    assert r.status_code == 303 and f"{loc.scheme}://{loc.netloc}" == IP_PORTAL and loc.path == "/go/t1"
    html = portal.c.get(f"{IP_PORTAL}{loc.path}?{loc.query}", environ_base=ENV).get_data(as_text=True)
    assert f'action="{IP_T1}/portal/enter"' in html
    token = re.search(r'name="t" value="([^"]+)"', html).group(1)
    r = p1.post(IP_T1 + "/portal/enter", data={"t": token}, headers={"Origin": IP_PORTAL}, environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].endswith("/admin/settings/"), r.headers["Location"]
    assert p1.get(IP_T1 + "/admin/settings/", environ_base=ENV).status_code == 200
    # 同一張票送到網域：拒絕
    p2 = papp.test_client()
    p2.get("https://t1.drs.test/")
    r = p2.post("https://t1.drs.test/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=fail"


# ---------------------------------------------------------------- 健康檢查


def test_doctor_ip_items(ipportal):
    from app import db, doctor
    from app.models import AuditLog

    with ipportal.app_context():
        out = []
        doctor._ip_items(out, "設定", ["ldaps://dc1.example.internal", "ldaps://192.0.2.20"])
        items = {i["name"]: i for i in out}
        assert items["IP 備援入口"]["status"] == "ok" and IP_PORTAL in items["IP 備援入口"]["detail"]
        assert items["IP 備援入口登入"]["status"] == "ok"
        # 主機名稱之外已有網域控制站 IP：DNS 失效時可改用 IP，正常
        assert items["DNS 失效時的 AD 登入"]["status"] == "ok"
        assert "192.0.2.20" in items["DNS 失效時的 AD 登入"]["detail"]
        # 只有主機名稱：注意
        out = []
        doctor._ip_items(out, "設定", ["ldaps://dc1.example.internal", "ldaps://dc2.example.internal:636"])
        items = {i["name"]: i for i in out}
        assert items["DNS 失效時的 AD 登入"]["status"] == "warn"
        assert "dc1.example.internal" in items["DNS 失效時的 AD 登入"]["detail"]
        assert "dc2.example.internal" in items["DNS 失效時的 AD 登入"]["detail"]
        # 沒有設定 AD：沒有這一項
        out = []
        doctor._ip_items(out, "設定", ())
        assert "DNS 失效時的 AD 登入" not in {i["name"] for i in out}
        db.session.add(AuditLog(action="ip_login", target="wang.xiaoming", detail="x"))
        db.session.add(AuditLog(action="ip_login", target="li.dahua", detail="x"))
        old = AuditLog(action="ip_login", target="old.user", detail="x")
        old.created_at = datetime.now() - timedelta(hours=30)
        db.session.add(old)
        db.session.commit()
        out = []
        doctor._ip_items(out, "設定", ["ldaps://192.0.2.20"])
        items = {i["name"]: i for i in out}
        it = items["IP 備援入口登入"]
        assert it["status"] == "warn" and "2 次" in it["detail"] and "wang.xiaoming" in it["detail"]
        assert "li.dahua" in it["detail"] and "old.user" not in it["detail"]
        assert "DNS 失效時的 AD 登入" not in items
        # 沒有開啟：沒有項目；格式不對：提醒
        ipportal.config["DR_IP_URL"] = ""
        out = []
        doctor._ip_items(out, "設定", ["ldaps://dc1.example.internal"])
        assert out == []
        ipportal.config["DR_IP_URL"] = "https://dc1.example.internal"
        out = []
        doctor._ip_items(out, "設定", [])
        assert out[0]["status"] == "warn" and "格式不正確" in out[0]["detail"]


def test_audit_labels():
    from app.admin_views import AUDIT_LABELS
    from app.cli import HOST_AUDIT_ACTIONS

    assert AUDIT_LABELS["ip_login"] == "IP 備援入口登入" and "ip_access" in AUDIT_LABELS
    assert "ip_access" in HOST_AUDIT_ACTIONS


# ---------------------------------------------------------------- 主機救援連結從 IP 使用：也要記「IP 備援入口登入」


def _rescue_on(app, base, admin=False):
    from app.portal_entry import create_rescue_link

    with app.test_request_context():
        url, _, _ = create_rescue_link(admin=admin, minutes=10, issued_by="tester")
    token = url.rsplit("/", 1)[1]
    c = app.test_client()
    r = c.get(f"{base}/portal/rescue/{token}", environ_base=ENV)
    assert r.status_code == 200
    tok = re.search(r'name="csrf_token" value="([^"]+)"', r.get_data(as_text=True))
    data = {"csrf_token": tok.group(1)} if tok else {}
    r = c.post(f"{base}/portal/rescue/{token}", data=data, environ_base=ENV,
               headers={"Origin": base, "Referer": f"{base}/portal/rescue/{token}"})
    assert r.status_code == 303, r.get_data(as_text=True)[:300]
    return c


def test_rescue_on_project_ip_records_ip_login(papp):
    from app import doctor

    _rescue_on(papp, IP_T1)
    [(target, detail)] = _audits(papp, "ip_login")
    assert target == "rescue#host" and "主機救援連結" in detail and f"來源 {CLIENT}" in detail and IP_T1 in detail
    assert "經 IP 備援入口" in _audits(papp, "rescue_login")[0][1]
    # 入口登入的專案：健康檢查仍列出 IP 登入（救援連結是專案自己的登入）
    with papp.test_request_context():
        items = {i["name"]: i for i in doctor.run()}
    assert items["IP 備援入口登入"]["status"] == "warn" and "rescue#host" in items["IP 備援入口登入"]["detail"]


def test_rescue_on_project_domain_no_ip_login(papp):
    _rescue_on(papp, "https://t1.drs.test")
    assert _audits(papp, "ip_login") == []
    assert len(_audits(papp, "rescue_login")) == 1


def test_rescue_on_portal_ip_records_ip_login(ipportal):
    _rescue_on(ipportal, IP_PORTAL, admin=True)
    [(target, detail)] = _audits(ipportal, "ip_login")
    assert target == "rescue#host" and "主機救援連結（後台）" in detail


# ---------------------------------------------------------------- 入口頁面：IP 的工作階段不連到網域（不混用）


def test_portal_ip_pages_never_link_domain_for_project_without_ip_url(ipportal, portal_keys):
    """尚未改用入口登入（ldap）、沒有 ip_url 的專案：從 IP 登入的入口頁面不給網域的連結（DNS 失效時連不上，也違反不混用），
    改顯示說明；有 ip_url 的同類專案連到 IP 網址；從網域登入時照舊連到網域。"""
    write_fragment(ipportal.registry_dir, "t2", registry_fragment("t2", portal_keys["t2"].kid, auth_mode="ldap"))
    _mk(ipportal, "plat.admin", {"t2": ("second_line", True)}, local=True)
    b = Browser(ipportal, IP_PORTAL)
    assert b.login("plat.admin", local=True).status_code == 302
    for path in ("/", "/admin/settings/projects", "/admin/settings/delegations-overview"):
        html = b.page(path)
        assert "https://t2.drs.test" not in html, path
        assert "沒有 IP 備援網址" in html, path
    # 同一個 ldap 專案有 ip_url：連到 IP
    write_fragment(ipportal.registry_dir, "t2", registry_fragment("t2", portal_keys["t2"].kid, auth_mode="ldap",
                                                                  ip_url=f"https://{IP}:12443"))
    html = b.page("/")
    assert f'href="https://{IP}:12443/"' in html and "https://t2.drs.test" not in html
    assert f'href="https://{IP}:12443/delegations"' in b.page("/admin/settings/delegations-overview")
    # 網域登入：網域的連結
    d = Browser(ipportal, PORTAL_TEST_URL)
    assert d.login("plat.admin", local=True).status_code == 302
    assert 'href="https://t2.drs.test/"' in d.page("/")
    assert 'href="https://t2.drs.test/delegations"' in d.page("/admin/settings/delegations-overview")


def test_tls_hint_names_certificate_mismatch():
    """用 IP 連 ldaps、網域控制站憑證沒有這個 IP：提示重新簽發，而不是貼 CA 憑證。"""
    import ssl

    from app.auth import _tls_hint

    e = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
                                        "IP address mismatch, certificate is not valid for '192.0.2.20'.")
    hint = _tls_hint(e)
    assert "沒有包含這個名稱或 IP（192.0.2.20）" in hint and "貼上公司 CA" not in hint
    e = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
                                        "unable to get local issuer certificate")
    assert "貼上公司 CA 憑證" in _tls_hint(e)


def _tls_server(sans):
    """本機 TLS 伺服器（只完成交握就關閉），憑證由測試 CA 簽發、SAN 為 sans。回傳 (port, ca_pem, stop)。"""
    import datetime as dt
    import ipaddress
    import socket
    import ssl
    import tempfile
    import threading

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = dt.datetime.now(dt.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-ca")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=2))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                       data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                                       encipher_only=False, decipher_only=False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    alt = [x509.IPAddress(ipaddress.ip_address(v[3:])) if v.startswith("IP:") else x509.DNSName(v) for v in sans]
    cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "dc1")]))
            .issuer_name(ca_name).public_key(key.public_key()).serial_number(2)
            .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    d = tempfile.mkdtemp()
    with open(f"{d}/c.pem", "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(f"{d}/k.pem", "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(f"{d}/c.pem", f"{d}/k.pem")
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    srv.settimeout(0.2)
    stop = threading.Event()

    def run():
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except OSError:
                continue
            try:
                conn.settimeout(2)
                with ctx.wrap_socket(conn, server_side=True):
                    pass
            except OSError:
                pass
            finally:
                conn.close()
        srv.close()

    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1], ca.public_bytes(serialization.Encoding.PEM).decode(), stop


def _ldaps_error(port, ca_pem):
    from ldap3 import Connection

    from app.auth import _one_server

    try:
        Connection(_one_server({"ldap_ca_pem": ca_pem, "ldap_timeout": 3}, f"ldaps://127.0.0.1:{port}"), auto_bind=True)
    except Exception as e:  # noqa: BLE001 — 只看錯誤內容
        return e
    return None


def test_ldaps_by_ip_accepts_certificate_with_ip_san(ipportal):
    """ldaps://<IP>：憑證的 IP 位址欄位包含這個 IP 時，憑證檢查通過（ldap3 2.9.1 在 Python 3.12+ 原本會失敗）。"""
    from app.auth import _tls_hint

    port, ca, stop = _tls_server(["dc1.example.internal", "IP:127.0.0.1"])
    try:
        e = _ldaps_error(port, ca)
    finally:
        stop.set()
    # 測試伺服器交握後就關閉，所以仍會失敗，但不能是憑證不符
    assert e is not None
    msg = str(e).lower()
    assert "match" not in msg and "certificate" not in msg, msg
    # 憑證沒有這個 IP：失敗，並提示憑證沒有包含這個 IP
    port, ca, stop = _tls_server(["dc1.example.internal", "IP:192.0.2.20"])
    try:
        e = _ldaps_error(port, ca)
    finally:
        stop.set()
    assert e is not None and "match" in str(e).lower()
    hint = _tls_hint(e)
    assert "沒有包含這個名稱或 IP（127.0.0.1）" in hint and "subjectAltName" not in hint, hint


def test_ip_aware_match_hostname_keeps_name_rules():
    """主機名稱仍用 ldap3 原本的比對；IP 只比對 IP 位址欄位（不接受 DNS 名稱或 CN 剛好寫成 IP）。"""
    import pytest
    from ldap3.core import tls as ldap3_tls

    import app.auth  # noqa: F401 — 匯入時套用

    m = ldap3_tls.match_hostname
    assert getattr(m, "ip_aware", False)
    cert = {"subject": ((("commonName", "dc1"),),),
            "subjectAltName": (("DNS", "dc1.example.internal"), ("DNS", "192.0.2.30"), ("IP Address", "192.0.2.20"),
                               ("IP Address", "2001:DB8:0:0:0:0:0:1\n"))}
    m(cert, "dc1.example.internal")
    m(cert, "192.0.2.20")
    m(cert, "2001:db8::1")
    m(cert, "[2001:db8::1]")
    for bad in ("192.0.2.30", "192.0.2.21", "dc2.example.internal"):
        with pytest.raises(ldap3_tls.CertificateError):
            m(cert, bad)
