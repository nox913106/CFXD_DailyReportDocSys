#!/usr/bin/env bash
#
# acceptance.sh：v4 → v5 轉換（migrate-legacy --domain）與改用平台入口登入（portal-enable）之後的驗收檢查。
# 只讀：只送 GET / HEAD 請求、讀設定檔、以唯讀交易查稽核紀錄；不變更任何設定、服務或資料。
#   注意：沒有 cookie 的請求本身會被專案記成「疑似異常連線」（來源是執行這支程式的主機 IP，瀏覽器欄位
#   rallydrs-acceptance），這是預期的；--no-doctor 以外 rallydrs doctor 也會照常寫一次健檢結果。
#
# 用法（在主機上，root）：
#   sudo bash acceptance.sh [--domain <網域>] [--project <專案>] [--old-host <舊網址>]… [--resolve <IP>]
#                           [--ip <IPv4>] [--ip-port <連接埠>] [--no-ip] [--no-doctor] [--rows <筆數>]
#   --domain    預設讀 /etc/rallydrs/host.conf 的 DOMAIN
#   --project   預設 cfxd
#   --old-host  舊版網址（301 轉到新網址）；預設讀 /etc/rallydrs/<專案>/install.conf 的 LEGACY_HOSTS
#               （migrate-legacy --no-legacy-host 的主機不保留舊網址：加 --old-host <舊網址> 時確認舊名稱已經
#               不轉到新網址、也不在自簽憑證上）
#   --resolve   不經 DNS，所有名稱都連到這個 IP（curl --resolve）；沒有指定時用 DNS
#   --ip        IP 備援入口的位址；預設讀 /etc/rallydrs/host.conf（IP_ACCESS=1 時的 IP_ADDR），沒有開啟就略過
#   --ip-port   專案的 IP 備援連接埠；預設讀 /etc/rallydrs/<專案>/install.conf 的 IP_PORT
#   --no-ip     不檢查 IP 備援入口
#   --no-doctor 不執行 rallydrs doctor
#   --rows      列出最近幾筆「疑似異常連線」（預設 15）
# 入口的登入頁有限速（同一個來源每分鐘 10 次）：每次驗收只讀兩次（網域與 IP 各一次 /login、/admin），轉址只確認到
# 入口 /go 再轉到登入頁為止；連續執行仍遇到 HTTP 429 時，等 2 分鐘後再執行。
# 結束代碼：0 = 沒有失敗項目（可能有提醒），1 = 有失敗項目
set -uo pipefail
ETC="${RALLYDRS_ROOT:-}/etc/rallydrs"   # 測試時以 RALLYDRS_ROOT 指到暫存資料夾

DOMAIN="" PROJECT="cfxd" OLD_HOSTS=() RESOLVE_IP="" DOCTOR=1 ROWS=15 IP="" IP_PORT="" IP_CHECK=1 OLD_GIVEN=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --project) PROJECT="${2:-}"; shift 2 ;;
    --old-host) OLD_HOSTS+=("${2:-}"); OLD_GIVEN=1; shift 2 ;;
    --resolve) RESOLVE_IP="${2:-}"; shift 2 ;;
    --ip) IP="${2:-}"; shift 2 ;;
    --ip-port) IP_PORT="${2:-}"; shift 2 ;;
    --no-ip) IP_CHECK=0; shift ;;
    --no-doctor) DOCTOR=0; shift ;;
    --rows) ROWS="${2:-15}"; shift 2 ;;
    -h|--help) sed -n '2,28p' "$0"; exit 0 ;;
    *) echo "不認得的選項 $1（--help 查看說明）" >&2; exit 2 ;;
  esac
done
conf_val() { [[ -r "$1" ]] && sed -n "s/^$2=['\"]\{0,1\}\([^'\"]*\).*/\1/p" "$1" | tail -n1; }
[[ -n "$DOMAIN" ]] || DOMAIN="$(conf_val "$ETC/host.conf" DOMAIN)"
DOMAIN="${DOMAIN,,}"; DOMAIN="${DOMAIN%.}"; PROJECT="${PROJECT,,}"
[[ -n "$DOMAIN" ]] || { echo "找不到網域：請加 --domain <網域>（或在主機上以 root 執行，讀 /etc/rallydrs/host.conf）" >&2; exit 2; }
P_CONF="$ETC/$PROJECT/install.conf"
NO_LEGACY="$(conf_val "$P_CONF" NO_LEGACY_HOST)"
if [[ ${#OLD_HOSTS[@]} -eq 0 ]]; then
  lh="$(conf_val "$P_CONF" LEGACY_HOSTS)"
  [[ -n "$lh" ]] && IFS=, read -r -a OLD_HOSTS <<<"$lh"
fi
# IP 備援入口：--ip 優先；否則 host.conf 開啟時用 IP_ADDR
IP_STATE="$(conf_val "$ETC/host.conf" IP_ACCESS)"
if [[ "$IP_CHECK" == 1 && -z "$IP" && "$IP_STATE" == 1 ]]; then IP="$(conf_val "$ETC/host.conf" IP_ADDR)"; fi
[[ "$IP_CHECK" == 1 && -n "$IP" && -z "$IP_PORT" ]] && IP_PORT="$(conf_val "$P_CONF" IP_PORT)"
if [[ -n "$IP" && ! "$IP" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then echo "--ip 必須是 IPv4 位址（例如 192.0.2.10）：$IP" >&2; exit 2; fi
if [[ -n "$IP_PORT" && ! "$IP_PORT" =~ ^[0-9]+$ ]]; then echo "--ip-port 必須是數字：$IP_PORT" >&2; exit 2; fi
PH="$PROJECT.$DOMAIN" PORTAL="https://$DOMAIN"
RAND="zz-accept-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')"
UA="rallydrs-acceptance/1 (curl)"
PASS=0 WARN=0 FAIL=0 LIMITED=0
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
  [[ -n "$CODE" ]] || CODE=000
  [[ "$CODE" == 429 ]] && LIMITED=1
  CC="$(grep -i '^cache-control:' "$hdr" | tr -d '\r' | cut -d' ' -f2- | paste -sd, -)"
  rm -f "$hdr"
}
# gate_check <專案網址> <入口網址> <登入頁>：沒有 cookie → 303 到入口 /go（no-store）→ 入口再 303 到乾淨的登入頁。
# 不讀登入頁本身（入口登入頁有限速；登入頁 200 在「平台入口」與「IP 備援入口」各確認一次）。
# 結果 GOK=1/0、GMSG（說明）；第二步用 probe_fn（probe 或 ip_probe）
gate_check() {
  local url="$1" base="$2" want="$3" bo c1 l1 cc1
  case "$want" in */admin) bo=1 ;; *) bo=0 ;; esac
  "$PROBE_FN" "$url"; c1="$CODE" l1="$LOC" cc1="$CC"
  GOK=0
  if [[ "$c1" == 303 && "$l1" == "$base/go/$PROJECT?"*"bo=$bo"* && "$cc1" == *no-store* ]]; then
    "$PROBE_FN" "$l1"
    if [[ "$CODE" =~ ^30[23]$ && "$LOC" == "$want" ]]; then
      GOK=1 GMSG="303 $base/go/$PROJECT?…bo=$bo（no-store）→ 入口 $CODE $want"
    else
      GMSG="303 $base/go/$PROJECT?…bo=$bo → 入口回應 $CODE ${LOC:-（無 Location）}，應再轉到 $want"
    fi
  else
    GMSG="$c1 ${l1:-（無 Location）}（Cache-Control: ${cc1:-無}），應為 303 到 $base/go/$PROJECT?…bo=$bo、no-store，入口再轉到 $want"
  fi
}

echo "${B}Rally_DailyReportSys 轉換驗收${N}  $(date '+%F %T')  $(hostname)"
echo "  網域 $DOMAIN、專案 $PROJECT（https://$PH/）、入口 $PORTAL/、舊網址 ${OLD_HOSTS[*]:-（無）}"
if [[ "$IP_CHECK" == 1 && -n "$IP" ]]; then echo "  IP 備援入口 https://$IP/、專案 https://$IP:${IP_PORT:-?}/"; fi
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
PROBE_FN=probe
for p in / /login /admin /admin/settings/ /reports/1 /static/style.css /favicon.ico /nosuch; do
  case "$p" in /admin*) want="$PORTAL/admin" ;; *) want="$PORTAL/login" ;; esac
  gate_check "https://$PH$p" "$PORTAL" "$want"
  ((GOK)) && ok "GET $p → $GMSG" || bad "GET $p → $GMSG"
done
# shellcheck disable=SC2046
hdr_xhr="$(curl --noproxy '*' -sk -A "$UA" -o /dev/null --max-time 15 $(res_for "$PH") -H 'X-Requested-With: XMLHttpRequest' -w '%{http_code}' "https://$PH/reports/1" 2>/dev/null)"
[[ "$hdr_xhr" == 429 ]] && LIMITED=1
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
if [[ "$NO_LEGACY" == 1 && "$OLD_GIVEN" == 0 ]]; then
  if [[ ${#OLD_HOSTS[@]} -eq 0 ]]; then ok "依設定不保留舊網址（migrate-legacy --no-legacy-host）：舊名稱不轉址、也不放進自簽憑證（確認舊名稱：加 --old-host <舊網址>）"
  else bad "設定為不保留舊網址，但 install.conf 仍有 LEGACY_HOSTS=${OLD_HOSTS[*]}：sudo rallydrs migrate-legacy --project $PROJECT --no-legacy-host"; OLD_HOSTS=(); fi
elif [[ "$NO_LEGACY" == 1 ]]; then
  # --no-legacy-host 加上 --old-host：確認舊名稱已經不轉到新網址、自簽憑證上也沒有（公司 CA 憑證只提醒）
  TLS_KIND="$(conf_val "$ETC/host.conf" TLS)"
  for h in "${OLD_HOSTS[@]}"; do
    f=""
    [[ -z "$RESOLVE_IP" && -z "$(addr_of "$h")" ]] && f=force
    for u in "https://$h/reports/1" "http://$h/reports"; do
      probe "$u" $f
      if [[ "$CODE" =~ ^30[1278]$ && "$LOC" == "https://$PH/"* ]]; then
        bad "$u → $CODE $LOC：仍轉到新網址，但設定為不保留舊網址（sudo rallydrs migrate-legacy --project $PROJECT --no-legacy-host）"
      else ok "$u → ${CODE/#000/直接斷線（000）}：依設定不保留舊網址，不轉到新網址"; fi
    done
    pem="$(mktemp)"
    echo | timeout 15 openssl s_client -connect "${DOMAIN_IP:-$DOMAIN}:443" -servername "$PH" 2>/dev/null | openssl x509 > "$pem" 2>/dev/null
    if [[ -s "$pem" ]] && openssl x509 -in "$pem" -noout -checkhost "$h" 2>/dev/null | grep -q 'does match'; then
      if [[ "$TLS_KIND" == custom ]]; then warn "公司 CA 憑證仍包含不再使用的舊網址 $h：下次請 CA 重新簽發時拿掉（sudo rallydrs host-tls）"
      else bad "自簽憑證仍包含不再使用的舊網址 $h：sudo rallydrs --project $PROJECT install（重新產生自簽憑證）"; fi
    elif [[ -s "$pem" ]]; then ok "憑證上沒有舊網址 $h"; fi
    rm -f "$pem"
  done
  OLD_HOSTS=()
elif [[ ${#OLD_HOSTS[@]} -eq 0 ]]; then warn "沒有舊網址（install.conf 沒有 LEGACY_HOSTS，也沒有 --old-host）：略過"; fi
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
  # 不是網域、也不是使用中的舊網址的名稱（例如已不使用的舊主機名稱）
  extra=()
  for n in $(openssl x509 -in "$pem" -noout -ext subjectAltName 2>/dev/null | tail -n1 | tr ',' '\n' | sed -n 's/^ *DNS://p'); do
    n="${n,,}"
    [[ "$n" == "$DOMAIN" || "$n" == "*.$DOMAIN" || "$n" == *".$DOMAIN" || "$n" == localhost || " ${OLD_HOSTS[*],,} " == *" $n "* ]] && continue
    extra+=("$n")
  done
  if [[ ${#extra[@]} -gt 0 ]]; then
    warn "憑證還有其他名稱 ${extra[*]}：不再使用的話，自簽憑證執行 sudo rallydrs --project $PROJECT install 會拿掉（只留網域與使用中的舊網址）；公司 CA 憑證請 CA 重新簽發後執行 sudo rallydrs host-tls --cert <檔案> --key <檔案>"
  fi
  end="$(openssl x509 -in "$pem" -noout -enddate | cut -d= -f2)"
  days=$(( ($(date -d "$end" +%s) - $(date +%s)) / 86400 ))
  ((days > 30)) && ok "到期日 $end（剩 $days 天）" || bad "到期日 $end（剩 $days 天）：請更新憑證"
  [[ "$(openssl x509 -in "$pem" -noout -subject | sed 's/^subject=//')" == "$(openssl x509 -in "$pem" -noout -issuer | sed 's/^issuer=//')" ]] \
    && warn "自簽憑證：瀏覽器會警告；正式使用請換成公司 CA 簽發、涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證"
else
  bad "無法從 ${DOMAIN_IP:-$DOMAIN}:443 取得憑證"
fi
rm -f "$pem"

ip_probe() {  # ip_probe <URL> [curl 參數…]：一次請求（不跟隨轉址）→ CODE LOC CC HSTS
  local url="$1" hdr; shift
  hdr="$(mktemp)"
  read -r CODE LOC < <(curl --noproxy '*' -sk -A "$UA" -o /dev/null -D "$hdr" --max-time 15 "$@" \
                         -w '%{http_code} %{redirect_url}\n' "$url" 2>/dev/null || echo "000 ")
  [[ -n "$CODE" ]] || CODE=000
  [[ "$CODE" == 429 ]] && LIMITED=1
  CC="$(grep -i '^cache-control:' "$hdr" | tr -d '\r' | cut -d' ' -f2- | paste -sd, -)"
  HSTS="$(grep -ci '^strict-transport-security:' "$hdr")"
  rm -f "$hdr"
}
ip_cert_check() {  # ip_cert_check <連接埠>：IP 憑證（瀏覽器以 IP 連線時不送 SNI）
  local port="$1" pem end days
  pem="$(mktemp)"
  echo | timeout 15 openssl s_client -connect "$IP:$port" 2>/dev/null | openssl x509 > "$pem" 2>/dev/null
  if [[ -s "$pem" ]]; then
    if openssl x509 -in "$pem" -noout -checkip "$IP" 2>/dev/null | grep -q 'does match'; then
      end="$(openssl x509 -in "$pem" -noout -enddate | cut -d= -f2)"
      days=$(( ($(date -d "$end" +%s) - $(date +%s)) / 86400 ))
      ((days > 30)) && ok "$IP:$port 的憑證涵蓋 IP $IP（到期 $end，剩 $days 天）" \
        || bad "$IP:$port 的憑證剩 $days 天到期：sudo rallydrs ip-access on（會重新產生）"
    else
      bad "$IP:$port 的憑證不包含 IP $IP（$(openssl x509 -in "$pem" -noout -ext subjectAltName 2>/dev/null | tail -n1 | sed 's/^ *//')）：sudo rallydrs ip-access on"
    fi
  else
    bad "無法從 $IP:$port 取得憑證（防火牆或 nginx）：sudo rallydrs doctor"
  fi
  rm -f "$pem"
}

sec "IP 備援入口（DNS 失效時使用 https://IP/）"
if [[ "$IP_CHECK" == 0 ]]; then
  echo "    （--no-ip：略過）"
elif [[ -z "$IP" ]]; then
  if [[ "$IP_STATE" == 0 ]]; then warn "IP 備援入口沒有開啟：DNS 失效時無法連線（開啟：sudo rallydrs ip-access on）"
  else warn "IP 備援入口尚未設定（/etc/rallydrs/host.conf 沒有 IP_ACCESS=1）：sudo rallydrs ip-access on；或加 --ip <IPv4>"; fi
else
  IPP="https://$IP"
  ip_probe "$IPP/login"
  [[ "$CODE" == 200 && "$CC" == *no-store* ]] && ok "$IPP/login → 200（no-store）" || bad "$IPP/login → $CODE（Cache-Control: ${CC:-無}），應為 200、no-store"
  [[ "$HSTS" == 0 ]] && ok "$IPP/ 沒有送 HSTS（IP 用自簽憑證，不能讓瀏覽器記住只能 HTTPS）" || bad "$IPP/login 送了 Strict-Transport-Security：sudo rallydrs ip-access on"
  ip_probe "$IPP/admin"
  [[ "$CODE" == 200 ]] && ok "$IPP/admin → 200" || bad "$IPP/admin → $CODE，應為 200"
  ip_probe "$IPP/"
  [[ "$CODE" =~ ^30[23]$ && "$LOC" == "$IPP/login" ]] && ok "$IPP/ → $CODE $IPP/login" || bad "$IPP/ → $CODE ${LOC:-（無 Location）}，應轉到 $IPP/login"
  ip_probe "http://$IP/login"
  [[ "$CODE" == 301 && "$LOC" == "$IPP/login" ]] && ok "http://$IP/login → 301 https" || bad "http://$IP/login → $CODE ${LOC:-（無 Location）}，應為 301 到 $IPP/login"
  ip_probe "$IPP/" -H "Host: $RAND.invalid"
  [[ "$CODE" == 000 ]] && ok "以其他名稱（Host: $RAND.invalid）連到 $IP:443 → 直接斷線" || bad "Host: $RAND.invalid 連到 $IP:443 → $CODE，應直接斷線（sudo rallydrs ip-access on）"
  ip_cert_check 443
  if [[ -z "$IP_PORT" ]]; then
    bad "專案 $PROJECT 沒有 IP 備援連接埠（install.conf 沒有 IP_PORT）：sudo rallydrs ip-access on"
  else
    IU="https://$IP:$IP_PORT"
    PROBE_FN=ip_probe
    for p in / /login /admin /admin/settings/ /reports/1 /static/style.css /nosuch; do
      case "$p" in /admin*) want="$IPP/admin" ;; *) want="$IPP/login" ;; esac
      gate_check "$IU$p" "$IPP" "$want"
      ((GOK)) && ok "GET $IU$p → $GMSG" || bad "GET $IU$p → $GMSG"
    done
    ip_probe "$IU/reports/1" -H 'X-Requested-With: XMLHttpRequest'
    [[ "$CODE" == 401 ]] && ok "背景請求（XHR）$IU/reports/1 → 401（不轉址）" || bad "背景請求（XHR）$IU/reports/1 → $CODE，應為 401"
    [[ "$HSTS" == 0 ]] && ok "$IU/ 沒有送 HSTS" || bad "$IU/ 送了 Strict-Transport-Security：sudo rallydrs ip-access on"
    ip_probe "http://$IP:$IP_PORT/reports/1"
    [[ "$CODE" =~ ^30[178]$ && "$LOC" == "$IU/reports/1" ]] && ok "http://$IP:$IP_PORT/reports/1 → $CODE https" || bad "http://$IP:$IP_PORT/reports/1 → $CODE ${LOC:-（無 Location）}，應轉到 $IU/reports/1"
    # 同一個 IP 的各連接埠共用 cookie：nginx 只把本專案自己的 cookie 轉給應用程式
    # （/healthz 只回應本機連線：在主機上經 127.0.0.1 連到同一個 nginx 站台）
    body="$(curl --noproxy '*' -sk -A "$UA" --max-time 15 -H 'X-Rallydrs-Doctor: 1' --connect-to "$IP:$IP_PORT:127.0.0.1:$IP_PORT" \
              -b "__Host-rallydrs_portal=x; __Host-rallydrs_zzaccept=x; __Host-rallydrs_${PROJECT}x=x; rallydrs_${PROJECT}=x; __Host-rallydrs_${PROJECT}_seen=1" \
              "$IU/healthz" 2>/dev/null)"
    names="$(python3 -c 'import json, sys; d = json.loads(sys.argv[1]); print(" ".join(d["cookies"]) if "cookies" in d else "?")' "$body" 2>/dev/null || echo "?")"
    if [[ "$names" == "__Host-rallydrs_${PROJECT}_seen" ]]; then ok "cookie 隔離：$IU 只把本專案的 cookie 轉給應用程式（入口、其他專案、同名變形都擋掉）"
    elif [[ "$names" == "?" ]]; then warn "cookie 隔離：無法經由本機檢查 $IU/healthz（請在主機上執行；或看 sudo rallydrs doctor 的「cookie 隔離」）"
    else bad "cookie 隔離：$IU 轉送了 ${names:-（沒有）}，應只有 __Host-rallydrs_${PROJECT}_seen（sudo rallydrs ip-access on 重新產生 nginx 設定）"; fi
    ip_probe "$IU/" -H "Host: $RAND.invalid"
    [[ "$CODE" == 000 ]] && ok "以其他名稱（Host: $RAND.invalid）連到 $IP:$IP_PORT → 直接斷線" || bad "Host: $RAND.invalid 連到 $IP:$IP_PORT → $CODE，應直接斷線"
    ip_cert_check "$IP_PORT"
  fi
fi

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
q_iplogin() {  # IP 備援入口登入（最近 24 小時）
  local db="$1"
  if [[ "$(id -u)" -ne 0 ]] || ! getent passwd "$db" >/dev/null; then return; fi
  ( cd / && runuser -u "$db" -- env PGOPTIONS='-c default_transaction_read_only=on' psql -X -q -At -F' | ' -d "$db" -c \
      "SELECT id, to_char(created_at, 'MM-DD HH24:MI:SS'), left(detail, 220) FROM audit_log
        WHERE action = 'ip_login' AND created_at > now() - interval '24 hours' ORDER BY id DESC LIMIT $((ROWS + 0))" 2>&1 ) | sed 's/^/    /'
}
if [[ "$IP_CHECK" == 1 && -n "$IP" ]]; then
  sec "最近 24 小時的「IP 備援入口登入」（DNS 正常時應該沒有；有的話確認是誰、為什麼）"
  echo "  平台入口："; q_iplogin rallydrs_portal
  echo "  專案 $PROJECT："; q_iplogin "rallydrs_$PROJECT"
fi

sec "結果"
echo "  通過 $PASS、提醒 $WARN、失敗 $FAIL"
((LIMITED)) && echo "  ${Y}有請求被 nginx 限速（HTTP 429）${N}：同一台電腦短時間內送出太多請求（例如連續執行驗收或剛剛登入多次），不是設定錯誤；等 2 分鐘後再執行一次"
((FAIL == 0)) && echo "  ${G}驗收通過${N}$( ((WARN)) && echo "（有 $WARN 個提醒，請看上面的 ! 項目）")" || echo "  ${Rd}有 $FAIL 個失敗項目${N}：依每一項的說明處理後再執行一次"
exit $(( FAIL > 0 ))
