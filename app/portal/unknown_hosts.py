"""入口端：未知子網域的連線紀錄（nginx 寫入 /var/log/rallydrs/unknown-host.log，維護服務讀入稽核紀錄）。

萬用 DNS（*.<網域>）讓打錯的專案代號（xxx.<網域>）也連到這台主機。nginx 的萬用 server（*.<網域>）完成 HTTPS 後
一律轉到入口的 /login（/admin 開頭轉到 /admin），並以 JSON 一行一筆寫入記錄檔（主機 render_host_nginx 的
log_format rallydrs_unknown）。這些連線不屬於任何專案：入口的維護服務每輪讀新增的部分，以「疑似異常連線」
寫入入口的稽核紀錄（與專案相同的節流，app/access_gate.py）。

- 記錄檔：DR_UNKNOWN_HOST_LOG（預設 /var/log/rallydrs/unknown-host.log，root:rallydrs_portal 0640，logrotate 每天輪替）
- 讀到哪裡記在系統設定 unknown_host_log = {"ino", "off", "old_ino", "old_off"}；檔案輪替（inode 改變）後，
  先把 <檔名>.1 剩下的部分讀完（可以跨好幾輪，不會因為一輪的上限而丟掉），再讀新檔；檔案變小（被清空）時從頭讀
- 每輪最多 1 MB、5000 行；同一個來源在這一輪的多行合併成一次記錄（一個交易），大量連線也跟得上
- nginx 的 escape=json 不轉換 0x80 以上的位元組：不是 UTF-8 的位元組換成 U+FFFD；超過 64 KB 的行（nginx 不會寫出）
  與不是 JSON 的行只取開頭的來源與主機記錄；連來源與主機都讀不到的行略過
- 主機名稱不在 <網域> 之下的略過；登記的專案主機名稱略過（專案的 nginx 設定還沒更新時 HTTP 會落到萬用 server，
  那是專案自己的使用者，不是未知子網域）；主機 doctor 的檢查（本機 + X-Rallydrs-Doctor: 1）略過
"""

import json
import logging
import os
import re
from datetime import datetime, timedelta

from flask import current_app

from .. import access_gate, db, naming, security, sysconf

log = logging.getLogger("dailyreport.portal")

DEFAULT_PATH = "/var/log/rallydrs/unknown-host.log"
STATE_KEY = "unknown_host_log"
MAX_BYTES = 1024 * 1024
MAX_LINES = 5000
MAX_LINE = 64 * 1024
_HEAD_RE = re.compile(rb'"ip"\s*:\s*"([^"\\]{1,64})"\s*,\s*"host"\s*:\s*"([^"\\]{0,253})"')
_METHOD_RE = re.compile(rb'"m"\s*:\s*"([A-Za-z]{1,16})"')
LAG_WARN = 10 * 1024 * 1024


def log_path():
    return current_app.config.get("DR_UNKNOWN_HOST_LOG") or DEFAULT_PATH


def domain():
    """入口的網域（小寫）：DR_PORTAL_DOMAIN，沒有時取入口網址的主機名稱。"""
    from urllib.parse import urlsplit

    d = (current_app.config.get("DR_PORTAL_DOMAIN") or "").strip().strip("/").lower()
    return d or (urlsplit(naming.portal_url()).hostname or "").lower()


def _state():
    """(ino, off, old_ino, old_off)。"""
    st = sysconf.get(STATE_KEY)
    if not isinstance(st, dict):
        return None, 0, None, 0
    try:
        return st.get("ino"), max(0, int(st.get("off") or 0)), st.get("old_ino"), max(0, int(st.get("old_off") or 0))
    except (TypeError, ValueError):
        return None, 0, None, 0


def _when(text, now):
    """nginx 的 $time_iso8601（含時區）→ 本機時間；無法解析時用 now。"""
    try:
        t = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return now
    if t.tzinfo is not None:
        t = t.astimezone().replace(tzinfo=None)
    return t if abs(t - now) < timedelta(days=2) else now


def _detail(d, host, note=""):
    uri = access_gate.clean(str(d.get("uri") or ""), 4096)
    path, _, query = uri.partition("?")
    ip = access_gate.clean(str(d.get("ip") or "?"), 64)
    ua = access_gate.clean(str(d.get("ua") or ""), 120) or "—"
    method = access_gate.clean(str(d.get("m") or "?"), 16)
    text = (f"{access_gate.LABELS[access_gate.SUSPICIOUS]}：未知子網域 {host}{note}；{method} "
            f"{access_gate.clean_path(path) or '?'}{'（含查詢字串）' if query else ''}；來源 {ip}{access_gate.self_note(ip)}；瀏覽器 {ua}；來自 —；"
            f"主機 {host}")
    what = f"{method} {host}{access_gate.clean_path(path)}"[:120]
    return ip, text[:500], what


def _parse(line):
    """一行 → (dict, 備註)；JSON 讀不出來時只取開頭的來源與主機。都讀不到時 (None, "")。"""
    if len(line) <= MAX_LINE:
        try:
            d = json.loads(line.decode("utf-8", errors="replace"))
            if isinstance(d, dict):
                return d, ""
        except ValueError:
            pass
    head = line[:4096]
    m = _HEAD_RE.search(head)
    if m is None:
        return None, ""
    meth = _METHOD_RE.search(head)
    d = {"ip": m.group(1).decode("utf-8", "replace"), "host": m.group(2).decode("utf-8", "replace"),
         "m": meth.group(1).decode("ascii") if meth else "?", "uri": "", "ua": ""}
    return d, "（紀錄過長或格式不正確，只記來源與主機）"


def _handle(line, ctx):
    """一行 → 是否記錄（合併到 ctx["agg"]，這一輪結束時一個來源寫一次）。"""
    d, note = _parse(line)
    if d is None:
        return False
    host = access_gate.clean(str(d.get("host") or ""), 253).lower().rstrip(".")
    if not ctx["dom"] or not host.endswith("." + ctx["dom"]) or host in ctx["projects"]:
        return False
    if "*" in host or not str(d.get("m") or "").strip():
        # 沒有收到 HTTP 請求（只完成 TLS 交握就關閉、或請求行無法解析）：nginx 自己回 400，$host 是 server_name 字面
        # 「*.<網域>」。沒有讀到任何網址，與其他 nginx 層的拒絕一樣只留在 nginx 的紀錄（例如憑證監控只做交握）。
        return False
    ip = str(d.get("ip") or "")
    if security.is_loopback(ip) and str(d.get("probe") or "") == "1":
        return False
    ip, text, what = _detail(d, host, note)
    key = access_gate.source_key(ip)
    hit = ctx["agg"].get(key)
    if hit is None:
        ctx["agg"][key] = {"ip": ip, "detail": text, "now": _when(d.get("t"), ctx["now"]), "count": 1, "what": [what]}
    else:
        hit["count"] += 1
        if what not in hit["what"] and len(hit["what"]) < access_gate.SAMPLE_ITEMS:
            hit["what"].append(what)
    return True


def _read(path, off, budget, ctx):
    """從 off 讀完整的行（最多 budget = [位元組, 行數]）；回傳 (新位移, 處理筆數)。"""
    n = 0
    with open(path, "rb") as fh:
        fh.seek(off)
        chunk = fh.read(budget[0])
    if not chunk:
        return off, 0
    end = chunk.rfind(b"\n")
    if end < 0:  # 沒有完整的一行：還在寫入；一整塊都沒有換行（異常的超長行）時跳過
        return (off + len(chunk), 0) if len(chunk) >= MAX_BYTES else (off, 0)
    used = 0
    for line in chunk[:end + 1].split(b"\n")[:-1]:
        if budget[1] <= 0:
            break
        used += len(line) + 1
        budget[1] -= 1
        if line.strip() and _handle(line.strip(), ctx):
            n += 1
    budget[0] -= used
    return off + used, n


def _drain_old(path, ino, off, budget, ctx):
    """輪替前的檔案（<檔名>.1）剩下的部分：回傳 (還沒讀完時的 ino 或 None, 位移, 處理筆數)。"""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        st = None
    if st is None or st.st_ino != ino:
        log.warning("未知子網域紀錄：輪替前的檔案 %s 已不在（又輪替了一次？），剩下的部分沒有讀入", path)
        return None, 0, 0
    new_off, n = _read(path, off, budget, ctx)
    rest = st.st_size - new_off
    if rest <= 0 or (new_off == off and rest < MAX_BYTES and budget[0] > 0 and budget[1] > 0):
        return None, 0, n  # 讀完（結尾不完整的一行不會再寫入）
    return ino, new_off, n


def _project_hosts():
    from . import registry

    try:
        return {p.host.lower() for p in registry.projects() if p.host}
    except Exception:  # noqa: BLE001
        return set()


def _flush(ctx):
    for hit in ctx["agg"].values():
        access_gate.record(access_gate.SUSPICIOUS, hit["ip"], hit["detail"], now=hit["now"], what=hit["what"],
                           count=hit["count"])
    ctx["agg"] = {}


def ingest(now=None):
    """維護服務每輪：讀入新增的紀錄。回傳處理行數。記錄檔不存在不是錯誤。"""
    now = now or datetime.now()
    path = log_path()
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return 0
    except OSError as e:
        log.warning("無法讀取未知子網域紀錄 %s：%s", path, e)
        return 0
    ino, off, old_ino, old_off = _state()
    if ino is not None and ino != st.st_ino:  # 輪替了：舊檔（.1）從上次讀到的地方繼續，新檔從頭
        if old_ino is not None:
            log.warning("未知子網域紀錄在讀完前又輪替了一次，較舊的檔案剩下的部分沒有讀入")
        old_ino, old_off = ino, off
        off = 0
    ctx = {"dom": domain(), "projects": _project_hosts(), "now": now, "agg": {}}
    budget = [MAX_BYTES, MAX_LINES]
    n = 0
    try:
        if old_ino is not None:
            old_ino, old_off, n = _drain_old(path + ".1", old_ino, old_off, budget, ctx)
        if st.st_size < off:
            off = 0
        if old_ino is None and budget[0] > 0 and budget[1] > 0:
            off, m = _read(path, off, budget, ctx)
            n += m
    except OSError as e:
        log.warning("無法讀取未知子網域紀錄 %s：%s", path, e)
    _flush(ctx)
    sysconf.put(STATE_KEY, {"ino": st.st_ino, "off": off, "old_ino": old_ino, "old_off": old_off})
    db.session.commit()
    return n




def health(out, group):
    """入口健康檢查「未知子網域紀錄」：記錄檔存在但讀不到，或落後超過 10 MB 時注意。"""
    from ..doctor import _item

    path = log_path()
    fix = "sudo rallydrs host-setup"
    try:
        st = os.stat(path)
    except FileNotFoundError:
        _item(out, group, "未知子網域紀錄", "ok", f"{path} 尚未建立（還沒有任何未知子網域的連線，或主機尚未更新）")
        return
    except OSError as e:
        _item(out, group, "未知子網域紀錄", "warn", f"{path} 無法讀取：{e.strerror or e}", fix)
        return
    if not os.access(path, os.R_OK):
        _item(out, group, "未知子網域紀錄", "warn", f"{path} 無法讀取（權限）", fix)
        return
    ino, off, old_ino, old_off = _state()
    lag = st.st_size - (off if ino == st.st_ino else 0)
    if old_ino is not None or (ino is not None and ino != st.st_ino):  # 輪替前的檔案還沒讀完的部分也算
        try:
            ost = os.stat(path + ".1")
            if ost.st_ino in (old_ino, ino):
                lag += max(0, ost.st_size - (old_off if ost.st_ino == old_ino else off))
        except OSError:
            pass
    if lag > LAG_WARN:
        _item(out, group, "未知子網域紀錄", "warn", f"還有 {lag // (1024 * 1024)} MB 沒有讀入（維護服務落後）",
              f"確認維護背景服務 {naming.unit('maint')} 執行中；{fix}")
    else:
        _item(out, group, "未知子網域紀錄", "ok", f"{path}（已讀入）")
