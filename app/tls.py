"""HTTPS 憑證（系統設定頁 → HTTPS 憑證，唯讀）。

v5 起憑證是「主機層」設定：一台主機的所有專案共用同一張憑證（*.drs.rallytech.com.tw 與 drs.rallytech.com.tw），
HSTS 也在主機層，只能由主機管理員以 root 執行 `rallydrs host-tls` 更換。專案的網頁服務不能、也不應該更換憑證
（否則一個專案的系統管理員就能影響其他專案）。

這一頁只顯示「這個專案的網址」實際拿到的憑證：連到本機 nginx（127.0.0.1:443）時以 SNI 帶入 PUBLIC_URL 的主機名稱，
與使用者瀏覽器看到的是同一張，並說明主機上的更換步驟。
"""

import json
import os
import socket
import ssl
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import current_app

from . import naming

HOST_TLS_CMDS = ("sudo rallydrs host-tls --cert <憑證檔> --key <私鑰檔>", "sudo rallydrs host-tls --self-signed")


def _describe(cert):
    from cryptography import x509
    from cryptography.x509.oid import NameOID

    def cn(name):
        attrs = name.get_attributes_for_oid(NameOID.COMMON_NAME)
        return attrs[0].value if attrs else name.rfc4514_string()

    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names = [str(v) for v in san.get_values_for_type(x509.DNSName)] + \
                [str(v) for v in san.get_values_for_type(x509.IPAddress)]
    except x509.ExtensionNotFound:
        names = []
    end = cert.not_valid_after_utc
    return {"subject": cn(cert.subject), "issuer": cn(cert.issuer), "names": names,
            "not_before": cert.not_valid_before_utc.astimezone().replace(tzinfo=None),
            "not_after": end.astimezone().replace(tzinfo=None),
            "days_left": (end - datetime.now(timezone.utc)).days,
            "self_signed": cert.subject == cert.issuer}


def hostname():
    """這個專案的網址主機名稱（PUBLIC_URL，例如 cfxd.drs.rallytech.com.tw）；平台入口沒有 PUBLIC_URL 時用入口網址；
    沒有設定時為空字串。"""
    url = current_app.config.get("PUBLIC_URL") or ""
    if not url and naming.is_portal():
        url = naming.portal_url()
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def covers(names, host):
    """憑證的名稱（SAN）是否涵蓋 host：完全相同，或 *.網域 涵蓋單一層子網域。"""
    host = (host or "").lower().rstrip(".")
    if not host:
        return None
    for n in names or ():
        n = n.lower().rstrip(".")
        if n == host:
            return True
        if n.startswith("*.") and "." in host and host.split(".", 1)[1] == n[2:]:
            return True
    return False


def current_cert(host="127.0.0.1", port=443, server_name=None):
    """nginx 提供給這個專案網址的憑證（直接連線讀取，不需要讀 /etc 底下的檔案）。

    server_name 預設是 PUBLIC_URL 的主機名稱（SNI）：nginx 依主機名稱選 server 區塊，不帶 SNI 會拿到預設區塊的憑證。
    沒有 HTTPS 時回傳 None。"""
    from cryptography import x509

    if server_name is None:
        server_name = hostname()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((host, port), timeout=3) as sock, \
                ctx.wrap_socket(sock, server_hostname=server_name or None) as tls:
            der = tls.getpeercert(binary_form=True)
    except (OSError, ssl.SSLError, ValueError):
        return None
    if not der:
        return None
    info = _describe(x509.load_der_x509_certificate(der))
    info["server_name"] = server_name or ""
    info["covers"] = covers(info["names"], server_name)
    return info


def page_context():
    """設定頁用：憑證資訊、這個專案的主機名稱、主機上更換憑證的指令；平台入口另有上傳要求的狀態與需要涵蓋的名稱。"""
    host = hostname()
    ctx = {"cert": current_cert(server_name=host), "hostname": host, "project": naming.project(),
           "host_cmds": HOST_TLS_CMDS}
    if naming.is_portal():
        ctx["upload"] = state()
        ctx["required"] = required_hosts()
        ctx["limits"] = (MAX_CERT // 1024, MAX_KEY // 1024)
        if ctx["cert"]:
            ctx["uncovered"] = [label(h) for h in ctx["required"] if not covers(ctx["cert"]["names"], h)]
        ctx["required"] = [label(h) for h in ctx["required"]]
    return ctx


# ---------------------------------------------------------------- 平台入口：上傳憑證（U6，SPEC §12.6）
#
# 網頁服務沒有 root 權限，不能改 nginx：通過檢查後把憑證與私鑰寫到 <instance>/tls_request/（0700、umask 077），
# 最後才以 rename 產生 request.json。主機上的 rallydrs-tls.path 看到 request.json 就以 root 執行
# `rallydrs host-tls --from-request`（再檢查一次 → 舊憑證留 .previous → 安裝 → nginx -t 通過才 reload，失敗還原），
# 結果寫在 <UPGRADE_STATE_DIR>/tls_status.json（root 寫入、入口只讀），並刪除要求與私鑰檔。

MAX_CERT = 512 * 1024
MAX_KEY = 64 * 1024
PATH_UNIT = f"{naming.HOST_SLUG}-tls.path"
SERVICE_UNIT = f"{naming.HOST_SLUG}-tls.service"
ACTIONS = ("custom", "self-signed")


class TLSError(ValueError):
    pass


# 未知子網域（打錯字的 xxx.<網域>）也要完成 HTTPS 後轉到入口：憑證必須涵蓋 *.<網域>（以一個不會是專案的名稱檢查，
# 與主機指令 host-tls 相同）
PROBE_PREFIX = "zz-probe."


def label(host):
    """顯示用：檢查萬用字元用的名稱顯示成 *.<網域>。"""
    return "*." + host[len(PROBE_PREFIX):] if host.startswith(PROBE_PREFIX) else host


def required_hosts():
    """憑證必須涵蓋的主機名稱：入口網址、每個登記專案的網址與 *.<網域>（主機層共用一張憑證）。"""
    out = []
    host = hostname()
    if host:
        out.append(host)
    if naming.is_portal():
        from .portal import registry

        for p in registry.projects():
            h = (p.host or "").lower()
            if h and h not in out:
                out.append(h)
        if host:
            out.append(PROBE_PREFIX + host)
    return out


def _pem_certs(data):
    from cryptography import x509

    if b"-----BEGIN CERTIFICATE-----" not in data:
        raise TLSError("憑證不是 PEM 格式（.cer / .crt 若是二進位 DER，請先用 openssl x509 -inform der 轉成 PEM）")
    try:
        certs = x509.load_pem_x509_certificates(data)
    except ValueError:
        raise TLSError("憑證內容無法解析，請確認是完整的 PEM（-----BEGIN CERTIFICATE----- 開頭）") from None
    if not certs:
        raise TLSError("檔案裡沒有憑證")
    return certs


def _pem_key(data):
    from cryptography.hazmat.primitives import serialization

    if b"-----BEGIN" not in data or b"PRIVATE KEY-----" not in data:
        raise TLSError("私鑰不是 PEM 格式（應以 -----BEGIN PRIVATE KEY----- 或 -----BEGIN RSA PRIVATE KEY----- 開頭）")
    if b"ENCRYPTED" in data:
        raise TLSError("私鑰有密碼保護，請先移除密碼（openssl pkey -in 私鑰 -out 新私鑰）")
    try:
        return serialization.load_pem_private_key(data, password=None)
    except TypeError:
        raise TLSError("私鑰有密碼保護，請先移除密碼（openssl pkey -in 私鑰 -out 新私鑰）") from None
    except (ValueError, Exception):  # noqa: BLE001 - cryptography 對不支援的格式丟不同的例外
        raise TLSError("私鑰內容無法解析") from None


def validate(cert_pem, key_pem, hosts=None, now=None):
    """網頁端檢查（TLS-03 與 §12.6）：PEM、私鑰沒有密碼、私鑰與第一張憑證配對、已生效且未過期、涵蓋每個需要的名稱。
    通過回傳第一張憑證的說明（_describe）；不合格丟 TLSError（訊息直接顯示給使用者）。"""
    from cryptography.hazmat.primitives import serialization

    if not cert_pem or not key_pem:
        raise TLSError("請選擇或貼上憑證與私鑰")
    if len(cert_pem) > MAX_CERT:
        raise TLSError(f"憑證檔太大（上限 {MAX_CERT // 1024} KB）")
    if len(key_pem) > MAX_KEY:
        raise TLSError(f"私鑰檔太大（上限 {MAX_KEY // 1024} KB）")
    certs = _pem_certs(cert_pem)
    key = _pem_key(key_pem)
    pub = serialization.PublicFormat.SubjectPublicKeyInfo
    enc = serialization.Encoding.DER
    if certs[0].public_key().public_bytes(enc, pub) != key.public_key().public_bytes(enc, pub):
        raise TLSError("私鑰與憑證不配對（伺服器憑證要放在檔案的第一個，中繼憑證放在後面）")
    info = _describe(certs[0])
    now = now or datetime.now(timezone.utc)
    if certs[0].not_valid_after_utc <= now:
        raise TLSError(f"憑證已過期（{info['not_after']:%Y-%m-%d}）")
    if certs[0].not_valid_before_utc > now:
        raise TLSError(f"憑證尚未生效（{info['not_before']:%Y-%m-%d} 起）")
    missing = [h for h in (hosts if hosts is not None else required_hosts()) if not covers(info["names"], h)]
    if missing:
        msg = "憑證沒有涵蓋：" + "、".join(label(h) for h in missing) + "（入口與所有專案共用一張憑證，需要包含這些名稱或萬用字元名稱）"
        probe = [h for h in missing if h.startswith(PROBE_PREFIX)]
        if probe:
            msg = f"憑證必須涵蓋 {label(probe[0])}（未知子網域也要完成 HTTPS 後導向入口）；" + msg
        raise TLSError(msg)
    info["chain"] = len(certs)
    return info


def request_dir():
    return os.path.join(current_app.instance_path, "tls_request")


def status_path():
    from .upgrade import state_dir

    return os.path.join(state_dir(), "tls_status.json")


def submit(action, user, cert_pem=b"", key_pem=b""):
    """寫入要求（TLS-04）：先清掉舊的要求，憑證與私鑰寫好後最後才 rename 出 request.json（path unit 才會觸發）。"""
    if action not in ACTIONS:
        raise TLSError("要求種類不正確")
    d = request_dir()
    old = os.umask(0o077)
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        os.chmod(d, 0o700)
        for fn in ("request.json", "request.json.tmp", "cert.pem", "key.pem"):
            try:
                os.unlink(os.path.join(d, fn))
            except FileNotFoundError:
                pass
        if action == "custom":
            for fn, data in (("cert.pem", cert_pem), ("key.pem", key_pem)):
                with open(os.path.join(d, fn), "wb") as fh:
                    fh.write(data)
        tmp = os.path.join(d, "request.json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"action": action, "by": user.username, "at": datetime.now().isoformat(timespec="seconds")}, fh)
        os.replace(tmp, os.path.join(d, "request.json"))
    finally:
        os.umask(old)


def state():
    """{pending: 要求還沒被主機處理, pending_minutes, result: 最近一次結果 {ok, at, message} 或 None}（TLS-07）。"""
    req = os.path.join(request_dir(), "request.json")
    out = {"pending": os.path.exists(req), "pending_minutes": 0, "result": None}
    if out["pending"]:
        try:
            out["pending_minutes"] = int((datetime.now().timestamp() - os.path.getmtime(req)) // 60)
        except OSError:
            pass
    try:
        with open(status_path(), encoding="utf-8") as fh:
            r = json.load(fh)
        if isinstance(r, dict):
            out["result"] = {"ok": bool(r.get("ok")), "at": str(r.get("at") or "")[:32],
                             "message": str(r.get("message") or "")[:500]}
    except (OSError, ValueError):
        pass
    return out
