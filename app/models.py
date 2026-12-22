from datetime import datetime

from flask_login import UserMixin

from . import db, login_manager

# 必填欄位的資料庫端預設值（原生 SQL 寫入、SQLite 轉入時用）；時間一律是不含時區的本地時間，與 datetime.now() 相同
NOW = db.text("LOCALTIMESTAMP")


def _report_default(name):
    """Report 欄位的 Python 端預設值，取自文件格式設定檔 report.<name>（新增時才呼叫；沒有 server_default，不需遷移）。"""

    def default():
        from .profile import current

        return getattr(current().report, name)

    default.__name__ = f"default_{name}"
    return default


ROLE_LABELS = {
    "admin": "系統管理員（本機緊急帳號）",
    "file_manager": "檔案管理員",
    "second_line": "二線管理員",
    "first_line": "一線使用者",
    "viewer": "檢視者（只能下載已結案 PDF）",
    "guest": "訪客（尚未開通）",
    "member": "平台帳號",  # 只用於平台入口（DR_KIND=portal）的 AD 帳號；專案不能指派
}
ASSIGNABLE_ROLES = ("file_manager", "second_line", "first_line", "viewer", "guest")  # 本機緊急帳號只能用指令建立
REVIEWER_ROLES = ("admin", "file_manager", "second_line")  # 二線以上：結案、退回修正、重試發送
ADMIN_ELIGIBLE_ROLES = ("file_manager", "second_line")  # 可被指派為系統管理員的角色；一線使用者強制排除


class User(UserMixin, db.Model):
    """AD 帳號首次登入時建立（預設一線使用者），角色由系統管理員在「帳號管理」調整。

    系統管理員有兩種：
    - 指派：檔案管理員或二線管理員被勾選 sys_admin（一線使用者強制排除）。AD 帳號也可以。
    - 本機緊急帳號（role=admin）：密碼雜湊存在 password_hash，不經 AD，AD 無法驗證時仍可登入。
    """

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(128), unique=True, nullable=False)
    display_name = db.Column(db.String(256))
    email = db.Column(db.String(256))
    is_approver = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)  # 舊欄位，與 role 同步
    role = db.Column(db.String(16), default="first_line")
    password_hash = db.Column(db.String(256))  # 僅本機帳號（系統管理員緊急帳號）
    sys_admin = db.Column(db.Boolean, default=False)  # 指派的系統管理員權限（只對檔案 / 二線管理員有效）
    created_at = db.Column(db.DateTime, default=datetime.now)
    last_login = db.Column(db.DateTime)
    # v5.2.0 平台入口
    portal_uid = db.Column(db.Integer, unique=True)  # 專案：入口的帳號 id（票的 sub）；先以帳號名稱綁定一次，之後以此為準
    kind = db.Column(db.String(8))  # 入口：ad / local（空白 = 依 password_hash 判斷）
    disabled_at = db.Column(db.DateTime)  # 入口：AD 帳號在入口被停用的時間
    synced_at = db.Column(db.DateTime)  # 專案：最後一次由入口名單或票更新的時間
    # v5.5.0 平台入口：個別指定的平台管理員（AD 帳號）。由平台管理員在帳號管理或主機指令設定，
    # AD 登入時的平台管理員群組判斷（sys_admin）永遠不會清除它；專案一律是 false
    platform_admin = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)
    # v5.9.0 教學影片：使用者關閉「第一次使用？先看教學影片」提示（或打開教學頁）的時間；之後新上傳的影片會再提示
    tutorial_seen_at = db.Column(db.DateTime)

    @property
    def name(self):
        return self.display_name or self.username

    @property
    def role_label(self):
        return ROLE_LABELS.get(self.role, self.role)

    def set_role(self, role):
        self.role = role
        self.is_approver = role in ("file_manager", "admin")
        if role not in ADMIN_ELIGIBLE_ROLES:
            self.sys_admin = False  # 改成一線使用者：系統管理員權限一併移除

    @property
    def is_local_admin(self):
        return self.role == "admin"

    @property
    def is_admin(self):
        """系統管理員：本機緊急帳號，或被指派的檔案 / 二線管理員（一線使用者即使旗標殘留也無效）。
        平台入口（DR_KIND=portal）：平台緊急帳號（role=admin）、平台管理員群組成員（sys_admin）或個別指定的平台管理員
        （platform_admin），而且沒有被停用（含改名為「原名#停用<id>」的資料列）。"""
        from .naming import is_portal

        if is_portal():
            return ((self.role == "admin" or bool(self.sys_admin) or bool(self.platform_admin))
                    and self.disabled_at is None and "#" not in (self.username or ""))
        return self.role == "admin" or bool(self.sys_admin and self.role in ADMIN_ELIGIBLE_ROLES)

    @property
    def is_file_manager(self):
        return self.role == "file_manager"

    @property
    def is_second_line(self):
        return self.role == "second_line"


FRONT_ONLY = "front_only"  # session 旗標：從前台 /login 登入（管理員帳號也只有一線使用者權限）


def _apply_front_downgrade(user):
    """只改這次請求載入的物件，不寫回資料庫（set_committed_value 不留下變更紀錄，commit 時不會存）。"""
    from sqlalchemy.orm.attributes import set_committed_value

    set_committed_value(user, "role", "first_line")
    set_committed_value(user, "sys_admin", False)
    set_committed_value(user, "platform_admin", False)


@login_manager.user_loader
def load_user(user_id):
    """前台登入的管理員帳號（二線、檔案管理員、被指派的系統管理員）這次登入期間一律當成一線使用者。
    真正的角色留在 g.front_real_role，供頁面提醒。"""
    from flask import g, has_request_context, session

    if has_request_context():
        from .security import session_valid

        if not session_valid(int(user_id)):  # 登出、逾時、被撤銷：舊 cookie 一律無效
            return None
    user = db.session.get(User, int(user_id))
    if user is not None and has_request_context() and session.get(FRONT_ONLY):
        if user.role in ("file_manager", "second_line") or user.is_admin:
            g.front_real_role = user.role_label + ("・系統管理員" if user.is_admin and user.role != "admin" else "")
            g.front_user_id = user.id
            _apply_front_downgrade(user)
    return user


@db.event.listens_for(User, "refresh")
def _keep_front_downgrade(user, context, attrs):
    """commit 後物件會過期重新載入：同一次請求內維持降級，不會半途恢復管理員權限。"""
    from flask import g, has_request_context

    if has_request_context() and getattr(g, "front_user_id", None) == user.id:
        _apply_front_downgrade(user)


# ---------- 主檔（由 app/seed 匯入） ----------


class ChecklistItem(db.Model):
    """CheckList（每日巡檢檢查表）的一個檢查項目。"""

    id = db.Column(db.Integer, primary_key=True)
    sheet = db.Column(db.String(16), nullable=False, index=True)  # 文件格式設定檔的工作表代號（sheets[].key）
    order = db.Column(db.Integer, nullable=False)
    category = db.Column(db.String(128), default="")  # 圓餅圖統計分類（如 CCTV、UTM）
    no = db.Column(db.String(16), default="")
    device_type = db.Column(db.String(128), default="")
    group_item = db.Column(db.String(16), default="")
    device_name = db.Column(db.String(128), default="")
    item_no = db.Column(db.String(16), nullable=False)
    location = db.Column(db.String(32), default="")
    status_type = db.Column(db.String(128), default="")
    description = db.Column(db.Text, default="")
    active = db.Column(db.Boolean, default=True, server_default=db.true(), nullable=False)  # False = 已刪除（舊日報仍保留結果）
    updated_at = db.Column(db.DateTime)  # 「檢查項目」頁最後修改時間

    __table_args__ = (db.UniqueConstraint("sheet", "item_no"),)


class ScreenshotSection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(8), unique=True, nullable=False)  # 例：4.1
    title = db.Column(db.String(128), nullable=False)
    order = db.Column(db.Integer, nullable=False)

    @property
    def level(self):
        return self.code.count(".") + 1


# ---------- 日報 ----------

STATUS_LABELS = {
    "draft": "草稿",
    "submitted": "待審核",
    "approved": "已核准（待結案）",
    "closed": "已結案",
    "rejected": "退回",
    "voided": "作廢",
}
OFFICIAL_STATUSES = ("approved", "closed")  # 正式日報：跨日比對基準、新日報複製來源

RESULT_LABELS = {"N": "Normal", "W": "Warning", "F": "Failed"}


class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_date = db.Column(db.Date, unique=True, nullable=False)
    doc_no = db.Column(db.String(64), nullable=False)
    contractor_doc_no = db.Column(db.String(64), nullable=False)
    revision = db.Column(db.Integer, default=0, server_default="0", nullable=False)
    issue_purpose = db.Column(db.String(64), default=_report_default("default_issue_purpose"))
    inspection_time = db.Column(db.String(16), default=_report_default("default_inspection_time"))

    author_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    author = db.relationship("User", foreign_keys=[author_id])
    # 指定核准人（文件上的簽核者）。approver_name 是文件顯示的名字，代簽時仍顯示核准人本人
    approver_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    approver = db.relationship("User", foreign_keys=[approver_id])
    approver_name = db.Column(db.String(128), default="")  # 封面 Approval / Document Approved 欄

    status = db.Column(db.String(16), default="draft", server_default="draft", nullable=False, index=True)
    submitted_at = db.Column(db.DateTime)
    submitted_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    submitted_by = db.relationship("User", foreign_keys=[submitted_by_id])
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    reviewed_at = db.Column(db.DateTime)
    review_comment = db.Column(db.Text, default="")
    # 作廢：保留日期與文件編號（流水號不會被後續日報沖掉），內容唯讀
    void_reason = db.Column(db.Text)
    voided_at = db.Column(db.DateTime)
    voided_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    voided_by = db.relationship("User", foreign_keys=[voided_by_id])
    # 一線使用者的作廢申請，待檔案管理員（或其代理二線）核定
    void_request_reason = db.Column(db.Text)
    void_requested_at = db.Column(db.DateTime)
    void_requested_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    void_requested_by = db.relationship("User", foreign_keys=[void_requested_by_id])
    # 代簽時記錄被代簽的核准人（reviewed_by 為實際操作者）；本人簽核時為空
    reviewed_on_behalf_of_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    reviewed_on_behalf_of = db.relationship("User", foreign_keys=[reviewed_on_behalf_of_id])

    # 2 Inspection Record / Shift Record
    inspection_summary = db.Column(db.Text, default=_report_default("default_inspection_summary"))
    first_line_officer = db.Column(db.String(128), default="")
    second_line_support = db.Column(db.String(256), default="")

    # 3 On-site Record / System Update Record
    onsite_summary = db.Column(db.Text, default=_report_default("default_onsite_summary"))

    # 4 Daily Alarm Inspection
    alarm_new = db.Column(db.Integer, default=0)
    alarm_known = db.Column(db.Integer, default=0)
    alarm_false = db.Column(db.Integer, default=0)

    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])

    issues = db.relationship("IssueRecord", cascade="all, delete-orphan", order_by="IssueRecord.id")
    onsite_records = db.relationship("OnsiteRecord", cascade="all, delete-orphan", order_by="OnsiteRecord.id")
    system_updates = db.relationship(
        "SystemUpdateRecord", cascade="all, delete-orphan", order_by="SystemUpdateRecord.id"
    )
    true_alarms = db.relationship("TrueAlarmRecord", cascade="all, delete-orphan", order_by="TrueAlarmRecord.id")
    alarm_rows = db.relationship("AlarmSummaryRow", cascade="all, delete-orphan",
                                 order_by="(AlarmSummaryRow.order, AlarmSummaryRow.id)")  # 同順序時依建立先後（PostgreSQL 不保證）
    results = db.relationship("ChecklistResult", cascade="all, delete-orphan", lazy="dynamic")
    images = db.relationship("ReportImage", cascade="all, delete-orphan", order_by="(ReportImage.order, ReportImage.id)")
    review_logs = db.relationship("ReviewLog", cascade="all, delete-orphan", order_by="ReviewLog.id")
    delivery = db.relationship("Delivery", uselist=False, cascade="all, delete-orphan", back_populates="report")
    # 從過去的 CheckList Excel 匯入的已結案日報：JSON {file, sha256, author, warnings, at, by}
    import_meta = db.Column(db.Text)
    screenshot_summary = db.Column(db.JSON)  # 截圖報告的 Summary（app/summary.py）；沒有這一節的格式為 NULL

    @property
    def imported(self):
        return bool(self.import_meta)

    @property
    def import_info(self):
        import json

        try:
            return json.loads(self.import_meta) if self.import_meta else {}
        except ValueError:
            return {}

    @property
    def author_name(self):
        """顯示用撰寫人：Excel 匯入的用 Excel 上的 Recorded By 原文（不一定是系統帳號）。"""
        if self.imported and self.import_info.get("author"):
            return self.import_info["author"]
        return self.author.name if self.author else ""

    @property
    def original_xlsx(self):
        """Excel 匯入時保存的原始檔案（完整路徑）；舊版匯入沒有保存時為 None。"""
        import os

        from flask import current_app

        rel = self.import_info.get("xlsx") if self.imported else None
        path = os.path.join(current_app.instance_path, rel) if rel else None
        return path if path and os.path.isfile(path) else None

    @property
    def status_label(self):
        if self.imported and self.status == "closed":
            return "已結案（Excel 匯入）"
        return STATUS_LABELS.get(self.status, self.status)

    @property
    def editable(self):
        return self.status in ("draft", "rejected")


class IssueRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    received_by = db.Column(db.String(128), default="")
    received_from = db.Column(db.String(128), default="")
    received_time = db.Column(db.String(64), default="")
    report_by = db.Column(db.String(128), default="")
    reporter_phone = db.Column(db.String(64), default="")
    issue_type = db.Column(db.String(128), default="")
    description = db.Column(db.Text, default="")
    status = db.Column(db.String(128), default="")
    further_action = db.Column(db.Text, default="")
    jira = db.Column(db.String(128), default="")


class OnsiteRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    personnel = db.Column(db.String(256), default="")
    recorded_by = db.Column(db.String(128), default="")
    time = db.Column(db.String(64), default="")
    title = db.Column(db.String(256), default="")
    status = db.Column(db.String(128), default="")
    further_action = db.Column(db.Text, default="")
    jira = db.Column(db.String(128), default="")


class SystemUpdateRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    system_name = db.Column(db.String(256), default="")
    update_personnel = db.Column(db.String(256), default="")
    backup_support = db.Column(db.String(256), default="")
    time_period = db.Column(db.String(128), default="")
    risk_info = db.Column(db.Text, default="")
    logbook_updated = db.Column(db.String(32), default="")


class TrueAlarmRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    alarm_item = db.Column(db.String(256), default="")
    start_time = db.Column(db.String(64), default="")
    end_time = db.Column(db.String(64), default="")
    checked_by = db.Column(db.String(128), default="")
    recorded_by = db.Column(db.String(128), default="")
    status = db.Column(db.String(128), default="")
    follow_up = db.Column(db.Text, default="")


class AlarmSummaryRow(db.Model):
    """CheckList 的 Alarm Summary 頁：已知/新增告警清單。"""

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    order = db.Column(db.Integer, default=0)
    category = db.Column(db.String(64), default="")  # 告警分類（文件格式設定檔 sheets[].alarm_category）
    item = db.Column(db.String(32), default="")
    device_name = db.Column(db.String(128), default="")
    description = db.Column(db.Text, default="")
    reason = db.Column(db.Text, default="")
    false_alarm = db.Column(db.String(1), default="N")  # Y / N
    note = db.Column(db.Text, default="")


class ChecklistResult(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("checklist_item.id"), nullable=False)
    item = db.relationship("ChecklistItem")
    result = db.Column(db.String(1))  # N / W / F；None 表示尚未勾選
    note = db.Column(db.Text, default="")
    # 只用於填寫與戰情室（不影響 PDF）：設備尚未正式上線、異常已通報（處理中、待料）
    not_launched = db.Column(db.Boolean)  # 未上線（專用勾選）；None = 從來沒有人設定過
    reported = db.Column(db.Boolean)

    __table_args__ = (db.UniqueConstraint("report_id", "item_id"),)


class ReportImage(db.Model):
    """截圖與照片。kind: screenshot（section_id 指向截圖章節）/ onsite / alarm /
    staged（批次上傳的暫存區：還沒放進報告，section_id 是預定章節，空白 = 待分類）。"""

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    kind = db.Column(db.String(16), nullable=False)
    section_id = db.Column(db.Integer, db.ForeignKey("screenshot_section.id"))
    filename = db.Column(db.String(128), nullable=False)  # 儲存在 instance/uploads/<report_id>/ 下的檔名
    original_name = db.Column(db.String(256), default="")
    order = db.Column(db.Integer, default=0)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.now)
    # 截圖系統時間 OCR（背景服務處理）：pending / running / done / error
    ocr_status = db.Column(db.String(12), index=True)
    ocr_result = db.Column(db.Text)  # JSON：status, dates, time, region, text, ocr
    ocr_error = db.Column(db.Text)
    ocr_started_at = db.Column(db.DateTime)
    ocr_at = db.Column(db.DateTime)
    # 批次上傳：檔案指紋（找重複與沿用舊圖）、來源路徑、章節怎麼決定的、誰放進報告
    sha256 = db.Column(db.String(64), index=True)
    dhash = db.Column(db.String(16))
    source_path = db.Column(db.String(512))
    place_source = db.Column(db.String(12))  # filename / folder / manual / suggest / single（單章節上傳）
    stage_note = db.Column(db.String(256))
    placed_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    placed_at = db.Column(db.DateTime)
    misplaced = db.Column(db.Boolean)  # 審核者標記「放錯章節」，移到正確章節後清除


class TutorialVideo(db.Model):
    """教學影片（v5.9.0）：系統管理員在「系統設定 → 教學影片」上傳，檔案存在 instance/tutorials/（完整備份會包含）。
    每個專案各自上傳自己的影片，專案之間沒有關聯。audience 是逗號分隔的對象代號（見 tutorials.AUDIENCES）。"""

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(128), nullable=False)
    description = db.Column(db.String(512), default="")
    audience = db.Column(db.String(128), nullable=False, default="")
    video_file = db.Column(db.String(64), nullable=False)  # instance/tutorials/ 下的檔名（隨機名稱，不用上傳時的檔名）
    subs_file = db.Column(db.String(64))  # 字幕 WebVTT
    chapters_file = db.Column(db.String(64))  # 章節 WebVTT
    original_name = db.Column(db.String(256), default="")
    size = db.Column(db.BigInteger, default=0)
    sha256 = db.Column(db.String(64))
    duration = db.Column(db.Integer)  # 秒（從 mp4 的 mvhd 讀出；讀不到時空白）
    recorded_version = db.Column(db.String(16), default="")  # 錄製時的系統版本（例如 5.8.1）：版本差太多時健康檢查提醒
    order = db.Column(db.Integer, default=0, nullable=False)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now)


class ApprovalDelegation(db.Model):
    """核准人把簽核權委派給其他帳號（代簽人）。在有效期間內，代簽人可代為核准 / 退回
    指定給該核准人的日報；文件上仍顯示核准人本人的名字，系統另記錄實際操作者。"""

    id = db.Column(db.Integer, primary_key=True)
    principal_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    principal = db.relationship("User", foreign_keys=[principal_id])
    delegate_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    delegate = db.relationship("User", foreign_keys=[delegate_id])
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)  # 空白 = 直到撤銷
    note = db.Column(db.String(256), default="")
    created_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.now)
    revoked_at = db.Column(db.DateTime)

    def active_on(self, day):
        return self.revoked_at is None and self.start_date <= day and (self.end_date is None or day <= self.end_date)

    @property
    def state_label(self):
        from datetime import date

        today = date.today()
        if self.revoked_at:
            return "已撤銷"
        if self.end_date and self.end_date < today:
            return "已到期"
        if self.start_date > today:
            return "尚未生效"
        return "生效中"


REVIEW_ACTION_LABELS = {
    "withdraw": "收回送審",
    "approve": "核准",
    "reject": "退回",
    "assign": "指派",
    "doc_no": "變更文件編號",
    "close": "結案",
    "close_cancel": "取消結案",
    "return": "退回修正",
    "delivery_retry": "重試發送",
    "screenshots": "批次放入截圖",
    "move_image": "截圖換章節",
    "void": "作廢",
    "void_request": "申請作廢",
    "void_request_reject": "駁回作廢申請",
    "import": "匯入歷史日報（Excel）",
}


class ReviewLog(db.Model):
    """審核歷程：核准 / 退回 / 指派 / 作廢 / 作廢申請，含代理資訊。"""

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    action = db.Column(db.String(24), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    actor = db.relationship("User", foreign_keys=[actor_id])
    on_behalf_of_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    on_behalf_of = db.relationship("User", foreign_keys=[on_behalf_of_id])
    comment = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.now)


class LoginFailure(db.Model):
    """登入失敗紀錄（暴力破解防護）：依來源 IP 與帳號計數，所有網頁 worker 共用。只保留一天。"""

    id = db.Column(db.Integer, primary_key=True)
    ip = db.Column(db.String(64), index=True)
    username = db.Column(db.String(64), index=True)
    at = db.Column(db.DateTime, default=datetime.now, index=True)


class UserSession(db.Model):
    """伺服器端登入工作階段：cookie 只存隨機 sid，登出、逾時、角色變更時刪除，偷到的舊 cookie 立即失效。"""

    id = db.Column(db.String(64), primary_key=True)  # 隨機 sid
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    last_seen = db.Column(db.DateTime, default=datetime.now)
    ip = db.Column(db.String(64), default="")
    user_agent = db.Column(db.String(200), default="")
    # v5.2.0 平台入口（入口：psid 是給專案的公開代號，不是 cookie 的 sid；專案：票上的 psid 與期限）
    psid = db.Column(db.String(64), index=True)
    via = db.Column(db.String(8), default="local", server_default="local", nullable=False)  # local / portal / rescue
    backoffice = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)  # 以後台身分進入
    gver = db.Column(db.Integer)  # 專案：票上的權限版本
    idle_s = db.Column(db.Integer)  # 專案：入口的閒置上限（秒）
    abs_until = db.Column(db.DateTime)  # 專案：入口工作階段的最後期限
    grace_s = db.Column(db.Integer)  # 專案：入口無法連線時可繼續使用的秒數
    portal_ok_at = db.Column(db.DateTime)  # 專案：最後一次向入口確認有效的時間


# ---------- v5.2.0 平台入口（入口與專案共用同一個 Alembic 版本鏈；各自只用自己的資料表） ----------


class PortalGrant(db.Model):
    """入口：一個帳號在一個專案的角色與系統管理員權限（沒有這筆 = 沒有進入權限）。"""

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    user = db.relationship("User", foreign_keys=[user_id])
    project = db.Column(db.String(16), nullable=False)
    role = db.Column(db.String(16), nullable=False)
    sys_admin = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)
    gver = db.Column(db.Integer, default=1, server_default="1", nullable=False)  # 權限版本：每次變更 +1
    updated_at = db.Column(db.DateTime, default=datetime.now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))

    __table_args__ = (db.UniqueConstraint("user_id", "project"),)


class PortalProject(db.Model):
    """入口：已登記專案的名單版本與最後連線狀態（專案位址等資料在主機寫入的 projects.d/<p>.json）。"""

    code = db.Column(db.String(16), primary_key=True)
    rev = db.Column(db.Integer, default=1, server_default="1", nullable=False)  # 成員名單版本
    last_check_at = db.Column(db.DateTime)
    last_hello_at = db.Column(db.DateTime)
    last_protocols = db.Column(db.String(32))


class TicketIssue(db.Model):
    """入口：發出的進入票紀錄（與專案端接受紀錄比對用）；票本身不保存。"""

    jti = db.Column(db.String(43), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    project = db.Column(db.String(16), index=True)
    psid = db.Column(db.String(64), index=True)
    role = db.Column(db.String(16))
    sys_admin = db.Column(db.Boolean)
    bo = db.Column(db.Boolean)
    issued_at = db.Column(db.DateTime, default=datetime.now, index=True)
    ip = db.Column(db.String(64))


class EntryTicket(db.Model):
    """專案：用過的進入票（每張只能用一次）；維護服務清除過期一天以上的。"""

    jti = db.Column(db.String(43), primary_key=True)
    exp = db.Column(db.DateTime, nullable=False, index=True)


class RescueToken(db.Model):
    """救援連結（主機產生、一次性）：只存 SHA-256。"""

    token_hash = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    backoffice = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)
    minutes = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.now)
    expires_at = db.Column(db.DateTime)
    used_at = db.Column(db.DateTime)
    issued_by = db.Column(db.String(64))


class GateHit(db.Model):
    """直接訪問的記錄節流（app/access_gate.py）：同一來源（IPv4 位址；IPv6 的 /64）、同一種紀錄每 10 分鐘只寫一筆稽核，
    其餘次數累計在 suppressed、不同的路徑記在 sample，維護服務在視窗結束後補一筆「合併記錄」。ip="*" 是超過每分鐘
    上限的總計（sample 是部分來源與路徑）。action="entry_ok" 是「這個來源 30 天內曾正常進入」（不是稽核紀錄，
    用來區分重送登入標記的來源）。專案與入口的資料庫都有（入口記錄未知子網域）。"""

    id = db.Column(db.Integer, primary_key=True)
    ip = db.Column(db.String(64), nullable=False)
    action = db.Column(db.String(24), nullable=False)
    window_start = db.Column(db.DateTime, nullable=False)
    last_at = db.Column(db.DateTime, nullable=False)
    suppressed = db.Column(db.Integer, default=0, server_default="0", nullable=False)
    flushed = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)
    sample = db.Column(db.String(500), default="", server_default="", nullable=False)

    __table_args__ = (db.Index("ix_gate_hit_ip_action_window", "ip", "action", "window_start"),)


class StorageSample(db.Model):
    """每天一筆的儲存空間取樣（v5.10.0，selfreport.record_sample）：每個掛載點每天一列（day + mount 是主鍵，
    同一天重複取樣只更新那一列）。used / free / total 是 shutil.disk_usage 的 bytes；db / upload / pdf / backup 是
    各元件的大小（歸在它所在的掛載點，沒有統計到的為空白）。維護服務每天第一輪寫入，AI 分析產生時再更新當天那一列，
    保留 400 天；用來預估儲存空間還能用多久（AI 分析的「系統狀態」與入口的「主機分析」）。專案與入口的資料庫各自取樣。"""

    __tablename__ = "storage_sample"
    day = db.Column(db.Date, primary_key=True)
    mount = db.Column(db.String(255), primary_key=True)
    used = db.Column(db.BigInteger, nullable=False)
    free = db.Column(db.BigInteger, nullable=False)
    total = db.Column(db.BigInteger, nullable=False)
    db_bytes = db.Column(db.BigInteger)
    upload_bytes = db.Column(db.BigInteger)
    pdf_bytes = db.Column(db.BigInteger)
    backup_bytes = db.Column(db.BigInteger)
    updated_at = db.Column(db.DateTime, default=datetime.now, server_default=NOW, nullable=False)


class HostAnalysis(db.Model):
    """平台入口的「主機分析」（v5.11.0，app/hostreport.py）：一次一列。網頁按鈕與每天的排程寫入 pending，
    入口的維護背景服務量測並（AI 啟用時）呼叫 AI。保留最近 90 列。專案的資料庫也有這張表（共用版本鏈），不使用。"""

    __tablename__ = "host_analysis"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.now, server_default=NOW, nullable=False, index=True)
    finished_at = db.Column(db.DateTime)
    trigger = db.Column(db.String(16), default="manual", server_default="manual", nullable=False)  # manual / scheduled
    status = db.Column(db.String(16), default="pending", server_default="pending", nullable=False)  # pending / running / done / error
    data_md = db.Column(db.Text, default="")  # 程式量測的資料（給 AI 的依據）
    content = db.Column(db.Text, default="")  # AI 的分析
    model = db.Column(db.String(256), default="")
    note = db.Column(db.Text, default="")  # 沒有呼叫 AI 的原因或錯誤訊息
    risk_count = db.Column(db.Integer)


class AuditLog(db.Model):
    """不隨日報刪除的稽核紀錄：刪除日報、角色變更。"""

    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String(24), nullable=False)  # delete_report / set_role
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    actor = db.relationship("User", foreign_keys=[actor_id])
    target = db.Column(db.String(256), default="")
    detail = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.now)


CHECK_STAGE_LABELS = {"submit": "送審", "approve": "核准", "reject": "退回", "manual": "手動重新產生",
                      "backfill": "補產生"}
AI_STATE_LABELS = {"pending": "等待產生", "running": "產生中", "done": "已產生", "error": "產生失敗"}


class CheckReport(db.Model):
    """檢查結果.md 快照：送審、核准、退回時各存一份（與 DDoc_compare 的 <DocNo>_比對報告.md 相同結構）。

    用途：審核時的 AI 建議依據、日後 RAG 的知識庫（同時匯出成檔案，見 CHECK_MD_DIR）。
    日報刪除時快照一併刪除，但已匯出的 .md 檔案保留。
    """

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), nullable=False, index=True)
    report = db.relationship("Report", backref=db.backref("check_reports", cascade="all, delete-orphan",
                                                          order_by="CheckReport.id", lazy="dynamic"))
    stage = db.Column(db.String(12), nullable=False)  # submit / approve / reject / manual / backfill
    created_at = db.Column(db.DateTime, default=datetime.now, server_default=NOW, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    markdown = db.Column(db.Text, nullable=False)
    errors = db.Column(db.Integer, default=0)
    warnings = db.Column(db.Integer, default=0)
    infos = db.Column(db.Integer, default=0)
    file_path = db.Column(db.String(512))  # 匯出的 .md（相對 CHECK_MD_DIR）
    # AI 建議與提醒（背景服務 ai-worker 產生）：None（不產生）/ pending / running / done / error
    ai_status = db.Column(db.String(12), index=True)
    ai_markdown = db.Column(db.Text)
    ai_model = db.Column(db.String(128))
    ai_error = db.Column(db.Text)
    ai_started_at = db.Column(db.DateTime)
    ai_at = db.Column(db.DateTime)

    @property
    def stage_label(self):
        return CHECK_STAGE_LABELS.get(self.stage, self.stage)

    @property
    def ai_state_label(self):
        return AI_STATE_LABELS.get(self.ai_status, "")


class AppSetting(db.Model):
    """系統設定（前端「系統設定」頁維護）：key -> JSON 值。"""

    key = db.Column(db.String(64), primary_key=True)
    value = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))


class AIProvider(db.Model):
    """一個可呼叫的 AI 服務。依 priority 由小到大嘗試，失敗或額度用完就換下一個。"""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    preset = db.Column(db.String(32), nullable=False)  # ai_providers.PRESETS 的 key
    kind = db.Column(db.String(24), nullable=False)  # 呼叫協定：openai / azure_openai / anthropic / gemini / bedrock
    enabled = db.Column(db.Boolean, default=True, server_default=db.true(), nullable=False)
    priority = db.Column(db.Integer, default=100, server_default="100", nullable=False)
    base_url = db.Column(db.String(512), default="")
    model = db.Column(db.String(256), default="")
    deployment = db.Column(db.String(256), default="")  # Azure OpenAI
    api_version = db.Column(db.String(32), default="")  # Azure OpenAI
    region = db.Column(db.String(32), default="")  # AWS Bedrock
    api_key_enc = db.Column(db.Text)  # 加密後的金鑰，畫面上只顯示末 4 碼
    api_key_hint = db.Column(db.String(8), default="")
    external = db.Column(db.Boolean, default=True, server_default=db.true(), nullable=False)  # 資料會送到公司外部
    send_temperature = db.Column(db.Boolean, default=True, server_default=db.true(), nullable=False)
    token_param = db.Column(db.String(32), default="max_tokens")  # max_tokens / max_completion_tokens / none
    extra_body = db.Column(db.Text, default="")  # 進階：併入請求內容的 JSON
    # 計費：token（按量）/ monthly（包月）/ self_hosted（自建，固定成本）
    billing = db.Column(db.String(16), default="token", server_default="token", nullable=False)
    currency = db.Column(db.String(8), default="USD")
    price_in = db.Column(db.Float, default=0.0)  # 每 100 萬 input token
    price_out = db.Column(db.Float, default=0.0)  # 每 100 萬 output token
    monthly_budget = db.Column(db.Float, default=0.0)  # 按量：每期費用上限，0 = 不限
    monthly_fee = db.Column(db.Float, default=0.0)  # 包月 / 自建：每月固定費用
    monthly_token_quota = db.Column(db.Integer, default=0)  # 包月：每期 token 額度，0 = 不限
    reset_day = db.Column(db.Integer, default=1)  # 每期起算日（1–28）
    note = db.Column(db.Text, default="")
    last_test_at = db.Column(db.DateTime)
    last_test_ok = db.Column(db.Boolean)
    last_test_msg = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)


class AIUsage(db.Model):
    """每一次 AI 呼叫（含失敗與連線測試），用於費用與額度計算。"""

    id = db.Column(db.Integer, primary_key=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("ai_provider.id", ondelete="SET NULL"), index=True)
    provider = db.relationship("AIProvider")
    provider_name = db.Column(db.String(128), default="")  # 服務刪除後仍看得到
    check_report_id = db.Column(db.Integer, db.ForeignKey("check_report.id", ondelete="SET NULL"))
    purpose = db.Column(db.String(16), default="suggest")  # suggest / test
    created_at = db.Column(db.DateTime, default=datetime.now, server_default=NOW, nullable=False, index=True)
    ok = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)
    model = db.Column(db.String(256), default="")
    input_tokens = db.Column(db.Integer, default=0)
    output_tokens = db.Column(db.Integer, default=0)
    cost = db.Column(db.Float, default=0.0)  # 按量計費才有；幣別同服務設定
    currency = db.Column(db.String(8), default="")
    latency_ms = db.Column(db.Integer, default=0)
    error = db.Column(db.Text)


class MaintJob(db.Model):
    """維護工作（備份、還原）：系統設定頁排入，由維護背景服務（maint-worker）執行。"""

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(16), nullable=False)  # backup / restore
    trigger = db.Column(db.String(16), default="manual")  # manual / scheduled / pre_restore
    param = db.Column(db.String(256), default="")  # restore：備份名稱
    status = db.Column(db.String(16), default="pending")  # pending / running / done / error
    message = db.Column(db.Text, default="")
    requested_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    requested_by = db.relationship("User", foreign_keys=[requested_by_id])
    created_at = db.Column(db.DateTime, default=datetime.now)
    started_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)


MAINT_KIND_LABELS = {"backup": "備份", "restore": "還原"}
MAINT_STATUS_LABELS = {"pending": "排隊中", "running": "執行中", "done": "完成", "error": "失敗"}
MAINT_TRIGGER_LABELS = {"manual": "手動", "scheduled": "排程", "pre_restore": "還原前自動"}


DELIVERY_STEPS = (("pdf", "產生正式 PDF"), ("upload", "上傳 SharePoint"), ("link", "取得檔案連結"), ("mail", "寄送日報 Mail"))
DELIVERY_STATE_LABELS = {"scheduled": "鎖檔中（1 分鐘後開始）", "queued": "排隊中", "running": "執行中",
                         "done": "完成", "error": "已中止（需要處理）"}


class Delivery(db.Model):
    """結案後的正式文件與發送流程：產生正式 PDF → 上傳 SharePoint → 取得連結 → 寄送日報 Mail。

    任一步驟失敗立即中止（state=error），由二線以上手動重試；已完成的步驟不會重做。
    steps：JSON {step: {"status": pending/running/done/error/skipped, "message", "at", "attempts"}}
    """

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("report.id"), unique=True, nullable=False)
    report = db.relationship("Report", back_populates="delivery")
    state = db.Column(db.String(12), default="scheduled", server_default="scheduled", nullable=False, index=True)
    closed_at = db.Column(db.DateTime, default=datetime.now, server_default=NOW, nullable=False)
    closed_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    closed_by = db.relationship("User", foreign_keys=[closed_by_id])
    run_after = db.Column(db.DateTime, nullable=False)
    steps = db.Column(db.Text, default="{}")
    pdf_path = db.Column(db.String(512))  # instance 底下的相對路徑
    pdf_name = db.Column(db.String(256))
    pdf_size = db.Column(db.Integer)
    pdf_md5 = db.Column(db.String(32))
    pdf_sha256 = db.Column(db.String(64))
    sp_item_id = db.Column(db.String(128))
    sp_web_url = db.Column(db.Text)
    share_url = db.Column(db.Text)
    mail_to = db.Column(db.Text)
    mail_sent_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)

    @property
    def state_label(self):
        return DELIVERY_STATE_LABELS.get(self.state, self.state)

    def step_map(self):
        import json

        try:
            data = json.loads(self.steps or "{}")
        except ValueError:
            data = {}
        return {k: data.get(k, {"status": "pending"}) for k, _ in DELIVERY_STEPS}

    def set_step(self, key, status, message=""):
        import json

        data = self.step_map()
        cur = data[key]
        cur.update(status=status, message=message, at=datetime.now().isoformat(timespec="seconds"))
        if status == "running":
            cur["attempts"] = cur.get("attempts", 0) + 1
        data[key] = cur
        self.steps = json.dumps(data, ensure_ascii=False)


class TeamsMessage(db.Model):
    """排隊中的 Teams 內部通知（網頁動作排入，維護背景服務送出）。"""

    id = db.Column(db.Integer, primary_key=True)
    event = db.Column(db.String(24), nullable=False)
    values = db.Column(db.Text, default="{}")
    report_id = db.Column(db.Integer)  # 不設外鍵：日報刪除後通知仍要送出
    created_at = db.Column(db.DateTime, default=datetime.now, server_default=NOW, nullable=False)
    sent_at = db.Column(db.DateTime, index=True)
    attempts = db.Column(db.Integer, default=0, server_default="0", nullable=False)
    result = db.Column(db.String(512))


def note_says_not_launched(note, pattern=None):
    """Excel 沒有「未上線」勾選欄，備註符合文件格式設定檔的 checks.not_launched_re 就是未上線
    （例如 Not officially launched，容許大小寫、空白）。pattern：已編譯的正規表示式，省略時用目前的設定檔。"""
    if not note:
        return False
    if pattern is None:
        from .profile import current

        pattern = current().checks.not_launched_re
    return bool(pattern.search(note))
