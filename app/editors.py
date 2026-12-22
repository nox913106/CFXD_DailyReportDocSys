"""日報各分頁的編輯畫面。"""

from itertools import groupby

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import contains_eager

from . import db
from . import approval as perm
from . import summary as report_summary
from .approval import approvers
from .helpers import (
    autosave_reply,
    checklist_stats,
    get_report,
    is_autosave,
    locked_redirect,
    parse_rows,
    saved,
    sheet_titles,
)
from .models import (
    AlarmSummaryRow,
    ChecklistItem,
    ChecklistResult,
    IssueRecord,
    OnsiteRecord,
    ScreenshotSection,
    SystemUpdateRecord,
    Report,
    ReportImage,
    ReviewLog,
    TrueAlarmRecord,
    User,
)
from .profile import current

bp = Blueprint("editors", __name__, url_prefix="/reports/<int:report_id>")


def _fields(block):
    """編輯頁的欄位 [(欄位, 標籤)]：來自文件格式設定檔 records.<block>，不含照片 / 截圖列（kind="photo"）。"""
    return [(f.key, f.label) for f in getattr(current().records, block).text_fields()]


def issue_fields():
    return _fields("issue")


def onsite_fields():
    return _fields("onsite")


def sysupdate_fields():
    return _fields("system_update")


def true_alarm_fields():
    return _fields("true_alarm")


def alarm_row_fields():
    return _fields("alarm_row")


def photo_field(block):
    """records.<block> 的照片列（kind="photo"）；沒有時為 None（編輯頁不顯示照片上傳區）。"""
    return next((f for f in getattr(current().records, block).fields if f.kind == "photo"), None)


SHIFT_INPUTS = ("first_line_officer", "second_line_support")  # 撰寫人 / 核准人另以下拉選單指派


def shift_rows():
    """值班欄位（records.shift 中可在基本資料頁填寫的列：一線、二線）。"""
    return [row for row in current().records.shift.rows if row.value in SHIFT_INPUTS]


def alarm_categories():
    """Alarm Summary 的告警分類（依工作表順序），來自文件格式設定檔。"""
    return list(current().alarm_categories().values())


def doc_fields(d):
    """[(欄位, 標籤, 依日期自動產生的編號)]：只含設定檔列出的文件編號欄位。"""
    P = current()
    auto = P.doc_values(d)
    return [(n.field, n.label, auto[n.field]) for n in P.doc_numbers]


@bp.before_request
@login_required
def _require_login():
    pass


def _replace_rows(collection, model, rows):
    collection.clear()
    for row in rows:
        collection.append(model(**row))


def _touch(report):
    report.updated_by_id = current_user.id


def _int(value):
    """表單的整數欄位：0 到資料庫 Integer（int4）上限。"""
    from .guards import INT4_MAX

    try:
        return min(INT4_MAX, max(0, int(value)))
    except (TypeError, ValueError):
        return 0


@bp.route("/basic", methods=["GET", "POST"])
def basic(report_id):
    report = get_report(report_id)
    if request.method == "POST":
        if (r := locked_redirect(report)) is not None:
            return r
        if perm.can_override_doc_no(current_user, report):
            err = _doc_numbers(report)
            if err:
                if is_autosave():
                    return autosave_reply(err, 400)
                flash(err, "error")
                return redirect(url_for("editors.basic", report_id=report.id))
        report.revision = _int(request.form.get("revision"))
        for f in ("issue_purpose", "inspection_time", *(row.value for row in shift_rows())):
            setattr(report, f, request.form.get(f, "").strip())
        assign = perm.can_assign(current_user, report)
        if assign:
            _assign(report, assign.principal)
        _touch(report)
        db.session.commit()
        return saved(report, "已儲存。", "editors.basic")
    choices = approvers()
    if report.approver and report.approver not in choices:
        choices.append(report.approver)
    # 訪客（沒有權限，例如入口移除授權後）不列入；目前的撰寫人仍保留在清單中，儲存時不會被換掉
    authors = User.query.filter(User.role.notin_(("admin", "guest"))).order_by(User.display_name.asc().nulls_first(), User.username).all()
    if report.author and report.author not in authors:
        authors.append(report.author)
    return render_template("edit_basic.html", report=report, tab="basic", approvers=choices, authors=authors,
                           can_assign=perm.can_assign(current_user, report),
                           can_doc_no=perm.can_override_doc_no(current_user, report),
                           doc_fields=doc_fields(report.report_date), shift_rows=shift_rows())


def _doc_numbers(report):
    """二線以上覆寫文件編號；空白 = 恢復依日期自動產生。回傳錯誤訊息或 None。"""
    new = {}
    fields = doc_fields(report.report_date)
    for field, label, auto in fields:
        v = " ".join(request.form.get(field, "").split()) or auto
        if len(v) > 64 or not v.isprintable():
            return f"{label} 最多 64 個字元，不能有特殊控制字元。"
        dup = Report.query.filter(Report.id != report.id, db.func.lower(getattr(Report, field)) == v.lower()).first()
        if dup:
            return f"{label} {v} 已用在 {dup.report_date} 的日報；要使用這個編號，請先刪除那份日報。"
        new[field] = v
    changes = [f"{label} {getattr(report, f)} → {new[f]}" for f, label, _ in fields if new[f] != getattr(report, f)]
    if changes:
        for f in new:
            setattr(report, f, new[f])
        db.session.add(ReviewLog(report_id=report.id, action="doc_no", actor_id=current_user.id, comment="；".join(changes)))
    return None


def _assign(report, principal):
    """指派撰寫人（Author）與核准人（Approval），並記錄於審核紀錄。"""
    changes = []
    author = db.session.get(User, request.form.get("author_id", type=int) or 0)
    if author and author.role != "admin" and author.id != report.author_id:
        changes.append(f"撰寫人 {report.author.name} → {author.name}")
        report.author_id = author.id
    raw = request.form.get("approver_id")
    approver = db.session.get(User, int(raw)) if raw and raw.isdigit() else None
    if approver and approver.role == "file_manager" and approver.id != report.approver_id:
        changes.append(f"核准人 {report.approver_name or '未指定'} → {approver.name}")
        report.approver_id, report.approver_name = approver.id, approver.name
    elif raw == "" and report.approver_id is not None:
        changes.append(f"核准人 {report.approver_name} → 未指定")
        report.approver_id, report.approver_name = None, ""
    if changes:
        db.session.add(ReviewLog(report_id=report.id, action="assign", actor_id=current_user.id,
                                 on_behalf_of_id=principal.id if principal else None, comment="；".join(changes)))


@bp.route("/records", methods=["GET", "POST"])
def records(report_id):
    report = get_report(report_id)
    P = current()
    if request.method == "POST":
        if (r := locked_redirect(report)) is not None:
            return r
        if P.report.narrative:  # 沒有說明文字的格式不讀（保留資料庫原值）
            report.inspection_summary = request.form.get("inspection_summary", "").strip()
            report.onsite_summary = request.form.get("onsite_summary", "").strip()
        _replace_rows(report.issues, IssueRecord, parse_rows(request.form, "issue", [f for f, _ in issue_fields()]))
        _replace_rows(
            report.onsite_records, OnsiteRecord, parse_rows(request.form, "onsite", [f for f, _ in onsite_fields()])
        )
        _replace_rows(
            report.system_updates,
            SystemUpdateRecord,
            parse_rows(request.form, "sysupdate", [f for f, _ in sysupdate_fields()]),
        )
        _touch(report)
        db.session.commit()
        return saved(report, "已儲存。", "editors.records")
    rec = P.records
    return render_template(
        "edit_records.html",
        report=report,
        tab="records",
        groups=[
            ("issue", rec.issue.editor_title, issue_fields(), report.issues),
            ("onsite", rec.onsite.editor_title, onsite_fields(), report.onsite_records),
            ("sysupdate", rec.system_update.editor_title, sysupdate_fields(), report.system_updates),
        ],
        onsite_photo=photo_field("onsite"),
        onsite_images=[i for i in report.images if i.kind == "onsite"],
    )


@bp.route("/alarms", methods=["GET", "POST"])
def alarms(report_id):
    report = get_report(report_id)
    if request.method == "POST":
        if (r := locked_redirect(report)) is not None:
            return r
        if current().report.alarm_counts:  # 不計 New / Known / False 的格式不讀（保留資料庫原值）
            report.alarm_new = _int(request.form.get("alarm_new"))
            report.alarm_known = _int(request.form.get("alarm_known"))
            report.alarm_false = _int(request.form.get("alarm_false"))
        _replace_rows(
            report.true_alarms,
            TrueAlarmRecord,
            parse_rows(request.form, "truealarm", [f for f, _ in true_alarm_fields()]),
        )
        rows = parse_rows(request.form, "alarmrow", [f for f, _ in alarm_row_fields()])
        for i, row in enumerate(rows, 1):
            row["order"] = i
            row["false_alarm"] = "Y" if row.get("false_alarm", "").upper() == "Y" else "N"
        _replace_rows(report.alarm_rows, AlarmSummaryRow, rows)
        _touch(report)
        db.session.commit()
        return saved(report, "已儲存。", "editors.alarms")
    return render_template(
        "edit_alarms.html",
        report=report,
        tab="alarms",
        true_alarm_fields=true_alarm_fields(),
        alarm_row_fields=alarm_row_fields(),
        alarm_categories=alarm_categories(),
        alarm_images=[i for i in report.images if i.kind == "alarm"],
    )


@bp.route("/alarms/import", methods=["POST"])
def import_alarms(report_id):
    """把檢查表中 Warning/Failed 且尚未列入的項目加入 Alarm Summary。"""
    report = get_report(report_id)
    if (r := locked_redirect(report)) is not None:
        return r
    existing = {(row.category, row.device_name, row.item) for row in report.alarm_rows}
    abnormal = (
        report.results.filter(ChecklistResult.result.in_(["W", "F"]))
        .join(ChecklistItem)
        .order_by(ChecklistItem.sheet, ChecklistItem.order)
        .all()
    )
    added = 0
    order = len(report.alarm_rows)
    categories = current().alarm_categories()
    for res in abnormal:
        item = res.item
        if item.sheet not in categories:  # 設定檔沒有的工作表
            continue
        key = (categories[item.sheet], item.device_name, item.item_no)
        if key in existing:
            continue
        order += 1
        report.alarm_rows.append(
            AlarmSummaryRow(
                order=order,
                category=key[0],
                item=item.item_no,
                device_name=item.device_name,
                description=item.status_type,
                reason=res.note,
                false_alarm="N",
            )
        )
        added += 1
    _touch(report)
    db.session.commit()
    flash(f"已從檢查表帶入 {added} 筆異常項目。" if added else "沒有新的異常項目需要帶入。", "success")
    return redirect(url_for("editors.alarms", report_id=report.id))


@bp.route("/checklist")
def checklist_overview(report_id):
    report = get_report(report_id)
    return render_template(
        "checklist_overview.html", report=report, tab="checklist", stats=checklist_stats(report),
        sheets=sheet_titles()
    )


@bp.route("/checklist/<sheet>", methods=["GET", "POST"])
def checklist(report_id, sheet):
    report = get_report(report_id)
    try:
        spec = current().sheet(sheet)
    except KeyError:
        abort(404)
    results = (
        report.results.join(ChecklistItem)
        .options(contains_eager(ChecklistResult.item))
        .filter(ChecklistItem.sheet == sheet)
        .order_by(ChecklistItem.order)
        .all()
    )
    if request.method == "POST":
        if (r := locked_redirect(report)) is not None:
            return r
        for res in results:
            value = request.form.get(f"r_{res.id}")
            res.result = value if value in ("N", "W", "F") else None
            res.note = request.form.get(f"n_{res.id}", "").strip()
            res.not_launched = request.form.get(f"nl_{res.id}") == "1"
            res.reported = request.form.get(f"rp_{res.id}") == "1"
        _touch(report)
        db.session.commit()
        missing = sum(1 for res in results if res.result is None)
        return saved(report, f"已儲存。{'還有 %d 項未勾選。' % missing if missing else '本頁已全部勾選。'}",
                     "editors.checklist", sheet=sheet)

    # 依編號 (No.) 分組顯示，對應 Excel 的合併儲存格
    groups = [(no, list(rows)) for no, rows in groupby(results, key=lambda r: r.item.no)]
    return render_template(
        "edit_checklist.html",
        report=report,
        tab="checklist",
        sheet=sheet,
        sheet_title=spec.title,
        sheets=sheet_titles(),
        groups=groups,
        show_location=spec.show_location,
    )


@bp.route("/summary", methods=["GET", "POST"])
def summary_tab(report_id):
    """截圖報告最後的文字總結；只有設定檔有 screenshots.summary 的格式有這一頁。"""
    report = get_report(report_id)
    spec = report_summary.spec()
    if spec is None:
        abort(404)
    if request.method == "POST":
        if (r := locked_redirect(report)) is not None:
            return r
        data = report_summary.from_form(request.form, report.screenshot_summary)
        if data is None:  # 開著的是舊頁面（項目已調整）：不存，明確告訴使用者
            msg = f"{spec.title} 的項目已更新，沒有儲存。請先複製您輸入的內容，重新整理頁面後再填寫。"
            if is_autosave():
                return autosave_reply(msg, 409)
            flash(msg, "error")
            return redirect(url_for("editors.summary_tab", report_id=report.id))
        report.screenshot_summary = data or None
        _touch(report)
        db.session.commit()
        return saved(report, "已儲存。", "editors.summary_tab")
    return render_template("edit_summary.html", report=report, tab="summary", summary=spec,
                           values=report_summary.values(report), max_length=report_summary.FIELD_MAX,
                           field_id=report_summary.field_id)


@bp.route("/screenshots")
def screenshots(report_id):
    report = get_report(report_id)
    sections = ScreenshotSection.query.order_by(ScreenshotSection.order).all()
    by_section = {}
    for img in report.images:
        if img.kind == "screenshot":
            by_section.setdefault(img.section_id, []).append(img)
    return render_template(
        "edit_screenshots.html", report=report, tab="screenshots", sections=sections, by_section=by_section,
        all_sections=sections,
    )


# ---------------------------------------------------------------- 截圖批次上傳（暫存區 → 確認 → 一次放入）


def _batch_report(report_id):
    report = get_report(report_id)
    d = perm.can_edit(current_user, report)
    if not d:
        abort(403 if report.editable else 409, d.reason)
    return report


@bp.route("/screenshots/batch")
def shot_batch(report_id):
    from . import shot_batch as sb

    report = get_report(report_id)
    return render_template("edit_batch.html", report=report, tab="screenshots", r=sb.review(report),
                           names=sb.suggested_names(), can_edit=perm.can_edit(current_user, report))


@bp.route("/screenshots/batch/upload", methods=["POST"])
def shot_batch_upload(report_id):
    from flask import jsonify

    from . import shot_batch as sb

    report = _batch_report(report_id)
    files = [(f.filename or "", f.read()) for f in request.files.getlist("files")]
    return jsonify(results=sb.stage(report, files, current_user))


def _apply_assignments(report, form):
    """表單上每張暫存截圖的章節選擇；選了建議的章節記為「採用建議」。回傳變更張數。"""
    from . import shot_batch as sb

    n = 0
    for k, v in form.items():
        if not (k.startswith("sec_") and k[4:].isdigit()):
            continue
        cur = ReportImage.query.filter_by(id=int(k[4:]), report_id=report.id, kind="staged").first()
        if cur and str(cur.section_id or "") != v:
            src = "suggest" if v and form.get(f"sug_{k[4:]}") == v else "manual"
            n += sb.assign(report, cur.id, int(v) if v.isdigit() else None, src)
    return n


@bp.route("/screenshots/batch/assign", methods=["POST"])
def shot_batch_assign(report_id):
    from . import shot_batch as sb

    report = _batch_report(report_id)
    f = request.form
    n = _apply_assignments(report, f)
    if f.get("remove"):
        sb.remove(report, int(f["remove"]))
        msg = "已從暫存區移除 1 張。"
    elif f.get("discard") == "1":
        for img in ReportImage.query.filter_by(report_id=report.id, kind="staged").order_by(ReportImage.id).all():
            sb.remove(report, img.id)
        msg = "已清空暫存區。"
    else:
        msg = f"已更新 {n} 張的章節。" if n else "沒有變更。"
    db.session.commit()
    flash(msg, "success")
    return redirect(url_for("editors.shot_batch", report_id=report.id))


@bp.route("/screenshots/batch/commit", methods=["POST"])
def shot_batch_commit(report_id):
    from . import shot_batch as sb

    report = _batch_report(report_id)
    _apply_assignments(report, request.form)
    db.session.commit()
    ok, msg = sb.commit(report, current_user, confirm_counts=request.form.get("confirm_counts") == "1")
    flash(msg, "success" if ok else "error")
    return redirect(url_for("editors.screenshots" if ok else "editors.shot_batch", report_id=report.id))


@bp.route("/screenshots/batch/names.csv")
def shot_batch_names(report_id):
    """建議檔名清單（Excel 可直接開啟）。"""
    from flask import Response

    from . import shot_batch as sb

    get_report(report_id)
    rows = ["章節,名稱,建議檔名,同章節第 2 張"] + [
        f'{s.code},"{s.title}",{n},{n[:-4]}_2.png' for s, n in sb.suggested_names()]
    return Response("\ufeff" + "\r\n".join(rows) + "\r\n", mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="screenshot_filenames.csv"'})

