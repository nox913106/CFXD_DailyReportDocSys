"""HTTPS 憑證（系統設定頁 → HTTPS 憑證，唯讀）。

v5 起憑證是「主機層」設定：一台主機的所有專案共用同一張憑證（*.drs.rallytech.com.tw 與 drs.rallytech.com.tw），
HSTS 也在主機層，只能由主機管理員以 root 執行 `rallydrs host-tls` 更換。專案的網頁服務不能、也不應該更換憑證
（否則一個專案的系統管理員就能影響其他專案）。

這一頁只顯示「這個專案的網址」實際拿到的憑證：連到本機 nginx（127.0.0.1:443）時以 SNI 帶入 PUBLIC_URL 的主機名稱，
與使用者瀏覽器看到的是同一張，並說明主機上的更換步驟。
"""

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
    """這個專案的網址主機名稱（PUBLIC_URL，例如 cfxd.drs.rallytech.com.tw）；沒有設定時為空字串。"""
    try:
        return (urlsplit(current_app.config.get("PUBLIC_URL") or "").hostname or "").lower()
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
    """設定頁用：憑證資訊、這個專案的主機名稱、主機上更換憑證的指令。"""
    host = hostname()
    return {"cert": current_cert(server_name=host), "hostname": host, "project": naming.project(),
            "host_cmds": HOST_TLS_CMDS}
