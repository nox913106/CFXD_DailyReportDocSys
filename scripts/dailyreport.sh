#!/usr/bin/env bash
#
# 相容用的舊指令（v4 的 scripts/dailyreport.sh）。v5.0.0 起主機管理改用 rallydrs（scripts/rallydrs.sh）：
#
#   新架構主機（/etc/rallydrs，程式在 /opt/rallydrs/<專案>）：
#     sudo bash /opt/rallydrs/<專案>/scripts/dailyreport.sh <指令> [選項]
#       = sudo rallydrs --project <專案> <指令> [選項]
#     install / upgrade / doctor / backup / restore / template / restart / status 都轉給 rallydrs。
#
#   舊版主機（v4，/opt/dailyreport 單一系統、SQLite），尚未轉換：
#     v5 不能直接升級（資料庫改為 PostgreSQL、目錄與服務都改了），這個腳本「不會」自動轉換。
#     舊版的升級（網頁「升級」按鈕或 dailyreport.sh upgrade）抓到 v5 時，會跑到這裡的 _post_upgrade：
#       1. 程式退回最後一版 v4（v4.52.0），重新安裝並重啟舊版服務（與 v4 的升級後步驟完全相同）；
#       2. 在升級記錄與結果中寫明：要在主機執行 sudo rallydrs migrate-legacy --project cfxd --domain <網域>。
#     其他指令也一樣先退回 v4，再交給 v4 的 dailyreport.sh 執行。
#
#   已轉換的舊版主機（migrate-legacy 完成後）：/opt/dailyreport 只保留給 rollback-legacy 用，指令轉給 rallydrs。
#
# 測試用環境變數：RALLYDRS_ROOT（所有主機路徑加上前綴）、DR_LEGACY_PIN（舊版固定的 commit）。
set -euo pipefail
umask 022

# 整個腳本包在 main 裡、最後一行才執行：退回 v4 時 git 會換掉這個檔案，bash 已經讀完全部內容，不受影響。
main() {
  local ROOT="${RALLYDRS_ROOT:-}"
  local DIR; DIR="${DR_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
  local ETC_BASE="$ROOT/etc/rallydrs" OPT_BASE="$ROOT/opt/rallydrs" LIB_BASE="$ROOT/var/lib/rallydrs"
  local LEGACY_ETC="$ROOT/etc/dailyreport" UPGRADE_STATE="$ROOT/var/lib/dailyreport-upgrade"
  # 最後一版 v4（v4.52.0）。舊版主機一律留在這一版，直到 migrate-legacy。
  local PIN="${DR_LEGACY_PIN:-fd995e62117a50cc4cf7024292c5776e42634338}"
  local BOOTSTRAP_URL="https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh"
  local Y R B N
  if [[ -t 1 ]]; then Y=$'\e[33m'; R=$'\e[31m'; B=$'\e[1m'; N=$'\e[0m'; else Y='' R='' B='' N=''; fi
  local cmd="${1:-}"; shift || true

  info() { echo "    $*"; }
  warn() { echo "${Y}[警告]${N} $*" >&2; }
  die() { echo "${R}[錯誤]${N} $*" >&2; exit 1; }

  rallydrs_bin() {  # 主機上的 rallydrs 指令；還沒安裝時用這份程式碼裡的
    if [[ -x "$ROOT/usr/local/sbin/rallydrs" ]]; then echo "$ROOT/usr/local/sbin/rallydrs"
    elif [[ -f "$DIR/scripts/rallydrs.sh" ]]; then echo "$DIR/scripts/rallydrs.sh"
    else die "找不到 rallydrs 指令（/usr/local/sbin/rallydrs）。"; fi
  }
  to_rallydrs() {  # to_rallydrs 專案 指令 [參數…]
    local p="$1" c="$2" bin; shift 2
    case "$c" in
      install|upgrade|_post_upgrade|web-upgrade|doctor|check|backup|restore|template|restart|status) ;;
      apply-tls) die "v5 的 HTTPS 憑證是主機層設定（所有專案共用）：sudo rallydrs host-tls --cert <檔案> --key <檔案>" ;;
      ""|-h|--help|help) sed -n '2,20p' "${BASH_SOURCE[0]}"; exit 0 ;;
      *) die "不認得的指令 $c（請改用 rallydrs --help）" ;;
    esac
    bin="$(rallydrs_bin)"
    echo "${B}dailyreport.sh 已改為 rallydrs：${N}rallydrs --project $p $c $*" >&2
    exec bash "$bin" --project "$p" "$c" "$@"
  }
  snapshot_state() {  # 最近一次舊版轉換：「狀態 專案」；狀態為 none / rolledback / done / partial
    local d st="none" p="" last=""
    for d in "$LIB_BASE"/_legacy-*; do [[ -f "$d/state" ]] && last="$d"; done
    if [[ -n "$last" ]]; then
      st="$(sed -n 's/^STATUS=//p' "$last/state" | tail -n1)"
      p="$(sed -n 's/^PROJECT=//p' "$last/state" | tail -n1)"
      [[ -n "$st" ]] || st=partial
    fi
    echo "$st ${p:-cfxd}"
  }
  notice_text() {
    printf '%s\n' \
      "v5.0.0 起改為多專案架構（PostgreSQL、每個專案獨立的帳號／資料庫／服務／網址），舊版主機不能直接升級，也不會自動轉換。" \
      "這次升級已退回 v4.52.0 並重新啟動舊版服務，資料沒有變更，系統照常可以使用。" \
      "要升級到 v5，請系統管理員在主機執行（會先備份；中途失敗修正後可重跑；可用 rollback-legacy 退回）：" \
      "  sudo rallydrs migrate-legacy --project cfxd --domain <網域>" \
      "（--domain：新網址 https://cfxd.<網域>/ 與平台入口 https://<網域>/ 的網域，DNS 要有 <網域> 與 *.<網域>；沒有指定時用 drs.rallytech.com.tw）" \
      "主機上還沒有 rallydrs 指令，或主機上的 rallydrs 不認得 --domain 時：" \
      "  curl -fsSL $BOOTSTRAP_URL | sudo bash -s -- migrate-legacy --project cfxd --domain <網域>"
  }
  install_rallydrs_cmd() {  # 把 v5 的 rallydrs 指令先放到主機上（只放指令，不轉換、不動服務）
    local src="$DIR/scripts/rallydrs.sh" dst="$ROOT/usr/local/sbin/rallydrs"
    [[ -f "$src" ]] || return 0
    if install -d "$(dirname "$dst")" && install -m 755 "$src" "$dst.tmp" && mv -f "$dst.tmp" "$dst"; then
      info "已安裝 rallydrs 指令（$dst），轉換時使用"
    else
      warn "無法安裝 rallydrs 指令（$dst）"
    fi
  }
  pin_legacy() {  # 程式退回最後一版 v4
    [[ -d "$DIR/.git" ]] || die "$DIR 不是 git 安裝，無法退回 v4。"
    git config --global --add safe.directory "$DIR" 2>/dev/null || true
    if ! git -C "$DIR" cat-file -e "$PIN^{commit}" 2>/dev/null; then
      git -C "$DIR" fetch -q origin "${DR_BRANCH:-main}" || true
      git -C "$DIR" cat-file -e "$PIN^{commit}" 2>/dev/null || die "找不到 v4.52.0（$PIN），無法退回舊版。"
    fi
    if [[ "$(git -C "$DIR" rev-parse HEAD)" != "$(git -C "$DIR" rev-parse "$PIN^{commit}")" ]]; then
      echo "${B}==> 舊版主機：程式退回 v4.52.0（${PIN:0:7}）${N}"
      git -C "$DIR" reset -q --hard "$PIN"
    fi
    grep -q '^cmd_post_upgrade()' "$DIR/scripts/dailyreport.sh" || die "$DIR/scripts/dailyreport.sh 不是 v4 的腳本，無法繼續。"
  }
  schedule_status_notice() {
    # 網頁升級（dailyreport-upgrade.service）結束時，v4 的 web-upgrade 會覆寫 status.json：
    # 交給一個暫時的 systemd 工作，等升級服務結束後把提示寫進升級結果（msg）。
    [[ "${DR_WEB_UPGRADE:-}" == 1 ]] || return 0
    command -v systemd-run >/dev/null 2>&1 || { warn "沒有 systemd-run：升級結果只記在升級記錄"; return 0; }
    local script
    # shellcheck disable=SC2016  # 這段在暫時的工作裡執行，變數由 --setenv 帶入
    script='for i in $(seq 900); do
  s="$(systemctl show -p ActiveState --value dailyreport-upgrade.service 2>/dev/null || true)"
  [[ "$s" == activating || "$s" == active || "$s" == deactivating || "$s" == reloading ]] || break
  sleep 2
done
f="$DR_STATE/status.json"; [[ -f "$f" ]] || exit 0
python3 - "$f" <<"PY"
import json, os, sys
f = sys.argv[1]
with open(f, encoding="utf-8") as fh:
    st = json.load(fh)
st["msg"] = os.environ["DR_NOTICE"]
st["action"] = "sudo rallydrs migrate-legacy --project cfxd --domain <網域>（沒有指定時用 drs.rallytech.com.tw）"
tmp = f + ".tmp"
with open(tmp, "w", encoding="utf-8") as fh:
    json.dump(st, fh, ensure_ascii=False)
s = os.stat(f)
os.chown(tmp, s.st_uid, s.st_gid)
os.chmod(tmp, s.st_mode & 0o777)
os.replace(tmp, f)
PY'
    systemd-run --quiet --no-block --collect --unit "dailyreport-legacy-notice-$(date +%s)" \
      --setenv=DR_STATE="$UPGRADE_STATE" --setenv=DR_NOTICE="$(notice_text | sed 's/^ *//' | paste -sd ' ')" \
      /bin/bash -c "$script" || warn "無法排程升級結果提示：升級結果只記在升級記錄"
  }
  legacy_post_upgrade() {
    install_rallydrs_cmd
    pin_legacy
    # 與 v4 的升級後步驟完全相同：套件、時間同步、venv、資料夾、.env、憑證、nginx、服務重啟、健康檢查、doctor
    local rc=0 line="=================================================================="
    bash "$DIR/scripts/dailyreport.sh" _post_upgrade || rc=$?
    local banner
    if [[ $rc == 0 ]]; then banner="【需要手動轉換】舊版服務已恢復正常（v4.52.0），沒有升級到 v5。"
    else banner="【需要手動轉換】退回 v4.52.0 後的重新安裝有錯誤（代碼 $rc），請看上面的記錄；沒有升級到 v5。"; fi
    banner="$banner"$'\n'"$(notice_text)"
    printf '\n%s\n%s\n%s\n' "$line" "$banner" "$line"
    if command -v logger >/dev/null 2>&1; then logger -t dailyreport-upgrade <<<"$banner" || true; fi
    schedule_status_notice
    # 回傳非 0：網頁顯示「升級失敗，請看下方記錄」並展開記錄（記錄最後就是上面的提示），主機指令也看得出沒有升級
    exit 3
  }

  # ------------------------------------------------------------ 判斷主機的架構
  if [[ "$DIR" == "$OPT_BASE/"* ]]; then
    # 新架構：/opt/rallydrs/<專案>
    local p="${DIR#"$OPT_BASE/"}"; p="${p%%/*}"
    to_rallydrs "$p" "${cmd:-help}" "$@"
  fi
  if [[ -f "$DIR/.env" || -f "$LEGACY_ETC/install.conf" ]]; then
    local st p
    read -r st p < <(snapshot_state)
    case "$st" in
      done|partial)
        # 已轉換（或轉換中）：舊程式只保留給 rollback-legacy，不能再啟動或升級
        if [[ -d "$DIR/.git" && "$(git -C "$DIR" rev-parse HEAD 2>/dev/null)" != "$(git -C "$DIR" rev-parse "$PIN^{commit}" 2>/dev/null)" ]]; then
          git -C "$DIR" reset -q --hard "$PIN" 2>/dev/null || true  # 保持可以退回的 v4 程式
        fi
        if [[ "$st" == partial ]]; then
          die "這台主機的舊版轉換尚未完成：請重跑 sudo rallydrs migrate-legacy --project $p，或用 sudo rallydrs rollback-legacy 退回舊版。"
        fi
        if [[ "$cmd" == _post_upgrade || "$cmd" == web-upgrade ]]; then
          die "這台主機已轉換為 v5（專案 $p）；舊版 $DIR 只保留給 rollback-legacy 用。升級請執行 sudo rallydrs --project $p upgrade。"
        fi
        to_rallydrs "$p" "${cmd:-help}" "$@"
        ;;
    esac
    # 舊版主機（尚未轉換，或已退回舊版）
    [[ "$(id -u)" -eq 0 ]] || die "請用 root 執行（sudo）。"
    case "$cmd" in
      _post_upgrade) legacy_post_upgrade ;;
      *)
        install_rallydrs_cmd
        pin_legacy
        echo "${Y}舊版主機：v5 需要先轉換（sudo rallydrs migrate-legacy --project cfxd --domain <網域>；沒有指定網域時用 drs.rallytech.com.tw），以下用 v4.52.0 執行 ${cmd:-install}${N}" >&2
        exec bash "$DIR/scripts/dailyreport.sh" "$cmd" "$@"
        ;;
    esac
  fi
  # 都不是：新主機請用 rallydrs
  local projs=() f
  for f in "$ETC_BASE"/*/install.conf; do
    [[ -f "$f" ]] || continue
    case "$(basename "$(dirname "$f")")" in portal|www|admin|api|static|host|src) continue ;; esac   # 平台入口不是專案
    projs+=("$(basename "$(dirname "$f")")")
  done
  if [[ ${#projs[@]} -eq 1 && -n "$cmd" ]]; then to_rallydrs "${projs[0]}" "$cmd" "$@"; fi
  cat >&2 <<EOF
dailyreport.sh 是 v4 的舊指令。v5.0.0 起請改用 rallydrs：
  sudo rallydrs --project <專案> install|upgrade|doctor|backup|restore|template|restart|status
  sudo rallydrs list
全新主機一行安裝：
  curl -fsSL $BOOTSTRAP_URL | sudo bash -s -- --project <專案> install
EOF
  [[ -z "$cmd" || "$cmd" == help || "$cmd" == -h || "$cmd" == --help ]] && exit 0
  exit 1
}

main "$@"
