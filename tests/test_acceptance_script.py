"""驗收腳本 scripts/acceptance.sh 的行為（以替身 curl / openssl / getent 執行，不連任何主機）。

替身 curl 依網址模擬 nginx 與應用程式的回應（專案沒有 cookie → 303 到入口 /go → 入口 303 到登入頁），並記下每一個請求，
用來確認：入口登入頁有限速（同一來源每分鐘 10 次、burst 20），驗收一次只讀少數幾次；被限速（429）時說明原因；
--no-legacy-host 的主機加上 --old-host 時確認舊名稱已經不轉址、不在自簽憑證上。
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "acceptance.sh"
DOMAIN = "drs.example.internal"
IP = "192.0.2.10"
OLD = "old-host.example.internal"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("openssl") is None,
                                reason="需要 bash 與 openssl")

FAKE_CURL = r'''#!/usr/bin/env python3
import os, re, sys
from urllib.parse import urlsplit
D, IP, PROJ = os.environ["FAKE_DOMAIN"], os.environ["FAKE_IP"], "cfxd"
PH = f"{PROJ}.{D}"
args = sys.argv[1:]
VAL = {"-A", "-o", "-D", "--max-time", "--resolve", "-w", "-H", "--connect-to", "-b", "--max-redirs", "--interface"}
opts, pos, i = {}, [], 0
while i < len(args):
    a = args[i]
    if a in VAL:
        opts.setdefault(a, []).append(args[i + 1]); i += 2
    elif a.startswith("-") and a != "-":
        opts.setdefault(a, []).append(True); i += 1
    else:
        pos.append(a); i += 1
url = pos[-1]
hdrs = opts.get("-H", [])
xhr = any(h.lower().startswith("x-requested-with") for h in hdrs)
bad_host = any(h.lower().startswith("host:") and h.split(":", 1)[1].strip().endswith(".invalid") for h in hdrs)
lim = os.environ.get("FAKE_429") == "1"

def answer(u):
    """(code, location, no_store, body)"""
    s = urlsplit(u); host, path, port = s.hostname, s.path or "/", s.port
    q = s.query
    bo = "1" if path.startswith("/admin") else "0"
    with open(os.environ["FAKE_LOG"], "a") as fh:
        fh.write(u + "\n")
    if bad_host:
        return "000", "", False, ""
    if host == PH:
        if s.scheme == "http":
            return "301", f"https://{PH}{path}", False, ""
        if xhr:
            return "401", "", True, ""
        return "303", f"https://{D}/go/{PROJ}?n=abc&bo={bo}", True, ""
    if host == D or host == IP and port in (None, 443, 80):
        base = f"https://{host}"
        if s.scheme == "http":
            return "301", f"{base}{path}", False, ""
        if path == f"/go/{PROJ}":
            return "303", base + ("/admin" if "bo=1" in q else "/login"), True, ""
        if path in ("/login", "/admin"):
            return ("429", "", False, "") if lim else ("200", "", True, "")
        if path == "/":
            return "302", base + "/login", True, ""
        return "404", "", False, ""
    if host == IP and port == 11443:
        if s.scheme == "http":
            return "307", f"https://{IP}:11443{path}", False, ""
        if path == "/healthz":
            return "200", "", True, '{"cookies": ["__Host-rallydrs_cfxd_seen"]}'
        if xhr:
            return "401", "", True, ""
        return "303", f"https://{IP}/go/{PROJ}?n=abc&bo={bo}", True, ""
    if host.endswith("." + D):  # 未知子網域
        return "303", f"https://{D}" + ("/admin" if path.startswith("/admin") else "/login"), False, ""
    if host == os.environ.get("FAKE_OLD", "-"):
        if os.environ.get("FAKE_OLD301") == "1":
            return "301", f"https://{PH}{path}", False, ""
        return "000", "", False, ""
    return "000", "", False, ""

code, loc, ns, body = answer(url)
eff, hops = url, 0
if "-L" in opts:
    while code in ("301", "302", "303", "307", "308") and hops < 8:
        eff = loc; hops += 1
        code, loc, ns, body = answer(eff)
if "-D" in opts:
    with open(opts["-D"][0], "w") as fh:
        fh.write(f"HTTP/1.1 {code}\r\n" + ("Cache-Control: no-store\r\n" if ns else "") + "\r\n")
if "-w" in opts:
    w = opts["-w"][0].replace("%{http_code}", code).replace("%{redirect_url}", loc).replace("%{url_effective}", eff)
    sys.stdout.write(w.replace("\\n", "\n"))
elif "-o" not in opts:
    sys.stdout.write(body)
sys.exit(0 if code != "000" else 52)
'''

FAKE_OPENSSL = """#!/usr/bin/env bash
if [[ "$1" == s_client ]]; then
  [[ -n "${FAKE_CERT:-}" ]] && cat "$FAKE_CERT"
  exit 0
fi
exec "$REAL_OPENSSL" "$@"
"""

FAKE_GETENT = """#!/usr/bin/env bash
[[ "$1" == passwd ]] && exit 2
case "$2" in zz-*) exit 2 ;; esac
echo "$FAKE_IP STREAM $2"
"""


@pytest.fixture
def env(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, text in (("curl", FAKE_CURL), ("openssl", FAKE_OPENSSL), ("getent", FAKE_GETENT)):
        (bindir / name).write_text(text, encoding="utf-8")
        (bindir / name).chmod(0o755)
    etc = tmp_path / "etc" / "rallydrs"
    (etc / "cfxd").mkdir(parents=True)
    (etc / "host.conf").write_text(f"DOMAIN={DOMAIN}\nTLS=self-signed\nIP_ACCESS=1\nIP_ADDR={IP}\n", encoding="utf-8")
    (etc / "cfxd" / "install.conf").write_text("PORT=8101\nLEGACY_HOSTS=''\nIP_PORT=11443\n", encoding="utf-8")
    log = tmp_path / "requests.log"
    e = {"PATH": f"{bindir}:{os.environ.get('PATH', '/usr/bin:/bin')}", "LC_ALL": "C.UTF-8", "HOME": str(tmp_path),
         "RALLYDRS_ROOT": str(tmp_path), "FAKE_DOMAIN": DOMAIN, "FAKE_IP": IP, "FAKE_LOG": str(log),
         "REAL_OPENSSL": shutil.which("openssl")}
    return {"env": e, "tmp": tmp_path, "log": log, "etc": etc}


def run_accept(ctx, *args, **extra):
    e = dict(ctx["env"], **extra)
    ctx["log"].write_text("")
    p = subprocess.run(["bash", str(SCRIPT), "--no-doctor", *args], env=e, capture_output=True, text=True,
                       timeout=120, stdin=subprocess.DEVNULL)
    return p, ctx["log"].read_text().splitlines()


def make_cert(tmp, names, name="c.pem"):
    key, cert = tmp / (name + ".key"), tmp / name
    san = ",".join(f"DNS:{n}" for n in names)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "90", "-subj", f"/CN={names[0]}",
                    "-addext", f"subjectAltName={san}", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    return cert


def test_acceptance_reads_the_portal_login_page_only_a_few_times(env):
    """入口登入頁限速（每分鐘 10 次、burst 20）：驗收一次只讀網域與 IP 的 /login、/admin 各一次，
    專案網址的轉址只確認到入口 /go 再轉到登入頁為止（之前每個網址都跟到登入頁，一次約 19 次，連續執行就 429）。"""
    cert = make_cert(env["tmp"], [DOMAIN, f"*.{DOMAIN}"])
    p, reqs = run_accept(env, "--resolve", IP, FAKE_CERT=str(cert))
    out = p.stdout
    login_hits = [u for u in reqs if u in (f"https://{DOMAIN}/login", f"https://{DOMAIN}/admin",
                                           f"https://{IP}/login", f"https://{IP}/admin")]
    assert len(login_hits) <= 4, login_hits
    for path in ("/", "/login", "/admin", "/admin/settings/", "/reports/1", "/static/style.css", "/nosuch"):
        want = "/admin" if path.startswith("/admin") else "/login"
        assert f"✔ GET {path} → 303 https://{DOMAIN}/go/cfxd?…" in out and f"入口 303 https://{DOMAIN}{want}" in out
        assert f"✔ GET https://{IP}:11443{path} → 303 https://{IP}/go/cfxd?" in out
    assert f"入口 303 https://{IP}/admin" in out
    assert "✘ GET" not in out
    assert "429" not in out


def test_acceptance_explains_rate_limit(env):
    """被 nginx 限速（429）時，結果說明是限速、等一下再執行，不是設定錯誤。"""
    p, _ = run_accept(env, "--resolve", IP, FAKE_429="1")
    assert p.returncode == 1
    assert "有請求被 nginx 限速（HTTP 429）" in p.stdout and "等 2 分鐘後再執行" in p.stdout
    p, _ = run_accept(env, "--resolve", IP)
    assert "限速" not in p.stdout


def test_acceptance_no_legacy_host_verifies_old_name_is_gone(env):
    """--no-legacy-host 的主機：加 --old-host 時確認舊名稱已經不轉到新網址、自簽憑證上也沒有。"""
    (env["etc"] / "cfxd" / "install.conf").write_text("PORT=8101\nLEGACY_HOSTS=''\nNO_LEGACY_HOST=1\nIP_PORT=11443\n",
                                                     encoding="utf-8")
    clean = make_cert(env["tmp"], [DOMAIN, f"*.{DOMAIN}"], "clean.pem")
    stale = make_cert(env["tmp"], [DOMAIN, f"*.{DOMAIN}", OLD], "stale.pem")
    # 沒有 --old-host：只說明怎麼確認
    p, _ = run_accept(env, "--resolve", IP, FAKE_CERT=str(clean))
    assert "依設定不保留舊網址" in p.stdout and "加 --old-host <舊網址>" in p.stdout
    # 舊名稱不回應、憑證上沒有 → 通過（之前會要求舊名稱 301，變成失敗）
    p, reqs = run_accept(env, "--resolve", IP, "--old-host", OLD, FAKE_CERT=str(clean), FAKE_OLD=OLD)
    assert f"✔ https://{OLD}/reports/1 → 直接斷線（000）" in p.stdout
    assert f"✔ 憑證上沒有舊網址 {OLD}" in p.stdout
    assert f"https://{OLD}/reports/1" in reqs and "應為 301" not in p.stdout
    # 舊名稱仍 301、自簽憑證仍有舊名稱 → 失敗，並指出修正方式
    p, _ = run_accept(env, "--resolve", IP, "--old-host", OLD, FAKE_CERT=str(stale), FAKE_OLD=OLD, FAKE_OLD301="1")
    assert p.returncode == 1
    assert "仍轉到新網址，但設定為不保留舊網址" in p.stdout
    assert f"自簽憑證仍包含不再使用的舊網址 {OLD}：sudo rallydrs --project cfxd install" in p.stdout
    # 公司 CA 憑證：只提醒
    (env["etc"] / "host.conf").write_text(f"DOMAIN={DOMAIN}\nTLS=custom\nIP_ACCESS=1\nIP_ADDR={IP}\n", encoding="utf-8")
    p, _ = run_accept(env, "--resolve", IP, "--old-host", OLD, FAKE_CERT=str(stale), FAKE_OLD=OLD)
    assert f"公司 CA 憑證仍包含不再使用的舊網址 {OLD}" in p.stdout and "自簽憑證仍包含" not in p.stdout


def test_acceptance_syntax_and_shellcheck():
    subprocess.run(["bash", "-n", str(SCRIPT)], check=True)
    if shutil.which("shellcheck"):
        p = subprocess.run(["shellcheck", "-S", "warning", str(SCRIPT)], capture_output=True, text=True,
                           env={**os.environ, "LC_ALL": "C.UTF-8"})
        assert p.returncode == 0, p.stdout + p.stderr

