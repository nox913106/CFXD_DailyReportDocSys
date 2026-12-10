"""demo 設定檔（tests/profiles/demo，虛構專案）下的文件編號、工作表、匯入與新增日報：
只有一個文件編號、兩張檢查表工作表、Alarm Summary 的儲存格位置不同、不計 New / Known / False。
PDF（封面、截圖附件、完整 PDF）見 test_profile_demo_render.py。"""

import datetime as dt
import io
import os
from collections import OrderedDict

import openpyxl
import pytest

from test_flow import Browser, report_id_from, set_role

from app import profile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(ROOT, "tests", "profiles", "demo")
DEMO = profile.load_dir(DEMO_DIR, expect_id="demo")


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


# ---------------------------------------------------------------- 不需要資料庫


def test_demo_doc_values_single_number():
    d = dt.date(2026, 3, 1)
    assert DEMO.seq(d) == 60 and DEMO.seq(dt.date(2026, 1, 1)) == 1
    assert DEMO.doc_values(d) == {"doc_no": "DEMO-RP-000060", "contractor_doc_no": ""}
    assert DEMO.doc_no(d) == "DEMO-RP-000060" and DEMO.contractor_doc_no(d) == ""
    assert [(n.field, n.label) for n in DEMO.doc_numbers] == [("doc_no", "Contractor Doc No.")]
    assert DEMO.doc_number("contractor_doc_no") is None


def test_demo_check_cols_and_sheet_titles():
    assert DEMO.check_cols() == {"software": ("Software", "E", "F", "G", "H"),
                                 "physical": ("Physical devices", "F", "G", "H", "I")}
    assert DEMO.sheet_titles() == OrderedDict([("software", "Software"), ("physical", "Physical devices")])
    assert DEMO.alarm_categories() == {"software": "Software", "physical": "Physical Devices"}
    with pytest.raises(KeyError):
        DEMO.sheet("vm")


def test_facades_follow_the_app_profile(demo_app, make_database, monkeypatch):
    """兩個 app、兩個設定檔：docno / check_cols / sheet_titles / required_sheets 依各自的設定檔。"""
    from conftest import profile_env

    from app import create_app, docno, helpers, xlsx_import
    from app.checklist_template import check_cols
    from app.pdf import report_pdf

    monkeypatch.setenv("DATABASE_URL", make_database("cfxd"))
    profile_env(monkeypatch, "cfxd")
    app = create_app()

    d = dt.date(2026, 3, 1)
    with demo_app.app_context():
        assert docno.doc_values(d) == {"doc_no": "DEMO-RP-000060", "contractor_doc_no": ""}
        assert docno.report_seq(d) == 60
        assert check_cols() == DEMO.check_cols()
        assert list(helpers.sheet_titles()) == ["software", "physical"]
        assert xlsx_import.required_sheets() == ["Alarm Summary", "Software", "Physical devices"]
        assert report_pdf.print_sheets() == ["Alarm Summary", "Software", "Physical devices"]
    with app.app_context():
        assert docno.doc_no(d) == "CFXD-SCA-RLY-DPR-000649"
        assert list(helpers.sheet_titles()) == ["vm", "software", "physical", "pi"]
        assert xlsx_import.required_sheets() == ["Alarm Summary", "Virtual Machines", "Software", "Physical devices",
                                                 "PI"]


# ---------------------------------------------------------------- 檢查項目頁


def test_items_page_redirect_and_unknown_sheet(demo_app):
    b = Browser(demo_app)
    b.login("bob")
    set_role(demo_app, "bob", "second_line")
    r = b.c.get("/checklist-items/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/checklist-items/software")
    assert b.c.get("/checklist-items/vm").status_code == 404
    soft = b.get("/checklist-items/software")
    phys = b.get("/checklist-items/physical")
    assert "<th>Location</th>" not in soft and "<th>Location</th>" in phys  # show_location 來自設定檔


# ---------------------------------------------------------------- 新增日報、文件編號


def test_create_report_uses_profile_values(demo_app):
    from app import db
    from app.models import Report

    a = Browser(demo_app)
    a.login("alice")
    set_role(demo_app, "alice", "first_line")
    rid1 = report_id_from(a.post("/reports/new", {"report_date": "2026-03-01"}))
    with demo_app.app_context():
        r = db.session.get(Report, rid1)
        assert (r.doc_no, r.contractor_doc_no) == ("DEMO-RP-000060", "")
        assert (r.issue_purpose, r.inspection_time) == ("IFR - Issue for Review", "09:00")
        assert (r.inspection_summary, r.onsite_summary) == ("", "")
        r.alarm_new, r.alarm_known = 3, 2
        db.session.commit()
    html = a.get(f"/reports/{rid1}/basic")
    assert '<label>Contractor Doc No.<input value="DEMO-RP-000060" disabled></label>' in html
    assert 'name="contractor_doc_no"' not in html and "Document No.<input" not in html
    # 不計 New / Known / False：新增日報時不滾動 Known
    rid2 = report_id_from(a.post("/reports/new", {"report_date": "2026-03-02"}))
    with demo_app.app_context():
        assert db.session.get(Report, rid2).alarm_known == 0


def test_doc_number_override_single_number(demo_app):
    """只有一個文件編號：不會對空白的 contractor_doc_no 做重複檢查。"""
    from app import db
    from app.models import Report

    a = Browser(demo_app)
    a.login("alice")
    set_role(demo_app, "alice", "first_line")
    rid1 = report_id_from(a.post("/reports/new", {"report_date": "2026-03-01"}))
    rid2 = report_id_from(a.post("/reports/new", {"report_date": "2026-03-02"}))
    fm = Browser(demo_app)
    fm.login("fiona")
    set_role(demo_app, "fiona", "file_manager")
    html = fm.get(f"/reports/{rid2}/basic")
    assert 'name="doc_no"' in html and 'name="contractor_doc_no"' not in html
    html = fm.post(f"/reports/{rid2}/basic", {"doc_no": "", "revision": "0"})
    assert "已用在" not in html
    html = fm.post(f"/reports/{rid2}/basic", {"doc_no": "DEMO-RP-000060", "revision": "0"})
    assert "Contractor Doc No. DEMO-RP-000060 已用在 2026-03-01 的日報" in html
    html = fm.post(f"/reports/{rid2}/basic", {"doc_no": "DEMO-RP-123456", "revision": "0"})
    with demo_app.app_context():
        r1, r2 = db.session.get(Report, rid1), db.session.get(Report, rid2)
        assert (r1.contractor_doc_no, r2.contractor_doc_no) == ("", "")
        assert r2.doc_no == "DEMO-RP-123456"


# ---------------------------------------------------------------- Excel 匯入（Alarm Summary 位置不同）


def _demo_xlsx(app, day, doc_no=None, extra_text=None, alarms=()):
    """依 demo 設定檔排版的 CheckList：Alarm Summary 的值在 H2～H5、告警從第 8 列開始；
    檢查表的文字欄在勾選欄左邊（A 起：Device Name、Item、Status Type、Description、Location）。"""
    from app.checklist_template import active_items

    with app.app_context():
        items = {s: [(i.device_name, i.item_no, i.status_type, i.description, i.location) for i in its]
                 for s, its in active_items().items()}
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Alarm Summary"
    ws["B1"] = "Demo Daily Inspection CheckList Alarm Summary"
    if doc_no:
        ws["F2"] = doc_no
    if extra_text:
        ws["F3"] = extra_text
    ws["H2"] = dt.datetime.combine(day, dt.time())
    ws["H3"] = dt.time(9, 30)
    ws["H4"] = 2
    ws["H5"] = "Demo Author"
    for col, label in zip("BCDEFGHI", ("No.", "Alarm Category", "Item", "Device Name", "Description", "Reason",
                                       "False Alarm (Y/N)", "Note")):
        ws[f"{col}7"] = label  # 表頭列：first_row = 8，所以不算告警
    for k, a in enumerate(alarms):
        r = 8 + k
        ws[f"B{r}"] = k + 1
        for col, v in zip("CDEFGHI", a):
            ws[f"{col}{r}"] = v
    for key, (name, cn, cw, cf, cnote) in DEMO.check_cols().items():
        s = wb.create_sheet(name)
        s["A1"] = "Device Name"
        for r, (dev, no, st, desc, loc) in enumerate(items.get(key, []), 3):
            s.cell(row=r, column=1, value=dev)
            s.cell(row=r, column=2, value=no)
            s.cell(row=r, column=3, value=st)
            s.cell(row=r, column=4, value=desc)
            if cn == "F":
                s.cell(row=r, column=5, value=loc)
            for code, col in (("N", cn), ("W", cw), ("F", cf)):
                s[f"{col}{r}"] = code == ("W" if r == 3 else "N")
            s[f"{cnote}{r}"] = {4: "Not commissioned yet", 5: "Not officially launched"}.get(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_with_moved_alarm_summary(demo_app):
    from app import db, xlsx_import
    from app.models import AlarmSummaryRow, ChecklistResult, Report, User

    day = dt.date(2026, 3, 1)
    alarms = [("Software", "1.1", "App Server A", "Service stopped", "Restarted", "N", "ok"),
              ("Physical Devices", "2.1", "Switch B", "Port down", "Cable", "yes", "")]
    data = _demo_xlsx(demo_app, day, doc_no="DEMO-RP-000060", alarms=alarms,
                      extra_text="RT230018-CFXD SLA-RP-000001")  # 別的專案的編號格式：demo 不掃描
    with demo_app.app_context():
        p = xlsx_import.parse("Demo Daily Inspection CheckList_2026-03-01.xlsx", data)
        assert p.errors == [] and p.report_date == day
        assert (p.inspection_time, p.revision, p.author) == ("09:30", 2, "Demo Author")
        assert (p.doc_no, p.contractor_doc_no) == ("DEMO-RP-000060", "")
        assert [(a["category"], a["item"], a["false_alarm"]) for a in p.alarms] == [
            ("Software", "1.1", "N"), ("Physical Devices", "2.1", "Y")]
        assert set(p.counts) == {"software", "physical"}
        assert sum(c["matched"] for c in p.counts.values()) == 12
        assert p.counts["software"]["W"] == 1 and p.counts["physical"]["W"] == 1

        u = User(username="importer", display_name="Importer", role="second_line")
        db.session.add(u)
        db.session.commit()
        out = xlsx_import.import_one("Demo Daily Inspection CheckList_2026-03-01.xlsx", data, u)
        assert out["status"] == "imported", out
        assert out["message"] == "已匯入：告警 2 筆"  # 不計 New / Known / False
        r = db.session.get(Report, out["report_id"])
        assert (r.doc_no, r.contractor_doc_no, r.inspection_time) == ("DEMO-RP-000060", "", "09:30")
        assert (r.alarm_new, r.alarm_known, r.alarm_false) == (0, 0, 0)
        assert [a.item for a in AlarmSummaryRow.query.filter_by(report_id=r.id).order_by(AlarmSummaryRow.order)] \
            == ["1.1", "2.1"]
        nl = ChecklistResult.query.filter_by(report_id=r.id, not_launched=True).count()
        assert nl == 2  # 兩張工作表第 4 列的備註符合 demo 的 not_launched_re；CFXD 的寫法（第 5 列）不算


def test_import_demo_doc_number_errors(demo_app):
    from app import xlsx_import

    day = dt.date(2026, 3, 1)
    with demo_app.app_context():
        p = xlsx_import.parse("x_2026-03-01.xlsx", _demo_xlsx(demo_app, day, doc_no="DEMO-RP-000061"))
        assert p.errors == ["文件編號錯誤：2026-03-01 的正確文件編號是 DEMO-RP-000060，"
                            "但 Excel 填的是 DEMO-RP-000061（Alarm Summary!F2）"]
        p = xlsx_import.parse("x_2026-03-01.xlsx", _demo_xlsx(demo_app, day))
        assert p.errors == [] and p.doc_no == "DEMO-RP-000060"
        assert "Excel 裡沒有文件編號，依日期推算為 DEMO-RP-000060" in p.warnings
        with pytest.raises(xlsx_import.ImportError_, match="缺少工作表：Software、Physical devices"):
            wb = openpyxl.Workbook()
            wb.active.title = "Alarm Summary"
            buf = io.BytesIO()
            wb.save(buf)
            xlsx_import.parse("x.xlsx", buf.getvalue())
