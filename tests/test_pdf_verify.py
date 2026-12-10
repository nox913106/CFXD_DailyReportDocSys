"""scripts/pdf_verify.py（主機上的新舊版 PDF 比對）。

- 正規化：同樣內容、不同時間產生的 PDF 正規化後相同；長度不變；與 tests/golden/normalize.py 的複本一致。
- run：同一份程式當作新舊兩版，在 golden 資料庫上比對已發出的正式 PDF，「不同 0 份」；
  已發出的檔案被改過時，與已發出 PDF 的比對列為「不同」或「內容已變更」，但不影響程式比對的結果。
- 唯讀：子程序的連線設為唯讀後，INSERT 會失敗。
- 兩版的套件需求不同時拒絕比對（結束代碼 2）。
"""

import importlib.util
import inspect
import io
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "pdf_verify.py")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pv = _load(SCRIPT, "pdf_verify_mod")
norm = _load(os.path.join(ROOT, "tests", "golden", "normalize.py"), "golden_normalize_mod")


def _pdf(text):
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    cv = canvas.Canvas(buf, pagesize=(595.32, 841.92))
    cv.setTitle("Title (with) \\ chars")
    cv.setSubject("CONFIDENTIAL; generated 2026-12-31 13:05:22 UTC+08:00; content SHA-256 " + "ab" * 32)
    cv.drawString(72, 700, text)
    cv.showPage()
    cv.drawString(72, 700, "page two")
    cv.showPage()
    cv.save()
    return buf.getvalue()


def test_normalize_roundtrip():
    a = _pdf("hello")
    time.sleep(1.1)  # 產生時間不同（秒）
    b = _pdf("hello")
    assert a != b
    na, nb = pv.normalize_pdf(a), pv.normalize_pdf(b)
    assert na == nb and len(na) == len(a)
    assert pv.normalize_pdf(na) == na  # 重複正規化不變
    assert b"/CreationDate (D:000000" in na and re.search(rb"/ID\s*\[<0{32}><0{32}>\]", na)
    assert norm.normalize_pdf(a) == na
    # 標題、主旨、頁數、第一個不同的頁（不需要 pypdf）
    assert pv.info_string(a, "Title") == "Title (with) \\ chars"
    assert pv.SUBJECT_RE.search(pv.info_string(a, "Subject"))[2] == "ab" * 32
    assert pv.page_count(na) == 2
    c = pv.normalize_pdf(_pdf("changed"))
    assert pv.first_diff_page(na, c) == 1 and pv.first_diff_page(na, nb) == 0
    with pytest.raises(ValueError):
        pv.normalize_pdf(b"not a pdf")


def test_normalize_copy_in_sync():
    """scripts/pdf_verify.py 不能 import tests/：兩份正規化程式碼必須一字不差。"""
    for name in ("normalize_pdf", "_unescape", "info_string", "_objects", "_stream", "page_streams", "page_count",
                 "first_diff_page"):
        assert inspect.getsource(getattr(pv, name)) == inspect.getsource(getattr(norm, name)), name
    for name in ("DATE_RE", "ID_RE", "OBJ_RE"):
        assert getattr(pv, name).pattern == getattr(norm, name).pattern, name


def test_preflight_refuses_different_requirements(tmp_path):
    base, cand = tmp_path / "base", tmp_path / "cand"
    for d, req in ((base, "a==1\n"), (cand, "a==2\n")):
        (d / "migrations" / "versions").mkdir(parents=True)
        (d / "requirements.txt").write_text(req)
    r = subprocess.run([sys.executable, "-I", SCRIPT, "run", "--base", str(base), "--cand", str(cand),
                        "--out", str(tmp_path / "out")], capture_output=True, text=True)
    assert r.returncode == 2
    assert "兩個版本的套件需求或資料庫結構不同，無法在同一環境比對" in r.stderr
    # 套件需求相同、PDF 圖檔不同
    (base / "requirements.txt").write_text("a==2\n")
    for d, logo in ((base, b"old"), (cand, b"new")):
        (d / "app" / "pdf" / "assets").mkdir(parents=True)
        (d / "app" / "pdf" / "assets" / "logo_word.png").write_bytes(logo)
    r = subprocess.run([sys.executable, "-I", SCRIPT, "run", "--base", str(base), "--cand", str(cand),
                        "--out", str(tmp_path / "out")], capture_output=True, text=True)
    assert r.returncode == 2 and "PDF 圖檔（app/pdf/assets）不同" in r.stderr


def test_read_only_listener_blocks_insert(app):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from app import db

    with app.app_context():
        pv.make_read_only(db.engine)
        assert db.session.execute(text("SELECT count(*) FROM report")).scalar() == 0
        with pytest.raises(DBAPIError, match="read-only transaction"):
            db.session.execute(text("INSERT INTO app_setting (key, value) VALUES ('x', '1')"))
            db.session.commit()
        db.session.rollback()
        # 回復交易之後仍然是唯讀
        assert db.session.execute(text("SHOW default_transaction_read_only")).scalar() == "on"
        db.session.remove()
        db.engine.dispose()


@pytest.mark.golden
def test_run_same_code_reports_no_difference(tmp_path):
    """golden 資料庫：minimal、imported、full 有已發出的正式 PDF。同一份程式碼放在兩個不同目錄當作新舊兩版
    （主機上就是這樣：兩版各自 git archive 到暫存目錄）→ 不同 0 份。
    另外竄改兩份已發出的檔案：minimal 的作者欄（其他不同）、full 的 /Subject 內容雜湊（內容已變更）。"""
    harness = _load(os.path.join(ROOT, "tests", "golden", "harness.py"), "golden_harness_mod")
    import psycopg

    try:
        with psycopg.connect(dbname="postgres", host=harness.PG_HOST, connect_timeout=5):
            pass
    except psycopg.Error as e:
        pytest.skip(f"沒有可用的 PostgreSQL：{e}")
    from app.pdf import fonts

    if not any(os.path.exists(os.path.join(d, "Carlito-Regular.ttf")) for d in fonts.SYSTEM_DIRS):
        pytest.skip("沒有 Carlito 字型")
    name = harness.create_db()
    try:
        url = harness.pg_url(name)
        work = tmp_path / "work"
        harness.run(["--code", ROOT, "--db", url, "--work", str(work), "--build"])
        harness.run(["--code", ROOT, "--db", url, "--work", str(work), "--archive"])
        final = sorted((work / "instance" / "final_pdf").rglob("*.pdf"))
        assert len(final) == 3
        by_name = {p.name: p for p in final}
        minimal = next(p for n, p in by_name.items() if "2026-11-03" in n)
        data = minimal.read_bytes()
        minimal.write_bytes(re.sub(rb"/Author \(([^)]*)\)", lambda m: b"/Author (" + b"X" * len(m.group(1)) + b")",
                                   data, count=1))
        full = next(p for n, p in by_name.items() if "2026-12-31" in n)
        data = full.read_bytes()
        sha = re.search(rb"content SHA-256 ([0-9a-f]{64})", data).group(1)
        full.write_bytes(data.replace(b"content SHA-256 " + sha, b"content SHA-256 " + b"f" * 64, 1))

        env = {k: v for k, v in os.environ.items() if not k.startswith("DR_PROFILE")}
        env.update({
            "TZ": "Asia/Taipei", "DR_NO_DOTENV": "1", "FLASK_DEBUG": "1", "AUTH_MODE": "dev",
            "SECRET_KEY": "golden-golden-golden-golden-golden", "DR_PROJECT": "golden", "DR_PROFILE": "cfxd",
            "DATABASE_URL": url, "DR_INSTANCE_DIR": str(work / "instance"), "UPLOAD_DIR": str(work / "uploads"),
            "FONT_DIR": str(work / "fonts"), "PDF_TEMPLATE_XLSX": str(work / "template.xlsx"),
            "CHECK_MD_DIR": str(work / "check_md"), "DR_BACKUP_DIR": str(work / "backups"),
        })
        base = tmp_path / "base"
        for rel in ("app", "migrations", "wsgi.py", "requirements.txt"):
            src = os.path.join(ROOT, rel)
            if os.path.isdir(src):
                shutil.copytree(src, base / rel, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copyfile(src, base / rel)
        out = tmp_path / "verify"
        # 已發出的 PDF 由 harness 以相對路徑 golden_assets 產生（等同主機上部署目錄的 assets）
        r = subprocess.run([sys.executable, "-I", SCRIPT, "run", "--base", str(base), "--cand", ROOT, "--out", str(out),
                            "--all", "--assets-path", "golden_assets"], capture_output=True, text=True, env=env,
                           timeout=1200, cwd=work)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "新舊程式產生的 PDF：相同 3 份、不同 0 份；與已發出的正式 PDF 相同 1 份、內容已變更 1 份、其他不同 1 份" \
            in r.stdout, r.stdout
        assert "內容或範本在結案後已變更" in r.stdout
        assert not out.exists()  # 產生的 PDF（機密）已刪除

        # 只與已發出的 PDF 比對
        r = subprocess.run([sys.executable, "-I", SCRIPT, "archive", "--cand", ROOT, "--out", str(out), "--limit", "1",
                            "--assets-path", "golden_assets"], capture_output=True, text=True, env=env, timeout=600,
                           cwd=work)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "與已發出的正式 PDF 相同 0 份、內容已變更 1 份、其他不同 0 份" in r.stdout, r.stdout
        # 不指定 --assets-path：logo 路徑字串不同，與已發出的 PDF 不會相同（程式比對不受影響）
        r = subprocess.run([sys.executable, "-I", SCRIPT, "run", "--base", str(base), "--cand", ROOT, "--out", str(out),
                            "--limit", "1"], capture_output=True, text=True, env=env, timeout=600, cwd=work)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "相同 1 份、不同 0 份" in r.stdout, r.stdout
    finally:
        harness.drop_db(name)
