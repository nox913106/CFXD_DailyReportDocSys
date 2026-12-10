"""專案成員（AUTH_MODE=portal）：帳號與角色以平台入口為準。

- apply_member：把入口的一位成員（成員名單或進入票）套用到本專案的 user 列。
  連結規則：portal_uid == sub 而且帳號名稱相同的列 → 否則 username 相同且還沒連結的列（綁定）→ 否則新增。
  portal_uid 相同但帳號名稱不同（入口還原或重新安裝後編號重複使用）：不改名、不轉移，解除舊列的連結
  （舊列的資料仍屬於原帳號；不在名單上時由同步改為訪客）。
  同一個帳號名稱已連結到另一個入口帳號時不套用（記為衝突，健康檢查「帳號連結衝突」，並要求同步）。
  入口的帳號編號世代（epoch，入口安裝與每次還原時更新）改變時，同步先清除所有連結，再依帳號名稱重新連結。
- 本專案自己的本機緊急帳號（有密碼、沒有連結入口）不受名單影響（退回本機登入時仍可使用）。
- apply_roster / sync：成員名單同步（維護服務每 5 分鐘、入口名單版本改變、切換到入口登入、還原備份後）。
  名單上沒有的帳號改為訪客（沒有權限；不刪除，關聯資料仍有效）。一次會移除過多成員時整批不套用（mass-demotion guard）。
- 角色變更不再是二線管理員時撤銷其代理授權（DLG-08，帳號管理頁與入口同步共用 revoke_delegations）。
- 入口提升權限（角色變高、成為系統管理員、新成員就是系統管理員或平台緊急帳號）：稽核 portal_privilege，
  並視設定以本專案的 Teams 通知。

user 列一律不刪除（15 個關聯，見 models）；沒有權限 = role guest。
"""

import logging
from datetime import datetime, timedelta

from . import db, sysconf
from .models import ADMIN_ELIGIBLE_ROLES, ASSIGNABLE_ROLES, ROLE_LABELS, ApprovalDelegation, AuditLog, User

log = logging.getLogger("dailyreport.members")

ROLE_RANK = {"guest": 0, "viewer": 1, "first_line": 2, "second_line": 3, "file_manager": 4, "admin": 5}
SYNC_MINUTES = 5
MASS_DEMOTION_MIN = 3  # 一次移除 ≥ 3 位而且超過一半的成員：暫停套用


def role_label(role):
    return ROLE_LABELS.get(role, role or "（無）")


def _effective_sa(role, sa):
    return bool(sa) and role in ADMIN_ELIGIBLE_ROLES


# ---------------------------------------------------------------- 代理授權（DLG-08）


def revoke_delegations(user, actor=None, reason="角色變更，自動撤銷代理"):
    """user 不再是二線管理員：撤銷他作為代理人的有效授權（呼叫端 commit）。回傳撤銷筆數。"""
    n = 0
    for dl in ApprovalDelegation.query.filter_by(delegate_id=user.id, revoked_at=None):
        dl.revoked_at = datetime.now()
        n += 1
    if n:
        db.session.add(AuditLog(action="delegation", actor_id=actor.id if actor else None, target=user.username[:128],
                                detail=f"{reason}（{n} 筆）"))
    return n


# ---------------------------------------------------------------- 一位成員


def normalize(m):
    """入口成員名單或票上的一位成員 → {sub, usr, name, email, kind, role, sa}；格式不對丟出 ValueError。"""
    from .auth import clean_username

    if not isinstance(m, dict):
        raise ValueError("不是物件")
    sub, usr = m.get("sub"), m.get("usr")
    if type(sub) is not int or sub < 1:
        raise ValueError("sub")
    if not isinstance(usr, str) or not usr or clean_username(usr) != usr or "#" in usr:
        raise ValueError(f"帳號 {str(usr)[:64]!r}")
    name, email = m.get("name") or "", m.get("email") or ""
    if not isinstance(name, str) or not isinstance(email, str) or len(name) > 256 or len(email) > 256:
        raise ValueError("名稱或 Email")
    kind, role, sa = m.get("kind"), m.get("role"), m.get("sa", False)
    if kind not in ("ad", "local"):
        raise ValueError(f"kind {kind!r}")
    if type(sa) is not bool:
        raise ValueError("sa")
    if role == "admin":
        if kind != "local":
            raise ValueError("平台緊急帳號（admin）只限本機帳號")
    elif role not in ASSIGNABLE_ROLES or role == "guest":
        raise ValueError(f"角色 {role!r}")
    return {"sub": sub, "usr": usr, "name": name, "email": email, "kind": kind, "role": role, "sa": sa}


def from_claims(claims):
    return normalize({"sub": claims["sub"], "usr": claims["usr"], "name": claims["name"], "email": claims["email"],
                      "kind": claims["amr"], "role": claims["role"], "sa": claims["sa"]})


def _unlink(user, sub, usr):
    """portal_uid 已改屬入口的另一個帳號：解除這一列的連結（不改名、不轉移資料），撤銷它的工作階段。不 commit。"""
    from .security import revoke_user_sessions

    user.portal_uid = None
    revoke_user_sessions(user.id)
    db.session.add(AuditLog(action="portal_sync", actor_id=None, target=user.username[:128],
                            detail=f"入口帳號編號 {sub} 現在是 {usr}（入口還原或重新安裝）：解除與本帳號的連結"[:500]))
    db.session.flush()


def _link(m):
    """回傳 (user, created, 錯誤訊息)。"""
    user = User.query.filter_by(portal_uid=m["sub"]).first()
    if user is not None:
        if user.username == m["usr"]:
            return user, False, None
        _unlink(user, m["sub"], m["usr"])
    user = User.query.filter_by(username=m["usr"]).first()
    if user is not None:
        if user.portal_uid is not None:
            return None, False, f"{m['usr']}：已連結到另一個入口帳號（{user.portal_uid}），這次是 {m['sub']}"
        user.portal_uid = m["sub"]
        return user, False, None
    user = User(username=m["usr"], portal_uid=m["sub"])
    user.set_role("guest")
    db.session.add(user)
    return user, True, None


def apply_member(m, source="sync", now=None):
    """套用一位成員（m = normalize 的結果）。回傳 (user, info)；user 為 None 時 info["conflict"] 是原因。
    info：created、changes（文字清單）、elevated（文字或 None）。不 commit。"""
    now = now or datetime.now()
    with db.session.no_autoflush:
        user, created, err = _link(m)
    if user is None:
        log.warning("入口成員無法連結：%s", err)
        return None, {"conflict": err}
    old_role = "guest" if created else (user.role or "guest")
    old_sa = False if created else _effective_sa(user.role, user.sys_admin)
    role, sa = m["role"], _effective_sa(m["role"], m["sa"])
    changes = []
    if created:
        changes.append("新增帳號")
    if (user.display_name or "") != m["name"]:
        user.display_name = m["name"] or None
    if (user.email or "") != m["email"]:
        user.email = m["email"] or None
    if user.role != role:
        changes.append(f"{role_label(old_role)} → {role_label(role)}")
        user.set_role(role)
        if role != "second_line":
            revoke_delegations(user)
    if bool(user.sys_admin) != sa:
        user.sys_admin = sa
    if old_sa != sa:
        changes.append("指派為系統管理員" if sa else "移除系統管理員")
    user.synced_at = now
    elevated = None
    if created:
        if sa or role == "admin":
            elevated = f"新成員 {role_label(role)}" + ("・系統管理員" if sa else "")
    elif ROLE_RANK.get(role, 0) > ROLE_RANK.get(old_role, 0) or (sa and not old_sa):
        elevated = f"{role_label(old_role)}{'・系統管理員' if old_sa else ''} → {role_label(role)}{'・系統管理員' if sa else ''}"
    if changes:
        suffix = "（入口同步）" if source == "sync" else "（從入口進入）"
        db.session.add(AuditLog(action="portal_sync", actor_id=None, target=user.username[:128],
                                detail=("；".join(changes) + suffix)[:500]))
    if elevated:
        _alert(user, elevated)
    return user, {"created": created, "changes": changes, "elevated": elevated}


def _alert(user, what):
    db.session.add(AuditLog(action="portal_privilege", actor_id=None, target=user.username[:128],
                            detail=f"入口變更權限：{user.name} {what}"[:500]))
    if not sysconf.get("portal_alert_teams"):
        return
    from . import teams

    if teams.webhook():
        teams.enqueue_text("入口權限提升", f"入口變更權限：{user.name}（{user.username}） {what}")


# ---------------------------------------------------------------- 成員名單同步


def _state(result, rev=None):
    sysconf.put("portal_last_sync", result["at"])
    sysconf.put("portal_last_sync_result", result)
    if rev is not None:
        sysconf.put("portal_rev_seen", rev)
    sysconf.put("portal_sync_request", "")


def _project_local():
    """本專案自己的本機緊急帳號（有密碼、沒有連結入口）：入口名單不管理（入口登入時不能用，退回本機登入時仍可用）。"""
    return User.password_hash.isnot(None) & User.portal_uid.is_(None)


def apply_roster(data, force=False, now=None):
    """套用入口的成員名單 {rev, members:[…]}。回傳結果 dict（也存在 portal_last_sync_result）。"""
    now = now or datetime.now()
    result = {"ok": True, "at": now.isoformat(timespec="seconds"), "rev": data.get("rev"), "members": 0,
              "created": 0, "changed": 0, "demoted": 0, "conflicts": [], "skipped": [], "paused": 0,
              "paused_rev": None, "error": ""}
    epoch = data.get("epoch") if isinstance(data.get("epoch"), str) else ""
    relinked = 0
    if epoch and epoch != (sysconf.get("portal_epoch_seen") or ""):
        # 入口的帳號編號世代改變（入口還原、重新安裝）：編號可能已給了別人，先清除所有連結，再依帳號名稱重新連結
        relinked = User.query.filter(User.portal_uid.isnot(None)).update({User.portal_uid: None},
                                                                         synchronize_session=False)
        if relinked:
            db.session.add(AuditLog(action="portal_sync", actor_id=None, target="入口帳號編號",
                                    detail=f"入口還原或重新安裝：清除 {relinked} 個帳號的入口連結，依帳號名稱重新連結（入口同步）"))
        db.session.expire_all()
    result["relinked"] = relinked
    before = User.query.filter(User.role != "guest", ~User.username.contains("#"), ~_project_local()).count()
    seen = set()
    for raw in data.get("members") or []:
        try:
            m = normalize(raw)
        except ValueError as e:
            result["skipped"].append(f"{str(raw.get('usr') if isinstance(raw, dict) else raw)[:64]}：{e}")
            continue
        user, info = apply_member(m, "sync", now)
        if user is None:
            result["conflicts"].append(info["conflict"])
            continue
        db.session.flush()
        seen.add(user.id)
        result["members"] += 1
        result["created"] += int(info["created"])
        result["changed"] += int(bool(info["changes"]) and not info["created"])
    demote = [u for u in User.query.filter(User.role != "guest", ~_project_local()).order_by(User.id)
              if u.id not in seen and "#" not in u.username]
    if not force and len(demote) >= MASS_DEMOTION_MIN and len(demote) * 2 > before:
        db.session.rollback()
        result.update(ok=False, paused=len(demote), paused_rev=data.get("rev"), members=0, created=0, changed=0,
                      error=f"入口成員清單異常：本次同步會移除 {len(demote)} 位成員的權限，已暫停套用")
        log.error("%s（本專案目前 %d 位成員）", result["error"], before)
        _state(result)
        db.session.commit()
        return result
    for u in demote:
        old = u.role
        u.set_role("guest")
        revoke_delegations(u)
        db.session.add(AuditLog(action="portal_sync", actor_id=None, target=u.username[:128],
                                detail=f"{role_label(old)} → {role_label('guest')}（入口成員名單沒有此帳號；入口同步）"))
        result["demoted"] += 1
    _state(result, data.get("rev"))
    if epoch:
        sysconf.put("portal_epoch_seen", epoch)
    db.session.commit()
    return result


def sync(force=False, now=None):
    """向入口取得成員名單並套用；入口連不上時記錄失敗（下次排程再試）。"""
    from .portal import client

    now = now or datetime.now()
    try:
        data = client.members()
    except client.PortalUnavailable as e:
        db.session.rollback()
        result = {"ok": False, "at": now.isoformat(timespec="seconds"), "error": f"入口無法連線：{e}"[:300],
                  "conflicts": [], "paused": 0, "paused_rev": None}
        _state(result)
        db.session.commit()
        return result
    return apply_roster(data, force=force, now=now)


def request_sync():
    """請維護服務盡快同步（不 commit）。重複要求只會同步一次。"""
    if not sysconf.get("portal_sync_request"):
        sysconf.put("portal_sync_request", datetime.now().isoformat(timespec="seconds"))


def note_rev(rev):
    """入口回報的名單版本與上次同步的不同：要求同步（每個版本只要求一次；被暫停套用的版本不再重複要求）。"""
    if rev == sysconf.get("portal_rev_seen"):
        return
    last = sysconf.get("portal_last_sync_result") or {}
    if isinstance(last, dict) and last.get("paused_rev") == rev:
        return
    if not sysconf.get("portal_sync_request"):
        request_sync()
        db.session.commit()


def sync_due(now=None):
    now = now or datetime.now()
    if sysconf.get("portal_sync_request"):
        return True
    try:
        last = datetime.fromisoformat(sysconf.get("portal_last_sync") or "")
    except ValueError:
        return True
    return now - last >= timedelta(minutes=SYNC_MINUTES)


def last_result():
    r = sysconf.get("portal_last_sync_result")
    return r if isinstance(r, dict) else {}
