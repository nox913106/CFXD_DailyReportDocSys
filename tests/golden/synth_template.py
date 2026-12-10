"""合成的 CheckList 活頁簿（golden 測試用；真正的客戶範本不放在 git）。

build_template(path, spec) 產生「範本」；build_history(path, spec, fill) 產生已填好的「過去日報 Excel」
（Excel 匯入用：公式一律換成值，因為 openpyxl 無法寫入公式的快取值）。

spec 是一般的 dict（不讀程式中的常數），所以新舊兩版程式用同一份 spec 會得到完全相同的檔案。
CFXD_SPEC 對應 v5.0.0 的 CHECK_COLS 與 Alarm Summary 儲存格位置；items 由呼叫端放入
（資料庫中各工作表依順序的前 15 個檢查項目）。

存檔後重寫 zip：固定成員順序、時間、壓縮等級與 docProps 的建立 / 修改時間，同樣的輸入永遠得到同樣的位元組。
"""

import copy
import datetime as dt
import hashlib
import io
import re
import zipfile

ALARM_TIME_FORMAT = "[$-409]h:mm\\ AM/PM;@"
DATE_FORMAT = "yyyy\\-mm\\-dd;@"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
FIXED_CORE_TIME = "2026-01-01T00:00:00Z"

CFXD_SPEC = {
    "sheet_order": ["Alarm Summary", "Summary", "Virtual Machines", "Software", "Physical devices", "PI"],
    "alarm": {
        "sheet": "Alarm Summary",
        "title": "Synthetic SLA - Daily Inspection CheckList Alarm Summary",
        "labels": {"H2": "Inspection Date", "H3": "Inspection Time", "H4": "Revision Number", "H5": "Recorded By"},
        "date": "I2", "time": "I3", "revision": "I4", "author": "I5",
        "doc_cell": "F2",
        "header_row": 6, "first_row": 7, "last_row": 20, "style_row": 8,
        "columns": "BCDEFGHI",
        "headers": ["No.", "Category", "Item", "Device Name", "Description", "Reason", "False Alarm (Y/N)", "Note"],
        "widths": {"A": 2.5, "B": 5, "C": 16, "D": 8, "E": 18, "F": 34, "G": 30, "H": 10, "I": 26},
        "wrap": "FGI",
        "print_area": "A2:I20",
        "scale": 62,
        "row_break": 14,
    },
    "doc_formula": '="CFXD-SCA-RLY-DPR-"&TEXT(387+({date}-DATE(2025,6,12)),"000000")',
    "doc_prefix": "CFXD-SCA-RLY-DPR-",
    "doc_base": (2025, 6, 12, 387),
    "contractor_prefix": "RT230018-CFXD SLA-RP-",
    "contractor_offset": 100,
    "summary": {"sheet": "Summary", "scale": 53},
    "check_sheets": [
        {"key": "vm", "name": "Virtual Machines", "cols": ["F", "H", "J", "L"], "scale": 45, "location": False},
        {"key": "software", "name": "Software", "cols": ["I", "K", "M", "O"], "scale": 47, "location": False},
        {"key": "physical", "name": "Physical devices", "cols": ["I", "K", "M", "O"], "scale": 48, "location": True},
        {"key": "pi", "name": "PI", "cols": ["F", "H", "J", "L"], "scale": 52, "location": False},
    ],
    "items": {},  # {sheet key: [{"device_name", "item_no", "status_type", "description", "location"}]}
}


def doc_number(spec, day):
    y, m, d, seq = spec["doc_base"]
    return f"{spec['doc_prefix']}{seq + (day - dt.date(y, m, d)).days:06d}"


def contractor_number(spec, day, delta=0):
    y, m, d, seq = spec["doc_base"]
    return f"{spec['contractor_prefix']}{seq + (day - dt.date(y, m, d)).days - spec['contractor_offset'] + delta:06d}"


def _styles():
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    thin = Side(style="thin", color="FF000000")
    return {
        "border": Border(left=thin, right=thin, top=thin, bottom=thin),
        "font": Font(name="Calibri", size=11),
        "bold": Font(name="Calibri", size=11, bold=True),
        "title": Font(name="Calibri", size=16, bold=True),
        "head_fill": PatternFill("solid", fgColor="FFD9E1F2"),
        "wrap": Alignment(wrap_text=True, vertical="top"),
        "center": Alignment(horizontal="center", vertical="center", wrap_text=True),
        "top": Alignment(vertical="top"),
    }


def _page(ws, area, scale, landscape=True):
    from openpyxl.worksheet.page import PageMargins

    ws.print_area = area
    ws.page_setup.scale = scale
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.5, bottom=0.5, header=0.3, footer=0.3)
    ws.print_options.horizontalCentered = True


def _alarm_sheet(wb, spec, st, fill):
    a = spec["alarm"]
    ws = wb.active
    ws.title = a["sheet"]
    ws.merge_cells("B1:I1")
    ws["B1"] = a["title"]
    ws["B1"].font = st["title"]
    ws["B1"].alignment = st["center"]
    ws.row_dimensions[1].height = 24
    for coord, label in a["labels"].items():
        ws[coord] = label
        ws[coord].font = st["bold"]
    day = fill["day"] if fill else dt.date(2026, 1, 1)
    ws[a["date"]] = dt.datetime.combine(day, dt.time())
    ws[a["date"]].number_format = DATE_FORMAT
    ws[a["time"]] = fill.get("time", dt.time(10, 0)) if fill else dt.time(10, 0)
    ws[a["time"]].number_format = ALARM_TIME_FORMAT
    ws[a["revision"]] = fill.get("revision", 0) if fill else 0
    ws[a["author"]] = fill["author"] if fill else "Template Author"
    for coord in (a["date"], a["time"], a["revision"], a["author"]):
        ws[coord].alignment = st["top"]
    ws["E2"] = "Document No."
    if fill:
        ws[a["doc_cell"]] = fill.get("doc_no", doc_number(spec, day))
        ws["E3"] = "Contractor Doc No."
        ws["F3"] = fill["contractor_no"]
    else:
        ws[a["doc_cell"]] = spec["doc_formula"].format(date=a["date"])
    hr = a["header_row"]
    for col, text in zip(a["columns"], a["headers"]):
        c = ws[f"{col}{hr}"]
        c.value = text
        c.font = st["bold"]
        c.fill = st["head_fill"]
        c.border = st["border"]
        c.alignment = st["center"]
    ws.row_dimensions[hr].height = 30
    for r in range(a["first_row"], a["last_row"] + 1):
        for col in a["columns"]:
            c = ws[f"{col}{r}"]
            c.border = st["border"]
            c.font = st["font"]
            c.alignment = st["wrap"] if col in a["wrap"] else st["top"]
    ws.row_dimensions[a["style_row"]].height = 15.5
    ws.row_dimensions[a["first_row"] + 3].height = 31  # 範本中手動調整過列高的一列
    for col, w in a["widths"].items():
        ws.column_dimensions[col].width = w
    _page(ws, a["print_area"], a["scale"])
    from openpyxl.worksheet.pagebreak import Break

    ws.row_breaks.append(Break(id=a["row_break"]))
    for k, row in enumerate((fill or {}).get("alarms", ())):
        r = a["first_row"] + k
        ws[f"B{r}"] = k + 1
        for col, key in zip("CDEFGHI", ("category", "item", "device_name", "description", "reason", "false_alarm", "note")):
            ws[f"{col}{r}"] = row.get(key) or None
    return ws


def _check_sheet(wb, spec, st, sheet, fill):
    from openpyxl.utils import column_index_from_string as ci
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet(sheet["name"])
    cn, cw, cf, cnote = sheet["cols"]
    a = spec["alarm"]
    day = fill["day"] if fill else None
    ws["A1"] = "Document ID :"
    ws["A1"].font = st["bold"]
    ws["C1"] = doc_number(spec, day) if fill else spec["doc_formula"].format(date=f"'{a['sheet']}'!{a['date']}")
    ws["A2"] = "Revision Number"
    ws["C2"] = fill.get("revision", 0) if fill else 0  # 值在標籤右邊第二欄（中間空白）
    ws["A3"] = "Inspection Time"
    ws["B3"] = fill.get("time", dt.time(10, 0)) if fill else dt.time(10, 0)
    ws["B3"].number_format = ALARM_TIME_FORMAT
    ws["E2"] = "Revision Number (Alarm Summary)"
    ws["F2"] = fill.get("revision", 0) if fill else f"='{a['sheet']}'!{a['revision']}"  # 公式：填寫時略過
    hr = 4
    heads = ["No.", "Device Name", "Item", "Status Type", "Description"] + (["Location"] if sheet["location"] else [])
    for k, text in enumerate(heads, 1):
        ws.cell(row=hr, column=k, value=text)
    for col, text in zip((cn, cw, cf, cnote), ("Normal", "Warning", "Failed", "Note")):
        ws[f"{col}{hr}"] = text
    last_col = ci(cnote)
    for c in range(1, last_col + 1):
        cell = ws.cell(row=hr, column=c)
        cell.font = st["bold"]
        cell.fill = st["head_fill"]
        cell.border = st["border"]
        cell.alignment = st["center"]
    items = list(spec["items"].get(sheet["key"], ()))
    items.append({"device_name": "Spare Device", "item_no": "99.1", "status_type": "Spare",
                  "description": "Row without a matching item", "location": ""})
    results = (fill or {}).get("results", {})
    r = hr + 1
    group_start, group_dev = None, object()
    for n, it in enumerate(items, 1):
        if it["device_name"] != group_dev:
            if group_start is not None and r - 1 > group_start:
                ws.merge_cells(start_row=group_start, start_column=2, end_row=r - 1, end_column=2)
            group_start, group_dev = r, it["device_name"]
            ws.cell(row=r, column=2, value=it["device_name"] or None)
        ws.cell(row=r, column=1, value=n)
        try:
            ws.cell(row=r, column=3, value=float(it["item_no"]))  # Excel 會把 11.10 存成 11.1
        except ValueError:
            ws.cell(row=r, column=3, value=it["item_no"])
        ws.cell(row=r, column=4, value=it["status_type"] or None)
        ws.cell(row=r, column=5, value=it["description"] or None)
        if sheet["location"]:
            ws.cell(row=r, column=6, value=it.get("location") or None)
        res = results.get(it["item_no"], ("", None)) if fill else ("", None)
        code, note = res
        for c, col in (("N", cn), ("W", cw), ("F", cf)):
            ws[f"{col}{r}"] = None if code is None else (code == c)
        ws[f"{cnote}{r}"] = note or None
        for c in range(1, last_col + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = st["border"]
            cell.font = st["font"]
            cell.alignment = st["wrap"]
        r += 1
    if group_start is not None and r - 1 > group_start:
        ws.merge_cells(start_row=group_start, start_column=2, end_row=r - 1, end_column=2)
    widths = {1: 4, 2: 18, 3: 7, 4: 22, 5: 40, 6: 12}
    for c in range(1, last_col + 1):
        ws.column_dimensions[get_column_letter(c)].width = widths.get(c, 9)
    ws.column_dimensions[cnote].width = 30
    _page(ws, f"A1:{cnote}{r - 1}", sheet["scale"])
    return ws, hr + 1, r - 1


def _summary_sheet(wb, spec, st, ranges, fill):
    from openpyxl.chart import BarChart, PieChart, Reference

    ws = wb.create_sheet(spec["summary"]["sheet"], 1)
    ws["B2"] = "Inspection Summary"
    ws["B2"].font = st["title"]
    row = 4
    first_block = None
    for sheet in spec["check_sheets"]:
        ws.cell(row=row, column=2, value=sheet["name"]).font = st["bold"]
        ws.cell(row=row, column=3, value="Qty").font = st["bold"]
        ws.cell(row=row, column=4, value="Percentage").font = st["bold"]
        top = row + 1
        name, r1, r2 = ranges[sheet["key"]]
        counts = (fill or {}).get("counts", {}).get(sheet["key"], {})
        for k, (label, col) in enumerate(zip(("Normal", "Warning", "Failed"), sheet["cols"])):
            r = top + k
            ws.cell(row=r, column=2, value=label)
            if fill:
                ws.cell(row=r, column=3, value=counts.get(label[0], 0))
                total = sum(counts.get(x, 0) for x in "NWF") or 1
                ws.cell(row=r, column=4, value=counts.get(label[0], 0) / total)
            else:
                ws.cell(row=r, column=3, value=f"=COUNTIF('{name}'!{col}{r1}:{col}{r2},TRUE)")
                ws.cell(row=r, column=4, value=f"=C{r}/SUM(C{top}:C{top + 2})")
            ws.cell(row=r, column=4).number_format = "0%"
            for c in (2, 3, 4):
                ws.cell(row=r, column=c).border = st["border"]
        if first_block is None:
            first_block = top
        row = top + 4
    for col, w in {"A": 2, "B": 22, "C": 10, "D": 12}.items():
        ws.column_dimensions[col].width = w
    pie = PieChart()
    pie.title = "Virtual Machines"
    pie.add_data(Reference(ws, min_col=3, min_row=first_block, max_row=first_block + 2))
    pie.set_categories(Reference(ws, min_col=2, min_row=first_block, max_row=first_block + 2))
    pie.height, pie.width = 6, 9
    ws.add_chart(pie, "F4")
    bar = BarChart()
    bar.title = "Normal per sheet"
    bar.add_data(Reference(ws, min_col=3, min_row=first_block, max_row=row - 4))
    bar.height, bar.width = 6, 9
    ws.add_chart(bar, "F18")
    _page(ws, f"A1:L{max(row, 32)}", spec["summary"]["scale"])
    return ws


def _workbook(spec, fill=None):
    import openpyxl

    st = _styles()
    wb = openpyxl.Workbook()
    _alarm_sheet(wb, spec, st, fill)
    ranges = {}
    for sheet in spec["check_sheets"]:
        f = dict(fill, results=fill.get("results", {}).get(sheet["key"], {})) if fill else None
        _, r1, r2 = _check_sheet(wb, spec, st, sheet, f)
        ranges[sheet["key"]] = (sheet["name"], r1, r2)
    _summary_sheet(wb, spec, st, ranges, fill)
    wb._sheets = [wb[name] for name in spec["sheet_order"]]
    wb.active = 0
    props = wb.properties
    props.creator = props.lastModifiedBy = "golden"
    props.created = props.modified = dt.datetime(2026, 1, 1)
    return wb


def _member_key(name):
    first = {"[Content_Types].xml": 0, "_rels/.rels": 1}
    return (first.get(name, 2), name)


def deterministic_bytes(wb):
    """openpyxl 活頁簿 → 固定的 xlsx bytes。"""
    buf = io.BytesIO()
    wb.save(buf)
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in sorted(src.namelist(), key=_member_key):
            data = src.read(name)
            if name == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:(created|modified)[^>]*>)[^<]*(</dcterms:\2>)",
                              lambda m: m.group(1) + FIXED_CORE_TIME.encode() + m.group(3), data)
            info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = 0o600 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    return out.getvalue()


def _write(path, data):
    with open(path, "wb") as fh:
        fh.write(data)
    return hashlib.sha256(data).hexdigest()


def build_template(path, spec):
    """合成範本寫到 path，回傳 SHA-256。"""
    return _write(path, deterministic_bytes(_workbook(copy.deepcopy(spec))))


def build_history(path, spec, fill):
    """已填好的過去日報 Excel（公式換成值）寫到 path，回傳 SHA-256。

    fill：{"day", "author", "revision", "time", "contractor_no", "alarms": [dict],
           "results": {sheet key: {item_no: (N/W/F 或 None = 未勾, note)}}}"""
    spec = copy.deepcopy(spec)
    counts = {}
    for sheet in spec["check_sheets"]:
        res = fill.get("results", {}).get(sheet["key"], {})
        counts[sheet["key"]] = {c: sum(1 for v, _ in res.values() if v == c) for c in "NWF"}
    return _write(path, deterministic_bytes(_workbook(spec, dict(fill, counts=counts))))
