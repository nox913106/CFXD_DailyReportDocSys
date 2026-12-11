#!/usr/bin/env bash
#
# Rally_DailyReportSys：一行安裝 / 升級 / 健檢。不需要先手動 git clone。
#
#   全新主機安裝一個專案（主機層設定 → 平台入口 → 專案安裝，所有資源自動完成）：
#     curl -fsSL https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh \
#       | sudo bash -s -- --project cfxd install
#   分步安裝（AD 與緊急帳號在平台入口設定，選項見 rallydrs --help）：
#     curl -fsSL .../bootstrap.sh | sudo bash -s -- host-setup
#     curl -fsSL .../bootstrap.sh | sudo bash -s -- portal install --platform-group "CN=<群組>,OU=Groups,DC=example,DC=com" \
#         --ldap-url ldaps://dc01.example.internal:636 --ad-domain example.internal --base-dn DC=example,DC=internal
#     curl -fsSL .../bootstrap.sh | sudo bash -s -- --project te install --name "TotalEnergies"
#   其他指令（與主機上的 sudo rallydrs 相同）：
#     curl -fsSL .../bootstrap.sh | sudo bash -s -- --project cfxd upgrade | doctor | backup | status
#     curl -fsSL .../bootstrap.sh | sudo bash -s -- doctor | list | host-setup | host-tls …
#     curl -fsSL .../bootstrap.sh | sudo bash -s -- portal upgrade | status | doctor | import --project <p> …
#
#   舊版主機（v4，/opt/dailyreport）：
#     轉換到 v5：curl -fsSL .../bootstrap.sh | sudo bash -s -- migrate-legacy --project cfxd --domain <網域>
#       （--domain 省略時用 drs.rallytech.com.tw。主機上已有較早放上來的 rallydrs 指令時也用這一行：
#        舊的指令不認得 --domain，會在更新自己之前就停止）
#     轉換前，舊的用法照常可用（v4.52.0）：不帶參數 = 重新安裝、doctor、status、backup；
#     upgrade 不會跨到 v5（會退回 v4.52.0 並提示要先轉換）。
#
# 環境變數：DR_REPO（Git 來源）、DR_BRANCH（預設 main）、DR_DIR（舊版安裝位置，預設 /opt/dailyreport）
set -euo pipefail

ROOT="${RALLYDRS_ROOT:-}"                   # 只給測試用：所有主機路徑加上前綴
LEGACY="${DR_DIR:-$ROOT/opt/dailyreport}"   # v4 的安裝位置
# Git 來源：DR_REPO；沒有指定時，舊版主機沿用它原本的來源
REPO="${DR_REPO:-$(git -C "$LEGACY" remote get-url origin 2>/dev/null || echo "https://github.com/nox913106/CFXD_DailyReportDocSys.git")}"
BRANCH="${DR_BRANCH:-main}"
SRC="$ROOT/opt/rallydrs/_src"               # 主機層的程式來源（rallydrs 指令與服務範本）
SELF_URL="https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh"
RESERVED_CODES="portal www admin api static host src"   # 與 scripts/rallydrs.sh、app/naming.py 相同

# shellcheck disable=SC2154
trap 'rc=$?; [[ $rc -ne 0 ]] && echo -e "\n安裝 / 檢查中斷（代碼 $rc）。修正上面的錯誤後可以直接重跑同一行指令；已完成的步驟不會重做。" >&2' EXIT

if [[ "$(id -u)" -ne 0 ]]; then
  echo "[錯誤] 請用 root 執行：curl ... | sudo bash" >&2
  exit 1
fi

# 第一個不是選項、也不是選項的值的參數就是指令（--project 等選項可以放在前面或後面，
# 例如 migrate-legacy --project cfxd --domain <網域>，或 --domain <網域> migrate-legacy --project cfxd）
# 需要一個值的選項：與 scripts/rallydrs.sh 的 VALUE_OPTS 相同
VALUE_OPTS=" --domain --repo --branch --ntp --name --profile --profile-dir --port --workers --admin-user --ldap-url --ad-domain
 --base-dn --required-group --template --platform-group --import-from --cert --key --days --user --minutes --base --candidate
 --cand --since --limit --ip "
VALUE_OPTS="${VALUE_OPTS//$'\n'/ }"
CMD="" PROJ="" prev=""
for a in "$@"; do
  if [[ "$prev" == --project || "$prev" == -p ]]; then PROJ="$a"; prev=""; continue; fi
  if [[ -n "$prev" ]]; then prev=""; continue; fi   # 選項的值（例如 --domain 後面的網域）
  case "$a" in
    --project|-p) prev="$a" ;;
    --project=*) PROJ="${a#*=}" ;;
    -*) [[ -z "$CMD" && "$VALUE_OPTS" == *" $a "* ]] && prev="$a" ;;
    *) [[ -n "$CMD" ]] || CMD="$a" ;;
  esac
done

# 舊版主機（尚未轉換）：/opt/dailyreport 有 .env，而且最近一次轉換不是「完成」
legacy_active() {
  [[ -f "$LEGACY/.env" && -f "$LEGACY/scripts/dailyreport.sh" ]] || return 1
  local d last=""
  for d in "$ROOT"/var/lib/rallydrs/_legacy-*; do [[ -f "$d/state" ]] && last="$d"; done
  [[ -z "$last" ]] && return 0
  [[ "$(sed -n 's/^STATUS=//p' "$last/state" | tail -n1)" == rolledback ]]
}
migrate_hint() {
  echo "[提示] 這台是舊版主機（v4，$LEGACY）。v5.0.0 起要先轉換才能升級：" >&2
  echo "       curl -fsSL $SELF_URL | sudo bash -s -- migrate-legacy --project cfxd [--domain <網域>]" >&2
  echo "       （--domain：新網址 https://cfxd.<網域>/ 與平台入口 https://<網域>/ 的網域；沒有指定時用 drs.rallytech.com.tw）" >&2
}

if legacy_active && [[ -z "$PROJ" ]]; then
  case "$CMD" in
    ""|install|upgrade|doctor|check|status|backup|restore|template|restart)
      # 舊的用法：交給舊版的 dailyreport.sh（v4.52.0；程式碼不在這裡更新，避免抓到 v5）
      migrate_hint
      [[ -n "$CMD" ]] || set -- install
      exec bash "$LEGACY/scripts/dailyreport.sh" "$@"
      ;;
  esac
fi

if [[ -z "$CMD" ]]; then
  # 還沒有 host.conf（全新主機、v4 主機）時 sed 會失敗：不可讓 set -e / pipefail 在說明印出前就結束
  DOM="$( { sed -n "s/^DOMAIN=['\"]\{0,1\}\([a-z0-9.-]*\).*/\1/p" "$ROOT/etc/rallydrs/host.conf" 2>/dev/null || true; } | tail -n1)"
  cat >&2 <<EOF
[錯誤] 請指定專案與指令，例如：
  curl -fsSL $SELF_URL | sudo bash -s -- --project cfxd install
安裝順序：host-setup → portal install → --project <專案> install（一行安裝會依序自動完成）。
專案代號為 2～16 個小寫英數字、英文字母開頭（不可用 portal www admin api static host src）；
網址為 https://<專案>.${DOM:-<網域>}/，平台入口為 https://${DOM:-<網域>}/$([[ -n "$DOM" ]] || echo "
（網域在第一次安裝時以 --domain <網域> 指定，沒有指定時用 drs.rallytech.com.tw）")
EOF
  exit 1
fi

if ! command -v git >/dev/null 2>&1; then
  echo "[*] 安裝 git…"
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git ca-certificates >/dev/null
fi

# 主機層的程式來源：下載或更新到 origin/$BRANCH（root 擁有，不放本機修改）
if [[ -d "$SRC/.git" ]]; then
  echo "[*] 更新 $SRC 到 origin/$BRANCH…"
  git config --global --add safe.directory "$SRC" 2>/dev/null || true
  git -C "$SRC" remote set-url origin "$REPO"
  git -C "$SRC" fetch -q origin "$BRANCH"
  git -C "$SRC" checkout -q -B "$BRANCH" "origin/$BRANCH"
  git -C "$SRC" reset -q --hard "origin/$BRANCH"
else
  echo "[*] 下載程式：$REPO → $SRC"
  install -d -m 755 "$(dirname "$SRC")"
  git clone -q --branch "$BRANCH" "$REPO" "$SRC"
fi

# v4 的用法（不帶 --project 的 upgrade / status / backup …）：主機上只有一個專案時就是它
if [[ -z "$PROJ" ]]; then
  case "$CMD" in
    upgrade|status|backup|restore|template|restart)
      projs=()
      for f in "$ROOT"/etc/rallydrs/*/install.conf; do
        [[ -f "$f" ]] || continue
        p="$(basename "$(dirname "$f")")"
        [[ " $RESERVED_CODES " == *" $p "* ]] && continue   # 平台入口不是專案
        projs+=("$p")
      done
      if [[ ${#projs[@]} -eq 1 ]]; then PROJ="${projs[0]}"; set -- --project "$PROJ" "$@"; echo "[*] 專案 $PROJ" >&2; fi
      ;;
  esac
fi

if [[ "$CMD" == portal ]]; then
  # 平台入口：rallydrs portal <指令>；第一次安裝時先做主機層設定，程式來源與 bootstrap 相同
  if [[ " $* " == *" install "* ]]; then
    extra=()
    [[ -f "$ROOT/etc/rallydrs/host.conf" ]] || extra+=(--host-setup)
    [[ " $* " == *" --repo "* ]] || extra+=(--repo "$REPO")
    [[ " $* " == *" --branch "* ]] || extra+=(--branch "$BRANCH")
    exec bash "$SRC/scripts/rallydrs.sh" "$@" "${extra[@]}"
  fi
  exec bash "$SRC/scripts/rallydrs.sh" "$@"
fi

if [[ "$CMD" == install ]]; then
  [[ -n "$PROJ" ]] || { echo "[錯誤] install 需要 --project <專案代號>，例如 --project cfxd" >&2; exit 1; }
  # 一行安裝：先做主機層設定（套件、PostgreSQL、nginx 入口頁、憑證、時間同步），再安裝專案
  extra=(--host-setup)
  [[ " $* " == *" --repo "* ]] || extra+=(--repo "$REPO")
  [[ " $* " == *" --branch "* ]] || extra+=(--branch "$BRANCH")
  exec bash "$SRC/scripts/rallydrs.sh" "$@" "${extra[@]}"
fi
exec bash "$SRC/scripts/rallydrs.sh" "$@"
