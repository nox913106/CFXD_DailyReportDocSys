"""角色權限與代理（代簽）判斷。所有畫面與路由都透過這裡決定能做什麼。

角色：
  系統管理員 admin         所有動作（本機帳號，平時不使用）
  檔案管理員 file_manager  指派、審核、退件、送審、新增、編輯、刪除
  二線管理員 second_line   送審、新增、編輯；經檔案管理員授權後可「代」審核 / 指派 / 退件 / 刪除 / 覆寫文件編號
  一線使用者 first_line    送審、新增、編輯
  檢視者     viewer        只能下載已結案日報的正式 PDF

流程：草稿 → 送審 → 核准（待結案，線上預覽確認排版）→ 結案（鎖檔，1 分鐘後產生正式 PDF、上傳 SharePoint、寄出日報 Mail）。
二線以上可以結案、在結案前退回修正、在發送失敗時重試；結案後只有檔案管理員能取消結案：
發送開始前（鎖檔的 1 分鐘內），或發送中止而且還沒上傳 SharePoint、還沒寄出時。

代理（二線代檔案管理員）或系統管理員代為核准時，文件上的 Approval / Document Approved 一律顯示檔案管理員本人。
"""

from dataclasses import dataclass
from datetime import date

from . import db
from .models import REVIEWER_ROLES, ApprovalDelegation, Report, User


@dataclass
class Decision:
    allowed: bool
    principal: User | None = None  # 代理時：被代理的檔案管理員
    reason: str = ""

    def __bool__(self):
        return self.allowed


DENY = Decision(False, None, "您沒有權限執行此動作。")


def approvers():
    """可被指定為核准人的帳號（檔案管理員）。"""
    return User.query.filter_by(role="file_manager").order_by(User.display_name.asc().nulls_first(), User.username).all()


def active_principals(user, day=None):
    """二線管理員目前可代理的檔案管理員 id。"""
    if user.role != "second_line":
        return set()
    day = day or date.today()
    rows = ApprovalDelegation.query.filter_by(delegate_id=user.id, revoked_at=None).all()
    return {d.principal_id for d in rows if d.active_on(day) and d.principal and d.principal.role == "file_manager"}


def _principal_for(user, report, assigned_only):
    """二線管理員代理時要代表哪位檔案管理員；沒有適用的授權回傳 None。"""
    principals = active_principals(user)
    if not principals:
        return None
    if report.approver_id in principals:
        return report.approver
    if report.approver_id is None or not assigned_only:
        return db.session.get(User, sorted(principals)[0])
    return None


def _document_signer(user, report):
    """非檔案管理員代為操作時，文件 Approval 欄要顯示的檔案管理員；決定不了回傳 None。"""
    if report.approver and report.approver.role == "file_manager":
        return report.approver
    principals = active_principals(user)
    if principals:
        return db.session.get(User, sorted(principals)[0])
    only = approvers()
    return only[0] if len(only) == 1 else None


def _manager_action(user, report, assigned_only, what):
    """檔案管理員類動作（審核 / 退件 / 指派 / 刪除 / 覆寫文件編號）。
    assigned_only=True：指定了核准人時，只有該核准人或其代理人可以做（審核、退件）。"""
    if user.is_admin:
        # 系統管理員可做任何事，但文件上的簽核者一定是檔案管理員：
        # 指定的核准人 → （本人是檔案管理員時）本人 → 授權代理的檔案管理員 → 唯一的檔案管理員；都沒有時要先指定核准人
        if user.role == "file_manager":
            return Decision(True, report.approver if report.approver_id not in (None, user.id) else None)
        principal = _document_signer(user, report)
        if principal is None and assigned_only:
            return Decision(False, None, "文件上的核准人必須是檔案管理員：請先在「指派」選定核准人。")
        return Decision(True, principal)
    if user.role == "file_manager":
        if assigned_only and report.approver_id not in (None, user.id):
            name = report.approver_name or report.approver.name
            return Decision(False, None, f"此日報指定由 {name} {what}。")
        return Decision(True, None)
    if user.role == "second_line":
        principal = _principal_for(user, report, assigned_only)
        if principal:
            return Decision(True, principal)
        return Decision(False, None, "需要檔案管理員授權代理才能執行此動作。")
    return DENY


# ---------------------------------------------------------------- 各動作


def _reviewer(user):
    """二線以上（二線、檔案管理員）或系統管理員。"""
    return user.is_admin or user.role in REVIEWER_ROLES


def can_create(user):
    return Decision(user.is_admin or user.role in ("admin", "file_manager", "second_line", "first_line"))


def can_edit(user, report):
    if not report.editable:
        return Decision(False, None, f"此日報目前為「{report.status_label}」，不能修改。")
    return can_create(user)


def can_delete(user, report):
    """刪除（釋放文件編號）：系統管理員、檔案管理員；二線管理員需經檔案管理員授權代理。
    已結案的正式文件（含 Excel 匯入）只有檔案管理員以上能刪除，刪除時要再輸入本人帳號密碼，
    而且發送 / 正式 PDF 不能正在進行。"""
    if report.status == "closed":
        if not can_delete_official(user):
            return Decision(False, None, "已結案的正式文件只有檔案管理員、系統管理員可以刪除。")
        d = report.delivery
        if d and d.state == "running":
            return Decision(False, None, "正式 PDF / 發送正在進行，完成或中止後才能刪除。")
        if d and d.state in ("scheduled", "queued") and not report.imported:
            return Decision(False, None, "結案鎖檔中或發送排隊中，發送完成或中止後才能刪除（鎖檔期間可「取消結案」）。")
        return Decision(True, None, "")
    return _manager_action(user, report, False, "刪除")


def can_delete_official(user):
    """刪除已結案的正式文件：檔案管理員以上（含系統管理員）。"""
    return bool(user.is_admin or user.role in ("admin", "file_manager"))


def can_submit(user, report):
    if not report.editable:
        return Decision(False, None, "此日報目前不能送審。")
    # 送審不涉及核准權限，所有可編輯日報的角色都可以送審；送審者不能核准自己送審的日報（見 can_review）
    return Decision(user.is_admin or user.role in ("admin", "file_manager", "second_line", "first_line"))


def can_backfill_ai(user, report):
    """補產生 Excel 匯入日報的 AI 分析：檔案管理員以上（每次會呼叫 AI，雲端服務會計費）。"""
    if not (user.is_admin or user.role == "file_manager"):
        return Decision(False, None, "只有檔案管理員、系統管理員可以補產生匯入日報的 AI 分析。")
    if not (report.imported and report.status == "closed"):
        return Decision(False, None, "只有 Excel 匯入的過去日報需要補產生；系統建立的日報在送審時產生。")
    return Decision(True, None, "")


def can_withdraw(user, report):
    """收回送審：核准前，撰寫人或送審人自己收回成草稿修改，不用等審核者退回。系統管理員、檔案管理員也可以代為收回。"""
    if report.status != "submitted":
        return Decision(False, None, "只有待審核的日報可以收回；已核准的日報請審核者「退回修正」。")
    if user.is_admin or user.role == "file_manager":
        return Decision(True, None, "")
    if not can_create(user):
        return Decision(False, None, "沒有撰寫日報的權限。")
    if user.id in (report.author_id, report.submitted_by_id):
        return Decision(True, None, "")
    return Decision(False, None, "只有撰寫人或送審人可以收回送審。")


def can_review(user, report):
    """核准 / 退件。"""
    if report.status != "submitted":
        return Decision(False, None, "此日報不是待審核狀態。")
    # 職責分離：撰寫人、送審人不能審核自己的日報；系統管理員擁有所有權限，不受此限制
    if report.author_id == user.id and not user.is_admin:
        return Decision(False, None, "不能審核自己撰寫的日報。")
    if report.submitted_by_id == user.id and not user.is_admin:
        return Decision(False, None, "不能審核自己送審的日報。")
    return _manager_action(user, report, True, "核准")


def can_assign(user, report):
    """指派撰寫人與核准人（草稿 / 退回時）。"""
    if not report.editable:
        return Decision(False, None, "只能在草稿或退回狀態指派。")
    return _manager_action(user, report, False, "指派")


def can_override_doc_no(user, report):
    """Document No. / Contractor Doc No. 覆寫：系統管理員、檔案管理員；二線管理員需經檔案管理員授權代理。草稿或退回時。"""
    if not report.editable:
        return Decision(False, None, "只能在草稿或退回狀態變更文件編號。")
    return _manager_action(user, report, False, "變更文件編號")


def can_close(user, report):
    """結案：核准後、線上確認排版沒有問題，二線以上執行。"""
    if report.status != "approved":
        return Decision(False, None, "只有已核准的日報可以結案。")
    return Decision(_reviewer(user), None, "只有二線管理員以上可以結案。")


def can_return(user, report):
    """結案前發現內容或排版有問題：退回給撰寫人修正，修正後重新送審。"""
    if report.status != "approved":
        return Decision(False, None, "只有已核准、尚未結案的日報可以退回修正。")
    return Decision(_reviewer(user), None, "只有二線管理員以上可以退回修正。")


def can_cancel_close(user, report):
    """結案後只有檔案管理員能變動，而且只能在發送開始前（鎖檔的 1 分鐘內）取消。"""
    d = report.delivery
    if report.status != "closed" or not d:
        return Decision(False, None, "此日報尚未結案。")
    if report.imported:
        return Decision(False, None, "Excel 匯入的日報不能取消結案。")
    if d.state == "error":
        steps = d.step_map()
        if any(steps[k]["status"] == "done" for k in ("upload", "link", "mail")):
            return Decision(False, None, "已經上傳 SharePoint 或寄出，不能取消結案。")
    elif d.state != "scheduled":
        return Decision(False, None, "發送流程已經開始，不能取消結案。")
    return Decision(user.is_admin or user.role in ("admin", "file_manager"), None, "結案後只有檔案管理員可以取消。")


def can_retry_delivery(user, report):
    d = report.delivery
    if report.status != "closed" or not d or d.state != "error":
        return Decision(False, None, "發送流程沒有中止，不需要重試。")
    return Decision(_reviewer(user), None, "只有二線管理員以上可以重試。")


def can_manage_delegations(user):
    return user.is_admin or user.role == "file_manager"


def can_manage_users(user):
    """調整角色、指派系統管理員、本機帳號：只有系統管理員。"""
    return user.is_admin


def can_manage_settings(user):
    """後端系統設定：只有系統管理員。"""
    return user.is_admin


# ---------------------------------------------------------------- 清單


def pending_for(user):
    """待 user 審核的日報。"""
    if not _reviewer(user):
        return []
    return [r for r in Report.query.filter_by(status="submitted").order_by(Report.report_date)
            if can_review(user, r)]


def review_role(user, report):
    """相容舊介面：(可否審核, 代簽的核准人, 原因)。"""
    d = can_review(user, report)
    return d.allowed, d.principal, d.reason


# ---------------------------------------------------------------- 權限表（帳號管理頁顯示；tests 逐項比對實際判斷）

MATRIX_ROLES = (("sysadmin", "系統管理員"), ("file_manager", "檔案管理員"), ("second_line", "二線管理員"),
                ("first_line", "一線使用者"), ("viewer", "檢視者"), ("guest", "訪客"))
# y = 可以（✔）；n = 不可以（✘）；d = 經檔案管理員授權代理時可以（✔*）
PERMISSION_MATRIX = (
    ("日報", (
        ("新增、編輯（草稿 / 退回）、送審", "yyyynn"),
        ("收回自己撰寫或送審的日報（核准前，回到草稿修改後再送審）", "yyyynn"),
        ("截圖上傳（含批次上傳）", "yyyynn"),
        ("線上預覽 PDF", "yyyynn"),
        ("指派撰寫人、核准人", "yydnnn"),
        ("覆寫文件編號", "yydnnn"),
        ("審核：核准 / 退回", "yydnnn"),
        ("審核自己撰寫或送審的日報", "ynnnnn"),
        ("結案、結案前退回修正", "yyynnn"),
        ("取消結案（發送開始前，或發送中止且尚未上傳、寄出）", "yynnnn"),
        ("發送中止時重試", "yyynnn"),
        ("刪除日報（未結案；刪除後文件編號可再使用）", "yydnnn"),
        ("刪除已結案的正式文件（可複選；需再輸入本人帳號密碼）", "yynnnn"),
        ("授權二線管理員代理", "yynnnn"),
        ("下載已結案的正式 PDF", "yyyyyn"),
        ("調閱已結案日報的原始圖檔（截圖、照片原檔，可整份打包下載）", "yyyyyn"),
        ("補產生 Excel 匯入日報的 AI 分析", "yynnnn"),
    )),
    ("系統", (
        ("調整角色、指派系統管理員", "ynnnnn"),
        ("本機緊急帳號（新增、改密碼、停用）", "ynnnnn"),
        ("系統設定（AD、備份還原、健康檢查、PDF 範本、HTTPS、發送與通知、AI）", "ynnnnn"),
        ("稽核紀錄", "ynnnnn"),
    )),
)
MATRIX_NOTES = (
    "系統管理員：本機緊急帳號，或在「帳號管理」被指派的檔案管理員 / 二線管理員。擁有所有權限，不受職責分離限制。",
    "✔* = 經檔案管理員授權代理時可以（右上角「代理設定」），文件上仍顯示核准人本人。",
    "檔案管理員、二線管理員不能審核自己撰寫或送審的日報（職責分離）。",
    "只有系統管理員能調整角色與後端系統設定。已結案的日報任何人都不能修改；檔案管理員以上可以刪除，但要再輸入本人的帳號密碼確認。",
    "訪客：AD 帳號首次登入的預設角色，只能看歡迎頁（請系統管理員開通），所有內容與操作都禁止。",
)

# 改用平台入口登入的專案：角色、系統管理員、緊急帳號、AD 與登入設定都在入口由平台管理員管理，專案的系統管理員不能做。
# 「日報」各列與本機登入時相同；「系統」各列與附註改寫。專案的「專案成員」頁與入口顯示的權限說明都用這一份。
PORTAL_SYSTEM_ROWS = (
    ("調整角色、指派系統管理員（在入口由平台管理員設定）", "nnnnnn"),
    ("緊急帳號、AD 驗證與登入安全（在入口由平台管理員設定）", "nnnnnn"),
    ("系統設定（備份還原、健康檢查、PDF 範本、發送與通知、AI；HTTPS 憑證只能查看）", "ynnnnn"),
    ("稽核紀錄、強制登出本專案的工作階段", "ynnnnn"),
)
PORTAL_PERMISSION_MATRIX = tuple((g, PORTAL_SYSTEM_ROWS if g == "系統" else rows) for g, rows in PERMISSION_MATRIX)
PORTAL_MATRIX_NOTES = (
    "系統管理員：平台管理員在入口「帳號管理」指派的檔案管理員 / 二線管理員，以及平台緊急帳號。擁有本專案的所有權限，不受職責分離限制。",
    MATRIX_NOTES[1],
    MATRIX_NOTES[2],
    "角色、系統管理員、緊急帳號、AD 驗證與登入安全由平台管理員在入口管理，本專案的系統管理員不能變更。"
    "已結案的日報任何人都不能修改；檔案管理員以上可以刪除，但要再輸入本人的帳號密碼確認（由入口驗證）。",
    "訪客：在入口沒有本專案權限的帳號，不能進入本專案，也不會出現在核准人、撰寫人等清單（請平台管理員在入口授權）。",
)

