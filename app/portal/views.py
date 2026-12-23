"""入口端頁面：專案卡片（登入後的第一頁）、進入專案（/go/<專案>）、帳號管理、專案、代理權限總覽。

進入專案（SPEC §7.1）：專案（app/access_gate.py）產生這個瀏覽器的 state，轉到 /go/<專案>?n=<sha256(state)>&bo=；
入口確認登入與權限後簽發一次性的進入票，用自動送出的表單（POST）送到專案的 /portal/enter。票不出現在網址中。
入口的卡片、後台連結與 Teams 連結是 /go/<專案>?bo=[&to=<專案內的路徑>]（沒有 n）：入口簽發 60 秒內有效、一次性的
進入通行證，轉到專案的 /portal/enter?g=<通行證>，專案建立 state 後再轉回 /go/<專案>?n=…。

沒有登入時 /go 記住要去的專案（login_return，只記專案代號、nonce 與專案內的路徑，不記任何網址），轉到乾淨的
/login 或 /admin；登入後回到 /go（auth.py）。入口不保存也不回傳任何絕對網址：專案網址一律來自登記資料。
"""

import re
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

from flask import (Blueprint, abort, current_app, flash, g, make_response, redirect, render_template, request, send_file, session,
                   url_for)
from flask_login import current_user
from sqlalchemy import text as sql_text

from .. import ai_providers as prov
from .. import db, hostreport, naming, security, sysconf
from ..models import (FRONT_ONLY, AuditLog, HostAnalysis, PortalGrant, PortalProject, TicketIssue, User,
                      UserSession)
from . import grants, logos, registry, tickets

bp = Blueprint("portal", __name__)

STALE_MINUTES = 10  # 入口登入的專案超過這麼久沒有連線：卡片顯示「狀態未知」
NO_ACCESS = "你沒有此專案的權限，請洽平台管理員。"
NO_BO = "你在此專案沒有後台權限。"
NOT_PORTAL = "此專案尚未改用入口登入"
INCOMPATIBLE = "此專案版本與入口不相容，請洽平台管理員。"
NO_IP_URL = "此專案還沒有 IP 備援網址，請改用網域的入口進入，或請主機管理員執行 sudo rallydrs ip-access on。"
RETURN_KEY = "login_return"  # 登入後要回去的地方（{k: go|path, …}），見 auth._take_return
RETURN_MAX_AGE = 540  # 秒：比專案 state 的 10 分鐘短，過期後登入落在卡片頁
MAX_TO = 512
PASS_AUDIT_KEY = "pass_at"  # {專案: 時間}：剛簽發進入通行證時，接著的 /go?n= 不再重複寫 project_enter


def new_psid():
    """入口工作階段給專案的公開代號（不是 cookie 的 sid）。"""
    return secrets.token_urlsafe(24)


def _notice(title, message, button=None, status=400, buttons=None, details=None):
    return render_template("notice.html", title=title, message=message, button=button, buttons=buttons,
                           details=details), status


def remember_path(path):
    """登入後回到入口的這一頁（只接受站內相對路徑）。"""
    nxt = security.safe_next(path or "")
    if nxt:
        session[RETURN_KEY] = {"k": "path", "path": nxt, "at": int(time.time())}


def _is_platform_admin():
    return bool(getattr(current_user, "is_authenticated", False) and current_user.is_admin)


def _require_platform_admin():
    """入口後台頁：平台管理員（以後台身分登入）；未登入到後台登入頁，其他人見 back_office_denied。"""
    if not current_user.is_authenticated:
        remember_path(request.full_path.rstrip("?"))
        return redirect(url_for("auth.admin_login"), 303)
    if not current_user.is_admin or session.get(FRONT_ONLY):
        return back_office_denied()
    return None


PLATFORM_ADMIN_ADD_CMD = "sudo rallydrs portal platform-admin add <帳號>"
PLATFORM_ONLY_TITLE = "只限平台管理員"
PLATFORM_ONLY = "帳號管理、AD 設定等入口後台功能只限平台管理員。"
PLATFORM_ONLY_DETAILS = (
    "平台管理員有三種：「平台緊急帳號」、「平台管理員群組」（AD）的成員，或被個別指定為平台管理員的 AD 帳號。",
    "需要使用時，請平台管理員在「入口後台 → 帳號管理」開啟你的帳號，按「設為平台管理員」（個別指定）；"
    "或把你的 AD 群組加入「入口後台 → AD 驗證 → 平台管理員群組」；也可以用平台緊急帳號從後台登入（/admin）。",
    f"主機管理員也可以在主機上執行 {PLATFORM_ADMIN_ADD_CMD}（帳號是你的 AD 帳號）。",
)
RELOGIN_TITLE = "請以後台身分登入"
RELOGIN = "你目前以一般身分（前台）登入入口。入口後台需要以後台身分登入：請到後台登入頁重新登入後再操作。"
RELOGIN_FLASH = "入口後台需要以後台身分重新登入；登入後回到剛才要開的頁面。"


def _is_page_load():
    """使用者在網址列、連結或書籤開啟的頁面（GET；瀏覽器送了 Sec-Fetch-* 時要是 navigate / document）。
    .json 網址（下載或程式讀取的資料）不算：登入後回到那裡只會看到原始資料。"""
    mode = request.headers.get("Sec-Fetch-Mode")
    dest = request.headers.get("Sec-Fetch-Dest")
    return (request.method == "GET" and mode in (None, "navigate") and dest in (None, "document")
            and not request.path.endswith(".json"))


def _flash_once(message, category):
    """同一則提示已經在佇列中（還沒顯示）就不再加（例如連續開了幾個後台頁才去登入）。"""
    if (category, message) not in [tuple(f) for f in session.get("_flashes") or []]:
        flash(message, category)


def back_office_denied():
    """已登入、但不能使用入口後台（_require_platform_admin，以及入口 /admin 之下其他頁面的 403，見 app/errors.py）。

    - 以前台登入（FRONT_ONLY）而資料庫中是平台管理員：記住要開的頁面，303 到後台登入頁；以後台身分登入後回到這一頁
      （models.load_user 只降級了這次請求的物件，所以讀資料庫的身分）。送出表單等非 GET 請求不重送內容，403 說明。
    - 其他人：403 說明誰是平台管理員、怎麼取得權限（不列出設定的群組或任何帳號）。
    背景請求（fetch / XHR，以及 .json 網址，例如版本紀錄頁每 3 秒讀一次的升級進度）一律回 403 JSON
    （不轉址、不記住頁面、不加提示）；只有使用者開啟的頁面（_is_page_load）才記住頁面並提示一次，
    HEAD、圖片等其他 GET 只轉到後台登入頁（不寫 session）。"""
    from ..errors import json_error, wants_json

    login = url_for("auth.admin_login")
    if session.get(FRONT_ONLY) and grants.real_platform_admin_label(current_user):
        if wants_json() or (request.path.endswith(".json") and request.headers.get("Sec-Fetch-Mode") != "navigate"):
            return json_error(403, RELOGIN, login=login)
        if request.method in ("GET", "HEAD"):
            if _is_page_load():
                remember_path(request.full_path.rstrip("?"))
                _flash_once(RELOGIN_FLASH, "warn")
            return redirect(login, 303)
        return _notice(RELOGIN_TITLE, RELOGIN, status=403,
                       buttons=[("後台登入", login), ("回我的專案", url_for("portal.cards"))])
    if wants_json():
        return json_error(403, PLATFORM_ONLY + "請洽平台管理員。")
    # 以後台身分登入的人開 /admin 會回到卡片頁：先登出（POST，app.js 的 data-logout）再到後台登入頁
    again = ("後台登入", login) if session.get(FRONT_ONLY) else ("登出並改由後台登入", url_for("auth.logout", to="admin"), True)
    return _notice(PLATFORM_ONLY_TITLE, PLATFORM_ONLY, status=403, details=PLATFORM_ONLY_DETAILS,
                   buttons=[("我的專案", url_for("portal.cards")), again])


# ---------------------------------------------------------------- 卡片


def _last_contact(code):
    row = db.session.get(PortalProject, code)
    if row is None:
        return None
    times = [t for t in (row.last_check_at, row.last_hello_at) if t]
    return max(times) if times else None


def card_state(proj):
    """§9.4：'ok' / 'ldap' / 'incompatible' / 'unknown'。"""
    if not proj.portal_mode:
        return "ldap"
    if not proj.compatible:
        return "incompatible"
    last = _last_contact(proj.code)
    if last is None or datetime.now() - last > timedelta(minutes=STALE_MINUTES):
        return "unknown"
    return "ok"


def _logo_url(code):
    v = logos.version(code)
    return url_for("portal.logo", code=code, v=v) if v else None


def _cards(user):
    out = []
    for proj in registry.projects():
        entry = grants.entry_for(user, proj)
        if entry is None:
            continue
        role, sa, _gver = entry
        out.append({"p": proj, "role": proj.role_label(role) + ("・系統管理員" if sa else ""), "bo": proj.bo_ok(role, sa),
                    "state": card_state(proj), "enter": url_for("portal.go", code=proj.code, bo="0"),
                    "backoffice": url_for("portal.go", code=proj.code, bo="1"),
                    "help": url_for("portal.go", code=proj.code, bo="0", to="/help") if proj.tutorials else None,
                    "logo": _logo_url(proj.code)})
    return out


@bp.get("/")
def cards():
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))
    items = _cards(current_user)
    admin = current_user.is_admin and not session.get(FRONT_ONLY)
    real_admin = admin or bool(g.get("front_real_role"))
    pending = grants.pending_query().count() if admin else 0
    attention = sum(1 for p in registry.load_all().values() if not p.ok or card_state(p) in ("incompatible", "unknown")) \
        if admin else 0
    if not items:
        admins = [u for u in User.query.filter(User.sys_admin.is_(True) | User.platform_admin.is_(True),
                                               User.disabled_at.is_(None),
                                               User.password_hash.is_(None), ~User.username.contains("#"))
                  .order_by(User.display_name.asc().nulls_first(), User.username)]
        return render_template("welcome.html", admins=admins, real_admin=real_admin, pending=pending, admin=admin,
                               attention=attention)
    return render_template("cards.html", items=items, real_admin=real_admin, admin=admin, pending=pending,
                           attention=attention)


# ---------------------------------------------------------------- 進入專案


def clean_to(to):
    """/go 的 to：專案內的相對路徑（safe_next，最多 512 字元）；不合格時 None。"""
    if not to or len(to) > MAX_TO:
        return None
    return security.safe_next(to)


def _go_login(bo, code=None, nonce=None, to=None):
    """還沒登入（或需要以後台身分重新登入）：記住要進入的專案（只限登記的專案），轉到乾淨的登入頁。"""
    if code and registry.get(code) is not None:
        ret = {"k": "go", "code": code, "bo": bool(bo), "at": int(time.time())}
        if nonce:
            ret["n"] = nonce
        if to:
            ret["to"] = to
        session[RETURN_KEY] = ret
    else:
        session.pop(RETURN_KEY, None)
    return redirect(url_for("auth.admin_login" if bo else "auth.login"), 303)


def _portal_session():
    from ..security import SID

    sid = session.get(SID)
    return db.session.get(UserSession, sid) if sid else None


def mint(user, proj, role, sa, bo, gver, nonce, srow):
    """簽發進入票（§6.3），寫入 ticket_issue。回傳票。"""
    now = int(time.time())
    ttl = sysconf.int_setting("ticket_ttl_seconds")
    if not srow.psid:
        srow.psid = new_psid()
    idle = int(security.setting("session_idle_minutes")) * 60
    end = (srow.created_at or datetime.now()) + timedelta(hours=int(security.setting("session_max_hours")))
    claims = {
        "typ": "enter", "iss": naming.portal_url_here(), "aud": proj.code, "iid": proj.install_id, "iat": now,
        "exp": now + ttl, "jti": tickets.new_jti(), "nonce": nonce, "sub": user.id, "usr": user.username,
        "name": user.display_name or "", "email": user.email or "",
        "amr": "local" if role == "admin" else "ad", "role": role, "sa": bool(sa), "bo": bool(bo),
        "gver": int(gver), "psid": srow.psid, "idle": idle, "abs": int(end.timestamp()),
        "grace": sysconf.int_setting("portal_grace_seconds"),
    }
    kid, key = tickets.load_private(current_app.config.get("DR_PORTAL_KEYS_DIR"), proj.code)
    token = tickets.sign(key, kid, claims)
    db.session.add(TicketIssue(jti=claims["jti"], user_id=user.id, project=proj.code, psid=srow.psid, role=role,
                               sys_admin=bool(sa), bo=bool(bo), issued_at=datetime.now(), ip=security.client_ip()[:64]))
    return token


def mint_pass(proj, bo, to):
    """進入通行證（typ=start）：60 秒內有效、一次性，只帶身分種類與要去的頁面。"""
    kid, key = tickets.load_private(current_app.config.get("DR_PORTAL_KEYS_DIR"), proj.code)
    claims = tickets.start_claims(naming.portal_url_here(), proj.code, proj.install_id, bo, to or "")
    return tickets.sign(key, kid, claims)


@bp.get("/go/<code>")
def go(code):
    bo = request.args.get("bo") == "1"
    nonce = request.args.get("n")
    if nonce is not None and not tickets.NONCE_RE.match(nonce):
        return _notice("無法進入專案", "進入連結不完整，請從入口首頁的專案卡片進入。", ("回入口", url_for("portal.cards")))
    to = clean_to(request.args.get("to")) if nonce is None else None
    if not current_user.is_authenticated:
        return _go_login(bo, code, nonce, to)
    if bo and session.get(FRONT_ONLY):  # 一般身分登入的入口工作階段不能以後台身分進入專案（重新以後台登入）
        return _go_login(True, code, nonce, to)
    home = ("回入口", url_for("portal.cards"))
    proj = registry.get(code)
    if proj is None:
        return _notice("無法進入專案", "找不到這個專案，請洽平台管理員。", home, 404)
    # 專案網址依入口這次的網址種類（網域或 IP 備援入口），進入票的 iss 與 Origin 也是同一種（不混用）
    purl = proj.url_here()
    if not purl:
        return _notice("無法進入專案", NO_IP_URL, home)
    if not proj.portal_mode:
        return _notice("無法進入專案", f"{NOT_PORTAL}，請到原網址登入。", ("到原網址登入", purl + "/"))
    if not proj.compatible:
        return _notice("無法進入專案", INCOMPATIBLE, home)
    entry = grants.entry_for(current_user, proj)
    if entry is None:
        db.session.add(AuditLog(action="project_enter_denied", actor_id=current_user.id, target=proj.code,
                                detail=f"{proj.name}：沒有權限；來源 {security.client_ip()}"))
        db.session.commit()
        return _notice("無法進入專案", NO_ACCESS, home, 403)
    role, sa, gver = entry
    if bo and not proj.bo_ok(role, sa):
        again = (url_for("portal.go", code=proj.code, n=nonce, bo="0") if nonce
                 else url_for("portal.go", code=proj.code, bo="0", **({"to": to} if to else {})))
        return _notice("無法以後台身分進入", NO_BO, ("以一般身分進入", again), 403)
    srow = _portal_session()
    if srow is None or srow.user_id != current_user.id:
        return _go_login(bo, code, nonce, to)
    enter_detail = (f"{proj.name}：{proj.role_label(role)}{'・系統管理員' if sa else ''}；"
                    f"{'後台' if bo else '一般'}{'；IP 備援入口' if naming.via_ip() else ''}；來源 {security.client_ip()}")[:500]
    if nonce is None and not proj.start_pass:
        # v5.2 的專案（入口先升級、專案還沒升級）：沒有進入通行證，用專案的 /portal/start 建立 state 再回到 /go?n=
        # （進入紀錄在簽發進入票那一步寫）
        resp = redirect(f"{purl}/portal/start?{urlencode({'bo': '1' if bo else '0', **({'next': to} if to else {})})}",
                        303)
        resp.headers["Cache-Control"] = "no-store"
        return resp
    if nonce is None:  # 卡片、後台連結、Teams 連結：進入通行證 → 專案建立 state → 回到 /go?n=
        try:
            token = mint_pass(proj, bo, to)
        except tickets.KeyFileError as e:
            current_app.logger.error("專案 %s 的進入票金鑰無法使用：%s", proj.code, e)
            return _notice("無法進入專案", "此專案的金鑰無法使用，請洽平台管理員。", home, 503)
        passes = dict(session.get(PASS_AUDIT_KEY) or {})
        passes[proj.code] = int(time.time())
        session[PASS_AUDIT_KEY] = passes
        db.session.add(AuditLog(action="project_enter", actor_id=current_user.id, target=proj.code, detail=enter_detail))
        db.session.commit()
        resp = redirect(f"{purl}/portal/enter?{urlencode({'g': token})}", 303)
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp
    try:
        token = mint(current_user, proj, role, sa, bo, gver, nonce, srow)
    except tickets.KeyFileError as e:
        db.session.rollback()
        current_app.logger.error("專案 %s 的進入票金鑰無法使用：%s", proj.code, e)
        return _notice("無法進入專案", "此專案的金鑰無法使用，請洽平台管理員。", home, 503)
    srow.last_seen = datetime.now()
    passes = dict(session.get(PASS_AUDIT_KEY) or {})
    if time.time() - int(passes.pop(proj.code, 0) or 0) > tickets.START_MAX_LIFETIME:  # 通行證那一步已經記過
        db.session.add(AuditLog(action="project_enter", actor_id=current_user.id, target=proj.code, detail=enter_detail))
    if PASS_AUDIT_KEY in session:
        session[PASS_AUDIT_KEY] = passes
    db.session.commit()
    resp = make_response(render_template("handoff.html", proj=proj, action=f"{purl}/portal/enter", token=token))
    g.csp_override = (f"default-src 'none'; script-src 'nonce-{current_app.jinja_env.globals['csp_nonce']()}'; "
                      f"style-src 'self'; form-action {purl}; base-uri 'none'; frame-ancestors 'none'")
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Referrer-Policy"] = "strict-origin"  # 見 handoff.html：Origin 必須是入口網址
    return resp


# ---------------------------------------------------------------- 帳號管理（平台管理員）


def _form_user(uid=None):
    uid = uid if uid is not None else request.form.get("user_id", type=int)
    return db.session.get(User, uid or 0) or abort(404)


def _form_project(name="project"):
    return registry.get(request.form.get(name) or "") or abort(404)


def _back(user=None, anchor=""):
    nxt = security.safe_next(request.form.get("back") or "")
    if nxt:
        return redirect(nxt + anchor)
    if user is not None:
        return redirect(url_for("portal.account", uid=user.id) + anchor)
    return redirect(url_for("portal.accounts") + anchor)


def _reauth(what):
    """入口的高風險操作（系統管理員、平台管理員群組、個別指定的平台管理員、平台緊急帳號、複製權限）前再次確認身分。
    通過回傳 None。"""
    from ..auth import confirm_identity

    return confirm_identity(what, "admin_auth_fail")


@bp.get("/admin/accounts")
def accounts():
    deny = _require_platform_admin()
    if deny:
        return deny
    from ..admin_views import MIN_PASSWORD, local_accounts

    projs = registry.projects()
    f = {"project": request.args.get("project") or "", "role": request.args.get("role") or "",
         "pending": request.args.get("pending") == "1", "disabled": request.args.get("disabled") == "1",
         "platform": request.args.get("platform") == "1"}
    all_grants = {}
    for gr in PortalGrant.query.all():
        all_grants.setdefault(gr.user_id, {})[gr.project] = gr
    pending_ids = {u.id for u in grants.pending_query()}
    rows = []
    for u in User.query.filter(~User.username.contains("#")).order_by(User.display_name.asc().nulls_first(), User.username):
        ug = all_grants.get(u.id, {})
        if f["pending"] and u.id not in pending_ids:
            continue
        if f["disabled"] and u.disabled_at is None:
            continue
        platform, cell = grants.platform_admin_label(u), _platform_cell(u)
        # 平台管理員（任何來源）；與專案的角色無關，可以和其他條件同時使用。依「平台管理員」欄判斷，與畫面一致
        # （舊版留下的保留 admin 列即使殘留 platform_admin 也是唯讀的「—」，與 grants.platform_admins() 相同不算）
        if f["platform"] and cell not in ("emergency", "admin"):
            continue
        if f["project"] and f["project"] not in ug and not grants.is_emergency(u):
            continue
        if f["role"] and not any(gr.role == f["role"] for gr in ug.values()) and not (f["role"] == "admin" and grants.is_emergency(u)):
            continue
        rows.append({"u": u, "grants": ug, "pending": u.id in pending_ids, "emergency": grants.is_emergency(u),
                     "platform": platform, "platform_cell": cell,
                     "platform_off": _disabled_platform_note(u), "grants_edit": _grants_editable(u),
                     "pa_edit": _platform_editable(u, cell), "pa_self": _platform_self_locked(u, cell)})
    rows.sort(key=lambda r: not r["pending"])
    pending = [r for r in rows if r["pending"]]
    roles = {}
    for p in projs:
        for r in p.grant_roles:
            roles.setdefault(r, p.role_label(r))
    # 每個專案目前實際生效的系統管理員人數（含篩選掉的帳號）：清單的確認視窗用來提醒「移除最後一位系統管理員」
    sa_total = {p.code: grants.sys_admins_after(p, {}) for p in projs}
    return render_template("accounts.html", tab="users", rows=rows, projects=projs, f=f, pending=pending,
                           pending_total=len(pending_ids), roles=roles, local_accounts=local_accounts(),
                           min_pw=MIN_PASSWORD, sa_total=sa_total, restore=bool(session.pop(APPLY_RESTORE, None)),
                           self_remove_short=SELF_REMOVE_SHORT)


def _platform_cell(u):
    """帳號管理清單「平台管理員」欄的顯示方式（與專案欄的「系統管理員」相同的做法）：
    emergency（平台緊急帳號，純文字）、readonly（停用或保留的帳號，不能設定）、
    admin（平台管理員：連到帳號頁的設定）、assign（可以指派：連到帳號頁的設定）。
    平台管理員與任何專案的權限無關：沒有專案權限、預先建立、還沒登入過的 AD 帳號都可以指派。"""
    if grants.is_emergency(u):
        return "emergency"
    if u.disabled_at is not None or u.password_hash or u.kind == "local" or u.role == "admin":
        return "readonly"
    return "admin" if grants.is_platform_admin(u) else "assign"


def _grants_editable(u):
    """清單中可以變更這個帳號的專案權限（與 grants.check_change 相同：平台緊急帳號、停用與本機帳號是唯讀的文字）。"""
    return not (grants.is_emergency(u) or u.disabled_at is not None or u.password_hash or "#" in u.username)


def _platform_editable(u, cell=None):
    """清單中可以勾選這個帳號的個別指定（「平台管理員」欄 admin / assign；自己已是個別指定時不能取消，見 _platform_self_locked）。"""
    return (cell or _platform_cell(u)) in ("admin", "assign") and not _platform_self_locked(u, cell)


def _platform_self_locked(u, cell=None):
    return ((cell or _platform_cell(u)) in ("admin", "assign") and bool(u.platform_admin)
            and getattr(current_user, "id", None) == u.id)


def _disabled_platform_note(u):
    """停用的帳號仍保留的平台管理員來源（啟用後恢復個別指定；群組來源在下次 AD 登入重新判斷）。"""
    if u.disabled_at is None:
        return ""
    return "個別指定（已停用）" if u.platform_admin else "AD 群組（已停用）" if u.sys_admin else ""


@bp.get("/admin/accounts/<int:uid>")
def account(uid):
    deny = _require_platform_admin()
    if deny:
        return deny
    u = db.session.get(User, uid) or abort(404)
    if "#" in u.username:
        abort(404)
    projs = registry.projects()
    ug = grants.grants_of(u)
    sessions = UserSession.query.filter_by(user_id=u.id).order_by(UserSession.last_seen.desc()).all()
    last = {}
    for t in TicketIssue.query.filter_by(user_id=u.id).order_by(TicketIssue.issued_at.desc()).limit(200):
        last.setdefault(t.project, t)
    audits = AuditLog.query.filter(AuditLog.target == u.username).order_by(AuditLog.id.desc()).limit(30).all()
    from ..security import SID

    return render_template("account_detail.html", tab="users", u=u, projects=projs, grants=ug, sessions=sessions,
                           last=last, audits=audits, ref=security.session_ref, my_sid=session.get(SID),
                           emergency=grants.is_emergency(u), platform=grants.platform_admin_label(u),
                           sources=grants.platform_admin_sources(u), open_sec=_open_section(projs))


def _open_section(projs):
    """帳號管理清單的連結（?open=platform 或 ?open=p-<專案>）：直接展開那一區的設定表單（伺服器端，不用頁內腳本）。"""
    want = request.args.get("open") or ""
    allowed = {"platform"} | {f"p-{p.code}" for p in projs}
    return want if want in allowed else ""


SELF_REMOVE_SHORT = "不能取消自己的個別指定（避免把自己鎖在入口後台外面），請由另一位平台管理員操作。"
SELF_REMOVE = ("不能取消自己的個別指定（避免把自己鎖在入口後台外面）。請由另一位平台管理員操作，"
               "或由主機管理員執行 sudo rallydrs portal platform-admin remove <帳號>。")


@bp.post("/admin/accounts/<int:uid>/platform-admin")
def account_platform_admin(uid):
    """設為 / 取消個別指定的平台管理員（on=1 / on=0）：只限平台管理員（後台身分）、需要再次確認身分；
    不能取消自己的（防自鎖）；平台緊急帳號（本機帳號）一律是平台管理員、停用的帳號不能設定。
    AD 群組的成員身分（sys_admin）不在這裡變更（每次 AD 登入依群組判斷）。"""
    deny = _require_platform_admin()
    if deny:
        return deny
    u = _form_user(uid)
    if "#" in u.username:
        abort(404)
    if request.form.get("on") not in ("0", "1"):
        abort(400)
    on = request.form.get("on") == "1"
    back = redirect(url_for("portal.account", uid=u.id) + "#platform")
    # 失敗時回到帳號頁並保持設定表單展開（例如身分確認的密碼打錯），成功或沒有變更時收合
    fail = redirect(url_for("portal.account", uid=u.id, open="platform") + "#platform")
    if bool(u.platform_admin) == on:
        flash(f"{u.name} {'已經是' if on else '不是'}個別指定的平台管理員。", "success")
        return back
    if not on and u.id == current_user.id:
        flash(SELF_REMOVE, "error")
        return fail
    try:
        grants.check_platform_admin(u, on)
    except grants.GrantError as e:
        flash(str(e), "error")
        return fail
    err = _reauth("設為平台管理員" if on else "取消平台管理員")
    if err:
        flash(err, "error")
        return fail
    text = grants.set_platform_admin(u, on, current_user)
    db.session.commit()
    flash(f"{u.name}：{text}。", "success")
    return back


@bp.post("/admin/accounts/grant")
def grant_set():
    """設定一個帳號在一個專案的權限。表單：user_id、project、role（空白 = 無權限）、sa（只在帳號頁送出）。
    變更系統管理員需要再次確認身分；移除專案最後一位系統管理員需要勾選確認。"""
    deny = _require_platform_admin()
    if deny:
        return deny
    user, proj = _form_user(), _form_project()
    role = request.form.get("role") or None
    if "sa" in request.form:
        sa = request.form.get("sa") == "1"
    else:  # 表格中只改角色：系統管理員旗標沿用（角色不能擔任時自動移除）
        gr = PortalGrant.query.filter_by(user_id=user.id, project=proj.code).first()
        sa = bool(gr and gr.sys_admin)
    anchor = f"#p-{proj.code}"
    # 失敗時回到帳號頁並保持這個專案的設定表單展開（例如身分確認的密碼打錯）；成功時收合
    fail = redirect(url_for("portal.account", uid=user.id, open=f"p-{proj.code}") + anchor)
    try:
        old, new = grants.check_change(user, proj, role, sa)
    except grants.GrantError as e:
        flash(str(e), "error")
        return fail if "sa" in request.form else _back(None, anchor)
    if old == new:
        return _back(None if "sa" not in request.form else user, anchor)
    if grants.sa_changed(old, new):
        if "auth_password" not in request.form:
            flash("變更系統管理員需要再次確認身分，請在帳號頁面操作。", "error")
            return fail
        err = _reauth("變更系統管理員")
        if err:
            flash(err, "error")
            return fail
    if (grants.sa_removed(old, new) and proj.portal_mode and grants.other_sys_admins(proj, user.id) == 0
            and request.form.get("confirm_no_sa") != "1"):
        flash(f"這是 {proj.name} 最後一位系統管理員。確定要移除時，請勾選「我了解 {proj.name} 將沒有系統管理員"
              "（只能由平台緊急帳號或主機指令管理）」。", "error")
        return fail
    text = grants.apply(user, proj, new, current_user)
    db.session.commit()
    if text:
        flash(f"{user.name}：{text}。", "success")
    return _back(user if "sa" in request.form else None, anchor)


# ---------------------------------------------------------------- 帳號管理清單：一次套用（v5.7.0）

APPLY_MAX_CHANGES = 200  # 一次最多套用幾項變更（每一格算一項）
APPLY_MAX_CELLS = 20000  # 表單最多幾格（顯示的帳號 × 專案；頁面腳本只送出有變的格子）
APPLY_MAX_ERRORS = 20  # 錯誤訊息最多列幾項（訊息存在 session cookie，不能太長）
APPLY_LOCK_KEY = 0x52445341  # pg_advisory_xact_lock 的鍵（"RDSA"）：同時只有一個清單套用在做最後檢查與寫入
APPLY_RESTORE = "accounts_restore"  # 套用失敗：回到清單時由頁面腳本放回剛才的選擇（瀏覽器的 sessionStorage）
APPLY_STALE = "資料已被其他人變更，請重新整理後再套用"
APPLY_FAIL = "沒有套用任何變更："
_ORIG_RE = re.compile(r"^orig_(role|sa)-(\d{1,9})-([a-z][a-z0-9]{1,15})$")
_ORIG_PA_RE = re.compile(r"^orig_pa-(\d{1,9})$")
_ROLE_VALUE_RE = re.compile(r"^[a-z_]{0,16}$")


class _ApplyTooLarge(Exception):
    pass


def _apply_cells():
    """讀取清單表單：每一格的原始值（orig_*，畫面載入時的資料庫值）與新值。格式不對時 400。
    回傳 (pairs, pas, cells)：pairs = {(uid, 專案): (原角色, 原系統管理員, 新角色, 新系統管理員)}，
    pas = {uid: (原個別指定, 新個別指定)}，cells = 有變的格子數。沒有原始值的欄位（篩選掉、唯讀的帳號）一律忽略。
    只讀表單、不查資料庫：太多格或太多變更時（_ApplyTooLarge）在查資料庫之前就拒絕。"""
    form = request.form
    raw, pas = {}, {}
    for key in form:
        if not key.startswith("orig_"):
            continue
        m, mp = _ORIG_RE.match(key), _ORIG_PA_RE.match(key)
        if m:
            raw.setdefault((int(m.group(2)), m.group(3)), {})[m.group(1)] = form.get(key)
        elif mp:
            pas[int(mp.group(1))] = form.get(key)
        else:
            abort(400)
    if len(raw) + len(pas) > APPLY_MAX_CELLS:
        raise _ApplyTooLarge(f"這一頁的格子太多（{len(raw) + len(pas)} 格），請用上方的篩選縮小範圍後再套用")
    pairs, cells = {}, 0
    for (uid, code), v in raw.items():
        if set(v) != {"role", "sa"} or v["sa"] not in ("0", "1") or not _ROLE_VALUE_RE.match(v["role"] or ""):
            abort(400)
        new_role = form.get(f"role-{uid}-{code}", v["role"])
        if not _ROLE_VALUE_RE.match(new_role or ""):
            abort(400)
        p = pairs[(uid, code)] = (v["role"], v["sa"] == "1", new_role, form.get(f"sa-{uid}-{code}") == "1")
        cells += (p[0] != p[2]) + (p[1] != p[3])
    out_pa = {}
    for uid, orig in pas.items():
        if orig not in ("0", "1"):
            abort(400)
        out_pa[uid] = (orig == "1", form.get(f"pa-{uid}") == "1")
        cells += out_pa[uid][0] != out_pa[uid][1]
    if cells > APPLY_MAX_CHANGES:
        raise _ApplyTooLarge(f"一次最多套用 {APPLY_MAX_CHANGES} 項變更（這次 {cells} 項），請分批套用")
    return pairs, out_pa, cells


def _apply_lookup(pairs, pas):
    """表單中的帳號與專案（不認得、保留的帳號或專案時 400）。"""
    uids = {uid for uid, _ in pairs} | set(pas)
    users = {u.id: u for u in User.query.filter(User.id.in_(uids))} if uids else {}
    if len(users) != len(uids) or any("#" in u.username for u in users.values()):
        abort(400)
    projs = {}
    for _, code in pairs:
        if code not in projs:
            projs[code] = registry.get(code) or abort(400)
    return users, projs


def _apply_check(users, projs, pairs, pas, lock=False):
    """檢查有變的格子：資料庫仍是原始值（否則列在 stale）、與單筆相同的規則（列在 errors）、最後一位系統管理員。
    回傳 (grant_changes, pa_changes, stale, errors)。
    lock=True：身分確認之後再檢查一次，重新讀取並鎖住相關的列直到 commit（身分確認期間別人的變更也會發現，
    檢查與寫入之間別人不能再改）。"""
    if lock:
        db.session.execute(sql_text("SELECT pg_advisory_xact_lock(:k)"), {"k": APPLY_LOCK_KEY})
        ids = sorted({uid for (uid, _c), p in pairs.items() if p[:2] != p[2:]}
                     | {uid for uid, p in pas.items() if p[0] != p[1]})
        if ids:
            User.query.filter(User.id.in_(ids)).order_by(User.id).with_for_update().populate_existing().all()
    grant_changes, pa_changes, stale, errors = [], [], [], []
    for (uid, code), (o_role, o_sa, n_role, n_sa) in sorted(pairs.items()):
        if (o_role, o_sa) == (n_role, n_sa):
            continue
        u, proj = users[uid], projs[code]
        q = PortalGrant.query.filter_by(user_id=uid, project=code)
        gr = (q.with_for_update().populate_existing() if lock else q).first()
        cur = (gr.role, proj.effective_sa(gr.role, gr.sys_admin)) if gr else ("", False)
        if cur != (o_role, o_sa):
            stale.append(f"{u.name}（{proj.name}）")
            continue
        try:
            old, new = grants.check_change(u, proj, n_role or None, n_sa)
        except grants.GrantError as e:
            errors.append(f"{u.name}：{e}")
            continue
        if not _grants_editable(u):
            errors.append(f"{u.name}：這個帳號的專案權限不能在清單中變更")
            continue
        if n_sa and n_role not in proj.admin_eligible_roles:
            label = proj.role_label(n_role) if n_role else "無權限"
            errors.append(f"{u.name}：{proj.name} 的「{label}」不能擔任系統管理員，請取消勾選")
            continue
        if old != new:
            grant_changes.append((u, proj, old, new))
    for uid, (o_on, n_on) in sorted(pas.items()):
        if o_on == n_on:
            continue
        u = users[uid]
        if bool(u.platform_admin) != o_on:
            stale.append(f"{u.name}（平台管理員）")
            continue
        if not n_on and u.id == current_user.id:
            errors.append(f"{u.name}：{SELF_REMOVE}")
            continue
        if not _platform_editable(u):
            errors.append(f"{u.name}：平台管理員不能在清單中變更")
            continue
        try:
            grants.check_platform_admin(u, n_on)
        except grants.GrantError as e:
            errors.append(f"{u.name}：{e}")
            continue
        pa_changes.append((u, n_on))
    # 最後一位系統管理員（入口登入的專案）：與單筆相同，要勾選確認；以整批套用後的結果判斷
    by_proj = {}
    for u, proj, old, new in grant_changes:
        by_proj.setdefault(proj.code, (proj, {}))[1][u.id] = (old, new)
    for code, (proj, ch) in sorted(by_proj.items()):
        if (proj.portal_mode and any(grants.sa_removed(o, n) for o, n in ch.values())
                and grants.sys_admins_after(proj, {uid: n for uid, (o, n) in ch.items()}, lock=lock) == 0
                and request.form.get(f"confirm_no_sa-{code}") != "1"):
            errors.append(f"這次變更會移除 {proj.name} 最後一位系統管理員。確定要移除時，請勾選「我了解 {proj.name} "
                          "將沒有系統管理員（只能由平台緊急帳號或主機指令管理）」")
    return grant_changes, pa_changes, stale, errors


def _apply_reject(stale, errors):
    """整批拒絕的訊息（資料已變更，或列出每一項不通過的原因；最多列 APPLY_MAX_ERRORS 項）。"""
    if stale:
        more = "等" if len(stale) > APPLY_MAX_ERRORS else ""
        flash(f"{APPLY_STALE}（沒有套用任何變更）：{'、'.join(stale[:APPLY_MAX_ERRORS])}{more}。", "error")
        return
    session[APPLY_RESTORE] = 1
    items = [e.rstrip("。") for e in errors[:APPLY_MAX_ERRORS]]
    more = f"；另有 {len(errors) - APPLY_MAX_ERRORS} 項" if len(errors) > APPLY_MAX_ERRORS else ""
    flash(APPLY_FAIL + "；".join(items) + more + "。", "error")


@bp.post("/admin/accounts/apply")
def accounts_apply():
    """帳號管理清單一次套用（v5.7.0）：角色（下拉選單）、各專案的系統管理員與個別指定的平台管理員（勾選）。
    只處理新值與原始值不同的格子；每一格先確認資料庫仍是原始值（否則整批拒絕），再用與單筆相同的規則檢查
    （grants.check_change、check_platform_admin、不能取消自己、最後一位系統管理員要勾選確認）。全部通過才套用，
    任何一項不通過就全部不套用。有平台管理員或系統管理員的變更時需要再次確認身分；身分確認之後鎖住相關的列再檢查一次，
    確認期間別人的變更同樣整批拒絕。
    寫入用 grants.apply / grants.set_platform_admin：稽核（每項一筆）、Teams 通知、版本號與撤銷工作階段與單筆相同。"""
    deny = _require_platform_admin()
    if deny:
        return deny
    anchor = ""  # 回到清單的頁首：結果（成功或失敗的原因）顯示在最上方
    try:
        pairs, pas, cells = _apply_cells()
    except _ApplyTooLarge as e:
        flash(f"{APPLY_FAIL}{e}。", "error")
        return _back(None, anchor)
    users, projs = _apply_lookup(pairs, pas)
    if not cells:
        flash("沒有變更。")
        return _back(None, anchor)
    grant_changes, pa_changes, stale, errors = _apply_check(users, projs, pairs, pas)
    if stale or errors:
        _apply_reject(stale, errors)
        return _back(None, anchor)
    if pa_changes or any(grants.sa_changed(old, new) for _u, _p, old, new in grant_changes):
        err = _reauth("套用管理員變更")
        if err:
            session[APPLY_RESTORE] = 1
            flash(f"{APPLY_FAIL}{err}", "error")
            return _back(None, anchor)
    # 最後檢查（鎖住相關的列直到 commit）：身分確認可能要幾秒（AD），這段期間別人的變更也要整批拒絕
    grant_changes, pa_changes, stale, errors = _apply_check(users, projs, pairs, pas, lock=True)
    if stale or errors:
        db.session.rollback()
        _apply_reject(stale, errors)
        return _back(None, anchor)
    for u, proj, _old, new in grant_changes:
        grants.apply(u, proj, new, current_user)
    for u, on in pa_changes:
        grants.set_platform_admin(u, on, current_user)
    db.session.commit()
    flash(f"已套用 {cells} 項變更。", "success")
    return _back(None, anchor)


@bp.post("/admin/accounts/<int:uid>/disable")
def account_disable(uid):
    deny = _require_platform_admin()
    if deny:
        return deny
    u = _form_user(uid)
    on = request.form.get("on") == "1"  # on=1：停用
    if u.id == current_user.id:
        flash("不能停用自己正在使用的帳號。", "error")
    elif u.password_hash or "#" in u.username:
        flash("平台緊急帳號請在「平台緊急帳號」區塊停用。", "error")
    elif on == (u.disabled_at is not None):
        pass
    elif not on and u.platform_admin and (err := _reauth("啟用帳號（" + grants.ENABLE_RESTORES + "）")):
        # 個別指定在停用時保留、AD 不會重新判斷：啟用等於恢復平台管理員，與設為平台管理員相同要求再次確認身分
        flash(err, "error")
    else:
        grants.set_disabled(u, on, current_user)
        db.session.commit()
        flash(f"已{'停用' if on else '啟用'} {u.name}。", "success")
    return redirect(url_for("portal.account", uid=u.id))


@bp.post("/admin/accounts/<int:uid>/revoke")
def account_revoke(uid):
    """強制登出一個入口工作階段（各專案在下一次向入口確認時一併登出）。"""
    deny = _require_platform_admin()
    if deny:
        return deny
    from ..security import SID

    u = _form_user(uid)
    ref = request.form.get("ref") or ""
    mine = session.get(SID)
    if mine and ref == security.session_ref(mine):
        flash("不能強制登出自己目前的工作階段，請用右上角的「登出」。", "error")
        return redirect(url_for("portal.account", uid=u.id))
    got = security.revoke_session(ref)
    if got is None or got != u.id:
        db.session.rollback()
        flash("這個工作階段已經結束。", "error")
    else:
        db.session.add(AuditLog(action="session_revoke", actor_id=current_user.id, target=u.username,
                                detail="強制登出一個入口工作階段（所有專案）"))
        db.session.commit()
        flash(f"已強制登出 {u.name} 的這個工作階段。", "success")
    return redirect(url_for("portal.account", uid=u.id))


@bp.post("/admin/accounts/precreate")
def account_precreate():
    """預先建立 AD 帳號：先設定權限，首次登入時名稱與 Email 以 AD 為準。"""
    deny = _require_platform_admin()
    if deny:
        return deny
    from ..admin_views import USERNAME_RE
    from ..auth import clean_username

    name = clean_username(request.form.get("username"))
    if not USERNAME_RE.match(name or ""):
        flash("帳號名稱需 3～64 個字元，只能用英數字與 . _ -（AD 帳號，不含網域）。", "error")
        return redirect(url_for("portal.accounts"))
    if User.query.filter_by(username=name).first():
        flash(f"{name} 已存在。", "error")
        return redirect(url_for("portal.accounts"))
    u = User(username=name, display_name=(request.form.get("display_name") or "").strip()[:256] or None,
             email=(request.form.get("email") or "").strip()[:256] or None, kind="ad")
    u.set_role("member")
    db.session.add(u)
    db.session.add(AuditLog(action="user_create", actor_id=current_user.id, target=name, detail="預先建立 AD 帳號"))
    db.session.commit()
    flash(f"已建立 {name}，可以先設定專案權限；首次登入時名稱與 Email 以 AD 為準。", "success")
    return redirect(url_for("portal.account", uid=u.id))


@bp.post("/admin/accounts/copy")
def account_copy():
    """複製權限：一個帳號的全部權限複製到另一個帳號，或一個專案的全部權限複製到另一個專案（新增專案時）。
    既有的權限只在勾選「覆蓋」時改寫。可能新增系統管理員，所以需要再次確認身分。"""
    deny = _require_platform_admin()
    if deny:
        return deny
    from ..auth import clean_username

    mode = request.form.get("mode")
    overwrite = request.form.get("overwrite") == "1"
    regs = {p.code: p for p in registry.projects()}
    pairs = []  # (帳號, 專案, (角色, 系統管理員))
    if mode == "user":
        src = User.query.filter_by(username=clean_username(request.form.get("from_user"))).first()
        dst = User.query.filter_by(username=clean_username(request.form.get("to_user"))).first()
        if src is None or dst is None or src.id == dst.id:
            flash("請輸入兩個不同、已存在的帳號。", "error")
            return redirect(url_for("portal.accounts") + "#copy")
        for code, gr in grants.grants_of(src).items():
            if code in regs:
                pairs.append((dst, regs[code], (gr.role, gr.sys_admin)))
        label = f"{src.username} → {dst.username}"
    elif mode == "project":
        a, b = regs.get(request.form.get("from_project") or ""), regs.get(request.form.get("to_project") or "")
        if a is None or b is None or a.code == b.code:
            flash("請選擇兩個不同的專案。", "error")
            return redirect(url_for("portal.accounts") + "#copy")
        for gr in PortalGrant.query.filter_by(project=a.code):
            pairs.append((db.session.get(User, gr.user_id), b, (gr.role, gr.sys_admin)))
        label = f"{a.name} → {b.name}"
    else:
        abort(400)
    err = _reauth("複製權限")
    if err:
        flash(err, "error")
        return redirect(url_for("portal.accounts") + "#copy")
    done, skipped = 0, []
    for user, proj, (role, sa) in pairs:
        if role not in proj.grant_roles or grants.is_emergency(user) or user.disabled_at is not None:
            skipped.append(f"{user.username}（{proj.name}）")
            continue
        if not overwrite and PortalGrant.query.filter_by(user_id=user.id, project=proj.code).first():
            skipped.append(f"{user.username}（{proj.name} 已有權限）")
            continue
        if grants.apply(user, proj, (role, proj.effective_sa(role, sa)), current_user):
            done += 1
    db.session.add(AuditLog(action="grant_copy", actor_id=current_user.id, target=label[:128],
                            detail=f"複製權限 {label}：{done} 筆" + (f"；略過 {'、'.join(skipped)}" if skipped else "")))
    db.session.commit()
    flash(f"已複製 {done} 筆權限" + (f"；略過 {len(skipped)} 筆：{'、'.join(skipped[:10])}" if skipped else "") + "。", "success")
    return redirect(url_for("portal.accounts"))


# ---------------------------------------------------------------- 專案、代理權限總覽


@bp.get("/admin/settings/projects")
def projects():
    deny = _require_platform_admin()
    if deny:
        return deny
    items = []
    for code, p in registry.load_all().items():
        row = db.session.get(PortalProject, code)
        n = PortalGrant.query.filter_by(project=code).count()
        items.append({"p": p, "state": card_state(p) if p.ok else "error", "row": row, "grants": n,
                      "last": _last_contact(code), "logo": _logo_url(code)})
    return render_template("projects.html", tab="projects", items=items)


@bp.get("/logo/<code>")
def logo(code):
    """專案卡片的 Logo：只給能進這個專案的帳號（和以後台身分登入的平台管理員），其他人一律 404。"""
    if not current_user.is_authenticated:
        abort(404)
    proj = registry.get(code)
    admin = current_user.is_admin and not session.get(FRONT_ONLY)
    if not admin and (proj is None or grants.entry_for(current_user, proj) is None):
        abort(404)
    if logos.version(code) is None:
        abort(404)
    resp = send_file(logos.path(code), mimetype="image/png")
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp


@bp.post("/admin/settings/projects/<code>/logo")
def project_logo(code):
    deny = _require_platform_admin()
    if deny:
        return deny
    if code not in registry.load_all() or logos.path(code) is None:
        abort(404)
    if request.form.get("remove"):
        if logos.remove(code):
            db.session.add(AuditLog(action="project_logo", actor_id=current_user.id, target=code, detail="移除"))
            db.session.commit()
            flash(f"已移除 {code} 的 Logo", "ok")
    else:
        f = request.files.get("logo")
        try:
            if f is None or not f.filename:
                raise logos.LogoError("請選擇圖檔")
            logos.save(code, f.stream)
        except logos.LogoError as e:
            flash(str(e), "error")
        else:
            db.session.add(AuditLog(action="project_logo", actor_id=current_user.id, target=code, detail="上傳"))
            db.session.commit()
            flash(f"已更新 {code} 的 Logo", "ok")
    return redirect(url_for("portal.projects") + "#logos", 303)


@bp.get("/admin/settings/delegations-overview")
def delegations_overview():
    deny = _require_platform_admin()
    if deny:
        return deny
    return render_template("delegations_overview.html", tab="delegations", projects=registry.projects())


HOST_STATUS = {"pending": "排隊中", "running": "分析中", "done": "完成", "error": "失敗"}


@bp.route("/host-analysis")
def host_analysis():
    """主機分析：硬體與入口、各專案的服務狀態（只限平台管理員）。"""
    r = _require_platform_admin()
    if r:
        return r
    history = HostAnalysis.query.order_by(HostAnalysis.id.desc()).limit(30).all()
    rid = request.args.get("id", type=int)
    row = next((x for x in history if x.id == rid), None)
    if row is None:  # 沒有指定：最新一份有內容的；都沒有就是最新一列
        row = next((x for x in history if x.data_md), history[0] if history else None)
    busy = any(x.status in ("pending", "running") for x in history)
    return render_template("host_analysis.html", tab="host", row=row, history=history, busy=busy,
                           labels=HOST_STATUS, daily=sysconf.get("host_analysis_daily"),
                           at=sysconf.get("host_analysis_time"), ai_enabled=prov.get_setting("ai_enabled"))


@bp.route("/host-analysis/run", methods=["POST"])
def host_analysis_run():
    r = _require_platform_admin()
    if r:
        return r
    if hostreport.queue("manual") is None:
        flash("已經有一次分析在排隊或進行中", "error")
    else:
        db.session.add(AuditLog(action="host_analysis", actor_id=current_user.id, target="", detail="立即分析"))
        db.session.commit()
        flash("已排入分析，約一分鐘內完成；請重新整理本頁查看", "ok")
    return redirect(url_for("portal.host_analysis"), 303)


@bp.route("/host-analysis/config", methods=["POST"])
def host_analysis_config():
    r = _require_platform_admin()
    if r:
        return r
    daily = bool(request.form.get("host_analysis_daily"))
    at = request.form.get("host_analysis_time", "").strip()
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", at):
        flash("時間格式是 HH:MM（00:00–23:59）", "error")
        return redirect(url_for("portal.host_analysis"), 303)
    sysconf.put("host_analysis_daily", daily, current_user)
    sysconf.put("host_analysis_time", at, current_user)
    db.session.add(AuditLog(action="host_analysis", actor_id=current_user.id, target="",
                            detail=f"每天自動分析：{'開啟，' + at if daily else '關閉'}"))
    db.session.commit()
    flash("已儲存", "ok")
    return redirect(url_for("portal.host_analysis"), 303)

