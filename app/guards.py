"""寫入資料庫前的安全網（PostgreSQL 比 SQLite 嚴格）。

- 字串超過欄位長度 String(n)：SQLite 照存，PostgreSQL 會整筆寫入失敗（500）。這裡截斷到 n 個字並記錄警告。
- NUL 字元（\\x00）：PostgreSQL 的文字欄位不能存，Excel 匯入或貼上的內容偶爾會帶到，一律移除。
- Integer 欄位超過 int4 範圍：截到上下限並記錄警告（表單的數字欄位另外有檢查，這裡是最後一道防線）。

只處理 ORM 寫入（session.add / 物件屬性）；query.update() 與原生 SQL 不經過這裡。
"""

import logging

from sqlalchemy import BigInteger, Integer, String, event
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

INT4_MIN, INT4_MAX = -(2 ** 31), 2 ** 31 - 1

_installed = False
_rules = {}  # mapper -> 欄位規則


def _column_rules(mapper):
    """(屬性名稱, 欄位名稱, 字串長度或 None, 是否 int4)；每個 mapper 只算一次。"""
    cached = _rules.get(mapper)
    if cached is not None:
        return cached
    rules = []
    for prop in mapper.column_attrs:
        if len(prop.columns) != 1:
            continue
        col = prop.columns[0]
        t = col.type
        if isinstance(t, String):  # Text 也是 String 的子類別（length 為 None）
            rules.append((prop.key, col.name, t.length, False))
        elif isinstance(t, Integer) and not isinstance(t, BigInteger) and not col.primary_key and not col.foreign_keys:
            rules.append((prop.key, col.name, None, True))
    _rules[mapper] = rules
    return rules


def clean(obj):
    """就地修正一個 ORM 物件已載入的值；回傳修正的欄位名稱清單。"""
    from sqlalchemy import inspect

    state = inspect(obj)
    loaded = state.dict
    fixed = []
    for key, colname, length, is_int in _column_rules(state.mapper):
        if key not in loaded:
            continue
        v = loaded[key]
        if is_int:
            if isinstance(v, int) and not isinstance(v, bool) and not INT4_MIN <= v <= INT4_MAX:
                nv = max(INT4_MIN, min(INT4_MAX, v))
                log.warning("%s.%s 數值 %s 超出範圍，已改為 %s", state.mapper.local_table.name, colname, v, nv)
                setattr(obj, key, nv)
                fixed.append(colname)
            continue
        if not isinstance(v, str):
            continue
        nv = v.replace("\x00", "") if "\x00" in v else v
        if length and len(nv) > length:
            log.warning("%s.%s 長度 %d 超過上限 %d，已截斷（%s）", state.mapper.local_table.name, colname,
                        len(nv), length, state.identity or "新資料")
            nv = nv[:length]
        if nv != v:
            setattr(obj, key, nv)
            fixed.append(colname)
    return fixed


def _before_flush(session, _ctx, _instances):
    for obj in list(session.new) + list(session.dirty):
        try:
            clean(obj)
        except Exception:  # noqa: BLE001  安全網本身不能讓寫入失敗
            log.exception("寫入前檢查失敗：%r", obj)


def install(_db=None):
    global _installed
    if _installed:
        return
    event.listen(Session, "before_flush", _before_flush)
    _installed = True
