"""登入頁與工作階段的安全測試（OWASP Top 10：A01、A05、A07）。"""

import glob
import os
import re
from datetime import datetime, timedelta

import pytest

from test_flow import Browser, app  # noqa: F401  （共用 fixture）

PW = "a-very-long-pass"


def _admin(app):  # noqa: F811
    res = app.test_cli_runner().invoke(args=["create-admin", "--username", "sysadmin", "--password", PW])
    assert res.exit_code == 0, res.output


def _local(b, password, username="sysadmin"):
    return b.c.post("/admin", data={"csrf_token": b.tok, "method": "local", "username": username,
                                    "password": password})


def test_account_lockout(app):  # noqa: F811
    """同一帳號連續失敗 5 次 → 暫時鎖定：密碼正確也不能登入（不再送去驗證），鎖定只寫一筆稽核。"""
    from app import db
    from app.models import AuditLog, LoginFailure

    _admin(app)
    b = Browser(app)
    b.get("/admin")
    for _ in range(5):
        assert _local(b, "wrong").status_code == 200
    r = _local(b, PW)
    assert r.status_code == 429 and "暫時鎖定" in r.get_data(as_text=True)
    assert _local(b, "wrong").status_code == 429
    with app.app_context():
        assert AuditLog.query.filter_by(action="login_locked").count() == 1
        # 鎖定時間過了就能登入，成功後清除失敗紀錄
        for f in LoginFailure.query.all():
            f.at = datetime.now() - timedelta(minutes=16)
        db.session.commit()
    assert _local(b, PW).status_code == 302
    with app.app_context():
        assert LoginFailure.query.filter_by(username="sysadmin").count() == 0


def test_ip_lockout(app):  # noqa: F811
    """同一來源換不同帳號猜（password spraying）：20 次後整個來源暫停。"""
    _admin(app)
    b = Browser(app)
    b.get("/admin")
    for i in range(20):
        _local(b, "wrong", username=f"user{i}")
    r = _local(b, PW)
    assert r.status_code == 429 and "這個來源" in r.get_data(as_text=True)


def test_reauth_shares_lockout(app):  # noqa: F811
    """高風險操作的身分確認也計入鎖定，不能拿來無限次猜密碼。"""
    from app import db, security
    from app.models import LoginFailure

    _admin(app)
    b = Browser(app)
    b.get("/admin")
    assert _local(b, PW).status_code == 302
    with app.app_context():
        for _ in range(5):
            db.session.add(LoginFailure(ip="1.2.3.4", username="sysadmin"))
        db.session.commit()
        with app.test_request_context():
            assert security.blocked("sysadmin")


@pytest.mark.parametrize("nxt", ["//evil.com", "/\\evil.com", "/\t/evil.com", "/%09/evil.com".replace("%09", "\n"),
                                 "https://evil.com", "javascript:alert(1)", "/ /evil.com", "\\\\evil.com"])
def test_open_redirect(app, nxt):  # noqa: F811
    b = Browser(app)
    b.get("/login")
    r = b.c.post("/login", query_string={"next": nxt}, data={"csrf_token": b.tok, "username": "alice", "password": "x"})
    assert r.status_code == 302
    loc = r.headers["Location"]
    assert loc.startswith("/") and not loc.startswith("//") and "evil" not in loc, loc


def test_safe_next_allows_local(app):  # noqa: F811
    from app.security import safe_next

    assert safe_next("/reports/3?tab=a") == "/reports/3?tab=a"
    assert safe_next("/admin/users") == "/admin/users"
    for bad in ("", "x", "//a", "/\\a", "/a\x00", "/a b", "http://a", "/" + "a" * 3000):
        assert safe_next(bad) is None, bad


def test_logout_revokes_session(app):  # noqa: F811
    """登出只接受 POST；登出後把舊 cookie 拿回來用也無效（伺服器端工作階段已刪除）。"""
    b = Browser(app)
    b.login("alice")
    assert b.c.get("/").status_code == 200
    stolen = b.c.get_cookie("session").value
    assert b.c.get("/logout").status_code == 405
    assert b.logout().status_code == 302
    c = app.test_client()
    c.set_cookie("session", stolen)
    r = c.get("/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_session_idle_and_absolute_timeout(app):  # noqa: F811
    from app import db
    from app.models import UserSession

    b = Browser(app)
    b.login("alice")
    assert b.c.get("/").status_code == 200
    with app.app_context():
        s = UserSession.query.one()
        s.last_seen = datetime.now() - timedelta(minutes=121)
        db.session.commit()
    assert b.c.get("/").status_code == 302
    b.login("alice")
    with app.app_context():
        s = UserSession.query.one()
        s.created_at = datetime.now() - timedelta(hours=13)
        db.session.commit()
    assert b.c.get("/").status_code == 302


def test_login_rotates_session(app):  # noqa: F811
    """登入前 session 裡的內容（session fixation）不會帶進登入後。"""
    b = Browser(app)
    b.get("/login")
    with b.c.session_transaction() as sess:
        sess["planted"] = "x"
    b.post("/login", {"username": "alice", "password": "x"})
    with b.c.session_transaction() as sess:
        assert "planted" not in sess and sess.get("sid")


def test_role_change_revokes_other_sessions(app):  # noqa: F811
    from app import db
    from app.models import User

    b = Browser(app)
    b.login("erin")
    assert b.c.get("/").status_code == 200
    with app.app_context():
        u = User.query.filter_by(username="erin").one()
        u.set_role("viewer")
        db.session.commit()
    assert b.c.get("/").status_code == 302


def test_long_input_rejected(app):  # noqa: F811
    b = Browser(app)
    b.get("/login")
    html = b.post("/login", {"username": "a" * 5000, "password": "x"})
    assert "帳號或密碼錯誤" in html
    html = b.post("/login", {"username": "bob", "password": "x" * 5000})
    assert "帳號或密碼錯誤" in html


def test_security_headers_and_csp(app):  # noqa: F811
    b = Browser(app)
    r = b.c.get("/login")
    h = r.headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "SAMEORIGIN"
    assert h["Cache-Control"] == "no-store" and "camera=()" in h["Permissions-Policy"]
    csp = h["Content-Security-Policy"]
    assert "script-src 'self' 'nonce-" in csp and "object-src 'none'" in csp and "frame-ancestors 'self'" in csp
    assert "unsafe-eval" not in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
    # 靜態檔不加 no-store、不加 CSP
    s = b.c.get("/static/app.js")
    assert "Content-Security-Policy" not in s.headers and s.headers.get("Cache-Control") != "no-store"
    # 頁面上的行內 script 都帶本次的 nonce
    b.login("alice")
    r = b.c.get("/admin/settings/")  # 不一定有權限；只檢查有 HTML 的頁面
    nonce = re.search(r"'nonce-([^']+)'", r.headers.get("Content-Security-Policy", "")) if r.mimetype == "text/html" else None
    for m in re.finditer(r"<script(?![^>]*\bsrc=)([^>]*)>", r.get_data(as_text=True)):
        assert nonce and f'nonce="{nonce.group(1)}"' in m.group(1)


def test_templates_have_no_inline_handlers():
    """CSP 不允許行內事件（onclick 等）與沒有 nonce 的行內 script：範本裡不能再出現。"""
    root = os.path.join(os.path.dirname(__file__), "..", "app", "templates")
    for p in glob.glob(os.path.join(root, "*.html")):
        s = open(p, encoding="utf-8").read()
        assert not re.search(r"\son[a-z]+\s*=", s), p
        assert "javascript:" not in s, p
        for m in re.finditer(r"<script(?![^>]*\bsrc=)([^>]*)>", s):
            assert "csp_nonce()" in m.group(1), p


def test_refuses_default_secret_key(tmp_path, monkeypatch):
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    monkeypatch.setenv("AUTH_MODE", "ldap")
    monkeypatch.setenv("SECRET_KEY", "dev-only-change-me")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'x.db'}")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "u"))
    from app import create_app

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app()
