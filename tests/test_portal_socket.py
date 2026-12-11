"""整合測試：真正的 gunicorn 內部 API（DR_PORTAL_API=1）聽在暫存的 Unix socket，專案 t1 在同一個程序中用
SocketTransport 連線（不是 FakeTransport）。對方帳號由核心回報（SO_PEERCRED）：測試以 root 執行，
DR_PORTAL_PEER_MAP=<uid>:t1（只在 FLASK_DEBUG=1 採用）把這個 uid 對應到 t1。

涵蓋：hello、check、members、reauth；入口變更角色 → 專案下一個請求以新角色重新進入；入口登出 → 專案工作階段消失；
停止 API → 寬限期內可用、超過 503（工作階段保留）→ 重新啟動後恢復；更換金鑰（公鑰檔兩行）不必重新啟動；
入口網頁（TCP）沒有 /v1/hello；內部 API 聽在 TCP 時沒有對方帳號一律 403。
"""

import http.client
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import pytest

from conftest import PORTAL_TEST_DOMAIN, PORTAL_TEST_URL, ROOT, isolate_env, make_project_portal_app

PW = "a-very-long-pass"
GUNICORN = os.path.join(os.path.dirname(sys.executable), "gunicorn")


def _can_unix_socket():
    if not hasattr(socket, "AF_UNIX") or not hasattr(socket, "SO_PEERCRED"):
        return False
    d = tempfile.mkdtemp(prefix="rds")
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(os.path.join(d, "t.sock"))
        finally:
            s.close()
        return True
    except OSError:
        return False
    finally:
        shutil.rmtree(d, ignore_errors=True)


pytestmark = pytest.mark.skipif(not _can_unix_socket() or not os.path.exists(GUNICORN),
                                reason="無法建立 Unix socket 或找不到 gunicorn")


# ---------------------------------------------------------------- gunicorn


class Server:
    """gunicorn wsgi:app 子程序（入口內部 API 或入口網頁）。"""

    def __init__(self, env, bind, log):
        self.env, self.bind, self.log, self.proc = env, bind, log, None

    def start(self):
        self.out = open(self.log, "ab")
        self.proc = subprocess.Popen(
            [GUNICORN, "--worker-class", "gthread", "--workers", "1", "--threads", "4", "--timeout", "30",
             "--umask", "0", "--bind", self.bind, "wsgi:app"],
            cwd=ROOT, env=self.env, stdout=self.out, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError(f"gunicorn 結束了：\n{self.output()}")
            try:
                status, _ = self.get("/v1/hello")
                if status:
                    return self
            except OSError:
                pass
            time.sleep(0.2)
        raise AssertionError(f"gunicorn 沒有啟動：\n{self.output()}")

    def output(self):
        try:
            with open(self.log, "rb") as fh:
                return fh.read().decode("utf-8", "replace")[-4000:]
        except OSError:
            return ""

    def get(self, path):
        if self.bind.startswith("unix:"):
            from app.portal.client import _UnixHTTPConnection

            conn = _UnixHTTPConnection(self.bind[5:])
        else:
            host, port = self.bind.rsplit(":", 1)
            conn = http.client.HTTPConnection(host, int(port), timeout=5)
        try:
            conn.request("GET", path)
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def stop(self):
        if self.proc is None or self.proc.poll() is not None:
            return
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            self.proc.wait(20)
        except subprocess.TimeoutExpired:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait(10)
        self.out.close()


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _portal_env(portal_app, base, api=True, peer_map=None):
    """與 portal_app 相同的入口設定（同一個資料庫與專案登記資料夾）。"""
    with pytest.MonkeyPatch.context() as mp:
        isolate_env(mp, base)
        env = dict(os.environ)
    env.update({
        "DR_KIND": "portal", "DR_PROJECT": "portal", "AUTH_MODE": "dev", "FLASK_DEBUG": "1", "SECRET_KEY": "test",
        "DATABASE_URL": portal_app.config["SQLALCHEMY_DATABASE_URI"], "DR_PORTAL_DOMAIN": PORTAL_TEST_DOMAIN,
        "DR_PORTAL_REGISTRY_DIR": str(portal_app.registry_dir), "PYTHONDONTWRITEBYTECODE": "1",
    })
    if api:
        env["DR_PORTAL_API"] = "1"
        if peer_map:
            env["DR_PORTAL_PEER_MAP"] = peer_map
    else:
        env["DR_PORTAL_KEYS_DIR"] = str(portal_app.portal_keys.keys_dir)
    return env


@pytest.fixture
def sockdir():
    d = tempfile.mkdtemp(prefix="rdp")  # Unix socket 路徑上限約 107 字元：不用很長的 tmp_path
    os.chmod(d, 0o750)
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def api_server(portal_app, tmp_path, sockdir):
    env = _portal_env(portal_app, tmp_path / "api_srv", peer_map=f"{os.getuid()}:t1")
    srv = Server(env, f"unix:{os.path.join(sockdir, 'portal.sock')}", str(tmp_path / "api.log")).start()
    yield srv
    srv.stop()


# ---------------------------------------------------------------- 瀏覽器


class Portal:
    """入口的瀏覽器（程序內，與 gunicorn 的 API 共用資料庫）。"""

    def __init__(self, app):
        self.c = app.test_client()
        self.tok = None

    def page(self, url, status=200):
        r = self.c.get(url)
        assert r.status_code == status, (url, r.status_code, r.headers.get("Location"))
        html = r.get_data(as_text=True)
        m = re.search(r'name="csrf-token" content="([^"]+)"', html)
        if m:
            self.tok = m.group(1)
        return html

    def login(self, username):
        self.page("/admin")
        r = self.c.post("/admin", data={"username": username, "password": PW, "method": "ad",
                                        "csrf_token": self.tok})
        assert r.status_code == 302, r.get_data(as_text=True)[:300]
        self.page("/")


def _enter(project_client, portal, bo=False, next_url=None):
    """沒有登入直接開專案頁面 → 閘門轉到入口 /go → 進入票 → 專案 /portal/enter。回傳 (/portal/enter 的回應, 票)。"""
    r = project_client.get(next_url or ("/admin" if bo else "/"))
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/"), r.headers.get("Location")
    return _follow_to_portal(project_client, portal, r.headers["Location"])


def _follow_to_portal(project_client, portal, location):
    loc = urlsplit(location)
    assert f"{loc.scheme}://{loc.netloc}" == PORTAL_TEST_URL and loc.path.startswith("/go/"), location
    html = portal.page(f"{loc.path}?{loc.query}")
    token = re.search(r'name="t" value="([^"]+)"', html).group(1)
    r = project_client.post("/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})
    return r, token


def _reenter(project_client, portal, r):
    """專案要求重新進入（303 入口 /go/<p>?n=…）：跟著走完。"""
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/"), \
        (r.status_code, r.headers.get("Location"))
    return _follow_to_portal(project_client, portal, r.headers["Location"])


# ---------------------------------------------------------------- 測試


def test_socket_end_to_end(portal_app, api_server, monkeypatch, tmp_path, make_database, portal_keys, sockdir):
    from app import db
    from app.models import AuditLog, PortalGrant, PortalProject, User, UserSession
    from app.portal import client, grants, registry, tickets

    # 入口：王小明在 t1 是二線
    with portal_app.app_context():
        u = User(username="wang.xiaoming", display_name="王小明", kind="ad")
        u.set_role("member")
        db.session.add(u)
        db.session.flush()
        db.session.add(PortalGrant(user_id=u.id, project="t1", role="second_line", sys_admin=False))
        db.session.commit()
        uid = u.id
    portal = Portal(portal_app)
    portal.login("wang.xiaoming")

    # 專案 t1：真正的 socket（不用 FakeTransport）
    proj = make_project_portal_app(monkeypatch, tmp_path, make_database(), portal_keys, "t1")
    proj.extensions.pop("portal_client")
    proj.config["DR_PORTAL_SOCKET"] = api_server.bind[5:]

    with proj.app_context():
        info = client.hello()
        assert info["service"] == "portal-api" and info["project"] == "t1" and client.common_protocols(info) == [1]
        assert info["grace"] == 300 and info["ticket_ttl"] == 30

    # 進入專案
    p1 = proj.test_client()
    r, _ = _enter(p1, portal)
    assert r.status_code == 303, r.get_data(as_text=True)[:300]
    assert p1.get("/").status_code == 200
    with proj.app_context():
        row = UserSession.query.one()
        psid = row.psid
        assert row.via == "portal" and User.query.filter_by(username="wang.xiaoming").one().role == "second_line"
        # check / members / reauth 經由 socket
        client.clear_cache()
        assert client.check(psid, uid, 1) == {"valid": True, "reason": "", "gver": 1, "rev": 1}
        assert client.check("not-mine", uid, 1)["reason"] == "unknown"
        m = client.members()
        assert [(x["usr"], x["role"], x["kind"]) for x in m["members"]] == [("wang.xiaoming", "second_line", "ad")]
    with proj.test_request_context("/", environ_base={"REMOTE_ADDR": "10.1.2.3"}):
        assert client.reauth(psid, "wang.xiaoming", "x-password", "delete_report", "10.1.2.3") == {"ok": True}
        assert client.reauth(psid, "li.dahua", "x-password", "delete_report", "10.1.2.3")["error"] == "not_self"
    with portal_app.app_context():
        assert AuditLog.query.filter_by(action="reauth_ok", target="t1").count() == 1
        assert db.session.get(PortalProject, "t1").last_check_at is not None

    # 入口變更角色 → 專案下一個請求：重新進入（入口工作階段仍有效，不必輸入密碼）→ 新角色
    with portal_app.app_context():
        grants.apply(db.session.get(User, uid), registry.get("t1"), ("file_manager", True), None)
        db.session.commit()
    with proj.app_context():
        client.clear_cache()
    r = p1.get("/reports")
    r, _ = _reenter(p1, portal, r)
    assert r.status_code == 303 and r.headers["Location"].endswith("/reports"), r.headers.get("Location")
    with proj.app_context():
        u1 = User.query.filter_by(username="wang.xiaoming").one()
        assert u1.role == "file_manager" and u1.sys_admin
        assert UserSession.query.one().gver == 2
    assert p1.get("/reports").status_code == 200

    # 停止 API：寬限期內可用（提醒），超過 → 503，工作階段保留；重新啟動後恢復
    api_server.stop()
    with proj.app_context():
        client.clear_cache()
    r = p1.get("/reports")
    assert r.status_code == 200 and "入口暫時無法連線" in r.get_data(as_text=True)
    with proj.app_context():
        row = UserSession.query.one()
        row.portal_ok_at = datetime.now() - timedelta(seconds=row.grace_s + 5)
        db.session.commit()
        client.clear_cache()
    r = p1.get("/reports")
    assert r.status_code == 503 and "入口暫時無法確認登入狀態" in r.get_data(as_text=True)
    with proj.app_context():
        assert UserSession.query.count() == 1
    api_server.start()
    with proj.app_context():
        client.clear_cache()
    r = p1.get("/reports")
    assert r.status_code == 200 and "入口暫時無法連線" not in r.get_data(as_text=True)

    # 更換金鑰：入口用新金鑰簽票，專案的公鑰檔有新舊兩行，都不必重新啟動
    old_kid = portal_keys["t1"].kid
    new = portal_keys.rotate("t1")
    p2 = proj.test_client()  # 另一個瀏覽器
    r, token = _enter(p2, portal)
    assert r.status_code == 303 and token.split(".")[1] == new.kid != old_kid
    with proj.app_context():
        assert len(tickets.load_pubkeys(portal_keys.pub_file("t1"))) == 2
    assert p2.get("/reports").status_code == 200

    # 入口登出 → 專案的工作階段在下一個請求消失
    portal.c.post("/logout", data={"csrf_token": portal.tok})
    with proj.app_context():
        client.clear_cache()
    r = p1.get("/reports")
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    r = p2.get("/reports")
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL_TEST_URL}/go/t1?n=")
    with proj.app_context():
        assert UserSession.query.count() == 0
        assert {a.detail.split("：")[1].split("；")[0] for a in AuditLog.query.filter_by(action="portal_revoke")} \
            >= {"gver_changed", "logged_out"}
    assert "Traceback" not in api_server.output()


def test_tcp_has_no_internal_api(portal_app, tmp_path):
    """入口網頁（TCP）沒有 /v1/*；內部 API 若聽在 TCP，讀不到對方帳號一律 403。"""
    port = _free_port()
    web = Server(_portal_env(portal_app, tmp_path / "web_srv", api=False), f"127.0.0.1:{port}",
                 str(tmp_path / "web.log")).start()
    try:
        status, _ = web.get("/v1/hello")
        assert status == 404
        status, body = web.get("/healthz")
        assert status == 200 and b'"kind":"portal"' in body.replace(b" ", b"")
    finally:
        web.stop()
    port = _free_port()
    api = Server(_portal_env(portal_app, tmp_path / "api_tcp", peer_map=""), f"127.0.0.1:{port}",
                 str(tmp_path / "api_tcp.log")).start()
    try:
        for path in ("/v1/hello", "/v1/members"):
            status, _ = api.get(path)
            assert status == 403, path
    finally:
        api.stop()
    assert "入口內部 API 拒絕連線" in api.output()


def test_socket_root_without_map_only_hello(portal_app, tmp_path, sockdir):
    """沒有 DR_PORTAL_PEER_MAP：以 root 連線只能 hello（主機指令的檢查）。"""
    if os.getuid() != 0:
        pytest.skip("需要以 root 執行")
    srv = Server(_portal_env(portal_app, tmp_path / "api_root"), f"unix:{os.path.join(sockdir, 'root.sock')}",
                 str(tmp_path / "api_root.log")).start()
    try:
        status, body = srv.get("/v1/hello")
        assert status == 200 and b'"project":null' in body.replace(b" ", b"")
        status, _ = srv.get("/v1/members")
        assert status == 403
        mode = os.stat(os.path.join(sockdir, "root.sock")).st_mode & 0o777
        assert mode == 0o777  # --umask 0：存取由資料夾控制（F10）
    finally:
        srv.stop()
