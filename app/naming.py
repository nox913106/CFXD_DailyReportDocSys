"""系統名稱、專案名稱與主機上的命名（服務單元、設定檔、cookie）。

一台主機可以放多個專案，每個專案是完全獨立的系統實例（DR_PROJECT，例如 cfxd、te）。
畫面上的系統名稱一律是 Rally_DailyReportSys，旁邊顯示專案名稱（DR_PROJECT_NAME，沒有設定時用文件格式設定檔的
identity.display_name）。
注意：日報的「文件內容」（文件編號、PDF 標題與檔名、Mail 主旨預設值、封面文字）由文件格式設定檔決定，不屬於系統名稱。
"""

from flask import current_app, has_app_context

SYSTEM_NAME = "Rally_DailyReportSys"
HOST_SLUG = "rallydrs"  # 主機上的指令、帳號、服務、資料夾都用這個前綴
# 預設網域（與 scripts/rallydrs.sh 的 DEFAULT_DOMAIN 相同）。實際的網域是主機的 /etc/rallydrs/host.conf（host-setup --domain），
# 程式一律用 domain()（app.env 的 DR_PORTAL_URL / DR_PORTAL_DOMAIN / PUBLIC_URL），不直接用這個常數
DOMAIN = "drs.rallytech.com.tw"
HOST_CONF = f"/etc/{HOST_SLUG}/host.conf"

# GitHub 儲存庫（日後可能改名：只改這一個常數）
GITHUB_REPO = "nox913106/CFXD_DailyReportDocSys"
GITHUB_URL = f"https://github.com/{GITHUB_REPO}"
GITHUB_RAW = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main"

# 平台入口（v5.2.0）：入口是名為 portal 的系統實例（DR_KIND=portal）。這些代號不能當專案代號
# （與 scripts/rallydrs.sh 的 RESERVED_CODES 相同）
PORTAL_CODE = "portal"
RESERVED_CODES = ("portal", "www", "admin", "api", "static", "host", "src")
PORTAL_API_UNIT = f"{HOST_SLUG}-portal-api.service"
PORTAL_NAME = "平台入口"  # 入口的顯示名稱（DR_PROJECT_NAME 沒有設定時）


def _config(key):
    if not has_app_context():
        return ""
    return current_app.config.get(key) or ""


def is_portal():
    """這個程序是平台入口（DR_KIND=portal），不是專案。"""
    return _config("DR_KIND") == "portal"


def portal_auth():
    """專案由平台入口登入（AUTH_MODE=portal）。"""
    return _config("AUTH_MODE") == "portal"


def portal_url():
    """平台入口的網址（https://<網域>，結尾沒有 /）：專案用 DR_PORTAL_URL，入口用 DR_PORTAL_DOMAIN；
    都沒有設定時為空字串（不使用 DOMAIN 常數：測試與其他主機的網域不同）。"""
    url = _config("DR_PORTAL_URL").strip()
    if not url:
        domain = _config("DR_PORTAL_DOMAIN").strip().strip("/")
        url = f"https://{domain}" if domain else ""
    return url.rstrip("/")


# ---------------------------------------------------------------- IP 備援入口（DNS 無法使用時）
#
# https://<IP>/ 是平台入口，https://<IP>:<連接埠>/ 是各專案（主機的 rallydrs ip-access；app.env 的 DR_IP_URL 是這個
# 執行個體自己的 IP 網址，專案另有 DR_PORTAL_IP_URL）。nginx 的 IP 站台把 Host 固定成「IP:連接埠」（入口只有 IP），
# 所以 request.host 等於 ip_host() 就是從 IP 連線。只有「依這次請求」的轉址（入口的 /go、登入頁、進入票、登出）
# 改用 IP 網址；通知、Teams、PDF 等用 PUBLIC_URL 的連結一律是網域。


def valid_ip_url(url):
    """https://<IPv4>[:<連接埠>]（沒有路徑、查詢、帳號）→ 正規化的網址（結尾沒有 /）；不合格時空字串。"""
    import ipaddress
    from urllib.parse import urlsplit

    url = (url or "").strip().rstrip("/")
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme != "https" or parts.path or parts.query or parts.fragment or parts.username or parts.password:
        return ""
    host = parts.hostname or ""
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        return ""
    if str(ip) != host or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
        return ""
    if port is not None and not (1 <= port <= 65535):
        return ""
    return f"https://{host}" + (f":{port}" if port and port != 443 else "")


def ip_url():
    """這個執行個體的 IP 備援網址（DR_IP_URL）；沒有開啟或格式不對時空字串。"""
    return valid_ip_url(_config("DR_IP_URL"))


def portal_ip_url():
    """平台入口的 IP 備援網址：入口是 DR_IP_URL，專案是 DR_PORTAL_IP_URL；沒有時空字串。"""
    return ip_url() if is_portal() else valid_ip_url(_config("DR_PORTAL_IP_URL"))


def ip_host():
    """IP 備援網址的「主機[:連接埠]」（request.host 的格式；443 不寫）；沒有開啟時空字串。"""
    url = ip_url()
    return url.split("://", 1)[1] if url else ""


def via_ip():
    """這次請求是從 IP 備援入口連線（request.host 是這個執行個體的 IP 網址）。"""
    from flask import has_request_context, request

    host = ip_host()
    return bool(host) and has_request_context() and (request.host or "").lower() == host


def host_variant():
    """這次請求的網址種類："ip"（IP 備援入口）或 "dom"（網域）。工作階段綁定這個值，不能拿到另一種網址使用。"""
    return "ip" if via_ip() else "dom"


def portal_url_here():
    """依這次請求的網址種類：從 IP 連線時是入口的 IP 網址（有設定時），否則是 portal_url()。
    轉到入口、入口登入頁、進入票的 iss 與 Origin 都用這個（網域與 IP 不混用）。"""
    if via_ip():
        url = portal_ip_url()
        if url:
            return url
    return portal_url()


def domain():
    """這台主機的網域（小寫，例如 drs.example.com.tw）：入口網址的主機名稱（專案 DR_PORTAL_URL、入口 DR_PORTAL_DOMAIN）；
    都沒有時從 PUBLIC_URL（https://<專案>.<網域>）去掉第一段；仍然沒有時為空字串。"""
    from urllib.parse import urlsplit

    try:
        host = urlsplit(portal_url()).hostname or ""
        if not host:
            host = (urlsplit(_config("PUBLIC_URL").strip()).hostname or "").partition(".")[2]
    except ValueError:
        return ""
    return host.lower().rstrip(".")


def host_conf_domain(path=None):
    """主機 host.conf 的 DOMAIN（小寫；讀不到時 None）。服務帳號可讀（0644）；測試以 DR_HOST_CONF 指定檔案。"""
    import re
    import shlex

    path = path or _config("DR_HOST_CONF") or HOST_CONF
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    value = None
    for line in lines:
        m = re.match(r"\s*DOMAIN=(.*)$", line)
        if m:
            try:
                parts = shlex.split(m.group(1), comments=True)
            except ValueError:
                parts = []
            value = parts[0] if parts else ""
    return value.lower().rstrip(".") if value is not None else None


def project():
    """專案代號（DR_PROJECT）；沒有 app context 時為空字串。"""
    if not has_app_context():
        return ""
    return current_app.config.get("DR_PROJECT") or ""


def project_name():
    """專案顯示名稱：DR_PROJECT_NAME；沒有設定時用文件格式設定檔的 identity.display_name，再沒有就用代號的大寫。"""
    if not has_app_context():
        return ""
    name = (current_app.config.get("DR_PROJECT_NAME") or "").strip()
    if not name and is_portal():
        return PORTAL_NAME
    if not name:
        prof = current_app.extensions.get("profile")
        name = (prof.identity.display_name or "").strip() if prof is not None else ""
    return name or project().upper()


def site_title():
    """頁首、頁籤標題、通知用的完整名稱，例如「Rally_DailyReportSys · 專案名稱」。"""
    name = project_name()
    return f"{SYSTEM_NAME} · {name}" if name else SYSTEM_NAME


def unit(kind, p=None):
    """專案的 systemd 單元：web / ocr / ai / maint → rallydrs-web@cfxd；target → rallydrs@cfxd.target；
    upgrade → rallydrs-upgrade@cfxd.path（網頁升級的觸發器）。"""
    p = p or project()
    if kind == "target":
        return f"{HOST_SLUG}@{p}.target"
    if kind == "upgrade":
        return f"{HOST_SLUG}-upgrade@{p}.path"
    return f"{HOST_SLUG}-{kind}@{p}"


def services(p=None):
    """這個專案的網頁、OCR、AI、維護服務；平台入口是網頁、維護服務與內部 API 服務（沒有 OCR、AI）。"""
    if (p or project()) == PORTAL_CODE and (p is not None or is_portal()):
        return (unit("web", PORTAL_CODE), unit("maint", PORTAL_CODE), PORTAL_API_UNIT)
    return tuple(unit(k, p) for k in ("web", "ocr", "ai", "maint"))


def os_user(p=None):
    """專案的系統帳號與群組（各專案獨立，不是 www-data）。"""
    return f"{HOST_SLUG}_{p or project()}"


def env_file(p=None):
    return f"/etc/{HOST_SLUG}/{p or project()}/app.env"


def host_cmd(args, p=None):
    """主機管理指令，例如 host_cmd("restart") → sudo rallydrs --project cfxd restart。"""
    return f"sudo {HOST_SLUG} --project {p or project()} {args}"


def portal_host_cmd(args, p=None):
    """平台入口對一個專案的主機指令，例如 portal_host_cmd("enroll") → sudo rallydrs portal enroll --project cfxd。"""
    return f"sudo {HOST_SLUG} portal {args} --project {p or project()}"


def cookie_name(secure, p=None):
    """工作階段 cookie 名稱：HTTPS 時用 __Host- 前綴（瀏覽器保證 Secure、Path=/、沒有 Domain，
    其他子網域的專案無法設定或覆寫），否則 rallydrs_<專案>。"""
    base = f"{HOST_SLUG}_{p or project()}"
    return f"__Host-{base}" if secure else base


def download_name(what, ext, p=None):
    """下載檔名，例如 rallydrs-cfxd-sysinfo-20261209-1030.json。"""
    return f"{HOST_SLUG}-{p or project()}-{what}.{ext}"
