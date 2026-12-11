#!/usr/bin/env bash
#
# acceptance.sh：v4 → v5 轉換（migrate-legacy --domain）與改用平台入口登入（portal-enable）之後的驗收檢查。
# 只讀：只送 GET / HEAD 請求、讀設定檔、以唯讀交易查稽核紀錄；不變更任何設定、服務或資料。
#   注意：沒有 cookie 的請求本身會被專案記成「疑似異常連線」（來源是執行這支程式的主機 IP，瀏覽器欄位
#   rallydrs-acceptance），這是預期的；--no-doctor 以外 rallydrs doctor 也會照常寫一次健檢結果。
#
# 用法（在主機上，root）：
#   sudo bash acceptance.sh [--domain <網域>] [--project <專案>] [--old-host <舊網址>]… [--resolve <IP>]
#                           [--no-doctor] [--rows <筆數>]
#   --domain    預設讀 /etc/rallydrs/host.conf 的 DOMAIN
#   --project   預設 cfxd
#   --old-host  舊版網址（301 轉到新網址）；預設讀 /etc/rallydrs/<專案>/install.conf 的 LEGACY_HOSTS
#   --resolve   不經 DNS，所有名稱都連到這個 IP（curl --resolve）；沒有指定時用 DNS
#   --no-doctor 不執行 rallydrs doctor
#   --rows      列出最近幾筆「疑似異常連線」（預設 15）
# 結束代碼：0 = 沒有失敗項目（可能有提醒），1 = 有失敗項目
set -uo pipefail

DOMAIN="" PROJECT="cfxd" OLD_HOSTS=() RESOLVE_IP="" DOCTOR=1 ROWS=15
while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --project) PROJECT="${2:-}"; shift 2 ;;
    --old-host) OLD_HOSTS+=("${2:-}"); shift 2 ;;
    --resolve) RESOLVE_IP="${2:-}"; shift 2 ;;
    --no-doctor) DOCTOR=0; shift ;;
    --rows) ROWS="${2:-15}"; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "不認得的選項 $1（--help 查看說明）" >&2; exit 2 ;;
  esac
done
conf_val() { [[ -r "$1" ]] && sed -n "s/^$2=['\"]\{0,1\}\([^'\"]*\).*/\1/p" "$1" | tail -n1; }
[[ -n "$DOMAIN" ]] || DOMAIN="$(conf_val /etc/rallydrs/host.conf DOMAIN)"
DOMAIN="${DOMAIN,,}"; DOMAIN="${DOMAIN%.}"; PROJECT="${PROJECT,,}"
[[ -n "$DOMAIN" ]] || { echo "找不到網域：請加 --domain <網域>（或在主機上以 root 執行，讀 /etc/rallydrs/host.conf）" >&2; exit 2; }
if [[ ${#OLD_HOSTS[@]} -eq 0 ]]; then
  lh="$(conf_val "/etc/rallydrs/$PROJECT/install.conf" LEGACY_HOSTS)"
  [[ -n "$lh" ]] && IFS=, read -r -a OLD_HOSTS <<<"$lh"
fi
PH="$PROJECT.$DOMAIN" PORTAL="https://$DOMAIN"
RAND="zz-accept-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')"
UA="rallydrs-acceptance/1 (curl)"
PASS=0 WARN=0 FAIL=0
if [[ -t 1 ]]; then G=$'\e[32m' Y=$'\e[33m' Rd=$'\e[31m' B=$'\e[1m' N=$'\e[0m'; else G="" Y="" Rd="" B="" N=""; fi
ok()   { PASS=$((PASS + 1)); printf '  %s✔%s %s\n' "$G" "$N" "$*"; }
warn() { WARN=$((WARN + 1)); printf '  %s!%s %s\n' "$Y" "$N" "$*"; }
bad()  { FAIL=$((FAIL + 1)); printf '  %s✘%s %s\n' "$Rd" "$N" "$*"; }
sec()  { printf '\n%s%s%s\n' "$B" "$*" "$N"; }

addr_of() { getent ahostsv4 "$1" 2>/dev/null | awk 'NR==1{print $1}'; }
DOMAIN_IP="${RESOLVE_IP:-$(addr_of "$DOMAIN")}"
# curl 的 --resolve：指定 --resolve 時所有名稱都連到該 IP；否則只有「需要」的名稱（未知子網域、DNS 查不到的舊網址）連到入口的位址
res_for() {  # res_for <名稱> [force]
  local h="$1" ip=""
  if [[ -n "$RESOLVE_IP" ]]; then ip="$RESOLVE_IP"
  elif [[ "${2:-}" == force && -n "$DOMAIN_IP" ]]; then ip="$DOMAIN_IP"; fi
  [[ -n "$ip" ]] && printf -- '--resolve %s:443:%s --resolve %s:80:%s ' "$h" "$ip" "$h" "$ip"
}
# probe <URL> [force]：一次請求（不跟隨轉址）→ CODE LOC CC
probe() {
  local url="$1" host hdr
  host="$(sed -E 's#^https?://([^/:]+).*#\1#' <<<"$url")"
  hdr="$(mktemp)"
  # shellcheck disable=SC2046
  read -r CODE LOC < <(curl --noproxy '*' -sk -A "$UA" -o /dev/null -D "$hdr" --max-time 15 $(res_for "$host" "${2:-}") \
                         -w '%{http_code} %{redirect_url}\n' "$url" 2>/dev/null || echo "000 ")
  CC="$(grep -i '^cache-control:' "$hdr" | tr -d '\r' | cut -d' ' -f2- | paste -sd, -)"
  rm -f "$hdr"
}
# follow <URL> [force]：跟隨轉址 → FCODE FURL（轉址鏈上的名稱都依 res_for）
follow() {
  local url="$1" host
  host="$(sed -E 's#^https?://([^/:]+).*#\1#' <<<"$url")"
  # shellcheck disable=SC2046
  read -r FCODE FURL < <(curl --noproxy '*' -sk -A "$UA" -o /dev/null -L --max-redirs 8 --max-time 20 \
                           $(res_for "$host" "${2:-}") $(res_for "$DOMAIN") $(res_for "$PH") \
                           -w '%{http_code} %{url_effective}\n' "$url" 2>/dev/null || echo "000 -")
}

echo "${B}Rally_DailyReportSys 轉換驗收${N}  $(date '+%F %T')  $(hostname)"
echo "  網域 $DOMAIN、專案 $PROJECT（https://$PH/）、入口 $PORTAL/、舊網址 ${OLD_HOSTS[*]:-（無）}"
[[ -n "$RESOLVE_IP" ]] && echo "  不經 DNS：所有名稱連到 $RESOLVE_IP"

sec "DNS"
for n in "$DOMAIN" "$PH"; do
  a="$(getent ahosts "$n" 2>/dev/null | awk '{print $1}' | sort -u | paste -sd' ' -)"
  if [[ -n "$a" ]]; then ok "$n → $a"
  elif [[ -n "$RESOLVE_IP" ]]; then warn "$n 查不到 DNS（本次以 --resolve $RESOLVE_IP 檢查）"
  else bad "$n 查不到 DNS：使用者無法連線，請 DNS 管理員設定"; fi
done
a="$(getent ahosts "$RAND.$DOMAIN" 2>/dev/null | awk '{print $1}' | sort -u | paste -sd' ' -)"
if [[ -n "$a" ]]; then ok "萬用紀錄 *.$DOMAIN（$RAND.$DOMAIN → $a）"
else warn "查不到萬用紀錄 *.$DOMAIN：打錯的專案網址不會轉到入口（下面的未知子網域檢查改用 ${DOMAIN_IP:-入口位址} 測 nginx）"; fi
[[ -n "$DOMAIN_IP" ]] || { bad "無法取得 $DOMAIN 的位址，後面的連線檢查無法進行（可加 --resolve <主機 IP>）"; }

sec "專案網址：沒有入口登入時一律轉到入口（303，不可快取）"
for p in / /login /admin /admin/settings/ /reports/1 /static/style.css /favicon.ico /nosuch; do
  case "$p" in /admin*) want="$PORTAL/admin" bo=1 ;; *) want="$PORTAL/login" bo=0 ;; esac
  probe "https://$PH$p"
  follow "https://$PH$p"
  if [[ "$CODE" == 303 && "$LOC" == "$PORTAL/go/$PROJECT?"*"bo=$bo"* && "$CC" == *no-store* && "$FCODE" == 200 && "$FURL" == "$want" ]]; then
    ok "GET $p → 303 $PORTAL/go/$PROJECT?…bo=$bo（no-store）→ 停在 $want"
  else
    bad "GET $p → $CODE ${LOC:-（無 Location）}（Cache-Control: ${CC:-無}）→ 最後 $FCODE $FURL；應為 303 到 $PORTAL/go/$PROJECT?…bo=$bo、no-store、最後 $want"
  fi
done
# shellcheck disable=SC2046
hdr_xhr="$(curl --noproxy '*' -sk -A "$UA" -o /dev/null --max-time 15 $(res_for "$PH") -H 'X-Requested-With: XMLHttpRequest' -w '%{http_code}' "https://$PH/reports/1" 2>/dev/null)"
[[ "$hdr_xhr" == 401 ]] && ok "背景請求（XHR）/reports/1 → 401（不轉址）" || bad "背景請求（XHR）/reports/1 → $hdr_xhr，應為 401"
probe "http://$PH/reports/1"
[[ "$CODE" == 301 && "$LOC" == "https://$PH/reports/1" ]] && ok "http://$PH/reports/1 → 301 https" || bad "http://$PH/reports/1 → $CODE $LOC，應為 301 到 https://$PH/reports/1"

sec "未知子網域（打錯的專案網址）→ 入口"
probe "https://$RAND.$DOMAIN/foo?q=1" force
[[ "$CODE" == 303 && "$LOC" == "$PORTAL/login" ]] && ok "https://$RAND.$DOMAIN/foo → 303 $PORTAL/login" || bad "https://$RAND.$DOMAIN/foo → $CODE ${LOC:-（無 Location）}，應為 303 $PORTAL/login"
probe "https://$RAND.$DOMAIN/admin/x" force
[[ "$CODE" == 303 && "$LOC" == "$PORTAL/admin" ]] && ok "https://$RAND.$DOMAIN/admin/x → 303 $PORTAL/admin" || bad "https://$RAND.$DOMAIN/admin/x → $CODE ${LOC:-（無 Location）}，應為 303 $PORTAL/admin"
probe "http://$RAND.$DOMAIN/" force
[[ "$CODE" =~ ^30[1-8]$ && "$LOC" == https://* ]] && ok "http://$RAND.$DOMAIN/ → $CODE $LOC" || bad "http://$RAND.$DOMAIN/ → $CODE ${LOC:-（無 Location）}，應轉到 https"

sec "平台入口"
probe "$PORTAL/login"
[[ "$CODE" == 200 && "$CC" == *no-store* ]] && ok "$PORTAL/login → 200（no-store）" || bad "$PORTAL/login → $CODE（Cache-Control: ${CC:-無}），應為 200、no-store"
probe "$PORTAL/admin"
[[ "$CODE" == 200 ]] && ok "$PORTAL/admin → 200" || bad "$PORTAL/admin → $CODE，應為 200"
probe "$PORTAL/"
[[ "$CODE" =~ ^30[23]$ && "$LOC" == "$PORTAL/login" ]] && ok "$PORTAL/ → $CODE $PORTAL/login" || bad "$PORTAL/ → $CODE ${LOC:-（無 Location）}，應轉到 $PORTAL/login"
probe "http://$DOMAIN/"
[[ "$CODE" == 301 && "$LOC" == "$PORTAL/" ]] && ok "http://$DOMAIN/ → 301 https" || bad "http://$DOMAIN/ → $CODE $LOC，應為 301 到 $PORTAL/"

sec "舊網址 → 新網址（301）"
if [[ ${#OLD_HOSTS[@]} -eq 0 ]]; then warn "沒有舊網址（install.conf 沒有 LEGACY_HOSTS，也沒有 --old-host）：略過"; fi
for h in "${OLD_HOSTS[@]}"; do
  f=""
  [[ -z "$RESOLVE_IP" && -z "$(addr_of "$h")" ]] && { f=force; warn "舊網址 $h 查不到 DNS（使用者的書籤會連不上；本次改連 ${DOMAIN_IP:-?} 檢查 nginx）"; }
  for u in "https://$h/" "https://$h/reports/1" "http://$h/reports"; do
    probe "$u" $f
    want="https://$PH/${u#*://"$h"/}"
    [[ "$CODE" == 301 && "$LOC" == "$want" ]] && ok "$u → 301 $want" || bad "$u → $CODE ${LOC:-（無 Location）}，應為 301 $want"
  done
done

sec "HTTPS 憑證"
pem="$(mktemp)"
# shellcheck disable=SC2086
echo | timeout 15 openssl s_client -connect "${DOMAIN_IP:-$DOMAIN}:443" -servername "$PH" 2>/dev/null | openssl x509 > "$pem" 2>/dev/null
if [[ -s "$pem" ]]; then
  echo "    主體：$(openssl x509 -in "$pem" -noout -subject | sed 's/^subject=//')；簽發者：$(openssl x509 -in "$pem" -noout -issuer | sed 's/^issuer=//')"
  echo "    $(openssl x509 -in "$pem" -noout -ext subjectAltName 2>/dev/null | tail -n1 | sed 's/^ *//')"
  for n in "$DOMAIN" "$PH" "$RAND.$DOMAIN"; do
    what="$n"; [[ "$n" == "$RAND.$DOMAIN" ]] && what="*.$DOMAIN（以 $n 檢查）"
    openssl x509 -in "$pem" -noout -checkhost "$n" 2>/dev/null | grep -q 'does match' && ok "憑證涵蓋 $what" || bad "憑證不包含 $what：sudo rallydrs host-tls --cert <檔案> --key <檔案>"
  done
  for h in "${OLD_HOSTS[@]}"; do
    openssl x509 -in "$pem" -noout -checkhost "$h" 2>/dev/null | grep -q 'does match' && ok "憑證涵蓋舊網址 $h" \
      || warn "憑證不包含舊網址 $h：瀏覽器在轉址前會先顯示憑證警告"
  done
  end="$(openssl x509 -in "$pem" -noout -enddate | cut -d= -f2)"
  days=$(( ($(date -d "$end" +%s) - $(date +%s)) / 86400 ))
  ((days > 30)) && ok "到期日 $end（剩 $days 天）" || bad "到期日 $end（剩 $days 天）：請更新憑證"
  [[ "$(openssl x509 -in "$pem" -noout -subject | sed 's/^subject=//')" == "$(openssl x509 -in "$pem" -noout -issuer | sed 's/^issuer=//')" ]] \
    && warn "自簽憑證：瀏覽器會警告；正式使用請換成公司 CA 簽發、涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證"
else
  bad "無法從 ${DOMAIN_IP:-$DOMAIN}:443 取得憑證"
fi
rm -f "$pem"

if [[ "$DOCTOR" == 1 ]]; then
  sec "rallydrs doctor（摘要）"
  if [[ "$(id -u)" -ne 0 ]] || ! command -v rallydrs >/dev/null 2>&1; then
    warn "需要在主機上以 root 執行才能跑 rallydrs doctor（或加 --no-doctor）"
  else
    out="$(rallydrs doctor 2>&1)"; drc=$?
    grep -E '^結果|^  \[|^不是正常|^主機：|^Rally_DailyReportSys 健檢' <<<"$out" | sed 's/^/    /'
    grep -qE '告警 / 危險 / 失敗 [1-9]' <<<"$out" && bad "doctor 有告警 / 危險 / 失敗項目（完整輸出：sudo rallydrs doctor）" \
      || { [[ $drc == 0 ]] && ok "doctor 沒有告警 / 危險 / 失敗項目" || bad "doctor 結束代碼 $drc"; }
  fi
fi

sec "最近的「疑似異常連線」（唯讀查詢；含這支程式剛才的請求，瀏覽器欄位為 rallydrs-acceptance）"
q_rows() {  # q_rows <資料庫與角色>
  local db="$1"
  if [[ "$(id -u)" -ne 0 ]] || ! getent passwd "$db" >/dev/null; then echo "    （略過：需要 root，且主機要有帳號 $db）"; return; fi
  ( cd / && runuser -u "$db" -- env PGOPTIONS='-c default_transaction_read_only=on' psql -X -q -At -F' | ' -d "$db" -c \
      "SELECT id, to_char(created_at, 'MM-DD HH24:MI:SS'), target, left(detail, 220) FROM audit_log
        WHERE action = 'suspicious_access' ORDER BY id DESC LIMIT $((ROWS + 0))" 2>&1 ) | sed 's/^/    /'
}
echo "  專案 $PROJECT（rallydrs_$PROJECT）："; q_rows "rallydrs_$PROJECT"
echo "  平台入口（rallydrs_portal，未知子網域）："; q_rows rallydrs_portal

sec "結果"
echo "  通過 $PASS、提醒 $WARN、失敗 $FAIL"
((FAIL == 0)) && echo "  ${G}驗收通過${N}$( ((WARN)) && echo "（有 $WARN 個提醒，請看上面的 ! 項目）")" || echo "  ${Rd}有 $FAIL 個失敗項目${N}：依每一項的說明處理後再執行一次"
exit $(( FAIL > 0 ))
