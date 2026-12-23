#!/usr/bin/env bash
# 安裝或更新「格式在版本庫、檢查清單由 CheckList 範本產生」的專案（目前：te）。
# 用法（root）：bash /opt/rallydrs/<任一已升級專案>/scripts/partial-profile.sh <專案> <CheckList.xlsx> [設定檔代號，預設同專案]
#   專案尚未安裝：組合設定檔 → rallydrs install（含放入範本）
#   專案已安裝  ：放入範本 → rallydrs profile install
set -euo pipefail

die() { echo "錯誤：$*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "請用 root 執行"
[[ $# -eq 2 || $# -eq 3 ]] || die "用法：partial-profile.sh <專案> <CheckList.xlsx> [設定檔代號]"
P="$1" XLSX="$2" ID="${3:-$1}"
CODE="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
[[ "$P" =~ ^[a-z][a-z0-9_-]{1,31}$ ]] || die "專案代號格式不正確：$P"
[[ "$ID" =~ ^[a-z][a-z0-9_-]{1,31}$ && -f "$CODE/app/profile/partial/$ID/profile.toml" ]] || die "版本庫沒有部分設定檔：$ID"
[[ -f "$XLSX" ]] || die "找不到 $XLSX"
[[ -x "$CODE/.venv/bin/python" ]] || die "請用已安裝專案裡的這支腳本，例如 /opt/rallydrs/cfxd/scripts/partial-profile.sh"
command -v rallydrs >/dev/null || die "找不到 rallydrs 指令"

# 範本以 nobody 解析，不用 root 讀 Excel 內容
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
install -m 600 "$XLSX" "$work/checklist.xlsx"
chown -R nobody "$work"
runuser -u nobody -- env -i -C "$CODE" PATH=/usr/bin:/bin HOME=/ LANG=C.UTF-8 \
  "$CODE/.venv/bin/python" -I -c 'import sys; sys.path.insert(0, "tools/checklist"); import assemble; print("檢查項目", assemble.assemble(sys.argv[1], sys.argv[2], sys.argv[3]), "項")' \
  "$ID" "$work/checklist.xlsx" "$work/profile" || die "無法從範本產生設定檔，沒有做任何變更"
name="$(python3 -I -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["identity"]["display_name"])' "$work/profile/profile.toml")"

if [[ -f "/etc/rallydrs/$P/install.conf" ]]; then
  rallydrs --project "$P" template "$work/checklist.xlsx"
  rallydrs --project "$P" profile install "$work/profile"
  rallydrs --project "$P" doctor
else
  rallydrs --project "$P" install --profile "$ID" --profile-dir "$work/profile" --template "$work/checklist.xlsx" --name "$name"
fi
