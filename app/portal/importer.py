"""入口端：從專案匯入帳號與登入設定（主機以 root 管線執行：flask_p export-* | flask_portal import-*）。

帳號（import_accounts，SPEC §13.1）：
- AD 帳號，角色不是訪客 → 平台帳號（member）+ 該專案的權限（角色、系統管理員）
- AD 帳號，訪客 → 平台帳號，沒有權限（等待開通）
- 有效的本機緊急帳號（有密碼雜湊、帳號不含 #）→ 只有指定 emergency（--emergency-accounts）時才匯入為
  平台緊急帳號（U3，平台管理員、每個專案的本機緊急帳號），密碼雜湊沿用；沒有指定時略過並列出
  （專案的系統管理員可以自己建立本機帳號，不能因為匯入就成為整個平台的管理員）。
  入口已有同名的本機帳號：雜湊相同 → 合併；不同 → 以「<帳號>-<專案>」匯入並列出
- 同名但類型不同（AD／本機）→ 略過並列出；停用的帳號（含 #）→ 略過
可重複執行；--overwrite 時已有的權限改成專案目前的角色。dry_run 只回報、不寫入。
"""

import re

from .. import db, security, sysconf
from ..models import AuditLog, PortalGrant, User
from . import grants, registry

KINDS = {"ad": "AD", "local": "平台緊急帳號"}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._#-]{0,127}$")


class ImportError_(ValueError):  # noqa: N801  與內建 ImportError 區分
    pass


def _str(v, limit=256):
    return v.strip()[:limit] if isinstance(v, str) else ""


def import_accounts(code, data, dry_run=False, overwrite=False, emergency=False):
    """回傳 {"rows": [(帳號, 類型, 角色, 系統管理員, 動作)], "not_platform": [帳號], "counts": {...}}。"""
    proj = registry.get(code)
    if proj is None:
        raise ImportError_(f"專案 {code} 沒有登記（先執行 sudo rallydrs portal enroll --project {code}）")
    if not proj.protocols:
        raise ImportError_("請先升級此專案到 v5.2.0 以上")
    accounts = data.get("accounts") if isinstance(data, dict) else None
    if not isinstance(accounts, list):
        raise ImportError_("輸入不是 flask export-accounts 的格式")
    rows, not_platform = [], []

    def add(name, kind, role, sa, action):
        rows.append((name, KINDS.get(kind, kind), proj.role_label(role) if role else "", "是" if sa else "", action))

    for a in accounts:
        if not isinstance(a, dict):
            continue
        name = _str(a.get("username"), 128).lower()
        kind = "local" if a.get("kind") == "local" else "ad"
        role = _str(a.get("role"), 16)
        sa = bool(a.get("sys_admin"))
        if not NAME_RE.match(name):
            add(name or "?", kind, role, sa, "略過：帳號名稱格式不正確")
            continue
        if "#" in name:
            add(name, kind, role, sa, "略過：停用或保留的帳號")
            continue
        existing = User.query.filter_by(username=name).first()
        if kind == "local":
            pw = a.get("password_hash")
            if not isinstance(pw, str) or not pw or len(pw) > 256:
                add(name, kind, role, sa, "略過：本機帳號沒有密碼（已停用）")
                continue
            if not emergency:
                add(name, kind, role, sa, "略過：本機緊急帳號（要成為平台緊急帳號請加 --emergency-accounts）")
                continue
            target = name
            if existing is not None and not existing.password_hash:
                add(name, kind, role, sa, "略過：入口已有同名的 AD 帳號")
                continue
            if existing is not None and existing.password_hash == pw:
                add(name, kind, "admin", False, "合併：入口已有同名、同密碼的平台緊急帳號")
                continue
            if existing is not None:
                target = f"{name}-{code}"[:64]
                if User.query.filter_by(username=target).first() is not None:
                    add(name, kind, "admin", False, f"略過：{target} 已存在")
                    continue
            u = User(username=target, display_name=_str(a.get("display_name")) or "System Administrator",
                     email=_str(a.get("email")) or None, kind="local", password_hash=pw)
            u.set_role("admin")
            db.session.add(u)
            add(name, kind, "admin", False, "新增：平台緊急帳號" + (f"（同名的密碼不同，改名為 {target}）" if target != name else ""))
            continue
        # AD 帳號
        if existing is not None and existing.password_hash:
            add(name, kind, role, sa, "略過：入口已有同名的平台緊急帳號（本機帳號）")
            continue
        if role != "guest" and role not in proj.grant_roles:
            add(name, kind, role, sa, f"略過：{proj.name} 不能指派這個角色")
            continue
        created = existing is None
        if created:
            existing = User(username=name, display_name=_str(a.get("display_name")) or None,
                            email=_str(a.get("email")) or None, kind="ad")
            existing.set_role("member")
            db.session.add(existing)
            db.session.flush()
        if role == "guest":
            add(name, kind, role, False, "新增（等待開通）" if created else "略過：已存在，沒有權限可匯入")
            continue
        new = (role, proj.effective_sa(role, sa))
        if new[1] and not grants.is_platform_admin(existing):
            not_platform.append(name)
        gr = PortalGrant.query.filter_by(user_id=existing.id, project=code).first()
        if gr is not None and not overwrite:
            add(name, kind, role, new[1], ("新增帳號；" if created else "") + "略過：已有權限（--overwrite 才改寫）")
            continue
        changed = grants.apply(existing, proj, new, None, action="grant_set")
        add(name, kind, role, new[1], ("新增" if created else "合併") + ("：" + changed if changed else "：權限相同"))
    summary = {k: sum(1 for r in rows if r[4].startswith(k)) for k in ("新增", "合併", "略過")}
    if dry_run:
        db.session.rollback()
    else:
        db.session.add(AuditLog(action="import_accounts", actor_id=None, target=code,
                                detail=(f"從 {proj.name} 匯入帳號：新增 {summary['新增']}、合併 {summary['合併']}、"
                                        f"略過 {summary['略過']}" + ("（覆蓋既有權限）" if overwrite else "")
                                        + ("（含本機緊急帳號）" if emergency else "")
                                        + "（主機指令）")[:500]))
        db.session.commit()
    return {"rows": rows, "not_platform": not_platform, "counts": summary}


def import_login_config(code, data):
    """匯入專案目前生效的 AD 與登入安全設定（flask export-login-config）。回傳變更的設定名稱。"""
    if not isinstance(data, dict):
        raise ImportError_("輸入不是 flask export-login-config 的格式")
    changed = []
    for k in sysconf.LDAP_KEYS:
        if k not in data:
            continue
        v = data[k]
        if k == "ldap_timeout":
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 60:
                raise ImportError_(f"{k} 不正確")
        elif not isinstance(v, str) or len(v) > 256 * 1024:
            raise ImportError_(f"{k} 不正確")
        if sysconf.get(k) != v:
            sysconf.put(k, v)
            changed.append(k)
    for k, (lo, hi, _label, _unit, _hint) in security.SETTINGS.items():
        if k not in data:
            continue
        v = data[k]
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise ImportError_(f"{k} 必須介於 {lo}–{hi}")
        if security.setting(k) != v:
            sysconf.put(k, v)
            changed.append(k)
    db.session.add(AuditLog(action="import_login_config", actor_id=None, target=code,
                            detail=(f"從 {code} 匯入登入設定：" + ("、".join("CA 憑證" if k == "ldap_ca_pem" else k for k in changed)
                                                             if changed else "沒有變更") + "（主機指令）")[:500]))
    db.session.commit()
    return changed
