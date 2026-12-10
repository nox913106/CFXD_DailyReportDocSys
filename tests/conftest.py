"""測試共用設定：每個測試一個獨立的 PostgreSQL 資料庫。

- 整個測試階段只建一次範本資料庫（alembic upgrade head + flask seed），
  每個需要資料庫的測試用 CREATE DATABASE t_<uuid> TEMPLATE <範本> 複製一份（很快），測試結束 DROP … WITH (FORCE)。
- 資料目錄、上傳、備份等一律指到 tmp_path，測試不會寫入程式目錄的 instance/；也不讀開發者的 .env。
- PostgreSQL 預設用本機 socket（/var/run/postgresql，peer 驗證）；可用 DR_TEST_PG_HOST 指定其他 socket 目錄或主機。
"""

import os
import sys
import uuid

import psycopg
import pytest
from psycopg import sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PG_HOST = os.environ.get("DR_TEST_PG_HOST", "/var/run/postgresql")

# 開發者環境或 .env 可能設定的變數：測試一律清掉，各測試需要時自己設定
_CLEAR_ENV = (
    "DATABASE_URL", "UPLOAD_DIR", "AUTH_MODE", "PDF_TEMPLATE_XLSX", "FONT_DIR", "CHECK_MD_DIR", "DR_BACKUP_DIR",
    "LDAP_URL", "AD_DOMAIN", "LDAP_BASE_DN", "LDAP_REQUIRED_GROUP", "LDAP_CA_CERT", "PUBLIC_URL", "COOKIE_SECURE",
    "BEHIND_PROXY", "MAX_UPLOAD_MB", "SECRET_KEY", "FLASK_DEBUG", "DR_PROJECT", "DR_PROJECT_NAME", "DR_INSTANCE_DIR",
    "DR_ROLE", "DR_PROXY_TOKEN", "DR_PROFILE", "DR_PROFILE_DIR", "DR_PROFILE_EXPECT_SHA",
)
DEMO_PROFILE_DIR = os.path.join(ROOT, "tests", "profiles", "demo")


def pytest_configure(config):
    config.addinivalue_line("markers", "golden: PDF 黃金測試（新舊版程式產生的 PDF 與行為逐位元比對；pytest -m golden）")


def pg_url(name):
    return f"postgresql+psycopg:///{name}?host={PG_HOST}"


def admin_execute(statement):
    """以超級使用者連到 postgres 資料庫執行（CREATE / DROP DATABASE 不能在交易中）。"""
    with psycopg.connect(dbname="postgres", host=PG_HOST, autocommit=True) as conn:
        conn.execute(statement)


def create_database(name, template="template0"):
    stmt = sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(name), sql.Identifier(template))
    if template == "template0":  # 與正式環境相同：UTF8、C 排序（與舊版 SQLite 的 BINARY 排序一致）
        stmt = stmt + sql.SQL(" ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C.UTF-8'")
    admin_execute(stmt)


def drop_database(name):
    admin_execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def dispose_engines():
    """釋放所有 app 的連線池（DROP DATABASE 前；WITH (FORCE) 也會中斷殘留的連線）。"""
    from app import db

    for engines in list(getattr(db, "_app_engines", {}).values()):
        for engine in list(engines.values()):
            engine.dispose()


def profile_env(mp, profile="cfxd"):
    """選用文件格式設定檔：內建代號（cfxd）或 "demo"（tests/profiles/demo，以外部目錄載入）。"""
    mp.setenv("DR_PROFILE", profile)
    if profile == "demo":
        mp.setenv("DR_PROFILE_DIR", DEMO_PROFILE_DIR)
    else:
        mp.delenv("DR_PROFILE_DIR", raising=False)


def isolate_env(mp, base, profile="cfxd"):
    """清掉外部環境變數，資料目錄指到 base 底下；文件格式設定檔明確指定（預設 cfxd）。"""
    for k in _CLEAR_ENV:
        mp.delenv(k, raising=False)
    mp.setenv("DR_NO_DOTENV", "1")
    mp.setenv("DR_PROJECT", "test")
    profile_env(mp, profile)
    mp.setenv("DR_INSTANCE_DIR", str(base / "instance"))
    mp.setenv("UPLOAD_DIR", str(base / "uploads"))
    mp.setenv("CHECK_MD_DIR", str(base / "check_reports"))
    mp.setenv("DR_BACKUP_DIR", str(base / "backups"))
    mp.setenv("FONT_DIR", str(base / "instance" / "fonts"))
    mp.setenv("PDF_TEMPLATE_XLSX", str(base / "instance" / "templates" / "checklist.xlsx"))


def build_schema(url, base, seed=True, profile="cfxd"):
    """在空的資料庫執行 alembic upgrade head（與 flask db upgrade 相同），再執行 flask seed 的內容（綁定 profile）。"""
    import flask_migrate

    from app import create_app, db

    with pytest.MonkeyPatch.context() as mp:
        isolate_env(mp, base, profile)
        mp.setenv("FLASK_DEBUG", "1")
        mp.setenv("AUTH_MODE", "dev")
        mp.setenv("DATABASE_URL", url)
        app = create_app({"TESTING": True, "DR_SKIP_DB_CHECK": True})
        with app.app_context():
            flask_migrate.upgrade()
            if seed:
                from app.seed import run_seed

                run_seed()
            db.session.remove()
            db.engine.dispose()
    return app


@pytest.fixture(scope="session")
def pg_templates(tmp_path_factory):
    """每個文件格式設定檔一個範本資料庫（已升級到 head、寫入該設定檔的主檔並綁定），第一次用到時建立。
    回傳 get(profile) -> 範本資料庫名稱。"""
    names = {}

    def get(profile="cfxd"):
        if profile not in names:
            name = f"t_tpl_{profile}_{uuid.uuid4().hex[:12]}"
            create_database(name)
            try:
                build_schema(pg_url(name), tmp_path_factory.mktemp(f"pg_template_{profile}"), profile=profile)
            except BaseException:
                drop_database(name)
                raise
            names[profile] = name
        return names[profile]

    yield get
    dispose_engines()
    for name in names.values():
        drop_database(name)


@pytest.fixture(scope="session")
def pg_template(pg_templates):
    """整個測試階段共用的範本資料庫（cfxd）。"""
    return pg_templates("cfxd")


@pytest.fixture
def pg_database(pg_template):
    """這個測試專用的資料庫（從 cfxd 範本複製）；回傳 DATABASE_URL。"""
    name = f"t_{uuid.uuid4().hex}"
    create_database(name, template=pg_template)
    yield pg_url(name)
    dispose_engines()
    drop_database(name)


@pytest.fixture
def make_database(pg_templates):
    """make_database(profile="cfxd")：從該設定檔的範本複製一個這個測試專用的資料庫，回傳 DATABASE_URL。"""
    made = []

    def make(profile="cfxd"):
        name = f"t_{uuid.uuid4().hex}"
        create_database(name, template=pg_templates(profile))
        made.append(name)
        return pg_url(name)

    yield make
    dispose_engines()
    for name in made:
        drop_database(name)


@pytest.fixture
def empty_database():
    """空的資料庫（沒有任何資料表）；回傳 (名稱, DATABASE_URL)。"""
    name = f"t_{uuid.uuid4().hex}"
    create_database(name)
    yield name, pg_url(name)
    dispose_engines()
    drop_database(name)


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    isolate_env(monkeypatch, tmp_path)


@pytest.fixture
def app(tmp_path, monkeypatch, pg_database):
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", "test")
    monkeypatch.setenv("DATABASE_URL", pg_database)
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return app
