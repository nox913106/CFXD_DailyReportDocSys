"""平台入口的「主機分析」（v5.11.0）：整台主機的硬體、入口與各專案的服務、入口磁碟的儲存空間、
入口的健康檢查與備份，由程式量測後交給 AI 分析（入口後台的提示詞）。

只在平台入口執行：網頁（按鈕）與每天的排程寫入一列 pending，入口的維護背景服務處理。
專案之間隔離：只用專案代號與 systemd 單元狀態，不讀任何專案的資料、設定或日誌；專案名稱（客戶名稱）不送出。
AI 未啟用或沒有可用服務時仍保存量測資料。
"""

import logging
import threading
from datetime import datetime, timedelta

from flask import current_app

from . import db, hostinfo, selfreport, sysconf

log = logging.getLogger("dailyreport.hostreport")

KEEP = 90  # 保留最近幾次
STALE = timedelta(minutes=30)  # 執行中超過這麼久視為中斷
DAY_KEY = "host_analysis_day"  # 今天的排程已排入
DATA_MAX_CHARS = 12000

RULES = ("回報規則：上面的「主機狀態」是系統自己量測、由程式計算好的事實。請依系統提示詞的格式回答；"
         "系統提示詞沒有指定格式時，依序寫「結論」「需要處理」「硬體與儲存」「服務」「備份與健康檢查」。"
         "「系統判定需注意的項目」列出的每一項都要提到。不要編造資料裡沒有的數字、服務或日期。")


def service_groups():
    """[(顯示名稱, [單元])]：入口、各專案（代號）、主機共用。"""
    from . import naming
    from .portal import registry

    groups = [("平台入口", list(naming.services(naming.PORTAL_CODE)))]
    for code in sorted(registry.load_all()):
        groups.append((f"專案 {code}", list(naming.services(code))))
    groups.append(("主機共用", list(hostinfo.SHARED_UNITS)))
    return groups


def _projects():
    from .portal import registry

    return [{"code": c, "version": p.version if p.ok else "", "ok": p.ok} for c, p in sorted(registry.load_all().items())]


def _services():
    groups = service_groups()
    states = hostinfo.unit_states([u for _, us in groups for u in us])
    if states is None:
        return {"groups": None, "risks": ["無法查詢服務狀態"]}
    out, i = [], 0
    for name, us in groups:
        out.append((name, states[i:i + len(us)]))
        i += len(us)
    risks = [r for name, us in out for r in hostinfo.unit_risks(us, f"{name}：")]
    return {"groups": out, "risks": risks}


def _health(now):
    """入口的健康檢查：只送等級與項目名稱。說明文字可能含客戶名稱、AD 群組、網域控制站，一律不送；
    項目名稱裡的專案名稱換成代號。"""
    from .portal import registry

    names = {p.name: c for c, p in registry.load_all().items() if p.name}
    return selfreport._health(now, names=names, details=False)


def collect(now=None):
    """每一段各自失敗不影響其他段。"""
    from .backup import semver

    now = now or datetime.now()
    try:
        v = semver()
    except Exception:  # noqa: BLE001
        v = ""
    data = {"generated_at": now, "version": f"v{v}" if v else "", "errors": [], "risks": []}

    def part(name, label, fn, *a):
        try:
            data[name] = fn(*a)
        except Exception as e:  # noqa: BLE001
            log.warning("主機分析「%s」失敗：%s", label, e, exc_info=True)
            db.session.rollback()
            data[name] = None
            data["errors"].append(label)

    scan = None
    try:
        scan = selfreport.get_scan(now)
        selfreport.record_sample(now, scan)
        db.session.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("主機分析：取樣失敗：%s", e, exc_info=True)
        db.session.rollback()
        data["errors"].append("每日取樣")
    part("storage", "儲存空間", selfreport._storage, now, scan)
    part("host", "主機硬體", selfreport._host)
    part("services", "服務狀態", _services)
    part("projects", "專案版本", _projects)
    part("health", "健康檢查", _health, now)
    part("backup", "備份", selfreport._backup, now)
    for k in ("storage", "host", "services", "health", "backup"):
        sec = data.get(k)
        if not sec:
            continue
        for m in sec.get("mounts", []) if k == "storage" else [sec]:
            data["risks"] += m.get("risks", [])
    for p in data.get("projects") or []:
        if not p["ok"]:
            data["risks"].append(f"專案 {p['code']} 的登記資料無法讀取")
    return data


def to_markdown(data):
    L = [f"- 系統版本：{data.get('version') or '—'}；彙整時間：{data['generated_at']:%Y-%m-%d %H:%M}"]
    L += ["", "**系統判定需注意的項目**", ""]  # 放最前面：內容過長截斷時不會被切掉
    L += [f"- {selfreport.scrub(x, 120)}" for x in data["risks"]] or ["- 無"]
    L += ["", "**主機硬體**", ""]
    hw = data.get("host")
    L += hostinfo.hardware_markdown(hw) if hw else ["（無法取得）"]
    L += ["", "**服務狀態**"]
    sv = data.get("services")
    if not sv or sv["groups"] is None:
        L += ["", "（無法查詢服務狀態）"]
    else:
        for name, states in sv["groups"]:
            L += ["", f"{name}：", ""] + hostinfo.units_markdown(states)
    if data.get("projects"):
        L += ["", "專案版本：" + "、".join(f"{p['code']} {p['version'] or '—'}" for p in data["projects"])]
    selfreport.md_storage(L, data)
    selfreport.md_health(L, data)
    selfreport.md_backup(L, data)
    L += ["", "（健康檢查與備份是平台入口自己的；各專案的健康檢查與備份在專案內，入口看不到。）",
          ]
    if data["errors"]:
        L += ["", "（以下資料無法取得：" + "、".join(data["errors"]) + "）"]
    return "\n".join(L)


def queue(trigger="manual"):
    """排入一次分析；已經有排隊中或執行中的就不重複排（回傳 None）。不 commit。"""
    from .models import HostAnalysis

    if HostAnalysis.query.filter(HostAnalysis.status.in_(("pending", "running"))).first():
        return None
    row = HostAnalysis(trigger=trigger)
    db.session.add(row)
    return row


def analyze(data_md, caller=None):
    """回傳 (AI 文字, 服務 / 模型, 說明)。沒有呼叫 AI 時文字是空字串、說明是原因；全部失敗時拋出 RuntimeError。"""
    from . import ai_providers as prov

    if not prov.get_setting("ai_enabled"):
        return "", "", "AI 未啟用（入口後台 → AI 設定），只提供量測資料"
    providers = prov.available_providers()
    if not providers:
        return "", "", "沒有可用的 AI 服務（新增、啟用或確認額度），只提供量測資料"
    system = prov.get_setting("ai_system_prompt") or prov.default_system_prompt()
    user = f"## 主機狀態\n\n{data_md[:DATA_MAX_CHARS]}\n\n{RULES}"
    prov.end_transaction()
    errors = []
    for p in providers:
        try:
            r = prov.call(p, system, user, purpose="host", caller=caller)
            return r.text, f"{p.name} / {r.model}", ""
        except RuntimeError as e:
            errors.append(f"{p.name}：{e}")
    raise RuntimeError("；".join(errors))


def run(row_id, now=None, caller=None):
    from . import teams
    from .models import HostAnalysis

    row = db.session.get(HostAnalysis, row_id)
    row.status = "running"
    row.created_at = now or datetime.now()
    db.session.commit()
    trigger = row.trigger
    risks, data_md, content, model, note, status = [], "", "", "", "", "done"
    try:
        data = collect(now)
        risks = data["risks"]
        data_md = to_markdown(data)
        content, model, note = analyze(data_md, caller=caller)
    except Exception as e:  # noqa: BLE001
        log.exception("主機分析失敗")
        db.session.rollback()
        status, note = "error", str(e)[:1000]
    row = db.session.get(HostAnalysis, row_id)
    row.status, row.data_md, row.content, row.model, row.note = status, data_md, content, model[:256], note
    row.risk_count, row.finished_at = len(risks), datetime.now()
    if trigger == "scheduled" and risks:
        teams.portal_event("p_host", summary=f"{len(risks)} 項需要注意",
                           abnormal="\n".join(f"• {selfreport.scrub(x, 120)}" for x in risks))
    old = [r.id for r in HostAnalysis.query.order_by(HostAnalysis.id.desc()).offset(KEEP)]
    if old:
        HostAnalysis.query.filter(HostAnalysis.id.in_(old)).delete(synchronize_session=False)
    db.session.commit()
    return status


_thread = None


def _in_thread(app, row_id):
    with app.app_context():
        try:
            run(row_id)
        except Exception:  # noqa: BLE001
            log.exception("主機分析失敗")
            db.session.rollback()


def tick(now=None, caller=None, background=False):
    """入口的維護服務每一輪呼叫：排入每天的分析、處理排隊中的一筆。回傳是否做了事。
    background：在另一條執行緒分析（AI 服務可能回應很慢，不能讓維護服務的心跳、備份與通知跟著停住）。"""
    global _thread
    from . import maint, naming
    from .models import HostAnalysis

    if not naming.is_portal():
        return False
    now = now or datetime.now()
    for r in HostAnalysis.query.filter(HostAnalysis.status == "running", HostAnalysis.created_at < now - STALE):
        r.status, r.note, r.finished_at = "error", "維護服務中斷，分析未完成", now
    db.session.commit()
    hm = maint._hm(sysconf.get("host_analysis_time"))
    if (sysconf.get("host_analysis_daily") and hm and sysconf.get(DAY_KEY) != now.date().isoformat()
            and (now.hour, now.minute) >= hm and queue("scheduled") is not None):
        sysconf.put(DAY_KEY, now.date().isoformat())
        db.session.commit()
    if _thread is not None and _thread.is_alive():
        return False
    row = HostAnalysis.query.filter_by(status="pending").order_by(HostAnalysis.id).first()
    if row is None:
        return False
    if background:
        _thread = threading.Thread(target=_in_thread, args=(current_app._get_current_object(), row.id),
                                   name="hostreport", daemon=True)
        _thread.start()
        return False  # 不算「做了事」：維護服務照常休息一輪
    run(row.id, now, caller=caller)
    return True
