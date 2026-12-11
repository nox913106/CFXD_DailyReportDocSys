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


def _pg_server_major():
    """測試用 PostgreSQL 的主版本（Ubuntu 24.04 是 16、26.04 是 18）；連不上時當作 16（之後的測試會自己報錯）。"""
    try:
        with psycopg.connect(dbname="postgres", host=PG_HOST, connect_timeout=5) as c:
            return c.info.server_version // 10000
    except psycopg.Error:
        return 16


PG_MAJOR = _pg_server_major()
# 與資料庫相同版本的用戶端工具（pg_dump / pg_restore / psql）；DR_TEST_PG_BINDIR 可指定其他位置
PG_BIN = os.environ.get("DR_TEST_PG_BINDIR") or f"/usr/lib/postgresql/{PG_MAJOR}/bin"

# 開發者環境或 .env 可能設定的變數：測試一律清掉，各測試需要時自己設定
_CLEAR_ENV = (
    "DATABASE_URL", "UPLOAD_DIR", "AUTH_MODE", "PDF_TEMPLATE_XLSX", "FONT_DIR", "CHECK_MD_DIR", "DR_BACKUP_DIR",
    "LDAP_URL", "AD_DOMAIN", "LDAP_BASE_DN", "LDAP_REQUIRED_GROUP", "LDAP_CA_CERT", "PUBLIC_URL", "COOKIE_SECURE",
    "BEHIND_PROXY", "MAX_UPLOAD_MB", "SECRET_KEY", "FLASK_DEBUG", "DR_PROJECT", "DR_PROJECT_NAME", "DR_INSTANCE_DIR",
    "DR_ROLE", "DR_PROXY_TOKEN", "DR_PROFILE", "DR_PROFILE_DIR", "DR_PROFILE_EXPECT_SHA",
    "DR_KIND", "DR_PORTAL_URL", "DR_PORTAL_PUBKEY_FILE", "DR_PORTAL_SOCKET", "DR_PORTAL_DOMAIN", "DR_PORTAL_KEYS_DIR",
    "DR_PORTAL_REGISTRY_DIR", "DR_PORTAL_API", "DR_PORTAL_PEER_MAP", "DR_UNKNOWN_HOST_LOG", "DR_HOST_CONF",
)
DEMO_PROFILE_DIR = os.path.join(ROOT, "tests", "profiles", "demo")


@pytest.fixture(autouse=True)
def _no_host_conf(monkeypatch, tmp_path_factory):
    """這台機器的 /etc/rallydrs/host.conf（網域）不影響測試：健康檢查比對網域時讀 DR_HOST_CONF（預設不存在的檔案）。"""
    monkeypatch.setenv("DR_HOST_CONF", str(tmp_path_factory.getbasetemp() / "no-host.conf"))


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
    # 主機的 /etc/rallydrs/host.conf（網域）不影響測試：需要時各測試自己指定
    mp.setenv("DR_HOST_CONF", str(base / "no-host.conf"))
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


# ---------------------------------------------------------------- 平台入口（v5.2.0）：金鑰與進入票

PORTAL_TEST_URL = "https://drs.test"
PORTAL_TEST_IID = "test-install-id"


class PortalKeys:
    """測試用的入口金鑰：每個專案一組 Ed25519，寫成與主機相同的檔案配置。

    - <root>/portal/keys/<p>/<kid>.key（PKCS8 PEM）與 <root>/portal/keys/<p>/active（kid）：入口端
    - <root>/<p>/portal.pub（<kid> TAB <base64>）：專案端
    keys[p] → SimpleNamespace(kid, private, public, pub_file)；rotate(p) 產生新金鑰，portal.pub 新舊兩行並存。"""

    def __init__(self, root, projects=("t1", "t2")):
        self.root = root
        self.keys_dir = root / "portal" / "keys"
        self.keys = {}
        for p in projects:
            self.rotate(p, keep_old=False)

    def __getitem__(self, project):
        return self.keys[project]

    def pub_file(self, project):
        return self.root / project / "portal.pub"

    def rotate(self, project, keep_old=True):
        from types import SimpleNamespace

        from app.portal import tickets

        key, kid = tickets.generate()
        pdir = self.keys_dir / project
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / f"{kid}.key").write_bytes(tickets.private_pem(key))
        (pdir / "active").write_text(kid + "\n")
        pub = self.pub_file(project)
        pub.parent.mkdir(parents=True, exist_ok=True)
        lines = [tickets.public_line(key.public_key())]
        old = self.keys.get(project)
        if keep_old and old is not None:
            lines.append(tickets.public_line(old.public))
        pub.write_text("\n".join(lines) + "\n")
        self.keys[project] = SimpleNamespace(kid=kid, private=key, public=key.public_key(), pub_file=str(pub))
        return self.keys[project]


@pytest.fixture
def portal_keys(tmp_path):
    return PortalKeys(tmp_path / "portal_keys")


DROP = object()  # mint_ticket(..., claim=DROP)：票上不放這個欄位（負面測試）


def ticket_claims(project, now=None, state="test-state", **overrides):
    """有效的預設 claims；overrides 覆寫或新增欄位（值為 DROP 時刪除）。state 決定 nonce。"""
    import time

    from app.portal import tickets

    now = int(time.time()) if now is None else int(now)
    claims = {
        "typ": "enter", "iss": PORTAL_TEST_URL, "aud": project, "iid": PORTAL_TEST_IID, "iat": now, "exp": now + 30,
        "jti": tickets.new_jti(), "nonce": tickets.nonce_for(state), "sub": 1, "usr": "wang.xiaoming",
        "name": "王小明", "email": "wang.xiaoming@example.internal", "amr": "ad", "role": "first_line",
        "sa": False, "bo": False, "gver": 1, "psid": "psid-test-0001", "idle": 7200, "abs": now + 43200,
        "grace": 300,
    }
    for k, v in overrides.items():
        if v is DROP:
            claims.pop(k, None)
        else:
            claims[k] = v
    return claims


@pytest.fixture
def mint_ticket(portal_keys):
    """mint_ticket(project, key=None, **claims) → 票。key 預設是 portal_keys[project]（也可給另一個專案的金鑰
    或 (kid, 私鑰)）；claims 覆寫預設值（見 ticket_claims，含 now=、state=）。"""
    from app.portal import tickets

    def mint(project, key=None, **claims):
        k = portal_keys[project] if key is None else key
        kid, priv = (k if isinstance(k, tuple) else (k.kid, k.private))
        return tickets.sign(priv, kid, ticket_claims(project, **claims))

    mint.DROP = DROP
    return mint


# ---------------------------------------------------------------- 平台入口（v5.2.0）：專案以入口登入（AUTH_MODE=portal）


def make_project_portal_app(monkeypatch, tmp_path, db_url, portal_keys, code="t1"):
    """專案 <code>，AUTH_MODE=portal，入口網址 https://drs.test，入口公鑰檔來自 portal_keys，內部 API 用 FakeTransport
    （app.extensions["portal_client"]，答案可設定並記錄呼叫）。資料庫的 install_id 設為 PORTAL_TEST_IID。"""
    monkeypatch.delenv("DR_KIND", raising=False)
    monkeypatch.setenv("AUTH_MODE", "portal")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", "test")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DR_PROJECT", code)
    monkeypatch.setenv("DR_PORTAL_URL", PORTAL_TEST_URL)
    monkeypatch.setenv("DR_PORTAL_PUBKEY_FILE", portal_keys[code].pub_file)
    monkeypatch.setenv("DR_PORTAL_SOCKET", str(tmp_path / "no-portal.sock"))
    monkeypatch.setenv("PUBLIC_URL", f"https://{code}.drs.test")
    from app import create_app, db, sysconf
    from app.portal import tickets
    from app.portal.client import FakeTransport

    tickets.clear_cache()
    app = create_app()
    app.config["TESTING"] = True
    app.extensions["portal_client"] = FakeTransport()
    with app.app_context():
        sysconf.put("install_id", PORTAL_TEST_IID)
        db.session.commit()
    app.portal_keys = portal_keys
    return app


@pytest.fixture
def project_portal_app(tmp_path, monkeypatch, pg_database, portal_keys):
    """專案 t1（見 make_project_portal_app）。"""
    return make_project_portal_app(monkeypatch, tmp_path, pg_database, portal_keys, "t1")


class PortalBrowser:
    """瀏覽器：從入口進入專案（沒有登入時開專案網址 → access_gate 建立 state 並轉到入口 → 入口簽票 →
    POST /portal/enter，Origin = 入口）。"""

    def __init__(self, app, mint, project="t1"):
        self.app = app
        self.c = app.test_client()
        self.mint = mint
        self.project = project
        self.tok = None

    @property
    def fake(self):
        return self.app.extensions["portal_client"]

    def start(self, bo=False, next=None):
        """開專案網址（next，沒有時 / 或 /admin）：閘門 303 到入口 /go/<專案>?n=…&bo=…，state 在 session。
        bo 與網址推得的不同時（例如以後台身分開一般頁面），把 session 中的 state 改成要求的 bo（模擬 /portal/start）。"""
        from urllib.parse import parse_qs, urlsplit

        r = self.c.get(next or ("/admin" if bo else "/"))
        assert r.status_code == 303, (r.status_code, r.headers.get("Location"))
        loc = r.headers["Location"]
        q = {k: v[0] for k, v in parse_qs(urlsplit(loc).query).items()}
        assert loc.startswith(f"{PORTAL_TEST_URL}/go/{self.project}?") and "n" in q, loc
        with self.c.session_transaction() as s:
            st = s["portal_state"]
            if st["bo"] != bool(bo):
                st["bo"] = bool(bo)
                s["portal_state"] = st
                loc = loc.replace(f"bo={q['bo']}", f"bo={'1' if bo else '0'}")
            return st["s"], loc

    def enter(self, role="first_line", sa=False, bo=False, amr="ad", next=None, state=None, origin=PORTAL_TEST_URL,
              **claims):
        """回傳 /portal/enter 的回應（不跟隨轉址）。state=None 時先走 /portal/start。"""
        if state is None:
            state, _ = self.start(bo=bo, next=next)
        token = self.mint(self.project, state=state, role=role, sa=sa, bo=bo, amr=amr, **claims)
        headers = {"Origin": origin} if origin else {}
        return self.c.post("/portal/enter", data={"t": token}, headers=headers)

    def get(self, url, status=200):
        import re

        r = self.c.get(url, follow_redirects=False)
        assert r.status_code == status, (url, r.status_code, r.headers.get("Location"))
        html = r.get_data(as_text=True)
        m = re.search(r'name="csrf-token" content="([^"]+)"', html)
        if m:
            self.tok = m.group(1)
        return html

    def post(self, url, data=None, **kw):
        data = dict(data or {})
        data.setdefault("csrf_token", self.tok)
        return self.c.post(url, data=data, **kw)


@pytest.fixture
def portal_browser(project_portal_app, mint_ticket):
    def make():
        return PortalBrowser(project_portal_app, mint_ticket)

    return make


# ---------------------------------------------------------------- 平台入口（v5.2.0）：入口本身（DR_KIND=portal）

PORTAL_TEST_DOMAIN = "drs.test"


def registry_fragment(code, kid="", **over):
    """主機寫入的 projects.d/<code>.json（flask portal-info + 主機知道的 code、name、url、kid）。"""
    from app import approval, models

    d = {"code": code, "name": f"專案{code.upper()}", "url": f"https://{code}.{PORTAL_TEST_DOMAIN}", "kid": kid,
         "install_id": PORTAL_TEST_IID, "version": "5.3.0", "commit": "", "protocols": [1], "features": ["start_pass"],
         "auth_mode": "portal",
         "ROLE_LABELS": {k: v for k, v in models.ROLE_LABELS.items() if k != "member"},
         "ASSIGNABLE_ROLES": list(models.ASSIGNABLE_ROLES), "REVIEWER_ROLES": list(models.REVIEWER_ROLES),
         "ADMIN_ELIGIBLE_ROLES": list(models.ADMIN_ELIGIBLE_ROLES), "PERMISSION_MATRIX": approval.PERMISSION_MATRIX,
         "MATRIX_ROLES": approval.MATRIX_ROLES, "MATRIX_NOTES": list(approval.MATRIX_NOTES)}
    d.update(over)
    return d


def write_fragment(reg_dir, code, data):
    import json

    from app.portal import registry

    path = reg_dir / f"{code}.json"
    tmp = reg_dir / f".{code}.tmp"
    tmp.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
    os.replace(tmp, path)
    registry.clear_cache()
    return path


@pytest.fixture
def portal_app(tmp_path, make_database, portal_keys):
    """平台入口：DR_KIND=portal、DR_PROJECT=portal、dev 登入（FLASK_DEBUG），網域 drs.test，
    專案登記資料夾有 t1、t2（入口登入、相容），金鑰資料夾來自 portal_keys。
    環境變數只在建立 app 時設定（之後還原），同一個測試可以再建立專案端的 app。"""
    from app import create_app
    from app.portal import registry

    reg = tmp_path / "projects.d"
    reg.mkdir()
    for code in ("t1", "t2"):
        write_fragment(reg, code, registry_fragment(code, portal_keys[code].kid))
    url = make_database()
    with pytest.MonkeyPatch.context() as mp:
        isolate_env(mp, tmp_path / "portal_instance")
        mp.setenv("DR_KIND", "portal")
        mp.setenv("DR_PROJECT", "portal")
        mp.setenv("AUTH_MODE", "dev")
        mp.setenv("FLASK_DEBUG", "1")
        mp.setenv("SECRET_KEY", "test")
        mp.setenv("DATABASE_URL", url)
        mp.setenv("DR_PORTAL_DOMAIN", PORTAL_TEST_DOMAIN)
        mp.setenv("DR_PORTAL_KEYS_DIR", str(portal_keys.keys_dir))
        mp.setenv("DR_PORTAL_REGISTRY_DIR", str(reg))
        mp.setenv("DR_PORTAL_SOCKET", str(tmp_path / "portal.sock"))
        app = create_app()
    app.config["TESTING"] = True
    registry.clear_cache()
    app.registry_dir = reg
    app.portal_keys = portal_keys
    return app


# ---------------------------------------------------------------- 平台入口（v5.2.0）：入口內部 API（DR_PORTAL_API=1）

# 測試用的對方 uid（PEER_RESOLVER 從 environ["rallydrs.test_uid"] 取 uid，預設 t1；PORTAL_PEER_MAP 對應到代號）
PEER_UIDS = {"t1": 50001, "t2": 50002, "portal": 50003, "t9": 50009}
PEER_ENV = "rallydrs.test_uid"


@pytest.fixture
def portal_api_app(portal_app, tmp_path):
    """入口內部 API（與 portal_app 同一個資料庫與專案登記資料夾；沒有金鑰資料夾）。
    呼叫者用 client.get(..., environ_overrides={PEER_ENV: uid}) 指定；預設是 t1。uid 0 = root。"""
    from app import create_app

    def resolver(environ):
        return environ.get(PEER_ENV, PEER_UIDS["t1"])

    with pytest.MonkeyPatch.context() as mp:
        isolate_env(mp, tmp_path / "portal_api_instance")
        mp.setenv("DR_KIND", "portal")
        mp.setenv("DR_PROJECT", "portal")
        mp.setenv("AUTH_MODE", "dev")
        mp.setenv("FLASK_DEBUG", "1")
        mp.setenv("SECRET_KEY", "test")
        mp.setenv("DATABASE_URL", portal_app.config["SQLALCHEMY_DATABASE_URI"])
        mp.setenv("DR_PORTAL_DOMAIN", PORTAL_TEST_DOMAIN)
        mp.setenv("DR_PORTAL_REGISTRY_DIR", str(portal_app.registry_dir))
        mp.setenv("DR_PORTAL_API", "1")
        app = create_app({"TESTING": True, "PEER_RESOLVER": resolver})
    app.config["PORTAL_PEER_MAP"] = {uid: code for code, uid in PEER_UIDS.items()}
    app.registry_dir = portal_app.registry_dir
    return app
