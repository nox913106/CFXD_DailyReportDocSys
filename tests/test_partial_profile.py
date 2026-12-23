"""部分設定檔（版本庫只放格式）＋ CheckList 範本 → 完整的文件格式設定檔。範本內容全為虛構。"""
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checklist"))

import assemble  # noqa: E402

PARTIAL = ROOT / "app" / "profile" / "partial"


def xlsx(path, profile_dir):
    cfg = tomllib.loads((profile_dir / "profile.toml").read_text(encoding="utf-8"))
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sheet in cfg["sheets"]:
        ws = wb.create_sheet(sheet["workbook_sheet"])
        heads = {2: "No.", 3: "Device Type", 4: "Device Name", 5: "Item", 6: "Status Type", 7: "Location",
                 8: "Description"}
        for col, text in heads.items():
            ws.cell(3, col, text)
        ws.cell(4, 1, "示範分類")
        for col, value in {2: 1, 3: "示範類型", 4: "DEMO-01", 5: "1.1", 6: "狀態", 7: "示範位置",
                           8: "示範說明"}.items():
            ws.cell(4, col, value)
        ws[f"{sheet['columns']['normal']}4"] = False
    wb.save(path)


@pytest.mark.parametrize("pid", sorted(d.name for d in PARTIAL.iterdir() if d.is_dir()))
def test_assemble(tmp_path, pid):
    from app import profile

    source = PARTIAL / pid
    assert not (source / "seed" / "checklist.json").exists(), "設備清冊不能放進版本庫"
    assert pid not in profile.builtin_ids()
    book = tmp_path / "t.xlsx"
    xlsx(book, source)
    out = tmp_path / "out"
    n = assemble.assemble(pid, book, out)
    assert n == len(tomllib.loads((source / "profile.toml").read_text(encoding="utf-8"))["sheets"])
    assert json.loads((out / "assembled.json").read_text()) == {"partial": pid}
    loaded = profile.load_dir(str(out), expect_id=pid, check_perms=False)
    assert loaded.id == pid


def test_unknown_partial(tmp_path):
    for bad in ("nope", "..", "../builtin/cfxd"):
        with pytest.raises(SystemExit):
            assemble.assemble(bad, tmp_path / "t.xlsx", tmp_path / "out")


def test_helper_script_syntax():
    subprocess.run(["bash", "-n", str(ROOT / "scripts" / "partial-profile.sh")], check=True)
