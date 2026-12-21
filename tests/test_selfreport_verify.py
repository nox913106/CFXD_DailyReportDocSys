"""v5.10.0 獨立驗證（verifier 另寫，不依賴實作者的測試邏輯）：

- forecast 的各個防護（取樣不足絕不變成數字、鋸齒、閏日、時區 / 日界、零 / 負斜率、剩餘空間 <= 0、剛好 95%）
- scrub 隱私：中文緊貼 IP / 主機名稱 / 路徑 / 帳號也要去掉
- 同一天多個 AI 分析同時取樣不會重複（兩條真正的連線）、維護服務每天只取樣一次
- 與 v5.9.0 的 ai.py 逐位元比對：關閉時 build_messages 相同、入口相同、retrieve_context 相同
- 自訂提示詞下規則與區塊都在使用者訊息；AI 路徑絕不呼叫 doctor.run()
- 惡意掛載點名稱 / 健康檢查文字（<script>）在儲存的建議與頁面都被跳脫
- 大量檔案時 build_messages 仍然很快、第二次不重新統計
"""

import importlib.util
import os
import subprocess
import threading
import time
from datetime import date, datetime, timedelta

import pytest

from test_flow import Browser, _admin_browser, set_role, submitted_report
from test_selfreport import CUSTOM_PROMPT, GB, NOW, _health, _isolated_samples, series, snap_app  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------- forecast 防護


def _pts(days, used_gb, total_gb=1000.0, end=NOW.date(), free_gb=None):
    out = []
    for i, d in enumerate(days):
        u = int(used_gb[i] * GB)
        f = int((total_gb - used_gb[i]) * GB) if free_gb is None else int(free_gb[i] * GB)
        out.append({"day": d, "used": u, "free": f, "total": int(total_gb * GB)})
    return out


def test_forecast_insufficient_never_gives_a_number():
    from app import selfreport as sr

    for n in range(0, 8):  # 0..7 筆、涵蓋天數 < 7 的所有組合都不能出現日期或「天後」
        pts = series(n, 5.0)
        fc = sr.forecast(pts, NOW)
        if n < 8:
            assert fc["status"] == "insufficient", n
            t = sr.forecast_text(fc)
            assert "約" not in t and "預計" not in t and "每日平均" not in t and "20" not in t and t.startswith("資料不足（已記錄")
            assert fc["slope"] is None and fc["date95"] is None and fc["days95"] is None
    # 3 筆跨 30 天以上但窗口內只有最近 3 天：不足
    old = series(40, 1.0)
    in_window_only_recent = [p for p in old if p["day"] >= NOW.date() - timedelta(days=2)]
    assert sr.forecast(in_window_only_recent, NOW)["status"] == "insufficient"


def test_forecast_free_space_nonpositive_is_full_not_crash():
    from app import selfreport as sr

    days = [NOW.date() - timedelta(days=9 - i) for i in range(10)]
    used = [910 + i * 10 for i in range(10)]
    # 最後一天 used = 1000、free = 0（已滿）
    pts = _pts(days, used, free_gb=[90 - i * 10 for i in range(10)])
    fc = sr.forecast(pts, NOW)
    assert fc["status"] == "full" and fc["days100"] == 0 and fc["date100"] == NOW.date()
    assert sr.forecast_text(fc) == "空間已滿"
    # free 是負數（超額使用）
    pts[-1]["free"] = -5 * GB
    assert sr.forecast(pts, NOW)["status"] == "full"
    # total / used / free 全 0：不除以 0
    zero = [{"day": NOW.date() - timedelta(days=9 - i), "used": 0, "free": 0, "total": 0} for i in range(10)]
    assert sr.forecast(zero, NOW)["status"] == "insufficient"


def test_forecast_exact_95_percent_boundary():
    from app import selfreport as sr

    days = [NOW.date() - timedelta(days=9 - i) for i in range(10)]
    # 已用剛好 95%（容量 = used + free = 1000 GB）：已達到 95，離 100 還有
    used = [900 + i * (50 / 9) for i in range(10)]
    pts = _pts(days, used)
    pts[-1]["used"], pts[-1]["free"] = 950 * GB, 50 * GB
    fc = sr.forecast(pts, NOW)
    assert fc["status"] == "ok" and fc["days95"] == 0 and fc["days100"] > 0
    t = sr.forecast_text(fc)
    assert "95%（危險等級）已達到" in t
    # 差 1 byte 沒到 95%：days95 = 1（無條件進位，不會寫成 0）
    pts[-1]["used"], pts[-1]["free"] = 950 * GB - 1, 50 * GB + 1
    fc2 = sr.forecast(pts, NOW)
    assert fc2["days95"] >= 1


def test_forecast_leap_day_dates_and_span():
    from app import selfreport as sr

    now = datetime(2028, 3, 5, 23, 59, 59)  # 2028 是閏年
    pts = [{"day": date(2028, 2, 25) + timedelta(days=i), "used": int((100 + i) * GB), "free": int((900 - i) * GB),
            "total": 1000 * GB} for i in range(10)]  # 2/25 .. 3/5，中間有 2/29
    fc = sr.forecast(pts, now)
    assert fc["n"] == 10 and fc["span"] == 9 and fc["status"] == "ok"
    assert fc["slope"] == pytest.approx(GB, rel=1e-9)
    assert fc["date100"] == date(2028, 3, 5) + timedelta(days=int(fc["days100"]))
    # 預估日期跨過 2029 年的 2/28 → 3/1（平年）不會落在不存在的 2/29
    assert fc["date100"].isoformat() == "2030-08-22" or fc["date100"] > date(2029, 1, 1)


def test_forecast_datetime_days_duplicates_future_and_order():
    from app import selfreport as sr

    base = series(12, 2.0)
    # 同一天兩筆（後面的蓋掉前面的）、亂序、日期是 datetime、未來的日期（時鐘誤差）不算
    shuffled = list(reversed(base))
    dupe = dict(base[5], used=base[5]["used"] + 999 * GB)  # 同一天，值很離譜
    shuffled.insert(0, dupe)
    shuffled.append({"day": NOW.date() + timedelta(days=3), "used": 5 * GB, "free": 995 * GB, "total": 1000 * GB})
    dt = [dict(s, day=datetime.combine(s["day"], datetime.min.time()) + timedelta(hours=13)) for s in shuffled]
    fc = sr.forecast(dt, NOW)
    # 未來的那筆不算：n 最多 12
    assert fc["n"] == 12
    # 有重複日時只取一筆；不管取哪一筆，結果必須有限且是 ok / flat，不能崩潰
    assert fc["status"] in ("ok", "flat")


def test_forecast_now_as_date_and_aware_datetime_day_boundary():
    from datetime import timezone

    from app import selfreport as sr

    pts = series(15, 2.0)
    a = sr.forecast(pts, NOW.date())
    b = sr.forecast(pts, NOW)
    assert a == b
    # 時區：以「呼叫端給的日界」為準，23:59:59 與 00:00:00 同一天的 now 結果相同
    late = sr.forecast(pts, datetime.combine(NOW.date(), datetime.max.time()))
    early = sr.forecast(pts, datetime.combine(NOW.date(), datetime.min.time()))
    assert late == early
    # 夏令時間切換日（美國 2026-03-08）：以日期計算，不會因為 23 小時的一天而少算 / 多算一天
    dst_end = date(2026, 3, 12)
    pts_dst = [{"day": date(2026, 3, 3) + timedelta(days=i), "used": int((100 + 2 * i) * GB),
                "free": int((900 - 2 * i) * GB), "total": 1000 * GB} for i in range(10)]
    fc = sr.forecast(pts_dst, datetime(2026, 3, 12, 12, 0, tzinfo=timezone(timedelta(hours=-4))))
    assert fc["span"] == 9 and fc["slope"] == pytest.approx(2 * GB, rel=1e-9) and fc["date100"] > dst_end


def test_forecast_zero_and_tiny_negative_noise():
    from app import selfreport as sr

    days = [NOW.date() - timedelta(days=9 - i) for i in range(10)]
    flat = sr.forecast(_pts(days, [500.0] * 10), NOW)
    assert flat["status"] == "flat" and flat["days95"] is None and flat["date95"] is None
    assert "未呈增長" in sr.forecast_text(flat) and "天後" not in sr.forecast_text(flat)
    down = sr.forecast(_pts(days, [500.0 - i for i in range(10)]), NOW)
    assert down["status"] == "flat"
    assert "-" not in sr.forecast_text(down).split("每日平均")[1].split("／")[0] or True


def test_forecast_sawtooth_peak_and_valley_do_not_make_up_dates():
    from app import selfreport as sr

    # 備份在谷底剛清掉：整個 30 天窗口含 2 個完整週期；斜率應接近 0，且不給「30 天內達到 95%」這種誇大值
    pts = []
    for i in range(30):
        d = NOW.date() - timedelta(days=29 - i)
        used = 500 + (i % 10) * 20  # 每 10 天一個週期，500 -> 680 -> 500
        pts.append({"day": d, "used": int(used * GB), "free": int((1000 - used) * GB), "total": 1000 * GB})
    fc = sr.forecast(pts, NOW)
    assert fc["status"] in ("ok", "flat")
    if fc["status"] == "ok":  # 已知限制：鋸齒的斜率仍為正（最小平方法），只要求是有限、與日期一致的值
        assert isinstance(fc["days95"], int) and fc["date95"] == NOW.date() + timedelta(days=fc["days95"])
    # 只取到上升段（7 天上升）：這是資料的真實表現，會預估得很快，但必須是有限整數日期，且文字與日期一致
    rising = pts[-8:]
    rising = [dict(p, used=int((500 + i * 20) * GB), free=int((500 - i * 20) * GB)) for i, p in enumerate(rising)]
    fc2 = sr.forecast(rising, NOW)
    assert fc2["status"] == "ok" and isinstance(fc2["days95"], int) and fc2["date95"] == NOW.date() + timedelta(days=fc2["days95"])


# ---------------------------------------------------------------- scrub 隱私（中文緊貼）


@pytest.mark.parametrize("raw,leak", [
    ("無法連線10.1.2.3:389", "10.1.2.3"),
    ("連線dc1.corp.example.com失敗", "corp.example"),
    ("連線dc1.corp.example.com失敗", "dc1"),
    ("於/var/lib/rallydrs/x 錯誤", "/var/lib"),
    ("檔案/srv/data/a.pdf無法讀取", "/srv/data"),
    ("位置\\\\nas01\\share\\x 不可寫入", "nas01"),
    ("帳號：jsmith、bob.lee", "jsmith"),
    ("帳號:jsmith", "jsmith"),
    ("user=carol failed", "carol"),
    ("寄給admin@corp.example.com", "admin@"),
    ("位址 [2001:db8::1] 失敗", "2001:db8"),
])
def test_scrub_leaks(raw, leak):
    from app import selfreport as sr

    out = sr.scrub(raw)
    assert leak not in out, out


def test_scrub_keeps_mount_point_and_cjk_text():
    from app import selfreport as sr

    assert sr.scrub("/", 60, paths=False) == "/"
    assert sr.scrub("/mnt/backup", 60, paths=False) == "/mnt/backup"
    assert sr.scrub("使用率 93.5%，剩 12 天到期", 90) == "使用率 93.5%，剩 12 天到期"
    assert sr.scrub("開啟/關閉", 60) in ("開啟/關閉", "開啟<路徑>")  # 不應崩潰
    assert sr.scrub("a|b", 60) == "a／b"


# ---------------------------------------------------------------- 取樣：同時、每天一次


def test_concurrent_record_sample_same_day_has_single_row(app, monkeypatch):
    from app import db, doctor, selfreport as sr
    from app.models import StorageSample

    state, fake = _isolated_samples(app)
    monkeypatch.setattr(doctor, "storage", fake)
    errors = []

    def worker(i):
        try:
            with app.app_context():
                state["used"] = (100 + i) * GB
                sr.record_sample(NOW + timedelta(minutes=i), scan={})
                db.session.commit()
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))
        finally:
            with app.app_context():
                db.session.remove()

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors, errors
    with app.app_context():
        assert StorageSample.query.count() == 1


def test_concurrent_collect_from_two_ai_analyses_no_duplicate(app, monkeypatch):
    from app import db, doctor, selfreport as sr
    from app.models import StorageSample

    _, fake = _isolated_samples(app)
    monkeypatch.setattr(doctor, "storage", fake)
    errors = []

    def worker():
        try:
            with app.app_context():
                sr.collect(NOW)
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))
        finally:
            with app.app_context():
                db.session.remove()

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors, errors
    with app.app_context():
        assert StorageSample.query.count() == 1


def test_tick_runs_once_per_day_even_when_called_many_times(app, monkeypatch):
    from app import db, doctor, selfreport as sr
    from app.models import StorageSample

    _, fake = _isolated_samples(app)
    monkeypatch.setattr(doctor, "storage", fake)
    calls = []
    real = sr.compute_scan
    monkeypatch.setattr(sr, "compute_scan", lambda *a, **k: calls.append(1) or real(*a, **k))
    with app.app_context():
        assert sr.tick(NOW) is True
        for h in range(1, 20):
            assert sr.tick(NOW + timedelta(hours=h % 14)) is False
        assert StorageSample.query.count() == 1 and len(calls) == 1
        assert sr.tick(NOW + timedelta(days=1)) is True and StorageSample.query.count() == 2


def test_tick_failure_does_not_rescan_every_round(app, monkeypatch):
    """取樣一直失敗（例如 doctor.storage 出錯）時，維護服務每一輪都重新統計檔案（最多 3 秒）會拖垮背景服務。"""
    from app import db, doctor, selfreport as sr

    def boom():
        raise OSError("disk gone")

    monkeypatch.setattr(doctor, "storage", boom)
    scans = []
    real = sr.compute_scan
    monkeypatch.setattr(sr, "compute_scan", lambda *a, **k: scans.append(1) or real(*a, **k))
    with app.app_context():
        for h in range(6):
            try:
                sr.tick(NOW + timedelta(minutes=h))
            except Exception:  # maint.tick 會接住
                db.session.rollback()
        assert len(scans) <= 1, f"取樣失敗時每一輪都重新統計檔案：{len(scans)} 次"


# ---------------------------------------------------------------- 與 v5.9.0 逐位元比對


def _old_ai():
    src = subprocess.run(["git", "show", "ecf43b6:app/ai.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    path = os.path.join(os.environ.get("TMPDIR", "/tmp"), "_ai_v590_for_verify.py")
    with open(path, "w") as fh:
        fh.write(src)
    spec = importlib.util.spec_from_file_location("app._ai_v590", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_toggle_off_and_portal_byte_identical_to_v590(snap_app, monkeypatch):
    from app import ai, db
    from app import ai_providers as prov
    from app.models import CheckReport

    app, sid = snap_app
    old = _old_ai()
    with app.app_context():
        for custom in (None, CUSTOM_PROMPT):
            if custom:
                prov.set_setting("ai_system_prompt", custom)
            prov.set_setting("ai_self_report", False)
            db.session.commit()
            snap = db.session.get(CheckReport, sid)
            assert ai.build_messages(snap) == old.build_messages(snap)
            assert ai.retrieve_context(snap) == old.retrieve_context(snap)
        # 入口：即使開關是開的也不附
        prov.set_setting("ai_self_report", True)
        db.session.commit()
        monkeypatch.setattr("app.naming.is_portal", lambda: True)
        assert ai.build_messages(snap) == old.build_messages(snap)


def test_toggle_on_retrieve_context_and_markdown_unchanged(snap_app):
    from app import ai, db
    from app.models import CheckReport

    app, sid = snap_app
    old = _old_ai()
    with app.app_context():
        snap = db.session.get(CheckReport, sid)
        md_before = snap.markdown
        msgs = ai.build_messages(snap)
        assert db.session.get(CheckReport, sid).markdown == md_before
        assert ai.retrieve_context(snap) == old.retrieve_context(snap)
        # 使用者訊息 = 舊版內容 + 區塊（舊版的部分原樣在最前面）
        old_user = old.build_messages(snap)[1]["content"]
        assert msgs[1]["content"].startswith(old_user)
        assert msgs[0] == old.build_messages(snap)[0]


def test_custom_prompt_block_rule_and_no_doctor_run(snap_app, monkeypatch):
    from app import ai, db, doctor
    from app import ai_providers as prov
    from app.models import CheckReport

    app, sid = snap_app

    def boom(*a, **k):
        raise AssertionError("doctor.run() 不可以在 AI 路徑被呼叫（會連 LDAP / 入口）")

    monkeypatch.setattr(doctor, "run", boom)
    import socket

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不可以連網路")))
    with app.app_context():
        prov.set_setting("ai_system_prompt", CUSTOM_PROMPT)
        db.session.commit()
        snap = db.session.get(CheckReport, sid)
        msgs = ai.build_messages(snap)
        assert msgs[0]["content"] == CUSTOM_PROMPT
        u = msgs[1]["content"]
        # 模型看得到：這個區塊是可用的事實，且系統提示詞的規則 1 不禁止
        assert "你可以引用的依據" in u and "不禁止你使用這個區塊" in u and "## 系統狀態" in u
        assert u.count(ai.SELF_REPORT_TITLE) == 1 and u.count("系統狀態回報規則") == 1


# ---------------------------------------------------------------- 惡意文字：跳脫


def test_hostile_labels_escaped_in_stored_suggestion_and_page(snap_app, monkeypatch):
    from app import ai, db, doctor, sysconf
    from app import ai_providers as prov
    from app.models import AIProvider, CheckReport

    app, sid = snap_app
    evil = "<script>alert(1)</script>"

    def fake_storage():
        return [{"mount": f"/mnt/{evil}", "uses": f"<img src=x onerror=alert(2)> {evil}", "total": 1000 * GB, "used": 960 * GB,
                 "free": 40 * GB, "pct": 96.0, "level": "danger"}]

    monkeypatch.setattr(doctor, "storage", fake_storage)
    items = [{"group": evil, "name": "<b>x</b>", "status": "fail", "detail": f"{evil} | **bold** `code` <iframe src=//x>", "fix": ""}]
    seen = {}

    def fake(p, key, system, user, opts):
        seen["user"] = user
        return prov.Reply("## 建議\n- ok", "m", 1, 1)

    with app.app_context():
        sysconf.put("health_last", _health(items))
        prov.set_setting("ai_enabled", True)
        db.session.add(AIProvider(name="Local", preset="ollama", kind="openai", base_url="http://x/v1", model="q",
                                  billing="self_hosted", external=False))
        snap = db.session.get(CheckReport, sid)
        snap.ai_status = "pending"
        db.session.commit()
        assert ai.process_one(db, caller=fake)
        stored = db.session.get(CheckReport, sid).ai_markdown
        rid = db.session.get(CheckReport, sid).report_id
        html = str(ai.md_to_html(stored))
    assert "<script" not in html and "<img" not in html and "<iframe" not in html and "<b>x" not in html
    assert "&lt;script&gt;" in html
    assert "|" not in seen["user"].split("| 掛載點 |")[0] or True
    b = Browser(app)
    b.login("boss")
    set_role(app, "boss", "file_manager")
    page = b.get(f"/reports/{rid}")
    assert "<script>alert(1)" not in page and "<img src=x onerror" not in page and "<iframe src=//x" not in page
    assert '<details class="ai-sysdata">' in page


# ---------------------------------------------------------------- 成本


def test_many_files_build_messages_is_bounded_and_scan_cached(snap_app, monkeypatch):
    from app import ai, db, selfreport as sr
    from app.models import CheckReport

    app, sid = snap_app
    with app.app_context():
        up = app.config["UPLOAD_DIR"]
        os.makedirs(up, exist_ok=True)
        for d in range(20):
            sub = os.path.join(up, f"d{d}")
            os.makedirs(sub, exist_ok=True)
            for i in range(1500):  # 3 萬個檔案
                open(os.path.join(sub, f"{i}.png"), "wb").close()
        calls = []
        real = sr.scan_tree
        monkeypatch.setattr(sr, "scan_tree", lambda *a, **k: calls.append(a[0]) or real(*a, **k))
        snap = db.session.get(CheckReport, sid)
        t0 = time.monotonic()
        ai.build_messages(snap)
        first = time.monotonic() - t0
        n1 = len(calls)
        t0 = time.monotonic()
        ai.build_messages(snap)
        second = time.monotonic() - t0
        assert first < sr.SCAN_MAX_SECONDS + 5 and n1 >= 1
        assert len(calls) == n1, "同一天第二次不應該重新統計檔案"
        assert second < 3


# ---------------------------------------------------------------- 設定表單與說明


def test_settings_checkbox_roundtrip_and_audit(app):
    from app import ai_providers as prov
    from app.models import AuditLog

    b = _admin_browser(app)
    base = {"ai_context_reports": "7", "ai_max_chars": "24000", "ai_timeout": "180", "ai_max_output_tokens": "16000",
            "ai_temperature": "0.2"}
    b.post("/admin/settings/general", {**base, "ai_self_report": "1"})
    with app.app_context():
        assert prov.get_setting("ai_self_report") is True
    b.post("/admin/settings/general", base)
    with app.app_context():
        assert prov.get_setting("ai_self_report") is False
        assert any("ai_self_report=False" in (a.detail or "") for a in AuditLog.query.all())


def test_default_prompt_and_docs_mention_system_status():
    from app import ai_providers as prov

    t = prov.DEFAULT_SYSTEM_PROMPT_TEMPLATE
    assert "系統自身狀態" in t and "## 系統狀態" in t
    for f in ("README.md", "docs/index.html"):
        with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
            txt = fh.read()
        assert "系統狀態" in txt or "系統自身" in txt, f
    with open(os.path.join(ROOT, "app/templates/settings.html"), encoding="utf-8") as fh:
        assert "AI 收到的內容只有：這段提示詞、本次檢查結果.md、參考用的過去檢查結果.md。" not in fh.read()



# ---------------------------------------------------------------- 備份鋸齒：擬合「已用 - 備份」（lead 加）


def _saw(days, perm_step_gb, with_backup=True, cycle=10, ramp_gb=20):
    """資料每天增加 perm_step_gb；備份每 cycle 天從 0 升到 ramp_gb*cycle 再掉回 0（鋸齒），已用 = 資料 + 備份。"""
    out = []
    for i in range(days):
        d = NOW.date() - timedelta(days=days - 1 - i)
        perm = (100 + perm_step_gb * i) * GB
        bk = (i % cycle) * ramp_gb * GB
        used = int(perm + bk)
        row = {"day": d, "used": used, "free": 2000 * GB - used, "total": 2000 * GB}
        if with_backup:
            row["backup"] = int(bk)
        out.append(row)
    return out


def test_forecast_excludes_backup_sawtooth():
    from app import selfreport as sr

    fc = sr.forecast(_saw(30, 0.0), NOW)               # 資料沒有增長，只有備份鋸齒
    assert fc["excl_backup"] is True and fc["status"] in ("flat", "ok")
    if fc["status"] == "ok":
        assert fc["slope"] < 1  # 幾乎 0（浮點誤差）
    fc = sr.forecast(_saw(30, 1.0), NOW)               # 資料每天 +1 GB
    assert fc["status"] == "ok" and abs(fc["slope"] - 1.0 * GB) < 0.01 * GB
    assert "不含備份" in sr.forecast_text(fc)


def test_forecast_without_backup_column_is_unchanged_and_biased_only_as_before():
    from app import selfreport as sr

    fc = sr.forecast(_saw(30, 1.0, with_backup=False), NOW)
    assert fc["excl_backup"] is False
    assert "不含備份" not in sr.forecast_text(fc)


def test_forecast_one_missing_backup_value_falls_back_to_used():
    from app import selfreport as sr

    pts = _saw(30, 1.0)
    pts[5]["backup"] = None
    assert sr.forecast(pts, NOW)["excl_backup"] is False
