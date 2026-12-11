"""v5 專案隔離（瀏覽器端）：cookie 名稱與屬性、跨站請求、/healthz 專案代號、開放式重新導向、
HTTPS 憑證分頁唯讀、同一個程序裡兩個專案的工作階段互不相通。"""

import re
import socket
import ssl
import threading
import uuid

import pytest

from conftest import create_database, drop_database, dispose_engines, pg_url
from test_flow import Browser, report_id_from

PW = "a-very-long-pass"


def _make_app(monkeypatch, url, project, secret, secure=False, name=None, public_url=None):
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", secret)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DR_PROJECT", project)
    for k, v in (("DR_PROJECT_NAME", name), ("PUBLIC_URL", public_url), ("COOKIE_SECURE", "1" if secure else None)):
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return app


def _admin_login(app, base_url="http://localhost"):
    res = app.test_cli_runner().invoke(args=["create-admin", "--username", "sysadmin", "--password", PW])
    assert res.exit_code == 0, res.output
    c = app.test_client()
    html = c.get("/admin", base_url=base_url).get_data(as_text=True)
    tok = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = c.post("/admin", base_url=base_url, data={"csrf_token": tok, "method": "local", "username": "sysadmin",
                                                  "password": PW})
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    return c


def _set_cookies(resp):
    return [v for k, v in resp.headers.items() if k.lower() == "set-cookie"]


# ---------------------------------------------------------------- cookie


def test_cookie_name_and_attributes_secure(monkeypatch, pg_database):
    """COOKIE_SECURE=1：__Host-rallydrs_<專案>，Secure、HttpOnly、Path=/、SameSite=Lax，絕不帶 Domain。"""
    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40, secure=True)
    assert app.config["SESSION_COOKIE_NAME"] == "__Host-rallydrs_cfxd"
    assert app.config["REMEMBER_COOKIE_NAME"].startswith("__Host-rallydrs_cfxd")
    r = app.test_client().get("/login", base_url="https://cfxd.drs.rallytech.com.tw")
    cookies = _set_cookies(r)
    assert cookies, "登入頁應建立工作階段 cookie（CSRF token）"
    for c in cookies:
        assert c.startswith("__Host-rallydrs_cfxd="), c
        attrs = [a.strip().lower() for a in c.split(";")[1:]]
        assert "secure" in attrs and "httponly" in attrs and "path=/" in attrs and "samesite=lax" in attrs, c
        assert not any(a.startswith("domain") for a in attrs), c


def test_cookie_name_plain_http(monkeypatch, pg_database):
    """沒有 HTTPS（開發、內部測試）時不能用 __Host- 前綴（瀏覽器會拒收），改用 rallydrs_<專案>，一樣不帶 Domain。"""
    app = _make_app(monkeypatch, pg_database, "te", "k" * 40)
    r = app.test_client().get("/login")
    cookies = _set_cookies(r)
    assert cookies and all(c.startswith("rallydrs_te=") for c in cookies), cookies
    assert all("domain" not in c.lower() and "secure" not in c.lower() for c in cookies)


# ---------------------------------------------------------------- 跨站請求


@pytest.mark.parametrize("headers,ok", [
    ({}, True),  # 舊瀏覽器 / 指令工具：沒有 Origin 也沒有 Sec-Fetch-Site → 交給 CSRF token 判斷
    ({"Origin": "http://localhost"}, True),
    ({"Origin": "http://localhost:80"}, True),  # 預設埠視為相同
    ({"Sec-Fetch-Site": "same-origin"}, True),
    ({"Sec-Fetch-Site": "none"}, True),
    ({"Origin": "https://evil.example"}, False),
    ({"Origin": "https://localhost"}, False),  # scheme 不同就不是同一個來源
    ({"Origin": "http://te.localhost"}, False),  # 同一台主機的其他專案（子網域）
    ({"Origin": "null"}, False),
    ({"Sec-Fetch-Site": "cross-site"}, False),
    ({"Sec-Fetch-Site": "same-site"}, False),  # 其他專案的子網域屬於 same-site，也要擋
])
def test_unsafe_methods_require_same_origin(app, headers, ok):
    b = Browser(app)
    b.get("/login")
    r = b.c.post("/login", data={"csrf_token": b.tok, "username": "alice", "password": "x"}, headers=headers)
    if ok:
        assert r.status_code == 302, (headers, r.status_code)
    else:
        assert r.status_code == 403, (headers, r.status_code)
    # GET 不檢查（連結、書籤、其他網站的連結都可以開頁面）
    assert app.test_client().get("/login", headers=headers).status_code == 200


def test_origin_checked_before_csrf_and_behind_proxy(monkeypatch, pg_database):
    """nginx 後方（BEHIND_PROXY=1）以 X-Forwarded-Proto / Host 判斷本站網址；跨站請求在 CSRF 之前就 403。"""
    monkeypatch.setenv("BEHIND_PROXY", "1")
    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40)
    c = app.test_client()
    fwd = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": "cfxd.drs.rallytech.com.tw", "X-Forwarded-For": "10.0.0.5"}
    # 沒有 CSRF token：來源正確 → CSRF 擋（400）；來源是其他專案 → 來源檢查先擋（403）
    assert c.post("/login", headers={**fwd, "Origin": "https://cfxd.drs.rallytech.com.tw"}).status_code == 400
    assert c.post("/login", headers={**fwd, "Origin": "https://te.drs.rallytech.com.tw"}).status_code == 403
    assert c.post("/logout", headers={**fwd, "Origin": "https://evil.example"}).status_code == 403


def test_direct_connections_without_proxy_token_are_refused(monkeypatch, pg_database):
    """gunicorn 聽 127.0.0.1，主機上其他帳號（其他專案的服務帳號）也連得到：沒有 nginx 代理權杖的請求一律 403，
    不能繞過 nginx 的登入限速、/healthz 限制，也不能偽造 X-Forwarded-For / Host。權杖不會傳到應用程式。"""
    monkeypatch.setenv("BEHIND_PROXY", "1")
    monkeypatch.setenv("DR_PROXY_TOKEN", "a1" * 32)
    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40)
    c = app.test_client()
    fwd = {"X-Forwarded-For": "10.9.9.9", "X-Forwarded-Host": "cfxd.drs.rallytech.com.tw", "X-Forwarded-Proto": "https"}
    for headers in ({}, fwd, {**fwd, "X-Rallydrs-Proxy": "b2" * 32}, {**fwd, "X-Rallydrs-Proxy": ""}):
        assert c.get("/healthz", headers=headers).status_code == 403
        assert c.post("/login", headers=headers).status_code == 403
    seen = {}

    @app.get("/_probe")
    def _probe():
        from flask import request

        seen.update(token=request.headers.get("X-Rallydrs-Proxy"), ip=request.remote_addr)
        return "ok"

    # /healthz 只接受本機（nginx 看到的來源）：主機的 doctor 經 nginx 檢查時是 127.0.0.1，其他來源 404
    r = c.get("/healthz", headers={**fwd, "X-Forwarded-For": "127.0.0.1", "X-Rallydrs-Proxy": "a1" * 32})
    assert r.status_code == 200 and r.get_json()["project"] == "cfxd"
    assert c.get("/healthz", headers={**fwd, "X-Rallydrs-Proxy": "a1" * 32}).status_code == 404
    assert c.get("/_probe", headers={**fwd, "X-Rallydrs-Proxy": "a1" * 32}).status_code == 200
    assert seen == {"token": None, "ip": "10.9.9.9"}
    with app.app_context():
        from app.doctor import run

        assert {(i["name"], i["status"]) for i in run() if i["name"] == "代理權杖"} == {("代理權杖", "ok")}


# ---------------------------------------------------------------- 開放式重新導向


@pytest.mark.parametrize("evil", ["//evil.com/x", "/\\evil.com", "https://evil.com", "/\t/evil.com"])
def test_back_parameters_are_local_only(app, evil):
    """正式文件批次刪除（back=）、PDF 檢視器與原始圖檔頁的返回連結（back=）只接受站內相對路徑。"""
    b = Browser(app)
    b.login("alice")
    rid = report_id_from(b.post("/reports/new", {"report_date": "2026-11-04"}))
    for url in (f"/reports/{rid}/view", f"/reports/{rid}/images"):
        r = b.c.get(url, query_string={"back": evil})
        assert r.status_code == 200
        html = r.get_data(as_text=True)
        assert "evil.com" not in html
        assert f'href="/reports/{rid}"' in html  # 改回日報頁
    ok = b.c.get(f"/reports/{rid}/view", query_string={"back": "/archive?page=2"}).get_data(as_text=True)
    assert 'href="/archive?page=2"' in ok

    admin = _admin_login(app)
    tok = re.search(r'content="([^"]+)"', admin.get("/archive").get_data(as_text=True).split('name="csrf-token"')[1]).group(1)
    r = admin.post("/reports/delete-official", data={"csrf_token": tok, "back": evil})
    assert r.status_code == 302 and "evil.com" not in r.headers["Location"]
    assert r.headers["Location"].endswith("/archive")
    r = admin.post("/reports/delete-official", data={"csrf_token": tok, "back": "/import"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/import")


# ---------------------------------------------------------------- HTTPS 憑證分頁（唯讀）


def _self_signed(names):
    import datetime as dt

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=90))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
            .sign(key, hashes.SHA256()))
    return (cert.public_bytes(serialization.Encoding.PEM),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()))


def test_tls_tab_is_read_only(monkeypatch, pg_database, tmp_path):
    """憑證是主機層設定：分頁只顯示這個專案網址的憑證（以 PUBLIC_URL 的主機名稱做 SNI）並說明 rallydrs host-tls，
    沒有上傳 / 改回自簽的表單與路由，也不會在資料目錄寫要求檔。"""
    import os

    from app import tls

    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40, name="CFXD SLA",
                    public_url="https://cfxd.drs.rallytech.com.tw")
    c = _admin_login(app)
    html = c.get("/admin/settings/tls").get_data(as_text=True)
    assert "sudo rallydrs host-tls --cert" in html and "主機層" in html and "cfxd.drs.rallytech.com.tw" in html
    assert "tls/upload" not in html and "tls/self-signed" not in html and 'type="file"' not in html
    tok = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)
    for url in ("/admin/settings/tls/upload", "/admin/settings/tls/self-signed"):
        assert c.post(url, data={"csrf_token": tok, "cert_pem": "x", "key_pem": "y"}).status_code in (404, 405)
    assert c.post("/admin/settings/tls", data={"csrf_token": tok}).status_code == 405
    assert not os.path.exists(os.path.join(app.instance_path, "tls_request"))

    # SNI：nginx 依主機名稱選憑證，讀取時要帶這個專案的主機名稱
    cert_pem, key_pem = _self_signed(["*.drs.rallytech.com.tw", "drs.rallytech.com.tw"])
    (tmp_path / "c.pem").write_bytes(cert_pem)
    (tmp_path / "k.pem").write_bytes(key_pem)
    seen = []
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(tmp_path / "c.pem"), str(tmp_path / "k.pem"))
    ctx.sni_callback = lambda sock, name, _ctx: seen.append(name)
    srv = socket.create_server(("127.0.0.1", 0))
    port = srv.getsockname()[1]

    def serve():
        conn, _ = srv.accept()
        try:
            with ctx.wrap_socket(conn, server_side=True):
                pass
        except (OSError, ssl.SSLError):
            pass

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    with app.app_context():
        info = tls.current_cert(port=port)
    t.join(5)
    srv.close()
    assert seen == ["cfxd.drs.rallytech.com.tw"]
    assert info["subject"] == "*.drs.rallytech.com.tw" and info["covers"] is True and info["self_signed"]
    assert tls.covers(["*.drs.rallytech.com.tw"], "te.drs.rallytech.com.tw")
    assert not tls.covers(["*.drs.rallytech.com.tw"], "a.b.drs.rallytech.com.tw")
    assert not tls.covers(["report.corp.local"], "cfxd.drs.rallytech.com.tw")


# ---------------------------------------------------------------- 兩個專案在同一個程序


def test_two_projects_cannot_read_each_others_sessions(monkeypatch, pg_template, pg_database):
    """兩個專案（不同 SECRET_KEY、不同資料庫）：cookie 名稱不同；把專案 A 的 cookie 原封不動送到專案 B
    （不論用 A 或 B 的 cookie 名稱）都不會登入；/healthz 各自回報自己的專案代號。"""
    other = f"t_{uuid.uuid4().hex}"
    create_database(other, template=pg_template)
    try:
        app_a = _make_app(monkeypatch, pg_database, "cfxd", "a" * 64, name="CFXD SLA")
        app_b = _make_app(monkeypatch, pg_url(other), "te", "b" * 64, name="TotalEnergies")
        assert app_a.config["SESSION_COOKIE_NAME"] != app_b.config["SESSION_COOKIE_NAME"]
        assert app_a.test_client().get("/healthz").get_json() == {"status": "ok", "project": "cfxd"}
        assert app_b.test_client().get("/healthz").get_json() == {"status": "ok", "project": "te"}

        ca = _admin_login(app_a)
        _admin_login(app_b)  # B 也有同名的 sysadmin
        name_a, name_b = app_a.config["SESSION_COOKIE_NAME"], app_b.config["SESSION_COOKIE_NAME"]
        stolen = ca.get_cookie(name_a).value
        assert ca.get("/admin/settings/").status_code == 200  # A 自己可以用

        for name in (name_a, name_b):
            cb = app_b.test_client()
            cb.set_cookie(name, stolen)
            r = cb.get("/admin/settings/")
            assert r.status_code == 302 and "/admin" in r.headers["Location"], (name, r.status_code)
            assert cb.get("/admin/settings/tls").status_code == 302

        # 頁面顯示各自的專案名稱
        assert "Rally_DailyReportSys · CFXD SLA" in app_a.test_client().get("/login").get_data(as_text=True)
        assert "Rally_DailyReportSys · TotalEnergies" in app_b.test_client().get("/login").get_data(as_text=True)
    finally:
        dispose_engines()
        drop_database(other)


# ---------------------------------------------------------------- PostgreSQL integer 範圍


def test_out_of_range_ids_never_500(app):
    """網址或表單中超出 PostgreSQL integer 範圍的 id：網址是 404、表單是 400，不會變成 500。"""
    c = _admin_login(app)
    assert c.get(f"/reports/{2 ** 40}").status_code == 404
    assert c.get(f"/reports/{2 ** 31 - 1}").status_code == 404  # 範圍內但不存在：一般的 404
    html = c.get("/admin/users").get_data(as_text=True)
    tok = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = c.post("/admin/users", data={"csrf_token": tok, "user_id": str(2 ** 40), "role": "viewer"})
    assert r.status_code == 400 and "超出範圍" in r.get_data(as_text=True)
    assert c.get("/admin/users").status_code == 200  # 交易已回復，之後的請求正常
