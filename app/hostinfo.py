"""主機硬體與服務狀態（v5.11.0）：專案的 AI 分析「系統狀態」與入口的「主機分析」共用。

只讀 /proc 與 systemctl show（服務帳號就能查，不需要 root）。
隱私：內容可能送到雲端 AI，所以只有 CPU 型號與核心數、負載、記憶體、swap、開機天數與服務單元名稱；
不取主機名稱、IP、核心版本。要查哪些單元由呼叫端指定：專案只查自己的服務與共用服務（專案隔離）。
"""

import os
import re
import subprocess
from datetime import datetime, timedelta

from .selfreport import fmt_bytes

SHARED_UNITS = ("nginx", "postgresql")  # 主機共用的服務
TIMEOUT = 5
MEM_LOW_PCT = 10  # 可用記憶體低於這個百分比列為需注意
SWAP_HIGH_PCT = 50
RESTART_RECENT = timedelta(hours=24)  # 自動重新啟動：只有最近啟動的才列為需注意（次數不會自己歸零）
SERVICE_LABELS = {"web": "網頁服務", "ocr": "截圖 OCR 服務", "ai": "AI 服務", "maint": "維護服務"}
PROPS = "Id,LoadState,ActiveState,SubState,NRestarts,ActiveEnterTimestamp"
STATE_LABELS = {"active": "執行中", "inactive": "已停止", "failed": "失敗", "activating": "啟動中",
                "deactivating": "停止中", "reloading": "重新載入中"}


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def cpu_model():
    m = re.search(r"^model name\s*:\s*(.+)$", _read("/proc/cpuinfo"), re.M)
    return " ".join(m.group(1).split())[:80] if m else ""


def hardware():
    """讀不到的欄位就不放進結果。"""
    mem = {}
    for ln in _read("/proc/meminfo").splitlines():
        k, _, v = ln.partition(":")
        if k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
            try:
                mem[k] = int(v.split()[0]) * 1024
            except (ValueError, IndexError):
                pass
    out = {}
    model = cpu_model()
    if model:
        out["cpu_model"] = " ".join(model.replace("@", " ").split())  # 「… CPU @ 2.10GHz」：「@」會被當成信箱 / 服務代號
    if os.cpu_count():
        out["cpus"] = os.cpu_count()
    try:
        out["load1"], out["load5"], out["load15"] = os.getloadavg()
    except (OSError, AttributeError):
        pass
    if "MemTotal" in mem and "MemAvailable" in mem:
        out["mem_total"], out["mem_available"] = mem["MemTotal"], mem["MemAvailable"]
    if "SwapTotal" in mem and "SwapFree" in mem:
        out["swap_total"], out["swap_used"] = mem["SwapTotal"], mem["SwapTotal"] - mem["SwapFree"]
    try:
        out["uptime_days"] = float(_read("/proc/uptime").split()[0]) / 86400
    except (ValueError, IndexError):
        pass
    return out


def hardware_risks(hw):
    risks = []
    total = hw.get("mem_total")
    if total and hw["mem_available"] * 100 < total * MEM_LOW_PCT:
        risks.append(f"可用記憶體只剩 {hw['mem_available'] * 100 / total:.0f}%")
    swap = hw.get("swap_total")
    if swap and hw["swap_used"] * 100 > swap * SWAP_HIGH_PCT:
        risks.append(f"swap 已使用 {hw['swap_used'] * 100 / swap:.0f}%")
    if hw.get("load15") is not None and hw.get("cpus") and hw["load15"] > hw["cpus"]:
        risks.append(f"15 分鐘平均負載 {hw['load15']:.2f} 高於核心數 {hw['cpus']}")
    return risks


def _systemctl(units):
    """回傳 systemctl show 的輸出；這台主機沒有 systemd 或查詢失敗時回傳 None。"""
    try:
        p = subprocess.run(["systemctl", "show", "--no-pager", f"--property={PROPS}", *units],
                           capture_output=True, text=True, timeout=TIMEOUT, env={**os.environ, "LANG": "C", "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 and p.stdout.strip() else None


def unit_label(unit):
    """單元名稱的顯示文字（不含專案代號：代號由呼叫端的群組標題表示）。"""
    name = unit.removesuffix(".service")
    m = re.match(r"^rallydrs-(web|ocr|ai|maint)@", name)
    if m:
        return f"{SERVICE_LABELS[m.group(1)]}（{m.group(1)}）"
    return {"rallydrs-portal-api": "入口內部 API 服務", "nginx": "nginx", "postgresql": "PostgreSQL"}.get(name, name)


def unit_states(units):
    """每個服務單元的狀態（順序同 units）；查不到時回傳 None。"""
    units = list(units)
    text = _systemctl(units)
    if text is None:
        return None
    blocks = [dict(ln.split("=", 1) for ln in b.splitlines() if "=" in ln) for b in text.strip().split("\n\n")]
    if len(blocks) != len(units):
        return None
    out = []
    for name, b in zip(units, blocks):
        state = "missing" if b.get("LoadState") == "not-found" else b.get("ActiveState") or "unknown"
        m = re.search(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})", b.get("ActiveEnterTimestamp") or "")
        try:
            restarts = int(b.get("NRestarts") or 0)
        except ValueError:
            restarts = 0
        out.append({"name": name, "title": unit_label(name), "state": state, "label": "未安裝" if state == "missing" else STATE_LABELS.get(state, state),
                    "restarts": restarts, "since": f"{m.group(1)} {m.group(2)}" if m and state == "active" else ""})
    return out


def unit_risks(states, where="", now=None):
    now = now or datetime.now()
    risks = []
    for u in states or []:
        if u["state"] != "active":
            risks.append(f"{where}{u['title']}{u['label']}")
        elif u["restarts"] and u["since"] and now - datetime.strptime(u["since"], "%Y-%m-%d %H:%M") < RESTART_RECENT:
            risks.append(f"{where}{u['title']}最近 24 小時內自動重新啟動過（累計 {u['restarts']} 次）")
    return risks


def hardware_markdown(hw):
    L = ["| 項目 | 目前 |", "|---|---|"]
    if hw.get("cpus"):
        L.append(f"| CPU | {hw.get('cpu_model') or '—'}（{hw['cpus']} 核心） |")
    if "load1" in hw:
        L.append(f"| 平均負載（1 / 5 / 15 分鐘） | {hw['load1']:.2f} / {hw['load5']:.2f} / {hw['load15']:.2f} |")
    if hw.get("mem_total"):
        used = hw["mem_total"] - hw["mem_available"]
        L.append(f"| 記憶體 | 可用 {fmt_bytes(hw['mem_available'])} / 共 {fmt_bytes(hw['mem_total'])}"
                 f"（已用 {used * 100 / hw['mem_total']:.0f}%） |")
    if "swap_total" in hw:
        L.append(f"| Swap | " + (f"已用 {fmt_bytes(hw['swap_used'])} / 共 {fmt_bytes(hw['swap_total'])}"
                                 if hw["swap_total"] else "未設定") + " |")
    if "uptime_days" in hw:
        L.append(f"| 已開機 | {hw['uptime_days']:.0f} 天 |")
    return L if len(L) > 2 else ["（無法取得）"]


def units_markdown(states):
    if states is None:
        return ["（無法查詢服務狀態）"]
    L = ["| 服務 | 狀態 | 自動重新啟動 | 啟動時間 |", "|---|---|---|---|"]
    for u in states:
        L.append(f"| {u['title']} | {u['label']} | {u['restarts']} 次 | {u['since'] or '—'} |")
    return L
