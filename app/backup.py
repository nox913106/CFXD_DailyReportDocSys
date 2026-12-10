"""備份與還原（系統設定頁 → 備份還原；由維護背景服務 maint-worker 執行）。

每個專案（DR_PROJECT）各自備份到自己的備份位置（預設 /var/backups/rallydrs/<專案代號>）：
    <備份位置>/
        .rallydrs-project   這個位置屬於哪個專案（第一次使用時寫入；屬於其他專案的位置拒絕使用）
        <YYYYmmdd-HHMMSS-xxxx>/
            database.dump   PostgreSQL 資料庫（pg_dump -Fc，線上備份不需停服務），每份都是完整的資料庫
            files/          截圖、正式 PDF、範本、字型、檢查結果.md（instance 資料夾，不含 PDF 快取）
                            完整備份：全部重新複製；增量備份：和前一份相同的檔案用硬連結共用磁碟空間，
                            只有新增或變更的檔案佔空間。每一份都可以單獨還原，刪掉任何一份都不影響其他份。
            dailyreport.db  v4（SQLite）舊備份的資料庫；還原時經 SQLite → PostgreSQL 轉換（sqlite_migrate）
            instance.tar.gz v4.44.0 以前的格式（files/ 的壓縮檔），仍可還原
            env             設定檔 app.env（含 SECRET_KEY；AI 金鑰、用戶端密碼以它加密，換主機還原時需要）
            install.conf    主機指令 rallydrs backup 的備份才有：主機上的專案設定（連接埠、記憶體上限等）
            profile/        外部文件格式設定檔（/etc/rallydrs/<專案>/profile 的 profile.toml 與種子檔）；內建設定檔不複製
            VERSION         程式版本（git commit）
            meta.json       誰、何時、手動或排程；專案 project、系統實例 install_id、db_format、alembic_rev、pg_version、
                            文件格式設定檔 profile（id、version、sha256、source）
            SHA256SUMS      檢查碼（sha256sum -c 格式）

只處理 meta.json 的 project 與 install_id 都與本系統相同的備份（以及沒有 project 的 v4 舊備份）；
其他的列為「其他專案的備份，已略過」，不會被刪除（保留份數）、還原或下載。
還原時備份的文件格式設定檔必須與目前載入的相同（v5.1.0 以前的備份：專案 cfxd 與 v4 舊備份視為 cfxd）。
"""

import fcntl
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import string
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import PurePosixPath

from flask import current_app
from sqlalchemy import text

from . import MIGRATIONS_DIR, db, sysconf

log = logging.getLogger("dailyreport.backup")

NAME_RE = re.compile(r"^20\d{6}-\d{6}-[A-Za-z0-9]{4,12}$")
DUMP = "database.dump"  # v5：pg_dump -Fc
LEGACY_DB = "dailyreport.db"  # v4：SQLite
DOWNLOADABLE = (DUMP, LEGACY_DB, "instance.tar.gz")  # env 含 SECRET_KEY，不提供下載
EXCLUDE_DIRS = {"pdf_cache", "tls_request", "upgrade_request"}
PROFILE_TREE = "profile"  # 外部文件格式設定檔在備份中的位置
MARKER = ".rallydrs-project"  # 備份位置屬於哪個專案
PG_BIN_DIR = "/usr/lib/postgresql/{major}/bin"  # Debian / Ubuntu 各版本 PostgreSQL 用戶端的位置
RESTORE_LOCK_TIMEOUT = "60s"  # 還原時等其他連線釋放資料表的上限；超過就放棄（資料庫維持原狀）


class BackupError(RuntimeError):
    pass


def app_dir():
    return os.path.dirname(current_app.root_path)


def semver():
    """語意化版本（程式目錄的 VERSION 檔，例如 1.0.0）；讀不到時為空字串。"""
    try:
        with open(os.path.join(app_dir(), "VERSION")) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def display_version():
    """畫面顯示用：v1.0.0（commit 前 7 碼）。"""
    v, c = semver(), (version() or "")[:7]
    if v:
        return f"v{v}" + (f"（{c}）" if c else "")
    return c or "dev"


def version():
    """讀 .git 取得目前 commit（不呼叫 git：程式目錄屬於 root，git 會拒絕其他使用者）。"""
    git = os.path.join(app_dir(), ".git")
    try:
        with open(os.path.join(git, "HEAD")) as fh:
            head = fh.read().strip()
        if not head.startswith("ref: "):
            return head
        ref = head[5:]
        p = os.path.join(git, ref)
        if os.path.exists(p):
            with open(p) as fh:
                return fh.read().strip()
        with open(os.path.join(git, "packed-refs")) as fh:
            for line in fh:
                if line.rstrip().endswith(" " + ref):
                    return line.split()[0]
    except OSError:
        pass
    return ""


# ---------------------------------------------------------------- 專案與系統實例


def project():
    return current_app.config.get("DR_PROJECT") or "dev"


def install_id():
    """本系統實例的識別碼（flask seed 產生，存在資料庫）；還沒有時立即產生。"""
    iid = sysconf.get("install_id")
    if not iid:
        from .seed import ensure_install_id

        ensure_install_id()
        db.session.commit()
        iid = sysconf.get("install_id")
    return iid


def _meta(path):
    try:
        with open(os.path.join(path, "meta.json")) as fh:
            m = json.load(fh)
        return m if isinstance(m, dict) else None
    except (OSError, ValueError):
        return None


def marker_project(root):
    """備份位置的專案標記（.rallydrs-project 的 project）；沒有或無法讀取時為 None。"""
    try:
        with open(os.path.join(root, MARKER)) as fh:
            m = json.load(fh)
        return m.get("project") or None if isinstance(m, dict) else None
    except (OSError, ValueError):
        return None


def _is_v4(path, meta):
    return not (meta and meta.get("project")) and os.path.isfile(os.path.join(path, LEGACY_DB)) \
        and not os.path.exists(os.path.join(path, DUMP))


def owner_of(path, meta=None, iid=None):
    """這份備份屬於誰：(種類, 說明)。種類：
    own = 本系統的 v5 備份；legacy = v4（SQLite）舊備份：本身沒有專案資訊，只有備份位置的標記是本專案時才視為本專案的
    （舊版轉換 migrate-legacy 會寫入標記）；other_install = 專案代號相同、但是另一個系統實例（例如重新安裝前）的備份；
    foreign = 其他專案或無法辨識。"""
    meta = _meta(path) if meta is None else meta
    if meta and meta.get("project"):
        if meta["project"] != project():
            return "foreign", f"專案 {meta['project']}"
        if meta.get("install_id") != (iid or install_id()):
            return "other_install", f"專案代號同為 {meta['project']}，但屬於另一個系統實例（install_id 不同）"
        return "own", ""
    if _is_v4(path, meta):
        if marker_project(os.path.dirname(os.path.abspath(path))) == project():
            return "legacy", ""
        return "foreign", "v4 舊備份，但備份位置沒有本專案的標記，無法確認屬於哪個專案"
    return "foreign", "無法確認所屬專案（meta.json 遺失或損壞）"


def db_name(path):
    """備份中資料庫檔案的名稱：database.dump（v5）或 dailyreport.db（v4）。"""
    return LEGACY_DB if os.path.isfile(os.path.join(path, LEGACY_DB)) and not os.path.isfile(
        os.path.join(path, DUMP)) else DUMP


# ---------------------------------------------------------------- PostgreSQL 用戶端工具


def server_major():
    return int(db.session.execute(text("SHOW server_version_num")).scalar()) // 10000


def pg_tool(name, major=None):
    """pg_dump / pg_restore / psql 的路徑：DR_PG_BINDIR（設定或環境變數）→ /usr/lib/postgresql/<資料庫主版本>/bin
    → PATH。找不到時回傳 None。/usr/bin 的 pg_dump 在 Debian 是會挑版本的包裝程式，優先用與資料庫相同版本的。"""
    d = current_app.config.get("DR_PG_BINDIR") or os.environ.get("DR_PG_BINDIR")
    if d:
        p = os.path.join(d, name)
        return p if os.access(p, os.X_OK) else None
    if major:
        p = os.path.join(PG_BIN_DIR.format(major=major), name)
        if os.access(p, os.X_OK):
            return p
    return shutil.which(name)


def tool_major(path):
    """「pg_dump (PostgreSQL) 16.15 …」→ 16；無法執行時為 None。"""
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"\)\s*(\d+)", out or "") or re.search(r"(\d+)(?:\.\d+)", out or "")
    return int(m.group(1)) if m else None


def require_tool(name, server, purpose):
    """回傳 (路徑, 主版本)。工具不存在、無法執行或版本比資料庫舊時丟出 BackupError（說明如何安裝）。"""
    fix = f"請在主機安裝與資料庫相同版本的用戶端：apt install postgresql-client-{server}"
    path = pg_tool(name, server)
    if not path:
        raise BackupError(f"找不到 {name}，無法{purpose}。{fix}")
    major = tool_major(path)
    if major is None:
        raise BackupError(f"無法執行 {path} --version，無法{purpose}。{fix}")
    if major < server:
        raise BackupError(f"{name} 是 {major} 版，比資料庫（PostgreSQL {server}）舊，無法{purpose}。{fix}")
    return path, major


def _libpq(role):
    """(連線字串, 環境變數)：pg_dump / pg_restore / psql 用與本系統相同的資料庫連線。
    密碼放在 PGPASSWORD（不出現在程序的指令列）。"""
    url = db.engine.url
    env = dict(os.environ)
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    env["PGAPPNAME"] = f"rallydrs-{project()}-{role}"
    return url.set(drivername="postgresql", password=None).render_as_string(hide_password=False), env


def _tail(s, n=600):
    s = (s or "").strip()
    return s[-n:] if s else "（沒有錯誤訊息）"


# ---------------------------------------------------------------- 備份位置


@contextmanager
def _lock(root):
    os.makedirs(root, mode=0o700, exist_ok=True)
    fh = open(os.path.join(root, ".lock"), "w")
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BackupError("另一個備份或還原正在進行") from None
        yield
    finally:
        fh.close()


def check_dir(root):
    """備份位置可以寫入、而且不是其他專案的嗎？回傳錯誤訊息或 None。第一次使用時寫入本專案的標記。"""
    if not os.path.isabs(root):
        return "必須是絕對路徑"
    try:
        os.makedirs(root, mode=0o700, exist_ok=True)
        probe = os.path.join(root, f".probe-{secrets.token_hex(4)}")
        with open(probe, "w") as fh:
            fh.write("ok")
        os.remove(probe)
    except OSError as e:
        return f"無法寫入（{e.strerror or e}）。若是 NAS，請先掛載並讓本專案的服務帳號 rallydrs_{project()} 可以寫入"
    return _claim(root)


def _claim(root):
    """備份位置屬於其他專案時回傳錯誤訊息；沒有標記時寫入本專案的標記（同一個位置只能給一個專案用）。"""
    mine = project()
    marker = os.path.join(root, MARKER)
    owner = None
    try:
        with open(marker) as fh:
            owner = (json.load(fh) or {}).get("project") or "?"
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        return f"的專案標記檔 {MARKER} 無法讀取，請確認內容（{{\"project\": \"{mine}\"}}）或改用其他位置"
    if owner is None:
        # 沒有標記（新位置或 v4 的舊位置）：裡面已有其他專案的 v5 備份就不能使用
        try:
            names = [n for n in os.listdir(root) if NAME_RE.match(n)]
        except OSError:
            names = []
        v4 = False
        for n in names:
            m = _meta(os.path.join(root, n))
            if m and m.get("project") and m["project"] != mine:
                owner = m["project"]
                break
            v4 = v4 or _is_v4(os.path.join(root, n), m)
        else:
            if v4:
                # v4 舊備份沒有專案資訊：不能由第一個使用的專案認領（可能是其他專案的資料），要由主機管理員指定
                return (f"有 v4 舊備份但沒有專案標記，無法確認屬於哪個專案：請主機管理員確認後，以專案帳號建立 "
                        f"{os.path.join(root, MARKER)}（內容 {{\"project\": \"<專案代號>\"}}），或改用其他位置")
            try:
                with open(marker, "x") as fh:
                    json.dump({"project": mine, "created_at": datetime.now().isoformat(timespec="seconds")}, fh)
            except FileExistsError:  # 同時有另一個程序寫入：重新判斷
                return _claim(root)
            except OSError as e:
                return f"無法寫入專案標記檔（{e.strerror or e}）"
            return None
    if owner != mine:
        return f"是其他專案（{owner}）的備份位置，不能共用：每個專案要有自己的備份位置"
    return None


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


MODES = ("full", "incr")


def env_file():
    """這個專案實際使用的設定檔（含 SECRET_KEY）：DR_ENV_FILE → /etc/rallydrs/<專案>/app.env（rallydrs 安裝的位置）
    → 程式目錄的 .env（開發環境與 v4）。都讀不到時回傳 None。"""
    from . import naming

    cands = [os.environ.get("DR_ENV_FILE") or ""]
    if current_app.config.get("DR_PROJECT"):
        cands.append(naming.env_file(current_app.config["DR_PROJECT"]))
    cands.append(os.path.join(app_dir(), ".env"))
    return next((c for c in cands if c and os.path.isfile(c) and os.access(c, os.R_OK)), None)


EXTRA_FILES = ("install.conf",)  # 主機指令附上的檔案（rallydrs backup 由 stdin 傳入，由服務帳號寫入備份）


def create(trigger="manual", user=None, prune=True, db_only=False, mode="full", extra=None):
    """建立一份備份，回傳 (名稱, 大小 bytes)。
    mode：full 完整備份（檔案全部複製）/ incr 增量備份（沿用前一份相同的檔案，只複製新增或變更的）。
    db_only：v4.42.0 的資料庫快速備份（只有資料庫），保留給舊資料與指令使用。
    extra：{檔名: bytes}，一併寫入備份並列入 SHA256SUMS（只接受 EXTRA_FILES 的檔名）。"""
    if mode not in MODES:
        raise BackupError("備份方式不正確")
    extra = dict(extra or {})
    if any(k not in EXTRA_FILES for k in extra):
        raise BackupError("附加檔案名稱不正確")
    root = sysconf.backup_dir()
    err = check_dir(root)
    if err:
        raise BackupError(f"備份位置 {root} {err}")
    iid = install_id()
    server = server_major()
    exe, dump_major = require_tool("pg_dump", server, "備份資料庫")
    with _lock(root):
        old = os.umask(0o077)  # 備份含全部資料與 SECRET_KEY，只有服務帳號可讀
        try:
            name = datetime.now().strftime("%Y%m%d-%H%M%S-") + "".join(
                secrets.choice(string.ascii_letters + string.digits) for _ in range(4))
            dest = os.path.join(root, name)
            os.mkdir(dest, 0o700)
            try:
                info = _dump_db(os.path.join(dest, DUMP), exe)
                instance = current_app.instance_path
                sums, stats = [], {"apparent": 0, "new": 0, "copied": 0, "linked": 0, "base": ""}
                if not db_only:
                    base = _latest_tree(root, exclude=name, iid=iid) if mode == "incr" else None
                    stats["base"] = os.path.basename(base) if base else ""
                    sums = _snapshot(instance, root, dest, base, stats)
                env = env_file()
                if not db_only and sysconf.get("backup_include_env") and env:
                    shutil.copyfile(env, os.path.join(dest, "env"))
                for fn, data in extra.items():
                    with open(os.path.join(dest, fn), "wb") as fh:
                        fh.write(data)
                prof_meta, prof_sums = _archive_profile(dest)
                with open(os.path.join(dest, "VERSION"), "w") as fh:
                    fh.write(version() + "\n")
                kind = "db" if db_only else ("incr" if stats["base"] else "full")
                meta = {"trigger": trigger, "by": user.username if user else "", "created_at": datetime.now().isoformat(),
                        "version": version(), "app_version": semver(), "reports": info["reports"],
                        "kind": kind, "requested": "db" if db_only else mode, "base": stats["base"],
                        "files_copied": stats["copied"], "files_linked": stats["linked"], "files_bytes": stats["apparent"],
                        "new_bytes": stats["new"],
                        # v5：只有同一個專案、同一個系統實例的備份才會列出與還原
                        "project": project(), "install_id": iid, "db_format": "pg_dump", "database": info["database"],
                        "alembic_rev": info["alembic_rev"], "pg_version": info["pg_version"],
                        "pg_dump_version": dump_major, "audit_max_id": info["audit_max_id"], "profile": prof_meta}
                with open(os.path.join(dest, "meta.json"), "w") as fh:
                    json.dump(meta, fh, ensure_ascii=False)
                files = sorted(f for f in os.listdir(dest) if f != "SHA256SUMS" and os.path.isfile(os.path.join(dest, f)))
                with open(os.path.join(dest, "SHA256SUMS"), "w") as fh:
                    for f in files:
                        fh.write(f"{_sha256(os.path.join(dest, f))}  ./{f}\n")
                    for digest, rel in sums:
                        fh.write(f"{digest}  ./files/{rel}\n")
                    for digest, rel in prof_sums:
                        fh.write(f"{digest}  ./{PROFILE_TREE}/{rel}\n")
            except Exception:
                shutil.rmtree(dest, ignore_errors=True)
                raise
        finally:
            os.umask(old)
        if prune:
            if kind == "full":
                _prune(root, int(sysconf.get("backup_keep") or 14), protect={name}, kind="full")
            else:
                _prune(root, int(sysconf.get("backup_incr_keep") or 14), protect={name}, kind="incr")
        return name, _size(dest)


def _archive_profile(dest):
    """meta.json 的 profile（id、version、sha256、source）。外部設定檔另外複製到 dest/profile/：profile.toml 與
    設定檔列出的種子檔（與計算 sha256 的檔案相同）。回傳 (meta, [(檔案 sha256, profile/ 之下的相對路徑)])。"""
    from . import naming
    from . import profile as profile_mod

    if naming.is_portal():  # 平台入口沒有文件格式設定檔
        return None, []
    P = profile_mod.current()
    meta = {"id": P.id, "version": P.version, "sha256": P.sha256, "source": P.source}
    if not P.external:
        return meta, []
    files = {}
    for rel in ("profile.toml", P.seed.checklist, P.seed.screenshot_sections):
        rel = PurePosixPath(rel).as_posix()
        try:
            with open(os.path.join(P.source, rel), "rb") as fh:
                files[rel] = fh.read()
        except OSError as e:
            raise BackupError(f"無法讀取文件格式設定檔 {os.path.join(P.source, rel)}：{e.strerror or e}") from None
    sha = profile_mod.profile_sha256(files)
    if sha != P.sha256:  # 服務啟動後設定檔被修改：備份記錄實際複製的內容
        log.warning("文件格式設定檔 %s 在服務啟動後被修改（%s ≠ %s），備份記錄目前的檔案", P.source, sha[:12], P.sha256[:12])
        meta["sha256"] = sha
    sums = []
    for rel, data in sorted(files.items()):
        dst = os.path.join(dest, PROFILE_TREE, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as fh:
            fh.write(data)
        sums.append((hashlib.sha256(data).hexdigest(), rel))
    return meta, sums


def _dump_db(path, exe):
    """pg_dump -Fc。先在 REPEATABLE READ 交易匯出快照，pg_dump 用同一個快照（--snapshot）：
    meta.json 的日報數、稽核紀錄最大 id（還原後搬回比它新的紀錄）與備份內容完全一致。"""
    uri, env = _libpq("backup")
    with db.engine.connect() as conn:
        conn = conn.execution_options(isolation_level="REPEATABLE READ")
        with conn.begin():
            snap = conn.execute(text("SELECT pg_export_snapshot()")).scalar()
            row = conn.execute(text(
                "SELECT current_database(), current_setting('server_version'), (SELECT count(*) FROM report), "
                "(SELECT COALESCE(MAX(id), 0) FROM audit_log), (SELECT version_num FROM alembic_version LIMIT 1)")).one()
            r = subprocess.run([exe, "--format=custom", f"--snapshot={snap}", "--file", path, "--dbname", uri],
                               capture_output=True, text=True, env=env)
            if r.returncode:
                raise BackupError(f"pg_dump 失敗：{_tail(r.stderr)}")
    return {"database": row[0], "pg_version": (row[1] or "").split()[0], "reports": row[2], "audit_max_id": row[3],
            "alembic_rev": row[4]}


def _read_sums(path):
    out = {}
    try:
        with open(os.path.join(path, "SHA256SUMS")) as fh:
            for line in fh:
                digest, _, f = line.rstrip("\n").partition("  ")
                out[f.removeprefix("./")] = digest
    except OSError:
        pass
    return out


def _latest_tree(root, exclude="", iid=None):
    """本專案最近一份有 files/ 的備份（增量備份的基準；不沿用其他專案的檔案）。"""
    names = sorted((n for n in os.listdir(root) if NAME_RE.match(n) and n != exclude
                    and os.path.isdir(os.path.join(root, n, "files"))), reverse=True)
    for n in names:
        if owner_of(os.path.join(root, n), iid=iid)[0] in ("own", "legacy"):
            return os.path.join(root, n)
    return None


def _secret_dirs():
    """不能進備份的資料夾（實際路徑）：平台入口的簽章私鑰（DR_PORTAL_KEYS_DIR）。正常安裝時在 /etc/rallydrs/portal/keys，
    不在 instance 底下；這裡是防止設定錯誤時私鑰被複製進備份。"""
    d = current_app.config.get("DR_PORTAL_KEYS_DIR") or os.environ.get("DR_PORTAL_KEYS_DIR") or ""
    return [os.path.realpath(d)] if d else []


def _skip(rel):
    top = rel.split("/", 1)[0]
    return top in EXCLUDE_DIRS or bool(re.search(r"\.db(-wal|-shm|-journal)?$", rel)) or rel.endswith(".lock")


def _snapshot(instance, root, dest, base, stats):
    """instance 資料夾 → dest/files/。base（前一份備份）裡大小、修改時間相同的檔案改用硬連結，不重複佔空間。
    回傳 [(sha256, 相對路徑)]；沿用的檔案直接用前一份記錄的檢查碼。"""
    root_real = os.path.realpath(root)
    secret_dirs = _secret_dirs()
    prev = _read_sums(base) if base else {}
    os.makedirs(os.path.join(dest, "files"), exist_ok=True)  # 沒有任何檔案也要有，才看得出是含檔案的備份
    out = []
    for dirpath, dirnames, filenames in os.walk(instance):
        rel_dir = os.path.relpath(dirpath, instance)
        keep = []
        for d in sorted(dirnames):
            full = os.path.join(dirpath, d)
            rel = os.path.normpath(os.path.join(rel_dir, d))
            real = os.path.realpath(full)
            if os.path.islink(full) or _skip(rel) or real == root_real or real.startswith(root_real + os.sep):
                continue  # 備份位置在 instance 底下時不要備份自己
            if any(real == s or real.startswith(s + os.sep) for s in secret_dirs):
                continue  # 入口的簽章私鑰一律不進備份（D-03：備份外流不能用來簽發進入票）
            keep.append(d)
        dirnames[:] = keep
        for fn in sorted(filenames):
            src = os.path.join(dirpath, fn)
            rel = os.path.normpath(os.path.join(rel_dir, fn))
            if os.path.islink(src) or not os.path.isfile(src) or _skip(rel):
                continue
            dst = os.path.join(dest, "files", rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            st = os.stat(src)
            stats["apparent"] += st.st_size
            old = os.path.join(base, "files", rel) if base else None
            digest = prev.get(f"files/{rel}")
            if old and digest and os.path.isfile(old) and not os.path.islink(old):
                ost = os.stat(old)
                if ost.st_size == st.st_size and int(ost.st_mtime) == int(st.st_mtime):
                    try:
                        os.link(old, dst)
                        stats["linked"] += 1
                        out.append((digest, rel))
                        continue
                    except OSError:  # 檔案系統不支援硬連結：改為複製
                        pass
            h = hashlib.sha256()
            with open(src, "rb") as fi, open(dst, "wb") as fo:
                for chunk in iter(lambda: fi.read(1 << 20), b""):
                    h.update(chunk)
                    fo.write(chunk)
            shutil.copystat(src, dst)
            stats["copied"] += 1
            stats["new"] += st.st_size
            out.append((h.hexdigest(), rel))
    return out


def _size(path):
    """備份的完整大小（含 files/；硬連結共用的檔案也算進去）。"""
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for f in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass
    return total


def disk_usage(root):
    """備份位置實際佔用的磁碟空間（硬連結共用的檔案只算一次）。"""
    seen, total = set(), 0
    for dirpath, _, filenames in os.walk(root):
        for f in filenames:
            try:
                st = os.lstat(os.path.join(dirpath, f))
            except OSError:
                continue
            if (st.st_dev, st.st_ino) not in seen:
                seen.add((st.st_dev, st.st_ino))
                total += st.st_blocks * 512
    return total


def kind_of(path):
    """full = 完整備份；incr = 增量備份；db = v4.42.0 的資料庫快速備份（保留份數與增量備份一起算）。"""
    try:
        with open(os.path.join(path, "meta.json")) as fh:
            k = json.load(fh).get("kind")
        if k in ("full", "incr", "db"):
            return k
    except (OSError, ValueError):
        pass
    if os.path.isfile(os.path.join(path, "instance.tar.gz")) or os.path.isdir(os.path.join(path, "files")):
        return "full"
    return "db"


def _prune(root, keep, protect=(), kind="full"):
    """完整備份、增量備份各自保留最近 keep 份。增量備份用硬連結共用檔案，刪掉任何一份都不影響其他份。
    只刪本專案的備份；其他專案或另一個系統實例的備份一律不動。"""
    group = ("full",) if kind == "full" else ("incr", "db")
    iid = install_id()
    names = sorted(n for n in os.listdir(root) if NAME_RE.match(n) and os.path.isdir(os.path.join(root, n))
                   and owner_of(os.path.join(root, n), iid=iid)[0] in ("own", "legacy")
                   and kind_of(os.path.join(root, n)) in group)
    for n in names[:-keep] if keep > 0 else []:
        if n not in protect:
            shutil.rmtree(os.path.join(root, n), ignore_errors=True)


def path_of(name, allow_other_install=False):
    """本專案備份的路徑。其他專案的備份不能還原、下載或刪除（BackupError）。
    allow_other_install：主機救援（flask restore-backup --other-install）可還原同專案代號、另一個系統實例的備份。"""
    if not NAME_RE.match(name or ""):
        raise BackupError("備份名稱不正確")
    p = os.path.join(sysconf.backup_dir(), name)
    if not os.path.isdir(p):
        raise BackupError(f"找不到備份 {name}")
    kind, why = owner_of(p)
    if kind == "foreign" or (kind == "other_install" and not allow_other_install):
        raise BackupError(f"{name} 是其他專案的備份（{why}），不能操作")
    return p


def _scan():
    """備份位置中所有備份：[(名稱, 路徑, meta, 歸屬, 說明)]，新的在前。"""
    root = sysconf.backup_dir()
    try:
        names = sorted((n for n in os.listdir(root) if NAME_RE.match(n)), reverse=True)
    except OSError:
        return []
    iid = install_id()
    out = []
    for n in names:
        p = os.path.join(root, n)
        if not os.path.isdir(p):
            continue
        meta = _meta(p)
        owner, why = owner_of(p, meta=meta or {}, iid=iid)
        out.append((n, p, meta, owner, why))
    return out


def list_backups():
    """本專案的備份（含 v4 舊備份），新的在前。"""
    out = []
    for n, p, meta, owner, _ in _scan():
        if owner not in ("own", "legacy"):
            continue
        meta = meta or {"trigger": "cli"}  # dailyreport.sh 指令產生的舊備份
        dbn = db_name(p)
        dbf = os.path.join(p, dbn)
        try:
            size = meta["files_bytes"] + os.path.getsize(dbf) if "files_bytes" in meta and os.path.isfile(dbf) \
                else _size(p)
            readable = os.access(dbf, os.R_OK)
        except OSError:
            size, readable = 0, False
        out.append({"name": n, "time": datetime.strptime(n[:15], "%Y%m%d-%H%M%S"), "size": size, "meta": meta,
                    "readable": readable, "has_env": os.path.exists(os.path.join(p, "env")), "kind": kind_of(p),
                    "db_name": dbn, "legacy": owner == "legacy"})
    return out


def skipped_backups():
    """備份位置中不屬於本系統的備份（顯示為「其他專案的備份，已略過」）：[{name, time, reason}]。"""
    return [{"name": n, "time": datetime.strptime(n[:15], "%Y%m%d-%H%M%S"), "reason": why,
             "project": (meta or {}).get("project") or ""}
            for n, p, meta, owner, why in _scan() if owner not in ("own", "legacy")]


def verify(path):
    sums = os.path.join(path, "SHA256SUMS")
    if not os.path.isfile(sums):
        raise BackupError("沒有 SHA256SUMS")
    with open(sums) as fh:
        for line in fh:
            digest, _, f = line.strip().partition("  ")
            f = f.removeprefix("./")
            parts = f.split("/")
            if not f or f.startswith("/") or ".." in parts or ("/" in f and parts[0] not in ("files", PROFILE_TREE)):
                raise BackupError("SHA256SUMS 格式不正確")
            fp = os.path.join(path, f)
            if not os.path.isfile(fp) or _sha256(fp) != digest:
                raise BackupError(f"{f} 檢查碼不符，備份可能已損壞")
    if not os.path.isfile(os.path.join(path, DUMP)) and not os.path.isfile(os.path.join(path, LEGACY_DB)):
        raise BackupError("備份中沒有資料庫")


def _archive_info(path, exe):
    """pg_restore --list：確認備份檔可讀、是本系統的資料庫，而且這台主機的 pg_restore 版本夠新。"""
    r = subprocess.run([exe, "--list", os.path.join(path, DUMP)], capture_output=True, text=True)
    if r.returncode:
        raise BackupError(f"備份中的資料庫無法讀取（pg_restore --list）：{_tail(r.stderr)}")
    m = re.search(r"Dumped by pg_dump version:\s*(\d+)", r.stdout)
    dumped = int(m.group(1)) if m else None
    mine = tool_major(exe)
    if dumped and mine and dumped > mine:
        raise BackupError(f"備份由 pg_dump {dumped} 版產生，這台主機的 pg_restore 是 {mine} 版，無法還原："
                          f"請安裝 postgresql-client-{dumped}")
    if not re.search(r"TABLE public report\b", r.stdout) or not re.search(r"TABLE public alembic_version\b", r.stdout):
        raise BackupError("備份中的資料庫不是本系統的資料庫（沒有 report / alembic_version 資料表）")
    return r.stdout


def audit_max_id(path):
    """備份中稽核紀錄的最大 id：還原後把比它新的紀錄搬回（見 maint）。
    v5 備份記在 meta.json（與 pg_dump 同一個快照）；沒有時從 database.dump 讀；v4 舊備份讀 SQLite。"""
    meta = _meta(path) or {}
    if isinstance(meta.get("audit_max_id"), int):
        return meta["audit_max_id"]
    dump = os.path.join(path, DUMP)
    if os.path.isfile(dump):
        exe = pg_tool("pg_restore", server_major())
        if not exe:
            return 0
        r = subprocess.run([exe, "--data-only", "--table=audit_log", "--file=-", dump], capture_output=True, text=True)
        best, in_copy = 0, False
        for line in r.stdout.splitlines():
            if line.startswith("COPY public.audit_log "):
                in_copy = True
            elif in_copy and line == "\\.":
                in_copy = False
            elif in_copy:
                head = line.split("\t", 1)[0]
                if head.isdigit():
                    best = max(best, int(head))
        return best
    from .sqlite_migrate import ro_uri

    try:
        con = sqlite3.connect(ro_uri(os.path.join(path, LEGACY_DB)), uri=True)
        try:
            return con.execute("SELECT MAX(id) FROM audit_log").fetchone()[0] or 0
        finally:
            con.close()
    except sqlite3.Error:
        return 0


def dump_revision(path, restore_exe=None):
    """備份中資料庫的 Alembic 結構版本：meta.json 的 alembic_rev，沒有時從 database.dump 的 alembic_version 讀取。
    讀不到時為 None。"""
    rev = (_meta(path) or {}).get("alembic_rev")
    if isinstance(rev, str) and rev:
        return rev
    exe = restore_exe or pg_tool("pg_restore", server_major())
    if not exe:
        return None
    r = subprocess.run([exe, "--data-only", "--table=alembic_version", "--file=-", os.path.join(path, DUMP)],
                       capture_output=True, text=True)
    in_copy = False
    for line in r.stdout.splitlines():
        if line.startswith("COPY public.alembic_version "):
            in_copy = True
        elif in_copy and line == "\\.":
            break
        elif in_copy and line.strip():
            return line.split("\t", 1)[0].strip()
    return None


def check_revision(path, restore_exe=None):
    """備份的結構版本必須是這個版本的程式認得的（目前版本或更舊）：較新版本的備份還原後無法升級、服務會拒絕啟動，
    所以在動到資料庫之前就拒絕。"""
    from .dbcheck import script_directory

    rev = dump_revision(path, restore_exe)
    if not rev:
        raise BackupError("讀不到備份中資料庫的結構版本（alembic_version），無法確認能否還原。資料庫沒有任何變更")
    known = {r.revision for r in script_directory().walk_revisions()}
    if rev not in known:
        made_by = (_meta(path) or {}).get("app_version")
        raise BackupError(f"備份的資料庫結構版本 {rev} 不是目前程式認得的版本（備份來自"
                          f"{f' v{made_by}' if made_by else '較新的版本'}）：請先把程式升級到產生備份的版本"
                          "或更新的版本再還原。資料庫沒有任何變更")
    return rev


# ---------------------------------------------------------------- 文件格式設定檔


def backup_profile_id(meta, legacy=False):
    """備份所屬的文件格式設定檔代號（meta.json 的 profile.id）。v5.1.0 以前的備份沒有記錄：專案 cfxd 的備份與
    v4（SQLite）舊備份（v4 只有這一種格式）視為 cfxd；其他為 None（無法確認）。"""
    from .profile import LEGACY_PROFILE

    meta = meta or {}
    prof = meta.get("profile")
    if isinstance(prof, dict) and isinstance(prof.get("id"), str) and prof["id"]:
        return prof["id"]
    if legacy or meta.get("project") == LEGACY_PROFILE:
        return LEGACY_PROFILE
    return None


def check_profile(src_dir, legacy=False):
    """還原前確認備份與目前載入的文件格式設定檔是同一個；不同時 BackupError（在任何變更之前）。
    回傳要提醒的事項（v5.1.0 以前的其他專案備份、備份中的外部設定檔與目前的不同）。"""
    from . import naming
    from .profile import current

    if naming.is_portal():  # 平台入口沒有文件格式設定檔
        return []
    P = current()
    meta = _meta(src_dir) or {}
    bid = backup_profile_id(meta, legacy)
    notes = []
    if bid is None:
        notes.append(f"備份沒有記錄文件格式設定檔（v5.1.0 以前的備份）：還原後資料庫若不是設定檔「{P.id}」的資料，"
                     "服務會拒絕啟動")
    elif bid != P.id:
        raise BackupError(f"備份屬於文件格式設定檔「{bid}」，此專案是「{P.id}」（資料庫沒有任何變更）")
    prof = meta.get("profile") if isinstance(meta.get("profile"), dict) else {}
    tree = os.path.join(src_dir, PROFILE_TREE)
    if os.path.isfile(os.path.join(tree, "profile.toml")) and prof.get("sha256") and prof["sha256"] != P.sha256:
        notes.append(f"備份中的文件格式設定檔（{prof.get('version') or '?'}，{str(prof['sha256'])[:12]}）與目前使用的"
                     f"（{P.version}，{P.sha256[:12]}）不同：目前的設定檔不變；要改用備份中的，請由主機管理員執行 "
                     + naming.host_cmd(f"profile install {tree}"))
    return notes


# ---------------------------------------------------------------- 還原


def _terminate_sql():
    """結束這個資料庫的其他連線（網站、OCR、AI 服務會自動重新連線）。
    只結束有權限結束的（同一個帳號；超級使用者可結束全部），維護背景服務持有單一執行鎖的連線保留。"""
    from .maint import WORKER_LOCK_KEY

    return ("SELECT count(pg_terminate_backend(a.pid)) FROM pg_stat_activity a "
            "WHERE a.datname = current_database() AND a.pid <> pg_backend_pid() AND a.backend_type = 'client backend' "
            "AND (a.usename = current_user OR (SELECT rolsuper FROM pg_roles WHERE rolname = current_user)) "
            "AND a.pid NOT IN (SELECT l.pid FROM pg_locks l WHERE l.locktype = 'advisory' AND l.granted "
            "AND l.database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
            f"AND l.classid = 0 AND l.objid = {int(WORKER_LOCK_KEY)} AND l.objsubid = 1)")


def _upgrade_head(conn):
    """alembic upgrade head（在呼叫端的連線與交易中）。"""
    from alembic import command

    cfg = current_app.extensions["migrate"].migrate.get_config(MIGRATIONS_DIR)
    cfg.attributes["connection"] = conn
    command.upgrade(cfg, "head")


def _restore_dump(src_dir, restore_exe, psql_exe, work):
    """database.dump → 本專案的資料庫，全部在同一個交易：結束其他連線 → 刪除並重建 public schema
    （擁有者為本專案的資料庫帳號）→ 寫入備份內容。任何一步失敗，資料庫維持還原前的內容。"""
    uri, env = _libpq("restore")
    script = os.path.join(work, "restore.sql")
    # 先轉成 SQL 檔：pg_restore 中途失敗時不會把不完整的內容送進交易
    r = subprocess.run([restore_exe, "--no-owner", "--no-privileges", "--file", script,
                        os.path.join(src_dir, DUMP)], capture_output=True, text=True, env=env)
    if r.returncode:
        raise BackupError(f"pg_restore 無法讀取備份：{_tail(r.stderr)}")
    r = subprocess.run([psql_exe, "-X", "-q", "-v", "ON_ERROR_STOP=1", "--single-transaction", "--dbname", uri,
                        "-c", f"SET LOCAL lock_timeout = '{RESTORE_LOCK_TIMEOUT}'",
                        "-c", _terminate_sql(),
                        "-c", "DROP SCHEMA public CASCADE",
                        "-c", "CREATE SCHEMA public",
                        "-f", script], capture_output=True, text=True, env=env)
    if r.returncode:
        raise BackupError(f"還原資料庫失敗，資料庫維持還原前的內容：{_tail(r.stderr)}")
    with db.engine.begin() as conn:  # 備份若是舊版結構，升級到目前程式需要的版本；清除登入中的工作階段
        _upgrade_head(conn)
        _wipe(conn)


def _wipe(conn):
    """還原後所有人都要重新登入：備份裡的工作階段（與進入票、救援連結）不能因還原而復活。"""
    from .security import wipe_after_restore

    n = wipe_after_restore(conn)
    log.info("還原後清除登入中的工作階段 %d 筆", n)


def _restore_sqlite(src_dir):
    """v4（SQLite）舊備份：同一個交易中刪除並重建 public schema、alembic upgrade head、經轉換程式轉入。"""
    from .sqlite_migrate import ConvertError, convert

    lines = []
    with db.engine.connect() as conn:
        with conn.begin():
            conn.execute(text(f"SET LOCAL lock_timeout = '{RESTORE_LOCK_TIMEOUT}'"))
            conn.execute(text(_terminate_sql()))
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
            _upgrade_head(conn)
            try:
                convert(os.path.join(src_dir, LEGACY_DB), echo=lines.append, conn=conn)
            except ConvertError as e:
                raise BackupError(f"舊版（SQLite）備份轉換失敗，資料庫維持還原前的內容：{e}") from None
            _wipe(conn)
    log.warning("還原舊版（SQLite）備份 %s：\n%s", os.path.basename(src_dir), "\n".join(lines))


def restore(name, user=None, allow_other_install=False, notes=None):
    """還原：檢查碼與資料庫檢查 → 自動備份目前資料 → 替換資料庫（單一交易）→ 升級結構 → 解開檔案。
    回傳還原前備份的名稱。不需要停服務：其他服務的連線會被結束，之後自動重新連線並看到還原後的資料。
    install_id（系統實例識別碼）不隨資料換回，還原後本系統的備份仍可辨識。備份位置（backup_dir）也不隨資料換回：
    要還原的備份與還原前備份都在目前的位置；換回舊值（例如 v4 舊備份的 /var/backups/dailyreport，轉換時已搬走）
    會讓之後的備份失敗、備份還原頁也看不到任何備份。
    備份的文件格式設定檔與目前的不同時拒絕（check_profile）；notes（list）收集要提醒的事項。"""
    notes = [] if notes is None else notes
    src_dir = path_of(name, allow_other_install)
    verify(src_dir)
    legacy = db_name(src_dir) == LEGACY_DB
    for n in check_profile(src_dir, legacy):
        log.warning("還原 %s：%s", name, n)
        notes.append(n)
    server = server_major()
    if legacy:
        from .sqlite_migrate import ConvertError, open_source

        try:
            open_source(os.path.join(src_dir, LEGACY_DB)).close()
        except ConvertError as e:
            raise BackupError(f"備份中的資料庫損壞：{e}") from None
    else:
        restore_exe, _ = require_tool("pg_restore", server, "還原")
        psql_exe, _ = require_tool("psql", server, "還原")
        _archive_info(src_dir, restore_exe)
        check_revision(src_dir, restore_exe)
    iid = install_id()
    bdir = sysconf.get("backup_dir") or ""
    pre, _ = create("pre_restore", user, prune=False, mode="incr")
    root = sysconf.backup_dir()
    with _lock(root):
        db.session.remove()
        db.engine.dispose()
        try:
            if legacy:
                _restore_sqlite(src_dir)
            else:
                with tempfile.TemporaryDirectory(dir=root, prefix=".restore-") as work:
                    _restore_dump(src_dir, restore_exe, psql_exe, work)
        except BackupError as e:
            raise BackupError(f"{e}（還原前的資料已備份為 {pre}）") from None
        except Exception as e:  # noqa: BLE001  例如結構升級（alembic）失敗
            log.exception("還原 %s 失敗", name)
            raise BackupError(f"還原資料庫失敗：{str(e)[:300]}。還原前的資料已備份為 {pre}，可用它還原回去") from e
        instance = current_app.instance_path
        tgz = os.path.join(src_dir, "instance.tar.gz")
        tree = os.path.join(src_dir, "files")
        if os.path.isdir(tree):
            for dirpath, _, filenames in os.walk(tree):
                for fn in filenames:
                    src = os.path.join(dirpath, fn)
                    rel = os.path.relpath(src, tree)
                    if os.path.islink(src) or _skip(rel):
                        continue
                    dst = os.path.join(instance, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    tmp = dst + ".restore-tmp"
                    shutil.copy2(src, tmp)  # 一定複製，不可用硬連結（之後改 instance 的檔案不能改到備份）
                    os.replace(tmp, dst)
        elif os.path.isfile(tgz):
            with tarfile.open(tgz, "r:gz") as tar:
                members = [m for m in tar.getmembers()
                           if m.name.startswith("instance/") and not re.search(r"\.db(-wal|-shm)?$", m.name)]
                for m in members:
                    m.name = m.name[len("instance/"):]
                tar.extractall(instance, members=[m for m in members if m.name], filter="data")
        shutil.rmtree(os.path.join(instance, "pdf_cache"), ignore_errors=True)
        os.makedirs(os.path.join(instance, "pdf_cache"), exist_ok=True)
    # 系統實例識別碼與備份位置保留目前的（備份可能來自重新安裝前或轉換前），再補 flask seed 的內容（舊角色轉換等，可重複執行）
    sysconf.put("install_id", iid)
    if (sysconf.get("backup_dir") or "") != bdir:
        sysconf.put("backup_dir", bdir)
    db.session.commit()
    from .profile import ProfileMismatch
    from .seed import run_seed

    try:
        run_seed()
    except ProfileMismatch as e:  # v5.1.0 以前、其他專案的備份：資料已還原，啟動時的綁定檢查會拒絕
        db.session.rollback()
        log.warning("還原 %s 後：%s", name, e)
        notes.append(str(e))
    return pre


def delete(name):
    shutil.rmtree(path_of(name))


def last_backup():
    items = list_backups()
    return items[0] if items else None
