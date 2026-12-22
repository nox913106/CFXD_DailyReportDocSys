"""v5.11.0：主機硬體與服務狀態（專案的「系統狀態」與入口的「主機分析」）。"""

import socket
from datetime import datetime

import pytest

from test_portal_app import P, _enable, _mk, admin  # noqa: F401

from app import db, hostinfo, hostreport, selfreport, sysconf
from app import ai_providers as prov
from app.models import AIProvider, AuditLog, HostAnalysis, StorageSample, TeamsMessage

NOW = datetime(2026, 12, 22, 9, 0)

def fake_systemctl(bad=None):
    """bad：{單元: (LoadState, ActiveState, NRestarts)}。回傳假的 _systemctl 與它收到的單元清單。"""
    bad = bad or {}
    seen = []

    def run(units):
        seen.append(list(units))
        blocks = []
        for u in units:
            load, state, restarts = bad.get(u, ("loaded", "active", 0))
            blocks.append(f"Id={u}.service\nLoadState={load}\nActiveState={state}\nSubState=x\nNRestarts={restarts}\n"
                          "ActiveEnterTimestamp=Sat 2026-12-19 08:00:00 CST")
        return "\n\n".join(blocks) + "\n"

    return run, seen

def test_unit_states_and_risks(monkeypatch):
    run, _ = fake_systemctl({"b": ("loaded", "failed", 0), "c": ("not-found", "inactive", 0), "d": ("loaded", "active", 3)})
    monkeypatch.setattr(hostinfo, "_systemctl", run)
    st = hostinfo.unit_states(["a", "b", "c", "d"])
    assert [u["label"] for u in st] == ["執行中", "失敗", "未安裝", "執行中"]
    assert st[0]["since"] == "2026-12-19 08:00" and st[1]["since"] == ""
    soon = datetime(2026, 12, 19, 9, 0)
    assert hostinfo.unit_risks(st, "專案 t1：", soon) == ["專案 t1：b失敗", "專案 t1：c未安裝", "專案 t1：d最近 24 小時內自動重新啟動過（累計 3 次）"]
    assert hostinfo.unit_risks(st, now=datetime(2026, 12, 21)) == ["b失敗", "c未安裝"]  # 很久以前的重啟不再每天提醒
    assert "| d | 執行中 | 3 次 |" in "\n".join(hostinfo.units_markdown(st))
    assert hostinfo.unit_label("rallydrs-ocr@t1") == "截圖 OCR 服務（ocr）"
    assert hostinfo.unit_label("rallydrs-portal-api.service") == "入口內部 API 服務"

def test_systemctl_unavailable_degrades(monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError("systemctl")

    monkeypatch.setattr(hostinfo.subprocess, "run", boom)
    assert hostinfo.unit_states(["a"]) is None
    assert hostinfo.units_markdown(None) == ["（無法查詢服務狀態）"]
    assert hostinfo.unit_risks(None) == []

def test_hardware_risks_thresholds():
    base = {"mem_total": 100, "mem_available": 10, "swap_total": 100, "swap_used": 50, "load15": 4.0, "cpus": 4}
    assert hostinfo.hardware_risks(base) == []
    bad = hostinfo.hardware_risks({**base, "mem_available": 9, "swap_used": 51, "load15": 4.1})
    assert len(bad) == 3
    assert hostinfo.hardware_risks({}) == []

def test_hardware_has_no_hostname(monkeypatch):
    md = "\n".join(hostinfo.hardware_markdown(hostinfo.hardware()))
    assert "記憶體" in md and "平均負載" in md
    assert socket.gethostname() not in md

def test_project_status_lists_only_own_units(app, monkeypatch):
    run, seen = fake_systemctl()
    monkeypatch.setattr(hostinfo, "_systemctl", run)
    monkeypatch.setattr("app.naming.project", lambda: "t1")
    with app.app_context():
        md = selfreport.to_markdown(selfreport.collect(record=False, allow_scan=False))
    assert seen == [["rallydrs-web@t1", "rallydrs-ocr@t1", "rallydrs-ai@t1", "rallydrs-maint@t1", "nginx", "postgresql"]]
    assert "**主機硬體**" in md and "**服務狀態**" in md and "| AI 服務（ai） | 執行中 |" in md
    assert "@" not in md and "t2" not in md

@pytest.fixture
def units(monkeypatch):
    run, seen = fake_systemctl({"rallydrs-ocr@t2": ("loaded", "failed", 0)})
    monkeypatch.setattr(hostinfo, "_systemctl", run)
    return seen

def _add_provider():
    prov.set_setting("ai_enabled", True)
    db.session.add(AIProvider(name="Local", preset="ollama", kind="openai", base_url="http://x/v1", model="q",
                              billing="self_hosted", external=False))
    db.session.commit()

def test_portal_analysis_without_ai(portal_app, units):
    with portal_app.app_context():
        row = hostreport.queue("manual")
        db.session.commit()
        assert hostreport.queue("manual") is None  # 已經有排隊中的
        assert hostreport.run(row.id, NOW) == "done"
        row = db.session.get(HostAnalysis, row.id)
        assert row.content == "" and "AI 未啟用" in row.note
        md = row.data_md
    for x in ("平台入口：", "入口內部 API 服務", "專案 t1：", "專案 t2：", "nginx", "PostgreSQL"):
        assert x in md
    portal_block = md.split("平台入口：")[1].split("專案 t1：")[0]
    assert "OCR" not in portal_block and "AI 服務" not in portal_block  # 入口沒有這兩個服務
    assert "專案 t2：截圖 OCR 服務（ocr）失敗" in md
    assert "@" not in md and "專案T1" not in md  # 專案名稱（客戶名稱）不送出

def test_portal_analysis_uses_portal_prompt_and_provider(portal_app, units):
    seen = {}

    def fake(p, key, system, user, opts):
        seen.update(system=system, user=user)
        return prov.Reply("## 結論\n需要注意", "m", 1, 1)

    with portal_app.app_context():
        _add_provider()
        prov.set_setting("ai_system_prompt", "我的主機提示詞")
        row = hostreport.queue()
        db.session.commit()
        assert hostreport.run(row.id, NOW, caller=fake) == "done"
        row = db.session.get(HostAnalysis, row.id)
        assert row.content == "## 結論\n需要注意" and row.model == "Local / m" and row.risk_count >= 1
    assert seen["system"] == "我的主機提示詞"
    assert seen["user"].startswith("## 主機狀態") and "回報規則" in seen["user"]

def test_portal_analysis_provider_failure_keeps_data(portal_app, units):
    def fake(*a):
        raise ValueError("壞了")

    with portal_app.app_context():
        _add_provider()
        row = hostreport.queue()
        db.session.commit()
        assert hostreport.run(row.id, NOW, caller=fake) == "error"
        row = db.session.get(HostAnalysis, row.id)
        assert "壞了" in row.note and "**主機硬體**" in row.data_md

def test_daily_schedule_and_teams_only_when_risky(portal_app, units, monkeypatch):
    with portal_app.app_context():
        _enable(portal_app, "p_host")
        assert not hostreport.tick(NOW.replace(hour=7))  # 還沒到時間
        assert hostreport.tick(NOW)
        assert not hostreport.tick(NOW.replace(hour=23))  # 同一天只排一次
        assert HostAnalysis.query.count() == 1 and HostAnalysis.query.one().trigger == "scheduled"
        msgs = TeamsMessage.query.filter_by(event="p_host").all()
        assert len(msgs) == 1 and "專案 t2：截圖 OCR 服務" in msgs[0].values
        sysconf.put("host_analysis_daily", False)
        db.session.commit()
        assert not hostreport.tick(NOW.replace(day=23))
        row = hostreport.queue("manual")  # 手動不發 Teams
        db.session.commit()
        hostreport.tick(NOW.replace(day=23))
        assert db.session.get(HostAnalysis, row.id).status == "done"
        assert TeamsMessage.query.filter_by(event="p_host").count() == 1

def test_project_maint_never_runs_host_analysis(app):
    with app.app_context():
        assert hostreport.tick(NOW) is False and HostAnalysis.query.count() == 0

def test_portal_takes_daily_storage_samples(portal_app):
    with portal_app.app_context():
        assert selfreport.tick(NOW) and StorageSample.query.count() >= 1

def test_portal_page_run_and_config(portal_app, admin, units):  # noqa: F811
    assert "主機分析" in admin.page("/host-analysis")
    r = admin.post("/host-analysis/run", {})
    assert r.status_code == 303
    with portal_app.app_context():
        assert HostAnalysis.query.one().status == "pending"
        hostreport.tick(datetime(2026, 12, 22, 0, 1))
    html = admin.page("/host-analysis")
    assert "系統量測資料" in html and "專案 t1" in html
    assert admin.post("/host-analysis/config", {"host_analysis_time": "25:00"}).status_code == 303
    admin.post("/host-analysis/config", {"host_analysis_time": "06:30"})
    with portal_app.app_context():
        assert sysconf.get("host_analysis_time") == "06:30" and sysconf.get("host_analysis_daily") is False
        assert AuditLog.query.filter_by(action="host_analysis").count() == 2
    assert "提示詞（主機分析）" in admin.page("/admin/settings/ai")

def test_portal_page_needs_platform_admin(portal_app):
    _mk(portal_app, "fm.sa", grants={"t1": ("file_manager", True)})
    b = P(portal_app)
    b.login("fm.sa")
    assert b.c.get("/host-analysis").status_code == 403
    assert b.post("/host-analysis/run", {}).status_code == 403
    assert portal_app.test_client().get("/host-analysis").status_code == 303
    with portal_app.app_context():
        assert HostAnalysis.query.count() == 0


def test_portal_analysis_drops_health_details_and_customer_names(portal_app, units):
    """入口健康檢查的項目含專案名稱（客戶名稱）、AD 群組與網域控制站：送給 AI 的只有等級與代號化的名稱。"""
    items = [{"group": "專案", "name": "專案T1 連線", "status": "warn", "detail": "專案尚未連線到入口", "fix": ""},
             {"group": "帳號", "name": "平台管理員", "status": "warn",
              "detail": "群組 CN=DR Admins,OU=Groups,DC=corp 沒有成員", "fix": ""},
             {"group": "AD", "name": "AD 連線", "status": "fail", "detail": "dc01:636 無法連線", "fix": ""},
             {"group": "服務", "name": "rallydrs-portal-api.service", "status": "fail", "detail": "inactive", "fix": ""}]
    with portal_app.app_context():
        sysconf.put("health_last", {"at": "2026-12-22T08:00:00", "items": items, "fail": 2, "warn": 2})
        db.session.commit()
        md = hostreport.to_markdown(hostreport.collect(NOW))
    assert "專案 t1 連線" in md and "rallydrs-portal-api" in md
    for leak in ("專案T1", "DR Admins", "DC=", "dc01", "尚未連線到入口"):
        assert leak not in md, leak


def test_scrub_removes_dn_and_dc_port_keeps_unit_names():
    out = selfreport.scrub("CN=DR Admins,OU=Groups,DC=corp 與 dc01:636；rallydrs-portal-api.service 失敗", 200)
    assert "DR Admins" not in out and "dc01" not in out and "rallydrs-portal-api 失敗" in out


def test_background_tick_runs_in_thread(portal_app, units):
    with portal_app.app_context():
        row = hostreport.queue("manual")
        sysconf.put("host_analysis_daily", False)
        db.session.commit()
        rid = row.id
        assert hostreport.tick(NOW, background=True) is False  # 立即返回
        hostreport._thread.join(timeout=30)
        db.session.expire_all()
        assert db.session.get(HostAnalysis, rid).status == "done"

