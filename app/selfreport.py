"""日報系統自身狀態（v5.10.0）：附在 AI 分析裡的「系統狀態」。

AI 分析除了日報的檢查結果.md，也要回報日報系統本身：主機硬體、服務狀態（v5.11.0）、儲存剩餘空間與預估、備份、
健康檢查、背景服務與佇列。
所有數字都由這個模組以程式計算（不呼叫 AI、不連網路、不執行 doctor.run()），AI 只負責把表裡的內容寫成簡短的條列：

- collect(now)：蒐集成一個 dict（每一段各自失敗不影響其他段，失敗的段落記在 errors）。
- to_markdown(data)：轉成 Markdown（給 AI 的依據，也原樣附在儲存的 AI 建議後面，所以封存的建議永遠有當時真實的狀態）。
- forecast(samples, now)：純函式，最小平方法由每日取樣預估儲存空間達到 95%（危險等級）與 100% 的時間。

每日取樣存在 storage_sample（維護服務每天第一輪寫入；AI 分析產生時更新當天那一列），保留 400 天。
取樣不足時（< 3 筆或不滿 7 天）不給數字；只在這段期間另外用截圖與 PDF 的檔案時間估算成長（明確標示，備份不算）。

隱私：這份內容可能送到雲端 AI，所以只有大小、百分比、日期、掛載點與用途名稱；
健康檢查的項目文字一律經 scrub() 去掉網址、IP、主機名稱、信箱與路徑。
"""

import logging
import math
import os
import re
import stat
import time
from datetime import date, datetime, timedelta

from flask import current_app

from . import db

log = logging.getLogger("dailyreport.selfreport")

KEEP_DAYS = 400  # 取樣保留天數
WINDOW_DAYS = 30  # 預估用最近幾天的取樣
MIN_SAMPLES = 3  # 至少幾筆取樣
MIN_SPAN_DAYS = 7  # 取樣至少要涵蓋幾天（備份保留份數輪替會讓用量呈鋸齒狀，太短的視窗不準）
HORIZON_CAP_DAYS = 3650  # 超過 10 年一律寫「> 10 年」
RISK_DAYS = 30  # 預計幾天內達到 95% 就列為需注意
SCAN_MAX_FILES = 300_000  # 檔案時間估算 / 元件大小：最多統計幾個檔案
SCAN_MAX_SECONDS = 3.0  # 與最多花幾秒（超過就標示「未統計完」）
GROWTH_WINDOW_DAYS = 30
BLOCK_MAX_CHARS = 6000  # 送給 AI 的系統狀態區塊上限（防呆；實際約 1500–2500 字）
SCAN_KEY = "selfreport_scan"  # sysconf：每天一次的元件大小與檔案時間統計
SAMPLE_DAY_KEY = "selfreport_sample_day"  # sysconf：維護服務最後一次取樣的日期
SAMPLE_FAIL_KEY = "selfreport_sample_fail"  # sysconf：最近一次取樣失敗的時間（1 小時內不再重試，避免每一輪都重新統計檔案）
SAMPLE_RETRY = timedelta(hours=1)

GB = 1024 ** 3
ACCOUNT_ITEMS = ("IP 備援入口登入", "帳號連結衝突")  # 這幾項的說明文字是帳號名稱清單：不送出


# ---------------------------------------------------------------- 文字工具


def fmt_bytes(n):
    if n is None:
        return "—"
    n = float(n)
    for unit, div in (("TB", 1024 ** 4), ("GB", GB), ("MB", 1024 ** 2), ("KB", 1024)):
        if abs(n) >= div:
            return f"{n / div:.1f} {unit}"
    return f"{int(n)} B"


# 邊界一律用 ASCII 的英數判斷：中文緊貼著 IP / 主機名稱 / 路徑（「連線10.1.2.3」「於/var/lib/x」）時，
# \b 與 \w 會把中文字當成單字的一部分而漏掉，這份內容可能送到公司外部，寧可多去掉。
_A = r"A-Za-z0-9_"
_SCRUBS = (
    (re.compile(r"(?:CN|OU|DC)\s*=\s*[^,;；。（）()=]+(?:\s*,\s*(?:CN|OU|DC)\s*=\s*[^,;；。（）()=]+)*", re.I), "<AD 名稱>"),
    (re.compile(r"(?<![A-Za-z0-9_.-])[A-Za-z][A-Za-z0-9-]*:(?:389|636|3268|3269)(?!\d)"), "<主機>"),
    (re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.I), "<網址>"),
    (re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), "<信箱>"),
    (re.compile(r"(?:帳號|使用者|用戶|account|user(?:name)?)\s*[：:=]\s*[^\s；;。]+(?:\s*[、,，]\s*[^\s；;。、,，]+)*", re.I), "帳號：<帳號>"),
    (re.compile(rf"(?<![{_A}.])(?:\d{{1,3}}\.){{3}}\d{{1,3}}(?::\d+)?(?![{_A}])"), "<IP>"),
    (re.compile(rf"(?<![{_A}:])(?:[0-9a-f]{{1,4}}:){{3,7}}[0-9a-f]{{1,4}}(?![{_A}])|[0-9a-f:]*::[0-9a-f:]*", re.I), "<IP>"),
    (re.compile(r"\\\\[^\s\\]+(?:\\[^\s\\]*)*"), "<路徑>"),
    (re.compile(rf"(?<![{_A}/])/(?:[\w.@+~-]+/)+[\w.@+~-]*"), "<路徑>"),
    (re.compile(rf"(?<![{_A}-])(?:[a-z0-9-]+\.)+[a-z]{{2,}}(?![{_A}-])", re.I), "<主機>"),
)


_UNIT_SUFFIX = re.compile(r"\b((?:rallydrs|postgresql|nginx)[\w@-]*)\.(?:service|path|target|timer)\b")


def scrub(text, limit=90, paths=True):
    """去掉網址、信箱、IP、路徑與主機名稱（可能送到公司外部），並截斷。paths=False：保留路徑（掛載點本身可以送出）。"""
    s = _UNIT_SUFFIX.sub(r"\1", " ".join(str(text or "").split()))  # 服務單元名稱不是主機名稱
    for rx, repl in _SCRUBS:
        if paths or repl != "<路徑>":
            s = rx.sub(repl, s)
    s = s.replace("|", "／")
    return s if len(s) <= limit else s[:limit] + "…"


# ---------------------------------------------------------------- 預估（純函式）


def _day_of(s):
    d = s["day"]
    return d.date() if isinstance(d, datetime) else d


def forecast(samples, now=None, window_days=WINDOW_DAYS):
    """由每日取樣預估儲存空間（純函式，不讀資料庫）。

    samples：[{day, used, free}]（同一個掛載點；free 沒有時用 total - used）。
    用最近 window_days 天（含今天）的已用 bytes 做最小平方法直線；至少 MIN_SAMPLES 筆、涵蓋 MIN_SPAN_DAYS 天以上才預估。
    使用率與系統的磁碟檢查相同：已用 /（已用 + 可用）；95% 是危險等級，100% 是滿。
    回傳 dict：status = insufficient / flat / ok / full，以及 n、span、slope（bytes/天）、
    days95、days100（無條件進位的天數；已達為 0）、date95、date100（超過 10 年為 None）、over95、over100（> 10 年）。"""
    now = now or datetime.now()
    today = now.date() if isinstance(now, datetime) else now
    first = today - timedelta(days=window_days - 1)
    by_day = {}
    for s in samples:
        d = _day_of(s)
        if first <= d <= today:
            by_day[d] = s
    pts = [by_day[d] for d in sorted(by_day)]
    n = len(pts)
    span = (_day_of(pts[-1]) - _day_of(pts[0])).days if n else 0
    out = {"n": n, "span": span, "slope": None, "days95": None, "days100": None, "date95": None, "date100": None,
           "over95": False, "over100": False}
    if n < MIN_SAMPLES or span < MIN_SPAN_DAYS:
        return {**out, "status": "insufficient"}
    last = pts[-1]
    free = last.get("free")
    cap = last["used"] + (free if free is not None else max(0, last["total"] - last["used"]))
    if cap <= 0:
        return {**out, "status": "insufficient"}
    x0 = _day_of(pts[0])
    xs = [(_day_of(p) - x0).days for p in pts]
    # 備份依保留份數輪替（完整備份寫入時上升、刪舊的時候下降），用量會呈鋸齒，直接擬合會誇大或低估成長。
    # 每一筆取樣都有備份大小時，擬合「已用 - 備份」（資料、截圖、系統的成長），備份視為固定大小；否則照原樣用已用量。
    excl = all(p.get("backup") is not None for p in pts)
    out["excl_backup"] = excl
    ys = [p["used"] - (p["backup"] if excl else 0) for p in pts]
    mx, my = sum(xs) / n, sum(ys) / n
    var = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var
    out["slope"] = slope
    used = last["used"]
    if used >= cap:
        return {**out, "status": "full", "days95": 0, "days100": 0, "date95": today, "date100": today}
    if slope <= 0:
        return {**out, "status": "flat"}
    for key, target in (("95", 0.95 * cap), ("100", cap)):
        if used >= target:
            days = 0
        else:
            days = math.ceil((target - used) / slope)
        out["days" + key] = days
        if days > HORIZON_CAP_DAYS:
            out["over" + key] = True
        else:
            out["date" + key] = today + timedelta(days=days)
    return {**out, "status": "ok"}


def _when(days, d, over):
    if over:
        return "> 10 年"
    if days == 0:
        return "已達到"
    return f"約 {days} 天後（{d:%Y-%m-%d}）"


def forecast_text(fc):
    """預估結果轉成一行文字（表裡原樣引用，AI 不重算）。"""
    st = fc["status"]
    if st == "insufficient":
        return f"資料不足（已記錄 {fc['n']} 天，滿 {MIN_SPAN_DAYS} 天後可預估）"
    if st == "full":
        return "空間已滿"
    per_day = fmt_bytes(fc["slope"]) + "／天"
    note = "（不含備份的成長：備份依保留份數固定在一個大小）" if fc.get("excl_backup") else ""
    if st == "flat":
        return f"未呈增長（最近 {fc['span'] + 1} 天，每日平均 {per_day}）{note}"
    return (f"每日平均增長 {per_day}{note}；預計達到 95%（危險等級）{_when(fc['days95'], fc['date95'], fc['over95'])}，"
            f"達到 100% {_when(fc['days100'], fc['date100'], fc['over100'])}")


def fallback_forecast(per_day, used, free, today=None):
    """取樣不足時，依檔案時間估算的成長（只含截圖與 PDF）預估空間：回傳文字。"""
    cap = used + free
    if per_day is None:
        return None
    if per_day <= 0:
        return "依檔案時間估算（僅截圖與 PDF，不含資料庫與備份）：最近沒有新增檔案"
    today = today or date.today()
    parts = []
    for label, target in (("95%（危險等級）", 0.95 * cap), ("100%", cap)):
        if used >= target:
            parts.append(f"{label}已達到")
            continue
        days = math.ceil((target - used) / per_day)
        parts.append(f"{label}> 10 年" if days > HORIZON_CAP_DAYS else f"{label}約 {days} 天後（{today + timedelta(days=days):%Y-%m-%d}）")
    return (f"依檔案時間估算（僅截圖與 PDF，不含資料庫與備份）：每日約增 {fmt_bytes(per_day)}；預計達到 " + "，".join(parts))


# ---------------------------------------------------------------- 檔案統計（每天最多一次，有上限）


def scan_tree(path, now_ts, budget, dedupe=False, window_days=GROWTH_WINDOW_DAYS):
    """統計一個資料夾：總 bytes、檔案數、最舊的修改時間、最近 window_days 天內修改的 bytes。
    budget = {"files": 剩餘可統計的檔案數, "deadline": time.monotonic() 的截止時間}（多個資料夾共用）；
    超過就停止並回傳 complete=False（數字只是下限）。dedupe：硬連結共用的檔案只算一次（備份）。"""
    res = {"exists": False, "bytes": 0, "files": 0, "complete": True, "oldest": None, "recent_bytes": 0}
    if not path or not os.path.isdir(path):
        return res
    res["exists"] = True
    cutoff = now_ts - window_days * 86400
    seen, stack, tick = set(), [path], 0
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                if dedupe:
                    key = (st.st_dev, st.st_ino)
                    if key in seen:
                        continue
                    seen.add(key)
                tick += 1
                if budget["files"] <= 0 or (tick % 500 == 0 and time.monotonic() > budget["deadline"]):
                    res["complete"] = False
                    return res
                budget["files"] -= 1
                res["files"] += 1
                res["bytes"] += st.st_size
                if res["oldest"] is None or st.st_mtime < res["oldest"]:
                    res["oldest"] = st.st_mtime
                if st.st_mtime >= cutoff:
                    res["recent_bytes"] += st.st_size
    return res


def _mount_of(path):
    from .doctor import _mount_of as m

    probe = path
    while probe and not os.path.exists(probe):
        probe = os.path.dirname(probe)
    return m(probe) if probe else None


def _paths():
    """要統計的資料夾：{名稱: 路徑}。"""
    from . import delivery, sysconf

    return {"pdf": delivery.final_dir(), "upload": current_app.config.get("UPLOAD_DIR"), "backup": sysconf.backup_dir()}


def db_size():
    """資料庫大小（PostgreSQL pg_database_size）；查不到為 None。"""
    from sqlalchemy import text

    try:
        return int(db.session.execute(text("SELECT pg_database_size(current_database())")).scalar())
    except Exception:  # noqa: BLE001
        db.session.rollback()
        return None


def compute_scan(now=None, max_files=SCAN_MAX_FILES, max_seconds=SCAN_MAX_SECONDS):
    """元件大小與檔案時間統計（一次，有檔案數與時間上限）。回傳可存成 JSON 的 dict。"""
    now = now or datetime.now()
    now_ts = now.timestamp()
    budget = {"files": max_files, "deadline": time.monotonic() + max_seconds}
    out = {"day": now.date().isoformat(), "db_bytes": db_size(), "dirs": {}}
    for name, path in _paths().items():  # pdf、upload 先（小、與成長估算有關），備份最後
        r = scan_tree(path, now_ts, budget, dedupe=(name == "backup"))
        r["mount"] = _mount_of(path) if r["exists"] else None
        out["dirs"][name] = r
    out["db_mount"] = _mount_of(current_app.instance_path)
    return out


def get_scan(now=None, allow_scan=True):
    """今天的統計（存在 sysconf，一天只算一次）；沒有且不允許統計時回傳 None。不 commit。"""
    from . import sysconf

    now = now or datetime.now()
    cached = sysconf.get(SCAN_KEY)
    if isinstance(cached, dict) and cached.get("day") == now.date().isoformat():
        return cached
    if not allow_scan:
        return cached if isinstance(cached, dict) else None
    scan = compute_scan(now)
    sysconf.put(SCAN_KEY, scan)
    return scan


def growth_per_mount(scan, now=None):
    """依檔案時間估算的每日成長（只含截圖與 PDF）：{掛載點: bytes/天}。"""
    now = now or datetime.now()
    out = {}
    for name in ("pdf", "upload"):
        r = (scan or {}).get("dirs", {}).get(name) or {}
        if not r.get("exists") or not r.get("mount"):
            continue
        days = 1
        if r.get("oldest") is not None:
            days = max(1, min(GROWTH_WINDOW_DAYS, int((now.timestamp() - r["oldest"]) // 86400)))
        out[r["mount"]] = out.get(r["mount"], 0) + r.get("recent_bytes", 0) / days
    return out


# ---------------------------------------------------------------- 每日取樣


def record_sample(now=None, scan=None):
    """寫入（或更新）今天每個掛載點的取樣；同一天重複呼叫只更新那一列。不 commit。回傳掛載點清單。
    元件大小用 scan（沒有就取今天的統計，一天最多統計一次）。"""
    from sqlalchemy.dialects.postgresql import insert

    from . import doctor
    from .models import StorageSample

    now = now or datetime.now()
    today = now.date()
    scan = scan if scan is not None else get_scan(now)
    comp = {}  # 掛載點 → 元件大小（沒有統計完整的不寫，留空白）
    if scan:
        if scan.get("db_bytes") is not None and scan.get("db_mount"):
            comp.setdefault(scan["db_mount"], {})["db_bytes"] = scan["db_bytes"]
        col = {"pdf": "pdf_bytes", "upload": "upload_bytes", "backup": "backup_bytes"}
        for name, r in (scan.get("dirs") or {}).items():
            if r.get("exists") and r.get("mount") and r.get("complete"):
                c = comp.setdefault(r["mount"], {})
                c[col[name]] = c.get(col[name], 0) + r["bytes"]
    mounts = doctor.storage()
    for s in mounts:
        vals = {"used": s["used"], "free": s["free"], "total": s["total"], "updated_at": now,
                "db_bytes": None, "upload_bytes": None, "pdf_bytes": None, "backup_bytes": None,
                **comp.get(s["mount"], {})}
        stmt = insert(StorageSample).values(day=today, mount=s["mount"], **vals)
        db.session.execute(stmt.on_conflict_do_update(index_elements=[StorageSample.day, StorageSample.mount], set_=vals))
    return mounts


def purge_samples(now=None):
    from .models import StorageSample

    cutoff = (now or datetime.now()).date() - timedelta(days=KEEP_DAYS)
    return StorageSample.query.filter(StorageSample.day < cutoff).delete(synchronize_session=False)


def tick(now=None):
    """維護服務每一輪呼叫：每天第一輪取樣一次（含元件大小統計），並清除超過 400 天的取樣。回傳是否做了事。"""
    from . import sysconf

    now = now or datetime.now()
    if sysconf.get(SAMPLE_DAY_KEY) == now.date().isoformat():
        return False
    try:
        failed = datetime.fromisoformat(sysconf.get(SAMPLE_FAIL_KEY) or "")
    except (TypeError, ValueError):
        failed = None
    if failed and timedelta(0) <= now - failed < SAMPLE_RETRY:
        return False
    try:
        record_sample(now)
        purge_samples(now)
        sysconf.put(SAMPLE_DAY_KEY, now.date().isoformat())
        db.session.commit()
    except Exception:
        db.session.rollback()
        sysconf.put(SAMPLE_FAIL_KEY, now.isoformat(timespec="seconds"))  # 每一輪都重試會反覆統計檔案（最多 3 秒）
        db.session.commit()
        raise
    return True


def load_samples(mount):
    from .models import StorageSample

    rows = StorageSample.query.filter_by(mount=mount).order_by(StorageSample.day).all()
    return [{"day": r.day, "used": r.used, "free": r.free, "total": r.total, "backup": r.backup_bytes} for r in rows]


# ---------------------------------------------------------------- 蒐集


def _storage(now, scan):
    from . import doctor

    today = now.date()
    growth = growth_per_mount(scan, now)
    mounts = []
    for s in doctor.storage():
        fc = forecast(load_samples(s["mount"]), now)
        row = {**s, "level_label": doctor.LEVEL_LABELS.get(s["level"], s["level"]), "forecast": fc,
               "forecast_text": forecast_text(fc), "fallback_text": None, "risk": None}
        if fc["status"] == "insufficient" and s["mount"] in growth:
            row["fallback_text"] = fallback_forecast(growth[s["mount"]], s["used"], s["free"], today)
        risks = []
        if s["level"] != "ok":
            risks.append(f"儲存空間 {s['mount']} 使用率 {s['pct']:.1f}%（{row['level_label']}等級）")
        if fc["status"] == "full" or (fc["status"] == "ok" and fc["days95"] < RISK_DAYS):
            when = "已滿" if fc["status"] == "full" else (
                "已達到 95%" if fc["days95"] == 0 else f"預計 {fc['days95']} 天內達到 95%（危險等級）")
            risks.append(f"儲存空間 {s['mount']} {when}")
        row["risks"] = risks
        mounts.append(row)
    comps = None
    if scan:
        d = scan.get("dirs") or {}

        def one(k):
            r = d.get(k) or {}
            return {"bytes": r.get("bytes"), "complete": bool(r.get("complete", True)), "exists": bool(r.get("exists"))}

        comps = {"db": {"bytes": scan.get("db_bytes"), "complete": True, "exists": scan.get("db_bytes") is not None},
                 "pdf": one("pdf"), "upload": one("upload"), "backup": one("backup")}
    return {"mounts": mounts, "components": comps}


def _read_proc(path):
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return ""


def _host():
    from . import hostinfo

    hw = hostinfo.hardware()
    return {**hw, "risks": hostinfo.hardware_risks(hw)}


def _units():
    """這個專案自己的服務與主機共用的 nginx、PostgreSQL（專案隔離：不查其他專案的服務）。"""
    from . import hostinfo, naming

    states = hostinfo.unit_states(list(naming.services()) + list(hostinfo.SHARED_UNITS))
    return {"states": states, "risks": hostinfo.unit_risks(states)}


def _age_text(then, now):
    if not then:
        return "沒有紀錄"
    sec = max(0, (now - then).total_seconds())
    if sec < 3600:
        return f"{int(sec // 60)} 分鐘前"
    if sec < 86400 * 2:
        return f"{sec / 3600:.0f} 小時前"
    return f"{sec / 86400:.0f} 天前"


def _services(now, exclude_ai_id=None):
    from . import maint, sysconf
    from .models import CheckReport, ReportImage

    out = {"maint_alive": bool(maint.worker_alive())}
    hb = sysconf.get("maint_heartbeat")
    try:
        out["maint_age"] = _age_text(datetime.fromisoformat(hb), now) if hb else "沒有紀錄"
    except (TypeError, ValueError):
        out["maint_age"] = "沒有紀錄"
    ocr = sysconf.get("ocr_heartbeat") or {}
    try:
        ocr_at = datetime.fromisoformat(ocr["at"]) if ocr.get("at") else None
    except (TypeError, ValueError, KeyError):
        ocr_at = None
    out["ocr"] = {"alive": bool(ocr_at and (now - ocr_at).total_seconds() < 180), "age": _age_text(ocr_at, now),
                  "pending": ReportImage.query.filter_by(ocr_status="pending").count(),
                  "running": ReportImage.query.filter_by(ocr_status="running").count(),
                  "error": ReportImage.query.filter_by(ocr_status="error").count()}
    pending = CheckReport.query.filter_by(ai_status="pending")
    running = CheckReport.query.filter_by(ai_status="running")
    if exclude_ai_id:  # 正在產生這份分析的那一筆不算佇列積壓
        pending = pending.filter(CheckReport.id != exclude_ai_id)
        running = running.filter(CheckReport.id != exclude_ai_id)
    oldest = pending.order_by(CheckReport.created_at).first()
    out["ai"] = {"pending": pending.count(), "running": running.count(),
                 "error_7d": CheckReport.query.filter(CheckReport.ai_status == "error",
                                                       CheckReport.ai_at >= now - timedelta(days=7)).count(),
                 "oldest_wait": _age_text(oldest.created_at, now) if oldest else None,
                 "oldest_minutes": (now - oldest.created_at).total_seconds() / 60 if oldest else 0}
    risks = []
    if not out["maint_alive"]:
        risks.append("維護背景服務超過 3 分鐘沒有回應（自動備份與自動健康檢查不會執行）")
    o = out["ocr"]
    if (o["pending"] or o["running"]) and not o["alive"]:
        risks.append("截圖 OCR 有待處理的圖片，但 OCR 背景服務沒有心跳")
    if out["ai"]["oldest_minutes"] > 60:
        risks.append(f"AI 建議有 {out['ai']['pending']} 份在佇列等待，最久已等 {out['ai']['oldest_wait'].replace('前', '')}")
    out["risks"] = risks
    return out


def _health(now, names=None, details=True):
    """names：項目名稱裡要換掉的文字（入口：專案名稱 → 代號）；details=False：只列等級與名稱，不附說明。"""
    from . import doctor, sysconf

    last = sysconf.get("health_last")
    if not isinstance(last, dict) or not last.get("at"):
        return {"at": None, "counts": None, "abnormal": [], "cert": None,
                "risks": ["健康檢查還沒有執行過（沒有結果可以回報）"]}
    try:
        at = datetime.fromisoformat(last["at"])
    except (TypeError, ValueError):
        at = None
    items = last.get("items") or []
    counts = {k: int(last.get(k, 0)) for k in doctor.LEVELS}
    bad = doctor.abnormal_items(items)
    def title(i):
        t = f"{i.get('group', '')} {i.get('name', '')}".strip()
        for old, new in sorted((names or {}).items(), key=lambda x: -len(x[0])):
            t = t.replace(old, new)
        return scrub(t, 40)

    abnormal = [{"status": i["status"], "level": doctor.LEVEL_LABELS.get(i["status"], i["status"]),
                 "name": title(i),
                 "detail": "" if not details else "（內容含帳號名稱，不附）" if i.get("name") in ACCOUNT_ITEMS else scrub(i.get("detail"))}
                for i in bad[:8]]
    cert = None
    for i in items:
        m = re.search(r"剩 (-?\d+) 天到期（(\d{4}-\d{2}-\d{2})）", i.get("detail") or "")
        if i.get("group") == "HTTPS" and i.get("name") == "憑證" and m:
            cert = {"days_left": int(m.group(1)), "not_after": m.group(2), "self_signed": "自簽" in (i.get("detail") or ""),
                    "level": i["status"]}
    hours = max(1, int(sysconf.get("health_interval_hours") or 6))
    risks = []
    severe = [i for i in bad if i["status"] in doctor.SEVERE]
    if severe:
        risks.append(f"健康檢查有 {len(severe)} 項告警以上的異常")
    if at and sysconf.get("health_enabled") and now - at > timedelta(hours=hours * 2 + 1):
        risks.append(f"健康檢查已 {_age_text(at, now).replace('前', '')}沒有更新（設定每 {hours} 小時一次）")
    return {"at": at, "counts": counts, "abnormal": abnormal, "n_abnormal": len(bad), "cert": cert,
            "trigger": last.get("trigger"), "risks": risks}


def _backup(now):
    from . import backup, maint, sysconf
    from .models import MaintJob

    out = {"enabled": bool(sysconf.get("backup_enabled")), "schedule": maint.schedule_text()}
    items = backup.list_backups()
    full = next((b for b in items if b["kind"] == "full"), None)
    incr = next((b for b in items if b["kind"] == "incr"), None)
    brief = lambda b: {"time": b["time"], "size": b["size"], "age": _age_text(b["time"], now)} if b else None  # noqa: E731
    out.update(last_full=brief(full), last_incr=brief(incr), count=len(items), total_bytes=sum(b["size"] for b in items),
               keep_full=sysconf.get("backup_keep"), keep_incr=sysconf.get("backup_incr_keep"),
               incr_mode=maint.incr_mode(), next_full=maint.next_backup(now), next_incr=maint.next_incr(now))
    job = MaintJob.query.filter_by(kind="backup").order_by(MaintJob.id.desc()).first()
    out["last_job"] = ({"status": job.status, "finished_at": job.finished_at,
                        "message": scrub(job.message, 80) if job.status == "error" else ""} if job else None)
    risks = []
    newest = items[0] if items else None
    if out["enabled"] and (newest is None or (now - newest["time"]).total_seconds() > 48 * 3600):
        risks.append("最近 48 小時沒有備份" if newest else "還沒有任何備份")
    if job and job.status == "error":
        risks.append("上一次備份工作失敗")
    out["risks"] = risks
    return out


def _ai_usage(now):
    from . import ai_providers as prov
    from .models import AIProvider

    providers = AIProvider.query.all()
    allow = prov.get_setting("ai_allow_external")
    usable = len(prov.available_providers())
    calls = tokens = 0
    cost = {}
    worst = None
    for p in providers:
        u = prov.period_usage(p)
        calls += u["calls"]
        tokens += u["tokens"]
        if p.billing == "token" and u["cost"]:
            cost[p.currency or ""] = cost.get(p.currency or "", 0.0) + u["cost"]
        ratio = None
        if p.billing == "token" and p.monthly_budget:
            ratio = u["cost"] / p.monthly_budget
        elif p.billing == "monthly" and p.monthly_token_quota:
            ratio = u["tokens"] / p.monthly_token_quota
        if ratio is not None and (worst is None or ratio > worst):
            worst = ratio
    risks = []
    if worst is not None and worst >= 0.8:
        risks.append(f"AI 服務本期預算 / 額度已用 {worst * 100:.0f}%")
    return {"providers": len(providers), "usable": usable, "external_allowed": bool(allow), "calls": calls,
            "tokens": tokens, "cost": cost, "worst_ratio": worst, "risks": risks}


def _reports():
    from sqlalchemy import func

    from .models import Report

    n, latest = db.session.query(func.count(Report.id), func.max(Report.report_date)).one()
    return {"count": n, "latest": latest, "waiting_review": Report.query.filter_by(status="submitted").count()}


def collect(now=None, record=True, allow_scan=True, exclude_ai_id=None):
    """蒐集系統自身狀態。record：順便更新今天的取樣（AI 分析用；網頁預覽不寫入）。
    allow_scan：沒有今天的檔案統計時，是否現在統計（網頁預覽不做，避免拖慢頁面）。
    exclude_ai_id：正在為它產生分析的檢查結果編號（佇列統計不算它自己）。每一段失敗只記錄，不影響其他段。"""
    from .backup import semver

    now = now or datetime.now()
    try:
        v = semver()
    except Exception:  # noqa: BLE001
        v = ""
    data = {"generated_at": now, "version": f"v{v}" if v else "", "errors": [], "risks": []}

    def part(name, label, fn, *a):
        try:
            data[name] = fn(*a)
        except Exception as e:  # noqa: BLE001
            log.warning("系統自身狀態「%s」失敗：%s", label, e, exc_info=True)
            db.session.rollback()
            data[name] = None
            data["errors"].append(label)

    scan = None
    try:
        scan = get_scan(now, allow_scan=allow_scan)
        if record:
            record_sample(now, scan)
        db.session.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("系統自身狀態：取樣失敗：%s", e, exc_info=True)
        db.session.rollback()
        data["errors"].append("每日取樣")
    part("storage", "儲存空間", _storage, now, scan)
    part("services", "背景服務與佇列", _services, now, exclude_ai_id)
    part("health", "健康檢查", _health, now)
    part("backup", "備份", _backup, now)
    part("ai_usage", "AI 用量", _ai_usage, now)
    part("reports", "日報數量", _reports)
    part("host", "主機硬體", _host)
    part("units", "服務狀態", _units)
    for k in ("storage", "host", "units", "services", "health", "backup", "ai_usage"):
        sec = data.get(k)
        if not sec:
            continue
        if k == "storage":
            for m in sec["mounts"]:
                data["risks"] += m["risks"]
        else:
            data["risks"] += sec.get("risks", [])
    return data


# ---------------------------------------------------------------- Markdown


def md_storage(L, data):
    """儲存空間段落。"""
    st = data.get("storage")
    L.append("")
    L.append("**儲存空間**")
    L.append("")
    if st is None:
        L.append("（無法取得儲存空間資料）")
    else:
        L.append("| 掛載點 | 用途 | 已用 | 剩餘 | 總量 | 使用率 | 等級 |")
        L.append("|---|---|---|---|---|---|---|")
        for m in st["mounts"]:
            L.append(f"| {scrub(m['mount'], 60, paths=False)} | {scrub(m['uses'], 60)} | {fmt_bytes(m['used'])} | {fmt_bytes(m['free'])} | "
                     f"{fmt_bytes(m['total'])} | {m['pct']:.1f}% | {m['level_label']} |")
        L.append("")
        L.append("預估剩餘時間（依每日取樣最小平方法；至少 3 筆、涵蓋 7 天以上才預估）：")
        L.append("")
        for m in st["mounts"]:
            L.append(f"- {scrub(m['mount'], 60, paths=False)}：{m['forecast_text']}")
            if m["fallback_text"]:
                L.append(f"  - {m['fallback_text']}")
        c = st.get("components")
        if c:
            def cell(k, name):
                v = c[k]
                if not v["exists"] or v["bytes"] is None:
                    return f"{name} —"
                return f"{name} {'≥ ' if not v['complete'] else ''}{fmt_bytes(v['bytes'])}"

            L.append("")
            L.append("使用量組成（每天統計一次）：" + "、".join(
                [cell("db", "資料庫"), cell("pdf", "正式 PDF"), cell("upload", "截圖"), cell("backup", "備份")])
                + ("（≥ 表示檔案太多，只統計到一部分）" if any(not v["complete"] for v in c.values()) else ""))


def md_health(L, data):
    """健康檢查段落。"""
    h = data.get("health")
    L.append("")
    L.append("**健康檢查（最近一次的儲存結果）**")
    L.append("")
    if h is None:
        L.append("（無法取得）")
    elif h["at"] is None and h["counts"] is None:
        L.append("- 還沒有執行過健康檢查")
    else:
        cn = h["counts"]
        from .doctor import LEVEL_LABELS, LEVELS

        when = f"{h['at']:%Y-%m-%d %H:%M}" if h["at"] else "—"
        L.append(f"- 檢查時間 {when}：" + "、".join(f"{LEVEL_LABELS[k]} {cn[k]}" for k in LEVELS))
        if h["abnormal"]:
            for i in h["abnormal"]:
                L.append(f"- 【{i['level']}】{i['name']}" + (f"：{i['detail'] or '—'}" if i.get("detail") != "" else ""))
            if h["n_abnormal"] > len(h["abnormal"]):
                L.append(f"- 另有 {h['n_abnormal'] - len(h['abnormal'])} 項較輕的異常未列出")
        else:
            L.append("- 沒有異常項目")
        if h["cert"] and h["cert"]["level"] == "ok":  # 憑證有異常時已在上面列出
            cr = h["cert"]
            L.append(f"- HTTPS 憑證：{'自簽，' if cr['self_signed'] else ''}剩 {cr['days_left']} 天到期（{cr['not_after']}）")


def md_backup(L, data):
    """備份段落。"""
    b = data.get("backup")
    L.append("")
    L.append("**備份**")
    L.append("")
    if b is None:
        L.append("（無法取得）")
    else:
        if not b["enabled"]:
            L.append("- 自動備份未啟用")
        L.append(f"- 排程：{b['schedule']}")

        def one(label, x):
            return f"- 最近一次{label}：" + (f"{x['time']:%Y-%m-%d %H:%M}（{x['age']}，{fmt_bytes(x['size'])}）" if x else "沒有")

        L.append(one("完整備份", b["last_full"]))
        if b["incr_mode"] != "off" or b["last_incr"]:
            L.append(one("增量備份", b["last_incr"]))
        j = b["last_job"]
        if j:
            ft = f"{j['finished_at']:%Y-%m-%d %H:%M}" if j["finished_at"] else "—"
            L.append(f"- 上一次備份工作：{ {'done': '成功', 'error': '失敗', 'running': '執行中', 'pending': '排隊中'}.get(j['status'], j['status']) }（{ft}）"
                     + (f"：{j['message']}" if j["message"] else ""))
        nxt = [f"完整 {b['next_full']:%m/%d %H:%M}"] if b["next_full"] else []
        if b["next_incr"]:
            nxt.append(f"增量 {b['next_incr']:%m/%d %H:%M}")
        if nxt:
            L.append("- 下次排程：" + "、".join(nxt))
        L.append(f"- 目前 {b['count']} 份，逐份加總 {fmt_bytes(b['total_bytes'])}（增量備份共用的檔案會重複計算）；"
                 f"保留：完整 {b['keep_full']} 份、增量 {b['keep_incr']} 份")


def to_markdown(data):
    """系統自身狀態的 Markdown（給 AI 的依據，也原樣附在儲存的 AI 建議後面）。表格只放大小、百分比、日期。"""
    L = []
    gen = data["generated_at"]
    L.append(f"- 系統版本：{data.get('version') or '—'}；彙整時間：{gen:%Y-%m-%d %H:%M}")
    md_storage(L, data)
    from . import hostinfo

    L += ["", "**主機硬體**", ""]
    hw = data.get("host")
    L += hostinfo.hardware_markdown(hw) if hw else ["（無法取得）"]
    L += ["", "**服務狀態**", ""]
    un = data.get("units")
    L += hostinfo.units_markdown(un["states"]) if un else ["（無法查詢服務狀態）"]
    sv = data.get("services")
    L.append("")
    L.append("**背景服務與佇列**")
    L.append("")
    if sv is None:
        L.append("（無法取得）")
    else:
        L.append(f"- 維護背景服務（備份、健康檢查）：{'執行中' if sv['maint_alive'] else '沒有回應'}（最後心跳 {sv['maint_age']}）")
        o = sv["ocr"]
        L.append(f"- 截圖 OCR 佇列：等待 {o['pending']} 張、辨識中 {o['running']} 張、失敗 {o['error']} 張；"
                 f"OCR 服務{'執行中' if o['alive'] else '沒有心跳'}（{o['age']}）")
        a = sv["ai"]
        wait = f"，最久已等 {a['oldest_wait'].replace('前', '')}" if a["oldest_wait"] else ""
        L.append(f"- AI 建議佇列：等待 {a['pending']} 份{wait}、產生中 {a['running']} 份；最近 7 天失敗 {a['error_7d']} 份")
    md_health(L, data)
    md_backup(L, data)
    u = data.get("ai_usage")
    r = data.get("reports")
    L.append("")
    L.append("**其他**")
    L.append("")
    if r:
        L.append(f"- 日報：共 {r['count']} 份（最近一份 {r['latest'] or '—'}），待審核 {r['waiting_review']} 份")
    if u:
        cost = "、".join(f"{v:.2f} {k}".strip() for k, v in u["cost"].items())
        ratio = f"；預算 / 額度最高已用 {u['worst_ratio'] * 100:.0f}%" if u["worst_ratio"] is not None else ""
        L.append(f"- AI 服務：可用 {u['usable']}/{u['providers']} 個；本期 {u['calls']} 次呼叫、{u['tokens']:,} token"
                 + (f"、費用 {cost}" if cost else "") + ratio)
    L.append("")
    L.append("**系統判定需注意的項目**")
    L.append("")
    if data["risks"]:
        L += [f"- {scrub(x, 120)}" for x in data["risks"]]
    else:
        L.append("- 無（主機硬體、服務、儲存空間、備份、健康檢查、背景服務都沒有達到需注意的門檻）")
    if data["errors"]:
        L.append("")
        L.append("（以下資料無法取得：" + "、".join(data["errors"]) + "）")
    return "\n".join(L)
