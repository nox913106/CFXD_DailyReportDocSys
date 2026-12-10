"""截圖系統時間辨識（OCR）。規則沿用 RLY-ITO_DDoc_compare 的 screenshot_clocks / check_clocks：

每張截圖都帶有拍攝當下的系統時鐘，例如右下角的 Windows 工作列（"8:11 AM / 10/10/2026"），
或全螢幕監控程式右上角的時鐘（"9:07:25 AM 2026/10/10"）。只辨識文件格式設定檔 ocr.regions 列出的區域，
避免把畫面內容（告警清單、日誌）裡的日期誤認為截圖時間。設定檔 ocr.enabled = false 時不排入、不辨識，
送審與核准也不等待辨識。

OCR 引擎（rapidocr + onnxruntime）約佔 1 GB 記憶體、一張 1–2 秒，因此不在網頁程序裡執行，
而是由背景服務 `flask --app wsgi ocr-worker` 依序處理上傳後排隊的截圖。
"""

import json
import logging
import re
import time
from datetime import datetime, timedelta

# 時鐘區域（名稱, (x0, y0, x1, y1) 佔畫面寬高的比例）在文件格式設定檔 ocr.regions。
# 不要放寬工作列的裁切範圍：監控畫面的工作列正上方常是告警清單，裡面的日期會被誤認為截圖日期。
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
# OCR 常把 ':' 讀成 '.'，也會把欄位黏在一起（"9.14.22AM2026/10/11"）
TIME_RE = re.compile(r"(?<!\d)(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?\s*([AP]M)|(?<!\d)(\d{1,2}):(\d{2})(?::(\d{2}))?", re.I)
IP_RE = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
DATE_FRAGMENT_RE = re.compile(
    r"\d{1,4}\s*[/.\-]\s*\d{1,2}|(?<!\d)20\d{2}(?!\d)|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I)

# 沒有可用日期的原因不同，後續處理也不同，所以分開呈現：
#   unreadable：畫面上有日期，但 OCR 讀不出來 -> 需要人工看圖
#   time_only ：時鐘只顯示時間，畫面沒有日期（例如 NVR / XProtect）
#   no_clock  ：兩個時鐘位置都沒有時鐘（全螢幕程式、裁切過的截圖）
CLOCK_STATUS = {
    "ok": "日期正確",
    "mismatch": "日期不符",
    "unreadable": "有日期但無法辨識",
    "time_only": "只有時間、畫面沒有日期",
    "no_clock": "畫面沒有時鐘",
}
OCR_STATE = {"pending": "等待辨識", "running": "辨識中", "done": "已辨識", "error": "辨識失敗"}
STALE_AFTER = timedelta(minutes=10)  # 背景服務中斷時，卡在 running 的截圖重新排隊
IMAGE_TIMEOUT = 180  # 秒：單張超過就標為失敗並重新啟動服務（避免一張卡住整個佇列）
HEARTBEAT_EVERY = 30  # 秒：寫入心跳（健康檢查用來判斷服務有沒有在運作）

log = logging.getLogger(__name__)
_ENGINE = None


def enabled():
    """這個專案的文件格式設定檔是否做截圖時間辨識。"""
    from .profile import current

    return current().ocr.enabled


def profile_regions():
    """[(名稱, (x0, y0, x1, y1)), …]：設定檔 ocr.regions。"""
    from .profile import current

    return [(r.name, r.box) for r in current().ocr.regions]


def region_label(box):
    """時鐘區域在畫面上的位置（說明文字用），例如右下角、右上角。"""
    x0, y0, x1, y1 = box
    v = "上" if y1 <= 0.5 else ("下" if y0 >= 0.5 else "")
    h = "右" if x0 >= 0.5 else ("左" if x1 <= 0.5 else "")
    if v and h:
        return f"{h}{v}角"
    return f"{v}方" if v else (f"{h}側" if h else "中間")


def regions_text():
    """「右下角 / 右上角」：截圖分頁的說明文字。"""
    out = []
    for _, box in profile_regions():
        label = region_label(box)
        if label not in out:
            out.append(label)
    return " / ".join(out)


def find_dates(txt, order="MDY"):
    """OCR 文字中的日期（M/D/YYYY 或 D/M/YYYY、YYYY/MM/DD、YYYY.MM.DD、YYYY-MM-DD、'Oct 10, 2026'），回傳 ISO 日期。
    order：a/b/YYYY 兩個數字都可能是月份時的解讀（"MDY" 月/日，"DMY" 日/月；設定檔 ocr.date_order）。"""
    out = []
    t = txt.replace("O", "0") if re.search(r"\d", txt) else txt
    for m in re.finditer(r"(?<!\d)(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})(?!\d)", t):
        out.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    for m in re.finditer(r"(?<![\d.:])(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})(?!\d)", t):
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if order == "DMY":
            out.append((y, b, a) if b <= 12 else (y, a, b))  # D/M/YYYY
        else:
            out.append((y, a, b) if a <= 12 else (y, b, a))  # Windows en-US：M/D/YYYY
    for m in re.finditer(r"\b([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})", txt):
        mo = MONTHS.get(m.group(1).lower())
        if mo:
            out.append((int(m.group(3)), mo, int(m.group(2))))
    return [f"{y:04d}-{mo:02d}-{dd:02d}" for y, mo, dd in out if 1 <= mo <= 12 and 1 <= dd <= 31 and 2000 < y < 2100]


def classify_no_date(rec):
    """時鐘區域沒有同時讀到時間和日期時，判斷原因。"""
    for txt in rec["ocr"].values():
        rest = IP_RE.sub(" ", TIME_RE.sub(" ", txt))  # 去掉時間與遠端桌面列的 IP
        if re.search(r"\d", rest):
            rest = rest.translate(str.maketrans("OoIl|", "00111"))
        if find_dates(rest) or DATE_FRAGMENT_RE.search(rest):
            return "unreadable"
    return "time_only" if rec["time"] else "no_clock"


def engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr import RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        _ENGINE = RapidOCR()
        # RapidOCR 建立時會重設自己的 logger；「區域裡沒有文字」是正常情況，不要每次都寫警告
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    return _ENGINE


def warm_up():
    """啟動時先跑一次辨識，模型真正載入（RapidOCR 第一次辨識時才載入），回傳秒數。"""
    import numpy as np

    t = time.time()
    engine()(np.full((48, 160, 3), 255, dtype=np.uint8))
    logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    return time.time() - t


def read_clock(path, ocr=None, regions=None, order="MDY"):
    """辨識一張截圖的系統時鐘。ocr(np.ndarray) -> 文字清單；預設使用 rapidocr。
    regions：[(名稱, (x0, y0, x1, y1))]，None = 目前設定檔的 ocr.regions（需在 app context 中）；
    order：日期順序（設定檔 ocr.date_order）。"""
    import numpy as np
    from PIL import Image

    if ocr is None:
        eng = engine()

        def ocr(arr):
            return list(eng(arr).txts or [])

    if regions is None:
        regions = profile_regions()
    img = Image.open(path).convert("RGB")
    W, H = img.size
    rec = {"region": None, "text": "", "dates": [], "time": "", "status": "no_clock", "ocr": {}}
    for name, (x0, y0, x1, y1) in regions:
        c = img.crop((int(W * x0), int(H * y0), int(W * x1), int(H * y1)))
        sc = max(1, min(4, int(1200 / max(1, c.size[0]))))
        c = c.resize((c.size[0] * sc, c.size[1] * sc), Image.LANCZOS)
        txt = " ".join(ocr(np.array(c)))
        rec["ocr"][name] = txt
        ds = find_dates(txt, order)
        tm = TIME_RE.search(txt)
        if ds and tm:  # 時鐘一定同時顯示時間與日期
            rec.update(region=name, text=txt, dates=sorted(set(ds)), time=tm.group(0), status="ok")
            break
        if tm and not rec["time"]:
            rec.update(region=name, text=txt, time=tm.group(0))
    if rec["status"] != "ok":
        rec["status"] = classify_no_date(rec)
    return rec


def clock_of(img):
    """ReportImage 的辨識結果（dict）或 None。"""
    if img.ocr_status != "done" or not img.ocr_result:
        return None
    try:
        return json.loads(img.ocr_result)
    except ValueError:
        return None


def status_for(img, doc_date_iso):
    """畫面顯示用：(代碼, 文字)。日期正確但不是文件日期 -> mismatch。"""
    if img.ocr_status in (None, "pending", "running", "error"):
        return img.ocr_status or "pending", OCR_STATE[img.ocr_status or "pending"]
    rec = clock_of(img) or {}
    st = rec.get("status", "no_clock")
    if st == "ok" and doc_date_iso not in rec.get("dates", []):
        st = "mismatch"
    return st, CLOCK_STATUS[st]


# ---------------------------------------------------------------- 背景服務


def queue_image(img):
    """截圖排入背景辨識；設定檔不做辨識（ocr.enabled = false）時什麼都不做。"""
    if img.kind in ("screenshot", "staged") and enabled():
        img.ocr_status = "pending"
        img.ocr_result = None
        img.ocr_error = None


def claim_next(db, ReportImage):
    """原子性地取得下一張待辨識截圖（多個程序同時執行也不會重複處理）。"""
    now = datetime.now()
    # 卡在辨識中（服務中斷）、或從來沒排入的截圖（畫面會一直顯示辨識中）：重新排入
    stale = ReportImage.query.filter(ReportImage.ocr_status == "running",
                                     db.or_(ReportImage.ocr_started_at.is_(None),
                                            ReportImage.ocr_started_at < now - STALE_AFTER))
    for img in stale:
        img.ocr_status = "pending"
    ReportImage.query.filter(ReportImage.kind.in_(("screenshot", "staged")), ReportImage.ocr_status.is_(None)) \
        .update({"ocr_status": "pending"}, synchronize_session=False)
    db.session.commit()
    # UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING：一個陳述式完成，
    # 其他程序正在領取的那一列直接跳過，不會等待也不會重複處理；領到後先 commit 再做耗時的辨識
    nxt = (db.select(ReportImage.id).where(ReportImage.ocr_status == "pending").order_by(ReportImage.id)
           .limit(1).with_for_update(skip_locked=True).scalar_subquery())
    iid = db.session.execute(
        db.update(ReportImage).where(ReportImage.id == nxt).values(ocr_status="running", ocr_started_at=now)
        .returning(ReportImage.id).execution_options(synchronize_session=False)).scalar()
    db.session.commit()
    return db.session.get(ReportImage, iid) if iid else None


_current = {"id": None, "since": 0.0}  # 看門狗用：目前處理中的截圖


def process_one(db, ReportImage, path_of, ocr=None):
    img = claim_next(db, ReportImage)
    if img is None:
        return False
    from .profile import current

    order = current().ocr.date_order  # 在 app context 中取得（辨識期間不再讀設定檔）
    clock_regions = profile_regions()
    t = time.time()
    iid = img.id
    _current.update(id=iid, since=t)
    err = None
    try:
        path = path_of(img)
        db.session.rollback()  # 只讀了這張截圖：結束交易，辨識（數秒～數十秒）期間不閒置在交易中、不擋還原等 DDL
        rec = read_clock(path, ocr=ocr, regions=clock_regions, order=order)
    except Exception as e:  # 單張失敗不影響其他截圖
        log.exception("截圖 %s 辨識失敗", iid)
        err, rec = str(e)[:500], {"status": "error"}
    finally:
        _current.update(id=None, since=0.0)
    db.session.rollback()
    img = db.session.get(ReportImage, iid)
    if img is None:  # 辨識期間截圖被刪除
        return True
    if err is None:
        img.ocr_result = json.dumps(rec, ensure_ascii=False)
        img.ocr_status, img.ocr_error = "done", None
    else:
        img.ocr_status, img.ocr_error = "error", err
    img.ocr_at = datetime.now()
    db.session.commit()
    left = ReportImage.query.filter(ReportImage.ocr_status.in_(("pending", "running"))).count()
    log.warning("截圖 %s（日報 %s）辨識完成：%s，%.1f 秒；佇列剩 %d 張", img.id, img.report_id, rec.get("status"),
                time.time() - t, left)
    return True


def mark_timed_out(db, ReportImage, iid, timeout):
    ReportImage.query.filter_by(id=iid).update(
        {"ocr_status": "error", "ocr_error": f"辨識逾時（超過 {timeout} 秒），已略過；可在截圖分頁按「全部重新辨識」",
         "ocr_at": datetime.now()}, synchronize_session=False)
    db.session.commit()


def _watchdog(app, db, ReportImage, timeout):
    """單張辨識超過 timeout 秒（引擎卡住）：把這張標為失敗，然後結束程序讓 systemd 重新啟動。
    不標失敗的話，重啟後又會卡在同一張。"""
    import os
    import threading

    def loop():
        while True:
            time.sleep(5)
            iid, since = _current["id"], _current["since"]
            if iid is None or time.time() - since < timeout:
                continue
            try:
                with app.app_context():
                    mark_timed_out(db, ReportImage, iid, timeout)
            finally:
                log.error("截圖 %s 辨識超過 %d 秒，標為失敗並重新啟動 OCR 服務", iid, timeout)
                os._exit(3)

    threading.Thread(target=loop, name="ocr-watchdog", daemon=True).start()


def heartbeat(info):
    from . import sysconf

    sysconf.put("ocr_heartbeat", {"at": datetime.now().isoformat(timespec="seconds"), **info})


def run_worker(app, once=False, idle_seconds=5):
    import os

    from . import db
    from .models import ReportImage

    def path_of(img):
        return os.path.join(app.config["UPLOAD_DIR"], str(img.report_id), img.filename)

    with app.app_context():
        if not enabled():
            # 這個專案的文件格式設定檔不做截圖時間辨識：不載入模型（約 1 GB 記憶體），只寫心跳
            log.warning("文件格式設定檔 %s 不做截圖時間辨識，OCR 背景服務閒置", app.config.get("DR_PROFILE"))
            while True:
                heartbeat({"done": 0, "pid": os.getpid(), "disabled": True})
                db.session.commit()
                if once:
                    return
                db.session.remove()
                time.sleep(HEARTBEAT_EVERY)
        sec = warm_up()  # 先載入模型，失敗就直接結束並顯示原因
        log.warning("OCR 背景服務啟動（模型載入 %.1f 秒）", sec)
        if not once:
            _watchdog(app, db, ReportImage, IMAGE_TIMEOUT)
        done, last_hb = 0, 0.0
        while True:
            worked = process_one(db, ReportImage, path_of)
            done += int(worked)
            if time.time() - last_hb >= HEARTBEAT_EVERY:
                heartbeat({"done": done, "pid": os.getpid()})
                db.session.commit()
                last_hb = time.time()
            if not worked:
                if once:
                    return
                db.session.remove()
                time.sleep(idle_seconds)
