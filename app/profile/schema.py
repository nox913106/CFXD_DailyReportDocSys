"""文件格式設定檔的資料結構（凍結的 dataclass）與嚴格檢查。

TOML 讀進來的 dict 經 build() 轉成 Profile：
- 每個表格都拒絕不認得的鍵，必要的鍵都要有；
- 整數維持 int、浮點數維持 float（不轉型：PDF 的數值寫法要與舊版程式完全相同）；
- 陣列變成 tuple，表格變成 MappingProxyType，正規表示式載入時就編譯；
- 所有錯誤一次收集，鍵的位置寫成 sheets[1].columns.note。

設定檔只有資料，不會載入或執行任何程式碼。
"""

import datetime as _dt
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from . import fmt

ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")
SUPPORTED_FORMAT = 1
SHEET_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,15}$")  # ChecklistItem.sheet 是 String(16)
RESERVED_SHEET_KEYS = frozenset({"new", "edit", "delete", "import", "export", "reorder", "template", "static", "admin",
                                 "api"})
COL_RE = re.compile(r"^[A-Z]{1,3}$")
CELL_RE = re.compile(r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")
SECTION_CODE_RE = re.compile(r"^\d{1,3}(\.\d{1,3})?$")
FILENAME_RE = re.compile(r"^[\w.\- ]+\.pdf$")
DOC_FIELDS = ("doc_no", "contractor_doc_no")
SHIFT_VALUES = ("first_line_officer", "second_line_support", "approver", "author")
SEVERITIES = ("錯誤", "警告")
CONTENTS_KEYS = ("lot", "rev", "s1", "s2", "s3", "s4")
ALARM_COLUMN_KEYS = ("category", "item", "device_name", "description", "reason", "false_alarm", "note")
SETTINGS_LIST_KEYS = frozenset({"warroom_known_keywords", "warroom_types"})
SETTINGS_KEYS = frozenset({"sp_folder", "mail_subject", "tracking_name", "tracking_folder", "mail_body",
                           "warroom_known_keywords", "warroom_types", "reminder_time", "deadline_time"})
CHECKLIST_KEYS = ("sheet", "order", "category", "no", "device_type", "group_item", "device_name", "item_no", "location",
                  "status_type", "description")
CHECKLIST_OPTIONAL_KEYS = ("sample_note",)
DOCNO_TEST_SEQS = (0, 1, 500, 999999)
DOCNO_MAX_LEN = 64  # Report.doc_no / contractor_doc_no 欄位長度


# ---------------------------------------------------------------- 資料結構


@dataclass(frozen=True)
class Identity:
    display_name: str
    project_title: str
    document_title: str
    contractor: str


@dataclass(frozen=True)
class DocSequence:
    base_date: _dt.date
    base_seq: int


@dataclass(frozen=True)
class DocNumber:
    field: str
    label: str
    format: str
    offset: int
    import_regex: re.Pattern
    import_missing: str  # "warn" | "auto"
    former_formats: tuple = ()  # 以前用過的編號寫法：匯入舊 Excel 時接受，日報沿用當初發出的編號

    def value(self, seq):
        return self.format.format(seq=seq + self.offset)

    def former_values(self, seq):
        return [f.format(seq=seq + self.offset) for f in self.former_formats]


@dataclass(frozen=True)
class ReportSpec:
    default_issue_purpose: str
    default_inspection_time: str
    inspection_time_formats: tuple
    import_time_format: str
    narrative: bool
    default_inspection_summary: str
    default_onsite_summary: str
    alarm_counts: bool
    copy_fields: tuple


@dataclass(frozen=True)
class Columns:
    normal: str
    warning: str
    failed: str
    note: str


@dataclass(frozen=True)
class Sheet:
    key: str
    title: str
    workbook_sheet: str
    alarm_category: str
    columns: Columns
    show_location: bool


@dataclass(frozen=True)
class AlarmSummary:
    sheet: str
    date_cell: str
    time_cell: str
    revision_cell: str
    author_cell: str
    first_row: int
    style_row_offset: int
    no_column: str
    columns: Mapping[str, str]
    presence_columns: tuple
    wrap_columns: tuple
    same_text_columns: tuple
    line_height: Any
    print_area_start: str
    false_alarm_yes: str
    doc_no_cell: Any = None  # 範本以公式產生文件編號時，改寫成日報的編號


@dataclass(frozen=True)
class WorkbookSpec:
    template_display_name: str
    import_glob: str
    print_sheets: tuple
    checklist_outline: str
    docno_scan_rows: int
    header_labels: Mapping[str, str]
    header_value_span: int
    chart_anchor_header: str
    alarm_summary: AlarmSummary
    # 同 Excel 列印：超出列高的文字只印放得下的行、壓扁且沒有對應統計表的圖不印、圖例百分比加總為 100%
    match_excel_print: bool = False


@dataclass(frozen=True)
class ShiftRow:
    label: str
    value: str
    height: Any
    required: Any = None  # "錯誤" | "警告" | None


@dataclass(frozen=True)
class ShiftSpec:
    section_title: str
    section_height: Any
    rows: tuple


@dataclass(frozen=True)
class RecordField:
    key: str
    label: str
    height: Any = None
    main: bool = False
    kind: str = "text"  # "text" | "photo"
    image_height: Any = None


@dataclass(frozen=True)
class RecordBlock:
    fields: tuple
    section_title: Any = None
    editor_title: Any = None
    section_height: Any = None

    @property
    def main_field(self):
        return next((f for f in self.fields if f.main), None)

    def text_fields(self):
        """編輯頁用：不含 kind="photo" 的列（照片 / 截圖只在封面出現）。"""
        return tuple(f for f in self.fields if f.kind != "photo")


@dataclass(frozen=True)
class Records:
    shift: ShiftSpec
    issue: RecordBlock
    onsite: RecordBlock
    system_update: RecordBlock
    true_alarm: RecordBlock
    alarm_row: RecordBlock


@dataclass(frozen=True)
class IdentityRow:
    label: str
    value: str


@dataclass(frozen=True)
class ContentsEntry:
    prefix: str
    title: str
    key: str


@dataclass(frozen=True)
class CoverLayout:
    record_table_top_without_narrative: Any = None
    true_alarm_table_top_without_counts: Any = None
    # 以下 None = 內建版面
    section_heading_top: Any = None  # 第 1–4 章標題的上緣
    revision_table_top: Any = None
    reports_table_top: Any = None
    reports_header_height: Any = None
    reports_min_rows: Any = None


@dataclass(frozen=True)
class CoverSpec:
    na_text: str
    header_line1: str
    header_line2: str
    title_lines: tuple
    identity_rows: tuple
    contents_title: str
    contents: tuple
    tables_title: str
    tables: tuple
    revision_title: str
    revision_heads: tuple
    revision_bullet: str
    reports_control_heads: tuple
    headings: tuple
    alarm_count_lines: tuple
    outline_root: str
    outline: tuple
    layout: CoverLayout = field(default_factory=CoverLayout)


@dataclass(frozen=True)
class ScreenshotSpec:
    header_line1: str
    header_line2: str
    title: str
    ui_title: str
    outline_root: str
    contents_title: str
    page_breaks: tuple
    legacy_zwsp: tuple
    level2_x: Any = 54.0  # 第二層章節標題的左緣
    image_sections: tuple = ()  # 有子章節、但本身也要放圖的大章節
    summary: Any = None  # SummarySpec：截圖報告最後的文字總結章節


@dataclass(frozen=True)
class SummaryGroup:
    title: str
    items: tuple


@dataclass(frozen=True)
class SummarySpec:
    """截圖報告最後的文字總結：固定的三層標題（章節 → 群組 → 項目），每個項目的條列內容每天填寫。"""
    title: str
    groups: tuple

    def keys(self):
        """[(儲存用的 key, 群組名稱, 項目名稱)]"""
        return [(f"{g.title} / {item}", g.title, item) for g in self.groups for item in g.items]


@dataclass(frozen=True)
class OcrRegion:
    name: str
    box: tuple


@dataclass(frozen=True)
class OcrSpec:
    enabled: bool
    date_order: str
    regions: tuple


@dataclass(frozen=True)
class ChecksSpec:
    record_check: str
    no_issue_re: re.Pattern
    no_onsite_re: re.Pattern
    alarm_total_rule: str
    equivalent_words: tuple
    not_launched_re: re.Pattern
    approver_required: str


@dataclass(frozen=True)
class CheckReportSpec:
    type: str
    import_docno_re: re.Pattern


@dataclass(frozen=True)
class PdfSpec:
    filename: str
    purpose_fallback: str
    title: str
    reissued_by: str


@dataclass(frozen=True)
class AiSpec:
    prompt_subject: str


@dataclass(frozen=True)
class UiSpec:
    landing_lead: str
    checklist_title: str
    second_line_placeholder: str
    import_example_date: _dt.date
    short_doc_no_parts: int
    section_titles: Mapping[str, str]


@dataclass(frozen=True)
class SeedSpec:
    checklist: str  # 設定檔目錄下的相對路徑
    screenshot_sections: str
    checklist_rows: tuple = ()  # 每列一個唯讀 dict（目前的 checklist.json 格式）
    sections: tuple = ()  # ((code, title), ...)，順序即章節順序


@dataclass(frozen=True)
class Profile:
    format: int
    id: str
    version: str
    sha256: str
    source: str  # "builtin" 或外部設定檔目錄的絕對路徑
    identity: Identity
    doc_sequence: DocSequence
    doc_numbers: tuple
    report: ReportSpec
    sheets: tuple
    workbook: WorkbookSpec
    records: Records
    cover: CoverSpec
    screenshots: ScreenshotSpec
    ocr: OcrSpec
    checks: ChecksSpec
    check_report: CheckReportSpec
    pdf: PdfSpec
    settings_defaults: Mapping[str, Any]
    ai: AiSpec
    ui: UiSpec
    seed: SeedSpec

    @property
    def external(self):
        return self.source != "builtin"

    # 文件編號
    def seq(self, d):
        return self.doc_sequence.base_seq + (d - self.doc_sequence.base_date).days

    def doc_number(self, field_name):
        """field_name（doc_no / contractor_doc_no）的編號規則；設定檔沒有列出時為 None。"""
        return next((n for n in self.doc_numbers if n.field == field_name), None)

    def doc_values(self, d):
        """{"doc_no": …, "contractor_doc_no": …}；設定檔沒有列出的欄位為 ""。"""
        s = self.seq(d)
        out = {f: "" for f in DOC_FIELDS}
        for n in self.doc_numbers:
            out[n.field] = n.value(s)
        return out

    def doc_no(self, d):
        return self.doc_values(d)["doc_no"]

    def contractor_doc_no(self, d):
        return self.doc_values(d)["contractor_doc_no"]

    # 檢查表工作表
    def sheet(self, key):
        """KeyError：呼叫端轉成 abort(404)。"""
        for s in self.sheets:
            if s.key == key:
                return s
        raise KeyError(key)

    def sheet_titles(self):
        from collections import OrderedDict

        return OrderedDict((s.key, s.title) for s in self.sheets)

    def check_cols(self):
        """{key: (工作表名稱, Normal, Warning, Failed, Note 欄)}"""
        return {s.key: (s.workbook_sheet, s.columns.normal, s.columns.warning, s.columns.failed, s.columns.note)
                for s in self.sheets}

    def alarm_categories(self):
        return {s.key: s.alarm_category for s in self.sheets}

    def fmt(self, template, **fields):
        return fmt.render(template, **fields)


# ---------------------------------------------------------------- 檢查與建立


class _V:
    def __init__(self):
        self.errors = []

    def err(self, path, msg):
        self.errors.append((path, msg))


_REQ = object()


def _join(path, key):
    return f"{path}.{key}" if path else str(key)


def _type_err(v, p, what):
    v.err(p, f"必須是{what}")


def _str(v, x, p):
    if isinstance(x, str):
        return x
    return _type_err(v, p, "文字")


def _nonempty(v, x, p):
    s = _str(v, x, p)
    if s is not None and not s.strip():
        v.err(p, "不能是空白")
    return s


def _int(v, x, p):
    if isinstance(x, int) and not isinstance(x, bool):
        return x
    return _type_err(v, p, "整數")


def _pos_int(v, x, p):
    n = _int(v, x, p)
    if n is not None and n < 1:
        v.err(p, "必須大於 0")
    return n


def _num(v, x, p):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return x
    return _type_err(v, p, "數字")


def _pos_num(v, x, p):
    n = _num(v, x, p)
    if n is not None and not n > 0:
        v.err(p, "必須大於 0")
    return n


def _bool(v, x, p):
    if isinstance(x, bool):
        return x
    return _type_err(v, p, " true 或 false")


def _date(v, x, p):
    if isinstance(x, _dt.date) and not isinstance(x, _dt.datetime):
        return x
    return _type_err(v, p, "日期（例如 2025-06-12）")


def _choice(*opts):
    def conv(v, x, p):
        if isinstance(x, str) and x in opts:
            return x
        v.err(p, "必須是 " + " / ".join(opts) + " 其中之一")

    return conv


def _match(rx, what):
    def conv(v, x, p):
        s = _str(v, x, p)
        if s is not None and not rx.match(s):
            v.err(p, f"{s!r} 不是{what}")
        return s

    return conv


_col = _match(COL_RE, "欄位字母（例如 F）")
_cell = _match(CELL_RE, "儲存格位置（例如 I2）")


def _regex(flags=0):
    def conv(v, x, p):
        s = _str(v, x, p)
        if s is None:
            return None
        try:
            return re.compile(s, flags)
        except re.error as e:
            v.err(p, f"正規表示式錯誤：{e}")

    return conv


def _template(kind):
    def conv(v, x, p):
        s = _str(v, x, p)
        if s is not None:
            msgs = fmt.check(s, kind) or fmt.try_render(s, kind)
            for m in msgs:
                v.err(p, m)
        return s

    return conv


_text = _template("text")


def _list(conv, min_len=0, max_len=None):
    def lconv(v, x, p):
        if not isinstance(x, list):
            return _type_err(v, p, "陣列")
        if len(x) < min_len or (max_len is not None and len(x) > max_len):
            v.err(p, f"必須有 {min_len}～{max_len} 項" if max_len is not None else f"至少要有 {min_len} 項")
        return tuple(conv(v, item, f"{p}[{i}]") for i, item in enumerate(x))

    return lconv


def _map(conv, keys=None):
    """表格 → 唯讀 dict（保留順序）；keys：必須剛好是這些鍵。"""

    def mconv(v, x, p):
        if not isinstance(x, dict):
            return _type_err(v, p, "表格")
        if keys is not None:
            for k in x:
                if k not in keys:
                    v.err(_join(p, k), "不認得的設定")
            for k in keys:
                if k not in x:
                    v.err(_join(p, k), "缺少必要的設定")
        return MappingProxyType({k: conv(v, val, _join(p, k)) for k, val in x.items()})

    return mconv


def _table(cls, spec):
    """spec：{鍵: (轉換函式, 預設值或 _REQ)}"""

    def tconv(v, x, p):
        if not isinstance(x, dict):
            return _type_err(v, p, "表格")
        for k in x:
            if k not in spec:
                v.err(_join(p, k), "不認得的設定")
        kw = {}
        for name, (conv, default) in spec.items():
            if name in x:
                kw[name] = conv(v, x[name], _join(p, name))
            elif default is _REQ:
                v.err(_join(p, name), "缺少必要的設定")
                kw[name] = None
            else:
                kw[name] = default
        return cls(**kw)

    return tconv


def _box(v, x, p):
    nums = _list(_num, 4, 4)(v, x, p)
    if nums is None or len(nums) != 4 or any(n is None for n in nums):
        return nums
    x0, y0, x1, y1 = nums
    if not all(0 <= n <= 1 for n in nums) or not (x0 < x1 and y0 < y1):
        v.err(p, "必須是 [x0, y0, x1, y1]，介於 0～1，且 x0 < x1、y0 < y1")
    return nums


def _settings(v, x, p):
    if not isinstance(x, dict):
        return _type_err(v, p, "表格")
    out = {}
    for k, val in x.items():
        kp = _join(p, k)
        if k not in SETTINGS_KEYS:
            v.err(kp, "不能由設定檔提供預設值（可用：" + "、".join(sorted(SETTINGS_KEYS)) + "）")
            continue
        out[k] = _list(_str)(v, val, kp) if k in SETTINGS_LIST_KEYS else _str(v, val, kp)
    return MappingProxyType(out)


_RECORD_FIELD = _table(RecordField, {
    "key": (_nonempty, _REQ), "label": (_text, _REQ), "height": (_pos_num, _REQ), "main": (_bool, False),
    "kind": (_choice("text", "photo"), "text"), "image_height": (_pos_num, None),
})


def _block(editor_title):
    spec = {"section_title": (_text, _REQ), "section_height": (_pos_num, _REQ),
            "fields": (_list(_RECORD_FIELD, 1), _REQ)}
    if editor_title:
        spec["editor_title"] = (_str, _REQ)
    return _table(RecordBlock, spec)


SPEC = {
    "profile_format": (_int, _REQ),
    "id": (_str, _REQ),
    "version": (_nonempty, _REQ),
    "identity": (_table(Identity, {k: (_str, _REQ) for k in ("display_name", "project_title", "document_title",
                                                               "contractor")}), _REQ),
    "doc_sequence": (_table(DocSequence, {"base_date": (_date, _REQ), "base_seq": (_int, _REQ)}), _REQ),
    "doc_numbers": (_list(_table(DocNumber, {
        "field": (_choice(*DOC_FIELDS), _REQ), "label": (_nonempty, _REQ), "format": (_template("seq"), _REQ),
        "offset": (_int, _REQ), "import_regex": (_regex(), _REQ), "import_missing": (_choice("warn", "auto"), _REQ),
        "former_formats": (_list(_template("seq")), ()),
    }), 1, 2), _REQ),
    "report": (_table(ReportSpec, {
        "default_issue_purpose": (_str, _REQ), "default_inspection_time": (_str, _REQ),
        "inspection_time_formats": (_list(_nonempty, 1), _REQ), "import_time_format": (_nonempty, _REQ),
        "narrative": (_bool, _REQ), "default_inspection_summary": (_str, _REQ), "default_onsite_summary": (_str, _REQ),
        "alarm_counts": (_bool, _REQ), "copy_fields": (_list(_nonempty), _REQ),
    }), _REQ),
    "sheets": (_list(_table(Sheet, {
        "key": (_str, _REQ), "title": (_nonempty, _REQ), "workbook_sheet": (_nonempty, _REQ),
        "alarm_category": (_nonempty, _REQ),
        "columns": (_table(Columns, {k: (_col, _REQ) for k in ("normal", "warning", "failed", "note")}), _REQ),
        "show_location": (_bool, _REQ),
    }), 1, 8), _REQ),
    "workbook": (_table(WorkbookSpec, {
        "template_display_name": (_nonempty, _REQ), "import_glob": (_nonempty, _REQ),
        "print_sheets": (_list(_nonempty, 1), _REQ), "checklist_outline": (_nonempty, _REQ),
        "docno_scan_rows": (_pos_int, _REQ),
        "header_labels": (_map(_nonempty, ("revision", "inspection_time")), _REQ),
        "header_value_span": (_pos_int, _REQ), "chart_anchor_header": (_nonempty, _REQ),
        "alarm_summary": (_table(AlarmSummary, {
            "sheet": (_nonempty, _REQ), "date_cell": (_cell, _REQ), "time_cell": (_cell, _REQ),
            "revision_cell": (_cell, _REQ), "author_cell": (_cell, _REQ), "first_row": (_pos_int, _REQ),
            "style_row_offset": (_int, _REQ), "no_column": (_col, _REQ),
            "columns": (_map(_col, ALARM_COLUMN_KEYS), _REQ), "presence_columns": (_list(_col, 1), _REQ),
            "wrap_columns": (_list(_col), _REQ), "same_text_columns": (_list(_col), _REQ),
            "line_height": (_pos_num, _REQ), "print_area_start": (_cell, _REQ), "false_alarm_yes": (_nonempty, _REQ),
            "doc_no_cell": (_cell, None),
        }), _REQ),
        "match_excel_print": (_bool, False),
    }), _REQ),
    "records": (_table(Records, {
        "shift": (_table(ShiftSpec, {
            "section_title": (_text, _REQ), "section_height": (_pos_num, _REQ),
            "rows": (_list(_table(ShiftRow, {
                "label": (_text, _REQ), "value": (_choice(*SHIFT_VALUES), _REQ), "height": (_pos_num, _REQ),
                "required": (_choice(*SEVERITIES), None),
            }), 1), _REQ),
        }), _REQ),
        "issue": (_block(True), _REQ),
        "onsite": (_block(True), _REQ),
        "system_update": (_block(True), _REQ),
        "true_alarm": (_block(False), _REQ),
        "alarm_row": (_table(RecordBlock, {"fields": (_list(_table(RecordField, {
            "key": (_nonempty, _REQ), "label": (_str, _REQ)}), 1), _REQ)}), _REQ),
    }), _REQ),
    "cover": (_table(CoverSpec, {
        "na_text": (_text, _REQ), "header_line1": (_text, _REQ), "header_line2": (_text, _REQ),
        "title_lines": (_list(_text, 1), _REQ),
        "identity_rows": (_list(_table(IdentityRow, {"label": (_text, _REQ), "value": (_text, _REQ)}), 1, 10), _REQ),
        "contents_title": (_text, _REQ),
        "contents": (_list(_table(ContentsEntry, {"prefix": (_text, _REQ), "title": (_text, _REQ),
                                                  "key": (_choice(*CONTENTS_KEYS), _REQ)}), 6, 6), _REQ),
        "tables_title": (_text, _REQ), "tables": (_list(_text, 4, 4), _REQ),
        "revision_title": (_text, _REQ), "revision_heads": (_list(_text, 6, 6), _REQ),
        "revision_bullet": (_text, _REQ), "reports_control_heads": (_list(_text, 4, 4), _REQ),
        "headings": (_list(_text, 4, 4), _REQ), "alarm_count_lines": (_list(_text), _REQ),
        "outline_root": (_text, _REQ), "outline": (_list(_text, 7, 7), _REQ),
        "layout": (_table(CoverLayout, {
            **{k: (_pos_num, None) for k in (
                "record_table_top_without_narrative", "true_alarm_table_top_without_counts", "section_heading_top",
                "revision_table_top", "reports_table_top", "reports_header_height")},
            "reports_min_rows": (_pos_int, None)}), CoverLayout()),
    }), _REQ),
    "screenshots": (_table(ScreenshotSpec, {
        "header_line1": (_text, _REQ), "header_line2": (_text, _REQ), "title": (_text, _REQ),
        "ui_title": (_text, _REQ), "outline_root": (_text, _REQ), "contents_title": (_text, _REQ),
        "page_breaks": (_list(_match(SECTION_CODE_RE, "章節編號（例如 4.2）")), _REQ),
        "legacy_zwsp": (_list(_match(SECTION_CODE_RE, "章節編號（例如 4.2）")), _REQ),
        "level2_x": (_pos_num, 54.0),
        "image_sections": (_list(_match(SECTION_CODE_RE, "章節編號（例如 2）")), ()),
        "summary": (_table(SummarySpec, {
            "title": (_nonempty, _REQ),
            "groups": (_list(_table(SummaryGroup, {
                "title": (_nonempty, _REQ), "items": (_list(_nonempty, 1), _REQ)}), 1), _REQ),
        }), None),
    }), _REQ),
    "ocr": (_table(OcrSpec, {
        "enabled": (_bool, _REQ), "date_order": (_choice("MDY", "DMY"), _REQ),
        "regions": (_list(_table(OcrRegion, {"name": (_nonempty, _REQ), "box": (_box, _REQ)})), _REQ),
    }), _REQ),
    "checks": (_table(ChecksSpec, {
        "record_check": (_choice("narrative", "fields"), _REQ), "no_issue_re": (_regex(re.I), _REQ),
        "no_onsite_re": (_regex(re.I), _REQ), "alarm_total_rule": (_choice("counts", "wf_equals_rows"), _REQ),
        "equivalent_words": (_list(_list(_nonempty, 2)), _REQ), "not_launched_re": (_regex(re.I), _REQ),
        "approver_required": (_choice(*SEVERITIES), _REQ),
    }), _REQ),
    "check_report": (_table(CheckReportSpec, {"type": (_nonempty, _REQ), "import_docno_re": (_regex(), _REQ)}), _REQ),
    "pdf": (_table(PdfSpec, {
        "filename": (_template("filename"), _REQ), "purpose_fallback": (_nonempty, _REQ),
        "title": (_template("title"), _REQ), "reissued_by": (_nonempty, _REQ),
    }), _REQ),
    "settings_defaults": (_settings, _REQ),
    "ai": (_table(AiSpec, {"prompt_subject": (_template("plain"), _REQ)}), _REQ),
    "ui": (_table(UiSpec, {
        "landing_lead": (_str, _REQ), "checklist_title": (_str, _REQ), "second_line_placeholder": (_str, _REQ),
        "import_example_date": (_date, _REQ), "short_doc_no_parts": (_pos_int, _REQ),
        "section_titles": (_map(_str, ("s2", "s3", "s4")), _REQ),
    }), _REQ),
    "seed": (_table(SeedSpec, {"checklist": (_nonempty, _REQ), "screenshot_sections": (_nonempty, _REQ)}), _REQ),
}


def build(raw, *, sha256="", source="builtin", seeds=None):
    """raw（TOML 讀出的 dict）→ (Profile 或 None, 錯誤清單 [(鍵的位置, 訊息)])。

    seeds：{"checklist": 已解析的 JSON, "screenshot_sections": 已解析的 JSON}；None 表示不檢查種子資料。"""
    v = _V()
    if not isinstance(raw, dict):
        v.err("", "必須是表格")
        return None, v.errors
    kw = {}
    for k in raw:
        if k not in SPEC:
            v.err(k, "不認得的設定")
    for name, (conv, _) in SPEC.items():
        if name not in raw:
            v.err(name, "缺少必要的設定")
            kw[name] = None
        else:
            kw[name] = conv(v, raw[name], name)
    if v.errors:
        return None, v.errors
    kw["format"] = kw.pop("profile_format")
    prof = Profile(sha256=sha256, source=source, **kw)
    _rules(v, prof)
    if seeds is not None and not v.errors:
        rows, sections = _seed_data(v, prof, seeds)
        if not v.errors:
            prof = _replace(prof, seed=_replace(prof.seed, checklist_rows=rows, sections=sections))
    return (None if v.errors else prof), v.errors


def _replace(obj, **kw):
    import dataclasses

    return dataclasses.replace(obj, **kw)


def _rules(v, p):
    """跨欄位的規則（結構都正確之後才檢查）。"""
    if p.format != SUPPORTED_FORMAT:
        v.err("profile_format", f"本版支援 {SUPPORTED_FORMAT}")
    if not ID_RE.match(p.id):
        v.err("id", "需 2～32 個字元，小寫英文字母開頭，只能用小寫英數字、_ 與 -")

    # 文件編號
    fields = [n.field for n in p.doc_numbers]
    if len(set(fields)) != len(fields):
        v.err("doc_numbers", "field 不能重複")
    if fields and fields[0] != "doc_no":
        v.err("doc_numbers[0].field", "第一個編號必須是 doc_no（存入 Report.doc_no）")
    for i, n in enumerate(p.doc_numbers):
        formats = [("format", n.format)] + [(f"former_formats[{k}]", f) for k, f in enumerate(n.former_formats)]
        for name, template in formats:
            for s in DOCNO_TEST_SEQS:
                try:
                    val = template.format(seq=s)
                except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
                    v.err(f"doc_numbers[{i}].{name}", f"無法產生編號（seq={s}）：{e}")
                    break
                if len(val) > DOCNO_MAX_LEN:
                    v.err(f"doc_numbers[{i}].{name}", f"編號超過 {DOCNO_MAX_LEN} 個字元：{val}")
                    break
                ok = n.import_regex.fullmatch(val) if i == 0 else n.import_regex.search(val)
                if not ok:
                    v.err(f"doc_numbers[{i}].import_regex", f"與 {name} 產生的編號 {val} 不符")
                    break

    # 檢查表工作表
    print_sheets = set(p.workbook.print_sheets)
    seen_keys, seen_ws = set(), set()
    for i, s in enumerate(p.sheets):
        if not SHEET_KEY_RE.match(s.key):
            v.err(f"sheets[{i}].key", "需 1～16 個字元，小寫英文字母開頭，只能用小寫英數字與 _")
        elif s.key in RESERVED_SHEET_KEYS:
            v.err(f"sheets[{i}].key", f"{s.key} 是保留字")
        if s.key in seen_keys:
            v.err(f"sheets[{i}].key", f"{s.key} 重複")
        if s.workbook_sheet in seen_ws:
            v.err(f"sheets[{i}].workbook_sheet", f"{s.workbook_sheet} 重複")
        seen_keys.add(s.key)
        seen_ws.add(s.workbook_sheet)
        if s.workbook_sheet not in print_sheets:
            v.err(f"sheets[{i}].workbook_sheet", "必須列在 workbook.print_sheets")
    if p.workbook.alarm_summary.sheet not in print_sheets:
        v.err("workbook.alarm_summary.sheet", "必須列在 workbook.print_sheets")
    if len(set(p.workbook.print_sheets)) != len(p.workbook.print_sheets):
        v.err("workbook.print_sheets", "工作表名稱不能重複")

    # 紀錄欄位
    photo_rules = {"issue": (0, 0), "onsite": (0, 1), "system_update": (0, 0), "true_alarm": (1, 1)}
    for name, (lo, hi) in photo_rules.items():
        block = getattr(p.records, name)
        path = f"records.{name}.fields"
        keys = [f.key for f in block.fields]
        if len(set(keys)) != len(keys):
            v.err(path, "key 不能重複")
        mains = sum(1 for f in block.fields if f.main)
        if mains != 1:
            v.err(path, f"必須剛好有一個 main = true（目前 {mains} 個）")
        photos = sum(1 for f in block.fields if f.kind == "photo")
        if not lo <= photos <= hi:
            v.err(path, "不能有 kind = \"photo\"" if hi == 0 else
                  ("必須剛好有一個 kind = \"photo\"" if lo == hi else "最多一個 kind = \"photo\""))
        for j, f in enumerate(block.fields):
            if f.kind == "photo" and f.image_height is None:
                v.err(f"{path}[{j}].image_height", "kind = \"photo\" 必須設定 image_height")
            if f.kind != "photo" and f.image_height is not None:
                v.err(f"{path}[{j}].image_height", "只有 kind = \"photo\" 可以設定")
            if f.kind == "photo" and f.main:
                v.err(f"{path}[{j}].main", "照片列不能是主要欄位")
    keys = [f.key for f in p.records.alarm_row.fields]
    if len(set(keys)) != len(keys):
        v.err("records.alarm_row.fields", "key 不能重複")

    # 功能開關的相依條件
    r, layout = p.report, p.cover.layout
    if not r.narrative:
        if p.checks.record_check != "fields":
            v.err("checks.record_check", "report.narrative = false 時必須是 \"fields\"")
        if layout.record_table_top_without_narrative is None:
            v.err("cover.layout.record_table_top_without_narrative", "report.narrative = false 時必須設定")
        for k in ("default_inspection_summary", "default_onsite_summary"):
            if getattr(r, k) != "":
                v.err(f"report.{k}", "report.narrative = false 時必須是 \"\"")
    if not r.alarm_counts:
        if p.cover.alarm_count_lines:
            v.err("cover.alarm_count_lines", "report.alarm_counts = false 時必須是 []")
        if p.checks.alarm_total_rule == "counts":
            v.err("checks.alarm_total_rule", "report.alarm_counts = false 時不能是 \"counts\"")
        if layout.true_alarm_table_top_without_counts is None:
            v.err("cover.layout.true_alarm_table_top_without_counts", "report.alarm_counts = false 時必須設定")
        if "alarm_false" in r.copy_fields:
            v.err("report.copy_fields", "report.alarm_counts = false 時不能包含 alarm_false")
    if not any(_parses(r.default_inspection_time, f) for f in r.inspection_time_formats):
        v.err("report.default_inspection_time", "無法以 inspection_time_formats 的任何格式解析")

    # 封面
    keys = tuple(c.key for c in p.cover.contents)
    if keys != CONTENTS_KEYS:
        v.err("cover.contents", "key 必須依序是 " + "、".join(CONTENTS_KEYS))

    if p.screenshots.summary is not None:
        skeys = [k for k, _, _ in p.screenshots.summary.keys()]
        if len(set(skeys)) != len(skeys):
            v.err("screenshots.summary.groups", "群組與項目名稱的組合不能重複")

    # PDF 檔名（文件編號的 format 有錯時已列出錯誤，不再試產生檔名）
    if any(k.startswith("doc_numbers") for k, _ in v.errors):
        return
    dummy = {"doc_no": p.doc_numbers[0].value(1000), "contractor_doc_no": "", "revision": 0, "seq": 1000,
             "purpose": p.pdf.purpose_fallback.split(" ")[0], "date": "2026-01-01"}
    second = p.doc_number("contractor_doc_no")
    if second is not None:
        dummy["contractor_doc_no"] = second.value(1000)
    try:
        name = p.pdf.filename.format(**dummy)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        v.err("pdf.filename", f"無法產生檔名：{e}")
    else:
        if "/" in name or not FILENAME_RE.match(name):
            v.err("pdf.filename", f"產生的檔名 {name} 含有不允許的字元（只能用英數字、_ . - 與空白，結尾 .pdf）")


def _parses(s, f):
    try:
        _dt.datetime.strptime(s, f)
        return True
    except ValueError:
        return False


def _seed_data(v, p, seeds):
    rows_raw, sections_raw = seeds.get("checklist"), seeds.get("screenshot_sections")
    rows, sections = [], []
    keys = {s.key for s in p.sheets}
    if not isinstance(rows_raw, list):
        v.err(p.seed.checklist, "必須是陣列")
    else:
        for i, r in enumerate(rows_raw):
            path = f"{p.seed.checklist}[{i}]"
            if not isinstance(r, dict):
                v.err(path, "必須是物件")
                continue
            for k in r:
                if k not in CHECKLIST_KEYS and k not in CHECKLIST_OPTIONAL_KEYS:
                    v.err(f"{path}.{k}", "不認得的欄位")
            missing = [k for k in CHECKLIST_KEYS if k not in r]
            if missing:
                v.err(path, "缺少欄位 " + "、".join(missing))
                continue
            bad = [k for k, val in r.items() if k in CHECKLIST_KEYS + CHECKLIST_OPTIONAL_KEYS and not (
                isinstance(val, int) and not isinstance(val, bool) if k == "order" else isinstance(val, str))]
            for k in bad:
                v.err(f"{path}.{k}", "必須是整數" if k == "order" else "必須是文字")
            if bad:
                continue
            if r["sheet"] not in keys:
                v.err(f"{path}.sheet", f"{r['sheet']!r} 不是設定檔的工作表（{'、'.join(sorted(keys))}）")
            rows.append(MappingProxyType(dict(r)))
    if not isinstance(sections_raw, list):
        v.err(p.seed.screenshot_sections, "必須是陣列")
    else:
        seen = set()
        for i, s in enumerate(sections_raw):
            path = f"{p.seed.screenshot_sections}[{i}]"
            if not (isinstance(s, list) and len(s) == 2 and all(isinstance(x, str) for x in s)):
                v.err(path, "必須是 [章節編號, 標題]")
                continue
            code, title = s
            if not SECTION_CODE_RE.match(code):
                v.err(path, f"章節編號 {code!r} 格式不正確（例如 4 或 4.2）")
            if code in seen:
                v.err(path, f"章節編號 {code} 重複")
            seen.add(code)
            sections.append((code, title))
    return tuple(rows), tuple(sections)


def missing_section_codes(p):
    """screenshots.page_breaks / legacy_zwsp / image_sections 中、種子章節沒有的編號（只記錄警告）。"""
    codes = {c for c, _ in p.seed.sections}
    listed = p.screenshots.page_breaks + p.screenshots.legacy_zwsp + p.screenshots.image_sections
    return sorted({c for c in listed if c not in codes})


MODEL_BLOCKS = (("issue", "IssueRecord"), ("onsite", "OnsiteRecord"), ("system_update", "SystemUpdateRecord"),
                ("true_alarm", "TrueAlarmRecord"), ("alarm_row", "AlarmSummaryRow"))


def model_errors(p):
    """紀錄欄位的 key 必須是對應資料表的欄位（照片列除外）；copy_fields 必須是 Report 的欄位。"""
    from .. import models

    errors = []
    for block, model in MODEL_BLOCKS:
        cols = set(getattr(models, model).__table__.columns.keys())
        for j, f in enumerate(getattr(p.records, block).fields):
            if f.kind != "photo" and f.key not in cols:
                errors.append((f"records.{block}.fields[{j}].key", f"{f.key} 不是 {model} 的欄位"))
    cols = set(models.Report.__table__.columns.keys())
    for j, f in enumerate(p.report.copy_fields):
        if f not in cols or f in ("id", "report_date", "doc_no", "contractor_doc_no", "status"):
            errors.append((f"report.copy_fields[{j}]", f"{f} 不是可複製的日報欄位"))
    return errors

