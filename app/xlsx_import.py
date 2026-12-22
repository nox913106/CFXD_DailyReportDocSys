"""把過去已結案日報的 CheckList Excel（檔名見文件格式設定檔 workbook.import_glob）匯入成已結案日報。

用途：跨日比對基準、告警歷程（365 天）、檢查結果.md / RAG 的歷史資料。
工作表名稱、Alarm Summary 的儲存格位置、文件編號格式都來自文件格式設定檔（profile）；以下的儲存格位置以內建設定檔為例。

- 一個檔案 = 一天。日期取 Alarm Summary 的 Inspection Date（I2），讀不到時用檔名中的日期。
- 內容不做任何修改：原始 Excel 逐位元保存（SHA-256 可查證），PDF 的 CheckList 部分直接用原始 Excel
  的儲存格值與版面畫出，不經過系統範本；撰寫人顯示 Excel 上的 Recorded By 原文。
- 另外解析進資料庫（跨日比對、告警歷程、檢查結果用）：Inspection Time、Revision、Recorded By、文件編號、
  Alarm Summary 每一列、各檢查表每一項的 Normal / Warning / Failed 與 Note；文字原樣保存，不去空白、不截斷。
- 匯入後由維護服務產生正式 PDF（封面 + 原始 Excel 的 CheckList），出現在「正式文件」頁；不上傳、不寄信。
- Excel 裡沒有的（封面的值班 / 問題 / 現場 / 告警記錄、照片、截圖、核准人）不會有。
- 檢查表依每列的文字對應到系統的檢查項目（checklist_template），舊版範本多出或少的項目列在警告中。
- 該日期已經有日報 → 略過（不覆蓋）；同一個檔案再匯入一次也會因此略過。
- New / Known / False Alarm：False = 標 Y 的列數；New = 前一份正式日報沒有的告警；Known = 其餘
  （設定檔 report.alarm_counts = false 時不計算，一律 0）。
"""

import datetime as dt
import hashlib
import io
import json
import os
import re
from dataclasses import dataclass, field

from flask import current_app

from . import db
from .checklist_template import align, check_cols, item_key, sheet_rows
from .models import note_says_not_launched
from .models import (
    OFFICIAL_STATUSES,
    AlarmSummaryRow,
    DELIVERY_STEPS,
    AuditLog,
    Delivery,
    ChecklistItem,
    ChecklistResult,
    Report,
    ReviewLog,
    User,
)
from .profile import current

DATE_RES = [re.compile(r"(20\d\d)[-._](\d\d)[-._](\d\d)"), re.compile(r"(20\d\d)(\d\d)(\d\d)")]
MAX_BYTES = 30 * 1024 * 1024


class ImportError_(ValueError):
    pass


def required_sheets():
    """匯入的 Excel 必須有的工作表：Alarm Summary + 各檢查表工作表（文件格式設定檔）。"""
    P = current()
    return [P.workbook.alarm_summary.sheet] + [s.workbook_sheet for s in P.sheets]


def _default_time():
    return current().report.default_inspection_time


@dataclass
class Parsed:
    filename: str
    sha256: str
    report_date: dt.date = None
    inspection_time: str = field(default_factory=_default_time)
    revision: int = 0
    author: str = ""
    doc_no: str = ""
    contractor_doc_no: str = ""
    data: bytes = b""
    alarms: list = field(default_factory=list)  # [dict]
    results: dict = field(default_factory=dict)  # item_id -> (N/W/F/None, note)
    counts: dict = field(default_factory=dict)  # sheet -> {"rows", "matched", "N", "W", "F", "blank"}
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)  # 資料不一致：這個檔案拒絕匯入，人工修正後重新上傳複檢


def _date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        return _date_from_text(v)
    return None


def _date_from_text(s):
    for rx in DATE_RES:
        m = rx.search(s or "")
        if m:
            try:
                return dt.date(int(m[1]), int(m[2]), int(m[3]))
            except ValueError:
                continue
    return None


def _time(v):
    r = current().report
    if isinstance(v, dt.datetime):
        v = v.time()
    if isinstance(v, dt.time):
        return v.strftime(r.import_time_format)
    if isinstance(v, (int, float)) and 0 <= v < 1:  # Excel 時間序號
        minutes = round(v * 24 * 60)
        return dt.time(minutes // 60 % 24, minutes % 60).strftime(r.import_time_format)
    if isinstance(v, str) and v.strip():
        return v  # 原文
    return r.default_inspection_time


def _text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Y" if v else "N"
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()[:10]
    return str(v)  # 原文，不去空白


def parse(filename, data):
    """解析一個 Excel；格式不對時 raise ImportError_。"""
    import openpyxl

    if len(data) > MAX_BYTES:
        raise ImportError_("檔案超過 30 MB")
    if not data.startswith(b"PK"):
        raise ImportError_("不是 Excel 檔（.xlsx / .xlsm）")
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as e:  # noqa: BLE001
        raise ImportError_(f"無法開啟：{e}") from e
    missing = [s for s in required_sheets() if s not in wb.sheetnames]
    if missing:
        raise ImportError_("缺少工作表：" + "、".join(missing) + "（不是 CheckList 日報）")

    P = current()
    AS = P.workbook.alarm_summary
    p = Parsed(filename=filename, sha256=hashlib.sha256(data).hexdigest(), data=data)
    ws = wb[AS.sheet]
    p.report_date = _date(ws[AS.date_cell].value) or _date_from_text(filename)
    if not p.report_date:
        raise ImportError_(f"讀不到日期（{AS.sheet} 的 {AS.date_cell} 或檔名中的日期）")
    file_day = _date_from_text(filename)
    if file_day and file_day != p.report_date:
        p.errors.append(f"日期不一致：檔名是 {file_day}，{AS.sheet} 的 Inspection Date（{AS.date_cell}）是 {p.report_date}")
    p.inspection_time = _time(ws[AS.time_cell].value)
    try:
        p.revision = max(0, int(float(ws[AS.revision_cell].value or 0)))
    except (TypeError, ValueError):
        p.revision = 0
    p.author = _text(ws[AS.author_cell].value)
    numbers = P.doc_numbers
    found = [{} for _ in numbers]  # 每個編號欄位：編號 -> [工作表!儲存格]
    for sheet in wb.worksheets:
        for row in sheet.iter_rows(max_row=P.workbook.docno_scan_rows):
            for c in row:
                if isinstance(c.value, str):
                    for n, hits in zip(numbers, found):
                        for m in n.import_regex.finditer(c.value):
                            hits.setdefault(m[0], []).append(f"{sheet.title}!{c.coordinate}")
    expect = P.doc_values(p.report_date)

    def where(cells):
        return "、".join(cells[:4]) + (f" 等 {len(cells)} 處" if len(cells) > 4 else "")

    # 文件編號依日期固定（設定檔的編號規則）：Excel 內的編號必須等於該日期的正確編號，而且各工作表一致
    issued = {}  # 欄位 → Excel 裡沿用舊寫法的編號（當初發出的編號，照原樣保存）
    for i, (n, hits) in enumerate(zip(numbers, found)):
        want = expect[n.field]
        former = n.former_values(P.seq(p.report_date))
        used = [value for value in hits if value in former]
        if used and len(hits) == 1:  # 各工作表一致才接受
            issued[n.field] = used[0]
            p.warnings.append(f"沿用當初發出的文件編號 {used[0]}（現在的寫法是 {want}）")
            continue
        for value, cells in hits.items():
            if value == want:
                continue
            if i == 0:
                p.errors.append(f"文件編號錯誤：{p.report_date} 的正確文件編號是 {want}，"
                                f"但 Excel 填的是 {value}（{where(cells)}）")
            else:
                p.errors.append(f"承包商文件編號錯誤：{p.report_date} 應為 {want}，但 Excel 填的是 {value}（{where(cells)}）")
    for n, hits in zip(numbers, found):
        want = issued.get(n.field, expect[n.field])
        if n.import_missing == "warn":
            setattr(p, n.field, want)
            if not hits:
                p.warnings.append(f"Excel 裡沒有文件編號，依日期推算為 {want}")
        else:  # auto：Excel 沒有時留空，建立日報時依日期自動產生
            setattr(p, n.field, want if hits else "")

    cols = AS.columns
    read_cols = list(dict.fromkeys([*cols.values(), *AS.presence_columns]))
    yes = AS.false_alarm_yes.upper()
    for r in range(AS.first_row, ws.max_row + 1):
        vals = {c: _text(ws[f"{c}{r}"].value) for c in read_cols}
        if not any(vals[c].strip() for c in AS.presence_columns):
            continue
        row = {k: vals[c] for k, c in cols.items()}
        row["false_alarm"] = "Y" if row["false_alarm"].strip().upper().startswith(yes) else "N"
        p.alarms.append(row)

    items_all = ChecklistItem.query.order_by(ChecklistItem.sheet, ChecklistItem.order, ChecklistItem.id).all()
    for sheet, (name, cn, cw, cf, cnote) in check_cols().items():
        sws = wb[name]
        active = [i for i in items_all if i.sheet == sheet and i.active]
        inactive = {}
        for i in items_all:
            if i.sheet == sheet and not i.active:
                inactive.setdefault(item_key(i), i)
        rows = sheet_rows(sws, sheet, {item_key(i) for i in active} | set(inactive))
        m = align(sheet, rows, active)
        cnt = {"rows": len(rows), "matched": 0, "N": 0, "W": 0, "F": 0, "blank": 0}
        unmatched = []
        for row in rows:
            it = m.pairs.get(row.row) or (inactive.get(row.key) if row.key else None)
            if it is None:
                unmatched.append(row)
                continue
            marks = [code for code, col in (("F", cf), ("W", cw), ("N", cn)) if sws[f"{col}{row.row}"].value is True]
            if len(marks) > 1:
                p.warnings.append(f"{name} 第 {row.row} 列（{it.item_no}）同時勾了 {'/'.join(marks)}，取最嚴重的 {marks[0]}")
            result = marks[0] if marks else None
            note = _text(sws[f"{cnote}{row.row}"].value)
            p.results[it.id] = (result, note)
            cnt["matched"] += 1
            cnt[result or "blank"] += 1
        p.counts[sheet] = cnt
        if m.mode == "position":
            p.warnings.append(f"{name}：文字對不到系統的檢查項目，依順序對應（請抽查結果是否正確）")
        if unmatched:
            p.warnings.append(f"{name}：{len(unmatched)} 列對應不到系統的檢查項目，未匯入（例：第 {unmatched[0].row} 列 "
                              f"{unmatched[0].label[:80]}）")
        if m.changed:
            p.warnings.append(f"{name}：{len(m.changed)} 列文字與系統項目不同，依位置對應（例：第 {m.changed[0][0].row} 列"
                              f" → {m.changed[0][1].item_no}）")
        not_in_file = sum(1 for i in active if i.id not in p.results)
        if not_in_file:
            p.warnings.append(f"{name}：系統有 {not_in_file} 個項目這份 Excel 沒有（當時還沒有這些項目），結果留空")
        if cnt["blank"]:
            p.warnings.append(f"{name}：{cnt['blank']} 項沒有勾選")
    return p


def _alarm_key(a):
    k = lambda s: " ".join((s or "").split()).casefold()  # noqa: E731
    return (k(a["category"]), (a["item"] or "").strip(), k(a["device_name"]), k(a["description"]))


def _prev_keys(day, exclude_id=None):
    q = Report.query.filter(Report.report_date < day, Report.status.in_(OFFICIAL_STATUSES))
    if exclude_id:
        q = q.filter(Report.id != exclude_id)
    prev = q.order_by(Report.report_date.desc()).first()
    if not prev:
        return None
    return {_alarm_key({c: getattr(r, c) for c in ("category", "item", "device_name", "description")})
            for r in prev.alarm_rows}


def _counts(report_date, alarms, exclude_id=None):
    false = sum(1 for a in alarms if a["false_alarm"] == "Y")
    prev = _prev_keys(report_date, exclude_id)
    new = 0 if prev is None else sum(1 for a in alarms if a["false_alarm"] != "Y" and _alarm_key(a) not in prev)
    return new, len(alarms) - false - new, false


def _match_author(name):
    if not name:
        return None
    low = name.strip().casefold()
    for u in User.query.filter(User.role.notin_(("admin", "guest"))).order_by(User.id):  # 訪客 = 沒有權限
        if low in {(u.display_name or "").casefold(), (u.username or "").casefold()}:
            return u
    return None


def import_one(filename, data, user, dry_run=False):
    """回傳 dict：status = imported / would_import / skipped / error，以及日期、文件編號、統計、警告。"""
    try:
        p = parse(filename, data)
    except ImportError_ as e:
        return {"file": filename, "status": "error", "message": str(e)}
    out = {"file": filename, "sha256": p.sha256, "date": p.report_date.isoformat(), "doc_no": p.doc_no, "author": p.author,
           "alarms": len(p.alarms), "counts": p.counts, "warnings": p.warnings, "errors": p.errors}
    if p.errors:  # 資料不一致：只拒絕這個檔案，說明錯在哪裡，人工修正後重新上傳複檢
        out.update(status="error", message=f"拒絕匯入：發現 {len(p.errors)} 處資料錯誤，請人工檢查修正 Excel 後重新上傳複檢")
        return out
    existing = Report.query.filter_by(report_date=p.report_date).first()
    if existing:
        out.update(status="skipped", message=f"{p.report_date} 已有日報（{existing.doc_no}，{existing.status_label}），不覆蓋",
                   report_id=existing.id)
        return out
    dup = Report.query.filter(db.func.lower(Report.doc_no) == p.doc_no.lower()).first()
    if dup:
        out.update(status="skipped", message=f"文件編號 {p.doc_no} 已用在 {dup.report_date} 的日報")
        return out
    if not sum(c["matched"] for c in p.counts.values()):
        out.update(status="error", message="檢查表一個項目都對應不到，可能不是這個系統的 CheckList")
        return out
    if dry_run:
        out.update(status="would_import", message="檢查通過，可以匯入")
        return out

    # 撰寫人顯示 Excel 的 Recorded By 原文（Report.author_name）；author_id 只是資料庫需要的關聯
    P = current()
    counts = P.report.alarm_counts
    author = _match_author(p.author)
    now = dt.datetime.now()
    rel = os.path.join("imported_xlsx", f"{p.report_date:%Y}", f"{p.sha256}.xlsx")
    full = os.path.join(current_app.instance_path, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full + ".part", "wb") as fh:
        fh.write(p.data)
    os.replace(full + ".part", full)
    new, known, false = _counts(p.report_date, p.alarms) if counts else (0, 0, 0)
    docs = {f: getattr(p, f) or auto for f, auto in P.doc_values(p.report_date).items()}
    report = Report(
        report_date=p.report_date, **docs,
        revision=p.revision, inspection_time=p.inspection_time, author_id=(author or user).id,
        first_line_officer=p.author, status="closed", updated_by_id=user.id,
        alarm_new=new, alarm_known=known, alarm_false=false,
        import_meta=json.dumps({"file": filename, "sha256": p.sha256, "xlsx": rel, "author": p.author, "warnings": p.warnings,
                                "counts": p.counts, "at": now.isoformat(timespec="seconds"), "by": user.name},
                               ensure_ascii=False),
    )
    for i, a in enumerate(p.alarms, 1):
        report.alarm_rows.append(AlarmSummaryRow(order=i, **a))
    db.session.add(report)
    db.session.flush()
    ids = set(p.results)
    for (iid,) in db.session.query(ChecklistItem.id).filter_by(active=True):
        ids.add(iid)
    for iid in ids:
        res, note = p.results.get(iid, (None, ""))
        db.session.add(ChecklistResult(report_id=report.id, item_id=iid, result=res, note=note,
                                       not_launched=True if note_says_not_launched(note) else None))
    # 正式 PDF 由維護服務產生（與結案後的流程相同，只是不上傳、不寄信）
    skip = {k: {"status": "skipped", "message": "Excel 匯入的過去日報不發送", "at": now.isoformat(timespec="seconds")}
            for k, _ in DELIVERY_STEPS if k != "pdf"}
    db.session.add(Delivery(report_id=report.id, state="queued", closed_at=now, closed_by_id=user.id, run_after=now,
                            steps=json.dumps(skip, ensure_ascii=False)))
    db.session.add(ReviewLog(report_id=report.id, action="import", actor_id=user.id,
                             comment=f"從 {filename} 匯入（SHA-256 {p.sha256[:12]}…）"
                                     + (f"；{len(p.warnings)} 則警告" if p.warnings else "")))
    db.session.add(AuditLog(action="import_report", actor_id=user.id, target=p.doc_no,
                            detail=f"{p.report_date} 從 {filename} 匯入"))
    db.session.flush()
    nxt = _recount_next(p.report_date) if counts else None
    regen = _regenerate_later(p.report_date, nxt, user, filename)
    db.session.commit()
    if regen:
        p.warnings.append(f"已排入重新產生正式 PDF（Reports Control 與告警統計要包含這一天）：{'、'.join(regen)}")
    out.update(status="imported", report_id=report.id, warnings=p.warnings,
               message=f"已匯入：告警 {len(p.alarms)} 筆" + (f"（New {new} / Known {known} / False {false}）" if counts else ""))
    return out


def _recount_next(day):
    """匯入順序不一定照日期：下一份匯入的日報以這份為基準，重算它的 New / Known。"""
    nxt = (Report.query.filter(Report.report_date > day, Report.status.in_(OFFICIAL_STATUSES))
           .order_by(Report.report_date).first())
    if nxt and nxt.imported:
        alarms = [{c: getattr(r, c) for c in ("category", "item", "device_name", "description", "false_alarm")}
                  for r in nxt.alarm_rows]
        nxt.alarm_new, nxt.alarm_known, nxt.alarm_false = _counts(nxt.report_date, alarms, exclude_id=nxt.id)
        return nxt
    return None


def _regenerate_later(day, nxt, user, filename):
    """匯入順序不一定照日期。封面的 Reports Control 列出當月到該日的日報，下一份的 New / Known 也以這份為基準，
    所以同月份較晚日期、以及下一份的「Excel 匯入」日報，已產生的正式 PDF 要重新產生（舊檔移到 final_pdf/_superseded/）。
    系統建立的日報不動：它的正式 PDF 已經上傳、寄出。回傳重新產生的日期。"""
    from .delivery import final_path

    later = (Report.query.filter(Report.report_date > day, Report.import_meta.isnot(None),
                                 db.extract("year", Report.report_date) == day.year,
                                 db.extract("month", Report.report_date) == day.month).all())
    if nxt is not None and nxt.imported and nxt not in later:
        later.append(nxt)
    done = []
    for r in later:
        d = r.delivery
        if not d or not d.pdf_md5:
            continue  # 還沒產生：產生時就會用最新資料
        path = final_path(d)
        if path and os.path.isfile(path):
            rel = os.path.join("final_pdf", "_superseded", f"{dt.datetime.now():%Y%m%d-%H%M%S}_{os.path.basename(path)}")
            dst = os.path.join(current_app.instance_path, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(path, dst)
        old = d.pdf_md5
        d.pdf_path = d.pdf_name = d.pdf_md5 = d.pdf_sha256 = None
        d.pdf_size = None
        d.set_step("pdf", "pending", "等待重新產生")
        d.state, d.finished_at = "queued", None
        db.session.add(ReviewLog(report_id=r.id, action="import", actor_id=user.id,
                                 comment=f"匯入 {day}（{filename}）後重新產生正式 PDF；舊檔 MD5 {old} 移到 final_pdf/_superseded/"))
        done.append(r.report_date.isoformat())
    return done
