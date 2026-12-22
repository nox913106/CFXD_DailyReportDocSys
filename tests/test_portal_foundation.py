"""v5.2.0 基礎：Alembic 版本 v5_2_0_portal 與之後的 v5_3_0_access_gate、v5_5_0_platform_admin、v5_9_0_tutorials、v5_10_0_storage_samples（升級、降級、再升級）、命名與保留代號、EXTRA_DEFAULTS、
還原備份後清除登入中的工作階段（網頁還原、主機指令 restore-backup、SQLite 轉入）。"""

import os
from datetime import datetime, timedelta

import pytest
from sqlalchemy import inspect, text

from conftest import isolate_env

from conftest import PG_BIN as REAL_BIN
PW = "a-very-long-pass"
OK = {"auth_username": "sysadmin", "auth_password": PW}
PORTAL_TABLES = {"portal_grant", "portal_project", "ticket_issue", "entry_ticket", "rescue_token"}
SESSION_COLS = {"psid", "via", "backoffice", "gver", "idle_s", "abs_until", "grace_s", "portal_ok_at"}
USER_COLS = {"portal_uid", "kind", "disabled_at", "synced_at", "platform_admin"}


# ---------------------------------------------------------------- 資料庫結構


def test_migration_down_and_up(empty_database, tmp_path, monkeypatch):
    import flask_migrate

    from app import create_app, db
    from app.dbcheck import head_revision

    _, url = empty_database
    isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("DATABASE_URL", url)
    app = create_app({"TESTING": True, "DR_SKIP_DB_CHECK": True})
    assert head_revision() == "v5_12_0_screenshot_summary"

    def state():
        db.session.remove()
        insp = inspect(db.engine)
        tables = set(insp.get_table_names())
        cols = {t: {c["name"] for c in insp.get_columns(t)} for t in ("user", "user_session")}
        rev = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        db.session.remove()  # 不要留著交易（降級要鎖住資料表）
        return tables, cols, rev

    with app.app_context():
        flask_migrate.upgrade()
        tables, cols, rev = state()
        assert rev == "v5_12_0_screenshot_summary" and PORTAL_TABLES <= tables and "gate_hit" in tables and "tutorial_video" in tables
        assert "storage_sample" in tables
        assert SESSION_COLS <= cols["user_session"] and USER_COLS <= cols["user"]
        # v5.1.0 的程式（不認得新欄位）寫入的工作階段：預設值由資料庫補上
        db.session.execute(text("INSERT INTO \"user\" (username, role) VALUES ('wang.xiaoming', 'first_line')"))
        db.session.execute(text("INSERT INTO user_session (id, user_id, created_at, last_seen) "
                                "SELECT 'sid-1', id, now(), now() FROM \"user\""))
        db.session.commit()
        row = db.session.execute(text("SELECT via, backoffice, psid FROM user_session")).one()
        assert tuple(row) == ("local", False, None)
        db.session.remove()

        flask_migrate.downgrade(revision="v5_0_0_baseline")
        tables, cols, rev = state()
        assert rev == "v5_0_0_baseline" and not (PORTAL_TABLES & tables) and "gate_hit" not in tables and "tutorial_video" not in tables
        assert "storage_sample" not in tables
        assert not (SESSION_COLS & cols["user_session"]) and not (USER_COLS & cols["user"])
        assert db.session.execute(text("SELECT count(*) FROM user_session")).scalar() == 1  # 原有資料保留
        db.session.remove()

        flask_migrate.upgrade()
        tables, cols, rev = state()
        assert rev == "v5_12_0_screenshot_summary" and PORTAL_TABLES <= tables and SESSION_COLS <= cols["user_session"]
        assert "platform_admin" in cols["user"] and "tutorial_seen_at" in cols["user"]
        db.session.remove()
        db.engine.dispose()


def test_models_create_and_unique(app):
    from sqlalchemy.exc import IntegrityError

    from app import db
    from app.models import EntryTicket, PortalGrant, PortalProject, RescueToken, TicketIssue, User

    with app.app_context():
        u = User(username="li.dahua", portal_uid=7)
        db.session.add(u)
        db.session.commit()
        db.session.add_all([
            PortalGrant(user_id=u.id, project="t1", role="second_line"),
            PortalProject(code="t1"),
            TicketIssue(jti="j" * 22, user_id=u.id, project="t1", psid="p1", role="second_line", bo=False),
            EntryTicket(jti="j" * 22, exp=datetime.now()),
            RescueToken(token_hash="0" * 64, user_id=u.id, minutes=30),
        ])
        db.session.commit()
        g = PortalGrant.query.one()
        assert (g.gver, g.sys_admin) == (1, False) and PortalProject.query.one().rev == 1
        db.session.add(PortalGrant(user_id=u.id, project="t1", role="first_line"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        db.session.add(EntryTicket(jti="j" * 22, exp=datetime.now()))  # 同一張票不能用兩次
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        db.session.add(User(username="other", portal_uid=7))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_is_admin_portal_branch(app):
    from app.models import User

    with app.app_context():
        assert not User(role="member", sys_admin=True).is_admin  # 專案：member 不是可指派系統管理員的角色
        app.config["DR_KIND"] = "portal"
        try:
            assert User(role="member", sys_admin=True).is_admin
            assert User(role="admin").is_admin
            assert not User(role="member", sys_admin=False).is_admin
            assert not User(role="member", sys_admin=True, disabled_at=datetime.now()).is_admin
        finally:
            app.config["DR_KIND"] = "project"
    assert User(role="member").role_label == "平台帳號"


# ---------------------------------------------------------------- 命名、保留代號、設定


def test_naming_helpers(app):
    from app import naming

    assert naming.RESERVED_CODES == ("portal", "www", "admin", "api", "static", "host", "src")
    assert naming.project() == "" and not naming.is_portal() and naming.portal_url() == ""  # 沒有 app context
    with app.app_context():
        assert app.config["DR_KIND"] == "project" and not naming.is_portal() and not naming.portal_auth()
        assert naming.portal_url() == ""
        assert naming.services() == ("rallydrs-web@test", "rallydrs-ocr@test", "rallydrs-ai@test",
                                     "rallydrs-maint@test")
        assert naming.services("portal") == ("rallydrs-web@portal", "rallydrs-maint@portal",
                                             "rallydrs-portal-api.service")
        app.config.update(DR_PORTAL_URL="https://drs.example.internal/", AUTH_MODE="portal")
        assert naming.portal_url() == "https://drs.example.internal" and naming.portal_auth()
        app.config.update(DR_PORTAL_URL="", DR_PORTAL_DOMAIN="drs.example.internal", AUTH_MODE="dev")
        assert naming.portal_url() == "https://drs.example.internal"


@pytest.mark.parametrize("project,kind,msg", [
    ("portal", None, "保留代號"),
    ("www", "project", "保留代號"),
    ("t1", "portal", "必須是 portal"),
    ("t1", "other", "DR_KIND"),
])
def test_reserved_codes_refused(monkeypatch, pg_database, project, kind, msg):
    from app import create_app

    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("DATABASE_URL", pg_database)
    monkeypatch.setenv("DR_PROJECT", project)
    if kind:
        monkeypatch.setenv("DR_KIND", kind)
    with pytest.raises(RuntimeError, match=msg):
        create_app({"TESTING": True, "DR_SKIP_DB_CHECK": True})


def test_extra_defaults(app):
    from app import sysconf, teams

    assert not set(sysconf.EXTRA_DEFAULTS) & set(sysconf.DEFAULTS)
    assert not set(sysconf.EXTRA_DEFAULTS) & set(teams.defaults())
    with app.app_context():
        assert sysconf.get("platform_admin_group") == [] and sysconf.get("ticket_ttl_seconds") == 30
        assert sysconf.get("portal_grace_seconds") == 300 and sysconf.get("portal_alert_teams") is True
        assert sysconf.get("portal_rev_seen") is None and sysconf.known("portal_last_sync")
        sysconf.get("platform_admin_group").append("x")  # 回傳複本
        assert sysconf.default("platform_admin_group") == []
        sysconf.put("portal_grace_seconds", 99999)
        assert sysconf.int_setting("portal_grace_seconds") == 1800
        sysconf.put("ticket_ttl_seconds", "abc")
        assert sysconf.int_setting("ticket_ttl_seconds") == 30
        from app import db

        db.session.commit()
    runner = app.test_cli_runner()
    res = runner.invoke(args=["config-set", "platform_admin_group",
                              "CN=<群組>,OU=Groups,DC=example,DC=com;CN=<群組2>,DC=example,DC=com"])
    assert res.exit_code == 0, res.output
    res = runner.invoke(args=["config-set", "portal_grace_seconds", "2000"])
    assert res.exit_code != 0 and "0～1800" in res.output
    with app.app_context():
        assert sysconf.get("platform_admin_group") == ["CN=<群組>,OU=Groups,DC=example,DC=com",
                                                       "CN=<群組2>,DC=example,DC=com"]


# ---------------------------------------------------------------- 還原後清除工作階段


def _seed_logins(app):
    """寫入工作階段、用過的進入票、救援連結；回傳工作階段數。"""
    from app import db
    from app.models import EntryTicket, RescueToken, User, UserSession

    with app.app_context():
        u = User.query.filter_by(username="li.dahua").first()
        if u is None:
            u = User(username="li.dahua", role="first_line")
            db.session.add(u)
            db.session.flush()
        now = datetime.now()
        db.session.add_all([
            UserSession(id=os.urandom(8).hex(), user_id=u.id, created_at=now, last_seen=now),
            EntryTicket(jti=os.urandom(16).hex()[:30], exp=now + timedelta(seconds=30)),
            RescueToken(token_hash=os.urandom(32).hex(), user_id=u.id, minutes=30, expires_at=now),
        ])
        db.session.commit()
        return UserSession.query.count()


def _logins(app):
    from app.models import EntryTicket, RescueToken, UserSession

    with app.app_context():
        return UserSession.query.count(), EntryTicket.query.count(), RescueToken.query.count()


@pytest.mark.skipif(not os.path.isdir(REAL_BIN), reason="需要與資料庫相同版本的 PostgreSQL 用戶端工具")
def test_cli_restore_wipes_sessions(app):
    from app import backup

    _seed_logins(app)
    with app.app_context():
        name, _ = backup.create("manual")  # 備份裡有工作階段
    _seed_logins(app)
    assert _logins(app) == (2, 2, 2)
    res = app.test_cli_runner().invoke(args=["restore-backup", name])
    assert res.exit_code == 0 and "工作階段已清除" in res.output, res.output
    assert _logins(app) == (0, 0, 0)


@pytest.mark.skipif(not os.path.isdir(REAL_BIN), reason="需要與資料庫相同版本的 PostgreSQL 用戶端工具")
def test_web_restore_logs_everyone_out(app):
    from app import backup, maint
    from app.models import MaintJob
    from test_flow import Browser

    assert app.test_cli_runner().invoke(args=["create-admin", "--username", "sysadmin", "--password", PW]).exit_code == 0
    b = Browser(app)
    b.get("/login")
    b.post("/admin", {"method": "local", "username": "sysadmin", "password": PW})
    other = Browser(app)
    other.login("li.dahua")
    with app.app_context():
        name, _ = backup.create("manual")
    _seed_logins(app)
    assert "所有人（包括您）都要重新登入" in b.post(f"/admin/settings/backup/{name}/restore", OK)
    with app.app_context():
        maint.tick()
        job = MaintJob.query.filter_by(kind="restore").order_by(MaintJob.id.desc()).first()
        assert job.status == "done" and "所有人需重新登入" in job.message, job.message
    assert _logins(app) == (0, 0, 0)
    for br in (b, other):  # 兩個瀏覽器都被登出（cookie 中的 sid 已不存在）
        r = br.c.get("/admin/settings/backup")
        loc = r.headers.get("Location", "")
        assert r.status_code in (302, 303) and ("/login" in loc or "/admin" in loc), (r.status_code, loc)


def test_sqlite_convert_drops_old_sessions(app, tmp_path):
    from test_sqlite_migrate import make_legacy_sqlite

    src = tmp_path / "dailyreport.db"
    make_legacy_sqlite(src, app)
    res = app.test_cli_runner().invoke(args=["migrate-from-sqlite", "--source", str(src)])
    assert res.exit_code == 0, res.output
    assert "已清除舊系統登入中的工作階段 1 筆" in res.output
    assert _logins(app) == (0, 0, 0)
