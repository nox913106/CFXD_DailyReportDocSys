"""入口端：專案權限（portal_grant）的規則、版本號與保護。

- 平台緊急帳號：role=admin、有本機密碼、沒有停用（帳號不含 #）。以 admin 角色進入每個登記的專案（D-10）。
- 平台管理員（沒有停用，三種來源，效果相同）：
  (a) 平台緊急帳號；
  (b) 屬於「平台管理員群組」的 AD 帳號（user.sys_admin，每次 AD 登入重新判斷，群組變更時清除）；
  (c) 個別指定的 AD 帳號（user.platform_admin，v5.5.0；由平台管理員在帳號管理或主機指令設定，群組的判斷永遠不會清除）。
  平台管理員身分只決定入口後台；專案的權限仍是 portal_grant（只有平台緊急帳號在每個專案都是本機緊急帳號）。
- 一般 AD 帳號（role=member）：每個專案一筆 portal_grant（角色 + 系統管理員）；沒有這筆 = 沒有權限。
- 每次變更：該筆 gver + 1（專案的工作階段在下一次向入口確認時失效、以新角色重新進入），該專案的名單版本
  portal_project.rev + 1（專案維護服務看到後重新同步成員名單）。
"""

from datetime import datetime

from .. import db
from ..models import AuditLog, PortalGrant, PortalProject, User, UserSession


def is_emergency(user):
    """平台緊急帳號（本機帳號，不經 AD）。"""
    return (user is not None and user.role == "admin" and bool(user.password_hash) and "#" not in user.username
            and user.disabled_at is None)


SOURCE_EMERGENCY = "平台緊急帳號"
SOURCE_GROUP = "AD 群組"
SOURCE_INDIVIDUAL = "個別指定"


def platform_admin_sources(user):
    """這個帳號目前是平台管理員的來源（依序：平台緊急帳號、AD 群組、個別指定）；不是平台管理員（含停用）時是空的。
    user 可以是 User 或 _real 的資料列。"""
    if user is None or user.disabled_at is not None:
        return []
    if is_emergency(user):
        return [SOURCE_EMERGENCY]
    out = []
    if user.sys_admin:
        out.append(SOURCE_GROUP)
    if getattr(user, "platform_admin", False):
        out.append(SOURCE_INDIVIDUAL)
    return out


def platform_admin_label(user):
    """「平台緊急帳號」「AD 群組」「個別指定」「AD 群組、個別指定」或空字串。"""
    return "、".join(platform_admin_sources(user))


def is_platform_admin(user):
    return bool(platform_admin_sources(user))


def grants_of(user):
    """{專案代號: PortalGrant}"""
    return {g.project: g for g in PortalGrant.query.filter_by(user_id=user.id)}


def _real(user):
    """資料庫中的角色與旗標（前台登入的降級只改了這次請求的物件，見 models.load_user）。"""
    if user.id is None:  # 這次登入才建立的帳號
        db.session.flush()
    row = db.session.query(User.role, User.sys_admin, User.platform_admin, User.password_hash, User.disabled_at,
                           User.username).filter(User.id == user.id).one()
    return row


def real_platform_admin_label(user):
    """資料庫中的身分是不是平台管理員（platform_admin_label；不受前台登入的降級影響）。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return ""
    return platform_admin_label(_real(user))


def entry_for(user, proj):
    """這個帳號進入專案 proj（registry.Project）的 (角色, 系統管理員, gver)；沒有權限時 None。"""
    real = _real(user)
    if real.disabled_at is not None or "#" in real.username:
        return None
    if real.role == "admin" and real.password_hash:
        return "admin", False, 0
    g = PortalGrant.query.filter_by(user_id=user.id, project=proj.code).first()
    if g is None or g.role not in proj.grant_roles:
        return None
    return g.role, proj.effective_sa(g.role, g.sys_admin), g.gver


def backoffice_ok(user):
    """入口後台登入（/admin）：平台管理員、平台緊急帳號，或至少在一個專案可以使用後台（二線以上或系統管理員）。"""
    from . import registry

    real = _real(user)
    if real.disabled_at is not None:
        return False
    if real.role == "admin" and real.password_hash:
        return True
    if real.sys_admin or real.platform_admin:  # 平台管理員（AD 群組或個別指定）
        return True
    regs = {p.code: p for p in registry.projects()}
    for g in PortalGrant.query.filter_by(user_id=user.id):
        p = regs.get(g.project)
        if p is not None and p.bo_ok(g.role, g.sys_admin):
            return True
    return False


def pending_query():
    """等待開通：AD 帳號（member）、沒有任何專案權限、沒有停用、不是平台管理員（AD 群組或個別指定）。"""
    has = db.session.query(PortalGrant.id).filter(PortalGrant.user_id == User.id).exists()
    return User.query.filter(User.role == "member", User.disabled_at.is_(None), ~User.username.contains("#"),
                             User.sys_admin.isnot(True), User.platform_admin.isnot(True), ~has)


def new_epoch():
    """新的帳號編號世代（入口安裝、每次還原後）：專案看到不同的世代時依帳號名稱重新連結，
    不會把重複使用的編號（還原後的序號、重新安裝）當成原來的人。呼叫端 commit。"""
    import secrets

    from .. import sysconf

    epoch = secrets.token_hex(8)
    sysconf.put("portal_uid_epoch", epoch)
    return epoch


def bump_rev(code):
    """專案名單版本 + 1（沒有紀錄時建立）。"""
    from sqlalchemy.dialects.postgresql import insert

    stmt = insert(PortalProject).values(code=code, rev=2)
    db.session.execute(stmt.on_conflict_do_update(index_elements=[PortalProject.code],
                                                  set_={"rev": PortalProject.rev + 1}))


def revoke_portal_sessions(user_id, keep_sid=None):
    """入口的工作階段（專案在下一次向入口確認時看到 logged_out）。呼叫端 commit。"""
    q = UserSession.query.filter(UserSession.user_id == user_id)
    if keep_sid:
        q = q.filter(UserSession.id != keep_sid)
    return q.delete(synchronize_session=False)


def _audit(actor, action, target, detail):
    db.session.add(AuditLog(action=action, actor_id=actor.id if actor else None, target=(target or "")[:128],
                            detail=(detail or "")[:500]))


def describe(proj, old, new):
    """稽核說明：old / new 是 (角色, 系統管理員) 或 None。"""
    name = proj.name
    if new is None:
        return f"{name}：移除權限"
    if old is None:
        return f"{name}：新增權限（{proj.role_label(new[0])}" + ("・系統管理員" if new[1] else "") + "）"
    parts = []
    if old[0] != new[0]:
        parts.append(f"{proj.role_label(old[0])} → {proj.role_label(new[0])}")
    if old[1] and not new[1]:
        parts.append("移除系統管理員")
    elif new[1] and not old[1]:
        parts.append("新增系統管理員")
    return f"{name}：" + "；".join(parts)


def other_sys_admins(proj, user_id):
    """除了 user_id 以外，這個專案還有幾位實際生效的系統管理員（沒有停用）。"""
    n = 0
    q = (db.session.query(PortalGrant, User).join(User, User.id == PortalGrant.user_id)
         .filter(PortalGrant.project == proj.code, PortalGrant.sys_admin.is_(True), PortalGrant.user_id != user_id,
                 User.disabled_at.is_(None)))
    for g, _u in q:
        if proj.effective_sa(g.role, True):
            n += 1
    return n


def sys_admins_after(proj, changes, lock=False):
    """套用 changes（{帳號 id: (角色, 實際生效的系統管理員) 或 None}）之後，這個專案實際生效的系統管理員人數（沒有停用）。
    帳號管理清單一次套用多項變更時判斷「最後一位系統管理員」（v5.7.0；單筆變更見 other_sys_admins）。
    lock=True：重新讀取並鎖住這些列直到 commit（身分確認之後的再次檢查，別人不能在檢查與寫入之間取消）。"""
    n = 0
    q = (db.session.query(PortalGrant, User).join(User, User.id == PortalGrant.user_id)
         .filter(PortalGrant.project == proj.code, PortalGrant.sys_admin.is_(True), User.disabled_at.is_(None)))
    if lock:
        q = q.order_by(PortalGrant.user_id).with_for_update().populate_existing()
    for g, _u in q:
        if g.user_id not in changes and proj.effective_sa(g.role, True):
            n += 1
    return n + sum(1 for new in changes.values() if new and new[1])


class GrantError(ValueError):
    pass


def check_change(user, proj, role, sa):
    """變更前的檢查。role=None 表示移除權限。回傳 (old, new)：(角色, 實際生效的系統管理員) 或 None。"""
    if is_emergency(user):
        raise GrantError("平台緊急帳號在每個專案都是系統管理員（本機緊急帳號），不需要設定專案權限。")
    if user.disabled_at is not None:
        raise GrantError("帳號已停用，請先啟用。")
    if "#" in user.username:
        raise GrantError("這個帳號不能設定權限。")
    if role is not None and role not in proj.grant_roles:
        raise GrantError(f"{proj.name} 沒有這個角色。")
    g = PortalGrant.query.filter_by(user_id=user.id, project=proj.code).first()
    old = (g.role, proj.effective_sa(g.role, g.sys_admin)) if g is not None else None
    new = (role, proj.effective_sa(role, sa)) if role is not None else None
    return old, new


def sa_removed(old, new):
    return bool(old and old[1]) and not (new and new[1])


def sa_changed(old, new):
    return bool(old and old[1]) != bool(new and new[1])


def apply(user, proj, new, actor, action="grant_set"):
    """寫入一筆權限（new=None 刪除）。有變更時 gver + 1、專案名單版本 + 1、寫稽核。回傳說明或 None（沒有變更）。"""
    g = PortalGrant.query.filter_by(user_id=user.id, project=proj.code).first()
    old = (g.role, proj.effective_sa(g.role, g.sys_admin)) if g is not None else None
    if old == new:
        return None
    now = datetime.now()
    if new is None:
        db.session.delete(g)
    else:
        if g is None:
            g = PortalGrant(user_id=user.id, project=proj.code, role=new[0], sys_admin=new[1], gver=1)
            db.session.add(g)
        else:
            g.role, g.sys_admin, g.gver = new[0], new[1], (g.gver or 0) + 1
        g.updated_at, g.updated_by_id = now, actor.id if actor else None
    bump_rev(proj.code)
    text = describe(proj, old, new)
    _audit(actor, action, user.username, text)
    if sa_changed(old, new):
        from .. import teams

        teams.portal_event("p_sys_admin", username=user.username, project=proj.name, detail=text,
                           actor=getattr(actor, "name", "") or "主機指令")
    return text


ENABLE_RESTORES = "恢復平台管理員（個別指定）"


def set_disabled(user, disabled, actor):
    """停用 / 啟用 AD 帳號：撤銷入口的工作階段、該帳號有權限的專案名單版本 + 1。
    個別指定（platform_admin）停用時保留（AD 不會重新判斷，啟用時恢復）：停用與啟用這種帳號時稽核註明、送 Teams
    「平台管理員變更」；網頁啟用前要求再次確認身分（views.account_disable）。"""
    user.disabled_at = datetime.now() if disabled else None
    if disabled:
        revoke_portal_sessions(user.id)
    for code in grants_of(user):
        bump_rev(code)
    if disabled:
        text = "停用帳號（入口與所有專案的登入立即失效）"
        extra = "；個別指定的平台管理員保留，啟用時恢復" if user.platform_admin else ""
    else:
        text = "啟用帳號"
        extra = "；" + ENABLE_RESTORES if user.platform_admin else ""
    _audit(actor, "user_disable" if disabled else "user_enable", user.username, text + extra)
    if user.platform_admin:
        from .. import teams

        what = ("停用帳號，暫時不是平台管理員（個別指定保留）" if disabled else f"啟用帳號，{ENABLE_RESTORES}")
        teams.portal_event("p_platform_admin", username=user.username, detail=f"{user.username}：{what}",
                           actor=getattr(actor, "name", "") or "主機指令")


# ---------------------------------------------------------------- 個別指定的平台管理員（v5.5.0）


def check_platform_admin(user, on):
    """設為（on=True）/ 取消個別指定前的檢查（網頁與主機指令共用）。不能指定時 GrantError。
    已有旗標時一律可以取消（例如舊版殘留在後來改成本機帳號的資料列上），不會留下取消不了的旗標。"""
    if not on and user.platform_admin:
        return
    if "#" in user.username:
        raise GrantError("這個帳號不能設定平台管理員。")
    if user.password_hash or user.kind == "local":
        if user.disabled_at is not None:
            raise GrantError(f"{user.username} 是已停用的本機帳號，不能設定平台管理員。")
        raise GrantError(f"{user.username} 是平台緊急帳號（本機帳號），一律是平台管理員，不需要個別指定。")
    if user.role == "admin":  # 沒有密碼的 admin 列（入口名單或救援帳號）：不是平台管理員
        raise GrantError(f"{user.username} 是保留的帳號，不能設定平台管理員。")
    if on and user.disabled_at is not None:
        raise GrantError(f"{user.username} 已停用，請先啟用帳號再設為平台管理員。")


def set_platform_admin(user, on, actor, host_user=None):
    """設定個別指定的旗標，寫稽核（platform_admin）與 Teams 通知（p_platform_admin）。回傳說明或 None（沒有變更）。
    actor=None 表示主機指令（host_user 是執行的主機帳號）。取消後不再是平台管理員時，security._on_flush 撤銷這個帳號的
    入口工作階段（後台與一般；專案在下一次向入口確認時一併登出），與失去平台管理員群組相同。呼叫端 commit。"""
    check_platform_admin(user, on)
    if bool(user.platform_admin) == bool(on):
        return None
    user.platform_admin = bool(on)
    if on:
        text = "個別指定為平台管理員"
    else:
        if user.disabled_at is not None or "#" in user.username:
            rest = "（帳號已停用）"
        elif is_emergency(user):
            rest = "（仍是平台管理員：平台緊急帳號）"
        elif user.sys_admin:
            rest = "（仍是平台管理員：AD 群組）"
        else:
            rest = "（不再是平台管理員，入口的工作階段已撤銷）"
        text = "取消個別指定的平台管理員" + rest
    who = (actor.name if actor is not None else f"主機指令（{host_user or 'root'}）")
    detail = text + ("" if actor is not None else f"；主機使用者 {host_user or 'root'}")
    _audit(actor, "platform_admin", user.username, detail)
    from .. import teams

    teams.portal_event("p_platform_admin", username=user.username, actor=who, detail=f"{user.username}：{text}")
    return text


def platform_admins():
    """目前生效的平台管理員與停用但仍有旗標的帳號：[(User, 來源清單)]，依帳號排序（主機指令 list、健康檢查）。"""
    q = User.query.filter((User.role == "admin") | User.sys_admin.is_(True) | User.platform_admin.is_(True))
    out = []
    for u in q.order_by(User.username):
        if "#" in u.username:
            continue
        if u.role == "admin" and not u.password_hash:
            continue  # 沒有密碼的 admin 列（入口名單或救援帳號），不是平台管理員
        out.append((u, platform_admin_sources(u)))
    return out
