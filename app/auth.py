import re
import ssl
from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import login_required, login_user, logout_user
from ldap3 import ALL, SUBTREE, Connection, Server, Tls
from werkzeug.security import check_password_hash, generate_password_hash
from ldap3.core import tls as ldap3_tls
from ldap3.core.exceptions import LDAPBindError, LDAPException
from ldap3.utils.conv import escape_filter_chars

from . import db, naming, security, sysconf
from .models import User

bp = Blueprint("auth", __name__)

# 帳號不存在時也算一次雜湊，回應時間與「帳號存在但密碼錯」相同，無法從時間差猜出哪些帳號存在
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def _in_group_filter(username, groups):
    """帳號是 groups 任一群組的成員（含巢狀群組）。groups 可以是單一 DN 或清單。"""
    if isinstance(groups, str):
        groups = [groups]
    # 1.2.840.113556.1.4.1941 = 遞迴群組成員檢查（含巢狀群組）
    terms = "".join(f"(memberOf:1.2.840.113556.1.4.1941:={escape_filter_chars(g)})" for g in groups)
    return f"(&(sAMAccountName={escape_filter_chars(username)}){terms if len(groups) == 1 else f'(|{terms})'})"


def _ip_aware_match_hostname(orig):
    """ldap3 2.9.1 在 Python 3.12 以後（ssl.match_hostname 已移除）改用自己的備用比對，只看憑證的 DNS 名稱與 CN，
    不看「IP 位址」欄位：用 ldaps://<IP> 連網域控制站時，即使憑證包含這個 IP 也會失敗。
    主機是 IP 時改為比對憑證的 IP 位址欄位（與標準函式庫相同的規則）；主機名稱仍用原本的比對。"""
    import ipaddress

    def match(cert, hostname):
        try:
            want = ipaddress.ip_address((hostname or "").strip("[]"))
        except ValueError:
            return orig(cert, hostname)
        for key, value in (cert or {}).get("subjectAltName", ()):
            if key == "IP Address":
                try:
                    if ipaddress.ip_address(value.strip()) == want:
                        return
                except ValueError:
                    continue
        raise ldap3_tls.CertificateError(f"IP address mismatch, certificate is not valid for '{hostname}'")

    match.ip_aware = True
    return match


if not getattr(ldap3_tls.match_hostname, "ip_aware", False):
    ldap3_tls.match_hostname = _ip_aware_match_hostname(ldap3_tls.match_hostname)


def _one_server(c, url):
    tls = None
    if url.lower().startswith("ldaps://"):
        pem = (c.get("ldap_ca_pem") or "").strip()
        tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_data=pem or None)
    return Server(url, use_ssl=tls is not None, tls=tls, get_info=ALL,
                  connect_timeout=int(c.get("ldap_timeout") or 5))


def _connect(c, user, password, urls=None):
    """依序連線網域控制站並 bind：連不上（逾時、拒絕連線、DNS、TLS 憑證）就換下一台。
    帳號密碼錯誤（LDAPBindError）直接回報，不換台：每一台的答案都一樣，也避免重複嘗試造成帳號鎖定。
    全部連不上時丟出最後一台的錯誤。"""
    last = None
    for url in urls or sysconf.url_list(c["ldap_url"]):
        try:
            return Connection(_one_server(c, url), user=user, password=password, auto_bind=True)
        except LDAPBindError:
            raise
        except (LDAPException, ssl.SSLError, OSError) as e:
            current_app.logger.warning("AD 伺服器 %s 無法使用，改試下一台：%s", url, e)
            last = e
    raise last or LDAPException("沒有設定 AD 伺服器")


def _lookup(conn, c, username):
    """回傳 entry；不在允許群組內或找不到時為 None。"""
    groups = c.get("required_groups") or sysconf.group_list(c["ldap_required_group"])
    if groups:
        search_filter = _in_group_filter(username, groups)
    else:
        search_filter = f"(sAMAccountName={escape_filter_chars(username)})"
    conn.search(c["ldap_base_dn"], search_filter, SUBTREE, attributes=["displayName", "mail"])
    return conn.entries[0] if conn.entries else None


def _member_of(conn, c, username, groups):
    """測試用：逐一列出帳號屬於哪些群組。"""
    hit = []
    for g in groups:
        conn.search(c["ldap_base_dn"], _in_group_filter(username, g), SUBTREE)
        if conn.entries:
            hit.append(g)
    return hit


def ad_authenticate(username, password, c=None, platform_groups=None):
    """以使用者自己的帳密 bind AD；成功回傳 (display_name, email)，失敗回傳 None。

    設定來自「系統設定 → AD 驗證」（資料庫），每次登入重新讀取，不需要重啟。
    platform_groups（平台入口的平台管理員群組 DN 清單，非空時）：成功回傳 (display_name, email, 是否為成員)，
    在同一個連線中查詢（含巢狀群組）。
    """
    c = c or sysconf.ldap_config()
    if not password or not sysconf.ldap_configured(c):  # 空密碼會變成匿名 bind 而「成功」，必須擋掉
        return None
    try:
        conn = _connect(c, f"{username}@{c['ad_domain']}", password)
    except (LDAPException, ssl.SSLError, OSError) as e:
        current_app.logger.info("AD 登入失敗 %s: %s", username, e)
        return None

    try:
        entry = _lookup(conn, c, username)
        if entry is None:
            current_app.logger.info("AD 帳號 %s 不在允許群組內或找不到", username)
            return None
        display_name = str(entry.displayName) if entry.displayName else username
        email = str(entry.mail) if entry.mail else None
        if platform_groups:
            conn.search(c["ldap_base_dn"], _in_group_filter(username, platform_groups), SUBTREE)
            return display_name, email, bool(conn.entries)
        return display_name, email
    except LDAPException as e:
        current_app.logger.warning("AD 查詢失敗 %s: %s", username, e)
        return None
    finally:
        conn.unbind()


def ldap_test(c, username="", password=""):
    """設定頁的連線測試：逐步回報 [(ok, 步驟, 說明)]。不會建立帳號，也不記錄密碼。"""
    import socket
    from urllib.parse import urlparse

    steps = []
    urls = sysconf.url_list(c["ldap_url"])
    if not urls or not c["ad_domain"] or not c["ldap_base_dn"]:
        return [(False, "設定", "伺服器網址、網域、搜尋起點（Base DN）都必須填寫")]
    timeout = int(c.get("ldap_timeout") or 5)
    ok_urls = []
    for i, url in enumerate(urls):
        u = urlparse(url)
        if u.scheme not in ("ldap", "ldaps") or not u.hostname:
            return [(False, "設定", f"{url}：格式應為 ldaps://主機:636 或 ldap://主機:389")]
        port = u.port or (636 if u.scheme == "ldaps" else 389)
        label = "網路連線" if len(urls) == 1 else f"網路連線（第 {i + 1} 台）"
        try:
            socket.create_connection((u.hostname, port), timeout=timeout).close()
        except OSError as e:
            steps.append((False, label, f"{u.hostname}:{port} 無法連線（{e}）。確認 DNS、防火牆與網域控制站"))
            continue
        try:
            conn = Connection(_one_server(c, url), auto_bind=True)  # 匿名 bind：只驗證連線與 TLS
            conn.unbind()
        except (LDAPException, ssl.SSLError, OSError) as e:
            steps.append((False, label, f"{u.hostname}:{port} 可連線，但 LDAP 失敗：{_tls_hint(e)}"))
            continue
        ok_urls.append(url)
        steps.append((True, label, f"{u.hostname}:{port} 可連線，" + ("TLS 憑證驗證通過" if u.scheme == "ldaps"
                                                                    else "LDAP 服務回應正常")))
    if not ok_urls:
        return steps
    if len(urls) > 1:
        first = urlparse(ok_urls[0]).netloc
        steps.append((True if len(ok_urls) == len(urls) else None, "自動切換",
                      f"{len(urls)} 台中 {len(ok_urls)} 台可用；登入時依序嘗試，目前會使用 {first}"))
    if any(urlparse(x).scheme == "ldap" for x in ok_urls):
        steps.append((None, "加密", "使用 ldap://（未加密），密碼會以明文送到網域控制站，建議改用 ldaps://"))
    if not username:
        steps.append((None, "帳號驗證", "填入測試帳號與密碼可以進一步確認登入與群組設定"))
        return steps
    username = username.split("\\")[-1].split("@")[0].lower()
    try:
        conn = _connect(c, f"{username}@{c['ad_domain']}", password, ok_urls)
        steps.append((True, "帳號驗證", f"{username}@{c['ad_domain']} 登入成功"))
    except (LDAPException, ssl.SSLError, OSError) as e:
        steps.append((False, "帳號驗證", _tls_hint(e)))
        return steps
    try:
        try:
            entry = _lookup(conn, c, username)
        except LDAPException as e:
            steps.append((False, "搜尋帳號", f"{e}（確認搜尋起點 Base DN 與群組 DN）"))
            return steps
        if entry is None:
            steps.append((False, "搜尋帳號", "在搜尋起點下找不到這個帳號，或不是允許登入群組的成員"
                          if c["ldap_required_group"] else "在搜尋起點下找不到這個帳號，確認 Base DN"))
            return steps
        name = str(entry.displayName) if entry.displayName else username
        req = sysconf.group_list(c["ldap_required_group"])
        hit = _member_of(conn, c, username, req) if len(req) > 1 else req
        steps.append((True, "搜尋帳號", f"{name}" + (f"（{entry.mail}）" if entry.mail else "")
                      + (f"，是允許登入群組的成員（{_short(hit)}）" if req else "")))
        pg = c.get("platform_groups") or []
        if pg:  # 平台入口：平台管理員群組
            hit = _member_of(conn, c, username, pg)
            steps.append((True if hit else None, "平台管理員群組",
                          f"是平台管理員群組的成員（{_short(hit)}）" if hit else "不是平台管理員群組的成員（登入後只能進入被授權的專案）"))
    finally:
        conn.unbind()
    return steps


def _short(dns):
    """CN=MIS,OU=…  →  MIS"""
    return "、".join(d.split(",", 1)[0].split("=", 1)[-1] for d in dns)


def _tls_hint(e):
    msg = str(e)
    low = msg.lower()
    if "mismatch" in low or "doesn't match" in low or "not valid for" in low:
        # ldap3 的訊息會附上整張憑證內容，只取出連線用的名稱或 IP
        m = re.search(r"doesn't match any name in \[([^\]]*)\]", msg) or re.search(r"not valid for '([^']+)'", msg)
        who = m.group(1).replace("'", "") if m else ""
        return (f"網域控制站的憑證沒有包含這個名稱或 IP{f'（{who}）' if who else ''}：請 AD 管理員重新簽發包含它的憑證，"
                "或改用憑證上的名稱（不需要再貼 CA 憑證）")
    if "certificate" in low or isinstance(e, ssl.SSLError):
        return f"{msg}。網域控制站的憑證不受信任：在下方貼上公司 CA 憑證（PEM）"
    if "invalidCredentials" in msg or "52e" in msg:
        return "帳號或密碼錯誤"
    return msg


def verify_password(username, password):
    """重新確認身分（刪除正式文件等高風險操作）：本機帳號比對本機密碼，其他用 AD 驗證。
    回傳 User 或 None。不登入、不改 session。"""
    username = clean_username(username)
    if not username or not password or len(password) > security.MAX_PASSWORD:
        return None
    user = User.query.filter_by(username=username).first()
    if user is None:
        check_password_hash(_DUMMY_HASH, password)
        return None
    if user.password_hash:
        return user if check_password_hash(user.password_hash, password) else None
    if current_app.config["AUTH_MODE"] == "dev":
        return user
    return user if ad_authenticate(username, password) else None


def confirm_identity(what, fail_action):
    """高風險操作前再次確認身分：表單的 auth_username 必須是目前登入者本人，auth_password 用 AD 驗證
    （本機緊急帳號用本機密碼）。通過回傳 None；失敗回傳錯誤訊息，並寫入稽核紀錄（fail_action）。"""
    from flask_login import current_user

    from flask import g

    from .models import AuditLog

    if g.get("session_via") == "rescue":
        return f"救援登入不能執行需要確認身分的操作；還原請改用主機指令 {naming.host_cmd('restore')}。"
    name = (request.form.get("auth_username") or "").strip()
    if not name or not request.form.get("auth_password"):
        return f"請輸入您的帳號與密碼確認{what}。"
    if naming.portal_auth():
        return _confirm_via_portal(what, fail_action, name)
    locked = security.blocked(current_user.username)
    if locked:
        return locked  # 已鎖定：不再送到 AD，也不再寫稽核（避免灌爆紀錄）
    if clean_username(name) != current_user.username:
        err = f"帳號必須是目前登入的您本人（{current_user.username}）。"
    elif verify_password(name, request.form.get("auth_password")) is None:
        err = "帳號或密碼錯誤，" + ("未刪除任何檔案。" if what == "刪除" else f"未{what}。")
        security.record_failure(current_user.username)  # 與登入共用鎖定計數
    else:
        return None
    db.session.add(AuditLog(action=fail_action, actor_id=current_user.id, target=name[:128],
                            detail=f"{what}的身分確認失敗：{err}；來源 {request.remote_addr or '?'}"[:500]))
    db.session.commit()
    return err


# 身分確認失敗的稽核代碼 → 入口 /v1/reauth 的用途
REAUTH_PURPOSE = {"delete_auth_fail": "delete_report", "restore_auth_fail": "backup_restore",
                  "backup_del_auth_fail": "backup_delete", "backup_dl_auth_fail": "backup_download"}


def _confirm_via_portal(what, fail_action, name):
    """AUTH_MODE=portal：密碼由入口確認（AD 帳號用 AD 密碼、平台緊急帳號用入口的本機密碼）；鎖定計數在入口。
    本人檢查、稽核與呼叫端的流程不變。"""
    from flask import g
    from flask_login import current_user

    from .models import AuditLog
    from .portal import client

    note = ""
    if clean_username(name) != current_user.username:
        err = f"帳號必須是目前登入的您本人（{current_user.username}）。"
    else:
        try:
            res = client.reauth(g.get("session_psid") or "", name, request.form.get("auth_password"),
                                REAUTH_PURPOSE.get(fail_action, "delete_report"), security.client_ip())
        except client.PortalUnavailable as e:
            current_app.logger.warning("入口無法連線，無法確認身分：%s", e)
            res = {"ok": False, "error": "unavailable"}
        if res["ok"]:
            return None
        if res["error"] == "locked":
            return f"嘗試次數過多，請 {res.get('minutes') or security.setting('login_lock_minutes')} 分鐘後再試。"
        if res["error"] == "unavailable":
            err, note = "入口暫時無法連線，無法確認身分，操作未執行。", "入口無法連線"
        elif res["error"] == "not_self":
            err = f"帳號必須是目前登入的您本人（{current_user.username}）。"
        else:
            err = "帳號或密碼錯誤，" + ("未刪除任何檔案。" if what == "刪除" else f"未{what}。")
    db.session.add(AuditLog(action=fail_action, actor_id=current_user.id, target=name[:128],
                            detail=f"{what}的身分確認失敗：{note or err}；來源 {request.remote_addr or '?'}"[:500]))
    db.session.commit()
    return err


def confirmed_suffix():
    """身分確認通過後寫在稽核紀錄的說明。"""
    how = "身分確認通過（入口）" if naming.portal_auth() else "AD 身分確認通過"
    return f"（{how}；來源 {request.remote_addr or '?'}）"


def _next_url(default=None):
    # 只允許站內相對路徑，避免開放式重新導向（規則見 security.safe_next）
    return security.safe_next(request.args.get("next", "")) or default or url_for("views.warroom")


def clean_username(raw):
    """接受 user、user@網域、DOMAIN\\user，統一成 sAMAccountName（小寫）。
    只保留可見字元，長度上限 64（過長或含控制字元視為空帳號）。"""
    name = (raw or "")[:256].strip().split("\\")[-1].split("@")[0].strip().lower()
    if len(name) > security.MAX_USERNAME or any(not c.isprintable() or c.isspace() for c in name):
        return ""
    return name


def _fail_audit(username, why):
    from .models import AuditLog

    db.session.add(AuditLog(action="login_fail", actor_id=None, target=username[:128],
                            detail=f"{why}；來源 {request.remote_addr or '?'}"[:500]))
    db.session.commit()


def _local_login(username, password):
    """本機帳號（系統管理員緊急帳號）：不經 AD，只比對本機密碼。只能從後台登入頁使用。
    帳號不存在或不是本機帳號時也比對一次假雜湊，回應時間一致。"""
    user = User.query.filter_by(username=username).first()
    ok = check_password_hash(user.password_hash if user is not None and user.password_hash else _DUMMY_HASH,
                             password or "")
    if user is None or not user.password_hash or not password or not ok:
        return None
    current_app.logger.warning("本機帳號 %s 登入（後台）", username)
    return user


def _ad_login(username, password):
    """AD 帳號：以本人帳密 bind AD；首次登入建立帳號（訪客）。本機帳號不接受 AD 登入。
    也不接受：含 # 的帳號（停用或保留，例如主機救援帳號 rescue#host）、角色是 admin（本機 / 平台緊急帳號）卻沒有密碼的列
    （入口名單或救援連結建立的列；退回本機登入後不能被同名的 AD 帳號接手成系統管理員）。"""
    existing = User.query.filter_by(username=username).first()
    if existing is not None and existing.password_hash:
        return None
    if "#" in username or (existing is not None and existing.role == "admin"):
        current_app.logger.warning("AD 帳號 %s 不能登入：保留的帳號名稱或沒有密碼的緊急帳號列", username)
        return None
    groups = sysconf.group_list("\n".join(sysconf.get("platform_admin_group") or [])) if naming.is_portal() else []
    if current_app.config["AUTH_MODE"] == "dev":
        result = (username, None) if username and password else None
    elif groups:
        result = ad_authenticate(username, password, platform_groups=groups)
    else:
        result = ad_authenticate(username, password)
    if not result:
        return None
    display_name, email = result[0], result[1]
    user = existing
    if naming.is_portal():
        # 平台入口：首次登入建立平台帳號（member，等待平台管理員授權專案）；設定了平台管理員群組時，
        # 每次登入以群組成員身分決定 sys_admin（平台管理員的「AD 群組」來源；失去時，如果也不是個別指定的平台管理員，
        # 其他工作階段由 security._on_flush 撤銷）。個別指定（platform_admin）不在這裡判斷，也永遠不清除
        if not user:
            user = User(username=username, kind="ad")
            user.set_role("member")
            db.session.add(user)
        if len(result) > 2 or current_app.config["AUTH_MODE"] != "dev":
            # 沒有設定平台管理員群組時（清除後）：AD 帳號一律不是平台管理員，只有平台緊急帳號是
            was = bool(user.sys_admin)
            user.sys_admin = bool(result[2]) if len(result) > 2 else False
            if was != user.sys_admin and user.id is not None:  # AD 群組成員身分改變（首次登入不通知）
                from . import teams

                if user.sys_admin:
                    rest = "（原本已是個別指定的平台管理員）" if user.platform_admin else "（成為平台管理員）"
                else:
                    rest = "（仍是個別指定的平台管理員）" if user.platform_admin else "（不再是平台管理員）"
                teams.portal_event("p_platform_admin", username=username, actor="AD 登入同步",
                                   detail=f"{username} {'成為' if user.sys_admin else '不再是'}平台管理員群組的成員{rest}")
        if current_app.config["AUTH_MODE"] != "dev" or not user.display_name:  # 開發模式沒有 AD 資料可同步
            user.display_name = display_name or user.display_name
            user.email = email or user.email
        return user
    if not user:
        # 首次登入：AD 帳號一律為訪客（只能看歡迎頁，等系統管理員在「帳號管理」設定角色）。
        # 開發模式沿用一線使用者。之後角色一律由系統管理員設定，登入時不再變更。
        user = User(username=username)
        user.set_role("first_line" if current_app.config["AUTH_MODE"] == "dev" else "guest")
        db.session.add(user)
    user.display_name = display_name
    user.email = email
    return user


def _finish(user, front=False):
    """登入。front=True（前台）：管理員帳號這次登入只有一線使用者權限（session 旗標，見 models.load_user）。"""
    from flask import session

    from .models import FRONT_ONLY, REVIEWER_ROLES

    manager = user.is_admin or user.role in REVIEWER_ROLES
    user.last_login = datetime.now()
    security.clear_failures(user.username)
    if naming.is_portal():  # 入口的工作階段：psid 是給專案的公開代號；後台身分給 /go 判斷
        from .portal.views import new_psid

        security.start_session(user, psid=new_psid(), backoffice=not front)
    else:
        security.start_session(user)  # 清掉登入前的 session 內容，換新的伺服器端工作階段
    record_ip_login(user, "前台" if front else "後台")
    db.session.commit()
    login_user(user)
    session[FRONT_ONLY] = bool(front)
    if front and manager:  # 每一頁上方另有提醒（base.html）
        current_app.logger.info("管理員帳號 %s 從前台登入，權限限制為一線使用者", user.username)


IP_LOGIN = "ip_login"  # 稽核：從 IP 備援入口登入


def record_ip_login(user, kind):
    """從 IP 備援入口（DNS 無法使用時）登入另記一筆「IP 備援入口登入」（不 commit）：平常不應該出現，
    健康檢查列出 24 小時內的筆數與帳號。所有登入路徑（入口前台 / 後台、主機救援連結）都要呼叫。"""
    if not naming.via_ip():
        return
    from .models import AuditLog

    db.session.add(AuditLog(action=IP_LOGIN, actor_id=user.id, target=user.username[:128],
                            detail=(f"IP 備援入口登入：{kind}；帳號 {user.username}；"
                                    f"網址 {naming.ip_url()}；來源 {security.client_ip()}")[:500]))

FAIL = "帳號或密碼錯誤，或您沒有使用此系統的權限。"
DISABLED = "帳號已停用，請洽平台管理員。"
BYE = "已登出所有專案。"
REJECT_TEXT = "登入連結無效或已過期，請重新進入。"
# 專案轉回入口登入頁時帶的固定代碼（只接受這幾個，不從中取任何網址）：m=bye 已登出、m=fail 進入失敗
NOTICE_CODES = {"bye": (BYE, "success"), "fail": (REJECT_TEXT, "error")}


def _portal_login_get(endpoint):
    """平台入口的 /login、/admin（GET）：舊的 ?next= 改存在 session（login_return），?bye=1 / ?m= 換成提示訊息，
    都轉到乾淨的網址（網址列不留查詢字串）。其他情況回傳 None（顯示登入頁）。"""
    from flask import session
    from flask_login import current_user

    from .portal.views import RETURN_KEY, remember_path

    args = request.args
    if "next" in args:
        if security.safe_next(args.get("next") or ""):
            remember_path(args.get("next"))
        return redirect(url_for(endpoint), 303)
    code = "bye" if args.get("bye") == "1" else args.get("m")
    if code in NOTICE_CODES:
        text, category = NOTICE_CODES[code]
        flash(text, category)
        if current_user.is_authenticated:
            session.pop(RETURN_KEY, None)
            return redirect(url_for("portal.cards"), 303)
        return redirect(url_for(endpoint), 303)
    return None


def _take_return():
    """取出登入後要回去的地方（只能用一次；超過 9 分鐘不用）。在 _finish（清除 session）之前呼叫。"""
    import time

    from flask import session

    from .portal.views import RETURN_KEY, RETURN_MAX_AGE

    ret = session.pop(RETURN_KEY, None)
    if not isinstance(ret, dict) or time.time() - int(ret.get("at") or 0) > RETURN_MAX_AGE:
        return None
    return ret


def _return_url(ret):
    """login_return → 入口內的網址（再檢查一次：登記的專案、nonce 格式、專案內的路徑）；不合格時 None。"""
    if not ret:
        return None
    if ret.get("k") == "path":
        return security.safe_next(ret.get("path") or "")
    if ret.get("k") != "go":
        return None
    from .portal import registry, tickets
    from .portal.views import clean_to

    code = ret.get("code")
    if code not in {p.code for p in registry.projects()}:
        return None
    args = {"code": code, "bo": "1" if ret.get("bo") else "0"}
    n = ret.get("n")
    if n:
        if not isinstance(n, str) or not tickets.NONCE_RE.match(n):
            return None
        args["n"] = n
    to = clean_to(ret.get("to")) if ret.get("to") else None
    if to:
        args["to"] = to
    return url_for("portal.go", **args)


def _disabled(user, where):
    """平台入口：停用的帳號（帳密正確）不能登入。回傳是否已拒絕。"""
    if user is None or not naming.is_portal() or user.disabled_at is None:
        return False
    db.session.rollback()
    _fail_audit(user.username, f"{where}：帳號已停用")
    flash(DISABLED, "error")
    return True


@bp.route("/login", methods=["GET", "POST"])
def login():
    """前台登入：只接受公司 AD 帳號；本機帳號一律拒絕（請由後台 /admin 登入）。"""
    if naming.portal_auth():  # 平台入口登入：本專案沒有登入頁（沒有登入的人由 access_gate 轉到入口）
        return redirect(_next_url(), 303)  # 舊的 /login?next= 書籤：到原本的頁面
    if request.method == "GET" and naming.is_portal():
        r = _portal_login_get("auth.login")
        if r is not None:
            return r
    suffix = sysconf.login_suffix()
    if request.method == "POST":
        username = clean_username(request.form.get("username"))
        password = _password()
        locked = security.blocked(username)
        if locked:
            flash(locked, "error")
            return render_template("login.html", suffix=suffix), 429
        user = _ad_login(username, password) if username and password else None
        if _disabled(user, "前台登入"):
            return render_template("login.html", suffix=suffix)
        if user:
            ret = _take_return() if naming.is_portal() else None
            _finish(user, front=True)
            return redirect(_return_url(ret) or _next_url())
        local = User.query.filter_by(username=username).first() if username else None
        if local is not None and local.password_hash:
            current_app.logger.warning("本機帳號 %s 嘗試從前台登入，已拒絕", username)
            _fail_audit(username, "本機帳號不能從前台登入")
        elif username:
            _fail_audit(username, "前台登入失敗")
        _record(username)
        flash(FAIL, "error")
    return render_template("login.html", suffix=suffix)


def _password():
    """密碼過長（> 1024）直接當成空密碼，不送去雜湊或 AD。"""
    pw = request.form.get("password", "")
    return "" if len(pw) > security.MAX_PASSWORD else pw


def _record(username):
    """記一次登入失敗；剛好達到鎖定門檻時寫一筆稽核（之後被擋的嘗試不寫，避免灌爆紀錄）。"""
    before = security.blocked(username)
    security.record_failure(username)
    if not before and security.blocked(username):
        from .models import AuditLog

        db.session.add(AuditLog(action="login_locked", actor_id=None, target=(username or "")[:128],
                                detail=f"登入失敗次數過多，暫時鎖定；來源 {security.client_ip()}"[:500]))
        from . import teams

        teams.portal_event("p_locked", username=(username or "")[:128], ip=security.client_ip())
        db.session.commit()


def _backoffice_ok(user):
    from .models import REVIEWER_ROLES

    if naming.is_portal():  # 平台管理員、平台緊急帳號，或至少在一個專案可以使用後台
        from .portal import grants

        return grants.backoffice_ok(user)
    return bool(user.is_admin or user.role in REVIEWER_ROLES)


def _backoffice_home(user):
    """本機緊急帳號 → 系統設定；其他管理員 → 日報清單（待審核在最上面）。
    平台入口：平台管理員 → 入口後台；其他人 → 專案卡片。"""
    if naming.is_portal():
        return url_for("settings.index") if user.is_admin else url_for("portal.cards")
    return url_for("settings.index") if user.role == "admin" else url_for("views.warroom")


@bp.route("/admin", methods=["GET", "POST"], strict_slashes=False)
def admin_login():
    """後台登入：可選 AD 帳號或本機帳號；只限二線管理員以上（含檔案管理員、系統管理員）。
    後台＝審核、結案、正式文件、系統設定等（手機、平板可操作）；撰寫日報在前台（電腦）。"""
    from flask_login import current_user

    from flask import session

    from .models import FRONT_ONLY

    if request.method == "GET" and naming.is_portal():
        r = _portal_login_get("auth.admin_login")
        if r is not None:
            return r
    if (request.method == "GET" and current_user.is_authenticated and not session.get(FRONT_ONLY)
            and _backoffice_ok(current_user)):
        ret = _take_return() if naming.is_portal() else None
        return redirect(_return_url(ret) or _next_url(default=_backoffice_home(current_user)))
    if naming.portal_auth():  # 已登入、但不是後台身分：回入口以後台身分重新進入（沒有登入的人由 access_gate 轉走）
        from .portal_entry import begin_entry

        nxt = security.safe_next(request.args.get("next", "")) if request.method == "GET" else None
        return redirect(begin_entry(True, nxt or ""), 303)
    suffix = sysconf.login_suffix()
    method = request.form.get("method") or request.args.get("method") or "ad"
    if method not in ("ad", "local"):
        method = "ad"
    if request.method == "POST":
        username = clean_username(request.form.get("username"))
        password = _password()
        locked = security.blocked(username)
        if locked:
            flash(locked, "error")
            return render_template("admin_login.html", suffix=suffix, method=method), 429
        user = None
        if username:
            user = _local_login(username, password) if method == "local" else _ad_login(username, password)
        if _disabled(user, f"後台登入（{'本機' if method == 'local' else 'AD'}）"):
            return render_template("admin_login.html", suffix=suffix, method=method)
        if user and _backoffice_ok(user):
            if method == "local" and naming.is_portal():
                from . import teams

                teams.portal_event("p_emergency", username=user.username, ip=security.client_ip())
            ret = _take_return() if naming.is_portal() else None
            _finish(user)
            return redirect(_return_url(ret) or _next_url(default=_backoffice_home(user)))
        if user:  # 帳密正確但不是二線以上：不登入（帳密正確，不計入鎖定）
            # 平台入口：這次 AD 登入判斷已不是平台管理員群組成員（只清除群組來源 sys_admin；個別指定的平台管理員
            # 在 grants.backoffice_ok 就通過，不會到這裡，platform_admin 也不在這裡變更）
            lost_sa = naming.is_portal() and user.id is not None and not user.sys_admin
            uid = user.id
            db.session.rollback()
            if lost_sa:  # 平台入口：AD 登入時已不是平台管理員群組成員，即使沒有登入也要取消（其他工作階段由 _on_flush 撤銷）
                u = db.session.get(User, uid)
                if u is not None and u.sys_admin:
                    u.sys_admin = False
                    db.session.commit()
            _fail_audit(username, f"後台登入（{'本機' if method == 'local' else 'AD'}）：不是管理員")
            flash("你沒有後台權限。" if naming.is_portal()
                  else "後台只限管理員（二線管理員、檔案管理員、系統管理員）使用，請離開或改由前台登入。", "error")
        else:
            if username:
                _fail_audit(username, f"後台登入（{'本機' if method == 'local' else 'AD'}）失敗")
            _record(username)
            flash("帳號或密碼錯誤。", "error")
    return render_template("admin_login.html", suffix=suffix, method=method)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """登出只接受 POST（含 CSRF token）：避免別的網站用一張圖片或連結把使用者登出。
    同時刪除伺服器端工作階段，舊 cookie 即使被複製也不能再用。"""
    from flask import g
    from flask_login import current_user

    via = g.get("session_via") or "local"
    if naming.portal_auth():
        # 平台入口登入：一併登出入口（所有專案），回入口的登入頁
        bo = bool(g.get("session_backoffice"))
        if via == "portal":
            from .portal import client

            client.logout(g.get("session_psid") or "")
        logout_user()
        security.end_session()  # 登入標記（access_gate）保留：之後再開舊連結記為「工作階段過期」
        return redirect(f"{naming.portal_url_here()}/{'admin' if bo else 'login'}?m=bye", 303)
    local = bool(current_user.password_hash)
    if naming.is_portal():  # 入口登出：所有專案在下一次向入口確認時一併登出
        from flask import session

        from .models import FRONT_ONLY

        bo = not session.get(FRONT_ONLY) or request.args.get("to") == "admin"
        logout_user()
        security.end_session()
        flash(BYE, "success")
        return redirect(url_for("auth.admin_login" if bo else "auth.login"), 303)
    logout_user()
    security.end_session()
    return redirect(url_for("auth.admin_login" if local or request.args.get("to") == "admin" else "auth.login"))
