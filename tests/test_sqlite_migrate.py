"""v5：舊版 SQLite 資料庫一次性轉入 PostgreSQL（flask migrate-from-sqlite），以及 OCR / AI 佇列並行領取。"""

import datetime as dt
import os
import sqlite3
import threading

INT4_MAX = 2 ** 31 - 1
T0 = dt.datetime(2026, 3, 4, 5, 6, 7, 891011)


def make_legacy_sqlite(path, app):
    """建立與 v4 相同形狀的 SQLite 資料庫（由目前的模型在 SQLite 上 create_all，與 v4 啟動時建立的方式相同），
    再放入 PostgreSQL 不接受、或轉換時要特別處理的資料。沒給的欄位用模型的預設值，Report 的預設值來自
    文件格式設定檔，所以在 app（cfxd）的 context 中寫入：與 v4 的 CFXD 預設值相同。"""
    with app.app_context():
        _make_legacy_sqlite(path)


def _make_legacy_sqlite(path):
    from sqlalchemy import MetaData, create_engine

    import app.models  # noqa: F401
    from app import db

    md = MetaData()
    for t in db.metadata.sorted_tables:
        t.to_metadata(md)
    for t in md.tables.values():
        for c in t.columns:
            c.server_default = None  # v4 沒有資料庫端預設值（LOCALTIMESTAMP 在 SQLite 也不能用）
    eng = create_engine(f"sqlite:///{path}")
    md.create_all(eng)
    T = md.tables
    long_name = "u" * 128
    class _Conn:  # 逐筆寫入：每筆的欄位不同時，沒給的欄位用模型的預設值（與 v4 的 ORM 寫入相同）
        def __init__(self, conn):
            self.conn = conn

        def execute(self, stmt, rows):
            for r in rows:
                self.conn.execute(stmt, r)

    with eng.begin() as raw:
        c = _Conn(raw)
        c.execute(T["user"].insert(), [
            dict(id=1, username="alice", display_name="Alice", role="first_line", is_approver=False, created_at=T0),
            dict(id=2, username="bob", display_name="B\x00ob", role="second_line", is_approver=False),
            dict(id=5, username="x" * 300, display_name="長帳號", role=None, is_approver=True),  # 舊版角色：審核者
            dict(id=7, username=long_name + "a", display_name="截斷一", role="viewer", is_approver=False),
            dict(id=8, username=long_name + "b", display_name="截斷二（截斷後與 7 重複）", role="viewer",
                 is_approver=False),
        ])
        c.execute(T["checklist_item"].insert(), [
            dict(id=1, sheet="vm", order=1, item_no="1.1", description="說明"),
            dict(id=10, sheet="vm", order=2, item_no="1.2"),
        ])
        c.execute(T["screenshot_section"].insert(), [dict(id=1, code="4.1", title="Overview", order=1),
                                                    dict(id=3, code="4.2", title="Alarm", order=2)])
        c.execute(T["report"].insert(), [
            dict(id=1, report_date=dt.date(2026, 1, 1), doc_no="CFXD-SCA-RLY-DPR-000001", contractor_doc_no="C1",
                 author_id=1, status="closed", revision=0, created_at=T0),
            dict(id=4, report_date=dt.date(2026, 1, 2), doc_no="D" * 80, contractor_doc_no="C4", author_id=2,
                 status="submitted", revision=1),
            dict(id=6, report_date=dt.date(2026, 1, 3), doc_no="D6", contractor_doc_no="C6", author_id=99,
                 status="draft", revision=0),  # 作者不存在（必填外鍵）→ 整筆略過，子資料也一併略過
        ])
        c.execute(T["checklist_result"].insert(), [
            dict(id=1, report_id=1, item_id=1, result="N"),
            dict(id=2, report_id=1, item_id=10, result="W", note="Not officially launched"),
            dict(id=3, report_id=6, item_id=1, result="N"),
            dict(id=4, report_id=1, item_id=99, result="N"),
        ])
        c.execute(T["issue_record"].insert(), [dict(id=1, report_id=1, jira="J" * 500, description="長" * 5000)])
        c.execute(T["report_image"].insert(), [
            dict(id=3, report_id=1, kind="screenshot", filename="a.png", section_id=1, ocr_status="running",
                 ocr_started_at=T0),
            dict(id=4, report_id=4, kind="screenshot", filename="b.png", section_id=2, ocr_status="pending"),
            dict(id=5, report_id=1, kind="screenshot", filename="c.png", section_id=3, ocr_status="done"),
        ])
        c.execute(T["check_report"].insert(), [
            dict(id=2, report_id=1, stage="approve", markdown="# md", ai_status="running", ai_started_at=T0,
                 created_at=T0),
            dict(id=3, report_id=4, stage="submit", markdown="# md2", ai_status="pending", created_at=T0),
        ])
        c.execute(T["ai_provider"].insert(), [dict(id=1, name="Local", preset="ollama", kind="openai", enabled=True,
                                                   priority=10, external=False, send_temperature=True,
                                                   billing="monthly", monthly_token_quota=10 ** 12)])
        c.execute(T["ai_usage"].insert(), [
            dict(id=1, provider_id=1, check_report_id=2, created_at=T0, ok=True, input_tokens=10),
            dict(id=2, provider_id=1, check_report_id=999, created_at=T0, ok=False),  # 快照已刪除
            dict(id=3, provider_id=42, check_report_id=2, created_at=T0, ok=True),  # 服務已刪除
        ])
        c.execute(T["maint_job"].insert(), [
            dict(id=1, kind="restore", param="old", status="pending"),
            dict(id=2, kind="backup", status="running", started_at=T0),
            dict(id=3, kind="backup", status="done", message="ok"),
        ])
        c.execute(T["review_log"].insert(), [dict(id=1, report_id=1, action="approve", actor_id=1),
                                             dict(id=2, report_id=1, action="close", actor_id=8)])
        c.execute(T["audit_log"].insert(), [dict(id=10, action="set_role", actor_id=8, target="x"),
                                            dict(id=11, action="login", actor_id=1, detail="a\x00b")])
        c.execute(T["app_setting"].insert(), [
            dict(key="ai_enabled", value="true"),
            # v4 的 AI 設定頁一儲存就把預先填好的預設位置以絕對路徑寫入（轉換時舊資料夾已搬走）
            dict(key="check_md_dir", value='"/opt/dailyreport/instance/check_reports"'),
            # v4 最後一次健康檢查：轉換後不顯示（新系統重新檢查）
            dict(key="health_last", value='{"at": "2026-01-01T00:00:00", "items": []}'),
        ])
        c.execute(T["delivery"].insert(), [dict(id=1, report_id=1, state="done", closed_at=T0, run_after=T0)])
        c.execute(T["teams_message"].insert(), [dict(id=1, event="close", values="{}", created_at=T0, attempts=0)])
        c.execute(T["user_session"].insert(), [dict(id="sid-1", user_id=1, created_at=T0, last_seen=T0)])
    eng.dispose()
    # SQLAlchemy 寫不出來、但舊資料庫裡可能有的值：無效的 UTF-8、整數欄位存了文字、新版已移除的欄位 / 資料表
    con = sqlite3.connect(path)
    con.execute("UPDATE report_image SET original_name = CAST(X'61FF62' AS TEXT) WHERE id = 5")
    con.execute("UPDATE ai_usage SET input_tokens = 'abc' WHERE id = 2")
    con.execute("ALTER TABLE report ADD COLUMN legacy_flag INTEGER")
    con.execute("CREATE TABLE old_cache (id INTEGER PRIMARY KEY, v TEXT)")
    con.commit()
    con.close()


EXPECTED = {"user": (5, 4), "checklist_item": (2, 2), "report": (3, 2), "checklist_result": (4, 2),
            "report_image": (3, 3), "check_report": (2, 2), "ai_usage": (3, 3), "maint_job": (3, 3),
            "review_log": (2, 1), "audit_log": (2, 2), "app_setting": (3, 3), "issue_record": (1, 1)}


def test_migrate_from_sqlite(app, tmp_path):
    from sqlalchemy import text

    from app import db, sysconf
    from app.models import (AIProvider, AIUsage, AppSetting, AuditLog, ChecklistItem, ChecklistResult, CheckReport, IssueRecord,
                            MaintJob, Report, ReportImage, ReviewLog, User)

    src = tmp_path / "dailyreport.db"
    make_legacy_sqlite(src, app)
    runner = app.test_cli_runner()
    with app.app_context():
        install_id = sysconf.get("install_id")
        assert ChecklistItem.query.count() == 685  # flask seed 已寫入主檔

    # --dry-run：完整轉入一次後回復，列出要清理的項目，資料庫沒有變更
    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(src), "--dry-run"])
    assert res.exit_code == 0, res.output
    assert "只檢查，未寫入" in res.output and "含 NUL 字元，已移除" in res.output
    with app.app_context():
        assert Report.query.count() == 0 and ChecklistItem.query.count() == 685

    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(src)])
    assert res.exit_code == 0, res.output
    out = res.output
    for s in ("user.display_name：含 NUL 字元，已移除 1 筆（id 2）",
              "user.username：超過長度上限 128 字，已截斷 3 筆（id 5、7、8）",
              "user：與前面的資料重複（username 必須唯一），整筆略過 1 筆（id 8）",
              "report.author_id：指向不存在的 user（必填），整筆略過 1 筆（id 6）",
              "report.doc_no：超過長度上限 64 字，已截斷 1 筆（id 4）",
              "checklist_result.report_id：指向不存在的 report（必填），整筆略過 1 筆（id 3）",
              "checklist_result.item_id：指向不存在的 checklist_item（必填），整筆略過 1 筆（id 4）",
              "report_image.section_id：指向不存在的 screenshot_section，已改為空白 1 筆（id 4）",
              "report_image.original_name：不是有效的 UTF-8",
              "ai_usage.check_report_id：指向不存在的 check_report，已改為空白 1 筆（id 2）",
              "ai_usage.provider_id：指向不存在的 ai_provider，已改為空白 1 筆（id 3）",
              "ai_usage.input_tokens：型別不符",
              "ai_provider.monthly_token_quota：超出整數範圍",
              "review_log.actor_id：指向不存在的 user（必填），整筆略過 1 筆（id 2）",
              "audit_log.actor_id：指向不存在的 user，已改為空白 1 筆（id 10）",
              "截圖辨識中 → 等待辨識", "AI 建議產生中 → 等待產生", "舊系統未完成的維護工作",
              "來源有、新版沒有的資料表（略過）：old_cache", "report（legacy_flag）", "筆數核對一致", "已轉入"):
        assert s in out, (s, out)
    for t, (a, b) in EXPECTED.items():
        assert any(line.split()[:3] == [t, str(a), str(b)] for line in out.splitlines()), (t, out)

    with app.app_context():
        assert User.query.count() == 4 and Report.query.count() == 2 and ChecklistItem.query.count() == 2
        assert db.session.get(User, 1).created_at == T0  # 時間（含微秒）原樣保留
        assert db.session.get(AppSetting, "health_last") is None  # v4 的健康檢查結果不帶到新系統
        assert db.session.get(User, 2).display_name == "Bob"
        assert len(db.session.get(User, 5).username) == 128
        assert db.session.get(User, 5).role == "file_manager"  # flask seed：舊版審核者轉換為角色
        assert db.session.get(User, 8) is None
        assert db.session.get(Report, 6) is None and db.session.get(Report, 4).doc_no == "D" * 64
        assert db.session.get(Report, 1).report_date == dt.date(2026, 1, 1)
        # 轉入在 cfxd 設定檔下執行（DR_PROFILE=cfxd）：v4 時寫入的預設值原樣保留，資料庫綁定 cfxd
        assert app.config["DR_PROFILE"] == "cfxd"
        r1 = db.session.get(Report, 1)
        assert (r1.issue_purpose, r1.inspection_time) == ("IFI - Issue for Information", "10:00 AM")
        assert r1.inspection_summary == "There was no issue record reported today."
        from app import profile

        assert profile.db_profile_id() == "cfxd"
        assert {r.id for r in ChecklistResult.query} == {1, 2}
        assert db.session.get(ChecklistResult, 2).not_launched is True  # flask seed：備註寫 Not officially launched
        rec = IssueRecord.query.one()
        assert len(rec.jira) == 128 and len(rec.description) == 5000
        img3, img4, img5 = (db.session.get(ReportImage, i) for i in (3, 4, 5))
        assert img3.ocr_status == "pending" and img3.ocr_started_at is None and img3.section_id == 1
        assert img4.ocr_status == "pending" and img4.section_id is None
        assert img5.ocr_status == "done" and img5.section_id == 3 and img5.original_name == "a�b"
        cr2 = db.session.get(CheckReport, 2)
        assert cr2.ai_status == "pending" and cr2.ai_started_at is None
        assert db.session.get(CheckReport, 3).ai_status == "pending"
        assert db.session.get(AIProvider, 1).monthly_token_quota == INT4_MAX
        assert [(u.id, u.provider_id, u.check_report_id, u.input_tokens) for u in AIUsage.query.order_by(AIUsage.id)] \
            == [(1, 1, 2, 10), (2, 1, None, None), (3, None, 2, 0)]
        assert [(j.id, j.status) for j in MaintJob.query.order_by(MaintJob.id)] \
            == [(1, "error"), (2, "error"), (3, "done")]
        assert "取消" in db.session.get(MaintJob, 1).message
        assert [r.id for r in ReviewLog.query] == [1]
        assert db.session.get(AuditLog, 10).actor_id is None and db.session.get(AuditLog, 11).detail == "ab"
        assert sysconf.get("ai_enabled") is True
        assert sysconf.get("install_id") == install_id  # 轉入前產生的識別碼沿用
        # 舊 instance 底下的匯出位置改成新 instance 底下的相同位置
        from app.ai_providers import get_setting

        assert get_setting("check_md_dir") == os.path.join(app.instance_path, "check_reports")
        assert "設定 check_md_dir（檢查結果.md 匯出位置）：/opt/dailyreport/instance/check_reports → " in out

        # 序號已重設：之後新增的資料接在最大 id 後面，不會主鍵衝突
        u = User(username="new.user", display_name="N")
        db.session.add(u)
        db.session.flush()
        r = Report(report_date=dt.date(2026, 2, 1), doc_no="N", contractor_doc_no="N", author_id=u.id)
        db.session.add(r)
        db.session.flush()
        img = ReportImage(report_id=r.id, kind="screenshot", filename="n.png")
        db.session.add_all([img, AuditLog(action="x"), MaintJob(kind="backup")])
        db.session.commit()
        assert (u.id, r.id, img.id) == (8, 5, 6)
        assert AuditLog.query.order_by(AuditLog.id.desc()).first().id == 12
        assert MaintJob.query.order_by(MaintJob.id.desc()).first().id == 4
        n_seq = db.session.execute(text("SELECT count(*) FROM pg_sequences WHERE schemaname = 'public'")).scalar()
        assert f"序號已重設：{n_seq} 個" in out

    # 已有日報：拒絕再次轉換（不會覆蓋）
    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(src)])
    assert res.exit_code != 0 and "已有 3 份日報" in res.output
    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(src), "--dry-run"])
    assert res.exit_code != 0 and "已有 3 份日報" in res.output


def test_migrate_from_sqlite_refusals(app, tmp_path, empty_database, monkeypatch):
    from app import create_app

    runner = app.test_cli_runner()
    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(tmp_path / "missing.db")])
    assert res.exit_code != 0 and "找不到來源檔案" in res.output
    other = tmp_path / "other.db"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE foo (id INTEGER)")
    con.commit()
    con.close()
    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(other)])
    assert res.exit_code != 0 and "不是日報系統的資料庫" in res.output
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database" * 100)
    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(junk)])
    assert res.exit_code != 0 and "無法以 SQLite 開啟" in res.output

    # 目標還沒有 flask db upgrade：拒絕
    src = tmp_path / "dailyreport.db"
    make_legacy_sqlite(src, app)
    monkeypatch.setenv("DATABASE_URL", empty_database[1])
    empty_app = create_app({"TESTING": True, "DR_SKIP_DB_CHECK": True})
    res = empty_app.test_cli_runner().invoke(args=["migrate-from-sqlite", "--source", str(src)])
    assert res.exit_code != 0 and "flask --app wsgi db upgrade" in res.output, res.output

    # 目標沒有日報、但已有人建立的帳號與設定（例如先 install 再設定）：拒絕，不會清空
    from app import db, sysconf
    from app.models import User

    with app.app_context():
        db.session.add(User(username="sysadmin", display_name="S", role="first_line"))
        sysconf.put("graph_tenant_id", "t")
        db.session.commit()
    res = runner.invoke(args=["migrate-from-sqlite", "--source", str(src)])
    assert res.exit_code != 0 and "目標資料庫已有資料（user 1 筆、app_setting 1 筆）" in res.output, res.output
    with app.app_context():
        assert User.query.count() == 1 and sysconf.get("graph_tenant_id") == "t"


def test_migrate_from_older_sqlite_schema(app, tmp_path):
    """較舊的 v4 結構（沒有 ocr_started_at / ai_started_at 等欄位）：佇列狀態重設不會因為欄位不同而失敗。"""
    from app import db
    from app.models import CheckReport, ReportImage

    src = tmp_path / "dailyreport.db"
    make_legacy_sqlite(src, app)
    con = sqlite3.connect(src)
    con.execute("ALTER TABLE report_image DROP COLUMN ocr_started_at")
    con.execute("ALTER TABLE check_report DROP COLUMN ai_started_at")
    con.execute("ALTER TABLE maint_job DROP COLUMN finished_at")
    con.commit()
    con.close()
    res = app.test_cli_runner().invoke(args=["migrate-from-sqlite", "--source", str(src)])
    assert res.exit_code == 0, res.output
    with app.app_context():
        assert db.session.get(ReportImage, 3).ocr_status == "pending"
        assert db.session.get(CheckReport, 2).ai_status == "pending"


# ---------------------------------------------------------------- 佇列並行領取


def _report_with(app, n_images=0, n_checks=0):
    from app import db, docno
    from app.models import CheckReport, Report, ReportImage, User

    with app.app_context():
        u = User(username="qq", display_name="Q", role="first_line")
        db.session.add(u)
        db.session.flush()
        d = dt.date(2026, 8, 1)
        r = Report(report_date=d, doc_no=docno.doc_no(d), contractor_doc_no=docno.contractor_doc_no(d), author_id=u.id)
        db.session.add(r)
        db.session.flush()
        imgs = [ReportImage(report_id=r.id, kind="screenshot", filename=f"{i}.png", ocr_status="pending")
                for i in range(n_images)]
        checks = [CheckReport(report_id=r.id, stage="submit", markdown="# m", ai_status="pending",
                              created_at=dt.datetime.now() - dt.timedelta(hours=1)) for _ in range(n_checks)]
        db.session.add_all(imgs + checks)
        db.session.commit()
        return [i.id for i in imgs], [c.id for c in checks]


def _claim_concurrently(app, claim, workers=4):
    """多個程序（各自的連線與交易）同時一直領取到佇列空為止；回傳每個程序領到的 id。"""
    barrier, got, errors = threading.Barrier(workers), [[] for _ in range(workers)], []

    def run(i):
        try:
            with app.app_context():
                barrier.wait()
                while True:
                    job = claim()
                    if job is None:
                        return
                    got[i].append(job.id)
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    return got


def test_ocr_claims_are_exclusive_under_concurrency(app):
    """四個 OCR 程序同時領取：每張截圖剛好被領取一次，沒有重複、沒有遺漏。"""
    from app import db, ocr
    from app.models import ReportImage

    ids, _ = _report_with(app, n_images=60)
    got = _claim_concurrently(app, lambda: ocr.claim_next(db, ReportImage))
    flat = [i for g in got for i in g]
    assert sorted(flat) == sorted(ids) and len(flat) == len(set(flat))
    with app.app_context():
        assert {i.ocr_status for i in ReportImage.query} == {"running"}
        assert all(i.ocr_started_at for i in ReportImage.query)


def test_ai_claims_are_exclusive_under_concurrency(app):
    """四個 AI 程序同時領取：每份檢查結果剛好被領取一次；別的程序鎖住的那一筆直接跳過、不等待。"""
    from sqlalchemy import text

    from app import ai, db
    from app import ai_providers as prov
    from app.models import CheckReport

    _, ids = _report_with(app, n_checks=40)
    with app.app_context():
        prov.set_setting("ai_enabled", True)
        db.session.commit()
        # 另一個程序正鎖住第一筆：直接拿下一筆
        other = db.engine.connect()
        other.execute(text("SELECT id FROM check_report WHERE id = :i FOR UPDATE"), {"i": ids[0]})
        first = ai.claim_next(db)
        assert first.id == ids[1] and first.ai_status == "running"
        other.rollback()
        other.close()
    got = _claim_concurrently(app, lambda: ai.claim_next(db))
    flat = [i for g in got for i in g]
    assert sorted(flat + [ids[1]]) == sorted(ids) and len(flat) == len(set(flat))
    with app.app_context():
        assert {c.ai_status for c in CheckReport.query} == {"running"}
