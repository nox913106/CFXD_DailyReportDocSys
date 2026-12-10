"""匯入檢查表與截圖章節主檔，以及升級時一次性的資料轉換（flask seed）。

主檔來自目前的文件格式設定檔（app/profile）列出的種子檔（seed/checklist.json、seed/screenshot_sections.json），
每個專案只會寫入自己設定檔的主檔。資料庫以 app_setting 的 profile_id 綁定設定檔（ensure_profile_binding）。

v5 起這些步驟不在網頁服務啟動時執行：安裝 / 升級時 `flask db upgrade && flask seed`。
每一步都可以重複執行（已有資料就略過），並以 PostgreSQL advisory lock 避免兩個程序同時執行。
"""

import json
import uuid

from sqlalchemy import text

from .. import db
from ..models import ChecklistItem, ScreenshotSection

SEED_LOCK_KEY = 0x52445300  # pg_advisory_xact_lock 的鍵（"RDS\0"）；同一個資料庫內唯一即可


def run_seed():
    """flask seed：主檔、舊資料轉換、install_id。回傳做了哪些事的說明清單。全部在同一個交易中完成。"""
    done = []
    db.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SEED_LOCK_KEY})
    from ..naming import is_portal

    if is_portal():  # 平台入口：沒有主檔與文件格式設定檔，只需要 install_id（設定一律用預設值）
        if ensure_install_id():
            done.append("產生 install_id")
        from .. import sysconf
        from ..portal.grants import new_epoch

        if not sysconf.get("portal_uid_epoch"):
            new_epoch()
            done.append("產生帳號編號世代")
        db.session.commit()
        return done
    done += ensure_profile_binding()
    done += seed_master_data(commit=False)
    n = migrate_roles()
    if n:
        done.append(f"舊版審核者轉換為角色 {n} 個")
    n = backfill_not_launched()
    if n:
        done.append(f"補設「未上線」{n} 項")
    if ensure_install_id():
        done.append("產生 install_id")
    db.session.commit()
    return done


def ensure_profile_binding():
    """資料庫與文件格式設定檔的綁定（app_setting 的 profile_id）。在 run_seed 的 advisory lock 之下、寫入主檔之前執行。

    - 已記錄且相同：不做任何事；不同：ProfileMismatch。
    - 沒有記錄、也沒有日報 / 檢查項目 / 截圖章節（全新資料庫）：記錄目前的設定檔，接著由 seed_master_data 寫入它的主檔。
    - 沒有記錄、已有資料：v5.1.0 以前建立的資料庫都是 LEGACY_PROFILE 的資料。目前也是 LEGACY_PROFILE 就記錄下來；
      其他設定檔拒絕（沒有日報時可用 flask profile adopt 以新設定檔的主檔重建）。
    回傳做了哪些事的說明清單。"""
    from .. import profile
    from ..models import Report

    P = profile.current()
    bound = profile.db_profile_id()
    if bound is not None:
        if bound != P.id:
            raise profile.ProfileMismatch(profile.mismatch_message(bound, P.id))
        return []
    has_data = any(m.query.first() is not None for m in (Report, ChecklistItem, ScreenshotSection))
    if has_data and P.id != profile.LEGACY_PROFILE:
        raise profile.ProfileMismatch(profile.legacy_message(P.id))
    res = db.session.execute(
        text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, :v, now()) ON CONFLICT (key) DO NOTHING"),
        {"k": profile.BINDING_KEY, "v": json.dumps(P.id)})
    if not res.rowcount:  # 另一個程序剛寫入（advisory lock 之外的呼叫）：再確認一次
        bound = profile.db_profile_id()
        if bound != P.id:
            raise profile.ProfileMismatch(profile.mismatch_message(bound, P.id))
        return []
    return [f"記錄文件格式設定檔 {P.id}"]


def ensure_install_id():
    """本系統實例的識別碼（備份檔記錄，還原時確認是同一個專案的備份）。已有就不變。"""
    from ..models import AppSetting

    res = db.session.execute(
        text("INSERT INTO app_setting (key, value, updated_at) VALUES ('install_id', :v, now()) "
             "ON CONFLICT (key) DO NOTHING"), {"v": json.dumps(uuid.uuid4().hex)})
    created = bool(res.rowcount)
    if created:
        row = db.session.identity_map.get(db.session.identity_key(AppSetting, "install_id"))
        if row is not None:
            db.session.expire(row)
    return created


def migrate_roles():
    """舊版只有 is_approver：轉成角色（審核者 -> 檔案管理員，其餘 -> 一線使用者）。"""
    from ..models import User

    n = 0
    for u in User.query.filter((User.role.is_(None)) | (User.role == "")).order_by(User.id):
        u.set_role("file_manager" if u.is_approver else "first_line")
        n += 1
    return n


def backfill_not_launched():
    """v4.48.2 以前匯入的 Excel 日報沒有設定「未上線」：備註寫 Not officially launched、而且從來沒有人設定過
    （None）的項目補成未上線。已經有人在填寫頁存過（True / False）的不動。只做一次。"""
    from .. import sysconf
    from ..models import ChecklistResult, note_says_not_launched

    if sysconf.get("migr_not_launched_v1"):
        return 0
    n = 0
    for res in ChecklistResult.query.filter(ChecklistResult.not_launched.is_(None),
                                            ChecklistResult.note.ilike("%launch%")).order_by(ChecklistResult.id):
        if note_says_not_launched(res.note):
            res.not_launched = True
            n += 1
    sysconf.put("migr_not_launched_v1", n or -1)
    return n


def seed_master_data(commit=True):
    """寫入目前設定檔的主檔：資料表已有資料就略過（可重複執行）。順序與 v5.0.0 相同（檢查項目依種子檔順序、章節依序編號）。"""
    from .. import profile

    P = profile.current()
    done = []
    if not ChecklistItem.query.first():
        rows = P.seed.checklist_rows
        for r in rows:
            db.session.add(
                ChecklistItem(
                    sheet=r["sheet"],
                    order=r["order"],
                    category=r["category"],
                    no=r["no"],
                    device_type=r["device_type"],
                    group_item=r["group_item"],
                    device_name=r["device_name"],
                    item_no=r["item_no"],
                    location=r["location"],
                    status_type=r["status_type"],
                    description=r["description"],
                )
            )
        done.append(f"檢查項目 {len(rows)} 項")
    if not ScreenshotSection.query.first():
        sections = P.seed.sections
        for i, (code, title) in enumerate(sections, 1):
            db.session.add(ScreenshotSection(code=code, title=title, order=i))
        done.append(f"截圖章節 {len(sections)} 個")
    if commit:
        db.session.commit()
    return done
