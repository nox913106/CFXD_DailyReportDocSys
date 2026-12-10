"""demo 設定檔（tests/profiles/demo，虛構專案）的編輯畫面與檢查規則：
沒有說明文字、不計 New / Known / False、逐欄檢查紀錄（record_check = "fields"）、W+F 與告警項數相符的規則、
同義詞（equivalent_words）、值班欄位全部必填、不做 OCR。CFXD 的同一組函式也在這裡比對 v5.0.0 的結果。"""

import datetime as dt
from types import SimpleNamespace

import pytest

from test_flow import Browser, report_id_from, set_role

from app import profile

DAY = dt.date(2026, 3, 2)


@pytest.fixture
def demo_app(monkeypatch, make_database):
    from conftest import profile_env

    from app import create_app

    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", "test")
    monkeypatch.setenv("DATABASE_URL", make_database("demo"))
    profile_env(monkeypatch, "demo")
    app = create_app()
    app.config["TESTING"] = True
    assert app.config["DR_PROFILE"] == "demo"
    return app


def _new_report(app, day=DAY):
    a = Browser(app)
    a.login("alice")
    set_role(app, "alice", "first_line")
    return a, report_id_from(a.post("/reports/new", {"report_date": day.isoformat()}))


def _issues(chk, area=None):
    return [(i.severity, i.area, i.message) for i in chk.issues if area is None or i.area == area]


# ---------------------------------------------------------------- 編輯畫面


def test_demo_basic_page_and_doc_number_saved_twice(demo_app):
    from app import db
    from app.models import Report

    a, rid = _new_report(demo_app)
    html = a.get(f"/reports/{rid}/basic")
    assert "<h3>Shift Record（值班）</h3>" in html
    assert '<label>First Line Duty officer<input name="first_line_officer"' in html
    assert 'placeholder="例：王小明 / 李大華"' in html
    assert "Document Control" not in html  # 撰寫人以下拉選單指派，不是值班輸入欄
    fm = Browser(demo_app)
    fm.login("fiona")
    set_role(demo_app, "fiona", "file_manager")
    fm.get(f"/reports/{rid}/basic")
    for _ in range(2):  # 只有一個文件編號：不會對空白的 contractor_doc_no 做重複檢查
        html = fm.post(f"/reports/{rid}/basic", {"doc_no": "", "revision": "1", "first_line_officer": "王小明",
                                                 "second_line_support": "李大華"})
        assert "已用在" not in html and "已儲存" in html
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        assert (r.doc_no, r.contractor_doc_no) == ("DEMO-RP-000061", "")
        assert (r.first_line_officer, r.second_line_support, r.revision) == ("王小明", "李大華", 1)


def test_demo_records_and_alarms_without_narrative_or_counts(demo_app):
    from app import db
    from app.models import Report

    a, rid = _new_report(demo_app)
    html = a.get(f"/reports/{rid}/records")
    assert 'name="inspection_summary"' not in html and 'name="onsite_summary"' not in html
    assert "<h3>2 Inspection Record</h3>" in html and "<h3>3 Site Work / System Updates</h3>" in html
    assert "Issue on Jira" not in html and "-jira" not in html and "Reporter Phone" not in html
    assert "<h4>Work Photo（現場照片）</h4>" in html  # demo 的 On-site Record 有照片列
    a.post(f"/reports/{rid}/records", {"inspection_summary": "should be ignored", "onsite_summary": "ignored",
                                       "issue-0-description": "Pump trip", "issue-0-jira": "X-1",
                                       "onsite-0-title": "Cable work"})
    html = a.get(f"/reports/{rid}/alarms")
    assert 'name="alarm_new"' not in html and 'name="alarm_known"' not in html and 'name="alarm_false"' not in html
    assert "<h3>4 True Alarms</h3>" in html and "Issue Checked By" not in html and ">Checked By" in html
    a.post(f"/reports/{rid}/alarms", {"alarm_new": "5", "alarm_known": "4", "alarm_false": "3",
                                      "alarmrow-0-category": "Software", "alarmrow-0-device_name": "Historian",
                                      "alarmrow-0-reason": "Disk full", "alarmrow-0-false_alarm": "y"})
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        assert (r.inspection_summary, r.onsite_summary) == ("", "")
        assert [i.description for i in r.issues] == ["Pump trip"] and r.issues[0].jira in (None, "")
        assert [o.title for o in r.onsite_records] == ["Cable work"]
        assert (r.alarm_new, r.alarm_known, r.alarm_false) == (0, 0, 0)
        assert [(x.device_name, x.false_alarm) for x in r.alarm_rows] == [("Historian", "Y")]
        r.alarm_new, r.alarm_known = 2, 1  # 舊資料或匯入的值：新增日報時也不滾動
        db.session.commit()
    rid2 = report_id_from(a.post("/reports/new", {"report_date": (DAY + dt.timedelta(days=1)).isoformat()}))
    with demo_app.app_context():
        r2 = db.session.get(Report, rid2)
        assert (r2.alarm_new, r2.alarm_known) == (0, 0)
        assert [x.device_name for x in r2.alarm_rows] == ["Historian"]  # 告警清單照常沿用


# ---------------------------------------------------------------- 檢查規則


def _prepare(app, rid, results, alarms, base=False):
    """results: {(sheet, item_no): (結果, Note)}，其餘勾 N；alarms: [(分類, 項次, 設備, 說明, Reason)]。"""
    from app import db
    from app.models import AlarmSummaryRow, ChecklistItem, ChecklistResult, Report

    with app.app_context():
        r = db.session.get(Report, rid)
        for res in ChecklistResult.query.filter_by(report_id=rid).join(ChecklistItem):
            res.result, res.note = results.get((res.item.sheet, res.item.item_no), ("N", ""))
        AlarmSummaryRow.query.filter_by(report_id=rid).delete()
        for n, (cat, item, dev, desc, reason) in enumerate(alarms, 1):
            db.session.add(AlarmSummaryRow(report_id=rid, order=n, category=cat, item=item, device_name=dev,
                                           description=desc, reason=reason, false_alarm="N"))
        if base:
            r.status = "approved"
        db.session.commit()


def test_demo_checks_wf_rule_and_equivalent_words(demo_app):
    from app import db
    from app.checks import run_checks
    from app.models import Report

    _, rid = _new_report(demo_app)
    w = {("physical", "1.1"): ("W", "Uplink port offline")}
    _prepare(demo_app, rid, w, [("Physical Devices", "1.1", "Core Switch 1", "Port", "Uplink port down")])
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        r.alarm_new, r.alarm_known, r.alarm_false = 7, 7, 7  # 不計數量：這些值不檢查
        db.session.commit()
        chk = run_checks(r)
        assert _issues(chk, "告警數量") == [] and _issues(chk, "True Alarm") == []
        assert _issues(chk, "告警 vs 備註") == []  # offline = down：同義詞視為相同
        assert _issues(chk, "告警 vs 勾選") == [] and _issues(chk, "勾選 vs 告警") == []

    # 同義詞之外還多了補充說明：由「不一致（警告）」降為「部分相同（提醒）」
    _prepare(demo_app, rid, w, [("Physical Devices", "1.1", "Core Switch 1", "Port", "Uplink port down, cable reseated")])
    with demo_app.app_context():
        assert _issues(run_checks(db.session.get(Report, rid)), "告警 vs 備註") == [
            ("提醒", "告警 vs 備註", "告警 Reason 與檢查表 Note 部分相同（其中一方多了補充說明）")]
    # 對照：不是同義詞時照常是警告
    _prepare(demo_app, rid, w, [("Physical Devices", "1.1", "Core Switch 1", "Port", "Uplink port broken")])
    with demo_app.app_context():
        assert _issues(run_checks(db.session.get(Report, rid)), "告警 vs 備註") == [
            ("警告", "告警 vs 備註", "告警 Reason 與檢查表 Note 不一致")]

    # W+F 勾選數與 Alarm Summary 項數不同
    _prepare(demo_app, rid, {**w, ("software", "2.1"): ("F", "Backup failed")},
             [("Physical Devices", "1.1", "Core Switch 1", "Port", "Uplink port down")])
    with demo_app.app_context():
        chk = run_checks(db.session.get(Report, rid))
        assert _issues(chk, "告警數量") == [
            ("錯誤", "告警數量", "Warning + Failed 勾選數（2）與 Alarm Summary 項數（1）不符")]


def test_demo_checks_fields_mode_shift_and_no_ocr(demo_app):
    from app import db
    from app.check_report import render
    from app.checks import run_checks
    from app.models import IssueRecord, OnsiteRecord, Report, ReportImage, ScreenshotSection, SystemUpdateRecord

    _, rid = _new_report(demo_app)
    _prepare(demo_app, rid, {}, [])
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        r.first_line_officer, r.second_line_support = "", ""
        r.issues.append(IssueRecord(received_by="王小明", description=""))  # 主要欄位空白
        r.issues.append(IssueRecord(received_by="李大華", description="N/A"))  # 主要欄位 N/A
        r.issues.append(IssueRecord(received_by="李大華", description="Pump trip"))
        r.onsite_records.append(OnsiteRecord(title="Cable work"))
        r.system_updates.append(SystemUpdateRecord(system_name="", risk_info="Low"))
        sec = ScreenshotSection.query.order_by(ScreenshotSection.order).first()
        db.session.add(ReportImage(report_id=rid, kind="screenshot", section_id=sec.id, filename="x.png",
                                   ocr_status="pending"))
        db.session.commit()
        chk = run_checks(r)
        assert _issues(chk, "Issue Record") == [("錯誤", "Issue Record", "Issue Record 主要欄位空白")] * 2
        assert [i.ref for i in chk.issues if i.area == "Issue Record"] == ["第1筆", "第2筆"]
        assert _issues(chk, "On-site Record") == []
        assert _issues(chk, "System Update Record") == [
            ("錯誤", "System Update Record", "System Update Record 主要欄位空白")]
        assert _issues(chk, "Inspection Record") == []  # 沒有說明文字：不做敘述檢查
        assert _issues(chk, "Shift Record") == [("錯誤", "Shift Record", "First Line Duty officer 空白"),
                                                ("錯誤", "Shift Record", "Second Line Backup Support 空白")]
        assert _issues(chk, "核准人") == [("錯誤", "核准人", "未指定核准人（文件 Approval 欄會是空白）")]
        assert _issues(chk, "截圖日期") == []  # ocr.enabled = false

        md = render(r, chk, now=dt.datetime(2026, 3, 2, 18, 0))
        assert 'type: "demo-daily-report-check"' in md
        assert "New / Known / False Alarm" not in md and "截圖總數" not in md
        part = md.split("敘述 ↔ 記錄欄位", 2)[2]  # 第二次出現：該組的明細
        assert "Issue Record 主要欄位空白" in part.split("文件資訊（值班人員／核准人）")[0]


def test_demo_cross_day_compare_skips_counts(demo_app):
    from app import db
    from app.checks import run_checks
    from app.models import Report

    _, base = _new_report(demo_app, DAY)
    _, rid = _new_report(demo_app, DAY + dt.timedelta(days=1))
    _prepare(demo_app, base, {}, [], base=True)
    _prepare(demo_app, rid, {("software", "1.1"): ("W", "Stopped")},
             [("Software", "1.1", "App Server A", "Service", "Stopped")])
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        r.alarm_new, r.alarm_known = 0, 3
        db.session.commit()
        chk = run_checks(r)
        assert chk.baseline.id == base and len(chk.new_alarms) == 1
        assert _issues(chk, "跨日比對") == []


@pytest.mark.parametrize("pid,expect", [
    ("cfxd", [("錯誤", "Shift Record", "First Line Duty officer 空白"),
              ("警告", "Shift Record", "Second Line Backup Support 空白"),
              ("警告", "核准人", "未指定核准人（文件 Approval 欄會是空白）")]),  # v5.0.0 的訊息與嚴重度
    ("demo", [("錯誤", "Shift Record", "First Line Duty officer 空白"),
              ("錯誤", "Shift Record", "Second Line Backup Support 空白"),
              ("錯誤", "Shift Record", "Document Control 空白"),
              ("錯誤", "核准人", "未指定核准人（文件 Approval 欄會是空白）")]),
])
def test_shift_required_severities(pid, expect):
    from flask import Flask

    from app import checks
    from conftest import DEMO_PROFILE_DIR

    prof = profile.load_builtin("cfxd") if pid == "cfxd" else profile.load_dir(DEMO_PROFILE_DIR, expect_id="demo")
    app = Flask(__name__)
    profile.attach(app, prof)
    blank = SimpleNamespace(first_line_officer="", second_line_support=" ", author_name="", approver_id=None,
                            approver_name="")
    filled = SimpleNamespace(first_line_officer="A", second_line_support="B", author_name="C", approver_id=None,
                             approver_name="D")
    with app.app_context():
        r = checks.CheckResult()
        checks._check_basic(r, blank)
        assert _issues(r) == expect
        r = checks.CheckResult()
        checks._check_basic(r, filled)
        assert _issues(r) == []


# ---------------------------------------------------------------- 主檔與資料庫綁定


def test_demo_seed_has_no_cfxd_rows(demo_app):
    from app.models import ChecklistItem, ScreenshotSection

    cfxd = profile.load_builtin("cfxd").seed
    cfxd_items = {(x["sheet"], x["item_no"], x["device_name"]) for x in cfxd.checklist_rows}
    cfxd_sections = {(c, t) for c, t in cfxd.sections}
    with demo_app.app_context():
        items = ChecklistItem.query.all()
        assert len(items) == 12 and {i.sheet for i in items} == {"software", "physical"}
        assert not {(i.sheet, i.item_no, i.device_name) for i in items} & cfxd_items
        sections = ScreenshotSection.query.all()
        assert len(sections) == 5 and not {(s.code, s.title) for s in sections} & cfxd_sections


def test_demo_and_cfxd_databases_not_interchangeable(monkeypatch, make_database):
    from conftest import profile_env

    from app import create_app
    from app.profile import ProfileMismatch

    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", "test")
    monkeypatch.setenv("DATABASE_URL", make_database("cfxd"))
    profile_env(monkeypatch, "demo")
    with pytest.raises(ProfileMismatch, match="資料庫屬於文件格式設定檔「cfxd」，目前載入的是「demo」"):
        create_app()
    monkeypatch.setenv("DATABASE_URL", make_database("demo"))
    profile_env(monkeypatch, "cfxd")
    with pytest.raises(ProfileMismatch, match="資料庫屬於文件格式設定檔「demo」，目前載入的是「cfxd」"):
        create_app()
