#!/usr/bin/env python3
"""把版本庫裡的「部分設定檔」（app/profile/partial/<代號>/，只有格式，沒有檢查清單）和主機上的
CheckList 範本組合成完整的文件格式設定檔。檢查清單含客戶的設備清冊，不放版本庫。

用法：python tools/checklist/assemble.py <代號> <CheckList.xlsx> <輸出目錄>
輸出目錄得到 profile.toml、seed/ 與 assembled.json（rallydrs upgrade 依它重新組合）。
"""

import json
import shutil
import sys
from pathlib import Path

from from_xlsx import convert

PARTIAL = Path(__file__).resolve().parents[2] / "app" / "profile" / "partial"
MARKER = "assembled.json"


def assemble(profile_id, xlsx, out, partial=PARTIAL):
    source = Path(partial) / profile_id
    if not profile_id.replace("_", "").replace("-", "").isalnum() or not (source / "profile.toml").is_file():
        raise SystemExit(f"版本庫沒有部分設定檔 {profile_id}")
    out = Path(out)
    shutil.copytree(source, out, dirs_exist_ok=True)
    items = convert(str(out), str(xlsx))
    if not items:
        raise SystemExit("範本裡讀不到任何檢查項目，沒有產生設定檔")
    (out / "seed").mkdir(exist_ok=True)
    with open(out / "seed" / "checklist.json", "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(out / MARKER, "w", encoding="utf-8") as fh:
        json.dump({"partial": profile_id}, fh)
        fh.write("\n")
    return len(items)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    print(f"檢查項目 {assemble(*sys.argv[1:])} 項")
