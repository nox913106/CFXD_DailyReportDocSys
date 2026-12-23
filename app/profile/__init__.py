"""文件格式設定檔（profile）：每個專案的日報格式（文件編號、工作表、封面文字、檢查規則、主檔種子）。

- 每個程序只載入一個設定檔，在 create_app 中選定（DR_PROFILE / DR_PROFILE_DIR），之後不能更換；
  內容是凍結的 dataclass，存在 app.extensions["profile"]。
- 內建設定檔在 app/profile/builtin/<id>/；客戶自有（不公開）的設定檔放在主機的 /etc/rallydrs/<專案>/profile/。
- app/profile/partial/<id>/ 是只有格式的部分設定檔（沒有檢查清單），由 scripts/partial-profile.sh 和 CheckList 範本組合後放到主機。
- 設定檔只有資料（TOML 與 JSON），不載入或執行任何程式碼。
- 資料庫以 app_setting 的 profile_id 綁定設定檔，不符時拒絕啟動（見 check_binding）。

用法：
    from app import profile
    P = profile.current()
"""

import json
import logging
import os

from .loader import BUILTIN_DIR, ProfileError, builtin_ids, load_builtin, load_dir, profile_sha256
from .schema import ID_RE, SUPPORTED_FORMAT, DocNumber, Profile, Sheet

__all__ = ["BUILTIN_DIR", "BINDING_KEY", "ID_RE", "LEGACY_PROFILE", "SUPPORTED_FORMAT", "DocNumber", "Profile",
           "ProfileError", "ProfileMismatch", "Sheet", "attach", "builtin_ids", "check_binding", "current",
           "db_profile_id", "init_app", "load_builtin", "load_dir", "profile_sha256", "select"]

LEGACY_PROFILE = "cfxd"  # v5.1.0 以前建立的資料庫一律是這個格式的資料
BINDING_KEY = "profile_id"
log = logging.getLogger("app.profile")


class ProfileMismatch(RuntimeError):
    """資料庫與載入的設定檔不是同一個專案。"""


def current():
    """目前 app 的設定檔；不在 app context 中時 RuntimeError。"""
    from flask import current_app, has_app_context

    prof = current_app.extensions.get("profile") if has_app_context() else None
    if prof is None:
        raise RuntimeError("沒有載入文件格式設定檔")
    return prof


def select(config, project, lenient):
    """依 §4 的規則選出並載入設定檔。lenient：開發模式或測試（允許預設 cfxd、不檢查目錄權限）。"""
    config = config or {}
    testing = bool(config.get("TESTING"))
    obj = config.get("DR_PROFILE_OBJ")
    if obj is not None:
        if not testing:
            raise RuntimeError("DR_PROFILE_OBJ 只能在測試中使用")
        if not isinstance(obj, Profile):
            raise RuntimeError("DR_PROFILE_OBJ 必須是 Profile")
        _check_models(obj)
        return obj
    pid = (os.environ.get("DR_PROFILE") or "").strip()
    pdir = (os.environ.get("DR_PROFILE_DIR") or "").strip()
    if not pid:
        if pdir:
            raise RuntimeError("設定了 DR_PROFILE_DIR 但沒有設定 DR_PROFILE（設定檔代號，須與 profile.toml 的 id 相同）")
        if project in builtin_ids():
            pid = project
        elif lenient:
            log.warning("沒有設定 DR_PROFILE，開發 / 測試模式使用內建設定檔 %s", LEGACY_PROFILE)
            pid = LEGACY_PROFILE
        else:
            raise RuntimeError("沒有設定 DR_PROFILE（文件格式設定檔，例如 cfxd）：請用 sudo rallydrs --project <專案> "
                               "install --profile <設定檔> 指定，或在 app.env 設定後重新啟動")
    if not ID_RE.match(pid):
        raise RuntimeError(f"DR_PROFILE={pid!r} 格式不正確：需 2～32 個字元，小寫英文字母開頭，只能用小寫英數字、_ 與 -")
    if pdir:
        if not os.path.isabs(pdir):
            raise RuntimeError(f"DR_PROFILE_DIR={pdir!r} 必須是絕對路徑")
        prof = load_dir(pdir, expect_id=pid, check_perms=not lenient)
    else:
        prof = load_builtin(pid)
    _check_models(prof)
    return prof


def _check_models(prof):
    from .loader import _errors_message
    from .schema import model_errors

    errors = model_errors(prof)
    if errors:
        raise ProfileError(_errors_message(prof.id, errors), errors)


def attach(app, prof):
    app.extensions["profile"] = prof
    app.config["DR_PROFILE"] = prof.id
    app.config["DR_PROFILE_SHA"] = prof.sha256
    app.jinja_env.globals["PROFILE"] = prof
    return prof


def init_app(app, config=None, lenient=None):
    """選定設定檔並放進 app（app.extensions["profile"]、app.config["DR_PROFILE"/"DR_PROFILE_SHA"]、Jinja 的 PROFILE）。"""
    if lenient is None:
        lenient = os.environ.get("FLASK_DEBUG") == "1" or app.debug or bool((config or {}).get("TESTING"))
    return attach(app, select(config, app.config.get("DR_PROJECT") or "", lenient))


# ---------------------------------------------------------------- 資料庫綁定


def db_profile_id():
    """資料庫記錄的設定檔代號；沒有記錄時為 None。"""
    from sqlalchemy import text

    from .. import db

    raw = db.session.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": BINDING_KEY}).scalar()
    return None if raw is None else json.loads(raw)


def mismatch_message(bound, pid):
    return f"資料庫屬於文件格式設定檔「{bound}」，目前載入的是「{pid}」：請確認 DR_PROFILE 與資料庫是同一個專案"


def legacy_message(pid):
    from flask import current_app

    project = current_app.config.get("DR_PROJECT") or "<專案>"
    return (f"此資料庫在 v5.1.0 之前建立，已有 {LEGACY_PROFILE.upper()} 的檢查項目與截圖章節。"
            f"若還沒有任何日報，請執行 sudo rallydrs --project {project} profile adopt 以「{pid}」的主檔重建；"
            "已有日報時不能更換文件格式設定檔")


def check_binding(write=False):
    """資料庫與設定檔是否相符；不符時 ProfileMismatch。write=False 只讀（啟動檢查、主機比對工具）；
    write=True 由 flask seed 執行（見 seed.ensure_profile_binding），回傳做了哪些事的說明清單。"""
    if write:
        from ..seed import ensure_profile_binding

        return ensure_profile_binding()
    from ..models import ChecklistItem

    P = current()
    bound = db_profile_id()
    if bound is not None:
        if bound != P.id:
            raise ProfileMismatch(mismatch_message(bound, P.id))
        return []
    if P.id == LEGACY_PROFILE or ChecklistItem.query.first() is None:
        return []
    raise ProfileMismatch(legacy_message(P.id))
