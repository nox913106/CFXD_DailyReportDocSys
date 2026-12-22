"""日報檢查：直接用資料庫內容做一致性檢查，並與最近一份「已核准」日報比對。

規則沿用 DDoc_compare（RLY-ITO_DDoc_compare）的檢查項目，但不需要解析 PDF 或 OCR：
文件編號、表頭、頁碼、Reports Control 由系統產生，不會出錯，因此不再檢查。

嚴重度：錯誤（應退回）、警告（請確認）、提醒（參考）。
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache

from . import db
from . import summary as report_summary
from .helpers import sheet_titles
from .models import (OFFICIAL_STATUSES, AlarmSummaryRow, ChecklistItem, ChecklistResult, Report, ScreenshotSection,
                     note_says_not_launched)
from .profile import current

SEVERITY_ORDER = {"錯誤": 0, "警告": 1, "提醒": 2}
RESULT = {"N": "Normal", "W": "Warning", "F": "Failed", None: "未勾選"}

# 告警歷程只回溯一年：查詢量固定（約 365 份 × 26 筆），不會隨資料累積變慢；連續超過一年就顯示「超過 365 天」
HISTORY_DAYS = 365
LONG_RUNNING_DAYS = 30  # 持續達到這個天數就提醒
RECUR_WITHIN_DAYS = 30  # 新增告警在這段期間內曾出現過 -> 提醒「解除後又再發生」


@dataclass
class Issue:
    severity: str
    area: str
    message: str
    ref: str = ""  # 項次 / 告警序號
    obj: str = ""  # 設備 / 欄位
    a: str = ""  # 依據
    b: str = ""  # 實際
    link: str = ""  # 修正位置（endpoint 名稱，畫面上轉成連結）


@dataclass
class AlarmHistory:
    alarm: object
    since: date  # 這次連續出現的第一天
    days: int  # 持續天數（含當天）
    truncated: bool  # 連續到回溯上限，實際持續更久
    last_seen: date | None  # 上一次（中斷之前）出現的最後一天；一年內沒有則為 None
    last_doc_no: str = ""

    @property
    def is_new(self):
        return self.days == 1 and not self.truncated

    def days_ago(self, today):
        return (today - self.last_seen).days if self.last_seen else None


@dataclass
class CheckResult:
    issues: list = field(default_factory=list)
    baseline: Report | None = None
    gap_days: int = 0
    new_alarms: list = field(default_factory=list)
    cleared_alarms: list = field(default_factory=list)
    changed_alarms: list = field(default_factory=list)  # (今日, 基準, {欄位: (基準, 今日)})
    continued: int = 0
    status_changes: list = field(default_factory=list)  # (item, 基準結果, 今日結果, 基準備註, 今日備註)
    summary_diff: list = field(default_factory=list)  # (分頁, 分類, 基準 (N,W,F), 今日 (N,W,F))
    history: list = field(default_factory=list)  # AlarmHistory，依持續天數由長到短
    history_days: int = HISTORY_DAYS

    def add(self, *args, **kw):
        self.issues.append(Issue(*args, **kw))

    def counts(self):
        c = {"錯誤": 0, "警告": 0, "提醒": 0}
        for i in self.issues:
            c[i.severity] += 1
        return c

    def sorted_issues(self):
        return sorted(self.issues, key=lambda i: SEVERITY_ORDER[i.severity])


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip()).lower()


_KEY_RE = re.compile(r"[^0-9a-z]")


@lru_cache(maxsize=65536)
def _key(s):
    # 戰情室與送審檢查會對同一批字串反覆比對（告警 × 異常項目）：結果只取決於字串本身，快取起來
    return _KEY_RE.sub("", (s or "").lower())


def _alarm_key(row):
    # 同一設備、同一項次可能有多筆告警（例如 6.1 IPSec Tunnel 與 SD WAN），要連同 Description 一起比對
    return (_key(row.category), (row.item or "").strip(), _key(row.device_name), _key(row.description))


def _pair_alarms(today, base):
    """今天與基準日報的告警逐筆配對：(配對 [(今日, 基準)], 新增, 解除)。
    1. 分類、項次、設備、說明都相同（同一內容有多筆時逐筆配對）；
    2. 剩下的只有「同一設備、說明幾乎相同」（打字差異、大小寫、標點、多一兩個字）才算同一筆延續。
       說明是檢查子項目名稱（Syslog、IPSec Tunnel、SD WAN…），同一設備不同子項目一定是不同的告警，
       例如同一台 UTM 今天多了 IPSec Tunnel、前一份的 Syslog 解除，必須算新增 + 解除，不能互相抵銷。"""
    from difflib import SequenceMatcher

    left, right, pairs = list(today), list(base), []
    by_key = {}
    for b in right:
        by_key.setdefault(_alarm_key(b), []).append(b)
    for a in list(left):
        lst = by_key.get(_alarm_key(a))
        if lst:
            b = lst.pop(0)
            pairs.append((a, b))
            left.remove(a)
            right.remove(b)

    def sim(a, b):
        return SequenceMatcher(None, _norm(a.description), _norm(b.description)).ratio()

    cands = []
    for a in left:
        for b in right:
            if _key(a.device_name) and _key(a.device_name) == _key(b.device_name):
                score = sim(a, b)
                if score >= 0.85:
                    same_item = (a.item or "").strip() == (b.item or "").strip()
                    cands.append((score + (1 if same_item else 0), id(a), id(b), a, b))
    for _, _, _, a, b in sorted(cands, key=lambda c: -c[0]):
        if a in left and b in right:
            pairs.append((a, b))
            left.remove(a)
            right.remove(b)
    return pairs, left, right


def baseline_for(report):
    """比對基準：日期早於本日報、最近一份已核准的日報。"""
    return (
        Report.query.filter(Report.report_date < report.report_date, Report.status.in_(OFFICIAL_STATUSES))
        .order_by(Report.report_date.desc())
        .first()
    )


def _results(report):
    rows = (
        report.results.join(ChecklistItem)
        .with_entities(ChecklistResult, ChecklistItem)
        .order_by(ChecklistItem.sheet, ChecklistItem.order)
        .all()
    )
    return [(res, item) for res, item in rows]


def run_checks(report, history=True):
    """history=False 時不計算告警歷程（待審清單只顯示錯誤 / 警告數，不需要）。
    規則依文件格式設定檔（checks、report.narrative / alarm_counts、records.shift、ocr.enabled）。"""
    P = current()
    r = CheckResult()
    results = _results(report)
    alarms = list(report.alarm_rows)

    _check_checklist(r, results)
    _check_alarm_table(r, alarms)
    _check_alarm_vs_checklist(r, results, alarms)
    _check_alarm_counts(r, report, alarms, results)
    _check_records(r, report)
    _check_basic(r, report)
    _check_screenshots(r, report)
    if P.ocr.enabled:
        _check_screenshot_clocks(r, report)

    base = baseline_for(report)
    r.baseline = base
    if base is None:
        r.add("提醒", "跨日比對", "沒有日期較早的已核准日報，無法做跨日比對")
    else:
        r.gap_days = (report.report_date - base.report_date).days
        if r.gap_days > 1:
            r.add("提醒", "跨日比對", f"比對對象是 {base.report_date} 的日報，中間有 {r.gap_days - 1} 天沒有已核准日報",
                  obj=base.doc_no)
        _compare(r, report, results, alarms, base)
    if history and alarms:
        _alarm_history(r, report, alarms)
    return r


# ---------------------------------------------------------------- 單份日報


def _check_checklist(r, results):
    for res, item in results:
        obj = f"{item.device_name} {item.status_type}".strip()
        if res.result is None:
            r.add("錯誤", "勾選缺項", "Normal / Warning / Failed 都沒有勾選", ref=item.item_no, obj=obj,
                  link=f"checklist:{item.sheet}")
        elif res.result in ("W", "F") and not (res.note or "").strip():
            r.add("警告", "備註缺漏", f"勾選 {RESULT[res.result]} 但 Note 空白", ref=item.item_no, obj=obj,
                  a=f"勾選「{RESULT[res.result]}」", b="Note「(空白)」", link=f"checklist:{item.sheet}")
        if not res.not_launched and note_says_not_launched(res.note):
            r.add("警告", "未上線未勾", "Note 寫 Not officially launched，但沒有勾「未上線」；"
                  "戰情室會把這一項當成異常（勾 Normal 時則不會列在已知狀態）", ref=item.item_no, obj=obj,
                  a="「未上線」未勾", b=f"Note「{(res.note or '').strip()[:80]}」", link=f"checklist:{item.sheet}")


def _check_alarm_table(r, alarms):
    seen = defaultdict(list)
    for i, a in enumerate(alarms, 1):
        ref, obj = f"告警#{i}", f"{a.device_name} {a.description}".strip()
        if not (a.reason or "").strip():
            r.add("錯誤", "告警表", "缺 Reason", ref=ref, obj=obj, link="alarms")
        if not (a.category or "").strip() or not (a.device_name or "").strip():
            r.add("錯誤", "告警表", "缺 Alarm Category 或 Device Name", ref=ref, obj=obj, link="alarms")
        seen[(_key(a.device_name), _key(a.description), (a.item or "").strip())].append(i)
    for nos in seen.values():
        if len(nos) > 1:
            first = alarms[nos[0] - 1]
            r.add("警告", "告警表", f"Alarm Summary 重複項目 ×{len(nos)}", ref=", ".join(f"告警#{n}" for n in nos),
                  obj=f"{first.device_name} {first.description}", link="alarms")


def _match(alarm, item, categories=None):
    """告警列對應到哪個檢查項目。設備名稱可能在 Device Name 或 Device Type 欄（Software 頁），
    項次可能寫細項（1.1）或大項編號（1）。categories：{工作表: 告警分類}，預設取文件格式設定檔（戰情室也用）。"""
    if categories is None:
        categories = current().alarm_categories()
    if _key(alarm.category) != _key(categories.get(item.sheet, "")):
        return False
    dev = _key(alarm.device_name)
    devices = {_key(item.device_name), _key(item.device_type)} - {""}
    dev_ok = not dev or dev in devices or any(dev in d and len(dev) > 5 for d in devices)
    if not dev_ok:
        return False
    it = (alarm.item or "").strip()
    desc = _key(alarm.description)
    desc_ok = bool(desc) and desc in (_key(item.status_type), _key(item.description))
    if it and it == item.item_no:
        return True
    if it and it == (item.no or "").strip():
        return desc_ok or not desc
    return desc_ok


def _check_alarm_vs_checklist(r, results, alarms):
    """Alarm Summary 必須與檢查表的 Warning / Failed 勾選一一對應（雙向）。"""
    abnormal = [(res, item) for res, item in results if res.result in ("W", "F")]
    categories = current().alarm_categories()
    equivalents = _equivalents()
    matched = set()
    for i, a in enumerate(alarms, 1):
        hits = [k for k, (_, item) in enumerate(abnormal) if _match(a, item, categories)]
        ref, obj = f"告警#{i}", f"{a.device_name} {a.description}".strip()
        if not hits:
            r.add("錯誤", "告警 vs 勾選", "Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選",
                  ref=ref, obj=obj, a=f"Reason「{a.reason or ''}」", b="檢查表「找不到 / 已勾 Normal」", link="alarms")
            continue
        matched.update(hits)
        res, item = abnormal[hits[0]]
        note, reason = _same_words(_norm(res.note), equivalents), _same_words(_norm(a.reason), equivalents)
        if note and note != reason:
            if reason and (reason in note or note in reason):
                r.add("提醒", "告警 vs 備註", "告警 Reason 與檢查表 Note 部分相同（其中一方多了補充說明）", ref=ref, obj=obj,
                      a=f"Reason「{a.reason or ''}」", b=f"檢查表 Note「{res.note}」", link="alarms")
            else:
                r.add("警告", "告警 vs 備註", "告警 Reason 與檢查表 Note 不一致", ref=ref, obj=obj,
                      a=f"Reason「{a.reason or ''}」", b=f"檢查表 Note「{res.note}」", link="alarms")
    for k, (res, item) in enumerate(abnormal):
        if k not in matched:
            r.add("錯誤", "勾選 vs 告警", "檢查表勾選 Warning/Failed，但 Alarm Summary 沒有列出", ref=item.item_no,
                  obj=f"{item.device_name} {item.status_type}".strip(),
                  a=f"勾選「{RESULT[res.result]}」 Note「{res.note or '(空白)'}」", b="Alarm Summary「沒有」",
                  link="alarms")


def _equivalents():
    """設定檔 checks.equivalent_words（例如 [["offline", "down"]]）→ [(同義詞的正規表示式, 代表詞)]；空的時候不做任何替換。"""
    out = []
    for group in current().checks.equivalent_words:
        words = [_norm(w) for w in group]
        out.append((re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
                               + r")\b"), words[0]))
    return out


def _same_words(text, equivalents):
    """把同義詞換成同一個詞，再比較告警 Reason 與檢查表 Note。"""
    for pattern, word in equivalents:
        text = pattern.sub(word, text)
    return text


def _check_alarm_counts(r, report, alarms, results):
    P = current()
    if P.checks.alarm_total_rule == "wf_equals_rows":
        wf = sum(1 for res, _ in results if res.result in ("W", "F"))
        if wf != len(alarms):
            r.add("錯誤", "告警數量", f"Warning + Failed 勾選數（{wf}）與 Alarm Summary 項數（{len(alarms)}）不符",
                  a=f"Warning + Failed 勾選 {wf} 項", b=f"Alarm Summary {len(alarms)} 項", link="alarms")
        return
    new, known, false = report.alarm_new or 0, report.alarm_known or 0, report.alarm_false or 0
    if new + known + false != len(alarms):
        r.add("錯誤", "告警數量", "告警計數與 Alarm Summary 項數不符", obj=P.ui.section_titles.get("s4", ""),
              a=f"New+Known+False = {new}+{known}+{false} = {new + known + false}", b=f"Alarm Summary {len(alarms)} 項",
              link="alarms")
    flagged = sum(1 for a in alarms if (a.false_alarm or "").upper() == "Y")
    if flagged != false:
        r.add("錯誤", "告警數量", "False Alarm 計數與表中標 Y 的數量不符", a=f"False Alarm「{false}」",
              b=f"表中標 Y {flagged} 項", link="alarms")
    if new > 0 and not report.true_alarms:
        r.add("錯誤", "True Alarm", "有 New Alarm，但 True Alarm Record 為 N/A", a=f"New Alarm「{new}」",
              b="True Alarm Record「N/A」", link="alarms")


def _check_records(r, report):
    P = current()
    if P.checks.record_check == "fields":
        _check_record_fields(r, report, P)
        return
    says_none = bool(P.checks.no_issue_re.search(report.inspection_summary or ""))
    if says_none and report.issues:
        r.add("錯誤", "Inspection Record", "說明寫沒有問題記錄，但 Issue Record 有資料",
              a=f"說明「{report.inspection_summary}」", b=f"Issue Record {len(report.issues)} 筆", link="records")
    elif not says_none and not report.issues:
        r.add("警告", "Inspection Record", "說明沒有寫「無問題記錄」，但 Issue Record 是 N/A",
              a=f"說明「{report.inspection_summary}」", b="Issue Record「N/A」", link="records")
    says_none = bool(P.checks.no_onsite_re.search(report.onsite_summary or ""))
    has = bool(report.onsite_records or report.system_updates)
    if says_none and has:
        r.add("錯誤", "On-site Record", "說明寫沒有現場作業 / 系統更新，但記錄有資料",
              a=f"說明「{report.onsite_summary}」",
              b=f"On-site {len(report.onsite_records)} 筆、System Update {len(report.system_updates)} 筆", link="records")
    elif not says_none and not has:
        r.add("警告", "On-site Record", "說明沒有寫「無現場作業」，但記錄是 N/A", a=f"說明「{report.onsite_summary}」",
              b="On-site / System Update「N/A」", link="records")


def _blank(v):
    return not str(v or "").strip() or str(v).strip().upper() == "N/A"


def _check_record_fields(r, report, P):
    """沒有說明文字的格式（record_check = "fields"）：每筆記錄以主要欄位為準，要嘛整筆空白（N/A），
    要嘛主要欄位有填；主要欄位空白但其他欄位有資料 -> 錯誤。"""
    for block, rows in ((P.records.issue, report.issues), (P.records.onsite, report.onsite_records),
                        (P.records.system_update, report.system_updates)):
        main = block.main_field
        section = (block.section_title or "").strip()
        others = [f for f in block.text_fields() if f is not main]
        for n, rec in enumerate(rows, 1):
            if _blank(getattr(rec, main.key)) and any(not _blank(getattr(rec, f.key)) for f in others):
                r.add("錯誤", section, f"{section} 主要欄位空白", ref=f"第{n}筆", obj=main.label,
                      a=f"{main.label}「{(getattr(rec, main.key) or '').strip() or '(空白)'}」",
                      b="其他欄位有資料", link="records")


def _shift_value(report, value):
    if value == "author":
        return report.author_name or ""
    if value == "approver":
        return report.approver_name or ""
    return getattr(report, value) or ""


def _check_basic(r, report):
    """值班 / 文件資訊欄位：records.shift.rows 的 required 決定嚴重度；
    核准人另由 checks.approver_required 檢查（同一欄位不重複列出）。"""
    P = current()
    shift = P.records.shift
    area = shift.section_title.strip()
    for row in shift.rows:
        if not row.required or row.value == "approver":
            continue
        if not _shift_value(report, row.value).strip():
            r.add(row.required, area, f"{row.label} 空白", link="basic")
    if not report.approver_id and not (report.approver_name or "").strip():
        r.add(P.checks.approver_required, "核准人", "未指定核准人（文件 Approval 欄會是空白）", link="basic")


def _check_screenshots(r, report):
    with_images = {i.section_id for i in report.images if i.kind == "screenshot"}
    sections = ScreenshotSection.query.order_by(ScreenshotSection.order).all()
    # 有子章節的大章節本身不放圖
    parents = {s.code.split(".")[0] for s in sections if "." in s.code} - set(current().screenshots.image_sections)
    missing = [s for s in sections if s.id not in with_images and not (s.level == 1 and s.code in parents)]
    if missing:
        r.add("警告", "截圖", f"{len(missing)} 個章節沒有上傳截圖", obj="、".join(f"{s.code} {s.title}" for s in missing[:12])
              + ("…" if len(missing) > 12 else ""), link="screenshots")
    if empty := report_summary.missing(report):
        title = report_summary.spec().title
        r.add("警告", "截圖", f"{len(empty)} 個 {title} 項目沒有填寫", obj="、".join(empty[:12])
              + ("…" if len(empty) > 12 else ""), link="summary_tab")


def _check_screenshot_clocks(r, report):
    """截圖系統日期（OCR）必須是文件日期。這是確認截圖確實是當天畫面的唯一依據。"""
    from .ocr import clock_of, status_for

    doc = report.report_date.isoformat()
    sections = {s.id: s for s in ScreenshotSection.query}
    shots = sorted((i for i in report.images if i.kind == "screenshot"),
                   key=lambda i: (sections[i.section_id].order if i.section_id in sections else 0, i.order, i.id))
    waiting, failed, merged = [], [], {}
    for n, img in enumerate(shots, 1):
        sec = sections.get(img.section_id)
        obj = f"{sec.code} {sec.title}" if sec else ""
        st, _ = status_for(img, doc)
        rec = clock_of(img) or {}
        ref = f"第{n}張"
        if st in ("pending", "running"):
            waiting.append(img)
        elif st == "error":
            failed.append(obj)
        elif st == "mismatch":
            r.add("錯誤", "截圖日期", "截圖系統日期與文件日期不同", ref=ref, obj=obj, a=f"文件日期「{doc}」",
                  b=f"截圖「{', '.join(rec.get('dates', []))} {rec.get('time', '')}」", link="screenshots")
        elif st == "ok" and len(rec.get("dates", [])) > 1:
            r.add("提醒", "截圖日期", "時鐘區域讀到多個日期，請人工確認", ref=ref, obj=obj,
                  b=f"「{', '.join(rec['dates'])}」", link="screenshots")
        elif st == "unreadable":
            txt = " / ".join(t for t in rec.get("ocr", {}).values() if t.strip())
            r.add("警告", "截圖日期", "截圖上有日期，但 OCR 無法辨識，請人工看圖確認", ref=ref, obj=obj,
                  a=f"文件日期「{doc}」", b=f"OCR 讀到「{txt[:80]}」", link="screenshots")
        elif st in ("time_only", "no_clock"):
            merged.setdefault((st, obj), []).append(rec.get("time", ""))
    for (st, obj), times in merged.items():
        msg = ("截圖畫面只顯示時間、沒有日期（不是辨識失敗），無法驗證截圖日期" if st == "time_only"
               else "截圖畫面沒有時鐘（全螢幕或裁切畫面，不是辨識失敗），無法驗證截圖日期")
        ts = sorted(t for t in times if t)
        r.add("提醒", "截圖日期", msg, ref=f"{len(times)} 張", obj=obj,
              b=(f"時間「{ts[0]}」" if len(set(ts)) == 1 else f"時間「{ts[0]} → {ts[-1]}」") if ts else "")
    if waiting:
        r.add("警告", "截圖日期", f"{len(waiting)} 張截圖尚未完成日期辨識，結果出來前無法確認截圖日期",
              b="OCR 背景服務處理中（約每張 1–2 秒）", link="screenshots")
    if failed:
        r.add("警告", "截圖日期", f"{len(failed)} 張截圖辨識失敗，請重新辨識或人工確認",
              obj="、".join(sorted(set(failed))[:6]), link="screenshots")


# ---------------------------------------------------------------- 跨日比對


def _compare(r, report, results, alarms, base):
    pairs, new, cleared = _pair_alarms(alarms, list(base.alarm_rows))
    for a, b in pairs:
        diff = {f: (getattr(b, f) or "", getattr(a, f) or "") for f in ("description", "reason", "false_alarm", "note")
                if _norm(getattr(a, f)) != _norm(getattr(b, f))}
        if diff:
            r.changed_alarms.append((a, b, diff))
        r.continued += 1
    r.new_alarms, r.cleared_alarms = new, cleared

    counts = current().report.alarm_counts  # 不計 New / Known / False 的格式不比對數量
    if counts and (report.alarm_new or 0) != len(r.new_alarms):
        listed = "、".join(f"{x.device_name} {x.description}".strip() for x in r.new_alarms[:6])
        r.add("錯誤", "跨日比對", "New Alarm 數與實際新增的告警數不同", obj="New Alarm",
              a=f"與 {base.report_date} 比對，實際新增 {len(r.new_alarms)} 項" + (f"：{listed}" if listed else ""),
              b=f"填寫「{report.alarm_new or 0}」", link="alarms")
    if counts and (report.alarm_false or 0) == 0 and (report.alarm_known or 0) != r.continued:
        r.add("錯誤", "跨日比對", "Known Alarm 數與延續自前一份日報的告警數不同", obj="Known Alarm",
              a=f"延續 {r.continued} 項", b=f"填寫「{report.alarm_known or 0}」", link="alarms")
    if r.cleared_alarms:
        r.add("提醒", "跨日比對", f"{len(r.cleared_alarms)} 項告警已解除（前一份有、這份沒有），請確認確實已排除",
              obj="、".join(f"{b.device_name} {b.description}" for b in r.cleared_alarms[:6]))

    # 檢查結果變化
    base_res = {item_id: (res, note) for item_id, res, note in base.results.with_entities(
        ChecklistResult.item_id, ChecklistResult.result, ChecklistResult.note)}
    for res, item in results:
        old = base_res.get(item.id)
        if old and (old[0] != res.result or _norm(old[1]) != _norm(res.note)):
            r.status_changes.append((item, old[0], res.result, old[1] or "", res.note or ""))

    # 分類統計變化
    def stats(rows):
        out = defaultdict(lambda: [0, 0, 0])
        for item, val in rows:
            if val in ("N", "W", "F"):
                out[(item.sheet, item.category or "")]["NWF".index(val)] += 1
        return out

    by_id = {item.id: item for _, item in results}
    today = stats((item, res.result) for res, item in results)
    before = stats((by_id[i], v[0]) for i, v in base_res.items() if i in by_id)
    titles = sheet_titles()
    order = list(titles)
    keys = [k for k in set(today) | set(before) if k[0] in titles]  # 設定檔沒有的工作表不比對
    for k in sorted(keys, key=lambda k: (order.index(k[0]), k[1])):
        if tuple(today[k]) != tuple(before[k]):
            r.summary_diff.append((titles[k[0]], k[1] or "（整頁）", tuple(before[k]), tuple(today[k])))


# ---------------------------------------------------------------- 告警歷程


def alarm_history(report, alarms, days=HISTORY_DAYS):
    """每筆告警已連續出現多少天、上一次出現是什麼時候。

    只看日期早於本日報、且在回溯期間內的「已核准」日報，固定兩次查詢：
    日期清單一次、告警鍵一次（report_date 有唯一索引，alarm_summary_row.report_id 有索引）。
    沒有已核准日報的日子（假日沒寫、還在審核）不會中斷連續天數。
    """
    start = report.report_date - timedelta(days=days)
    approved = (Report.status.in_(OFFICIAL_STATUSES), Report.report_date < report.report_date, Report.report_date >= start)
    docs = dict(db.session.query(Report.report_date, Report.doc_no).filter(*approved).all())
    dates = sorted(docs, reverse=True)
    seen = defaultdict(set)
    rows = (db.session.query(Report.report_date, AlarmSummaryRow.category, AlarmSummaryRow.item,
                             AlarmSummaryRow.device_name, AlarmSummaryRow.description)
            .join(Report, Report.id == AlarmSummaryRow.report_id).filter(*approved))
    for d, cat, item, dev, desc in rows:
        seen[(_key(cat), (item or "").strip(), _key(dev), _key(desc))].add(d)
    older = dates and db.session.query(
        Report.query.filter(Report.status.in_(OFFICIAL_STATUSES), Report.report_date < start).exists()).scalar()

    out = []
    for a in alarms:
        ds = seen.get(_alarm_key(a), set())
        since, i = report.report_date, 0
        while i < len(dates) and dates[i] in ds:
            since = dates[i]
            i += 1
        last = next((d for d in dates[i:] if d in ds), None)
        out.append(AlarmHistory(a, since, (report.report_date - since).days + 1,
                                truncated=bool(i and i == len(dates) and older), last_seen=last,
                                last_doc_no=docs.get(last, "")))
    out.sort(key=lambda h: (not h.truncated, -h.days, h.alarm.order or 0))
    return out


def _desc(a):
    return " ".join(x for x in (a.device_name, a.item, a.description) if x)


def _alarm_history(r, report, alarms):
    r.history = alarm_history(report, alarms)
    today = report.report_date
    long = [h for h in r.history if h.truncated or h.days >= LONG_RUNNING_DAYS]
    if long:
        r.add("提醒", "告警歷程", f"{len(long)} 項告警已連續出現 {LONG_RUNNING_DAYS} 天以上，請確認仍在追蹤處理",
              obj="、".join(f"{_desc(h.alarm)}（{'超過 365' if h.truncated else h.days} 天）" for h in long[:6])
              + ("…" if len(long) > 6 else ""), link="alarms")
    recur = [h for h in r.history if h.is_new and h.last_seen and h.days_ago(today) <= RECUR_WITHIN_DAYS]
    if recur:
        r.add("提醒", "告警歷程", f"{len(recur)} 項新增告警在 {RECUR_WITHIN_DAYS} 天內曾出現過（解除後又再發生），"
              "請確認是否為同一問題反覆發生",
              obj="、".join(f"{_desc(h.alarm)}（上次 {h.last_seen}）" for h in recur[:6])
              + ("…" if len(recur) > 6 else ""), link="alarms")
