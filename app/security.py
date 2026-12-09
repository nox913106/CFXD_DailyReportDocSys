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
MAX_USERNAME = 64
MAX_PASSWORD = 1024
TOUCH_SECONDS = 60  # 最後活動時間每分鐘最多寫一次


def client_ip():
    """真實來源 IP（nginx 後方由 ProxyFix 取 X-Forwarded-For 最後一層，用戶端無法偽造）。"""
    return (request.remote_addr or "?")[:64]


# 後台「登入安全」頁可調整的設定：key → (最小, 最大, 名稱, 單位, 說明)。頁面、儲存檢查、執行時都用這一份範圍
SETTINGS = {
    "login_fail_user": (3, 50, "帳號鎖定門檻", "次", "同一帳號在鎖定時間內失敗達這個次數就暫時鎖定（在送到 AD 之前擋下）"),
    "login_fail_ip": (5, 500, "來源 IP 封鎖門檻", "次",
                      "同一來源 IP 在鎖定時間內失敗達這個次數就暫時封鎖（擋換帳號猜密碼）；公司出口共用一個 IP 時請調高"),
    "login_lock_minutes": (1, 1440, "鎖定時間", "分鐘", "計算失敗次數的時間範圍，也是鎖定多久"),
    "session_idle_minutes": (5, 1440, "閒置登出", "分鐘", "多久沒有操作就要重新登入"),
    "session_max_hours": (1, 168, "最長登入時間", "小時", "登入後最多多久一定要重新登入（不論是否有操作）"),
}


def setting(key):
    lo, hi = SETTINGS[key][:2]
    try:
        return max(lo, min(hi, int(sysconf.get(key))))
    except (TypeError, ValueError):
        return int(sysconf.DEFAULTS[key])


def limits():
    return setting("login_fail_user"), setting("login_fail_ip"), setting("login_lock_minutes")


def _timeouts():
    return timedelta(minutes=setting("session_idle_minutes")), timedelta(hours=setting("session_max_hours"))


# ---------------------------------------------------------------- 暴力破解防護


def blocked(username):
    """暫時鎖定中回傳訊息，否則 None。在檢查密碼之前呼叫。"""
    from .models import LoginFailure

    per_user, per_ip, minutes = limits()
    since = datetime.now() - timedelta(minutes=minutes)
    ip = client_ip()
    if LoginFailure.query.filter(LoginFailure.ip == ip, LoginFailure.at >= since).count() >= per_ip:
        return f"這個來源登入失敗次數過多，請 {minutes} 分鐘後再試。"
    if username and LoginFailure.query.filter(LoginFailure.username == username,
                                              LoginFailure.at >= since).count() >= per_user:
        return f"這個帳號登入失敗次數過多，已暫時鎖定，請 {minutes} 分鐘後再試。"
    return None


def record_failure(username):
    from .models import LoginFailure

    now = datetime.now()
    db.session.add(LoginFailure(ip=client_ip(), username=(username or "")[:MAX_USERNAME], at=now))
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


def start_session(user):
    """登入：清掉舊的 session 內容（防止 session fixation 沿用登入前的資料），建立新的伺服器端工作階段。"""
    from .models import UserSession

    csrf = session.get("csrf_token")  # 保留 CSRF token：登入前開著的其他分頁送出表單不會變成「頁面已過期」
    session.clear()
    if csrf:
        session["csrf_token"] = csrf
    sid = secrets.token_hex(32)
    now = datetime.now()
    db.session.add(UserSession(id=sid, user_id=user.id, created_at=now, last_seen=now, ip=client_ip(),
                               user_agent=(request.headers.get("User-Agent") or "")[:200]))
    _expire_old(now)
    session[SID] = sid
    return sid


def _expire_old(now):
    from .models import UserSession

    idle, hard = _timeouts()
    UserSession.query.filter((UserSession.last_seen < now - idle) | (UserSession.created_at < now - hard)).delete(
        synchronize_session=False)


def session_valid(user_id):
    """cookie 的 sid 必須存在、屬於這個使用者、沒有閒置逾時或超過最長時間。順便更新最後活動時間。"""
    from .models import UserSession

    sid = session.get(SID)
    if not sid:
        return False
    row = db.session.get(UserSession, sid)
    now = datetime.now()
    if row is None or row.user_id != user_id:
        return False
    idle, hard = _timeouts()
    if row.last_seen < now - idle or row.created_at < now - hard:
        db.session.delete(row)
        db.session.commit()
        session.pop(SID, None)
        return False
    if (now - row.last_seen).total_seconds() > TOUCH_SECONDS:
        row.last_seen = now
        db.session.commit()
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


def _revoke_needed(st):
    a = st.attrs
    role = a.role.history
    if role.has_changes() and any(old not in (None, "guest") for old in role.deleted):
        return True
    adm = a.sys_admin.history
    if adm.has_changes() and any(adm.deleted) and not any(adm.added):
        return True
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


def install_origin_check(app):
    """在 CSRF 檢查之前註冊：跨站送來的請求直接 403，不進入任何頁面。"""
    import logging

    log = logging.getLogger("dailyreport.security")

    @app.before_request
    def _same_origin_only():
        reason = cross_origin_reason()
        if reason:
            from flask import abort

            log.warning("拒絕跨站請求 %s %s：%s（來源 %s）", request.method, request.path, reason, client_ip())
            abort(403, description="跨站請求已拒絕")
