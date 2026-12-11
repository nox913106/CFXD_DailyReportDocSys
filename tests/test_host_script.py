"""主機指令 scripts/rallydrs.sh 的平台入口部分（v5.2.0，SPEC §12、§15.2）。

以 RALLYDRS_ROOT=<暫存資料夾> 載入（source）腳本的函式，只測不需要真正主機的部分：保留代號、專案清單、連接埠、
nginx 設定的內容、金鑰與 portal.pub、登記資料、進入紀錄比對、說明文字。systemctl、nginx -t、flask 一律換成替身；
沒有任何指令碰到真正的 /etc、/opt、/var 或資料庫。
"""

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "rallydrs.sh"
SCRIPTS = [REPO / "scripts" / n for n in ("rallydrs.sh", "bootstrap.sh", "dailyreport.sh", "stab-monitor.sh")]
DOMAIN = "drs.example.internal"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("openssl") is None,
                                reason="需要 bash 與 openssl")

PRELUDE = f"""
source "{SCRIPT}"
systemctl() {{ :; }}
nginx_apply() {{ return 0; }}
load_host_conf
"""


def run(root, body, check=True, env=None):
    """在 RALLYDRS_ROOT=root 下載入腳本後執行 body（bash）；回傳 CompletedProcess。"""
    e = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C.UTF-8", "HOME": str(root),
         "RALLYDRS_ROOT": str(root)}
    e.update(env or {})
    p = subprocess.run(["bash", "-c", PRELUDE + body], env=e, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    if check and p.returncode != 0:
        raise AssertionError(f"exit {p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}")
    return p


@pytest.fixture
def root(tmp_path):
    etc = tmp_path / "etc" / "rallydrs"
    etc.mkdir(parents=True)
    (etc / "host.conf").write_text(f"DOMAIN={DOMAIN}\nTLS=self-signed\n", encoding="utf-8")
    return tmp_path


def add_instance(root, code, port, **conf):
    d = root / "etc" / "rallydrs" / code
    d.mkdir(parents=True, exist_ok=True)
    lines = [f"PORT={port}", f"NAME={conf.pop('NAME', code.upper())}"] + [f"{k}={v}" for k, v in conf.items()]
    (d / "install.conf").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (d / "app.env").write_text(f"DR_PROXY_TOKEN={'a' * 32}\nAUTH_MODE={conf.get('AUTH', 'ldap')}\n", encoding="utf-8")
    return d


def add_portal(root, port=8101, stopped=False):
    return add_instance(root, "portal", port, KIND="portal", PORTAL_STOPPED=1 if stopped else "")


# ---------------------------------------------------------------- 語法與說明


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_bash_syntax(path):
    subprocess.run(["bash", "-n", str(path)], check=True)


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="沒有 shellcheck")
def test_shellcheck_no_warnings():
    p = subprocess.run(["shellcheck", "-S", "warning", "-f", "gcc", str(SCRIPT), str(REPO / "scripts" / "bootstrap.sh")],
                       capture_output=True, text=True, env={**os.environ, "LC_ALL": "C.UTF-8"})
    assert p.returncode == 0, p.stdout + p.stderr


def test_help_lists_portal_commands(root):
    p = subprocess.run(["bash", str(SCRIPT), "--help"], capture_output=True, text=True,
                       env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "RALLYDRS_ROOT": str(root)})
    assert p.returncode == 0
    for cmd in ("portal install", "portal import --project", "portal enroll", "portal rotate-key", "portal stop",
                "portal remove", "portal rescue-link", "portal-enable", "portal-disable", "rescue-link",
                "audit-reconcile", "--platform-group", "--import-from"):
        assert cmd in p.stdout, cmd


# ---------------------------------------------------------------- 代號、清單、連接埠


@pytest.mark.parametrize("code", ["portal", "www", "admin", "api", "static", "host", "src"])
def test_set_project_refuses_reserved_codes(root, code):
    p = run(root, f"set_project {code}; echo REACHED", check=False)
    assert p.returncode != 0 and "REACHED" not in p.stdout
    assert ("平台入口" if code == "portal" else "保留字") in p.stderr


def test_set_project_portal_kind(root):
    out = run(root, 'ALLOW_PORTAL=1 set_project portal; echo "$P_KIND|$P_HOSTNAME|$P_NGINX|${P_UNITS[*]}|$P_NGINX_LINK"').stdout
    kind, host, nginx, units, link = out.strip().split("|")
    assert kind == "portal" and host == DOMAIN
    assert nginx.endswith("/etc/nginx/sites-available/01-rallydrs-portal.conf")
    assert link.endswith("/etc/nginx/sites-enabled/01-rallydrs-portal.conf")
    assert units == "rallydrs-web@portal rallydrs-maint@portal"
    out = run(root, 'set_project cfxd; echo "$P_KIND|$P_HOSTNAME|${P_UNITS[*]}|$P_PUB"').stdout.strip().split("|")
    assert out[:3] == ["project", f"cfxd.{DOMAIN}", "rallydrs-web@cfxd rallydrs-ocr@cfxd rallydrs-ai@cfxd rallydrs-maint@cfxd"]
    assert out[3].endswith("/etc/rallydrs/cfxd/portal.pub")


def test_main_refuses_project_commands_on_portal(root):
    env = {"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "RALLYDRS_ROOT": str(root)}
    for args, text in ((["--project", "portal", "template", "x.xlsx"], "平台入口"),
                       (["--project", "www", "status"], "保留字"),
                       (["portal", "bogus"], "不認得")):
        p = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env,
                           stdin=subprocess.DEVNULL)
        assert p.returncode != 0 and text in p.stderr, (args, p.stderr)


def test_projects_skip_portal_and_instances_list_it_first(root):
    add_instance(root, "cfxd", 8102)
    add_instance(root, "te", 8103)
    (root / "etc" / "rallydrs" / "www").mkdir()
    (root / "etc" / "rallydrs" / "www" / "install.conf").write_text("PORT=8110\n")
    assert run(root, "projects").stdout.split() == ["cfxd", "te"]
    assert run(root, "instances").stdout.split() == ["cfxd", "te"]
    add_portal(root)
    assert run(root, "projects").stdout.split() == ["cfxd", "te"]
    assert run(root, "instances").stdout.split() == ["portal", "cfxd", "te"]
    assert run(root, "portal_installed && portal_running && echo yes").stdout.strip() == "yes"


def test_alloc_port_counts_the_portal(root):
    add_portal(root, port=8101)
    add_instance(root, "cfxd", 8102)
    out = run(root, 'set_project te; load_project_conf; PORT=""; alloc_port >/dev/null; echo "$PORT"').stdout.split()
    assert out[-1] not in ("8101", "8102") and 8103 <= int(out[-1]) <= 8199
    p = run(root, 'set_project te; load_project_conf; PORT=8101; alloc_port', check=False)
    assert p.returncode != 0 and "已被其他專案使用" in p.stderr


def test_new_app_env_auth_mode(root):
    assert run(root, "set_project cfxd; new_auth_mode").stdout.strip() == "ldap"
    add_portal(root)
    assert run(root, "set_project cfxd; new_auth_mode").stdout.strip() == "portal"
    assert run(root, "set_project cfxd; FORCE_LDAP=1 new_auth_mode").stdout.strip() == "ldap"
    assert run(root, "ALLOW_PORTAL=1 set_project portal; new_auth_mode").stdout.strip() == "ldap"


# ---------------------------------------------------------------- nginx


def _render(root, code):
    allow = "ALLOW_PORTAL=1 " if code == "portal" else ""
    return run(root, f'{allow}set_project {code}; load_project_conf; PORT=8101; PROXY_TOKEN={"b" * 32}; render_project_nginx').stdout


def test_render_portal_nginx(root):
    add_portal(root)
    conf = _render(root, "portal")
    assert f"server_name {DOMAIN};" in conf
    assert "error_page 502 503 504 = @down;" in conf
    assert "location @down {" in conf and "try_files /index.html =503;" in conf
    assert "zone=rallydrs_portal_go:10m rate=60r/m" in conf
    assert "location ^~ /go/ {" in conf and "limit_req zone=rallydrs_portal_go burst=30 nodelay;" in conf
    assert "Content-Security-Policy" not in conf   # 入口的 CSP 由應用程式送出（交接頁需要每次不同的 form-action）
    assert "/portal/(start|enter|rescue)" not in conf
    assert "proxy_pass http://127.0.0.1:8101;" in conf


def test_render_project_nginx_portal_locations(root):
    add_instance(root, "cfxd", 8102)
    conf = _render(root, "cfxd")
    assert f"server_name cfxd.{DOMAIN};" in conf
    assert "location ~ ^/portal/(start|enter|rescue)(/|$) {" in conf
    assert "limit_req zone=rallydrs_cfxd_login burst=20 nodelay;" in conf  # 登入頁
    # 進入與救援連結：另一個較寬的限速區（切換當天同一個 NAT 後的使用者一起重新進入）
    assert "limit_req_zone $binary_remote_addr zone=rallydrs_cfxd_entry:10m rate=60r/m;" in conf
    assert "limit_req zone=rallydrs_cfxd_entry burst=30 nodelay;" in conf
    assert "@down" not in conf and "rallydrs_portal_go" not in conf
    # 靜態檔與 /healthz 由網頁服務回應（直接訪問的閘門）；nginx 不再直接送靜態檔、不再自己限制 /healthz
    assert "/app/static/" not in conf and "location /static/" not in conf
    assert "location = /healthz" not in conf and "deny all;" not in conf
    # 專案自己的 HTTP → HTTPS（主機層的 *.DOMAIN 是未知子網域）
    http = conf.split("server {")[1]
    assert "listen 80;" in http and f"server_name cfxd.{DOMAIN};" in http and "return 301 https://$host$request_uri;" in http
    # 沒有本專案 cookie 的請求：防洪限速
    assert "map $http_cookie $rallydrs_cfxd_anon {" in conf
    assert '    "~(?:^|;)\\s*(?:__Host-)?rallydrs_cfxd(?:_seen)?=" "";' in conf
    assert "limit_req_zone $rallydrs_cfxd_anon zone=rallydrs_cfxd_anon:1m rate=120r/m;" in conf
    # 帶 cookie 的請求（名稱任何人都能送）也限速，只是上限高很多
    assert "map $rallydrs_cfxd_anon $rallydrs_cfxd_ck {" in conf
    assert "limit_req_zone $rallydrs_cfxd_ck zone=rallydrs_cfxd_ck:10m rate=1800r/m;" in conf
    root_loc = conf.split("    location / {")[1]
    assert root_loc.lstrip().startswith("limit_req zone=rallydrs_cfxd_anon burst=60 nodelay;\n"
                                        "        limit_req zone=rallydrs_cfxd_ck burst=600 nodelay;")
    assert "limit_req_status 429;" in root_loc
    # 入口的設定檔維持原本的靜態檔與 /healthz
    add_portal(root)
    pconf = _render(root, "portal")
    assert "/app/static/;" in pconf and "location = /healthz {" in pconf and "allow 127.0.0.1;" in pconf
    assert "_anon" not in pconf and "listen 80;" not in pconf


def test_render_project_nginx_same_for_both_auth_modes(root):
    """nginx 設定與 AUTH_MODE 無關：portal-enable / portal-disable 不需要重新產生。"""
    d = add_instance(root, "cfxd", 8102)
    ldap = _render(root, "cfxd")
    (d / "app.env").write_text(f"DR_PROXY_TOKEN={'a' * 32}\nAUTH_MODE=portal\n", encoding="utf-8")
    add_portal(root)
    assert _render(root, "cfxd") == ldap


def _host_conf(root):
    run(root, "write_host_nginx >/dev/null")
    return (root / "etc" / "nginx" / "sites-available" / "00-rallydrs-host.conf").read_text(encoding="utf-8")


def _servers(conf):
    return ["server {" + b for b in conf.split("server {")[1:]]


def test_host_nginx_unknown_subdomain(root):
    conf = _host_conf(root)
    log = root / "var" / "log" / "rallydrs" / "unknown-host.log"
    assert conf.count("log_format rallydrs_unknown escape=json") == 1
    assert '"probe":"$http_x_rallydrs_doctor"' in conf and '"st":$status' in conf
    servers = _servers(conf)
    wild_tls = [b for b in servers if "listen 443 ssl;" in b and f"server_name *.{DOMAIN};" in b]
    assert len(wild_tls) == 1
    b = wild_tls[0]
    assert f"include {root}/etc/nginx/snippets/rallydrs-tls.conf;" in b
    assert f"access_log {log} rallydrs_unknown if=$rallydrs_unknown_log;" in b
    # 限速在 preaccess 階段（return 在更早的 rewrite 階段）：先經過 try_files 再到具名 location 回 303
    lim = "limit_req zone=rallydrs_unknown burst=60 nodelay;"
    assert f"location ^~ /admin {{ {lim} try_files /.rallydrs-none @rallydrs_admin; }}" in b
    assert f"location / {{ {lim} try_files /.rallydrs-none @rallydrs_login; }}" in b
    assert f"location @rallydrs_admin {{ return 303 https://{DOMAIN}/admin; }}" in b
    assert f"location @rallydrs_login {{ return 303 https://{DOMAIN}/login; }}" in b
    assert "limit_req_status 429;" in b
    assert "map $status $rallydrs_unknown_log { 429 0; default 1; }" in conf  # 被限速的不寫入記錄檔
    assert "limit_req_zone $binary_remote_addr zone=rallydrs_unknown:2m rate=120r/m;" in conf
    assert "add_header X-Content-Type-Options nosniff always;" in b
    wild_http = [b for b in servers if "listen 80;" in b and f"server_name *.{DOMAIN};" in b]
    assert len(wild_http) == 1
    assert f"return 303 https://{DOMAIN}/login;" in wild_http[0] and "301" not in wild_http[0]
    assert f"access_log {log} rallydrs_unknown if=$rallydrs_unknown_log;" in wild_http[0]
    assert "limit_req zone=rallydrs_unknown" in wild_http[0]
    bare_http = [b for b in servers if "listen 80;" in b and f"server_name {DOMAIN};" in b]
    assert len(bare_http) == 1 and "return 301 https://$host$request_uri;" in bare_http[0]
    default = [b for b in servers if "443 ssl default_server" in b]
    assert len(default) == 1 and "ssl_reject_handshake on;" in default[0]
    assert f"server_name {DOMAIN} *.{DOMAIN};" not in conf
    # 記錄檔、資料夾與輪替設定
    assert log.exists() and stat.S_IMODE(log.stat().st_mode) == 0o640
    assert stat.S_IMODE(log.parent.stat().st_mode) == 0o751


def test_ensure_unknown_log_and_logrotate(root):
    log_dir = root / "var" / "log" / "rallydrs"
    log_dir.mkdir(parents=True)
    os.chmod(log_dir, 0o777)
    (log_dir / "unknown-host.log").write_text("x\n")
    os.chmod(log_dir / "unknown-host.log", 0o666)
    run(root, "ensure_unknown_log")
    assert stat.S_IMODE(log_dir.stat().st_mode) == 0o751  # worker（www-data）重新開檔要能進入
    f = log_dir / "unknown-host.log"
    assert stat.S_IMODE(f.stat().st_mode) == 0o640 and f.read_text() == "x\n"  # 既有內容保留
    lr = (root / "etc" / "logrotate.d" / "rallydrs").read_text(encoding="utf-8")
    assert f"{log_dir}/*.log {{" in lr
    for line in ("daily", "rotate 60", "missingok", "notifempty", "compress", "delaycompress", "sharedscripts",
                 "postrotate", "endscript"):
        assert f"    {line}\n" in lr, line
    assert "    create 0640 www-data " in lr
    assert '[ -s /run/nginx.pid ] && kill -USR1 "$(cat /run/nginx.pid)" || true' in lr
    grp = "rallydrs_portal" if subprocess.run(["getent", "group", "rallydrs_portal"],
                                              capture_output=True).returncode == 0 else "root"
    assert f"create 0640 www-data {grp}\n" in lr
    if os.geteuid() == 0:
        import grp as g

        assert g.getgrgid(f.stat().st_gid).gr_name == grp and f.stat().st_uid == 0


def _ca_cert(tmp_path, names):
    key, cert = tmp_path / "k.pem", tmp_path / "c.pem"
    san = ",".join(f"DNS:{n}" for n in names)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30", "-subj",
                    f"/CN={names[0]}", "-addext", f"subjectAltName={san}", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    return cert, key


@pytest.mark.skipif(os.geteuid() != 0, reason="host-tls 需要 root")
def test_host_tls_requires_wildcard(root, tmp_path):
    cert, key = _ca_cert(tmp_path, [DOMAIN, f"cfxd.{DOMAIN}"])
    p = run(root, f'cmd_host_tls --cert "{cert}" --key "{key}"', check=False)
    assert p.returncode != 0 and f"憑證必須涵蓋 *.{DOMAIN}（未知子網域也要完成 HTTPS 後導向入口）" in p.stderr
    assert not (root / "etc" / "rallydrs" / "tls" / "cert.pem").exists()
    p = run(root, f'cmd_host_tls --cert "{cert}" --key "{key}" --allow-no-wildcard')
    assert "憑證不涵蓋" in p.stderr + p.stdout
    assert (root / "etc" / "rallydrs" / "tls" / "cert.pem").read_bytes() == cert.read_bytes()
    (tmp_path / "w").mkdir()
    cert2, key2 = _ca_cert(tmp_path / "w", [DOMAIN, f"*.{DOMAIN}"])
    run(root, f'cmd_host_tls --cert "{cert2}" --key "{key2}"')
    assert (root / "etc" / "rallydrs" / "tls" / "cert.pem").read_bytes() == cert2.read_bytes()


def test_self_signed_covers_wildcard(root):
    run(root, "make_self_signed >/dev/null")
    cert = root / "etc" / "rallydrs" / "tls" / "cert.pem"
    p = subprocess.run(["openssl", "x509", "-in", str(cert), "-noout", "-ext", "subjectAltName"],
                       capture_output=True, text=True, check=True)
    assert f"DNS:*.{DOMAIN}" in p.stdout and f"DNS:{DOMAIN}" in p.stdout
    run(root, f'cert_covers "{cert}" "zz-probe.{DOMAIN}"')


def test_doctor_probes_send_doctor_header():
    """主機 doctor 對專案與未知子網域的每一個 curl 都帶 X-Rallydrs-Doctor: 1（閘門不記成疑似異常連線）。"""
    text = SCRIPT.read_text(encoding="utf-8")
    body = text.split("\ncmd_doctor() {", 1)[1].split("\n}\n", 1)[0]
    body += text.split("\ndoctor_unknown_hosts() {", 1)[1].split("\n}\n", 1)[0]
    curls = [ln for ln in body.splitlines() if "curl " in ln and ("$P_HOSTNAME" in ln or "$h/" in ln)]
    assert len(curls) >= 9
    for ln in curls:
        assert '"${via[@]}"' in ln, ln
    assert body.count('-H "X-Rallydrs-Doctor: 1"') == 2
    assert '"303 https://$DOMAIN/go/$P?n="*' in body and '"303 https://$DOMAIN/login"' in body


def test_host_nginx_static_block_only_without_running_portal(root):
    def host():
        run(root, "write_host_nginx >/dev/null")
        f = root / "etc" / "nginx" / "sites-available" / "00-rallydrs-host.conf"
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
        return f.read_text(encoding="utf-8")

    def static_block(conf):
        return [b for b in _servers(conf) if "listen 443 ssl;" in b and f"    server_name {DOMAIN};" in b]

    conf = host()
    [blk] = static_block(conf)
    assert "form-action 'none'" in blk
    # 專案與未知子網域轉到入口的 /login、/admin：入口沒有執行時顯示這一頁（不是 404）
    assert "location ~ ^/(login|admin)$ { try_files /index.html =404; }" in blk
    page = (root / "var" / "www" / "rallydrs-portal" / "index.html").read_text(encoding="utf-8")
    assert "請使用專案提供的網址" in page

    add_portal(root)
    sa = root / "etc" / "nginx" / "sites-available"
    (sa / "01-rallydrs-portal.conf").write_text("# portal\n")
    conf = host()
    assert static_block(conf) == [] and "Content-Security-Policy" not in conf
    assert "location ~ ^/(login|admin)$" not in conf
    assert any("listen 80;" in b and f"server_name {DOMAIN};" in b and "return 301" in b
               for b in _servers(conf))      # HTTP → HTTPS 仍在
    assert f"server_name *.{DOMAIN};" in conf  # 未知子網域不論入口是否執行都在
    assert "ssl_reject_handshake on;" in conf
    assert (root / "etc" / "nginx" / "sites-enabled" / "01-rallydrs-portal.conf").is_symlink()
    page = (root / "var" / "www" / "rallydrs-portal" / "index.html").read_text(encoding="utf-8")
    assert "入口暫時無法使用，請稍後再試；緊急時請洽主機管理員。" in page and "cfxd" not in page

    add_portal(root, stopped=True)
    conf = host()
    assert len(static_block(conf)) == 1
    assert not (root / "etc" / "nginx" / "sites-enabled" / "01-rallydrs-portal.conf").exists()


def test_host_nginx_restored_when_nginx_rejects(root):
    run(root, "write_host_nginx >/dev/null")
    f = root / "etc" / "nginx" / "sites-available" / "00-rallydrs-host.conf"
    before = f.read_text(encoding="utf-8")
    add_portal(root)
    (root / "etc" / "nginx" / "sites-available" / "01-rallydrs-portal.conf").write_text("# portal\n")
    p = run(root, "nginx_apply() { return 1; }; write_host_nginx", check=False)
    assert p.returncode != 0 and "已還原" in p.stderr
    assert f.read_text(encoding="utf-8") == before
    assert not (root / "etc" / "nginx" / "sites-enabled" / "01-rallydrs-portal.conf").exists()


# ---------------------------------------------------------------- 單元與 tmpfiles


def test_units_and_tmpfiles():
    tmpfiles = (REPO / "deploy" / "rallydrs-portal.tmpfiles").read_text(encoding="utf-8")
    assert "d /run/rallydrs-portal 0750 rallydrs_portal rallydrs_portalc -" in tmpfiles.splitlines()
    # 群組不寫在範本（舊版 host-setup 先裝上新範本時，群組不存在會讓服務無法啟動），由 write_dropins 寫在 drop-in
    for unit in ("rallydrs-web@.service", "rallydrs-maint@.service", "rallydrs-ocr@.service", "rallydrs-ai@.service"):
        assert "SupplementaryGroups" not in (REPO / "deploy" / unit).read_text(encoding="utf-8")
    api = (REPO / "deploy" / "rallydrs-portal-api.service").read_text(encoding="utf-8")
    assert "InaccessiblePaths=/etc/rallydrs/portal/keys" in api and "--bind unix:/run/rallydrs-portal/portal.sock" in api


def test_render_unit_prefixes_socket_dir(root):
    out = run(root, f'render_unit "{REPO}/deploy/rallydrs-portal.tmpfiles"').stdout
    assert f"d {root}/run/rallydrs-portal 0750" in out


# ---------------------------------------------------------------- 金鑰與 portal.pub


def test_key_pub_line_matches_ticket_codec(root, tmp_path):
    from cryptography.hazmat.primitives import serialization

    from app.portal import tickets

    key = tmp_path / "k.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", str(key)], check=True, capture_output=True)
    line = run(root, f'key_pub_line "{key}"').stdout
    priv = serialization.load_pem_private_key(key.read_bytes(), password=None)
    assert line == tickets.public_line(priv.public_key())


def test_enroll_writes_keys_and_pub(root):
    from app.portal import tickets

    add_portal(root)
    add_instance(root, "cfxd", 8102)
    run(root, "portal_enroll cfxd >/dev/null; echo $ENROLLED_KID")
    keys = root / "etc" / "rallydrs" / "portal" / "keys"
    pub = root / "etc" / "rallydrs" / "cfxd" / "portal.pub"
    tickets.clear_cache()
    kid, priv = tickets.load_private(str(keys), "cfxd")
    pubs = tickets.load_pubkeys(str(pub))
    assert list(pubs) == [kid]
    assert tickets.raw_public(pubs[kid]) == tickets.raw_public(priv.public_key())
    assert stat.S_IMODE(pub.stat().st_mode) == 0o640
    assert stat.S_IMODE((keys / "cfxd" / f"{kid}.key").stat().st_mode) == 0o640
    assert stat.S_IMODE((keys / "cfxd").stat().st_mode) == 0o750
    assert (keys / "cfxd" / "active").read_text().strip() == kid
    # 沒有任何私鑰在專案的設定資料夾
    assert not any(b"PRIVATE KEY" in f.read_bytes() for f in (root / "etc" / "rallydrs" / "cfxd").rglob("*") if f.is_file())
    # 重跑：沿用同一把金鑰
    again = run(root, "portal_enroll cfxd >/dev/null; echo \"[$ENROLLED_KID]\"; active_kid cfxd").stdout.split()
    assert again == ["[]", kid]


def test_enroll_without_portal_does_nothing(root):
    add_instance(root, "cfxd", 8102)
    run(root, "portal_enroll cfxd")
    assert not (root / "etc" / "rallydrs" / "cfxd" / "portal.pub").exists()


def test_rotate_key_replaces_key_without_restart(root):
    from app.portal import tickets

    add_portal(root)
    add_instance(root, "cfxd", 8102)
    old = run(root, "portal_enroll cfxd >/dev/null; active_kid cfxd").stdout.strip()
    stubs = 'flask_in() { :; }; flask_portal() { :; }; write_registry() { :; }; '
    run(root, stubs + "PORTAL_TARGET=cfxd cmd_portal_rotate_key >/dev/null", env={"RALLYDRS_ROTATE_WAIT": "0"})
    new = (root / "etc" / "rallydrs" / "portal" / "keys" / "cfxd" / "active").read_text().strip()
    assert new != old
    assert not (root / "etc" / "rallydrs" / "portal" / "keys" / "cfxd" / f"{old}.key").exists()
    tickets.clear_cache()
    assert list(tickets.load_pubkeys(str(root / "etc" / "rallydrs" / "cfxd" / "portal.pub"))) == [new]


# ---------------------------------------------------------------- 登記資料


def _portal_info(code="cfxd", **over):
    from app.portal.registry import _defaults

    d = _defaults()
    d.update(code=code, name="專案自己說的名稱", install_id="iid-1", version="5.2.0", commit="abc",
             protocols=[1], auth_mode="portal")
    d.update(over)
    return json.dumps(d, ensure_ascii=False)


def test_write_registry_json(root):
    from app.portal.registry import parse

    add_portal(root)
    add_instance(root, "cfxd", 8102, NAME='"CFXD SLA"')
    info = _portal_info(url="https://evil.example")
    stub = "flask_in() { printf '%s\\n' \"$INFO\"; }; "
    run(root, stub + "portal_enroll cfxd >/dev/null; write_registry cfxd", env={"INFO": info})
    f = root / "etc" / "rallydrs" / "portal" / "projects.d" / "cfxd.json"
    assert stat.S_IMODE(f.stat().st_mode) == 0o640
    data = json.loads(f.read_text(encoding="utf-8"))
    kid = (root / "etc" / "rallydrs" / "portal" / "keys" / "cfxd" / "active").read_text().strip()
    assert data["code"] == "cfxd" and data["url"] == f"https://cfxd.{DOMAIN}" and data["kid"] == kid
    assert data["name"] == "CFXD SLA"     # 主機知道的名稱優先
    proj = parse("cfxd", data)
    assert proj.ok and proj.portal_mode and proj.compatible and proj.install_id == "iid-1"


def test_write_registry_old_project(root):
    from app.portal.registry import parse

    add_portal(root)
    add_instance(root, "cfxd", 8102)
    p = run(root, "flask_in() { return 1; }; write_registry cfxd")
    assert "portal-info" in p.stderr
    data = json.loads((root / "etc" / "rallydrs" / "portal" / "projects.d" / "cfxd.json").read_text(encoding="utf-8"))
    assert data["protocols"] == [] and data["auth_mode"] == "ldap" and data["kid"] == ""
    proj = parse("cfxd", data)
    assert proj.ok and not proj.portal_mode and not proj.compatible


def test_write_registry_ignores_other_project_info(root):
    add_portal(root)
    add_instance(root, "cfxd", 8102)
    run(root, "flask_in() { printf '%s\\n' \"$INFO\"; }; write_registry cfxd", env={"INFO": _portal_info(code="te")})
    data = json.loads((root / "etc" / "rallydrs" / "portal" / "projects.d" / "cfxd.json").read_text(encoding="utf-8"))
    assert data["protocols"] == [] and data["auth_mode"] == "ldap"


# ---------------------------------------------------------------- 版本與進入紀錄比對


def test_protocol_helpers(root):
    out = run(root, """
      common_protocol "1 2" "2 3" && echo A
      common_protocol "1" "2" || echo B
      common_protocol "" "1" || echo C
      echo '{"service": "portal-api", "protocols": [1, 2, true, "3"]}' | json_protocols portal-api
      echo '{"service": "other", "protocols": [1]}' | json_protocols portal-api; echo "[x]"
      echo 'not json' | json_protocols; echo "[y]"
    """).stdout.split()
    assert out == ["A", "B", "C", "1", "2", "[x]", "[y]"]


def test_audit_reconcile(root):
    add_portal(root)
    add_instance(root, "cfxd", 8102, AUTH="portal")
    good, bad = "a" * 32, "b" * 32
    stubs = f"""
      flask_in() {{ printf '2026-12-01T10:00:00\\t{good}\\tuser1\\n2026-12-01T11:00:00\\t{bad}\\tuser2\\n'; }}
      flask_portal() {{ printf '2026-12-01T09:59:59\\t{good}\\tuser1\\n'; }}
    """
    p = run(root, stubs + "cmd_audit_reconcile --days 7", check=False)
    assert p.returncode == 1
    assert bad in p.stdout and good not in p.stdout and "1 筆不是入口發出" in p.stdout
    stubs_ok = f"""
      flask_in() {{ printf '2026-12-01T10:00:00\\t{good}\\tuser1\\n'; }}
      flask_portal() {{ printf '2026-12-01T09:59:59\\t{good}\\tuser1\\n'; }}
    """
    p = run(root, stubs_ok + "cmd_audit_reconcile --days 7")
    assert "全部由入口發出" in p.stdout
    # 入口還原後（或保留期限之前）的發出紀錄不完整：之前接受的進入票只列為無法比對，不是危險
    stubs_restored = f"""
      flask_in() {{ printf '2026-12-01T10:00:00\\t{good}\\tuser1\\n2026-12-01T11:00:00\\t{bad}\\tuser2\\n'; }}
      flask_portal() {{ printf '#complete\\t2026-12-01T12:00:00\\n'; }}
    """
    p = run(root, stubs_restored + "cmd_audit_reconcile --days 7")
    assert "[危險]" not in p.stdout and "之前的 2 筆無法比對" in p.stdout and "比對 7 天內的進入紀錄 0 筆" in p.stdout
    # 發出紀錄只保留 30 天
    p = run(root, stubs_ok + "cmd_audit_reconcile --days 45", check=False)
    assert p.returncode != 0 and "--days 需為 1～30" in (p.stdout + p.stderr)


def test_registry_json_defaults(root):
    """registry_json 的輸出永遠是 JSON 物件，code/url/kid 由主機決定。"""
    out = run(root, 'registry_json te "" "" ""').stdout
    data = json.loads(out)
    assert data == {"auth_mode": "ldap", "code": "te", "kid": "", "protocols": [], "url": f"https://te.{DOMAIN}"}


def test_logrotate_installed_and_checked():
    """/etc/logrotate.d/rallydrs 要有 logrotate 才會執行：host-setup 安裝它，doctor 沒有安裝時列為注意。"""
    src = SCRIPT.read_text(encoding="utf-8")
    pkgs = src.split("install_packages() {", 1)[1].split("\n}\n", 1)[0]
    assert re.search(r"\blogrotate\b", pkgs)
    body = src.split("doctor_unknown_hosts() {", 1)[1].split("\n}\n", 1)[0]
    assert "command -v logrotate" in body and "沒有安裝 logrotate" in body
