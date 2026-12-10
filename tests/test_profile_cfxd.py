"""內建 cfxd 設定檔的每個值都等於 v5.0.0 程式中的常數（改由設定檔提供後，CFXD 的行為不變）。

已刪除的舊常數（文件編號、工作表、Alarm Summary 位置、截圖換頁、未上線規則、Report 預設值、PDF 檔名等）
以 v5.0.0 的值寫死在這裡比對；仍然存在的舊常數直接比對。封面 / 截圖的文字與每列高度
以 v5.0.0 app/pdf/cover.py、screenshot.py 的值寫死比對（連同 int / float 型別）。
除了 test_editor_fields_follow_app_profile，都不需要資料庫。
"""

import datetime as dt
import os

import pytest

from app import profile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = profile.load_builtin("cfxd")


def _same(a, b):
    """值與型別都相同（260 與 260.0 不同）。"""
    return a == b and type(a) is type(b)


# ---------------------------------------------------------------- 文件編號


# v5.0.0 app/docno.py（凍結）
LEGACY_BASE_DATE, LEGACY_BASE_SEQ, LEGACY_CONTRACTOR_OFFSET = dt.date(2025, 6, 12), 387, 100


def _legacy_seq(d):
    return LEGACY_BASE_SEQ + (d - LEGACY_BASE_DATE).days


def test_docno_400_dates():
    start = dt.date(2025, 6, 12)
    for i in range(-30, 370):
        d = start + dt.timedelta(days=i * 3)
        assert P.seq(d) == _legacy_seq(d)
        assert P.doc_no(d) == f"CFXD-SCA-RLY-DPR-{_legacy_seq(d):06d}"
        assert P.contractor_doc_no(d) == f"RT230018-CFXD SLA-RP-{_legacy_seq(d) - LEGACY_CONTRACTOR_OFFSET:06d}"
        assert P.doc_values(d) == {"doc_no": P.doc_no(d), "contractor_doc_no": P.contractor_doc_no(d)}
    assert (P.doc_sequence.base_date, P.doc_sequence.base_seq) == (LEGACY_BASE_DATE, LEGACY_BASE_SEQ)
    assert P.doc_numbers[1].offset == -LEGACY_CONTRACTOR_OFFSET


def test_doc_fields_and_import_regexes():
    # v5.0.0 editors.DOC_FIELDS 的欄位與標籤
    assert [(n.field, n.label) for n in P.doc_numbers] == [("doc_no", "Document No."),
                                                           ("contractor_doc_no", "Contractor Doc No.")]
    assert P.doc_numbers[0].import_regex.pattern == r"CFXD-SCA-RLY-DPR-\d{6}"
    assert P.doc_numbers[1].import_regex.pattern == r"RT\d{6}-CFXD SLA-RP-\d{6}"
    assert [n.import_missing for n in P.doc_numbers] == ["warn", "auto"]
    assert P.check_report.import_docno_re.pattern == P.doc_numbers[0].import_regex.pattern


# ---------------------------------------------------------------- 工作表


def test_sheets_and_columns():
    from collections import OrderedDict

    # v5.0.0 checklist_template.CHECK_COLS、helpers.SHEETS、editors.ALARM_CATEGORIES、checks.ALARM_CATEGORY（凍結）
    assert P.check_cols() == {
        "vm": ("Virtual Machines", "F", "H", "J", "L"),
        "software": ("Software", "I", "K", "M", "O"),
        "physical": ("Physical devices", "I", "K", "M", "O"),
        "pi": ("PI", "F", "H", "J", "L"),
    }
    assert list(P.check_cols()) == ["vm", "software", "physical", "pi"]
    assert P.sheet_titles() == OrderedDict([("vm", "VMs, System and Service Status"), ("software", "Software"),
                                            ("physical", "Physical devices"), ("pi", "PI System")])
    assert P.alarm_categories() == {"vm": "Virtual Machines", "software": "Software", "physical": "Physical Devices",
                                    "pi": "PI"}
    assert list(P.alarm_categories().values()) == ["Virtual Machines", "Software", "Physical Devices", "PI"]
    assert [s.key for s in P.sheets if s.show_location] == ["physical"]


def test_workbook_spec():
    w = P.workbook
    a = w.alarm_summary
    # v5.0.0 report_pdf.SHEETS、xlsx_import.REQUIRED_SHEETS、ALARM_FIRST_ROW、ALARM_LINE_H（凍結）
    assert list(w.print_sheets) == ["Alarm Summary", "Summary", "Virtual Machines", "Software", "Physical devices", "PI"]
    assert [a.sheet] + [s.workbook_sheet for s in P.sheets] == ["Alarm Summary", "Virtual Machines", "Software",
                                                                "Physical devices", "PI"]
    assert _same(a.first_row, 7)
    assert _same(a.line_height, 15.5)
    assert a.first_row + a.style_row_offset == 8
    assert (a.date_cell, a.time_cell, a.revision_cell, a.author_cell) == ("I2", "I3", "I4", "I5")
    assert list(a.columns.items()) == [("category", "C"), ("item", "D"), ("device_name", "E"), ("description", "F"),
                                       ("reason", "G"), ("false_alarm", "H"), ("note", "I")]
    assert a.no_column == "B" and a.print_area_start == "A2"
    assert a.presence_columns == ("C", "D", "E", "F", "G") and a.wrap_columns == ("F", "G", "I")
    assert a.same_text_columns == ("E", "F", "G") and a.false_alarm_yes == "Y"
    assert w.checklist_outline == "CheckList" and w.chart_anchor_header == "Qty"
    assert dict(w.header_labels) == {"revision": "Revision Number", "inspection_time": "Inspection Time"}
    assert _same(w.header_value_span, 5) and _same(w.docno_scan_rows, 8)
    assert w.template_display_name == "CFXD SLA - SCADA Daily Inspection CheckList.xlsx"
    assert w.import_glob == "CFXD SLA - SCADA Daily Inspection CheckList*.xlsx"


def test_screenshot_sets():
    # v5.0.0 report_pdf.SCREENSHOT_PAGE_BREAKS、SCREENSHOT_ZWSP（凍結）
    assert P.screenshots.page_breaks == ("4.2", "4.3", "4.4", "5.2", "14.2", "14.3", "15.3", "17.3", "17.5", "18.3",
                                         "19.3", "19.5")
    assert P.screenshots.legacy_zwsp == ("4.2", "4.3")
    codes = {c for c, _ in P.seed.sections}
    assert set(P.screenshots.page_breaks) <= codes


# ---------------------------------------------------------------- 紀錄欄位與列高


# v5.0.0 app/editors.py 的 *_FIELDS（凍結）：編輯頁的欄位與標籤（不含照片列）
V500_EDITOR_FIELDS = {
    "issue": [("received_by", "Received By"), ("received_from", "Received From"), ("received_time", "Received Time"),
              ("report_by", "Report By"), ("reporter_phone", "Reporter Phone No."), ("issue_type", "Issue Type"),
              ("description", "Issue Description"), ("status", "Status"), ("further_action", "Further Action"),
              ("jira", "Issue on Jira")],
    "onsite": [("personnel", "On-site Personnel"), ("recorded_by", "Recorded By"), ("time", "Time"),
               ("title", "Work Title"), ("status", "Work Status"), ("further_action", "Further Action"),
               ("jira", "Work on Jira")],
    "system_update": [("system_name", "System Name"), ("update_personnel", "Update Personnel"),
                      ("backup_support", "Backup Support"), ("time_period", "Time Period"),
                      ("risk_info", "Risk Information"), ("logbook_updated", "Log Book Updated")],
    "true_alarm": [("alarm_item", "Alarm Item"), ("start_time", "Alarm Start Time"), ("end_time", "Alarm End Time"),
                   ("checked_by", "Issue Checked By"), ("recorded_by", "Recorded By"), ("status", "Status"),
                   ("follow_up", "Follow Up")],
    "alarm_row": [("category", "Alarm Category"), ("item", "Item"), ("device_name", "Device Name"),
                  ("description", "Description"), ("reason", "Reason"), ("false_alarm", "False Alarm (Y/N)"),
                  ("note", "Note")],
}
# v5.0.0 editors.records() 的分組標題（凍結）
V500_EDITOR_TITLES = {"issue": "Issue Record（問題記錄）", "onsite": "On-site Record（現場作業）",
                      "system_update": "System Update Record（系統更新）"}


@pytest.mark.parametrize("block", sorted(V500_EDITOR_FIELDS))
def test_editor_fields(block):
    b = getattr(P.records, block)
    assert [(f.key, f.label) for f in b.text_fields()] == V500_EDITOR_FIELDS[block]
    if block in V500_EDITOR_TITLES:
        assert b.editor_title == V500_EDITOR_TITLES[block]


def test_editor_fields_follow_app_profile(app):
    from app import editors

    with app.app_context():
        assert editors.issue_fields() == V500_EDITOR_FIELDS["issue"]
        assert editors.onsite_fields() == V500_EDITOR_FIELDS["onsite"]
        assert editors.sysupdate_fields() == V500_EDITOR_FIELDS["system_update"]
        assert editors.true_alarm_fields() == V500_EDITOR_FIELDS["true_alarm"]
        assert editors.alarm_row_fields() == V500_EDITOR_FIELDS["alarm_row"]
        assert editors.photo_field("onsite").label == "Work Photo"
        assert [(r.label, r.value) for r in editors.shift_rows()] == [
            ("First Line Duty officer", "first_line_officer"), ("Second Line Backup Support", "second_line_support")]


# v5.0.0 app/pdf/cover.py 的表格列（凍結）：(標籤, 欄位, 列高)；列高的 int / float 型別也要相同
V500_SHIFT = ("Shift Record", 15.12, [("First Line Duty officer", "first_line_officer", 15.12),
                                      ("Second Line Backup Support", "second_line_support", 15.12),
                                      ("Document Approved", "approver", 15.24),
                                      ("Document Prepared", "author", 15.12)])
V500_ISSUE = ("Issue Record ", 15.12, [
    ("received_by", "Received By", 15.15), ("received_from", "Received From", 15.24),
    ("received_time", "Received Time", 15.12), ("report_by", "Report By", 15.12),
    ("reporter_phone", "Reporter Phone No.", 15.12), ("issue_type", "Issue Type", 15.24),
    ("description", "Issue Description", 15.84), ("status", "Status", 15.12),
    ("further_action", "Further Action", 15.12), ("jira", "Issue on Jira", 15.24)])
V500_ONSITE = ("On-site Record", 15.12, [
    ("personnel", "On-site Personnel", 15.12), ("recorded_by", "Recorded By", 15.12), ("time", "Time", 15.24),
    ("title", "Work Title", 15.12), ("status", "Work Status", 15.12), ("photo", "Work Photo", 15.15),
    ("further_action", "Further Action", 15.24), ("jira", "Work on Jira", 15.12)])
V500_ONSITE_PHOTO_H = 260  # int
V500_SYSUPDATE = ("System Update Record", 15.12, [
    ("system_name", "System Name", 15.12), ("update_personnel", "Update Personnel", 15.24),
    ("backup_support", "Backup Support", 15.12), ("time_period", "Time Period", 15.12),
    ("risk_info", "Risk Information", 15.12), ("logbook_updated", "Log Book Updated", 15.24)])
V500_TRUE_ALARM = ("True Alarm Record", 15.12, [
    ("alarm_item", "Alarm Item", 15.24), ("start_time", "Alarm Start Time", 17.28),
    ("end_time", "Alarm End Time", 17.28), ("checked_by", "Issue Checked By", 16.92),
    ("recorded_by", "Recorded By", 17.31), ("status", "Status", 15.24), ("screenshot", "Screenshot", 395.29),
    ("follow_up", "Follow Up", 14.92)])


@pytest.mark.parametrize("block,legacy", [("issue", V500_ISSUE), ("onsite", V500_ONSITE),
                                          ("system_update", V500_SYSUPDATE), ("true_alarm", V500_TRUE_ALARM)])
def test_cover_fields_and_heights(block, legacy):
    b = getattr(P.records, block)
    title, section_h, rows = legacy
    assert b.section_title == title and _same(b.section_height, section_h)
    assert [(f.key, f.label) for f in b.fields] == [(k, lb) for k, lb, _ in rows]
    for f, (_, _, h) in zip(b.fields, rows, strict=True):
        assert _same(f.height, h), f.key


def test_cover_shift_and_photo_rows():
    sh = P.records.shift
    title, section_h, rows = V500_SHIFT
    assert sh.section_title == title and _same(sh.section_height, section_h)
    assert [(r.label, r.value) for r in sh.rows] == [(lb, v) for lb, v, _ in rows]
    for r, (_, _, h) in zip(sh.rows, rows, strict=True):
        assert _same(r.height, h)
    assert P.records.issue.section_title == "Issue Record "  # 結尾空白是刻意的
    photo = [f for f in P.records.onsite.fields if f.kind == "photo"]
    assert len(photo) == 1 and photo[0].key == "photo" and _same(photo[0].image_height, V500_ONSITE_PHOTO_H)
    shot = [f for f in P.records.true_alarm.fields if f.kind == "photo"]
    assert len(shot) == 1 and shot[0].key == "screenshot" and _same(shot[0].image_height, 395.29)
    for b in (P.records.issue, P.records.system_update):
        assert all(f.kind == "text" for f in b.fields)


def _cover_doc(data=None):
    from app.pdf.cover import CoverDoc

    d = {"doc_no": "CFXD-SCA-RLY-DPR-000921", "contractor_doc_no": "RT230018-CFXD SLA-RP-000821",
         "issue_purpose": "IFI - Issue for Information", "revision": 0, "date_dot": "2026.11.27",
         "author": "王小明", "approver": "李大華", "month_label": "November 2026", "alarm_new": 1,
         "alarm_known": 22, "alarm_false": 3}
    d.update(data or {})
    return CoverDoc(d, "logo.png", profile=P), d


def test_cover_texts_equal_v500():
    """設定檔的封面文字套入欄位後，等於 v5.0.0 cover.py 寫死的文字（凍結）。"""
    doc, d = _cover_doc()
    c = P.cover
    f = doc.fmt
    assert f(c.header_line1) == "CFXD SLA Project"
    assert f(c.header_line2) == "Daily Work Report" + d["doc_no"]  # 沒有空格（位元組相同）
    assert [f(t) for t in c.title_lines] == ["CFXD SLA Project", "Daily Work Report"]
    assert [(r.label, f(r.value)) for r in c.identity_rows] == [
        ("Document No.", d["doc_no"]), ("Contractor", "Rally Technology Co., Ltd."),
        ("Contractor Doc No.", d["contractor_doc_no"]), ("Issue Purpose", d["issue_purpose"]),
        ("Revision", f"Rev. {d['revision']}"), ("Date", d["date_dot"]), ("Author", d["author"]),
        ("Approval", d["approver"])]
    assert f(c.contents_title) == "Contents"
    assert [(e.prefix or None, f(e.title), e.key) for e in c.contents] == [
        (None, "LIST OF TABLES", "lot"), (None, "REVISION CONTROL", "rev"),
        ("1", f"REPORTS CONTROL ({d['month_label'].upper()})", "s1"), ("2", "INSPECTION RECORD", "s2"),
        ("3", "ON-SITE RECORD/SYSTEM UPDATE RECORD", "s3"), ("4", "DAILY ALARM INSPECTION (TRUE ALARM)", "s4")]
    assert c.tables_title == "List of Tables"
    assert [f(t) for t in c.tables] == [
        f"Table 1 Reports Control ({d['month_label']})", "Table 2 Shift Record and Issue Record",
        "Table 3 On-site Record and System Update Record", "Table 4 Daily Alarm Inspection (True Alarm)"]
    assert c.revision_title == "Revision Control" and c.revision_bullet == "•"
    assert c.revision_heads == ("Revision", "Date", "Status", "Changes", "Author", "Approval")
    assert c.reports_control_heads == ("No.", "Date", "Author", "Report ID")
    assert [f(t) for t in c.headings] == [
        f"Reports Control ({d['month_label']})", "Inspection Record", "On-site Record/System Update Record",
        "Daily Alarm Inspection (True Alarm)"]
    assert [f(t) for t in c.alarm_count_lines] == [
        f"New Alarm: {d['alarm_new']}", f"Known Alarm: {d['alarm_known']}", f"False Alarm: {d['alarm_false']}"]
    assert f(c.outline_root) == "Daily Work Report"
    assert [f(t) for t in c.outline] == [
        "Contents", "List of Tables", "Revision Control", f"1 Reports Control ({d['month_label']})",
        "2 Inspection Record", "3 On-site Record / System Update Record", "4 Daily Alarm Inspection (True Alarm)"]
    assert c.na_text == "N/A"


def test_cover_values_with_braces_are_not_templates():
    """使用者輸入的值只當作欄位值：含大括號也原樣輸出。"""
    doc, _ = _cover_doc({"author": "{doc_no} {0}", "doc_no": "X-{seq}"})
    assert doc.fmt("{author}|{doc_no}") == "{doc_no} {0}|X-{seq}"


def test_screenshot_texts_equal_v500():
    from app.pdf.screenshot import ScreenshotDoc

    doc = ScreenshotDoc([], "logo.png", profile=P)
    sc = P.screenshots
    assert doc.fmt(sc.header_line1) == "Project Name: CFXD SLA Project"
    assert doc.fmt(sc.header_line2) == "Document Title: CFXD SLA Daily Report_Screenshot"
    assert doc.fmt(sc.title) == "CFXD SLA Daily Report _Screenshot"  # 底線前有空格（位元組相同）
    assert doc.fmt(sc.outline_root) == "Screenshot" and doc.fmt(sc.contents_title) == "Contents"


# ---------------------------------------------------------------- 規則、OCR、設定


def test_check_patterns():
    import re

    # v5.0.0 checks.NO_ISSUE、NO_ONSITE（凍結）
    for got, legacy in ((P.checks.no_issue_re, re.compile(r"\bno\b.*\bissue\b|沒有|無", re.I)),
                        (P.checks.no_onsite_re, re.compile(r"\bno\b.*\b(on-?site|work|update)\b|沒有|無", re.I)),
                        # v5.0.0 models.NOT_LAUNCHED_RE（凍結）
                        (P.checks.not_launched_re, re.compile(r"not\s*official(?:ly)?\s*launch", re.I))):
        assert (got.pattern, got.flags) == (legacy.pattern, legacy.flags)
    assert P.checks.record_check == "narrative" and P.checks.alarm_total_rule == "counts"
    assert P.checks.equivalent_words == () and P.checks.approver_required == "警告"
    assert [r.required for r in P.records.shift.rows] == ["錯誤", "警告", None, None]


# v5.0.0 ocr.CLOCK_REGIONS（凍結）
LEGACY_CLOCK_REGIONS = [("taskbar", (0.85, 0.94, 1.0, 1.0)), ("top-right", (0.55, 0.0, 1.0, 0.07))]


def test_ocr_regions():
    from app import ocr

    assert [(r.name, r.box) for r in P.ocr.regions] == LEGACY_CLOCK_REGIONS
    for r, (_, b) in zip(P.ocr.regions, LEGACY_CLOCK_REGIONS, strict=True):
        assert all(_same(x, y) for x, y in zip(r.box, b, strict=True))
    assert P.ocr.enabled and P.ocr.date_order == "MDY"
    assert [ocr.region_label(r.box) for r in P.ocr.regions] == ["右下角", "右上角"]  # 截圖分頁說明文字不變


# v5.0.0 sysconf.DEFAULTS 中 CFXD 的值（凍結；v5.1.0 起 DEFAULTS 改為中性值，CFXD 的值由設定檔提供）
LEGACY_SETTINGS = {
    "sp_folder": "CFXD Daily Report/{yyyy}/{mm}",
    "mail_subject": "CFXD SLA Project - Daily Report_{date}",
    "tracking_name": "CFXD SLA Project Daily Issue Log and Status Tracking_{month_range}.xlsx",
    "warroom_known_keywords": ["Not officially launched", "end-of-life", "EOL", "Certificate Error"],
}


def test_settings_defaults():
    assert {k: (list(v) if isinstance(v, tuple) else v) for k, v in P.settings_defaults.items()} == LEGACY_SETTINGS


# v5.0.0 ai_providers.DEFAULT_SYSTEM_PROMPT 的第一行（凍結）
LEGACY_PROMPT_FIRST_LINE = "你是 CFXD SLA 每日維運日報的審核助理，協助審核者決定核准或退回。"


def test_ai_prompt_subject():
    from app import ai_providers

    first = ai_providers.DEFAULT_SYSTEM_PROMPT_TEMPLATE.replace("{subject}", P.ai.prompt_subject).splitlines()[0]
    assert first == LEGACY_PROMPT_FIRST_LINE


def test_report_defaults_and_copy_fields():
    # v5.0.0 models.Report 的預設值與 views.COPY_REPORT_FIELDS（凍結）
    r = P.report
    assert r.default_issue_purpose == "IFI - Issue for Information"
    assert r.default_inspection_time == "10:00 AM"
    assert r.default_inspection_summary == "There was no issue record reported today."
    assert r.default_onsite_summary == "There was no on-site work or system update performed today."
    assert r.copy_fields == ("issue_purpose", "inspection_time", "inspection_summary", "second_line_support",
                             "onsite_summary", "alarm_false")
    assert r.inspection_time_formats == ("%I:%M %p", "%H:%M", "%I:%M%p") and r.import_time_format == "%I:%M %p"
    assert r.narrative and r.alarm_counts
    assert dt.datetime.strptime(r.default_inspection_time, r.inspection_time_formats[0]).strftime("%H:%M") == "10:00"


def test_pdf_names():
    from types import SimpleNamespace

    for purpose in ("IFC - Issue for Construction", "", None):
        rep = SimpleNamespace(doc_no="CFXD-SCA-RLY-DPR-000896", revision=2, issue_purpose=purpose,
                              report_date=dt.date(2026, 11, 3))
        # v5.0.0 report_pdf.pdf_filename（凍結）
        legacy_purpose = (rep.issue_purpose or "IFI").split(" ")[0]
        expect = (f"{rep.doc_no}_{rep.revision}_{legacy_purpose}_{rep.report_date.isoformat()}"
                  "_CFXD_SLA_Daily_Work_Report.pdf")
        got = P.fmt(P.pdf.filename, doc_no=rep.doc_no, contractor_doc_no="", revision=rep.revision,
                    purpose=(rep.issue_purpose or P.pdf.purpose_fallback).split(" ")[0],
                    date=rep.report_date.isoformat())
        assert got == expect
    # v5.0.0 的 PDF 標題與匯入浮水印（凍結）
    assert P.fmt(P.pdf.title, doc_no="X", contractor_doc_no="") == "X CFXD SLA Daily Work Report"
    assert P.pdf.reissued_by == "CFXD Daily Report System"


def test_seed_is_the_moved_files():
    import hashlib

    seed_dir = os.path.join(ROOT, "app", "profile", "builtin", "cfxd", "seed")
    sha = {f: hashlib.sha256(open(os.path.join(seed_dir, f), "rb").read()).hexdigest() for f in os.listdir(seed_dir)}
    assert sha == {"checklist.json": "c66ce53537883f1969816657ffe60a5322ec62fc5f2a39733e795e1c9b6f0882",
                   "screenshot_sections.json": "7763fab2537306d402787d91d5bf2d217038678b192ae4d95c27bc78785c687f"}
    assert not os.path.exists(os.path.join(ROOT, "app", "seed", "checklist.json"))
    from collections import Counter

    assert Counter(r["sheet"] for r in P.seed.checklist_rows) == {"vm": 89, "software": 10, "physical": 581, "pi": 5}
    assert len(P.seed.sections) == 46
