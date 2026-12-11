"""進入票 v1（app/portal/tickets.py）：簽發、驗證順序、欄位、時間、角色規則與金鑰檔。

專案端 /portal/enter 的流程（state、一次性、工作階段）在 test_portal_project.py。
"""

import base64
import json
import os
import time

import pytest

from conftest import PORTAL_TEST_IID, PORTAL_TEST_URL, ticket_claims

NOW = 1_800_000_000


@pytest.fixture
def tk():
    from app.portal import tickets

    tickets.clear_cache()
    yield tickets
    tickets.clear_cache()


def _verify(tk, token, keys, project="t1", now=NOW, **kw):
    expect = dict(iss=PORTAL_TEST_URL, aud=project, iid=PORTAL_TEST_IID)
    expect.update(kw)
    return tk.verify(token, keys, now, **expect)


def _code(tk, token, keys, **kw):
    with pytest.raises(tk.TicketError) as e:
        _verify(tk, token, keys, **kw)
    return e.value.code


def _pub(portal_keys, p="t1"):
    from app.portal import tickets

    return tickets.load_pubkeys(portal_keys[p].pub_file)


def _resign(tk, key, kid, payload_bytes):
    """以正確的金鑰簽一個任意的 payload（測試「簽章正確但內容不正確」）。"""
    payload = tk.b64url(payload_bytes)
    sig = key.sign(tk.SIGNING_TAG + kid.encode() + b"." + payload.encode())
    return f"RDT1.{kid}.{payload}.{tk.b64url(sig)}"


def test_valid_ticket_roundtrip(tk, portal_keys, mint_ticket):
    token = mint_ticket("t1", now=NOW)
    assert token.startswith("RDT1." + portal_keys["t1"].kid + ".") and len(token) < 1024
    claims = _verify(tk, token, _pub(portal_keys))
    assert claims["aud"] == "t1" and claims["usr"] == "wang.xiaoming" and claims["name"] == "王小明"
    assert set(claims) == set(tk.CLAIMS)
    # payload 是鍵排序的精簡 JSON
    body = tk.unb64url(token.split(".")[2]).decode()
    assert body == json.dumps(json.loads(body), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def test_tampered_payload_and_signature(tk, portal_keys, mint_ticket):
    keys = _pub(portal_keys)
    token = mint_ticket("t1", now=NOW)
    pre, kid, payload, sig = token.split(".")
    claims = json.loads(tk.unb64url(payload))
    claims["role"] = "second_line"
    forged = ".".join([pre, kid, tk.b64url(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode()), sig])
    assert _code(tk, forged, keys) == "sig"
    bad_sig = tk.unb64url(sig)
    bad_sig = bytes([bad_sig[0] ^ 1]) + bad_sig[1:]
    assert _code(tk, ".".join([pre, kid, payload, tk.b64url(bad_sig)]), keys) == "sig"
    assert _code(tk, ".".join([pre, kid, payload, tk.b64url(b"short")]), keys) == "sig"


def test_kid_rules(tk, portal_keys, mint_ticket):
    # 另一個專案的金鑰簽的票（kid 不在 t1 的公鑰檔中）
    token = mint_ticket("t1", key=portal_keys["t2"], now=NOW)
    assert _code(tk, token, _pub(portal_keys)) == "kid"
    # 換金鑰：兩行公鑰並存，新舊金鑰簽的票都有效
    old = portal_keys["t1"]
    old_token = mint_ticket("t1", now=NOW)
    new = portal_keys.rotate("t1")
    assert new.kid != old.kid
    keys = tk.load_pubkeys(new.pub_file)  # 檔案變更後重新讀取（不必重新啟動）
    assert set(keys) == {old.kid, new.kid}
    assert _verify(tk, old_token, keys)["aud"] == "t1"
    assert _verify(tk, mint_ticket("t1", now=NOW), keys)["aud"] == "t1"
    # 自己隨便產生一組金鑰、kid 偽稱是 t1 的：簽章不符
    fake, _ = tk.generate()
    assert _code(tk, mint_ticket("t1", key=(new.kid, fake), now=NOW), keys) == "sig"


@pytest.mark.parametrize("mangle", [
    lambda t: t.replace("RDT1.", "RDT2.", 1),
    lambda t: t + ".x",
    lambda t: ".".join(t.split(".")[:3]),
    lambda t: t.replace(t.split(".")[1], t.split(".")[1].upper(), 1),
    lambda t: t[:-2] + "+/",  # 不是 base64url
    lambda t: t + "=",  # 有補位
    lambda t: t + "AAA",  # 長度不可能是 base64
    lambda t: t + "é",
    lambda t: "",
    lambda t: t + "A" * 4096,
])
def test_format_errors(tk, portal_keys, mint_ticket, mangle):
    token = mangle(mint_ticket("t1", now=NOW))
    assert _code(tk, token, _pub(portal_keys)) == "format"


def test_not_a_string(tk, portal_keys):
    assert _code(tk, None, _pub(portal_keys)) == "format"
    assert _code(tk, b"RDT1", _pub(portal_keys)) == "format"


def test_signature_checked_before_parsing(tk, portal_keys):
    """簽章正確但不是 JSON → claims；同樣內容但簽章錯 → sig（解析之前就拒絕）。"""
    k = portal_keys["t1"]
    keys = _pub(portal_keys)
    good = _resign(tk, k.private, k.kid, b"{not json")
    assert _code(tk, good, keys) == "claims"
    pre, kid, payload, sig = good.split(".")
    other, _ = tk.generate()
    forged = _resign(tk, other, kid, b"{not json")
    assert _code(tk, forged, keys) == "sig"
    for raw in (b"[]", b'"x"', b"\xff\xfe", b'{"a":1,"a":2}', b"1e999", b"NaN"):
        assert _code(tk, _resign(tk, k.private, k.kid, raw), keys) == "claims", raw


def test_claim_set_and_types(tk, portal_keys, mint_ticket):
    keys = _pub(portal_keys)
    assert _code(tk, mint_ticket("t1", now=NOW, extra="x"), keys) == "claims"  # 不認得的欄位
    for name in ("jti", "nonce", "psid", "grace"):
        assert _code(tk, mint_ticket("t1", now=NOW, **{name: mint_ticket.DROP}), keys) == "claims", name
    bad = {
        "sub": True, "sa": 1, "bo": "false", "gver": -1, "iat": float(NOW), "usr": "", "name": "x" * 257,
        "email": None, "amr": "kerberos", "jti": "short", "nonce": "x" * 42, "psid": "a b", "grace": 1801,
        "idle": "7200", "abs": 2 ** 60, "role": "",
    }
    for name, value in bad.items():
        assert _code(tk, mint_ticket("t1", now=NOW, **{name: value}), keys) == "claims", name


def test_audience_and_issuer(tk, portal_keys, mint_ticket):
    keys = _pub(portal_keys)
    assert _code(tk, mint_ticket("t1", now=NOW, typ="logout"), keys) == "typ"
    assert _code(tk, mint_ticket("t1", now=NOW, iss="https://evil.test"), keys) == "iss"
    assert _code(tk, mint_ticket("t1", now=NOW, iid="other-install"), keys) == "iid"
    # t2 的票（以 t1 的金鑰簽，模擬入口簽錯）在 t1 被拒；t2 的金鑰簽的 t2 票在 t1 也被拒
    assert _code(tk, mint_ticket("t1", now=NOW, aud="t2"), keys) == "aud"
    assert _code(tk, mint_ticket("t2", now=NOW), keys) == "kid"
    # 預期值空白時一律拒絕
    token = mint_ticket("t1", now=NOW)
    assert _code(tk, token, keys, iss="") == "iss"
    assert _code(tk, token, keys, aud="") == "aud"
    assert _code(tk, token, keys, iid="") == "iid"


def test_time_rules(tk, portal_keys, mint_ticket):
    keys = _pub(portal_keys)
    ok = dict(now=NOW)
    assert _verify(tk, mint_ticket("t1", **ok), keys, now=NOW + 35)  # exp = iat + 30，容許 5 秒
    assert _code(tk, mint_ticket("t1", **ok), keys, now=NOW + 36) == "exp"  # 過期
    assert _verify(tk, mint_ticket("t1", **ok), keys, now=NOW - 5)
    assert _code(tk, mint_ticket("t1", **ok), keys, now=NOW - 6) == "exp"  # iat 在未來
    assert _verify(tk, mint_ticket("t1", now=NOW, exp=NOW + 60), keys)
    assert _code(tk, mint_ticket("t1", now=NOW, exp=NOW + 61), keys) == "exp"  # 有效期 61 秒（不論簽了多久）
    assert _code(tk, mint_ticket("t1", now=NOW, exp=NOW), keys) == "exp"
    assert _code(tk, mint_ticket("t1", now=NOW, exp=NOW - 1), keys) == "exp"


def test_nonce_binding(tk, portal_keys, mint_ticket):
    claims = _verify(tk, mint_ticket("t1", now=NOW, state="state-A"), _pub(portal_keys))
    tk.check_nonce(claims, "state-A")
    with pytest.raises(tk.TicketError) as e:
        tk.check_nonce(claims, "state-B")
    assert e.value.code == "nonce"
    for missing in (None, ""):
        with pytest.raises(tk.TicketError) as e:
            tk.check_nonce(claims, missing)
        assert e.value.code == "state"
    assert len(tk.nonce_for("x")) == 43 and len(tk.new_jti()) == 22 and tk.new_state() != tk.new_state()


@pytest.mark.parametrize("over,code,sa", [
    (dict(role="first_line"), None, False),
    (dict(role="second_line", sa=True), None, True),
    (dict(role="file_manager", sa=True, bo=True), None, True),
    (dict(role="first_line", sa=True), None, False),  # first_line 的 sa 不生效（與 set_role 相同）
    (dict(role="viewer"), None, False),
    (dict(role="admin", amr="local", bo=True), None, False),  # 平台緊急帳號
    (dict(role="guest"), "role", None),
    (dict(role="admin", amr="ad"), "role", None),
    (dict(role="member"), "role", None),
    (dict(role="superuser"), "role", None),
    (dict(role="first_line", bo=True), "bo", None),
    (dict(role="first_line", sa=True, bo=True), "bo", None),  # 不生效的 sa 不能讓一線使用者進後台
    (dict(role="viewer", bo=True), "bo", None),
    (dict(role="second_line", bo=True), None, False),
])
def test_role_rules(tk, over, code, sa):
    claims = ticket_claims("t1", now=NOW, **over)
    if code is None:
        assert tk.check_roles(claims) is sa
    else:
        with pytest.raises(tk.TicketError) as e:
            tk.check_roles(claims)
        assert e.value.code == code


def test_sign_limits(tk, portal_keys):
    k = portal_keys["t1"]
    with pytest.raises(ValueError):
        tk.sign(k.private, "NOTAKID", ticket_claims("t1"))
    with pytest.raises(ValueError):
        tk.sign(k.private, k.kid, ticket_claims("t1", name="x" * 4000))


# ---------------------------------------------------------------- 金鑰檔


def test_pubkey_file_errors(tk, tmp_path, portal_keys):
    p = tmp_path / "portal.pub"
    good = portal_keys["t1"].pub_file
    line = open(good).read().strip()
    other = open(portal_keys["t2"].pub_file).read().strip()
    cases = {
        "": "是空的",
        "\n".join([line, other, tk.public_line(tk.generate()[0].public_key())]): "最多 2 行",
        line.replace("\t", ":"): "格式不正確",
        line.split("\t")[0] + "\t" + "AAAA": "不是 Ed25519 公鑰",
        other.split("\t")[0] + "\t" + line.split("\t")[1]: "kid 與公鑰不符",
        line + "\n" + line: "重複",
    }
    for text, msg in cases.items():
        p.write_text(text)
        tk.clear_cache()
        with pytest.raises(tk.KeyFileError) as e:
            tk.load_pubkeys(str(p))
        assert msg in str(e.value), (text, e.value)
    with pytest.raises(tk.KeyFileError, match="找不到"):
        tk.load_pubkeys(str(tmp_path / "missing.pub"))
    with pytest.raises(tk.KeyFileError, match="沒有設定"):
        tk.load_pubkeys("")
    p.write_text("\n" + line + "\n\n")  # 空行忽略
    assert list(tk.load_pubkeys(str(p))) == [portal_keys["t1"].kid]


def test_pubkey_cache_reloads_on_change(tk, portal_keys):
    path = portal_keys["t1"].pub_file
    first = tk.load_pubkeys(path)
    assert tk.load_pubkeys(path) == first
    new = portal_keys.rotate("t1", keep_old=False)
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert list(tk.load_pubkeys(path)) == [new.kid]


def test_private_key_loader(tk, portal_keys, tmp_path):
    keys_dir = str(portal_keys.keys_dir)
    kid, key = tk.load_private(keys_dir, "t1")
    assert kid == portal_keys["t1"].kid and tk.kid_of(key.public_key()) == kid
    # 入口用私鑰簽的票，專案用公鑰驗證
    token = tk.sign(key, kid, ticket_claims("t1", now=NOW))
    assert _verify(tk, token, _pub(portal_keys))["aud"] == "t1"
    for bad in ("../t1", "T1", "", None, "t1/x"):
        with pytest.raises(tk.KeyFileError):
            tk.load_private(keys_dir, bad)
    with pytest.raises(tk.KeyFileError, match="沒有金鑰"):
        tk.load_private(keys_dir, "t3")
    with pytest.raises(tk.KeyFileError, match="沒有設定"):
        tk.load_private("", "t1")
    pdir = portal_keys.keys_dir / "t1"
    (pdir / "active").write_text("not-a-kid\n")
    with pytest.raises(tk.KeyFileError, match="不是 kid"):
        tk.load_private(keys_dir, "t1")
    (pdir / "active").write_text("0123456789abcdef\n")
    with pytest.raises(tk.KeyFileError, match="找不到"):
        tk.load_private(keys_dir, "t1")
    (pdir / "0123456789abcdef.key").write_bytes(tk.private_pem(key))  # kid 與私鑰不符
    with pytest.raises(tk.KeyFileError, match="不符"):
        tk.load_private(keys_dir, "t1")
    (pdir / "0123456789abcdef.key").write_text("garbage")
    with pytest.raises(tk.KeyFileError, match="PEM"):
        tk.load_private(keys_dir, "t1")


def test_public_line_format(tk):
    key, kid = tk.generate()
    line = tk.public_line(key.public_key())
    k, b64 = line.split("\t")
    assert k == kid and len(base64.b64decode(b64)) == 32 and "\n" not in line


def test_verify_uses_current_time_by_default(tk, portal_keys, mint_ticket):
    token = mint_ticket("t1")  # now = 現在
    keys = _pub(portal_keys)
    assert tk.verify(token, keys, iss=PORTAL_TEST_URL, aud="t1", iid=PORTAL_TEST_IID)["aud"] == "t1"
    old = mint_ticket("t1", now=int(time.time()) - 120)
    with pytest.raises(tk.TicketError):
        tk.verify(old, keys, iss=PORTAL_TEST_URL, aud="t1", iid=PORTAL_TEST_IID)


# ---------------------------------------------------------------- 專案端 /portal/enter（AUTH_MODE=portal）


def _enter(b, token):
    return b.c.post("/portal/enter", data={"t": token}, headers={"Origin": PORTAL_TEST_URL})


def _rejects(app):
    from app.models import AuditLog

    with app.app_context():
        return [a.target.split(" ")[0] for a in AuditLog.query.filter_by(action="portal_reject").order_by(AuditLog.id)]


def _no_session(app):
    from app.models import UserSession

    with app.app_context():
        return UserSession.query.count() == 0


def _assert_rejected(app, r, code, bo=False):
    """登入票不通過：回入口的登入頁並帶 m=fail（入口顯示提示後換成乾淨網址），不再顯示 400 說明頁。"""
    assert r.status_code == 303, r.status_code
    assert r.headers["Location"] == f"{PORTAL_TEST_URL}/{'admin' if bo else 'login'}?m=fail"
    assert _rejects(app)[-1] == code
    assert _no_session(app)


@pytest.mark.parametrize("case,code", [
    ("tampered_sig", "sig"),
    ("tampered_payload", "sig"),
    ("other_project_key", "kid"),
    ("other_project_aud", "aud"),
    ("expired", "exp"),
    ("lifetime", "exp"),
    ("iss", "iss"),
    ("iid", "iid"),
    ("typ", "typ"),
    ("garbage", "format"),
    ("guest", "role"),
    ("admin_ad", "role"),
    ("bo_first_line", "bo"),
])
def test_enter_rejects(project_portal_app, portal_browser, portal_keys, mint_ticket, case, code):
    b = portal_browser()
    state, _ = b.start(bo=case == "bo_first_line")
    now = int(time.time())
    over = {
        "expired": dict(iat=now - 100, exp=now - 40),
        "lifetime": dict(iat=now, exp=now + 61),
        "iss": dict(iss="https://evil.test"),
        "iid": dict(iid="another-install"),
        "typ": dict(typ="login"),
        "guest": dict(role="guest"),
        "admin_ad": dict(role="admin", amr="ad"),
        "bo_first_line": dict(role="first_line", bo=True),
    }.get(case, {})
    if case == "other_project_key":
        token = mint_ticket("t1", key=portal_keys["t2"], state=state)
    elif case == "other_project_aud":
        token = mint_ticket("t2", key=portal_keys["t1"], state=state)
    elif case == "garbage":
        token = "RDT1.nothing"
    else:
        token = mint_ticket("t1", state=state, **over)
    if case == "tampered_sig":
        i = len(token) - 10  # 簽章中間的一個字元（最後一個字元含補位位元，改了會變成格式錯誤）
        token = token[:i] + ("A" if token[i] != "A" else "B") + token[i + 1:]
    elif case == "tampered_payload":
        parts = token.split(".")
        body = json.loads(base64.urlsafe_b64decode(parts[2] + "=" * (-len(parts[2]) % 4)))
        body["role"] = "file_manager"
        parts[2] = base64.urlsafe_b64encode(json.dumps(body, sort_keys=True, separators=(",", ":"),
                                                       ensure_ascii=False).encode()).rstrip(b"=").decode()
        token = ".".join(parts)
    _assert_rejected(project_portal_app, _enter(b, token), code, bo=case == "bo_first_line")


def test_enter_replay(project_portal_app, portal_browser, mint_ticket):
    b = portal_browser()
    state, _ = b.start()
    token = mint_ticket("t1", state=state)
    assert _enter(b, token).status_code == 303
    # 同一個瀏覽器再開始一次（新的 state），但送舊票：state 不符
    b2 = portal_browser()
    with b2.c.session_transaction() as s:
        s["portal_state"] = {"s": state, "next": None, "bo": False, "at": int(time.time())}
    r = _enter(b2, token)
    assert r.status_code == 303 and r.headers["Location"].endswith("?m=fail")
    assert _rejects(project_portal_app)[-1] == "replay"


def test_enter_wrong_browser_and_missing_state(project_portal_app, portal_browser, mint_ticket):
    a, other = portal_browser(), portal_browser()
    state_a, _ = a.start()
    other.start()  # 另一個瀏覽器有自己的 state
    r = _enter(other, mint_ticket("t1", state=state_a))  # 攻擊者把 A 的票送進自己的瀏覽器
    _assert_rejected(project_portal_app, r, "nonce")
    fresh = portal_browser()  # 沒有走 /portal/start
    _assert_rejected(project_portal_app, _enter(fresh, mint_ticket("t1", state=state_a)), "state")
    # state 只能用一次：A 的第一次失敗後，第二次也沒有 state
    a2 = portal_browser()
    s2, _ = a2.start()
    _enter(a2, "RDT1.bad")
    r = _enter(a2, mint_ticket("t1", state=s2))
    assert r.status_code == 303 and r.headers["Location"].endswith("?m=fail") and _no_session(project_portal_app)
    assert _rejects(project_portal_app) == ["nonce", "state", "format"]  # 同一來源、同一原因每分鐘只記一筆


def test_enter_state_too_old(project_portal_app, portal_browser, mint_ticket):
    b = portal_browser()
    state, _ = b.start()
    with b.c.session_transaction() as s:
        st = s["portal_state"]
        st["at"] -= 601
        s["portal_state"] = st
    _assert_rejected(project_portal_app, _enter(b, mint_ticket("t1", state=state)), "state")


def test_enter_reject_audit_rate_limited(project_portal_app, portal_browser):
    for _ in range(3):
        b = portal_browser()
        b.start()
        assert _enter(b, "RDT1.x.y.z").status_code == 303
    assert _rejects(project_portal_app) == ["format"]


def test_enter_sa_on_first_line_ignored(project_portal_app, portal_browser):
    from app.models import User

    b = portal_browser()
    assert b.enter(role="first_line", sa=True).status_code == 303
    with project_portal_app.app_context():
        u = User.query.filter_by(username="wang.xiaoming").one()
        assert u.role == "first_line" and not u.sys_admin and not u.is_admin


def test_enter_admin_local_and_rotated_key(project_portal_app, portal_browser, portal_keys, mint_ticket):
    from app.models import User

    b = portal_browser()
    r = b.enter(role="admin", amr="local", bo=True, usr="sysops", sub=50)
    assert r.status_code == 303 and r.headers["Location"] == "/admin/settings/"
    with project_portal_app.app_context():
        assert User.query.filter_by(username="sysops").one().is_admin
    # 換金鑰：portal.pub 新舊兩行並存，不必重新啟動
    old = portal_keys["t1"]
    portal_keys.rotate("t1")
    for key in (old, portal_keys["t1"]):
        b = portal_browser()
        state, _ = b.start()
        assert _enter(b, mint_ticket("t1", key=key, state=state)).status_code == 303


@pytest.mark.parametrize("bad", ["//evil.example/x", "/\\evil.example", "https://evil.example/", "/%0d%0aevil"])
def test_enter_open_redirect(project_portal_app, portal_browser, bad):
    """就算 state 裡的 next 被竄改成外部網址，進入後也只會到站內路徑。"""
    b = portal_browser()
    state, _ = b.start()
    with b.c.session_transaction() as sess:
        st = sess["portal_state"]
        st["next"] = bad
        sess["portal_state"] = st
    r = b.enter(state=state)
    assert r.status_code == 303
    loc = r.headers["Location"]
    assert loc.startswith("/") and not loc.startswith("//") and "evil" not in loc.split("%")[0].replace("/%0d", "")
