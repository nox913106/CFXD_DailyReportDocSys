"""系統設定的其他分頁：系統狀態與健康檢查、AD 驗證、本機緊急帳號、備份還原、PDF 與上傳、HTTPS 憑證（唯讀）。

權限檢查在 settings_views 的 before_request（只有系統管理員）。所有變更寫入稽核紀錄。
"""

import os
import re
import shutil
from datetime import datetime

from flask import abort, current_app, flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user
from werkzeug.security import check_password_hash, generate_password_hash

from . import backup as bk
from . import db, maint, naming, sysconf
from . import tls as tlsmod
from .models import (MAINT_KIND_LABELS, MAINT_STATUS_LABELS, MAINT_TRIGGER_LABELS, AuditLog, MaintJob, User)
from .settings_views import _audit, _int, bp

MIN_PASSWORD = 12
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")


def _jobs(limit=10):
    return MaintJob.query.order_by(MaintJob.id.desc()).limit(limit).all()


def _job_ctx():
    return {"kind_labels": MAINT_KIND_LABELS, "status_labels": MAINT_STATUS_LABELS,
            "trigger_labels": MAINT_TRIGGER_LABELS, "worker_alive": maint.worker_alive()}


# ---------------------------------------------------------------- 系統狀態 / 健康檢查


@bp.route("/", methods=["GET"])
def index():
    last = sysconf.get("health_last")
    if last and last.get("at"):
        last = {**last, "at": datetime.fromisoformat(last["at"])}
    groups = {}
    for it in (last or {}).get("items", []):
        groups.setdefault(it["group"], []).append(it)
    infra = {"資料庫": db.engine.url.database, "驗證模式": current_app.config["AUTH_MODE"],
             "截圖資料夾": current_app.config["UPLOAD_DIR"], "程式版本": bk.display_version(),
             "反向代理": "是" if os.environ.get("BEHIND_PROXY") == "1" else "否",
             "Cookie 只經 HTTPS": "是" if current_app.config["SESSION_COOKIE_SECURE"] else "否"}
    infra.update(_portal_infra())
    from .doctor import abnormal_items

    return render_template("admin_status.html", tab="status", last=last, groups=groups, infra=infra,
                           abnormal=abnormal_items((last or {}).get("items", [])),
                           refreshing=bool(sysconf.get("health_refresh")),
                           health=sysconf.many(("health_enabled", "health_interval_hours")),
                           jobs=_jobs(5), **_job_ctx())


def _portal_infra():
    """平台入口登入（AUTH_MODE=portal）的系統狀態資訊：登入方式、入口公鑰代號、最後一次成員同步。"""
    from . import members, naming
    from .portal import tickets

    if not naming.portal_auth():
        return {}
    out = {"登入方式": f"平台入口（{naming.portal_url()}）"}
    try:
        out["入口公鑰"] = "、".join(sorted(tickets.load_pubkeys(current_app.config.get("DR_PORTAL_PUBKEY_FILE"))))
    except tickets.KeyFileError as e:
        out["入口公鑰"] = str(e)
    r = members.last_result()
    out["成員同步"] = ((r.get("at") or "").replace("T", " ") + ("（成功）" if r.get("ok") else f"（{r.get('error')}）")
                    if r.get("at") else "尚未同步")
    return out


@bp.route("/health/run", methods=["POST"])
def health_run():
    s = maint.run_health(trigger="manual")
    from .doctor import LEVEL_LABELS, LEVELS, SEVERE

    flash("健康檢查完成：" + "、".join(f"{LEVEL_LABELS[k]} {s.get(k, 0)}" for k in LEVELS if k == "ok" or s.get(k)) + "。",
          "error" if any(s.get(k) for k in SEVERE) else "success")
    return redirect(url_for("settings.index"))


@bp.route("/health/config", methods=["POST"])
def health_config():
    on = request.form.get("health_enabled") == "1"
    hours = _int("health_interval_hours", 1, 168, 6)
    sysconf.put("health_enabled", on, current_user)
    sysconf.put("health_interval_hours", hours, current_user)
    _audit("sys_settings", "健康檢查", f"自動檢查={'開' if on else '關'}、每 {hours} 小時")
    db.session.commit()
    flash("已儲存健康檢查設定。", "success")
    return redirect(url_for("settings.index"))


# ---------------------------------------------------------------- AD 驗證

LDAP_FORM = ("ldap_url", "ad_domain", "ldap_base_dn", "ldap_required_group")


def _ldap_from_form():
    f = request.form
    c = {k: f.get(k, "").strip() for k in LDAP_FORM}
    c["ad_domain"] = c["ad_domain"].lower()
    c["ldap_url"] = "\n".join(sysconf.url_list(f.get("ldap_url", "")))
    for k in ("ldap_required_group",):
        c[k] = "\n".join(sysconf.group_list(f.get(k, "")))
    c["ldap_timeout"] = _int("ldap_timeout", 1, 60, 5)
    c["login_suffix"] = f.get("login_suffix", "").strip().lstrip("@").lower()
    pem = f.get("ldap_ca_pem", "").strip()
    if f.get("clear_ca") == "1":
        pem = ""
    elif not pem:
        pem = sysconf.get("ldap_ca_pem") or ""  # 沒有貼新的就沿用
    upload = request.files.get("ldap_ca_file")
    if upload and upload.filename:
        pem = upload.read(256 * 1024).decode("ascii", errors="ignore").strip()
    c["ldap_ca_pem"] = pem
    return c


def _check_ldap(c):
    if c.get("login_suffix") and not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", c["login_suffix"]):
        return f"登入頁帳號後綴「{c['login_suffix']}」格式不對，例如 corp.com.tw"
    for url in sysconf.url_list(c["ldap_url"]):
        if not re.match(r"^ldaps?://[^/\s]+$", url, re.I):
            return f"伺服器網址「{url}」格式應為 ldaps://dc01.corp.local:636（多台時一行一台）"
    if c["ldap_ca_pem"]:
        from cryptography import x509

        try:
            x509.load_pem_x509_certificates(c["ldap_ca_pem"].encode())
        except ValueError:
            return "CA 憑證不是 PEM 格式（應以 -----BEGIN CERTIFICATE----- 開頭）"
    for k, label in (("ldap_required_group", "允許登入的群組"),):
        bad = [g for g in sysconf.group_list(c[k]) if not re.match(r"^(CN|OU)=.+,DC=", g, re.I)]
        if bad:
            return f"{label}：「{bad[0]}」不是群組 DN（應類似 CN=群組,OU=…,DC=corp,DC=local；多個群組一行一個）"
    return None


def _platform_groups_form():
    """平台入口：表單上的平台管理員群組（DN 清單）；格式錯誤時 (None, 錯誤訊息)。"""
    groups = sysconf.group_list(request.form.get("platform_admin_group", ""))
    bad = [g for g in groups if not re.match(r"^(CN|OU)=.+,DC=", g, re.I)]
    if bad:
        return None, f"平台管理員群組：「{bad[0]}」不是群組 DN（應類似 CN=<群組>,OU=…,DC=corp,DC=local；多個群組一行一個）"
    return groups, None


def _save_platform_groups(groups, c):
    """變更平台管理員群組：再次確認身分；以 AD 帳號操作的平台管理員儲存後不再是成員時拒絕（避免把自己鎖在外面）。
    回傳錯誤訊息或 None（已寫入，由呼叫端 commit）。"""
    from .auth import ad_authenticate, confirm_identity
    from .portal import grants

    old = sysconf.group_list("\n".join(sysconf.get("platform_admin_group") or []))
    if [g.lower() for g in groups] == [g.lower() for g in old]:
        return None
    err = confirm_identity("變更平台管理員群組", "admin_auth_fail")
    if err:
        return err
    # 個別指定的平台管理員（v5.5.0）不受群組影響：操作者本人是個別指定時不必是新群組的成員
    individual = bool(db.session.query(User.platform_admin).filter(User.id == current_user.id).scalar())
    verified = False
    if not grants.is_emergency(current_user) and current_app.config["AUTH_MODE"] != "dev" and not individual:
        res = ad_authenticate(current_user.username, request.form.get("auth_password", ""), c,
                              platform_groups=groups) if groups else None
        if not res or not res[2]:
            return "儲存後你將不再是平台管理員，已取消。"
        verified = True
    sysconf.put("platform_admin_group", groups, current_user)
    # AD 帳號的群組來源（sys_admin）只在登入時依群組判斷：群組改變後一律取消，重新登入時依新群組判斷
    # （不再是平台管理員的人由 security._on_flush 撤銷入口工作階段；個別指定的平台管理員不受影響）。
    # 操作者本人已在上面確認是新群組的成員時保留
    n = 0
    q = User.query.filter(User.sys_admin.is_(True), User.password_hash.is_(None))
    if verified or not individual:
        q = q.filter(User.id != current_user.id)
    for u in q:
        u.sys_admin = False
        if not u.platform_admin:
            n += 1
    detail = ("；".join(groups) if groups else "清除（只有平台緊急帳號與個別指定的 AD 帳號是平台管理員）") + (
        f"；{n} 位 AD 平台管理員需重新登入，依新的群組重新判斷" if n else "")
    _audit("platform_group", "平台管理員群組", detail)
    from . import teams

    teams.portal_event("p_platform_admin", username="平台管理員群組", actor=current_user.name,
                       detail=f"平台管理員群組改為：{detail}")
    return None


def _ldap_page(c, **kw):
    from . import naming

    if naming.is_portal():
        kw.setdefault("platform_groups", "\n".join(
            sysconf.group_list(request.form.get("platform_admin_group", "")) if request.method == "POST"
            else (sysconf.get("platform_admin_group") or [])))
    return render_template("admin_ldap.html", tab="ldap", c=c, **kw)


@bp.route("/ldap", methods=["GET", "POST"])
def ldap():
    from . import naming

    if request.method == "POST":
        c = _ldap_from_form()
        err = _check_ldap(c)
        groups = None
        if not err and naming.is_portal():
            groups, err = _platform_groups_form()
        if not err and groups is not None:
            err = _save_platform_groups(groups, c)
        if err:
            flash(err, "error")
            return _ldap_page(c, sources={}, steps=None, carry_pem="")
        old = sysconf.ldap_config()
        changed = [k for k in c if c[k] != old.get(k)]
        for k, v in c.items():
            sysconf.put(k, v, current_user)
        if changed:
            _audit("sys_settings", "AD 驗證", "、".join("CA 憑證" if k == "ldap_ca_pem" else f"{k}={c[k]}" for k in changed))
        db.session.commit()
        flash("已儲存 AD 設定，下一次登入就會套用（不需要重啟）。", "success")
        return redirect(url_for("settings.ldap"))
    c = sysconf.ldap_config()
    return _ldap_page(c, steps=None, sources={k: sysconf.source(k) for k in LDAP_FORM})


@bp.route("/ldap/test", methods=["POST"])
def ldap_test():
    """用表單上的值（還沒儲存也可以）測試，避免存了錯的設定。"""
    from .auth import ldap_test as run_test

    from . import naming

    c = _ldap_from_form()
    err = _check_ldap(c)
    if not err and naming.is_portal():
        c["platform_groups"], err = _platform_groups_form()
    steps = [(False, "設定", err)] if err else run_test(c, request.form.get("test_user", "").strip(),
                                                         request.form.get("test_password", ""))
    stored = sysconf.get("ldap_ca_pem") or ""
    return _ldap_page(c, steps=steps, sources={}, test_user=request.form.get("test_user", ""),
                      carry_pem=c["ldap_ca_pem"] if c["ldap_ca_pem"] != stored else "")


# ---------------------------------------------------------------- 登入安全（鎖定門檻、逾時、目前鎖定、登入中的工作階段）


def _security_page(values=None):
    from . import security

    keys = security.settings_table()
    values = values or {k: security.setting(k) for k in keys}
    sessions = [(security.session_ref(s.id), s, u) for s, u in security.active_sessions()]
    db.session.commit()  # active_sessions 會清掉逾時的工作階段
    return render_template("admin_security.html", tab="security", settings=keys, values=values,
                           sources={k: sysconf.source(k) for k in keys}, lockouts=security.active_lockouts(),
                           sessions=sessions, my_sid=security.session_ref(session_sid()) if session_sid() else "")


def session_sid():
    from flask import session

    from .security import SID

    return session.get(SID)


@bp.route("/security", methods=["GET", "POST"])
def login_security():
    from . import security

    if request.method == "GET":
        return _security_page()
    values, errors, table = {}, [], security.settings_table()
    for key, (lo, hi, label, unit, _hint) in table.items():
        raw = (request.form.get(key) or "").strip()
        try:
            v = int(raw)
        except ValueError:
            errors.append(f"{label}必須是整數")
            values[key] = raw
            continue
        if not lo <= v <= hi:
            errors.append(f"{label}必須介於 {lo}–{hi} {unit}")
        values[key] = v
    if not errors and values["session_idle_minutes"] > values["session_max_hours"] * 60:
        errors.append("閒置登出時間不能比最長登入時間還長")
    if not errors and values["login_fail_ip"] < values["login_fail_user"]:
        errors.append("來源 IP 封鎖門檻不能小於帳號鎖定門檻（否則只錯一個帳號就封鎖整個來源）")
    if errors:
        for e in errors:
            flash(e + "。", "error")
        return _security_page(values), 400
    old = {k: security.setting(k) for k in values}
    changed = [k for k, v in values.items() if v != old[k]]
    for k, v in values.items():
        sysconf.put(k, v, current_user)
    if changed:
        _audit("sys_settings", "登入安全", "、".join(f"{table[k][2]} {old[k]} → {values[k]}" for k in changed))
    db.session.commit()
    flash("已儲存登入安全設定，立即生效（逾時設定也套用到目前登入中的人）。", "success")
    return redirect(url_for("settings.login_security"))


@bp.route("/security/unlock", methods=["POST"])
def login_unlock():
    from . import security

    kind, value = request.form.get("kind"), (request.form.get("value") or "")[:64]
    if kind not in ("user", "ip") or not value:
        abort(400)
    n = security.unlock(kind, value)
    _audit("login_unlock", value, f"手動解除{'帳號' if kind == 'user' else '來源 IP'}鎖定（清除 {n} 筆失敗紀錄）")
    db.session.commit()
    flash(f"已解除 {value} 的鎖定。", "success")
    return redirect(url_for("settings.login_security"))


@bp.route("/security/revoke", methods=["POST"])
def session_revoke():
    from . import security

    ref = request.form.get("ref") or ""
    if session_sid() and ref == security.session_ref(session_sid()):
        flash("不能強制登出自己目前的工作階段，請用右上角的「登出」。", "error")
        return redirect(url_for("settings.login_security"))
    uid = security.revoke_session(ref)
    if uid is None:
        flash("這個工作階段已經結束。", "error")
        return redirect(url_for("settings.login_security"))
    u = db.session.get(User, uid)
    _audit("session_revoke", u.username if u else str(uid), "強制登出一個工作階段")
    db.session.commit()
    flash(f"已強制登出 {u.name if u else uid} 的這個工作階段。", "success")
    return redirect(url_for("settings.login_security"))


# ---------------------------------------------------------------- 本機緊急帳號（在帳號管理頁顯示）


def _local_redirect():
    from . import naming

    return redirect(url_for("portal.accounts" if naming.is_portal() else "views.users") + "#local")


def _portal_local_reauth(u=None):
    """平台入口：平台緊急帳號的每一項變更都要再次確認身分（自己改密碼時以目前的密碼確認）。通過回傳 True。"""
    from . import naming

    if not naming.is_portal() or (u is not None and u.id == current_user.id):
        return True
    from .auth import confirm_identity

    err = confirm_identity("變更平台緊急帳號", "admin_auth_fail")
    if err:
        flash(err, "error")
        return False
    return True


def _pw_ok(pw, pw2):
    if len(pw) < MIN_PASSWORD:
        flash(f"密碼至少需要 {MIN_PASSWORD} 個字元。", "error")
        return False
    if pw != pw2:
        flash("兩次輸入的密碼不一致。", "error")
        return False
    return True


@bp.route("/local/create", methods=["POST"])
def local_create():
    username = request.form.get("username", "").strip().lower()
    if not USERNAME_RE.match(username):
        flash("帳號名稱需 3～64 個字元，只能用英數字與 . _ -。", "error")
        return _local_redirect()
    if not _pw_ok(request.form.get("password", ""), request.form.get("password2", "")):
        return _local_redirect()
    if User.query.filter_by(username=username).first():
        flash(f"{username} 已存在（AD 帳號不能改成本機帳號），請換一個名稱。", "error")
        return _local_redirect()
    if not _portal_local_reauth():
        return _local_redirect()
    from . import naming

    label = "平台緊急帳號" if naming.is_portal() else "本機緊急帳號"
    u = User(username=username, display_name=request.form.get("display_name", "").strip() or "System Administrator")
    u.set_role("admin")
    u.password_hash = generate_password_hash(request.form["password"])
    if naming.is_portal():
        u.kind = "local"
    db.session.add(u)
    _audit("local_account", username, f"新增{label}")
    from . import teams

    teams.portal_event("p_platform_admin", username=username, actor=current_user.name, detail=f"新增平台緊急帳號 {username}")
    db.session.commit()
    flash(f"已新增{label} {username}。", "success")
    return _local_redirect()


def _local_user(uid):
    u = db.session.get(User, uid)
    if u is None or not u.is_local_admin or not u.password_hash:
        abort(404)
    return u


@bp.route("/local/<int:uid>/password", methods=["POST"])
def local_password(uid):
    u = _local_user(uid)
    if u.id == current_user.id and not check_password_hash(u.password_hash, request.form.get("current_password", "")):
        flash("目前的密碼不正確。", "error")
        return _local_redirect()
    if not _pw_ok(request.form.get("password", ""), request.form.get("password2", "")):
        return _local_redirect()
    if not _portal_local_reauth(u):
        return _local_redirect()
    u.password_hash = generate_password_hash(request.form["password"])
    _audit("local_account", u.username, "變更密碼" if u.id == current_user.id else "重設密碼")
    db.session.commit()
    flash(f"已更新 {u.username} 的密碼。", "success")
    return _local_redirect()


@bp.route("/local/<int:uid>/disable", methods=["POST"])
def local_disable(uid):
    u = _local_user(uid)
    if u.id == current_user.id:
        flash("不能停用自己正在使用的帳號。", "error")
        return _local_redirect()
    from . import naming

    label = "平台緊急帳號" if naming.is_portal() else "本機緊急帳號"
    others = User.query.filter(User.role == "admin", User.password_hash.isnot(None), User.id != u.id).count()
    if not others:
        flash(f"至少要保留一個{label}（AD 無法驗證時唯一的登入方式）。", "error")
        return _local_redirect()
    if not _portal_local_reauth():
        return _local_redirect()
    name = u.username
    # 不刪除（稽核紀錄、日報會參照）：清除密碼並改名，原名稱之後不會被 AD 帳號接手成系統管理員
    u.username = f"{name}#停用{u.id}"[:128]
    u.password_hash = None
    u.platform_admin = False  # 不留下殘留的個別指定（停用的資料列不是平台管理員）
    u.set_role("member" if naming.is_portal() else "first_line")
    _audit("local_account", name, f"停用{label}")
    from . import teams

    teams.portal_event("p_platform_admin", username=name, actor=current_user.name, detail=f"停用平台緊急帳號 {name}")
    db.session.commit()
    flash(f"已停用 {name}。", "success")
    return _local_redirect()


# ---------------------------------------------------------------- 備份還原


@bp.route("/backup", methods=["GET"])
def backup():
    jobs = _jobs(15)
    busy = any(j.status in ("pending", "running") for j in jobs)
    root = sysconf.backup_dir()
    items = bk.list_backups()
    pg = _backup_page(len(items))
    return render_template("admin_backup.html", tab="backup", items=items[pg["start"]:pg["end"]], total=len(items),
                           pg=pg, per_choices=BACKUP_PER_CHOICES, jobs=jobs, busy=busy,
                           skipped=bk.skipped_backups(), project=current_app.config.get("DR_PROJECT"),
                           root=root, dir_error=bk.check_dir(root), next_run=maint.next_backup(),
                           next_incr=maint.next_incr(), incr_mode=maint.incr_mode(), incr_hours=maint.incr_hours(),
                           hours_choices=INCR_HOURS, weekdays=maint.WEEKDAYS, schedule=maint.schedule_text(),
                           usage=bk.disk_usage(root) if not bk.check_dir(root) else None,
                           b=sysconf.many(("backup_enabled", "backup_time", "backup_keep", "backup_dir",
                                           "backup_full_freq", "backup_full_weekday", "backup_full_monthday",
                                           "backup_incr_time", "backup_incr_keep", "backup_include_env")),
                           default_dir=sysconf.default_backup_dir(),
                           **_job_ctx())


BACKUP_PER_CHOICES = ("10", "25", "50", "100", "all")
BACKUP_PER_DEFAULT = "25"


def _backup_page(total):
    """備份清單分頁：每頁 10 / 25 / 50 / 100 份或全部（?per=），第幾頁（?page=）。
    選過的每頁份數記在工作階段，下次開這一頁（例如還原、刪除後回到這頁）沿用。"""
    per = request.args.get("per")
    if per in BACKUP_PER_CHOICES:
        session["backup_per"] = per
    else:
        per = session.get("backup_per") if session.get("backup_per") in BACKUP_PER_CHOICES else BACKUP_PER_DEFAULT
    size = total if per == "all" else int(per)
    pages = max(1, -(-total // size)) if size else 1
    page = min(max(1, request.args.get("page", 1, type=int)), pages)
    start = (page - 1) * size if size else 0
    end = min(total, start + size) if size else 0
    return {"per": per, "page": page, "pages": pages, "start": start, "end": end}


INCR_HOURS = (1, 2, 3, 4, 6, 8, 12)
HM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


@bp.route("/backup/config", methods=["POST"])
def backup_config():
    f = request.form
    t = f.get("backup_time", "02:30").strip()
    ti = f.get("backup_incr_time", "12:30").strip() or "12:30"
    if not HM_RE.match(t) or not HM_RE.match(ti):
        flash("備份時間格式為 HH:MM，例如 02:30。", "error")
        return redirect(url_for("settings.backup"))
    freq = f.get("backup_full_freq", "daily")
    mode = f.get("backup_incr_mode", "off")
    hours = _int("backup_incr_hours", 1, 12, 6)
    if freq not in ("daily", "weekly", "monthly") or mode not in ("off", "daily", "hours") or hours not in INCR_HOURS:
        flash("備份頻率請從選單選擇。", "error")
        return redirect(url_for("settings.backup"))
    d = f.get("backup_dir", "").strip().rstrip("/")
    if d:
        err = bk.check_dir(d)
        if err:
            flash(f"備份位置 {d} {err}", "error")
            return redirect(url_for("settings.backup"))
        inst = os.path.realpath(current_app.instance_path)
        if os.path.realpath(d) == inst or os.path.realpath(d).startswith(inst + os.sep):
            flash("備份位置不能放在資料夾 instance 裡面（磁碟壞掉時會一起遺失）。", "error")
            return redirect(url_for("settings.backup"))
    new = {"backup_enabled": f.get("backup_enabled") == "1", "backup_time": t,
           "backup_keep": _int("backup_keep", 1, 365, 14), "backup_dir": d,
           "backup_include_env": f.get("backup_include_env") == "1",
           "backup_full_freq": freq, "backup_full_weekday": _int("backup_full_weekday", 0, 6, 6),
           "backup_full_monthday": _int("backup_full_monthday", 1, 28, 1),
           "backup_incr_mode": mode, "backup_incr_time": ti, "backup_incr_hours": hours,
           "backup_incr_keep": _int("backup_incr_keep", 1, 500, 14), "backup_db_hours": 0}
    old = sysconf.many(new)
    for k, v in new.items():
        sysconf.put(k, v, current_user)
    now = datetime.now().isoformat(timespec="seconds")
    if any(new[k] != old[k] for k in ("backup_time", "backup_full_freq", "backup_full_weekday", "backup_full_monthday")):
        # 改了排程：新排程這一次的時間如果已經過了，不要立刻補做
        sysconf.put("backup_last_scheduled", now, current_user)
    if any(new[k] != old[k] for k in ("backup_incr_mode", "backup_incr_time", "backup_incr_hours")):
        sysconf.put("backup_incr_last", now, current_user)
    changed = [k for k in new if new[k] != old[k]]
    if changed:
        _audit("sys_settings", "備份", "、".join(f"{k}={new[k]}" for k in changed))
    db.session.commit()
    flash("已儲存備份設定。", "success")
    return redirect(url_for("settings.backup"))


@bp.route("/backup/now", methods=["POST"])
def backup_now():
    mode = "incr" if request.form.get("mode") == "incr" else "full"
    job = maint.enqueue("backup", current_user, param="incr" if mode == "incr" else "")
    if job is None:
        flash("已有備份或還原工作在進行，請稍候。", "error")
    else:
        label = "增量備份" if mode == "incr" else "完整備份"
        _audit("backup", f"立即{label}")
        db.session.commit()
        flash(f"已排入{label}，通常在一分鐘內完成。", "success")
    return redirect(url_for("settings.backup"))


@bp.route("/backup/<name>/restore", methods=["POST"])
def backup_restore(name):
    try:
        bk.verify(bk.path_of(name))
    except bk.BackupError as e:
        flash(f"不能還原：{e}", "error")
        return redirect(url_for("settings.backup"))
    from .auth import confirm_identity

    err = confirm_identity("還原", "restore_auth_fail")
    if err:
        flash(err, "error")
        return redirect(url_for("settings.backup"))
    job = maint.enqueue("restore", current_user, param=name)
    if job is None:
        flash("已有備份或還原工作在進行，請稍候。", "error")
    else:
        # 這筆紀錄比備份新：還原後由維護服務搬回（見 maint._audit_since）
        from . import naming

        how = "身分確認通過（入口）" if naming.portal_auth() else "AD 身分確認通過"
        _audit("restore_request", name, f"{how}，排入還原；來源 {request.remote_addr or '?'}")
        db.session.commit()
        flash(f"已排入還原 {name}。還原前會自動備份目前的資料；完成後所有人（包括您）都要重新登入。", "success")
    return redirect(url_for("settings.backup"))


def _confirmed(what, fail_action):
    """本人 AD 帳密確認；通過回傳稽核紀錄後綴，失敗 flash 原因並回傳 None。"""
    from .auth import confirm_identity

    from .auth import confirmed_suffix

    err = confirm_identity(what, fail_action)
    if err:
        flash(err, "error")
        return None
    return confirmed_suffix()


def _selected():
    """複選的備份名稱（去重、保持順序）；任何一個不存在或名稱不正確就整批拒絕（BackupError）。"""
    names = list(dict.fromkeys(n.strip() for n in request.form.getlist("names") if n.strip()))
    if not names:
        raise bk.BackupError("請先勾選備份。")
    for n in names:
        bk.path_of(n)
    return names


def _do_delete(names, how, batch=False):
    for n in names:
        bk.delete(n)
        _audit("backup", n, ("批次" if batch else "") + "刪除備份" + how)
    db.session.commit()


@bp.route("/backup/<name>/delete", methods=["POST"])
def backup_delete(name):
    how = _confirmed("刪除備份", "backup_del_auth_fail")
    if how is None:
        return redirect(url_for("settings.backup"))
    try:
        bk.path_of(name)
        _do_delete([name], how)
    except bk.BackupError as e:
        flash(str(e), "error")
        return redirect(url_for("settings.backup"))
    flash(f"已刪除備份 {name}。", "success")
    return redirect(url_for("settings.backup"))


@bp.route("/backup-bulk/delete", methods=["POST"])
def backup_bulk_delete():
    try:
        names = _selected()
    except bk.BackupError as e:
        flash(str(e), "error")
        return redirect(url_for("settings.backup"))
    how = _confirmed("刪除備份", "backup_del_auth_fail")
    if how is None:
        return redirect(url_for("settings.backup"))
    _do_delete(names, how, batch=True)
    flash(f"已刪除 {len(names)} 份備份：{'、'.join(names)}。", "success")
    return redirect(url_for("settings.backup"))


def _files_targz(folder, workdir):
    """備份的檔案部分（tar.gz）：舊格式直接用 instance.tar.gz；新格式（files/ 資料夾）在 workdir 即時打包，
    格式與舊版相同。沒有檔案（僅資料庫的備份）回傳 None。"""
    import tarfile

    old = os.path.join(folder, "instance.tar.gz")
    if os.path.isfile(old):
        return old
    tree = os.path.join(folder, "files")
    if not os.path.isdir(tree):
        return None
    out = os.path.join(workdir, os.path.basename(folder) + "-instance.tar.gz")
    with tarfile.open(out, "w:gz") as tar:
        tar.add(tree, arcname="instance")
    return out


@bp.route("/backup/<name>/<fname>", methods=["POST"])
def backup_download(name, fname):
    """下載備份（含全部日報資料）：要再輸入本人 AD 帳號密碼，成功與失敗都記在稽核紀錄。"""
    import tempfile

    if fname not in bk.DOWNLOADABLE:
        abort(404)
    try:
        folder = bk.path_of(name)
    except bk.BackupError:
        abort(404)
    how = _confirmed("下載備份", "backup_dl_auth_fail")
    if how is None:
        return redirect(url_for("settings.backup"))
    prefix = f"rallydrs-{current_app.config.get('DR_PROJECT')}-{name}"
    if fname in (bk.DUMP, bk.LEGACY_DB):  # 資料庫：v5 是 database.dump（pg_dump），v4 舊備份是 dailyreport.db
        path = os.path.join(folder, fname)
        if not os.path.isfile(path):
            abort(404)
        _audit("backup", name, f"下載 {fname}{how}")
        db.session.commit()
        return send_file(path, as_attachment=True, download_name=f"{prefix}-{fname}", mimetype="application/octet-stream")
    with tempfile.TemporaryDirectory() as work:
        path = _files_targz(folder, work)
        if path is None:
            abort(404)
        tmp = tempfile.TemporaryFile()
        with open(path, "rb") as fh:
            shutil.copyfileobj(fh, tmp)
    tmp.seek(0)
    _audit("backup", name, f"下載 {fname}{how}")
    db.session.commit()
    return send_file(tmp, as_attachment=True, download_name=f"{prefix}-{fname}", mimetype="application/gzip")


@bp.route("/backup-bulk/download", methods=["POST"])
def backup_bulk_download():
    """複選下載：一個 ZIP，每份備份一個資料夾（database.dump，v4 舊備份為 dailyreport.db；
    選「資料庫與檔案」時另含 instance.tar.gz）。"""
    import tempfile
    import zipfile

    try:
        names = _selected()
    except bk.BackupError as e:
        flash(str(e), "error")
        return redirect(url_for("settings.backup"))
    with_files = request.form.get("what") == "all"
    how = _confirmed("下載備份", "backup_dl_auth_fail")
    if how is None:
        return redirect(url_for("settings.backup"))
    tmp = tempfile.TemporaryFile()
    with tempfile.TemporaryDirectory() as work, zipfile.ZipFile(tmp, "w", allowZip64=True) as zf:
        for n in names:
            folder = bk.path_of(n)
            got = []
            dbn = bk.db_name(folder)
            dbf = os.path.join(folder, dbn)
            if os.path.isfile(dbf):
                # pg_dump -Fc 已壓縮，不再壓一次；SQLite 舊備份壓縮
                zf.write(dbf, f"{n}/{dbn}", compress_type=zipfile.ZIP_STORED if dbn == bk.DUMP else zipfile.ZIP_DEFLATED)
                got.append(dbn)
            if with_files:
                tgz = _files_targz(folder, work)
                if tgz:
                    zf.write(tgz, f"{n}/instance.tar.gz", compress_type=zipfile.ZIP_STORED)  # 已壓縮
                    got.append("instance.tar.gz")
                    if tgz.startswith(work):
                        os.remove(tgz)
            _audit("backup", n, f"批次下載 {'、'.join(got) or '（無檔案）'}{how}")
    tmp.seek(0)
    db.session.commit()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return send_file(tmp, as_attachment=True, download_name=f"rallydrs-{current_app.config.get('DR_PROJECT')}-backups-{stamp}.zip",
                     mimetype="application/zip")


# ---------------------------------------------------------------- PDF 與上傳

FONT_EXT = (".ttf", ".ttc", ".otf")


def _font_dir():
    return current_app.config["FONT_DIR"]


def _clear_pdf_cache():
    d = os.path.join(current_app.instance_path, "pdf_cache")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d, exist_ok=True)


def _template_info():
    path = current_app.config["PDF_TEMPLATE_XLSX"]
    if not os.path.isfile(path):
        return None
    st = os.stat(path)
    return {"path": path, "size": st.st_size, "mtime": datetime.fromtimestamp(st.st_mtime)}


@bp.route("/pdf", methods=["GET"])
def pdf():
    d = _font_dir()
    fonts = sorted(f for f in os.listdir(d) if f.lower().endswith(FONT_EXT)) if os.path.isdir(d) else []
    return render_template("admin_pdf.html", tab="pdf", tpl=_template_info(), fonts=fonts,
                           max_upload_mb=sysconf.get("max_upload_mb"))


def required_sheets():
    # PDF 實際讀取的工作表名稱（不是網頁上的分頁標題）
    from .pdf.report_pdf import print_sheets

    return print_sheets()


@bp.route("/pdf/template", methods=["GET", "POST"])
def pdf_template():
    path = current_app.config["PDF_TEMPLATE_XLSX"]
    if request.method == "GET":
        if not os.path.isfile(path):
            abort(404)
        return send_file(path, as_attachment=True, download_name=os.path.basename(path))
    f = request.files.get("template")
    if not f or not f.filename.lower().endswith(".xlsx"):
        flash("請選擇 .xlsx 檔案。", "error")
        return redirect(url_for("settings.pdf"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".upload.xlsx"
    f.save(tmp)
    try:
        import openpyxl

        wb = openpyxl.load_workbook(tmp, read_only=True)
        missing = [s for s in required_sheets() if s not in wb.sheetnames]
        wb.close()
    except Exception as e:  # 不是有效的 xlsx
        os.remove(tmp)
        flash(f"無法讀取這個檔案：{e}", "error")
        return redirect(url_for("settings.pdf"))
    if missing:
        os.remove(tmp)
        flash("這不是 CheckList 範本：缺少工作表 " + "、".join(missing), "error")
        return redirect(url_for("settings.pdf"))
    if os.path.isfile(path):
        shutil.copy2(path, path + ".previous")  # 上一版保留一份
    os.replace(tmp, path)
    _clear_pdf_cache()
    _audit("sys_settings", "CheckList 範本", f.filename[:200])
    db.session.commit()
    flash("已更新 CheckList 範本，之後產生的 PDF 都會使用新範本。", "success")
    try:
        from .checklist_template import diff_rows, template_status

        st = template_status()
        if st["ok"]:
            flash("範本與系統的檢查項目一致。", "success")
        elif not st["error"]:
            flash(f"範本與系統的檢查項目還有 {len(diff_rows(st))} 處不同，詳見「檢查項目」頁。", "error")
    except Exception:  # noqa: BLE001 - 比對失敗不影響上傳
        pass
    return redirect(url_for("settings.pdf"))


@bp.route("/pdf/font", methods=["POST"])
def pdf_font():
    files = [f for f in request.files.getlist("fonts") if f and f.filename]
    if not files:
        flash("請選擇字型檔。", "error")
        return redirect(url_for("settings.pdf"))
    d = _font_dir()
    os.makedirs(d, exist_ok=True)
    saved = []
    for f in files:
        name = os.path.basename(f.filename).replace("/", "_")
        if not name.lower().endswith(FONT_EXT) or name.startswith("."):
            flash(f"{name} 不是字型檔（.ttf / .ttc / .otf），略過。", "error")
            continue
        head = f.stream.read(4)
        f.stream.seek(0)
        if head not in (b"\x00\x01\x00\x00", b"OTTO", b"ttcf", b"true"):
            flash(f"{name} 不是有效的字型檔，略過。", "error")
            continue
        f.save(os.path.join(d, name))
        saved.append(name)
    if saved:
        _clear_pdf_cache()
        _audit("sys_settings", "PDF 字型", "上傳 " + "、".join(saved)[:400])
        db.session.commit()
        flash(f"已上傳 {len(saved)} 個字型：{'、'.join(saved)}。", "success")
    return redirect(url_for("settings.pdf"))


@bp.route("/pdf/font/delete", methods=["POST"])
def pdf_font_delete():
    name = os.path.basename(request.form.get("name", ""))
    p = os.path.join(_font_dir(), name)
    if not name.lower().endswith(FONT_EXT) or not os.path.isfile(p):
        abort(404)
    os.remove(p)
    _clear_pdf_cache()
    _audit("sys_settings", "PDF 字型", f"刪除 {name}")
    db.session.commit()
    flash(f"已刪除 {name}。", "success")
    return redirect(url_for("settings.pdf"))


@bp.route("/pdf/upload", methods=["POST"])
def pdf_upload_limit():
    mb = _int("max_upload_mb", 1, sysconf.UPLOAD_CEILING_MB, 20)
    sysconf.put("max_upload_mb", mb, current_user)
    _audit("sys_settings", "上傳限制", f"{mb} MB")
    db.session.commit()
    flash(f"單次上傳上限已設為 {mb} MB。", "success")
    return redirect(url_for("settings.pdf"))


# ---------------------------------------------------------------- HTTPS 憑證


@bp.route("/tls", methods=["GET"])
def tls():
    """專案：唯讀，顯示這個專案網址實際使用的憑證（主機層設定，所有專案共用）。
    平台入口：另可上傳公司 CA 簽發的憑證或改回自簽（寫要求檔，由主機以 root 套用，U6）。"""
    return render_template("admin_tls.html", tab="tls", **tlsmod.page_context())


def _tls_portal_only():
    if not naming.is_portal():  # 專案不能更換主機層的憑證（只有入口與主機指令可以）
        abort(404)


def _upload(field, text_field, limit):
    """上傳的檔案或貼上的 PEM（擇一）；超過上限時回傳 limit + 1 bytes，讓檢查回報「太大」。"""
    f = request.files.get(field)
    data = f.read(limit + 1) if f and f.filename else b""
    if not data:
        text = (request.form.get(text_field) or "").strip()
        data = (text + "\n").encode()[: limit + 1] if text else b""
    return data


@bp.route("/tls/upload", methods=["POST"])
def tls_upload():
    _tls_portal_only()
    if tlsmod.state()["pending"]:
        flash("上一個更換要求還在處理中，請約 10 秒後重新整理。", "error")
        return redirect(url_for("settings.tls"))
    cert = _upload("cert_file", "cert_pem", tlsmod.MAX_CERT)
    key = _upload("key_file", "key_pem", tlsmod.MAX_KEY)
    try:
        info = tlsmod.validate(cert, key)
    except tlsmod.TLSError as e:
        flash(f"憑證未送出：{e}", "error")
        return redirect(url_for("settings.tls"))
    from .auth import confirm_identity

    err = confirm_identity("更換 HTTPS 憑證", "admin_auth_fail")
    if err:
        flash(err, "error")
        return redirect(url_for("settings.tls"))
    tlsmod.submit("custom", current_user, cert, key)
    _audit("tls_request", "HTTPS 憑證", f"上傳憑證：主體 {info['subject']}，簽發者 {info['issuer']}，"
                                         f"到期 {info['not_after']:%Y-%m-%d}，名稱 {'、'.join(info['names'])[:200]}")
    db.session.commit()
    flash("已送出更換要求：主機檢查通過後套用（約 10 秒），請稍後重新整理這一頁確認結果。", "success")
    return redirect(url_for("settings.tls"))


@bp.route("/tls/self-signed", methods=["POST"])
def tls_self_signed():
    _tls_portal_only()
    if tlsmod.state()["pending"]:
        flash("上一個更換要求還在處理中，請約 10 秒後重新整理。", "error")
        return redirect(url_for("settings.tls"))
    from .auth import confirm_identity

    err = confirm_identity("改回自簽憑證", "admin_auth_fail")
    if err:
        flash(err, "error")
        return redirect(url_for("settings.tls"))
    tlsmod.submit("self-signed", current_user)
    _audit("tls_request", "HTTPS 憑證", "改回自簽憑證")
    db.session.commit()
    flash("已送出改回自簽憑證的要求，請約 10 秒後重新整理這一頁確認結果。", "success")
    return redirect(url_for("settings.tls"))


# ---------------------------------------------------------------- 給帳號管理頁用


def local_accounts():
    return User.query.filter(User.role == "admin", User.password_hash.isnot(None)).order_by(User.username).all()


AUDIT_LABELS = {"delete_report": "刪除日報", "set_role": "變更角色", "set_admin": "系統管理員", "ai_settings": "AI 設定",
                "ai_provider_add": "新增 AI 服務", "ai_provider_edit": "修改 AI 服務", "ai_provider_delete": "刪除 AI 服務",
                "sys_settings": "系統設定", "host_analysis": "主機分析", "local_account": "本機緊急帳號", "backup": "備份", "restore": "還原",
                "delegation": "代理權限", "checklist_items": "檢查項目", "import_report": "匯入歷史日報",
                "delete_auth_fail": "刪除身分確認失敗", "restore_request": "要求還原", "restore_auth_fail": "還原身分確認失敗", "backup_del_auth_fail": "刪除備份身分確認失敗", "backup_dl_auth_fail": "下載備份身分確認失敗", "login_fail": "登入失敗", "login_locked": "登入暫時鎖定", "login_unlock": "解除登入鎖定", "session_revoke": "強制登出",
                "audit_export": "匯出稽核紀錄", "sysinfo_export": "下載系統資訊", "upgrade": "升級程式", "images_export": "下載原始圖檔", "ai_backfill": "補產生 AI 分析", "audit_retention": "稽核保存天數", "audit_purge": "清除過期稽核紀錄",
                "profile_adopt": "更換文件格式設定檔", "project_logo": "專案 Logo",
                # v5.2.0 平台入口
                "portal_enter": "從入口進入", "portal_reject": "入口登入連結無效", "portal_sync": "入口同步",
                "portal_revoke": "入口撤銷工作階段", "portal_privilege": "入口權限提升", "rescue_link": "產生救援連結",
                "rescue_login": "救援登入", "auth_mode": "登入方式切換", "key_enroll": "專案金鑰",
                "key_rotate": "更換專案金鑰", "portal_enable": "改用入口登入", "portal_disable": "退回本機登入",
                # v5.2.0 平台入口（入口端）
                "project_enter": "進入專案", "project_enter_denied": "拒絕進入專案", "reauth_ok": "身分確認（專案）",
                "reauth_fail": "身分確認失敗（專案）", "grant_set": "專案權限", "grant_copy": "複製權限",
                "user_create": "建立帳號", "user_disable": "停用帳號", "user_enable": "啟用帳號",
                "platform_group": "平台管理員群組", "platform_admin": "平台管理員（個別指定）", "import_accounts": "匯入帳號", "import_login_config": "匯入登入設定",
                "admin_auth_fail": "後台身分確認失敗", "tls_request": "要求更換憑證", "tls_apply": "套用憑證",
                # 直接訪問一律轉到入口（app/access_gate.py）
                "suspicious_access": "疑似異常連線", "session_expired": "工作階段過期",
                # IP 備援入口（DNS 無法使用時；主機 rallydrs ip-access）
                "ip_login": "IP 備援入口登入", "ip_access": "IP 備援入口設定",
                # v5.9.0 教學影片
                "tutorial_upload": "上傳教學影片", "tutorial_edit": "修改教學影片", "tutorial_delete": "刪除教學影片"}


def recent_audit(limit=50):
    return AuditLog.query.order_by(AuditLog.id.desc()).limit(limit).all()


# ---------------------------------------------------------------- 發送與通知（對外：SharePoint + 正式 Mail；內部：Teams）

DELIVERY_FORM = ("graph_tenant_id", "graph_client_id", "sp_site_url", "sp_library", "sp_folder", "sp_link_scope",
                 "mail_sender", "mail_to", "mail_cc", "mail_subject", "mail_body", "reminder_time",
                 "tracking_site_url", "tracking_library", "tracking_folder", "tracking_name", "deadline_time")
LINK_SCOPES = {"organization": "公司內部（需登入公司帳號）", "anonymous": "任何有連結的人",
               "none": "不建立分享連結（沿用文件庫權限，只給檔案網址）"}
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def mail_sample():
    """日報 Mail 預覽與測試信的範例資料：文件編號、檔名依目前的文件格式設定檔產生（範例日期 teams.SAMPLE_DATE）。"""
    from . import teams
    from .graph import month_values
    from .pdf.report_pdf import pdf_filename

    r = teams.sample_report()
    m = month_values(r.report_date)
    return {"doc_no": r.doc_no, "contractor_doc_no": r.contractor_doc_no, "date": r.report_date.isoformat(),
            "yyyymmdd": m["yyyymmdd"], "month_range": m["month_range"], "revision": r.revision,
            "filename": pdf_filename(r), "md5": "0123456789abcdef0123456789abcdef", "sha256": "…",
            "link": "https://contoso.sharepoint.com/:b:/s/DailyReport/xyz", "approver": teams.SAMPLE_NAME}


# 平台入口（DR_KIND=portal）的「通知」分頁：只有 Teams 內部通知與 Microsoft 365 寄信設定（沒有 SharePoint、日報 Mail、每日提醒）
PORTAL_DELIVERY_FORM = ("graph_tenant_id", "graph_client_id", "mail_sender", "mail_to", "mail_cc")


def _delivery_form():
    return PORTAL_DELIVERY_FORM if naming.is_portal() else DELIVERY_FORM


def _teams_keys():
    from . import teams

    return [teams.key(ev, p) for ev in teams.events() for p in ("title", "text")]


def _delivery_from_form():
    from . import teams

    f = request.form
    c = {k: f.get(k, "").strip() for k in _delivery_form()}
    if not naming.is_portal():
        c["sp_folder"] = c["sp_folder"].strip("/")
        c["delivery_enabled"] = f.get("delivery_enabled") == "1"
        c["reminder_enabled"] = f.get("reminder_enabled") == "1"
        c["sp_link_expire_days"] = _int("sp_link_expire_days", 0, 3650, 0)
        c["teams_mention"] = f.get("teams_mention") == "1"
    for k in _teams_keys():
        c[k] = f.get(k, "").replace("\r\n", "\n").strip()
    for ev in teams.events():
        c[teams.key(ev, "on")] = f.get(teams.key(ev, "on")) == "1"
    c["teams_health_times"] = ",".join(t.strip() for t in f.get("teams_health_times", "").replace("，", ",").split(",")
                                       if t.strip())
    c["teams_health_only_abnormal"] = f.get("teams_health_only_abnormal") == "1"
    return c


def _check_delivery(c):
    from . import graph, teams

    portal = naming.is_portal()
    if not portal:
        if c["sp_link_scope"] not in LINK_SCOPES:
            return "分享連結類型不正確"
        for k, label in (("reminder_time", "提醒時間"), ("deadline_time", "期限")):
            if not TIME_RE.match(c[k]):
                return f"{label}格式應為 HH:MM（24 小時制）"
        if c["reminder_time"] >= c["deadline_time"]:
            return "提醒時間必須早於期限"
    bad = [t for t in c["teams_health_times"].split(",") if t and not TIME_RE.match(t)]
    if bad:
        return f"健康檢查推送時間「{bad[0]}」格式應為 HH:MM，多個用逗號分隔（例如 08:30,17:30）"
    for k, label in (("mail_sender", "寄件信箱"), ("mail_to", "收件人"), ("mail_cc", "副本")):
        bad = [a for a in graph.addresses(c[k]) if not MAIL_RE.match(a)]
        if bad:
            return f"{label}：「{bad[0]}」不是 email 地址"
    if len(graph.addresses(c["mail_sender"])) > 1:
        return "寄件信箱只能填一個"
    if portal:
        return _check_teams(c)
    if c["sp_site_url"] and not re.match(r"^https://[^/\s]+(/\S*)?$", c["sp_site_url"]):
        return "SharePoint 網站網址格式應為 https://公司.sharepoint.com/sites/網站名稱"
    if c["tracking_site_url"] and not re.match(r"^https://[^/\s]+(/\S*)?$", c["tracking_site_url"]):
        return "追蹤檔所在網站網址格式應為 https://公司.sharepoint.com/sites/網站名稱（同一個網站可留空白）"
    if "{tracking_" in c["mail_subject"] + c["mail_body"] and not c["tracking_name"]:
        return "模版用了 {tracking_link} / {tracking_name}，請填寫追蹤檔檔名（或從模版拿掉那一行）"
    if "/" in c["tracking_name"] or "\\" in c["tracking_name"]:
        return "追蹤檔檔名不能包含 / 或 \\，資料夾請填在「追蹤檔資料夾」"
    return _check_teams(c)


def _check_teams(c):
    from . import teams

    url = request.form.get("teams_webhook", "").strip()
    if url and not re.match(r"^https://[^/\s]+/\S+$", url):
        return "Teams Workflow 網址應以 https:// 開頭（在 Teams 建立 Workflow 後複製的完整網址）"
    for ev, d in teams.events().items():
        if not c[teams.key(ev, "title")]:
            return f"Teams「{d['label'].split('：')[0]}」的標題不能空白"
    return None


def _graph_config(c):
    """表單的值（還沒儲存）＋密碼：表單有填就用表單的，否則用已儲存的。"""
    from . import graph

    pw = request.form.get("graph_client_secret", "")
    return {**c, "client_secret": pw or graph.secret()}


def _delivery_page(c=None, steps=None, status=200, preview=None):
    from . import graph, teams

    portal = naming.is_portal()
    extra = ("teams_health_times", "teams_health_only_abnormal") if portal else (
        "delivery_enabled", "reminder_enabled", "sp_link_expire_days", "teams_mention",
        "teams_health_times", "teams_health_only_abnormal")
    keys = _delivery_form() + extra + (*_teams_keys(), *(teams.key(ev, "on") for ev in teams.events()))
    url = teams.webhook()
    from .models import TeamsMessage

    queued = TeamsMessage.query.filter(TeamsMessage.sent_at.is_(None), TeamsMessage.attempts < 3).count()
    return render_template("admin_portal_notify.html" if portal else "admin_delivery.html", tab="delivery",
                           c=c or sysconf.many(keys), steps=steps,
                           scopes=LINK_SCOPES, has_secret=bool(sysconf.get("graph_client_secret_enc")),
                           secret_ok=graph.secret() is not None, missing=graph.missing(sharepoint=not portal),
                           events=teams.events(), fields=teams.fields(), tkey=teams.key,
                           teams_url=teams.masked(url) if url else ("無法解密，請重新輸入" if url is None else ""),
                           mentions=[] if portal else teams.mention_list(), reminder=sysconf.get("reminder_result"),
                           teams_last=sysconf.get("teams_last_result"), preview=preview, queued=queued), status


@bp.route("/delivery", methods=["GET", "POST"])
def delivery():
    from . import graph, teams

    if request.method == "GET":
        return _delivery_page()
    c = _delivery_from_form()
    err = _check_delivery(c)
    if err:
        flash(err, "error")
        return _delivery_page(c, status=400)
    old = sysconf.many(tuple(c))
    for k, v in c.items():
        sysconf.put(k, v, current_user)
    changed = [k for k in c if c[k] != old.get(k)]
    pw = request.form.get("graph_client_secret", "")
    if pw or request.form.get("clear_secret") == "1":
        graph.set_secret(pw if pw else "", current_user)
        changed.append("用戶端密碼")
    url = request.form.get("teams_webhook", "").strip()
    if url or request.form.get("clear_teams") == "1":
        teams.set_webhook(url, current_user)
        changed.append("Teams Workflow 網址")
    if changed:
        _audit("sys_settings", "通知" if naming.is_portal() else "發送與通知", "、".join(changed))
    db.session.commit()
    flash("已儲存通知設定。" if naming.is_portal() else "已儲存發送與通知設定。", "success")
    return redirect(url_for("settings.delivery"))


@bp.route("/delivery/test", methods=["POST"])
def delivery_test():
    """用表單上的值（不儲存）測試：取得權杖 → 找到網站與文件庫。不會上傳檔案。"""
    from . import graph

    c = _delivery_from_form()
    gc = _graph_config(c)
    steps = []
    miss = graph.missing(gc, mail=False)
    if miss:
        steps.append((False, "設定", "還沒填：" + "、".join(miss)))
        return _delivery_page(c, steps)
    try:
        graph.token(gc)
        steps.append((True, "取得權杖", f"租用戶 {gc['graph_tenant_id']}，應用程式 {gc['graph_client_id']}"))
        site_id, _, name = graph.site_and_drive(gc)
        steps.append((True, "SharePoint 網站與文件庫", f"{gc['sp_site_url']} → 文件庫「{name}」"))
        folder = graph.folder_for(gc, type("R", (), {"report_date": datetime.now().date()})())
        steps.append((None, "上傳位置", f"{name}/{folder}/（資料夾不存在時第一次上傳會自動建立）"))
    except graph.GraphError as e:
        steps.append((False, "連線", str(e)))
    return _delivery_page(c, steps)


def portal_test_mail():
    """平台入口的測試信（入口沒有日報 Mail）：主旨與 HTML 內容（inline style；代入的值已跳脫）。"""
    import html as _html

    from .naming import site_title

    name = _html.escape(site_title())
    body = (f'<div style="font-family:Microsoft JhengHei,Arial,sans-serif;font-size:14px;line-height:1.6">'
            f'<p style="margin:0 0 8px">這是 <b>{name}</b> 的寄信測試。</p>'
            f'<p style="margin:0">收到這封信表示 Microsoft 365 寄信設定正確。</p></div>')
    return f"{site_title()} 寄信測試", body


def _render_report_mail(c, tracking=None):
    """範例資料；tracking = (檔名, 連結) 時用實際查到的追蹤檔（測試信），否則用範例。"""
    from .delivery import _Fmt
    from .graph import _fill
    from .teams import SAMPLE_DATE

    import html as _html

    name = _fill(c.get("tracking_name") or "", SAMPLE_DATE)
    values = {**mail_sample(), "tracking_name": name,
              "tracking_link": "https://contoso.sharepoint.com/:x:/s/DailyReport/（寄出時依檔名自動查找當月檔案）"}
    if tracking:
        values.update(tracking_name=tracking[0], tracking_link=tracking[1])
    subject = _Fmt().format(c["mail_subject"] or "", **values)
    body = _Fmt().format(c["mail_body"] or "", **{k: _html.escape(str(v)) for k, v in values.items()})
    return subject, body


@bp.route("/delivery/test-mail", methods=["POST"])
def delivery_test_mail():
    """用表單上的日報 Mail 模版（範例資料）寄一封測試信；主旨前加 [測試]。"""
    from . import graph

    c = _delivery_from_form()
    gc = _graph_config(c)
    to = graph.addresses(request.form.get("test_to", "")) or ([current_user.email] if current_user.email else [])
    miss = graph.missing(gc, sharepoint=False)
    if miss or not to:
        steps = [(False, "設定", "還沒填：" + "、".join(miss) if miss else "請填寫測試收件人")]
        return _delivery_page(c, steps)
    if naming.is_portal():  # 入口沒有日報 Mail：寄一封固定內容的測試信
        subject, body = portal_test_mail()
        try:
            graph.send_mail(gc, to, "[測試] " + subject, body)
            steps = [(True, "寄測試信", f"已由 {gc['mail_sender']} 寄給 {', '.join(to)}")]
        except graph.GraphError as e:
            steps = [(False, "寄測試信", str(e))]
        return _delivery_page(c, steps)
    from .delivery import uses_tracking

    steps, tracking = [], None
    if uses_tracking(c):  # 用今天的月份實際到 SharePoint 找追蹤檔，連結是真的
        try:
            tracking = graph.tracking_file(gc, datetime.now().date())
            steps.append((True, "今日紀錄及狀態追蹤", f"找到本月檔案「{tracking[0]}」"))
        except graph.GraphError as e:
            return _delivery_page(c, [(False, "今日紀錄及狀態追蹤", str(e))])
    subject, body = _render_report_mail(c, tracking)
    try:
        graph.send_mail(gc, to, "[測試] " + subject, body)
        steps.append((True, "寄測試信", f"已由 {gc['mail_sender']} 用日報 Mail 模版（範例資料）寄給 {', '.join(to)}"))
    except graph.GraphError as e:
        steps.append((False, "寄測試信", str(e)))
    return _delivery_page(c, steps)


@bp.route("/delivery/test-teams", methods=["POST"])
def delivery_test_teams():
    """用表單上的 Teams 模版（範例資料）發一則測試訊息到頻道。"""
    from . import teams

    c = _delivery_from_form()
    ev = request.form.get("test_event") or next(iter(teams.events()))
    if ev not in teams.events():
        abort(400)
    url = request.form.get("teams_webhook", "").strip() or teams.webhook()
    if not url:
        return _delivery_page(c, [(False, "Teams", "還沒填 Teams Workflow 網址")])
    title, text = teams.render(ev, teams.sample(c), c[teams.key(ev, "title")], c[teams.key(ev, "text")])
    mentions = teams.mention_list() if c.get("teams_mention") and ev == "reminder" else []
    try:
        from .naming import site_title

        if naming.is_portal():
            card = teams.card("[測試] " + title, text, teams.portal_link(), footer=site_title(), link_title="開啟入口後台")
        else:
            card = teams.card("[測試] " + title, text, "https://report.corp.local/reports/1", mentions, footer=site_title())
        teams.post(url, card)
        steps = [(True, "Teams 測試訊息", f"已傳送「{title}」" + (f"，@ {len(mentions)} 位二線管理員" if mentions else ""))]
    except teams.TeamsError as e:
        steps = [(False, "Teams 測試訊息", str(e))]
    return _delivery_page(c, steps)


@bp.route("/delivery/preview", methods=["POST"])
def delivery_preview():
    """用表單上的模版與範例資料預覽日報 Mail與 Teams 訊息（不寄出）。"""
    from . import teams

    c = _delivery_from_form()
    subject, body = portal_test_mail() if naming.is_portal() else _render_report_mail(c)
    from markupsafe import Markup, escape

    def md(text):  # 預覽時照 Teams 的樣子顯示 **粗體**
        return Markup(re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", str(escape(text))))

    msgs = []
    for ev, d in teams.events().items():
        title, text = teams.render(ev, teams.sample(c), c[teams.key(ev, "title")], c[teams.key(ev, "text")])
        msgs.append((d["label"], title, md(text)))
    return _delivery_page(c, preview={"subject": subject, "body": body, "teams": msgs})
