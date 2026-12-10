"""入口內部 API（rallydrs-portal-api.service，只聽 Unix socket /run/rallydrs-portal/portal.sock）。

wsgi.py 在 DR_PORTAL_API=1（且 DR_KIND=portal）時由 create_app 建立這個應用程式：沒有 ProxyFix、沒有 nginx 權杖、
沒有 cookie、沒有樣板、沒有靜態檔、沒有 CSRF，只有 /v1/*。請求內容最多 4 KB JSON，欄位必須完全符合（多或少都是 400）。

呼叫者是哪個專案由核心回報的對方帳號決定（peer.py，SO_PEERCRED）；沒有任何欄位指定專案代號，
所以專案只看得到自己的成員名單、只能確認 / 登出 / 確認密碼「入口發給自己的進入票」的工作階段（INV-04）。
每個呼叫者一個 token bucket（每秒 50 次、最多累積 200 次），超過回 429。

| 端點 | 內容 | 回應 |
|---|---|---|
| GET /v1/hello | – | {service, version, commit, protocols, project, grace, ticket_ttl} |
| POST /v1/check | {psid, sub, gver} | {valid, reason, gver, rev} |
| GET /v1/members | – | {rev, idle, abs_max_h, epoch, members:[{sub, usr, name, email, kind, role, sa}]} |
| POST /v1/logout | {psid} | {ok} |
| POST /v1/reauth | {psid, username, password, purpose, ip} | {ok} 或 {ok: false, error, minutes} |

不寫入權限、帳號或設定；密碼不寫進任何記錄。
"""

import ipaddress
import json
import threading
import time
from datetime import datetime

from flask import Blueprint, current_app, g, jsonify, request

from .. import db
from . import peer

bp = Blueprint("portal_api", __name__, url_prefix="/v1")

MAX_BODY = 4096
RATE = (50.0, 200.0)  # 每秒補充幾次、最多累積幾次（每個呼叫者、每個 worker 程序）
TOUCH_SECONDS = 60  # 入口工作階段最後活動時間、專案最後連線時間每分鐘最多寫一次
PROTOCOLS = (1,)  # 入口簽發的進入票格式
REAUTH_PURPOSES = {"delete_report": "刪除正式文件", "backup_restore": "還原備份", "backup_delete": "刪除備份",
                   "backup_download": "下載備份"}


class BadRequest(Exception):
    pass


# ---------------------------------------------------------------- 應用程式


def build(app, debug):
    """create_app 的內部 API 分支：資料庫、對方辨識、/v1/*。回傳 app。"""
    from .. import guards, security
    from ..dbcheck import verify_head

    app.config.update(MAX_CONTENT_LENGTH=MAX_BODY, PORTAL_API=True)
    app.config.setdefault("PORTAL_API_RATE", RATE)
    peer.configure(app, debug)
    db.init_app(app)
    guards.install(db)
    security.install()
    from .. import models  # noqa: F401  註冊資料表

    app.register_blueprint(bp)
    app.extensions["portal_api_buckets"] = {"lock": threading.Lock(), "rows": {}}

    def _error(status, code):
        def handler(_e):
            db.session.rollback()
            return jsonify(error=code), status

        return handler

    for status, code in ((400, "bad_request"), (403, "forbidden"), (404, "not_found"), (405, "method_not_allowed"),
                         (413, "too_large"), (429, "rate_limited")):
        app.register_error_handler(status, _error(status, code))

    @app.errorhandler(BadRequest)
    def _bad(e):
        db.session.rollback()
        current_app.logger.info("入口內部 API：%s %s 格式不正確（%s）", request.method, request.path, e)
        return jsonify(error="bad_request"), 400

    @app.errorhandler(Exception)
    def _internal(e):
        from werkzeug.exceptions import HTTPException

        if isinstance(e, HTTPException):
            return jsonify(error=e.name.lower().replace(" ", "_")), e.code
        db.session.rollback()
        current_app.logger.exception("入口內部 API 錯誤：%s %s", request.method, request.path)
        return jsonify(error="internal"), 500

    @app.after_request
    def _headers(resp):
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    if not app.config.get("DR_SKIP_DB_CHECK"):
        with app.app_context():
            verify_head()
    return app


# ---------------------------------------------------------------- 對方與限速


def _allow(key):
    """token bucket：還有額度回傳 True。"""
    rate, burst = current_app.config.get("PORTAL_API_RATE") or RATE
    b = current_app.extensions["portal_api_buckets"]
    now = time.monotonic()
    with b["lock"]:
        rows = b["rows"]
        tokens, at = rows.get(key, (burst, now))
        tokens = min(burst, tokens + (now - at) * rate)
        if tokens < 1:
            rows[key] = (tokens, now)
            return False
        if len(rows) > 1024:  # 呼叫者只有已登記的專案與 root；保險起見限制大小
            rows.clear()
        rows[key] = (tokens - 1, now)
        return True


@bp.before_request
def _peer():
    code, why = peer.resolve(current_app, request.environ)
    if code is None:
        current_app.logger.warning("入口內部 API 拒絕連線：%s（%s %s）", why, request.method, request.path)
        return jsonify(error="forbidden"), 403
    if code is peer.ROOT and request.endpoint != "portal_api.hello":
        current_app.logger.warning("入口內部 API：root 只能呼叫 /v1/hello（%s %s）", request.method, request.path)
        return jsonify(error="forbidden"), 403
    g.peer = None if code is peer.ROOT else code
    if not _allow(code if isinstance(code, str) else "#root"):
        current_app.logger.warning("入口內部 API：%s 請求過多（%s）", g.peer or "root", request.path)
        return jsonify(error="rate_limited"), 429
    if request.args:
        raise BadRequest("不接受網址參數")
    return None


# ---------------------------------------------------------------- 請求內容


def _no_body():
    if request.content_length or request.get_data(cache=False):
        raise BadRequest("這個端點不接受請求內容")


def _body(schema):
    """schema：{欄位: (型別, 最大長度)}。欄位必須完全相同，型別嚴格（bool 不是 int）。"""
    if request.mimetype != "application/json":
        raise BadRequest("Content-Type 必須是 application/json")
    raw = request.get_data(cache=False)
    if len(raw) > MAX_BODY:
        raise BadRequest("內容太大")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BadRequest("不是 UTF-8 JSON") from None
    if not isinstance(data, dict) or set(data) != set(schema):
        raise BadRequest("欄位不符")
    for k, (typ, limit) in schema.items():
        v = data[k]
        if type(v) is not typ:
            raise BadRequest(f"{k} 型別不符")
        if typ is str and (len(v) > limit or "\x00" in v):
            raise BadRequest(f"{k} 太長")
        if typ is int and not 0 <= v < 2 ** 31:
            raise BadRequest(f"{k} 超出範圍")
    return data


# ---------------------------------------------------------------- 共用


def _project():
    from . import registry

    proj = registry.get(g.peer)
    if proj is None:  # 這次請求中登記資料被移除
        from flask import abort

        abort(403)
    return proj


def _touch_project(code, column):
    """portal_project.<column> = 現在（每分鐘最多寫一次；沒有紀錄時建立）。"""
    from sqlalchemy.dialects.postgresql import insert

    from ..models import PortalProject

    now = datetime.now()
    row = db.session.get(PortalProject, code)
    last = getattr(row, column) if row is not None else None
    if last is not None and (now - last).total_seconds() < TOUCH_SECONDS:
        return
    stmt = insert(PortalProject).values(code=code, **{column: now})
    db.session.execute(stmt.on_conflict_do_update(index_elements=[PortalProject.code], set_={column: now}))


def _rev(code):
    from ..models import PortalProject

    row = db.session.get(PortalProject, code)
    return int(row.rev) if row is not None and row.rev else 1


def _issued(psid):
    """這個 psid 曾經有發給呼叫者專案的進入票：回傳入口帳號 id，否則 None。"""
    from ..models import TicketIssue

    if not psid:
        return None
    row = (db.session.query(TicketIssue.user_id).filter(TicketIssue.psid == psid, TicketIssue.project == g.peer)
           .order_by(TicketIssue.issued_at.desc()).first())
    return row[0] if row is not None else None


def _portal_session(psid):
    from ..models import UserSession

    return UserSession.query.filter_by(psid=psid).first()


def _alive(srow, now):
    from .. import security

    return srow is not None and not security._expired(srow, now)


def _audit(action, user, detail):
    from ..models import AuditLog

    db.session.add(AuditLog(action=action, actor_id=user.id if user is not None else None, target=g.peer[:128],
                            detail=detail[:500]))


def _ip(raw):
    """專案轉來的使用者 IP（只用於鎖定計數與稽核）；不是 IP 位址時記為 ?。"""
    try:
        return str(ipaddress.ip_address(raw.strip()))
    except ValueError:
        return "?"


# ---------------------------------------------------------------- 端點


@bp.get("/hello")
def hello():
    _no_body()
    from .. import sysconf
    from ..backup import semver, version

    if "PORTAL_API_VERSION" not in current_app.config:
        try:
            current_app.config["PORTAL_API_VERSION"] = (semver(), (version() or "")[:40])
        except Exception:  # noqa: BLE001
            current_app.config["PORTAL_API_VERSION"] = ("", "")
    v, c = current_app.config["PORTAL_API_VERSION"]
    if g.peer:
        _touch_project(g.peer, "last_hello_at")
    out = {"service": "portal-api", "version": v, "commit": c, "protocols": list(PROTOCOLS), "project": g.peer,
           "grace": sysconf.int_setting("portal_grace_seconds"), "ticket_ttl": sysconf.int_setting("ticket_ttl_seconds")}
    db.session.commit()
    return jsonify(out)


def _check(psid, sub, gver, now):
    """(有效, 原因, 權限版本)。"""
    from ..models import User
    from . import grants

    uid = _issued(psid)
    if uid is None or uid != sub:
        return False, "unknown", None
    user = db.session.get(User, sub)
    if user is None:
        return False, "unknown", None
    if user.disabled_at is not None:
        return False, "disabled", None
    srow = _portal_session(psid)
    if srow is None:
        return False, "logged_out", None
    if srow.user_id != sub:
        return False, "unknown", None
    if not _alive(srow, now):
        return False, "expired", None
    entry = grants.entry_for(user, _project())
    if entry is None:
        return False, "grant_removed", None
    if entry[2] != gver:
        return False, "gver_changed", entry[2]
    if (now - srow.last_seen).total_seconds() > TOUCH_SECONDS:  # 在專案中操作也算入口工作階段的活動
        srow.last_seen = now
    return True, "", entry[2]


@bp.post("/check")
def check():
    data = _body({"psid": (str, 64), "sub": (int, 0), "gver": (int, 0)})
    now = datetime.now()
    valid, reason, gver = _check(data["psid"], data["sub"], data["gver"], now)
    if valid:
        _touch_project(g.peer, "last_check_at")
    out = {"valid": valid, "reason": reason, "gver": gver, "rev": _rev(g.peer)}
    db.session.commit()
    return jsonify(out)


def _epoch():
    """入口帳號編號的世代（seed 產生、還原後更新）；舊的資料庫沒有時在這裡補上。"""
    from .. import sysconf
    from . import grants

    return sysconf.get("portal_uid_epoch") or grants.new_epoch()


@bp.get("/members")
def members():
    """呼叫者專案的成員：有這個專案權限的帳號（沒有停用）＋所有平台緊急帳號（role admin、kind local）。"""
    _no_body()
    from .. import security
    from ..models import PortalGrant, User
    from . import grants

    proj = _project()
    out = []
    for user in User.query.filter(User.role == "admin", User.password_hash.isnot(None), User.disabled_at.is_(None),
                                  ~User.username.contains("#")).order_by(User.id):
        if grants.is_emergency(user):
            out.append({"sub": user.id, "usr": user.username, "name": user.display_name or "",
                        "email": user.email or "", "kind": "local", "role": "admin", "sa": False})
    seen = {m["sub"] for m in out}
    q = (db.session.query(PortalGrant, User).join(User, User.id == PortalGrant.user_id)
         .filter(PortalGrant.project == proj.code, User.disabled_at.is_(None), ~User.username.contains("#"))
         .order_by(User.id))
    for grant, user in q:
        if user.id in seen or grant.role not in proj.grant_roles:
            continue
        out.append({"sub": user.id, "usr": user.username, "name": user.display_name or "", "email": user.email or "",
                    "kind": user.kind or ("local" if user.password_hash else "ad"), "role": grant.role,
                    "sa": proj.effective_sa(grant.role, grant.sys_admin)})
    _touch_project(proj.code, "last_check_at")  # 名單同步也算專案有連線（卡片狀態）
    res = {"rev": _rev(proj.code), "idle": int(security.setting("session_idle_minutes")) * 60,
           "abs_max_h": int(security.setting("session_max_hours")), "epoch": _epoch(), "members": out}
    db.session.commit()
    return jsonify(res)


@bp.post("/logout")
def logout():
    """從專案登出 = 登出入口（所有專案在下一次確認時一併登出）。只接受發給呼叫者專案的 psid。"""
    from ..models import User, UserSession

    data = _body({"psid": (str, 64)})
    uid = _issued(data["psid"])
    if uid is None:
        return jsonify(ok=False)
    n = UserSession.query.filter_by(psid=data["psid"], user_id=uid).delete(synchronize_session=False)
    if n:
        _audit("logout", db.session.get(User, uid), f"從專案 {_project().name} 登出（入口與所有專案一併登出）")
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/reauth")
def reauth():
    """專案的高風險操作確認本人密碼：只能確認 psid（發給呼叫者專案、仍有效）的擁有者本人；與入口登入共用鎖定計數。"""
    from .. import security
    from ..auth import clean_username, verify_password
    from ..models import AuditLog, User

    data = _body({"psid": (str, 64), "username": (str, 256), "password": (str, security.MAX_PASSWORD),
                  "purpose": (str, 32), "ip": (str, 64)})
    if data["purpose"] not in REAUTH_PURPOSES:
        raise BadRequest("purpose 不正確")
    now = datetime.now()
    ip = _ip(data["ip"])
    proj = _project()
    what = f"{proj.name}：{REAUTH_PURPOSES[data['purpose']]}"
    uid = _issued(data["psid"])
    srow = _portal_session(data["psid"]) if uid is not None else None
    user = db.session.get(User, uid) if uid is not None else None
    if user is None or srow is None or srow.user_id != uid or not _alive(srow, now) or user.disabled_at is not None:
        # 入口的工作階段已不存在：不檢查密碼（專案下一次確認時會登出）
        _audit("reauth_fail", user, f"{what}；入口工作階段已失效；來源 {ip}")
        db.session.commit()
        return jsonify(ok=False, error="bad")
    if clean_username(data["username"]) != user.username:
        _audit("reauth_fail", user, f"{what}；帳號不是本人；來源 {ip}")
        db.session.commit()
        return jsonify(ok=False, error="not_self")
    minutes = security.setting("login_lock_minutes")
    if security.blocked(user.username, ip=ip):
        return jsonify(ok=False, error="locked", minutes=minutes)  # 已鎖定：不再送到 AD、不再寫稽核
    try:
        ok = verify_password(user.username, data["password"]) is not None
    except Exception as e:  # noqa: BLE001  AD 無法連線等
        current_app.logger.warning("入口內部 API：身分確認無法完成（%s）", type(e).__name__)
        db.session.rollback()
        _audit("reauth_fail", user, f"{what}；無法驗證密碼（AD 無法連線）；來源 {ip}")
        db.session.commit()
        return jsonify(ok=False, error="unavailable")
    if ok:
        _audit("reauth_ok", user, f"{what}；來源 {ip}")
        db.session.commit()
        return jsonify(ok=True)
    _audit("reauth_fail", user, f"{what}；密碼錯誤；來源 {ip}")
    db.session.commit()
    security.record_failure(user.username, ip=ip)  # 與入口登入共用鎖定計數（commit）
    if security.blocked(user.username, ip=ip):
        db.session.add(AuditLog(action="login_locked", actor_id=None, target=user.username[:128],
                                detail=f"身分確認（專案 {proj.code}）失敗次數過多，暫時鎖定；來源 {ip}"[:500]))
        db.session.commit()
        return jsonify(ok=False, error="locked", minutes=minutes)
    return jsonify(ok=False, error="bad")

