"""golden 測試的固定情境資料：build(app, upload_dir, template_path) -> dict。

只用 v5.0.0 就有的資料表與欄位。所有時間欄位最後一律改成固定值（依 id 遞增），
同樣的程式碼永遠產生同樣的資料庫內容（content_fingerprint 與浮水印也就固定）。

| 情境 | 日期 | 內容 |
| full | 2026-12-31 | 系統建立、已結案、第 2 版；各記錄表、16 列告警、混合的檢查結果、40 個章節的截圖、各種 OCR 狀態 |
|      | 2026-12-01..30 | 已結案日報（Reports Control 超過 30 列；12-30 是跨日比對基準） |
| minimal | 2026-11-03 | 已結案；沒有記錄、預設說明、全部 Normal、沒有圖片、沒有核准人 |
| imported | 2026-11-15 | Excel 匯入（承包商編號錯誤，以強制匯入的方式建立）；沒有圖片 |
| imported_img | 2026-11-16 | Excel 匯入，另有 1 張截圖 |
| draft | 2027-01-04 | 草稿（只產生預覽） |

人名一律是虛構的 Golden Author / Golden Second / Golden Approver。
"""

import datetime as dt
import importlib.util
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
FIXED_TIME = dt.datetime(2026, 12, 1, 9, 0, 0)
SHEET_KEYS = ("vm", "software", "physical", "pi")
CATEGORY = {"vm": "Virtual Machines", "software": "Software", "physical": "Physical Devices", "pi": "PI"}

CASES = {
    "full": dt.date(2026, 12, 31),
    "minimal": dt.date(2026, 11, 3),
    "imported": dt.date(2026, 11, 15),
    "imported_img": dt.date(2026, 11, 16),
    "draft": dt.date(2027, 1, 4),
}
SYSTEM_CASES = ("full", "minimal", "draft")
IMPORTED_CASES = ("imported", "imported_img")
CLOSED_CASES = ("full", "minimal", "imported", "imported_img")


def _load(name):
    spec = importlib.util.spec_from_file_location(f"golden_{name}", os.path.join(HERE, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def items_for_template(limit=15):
    """資料庫中各工作表依順序的前 limit 個啟用中檢查項目（合成範本的列）。"""
    from app.models import ChecklistItem

    out = {}
    for key in SHEET_KEYS:
        q = (ChecklistItem.query.filter_by(sheet=key, active=True)
             .order_by(ChecklistItem.order, ChecklistItem.id).limit(limit))
        out[key] = [{"device_name": i.device_name or "", "item_no": i.item_no, "status_type": i.status_type or "",
                     "description": i.description or "", "location": i.location or ""} for i in q]
    return out


def template_spec():
    synth = _load("synth_template")
    spec = json.loads(json.dumps(synth.CFXD_SPEC))
    spec["items"] = items_for_template()
    return spec


# ---------------------------------------------------------------- 共用


def _users():
    from app import db
    from app.models import User

    out = {}
    for key, username, name, role in (("author", "golden.author", "Golden Author", "first_line"),
                                      ("second", "golden.second", "Golden Second", "second_line"),
                                      ("approver", "golden.approver", "Golden Approver", "file_manager")):
        u = User(username=username, display_name=name, email=f"{username}@example.invalid")
        u.set_role(role)
        db.session.add(u)
        db.session.flush()
        out[key] = u
    return out


def doc_numbers(day):
    """v5.0.0 的文件編號規則（直接寫在這裡，不依賴程式中的函式）。"""
    seq = 387 + (day - dt.date(2025, 6, 12)).days
    return f"CFXD-SCA-RLY-DPR-{seq:06d}", f"RT230018-CFXD SLA-RP-{seq - 100:06d}"


def _report(users, day, status="closed", author=None, **kw):
    from app import db
    from app.models import Report

    doc, con = doc_numbers(day)
    author = author or users["author"]
    r = Report(report_date=day, doc_no=doc, contractor_doc_no=con, author_id=author.id,
               updated_by_id=author.id, status=status, **kw)
    db.session.add(r)
    db.session.flush()
    return r


def _copy_image(upload_dir, report, asset, name):
    d = os.path.join(upload_dir, str(report.id))
    os.makedirs(d, exist_ok=True)
    shutil.copyfile(os.path.join(ASSETS, asset), os.path.join(d, name))


def _image(upload_dir, report, kind, asset, name, order, section=None, ocr=None, ocr_status=None):
    from app import db
    from app.models import ReportImage

    _copy_image(upload_dir, report, asset, name)
    img = ReportImage(report_id=report.id, kind=kind, section_id=section.id if section else None, filename=name,
                      original_name=name, order=order, uploaded_by_id=report.author_id)
    if kind == "screenshot":
        img.ocr_status = ocr_status or ("done" if ocr else "pending")
        img.ocr_result = json.dumps(ocr, ensure_ascii=False) if ocr else None
    db.session.add(img)
    return img


def _ok_clock(day, time="9:01 AM", dates=None):
    dates = dates or [day.isoformat()]
    shown = " ".join(f"{int(d[5:7])}/{int(d[8:10])}/{d[:4]}" for d in dates)
    return {"status": "ok", "dates": dates, "time": time, "region": "taskbar", "ocr": {"taskbar": f"{time} {shown}"}}


def _results(report, items, plan=None, default="N"):
    """plan：{item_id: (result, note, not_launched)}"""
    from app import db
    from app.models import ChecklistResult

    plan = plan or {}
    for it in items:
        res, note, nl = plan.get(it.id, (default, "", None))
        db.session.add(ChecklistResult(report_id=report.id, item_id=it.id, result=res, note=note, not_launched=nl))


def _alarm(report, order, **kw):
    from app.models import AlarmSummaryRow

    row = AlarmSummaryRow(order=order, **kw)
    report.alarm_rows.append(row)
    return row


LONG = ("The monitoring dashboard reported repeated communication timeouts between the station gateway and the "
        "historian; the link recovered automatically after the scheduled failover test.")


def alarm_rows_full(by_sheet):
    """full 的 16 列告警（比範本的 14 列多，PDF 會複製樣式列）。"""
    rows = []
    picks = [("vm", 0), ("vm", 1), ("vm", 3), ("software", 0), ("software", 2), ("physical", 0), ("physical", 1),
             ("physical", 2), ("physical", 4), ("physical", 6), ("physical", 8), ("physical", 10), ("pi", 0),
             ("pi", 1), ("pi", 2), ("vm", 5)]
    for k, (sheet, idx) in enumerate(picks):
        it = by_sheet[sheet][idx]
        rows.append({
            "category": CATEGORY[sheet], "item": it.item_no, "device_name": it.device_name or f"Device {k + 1}",
            "description": (LONG if k % 4 == 0 else f"Alarm {k + 1}: status check reported warning"),
            "reason": ("Root cause under investigation with the vendor.\nFollow-up ticket opened." if k % 5 == 0
                       else "Known issue"),
            "false_alarm": "Y" if k in (6, 11) else "N",
            "note": ("Not officially launched" if k == 9 else (LONG if k == 2 else "")),
        })
    return rows


# ---------------------------------------------------------------- 情境


def _minimal(users, items, upload_dir):
    r = _report(users, CASES["minimal"])
    _results(r, items)
    return r


def _history_fill(spec, day, author, contractor_delta, alarms):
    synth = _load("synth_template")
    results = {}
    for key in SHEET_KEYS:
        res = {}
        for k, it in enumerate(spec["items"][key]):
            if k == 1:
                res[it["item_no"]] = ("W", "Fan speed high\nchecked on site")
            elif k == 2 and key == "physical":
                res[it["item_no"]] = ("F", "Device unreachable")
            elif k == 3 and key == "vm":
                res[it["item_no"]] = (None, None)  # 沒有勾選
            elif k == 4 and key == "physical":
                res[it["item_no"]] = ("N", "Not officially launched")
            else:
                res[it["item_no"]] = ("N", None)
        results[key] = res
    return {"day": day, "author": author, "revision": 0, "time": dt.time(9, 15),
            "contractor_no": synth.contractor_number(spec, day, contractor_delta), "alarms": alarms,
            "results": results}


def _import(path, user, force=False):
    """xlsx_import.import_one；force：資料錯誤（例如承包商編號）時照樣匯入（v5.0.0 沒有這個選項，
    這裡暫時換掉 parse 清除錯誤，錯誤內容另外記錄在行為傾印中）。"""
    from app import xlsx_import as xi

    with open(path, "rb") as fh:
        data = fh.read()
    orig = xi.parse
    if force:
        def parse(filename, raw):
            p = orig(filename, raw)
            p.errors.clear()
            return p

        xi.parse = parse
    try:
        out = xi.import_one(os.path.basename(path), data, user)
    finally:
        xi.parse = orig
    if out.get("status") != "imported":
        raise RuntimeError(f"匯入失敗：{out}")
    return out["report_id"]


def _imported(users, spec, by_sheet, work_dir):
    synth = _load("synth_template")
    day = CASES["imported"]
    alarms = [
        {"category": "Physical Devices", "item": spec["items"]["physical"][2]["item_no"],
         "device_name": spec["items"]["physical"][2]["device_name"], "description": "Device unreachable",
         "reason": "Power supply replaced", "false_alarm": "N", "note": ""},
        {"category": "Software", "item": spec["items"]["software"][1]["item_no"], "device_name": "",
         "description": "Chart not updating", "reason": "Service restarted", "false_alarm": "Y", "note": "False alarm"},
        {"category": "Virtual Machines", "item": spec["items"]["vm"][1]["item_no"],
         "device_name": spec["items"]["vm"][1]["device_name"], "description": LONG, "reason": "Known issue",
         "false_alarm": "N", "note": "Not officially launched"},
    ]
    fill = _history_fill(spec, day, "Golden Author", 5, alarms)  # 承包商編號錯誤
    path = os.path.join(work_dir, f"Synthetic CheckList_{day.isoformat()}.xlsx")
    synth.build_history(path, spec, fill)
    rid = _import(path, users["second"], force=True)
    path2 = os.path.join(work_dir, f"Synthetic CheckList_{CASES['imported_img'].isoformat()}.xlsx")
    fill2 = _history_fill(spec, CASES["imported_img"], "Imported Writer", 0, alarms[:2])
    synth.build_history(path2, spec, fill2)
    rid2 = _import(path2, users["second"])
    return rid, rid2, [path, path2]


def _month(users, items, by_sheet, alarm_rows):
    """2026-12-01..30 的已結案日報；12-20 起帶前 8 列告警（告警歷程），12-30 是 full 的比對基準。"""
    from app import db

    base = None
    for d in range(1, 31):
        day = dt.date(2026, 12, d)
        author = users["second"] if d % 7 == 0 else users["author"]
        r = _report(users, day, author=author, approver_name="Golden Approver", approver_id=users["approver"].id)
        if d >= 20:
            for k, row in enumerate(alarm_rows[:8], 1):
                _alarm(r, k, **row)
        if d == 30:
            # 比對基準：多 2 列（full 已解除）、1 列 Reason 不同、統計與勾選有變化
            for k, row in enumerate(alarm_rows[8:14], 9):
                if k == 10:
                    row = dict(row, reason="Waiting for spare parts")
                _alarm(r, k, **row)
            _alarm(r, 15, category="PI", item="9.9", device_name="Old Historian", description="Disk space low",
                   reason="Cleanup scheduled", false_alarm="N", note="")
            _alarm(r, 16, category="Software", item="9.8", device_name="", description="License warning",
                   reason="Renewal in progress", false_alarm="N", note="")
            r.alarm_new, r.alarm_known, r.alarm_false = 2, 13, 1
            plan = {by_sheet["vm"][0].id: ("W", "Cluster warning", None), by_sheet["physical"][3].id: ("F", "Down", None),
                    by_sheet["pi"][0].id: ("N", "", None)}
            _results(r, items, plan)
            base = r
        db.session.flush()
    return base


def _full(users, items, by_sheet, alarm_rows, upload_dir, inactive):
    from app import db
    from app.models import IssueRecord, OnsiteRecord, ScreenshotSection, SystemUpdateRecord, TrueAlarmRecord

    day = CASES["full"]
    r = _report(users, day, revision=2, issue_purpose="IFC - Issue for Construction", inspection_time="09:30 AM",
                approver_name="Golden Approver", approver_id=users["approver"].id,
                inspection_summary=("Three issues were reported today.\nAll systems were checked; details are in "
                                    "Table 2. The gateway link was monitored through the shift."),
                first_line_officer="Golden Author", second_line_support="Golden Second / Golden Approver",
                onsite_summary="Two on-site works and two system updates were recorded today.",
                alarm_new=1, alarm_known=9, alarm_false=2)  # 故意與告警列不一致
    r.issues.extend([
        IssueRecord(received_by="Golden Author", received_from="Control Room", received_time="08:15",
                    report_by="Operator A", reporter_phone="0000-000-000", issue_type="Network",
                    description="Line one of the description\nLine two with more detail\nLine three\nLine four",
                    status="Closed", further_action="Monitor for 24 hours", jira=""),
        IssueRecord(received_by="Golden Second", received_from="Vendor", received_time="10:40", report_by="Vendor B",
                    reporter_phone="", issue_type="Software", description="License expiry notice",
                    status="Open", further_action="Renew license", jira="OPS-1234"),
        IssueRecord(received_by="Golden Author", received_from="Site", received_time="14:05", report_by="Site C",
                    issue_type="Hardware", description=LONG, status="In progress", further_action=LONG),
    ])
    r.onsite_records.extend([
        OnsiteRecord(personnel="Technician A, Technician B", recorded_by="Golden Author", time="09:00-11:00",
                     title="Replace fan module", status="Done", further_action="None", jira="OPS-1300"),
        OnsiteRecord(personnel="Technician C", recorded_by="Golden Second", time="13:00-13:30",
                     title="Cable inspection", status="Done", further_action=LONG),
    ])
    r.system_updates.extend([
        SystemUpdateRecord(system_name="Historian", update_personnel="Engineer A", backup_support="Engineer B",
                           time_period="2026-12-31 10:00-11:00", risk_info="Low", logbook_updated="Yes"),
        SystemUpdateRecord(system_name="Firewall", update_personnel="Engineer C", backup_support="",
                           time_period="2026-12-31 15:00-15:20", risk_info=LONG, logbook_updated="No"),
    ])
    r.true_alarms.extend([
        TrueAlarmRecord(alarm_item="Gateway communication", start_time="08:10", end_time="08:40",
                        checked_by="Golden Author", recorded_by="Golden Author", status="Recovered", follow_up="None"),
        TrueAlarmRecord(alarm_item="Storage warning", start_time="12:00", end_time="", checked_by="Golden Second",
                        recorded_by="Golden Author", status="Open", follow_up=LONG),
    ])
    for k, row in enumerate(alarm_rows, 1):
        _alarm(r, k, **row)
    plan = {
        by_sheet["vm"][0].id: ("W", "Cluster warning\nDRS imbalance on host 2", None),
        by_sheet["vm"][1].id: ("W", "", None),  # W 但沒有備註
        by_sheet["software"][1].id: ("F", "Chart not updating\nService restarted at 10:20\nStill failing", None),
        by_sheet["physical"][1].id: ("N", "Not officially launched", True),
        by_sheet["physical"][4].id: ("N", "Not officially launched", None),  # 未勾「未上線」
        by_sheet["physical"][6].id: ("F", LONG, None),
        by_sheet["pi"][0].id: ("W", "Collector restarted", None),
        by_sheet["pi"][2].id: (None, "", None),  # 沒有勾選
    }
    _results(r, items, plan)
    from app.models import ChecklistResult

    db.session.add(ChecklistResult(report_id=r.id, item_id=inactive.id, result="F", note="Deleted item result"))
    db.session.flush()

    _image(upload_dir, r, "onsite", "photo.png", "onsite1.png", 1)
    _image(upload_dir, r, "onsite", "shot_small.png", "onsite2.png", 2)
    _image(upload_dir, r, "alarm", "photo.png", "alarm1.png", 1)
    _image(upload_dir, r, "alarm", "shot_rgba.png", "alarm2.png", 2)
    sections = ScreenshotSection.query.order_by(ScreenshotSection.order).all()
    skip = {"4", "5", "14", "15", "17", "16"}  # 40 / 46 個章節有截圖
    assets = ["shot_rgb.png", "shot_small.png", "shot_rgba.png", "shot_palette.png", "shot_wide.png"]
    special = {"1": ("done", {"status": "ok", "dates": ["2026-12-31", "2026-12-30"], "time": "9:02 AM",
                              "region": "taskbar", "ocr": {"taskbar": "9:02 AM 12/31/2026 12/30/2026"}}),
               "2": ("done", _ok_clock(dt.date(2026, 12, 30))),
               "3": ("done", {"status": "time_only", "dates": [], "time": "9:05 AM", "region": "taskbar",
                              "ocr": {"taskbar": "192.0.2.10 9:05 AM"}}),
               "6": ("done", {"status": "unreadable", "dates": [], "time": "9:06 AM", "region": "taskbar",
                              "ocr": {"taskbar": "9:06 AM 12/3?/2O26"}}),
               "7": ("done", {"status": "no_clock", "dates": [], "time": "", "region": "",
                              "ocr": {"taskbar": "", "top-right": ""}}),
               "8": ("pending", None)}
    n = 0
    for sec in sections:
        if sec.code in skip:
            continue
        count = 3 if sec.code == "17.3" else 1
        for k in range(count):
            n += 1
            st, ocr = special.get(sec.code, ("done", _ok_clock(day)))
            _image(upload_dir, r, "screenshot", assets[n % len(assets)], f"shot{n:02d}.png", n, sec, ocr=ocr,
                   ocr_status=st)
    db.session.flush()
    return r


def _draft(users, items, by_sheet, upload_dir):
    from app import db
    from app.models import IssueRecord, ScreenshotSection

    r = _report(users, CASES["draft"], status="draft", inspection_summary="Draft summary.")
    r.issues.append(IssueRecord(received_by="Golden Author", description="Draft issue", status="Open"))
    plan = {it.id: (None, "", None) for it in items[::3]}
    _results(r, items, plan)
    sec = ScreenshotSection.query.filter_by(code="1").one()
    _image(upload_dir, r, "screenshot", "shot_rgb.png", "d1.png", 1, sec, ocr=_ok_clock(CASES["draft"]))
    sec = ScreenshotSection.query.filter_by(code="4.2").one()
    _image(upload_dir, r, "screenshot", "shot_palette.png", "d2.png", 2, sec)
    db.session.flush()
    return r


def _fix_times():
    """所有時間欄位改成固定值：FIXED_TIME + id 分鐘 + 欄位序號秒（沒有 id 的資料表用 FIXED_TIME）。"""
    from sqlalchemy import DateTime, Integer, text

    from app import db

    for table in db.metadata.sorted_tables:
        idcol = table.c.get("id")
        has_id = idcol is not None and isinstance(idcol.type, Integer)
        for k, col in enumerate(table.columns):
            if not isinstance(col.type, DateTime):
                continue
            expr = (f"CAST(:base AS timestamp) + (id * interval '1 minute') + interval '{k} second'" if has_id
                    else "CAST(:base AS timestamp)")
            db.session.execute(text(f'UPDATE "{table.name}" SET "{col.name}" = {expr} WHERE "{col.name}" IS NOT NULL'),
                               {"base": FIXED_TIME})
    db.session.commit()
    db.session.expire_all()


def build(app, upload_dir, template_path, spec=None, work_dir=None):
    """在 app 的資料庫建立情境資料（資料庫已有結構與主檔）。回傳 {"cases": {名稱: report id}, "history": [檔案]}。"""
    from app import db
    from app.models import ChecklistItem, Report, ScreenshotSection

    work_dir = work_dir or os.path.dirname(os.path.abspath(template_path))
    with app.app_context():
        spec = spec or template_spec()
        users = _users()
        items = ChecklistItem.query.filter_by(active=True).order_by(ChecklistItem.sheet, ChecklistItem.order,
                                                                     ChecklistItem.id).all()
        by_sheet = {k: [i for i in items if i.sheet == k] for k in SHEET_KEYS}
        # 範本中有、但在系統中已刪除的項目（舊日報仍有結果）
        inactive = by_sheet["vm"][2]
        inactive.active = False
        items = [i for i in items if i.id != inactive.id]
        by_sheet["vm"] = [i for i in by_sheet["vm"] if i.id != inactive.id]
        db.session.flush()
        rows = alarm_rows_full(by_sheet)

        minimal = _minimal(users, items, upload_dir)
        db.session.commit()
        imp, imp_img, history = _imported(users, spec, by_sheet, work_dir)
        r = db.session.get(Report, imp_img)
        sec = ScreenshotSection.query.filter_by(code="9").one()
        _image(upload_dir, r, "screenshot", "shot_wide.png", "imp1.png", 1, sec, ocr=_ok_clock(CASES["imported_img"]))
        db.session.commit()
        _month(users, items, by_sheet, rows)
        full = _full(users, items, by_sheet, rows, upload_dir, inactive)
        draft = _draft(users, items, by_sheet, upload_dir)
        db.session.commit()
        ids = {"full": full.id, "minimal": minimal.id, "imported": imp, "imported_img": imp_img, "draft": draft.id}
        # Excel 匯入記錄的匯入時間改成固定值
        for rid in (imp, imp_img):
            rep = db.session.get(Report, rid)
            meta = json.loads(rep.import_meta)
            meta["at"] = FIXED_TIME.isoformat(timespec="seconds")
            rep.import_meta = json.dumps(meta, ensure_ascii=False)
        db.session.commit()
        _fix_times()
        db.session.remove()
    return {"cases": ids, "history": [os.path.basename(p) for p in history]}
