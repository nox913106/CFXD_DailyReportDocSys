"""文件格式設定檔的文字範本：{欄位} 佔位字，每一類範本只允許固定的欄位名稱。

- 載入時用 string.Formatter().parse 檢查：欄位名稱必須是白名單中的單純名稱，不允許 .屬性、[索引]、!r / !s 轉換，
  也不允許格式中再含佔位字；可以有格式規格（例如 {seq:06d}）。
- 產生時用 str.format(**fields)。使用者輸入的資料只會當作欄位的值傳入，絕不當作範本。
"""

import string

TEXT_FIELDS = frozenset({
    "doc_no", "contractor_doc_no", "issue_purpose", "revision", "date_dot", "author", "approver", "month_label",
    "month_label_upper", "project_title", "document_title", "contractor", "alarm_new", "alarm_known", "alarm_false",
})

WHITELISTS = {
    "seq": frozenset({"seq"}),
    "filename": frozenset({"doc_no", "contractor_doc_no", "revision", "purpose", "date", "seq"}),
    "title": frozenset({"doc_no", "contractor_doc_no"}),
    "text": TEXT_FIELDS,
    "plain": frozenset(),
}


def check(template, allowed):
    """回傳錯誤訊息清單（空清單表示範本可用）。allowed：WHITELISTS 的鍵或欄位名稱集合。"""
    if isinstance(allowed, str):
        allowed = WHITELISTS[allowed]
    if not isinstance(template, str):
        return ["必須是文字"]
    try:
        parts = list(string.Formatter().parse(template))
    except ValueError as e:
        return [f"大括號不成對或格式錯誤（{e}）；文字中的大括號請寫成 {{{{ 或 }}}}"]
    errors = []
    for _, name, spec, conv in parts:
        if name is None:
            continue
        if not name or not name.isidentifier():
            errors.append(f"佔位字 {{{name}}} 不是單純的欄位名稱")
            continue
        if name not in allowed:
            ok = "、".join(sorted(allowed)) if allowed else "（不允許任何佔位字）"
            errors.append(f"不允許的佔位字 {{{name}}}；可用：{ok}")
        if conv is not None:
            errors.append(f"佔位字 {{{name}}} 不允許 !{conv} 轉換")
        if spec and ("{" in spec or "}" in spec):
            errors.append(f"佔位字 {{{name}}} 的格式規格不能再含佔位字")
    return errors


# 試產生用的範例值：型別與實際產生時相同（revision、alarm_* 是整數，其餘是文字）。
# 用來在載入時抓出 {author:d} 這類格式規格錯誤，避免設定檔通過檢查後每次產生 PDF 都失敗。
_TEXT_SAMPLE = {k: "Sample" for k in TEXT_FIELDS}
_TEXT_SAMPLE.update(revision=0, alarm_new=0, alarm_known=0, alarm_false=0)
SAMPLES = {
    "text": _TEXT_SAMPLE,
    "title": {"doc_no": "Sample", "contractor_doc_no": "Sample"},
}


def try_render(template, kind):
    """用範例值試產生一次；回傳錯誤訊息清單。只用在已通過 check() 的範本；沒有範例值的類別不試產生。"""
    sample = SAMPLES.get(kind)
    if sample is None:
        return []
    try:
        template.format(**sample)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        return [f"無法產生文字（佔位字的格式規格不適用：{e}）"]
    return []


def render(template, **fields):
    """依已檢查過的範本產生文字。"""
    return template.format(**fields)
