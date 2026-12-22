"""v5.10.0 日報系統自身狀態（app/selfreport.py）與 AI 分析的「系統狀態」：

- forecast()：線性、持平、遞減、鋸齒、取樣不足、不滿 7 天、超過 10 年、門檻邊界（純函式）
- 每日取樣（upsert 不重複）、維護服務每天一次、保留 400 天
- 檔案統計的上限、依檔案時間的成長估算
- build_messages：自訂提示詞下仍有系統狀態區塊、不進 snap.markdown / retrieve_context、關閉時與舊版完全相同、入口不變
- 隱私（沒有主機名稱 / IP / 網址 / 路徑 / 信箱）、儲存的建議附上程式彙整的資料表、HTML 跳脫、設定頁
"""

import os
import re
import time
from datetime import date, datetime, timedelta

import pytest

from test_flow import Browser, _admin_browser, set_role, submitted_report

NOW = datetime(2026, 12, 21, 9, 0, 0)
GB = 1024 ** 3


def series(days, step_gb, start_gb=100.0, total_gb=1000.0, end=NOW.date()):
    """days 天（含今天）的取樣，每天增加 step_gb。"""
    out = []
    for i in range(days):
        d = end - timedelta(days=days - 1 - i)
        used = int((start_gb + step_gb * i) * GB)
        out.append({"day": d, "used": used, "free": int(total_gb * GB) - used, "total": int(total_gb * GB)})
    return out


# ---------------------------------------------------------------- forecast（純函式）


def test_forecast_linear_growth():
    from app import selfreport as sr

    fc = sr.forecast(series(15, 2.0), NOW)  # 已用 128 GB、容量 1000 GB、每天 +2 GB
    assert fc["status"] == "ok" and fc["n"] == 15 and fc["span"] == 14
    assert fc["slope"] == pytest.approx(2.0 * GB, rel=1e-9)
    assert fc["days95"] == (950 - 128) / 2 and fc["date95"] == NOW.date() + timedelta(days=411)
    assert fc["days100"] == (1000 - 128) / 2 and fc["date100"] == NOW.date() + timedelta(days=436)
    text = sr.forecast_text(fc)
    assert "每日平均增長 2.0 GB／天" in text and "95%（危險等級）約 411 天後（2028-02-05）" in text
    assert "達到 100% 約 436 天後（2028-03-01）" in text


def test_forecast_flat_and_shrinking():
    from app import selfreport as sr

    flat = sr.forecast(series(10, 0.0), NOW)
    assert flat["status"] == "flat" and sr.forecast_text(flat).startswith("未呈增長")
    shrink = sr.forecast(series(10, -1.0), NOW)
    assert shrink["status"] == "flat" and shrink["days95"] is None and "未呈增長" in sr.forecast_text(shrink)


def test_forecast_sawtooth_backup_rotation():
    """備份保留份數輪替：用量先升後降（鋸齒）。30 天窗口涵蓋兩個週期時斜率接近 0，不會誇大。"""
    from app import selfreport as sr

    pts = []
    for i in range(30):
        d = NOW.date() - timedelta(days=29 - i)
        used = int((200 + (i % 14) * 3) * GB)  # 每 14 天一個週期，從 200 升到 239 再掉回 200
        pts.append({"day": d, "used": used, "free": 1000 * GB - used, "total": 1000 * GB})
    fc = sr.forecast(pts, NOW)
    assert fc["status"] in ("ok", "flat")
    if fc["status"] == "ok":
        assert fc["slope"] < 1.0 * GB  # 遠小於單日增量 3 GB（沒有被鋸齒的上升段誤導成每天 +3 GB）
        assert fc["days95"] > 700


def test_forecast_insufficient_samples():
    from app import selfreport as sr

    assert sr.forecast([], NOW)["status"] == "insufficient"
    two = [s for i, s in enumerate(series(15, 2.0)) if i in (0, 14)]  # 2 筆，跨 14 天：筆數不足
    assert sr.forecast(two, NOW)["status"] == "insufficient"
    fc = sr.forecast(series(4, 2.0), NOW)  # 4 筆但只涵蓋 3 天
    assert fc["status"] == "insufficient" and fc["n"] == 4 and fc["span"] == 3
    assert sr.forecast_text(fc) == "資料不足（已記錄 4 天，滿 7 天後可預估）"
    assert "None" not in sr.forecast_text(sr.forecast([], NOW)) and "資料不足（已記錄 0 天" in sr.forecast_text(sr.forecast([], NOW))


def test_forecast_exact_thresholds():
    from app import selfreport as sr

    assert sr.forecast(series(7, 1.0), NOW)["status"] == "insufficient"  # 7 筆但涵蓋 6 天
    assert sr.forecast(series(8, 1.0), NOW)["status"] == "ok"  # 涵蓋 7 天、8 筆
    three = [s for i, s in enumerate(series(8, 1.0)) if i in (0, 3, 7)]  # 剛好 3 筆、涵蓋 7 天
    assert sr.forecast(three, NOW)["status"] == "ok"
    three_short = [s for i, s in enumerate(series(8, 1.0)) if i in (1, 4, 7)]  # 3 筆、涵蓋 6 天
    assert sr.forecast(three_short, NOW)["status"] == "insufficient"


def test_forecast_window_is_last_30_days():
    from app import selfreport as sr

    old = series(60, 1.0)  # 60 天；只有最近 30 天（含今天）算
    fc = sr.forecast(old, NOW)
    assert fc["n"] == 30 and fc["span"] == 29
    older_only = series(10, 1.0, end=NOW.date() - timedelta(days=40))  # 全在窗口外
    assert sr.forecast(older_only, NOW)["status"] == "insufficient"


def test_forecast_huge_horizon_capped_at_10_years():
    from app import selfreport as sr

    fc = sr.forecast(series(10, 0.001, total_gb=100000.0), NOW)  # 每天 +1 MB、容量 100 TB
    assert fc["status"] == "ok" and fc["over95"] and fc["over100"] and fc["date95"] is None and fc["date100"] is None
    assert "預計達到 95%（危險等級）> 10 年，達到 100% > 10 年" in sr.forecast_text(fc)


def _exact_horizon(days95):
    """10 筆取樣、每天剛好增加 step：最後已用 100 GB、容量 1000 GB，(950 - 100) / step = days95 天達到 95%。"""
    step = 850 * GB / days95
    pts = []
    for i in range(10):
        used = int(100 * GB - step * (9 - i))
        pts.append({"day": NOW.date() - timedelta(days=9 - i), "used": used, "free": 1000 * GB - used - (0 if i == 9 else 0),
                    "total": 1000 * GB})
    pts[-1].update(used=100 * GB, free=900 * GB)
    # 最後一筆固定為 100 / 900，前面的點用等差推回去，所以斜率就是 step（最小平方法對完全線性的資料沒有誤差）
    for i, p in enumerate(pts[:-1]):
        p["used"] = int(100 * GB - step * (9 - i))
        p["free"] = 1000 * GB - p["used"]
    return pts


def test_forecast_horizon_boundary_3650_vs_3651_days():
    from app import selfreport as sr

    at = sr.forecast(_exact_horizon(3650), NOW)
    assert at["status"] == "ok" and at["days95"] == 3650 and not at["over95"]
    assert at["date95"] == NOW.date() + timedelta(days=3650)
    assert "約 3650 天後（" in sr.forecast_text(at) and "> 10 年" in sr.forecast_text(at)  # 100% 超過
    over = sr.forecast(_exact_horizon(3651), NOW)
    assert over["days95"] == 3651 and over["over95"] and over["date95"] is None
    assert "預計達到 95%（危險等級）> 10 年" in sr.forecast_text(over)


def test_forecast_already_over_threshold_and_full():
    from app import selfreport as sr

    pts = series(10, 1.0, start_gb=940.0, total_gb=1000.0)  # 最後 949 GB（94.9%），每天 +1 GB
    fc = sr.forecast(pts, NOW)
    assert fc["status"] == "ok" and fc["days95"] == 1
    pts = series(10, 1.0, start_gb=945.0, total_gb=1000.0)  # 最後 954 GB：已超過 95%
    fc = sr.forecast(pts, NOW)
    assert fc["days95"] == 0 and fc["date95"] == NOW.date() and "（危險等級）已達到" in sr.forecast_text(fc)
    full = [{"day": s["day"], "used": 1000 * GB, "free": 0, "total": 1000 * GB} for s in series(10, 0)]
    assert sr.forecast(full, NOW)["status"] == "full" and sr.forecast_text(sr.forecast(full, NOW)) == "空間已滿"


def test_fallback_forecast_text():
    from app import selfreport as sr

    t = sr.fallback_forecast(1 * GB, 100 * GB, 900 * GB, NOW.date())
    assert t.startswith("依檔案時間估算（僅截圖與 PDF，不含資料庫與備份）：每日約增 1.0 GB") and "95%（危險等級）約 850 天後" in t
    assert "最近沒有新增檔案" in sr.fallback_forecast(0, 1, 1, NOW.date())
    assert sr.fallback_forecast(None, 1, 1) is None
    assert "100%> 10 年" in sr.fallback_forecast(1, 10, 10 ** 12, NOW.date())


# ---------------------------------------------------------------- 文字與隱私


def test_scrub_removes_hosts_ips_urls_paths():
    from app import selfreport as sr

    raw = ("無法連線 ldaps://dc01.corp.example.com:636 (10.20.30.40)，信箱 ops@corp.example.com，"
           "檔案 /var/backups/rallydrs/cfxd/20261201 與 fe80::1ff:fe23:4567:890a，主機 nas01.corp.local 逾時 02:30:15")
    out = sr.scrub(raw, limit=500)
    for bad in ("dc01", "corp.example.com", "10.20.30.40", "ops@", "/var/backups", "fe80", "nas01", "ldaps://"):
        assert bad not in out, (bad, out)
    assert "02:30:15" in out  # 時間不是 IPv6
    assert "|" not in sr.scrub("a|b") and sr.scrub("x" * 200).endswith("…")
    assert sr.scrub("磁碟 / 使用率 85.2%（剩 12.3 GB）v5.10.0", limit=200) == "磁碟 / 使用率 85.2%（剩 12.3 GB）v5.10.0"


def test_md_to_html_tables_and_escaping():
    from app.ai import md_to_html

    md = ("## 系統狀態\n- 正常 <b>x</b>\n\n| 掛載點 | 已用 |\n|---|---|\n| / | 12.3 GB |\n| <script>alert(1)</script> | **9** |\n\n結尾")
    html = str(md_to_html(md))
    assert '<div class="table-scroll"><table class="list">' in html and "<th>掛載點</th>" in html and "<td>12.3 GB</td>" in html
    assert "<script>" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html and "<td><strong>9</strong></td>" in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html and html.rstrip().endswith("<p>結尾</p>")
    assert "<table" not in str(md_to_html("只有 | 一個 | 直線的段落"))  # 不以 | 開頭不是表格


def test_md_to_html_collapses_system_data_only_after_marker():
    from app.ai import SELF_REPORT_APPENDIX, md_to_html

    html = str(md_to_html(f"## 建議\n- a\n\n{SELF_REPORT_APPENDIX}\n\n**儲存空間**\n\n| a | b |\n|---|---|\n| 1 | <i>2</i> |"))
    assert html.count("<details") == 1 and html.rstrip().endswith("</table></div>\n</details>") and "&lt;i&gt;2&lt;/i&gt;" in html
    assert "<details" not in str(md_to_html("## 建議\n- a"))


# ---------------------------------------------------------------- 檔案統計


def test_scan_tree_sizes_dedupe_and_caps(tmp_path):
    from app import selfreport as sr

    d = tmp_path / "up"
    (d / "1").mkdir(parents=True)
    now = time.time()
    for name, size, age_days in (("1/a.png", 1000, 1), ("1/b.png", 2000, 10), ("c.png", 4000, 100)):
        p = d / name
        p.write_bytes(b"x" * size)
        os.utime(p, (now - age_days * 86400, now - age_days * 86400))
    os.link(d / "c.png", d / "hardlink.png")
    budget = {"files": 100, "deadline": time.monotonic() + 5}
    r = sr.scan_tree(str(d), now, budget)
    assert r["complete"] and r["files"] == 4 and r["bytes"] == 1000 + 2000 + 4000 * 2 and r["recent_bytes"] == 3000
    assert abs(r["oldest"] - (now - 100 * 86400)) < 5
    r = sr.scan_tree(str(d), now, {"files": 100, "deadline": time.monotonic() + 5}, dedupe=True)
    assert r["files"] == 3 and r["bytes"] == 7000  # 硬連結共用的檔案只算一次
    r = sr.scan_tree(str(d), now, {"files": 2, "deadline": time.monotonic() + 5})
    assert not r["complete"] and r["files"] == 2  # 檔案數上限
    r = sr.scan_tree(str(d), now, {"files": 10 ** 6, "deadline": time.monotonic() - 1})
    assert r["complete"] or r["files"] <= 500  # 時間上限每 500 個檔案檢查一次
    assert sr.scan_tree(str(tmp_path / "nope"), now, budget)["exists"] is False


def test_scan_tree_time_cap(tmp_path):
    from app import selfreport as sr

    d = tmp_path / "many"
    d.mkdir()
    for i in range(1200):
        (d / f"{i}.x").write_bytes(b"1")
    r = sr.scan_tree(str(d), time.time(), {"files": 10 ** 6, "deadline": time.monotonic() - 1})
    assert not r["complete"] and r["files"] < 1200


def test_growth_per_mount_uses_oldest_file_within_30_days():
    from app import selfreport as sr

    now = NOW
    scan = {"dirs": {"upload": {"exists": True, "mount": "/", "oldest": now.timestamp() - 10 * 86400, "recent_bytes": 10 * GB},
                     "pdf": {"exists": True, "mount": "/", "oldest": now.timestamp() - 200 * 86400, "recent_bytes": 3 * GB},
                     "backup": {"exists": True, "mount": "/", "oldest": 0, "recent_bytes": 999 * GB}}}
    g = sr.growth_per_mount(scan, now)
    assert g == {"/": pytest.approx(10 * GB / 10 + 3 * GB / 30)}  # 備份不算；系統只有 10 天就用 10 天；超過 30 天以 30 天算
    assert sr.growth_per_mount(None, now) == {}


# ---------------------------------------------------------------- 每日取樣（需要資料庫）


def _isolated_samples(app):
    """測試環境的磁碟是真的：把 doctor.storage() 換成固定值，取樣內容可預期。"""
    from app import doctor

    state = {"used": 100 * GB}

    def fake_storage():
        used = state["used"]
        total = 1000 * GB
        pct = used / total * 100
        return [{"mount": "/", "uses": "資料庫與正式 PDF、截圖、備份、系統", "total": total, "used": used, "free": total - used,
                 "pct": pct, "level": doctor.storage_level(pct)}]

    return state, fake_storage


def test_record_sample_is_idempotent_and_updates_same_day(app, monkeypatch):
    from app import db, doctor, selfreport as sr
    from app.models import StorageSample

    state, fake = _isolated_samples(app)
    monkeypatch.setattr(doctor, "storage", fake)
    with app.app_context():
        sr.record_sample(NOW, scan={"day": NOW.date().isoformat(), "db_bytes": 5 * GB, "db_mount": "/", "dirs": {
            "pdf": {"exists": True, "mount": "/", "bytes": 1 * GB, "complete": True},
            "upload": {"exists": True, "mount": "/", "bytes": 2 * GB, "complete": True},
            "backup": {"exists": True, "mount": "/", "bytes": 3 * GB, "complete": False}}})
        db.session.commit()
        rows = StorageSample.query.all()
        assert len(rows) == 1 and rows[0].day == NOW.date() and rows[0].mount == "/" and rows[0].used == 100 * GB
        assert (rows[0].db_bytes, rows[0].pdf_bytes, rows[0].upload_bytes) == (5 * GB, 1 * GB, 2 * GB)
        assert rows[0].backup_bytes is None  # 沒有統計完整的不寫
        state["used"] = 101 * GB  # 同一天再取樣：更新，不新增
        sr.record_sample(NOW + timedelta(hours=5), scan={})
        sr.record_sample(NOW + timedelta(hours=6), scan={})
        db.session.commit()
        rows = StorageSample.query.all()
        assert len(rows) == 1 and rows[0].used == 101 * GB
        sr.record_sample(NOW + timedelta(days=1), scan={})  # 隔天：新增一列
        db.session.commit()
        assert StorageSample.query.count() == 2
        assert [s["used"] for s in sr.load_samples("/")] == [101 * GB, 101 * GB]


def test_tick_once_per_day_purges_and_portal_samples_too(app, monkeypatch):
    from app import db, doctor, selfreport as sr, sysconf
    from app.models import StorageSample

    _, fake = _isolated_samples(app)
    monkeypatch.setattr(doctor, "storage", fake)
    with app.app_context():
        old_day = NOW.date() - timedelta(days=sr.KEEP_DAYS + 5)
        db.session.add_all([StorageSample(day=old_day, mount="/", used=1, free=1, total=2),
                            StorageSample(day=NOW.date() - timedelta(days=sr.KEEP_DAYS - 5), mount="/", used=1, free=1, total=2)])
        db.session.commit()
        assert sr.tick(NOW) is True
        assert sysconf.get(sr.SAMPLE_DAY_KEY) == NOW.date().isoformat()
        days = sorted(r.day for r in StorageSample.query.all())
        assert old_day not in days and NOW.date() in days and len(days) == 2  # 超過 400 天的清除
        assert sr.tick(NOW + timedelta(hours=3)) is False  # 同一天不再做
        assert StorageSample.query.filter_by(day=NOW.date()).count() == 1
        assert sr.tick(NOW + timedelta(days=1)) is True
        monkeypatch.setattr("app.naming.is_portal", lambda: True)
        assert sr.tick(NOW + timedelta(days=2)) is True  # v5.11.0：入口也取樣（主機分析的預估）


def test_maint_tick_records_sample(app, monkeypatch):
    from app import db, doctor, maint, sysconf
    from app.models import StorageSample

    _, fake = _isolated_samples(app)
    monkeypatch.setattr(doctor, "storage", fake)
    with app.app_context():
        sysconf.put("backup_enabled", False)
        sysconf.put("health_enabled", False)
        db.session.commit()
        maint.tick(NOW)
        assert StorageSample.query.count() == 1


def test_legacy_migration_ignores_maint_samples(app, tmp_path):
    """維護服務先啟動、已寫入每日取樣與統計時，v4 轉入（目標必須是全新的資料庫）不會被拒絕。"""
    from test_sqlite_migrate import make_legacy_sqlite

    from app import db, sysconf
    from app.models import StorageSample

    src = tmp_path / "dailyreport.db"
    make_legacy_sqlite(src, app)
    with app.app_context():
        db.session.add(StorageSample(day=NOW.date(), mount="/", used=1, free=1, total=2))
        sysconf.put("selfreport_sample_day", NOW.date().isoformat())
        sysconf.put("selfreport_scan", {"day": NOW.date().isoformat()})
        db.session.commit()
    res = app.test_cli_runner().invoke(args=["migrate-from-sqlite", "--source", str(src)])
    assert res.exit_code == 0, res.output  # 沒有被「目標資料庫已有資料」拒絕（轉入會清空資料表，取樣之後由維護服務重新累積）


# ---------------------------------------------------------------- collect / to_markdown


def _health(items):
    from app import doctor

    return {"at": NOW.isoformat(timespec="seconds"), "trigger": "scheduled", **doctor.summarize(items), "items": items}


def test_collect_and_markdown_core(app, monkeypatch):
    from app import db, doctor, selfreport as sr, sysconf
    from app.models import StorageSample

    state, fake = _isolated_samples(app)
    state["used"] = 970 * GB  # 97%：危險等級
    monkeypatch.setattr(doctor, "storage", fake)
    with app.app_context():
        for i in range(10):  # 已有 10 天取樣，每天 +1 GB
            d = NOW.date() - timedelta(days=9 - i)
            db.session.add(StorageSample(day=d, mount="/", used=(960 + i) * GB, free=(40 - i) * GB, total=1000 * GB))
        db.session.commit()
        state["used"] = 969 * GB
        sysconf.put("health_last", _health([
            {"group": "儲存空間", "name": "磁碟 /", "status": "danger", "detail": "已用 969.0 GB / 共 1000.0 GB（96.9%）", "fix": ""},
            {"group": "HTTPS", "name": "憑證", "status": "warn", "detail": "自簽，host.corp.example.com，剩 20 天到期（2027-01-10）", "fix": ""},
            {"group": "設定", "name": "SECRET_KEY", "status": "ok", "detail": "64 字元", "fix": ""}]))
        db.session.commit()
        data = sr.collect(NOW)
        md = sr.to_markdown(data)
        assert data["version"].startswith("v") and not data["errors"]
        m = data["storage"]["mounts"][0]
        assert m["level"] == "danger" and m["forecast"]["status"] == "ok" and m["forecast"]["days95"] == 0 and m["fallback_text"] is None
        assert "| / | 資料庫與正式 PDF、截圖、備份、系統 | 969.0 GB | 31.0 GB | 1000.0 GB | 96.9% | 危險 |" in md
        assert "已達到" in md and "每日平均增長" in md
        assert "【危險】儲存空間 磁碟 /" in md and "【注意】HTTPS 憑證" in md and "SECRET_KEY" not in md
        assert "【注意】HTTPS 憑證：自簽，<主機>，剩 20 天到期（2027-01-10）" in md and "corp.example.com" not in md
        assert "- HTTPS 憑證：" not in md  # 有異常時不重複列
        assert any("使用率 96.9%" in r for r in data["risks"]) and "系統判定需注意的項目" in md
        assert StorageSample.query.filter_by(day=NOW.date()).one().used == 969 * GB  # collect 順便更新今天的取樣
        assert "每日取樣" not in "".join(data["errors"])


def test_markdown_cert_line_when_ok(app):
    from app import db, selfreport as sr, sysconf

    with app.app_context():
        sysconf.put("health_last", _health([{"group": "HTTPS", "name": "憑證", "status": "ok",
                                             "detail": "公司 CA，host.corp.example.com，剩 200 天到期（2027-07-09）", "fix": ""}]))
        db.session.commit()
        md = sr.to_markdown(sr.collect(NOW))
        assert "- HTTPS 憑證：剩 200 天到期（2027-07-09）" in md and "沒有異常項目" in md and "corp.example.com" not in md


def test_collect_insufficient_samples_uses_file_time_estimate(app, monkeypatch):
    from app import db, doctor, selfreport as sr

    _, fake = _isolated_samples(app)
    monkeypatch.setattr(doctor, "storage", fake)
    with app.app_context():
        up = app.config["UPLOAD_DIR"]
        os.makedirs(up, exist_ok=True)
        now_ts = NOW.timestamp()
        for i in range(3):
            p = os.path.join(up, f"{i}.png")
            with open(p, "wb") as fh:
                fh.write(b"x" * (1024 * 1024))
            os.utime(p, (now_ts - 2 * 86400, now_ts - 2 * 86400))  # 2 天前產生 3 MB
        data = sr.collect(NOW)
        m = data["storage"]["mounts"][0]
        assert m["forecast"]["status"] == "insufficient"
        assert m["forecast_text"] == "資料不足（已記錄 1 天，滿 7 天後可預估）"
        assert "依檔案時間估算（僅截圖與 PDF，不含資料庫與備份）：每日約增 1.5 MB" in m["fallback_text"]
        md = sr.to_markdown(data)
        assert "資料不足（已記錄 1 天" in md and "依檔案時間估算" in md
        assert "截圖 3.0 MB" in md  # 元件大小


def test_collect_survives_section_failure(app, monkeypatch):
    from app import selfreport as sr

    def boom(now):
        raise RuntimeError("壞掉了 host.example.com")

    monkeypatch.setattr(sr, "_backup", boom)
    with app.app_context():
        data = sr.collect(NOW)
        assert "備份" in data["errors"] and data["storage"] is not None
        md = sr.to_markdown(data)
        assert "以下資料無法取得：備份" in md and "example.com" not in md


def test_markdown_privacy_no_hosts_ips_paths(app, monkeypatch):
    from app import db, selfreport as sr, sysconf

    items = [
        {"group": "AD", "name": "ldaps://dc01.corp.example.com", "status": "fail", "detail": "無法連線 10.1.2.3:636 dc01.corp.example.com", "fix": ""},
        {"group": "備份", "name": "備份位置", "status": "warn", "detail": "/mnt/nas01/rallydrs/cfxd 不可寫入，寄給 admin@corp.example.com", "fix": ""},
        {"group": "設定", "name": "網址", "status": "alert", "detail": "https://cfxd.drs.corp.example.com/login 與 fe80::1:2:3:4 不符", "fix": ""}]
    with app.app_context():
        sysconf.put("health_last", _health(items))
        db.session.commit()
        md = sr.to_markdown(sr.collect(NOW))
    assert not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", md)
    assert not re.search(r"https?://|@|[a-z0-9-]+\.(?:com|net|org|local|tw)\b|nas01|dc01", md, re.I)
    assert "/mnt/nas01" not in md and "fe80" not in md
    assert os.path.isabs(app.instance_path) and app.instance_path not in md
    assert os.uname().nodename not in md or os.uname().nodename in ("localhost", "")
    assert "【失敗】" in md and "【告警】" in md and "【注意】" in md and len(md) < 6000


# ---------------------------------------------------------------- AI 訊息


CUSTOM_PROMPT = "你是 Test 公司每日維運日報的審核助理。\n1. 只能根據使用者提供的「檢查結果.md」內容回答，不可以推測或編造。"


@pytest.fixture
def snap_app(app):
    """一份已送審的日報 + 它的檢查結果快照；回傳 (app, snap_id)。"""
    from app.models import CheckReport

    alice = Browser(app)
    alice.login("alice")
    rid = submitted_report(app, alice, "2026-11-02")
    with app.app_context():
        snap = CheckReport.query.filter_by(report_id=rid).order_by(CheckReport.id.desc()).first()
        return app, snap.id


def _messages(app, snap_id, **kw):
    from app import ai, db
    from app.models import CheckReport

    snap = db.session.get(CheckReport, snap_id)
    return snap, ai.build_messages(snap, **kw)


def test_build_messages_with_custom_prompt_has_block_outside_snap_markdown(snap_app):
    from app import ai, db
    from app import ai_providers as prov

    app, sid = snap_app
    with app.app_context():
        prov.set_setting("ai_system_prompt", CUSTOM_PROMPT)
        prov.set_setting("ai_context_reports", 0)
        db.session.commit()
        snap, msgs = _messages(app, sid)
        assert msgs[0] == {"role": "system", "content": CUSTOM_PROMPT}  # 沒有動到自訂的系統提示詞
        user = msgs[1]["content"]
        assert ai.SELF_REPORT_TITLE in user and "不是檢查結果.md" in user and "也不要拿它判斷異常連續性" in user
        assert "儲存空間" in user and "| 掛載點 |" in user and "預估剩餘時間" in user
        assert "「## 系統狀態」" in user and "不禁止你使用這個區塊" in user and "逐字引用" in user
        assert "不要因此建議退回日報" in user
        assert user.index(ai.SELF_REPORT_TITLE) > user.index("以下是 ") and user.endswith("不要編造表裡沒有的數字、設備或日期。")
        assert "系統自身" not in snap.markdown and "掛載點" not in snap.markdown  # 不進檢查結果.md
        days, rejected = ai.retrieve_context(snap)
        assert not any("掛載點" in md or "系統自身" in md for _, _, md in days + rejected)


def test_build_messages_toggle_off_is_identical_to_before(snap_app):
    from app import ai, db
    from app import ai_providers as prov

    app, sid = snap_app
    with app.app_context():
        prov.set_setting("ai_system_prompt", CUSTOM_PROMPT)
        prov.set_setting("ai_context_reports", 0)
        prov.set_setting("ai_self_report", False)
        db.session.commit()
        snap, msgs = _messages(app, sid)
        # 舊版（v5.9.0）的組法：單一檢查結果.md 區塊 + 自訂提示詞
        expect = f"以下是 {snap.report.doc_no}（{snap.report.report_date}）的檢查結果.md：\n\n{ai._clip(snap.markdown, prov.get_setting('ai_max_chars'))}"
        assert msgs == [{"role": "system", "content": CUSTOM_PROMPT}, {"role": "user", "content": expect}]
        assert ai.SELF_REPORT_TITLE not in expect and prov.get_setting("ai_self_report") is False
        on, _ = None, None
        prov.set_setting("ai_self_report", True)
        db.session.commit()
        _, msgs_on = _messages(app, sid)
        assert msgs_on[1]["content"].startswith(expect) and len(msgs_on[1]["content"]) > len(expect)
        assert ai.collect_self_report() is not None
        prov.set_setting("ai_self_report", False)
        db.session.commit()
        assert ai.collect_self_report() is None
    assert prov.EXTRA_DEFAULTS == {"ai_self_report": True} and "ai_self_report" not in prov.DEFAULTS  # 預設開啟，不改 golden 傾印的 DEFAULTS


def test_build_messages_portal_unchanged(snap_app, monkeypatch):
    from app import ai, db
    from app import ai_providers as prov

    app, sid = snap_app
    with app.app_context():
        prov.set_setting("ai_system_prompt", CUSTOM_PROMPT)
        prov.set_setting("ai_context_reports", 0)
        db.session.commit()
        monkeypatch.setattr("app.naming.is_portal", lambda: True)
        assert ai.self_report_enabled() is False and ai.collect_self_report() is None
        _, msgs = _messages(app, sid)
        assert ai.SELF_REPORT_TITLE not in msgs[1]["content"]


def test_build_messages_survives_collect_failure(snap_app, monkeypatch):
    from app import ai, db, selfreport

    app, sid = snap_app
    with app.app_context():
        monkeypatch.setattr(selfreport, "collect", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
        snap, msgs = _messages(app, sid)
        assert ai.SELF_REPORT_TITLE not in msgs[1]["content"] and "以下是 " in msgs[1]["content"]
        assert db.session.get(type(snap), sid) is not None


def test_build_messages_clips_block(snap_app, monkeypatch):
    from app import ai, db, selfreport

    app, sid = snap_app
    with app.app_context():
        monkeypatch.setattr(selfreport, "to_markdown", lambda data: "字" * 20000)
        md = ai.collect_self_report()[1]
        assert len(md) < selfreport.BLOCK_MAX_CHARS + 40 and md.endswith("以下省略）")


def test_suggest_stores_system_table_and_renders_escaped(snap_app):
    """儲存的建議 = 模型的回答 + 程式彙整的資料表（模型沒寫「系統狀態」也有）；頁面跳脫 HTML。"""
    from app import ai, db
    from app import ai_providers as prov
    from app.models import AIProvider, CheckReport

    app, sid = snap_app
    seen = {}

    def fake(p, key, system, user, opts):
        seen["system"], seen["user"] = system, user
        return prov.Reply("## 建議\n- 可核准 <img src=x onerror=alert(1)>\n## 系統狀態\n- 儲存 <script>x</script>", "m", 10, 5)

    with app.app_context():
        prov.set_setting("ai_enabled", True)
        prov.set_setting("ai_system_prompt", CUSTOM_PROMPT)
        db.session.add(AIProvider(name="Local", preset="ollama", kind="openai", base_url="http://x/v1", model="q",
                                  billing="self_hosted", external=False))
        snap = db.session.get(CheckReport, sid)
        snap.ai_status = "pending"
        db.session.commit()
        assert ai.process_one(db, caller=fake)
        snap = db.session.get(CheckReport, sid)
        assert snap.ai_status == "done" and snap.ai_error is None
        assert seen["system"] == CUSTOM_PROMPT and ai.SELF_REPORT_TITLE in seen["user"]
        stored = snap.ai_markdown
        assert ai.SELF_REPORT_APPENDIX in stored and stored.index("## 系統狀態") < stored.index(ai.SELF_REPORT_APPENDIX)
        table = stored.split(ai.SELF_REPORT_APPENDIX, 1)[1].strip()
        assert table in seen["user"]  # 附在建議後面的，與送給模型的是同一份（沒有重算）
        assert "| 掛載點 |" in table and "預估剩餘時間" in table
    b = Browser(app)
    b.login("boss")
    set_role(app, "boss", "file_manager")
    with app.app_context():
        rid = db.session.get(CheckReport, sid).report_id
    html = b.get(f"/reports/{rid}")
    assert '<details class="ai-sysdata"><summary>系統狀態數據（系統自動彙整）' in html and '<table class="list">' in html and "<th>掛載點</th>" in html
    assert html.index("<h4>系統狀態</h4>") < html.index('class="ai-sysdata"') < html.index("<th>掛載點</th>") < html.index("</details>", html.index("<th>掛載點</th>"))
    assert "<script>x" not in html and "&lt;script&gt;x&lt;/script&gt;" in html and "<img src=x" not in html


def test_suggest_without_self_report_has_no_appendix(snap_app):
    from app import ai, db
    from app import ai_providers as prov
    from app.models import AIProvider, CheckReport

    app, sid = snap_app
    with app.app_context():
        prov.set_setting("ai_enabled", True)
        prov.set_setting("ai_self_report", False)
        db.session.add(AIProvider(name="Local", preset="ollama", kind="openai", base_url="http://x/v1", model="q",
                                  billing="self_hosted", external=False))
        snap = db.session.get(CheckReport, sid)
        snap.ai_status = "pending"
        db.session.commit()
        assert ai.process_one(db, caller=lambda *a: prov.Reply("## 建議\n可核准", "m", 1, 1))
        assert db.session.get(CheckReport, sid).ai_markdown == "## 建議\n可核准"


# ---------------------------------------------------------------- 設定頁


def test_settings_page_toggle_preview_and_hint(app):
    from app import ai_providers as prov

    b = _admin_browser(app)
    html = b.get("/admin/settings/ai")
    assert 'name="ai_self_report" value="1" checked' in html  # 預設開啟
    assert "日報系統自身的狀態" in html and "上方「一般設定」可以關閉" in html
    assert "預覽目前送給 AI 的「系統自身狀態」" in html and "<th>掛載點</th>" in html
    assert "AI 收到的內容只有：這段提示詞、本次檢查結果.md、參考用的過去檢查結果.md。" not in html
    b.post("/admin/settings/general", {"ai_enabled": "1", "ai_context_reports": "7", "ai_max_chars": "24000",
                                       "ai_timeout": "180", "ai_max_output_tokens": "16000", "ai_temperature": "0.2"})
    with app.app_context():
        assert prov.get_setting("ai_self_report") is False  # 沒勾 = 關閉
    html = b.get("/admin/settings/ai")
    assert 'name="ai_self_report" value="1" checked' not in html and "預覽目前送給 AI" not in html
    b.post("/admin/settings/general", {"ai_self_report": "1", "ai_context_reports": "7", "ai_max_chars": "24000",
                                       "ai_timeout": "180", "ai_max_output_tokens": "16000", "ai_temperature": "0.2"})
    with app.app_context():
        assert prov.get_setting("ai_self_report") is True


def test_default_prompt_mentions_system_status(app):
    from app import ai_providers as prov

    with app.app_context():
        p = prov.default_system_prompt()
    assert "「檢查結果.md」與「系統自身狀態」" in p and p.rstrip().splitlines()[-2] == "## 系統狀態"
