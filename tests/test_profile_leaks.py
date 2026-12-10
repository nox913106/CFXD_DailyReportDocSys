"""專案專屬文字不能寫在程式裡（§6.1）：app/ 下的 .py / .html / .js 不能出現 CFXD、SCADA，
內建的 cfxd 文件格式設定檔（app/profile/builtin/cfxd/）除外。允許的例外逐一列在 ALLOWED。
真實人名（決策 D4）在程式、設定檔、說明文件與測試中都不能出現；公開的 repo 不寫出名字本身，只存雜湊值。"""

import glob
import hashlib
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
EXEMPT_DIR = os.path.join("app", "profile", "builtin", "cfxd") + os.sep
EXTS = (".py", ".html", ".js")
PATTERN = re.compile(r"CFXD|SCADA")
# 決策 D4：範例與提示一律用中性名字（王小明 / 李大華）。不能出現的真實人名：小寫的一個英文字或相鄰兩個英文字（以一個空白連接）的 SHA-256
NAME_HASHES = frozenset({
    "6e33209b8019450f2b2cf8922ffbe6ea37149e66be07577e8fe0bf0261891f94",
    "aa7d6db79db4a2783939875350008bf30eb8686f62b08b9017606fcede74e058",
    "a086026c0e5c2e90e8d9929b8153a06858ec883c899f7ee5e8d9b6a8b13fde93",
    "5b294814b6b7fb0ae9174f3868421e0fb558b2eb27520aa04c3b4ce8b94e09c5",
})
WORD = re.compile(r"[A-Za-z]+")

# (相對路徑, 該行必須包含的文字)：只有這幾行可以出現專案代號
ALLOWED = (
    ("app/ai_providers.py", '"cfxd-ai-key:"'),  # 金鑰加密的 salt：改了會讀不回已加密的金鑰，永遠不由設定檔決定
    ("app/naming.py", "GITHUB_REPO = "),  # GitHub 儲存庫名稱
    ("app/profile/__init__.py", 'LEGACY_PROFILE = "cfxd"'),  # v5.1.0 以前的資料庫一律是 cfxd 格式
)


def _files():
    for base, dirs, files in os.walk(APP):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in sorted(files):
            if f.endswith(EXTS):
                path = os.path.join(base, f)
                rel = os.path.relpath(path, ROOT)
                if not rel.startswith(EXEMPT_DIR):
                    yield rel.replace(os.sep, "/"), path


def _hits(rx):
    out = []
    for rel, path in _files():
        with open(path, encoding="utf-8") as fh:
            for no, line in enumerate(fh, 1):
                if rx.search(line):
                    out.append((rel, no, line.strip()))
    return out


def _allowed(rel, line):
    return any(rel == a and needle in line for a, needle in ALLOWED)


def test_no_project_words_outside_builtin_profile():
    bad = [f"{rel}:{no}: {line}" for rel, no, line in _hits(PATTERN) if not _allowed(rel, line)]
    assert not bad, "專案專屬文字請放進文件格式設定檔：\n" + "\n".join(bad)


def test_allow_list_entries_still_exist():
    """允許清單的每一項都還在（程式改了就把清單一起更新，不要留下過期的例外）。"""
    found = {(rel, needle) for rel, _, line in _hits(re.compile(r"CFXD|SCADA|cfxd")) for a, needle in ALLOWED
             if rel == a and needle in line}
    assert found == set(ALLOWED)


def _has_name(line):
    words = [w.lower() for w in WORD.findall(line)]
    grams = words + [f"{a} {b}" for a, b in zip(words, words[1:])]
    return any(hashlib.sha256(g.encode("utf-8")).hexdigest() in NAME_HASHES for g in grams)


def _name_scan_files():
    """程式（含內建 cfxd 設定檔）、說明文件、TODO、測試（含 golden 的文字檔）與主機腳本。"""
    pats = ["app/**/*.py", "app/**/*.html", "app/**/*.js", "app/**/*.toml", "app/**/*.json", "README.md", "TODO.md",
            "docs/**/*.md", "docs/**/*.html", "tests/**/*.py", "tests/**/*.toml", "tests/**/*.json", "tests/**/*.md",
            "scripts/**/*.sh", "scripts/**/*.py"]
    seen = set()
    for pat in pats:
        for path in sorted(glob.glob(os.path.join(ROOT, pat), recursive=True)):
            if "__pycache__" not in path and path not in seen:
                seen.add(path)
                yield os.path.relpath(path, ROOT).replace(os.sep, "/"), path


def test_no_real_person_names():
    bad = []
    for rel, path in _name_scan_files():
        with open(path, encoding="utf-8", errors="replace") as fh:
            bad += [f"{rel}:{no}" for no, line in enumerate(fh, 1) if _has_name(line)]
    assert not bad, "真實人名請改成中性名字（王小明 / 李大華）：\n" + "\n".join(bad)


def test_name_guard_matches_words_not_substrings(monkeypatch):
    assert not _has_name("王小明 李大華 Document Approved")
    assert not _has_name("")
    fake = {hashlib.sha256(w.encode()).hexdigest() for w in ("sample", "jane roe")}
    monkeypatch.setitem(globals(), "NAME_HASHES", frozenset(fake))
    assert _has_name("by Sample.") and _has_name("代 Jane  Roe 簽核") and _has_name("JANE ROE")
    assert not _has_name("samples") and not _has_name("Jane Doe Roe")


def test_guard_detects_a_hit(tmp_path):
    """守門規則本身有效：一般程式檔中的專案代號會被找出來，允許清單只放行指定的那一行。"""
    assert PATTERN.search('x = "CFXD SLA"') and not _allowed("app/views.py", 'x = "CFXD SLA"')
    assert _allowed("app/naming.py", 'GITHUB_REPO = "owner/CFXD_repo"')
    assert not _allowed("app/naming.py", 'NAME = "CFXD"')
