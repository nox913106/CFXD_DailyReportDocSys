#!/usr/bin/env python3
"""從 CheckList Excel 範本產生文件格式設定檔的 seed/checklist.json。

用法：python tools/checklist/from_xlsx.py <設定檔目錄> <CheckList.xlsx>
      寫入 <設定檔目錄>/seed/checklist.json（已存在時覆寫），再用 python -m app.profile check <設定檔目錄> 檢查。

讀 profile.toml 的 [[sheets]]（key、workbook_sheet、columns.normal）。每張工作表依「No.」開頭的表頭列決定欄位，
表頭文字：No.、Device Type、Device Name、Item、Status Type、Location、Description；「No.」左邊一欄是分類。
  * 沒有 Device Name 的表：Device Type 欄當設備名稱，分類欄當設備類型。
  * 有 Status Type 且有兩個 Item 欄：第一個是群組項目，最後一個是項次。
檢查項目列 = 表頭之後、勾選欄（columns.normal）是 TRUE / FALSE 的列。
超過欄位長度的 Location 改放 sample_note（只留在設定檔，不顯示）。

注意：客戶的設定檔與 Excel 只放在主機或本機的工作目錄，不要提交到版本庫。
"""

import json
import os
import re
import sys
import tomllib

import openpyxl

LOCATION_MAX = 32  # ChecklistItem.location 欄位長度
FIELDS = ("category", "no", "device_type", "group_item", "device_name", "item_no", "location", "status_type",
          "description")


def cell_text(value, cell):
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        decimals = re.fullmatch(r"0\.(0+)", cell.number_format or "")  # 項次 1.10 不能變成 1.1
        return f"{value:.{len(decimals[1])}f}" if decimals else f"{value:.12g}"
    return " ".join(str(value).split())


def merged_values(ws):
    out = {}
    for rng in ws.merged_cells.ranges:
        value = ws.cell(row=rng.min_row, column=rng.min_col).value
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                out[(r, c)] = value
    return out


def header_columns(row):
    """表頭列 → {欄位: 欄號}。"""
    found = {}
    for c in row:
        if c.value not in (None, ""):
            found.setdefault(" ".join(str(c.value).split()).casefold(), []).append(c.column)
    first = {name: cols[0] for name, cols in found.items()}
    out = {"no": first["no."], "category": first["no."] - 1, "status_type": first.get("status type"),
           "location": first.get("location"), "description": first.get("description")}
    items = found.get("item", [])
    out["item_no"] = items[-1] if items else None
    out["group_item"] = items[0] if len(items) > 1 else None
    if "device name" in first:
        out["device_name"], out["device_type"] = first["device name"], first.get("device type")
    else:
        out["device_name"], out["device_type"] = first.get("device type"), out["category"]
    return out


def sheet_items(ws, key, normal_column):
    merged = merged_values(ws)
    normal = openpyxl.utils.column_index_from_string(normal_column)
    columns, items = None, []
    for r in range(1, ws.max_row + 1):
        row = ws[r]
        if any(isinstance(c.value, str) and c.value.strip() == "No." for c in row[:3]):
            columns = header_columns(row)
            continue
        if columns is None or not isinstance(ws.cell(row=r, column=normal).value, bool):
            continue
        item = {"sheet": key, "order": len(items) + 1}
        for field in FIELDS:
            col = columns.get(field)
            cell = ws.cell(row=r, column=col) if col else None
            item[field] = "" if cell is None else cell_text(merged.get((r, col), cell.value), cell)
        item["sample_note"] = ""
        if len(item["location"]) > LOCATION_MAX:
            item["sample_note"], item["location"] = item["location"], ""
        items.append(item)
    return items


def convert(profile_dir, xlsx_path):
    with open(os.path.join(profile_dir, "profile.toml"), "rb") as fh:
        sheets = tomllib.load(fh)["sheets"]
    wb = openpyxl.load_workbook(xlsx_path)
    items = []
    for sheet in sheets:
        name = sheet["workbook_sheet"]
        if name not in wb.sheetnames:
            raise SystemExit(f"Excel 裡沒有工作表「{name}」")
        found = sheet_items(wb[name], sheet["key"], sheet["columns"]["normal"])
        if not found:
            raise SystemExit(f"工作表「{name}」找不到檢查項目（需要「No.」表頭與 TRUE / FALSE 勾選欄）")
        items += found
    return items


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    profile_dir, xlsx_path = argv
    items = convert(profile_dir, xlsx_path)
    target = os.path.join(profile_dir, "seed", "checklist.json")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    counts = {}
    for item in items:
        counts[item["sheet"]] = counts.get(item["sheet"], 0) + 1
    print(f"已寫入 {target}：" + "、".join(f"{k} {n} 項" for k, n in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
