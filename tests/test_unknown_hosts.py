"""入口：未知子網域的連線紀錄（app/portal/unknown_hosts.py）。nginx 的萬用 server 寫 JSON 一行一筆，
入口的維護服務讀入「疑似異常連線」：只認 *.<網域>、略過格式錯誤與超長的行、略過主機 doctor 的本機檢查、
記住讀到哪裡（輪替、清空）、與專案相同的節流。"""

import json
import os
from datetime import datetime, timedelta

import pytest


def _line(ip="203.0.113.7", host="xxx.drs.test", uri="/foo?a=1", m="GET", ua="curl/8", probe="", t=None):
    t = t or datetime.now().astimezone().isoformat(timespec="seconds")
    return json.dumps({"t": t, "ip": ip, "host": host, "sni": host, "m": m, "uri": uri, "ua": ua, "st": 303,
                       "probe": probe}) + "\n"


@pytest.fixture
def ulog(portal_app, tmp_path):
    path = tmp_path / "unknown-host.log"
    portal_app.config["DR_UNKNOWN_HOST_LOG"] = str(path)
    return path


def _rows(app):
    from app.models import AuditLog

    with app.app_context():
        return [(a.target, a.detail) for a in AuditLog.query.filter_by(action="suspicious_access").order_by(AuditLog.id)]


def _ingest(app, now=None):
    from app.portal import unknown_hosts

    with app.app_context():
        return unknown_hosts.ingest(now)


def test_only_valid_lines_recorded(portal_app, ulog):
    ulog.write_text(
        _line(ip="203.0.113.7", uri="/foo?secret=1")
        + "{not json\n"
        + _line(ip="203.0.113.8", ua="x" * 70000)  # 超過 64 KB：只記來源與主機
        + _line(ip="203.0.113.9", host="other.example")  # 不是本網域
        + _line(ip="203.0.113.10", host="drs.test.evil")
        + _line(ip="127.0.0.1", host="zz-doctor.drs.test", probe="1")  # 主機 doctor
        + "\n")
    assert _ingest(portal_app) == 2
    (ip, d), (ip2, d2) = _rows(portal_app)
    assert ip2 == "203.0.113.8" and "紀錄過長或格式不正確，只記來源與主機" in d2 and "xxxx" not in d2
    assert ip == "203.0.113.7"
    assert d.startswith("疑似異常連線：未知子網域 xxx.drs.test；GET /foo（含查詢字串）；來源 203.0.113.7；")
    assert "secret" not in d and d.endswith("；主機 xxx.drs.test")
    # 位移已記住：再跑一次不重複
    assert _ingest(portal_app) == 0 and len(_rows(portal_app)) == 2


def test_connection_without_request_not_recorded(portal_app, ulog):
    """只完成 TLS 交握沒有送出請求（openssl s_client、憑證監控）或請求行無法解析：nginx 記 400、主機是 server_name 字面、
    方法是空的；不是對網址的訪問，不記（與其他 nginx 層的拒絕相同）。"""
    no_req = json.dumps({"t": datetime.now().astimezone().isoformat(timespec="seconds"), "ip": "203.0.113.20",
                         "host": "*.drs.test", "sni": "typo.drs.test", "m": "", "uri": "", "ua": "", "st": 400,
                         "probe": ""}) + "\n"
    ulog.write_text(no_req + _line(ip="203.0.113.21", m="") + _line(ip="203.0.113.22", host="*.drs.test")
                    + _line(ip="203.0.113.23"))
    assert _ingest(portal_app) == 1
    assert [ip for ip, _ in _rows(portal_app)] == ["203.0.113.23"]


def test_probe_header_from_other_ip_is_recorded(portal_app, ulog):
    ulog.write_text(_line(ip="198.51.100.4", probe="1") + _line(ip="127.0.0.1", probe=""))
    assert _ingest(portal_app) == 2
    assert [ip for ip, _ in _rows(portal_app)] == ["198.51.100.4", "127.0.0.1"]


def test_incomplete_line_waits(portal_app, ulog):
    full = _line(ip="203.0.113.7")
    ulog.write_text(full[:20])
    assert _ingest(portal_app) == 0
    with open(ulog, "a") as fh:
        fh.write(full[20:])
    assert _ingest(portal_app) == 1


def test_rotation_reads_rest_of_old_file(portal_app, ulog):
    ulog.write_text(_line(ip="203.0.113.1"))
    assert _ingest(portal_app) == 1
    with open(ulog, "a") as fh:
        fh.write(_line(ip="203.0.113.2"))
    os.rename(ulog, str(ulog) + ".1")  # logrotate（沒有 copytruncate）
    ulog.write_text(_line(ip="203.0.113.3"))
    assert _ingest(portal_app) == 2
    assert [ip for ip, _ in _rows(portal_app)] == ["203.0.113.1", "203.0.113.2", "203.0.113.3"]
    assert _ingest(portal_app) == 0


def test_truncation_resets(portal_app, ulog):
    ulog.write_text(_line(ip="203.0.113.1") + _line(ip="203.0.113.2"))
    assert _ingest(portal_app) == 2
    with open(ulog, "w") as fh:  # 同一個 inode 被清空後重新寫入
        fh.write(_line(ip="203.0.113.5"))
    assert _ingest(portal_app) == 1
    assert _rows(portal_app)[-1][0] == "203.0.113.5"


def test_throttled_like_projects(portal_app, ulog):
    from app import access_gate
    from app.models import GateHit

    ulog.write_text("".join(_line(ip="203.0.113.7", uri=f"/p{i}") for i in range(20)))
    assert _ingest(portal_app) == 20
    assert len(_rows(portal_app)) == 1
    with portal_app.app_context():
        assert GateHit.query.filter_by(ip="203.0.113.7").one().suppressed == 19
        access_gate.flush(datetime.now() + timedelta(minutes=11))
    assert "203.0.113.7 在" in _rows(portal_app)[-1][1] and "（合併記錄）：來源 203.0.113.7 在" in _rows(portal_app)[-1][1] and "另有 19 次" in _rows(portal_app)[-1][1]


def test_missing_file_and_limits(portal_app, ulog):
    from app.portal import unknown_hosts

    assert _ingest(portal_app) == 0  # 不存在不是錯誤
    ulog.write_text("".join(_line(ip=f"10.9.{i // 250}.{i % 250}") for i in range(unknown_hosts.MAX_LINES + 10)))
    first = _ingest(portal_app)
    assert first == unknown_hosts.MAX_LINES  # 每輪最多 5000 行
    total = first
    while True:
        n = _ingest(portal_app)
        if not n:
            break
        total += n
    assert total == unknown_hosts.MAX_LINES + 10


def test_health_items(portal_app, ulog):
    from app import doctor

    with portal_app.app_context():
        items = {i["name"]: i for i in doctor.run_portal()}
    assert items["未知子網域紀錄"]["status"] == "ok"
    assert items["疑似異常連線（未知子網域）"]["status"] == "ok"
    ulog.write_text(_line(ip="203.0.113.7") + _line(ip="203.0.113.8"))
    _ingest(portal_app)
    with portal_app.app_context():
        items = {i["name"]: i for i in doctor.run_portal()}
    it = items["疑似異常連線（未知子網域）"]
    assert it["status"] == "warn" and it["detail"].startswith("過去 24 小時 2 次；來源：")
    assert items["未知子網域紀錄"]["status"] == "ok"


def test_maint_tick_ingests(portal_app, ulog):
    from app import maint

    ulog.write_text(_line(ip="203.0.113.7"))
    with portal_app.app_context():
        maint.tick()
    assert [ip for ip, _ in _rows(portal_app)] == ["203.0.113.7"]


def test_portal_audit_page_shows_rows(portal_app, ulog):
    import re

    ulog.write_text(_line(ip="203.0.113.7"))
    _ingest(portal_app)
    from app import db
    from app.models import User

    with portal_app.app_context():
        u = User(username="li.dahua", display_name="李大華", kind="ad")
        u.set_role("member")
        u.sys_admin = True
        db.session.add(u)
        db.session.commit()
    c = portal_app.test_client()
    html = c.get("/admin").get_data(as_text=True)
    tok = re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)
    r = c.post("/admin", data={"username": "li.dahua", "password": "a-very-long-pass", "method": "ad",
                               "csrf_token": tok})
    assert r.status_code == 302
    html = c.get("/admin/audit?action=suspicious_access").get_data(as_text=True)
    assert "未知子網域 xxx.drs.test" in html and "203.0.113.7" in html
    assert "來源 IP 為 nginx 看到的連線位址" in html


# ---------------------------------------------------------------- 審查發現的回歸測試


def test_non_utf8_and_long_lines_still_recorded(portal_app, ulog):
    """nginx 的 escape=json 不轉換 0x80 以上的位元組；用戶端送的 User-Agent / 網址可以讓一行不是 UTF-8 或很長。
    這些連線仍要記錄（來源 IP 與主機）。"""
    bad = _line(ip="203.0.113.21", uri="/admin/badutf8-probe", ua="x__y").encode().replace(b"x__y", b"x\xffy")
    longer = _line(ip="203.0.113.22", uri="/admin/secret-probe", ua="A" * 5000).encode()
    with open(ulog, "wb") as fh:
        fh.write(bad + longer)
    assert b"\xff" in bad
    assert _ingest(portal_app) == 2
    rows = dict(_rows(portal_app))
    assert "GET /admin/badutf8-probe" in rows["203.0.113.21"] and "瀏覽器 x\ufffdy" in rows["203.0.113.21"]
    assert "GET /admin/secret-probe" in rows["203.0.113.22"]


def test_rotation_backlog_read_across_ticks(portal_app, ulog):
    """輪替前的檔案超過一輪的上限時，下一輪繼續讀，不會丟掉（攻擊者可以先灌大量紀錄再等每天的輪替）。"""
    from app.portal import unknown_hosts

    ulog.write_text("")
    assert _ingest(portal_app) == 0  # 記住 inode
    flood = "".join(_line(ip="198.51.100.1", host="flood.drs.test", uri=f"/f{i}") for i in range(12000))
    with open(ulog, "a") as fh:
        fh.write(flood + _line(ip="203.0.113.99", host="evil.drs.test", uri="/admin/real-probe"))
    os.rename(ulog, str(ulog) + ".1")
    ulog.write_text(_line(ip="203.0.113.98", host="new.drs.test"))
    total = 0
    for _ in range(6):
        total += _ingest(portal_app)
    assert total == 12002
    ips = [ip for ip, _ in _rows(portal_app)]
    assert ips == ["198.51.100.1", "203.0.113.99", "203.0.113.98"]
    assert unknown_hosts.MAX_LINES < 12000


def test_ingest_merges_per_source_per_tick(portal_app, ulog):
    """同一個來源的大量紀錄一輪合併成一次寫入（跟得上大量連線），次數與路徑都保留。"""
    import time as _t

    from app import access_gate
    from app.models import GateHit

    ulog.write_text("".join(_line(ip="203.0.113.7", uri=f"/p{i % 3}") for i in range(5000)))
    t0 = _t.monotonic()
    assert _ingest(portal_app) == 5000
    assert _t.monotonic() - t0 < 5
    with portal_app.app_context():
        row = GateHit.query.filter_by(ip="203.0.113.7").one()
        assert row.suppressed == 4999
        access_gate.flush(datetime.now() + timedelta(minutes=11))
    d = _rows(portal_app)[-1][1]
    assert "另有 4999 次" in d and "GET xxx.drs.test/p1" in d


def test_registered_project_host_not_unknown(portal_app, ulog):
    """登記的專案主機名稱（專案的 nginx 設定還沒更新時 HTTP 落到萬用 server）不是未知子網域。"""
    ulog.write_text(_line(ip="203.0.113.7", host="t1.drs.test") + _line(ip="203.0.113.8", host="t1x.drs.test"))
    assert _ingest(portal_app) == 1
    assert [ip for ip, _ in _rows(portal_app)] == ["203.0.113.8"]
