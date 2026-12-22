"""截圖報告最後的文字總結（文件格式設定檔 screenshots.summary；沒有設定的格式沒有這一節）。

日報只存每個項目的條列文字：{"群組 / 項目": "第一行\n第二行"}。標題與順序一律以設定檔為準，
設定檔裡已經沒有的 key 不顯示、不印出。"""

import hashlib
import re

from .profile import current

FIELD_MAX = 4000  # 每個項目的字數上限
# 從 Word / PDF 貼上時常帶著原本的項目符號
_BULLET = re.compile(r"^\s*(?:[•·●○◦‧・]|[oо](?=\s))\s*")


def spec():
    return current().screenshots.summary


def clean(text):
    lines = (_BULLET.sub("", line).strip() for line in str(text or "").splitlines())
    return "\n".join(line for line in lines if line)[:FIELD_MAX].rstrip()


def values(report):
    """{key: 文字}：只含設定檔有的項目、且有內容的。"""
    s = spec()
    if s is None:
        return {}
    stored = report.screenshot_summary or {}
    return {key: stored[key] for key, _, _ in s.keys() if stored.get(key)}


def field_id(key):
    """表單欄位名稱跟著項目走（不是順序）：設定檔調整項目後，舊頁面或暫存的草稿不會填到別的項目。"""
    return "summary-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def from_form(form, stored):
    """表單 → 要存的 dict（沒有送出的項目與設定檔已移除的 key 保留原值）。
    表單裡有設定檔已經沒有的欄位（開著舊頁面）時回傳 None，不能默默丟掉使用者打的字。"""
    known = {field_id(key): key for key, _, _ in spec().keys()}
    posted = [name for name in form if name.startswith("summary-")]
    if not posted or any(name not in known for name in posted):
        return None
    out = dict(stored or {})
    for name in posted:
        if cleaned := clean(form[name]):
            out[known[name]] = cleaned
        else:
            out.pop(known[name], None)
    return out


def missing(report):
    s = spec()
    if s is None:
        return []
    filled = values(report)
    return [key for key, _, _ in s.keys() if key not in filled]


def chapter_number(codes):
    """Summary 的章節編號：截圖章節最大的大章節 + 1。"""
    return max((int(c.split(".")[0]) for c in codes), default=0) + 1


def outline(report, codes):
    """PDF 用：(章節編號, 標題, [(群組編號, 群組, [(項目編號, 項目, [行])])])。
    整節沒有任何內容時回傳 None（匯入的舊日報沒有 Summary，不印空章節）。"""
    s, filled = spec(), values(report)
    if s is None or not filled:
        return None
    n = chapter_number(codes)
    groups = []
    for gi, g in enumerate(s.groups, 1):
        items = [(f"{n}.{gi}.{ii}", item, filled.get(f"{g.title} / {item}", "").splitlines())
                 for ii, item in enumerate(g.items, 1)]
        groups.append((f"{n}.{gi}", g.title, items))
    return (str(n), s.title, groups)
