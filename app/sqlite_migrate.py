"""一次性：舊版（v4，SQLite）資料庫轉入 PostgreSQL（flask migrate-from-sqlite）。

    flask --app wsgi db upgrade
    flask --app wsgi migrate-from-sqlite --source /path/dailyreport.db [--dry-run]

- 目標必須是已升級到最新結構（Alembic head）的全新資料庫：已有日報、帳號、設定、AI 服務等任何資料就拒絕
  （不會覆蓋現有資料）。flask seed 寫入的主檔（檢查項目、截圖章節）會被舊資料取代；install_id 保留。
- 來源以標準函式庫 sqlite3 唯讀開啟；寫入用 SQLAlchemy Core，依外鍵順序逐表複製並保留原本的 id。
- PostgreSQL 比 SQLite 嚴格，轉入時一併清理並逐項列出：NUL 字元、超過 String(n) 長度的字串、超出 int4 的整數、
  型別不符的值、指向不存在資料的外鍵（可空白的改為空白，必填的整筆略過）、重複的唯一值、必填欄位空白。
- 佇列狀態：辨識中 / 產生中的截圖與 AI 建議改回等待中（新服務重新處理）；舊系統未完成的維護工作（備份、還原）取消。
- 全部在同一個交易中完成：每個序號（sequence）重設到目前最大 id 之後、核對筆數，任何一步失敗都不會留下半套資料。
  --dry-run 也實際寫入一次再整個回復，所以 PostgreSQL 的限制都檢查得到。
- 轉入完成後執行 flask seed 的內容（補 install_id、舊角色轉換等，可重複執行）。
"""

import datetime as dt
import json
import logging
import os
import sqlite3
from urllib.parse import quote

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, Integer, Numeric, String, text

from . import db
from .guards import INT4_MAX, INT4_MIN

log = logging.getLogger("dailyreport.sqlite_migrate")

LEGACY_INSTANCE = "/opt/dailyreport/instance"  # v4 固定的資料夾（設定裡以絕對路徑存的舊位置）
LOCK_KEY = 0x52445303  # pg_try_advisory_xact_lock 的鍵：同一個資料庫同時只能有一個轉換（不可與 maint 的鍵相同）
BATCH = 500
SAMPLES = 10  # 每個問題最多列出幾筆的 id

# 問題種類 → 說明（{x} 依問題填入）
ISSUE_TEXT = {
    "encoding": "不是有效的 UTF-8，無法辨識的字元以 � 取代",
    "nul": "含 NUL 字元，已移除",
    "truncate": "超過長度上限 {x} 字，已截斷",
    "int_range": "超出整數範圍，已改為上 / 下限",
    "type": "型別不符（{x}），已改為空白",
    "required_default": "必填欄位是空白，已填入預設值",
    "required_drop": "必填欄位是空白而且沒有預設值，整筆略過",
    "pk_invalid": "主鍵無效（{x}），整筆略過",
    "fk_null": "指向不存在的 {x}，已改為空白",
    "fk_drop": "指向不存在的 {x}（必填），整筆略過",
    "duplicate": "與前面的資料重複（{x} 必須唯一），整筆略過",
}


class ConvertError(RuntimeError):
    pass


def _q(name):
    """PostgreSQL 識別字加引號（"user"、"order" 等保留字）。"""
    return db.engine.dialect.identifier_preparer.quote(name)


class Findings:
    """清理與修正紀錄：(資料表, 欄位, 種類, 補充) → 筆數與前幾筆的 id。"""

    def __init__(self):
        self.items = {}

    def add(self, table, column, kind, row_id, extra=""):
        it = self.items.setdefault((table, column, kind, str(extra)), {"n": 0, "ids": []})
        it["n"] += 1
        if len(it["ids"]) < SAMPLES and row_id is not None:
            it["ids"].append(row_id)

    def lines(self):
        out = []
        for (table, column, kind, extra), it in self.items.items():
            ids = "、".join(str(i) for i in it["ids"]) + ("…" if it["n"] > len(it["ids"]) else "")
            where = f"{table}.{column}" if column else table
            out.append(f"{where}：{ISSUE_TEXT[kind].format(x=extra)} {it['n']} 筆" + (f"（id {ids}）" if ids else ""))
        return out

    def __len__(self):
        return sum(it["n"] for it in self.items.values())


# ---------------------------------------------------------------- 值的轉換


def _parse_datetime(s):
    s = s.strip()
    if not s:
        return None
    v = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if v.tzinfo is not None:  # 本系統一律存不含時區的本地時間
        v = v.astimezone().replace(tzinfo=None)
    return v


def _parse_date(s):
    s = s.strip()
    return dt.date.fromisoformat(s[:10]) if s else None


def _to_int(v):
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")) or not v.is_integer():
            raise ValueError(f"{v} 不是整數")
        return int(v)
    s = str(v).strip()
    if s == "":
        return None
    try:
        return int(s)
    except ValueError:
        f = float(s)
        if not f.is_integer():
            raise ValueError(f"{s} 不是整數") from None
        return int(f)


def _to_bool(v):
    if isinstance(v, (int, float)):
        return bool(v)
    s = str(v).strip().lower()
    if s in ("1", "true", "t", "yes", "y", "on"):
        return True
    if s in ("0", "false", "f", "no", "n", "off", ""):
        return False
    raise ValueError(f"{v!r} 不是布林值")


def _type_name(v):
    return {str: "文字", int: "整數", float: "小數", bytes: "二進位資料"}.get(type(v), type(v).__name__)


def coerce(col, v, findings, table, row_id):
    """把 SQLite 讀到的值轉成目標欄位的型別並清理；無法轉換時回傳 None 並記錄。"""
    if v is None:
        return None
    t = col.type
    if isinstance(v, bytes):  # 文字一律以 bytes 讀出，自行解碼（無效的 UTF-8 不會讓整個轉換失敗）
        try:
            v = v.decode("utf-8")
        except UnicodeDecodeError:
            v = v.decode("utf-8", "replace")
            findings.add(table, col.name, "encoding", row_id)
    try:
        if isinstance(t, Boolean):
            return _to_bool(v)
        if isinstance(t, Integer):
            n = _to_int(v)
            if n is not None and not isinstance(t, BigInteger) and not INT4_MIN <= n <= INT4_MAX:
                if col.primary_key or col.foreign_keys:
                    raise ValueError(f"{n} 超出範圍")
                findings.add(table, col.name, "int_range", row_id)
                n = max(INT4_MIN, min(INT4_MAX, n))
            return n
        if isinstance(t, (Float, Numeric)):
            return float(v) if not isinstance(v, str) or v.strip() else None
        if isinstance(t, DateTime):
            if isinstance(v, (int, float)):
                raise ValueError(f"{_type_name(v)} {v}")
            return _parse_datetime(v)
        if isinstance(t, Date):
            if isinstance(v, (int, float)):
                raise ValueError(f"{_type_name(v)} {v}")
            return _parse_date(v)
        if isinstance(t, String):  # 含 Text
            if not isinstance(v, str):
                v = str(v)
            if "\x00" in v:
                v = v.replace("\x00", "")
                findings.add(table, col.name, "nul", row_id)
            if t.length and len(v) > t.length:
                findings.add(table, col.name, "truncate", row_id, t.length)
                v = v[:t.length]
            return v
    except (ValueError, TypeError, OverflowError):
        if col.primary_key:
            raise ValueError(f"{_type_name(v)} {v!r:.40}") from None
        findings.add(table, col.name, "type", row_id, f"{_type_name(v)} {v!r:.40}")
        return None
    return v


def _default(col):
    """必填欄位是空白時用的預設值（模型的 Python 預設值）；沒有預設值回傳 (False, None)。"""
    d = col.default
    if d is None or getattr(d, "is_sequence", False):
        return False, None
    if d.is_callable:
        return True, d.arg(None)
    if d.is_scalar:
        return True, d.arg
    return False, None


# ---------------------------------------------------------------- 來源


def ro_uri(path):
    """唯讀開啟 SQLite 檔的 URI。v4 的資料庫與備份是 WAL 模式，只用 mode=ro 開啟也會在同一個資料夾建立 -wal / -shm
    （備份資料夾不能因為還原或轉換而多出檔案）；旁邊沒有 -wal 檔時全部資料都在主檔，加 immutable=1 不建立任何檔案。
    有 -wal 檔（還有沒寫回主檔的變更）時不能用 immutable，否則讀不到那些變更。"""
    p = os.path.abspath(path)
    return f"file:{quote(p)}?mode=ro" + ("" if os.path.exists(p + "-wal") else "&immutable=1")


def open_source(path):
    if not os.path.isfile(path):
        raise ConvertError(f"找不到來源檔案 {path}")
    try:
        con = sqlite3.connect(ro_uri(path), uri=True)
        con.text_factory = bytes
        ok = con.execute("PRAGMA quick_check").fetchone()[0]
    except sqlite3.DatabaseError as e:
        raise ConvertError(f"無法以 SQLite 開啟 {path}：{e}") from None
    if isinstance(ok, bytes):
        ok = ok.decode("utf-8", "replace")
    if ok != "ok":
        con.close()
        raise ConvertError(f"來源資料庫檢查失敗（PRAGMA quick_check：{ok}），請先修復或改用較早的備份。")
    return con


def source_tables(con):
    rows = con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall()
    names = sorted(r[0].decode() if isinstance(r[0], bytes) else r[0] for r in rows)
    cols = {}
    for n in names:
        info = con.execute(f'PRAGMA table_info("{n}")').fetchall()
        cols[n] = [(r[1].decode() if isinstance(r[1], bytes) else r[1]) for r in info]
    return cols


def _read_rows(con, table, columns):
    sel = ", ".join(f'"{c}"' for c in columns)
    try:
        cur = con.execute(f'SELECT {sel} FROM "{table}" ORDER BY rowid')
    except sqlite3.OperationalError:  # WITHOUT ROWID 資料表
        cur = con.execute(f'SELECT {sel} FROM "{table}"')
    while True:
        rows = cur.fetchmany(BATCH)
        if not rows:
            return
        yield from rows


# ---------------------------------------------------------------- 佇列狀態


def _now():
    return dt.datetime.now()


QUEUE_RESETS = {
    # 資料表: (欄位, {舊狀態: 新狀態}, 其他要一併設定的欄位, 說明)
    "report_image": ("ocr_status", {"running": "pending"}, {"ocr_started_at": None},
                     "截圖辨識中 → 等待辨識（新的 OCR 服務重新處理）"),
    "check_report": ("ai_status", {"running": "pending"}, {"ai_started_at": None},
                     "AI 建議產生中 → 等待產生（新的 AI 服務重新處理）"),
    "maint_job": ("status", {"pending": "error", "running": "error"},
                  {"message": "SQLite 轉入 PostgreSQL 時取消（舊系統尚未完成的工作）", "finished_at": _now},
                  "舊系統未完成的維護工作（備份、還原）→ 取消"),
}


def _remap_legacy_paths(conn, echo):
    """v4 的 AI 設定頁儲存時，會把畫面上預先填好的預設值 <instance>/check_reports 以絕對路徑寫入 check_md_dir。
    轉換後舊資料夾已搬走（服務帳號也不能重建它），沿用舊值會讓每次送審、核准的檢查結果.md 匯出都失敗：
    舊 instance 底下的位置改成目前 instance 底下的相同位置。其他位置（例如 NAS）與空白（不匯出）不變。"""
    from flask import current_app

    raw = conn.execute(text("SELECT value FROM app_setting WHERE key = 'check_md_dir'")).scalar()
    try:
        old = json.loads(raw) if raw else None
    except ValueError:
        return None
    if not isinstance(old, str) or not old:
        return None
    p = os.path.normpath(old)
    if p != LEGACY_INSTANCE and not p.startswith(LEGACY_INSTANCE + "/"):
        return None
    new = current_app.instance_path.rstrip("/") + p[len(LEGACY_INSTANCE):]
    conn.execute(text("UPDATE app_setting SET value = :v WHERE key = 'check_md_dir'"),
                 {"v": json.dumps(new, ensure_ascii=False)})
    echo(f"設定 check_md_dir（檢查結果.md 匯出位置）：{old} → {new}")
    return new


# flask seed 寫入的主檔：轉入時以舊資料取代（app_setting 另外只允許 install_id、profile_id 與 migr_* 一次性轉換的紀錄；
# profile_id 隨 app_setting 清空，轉入後的 flask seed 重新記錄）
SEEDED_TABLES = {"checklist_item", "screenshot_section"}


def _reset_queue(table, row, counts):
    spec = QUEUE_RESETS.get(table)
    if not spec:
        return
    col, mapping, extra, _ = spec
    if row.get(col) in mapping:
        counts[(table, row[col])] = counts.get((table, row[col]), 0) + 1
        row[col] = mapping[row[col]]
        for k, v in extra.items():
            # 只設定來源有的欄位：同一批寫入的每一筆欄位必須相同（舊版結構可能沒有 ocr_started_at 等欄位）
            if k in row:
                row[k] = v() if callable(v) else v


# ---------------------------------------------------------------- 轉換


def _unique_sets(table):
    sets = [tuple(c.name for c in table.primary_key.columns)]
    for cons in table.constraints:
        if cons.__class__.__name__ == "UniqueConstraint":
            sets.append(tuple(c.name for c in cons.columns))
    for ix in table.indexes:
        if ix.unique:
            sets.append(tuple(c.name for c in ix.columns))
    return list(dict.fromkeys(sets))


def _referenced_columns(metadata):
    """被其他資料表外鍵參照的 (資料表, 欄位)：轉入時記下已轉入的值，用來檢查外鍵。"""
    refs = set()
    for t in metadata.tables.values():
        for fk in t.foreign_keys:
            refs.add((fk.column.table.name, fk.column.name))
    return refs


def _copy_table(conn, con, table, src_cols, findings, kept, refs, queue_counts):
    name = table.name
    cols = [c for c in table.columns if c.name in src_cols]
    pk = list(table.primary_key.columns)
    pk_name = pk[0].name if len(pk) == 1 else None
    uniques = [(u, set()) for u in _unique_sets(table)]
    my_refs = [c for (tn, c) in refs if tn == name]
    for c in my_refs:
        kept.setdefault((name, c), set())
    n_src = n_in = 0
    batch = []
    for raw in _read_rows(con, name, [c.name for c in cols]):
        n_src += 1
        rid = raw[[c.name for c in cols].index(pk_name)] if pk_name in src_cols else None
        if isinstance(rid, bytes):
            rid = rid.decode("utf-8", "replace")
        row = {}
        drop = False
        for c, v in zip(cols, raw):
            try:
                row[c.name] = coerce(c, v, findings, name, rid)
            except (ValueError, TypeError, OverflowError) as e:  # 主鍵無效
                findings.add(name, c.name, "pk_invalid", rid, str(e)[:60])
                drop = True
                break
        if drop:
            continue
        if any(row.get(c.name) is None for c in pk if c.name in row):
            findings.add(name, pk[0].name, "pk_invalid", rid, "空白")
            continue
        _reset_queue(name, row, queue_counts)
        # 必填欄位空白：填預設值，沒有預設值就略過整筆
        for c in cols:
            if row.get(c.name) is None and not c.nullable and not c.primary_key:
                ok, val = _default(c)
                if ok:
                    row[c.name] = val
                    findings.add(name, c.name, "required_default", rid)
                else:
                    findings.add(name, c.name, "required_drop", rid)
                    drop = True
                    break
        if drop:
            continue
        # 外鍵：指向的資料必須已轉入
        for c in cols:
            v = row.get(c.name)
            if v is None:
                continue
            for fk in c.foreign_keys:
                ref = (fk.column.table.name, fk.column.name)
                if v in kept.get(ref, ()):
                    continue
                label = ref[0]
                if c.nullable:
                    row[c.name] = None
                    findings.add(name, c.name, "fk_null", rid, label)
                else:
                    findings.add(name, c.name, "fk_drop", rid, label)
                    drop = True
                break
            if drop:
                break
        if drop:
            continue
        # 唯一值：重複的（例如截斷後變成相同）略過，保留先出現的那筆
        keys = []
        for ucols, seen in uniques:
            k = tuple(row.get(x) for x in ucols)
            if any(x is None for x in k):
                continue  # PostgreSQL：含 NULL 的值不算重複
            if k in seen:
                findings.add(name, None, "duplicate", rid, "、".join(ucols))
                drop = True
                break
            keys.append((seen, k))
        if drop:
            continue
        for seen, k in keys:
            seen.add(k)
        for c in my_refs:
            if row.get(c) is not None:
                kept[(name, c)].add(row[c])
        batch.append(row)
        n_in += 1
        if len(batch) >= BATCH:
            conn.execute(table.insert(), batch)
            batch = []
    if batch:
        conn.execute(table.insert(), batch)
    return n_src, n_in


def _reset_sequences(conn):
    """目前 schema 每個欄位擁有的序號都設到 max(id) + 1。回傳 [(序號, 下一個值)]。"""
    rows = conn.execute(text(
        "SELECT format('%I.%I', sn.nspname, s.relname), format('%I', t.relname), format('%I', a.attname) "
        "FROM pg_class s JOIN pg_namespace sn ON sn.oid = s.relnamespace "
        "JOIN pg_depend d ON d.objid = s.oid AND d.classid = 'pg_class'::regclass AND d.deptype IN ('a', 'i') "
        "JOIN pg_class t ON t.oid = d.refobjid "
        "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid "
        "WHERE s.relkind = 'S' AND sn.nspname = current_schema() ORDER BY 1")).all()
    out = []
    for seq, tbl, col in rows:
        nxt = conn.execute(text(f"SELECT COALESCE(MAX({col}), 0) + 1 FROM {tbl}")).scalar()
        conn.execute(text("SELECT setval(CAST(:s AS regclass), :n, false)"), {"s": seq, "n": nxt})
        out.append((seq, nxt))
    return out


def convert(source, dry_run=False, echo=print, conn=None):
    """執行轉換；回傳 {"tables": {資料表: (來源筆數, 轉入筆數)}, "findings": [...], "sequences": n, "dry_run": bool}。
    失敗時丟出 ConvertError（目標資料庫不會有任何變更）。

    conn：呼叫端提供、已在交易中的連線（還原舊版 SQLite 備份時用：清空結構、升級、轉入在同一個交易）。
    這時轉換在該交易中進行，不 commit、不執行 flask seed（由呼叫端處理），dry_run 不適用。"""
    from . import models  # noqa: F401  確保所有資料表都已註冊到 metadata

    con = open_source(source)
    try:
        src = source_tables(con)
        if "report" not in src or "user" not in src:
            raise ConvertError(f"{source} 不是日報系統的資料庫（沒有 report / user 資料表）。")
        if conn is not None:
            return _convert(conn, con, src, source, False, echo)
        with db.engine.connect() as c:
            trans = c.begin()
            try:
                result = _convert(c, con, src, source, dry_run, echo)
                if dry_run:
                    trans.rollback()
                    echo("只檢查，未寫入（目標資料庫沒有任何變更）。")
                    return result
                trans.commit()
            except BaseException:
                if trans.is_active:
                    trans.rollback()
                raise
    finally:
        con.close()

    # 轉入後補 flask seed 的內容（install_id、舊角色轉換、未上線補設）；可重複執行
    from .seed import run_seed

    done = run_seed()
    result["seed"] = done
    echo("已轉入。" + ("另外完成：" + "、".join(done) if done else ""))
    log.warning("SQLite 轉入 PostgreSQL 完成：%s，清理 %d 項", source, len(result["findings"]))
    return result


def _convert(conn, con, src, source, dry_run, echo):
    """在 conn 的交易中轉入（不 commit / rollback）。"""
    from .dbcheck import current_revision, head_revision

    md = db.metadata
    tables = [t for t in md.sorted_tables if t.name != "alembic_version"]
    copy = [t for t in tables if t.name in src]
    findings, queue_counts, kept = Findings(), {}, {}
    refs = _referenced_columns(md)
    result = {"tables": {}, "dry_run": dry_run}
    if not conn.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY}).scalar():
        raise ConvertError("另一個轉換正在執行，請稍後再試。")
    cur, head = current_revision(conn), head_revision()
    if cur != head:
        raise ConvertError(f"目標資料庫結構版本 {cur or '（尚未初始化）'} 不是最新的 {head}："
                           "請先執行 flask --app wsgi db upgrade。")
    n_reports = conn.execute(text("SELECT count(*) FROM report")).scalar()
    if n_reports:
        raise ConvertError(f"目標資料庫已有 {n_reports} 份日報：轉換只能在全新的資料庫執行，"
                           "不會覆蓋現有資料（已轉換過就不需要再執行）。")
    # 轉換會清空來源也有的資料表：目標只能有 flask db upgrade / flask seed 寫入的內容，
    # 不能有人已經建立的帳號、設定或 AI 服務（例如先執行了 rallydrs install 並在網頁設定過）
    existing = []
    for t in tables:
        if t.name in SEEDED_TABLES or t.name == "storage_sample":  # storage_sample：維護服務每天寫入的取樣，不是人建立的資料
            continue
        q = f"SELECT count(*) FROM {_q(t.name)}"
        if t.name == "app_setting":
            q += " WHERE key NOT IN ('install_id', 'profile_id') AND key NOT LIKE 'migr\\_%' AND key NOT LIKE 'selfreport\\_%'"
        n = conn.execute(text(q)).scalar()
        if n:
            existing.append(f"{t.name} {n} 筆")
    if existing:
        raise ConvertError("目標資料庫已有資料（" + "、".join(existing) + "）：轉換會清空這些資料表，"
                           "只能在剛執行 flask db upgrade（與 flask seed）的全新資料庫執行，不會覆蓋現有資料。"
                           "請改用新的空資料庫，或確認這些資料不需要保留後由主機管理員清除再執行。")
    dbname = conn.execute(text("SELECT current_database()")).scalar()
    size = os.path.getsize(source)
    echo(f"SQLite → PostgreSQL 轉換{'（只檢查，不寫入）' if dry_run else ''}")
    echo(f"來源：{source}（{size / 1e6:.1f} MB）")
    echo(f"目標：資料庫 {dbname}（結構版本 {head}）")
    extra_tables = sorted(set(src) - {t.name for t in tables} - {"alembic_version"})
    if extra_tables:
        echo("來源有、新版沒有的資料表（略過）：" + "、".join(extra_tables))

    install_id = conn.execute(text("SELECT value FROM app_setting WHERE key = 'install_id'")).scalar()
    if copy:
        conn.execute(text("TRUNCATE " + ", ".join(_q(t.name) for t in copy) + " RESTART IDENTITY CASCADE"))
    # 來源沒有的資料表保留目標原有的資料，外鍵檢查以目標的資料為準
    for tn, cn in refs:
        if tn not in src:
            kept[(tn, cn)] = set(conn.execute(text(f"SELECT {_q(cn)} FROM {_q(tn)}")).scalars())

    skipped_cols = []
    for t in copy:
        sc = set(src[t.name])
        missing = [c.name for c in t.columns if c.name not in sc and not c.nullable and not c.primary_key
                   and c.default is None and c.server_default is None]
        if missing:
            raise ConvertError(f"來源的 {t.name} 缺少必填欄位 {'、'.join(missing)}，無法轉換。")
        gone = [c for c in src[t.name] if c not in t.columns]
        if gone:
            skipped_cols.append(f"{t.name}（{'、'.join(gone)}）")
        result["tables"][t.name] = _copy_table(conn, con, t, sc, findings, kept, refs, queue_counts)
    if skipped_cols:
        echo("來源有、新版沒有的欄位（略過）：" + "；".join(skipped_cols))

    kept_id = 0
    if install_id is not None:  # 轉入前 flask seed 產生的識別碼：舊資料沒有就沿用
        kept_id = conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES ('install_id', :v, LOCALTIMESTAMP) "
            "ON CONFLICT (key) DO NOTHING"), {"v": install_id}).rowcount
    if "app_setting" in src:
        result["check_md_dir"] = _remap_legacy_paths(conn, echo)
    seqs = _reset_sequences(conn)

    # 筆數核對
    bad = []
    for t in copy:
        got = conn.execute(text(f"SELECT count(*) FROM {_q(t.name)}")).scalar()
        expect = result["tables"][t.name][1] + (kept_id if t.name == "app_setting" else 0)
        if got != expect:
            bad.append(f"{t.name}：預期 {expect} 筆，實際 {got} 筆")
    if bad:
        raise ConvertError("筆數核對不符，已全部取消：" + "；".join(bad))
    # 舊系統的登入工作階段不沿用：轉入後所有人重新登入
    from .security import wipe_after_restore

    wiped = wipe_after_restore(conn)
    # v4 的最後一次健康檢查（SQLite、dailyreport 服務、/opt/dailyreport）不代表新系統：清掉，維護服務下一輪立即重新檢查，
    # 頁首不會顯示轉換前的結果
    conn.execute(text("DELETE FROM app_setting WHERE key = 'health_last'"))

    width = max(len(n) for n in result["tables"]) if result["tables"] else 8
    echo(f"{'資料表'.ljust(width - 3)}  {'來源':>6}  {'轉入':>6}  {'略過':>6}")
    for n, (a, b) in result["tables"].items():
        echo(f"{n.ljust(width)}  {a:>8}  {b:>8}  {a - b:>8}")
    lines = findings.lines()
    echo(f"清理與修正：{len(findings)} 項" + ("" if lines else "（沒有需要清理的資料）"))
    for ln in lines:
        echo("  " + ln)
    if queue_counts:
        echo("佇列狀態：")
        for (tn, old), n in queue_counts.items():
            echo(f"  {tn}（{old}）：{QUEUE_RESETS[tn][3]} {n} 筆")
    running = conn.execute(text("SELECT count(*) FROM delivery WHERE state = 'running'")).scalar()
    if running:
        echo(f"  delivery：發送流程執行中 {running} 筆，維護服務啟動時會改為中止，可在畫面上重試")
    echo(f"序號已重設：{len(seqs)} 個；筆數核對一致。")
    if wiped:
        echo(f"已清除舊系統登入中的工作階段 {wiped} 筆（轉入後所有人需重新登入）。")
    result.update(findings=lines, sequences=len(seqs), queue=queue_counts)
    return result
