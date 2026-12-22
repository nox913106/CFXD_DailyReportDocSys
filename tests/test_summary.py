"""v5.12.0：截圖報告的 Summary 章節與相關的版面選項（格式由設定檔決定；這裡用虛構的 demo 專案）。"""

import dataclasses
import datetime as dt
import io
import json
import shutil
import subprocess

import pytest
from test_flow import Browser, report_id_from, set_role

from app import profile, summary
from app.profile.schema import SummaryGroup, SummarySpec

DAY = dt.date(2026, 3, 2)
SPEC = SummarySpec("Summary", (SummaryGroup("Firewall", ("IOC", "Site A, Pump house")),
                               SummaryGroup("Switch", ("Site A, Pump house",))))


def _with_summary(app, copy=True):
    P = app.extensions["profile"]
    report = dataclasses.replace(P.report, copy_fields=(*P.report.copy_fields, "screenshot_summary")) if copy else P.report
    profile.attach(app, dataclasses.replace(P, screenshots=dataclasses.replace(P.screenshots, summary=SPEC),
                                            report=report))
    return app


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
    return app


def _new_report(app, day=DAY, user="alice"):
    a = Browser(app)
    a.login(user)
    set_role(app, user, "first_line")
    return a, report_id_from(a.post("/reports/new", {"report_date": day.isoformat()}))


def _get(app, rid):
    from app import db
    from app.models import Report

    return db.session.get(Report, rid)


IDS = [summary.field_id(key) for key, _, _ in SPEC.keys()]
FORM = {IDS[0]: "• Uptime stable.\no VPN tunnel down.\n\n  ", IDS[1]: "", IDS[2]: "No alarm."}


def test_tab_only_when_profile_has_summary(demo_app):
    a, rid = _new_report(demo_app)
    assert f"/reports/{rid}/summary" not in a.get(f"/reports/{rid}/basic")
    a.get(f"/reports/{rid}/summary", status=404)


def test_summary_edit_clean_autosave_and_lock(demo_app):
    from app import db

    _with_summary(demo_app)
    a, rid = _new_report(demo_app)
    html = a.get(f"/reports/{rid}/summary")
    assert f'href="/reports/{rid}/summary"' in html and "<h3>Firewall</h3>" in html and f'name="{IDS[2]}"' in html
    assert "已儲存" in a.post(f"/reports/{rid}/summary", FORM)
    with demo_app.app_context():
        r = _get(demo_app, rid)
        assert r.screenshot_summary == {"Firewall / IOC": "Uptime stable.\nVPN tunnel down.",
                                        "Switch / Site A, Pump house": "No alarm."}
    # 舊頁面（有設定檔已經沒有的欄位）：不存、不清掉原本的內容，而且要回報錯誤
    stale = {**FORM, summary.field_id("Gone / Item"): "typed text", "csrf_token": a.tok}
    res = a.c.post(f"/reports/{rid}/summary", data=stale, headers={"X-Autosave": "1"})
    assert res.status_code == 409 and not res.get_json()["ok"]
    assert "沒有儲存" in a.post(f"/reports/{rid}/summary", {IDS[0]: "x", "summary-0": "y"})
    with demo_app.app_context():
        r = _get(demo_app, rid)
        assert r.screenshot_summary["Switch / Site A, Pump house"] == "No alarm."
        r.screenshot_summary = {**r.screenshot_summary, "Renamed / Item": "kept"}
        db.session.commit()
    a.post(f"/reports/{rid}/summary", {IDS[0]: "Only this one."})  # 沒送的項目與改名前的內容保留
    with demo_app.app_context():
        r = _get(demo_app, rid)
        assert (r.screenshot_summary["Renamed / Item"], r.screenshot_summary["Switch / Site A, Pump house"]) == ("kept", "No alarm.")
    res = a.c.post(f"/reports/{rid}/summary", data={**FORM, IDS[0]: "Autosaved.", "csrf_token": a.tok},
                   headers={"X-Autosave": "1"})
    assert res.status_code == 200 and res.get_json()["ok"]
    with demo_app.app_context():
        r = _get(demo_app, rid)
        assert r.screenshot_summary["Firewall / IOC"] == "Autosaved."
        r.status = "submitted"
        db.session.commit()
    res = a.c.post(f"/reports/{rid}/summary", data={**FORM, "csrf_token": a.tok}, headers={"X-Autosave": "1"})
    assert res.status_code == 409


def test_summary_warning_and_copy_to_next_day(demo_app):
    from app import checks, db

    _with_summary(demo_app)
    a, rid = _new_report(demo_app)
    a.get(f"/reports/{rid}/summary")
    a.post(f"/reports/{rid}/summary", FORM)
    with demo_app.app_context():
        r = _get(demo_app, rid)
        warn = [i for i in checks.run_checks(r).issues if "Summary" in i.message]
        assert [(i.severity, i.area, i.link) for i in warn] == [("警告", "截圖", "summary_tab")]
        assert "1 個" in warn[0].message
        r.status = "approved"
        db.session.commit()
    rid2 = report_id_from(a.post("/reports/new", {"report_date": "2026-03-03"}))
    with demo_app.app_context():
        assert _get(demo_app, rid2).screenshot_summary == _get(demo_app, rid).screenshot_summary


def test_fingerprint_unchanged_without_summary(demo_app):
    from app.pdf import report_pdf

    a, rid = _new_report(demo_app)
    with demo_app.app_context():
        before = report_pdf.content_fingerprint(_get(demo_app, rid))
    _with_summary(demo_app)
    with demo_app.app_context():
        r = _get(demo_app, rid)
        assert report_pdf.content_fingerprint(r) == before
        r.screenshot_summary = {"Firewall / IOC": "ok"}
        assert report_pdf.content_fingerprint(r) != before


def test_outline_skips_empty_and_unknown_keys(demo_app):
    _with_summary(demo_app)
    a, rid = _new_report(demo_app)
    with demo_app.app_context():
        r = _get(demo_app, rid)
        assert summary.outline(r, ["1", "2.1"]) is None  # 沒有任何內容：不印空章節
        r.screenshot_summary = {"Gone / Item": "old"}
        assert summary.outline(r, ["1"]) is None
        r.screenshot_summary = {"Firewall / IOC": "a\nb"}
        code, title, groups = summary.outline(r, ["1", "2", "3.2"])
        assert (code, title, [g[0] for g in groups]) == ("4", "Summary", ["4.1", "4.2"])
        assert groups[0][2][0] == ("4.1.1", "IOC", ["a", "b"]) and groups[0][2][1][2] == []


def test_summary_layout_pages_and_toc():
    from app.pdf import screenshot

    prof = profile.load_dir(__import__("conftest").DEMO_PROFILE_DIR, expect_id="demo")
    long = "word " * 200
    items = [(f"1.1.{i}", f"Item {i}", [long, "短句", "沒有空白的很長字串" * 20]) for i in range(1, 6)]
    doc = screenshot.ScreenshotDoc([], "logo.png", profile=prof, summary=("1", "Summary", [("1.1", "Group", items)]))
    pages = doc._layout_body(3)
    assert len(pages) > 1
    for ops in pages:
        assert ops[-1][0] == "bullet"  # 標題不會單獨留在頁尾
        for op in ops:
            if op[0] == "bullet":
                assert op[3] + screenshot.BULLET_SIZE <= screenshot.BOTTOM
    lines = [op for ops in pages for op in ops if op[0] == "bullet"]
    width = screenshot.BULLET_RIGHT - screenshot.BULLET_TEXT_X
    from app.pdf import fonts

    assert all(fonts.width(op[1], screenshot.font_for(op[1]), screenshot.BULLET_SIZE) <= width + 1 for op in lines)
    assert [e[0] for e in doc._toc_entries()] == [1, 2, 3, 3, 3, 3, 3]
    assert doc._layout_toc() and doc.toc_pages["1"] == 3 and doc.toc_pages["1.1.5"] >= 4


def test_pdf_filename_seq_follows_doc_no(demo_app):
    from app.pdf import report_pdf

    a, rid = _new_report(demo_app)
    with demo_app.app_context(), demo_app.test_request_context():
        P = demo_app.extensions["profile"]
        profile.attach(demo_app, dataclasses.replace(P, pdf=dataclasses.replace(P.pdf, filename="X-{seq:07d}.pdf")))
        r = _get(demo_app, rid)
        assert report_pdf.pdf_filename(r) == "X-0000061.pdf"
        r.doc_no = "DEMO-RP-000090"  # 覆寫文件編號後跟著畫面上的編號
        assert report_pdf.pdf_filename(r) == "X-0000090.pdf"
        r.doc_no = "DEMO-RP-000090-R1"  # 不是本格式的寫法：不能把結尾的 1 當流水號
        assert report_pdf.pdf_filename(r) == "X-0000061.pdf"


def test_whole_percents_add_up():
    from app.pdf.xlsx_chart import _whole_percents

    assert _whole_percents([346 / 392, 5 / 392, 41 / 392]) == [0.88, 0.01, 0.11]
    assert _whole_percents([0.0, 0.0]) == [0.0, 0.0]


def test_long_bullet_does_not_strand_headings():
    from app.pdf import screenshot

    prof = profile.load_dir(__import__("conftest").DEMO_PROFILE_DIR, expect_id="demo")
    long = "word " * 800
    short = ["ok"]
    for bullets in ([long], [*short, long]):
        doc = screenshot.ScreenshotDoc([], "logo.png", profile=prof,
                                       summary=("1", "每日總結", [("1.1", "防火牆", [("1.1.1", "指標", bullets)])]))
        for ops in doc._layout_body(3):
            assert ops[-1][0] == "bullet"


def test_official_pdf_never_overwrites_another_report(demo_app):
    import os

    from app import db, delivery
    from app.models import Delivery

    a, rid = _new_report(demo_app)
    rid2 = report_id_from(a.post("/reports/new", {"report_date": "2026-03-03"}))
    with demo_app.app_context(), demo_app.test_request_context():
        P = demo_app.extensions["profile"]
        profile.attach(demo_app, dataclasses.replace(P, pdf=dataclasses.replace(P.pdf, filename="same.pdf")))
        rel = os.path.join("final_pdf", "2026", "03", "same.pdf")
        db.session.add(Delivery(report_id=rid, state="done", run_after=dt.datetime.now(), pdf_path=rel))
        db.session.add(Delivery(report_id=rid2, state="running", run_after=dt.datetime.now()))
        db.session.commit()
        with pytest.raises(delivery.StepError, match="已使用檔名"):
            delivery._step_pdf(Delivery.query.filter_by(report_id=rid2).one())


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="需要 pdftotext")
@pytest.mark.parametrize("excel, written, shown", [(True, False, False), (False, False, True), (True, True, True)])
def test_overflowing_cell_text_matches_excel_print(demo_app, tmp_path, excel, written, shown):
    import openpyxl
    from openpyxl.styles import Alignment
    from reportlab.pdfgen import canvas

    from app.pdf.xlsx_print import Workbook, render_sheets

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.column_dimensions["A"].width = 8
    ws.row_dimensions[1].height = 15
    ws["A1"] = "ALPHA BRAVO DELTA"
    ws["A1"].alignment = Alignment(wrap_text=True, vertical="center")
    path = tmp_path / "clip.xlsx"
    wb.save(path)
    with demo_app.app_context():
        P = demo_app.extensions["profile"]
        profile.attach(demo_app, dataclasses.replace(P, workbook=dataclasses.replace(P.workbook,
                                                                                     match_excel_print=excel)))
        buf = io.BytesIO()
        cv = canvas.Canvas(buf, pagesize=(595, 842))
        book = Workbook(str(path), recalc=True)
        if written:  # 系統填入的內容（備註等）即使超出列高也不能截掉
            book.set(ws.title, "A1", "ALPHA GAMMA DELTA")
        render_sheets(book, [ws.title], cv, (595, 842))
        cv.save()
    out = tmp_path / "clip.pdf"
    out.write_bytes(buf.getvalue())
    text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True, text=True).stdout
    assert "ALPHA" in text and ("DELTA" in text) is shown


def test_checklist_converter(tmp_path):
    import importlib.util
    import os

    import openpyxl

    spec = importlib.util.spec_from_file_location(
        "from_xlsx", os.path.join(os.path.dirname(os.path.dirname(__file__)), "tools", "checklist", "from_xlsx.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Devices"
    ws.append(["", "No.", "Device Type", "Item", "Device Name", "IP", "Item", "Status Type", "Description", "Result"])
    ws.append(["Net", 1, "Switch", "Core", "SW-01", "192.0.2.1", 1.1, "HA", "Check  HA\nstatus", True])
    ws.append(["", "", "", "", "", "", 1.2, "Log", "Check log", False])
    ws.merge_cells("A2:A3")
    ws.merge_cells("E2:E3")
    ws.append(["", "No.", "Device Type", "Item", "Device Name", "", "Location", "", "Description", "Result"])
    ws.append(["AP", 2, "Wireless", 2.1, "AP-01", "", "L" * 40, "", "Signal", True])
    ws.append(["AP", 3, "Wireless", 2.2, "AP-02", "", "Gate", "", "Signal", "not a checkbox"])
    xlsx = tmp_path / "c.xlsx"
    wb.save(xlsx)
    (tmp_path / "profile.toml").write_text(
        '[[sheets]]\nkey = "physical"\nworkbook_sheet = "Devices"\ncolumns = { normal = "J" }\n', encoding="utf-8")
    assert mod.main([str(tmp_path), str(xlsx)]) == 0
    items = json.loads((tmp_path / "seed" / "checklist.json").read_text(encoding="utf-8"))
    assert [(i["order"], i["item_no"], i["device_name"]) for i in items] == [
        (1, "1.1", "SW-01"), (2, "1.2", "SW-01"), (3, "2.1", "AP-01")]
    assert items[0]["group_item"] == "Core" and items[0]["description"] == "Check HA status"
    assert items[1]["category"] == "Net" and items[2]["location"] == "" and items[2]["sample_note"] == "L" * 40


def test_import_keeps_former_doc_number(app):
    """改了編號寫法後，過去的 Excel 沿用當初發出的編號；不是舊寫法的編號照樣拒絕。"""
    from test_items_import import _browser, _import, _items, build_checklist_xlsx

    from app.models import Report

    P = app.extensions["profile"]
    first = dataclasses.replace(P.doc_numbers[0], former_formats=("CFXD-SCA-OLD-DPR-{seq:06d}",),
                                import_regex=__import__("re").compile(r"CFXD-SCA-(?:RLY|OLD)-DPR-\d{6}"))
    profile.attach(app, dataclasses.replace(P, doc_numbers=(first, *P.doc_numbers[1:])))
    items = _items(app)
    fm = _browser(app, "fm", "file_manager")
    day = dt.date(2026, 11, 2)
    r = _import(fm, "CheckList_2026-11-02.xlsx",
                build_checklist_xlsx(items, day, doc_no="Document ID : CFXD-SCA-OLD-DPR-000894"))
    assert r["status"] == "error"
    r = _import(fm, "CheckList_2026-11-02.xlsx",
                build_checklist_xlsx(items, day, doc_no="Document ID : CFXD-SCA-OLD-DPR-000895"))
    assert r["status"] == "imported", r
    assert any("沿用當初發出的文件編號 CFXD-SCA-OLD-DPR-000895" in w for w in r["warnings"])
    with app.app_context():
        assert Report.query.filter_by(report_date=day).one().doc_no == "CFXD-SCA-OLD-DPR-000895"


NOTES = ["The replacement unit was ordered and the on-site team will install it during the next window. " * 2,
         "設備離線已通報廠商 (vendor ticket opened) 預計下週更換電源模組並持續觀察 " * 3,
         "持續觀察設備狀態並回報廠商處理進度預計下週更換電源模組完成後再次確認" * 2,
         "line one\nline two\nline three\nline four"]


@pytest.mark.parametrize("excel", [False, True])
@pytest.mark.parametrize("note", [*NOTES, "http://example.com/" + "abcdef0123456789" * 8])
def test_filled_text_is_fully_visible(demo_app, note, excel):
    """填入的備註：列高依 _line_count 加高後，每一行的基線都在儲存格裁切框內（抽文字查不出被框住的字）。"""
    import openpyxl
    from openpyxl.styles import Alignment
    from reportlab.pdfgen import canvas

    from app.pdf.report_pdf import _line_count
    from app.pdf.xlsx_print import Workbook, render_sheets

    class Recorder(canvas.Canvas):
        clip, drawn = None, []

        def beginPath(self, *a):
            path = super().beginPath(*a)
            rect = path.rect

            def record(x, y, w, h):
                self.clip = (y, y + h)
                rect(x, y, w, h)

            path.rect = record
            return path

        def drawString(self, x, y, text, *a, **kw):
            self.drawn.append((text, y, self.clip))
            super().drawString(x, y, text, *a, **kw)

    with demo_app.app_context():
        P = demo_app.extensions["profile"]
        profile.attach(demo_app, dataclasses.replace(P, workbook=dataclasses.replace(P.workbook, match_excel_print=excel)))
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.column_dimensions["A"].width = 30
        ws["A1"].alignment = Alignment(wrap_text=True, vertical="center")
        lines = _line_count(ws, "A", 1, note)
        ws.row_dimensions[1].height = lines * (ws["A1"].font.sz or 11) * 1.2917  # 同 _fill_checklist
        buf = io.BytesIO()
        wb.save(buf)
        book = Workbook(io.BytesIO(buf.getvalue()), recalc=True)
        book.set(ws.title, "A1", note)
        cv = Recorder(io.BytesIO(), pagesize=(595, 842))
        cv.drawn = []
        render_sheets(book, [ws.title], cv, (595, 842))
    assert len(cv.drawn) == lines > 1
    for text, base, (low, high) in cv.drawn:
        assert low <= base <= high, text


def test_template_text_wraps_as_before(demo_app):
    """範本的固定文字（比欄寬長的單字）換行方式不變；只有系統填入的文字才逐字切。"""
    import openpyxl
    from openpyxl.styles import Alignment
    from reportlab.pdfgen import canvas

    from app.pdf.xlsx_print import Workbook, render_sheets

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.column_dimensions["A"].width = 8
    ws.row_dimensions[1].height = 60
    ws["A1"] = "Supercalifragilisticexpialidocious"
    ws["A1"].alignment = Alignment(wrap_text=True, vertical="center")
    raw = io.BytesIO()
    wb.save(raw)
    drawn = []

    class Recorder(canvas.Canvas):
        def drawString(self, x, y, text, *a, **kw):
            drawn.append(text)
            super().drawString(x, y, text, *a, **kw)

    def lines(value):
        drawn.clear()
        book = Workbook(io.BytesIO(raw.getvalue()), recalc=True)
        if value:
            book.set(ws.title, "A1", value)
        cv = Recorder(io.BytesIO(), pagesize=(595, 842))
        render_sheets(book, [ws.title], cv, (595, 842))
        return len(drawn)

    with demo_app.app_context():
        assert lines(None) == 1
        assert lines("Supercalifragilisticexpialidocious") == 1  # 填入的和範本相同
        assert lines("Pneumonoultramicroscopicsilicovolcanoconiosis") > 1


@pytest.mark.parametrize("reason", ["short", NOTES[1], NOTES[2]])
def test_alarm_row_height_fits_filled_text(demo_app, reason):
    """Alarm Summary：換行欄填了長文字，列高要容得下實際印出的每一行；短文字維持一行的列高。"""
    from types import SimpleNamespace

    import openpyxl
    from openpyxl.styles import Alignment

    from app.pdf import report_pdf
    from app.pdf.xlsx_print import K_GEOM_Y, LINE_H, Workbook, printed_lines, CHAR_PT

    with demo_app.app_context():
        AS = demo_app.extensions["profile"].workbook.alarm_summary
        col = AS.columns["reason"]
        assert col in AS.wrap_columns
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = AS.sheet
        ws.column_dimensions[col].width = 30
        for c in AS.wrap_columns:
            ws[f"{c}{AS.first_row}"].alignment = Alignment(wrap_text=True, vertical="center")
        raw = io.BytesIO()
        wb.save(raw)
        book = Workbook(io.BytesIO(raw.getvalue()), recalc=True)
        row = SimpleNamespace(**{key: None for key in AS.columns})
        row.reason = reason
        report_pdf._fill_alarm_rows(book, SimpleNamespace(alarm_rows=[row]))
        ws = book.wb[AS.sheet]
        height = ws.row_dimensions[AS.first_row].height
        n = printed_lines(ws[f"{col}{AS.first_row}"], 30 * CHAR_PT, reason)
        if reason == "short":
            assert height == AS.line_height
        else:
            assert n > 1 and height * K_GEOM_Y >= n * 11 * LINE_H
