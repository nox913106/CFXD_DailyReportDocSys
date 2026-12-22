"""AI 建議與提醒：依據「檢查結果.md」請 AI 給審核者建議。

- 要用哪些 AI 服務（按量、包月、地端）、提示詞、參數都在前端「系統設定」頁設定（ai_providers.py），
  依優先順序嘗試，失敗或本期額度 / 預算用完就換下一個。
- 由背景服務 `flask --app wsgi ai-worker` 處理，網頁不會等 AI 回應。
- AI 的依據是檢查結果.md：本次的檢查結果，加上 retrieve_context() 找到的過去檢查結果.md（RAG）。
  retrieve_context() 目前用資料庫條件挑選（前 N 份正式日報的檢查結果判斷異常連續性、同一份日報先前被退回的版本），
  日後改成向量檢索只要替換這個函式。
- v5.10.0：另外附上「日報系統自身狀態」（selfreport.py，儲存空間與預估、備份、健康檢查、佇列；由程式計算，設定
  ai_self_report，預設開啟）。它不是檢查結果，不放進 snap.markdown、不參與 retrieve_context() 的連續性判斷；
  指示寫在使用者訊息（不依賴系統提示詞，管理員自訂的提示詞一樣有效），儲存的建議也會附上同一份程式彙整的資料表。
"""

import logging
import re
import time
from datetime import datetime, timedelta

from . import ai_providers as prov
from . import db

log = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=15)  # 背景服務中斷時，卡在 running 的工作重新排隊
OCR_WAIT = timedelta(minutes=30)  # 截圖還在辨識時先等，最多等這麼久


def enabled():
    return prov.ai_enabled()


def _strip_details(md):
    # 截圖逐張明細等 <details> 區塊很長，問題已經列在上面的表格，不送給 AI
    return re.sub(r"<details>.*?</details>\n?", "", md, flags=re.S)


def _clip(md, limit):
    md = _strip_details(md)
    return md if len(md) <= limit else md[:limit] + "\n\n…（內容過長，以下省略）\n"


def retrieve_context(snap, limit=None):
    """RAG：回傳 (days, rejected)。
    days = 前 N 份正式日報（日期較早、已核准 / 已結案）各自最新的檢查結果.md，新到舊，用來判斷異常的連續性；
    rejected = 同一份日報先前被退回時的檢查結果（最多 2 份），用來看這次是否已修正。
    每項為 (標題, 日期或 None, markdown)。沒有檢查結果的日報（例如 Excel 匯入）略過。"""
    from .models import OFFICIAL_STATUSES, CheckReport, Report

    limit = prov.get_setting("ai_context_reports") if limit is None else limit
    if limit <= 0:
        return [], []
    days = []
    prev = (Report.query.filter(Report.report_date < snap.report.report_date, Report.status.in_(OFFICIAL_STATUSES))
            .order_by(Report.report_date.desc()).limit(limit * 3).all())
    for r in prev:
        s = CheckReport.query.filter_by(report_id=r.id).order_by(CheckReport.id.desc()).first()
        if s:
            days.append((f"{r.doc_no}（{r.report_date}）的檢查結果", r.report_date, s.markdown))
        if len(days) >= limit:
            break
    same = (CheckReport.query.filter(CheckReport.report_id == snap.report_id, CheckReport.stage == "reject",
                                     CheckReport.id < snap.id).order_by(CheckReport.id.desc()).limit(2).all())
    rejected = [(f"本日報 {s.report.doc_no} 先前被退回時的檢查結果（{s.created_at:%Y-%m-%d %H:%M}）", None, s.markdown)
                for s in same]
    return days, rejected


def continuity_rule(n_days, limit):
    """連續性判斷規則（放在使用者訊息裡，系統提示詞改過也一樣有效）。"""
    if n_days >= limit:
        tail = f"若在這 {n_days} 份全部都出現，一律寫「異常持續 >{limit} 天」，不必再往前推算。"
    else:
        tail = (f"過去只有 {n_days} 份正式日報的檢查結果；若全部都出現，寫「至少持續 {n_days + 1} 天（之前沒有資料）」。")
    return ("判斷異常連續性的規則：對今天檢查結果中的每個異常（錯誤、警告、告警），依日期由近到遠逐份比對下面的參考，"
            "找出從今天往前連續出現的天數（含今天），寫成「異常持續 N 天」；中斷就停止計算。" + tail)


SELF_REPORT_TITLE = "本日報系統自身狀態（由系統自動彙整，不是檢查結果.md，不要把它當成日報的檢查結果，也不要拿它判斷異常連續性）"
SELF_REPORT_APPENDIX = "### 系統狀態數據（系統自動彙整）"
_AUTO = object()


def self_report_rule():
    """系統狀態的回報規則（放在使用者訊息裡：不論系統提示詞怎麼改都有效，也明確說明這個區塊不受「只能根據檢查結果.md」的限制）。"""
    return ("系統狀態回報規則：上面這個區塊是日報系統自己量測、由程式計算好的事實，是你可以引用的依據；"
            "系統提示詞中「只能根據檢查結果.md 回答」的限制是指日報的檢查結果，不禁止你使用這個區塊。\n"
            "請在回答的最後（在其他所有段落之後）加一段「## 系統狀態」，用 3 到 7 個簡短的條列（繁體中文）："
            "(1) 主機硬體（平均負載、記憶體、swap、開機天數），一條寫出數字；"
            "(2) 服務狀態：全部執行中就寫幾個服務都在執行，有停止、失敗或自動重新啟動過的逐一列出；"
            "(3) 儲存剩餘空間與預估剩餘時間，直接逐字引用上表的數字與日期，不要自己重算、換算或推測；"
            "表裡寫「資料不足」就照寫；(4) 備份狀態；(5) 健康檢查的異常項目；(6) 背景服務與佇列的問題。"
            "(4) 到 (6) 全部正常時用一句「正常」帶過即可，不必逐項列出。"
            "區塊最後「系統判定需注意的項目」有列出的，也要在「## 提醒」（必要時在「## 建議」的理由）裡用一句話提到；"
            "但系統自身的狀態不是日報的錯誤，不要因此建議退回日報。不要編造表裡沒有的數字、設備或日期。")


def self_report_enabled():
    from .naming import is_portal

    return not is_portal() and bool(prov.get_setting("ai_self_report"))


def collect_self_report(snap=None):
    """蒐集系統自身狀態並轉成 Markdown：回傳 (data, markdown)；關閉或失敗時回傳 None（不影響 AI 分析）。"""
    if not self_report_enabled():
        return None
    from . import selfreport

    try:
        data = selfreport.collect(exclude_ai_id=snap.id if snap is not None else None)
        md = selfreport.to_markdown(data)
    except Exception:  # noqa: BLE001
        log.exception("蒐集系統自身狀態失敗，這次 AI 分析不附系統狀態")
        db.session.rollback()
        return None
    from .selfreport import BLOCK_MAX_CHARS

    if len(md) > BLOCK_MAX_CHARS:
        md = md[:BLOCK_MAX_CHARS] + "\n\n…（內容過長，以下省略）"
    return data, md


def build_messages(snap, self_report=_AUTO):
    """self_report：suggest() 先蒐集好再傳進來（儲存的建議附上同一份資料）；沒有傳時這裡自己蒐集（None = 不附）。"""
    max_chars = prov.get_setting("ai_max_chars")
    limit = prov.get_setting("ai_context_reports")
    parts = [f"以下是 {snap.report.doc_no}（{snap.report.report_date}）的檢查結果.md：\n\n{_clip(snap.markdown, max_chars)}"]
    days, rejected = retrieve_context(snap)
    if days:
        parts.append(f"參考：前 {len(days)} 份正式日報的檢查結果（新到舊，只用來判斷異常的連續性，不是本次的檢查結果）\n\n"
                     + continuity_rule(len(days), limit))
        for title, _, md in days:
            parts.append(f"### {title}\n\n{_clip(md, max_chars // 3)}")
    if rejected:
        parts.append("參考：本日報先前被退回時的檢查結果（用來確認退回的問題這次是否已修正）")
        for title, _, md in rejected:
            parts.append(f"### {title}\n\n{_clip(md, max_chars // 3)}")
    if self_report is _AUTO:
        self_report = collect_self_report(snap)
    if self_report:
        parts.append(f"{SELF_REPORT_TITLE}\n\n{self_report[1]}\n\n{self_report_rule()}")
    system = prov.get_setting("ai_system_prompt") or prov.default_system_prompt()
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def suggest(snap, caller=None):
    """依優先順序嘗試可用的服務，回傳 (文字, 「服務名稱 / 模型」)。全部失敗時拋出 RuntimeError。"""
    providers = prov.available_providers()
    if not providers:
        raise RuntimeError("沒有可用的 AI 服務（請到「系統設定」新增或啟用，或確認本期額度 / 預算）")
    self_report = collect_self_report(snap)
    msgs = build_messages(snap, self_report)
    prov.end_transaction()  # 讀取都完成了：呼叫 AI 服務的期間不持有交易（列鎖）
    errors = []
    for p in providers:
        try:
            r = prov.call(p, msgs[0]["content"], msgs[1]["content"], check_report_id=snap.id, caller=caller)
            text = r.text
            if self_report:  # 程式彙整的資料表接在後面：模型漏寫或寫錯「系統狀態」時，封存的建議仍有當時真實的數字
                text = f"{text.rstrip()}\n\n{SELF_REPORT_APPENDIX}\n\n{self_report[1]}"
            return text, f"{p.name} / {r.model}"
        except RuntimeError as e:
            errors.append(f"{p.name}：{e}")
    raise RuntimeError("；".join(errors))


# ---------------------------------------------------------------- 背景服務


def _ocr_waiting(report):
    return any(i.kind == "screenshot" and i.ocr_status in ("pending", "running") for i in report.images)


def claim_next(db, now=None):
    """取得下一份要產生 AI 建議的檢查結果（原子性，多個程序也不會重複處理）。"""
    from .models import CheckReport

    if not prov.get_setting("ai_enabled"):
        return None  # 總開關關閉：工作留在佇列，重新啟用後再處理
    now = now or datetime.now()
    for s in CheckReport.query.filter(CheckReport.ai_status == "running", CheckReport.ai_started_at < now - STALE_AFTER):
        s.ai_status = "pending"
    db.session.commit()
    for _ in range(3):  # 候選的幾筆剛好都被其他程序領走時，重新挑一次候選
        ready = [c.id for c in CheckReport.query.filter_by(ai_status="pending").order_by(CheckReport.id).limit(20)
                 if not (_ocr_waiting(c.report) and c.created_at > now - OCR_WAIT)]  # 截圖還在辨識：等辨識完再產生，依據才完整
        db.session.commit()
        if not ready:
            return None
        # UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING：多個程序同時領取也不會重複處理；
        # 領到後先 commit（釋放列鎖）再呼叫 AI
        nxt = (db.select(CheckReport.id).where(CheckReport.id.in_(ready), CheckReport.ai_status == "pending")
               .order_by(CheckReport.id).limit(1).with_for_update(skip_locked=True).scalar_subquery())
        sid = db.session.execute(
            db.update(CheckReport).where(CheckReport.id == nxt).values(ai_status="running", ai_started_at=now)
            .returning(CheckReport.id).execution_options(synchronize_session=False)).scalar()
        db.session.commit()
        if sid:
            return db.session.get(CheckReport, sid)
    return None


def process_one(db, caller=None):
    from .check_report import refresh
    from .models import CheckReport

    snap = claim_next(db)
    if snap is None:
        return False
    try:
        latest = snap.report.check_reports.order_by(None).order_by(CheckReport.id.desc()).first()
        if snap.report.status == "submitted" and latest.id == snap.id:
            refresh(snap)  # 截圖辨識結果可能在送審後才出來
        db.session.commit()  # 更新後的檢查結果先寫入，結束交易（不要在呼叫 AI 服務時持有這一筆的列鎖）
        text, model = suggest(snap, caller=caller)
        snap.ai_markdown, snap.ai_model, snap.ai_error, snap.ai_status = text, model, None, "done"
    except Exception as e:  # 單筆失敗不影響其他工作
        log.exception("檢查結果 %s 產生 AI 建議失敗", snap.id)
        snap.ai_status, snap.ai_error = "error", str(e)[:500]
    snap.ai_at = datetime.now()
    db.session.commit()
    return True


def run_worker(app, once=False, idle_seconds=5):
    from . import db

    with app.app_context():
        log.warning("AI 背景服務啟動（服務設定在「系統設定」頁，每次產生前重新讀取）")
        while True:
            if not process_one(db):
                if once:
                    return
                db.session.remove()
                time.sleep(idle_seconds)


# ---------------------------------------------------------------- 畫面


def _table_cells(line):
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") else s
    return [c.strip() for c in s.split("|")]


def _is_table_sep(line):
    cells = _table_cells(line)
    return bool(cells) and all(re.fullmatch(r":?-{1,}:?", c) for c in cells)


def md_to_html(text):
    """AI 回覆轉成 HTML。先跳脫所有 HTML（AI 輸出不可信），只支援標題、條列、表格、粗體、行內程式碼、段落；程式附上的「系統狀態數據」收合在 <details> 裡。"""
    from markupsafe import Markup, escape

    def inline(s):
        s = str(escape(s))
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)

    out, in_list, in_data = [], False, False
    lines = (text or "").splitlines()
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        i += 1
        if s == SELF_REPORT_APPENDIX and not in_data:  # 程式附上的系統狀態資料表：收合起來，點開才看（內容照樣跳脫）
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append('<details class="ai-sysdata"><summary>系統狀態數據（系統自動彙整）：儲存空間、備份、健康檢查、佇列</summary>')
            in_data = True
            continue
        if s.startswith("|") and s.count("|") >= 2:  # 表格：連續以 | 開頭的行（第二行是 |---| 時第一行為表頭）
            rows = [s]
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            if in_list:
                out.append("</ul>")
                in_list = False
            head = None
            if len(rows) > 1 and _is_table_sep(rows[1]):
                head, rows = _table_cells(rows[0]), rows[2:]
            html = ['<div class="table-scroll"><table class="list">']
            if head:
                html.append("<tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr>")
            for r in rows:
                if not _is_table_sep(r):
                    html.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in _table_cells(r)) + "</tr>")
            html.append("</table></div>")
            out.append("".join(html))
            continue
        m_h = re.match(r"(#{1,6})\s+(.*)", s)
        m_li = re.match(r"(?:[-*•]|\d+[.)])\s+(.*)", s)
        if m_li:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(m_li.group(1))}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if m_h:
            out.append(f"<h4>{inline(m_h.group(2))}</h4>")
        elif s:
            out.append(f"<p>{inline(s)}</p>")
    if in_list:
        out.append("</ul>")
    if in_data:
        out.append("</details>")
    return Markup("\n".join(out))
