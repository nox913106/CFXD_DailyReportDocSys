"""入口端：專案權限（portal_grant）的規則、版本號與保護。

- 平台緊急帳號：role=admin、有本機密碼、沒有停用（帳號不含 #）。以 admin 角色進入每個登記的專案（D-10）。
- 平台管理員：平台緊急帳號，或屬於「平台管理員群組」的 AD 帳號（user.sys_admin，每次 AD 登入重新判斷）。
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


def platform_admin_label(user):
    if is_emergency(user):
        return "平台緊急帳號"
    if user.sys_admin and user.disabled_at is None:
        return "AD 群組"
    return ""


def grants_of(user):
    """{專案代號: PortalGrant}"""
    return {g.project: g for g in PortalGrant.query.filter_by(user_id=user.id)}


def _real(user):
    """資料庫中的角色與旗標（前台登入的降級只改了這次請求的物件，見 models.load_user）。"""
    if user.id is None:  # 這次登入才建立的帳號
        db.session.flush()
    row = db.session.query(User.role, User.sys_admin, User.password_hash, User.disabled_at, User.username).filter(
        User.id == user.id).one()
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
    if real.sys_admin:
        return True
    regs = {p.code: p for p in registry.projects()}
    for g in PortalGrant.query.filter_by(user_id=user.id):
        p = regs.get(g.project)
        if p is not None and p.bo_ok(g.role, g.sys_admin):
            return True
    return False


def pending_query():
    """等待開通：AD 帳號（member）、沒有任何專案權限、沒有停用、不是平台管理員。"""
    has = db.session.query(PortalGrant.id).filter(PortalGrant.user_id == User.id).exists()
    return User.query.filter(User.role == "member", User.disabled_at.is_(None), ~User.username.contains("#"),
                             User.sys_admin.isnot(True), ~has)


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


def set_disabled(user, disabled, actor):
    """停用 / 啟用 AD 帳號：撤銷入口的工作階段、該帳號有權限的專案名單版本 + 1。"""
    user.disabled_at = datetime.now() if disabled else None
    if disabled:
        revoke_portal_sessions(user.id)
    for code in grants_of(user):
        bump_rev(code)
    _audit(actor, "user_disable" if disabled else "user_enable", user.username,
           "停用帳號（入口與所有專案的登入立即失效）" if disabled else "啟用帳號")
