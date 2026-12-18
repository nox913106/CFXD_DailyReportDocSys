import os
import re
import sys

from dotenv import load_dotenv
from flask import Flask, Request, request
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import MetaData
from werkzeug.routing import IntegerConverter

# 約束與索引的命名規則：Alembic 產生的名稱固定，日後的遷移才能用名稱修改或刪除
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

db = SQLAlchemy(metadata=MetaData(naming_convention=NAMING_CONVENTION))
migrate = Migrate()
csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "請先登入。"

PROJECT_RE = re.compile(r"^[a-z][a-z0-9]{1,15}$")
MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations")
# 這些指令要在資料庫結構還不是最新版時執行（建立 / 升級資料表、寫入主檔、從 SQLite 轉入、
# 升級失敗後從備份救援、升級前備份、主機指令讀取備份位置、健檢列出「結構版本」、升級前確認設定檔），
# 不檢查 Alembic 版本與設定檔綁定。
# backup / config-get 只用到每個版本都有的資料表（report、audit_log、alembic_version、app_setting）
PRE_HEAD_COMMANDS = ("db", "seed", "migrate-from-sqlite", "restore-backup", "backup", "config-get", "doctor-json",
                     "profile")


class _Request(Request):
    """單次上傳上限由「系統設定 → PDF 與上傳」決定（nginx 固定放寬到 sysconf.UPLOAD_CEILING_MB）。"""

    @property
    def max_content_length(self):
        from . import sysconf

        if self.path.startswith("/admin/settings/tutorials/") and _is_settings_admin():
            return sysconf.UPLOAD_CEILING_MB * 1024 * 1024  # 教學影片：上限是 nginx 的上限（只有已登入的系統管理員）
        try:
            return sysconf.max_upload_bytes()
        except Exception:  # 資料庫還沒建立等情況
            db.session.rollback()  # PostgreSQL：失敗的查詢之後交易必須先回復才能再用
            return super().max_content_length


def _is_settings_admin():
    """在讀取上傳內容之前判斷：這次請求是不是已登入的系統管理員（前台登入的管理員不算）。"""
    from flask import session
    from flask_login import current_user

    from .models import FRONT_ONLY

    try:
        return bool(session.get("_user_id")) and not session.get(FRONT_ONLY) and current_user.is_authenticated \
            and current_user.is_admin
    except Exception:  # noqa: BLE001
        db.session.rollback()
        return False


def _cli_command():
    """以 flask 指令執行時的子指令名稱（例如 flask --app wsgi db upgrade → "db"）；不是 flask 指令時為 None。"""
    argv0 = (sys.argv[0] if sys.argv else "") or ""
    if os.path.basename(argv0) != "flask" and not argv0.replace("\\", "/").endswith("flask/__main__.py"):
        return None
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--app", "-A", "--env-file", "-e"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a
    return None


def _process_role():
    """連線名稱（application_name）用的程序角色：web / ocr / ai / maint / pdf / cli。"""
    if os.environ.get("DR_ROLE"):
        return re.sub(r"[^a-z0-9_-]", "", os.environ["DR_ROLE"].lower())[:16] or "web"
    cmd = _cli_command()
    if cmd:
        return {"ocr-worker": "ocr", "ai-worker": "ai", "maint-worker": "maint"}.get(cmd, "cli")
    if sys.argv and (sys.argv[0].endswith("render_proc.py") or "app.pdf.render_proc" in sys.argv[:2]):
        return "pdf"
    return "web"


def _engine_options(url, project):
    if not url.startswith("postgresql"):
        return {}
    return {
        "pool_pre_ping": True,
        "pool_size": 5,
        "max_overflow": 5,
        "connect_args": {
            "application_name": f"rallydrs-{project}-{_process_role()}",
            "options": "-c lock_timeout=15s -c statement_timeout=0",
        },
    }


def create_app(config=None):
    """config：測試用的設定覆寫（例如 {"TESTING": True}），在任何檢查之前套用。"""
    config = dict(config or {})
    if os.environ.get("DR_NO_DOTENV") != "1":  # 測試設定 DR_NO_DOTENV=1，不讀開發者的 .env
        load_dotenv()
    debug = os.environ.get("FLASK_DEBUG") == "1"
    testing = bool(config.get("TESTING"))

    # 專案代號（每個專案一個獨立的系統實例）：正式環境由 systemd 單元設定 DR_PROJECT
    project = (os.environ.get("DR_PROJECT") or "").strip()
    if not project:
        if not (debug or testing):
            raise RuntimeError("沒有設定 DR_PROJECT（專案代號，例如 cfxd）：請用 rallydrs 指令安裝或在 app.env 設定後重新啟動")
        project = "dev"
    if not PROJECT_RE.match(project):
        raise RuntimeError(f"DR_PROJECT={project!r} 格式不正確：需 2～16 個字元，小寫英文字母開頭，只能用小寫英數字")
    # 系統種類：一般專案，或平台入口（v5.2.0，實例代號固定為 portal）；保留代號不能當專案代號
    from .naming import PORTAL_CODE, RESERVED_CODES

    kind = (os.environ.get("DR_KIND") or "project").strip().lower()
    if kind not in ("project", "portal"):
        raise RuntimeError(f"DR_KIND={kind!r} 不正確：只能是 project 或 portal")
    if kind == "portal" and project != PORTAL_CODE:
        raise RuntimeError(f"DR_KIND=portal 的實例代號必須是 {PORTAL_CODE}（目前是 {project}）")
    if kind == "project" and project in RESERVED_CODES:
        raise RuntimeError(f"DR_PROJECT={project} 是保留代號（{'、'.join(RESERVED_CODES)}），不能當專案代號")
    # 入口內部 API（rallydrs-portal-api.service，Unix socket）：同一套程式的另一個應用程式，只有 /v1/*（app/portal/api.py）
    api = os.environ.get("DR_PORTAL_API") == "1" or bool(config.get("DR_PORTAL_API"))
    if api and kind != "portal":
        raise RuntimeError("DR_PORTAL_API=1 只能用在平台入口（DR_KIND=portal）")

    # 文件格式設定檔：每個程序只載入一個，之後不能更換（DR_PROFILE / DR_PROFILE_DIR；
    # 未設定時用與專案代號同名的內建設定檔，見 app/profile）
    from . import profile

    # 平台入口沒有文件格式設定檔（不產生日報）：不載入、不比對資料庫綁定，Jinja 的 PROFILE 為 None
    prof = None if kind == "portal" else profile.select(config, project, debug or testing)

    # 資料目錄：正式環境是 /var/lib/rallydrs/<專案>/instance；開發模式未設定時用程式目錄下的 instance/
    instance_dir = (os.environ.get("DR_INSTANCE_DIR") or "").strip()
    if instance_dir:
        instance_dir = os.path.abspath(instance_dir)
    elif not (debug or testing):
        raise RuntimeError("沒有設定 DR_INSTANCE_DIR（資料目錄）：請在 app.env 設定後重新啟動")
    # 內部 API 沒有靜態檔
    app = Flask(__name__, instance_relative_config=True, instance_path=instance_dir or None,
                static_folder=None if api else "static")
    if not api:
        app.request_class = _Request
    os.makedirs(app.instance_path, exist_ok=True)

    url = os.environ.get("DATABASE_URL", "")
    if url.startswith("sqlite"):
        raise RuntimeError("v5 起不再支援 SQLite 資料庫：DATABASE_URL 必須是 PostgreSQL"
                           "（postgresql+psycopg:///rallydrs_<專案>?host=/var/run/postgresql）。"
                           "舊資料請用 rallydrs migrate-legacy 轉換")
    if not url.startswith("postgresql"):
        raise RuntimeError("沒有設定 DATABASE_URL 或格式不正確：必須是 PostgreSQL"
                           "（postgresql+psycopg:///rallydrs_<專案>?host=/var/run/postgresql）")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]  # 一律使用 psycopg 3

    app.config.update(
        DR_PROJECT=project,
        DR_KIND=kind,
        # 平台入口（v5.2.0）：專案端是入口網址、入口公鑰檔、入口內部 API socket；入口端是網域、私鑰與專案登記資料夾
        DR_PORTAL_URL=(os.environ.get("DR_PORTAL_URL") or "").strip(),
        DR_PORTAL_PUBKEY_FILE=(os.environ.get("DR_PORTAL_PUBKEY_FILE") or "").strip(),
        DR_PORTAL_SOCKET=(os.environ.get("DR_PORTAL_SOCKET") or "").strip(),
        DR_PORTAL_DOMAIN=(os.environ.get("DR_PORTAL_DOMAIN") or "").strip(),
        DR_PORTAL_KEYS_DIR=(os.environ.get("DR_PORTAL_KEYS_DIR") or "").strip(),
        DR_PORTAL_REGISTRY_DIR=(os.environ.get("DR_PORTAL_REGISTRY_DIR") or "").strip(),
        # IP 備援入口（主機的 rallydrs ip-access）：這個執行個體的 https://<IP>[:<連接埠>]，專案另有入口的 IP 網址
        DR_IP_URL=(os.environ.get("DR_IP_URL") or "").strip(),
        DR_PORTAL_IP_URL=(os.environ.get("DR_PORTAL_IP_URL") or "").strip(),
        # 入口：nginx 寫入的未知子網域紀錄（app/portal/unknown_hosts.py；空白 = /var/log/rallydrs/unknown-host.log）
        DR_UNKNOWN_HOST_LOG=(os.environ.get("DR_UNKNOWN_HOST_LOG") or "").strip(),
        # 主機的 host.conf（網域；健康檢查比對 app.env 的網址用。空白 = /etc/rallydrs/host.conf）
        DR_HOST_CONF=(os.environ.get("DR_HOST_CONF") or "").strip(),
        DR_PROJECT_NAME=os.environ.get("DR_PROJECT_NAME", ""),
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        SQLALCHEMY_DATABASE_URI=url,
        SQLALCHEMY_ENGINE_OPTIONS=_engine_options(url, project),
        AUTH_MODE=os.environ.get("AUTH_MODE", "ldap"),
        LDAP_URL=os.environ.get("LDAP_URL", ""),
        AD_DOMAIN=os.environ.get("AD_DOMAIN", ""),
        LDAP_BASE_DN=os.environ.get("LDAP_BASE_DN", ""),
        LDAP_REQUIRED_GROUP=os.environ.get("LDAP_REQUIRED_GROUP", ""),
        LDAP_CA_CERT=os.environ.get("LDAP_CA_CERT", ""),
        UPLOAD_DIR=os.environ.get("UPLOAD_DIR", os.path.join(app.instance_path, "uploads")),
        MAX_CONTENT_LENGTH=int(os.environ.get("MAX_UPLOAD_MB", "20")) * 1024 * 1024,
        PDF_TEMPLATE_XLSX=os.environ.get("PDF_TEMPLATE_XLSX")
        or os.path.join(app.instance_path, "templates", "checklist.xlsx"),
        FONT_DIR=os.environ.get("FONT_DIR") or os.path.join(app.instance_path, "fonts"),
        # 檢查結果.md 匯出位置的預設值；實際位置在「系統設定」頁設定
        CHECK_MD_DIR=os.environ.get("CHECK_MD_DIR", os.path.join(app.instance_path, "check_reports")),
        # 備份位置的預設值；實際位置在「系統設定 → 備份還原」設定
        BACKUP_DIR=os.environ.get("DR_BACKUP_DIR", ""),
        PUBLIC_URL=os.environ.get("PUBLIC_URL", ""),  # 通知中的日報連結：https://<專案>.<網域>（主機 host.conf 的 DOMAIN）
    )
    # Cookie：每個專案在自己的子網域（<專案>.<網域>），cookie 名稱含專案代號、不設 Domain。
    # 部署在 HTTPS（nginx）後方時只經 HTTPS 傳送，並用 __Host- 前綴：瀏覽器保證 Secure、Path=/、沒有 Domain，
    # 其他專案的子網域無法設定或覆寫這個 cookie
    secure = os.environ.get("COOKIE_SECURE") == "1"
    from .naming import cookie_name

    app.config.update(
        SESSION_COOKIE_NAME=cookie_name(secure, project),
        REMEMBER_COOKIE_NAME=cookie_name(secure, project) + "_remember",
        SESSION_COOKIE_SECURE=secure,
        REMEMBER_COOKIE_SECURE=secure,
        SESSION_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_DOMAIN=None,
        REMEMBER_COOKIE_DOMAIN=None,
        SESSION_COOKIE_PATH="/",
        REMEMBER_COOKIE_PATH="/",
    )
    app.config.update(config)
    if prof is None:
        app.extensions["profile"] = None
        app.config.update(DR_PROFILE="", DR_PROFILE_SHA="")
        app.jinja_env.globals["PROFILE"] = None
    else:
        profile.attach(app, prof)  # app.extensions["profile"]、DR_PROFILE / DR_PROFILE_SHA、Jinja 的 PROFILE
    if not api:
        os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    if os.environ.get("BEHIND_PROXY") == "1" and not api:
        # nginx 反向代理：信任一層 X-Forwarded-For / X-Forwarded-Proto（取得真實 IP 與 https）
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    token = (os.environ.get("DR_PROXY_TOKEN") or "").strip()
    if token and not api:  # 內部 API 只聽 Unix socket（對方由 SO_PEERCRED 辨識），不經 nginx
        # 最外層：沒有 nginx 代理權杖的請求在信任任何 X-Forwarded-* 之前就拒絕
        app.wsgi_app = _require_proxy_token(app.wsgi_app, token)

    if api:
        # 內部 API 不發 cookie，不需要入口網頁簽署 cookie 的 SECRET_KEY：不保留在程序中
        # （服務檔另以 UnsetEnvironment=SECRET_KEY 不傳入），改用每個程序隨機的值
        import secrets

        os.environ.pop("SECRET_KEY", None)
        app.config["SECRET_KEY"] = secrets.token_hex(32)
    # SECRET_KEY 簽署 session cookie：用預設值或太短，任何人都能偽造登入狀態，正式環境拒絕啟動
    debug = app.debug or debug
    sk = app.config["SECRET_KEY"] or ""
    if not debug and (sk in ("dev-only-change-me", "請改成一段很長的隨機字串") or len(sk) < 16):
        raise RuntimeError("SECRET_KEY 使用預設值或太短：在 .env 設定 SECRET_KEY=$(openssl rand -hex 32) 後重新啟動")

    # dev 模式會讓任何帳號登入，正式環境必須用 ldap
    if app.config["AUTH_MODE"] == "dev" and not debug:
        raise RuntimeError("AUTH_MODE=dev 只能在開發模式 (FLASK_DEBUG=1) 下使用")
    if app.config["AUTH_MODE"] == "portal":
        _check_portal_config(app.config)
    if api:
        from .portal.api import build

        return build(app, debug)

    db.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR, compare_type=True, render_as_batch=False)
    from . import guards

    guards.install(db)  # 寫入前截斷過長字串、移除 NUL 字元
    from . import security

    security.install_origin_check(app)  # 跨站（含其他專案子網域）送來的 POST 等請求一律 403，在 CSRF 檢查之前
    csrf.init_app(app)
    login_manager.init_app(app)

    security.install()  # 角色 / 密碼變更時撤銷工作階段
    _security_headers(app)

    @login_manager.unauthorized_handler
    def _unauthorized():
        # 後台（/admin/...）未登入時到後台登入頁，其餘到前台登入頁
        from flask import flash, redirect, request, url_for

        from . import naming

        if naming.portal_auth():  # 平台入口登入：回入口重新進入（後台頁面以後台身分）
            from .portal_entry import reenter

            return reenter(bo=request.path.startswith("/admin"))
        target = "auth.admin_login" if request.path.startswith("/admin") else "auth.login"
        if target == "auth.login":
            flash(login_manager.login_message, login_manager.login_message_category)
        if naming.is_portal():  # 入口：要回去的頁面存在 session，登入頁的網址不帶查詢字串
            from .portal.views import remember_path

            if request.method == "GET":
                remember_path(request.full_path.rstrip("?"))
            return redirect(url_for(target), 303)
        nxt = request.full_path.rstrip("?") if request.method == "GET" else None
        return redirect(url_for(target, next=nxt) if nxt else url_for(target))

    # 網址中的整數（<int:id>）限制在 PostgreSQL integer 範圍內：超出範圍的 id 是 404，不會送進資料庫變成 500
    app.url_map.converters["int"] = _Int4Converter

    from . import models

    if kind == "portal":  # 入口：樣板覆蓋、入口頁面（/ 是專案卡片）、只開放 PORTAL_ENDPOINTS（在其他藍圖之前）
        from .portal import install as install_portal

        install_portal(app)
    from .auth import bp as auth_bp
    from .editors import bp as editors_bp
    from .images import bp as images_bp
    from .views import bp as main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(editors_bp)
    app.register_blueprint(images_bp)
    from .tutorials import bp as tutorials_bp

    app.register_blueprint(tutorials_bp)
    from .settings_views import bp as settings_bp

    app.register_blueprint(settings_bp)
    from .items_views import bp as items_bp
    from .import_views import bp as import_bp

    app.register_blueprint(items_bp)
    app.register_blueprint(import_bp)
    from . import portal_entry

    app.register_blueprint(portal_entry.bp)
    csrf.exempt(portal_entry.enter)  # 唯一不檢查 CSRF token 的頁面（見 security.PORTAL_ENTER_ENDPOINT）
    _portal_hooks(app)

    @app.url_defaults
    def _static_version(endpoint, values):
        """靜態檔網址加上 ?v=修改時間：升級後瀏覽器一定拿到新的 CSS / JS，不會用到快取的舊檔（nginx 快取 7 天）。"""
        if endpoint == "static" and "v" not in values:
            path = os.path.join(app.static_folder, values.get("filename", ""))
            if os.path.isfile(path):
                values["v"] = int(os.path.getmtime(path))

    @app.before_request
    def _viewer_only_archive():
        """訪客（guest）只能看歡迎頁；檢視者（viewer）只能看正式文件下載頁、已結案的正式 PDF 與原始圖檔。其餘一律禁止。"""
        from flask import abort, redirect, url_for
        from flask_login import current_user

        ep = request.endpoint or ""
        if ep in ("static", "favicon") or kind == "portal":  # 入口的角色只有 admin / member
            return None
        if not getattr(current_user, "is_authenticated", False) or current_user.role not in ("viewer", "guest"):
            return None
        if ep.startswith("portal_entry."):
            return None
        if current_user.role == "guest":
            if ep in ("static", "views.welcome") or ep.startswith("auth."):
                return None
            if request.method == "GET":
                return redirect(url_for("views.welcome"))
            abort(403)
        if ep in ("static", "views.archive", "views.final_pdf", "views.warroom", "views.pdf_view", "views.report_images",
                  "views.report_images_zip", "images.show") or ep.startswith(("auth.", "tutorials.")):
            return None
        if ep == "views.index":
            return redirect(url_for("views.warroom"))
        abort(403)

    @app.after_request
    def _refresh_health(resp):
        """系統管理員在設定頁變更任何設定後，健康檢查結果跟著更新（由維護服務在背景執行）。"""
        from flask import g

        if (request.method == "POST" and request.path.startswith("/admin/") and resp.status_code < 400
                and request.endpoint != "settings.health_run" and not g.get("gate_denied")):
            from . import maint

            try:
                maint.request_health()
                db.session.commit()
            except Exception:
                db.session.rollback()
        return resp

    from . import ai, ocr

    app.jinja_env.globals.update(STATUS_LABELS=models.STATUS_LABELS, RESULT_LABELS=models.RESULT_LABELS,
                                 REVIEW_ACTION_LABELS=models.REVIEW_ACTION_LABELS,
                                 ocr_status=ocr.status_for, ocr_clock=ocr.clock_of, ocr_regions_text=ocr.regions_text)
    app.jinja_env.filters["ai_html"] = ai.md_to_html
    from .doctor import LEVEL_LABELS

    app.jinja_env.globals["LEVEL_LABELS"] = LEVEL_LABELS
    app.jinja_env.globals["COPYRIGHT_YEAR"] = 2026
    from . import naming

    # 系統名稱 Rally_DailyReportSys，旁邊顯示專案名稱（DR_PROJECT_NAME）
    app.jinja_env.globals.update(SYSTEM_NAME=naming.SYSTEM_NAME, GITHUB_URL=naming.GITHUB_URL)

    @app.context_processor
    def _names():
        return {"PROJECT_NAME": naming.project_name(), "SITE_TITLE": naming.site_title(),
                "MAINT_UNIT": naming.unit("maint"), "PORTAL_AUTH": naming.portal_auth(), "IS_PORTAL": naming.is_portal(),
                "PORTAL_URL": naming.portal_url_here() if naming.portal_auth() else ""}
    from .approval import can_delete_official

    app.jinja_env.globals["can_delete_official"] = can_delete_official

    @app.context_processor
    def _app_version():
        """頁末顯示的程式版本（第一次需要時讀 .git，之後沿用；升級後服務會重啟）。"""
        if "APP_VERSION" not in app.config:
            from .backup import semver, version

            try:
                v, c = semver(), (version() or "")[:7]
            except Exception:  # noqa: BLE001
                v, c = "", ""
            app.config["APP_VERSION"] = f"v{v}" if v else (c or "dev")
            app.config["APP_COMMIT"] = c
        return {"APP_VERSION": app.config["APP_VERSION"], "APP_COMMIT": app.config["APP_COMMIT"]}

    @app.context_processor
    def _tutorial_hint():
        """第一次進入專案（或有新的教學影片）時，每一頁上方提示先看教學影片；關閉或打開教學頁後不再提示。"""
        from flask_login import current_user

        if kind == "portal" or not getattr(current_user, "is_authenticated", False) \
                or (request.endpoint or "").startswith("tutorials.") or request.method != "GET":
            return {}
        try:
            from .tutorials import hint

            return {"tutorial_hint": hint(current_user)}
        except Exception:  # noqa: BLE001  資料表還沒建立等情況：不提示
            db.session.rollback()
            return {}

    @app.context_processor
    def _admin_alert():
        """系統管理員每一頁都看得到最近一次自動健康檢查的失敗項目。"""
        from flask_login import current_user

        from . import sysconf

        if not getattr(current_user, "is_authenticated", False) or not current_user.is_admin:
            return {}
        try:
            last = sysconf.get("health_last") or {}
        except Exception:
            db.session.rollback()
            return {}
        severe = [i for i in last.get("items", []) if i.get("status") in ("alert", "danger", "fail")]
        return {"health_alert": {"at": last.get("at", ""), "items": severe} if severe else None}
    app.jinja_env.tests["ocr_is"] = lambda img, code, day: ocr.status_for(img, day)[0] == code

    # 不在啟動時建立資料表或寫入資料：結構由 Alembic 管理（flask db upgrade），主檔由 flask seed 寫入。
    # 這裡只確認資料庫結構是最新版、資料庫屬於這個設定檔（只讀），否則拒絕啟動（PRE_HEAD_COMMANDS 除外）
    if not app.config.get("DR_SKIP_DB_CHECK") and _cli_command() not in PRE_HEAD_COMMANDS:
        from .dbcheck import verify_head

        with app.app_context():
            verify_head()
            if prof is not None:
                profile.check_binding()

    from . import errors

    errors.install(app)  # 403 / 404 的中文說明頁（背景請求回 JSON）；入口內部 API 在上面已回傳，不受影響
    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def _csrf_error(e):
        """頁面開太久（CSRF token 預設 1 小時過期）或登入已失效時送出表單。

        自動儲存收到 JSON，app.js 會換新 token 再送一次；一般送出顯示說明頁，
        畫面上的內容已暫存在瀏覽器，回到上一頁即可還原後再儲存。"""
        from flask import jsonify, render_template

        if request.headers.get("X-Autosave") == "1" or request.accept_mimetypes.best == "application/json":
            return jsonify(ok=False, error="csrf", detail=e.description), 400
        return render_template("csrf_expired.html", reason=e.description), 400

    from sqlalchemy.exc import DataError

    @app.errorhandler(DataError)
    def _data_error(e):
        """PostgreSQL 拒絕的值（例如表單送來超出 integer 範圍的 id）：回復交易，回 400 而不是 500。"""
        from flask import jsonify

        db.session.rollback()
        app.logger.warning("資料庫拒絕輸入的值（%s %s）：%s", request.method, request.path, str(e.orig)[:200])
        if request.accept_mimetypes.best == "application/json":
            return jsonify(ok=False, error="bad_value"), 400
        return "輸入的值超出範圍或格式不正確，請回上一頁確認後再送出。", 400, {"Content-Type": "text/plain; charset=utf-8"}

    @app.get("/csrf-token")
    def csrf_token_refresh():
        """自動儲存遇到 token 過期時取得新的 token（需要登入；未登入時回 401，不轉到登入頁）。"""
        from flask import jsonify
        from flask_login import current_user
        from flask_wtf.csrf import generate_csrf

        if not getattr(current_user, "is_authenticated", False):
            return jsonify(ok=False, error="login"), 401
        return jsonify(ok=True, csrf=generate_csrf())

    @app.get("/favicon.ico")
    def favicon():
        """瀏覽器自動要求的網站圖示（專案的靜態檔經由程式送出，入口模式由 access_gate 檢查 cookie）。"""
        from flask import send_from_directory

        return send_from_directory(app.static_folder, "logo.png", mimetype="image/png")

    @app.after_request
    def _static_cache(resp):
        """有版本參數（?v=修改時間）的靜態檔：瀏覽器快取 7 天（升級後網址改變，一定拿到新檔）。
        第三方套件（vendor/，例如 PDF 檢視器由 JavaScript 載入、沒有版本參數的 worker 與字型）：同樣 7 天
        （與以前 nginx 直接送出時的 expires 7d 相同；套件只在升級時更換）。"""
        vendor = request.endpoint == "static" and str((request.view_args or {}).get("filename", "")).startswith("vendor/")
        if (request.endpoint in ("static", "favicon") and (request.args.get("v") or vendor)
                and resp.status_code == 200):
            resp.headers["Cache-Control"] = "public, max-age=604800"
        return resp

    @app.get("/healthz")
    def healthz():
        """部署檢查用：不需登入，只回報資料庫是否可用與專案代號，不含任何資料。只接受本機（127.0.0.1、::1）連線，
        其他來源 404（入口模式的專案由 access_gate 先轉到入口並記錄）。"""
        from flask import abort
        from sqlalchemy import text

        from . import security as _security

        if not _security.is_loopback(_security.client_ip()):
            abort(404)

        project = app.config["DR_PROJECT"]  # 主機指令確認連到的是這個專案（不是別的專案的連接埠）
        extra = {}
        if kind == "portal":
            extra = {"kind": "portal"}
        elif app.config.get("DR_PORTAL_URL"):  # 已設定平台入口的主機：回報接受的進入票版本與登入方式
            from .portal.client import PROTOCOLS

            extra = {"portal_protocols": list(PROTOCOLS), "auth_mode": app.config["AUTH_MODE"]}
        if request.headers.get("X-Rallydrs-Doctor") == "1":
            # 主機 doctor 檢查 IP 備援站台的 cookie 隔離：只回報收到的 cookie 名稱（不含內容）
            extra["cookies"] = sorted(request.cookies.keys())[:20]
        try:
            db.session.execute(text("SELECT 1"))
            return {"status": "ok", "project": project, **extra}
        except Exception:
            db.session.rollback()
            return {"status": "error", "project": project, **extra}, 503

    from .cli import register_cli, register_platform_admin_cli, register_portal_cli, register_portal_kind_cli

    register_cli(app)
    register_portal_cli(app)
    register_platform_admin_cli(app)  # 專案也註冊：執行時說明只能在平台入口使用
    if kind == "portal":
        register_portal_kind_cli(app)

    if kind != "portal":
        # 直接訪問一律轉到入口（AUTH_MODE=portal）：放在所有 before_request 的最前面（來源檢查、CSRF、入口確認、
        # 各頁面的登入檢查之前；沒有對應頁面的 404 / 405 也會經過）。ldap 模式時什麼都不做
        from . import access_gate

        app.before_request_funcs.setdefault(None, []).insert(0, access_gate.gate)
        app.after_request(access_gate.ensure_mark)

    return app


class _Int4Converter(IntegerConverter):
    """<int:...>：上限是 PostgreSQL integer（int4）的最大值，超出時不符合路由（404）。"""

    def __init__(self, map, *args, **kwargs):  # noqa: A002  與 werkzeug 相同的參數名稱
        kwargs.setdefault("max", 2 ** 31 - 1)
        super().__init__(map, *args, **kwargs)


PROXY_TOKEN_HEADER = "X-Rallydrs-Proxy"


def _require_proxy_token(wsgi_app, token):
    """只接受經由 nginx 送來的請求（DR_PROXY_TOKEN，安裝腳本產生，只有 root 與本專案帳號讀得到）。

    gunicorn 聽在 127.0.0.1:<連接埠>，同一台主機的任何帳號（包括其他專案的服務帳號）都連得到；
    直接連線可以繞過 nginx 的登入限速與 /healthz 限制，並偽造 X-Forwarded-For / Host / Proto。
    nginx 每個請求都帶上這個專案的權杖（proxy_set_header 覆蓋使用者送來的同名標頭），沒有或不符一律 403。
    權杖檢查後從請求中移除，應用程式看不到。"""
    import hmac

    want = token.encode()
    key = "HTTP_" + PROXY_TOKEN_HEADER.upper().replace("-", "_")

    def wrapped(environ, start_response):
        got = environ.pop(key, "")
        if not hmac.compare_digest(got.encode("latin-1", "replace"), want):
            start_response("403 Forbidden", [("Content-Type", "text/plain; charset=utf-8"), ("Cache-Control", "no-store")])
            return ["只接受經由 nginx 的連線。\n".encode()]
        return wsgi_app(environ, start_response)

    return wrapped


CSP = ("default-src 'self'; script-src 'self' 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src 'self' data: blob:; worker-src 'self' blob:; connect-src 'self'; "
       "frame-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")


def _csp(nonce):
    """HTML 頁面的 CSP。瀏覽器對表單送出後的每一次轉址也檢查 form-action，只允許 'self' 時 Chromium 擋下跨站的轉址，
    畫面停在原頁、看起來像沒有反應：
    - 專案（入口登入）另外允許入口的網址：登出（POST /logout → 303 入口 /login?m=bye）、工作階段過期後送出的表單（閘門 303 到入口）。
    - 入口另外允許 https://*.<入口網域>（只有這個網域下的專案）：登入表單送出 → /go/<專案>（沒有 n）→ 303 專案的 /portal/enter?g=。
    - IP 備援入口：入口從 IP 連線時允許 https://<IP>:*（各專案的 IP 連接埠）；專案從 IP 連線時允許入口的 IP 網址。"""
    from . import naming

    csp = CSP.format(nonce=nonce)
    portal = naming.portal_url_here()
    if not portal:
        return csp
    if naming.is_portal():
        # 入口：登入表單送出後可能經 /go/<專案>（沒有 n：Teams 連結、卡片書籤）直接 303 到專案的 /portal/enter?g=
        if naming.via_ip():
            allow = portal + ":*"
        else:
            allow = "https://*." + portal.split("://", 1)[1]
    elif naming.portal_auth():
        allow = portal
    else:
        return csp
    return csp.replace("form-action 'self';", f"form-action 'self' {allow};")


def _security_headers(app):
    """OWASP A05（安全設定錯誤）：每個回應加上安全標頭；HTML 頁面另加 CSP（只允許本站與帶 nonce 的 script，
    即使有人塞進 <script> 或 onclick 也不會執行）與不快取（登出後按上一頁看不到內容）。
    PDF、圖片等不加 CSP：報告頁用 iframe 內嵌 PDF 檢視器。"""
    import secrets

    from flask import g, request

    def nonce():
        if "csp_nonce" not in g:
            g.csp_nonce = secrets.token_urlsafe(16)
        return g.csp_nonce

    app.jinja_env.globals["csp_nonce"] = nonce

    @app.after_request
    def _headers(resp):
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "SAMEORIGIN")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
        if resp.mimetype == "text/html":
            # 入口的進入頁（/go/<專案>）自己指定：form-action 只允許該專案的網址（見 portal.views.go）
            h["Content-Security-Policy"] = g.get("csp_override") or _csp(nonce())
        if resp.mimetype in ("text/html", "application/json"):
            h["Cache-Control"] = "no-store"
            h.pop("Expires", None)
        return resp


def _check_portal_config(cfg):
    """AUTH_MODE=portal：入口網址（https、沒有路徑）、入口公鑰檔（至少一把有效的公鑰）與入口 socket 都要設定，否則拒絕啟動。"""
    from urllib.parse import urlsplit

    msg = ("AUTH_MODE=portal 需要 DR_PORTAL_URL、DR_PORTAL_PUBKEY_FILE、DR_PORTAL_SOCKET；"
           f"請執行 sudo rallydrs --project {cfg.get('DR_PROJECT')} portal-enable")
    if cfg.get("DR_KIND") == "portal":
        raise RuntimeError("平台入口本身（DR_KIND=portal）不能使用 AUTH_MODE=portal")
    url = cfg.get("DR_PORTAL_URL") or ""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.path not in ("", "/") or parts.query or parts.fragment \
            or parts.username or parts.password:
        raise RuntimeError(f"{msg}（DR_PORTAL_URL={url!r} 必須是 https://<網域>，不含路徑）")
    from .portal import tickets

    try:
        tickets.load_pubkeys(cfg.get("DR_PORTAL_PUBKEY_FILE") or "")
    except tickets.KeyFileError as e:
        raise RuntimeError(f"{msg}（{e}）") from None
    if not cfg.get("DR_PORTAL_SOCKET"):
        raise RuntimeError(f"{msg}（沒有設定 DR_PORTAL_SOCKET）")
    cfg["DR_PORTAL_URL"] = url.rstrip("/")


# 平台入口登入（AUTH_MODE=portal）時不提供的頁面：AD 驗證、登入安全、本機緊急帳號（都移到入口）。回 404
PORTAL_DENY = frozenset((
    "settings.ldap", "settings.ldap_test", "settings.login_security", "settings.login_unlock", "settings.session_revoke",
    "settings.local_create", "settings.local_password", "settings.local_disable",
))
PORTAL_DENY_POST = frozenset(("views.users",))  # 專案成員頁唯讀


def _portal_hooks(app):
    """AUTH_MODE=portal：移到入口的頁面一律 404；每個請求先載入使用者（向入口確認工作階段），
    入口說無效 → 回入口重新進入；入口連不上且超過寬限期 → 503。"""
    from flask import abort, g, jsonify, render_template, request

    from . import naming

    @app.before_request
    def _portal_gate():
        if not naming.portal_auth():
            return None
        ep = request.endpoint or ""
        if ep in PORTAL_DENY or (ep in PORTAL_DENY_POST and request.method != "GET"):
            abort(404)
        if ep in ("static", "favicon", "healthz") or ep.startswith("portal_entry."):
            return None
        from flask_login import current_user

        from .portal_entry import reenter

        authenticated = current_user.is_authenticated  # 載入使用者：security.session_valid 向入口確認
        if g.get("portal_down"):
            if request.accept_mimetypes.best == "application/json" or request.headers.get("X-Requested-With"):
                return jsonify(ok=False, error="入口暫時無法確認登入狀態，請稍後再試。"), 503
            return render_template("notice.html", title="入口暫時無法使用",
                                   message="入口暫時無法確認登入狀態，請稍後再試。",
                                   button=("重試", request.full_path.rstrip("?") if request.method == "GET" else "/")), 503
        revoked = g.get("portal_revoked")
        if revoked and not authenticated:
            return reenter(bo=revoked["bo"], changed=True)
        return None
