"""讀取文件格式設定檔：內建（app/profile/builtin/<id>/）或外部目錄（/etc/rallydrs/<專案>/profile/）。

只讀 profile.toml 與它列出的 seed/*.json，不載入或執行任何程式碼。
設定檔的 sha256 = 依相對路徑排序的 (路徑, 內容) 計算（profile.toml 與設定檔列出的每個種子檔）。
"""

import hashlib
import json
import logging
import os
import tomllib
from pathlib import Path, PurePosixPath

from . import schema

BUILTIN_DIR = Path(__file__).resolve().parent / "builtin"
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_ERRORS = 10
log = logging.getLogger("app.profile")


class ProfileError(RuntimeError):
    """設定檔無法使用（訊息為繁體中文，可直接顯示給管理員）。errors：[(鍵的位置, 訊息)]。"""

    def __init__(self, message, errors=()):
        super().__init__(message)
        self.errors = list(errors)


def builtin_ids():
    if not BUILTIN_DIR.is_dir():
        return []
    return sorted(d.name for d in BUILTIN_DIR.iterdir() if (d / "profile.toml").is_file())


def load_builtin(pid):
    """內建設定檔（不需要 app）。"""
    ids = builtin_ids()
    if pid not in ids:
        raise ProfileError(f"找不到文件格式設定檔 {pid}（內建：{', '.join(ids)}；外部設定檔請設定 DR_PROFILE_DIR）")
    return _load(BUILTIN_DIR / pid, pid, "builtin", check_perms=False)


def load_dir(path, expect_id=None, check_perms=False):
    """外部設定檔目錄（不需要 app）。check_perms：正式環境拒絕服務帳號可以寫入的目錄或檔案。"""
    d = Path(path)
    if not d.is_absolute():
        raise ProfileError(f"文件格式設定檔目錄必須是絕對路徑：{path}")
    d = Path(os.path.abspath(d))
    return _load(d, expect_id, str(d), check_perms=check_perms)


def _label(expect_id, d):
    return expect_id or d.name


def _read(pid, path, check_perms, root=None):
    try:
        if check_perms:
            # 設定檔目錄到檔案之間的每一層（例如 seed/sub/x.json 的 seed、seed/sub）與檔案本身
            top = root if root is not None else path.parent
            parts = path.parent.relative_to(top).parts
            for i in range(len(parts) + 1):
                _refuse_writable(top.joinpath(*parts[:i]))
            _refuse_writable(path)
        if path.suffix not in (".toml", ".json"):
            raise ProfileError(f"文件格式設定檔 {pid} 只能包含 .toml 與 .json 檔案：{path}")
        with open(path, "rb") as fh:
            data = fh.read(MAX_FILE_BYTES + 1)
    except OSError as e:
        raise ProfileError(f"文件格式設定檔 {pid} 無法讀取：{path}：{e.strerror or e}") from None
    if len(data) > MAX_FILE_BYTES:
        raise ProfileError(f"文件格式設定檔 {pid} 無法讀取：{path}：檔案太大")
    return data


def _refuse_writable(path):
    """服務帳號可以寫入，或屬於服務帳號（擁有者可以自行 chmod 改回可寫入）時拒絕。
    root 執行時不檢查：root 本來就能寫入，主機指令以服務帳號另外檢查。"""
    euid = os.geteuid()
    if euid == 0:
        return
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return
    if os.access(path, os.W_OK) or st.st_uid == euid:
        raise ProfileError(f"設定檔目錄 {path} 可被服務帳號寫入，拒絕載入")


def _seed_path(pid, d, rel, key):
    pp = PurePosixPath(rel)
    if pp.is_absolute() or ".." in pp.parts or pp.suffix != ".json":
        raise ProfileError(f"文件格式設定檔 {pid} 格式錯誤：seed.{key}：必須是設定檔目錄下的 .json 檔（例如 seed/{key}.json）")
    return d / pp


def _errors_message(pid, errors):
    shown = "；".join(f"{k}：{m}" if k else m for k, m in errors[:MAX_ERRORS])
    more = f"；另有 {len(errors) - MAX_ERRORS} 項" if len(errors) > MAX_ERRORS else ""
    return f"文件格式設定檔 {pid} 格式錯誤：{shown}{more}"


def _load(d, expect_id, source, check_perms):
    pid = _label(expect_id, d)
    toml_path = d / "profile.toml"
    if check_perms:
        _refuse_writable(d)
    raw_bytes = _read(pid, toml_path, check_perms, root=d)
    try:
        raw = tomllib.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ProfileError(f"文件格式設定檔 {pid} 格式錯誤：profile.toml：{e}") from None
    if expect_id is None and isinstance(raw.get("id"), str):
        pid = raw["id"]
    fmt_version = raw.get("profile_format")
    if fmt_version != schema.SUPPORTED_FORMAT:
        raise ProfileError(f"文件格式設定檔 {pid} 的格式版本 {fmt_version} 不支援（本版支援 {schema.SUPPORTED_FORMAT}）")
    if expect_id is not None and raw.get("id") != expect_id:
        raise ProfileError(_errors_message(pid, [("id", f"{raw.get('id')!r} 與選用的設定檔 {expect_id} 不同")]))

    files = {"profile.toml": raw_bytes}
    seeds = {}
    seed_tbl = raw.get("seed")
    if isinstance(seed_tbl, dict):
        for key in ("checklist", "screenshot_sections"):
            rel = seed_tbl.get(key)
            if not isinstance(rel, str) or not rel.strip():
                continue  # schema 會列出缺少或格式錯誤
            path = _seed_path(pid, d, rel, key)
            data = _read(pid, path, check_perms, root=d)
            files[PurePosixPath(rel).as_posix()] = data
            try:
                seeds[key] = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as e:
                raise ProfileError(f"文件格式設定檔 {pid} 格式錯誤：{rel}：{e}") from None
    sha = profile_sha256(files)
    try:
        prof, errors = schema.build(raw, sha256=sha, source=source,
                                    seeds=seeds if len(seeds) == 2 else None)
    except Exception as e:  # noqa: BLE001 檢查規則沒有預期到的內容：仍以設定檔錯誤回報，不讓指令印出 traceback
        log.exception("文件格式設定檔 %s 檢查時發生非預期錯誤", pid)
        raise ProfileError(f"文件格式設定檔 {pid} 格式錯誤：無法檢查（{type(e).__name__}：{e}）") from None
    if errors:
        raise ProfileError(_errors_message(pid, errors), errors)
    for code in schema.missing_section_codes(prof):
        log.warning("文件格式設定檔 %s：screenshots 的章節 %s 不在種子章節中", prof.id, code)
    return prof


def profile_sha256(files):
    """files：{相對路徑: 內容}。依路徑排序，每個檔案以 路徑 \\0 長度 \\0 內容 串接後計算。"""
    h = hashlib.sha256()
    for rel in sorted(files):
        data = files[rel]
        h.update(rel.encode("utf-8") + b"\0" + str(len(data)).encode("ascii") + b"\0")
        h.update(data)
    return h.hexdigest()
