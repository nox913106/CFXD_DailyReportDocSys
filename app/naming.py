"""系統名稱、專案名稱與主機上的命名（服務單元、設定檔、cookie）。

一台主機可以放多個專案，每個專案是完全獨立的系統實例（DR_PROJECT，例如 cfxd、te）。
畫面上的系統名稱一律是 Rally_DailyReportSys，旁邊顯示專案名稱（DR_PROJECT_NAME，沒有設定時用文件格式設定檔的
identity.display_name）。
注意：日報的「文件內容」（文件編號、PDF 標題與檔名、Mail 主旨預設值、封面文字）由文件格式設定檔決定，不屬於系統名稱。
"""

from flask import current_app, has_app_context

SYSTEM_NAME = "Rally_DailyReportSys"
HOST_SLUG = "rallydrs"  # 主機上的指令、帳號、服務、資料夾都用這個前綴
DOMAIN = "drs.rallytech.com.tw"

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
