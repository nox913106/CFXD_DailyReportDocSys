"""入口內部 API（DR_PORTAL_API=1，/v1/*）：呼叫者辨識與範圍（只看得到自己的成員與自己的工作階段）、
格式檢查、限速、/v1/check 的每一種原因、/v1/members、/v1/logout、/v1/reauth（本人、鎖定與入口登入共用、稽核、
密碼不進記錄）。真正的 Unix socket 與 gunicorn 見 test_portal_socket.py。
"""

import json
import logging
import secrets
from datetime import datetime, timedelta

import pytest
from werkzeug.security import generate_password_hash

from conftest import PEER_ENV, PEER_UIDS, registry_fragment, write_fragment

PW = "a-very-long-pass"


# ---------------------------------------------------------------- 共用


class Api:
    def __init__(self, app):
        self.app = app
        self.c = app.test_client()

    def call(self, method, path, body=None, peer="t1", raw=None, headers=None, **kw):
        uid = peer if isinstance(peer, int) else PEER_UIDS[peer]
        data = raw if raw is not None else (None if body is None else json.dumps(body))
        hdr = dict(headers or {})
        if data is not None:
            hdr.setdefault("Content-Type", "application/json")
        return self.c.open(path, method=method, data=data, headers=hdr, environ_overrides={PEER_ENV: uid}, **kw)

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body, **kw):
        return self.call("POST", path, body, **kw)


@pytest.fixture
def api(portal_api_app):
    return Api(portal_api_app)


def _ctx(app):
    return app.app_context()


def _mk(app, username, grants=None, local=False, disabled=False, sa=False, name=None, email=None):
    from app import db
    from app.models import PortalGrant, User

    with _ctx(app):
        u = User(username=username, display_name=name or username, email=email, kind="local" if local else "ad")
        u.set_role("admin" if local else "member")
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


def _session(app, uid, project="t1", last_seen=None, created=None):
    """入口工作階段 + 發給 project 的進入票紀錄。回傳 psid。"""
    from app import db
    from app.models import TicketIssue, UserSession

    psid = secrets.token_urlsafe(24)
    now = datetime.now()
    with _ctx(app):
        db.session.add(UserSession(id=secrets.token_hex(32), user_id=uid, created_at=created or now,
                                   last_seen=last_seen or now, psid=psid, via="local", backoffice=False))
        if project:
            db.session.add(TicketIssue(jti=secrets.token_urlsafe(16), user_id=uid, project=project, psid=psid,
                                       role="first_line", sys_admin=False, bo=False, issued_at=now, ip="127.0.0.1"))
        db.session.commit()
    return psid


def _issue(app, uid, psid, project):
    from app import db
    from app.models import TicketIssue

    with _ctx(app):
        db.session.add(TicketIssue(jti=secrets.token_urlsafe(16), user_id=uid, project=project, psid=psid,
                                   issued_at=datetime.now()))
        db.session.commit()


def _audits(app, action):
    from app.models import AuditLog

    with _ctx(app):
        return [(a.actor_id, a.target, a.detail) for a in AuditLog.query.filter_by(action=action).order_by(AuditLog.id)]


def _project_row(app, code):
    from app import db
    from app.models import PortalProject

    with _ctx(app):
        row = db.session.get(PortalProject, code)
        if row is not None:
            db.session.expunge(row)
        return row


# ---------------------------------------------------------------- 應用程式與呼叫者


def test_api_app_has_only_v1(portal_api_app, api):
    rules = {r.rule for r in portal_api_app.url_map.iter_rules()}
    assert rules == {"/v1/hello", "/v1/check", "/v1/members", "/v1/logout", "/v1/reauth"}
    assert portal_api_app.static_folder is None
    for path in ("/", "/login", "/admin", "/healthz", "/static/app.js", "/go/t1"):
        r = api.get(path)
        assert r.status_code == 404 and r.is_json, path
    r = api.get("/v1/hello")
    assert r.status_code == 200 and "Set-Cookie" not in r.headers and r.headers["Cache-Control"] == "no-store"


def test_api_startup_guards(portal_app, tmp_path, monkeypatch):
    from app import create_app
    from conftest import isolate_env

    def env(mp, **extra):
        isolate_env(mp, tmp_path / "x")
        for k, v in {"DR_KIND": "portal", "DR_PROJECT": "portal", "AUTH_MODE": "ldap", "SECRET_KEY": "x" * 32,
                     "DATABASE_URL": portal_app.config["SQLALCHEMY_DATABASE_URI"], "DR_PORTAL_API": "1",
                     "DR_PORTAL_REGISTRY_DIR": str(portal_app.registry_dir), **extra}.items():
            mp.setenv(k, v)

    # 正式環境：測試用的對方替換一律拒絕啟動
    with pytest.MonkeyPatch.context() as mp:
        env(mp, DR_PORTAL_PEER_MAP="0:t1")
        with pytest.raises(RuntimeError, match="DR_PORTAL_PEER_MAP"):
            create_app()
    with pytest.MonkeyPatch.context() as mp:
        env(mp)
        with pytest.raises(RuntimeError, match="PEER_RESOLVER"):
            create_app({"PEER_RESOLVER": lambda e: 0})
        app = create_app()  # 沒有替換：可以啟動
        assert app.config["PORTAL_PEER_MAP"] == {}
    # 只能用在入口
    with pytest.MonkeyPatch.context() as mp:
        env(mp, DR_KIND="project", DR_PROJECT="t1", FLASK_DEBUG="1", AUTH_MODE="dev")
        with pytest.raises(RuntimeError, match="DR_PORTAL_API=1 只能用在平台入口"):
            create_app()


def test_hello_and_peer_scoping(portal_api_app, api, monkeypatch, caplog):
    from app.portal import peer

    r = api.get("/v1/hello")
    assert r.status_code == 200
    d = r.get_json()
    assert d["service"] == "portal-api" and d["protocols"] == [1] and d["project"] == "t1"
    assert d["grace"] == 300 and d["ticket_ttl"] == 30 and set(d) == {"service", "version", "commit", "protocols",
                                                                     "project", "grace", "ticket_ttl"}
    assert _project_row(portal_api_app, "t1").last_hello_at is not None
    assert api.get("/v1/hello", peer="t2").get_json()["project"] == "t2"
    # root：只能 hello（沒有專案）
    r = api.get("/v1/hello", peer=0)
    assert r.status_code == 200 and r.get_json()["project"] is None
    for method, path, body in (("GET", "/v1/members", None), ("POST", "/v1/check", {"psid": "x", "sub": 1, "gver": 1}),
                               ("POST", "/v1/logout", {"psid": "x"})):
        assert api.call(method, path, body, peer=0).status_code == 403, path
    # 保留代號、不在登記資料、不是專案的服務帳號（uid 65534）、讀不到對方（None）
    caplog.set_level(logging.WARNING)
    for p in ("portal", "t9", 65534):
        assert api.get("/v1/hello", peer=p).status_code == 403, p
        assert api.get("/v1/members", peer=p).status_code == 403, p
    assert "入口內部 API 拒絕連線" in caplog.text
    portal_api_app.config["PEER_RESOLVER"] = lambda environ: None
    assert api.get("/v1/hello").status_code == 403
    portal_api_app.config["PEER_RESOLVER"] = lambda environ: environ.get(PEER_ENV)
    # 真正的帳號名稱：uid → rallydrs_<代號>（沒有對應表時）
    portal_api_app.config["PORTAL_PEER_MAP"] = {}
    names = {61002: "rallydrs_t2", 61003: "rallydrs_portal", 61004: "rallydrs_t9", 61005: "postgres",
             61006: "rallydrs_portalc"}

    class Pw:
        def __init__(self, name):
            self.pw_name = name

    def getpwuid(uid):
        if uid not in names:
            raise KeyError(uid)
        return Pw(names[uid])

    monkeypatch.setattr(peer.pwd, "getpwuid", getpwuid)
    assert api.get("/v1/hello", peer=61002).get_json()["project"] == "t2"
    for uid in (61003, 61004, 61005, 61006, 61999):
        assert api.get("/v1/hello", peer=uid).status_code == 403, uid
    # 登記資料格式錯誤的專案也拒絕
    portal_api_app.config["PORTAL_PEER_MAP"] = {PEER_UIDS["t2"]: "t2"}
    write_fragment(portal_api_app.registry_dir, "t2", registry_fragment("t2", url="http://t2.drs.test"))
    assert api.get("/v1/hello", peer="t2").status_code == 403


def test_peer_socket_uid_and_map():
    import os
    import socket

    from app.portal import peer

    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        assert peer.socket_uid({"gunicorn.socket": a}) == os.getuid()
    finally:
        a.close()
        b.close()
    t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        assert peer.socket_uid({"gunicorn.socket": t}) is None  # TCP：沒有對方帳號
    finally:
        t.close()
    assert peer.socket_uid({}) is None
    assert peer.parse_map("0:t1, 1001:t2") == {0: "t1", 1001: "t2"}
    for bad in ("x:t1", "0:T1", "0:", "0:t"):
        with pytest.raises(peer.PeerConfigError):
            peer.parse_map(bad)


# ---------------------------------------------------------------- 格式與限速


def test_schema_rejection(portal_api_app, api):
    uid = _mk(portal_api_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    psid = _session(portal_api_app, uid)
    ok = {"psid": psid, "sub": uid, "gver": 1}
    assert api.post("/v1/check", ok).get_json()["valid"] is True
    bad = [
        {**ok, "project": "t2"},  # 多一個欄位（不能指定專案）
        {"psid": psid, "sub": uid},  # 少一個欄位
        {**ok, "sub": str(uid)},
        {**ok, "gver": True},  # bool 不是 int
        {**ok, "sub": -1},
        {**ok, "psid": "x" * 65},
        [ok],
    ]
    for body in bad:
        r = api.post("/v1/check", body)
        assert r.status_code == 400 and r.get_json() == {"error": "bad_request"}, body
    assert api.call("POST", "/v1/check", raw="{not json").status_code == 400
    assert api.call("POST", "/v1/check", raw=json.dumps(ok), headers={"Content-Type": "text/plain"}).status_code == 400
    assert api.call("POST", "/v1/check", raw=json.dumps({**ok, "psid": "x" * 5000})).status_code in (400, 413)
    assert api.call("GET", "/v1/members", raw=json.dumps({"x": 1})).status_code == 400  # GET 不接受內容
    assert api.get("/v1/hello?project=t2").status_code == 400  # 不接受網址參數
    assert api.call("GET", "/v1/check").status_code == 405


def test_rate_limit_per_peer(portal_api_app, api):
    portal_api_app.config["PORTAL_API_RATE"] = (0.001, 3)
    codes = [api.get("/v1/hello").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
    assert api.get("/v1/hello").get_json() == {"error": "rate_limited"}
    assert api.get("/v1/hello", peer="t2").status_code == 200  # 其他專案不受影響


# ---------------------------------------------------------------- /v1/check


def test_check_reasons(portal_api_app, api):
    from app import db
    from app.models import PortalGrant, User, UserSession
    from app.portal import grants, registry

    uid = _mk(portal_api_app, "wang.xiaoming", grants={"t1": ("first_line", False), "t2": ("first_line", False)})
    psid = _session(portal_api_app, uid, last_seen=datetime.now() - timedelta(minutes=5))

    def check(body=None, peer="t1", **over):
        r = api.post("/v1/check", {**{"psid": psid, "sub": uid, "gver": 1}, **(body or {}), **over}, peer=peer)
        assert r.status_code == 200
        return r.get_json()

    d = check()
    assert d == {"valid": True, "reason": "", "gver": 1, "rev": 1}
    with _ctx(portal_api_app):  # 有效：入口工作階段與專案最後連線時間更新
        assert UserSession.query.filter_by(psid=psid).one().last_seen > datetime.now() - timedelta(seconds=30)
    assert _project_row(portal_api_app, "t1").last_check_at is not None
    # 發給 t1 的 psid：t2 不能確認（不透露這個工作階段是否存在）
    assert check(peer="t2") == {"valid": False, "reason": "unknown", "gver": None, "rev": 1}
    assert check(psid="no-such-psid")["reason"] == "unknown"
    assert check(sub=uid + 1000)["reason"] == "unknown"
    # 權限版本
    with _ctx(portal_api_app):
        user = db.session.get(User, uid)
        grants.apply(user, registry.get("t1"), ("second_line", False), None)
        db.session.commit()
    d = check()
    assert d["valid"] is False and d["reason"] == "gver_changed" and d["gver"] == 2 and d["rev"] == 2
    assert check(gver=2)["valid"] is True
    # 移除權限
    with _ctx(portal_api_app):
        PortalGrant.query.filter_by(user_id=uid, project="t1").delete()
        db.session.commit()
    assert check(gver=2)["reason"] == "grant_removed"
    # 停用
    with _ctx(portal_api_app):
        db.session.add(PortalGrant(user_id=uid, project="t1", role="first_line", sys_admin=False))
        db.session.get(User, uid).disabled_at = datetime.now()
        db.session.commit()
    assert check()["reason"] == "disabled"
    with _ctx(portal_api_app):
        db.session.get(User, uid).disabled_at = None
        db.session.commit()
    assert check()["valid"] is True
    # 閒置逾時（入口的登入安全設定）
    with _ctx(portal_api_app):
        UserSession.query.filter_by(psid=psid).one().last_seen = datetime.now() - timedelta(days=2)
        db.session.commit()
    assert check()["reason"] == "expired"
    # 登出（入口工作階段已刪除）
    with _ctx(portal_api_app):
        UserSession.query.filter_by(psid=psid).delete()
        db.session.commit()
    assert check()["reason"] == "logged_out"


def test_check_emergency_account(portal_api_app, api):
    uid = _mk(portal_api_app, "platform-admin", local=True)
    psid = _session(portal_api_app, uid)
    d = api.post("/v1/check", {"psid": psid, "sub": uid, "gver": 0}).get_json()
    assert d["valid"] is True and d["gver"] == 0
    assert api.post("/v1/check", {"psid": psid, "sub": uid, "gver": 1}).get_json()["reason"] == "gver_changed"


# ---------------------------------------------------------------- /v1/members


def test_members_scoped_to_caller(portal_api_app, api):
    a = _mk(portal_api_app, "wang.xiaoming", name="王小明", email="wang.xiaoming@example.internal",
            grants={"t1": ("second_line", True), "t2": ("first_line", False)})
    b = _mk(portal_api_app, "li.dahua", name="李大華", grants={"t2": ("file_manager", True)})
    c = _mk(portal_api_app, "zhang.san", grants={"t1": ("first_line", True)})  # 一線不能是系統管理員
    _mk(portal_api_app, "chen.disabled", grants={"t1": ("first_line", False)}, disabled=True)
    _mk(portal_api_app, "pending.user")  # 沒有任何權限
    _mk(portal_api_app, "platform.ad", sa=True)  # 平台管理員（AD 群組）不會自動成為專案成員
    e = _mk(portal_api_app, "platform-admin", local=True, name="平台緊急帳號")
    _mk(portal_api_app, "old-admin", local=True, disabled=True)
    _mk(portal_api_app, "rescue#host", local=True)
    d = api.get("/v1/members").get_json()
    assert d["rev"] == 1 and d["idle"] == 120 * 60 and d["abs_max_h"] == 12
    got = {m["usr"]: m for m in d["members"]}
    assert set(got) == {"wang.xiaoming", "zhang.san", "platform-admin"}
    assert got["wang.xiaoming"] == {"sub": a, "usr": "wang.xiaoming", "name": "王小明",
                                    "email": "wang.xiaoming@example.internal", "kind": "ad", "role": "second_line",
                                    "sa": True}
    assert got["zhang.san"]["sub"] == c and got["zhang.san"]["sa"] is False
    assert got["platform-admin"] == {"sub": e, "usr": "platform-admin", "name": "平台緊急帳號", "email": "",
                                     "kind": "local", "role": "admin", "sa": False}
    d2 = {m["usr"]: m for m in api.get("/v1/members", peer="t2").get_json()["members"]}
    assert set(d2) == {"wang.xiaoming", "li.dahua", "platform-admin"} and d2["li.dahua"]["sub"] == b
    assert d2["li.dahua"]["role"] == "file_manager" and d2["li.dahua"]["sa"] is True
    # 每一位成員都通過專案端的格式檢查
    from app.members import normalize

    for m in d["members"] + list(d2.values()):
        normalize(m)
    assert _project_row(portal_api_app, "t1").last_check_at is not None
    # 帳號編號世代：每次相同；入口還原後換新（專案依帳號名稱重新連結，不把重複使用的編號當成原來的人）
    assert isinstance(d["epoch"], str) and len(d["epoch"]) == 16
    assert api.get("/v1/members").get_json()["epoch"] == d["epoch"]
    from app import db, maint, sysconf

    with _ctx(portal_api_app):
        maint.after_restore({})
        db.session.commit()
        assert sysconf.get("ticket_log_since")
    assert api.get("/v1/members").get_json()["epoch"] != d["epoch"]


def test_api_process_has_no_cookie_secret(portal_api_app):
    """內部 API 不使用入口網頁簽署 cookie 的 SECRET_KEY（服務檔 UnsetEnvironment=SECRET_KEY；程式也不保留）。"""
    import os

    assert portal_api_app.config["SECRET_KEY"] not in ("test", "x" * 32) and len(portal_api_app.config["SECRET_KEY"]) == 64
    unit = open(os.path.join(os.path.dirname(__file__), "..", "deploy", "rallydrs-portal-api.service"), encoding="utf-8").read()
    assert "UnsetEnvironment=SECRET_KEY" in unit


# ---------------------------------------------------------------- /v1/logout


def test_logout_only_own_psid(portal_api_app, api):
    from app.models import UserSession

    uid = _mk(portal_api_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    psid = _session(portal_api_app, uid, project="t2")
    assert api.post("/v1/logout", {"psid": psid}).get_json() == {"ok": False}  # 發給 t2 的 psid
    with _ctx(portal_api_app):
        assert UserSession.query.filter_by(psid=psid).count() == 1
    assert api.post("/v1/logout", {"psid": psid}, peer="t2").get_json() == {"ok": True}
    with _ctx(portal_api_app):
        assert UserSession.query.filter_by(psid=psid).count() == 0
    rows = _audits(portal_api_app, "logout")
    assert rows == [(uid, "t2", "從專案 專案T2 登出（入口與所有專案一併登出）")]
    # 再登出一次：已經沒有工作階段，不再寫稽核
    assert api.post("/v1/logout", {"psid": psid}, peer="t2").get_json() == {"ok": True}
    assert len(_audits(portal_api_app, "logout")) == 1


# ---------------------------------------------------------------- /v1/reauth


def _reauth(api, psid, username, password=PW, peer="t1", purpose="delete_report", ip="10.1.2.3"):
    r = api.post("/v1/reauth", {"psid": psid, "username": username, "password": password, "purpose": purpose,
                                "ip": ip}, peer=peer)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def test_reauth_self_check_and_audit(portal_api_app, api, caplog):
    caplog.set_level(logging.DEBUG)
    uid = _mk(portal_api_app, "platform-admin", local=True)
    other = _mk(portal_api_app, "li.dahua", local=True)
    psid = _session(portal_api_app, uid)
    assert _reauth(api, psid, "platform-admin") == {"ok": True}
    assert _reauth(api, psid, "PLATFORM-ADMIN@example.internal") == {"ok": True}  # clean_username
    assert _reauth(api, psid, "li.dahua")["error"] == "not_self"  # 別人的帳密（即使正確）
    assert _reauth(api, psid, "platform-admin", peer="t2")["error"] == "bad"  # psid 不是發給 t2 的
    assert _reauth(api, psid, "platform-admin", purpose="backup_restore") == {"ok": True}
    r = api.post("/v1/reauth", {"psid": psid, "username": "platform-admin", "password": PW, "purpose": "drop_db",
                                "ip": "10.1.2.3"})
    assert r.status_code == 400
    ok = _audits(portal_api_app, "reauth_ok")
    assert [(a, t) for a, t, _ in ok] == [(uid, "t1")] * 3
    assert ok[0][2] == "專案T1：刪除正式文件；來源 10.1.2.3" and "還原備份" in ok[2][2]
    fail = _audits(portal_api_app, "reauth_fail")
    assert "帳號不是本人" in fail[0][2] and "入口工作階段已失效" in fail[1][2]
    # 工作階段已登出：不檢查密碼
    from app import db
    from app.models import UserSession

    with _ctx(portal_api_app):
        UserSession.query.filter_by(psid=psid).delete()
        db.session.commit()
    assert _reauth(api, psid, "platform-admin")["error"] == "bad"
    assert other
    # 密碼不出現在任何記錄
    from app.models import AuditLog

    with _ctx(portal_api_app):
        assert not [a for a in AuditLog.query.all() if PW in (a.detail or "")]
    assert PW not in caplog.text


def test_reauth_lockout_shared_with_login(portal_api_app, portal_app, api, caplog):
    from app import security

    caplog.set_level(logging.DEBUG)
    uid = _mk(portal_api_app, "platform-admin", local=True)
    psid = _session(portal_api_app, uid)
    seen = []
    for _ in range(60):
        d = _reauth(api, psid, "platform-admin", password="wrong-password-123")
        seen.append(d["error"])
        if d["error"] == "locked":
            break
    assert seen[0] == "bad" and seen[-1] == "locked" and isinstance(d["minutes"], int) and d["minutes"] > 0
    assert len(_audits(portal_api_app, "login_locked")) == 1
    n = len(_audits(portal_api_app, "reauth_fail"))
    # 鎖定後：正確密碼也不接受，不再寫稽核
    assert _reauth(api, psid, "platform-admin")["error"] == "locked"
    assert len(_audits(portal_api_app, "reauth_fail")) == n
    # 與入口登入共用：後台登入也被擋下
    with portal_app.test_request_context("/admin", environ_base={"REMOTE_ADDR": "10.9.9.9"}):
        assert security.blocked("platform-admin")
    assert "wrong-password-123" not in caplog.text


def test_reauth_ad_account(portal_api_app, api, monkeypatch):
    from app import auth

    uid = _mk(portal_api_app, "wang.xiaoming", grants={"t1": ("first_line", False)})
    psid = _session(portal_api_app, uid)
    assert _reauth(api, psid, "wang.xiaoming") == {"ok": True}  # 開發模式：AD 帳號不檢查密碼
    portal_api_app.config["AUTH_MODE"] = "ldap"
    calls = []

    def fake_ad(username, password, *a, **kw):
        calls.append(username)
        return ("王小明", None) if password == "right-password" else None

    monkeypatch.setattr(auth, "ad_authenticate", fake_ad)
    assert _reauth(api, psid, "wang.xiaoming", password="right-password") == {"ok": True}
    assert _reauth(api, psid, "wang.xiaoming", password="nope-nope")["error"] == "bad"
    assert calls == ["wang.xiaoming", "wang.xiaoming"]

    def down(*a, **kw):
        raise OSError("ldap down")

    monkeypatch.setattr(auth, "ad_authenticate", down)
    assert _reauth(api, psid, "wang.xiaoming", password="right-password")["error"] == "unavailable"
    assert "AD 無法連線" in _audits(portal_api_app, "reauth_fail")[-1][2]
    # 不是 IP 位址的來源記為 ?
    monkeypatch.setattr(auth, "ad_authenticate", fake_ad)
    _reauth(api, psid, "wang.xiaoming", password="right-password", ip="<script>")
    assert _audits(portal_api_app, "reauth_ok")[-1][2].endswith("來源 ?")
