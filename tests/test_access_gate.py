"""直接訪問一律轉到入口（app/access_gate.py）：AUTH_MODE=portal 的專案沒有有效登入時，任何路徑、任何方法都 303 到入口，
記錄「疑似異常連線」或「工作階段過期」（同一來源 10 分鐘一筆，其餘合併）；允許清單；登入標記；AUTH_MODE 不是 portal 時不變。"""

import time
from datetime import datetime, timedelta
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import pytest
from itsdangerous import TimestampSigner, URLSafeTimedSerializer

from conftest import PORTAL_TEST_IID, PORTAL_TEST_URL

IP = "10.0.0.5"
ENV = {"REMOTE_ADDR": IP}
COOKIE = "rallydrs_t1"
MARK = "rallydrs_t1_seen"


@pytest.fixture
def papp(project_portal_app):
    return project_portal_app


@pytest.fixture
def fake(papp):
    return papp.extensions["portal_client"]


def _ctx(app):
    return app.app_context()


def _audits(app, action=None):
    from app.models import AuditLog

    with _ctx(app):
        q = AuditLog.query
        if action:
            q = q.filter_by(action=action)
        return [(a.target, a.detail) for a in q.order_by(AuditLog.id)]


def _gate_rows(app):
    return _audits(app, "suspicious_access") + _audits(app, "session_expired")


def _q(loc):
    return {k: v[0] for k, v in parse_qs(urlsplit(loc).query).items()}


def _state(client):
    with client.session_transaction() as sess:
        return dict(sess.get("portal_state") or {})


def _session_cookie(app, data, age=0):
    """本專案簽發的 session cookie（age 秒以前簽的）。"""
    ser = app.session_interface.get_signing_serializer(app)
    with mock.patch.object(TimestampSigner, "get_timestamp", lambda self: int(time.time()) - age):
        return ser.dumps(data)


def _mark_value(secret="test"):
    return URLSafeTimedSerializer(secret, salt="rallydrs-seen").dumps({"v": 1})


def _set_cookie_headers(r):
    return r.headers.getlist("Set-Cookie")


# ---------------------------------------------------------------- 位置與範圍


def test_gate_runs_first(papp):
    from app import access_gate

    funcs = papp.before_request_funcs[None]
    names = [f.__name__ for f in funcs]
    assert funcs[0] is access_gate.gate
    assert names.index("gate") < names.index("_same_origin_only") < names.index("csrf_protect")
    assert access_gate.ensure_mark in papp.after_request_funcs[None]


ANON_PATHS = ["/", "/reports/5?x=1", "/login", "/admin", "/admin/settings/backup", "/administrator", "/nosuch",
              "/favicon.ico", "/static/style.css", "/healthz", "/portal/start", "/portal/enter",
              "/portal/rescue/bad", "/csrf-token"]


@pytest.mark.parametrize("path", ANON_PATHS)
def test_anonymous_matrix(papp, path):
    c = papp.test_client()
    r = c.get(path, environ_base=ENV)
    assert r.status_code == 303, (path, r.status_code)
    loc = r.headers["Location"]
    assert loc.startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    assert _q(loc)["bo"] == ("1" if path.startswith("/admin") else "0")
    assert r.headers["Cache-Control"] == "no-store"
    [(target, detail)] = _audits(papp, "suspicious_access")
    assert target == IP and "沒有 cookie" in detail


def test_anonymous_double_slash(papp):
    c = papp.test_client()
    r = c.get("/", environ_base=ENV, environ_overrides={"PATH_INFO": "//x"})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "OPTIONS", "PATCH"])
def test_methods(papp, method):
    c = papp.test_client()
    r = c.open("/reports/new", method=method, data={"report_date": "2026-12-01"}, environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    assert _state(c)["next"] == ""  # 只有 GET / HEAD 記住原本的頁面；內容不重送
    assert f"{method} /reports/new" in _audits(papp, "suspicious_access")[0][1]


def test_cross_site_post_without_session(papp):
    c = papp.test_client()
    r = c.post("/reports/new", data={"x": "1"}, headers={"Origin": "https://evil.example"}, environ_base=ENV)
    assert r.status_code == 303
    [(target, detail)] = _audits(papp, "suspicious_access")
    assert target == IP and "POST /reports/new" in detail


@pytest.mark.parametrize("headers", [{"X-Requested-With": "XMLHttpRequest"}, {"X-Autosave": "1"},
                                     {"Accept": "application/json"}])
@pytest.mark.parametrize("path,bo", [("/reports/5", False), ("/admin/settings/backup", True)])
def test_xhr_json_401(papp, headers, path, bo):
    c = papp.test_client()
    r = c.get(path, headers=headers, environ_base=ENV)
    assert r.status_code == 401
    assert r.get_json() == {"ok": False, "error": "請回入口重新登入",
                            "login": f"{PORTAL_TEST_URL}/{'admin' if bo else 'login'}"}
    assert _set_cookie_headers(r) == []
    assert r.headers["Cache-Control"] == "no-store"
    assert len(_audits(papp, "suspicious_access")) == 1


def test_next_preserved(papp):
    c = papp.test_client()
    r = c.get("/reports/5?x=1", environ_base=ENV)
    assert r.status_code == 303
    st = _state(c)
    assert st["next"] == "/reports/5?x=1" and st["bo"] is False and st["why"] == ""
    [(_, detail)] = _audits(papp, "suspicious_access")
    assert "GET /reports/5（含查詢字串）" in detail and "x=1" not in detail


# ---------------------------------------------------------------- cookie 分類


def _expire_idle(app):
    from app import db
    from app.models import UserSession

    with _ctx(app):
        for s in UserSession.query.all():
            s.last_seen = datetime.now() - timedelta(hours=3)
        db.session.commit()


def _delete_sessions(app):
    from app import db
    from app.models import UserSession

    with _ctx(app):
        UserSession.query.delete()
        db.session.commit()


CASES = {
    "garbage": ("suspicious_access", "cookie 簽章錯誤"),
    "bad_mark": ("suspicious_access", "登入標記簽章錯誤"),
    "none": ("suspicious_access", "沒有 cookie"),
    "anon": ("suspicious_access", "未完成登入的 cookie"),
    "mark_only": ("session_expired", "已登出或瀏覽器已關閉"),
    "row_deleted": ("session_expired", "已登出（其他裝置）"),
    "idle": ("session_expired", "閒置逾時"),
    "portal_invalid": ("session_expired", "入口已撤銷"),
    "signature_expired": ("session_expired", "cookie 已逾期"),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_cookie_classes(papp, portal_browser, fake, case):
    b = portal_browser()
    c = b.c
    if case in ("row_deleted", "idle", "portal_invalid"):
        assert b.enter(role="second_line").status_code == 303
        assert c.get("/").status_code == 200
        if case == "row_deleted":
            _delete_sessions(papp)
        elif case == "idle":
            _expire_idle(papp)
        else:
            _make_check_invalid(papp, fake)
    elif case == "garbage":
        c.set_cookie(COOKIE, "garbage")
    elif case == "bad_mark":
        c.set_cookie(MARK, "garbage.value.x")
    elif case == "anon":
        c.set_cookie(COOKIE, _session_cookie(papp, {"csrf_token": "x"}))
    elif case == "mark_only":  # 這個來源曾正常進入過（否則見 test_mark_replay_from_unknown_source_is_suspicious）
        c.set_cookie(MARK, _mark_value())
        _note_entry(papp, IP)
    elif case == "signature_expired":
        age = int(papp.permanent_session_lifetime.total_seconds()) + 86400
        c.set_cookie(COOKIE, _session_cookie(papp, {"_user_id": "1", "sid": "x"}, age=age))
    r = c.get("/reports?y=2", environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    action, reason = CASES[case]
    rows = [(t, d) for t, d in _audits(papp, action) if t == IP]
    assert len(rows) == 1, _gate_rows(papp)
    target, detail = rows[0]
    assert target == IP and reason in detail and "GET /reports（含查詢字串）" in detail
    other = "session_expired" if action == "suspicious_access" else "suspicious_access"
    assert [t for t, _ in _audits(papp, other) if t == IP] == []
    if case == "portal_invalid":  # GET：記住頁面，不顯示「權限已變更」（見 test_portal_logout_get_does_not_flash_changed）
        assert _state(c)["why"] == "" and _state(c)["next"] == "/reports?y=2"


def _make_check_invalid(app, fake):
    """入口確認：這個入口工作階段已登出（與 test_portal_project 的 test_check_invalid_reenters 相同的設定方式）。"""
    from app.portal import client

    with app.test_request_context():
        client.clear_cache()
    fake.set("check", {"valid": False, "reason": "logged_out", "gver": 2, "rev": 1})


# ---------------------------------------------------------------- 節流與合併


def test_throttle_and_flush(papp):
    from app import access_gate, db
    from app.models import GateHit

    c = papp.test_client()
    for _ in range(5):
        assert c.get("/reports", environ_base=ENV).status_code == 303
    assert len(_audits(papp, "suspicious_access")) == 1
    with _ctx(papp):
        [row] = GateHit.query.filter_by(ip=IP).all()
        assert row.suppressed == 4 and not row.flushed
    papp.test_client().get("/x", environ_base={"REMOTE_ADDR": "10.0.0.6"})
    assert [t for t, _ in _audits(papp, "suspicious_access")] == [IP, "10.0.0.6"]
    with _ctx(papp):
        assert access_gate.flush(datetime.now() + timedelta(minutes=11)) == 1
        assert access_gate.flush(datetime.now() + timedelta(minutes=12)) == 0  # 只補一次
    summary = _audits(papp, "suspicious_access")[-1]
    assert summary[0] == IP and "（合併記錄）：來源 " in summary[1] and "另有 4 次" in summary[1]
    # 每分鐘上限：30 個不同來源各一筆，其餘只計數，合併時補一筆
    with _ctx(papp):
        GateHit.query.delete()
        db.session.commit()
    before = len(_audits(papp, "suspicious_access"))
    for i in range(31):
        papp.test_client().get("/", environ_base={"REMOTE_ADDR": f"10.1.0.{i + 1}"})
    assert len(_audits(papp, "suspicious_access")) == before + 30
    with _ctx(papp):
        star = GateHit.query.filter_by(ip="*").one()
        assert star.suppressed == 1
        access_gate.flush(datetime.now() + timedelta(minutes=11))
    t, d = _audits(papp, "suspicious_access")[-1]
    assert t == "*" and "超過每分鐘上限，另有 1 次未逐筆記錄" in d
    # 兩天前的節流資料清除
    with _ctx(papp):
        access_gate.flush(datetime.now() + timedelta(days=3))
        assert GateHit.query.count() == 0


# ---------------------------------------------------------------- 已登入、靜態檔、doctor、healthz


def test_logged_in_unaffected(papp, portal_browser):
    b = portal_browser()
    b.enter(role="second_line")
    n = len(_gate_rows(papp))
    for url in ("/", "/reports", "/archive"):
        assert b.c.get(url, environ_base=ENV).status_code == 200, url
    r = b.c.get("/static/style.css?v=1", environ_base=ENV)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "public, max-age=604800"
    r = b.c.get("/favicon.ico?v=1", environ_base=ENV)
    assert r.status_code == 200 and r.mimetype == "image/png"
    assert b.c.get("/nosuch", environ_base=ENV).status_code == 404  # 錯誤頁只給已登入的人
    assert len(_gate_rows(papp)) == n
    assert [t for t, _ in _gate_rows(papp) if t == IP] == []


def _form_action(r):
    csp = r.headers["Content-Security-Policy"]
    return csp.split("form-action", 1)[1].split(";", 1)[0].split()


def test_csp_form_action_allows_portal(papp, portal_browser, app):
    """瀏覽器對表單送出後的轉址也檢查 form-action：登出（POST → 303 入口 /login?m=bye）與過期後送出的表單（閘門 303 到入口）
    要能轉到入口，否則 Chromium 擋下、畫面停在原頁。只多允許入口的網址；本機登入的專案不變。"""
    b = portal_browser()
    b.enter(role="second_line")
    r = b.c.get("/reports", environ_base=ENV)
    assert r.status_code == 200 and _form_action(r) == ["'self'", PORTAL_TEST_URL]
    b.get("/")
    r = b.post("/logout")
    assert r.status_code == 303 and r.headers["Location"].startswith(PORTAL_TEST_URL + "/")
    r = app.test_client().get("/login", environ_base=ENV)   # AUTH_MODE=ldap
    assert r.status_code == 200 and _form_action(r) == ["'self'"]


@pytest.mark.parametrize("cookie,status,logged", [
    ("anon", 200, False), ("mark", 200, False), ("mark_unknown", 303, True), (None, 303, True),
    ("garbage", 303, True)])
def test_static_rules(papp, cookie, status, logged):
    c = papp.test_client()
    if cookie == "anon":
        c.set_cookie(COOKIE, _session_cookie(papp, {"csrf_token": "x"}))
    elif cookie == "mark":
        c.set_cookie(MARK, _mark_value())
        _note_entry(papp, IP)
    elif cookie == "mark_unknown":
        c.set_cookie(MARK, _mark_value())
    elif cookie == "garbage":
        c.set_cookie(COOKIE, "garbage")
    r = c.get("/static/style.css", environ_base=ENV)
    assert r.status_code == status
    assert bool(_gate_rows(papp)) is logged


def test_doctor_probe_not_logged(papp):
    c = papp.test_client()
    r = c.get("/", headers={"X-Rallydrs-Doctor": "1"})  # 測試用戶端的來源是 127.0.0.1
    assert r.status_code == 303 and _gate_rows(papp) == []
    r = c.get("/", headers={"X-Rallydrs-Doctor": "1"}, environ_base={"REMOTE_ADDR": "::ffff:127.0.0.1"})
    assert r.status_code == 303 and _gate_rows(papp) == []
    r = c.get("/", headers={"X-Rallydrs-Doctor": "1"}, environ_base=ENV)
    assert r.status_code == 303 and [t for t, _ in _gate_rows(papp)] == [IP]


def test_healthz(papp):
    r = papp.test_client().get("/healthz")
    assert r.status_code == 200 and r.is_json
    r = papp.test_client().get("/healthz", environ_base={"REMOTE_ADDR": "::1"})
    assert r.status_code == 200
    r = papp.test_client().get("/healthz", environ_base=ENV)
    assert r.status_code == 303 and [t for t, _ in _audits(papp, "suspicious_access")] == [IP]


def test_healthz_not_portal_mode(app):
    assert app.test_client().get("/healthz").status_code == 200
    assert app.test_client().get("/healthz", environ_base=ENV).status_code == 404


def test_security_is_loopback():
    from app.security import is_loopback

    for ip in ("127.0.0.1", "127.8.9.10", "::1", "::ffff:127.0.0.1"):
        assert is_loopback(ip), ip
    for ip in ("10.0.0.5", "::ffff:10.0.0.5", "", None, "garbage", "128.0.0.1"):
        assert not is_loopback(ip), ip


# ---------------------------------------------------------------- 紀錄內容


def test_log_hygiene(papp):
    c = papp.test_client()
    ua = "Mozilla/5.0 " + "x" * 300
    c.set_cookie(COOKIE, "garbage-cookie-value")
    c.get("/reports/a‮b⁦c" + "y" * 300, headers={"User-Agent": ua + "\x07", "Referer": "https://ref.example/p?q=1"},
          environ_base=ENV)
    [(_, d)] = _audits(papp, "suspicious_access")
    assert "‮" not in d and "⁦" not in d and "\x07" not in d
    path = d.split("；")[1].split(" ", 1)[1]
    assert path.startswith("/reports/abc") and len(path) <= 160
    ua_part = d.split("；瀏覽器 ")[1].split("；")[0]
    assert len(ua_part) <= 120
    assert "來自 ref.example" in d and "q=1" not in d
    assert "garbage-cookie-value" not in d and len(d) <= 500
    # 救援連結的 token 與進入通行證（查詢字串）不出現在紀錄中
    c2 = papp.test_client()
    c2.get("/portal/rescue/secret-token-123", environ_base={"REMOTE_ADDR": "10.0.0.8"})
    c3 = papp.test_client()
    c3.get("/portal/enter?g=RDT1.pass-secret", environ_base={"REMOTE_ADDR": "10.0.0.9"})
    details = " ".join(d for _, d in _audits(papp))
    assert "secret-token-123" not in details and "/portal/rescue/…" in details
    assert "pass-secret" not in details


# ---------------------------------------------------------------- 登入標記


def _mark_header(r):
    return [h for h in _set_cookie_headers(r) if h.startswith(MARK + "=")]


def test_mark_cookie(papp, portal_browser):
    from app.models import AuditLog  # noqa: F401

    b = portal_browser()
    r = b.enter(role="second_line")
    [h] = _mark_header(r)
    assert "HttpOnly" in h and "SameSite=Lax" in h and "Max-Age=31536000" in h and "Path=/" in h
    # 升級前就登入的工作階段：補上
    b.c.delete_cookie(MARK)
    r = b.c.get("/")
    assert r.status_code == 200 and len(_mark_header(r)) == 1
    r = b.c.get("/")
    assert _mark_header(r) == []  # 已經有了就不再設定
    # 登出：不刪除標記；回入口並帶 m=bye
    b.get("/")
    r = b.post("/logout")
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=bye"
    assert _mark_header(r) == [] and b.c.get_cookie(MARK) is not None
    # 之後再開舊連結：工作階段過期（不是疑似異常）；登入時的來源（測試用戶端 127.0.0.1）
    r = b.c.get("/reports/1", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 303
    [(t, d)] = [(t, d) for t, d in _audits(papp, "session_expired") if t == "127.0.0.1"]
    assert "GET /reports/1" in d
    # 同一個登入標記從沒有登入過的來源送來：疑似異常（標記可以被複製）
    assert b.c.get("/reports/1", environ_base=ENV).status_code == 303
    assert [t for t, _ in _audits(papp, "suspicious_access") if t == IP] == [IP]
    # 後台登出 → 入口 /admin?m=bye
    a = portal_browser()
    a.enter(role="second_line", sa=True, bo=True, sub=2, usr="li.dahua", psid="psid-2")
    a.get("/admin/settings/")
    r = a.post("/logout")
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/admin?m=bye"


def test_mark_set_by_rescue(papp, portal_browser):
    from app.portal_entry import create_rescue_link

    with papp.test_request_context():
        url, _, _ = create_rescue_link(minutes=10, issued_by="tester")
    token = url.rsplit("/", 1)[1]
    b = portal_browser()
    html = b.get(f"/portal/rescue/{token}")
    assert "主機救援登入" in html
    assert b.c.get("/static/style.css", environ_base=ENV).status_code == 200  # 說明頁的樣式
    r = b.post(f"/portal/rescue/{token}")
    assert r.status_code == 303 and len(_mark_header(r)) == 1
    assert _audits(papp, "suspicious_access") == [] and len(_audits(papp, "rescue_login")) == 1


def test_rescue_gate(papp):
    from app import db
    from app.models import RescueToken
    from app.portal_entry import create_rescue_link

    with papp.test_request_context():
        url, _, _ = create_rescue_link(minutes=10, issued_by="tester")
    token = url.rsplit("/", 1)[1]
    c = papp.test_client()
    assert c.get(f"/portal/rescue/{token}", environ_base=ENV).status_code == 200
    assert _gate_rows(papp) == []
    with _ctx(papp):
        for t in RescueToken.query.all():
            t.expires_at = datetime.now() - timedelta(seconds=1)
        db.session.commit()
    r = papp.test_client().get(f"/portal/rescue/{token}", environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    [(t, d)] = _audits(papp, "suspicious_access")
    assert t == IP and "/portal/rescue/…" in d and token not in d


# ---------------------------------------------------------------- /portal/enter 失敗


def test_enter_failures(papp, portal_browser, mint_ticket):
    b = portal_browser()
    state, _ = b.start()
    token = mint_ticket("t1", state=state)
    i = len(token) - 10
    bad = token[:i] + ("A" if token[i] != "A" else "B") + token[i + 1:]
    r = b.c.post("/portal/enter", data={"t": bad}, headers={"Origin": PORTAL_TEST_URL},
                 environ_base={"REMOTE_ADDR": "10.0.0.7"})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=fail"
    assert any(t.startswith("sig ") for t, _ in _audits(papp, "portal_reject"))
    rows = [(t, d) for t, d in _audits(papp, "suspicious_access") if t == "10.0.0.7"]
    assert len(rows) == 1 and "入口登入票無效（sig）" in rows[0][1]
    # nonce 不符（另一個瀏覽器的票）：只記 portal_reject
    b2 = portal_browser()
    b2.start()
    r = b2.c.post("/portal/enter", data={"t": mint_ticket("t1", state="other")}, headers={"Origin": PORTAL_TEST_URL},
                  environ_base={"REMOTE_ADDR": "10.0.0.8"})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=fail"
    assert any(t.startswith("nonce ") for t, _ in _audits(papp, "portal_reject"))
    assert [t for t, _ in _audits(papp, "suspicious_access") if t == "10.0.0.8"] == []
    # Origin 不對：閘門處理（轉到入口並記錄），不驗票
    b3 = portal_browser()
    s3, _ = b3.start()
    r = b3.c.post("/portal/enter", data={"t": mint_ticket("t1", state=s3)}, headers={"Origin": "https://evil.example"},
                  environ_base={"REMOTE_ADDR": "10.0.0.9"})
    # 跨來源的 POST（其他網站觸發）：不寫 session，直接到入口乾淨的登入頁
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login"
    assert [t for t, _ in _audits(papp, "suspicious_access") if t == "10.0.0.9"] == ["10.0.0.9"]


# ---------------------------------------------------------------- 進入通行證（GET /portal/enter?g=）


def _pass(portal_keys, aud="t1", bo=False, nxt="", now=None, key_project=None, **over):
    from app.portal import tickets

    claims = tickets.start_claims(PORTAL_TEST_URL, aud, PORTAL_TEST_IID, bo, nxt, now=now)
    claims.update(over)
    k = portal_keys[key_project or aud]
    return tickets.sign(k.private, k.kid, claims)


def test_start_pass(papp, portal_browser, portal_keys, mint_ticket):
    from app.portal import tickets

    c = papp.test_client()
    g = _pass(portal_keys, nxt="/reports/5")
    r = c.get("/portal/enter", query_string={"g": g}, environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    st = _state(c)
    assert st["next"] == "/reports/5" and st["bo"] is False
    assert _q(r.headers["Location"])["n"] == tickets.nonce_for(st["s"])
    assert _gate_rows(papp) == []  # 通行證有效：不記錄
    # 再用一次：replay
    r = c.get("/portal/enter", query_string={"g": g}, environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login?m=fail"
    assert any(t.startswith("pass-replay ") for t, _ in _audits(papp, "portal_reject"))
    assert _audits(papp, "suspicious_access") == []
    # 有效期超過 120 秒；過期
    now = int(time.time())
    for over, code in ((dict(exp=now + 121), "pass-exp"), (dict(iat=now - 200, exp=now - 100), "pass-exp")):
        r = papp.test_client().get("/portal/enter", query_string={"g": _pass(portal_keys, now=now, **over)},
                                   environ_base={"REMOTE_ADDR": "10.0.0.11"})
        assert r.status_code == 303 and r.headers["Location"].endswith("/login?m=fail")
        assert any(t.startswith(code + " ") for t, _ in _audits(papp, "portal_reject"))
    assert _audits(papp, "suspicious_access") == []
    # 別的專案的通行證（aud）：偽造 → 疑似異常
    r = papp.test_client().get("/portal/enter", query_string={"g": _pass(portal_keys, aud="t2", key_project="t1")},
                               environ_base={"REMOTE_ADDR": "10.0.0.12"})
    assert r.status_code == 303 and r.headers["Location"].endswith("/login?m=fail")
    assert [t for t, _ in _audits(papp, "suspicious_access")] == ["10.0.0.12"]
    assert "入口登入票無效（pass-aud）" in _audits(papp, "suspicious_access")[0][1]
    # 進入票當通行證用（typ 不符）
    r = papp.test_client().get("/portal/enter", query_string={"g": mint_ticket("t1")},
                               environ_base={"REMOTE_ADDR": "10.0.0.13"})
    assert r.status_code == 303 and r.headers["Location"].endswith("/login?m=fail")
    assert any(t.startswith("pass-typ ") for t, _ in _audits(papp, "portal_reject"))
    # 後台通行證失敗 → 入口 /admin?m=fail（依這個瀏覽器的 state）
    ca = papp.test_client()
    ca.get("/admin/settings/", environ_base={"REMOTE_ADDR": "10.0.0.14"})
    r = ca.get("/portal/enter", query_string={"g": g}, environ_base={"REMOTE_ADDR": "10.0.0.14"})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/admin?m=fail"
    # 已經以同一種身分登入：直接到指定頁面
    b = portal_browser()
    b.enter(role="second_line")
    r = b.c.get("/portal/enter", query_string={"g": _pass(portal_keys, nxt="/archive")})
    assert r.status_code == 303 and r.headers["Location"] == "/archive"
    r = b.c.get("/portal/enter", query_string={"g": _pass(portal_keys, bo=True, nxt="/admin/settings/")})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    assert _state(b.c)["bo"] is True and _state(b.c)["next"] == "/admin/settings/"
    # next 不是站內路徑：丟掉
    r = papp.test_client().get("/portal/enter", query_string={"g": _pass(portal_keys, nxt="//evil.example")})
    assert r.status_code == 303 and r.headers["Location"].endswith("/login?m=fail")


def test_backoffice_entry_over_front_session_uses_real_role(papp, portal_browser, portal_keys):
    """前台工作階段中的管理員（請求內降成一線使用者）再從卡片「後台」進入：落點是系統設定，不記假的「入口變更權限」。"""
    b = portal_browser()
    assert b.enter(role="admin", amr="local").status_code == 303
    n = len(_audits(papp, "portal_privilege"))
    r = b.c.get("/portal/enter", query_string={"g": _pass(portal_keys, bo=True, nxt="")})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    r = b.enter(role="admin", amr="local", bo=True, state=_state(b.c)["s"])
    assert r.status_code == 303 and r.headers["Location"] == "/admin/settings/"
    assert len(_audits(papp, "portal_privilege")) == n
    assert not [d for _, d in _audits(papp, "portal_sync") if "一線使用者 →" in d]
    # 之後仍是後台工作階段的管理員
    assert b.c.get("/admin/settings/").status_code == 200


def test_start_pass_without_g_is_gated(papp):
    r = papp.test_client().get("/portal/enter", environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    assert len(_audits(papp, "suspicious_access")) == 1


# ---------------------------------------------------------------- AUTH_MODE 不是 portal


def test_ldap_mode_untouched(app):
    from app import access_gate

    c = app.test_client()
    r = c.get("/reports", environ_base=ENV)
    assert r.status_code == 302 and r.headers["Location"].startswith("/login?next=")
    assert c.get("/login", environ_base=ENV).status_code == 200
    assert c.get("/portal/enter", environ_base=ENV).status_code == 404
    assert _gate_rows(app) == []
    assert app.before_request_funcs[None][0] is access_gate.gate  # 已安裝，但不是 portal 模式時立即返回
    r = c.get("/login", environ_base=ENV)
    assert not [h for h in _set_cookie_headers(r) if h.startswith("rallydrs_") and "_seen=" in h]


# ---------------------------------------------------------------- 稽核紀錄頁與健康檢查


def test_labels_and_filter(papp, portal_browser):
    from app.admin_views import AUDIT_LABELS

    assert AUDIT_LABELS["suspicious_access"] == "疑似異常連線"
    assert AUDIT_LABELS["session_expired"] == "工作階段過期"
    papp.test_client().get("/x", environ_base=ENV)
    b = portal_browser()
    b.enter(role="second_line", sa=True, bo=True)
    html = b.get("/admin/audit")
    assert ">疑似異常連線</option>" in html and "工作階段過期" in html
    assert "來源 IP 為 nginx 看到的連線位址" not in html
    html = b.get("/admin/audit?action=suspicious_access")
    assert "來源 IP 為 nginx 看到的連線位址；經過 NAT/負載平衡時是該設備的位址。" in html and IP in html


def test_doctor_item_suspicious(papp):
    from app import doctor

    with _ctx(papp):
        items = {i["name"]: i for i in doctor.run()}
    it = items["疑似異常連線"]
    assert it["status"] == "ok" and it["detail"] == "過去 24 小時沒有"
    for ip, n in (("10.0.0.5", 3), ("10.0.0.6", 1), ("10.0.0.7", 2), ("10.0.0.8", 1)):
        for _ in range(n):
            papp.test_client().get("/x", environ_base={"REMOTE_ADDR": ip})
    with _ctx(papp):
        items = {i["name"]: i for i in doctor.run()}
    it = items["疑似異常連線"]
    assert it["status"] == "warn"
    assert it["detail"].startswith("過去 24 小時 7 次；來源：10.0.0.5（3 次）、10.0.0.7、")
    assert "稽核紀錄" in it["fix"] and "封鎖該 IP" in it["fix"]


def test_doctor_item_absent_outside_portal_mode(app):
    from app import doctor

    with app.app_context():
        assert "疑似異常連線" not in {i["name"] for i in doctor.run()}


# ---------------------------------------------------------------- Teams 通知中的日報連結


def test_teams_report_link(papp, app):
    from types import SimpleNamespace

    from app.teams import report_link

    with papp.test_request_context():
        assert report_link(SimpleNamespace(id=5)) == f"{PORTAL_TEST_URL}/go/t1?bo=0&to=/reports/5"
        assert report_link(None) is None
    app.config["PUBLIC_URL"] = "https://cfxd.example.com"
    with app.test_request_context():
        assert report_link(SimpleNamespace(id=5)) == "https://cfxd.example.com/reports/5"


# ---------------------------------------------------------------- 審查發現的回歸測試


def _note_entry(app, ip):
    from app import access_gate

    with app.test_request_context():
        access_gate.note_entry(ip)


def test_bad_referer_still_redirected_and_logged(papp):
    """格式錯誤的 Referer（不成對的 [）不能讓閘門出錯（500 且沒有紀錄）。"""
    c = papp.test_client()
    r = c.get("/reports/1", headers={"Referer": "http://[oops/"}, environ_base=ENV)
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    [(t, d)] = _audits(papp, "suspicious_access")
    assert t == IP and d.endswith("來自 —")


def test_unicode_separators_and_invisible_stripped(papp):
    c = papp.test_client()
    c.get("/a b​c؜d﻿e f", headers={"User-Agent": "Mozilla FAKE LINE ​"},
          environ_base=ENV)
    [(_, d)] = _audits(papp, "suspicious_access")
    for ch in "  ​؜﻿":
        assert ch not in d
    assert "GET /abcdef；" in d and "瀏覽器 MozillaFAKE LINE；" in d


def test_throttle_concurrent_no_duplicates_no_lost_counts(papp):
    """多個網頁服務程序同時記錄同一個來源：只有一筆稽核、次數不漏算。"""
    import threading

    from app import access_gate, db
    from app.models import GateHit

    n_threads, per = 8, 10
    barrier = threading.Barrier(n_threads)
    errors = []

    def worker():
        try:
            with papp.test_request_context():
                barrier.wait()
                for _ in range(per):
                    access_gate.record("suspicious_access", "10.9.9.9", "d")
                db.session.remove()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors
    assert len(_audits(papp, "suspicious_access")) == 1
    with _ctx(papp):
        [row] = GateHit.query.filter_by(ip="10.9.9.9").all()
        assert row.suppressed == n_threads * per - 1
        total, _ = access_gate.suspicious_summary()
        assert total == n_threads * per


def test_cap_is_per_action(papp):
    """大量的「工作階段過期」不會占掉「疑似異常連線」的每分鐘上限（否則真正可疑的來源 IP 不會出現）。"""
    from app import access_gate

    with papp.test_request_context():
        for i in range(31):
            access_gate.record("session_expired", f"10.50.0.{i + 1}", "d")
        assert access_gate.record("suspicious_access", "198.51.100.66", "d") is True
        total, per_ip = access_gate.suspicious_summary()
    assert per_ip == [("198.51.100.66", 1)]


def test_ipv6_throttled_per_64(papp):
    """IPv6：同一個 /64 輪換位址只算一個來源，不能用 30 個位址占滿上限、藏住其他來源。"""
    from app import access_gate
    from app.models import GateHit

    for i in range(1, 31):
        papp.test_client().get("/", environ_base={"REMOTE_ADDR": f"2001:db8::{i:x}"})
    r = papp.test_client().get("/admin/settings/backup", environ_base={"REMOTE_ADDR": "203.0.113.66"})
    assert r.status_code == 303
    rows = _audits(papp, "suspicious_access")
    assert [t for t, _ in rows] == ["2001:db8::1", "203.0.113.66"]
    with _ctx(papp):
        row = GateHit.query.filter_by(ip="2001:db8::/64").one()
        assert row.suppressed == 29
        access_gate.flush(datetime.now() + timedelta(minutes=11))
    t, d = _audits(papp, "suspicious_access")[-1]
    assert t == "2001:db8::/64" and "另有 29 次" in d and "2001:db8::2 GET /" in d


def test_summary_lists_paths_and_star_sources(papp):
    """合併記錄列出合併期間不同的路徑；超過每分鐘上限的總計列出部分來源與路徑。"""
    from app import access_gate, db
    from app.models import GateHit

    c = papp.test_client()
    for path in ("/", "/admin/settings/backup", "/admin/audit.csv", "/reports/1/final.pdf"):
        assert c.get(path, environ_base={"REMOTE_ADDR": "203.0.113.7"}).status_code == 303
    with _ctx(papp):
        access_gate.flush(datetime.now() + timedelta(minutes=11))
    t, d = _audits(papp, "suspicious_access")[-1]
    assert t == "203.0.113.7" and "另有 3 次" in d
    assert "GET /admin/settings/backup" in d and "GET /admin/audit.csv" in d and "GET /reports/1/final.pdf" in d
    with _ctx(papp):
        GateHit.query.delete()
        db.session.commit()
    for i in range(30):
        papp.test_client().get("/", environ_base={"REMOTE_ADDR": f"10.1.0.{i + 1}"})
    papp.test_client().get("/admin/x", environ_base={"REMOTE_ADDR": "198.51.100.66"})
    with _ctx(papp):
        access_gate.flush(datetime.now() + timedelta(minutes=11))
    t, d = _audits(papp, "suspicious_access")[-1]
    assert t == "*" and "198.51.100.66 GET /admin/x" in d


def test_mark_replay_from_unknown_source_is_suspicious(papp):
    """登入標記是共用的簽章值：從 30 天內沒有正常進入過的來源重送時記「疑似異常連線」，靜態檔也不放行。"""
    from app import doctor

    mark = _mark_value()
    c = papp.test_client()
    c.set_cookie(MARK, mark)
    s = papp.test_client()  # 只有登入標記（閘門轉走時發的 session cookie 見 test_static_rules 的 anon）
    s.set_cookie(MARK, mark)
    assert s.get("/static/app.js", environ_base={"REMOTE_ADDR": "198.51.100.9"}).status_code == 303
    assert c.get("/admin/settings/backup", environ_base={"REMOTE_ADDR": "198.51.100.9"}).status_code == 303
    [(t, d)] = _audits(papp, "suspicious_access")
    assert t == "198.51.100.9" and "有登入標記，但這個來源 30 天內沒有登入過" in d
    assert _audits(papp, "session_expired") == []
    with _ctx(papp):
        items = {i["name"]: i for i in doctor.run()}
    assert items["疑似異常連線"]["status"] == "warn"
    # 曾經正常進入的來源：工作階段過期；靜態檔放行
    _note_entry(papp, "10.0.0.20")
    c2 = papp.test_client()
    c2.set_cookie(MARK, mark)
    assert c2.get("/static/app.js", environ_base={"REMOTE_ADDR": "10.0.0.20"}).status_code == 200
    assert c2.get("/reports/1", environ_base={"REMOTE_ADDR": "10.0.0.20"}).status_code == 303
    [(t, d)] = _audits(papp, "session_expired")
    assert t == "10.0.0.20" and "已登出或瀏覽器已關閉" in d


def test_entry_records_known_source(papp, portal_browser):
    """從入口進入、已登入的請求記下來源；沒有 cookie 的紀錄註明「這個來源 30 天內曾正常登入」（判讀用，仍是疑似異常）。"""
    from app import access_gate

    b = portal_browser()
    assert b.enter(role="second_line").status_code == 303
    with papp.test_request_context():
        assert access_gate.known_source("127.0.0.1")
        assert not access_gate.known_source(IP)
    assert b.c.get("/", environ_base=ENV).status_code == 200  # 同一個工作階段換了來源 IP
    with papp.test_request_context():
        assert access_gate.known_source(IP)
    papp.test_client().get("/reports/2", environ_base=ENV)
    [(t, d)] = [(t, d) for t, d in _audits(papp, "suspicious_access") if t == IP]
    assert t == IP and "沒有 cookie（這個來源 30 天內曾正常登入）" in d


def test_cross_site_requests_do_not_touch_session(papp, portal_browser):
    """其他網站觸發的請求（跨站表單 POST、圖片）：不寫 session（不會蓋掉使用者的登入 cookie），轉到乾淨的登入頁並註明跨站。"""
    c = papp.test_client()
    r = c.post("/reports/new", data={"x": "1"}, environ_base=ENV,
               headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                        "Sec-Fetch-Dest": "document", "Referer": "https://evil.example/page"})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/login"
    assert _set_cookie_headers(r) == []
    [(t, d)] = _audits(papp, "suspicious_access")
    assert t == IP and "跨站請求" in d and "來自 evil.example" in d
    r = papp.test_client().get("/admin/x.png", environ_base={"REMOTE_ADDR": "10.0.0.6"},
                               headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors",
                                        "Sec-Fetch-Dest": "image"})
    assert r.status_code == 303 and r.headers["Location"] == f"{PORTAL_TEST_URL}/admin"
    assert _set_cookie_headers(r) == []
    # 舊瀏覽器（沒有 Sec-Fetch-*）：跨來源的 POST 以 Origin 判斷
    r = papp.test_client().post("/reports/new", headers={"Origin": "https://evil.example"},
                                environ_base={"REMOTE_ADDR": "10.0.0.7"})
    assert r.status_code == 303 and _set_cookie_headers(r) == []
    # 從其他網站（郵件、Teams 網頁版）點連結開啟：照常記住頁面，登入後回來
    c2 = papp.test_client()
    r = c2.get("/reports/9", environ_base={"REMOTE_ADDR": "10.0.0.8"},
               headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    assert _state(c2)["next"] == "/reports/9"
    # 已登入的人：跨站 POST 沒有帶 cookie 時，原本的登入 cookie 不會被蓋掉
    b = portal_browser()
    b.enter(role="second_line")
    before = b.c.get_cookie(COOKIE).value
    with papp.test_client() as other:  # 模擬瀏覽器沒有送出 SameSite=Lax 的 cookie
        r = other.post("/reports/new", headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert _set_cookie_headers(r) == []
    assert b.c.get_cookie(COOKIE).value == before and b.c.get("/").status_code == 200


def test_backoffice_revoked_on_front_path_reenters_backoffice(papp, portal_browser, fake):
    """後台工作階段在一般頁面（不是 /admin）被入口撤銷或逾時：仍以後台身分重新進入。"""
    b = portal_browser()
    assert b.enter(role="second_line", sa=True, bo=True).status_code == 303
    assert b.c.get("/reports").status_code == 200
    _make_check_invalid(papp, fake)
    r = b.c.get("/reports")
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "1"
    assert _state(b.c)["bo"] is True and _state(b.c)["next"] == "/reports"
    # 閒置逾時（入口沒有說撤銷）：依 session 中的身分
    a = portal_browser()
    assert a.enter(role="second_line", sa=True, bo=True, sub=2, usr="li.dahua", psid="psid-2").status_code == 303
    fake.set("check", {"valid": True, "gver": 2, "rev": 1})
    with papp.test_request_context():
        from app.portal import client

        client.clear_cache()
    assert a.c.get("/archive").status_code == 200
    _expire_idle(papp)
    r = a.c.get("/archive")
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "1"
    # 一般身分的工作階段：一般
    f = portal_browser()
    assert f.enter(role="first_line", sub=3, usr="wang.xm", psid="psid-3").status_code == 303
    _expire_idle(papp)
    r = f.c.get("/archive")
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "0"


def test_portal_logout_get_does_not_flash_changed(papp, portal_browser, fake):
    """入口登出或逾時後，在專案開一般頁面（GET）：重新進入後不顯示「權限已變更」；POST 才顯示。"""
    b = portal_browser()
    b.enter(role="second_line")
    assert b.c.get("/reports").status_code == 200
    _make_check_invalid(papp, fake)
    assert b.c.get("/archive").status_code == 303
    st = _state(b.c)
    assert st["why"] == "" and st["next"] == "/archive"
    b2 = portal_browser()
    b2.enter(role="second_line", sub=2, usr="li.dahua", psid="psid-2")
    fake.set("check", {"valid": True, "gver": 2, "rev": 1})
    with papp.test_request_context():
        from app.portal import client

        client.clear_cache()
    b2.get("/reports")
    _make_check_invalid(papp, fake)
    r = b2.post("/reports/new", data={"report_date": "2026-12-01"})
    assert r.status_code == 303 and _state(b2.c)["why"] == "changed"


def test_old_login_next_bookmark_lands_on_target(papp, portal_browser):
    """舊的 /login?next=<頁面> 書籤（ldap 模式時產生的）：進入後到那一頁，不是戰情室。"""
    b = portal_browser()
    r = b.c.get("/login?next=/archive")
    assert r.status_code == 303 and _state(b.c)["next"] == "/archive"
    st = _state(b.c)
    r = b.enter(role="second_line", state=st["s"])
    assert r.status_code == 303 and r.headers["Location"].endswith("/archive")
    r = b.c.get("/login?next=/archive")  # 已登入時
    assert r.status_code == 303 and r.headers["Location"].endswith("/archive")


def test_old_portal_start_link_single_hop(papp, portal_browser):
    """v5.2 入口的卡片連結 /portal/start?bo=1&next=：依參數直接轉到 /go（後台身分、目標頁面），不多繞一次。"""
    c = papp.test_client()
    r = c.get("/portal/start?bo=1&next=/admin/settings/", environ_base=ENV)
    assert r.status_code == 303 and _q(r.headers["Location"])["bo"] == "1"
    st = _state(c)
    assert st["bo"] is True and st["next"] == "/admin/settings/"


def test_static_vendor_cache_and_cheap_favicon(papp, portal_browser):
    """PDF 檢視器的套件（沒有版本參數）快取 7 天；/favicon.ico 不讀資料庫。"""
    from sqlalchemy import event

    from app import db

    b = portal_browser()
    b.enter(role="viewer")
    r = b.c.get("/static/vendor/pdfjs/pdf.worker.min.js")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "public, max-age=604800"
    stmts = []
    with papp.app_context():
        engine = db.engine
    listener = lambda *a, **k: stmts.append(a[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        r = b.c.get("/favicon.ico")
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert r.status_code == 200 and stmts == []


def test_self_source_is_marked(papp):
    """來源是本主機（IP 備援網址的 IP 或本機迴路）時，紀錄加註「（本主機）」；合併記錄寫明「來源」。"""
    from app import access_gate

    papp.config["DR_IP_URL"] = "https://192.0.2.10:11443"
    papp.test_client().get("/reports", environ_base={"REMOTE_ADDR": "192.0.2.10"})
    papp.test_client().get("/reports", environ_base={"REMOTE_ADDR": "198.51.100.20"})
    rows = dict(_audits(papp, "suspicious_access"))
    assert "來源 192.0.2.10（本主機）" in rows["192.0.2.10"]
    assert "來源 198.51.100.20；" in rows["198.51.100.20"] and "本主機" not in rows["198.51.100.20"]
    for _ in range(3):
        papp.test_client().get("/reports", environ_base={"REMOTE_ADDR": "192.0.2.10"})
    with _ctx(papp):
        assert access_gate.flush(datetime.now() + timedelta(minutes=11)) == 1
    t, d = _audits(papp, "suspicious_access")[-1]
    assert t == "192.0.2.10" and d.startswith("疑似異常連線（合併記錄）：來源 192.0.2.10（本主機） 在 ")
    assert "另有 3 次" in d
