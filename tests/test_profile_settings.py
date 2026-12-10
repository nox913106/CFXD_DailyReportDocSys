"""文件格式設定檔提供的設定預設值、AI 提示詞、OCR 開關、範例資料、畫面文字、主機指令與健康檢查（v5.1.0 第 6 步）。

- 設定的優先順序：資料庫（設定頁儲存過）> 設定檔 settings_defaults > 程式的 DEFAULTS（中性值）。
- cfxd 的畫面與 v5.0.0 相同（決策 D4 的範例人名、檔名除外）；demo（tests/profiles/demo）看不到 cfxd 的文字。
"""

import datetime as dt
import json
import os

import pytest

from test_flow import Browser, _admin_browser, report_id_from, set_role

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLDEN_PROMPT = os.path.join(ROOT, "tests", "golden", "cfxd", "behaviour", "ai_prompt.md")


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


def _new_report(app, day):
    a = Browser(app)
    a.login("alice")
    set_role(app, "alice", "first_line")
    return a, report_id_from(a.post("/reports/new", {"report_date": day.isoformat()}))


# ---------------------------------------------------------------- 設定的優先順序


def test_settings_precedence_db_over_profile_over_code(app):
    from app import db, sysconf, warroom

    assert sysconf.DEFAULTS["sp_folder"] == "Daily Report/{yyyy}/{mm}"  # 程式的預設值是中性的
    assert sysconf.DEFAULTS["mail_subject"] == "Daily Report_{date}" and sysconf.DEFAULTS["tracking_name"] == ""
    assert sysconf.DEFAULTS["warroom_known_keywords"] == []
    with app.app_context():
        # 設定檔（cfxd）提供 v5.0.0 的值
        assert sysconf.get("sp_folder") == "CFXD Daily Report/{yyyy}/{mm}"
        assert sysconf.get("mail_subject") == "CFXD SLA Project - Daily Report_{date}"
        kw = sysconf.get("warroom_known_keywords")
        assert kw == ["Not officially launched", "end-of-life", "EOL", "Certificate Error"] and isinstance(kw, list)
        kw.append("x")  # 回傳的是複本
        assert warroom.known_keywords() == ["Not officially launched", "end-of-life", "EOL", "Certificate Error"]
        assert sysconf.get("tracking_folder") == ""  # 設定檔沒有列的 → 程式的預設值
        assert sysconf.source("sp_folder") == "default"
        # 資料庫的值優先
        sysconf.put("sp_folder", "Mine/{yyyy}")
        sysconf.put("warroom_known_keywords", [])
        db.session.commit()
        assert sysconf.get("sp_folder") == "Mine/{yyyy}" and sysconf.source("sp_folder") == "db"
        assert warroom.known_keywords() == []  # 儲存成空白清單：沒有關鍵字（不會退回預設值）
        assert sysconf.default("sp_folder") == "CFXD Daily Report/{yyyy}/{mm}"


def test_settings_defaults_of_demo_profile(demo_app):
    from app import sysconf, warroom

    with demo_app.app_context():
        assert sysconf.get("sp_folder") == "Demo Daily Report/{yyyy}/{mm}"
        assert sysconf.get("mail_subject") == "Demo Daily Report_{date}" and sysconf.get("tracking_name") == ""
        assert warroom.known_keywords() == ["not commissioned"]
        assert warroom.launched_keyword() == "not commissioned"  # 符合 demo 的未上線規則：設定頁說明用這個字
        assert sysconf.get("ldap_url") == "" and sysconf.get("login_fail_user") == 5  # 登入與安全設定不受設定檔影響


def test_config_set_uses_profile_default_type(app):
    from app import sysconf

    runner = app.test_cli_runner()
    res = runner.invoke(args=["config-set", "mail_subject", "S_{date}"])
    assert res.exit_code == 0, res.output
    assert runner.invoke(args=["config-get", "mail_subject"]).output.strip() == "S_{date}"
    assert runner.invoke(args=["config-get", "sp_folder"]).output.strip() == "CFXD Daily Report/{yyyy}/{mm}"
    with app.app_context():
        assert sysconf.get("mail_subject") == "S_{date}"


# ---------------------------------------------------------------- AI 提示詞


def test_default_prompt_follows_profile(app, demo_app):
    from app import ai_providers as prov

    with open(GOLDEN_PROMPT, encoding="utf-8") as fh:
        legacy = fh.read()  # v5.0.0 的預設提示詞（黃金測試記錄）
    assert "{subject}" in prov.DEFAULT_SYSTEM_PROMPT_TEMPLATE.splitlines()[0]
    assert "CFXD" not in prov.DEFAULT_SYSTEM_PROMPT_TEMPLATE
    with app.app_context():
        assert prov.default_system_prompt() == legacy
        assert prov.get_setting("ai_system_prompt") == legacy and prov.settings()["ai_system_prompt"] == legacy
    with demo_app.app_context():
        demo = prov.default_system_prompt()
        assert demo.splitlines()[0] == "你是 Demo Wind 每日維運日報的審核助理，協助審核者決定核准或退回。"
        assert demo.splitlines()[1:] == legacy.splitlines()[1:]


def test_prompt_reset_uses_profile_default(app):
    from app import ai_providers as prov

    b = _admin_browser(app)
    assert "已儲存提示詞" in b.post("/admin/settings/prompt", {"ai_system_prompt": "自訂規則"})
    with app.app_context():
        assert prov.get_setting("ai_system_prompt") == "自訂規則"
    b.post("/admin/settings/prompt", {"ai_system_prompt": "x", "reset": "1"})
    with app.app_context():
        assert prov.get_setting("ai_system_prompt") == prov.default_system_prompt()


# ---------------------------------------------------------------- OCR


def test_find_dates_order_and_region_labels():
    from app.ocr import find_dates, region_label

    assert find_dates("9:07 AM 03/02/2026") == ["2026-03-02"]  # 預設 MDY（v5.0.0）
    assert find_dates("9:07 AM 03/02/2026", "DMY") == ["2026-02-03"]
    assert find_dates("9:07 AM 13/02/2026", "MDY") == ["2026-02-13"]  # 第一個數字 > 12：一定是日
    assert find_dates("9:07 AM 02/13/2026", "DMY") == ["2026-02-13"]
    assert find_dates("2026/10/11", "DMY") == ["2026-10-11"]
    assert [region_label(b) for b in ((0, 0, 0.3, 0.1), (0.2, 0.9, 0.8, 1.0), (0.7, 0.3, 1.0, 0.7))] == \
        ["左上角", "下方", "右側"]


def test_read_clock_uses_given_regions_and_order(tmp_path):
    from PIL import Image

    from app.ocr import read_clock

    path = tmp_path / "s.png"
    Image.new("RGB", (200, 100), "white").save(path)
    seen = []

    def fake(arr):
        seen.append(arr.shape)
        return ["9:07 AM 03/02/2026"]

    rec = read_clock(str(path), ocr=fake, regions=[("left", (0.0, 0.0, 0.5, 0.5))], order="DMY")
    assert rec["status"] == "ok" and rec["region"] == "left" and rec["dates"] == ["2026-02-03"] and len(seen) == 1


def test_ocr_enabled_for_cfxd(app):
    from app import db, delivery
    from app.models import ReportImage
    from app.ocr import queue_image, regions_text

    a, rid = _new_report(app, dt.date(2026, 11, 3))
    with app.app_context():
        assert regions_text() == "右下角 / 右上角"
        img = ReportImage(report_id=rid, kind="screenshot", filename="x.png")
        queue_image(img)
        assert img.ocr_status == "pending"
        db.session.add(img)
        db.session.commit()
        from app.models import Report

        assert delivery.ocr_pending(db.session.get(Report, rid)) == 1
    html = a.get(f"/reports/{rid}/screenshots")
    assert "<h3>CFXD SLA Daily Report_Screenshot</h3>" in html
    assert "上傳後系統會在背景辨識截圖右下角 / 右上角的系統時間（每張約 1–2 秒），確認是 2026-11-03 當天的畫面。" in html
    assert "等待辨識 1" in html


def test_ocr_disabled_gates(demo_app, monkeypatch):
    from app import db, delivery, doctor, ocr, shot_batch
    from app.models import Report, ReportImage, ScreenshotSection

    a, rid = _new_report(demo_app, dt.date(2026, 3, 2))
    with demo_app.app_context():
        sec = ScreenshotSection.query.order_by(ScreenshotSection.order).first()
        img = ReportImage(report_id=rid, kind="screenshot", section_id=sec.id, filename="x.png")
        staged = ReportImage(report_id=rid, kind="staged", section_id=sec.id, filename="y.png", sha256="ab" * 32)
        ocr.queue_image(img)
        ocr.queue_image(staged)
        assert img.ocr_status is None and staged.ocr_status is None  # 不排入辨識
        db.session.add_all([img, staged])
        db.session.commit()
        r = db.session.get(Report, rid)
        assert delivery.ocr_pending(r) == 0  # 送審、核准不等待辨識
        rv = shot_batch.review(r)
        assert rv["entries"] and all(k != "wait" for it in rv["entries"] for k, _ in it["problems"])
        assert not any("辨識" in m for it in rv["entries"] for _, m in it["problems"])
        items = {i["name"]: i for i in doctor.run()}
        assert items["截圖 OCR 佇列"]["status"] == "ok" and "不做截圖時間辨識" in items["截圖 OCR 佇列"]["detail"]

        def boom():
            raise AssertionError("不應載入 OCR 模型")

        monkeypatch.setattr(ocr, "warm_up", boom)
    ocr.run_worker(demo_app, once=True)  # 閒置：只寫心跳
    with demo_app.app_context():
        from app import sysconf

        assert sysconf.get("ocr_heartbeat")["disabled"] is True
        assert db.session.get(ReportImage, img.id).ocr_status is None
    html = a.get(f"/reports/{rid}/screenshots")
    assert "<h3>Demo Daily Report Screenshots</h3>" in html
    assert "辨識" not in html and "ocr-summary" not in html and 'class="ocr ' not in html


# ---------------------------------------------------------------- 範例資料（決策 D4）


def test_samples_follow_profile(app, demo_app):
    from app import admin_views, teams

    with app.test_request_context("/"):
        s = teams.sample()
        assert s["doc_no"] == "CFXD-SCA-RLY-DPR-000903" and s["date"] == "2026-11-10"
        assert s["filename"] == "CFXD-SCA-RLY-DPR-000903_0_IFI_2026-11-10_CFXD_SLA_Daily_Work_Report.pdf"
        assert s["closed_by"] == s["actor"] == "李大華"
        m = admin_views.mail_sample()
        assert m["contractor_doc_no"] == "RT230018-CFXD SLA-RP-000803" and m["filename"] == s["filename"]
        assert (m["month_range"], m["yyyymmdd"], m["approver"]) == ("20261101-1130", "20261110", "李大華")
    with demo_app.test_request_context("/"):
        s = teams.sample()
        assert s["doc_no"].startswith("DEMO-RP-") and s["filename"].endswith("_Demo_Daily_Work_Report.pdf")
        assert s["system"] == "Rally_DailyReportSys · Demo Wind"  # 沒有 DR_PROJECT_NAME：用設定檔的顯示名稱
        m = admin_views.mail_sample()
        assert m["doc_no"] == s["doc_no"] and m["contractor_doc_no"] == ""
    blob = json.dumps([teams.SAMPLE, teams.FIELDS], ensure_ascii=False)
    assert "CFXD" not in blob and "s/DailyReport/" in blob


def test_project_name_falls_back_to_profile(app, monkeypatch):
    from app import naming

    with app.app_context():
        assert naming.project_name() == "CFXD SLA"
        app.config["DR_PROJECT_NAME"] = "自訂名稱"
        assert naming.site_title() == "Rally_DailyReportSys · 自訂名稱"


# ---------------------------------------------------------------- 畫面文字


def test_cfxd_pages_keep_v500_wording(app):
    b = _admin_browser(app)
    html = b.get("/admin/settings/pdf")
    assert "PDF 依照「CFXD SLA - SCADA Daily Inspection CheckList.xlsx」的排版產生。" in html
    html = b.get("/import/")
    assert "<code>CFXD SLA - SCADA Daily Inspection CheckList*.xlsx</code>" in html
    assert "Alarm Summary、四張檢查表的勾選與 Note。New / Known Alarm 依前一份正式日報計算。</li>" in html
    assert "（例：2026-11-02 應為 CFXD-SCA-RLY-DPR-000895，填成 000894）" in html
    assert "各工作表的文件編號不一致、承包商文件編號錯誤、檔名日期" in html
    html = b.get("/admin/settings/delivery")
    assert 'placeholder="https://contoso.sharepoint.com/sites/&lt;網站&gt;"' in html  # 中性的提示
    assert "{doc_no} 文件編號、{contractor_doc_no}、{date} 日期" in html
    assert 'placeholder="CN=&lt;群組&gt;,OU=Groups,DC=corp,DC=local"' in b.get("/admin/settings/ldap")
    html = b.get("/admin/settings/warroom")
    assert "設備尚未正式上線請在檢查表勾「未上線」，這裡的 <code>Not officially launched</code> 是給沒有勾選欄位的舊日報" in html
    assert "SCADA 每日巡檢的撰寫、審核、結案與發送，一站完成。" in Browser(app).get("/login")

    a, rid = _new_report(app, dt.date(2026, 11, 3))
    assert "<h3>SCADA Daily Inspection CheckList</h3>" in a.get(f"/reports/{rid}/checklist")
    assert '<span class="m-title">DPR-000896</span>' in a.get("/reports?month=2026-11")  # 手機版清單：編號最後兩段


def test_demo_pages_use_demo_wording(demo_app):
    from app import profile

    P = profile.load_dir(os.path.join(ROOT, "tests", "profiles", "demo"))
    b = _admin_browser(demo_app)
    pages = {"pdf": b.get("/admin/settings/pdf"), "import": b.get("/import/"),
             "delivery": b.get("/admin/settings/delivery"), "ldap": b.get("/admin/settings/ldap"),
             "warroom": b.get("/admin/settings/warroom"), "login": Browser(demo_app).get("/login")}
    assert f"PDF 依照「{P.workbook.template_display_name}」的排版產生。" in pages["pdf"]
    imp = pages["import"]
    assert f"<code>{P.workbook.import_glob}</code>" in imp and "兩張檢查表" in imp
    assert "New / Known Alarm" not in imp and "承包商文件編號錯誤" not in imp
    d = P.ui.import_example_date
    assert f"（例：{d} 應為 {P.doc_no(d)}，填成 {P.seq(d) - 1:06d}）" in imp
    assert "{contractor_doc_no}" not in pages["delivery"]
    assert "Not officially launched" not in pages["warroom"] and "這裡的 <code>not commissioned</code> 是給" in pages["warroom"]
    assert P.ui.landing_lead in pages["login"]
    a, rid = _new_report(demo_app, dt.date(2026, 3, 2))
    pages["checklist"] = a.get(f"/reports/{rid}/checklist")
    assert f"<h3>{P.ui.checklist_title}</h3>" in pages["checklist"]
    pages["index"] = a.get("/reports?month=2026-03")
    assert f'<span class="m-title">{"-".join(P.doc_no(dt.date(2026, 3, 2)).split("-")[-2:])}</span>' in pages["index"]
    for name, html in pages.items():
        assert "CFXD" not in html and "SCADA" not in html, name


# ---------------------------------------------------------------- 主機指令：匯入 DDoc_compare 比對報告（決策 D5）


def _md(path, doc_no=None, body="# 比對報告\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    head = f'---\ntype: "ddoc-compare"\ndoc_no: "{doc_no}"\n---\n' if doc_no else ""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(head + body)


def test_import_check_md_only_copies_this_projects_files(app, tmp_path):
    src = tmp_path / "ddoc"
    _md(str(src / "2026" / "CFXD-SCA-RLY-DPR-000903_比對報告.md"))  # 檔名符合
    _md(str(src / "2026" / "report_a.md"), doc_no="CFXD-SCA-RLY-DPR-000904")  # front matter 符合
    _md(str(src / "other" / "report_b.md"), doc_no="DEMO-RP-000001")  # 其他專案
    _md(str(src / "other" / "TE-000178_比對報告.md"))  # 其他專案（沒有 front matter）
    _md(str(src / "notes.md"), body="doc_no: CFXD-SCA-RLY-DPR-000905\n")  # 不是 front matter
    res = app.test_cli_runner().invoke(args=["import-check-md", str(src)])
    assert res.exit_code == 0, res.output
    dest = os.path.join(app.config["CHECK_MD_DIR"], "ddoc_compare")
    copied = sorted(os.path.relpath(os.path.join(b, f), dest) for b, _, fs in os.walk(dest) for f in fs)
    assert copied == [os.path.join("2026", "CFXD-SCA-RLY-DPR-000903_比對報告.md"), os.path.join("2026", "report_a.md")]
    assert "不是本專案的檢查結果，略過：notes.md、other/TE-000178_比對報告.md、other/report_b.md" in res.output
    assert "已匯入 2 份" in res.output


# ---------------------------------------------------------------- 健康檢查


def test_doctor_profile_item(app):
    from app import db, doctor, sysconf
    from app.models import ChecklistItem

    with app.app_context():
        P = app.extensions["profile"]

        def item():
            return next(i for i in doctor.run() if i["name"] == "文件格式設定檔")

        it = item()
        assert it["status"] == "ok" and it["group"] == "資料庫"
        assert it["detail"].startswith(f"cfxd {P.version}（{P.sha256[:12]}），內建") and "資料庫綁定相符" in it["detail"]
        db.session.add(ChecklistItem(sheet="zz", order=1, item_no="Z-1", description="x"))
        db.session.commit()
        it = item()
        assert it["status"] == "warn" and "zz" in it["detail"]
        sysconf.put("profile_id", "demo")
        db.session.commit()
        it = item()
        assert it["status"] == "fail" and "資料庫屬於「demo」，與載入的「cfxd」不同" in it["detail"]


def test_doctor_profile_item_external(demo_app):
    from app import doctor

    with demo_app.app_context():
        it = next(i for i in doctor.run() if i["name"] == "文件格式設定檔")
        assert it["status"] == "ok", it
        assert f"外部 {os.path.join(ROOT, 'tests', 'profiles', 'demo')}" in it["detail"]
