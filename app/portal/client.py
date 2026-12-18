"""專案端：呼叫平台入口內部 API（Unix socket /run/rallydrs-portal/portal.sock）。

- Transport：送出一個請求、回傳 (HTTP 狀態, JSON)；連不上、逾時、回應格式不對一律丟出 PortalUnavailable。
- SocketTransport：http.client 走 AF_UNIX（連線 1 秒、讀取 3 秒）。正式環境使用。
- FakeTransport：測試用，答案可設定，並記錄每一次呼叫。放在 app.extensions["portal_client"] 時優先使用。

check() 的結果在每個程序（worker）內快取 2 秒（以 psid 為鍵），同一個頁面載入多個靜態檔時不會每次都問入口。
沒有任何呼叫會帶專案代號：入口以 socket 的對方帳號（SO_PEERCRED）判斷是哪個專案。
"""

import http.client
import json
import socket
import threading
import time

from flask import current_app

PROTOCOLS = (1,)  # 這個版本接受的進入票格式
# 這個版本的專案支援的入口功能（portal-info 回報，入口據此決定連結的形式）：
# start_pass = GET /portal/enter?g=<進入通行證>（v5.3 起）；沒有這一項的專案（v5.2）用 /portal/start?bo=&next=
# tutorials = 有教學影片頁 /help（v5.9 起）；沒有這一項的專案，入口卡片不顯示「教學」連結
FEATURES = ("start_pass", "tutorials")
CHECK_CACHE_SECONDS = 2
CONNECT_TIMEOUT = 1.0
READ_TIMEOUT = 3.0
MAX_RESPONSE = 1024 * 1024
INVALID_REASONS = ("logged_out", "expired", "disabled", "grant_removed", "gver_changed", "restored", "unknown")
REAUTH_PURPOSES = ("delete_report", "backup_restore", "backup_delete", "backup_download")


class PortalUnavailable(Exception):
    """入口無法連線、逾時、太忙（429）或回應格式不正確。"""


class Transport:
    def request(self, method, path, body=None):  # pragma: no cover - 介面
        raise NotImplementedError


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=READ_TIMEOUT)
        self._path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(CONNECT_TIMEOUT)
        try:
            s.connect(self._path)
        except OSError:
            s.close()
            raise
        s.settimeout(READ_TIMEOUT)
        self.sock = s


class SocketTransport(Transport):
    def __init__(self, path):
        self.path = path

    def request(self, method, path, body=None):
        if not self.path:
            raise PortalUnavailable("沒有設定 DR_PORTAL_SOCKET")
        conn = _UnixHTTPConnection(self.path)
        try:
            data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers = {"Accept": "application/json"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            conn.request(method, path, body=data, headers=headers)
            resp = conn.getresponse()
            raw = resp.read(MAX_RESPONSE + 1)
            status = resp.status
        except (OSError, http.client.HTTPException) as e:
            raise PortalUnavailable(f"{type(e).__name__}: {e}") from None
        finally:
            conn.close()
        if len(raw) > MAX_RESPONSE:
            raise PortalUnavailable("回應太大")
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, ValueError):
            raise PortalUnavailable(f"HTTP {status}：回應不是 JSON") from None
        return status, payload


class FakeTransport(Transport):
    """測試用：answers[(method, path)] 是 dict、(狀態, dict)、callable(body) 或 Exception；down=True 時全部連不上。"""

    def __init__(self, **answers):
        self.calls = []
        self.down = False
        self.answers = {
            ("GET", "/v1/hello"): {"service": "portal-api", "version": "5.2.0", "commit": "", "protocols": [1],
                                   "project": "t1", "grace": 300, "ticket_ttl": 30},
            ("POST", "/v1/check"): {"valid": True, "reason": "", "gver": 1, "rev": 1},
            ("GET", "/v1/members"): {"rev": 1, "idle": 7200, "abs_max_h": 12, "members": []},
            ("POST", "/v1/logout"): {"ok": True},
            ("POST", "/v1/reauth"): {"ok": True},
        }
        for k, v in answers.items():
            self.set(k, v)

    _NAMES = {"hello": ("GET", "/v1/hello"), "check": ("POST", "/v1/check"), "members": ("GET", "/v1/members"),
              "logout": ("POST", "/v1/logout"), "reauth": ("POST", "/v1/reauth")}

    def set(self, name, answer):
        self.answers[self._NAMES[name]] = answer

    def calls_to(self, name):
        method, path = self._NAMES[name]
        return [body for (m, p, body) in self.calls if (m, p) == (method, path)]

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.down:
            raise PortalUnavailable("FakeTransport：入口停止")
        a = self.answers.get((method, path))
        if callable(a) and not isinstance(a, type):
            a = a(body)
        if isinstance(a, BaseException):
            raise a
        if isinstance(a, tuple):
            return a
        if a is None:
            return 404, {"error": "not found"}
        return 200, json.loads(json.dumps(a))


# ---------------------------------------------------------------- 呼叫


def transport():
    t = current_app.extensions.get("portal_client")
    if t is None:
        t = SocketTransport(current_app.config.get("DR_PORTAL_SOCKET") or "")
    return t


def _call(method, path, body=None, ok=(200,)):
    status, payload = transport().request(method, path, body)
    if status == 429 or status >= 500:
        raise PortalUnavailable(f"HTTP {status}")
    if status not in ok or not isinstance(payload, dict):
        raise PortalUnavailable(f"HTTP {status}：{str(payload)[:200]}")
    return payload


def hello():
    """{service, version, commit, protocols, project, grace, ticket_ttl}；連不上時丟出 PortalUnavailable。"""
    return _call("GET", "/v1/hello")


def common_protocols(info):
    return sorted(set(PROTOCOLS) & {p for p in (info.get("protocols") or []) if isinstance(p, int)})


def _cache():
    c = current_app.extensions.get("portal_check_cache")
    if c is None:
        c = current_app.extensions["portal_check_cache"] = {"lock": threading.Lock(), "rows": {}}
    return c


def clear_cache():
    c = _cache()
    with c["lock"]:
        c["rows"].clear()


_now = time.monotonic  # 測試可以替換


def check(psid, sub, gver):
    """入口工作階段是否仍有效：{valid, reason, gver, rev}。每個程序快取 2 秒（只快取入口的答案，不快取連線失敗）。"""
    c = _cache()
    key = (psid, sub, gver)
    now = _now()
    with c["lock"]:
        hit = c["rows"].get(key)
        if hit is not None and now - hit[0] < CHECK_CACHE_SECONDS:
            return dict(hit[1])
    res = _call("POST", "/v1/check", {"psid": psid or "", "sub": int(sub or 0), "gver": int(gver or 0)})
    out = {"valid": res.get("valid") is True, "reason": str(res.get("reason") or "")[:32],
           "gver": res.get("gver"), "rev": res.get("rev")}
    if not out["valid"] and out["reason"] not in INVALID_REASONS:
        out["reason"] = "unknown"
    with c["lock"]:
        if len(c["rows"]) > 5000:
            c["rows"].clear()
        c["rows"][key] = (now, out)
    return dict(out)


def members():
    res = _call("GET", "/v1/members")
    if not isinstance(res.get("members"), list) or not isinstance(res.get("rev"), int):
        raise PortalUnavailable("成員名單格式不正確")
    return res


def logout(psid):
    """登出入口的工作階段（所有專案）；失敗時回傳 False，不丟例外。"""
    try:
        return bool(_call("POST", "/v1/logout", {"psid": psid or ""}).get("ok"))
    except PortalUnavailable as e:
        current_app.logger.warning("入口登出失敗：%s", e)
        return False


def reauth(psid, username, password, purpose, ip):
    """以入口確認本人密碼：{ok: True} 或 {ok: False, error: bad|locked|not_self|unavailable, minutes}。"""
    if purpose not in REAUTH_PURPOSES:
        raise ValueError(purpose)
    res = _call("POST", "/v1/reauth", {"psid": psid or "", "username": username or "", "password": password or "",
                                       "purpose": purpose, "ip": (ip or "")[:64]})
    if res.get("ok") is True:
        return {"ok": True}
    err = res.get("error") if res.get("error") in ("bad", "locked", "not_self", "unavailable") else "bad"
    minutes = res.get("minutes") if isinstance(res.get("minutes"), int) else None
    return {"ok": False, "error": err, "minutes": minutes}
