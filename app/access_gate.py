"""直接訪問一律轉到入口（AUTH_MODE=portal 的專案）。

專案網址（https://<專案>.<網域>/ 的任何路徑、任何方法）沒有帶著有效的入口登入時，一律 303 轉到平台入口：
/admin 開頭的路徑到入口的 /admin，其餘到 /login。網址列最後停在乾淨的 https://<網域>/login 或 /admin，
登入後回到原本的頁面（state 存在本專案的 session，路徑只在本專案保存）；入口的登入還有效時直接進入（SSO）。

唯一不需要登入就能到達頁面的請求（_allowed，與 docs/portal.md 相同）：
1. POST /portal/enter，Origin 完全等於入口網址（入口送進入票）
2. GET /portal/enter?g=<入口簽發的進入通行證>
3. /portal/rescue/<token>：主機救援連結有效（未使用、未過期）時
4. /healthz：來源是本機（127.0.0.0/8、::1）
5. 靜態檔與 /favicon.ico：本專案簽發的 session cookie 驗證通過，或只有登入標記但來源 30 天內曾正常進入

每一次被轉走都記稽核（同一來源每 10 分鐘最多一筆，其餘合併；IPv6 以 /64 計）：
- 「疑似異常連線」（suspicious_access）：沒有 cookie、cookie 簽章錯誤、未完成登入的 cookie、只有登入標記但來源 30 天內
  沒有正常進入過（標記是共用的簽章值，可以被複製）
- 「工作階段過期」（session_expired）：有本專案簽發的登入 cookie 但已逾時、已登出或被撤銷；或只有登入標記且來源 30 天內
  曾正常進入（登出或關閉瀏覽器後再開舊連結）
其他網站觸發的請求（跨站表單、圖片等）不寫 session，直接轉到入口的登入頁（不會蓋掉使用者原本的登入 cookie）。

登入標記（<session cookie 名稱>_seen）：不含任何身分資料的簽章值，保留 365 天，登出時不刪除；只用來區分
「曾經登入過的瀏覽器」與「從未登入過的來源」，session cookie 本身仍是瀏覽器關閉即失效。
"""

import ipaddress
import logging
import unicodedata
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import current_app, g, jsonify, redirect, request, session
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import text as sql_text

from . import db, naming, security

log = logging.getLogger("dailyreport.access")

SUSPICIOUS = "suspicious_access"
EXPIRED = "session_expired"
LABELS = {SUSPICIOUS: "疑似異常連線", EXPIRED: "工作階段過期"}

MARK_SUFFIX = "_seen"
MARK_SALT = "rallydrs-seen"
MARK_MAX_AGE = 365 * 86400  # 秒
MARK_VERIFY_AGE = 400 * 86400
WINDOW = timedelta(minutes=10)  # 同一來源 IP、同一種紀錄的合併時間
GLOBAL_CAP = 30  # 每分鐘、每種紀錄最多寫幾筆逐筆紀錄（所有來源合計），其餘只計數在 ip="*"
KEEP = timedelta(days=2)  # gate_hit 保留時間（稽核紀錄本身依稽核保存天數）
ENTRY = "entry_ok"  # gate_hit 中「這個來源曾正常進入」（從入口進入、救援登入、已登入的請求）；不是稽核紀錄
ENTRY_KEEP = timedelta(days=30)
SAMPLE_MAX = 480  # gate_hit.sample：合併期間不同的路徑（"*" 那一筆是不同的來源）
SAMPLE_ITEMS = 8
DOCTOR_HEADER = "X-Rallydrs-Doctor"
STATIC_ENDPOINTS = ("static", "favicon")
JSON_ERROR = "請回入口重新登入"

# security.session_valid 在每個回傳 False 的地方設定 g.session_end
END_TEXT = {
    "missing": "已登出（其他裝置）或已被撤銷",
    "expired": "閒置逾時或超過最長時間",
    "mode": "登入方式已變更",
    "revoked": "入口已撤銷（登出、停用或權限變更）",
    "host": "cookie 屬於另一種網址（網域／IP 備援入口），可能被複製",
}

# 稽核內容不放控制字元、格式字元（改變文字方向、零寬字元）與換行 / 分段字元（看起來像別的路徑或另一筆紀錄）
_UNSAFE_CATS = frozenset(("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn"))


# ---------------------------------------------------------------- cookie 分類（不碰資料庫）


def mark_name():
    return current_app.config["SESSION_COOKIE_NAME"] + MARK_SUFFIX


def _mark_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=MARK_SALT)


def session_class():
    """本專案 session cookie：none / bad / stale / login / anon。"""
    app = current_app
    raw = request.cookies.get(app.config["SESSION_COOKIE_NAME"])
    if raw is None:
        return "none"
    ser = app.session_interface.get_signing_serializer(app)
    if ser is None:
        return "bad"
    try:
        data = ser.loads(raw, max_age=int(app.permanent_session_lifetime.total_seconds()))
    except SignatureExpired:
        return "stale"
    except (BadSignature, ValueError):
        return "bad"
    except Exception:  # noqa: BLE001  （格式異常的內容：當成簽章錯誤）
        return "bad"
    if isinstance(data, dict) and ("_user_id" in data or security.SID in data):
        return "login"
    return "anon"


def mark_class():
    """登入標記 cookie：none / bad / ok。"""
    raw = request.cookies.get(mark_name())
    if raw is None:
        return "none"
    try:
        data = _mark_serializer().loads(raw, max_age=MARK_VERIFY_AGE)
    except (BadSignature, ValueError):
        return "bad"
    except Exception:  # noqa: BLE001
        return "bad"
    return "ok" if isinstance(data, dict) else "bad"


def classify_hit(sess, mark, ip=None):
    """被轉走的請求 → (稽核動作, 原因)。轉址對每一種都相同，只有記錄不同。

    只有登入標記（沒有本專案的登入 cookie）時，標記本身是所有瀏覽器共用的簽章值，可以被複製到其他電腦重送：
    這個來源（IP；IPv6 以 /64 計）30 天內曾正常進入過才記「工作階段過期」，否則記「疑似異常連線」。"""
    if sess == "bad":
        return SUSPICIOUS, "cookie 簽章錯誤"
    if mark == "bad":
        return SUSPICIOUS, "登入標記簽章錯誤"
    if sess == "login" and g.get("session_end") == "host":
        return SUSPICIOUS, END_TEXT["host"]
    if sess == "login":
        return EXPIRED, END_TEXT.get(g.get("session_end") or "missing", END_TEXT["missing"])
    if sess == "stale":
        return EXPIRED, "cookie 已逾期"
    known = known_source(ip or security.client_ip())
    if mark == "ok":
        if known:
            return EXPIRED, "已登出或瀏覽器已關閉"
        return SUSPICIOUS, "有登入標記，但這個來源 30 天內沒有登入過"
    hint = "（這個來源 30 天內曾正常登入）" if known else ""
    if sess == "none":
        return SUSPICIOUS, "沒有 cookie" + hint
    return SUSPICIOUS, "未完成登入的 cookie" + hint


# ---------------------------------------------------------------- 允許清單


def _allowed():
    """不需要登入就能到達頁面的請求（見模組說明）。"""
    ep = request.endpoint
    method = request.method
    if ep == "portal_entry.enter" and method == "POST":
        return security.portal_enter_origin(request.headers.get("Origin")) is None
    if ep == "portal_entry.enter_pass" and method in ("GET", "HEAD"):
        return bool(request.args.get("g"))
    if ep in ("portal_entry.rescue", "portal_entry.rescue_use"):
        from .portal_entry import rescue_valid

        return rescue_valid((request.view_args or {}).get("token"))
    if ep == "healthz":
        return security.is_loopback(security.client_ip())
    return False


def is_doctor_probe():
    """主機 doctor 的檢查（本機 + X-Rallydrs-Doctor: 1）：照常轉走，但不記錄。"""
    return security.is_loopback(security.client_ip()) and request.headers.get(DOCTOR_HEADER) == "1"


def is_cross_site_unattended():
    """其他網站觸發、不是使用者在網址列或連結上開啟的請求（跨站的表單 POST、圖片、iframe、fetch）。

    已登入的瀏覽器在這種請求不會送出 SameSite=Lax 的 session cookie，閘門看到的是「沒有 cookie」：
    這時不能寫入 session（會蓋掉使用者原本的登入 cookie，等於讓其他網站把人登出），只轉到入口的登入頁並記錄。
    瀏覽器送的 Sec-Fetch-*；沒有這些標頭的舊瀏覽器，跨來源的非 GET 以 Origin 判斷。"""
    site = request.headers.get("Sec-Fetch-Site")
    if site is None:
        origin = request.headers.get("Origin")
        if not origin or request.method in ("GET", "HEAD"):
            return False
        return origin.rstrip("/") != request.host_url.rstrip("/")
    if site != "cross-site":
        return False
    mode = request.headers.get("Sec-Fetch-Mode") or "navigate"
    dest = request.headers.get("Sec-Fetch-Dest") or "document"
    return not (request.method in ("GET", "HEAD") and mode == "navigate" and dest == "document")


# ---------------------------------------------------------------- 閘門


def gate():
    """before_request 的第一個（在來源檢查、CSRF、入口確認、所有頁面之前；404 / 405 也會經過）。"""
    if not naming.portal_auth():
        return None
    if _allowed():
        return None
    sess, mark = session_class(), mark_class()
    g.gate_mark = mark
    if request.endpoint in STATIC_ENDPOINTS:
        if sess in ("anon", "login", "stale"):
            return None
        if mark == "ok" and sess == "none" and known_source(security.client_ip()):
            return None
    elif sess == "login":  # 到這裡才讀資料庫（載入使用者並向入口確認）
        from flask_login import current_user

        if current_user.is_authenticated or g.get("portal_down"):
            return None
    bo, nxt = _reentry_target(sess)
    unattended = is_cross_site_unattended()
    if not is_doctor_probe():
        ip = security.client_ip()
        try:
            action, reason = classify_hit(sess, mark, ip)
            if unattended:
                reason += "（跨站請求，可能由其他網站觸發）"
            detail = request_detail(action, reason)
        except Exception:  # noqa: BLE001  紀錄內容出錯也要記下來源，並照常轉走
            log.exception("直接訪問紀錄的內容無法產生")
            action, detail = SUSPICIOUS, f"{LABELS[SUSPICIOUS]}：（紀錄內容無法產生）；來源 {ip}"
        record(action, ip, detail, what=_what(), force=g.get("session_end") == "host")
    return deny(bo=bo, changed=bool(g.get("portal_revoked")), nxt=nxt, nostate=unattended)


def _reentry_target(sess):
    """轉到入口時的 (後台?, 進入後的頁面)。

    - /admin 開頭的路徑以後台身分；工作階段被撤銷或過期時，依原本工作階段是不是後台（session 中的
      FRONT_ONLY 與入口的撤銷資訊），在一般頁面工作的後台使用者重新進入後仍是後台
    - 舊版入口的卡片連結 /portal/start?bo=&next=：依參數（不多繞一次）
    - 舊的登入頁書籤 /login?next=、/admin?next=：進入後到 next"""
    from .models import FRONT_ONLY

    path = request.path
    bo = path.startswith("/admin")
    revoked = g.get("portal_revoked")
    if revoked:
        bo = bo or bool(revoked.get("bo"))
    elif sess == "login" and session.get(FRONT_ONLY) is False:
        bo = True
    if request.method not in ("GET", "HEAD"):
        return bo, ""
    if request.endpoint == "portal_entry.start":
        return request.args.get("bo") == "1", security.safe_next(request.args.get("next") or "") or ""
    if path in ("/login", "/admin", "/admin/"):
        return bo, security.safe_next(request.args.get("next") or "") or ""
    return bo, security.safe_next(request.full_path.rstrip("?")) or ""


def _what():
    """合併紀錄列出的「方法 路徑」（不含查詢字串）。"""
    return f"{clean(request.method, 16)} {clean_path(request.path)}"


def is_background():
    return bool(request.headers.get("X-Requested-With") or request.headers.get("X-Autosave") == "1"
                or request.accept_mimetypes.best == "application/json")


def deny(bo=False, changed=False, nxt=None, nostate=False):
    """回入口：背景請求（fetch / XHR）回 401 JSON（不轉址、不設定 cookie，自動儲存保留輸入的內容）；
    其他一律 303 到入口 /go/<專案>（GET / HEAD 記住原本的頁面，其他方法不重送內容）。
    nostate（其他網站觸發的請求）：不寫 session，直接到入口乾淨的 /login 或 /admin。
    changed：入口撤銷了工作階段；只有非 GET 的操作（內容沒有送出）在進入後顯示「權限已變更，請重新操作」。"""
    from .portal_entry import begin_entry

    g.gate_denied = True
    portal = naming.portal_url_here()  # 從 IP 備援入口連線時轉到入口的 IP 網址（網域與 IP 不混用）
    page = f"{portal}/{'admin' if bo else 'login'}"
    get = request.method in ("GET", "HEAD")
    if is_background():
        g.gate_json = True
        resp = jsonify(ok=False, error=JSON_ERROR, login=page)
        resp.status_code = 401
    elif nostate:
        g.gate_json = True  # 同樣不設定任何 cookie
        resp = redirect(page, 303)
    else:
        if nxt is None:
            nxt = security.safe_next(request.full_path.rstrip("?")) if get else ""
        if nxt in ("/login", "/admin", "/admin/"):  # 舊的登入頁書籤：進入後到預設的首頁
            nxt = ""
        resp = redirect(begin_entry(bo, nxt or "", "changed" if changed and not get else ""), 303)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def set_mark(resp):
    resp.set_cookie(mark_name(), _mark_serializer().dumps({"v": 1}), max_age=MARK_MAX_AGE, path="/", httponly=True,
                    samesite="Lax", secure=bool(current_app.config.get("SESSION_COOKIE_SECURE")))


ENTRY_SESSION_KEY = "_gate_ip"


def ensure_mark(resp):
    """after_request：已登入（入口模式）而瀏覽器還沒有有效的登入標記時補上（升級前就登入的工作階段）；
    進入與救援登入成功時一律重新設定。背景請求的 401 不設定任何 cookie。
    已登入的請求來自新的來源 IP 時記下這個來源（known_source；每個工作階段、每個 IP 一次）。"""
    if g.get("gate_json"):
        session.modified = False
        return resp
    if not naming.portal_auth():
        return resp
    if g.get("gate_set_mark"):
        set_mark(resp)
    user = g.get("_login_user")  # 只看這次請求已經載入的使用者，不為了這裡多讀資料庫
    if user is not None and getattr(user, "is_authenticated", False):
        if not g.get("gate_set_mark") and (g.get("gate_mark") or mark_class()) != "ok":
            set_mark(resp)
        ip = security.client_ip()
        if session.get(ENTRY_SESSION_KEY) != ip:
            note_entry(ip)
            session[ENTRY_SESSION_KEY] = ip
    return resp


# ---------------------------------------------------------------- 記錄


def clean(text, limit):
    """去掉控制、格式（方向、零寬）、換行 / 分段字元後截斷。"""
    text = (text or "")[:limit * 4]
    return "".join(ch for ch in text if unicodedata.category(ch) not in _UNSAFE_CATS)[:limit]


def clean_path(path):
    """只記路徑（不含查詢字串）；救援連結的 token 遮蔽。"""
    p = clean(path, 4096)
    if p.startswith("/portal/rescue/"):
        p = "/portal/rescue/…"
    return p[:160]


def _referer_host():
    try:
        return urlsplit(request.headers.get("Referer") or "").hostname or ""
    except ValueError:  # 格式錯誤的 Referer（例如不成對的 [）
        return ""


def request_detail(action, reason, host=None):
    """稽核內容：不含 cookie、Authorization、表單、票的內容與查詢字串。"""
    ref = clean(_referer_host(), 100) or "—"
    ua = clean(request.headers.get("User-Agent") or "", 120) or "—"
    q = "（含查詢字串）" if request.query_string else ""
    text = (f"{LABELS[action]}：{reason}；{clean(request.method, 16)} {clean_path(request.path)}{q}；"
            f"來源 {security.client_ip()}{self_note(security.client_ip())}；瀏覽器 {ua}；來自 {ref}")
    if host:
        text += f"；主機 {clean(host, 100)}"
    if naming.via_ip():  # DNS 失效時的 IP 備援入口（https://<IP>:<連接埠>/）
        text += f"；經 IP 備援入口 {naming.ip_url()}"
    return text[:500]


def source_key(ip):
    """節流與「曾正常進入」以這個鍵計：IPv4 位址本身；IPv6 以 /64（同一個網段可以輪換大量位址）。"""
    ip = (ip or "?").strip()[:64]
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "?" if ip in ("", "*") else ip
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        return str(mapped)
    if addr.version == 6:
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


def _lock(*parts):
    """交易內的 advisory lock（同一來源、同一種紀錄的計數依序進行，多個網頁服務程序同時寫也不重複、不漏算）。"""
    if db.session.get_bind().dialect.name == "postgresql":
        db.session.execute(sql_text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": ":".join(("gate",) + parts)})


def _add_sample(row, whats, prefix=""):
    """合併期間不同的路徑（或來源）：最多 SAMPLE_ITEMS 項、SAMPLE_MAX 字。"""
    items = [x for x in (row.sample or "").split("\n") if x]
    for what in whats if isinstance(whats, (list, tuple)) else [whats]:
        what = clean(f"{prefix}{what or ''}".strip(), 160)
        if not what or what in items or len(items) >= SAMPLE_ITEMS:
            continue
        if len("\n".join(items + [what])) > SAMPLE_MAX:
            break
        items.append(what)
    row.sample = "\n".join(items)


def _open_row(key, action, now):
    from .models import GateHit

    return (GateHit.query.filter(GateHit.ip == key, GateHit.action == action, GateHit.window_start > now - WINDOW,
                                 GateHit.flushed.is_(False))
            .order_by(GateHit.window_start.desc()).with_for_update().first())


def record(action, ip, detail, now=None, what=None, count=1, force=False):
    """寫一筆稽核（節流）：同一來源（source_key）、同一種紀錄 10 分鐘內只寫第一筆，其餘累計（含不同的路徑）；
    同一種紀錄所有來源合計每分鐘超過 GLOBAL_CAP 筆時只累計在 ip="*"（含來源與路徑的樣本）。
    what：「方法 路徑」（或清單）；count：一次記幾次（未知子網域的記錄檔一輪合併讀入）。用自己的短交易，失敗不影響回應。回傳是否寫了稽核。
    force：不節流、一定寫一筆（被複製的 cookie：每個有效的工作階段最多一次，因為第一次就刪除了工作階段）。"""
    from .models import AuditLog, GateHit

    now = now or datetime.now()
    ip = (ip or "?")[:64]
    key = source_key(ip)
    count = max(1, int(count))
    if force:
        try:
            db.session.add(AuditLog(action=action, actor_id=None, target=ip, detail=(detail or "")[:500], created_at=now))
            db.session.commit()
            return True
        except Exception:  # noqa: BLE001
            db.session.rollback()
            log.exception("寫入直接訪問紀錄失敗（%s %s）", action, ip)
            return False
    try:
        _lock(action, key)
        row = _open_row(key, action, now)
        if row is not None:
            row.suppressed += count
            row.last_at = max(row.last_at, now)
            _add_sample(row, what, f"{ip} " if key != ip else "")
            db.session.commit()
            return False
        recent = GateHit.query.filter(GateHit.action == action, GateHit.window_start > now - timedelta(seconds=60),
                                      GateHit.ip != "*").count()
        if recent >= GLOBAL_CAP:
            _lock(action, "*")
            star = _open_row("*", action, now)
            if star is None:
                star = GateHit(ip="*", action=action, window_start=now, last_at=now, suppressed=0, sample="")
                db.session.add(star)
            star.suppressed += count
            star.last_at = max(star.last_at, now)
            _add_sample(star, what or "", f"{ip} ")
            db.session.commit()
            return False
        db.session.add(AuditLog(action=action, actor_id=None, target=ip, detail=(detail or "")[:500], created_at=now))
        hit = GateHit(ip=key, action=action, window_start=now, last_at=now, suppressed=count - 1, sample="")
        _add_sample(hit, what, f"{ip} " if key != ip else "")
        db.session.add(hit)
        db.session.commit()
        return True
    except Exception:  # noqa: BLE001
        db.session.rollback()
        log.exception("寫入直接訪問紀錄失敗（%s %s）", action, ip)
        return False


def note_entry(ip, now=None):
    """這個來源（source_key）正常進入了本專案（從入口進入、救援登入、已登入的請求）：30 天內有效。"""
    from .models import GateHit

    now = now or datetime.now()
    key = source_key(ip)
    try:
        _lock(ENTRY, key)
        row = GateHit.query.filter_by(ip=key, action=ENTRY).order_by(GateHit.id.desc()).first()
        if row is None:
            db.session.add(GateHit(ip=key, action=ENTRY, window_start=now, last_at=now, suppressed=0, flushed=True,
                                   sample=""))
        else:
            row.last_at = now
        db.session.commit()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        log.exception("寫入正常進入的來源失敗（%s）", ip)


def known_source(ip, now=None):
    """這個來源 30 天內曾正常進入過本專案。"""
    from .models import GateHit

    now = now or datetime.now()
    try:
        return GateHit.query.filter(GateHit.ip == source_key(ip), GateHit.action == ENTRY,
                                    GateHit.last_at > now - ENTRY_KEEP).first() is not None
    except Exception:  # noqa: BLE001
        db.session.rollback()
        return False


def self_ips():
    """本主機自己的位址（IP 備援網址的 IP、本機迴路）：驗收腳本、健康檢查等從主機本身送出的請求。"""
    from urllib.parse import urlsplit

    out = {"127.0.0.1", "::1"}
    for u in (naming.ip_url(), naming.portal_ip_url()):
        try:
            h = urlsplit(u).hostname if u else None
        except ValueError:
            h = None
        if h:
            out.add(h)
    return out


def self_note(ip):
    """來源是本主機時加註（例如驗收腳本、健康檢查），避免誤以為沒有記到真正的來源。"""
    try:
        return "（本主機）" if ip in self_ips() else ""
    except Exception:  # noqa: BLE001 — 只是加註
        return ""


def flush(now=None):
    """維護服務每輪：視窗已結束、有累計次數的補一筆合併紀錄（列出合併期間不同的路徑或來源）；
    清除 2 天前的節流資料（正常進入的來源保留 30 天）。回傳寫入筆數。"""
    from .models import AuditLog, GateHit

    now = now or datetime.now()
    rows = (GateHit.query.filter(GateHit.action.in_(tuple(LABELS)), GateHit.window_start <= now - WINDOW,
                                 GateHit.suppressed > 0, GateHit.flushed.is_(False))
            .order_by(GateHit.id).with_for_update().all())
    for r in rows:
        label = LABELS.get(r.action, r.action)
        span = f"{r.window_start:%H:%M}～{r.last_at:%H:%M}"
        sample = "、".join(x for x in (r.sample or "").split("\n") if x)
        if r.ip == "*":
            detail = f"{label}：超過每分鐘上限，另有 {r.suppressed} 次未逐筆記錄（{span}）"
            if sample:
                detail += f"；來源與路徑（部分）：{sample}"
        else:
            detail = f"{label}（合併記錄）：來源 {r.ip}{self_note(r.ip)} 在 {span} 另有 {r.suppressed} 次"
            if sample:
                detail += f"；路徑：{sample}"
        db.session.add(AuditLog(action=r.action, actor_id=None, target=r.ip, detail=detail[:500], created_at=now))
        r.flushed = True
    GateHit.query.filter(GateHit.action != ENTRY, GateHit.window_start < now - KEEP).delete(synchronize_session=False)
    GateHit.query.filter(GateHit.action == ENTRY, GateHit.last_at < now - ENTRY_KEEP).delete(synchronize_session=False)
    db.session.commit()
    return len(rows)


def suspicious_summary(now=None, hours=24):
    """健康檢查：過去 hours 小時「疑似異常連線」的次數與最多的來源 [(ip, 次數)]（含合併的次數）。"""
    from sqlalchemy import func

    from .models import GateHit

    now = now or datetime.now()
    rows = (db.session.query(GateHit.ip, func.sum(GateHit.suppressed), func.count(GateHit.id))
            .filter(GateHit.action == SUSPICIOUS, GateHit.window_start >= now - timedelta(hours=hours))
            .group_by(GateHit.ip).all())
    total, per_ip = 0, []
    for ip, sup, n in rows:
        hits = int(sup or 0) + (0 if ip == "*" else int(n or 0))  # "*" 那一筆只記被略過的次數
        total += hits
        if ip != "*":
            per_ip.append((ip, hits))
    per_ip.sort(key=lambda x: (-x[1], x[0]))
    return total, per_ip


def health_item(out, group, name):
    """「疑似異常連線」健康檢查項目（doctor._item 格式）。"""
    from .doctor import _item

    total, per_ip = suspicious_summary()
    if not total:
        _item(out, group, name, "ok", "過去 24 小時沒有")
        return
    top = "、".join(f"{ip}（{n} 次）" if i == 0 else ip for i, (ip, n) in enumerate(per_ip[:3]))
    _item(out, group, name, "warn", f"過去 24 小時 {total} 次" + (f"；來源：{top}" if top else ""),
          "到 稽核紀錄 篩選「疑似異常連線」查看路徑與時間；若是公司內部掃描或監控，請洽網管排除；來源不明請封鎖該 IP 或通報資安")
