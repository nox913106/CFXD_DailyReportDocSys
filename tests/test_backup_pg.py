"""v5 備份還原（PostgreSQL）：專案 / 系統實例隔離、pg_dump / pg_restore 版本檢查、還原時結束其他連線、
舊版（SQLite）備份經轉換程式還原、主機救援指令。使用主機上真正的 pg_dump / pg_restore / psql。"""

import hashlib
import json
import os
import shutil
import sqlite3
import stat
import time

import psycopg
import pytest

from conftest import PG_BIN, PG_HOST, PG_MAJOR
from test_flow import Browser, _admin_login, report_id_from

REAL_BIN = PG_BIN
PW = "a-very-long-pass"
OK = {"auth_username": "sysadmin", "auth_password": PW}

pytestmark = pytest.mark.skipif(not os.path.isdir(REAL_BIN), reason=f"需要 PostgreSQL {PG_MAJOR} 用戶端工具")


def _admin_browser(app):
    assert app.test_cli_runner().invoke(args=["create-admin", "--username", "sysadmin", "--password", PW]).exit_code == 0
    b = Browser(app)
    b.get("/login")
    b.post("/admin", {"method": "local", "username": "sysadmin", "password": PW})
    return b


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _rewrite_sums(path):
    """改過 meta.json 等檔案後重算 SHA256SUMS（保留 files/ 的檢查碼）。"""
    keep = []
    sums = os.path.join(path, "SHA256SUMS")
    if os.path.isfile(sums):
        keep = [ln for ln in open(sums) if "./files/" in ln]
    top = sorted(f for f in os.listdir(path) if f != "SHA256SUMS" and os.path.isfile(os.path.join(path, f)))
    with open(sums, "w") as fh:
        for f in top:
            fh.write(f"{_sha(os.path.join(path, f))}  ./{f}\n")
        fh.writelines(keep)


def _clone(root, name, new_name, **meta_changes):
    """複製一份備份並修改 meta.json（模擬其他專案 / 另一個系統實例的備份）。"""
    dst = os.path.join(root, new_name)
    shutil.copytree(os.path.join(root, name), dst)
    with open(os.path.join(dst, "meta.json")) as fh:
        meta = json.load(fh)
    meta.update(meta_changes)
    with open(os.path.join(dst, "meta.json"), "w") as fh:
        json.dump(meta, fh)
    _rewrite_sums(dst)
    return dst


def _fake_bin(tmp_path, overrides):
    """DR_PG_BINDIR 用的工具資料夾：預設轉呼叫真正的工具，overrides 指定的改成假的 shell script。"""
    d = tmp_path / "pgbin"
    d.mkdir(exist_ok=True)
    for tool in ("pg_dump", "pg_restore", "psql"):
        p = d / tool
        p.write_text("#!/bin/sh\n" + overrides.get(tool, f'exec {REAL_BIN}/{tool} "$@"\n'))
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return str(d)


def _dbname(app):
    from app import db

    with app.app_context():
        return db.engine.url.database


def test_project_and_install_isolation(app, tmp_path):
    """只列出、保留份數、還原、下載本專案同一個系統實例的備份；其他的顯示為「其他專案的備份，已略過」。
    已屬於其他專案的備份位置拒絕使用。"""
    from app import backup, db, sysconf
    from app.models import Report

    b = _admin_browser(app)
    report_id_from(b.post("/reports/new", {"report_date": "2026-10-01"}))
    with app.app_context():
        root = sysconf.backup_dir()
        name, _ = backup.create("manual")
        mine = sysconf.get("install_id")
        other = _clone(root, name, "20200101-000000-othr", project="te")
        twin = _clone(root, name, "20200101-000000-twin", install_id="f" * 32)
        assert [i["name"] for i in backup.list_backups()] == [name]
        skipped = {i["name"]: i["reason"] for i in backup.skipped_backups()}
        assert skipped == {"20200101-000000-othr": "專案 te",
                           "20200101-000000-twin": "專案代號同為 test，但屬於另一個系統實例（install_id 不同）"}
        for n in skipped:
            with pytest.raises(backup.BackupError, match="其他專案的備份"):
                backup.restore(n)
        # 保留份數只算本專案的：其他的不會被刪除
        sysconf.put("backup_keep", 1)
        db.session.commit()
        time.sleep(1.1)  # 備份名稱以秒為單位排序
        newest, _ = backup.create("scheduled")
        assert [i["name"] for i in backup.list_backups()] == [newest]
        assert os.path.isdir(other) and os.path.isdir(twin)
        assert sysconf.get("install_id") == mine

    html = b.get("/admin/settings/backup")
    assert "其他專案的備份，已略過（2 份）" in html and "其他專案的備份，已略過（專案 te）" in html
    assert "/admin/settings/backup/20200101-000000-othr/database.dump" not in html
    # 其他專案的備份不能下載、還原、刪除
    r = b.c.post("/admin/settings/backup/20200101-000000-othr/database.dump", data=dict(OK, csrf_token=b.tok))
    assert r.status_code == 404
    assert "其他專案的備份" in b.post("/admin/settings/backup/20200101-000000-othr/restore", OK)
    assert "其他專案的備份" in b.post("/admin/settings/backup/20200101-000000-othr/delete", OK)
    assert "其他專案的備份" in b.post("/admin/settings/backup-bulk/download", dict(OK, names=[newest, "20200101-000000-twin"]))
    assert os.path.isdir(other)
    # 健康檢查列出略過的備份
    with app.app_context():
        from app.doctor import run

        items = {(i["group"], i["name"]): i for i in run()}
        assert items[("備份", "其他專案的備份")]["status"] == "event"

    # 主機救援：同專案代號、另一個系統實例的備份要明確加 --other-install 才能還原；install_id 不隨資料換回
    runner = app.test_cli_runner()
    res = runner.invoke(args=["restore-backup", "20200101-000000-twin"])
    assert res.exit_code != 0 and "其他專案的備份" in res.output
    res = runner.invoke(args=["restore-backup", "20200101-000000-othr", "--other-install"])
    assert res.exit_code != 0 and "專案 te" in res.output
    res = runner.invoke(args=["restore-backup", "20200101-000000-twin", "--other-install"])
    assert res.exit_code == 0, res.output
    with app.app_context():
        assert sysconf.get("install_id") == mine and Report.query.count() == 1
    # v5.2.0：還原後清除所有登入中的工作階段，要重新登入
    assert b.c.get("/admin/settings/backup").status_code == 302
    b = _admin_login(app)

    # 備份位置已是其他專案的：拒絕使用
    te_dir = tmp_path / "te_backups"
    te_dir.mkdir()
    (te_dir / ".rallydrs-project").write_text(json.dumps({"project": "te"}))
    assert "是其他專案（te）的備份位置" in b.post("/admin/settings/backup/config", {
        "backup_enabled": "1", "backup_time": "02:30", "backup_keep": "3", "backup_dir": str(te_dir)})
    # 沒有標記、但裡面已有其他專案的備份：也拒絕
    nomark = tmp_path / "nomark"
    shutil.copytree(other, nomark / "20200101-000000-othr")
    with app.app_context():
        assert "是其他專案（te）的備份位置" in backup.check_dir(str(nomark))
        assert not (nomark / ".rallydrs-project").exists()
        sysconf.put("backup_dir", str(te_dir))
        db.session.commit()
        with pytest.raises(backup.BackupError, match="其他專案"):
            backup.create("manual")
        # 新的空位置：第一次使用時記錄為本專案
        fresh = tmp_path / "fresh"
        assert backup.check_dir(str(fresh)) is None
        assert json.loads((fresh / ".rallydrs-project").read_text())["project"] == "test"


def test_pg_tool_version_checks(app, tmp_path):
    """pg_dump / pg_restore 比資料庫舊、找不到、或備份由較新的 pg_dump 產生時拒絕，並說明要安裝的套件；
    檢查在還原前的自動備份之前，失敗時不會留下任何變更。"""
    from app import backup, sysconf
    from app.doctor import run

    with app.app_context():
        name, _ = backup.create("manual")
        n_before = len(os.listdir(sysconf.backup_dir()))
        old_dump = 'case "$1" in --version) echo "pg_dump (PostgreSQL) 15.8";; *) exit 9;; esac\n'
        app.config["DR_PG_BINDIR"] = _fake_bin(tmp_path, {"pg_dump": old_dump})
        with pytest.raises(backup.BackupError, match=rf"pg_dump 是 15 版，比資料庫（PostgreSQL {PG_MAJOR}）舊.*postgresql-client-{PG_MAJOR}"):
            backup.create("manual")
        items = {(i["group"], i["name"]): i for i in run()}
        assert items[("資料庫", "備份工具")]["status"] == "fail" and "pg_dump 15" in items[("資料庫", "備份工具")]["detail"]

        old_restore = 'case "$1" in --version) echo "pg_restore (PostgreSQL) 15.8";; *) exit 9;; esac\n'
        app.config["DR_PG_BINDIR"] = _fake_bin(tmp_path, {"pg_restore": old_restore})
        with pytest.raises(backup.BackupError, match="pg_restore 是 15 版"):
            backup.restore(name)
        # 備份由較新的 pg_dump（資料庫版本 + 1）產生：這台主機的 pg_restore 無法讀取
        newer = (f'case "$1" in --version) echo "pg_restore (PostgreSQL) {PG_MAJOR}.15";; '
                 f'--list) echo ";     Dumped by pg_dump version: {PG_MAJOR + 1}.2";; *) exit 9;; esac\n')
        app.config["DR_PG_BINDIR"] = _fake_bin(tmp_path, {"pg_restore": newer})
        with pytest.raises(backup.BackupError, match=f"pg_dump {PG_MAJOR + 1} 版產生.*postgresql-client-{PG_MAJOR + 1}"):
            backup.restore(name)
        # 找不到工具
        empty = tmp_path / "empty"
        empty.mkdir()
        app.config["DR_PG_BINDIR"] = str(empty)
        with pytest.raises(backup.BackupError, match="找不到 pg_restore"):
            backup.restore(name)
        assert items and len(os.listdir(sysconf.backup_dir())) == n_before  # 沒有產生還原前備份
        # 不是本系統的資料庫：pg_restore --list 看不到 report 資料表
        app.config.pop("DR_PG_BINDIR")
        other = tmp_path / "other.dump"
        assert os.system(f"{REAL_BIN}/pg_dump -Fc -f {other} 'postgresql:///postgres?host={PG_HOST}'") == 0
        path = backup.path_of(name)
        shutil.copyfile(other, os.path.join(path, "database.dump"))
        _rewrite_sums(path)
        with pytest.raises(backup.BackupError, match="不是本系統的資料庫"):
            backup.restore(name)
        assert len(os.listdir(sysconf.backup_dir())) == n_before
        # 正常情況：doctor 的備份工具為正常
        items = {(i["group"], i["name"]): i for i in run()}
        assert items[("資料庫", "備份工具")]["status"] == "ok"


def test_restore_terminates_other_connections_and_is_atomic(app, tmp_path):
    """還原時結束這個資料庫的其他連線（包括鎖住資料表、交易進行中的）；維護背景服務持有單一執行鎖的連線保留。
    psql 失敗時整個交易回復，資料庫維持還原前的內容。"""
    from sqlalchemy import text

    from app import backup, db, maint
    from app.models import Report

    b = _admin_browser(app)
    rid = report_id_from(b.post("/reports/new", {"report_date": "2026-10-01"}))
    dbname = _dbname(app)
    with app.app_context():
        name, _ = backup.create("manual")
    rid2 = report_id_from(b.post("/reports/new", {"report_date": "2026-10-02"}))

    busy = psycopg.connect(dbname=dbname, host=PG_HOST)
    busy.execute("SELECT * FROM report FOR UPDATE")  # 交易進行中、鎖住日報
    holder = psycopg.connect(dbname=dbname, host=PG_HOST, autocommit=True)
    assert holder.execute("SELECT pg_try_advisory_lock(%s)", (maint.WORKER_LOCK_KEY,)).fetchone()[0]

    # psql 失敗：資料庫不變（新增的日報還在），其他連線也還在
    with app.app_context():
        app.config["DR_PG_BINDIR"] = _fake_bin(tmp_path, {
            "psql": f'case "$1" in --version) exec {REAL_BIN}/psql --version;; *) echo "模擬失敗" >&2; exit 3;; esac\n'})
        with pytest.raises(backup.BackupError, match="資料庫維持還原前的內容.*模擬失敗"):
            backup.restore(name)
        app.config.pop("DR_PG_BINDIR")
        assert db.session.get(Report, rid2) is not None
    busy.rollback()
    busy.execute("SELECT * FROM report FOR UPDATE")

    with app.app_context():
        backup.restore(name)
        assert db.session.get(Report, rid) is not None and db.session.get(Report, rid2) is None
        # 還原後結構在最新版本、序號接續（不會主鍵衝突）
        from app.dbcheck import current_revision, head_revision

        assert current_revision() == head_revision()
        assert db.session.execute(text("SELECT count(*) FROM pg_namespace WHERE nspname = 'public'")).scalar() == 1
    with pytest.raises(psycopg.OperationalError):
        busy.execute("SELECT 1")
    assert holder.execute("SELECT 1").fetchone()[0] == 1  # 維護服務的鎖連線沒有被結束
    holder.close()
    b = _admin_login(app)  # v5.2.0：還原後清除所有登入中的工作階段，要重新登入
    rid3 = report_id_from(b.post("/reports/new", {"report_date": "2026-10-03"}))
    assert rid3 > rid

    # meta.json 沒有 audit_max_id（例如主機指令產生）時從 database.dump 讀
    with app.app_context():
        path = backup.path_of(name)
        expect = backup.audit_max_id(path)
        meta = json.load(open(os.path.join(path, "meta.json")))
        del meta["audit_max_id"]
        json.dump(meta, open(os.path.join(path, "meta.json"), "w"))
        assert expect > 0 and backup.audit_max_id(path) == expect


def test_restore_legacy_sqlite_backup(app, tmp_path):
    """v4（SQLite）的舊備份：列為本專案的舊備份，還原時在同一個交易中重建結構並經轉換程式轉入；
    install_id 保留；之後的備份是 pg_dump 格式。"""
    from sqlalchemy import text

    from app import backup, db, maint, sysconf
    from app.models import AuditLog, MaintJob, Report, User
    from test_sqlite_migrate import make_legacy_sqlite

    b = _admin_browser(app)
    report_id_from(b.post("/reports/new", {"report_date": "2026-11-11"}))
    with app.app_context():
        root = sysconf.backup_dir()
        assert backup.check_dir(root) is None
        mine = sysconf.get("install_id")
        bdir = sysconf.get("backup_dir")
        for i in range(15):  # id 超過舊備份稽核紀錄最大值（11）的，還原後會搬回
            db.session.add(AuditLog(action="x", target=str(i)))
        db.session.commit()
        newer_x = AuditLog.query.filter(AuditLog.id > 11, AuditLog.action == "x").count()
        assert 0 < newer_x < 15
    legacy = os.path.join(root, "20251231-235959-v4ab")
    os.makedirs(os.path.join(legacy, "files", "fonts"))
    make_legacy_sqlite(os.path.join(legacy, "dailyreport.db"), app)
    con = sqlite3.connect(os.path.join(legacy, "dailyreport.db"))
    con.execute("PRAGMA journal_mode=WAL")  # 與 v4 相同
    con.execute("INSERT INTO app_setting (key, value) VALUES ('backup_dir', ?)",  # v4 設定頁明確填的位置（轉換時已搬走）
                (json.dumps(str(tmp_path / "v4-backups")),))
    con.commit()
    con.close()
    with open(os.path.join(legacy, "files", "fonts", "old.ttf"), "wb") as fh:
        fh.write(b"old-font")
    with open(os.path.join(legacy, "meta.json"), "w") as fh:
        json.dump({"trigger": "scheduled", "kind": "full", "reports": 3}, fh)
    with open(os.path.join(legacy, "SHA256SUMS"), "w") as fh:
        fh.write(f"{_sha(os.path.join(legacy, 'files', 'fonts', 'old.ttf'))}  ./files/fonts/old.ttf\n")
    _rewrite_sums(legacy)

    with app.app_context():
        items = {i["name"]: i for i in backup.list_backups()}
        assert items["20251231-235959-v4ab"]["legacy"] and items["20251231-235959-v4ab"]["db_name"] == "dailyreport.db"
    html = b.get("/admin/settings/backup")
    assert "v4 舊備份" in html and "/admin/settings/backup/20251231-235959-v4ab/dailyreport.db" in html
    r = b.c.post("/admin/settings/backup/20251231-235959-v4ab/dailyreport.db", data=dict(OK, csrf_token=b.tok))
    assert r.status_code == 200 and r.data[:15] == b"SQLite format 3"

    assert "已排入還原" in b.post("/admin/settings/backup/20251231-235959-v4ab/restore", OK)
    with app.app_context():
        maint.tick()
        job = MaintJob.query.filter_by(kind="restore").order_by(MaintJob.id.desc()).first()
        assert job.status == "done", job.message
        assert Report.query.count() == 2 and User.query.count() == 4  # 轉換後的舊資料（見 test_sqlite_migrate）
        assert db.session.get(User, 5).role == "file_manager"  # flask seed 已補做
        assert sysconf.get("install_id") == mine
        assert sysconf.get("backup_dir") == bdir and sysconf.backup_dir() == root  # 備份位置不隨舊資料換回
        from app.ai_providers import get_setting

        assert get_setting("check_md_dir") == os.path.join(app.instance_path, "check_reports")  # 舊 instance 路徑已改
        assert os.path.isfile(os.path.join(app.instance_path, "fonts", "old.ttf"))
        assert sorted(os.listdir(legacy)) == ["SHA256SUMS", "dailyreport.db", "files", "meta.json"]  # 備份沒有多出 -wal / -shm
        # 舊備份當時未完成的工作已結束；比舊備份新的稽核紀錄（含要求還原）已搬回
        assert MaintJob.query.filter(MaintJob.status.in_(("pending", "running"))).count() == 0
        acts = [a.action for a in AuditLog.query.order_by(AuditLog.id)]
        assert "restore_request" in acts and acts[-1] == "restore" and acts.count("x") == newer_x
        # 序號接續
        u = User(username="after.restore")
        db.session.add(u)
        db.session.commit()
        assert u.id == 8  # 轉換後的最大 id 是 7
        assert db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        # 還原前的保險備份是 pg_dump 格式，屬於本系統
        pre = next(i for i in backup.list_backups() if i["meta"].get("trigger") == "pre_restore")
        assert pre["db_name"] == "database.dump" and pre["meta"]["install_id"] == mine


def test_restore_backup_cli_after_failed_upgrade(app):
    """主機救援指令不受「結構版本不是最新」的啟動檢查影響（升級失敗後可從備份還原）。"""
    from app import PRE_HEAD_COMMANDS, backup, sysconf
    from app.models import AuditLog

    assert "restore-backup" in PRE_HEAD_COMMANDS
    with app.app_context():
        name, _ = backup.create("manual")
        sysconf.put("ai_enabled", True)
        from app import db

        db.session.add(AuditLog(action="after_backup", target="x"))
        db.session.commit()
    res = app.test_cli_runner().invoke(args=["restore-backup", name])
    assert res.exit_code == 0 and "已還原" in res.output, res.output
    with app.app_context():
        acts = [a.action for a in AuditLog.query.order_by(AuditLog.id)]
        assert acts[-2:] == ["after_backup", "restore"]  # 比備份新的稽核紀錄保留
        assert "主機指令還原" in AuditLog.query.filter_by(action="restore").one().detail
    res = app.test_cli_runner().invoke(args=["restore-backup", "20990101-000000-nope"])
    assert res.exit_code != 0 and "找不到備份" in res.output


def test_host_commands_work_when_schema_is_behind(app, monkeypatch, tmp_path):
    """升級失敗後（資料庫結構不是最新版）：主機指令仍能備份（升級前備份）、讀取備份位置、健檢列出「結構版本」
    與修正方式；其他指令與網頁服務拒絕啟動。rallydrs backup 的 install.conf 由 stdin 交給服務帳號寫入備份，
    設定檔（含 SECRET_KEY）一併備份。"""
    import sys

    from sqlalchemy import text

    from app import backup, create_app, db
    from app.dbcheck import SchemaNotCurrent

    with app.app_context():
        db.session.execute(text("UPDATE alembic_version SET version_num = 'v4_old_rev'"))
        db.session.commit()
    for cmd in ("backup", "config-get", "doctor-json", "restore-backup", "seed"):
        monkeypatch.setattr(sys, "argv", ["/opt/rallydrs/test/.venv/bin/flask", "--app", "wsgi", cmd])
        create_app()
    for argv in (["/opt/rallydrs/test/.venv/bin/flask", "--app", "wsgi", "routes"], ["gunicorn"]):
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SchemaNotCurrent):
            create_app()

    runner = app.test_cli_runner()
    res = runner.invoke(args=["doctor-json"])
    assert res.exit_code == 0, res.output
    items = {x["name"]: x for x in json.loads(res.output.strip().splitlines()[-1])}
    assert items["結構版本"]["status"] == "fail" and items["結構版本"]["detail"] == "v4_old_rev"
    assert "upgrade" in items["結構版本"]["fix"]

    env = tmp_path / "app.env"
    env.write_text("SECRET_KEY=project-secret\n")
    monkeypatch.setenv("DR_ENV_FILE", str(env))
    res = runner.invoke(args=["backup", "--no-prune", "--install-conf", "-"], input=b"PORT=8101\n")
    assert res.exit_code == 0, res.output
    name = res.output.strip().splitlines()[-1].split("\t")[0]
    res = runner.invoke(args=["config-get", "backup_dir"])
    path = os.path.join(res.output.strip().splitlines()[-1], name)
    with open(os.path.join(path, "install.conf"), "rb") as fh:
        assert fh.read() == b"PORT=8101\n"
    with open(os.path.join(path, "env")) as fh:
        assert fh.read() == "SECRET_KEY=project-secret\n"
    sums = open(os.path.join(path, "SHA256SUMS")).read()
    assert "./install.conf\n" in sums and "./env\n" in sums
    with app.app_context():
        backup.verify(path)
        assert backup.list_backups()[0]["has_env"]
        with pytest.raises(backup.BackupError, match="附加檔案名稱"):
            backup.create("cli", extra={"../x": b""})


def test_v4_backups_need_project_marker(app, tmp_path):
    """v4（SQLite）舊備份沒有專案資訊：只有備份位置的標記是本專案時才算本專案的（migrate-legacy 會寫入標記）。
    沒有標記、含 v4 備份的位置（例如 NAS）任何專案都不能認領，避免其他專案列出、下載、還原或刪除它們。"""
    from app import backup, db, sysconf

    nas = tmp_path / "nas"
    v4 = nas / "20250101-000000-v4ab"
    v4.mkdir(parents=True)
    (v4 / "dailyreport.db").write_bytes(b"SQLite format 3\x00")
    (v4 / "meta.json").write_text(json.dumps({"trigger": "scheduled", "kind": "full"}))
    _rewrite_sums(str(v4))
    with app.app_context():
        err = backup.check_dir(str(nas))
        assert err and "有 v4 舊備份但沒有專案標記" in err
        assert not (nas / ".rallydrs-project").exists()
        assert backup.owner_of(str(v4))[0] == "foreign"
        sysconf.put("backup_dir", str(nas))
        db.session.commit()
        assert backup.list_backups() == []
        with pytest.raises(backup.BackupError, match="其他專案的備份"):
            backup.path_of(v4.name)
        with pytest.raises(backup.BackupError, match="v4 舊備份但沒有專案標記"):
            backup.create("manual")
        # 主機管理員指定給本專案（migrate-legacy 以專案帳號寫入標記）
        (nas / ".rallydrs-project").write_text(json.dumps({"project": "test"}))
        assert backup.check_dir(str(nas)) is None
        assert [i["name"] for i in backup.list_backups()] == [v4.name] and backup.list_backups()[0]["legacy"]
        # 標記是其他專案：v4 備份不屬於本專案
        (nas / ".rallydrs-project").write_text(json.dumps({"project": "te"}))
        assert backup.list_backups() == [] and [i["name"] for i in backup.skipped_backups()] == [v4.name]


def test_restore_refuses_backup_from_newer_schema(app):
    """備份的結構版本不是目前程式認得的（例如較新版本產生、程式退回舊版後才還原）：動到資料庫之前就拒絕，
    也不會產生還原前備份。meta.json 沒有 alembic_rev 時從 database.dump 讀。"""
    from app import backup, sysconf
    from app.dbcheck import head_revision

    with app.app_context():
        name, _ = backup.create("manual")
        root = sysconf.backup_dir()
        assert backup.dump_revision(os.path.join(root, name)) == head_revision()
        _clone(root, name, "20990101-000000-futr", alembic_rev="zz_future_rev", app_version="5.9.0")
        n_before = len(os.listdir(root))
        with pytest.raises(backup.BackupError, match=r"zz_future_rev.*v5\.9\.0.*資料庫沒有任何變更"):
            backup.restore("20990101-000000-futr")
        assert len(os.listdir(root)) == n_before  # 沒有產生還原前備份
        nrev = _clone(root, name, "20990101-000000-nrev", alembic_rev=None)
        assert backup.dump_revision(nrev) == head_revision()


def test_backup_records_profile_and_restore_refuses_other_profile(app):
    """meta.json 記錄文件格式設定檔；內建設定檔不複製檔案。備份屬於其他設定檔時在任何變更之前拒絕還原；
    v5.1.0 以前的備份沒有記錄：專案 cfxd 與 v4 舊備份視為 cfxd，其他提醒後繼續還原。"""
    from app import backup, profile, sysconf

    with app.app_context():
        P = profile.current()
        name, _ = backup.create("manual")
        root = sysconf.backup_dir()
        meta = json.load(open(os.path.join(root, name, "meta.json")))
        assert meta["profile"] == {"id": "cfxd", "version": P.version, "sha256": P.sha256, "source": "builtin"}
        assert not os.path.exists(os.path.join(root, name, backup.PROFILE_TREE))

        other = dict(meta["profile"], id="demo")
        _clone(root, name, "20200101-000000-demo", profile=other)
        n_before = len(os.listdir(root))
        with pytest.raises(backup.BackupError, match="備份屬於文件格式設定檔「demo」，此專案是「cfxd」"):
            backup.restore("20200101-000000-demo")
        assert len(os.listdir(root)) == n_before  # 沒有產生還原前備份
        res = app.test_cli_runner().invoke(args=["restore-backup", "20200101-000000-demo"])
        assert res.exit_code != 0 and "此專案是「cfxd」" in res.output

        old = _clone(root, name, "20200101-000000-pre5", profile=None)
        assert backup.backup_profile_id(backup._meta(old)) is None  # 專案 test，v5.1.0 以前：無法確認
        notes = []
        backup.restore("20200101-000000-pre5", notes=notes)
        assert len(notes) == 1 and "v5.1.0 以前的備份" in notes[0]
        assert profile.db_profile_id() == "cfxd"

    assert backup.backup_profile_id({"project": "cfxd"}) == "cfxd"
    assert backup.backup_profile_id({}, legacy=True) == "cfxd"
    assert backup.backup_profile_id({"project": "te"}) is None
    assert backup.backup_profile_id({"project": "cfxd", "profile": {"id": "te"}}) == "te"


@pytest.fixture
def demo_profile_app(monkeypatch, make_database):
    from conftest import profile_env

    from app import create_app

    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", "test")
    monkeypatch.setenv("DATABASE_URL", make_database("demo"))
    profile_env(monkeypatch, "demo")
    app = create_app()
    app.config["TESTING"] = True
    return app


def test_backup_archives_external_profile(demo_profile_app):
    """外部設定檔（/etc/rallydrs/<專案>/profile）的 profile.toml 與種子檔放進備份的 profile/，列入 SHA256SUMS；
    還原時設定檔本身不變，備份中的設定檔與目前的不同時提醒；其他設定檔的備份拒絕。"""
    from conftest import DEMO_PROFILE_DIR

    from app import backup, profile, sysconf

    app = demo_profile_app
    with app.app_context():
        P = profile.current()
        name, _ = backup.create("manual")
        root = sysconf.backup_dir()
        path = os.path.join(root, name)
        meta = json.load(open(os.path.join(path, "meta.json")))
        assert meta["profile"] == {"id": "demo", "version": P.version, "sha256": P.sha256, "source": DEMO_PROFILE_DIR}
        tree = os.path.join(path, backup.PROFILE_TREE)
        rels = sorted(os.path.relpath(os.path.join(d, f), tree) for d, _, fs in os.walk(tree) for f in fs)
        assert rels == ["profile.toml", "seed/checklist.json", "seed/screenshot_sections.json"]
        for rel in rels:
            assert _sha(os.path.join(tree, rel)) == _sha(os.path.join(DEMO_PROFILE_DIR, rel))
        sums = open(os.path.join(path, "SHA256SUMS")).read()
        assert f"{_sha(os.path.join(tree, 'profile.toml'))}  ./profile/profile.toml" in sums
        assert profile.profile_sha256({r: open(os.path.join(tree, r), "rb").read() for r in rels}) == P.sha256
        backup.verify(path)

        notes = []
        backup.restore(name, notes=notes)
        assert notes == [] and profile.db_profile_id() == "demo"

        newer = _clone(root, name, "20200101-000000-prof", profile=dict(meta["profile"], sha256="0" * 64))
        with open(os.path.join(newer, "SHA256SUMS"), "a") as fh:
            fh.writelines(ln for ln in open(os.path.join(path, "SHA256SUMS")) if "./profile/" in ln)
        notes = []
        backup.restore("20200101-000000-prof", notes=notes)
        assert len(notes) == 1 and "與目前使用的" in notes[0] and "profile install" in notes[0]

        with open(os.path.join(newer, backup.PROFILE_TREE, "profile.toml"), "ab") as fh:
            fh.write(b"\n# changed\n")
        with pytest.raises(backup.BackupError, match="profile/profile.toml 檢查碼不符"):
            backup.verify(newer)

        _clone(root, name, "20200101-000000-cfxd", profile=dict(meta["profile"], id="cfxd"))
        with pytest.raises(backup.BackupError, match="備份屬於文件格式設定檔「cfxd」，此專案是「demo」"):
            backup.restore("20200101-000000-cfxd")
