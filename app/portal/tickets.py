"""進入票（ticket protocol v1）：平台入口簽發、專案驗證的一次性登入票。

格式：RDT1.<kid>.<payload>.<sig>
- kid：公鑰 SHA-256（原始 32 位元組）的前 16 個小寫十六進位字元
- payload：UTF-8 精簡 JSON（鍵排序）的 base64url（無補位）
- sig：Ed25519 簽章（base64url），簽署內容是 b"rallydrs-ticket\\x00v1\\x00" + kid + b"." + payload
整張票最長 4096 位元組。每個專案一組金鑰：入口持有私鑰（/etc/rallydrs/portal/keys/<p>/<kid>.key），
專案只持有公鑰（/etc/rallydrs/<p>/portal.pub，最多 2 行，換金鑰時新舊並存），所以被入侵的專案無法簽發任何票。

驗證順序（verify），每一步失敗都拒絕：格式 → kid → 簽章（解析 JSON 之前）→ 欄位與型別 → typ / iss / aud / iid
→ 時間（驗證端自己限制有效期 ≤ 60 秒，前後容許 5 秒誤差）。瀏覽器綁定（check_nonce）、角色規則（check_roles）
與一次性（entry_ticket）由專案的 /portal/enter 接著檢查。
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

PREFIX = "RDT1"
SIGNING_TAG = b"rallydrs-ticket\x00v1\x00"
MAX_LEN = 4096
LEEWAY = 5  # 秒：主機時間誤差
MAX_LIFETIME = 60  # 秒：不論簽了多久，驗證端只接受 exp - iat ≤ 60
MAX_PUB_LINES = 2  # 換金鑰時新舊公鑰並存
MAX_KEY_FILE = 8192
INT_MAX = 2 ** 53

KID_RE = re.compile(r"^[0-9a-f]{16}$")
B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")
JTI_RE = re.compile(r"^[A-Za-z0-9_-]{22,43}$")
NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
PSID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
CODE_RE = re.compile(r"^[a-z][a-z0-9]{1,15}$")

# 全部必填；多一個、少一個都拒絕。bool 不能當 int（反之亦然）
CLAIMS = {
    "typ": str, "iss": str, "aud": str, "iid": str, "iat": int, "exp": int, "jti": str, "nonce": str,
    "sub": int, "usr": str, "name": str, "email": str, "amr": str, "role": str, "sa": bool, "bo": bool,
    "gver": int, "psid": str, "idle": int, "abs": int, "grace": int,
}
AMR = ("ad", "local")
MAX_GRACE = 1800

# 進入通行證（typ=start，入口卡片與 Teams 連結 → 專案 GET /portal/enter?g=）：只帶身分種類與要去的頁面，
# 不帶任何身分資料；入口簽 60 秒，專案最多接受 120 秒，一次性（專案 entry_ticket 以 "s:" + jti 記錄）
START_CLAIMS = {"typ": str, "iss": str, "aud": str, "iid": str, "iat": int, "exp": int, "jti": str, "bo": bool,
                "next": str}
START_LIFETIME = 60
START_MAX_LIFETIME = 120
MAX_NEXT = 512
SCHEMAS = {"enter": CLAIMS, "start": START_CLAIMS}
LIFETIMES = {"enter": MAX_LIFETIME, "start": START_MAX_LIFETIME}

# 拒絕原因代碼（稽核 portal_reject 與記錄用）
CODES = ("format", "kid", "sig", "claims", "typ", "iss", "aud", "iid", "exp", "state", "nonce", "role", "bo",
         "replay")


class TicketError(Exception):
    """票無效；code 是拒絕原因代碼（CODES）。訊息不含票的內容。"""

    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


class KeyFileError(Exception):
    """金鑰檔不存在、讀不到或格式不正確（訊息為中文，可直接顯示給主機管理員）。"""


# ---------------------------------------------------------------- 編碼


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64url(text):
    """嚴格的 base64url（無補位）解碼：只接受標準字元與標準寫法（重新編碼必須相同），否則 ValueError。"""
    if not isinstance(text, str) or not B64URL_RE.match(text) or len(text) % 4 == 1:
        raise ValueError("base64url")
    data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if b64url(data) != text:
        raise ValueError("base64url")
    return data


def raw_public(public_key):
    return public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def kid_of(public_key):
    """金鑰代號：原始公鑰 SHA-256 的前 16 個小寫十六進位字元。"""
    return hashlib.sha256(raw_public(public_key)).hexdigest()[:16]


def public_line(public_key):
    """portal.pub 的一行：<kid>\\t<base64 原始 32 位元組>（不含換行）。"""
    return f"{kid_of(public_key)}\t{base64.b64encode(raw_public(public_key)).decode('ascii')}"


def private_pem(private_key):
    return private_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption())


def generate():
    """新的金鑰組：(私鑰, kid)。正式環境由主機以 openssl genpkey -algorithm ed25519 產生，這裡給測試與工具用。"""
    key = Ed25519PrivateKey.generate()
    return key, kid_of(key.public_key())


def new_jti():
    return b64url(secrets.token_bytes(16))  # 128 位元，22 字元


def start_claims(iss, aud, iid, bo, nxt="", now=None):
    """進入通行證的 claims（入口 /go/<專案> 沒有 nonce 時簽發）。"""
    now = int(time.time()) if now is None else int(now)
    return {"typ": "start", "iss": iss, "aud": aud, "iid": iid, "iat": now, "exp": now + START_LIFETIME,
            "jti": new_jti(), "bo": bool(bo), "next": nxt or ""}


def new_state():
    """專案 /portal/start 存在瀏覽器工作階段中的隨機值；票上只有它的雜湊（nonce）。"""
    return secrets.token_urlsafe(32)


def nonce_for(state):
    """nonce = base64url(SHA-256(state))，43 字元。"""
    return b64url(hashlib.sha256(state.encode("utf-8")).digest())


def _signing_input(kid, payload):
    return SIGNING_TAG + kid.encode("ascii") + b"." + payload.encode("ascii")


# ---------------------------------------------------------------- 簽發與驗證


def sign(private_key, kid, claims):
    """簽發一張票（不檢查 claims 內容：由呼叫端組出完整、正確的欄位）。"""
    if not isinstance(kid, str) or not KID_RE.match(kid):
        raise ValueError("kid 格式不正確")
    body = json.dumps(claims, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload = b64url(body)
    sig = private_key.sign(_signing_input(kid, payload))
    token = f"{PREFIX}.{kid}.{payload}.{b64url(sig)}"
    if len(token) > MAX_LEN:
        raise ValueError(f"票超過 {MAX_LEN} 位元組")
    return token


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"重複的欄位 {k}")
        out[k] = v
    return out


def _reject_constant(name):
    raise ValueError(f"不接受 {name}")


def _parse_claims(payload, typ="enter"):
    schema = SCHEMAS.get(typ)
    if schema is None:
        raise TicketError("typ", typ)
    try:
        text = payload.decode("utf-8")
        claims = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_reject_constant,
                            parse_float=lambda s: _reject_constant("小數"))
    except (UnicodeDecodeError, ValueError) as e:
        raise TicketError("claims", f"JSON：{e}") from None
    if not isinstance(claims, dict):
        raise TicketError("claims", "不是物件")
    other = claims.get("typ")
    if isinstance(other, str) and other != typ and other in SCHEMAS:
        # 另一種票（例如把進入票當成進入通行證）是 typ 錯誤，不是欄位錯誤
        raise TicketError("typ", other)
    keys = set(claims)
    if keys != set(schema):
        extra, missing = sorted(keys - set(schema)), sorted(set(schema) - keys)
        raise TicketError("claims", f"多出 {extra}、缺少 {missing}")
    for k, kind in schema.items():
        v = claims[k]
        if kind is int:
            if type(v) is not int or not 0 <= v <= INT_MAX:
                raise TicketError("claims", f"{k} 必須是非負整數")
        elif type(v) is not kind:
            raise TicketError("claims", f"{k} 型別不正確")
    if typ == "start":
        return _check_start(claims)
    checks = (
        ("jti", JTI_RE.match(claims["jti"])),
        ("nonce", NONCE_RE.match(claims["nonce"])),
        ("psid", PSID_RE.match(claims["psid"])),
        ("sub", claims["sub"] >= 1),
        ("usr", 1 <= len(claims["usr"]) <= 64),
        ("name", len(claims["name"]) <= 256),
        ("email", len(claims["email"]) <= 256),
        ("amr", claims["amr"] in AMR),
        ("role", 1 <= len(claims["role"]) <= 16),
        ("grace", claims["grace"] <= MAX_GRACE),
        ("typ", len(claims["typ"]) <= 16),
        ("iss", len(claims["iss"]) <= 256),
        ("aud", len(claims["aud"]) <= 64),
        ("iid", len(claims["iid"]) <= 256),
    )
    for k, ok in checks:
        if not ok:
            raise TicketError("claims", f"{k} 格式不正確")
    return claims


def _check_start(claims):
    from ..security import safe_next

    checks = (
        ("jti", JTI_RE.match(claims["jti"])),
        ("typ", len(claims["typ"]) <= 16),
        ("iss", len(claims["iss"]) <= 256),
        ("aud", len(claims["aud"]) <= 64),
        ("iid", len(claims["iid"]) <= 256),
        ("next", claims["next"] == "" or (len(claims["next"]) <= MAX_NEXT and safe_next(claims["next"]) is not None)),
    )
    for k, ok in checks:
        if not ok:
            raise TicketError("claims", f"{k} 格式不正確")
    return claims


def verify(token, pubkeys, now=None, *, iss, aud, iid, typ="enter"):
    """驗證票並回傳 claims（dict）；無效時丟出 TicketError(code)。

    pubkeys：{kid: Ed25519PublicKey}（load_pubkeys 的結果）；iss / aud / iid：預期的入口網址、專案代號、系統實例識別碼
    （任何一個是空的都拒絕）。簽章在解析 JSON 之前驗證。"""
    # 1. 格式
    if not isinstance(token, str) or not token or len(token) > MAX_LEN or not token.isascii():
        raise TicketError("format", "長度或字元")
    parts = token.split(".")
    if len(parts) != 4 or parts[0] != PREFIX or not KID_RE.match(parts[1]):
        raise TicketError("format", "結構")
    _, kid, payload_b64, sig_b64 = parts
    try:
        payload = unb64url(payload_b64)
        sig = unb64url(sig_b64)
    except ValueError:
        raise TicketError("format", "base64url") from None
    # 2. 金鑰
    key = (pubkeys or {}).get(kid)
    if key is None:
        raise TicketError("kid", kid)
    # 3. 簽章（解析任何內容之前）
    try:
        key.verify(sig, _signing_input(kid, payload_b64))
    except InvalidSignature:
        raise TicketError("sig") from None
    # 4. 欄位（依票的種類）
    claims = _parse_claims(payload, typ)
    # 5. 對象
    if claims["typ"] != typ:
        raise TicketError("typ", claims["typ"])
    if not iss or claims["iss"] != iss:
        raise TicketError("iss")
    if not aud or claims["aud"] != aud:
        raise TicketError("aud")
    if not iid or claims["iid"] != iid:
        raise TicketError("iid")
    # 6. 時間：驗證端自己的上限，不論簽了多久
    now = int(time.time()) if now is None else int(now)
    iat, exp = claims["iat"], claims["exp"]
    if iat > now + LEEWAY:
        raise TicketError("exp", "iat 在未來")
    if exp < now - LEEWAY:
        raise TicketError("exp", "已過期")
    if not 0 < exp - iat <= LIFETIMES.get(typ, MAX_LIFETIME):
        raise TicketError("exp", "有效期超過上限")
    return claims


def check_nonce(claims, state):
    """瀏覽器綁定：state 是這個瀏覽器的專案工作階段中（已取出的）隨機值；沒有 state = 'state'，不符 = 'nonce'。"""
    if not state or not isinstance(state, str):
        raise TicketError("state")
    if not hmac.compare_digest(nonce_for(state), claims.get("nonce") or ""):
        raise TicketError("nonce")


def check_roles(claims):
    """角色規則；回傳實際生效的系統管理員旗標（sa 只對可指派系統管理員的角色有效，與 User.set_role 相同）。

    - guest 不會出現在票上；本機緊急帳號角色 admin 只限 amr=local（平台緊急帳號）
    - 其他角色必須是專案可指派的角色
    - bo（以後台身分進入）需要二線以上（REVIEWER_ROLES）或實際生效的系統管理員"""
    from ..models import ADMIN_ELIGIBLE_ROLES, ASSIGNABLE_ROLES, REVIEWER_ROLES

    role, amr = claims["role"], claims["amr"]
    if role == "admin":
        if amr != "local":
            raise TicketError("role", "admin 只限平台緊急帳號")
    elif role == "guest" or role not in ASSIGNABLE_ROLES:
        raise TicketError("role", role)
    sa = bool(claims["sa"]) and role in ADMIN_ELIGIBLE_ROLES
    if claims["bo"] and not (role in REVIEWER_ROLES or sa):
        raise TicketError("bo", role)
    return sa


# ---------------------------------------------------------------- 金鑰檔（依修改時間快取，換金鑰不必重新啟動）

_cache = {}
_cache_lock = threading.Lock()


def _stamp(path):
    st = os.stat(path)
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _read_small(path, what):
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_KEY_FILE + 1)
    except FileNotFoundError:
        raise KeyFileError(f"找不到{what} {path}") from None
    except OSError as e:
        raise KeyFileError(f"無法讀取{what} {path}：{e.strerror or e}") from None
    if len(data) > MAX_KEY_FILE:
        raise KeyFileError(f"{what} {path} 太大")
    return data


def _cached(key, stamp, loader):
    with _cache_lock:
        hit = _cache.get(key)
        if hit is not None and hit[0] == stamp:
            return hit[1]
    value = loader()
    with _cache_lock:
        _cache[key] = (stamp, value)
    return value


def clear_cache():
    with _cache_lock:
        _cache.clear()


def parse_pubkeys(text, path="portal.pub"):
    """portal.pub 內容 → {kid: Ed25519PublicKey}；每行 <kid>\\t<base64 原始 32 位元組>，最多 2 行。"""
    keys = {}
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise KeyFileError(f"入口公鑰檔 {path} 是空的")
    if len(lines) > MAX_PUB_LINES:
        raise KeyFileError(f"入口公鑰檔 {path} 最多 {MAX_PUB_LINES} 行（目前 {len(lines)} 行）")
    for n, ln in enumerate(lines, 1):
        parts = ln.split()
        if len(parts) != 2 or not KID_RE.match(parts[0]):
            raise KeyFileError(f"入口公鑰檔 {path} 第 {n} 行格式不正確（應為 <kid> TAB <base64>）")
        kid, b64 = parts
        try:
            raw = base64.b64decode(b64, validate=True)
            key = Ed25519PublicKey.from_public_bytes(raw)
        except ValueError:
            raise KeyFileError(f"入口公鑰檔 {path} 第 {n} 行不是 Ed25519 公鑰") from None
        if kid_of(key) != kid:
            raise KeyFileError(f"入口公鑰檔 {path} 第 {n} 行的 kid 與公鑰不符")
        if kid in keys:
            raise KeyFileError(f"入口公鑰檔 {path} 有重複的 kid {kid}")
        keys[kid] = key
    return keys


def load_pubkeys(path):
    """專案端：讀入口公鑰檔（DR_PORTAL_PUBKEY_FILE），檔案有變更才重新讀取。錯誤時丟出 KeyFileError。"""
    if not path:
        raise KeyFileError("沒有設定入口公鑰檔（DR_PORTAL_PUBKEY_FILE）")
    try:
        stamp = _stamp(path)
    except FileNotFoundError:
        raise KeyFileError(f"找不到入口公鑰檔 {path}") from None
    except OSError as e:
        raise KeyFileError(f"無法讀取入口公鑰檔 {path}：{e.strerror or e}") from None

    def load():
        try:
            text = _read_small(path, "入口公鑰檔").decode("ascii")
        except UnicodeDecodeError:
            raise KeyFileError(f"入口公鑰檔 {path} 含非 ASCII 字元") from None
        return parse_pubkeys(text, path)

    return dict(_cached(("pub", os.path.abspath(path)), stamp, load))


def load_private(keys_dir, project):
    """入口端：專案 project 目前使用的私鑰 → (kid, Ed25519PrivateKey)。
    <keys_dir>/<project>/active 是 kid，<keys_dir>/<project>/<kid>.key 是 PKCS8 PEM。錯誤時丟出 KeyFileError。"""
    if not keys_dir:
        raise KeyFileError("沒有設定金鑰資料夾（DR_PORTAL_KEYS_DIR）")
    if not isinstance(project, str) or not CODE_RE.match(project):
        raise KeyFileError(f"專案代號不正確：{project!r}")
    pdir = os.path.join(keys_dir, project)
    active = os.path.join(pdir, "active")
    try:
        a_stamp = _stamp(active)
    except FileNotFoundError:
        raise KeyFileError(f"專案 {project} 沒有金鑰（找不到 {active}）") from None
    except OSError as e:
        raise KeyFileError(f"無法讀取 {active}：{e.strerror or e}") from None
    kid = _read_small(active, "金鑰設定").decode("ascii", "replace").strip()
    if not KID_RE.match(kid):
        raise KeyFileError(f"{active} 的內容不是 kid")
    key_path = os.path.join(pdir, f"{kid}.key")
    try:
        k_stamp = _stamp(key_path)
    except FileNotFoundError:
        raise KeyFileError(f"找不到專案 {project} 的私鑰 {key_path}") from None
    except OSError as e:
        raise KeyFileError(f"無法讀取 {key_path}：{e.strerror or e}") from None

    def load():
        data = _read_small(key_path, "私鑰")
        try:
            key = serialization.load_pem_private_key(data, password=None)
        except (ValueError, TypeError):
            raise KeyFileError(f"{key_path} 不是未加密的 PKCS8 PEM 私鑰") from None
        if not isinstance(key, Ed25519PrivateKey):
            raise KeyFileError(f"{key_path} 不是 Ed25519 私鑰")
        if kid_of(key.public_key()) != kid:
            raise KeyFileError(f"{key_path} 的公鑰與 kid {kid} 不符")
        return key

    return kid, _cached(("priv", os.path.abspath(key_path)), (a_stamp, k_stamp), load)
