"""健康檢查。

- 系統設定頁「健康檢查」：run(system=True)，含服務、版本、HTTPS 憑證、磁碟等系統項目（以服務帳號執行）
- 維護背景服務依設定的間隔自動執行 run(system=True)
- rallydrs --project <專案> doctor（升級後驗證）：`flask doctor-json` 輸出 run()，系統項目由腳本以 root 檢查

每一項：group, name, status（ok / warn / fail）, detail, fix（照著做就能修好的指令或步驟）。
"""

import os
import shutil
import subprocess
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import text

from . import db, naming

DEFAULT_SECRET = ("dev-only-change-me", "請改成一段很長的隨機字串")


# 健康檢查等級：正常 → 事件 → 注意 → 告警 → 危險；失敗 = 功能無法運作
LEVELS = ("ok", "event", "warn", "alert", "danger", "fail")
LEVEL_LABELS = {"ok": "正常", "event": "事件", "warn": "注意", "alert": "告警", "danger": "危險", "fail": "失敗"}
SEVERE = ("alert", "danger", "fail")  # 系統管理員每一頁上方提醒、主機 doctor 結束代碼 1
STORAGE_LEVELS = ((95, "danger"), (90, "alert"), (85, "warn"), (80, "event"))  # 使用率 ≥ 門檻（%）
GB = 1024 ** 3


def _item(out, group, name, status, detail="", fix=""):
    out.append({"group": group, "name": name, "status": status, "detail": detail, "fix": fix})


def _profile_item(out, g):
    """文件格式設定檔：代號、版本、sha256、來源；外部設定檔的權限；資料庫綁定；資料庫中設定檔沒有的工作表。"""
    from .models import ChecklistItem
    from .profile import LEGACY_PROFILE, current, db_profile_id

    name = "文件格式設定檔"
    try:
        P = current()
    except RuntimeError as e:
        _item(out, g, name, "fail", str(e))
        return
    status, notes, fixes = "ok", [], []
    detail = f"{P.id} {P.version}（{P.sha256[:12]}），" + ("內建" if not P.external else f"外部 {P.source}")
    if P.external:
        paths = [P.source, os.path.join(P.source, "profile.toml"),
                 os.path.join(P.source, P.seed.checklist), os.path.join(P.source, P.seed.screenshot_sections)]
        unreadable = [p for p in paths if not os.access(p, os.R_OK)]
        writable = [p for p in paths if os.path.exists(p) and os.access(p, os.W_OK)] if os.geteuid() != 0 else []
        if unreadable:
            status = "fail"
            notes.append("無法讀取 " + "、".join(unreadable))
        if writable:
            status = "fail"
            notes.append("服務帳號可以寫入 " + "、".join(writable))
            fixes.append(f"sudo chown -R root:{naming.os_user()} {P.source}；目錄 chmod 0750、檔案 chmod 0640")
    try:
        bound = db_profile_id()
        if bound is None:
            notes.append("資料庫尚未記錄設定檔" + ("（v5.1.0 以前的資料庫，下次 flask seed 時記錄）"
                                                    if P.id == LEGACY_PROFILE else ""))
            if P.id != LEGACY_PROFILE and ChecklistItem.query.first() is not None:
                status = "fail"
                fixes.append(naming.host_cmd("profile adopt"))
        elif bound != P.id:
            status = "fail"
            notes.append(f"資料庫屬於「{bound}」，與載入的「{P.id}」不同")
            fixes.append("確認 app.env 的 DR_PROFILE 與資料庫是同一個專案")
        else:
            notes.append("資料庫綁定相符")
        keys = {k for (k,) in db.session.query(ChecklistItem.sheet).distinct()}
        extra = sorted(keys - {s.key for s in P.sheets})
        if extra:
            status = "warn" if status == "ok" else status
            notes.append("檢查項目中有設定檔沒有的工作表：" + "、".join(extra) + "（這些項目不會顯示也不會列入 PDF）")
            fixes.append("確認文件格式設定檔的 sheets，或在檢查項目頁刪除這些項目")
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        status = "fail"
        notes.append(f"無法讀取資料庫綁定：{str(e)[:160]}")
    _item(out, g, name, status, detail + "；" + "；".join(notes), "；".join(fixes))


def _portal_hello_ok():
    from .portal import client

    try:
        return bool(client.common_protocols(client.hello()))
    except client.PortalUnavailable:
        return False


def _private_key_files(d):
    """專案設定資料夾中看起來像私鑰的檔案（專案只能有入口的公鑰）。"""
    found = []
    try:
        names = os.listdir(d)
    except OSError:
        return found
    for n in names:
        p = os.path.join(d, n)
        try:
            if os.path.isfile(p) and os.path.getsize(p) < 65536:
                with open(p, "rb") as fh:
                    if b"PRIVATE KEY-----" in fh.read():
                        found.append(p)
        except OSError:
            continue
    return found


def _portal_items(out, g):
    """平台入口（v5.2.0）：專案端的入口相關項目。只有 AUTH_MODE=portal 才檢查金鑰、連線與成員同步。"""
    from urllib.parse import urlsplit

    from . import members, sysconf
    from .models import AuditLog, PortalGrant, PortalProject, RescueToken, TicketIssue
    from .portal import client, tickets

    cfg = current_app.config
    now = datetime.now()
    if not naming.is_portal():
        leftovers = sum(m.query.count() for m in (PortalGrant, PortalProject, TicketIssue))
        if leftovers:
            _item(out, g, "入口資料表", "warn", f"專案資料庫中有 {leftovers} 筆只屬於入口的資料（入口權限、專案名單、發出的進入票）",
                  "確認這個資料庫不是從入口的備份還原的")
    unused = RescueToken.query.filter(RescueToken.used_at.is_(None), RescueToken.expires_at > now).count()
    if unused:
        _item(out, g, "救援連結", "event", f"有 {unused} 個尚未使用、尚未過期的主機救援連結", "不需要時等它過期即可")
    if not naming.portal_auth():
        return
    # 入口金鑰
    pub = cfg.get("DR_PORTAL_PUBKEY_FILE") or ""
    try:
        keys = tickets.load_pubkeys(pub)
        status, detail, fix = "ok", f"{pub}：{'、'.join(sorted(keys))}", ""
    except tickets.KeyFileError as e:
        status, detail, fix = "fail", str(e), naming.portal_host_cmd("enroll")
    priv = _private_key_files(os.path.dirname(pub)) if pub else []
    if priv:
        status, detail = "fail", detail + "；專案設定資料夾中不應有私鑰：" + "、".join(priv)
        fix = "刪除這些私鑰檔（私鑰只在入口的 /etc/rallydrs/portal/keys），再執行 " + naming.portal_host_cmd("rotate-key")
    _item(out, g, "入口金鑰", status, detail, fix)
    # 入口連線
    try:
        info = client.hello()
        common = client.common_protocols(info)
        if common:
            _item(out, g, "入口連線", "ok", f"入口 {info.get('version') or '?'}，進入票格式 v{max(common)}")
        else:
            _item(out, g, "入口連線", "fail", f"入口與本專案沒有共同的進入票格式（入口 {info.get('protocols')}，"
                  f"本專案 {list(client.PROTOCOLS)}）", "先升級入口，再升級專案（見 docs/portal.md）")
    except client.PortalUnavailable as e:
        _item(out, g, "入口連線", "fail", f"無法連線到入口內部 API：{str(e)[:160]}",
              f"sudo systemctl status {naming.PORTAL_API_UNIT}；sudo rallydrs portal doctor")
    # 成員同步
    r = members.last_result()
    try:
        age = now - datetime.fromisoformat(r.get("at") or sysconf.get("portal_last_sync") or "")
    except ValueError:
        age = None
    fix = naming.host_cmd("flask portal-sync")
    if r.get("paused"):
        _item(out, g, "成員同步", "danger", r.get("error") or "成員名單異常，已暫停套用",
              naming.host_cmd("flask portal-sync --force") + "（先在入口確認名單正確）")
    elif age is None:
        _item(out, g, "成員同步", "warn", "尚未同步", fix)
    else:
        mins = int(age.total_seconds() // 60)
        st = "ok" if r.get("ok") and age < timedelta(minutes=15) else ("warn" if age < timedelta(hours=1) else "alert")
        _item(out, g, "成員同步", st, f"{mins} 分鐘前" + ("" if r.get("ok") else f"：{r.get('error')}"), "" if st == "ok" else fix)
    if r.get("conflicts"):
        _item(out, g, "帳號連結衝突", "alert", "；".join(r["conflicts"])[:400],
              "在入口確認帳號名稱；本專案同名的舊帳號可由主機管理員改名後再同步")
    # 直接訪問（沒有登入就開專案網址）：疑似異常連線
    from . import access_gate

    access_gate.health_item(out, g, "疑似異常連線")
    # 入口授權異動
    n = AuditLog.query.filter(AuditLog.action == "portal_privilege", AuditLog.created_at >= now - timedelta(hours=24)).count()
    if n:
        _item(out, g, "入口授權異動", "event", f"24 小時內入口提升權限 {n} 次", "在「稽核紀錄」篩選「入口權限提升」確認")
    # 同一個網域（cookie 與入口送票都需要）
    host = (urlsplit(naming.portal_url()).hostname or "").lower()
    mine = (urlsplit(cfg.get("PUBLIC_URL") or "").hostname or "").lower()
    if host and mine:
        if mine.endswith("." + host):
            _item(out, g, "入口網域", "ok", f"{mine} 在 {host} 之下")
        else:
            _item(out, g, "入口網域", "fail", f"本專案 {mine} 與入口 {host} 不在同一個網域之下（瀏覽器不會送出登入 cookie）",
                  f"確認 {naming.env_file()} 的 PUBLIC_URL 與 DR_PORTAL_URL")


def _ocr_items(out, g, now):
    from . import sysconf
    from .models import ReportImage

    pending = ReportImage.query.filter_by(ocr_status="pending").count()
    stuck = ReportImage.query.filter(ReportImage.ocr_status == "running",
                                     ReportImage.ocr_started_at < now - timedelta(minutes=10)).count()
    old = ReportImage.query.filter(ReportImage.ocr_status == "pending", ReportImage.created_at < now - timedelta(minutes=15)).count()
    never = ReportImage.query.filter(ReportImage.kind.in_(("screenshot", "staged")), ReportImage.ocr_status.is_(None)).count()
    hb = sysconf.get("ocr_heartbeat") or {}
    try:
        hb_age = (now - datetime.fromisoformat(hb["at"])).total_seconds() if hb.get("at") else None
    except (TypeError, ValueError):
        hb_age = None
    alive = hb_age is not None and hb_age < 180
    status = "fail" if stuck or old or ((pending or never) and not alive) else ("warn" if pending > 200 else "ok")
    detail = f"等待 {pending} 張、卡住 {stuck} 張、等超過 15 分鐘 {old} 張"
    if never:
        detail += f"、尚未排入 {never} 張（服務會自動排入）"
    detail += "；服務心跳 " + (f"{int(hb_age)} 秒前" if hb_age is not None else "沒有（服務沒有在執行，或是舊版）")
    _item(out, g, "截圖 OCR 佇列", status, detail,
          "" if status == "ok" else f"sudo systemctl restart {naming.unit('ocr')}；sudo journalctl -u {naming.unit('ocr')} -n 50"
                                    "（每張辨識完成都會記一行：結果、秒數、佇列剩幾張）")
    failed = ReportImage.query.filter_by(ocr_status="error").count()
    if failed:
        _item(out, g, "截圖 OCR 失敗", "warn", f"{failed} 張辨識失敗", "在日報的截圖分頁按「全部重新辨識」")


def _ai_items(out, g, prov, AIProvider, CheckReport):
    s = prov.settings()
    providers = AIProvider.query.count()
    usable = len(prov.available_providers())
    if not s["ai_enabled"]:
        _item(out, g, "AI 建議", "ok", f"未啟用（已設定 {providers} 個服務）")
    else:
        ai_wait = CheckReport.query.filter_by(ai_status="pending").count()
        _item(out, g, "AI 建議", "ok" if usable else "fail", f"可用服務 {usable}/{providers}、等待產生 {ai_wait} 份",
              "" if usable else "系統設定 → AI 建議：新增或啟用 AI 服務，並按「測試連線」")
    md_dir = s["check_md_dir"]
    if md_dir:
        writable = os.path.isdir(md_dir) and os.access(md_dir, os.W_OK)
        _item(out, g, "檢查結果.md 匯出", "ok" if writable else "warn", md_dir,
              "" if writable else f"系統設定 → AI 建議：改成可寫入的位置，或 sudo mkdir -p {md_dir} && sudo chown {naming.os_user()}:{naming.os_user()} {md_dir}")



def pg_dump_version(major=None):
    """備份實際會用的 pg_dump 的主版本（例如 16；見 backup.pg_tool）；沒有安裝時為 None。"""
    from .backup import pg_tool, tool_major

    exe = pg_tool("pg_dump", major)
    return tool_major(exe) if exe else None


def _db_items(out, g):
    """PostgreSQL：連線、資料庫結構版本、大小、備份工具版本。查詢失敗時丟出例外（由呼叫端列為連線失敗）。"""
    from .dbcheck import head_revision

    row = db.session.execute(text("SELECT current_database(), pg_database_size(current_database()), "
                                  "current_setting('server_version_num')::int, current_setting('server_version')")).one()
    name, size, vnum, vtext = row
    _item(out, g, "連線", "ok", f"PostgreSQL {vtext.split()[0]}，資料庫 {name}（{size / 1e6:.1f} MB）")
    cur = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    head = head_revision()
    _item(out, g, "結構版本", "ok" if cur == head else "fail", cur or "（未初始化）",
          "" if cur == head else "以 root 執行 rallydrs --project <專案> upgrade（會執行 flask db upgrade 與 flask seed）")
    major = vnum // 10000
    from .backup import pg_tool, tool_major

    tools = {n: (lambda exe: (exe, tool_major(exe) if exe else None))(pg_tool(n, major))
             for n in ("pg_dump", "pg_restore", "psql")}
    missing = [n for n, (exe, v) in tools.items() if v is None]
    other = [f"{n} {v}" for n, (exe, v) in tools.items() if v is not None and v != major]
    fix = f"安裝與資料庫相同版本的用戶端：apt install postgresql-client-{major}"
    if missing:
        _item(out, g, "備份工具", "fail", f"找不到 {'、'.join(missing)}，無法備份或還原資料庫", fix)
    elif other:
        older = any(v < major for _, v in tools.values())
        _item(out, g, "備份工具", "fail" if older else "warn",
              f"{'、'.join(other)} 與資料庫 PostgreSQL {major} 版不同" + ("，無法備份或還原" if older else ""), fix)
    else:
        _item(out, g, "備份工具", "ok", f"pg_dump / pg_restore / psql {major}（{os.path.dirname(tools['pg_dump'][0])}）")


def abnormal_items(items):
    """不是正常的項目，最嚴重的在前面。"""
    order = {k: i for i, k in enumerate(LEVELS)}
    return sorted((i for i in items if i["status"] != "ok"), key=lambda i: -order.get(i["status"], len(LEVELS)))


def summarize(items):
    return {k: sum(1 for i in items if i["status"] == k) for k in LEVELS}


def storage_level(pct):
    return next((lv for th, lv in STORAGE_LEVELS if pct >= th), "ok")


def _mount_of(path):
    path = os.path.realpath(path)
    while not os.path.ismount(path) and path != os.path.dirname(path):
        path = os.path.dirname(path)
    return path


def storage():
    """每個掛載點的用量（資料、截圖、備份、系統）：[{mount, uses, total, used, free, pct, level}]，單位 bytes。"""
    from . import sysconf

    cfg = current_app.config
    paths = [(current_app.instance_path, "資料庫與正式 PDF"), (cfg.get("UPLOAD_DIR"), "截圖"),
             (sysconf.backup_dir(), "備份"), ("/", "系統")]
    mounts = {}
    for p, use in paths:
        if not p:
            continue
        probe = p
        while probe and not os.path.exists(probe):  # 備份位置還沒建立時看上一層
            probe = os.path.dirname(probe)
        if not probe:
            continue
        m = _mount_of(probe)
        mounts.setdefault(m, []).append(use)
    out = []
    for m, uses in mounts.items():
        try:
            du = shutil.disk_usage(m)
        except OSError:
            continue
        # 與 df 的 Use% 相同：已用 /（已用 + 可用），不含保留給 root 的空間
        pct = du.used / (du.used + du.free) * 100 if du.used + du.free else 0
        out.append({"mount": m, "uses": "、".join(dict.fromkeys(uses)), "total": du.total, "used": du.used,
                    "free": du.free, "pct": pct, "level": storage_level(pct)})
    return out


def storage_text(s):
    return (f"已用 {s['used'] / GB:.1f} GB / 共 {s['total'] / GB:.1f} GB（{s['pct']:.1f}%），"
            f"剩餘 {s['free'] / GB:.1f} GB · {s['uses']}")


def _storage_checks(out):
    g = "儲存空間"
    for s in storage():
        lv = s["level"]
        _item(out, g, f"磁碟 {s['mount']}", lv, storage_text(s),
              "" if lv == "ok" else "清理舊資料或擴充磁碟；備份可在「系統設定 → 備份還原」減少保留份數或改存 NAS"
              + ("（已達危險等級，空間用完時資料庫與備份會寫入失敗）" if lv == "danger" else ""))


def _settings_items(out, g, cfg):
    """SECRET_KEY、Cookie、代理權杖（專案與入口共用）。"""
    sk = cfg.get("SECRET_KEY") or ""
    if sk in DEFAULT_SECRET or len(sk) < 32:
        _item(out, g, "SECRET_KEY", "fail", "使用預設值或太短",
              f"在 {naming.env_file()} 設定 SECRET_KEY=$(openssl rand -hex 32)（每個專案不同），再執行 {naming.host_cmd('restart')}")
    else:
        _item(out, g, "SECRET_KEY", "ok", f"{len(sk)} 字元")


def _url_host(url):
    from urllib.parse import urlsplit

    try:
        return (urlsplit(url or "").hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _domain_items(out, g, cfg):
    """網址與網域一致（入口、專案、入口登記資料都要在主機 host.conf 的網域之下）。不一致時入口簽發的進入票、
    發行者比對、cookie 與通知裡的連結都會錯（例如以非預設網域轉換後 app.env 仍是舊網域）。"""
    hc = naming.host_conf_domain()
    dom = hc or naming.domain()
    if not dom:
        return  # 開發環境：沒有 host.conf 也沒有設定網址
    code = naming.project()
    probs, fix = [], ""
    if naming.is_portal():
        fix = "sudo rallydrs portal install（依 host.conf 重新產生 app.env 與登記資料）"
        pd = (cfg.get("DR_PORTAL_DOMAIN") or "").strip().strip("/").lower().rstrip(".")
        if hc and pd != hc:
            probs.append(f"DR_PORTAL_DOMAIN={pd or '（空白）'}，主機的網域是 {hc}")
        from .portal import registry

        for p in registry.projects():
            if p.host.lower().rstrip(".") != f"{p.code}.{dom}":
                probs.append(f"專案 {p.code} 登記的網址 {p.url}，應為 https://{p.code}.{dom}")
                fix += f"；sudo rallydrs portal enroll --project {p.code}"
    else:
        fix = f"以 root 執行 {naming.host_cmd('install')}（依 host.conf 重新產生 app.env）"
        mine = _url_host(cfg.get("PUBLIC_URL"))
        if mine and code and mine != f"{code}.{dom}":
            probs.append(f"PUBLIC_URL 的主機 {mine}，應為 {code}.{dom}")
        portal = _url_host(cfg.get("DR_PORTAL_URL"))
        if cfg.get("DR_PORTAL_URL") and portal != dom:
            probs.append(f"DR_PORTAL_URL 的主機 {portal or '（無法解析）'}，應為 {dom}")
    if probs:
        _item(out, g, "網址與網域", "fail", f"與網域 {dom}{'（host.conf）' if hc else ''} 不一致：" + "；".join(probs)[:400], fix)
    else:
        _item(out, g, "網址與網域", "ok", f"網域 {dom}" + ("（與 host.conf 相同）" if hc else ""))


IP_LOGIN_WINDOW = timedelta(hours=24)


def ip_login_summary(now=None):
    """過去 24 小時從 IP 備援入口登入的 (次數, [帳號…])（稽核 ip_login）。"""
    from .models import AuditLog

    now = now or datetime.now()
    rows = (AuditLog.query.filter(AuditLog.action == "ip_login", AuditLog.created_at >= now - IP_LOGIN_WINDOW)
            .order_by(AuditLog.id.desc()).limit(500).all())
    users = list(dict.fromkeys(r.target or "?" for r in rows))
    return len(rows), users


def _ip_items(out, g, ldap_urls=None):
    """IP 備援入口（DNS 無法使用時，主機 rallydrs ip-access）：網址、24 小時內的 IP 登入、AD 網址用主機名稱的提醒。"""
    import ipaddress
    from urllib.parse import urlsplit

    url = naming.ip_url()
    raw = (current_app.config.get("DR_IP_URL") or "").strip()
    if raw and not url:
        _item(out, g, "IP 備援入口", "warn", f"DR_IP_URL={raw[:80]} 格式不正確（應為 https://<IPv4>[:<連接埠>]），IP 備援入口沒有作用",
              "以 root 執行 sudo rallydrs ip-access on（重新寫入 app.env）")
        return
    if not url:
        return
    _item(out, g, "IP 備援入口", "ok", f"{url}/（DNS 無法使用時使用；通知與 PDF 的連結仍是網域）")
    n, users = ip_login_summary()
    if n:
        shown = "、".join(users[:8]) + ("…" if len(users) > 8 else "")
        _item(out, g, "IP 備援入口登入", "warn", f"過去 24 小時 {n} 次；帳號：{shown}",
              "到 稽核紀錄 篩選「IP 備援入口登入」查看來源 IP；DNS 正常時應使用網域，不明的登入請確認帳號本人並通報資安")
    else:
        _item(out, g, "IP 備援入口登入", "ok", "過去 24 小時沒有")
    names, ips = [], []
    for u in ldap_urls or ():
        try:
            host = (urlsplit(u).hostname or "").strip("[]")
        except ValueError:
            continue
        try:
            ipaddress.ip_address(host)
            ips.append(host)
        except ValueError:
            if host:
                names.append(host)
    if names and ips:
        _item(out, g, "DNS 失效時的 AD 登入", "ok",
              f"已設定網域控制站 IP（{'、'.join(dict.fromkeys(ips))}）：DNS 無法使用時，主機名稱查不到會改用這些位址"
              "（每個主機名稱要先等查詢逾時，登入會慢幾秒）",
              "使用 ldaps 時，用 AD 驗證設定頁的「測試」確認每一台的憑證都驗證通過（憑證要包含這個 IP）")
    elif names:
        _item(out, g, "DNS 失效時的 AD 登入", "warn",
              f"AD 網址使用主機名稱（{'、'.join(dict.fromkeys(names))}）：DNS 無法使用時查不到網域控制站，"
              "AD 帳號無法從 IP 備援入口登入（緊急帳號仍可登入）",
              "在 AD 驗證設定另外加入網域控制站的 IP 位址（例如 ldaps://<網域控制站 IP>；使用 ldaps 時網域控制站的憑證要包含這個 IP，"
              "否則憑證檢查會失敗）；並保留至少一個緊急帳號供 DNS 無法使用時登入")


def _cookie_proxy_items(out, g, cfg):
    if cfg.get("SESSION_COOKIE_SECURE"):
        _item(out, g, "Cookie", "ok", "只經 HTTPS 傳送")
    else:
        _item(out, g, "Cookie", "warn", "COOKIE_SECURE 未開啟（以 HTTP 部署時正常）",
              f"使用 HTTPS 時在 {naming.env_file()} 設定 COOKIE_SECURE=1")
    if os.environ.get("BEHIND_PROXY") == "1":
        if (os.environ.get("DR_PROXY_TOKEN") or "").strip():
            _item(out, g, "代理權杖", "ok", "只接受經由 nginx 的請求")
        else:
            _item(out, g, "代理權杖", "warn", "沒有設定 DR_PROXY_TOKEN：主機上的其他帳號可以直接連到網頁服務的連接埠，"
                  "繞過 nginx 的登入限速並偽造來源 IP", f"以 root 執行 {naming.host_cmd('install')}（產生權杖並更新 nginx）")


PORTAL_STALE = timedelta(minutes=10)
KEY_AGE_DAYS = 365


def _portal_kind_items(out):
    """平台入口（DR_KIND=portal）的項目（§9.6）：平台管理員、平台緊急帳號、每個登記專案的金鑰與連線、等待開通。"""
    from . import sysconf
    from .models import PortalProject, User
    from .portal import grants, registry, tickets

    g = "平台入口"
    now = datetime.now()
    groups = sysconf.get("platform_admin_group") or []
    emergency = [u for u in User.query.filter(User.role == "admin", User.password_hash.isnot(None)) if grants.is_emergency(u)]
    # 平台管理員的三種來源（v5.5.0）：平台緊急帳號、AD 群組（最後一次 AD 登入時是群組成員）、個別指定
    active = [src for _u, src in grants.platform_admins() if src]
    n_group = sum(1 for src in active if grants.SOURCE_GROUP in src)
    n_ind = sum(1 for src in active if grants.SOURCE_INDIVIDUAL in src)
    n_ad = sum(1 for src in active if grants.SOURCE_EMERGENCY not in src)
    counts = (f"平台緊急帳號 {len(emergency)} 個；AD 群組 {n_group} 位"
              + (f"（平台管理員群組 {'；'.join(groups)}）" if groups else "（未設定平台管理員群組）")
              + f"；個別指定 {n_ind} 位")
    add_fix = (("以平台緊急帳號登入入口後台 → 帳號管理 → 開啟該 AD 帳號 →「設為平台管理員」，或在主機執行 "
                if emergency else "在主機執行 ")
               + "sudo rallydrs portal platform-admin add <帳號>"
               + ("" if groups else "；也可以在 AD 驗證設定平台管理員群組"))
    if not emergency and not n_ad and not groups:
        _item(out, g, "平台管理員", "fail", "沒有平台管理員群組、個別指定的平台管理員，也沒有平台緊急帳號：沒有人能管理入口",
              "sudo rallydrs portal flask create-admin --username platform-admin；"
              "sudo rallydrs portal platform-admin add <帳號>")
    elif not n_ad:
        who = ("只有平台緊急帳號能管理入口" if emergency
               else "目前沒有可用的平台管理員（群組成員以 AD 從後台登入後才生效）")
        _item(out, g, "平台管理員", "warn", counts + "：沒有 AD 帳號的平台管理員，" + who
              + ("（群組成員要先以 AD 從後台登入一次）" if groups and emergency else ""), add_fix)
    else:
        _item(out, g, "平台管理員", "ok", counts)
    if not emergency:
        _item(out, g, "平台緊急帳號", "alert", "沒有平台緊急帳號：AD 無法使用時沒有人能登入入口後台",
              "sudo rallydrs portal flask create-admin --username platform-admin")
    keys_dir = current_app.config.get("DR_PORTAL_KEYS_DIR") or ""
    for code, p in registry.load_all().items():
        if not p.ok:
            _item(out, g, f"專案 {code}", "alert", f"登記資料格式錯誤：{p.error}",
                  f"sudo rallydrs --project {code} portal-enable（或重新執行專案升級，重寫登記資料）")
            continue
        try:
            kid, _key = tickets.load_private(keys_dir, code)
            st = os.stat(os.path.join(keys_dir, code, f"{kid}.key"))
            age = (now - datetime.fromtimestamp(st.st_mtime)).days
            if p.kid and p.kid != kid:
                _item(out, g, f"{p.name} 金鑰", "warn", f"使用中的金鑰 {kid} 與登記資料的 {p.kid} 不同（換金鑰中？）",
                      f"sudo rallydrs portal rotate-key --project {code}")
            elif age > KEY_AGE_DAYS:
                _item(out, g, f"{p.name} 金鑰", "event", f"金鑰 {kid} 已使用 {age} 天", f"sudo rallydrs portal rotate-key --project {code}")
            else:
                _item(out, g, f"{p.name} 金鑰", "ok", f"{kid}（{age} 天）")
        except (tickets.KeyFileError, OSError) as e:
            _item(out, g, f"{p.name} 金鑰", "fail", str(e)[:200], f"sudo rallydrs portal enroll --project {code}")
        if not p.portal_mode:
            _item(out, g, f"{p.name} 登入方式", "ok", "專案仍使用本機登入（尚未改用入口）")
            continue
        if not p.compatible:
            _item(out, g, f"{p.name} 版本", "fail", f"專案接受的進入票格式 {list(p.protocols)} 與入口不相容",
                  "先升級入口，再升級專案（見 docs/portal.md）")
        row = db.session.get(PortalProject, code)
        last = max([t for t in ((row.last_check_at, row.last_hello_at) if row else ()) if t], default=None)
        if last is None or now - last > PORTAL_STALE:
            _item(out, g, f"{p.name} 連線", "warn", "超過 10 分鐘沒有收到專案的連線" if last else "專案尚未連線到入口",
                  f"sudo systemctl status {naming.PORTAL_API_UNIT}；sudo rallydrs --project {code} doctor")
        else:
            _item(out, g, f"{p.name} 連線", "ok", f"{int((now - last).total_seconds() // 60)} 分鐘前")
    n = grants.pending_query().count()
    if n:
        _item(out, g, "等待開通", "event", f"{n} 個帳號等待平台管理員授權專案", "入口後台 → 帳號管理 → 等待開通")
    # 未知子網域（打錯或掃描 *.<網域>）：nginx 轉到入口並記錄，維護服務讀入入口的稽核紀錄
    from . import access_gate
    from .portal import unknown_hosts

    access_gate.health_item(out, g, "疑似異常連線（未知子網域）")
    unknown_hosts.health(out, g)


QUEUE_STALE = timedelta(minutes=15)


def _portal_notify_items(out):
    """平台入口：Teams 通知、M365 寄信、通知佇列、AI 設定（預設關閉 = 未啟用）、HTTPS 憑證要求。
    內部 API 服務的狀態在「服務」（_system_checks，naming.services() 含 rallydrs-portal-api.service）。"""
    from . import ai_providers as prov
    from . import graph, sysconf, teams, tls
    from .models import AIProvider, TeamsMessage

    g = "通知與 AI"
    on = [ev for ev in teams.PORTAL_EVENTS if sysconf.get(teams.key(ev, "on"))]
    url = teams.webhook()
    fix = "入口後台 → 通知"
    if not on:
        _item(out, g, "Teams 通知", "ok", "未啟用（沒有勾選任何事件）")
    elif not url:
        _item(out, g, "Teams 通知", "warn", "已勾選事件，但尚未設定 Teams Workflow 網址" if url == "" else "Teams 網址無法解密",
              f"{fix} → 填入 Teams Workflow 網址")
    else:
        last = sysconf.get("teams_last_result") or ""
        _item(out, g, "Teams 通知", "warn" if "失敗" in last else "ok", last or f"已設定（{len(on)} 種事件），尚未傳送過",
              f"{fix}：按「發 Teams 測試訊息」確認" if "失敗" in last else "")
    c = graph.config()
    if c.get("client_secret") is None:
        _item(out, g, "M365 寄信", "fail", "用戶端密碼無法解密（SECRET_KEY 換過？）", f"{fix} → 重新輸入用戶端密碼")
    elif not (c.get("graph_tenant_id") or c.get("graph_client_id")):
        _item(out, g, "M365 寄信", "ok", "未設定")
    else:
        miss = graph.missing(c, sharepoint=False)
        _item(out, g, "M365 寄信", "warn" if miss else "ok", ("設定不完整：" + "、".join(miss)) if miss
              else f"寄件信箱 {c.get('mail_sender')}", f"{fix} → Microsoft 365 寄信：填完後按「寄測試信」" if miss else "")
    old = TeamsMessage.query.filter(TeamsMessage.sent_at.is_(None), TeamsMessage.attempts < 3,
                                    TeamsMessage.created_at < datetime.now() - QUEUE_STALE).count()
    if old:
        _item(out, g, "通知佇列", "warn", f"{old} 則通知超過 15 分鐘還沒送出",
              f"確認維護背景服務 {naming.unit('maint')} 執行中；{fix} 查看最近一次結果")
    s = prov.settings()
    n = AIProvider.query.count()
    if not s["ai_enabled"]:
        _item(out, g, "AI 設定", "ok", f"未啟用（已設定 {n} 個服務）")
    else:
        usable = len(prov.available_providers())
        _item(out, g, "AI 設定", "ok" if usable else "fail", f"可用服務 {usable}/{n}",
              "" if usable else "入口後台 → AI 設定：新增或啟用 AI 服務並按「測試連線」，或關閉總開關")
    st = tls.state()
    if st["pending"] and st.get("pending_minutes", 0) >= 10:
        _item(out, "HTTPS", "憑證更換要求", "warn", f"要求已送出 {st['pending_minutes']} 分鐘，主機還沒有處理",
              f"sudo systemctl status {tls.PATH_UNIT}；sudo journalctl -u {tls.SERVICE_UNIT} -n 50")
    elif st.get("result") and not st["result"].get("ok"):
        _item(out, "HTTPS", "最近一次憑證更換", "warn", f"{st['result'].get('at', '')} 失敗：{st['result'].get('message', '')}"[:300],
              "入口後台 → HTTPS 憑證：依訊息修正後重新上傳")


def run_portal(system=False):
    """平台入口（DR_KIND=portal）的健康檢查：沒有日報、PDF、OCR、AI、發送的項目。"""
    from . import sysconf

    out = []
    cfg = current_app.config
    g = "設定"
    _settings_items(out, g, cfg)
    lc = sysconf.ldap_config()
    if not sysconf.ldap_configured(lc):
        _item(out, g, "AD 設定", "warn", "尚未設定 AD 伺服器，AD 帳號無法登入（平台緊急帳號仍可登入）",
              "以平台緊急帳號登入 → 系統設定 → AD 驗證")
    else:
        _item(out, g, "AD 設定", "ok", f"{'、'.join(lc['ldap_urls'])}（網域 {lc['ad_domain']}）")
        _ldap_reach(out, g, lc["ldap_urls"])
    _cookie_proxy_items(out, g, cfg)
    try:
        _domain_items(out, g, cfg)
    except Exception as e:  # noqa: BLE001 - 登記資料讀取失敗另有項目
        _item(out, g, "網址與網域", "warn", f"無法檢查：{str(e)[:160]}")
    try:
        _ip_items(out, g, lc["ldap_urls"] if sysconf.ldap_configured(lc) else ())
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        _item(out, g, "IP 備援入口", "warn", f"無法檢查：{str(e)[:160]}")
    try:
        _db_items(out, "資料庫")
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        _item(out, "資料庫", "連線", "fail", str(e)[:200], "檢查 app.env 的 DATABASE_URL 與 PostgreSQL 服務")
        return out
    try:
        _portal_kind_items(out)
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        _item(out, "平台入口", "入口檢查", "fail", str(e)[:200])
    try:
        _portal_notify_items(out)
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        _item(out, "通知與 AI", "通知檢查", "fail", str(e)[:200])
    _storage_checks(out)
    _backup_checks(out)
    if system:
        _system_checks(out)
    return out


def run(system=False):
    from . import ai_providers as prov
    from . import sysconf
    from .models import AIProvider, CheckReport, Report, User

    if naming.is_portal():
        return run_portal(system)
    out = []
    cfg = current_app.config

    # ---------------------------------------------------------------- 設定
    g = "設定"
    sk = cfg.get("SECRET_KEY") or ""
    if sk in DEFAULT_SECRET or len(sk) < 32:
        _item(out, g, "SECRET_KEY", "fail", "使用預設值或太短",
              f"在 {naming.env_file()} 設定 SECRET_KEY=$(openssl rand -hex 32)（每個專案不同），再執行 {naming.host_cmd('restart')}")
    else:
        _item(out, g, "SECRET_KEY", "ok", f"{len(sk)} 字元")
    mode = cfg.get("AUTH_MODE")
    if mode == "portal":
        _item(out, g, "驗證模式", "ok", f"平台入口（{naming.portal_url()}）")
    elif mode != "ldap":
        _item(out, g, "驗證模式", "fail", f"AUTH_MODE={mode}（任何帳號都能登入）", f"在 {naming.env_file()} 設定 AUTH_MODE=ldap")
    elif cfg.get("DR_PORTAL_URL") and _portal_hello_ok():
        _item(out, g, "驗證模式", "warn", "AD（LDAP）：尚未切換到入口登入",
              naming.host_cmd("portal-enable"))
    else:
        _item(out, g, "驗證模式", "ok", "AD（LDAP）")
    lc = sysconf.ldap_config()
    if mode == "ldap" and not sysconf.ldap_configured(lc):
        _item(out, g, "AD 設定", "warn", "尚未設定 AD 伺服器，AD 帳號無法登入（本機緊急帳號仍可登入）",
              "用本機緊急帳號登入 → 系統設定 → AD 驗證")
    elif mode == "ldap":
        _item(out, g, "AD 設定", "ok", f"{'、'.join(lc['ldap_urls'])}（網域 {lc['ad_domain']}）")
        _ldap_reach(out, g, lc["ldap_urls"])
    if cfg.get("SESSION_COOKIE_SECURE"):
        _item(out, g, "Cookie", "ok", "只經 HTTPS 傳送")
    else:
        _item(out, g, "Cookie", "warn", "COOKIE_SECURE 未開啟（以 HTTP 部署時正常）",
              f"使用 HTTPS 時在 {naming.env_file()} 設定 COOKIE_SECURE=1")
    _domain_items(out, g, cfg)
    try:
        # 入口登入的專案：AD 在入口檢查；IP 登入仍要列（主機救援連結可以直接從專案的 IP 連接埠登入）
        _ip_items(out, g, lc["ldap_urls"] if mode == "ldap" and sysconf.ldap_configured(lc) else ())
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        _item(out, g, "IP 備援入口", "warn", f"無法檢查：{str(e)[:160]}")

    if os.environ.get("BEHIND_PROXY") == "1":
        if (os.environ.get("DR_PROXY_TOKEN") or "").strip():
            _item(out, g, "代理權杖", "ok", "只接受經由 nginx 的請求")
        else:
            _item(out, g, "代理權杖", "warn", "沒有設定 DR_PROXY_TOKEN：主機上的其他帳號可以直接連到網頁服務的連接埠，"
                  "繞過 nginx 的登入限速並偽造來源 IP", f"以 root 執行 {naming.host_cmd('install')}（產生權杖並更新 nginx）")

    # ---------------------------------------------------------------- 資料庫
    g = "資料庫"
    try:
        _db_items(out, g)
        n_reports = Report.query.count()
        n_users = User.query.count()
        admins = [u for u in User.query.all() if u.is_admin]
        local = [u for u in admins if u.is_local_admin]
        _item(out, g, "資料", "ok", f"日報 {n_reports} 份、帳號 {n_users} 個")
        if naming.portal_auth():
            synced = [u for u in admins if u.portal_uid is not None]
            _item(out, g, "系統管理員", "ok" if synced else "warn",
                  f"入口同步的系統管理員 {len(synced)} 位（含平台緊急帳號）" if synced else "入口名單中沒有本專案的系統管理員",
                  "" if synced else "到入口帳號管理指派")
        elif not admins:
            _item(out, g, "系統管理員", "fail", "沒有任何系統管理員",
                  naming.host_cmd("flask create-admin --username sysadmin"))
        else:
            assigned = len(admins) - len(local)
            _item(out, g, "系統管理員", "ok" if assigned else "warn",
                  f"本機緊急帳號 {len(local)} 個、指派 {assigned} 個",
                  "" if assigned else "AD 帳號登入一次後，在「系統設定 → 帳號管理」指派檔案管理員或二線管理員為系統管理員")
    except Exception as e:  # 資料庫打不開時其他檢查也沒有意義
        db.session.rollback()
        _item(out, g, "連線", "fail", str(e)[:200], "檢查 app.env 的 DATABASE_URL 與 PostgreSQL 服務（systemctl status postgresql）")
        return out
    _profile_item(out, g)
    try:
        _portal_items(out, "平台入口")
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        _item(out, "平台入口", "入口檢查", "fail", str(e)[:200])

    # ---------------------------------------------------------------- PDF
    g = "PDF 輸出"
    tpl = cfg.get("PDF_TEMPLATE_XLSX")
    if tpl and os.path.isfile(tpl) and os.access(tpl, os.R_OK):
        _item(out, g, "CheckList 範本", "ok", tpl)
        try:
            from flask import has_app_context

            if has_app_context():
                from .checklist_template import diff_rows, template_status

                st = template_status()
                if st["error"]:
                    _item(out, g, "範本與檢查項目", "warn", st["error"])
                elif not st["ok"]:
                    _item(out, g, "範本與檢查項目", "warn",
                          f"檢查項目修改過，範本有 {len(diff_rows(st))} 處需要改版；改版前 PDF 只呈現範本中有的項目",
                          "檢查項目頁 → 下載範本修改清單，改好後在「系統設定 → PDF 與上傳」上傳")
                else:
                    _item(out, g, "範本與檢查項目", "ok", "一致")
        except Exception as e:  # noqa: BLE001
            db.session.rollback()  # PostgreSQL：查詢失敗後交易要先回復，後面的檢查才能繼續
            _item(out, g, "範本與檢查項目", "warn", f"無法比對：{str(e)[:160]}")
    else:
        _item(out, g, "CheckList 範本", "fail", "尚未上傳，無法產生 PDF",
              f"系統設定 → PDF 與上傳 → 上傳「{current_app.extensions['profile'].workbook.template_display_name}」")
    fonts = _fonts()
    missing = [f for f in ("Carlito", "Liberation Sans", "DejaVu Sans") if f not in fonts]
    font_dir = cfg.get("FONT_DIR")
    ms = font_dir and os.path.isdir(font_dir) and any(n.lower().endswith((".ttf", ".ttc")) for n in os.listdir(font_dir))
    if missing:
        _item(out, g, "字型", "fail", "缺少 " + "、".join(missing),
              "sudo apt-get install -y fonts-crosextra-carlito fonts-liberation fonts-dejavu-core")
    else:
        _item(out, g, "字型", "ok", "Carlito / Liberation / DejaVu" + ("，另有 Microsoft 字型" if ms else "（相容字型）"))
    from .pdf import fonts as pdf_fonts

    try:
        zh = pdf_fonts.cjk_path(font_dir)
    except Exception:  # noqa: BLE001
        zh = None
    if zh:
        _item(out, g, "中文字型", "ok", os.path.basename(zh))
    else:
        _item(out, g, "中文字型", "fail", "沒有可嵌入 PDF 的中文字型：浮水印與中文內容會缺字",
              "sudo apt-get install -y fonts-wqy-zenhei，或在「系統設定 → PDF 與上傳」上傳 kaiu.ttf / msjh.ttc")

    # ---------------------------------------------------------------- 結案與發送
    g = "結案與發送"
    from . import graph
    from .models import Delivery

    if sysconf.get("delivery_enabled"):
        miss = graph.missing()
        if miss:
            _item(out, g, "自動發送設定", "fail", "設定不完整：" + "、".join(miss) + "，結案後的發送會中止",
                  "系統設定 → 發送與通知")
        else:
            _item(out, g, "自動發送設定", "ok", f"{sysconf.get('sp_site_url')} → {sysconf.get('mail_to')}")
    else:
        _item(out, g, "自動發送設定", "warn", "未啟用：結案只產生正式 PDF，不會上傳 SharePoint 與寄出日報 Mail",
              "系統設定 → 發送與通知 → 啟用")
    errs = Delivery.query.filter_by(state="error").count()
    _item(out, g, "發送流程", "fail" if errs else "ok", f"{errs} 份日報發送中止" if errs else "沒有中止的發送",
          "開啟日報頁最下方的流程，修正原因後按「重試」" if errs else "")
    from . import teams

    url = teams.webhook()
    wants = sysconf.get("reminder_enabled") or any(sysconf.get(teams.key(ev, "on")) for ev in teams.EVENTS if ev != "reminder")
    if wants and not url:
        _item(out, g, "Teams 內部通知", "warn",
              "尚未設定 Teams Workflow 網址：每日提醒與發送中止通知不會送出" if url == "" else "Teams 網址無法解密",
              "系統設定 → 發送與通知 → 內部通知（Teams）")
    elif wants:
        last = sysconf.get("teams_last_result") or ""
        _item(out, g, "Teams 內部通知", "warn" if "失敗" in last else "ok", last or "已設定，尚未傳送過",
              "系統設定 → 發送與通知：按「發 Teams 測試訊息」確認" if "失敗" in last else "")

    # ---------------------------------------------------------------- 背景工作
    g = "背景工作"
    now = datetime.now()
    from .ocr import enabled as ocr_enabled

    if not ocr_enabled():
        _item(out, g, "截圖 OCR 佇列", "ok", "文件格式設定檔不做截圖時間辨識（OCR 背景服務閒置）")
    else:
        _ocr_items(out, g, now)
    _ai_items(out, g, prov, AIProvider, CheckReport)
    _tutorial_items(out)

    # ---------------------------------------------------------------- 儲存空間（80% 事件、85% 注意、90% 告警、95% 危險）
    _storage_checks(out)
    up = cfg.get("UPLOAD_DIR")
    if up and os.path.isdir(up) and not os.access(up, os.W_OK):
        _item(out, "儲存空間", "截圖資料夾", "fail", f"{up} 無法寫入", f"sudo chown -R {naming.os_user()}:{naming.os_user()} {up}")

    _backup_checks(out)
    if system:
        _system_checks(out)
    return out


def _tutorial_items(out):
    """教學影片：數量與對象、檔案是否都在、錄製版本與目前版本差太多時提醒（畫面可能已經不同）。"""
    from . import tutorials as tu
    from .backup import semver
    from .models import TutorialVideo

    g = "教學影片"
    videos = TutorialVideo.query.order_by(TutorialVideo.order, TutorialVideo.id).all()
    if not videos:
        _item(out, g, "教學影片", "ok", "尚未上傳（使用者的「教學」頁是空的；可在系統設定 → 教學影片上傳）")
        return
    folder = tu.folder(create=False)
    missing = [v.title for v in videos
               if any(n and not os.path.isfile(os.path.join(folder, n)) for n in (v.video_file, v.subs_file, v.chapters_file))]
    if missing:
        _item(out, g, "教學影片檔案", "warn", f"找不到檔案：{'、'.join(missing)}",
              "系統設定 → 教學影片：重新上傳，或從備份還原")
    covered = {c for v in videos for c in (v.audience or "").split(",") if c}
    lacking = [label for code, label in tu.AUDIENCES if code in ("first_line", "second_line", "file_manager")
               and code not in covered]
    detail = f"{len(videos)} 支：" + "；".join(f"{v.title}（{tu.audience_text(v)}）" for v in videos)
    if lacking:
        detail += f"。{'、'.join(lacking)}沒有對應的影片"
    _item(out, g, "教學影片", "ok", detail)
    current = semver()
    old = [f"{v.title}（v{v.recorded_version}）" for v in videos if tu.stale(v, current)]
    if old:
        _item(out, g, "影片版本", "warn", f"教學影片可能和目前畫面不同（目前 v{current}）：{'、'.join(old)}",
              "依 tools/tutorial/README.md 重新錄製，在系統設定 → 教學影片上傳新版並刪除舊版")
    if os.path.isdir(folder) and not os.access(folder, os.W_OK):
        _item(out, g, "影片資料夾", "warn", f"{folder} 無法寫入（無法上傳教學影片）",
              f"sudo chown -R {naming.os_user()}:{naming.os_user()} {folder}")


def _backup_checks(out):
    from . import backup, maint, sysconf

    g = "備份"
    root = sysconf.backup_dir()
    err = backup.check_dir(root)
    if err:
        _item(out, g, "備份位置", "fail", f"{root} {err}", "系統設定 → 備份還原：改成可寫入的位置")
        return
    _item(out, g, "備份位置", "ok", f"{root}（可寫入；空間見「儲存空間」）")
    nxt = maint.next_backup()
    if nxt:
        _item(out, g, "排程", "ok", f"{maint.schedule_text()}（下次完整備份 {nxt:%m/%d %H:%M}）")
    else:
        _item(out, g, "排程", "warn", "自動備份未啟用", "系統設定 → 備份還原：啟用每日自動備份")
    mode = maint.incr_mode()
    span = {"hours": f"約 {maint.incr_hours()} 小時", "daily": "約一天"}.get(mode)
    if not span:
        span = {"daily": "約一天", "weekly": "約一週", "monthly": "約一個月"}.get(sysconf.get("backup_full_freq") or "daily", "約一天")
    _item(out, g, "資料遺失範圍", "ok", f"主機損壞時最多可能遺失{span}的資料（依最近一次備份）")
    skipped = backup.skipped_backups()
    if skipped:
        _item(out, g, "其他專案的備份", "event", f"備份位置中有 {len(skipped)} 份其他專案的備份，已略過（不列出、不還原、不自動刪除）",
              "確認備份位置設定正確；每個專案要有自己的備份位置")
    last = backup.last_backup()
    if last:
        age = (datetime.now() - last["time"]).total_seconds() / 3600
        _item(out, g, "最近一次", "ok" if age <= 48 else "warn",
              f"{last['name']}（{age:.0f} 小時前，{last['size'] / 1e6:.1f} MB，共 {len(backup.list_backups())} 份）",
              "" if age <= 48 else f"系統設定 → 備份還原 → 立即備份；並確認維護背景服務 {naming.unit('maint')} 執行中")
    else:
        _item(out, g, "最近一次", "warn", "還沒有備份", "系統設定 → 備份還原 → 立即備份")
    from .models import MaintJob

    bad = MaintJob.query.filter_by(kind="backup").order_by(MaintJob.id.desc()).first()
    if bad and bad.status == "error":
        _item(out, g, "上次備份工作", "fail", f"{bad.finished_at:%m/%d %H:%M} 失敗：{bad.message[:150]}",
              "系統設定 → 備份還原：依錯誤訊息修正後按「立即備份」")


def _run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None, ""


def services():
    """這個專案的服務（rallydrs-web@<專案> 等）與主機共用的 nginx、PostgreSQL。"""
    return (*naming.services(), "nginx", "postgresql")


def _system_checks(out):
    """以服務帳號（非 root）可以做到的系統檢查；rallydrs --project <專案> doctor 以 root 做更完整的版本。"""
    from . import backup, maint

    g = "系統"
    try:
        with open("/proc/meminfo") as fh:
            mem = {ln.split(":")[0]: int(ln.split()[1]) for ln in fh if ":" in ln}
        avail = mem.get("MemAvailable", 0) // 1024
        _item(out, g, "可用記憶體", "ok" if avail >= 1024 else "warn", f"{avail} MB",
              "" if avail >= 1024 else "截圖 OCR 約需 1 GB，建議增加記憶體或 swap")
    except OSError:
        pass
    rc, ntp = _run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
    if rc is not None:
        _item(out, g, "時間同步", "ok" if ntp == "yes" else "warn", "NTP 已同步" if ntp == "yes" else "NTP 未同步（截圖日期檢查依賴正確的系統時間）",
              "" if ntp == "yes" else "主機管理員確認防火牆允許 UDP 123 對外連到 time.google.com（安裝與升級會自動設定）")
    ver = backup.version()
    if ver:
        from . import upgrade

        latest = upgrade.remote_head()
        if not latest:
            _item(out, g, "程式版本", "ok", f"{backup.display_version()}，無法連線檢查新版")
        elif latest == ver:
            _item(out, g, "程式版本", "ok", f"{backup.display_version()}，最新")
        else:
            _item(out, g, "程式版本", "warn", f"{backup.display_version()}，GitHub 上有新版 {latest[:7]}",
                  "系統設定 → 版本紀錄：按「升級到最新版」" if upgrade.available() else f"在主機執行：{upgrade.upgrade_cmd()}")

    g = "服務"
    rc, _ = _run(["systemctl", "--version"])
    if rc is None:
        _item(out, g, "systemd", "warn", "無法查詢服務狀態（不是以 systemd 執行）")
    else:
        for s in services():
            _, state = _run(["systemctl", "is-active", s])
            _item(out, g, s, "ok" if state == "active" else "fail", "執行中" if state == "active" else (state or "未知"),
                  "" if state == "active" else f"sudo systemctl restart {s}；sudo journalctl -u {s} -n 50")
    if not maint.worker_alive():
        _item(out, g, "維護背景服務", "fail", "超過 3 分鐘沒有回應：自動備份與自動健康檢查不會執行",
              f"sudo systemctl restart {naming.unit('maint')}；sudo journalctl -u {naming.unit('maint')} -n 50")

    g = "HTTPS"
    from .tls import current_cert

    # 憑證是主機層設定（所有專案共用）：由平台管理員在入口後台上傳，或主機管理員以 rallydrs host-tls 更換
    fix = ("入口後台 → HTTPS 憑證：上傳公司 CA 簽發的憑證（或主機執行 sudo rallydrs host-tls --cert <憑證檔> --key <私鑰檔>）"
           if naming.is_portal() else
           "請主機管理員執行 sudo rallydrs host-tls --cert <憑證檔> --key <私鑰檔>（主機層，所有專案共用）")
    cert = current_cert()  # 以這個專案的主機名稱（PUBLIC_URL）做 SNI，與使用者看到的是同一張
    if cert is None:
        _item(out, g, "憑證", "warn", "本機 443 埠沒有 HTTPS（密碼會以明文傳送）", fix)
    else:
        days = cert["days_left"]
        _item(out, g, "憑證", "ok" if days > 30 else ("warn" if days > 0 else "fail"),
              f"{'自簽，' if cert['self_signed'] else ''}{cert['subject']}，剩 {days} 天到期（{cert['not_after']:%Y-%m-%d}）",
              "" if days > 30 else fix)
        if cert.get("covers") is False:
            dom = naming.domain() or "<網域>"
            _item(out, g, "憑證名稱", "warn", f"憑證不包含 {cert['server_name']}（瀏覽器會顯示名稱不符）",
                  f"請主機管理員換成涵蓋 {dom} 與 *.{dom} 的憑證：sudo rallydrs host-tls --cert <憑證檔> --key <私鑰檔>"
                  "（自簽憑證：sudo rallydrs host-setup 會依網域重新產生）")


def _ldap_reach(out, g, urls):
    """每一台網域控制站都檢查；有一台可用就能登入（自動切換），全部連不上才算失敗。"""
    import socket
    from urllib.parse import urlparse

    ok, bad = [], []
    for url in urls:
        u = urlparse(url)
        port = u.port or (636 if u.scheme == "ldaps" else 389)
        try:
            socket.create_connection((u.hostname, port), timeout=3).close()
            ok.append(f"{u.hostname}:{port}")
        except OSError as e:
            bad.append(f"{u.hostname}:{port}（{e}）")
    if not bad:
        _item(out, g, "AD 連線", "ok", "、".join(ok) + " 可連線")
    elif ok:
        _item(out, g, "AD 連線", "warn", f"{'、'.join(ok)} 可連線；{'、'.join(bad)} 無法連線（登入會自動改用可連線的）",
              "確認無法連線那台網域控制站的 DNS、防火牆與服務")
    else:
        _item(out, g, "AD 連線", "fail", "、".join(bad) + " 無法連線", "確認 DNS、防火牆與網域控制站")


def _fonts():
    try:
        r = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=10)
        return {f.strip() for line in r.stdout.splitlines() for f in line.split(",")}
    except (OSError, subprocess.SubprocessError):
        return set()
