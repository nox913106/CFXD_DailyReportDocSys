"""demo 設定檔（tests/profiles/demo，虛構專案）的封面與截圖附件：文字、欄位與旗標相關的版面都來自設定檔。

- 不需要資料庫的部分：直接用 CoverDoc / ScreenshotDoc 畫在記錄呼叫的 canvas 上，檢查
  report.narrative = false（不畫說明文字、表格從 cover.layout 的位置開始）與
  report.alarm_counts = false（沒有 New / Known / False 行、Table 4 從 cover.layout 的位置開始）。
- test_demo_profile_renders：demo 資料庫（seed 綁定 demo）、從網頁新增日報，產生封面、截圖附件與完整的
  正式 / 預覽 PDF（demo 排版的合成範本），取出的文字沒有 CFXD 的用語。
"""

import importlib.util
import io
import os
import shutil

import pytest

from test_flow import Browser, report_id_from, set_role

from app import profile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = profile.load_dir(os.path.join(ROOT, "tests", "profiles", "demo"), expect_id="demo")
CFXD = profile.load_builtin("cfxd")
ASSETS = os.path.join(ROOT, "tests", "golden", "assets")
FORBIDDEN = ("CFXD", "SCADA", "Jira")


def _require_fonts():
    from app.pdf import fonts

    if not any(os.path.exists(os.path.join(d, "Carlito-Regular.ttf")) for d in fonts.SYSTEM_DIRS):
        pytest.skip("沒有 Carlito 字型（fonts-crosextra-carlito）")
    fonts.configure(None)


def _logo():
    from app.pdf import report_pdf

    return os.path.join(report_pdf.ASSETS, "logo_word.png")


class _Recorder:
    """記錄 drawString（頁次、x、文字 top、字）與書籤；其餘呼叫照常畫到真正的 canvas。"""

    def __init__(self):
        from app.pdf import report_pdf

        self.cv = report_pdf._Canvas(io.BytesIO(), pagesize=report_pdf.PAGE)
        self.page = 1
        self.strings = []
        self.outline = []

    def drawString(self, x, y, s, *a, **kw):
        from app.pdf.cover import PAGE_H

        self.strings.append((self.page, x, PAGE_H - y, s))
        return self.cv.drawString(x, y, s, *a, **kw)

    def addOutlineEntry(self, title, key, level=0, *a, **kw):
        self.outline.append((level, title))
        return self.cv.addOutlineEntry(title, key, level, *a, **kw)

    def showPage(self):
        self.page += 1
        return self.cv.showPage()

    def __getattr__(self, name):
        return getattr(self.cv, name)

    def texts(self):
        return [s for _, _, _, s in self.strings]

    def baseline_of(self, s):
        """字串 s（第一次出現）的 (頁次, 基線到頁頂的距離)。"""
        return next((p, b) for p, _, b, t in self.strings if t == s)


def _data(**kw):
    d = {
        "doc_no": "DEMO-RP-000060", "contractor_doc_no": "", "issue_purpose": "IFR - Issue for Review",
        "revision": 0, "date_dot": "2026.03.01", "author": "王小明", "approver": "李大華",
        "revisions": [{"rev": 0, "date": "2026-03-01", "status": "IFR", "changes": "Issue for Review",
                       "author": "王小明", "approval": "李大華"}],
        "month_label": "March 2026", "reports": [("2026-03-01", "王小明", "DEMO-RP-000060")],
        "inspection_summary": "NARRATIVE-INSPECTION should not be printed", "first_line_officer": "王小明",
        "second_line_support": "李大華", "issues": [{"received_by": "王小明", "description": "Pump offline"}],
        "onsite_summary": "NARRATIVE-ONSITE should not be printed", "onsite": [{"title": "Cable check"}],
        "system_updates": [], "onsite_images": [], "alarm_new": 7, "alarm_known": 8, "alarm_false": 9,
        "true_alarms": [{"alarm_item": "Feeder trip"}], "alarm_images": [],
    }
    d.update(kw)
    return d


def _draw_cover(prof, data):
    from app.pdf.cover import CoverDoc

    rec = _Recorder()
    CoverDoc(data, _logo(), profile=prof).render(rec)
    return rec


def _text_top(baseline, size=12):
    """text() 的基線 = top + 0.75 × 字級（Calibri）。"""
    return round(baseline - 0.75 * size, 2)


# ---------------------------------------------------------------- 引擎（不需要資料庫）


def test_demo_cover_without_narrative():
    _require_fonts()
    from app.pdf.cover import TEXT_DY

    rec = _draw_cover(DEMO, _data())
    texts = rec.texts()
    assert not any("NARRATIVE" in t for t in texts)  # 不畫說明文字
    assert "Inspection Record" in texts and "Site Work / System Updates" in texts  # 章節標題照畫
    top = DEMO.cover.layout.record_table_top_without_narrative
    p2, b2 = rec.baseline_of("Shift Record")
    p3, b3 = rec.baseline_of("On-site Record")
    assert p2 != p3
    assert _text_top(b2) == round(top + TEXT_DY, 2)  # Table 2 從 cover.layout 的位置開始
    assert _text_top(b3) == round(top + TEXT_DY, 2)  # Table 3 也是


def test_cfxd_cover_keeps_narrative():
    _require_fonts()
    from app.pdf.cover import TEXT_DY

    rec = _draw_cover(CFXD, _data(doc_no="CFXD-SCA-RLY-DPR-000001", contractor_doc_no="RT-1"))
    texts = rec.texts()
    assert "NARRATIVE-INSPECTION should not be printed" in texts
    _, b = rec.baseline_of("Shift Record")
    assert _text_top(b) == round(158.18 + TEXT_DY, 2)


def test_demo_cover_without_alarm_counts():
    _require_fonts()
    from app.pdf.cover import TEXT_DY

    rec = _draw_cover(DEMO, _data())
    texts = rec.texts()
    assert not any(t.startswith(("New Alarm", "Known Alarm", "False Alarm")) for t in texts)
    p_head, _ = rec.baseline_of("True Alarms")
    p_sec, b = rec.baseline_of("True Alarm Record")
    assert p_head == p_sec
    assert _text_top(b) == round(DEMO.cover.layout.true_alarm_table_top_without_counts + TEXT_DY, 2)


def test_cfxd_cover_alarm_counts():
    _require_fonts()
    rec = _draw_cover(CFXD, _data(doc_no="CFXD-SCA-RLY-DPR-000001", contractor_doc_no="RT-1"))
    texts = rec.texts()
    assert ["New Alarm: 7", "Known Alarm: 8", "False Alarm: 9"] == [t for t in texts if "Alarm: " in t]


def test_demo_cover_texts_and_fields():
    _require_fonts()
    rec = _draw_cover(DEMO, _data())
    texts = rec.texts()
    joined = "\n".join(texts)
    for word in FORBIDDEN:
        assert word not in joined
    assert "Document No." not in texts and "Contractor Doc No." in texts
    assert texts.count("Demo Offshore Wind Project") >= 2  # 封面標題與第 2 頁起的頁首
    assert "Demo Daily Work Report DEMO-RP-000060" in texts  # header_line2
    assert "Document Control" in texts and "Document Prepared" not in texts
    assert "Issue Description" in texts and "Received From" not in texts and "Log Book Updated" not in texts
    assert "Issue Record " not in texts and "Issue Record" in texts
    assert "Table 4 True Alarms" in texts and "REPORTS CONTROL (MARCH 2026)" in texts
    assert "Work Photo" in texts  # 沒有照片：一列 N/A
    assert rec.outline[0] == (0, "Demo Daily Work Report")
    assert [t for lv, t in rec.outline if lv == 1] == [
        "Contents", "List of Tables", "Revision Control", "1 Reports Control (March 2026)", "2 Inspection Record",
        "3 Site Work / System Updates", "4 True Alarms"]


def test_demo_cover_photo_rows(tmp_path):
    """照片列用設定檔的 image_height（demo：現場 240、截圖 380.0）；只有第一筆放圖。"""
    _require_fonts()
    from app.pdf.cover import CoverDoc

    img = str(tmp_path / "photo.png")
    shutil.copyfile(os.path.join(ASSETS, "photo.png"), img)
    doc = CoverDoc(_data(onsite=[{"title": "A"}, {"title": "B"}], onsite_images=[img]), _logo(), profile=DEMO)
    rows = doc._record_rows(DEMO.records.onsite, doc.d["onsite"], photo=lambda i: doc.d["onsite_images"] if i == 0
                            else [])
    images = [r for r in rows if r[0] == "image"]
    assert images == [("image", "Work Photo", [img], 240)] and type(images[0][3]) is int
    assert ("row", "Work Photo", "N/A", 15.12) in rows  # 第二筆沒有照片
    assert [r[1] for r in rows if r[0] == "section"] == ["On-site Record", "On-site Record"]


def test_demo_screenshot_texts():
    _require_fonts()
    from app.pdf.screenshot import ScreenshotDoc

    rec = _Recorder()
    sections = [{"code": "1", "title": "Monitoring Overview", "level": 1, "page_break": False, "images": []},
                {"code": "2.1", "title": "Application Server", "level": 2, "page_break": True, "images": []}]
    ScreenshotDoc(sections, _logo(), profile=DEMO).render(rec)
    texts = rec.texts()
    assert "Demo Daily Work Report - Screenshots" in texts
    assert "Project Name: Demo Offshore Wind Project" in texts
    assert "Document Title: Demo Daily Work Report - Screenshots" in texts
    assert not any(w in "\n".join(texts) for w in FORBIDDEN)
    assert rec.outline[:2] == [(0, "Screenshots"), (1, "Contents")]


# ---------------------------------------------------------------- demo 資料庫：封面、截圖附件與完整 PDF


def _synth():
    spec = importlib.util.spec_from_file_location("golden_synth_template",
                                                  os.path.join(ROOT, "tests", "golden", "synth_template.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _demo_template(path, app):
    """demo 排版的合成 CheckList 範本：Alarm Summary 的值在 H2～H5、告警從第 8 列開始，兩張檢查表。"""
    from app.checklist_template import active_items

    synth = _synth()
    spec = {
        "sheet_order": ["Alarm Summary", "Summary", "Software", "Physical devices"],
        "alarm": {
            "sheet": "Alarm Summary", "title": "Demo Daily Inspection CheckList Alarm Summary",
            "labels": {"G2": "Inspection Date", "G3": "Inspection Time", "G4": "Revision Number", "G5": "Recorded By"},
            "date": "H2", "time": "H3", "revision": "H4", "author": "H5", "doc_cell": "F2",
            "header_row": 7, "first_row": 8, "last_row": 20, "style_row": 9, "columns": "BCDEFGHI",
            "headers": ["No.", "Category", "Item", "Device Name", "Description", "Reason", "False Alarm (Y/N)", "Note"],
            "widths": {"A": 2.5, "B": 5, "C": 16, "D": 8, "E": 18, "F": 34, "G": 30, "H": 10, "I": 26},
            "wrap": "FGI", "print_area": "A2:I20", "scale": 62, "row_break": 14,
        },
        "doc_formula": '="DEMO-RP-"&TEXT(1+({date}-DATE(2026,1,1)),"000000")',
        "doc_prefix": "DEMO-RP-", "doc_base": (2026, 1, 1, 1), "contractor_prefix": "", "contractor_offset": 0,
        "summary": {"sheet": "Summary", "scale": 53},
        "check_sheets": [
            {"key": "software", "name": "Software", "cols": ["E", "F", "G", "H"], "scale": 47, "location": False},
            {"key": "physical", "name": "Physical devices", "cols": ["F", "G", "H", "I"], "scale": 48,
             "location": True},
        ],
    }
    with app.app_context():
        spec["items"] = {k: [{"device_name": i.device_name, "item_no": i.item_no, "status_type": i.status_type,
                              "description": i.description, "location": i.location} for i in its]
                         for k, its in active_items().items()}
    synth.build_template(path, spec)


@pytest.fixture
def demo_app(monkeypatch, make_database, tmp_path):
    from conftest import profile_env

    from app import create_app

    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    monkeypatch.setenv("SECRET_KEY", "test")
    monkeypatch.setenv("DATABASE_URL", make_database("demo"))
    profile_env(monkeypatch, "demo")
    app = create_app()
    app.config["TESTING"] = True
    app.config["UPLOAD_DIR"] = str(tmp_path / "uploads")
    assert app.config["DR_PROFILE"] == "demo"
    return app


def _pdf_text(data):
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(io.BytesIO(data))
    return reader, "\n".join(p.extract_text() or "" for p in reader.pages)


def _outline(reader):
    out = []

    def walk(items, level):
        for it in items:
            if isinstance(it, list):
                walk(it, level + 1)
            else:
                out.append((level, it.title))

    walk(reader.outline, 0)
    return out


def _add_image(app, report, kind, src, section=None, order=1):
    from app import db
    from app.models import ReportImage

    d = os.path.join(app.config["UPLOAD_DIR"], str(report.id))
    os.makedirs(d, exist_ok=True)
    name = f"{kind}{order}.png"
    shutil.copyfile(os.path.join(ASSETS, src), os.path.join(d, name))
    db.session.add(ReportImage(report_id=report.id, kind=kind, filename=name, order=order,
                               section_id=section.id if section else None))


def test_screenshot_texts_get_all_text_fields():
    """screenshots.* 的文字範本可用的欄位與封面相同（白名單 fmt.TEXT_FIELDS）：不會默默變成空白。"""
    import dataclasses

    from app.pdf.cover import format_fields
    from app.pdf.screenshot import ScreenshotDoc
    from app.profile import fmt

    prof = dataclasses.replace(DEMO, screenshots=dataclasses.replace(
        DEMO.screenshots, header_line2="Document No.: {doc_no} Rev {revision:02d} {month_label_upper}"))
    fields = format_fields(_data(doc_no="DEMO-RP-000061", revision=3, month_label="March 2026"), prof)
    assert set(fields) == fmt.TEXT_FIELDS
    doc = ScreenshotDoc([], _logo(), profile=prof, fields=fields)
    assert doc.fmt(prof.screenshots.header_line2) == "Document No.: DEMO-RP-000061 Rev 03 MARCH 2026"
    # 沒有傳入欄位（只有專案名稱等三個）時，用到其他欄位是錯誤，不是空字串
    with pytest.raises(KeyError):
        ScreenshotDoc([], _logo(), profile=prof).fmt(prof.screenshots.header_line2)


@pytest.mark.golden
def test_demo_profile_renders(demo_app, tmp_path, monkeypatch):
    _require_fonts()
    from app import db
    from app.models import IssueRecord, OnsiteRecord, Report, ScreenshotSection, TrueAlarmRecord
    from app.pdf import fonts
    from app.pdf import report_pdf as rp
    from app.pdf.cover import CoverDoc
    from app.pdf.screenshot import ScreenshotDoc

    template = str(tmp_path / "demo_template.xlsx")
    _demo_template(template, demo_app)
    demo_app.config["PDF_TEMPLATE_XLSX"] = template

    a = Browser(demo_app)
    a.login("alice")
    set_role(demo_app, "alice", "first_line")
    rid = report_id_from(a.post("/reports/new", {"report_date": "2026-03-02"}))
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        r.first_line_officer, r.second_line_support = "王小明", "李大華"
        db.session.add(IssueRecord(report_id=rid, received_by="王小明", description="Pump offline", status="Closed"))
        db.session.add(OnsiteRecord(report_id=rid, title="Cable check", personnel="李大華"))
        db.session.add(TrueAlarmRecord(report_id=rid, alarm_item="Feeder trip", status="Closed"))
        sec = ScreenshotSection.query.filter_by(code="2.1").one()
        _add_image(demo_app, r, "onsite", "photo.png")
        _add_image(demo_app, r, "alarm", "shot_small.png")
        _add_image(demo_app, r, "screenshot", "shot_wide.png", section=sec)
        db.session.commit()

    def part(draw):
        fonts.configure(demo_app.config.get("FONT_DIR"))
        buf = io.BytesIO()
        cv = rp._Canvas(buf, pagesize=rp.PAGE)
        draw(cv)
        cv.save()
        return buf.getvalue()

    logo = os.path.join(rp.ASSETS, "logo_word.png")
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        cover = part(lambda cv: CoverDoc(rp.cover_data(r), logo).render(cv))
        shots = part(lambda cv: ScreenshotDoc(rp.screenshot_sections(r), logo).render(cv))
        preview = rp.render_pdf(r, preview=True)
        official = rp.render_pdf(r, stamp=rp.official_stamp(r))

    reader, text = _pdf_text(cover)
    for word in FORBIDDEN:
        assert word not in text
    assert "Demo Offshore Wind Project" in text and "Demo Daily Work Report" in text
    assert "Document No." not in text and "New Alarm:" not in text and "Known Alarm:" not in text
    assert "Contractor Doc No." in text and "DEMO-RP-000061" in text
    assert "Document Control" in text and "Table 4 True Alarms" in text
    assert _outline(reader)[0] == (0, "Demo Daily Work Report")

    reader, text = _pdf_text(shots)
    for word in FORBIDDEN:
        assert word not in text
    assert "Demo Daily Work Report - Screenshots" in text and "Application Server" in text
    assert _outline(reader)[0] == (0, "Screenshots")

    # 正式 PDF 的截圖附件拿到與封面相同的文字欄位
    seen = {}

    class Spy(ScreenshotDoc):
        def __init__(self, *a, fields=None, **k):
            seen.update(fields or {})
            super().__init__(*a, fields=fields, **k)

    monkeypatch.setattr(rp, "ScreenshotDoc", Spy)
    with demo_app.app_context():
        r = db.session.get(Report, rid)
        rp.render_pdf(r, preview=True)
        assert seen["doc_no"] == r.doc_no and seen["project_title"] == DEMO.identity.project_title
    monkeypatch.undo()

    for data in (preview, official):
        reader, text = _pdf_text(data)
        for word in ("CFXD", "SCADA", "Jira", "New Alarm:"):
            assert word not in text
        assert "Demo Offshore Wind Project" in text
        assert reader.metadata.title == "DEMO-RP-000061 Demo Daily Work Report"
        top = [t for lv, t in _outline(reader) if lv == 0]
        assert top == ["Demo Daily Work Report", "CheckList", "Screenshots"]
        out = _outline(reader)
        i = out.index((0, "CheckList"))
        sheets = []
        for lv, t in out[i + 1:]:
            if lv == 0:
                break
            sheets.append(t)
        assert sheets == list(DEMO.workbook.print_sheets)  # CheckList 的書籤 = demo 的 print_sheets
