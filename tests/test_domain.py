"""非預設網域（host-setup / migrate-legacy --domain，例如 AD 的 DNS 區域下的 drs.ad.example.internal）：
應用程式的網址、憑證涵蓋、健康檢查的網域一致性、HTTPS 憑證分頁的說明、閘門與 CSP、未知子網域紀錄都依設定的網域，
不使用預設網域。主機指令的部分在 tests/test_host_script.py。"""

import json
import re
from datetime import datetime

DOM = "drs.ad.example.internal"
PORTAL = f"https://{DOM}"


def _items(out, name):
    return [i for i in out if i["name"] == name]


def _host_conf(tmp_path, domain=DOM, quoted=False):
    p = tmp_path / "host.conf"
    value = f"'{domain}'" if quoted else domain
    p.write_text(f"# 由 rallydrs host-setup 產生\nDOMAIN={value}\nTLS=self-signed\nNTP=time.google.com\\,x\n",
                 encoding="utf-8")
    return p


# ---------------------------------------------------------------- 憑證涵蓋


def test_tls_covers_non_default_domain():
    from app import tls

    names = [f"*.{DOM}", DOM]
    assert tls.covers(names, f"cfxd.{DOM}")
    assert tls.covers(names, f"CFXD.{DOM.upper()}.")      # 大小寫、結尾的點
    assert tls.covers(names, DOM)
    assert tls.covers(names, tls.PROBE_PREFIX + DOM)       # 萬用字元（未知子網域）
    assert not tls.covers(names, f"a.b.{DOM}")             # 萬用字元只涵蓋一層
    assert not tls.covers(["*.drs.rallytech.com.tw", "drs.rallytech.com.tw"], f"cfxd.{DOM}")
    assert not tls.covers(["*.ad.example.internal"], DOM + ".evil")
    assert tls.label(tls.PROBE_PREFIX + DOM) == f"*.{DOM}"


# ---------------------------------------------------------------- naming


def test_host_conf_domain_parsing(tmp_path):
    from app import naming

    assert naming.host_conf_domain(str(_host_conf(tmp_path))) == DOM
    assert naming.host_conf_domain(str(_host_conf(tmp_path, DOM.upper() + ".", quoted=True))) == DOM
    assert naming.host_conf_domain(str(tmp_path / "missing.conf")) is None


def test_naming_domain_from_config(monkeypatch, pg_database):
    from test_isolation import _make_app

    from app import naming

    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40, public_url=f"https://cfxd.{DOM}")
    with app.app_context():
        assert naming.domain() == DOM                        # 沒有入口網址時：PUBLIC_URL 去掉第一段
        app.config["DR_PORTAL_URL"] = PORTAL.upper() + "/"
        assert naming.domain() == DOM                        # 入口網址為準
        assert naming.portal_url() == PORTAL.upper()


# ---------------------------------------------------------------- 健康檢查：網址與網域一致


def test_doctor_domain_items_project(monkeypatch, pg_database, tmp_path):
    from test_isolation import _make_app

    from app import doctor

    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40, public_url=f"https://cfxd.{DOM}")
    app.config["DR_PORTAL_URL"] = PORTAL
    app.config["DR_HOST_CONF"] = str(_host_conf(tmp_path))
    with app.app_context():
        out = []
        doctor._domain_items(out, "設定", app.config)
        [it] = _items(out, "網址與網域")
        assert it["status"] == "ok" and DOM in it["detail"] and "host.conf" in it["detail"]
        # 轉換時沒有帶 --domain：app.env 是預設網域，host.conf 是公司網域
        app.config["PUBLIC_URL"] = "https://cfxd.drs.rallytech.com.tw"
        app.config["DR_PORTAL_URL"] = "https://drs.rallytech.com.tw"
        out = []
        doctor._domain_items(out, "設定", app.config)
        [it] = _items(out, "網址與網域")
        assert it["status"] == "fail"
        assert f"應為 cfxd.{DOM}" in it["detail"] and f"應為 {DOM}" in it["detail"]
        assert "sudo rallydrs --project cfxd install" in it["fix"]
        # 整份健康檢查也有這一項（失敗）
        out = doctor.run()
        assert [i["status"] for i in _items(out, "網址與網域")] == ["fail"]


def test_doctor_domain_items_without_host_conf(monkeypatch, pg_database):
    """開發環境（沒有 host.conf）：只比對 app.env 自己的網址。"""
    from test_isolation import _make_app

    from app import doctor

    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40, public_url=f"https://cfxd.{DOM}")
    with app.app_context():
        out = []
        doctor._domain_items(out, "設定", app.config)
        assert [i["status"] for i in out] == ["ok"]
        app.config["DR_PORTAL_URL"] = "https://drs.other.example.internal"
        out = []
        doctor._domain_items(out, "設定", app.config)
        assert [i["status"] for i in out] == ["fail"]
        app.config["PUBLIC_URL"] = ""
        app.config["DR_PORTAL_URL"] = ""
        out = []
        doctor._domain_items(out, "設定", app.config)
        assert out == []


def test_doctor_domain_items_portal(portal_app, tmp_path):
    from app import doctor
    from app.portal import registry

    portal_app.config["DR_HOST_CONF"] = str(_host_conf(tmp_path, "drs.test"))
    with portal_app.app_context():
        registry.clear_cache()
        out = []
        doctor._domain_items(out, "設定", portal_app.config)
        assert [i["status"] for i in out] == ["ok"]
        # 主機的網域變了，入口的 app.env 與登記資料還是舊的
        portal_app.config["DR_HOST_CONF"] = str(_host_conf(tmp_path, DOM))
        out = []
        doctor._domain_items(out, "設定", portal_app.config)
        [it] = out
        assert it["status"] == "fail" and f"主機的網域是 {DOM}" in it["detail"]
        assert f"應為 https://t1.{DOM}" in it["detail"] and "sudo rallydrs portal enroll --project t1" in it["fix"]
        assert "sudo rallydrs portal install" in it["fix"]


# ---------------------------------------------------------------- HTTPS 憑證分頁


def test_tls_tab_shows_configured_domain(monkeypatch, pg_database):
    from test_isolation import _admin_login, _make_app

    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40, name="CFXD SLA", public_url=f"https://cfxd.{DOM}")
    c = _admin_login(app)
    html = c.get("/admin/settings/tls").get_data(as_text=True)
    assert f"<code>{DOM}</code>" in html and f"<code>*.{DOM}</code>" in html
    assert "rallytech" not in html


def test_doctor_cert_fix_uses_domain(monkeypatch, pg_database):
    from unittest import mock

    from test_isolation import _make_app

    from app import doctor

    app = _make_app(monkeypatch, pg_database, "cfxd", "k" * 40, public_url=f"https://cfxd.{DOM}")
    cert = {"days_left": 200, "self_signed": True, "subject": "drs.rallytech.com.tw", "not_after": datetime(2030, 1, 1),
            "covers": False, "server_name": f"cfxd.{DOM}", "names": ["drs.rallytech.com.tw"]}
    with app.app_context(), mock.patch("app.tls.current_cert", return_value=cert), \
            mock.patch.object(doctor, "_run", return_value=(None, "")):
        out = []
        doctor._system_checks(out)
    [it] = _items(out, "憑證名稱")
    assert f"涵蓋 {DOM} 與 *.{DOM}" in it["fix"] and "rallytech" not in it["fix"]


# ---------------------------------------------------------------- 閘門與 CSP（入口登入的專案）


def test_gate_and_csp_use_configured_portal(project_portal_app):
    from app import doctor

    app = project_portal_app
    app.config["DR_PORTAL_URL"] = PORTAL
    app.config["PUBLIC_URL"] = f"https://t1.{DOM}"
    c = app.test_client()
    r = c.get("/reports/1", environ_base={"REMOTE_ADDR": "10.0.0.5"})
    assert r.status_code == 303 and r.headers["Location"].startswith(f"{PORTAL}/go/t1?n=")
    r = c.get("/admin/x", environ_base={"REMOTE_ADDR": "10.0.0.6"}, headers={"Accept": "application/json",
                                                                             "X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 401 and r.get_json()["login"] in (f"{PORTAL}/admin", f"{PORTAL}/login")
    from app import _csp

    with app.test_request_context("/"):
        csp = _csp("n0nce")
    assert f"form-action 'self' {PORTAL};" in csp
    with app.app_context():
        out = []
        doctor._portal_items(out, "平台入口")
        [it] = _items(out, "入口網域")
        assert it["status"] == "ok" and f"t1.{DOM} 在 {DOM} 之下" in it["detail"]


# ---------------------------------------------------------------- 入口：CSP 與未知子網域紀錄


def test_portal_csp_and_unknown_hosts_use_configured_domain(portal_app, tmp_path):
    from app import _csp
    from app.models import AuditLog
    from app.portal import unknown_hosts

    portal_app.config["DR_PORTAL_DOMAIN"] = DOM
    with portal_app.test_request_context("/"):
        assert f"form-action 'self' https://*.{DOM};" in _csp("n0nce")
    log = tmp_path / "unknown-host.log"
    portal_app.config["DR_UNKNOWN_HOST_LOG"] = str(log)

    def line(ip, host):
        return json.dumps({"t": datetime.now().astimezone().isoformat(timespec="seconds"), "ip": ip, "host": host,
                           "sni": host, "m": "GET", "uri": "/", "ua": "curl/8", "st": 303, "probe": ""}) + "\n"

    log.write_text(line("203.0.113.1", f"typo.{DOM}") + line("203.0.113.2", "typo.drs.rallytech.com.tw")
                   + line("203.0.113.3", f"Typo2.{DOM.upper()}.") + line("203.0.113.4", f"{DOM}.evil.example"))
    with portal_app.app_context():
        assert unknown_hosts.domain() == DOM
        assert unknown_hosts.ingest() == 2
        rows = [a.target for a in AuditLog.query.filter_by(action="suspicious_access").order_by(AuditLog.id)]
    assert rows == ["203.0.113.1", "203.0.113.3"]


def test_no_default_domain_in_user_facing_templates():
    """畫面與健康檢查的修正方式不寫死預設網域（網域依主機設定）。"""
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent
    for rel in ("app/templates", "app/doctor.py", "app/tls.py", "app/access_gate.py", "app/portal"):
        p = root / rel
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.suffix in (".py", ".html", ".js")]
        for f in files:
            assert "rallytech" not in f.read_text(encoding="utf-8"), f
    assert re.search(r'^DOMAIN = "drs\.rallytech\.com\.tw"$', (root / "app/naming.py").read_text(encoding="utf-8"), re.M)
