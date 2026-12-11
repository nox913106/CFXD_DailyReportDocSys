from datetime import date, datetime, timedelta

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from . import db, docno, teams
from .security import safe_next
import os

from flask import current_app

from . import approval as perm
from .approval import approvers, pending_for
from .ai_providers import ai_enabled
from .check_report import render as render_check_md
from .check_report import snapshot
from .checks import run_checks
from .helpers import get_report
from .profile import current as current_profile
from .models import (
    ADMIN_ELIGIBLE_ROLES,
    OFFICIAL_STATUSES,
    REVIEWER_ROLES,
    ASSIGNABLE_ROLES,
    ROLE_LABELS,
    AlarmSummaryRow,
    ApprovalDelegation,
    AuditLog,
    CheckReport,
    ChecklistItem,
    ChecklistResult,
    IssueRecord,
    OnsiteRecord,
    Report,
    ReportImage,
    ReviewLog,
    SystemUpdateRecord,
    TrueAlarmRecord,
    User,
)

bp = Blueprint("views", __name__)


@bp.before_request
@login_required
def _require_login():
    pass


@bp.route("/welcome")
def welcome():
    """訪客（AD 首次登入、尚未開通）唯一能看到的頁面：請系統管理員設定權限。"""
    if current_user.role != "guest":
        return redirect(url_for("views.warroom"))
    admins = [u for u in User.query.order_by(User.display_name.asc().nulls_first(), User.username) if u.is_admin and not u.is_local_admin
              and "#" not in u.username]
    return render_template("welcome.html", admins=admins)


def _waiting_guests():
    """等待開通的訪客人數（系統管理員的提醒）；平台入口登入時不顯示（帳號在入口開通）。"""
    from . import naming

    if not current_user.is_admin or naming.portal_auth():
        return 0
    return User.query.filter_by(role="guest").count()


@bp.route("/")
def warroom():
    """戰情室（所有角色的首頁）：持續發生的事件、今日日報進度、待辦數字。"""
    from . import delivery, warroom as wr
    from .models import REVIEWER_ROLES

    viewer = current_user.role == "viewer"
    data = wr.build(official_only=viewer)
    today = Report.query.filter_by(report_date=date.today()).first()
    reviewer = current_user.is_admin or current_user.role in REVIEWER_ROLES
    return render_template(
        "warroom.html", w=data, viewer=viewer, reviewer=reviewer, TYPES=wr.TYPES,
        today_report=today, today=date.today(),
        guests=_waiting_guests(),
        timeline=delivery.timeline(today) if today and not viewer else [],
        pending=pending_for(current_user) if reviewer else [], **(_desk() if reviewer else
                                                                  {"to_close": [], "delivery_errors": []}),
    )


@bp.route("/reports")
def index():
    """日報清單（含待我審核、待結案、發送中止）。"""
    month = request.args.get("month") or date.today().strftime("%Y-%m")
    try:
        first = datetime.strptime(month, "%Y-%m").date()
    except ValueError:
        abort(400)
    next_first = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    reports = (
        Report.query.filter(Report.report_date >= first, Report.report_date < next_first)
        .order_by(Report.report_date.desc())
        .all()
    )
    pending = pending_for(current_user)
    pending_checks = {r.id: run_checks(r, history=False).counts() for r in pending}
    return render_template(
        "index.html", reports=reports, month=month, pending=pending,
        pending_checks=pending_checks,
        today=date.today().isoformat(), can_create=perm.can_create(current_user),
        official=last_official(date.today() + timedelta(days=1)), **_desk(),
        guests=_waiting_guests(),
    )


def _desk():
    """二線以上首頁：待結案（已核准）與發送中止的日報。"""
    from .models import REVIEWER_ROLES, Delivery

    if not (current_user.is_admin or current_user.role in REVIEWER_ROLES):
        return {"to_close": [], "delivery_errors": []}
    return {"to_close": Report.query.filter_by(status="approved").order_by(Report.report_date).all(),
            "delivery_errors": Report.query.join(Delivery).filter(Delivery.state == "error")
            .order_by(Report.report_date).all()}


def last_official(d):
    """d 之前最近一份已核准（正式）的日報。"""
    return (Report.query.filter(Report.report_date < d, Report.status.in_(OFFICIAL_STATUSES))
            .order_by(Report.report_date.desc()).first())


def _copy_cols(obj, model, skip=("id", "report_id")):
    return {c.name: getattr(obj, c.name) for c in model.__table__.columns if c.name not in skip}


def copy_report_fields():
    """複製正式日報時沿用的 Report 欄位（文件格式設定檔 report.copy_fields）。"""
    return current_profile().report.copy_fields


def _copy_official(report, src):
    """複製正式日報的內容：封面、紀錄、告警、檢查表（另外處理）。不複製：日期、文件編號、版次、撰寫人、
    值班人員（今天的建立者）、送審 / 核准 / 作廢狀態與截圖。"""
    for f in copy_report_fields():
        setattr(report, f, getattr(src, f))
    report.alarm_new = 0  # 內容與前一份相同時沒有新增；有新告警再改
    for rel, model in (("issues", IssueRecord), ("onsite_records", OnsiteRecord),
                       ("system_updates", SystemUpdateRecord), ("true_alarms", TrueAlarmRecord)):
        for row in getattr(src, rel):
            getattr(report, rel).append(model(**_copy_cols(row, model)))


def _copy_photos(report, src):
    """現場照片、告警照片連同檔案一起複製（截圖不複製）。"""
    import shutil
    import uuid

    root = current_app.config["UPLOAD_DIR"]
    os.makedirs(os.path.join(root, str(report.id)), exist_ok=True)
    for img in src.images:
        if img.kind not in ("onsite", "alarm"):  # 截圖（含暫存區）不複製
            continue
        path = os.path.join(root, str(src.id), img.filename)
        if not os.path.isfile(path):
            continue
        name = f"{uuid.uuid4().hex}{os.path.splitext(img.filename)[1]}"
        shutil.copyfile(path, os.path.join(root, str(report.id), name))
        db.session.add(ReportImage(report_id=report.id, kind=img.kind, filename=name, original_name=img.original_name,
                                   order=img.order, uploaded_by_id=current_user.id))


@bp.route("/reports/new", methods=["POST"])
def create():
    if not perm.can_create(current_user):
        abort(403)
    try:
        d = datetime.strptime(request.form.get("report_date", ""), "%Y-%m-%d").date()
    except ValueError:
        flash("日期格式錯誤。", "error")
        return redirect(url_for("views.index"))

    existing = Report.query.filter_by(report_date=d).first()
    if existing:
        flash(f"{d} 的日報已經存在。", "error")
        return redirect(url_for("views.detail", report_id=existing.id))

    # 預設複製上一份已核准（正式）日報的全部內容，截圖除外；取消勾選時只沿用值班、核准人與已知告警
    shown = request.form.get("copy_shown") == "1"
    copy = request.form.get("copy_prev") == "1" if shown else True
    official = last_official(d) if copy else None
    prev = official or Report.query.filter(Report.report_date < d).order_by(Report.report_date.desc()).first()
    report = Report(
        report_date=d,
        **docno.doc_values(d),
        author_id=current_user.id,
        updated_by_id=current_user.id,
        first_line_officer=current_user.name,
    )
    if not prev or (prev.approver_id is None and not prev.approver_name):
        only = approvers()
        if len(only) == 1:  # 只有一位核准人時預設指定給他
            report.approver_id, report.approver_name = only[0].id, only[0].name
    if prev:
        # 固定資料與已知告警清單；告警計數滾動：昨天的新增今天變成已知
        report.second_line_support = prev.second_line_support
        report.approver_id = prev.approver_id
        report.approver_name = prev.approver_name
        report.inspection_time = prev.inspection_time
        if current_profile().report.alarm_counts:
            report.alarm_known = (prev.alarm_known or 0) + (prev.alarm_new or 0)
        for row in prev.alarm_rows:
            report.alarm_rows.append(AlarmSummaryRow(**_copy_cols(row, AlarmSummaryRow)))
    if official:
        _copy_official(report, official)
    db.session.add(report)
    db.session.flush()

    prev_results = {}
    if prev:
        q = db.session.query(ChecklistResult.item_id, ChecklistResult.result, ChecklistResult.note,
                             ChecklistResult.not_launched, ChecklistResult.reported).filter(
            ChecklistResult.report_id == prev.id)
        # 未上線 / 已通報是設備狀態，和備註一樣沿用前一份
        prev_results = {i: (res if official else None, note or "", nl, rp) for i, res, note, nl, rp in q}
    for (item_id,) in db.session.query(ChecklistItem.id).filter_by(active=True):
        res, note, nl, rp = prev_results.get(item_id, (None, "", None, None))
        db.session.add(ChecklistResult(report_id=report.id, item_id=item_id, result=res, note=note,
                                       not_launched=nl, reported=rp))
    if official:
        _copy_photos(report, official)
    teams.status_changed(report, "new", "create", current_user)
    db.session.commit()
    flash(f"已建立 {d} 日報 {report.doc_no}"
          + (f"，已複製 {official.report_date} 已核准日報的內容（截圖除外），請逐項確認今天的狀況。" if official else "。"),
          "success")
    return redirect(url_for("editors.basic", report_id=report.id))


@bp.route("/reports/<int:report_id>")
def detail(report_id):
    """完整日報檢視：嵌入與原始範本相同排版的 PDF，並提供送審/審核操作。"""
    report = get_report(report_id)
    u = current_user
    review = perm.can_review(u, report)
    snaps = report.check_reports.order_by(None).order_by(CheckReport.id.desc()).all()
    from . import delivery

    return render_template(
        "report_detail.html", report=report, can_review=review.allowed, principal=review.principal,
        checks=run_checks(report) if report.status not in ("voided", "closed") else None,
        timeline=delivery.timeline(report), ocr_pending=delivery.ocr_pending(report),
        shot_groups=_shot_groups(report)
        if review.allowed or ((u.is_admin or u.role in REVIEWER_ROLES) and report.status == "approved") else [],
        snaps=snaps, ai_snap=next((s for s in snaps if s.ai_status), None),
        ai_enabled=ai_enabled(),
        can={
            "ai": _can_request_ai(u, report),
            "ai_backfill": ai_enabled() and bool(perm.can_backfill_ai(u, report)),
            "edit": perm.can_edit(u, report), "submit": perm.can_submit(u, report),
            "withdraw": perm.can_withdraw(u, report),
            "delete": perm.can_delete(u, report),
            "close": perm.can_close(u, report), "return": perm.can_return(u, report),
            "cancel_close": perm.can_cancel_close(u, report), "retry": perm.can_retry_delivery(u, report),
        },
    )


@bp.route("/reports/<int:report_id>/submit", methods=["POST"])
def submit(report_id):
    report = get_report(report_id)
    d = perm.can_submit(current_user, report)
    if not d:
        flash(d.reason, "error")
        return redirect(url_for("views.detail", report_id=report.id))

    missing = report.results.filter(ChecklistResult.result.is_(None)).count()
    if missing:
        flash(f"檢查表還有 {missing} 個項目未勾選，請全部勾選後再送審。", "error")
        return redirect(url_for("editors.checklist_overview", report_id=report.id))
    from .delivery import ocr_pending
    from .shot_batch import staged_count

    if (n := staged_count(report)):
        flash(f"截圖批次上傳的暫存區還有 {n} 張沒有放入報告，請放入或移除後再送審。", "error")
        return redirect(url_for("editors.shot_batch", report_id=report.id))
    if (n := ocr_pending(report)):
        flash(f"還有 {n} 張截圖正在辨識系統時間，辨識完成後才能送審（審核者需要看到辨識結果）。", "error")
        return redirect(url_for("views.detail", report_id=report.id))

    old_status = report.status
    report.status = "submitted"
    report.submitted_at = datetime.now()
    report.submitted_by_id = current_user.id
    report.updated_by_id = current_user.id
    snapshot(report, "submit", current_user, ai=True)  # 檢查結果.md，並排入 AI 建議
    teams.status_changed(report, old_status, "submit", current_user)
    db.session.commit()
    flash("已送出審核。", "success")
    return redirect(url_for("views.detail", report_id=report.id))


@bp.route("/reports/<int:report_id>/withdraw", methods=["POST"])
def withdraw(report_id):
    """收回送審：核准前撰寫人 / 送審人自己收回成草稿，修正後再送審，不必等審核者退回。"""
    report = get_report(report_id)
    d = perm.can_withdraw(current_user, report)
    if not d:
        flash(d.reason, "error")
        return redirect(url_for("views.detail", report_id=report.id))
    reason = (request.form.get("reason") or "").strip()[:500]
    report.status = "draft"
    report.updated_by_id = current_user.id
    db.session.add(ReviewLog(report_id=report.id, action="withdraw", actor_id=current_user.id, comment=reason))
    teams.status_changed(report, "submitted", "withdraw", current_user, comment=reason)
    db.session.commit()
    flash("已收回送審，日報回到草稿，修改後請再送審。", "success")
    return redirect(url_for("views.detail", report_id=report.id))


@bp.route("/reports/<int:report_id>/review", methods=["POST"])
def review(report_id):
    report = get_report(report_id)
    d = perm.can_review(current_user, report)
    if not d:
        own = d.reason.startswith("不能審核自己")  # 職責分離：撰寫人 / 送審人
        if current_user.role == "first_line" or (report.status == "submitted" and not own):
            abort(403)
        flash(d.reason, "error")
        return redirect(url_for("views.detail", report_id=report.id))
    principal = d.principal

    action = request.form.get("action")
    comment = request.form.get("comment", "").strip()
    if action not in ("approve", "reject"):
        abort(400)
    if action == "reject" and not comment:
        flash("退回時請填寫原因。", "error")
        return redirect(url_for("views.detail", report_id=report.id))

    from .delivery import ocr_pending

    if action == "approve" and (n := ocr_pending(report)):
        flash(f"還有 {n} 張截圖正在辨識，辨識完成、確認截圖內容後才能核准。", "error")
        return redirect(url_for("views.detail", report_id=report.id))
    old_status = report.status
    signer = principal or current_user  # 文件上的簽核者：代簽時仍是核准人本人
    if report.approver_id is None:
        report.approver_id = signer.id
    if action == "approve":
        report.status = "approved"
        report.approver_name = signer.name
        msg = "已核准" + (f"（代 {signer.name} 簽核，文件顯示為 {signer.name}）。" if principal else "。")
    else:
        report.status = "rejected"
        msg = "已退回給撰寫人" + (f"（代 {signer.name}）。" if principal else "。")
    if action == "reject":
        from .models import ReportImage, ScreenshotSection

        marked = []
        for raw in request.form.getlist("misplaced"):
            img = ReportImage.query.filter_by(id=int(raw), report_id=report.id, kind="screenshot").first() if raw.isdigit() else None
            if img:
                img.misplaced = True
                sec = db.session.get(ScreenshotSection, img.section_id)
                marked.append(f"{sec.code if sec else '?'} {img.original_name}")
        if marked:
            comment += "\n標記放錯章節：" + "、".join(marked)
    report.reviewed_by_id = current_user.id
    report.reviewed_on_behalf_of_id = principal.id if principal else None
    report.reviewed_at = datetime.now()
    report.review_comment = comment
    db.session.add(ReviewLog(report_id=report.id, action=action, actor_id=current_user.id,
                             on_behalf_of_id=principal.id if principal else None, comment=comment))
    # 審核當下的檢查結果與決定，留給日後 RAG（哪些問題會被退回）
    snapshot(report, action, current_user, review=(action, current_user, principal, comment))
    teams.status_changed(report, old_status, action, current_user, comment)
    db.session.commit()
    flash(msg, "success")
    return redirect(url_for("views.detail", report_id=report.id))


def _shot_groups(report):
    """審核用：每個章節今天的截圖與前一份正式日報同章節的截圖並排。"""
    from .models import ScreenshotSection
    from .shot_batch import previous_official

    prev = previous_official(report)
    today, before = {}, {}
    for i in sorted((i for i in report.images if i.kind == "screenshot"), key=lambda i: (i.order, i.id)):
        today.setdefault(i.section_id, []).append(i)
    for i in sorted((i for i in (prev.images if prev else []) if i.kind == "screenshot"), key=lambda i: (i.order, i.id)):
        before.setdefault(i.section_id, []).append(i)
    return [(s, today.get(s.id, []), before.get(s.id, []), prev)
            for s in ScreenshotSection.query.order_by(ScreenshotSection.order) if s.id in today or s.id in before]


def _can_request_ai(u, report):
    """AI 建議：撰寫中（送審前自我檢查）或送審中，可編輯或可審核的人才能要求重新產生。"""
    if not ai_enabled() or report.status not in ("draft", "rejected", "submitted"):
        return False
    return bool(perm.can_edit(u, report) or perm.can_review(u, report) or u.is_admin or u.role == "file_manager")


@bp.route("/reports/<int:report_id>/ai/backfill", methods=["POST"])
def backfill_ai(report_id):
    """補產生 Excel 匯入日報的 AI 分析（依據補產生當下的檢查結果.md）。"""
    report = get_report(report_id)
    d = perm.can_backfill_ai(current_user, report)
    if not d:
        abort(403)
    back = redirect(url_for("views.detail", report_id=report.id))
    if not ai_enabled():
        flash("AI 建議尚未啟用。", "error")
        return back
    if report.check_reports.filter(CheckReport.ai_status.in_(("pending", "running"))).count():
        flash("這份日報的 AI 分析已在排隊或產生中，請稍後重新整理。", "error")
        return back
    snap = snapshot(report, "backfill", current_user, ai=True)
    db.session.add(AuditLog(action="ai_backfill", actor_id=current_user.id, target=report.doc_no,
                            detail=f"補產生匯入日報的 AI 分析（{report.report_date}）"))
    db.session.commit()
    flash("已排入 AI 分析，通常一兩分鐘內完成，請稍後重新整理。"
          + ("" if snap.ai_status else "（AI 服務目前無法排入，請檢查 AI 設定）"), "success")
    return back


@bp.route("/reports/<int:report_id>/ai", methods=["POST"])
def request_ai(report_id):
    report = get_report(report_id)
    if not _can_request_ai(current_user, report):
        abort(403)
    snapshot(report, "manual", current_user, ai=True)
    db.session.commit()
    flash("已依目前的檢查結果重新產生檢查結果.md，AI 建議產生中。", "success")
    return redirect(url_for("views.detail", report_id=report.id))


@bp.route("/reports/<int:report_id>/checks.md")
def checks_md(report_id):
    """下載檢查結果.md：指定快照（?snap=），或沒有指定時即時產生目前的檢查結果（不存檔）。"""
    report = get_report(report_id)
    sid = request.args.get("snap", type=int)
    if sid:
        snap = CheckReport.query.filter_by(id=sid, report_id=report.id).first_or_404()
        md, stamp = snap.markdown, f"{snap.stage}_{snap.created_at:%Y%m%d%H%M%S}"
    else:
        md, stamp = render_check_md(report, stage="manual"), "目前"
    from urllib.parse import quote

    name = f"{report.doc_no}_{stamp}_檢查結果.md"
    return Response(md, mimetype="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


# ---------------------------------------------------------------- 代簽設定


@bp.route("/delegations", methods=["GET", "POST"])
def delegations():
    """核准人設定代簽人；代簽人可看到自己被授權代誰簽核。"""
    if not (current_user.is_admin or current_user.role in ("file_manager", "second_line")):
        abort(403)
    if request.method == "POST":
        # 檔案管理員授權自己的代理人；系統管理員可替任何檔案管理員設定
        if current_user.is_admin:
            principal = db.session.get(User, request.form.get("principal_id", type=int) or 0)
            if not principal or principal.role != "file_manager":
                flash("請選擇要被代理的檔案管理員。", "error")
                return redirect(url_for("views.delegations"))
        elif current_user.role == "file_manager":
            principal = current_user
        else:
            abort(403)
        delegate = db.session.get(User, request.form.get("delegate_id", type=int) or 0)
        try:
            start = datetime.strptime(request.form.get("start_date", ""), "%Y-%m-%d").date()
            end_raw = request.form.get("end_date", "").strip()
            end = datetime.strptime(end_raw, "%Y-%m-%d").date() if end_raw else None
        except ValueError:
            flash("日期格式錯誤。", "error")
            return redirect(url_for("views.delegations"))
        if not delegate or delegate.id == principal.id or delegate.role != "second_line":
            flash("請選擇一位二線管理員作為代理人。", "error")
        elif end and end < start:
            flash("結束日期不能早於開始日期。", "error")
        else:
            db.session.add(ApprovalDelegation(
                principal_id=principal.id, delegate_id=delegate.id, start_date=start, end_date=end,
                note=request.form.get("note", "").strip()[:256], created_by_id=current_user.id,
            ))
            db.session.add(AuditLog(action="delegation", actor_id=current_user.id, target=delegate.username,
                                    detail=f"代理 {principal.name}（{start}～{end or '撤銷為止'}）"))
            db.session.commit()
            flash(f"已授權 {delegate.name} 代理 {principal.name}（{start}～{end or '撤銷為止'}）。文件上仍顯示 {principal.name}。",
                  "success")
        return redirect(url_for("views.delegations"))

    q = ApprovalDelegation.query.order_by(ApprovalDelegation.id.desc())
    mine = q.all() if current_user.is_admin else q.filter_by(principal_id=current_user.id).all()
    granted = (ApprovalDelegation.query.filter_by(delegate_id=current_user.id)
               .order_by(ApprovalDelegation.id.desc()).all())
    users = User.query.filter_by(role="second_line").order_by(User.display_name.asc().nulls_first(), User.username).all()
    managers = User.query.filter_by(role="file_manager").order_by(User.display_name.asc().nulls_first(), User.username).all()
    return render_template("delegations.html", mine=mine, granted=granted, users=users, managers=managers,
                           today=date.today().isoformat(), tab="delegations")


@bp.route("/delegations/<int:delegation_id>/revoke", methods=["POST"])
def revoke_delegation(delegation_id):
    d = db.session.get(ApprovalDelegation, delegation_id) or abort(404)
    if d.principal_id != current_user.id and not current_user.is_admin:
        abort(403)
    if d.revoked_at is None:
        d.revoked_at = datetime.now()
        db.session.add(AuditLog(action="delegation", actor_id=current_user.id, target=d.delegate.username,
                                detail=f"撤銷代理 {d.principal.name}"))
        db.session.commit()
        flash(f"已撤銷 {d.delegate.name} 的代簽權限。", "success")
    return redirect(url_for("views.delegations"))


# ---------------------------------------------------------------- 刪除


def _log(report, action, principal=None, comment=""):
    db.session.add(ReviewLog(report_id=report.id, action=action, actor_id=current_user.id,
                             on_behalf_of_id=principal.id if principal else None, comment=comment))


def _set_aside_final_pdf(report):
    """刪除已結案日報時，正式 PDF 不直接刪：移到 instance/final_pdf/_deleted/（保留 MD5 可查證），回傳相對路徑。"""
    from .delivery import final_path

    d = report.delivery
    path = final_path(d) if d and d.pdf_path else None
    if not path or not os.path.isfile(path):
        return None
    rel = os.path.join("final_pdf", "_deleted", f"{datetime.now():%Y%m%d-%H%M%S}_{os.path.basename(path)}")
    dst = os.path.join(current_app.instance_path, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.replace(path, dst)
    return rel + (f"（MD5 {d.pdf_md5}）" if d.pdf_md5 else "")


def _reauth():
    """刪除正式文件前再次確認身分（本人 AD 帳密），角色必須是檔案管理員以上。回傳錯誤訊息，通過時回傳 None。"""
    from .auth import confirm_identity

    if not perm.can_delete_official(current_user):
        return "只有檔案管理員、系統管理員可以刪除正式文件。"
    return confirm_identity("刪除", "delete_auth_fail")


def _remove_report(report, note=""):
    """刪除一份日報（不 commit）：正式 PDF 移到 _deleted、寫稽核紀錄、Teams 通知。回傳截圖資料夾（commit 後再刪）。"""
    folder = os.path.join(current_app.config["UPLOAD_DIR"], str(report.id))
    detail = f"{report.report_date} {report.status_label}"
    final = _set_aside_final_pdf(report)
    if final:
        detail += f"；正式 PDF 移到 {final}"
    dl = report.delivery
    if dl and (dl.sp_web_url or dl.mail_sent_at):
        detail += "；SharePoint 檔案與已寄出的 Mail 不受影響" + (f"（{dl.sp_web_url}）" if dl.sp_web_url else "")
    if note:
        detail += "；" + note
    db.session.add(AuditLog(action="delete_report", actor_id=current_user.id, target=report.doc_no, detail=detail))
    if not report.imported:
        teams.status_changed(report, report.status, "delete", current_user)
    db.session.delete(report)  # review_logs 由 cascade 一併刪除
    return folder


def _rm_folders(folders):
    import shutil

    for f in folders:
        if os.path.isdir(f):
            shutil.rmtree(f, ignore_errors=True)


@bp.route("/reports/<int:report_id>/delete", methods=["POST"])
def delete(report_id):
    """刪除日報（含截圖檔）。刪除後文件編號釋放：同一天可重新建立，編號也可以再用在其他日報。
    未結案：輸入文件編號確認。已結案的正式文件：檔案管理員以上，輸入本人帳號密碼確認。"""
    report = get_report(report_id)
    d = perm.can_delete(current_user, report)
    if not d:
        if current_user.role in ("first_line", "viewer") or (report.status == "closed"
                                                             and not perm.can_delete_official(current_user)):
            abort(403)
        flash(d.reason, "error")
        return redirect(url_for("views.detail", report_id=report.id))
    if report.status == "closed":
        err = _reauth()
        if err:
            flash(err, "error")
            return redirect(url_for("views.detail", report_id=report.id))
        note = f"身分確認：{current_user.username}"
    else:
        if request.form.get("confirm_doc_no", "").strip() != report.doc_no:
            flash("請輸入完整文件編號以確認刪除。", "error")
            return redirect(url_for("views.detail", report_id=report.id))
        note = ""
    date_, doc = report.report_date, report.doc_no
    folder = _remove_report(report, note)
    db.session.commit()
    _rm_folders([folder])
    flash(f"已刪除 {date_} 的日報，文件編號 {doc} 已釋放，可以再使用。", "success")
    return redirect(url_for("views.index"))


@bp.route("/reports/delete-official", methods=["POST"])
def delete_official():
    """一次刪除多份已結案的正式文件（正式文件頁、匯入頁勾選）。全部通過檢查才刪，任何一份不能刪就整批不刪。"""
    # 只接受站內相對路徑（「//evil.com」、反斜線等開放式重新導向寫法一律改回正式文件頁）
    back = safe_next(request.form.get("back")) or url_for("views.archive")
    if not perm.can_delete_official(current_user):
        abort(403)
    ids = sorted({int(x) for x in request.form.getlist("ids") if x.isdigit()})
    if not ids:
        flash("請先勾選要刪除的正式文件。", "error")
        return redirect(back)
    reports = Report.query.filter(Report.id.in_(ids)).order_by(Report.report_date).all()
    problems = [f"編號 {i} 不存在" for i in ids if i not in {r.id for r in reports}]
    for r in reports:
        if r.status != "closed":
            problems.append(f"{r.report_date}（{r.doc_no}）不是已結案的正式文件")
            continue
        dd = perm.can_delete(current_user, r)
        if not dd:
            problems.append(f"{r.report_date}（{r.doc_no}）：{dd.reason}")
    if problems:
        flash("沒有刪除任何檔案：" + "；".join(problems), "error")
        return redirect(back)
    err = _reauth()
    if err:
        flash(err, "error")
        return redirect(back)
    note = f"批次刪除 {len(reports)} 份，身分確認：{current_user.username}"
    labels = [f"{r.report_date}（{r.doc_no}）" for r in reports]
    folders = [_remove_report(r, note) for r in reports]
    db.session.commit()
    _rm_folders(folders)
    flash(f"已刪除 {len(labels)} 份正式文件，文件編號已釋放：" + "、".join(labels), "success")
    return redirect(back)


# ---------------------------------------------------------------- 帳號管理（系統管理員）


@bp.route("/admin/users", methods=["GET", "POST"])
def users():
    if not perm.can_manage_users(current_user):
        abort(403)
    from . import naming

    if naming.portal_auth():  # 專案成員（唯讀）：帳號與角色由平台管理員在入口管理
        if request.method != "GET":
            abort(404)
        return _members_page()
    if request.method == "POST" and request.form.get("sys_admin") is not None:
        return _set_sys_admin()
    if request.method == "POST":
        user = db.session.get(User, request.form.get("user_id", type=int) or 0) or abort(404)
        role = request.form.get("role")
        if user.id == current_user.id and user.is_admin and role not in ADMIN_ELIGIBLE_ROLES:
            flash("不能把自己改成一線使用者（會失去系統管理員權限）。請由其他系統管理員操作。", "error")
            return redirect(url_for("views.users"))
        if user.role == "admin" or role not in ASSIGNABLE_ROLES:
            abort(400)
        if user.role != role:
            db.session.add(AuditLog(action="set_role", actor_id=current_user.id, target=user.username,
                                    detail=f"{ROLE_LABELS.get(user.role)} → {ROLE_LABELS[role]}"))
            was_admin = user.is_admin
            user.set_role(role)
            if was_admin and not user.is_admin:
                db.session.add(AuditLog(action="set_admin", actor_id=current_user.id, target=user.username,
                                        detail="改為一線使用者，系統管理員權限自動移除"))
            if role != "second_line":
                # 不再是二線管理員：撤銷其所有代理授權（DLG-08，與入口同步共用）
                from .members import revoke_delegations

                revoke_delegations(user, current_user)
            db.session.commit()
            flash(f"{user.name} 已設為{ROLE_LABELS[role]}。", "success")
        return redirect(url_for("views.users"))
    from . import admin_views as adm

    all_users = User.query.order_by(User.role, User.display_name.asc().nulls_first(), User.username).all()
    all_users.sort(key=lambda u: u.role != "guest")  # 等待開通的訪客排最前面
    return render_template("users.html", tab="users", users=all_users, roles=ASSIGNABLE_ROLES, role_labels=ROLE_LABELS,
                           admin_roles=ADMIN_ELIGIBLE_ROLES,
                           local_accounts=adm.local_accounts(), min_pw=adm.MIN_PASSWORD,
                           matrix=perm.PERMISSION_MATRIX, matrix_roles=perm.MATRIX_ROLES, matrix_notes=perm.MATRIX_NOTES)


def _members_page():
    from flask import session

    from . import members, security, sysconf
    from .models import UserSession

    rows = (User.query.filter(User.role != "guest", ~User.username.contains("#"))
            .order_by(User.role, User.display_name.asc().nulls_first(), User.username).all())
    sessions = (db.session.query(UserSession, User).join(User, User.id == UserSession.user_id)
                .order_by(UserSession.last_seen.desc()).all())
    return render_template("members.html", tab="users", users=rows, sessions=sessions, ref=security.session_ref,
                           current_sid=session.get(security.SID), sync=members.last_result(),
                           alert_teams=bool(sysconf.get("portal_alert_teams")), project_code=current_app.config["DR_PROJECT"],
                           matrix=perm.PORTAL_PERMISSION_MATRIX, matrix_roles=perm.MATRIX_ROLES,
                           matrix_notes=perm.PORTAL_MATRIX_NOTES)


def _portal_admin_only():
    from . import naming

    if not naming.portal_auth():
        abort(404)
    if not perm.can_manage_users(current_user):
        abort(403)


@bp.route("/admin/members/revoke", methods=["POST"])
def members_revoke():
    """專案成員頁：強制登出（只影響本專案；入口的登入不受影響）。"""
    from . import security

    _portal_admin_only()
    uid = security.revoke_session(request.form.get("ref", ""))
    if uid is None:
        flash("找不到這個工作階段（可能已經登出或逾時）。", "error")
    else:
        u = db.session.get(User, uid)
        db.session.add(AuditLog(action="session_revoke", actor_id=current_user.id, target=u.username if u else str(uid),
                                detail="強制登出（本專案）"))
        db.session.commit()
        flash(f"已強制登出 {u.name if u else uid}（本專案）。", "success")
    return redirect(url_for("views.users"))


@bp.route("/admin/members/alert", methods=["POST"])
def members_alert():
    """專案成員頁：入口提升權限時是否以本專案的 Teams 通知。"""
    from . import sysconf

    _portal_admin_only()
    on = request.form.get("on") == "1"
    if bool(sysconf.get("portal_alert_teams")) != on:
        sysconf.put("portal_alert_teams", on, current_user)
        db.session.add(AuditLog(action="sys_settings", actor_id=current_user.id, target="portal_alert_teams",
                                detail=f"權限提升時以 Teams 通知：{'開' if on else '關'}"))
        db.session.commit()
        flash("已儲存。", "success")
    return redirect(url_for("views.users"))


# ---------------------------------------------------------------- 稽核紀錄查詢（系統管理員）

AUDIT_PAGE = 200
AUDIT_CMD = "__cmd__"  # 操作者篩選：沒有登入帳號（主機上執行的指令）


def _audit_filters():
    """從網址參數取得篩選條件，回傳 (條件 dict, 錯誤訊息)。日期預設今天；區間最多 366 天。"""
    a = request.args
    today = date.today()
    err = None

    def day(key, default):
        v = (a.get(key) or "").strip()
        if not v:
            return default
        try:
            return date.fromisoformat(v)
        except ValueError:
            nonlocal err
            err = f"日期格式不正確：{v}（應為 YYYY-MM-DD）"
            return default

    f = {"date_from": day("date_from", today), "date_to": day("date_to", today),
         "action": (a.get("action") or "").strip(), "actor": (a.get("actor") or "").strip(),
         "target": (a.get("target") or "").strip(), "q": (a.get("q") or "").strip()}
    if f["date_from"] > f["date_to"]:
        f["date_from"], f["date_to"] = f["date_to"], f["date_from"]
    if (f["date_to"] - f["date_from"]).days > 366:
        err = "查詢區間最多 366 天，已改為結束日往前 366 天。"
        f["date_from"] = f["date_to"] - timedelta(days=366)
    return f, err


def _audit_query(f):
    q = AuditLog.query.filter(AuditLog.created_at >= datetime.combine(f["date_from"], datetime.min.time()),
                              AuditLog.created_at < datetime.combine(f["date_to"] + timedelta(days=1), datetime.min.time()))
    if f["action"]:
        q = q.filter(AuditLog.action == f["action"])
    if f["actor"] == AUDIT_CMD:
        q = q.filter(AuditLog.actor_id.is_(None))
    elif f["actor"].isdigit():
        q = q.filter(AuditLog.actor_id == int(f["actor"]))
    if f["target"]:
        q = q.filter(AuditLog.target.ilike(f"%{_like(f['target'])}%", escape="\\"))
    if f["q"]:
        q = q.filter(AuditLog.detail.ilike(f"%{_like(f['q'])}%", escape="\\"))
    return q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())


def _like(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@bp.route("/admin/audit")
def audit():
    """稽核紀錄查詢：以天為單位（起訖日期），可依動作、操作者、對象、內容篩選；可匯出 CSV。"""
    if not perm.can_manage_users(current_user):
        abort(403)
    from . import admin_views as adm

    f, err = _audit_filters()
    if err:
        flash(err, "error")
    q = _audit_query(f)
    total = q.count()
    page = max(1, request.args.get("page", 1, type=int))
    pages = max(1, (total + AUDIT_PAGE - 1) // AUDIT_PAGE)
    page = min(page, pages)
    logs = q.offset((page - 1) * AUDIT_PAGE).limit(AUDIT_PAGE).all()
    # 每天筆數（整個查詢結果，不只這一頁）
    per_day = {}
    for (ts,) in q.with_entities(AuditLog.created_at):
        per_day[ts.date()] = per_day.get(ts.date(), 0) + 1
    actions = dict(adm.AUDIT_LABELS)
    for (a,) in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action):
        actions.setdefault(a, a)
    actor_ids = [i for (i,) in db.session.query(AuditLog.actor_id).distinct() if i]
    actors = sorted(User.query.filter(User.id.in_(actor_ids)).all(), key=lambda u: u.name.casefold()) if actor_ids else []
    from .maint import AUDIT_MAX_DAYS, AUDIT_MIN_DAYS, audit_retention_days

    keep = audit_retention_days()
    today = date.today()
    quick = [("今天", today, today), ("昨天", today - timedelta(days=1), today - timedelta(days=1)),
             ("近 7 天", today - timedelta(days=6), today), ("近 30 天", today - timedelta(days=29), today),
             ("本月", today.replace(day=1), today)]
    return render_template("audit.html", tab="audit", f=f, logs=logs, total=total, page=page, pages=pages,
                           per_day=sorted(per_day.items(), reverse=True), actions=actions, actors=actors,
                           cmd=AUDIT_CMD, quick=quick, audit_labels=adm.AUDIT_LABELS, keep=keep,
                           keep_min=AUDIT_MIN_DAYS, keep_max=AUDIT_MAX_DAYS, earliest=today - timedelta(days=keep))


@bp.route("/admin/audit/retention", methods=["POST"])
def audit_retention():
    """稽核紀錄保存天數：180–366。縮短時，超過的紀錄由維護服務在今天內清除。"""
    from . import sysconf
    from .maint import AUDIT_MAX_DAYS, AUDIT_MIN_DAYS, audit_retention_days

    if not perm.can_manage_users(current_user):
        abort(403)
    n = request.form.get("days", type=int)
    if n is None or not AUDIT_MIN_DAYS <= n <= AUDIT_MAX_DAYS:
        flash(f"保存天數必須在 {AUDIT_MIN_DAYS}–{AUDIT_MAX_DAYS} 天之間。", "error")
        return redirect(url_for("views.audit"))
    old = audit_retention_days()
    if n != old:
        sysconf.put("audit_retention_days", n)
        sysconf.put("audit_purge_last", "")  # 讓維護服務下一輪就套用
        db.session.add(AuditLog(action="audit_retention", actor_id=current_user.id, target=f"{n} 天",
                                detail=f"稽核紀錄保存天數 {old} → {n} 天"))
        db.session.commit()
        flash(f"稽核紀錄保存天數已改為 {n} 天。" + ("超過的紀錄會在維護服務下一輪清除。" if n < old else ""), "success")
    return redirect(url_for("views.audit"))


@bp.route("/admin/audit.csv")
def audit_csv():
    """目前篩選條件的全部結果（不分頁），UTF-8 BOM，Excel 可直接開啟。"""
    import csv
    import io

    if not perm.can_manage_users(current_user):
        abort(403)
    from . import admin_views as adm

    f, _ = _audit_filters()
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(["時間", "動作", "動作代碼", "操作者", "操作者帳號", "對象", "內容"])
    for l in _audit_query(f):
        w.writerow([l.created_at.strftime("%Y-%m-%d %H:%M:%S"), adm.AUDIT_LABELS.get(l.action, l.action), l.action,
                    l.actor.name if l.actor else "指令", l.actor.username if l.actor else "", l.target, l.detail])
    name = f"audit_{f['date_from']:%Y%m%d}-{f['date_to']:%Y%m%d}.csv"
    db.session.add(AuditLog(action="audit_export", actor_id=current_user.id, target=name,
                            detail=", ".join(f"{k}={v}" for k, v in f.items() if v)))
    db.session.commit()
    return Response(buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _set_sys_admin():
    """指派 / 移除系統管理員。一線使用者強制排除；不能移除自己的權限（避免把自己鎖在外面）。"""
    user = db.session.get(User, request.form.get("user_id", type=int) or 0) or abort(404)
    on = request.form.get("sys_admin") == "1"
    if user.is_local_admin:
        abort(400)
    if on and user.role not in ADMIN_ELIGIBLE_ROLES:
        flash("一線使用者不能成為系統管理員，請先改為檔案管理員或二線管理員。", "error")
        return redirect(url_for("views.users"))
    if not on and user.id == current_user.id:
        flash("不能移除自己的系統管理員權限，請由其他系統管理員操作。", "error")
        return redirect(url_for("views.users"))
    if bool(user.sys_admin) != on:
        user.sys_admin = on
        db.session.add(AuditLog(action="set_admin", actor_id=current_user.id, target=user.username,
                                detail="指派為系統管理員" if on else "移除系統管理員"))
        db.session.commit()
        flash(f"{user.name} {'已指派為' if on else '已移除'}系統管理員。", "success")
    return redirect(url_for("views.users"))


@bp.route("/reports/<int:report_id>/pdf")
def pdf(report_id):
    """預覽 PDF（每頁浮水印，內容即時產生）。已結案且正式 PDF 已產生時改給正式檔案。?download=1 以附件下載。"""
    from .pdf.report_pdf import TemplateMissing, build_pdf, pdf_filename

    report = get_report(report_id)
    if report.delivery and report.delivery.pdf_md5:
        return final_pdf(report_id)
    if report.status == "closed" and not report.imported:  # 結案後只提供正式 PDF（產生中）；匯入的可先看預覽
        return Response("正式 PDF 產生中，請稍後再試。", status=409, mimetype="text/plain; charset=utf-8")
    try:
        data = build_pdf(report)
    except TemplateMissing as e:
        return Response(str(e), status=503, mimetype="text/plain; charset=utf-8")
    disposition = "attachment" if request.args.get("download") else "inline"
    return Response(
        data,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{pdf_filename(report)}"'},
    )


# ---------------------------------------------------------------- 結案與發送


@bp.route("/reports/<int:report_id>/close", methods=["POST"])
def close(report_id):
    from . import delivery

    report = get_report(report_id)
    d = perm.can_close(current_user, report)
    if not d:
        flash(d.reason, "error")
        return redirect(url_for("views.detail", report_id=report.id))
    # 一天只有一份正式日報：日期唯一，這裡再用條件更新防止兩個人同時結案
    n = Report.query.filter_by(id=report.id, status="approved").update({"status": "closing"}, synchronize_session=False)
    if not n:
        db.session.rollback()
        flash("這份日報剛剛已被其他人結案。", "error")
        return redirect(url_for("views.detail", report_id=report.id))
    delivery.close(report, current_user)
    teams.status_changed(report, "approved", "close", current_user)
    db.session.commit()
    flash(f"已結案並鎖檔。{delivery.LOCK_SECONDS} 秒後產生正式 PDF、上傳 SharePoint 並寄出日報 Mail；進度顯示在下方流程。",
          "success")
    return redirect(url_for("views.detail", report_id=report.id))


@bp.route("/reports/<int:report_id>/return", methods=["POST"])
def return_fix(report_id):
    """核准後、結案前發現問題：退回給撰寫人修正，修正後重新送審。"""
    report = get_report(report_id)
    d = perm.can_return(current_user, report)
    reason = request.form.get("reason", "").strip()
    if not d or not reason:
        flash(d.reason if not d else "請填寫退回原因。", "error")
        return redirect(url_for("views.detail", report_id=report.id))
    old_status = report.status
    report.status = "rejected"
    report.review_comment = reason
    report.updated_by_id = current_user.id
    db.session.add(ReviewLog(report_id=report.id, action="return", actor_id=current_user.id, comment=reason))
    teams.status_changed(report, old_status, "return", current_user, reason)
    db.session.commit()
    flash("已退回給撰寫人修正，修正後需要重新送審。", "success")
    return redirect(url_for("views.detail", report_id=report.id))


@bp.route("/reports/<int:report_id>/close/cancel", methods=["POST"])
def cancel_close(report_id):
    from . import delivery

    report = get_report(report_id)
    d = perm.can_cancel_close(current_user, report)
    reason = request.form.get("reason", "").strip()
    if not d or not reason:
        flash(d.reason if not d else "請填寫取消原因。", "error")
        return redirect(url_for("views.detail", report_id=report.id))
    delivery.cancel(report, current_user, reason)
    teams.status_changed(report, "closed", "close_cancel", current_user, reason)
    db.session.commit()
    flash("已取消結案，日報回到「已核准（待結案）」。", "success")
    return redirect(url_for("views.detail", report_id=report.id))


@bp.route("/reports/<int:report_id>/delivery/retry", methods=["POST"])
def retry_delivery(report_id):
    from . import delivery

    report = get_report(report_id)
    d = perm.can_retry_delivery(current_user, report)
    if not d:
        flash(d.reason, "error")
        return redirect(url_for("views.detail", report_id=report.id))
    delivery.retry(report, current_user)
    teams.status_changed(report, "delivery_error", "retry", current_user, new_status="delivery_retry")
    db.session.commit()
    flash("已排入重試，維護服務會在幾秒內從失敗的步驟繼續。", "success")
    return redirect(url_for("views.detail", report_id=report.id))


@bp.route("/reports/<int:report_id>/final.pdf")
def final_pdf(report_id):
    """結案後產生的正式 PDF（凍結的檔案，與上傳 SharePoint、寄出的日報 Mail 附的是同一份）。"""
    from flask import send_file

    from .delivery import final_path

    report = get_report(report_id)
    d = report.delivery
    path = final_path(d)
    if report.status != "closed" or not d or not d.pdf_md5 or not path or not os.path.isfile(path):
        abort(404)
    return send_file(path, mimetype="application/pdf", as_attachment=bool(request.args.get("download")),
                     download_name=d.pdf_name, max_age=0, etag=d.pdf_md5)


@bp.route("/reports/<int:report_id>/view")
def pdf_view(report_id):
    """站內 PDF 檢視器（手機、平板也能清楚看）：?kind=final 正式 PDF，其餘為預覽。"""
    report = get_report(report_id)
    d = report.delivery
    final = request.args.get("kind") == "final" or bool(d and d.pdf_md5)
    if final and not (d and d.pdf_md5):
        abort(404)
    if current_user.role == "viewer" and not (final and report.status == "closed"):
        abort(403)
    if final:
        src, download, label = (url_for("views.final_pdf", report_id=report.id),
                                url_for("views.final_pdf", report_id=report.id, download=1), "正式 PDF")
    else:
        src, download, label = (url_for("views.pdf", report_id=report.id),
                                url_for("views.pdf", report_id=report.id, download=1), "預覽")
    back = safe_next(request.args.get("back")) or (
        url_for("views.archive") if current_user.role == "viewer" else url_for("views.detail", report_id=report.id))
    return render_template("pdf_view.html", report=report, src=src, download=download, label=label, back=back)


@bp.route("/reports/<int:report_id>/original.xlsx")
def original_xlsx(report_id):
    """Excel 匯入的日報：匯入時保存的原始檔案（逐位元相同，SHA-256 與匯入紀錄一致）。"""
    from flask import send_file

    report = get_report(report_id)
    path = report.original_xlsx
    if not path:
        abort(404)
    m = report.import_info
    return send_file(path, as_attachment=True, download_name=m.get("file") or os.path.basename(path), max_age=0,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/archive")
def archive():
    """正式文件下載：已結案日報的正式 PDF 與 MD5 / SHA-256。檢視者（viewer）只能看到這一頁。"""
    from .models import Delivery

    month = request.args.get("month") or ""
    q = (Report.query.join(Delivery).filter(Report.status == "closed", Delivery.pdf_md5.isnot(None))
         .order_by(Report.report_date.desc()))
    if month:
        try:
            first = datetime.strptime(month, "%Y-%m").date()
        except ValueError:
            abort(400)
        nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
        q = q.filter(Report.report_date >= first, Report.report_date < nxt)
    reports = q.limit(400).all()
    counts = dict(db.session.query(ReportImage.report_id, db.func.count(ReportImage.id))
                  .filter(ReportImage.report_id.in_([r.id for r in reports]),
                          ReportImage.kind.in_(("onsite", "alarm", "screenshot")))
                  .group_by(ReportImage.report_id).all()) if reports else {}
    return render_template("archive.html", reports=reports, month=month, img_counts=counts)



# ---------------------------------------------------------------- 原始圖檔（PDF 裡的截圖與照片原檔）

IMAGE_KIND_LABELS = {"onsite": "現場照片", "alarm": "告警照片"}


def _image_access(report):
    """看得到這份日報的人都能調閱圖檔；檢視者（viewer）只能看已結案的正式文件。"""
    if current_user.role == "viewer" and report.status != "closed":
        abort(403)


def _image_groups(report):
    """依 PDF 的順序分組：封面的現場照片、告警照片，再來是各截圖章節。[(標題, [ReportImage])]"""
    from .models import ScreenshotSection

    imgs = sorted((i for i in report.images if i.kind in ("onsite", "alarm", "screenshot")), key=lambda i: (i.order, i.id))
    groups = [(label, [i for i in imgs if i.kind == kind]) for kind, label in IMAGE_KIND_LABELS.items()]
    shots = {}
    for i in imgs:
        if i.kind == "screenshot":
            shots.setdefault(i.section_id, []).append(i)
    for s in ScreenshotSection.query.order_by(ScreenshotSection.order):
        if s.id in shots:
            groups.append((f"{s.code} {s.title}", shots.pop(s.id)))
    if shots:
        groups.append(("其他截圖", [i for lst in shots.values() for i in lst]))
    return [(label, lst) for label, lst in groups if lst]


def _image_file(img):
    return os.path.join(current_app.config["UPLOAD_DIR"], str(img.report_id), img.filename)


def _fill_sha256(imgs):
    """沒有指紋的圖檔補上 SHA-256（結案後檔案不會再變，用來核對下載的原檔）。"""
    import hashlib

    changed = False
    for img in imgs:
        path = _image_file(img)
        if not img.sha256 and os.path.isfile(path):
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            img.sha256 = h.hexdigest()
            changed = True
    if changed:
        db.session.commit()


@bp.route("/reports/<int:report_id>/images")
def report_images(report_id):
    """原始圖檔：PDF 裡每一張截圖、照片的原檔，可放大檢視、個別下載或整份打包。"""
    report = get_report(report_id)
    _image_access(report)
    groups = _image_groups(report)
    imgs = [i for _, lst in groups for i in lst]
    _fill_sha256(imgs)
    sizes = {i.id: (os.path.getsize(_image_file(i)) if os.path.isfile(_image_file(i)) else None) for i in imgs}
    users = {u.id: u for u in User.query.filter(User.id.in_({i.uploaded_by_id for i in imgs if i.uploaded_by_id}))}
    back = safe_next(request.args.get("back")) or (
        url_for("views.archive") if current_user.role == "viewer" else url_for("views.detail", report_id=report.id))
    return render_template("report_images.html", report=report, groups=groups, sizes=sizes, users=users,
                           total=len(imgs), total_size=sum(s or 0 for s in sizes.values()), back=back,
                           final=bool(report.delivery and report.delivery.pdf_md5))


def _zip_name(n, img):
    import re

    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", os.path.basename(img.original_name or "")) or img.filename
    stem, ext = os.path.splitext(name)
    real_ext = os.path.splitext(img.filename)[1]
    return f"{n:02d}_{stem}{ext if ext.lower() == real_ext.lower() else real_ext}"


@bp.route("/reports/<int:report_id>/images.zip")
def report_images_zip(report_id):
    """整份日報的原始圖檔打包下載：依章節分資料夾，附清單（原始檔名、上傳者、時間、SHA-256、辨識到的系統時間）。"""
    import csv
    import io
    import re
    import tempfile
    import zipfile

    from flask import send_file

    from . import ocr

    report = get_report(report_id)
    _image_access(report)
    groups = _image_groups(report)
    imgs = [i for _, lst in groups for i in lst]
    if not imgs:
        abort(404)
    _fill_sha256(imgs)
    users = {u.id: u.name for u in User.query.filter(User.id.in_({i.uploaded_by_id for i in imgs if i.uploaded_by_id}))}
    tmp = tempfile.TemporaryFile()
    manifest = io.StringIO()
    w = csv.writer(manifest)
    w.writerow(["資料夾", "檔案", "原始檔名", "上傳者", "上傳時間", "截圖系統時間", "SHA-256"])
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:  # 圖片本身已壓縮，不再壓
        for gi, (label, lst) in enumerate(groups, 1):
            folder = f"{gi:02d} " + re.sub(r'[\\/:*?"<>|]', "_", label)
            for n, img in enumerate(lst, 1):
                path = _image_file(img)
                if not os.path.isfile(path):
                    continue
                name = _zip_name(n, img)
                z.write(path, f"{folder}/{name}")
                rec = ocr.clock_of(img) or {}
                clock = " ".join(x for x in ((rec.get("dates") or [""])[0], rec.get("time") or "") if x)
                w.writerow([folder, name, img.original_name, users.get(img.uploaded_by_id, ""),
                            img.created_at.strftime("%Y-%m-%d %H:%M:%S") if img.created_at else "", clock, img.sha256 or ""])
        z.writestr("清單.csv", "﻿" + manifest.getvalue())
    tmp.seek(0)
    db.session.add(AuditLog(action="images_export", actor_id=current_user.id, target=report.doc_no[:128],
                            detail=f"下載原始圖檔 {len(imgs)} 張"))
    db.session.commit()
    return send_file(tmp, mimetype="application/zip", as_attachment=True, max_age=0,
                     download_name=f"{report.doc_no}_原始圖檔.zip")
