"""入口內部 API：辨識 socket 另一端是哪個專案（SO_PEERCRED）。

Unix socket 的對方帳號由核心回報（不能偽造）：uid → 帳號名稱 rallydrs_<代號> → 專案代號。
代號必須不是保留代號，而且在專案登記資料（projects.d）中格式正確。root（uid 0）只能呼叫 /v1/hello
（主機指令的檢查用）。其他對象一律拒絕（403），並寫一筆警告到服務記錄（journald）。

測試：
- app.config["PEER_RESOLVER"]（environ → uid）只在 TESTING 時採用；正式環境設定了就拒絕啟動。
- 環境變數 DR_PORTAL_PEER_MAP=<uid>:<代號>[,<uid>:<代號>…] 只在 FLASK_DEBUG=1 時採用（整合測試以 root 執行，
  把 root 的 uid 對應到測試專案）；正式環境設定了就拒絕啟動。
"""

import os
import pwd
import re
import socket
import struct

from ..naming import RESERVED_CODES

ROOT = object()  # 對方是 root：只能呼叫 /v1/hello
USER_RE = re.compile(r"^rallydrs_([a-z][a-z0-9]{1,15})$")
CODE_RE = re.compile(r"^[a-z][a-z0-9]{1,15}$")
_CRED = struct.Struct("3i")  # struct ucred { pid_t pid; uid_t uid; gid_t gid; }


class PeerConfigError(RuntimeError):
    pass


def socket_uid(environ):
    """gunicorn 放在 environ["gunicorn.socket"] 的連線（AF_UNIX）→ 對方的 uid；不是 Unix socket 或讀不到時 None。"""
    sock = environ.get("gunicorn.socket")
    if sock is None or getattr(sock, "family", None) != socket.AF_UNIX or not hasattr(socket, "SO_PEERCRED"):
        return None
    try:
        raw = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _CRED.size)
    except OSError:
        return None
    _pid, uid, _gid = _CRED.unpack(raw)
    return uid


def parse_map(text):
    """DR_PORTAL_PEER_MAP 的內容 → {uid: 代號}；格式不對時 PeerConfigError。"""
    out = {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        uid, _, code = part.partition(":")
        if not uid.strip().isdigit() or not CODE_RE.match(code.strip()):
            raise PeerConfigError(f"DR_PORTAL_PEER_MAP 格式不正確：{part!r}（應為 <uid>:<專案代號>）")
        out[int(uid)] = code.strip()
    return out


def configure(app, debug):
    """啟動時檢查測試用的設定；正式環境（沒有 TESTING / FLASK_DEBUG）不接受任何替換。"""
    if app.config.get("PEER_RESOLVER") is not None and not app.config.get("TESTING"):
        raise PeerConfigError("PEER_RESOLVER 只能在測試中使用")
    raw = (os.environ.get("DR_PORTAL_PEER_MAP") or "").strip()
    if raw and not debug:
        raise PeerConfigError("DR_PORTAL_PEER_MAP 只能在開發模式（FLASK_DEBUG=1）使用，正式環境請移除")
    app.config["PORTAL_PEER_MAP"] = parse_map(raw) if raw else {}


def code_for_uid(uid, peer_map=None):
    """uid → 專案代號（尚未比對登記資料）、ROOT，或 None（不是專案的服務帳號）。"""
    if uid is None:
        return None
    if peer_map and uid in peer_map:
        return peer_map[uid]
    if uid == 0:
        return ROOT
    try:
        name = pwd.getpwuid(uid).pw_name
    except KeyError:
        return None
    m = USER_RE.match(name)
    return m.group(1) if m else None


def resolve(app, environ):
    """回傳 (結果, 說明)：結果是專案代號、ROOT 或 None（拒絕）；說明用於拒絕時的服務記錄。"""
    from . import registry

    resolver = app.config.get("PEER_RESOLVER") if app.config.get("TESTING") else None
    uid = resolver(environ) if resolver is not None else socket_uid(environ)
    code = code_for_uid(uid, app.config.get("PORTAL_PEER_MAP"))
    if code is ROOT:
        return ROOT, "root"
    if code is None:
        return None, f"uid {uid} 不是專案的服務帳號"
    if code in RESERVED_CODES:
        return None, f"uid {uid}（{code}）是保留代號"
    if registry.get(code) is None:
        return None, f"uid {uid}（{code}）不在專案登記資料中或登記資料格式錯誤"
    return code, ""
