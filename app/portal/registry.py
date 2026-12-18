"""入口端：讀取主機寫入的專案登記資料 projects.d/<專案>.json（DR_PORTAL_REGISTRY_DIR）。

每個檔案由 root 以 flask portal-info（在專案以專案帳號執行）加上主機知道的 {code, name, url, kid} 組成，
tmp + mv 寫入；入口只讀（依修改時間快取，主機更新後不必重新啟動）。專案自己選的網址不採用：url 來自主機。

格式檢查不通過的檔案仍列出（error 說明原因，健康檢查列為告警），但不出現在卡片、不能進入、不能授權。
v5.2 以前的專案（沒有 portal-info）登記為 {protocols: [], auth_mode: "ldap"}，角色表用本版程式的預設值。
"""

import json
import os
import re
import threading
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from flask import current_app

from ..naming import RESERVED_CODES

MAX_FILE = 64 * 1024
MAX_FILES = 64
MAX_TEXT = 256
MAX_MATRIX_ROWS = 120
CODE_RE = re.compile(r"^[a-z][a-z0-9]{1,15}$")
ROLE_RE = re.compile(r"^[a-z_]{2,16}$")
KID_RE = re.compile(r"^[0-9a-f]{16}$")
FEATURE_RE = re.compile(r"^[a-z_]{2,24}$")
AUTH_MODES = ("ldap", "portal", "dev")
MARKS = frozenset("ynd")


@dataclass
class Project:
    code: str
    name: str = ""
    url: str = ""
    ip_url: str = ""  # IP 備援入口（https://<IP>:<連接埠>，主機 rallydrs ip-access；沒有開啟時空白）
    kid: str = ""
    install_id: str = ""
    version: str = ""
    protocols: tuple = ()
    features: tuple = ()
    auth_mode: str = "ldap"
    role_labels: dict = field(default_factory=dict)
    assignable_roles: tuple = ()
    reviewer_roles: tuple = ()
    admin_eligible_roles: tuple = ()
    matrix: tuple = ()
    matrix_roles: tuple = ()
    matrix_notes: tuple = ()
    error: str = ""

    @property
    def ok(self):
        return not self.error

    @property
    def host(self):
        return urlsplit(self.url).hostname or ""

    def url_here(self):
        """依這次請求的網址種類（naming.via_ip）選專案網址：從入口的 IP 連線時是 ip_url（沒有時空字串），否則是網域的 url。
        網域與 IP 不混用：IP 的入口工作階段只把人送到專案的 IP 網址，反之亦然。"""
        from .. import naming

        return self.ip_url if naming.via_ip() else self.url

    @property
    def portal_mode(self):
        return self.auth_mode == "portal"

    @property
    def compatible(self):
        from .client import PROTOCOLS

        return bool(set(self.protocols) & set(PROTOCOLS))

    @property
    def start_pass(self):
        """專案接受入口的進入通行證（GET /portal/enter?g=，v5.3 起）；v5.2 的專案用 /portal/start。"""
        return "start_pass" in self.features

    @property
    def tutorials(self):
        """專案有教學影片頁 /help（v5.9 起）。"""
        return "tutorials" in self.features

    @property
    def grant_roles(self):
        """入口可以指派的角色（專案可指派的角色，不含訪客）。"""
        return tuple(r for r in self.assignable_roles if r != "guest")

    def role_label(self, role):
        return self.role_labels.get(role, role)

    def effective_sa(self, role, sa):
        return bool(sa) and role in self.admin_eligible_roles

    def bo_ok(self, role, sa):
        """以後台身分進入：二線以上，或實際生效的系統管理員。"""
        return role in self.reviewer_roles or self.effective_sa(role, sa)


class RegistryError(ValueError):
    pass


def _text(v, what, limit=MAX_TEXT, required=False):
    if v is None and not required:
        return ""
    if not isinstance(v, str) or len(v) > limit or any(ord(c) < 0x20 for c in v):
        raise RegistryError(f"{what} 格式不正確")
    if required and not v.strip():
        raise RegistryError(f"缺少 {what}")
    return v.strip()


def _roles(v, what, known):
    if not isinstance(v, list) or len(v) > 16 or not all(isinstance(r, str) and ROLE_RE.match(r) for r in v):
        raise RegistryError(f"{what} 格式不正確")
    if known is not None and any(r not in known and r != "admin" for r in v):
        raise RegistryError(f"{what} 有不認得的角色")
    return tuple(dict.fromkeys(v))


def _defaults():
    from .. import approval, models

    return {
        "ROLE_LABELS": {k: v for k, v in models.ROLE_LABELS.items() if k != "member"},
        "ASSIGNABLE_ROLES": list(models.ASSIGNABLE_ROLES), "REVIEWER_ROLES": list(models.REVIEWER_ROLES),
        "ADMIN_ELIGIBLE_ROLES": list(models.ADMIN_ELIGIBLE_ROLES),
        "PERMISSION_MATRIX": approval.PORTAL_PERMISSION_MATRIX, "MATRIX_ROLES": approval.MATRIX_ROLES,
        "MATRIX_NOTES": list(approval.PORTAL_MATRIX_NOTES)}


def _matrix(v, width):
    if not isinstance(v, (list, tuple)):
        raise RegistryError("PERMISSION_MATRIX 格式不正確")
    out, rows = [], 0
    for grp in v:
        if not isinstance(grp, (list, tuple)) or len(grp) != 2 or not isinstance(grp[1], (list, tuple)):
            raise RegistryError("PERMISSION_MATRIX 格式不正確")
        items = []
        for row in grp[1]:
            rows += 1
            if (rows > MAX_MATRIX_ROWS or not isinstance(row, (list, tuple)) or len(row) != 2
                    or not isinstance(row[1], str) or len(row[1]) != width or set(row[1]) - MARKS):
                raise RegistryError("PERMISSION_MATRIX 格式不正確")
            items.append((_text(row[0], "權限表項目", 300, True), row[1]))
        out.append((_text(grp[0], "權限表分類", 64, True), tuple(items)))
    return tuple(out)


def parse(code, data):
    """一個登記檔的內容（dict）→ Project；格式不對時 RegistryError。"""
    if not isinstance(data, dict):
        raise RegistryError("內容不是 JSON 物件")
    if data.get("code") != code:
        raise RegistryError(f"code 與檔名不符（{data.get('code')!r}）")
    url = _text(data.get("url"), "url", 200, True).rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.path or parts.query or parts.fragment or parts.username:
        raise RegistryError("url 必須是 https://<主機>（不含路徑）")
    ip_url = ""
    if data.get("ip_url") not in (None, ""):
        from ..naming import valid_ip_url

        raw = _text(data.get("ip_url"), "ip_url", 64)
        ip_url = valid_ip_url(raw)
        if not ip_url or ip_url != raw.rstrip("/"):
            raise RegistryError("ip_url 必須是 https://<IPv4>:<連接埠>（不含路徑）")
    kid = _text(data.get("kid"), "kid", 16)
    if kid and not KID_RE.match(kid):
        raise RegistryError("kid 格式不正確")
    protocols = data.get("protocols", [])
    if not isinstance(protocols, list) or len(protocols) > 8 or not all(
            isinstance(p, int) and not isinstance(p, bool) and 0 < p < 1000 for p in protocols):
        raise RegistryError("protocols 格式不正確")
    features = data.get("features", [])
    if not isinstance(features, list) or len(features) > 16 or not all(
            isinstance(f, str) and FEATURE_RE.match(f) for f in features):
        raise RegistryError("features 格式不正確")
    auth_mode = data.get("auth_mode", "ldap")
    if auth_mode not in AUTH_MODES:
        raise RegistryError("auth_mode 格式不正確")
    d = _defaults()
    labels = data.get("ROLE_LABELS", d["ROLE_LABELS"])
    if not isinstance(labels, dict) or len(labels) > 16 or not all(
            isinstance(k, str) and ROLE_RE.match(k) for k in labels):
        raise RegistryError("ROLE_LABELS 格式不正確")
    labels = {k: _text(v, "角色名稱", 64, True) for k, v in labels.items()}
    assignable = _roles(data.get("ASSIGNABLE_ROLES", d["ASSIGNABLE_ROLES"]), "ASSIGNABLE_ROLES", labels)
    reviewer = _roles(data.get("REVIEWER_ROLES", d["REVIEWER_ROLES"]), "REVIEWER_ROLES", labels)
    eligible = _roles(data.get("ADMIN_ELIGIBLE_ROLES", d["ADMIN_ELIGIBLE_ROLES"]), "ADMIN_ELIGIBLE_ROLES", labels)
    mroles = data.get("MATRIX_ROLES", d["MATRIX_ROLES"])
    if not isinstance(mroles, (list, tuple)) or not 0 < len(mroles) <= 12 or not all(
            isinstance(r, (list, tuple)) and len(r) == 2 for r in mroles):
        raise RegistryError("MATRIX_ROLES 格式不正確")
    mroles = tuple((_text(k, "MATRIX_ROLES", 32, True), _text(v, "MATRIX_ROLES", 64, True)) for k, v in mroles)
    notes = data.get("MATRIX_NOTES", d["MATRIX_NOTES"])
    if not isinstance(notes, (list, tuple)) or len(notes) > 20:
        raise RegistryError("MATRIX_NOTES 格式不正確")
    return Project(
        code=code, name=_text(data.get("name"), "name", 128) or code.upper(), url=url, ip_url=ip_url, kid=kid,
        install_id=_text(data.get("install_id"), "install_id", 64), version=_text(data.get("version"), "version", 32),
        protocols=tuple(protocols), features=tuple(dict.fromkeys(features)), auth_mode=auth_mode, role_labels=labels, assignable_roles=assignable,
        reviewer_roles=reviewer, admin_eligible_roles=eligible,
        matrix=_matrix(data.get("PERMISSION_MATRIX", d["PERMISSION_MATRIX"]), len(mroles)), matrix_roles=mroles,
        matrix_notes=tuple(_text(n, "MATRIX_NOTES", 400) for n in notes))


_cache = {}
_lock = threading.Lock()


def _load_file(path, code):
    st = os.stat(path)
    stamp = (st.st_ino, st.st_mtime_ns, st.st_size)
    with _lock:
        hit = _cache.get(path)
        if hit and hit[0] == stamp:
            return hit[1]
    try:
        if st.st_size > MAX_FILE:
            raise RegistryError(f"檔案太大（上限 {MAX_FILE // 1024} KB）")
        with open(path, "rb") as fh:
            raw = fh.read(MAX_FILE + 1)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RegistryError("不是 UTF-8 JSON") from None
        proj = parse(code, data)
    except RegistryError as e:
        proj = Project(code=code, name=code.upper(), error=str(e))
    with _lock:
        _cache[path] = (stamp, proj)
    return proj


def clear_cache():
    with _lock:
        _cache.clear()


def registry_dir():
    return current_app.config.get("DR_PORTAL_REGISTRY_DIR") or ""


def load_all():
    """{代號: Project}，依代號排序；包含格式錯誤的（error 不是空字串）。資料夾不存在時為空。"""
    d = registry_dir()
    out = {}
    if not d:
        return out
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for fn in names[: MAX_FILES * 4]:
        if not fn.endswith(".json") or fn.startswith("."):
            continue
        code = fn[:-5]
        if not CODE_RE.match(code) or code in RESERVED_CODES:
            continue
        path = os.path.join(d, fn)
        try:
            if not os.path.isfile(path):
                continue
            out[code] = _load_file(path, code)
        except OSError as e:
            out[code] = Project(code=code, name=code.upper(), error=f"無法讀取：{e.strerror or e}")
        if len(out) >= MAX_FILES:
            break
    return out


def projects():
    """格式正確的專案（卡片、授權、進入用）。"""
    return [p for p in load_all().values() if p.ok]


def get(code):
    """格式正確的專案；不存在或格式錯誤時 None。"""
    if not isinstance(code, str) or not CODE_RE.match(code):
        return None
    p = load_all().get(code)
    return p if p is not None and p.ok else None
