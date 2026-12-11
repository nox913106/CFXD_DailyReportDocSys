"""專案端：從平台入口進入（AUTH_MODE=portal）與主機救援連結。

- GET  /portal/start?next=&bo=   產生這個瀏覽器的 state（存在本專案的 session），轉到入口 /go/<專案>?n=<sha256(state)>
- POST /portal/enter            入口送來的進入票（表單欄位 t）。專案中唯一接受跨站 POST（只限 DR_PORTAL_URL）、
                                不檢查 CSRF token 的頁面；票本身一次性、30 秒內有效、綁定這個瀏覽器的 state
- GET  /portal/rescue/<token>   主機救援連結的確認頁（不消耗連結）
- POST /portal/rescue/<token>   使用救援連結（同站、CSRF），只能用一次；ldap 模式也可以用

驗證順序見 app/portal/tickets.py 與 SPEC §6.4；任何一步失敗都顯示「登入連結無效或已過期」並記稽核 portal_reject
（同一來源 IP、同一原因每分鐘最多一筆，其餘只記在程式紀錄）。
"""

import hashlib
import logging
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import login_user
from sqlalchemy.exc import IntegrityError

from . import db, members, naming, security
from .models import FRONT_ONLY, REVIEWER_ROLES, AuditLog, EntryTicket, RescueToken, User, UserSession
from .portal import tickets

log = logging.getLogger("dailyreport.portal")

bp = Blueprint("portal_entry", __name__, url_prefix="/portal")

STATE_KEY = "portal_state"
STATE_MAX_AGE = 600  # 秒：從 /portal/start 到入口送回票，最多 10 分鐘（含在入口登入）
REJECT_TEXT = "登入連結無效或已過期，請回入口重新進入。"
RESCUE_HOST_USER = "rescue#host"
RESCUE_MAX_MINUTES = 60
RESCUE_DEFAULT_MINUTES = 10
CHANGED_TEXT = "權限已變更，請重新操作。"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def notice(title, message, button=None, status=400):
    """簡單的說明頁（進入票無效、入口無法使用、救援連結無效）。button = (文字, 網址)。"""
    return render_template("notice.html", title=title, message=message, button=button), status


def _back_to_portal():
    url = naming.portal_url()
    return ("回入口", url + "/") if url else None


# ---------------------------------------------------------------- 進入


@bp.get("/start")
def start():
    """開始進入：state 存在本專案的 session（瀏覽器綁定），票上只有它的雜湊。"""
    if not naming.portal_auth():
        abort(404)
    bo = request.args.get("bo") == "1"
    state = tickets.new_state()
    session[STATE_KEY] = {"s": state, "next": security.safe_next(request.args.get("next") or ""), "bo": bo,
                          "at": int(time.time()), "why": "changed" if request.args.get("why") == "changed" else ""}
    query = urlencode({"n": tickets.nonce_for(state), "bo": "1" if bo else "0"})
    return redirect(f"{naming.portal_url()}/go/{naming.project()}?{query}", 303)


def _reject(code, detail=""):
    ip = security.client_ip()
    log.warning("拒絕入口進入票：%s %s（來源 %s）", code, detail[:200], ip)
    db.session.rollback()
    if code == "user":  # 帳號連結衝突：請維護服務同步成員名單（入口還原或重新安裝後依帳號名稱重新連結）
        members.request_sync()
        db.session.commit()
    target = f"{code} {ip}"[:128]
    recent = AuditLog.query.filter(AuditLog.action == "portal_reject", AuditLog.target == target,
                                   AuditLog.created_at >= datetime.now() - timedelta(minutes=1)).first()
    if recent is None:
        db.session.add(AuditLog(action="portal_reject", actor_id=None, target=target,
                                detail=f"入口登入連結無效（{code}）；來源 {ip}"[:500]))
        db.session.commit()
    return notice("登入連結無效", REJECT_TEXT, _back_to_portal())


@bp.post("/enter")
def enter():
    if not naming.portal_auth():
        abort(404)
    st = session.pop(STATE_KEY, None)  # state 只能用一次，不論結果
    if not isinstance(st, dict) or time.time() - int(st.get("at") or 0) > STATE_MAX_AGE:
        st = {}
    cfg = current_app.config
    try:
        try:
            keys = tickets.load_pubkeys(cfg.get("DR_PORTAL_PUBKEY_FILE"))
        except tickets.KeyFileError as e:
            current_app.logger.error("入口公鑰檔無法使用：%s", e)
            raise tickets.TicketError("kid", str(e)) from None
        from .backup import install_id

        claims = tickets.verify(request.form.get("t") or "", keys, iss=naming.portal_url(),
                                aud=cfg["DR_PROJECT"], iid=install_id())
        tickets.check_nonce(claims, st.get("s"))
        tickets.check_roles(claims)
        try:
            member = members.from_claims(claims)
        except ValueError as e:
            raise tickets.TicketError("claims", str(e)) from None
        # 一次性：與工作階段在同一個交易中寫入；同一張票第二次送來時主鍵衝突
        db.session.add(EntryTicket(jti=claims["jti"], exp=datetime.fromtimestamp(claims["exp"])))
        try:
            db.session.flush()
        except IntegrityError:
            raise tickets.TicketError("replay") from None
        old = session.get(security.SID)
        if old:  # 這個瀏覽器原本的工作階段（重新進入或換帳號）
            UserSession.query.filter_by(id=old).delete(synchronize_session=False)
            session.pop(security.SID, None)
        user, info = members.apply_member(member, source="ticket")
        if user is None:
            raise tickets.TicketError("user", info.get("conflict") or "")
        db.session.flush()
    except tickets.TicketError as e:
        return _reject(e.code, e.detail)
    bo = bool(claims["bo"])
    now = datetime.now()
    security.start_session(user, via="portal", psid=claims["psid"], backoffice=bo, gver=claims["gver"],
                           idle_s=claims["idle"] or None, abs_until=datetime.fromtimestamp(claims["abs"]),
                           grace_s=claims["grace"])
    user.last_login = now
    sa = members._effective_sa(claims["role"], claims["sa"])
    db.session.add(AuditLog(
        action="portal_enter", actor_id=user.id, target=user.username[:128],
        detail=(f"從入口進入：{members.role_label(claims['role'])}{'・系統管理員' if sa else ''}；"
                f"{'後台' if bo else '一般'}；{'平台緊急帳號' if claims['amr'] == 'local' else 'AD'}；"
                f"psid {claims['psid'][:8]}…；jti {_sha(claims['jti'])[:32]}；來源 {security.client_ip()}")[:500]))
    db.session.commit()
    login_user(user)
    session[FRONT_ONLY] = not bo
    if st.get("why") == "changed":
        flash(CHANGED_TEXT, "warn")
    target = security.safe_next(st.get("next") or "") if bool(st.get("bo")) == bo else None
    return redirect(target or _entry_home(user, bo), 303)


def _entry_home(user, bo):
    """從入口卡片進入、沒有指定頁面時的落點：「後台」→ 系統管理員到系統設定、其他後台身分到日報清單（待審核在最上面）；
    「進入」→ 戰情室。"""
    if not bo:
        return url_for("views.warroom")
    return url_for("settings.index") if user.is_admin else url_for("views.index")


def reenter(bo=False, changed=False):
    """沒有（或失去）本專案的工作階段：回入口重新進入。GET 帶回目前頁面；POST 不重送，顯示「權限已變更」；
    背景請求（JSON / XHR）回 401。"""
    from flask import jsonify

    if (request.headers.get("X-Requested-With") or request.headers.get("X-Autosave") == "1"
            or request.accept_mimetypes.best == "application/json"):
        return jsonify(ok=False, error="請回入口重新進入"), 401
    args = {"bo": "1" if bo else "0"}
    if request.method == "GET":
        args["next"] = request.full_path.rstrip("?")
    elif changed:
        args["why"] = "changed"
    return redirect(url_for("portal_entry.start", **args), 303)


# ---------------------------------------------------------------- 主機救援連結


def create_rescue_link(username=None, admin=False, minutes=RESCUE_DEFAULT_MINUTES, issued_by=""):
    """產生一次性的救援連結（主機以 root 執行 flask rescue-link）。回傳 (網址或路徑, RescueToken, User)。
    資料庫只存 SHA-256；連結只顯示這一次。"""
    if not 1 <= int(minutes) <= RESCUE_MAX_MINUTES:
        raise ValueError(f"有效時間必須是 1～{RESCUE_MAX_MINUTES} 分鐘")
    if username:
        user = User.query.filter_by(username=username).first()
        if user is None or user.role == "guest" or "#" in user.username:
            raise ValueError(f"找不到帳號 {username}，或這個帳號在本專案沒有權限（訪客）")
        if naming.is_portal() and not user.is_admin:  # 平台入口：只能以平台管理員身分救援登入
            raise ValueError(f"{username} 不是平台管理員")
    else:
        user = User.query.filter_by(username=RESCUE_HOST_USER).first()
        if user is None:
            user = User(username=RESCUE_HOST_USER, display_name="主機救援登入")
            db.session.add(user)
        user.set_role("admin")
    db.session.flush()
    bo = bool(admin) and (user.role in REVIEWER_ROLES or user.is_admin)
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    row = RescueToken(token_hash=_sha(token), user_id=user.id, backoffice=bo, minutes=int(minutes), created_at=now,
                      expires_at=now + timedelta(minutes=int(minutes)), issued_by=(issued_by or "")[:64])
    db.session.add(row)
    db.session.add(AuditLog(action="rescue_link", actor_id=None, target=user.username[:128],
                            detail=(f"產生救援連結：{'後台' if bo else '一般'}，{int(minutes)} 分鐘內有效；"
                                    f"主機使用者 {issued_by or '?'}")[:500]))
    db.session.commit()
    base = (current_app.config.get("PUBLIC_URL") or "").rstrip("/")
    return f"{base}/portal/rescue/{token}", row, user


def _usable(token):
    if not token or len(token) > 128:
        return None
    row = db.session.get(RescueToken, _sha(token))
    if row is None or row.used_at is not None or row.expires_at is None or row.expires_at <= datetime.now():
        return None
    return row


def _rescue_invalid():
    return notice("救援連結無效", "救援連結無效、已經使用過或已過期。請洽主機管理員重新產生。")


@bp.get("/rescue/<token>")
def rescue(token):
    """確認頁：不消耗連結（郵件或聊天軟體預覽連結時不會用掉）。"""
    row = _usable(token)
    if row is None:
        return _rescue_invalid()
    user = db.session.get(User, row.user_id)
    return render_template("rescue_confirm.html", row=row, who=user.name if user else "?", token=token)


@bp.post("/rescue/<token>")
def rescue_use(token):
    if not token or len(token) > 128:
        return _rescue_invalid()
    now = datetime.now()
    n = (RescueToken.query.filter(RescueToken.token_hash == _sha(token), RescueToken.used_at.is_(None),
                                  RescueToken.expires_at > now)
         .update({"used_at": now}, synchronize_session=False))
    if n != 1:
        db.session.rollback()
        return _rescue_invalid()
    row = db.session.get(RescueToken, _sha(token))
    user = db.session.get(User, row.user_id)
    if user is None:
        db.session.rollback()
        return _rescue_invalid()
    old = session.get(security.SID)
    if old:
        UserSession.query.filter_by(id=old).delete(synchronize_session=False)
    bo = bool(row.backoffice)
    until = now + timedelta(minutes=min(RESCUE_MAX_MINUTES, max(1, int(row.minutes or RESCUE_DEFAULT_MINUTES))))
    security.start_session(user, via="rescue", backoffice=bo, abs_until=until)
    user.last_login = now
    db.session.add(AuditLog(action="rescue_login", actor_id=user.id, target=user.username[:128],
                            detail=(f"救援登入：{'後台' if bo else '一般'}，{until:%H:%M} 自動登出；"
                                    f"連結由 {row.issued_by or '?'} 產生；來源 {security.client_ip()}")[:500]))
    from . import sysconf, teams

    if sysconf.get("portal_alert_teams") and teams.webhook():
        teams.enqueue_text("主機救援登入", f"{naming.project_name()}：{user.name} 以主機救援連結登入"
                                         f"（{'後台' if bo else '一般'}），{until:%H:%M} 自動登出。")
    db.session.commit()
    login_user(user)
    session[FRONT_ONLY] = not bo

    return redirect(_entry_home(user, bo), 303)
