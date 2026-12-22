"""系統設定（AD 驗證、上傳、備份、健康檢查）：存在資料庫 AppSetting，前端「系統設定」頁維護。

讀取順序：資料庫（設定頁儲存過的值）→ .env（舊版安裝的 AD 設定）→ 文件格式設定檔的 settings_defaults
（只限 PROFILE_KEYS，例如 SharePoint 資料夾、Mail 主旨）→ 這裡的 DEFAULTS。

舊版安裝把 AD 設定寫在 .env：資料庫還沒有值時沿用 .env，管理員在設定頁儲存一次後就以資料庫為準。
每次讀取都查資料庫，所以網頁、OCR、AI、維護背景服務都不需要重啟就會套用新設定。

只有基礎設施（SECRET_KEY、資料庫位置、AUTH_MODE、反向代理 / Cookie）留在 .env，由安裝腳本管理。
"""

import json
import os
import re

from flask import current_app

from . import db
from .profile.schema import SETTINGS_KEYS

DEFAULT_BACKUP_DIR = "/var/backups/rallydrs/{project}"  # 每個專案自己的備份位置（見 default_backup_dir）
UPLOAD_CEILING_MB = 200  # nginx client_max_body_size；設定頁的上傳上限不能超過

DEFAULTS = {
    # AD / LDAP
    "ldap_url": "",
    "ad_domain": "",
    "ldap_base_dn": "",
    "ldap_required_group": "",  # 群組 DN，可多個（一行一個；.env / 指令可用 ; 分隔）
    "ldap_ca_pem": "",  # LDAPS 驗證用的公司 CA 憑證（PEM）；空白 = 系統預設 CA
    "ldap_timeout": 5,
    "login_suffix": "",
    # 戰情室
    "warroom_types": ["alarm", "check", "issue", "true_alarm", "onsite"],
    "warroom_warn_days": 3,  # 持續達這個天數標橘
    "warroom_alert_days": 7,  # 持續超過這個天數標紅
    # 說明 / 原因 / 備註含這些字的事件列為「已知狀態」，不算異常（不分大小寫；英數字要完整的字）
    "warroom_known_keywords": [],  # 專案的預設關鍵字由文件格式設定檔提供
    # 登入安全（開放外部連入時必要）
    "login_fail_user": 5,  # 同一帳號 N 分鐘內失敗幾次就暫時鎖定（在送到 AD 之前擋下，避免 AD 帳號被鎖）
    "login_fail_ip": 20,  # 同一來源 IP N 分鐘內失敗幾次就暫時封鎖
    "login_lock_minutes": 15,
    "session_idle_minutes": 120,  # 閒置多久自動登出
    "session_max_hours": 12,  # 登入後最長多久必須重新登入
    # 上傳
    "max_upload_mb": 20,
    # 備份
    "backup_enabled": True,
    "backup_time": "02:30",
    "backup_keep": 14,
    "backup_dir": "",  # 空白 = default_backup_dir()
    "backup_include_env": True,
    # 完整備份：頻率 daily / weekly / monthly，時間是 backup_time，保留 backup_keep 份
    "backup_full_freq": "daily",
    "backup_full_weekday": 6,  # 0 = 星期一 … 6 = 星期日
    "backup_full_monthday": 1,
    # 增量備份（與前一份相同的檔案共用空間）：off / daily（每天 backup_incr_time）/ hours（每 backup_incr_hours 小時）
    "backup_incr_mode": "off",
    "backup_incr_time": "12:30",
    "backup_incr_hours": 6,
    "backup_incr_keep": 14,
    "backup_db_hours": 0,  # v4.42.0 的資料庫快速備份；已改為增量備份，設定過的會沿用為「每幾小時增量」
    # 健康檢查
    # 稽核紀錄保存天數（180–366）：維護服務每天清除超過的紀錄
    "audit_retention_days": 366,
    "audit_purge_last": "",
    "ocr_heartbeat": None,  # OCR 背景服務每 30 秒寫入：{at, done, pid}
    "health_enabled": True,
    "health_interval_hours": 6,
    # 結案後自動發送（Microsoft Graph）
    "delivery_enabled": False,  # 關閉時結案只產生正式 PDF，上傳與寄信標為「未啟用」
    "graph_tenant_id": "",
    "graph_client_id": "",
    "graph_client_secret_enc": "",
    "sp_site_url": "",  # https://公司.sharepoint.com/sites/網站
    "sp_library": "",  # 文件庫名稱；空白 = 網站預設文件庫
    "sp_folder": "Daily Report/{yyyy}/{mm}",
    "sp_link_scope": "organization",  # organization / anonymous / none（只給檔案網址）
    "sp_link_expire_days": 0,
    "mail_sender": "",
    "mail_to": "",
    "mail_cc": "",
    "mail_subject": "Daily Report_{date}",
    # 月度追蹤表（今日紀錄及狀態追蹤 xlsx）：每月一個新檔，寄信時依檔名到 SharePoint 找當月檔案並建立連結
    "tracking_site_url": "",  # 空白 = 與日報同一個網站（及文件庫）
    "tracking_library": "",   # 空白 = 網站預設文件庫
    "tracking_folder": "",    # 空白 = 在整個文件庫裡依檔名搜尋；可用 {yyyy} {mm} {month_range}
    "tracking_name": "",
    # 字型、段距都寫在 inline style：Graph 寄出的信沒有 Outlook 預設樣式，不寫會變成新細明體 / Times New Roman
    "mail_body": ('<div style="font-family:Calibri,\'Microsoft JhengHei\',Arial,sans-serif;font-size:12pt;color:#000">\n'
                  '<p style="margin:0 0 24pt">今日報告檔案：<a href="{link}">{filename}</a></p>\n'
                  '<p style="margin:0 0 24pt">今日紀錄及狀態追蹤：<a href="{tracking_link}">{tracking_name}</a></p>\n'
                  '<p style="margin:0"><i>Best regards,</i></p>\n</div>'),
    # 每日提醒：期限前還沒完成發送，寄信給二線人員
    "reminder_enabled": True,
    "reminder_time": "12:30",
    "deadline_time": "13:00",
    # 內部狀態（不在表單上）
    "reminder_last": "",
    "reminder_result": "",
    "backup_last_scheduled": "",
    "health_last": None,
    "health_refresh": "",  # 設定變更後要求維護服務盡快重新檢查（時間）
}

# v5.2.0 起新增的設定一律放這裡，不放 DEFAULTS：golden 測試逐項傾印 DEFAULTS 與 teams.defaults()，
# 新舊版必須完全相同。get() / default() 在 DEFAULTS 之後查這裡。
EXTRA_DEFAULTS = {
    # 平台入口（DR_KIND=portal）
    "platform_admin_group": [],  # 平台管理員 AD 群組 DN（可多個，含巢狀成員）；安裝時指定，不寫在程式裡
    "host_analysis_daily": True,  # 入口「主機分析」每天自動執行一次（v5.11.0）
    "host_analysis_time": "08:00",  # 每天幾點之後執行
    "ticket_ttl_seconds": 30,  # 進入票有效秒數（10–60）
    "portal_grace_seconds": 300,  # 入口無法連線時，已登入的專案工作階段可繼續使用的秒數（0–1800；0 = 立即登出）
    "portal_uid_epoch": "",  # 入口帳號編號的世代：安裝時產生、每次還原後更新（專案據此重新連結帳號，見 members）
    "ticket_log_since": "",  # 進入票發出紀錄從這個時間起才完整（入口還原的時間；audit-reconcile 用）
    # 專案（AUTH_MODE=portal）：入口成員名單同步狀態
    "portal_rev_seen": None,
    "portal_last_sync": "",
    "portal_last_sync_result": "",
    "portal_sync_request": "",  # 要求維護服務盡快同步成員名單（時間；同步後清空）
    "portal_alert_teams": True,  # 入口提升權限時以本專案的 Teams 通知
    "portal_epoch_seen": "",  # 上次同步時入口的帳號編號世代
}
EXTRA_RANGES = {"ticket_ttl_seconds": (10, 60), "portal_grace_seconds": (0, 1800)}

# 資料庫沒有值時沿用 .env（舊版安裝）
ENV_FALLBACK = {
    "ldap_url": "LDAP_URL",
    "ad_domain": "AD_DOMAIN",
    "ldap_base_dn": "LDAP_BASE_DN",
    "ldap_required_group": "LDAP_REQUIRED_GROUP",
}

# 文件格式設定檔（settings_defaults）可以提供預設值的設定；登入、AD、安全性相關設定一律不行
PROFILE_KEYS = SETTINGS_KEYS

LDAP_KEYS = ("ldap_url", "ad_domain", "ldap_base_dn", "ldap_required_group", "ldap_ca_pem", "ldap_timeout", "login_suffix")


def _row(key):
    from .models import AppSetting

    return db.session.get(AppSetting, key)


def get(key):
    row = _row(key)
    if row is not None and row.value is not None:
        return json.loads(row.value)
    env = ENV_FALLBACK.get(key)
    if env:
        v = current_app.config.get(env)
        if isinstance(v, (set, list, tuple)):
            v = ",".join(sorted(v))
        if v:
            return v
    if key == "ldap_ca_pem":
        path = current_app.config.get("LDAP_CA_CERT")
        if path and os.path.isfile(path):
            try:
                with open(path, encoding="ascii", errors="ignore") as fh:
                    return fh.read()
            except OSError:
                pass
    if key == "max_upload_mb":
        return int(current_app.config.get("MAX_CONTENT_LENGTH", 20 * 1024 * 1024) // (1024 * 1024))
    if key in DEFAULTS or key in EXTRA_DEFAULTS:
        return default(key)
    if key.startswith("teams_"):  # Teams 內部通知的開關與模版預設值在 teams.py
        from .teams import defaults, portal_defaults

        d = defaults()
        return d[key] if key in d else portal_defaults().get(key)
    return None


def default(key):
    """沒有儲存過時的預設值：文件格式設定檔的 settings_defaults（PROFILE_KEYS），否則 DEFAULTS。
    回傳複本（清單），呼叫端修改不會影響預設值。"""
    if key in PROFILE_KEYS and current_app.extensions.get("profile") is not None:  # 平台入口沒有設定檔
        from .profile import current

        prof = current().settings_defaults
        if key in prof:
            v = prof[key]
            return list(v) if isinstance(v, tuple) else v
    v = DEFAULTS[key] if key in DEFAULTS else EXTRA_DEFAULTS.get(key)
    return list(v) if isinstance(v, list) else v


def known(key):
    """有預設值的系統設定（DEFAULTS 或 EXTRA_DEFAULTS）。"""
    return key in DEFAULTS or key in EXTRA_DEFAULTS


def int_setting(key):
    """整數設定，限制在 EXTRA_RANGES 的範圍內；值不正確時用預設值。"""
    try:
        v = int(get(key))
    except (TypeError, ValueError):
        v = int(default(key))
    lo, hi = EXTRA_RANGES.get(key, (v, v))
    return min(hi, max(lo, v))


def source(key):
    """'db'：已在設定頁儲存；'env'：沿用 .env；'default'：預設值。"""
    row = _row(key)
    if row is not None and row.value is not None:
        return "db"
    env = ENV_FALLBACK.get(key)
    if env and current_app.config.get(env):
        return "env"
    return "default"


def put(key, value, user=None):
    """寫入一項設定：INSERT … ON CONFLICT DO UPDATE（多個程序同時寫同一個 key 也不會主鍵衝突）。
    與其他變更在同一個交易中，由呼叫端 commit。"""
    from datetime import datetime

    from sqlalchemy.dialects.postgresql import insert

    from .models import AppSetting

    data = {"value": json.dumps(value, ensure_ascii=False), "updated_by_id": user.id if user else None,
            "updated_at": datetime.now()}
    stmt = insert(AppSetting).values(key=key, **data)
    db.session.execute(stmt.on_conflict_do_update(index_elements=[AppSetting.key], set_=data))
    row = db.session.identity_map.get(db.session.identity_key(AppSetting, key))
    if row is not None:  # 同一個 session 已載入的物件跟著更新，之後的 get() 讀到新值
        db.session.expire(row)


def many(keys):
    return {k: get(k) for k in keys}


def ldap_config():
    c = many(LDAP_KEYS)
    c["ldap_urls"] = url_list(c["ldap_url"])
    c["required_groups"] = group_list(c["ldap_required_group"])
    return c


def url_list(value):
    """AD 伺服器清單：一行一台（也接受空白、逗號、; 分隔），依序嘗試；去除重複。"""
    out = []
    for u in re.split(r"[\s,;]+", value or ""):
        if u and u.lower() not in {x.lower() for x in out}:
            out.append(u)
    return out


def group_list(value):
    """群組 DN 清單：一行一個，也接受 ; 分隔（DN 本身用逗號，所以不能用逗號分隔）；去除空白與重複。"""
    out = []
    for part in re.split(r"(?<!\\);|\r?\n", value or ""):
        dn = part.strip()
        if dn and dn.lower() not in {d.lower() for d in out}:
            out.append(dn)
    return out


def login_suffix():
    """登入頁帳號欄顯示的後綴（不含 @），例如 corp.com.tw；沒設定時用網域。"""
    return (get("login_suffix") or ldap_config().get("ad_domain") or "").strip().lstrip("@").lower()


def ldap_configured(c=None):
    c = c or ldap_config()
    return bool(c["ldap_url"] and c["ad_domain"] and c["ldap_base_dn"]
                and "example" not in c["ldap_url"] and "example" not in c["ad_domain"])


def default_backup_dir():
    """沒有在設定頁指定時的備份位置：DR_BACKUP_DIR，否則 /var/backups/rallydrs/<專案代號>。"""
    return current_app.config.get("BACKUP_DIR") or DEFAULT_BACKUP_DIR.format(
        project=current_app.config.get("DR_PROJECT") or "dev")


def backup_dir():
    return get("backup_dir") or default_backup_dir()


def max_upload_bytes():
    try:
        return max(1, int(get("max_upload_mb"))) * 1024 * 1024
    except (TypeError, ValueError):
        return 20 * 1024 * 1024
