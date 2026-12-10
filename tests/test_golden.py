"""PDF 黃金測試（pytest -m golden）：CFXD 的 PDF 與行為必須與基準版本（tests/golden/cfxd/BASE）完全相同。

- test_synth_deterministic：合成範本與過去日報 Excel 每次產生的位元組相同。
- test_harness_deterministic：目前的程式跑兩次（各自建立資料庫），PDF 與傾印完全相同。
- test_identical_to_base（決定性的關卡）：用 BASE 版程式建立同一個資料庫，BASE 版與目前的程式各產生一次，
  所有 PDF（正規化後）與行為傾印都要相同；另外各自 seed 空資料庫，主檔傾印也要相同。
- test_stored_baseline：環境（套件版本、字型）與記錄基準時相同時，結果要等於 tests/golden/cfxd/ 的記錄。

需要 PostgreSQL、git、BASE commit 與 Carlito 字型；缺少時略過並說明原因。
"""

import datetime as dt
import importlib.util
import json
import os
import shutil
import subprocess
import tarfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLDEN = os.path.join(ROOT, "tests", "golden")
STORED = os.path.join(GOLDEN, "cfxd")

pytestmark = pytest.mark.golden


def _load(name):
    spec = importlib.util.spec_from_file_location(f"golden_{name}", os.path.join(GOLDEN, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


harness = _load("harness")


def _require_pg():
    import psycopg

    try:
        with psycopg.connect(dbname="postgres", host=harness.PG_HOST, connect_timeout=5):
            pass
    except psycopg.Error as e:
        pytest.skip(f"沒有可用的 PostgreSQL：{e}")


def _require_fonts():
    from app.pdf import fonts

    if not any(os.path.exists(os.path.join(d, "Carlito-Regular.ttf")) for d in fonts.SYSTEM_DIRS):
        pytest.skip("沒有 Carlito 字型（fonts-crosextra-carlito）")


def _base_commit():
    path = os.path.join(STORED, "BASE")
    if not os.path.isfile(path):
        pytest.skip("尚未記錄基準（tests/golden/cfxd/BASE）")
    if not shutil.which("git"):
        pytest.skip("沒有 git")
    commit = open(path, encoding="ascii").read().strip()
    r = subprocess.run(["git", "-C", ROOT, "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True)
    if r.returncode != 0:
        pytest.skip(f"這個 git 目錄沒有基準 commit {commit[:12]}（淺層 clone？）")
    return commit


def _fail(tmp, outputs, diffs, what):
    dest = harness.fail_report(os.path.join(str(tmp), "golden-fail"), outputs, diffs)
    pytest.fail(f"{what}：{len(diffs)} 處不同，雙方輸出與 diff_report.txt 在 {dest}\n" + "\n".join(diffs[:30]))


def _run(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except harness.MissingPrerequisite as e:
        pytest.skip(str(e))


@pytest.fixture(scope="module")
def current_run(tmp_path_factory):
    """目前的程式碼：建立資料庫、產生所有 PDF 與傾印（另含空資料庫的主檔傾印）。"""
    _require_pg()
    _require_fonts()
    tmp = tmp_path_factory.mktemp("golden_current")
    out, work = _run(harness.full_run, ROOT, str(tmp))
    return {"out": out, "work": work, "tmp": tmp}


# ---------------------------------------------------------------- 合成範本


SAMPLE_ITEMS = {
    "vm": [{"device_name": "VM-A", "item_no": "1.1", "status_type": "Status", "description": "Check A", "location": ""},
           {"device_name": "VM-A", "item_no": "1.10", "status_type": "Logs", "description": "Check B", "location": ""}],
    "software": [{"device_name": "", "item_no": "1.1", "status_type": "Jobs", "description": "Check C", "location": ""}],
    "physical": [{"device_name": "SW-01", "item_no": "1.1.1", "status_type": "Port", "description": "Check D",
                  "location": "Rack 1"}],
    "pi": [],
}


def test_synth_deterministic(tmp_path):
    synth = _load("synth_template")
    spec = json.loads(json.dumps(synth.CFXD_SPEC))
    spec["items"] = SAMPLE_ITEMS
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    sha_a = synth.build_template(str(a), spec)
    sha_b = synth.build_template(str(b), spec)
    assert sha_a == sha_b and a.read_bytes() == b.read_bytes()
    fill = {"day": dt.date(2026, 11, 15), "author": "Golden Author", "contractor_no": "RT230018-CFXD SLA-RP-000999",
            "alarms": [{"category": "PI", "item": "1.1", "device_name": "H", "description": "d", "reason": "r",
                        "false_alarm": "N", "note": ""}],
            "results": {"vm": {"1.1": ("W", "note")}, "physical": {"1.1.1": (None, None)}}}
    h1 = synth.build_history(str(tmp_path / "h1.xlsx"), spec, fill)
    h2 = synth.build_history(str(tmp_path / "h2.xlsx"), spec, fill)
    assert h1 == h2 and h1 != sha_a

    import openpyxl

    wb = openpyxl.load_workbook(a)
    assert wb.sheetnames == spec["sheet_order"]
    ws = wb["Alarm Summary"]
    assert ws.print_area == "'Alarm Summary'!$A$2:$I$20" and ws.page_setup.scale == 62
    assert ws["F2"].value.startswith('="CFXD-SCA-RLY-DPR-"')
    assert [wb[s["name"]].page_setup.scale for s in spec["check_sheets"]] == [45, 47, 48, 52]
    assert wb["Summary"]._charts and wb["Summary"].page_setup.scale == 53


def test_synth_template_matches_run(current_run):
    """產生器用的範本就是 template_spec.json 重建出來的同一個檔案。"""
    synth = _load("synth_template")
    work = current_run["work"]
    spec = json.load(open(os.path.join(work, "template_spec.json"), encoding="utf-8"))
    sha = synth.build_template(os.path.join(str(current_run["tmp"]), "rebuilt.xlsx"), spec)
    info = json.load(open(os.path.join(work, "scenario.json"), encoding="utf-8"))
    assert sha == info["template_sha256"]
    with open(os.path.join(work, "template.xlsx"), "rb") as fh:
        import hashlib

        assert hashlib.sha256(fh.read()).hexdigest() == sha


# ---------------------------------------------------------------- 產生器


def test_harness_deterministic(current_run, tmp_path):
    out2, _ = _run(harness.full_run, ROOT, str(tmp_path))
    diffs = harness.compare(current_run["out"], out2, extra=True)
    if diffs:
        _fail(tmp_path, {"first": current_run["out"], "second": out2}, diffs, "同一版程式兩次結果不同")


def test_manifest_covers_all_artifacts(current_run):
    manifest = json.load(open(os.path.join(current_run["out"], "pdf_manifest.json"), encoding="utf-8"))
    expect = set()
    for case in ("full", "minimal", "imported", "imported_img", "draft"):
        expect |= {f"preview_{case}", f"cover_{case}"}
        if case != "draft":
            expect.add(f"official_{case}")
        if not case.startswith("imported"):
            expect |= {f"checklist_{case}", f"screenshot_{case}"}
    expect.add("screenshot_imported_img")
    assert set(manifest) == expect
    full = manifest["official_full"]
    assert full["pages"] == len(full["page_stream_sha256"]) and full["pages"] > 50
    beh = os.listdir(os.path.join(current_run["out"], "behaviour"))
    for name in ("docno.json", "import_parse.json", "settings.json", "ai_prompt.md", "required_sheets.json", "seed.json"):
        assert name in beh


def test_identical_to_base(tmp_path):
    """決定性的關卡：BASE 版程式建立資料庫，BASE 版與目前的程式產生的 PDF、傾印、主檔完全相同。"""
    commit = _base_commit()
    _require_pg()
    _require_fonts()
    base = tmp_path / "base"
    base.mkdir()
    arc = tmp_path / "base.tar"
    with open(arc, "wb") as fh:
        subprocess.run(["git", "-C", ROOT, "archive", commit, "app", "migrations", "wsgi.py", "requirements.txt"],
                       stdout=fh, check=True)
    with tarfile.open(arc) as tf:
        tf.extractall(base, filter="data")
    (out_base, _), (out_cur, _) = _run(harness.differential, str(base), [str(base), ROOT], str(tmp_path))
    diffs = harness.compare(out_base, out_cur)
    if diffs:
        _fail(tmp_path, {"base": out_base, "current": out_cur}, diffs, f"與基準版本 {commit[:12]} 不同")


def test_stored_baseline(current_run):
    if not os.path.isfile(os.path.join(STORED, "pdf_manifest.json")):
        pytest.skip("尚未記錄基準（tests/golden/cfxd/）")
    env_now = json.load(open(os.path.join(current_run["out"], "env.json"), encoding="utf-8"))
    env_stored = json.load(open(os.path.join(STORED, "env.json"), encoding="utf-8"))
    if env_now != env_stored:
        pytest.skip("環境不同（字型 / 套件版本），以 test_identical_to_base 為準")
    diffs = harness.compare(STORED, current_run["out"])
    if diffs:
        _fail(current_run["tmp"], {"stored": STORED, "current": current_run["out"]}, diffs, "與記錄的基準不同")
