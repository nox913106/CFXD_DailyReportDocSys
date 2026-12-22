"""資料庫與文件格式設定檔的綁定（app_setting.profile_id）、設定檔的選擇與拒絕啟動訊息、flask profile 指令、
PDF 子程序的設定檔 SHA 檢查，以及 v5.1.0 不改資料庫結構（Alembic、content_fingerprint 欄位）。"""

import json
import os
import shutil

import pytest
from sqlalchemy import text

from app import create_app, db, profile
from app.profile import LEGACY_PROFILE, ProfileError, ProfileMismatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(ROOT, "tests", "profiles", "demo")


@pytest.fixture
def env(monkeypatch):
    """開發模式（FLASK_DEBUG=1、AUTH_MODE=dev）的基本環境；DATABASE_URL 由各測試設定。"""
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", "test")

    def use(url, prof="cfxd"):
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.setenv("DR_PROFILE", prof)
        if prof == "demo":
            monkeypatch.setenv("DR_PROFILE_DIR", DEMO_DIR)
        else:
            monkeypatch.delenv("DR_PROFILE_DIR", raising=False)

    return use


def _bound(app):
    with app.app_context():
        v = profile.db_profile_id()
        db.session.remove()
        return v


def _counts(app):
    from app.models import ChecklistItem, ScreenshotSection

    with app.app_context():
        out = (ChecklistItem.query.count(), ScreenshotSection.query.count())
        db.session.remove()
        return out


def _drop_binding(app):
    with app.app_context():
        db.session.execute(text("DELETE FROM app_setting WHERE key = 'profile_id'"))
        db.session.commit()


def _seed(app):
    from app.seed import run_seed

    with app.app_context():
        try:
            return run_seed()
        finally:
            db.session.rollback()
            db.session.remove()


# ---------------------------------------------------------------- §7.2 的每一種狀態


def test_bound_same_profile(env, make_database):
    env(make_database("cfxd"))
    app = create_app()
    assert _bound(app) == "cfxd" and app.config["DR_PROFILE"] == "cfxd"
    assert len(app.config["DR_PROFILE_SHA"]) == 64
    with app.app_context():
        assert profile.current() is app.extensions["profile"]
        assert profile.check_binding() == []
        assert app.jinja_env.globals["PROFILE"].id == "cfxd"
    assert _seed(app) == []  # 已綁定：不需要變更


def test_bound_other_profile_refused(env, make_database):
    cfxd_url, demo_url = make_database("cfxd"), make_database("demo")
    env(cfxd_url, "demo")
    with pytest.raises(ProfileMismatch, match="^資料庫屬於文件格式設定檔「cfxd」，目前載入的是「demo」：請確認 DR_PROFILE 與資料庫是同一個專案$"):
        create_app()
    app = create_app({"DR_SKIP_DB_CHECK": True})
    with pytest.raises(ProfileMismatch, match="「cfxd」"):
        _seed(app)
    env(demo_url, "cfxd")
    with pytest.raises(ProfileMismatch, match="^資料庫屬於文件格式設定檔「demo」，目前載入的是「cfxd」"):
        create_app()


def test_fresh_database_binds_and_seeds_profile(env, empty_database):
    import flask_migrate

    from app.models import ChecklistItem, ScreenshotSection

    _, url = empty_database
    env(url, "demo")
    app = create_app({"DR_SKIP_DB_CHECK": True})
    with app.app_context():
        flask_migrate.upgrade()
        db.session.remove()
    done = _seed(app)
    assert "記錄文件格式設定檔 demo" in done and "檢查項目 12 項" in done and "截圖章節 5 個" in done
    assert _bound(app) == "demo" and _counts(app) == (12, 5)
    with app.app_context():
        assert {i.sheet for i in ChecklistItem.query} == {"software", "physical"}
        assert not any("CFXD" in (i.device_name or "") for i in ChecklistItem.query)
        assert [s.code for s in ScreenshotSection.query.order_by(ScreenshotSection.order)] == \
            ["1", "2", "2.1", "2.2", "3"]
        db.session.remove()
    assert _seed(app) == []  # 可重複執行：筆數與綁定不變
    assert _bound(app) == "demo" and _counts(app) == (12, 5)
    create_app()  # 可以啟動


def test_legacy_database_adopted_as_cfxd(env, make_database):
    """v5.1.0 以前建立的資料庫（有主檔、沒有 profile_id）：cfxd 可以啟動，flask seed 記錄 cfxd。"""
    env(make_database("cfxd"))
    app = create_app()
    _drop_binding(app)
    assert _bound(app) is None
    create_app()  # 沒有記錄 + cfxd：接受（只讀）
    assert _seed(app) == ["記錄文件格式設定檔 cfxd"]
    assert _bound(app) == LEGACY_PROFILE and _counts(app) == (685, 46)


def test_legacy_database_refused_for_other_profile(env, make_database):
    url = make_database("cfxd")
    env(url)
    _drop_binding(create_app())
    env(url, "demo")
    msg = ("^此資料庫在 v5.1.0 之前建立，已有 CFXD 的檢查項目與截圖章節。若還沒有任何日報，請執行 sudo rallydrs --project test "
           "profile adopt 以「demo」的主檔重建；已有日報時不能更換文件格式設定檔$")
    with pytest.raises(ProfileMismatch, match=msg):
        create_app()
    app = create_app({"DR_SKIP_DB_CHECK": True})
    with pytest.raises(ProfileMismatch, match=msg):
        _seed(app)
    assert _bound(app) is None and _counts(app) == (685, 46)  # 沒有寫入任何資料


def test_absent_binding_without_items_accepted(env, make_database):
    """沒有記錄、也沒有檢查項目：任何設定檔都可以啟動（例如 adopt 中途）。"""
    url = make_database("cfxd")
    env(url)
    app = create_app()
    _drop_binding(app)
    with app.app_context():
        db.session.execute(text("DELETE FROM checklist_item"))
        db.session.commit()
    env(url, "demo")
    app = create_app()
    assert app.config["DR_PROFILE"] == "demo"


# ---------------------------------------------------------------- flask profile adopt / show / check


def _make_report(app):
    import datetime as dt

    from app.models import Report, User

    with app.app_context():
        u = User(username="adopt.user", display_name="王小明")
        db.session.add(u)
        db.session.flush()
        d = dt.date(2026, 3, 2)
        db.session.add(Report(report_date=d, doc_no="DEMO-RP-000061", contractor_doc_no="", author_id=u.id))
        db.session.commit()


def test_profile_adopt(env, make_database):
    from app.models import AuditLog

    url = make_database("cfxd")
    env(url, "demo")
    app = create_app({"DR_SKIP_DB_CHECK": True})
    runner = app.test_cli_runner()
    res = runner.invoke(args=["profile", "adopt"])
    assert res.exit_code != 0 and "--yes" in res.output
    assert _bound(app) == "cfxd"
    res = runner.invoke(args=["profile", "adopt", "--yes"])
    assert res.exit_code == 0, res.output
    assert "已改用文件格式設定檔 demo" in res.output
    assert _bound(app) == "demo" and _counts(app) == (12, 5)
    with app.app_context():
        log = AuditLog.query.filter_by(action="profile_adopt").one()
        assert log.target == "demo" and "cfxd → demo" in log.detail and "刪除檢查項目 685 項" in log.detail
        db.session.remove()
    create_app()  # 綁定 demo 後可以啟動
    env(url, "cfxd")
    with pytest.raises(ProfileMismatch):
        create_app()


def test_profile_adopt_refused_with_reports(env, make_database):
    url = make_database("cfxd")
    env(url, "demo")
    app = create_app({"DR_SKIP_DB_CHECK": True})
    _make_report(app)
    res = app.test_cli_runner().invoke(args=["profile", "adopt", "--yes"])
    assert res.exit_code != 0 and "已有日報，不能更換文件格式設定檔" in res.output
    assert _bound(app) == "cfxd" and _counts(app) == (685, 46)


def test_profile_show_and_check(env, make_database, tmp_path):
    env(make_database("cfxd"))
    app = create_app()
    runner = app.test_cli_runner()
    res = runner.invoke(args=["profile", "show"])
    assert res.exit_code == 0, res.output
    info = json.loads(res.output)
    P = app.extensions["profile"]
    assert info["id"] == "cfxd" and info["version"] == "1.0.0" and info["sha256"] == P.sha256
    assert info["source"] == "builtin" and info["db_profile_id"] == "cfxd"
    assert [s["key"] for s in info["sheets"]] == ["vm", "software", "physical", "pi"]
    assert [n["field"] for n in info["doc_numbers"]] == ["doc_no", "contractor_doc_no"]
    for field, expect in (("identity.display_name", "CFXD SLA"), ("sheets.2.key", "physical"), ("version", "1.0.0"),
                          ("workbook.alarm_summary.first_row", "7"), ("db_profile_id", "cfxd")):
        res = runner.invoke(args=["profile", "show", "--field", field])
        assert res.exit_code == 0 and res.output.strip() == expect, (field, res.output)
    res = runner.invoke(args=["profile", "show", "--field", "identity.nope"])
    assert res.exit_code != 0 and "設定檔沒有 identity.nope" in res.output

    res = runner.invoke(args=["profile", "check", DEMO_DIR])
    assert res.exit_code == 0 and "文件格式設定檔 demo 0.1.0 格式正確" in res.output, res.output
    bad = tmp_path / "bad"
    shutil.copytree(DEMO_DIR, bad)
    t = (bad / "profile.toml").read_text(encoding="utf-8")
    (bad / "profile.toml").write_text(t.replace('key = "received_by"', 'key = "received_on"')
                                      .replace('date_order = "DMY"', 'date_order = "YMD"'), encoding="utf-8")
    res = runner.invoke(args=["profile", "check", str(bad)])
    assert res.exit_code == 1 and "文件格式設定檔 demo 格式錯誤：ocr.date_order" in res.output, res.output
    t = (bad / "profile.toml").read_text(encoding="utf-8").replace('date_order = "YMD"', 'date_order = "DMY"')
    (bad / "profile.toml").write_text(t, encoding="utf-8")
    res = runner.invoke(args=["profile", "check", str(bad)])
    assert res.exit_code == 1 and "received_on 不是 IssueRecord 的欄位" in res.output, res.output


def test_profile_commands_skip_binding_check(env, make_database, monkeypatch):
    """flask profile … 在 PRE_HEAD_COMMANDS：資料庫屬於別的設定檔時仍可執行（例如升級前確認、adopt）。"""
    import sys

    env(make_database("cfxd"), "demo")
    monkeypatch.setattr(sys, "argv", ["/opt/rallydrs/test/.venv/bin/flask", "--app", "wsgi", "profile", "show"])
    app = create_app()
    assert app.config["DR_PROFILE"] == "demo"
    monkeypatch.setattr(sys, "argv", ["gunicorn"])
    with pytest.raises(ProfileMismatch):
        create_app()


# ---------------------------------------------------------------- 選擇設定檔與拒絕啟動


def test_selection_rules(monkeypatch, caplog):
    monkeypatch.delenv("DR_PROFILE", raising=False)
    monkeypatch.delenv("DR_PROFILE_DIR", raising=False)
    # 沒有 DR_PROFILE：有與專案代號同名的內建設定檔就用它（v5.0.0 的 app.env 不需要修改）
    assert profile.select({}, "cfxd", lenient=False).id == "cfxd"
    # 開發 / 測試：cfxd 並記錄警告
    with caplog.at_level("WARNING", logger="app.profile"):
        assert profile.select({}, "dev", lenient=True).id == "cfxd"
    assert "沒有設定 DR_PROFILE" in caplog.text
    with pytest.raises(RuntimeError, match=r"^沒有設定 DR_PROFILE（文件格式設定檔，例如 cfxd）：請用 sudo rallydrs "
                                           r"--project <專案> install --profile <設定檔> 指定，或在 app.env 設定後重新啟動$"):
        profile.select({}, "te", lenient=False)
    monkeypatch.setenv("DR_PROFILE", "nope")
    with pytest.raises(RuntimeError, match=r"^找不到文件格式設定檔 nope（內建：cfxd；外部設定檔請設定 DR_PROFILE_DIR）$"):
        profile.select({}, "cfxd", lenient=True)
    monkeypatch.setenv("DR_PROFILE", "Bad Id")
    with pytest.raises(RuntimeError, match="DR_PROFILE='Bad Id' 格式不正確"):
        profile.select({}, "cfxd", lenient=True)
    monkeypatch.setenv("DR_PROFILE", "demo")
    monkeypatch.setenv("DR_PROFILE_DIR", DEMO_DIR)
    assert profile.select({}, "x1", lenient=True).id == "demo"
    monkeypatch.setenv("DR_PROFILE", "other")
    with pytest.raises(RuntimeError, match="與選用的設定檔 other 不同"):
        profile.select({}, "x1", lenient=True)
    monkeypatch.delenv("DR_PROFILE")
    with pytest.raises(RuntimeError, match="設定了 DR_PROFILE_DIR 但沒有設定 DR_PROFILE"):
        profile.select({}, "x1", lenient=True)
    monkeypatch.setenv("DR_PROFILE", "demo")
    monkeypatch.setenv("DR_PROFILE_DIR", "tests/profiles/demo")
    with pytest.raises(RuntimeError, match="必須是絕對路徑"):
        profile.select({}, "x1", lenient=True)


def test_startup_refusals(monkeypatch, tmp_path):
    """正式環境（沒有 FLASK_DEBUG）：設定檔有問題時 create_app 拒絕啟動，訊息為繁體中文。"""
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg:///unused")
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    monkeypatch.delenv("DR_PROFILE", raising=False)
    with pytest.raises(RuntimeError, match="^沒有設定 DR_PROFILE（文件格式設定檔"):
        create_app()
    monkeypatch.setenv("DR_PROFILE", "te")
    with pytest.raises(RuntimeError, match="^找不到文件格式設定檔 te（內建：cfxd"):
        create_app()
    bad = tmp_path / "te"
    shutil.copytree(DEMO_DIR, bad)
    t = (bad / "profile.toml").read_text(encoding="utf-8").replace('id = "demo"', 'id = "te"')
    (bad / "profile.toml").write_text(t.replace("[ocr]\n", "[ocr]\nlanguage = \"en\"\n"), encoding="utf-8")
    monkeypatch.setenv("DR_PROFILE_DIR", str(bad))
    monkeypatch.setattr(os, "access", lambda p, m: False)  # 不可寫入（root 執行測試時也模擬服務帳號）
    with pytest.raises(RuntimeError, match=r"^文件格式設定檔 te 格式錯誤：ocr.language：不認得的設定$"):
        create_app()
    (bad / "profile.toml").write_text(t.replace("profile_format = 1", "profile_format = 3"), encoding="utf-8")
    with pytest.raises(RuntimeError, match=r"^文件格式設定檔 te 的格式版本 3 不支援（本版支援 1）$"):
        create_app()
    (bad / "profile.toml").unlink()
    with pytest.raises(RuntimeError, match=r"^文件格式設定檔 te 無法讀取：.*profile.toml："):
        create_app()
    monkeypatch.delenv("DR_PROFILE_DIR")
    monkeypatch.setenv("DR_PROFILE", "cfxd")
    with pytest.raises(RuntimeError, match="DR_PROFILE_OBJ 只能在測試中使用"):
        create_app({"DR_PROFILE_OBJ": profile.load_dir(DEMO_DIR)})


def test_profile_obj_in_tests(env, make_database):
    env(make_database("demo"), "cfxd")  # 環境變數指 cfxd，DR_PROFILE_OBJ 優先
    app = create_app({"TESTING": True, "DR_PROFILE_OBJ": profile.load_dir(DEMO_DIR)})
    assert app.config["DR_PROFILE"] == "demo" and _bound(app) == "demo"


def test_two_apps_two_profiles_in_one_process(env, make_database):
    """一個程序中兩個 app 各自的設定檔，互不影響（沒有模組層級的快取）。"""
    env(make_database("cfxd"))
    a = create_app()
    env(make_database("demo"), "demo")
    b = create_app()
    with a.app_context():
        assert profile.current().id == "cfxd"
        with b.app_context():
            assert profile.current().id == "demo"
        assert profile.current().id == "cfxd"


# ---------------------------------------------------------------- PDF 子程序


def test_render_subprocess_profile_sha(env, make_database, tmp_path, monkeypatch):
    """子程序以相同的設定檔產生 PDF；設定檔在服務啟動後被修改時拒絕產生。"""
    from app.pdf import render_proc

    prof_dir = tmp_path / "cfxd_copy"
    shutil.copytree(os.path.join(ROOT, "app", "profile", "builtin", "cfxd"), prof_dir)
    url = make_database("cfxd")
    env(url)
    monkeypatch.setenv("DR_PROFILE_DIR", str(prof_dir))
    app = create_app()
    assert app.extensions["profile"].source == str(prof_dir)
    out = str(tmp_path / "x.pdf")
    with app.app_context():
        # 設定檔相同：子程序通過 SHA 檢查（之後才發現沒有這份日報）
        with pytest.raises(RuntimeError, match="找不到日報 999999"):
            render_proc.preview_to_file(999999, out, timeout=120)
        with open(prof_dir / "profile.toml", "a", encoding="utf-8") as fh:
            fh.write("# 服務啟動後修改\n")
        with pytest.raises(RuntimeError, match=r"文件格式設定檔在服務啟動後被修改（[0-9a-f]{12} ≠ [0-9a-f]{12}）：請重新啟動服務"):
            render_proc.preview_to_file(999999, out, timeout=120)


def test_render_main_sha_mismatch(env, make_database, monkeypatch, capsys):
    from app.pdf import render_proc

    env(make_database("cfxd"))
    monkeypatch.setenv("DR_PROFILE_EXPECT_SHA", "0" * 64)
    assert render_proc._main(1, "/nonexistent/x.pdf") == render_proc.PROFILE_CHANGED_EXIT
    assert "文件格式設定檔在服務啟動後被修改（000000000000 ≠ " in capsys.readouterr().err


# ---------------------------------------------------------------- 資料庫結構不變


def test_alembic_head_unchanged():
    from app.dbcheck import head_revision

    versions = os.path.join(ROOT, "migrations", "versions")
    files = sorted((f for f in os.listdir(versions) if f.endswith(".py")), key=lambda f: [int(x) for x in f[1:].split("_")[:3]])
    # v5.1.0（文件格式設定檔）不需要結構變更；v5.2.0 加平台入口；之後加直接訪問閘門的 gate_hit
    # （見 test_portal_foundation.py）；v5.5.0 加個別指定的平台管理員 user.platform_admin；v5.10.0 加 storage_sample
    assert files == ["v5_0_0_baseline.py", "v5_2_0_portal.py", "v5_3_0_access_gate.py", "v5_5_0_platform_admin.py",
                     "v5_9_0_tutorials.py", "v5_10_0_storage_samples.py", "v5_11_0_host_analysis.py",
                     "v5_12_0_screenshot_summary.py"]
    assert head_revision() == "v5_12_0_screenshot_summary"


def test_autogenerate_empty(app):
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext

    with app.app_context():
        with db.engine.connect() as conn:
            mc = MigrationContext.configure(conn, opts={"compare_type": True})
            diff = [d for d in compare_metadata(mc, db.metadata)
                    if d[0] != "remove_table" or d[1].name != "alembic_version"]
        assert diff == [], diff


FROZEN_COLUMNS = {
    "report": ["alarm_false", "alarm_known", "alarm_new", "approver_id", "approver_name", "author_id",
               "contractor_doc_no", "created_at", "doc_no", "first_line_officer", "id", "import_meta",
               "inspection_summary", "inspection_time", "issue_purpose", "onsite_summary", "report_date",
               "review_comment", "reviewed_at", "reviewed_by_id", "reviewed_on_behalf_of_id", "revision",
               "second_line_support", "status", "submitted_at", "submitted_by_id", "updated_at", "updated_by_id",
               "void_reason", "void_request_reason", "void_requested_at", "void_requested_by_id", "voided_at",
               "voided_by_id"],
    "issue_record": ["description", "further_action", "id", "issue_type", "jira", "received_by", "received_from",
                     "received_time", "report_by", "report_id", "reporter_phone", "status"],
    "onsite_record": ["further_action", "id", "jira", "personnel", "recorded_by", "report_id", "status", "time",
                      "title"],
    "system_update_record": ["backup_support", "id", "logbook_updated", "report_id", "risk_info", "system_name",
                             "time_period", "update_personnel"],
    "true_alarm_record": ["alarm_item", "checked_by", "end_time", "follow_up", "id", "recorded_by", "report_id",
                          "start_time", "status"],
    "alarm_summary_row": ["category", "description", "device_name", "false_alarm", "id", "item", "note", "order",
                          "reason", "report_id"],
    "checklist_result": ["id", "item_id", "not_launched", "note", "report_id", "reported", "result"],
}


def test_fingerprint_columns_frozen():
    """content_fingerprint 依這些資料表的所有欄位計算：不能增減欄位（已發出 PDF 的 SHA 才能重算）。
    之後新增的欄位要在 content_fingerprint 裡排除（或只在有內容時另外列入），才能登記在 added。"""
    added = {"report": {"screenshot_summary"}}  # v5.12.0：有內容時另外列入，見 tests/test_summary.py
    tables = db.metadata.tables
    for name, cols in FROZEN_COLUMNS.items():
        assert sorted(set(tables[name].columns.keys()) - added.get(name, set())) == cols, name


def test_profile_error_is_runtime_error():
    assert issubclass(ProfileError, RuntimeError) and issubclass(ProfileMismatch, RuntimeError)


def test_init_app_api(monkeypatch):
    from flask import Flask

    monkeypatch.setenv("DR_PROFILE", "demo")
    monkeypatch.setenv("DR_PROFILE_DIR", DEMO_DIR)
    a = Flask("profile_api")
    a.config["DR_PROJECT"] = "x1"
    prof = profile.init_app(a, {"TESTING": True})
    assert a.extensions["profile"] is prof and prof.id == "demo"
    assert a.config["DR_PROFILE"] == "demo" and a.config["DR_PROFILE_SHA"] == prof.sha256
    assert a.jinja_env.globals["PROFILE"] is prof
    with a.app_context():
        assert profile.current() is prof
