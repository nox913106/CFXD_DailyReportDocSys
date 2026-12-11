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
                "audit-reconcile", "--platform-group", "--import-from",
                "portal platform-admin add <帳號> | remove <帳號> | list"):
        assert cmd in p.stdout, cmd


def test_portal_platform_admin_dispatch(root):
    """rallydrs portal platform-admin add|remove|list：以入口的帳號執行 flask platform-admin（參數原樣），
    用法錯誤時說明；專案不接受（個別指定的平台管理員只在入口）。"""
    add_portal(root)
    add_instance(root, "cfxd", 8102)
    stubs = 'need_root() { :; }; flask_p() { echo "FLASK[$P]:$*"; }; '
    for args, want in (("add wang.xiaoming", "FLASK[portal]:platform-admin add wang.xiaoming"),
                       ("remove 'CORP\\wang.xiaoming'", "FLASK[portal]:platform-admin remove CORP\\wang.xiaoming"),
                       ("list", "FLASK[portal]:platform-admin list")):
        p = run(root, stubs + f"main portal platform-admin {args}")
        assert p.stdout.strip() == want, (args, p.stdout, p.stderr)
    for args in ("", "add", "add a b", "list x", "bogus", "add --user"):
        p = run(root, stubs + f"main portal platform-admin {args}", check=False)
        assert p.returncode != 0 and "FLASK" not in p.stdout and "用法" in p.stderr, (args, p.stdout, p.stderr)
    p = run(root, stubs + "main portal platform-admin add x --project cfxd", check=False)
    assert p.returncode != 0 and "不需要 --project" in p.stderr
    p = run(root, stubs + "main --project cfxd platform-admin list", check=False)
    assert p.returncode != 0 and "只能在平台入口" in p.stderr and "FLASK" not in p.stdout


def test_portal_admin_commands_when_portal_missing(root):
    """入口還沒安裝時 platform-admin 與 rescue-link 說明 sudo rallydrs portal install（不是 --project portal install）。"""
    stubs = 'need_root() { :; }; flask_p() { echo "FLASK[$P]:$*"; }; '
    for args in ("platform-admin list", "platform-admin add wang.xiaoming", "rescue-link"):
        p = run(root, stubs + f"main portal {args}", check=False)
        assert p.returncode != 0 and "FLASK" not in p.stdout, (args, p.stdout, p.stderr)
        assert "平台入口尚未安裝：sudo rallydrs portal install" in p.stderr and "--project portal" not in p.stderr, args


def test_portal_platform_admin_count_and_install_note(root):
    """portal-enable 的平台管理員檢查含個別指定（v5.5.0）；入口還沒升級（沒有 platform_admin 欄位）時改用舊的條件。
    portal install 摘要沒有設定群組時依個別指定的人數說明（實際 SQL 在 test_portal_platform_admin 對資料庫執行）。"""
    p = run(root, 'portal_db_q() { echo "Q:$1" >&2; echo 3; }; portal_platform_admins')
    assert p.stdout.strip() == "3" and "platform_admin" in p.stderr and p.stderr.count("Q:") == 1
    p = run(root, 'portal_db_q() { echo "Q:$1" >&2; [[ "$1" == *platform_admin* ]] || echo 2; }; portal_platform_admins')
    assert p.stdout.strip() == "2" and p.stderr.count("Q:") == 2
    p = run(root, 'portal_db_q() { echo 2; }; portal_no_group_note')
    assert "平台管理員是平台緊急帳號與個別指定的 2 位 AD 帳號" in p.stdout and "只有平台緊急帳號" not in p.stdout
    for out in ("0", ""):
        p = run(root, f'portal_db_q() {{ echo "{out}"; }}; portal_no_group_note')
        assert "只有平台緊急帳號能管理入口" in p.stdout and "sudo rallydrs portal platform-admin add <帳號>" in p.stdout
        assert "設為平台管理員" in p.stdout
    src = SCRIPT.read_text(encoding="utf-8")
    assert "平台入口沒有平台管理員（平台緊急帳號、平台管理員 AD 群組成員或個別指定的 AD 帳號）：$PLATFORM_ADMIN_HELP" in src
    assert "平台管理員：平台緊急帳號、平台管理員 AD 群組成員或個別指定的 AD 帳號" in src
    assert "平台管理員 AD 群組成員或平台緊急帳號" not in src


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


# ---------------------------------------------------------------- 非預設網域（--domain）

AD_DOM = "drs.ad.example.internal"


def _set_host_domain(root, domain, tls="self-signed"):
    (root / "etc" / "rallydrs" / "host.conf").write_text(f"DOMAIN={domain}\nTLS={tls}\n", encoding="utf-8")


@pytest.mark.parametrize("given,want", [
    ("drs.ad.example.internal", "drs.ad.example.internal"),
    ("DRS.AD.Example.Internal.", "drs.ad.example.internal"),
    ("a-1.b2.example", "a-1.b2.example"),
])
def test_valid_domain_normalizes(root, given, want):
    assert run(root, f'valid_domain "{given}"; echo "[$REPLY]"').stdout.strip() == f"[{want}]"


@pytest.mark.parametrize("bad", ["", "localhost", "-a.example", "a-.example", "a..example", ".example.com",
                                 "a_b.example", "10.0.0.1", "a.b/c", "drs.ad.example.internal..", "x" * 64 + ".example",
                                 ("a" * 60 + ".") * 4 + "example"])
def test_valid_domain_rejects(root, bad):
    p = run(root, f'valid_domain "{bad}"; echo REACHED', check=False)
    assert p.returncode != 0 and "REACHED" not in p.stdout and "--domain" in p.stderr


def test_host_setup_domain_change_blockers(root):
    add_instance(root, "cfxd", 8102, MIGRATED_FROM="/opt/dailyreport")
    assert run(root, "domain_blockers").stdout.split() == ["cfxd"]
    # 轉換中：這次要轉換、之前退回舊版留下的專案不算；其他專案或入口照樣擋
    env = "RALLYDRS_FROM_MIGRATE=1 MIGRATE_PROJECT=cfxd"
    assert run(root, f"{env} domain_blockers").stdout.split() == []
    assert run(root, "MIGRATE_PROJECT=cfxd domain_blockers").stdout.split() == ["cfxd"]
    add_instance(root, "te", 8103)
    add_portal(root)
    assert run(root, f"{env} domain_blockers").stdout.split() == ["portal", "te"]
    add_instance(root, "dm", 8104)   # 不是轉換來的專案：不排除
    assert "dm" in run(root, "RALLYDRS_FROM_MIGRATE=1 MIGRATE_PROJECT=dm domain_blockers").stdout.split()


def _sans(cert):
    return subprocess.run(["openssl", "x509", "-in", str(cert), "-noout", "-ext", "subjectAltName"],
                          capture_output=True, text=True, check=True).stdout


def test_ensure_tls_regenerates_self_signed_for_new_domain(root):
    run(root, "make_self_signed >/dev/null")   # 舊網域 drs.example.internal 的自簽憑證
    cert = root / "etc" / "rallydrs" / "tls" / "cert.pem"
    assert f"DNS:*.{AD_DOM}" not in _sans(cert)
    p = run(root, f"DOMAIN={AD_DOM}; TLS=self-signed; ensure_tls")
    assert "重新產生" in p.stdout
    assert f"DNS:{AD_DOM}" in _sans(cert) and f"DNS:*.{AD_DOM}" in _sans(cert)
    before = cert.read_bytes()
    assert "沿用" in run(root, f"DOMAIN={AD_DOM}; TLS=self-signed; ensure_tls").stdout   # 已涵蓋：不再產生
    assert cert.read_bytes() == before
    # 公司 CA 憑證一律不動，只提醒
    p = run(root, "DOMAIN=drs.other.example.internal; TLS=custom; ensure_tls")
    assert cert.read_bytes() == before and "公司 CA 憑證不包含 drs.other.example.internal" in p.stderr


def test_static_landing_page_uses_domain(root):
    _set_host_domain(root, AD_DOM)
    run(root, "write_portal")
    html = (root / "var" / "www" / "rallydrs-portal" / "index.html").read_text(encoding="utf-8")
    assert f"https://&lt;專案代號&gt;.{AD_DOM}/" in html and "rallytech" not in html


def test_host_nginx_and_project_nginx_non_default_domain(root):
    _set_host_domain(root, AD_DOM)
    conf = _host_conf(root)
    assert f"server_name *.{AD_DOM};" in conf and f"return 303 https://{AD_DOM}/login;" in conf
    assert f"server_name {AD_DOM};" in conf and DOMAIN + ";" not in conf.replace(AD_DOM, "")
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS=f"report.{AD_DOM},old-host.example.internal")
    pconf = _render(root, "cfxd")
    assert f"server_name cfxd.{AD_DOM};" in pconf
    assert f"server_name report.{AD_DOM} old-host.example.internal;" in pconf
    assert f"return 301 https://cfxd.{AD_DOM}$request_uri;" in pconf


def _env(root, code, **kv):
    f = root / "etc" / "rallydrs" / code / "app.env"
    f.write_text(f.read_text() + "".join(f"{k}={v}\n" for k, v in kv.items()), encoding="utf-8")


def test_instance_domain_problems(root):
    _set_host_domain(root, AD_DOM)
    add_portal(root)
    add_instance(root, "cfxd", 8102)
    _env(root, "portal", DR_PORTAL_DOMAIN=AD_DOM)
    _env(root, "cfxd", PUBLIC_URL=f"https://cfxd.{AD_DOM}", DR_PORTAL_URL=f"https://{AD_DOM.upper()}/")
    assert run(root, "instance_domain_problems portal; instance_domain_problems cfxd").stdout == ""
    reg = root / "etc" / "rallydrs" / "portal" / "projects.d"
    reg.mkdir()
    (reg / "cfxd.json").write_text(json.dumps({"code": "cfxd", "url": "https://cfxd.drs.rallytech.com.tw"}))
    out = run(root, "instance_domain_problems cfxd").stdout
    assert f"url=https://cfxd.drs.rallytech.com.tw，應為 https://cfxd.{AD_DOM}" in out
    (reg / "cfxd.json").write_text(json.dumps({"code": "cfxd", "url": f"https://cfxd.{AD_DOM}"}))
    # 轉換時沒有帶 --domain：app.env 是預設網域
    add_instance(root, "te", 8103)
    _env(root, "te", PUBLIC_URL="https://te.drs.rallytech.com.tw", DR_PORTAL_URL="https://drs.rallytech.com.tw")
    out = run(root, "instance_domain_problems te").stdout.splitlines()
    assert len(out) == 2 and f"應為 https://te.{AD_DOM}" in out[0] and f"應為 https://{AD_DOM}" in out[1]
    _set_host_domain(root, "drs.other.example.internal")
    assert "DR_PORTAL_DOMAIN" in run(root, "instance_domain_problems portal").stdout


@pytest.mark.skipif(os.geteuid() != 0, reason="portal-enable 需要 root")
def test_portal_enable_refuses_domain_mismatch(root):
    _set_host_domain(root, AD_DOM)
    add_portal(root)
    add_instance(root, "cfxd", 8102)
    _env(root, "portal", DR_PORTAL_DOMAIN=AD_DOM)
    _env(root, "cfxd", PUBLIC_URL="https://cfxd.drs.rallytech.com.tw", DR_PORTAL_URL="https://drs.rallytech.com.tw")
    p = run(root, "healthz_get() { echo CALLED >&2; }; set_project cfxd; cmd_portal_enable", check=False)
    assert p.returncode != 0 and "CALLED" not in p.stderr
    assert f"網址與這台主機的網域 {AD_DOM}" in p.stderr and "沒有切換" in p.stderr
    assert f"應為 https://cfxd.{AD_DOM}" in p.stderr and "sudo rallydrs --project cfxd install" in p.stderr
    assert "AUTH_MODE=ldap" in (root / "etc" / "rallydrs" / "cfxd" / "app.env").read_text()


def _snap(root, **state):
    d = root / "var" / "lib" / "rallydrs" / "_legacy-20261201-000000"
    d.mkdir(parents=True, exist_ok=True)
    (d / "state").write_text("PROJECT=cfxd\n" + "".join(f"{k}={v}\n" for k, v in state.items()))
    return d


def _pick(root, want="", snap=None):
    return run(root, f'set_project cfxd; SNAP="{snap or ""}"; legacy_pick_domain "{want}"; '
                     'echo "$DOMAIN|$DOMAIN_FROM"', check=False)


def test_legacy_pick_domain(root):
    # 全新轉換：--domain；沒有時沿用 host.conf；再沒有時預設網域
    assert _pick(root, AD_DOM).stdout.strip() == f"{AD_DOM}|--domain"
    assert _pick(root).stdout.strip().startswith(f"{DOMAIN}|沿用 ")
    (root / "etc" / "rallydrs" / "host.conf").unlink()
    assert _pick(root).stdout.strip().startswith("drs.rallytech.com.tw|預設網域")
    # 快照記錄的網域（主機層設定還沒做）：沿用；不同的 --domain 停止
    snap = _snap(root, snapshot=1, DOMAIN=AD_DOM, stopped=1)
    assert _pick(root, "", snap).stdout.strip().startswith(f"{AD_DOM}|沿用 {snap}/state")
    assert _pick(root, AD_DOM, snap).stdout.strip().startswith(f"{AD_DOM}|")
    p = _pick(root, "drs.other.example.internal", snap)
    assert p.returncode != 0 and f"上次未完成的轉換使用網域 {AD_DOM}" in p.stderr and "rollback-legacy" in p.stderr
    # 主機層設定已完成：host.conf 為準
    _set_host_domain(root, AD_DOM)
    snap = _snap(root, snapshot=1, DOMAIN=AD_DOM, host_setup=1)
    assert _pick(root, "", snap).stdout.strip().startswith(f"{AD_DOM}|沿用 ")
    p = _pick(root, "drs.rallytech.com.tw", snap)
    assert p.returncode != 0 and f"這次轉換已經以網域 {AD_DOM} 完成主機層設定" in p.stderr
    # 已轉換完成：不同的 --domain 停止
    snap = _snap(root, snapshot=1, DOMAIN=AD_DOM, host_setup=1, STATUS="done")
    p = _pick(root, "drs.rallytech.com.tw", snap)
    assert p.returncode != 0 and f"已經以網域 {AD_DOM} 轉換完成" in p.stderr


def test_legacy_pick_domain_rerun_before_snapshot(root):
    """第一次執行在建立快照前就停止（DNS 查不到）：重跑不加 --domain 時沿用當時的 --domain，不改用預設網域。"""
    (root / "etc" / "rallydrs" / "host.conf").unlink()
    pend = root / "var" / "lib" / "rallydrs" / ".migrate-legacy-cfxd.domain"
    run(root, f"set_project cfxd; DOMAIN={AD_DOM}; legacy_pending_save")
    assert pend.read_text() == f"DOMAIN={AD_DOM}\n"
    out = _pick(root).stdout.strip()
    assert out.startswith(f"{AD_DOM}|沿用上次執行的 --domain"), out
    # 還沒有快照（舊版還沒停止）：新給的 --domain 為準
    assert _pick(root, "drs.other.example.internal").stdout.strip() == "drs.other.example.internal|--domain"
    # 快照已記錄網域時以快照為準
    snap = _snap(root, snapshot=1, DOMAIN="drs.snap.example.internal")
    assert _pick(root, "", snap).stdout.strip().startswith("drs.snap.example.internal|沿用 ")
    # 記錄的內容不是有效的網域時不採用
    pend.write_text("DOMAIN=Bad_Domain\n")
    assert _pick(root).stdout.strip().startswith("drs.rallytech.com.tw|預設網域")
    # 其他專案的記錄不影響
    pend.unlink()
    run(root, f"set_project te; DOMAIN={AD_DOM}; legacy_pending_save")
    assert _pick(root).stdout.strip().startswith("drs.rallytech.com.tw|預設網域")


def test_migrate_legacy_records_domain_before_dns_check(root):
    """migrate-legacy 在 DNS 檢查（可能停止）之前記下網域；DNS 停止後重跑不加 --domain 仍用同一個網域。"""
    _legacy(root)
    (root / "etc" / "rallydrs" / "host.conf").unlink()
    stub = ('legacy_self_update() { :; }; need_root() { :; }; lock_host() { :; }; lock_project() { :; }; '
            'getent() { return 2; }; P=cfxd; ')
    p = run(root, stub + f"cmd_migrate_legacy --domain {AD_DOM}", check=False)
    assert p.returncode != 0 and f"查不到 cfxd.{AD_DOM} 的 DNS 紀錄" in p.stderr and "已記下" in p.stderr
    p = run(root, stub + "cmd_migrate_legacy", check=False)
    assert p.returncode != 0 and f"查不到 cfxd.{AD_DOM} 的 DNS 紀錄" in p.stderr, p.stderr
    assert f"網域：{AD_DOM}（沿用上次執行的 --domain" in p.stdout + p.stderr
    assert "drs.rallytech.com.tw" not in p.stdout


def test_migrate_legacy_default_domain_must_point_here(root):
    """沒有 --domain 的全新轉換（用預設網域）：預設網域的專案網址沒有指到這台主機時，在變更任何東西前停止。
    主機上較早的 rallydrs 不認得 --domain，使用者省略 --domain 執行後會自動更新到這一版：不可不知不覺以預設網域轉換。"""
    default = "drs.rallytech.com.tw"   # scripts/rallydrs.sh 的 DEFAULT_DOMAIN
    _legacy(root)
    (root / "etc" / "rallydrs" / "host.conf").unlink()
    pend = root / "var" / "lib" / "rallydrs" / ".migrate-legacy-cfxd.domain"
    base = ('legacy_self_update() { :; }; need_root() { :; }; lock_host() { :; }; lock_project() { :; }; '
            'local_addrs() { echo 192.0.2.10; }; preflight() { echo REACHED_PREFLIGHT; exit 0; }; P=cfxd; ')
    elsewhere = 'getent() { echo "203.0.113.7 STREAM x"; }; '
    for dns, why in ((elsewhere, "指到 203.0.113.7，不是這台主機"), ("getent() { return 2; }; ", "查不到 DNS 紀錄")):
        p = run(root, base + dns + "cmd_migrate_legacy", check=False)
        assert p.returncode != 0 and "REACHED_PREFLIGHT" not in p.stdout, p.stdout + p.stderr
        assert f"沒有指定 --domain，會使用預設網域 {default}" in p.stderr and why in p.stderr, p.stderr
        assert "--domain <網域>" in p.stderr and "bootstrap.sh" in p.stderr and "舊版服務與資料都沒有變更" in p.stderr
        assert not pend.exists() and (root / "opt" / "dailyreport" / ".env").exists()
    # 預設網域的專案網址指到這台主機：照常繼續（不記下網域）
    p = run(root, base + 'getent() { echo "192.0.2.10 STREAM x"; }; cmd_migrate_legacy', check=False)
    assert "REACHED_PREFLIGHT" in p.stdout and not pend.exists(), p.stdout + p.stderr
    # 明確指定預設網域（DNS 經過 NAT 指到別的位址）：照常繼續，DNS 只提醒
    p = run(root, base + elsewhere + f"cmd_migrate_legacy --domain {default}", check=False)
    assert "REACHED_PREFLIGHT" in p.stdout and "不是這台主機的位址" in p.stderr, p.stdout + p.stderr
    # --skip-dns-check：不檢查
    pend.unlink()
    p = run(root, base + elsewhere + "cmd_migrate_legacy --skip-dns-check", check=False)
    assert "REACHED_PREFLIGHT" in p.stdout, p.stdout + p.stderr


@pytest.mark.skipif(os.geteuid() != 0, reason="host-tls 需要 root")
@pytest.mark.parametrize("names,reused,missing", [
    (["*.drs.ad.example.internal"], True, ["drs.ad.example.internal（平台入口）"]),              # 萬用憑證沒有入口本身
    (["cfxd.drs.ad.example.internal"], True, ["drs.ad.example.internal（平台入口）", "*.drs.ad.example.internal"]),
    (["drs.ad.example.internal", "*.drs.ad.example.internal"], True, []),
    (["old-host.example.internal"], False, []),                                                  # 不包含新的專案網址
])
def test_legacy_cert_reuses_cert_covering_project(root, tmp_path, names, reused, missing):
    """轉換：舊版的公司 CA 憑證涵蓋新的專案網址就沿用（少了入口或 *.<網域> 時提醒），不降成自簽。"""
    _set_host_domain(root, AD_DOM)
    d = root / "srv" / "tls"
    d.mkdir(parents=True)
    cert, key = _ca_cert(d, names)
    le = root / "etc" / "dailyreport"
    le.mkdir(parents=True)
    (le / "install.conf").write_text(f"TLS=custom\nCERT=/srv/tls/{cert.name}\nKEY=/srv/tls/{key.name}\n")
    p = run(root, "set_project cfxd; legacy_cert; load_host_conf; echo \"TLS=$TLS\"")
    out = p.stdout + p.stderr
    tls = root / "etc" / "rallydrs" / "tls" / "cert.pem"
    if reused:
        assert "TLS=custom" in p.stdout and tls.read_bytes() == cert.read_bytes(), out
        assert "舊版的公司 CA 憑證涵蓋 cfxd.drs.ad.example.internal，沿用" in out
        for m in missing:
            assert m in out, out
        assert ("沿用的憑證不包含" in out) == bool(missing)
    else:
        assert "TLS=self-signed" in p.stdout and not tls.exists(), out
        assert "改用自簽憑證" in out


def test_legacy_host_ok(root):
    _set_host_domain(root, AD_DOM)
    add_instance(root, "te", 8103)
    body = 'set_project cfxd; for h in "$@"; do legacy_host_ok "$h" && echo "keep $h" || echo "drop $h"; done'
    out = run(root, f"set -- report.{AD_DOM} old-host.example.internal cfxd.{AD_DOM} {AD_DOM} te.{AD_DOM} "
                    f"10.1.2.3 'bad host'; {body}").stdout.splitlines()
    assert out == [f"keep report.{AD_DOM}", "keep old-host.example.internal", f"drop cfxd.{AD_DOM}",
                   f"drop {AD_DOM}", f"drop te.{AD_DOM}", "drop 10.1.2.3", "drop bad host"]


def test_legacy_pick_hosts_refilters_after_rollback(root):
    """退回舊版後以另一個網域重新轉換：install.conf 留下的舊網址要以新網域重新檢查（不可等於入口或專案網址）。"""
    _set_host_domain(root, AD_DOM)
    add_instance(root, "te", 8103)
    body = ('set_project cfxd; LEGACY_HOSTS="$1"; legacy_pick_hosts "$2"; echo "R=$LEGACY_HOSTS"')
    cases = [
        # 第一次（預設網域）留下的舊網址正好是新的入口網域 → 拿掉；舊版 HOST 也是同一個名稱 → 不加回
        ((AD_DOM, AD_DOM), ""),
        # 第一次留下的是新的專案網址 → 拿掉；舊版 HOST 也一樣 → 空白
        ((f"cfxd.{AD_DOM}", f"CFXD.{AD_DOM}."), ""),
        # 其他專案的網址拿掉，其他名稱保留（大小寫、結尾的點、重複都整理）
        ((f"te.{AD_DOM},Old-Host.example.internal.,old-host.example.internal", "x.example.internal"),
         "old-host.example.internal"),
        # 沒有舊網址：用舊版的 HOST
        (("", "Old-Host.example.internal"), "old-host.example.internal"),
        (("", "10.1.2.3"), ""),
    ]
    for (lh, host), want in cases:
        p = run(root, f"set -- '{lh}' '{host}'; {body}")
        assert p.stdout.strip().splitlines()[-1] == f"R={want}", (lh, host, p.stdout, p.stderr)
    p = run(root, f"set -- '{AD_DOM}' ''; {body}")
    assert f"舊網址 {AD_DOM} 是網域 {AD_DOM} 的入口或專案網址" in p.stderr
    # nginx：專案網址不會同時出現在 301 轉址的站台
    tok = "b" * 32
    for lh, has301 in ((f"cfxd.{AD_DOM}", False), ("old-host.example.internal", True)):
        out = run(root, f"set_project cfxd; load_project_conf; PORT=8102; PROXY_TOKEN={tok}; LEGACY_HOSTS='{lh}'; "
                        f"legacy_pick_hosts ''; render_project_nginx").stdout
        assert ("server_name old-host.example.internal;" in out) == has301, out
        assert ("return 301 https://cfxd." in out) == has301, out
        assert len(re.findall(rf"server_name[^;]*\bcfxd\.{re.escape(AD_DOM)}\b", out)) >= 1


def _legacy(root, ad_domain="", suffix=""):
    import sqlite3

    leg = root / "opt" / "dailyreport"
    (leg / "instance").mkdir(parents=True)
    (leg / ".env").write_text(f"SECRET_KEY=x\nAD_DOMAIN={ad_domain}\n" if ad_domain else "SECRET_KEY=x\n")
    con = sqlite3.connect(leg / "instance" / "dailyreport.db")
    con.execute("CREATE TABLE app_setting (key TEXT PRIMARY KEY, value TEXT)")
    if suffix:
        con.execute("INSERT INTO app_setting VALUES ('login_suffix', ?)", (json.dumps(suffix),))
    con.commit()
    con.close()
    return leg


def test_legacy_check_domain_refuses_ad_domain(root):
    _legacy(root, ad_domain="AD.Example.Internal", suffix="@corp.example.internal")
    assert run(root, "legacy_ad_names").stdout.split() == ["ad.example.internal", "corp.example.internal"]
    for dom in ("ad.example.internal", "corp.example.internal"):
        p = run(root, f"set_project cfxd; DOMAIN={dom}; legacy_check_domain", check=False)
        assert p.returncode != 0 and "AD 網域" in p.stderr and f"--domain drs.{dom}" in p.stderr
    run(root, f"set_project cfxd; DOMAIN={AD_DOM}; legacy_check_domain")


def test_legacy_check_domain_refuses_change_with_instances(root):
    _legacy(root)
    add_instance(root, "cfxd", 8102, MIGRATED_FROM="/opt/dailyreport")   # 之前轉換後退回舊版留下的
    run(root, f"set_project cfxd; DOMAIN={AD_DOM}; legacy_check_domain")
    add_instance(root, "te", 8103)
    p = run(root, f"set_project cfxd; DOMAIN={AD_DOM}; legacy_check_domain", check=False)
    assert p.returncode != 0 and f"這台主機的網域是 {DOMAIN}" in p.stderr and "te" in p.stderr


def test_migrate_legacy_self_update_before_strict_options(root):
    """主機上較早的 rallydrs 不認得新選項：先只取 --repo / --branch 更新自己（交給最新版），再檢查其他選項。"""
    _legacy(root)
    stub = 'legacy_self_update() { echo "SELF-UPDATE $*"; exit 0; }; need_root() { :; }; P=cfxd; '
    out = run(root, stub + "cmd_migrate_legacy --bogus x --repo R --branch B --domain D").stdout
    assert out.strip() == "SELF-UPDATE R B --bogus x --repo R --branch B --domain D"
    stub = 'legacy_self_update() { :; }; need_root() { :; }; lock_host() { echo LOCKED; }; P=cfxd; '
    p = run(root, stub + "cmd_migrate_legacy --bogus", check=False)
    assert p.returncode != 0 and "不認得的選項 --bogus（--domain、--repo、--branch、--skip-dns-check、--no-legacy-host、--ip、--no-ip-access）" in p.stderr
    p = run(root, stub + "cmd_migrate_legacy --domain Bad_Domain.example", check=False)
    assert p.returncode != 0 and "格式不正確" in p.stderr and "LOCKED" not in p.stdout
    p = run(root, stub + "cmd_migrate_legacy --domain", check=False)
    assert p.returncode != 0 and "--domain 需要網域" in p.stderr


def test_main_accepts_options_before_command(root):
    stub = ('cmd_migrate_legacy() { echo "MIGRATE P=$P ARGS=$*"; }; '
            'cmd_portal_install() { echo "PORTAL ARGS=$*"; }; need_root() { :; }; ')
    out = run(root, stub + f"main --domain {AD_DOM} migrate-legacy --project cfxd --skip-dns-check").stdout
    assert out.strip() == f"MIGRATE P=cfxd ARGS=--domain {AD_DOM} --skip-dns-check"
    out = run(root, stub + f"main migrate-legacy --project cfxd --domain {AD_DOM}").stdout
    assert out.strip() == f"MIGRATE P=cfxd ARGS=--domain {AD_DOM}"
    out = run(root, stub + f"main --domain {AD_DOM} portal install --no-prompt").stdout
    assert out.strip() == f"PORTAL ARGS=--domain {AD_DOM} --no-prompt"


@pytest.mark.skipif(os.geteuid() != 0, reason="bootstrap 需要 root")
def test_bootstrap_skips_option_values_when_detecting_command(root, tmp_path):
    boot = REPO / "scripts" / "bootstrap.sh"
    env = {"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "RALLYDRS_ROOT": str(root), "HOME": str(tmp_path)}
    # 只有選項（--domain 的值不是指令）：說明後停止，不下載任何東西
    _set_host_domain(root, AD_DOM)
    p = subprocess.run(["bash", str(boot), "--domain", AD_DOM], capture_output=True, text=True, env=env,
                       stdin=subprocess.DEVNULL)
    assert p.returncode == 1 and "請指定專案與指令" in p.stderr
    assert f"https://<專案>.{AD_DOM}/" in p.stderr and "rallytech" not in p.stderr
    # 舊版主機：選項的值不會被當成指令（--name x status 仍交給舊版的 dailyreport.sh status）
    leg = root / "opt" / "dailyreport"
    (leg / "scripts").mkdir(parents=True)
    (leg / ".env").write_text("SECRET_KEY=x\n")
    (leg / "scripts" / "dailyreport.sh").write_text('echo "LEGACY $*"\n')
    for args in (["--name", "x", "status"], ["--domain", AD_DOM, "status"]):
        p = subprocess.run(["bash", str(boot), *args], capture_output=True, text=True, env=env,
                           stdin=subprocess.DEVNULL)
        assert p.returncode == 0 and p.stdout.strip() == "LEGACY " + " ".join(args), (args, p.stdout, p.stderr)
    assert f"migrate-legacy --project cfxd [--domain <網域>]" in p.stderr


def test_bootstrap_help_without_host_conf(tmp_path):
    """全新主機或 v4 主機（沒有 host.conf）忘了指令時：印出說明並以 1 結束，不可被 set -e / pipefail 提前中斷。"""
    boot = REPO / "scripts" / "bootstrap.sh"
    env = {"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "RALLYDRS_ROOT": str(tmp_path), "HOME": str(tmp_path)}
    for args in (["--project", "cfxd"], ["--project", "cfxd", "--domain", "drs.ad.example.internal"]):
        p = subprocess.run(["bash", str(boot), *args], capture_output=True, text=True, env=env,
                           stdin=subprocess.DEVNULL)
        assert p.returncode == 1, (args, p.stderr)
        assert "請指定專案與指令" in p.stderr and "https://<專案>.<網域>/" in p.stderr
        assert "沒有指定時用 drs.rallytech.com.tw" in p.stderr


def test_v4_migration_guidance_mentions_domain():
    """v4 主機看到的轉換說明（相容腳本的升級結果與提示、host-setup 的拒絕訊息）都要帶 --domain：
    照著做的非預設網域主機才不會以預設網域轉換。"""
    lines = [(f, ln) for f in ("dailyreport.sh", "rallydrs.sh", "bootstrap.sh")
             for ln in (REPO / "scripts" / f).read_text(encoding="utf-8").splitlines()
             if "migrate-legacy --project cfxd" in ln]
    assert len(lines) >= 8
    bad = [(f, ln.strip()) for f, ln in lines if "--domain" not in ln]
    assert not bad, bad
    text = (REPO / "scripts" / "dailyreport.sh").read_text(encoding="utf-8")
    assert "沒有指定時用 drs.rallytech.com.tw" in text and "不認得 --domain" in text


# ---------------------------------------------------------------- 舊網址不保留（migrate-legacy --no-legacy-host）


def test_legacy_pick_hosts_no_legacy_host(root):
    body = ('set_project cfxd; NO_LEGACY_HOST=1; LEGACY_HOSTS="old-host.example.internal"; '
            'legacy_pick_hosts "old-host.example.internal"; echo "R=$LEGACY_HOSTS"')
    p = run(root, body)
    assert p.stdout.strip().splitlines()[-1] == "R="
    assert "舊網址 old-host.example.internal 不保留（--no-legacy-host）" in p.stdout
    out = run(root, f"set_project cfxd; load_project_conf; PORT=8102; PROXY_TOKEN={'b' * 32}; NO_LEGACY_HOST=1; "
                    "LEGACY_HOSTS=old-host.example.internal; legacy_pick_hosts old-host.example.internal >/dev/null; "
                    "render_project_nginx").stdout
    assert "old-host" not in out and "return 301 https://cfxd." not in out


def test_legacy_pick_options_precedence(root):
    """--no-legacy-host / --ip / --no-ip-access：這次的選項 > 快照 > 建立快照前記下的 > install.conf。"""
    def pick(args="'' '' ''", snap=""):
        return run(root, f'set_project cfxd; SNAP="{snap}"; legacy_pick_options {args}; '
                         'echo "$MIG_NOLEG|$MIG_IPMODE|$MIG_IP"').stdout.strip().splitlines()[-1]

    assert pick() == "||"
    add_instance(root, "cfxd", 8102, NO_LEGACY_HOST=1, MIGRATED_FROM="/opt/dailyreport")
    assert pick() == "1||"  # 退回舊版後再轉換：install.conf 保留（rollback-legacy 不刪 /etc/rallydrs/cfxd）
    assert pick("0 '' ''") == "0||"  # --legacy-host
    pend = root / "var" / "lib" / "rallydrs" / ".migrate-legacy-cfxd.domain"
    pend.parent.mkdir(parents=True, exist_ok=True)
    pend.write_text(f"DOMAIN={AD_DOM}\nNO_LEGACY_HOST=0\nIP_MODE=on\nIP=192.0.2.10\n")
    assert pick() == "|on|192.0.2.10"  # 記下的 0 → 保留舊網址（不是 1）
    snap = _snap(root, snapshot=1, NO_LEGACY_HOST=1, IP_MODE="off")
    assert pick(snap=snap) == "1|off|"
    assert pick("'' on 198.51.100.20", snap) == "1|on|198.51.100.20"


def test_legacy_pending_save_keeps_options(root):
    pend = root / "var" / "lib" / "rallydrs" / ".migrate-legacy-cfxd.domain"
    run(root, f"set_project cfxd; DOMAIN={AD_DOM}; DOMAIN_FROM=--domain; MIG_NOLEG=1; MIG_IPMODE=on; "
              "MIG_IP=192.0.2.10; legacy_pending_save")
    assert pend.read_text() == f"DOMAIN={AD_DOM}\nNO_LEGACY_HOST=1\nIP_MODE=on\nIP=192.0.2.10\n"
    # 這次沒有 --domain（沿用記下的）：網域仍保留；只給 --no-ip-access
    run(root, f"set_project cfxd; DOMAIN={AD_DOM}; DOMAIN_FROM=沿用上次; MIG_NOLEG=; MIG_IPMODE=off; MIG_IP=; "
              "legacy_pending_save")
    assert pend.read_text() == f"DOMAIN={AD_DOM}\nIP_MODE=off\n"


def test_migrate_legacy_rejects_conflicting_ip_options(root):
    _legacy(root)
    stub = 'legacy_self_update() { :; }; need_root() { :; }; lock_host() { echo LOCKED; }; P=cfxd; '
    p = run(root, stub + "cmd_migrate_legacy --ip 192.0.2.10 --no-ip-access", check=False)
    assert p.returncode != 0 and "不能同時使用" in p.stderr and "LOCKED" not in p.stdout
    p = run(root, stub + "cmd_migrate_legacy --ip 127.0.0.1", check=False)
    assert p.returncode != 0 and "不能當連線位址" in p.stderr


def test_tls_legacy_names_prunes_unused_names(root):
    """自簽憑證裡不再使用的舊網址（--no-legacy-host 之後）重新產生時拿掉；公司 CA 憑證不動。"""
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS="old-host.example.internal")
    run(root, "make_self_signed >/dev/null")
    cert = root / "etc" / "rallydrs" / "tls" / "cert.pem"
    names = run(root, f"cert_san_names {cert}").stdout.split()
    assert "old-host.example.internal" in names
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS="", NO_LEGACY_HOST=1)
    p = run(root, "tls_legacy_names")
    assert "自簽憑證拿掉不再使用的名稱 old-host.example.internal" in p.stdout
    names = run(root, f"cert_san_names {cert}").stdout.split()
    assert "old-host.example.internal" not in names and DOMAIN in names and f"*.{DOMAIN}" in names
    # 沒有變更時不重新產生
    assert "自簽憑證" not in run(root, "tls_legacy_names").stdout


def test_acceptance_stale_san_hint_names_a_command_that_prunes(root):
    """acceptance.sh 對憑證上多餘名稱的提醒：指出的指令（--project <p> install 走 tls_legacy_names）真的會拿掉；
    host-setup（ensure_tls）在憑證涵蓋網域時沿用，不會拿掉，所以不能叫人重跑 host-setup。"""
    text = (REPO / "scripts" / "acceptance.sh").read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if "憑證還有其他名稱" in ln)
    assert "host-setup" not in line and "sudo rallydrs --project $PROJECT install" in line
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS="old-host.example.internal")
    run(root, "make_self_signed >/dev/null")
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS="")
    cert = root / "etc" / "rallydrs" / "tls" / "cert.pem"
    assert "沿用" in run(root, "ensure_tls").stdout  # host-setup 的路徑：不動
    assert "old-host.example.internal" in run(root, f"cert_san_names {cert}").stdout.split()
    run(root, "tls_legacy_names")  # install 的路徑
    assert "old-host.example.internal" not in run(root, f"cert_san_names {cert}").stdout.split()


def test_docs_match_ip_access_behaviour():
    """docs 與實際行為一致：IP 備援入口預設開啟（IP 不再一律拒絕）；IP 上的 cookie 隔離擋不住網頁指令碼（不能宣稱擋得住）；
    分配過的連接埠不再分給其他專案；從 IP 使用救援連結也記 IP 登入。"""
    deploy = (REPO / "docs" / "deploy.md").read_text(encoding="utf-8")
    portal = (REPO / "docs" / "portal.md").read_text(encoding="utf-8")
    assert "用 IP 或其他網域的名稱連線會被拒絕" not in deploy
    assert "沒有 SNI 或其他網域一律拒絕" not in deploy
    assert "直接用 IP 連線是「IP 備援入口」" in deploy
    for text in (deploy, portal):
        assert "一個站台無法替其他站台設定 cookie" not in text and "一個站台不能替其他站台設定 cookie" not in text
        assert "共用一個 cookie 空間" in text and "document.cookie" in text
        assert "主機救援連結" in text
    assert "/etc/rallydrs/ip-ports" in deploy
    assert "公司 CA 憑證不會自動更新" in deploy


def _short_cert(root, days, cn=DOMAIN):
    tls = root / "etc" / "rallydrs" / "tls"
    tls.mkdir(parents=True, exist_ok=True)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", str(days), "-subj", f"/CN={cn}",
                    "-addext", f"subjectAltName=DNS:{DOMAIN},DNS:*.{DOMAIN}", "-keyout", str(tls / "key.pem"),
                    "-out", str(tls / "cert.pem")], check=True, capture_output=True)
    return tls / "cert.pem"


def test_ensure_tls_renews_expiring_self_signed(root):
    """host-setup（ensure_tls）：網域的自簽憑證剩 30 天以內時重新產生（docs/deploy.md 的說明）；公司 CA 憑證不動。"""
    cert = _short_cert(root, 10)
    out = run(root, "ensure_tls").stdout
    assert "重新產生" in out
    assert int(run(root, f"cert_days {cert}").stdout) > 800
    # 還有很久：沿用
    assert "沿用" in run(root, "ensure_tls").stdout
    # 公司 CA：不動
    cert = _short_cert(root, 10)
    before = cert.read_bytes()
    hc = root / "etc" / "rallydrs" / "host.conf"
    hc.write_text(hc.read_text().replace("TLS=self-signed", "TLS=custom"), encoding="utf-8")
    assert "沿用" in run(root, "ensure_tls").stdout and cert.read_bytes() == before


@pytest.mark.parametrize("conf,status,text", [
    ({"LEGACY_HOSTS": "old-host.example.internal", "NO_LEGACY_HOST": 1}, "失敗", "設定為不保留舊網址"),
    ({"LEGACY_HOSTS": "old-host.example.internal"}, "ok", "old-host.example.internal 轉到"),
    ({"LEGACY_HOSTS": "", "NO_LEGACY_HOST": 1}, "ok", "不保留（--no-legacy-host）"),
    ({"LEGACY_HOSTS": ""}, None, ""),
])
def test_doctor_legacy_item(root, conf, status, text):
    """doctor 的「舊網址」：設定 --no-legacy-host 卻還有 LEGACY_HOSTS 時列為失敗（與 acceptance.sh、docs 一致）。"""
    add_instance(root, "cfxd", 8102, **conf)
    out = run(root, 'set_project cfxd; load_project_conf; doctor_legacy_item 專案; echo "FAIL=$N_FAIL OK=$N_OK"').stdout
    if status is None:
        assert "舊網址" not in out and "FAIL=0 OK=0" in out
    elif status == "ok":
        assert text in out and "FAIL=0 OK=1" in out
    else:
        assert text in out and "FAIL=1" in out and "--legacy-host" in out


def test_install_warns_no_legacy_host_conflict():
    body = SCRIPT.read_text(encoding="utf-8").split("\ncmd_install() {", 1)[1].split("\n}\n", 1)[0]
    assert 'if [[ "${NO_LEGACY_HOST:-}" == 1 && -n "$LEGACY_HOSTS" ]]; then' in body


def test_legacy_done_options_removes_old_host(root):
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS="old-host.example.internal", MIGRATED_FROM="/opt/dailyreport")
    stub = 'write_project_nginx() { echo "NGINX $LEGACY_HOSTS"; }; tls_legacy_names() { echo TLS; }; '
    out = run(root, stub + "set_project cfxd; legacy_done_options 1 '' ''").stdout
    assert "NGINX \nTLS" in out or ("NGINX" in out and "TLS" in out)
    assert "舊網址 old-host.example.internal 不再回應" in out
    conf = (root / "etc" / "rallydrs" / "cfxd" / "install.conf").read_text()
    assert "LEGACY_HOSTS=''" in conf or "LEGACY_HOSTS=\n" in conf or "LEGACY_HOSTS=\"\"" in conf
    assert "NO_LEGACY_HOST=1" in conf


def test_legacy_done_options_custom_ca_warns_old_name_in_cert(root):
    """公司 CA 憑證：--no-legacy-host 不會變更憑證，舊網址仍在憑證上時提醒重新申請，不說「憑證已拿掉」。"""
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS="old-host.example.internal", MIGRATED_FROM="/opt/dailyreport")
    run(root, "make_self_signed >/dev/null")  # 當成公司 CA 簽發、包含舊網址的憑證
    hc = root / "etc" / "rallydrs" / "host.conf"
    hc.write_text(hc.read_text().replace("TLS=self-signed", "TLS=custom"), encoding="utf-8")
    cert = root / "etc" / "rallydrs" / "tls" / "cert.pem"
    before = cert.read_bytes()
    stub = 'write_project_nginx() { echo "NGINX $LEGACY_HOSTS"; }; '
    p = run(root, stub + "set_project cfxd; legacy_done_options 1 '' ''")
    assert "公司 CA 憑證仍包含不再使用的舊網址 old-host.example.internal" in p.stderr
    assert "sudo rallydrs host-tls --cert" in p.stderr
    assert "nginx 與自簽憑證都已拿掉" not in p.stdout and "公司 CA 憑證不會自動變更" in p.stdout
    assert cert.read_bytes() == before  # 公司 CA 憑證不動
    # 憑證本來就沒有舊名稱：不提醒
    add_instance(root, "cfxd", 8102, LEGACY_HOSTS="other-old.example.internal", MIGRATED_FROM="/opt/dailyreport")
    p = run(root, stub + "set_project cfxd; legacy_done_options 1 '' ''")
    assert "仍包含不再使用的舊網址" not in p.stderr
    # 首次轉換（legacy_pick_hosts）的說明也依憑證種類
    p = run(root, "set_project cfxd; NO_LEGACY_HOST=1; LEGACY_HOSTS=; legacy_pick_hosts Old-Host.example.internal; "
                  'echo "D=$LEGACY_DROPPED"')
    assert "公司 CA 憑證不會自動變更" in p.stdout and "D=old-host.example.internal" in p.stdout


# ---------------------------------------------------------------- IP 備援入口


IPA = "192.0.2.10"


def _ip_host(root, access="1", addr=IPA, how="manual"):
    (root / "etc" / "rallydrs" / "host.conf").write_text(
        f"DOMAIN={DOMAIN}\nTLS=self-signed\nIP_ACCESS={access}\nIP_ADDR={addr}\nIP_ADDR_SET={how}\n", encoding="utf-8")


@pytest.mark.parametrize("addr,ok", [("192.0.2.10", True), ("198.51.100.1", True), ("127.0.0.1", False),
                                     ("0.1.2.3", False), ("224.0.0.1", False), ("169.254.1.1", False),
                                     ("192.0.2.010", False), ("192.0.2.256", False), ("192.0.2", False),
                                     ("drs.example.internal", False)])
def test_valid_ipv4(root, addr, ok):
    p = run(root, f"valid_ipv4 '{addr}'; echo \"R=$REPLY\"", check=False)
    assert (p.returncode == 0 and f"R={addr}" in p.stdout) == ok, (addr, p.stdout, p.stderr)


def test_ip_decide(root):
    det = "detect_ip() { echo 192.0.2.10; }; "
    show = '; echo "$IP_ACCESS|$IP_ADDR|$IP_ADDR_SET"'
    # host.conf 還沒有設定過：預設開啟、自動偵測
    assert run(root, det + "ip_decide '' ''" + show).stdout.strip() == "1|192.0.2.10|auto"
    assert run(root, det + "ip_decide off ''" + show).stdout.strip() == "0||"
    assert run(root, det + "ip_decide '' 198.51.100.20" + show).stdout.strip() == "1|198.51.100.20|manual"
    # 已關閉：沒有選項時維持關閉
    _ip_host(root, access="0", addr="", how="")
    assert run(root, det + "ip_decide '' ''" + show).stdout.strip() == "0||"
    assert run(root, det + "ip_decide on ''" + show).stdout.strip() == "1|192.0.2.10|auto"
    # 手動指定的 IP 不會被自動偵測蓋掉；自動偵測的 IP 變更時改用新的並提醒
    _ip_host(root, addr="198.51.100.20", how="manual")
    assert run(root, det + "ip_decide '' ''" + show).stdout.strip() == "1|198.51.100.20|manual"
    # --ip auto：改回自動偵測（也會開啟）
    assert run(root, det + "ip_decide '' auto" + show).stdout.strip().splitlines()[-1] == "1|192.0.2.10|auto"
    _ip_host(root, access="0", addr="198.51.100.20", how="manual")
    assert run(root, det + "ip_decide '' auto" + show).stdout.strip().splitlines()[-1] == "1|192.0.2.10|auto"
    _ip_host(root, addr="198.51.100.20", how="auto")
    p = run(root, det + "ip_decide '' ''" + show)
    assert p.stdout.strip().splitlines()[-1] == "1|192.0.2.10|auto" and "從 198.51.100.20 變成 192.0.2.10" in p.stderr
    # 偵測不到
    p = run(root, "detect_ip() { :; }; IP_ACCESS=; IP_ADDR=; IP_ADDR_SET=; ip_decide '' ''" + show)
    assert p.stdout.strip().splitlines()[-1] == "1||" and "偵測不到" in p.stderr


def test_host_conf_saves_ip_settings(root):
    run(root, "IP_ACCESS=1; IP_ADDR=192.0.2.10; IP_ADDR_SET=manual; save_host_conf")
    out = run(root, 'echo "$IP_ACCESS|$IP_ADDR|$IP_ADDR_SET|$DOMAIN"').stdout.strip()
    assert out == f"1|192.0.2.10|manual|{DOMAIN}"


def test_alloc_ip_port(root):
    _ip_host(root)
    add_instance(root, "cfxd", 8102)
    add_instance(root, "te", 8103)
    add_portal(root)
    ss = "ss() { :; }; "
    alloc = ss + "set_project PROJ; load_project_conf; alloc_ip_port; [[ -z $IP_PORT ]] || grep -q ^IP_PORT= $P_CONF || echo IP_PORT=$IP_PORT >> $P_CONF; echo \"P=$IP_PORT\""
    assert run(root, alloc.replace("PROJ", "cfxd")).stdout.strip().endswith("P=11443")
    assert run(root, alloc.replace("PROJ", "te")).stdout.strip().endswith("P=12443")
    assert run(root, alloc.replace("PROJ", "cfxd")).stdout.strip().endswith("P=11443")  # 已有就沿用
    assert "IP_PORT" not in (root / "etc" / "rallydrs" / "portal" / "install.conf").read_text()
    assert run(root, "ALLOW_PORTAL=1; " + alloc.replace("PROJ", "portal")).stdout.strip().endswith("P=")
    # 連接埠被其他程式使用：跳過
    add_instance(root, "ab", 8104)
    busy = 'ss() { [[ "$*" == *":13443"* ]] && echo LISTEN; return 0; }; '
    out = run(root, busy + "set_project ab; load_project_conf; alloc_ip_port; echo \"P=$IP_PORT\"").stdout
    assert out.strip().endswith("P=14443")
    # 重複（手動改錯）停止
    add_instance(root, "cd", 8105, IP_PORT=11443)
    p = run(root, ss + "set_project cd; load_project_conf; alloc_ip_port", check=False)
    assert p.returncode != 0 and "已被其他專案使用" in p.stderr
    # 關閉時不分配
    _ip_host(root, access="0")
    assert run(root, alloc.replace("PROJ", "ab")).stdout.strip().endswith("P=")


def test_alloc_ip_port_never_reused_after_conf_removed(root):
    """專案的 install.conf 刪掉後，它的連接埠（IP 上的瀏覽器來源）不會分給別的專案；同一個代號重新安裝時拿回原本的。"""
    _ip_host(root)
    add_instance(root, "aa", 8102)
    ss = "ss() { :; }; "
    alloc = ss + "set_project PROJ; load_project_conf; alloc_ip_port; [[ -z $IP_PORT ]] || grep -q ^IP_PORT= $P_CONF || echo IP_PORT=$IP_PORT >> $P_CONF; echo \"P=$IP_PORT\""
    assert run(root, alloc.replace("PROJ", "aa")).stdout.strip().endswith("P=11443")
    ledger = root / "etc" / "rallydrs" / "ip-ports"
    assert ledger.read_text().splitlines() == ["11443 aa"]
    shutil.rmtree(root / "etc" / "rallydrs" / "aa")
    add_instance(root, "bb", 8103)
    assert run(root, alloc.replace("PROJ", "bb")).stdout.strip().endswith("P=12443")
    add_instance(root, "aa", 8104)
    out = run(root, alloc.replace("PROJ", "aa")).stdout
    assert out.strip().endswith("P=11443") and "沿用這個專案之前的連接埠" in out
    assert ledger.read_text().splitlines() == ["11443 aa", "12443 bb"]
    # 手動把另一個（已刪除的）專案的連接埠寫進 install.conf：停止
    add_instance(root, "cc", 8105, IP_PORT=11443)
    shutil.rmtree(root / "etc" / "rallydrs" / "aa")
    p = run(root, ss + "set_project cc; load_project_conf; alloc_ip_port", check=False)
    assert p.returncode != 0 and "已刪除的專案" in p.stderr
    # 升級前就有的 IP_PORT（沒有分配紀錄）：補記
    ledger.unlink()
    add_instance(root, "dd", 8106, IP_PORT=13443)
    run(root, ss + "set_project dd; load_project_conf; alloc_ip_port")
    assert ledger.read_text().splitlines() == ["13443 dd"]


HOST_SETUP_STUBS = ("need_root() { :; }; lock_host() { :; }; PKGS_DONE=1; setup_ntp() { :; }; update_host_src() { :; }; "
                    "host_drift() { :; }; src_dir() { :; }; ensure_client_group() { :; }; install_host_units() { :; }; "
                    "install_tmpfiles() { :; }; setup_postgresql() { :; }; ensure_tls() { :; }; ensure_ip_tls() { :; }; "
                    "write_host_nginx() { :; }; ip_firewall_hint() { :; }; portal_installed() { return 1; }; ")


def test_host_setup_keeps_host_conf_when_ip_apply_fails(root):
    """host-setup --ip：nginx 不接受新的 IP 設定（ip_access_apply 停止）時，host.conf 仍是原本的 IP 設定（與 nginx、app.env 一致）。"""
    _ip_host(root, addr="192.0.2.10")
    add_instance(root, "cfxd", 8102, IP_PORT=11443)
    hc = root / "etc" / "rallydrs" / "host.conf"
    fail = 'ip_access_apply() { echo "APPLY $IP_ADDR"; die "nginx 不接受 IP 備援入口的設定"; }; '
    p = run(root, HOST_SETUP_STUBS + fail + "cmd_host_setup --ip 192.0.2.20", check=False)
    assert p.returncode != 0 and "APPLY 192.0.2.20" in p.stdout, p.stdout + p.stderr
    conf = hc.read_text()
    assert "IP_ADDR=192.0.2.10" in conf and "192.0.2.20" not in conf and "IP_ACCESS=1" in conf
    assert f"DOMAIN={DOMAIN}" in conf
    # 套用成功：寫入新的設定
    ok = 'ip_access_apply() { echo "APPLY $IP_ADDR"; }; '
    run(root, HOST_SETUP_STUBS + ok + "cmd_host_setup --ip 192.0.2.20")
    conf = hc.read_text()
    assert "IP_ADDR=192.0.2.20" in conf and "IP_ADDR_SET=manual" in conf


def _ip_setup(root):
    """IP 備援入口開啟、入口與兩個專案（cfxd 11443、te 12443），產生 IP 憑證與設定片段。"""
    _ip_host(root)
    add_portal(root)
    add_instance(root, "cfxd", 8102, IP_PORT=11443)
    add_instance(root, "te", 8103, IP_PORT=12443)
    run(root, "ensure_ip_tls >/dev/null")


def test_ip_cert_separate_from_domain_cert(root):
    _ip_setup(root)
    tls = root / "etc" / "rallydrs" / "tls"
    assert not (tls / "cert.pem").exists()  # 網域的憑證不動（這裡沒有產生）
    names = run(root, f"cert_san_names {tls / 'ip-cert.pem'}").stdout.split()
    assert names == [IPA]
    snip = (root / "etc" / "nginx" / "snippets" / "rallydrs-tls-ip.conf").read_text()
    assert "ip-cert.pem" in snip and "Strict-Transport-Security" not in snip
    # 沿用；IP 變更或剩 30 天以內時重新產生
    assert "沿用" in run(root, "ensure_ip_tls").stdout
    _ip_host(root, addr="198.51.100.20")
    assert "已產生 IP 備援入口的自簽憑證（IP:198.51.100.20" in run(root, "ensure_ip_tls").stdout
    assert "已產生" in run(root, "cert_days() { echo 10; }; ensure_ip_tls").stdout


def test_render_project_ip_block(root):
    _ip_setup(root)
    conf = _render(root, "cfxd")
    # 網域的 server 與 IP 關閉時相同（沒有 Cookie 覆寫、Host 是 $host）
    dom = [b for b in _servers(conf) if f"server_name cfxd.{DOMAIN};" in b and "443 ssl" in b][0]
    assert "proxy_set_header Cookie" not in dom and "proxy_set_header Host $host;" in dom
    ipb = [b for b in _servers(conf) if f"server_name {IPA};" in b]
    assert len(ipb) == 1
    b = ipb[0]
    assert "listen 11443 ssl;" in b and "default_server" not in b
    assert "rallydrs-tls-ip.conf;" in b and "rallydrs-tls.conf" not in b
    assert f'if ($host != "{IPA}") {{ return 444; }}' in b
    assert f"error_page 497 =307 https://{IPA}:11443$request_uri;" in b
    assert f'proxy_set_header Host "{IPA}:11443";' in b and f'proxy_set_header X-Forwarded-Host "{IPA}:11443";' in b
    assert b.count('proxy_set_header Cookie "$rallydrs_cfxd_ipck0$rallydrs_cfxd_ipck1$rallydrs_cfxd_ipck2";') == \
        b.count("proxy_pass http://127.0.0.1:8101;") >= 3
    assert "proxy_cookie_flags ~(?i)^__host-(?!rallydrs_cfxd(?:_seen|_remember)?$) nosecure;" in b
    assert "limit_req zone=rallydrs_cfxd_anon" in b and "location ~ ^/portal/(start|enter|rescue)(/|$)" in b
    # http 層：只取出本站自己的 cookie
    for i, n in enumerate(("__Host-rallydrs_cfxd", "__Host-rallydrs_cfxd_seen", "__Host-rallydrs_cfxd_remember")):
        assert (f'map $http_cookie $rallydrs_cfxd_ipck{i} {{\n    "~(?:^|;)\\s*(?<rallydrs_cfxd_ipv{i}>{n}=[^;]*)" '
                f'"$rallydrs_cfxd_ipv{i}; ";\n    default "";\n}}') in conf
    # 沒有分配連接埠或 IP 關閉：沒有 IP 站台
    add_instance(root, "te", 8103)
    assert IPA not in _render(root, "te")
    _ip_host(root, access="0")
    assert IPA not in _render(root, "cfxd")


def test_render_portal_ip_default_server(root):
    _ip_setup(root)
    conf = _render(root, "portal")
    b = [b for b in _servers(conf) if f"server_name {IPA};" in b][0]
    assert "listen 443 ssl default_server;" in b and f"    # rallydrs-ip-portal {IPA}" in b
    assert "error_page 497 =307 https://192.0.2.10$request_uri;" in b
    assert f'proxy_set_header Host "{IPA}";' in b and "location ^~ /go/ {" in b and "location @down {" in b
    assert "proxy_cookie_flags ~(?i)^__host-(?!rallydrs_portal(?:_seen|_remember)?$) nosecure;" in b
    assert '"$rallydrs_portal_ipck0$rallydrs_portal_ipck1$rallydrs_portal_ipck2"' in b


def test_host_nginx_ip_default_server_variants(root):
    _ip_setup(root)
    ngx = root / "etc" / "nginx"
    portal_file = ngx / "sites-available" / "01-rallydrs-portal.conf"
    portal_file.parent.mkdir(parents=True, exist_ok=True)
    (ngx / "sites-enabled").mkdir(parents=True, exist_ok=True)
    # 入口沒有執行（或沒有入口設定）：主機層有靜態的 IP 預設站台，不拒絕交握
    conf = _host_conf(root)
    tls443 = [b for b in _servers(conf) if "listen 443 ssl default_server;" in b]
    assert len(tls443) == 1 and f"server_name {IPA};" in tls443[0] and "ssl_reject_handshake" not in conf
    assert f'if ($host != "{IPA}") {{ return 444; }}' in tls443[0] and "rallydrs-tls-ip.conf" in tls443[0]
    http_ip = [b for b in _servers(conf) if f"server_name {IPA};" in b and "listen 80;" in b]
    assert len(http_ip) == 1 and f"return 301 https://{IPA}$request_uri;" in http_ip[0]
    # 入口設定有 IP 備援入口且已啟用：主機層沒有 443 的預設站台
    portal_file.write_text(_render(root, "portal"))
    (ngx / "sites-enabled" / portal_file.name).symlink_to(portal_file)
    conf = _host_conf(root)
    assert "default_server" not in "".join(b for b in _servers(conf) if "443" in b)
    assert "IP 備援入口 https://192.0.2.10/：" in conf
    # IP 關閉：恢復拒絕交握
    _ip_host(root, access="0")
    conf = _host_conf(root)
    assert "ssl_reject_handshake on;" in conf and IPA not in conf


@pytest.mark.skipif(shutil.which("nginx") is None, reason="沒有 nginx")
@pytest.mark.parametrize("ip_on", [True, False])
def test_rendered_config_passes_nginx_t(root, tmp_path, ip_on):
    """入口、兩個專案與主機層一起產生後，真正的 nginx -t 接受（443 只有一個 default_server、map 與 cookie 規則語法正確）。"""
    _ip_setup(root)
    if not ip_on:
        _ip_host(root, access="0")
    tok = "a" * 32
    body = (f"make_self_signed >/dev/null; write_tls_snippet; ensure_ip_tls >/dev/null; "
            f"mkdir -p \"$NGINX_DIR/sites-available\" \"$NGINX_DIR/sites-enabled\"; "
            f"for i in portal cfxd te; do ( ALLOW_PORTAL=1; set_project $i; load_project_conf; PROXY_TOKEN={tok}; "
            f"render_project_nginx > \"$P_NGINX\"; ln -sfn \"$P_NGINX\" \"$P_NGINX_LINK\" ); done; swap_nginx 1 keep")
    run(root, body)
    enabled = root / "etc" / "nginx" / "sites-enabled"
    main = tmp_path / "nginx.conf"
    main.write_text(f"pid {tmp_path}/nginx.pid;\nerror_log {tmp_path}/error.log;\nevents {{}}\n"
                    f"http {{\n  access_log off;\n  include {enabled}/*;\n}}\n")
    p = subprocess.run(["nginx", "-t", "-p", str(tmp_path), "-c", str(main)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    allconf = "".join(f.read_text() for f in enabled.iterdir())
    assert allconf.count("default_server") == 2 + (0 if ip_on else 0)  # HTTP 與 HTTPS 各一個
    assert (IPA in allconf) == ip_on


def test_ip_env_sync_and_registry(root):
    _ip_setup(root)
    reg = root / "etc" / "rallydrs" / "portal" / "projects.d"
    reg.mkdir(parents=True)
    (reg / "cfxd.json").write_text(json.dumps({"code": "cfxd", "url": f"https://cfxd.{DOMAIN}"}))
    out = run(root, "for i in portal cfxd; do ip_env_sync $i; done; registry_set_ip cfxd").stdout.split()
    assert out == ["portal", "cfxd"]
    env = (root / "etc" / "rallydrs" / "cfxd" / "app.env").read_text()
    assert f"DR_IP_URL=https://{IPA}:11443\n" in env and f"DR_PORTAL_IP_URL=https://{IPA}\n" in env
    assert f"DR_IP_URL=https://{IPA}\n" in (root / "etc" / "rallydrs" / "portal" / "app.env").read_text()
    assert json.loads((reg / "cfxd.json").read_text())["ip_url"] == f"https://{IPA}:11443"
    assert run(root, "ip_env_sync cfxd").stdout.strip() == ""  # 沒有變更
    assert run(root, "instance_ip_problems cfxd; instance_ip_problems portal").stdout.strip() == ""
    _ip_host(root, access="0")
    probs = run(root, "instance_ip_problems cfxd").stdout
    assert "DR_IP_URL=https://192.0.2.10:11443，應為 （空白）" in probs
    run(root, "ip_env_sync cfxd; registry_set_ip cfxd")
    assert "ip_url" not in json.loads((reg / "cfxd.json").read_text())
    assert "DR_IP_URL=\n" in (root / "etc" / "rallydrs" / "cfxd" / "app.env").read_text()


def test_registry_json_ip_url(root):
    _ip_setup(root)
    out = json.loads(run(root, "registry_json cfxd '' CFXD ''").stdout)
    assert out["ip_url"] == f"https://{IPA}:11443" and out["url"] == f"https://cfxd.{DOMAIN}"
    _ip_host(root, access="0")
    assert "ip_url" not in json.loads(run(root, "registry_json cfxd '{\"ip_url\": \"x\"}' CFXD ''").stdout)


def test_ip_status_and_summary(root):
    _ip_setup(root)
    out = run(root, "local_addrs() { echo 192.0.2.10; }; fw_check() { FW_KIND=; FW_CLOSED=; }; ip_status_text").stdout
    assert "已開啟" in out and "IP 192.0.2.10（--ip 指定，這台主機的位址）" in out
    assert "平台入口 https://192.0.2.10/" in out and "專案 cfxd https://192.0.2.10:11443/" in out
    assert "專案 te https://192.0.2.10:12443/" in out and "剩 " in out
    _ip_host(root, access="0")
    assert "已關閉" in run(root, "ip_status_text").stdout
    p = subprocess.run(["bash", str(SCRIPT), "ip-access", "bogus"], capture_output=True, text=True,
                       env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "RALLYDRS_ROOT": str(root)})
    assert p.returncode != 0


def test_fw_check_ufw(root):
    _ip_setup(root)
    ufw = ('ufw() { cat <<EOF\nStatus: active\n\nTo                         Action      From\n'
           '--                         ------      ----\n22/tcp                     ALLOW       Anywhere\n'
           'Nginx Full                 ALLOW       Anywhere\n11000:11999/tcp            ALLOW       Anywhere\n'
           '12443/udp                  ALLOW       Anywhere\nEOF\n}; ')
    out = run(root, ufw + 'fw_check; echo "$FW_KIND|$FW_CLOSED|$(fw_fix_cmd)"').stdout.strip()
    assert out == "ufw|12443|sudo ufw allow 12443/tcp"
    out = run(root, 'ufw() { echo "Status: inactive"; }; nft() { :; }; fw_check; echo "[$FW_KIND|$FW_CLOSED]"').stdout
    assert out.strip() == "[|]"
    nft = ("ufw() { return 1; }; nft() { printf 'table inet filter {\\n chain input {\\n "
           "type filter hook input priority 0; policy drop;\\n tcp dport { 22, 443 } accept\\n }\\n}\\n'; }; ")
    out = run(root, nft + 'fw_check; echo "$FW_KIND|$FW_CLOSED|$(fw_fix_cmd)"').stdout.strip()
    assert out.startswith("nftables|11443 12443|sudo nft add rule inet filter input tcp dport 11443 accept；")


def test_help_lists_ip_and_no_legacy_host(root):
    p = subprocess.run(["bash", str(SCRIPT), "--help"], capture_output=True, text=True,
                       env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "RALLYDRS_ROOT": str(root)})
    for s in ("ip-access on", "--no-ip-access", "--ip <IPv4>", "--no-legacy-host"):
        assert s in p.stdout, s


def test_main_dispatches_ip_access(root):
    stub = 'cmd_ip_access() { echo "IP ARGS=$*"; }; '
    assert run(root, stub + "main ip-access on --ip 192.0.2.10").stdout.strip() == "IP ARGS=on --ip 192.0.2.10"
    assert run(root, stub + "main --ip 192.0.2.10 ip-access on").stdout.strip() == "IP ARGS=--ip 192.0.2.10 on"


@pytest.mark.parametrize("args", ["--ip 192.0.2.20", "status --ip 192.0.2.20", "off --ip 192.0.2.20",
                                  "--ip auto"])
def test_ip_access_ip_without_on_refused(root, args):
    """ip-access --ip 沒有 on：停止並說明（不會只顯示狀態，讓人以為 IP 已經改了）；host.conf 不變。"""
    _ip_host(root, addr="192.0.2.10")
    before = (root / "etc" / "rallydrs" / "host.conf").read_text()
    p = run(root, "need_root() { :; }; lock_host() { echo LOCKED; }; cmd_ip_access " + args, check=False)
    assert p.returncode != 0 and "--ip 只能和 on 一起使用" in p.stderr and "LOCKED" not in p.stdout
    assert (root / "etc" / "rallydrs" / "host.conf").read_text() == before
