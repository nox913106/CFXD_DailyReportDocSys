"""平台入口（v5.2.0）：入口端（DR_KIND=portal）的程式與入口 / 專案共用的進入票格式（tickets）。

入口是同一套程式的另一個系統實例（實例代號 portal）：沒有文件格式設定檔，樣板用 app/portal/templates 覆蓋
（ChoiceLoader），所有藍圖照常註冊（重用的樣板 url_for 不會失敗），但只開放 PORTAL_ENDPOINTS 列出的頁面，
其餘一律 404（deny-by-default；tests/test_portal_app.py 逐一檢查 url_map）。
"""

import os

# 入口開放的頁面（其餘一律 404）。portal.* 是入口自己的頁面（卡片、/go、帳號管理、專案、代理權限總覽）。
# settings.* 只列入口後台的分頁（§9.3）。「通知」是發送與通知頁的入口版本（只有 Teams 與 M365 寄信，沒有
# SharePoint、日報 Mail 與其測試）；AI 設定沿用專案的分頁（預設關閉）；HTTPS 憑證在入口可以上傳（U6）。
PORTAL_ENDPOINTS = frozenset((
    "static", "favicon", "healthz", "csrf_token_refresh",
    "auth.login", "auth.admin_login", "auth.logout",
    "views.audit", "views.audit_retention", "views.audit_csv",
    # 主機救援連結（sudo rallydrs portal rescue-link，與專案相同的程式）
    "portal_entry.rescue", "portal_entry.rescue_use",
    # 系統狀態、AD 驗證、登入安全、平台緊急帳號、備份還原、HTTPS 憑證、系統資訊、版本紀錄
    "settings.index", "settings.health_run", "settings.health_config",
    "settings.ldap", "settings.ldap_test",
    "settings.login_security", "settings.login_unlock", "settings.session_revoke",
    "settings.local_create", "settings.local_password", "settings.local_disable",
    "settings.backup", "settings.backup_config", "settings.backup_now", "settings.backup_restore",
    "settings.backup_delete", "settings.backup_download", "settings.backup_bulk_delete", "settings.backup_bulk_download",
    "settings.tls", "settings.tls_upload", "settings.tls_self_signed",
    "settings.delivery", "settings.delivery_test_mail", "settings.delivery_test_teams", "settings.delivery_preview",
    "settings.ai", "settings.general", "settings.prompt", "settings.provider", "settings.delete_provider",
    "settings.move_provider", "settings.test_provider",
    "settings.sysinfo", "settings.sysinfo_json",
    "settings.versions", "settings.upgrade_now", "settings.upgrade_status",
))
PORTAL_PREFIXES = ("portal.",)

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")


def allowed(endpoint):
    """入口是否開放這個 endpoint（None = 網址不存在，交給 Flask 回 404 / 405）。"""
    if endpoint is None:
        return True
    return endpoint in PORTAL_ENDPOINTS or endpoint.startswith(PORTAL_PREFIXES)


def install(app):
    """入口（DR_KIND=portal）的組裝：樣板覆蓋、入口頁面、只開放 PORTAL_ENDPOINTS。
    在其他藍圖之前呼叫（/ 由入口的卡片頁處理，不是專案的戰情室）。"""
    from flask import abort, request
    from jinja2 import ChoiceLoader, FileSystemLoader

    app.jinja_loader = ChoiceLoader([FileSystemLoader(TEMPLATE_DIR), app.jinja_loader])
    app.jinja_env.globals["portal_allowed"] = allowed

    @app.context_processor
    def _portal_home():
        from .. import naming

        return {"PORTAL_HOME": naming.portal_url_here()}
    from .views import bp

    app.register_blueprint(bp)

    def _portal_allowlist():
        if not allowed(request.endpoint):
            abort(404)
        return None

    # 放在所有 before_request 的最前面：不開放的頁面在來源檢查與 CSRF 之前就是 404
    app.before_request_funcs.setdefault(None, []).insert(0, _portal_allowlist)
