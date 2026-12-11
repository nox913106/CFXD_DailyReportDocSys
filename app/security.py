"""登入與工作階段安全（OWASP Top 10：A01 存取控制、A07 身分驗證失敗）。

1. 暴力破解防護：登入失敗依「帳號」與「來源 IP」計數（存在資料庫，所有網頁 worker 共用）。
   超過次數時在檢查密碼之前就擋下，不會送到 AD，避免攻擊者把員工的 AD 帳號鎖住；登入成功清除該帳號的計數。
2. 伺服器端工作階段：cookie 只存隨機 sid，資料庫有一筆 UserSession。
   登出、閒置逾時、超過最長時間、角色或密碼變更時刪除那一筆，偷到的舊 cookie 立刻失效。
3. 登入後導向（next）只接受站內相對路徑，擋掉 //、反斜線、控制字元等開放式重新導向寫法。
"""

import secrets
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import request, session

from . import db, sysconf

SID = "sid"
HOST_VARIANT = "_hv"  # 工作階段建立時的網址種類（naming.host_variant：dom / ip）
MAX_USERNAME = 64
MAX_PASSWORD = 1024
TOUCH_SECONDS = 60  # 最後活動時間每分鐘最多寫一次


def client_ip():
    """真實來源 IP（nginx 後方由 ProxyFix 取 X-Forwarded-For 最後一層，用戶端無法偽造）。"""
    return (request.remote_addr or "?")[:64]


def is_loopback(ip):
    """127.0.0.0/8、::1、::ffff:127.x（本機的健康檢查與 doctor）。遠端用戶端拿不到這樣的 remote_addr：
    nginx 的 $remote_addr 加上 ProxyFix x_for=1 只取最右邊一層。"""
    import ipaddress

    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return False
    mapped = getattr(addr, "ipv4_mapped", None)
    return bool((mapped or addr).is_loopback)


# 後台「登入安全」頁可調整的設定：key → (最小, 最大, 名稱, 單位, 說明)。頁面、儲存檢查、執行時都用這一份範圍
SETTINGS = {
    "login_fail_user": (3, 50, "帳號鎖定門檻", "次", "同一帳號在鎖定時間內失敗達這個次數就暫時鎖定（在送到 AD 之前擋下）"),
    "login_fail_ip": (5, 500, "來源 IP 封鎖門檻", "次",
                      "同一來源 IP 在鎖定時間內失敗達這個次數就暫時封鎖（擋換帳號猜密碼）；公司出口共用一個 IP 時請調高"),
    "login_lock_minutes": (1, 1440, "鎖定時間", "分鐘", "計算失敗次數的時間範圍，也是鎖定多久"),
    "session_idle_minutes": (5, 1440, "閒置登出", "分鐘", "多久沒有操作就要重新登入"),
    "session_max_hours": (1, 168, "最長登入時間", "小時", "登入後最多多久一定要重新登入（不論是否有操作）"),
}


# 平台入口的登入安全頁另外顯示的兩項（存在 sysconf.EXTRA_DEFAULTS；專案的頁面不顯示）
PORTAL_SETTINGS = {
    "portal_grace_seconds": (0, 1800, "入口無法連線時的寬限", "秒",
                             "入口內部服務無法連線時，已登入的專案工作階段還能使用多久（0 = 立即登出；預設 300 秒 = 5 分鐘）"),
    "ticket_ttl_seconds": (10, 60, "進入票有效時間", "秒", "從入口轉到專案的一次性進入票多久內有效（專案端最多接受 60 秒）"),
}


def settings_table():
    """登入安全頁的設定項目：平台入口多了寬限與進入票有效時間。"""
    from . import naming

    return {**SETTINGS, **PORTAL_SETTINGS} if naming.is_portal() else SETTINGS


def setting(key):
    lo, hi = (SETTINGS.get(key) or PORTAL_SETTINGS[key])[:2]
    try:
        return max(lo, min(hi, int(sysconf.get(key))))
    except (TypeError, ValueError):
        return int(sysconf.default(key))


def limits():
    return setting("login_fail_user"), setting("login_fail_ip"), setting("login_lock_minutes")


def _timeouts():
    return timedelta(minutes=setting("session_idle_minutes")), timedelta(hours=setting("session_max_hours"))


# ---------------------------------------------------------------- 暴力破解防護


def blocked(username, ip=None):
    """暫時鎖定中回傳訊息，否則 None。在檢查密碼之前呼叫。
    ip：來源 IP（預設是這個請求的來源；入口內部 API 代專案確認身分時用專案轉來的使用者 IP）。"""
    from .models import LoginFailure

    per_user, per_ip, minutes = limits()
    since = datetime.now() - timedelta(minutes=minutes)
    ip = ip or client_ip()
    if LoginFailure.query.filter(LoginFailure.ip == ip, LoginFailure.at >= since).count() >= per_ip:
        return f"這個來源登入失敗次數過多，請 {minutes} 分鐘後再試。"
    if username and LoginFailure.query.filter(LoginFailure.username == username,
                                              LoginFailure.at >= since).count() >= per_user:
        return f"這個帳號登入失敗次數過多，已暫時鎖定，請 {minutes} 分鐘後再試。"
    return None


def record_failure(username, ip=None):
    from .models import LoginFailure

    now = datetime.now()
    db.session.add(LoginFailure(ip=(ip or client_ip())[:64], username=(username or "")[:MAX_USERNAME], at=now))
    LoginFailure.query.filter(LoginFailure.at < now - timedelta(days=1)).delete(synchronize_session=False)
    db.session.commit()


def clear_failures(username):
    from .models import LoginFailure

    LoginFailure.query.filter_by(username=username).delete(synchronize_session=False)


def active_lockouts():
    """目前被鎖定的帳號與來源：[{kind: 'user'|'ip', value, count, until}]，解除時間早的在前。"""
    from sqlalchemy import func

    from .models import LoginFailure

    per_user, per_ip, minutes = limits()
    since = datetime.now() - timedelta(minutes=minutes)
    out = []
    for kind, col, limit in (("user", LoginFailure.username, per_user), ("ip", LoginFailure.ip, per_ip)):
        rows = (db.session.query(col, func.count(LoginFailure.id), func.min(LoginFailure.at), func.max(LoginFailure.at))
                .filter(LoginFailure.at >= since, col.isnot(None), col != "").group_by(col)
                .having(func.count(LoginFailure.id) >= limit).all())
        for value, count, _first, last in rows:
            out.append({"kind": kind, "value": value, "count": count, "last": last,
                        "until": last + timedelta(minutes=minutes)})
    return sorted(out, key=lambda r: r["until"])


def unlock(kind, value):
    """系統管理員手動解除鎖定：刪除該帳號或來源的失敗紀錄。回傳刪除筆數（呼叫端 commit）。"""
    from .models import LoginFailure

    col = LoginFailure.username if kind == "user" else LoginFailure.ip
    return LoginFailure.query.filter(col == value).delete(synchronize_session=False)


def active_sessions():
    """還有效的工作階段（新到舊）：[(UserSession, User)]。順便清掉已逾時的。"""
    from .models import User, UserSession

    _expire_old(datetime.now())
    return (db.session.query(UserSession, User).join(User, User.id == UserSession.user_id)
            .order_by(UserSession.last_seen.desc()).all())


def session_ref(sid):
    """頁面上用來指認工作階段的代號（不把 sid 本身放進網頁）。"""
    import hashlib

    return hashlib.sha256(sid.encode()).hexdigest()[:16]


def revoke_session(ref):
    """以代號撤銷一個工作階段，回傳被撤銷者的 user_id（找不到 None；呼叫端 commit）。"""
    from .models import UserSession

    for row in UserSession.query.all():
        if session_ref(row.id) == ref:
            db.session.delete(row)
            return row.user_id
    return None


# ---------------------------------------------------------------- 工作階段


def start_session(user, via="local", psid=None, backoffice=False, gver=None, idle_s=None, abs_until=None,
                  grace_s=None):
    """登入：清掉舊的 session 內容（防止 session fixation 沿用登入前的資料），建立新的伺服器端工作階段。

    via="portal"（從平台入口進入）：期限用票上的 idle_s / abs_until，不用本專案的登入設定；psid、gver、grace_s 供每次
    請求向入口確認。via="rescue"（主機救援連結）：只有 abs_until，不延長、不向入口確認。"""
    from .models import UserSession

    csrf = session.get("csrf_token")  # 保留 CSRF token：登入前開著的其他分頁送出表單不會變成「頁面已過期」
    session.clear()
    if csrf:
        session["csrf_token"] = csrf
    sid = secrets.token_hex(32)
    now = datetime.now()
    db.session.add(UserSession(id=sid, user_id=user.id, created_at=now, last_seen=now, ip=client_ip(),
                               user_agent=(request.headers.get("User-Agent") or "")[:200], via=via, psid=psid,
                               backoffice=bool(backoffice), gver=gver, idle_s=idle_s, abs_until=abs_until,
                               grace_s=grace_s, portal_ok_at=now if via == "portal" else None))
    _expire_old(now)
    session[SID] = sid
    # 網址種類（網域或 IP 備援入口）：cookie 被複製到另一種網址時無效（session_valid）
    from .naming import host_variant

    session[HOST_VARIANT] = host_variant()
    return sid


def _expire_old(now):
    from sqlalchemy import func

    from .models import UserSession

    idle, hard = _timeouts()
    local = UserSession.via == "local"
    UserSession.query.filter(local & ((UserSession.last_seen < now - idle) | (UserSession.created_at < now - hard))).delete(
        synchronize_session=False)
    # 入口與救援的工作階段：期限記在每一筆上
    UserSession.query.filter(~local & (UserSession.abs_until < now)).delete(synchronize_session=False)
    UserSession.query.filter(~local & UserSession.idle_s.isnot(None)
                             & (UserSession.last_seen + func.make_interval(0, 0, 0, 0, 0, 0, UserSession.idle_s) < now)
                             ).delete(synchronize_session=False)


def _expired(row, now):
    """這一筆工作階段是否已逾時（依種類）。"""
    via = row.via or "local"
    if via == "local":
        idle, hard = _timeouts()
        return row.last_seen < now - idle or row.created_at < now - hard
    if row.abs_until is None or row.abs_until <= now:
        return True
    if via == "portal" and row.idle_s is not None and row.last_seen < now - timedelta(seconds=row.idle_s):
        return True
    return False


def session_valid(user_id):
    """cookie 的 sid 必須存在、屬於這個使用者、沒有閒置逾時或超過最長時間。順便更新最後活動時間。

    平台入口登入（AUTH_MODE=portal）時：
    - 只接受從入口進入（via=portal）與主機救援連結（via=rescue）的工作階段；
    - via=portal 每次請求向入口確認（每個程序快取 2 秒）：入口說無效（登出、逾時、停用、權限變更）就刪除這一筆，
      g.portal_revoked 讓請求轉回入口重新進入；入口連不上時，在最後一次確認後 grace_s 秒內可繼續使用
      （g.portal_grace_until 顯示提醒），超過時 g.portal_down（503，不刪除這一筆）。"""
    from flask import g

    from .models import UserSession
    from .naming import portal_auth

    from .naming import host_variant

    sid = session.get(SID)
    if not sid:
        g.session_end = "missing"
        return False
    row = db.session.get(UserSession, sid)
    now = datetime.now()
    if row is None or row.user_id != user_id:
        g.session_end = "missing"
        return False
    if (session.get(HOST_VARIANT) or "dom") != host_variant():
        # 網域登入的 cookie 拿到 IP 備援入口（或反過來）：不是瀏覽器正常會做的事（兩種網址的 cookie 分開保存），
        # 視為被複製的 cookie：刪除這個工作階段（原本網址上的登入也一併結束），閘門記「疑似異常連線」
        g.session_end = "host"
        db.session.delete(row)
        db.session.commit()
        session.pop(SID, None)
        if not portal_auth() and not g.get("host_variant_logged"):
            # 入口與本機登入的專案沒有閘門：在這裡記「疑似異常連線」（入口登入的專案由閘門記錄）
            g.host_variant_logged = True
            from . import access_gate

            access_gate.record(access_gate.SUSPICIOUS, client_ip(),
                               access_gate.request_detail(access_gate.SUSPICIOUS, access_gate.END_TEXT["host"]),
                               what=access_gate._what(), force=True)
        return False
    via = row.via or "local"
    portal_mode = portal_auth()
    if _expired(row, now) or (via == "portal" and not portal_mode) or (via == "local" and portal_mode):
        g.session_end = "expired" if _expired(row, now) else "mode"
        db.session.delete(row)
        db.session.commit()
        session.pop(SID, None)
        return False
    g.session_via, g.session_backoffice, g.session_abs_until = via, bool(row.backoffice), row.abs_until
    g.session_psid = row.psid
    if via == "portal" and not _portal_check(row, user_id, now):
        return False
    if (now - row.last_seen).total_seconds() > TOUCH_SECONDS:
        row.last_seen = now
        db.session.commit()
    return True


def _portal_check(row, user_id, now):
    from flask import current_app, g

    from .models import AuditLog, User
    from .portal import client

    user = db.session.get(User, user_id)
    try:
        res = client.check(row.psid, user.portal_uid if user is not None else 0, row.gver)
    except client.PortalUnavailable as e:
        grace = max(0, int(row.grace_s or 0))
        ok_at = row.portal_ok_at or row.created_at
        until = ok_at + timedelta(seconds=grace)
        if grace and now <= until:
            g.portal_grace_until = until
            current_app.logger.warning("入口無法連線（%s），工作階段在寬限期內繼續使用到 %s", e, f"{until:%H:%M}")
            return True
        current_app.logger.warning("入口無法連線（%s），已超過寬限期", e)
        g.portal_down = True
        return False
    if not res["valid"]:
        reason = res["reason"] or "unknown"
        g.portal_revoked = {"bo": bool(row.backoffice), "reason": reason}
        g.session_end = "revoked"
        db.session.add(AuditLog(action="portal_revoke", actor_id=None, target=(user.username if user else "")[:128],
                                detail=f"入口回報工作階段無效：{reason}；來源 {client_ip()}"[:500]))
        db.session.delete(row)
        db.session.commit()
        session.pop(SID, None)
        return False
    # 寬限時間從最後一次寫入的確認時間起算：寫入間隔不超過寬限時間的 1/10（最多 TOUCH_SECONDS），
    # 入口剛停止時至少還有約九成的寬限時間（寬限 30 秒時每 3 秒寫一次）
    grace = int(row.grace_s or 0)
    touch = min(TOUCH_SECONDS, max(1, grace // 10)) if grace > 0 else TOUCH_SECONDS
    if row.portal_ok_at is None or (now - row.portal_ok_at).total_seconds() >= touch:
        row.portal_ok_at = now
        db.session.commit()
    if isinstance(res.get("rev"), int):
        from . import members

        members.note_rev(res["rev"])
    return True


def end_session():
    from .models import UserSession

    sid = session.get(SID)
    if sid:
        UserSession.query.filter_by(id=sid).delete(synchronize_session=False)
        db.session.commit()
    session.clear()


def revoke_user_sessions(user_id):
    """角色、系統管理員身分、密碼變更或停用時：這個人所有裝置都要重新登入（呼叫端 commit）。"""
    from .models import UserSession

    UserSession.query.filter_by(user_id=user_id).delete(synchronize_session=False)


# 還原備份後一律清除：登入中的工作階段（還原的資料裡有備份當時的工作階段，不能因還原而復活）、
# 用過的進入票與救援連結（v5.2.0）
RESTORE_WIPE_TABLES = ("user_session", "entry_ticket", "rescue_token")


def wipe_after_restore(conn):
    """在呼叫端的連線與交易中清除 RESTORE_WIPE_TABLES（還原、SQLite 轉入都呼叫）。回傳清除的工作階段筆數。"""
    from sqlalchemy import text

    n = 0
    for t in RESTORE_WIPE_TABLES:
        r = conn.execute(text(f"DELETE FROM {t}"))
        if t == "user_session":
            n = r.rowcount
    return n


# ---------------------------------------------------------------- 導向


def safe_next(url):
    """只接受站內相對路徑：以單一 / 開頭，沒有反斜線、空白或控制字元（瀏覽器會忽略 tab / 換行，
    「/\\t/evil.com」會變成 //evil.com），解析後沒有 scheme 與主機。不合格回傳 None。"""
    if not url or len(url) > 2048 or not url.startswith("/") or url.startswith("//"):
        return None
    if "\\" in url or any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7F for c in url):
        return None
    parts = urlsplit(url)
    if parts.scheme or parts.netloc:
        return None
    return url


# 權限變小或身分憑證變更時撤銷這個人的工作階段，舊 cookie 立刻失效：
# 角色變更（訪客開通除外）、移除系統管理員、本機密碼變更或停用、帳號改名。
# 自己改自己的密碼時保留目前這一個工作階段。權限變大（開通、指派系統管理員）不必重新登入。
# 平台入口（v5.5.0）：平台管理員有兩個 AD 來源，平台管理員群組（sys_admin）與個別指定（platform_admin）。
# 失去其中一個、另一個仍在時，仍是平台管理員（權限沒有變小），不撤銷；兩個都沒有時撤銷（專案的 platform_admin 一律 false，
# 與 v5.4 相同：移除系統管理員就撤銷）。


def _lost(hist):
    return hist.has_changes() and any(hist.deleted) and not any(hist.added)


def _revoke_needed(st):
    a = st.attrs
    role = a.role.history
    if role.has_changes() and any(old not in (None, "guest") for old in role.deleted):
        return True
    if _lost(a.sys_admin.history) or _lost(a.platform_admin.history):
        obj = st.obj()
        if not (obj.sys_admin or obj.platform_admin or (obj.role == "admin" and obj.password_hash)):
            return True  # 本機緊急帳號取消殘留的個別指定時仍是平台管理員，不撤銷
    return a.password_hash.history.has_changes() or a.username.history.has_changes()


def _on_flush(sess, _ctx, _instances):
    from sqlalchemy import inspect as sa_inspect

    from .models import User, UserSession

    current = session.get(SID) if _has_request() else None
    for obj in list(sess.dirty):
        if isinstance(obj, User) and obj.id is not None and _revoke_needed(sa_inspect(obj)):
            q = UserSession.query.filter(UserSession.user_id == obj.id)
            if current:
                q = q.filter(UserSession.id != current)
            q.delete(synchronize_session=False)


def _has_request():
    from flask import has_request_context

    return has_request_context()


def install():
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    if not event.contains(Session, "before_flush", _on_flush):
        event.listen(Session, "before_flush", _on_flush)


# ---------------------------------------------------------------- 來源檢查（跨站請求）

UNSAFE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
SAME_SITE_FETCH = ("same-origin", "none")


def _origin_of(scheme, host):
    """scheme://host，去掉預設埠（https 的 :443、http 的 :80），與瀏覽器送的 Origin 格式相同。"""
    scheme = (scheme or "").lower()
    host = (host or "").lower()
    default = {"https": ":443", "http": ":80"}.get(scheme)
    if default and host.endswith(default):
        host = host[: -len(default)]
    return f"{scheme}://{host}"


def cross_origin_reason():
    """會改變資料的請求（POST / PUT / PATCH / DELETE）必須來自本站自己的網址：
    - 有 Origin 標頭時必須等於這個請求的 scheme://host（nginx 後方由 ProxyFix 取得 https 與主機名稱）；
    - 沒有 Origin 時，Sec-Fetch-Site 必須沒有或是 same-origin / none（網址列、書籤）。
    同一台主機的其他專案（不同子網域）屬於 same-site 但不是 same-origin，一律擋下。
    Flask-WTF 的 CSRF token 照常檢查，這是多一層防護。回傳拒絕原因；可以通過時回傳 None。"""
    if request.method not in UNSAFE_METHODS:
        return None
    origin = request.headers.get("Origin")
    if request.endpoint == PORTAL_ENTER_ENDPOINT:
        return portal_enter_origin(origin)
    if origin is not None:
        parts = urlsplit(origin.strip())
        if origin.strip().lower() == "null" or not parts.scheme or not parts.netloc:
            return f"Origin {origin[:100]!r} 不是本站"
        if _origin_of(parts.scheme, parts.netloc) != _origin_of(request.scheme, request.host):
            return f"Origin {origin[:100]!r} 不是本站"
        return None
    site = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
    if site and site not in SAME_SITE_FETCH:
        return f"Sec-Fetch-Site={site[:30]}"
    return None


# 唯一接受跨站 POST 的頁面：平台入口送進入票到專案（/portal/enter）。只接受 Origin 完全等於 DR_PORTAL_URL，
# 本站自己、其他專案、沒有 Origin 一律拒絕；這也是專案中唯一不檢查 CSRF token 的頁面（票本身綁定瀏覽器與一次性）
PORTAL_ENTER_ENDPOINT = "portal_entry.enter"


def portal_enter_origin(origin):
    """Origin 是平台入口（DR_PORTAL_URL，比對 scheme://host）時回傳 None，否則回傳原因（access_gate 的允許清單也用）。
    從 IP 備援入口連線（https://<IP>:<連接埠>）時只接受入口的 IP 網址（DR_PORTAL_IP_URL），網域只接受網域的入口。"""
    from .naming import portal_auth, portal_url_here

    want = portal_url_here()
    if not portal_auth() or not want:
        return "沒有使用平台入口登入"
    if origin is None:
        return "沒有 Origin"
    parts = urlsplit(origin.strip())
    if not parts.scheme or not parts.netloc or origin.strip().lower() == "null":
        return f"Origin {origin[:100]!r} 不是平台入口"
    w = urlsplit(want)
    if _origin_of(parts.scheme, parts.netloc) != _origin_of(w.scheme, w.netloc):
        return f"Origin {origin[:100]!r} 不是平台入口"
    return None


def install_origin_check(app):
    """在 CSRF 檢查之前註冊：跨站送來的請求直接 403，不進入任何頁面。"""
    import logging

    log = logging.getLogger("dailyreport.security")

    @app.before_request
    def _same_origin_only():
        reason = cross_origin_reason()
        if reason:
            from flask import abort, g

            log.warning("拒絕跨站請求 %s %s：%s（來源 %s）", request.method, request.path, reason, client_ip())
            g.cross_origin_denied = True  # 403 說明頁（app/errors.py）不讀寫 session、不發 cookie
            abort(403, description="跨站請求已拒絕")
