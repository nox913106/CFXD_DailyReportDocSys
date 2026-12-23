#!/usr/bin/env bash
#
# Rally_DailyReportSys 主機管理指令（安裝在 /usr/local/sbin/rallydrs）。
# 一台主機可以放多個專案，每個專案是完全獨立的系統（自己的帳號、資料庫、資料夾、服務、網址）：
#   https://<網域>            平台入口：一次登入、一份帳號清單、各專案的權限與卡片（不含專案資料）
#   https://<專案>.<網域>      專案（例如 cfxd、te）
# 網域在 host-setup --domain 設定（記在 /etc/rallydrs/host.conf，預設 drs.rallytech.com.tw）；DNS 要有 <網域> 與 *.<網域>。
# 安裝順序：host-setup → portal install → 專案 install（一行安裝會依序自動完成）。
#
# 主機層（影響所有專案，只能由主機管理員以 root 執行）：
#   rallydrs host-setup [--ntp <伺服器,…>|none] [--domain <網域>] [--ip <IPv4>|auto] [--no-ip-access]
#                                                                   系統套件、PostgreSQL、nginx 入口頁、時間同步、IP 備援入口
#   rallydrs host-tls --cert <檔案> --key <檔案>                    套用公司 CA 簽發的憑證（<網域> 與 *.<網域>）
#   rallydrs host-tls --self-signed                                 改回自簽憑證
#   rallydrs ip-access on [--ip <IPv4>|auto] | off | status        IP 備援入口（DNS 無法使用時用 IP 連線，平常一直開著）：
#                                                                   https://<IP>/ 平台入口、https://<IP>:<連接埠>/ 各專案
#                                                                   （第一個專案 11443、下一個 12443…）；IP 預設是預設路由的來源位址
#   rallydrs list                                                   列出這台主機上的平台入口與專案
#   rallydrs doctor                                                 檢查主機、平台入口與所有專案
#   rallydrs audit-reconcile [--days 7] [--project <p>]             比對專案接受的進入票都由入口發出
#
# 平台入口（portal；一次登入、帳號與各專案的權限、AD 與登入安全設定都在入口）：
#   rallydrs portal install [選項]           安裝或重新套用設定；--platform-group "<DN>" 平台管理員 AD 群組、
#                                             --import-from <p> 沿用專案的 AD 與登入安全設定、--admin-user <帳號>（預設 platform-admin）、
#                                             --ldap-url / --ad-domain / --base-dn / --required-group、--no-prompt
#   rallydrs portal import --project <p> [--dry-run] [--overwrite] [--emergency-accounts]
#                                            專案的帳號與角色匯入入口；--emergency-accounts 本機緊急帳號也匯入為平台緊急帳號
#   rallydrs portal enroll --project <p> | --all       專案的進入票金鑰與登記資料（install 會自動做）
#   rallydrs portal rotate-key --project <p> | --all   更換進入票金鑰（不必重新啟動，約 2 分鐘）
#   rallydrs portal upgrade | backup | restore <資料夾> | restart | status | doctor
#   rallydrs portal stop | start                       暫停入口（https://<網域>/ 改顯示替代頁）/ 恢復
#   rallydrs portal remove [--purge] [--yes]           移除入口（所有專案都是本機登入時）
#   rallydrs portal rescue-link [--user U] [--admin]   入口的一次性救援登入連結
#   rallydrs portal platform-admin add <帳號> | remove <帳號> | list
#                                            個別指定的平台管理員（AD 帳號；不受平台管理員群組影響）：add 帳號不存在時預先建立、
#                                            remove 只取消個別指定（AD 群組、平台緊急帳號不變）、list 列出所有平台管理員與來源
#   rallydrs portal flask <指令…>                       例如 flask create-admin --username <帳號>（平台緊急帳號）
#
# 專案（--project <代號>，代號為 2～16 個小寫英數字、英文字母開頭）：
#   rallydrs --project <p> install [選項]     安裝或重新套用設定（可重跑，不會覆蓋資料與金鑰）
#   rallydrs --project <p> upgrade            備份 → 更新程式 → 套件 → 資料庫結構升級 → 重啟 → 健檢
#   rallydrs --project <p> doctor             檢查部署結果，失敗項目附修正方式
#   rallydrs --project <p> backup             立即備份（平常由系統設定頁排程）
#   rallydrs --project <p> restore <資料夾>    停止服務後從備份還原（網頁無法開啟時用）
#   rallydrs --project <p> template <xlsx>    放入 CheckList 範本
#   rallydrs --project <p> restart | status
#   rallydrs --project <p> flask <指令…>       以專案帳號執行 flask 指令（例如 flask doctor-json）
#   rallydrs --project <p> portal-enable      改用平台入口登入（先檢查入口、金鑰、內部 API、管理員）
#   rallydrs --project <p> portal-disable     退回本機登入（AD／本機緊急帳號）
#   rallydrs --project <p> rescue-link [--user <帳號>] [--admin] [--minutes N]
#                                             入口無法使用時：一次性的主機救援登入連結（預設 10 分鐘，最多 60）
#
# 文件格式設定檔（文件編號、工作表、封面文字、檢查規則、主檔；只有資料，不含程式）：
#   rallydrs --project <p> profile show                 目前的設定檔（代號、版本、sha256、資料庫綁定）
#   rallydrs --project <p> profile check <目錄>          檢查設定檔目錄（不變更任何東西）
#   rallydrs --project <p> profile install <目錄>        更新客戶自有的設定檔（同一個代號）→ /etc/rallydrs/<p>/profile → 重啟
#   rallydrs --project <p> profile adopt [--profile <代號>] [--profile-dir <目錄>] [--yes]
#                                             還沒有任何日報時：改用另一個設定檔，檢查項目與截圖章節以它的主檔重建
#   rallydrs --project <p> pdf-verify [--base <commit>] [--candidate <版本>] [--since YYYY-MM-DD] [--limit N | --all]
#                                     [--archive-only] [--keep]
#                                             升級前：用新舊兩版程式重新產生已結案日報的正式 PDF 並比對（只讀）
#
# 舊版（v4，/opt/dailyreport 單一系統、SQLite）轉換：
#   rallydrs migrate-legacy --project cfxd [--domain <網域>] [--no-legacy-host] [--ip <IPv4>] [--no-ip-access]
#                                             最後一次備份 → 停舊服務 → 建立專案 → 搬移資料 → SQLite 轉 PostgreSQL
#                                             → 新服務與 nginx → 健檢；中途失敗修正後可直接重跑（網域沿用第一次的）
#                                             --domain 沒有指定時沿用 host.conf，再沒有時用 drs.rallytech.com.tw
#                                             新網址 <專案>.<網域> 查不到 DNS 時不會開始（--skip-dns-check 可略過）
#                                             --no-legacy-host：舊版的主機名稱（舊版 install.conf 的 HOST）不保留、不轉址，
#                                             也不放進憑證（記在 install.conf，重跑、退回後再轉換都沿用；--legacy-host 取消）
#                                             主機上較早放上來的 rallydrs 不認得 --domain 時，改用 bootstrap.sh 那一行執行
#   rallydrs rollback-legacy [--yes]          退回轉換前的舊版（轉換後在新系統的變更不會帶回）
#
# install 選項（都可省略）：
#   --name <顯示名稱>        專案顯示名稱（例如 "CFXD SLA"）
#   --profile <代號>         文件格式設定檔（預設：與專案同名的內建設定檔，例如 cfxd）
#   --profile-dir <目錄>     客戶自有（不公開）的設定檔目錄，複製到 /etc/rallydrs/<專案>/profile（與 --profile 一起用）
#   --port <連接埠>          專案網頁服務的本機連接埠（預設從 8101 起自動分配，不與其他專案重複）
#   --workers <數量>         gunicorn worker 數（預設依 CPU 與記憶體自動決定）
#   --admin-user、--ldap-url、--ad-domain、--base-dn、--required-group：已移到 portal install（AD 與緊急帳號在入口）；
#                            只有還沒安裝平台入口、已經存在的專案（本機登入）才接受
#   --template <CheckList.xlsx>
#   --repo <Git 來源> --branch <分支>
#   --skip-ocr-model         不預先下載 OCR 模型（離線安裝時用，之後再跑 install 補上）
#   --no-prompt              不詢問緊急帳號與密碼（自動化安裝用）
#   --skip-dns-check         <專案>.<網域> 還查不到 DNS 也繼續安裝（預設停止，避免裝好後使用者連不到）
#   --host-setup [--ntp …] [--domain …] [--ip …] [--no-ip-access]
#                            先執行主機層設定（一行安裝用；主機尚未設定時會自動執行）
# 記憶體 / CPU 上限（MEM_WEB、MEM_OCR、MEM_AI、MEM_MAINT、CPU_*）在 /etc/rallydrs/<專案>/install.conf 修改後重跑 install。
set -euo pipefail
umask 022

# ---------------------------------------------------------------- 路徑（RALLYDRS_ROOT 只給測試用：所有主機路徑加上前綴）

ROOT="${RALLYDRS_ROOT:-}"
ETC_BASE="$ROOT/etc/rallydrs"
OPT_BASE="$ROOT/opt/rallydrs"
LIB_BASE="$ROOT/var/lib/rallydrs"
BAK_BASE="$ROOT/var/backups/rallydrs"
SYSTEMD_DIR="$ROOT/etc/systemd/system"
NGINX_DIR="$ROOT/etc/nginx"
PORTAL_DIR="$ROOT/var/www/rallydrs-portal"
LOCK_DIR="$ROOT/run/lock"
SBIN="$ROOT/usr/local/sbin/rallydrs"
HOST_CONF="$ETC_BASE/host.conf"
HOST_SRC="$OPT_BASE/_src"            # 主機層的程式來源（服務範本、rallydrs 指令）；專案代號不可能是 _src
TLS_DIR="$ETC_BASE/tls"
TLS_CERT="$TLS_DIR/cert.pem"
TLS_KEY="$TLS_DIR/key.pem"
TLS_SNIPPET="$NGINX_DIR/snippets/rallydrs-tls.conf"
# IP 備援入口（DNS 無法使用時用 IP 連線）：自己的自簽憑證（只有 IP，與網域的憑證、公司 CA 憑證完全分開）與 nginx 片段（沒有 HSTS）
TLS_IP_CERT="$TLS_DIR/ip-cert.pem"
TLS_IP_KEY="$TLS_DIR/ip-key.pem"
TLS_IP_SNIPPET="$NGINX_DIR/snippets/rallydrs-tls-ip.conf"
IP_PORT_FIRST=11443   # 第一個專案 https://<IP>:11443/，下一個 12443、13443…（每次加 1000）
IP_PORT_STEP=1000
IP_PORT_LAST=65443
# 分配過的 IP 備援連接埠（一行「連接埠 專案代號」，只增不減）：專案的 install.conf 被刪掉後，連接埠也不會分給別的專案
# （IP 上連接埠就是瀏覽器的來源，沿用會讓新專案看到舊專案留在瀏覽器的草稿等資料）；同一個代號重新安裝時拿回原本的連接埠
IP_PORTS_FILE="$ETC_BASE/ip-ports"
IP_CERT_RENEW_DAYS=30   # 自簽憑證（IP 與網域）剩這麼多天以內時，host-setup（網域與 IP）/ ip-access on（IP）重新產生
WILDCARD_PROBE="zz-probe"   # 檢查憑證是否涵蓋 *.$DOMAIN 用的名稱（與 app/tls.py 的 PROBE_PREFIX 相同）
HOST_NGINX="$NGINX_DIR/sites-available/00-rallydrs-host.conf"
LOG_DIR="$ROOT/var/log/rallydrs"
UNKNOWN_LOG="$LOG_DIR/unknown-host.log"   # 未知子網域（*.$DOMAIN 中不是專案也不是入口的名稱）的連線，入口讀入稽核紀錄
LOGROTATE_FILE="$ROOT/etc/logrotate.d/rallydrs"
LEGACY_DIR="${DR_LEGACY_DIR:-$ROOT/opt/dailyreport}"
LEGACY_ETC="$ROOT/etc/dailyreport"
LEGACY_USER=dailyreport
LEGACY_UNITS=(dailyreport dailyreport-ocr dailyreport-ai dailyreport-maint dailyreport-tls.path dailyreport-upgrade.path)
LEGACY_PORT=8000

DEFAULT_DOMAIN="drs.rallytech.com.tw"
DEFAULT_REPO="https://github.com/nox913106/CFXD_DailyReportDocSys.git"
BOOTSTRAP_URL="https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh"
DEFAULT_NTP="time.google.com,time1.google.com,time2.google.com,time3.google.com,time4.google.com"
PROJECT_RE='^[a-z][a-z0-9]{1,15}$'
PORT_FIRST=8101
PORT_LAST=8199
UPLOAD_CEILING_MB=200   # 與 app/sysconf.py 相同；實際上限在系統設定頁設定
KINDS=(web ocr ai maint)
# 平台入口（v5.2.0）：與專案同樣的獨立執行個體 portal（自己的帳號、資料庫、資料夾、服務），網址是 https://$DOMAIN/
RESERVED_CODES="portal www admin api static host src"   # 不能當專案代號（與 app/naming.py 相同）
PORTAL_CODE=portal
PORTAL_ETC="$ETC_BASE/$PORTAL_CODE"
PORTAL_KEYS="$PORTAL_ETC/keys"                # keys/<專案>/<kid>.key（0640 root:rallydrs_portal）與 keys/<專案>/active
PORTAL_REG="$PORTAL_ETC/projects.d"           # projects.d/<專案>.json：專案登記資料（root 寫入，入口只讀）
PORTAL_CLIENT_GROUP=rallydrs_portalc          # 專案的網頁與維護服務以 SupplementaryGroups 取得；/etc/group 中沒有成員
PORTAL_SOCK_DIR="$ROOT/run/rallydrs-portal"
PORTAL_SOCK="$PORTAL_SOCK_DIR/portal.sock"
PORTAL_API_UNIT=rallydrs-portal-api.service
PORTAL_TLS_PATH=rallydrs-tls.path
PORTAL_NGINX="$NGINX_DIR/sites-available/01-rallydrs-portal.conf"   # 排在專案的設定前面；不可叫 rallydrs-portal.conf
TMPFILES="$ROOT/etc/tmpfiles.d/rallydrs-portal.conf"

SELF="$(readlink -f "${BASH_SOURCE[0]}")"
SELF_SRC="$(cd "$(dirname "$SELF")/.." 2>/dev/null && pwd)"

if [[ -t 1 ]]; then G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; B=$'\e[1m'; D=$'\e[2m'; N=$'\e[0m'; else G='' Y='' R='' B='' D='' N=''; fi
step() { echo "${B}==> $*${N}"; }
info() { echo "    $*"; }
warn() { echo "${Y}[警告]${N} $*" >&2; }
die() { echo "${R}[錯誤]${N} $*" >&2; exit 1; }
need_root() { [[ "$(id -u)" -eq 0 ]] || die "請用 root 執行（sudo）。"; }

# ---------------------------------------------------------------- 鎖：主機層一把、每個專案一把（順序固定：先主機再專案）

lock_host() {
  [[ "${RALLYDRS_HOST_LOCKED:-}" == 1 ]] && return 0
  install -d "$LOCK_DIR"
  exec {HOST_LOCK_FD}>"$LOCK_DIR/rallydrs-host.lock"
  flock -w 900 "$HOST_LOCK_FD" || die "另一個主機層作業（host-setup / install / migrate-legacy）正在執行，15 分鐘內沒有結束。"
  export RALLYDRS_HOST_LOCKED=1
}

lock_project() {
  [[ "${RALLYDRS_PROJECT_LOCKED:-}" == "$P" ]] && return 0
  install -d "$LOCK_DIR"
  exec {PROJ_LOCK_FD}>"$LOCK_DIR/rallydrs-$P.lock"
  flock -w 1800 "$PROJ_LOCK_FD" || die "專案 $P 的另一個作業（升級 / 還原 / 安裝）正在執行，30 分鐘內沒有結束。"
  export RALLYDRS_PROJECT_LOCKED="$P"
}

# ---------------------------------------------------------------- 設定檔

load_host_conf() {
  DOMAIN="$DEFAULT_DOMAIN" TLS="" NTP="$DEFAULT_NTP" HOST_REPO="$DEFAULT_REPO" HOST_BRANCH="main"
  # IP 備援入口：IP_ACCESS=1 開啟、0 關閉、空白 = 還沒有設定過（host-setup 時開啟）；IP_ADDR_SET=manual（--ip 指定）或 auto
  IP_ACCESS="" IP_ADDR="" IP_ADDR_SET=""
  # shellcheck disable=SC1090
  [[ -f "$HOST_CONF" ]] && source "$HOST_CONF"
  return 0
}

save_host_conf() {
  install -d -m 755 "$ETC_BASE"
  {
    echo "# 由 rallydrs host-setup / host-tls 產生（主機層設定，所有專案共用）。"
    printf 'DOMAIN=%q\nTLS=%q\nNTP=%q\nHOST_REPO=%q\nHOST_BRANCH=%q\n' "$DOMAIN" "$TLS" "$NTP" "$HOST_REPO" "$HOST_BRANCH"
    echo "# IP 備援入口（sudo rallydrs ip-access on|off|status）：https://<IP>/ 入口、https://<IP>:<連接埠>/ 專案"
    printf 'IP_ACCESS=%q\nIP_ADDR=%q\nIP_ADDR_SET=%q\n' "$IP_ACCESS" "$IP_ADDR" "$IP_ADDR_SET"
  } > "$HOST_CONF.tmp"
  chmod 644 "$HOST_CONF.tmp"
  mv -f "$HOST_CONF.tmp" "$HOST_CONF"
}

# 網域（host-setup / install / portal install / migrate-legacy 的 --domain）：轉成小寫、去掉結尾的點，逐段檢查
# （每段 1～63 個英數字或連字號、不以連字號開頭或結尾；至少兩段；最後一段不是純數字，不能是 IP）。
# 專案網址是 <專案>.<網域>（專案代號最多 16 字元），所以網域最多 236 字元。結果放在 REPLY（不開子程序，die 才會停止）
valid_domain() {  # valid_domain <網域> → REPLY
  local d="${1,,}" label labels
  d="${d%.}"
  REPLY=""
  [[ -n "$d" ]] || die "--domain 不可空白"
  (( ${#d} <= 236 )) || die "--domain '$1' 太長（最多 236 個字元：專案網址 <專案>.<網域> 不可超過 253 個字元）"
  [[ "$d" == *.* ]] || die "--domain '$1' 格式不正確：至少要兩段，例如 drs.example.com.tw"
  IFS=. read -r -a labels <<<"$d"
  [[ "$d" != *..* && "$d" != .* && "$d" != *. ]] || die "--domain '$1' 格式不正確：有空白的段落"
  for label in "${labels[@]}"; do
    [[ "$label" =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]] \
      || die "--domain '$1' 格式不正確：「$label」每一段只能用英數字與連字號（1～63 個字元，不可以連字號開頭或結尾）"
  done
  [[ ! "${labels[-1]}" =~ ^[0-9]+$ ]] || die "--domain '$1' 不是網域名稱（不可用 IP 位址）"
  REPLY="$d"
}

is_reserved() { [[ " $RESERVED_CODES " == *" $1 "* ]]; }

set_project() {
  P="$1"
  [[ "$P" =~ $PROJECT_RE ]] || die "專案代號 '$P' 格式不正確：2～16 個字元，小寫英文字母開頭，只能用小寫英數字（例如 cfxd、te）。"
  if is_reserved "$P" && ! [[ "${ALLOW_PORTAL:-}" == 1 && "$P" == "$PORTAL_CODE" ]]; then
    if [[ "$P" == "$PORTAL_CODE" ]]; then die "portal 是平台入口，請用 sudo rallydrs portal <指令>（rallydrs --help 查看說明）。"; fi
    die "專案代號 '$P' 是保留字（$RESERVED_CODES），請換一個。"
  fi
  P_USER="rallydrs_$P"
  P_DB="rallydrs_$P"
  P_CODE="$OPT_BASE/$P"
  P_VENV="$P_CODE/.venv"
  P_ETC="$ETC_BASE/$P"
  P_ENV="$P_ETC/app.env"
  P_CONF="$P_ETC/install.conf"
  P_PROFILE_DIR="$P_ETC/profile"        # 客戶自有的文件格式設定檔（root:rallydrs_<p>，0750 / 0640）
  P_PROFILE_STAGE="$P_ETC/profile.new"  # 檢查中的新設定檔
  P_PUB="$P_ETC/portal.pub"             # 入口公鑰（root:rallydrs_<p> 0640；不在 app.env、不在備份裡）
  P_LIB="$LIB_BASE/$P"
  P_INST="$P_LIB/instance"
  P_STATE="$P_LIB/upgrade"   # 網頁「升級」的進度與記錄（root 寫入，網頁服務只能讀）
  P_BAK="$BAK_BASE/$P"
  P_TARGET="rallydrs@$P.target"
  if [[ "$P" == "$PORTAL_CODE" ]]; then
    P_KIND=portal
    P_HOSTNAME="$DOMAIN"
    P_NGINX="$PORTAL_NGINX"
    P_KINDS=(web maint)                 # OCR、AI 服務遮蔽（mask）；內部 API 另外處理（PORTAL_API_UNIT）
  else
    P_KIND=project
    P_HOSTNAME="$P.$DOMAIN"
    P_NGINX="$NGINX_DIR/sites-available/rallydrs-$P.conf"
    P_KINDS=("${KINDS[@]}")
  fi
  P_NGINX_LINK="$NGINX_DIR/sites-enabled/$(basename "$P_NGINX")"
  P_UNITS=()
  local k
  for k in "${P_KINDS[@]}"; do P_UNITS+=("rallydrs-$k@$P"); done
}

is_portal_p() { [[ "${P_KIND:-}" == portal ]]; }

load_project_conf() {
  NAME="" PORT="" WORKERS="" ADMIN_USER="sysadmin" REPO="" BRANCH=""
  # 以間接參照（${!k}）讀取
  # shellcheck disable=SC2034
  MEM_WEB="1G" MEM_OCR="1536M" MEM_AI="512M" MEM_MAINT="2G" CPU_WEB="" CPU_OCR="" CPU_AI="" CPU_MAINT=""
  LEGACY_HOSTS="" MIGRATED_FROM="" PROFILE="" PROFILE_DIR="" KIND="" PORTAL_STOPPED="" IP_PORT="" NO_LEGACY_HOST=""
  # shellcheck disable=SC1090
  [[ -f "$P_CONF" ]] && source "$P_CONF"
  return 0
}

save_project_conf() {
  install -d -o root -g "$P_USER" -m 750 "$P_ETC"
  {
    echo "# 由 rallydrs --project $P install 產生；升級時沿用。修改後執行 rallydrs --project $P install 套用。"
    echo "# 記憶體上限（systemd MemoryMax，例如 1G、1536M）與 CPU 上限（CPUQuota，例如 100% = 1 核；空白 = 不限制）"
    local k
    is_portal_p && KIND=portal
    for k in NAME PORT WORKERS ADMIN_USER REPO BRANCH PROFILE PROFILE_DIR MEM_WEB MEM_OCR MEM_AI MEM_MAINT CPU_WEB CPU_OCR CPU_AI CPU_MAINT \
             LEGACY_HOSTS MIGRATED_FROM KIND PORTAL_STOPPED IP_PORT NO_LEGACY_HOST; do
      printf '%s=%q\n' "$k" "${!k}"
    done
  } > "$P_CONF.tmp"
  chmod 600 "$P_CONF.tmp"
  mv -f "$P_CONF.tmp" "$P_CONF"
}

project_installed() { [[ -f "$P_CONF" && -f "$P_ENV" ]]; }
need_project() { project_installed || die "專案 $P 尚未安裝（找不到 $P_CONF）。安裝：sudo rallydrs --project $P install"; }

projects() {  # 這台主機上已安裝的專案代號（不含平台入口與其他保留字）
  local f p
  for f in "$ETC_BASE"/*/install.conf; do
    [[ -f "$f" ]] || continue
    p="$(basename "$(dirname "$f")")"
    [[ "$p" =~ $PROJECT_RE ]] && ! is_reserved "$p" && echo "$p"
  done
  return 0
}

portal_installed() { [[ -f "$PORTAL_ETC/install.conf" && -f "$PORTAL_ETC/app.env" ]]; }
portal_running() {  # 入口已安裝且沒有以 rallydrs portal stop 停止（nginx 由入口回應 $DOMAIN）
  portal_installed && [[ "$(conf_value "$PORTAL_ETC/install.conf" PORTAL_STOPPED)" != 1 ]]
}

instances() {  # 平台入口（已安裝時）在前，然後是各專案
  portal_installed && echo "$PORTAL_CODE"
  projects
}

auth_mode_of() {  # auth_mode_of <專案>：app.env 的 AUTH_MODE（沒有時 ldap）
  local m
  m="$(env_get "$ETC_BASE/$1/app.env" AUTH_MODE)"
  printf '%s' "${m:-ldap}"
}

conf_value() {  # conf_value 檔案 鍵：讀另一個 install.conf 的一個值（在子程序讀取，不影響目前專案的變數）
  [[ -f "$1" ]] || return 0
  # 先清掉目前程序的同名變數（例如目前專案的 IP_PORT、LEGACY_HOSTS）：檔案裡沒有這個鍵時是空白，不是目前專案的值
  # shellcheck disable=SC1090
  ( unset "$2" 2>/dev/null; source "$1" >/dev/null 2>&1; printf '%s' "${!2:-}" )
}

# app.env 與 systemd EnvironmentFile 相同的解析方式（CLI 以服務帳號執行 flask 時用，和服務看到的值一致）
read_envfile() {  # read_envfile 檔案 → 陣列 ENVV（KEY=VALUE）
  ENVV=()
  [[ -f "$1" ]] || return 0
  mapfile -d '' -t ENVV < <(python3 - "$1" <<'PY'
import re, sys
out = sys.stdout.buffer
data = open(sys.argv[1], "rb").read().decode("utf-8", "surrogateescape")
for raw in data.splitlines():
    line = raw.strip()
    if not line or line[0] in "#;" or "=" not in line:
        continue
    k, v = line.split("=", 1)
    k, v = k.strip(), v.strip()
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
        continue
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        q, v = v[0], v[1:-1]
        if q == '"':
            v = re.sub(r"\\(.)", lambda m: "\n" if m.group(1) == "n" else m.group(1), v)
    else:
        v = re.sub(r"\\(.)", r"\1", v)
    out.write((k + "=" + v).encode("utf-8", "surrogateescape") + b"\0")
PY
)
}

env_get() {  # env_get 檔案 鍵：解析後的值（最後一個）
  local kv v=""
  read_envfile "$1"
  for kv in "${ENVV[@]}"; do [[ "$kv" == "$2="* ]] && v="${kv#*=}"; done
  printf '%s' "$v"
}

set_env() {  # set_env 檔案 鍵 值：更新或新增一行（值原樣寫入）
  set_env_line "$1" "$2" "$2=$3"
}

set_env_line() {  # set_env_line 檔案 鍵 整行：以整行取代該鍵（舊版 SECRET_KEY 原樣沿用時用）
  local f="$1" k="$2" line="$3" tmp
  tmp="$(mktemp)"
  K="$k" L="$line" awk 'BEGIN{k=ENVIRON["K"]; l=ENVIRON["L"]; done=0}
    $0 ~ "^[ \t]*"k"[ \t]*=" {if(!done) print l; done=1; next} {print}
    END{if(!done) print l}' "$f" > "$tmp"
  cat "$tmp" > "$f"
  rm -f "$tmp"
}

# ---------------------------------------------------------------- 以專案帳號執行

FLASK_EXTRA_ENV=()
FLASK_TIMEOUT=""
flask_p() {  # 以 rallydrs_<p> 執行 flask，環境變數與 systemd 服務相同（FLASK_TIMEOUT=秒數 可限制執行時間）
  read_envfile "$P_ENV"
  # 專案：與網頁、維護服務相同，加上入口內部 API 的用戶端群組（doctor、portal-sync、rescue-link 要連 socket）
  local ug=(-u "$P_USER")
  if ! is_portal_p && getent group "$PORTAL_CLIENT_GROUP" >/dev/null 2>&1; then ug=(-u "$P_USER" -g "$P_USER" -G "$PORTAL_CLIENT_GROUP"); fi
  ${FLASK_TIMEOUT:+timeout "$FLASK_TIMEOUT"} runuser "${ug[@]}" -- env -i -C "$P_CODE" \
    PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME="$P_LIB" LANG=C.UTF-8 \
    "${ENVV[@]}" DR_PROJECT="$P" SUDO_USER="${SUDO_USER:-root}" "${FLASK_EXTRA_ENV[@]}" "$P_VENV/bin/flask" --app wsgi "$@"
}

flask_in() {  # flask_in <執行個體> flask 參數…：在子程序切換到另一個執行個體（專案或 portal）執行 flask_p
  local who="$1"; shift
  ( ALLOW_PORTAL=1; set_project "$who"; flask_p "$@" )
}
flask_portal() { flask_in "$PORTAL_CODE" "$@"; }

pg_admin() {  # PostgreSQL 超級使用者（本機 postgres 帳號，peer 驗證）
  runuser -u postgres -- env -C / psql -X -q -v ON_ERROR_STOP=1 "$@"
}
psql_q() { pg_admin -d "${2:-postgres}" -tAc "$1"; }

# ---------------------------------------------------------------- 主機層：檢查、套件、時間

preflight() {
  step "檢查主機環境"
  need_root
  [[ -d /run/systemd/system || -n "$ROOT" ]] || die "需要 systemd（容器內請改用完整虛擬機，或以 systemd 為 PID 1 的容器）。"
  # shellcheck disable=SC1091
  . /etc/os-release
  case "${ID}:${VERSION_ID}" in
    ubuntu:24.04|ubuntu:26.04|debian:13) info "作業系統：$PRETTY_NAME" ;;
    *) if [[ "${DR_SKIP_OS_CHECK:-0}" == 1 ]]; then warn "未驗證的作業系統 $PRETTY_NAME（DR_SKIP_OS_CHECK=1）"
       else die "支援 Ubuntu 24.04 / 26.04、Debian 13（需要 Python 3.12 以上），目前是 $PRETTY_NAME。設定 DR_SKIP_OS_CHECK=1 可強制安裝。"; fi ;;
  esac
  case "$(uname -m)" in x86_64|aarch64) ;; *) die "不支援的 CPU 架構 $(uname -m)（需要 x86_64 或 aarch64）。" ;; esac
  local mem disk
  mem=$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo)
  install -d -m 755 "$OPT_BASE"
  disk=$(df -Pm "$OPT_BASE" | awk 'NR==2 {print $4}')
  info "記憶體 ${mem} MB、可用磁碟 ${disk} MB"
  (( mem >= 3800 )) || warn "記憶體少於 4 GB：每個專案的截圖 OCR 約需 1 GB，建議每個專案 2～4 GB。"
  (( disk >= 3000 )) || die "$OPT_BASE 可用空間不足 3 GB。"
}

# apt-get：系統的自動更新（apt-daily、unattended-upgrades）正在使用 apt 時等它結束（最多約 10 分鐘），不會立刻失敗。
# apt-get 沒有預設的等待時間（只有 apt 指令有）；DPkg::Lock::Timeout 只對安裝有效，apt-get update 遇到鎖仍立刻失敗，所以另外重試
apt_get() {
  local i out rc
  for i in $(seq 120); do
    rc=0
    out="$(apt-get -o DPkg::Lock::Timeout=600 "$@" 2>&1)" || rc=$?
    if ((rc)) && grep -qE 'Could not get lock|Unable to lock' <<<"$out"; then
      ((i == 1)) && info "系統的自動更新正在使用 apt，等待結束後繼續（最多約 10 分鐘）…"
      sleep 5
      continue
    fi
    if ((rc)); then printf '%s\n' "$out" >&2; fi
    return "$rc"
  done
  printf '%s\n' "$out" >&2
  return "$rc"
}

install_packages() {
  step "安裝系統套件"
  export DEBIAN_FRONTEND=noninteractive
  apt_get update -qq || die "apt-get update 失敗（見上方訊息；檢查網路或 https_proxy）。"
  apt_get install -y -qq --no-install-recommends \
    python3 python3-venv python3-pip nginx postgresql postgresql-client git curl ca-certificates openssl rsync iproute2 logrotate \
    sqlite3 fontconfig fonts-crosextra-carlito fonts-liberation fonts-dejavu-core fonts-wqy-zenhei \
    libgl1 libglib2.0-0 libgomp1 || die "安裝系統套件失敗（見上方訊息）。"
  local py
  py=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || die "需要 Python 3.12 以上，目前是 $py。"
  info "Python $py、nginx $(nginx -v 2>&1 | sed 's/.*\///')、$(psql --version 2>/dev/null | head -n1)"
}

# 截圖日期檢查依賴正確的系統時間：優先使用指定的時間伺服器（預設 Google），原本的伺服器保留當備援
setup_ntp() {
  step "時間同步"
  if [[ "$NTP" == none ]]; then info "略過（--ntp none）"; return; fi
  local servers s
  IFS=', ' read -r -a servers <<< "$NTP"
  ((${#servers[@]})) || { warn "--ntp 沒有伺服器，略過"; return; }
  if systemctl list-unit-files chrony.service >/dev/null 2>&1 && [[ -d "$ROOT/etc/chrony" ]]; then
    install -d "$ROOT/etc/chrony/sources.d"
    { echo "# 由 rallydrs host-setup 產生（--ntp 可變更）"
      for s in "${servers[@]}"; do echo "server $s iburst prefer"; done; } > "$ROOT/etc/chrony/sources.d/rallydrs.sources"
    rm -f "$ROOT/etc/chrony/sources.d/dailyreport.sources"   # 舊版（v4）留下的同一組設定
    grep -qE '^\s*sourcedir\s+/etc/chrony/sources\.d' "$ROOT/etc/chrony/chrony.conf" 2>/dev/null \
      || echo "sourcedir /etc/chrony/sources.d" >> "$ROOT/etc/chrony/chrony.conf"
    systemctl enable -q chrony 2>/dev/null || true
    systemctl restart chrony
    info "chrony：優先 ${servers[*]}"
  else
    systemctl list-unit-files systemd-timesyncd.service >/dev/null 2>&1 \
      || apt_get install -y -qq --no-install-recommends systemd-timesyncd
    install -d "$ROOT/etc/systemd/timesyncd.conf.d"
    printf '# 由 rallydrs host-setup 產生（--ntp 可變更）\n[Time]\nNTP=%s\n' "${servers[*]}" \
      > "$ROOT/etc/systemd/timesyncd.conf.d/rallydrs.conf"
    rm -f "$ROOT/etc/systemd/timesyncd.conf.d/dailyreport.conf"
    systemctl restart systemd-timesyncd
    info "systemd-timesyncd：${servers[*]}"
  fi
  timedatectl set-ntp true 2>/dev/null || true
  local _
  for _ in $(seq 15); do
    [[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" == yes ]] && { info "已同步"; return; }
    sleep 1
  done
  warn "時間尚未同步（可能需要再等一下）。若一直未同步，請確認防火牆允許 UDP 123 連到 ${servers[0]}，或改用公司時間伺服器：rallydrs host-setup --ntp <伺服器>"
}

src_dir() {  # 服務範本與 rallydrs 指令的來源：自己所在的程式目錄，否則主機的 _src
  if [[ -f "$SELF_SRC/deploy/rallydrs-web@.service" ]]; then echo "$SELF_SRC"; else echo "$HOST_SRC"; fi
}

update_host_src() {
  [[ -f "$SELF_SRC/deploy/rallydrs-web@.service" && "$SELF_SRC" != "$HOST_SRC" ]] && return 0  # 從程式目錄執行：用它
  step "主機層程式來源 $HOST_SRC"
  if [[ -d "$HOST_SRC/.git" ]]; then
    if [[ "${OPT_OFFLINE:-0}" == 1 ]]; then info "不更新（--offline）"; return 0; fi
    git -C "$HOST_SRC" remote set-url origin "$HOST_REPO"
    if git -C "$HOST_SRC" fetch -q origin "$HOST_BRANCH"; then
      git -C "$HOST_SRC" checkout -q -B "$HOST_BRANCH" "origin/$HOST_BRANCH"
      git -C "$HOST_SRC" reset -q --hard "origin/$HOST_BRANCH"
      info "$(cat "$HOST_SRC/VERSION" 2>/dev/null || echo ?)（$(git -C "$HOST_SRC" rev-parse --short HEAD)）"
    else
      warn "無法連線到 $HOST_REPO，沿用目前的版本"
    fi
  else
    git clone -q --branch "$HOST_BRANCH" "$HOST_REPO" "$HOST_SRC" || die "下載 $HOST_REPO 失敗（檢查網路或 https_proxy）。"
    info "已下載 $(cat "$HOST_SRC/VERSION" 2>/dev/null || echo ?)"
  fi
}

render_unit() {  # 服務範本換成實際路徑（正式環境路徑不變；測試時加上 RALLYDRS_ROOT）
  if [[ -z "$ROOT" ]]; then cat "$1"; return; fi
  sed -e "s#/opt/rallydrs/#$ROOT/opt/rallydrs/#g" -e "s#/etc/rallydrs/#$ROOT/etc/rallydrs/#g" \
      -e "s#/var/lib/rallydrs/#$ROOT/var/lib/rallydrs/#g" -e "s#/usr/local/sbin/rallydrs#$SBIN#g" \
      -e "s#/run/rallydrs-portal#$PORTAL_SOCK_DIR#g" "$1"
}

ensure_client_group() {  # 入口內部 API 的用戶端群組：專案服務的 drop-in（SupplementaryGroups）用到，必須在啟動服務之前存在
  getent group "$PORTAL_CLIENT_GROUP" >/dev/null && return 0
  groupadd --system "$PORTAL_CLIENT_GROUP"
  info "已建立群組 $PORTAL_CLIENT_GROUP（入口內部 API 的用戶端；沒有成員，專案服務在 unit 中取得）"
}

# 未知子網域的連線紀錄：nginx（主程序以 root 開檔）寫入，入口的維護服務（rallydrs_portal）讀入稽核紀錄；
# 專案帳號不能讀（資料夾 0750、檔案 0640，群組是入口的服務帳號；沒有入口時是 root）。每天輪替，保留 60 天。
ensure_unknown_log() {
  local grp=root
  getent group "rallydrs_$PORTAL_CODE" >/dev/null 2>&1 && grp="rallydrs_$PORTAL_CODE"
  # 0751：nginx 收到 USR1（logrotate、發行版每天的 nginx 輪替）時 worker（www-data）自己重新開檔，要能進入這個資料夾；
  # 其他帳號只能進入、不能列出，檔案本身 0640（擁有者 root / www-data，群組入口）專案帳號仍讀不到
  install -d -m 0751 "$LOG_DIR"
  chown "root:$grp" "$LOG_DIR" 2>/dev/null || [[ -n "$ROOT" ]] || die "無法設定 $LOG_DIR 的擁有者"
  chmod 0751 "$LOG_DIR"
  [[ -L "$UNKNOWN_LOG" ]] && rm -f "$UNKNOWN_LOG"
  touch "$UNKNOWN_LOG"
  chmod 0640 "$UNKNOWN_LOG"
  chown "root:$grp" "$UNKNOWN_LOG" 2>/dev/null || [[ -n "$ROOT" ]] || die "無法設定 $UNKNOWN_LOG 的擁有者"
  install -d -m 755 "$(dirname "$LOGROTATE_FILE")"
  {
    echo "# 由 rallydrs host-setup / portal install 產生，重跑會覆蓋。未知子網域的連線紀錄（平台入口讀入稽核紀錄）。"
    echo "$LOG_DIR/*.log {"
    echo "    daily"
    echo "    rotate 60"
    echo "    missingok"
    echo "    notifempty"
    echo "    compress"
    echo "    delaycompress"
    echo "    create 0640 www-data $grp"
    echo "    sharedscripts"
    echo "    postrotate"
    echo '        [ -s /run/nginx.pid ] && kill -USR1 "$(cat /run/nginx.pid)" || true'
    echo "    endscript"
    echo "}"
  } > "$LOGROTATE_FILE.tmp"
  chmod 644 "$LOGROTATE_FILE.tmp"
  mv -f "$LOGROTATE_FILE.tmp" "$LOGROTATE_FILE"
}

install_tmpfiles() {  # /run/rallydrs-portal（入口內部 API 的 socket 資料夾）：入口的系統帳號存在時才寫入並建立
  local src
  src="$(src_dir)/deploy/rallydrs-portal.tmpfiles"
  [[ -f "$src" ]] || return 0
  if ! id rallydrs_portal >/dev/null 2>&1; then
    rm -f "$TMPFILES"   # 帳號不存在時 systemd-tmpfiles 會出錯；入口安裝時再寫
    return 0
  fi
  install -d "$(dirname "$TMPFILES")"
  render_unit "$src" > "$TMPFILES.tmp"
  chmod 644 "$TMPFILES.tmp"
  mv -f "$TMPFILES.tmp" "$TMPFILES"
  if [[ -z "$ROOT" ]]; then systemd-tmpfiles --create "$TMPFILES" || warn "systemd-tmpfiles --create 失敗：sudo systemd-tmpfiles --create $TMPFILES"
  else install -d -m 750 "$PORTAL_SOCK_DIR"; fi
  info "socket 資料夾 /run/rallydrs-portal（0750 rallydrs_portal:$PORTAL_CLIENT_GROUP，$TMPFILES）"
}

install_host_units() {
  step "systemd 服務範本與 rallydrs 指令"
  local src f n=0
  src="$(src_dir)"
  [[ -f "$src/deploy/rallydrs-web@.service" ]] || die "找不到服務範本（$src/deploy）。"
  install -d "$SYSTEMD_DIR" "$(dirname "$SBIN")"
  for f in "$src"/deploy/rallydrs*.service "$src"/deploy/rallydrs*.path "$src"/deploy/rallydrs*.target; do
    render_unit "$f" > "$SYSTEMD_DIR/$(basename "$f").tmp"
    mv -f "$SYSTEMD_DIR/$(basename "$f").tmp" "$SYSTEMD_DIR/$(basename "$f")"
    n=$((n + 1))
  done
  install -m 755 "$src/scripts/rallydrs.sh" "$SBIN.tmp"
  mv -f "$SBIN.tmp" "$SBIN"
  systemctl daemon-reload
  info "$n 個服務範本、$SBIN（$(cat "$src/VERSION" 2>/dev/null || echo ?)）"
}

host_drift() {  # 專案程式附帶的主機層檔案與主機上安裝的不同（需要 host-setup）時列出
  local f out=()
  for f in "$1"/deploy/rallydrs*.service "$1"/deploy/rallydrs*.path "$1"/deploy/rallydrs*.target; do
    [[ -f "$f" ]] || continue
    render_unit "$f" | cmp -s - "$SYSTEMD_DIR/$(basename "$f")" || out+=("$(basename "$f")")
  done
  [[ -f "$1/scripts/rallydrs.sh" ]] && ! cmp -s "$1/scripts/rallydrs.sh" "$SBIN" && out+=("rallydrs 指令")
  echo "${out[*]}"
}

setup_postgresql() {
  step "PostgreSQL"
  systemctl enable -q postgresql 2>/dev/null || true
  systemctl start postgresql
  local i
  for i in $(seq 30); do psql_q "SELECT 1" >/dev/null 2>&1 && break; sleep 1; done
  psql_q "SELECT 1" >/dev/null || die "PostgreSQL 沒有回應：sudo systemctl status postgresql"
  local major dump
  major=$(( $(psql_q "SHOW server_version_num") / 10000 ))
  dump="$(pg_dump --version 2>/dev/null | grep -oE '[0-9]+' | head -n1 || true)"
  if [[ "$dump" != "$major" ]]; then
    info "安裝與資料庫相同版本的備份工具 postgresql-client-$major"
    apt_get install -y -qq --no-install-recommends "postgresql-client-$major" \
      || warn "無法安裝 postgresql-client-$major：備份（pg_dump）可能失敗"
  fi
  info "PostgreSQL $(psql_q "SHOW server_version" | awk '{print $1}')，備份工具 pg_dump $(pg_dump --version 2>/dev/null | grep -oE '[0-9]+(\.[0-9]+)+' | head -n1)"
}

# ---------------------------------------------------------------- 主機層：HTTPS 憑證（一張憑證涵蓋 $DOMAIN 與 *.$DOMAIN）

legacy_names() {  # 所有專案 install.conf 的 LEGACY_HOSTS（舊網址），一行一個
  local p
  for p in $(projects); do conf_value "$ETC_BASE/$p/install.conf" LEGACY_HOSTS; echo; done \
    | tr -s ', ' '\n' | grep -E '^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$' | sort -u || true
}

cert_covers_name() {  # cert_covers_name 憑證 名稱或 IPv4
  if [[ "$2" =~ ^[0-9.]+$ ]]; then openssl x509 -in "$1" -noout -checkip "$2" 2>/dev/null | grep -q "does match"
  else cert_covers "$1" "$2"; fi
}

make_self_signed() {
  install -d -m 750 "$TLS_DIR"
  local san="DNS:$DOMAIN,DNS:*.$DOMAIN,DNS:localhost,IP:127.0.0.1" h
  # 舊網址也放進去：從舊網址轉到新網址前，瀏覽器不會先因為名稱不符而警告
  while read -r h; do
    [[ -n "$h" ]] || continue
    if [[ "$h" =~ ^[0-9.]+$ ]]; then san+=",IP:$h"; else san+=",DNS:$h"; fi
  done < <(legacy_names)
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=$DOMAIN" -addext "subjectAltName=$san" \
    -keyout "$TLS_KEY.new" -out "$TLS_CERT.new" >/dev/null 2>&1 || die "產生自簽憑證失敗"
  chmod 600 "$TLS_KEY.new"; chmod 644 "$TLS_CERT.new"
  mv -f "$TLS_KEY.new" "$TLS_KEY"; mv -f "$TLS_CERT.new" "$TLS_CERT"
  info "已產生自簽憑證（$san，825 天）"
}

write_tls_snippet() {
  install -d "$(dirname "$TLS_SNIPPET")"
  {
    echo "# 由 rallydrs host-setup / host-tls 產生（主機層，所有專案共用同一張憑證），重跑會覆蓋。"
    echo "ssl_certificate $TLS_CERT;"
    echo "ssl_certificate_key $TLS_KEY;"
    echo "ssl_protocols TLSv1.2 TLSv1.3;"
    echo "ssl_session_cache shared:rallydrs:10m;"
    echo "ssl_session_tickets off;"
    echo "ssl_prefer_server_ciphers off;"
    echo "ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305;"
    # HSTS 只在使用公司 CA 簽發的憑證時送出：自簽憑證送 HSTS 會讓瀏覽器無法略過警告。
    # 送出後若改回自簽，瀏覽器在 max-age（180 天）內會拒絕連線，host-tls --self-signed 會再提醒。
    if [[ "$TLS" == custom ]]; then echo 'add_header Strict-Transport-Security "max-age=15552000" always;'; fi
  } > "$TLS_SNIPPET.tmp"
  mv -f "$TLS_SNIPPET.tmp" "$TLS_SNIPPET"
}

ensure_tls() {
  step "HTTPS 憑證（主機層）"
  if [[ -f "$TLS_CERT" && -f "$TLS_KEY" && "$TLS" != custom ]] && ! cert_covers_domain "$TLS_CERT"; then
    # 自簽憑證是這個指令產生的：網域變更（或第一次以 --domain 設定）後不包含新網域時重新產生；公司 CA 憑證一律不動
    info "自簽憑證不包含 $DOMAIN 與 *.$DOMAIN，重新產生"
    TLS=self-signed
    make_self_signed
  elif [[ -f "$TLS_CERT" && -f "$TLS_KEY" && "$TLS" != custom ]] && (( $(cert_days "$TLS_CERT") <= IP_CERT_RENEW_DAYS )); then
    # 自簽憑證快到期（剩 IP_CERT_RENEW_DAYS 天以內，與 IP 憑證相同）：重新產生；公司 CA 憑證一律不動（doctor 提醒）
    info "自簽憑證剩 $(cert_days "$TLS_CERT") 天到期，重新產生（使用者會再看到一次憑證警告）"
    TLS=self-signed
    make_self_signed
  elif [[ -f "$TLS_CERT" && -f "$TLS_KEY" ]]; then
    info "沿用 $TLS_CERT（$( [[ "$TLS" == custom ]] && echo 公司 CA || echo 自簽)）"
    if [[ "$TLS" == custom ]] && ! cert_covers_domain "$TLS_CERT"; then
      warn "公司 CA 憑證不包含 $DOMAIN 與 *.$DOMAIN（入口、專案與未知子網域都會出現憑證錯誤）：請取得涵蓋這兩個名稱的憑證後執行 sudo rallydrs host-tls --cert <檔案> --key <檔案>"
    fi
  else
    TLS=self-signed
    make_self_signed
    info "正式使用請換成公司 CA 簽發、涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證：sudo rallydrs host-tls --cert <檔案> --key <檔案>"
  fi
  TLS="${TLS:-self-signed}"
  write_tls_snippet
}

cert_covers() { openssl x509 -in "$1" -noout -checkhost "$2" 2>/dev/null | grep -q "does match"; }
cert_covers_domain() { cert_covers "$1" "$DOMAIN" && cert_covers "$1" "$WILDCARD_PROBE.$DOMAIN"; }  # $DOMAIN 與 *.$DOMAIN

# 專案的舊網址（LEGACY_HOSTS）加入或變更後（install / migrate-legacy，在主機鎖內）：自簽憑證不包含時重新產生；
# 公司 CA 憑證不會變更，只提醒舊網址會先出現憑證警告
# 自簽憑證裡不再需要的名稱（舊網址拿掉後，例如 migrate-legacy --no-legacy-host）也會重新產生，舊名稱不留在憑證上
tls_legacy_names() {
  [[ -f "$TLS_CERT" ]] || return 0
  local h f missing=() stale=() left=() want
  want="$(legacy_names)"
  while read -r h; do [[ -n "$h" ]] && ! cert_covers_name "$TLS_CERT" "$h" && missing+=("$h"); done <<<"$want"
  if [[ "$TLS" != custom ]]; then
    while read -r h; do
      [[ -z "$h" || "$h" == "$DOMAIN" || "$h" == "*.$DOMAIN" || "$h" == localhost || "$h" == 127.0.0.1 ]] && continue
      grep -qxF "$h" <<<"${want,,}" || stale+=("$h")
    done < <(cert_san_names "$TLS_CERT")
  else
    # 公司 CA 憑證不會變更：--no-legacy-host 拿掉的舊網址（legacy_pick_hosts 的 LEGACY_DROPPED）若仍在憑證上，提醒重新申請
    for h in ${LEGACY_DROPPED:-}; do
      grep -qxF "$h" <<<"${want,,}" && continue
      [[ " ${left[*]} " == *" $h "* ]] && continue
      cert_covers_name "$TLS_CERT" "$h" && left+=("$h")
    done
  fi
  ((${#missing[@]} + ${#stale[@]} + ${#left[@]})) || return 0
  if [[ "$TLS" == custom ]]; then
    ((${#missing[@]})) && warn "公司 CA 憑證不包含舊網址 ${missing[*]}：使用者用舊網址連線時，瀏覽器會先出現憑證警告，略過後才會轉到新網址。需要的話，請 CA 簽發也包含這些名稱的憑證，再執行 sudo rallydrs host-tls --cert <檔案> --key <檔案>"
    ((${#left[@]})) && warn "公司 CA 憑證仍包含不再使用的舊網址 ${left[*]}（這個指令不會變更公司 CA 憑證）：nginx 已不回應這些名稱；要讓它們從憑證上消失，請 CA 重新簽發只涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證，再執行 sudo rallydrs host-tls --cert <檔案> --key <檔案>"
    return 0
  fi
  ((${#missing[@]})) && step "自簽憑證加入舊網址 ${missing[*]}"
  ((${#stale[@]})) && step "自簽憑證拿掉不再使用的名稱 ${stale[*]}"
  for f in cert key; do cp -p "$TLS_DIR/$f.pem" "$TLS_DIR/$f.pem.previous"; done
  make_self_signed
  if nginx_apply; then
    rm -f "$TLS_DIR/cert.pem.previous" "$TLS_DIR/key.pem.previous"
  else
    for f in cert key; do mv -f "$TLS_DIR/$f.pem.previous" "$TLS_DIR/$f.pem"; done
    nginx_apply || true
    warn "nginx 不接受新的自簽憑證，已還原成原本的憑證：舊網址會先出現憑證名稱不符的警告"
  fi
}

cert_san_names() {  # cert_san_names <憑證>：subjectAltName 的名稱與 IP（小寫），一行一個
  openssl x509 -in "$1" -noout -ext subjectAltName 2>/dev/null | tail -n +2 | tr ',' '\n' \
    | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//; s/^DNS://; s/^IP Address://' | tr '[:upper:]' '[:lower:]' | sed '/^$/d'
}

cert_days() {  # cert_days <憑證>：剩幾天到期（讀不到時 -1）
  local end
  end="$(openssl x509 -enddate -noout -in "$1" 2>/dev/null | cut -d= -f2)"
  [[ -n "$end" ]] || { echo -1; return 0; }
  echo $(( ( $(date -d "$end" +%s) - $(date +%s) ) / 86400 ))
}

# ---------------------------------------------------------------- 主機層：IP 備援入口（DNS 無法使用時，平常一直開著）
#
# https://<IP>/ 是平台入口（登入、專案卡片、入口後台），https://<IP>:<連接埠>/ 是各專案（第一個專案 11443、下一個 12443…，
# 記在專案 install.conf 的 IP_PORT，不會變動）。規則與網域相同：沒有入口簽發的工作階段一律轉到 https://<IP>/go/<專案>，
# 最後停在 https://<IP>/login 或 /admin，並記「疑似異常連線」；從 IP 登入入口另記「IP 備援入口登入」。
# 瀏覽器的 cookie 不分連接埠：同一個 IP 上入口與每個專案的 cookie 都會送到每一個連接埠。所以每個 IP 站台：
#   - nginx 只轉送本站自己的 cookie 名稱（其他專案與入口的 cookie 不會到達這個應用程式）；
#   - 應用程式送出的其他 __Host- cookie 去掉 Secure（瀏覽器拒收），不能覆寫其他站台的 cookie；
#   - 應用程式的工作階段綁定網址種類（網域或 IP），cookie 拿到另一種網址或另一個專案一律無效並記「疑似異常連線」。
# 網域的設定（公司 CA 憑證、HSTS、PUBLIC_URL 的通知連結）都不變；IP 用自己的自簽憑證（只有 IP），不送 HSTS。

ip_on() { [[ "${IP_ACCESS:-}" == 1 && -n "${IP_ADDR:-}" ]]; }

valid_ipv4() {  # valid_ipv4 <位址> → REPLY（不合格時停止）
  local a="$1" o oct=()
  REPLY=""
  [[ "$a" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || die "--ip '$a' 不是 IPv4 位址（例如 192.0.2.10）"
  oct=("${BASH_REMATCH[@]:1}")
  for o in "${oct[@]}"; do
    [[ "$o" =~ ^(0|[1-9][0-9]{0,2})$ ]] && (( o <= 255 )) || die "--ip '$a' 不是 IPv4 位址（每一段 0～255，不可補 0）"
  done
  (( oct[0] != 0 && oct[0] != 127 && oct[0] < 224 )) || die "--ip '$a' 不能當連線位址（0.x、127.x、群播或保留位址）"
  [[ "${oct[0]}.${oct[1]}" != 169.254 ]] || die "--ip '$a' 是自動分配的本機連結位址（169.254.x），請用這台主機在網路上的位址"
  REPLY="$a"
}

detect_ip() {  # 預設路由的來源 IPv4（ip route get 只查路由表，不送出封包）；查不到時空白
  ip -4 route get 198.51.100.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n1
}

# host-setup / ip-access 的選項 → IP_ACCESS、IP_ADDR、IP_ADDR_SET（還沒有寫入 host.conf）
#   ip_decide <on|off|空白> <--ip 或空白>：空白 = 沿用 host.conf；host.conf 還沒有設定過時開啟（預設開啟）
ip_decide() {
  local mode="$1" want="$2" found
  if [[ "$want" == auto ]]; then  # --ip auto：改回自動偵測（預設路由的來源位址）
    want="" IP_ADDR_SET=auto
    [[ "$mode" == off ]] || mode=on
  fi
  if [[ -n "$want" ]]; then valid_ipv4 "$want"; want="$REPLY"; fi
  if [[ "$mode" == off ]]; then IP_ACCESS=0; return 0; fi
  if [[ "$mode" == on || -n "$want" || -z "${IP_ACCESS:-}" ]]; then IP_ACCESS=1; fi
  [[ "$IP_ACCESS" == 1 ]] || return 0
  if [[ -n "$want" ]]; then
    IP_ADDR="$want" IP_ADDR_SET=manual
  elif [[ "${IP_ADDR_SET:-}" != manual || -z "${IP_ADDR:-}" ]]; then
    found="$(detect_ip)"
    if [[ -n "$found" ]] && (valid_ipv4 "$found") >/dev/null 2>&1; then
      [[ -n "${IP_ADDR:-}" && "$IP_ADDR" != "$found" ]] && warn "這台主機的 IP 從 $IP_ADDR 變成 $found：IP 備援入口改用 $found（使用者的書籤要改）"
      IP_ADDR="$found" IP_ADDR_SET=auto
    elif [[ -z "${IP_ADDR:-}" ]]; then
      warn "偵測不到這台主機的 IPv4（預設路由的來源位址），IP 備援入口暫時沒有開啟：sudo rallydrs ip-access on --ip <這台主機的 IPv4>"
    fi
  fi
  return 0
}

ip_url_of() {  # ip_url_of <執行個體>：IP 備援網址（入口 https://<IP>，專案 https://<IP>:<連接埠>）；沒有開啟或沒有連接埠時空白
  ip_on || return 0
  if [[ "$1" == "$PORTAL_CODE" ]]; then echo "https://$IP_ADDR"; return 0; fi
  local port
  if [[ "$1" == "${P:-}" && -n "${IP_PORT:-}" ]]; then port="$IP_PORT"
  else port="$(conf_value "$ETC_BASE/$1/install.conf" IP_PORT)"; fi
  [[ "$port" =~ ^[0-9]+$ ]] && echo "https://$IP_ADDR:$port"
  return 0
}

alloc_ip_port() {  # 專案的 IP 備援連接埠（主機鎖內、load_project_conf 之後）：已有就沿用；入口用 443；沒有開啟時不分配
  is_portal_p && return 0
  ip_on || return 0
  local f q c p mine="" used=()
  for f in "$ETC_BASE"/*/install.conf; do
    [[ -f "$f" && "$f" != "$P_CONF" ]] || continue
    q="$(conf_value "$f" IP_PORT)"
    [[ -n "$q" ]] && used+=("$q")
  done
  if [[ -f "$IP_PORTS_FILE" ]]; then  # 分配過的連接埠（包括 install.conf 已經刪掉的專案）
    while read -r q c _; do
      [[ "$q" =~ ^[0-9]+$ ]] || continue
      if [[ "$c" == "$P" ]]; then [[ -n "$mine" ]] || mine="$q"; else used+=("$q"); fi
    done <"$IP_PORTS_FILE"
  fi
  if [[ "$IP_PORT" =~ ^[0-9]+$ ]]; then
    [[ " ${used[*]} " != *" $IP_PORT "* ]] || die "IP 備援連接埠 $IP_PORT 已被其他專案使用（或分配給已刪除的專案，見 $IP_PORTS_FILE）：刪除 $P_CONF 的 IP_PORT 這一行後重跑，會重新分配。"
    ip_port_record
    return 0
  fi
  if [[ -n "$mine" && " ${used[*]} " != *" $mine "* && -z "$(ss -ltnH "sport = :$mine" 2>/dev/null)" ]]; then
    IP_PORT=$mine
    info "IP 備援連接埠 $IP_PORT（沿用這個專案之前的連接埠；https://$IP_ADDR:$IP_PORT/）"
    ip_port_record
    return 0
  fi
  for ((p = IP_PORT_FIRST; p <= IP_PORT_LAST; p += IP_PORT_STEP)); do
    [[ " ${used[*]} " == *" $p "* || "$p" == "$mine" ]] && continue
    [[ -n "$(ss -ltnH "sport = :$p" 2>/dev/null)" ]] && continue
    IP_PORT=$p
    info "IP 備援連接埠 $IP_PORT（https://$IP_ADDR:$IP_PORT/）"
    ip_port_record
    return 0
  done
  die "$IP_PORT_FIRST～$IP_PORT_LAST 沒有可用的 IP 備援連接埠。"
}

ip_port_record() {  # 把 $IP_PORT $P 記到分配紀錄（已有就不重複；只增不減）
  grep -qxF "$IP_PORT $P" "$IP_PORTS_FILE" 2>/dev/null && return 0
  install -d "$ETC_BASE"
  echo "$IP_PORT $P" >>"$IP_PORTS_FILE"
  chmod 644 "$IP_PORTS_FILE"
}

make_ip_self_signed() {
  install -d -m 750 "$TLS_DIR"
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=$IP_ADDR" -addext "subjectAltName=IP:$IP_ADDR" \
    -keyout "$TLS_IP_KEY.new" -out "$TLS_IP_CERT.new" >/dev/null 2>&1 || die "產生 IP 備援入口的自簽憑證失敗"
  chmod 600 "$TLS_IP_KEY.new"; chmod 644 "$TLS_IP_CERT.new"
  mv -f "$TLS_IP_KEY.new" "$TLS_IP_KEY"; mv -f "$TLS_IP_CERT.new" "$TLS_IP_CERT"
  info "已產生 IP 備援入口的自簽憑證（IP:$IP_ADDR，825 天；與網域的憑證分開）"
}

write_ip_tls_snippet() {
  install -d "$(dirname "$TLS_IP_SNIPPET")"
  {
    echo "# 由 rallydrs host-setup / ip-access 產生（IP 備援入口專用的自簽憑證），重跑會覆蓋。不送 HSTS。"
    echo "ssl_certificate $TLS_IP_CERT;"
    echo "ssl_certificate_key $TLS_IP_KEY;"
    echo "ssl_protocols TLSv1.2 TLSv1.3;"
    echo "ssl_session_cache shared:rallydrs:10m;"
    echo "ssl_session_tickets off;"
    echo "ssl_prefer_server_ciphers off;"
    echo "ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305;"
  } > "$TLS_IP_SNIPPET.tmp"
  mv -f "$TLS_IP_SNIPPET.tmp" "$TLS_IP_SNIPPET"
}

ensure_ip_tls() {  # IP 的自簽憑證：沒有、不是這個 IP、或剩 30 天以內時重新產生（網域的憑證一律不動）
  ip_on || return 0
  local days
  days="$( [[ -f "$TLS_IP_CERT" ]] && cert_days "$TLS_IP_CERT" || echo -1)"
  if [[ -f "$TLS_IP_CERT" && -f "$TLS_IP_KEY" ]] && cert_covers_name "$TLS_IP_CERT" "$IP_ADDR" && (( days > IP_CERT_RENEW_DAYS )); then
    info "IP 備援入口沿用 $TLS_IP_CERT（自簽，剩 $days 天）"
  else
    make_ip_self_signed
  fi
  write_ip_tls_snippet
}

ip_cookie_names() {  # ip_cookie_names <執行個體>：這個站台自己的 cookie（__Host- 前綴：app.env 一律 COOKIE_SECURE=1）
  echo "__Host-rallydrs_$1" "__Host-rallydrs_${1}_seen" "__Host-rallydrs_${1}_remember"
}

ip_cookie_maps() {  # http 層：從 Cookie 標頭取出本站自己的 cookie（每個名稱一個變數，沒有時空字串）
  local i=0 n
  for n in $(ip_cookie_names "$P"); do
    echo "map \$http_cookie \$rallydrs_${P}_ipck$i {"
    echo "    \"~(?:^|;)\\s*(?<rallydrs_${P}_ipv$i>$n=[^;]*)\" \"\$rallydrs_${P}_ipv$i; \";"
    echo "    default \"\";"
    echo "}"
    i=$((i + 1))
  done
}

ip_server_head() {  # IP 站台共同的部分（server 區塊內）
  local port="$1" selfurl="https://$IP_ADDR${1:+:$1}"
  echo "    server_name $IP_ADDR;"
  echo "    include $TLS_IP_SNIPPET;"
  security_headers
  echo "    client_max_body_size ${UPLOAD_CEILING_MB}m;   # 實際上限在系統設定頁設定"
  echo "    error_page 497 =307 $selfurl\$request_uri;   # 對 HTTPS 連接埠送 HTTP：轉到 https"
  echo "    # 其他主機名稱（例如指到這個 IP 的其他名稱）不回應：只有 https://$IP_ADDR${port:+:$port}/"
  echo "    if (\$host != \"$IP_ADDR\") { return 444; }"
  echo "    # 其他站台的 __Host- cookie（同一個 IP 的其他連接埠）一律不讓這個站台設定：去掉 Secure，瀏覽器拒收"
  echo "    proxy_cookie_flags ~(?i)^__host-(?!rallydrs_${P}(?:_seen|_remember)?\$) nosecure;"
}

ip_portal_in_file() {  # 入口的 nginx 設定裡有 IP 備援入口（https://<IP>/ 的 default_server）
  [[ -f "$PORTAL_NGINX" ]] && grep -q '^    # rallydrs-ip-portal ' "$PORTAL_NGINX"
}

# 所有 nginx 設定一起重新產生（IP 備援入口開關或 IP 變更時：入口、主機層與每個專案的設定互相有關，
# 例如 443 的 default_server 只能有一個）：全部寫入 → nginx -t 一次 → 失敗時全部還原
rerender_all_nginx() {
  local i f done_files=() rc=0
  install -d "$NGINX_DIR/sites-available" "$NGINX_DIR/sites-enabled"
  for i in $(instances); do
    if [[ "$i" == "$PORTAL_CODE" ]]; then f="$PORTAL_NGINX"; else f="$NGINX_DIR/sites-available/rallydrs-$i.conf"; fi
    [[ -f "$f" && -f "$ETC_BASE/$i/app.env" ]] || continue
    if ! ( ALLOW_PORTAL=1; set_project "$i"; load_project_conf
           PROXY_TOKEN="$(env_get "$P_ENV" DR_PROXY_TOKEN)"
           [[ "$PROXY_TOKEN" =~ ^[0-9a-f]{32,128}$ ]] || { warn "$P_ENV 的 DR_PROXY_TOKEN 不正確，略過 $i 的 nginx 設定（sudo rallydrs $( [[ "$i" == "$PORTAL_CODE" ]] && echo portal || echo "--project $i") install）"; exit 3; }
           (umask 077; render_project_nginx > "$f.tmp") ); then
      rm -f "$f.tmp"
      continue
    fi
    cp -p "$f" "$f.previous"
    mv -f "$f.tmp" "$f"
    done_files+=("$f")
  done
  swap_nginx 1 keep || rc=1
  for f in "${done_files[@]}"; do
    if [[ $rc == 0 ]]; then rm -f "$f.previous"; else mv -f "$f.previous" "$f"; fi
  done
  if [[ $rc != 0 ]]; then nginx_apply || true; return 1; fi
  return 0
}

ip_env_sync() {  # ip_env_sync <執行個體>：app.env 的 IP 備援網址與目前的設定一致；有變更時印出執行個體代號
  local i="$1" env="$ETC_BASE/$1/app.env" changed=0 k v
  [[ -f "$env" ]] || return 0
  for k in DR_IP_URL DR_PORTAL_IP_URL; do
    if [[ "$k" == DR_IP_URL ]]; then v="$(ip_url_of "$i")"
    elif [[ "$i" == "$PORTAL_CODE" ]]; then continue
    else v="$(ip_url_of "$PORTAL_CODE")"; fi
    if [[ "$(env_get "$env" "$k")" != "$v" ]] || ! grep -q "^$k=" "$env"; then set_env "$env" "$k" "$v"; changed=1; fi
  done
  [[ $changed == 1 ]] && echo "$i"
  return 0
}

registry_set_ip() {  # registry_set_ip <專案>：入口登記資料的 ip_url（只改這一項；tmp + mv）
  local p="$1" f="$PORTAL_REG/$1.json"
  [[ -f "$f" ]] || return 0
  IPURL="$(ip_url_of "$p")" python3 - "$f" <<'PY' || { rm -f -- "$f.tmp"; warn "專案 $p 的登記資料無法更新 IP 備援網址：sudo rallydrs portal enroll --project $p"; }
import json, os, sys
path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    data = json.load(fh)
url = os.environ["IPURL"]
if url:
    data["ip_url"] = url
else:
    data.pop("ip_url", None)
with open(path + ".tmp", "w", encoding="utf-8") as fh:
    fh.write(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
PY
  [[ -f "$f.tmp" ]] || return 0
  chmod 640 "$f.tmp"
  own root:rallydrs_portal "$f.tmp"
  mv -f "$f.tmp" "$f"
}

# IP 備援入口的設定（IP_ACCESS / IP_ADDR 已決定）套用到這台主機：憑證、各專案的連接埠、nginx（全部一起）、app.env、
# 入口登記資料；app.env 有變更的執行個體重新啟動網頁與維護服務（工作階段在資料庫，不會登出）。在主機鎖內執行
ip_access_apply() {
  local i restart=()
  ensure_ip_tls
  if ip_on; then
    for i in $(projects); do
      ( set_project "$i"; lock_project; load_project_conf
        if [[ -z "$IP_PORT" ]]; then alloc_ip_port; save_project_conf; fi )
    done
  fi
  if [[ -f "$TLS_SNIPPET" ]]; then
    rerender_all_nginx || die "nginx 不接受 IP 備援入口的設定（見上方訊息），已全部還原。"
  fi
  for i in $(instances); do
    if [[ -n "$(ip_env_sync "$i")" ]]; then restart+=("$i"); fi
    [[ "$i" != "$PORTAL_CODE" ]] && portal_installed && registry_set_ip "$i"
  done
  for i in "${restart[@]}"; do
    systemctl try-restart "rallydrs-web@$i" "rallydrs-maint@$i" 2>/dev/null || warn "無法重新啟動 $i 的服務：sudo rallydrs $( [[ "$i" == "$PORTAL_CODE" ]] && echo portal || echo "--project $i") restart"
  done
  ((${#restart[@]})) && info "已重新啟動（套用 IP 備援網址）：${restart[*]}"
  return 0
}

ip_summary_lines() {  # 各執行個體的 IP 備援網址，一行一個（沒有開啟時沒有輸出）
  ip_on || return 0
  local i u
  for i in $(instances); do
    u="$(ip_url_of "$i")"
    if [[ "$i" == "$PORTAL_CODE" ]]; then echo "平台入口 $u/"
    elif [[ -n "$u" ]]; then echo "專案 $i $u/"
    else echo "專案 $i（尚未分配連接埠：sudo rallydrs ip-access on）"; fi
  done
}

cmd_ip_access() {  # rallydrs ip-access on [--ip <IPv4>|auto] | off | status
  need_root
  local sub="" want="" line
  while (($#)); do
    case "$1" in
      on|off|status) [[ -z "$sub" ]] || die "ip-access 只能有一個子指令（on、off 或 status）"; sub="$1"; shift ;;
      --ip) [[ $# -ge 2 ]] || die "--ip 需要 IPv4 位址"; want="$2"; shift 2 ;;
      *) die "ip-access 不認得的選項 $1（ip-access on [--ip <IPv4>|auto] | off | status）" ;;
    esac
  done
  # --ip 只和 on 一起使用（沒有子指令時不當成 status，以免以為已經改了 IP）
  [[ -n "$want" && "$sub" != on ]] && die "--ip 只能和 on 一起使用：sudo rallydrs ip-access on --ip $want"
  sub="${sub:-status}"
  case "$sub" in
    status)
      load_host_conf
      ip_status_text
      return 0 ;;
    on|off) ;;
    *) die "用法：sudo rallydrs ip-access on [--ip <IPv4>|auto] | off | status" ;;
  esac
  lock_host
  load_host_conf
  [[ -f "$HOST_CONF" ]] || die "主機尚未設定：先執行 sudo rallydrs host-setup"
  local before="$IP_ACCESS|$IP_ADDR|$IP_ADDR_SET"
  ip_decide "$sub" "$want"
  if [[ "$sub" == on ]] && ! ip_on; then die "沒有 IP 可以使用：sudo rallydrs ip-access on --ip <這台主機的 IPv4>"; fi
  step "IP 備援入口：$( [[ "$sub" == on ]] && echo "開啟（https://$IP_ADDR/）" || echo 關閉)"
  ip_access_apply
  save_host_conf
  local after="$IP_ACCESS|$IP_ADDR|$IP_ADDR_SET"
  if portal_installed && [[ "$before" != "$after" ]]; then
    flask_portal audit-host --action ip_access --detail "IP 備援入口$( [[ "$sub" == on ]] && echo "開啟：https://$IP_ADDR/" || echo 關閉)" >/dev/null 2>&1 || true
  fi
  if [[ "$sub" == on ]]; then
    echo "${G}${B}IP 備援入口已開啟${N}（DNS 無法使用時使用；平常請用 https://$DOMAIN/）："
    while IFS= read -r line; do echo "  $line"; done < <(ip_summary_lines)
    echo "  憑證：自簽（只有 IP:$IP_ADDR），瀏覽器第一次會警告；從 IP 登入入口會記「IP 備援入口登入」"
    ip_firewall_hint
  else
    echo "${G}${B}IP 備援入口已關閉${N}：https://$IP_ADDR/ 與各專案的 IP 連接埠不再回應（連接埠保留，重新開啟時不變）"
  fi
}

ip_status_text() {
  local line local_ok=""
  if [[ "$IP_ACCESS" == 0 ]]; then echo "IP 備援入口：${B}已關閉${N}（開啟：sudo rallydrs ip-access on）"; return 0; fi
  if [[ -z "$IP_ACCESS" ]]; then echo "IP 備援入口：尚未設定（sudo rallydrs host-setup 或 sudo rallydrs ip-access on 會開啟）"; return 0; fi
  if [[ -z "$IP_ADDR" ]]; then echo "IP 備援入口：已開啟，但沒有 IP（sudo rallydrs ip-access on --ip <這台主機的 IPv4>）"; return 0; fi
  grep -qxF "$IP_ADDR" <<<"$(local_addrs)" && local_ok="這台主機的位址" || local_ok="${Y}不是這台主機的位址（經過 NAT 時可以忽略）${N}"
  echo "IP 備援入口：${B}已開啟${N}  IP $IP_ADDR（$( [[ "$IP_ADDR_SET" == manual ]] && echo "--ip 指定" || echo "自動偵測")，$local_ok）"
  while IFS= read -r line; do echo "  $line"; done < <(ip_summary_lines)
  if [[ -f "$TLS_IP_CERT" ]]; then echo "  憑證：$TLS_IP_CERT（自簽，剩 $(cert_days "$TLS_IP_CERT") 天）"
  else echo "  憑證：${Y}沒有${N}（sudo rallydrs ip-access on 會產生）"; fi
  ip_firewall_hint
  return 0
}

ip_ports() {  # 對外的 IP 備援連接埠（443 與各專案），以空白分隔
  local i u out=(443)
  for i in $(projects); do u="$(ip_url_of "$i")"; [[ "$u" =~ :([0-9]+)$ ]] && out+=("${BASH_REMATCH[1]}"); done
  echo "${out[*]}"
}

# 防火牆（ufw 或 nftables）啟用時沒有開放的連接埠 → FW_KIND、FW_CLOSED（以空白分隔）。只檢查、不變更防火牆
fw_check() {
  local p st rs line first a parts=() open=() closed=()
  FW_KIND="" FW_CLOSED=""
  if command -v ufw >/dev/null 2>&1 && st="$(ufw status 2>/dev/null)" && grep -q '^Status: active' <<<"$st"; then
    FW_KIND=ufw
    while IFS= read -r line; do
      [[ "$line" == *ALLOW* ]] || continue
      first="${line%%[[:space:]][[:space:]]*}"
      case "$first" in
        "Nginx Full"*|"Nginx HTTPS"*) open+=(443) ;;
      esac
      first="${first%/tcp}"
      [[ "$first" == */udp ]] && continue
      IFS=, read -r -a parts <<<"$first"
      for a in "${parts[@]}"; do
        if [[ "$a" =~ ^([0-9]+):([0-9]+)$ ]]; then
          for p in $(ip_ports); do (( p >= BASH_REMATCH[1] && p <= BASH_REMATCH[2] )) && open+=("$p"); done
        elif [[ "$a" =~ ^[0-9]+$ ]]; then open+=("$a"); fi
      done
    done <<<"$st"
  elif command -v nft >/dev/null 2>&1 && rs="$(nft list ruleset 2>/dev/null)" && grep -qE 'hook input .*policy drop' <<<"$rs"; then
    FW_KIND=nftables
    for p in $(ip_ports); do grep -qE "dport [^;]*\b$p\b" <<<"$rs" && open+=("$p"); done
  else
    return 0
  fi
  for p in $(ip_ports); do [[ " ${open[*]} " == *" $p "* ]] || closed+=("$p"); done
  FW_CLOSED="${closed[*]}"
  return 0
}

fw_fix_cmd() {  # 開放 FW_CLOSED 的指令（不會自動執行），以「；」分隔
  local p cmds=""
  for p in $FW_CLOSED; do
    if [[ "$FW_KIND" == ufw ]]; then cmds+="${cmds:+；}sudo ufw allow $p/tcp"
    else cmds+="${cmds:+；}sudo nft add rule inet filter input tcp dport $p accept"; fi
  done
  echo "$cmds"
}

ip_firewall_hint() {
  ip_on || return 0
  fw_check
  [[ -n "$FW_CLOSED" ]] || return 0
  warn "防火牆（$FW_KIND）可能沒有開放 IP 備援入口的連接埠 $FW_CLOSED（rallydrs 不會自動變更防火牆）：$(fw_fix_cmd)$( [[ "$FW_KIND" == nftables ]] && echo "（表與鏈的名稱依實際設定調整）")"
}

# ---------------------------------------------------------------- DNS：專案網址要指到這台主機

local_addrs() {  # 這台主機的 IP 位址，一行一個
  { ip -o addr show 2>/dev/null | awk '{print $4}' | cut -d/ -f1; hostname -I 2>/dev/null | tr ' ' '\n'; } \
    | sed '/^$/d' | sort -u
}

# 轉換或安裝「之前」（還沒有停止或變更任何東西）檢查 $P_HOSTNAME：完全查不到就停止（mode=die；轉換中途重跑時
# 舊服務已經停止，改為 mode=warn 只提醒）；查到的位址都不是這台主機時只提醒（可能經過 NAT 或負載平衡器）
dns_preflight() {  # dns_preflight die|warn 動作（轉換 / 安裝） 停止時的說明
  local mode="$1" what="$2" untouched="$3" addrs a mine=0 locals
  step "DNS：$P_HOSTNAME"
  if [[ "${OPT_SKIP_DNS:-0}" == 1 ]]; then warn "略過 DNS 檢查（--skip-dns-check）"; return 0; fi
  addrs="$(getent ahosts "$P_HOSTNAME" 2>/dev/null | awk '{print $1}' | sort -u | paste -sd ' ' || true)"
  locals="$(local_addrs)"
  if [[ -z "$addrs" ]]; then
    local msg
    msg="查不到 $P_HOSTNAME 的 DNS 紀錄。${what}後使用者要用 https://$P_HOSTNAME/ 連線，DNS 沒有設定就無法使用系統。"
    msg+=$'\n'"        請先請 DNS 管理員把 $P_HOSTNAME（或萬用紀錄 *.$DOMAIN）指到這台主機（$(paste -sd ' ' <<<"$(grep -vE '^(127\.|::1$|fe80:)' <<<"$locals")")），"
    msg+="確認 getent ahosts $P_HOSTNAME 查得到後再執行。"
    if [[ "$mode" == die ]]; then
      die "$msg"$'\n'"        ${untouched}確定要先${what}、之後再設定 DNS：加 --skip-dns-check"
    fi
    warn "$msg"
    return 0
  fi
  for a in $addrs; do
    if [[ "$a" == 127.* || "$a" == ::1 ]] || grep -qxF "$a" <<<"$locals"; then mine=1; fi
  done
  if [[ $mine == 1 ]]; then info "$addrs（這台主機）"
  else warn "$P_HOSTNAME 指到 $addrs，不是這台主機的位址（$(paste -sd ' ' <<<"$locals")）。經過 NAT 或負載平衡器轉到這台主機時可以忽略；否則請先修正 DNS，使用者才連得到。"; fi
  return 0
}

cmd_host_tls() {
  need_root
  local cert="" key="" mode="" force=0 no_wildcard=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --cert) cert="$2"; mode=custom; shift 2 ;;
      --key) key="$2"; shift 2 ;;
      --self-signed) mode=self-signed; shift ;;
      --from-request) mode=request; shift ;;
      --force) force=1; shift ;;
      --allow-no-wildcard) no_wildcard=1; shift ;;
      *) die "不認得的選項 $1（host-tls --cert <檔案> --key <檔案> 或 host-tls --self-signed）" ;;
    esac
  done
  [[ -n "$mode" ]] || die "用法：rallydrs host-tls --cert <憑證> --key <私鑰> 或 rallydrs host-tls --self-signed"
  if [[ "$mode" == request ]]; then tls_from_request; return; fi
  lock_host
  load_host_conf
  [[ -f "$HOST_CONF" ]] || die "主機尚未設定：先執行 sudo rallydrs host-setup"
  step "HTTPS 憑證：$( [[ $mode == custom ]] && echo "套用 $cert" || echo 改回自簽)"
  local old_tls="$TLS" f a b p bad=()
  install -d -m 750 "$TLS_DIR"
  for f in cert key; do [[ -f "$TLS_DIR/$f.pem" ]] && cp -p "$TLS_DIR/$f.pem" "$TLS_DIR/$f.pem.previous"; done
  if [[ "$mode" == custom ]]; then
    [[ -f "$cert" && -f "$key" && ! -L "$cert" && ! -L "$key" ]] || die "需要 --cert 與 --key 檔案（不接受符號連結）。"
    a="$(openssl x509 -in "$cert" -pubkey -noout 2>/dev/null | openssl sha256 2>/dev/null || true)"
    b="$(openssl pkey -in "$key" -pubout 2>/dev/null | openssl sha256 2>/dev/null || true)"
    [[ -n "$a" && "$a" == "$b" ]] || die "憑證格式錯誤，或私鑰與憑證不配對。"
    openssl x509 -in "$cert" -noout -checkend 0 >/dev/null 2>&1 || die "憑證已過期。"
    if ! cert_covers "$cert" "$DOMAIN"; then
      if portal_installed && [[ $force != 1 ]]; then
        die "憑證不包含 $DOMAIN：平台入口（登入與進入專案）會無法安全連線。請使用涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證（或加 --force 仍要套用）。"
      fi
      warn "憑證不包含 $DOMAIN（入口頁會出現憑證警告）"
    fi
    while read -r p; do [[ -n "$p" ]] && ! cert_covers "$cert" "$p.$DOMAIN" && bad+=("$p.$DOMAIN"); done < <(projects)
    if ((${#bad[@]})) && [[ $force != 1 ]]; then
      die "憑證不包含 ${bad[*]}：這些專案會無法安全連線。請使用涵蓋 *.$DOMAIN 的憑證（或加 --force 仍要套用）。"
    fi
    # 未知子網域（打錯的專案代號，萬用 DNS 指到這台主機）也要完成 HTTPS 才能轉到入口並記錄；
    # 網頁上傳（tls_from_request）一律檢查，主機指令可加 --allow-no-wildcard 略過
    if ! cert_covers "$cert" "$WILDCARD_PROBE.$DOMAIN"; then
      [[ $no_wildcard == 1 ]] || die "憑證必須涵蓋 *.$DOMAIN（未知子網域也要完成 HTTPS 後導向入口）。確定不需要時加 --allow-no-wildcard。"
      warn "憑證不涵蓋 *.$DOMAIN：未知子網域的連線會出現憑證錯誤，無法轉到入口與記錄"
    fi
    install -m 644 "$cert" "$TLS_CERT.new"
    install -m 600 "$key" "$TLS_KEY.new"
    mv -f "$TLS_CERT.new" "$TLS_CERT"; mv -f "$TLS_KEY.new" "$TLS_KEY"
    TLS=custom
  else
    [[ "$old_tls" == custom ]] && warn "原本使用公司 CA 憑證並送出 HSTS：瀏覽器在 180 天內可能拒絕自簽憑證的連線。"
    TLS=self-signed
    make_self_signed
  fi
  write_tls_snippet
  if nginx_apply; then
    save_host_conf
    rm -f "$TLS_DIR/cert.pem.previous" "$TLS_DIR/key.pem.previous"
    info "已套用：$(openssl x509 -in "$TLS_CERT" -noout -subject -enddate 2>/dev/null | tr '\n' ' ')"
  else
    for f in cert key; do [[ -f "$TLS_DIR/$f.pem.previous" ]] && mv -f "$TLS_DIR/$f.pem.previous" "$TLS_DIR/$f.pem"; done
    TLS="$old_tls"
    write_tls_snippet
    nginx_apply || true
    die "nginx 不接受這份憑證（nginx -t 失敗），已還原成原本的憑證。"
  fi
}

# 平台入口後台「HTTPS 憑證」的要求（rallydrs-tls.path → rallydrs-tls.service，以 root 執行）：
# 要求檔在入口服務帳號可以修改的資料夾，一律以入口帳號讀取與刪除（root 不跟隨符號連結），複製到 root 的暫存資料夾後
# 以與 host-tls --cert/--key 相同的檢查套用（nginx -t 失敗還原）；結果寫在 upgrade/tls_status.json（root 寫入，入口只讀）
tls_from_request() {
  local inst="$LIB_BASE/$PORTAL_CODE/instance" d st tmp action by rc msg f
  d="$inst/tls_request"
  st="$LIB_BASE/$PORTAL_CODE/upgrade"
  lock_host
  load_host_conf
  portal_installed || { warn "沒有平台入口，不處理憑證要求"; return 0; }
  [[ -d "$inst" && ! -L "$inst" && ! -L "$d" ]] || { warn "$d 不存在或是符號連結，不處理"; return 0; }
  as_portal() { runuser -u "rallydrs_$PORTAL_CODE" -- env -C / "$@"; }
  as_portal test -f "$d/request.json" -a ! -L "$d/request.json" || return 0
  tmp="$(mktemp -d)"
  chmod 700 "$tmp"
  tls_status() {  # tls_status ok(true/false) 訊息
    install -d -o root -g "rallydrs_$PORTAL_CODE" -m 750 "$st"
    OK="$1" MSG="$2" AT="$(date '+%Y-%m-%d %H:%M:%S')" python3 -c \
      'import json, os; print(json.dumps({"ok": os.environ["OK"] == "true", "at": os.environ["AT"], "message": os.environ["MSG"][:500]}, ensure_ascii=False))' \
      > "$st/tls_status.json.tmp"
    chgrp "rallydrs_$PORTAL_CODE" "$st/tls_status.json.tmp"
    chmod 640 "$st/tls_status.json.tmp"
    mv -f "$st/tls_status.json.tmp" "$st/tls_status.json"
  }
  as_portal head -c 4096 "$d/request.json" > "$tmp/request.json" 2>/dev/null || true
  read -r action by < <(python3 -c 'import json, re, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
except (OSError, ValueError):
    d = {}
a = d.get("action") if isinstance(d, dict) else None
b = str(d.get("by") or "?") if isinstance(d, dict) else "?"
print(a if a in ("custom", "self-signed") else "invalid", re.sub(r"[^A-Za-z0-9._@-]", "_", b)[:64] or "?")' "$tmp/request.json" 2>/dev/null || echo "invalid ?")
  rc=0
  if [[ "$action" == custom ]]; then
    for f in cert.pem key.pem; do
      if ! as_portal test -f "$d/$f" -a ! -L "$d/$f"; then rc=1; msg="要求缺少 $f 或是符號連結"; break; fi
      as_portal head -c 600000 "$d/$f" > "$tmp/$f" 2>/dev/null || { rc=1; msg="無法讀取 $f"; break; }
    done
  elif [[ "$action" != self-signed ]]; then
    rc=1; msg="要求檔格式不正確"
  fi
  as_portal rm -f "$d/request.json" "$d/cert.pem" "$d/key.pem" "$d/request.json.tmp" 2>/dev/null || true
  if [[ $rc == 0 ]]; then
    if [[ "$action" == custom ]]; then
      ( cmd_host_tls --cert "$tmp/cert.pem" --key "$tmp/key.pem" ) > "$tmp/log" 2>&1 || rc=$?
    else
      ( cmd_host_tls --self-signed ) > "$tmp/log" 2>&1 || rc=$?
    fi
    sed 's/\x1b\[[0-9;]*m//g' "$tmp/log" | sed 's/^/    /'
    if [[ $rc == 0 ]]; then
      msg="已套用$([[ "$action" == self-signed ]] && echo 自簽憑證)：$(openssl x509 -in "$TLS_CERT" -noout -subject -enddate 2>/dev/null | tr '\n' ' ' | sed 's/ *$//')"
    else
      msg="$(sed 's/\x1b\[[0-9;]*m//g' "$tmp/log" | grep -F '[錯誤]' | tail -n1 | sed 's/^\[錯誤\] *//')"
      msg="${msg:-套用失敗（sudo journalctl -u rallydrs-tls.service）}；已維持原本的憑證"
    fi
  fi
  rm -rf -- "${tmp:?}"
  tls_status "$([[ $rc == 0 ]] && echo true || echo false)" "$msg"
  flask_portal audit-host --action tls_apply --detail "$([[ $rc == 0 ]] || echo "失敗：")$msg（要求者 $by）" >/dev/null 2>&1 || true
  if [[ $rc == 0 ]]; then info "$msg"; else warn "$msg"; fi
  return 0
}

# ---------------------------------------------------------------- nginx

nginx_test() {
  if [[ -n "$ROOT" ]]; then nginx -t -q -c "$NGINX_DIR/nginx.conf"; else nginx -t -q; fi
}

nginx_apply() {  # 測試整體設定後重新載入；失敗時回傳 1（呼叫端負責還原）
  nginx_test >/dev/null 2>&1 || { nginx_test 2>&1 | sed 's/^/    /' >&2 || true; return 1; }
  systemctl enable -q nginx 2>/dev/null || true
  systemctl reload nginx 2>/dev/null || systemctl restart nginx
}

listen_lines() {  # listen_lines <port 與參數>：IPv4，主機有 IPv6 時加上 [::]
  echo "    listen $1;"
  [[ -s /proc/net/if_inet6 ]] && echo "    listen [::]:$1;"
  return 0
}

security_headers() {
  cat <<'EOF'
    server_tokens off;
    add_header X-Content-Type-Options nosniff always;
    add_header X-Frame-Options SAMEORIGIN always;
    add_header Referrer-Policy same-origin always;
EOF
}

write_portal() {
  install -d -m 755 "$PORTAL_DIR"
  cat > "$PORTAL_DIR/index.html.tmp" <<'EOF'
<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Rally_DailyReportSys</title>
<style>
:root{color-scheme:light dark;--bg:#f4f4f2;--card:#fcfcfb;--line:#e4e3df;--text:#0b0b0b;--muted:#52514e}
@media (prefers-color-scheme:dark){:root{--bg:#111110;--card:#1a1a19;--line:#2e2e2c;--text:#f0efec;--muted:#c3c2b7}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--text);
font:15px/1.6 system-ui,-apple-system,"Segoe UI","Microsoft JhengHei","PingFang TC",sans-serif}
main{max-width:520px;margin:16px;padding:28px 24px;background:var(--card);border:1px solid var(--line);border-radius:12px}
h1{font-size:20px;margin:0 0 8px}p{margin:8px 0;color:var(--muted)}code{font-size:14px}
</style>
</head>
<body>
<main>
<h1>Rally_DailyReportSys</h1>
EOF
  # 平台入口已安裝：這一頁是入口停止或無法回應時的替代頁（不列出任何專案）；沒有入口時是原本的說明頁
  if portal_installed; then
    echo '<p>入口暫時無法使用，請稍後再試；緊急時請洽主機管理員。</p>' >> "$PORTAL_DIR/index.html.tmp"
  else
    # $DOMAIN 已經過 valid_domain（只有小寫英數字、點與連字號），可以直接放進 HTML
    cat >> "$PORTAL_DIR/index.html.tmp" <<EOF
<p>日報系統。每個專案有自己的網址，請使用專案提供的網址登入：</p>
<p><code>https://&lt;專案代號&gt;.$DOMAIN/</code></p>
<p>不知道網址請洽專案的系統管理員。</p>
EOF
  fi
  printf '</main>\n</body>\n</html>\n' >> "$PORTAL_DIR/index.html.tmp"
  chmod 644 "$PORTAL_DIR/index.html.tmp"
  mv -f "$PORTAL_DIR/index.html.tmp" "$PORTAL_DIR/index.html"
}

unknown_host_locations() {  # 未知子網域：任何路徑一律轉到入口（/admin 開頭到 /admin），與專案的閘門相同的規則
  # 每個來源每分鐘 120 次、可突發 60 次（限速在 preaccess 階段，return 在更早的 rewrite 階段，所以先經過 try_files
  # 再到具名 location 回 303）；被限速的 429 不寫入記錄檔（記錄檔與入口讀入的量有上限，429 只在 nginx 的 error.log）
  echo "    access_log $UNKNOWN_LOG rallydrs_unknown if=\$rallydrs_unknown_log;"
  echo "    root /nonexistent;"
  echo "    limit_req_status 429;"
  echo "    location ^~ /admin { limit_req zone=rallydrs_unknown burst=60 nodelay; try_files /.rallydrs-none @rallydrs_admin; }"
  echo "    location / { limit_req zone=rallydrs_unknown burst=60 nodelay; try_files /.rallydrs-none @rallydrs_login; }"
  echo "    location @rallydrs_admin { return 303 https://$DOMAIN/admin; }"
  echo "    location @rallydrs_login { return 303 https://$DOMAIN/login; }"
}

render_host_nginx() {  # 主機層 nginx 設定（stdout）；平台入口執行中時 $DOMAIN 由入口的設定（01-rallydrs-portal.conf）回應
  echo "# 由 rallydrs host-setup 產生（主機層），重跑會覆蓋。"
  echo "# 依主機名稱分流（不依路徑）：$DOMAIN = 平台入口（入口停止或沒有安裝時是靜態頁），<專案>.$DOMAIN = 各專案"
  echo "# （rallydrs-<專案>.conf）；*.$DOMAIN 中其他的名稱（打錯的專案代號）完成 HTTPS 後轉到入口並記錄；"
  echo "# 其他主機名稱一律拒絕；直接用 IP 連線只有開啟 IP 備援入口（rallydrs ip-access）時回應。"
  echo
  echo "# 未知子網域的連線紀錄（JSON 一行一筆；平台入口的維護服務讀入稽核紀錄「疑似異常連線」）"
  echo "log_format rallydrs_unknown escape=json '{\"t\":\"\$time_iso8601\",\"ip\":\"\$remote_addr\",\"host\":\"\$host\",\"sni\":\"\$ssl_server_name\",\"m\":\"\$request_method\",\"uri\":\"\$request_uri\",\"ua\":\"\$http_user_agent\",\"st\":\$status,\"probe\":\"\$http_x_rallydrs_doctor\"}';"
  echo "map \$status \$rallydrs_unknown_log { 429 0; default 1; }"
  echo "limit_req_zone \$binary_remote_addr zone=rallydrs_unknown:2m rate=120r/m;"
  echo
  echo "# HTTP：不認得的主機名稱直接斷線；入口轉到 HTTPS（各專案的 HTTP 在專案自己的設定檔）"
  echo "server {"
  listen_lines "80 default_server"
  echo "    server_name _;"
  echo "    server_tokens off;"
  echo "    return 444;"
  echo "}"
  echo
  echo "server {"
  listen_lines 80
  echo "    server_name $DOMAIN;"
  echo "    server_tokens off;"
  echo "    return 301 https://\$host\$request_uri;"
  echo "}"
  echo
  echo "# HTTP 的未知子網域：直接轉到入口（不先轉到同一個名稱的 HTTPS）"
  echo "server {"
  listen_lines 80
  echo "    server_name *.$DOMAIN;"
  echo "    server_tokens off;"
  unknown_host_locations
  echo "}"
  echo
  if ip_on && [[ -f "$TLS_IP_SNIPPET" ]]; then
    echo
    echo "# IP 備援入口的 HTTP：轉到 https://$IP_ADDR/"
    echo "server {"
    listen_lines 80
    echo "    server_name $IP_ADDR;"
    echo "    server_tokens off;"
    echo "    return 301 https://$IP_ADDR\$request_uri;"
    echo "}"
  fi
  echo
  local plinked="${NGX_PORTAL_LINK:-}"
  if [[ -z "$plinked" ]]; then
    plinked=0
    [[ -L "$NGINX_DIR/sites-enabled/$(basename "$PORTAL_NGINX")" && -f "$PORTAL_NGINX" ]] && plinked=1
  fi
  if ip_on && [[ -f "$TLS_IP_SNIPPET" ]] && [[ "$plinked" == 1 ]] && ip_portal_in_file; then
    echo "# HTTPS 的預設站台（用 IP 連線、沒有 SNI）是平台入口設定裡的 IP 備援入口 https://$IP_ADDR/：$PORTAL_NGINX"
    echo "# 其他主機名稱完成交握後一律斷線（入口設定裡檢查 Host）"
  elif ip_on && [[ -f "$TLS_IP_SNIPPET" ]]; then
    echo "# HTTPS 的預設站台：IP 備援入口 https://$IP_ADDR/（平台入口沒有執行：靜態、中性內容）；其他主機名稱一律斷線"
    echo "server {"
    listen_lines "443 ssl default_server"
    echo "    server_name $IP_ADDR;"
    echo "    include $TLS_IP_SNIPPET;"
    security_headers
    echo "    add_header Content-Security-Policy \"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'\" always;"
    echo "    if (\$host != \"$IP_ADDR\") { return 444; }"
    echo "    root $PORTAL_DIR;"
    echo "    location = / { try_files /index.html =404; }"
    echo "    location ~ ^/(login|admin)\$ { try_files /index.html =404; }"
    echo "    location / { return 404; }"
    echo "}"
  else
    echo "# HTTPS：TLS 交握時的主機名稱（SNI）不是本系統的一律拒絕，不送出憑證（直接用 IP、沒有 SNI、其他網域）"
    echo "server {"
    listen_lines "443 ssl default_server"
    echo "    server_name _;"
    echo "    ssl_reject_handshake on;"
    echo "    server_tokens off;"
    echo "    return 444;"
    echo "}"
  fi
  echo
  echo "# HTTPS 的未知子網域（萬用 DNS 指到這台主機）：憑證涵蓋 *.$DOMAIN，完成交握後轉到入口並記錄。"
  echo "# 專案、入口與舊網址是完全相符的 server_name，一律優先；a.b.$DOMAIN 也會到這裡，但萬用憑證只涵蓋一層，瀏覽器會先警告"
  echo "server {"
  listen_lines "443 ssl"
  echo "    server_name *.$DOMAIN;"
  echo "    include $TLS_SNIPPET;"
  security_headers
  unknown_host_locations
  echo "}"
  if portal_running; then
    echo
    echo "# $DOMAIN（HTTPS）由平台入口回應：$PORTAL_NGINX"
    return 0
  fi
  echo
  echo "# 入口頁：靜態、中性內容（不含專案名稱與任何資料）"
  echo "server {"
  listen_lines "443 ssl"
  echo "    server_name $DOMAIN;"
  echo "    include $TLS_SNIPPET;"
  security_headers
  echo "    add_header Content-Security-Policy \"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'\" always;"
  echo "    root $PORTAL_DIR;"
  echo "    location = / { try_files /index.html =404; }"
  echo "    # 專案與未知子網域轉到入口的 /login、/admin：入口沒有執行時顯示這一頁"
  echo "    location ~ ^/(login|admin)\$ { try_files /index.html =404; }"
  echo "    location / { return 404; }"
  echo "}"
}

# 主機層設定與入口的設定一起換：寫入 → nginx -t → 失敗時兩個都還原（host-setup、入口 install / start / stop / remove 共用）
# swap_nginx <1 = 重寫主機層設定 | 0> [入口設定：keep | link | unlink]
swap_nginx() {
  local host="$1" portal="${2:-keep}" had_h="" had_l="" plink
  install -d "$NGINX_DIR/sites-available" "$NGINX_DIR/sites-enabled"
  plink="$NGINX_DIR/sites-enabled/$(basename "$PORTAL_NGINX")"
  # 主機層設定依入口設定是否啟用決定 443 的預設站台（IP 備援入口在入口設定或主機層設定，只能有一個）
  case "$portal" in
    link) NGX_PORTAL_LINK=0; [[ -f "$PORTAL_NGINX" ]] && NGX_PORTAL_LINK=1 ;;
    unlink) NGX_PORTAL_LINK=0 ;;
    *) NGX_PORTAL_LINK=0; [[ -L "$plink" && -f "$PORTAL_NGINX" ]] && NGX_PORTAL_LINK=1 ;;
  esac
  if [[ "$host" == 1 ]]; then
    write_portal
    ensure_unknown_log   # 主機層設定的 access_log：nginx -t 會開檔，資料夾要先存在
    (umask 077; render_host_nginx > "$HOST_NGINX.tmp")
    chmod 600 "$HOST_NGINX.tmp"
    [[ -f "$HOST_NGINX" ]] && cp -p "$HOST_NGINX" "$HOST_NGINX.previous" && had_h=1
    mv -f "$HOST_NGINX.tmp" "$HOST_NGINX"
    ln -sfn "$HOST_NGINX" "$NGINX_DIR/sites-enabled/$(basename "$HOST_NGINX")"
  fi
  [[ -L "$plink" ]] && had_l=1
  case "$portal" in
    link) [[ -f "$PORTAL_NGINX" ]] && ln -sfn "$PORTAL_NGINX" "$plink" ;;
    unlink) rm -f "$plink" ;;
  esac
  # 系統預設站台也是 default_server，會衝突
  if [[ -L "$NGINX_DIR/sites-enabled/default" ]]; then rm -f "$NGINX_DIR/sites-enabled/default"; info "停用 nginx 預設站台"; fi
  NGX_PORTAL_LINK=""
  if nginx_apply; then
    rm -f "$HOST_NGINX.previous"
    return 0
  fi
  if [[ "$host" == 1 ]]; then
    if [[ -n "$had_h" ]]; then mv -f "$HOST_NGINX.previous" "$HOST_NGINX"; else rm -f "$HOST_NGINX" "$NGINX_DIR/sites-enabled/$(basename "$HOST_NGINX")"; fi
  fi
  if [[ -n "$had_l" ]]; then ln -sfn "$PORTAL_NGINX" "$plink"; else rm -f "$plink"; fi
  nginx_apply || true
  return 1
}

write_host_nginx() {
  step "nginx 入口頁與預設站台"
  local mode=keep
  if portal_installed; then
    if portal_running && [[ -f "$PORTAL_NGINX" ]]; then mode="link"; else mode="unlink"; fi
  fi
  if portal_running && [[ ! -f "$PORTAL_NGINX" ]]; then
    warn "平台入口的 nginx 設定 $PORTAL_NGINX 不存在：$DOMAIN 暫時沒有回應，請執行 sudo rallydrs portal install"
  fi
  swap_nginx 1 "$mode" || die "nginx 設定錯誤（見上方訊息），已還原。"
  info "$HOST_NGINX"
}

proxy_lines() {
  # X-Rallydrs-Proxy：這個專案的代理權杖（app.env 的 DR_PROXY_TOKEN）。網頁服務只接受帶有正確權杖的請求，
  # 主機上的其他帳號（其他專案的服務帳號）不能直接連到 127.0.0.1 的連接埠繞過 nginx、偽造來源 IP
  # IP 備援站台：Host 固定是這個站台的「IP:連接埠」（PX_HOST），Cookie 只轉送本站自己的（PX_COOKIE）
  local host="${PX_HOST:-\$host}"
  cat <<EOF
        proxy_pass http://127.0.0.1:$PORT;
        proxy_set_header X-Rallydrs-Proxy "$PROXY_TOKEN";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header X-Forwarded-Host $host;
        proxy_read_timeout 180s;   # PDF 第一次產生約 20 秒
        # 應用程式自己也送這三個標頭，隱藏掉避免與 server 層的 add_header 重複
        proxy_hide_header X-Content-Type-Options;
        proxy_hide_header X-Frame-Options;
        proxy_hide_header Referrer-Policy;
EOF
  if [[ -n "${PX_COOKIE:-}" ]]; then echo "        proxy_set_header Cookie \"$PX_COOKIE\";"; fi
  return 0
}

instance_locations() {  # 入口或專案的 server 區塊內的 location（網域與 IP 備援站台相同；proxy_lines 依 PX_HOST / PX_COOKIE）
  local zone="rallydrs_${P}_login"
  if is_portal_p; then
    echo "    error_page 502 503 504 = @down;"
  fi
  if is_portal_p; then
    echo
    echo "    # 靜態檔：程式目錄（root 擁有、所有人可讀），不是資料"
    echo "    location /static/ {"
    echo "        alias $P_CODE/app/static/;"
    echo "        expires 7d;"
    echo "    }"
  fi
  # 專案的靜態檔與 /healthz 由網頁服務回應（直接訪問的閘門：沒有本專案 cookie 的請求轉到入口；/healthz 只接受本機）；
  # 與 AUTH_MODE 無關，portal-enable / portal-disable 不需要重新產生 nginx 設定
  echo
  echo "    location ~ ^/(login|admin)/?\$ {"
  echo "        limit_req zone=$zone burst=20 nodelay;"
  echo "        limit_req_status 429;"
  proxy_lines
  echo "    }"
  echo
  if is_portal_p; then
    # 進入專案（/go/<專案> 發出進入票）：每個來源每分鐘 60 次，可突發 30 次
    echo "    location ^~ /go/ {"
    echo "        limit_req zone=rallydrs_portal_go burst=30 nodelay;"
    echo "        limit_req_status 429;"
    proxy_lines
    echo "    }"
    echo
    echo "    # 入口網頁服務停止或沒有回應時：靜態替代頁（不含專案名稱）"
    echo "    location @down {"
    echo "        root $PORTAL_DIR;"
    echo "        try_files /index.html =503;"
    echo "    }"
  else
    # 從入口進入（進入票）與主機救援連結：另一個限速區，與入口的 /go/ 相同（每個來源每分鐘 60 次，可突發 30 次）。
    # 進入票有簽章且只能用一次、救援連結是 256 位元亂數，沒有猜測的問題；權限變更或換專案時會自動重新進入，
    # 同一個 NAT 後面的多位使用者在切換當天一起重新進入，不能與登入頁共用每分鐘 10 次的限制
    echo "    location ~ ^/portal/(start|enter|rescue)(/|\$) {"
    echo "        limit_req zone=rallydrs_${P}_entry burst=30 nodelay;"
    echo "        limit_req_status 429;"
    proxy_lines
    echo "    }"
  fi
  if is_portal_p; then
    echo
    echo "    # 部署檢查只允許本機"
    echo "    location = /healthz {"
    echo "        allow 127.0.0.1;"
    echo "        allow ::1;"
    echo "        deny all;"
    proxy_lines
    echo "    }"
  fi
  echo
  echo "    location / {"
  if ! is_portal_p; then
    echo "        limit_req zone=rallydrs_${P}_anon burst=60 nodelay;"
    echo "        limit_req zone=rallydrs_${P}_ck burst=600 nodelay;"
    echo "        limit_req_status 429;"
  fi
  proxy_lines
  echo "    }"
}

ip_block_wanted() {  # 這個執行個體的 nginx 設定要有 IP 備援站台（入口：443；專案：已分配 IP_PORT）
  ip_on && [[ -f "$TLS_IP_SNIPPET" ]] && { is_portal_p || [[ "${IP_PORT:-}" =~ ^[0-9]+$ ]]; }
}

render_project_nginx() {
  local zone="rallydrs_${P}_login" h legacy=() ipb=0
  ip_block_wanted && ipb=1
  if is_portal_p; then echo "# 由 rallydrs portal install / upgrade 產生（平台入口 https://$P_HOSTNAME/），重跑會覆蓋。"
  else echo "# 由 rallydrs --project $P install / upgrade 產生（只屬於專案 $P），重跑會覆蓋。"; fi
  # 登入頁限速（每個來源每分鐘 10 次，可突發 20 次）：擋大量猜密碼，也避免把請求灌到 AD。每個專案自己的計數區。
  echo "limit_req_zone \$binary_remote_addr zone=$zone:10m rate=10r/m;"
  if is_portal_p; then echo "limit_req_zone \$binary_remote_addr zone=rallydrs_portal_go:10m rate=60r/m;"
  else
    echo "limit_req_zone \$binary_remote_addr zone=rallydrs_${P}_entry:10m rate=60r/m;"
    # 防洪（網頁服務的閘門一律轉到入口並記錄）：沒有帶本專案 cookie（session 或登入標記）的請求每個來源每分鐘
    # 120 次、可突發 60 次；帶 cookie 的請求（cookie 名稱任何人都能送，不能因此不限速）每個來源每分鐘 1800 次、
    # 可突發 600 次（公司出口共用一個 IP 的大量使用者也夠用）。兩個鍵值互斥：空字串的那一個不計
    echo "map \$http_cookie \$rallydrs_${P}_anon {"
    echo "    default \$binary_remote_addr;"
    echo "    \"~(?:^|;)\\s*(?:__Host-)?rallydrs_${P}(?:_seen)?=\" \"\";"
    echo "}"
    echo "map \$rallydrs_${P}_anon \$rallydrs_${P}_ck {"
    echo "    \"\" \$binary_remote_addr;"
    echo "    default \"\";"
    echo "}"
    echo "limit_req_zone \$rallydrs_${P}_anon zone=rallydrs_${P}_anon:1m rate=120r/m;"
    echo "limit_req_zone \$rallydrs_${P}_ck zone=rallydrs_${P}_ck:10m rate=1800r/m;"
  fi
  if [[ $ipb == 1 ]]; then
    echo "# IP 備援入口：瀏覽器把同一個 IP 所有連接埠的 cookie 都送來，只轉送本站自己的 cookie"
    ip_cookie_maps
  fi
  if ! is_portal_p; then
    echo
    echo "# HTTP 轉到 HTTPS（主機層的 *.$DOMAIN 把未知子網域直接轉到入口；專案自己的名稱在這裡）"
    echo "server {"
    listen_lines 80
    echo "    server_name $P_HOSTNAME;"
    echo "    server_tokens off;"
    echo "    return 301 https://\$host\$request_uri;"
    echo "}"
  fi
  echo
  echo "server {"
  listen_lines "443 ssl"
  echo "    server_name $P_HOSTNAME;"
  echo "    include $TLS_SNIPPET;"
  security_headers
  echo "    client_max_body_size ${UPLOAD_CEILING_MB}m;   # 實際上限在系統設定頁設定"
  instance_locations
  echo "}"
  if [[ $ipb == 1 ]]; then
    echo
    echo "server {"
    if is_portal_p; then
      echo "    # rallydrs-ip-portal $IP_ADDR"
      echo "    # IP 備援入口（DNS 無法使用時）：https://$IP_ADDR/ 是平台入口；用 IP 連線的瀏覽器不送 SNI，所以是 443 的預設站台"
      listen_lines "443 ssl default_server"
      ip_server_head ""
      PX_HOST="\"$IP_ADDR\"" PX_COOKIE="\$rallydrs_${P}_ipck0\$rallydrs_${P}_ipck1\$rallydrs_${P}_ipck2" instance_locations
    else
      echo "    # IP 備援入口（DNS 無法使用時）：https://$IP_ADDR:$IP_PORT/ 是專案 $P；沒有入口簽發的工作階段一律轉到 https://$IP_ADDR/"
      listen_lines "$IP_PORT ssl"
      ip_server_head "$IP_PORT"
      PX_HOST="\"$IP_ADDR:$IP_PORT\"" PX_COOKIE="\$rallydrs_${P}_ipck0\$rallydrs_${P}_ipck1\$rallydrs_${P}_ipck2" instance_locations
    fi
    echo "}"
  fi
  # 舊版網址（轉換前的主機名稱）轉到新網址
  for h in ${LEGACY_HOSTS//,/ }; do [[ -n "$h" ]] && legacy+=("$h"); done
  if ((${#legacy[@]})); then
    echo
    echo "# 舊版網址轉到新網址（install.conf 的 LEGACY_HOSTS）"
    echo "server {"
    listen_lines 80
    listen_lines "443 ssl"
    echo "    server_name ${legacy[*]};"
    echo "    include $TLS_SNIPPET;"
    echo "    server_tokens off;"
    echo "    return 301 https://$P_HOSTNAME\$request_uri;"
    echo "}"
  fi
}

write_project_nginx() {
  step "nginx：$P_HOSTNAME → 127.0.0.1:$PORT"
  [[ -f "$TLS_SNIPPET" ]] || die "主機層 nginx 尚未設定：先執行 sudo rallydrs host-setup"
  PROXY_TOKEN="$(env_get "$P_ENV" DR_PROXY_TOKEN)"
  [[ "$PROXY_TOKEN" =~ ^[0-9a-f]{32,128}$ ]] || die "$P_ENV 的 DR_PROXY_TOKEN 不正確（重跑 sudo rallydrs --project $P install 會重新產生）"
  install -d "$NGINX_DIR/sites-available" "$NGINX_DIR/sites-enabled"
  # 含代理權杖：只有 root 可讀（nginx 主程序以 root 讀取設定）
  (umask 077; render_project_nginx > "$P_NGINX.tmp")
  local had=""
  [[ -f "$P_NGINX" ]] && cp -p "$P_NGINX" "$P_NGINX.previous" && had=1
  mv -f "$P_NGINX.tmp" "$P_NGINX"
  if is_portal_p; then
    # 入口：主機層設定（$DOMAIN 的靜態頁拿掉或放回）在同一次 nginx -t 一起換，失敗時兩個都還原
    local link=link
    [[ "${PORTAL_STOPPED:-}" == 1 ]] && link="unlink"
    if swap_nginx 1 "$link"; then rm -f "$P_NGINX.previous"; info "$P_NGINX"; return 0; fi
    if [[ -n "$had" ]]; then mv -f "$P_NGINX.previous" "$P_NGINX"; else rm -f "$P_NGINX" "$P_NGINX_LINK"; fi
    nginx_apply || true
    die "nginx 不接受平台入口的設定（見上方訊息），已還原成原本的設定。"
  fi
  ln -sfn "$P_NGINX" "$P_NGINX_LINK"
  if nginx_apply; then
    rm -f "$P_NGINX.previous"
    info "$P_NGINX"
  else
    # 只還原這個專案自己的檔案
    if [[ -n "$had" ]]; then mv -f "$P_NGINX.previous" "$P_NGINX"; else rm -f "$P_NGINX" "$P_NGINX_LINK"; fi
    nginx_apply || true
    die "nginx 不接受專案 $P 的設定（見上方訊息），已還原成原本的設定。"
  fi
}

# ---------------------------------------------------------------- host-setup

domain_blockers() {  # 不能變更網域的原因：已安裝的平台入口與專案，一行一個
  local i
  for i in $(instances); do
    # 舊版轉換中（migrate-legacy，主機層設定還沒做）：這次要轉換的專案已有的設定是之前轉換後又退回舊版留下的，
    # 不算已有的專案（轉換會重新產生它的 app.env、nginx 設定與登記資料）
    if [[ "${RALLYDRS_FROM_MIGRATE:-}" == 1 && -n "${MIGRATE_PROJECT:-}" && "$i" == "$MIGRATE_PROJECT" ]] \
       && [[ -n "$(conf_value "$ETC_BASE/$i/install.conf" MIGRATED_FROM)" ]]; then
      continue
    fi
    echo "$i"
  done
  return 0
}

cmd_host_setup() {
  need_root
  local o_ntp="" o_domain="" o_repo="" o_branch="" o_ip="" o_ipmode=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --ntp) o_ntp="$2"; shift 2 ;;
      --domain) o_domain="$2"; shift 2 ;;
      --repo) o_repo="$2"; shift 2 ;;
      --branch) o_branch="$2"; shift 2 ;;
      --offline) OPT_OFFLINE=1; shift ;;
      --ip) [[ $# -ge 2 ]] || die "--ip 需要 IPv4 位址"; o_ip="$2"; o_ipmode=on; shift 2 ;;
      --ip-access) o_ipmode=on; shift ;;
      --no-ip-access) o_ipmode=off; shift ;;
      *) die "host-setup 不認得的選項 $1（--ntp、--domain、--repo、--branch、--offline、--ip、--no-ip-access）" ;;
    esac
  done
  [[ "$o_ipmode" == off && -n "$o_ip" ]] && die "--ip 與 --no-ip-access 不能同時使用"
  lock_host
  load_host_conf
  [[ -n "$o_ntp" ]] && NTP="$o_ntp"
  [[ -n "$o_repo" ]] && HOST_REPO="$o_repo"
  [[ -n "$o_branch" ]] && HOST_BRANCH="$o_branch"
  if [[ -n "$o_domain" ]]; then
    valid_domain "$o_domain"; o_domain="$REPLY"
    if [[ "$o_domain" != "$DOMAIN" ]]; then
      local blocking
      blocking="$(domain_blockers | tr '\n' ' ' | sed 's/ *$//')"
      [[ -z "$blocking" ]] || die "已有專案或平台入口（$blocking）時不能把網域從 $DOMAIN 改成 $o_domain（每個專案的網址、Cookie、進入票與憑證都依網域設定）。"
    fi
    DOMAIN="$o_domain"
  fi
  # 舊版單一系統的 nginx 站台是 default_server，與入口頁衝突：必須先轉換
  if [[ -e "$NGINX_DIR/sites-enabled/dailyreport" && "${RALLYDRS_FROM_MIGRATE:-}" != 1 ]]; then
    die "這台主機有舊版日報系統（$LEGACY_DIR）。請改執行 sudo rallydrs migrate-legacy --project cfxd --domain ${o_domain:-<網域>}（會一併完成主機設定；--domain 沒有指定時用 $DEFAULT_DOMAIN）。"
  fi
  # IP 備援入口：沒有設定過時預設開啟（IP 自動偵測）；--ip 指定、--no-ip-access 關閉；之後用 rallydrs ip-access 切換
  local ip_before="${IP_ACCESS:-}|${IP_ADDR:-}" ip_old=("${IP_ACCESS:-}" "${IP_ADDR:-}" "${IP_ADDR_SET:-}")
  ip_decide "$o_ipmode" "$o_ip"
  local t0=$SECONDS
  if [[ "${PKGS_DONE:-}" != 1 ]]; then preflight; install_packages; fi
  setup_ntp
  update_host_src
  local drift_before
  drift_before="$(host_drift "$(src_dir)")"
  # 專案服務的 drop-in 以 SupplementaryGroups=rallydrs_portalc 執行：群組必須先存在，否則 systemd 拒絕啟動
  ensure_client_group
  install_host_units
  install_tmpfiles
  install -d -m 755 "$ETC_BASE" "$OPT_BASE" "$LIB_BASE" "$BAK_BASE"
  setup_postgresql
  ensure_tls
  if [[ -n "$(instances)" ]]; then
    # 已有入口或專案：IP 備援入口的憑證、連接埠、所有 nginx 設定與 app.env 一起套用。host.conf 先只更新網域與憑證、
    # IP 設定沿用原本的，套用成功後才寫入新的 IP 設定：nginx 不接受而停止時，host.conf 仍與 nginx、app.env 一致
    ( IP_ACCESS="${ip_old[0]}" IP_ADDR="${ip_old[1]}" IP_ADDR_SET="${ip_old[2]}"; save_host_conf )
    step "IP 備援入口：$(ip_on && echo "開啟（https://$IP_ADDR/）" || echo 關閉)"
    ip_access_apply
    save_host_conf
    write_host_nginx
  else
    save_host_conf
    ensure_ip_tls
    write_host_nginx
  fi
  if portal_installed && [[ "$ip_before" != "${IP_ACCESS:-}|${IP_ADDR:-}" ]]; then
    flask_portal audit-host --action ip_access --detail "IP 備援入口$(ip_on && echo "開啟：https://$IP_ADDR/" || echo 關閉)（host-setup）" >/dev/null 2>&1 || true
  fi
  echo "${G}${B}主機設定完成${N}（$(( SECONDS - t0 )) 秒）：$(portal_installed && echo 平台入口 || echo 入口頁) https://$DOMAIN/"
  if ip_on; then
    local line
    info "IP 備援入口（DNS 無法使用時；關閉：sudo rallydrs ip-access off）："
    while IFS= read -r line; do info "  $line"; done < <(ip_summary_lines)
    [[ -z "$(instances)" ]] && info "  平台入口 https://$IP_ADDR/（專案安裝後各自分配連接埠，從 $IP_PORT_FIRST 開始）"
    ip_firewall_hint
  elif [[ "${IP_ACCESS:-}" == 0 ]]; then
    info "IP 備援入口：已關閉（開啟：sudo rallydrs ip-access on）"
  fi
  if [[ "$drift_before" == *.service* && -n "$(projects)" ]]; then
    info "服務範本已更新：已在執行的專案重新啟動後才會套用（例如 sudo rallydrs --project <代號> restart）"
  fi
  [[ "${RALLYDRS_FROM_MIGRATE:-}" == 1 ]] && return 0
  if portal_installed; then info "安裝專案：sudo rallydrs --project <代號> install --name <顯示名稱>"
  else info "下一步：sudo rallydrs portal install [--platform-group \"<平台管理員 AD 群組 DN>\"]，再安裝專案 sudo rallydrs --project <代號> install --name <顯示名稱>"; fi
}

# ---------------------------------------------------------------- 專案：帳號、程式、套件、資料夾、設定

create_project_user() {
  step "系統帳號 $P_USER"
  getent group "$P_USER" >/dev/null || groupadd --system "$P_USER"
  if id "$P_USER" >/dev/null 2>&1; then info "已存在"
  else
    useradd --system --gid "$P_USER" --home-dir "$P_LIB" --no-create-home --shell /usr/sbin/nologin \
      --comment "Rally_DailyReportSys $P" "$P_USER"
    info "已建立（群組 $P_USER）"
  fi
}

fetch_code() {
  step "程式碼 $P_CODE"
  if [[ -d "$P_CODE/.git" ]]; then
    info "已存在：$(cat "$P_CODE/VERSION" 2>/dev/null || echo ?)（$(git -C "$P_CODE" rev-parse --short HEAD)）；更新請用 upgrade"
  else
    install -d -m 755 "$OPT_BASE"
    if ! git clone -q --branch "$BRANCH" "$REPO" "$P_CODE" 2>/dev/null; then
      # 無法連線時從主機的程式來源複製（離線安裝），之後的升級仍從 $REPO 取得
      [[ -d "$HOST_SRC/.git" ]] || die "下載 $REPO 失敗（檢查網路或 https_proxy）。"
      warn "無法從 $REPO 下載，改用主機上的 $HOST_SRC"
      rm -rf "$P_CODE"
      git clone -q "$HOST_SRC" "$P_CODE"
      git -C "$P_CODE" remote set-url origin "$REPO"
    fi
    info "$(cat "$P_CODE/VERSION" 2>/dev/null || echo ?)（$(git -C "$P_CODE" rev-parse --short HEAD)）"
  fi
  [[ -f "$P_CODE/wsgi.py" && -d "$P_CODE/migrations" ]] || die "$P_CODE 不是 v5 以上的程式（缺少 migrations/）。"
}

setup_code_perms() {
  # 程式碼屬於 root（服務帳號只能讀），nginx 需要讀 static
  chown -hR root:root "$P_CODE"
  chmod 755 "$P_CODE"
  find "$P_CODE" -path "$P_VENV" -prune -o ! -type l -exec chmod go+rX,go-w {} +
}

setup_venv() {
  step "安裝 Python 套件（第一次約需數分鐘）"
  [[ -x "$P_VENV/bin/python" ]] || python3 -m venv "$P_VENV"
  "$P_VENV/bin/pip" install -q --disable-pip-version-check --upgrade pip 2>/dev/null || warn "pip 無法更新（離線？），沿用目前的版本"
  # 只安裝預先編譯好的套件（wheel）：主機不需要編譯器，套件版本不支援這版 Python 時直接說明原因
  "$P_VENV/bin/pip" install -q --disable-pip-version-check --only-binary=:all: -r "$P_CODE/requirements.txt" \
    || die "Python 套件安裝失敗。若訊息是 \"No matching distribution\"，代表某個套件沒有支援 Python $("$P_VENV/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])') 的版本，請回報；網路問題請檢查 https_proxy / PIP_INDEX_URL 後重跑。"
  info "$("$P_VENV/bin/python" --version)，$("$P_VENV/bin/pip" list 2>/dev/null | wc -l) 個套件"
}

ocr_models() {  # ocr_models <venv>：rapidocr 版本與模型檔數
  "$1/bin/python" - <<'PY' 2>/dev/null || echo "- 0 -"
import importlib.metadata as m, pathlib, rapidocr
d = pathlib.Path(rapidocr.__file__).parent
print(m.version("rapidocr"), len(list(d.rglob("*.onnx"))), d)
PY
}

ensure_ocr_model() {
  step "截圖 OCR 模型"
  local ver n dir v sv sn sd
  read -r ver n dir <<< "$(ocr_models "$P_VENV")"
  if (( n >= 3 )); then info "已有 $n 個模型檔"; return; fi
  # 同一版 rapidocr 的模型可以直接複製：其他專案或舊版安裝已下載過時不必再連線（離線主機）
  for v in "$OPT_BASE"/*/.venv "$LEGACY_DIR/.venv"; do
    [[ -x "$v/bin/python" && "$v" != "$P_VENV" ]] || continue
    read -r sv sn sd <<< "$(ocr_models "$v")"
    if [[ "$sv" == "$ver" ]] && (( sn >= 3 )); then
      rsync -a --include='*/' --include='*.onnx' --exclude='*' "$sd/" "$dir/"
      read -r ver n dir <<< "$(ocr_models "$P_VENV")"
      if (( n >= 3 )); then info "從 $v 複製 $n 個模型檔（rapidocr $ver）"; return; fi
    fi
  done
  if [[ "${OPT_SKIP_OCR:-0}" == 1 ]]; then warn "略過（--skip-ocr-model）"; return; fi
  "$P_VENV/bin/python" -c "from rapidocr import RapidOCR; RapidOCR()" >/dev/null 2>&1 \
    || die "OCR 模型下載失敗（需要連線到模型下載站）。可加 --skip-ocr-model 先完成安裝，之後再重跑 install。"
  info "完成"
}

# 資料夾由服務帳號寫入：root 操作前先移除符號連結（應用程式不會建立），避免 root 透過連結改到資料夾外的檔案
sanitize_instance() { [[ -d "$P_INST" && ! -L "$P_INST" ]] && find "$P_INST" -xdev -type l -delete; return 0; }

as_user() {  # 以專案帳號執行：寫入服務帳號可以修改的資料夾（instance、備份位置）一律用專案帳號，root 不寫入
  runuser -u "$P_USER" -- env -C / "$@"
}

clear_pdf_cache() {  # 以專案帳號刪除（服務執行中也安全：不會透過符號連結刪到別的地方）
  [[ -d "$P_INST" && ! -L "$P_INST" ]] || return 0
  as_user find "$P_INST/pdf_cache" -xdev -mindepth 1 -delete 2>/dev/null || true
  return 0
}

# 呼叫前必須已停止這個專案的服務（stop_project_units）：root 只操作 $P_INST 本身（上層 $P_LIB 屬於 root，
# 服務帳號無法替換），裡面的子資料夾由專案帳號建立
setup_project_dirs() {
  step "資料夾與權限"
  install -d -m 755 "$ETC_BASE" "$LIB_BASE" "$BAK_BASE"
  install -d -o root -g "$P_USER" -m 750 "$P_ETC" "$P_LIB" "$P_STATE"
  install -d -o "$P_USER" -g "$P_USER" -m 700 "$P_INST" "$P_BAK"
  sanitize_instance
  chown -hR "$P_USER:$P_USER" "$P_INST"
  chmod 700 "$P_INST"
  local d
  for d in uploads templates fonts check_reports pdf_cache; do as_user install -d -m 750 "$P_INST/$d"; done
  info "資料 $P_INST、備份 $P_BAK（擁有者 $P_USER，其他帳號不能讀）"
}

auto_workers() {
  local cpu mem w
  cpu=$(nproc)
  mem=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo)
  w=$(( cpu * 2 + 1 ))
  (( w > 5 )) && w=5
  (( mem < 4 && w > 2 )) && w=2
  echo "$w"
}

write_app_env() {
  step "設定檔 $P_ENV"
  install -d -o root -g "$P_USER" -m 750 "$P_ETC"
  if [[ ! -f "$P_ENV" ]]; then
    (umask 077; cat > "$P_ENV" <<EOF
# 由 rallydrs 產生的專案 $P 基礎設施設定（systemd EnvironmentFile），平常不需要修改。
# AD、上傳上限、備份、健康檢查、範本、Microsoft 365、Teams、AI 金鑰都在網頁「系統設定」設定（存在這個專案自己的資料庫）。
SECRET_KEY=$(openssl rand -hex 32)
AUTH_MODE=$(new_auth_mode)
EOF
    )
    [[ -n "${LEGACY_SECRET_LINE:-}" ]] && info "已產生" || info "已產生（含這個專案專用的隨機 SECRET_KEY）"
  else
    info "已存在，只更新安裝腳本管理的項目（SECRET_KEY 不變）"
  fi
  [[ -n "${LEGACY_SECRET_LINE:-}" ]] && set_env_line "$P_ENV" SECRET_KEY "$LEGACY_SECRET_LINE"
  # nginx → 網頁服務的代理權杖（每個專案不同；已有就沿用）
  [[ "$(env_get "$P_ENV" DR_PROXY_TOKEN)" =~ ^[0-9a-f]{32,128}$ ]] || set_env "$P_ENV" DR_PROXY_TOKEN "$(openssl rand -hex 32)"
  local name="$NAME"
  [[ "$name" == *[[:space:]]* ]] && name="\"$name\""
  set_env "$P_ENV" DR_PROJECT "$P"
  set_env "$P_ENV" DR_PROJECT_NAME "$name"
  set_env "$P_ENV" DR_PROFILE "$PROFILE"
  set_env "$P_ENV" DR_PROFILE_DIR "$PROFILE_DIR"
  if is_portal_p; then
    set_env "$P_ENV" DR_KIND portal
    set_env "$P_ENV" DR_PORTAL_DOMAIN "$DOMAIN"
    set_env "$P_ENV" DR_PORTAL_KEYS_DIR "$PORTAL_KEYS"
    set_env "$P_ENV" DR_PORTAL_REGISTRY_DIR "$PORTAL_REG"
    set_env "$P_ENV" DR_PORTAL_SOCKET "$PORTAL_SOCK"
    set_env "$P_ENV" AUTH_MODE ldap
  else
    # 入口的網址、公鑰與 socket 一律寫入（AUTH_MODE=ldap 時不使用）；改用入口登入：portal-enable
    set_env "$P_ENV" DR_PORTAL_URL "https://$DOMAIN"
    set_env "$P_ENV" DR_PORTAL_PUBKEY_FILE "$P_PUB"
    set_env "$P_ENV" DR_PORTAL_SOCKET "$PORTAL_SOCK"
  fi
  set_env "$P_ENV" DR_INSTANCE_DIR "$P_INST"
  set_env "$P_ENV" DR_DIR "$P_CODE"
  set_env "$P_ENV" DR_BACKUP_DIR "$P_BAK"
  set_env "$P_ENV" UPGRADE_STATE_DIR "$P_STATE"
  set_env "$P_ENV" DATABASE_URL "postgresql+psycopg:///$P_DB?host=/var/run/postgresql"
  set_env "$P_ENV" PUBLIC_URL "https://$P_HOSTNAME"
  # IP 備援入口（host.conf 的 IP_ACCESS / IP_ADDR 與 install.conf 的 IP_PORT；關閉時空白）
  set_env "$P_ENV" DR_IP_URL "$(ip_url_of "$P")"
  is_portal_p || set_env "$P_ENV" DR_PORTAL_IP_URL "$(ip_url_of "$PORTAL_CODE")"
  set_env "$P_ENV" BEHIND_PROXY 1
  set_env "$P_ENV" COOKIE_SECURE 1
  set_env "$P_ENV" DR_NO_DOTENV 1
  set_env "$P_ENV" DR_PORT "$PORT"
  set_env "$P_ENV" DR_WEB_WORKERS "${WORKERS:-$(auto_workers)}"
  chown root:"$P_USER" "$P_ENV"
  chmod 640 "$P_ENV"
}

new_auth_mode() {  # 新的 app.env：平台入口已安裝的專案直接用入口登入（轉換舊版時一律 ldap）
  if ! is_portal_p && [[ "${FORCE_LDAP:-0}" != 1 ]] && portal_installed; then echo portal; else echo ldap; fi
}

validate_project_conf() {
  local k
  [[ "$NAME" != *[\"\\\$\`\']* && ${#NAME} -le 40 ]] || die "顯示名稱不可包含引號、反斜線、\$ 或 \`，最多 40 個字元。"
  [[ -z "$WORKERS" || "$WORKERS" =~ ^[1-9][0-9]?$ ]] || die "--workers 需為 1～99"
  [[ -z "$PORT" || "$PORT" =~ ^[0-9]+$ ]] || die "PORT 需為數字"
  for k in MEM_WEB MEM_OCR MEM_AI MEM_MAINT; do
    [[ "${!k}" =~ ^([0-9]+[KMGT]?|infinity)$ ]] || die "$k='${!k}' 格式不正確（例如 1G、1536M、infinity）"
  done
  for k in CPU_WEB CPU_OCR CPU_AI CPU_MAINT; do
    [[ "${!k}" =~ ^([0-9]+%)?$ ]] || die "$k='${!k}' 格式不正確（例如 100%、200%；空白 = 不限制）"
  done
}

alloc_port() {  # 連接埠在這台主機的所有專案之間不重複（在主機鎖內執行）
  local f p used=()
  for f in "$ETC_BASE"/*/install.conf; do
    [[ -f "$f" && "$f" != "$P_CONF" ]] || continue
    p="$(conf_value "$f" PORT)"
    [[ -n "$p" ]] && used+=("$p")
  done
  if [[ -n "$PORT" ]]; then
    for p in "${used[@]}"; do [[ "$p" == "$PORT" ]] && die "連接埠 $PORT 已被其他專案使用（/etc/rallydrs/*/install.conf）。"; done
    return 0
  fi
  for ((p = PORT_FIRST; p <= PORT_LAST; p++)); do
    [[ " ${used[*]} " == *" $p "* ]] && continue
    [[ -n "$(ss -ltnH "sport = :$p" 2>/dev/null)" ]] && continue
    PORT=$p
    info "分配連接埠 $PORT"
    return 0
  done
  die "$PORT_FIRST～$PORT_LAST 沒有可用的連接埠。"
}

# ---------------------------------------------------------------- 專案：文件格式設定檔

builtin_profiles() { local d; for d in "$P_CODE"/app/profile/builtin/*/profile.toml; do [[ -f "$d" ]] && basename "$(dirname "$d")"; done | tr '\n' ' '; return 0; }

default_profile() {  # 沒有指定時：與專案同名的內建設定檔（例如 cfxd）；沒有則空白
  [[ -f "$P_CODE/app/profile/builtin/$P/profile.toml" ]] && echo "$P"
  return 0
}

stage_profile() {  # stage_profile <來源目錄>：只複製 .toml 與 .json（不含符號連結）到 profile.new（root:<服務群組>，0750 / 0640）
  local src="$1" rel n=0
  [[ -d "$src" && -f "$src/profile.toml" ]] || die "$src 不是文件格式設定檔目錄（找不到 profile.toml）"
  src="$(cd "$src" && pwd -P)"
  install -d -o root -g "$P_USER" -m 750 "$P_ETC"
  rm -rf "$P_PROFILE_STAGE"
  install -d -o root -g "$P_USER" -m 750 "$P_PROFILE_STAGE"
  while IFS= read -r -d '' rel; do
    rel="${rel#./}"
    install -D -o root -g "$P_USER" -m 640 "$src/$rel" "$P_PROFILE_STAGE/$rel"
    n=$((n + 1))
  done < <(cd "$src" && find . -type f \( -name '*.toml' -o -name '*.json' \) -print0)
  find "$P_PROFILE_STAGE" -type d -exec chown root:"$P_USER" {} + -exec chmod 750 {} +
  PROFILE_STAGED=1
  info "複製 $n 個檔案（.toml / .json）到 $P_PROFILE_STAGE 檢查"
}

profile_validate() {  # profile_validate <目錄> [代號]：以服務帳號讀取並檢查設定檔（不需要資料庫與 app.env）；stdout 印出代號
  profile_check_as "$P_USER" "$P_CODE" "$1" "${2:-}" --perms
}

profile_check_as() {  # profile_check_as <帳號> <程式目錄> <設定檔目錄> <代號或空白> [--perms]：python -m app.profile check
  runuser -u "$1" -- env -i -C "$2" PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    HOME=/ LANG=C.UTF-8 "$2/.venv/bin/python" -I -c '
import sys
sys.path.insert(0, ".")
from app.profile.__main__ import main
sys.exit(main(sys.argv[1:]))' check "$3" --id "$4" "${@:5}"
}

profile_check_uninstalled() {  # 尚未安裝的專案：用這台主機已安裝專案的程式，以 nobody 檢查一份暫存複本（權限在 install 時再檢查）
  [[ $# -eq 1 ]] || die "用法：rallydrs --project $P profile check <設定檔目錄>"
  local src="$1" f d code="" tmp rel id
  [[ -d "$src" && -f "$src/profile.toml" ]] || die "$src 不是文件格式設定檔目錄（找不到 profile.toml）"
  for f in "$ETC_BASE"/*/install.conf; do
    [[ -f "$f" ]] || continue
    is_reserved "$(basename "$(dirname "$f")")" && continue   # 平台入口沒有文件格式設定檔
    d="$OPT_BASE/$(basename "$(dirname "$f")")"
    if [[ -x "$d/.venv/bin/python" && -f "$d/app/profile/__main__.py" ]]; then code="$d"; break; fi
  done
  [[ -n "$code" ]] || die "專案 $P 尚未安裝，這台主機也沒有可用來檢查的 v5.1.0 以上專案。可直接安裝：install --profile <代號> --profile-dir <目錄> 會先檢查設定檔，有錯誤時停止，不建立資料庫也不啟動服務。"
  tmp="$(mktemp -d)"
  chmod 755 "$tmp"
  while IFS= read -r -d '' rel; do
    install -D -m 644 "$src/${rel#./}" "$tmp/${rel#./}"
  done < <(cd "$src" && find . -type f \( -name '*.toml' -o -name '*.json' \) -print0)
  find "$tmp" -type d -exec chmod 755 {} +
  info "專案 $P 尚未安裝：以 $code 的程式檢查（$(git -C "$code" describe --tags --always 2>/dev/null || echo 版本不明)）"
  id="$(profile_check_as nobody "$code" "$tmp" "")" || { rm -rf "$tmp"; die "文件格式設定檔有錯誤（見上方訊息）"; }
  rm -rf "$tmp"
  info "代號 $id；沒有做任何變更（新專案安裝：sudo rallydrs --project $P install --profile $id --profile-dir $src）"
}

refresh_assembled_profile() {  # scripts/partial-profile.sh 組合的設定檔：升級後用新版的格式與主機上的範本重新組合
  local tpl="$P_INST/templates/checklist.xlsx" work
  [[ -n "$PROFILE_DIR" && -f "$PROFILE_DIR/assembled.json" && -f "$P_CODE/app/profile/partial/$PROFILE/profile.toml" ]] || return 0
  if [[ ! -f "$tpl" ]]; then warn "沒有 CheckList 範本，沿用原本的文件格式設定檔"; return 0; fi
  work="$(mktemp -d)"
  as_user cat "$tpl" > "$work/checklist.xlsx" || { rm -rf "$work"; warn "讀不到 $tpl，沿用原本的文件格式設定檔"; return 0; }
  chown -R nobody "$work"
  if ! runuser -u nobody -- env -i -C "$P_CODE" PATH=/usr/bin:/bin HOME=/ LANG=C.UTF-8 "$P_VENV/bin/python" -I -c \
      'import sys; sys.path.insert(0, "tools/checklist"); import assemble; assemble.assemble(sys.argv[1], sys.argv[2], sys.argv[3])' \
      "$PROFILE" "$work/checklist.xlsx" "$work/profile"; then
    rm -rf "$work"; warn "無法重新組合文件格式設定檔，沿用原本的"; return 0
  fi
  if diff -rq "$work/profile" "$PROFILE_DIR" >/dev/null 2>&1; then rm -rf "$work"; return 0; fi
  step "文件格式設定檔 $PROFILE：依新版格式重新組合"
  stage_profile "$work/profile"
  rm -rf "$work"
  if ! profile_validate "$P_PROFILE_STAGE" "$PROFILE" >/dev/null; then
    rm -rf "$P_PROFILE_STAGE"; PROFILE_STAGED=0
    warn "新組合的文件格式設定檔有錯誤，沿用原本的"
    return 0
  fi
  swap_profile keep  # 升級失敗退回舊版程式時，設定檔也要退回（upgrade_failed）
}

swap_profile() {  # 這次已檢查的 profile.new 換成 /etc/rallydrs/<p>/profile（呼叫前停止服務，之後重新啟動）
  # swap_profile keep：原本的目錄留在 profile.old，成功後 finish_profile_swap 刪除、失敗時 revert_profile_swap 放回
  [[ "${PROFILE_STAGED:-0}" == 1 && -d "$P_PROFILE_STAGE" ]] || return 0
  rm -rf "$P_PROFILE_DIR.old"
  if [[ -e "$P_PROFILE_DIR" ]]; then mv "$P_PROFILE_DIR" "$P_PROFILE_DIR.old"; fi
  mv "$P_PROFILE_STAGE" "$P_PROFILE_DIR"
  PROFILE_STAGED=0 PROFILE_SWAPPED=1
  [[ "${1:-}" == keep ]] || finish_profile_swap
  info "文件格式設定檔 $P_PROFILE_DIR（root:$P_USER，目錄 0750、檔案 0640）"
}

finish_profile_swap() {
  rm -rf "$P_PROFILE_DIR.old"
  PROFILE_SWAPPED=0
}

revert_profile_swap() {  # swap_profile keep 之後失敗：放回原本的設定檔目錄（原本沒有時刪除新放的）
  [[ "${PROFILE_SWAPPED:-0}" == 1 ]] || return 0
  rm -rf "$P_PROFILE_DIR"
  if [[ -e "$P_PROFILE_DIR.old" ]]; then mv "$P_PROFILE_DIR.old" "$P_PROFILE_DIR"; fi
  PROFILE_SWAPPED=0
}

profile_switch_failed() {  # profile_switch_failed <原代號> <原目錄> <服務原本在執行 0/1> <訊息>：還原設定檔、app.env、install.conf 後停止
  warn "$4"
  step "還原為原本的文件格式設定檔 ${1:-（未設定）}"
  revert_profile_swap
  PROFILE="$1" PROFILE_DIR="$2"
  write_app_env
  save_project_conf
  if [[ "$3" == 1 ]]; then
    start_project_units
    wait_healthy || true
    die "已還原為原本的設定檔並重新啟動服務；資料庫沒有變更。"
  fi
  die "已還原為原本的設定檔（服務原本就沒有執行）；資料庫沒有變更。"
}

resolve_install_profile() {  # install：--profile / --profile-dir；都沒有時沿用 install.conf，再沒有時用與專案同名的內建設定檔
  rm -rf "$P_PROFILE_STAGE"   # 上次中斷留下的檢查中設定檔
  if [[ -n "${O_PROFILE_DIR:-}" ]]; then
    [[ -n "${O_PROFILE:-}" ]] || die "--profile-dir 需要同時用 --profile 指定設定檔代號（與 profile.toml 的 id 相同）"
    step "文件格式設定檔 $O_PROFILE（$O_PROFILE_DIR）"
    stage_profile "$O_PROFILE_DIR"
    profile_validate "$P_PROFILE_STAGE" "$O_PROFILE" >/dev/null \
      || { rm -rf "$P_PROFILE_STAGE"; die "文件格式設定檔有錯誤（見上方訊息），尚未做任何變更。"; }
    PROFILE="$O_PROFILE" PROFILE_DIR="$P_PROFILE_DIR"
  elif [[ -n "${O_PROFILE:-}" ]]; then
    [[ -f "$P_CODE/app/profile/builtin/$O_PROFILE/profile.toml" ]] \
      || die "找不到內建的文件格式設定檔 $O_PROFILE（內建：$(builtin_profiles)）；客戶自有的設定檔用 --profile $O_PROFILE --profile-dir <目錄>"
    PROFILE="$O_PROFILE" PROFILE_DIR=""
  else
    [[ -n "$PROFILE" ]] || PROFILE="$(default_profile)"
    [[ -n "$PROFILE" ]] || die "請以 --profile 指定文件格式設定檔（例如 --profile cfxd；客戶自有的設定檔用 --profile te --profile-dir <目錄>）"
    if [[ -n "$PROFILE_DIR" && ! -f "$PROFILE_DIR/profile.toml" ]]; then
      die "找不到文件格式設定檔 $PROFILE_DIR/profile.toml：請用 --profile $PROFILE --profile-dir <目錄> 重新放入"
    fi
  fi
}

db_profile() {  # 資料庫記錄的設定檔代號（沒有資料庫、資料表或記錄時空白）
  local v
  v="$(psql_q "SELECT value #>> '{}' FROM (SELECT value::jsonb AS value FROM app_setting WHERE key = 'profile_id') s" "$P_DB" 2>/dev/null || true)"
  printf '%s' "$v"
}

db_count() {  # db_count <資料表>：筆數（沒有資料庫或資料表時 0）
  local n
  n="$(psql_q "SELECT count(*) FROM $1" "$P_DB" 2>/dev/null || true)"
  printf '%s' "${n:-0}"
}

db_count_strict() {  # db_count_strict <資料表>：筆數；資料庫連不上或查詢失敗時停止（不當作 0）
  local n
  n="$(psql_q "SELECT count(*) FROM $1" "$P_DB" 2>&1)" && [[ "$n" =~ ^[0-9]+$ ]] \
    || { rm -rf "$P_PROFILE_STAGE"; die "無法讀取專案 $P 的資料庫（$(tail -n1 <<<"$n")），沒有做任何變更。"; }
  printf '%s' "$n"
}

profile_binding_ok() {  # profile_binding_ok <設定檔>：資料庫可以用這個設定檔嗎（與 app/profile 的綁定規則相同；不符時停止）
  local new="$1" bound
  [[ "$(psql_q "SELECT 1 FROM pg_database WHERE datname = '$P_DB'" 2>/dev/null || true)" == 1 ]] || return 0
  bound="$(db_profile)"
  if [[ -n "$bound" && "$bound" != "$new" ]]; then
    rm -rf "$P_PROFILE_STAGE"
    die "資料庫屬於文件格式設定檔「$bound」，不能改成「$new」（尚未做任何變更）。還沒有任何日報時，可改用：sudo rallydrs --project $P profile adopt --profile $new [--profile-dir <目錄>]"
  fi
  if [[ -z "$bound" && "$new" != cfxd && "$(db_count checklist_item)" != 0 ]]; then
    rm -rf "$P_PROFILE_STAGE"
    die "此資料庫在 v5.1.0 之前建立，已有 CFXD 的檢查項目（尚未做任何變更）。還沒有任何日報時，可改用：sudo rallydrs --project $P profile adopt --profile $new [--profile-dir <目錄>]"
  fi
  return 0
}

check_profile_loads() {  # 以目前的 app.env（服務帳號、與服務相同的環境）載入設定檔；失敗時印出原因並回傳 1
  local shown="" id=""
  if shown="$(flask_p profile show --field id 2>&1)"; then id="$(tail -n1 <<<"$shown")"; fi
  if [[ -z "$PROFILE" || "$id" != "$PROFILE" ]]; then
    [[ -n "$shown" ]] && tail -n 5 <<<"$shown" >&2
    return 1
  fi
  info "文件格式設定檔 $PROFILE（$([[ -n "$PROFILE_DIR" ]] && echo "$PROFILE_DIR" || echo 內建)）可以載入"
}

cmd_profile() {
  need_root
  local sub="${1:-show}" id
  [[ $# -gt 0 ]] && shift
  if [[ "$sub" == check ]] && ! project_installed; then profile_check_uninstalled "$@"; return 0; fi
  need_project
  case "$sub" in
    show) flask_p profile show "$@" ;;
    check)
      [[ $# -eq 1 ]] || die "用法：rallydrs --project $P profile check <設定檔目錄>"
      lock_project
      load_project_conf
      stage_profile "$1"
      id="$(profile_validate "$P_PROFILE_STAGE")" || { rm -rf "$P_PROFILE_STAGE"; die "文件格式設定檔有錯誤（見上方訊息）"; }
      rm -rf "$P_PROFILE_STAGE"
      info "代號 $id；沒有做任何變更（套用：sudo rallydrs --project $P profile install $1）" ;;
    install) cmd_profile_install "$@" ;;
    adopt) cmd_profile_adopt "$@" ;;
    *) die "用法：rallydrs --project $P profile show | check <目錄> | install <目錄> | adopt [--profile <代號>] [--profile-dir <目錄>] [--yes]" ;;
  esac
}

cmd_profile_install() {  # 更新客戶自有的設定檔（代號不變）：檢查 → 停止服務 → 換檔 → app.env → 啟動
  [[ $# -eq 1 ]] || die "用法：rallydrs --project $P profile install <設定檔目錄>"
  lock_project
  load_project_conf
  local src="$1" id cur
  cur="${PROFILE:-$(default_profile)}"
  step "檢查文件格式設定檔 $src"
  stage_profile "$src"
  id="$(profile_validate "$P_PROFILE_STAGE")" || { rm -rf "$P_PROFILE_STAGE"; die "文件格式設定檔有錯誤（見上方訊息），沒有做任何變更。"; }
  if [[ "$id" != "$cur" ]]; then
    rm -rf "$P_PROFILE_STAGE"
    die "設定檔代號 $id 與這個專案目前的 ${cur:-（未設定）} 不同，沒有做任何變更。更換設定檔只限還沒有日報的專案：sudo rallydrs --project $P profile adopt --profile $id --profile-dir $src"
  fi
  step "套用文件格式設定檔 $id"
  local old_id="$PROFILE" old_dir="$PROFILE_DIR" was=0
  if units_active; then was=1; fi
  stop_project_units
  swap_profile keep
  PROFILE="$id" PROFILE_DIR="$P_PROFILE_DIR"
  write_app_env
  save_project_conf
  check_profile_loads || profile_switch_failed "$old_id" "$old_dir" "$was" "文件格式設定檔 $id 無法載入（見上方訊息）。"
  finish_profile_swap
  clear_pdf_cache
  start_project_units
  wait_healthy
  echo "${G}文件格式設定檔已更新${N}：$id（$P_PROFILE_DIR）"
  info "設定檔會改變 PDF 的內容：請執行 sudo rallydrs --project $P pdf-verify --archive-only 確認已發出的正式 PDF 是否仍相同"
}

cmd_profile_adopt() {  # 還沒有任何日報的專案改用另一個設定檔：檢查項目與截圖章節以新設定檔的主檔重建
  lock_project
  load_project_conf
  local o_id="" o_dir="" id dir n ans
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --profile) o_id="${2:-}"; shift 2 ;;
      --profile-dir) o_dir="${2:-}"; shift 2 ;;
      *) die "不認得的選項 $1（profile adopt [--profile <代號>] [--profile-dir <目錄>] [--yes]）" ;;
    esac
  done
  id="${o_id:-${PROFILE:-$(default_profile)}}" dir="$PROFILE_DIR"
  [[ -n "$id" ]] || die "請以 --profile 指定文件格式設定檔"
  if [[ -n "$o_dir" ]]; then
    stage_profile "$o_dir"
    id="$(profile_validate "$P_PROFILE_STAGE" "${o_id:-}")" || { rm -rf "$P_PROFILE_STAGE"; die "文件格式設定檔有錯誤（見上方訊息），沒有做任何變更。"; }
    dir="$P_PROFILE_DIR"
  elif [[ -n "$o_id" ]]; then
    [[ -f "$P_CODE/app/profile/builtin/$o_id/profile.toml" ]] \
      || die "找不到內建的文件格式設定檔 $o_id（內建：$(builtin_profiles)）；客戶自有的設定檔請加上 --profile-dir <目錄>"
    dir=""
  fi
  n="$(db_count_strict report)" || exit 1
  if [[ "$n" != 0 ]]; then rm -rf "$P_PROFILE_STAGE"; die "已有日報（$n 份），不能更換文件格式設定檔，沒有做任何變更。"; fi
  if [[ "${OPT_YES:-0}" != 1 ]]; then
    tty_ok || { rm -rf "$P_PROFILE_STAGE"; die "這會刪除檢查項目與截圖章節：確認後請加上 --yes 再執行。"; }
    read -r -p "這會刪除專案 $P 的檢查項目與截圖章節，改用文件格式設定檔 $id 的主檔。輸入專案代號 $P 確認：" ans < /dev/tty
    [[ "$ans" == "$P" ]] || { rm -rf "$P_PROFILE_STAGE"; die "已取消，沒有做任何變更。"; }
  fi
  step "改用文件格式設定檔 $id"
  local old_id="$PROFILE" old_dir="$PROFILE_DIR" was=0
  if units_active; then was=1; fi
  stop_project_units
  swap_profile keep
  PROFILE="$id" PROFILE_DIR="$dir"
  write_app_env
  save_project_conf
  check_profile_loads || profile_switch_failed "$old_id" "$old_dir" "$was" "文件格式設定檔 $id 無法載入（見上方訊息）。"
  flask_p profile adopt --yes || profile_switch_failed "$old_id" "$old_dir" "$was" "flask profile adopt 失敗（見上方訊息）。"
  finish_profile_swap
  clear_pdf_cache
  start_project_units
  wait_healthy
  echo "${G}專案 $P 已改用文件格式設定檔 $id${N}"
}

restore_profile_dir() {  # restore_profile_dir <備份>：外部設定檔不存在時從備份的 profile/ 放回（已存在時不覆蓋，由應用程式比對並提醒）
  local b="$1" tmp
  [[ -n "$PROFILE_DIR" ]] || return 0
  [[ -f "$PROFILE_DIR/profile.toml" ]] && return 0
  [[ "$PROFILE_DIR" == "$P_PROFILE_DIR" ]] || die "找不到文件格式設定檔 $PROFILE_DIR/profile.toml"
  as_user test -f "$b/profile/profile.toml" \
    || die "找不到文件格式設定檔 $PROFILE_DIR，備份中也沒有：請先放回（sudo rallydrs --project $P install --profile $PROFILE --profile-dir <目錄>）"
  step "從備份放回文件格式設定檔 $PROFILE_DIR"
  tmp="$(mktemp -d)"
  # 以專案帳號讀取備份（備份位置由服務帳號控制）、root 寫入暫存資料夾
  as_user tar -C "$b/profile" -cf - . | tar -C "$tmp" --no-same-owner --no-same-permissions -xf - \
    || { rm -rf "$tmp"; die "無法讀取 $b/profile"; }
  stage_profile "$tmp"
  rm -rf "$tmp"
  profile_validate "$P_PROFILE_STAGE" "$PROFILE" >/dev/null \
    || { rm -rf "$P_PROFILE_STAGE"; die "備份中的文件格式設定檔有錯誤（見上方訊息）"; }
  swap_profile
}

# ---------------------------------------------------------------- 專案：PDF 比對（升級前）

cmd_pdf_verify() {  # 用新舊兩版程式重新產生已結案日報的正式 PDF 並比對（只讀資料庫；PDF 是機密，只印出摘要）
  need_root
  need_project
  load_project_conf
  local base="" cand="" archive=0 keep=0 args=() bc cc work rc=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --base) base="${2:-}"; shift 2 ;;
      --candidate|--cand) cand="${2:-}"; shift 2 ;;
      --since) [[ "${2:-}" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || die "--since 的格式是 YYYY-MM-DD"; args+=(--since "$2"); shift 2 ;;
      --limit) [[ "${2:-}" =~ ^[1-9][0-9]{0,5}$ ]] || die "--limit 需為正整數"; args+=(--limit "$2"); shift 2 ;;
      --all) args+=(--all); shift ;;
      --archive-only) archive=1; shift ;;
      --keep) keep=1; args+=(--keep); shift ;;
      *) die "不認得的選項 $1（pdf-verify [--base <commit>] [--candidate <版本>] [--since YYYY-MM-DD] [--limit N | --all] [--archive-only] [--keep]）" ;;
    esac
  done
  [[ -d "$P_CODE/.git" ]] || die "$P_CODE 不是 git 安裝，無法比對。"
  step "取得程式版本（$REPO $BRANCH）"
  timeout 120 git -C "$P_CODE" fetch -q origin "$BRANCH" 2>/dev/null || warn "無法連線到 $REPO，使用這台主機已有的版本"
  base="${base:-HEAD}"
  if [[ -z "$cand" ]]; then if [[ $archive == 1 ]]; then cand=HEAD; else cand="origin/$BRANCH"; fi; fi
  bc="$(git -C "$P_CODE" rev-parse -q --verify "$base^{commit}" 2>/dev/null)" || die "找不到版本 $base"
  if ! cc="$(git -C "$P_CODE" rev-parse -q --verify "$cand^{commit}" 2>/dev/null)"; then
    timeout 120 git -C "$P_CODE" fetch -q origin "$cand" 2>/dev/null || true
    cc="$(git -C "$P_CODE" rev-parse -q --verify "$cand^{commit}" 2>/dev/null)" || die "找不到版本 $cand（git fetch 後仍找不到）"
  fi
  git -C "$P_CODE" cat-file -e "$cc:scripts/pdf_verify.py" 2>/dev/null || die "版本 ${cc:0:7} 沒有 scripts/pdf_verify.py（v5.1.0 以前的版本不能當新版比對）"
  if [[ $archive == 1 ]]; then info "與已發出的正式 PDF 比對：程式 ${cc:0:7}"
  else info "舊版 ${bc:0:7}（$(git -C "$P_CODE" show "$bc:VERSION" 2>/dev/null || echo ?)）→ 新版 ${cc:0:7}（$(git -C "$P_CODE" show "$cc:VERSION" 2>/dev/null || echo ?)）"; fi
  work="/var/tmp/rallydrs-verify-$P-$(date +%Y%m%d-%H%M%S)"
  install -d -o "$P_USER" -g "$P_USER" -m 700 "$work"
  # 兩版程式以 git archive 匯出到暫存資料夾（由專案帳號寫入），用專案的 venv、app.env 與資料庫
  as_user mkdir "$work/base" "$work/cand"
  [[ $archive == 1 ]] || git -C "$P_CODE" archive --format=tar "$bc" | as_user tar -C "$work/base" -xf -
  git -C "$P_CODE" archive --format=tar "$cc" | as_user tar -C "$work/cand" -xf -
  step "重新產生並比對（每份日報約數秒至一分鐘；資料庫連線唯讀）"
  local how=(run --base "$work/base")
  [[ $archive == 1 ]] && how=(archive)
  read_envfile "$P_ENV"
  runuser -u "$P_USER" -- env -i -C "$work" PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    HOME="$P_LIB" LANG=C.UTF-8 "${ENVV[@]}" DR_PROJECT="$P" DR_ROLE=verify \
    "$P_VENV/bin/python" -I "$work/cand/scripts/pdf_verify.py" "${how[@]}" --cand "$work/cand" --out "$work/out" \
    --assets-path "$P_CODE/app/pdf/assets" "${args[@]}" || rc=$?
  if [[ $keep == 1 ]]; then warn "保留 $work（含正式 PDF，屬機密資料：看完請刪除 sudo rm -rf $work）"
  else rm -rf --one-file-system "$work"; fi
  echo
  case "$rc" in
    0) if [[ $archive == 1 ]]; then echo "${G}比對完成${N}"; else echo "${G}新舊程式產生的 PDF 完全相同${N}：可以升級（sudo rallydrs --project $P upgrade）"; fi ;;
    1) echo "${R}${B}有不同${N}：請不要升級，把上面的結果回報" ;;
    *) echo "${R}無法比對${N}（見上方訊息）" ;;
  esac
  return "$rc"
}

# ---------------------------------------------------------------- 專案：PostgreSQL

provision_db() {
  step "PostgreSQL：角色與資料庫 $P_DB"
  psql_q "SELECT 1" >/dev/null 2>&1 || die "PostgreSQL 沒有回應：sudo systemctl status postgresql（或先執行 sudo rallydrs host-setup）"
  if [[ "$(psql_q "SELECT 1 FROM pg_roles WHERE rolname = '$P_DB'")" != 1 ]]; then
    pg_admin -c "CREATE ROLE \"$P_DB\" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
    info "已建立角色 $P_DB"
  else
    pg_admin -c "ALTER ROLE \"$P_DB\" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
  fi
  if [[ "$(psql_q "SELECT 1 FROM pg_database WHERE datname = '$P_DB'")" != 1 ]]; then
    # C 定序：排序與 v4（SQLite BINARY）相同，例如 PDF 裡截圖的順序
    pg_admin -c "CREATE DATABASE \"$P_DB\" OWNER \"$P_DB\" TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C.UTF-8'"
    info "已建立資料庫 $P_DB（UTF8、C 定序）"
  else
    local coll owner
    coll="$(psql_q "SELECT datcollate FROM pg_database WHERE datname = '$P_DB'")"
    owner="$(psql_q "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = '$P_DB'")"
    [[ "$coll" == C ]] || die "資料庫 $P_DB 的定序是 $coll，必須是 C（排序會與舊版不同）。資料庫是空的話可刪除後重跑：sudo -u postgres dropdb $P_DB"
    [[ "$owner" == "$P_DB" ]] || pg_admin -c "ALTER DATABASE \"$P_DB\" OWNER TO \"$P_DB\""
    info "已存在（C 定序）"
  fi
  # 只有這個專案的角色能連線（其他專案的帳號即使在同一台主機也不行）
  pg_admin -c "REVOKE CONNECT, TEMPORARY ON DATABASE \"$P_DB\" FROM PUBLIC"
  pg_admin -c "GRANT CONNECT ON DATABASE \"$P_DB\" TO \"$P_DB\""
  ensure_pg_hba
  local major dump
  major=$(( $(psql_q "SHOW server_version_num") / 10000 ))
  dump="$(pg_dump --version 2>/dev/null | grep -oE '[0-9]+' | head -n1 || true)"
  [[ "$dump" == "$major" ]] || warn "pg_dump ${dump:-（未安裝）} 與資料庫 $major 版不同，備份可能失敗：sudo apt install postgresql-client-$major"
}

ensure_pg_hba() {
  local hba line tmp
  hba="${RALLYDRS_PG_HBA:-$(psql_q "SHOW hba_file")}"
  [[ -f "$hba" ]] || die "找不到 pg_hba.conf（$hba）"
  if grep -qE "^[[:space:]]*local[[:space:]]+${P_DB}[[:space:]]+${P_USER}[[:space:]]+peer([[:space:]]|$)" "$hba"; then
    info "pg_hba：local $P_DB $P_USER peer（已存在）"
    return 0
  fi
  line="local   $P_DB   $P_USER   peer   # rallydrs $P：只允許專案帳號以本機 socket 連線"
  cp -p "$hba" "$hba.rallydrs-previous"
  tmp="$(mktemp)"
  # 放在第一條規則前面（pg_hba 依序比對，第一條符合的生效）
  L="$line" awk 'BEGIN{l=ENVIRON["L"]; done=0}
    !done && $0 !~ /^[ \t]*(#|$)/ {print l; done=1} {print} END{if(!done) print l}' "$hba" > "$tmp"
  cat "$tmp" > "$hba"
  rm -f "$tmp"
  psql_q "SELECT pg_reload_conf()" >/dev/null
  if [[ "$(psql_q "SELECT count(*) FROM pg_hba_file_rules WHERE error IS NOT NULL" 2>/dev/null || echo 0)" != 0 ]]; then
    cat "$hba.rallydrs-previous" > "$hba"
    psql_q "SELECT pg_reload_conf()" >/dev/null
    die "pg_hba.conf 修改後有錯誤，已還原（$hba）"
  fi
  rm -f "$hba.rallydrs-previous"
  info "pg_hba：$line"
}

db_migrate() {
  step "資料庫結構升級（flask db upgrade）與基本資料（flask seed）"
  local out
  out="$(flask_p db upgrade 2>&1)" || { echo "$out" >&2; die "資料庫結構升級失敗（見上方訊息）。"; }
  out="$(flask_p seed 2>&1)" || { echo "$out" >&2; die "flask seed 失敗（見上方訊息）。"; }
  info "結構版本 $(psql_q "SELECT version_num FROM alembic_version" "$P_DB" 2>/dev/null || echo ?)"
}

# ---------------------------------------------------------------- 專案：服務

write_dropins() {
  local k u d mem cpu
  # 網頁與維護服務以 SupplementaryGroups=rallydrs_portalc 連入口內部 API。寫在 drop-in 而不是服務範本：
  # 舊版 rallydrs 的 host-setup 會先裝上新範本，群組不存在時 systemd 拒絕啟動服務（v5.1.0 → v5.2.0 第 1 步）
  [[ -n "$ROOT" ]] || ensure_client_group
  for k in "${P_KINDS[@]}"; do
    u="rallydrs-$k@$P.service"
    d="$SYSTEMD_DIR/$u.d"
    mem="MEM_${k^^}"; cpu="CPU_${k^^}"
    install -d "$d"
    printf '# 由 rallydrs --project %s install 產生（install.conf 的 %s / %s），重跑會覆蓋。\n[Service]\nMemoryMax=%s\nCPUQuota=%s\n' \
      "$P" "$mem" "$cpu" "${!mem}" "${!cpu}" > "$d/50-rallydrs-limits.conf"
    if [[ "$k" == web || "$k" == maint ]]; then
      printf '# 由 rallydrs 產生：平台入口內部 API 的用戶端群組（/etc/group 中沒有成員），重跑會覆蓋。\n[Service]\nSupplementaryGroups=%s\n' \
        "$PORTAL_CLIENT_GROUP" > "$d/40-rallydrs-portal-client.conf"
    fi
  done
}

units_active() { local u; for u in "${P_UNITS[@]}"; do systemctl is-active -q "$u" 2>/dev/null && return 0; done; return 1; }

stop_project_units() {
  if units_active || { is_portal_p && systemctl is-active -q "$PORTAL_API_UNIT" 2>/dev/null; }; then
    step "停止$(is_portal_p && echo 平台入口 || echo "專案 $P ")的服務"
    systemctl stop "$P_TARGET" "${P_UNITS[@]}"
    is_portal_p && systemctl stop "$PORTAL_API_UNIT"
  fi
  return 0
}

mask_portal_extras() {  # 入口沒有 OCR 與 AI 服務（rallydrs@portal.target 的 Wants 會略過被遮蔽的服務）
  local u
  for u in "rallydrs-ocr@$PORTAL_CODE.service" "rallydrs-ai@$PORTAL_CODE.service"; do
    [[ "$(systemctl is-enabled "$u" 2>/dev/null)" == masked ]] || systemctl mask -q "$u" 2>/dev/null || systemctl mask "$u"
  done
}

start_project_units() {
  step "啟動$(is_portal_p && echo 平台入口 || echo "專案 $P ")的服務"
  write_dropins
  is_portal_p && mask_portal_extras
  systemctl daemon-reload
  systemctl enable -q "$P_TARGET" "rallydrs-upgrade@$P.path"
  if is_portal_p; then
    systemctl enable -q "$PORTAL_API_UNIT" "$PORTAL_TLS_PATH"
    systemctl restart "$P_TARGET" "$PORTAL_API_UNIT"
    systemctl restart "$PORTAL_TLS_PATH" 2>/dev/null || true
  else
    systemctl restart "$P_TARGET"
  fi
  # 網頁按鈕觸發的升級正在執行時不要重啟它自己的觸發器
  [[ "${DR_WEB_UPGRADE:-}" == 1 ]] || systemctl restart "rallydrs-upgrade@$P.path"
  if is_portal_p; then info "網頁 $(env_get "$P_ENV" DR_WEB_WORKERS) 個 worker、維護背景服務、內部 API（$PORTAL_SOCK）"
  else info "網頁 $(env_get "$P_ENV" DR_WEB_WORKERS) 個 worker、OCR、AI、維護背景服務（記憶體上限 $MEM_WEB / $MEM_OCR / $MEM_AI / $MEM_MAINT）"; fi
}

healthz_get() {  # healthz_get 連接埠 app.env [逾時秒數]：直接連到專案的網頁服務（不經 nginx）
  # 帶上代理權杖；權杖經 stdin 交給 curl（--config -），不會出現在程序的指令列（其他帳號用 ps 看得到指令列）
  local tok
  tok="$(env_get "$2" DR_PROXY_TOKEN)"
  printf 'header = "X-Rallydrs-Proxy: %s"\n' "$tok" \
    | curl --noproxy "*" -fsS -m "${3:-5}" --config - "http://127.0.0.1:$1/healthz" 2>/dev/null || true
}

healthz_ok() {  # healthz_ok <JSON> [專案]：status 為 ok，且有回報專案時必須是這個專案（避免連到別的專案）
  P_CHECK="${2:-$P}" python3 -c '
import json, os, sys
try:
    d = json.loads(sys.stdin.read())
except ValueError:
    sys.exit(1)
sys.exit(0 if d.get("status") == "ok" and d.get("project", os.environ["P_CHECK"]) == os.environ["P_CHECK"] else 1)' <<< "$1"
}

wait_healthy() {
  step "等待服務啟動"
  local i port body
  port="$(env_get "$P_ENV" DR_PORT)"
  for i in $(seq 1 90); do
    body="$(healthz_get "$port" "$P_ENV")"
    if [[ -n "$body" ]] && healthz_ok "$body"; then info "網頁服務已回應（${i} 秒）"; return 0; fi
    sleep 1
  done
  journalctl -u "rallydrs-web@$P" -n 30 --no-pager >&2 || true
  die "專案 $P 的網頁服務 90 秒內沒有正常回應（127.0.0.1:$port/healthz），請看上面的紀錄。"
}

# ---------------------------------------------------------------- 專案：初始管理員、AD 選項、範本

init_admin() {
  local what
  what="$(is_portal_p && echo 平台緊急帳號 || echo 本機緊急帳號)"
  step "$what"
  local pw out
  pw="$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 20)"
  FLASK_EXTRA_ENV=(DR_ADMIN_PASSWORD="$pw")
  out="$(flask_p create-admin --if-missing --username "$ADMIN_USER" 2>&1)" || { FLASK_EXTRA_ENV=(); die "建立${what}失敗：$out"; }
  FLASK_EXTRA_ENV=()
  if [[ "$out" == *略過* ]]; then
    info "已有${what}，不變更密碼"
    ADMIN_PW=""
  else
    (umask 077; printf '%s\n' "帳號：$ADMIN_USER" "密碼：$pw" > "$P_ETC/.admin-initial-password")
    ADMIN_PW="$pw"
    info "已建立 $ADMIN_USER（密碼存在 $P_ETC/.admin-initial-password，僅 root 可讀）"
  fi
}

# 首次安裝：讓操作者把隨機密碼的緊急帳號換成自己的帳號與密碼。用 /dev/tty 讀取，`curl … | sudo bash` 也能輸入。
tty_ok() { [[ "${OPT_NO_PROMPT:-0}" != 1 ]] && { : < /dev/tty; } 2>/dev/null; }

prompt_admin() {
  [[ -n "${ADMIN_PW:-}" ]] && tty_ok || return 0
  if is_portal_p; then
    step "設定平台緊急帳號"
    info "AD 尚未設定前，只能用平台緊急帳號登入入口；之後 AD 故障時也用它救援（可進入每個專案的後台）。"
  else
    step "設定專案 $P 的本機管理員帳號"
    info "AD 尚未設定前，只能用本機帳號登入網頁；之後 AD 故障時也用它救援。"
  fi
  info "目前已建立 ${B}$ADMIN_USER${N}（隨機密碼）。可以改成你自己的帳號與密碼。"
  local name pw pw2 out tries=0
  while :; do
    read -r -p "    帳號名稱 [直接按 Enter 沿用 $ADMIN_USER 與隨機密碼]：" name < /dev/tty || return 0
    name="$(tr '[:upper:]' '[:lower:]' <<< "${name// /}")"
    [[ -z "$name" ]] && { info "沿用 $ADMIN_USER 與隨機密碼"; return 0; }
    [[ "$name" =~ ^[a-z0-9][a-z0-9._-]{2,63}$ ]] && break
    warn "帳號名稱需 3～64 個字元，只能用英數字與 . _ -（開頭必須是英數字）"
  done
  while (( tries++ < 5 )); do
    read -r -s -p "    密碼（至少 12 個字元，不會顯示）：" pw < /dev/tty || return 0; echo > /dev/tty
    if (( ${#pw} < 12 )); then warn "密碼至少需要 12 個字元"; continue; fi
    if [[ "$pw" == *"$name"* ]]; then warn "密碼不能包含帳號名稱"; continue; fi
    read -r -s -p "    再輸入一次：" pw2 < /dev/tty || return 0; echo > /dev/tty
    [[ "$pw" == "$pw2" ]] || { warn "兩次輸入的密碼不一致"; continue; }
    FLASK_EXTRA_ENV=(DR_ADMIN_PASSWORD="$pw")
    if out="$(flask_p create-admin --username "$name" --rename-from "$ADMIN_USER" 2>&1)"; then
      FLASK_EXTRA_ENV=()
      ADMIN_USER="$name" ADMIN_PW="" ADMIN_CUSTOM=1
      rm -f "$P_ETC/.admin-initial-password"
      save_project_conf
      info "已設定本機管理員 ${B}$name${N}（使用你剛輸入的密碼；隨機密碼已作廢）"
      return 0
    fi
    FLASK_EXTRA_ENV=()
    warn "${out##*Error: }"
    return 0
  done
  warn "嘗試太多次，沿用 $ADMIN_USER 與隨機密碼"
}

apply_options() {  # install 帶入的 AD 選項寫進這個專案的資料庫（與系統設定頁同一份設定）
  local pair key var n=0
  for pair in ldap_url=OPT_LDAP_URL ad_domain=OPT_AD_DOMAIN ldap_base_dn=OPT_BASE_DN ldap_required_group=OPT_REQUIRED_GROUP; do
    key="${pair%%=*}" var="${pair#*=}"
    [[ -n "${!var:-}" ]] || continue
    flask_p config-set "$key" "${!var}" >/dev/null
    n=$((n + 1))
  done
  (( n )) && info "AD 設定已寫入系統設定（$n 項）"
  if [[ "$(flask_p config-get ldap_url 2>/dev/null | tail -n1)" == "" ]]; then
    warn "尚未設定 AD：AD 帳號暫時無法登入。用$(is_portal_p && echo 平台緊急帳號 || echo 本機緊急帳號)從 https://$P_HOSTNAME/admin 登入後，在「系統設定 → AD 驗證」設定。"
  fi
  return 0
}

install_template() {
  local src="$1"
  [[ -f "$src" ]] || die "找不到範本 $src"
  [[ -d "$P_INST" && ! -L "$P_INST" ]] || die "找不到資料夾 $P_INST：請先執行 sudo rallydrs --project $P install"
  # root 讀取範本、由專案帳號寫入（服務執行中也不會透過符號連結寫到資料夾外）；先寫暫存檔再改名，不會讀到一半的檔案
  as_user install -d -m 750 "$P_INST/templates"
  # shellcheck disable=SC2016  # $1 由 sh 展開
  as_user sh -c 'umask 027; cat > "$1.tmp" && mv -f "$1.tmp" "$1"' _ "$P_INST/templates/checklist.xlsx" < "$src" \
    || die "無法寫入 $P_INST/templates/checklist.xlsx"
  clear_pdf_cache
  info "CheckList 範本：$P_INST/templates/checklist.xlsx"
}

# ---------------------------------------------------------------- install

cmd_install() {
  need_root
  local host_opts=() do_host=0 o_domain="" login_opts=() with_portal=0
  # OPT_* 由 apply_options 以間接參照讀取
  # shellcheck disable=SC2034
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --name) O_NAME="$2"; shift 2 ;;
      --profile) O_PROFILE="$2"; shift 2 ;;
      --profile-dir) O_PROFILE_DIR="$2"; shift 2 ;;
      --port) O_PORT="$2"; shift 2 ;;
      --workers) O_WORKERS="$2"; shift 2 ;;
      --admin-user) O_ADMIN="$2"; login_opts+=("$1"); shift 2 ;;
      --repo) O_REPO="$2"; shift 2 ;;
      --branch) O_BRANCH="$2"; shift 2 ;;
      --ldap-url) OPT_LDAP_URL="${OPT_LDAP_URL:+$OPT_LDAP_URL;}$2"; login_opts+=("$1"); shift 2 ;;
      --ad-domain) OPT_AD_DOMAIN="$2"; login_opts+=("$1"); shift 2 ;;
      --base-dn) OPT_BASE_DN="$2"; login_opts+=("$1"); shift 2 ;;
      --required-group) OPT_REQUIRED_GROUP="${OPT_REQUIRED_GROUP:+$OPT_REQUIRED_GROUP;}$2"; login_opts+=("$1"); shift 2 ;;
      --template) OPT_TEMPLATE="$2"; shift 2 ;;
      --skip-ocr-model) OPT_SKIP_OCR=1; shift ;;
      --no-prompt) OPT_NO_PROMPT=1; shift ;;
      --host-setup) do_host=1; shift ;;
      --ntp) host_opts+=("$1" "$2"); do_host=1; shift 2 ;;
      --domain) valid_domain "$2"; o_domain="$REPLY"; host_opts+=(--domain "$o_domain"); do_host=1; shift 2 ;;
      --offline) host_opts+=("$1"); OPT_OFFLINE=1; shift ;;
      --ip) host_opts+=("$1" "$2"); do_host=1; shift 2 ;;
      --no-ip-access) host_opts+=("$1"); do_host=1; shift ;;
      --skip-dns-check) OPT_SKIP_DNS=1; shift ;;
      --hostname|--tls|--cert|--key)
        die "$1 已改為主機層設定：網址固定為 https://$P.<網域>/，憑證用 sudo rallydrs host-tls 設定。" ;;
      -h|--help) usage; exit 0 ;;
      *) die "不認得的選項 $1（rallydrs --help 查看說明）" ;;
    esac
  done
  # 平台入口（v5.2.0）：AD 與緊急帳號的設定在入口；入口還沒有安裝時，新專案先安裝入口
  if ((${#login_opts[@]})) && { portal_installed || [[ ! -f "$P_CONF" ]]; }; then
    die "${login_opts[*]} 已移到入口：sudo rallydrs portal install [--ldap-url …] [--ad-domain …] [--base-dn …] [--required-group …] [--platform-group …] [--admin-user …]（入口已安裝時在入口後台「AD 驗證」修改）"
  fi
  # 還沒有做任何變更前：全新專案的網址查不到 DNS 就停止（已安裝的專案重新套用設定時只提醒）
  local d0="$DOMAIN"
  DOMAIN="${o_domain:-$DOMAIN}"; set_project "$P"
  dns_preflight "$( [[ -f "$P_CONF" ]] && echo warn || echo die)" 安裝 "尚未做任何變更。"
  DOMAIN="$d0"; set_project "$P"
  lock_host
  if [[ ! -f "$HOST_CONF" ]]; then
    do_host=1
    # 主機第一次設定：主機層的程式來源與專案用同一個 Git 來源
    [[ -n "${O_REPO:-}" ]] && host_opts+=(--repo "$O_REPO")
    [[ -n "${O_BRANCH:-}" ]] && host_opts+=(--branch "$O_BRANCH")
  fi
  if [[ $do_host == 1 ]]; then cmd_host_setup "${host_opts[@]}"; fi
  load_host_conf
  set_project "$P"
  if [[ ! -f "$P_CONF" ]] && ! portal_installed; then
    # 一行安裝：主機還沒有平台入口時先安裝入口（鎖的順序：主機 → 入口 → 專案）
    local popts=()
    [[ -n "${O_REPO:-}" ]] && popts+=(--repo "$O_REPO")
    [[ -n "${O_BRANCH:-}" ]] && popts+=(--branch "$O_BRANCH")
    [[ "${OPT_NO_PROMPT:-0}" == 1 ]] && popts+=(--no-prompt)
    [[ "${OPT_SKIP_DNS:-0}" == 1 ]] && popts+=(--skip-dns-check)
    [[ "${OPT_OFFLINE:-0}" == 1 ]] && popts+=(--offline)
    step "這台主機還沒有平台入口：先安裝入口"
    bash "$SELF" portal install "${popts[@]}" || die "平台入口安裝失敗（見上方訊息），專案 $P 尚未安裝。修正後重跑同一個指令。"
  fi
  portal_installed && with_portal=1
  lock_project
  if [[ -f "$P_CONF" ]]; then info "專案 $P 已安裝過：重新套用設定（資料、金鑰與密碼不變）"; fi
  load_project_conf
  NAME="${O_NAME:-${NAME:-$( [[ "$P" == cfxd ]] && echo "CFXD SLA" || echo "${P^^}")}}"
  PORT="${O_PORT:-$PORT}" WORKERS="${O_WORKERS:-$WORKERS}" ADMIN_USER="${O_ADMIN:-$ADMIN_USER}"
  REPO="${O_REPO:-${REPO:-$HOST_REPO}}" BRANCH="${O_BRANCH:-${BRANCH:-$HOST_BRANCH}}"
  validate_project_conf
  if [[ "${NO_LEGACY_HOST:-}" == 1 && -n "$LEGACY_HOSTS" ]]; then
    warn "$P_CONF 設定為不保留舊網址（NO_LEGACY_HOST=1），但 LEGACY_HOSTS=$LEGACY_HOSTS：這次照 LEGACY_HOSTS 轉址並放進自簽憑證（doctor 列為失敗）。不再使用：sudo rallydrs migrate-legacy --project $P --no-legacy-host；要保留：sudo rallydrs migrate-legacy --project $P --legacy-host"
  fi
  alloc_port
  alloc_ip_port
  local t0=$SECONDS
  create_project_user
  fetch_code
  setup_code_perms
  setup_venv
  resolve_install_profile
  profile_binding_ok "$PROFILE"
  stop_project_units
  setup_project_dirs
  swap_profile
  write_app_env
  save_project_conf
  # 入口公鑰要在應用程式載入前就位（AUTH_MODE=portal 啟動時會檢查）
  if [[ $with_portal == 1 ]]; then step "入口金鑰"; portal_enroll "$P"; fi
  check_profile_loads || die "文件格式設定檔 $PROFILE 無法載入（見上方訊息）。"
  tls_legacy_names
  provision_db
  db_migrate
  if [[ $with_portal == 1 ]]; then
    enroll_audit "$P" "$ENROLLED_KID"
    step "入口登記資料"
    write_registry "$P"
  else
    init_admin
    apply_options
  fi
  [[ -n "${OPT_TEMPLATE:-}" ]] && { step "CheckList 範本"; install_template "$OPT_TEMPLATE"; }
  ensure_ocr_model
  write_project_nginx
  start_project_units
  wait_healthy
  [[ $with_portal == 1 ]] || prompt_admin
  echo
  echo "${G}${B}專案 $P 安裝完成${N}（$(( SECONDS - t0 )) 秒）"
  echo "  網址：${B}https://$P_HOSTNAME/${N}$([[ "$TLS" == self-signed ]] && echo "（自簽憑證，瀏覽器第一次會警告）")"
  [[ -n "$(ip_url_of "$P")" ]] && echo "  IP 備援入口（DNS 無法使用時）：$(ip_url_of "$P")/（從 https://$IP_ADDR/ 登入後進入）"
  echo "  文件格式設定檔：$PROFILE（$([[ -n "$PROFILE_DIR" ]] && echo "$PROFILE_DIR" || echo 內建)）"
  if [[ "$(auth_mode_of "$P")" == portal ]]; then
    echo "  登入：平台入口 ${B}https://$DOMAIN/${N}（專案沒有自己的登入頁）"
    echo "  下一步："
    echo "   - 到 https://$DOMAIN/admin 以平台帳號登入，在帳號管理授權 $P 的使用者（至少指派一位系統管理員）"
    [[ -f "$P_INST/templates/checklist.xlsx" ]] || echo "   - 專案後台「PDF 與上傳」：上傳 CheckList 範本"
    echo "   - 通知、AI 建議、備份還原：在這個專案的後台設定（每個專案各自設定，不會共用）"
    [[ "$TLS" == self-signed ]] && echo "   - HTTPS 憑證（主機層）：入口後台「HTTPS 憑證」或 sudo rallydrs host-tls --cert <檔案> --key <檔案>"
    echo
    cmd_doctor || true
    return 0
  fi
  echo "  後台：${B}https://$P_HOSTNAME/admin${N}（本機緊急帳號只能從這裡登入）"
  if [[ -n "${ADMIN_PW:-}" ]]; then
    echo "  本機緊急帳號：${B}$ADMIN_USER${N}  密碼：${B}$ADMIN_PW${N}"
    echo "  ${D}（只顯示這一次；也存在 $P_ETC/.admin-initial-password，記下後可刪除）${N}"
  elif [[ "${ADMIN_CUSTOM:-0}" == 1 ]]; then
    echo "  本機管理員帳號：${B}$ADMIN_USER${N}（密碼是你剛設定的）"
  elif [[ -f "$P_ETC/.admin-initial-password" ]]; then
    echo "  本機緊急帳號的初始密碼：sudo cat $P_ETC/.admin-initial-password（記下後可刪除）"
  fi
  echo "  DNS：$P_HOSTNAME 要指到這台主機（可用 *.$DOMAIN 一筆萬用紀錄）"
  echo "  下一步（都在這個專案的網頁「系統設定」完成，外部服務每個專案各自設定，不會共用）："
  [[ -n "$(flask_p config-get ldap_url 2>/dev/null | tail -n1)" ]] || echo "   - AD 驗證：填入網域控制站，按「測試」確認後儲存"
  [[ -f "$P_INST/templates/checklist.xlsx" ]] || echo "   - PDF 與上傳：上傳 CheckList 範本"
  echo "   - 帳號管理：AD 帳號登入一次後，把檔案管理員指派為系統管理員"
  echo "   - 通知：這個專案自己的 Microsoft 365 應用程式註冊 / 用戶端密碼與 Teams Workflow 網址"
  echo "   - AI 建議：這個專案自己的 AI 服務金鑰（可不設定）"
  echo "   - 備份還原：確認備份時間與位置（建議設到 NAS，每個專案用不同資料夾）"
  [[ "$TLS" == self-signed ]] && echo "   - HTTPS 憑證（主機層）：sudo rallydrs host-tls --cert <檔案> --key <檔案>"
  echo
  cmd_doctor || true
}

# ---------------------------------------------------------------- 平台入口（v5.2.0）：金鑰、登記、匯入、切換、救援

own() {  # chown；RALLYDRS_ROOT（只給測試用）時帳號或群組不存在就略過
  if [[ -n "$ROOT" ]]; then chown "$@" 2>/dev/null || true; else chown "$@"; fi
}

key_pub_line() {  # key_pub_line <私鑰 PEM>：portal.pub 的一行 <kid>\t<base64 原始 32 位元組公鑰>（與 app/portal/tickets.py 相同）
  local der kid b64
  der="$(openssl pkey -in "$1" -pubout -outform DER 2>/dev/null | base64 -w0)" || return 1
  [[ -n "$der" ]] || return 1
  # Ed25519 的 SubjectPublicKeyInfo 是 44 位元組，最後 32 位元組是原始公鑰
  [[ "$(base64 -d <<<"$der" | wc -c)" == 44 ]] || return 1
  b64="$(base64 -d <<<"$der" | tail -c 32 | base64 -w0)"
  kid="$(base64 -d <<<"$b64" | sha256sum | cut -c1-16)"
  printf '%s\t%s' "$kid" "$b64"
}

active_kid() {  # active_kid <專案>：入口目前用來簽進入票的 kid（金鑰檔存在且與 kid 相符時；否則空白）
  local d="$PORTAL_KEYS/$1" kid line
  [[ -f "$d/active" && ! -L "$d/active" ]] || return 0
  kid="$(head -c 64 "$d/active" | tr -d '[:space:]')"
  [[ "$kid" =~ ^[0-9a-f]{16}$ && -f "$d/$kid.key" && ! -L "$d/$kid.key" ]] || return 0
  line="$(key_pub_line "$d/$kid.key")" || return 0
  [[ "${line%%$'\t'*}" == "$kid" ]] && printf '%s' "$kid"
  return 0
}

new_portal_key() {  # new_portal_key <專案>：產生一組 Ed25519 金鑰（root 產生，私鑰只在入口的 keys/<專案>/），印出 kid
  local d="$PORTAL_KEYS/$1" tmp kid
  install -d -m 750 "$PORTAL_KEYS" "$d"
  own root:rallydrs_portal "$PORTAL_KEYS" "$d"
  tmp="$d/.new-$$.key"
  (umask 077; openssl genpkey -algorithm ed25519 -out "$tmp" >/dev/null 2>&1) \
    || { rm -f -- "${tmp:?}"; die "產生專案 $1 的金鑰失敗（openssl genpkey -algorithm ed25519）"; }
  kid="$(key_pub_line "$tmp")" || { rm -f -- "${tmp:?}"; die "無法讀取剛產生的金鑰"; }
  kid="${kid%%$'\t'*}"
  chmod 640 "$tmp"
  own root:rallydrs_portal "$tmp"
  mv -f "$tmp" "$d/$kid.key"
  printf '%s' "$kid"
}

set_active_kid() {  # set_active_kid <專案> <kid>
  local d="$PORTAL_KEYS/$1"
  printf '%s\n' "$2" > "$d/active.tmp"
  chmod 640 "$d/active.tmp"
  own root:rallydrs_portal "$d/active.tmp"
  mv -f "$d/active.tmp" "$d/active"
}

write_pub() {  # write_pub <專案> <kid>…：專案的 portal.pub 改成這些 kid 的公鑰（最多 2 行；tmp + mv，專案不必重新啟動）
  local p="$1" f="$ETC_BASE/$1/portal.pub" kid line out=""
  shift
  (($# >= 1 && $# <= 2)) || die "portal.pub 需要 1～2 把公鑰"
  for kid in "$@"; do
    line="$(key_pub_line "$PORTAL_KEYS/$p/$kid.key")" || die "找不到專案 $p 的金鑰 $kid"
    out+="$line"$'\n'
  done
  install -d -m 750 "$ETC_BASE/$p"
  printf '%s' "$out" > "$f.tmp"
  chmod 640 "$f.tmp"
  own "root:rallydrs_$p" "$f.tmp"
  mv -f "$f.tmp" "$f"
}

pub_kids() {  # pub_kids <專案>：portal.pub 裡的 kid（一行一個）
  local f="$ETC_BASE/$1/portal.pub"
  [[ -f "$f" ]] || return 0
  awk -F'\t' 'NF == 2 && $1 ~ /^[0-9a-f]+$/ && length($1) == 16 {print $1}' "$f"
}

ENROLLED_KID=""
portal_enroll() {  # portal_enroll <專案>：入口簽進入票用的金鑰（已有就沿用）與專案的 portal.pub；新產生時 ENROLLED_KID=kid
  local p="$1" kid k kids=() have
  ENROLLED_KID=""
  portal_installed || return 0
  kid="$(active_kid "$p")"
  if [[ -z "$kid" ]]; then
    kid="$(new_portal_key "$p")"
    set_active_kid "$p" "$kid"
    ENROLLED_KID="$kid"
    info "專案 $p：新的入口金鑰 $kid"
  fi
  # 公鑰檔：目前的金鑰一定在；更換中的另一把（金鑰檔還在）保留
  kids=("$kid")
  while read -r k; do
    [[ -n "$k" && "$k" != "$kid" && -f "$PORTAL_KEYS/$p/$k.key" && ${#kids[@]} -lt 2 ]] && kids+=("$k")
  done < <(pub_kids "$p")
  have="$(for k in "${kids[@]}"; do key_pub_line "$PORTAL_KEYS/$p/$k.key"; echo; done)"
  if [[ "$have" != "$(cat "$ETC_BASE/$p/portal.pub" 2>/dev/null)" ]]; then
    write_pub "$p" "${kids[@]}"
    info "專案 $p：$ETC_BASE/$p/portal.pub（kid ${kids[*]}）"
  fi
  return 0
}

enroll_audit() {  # enroll_audit <專案> <說明> [action]：入口與專案兩邊都記稽核（資料庫還不能用時只提醒）
  local p="$1" kid="$2" action="${3:-key_enroll}" what
  [[ -n "$kid" ]] || return 0
  what="$([[ "$action" == key_rotate ]] && echo "更換入口金鑰" || echo "登記入口金鑰")"
  flask_portal audit-host --action "$action" --detail "專案 $p：$what $kid" >/dev/null 2>&1 \
    || warn "入口的稽核紀錄沒有寫入（$action $p $kid）"
  flask_in "$p" audit-host --action "$action" --detail "$what $kid" >/dev/null 2>&1 \
    || warn "專案 $p 的稽核紀錄沒有寫入（$action $kid；專案版本早於 v5.2.0？）"
}

# 專案登記資料：flask portal-info（以專案帳號執行）加上 root 知道的 {code, name, url, kid}；網址不採用專案自己的設定
# instance_domain_problems <執行個體>：app.env（PUBLIC_URL、DR_PORTAL_URL、入口的 DR_PORTAL_DOMAIN）與入口登記資料的網址
# 和主機的網域（host.conf 的 $DOMAIN）不一致的項目，一行一個；一致或還沒有安裝時沒有輸出（portal-enable 與 doctor 用）
instance_domain_problems() {
  local i="$1" env="$ETC_BASE/$1/app.env" v want f
  [[ -f "$env" ]] || return 0
  if [[ "$i" == "$PORTAL_CODE" ]]; then
    v="$(env_get "$env" DR_PORTAL_DOMAIN)"; v="${v,,}"
    [[ "${v%.}" == "$DOMAIN" ]] || echo "入口 $env 的 DR_PORTAL_DOMAIN=${v:-（空白）}，應為 $DOMAIN"
    return 0
  fi
  want="https://$i.$DOMAIN"
  v="$(env_get "$env" PUBLIC_URL)"; v="${v,,}"
  [[ "${v%/}" == "$want" ]] || echo "專案 $i $env 的 PUBLIC_URL=${v:-（空白）}，應為 $want"
  v="$(env_get "$env" DR_PORTAL_URL)"; v="${v,,}"
  [[ "${v%/}" == "https://$DOMAIN" ]] || echo "專案 $i $env 的 DR_PORTAL_URL=${v:-（空白）}，應為 https://$DOMAIN"
  f="$PORTAL_REG/$i.json"
  if [[ -f "$f" ]]; then
    v="$(python3 -c 'import json, sys; print(str(json.load(open(sys.argv[1], encoding="utf-8")).get("url") or ""))' "$f" 2>/dev/null || echo "?")"
    v="${v,,}"
    [[ "${v%/}" == "$want" ]] || echo "入口登記資料 $f 的 url=${v:-（空白）}，應為 $want"
  fi
  return 0
}

# instance_ip_problems <執行個體>：IP 備援網址（app.env 的 DR_IP_URL / DR_PORTAL_IP_URL、入口登記資料的 ip_url）
# 與主機設定（host.conf、install.conf 的 IP_PORT）不一致的項目，一行一個（doctor 用）
instance_ip_problems() {
  local i="$1" env="$ETC_BASE/$1/app.env" v want f
  [[ -f "$env" ]] || return 0
  want="$(ip_url_of "$i")"
  v="$(env_get "$env" DR_IP_URL)"
  [[ "$v" == "$want" ]] || echo "$env 的 DR_IP_URL=${v:-（空白）}，應為 ${want:-（空白）}"
  [[ "$i" == "$PORTAL_CODE" ]] && return 0
  if ip_on && [[ -z "$want" ]]; then echo "專案 $i 還沒有 IP 備援連接埠"; fi
  v="$(env_get "$env" DR_PORTAL_IP_URL)"
  [[ "$v" == "$(ip_url_of "$PORTAL_CODE")" ]] || echo "$env 的 DR_PORTAL_IP_URL=${v:-（空白）}，應為 $(ip_url_of "$PORTAL_CODE" | sed 's/^$/（空白）/')"
  f="$PORTAL_REG/$i.json"
  if [[ -f "$f" ]]; then
    v="$(python3 -c 'import json, sys; print(str(json.load(open(sys.argv[1], encoding="utf-8")).get("ip_url") or ""))' "$f" 2>/dev/null || echo "?")"
    [[ "$v" == "$want" ]] || echo "入口登記資料 $f 的 ip_url=${v:-（空白）}，應為 ${want:-（空白）}"
  fi
  return 0
}

registry_json() {  # registry_json <專案> <portal-info 輸出或空白> <名稱> <kid>：stdout 為 JSON
  CODE="$1" INFO="$2" NAME_="$3" URL="https://$1.$DOMAIN" KID="$4" IPURL="$(ip_url_of "$1")" python3 - <<'PY'
import json, os
info = os.environ["INFO"].strip()
try:
    data = json.loads(info) if info else None
except ValueError:
    data = None
if not isinstance(data, dict) or data.get("code") != os.environ["CODE"] or not isinstance(data.get("protocols"), list):
    data = {"protocols": [], "auth_mode": "ldap"}   # v5.2.0 以前的專案（沒有 portal-info）
data.update(code=os.environ["CODE"], url=os.environ["URL"], kid=os.environ["KID"])
data.pop("ip_url", None)
if os.environ["IPURL"]:
    data["ip_url"] = os.environ["IPURL"]   # IP 備援入口（https://<IP>:<連接埠>）
if os.environ["NAME_"]:
    data["name"] = os.environ["NAME_"]
out = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1)
if len(out.encode("utf-8")) > 64 * 1024:
    raise SystemExit("登記資料超過 64 KB")
print(out)
PY
}

write_registry() {  # write_registry <專案>：/etc/rallydrs/portal/projects.d/<專案>.json（tmp + mv；入口依修改時間重新讀取）
  local p="$1" out name f
  portal_installed || return 0
  install -d -m 750 "$PORTAL_REG"
  own root:rallydrs_portal "$PORTAL_REG"
  out="$(FLASK_TIMEOUT=90 flask_in "$p" portal-info 2>/dev/null | tail -n1 || true)"
  name="$(conf_value "$ETC_BASE/$p/install.conf" NAME)"
  f="$PORTAL_REG/$p.json"
  registry_json "$p" "$out" "$name" "$(active_kid "$p")" > "$f.tmp" || { rm -f -- "${f:?}.tmp"; die "專案 $p 的登記資料無法產生"; }
  chmod 640 "$f.tmp"
  own root:rallydrs_portal "$f.tmp"
  mv -f "$f.tmp" "$f"
  [[ "$out" == \{* ]] || warn "專案 $p 沒有回報 portal-info（版本早於 v5.2.0，或應用程式無法載入）：入口卡片顯示「此專案尚未改用入口登入」"
  return 0
}

json_protocols() {  # stdin 的 JSON 物件 → protocols 清單（以空白分隔）；第一個參數不是空白時，service 必須是它
  WANT="${1:-}" python3 -c 'import json, os, sys
try:
    d = json.loads(sys.stdin.read())
except ValueError:
    d = {}
if not isinstance(d, dict) or (os.environ["WANT"] and d.get("service") != os.environ["WANT"]):
    d = {}
p = d.get("protocols")
print(" ".join(str(x) for x in (p if isinstance(p, list) else []) if isinstance(x, int) and not isinstance(x, bool)))' 2>/dev/null || true
}

project_protocols() {  # project_protocols <專案>：專案接受的進入票版本（空白 = v5.2.0 以前）
  FLASK_TIMEOUT=90 flask_in "$1" portal-info 2>/dev/null | tail -n1 | json_protocols
}

code_protocols() {  # code_protocols <帳號> <程式目錄> <venv>：這份程式（升級後、重新啟動前）支援的進入票版本
  runuser -u "$1" -- env -i -C "$2" PATH=/usr/bin:/bin LANG=C.UTF-8 "$3/bin/python" -c '
import sys
sys.path.insert(0, ".")
try:
    from app.portal.client import PROTOCOLS
except ImportError:
    PROTOCOLS = ()
print(" ".join(str(int(x)) for x in PROTOCOLS))' 2>/dev/null || true
}

common_protocol() {  # common_protocol "<版本…>" "<版本…>"：有共同的版本時回傳 0
  local a b
  for a in $1; do for b in $2; do [[ "$a" == "$b" ]] && return 0; done; done
  return 1
}

portal_api_as() {  # portal_api_as <帳號> <路徑>：以這個帳號（專案帳號加上入口用戶端群組，與專案服務相同）向入口內部 API 發 GET
  if [[ "$1" == nobody ]]; then
    runuser -u nobody -- curl --noproxy '*' -fsS -m 5 --unix-socket "$PORTAL_SOCK" "http://portal$2" 2>/dev/null
  else
    runuser -u "$1" -g "$1" -G "$PORTAL_CLIENT_GROUP" -- curl --noproxy '*' -fsS -m 5 --unix-socket "$PORTAL_SOCK" "http://portal$2" 2>/dev/null
  fi
}

portal_db_q() {  # portal_db_q <SQL>：入口資料庫的查詢結果（無法查詢時空白）
  psql_q "$1" "rallydrs_$PORTAL_CODE" 2>/dev/null || true
}

# 平台管理員的三種來源（v5.5.0，與 app/portal/grants.platform_admin_sources 相同）：平台緊急帳號（有密碼的 admin）、
# 平台管理員 AD 群組（sys_admin）、個別指定（platform_admin）；不含停用與改名（#）的帳號
PLATFORM_ADMIN_WHERE="((role = 'admin' AND password_hash IS NOT NULL) OR sys_admin OR platform_admin) AND disabled_at IS NULL AND position('#' in username) = 0"
PLATFORM_ADMIN_HELP="個別指定 AD 帳號：sudo rallydrs portal platform-admin add <帳號>；平台緊急帳號：sudo rallydrs portal flask create-admin --username <帳號>"

portal_platform_admins() {  # 入口的平台管理員人數（無法查詢時空白；入口還沒升級到 v5.5.0 時不含個別指定）
  local n
  n="$(portal_db_q "SELECT count(*) FROM \"user\" WHERE $PLATFORM_ADMIN_WHERE")"
  [[ -n "$n" ]] || n="$(portal_db_q "SELECT count(*) FROM \"user\" WHERE ((role = 'admin' AND password_hash IS NOT NULL) OR sys_admin) AND disabled_at IS NULL AND position('#' in username) = 0")"
  echo "$n"
}

portal_no_group_note() {  # portal install 摘要：沒有設定平台管理員 AD 群組時的說明（依個別指定的人數）
  local n
  n="$(portal_db_q "SELECT count(*) FROM \"user\" WHERE platform_admin AND role <> 'admin' AND password_hash IS NULL AND disabled_at IS NULL AND position('#' in username) = 0")"
  if [[ "$n" =~ ^[1-9] ]]; then
    echo "  ${Y}尚未設定平台管理員 AD 群組${N}：平台管理員是平台緊急帳號與個別指定的 $n 位 AD 帳號（sudo rallydrs portal platform-admin list；群組可在後台 → AD 驗證 → 平台管理員群組設定）"
  else
    echo "  ${Y}尚未設定平台管理員 AD 群組${N}：只有平台緊急帳號能管理入口。指定 IT 人員：後台 → 帳號管理 → 開啟帳號 →「設為平台管理員」，或 sudo rallydrs portal platform-admin add <帳號>；也可以設定群組（後台 → AD 驗證 → 平台管理員群組）"
  fi
}

restart_and_wait() {
  systemctl restart "$P_TARGET"
  wait_healthy
}

target_list() {  # target_list [--all]：portal enroll / rotate-key 的專案（--project 或 --all）→ 陣列 TARGETS
  TARGETS=()
  if [[ "${1:-}" == --all ]]; then mapfile -t TARGETS < <(projects)
  elif [[ -n "${PORTAL_TARGET:-}" ]]; then TARGETS=("$PORTAL_TARGET")
  fi
  return 0
}

cmd_portal_enroll() {  # rallydrs portal enroll --project <p> | --all
  need_root
  portal_installed || die "平台入口尚未安裝：sudo rallydrs portal install"
  local p
  target_list "$@"
  ((${#TARGETS[@]})) || die "用法：rallydrs portal enroll --project <專案> | --all"
  for p in "${TARGETS[@]}"; do
    ( set_project "$p"; need_project; lock_project
      step "專案 $p：入口金鑰與登記資料"
      portal_enroll "$p"
      enroll_audit "$p" "$ENROLLED_KID"
      write_registry "$p"
      info "完成（kid $(active_kid "$p")）" )
  done
}

cmd_portal_rotate_key() {  # rallydrs portal rotate-key --project <p> | --all：新公鑰加入 → 換用新私鑰 → 等舊票過期 → 移除舊金鑰
  need_root
  portal_installed || die "平台入口尚未安裝：sudo rallydrs portal install"
  local p old new wait="${RALLYDRS_ROTATE_WAIT:-120}" pairs=() x
  target_list "$@"
  ((${#TARGETS[@]})) || die "用法：rallydrs portal rotate-key --project <專案> | --all"
  for p in "${TARGETS[@]}"; do
    [[ -f "$ETC_BASE/$p/install.conf" ]] || die "專案 $p 尚未安裝"
    old="$(active_kid "$p")"
    [[ -n "$old" ]] || die "專案 $p 還沒有入口金鑰：sudo rallydrs portal enroll --project $p"
    step "專案 $p：新增金鑰（舊金鑰 $old 暫時保留）"
    # 先把新公鑰加進 portal.pub（專案兩把都接受），再讓入口改用新私鑰
    new="$( set_project "$p"; lock_project; k="$(new_portal_key "$p")"; write_pub "$p" "$k" "$old"; set_active_kid "$p" "$k"; printf '%s' "$k" )"
    [[ "$new" =~ ^[0-9a-f]{16}$ ]] || die "專案 $p 更換金鑰失敗"
    info "公鑰 $new 已加入 portal.pub，入口改用新金鑰簽發"
    pairs+=("$p:$old:$new")
  done
  step "等待以舊金鑰簽發的進入票過期（${wait} 秒）"
  sleep "$wait"
  for x in "${pairs[@]}"; do
    IFS=: read -r p old new <<<"$x"
    ( set_project "$p"; lock_project
      write_pub "$p" "$new"
      rm -f -- "${PORTAL_KEYS:?}/${p:?}/${old:?}.key"
      enroll_audit "$p" "$new（取代 $old）" key_rotate
      write_registry "$p" )
    info "專案 $p：舊金鑰 $old 已移除"
  done
  echo "${G}金鑰更換完成${N}"
}

table() {  # 以 tab 分隔的表格對齊顯示（沒有 column 指令時原樣輸出）
  if command -v column >/dev/null 2>&1; then column -t -s $'\t'; else cat; fi
}

cmd_portal_import() {  # rallydrs portal import --project <p> [--dry-run] [--overwrite] [--emergency-accounts]
  need_root
  portal_installed || die "平台入口尚未安裝：sudo rallydrs portal install"
  local p="${PORTAL_TARGET:-}" opts=() a dry=0
  [[ -n "$p" ]] || die "用法：rallydrs portal import --project <專案> [--dry-run] [--overwrite] [--emergency-accounts]"
  for a in "$@"; do
    case "$a" in
      --dry-run) opts+=("$a"); dry=1 ;;
      --overwrite|--emergency-accounts) opts+=("$a") ;;
      *) die "portal import 不認得的選項 $a（--dry-run、--overwrite、--emergency-accounts）" ;;
    esac
  done
  ( set_project "$p"; need_project ) || exit 1
  [[ -n "$(project_protocols "$p")" ]] || die "請先升級此專案到 v5.2.0 以上（sudo rallydrs --project $p upgrade）"
  ( set_project "$p"; lock_project; write_registry "$p" )
  step "從專案 $p 匯入帳號到平台入口$([[ $dry == 1 ]] && echo "（試算，不寫入）")"
  # 帳號清單（含本機帳號的密碼雜湊）只經過管線，不寫成檔案
  flask_in "$p" export-accounts | flask_portal import-accounts --project "$p" "${opts[@]}" | table \
    || die "匯入失敗（見上方訊息）"
  if [[ $dry == 0 ]]; then
    flask_in "$p" audit-host --action import_accounts --detail "帳號匯入平台入口${opts[*]:+（${opts[*]}）}" >/dev/null 2>&1 || true
    info "接下來：到 https://$DOMAIN/admin 確認帳號管理，再執行 sudo rallydrs --project $p portal-enable"
  fi
}

cmd_portal_enable() {  # rallydrs --project <p> portal-enable：改用入口登入（先檢查，全部通過才切換）
  need_root
  need_project
  lock_project
  load_project_conf
  portal_installed || die "平台入口尚未安裝：sudo rallydrs portal install"
  [[ "$(auth_mode_of "$P")" != portal ]] || { info "專案 $P 已經使用入口登入"; return 0; }
  step "改用入口登入前的檢查"
  local body port pp hp n kid probs
  # 網址都要在主機的網域（host.conf 的 DOMAIN）之下：入口簽發的進入票、專案接受的發行者與 cookie 都依網址比對，
  # 不一致時切換後所有人都無法從入口進入
  probs="$(instance_domain_problems "$P"; instance_domain_problems "$PORTAL_CODE")"
  [[ -z "$probs" ]] || die "網址與這台主機的網域 $DOMAIN（$HOST_CONF）不一致，沒有切換：
$(sed 's/^/        - /' <<<"$probs")
        修正：sudo rallydrs --project $P install 與 sudo rallydrs portal install（依 $HOST_CONF 重新產生 app.env 與登記資料），再執行 portal-enable"
  info "網址：入口 https://$DOMAIN、專案 https://$P_HOSTNAME"
  port="$(conf_value "$PORTAL_ETC/install.conf" PORT)"
  body="$(healthz_get "$port" "$PORTAL_ETC/app.env")"
  [[ -n "$body" ]] && healthz_ok "$body" "$PORTAL_CODE" || die "平台入口的網頁服務沒有正常回應：sudo rallydrs portal status"
  info "平台入口正常"
  portal_enroll "$P"
  enroll_audit "$P" "$ENROLLED_KID"
  kid="$(active_kid "$P")"
  [[ -n "$kid" ]] && pub_kids "$P" | grep -qxF "$kid" || die "專案 $P 的入口金鑰不一致：sudo rallydrs portal enroll --project $P"
  info "入口金鑰 $kid"
  pp="$(project_protocols "$P")"
  [[ -n "$pp" ]] || die "專案 $P 沒有回報接受的進入票版本：請先升級到 v5.2.0 以上"
  write_registry "$P"
  hp="$(portal_api_as "$P_USER" /v1/hello | json_protocols portal-api)"
  [[ -n "$hp" ]] || die "專案帳號 $P_USER 連不到入口內部 API（$PORTAL_SOCK）：sudo systemctl status $PORTAL_API_UNIT；確認已執行 sudo rallydrs host-setup（群組 $PORTAL_CLIENT_GROUP）"
  common_protocol "$pp" "$hp" || die "入口（版本 $hp）與專案 $P（版本 $pp）沒有共同的進入票版本：先升級較舊的一方（入口：sudo rallydrs portal upgrade）"
  info "內部 API 可連線，進入票版本 入口 $hp／專案 $pp"
  n="$(portal_api_as "$P_USER" /v1/members | python3 -c 'import json, sys
try:
    d = json.loads(sys.stdin.read())
except ValueError:
    d = {}
print(sum(1 for m in d.get("members", []) if isinstance(m, dict) and (m.get("role") == "admin" or m.get("sa") is True)))' 2>/dev/null || echo 0)"
  [[ "$n" =~ ^[1-9] ]] || die "入口沒有任何人能管理專案 $P（沒有系統管理員授權，也沒有平台緊急帳號）：到 https://$DOMAIN/admin/accounts?project=$P 指派"
  n="$(portal_platform_admins)"
  [[ "$n" =~ ^[1-9] ]] || die "平台入口沒有平台管理員（平台緊急帳號、平台管理員 AD 群組成員或個別指定的 AD 帳號）：$PLATFORM_ADMIN_HELP"
  info "可管理專案的帳號與平台管理員都已設定"
  probs="$(instance_domain_problems "$P")"
  [[ -z "$probs" ]] || die "入口登記資料與網域 $DOMAIN 不一致，沒有切換：$probs（sudo rallydrs portal enroll --project $P）"
  step "切換專案 $P 為入口登入"
  set_env "$P_ENV" AUTH_MODE portal
  write_registry "$P"
  restart_and_wait
  flask_p portal-cutover --enable
  flask_p portal-sync --queue || warn "成員同步沒有排入：sudo rallydrs --project $P flask portal-sync --queue"
  flask_p audit-host --action portal_enable --detail "改用平台入口登入" >/dev/null 2>&1 || true
  flask_portal audit-host --action portal_enable --detail "專案 $P 改用平台入口登入" >/dev/null 2>&1 || true
  echo "${G}${B}專案 $P 已改用入口登入${N}：使用者從 https://$DOMAIN/ 進入；退回本機登入：sudo rallydrs --project $P portal-disable"
  cmd_doctor || true
}

cmd_portal_disable() {  # rallydrs --project <p> portal-disable：退回本機登入（AD／本機緊急帳號）
  need_root
  need_project
  lock_project
  load_project_conf
  [[ "$(auth_mode_of "$P")" == portal ]] || { info "專案 $P 沒有使用入口登入（AUTH_MODE=$(auth_mode_of "$P")）"; return 0; }
  step "專案 $P 退回本機登入"
  set_env "$P_ENV" AUTH_MODE ldap
  restart_and_wait
  flask_p portal-cutover --disable
  write_registry "$P"
  flask_p audit-host --action portal_disable --detail "退回本機登入" >/dev/null 2>&1 || true
  if portal_installed; then flask_portal audit-host --action portal_disable --detail "專案 $P 退回本機登入" >/dev/null 2>&1 || true; fi
  warn "入口上變更的密碼與 AD 設定不會帶回專案：專案使用切換前的本機帳號密碼與「系統設定 → AD 驗證」；角色維持最後一次同步的結果。"
  echo "${G}已退回本機登入${N}：https://$P_HOSTNAME/login；再改用入口：sudo rallydrs --project $P portal-enable"
}

cmd_portal_stop() {  # 入口暫停對外（$DOMAIN 改回靜態替代頁）；專案已登入的工作階段在寬限時間內可用
  need_root
  need_project
  lock_project
  load_project_conf
  step "停止平台入口"
  systemctl stop "$P_TARGET" "${P_UNITS[@]}" "$PORTAL_API_UNIT" 2>/dev/null || true
  PORTAL_STOPPED=1
  save_project_conf
  swap_nginx 1 unlink || die "nginx 設定錯誤（見上方訊息），已還原。"
  echo "${G}平台入口已停止${N}：https://$DOMAIN/ 顯示替代頁；入口登入的專案在寬限時間後需要重新進入（緊急時：sudo rallydrs --project <專案> rescue-link 或 portal-disable）。啟動：sudo rallydrs portal start"
}

cmd_portal_start() {
  need_root
  need_project
  lock_project
  load_project_conf
  PORTAL_STOPPED=""
  save_project_conf
  start_project_units
  wait_healthy
  swap_nginx 1 link || die "nginx 設定錯誤（見上方訊息），已還原。"
  echo "${G}平台入口已啟動${N}：https://$DOMAIN/"
}

cmd_portal_remove() {  # rallydrs portal remove [--purge] [--yes]：所有專案都是本機登入時才可移除
  need_root
  local purge=0 a p bad=()
  for a in "$@"; do case "$a" in --purge) purge=1 ;; *) die "portal remove 不認得的選項 $a（--purge、--yes）" ;; esac; done
  lock_host
  need_project
  lock_project
  load_project_conf
  for p in $(projects); do [[ "$(auth_mode_of "$p")" == portal ]] && bad+=("$p"); done
  ((${#bad[@]} == 0)) || die "這些專案還在使用入口登入：${bad[*]}。先執行 sudo rallydrs --project <專案> portal-disable"
  warn "移除平台入口：服務停止、nginx 改回靜態入口頁、刪除所有進入票金鑰與各專案的 portal.pub$([[ $purge == 1 ]] && echo "，並刪除入口的資料庫、資料、程式與設定（備份 $P_BAK 保留）")。"
  if [[ "${OPT_YES:-0}" != 1 ]]; then
    if { : < /dev/tty; } 2>/dev/null; then
      local ans
      read -r -p "    確定移除？輸入 yes 繼續：" ans < /dev/tty || ans=""
      [[ "$ans" == yes ]] || die "已取消"
    else die "非互動執行請加 --yes"; fi
  fi
  step "停止並停用平台入口的服務"
  systemctl disable --now -q "$P_TARGET" "$PORTAL_API_UNIT" "$PORTAL_TLS_PATH" "rallydrs-upgrade@$P.path" 2>/dev/null || true
  systemctl stop "${P_UNITS[@]}" 2>/dev/null || true
  systemctl unmask -q "rallydrs-ocr@$P.service" "rallydrs-ai@$P.service" 2>/dev/null || true
  mv -f "$P_CONF" "$P_CONF.removed"   # portal_installed 不再成立；重新安裝時沿用這份設定
  step "nginx：$DOMAIN 改回靜態入口頁"
  if ! swap_nginx 1 unlink; then
    mv -f "$P_CONF.removed" "$P_CONF"
    die "nginx 設定錯誤（見上方訊息），已還原；平台入口的服務已停止：sudo rallydrs portal start"
  fi
  rm -f -- "${PORTAL_NGINX:?}"
  step "刪除進入票金鑰與專案的入口公鑰"
  rm -rf -- "${PORTAL_KEYS:?}" "${PORTAL_REG:?}"
  for p in $(projects); do rm -f -- "${ETC_BASE:?}/${p:?}/portal.pub"; done
  if [[ $purge == 1 ]]; then
    step "刪除入口的資料庫、資料、程式與設定"
    if [[ "$(psql_q "SELECT 1 FROM pg_database WHERE datname = '$P_DB'" 2>/dev/null)" == 1 ]]; then
      terminate_backends
      pg_admin -c "DROP DATABASE \"$P_DB\""
    fi
    pg_admin -c "DROP ROLE IF EXISTS \"$P_DB\"" 2>/dev/null || true
    rm -rf -- "${LIB_BASE:?}/${PORTAL_CODE:?}" "${ETC_BASE:?}/${PORTAL_CODE:?}" "${OPT_BASE:?}/${PORTAL_CODE:?}" \
      "${SYSTEMD_DIR:?}/rallydrs-web@${PORTAL_CODE:?}.service.d" "${SYSTEMD_DIR:?}/rallydrs-maint@${PORTAL_CODE:?}.service.d"
    info "備份 $P_BAK 保留（不需要時自行刪除）；系統帳號 $P_USER 保留"
  fi
  systemctl daemon-reload
  echo "${G}平台入口已移除${N}$([[ $purge == 1 ]] || echo "（資料庫與資料保留；重新安裝：sudo rallydrs portal install）")"
}

cmd_rescue_link() {  # rallydrs --project <p> rescue-link [--user U] [--admin] [--minutes N]（入口：rallydrs portal rescue-link）
  need_root
  if is_portal_p; then portal_installed || die "平台入口尚未安裝：sudo rallydrs portal install"; fi
  need_project
  flask_p rescue-link "$@"
}

cmd_platform_admin() {  # rallydrs portal platform-admin add <帳號> | remove <帳號> | list：個別指定的平台管理員
  is_portal_p || die "platform-admin 只能在平台入口使用：sudo rallydrs portal platform-admin add <帳號> | remove <帳號> | list"
  local sub="${1:-}"
  case "$sub" in
    add|remove) [[ $# -eq 2 && -n "$2" && "$2" != -* ]] || die "用法：sudo rallydrs portal platform-admin $sub <帳號>（AD 帳號，例如 wang.xiaoming）" ;;
    list) [[ $# -eq 1 ]] || die "用法：sudo rallydrs portal platform-admin list" ;;
    *) die "用法：sudo rallydrs portal platform-admin add <帳號> | remove <帳號> | list" ;;
  esac
  need_root
  portal_installed || die "平台入口尚未安裝：sudo rallydrs portal install"
  need_project
  flask_p platform-admin "$@"
}

cmd_audit_reconcile() {  # rallydrs audit-reconcile [--days 7] [--project p]：專案接受過、入口卻沒有發出的進入票
  need_root
  local days=7 only="${PORTAL_TARGET:-}" p since since2 entries issued complete nbad=0 nseen=0 nskip=0 at h
  while (($#)); do
    case "$1" in
      --days) [[ "${2:-}" =~ ^[1-9][0-9]?$ ]] && (( $2 <= 30 )) || die "--days 需為 1～30（入口的發出紀錄只保留 30 天）"
              days="$2"; shift 2 ;;
      *) die "audit-reconcile 不認得的選項 $1（--days <天數>、--project <專案>）" ;;
    esac
  done
  load_host_conf
  portal_installed || { info "這台主機沒有平台入口，不需要比對"; return 0; }
  since="$(date -d "-$days days" +%Y-%m-%dT%H:%M:%S)"
  since2="$(date -d "-$((days + 1)) days" +%Y-%m-%dT%H:%M:%S)"   # 入口的發出時間比專案的接受時間早
  for p in $(projects); do
    [[ -z "$only" || "$p" == "$only" ]] || continue
    entries="$(FLASK_TIMEOUT=120 flask_in "$p" portal-entries --since "$since" 2>/dev/null)" \
      || { warn "專案 $p：無法讀取進入紀錄（版本早於 v5.2.0？）"; continue; }
    issued="$(FLASK_TIMEOUT=120 flask_portal ticket-log --project "$p" --since "$since2" 2>/dev/null)" \
      || die "無法讀取入口的發出紀錄（sudo rallydrs portal flask ticket-log --project $p --since $since2）"
    # 入口的發出紀錄從這個時間起才完整（保留期限、入口還原）；之前的進入紀錄無法比對，不列為危險
    complete="$(awk -F'\t' '$1 == "#complete" { print $2; exit }' <<<"$issued")"
    while IFS=$'\t' read -r at h _; do
      [[ "$h" =~ ^[0-9a-f]{32}$ ]] || continue
      if [[ -n "$complete" && "$at" < "$complete" ]]; then nskip=$((nskip + 1)); continue; fi
      nseen=$((nseen + 1))
      if ! cut -f2 <<<"$issued" | grep -qxF "$h"; then
        nbad=$((nbad + 1))
        echo "${R}[危險]${N} 專案 $p 在 $at 接受了入口沒有發出的進入票（jti 雜湊 $h）"
      fi
    done <<<"$entries"
  done
  echo "比對 $days 天內的進入紀錄 $nseen 筆：$([[ $nbad == 0 ]] && echo "全部由入口發出" || echo "$nbad 筆不是入口發出（入口金鑰可能外洩：sudo rallydrs portal rotate-key --all）")$( ((nskip)) && echo "；入口還原或紀錄保留期限之前的 $nskip 筆無法比對")"
  ((nbad == 0))
}

cmd_portal_install() {  # rallydrs portal install [選項]：平台入口（帳號、資料庫、程式、服務、nginx、每個專案的金鑰與登記）
  need_root
  local host_opts=() do_host=0 o_domain="" import_from="" p
  # OPT_* 由 apply_options 以間接參照讀取
  # shellcheck disable=SC2034
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --name) O_NAME="$2"; shift 2 ;;
      --port) O_PORT="$2"; shift 2 ;;
      --workers) O_WORKERS="$2"; shift 2 ;;
      --admin-user) O_ADMIN="$2"; shift 2 ;;
      --repo) O_REPO="$2"; shift 2 ;;
      --branch) O_BRANCH="$2"; shift 2 ;;
      --ldap-url) OPT_LDAP_URL="${OPT_LDAP_URL:+$OPT_LDAP_URL;}$2"; shift 2 ;;
      --ad-domain) OPT_AD_DOMAIN="$2"; shift 2 ;;
      --base-dn) OPT_BASE_DN="$2"; shift 2 ;;
      --required-group) OPT_REQUIRED_GROUP="${OPT_REQUIRED_GROUP:+$OPT_REQUIRED_GROUP;}$2"; shift 2 ;;
      --platform-group) OPT_PLATFORM_GROUP="${OPT_PLATFORM_GROUP:+$OPT_PLATFORM_GROUP;}$2"; shift 2 ;;
      --import-from) import_from="$2"; shift 2 ;;
      --no-prompt) OPT_NO_PROMPT=1; shift ;;
      --host-setup) do_host=1; shift ;;
      --ntp) host_opts+=("$1" "$2"); do_host=1; shift 2 ;;
      --domain) valid_domain "$2"; o_domain="$REPLY"; host_opts+=(--domain "$o_domain"); do_host=1; shift 2 ;;
      --offline) host_opts+=("$1"); OPT_OFFLINE=1; shift ;;
      --ip) host_opts+=("$1" "$2"); do_host=1; shift 2 ;;
      --no-ip-access) host_opts+=("$1"); do_host=1; shift ;;
      --skip-dns-check) OPT_SKIP_DNS=1; shift ;;
      -h|--help) usage; exit 0 ;;
      *) die "portal install 不認得的選項 $1（rallydrs --help 查看說明）" ;;
    esac
  done
  if [[ -n "$import_from" ]]; then
    [[ "$import_from" =~ $PROJECT_RE ]] && ! is_reserved "$import_from" && [[ -f "$ETC_BASE/$import_from/install.conf" ]] \
      || die "--import-from：找不到專案 $import_from"
  fi
  local d0="$DOMAIN"
  DOMAIN="${o_domain:-$DOMAIN}"; set_project "$P"
  dns_preflight "$( [[ -f "$P_CONF" ]] && echo warn || echo die)" 安裝 "尚未做任何變更。"
  DOMAIN="$d0"; set_project "$P"
  lock_host
  if [[ ! -f "$HOST_CONF" ]]; then
    do_host=1
    [[ -n "${O_REPO:-}" ]] && host_opts+=(--repo "$O_REPO")
    [[ -n "${O_BRANCH:-}" ]] && host_opts+=(--branch "$O_BRANCH")
  fi
  if [[ $do_host == 1 ]]; then cmd_host_setup "${host_opts[@]}"; fi
  load_host_conf
  set_project "$P"
  lock_project
  if [[ ! -f "$P_CONF" && -f "$P_CONF.removed" ]]; then mv -f "$P_CONF.removed" "$P_CONF"; info "沿用移除前的設定 $P_CONF"; fi
  local fresh=1
  if [[ -f "$P_CONF" ]]; then fresh=0; info "平台入口已安裝過：重新套用設定（資料、金鑰與密碼不變）"; fi
  load_project_conf
  [[ $fresh == 1 ]] && ADMIN_USER=platform-admin
  NAME="${O_NAME:-${NAME:-平台入口}}"
  PORT="${O_PORT:-$PORT}" WORKERS="${O_WORKERS:-$WORKERS}" ADMIN_USER="${O_ADMIN:-$ADMIN_USER}"
  REPO="${O_REPO:-${REPO:-$HOST_REPO}}" BRANCH="${O_BRANCH:-${BRANCH:-$HOST_BRANCH}}"
  # shellcheck disable=SC2034  # save_project_conf 以間接參照寫入
  PROFILE="" PROFILE_DIR="" KIND=portal PORTAL_STOPPED=""
  [[ -n "$WORKERS" ]] || WORKERS=2
  validate_project_conf
  alloc_port
  local t0=$SECONDS
  create_project_user
  ensure_client_group
  fetch_code
  setup_code_perms
  setup_venv
  stop_project_units
  setup_project_dirs
  write_app_env
  save_project_conf
  install -d -m 750 "$PORTAL_KEYS" "$PORTAL_REG"
  own root:rallydrs_portal "$PORTAL_KEYS" "$PORTAL_REG"
  install_tmpfiles
  provision_db
  db_migrate
  if [[ -n "$import_from" ]]; then
    step "匯入專案 $import_from 的 AD 與登入安全設定"
    flask_in "$import_from" export-login-config | flask_p import-login-config --from "$import_from" \
      || die "匯入登入設定失敗（專案 $import_from 需要 v5.2.0 以上：sudo rallydrs --project $import_from upgrade）"
  fi
  init_admin
  apply_options
  if [[ -n "${OPT_PLATFORM_GROUP:-}" ]]; then
    flask_p config-set platform_admin_group "$OPT_PLATFORM_GROUP" >/dev/null
    info "平台管理員 AD 群組已設定"
  fi
  for p in $(projects); do
    ( set_project "$p"; lock_project
      step "專案 $p：入口金鑰與登記資料"
      portal_enroll "$p"
      enroll_audit "$p" "$ENROLLED_KID"
      write_registry "$p" )
  done
  write_project_nginx
  start_project_units
  wait_healthy
  prompt_admin
  echo
  echo "${G}${B}平台入口安裝完成${N}（$(( SECONDS - t0 )) 秒）"
  echo "  網址：${B}https://$DOMAIN/${N}$([[ "$TLS" == self-signed ]] && echo "（自簽憑證，瀏覽器第一次會警告）")"
  echo "  後台：${B}https://$DOMAIN/admin${N}（平台管理員：平台緊急帳號、平台管理員 AD 群組成員或個別指定的 AD 帳號）"
  ip_on && echo "  IP 備援入口（DNS 無法使用時）：https://$IP_ADDR/ 與 https://$IP_ADDR/admin（自簽憑證；登入會記「IP 備援入口登入」）"
  if [[ -n "${ADMIN_PW:-}" ]]; then
    echo "  平台緊急帳號：${B}$ADMIN_USER${N}  密碼：${B}$ADMIN_PW${N}"
    echo "  ${D}（只顯示這一次；也存在 $P_ETC/.admin-initial-password，記下後可刪除）${N}"
  elif [[ "${ADMIN_CUSTOM:-0}" == 1 ]]; then
    echo "  平台緊急帳號：${B}$ADMIN_USER${N}（密碼是你剛設定的）"
  fi
  if [[ "$(flask_p config-get platform_admin_group 2>/dev/null | tail -n1)" =~ ^(\[\])?$ ]]; then
    portal_no_group_note
  fi
  echo "  下一步："
  for p in $(projects); do
    if [[ "$(auth_mode_of "$p")" != portal ]]; then
      echo "   - 專案 $p：sudo rallydrs portal import --project $p --dry-run，確認後去掉 --dry-run，再 sudo rallydrs --project $p portal-enable"
      echo "     （第一次轉換、專案的本機緊急帳號要成為平台緊急帳號時另加 --emergency-accounts）"
    fi
  done
  echo "   - 新專案：sudo rallydrs --project <代號> install --name <顯示名稱>（自動使用入口登入）"
  echo
  cmd_doctor || true
}

# ---------------------------------------------------------------- upgrade（網頁按鈕與主機指令相同）

cmd_upgrade() {
  need_root
  need_project
  lock_project
  load_project_conf
  [[ -d "$P_CODE/.git" ]] || die "$P_CODE 不是 git 安裝，無法升級。"
  step "升級前備份"
  cmd_backup --quiet
  step "更新程式碼（$REPO $BRANCH）"
  local before after vb va
  before="$(git -C "$P_CODE" rev-parse HEAD)"
  vb="$(cat "$P_CODE/VERSION" 2>/dev/null || echo "?")"
  git -C "$P_CODE" remote set-url origin "$REPO"
  git -C "$P_CODE" fetch -q origin "$BRANCH"
  git -C "$P_CODE" merge -q --ff-only "origin/$BRANCH" 2>/dev/null \
    || { warn "有本機修改，改為與 origin/$BRANCH 一致"; git -C "$P_CODE" reset -q --hard "origin/$BRANCH"; }
  after="$(git -C "$P_CODE" rev-parse HEAD)"
  va="$(cat "$P_CODE/VERSION" 2>/dev/null || echo "?")"
  if [[ ! -f "$P_CODE/scripts/rallydrs.sh" || ! -d "$P_CODE/migrations" ]]; then
    git -C "$P_CODE" reset -q --hard "$before"
    die "origin/$BRANCH 不是 v5 以上的版本（沒有 scripts/rallydrs.sh），已還原到原本的版本。"
  fi
  info "v$vb（${before:0:7}）→ v$va（${after:0:7}）"
  # 交給新版腳本完成後續步驟（新版可能有新的相依套件、資料庫結構或設定）；專案鎖由新程序沿用。
  # 升級前的 commit 一併傳入：資料庫結構升級失敗時退回原本的程式
  DR_UPGRADE_FROM="$before" exec bash "$P_CODE/scripts/rallydrs.sh" --project "$P" _post_upgrade
}

cmd_post_upgrade() {
  need_root
  need_project
  lock_project
  load_project_conf
  [[ -f "$TLS_SNIPPET" ]] || die "主機層尚未設定：sudo rallydrs host-setup"
  setup_code_perms
  setup_venv
  is_portal_p || ensure_ocr_model
  [[ "$(psql_q "SELECT 1 FROM pg_database WHERE datname = '$P_DB'" 2>/dev/null)" == 1 ]] \
    || die "找不到資料庫 $P_DB：請由主機管理員執行 sudo rallydrs --project $P install"
  # 文件格式設定檔（v5.1.0 起）：install.conf 沒有記錄時用與專案同名的內建設定檔（cfxd）
  is_portal_p || [[ -n "$PROFILE" ]] || PROFILE="$(default_profile)"
  local rev_before
  rev_before="$(psql_q "SELECT version_num FROM alembic_version" "$P_DB" 2>/dev/null || true)"
  # 進入票版本（重新啟動前檢查，不符時退回原本的程式）
  upgrade_protocol_guard "$rev_before"
  stop_project_units
  setup_project_dirs
  is_portal_p || refresh_assembled_profile
  write_app_env
  if ! is_portal_p && [[ -z "$PROFILE" ]]; then
    upgrade_failed "$rev_before" "沒有文件格式設定檔：在 $P_CONF 加上 PROFILE=<設定檔代號>（客戶自有的設定檔另加 PROFILE_DIR=$P_PROFILE_DIR 並放入設定檔）"
  fi
  is_portal_p || check_profile_loads || upgrade_failed "$rev_before" "文件格式設定檔 $PROFILE 無法載入（見上方訊息）"
  save_project_conf
  ( db_migrate ) || upgrade_failed "$rev_before"
  finish_profile_swap
  write_project_nginx
  start_project_units
  clear_pdf_cache
  wait_healthy
  if ! is_portal_p && portal_installed; then write_registry "$P" || true; fi
  local drift
  drift="$(host_drift "$P_CODE")"
  [[ -n "$drift" ]] && warn "主機層的檔案有新版（$drift）：請由主機管理員執行 sudo rallydrs host-setup（影響所有專案，網頁升級不會變更）。"
  echo "${G}${B}專案 $P 升級完成${N}：v$(cat "$P_CODE/VERSION" 2>/dev/null || echo "?")（$(git -C "$P_CODE" rev-parse --short HEAD 2>/dev/null)）"
  cmd_doctor || true
}

# 升級後的程式與另一方（入口 / 專案）必須有共同的進入票版本，否則入口登入會全部失敗：
# 專案（入口登入）：入口內部 API 的 /v1/hello 列出的版本；入口：每個入口登入的專案在登記資料列出的版本
upgrade_protocol_guard() {  # upgrade_protocol_guard <升級前的結構版本>
  local rev_before="$1" mine other f p bad=()
  mine="$(code_protocols "$P_USER" "$P_CODE" "$P_VENV")"
  if is_portal_p; then
    [[ -d "$PORTAL_REG" ]] || return 0
    for f in "$PORTAL_REG"/*.json; do
      [[ -f "$f" ]] || continue
      [[ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("auth_mode", ""))' "$f" 2>/dev/null)" == portal ]] || continue
      p="$(basename "$f" .json)"
      other="$(json_protocols < "$f")"
      common_protocol "$mine" "$other" || bad+=("$p（$other）")
    done
    ((${#bad[@]} == 0)) || upgrade_failed "$rev_before" "新版入口（進入票版本 ${mine:-無}）與入口登入的專案 ${bad[*]} 沒有共同的版本：先升級這些專案"
    return 0
  fi
  [[ "$(auth_mode_of "$P")" == portal ]] || return 0
  other="$(portal_api_as "$P_USER" /v1/hello | json_protocols portal-api)"
  if [[ -z "$other" ]]; then
    warn "無法連到入口內部 API 確認進入票版本（入口停止中？）：升級後請執行 sudo rallydrs --project $P doctor"
    return 0
  fi
  common_protocol "$mine" "$other" || upgrade_failed "$rev_before" "入口版本太舊，請先 sudo rallydrs portal upgrade（入口 $other／新版專案 ${mine:-無}）"
}

upgrade_failed() {  # upgrade_failed <升級前的結構版本> [原因]：資料庫結構升級（或升級前的檢查）失敗
  local rev_before="$1" why="${2:-資料庫結構升級失敗}" from="${DR_UPGRADE_FROM:-}" rev_now
  rev_now="$(psql_q "SELECT version_num FROM alembic_version" "$P_DB" 2>/dev/null || true)"
  # 結構升級在單一交易中執行，失敗時資料庫維持原本的版本：退回升級前的程式，服務以原本的版本恢復
  revert_profile_swap
  if [[ -n "$from" && "$rev_now" == "$rev_before" && "$from" != "$(git -C "$P_CODE" rev-parse HEAD 2>/dev/null)" ]] \
     && git -C "$P_CODE" cat-file -e "$from^{commit}" 2>/dev/null; then
    warn "$why（資料庫維持原本的版本 ${rev_before:-?}）：程式退回升級前的 ${from:0:7}"
    git -C "$P_CODE" reset -q --hard "$from"
    setup_code_perms
    setup_venv
    start_project_units
    ( wait_healthy ) || true
    die "升級失敗，已退回原本的版本 v$(cat "$P_CODE/VERSION" 2>/dev/null || echo "?")（${from:0:7}）並重新啟動服務。修正後再執行 sudo rallydrs --project $P upgrade。"
  fi
  die "$why（見上方訊息），服務維持停止。修正後再執行 sudo rallydrs --project $P upgrade（升級前會先備份）；或用升級前的備份還原：sudo rallydrs --project $P restore <備份>"
}

# 系統設定頁「升級」按鈕（rallydrs-upgrade@<p>.path 觸發）。要求檔只看有沒有，內容不採用；
# 狀態與記錄寫在網頁服務不能寫入的 /var/lib/rallydrs/<p>/upgrade（status.json、upgrade.log，網頁只讀）。
cmd_web_upgrade() {
  need_root
  need_project
  local req="$P_INST/upgrade_request/request.json" st="$P_STATE" vb ok
  [[ -L "$P_INST/upgrade_request" ]] && { warn "upgrade_request 是符號連結，不處理"; return 0; }
  [[ -e "$req" || -L "$req" ]] || return 0
  # 先移除：升級過程重啟服務時不會再觸發一次（以專案帳號刪除：root 不在服務帳號可修改的資料夾裡寫入或刪除）
  as_user rm -f "$req" || { warn "無法刪除 $req，不處理"; return 0; }
  install -d -o root -g "$P_USER" -m 750 "$st"
  vb="$(cat "$P_CODE/VERSION" 2>/dev/null || echo "?")"
  upgrade_status() {  # upgrade_status running|done|error 訊息
    STATE="$1" MSG="$2" FROM="$vb" TO="$(cat "$P_CODE/VERSION" 2>/dev/null || echo "?")" AT="$(date '+%Y-%m-%d %H:%M:%S')" python3 -c \
      'import json, os; print(json.dumps({k.lower(): os.environ[k] for k in ("STATE", "MSG", "FROM", "TO", "AT")}, ensure_ascii=False))' \
      > "$st/status.json.tmp"
    chgrp "$P_USER" "$st/status.json.tmp"
    chmod 640 "$st/status.json.tmp"
    mv -f "$st/status.json.tmp" "$st/status.json"
  }
  install -o root -g "$P_USER" -m 640 /dev/null "$st/upgrade.log"
  upgrade_status running "升級中"
  ok=0
  DR_WEB_UPGRADE=1 bash "$SELF" --project "$P" upgrade >> "$st/upgrade.log" 2>&1 && ok=1
  if [[ $ok == 1 ]]; then upgrade_status "done" "升級完成"; else upgrade_status error "升級失敗，詳見記錄"; fi
  systemctl restart "rallydrs-upgrade@$P.path" 2>/dev/null || true
}

cmd_restart() {
  need_root
  need_project
  load_project_conf
  systemctl restart "$P_TARGET"
  wait_healthy
}

cmd_template() {
  need_root
  need_project
  [[ $# -ge 1 ]] || die "用法：rallydrs --project $P template <CheckList.xlsx>"
  lock_project
  install_template "$1"
}

cmd_status() {
  need_root
  need_project
  load_project_conf
  local s body extra=()
  if is_portal_p; then
    echo "${B}平台入口${N}（$NAME）https://$P_HOSTNAME/ → 127.0.0.1:$PORT$([[ "$PORTAL_STOPPED" == 1 ]] && echo "（已停止：sudo rallydrs portal start）")"
    extra=("$PORTAL_API_UNIT" "$PORTAL_TLS_PATH")
  else
    echo "${B}專案 $P${N}（$NAME）https://$P_HOSTNAME/ → 127.0.0.1:$PORT"
    echo "  文件格式設定檔：${PROFILE:-$(default_profile)}（$([[ -n "$PROFILE_DIR" ]] && echo "$PROFILE_DIR" || echo 內建)）"
    echo "  登入方式：$(auth_mode_of "$P" | sed 's/^portal$/平台入口（portal）/; s/^ldap$/本機登入（ldap）/')"
  fi
  [[ -n "$(ip_url_of "$P")" ]] && echo "  IP 備援入口：$(ip_url_of "$P")/"
  for s in "$P_TARGET" "${P_UNITS[@]}" "${extra[@]}" "rallydrs-upgrade@$P.path" nginx postgresql; do
    printf '  %-28s %s\n' "$s" "$(systemctl is-active "$s" 2>/dev/null || true)"
  done
  body="$(healthz_get "$PORT" "$P_ENV")"
  echo "  healthz：${body:-沒有回應}"
}

cmd_list() {
  need_root
  local p port name st hz n=0
  load_host_conf
  echo "${B}這台主機的專案${N}（網域 $DOMAIN，憑證 ${TLS:-未設定}）"
  if portal_installed; then
    port="$(conf_value "$PORTAL_ETC/install.conf" PORT)"
    st="$(systemctl is-active "rallydrs-web@$PORTAL_CODE" 2>/dev/null || true)"
    hz="$(healthz_get "$port" "$PORTAL_ETC/app.env" 3 | grep -q '"ok"' && echo 正常 || echo 沒有回應)"
    portal_running || st="已停止"
    printf '  %-10s %-16s https://%-36s 127.0.0.1:%-6s 網頁 %-9s healthz %s\n' "入口" "平台入口" "$DOMAIN/" "$port" "${st:-?}" "$hz"
  fi
  while read -r p; do
    [[ -n "$p" ]] || continue
    n=$((n + 1))
    port="$(conf_value "$ETC_BASE/$p/install.conf" PORT)"
    name="$(conf_value "$ETC_BASE/$p/install.conf" NAME)"
    st="$(systemctl is-active "rallydrs-web@$p" 2>/dev/null || true)"
    hz="$(healthz_get "$port" "$ETC_BASE/$p/app.env" 3 | grep -q '"ok"' && echo 正常 || echo 沒有回應)"
    printf '  %-10s %-16s https://%-36s 127.0.0.1:%-6s 網頁 %-9s healthz %-8s 登入 %s\n' "$p" "$name" "$p.$DOMAIN/" "$port" "${st:-?}" "$hz" "$(auth_mode_of "$p")"
  done < <(projects)
  (( n )) || echo "  （沒有專案）安裝：sudo rallydrs --project <代號> install"
  if ip_on; then
    local line
    echo "${B}IP 備援入口${N}（DNS 無法使用時；sudo rallydrs ip-access status）"
    while IFS= read -r line; do echo "  $line"; done < <(ip_summary_lines)
  fi
  return 0
}

# ---------------------------------------------------------------- backup / restore

cmd_backup() {  # 與系統設定頁的「立即備份」相同（同一個位置、同一種格式），另外附上 install.conf
  need_root
  need_project
  lock_project
  local quiet=0 args=() a out name root dest
  for a in "$@"; do case "$a" in --quiet) quiet=1 ;; --no-prune) args+=(--no-prune) ;; esac; done
  # install.conf 由 stdin 交給 flask backup，以服務帳號寫進備份並列入 SHA256SUMS：
  # 備份資料夾由服務帳號控制，root 不在裡面寫入任何檔案（避免被符號連結導到其他專案或系統的檔案）
  out="$(flask_p backup "${args[@]}" --install-conf - < "$P_CONF" 2>&1)" || die "備份失敗：$out"
  out="$(tail -n1 <<<"$out")"
  name="${out%%$'\t'*}"
  [[ "$name" =~ ^20[0-9]{6}-[0-9]{6}-[A-Za-z0-9]{4,12}$ ]] || die "備份失敗：$out"
  root="$(flask_p config-get backup_dir 2>/dev/null | tail -n1 || true)"
  dest="${root:-$P_BAK}/$name"
  [[ $quiet == 1 ]] || { echo "${G}備份完成${N}：$dest（$(as_user du -sh "$dest" 2>/dev/null | cut -f1)）"; info "還原：系統設定 → 備份還原；網頁無法開啟時 sudo rallydrs --project $P restore $dest"; }
}

terminate_backends() {
  psql_q "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE datname = '$P_DB' AND pid <> pg_backend_pid()" >/dev/null
}

# 網頁無法開啟時的救援還原：與系統設定頁相同的程式（flask restore-backup）——只接受這個專案、這個安裝的備份，
# 先自動備份目前資料，資料庫在單一交易中替換後升級結構，比備份新的稽核紀錄會保留；舊版（SQLite）備份經轉換程式還原
cmd_restore() {
  need_root
  need_project
  lock_project
  load_project_conf
  local src="" other=() a root name
  for a in "$@"; do
    case "$a" in
      --other-install) other=(--other-install) ;;
      -*) die "不認得的選項 $a（restore <備份資料夾> [--other-install]）" ;;
      *) src="$a" ;;
    esac
  done
  root="$(flask_p config-get backup_dir 2>/dev/null | tail -n1 || true)"
  root="${root:-$P_BAK}"
  [[ -n "$src" ]] || die "用法：rallydrs --project $P restore <備份資料夾>（例如 $(find "$root" -mindepth 1 -maxdepth 1 -type d -name '20*' 2>/dev/null | sort | tail -n1)）。網頁可以開啟時，請改用「系統設定 → 備份還原」。"
  if [[ -d "$src" ]]; then
    src="$(cd "$src" && pwd)"
    name="$(basename "$src")"
    if [[ "$(dirname "$src")" != "$(cd "$root" 2>/dev/null && pwd)" ]]; then
      # 備份位置以外的備份（例如從 NAS 或其他主機複製來的）：先複製到這個專案的備份位置
      [[ "$name" =~ ^20[0-9]{6}-[0-9]{6}-[A-Za-z0-9]{4,12}$ ]] || die "$src 不是備份資料夾（名稱應為 YYYYmmdd-HHMMSS-xxxx）"
      as_user test -e "$root/$name" && die "備份位置已有同名的 $name，請確認後再執行。"
      step "複製備份到 $root/$name"
      # root 讀取來源、由專案帳號寫入備份位置（備份位置由服務帳號控制，root 不在裡面寫入；硬連結保留）
      as_user mkdir -m 700 -- "$root/$name" || die "無法建立 $root/$name（專案帳號 $P_USER 需要能寫入備份位置）"
      tar -C "$src" -cf - . | as_user tar -C "$root/$name" --no-same-owner --no-same-permissions -xf - \
        || die "複製備份失敗"
    fi
  elif [[ -d "$root/$src" ]]; then
    name="$src"
  else
    die "找不到備份 $src（備份位置 $root）"
  fi
  restore_profile_dir "$root/$name"
  step "還原 $name（先自動備份目前的資料）"
  stop_project_units
  if ! flask_p restore-backup "$name" "${other[@]}"; then
    start_project_units
    die "還原失敗（見上方訊息），已重新啟動服務。"
  fi
  db_migrate
  info "設定檔 app.env 未變更"
  start_project_units
  wait_healthy
  echo "${G}還原完成${N}"
}

# ---------------------------------------------------------------- doctor

N_OK=0; N_EVENT=0; N_WARN=0; N_FAIL=0; LAST_GROUP=""; ABNORMAL=()
item() {  # item 狀態（ok / event / warn / alert / danger / fail）分組 名稱 說明 [修正方式]
  local st="$1" grp="$2" name="$3" detail="$4" fix="${5:-}" mark label=""
  if [[ "$grp" != "$LAST_GROUP" ]]; then echo; echo "${B}$grp${N}"; LAST_GROUP="$grp"; fi
  case "$st" in
    ok) mark="${G}✔${N}"; N_OK=$((N_OK + 1)) ;;
    event) mark="${D}i${N}"; label="事件"; N_EVENT=$((N_EVENT + 1)) ;;
    warn) mark="${Y}!${N}"; label="注意"; N_WARN=$((N_WARN + 1)) ;;
    alert) mark="${R}!!${N}"; label="告警"; N_FAIL=$((N_FAIL + 1)) ;;
    danger) mark="${R}✘${N}"; label="危險"; N_FAIL=$((N_FAIL + 1)) ;;
    *) mark="${R}✘${N}"; label="失敗"; N_FAIL=$((N_FAIL + 1)) ;;
  esac
  [[ "$st" != ok ]] && ABNORMAL+=("[$label] $grp / $name：$detail")
  local pad=$(( 18 - $(printf '%s' "$name" | LC_ALL=C.UTF-8 wc -L) ))
  (( pad < 1 )) && pad=1
  printf '  %s %s%*s %s\n' "$mark" "$name" "$pad" "" "$detail"
  [[ -n "$fix" && "$st" != ok ]] && printf '      %s→ %s%s\n' "$D" "$fix" "$N"
  return 0
}

storage_item() {  # 與 app/doctor.py 相同的分級；單位 GB（1024³）
  local line mount total used avail pct lv
  line="$(df -P -B1 "$1" 2>/dev/null | awk 'NR==2 {print $6, $2, $3, $4}')" || return 0
  read -r mount total used avail <<< "$line"
  [[ -n "${total:-}" && "$total" -gt 0 ]] || return 0
  pct=$(( used * 1000 / (used + avail) ))
  if (( pct >= 950 )); then lv=danger; elif (( pct >= 900 )); then lv=alert; elif (( pct >= 850 )); then lv=warn
  elif (( pct >= 800 )); then lv=event; else lv=ok; fi
  item "$lv" "儲存空間" "磁碟 $mount" "$(awk -v u="$used" -v t="$total" -v a="$avail" -v p="$pct" \
    'BEGIN {g=1024^3; printf "已用 %.1f GB / 共 %.1f GB（%.1f%%），剩餘 %.1f GB", u/g, t/g, p/10, a/g}')" \
    "清理舊資料或擴充磁碟；備份可在「系統設定 → 備份還原」減少保留份數或改存 NAS"
}

perm_item() {  # perm_item 分組 名稱 路徑 期望權限（可多個，以 | 分隔） 期望擁有者 修正
  local g="$1" n="$2" f="$3" want="$4" owner="$5" fix="$6" perm own
  if [[ ! -e "$f" ]]; then item fail "$g" "$n" "$f 不存在" "$fix"; return; fi
  perm="$(stat -c %a "$f")"; own="$(stat -c %U:%G "$f")"
  if [[ "|$want|" == *"|$perm|"* && "$own" == "$owner" ]]; then item ok "$g" "$n" "$perm $own"
  else item fail "$g" "$n" "$f 權限 $perm $own（應為 ${want//|/ 或 } $owner）" "$fix"; fi
}

cmd_doctor() {
  need_root
  if [[ -z "${P:-}" ]]; then  # 沒有指定專案：主機與平台入口，然後每個執行個體（入口在前）
    local p rc=0 list
    load_host_conf
    list="$(instances)"
    [[ -n "$list" ]] || { echo "這台主機還沒有專案。安裝：sudo rallydrs portal install，再 sudo rallydrs --project <代號> install"; return 0; }
    ( doctor_host ) || rc=1
    echo
    for p in $list; do ( ALLOW_PORTAL=1; load_host_conf; set_project "$p"; cmd_doctor ) || rc=1; echo; done
    return $rc
  fi
  load_host_conf
  [[ "$P" == "$PORTAL_CODE" ]] && ALLOW_PORTAL=1
  set_project "$P"
  local RP="--project $P" mode=""
  is_portal_p && RP="portal"
  N_OK=0; N_EVENT=0; N_WARN=0; N_FAIL=0; LAST_GROUP=""; ABNORMAL=()
  echo "${B}Rally_DailyReportSys 健檢：$(is_portal_p && echo 平台入口 || echo "專案 $P")${N}  $(date '+%Y-%m-%d %H:%M:%S')  $(hostname)"
  local g
  if ! project_installed; then item fail "專案" "安裝" "$(is_portal_p && echo 平台入口 || echo "專案 $P") 尚未安裝" "sudo rallydrs $RP install"; summary_doctor; return 1; fi
  load_project_conf
  is_portal_p || mode="$(auth_mode_of "$P")"

  g="系統"
  # shellcheck disable=SC1091
  . /etc/os-release
  case "${ID}:${VERSION_ID}" in
    ubuntu:24.04|ubuntu:26.04|debian:13) item ok "$g" "作業系統" "$PRETTY_NAME" ;;
    *) item warn "$g" "作業系統" "$PRETTY_NAME（未驗證）" ;;
  esac
  local mem
  mem=$(awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo)
  item "$( ((mem >= 1024)) && echo ok || echo warn)" "$g" "可用記憶體" "${mem} MB" "OCR 約需 1 GB，建議加記憶體或 swap"
  if [[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" == yes ]]; then item ok "$g" "時間同步" "NTP 已同步"
  else item warn "$g" "時間同步" "NTP 未同步（截圖日期檢查依賴正確的系統時間）" \
    "確認防火牆允許 UDP 123 對外（chronyc sources 查看）；或改用公司時間伺服器：sudo rallydrs host-setup --ntp <伺服器>"; fi

  g="程式"
  if [[ ! -f "$P_CODE/wsgi.py" ]]; then item fail "$g" "安裝位置" "$P_CODE 沒有程式" "sudo rallydrs $RP install"; summary_doctor; return 1; fi
  local rev behind=""
  rev="v$(cat "$P_CODE/VERSION" 2>/dev/null || echo ?) $(git -C "$P_CODE" log -1 --format='%h %cd' --date=format:'%Y-%m-%d' 2>/dev/null || echo 未知)"
  if timeout 15 git -C "$P_CODE" fetch -q origin "$BRANCH" 2>/dev/null; then
    behind="$(git -C "$P_CODE" rev-list --count "HEAD..origin/$BRANCH" 2>/dev/null || echo 0)"
  fi
  if [[ -z "$behind" ]]; then item ok "$g" "版本" "$rev（無法連線檢查新版）"
  elif [[ "$behind" == 0 ]]; then item ok "$g" "版本" "$rev（最新）"
  else item warn "$g" "版本" "$rev，有 $behind 個新版本" "sudo rallydrs $RP upgrade（或系統設定 → 版本紀錄 → 升級）"; fi
  if "$P_VENV/bin/python" -c "import flask, flask_migrate, alembic, psycopg, reportlab, openpyxl, rapidocr, onnxruntime, anthropic, cryptography" 2>/dev/null; then
    item ok "$g" "Python 套件" "$("$P_VENV/bin/python" --version)"
  else item fail "$g" "Python 套件" "缺少套件或虛擬環境損壞" "sudo rallydrs $RP install"; fi
  local ver n dir
  if ! is_portal_p; then
    read -r ver n dir <<< "$(ocr_models "$P_VENV")"
    if (( n >= 3 )); then item ok "$g" "OCR 模型" "$n 個模型檔"
    else item fail "$g" "OCR 模型" "尚未下載（截圖第一次辨識時會失敗）" "sudo rallydrs $RP install"; fi
  fi
  local drift
  drift="$(host_drift "$P_CODE")"
  if [[ -z "$drift" ]]; then item ok "$g" "主機層檔案" "服務範本與 rallydrs 指令與這個版本一致"
  else item warn "$g" "主機層檔案" "與這個版本不同：$drift" "sudo rallydrs host-setup（影響所有專案）"; fi

  g="檔案與權限"
  perm_item "$g" "app.env" "$P_ENV" "640|600" "root:$P_USER" "sudo chown root:$P_USER $P_ENV && sudo chmod 640 $P_ENV"
  perm_item "$g" "install.conf" "$P_CONF" "600" "root:root" "sudo chown root:root $P_CONF && sudo chmod 600 $P_CONF"
  perm_item "$g" "nginx 設定（含代理權杖）" "$P_NGINX" "600" "root:root" "sudo chown root:root $P_NGINX && sudo chmod 600 $P_NGINX"
  perm_item "$g" "資料夾" "$P_INST" "700" "$P_USER:$P_USER" "sudo chown -R $P_USER:$P_USER $P_INST && sudo chmod 700 $P_INST"
  perm_item "$g" "預設備份位置" "$P_BAK" "700" "$P_USER:$P_USER" "sudo chown -R $P_USER:$P_USER $P_BAK && sudo chmod 700 $P_BAK"
  if [[ -n "${PROFILE_DIR:-}" ]]; then
    local pfix="sudo chown -R root:$P_USER $PROFILE_DIR && sudo find $PROFILE_DIR -type d -exec chmod 750 {} + -o -type f -exec chmod 640 {} +"
    perm_item "$g" "文件格式設定檔" "$PROFILE_DIR" "750" "root:$P_USER" "$pfix"
    perm_item "$g" "profile.toml" "$PROFILE_DIR/profile.toml" "640" "root:$P_USER" "$pfix"
  fi
  if is_portal_p; then
    perm_item "$g" "設定資料夾" "$P_ETC" "750" "root:$P_USER" "sudo chown root:$P_USER $P_ETC && sudo chmod 750 $P_ETC"
    perm_item "$g" "進入票金鑰" "$PORTAL_KEYS" "750" "root:$P_USER" "sudo chown -R root:$P_USER $PORTAL_KEYS && sudo chmod 750 $PORTAL_KEYS"
    perm_item "$g" "專案登記資料" "$PORTAL_REG" "750" "root:$P_USER" "sudo rallydrs portal enroll --all"
  elif [[ -f "$P_PUB" || "$mode" == portal ]]; then
    perm_item "$g" "入口公鑰" "$P_PUB" "640" "root:$P_USER" "sudo rallydrs portal enroll --project $P"
  fi
  local wr
  wr="$(find "$P_CODE" -path "$P_VENV" -prune -o ! -type l \( -perm -o+w -o ! -user root \) -print -quit 2>/dev/null)"
  if [[ -z "$wr" ]]; then item ok "$g" "程式目錄" "$P_CODE（root 擁有，服務帳號不能修改）"
  else item fail "$g" "程式目錄" "$wr 不是 root 擁有或其他人可寫入" "sudo rallydrs $RP install"; fi
  if [[ "$(env_get "$P_ENV" SECRET_KEY | wc -c)" -gt 32 ]]; then item ok "$g" "SECRET_KEY" "已設定（這個專案專用）"
  else item fail "$g" "SECRET_KEY" "沒有設定或太短" "在 $P_ENV 設定 SECRET_KEY=\$(openssl rand -hex 32)，再執行 sudo rallydrs $RP restart"; fi

  g="資料庫"
  if ! psql_q "SELECT 1" >/dev/null 2>&1; then
    item fail "$g" "PostgreSQL" "沒有回應" "sudo systemctl restart postgresql；sudo journalctl -u postgresql -n 50"
  else
    local su coll pub
    su="$(psql_q "SELECT rolsuper FROM pg_roles WHERE rolname = '$P_DB'")"
    if [[ "$su" == f ]]; then item ok "$g" "角色" "$P_DB（不是超級使用者）"
    elif [[ "$su" == t ]]; then item fail "$g" "角色" "$P_DB 是超級使用者" "sudo -u postgres psql -c 'ALTER ROLE $P_DB NOSUPERUSER'"
    else item fail "$g" "角色" "$P_DB 不存在" "sudo rallydrs $RP install"; fi
    coll="$(psql_q "SELECT datcollate FROM pg_database WHERE datname = '$P_DB'")"
    if [[ "$coll" == C ]]; then item ok "$g" "資料庫" "$P_DB（C 定序）"
    elif [[ -z "$coll" ]]; then item fail "$g" "資料庫" "$P_DB 不存在" "sudo rallydrs $RP install"
    else item warn "$g" "資料庫" "$P_DB 定序是 $coll（應為 C，排序會與舊版不同）"; fi
    pub="$(psql_q "SELECT has_database_privilege('public', '$P_DB', 'CONNECT')" 2>/dev/null || echo ?)"
    if [[ "$pub" == f ]]; then item ok "$g" "連線權限" "只有 $P_DB 能連線（PUBLIC 已撤銷）"
    else item fail "$g" "連線權限" "其他帳號也能連線到 $P_DB" "sudo -u postgres psql -c 'REVOKE CONNECT ON DATABASE $P_DB FROM PUBLIC'"; fi
    local hba
    hba="${RALLYDRS_PG_HBA:-$(psql_q "SHOW hba_file")}"
    if grep -qE "^[[:space:]]*local[[:space:]]+${P_DB}[[:space:]]+${P_USER}[[:space:]]+peer" "$hba" 2>/dev/null; then item ok "$g" "pg_hba" "local $P_DB $P_USER peer"
    else item warn "$g" "pg_hba" "沒有專案專用的 peer 規則" "sudo rallydrs $RP install"; fi
  fi

  # 應用程式內部檢查（設定、資料庫結構版本、備份工具、PDF、背景工作）
  local json
  if json="$(FLASK_TIMEOUT=90 flask_p doctor-json 2>/dev/null | tail -n1)" && [[ "$json" == \[* ]]; then
    while IFS=$'\t' read -r st grp name detail fix; do
      item "$st" "$grp" "$name" "$detail" "$fix"
    done < <(printf '%s' "$json" | python3 -c '
import json, sys
for x in json.load(sys.stdin):
    print("\t".join(str(x[k]).replace("\t", " ").replace("\n", " ") for k in ("status", "group", "name", "detail", "fix")))')
  else
    item fail "應用程式" "啟動" "應用程式無法載入" "sudo rallydrs $RP flask doctor-json 查看錯誤"
    storage_item "$P_LIB"
  fi

  g="服務"
  local s units=("${P_UNITS[@]}")
  is_portal_p && units+=("$PORTAL_API_UNIT")
  if is_portal_p && [[ "$PORTAL_STOPPED" == 1 ]]; then
    item warn "$g" "平台入口" "已停止（rallydrs portal stop）：$DOMAIN 顯示替代頁，使用者無法進入專案" "sudo rallydrs portal start"
  fi
  for s in "${units[@]}" nginx postgresql; do
    local active errs restarts
    active="$(systemctl is-active "$s" 2>/dev/null || true)"
    errs="$(journalctl -u "$s" -p err --since '-1h' -q --no-pager 2>/dev/null | wc -l)"
    restarts="$(systemctl show -p NRestarts --value "$s" 2>/dev/null || echo 0)"
    [[ "$restarts" =~ ^[0-9]+$ ]] || restarts=0
    if [[ "$active" != active ]]; then item fail "$g" "$s" "${active:-unknown}" "sudo systemctl restart $s；sudo journalctl -u $s -n 50"
    elif (( errs > 0 || restarts > 3 )); then item warn "$g" "$s" "執行中；最近 1 小時錯誤 $errs 筆、重啟 $restarts 次" "sudo journalctl -u $s -p err --since -1h"
    else item ok "$g" "$s" "執行中"; fi
  done
  if [[ "$(systemctl is-enabled "$P_TARGET" 2>/dev/null)" == enabled ]]; then item ok "$g" "$P_TARGET" "開機自動啟動"
  else item warn "$g" "$P_TARGET" "開機不會自動啟動" "sudo systemctl enable $P_TARGET"; fi
  if is_portal_p; then
    for s in "rallydrs-ocr@$P.service" "rallydrs-ai@$P.service"; do
      if [[ "$(systemctl is-enabled "$s" 2>/dev/null)" == masked ]]; then item ok "$g" "$s" "已遮蔽（入口沒有 OCR、AI）"
      else item warn "$g" "$s" "沒有遮蔽" "sudo systemctl mask --now $s"; fi
    done
    if [[ "$(systemctl is-active "$PORTAL_TLS_PATH" 2>/dev/null)" == active ]]; then item ok "$g" "憑證觸發器" "$PORTAL_TLS_PATH 等待中"
    else item warn "$g" "憑證觸發器" "未啟用：入口後台上傳的 HTTPS 憑證不會套用" "sudo systemctl enable --now $PORTAL_TLS_PATH"; fi
  fi
  if [[ "$(systemctl is-active "rallydrs-upgrade@$P.path" 2>/dev/null)" == active ]]; then item ok "$g" "網頁升級觸發器" "rallydrs-upgrade@$P.path 等待中"
  else item warn "$g" "網頁升級觸發器" "未啟用：系統設定頁的「升級」按鈕不會動作" "sudo systemctl enable --now rallydrs-upgrade@$P.path"; fi

  g="網路"
  local body code hdr probs
  probs="$(instance_domain_problems "$P")"
  if [[ -z "$probs" ]]; then item ok "$g" "網址" "https://$P_HOSTNAME（網域 $DOMAIN，$HOST_CONF）"
  else item fail "$g" "網址" "與網域 $DOMAIN 不一致：${probs//$'\n'/；}" \
    "sudo rallydrs $RP install（依 $HOST_CONF 重新產生 app.env）$(is_portal_p || ! portal_installed || echo "；sudo rallydrs portal enroll --project $P")"; fi
  body="$(healthz_get "$PORT" "$P_ENV")"
  if [[ -n "$body" ]] && healthz_ok "$body"; then item ok "$g" "網頁服務" "127.0.0.1:$PORT 回應正常"
  else item fail "$g" "網頁服務" "127.0.0.1:$PORT 沒有正常回應" "sudo journalctl -u rallydrs-web@$P -n 50"; fi
  if nginx_test >/dev/null 2>&1; then item ok "$g" "nginx 設定" "語法正確"; else item fail "$g" "nginx 設定" "語法錯誤" "sudo nginx -t"; fi
  # X-Rallydrs-Doctor：本機的檢查請求，直接訪問的閘門照常轉走但不記「疑似異常連線」（只有來源是本機時才算數）
  local via=(--resolve "$P_HOSTNAME:443:127.0.0.1" --resolve "$P_HOSTNAME:80:127.0.0.1" -H "X-Rallydrs-Doctor: 1")
  body="$(curl --noproxy "*" -sk -m 10 "${via[@]}" "https://$P_HOSTNAME/healthz" 2>/dev/null || true)"
  if [[ -n "$body" ]] && healthz_ok "$body"; then item ok "$g" "經由 nginx" "https://$P_HOSTNAME/healthz 正常"
  else item fail "$g" "經由 nginx" "https://$P_HOSTNAME/healthz 沒有正常回應" "sudo nginx -t；確認 $P_NGINX 的 proxy_pass 是 127.0.0.1:$PORT"; fi
  if [[ "$mode" == portal ]]; then
    # 入口登入：沒有登入的直接訪問一律 303 到入口 /go/<專案>（state 在本專案的 session）；
    # /portal/enter 沒有入口簽發的票或通行證 → 同樣轉到入口；靜態檔沒有本專案 cookie 也轉走
    local loc
    loc="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code} %{redirect_url}' "${via[@]}" "https://$P_HOSTNAME/reports" 2>/dev/null || echo 000)"
    if [[ "$loc" == "303 https://$DOMAIN/go/$P?n="* ]]; then item ok "$g" "直接訪問" "https://$P_HOSTNAME/reports 轉到入口（HTTP 303）"
    else item fail "$g" "直接訪問" "https://$P_HOSTNAME/reports 應 303 轉到 https://$DOMAIN/go/$P?n=…，實際 HTTP ${loc}" "sudo rallydrs $RP restart；確認 app.env 的 AUTH_MODE=portal 與 DR_PORTAL_URL"; fi
    loc="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code} %{redirect_url}' "${via[@]}" "https://$P_HOSTNAME/portal/enter" 2>/dev/null || echo 000)"
    if [[ "$loc" == "303 https://$DOMAIN/"* ]]; then item ok "$g" "入口進入點" "/portal/enter 沒有進入票時轉到入口（HTTP 303）"
    else item fail "$g" "入口進入點" "/portal/enter（GET）回應 HTTP $loc，應 303 轉到 https://$DOMAIN/" "sudo nginx -t；sudo rallydrs $RP upgrade"; fi
    code="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code}' "${via[@]}" "https://$P_HOSTNAME/static/style.css" 2>/dev/null || echo 000)"
    if [[ "$code" == 303 ]]; then item ok "$g" "靜態檔" "沒有本專案 cookie 時轉到入口（HTTP 303）"
    else item fail "$g" "靜態檔" "/static/style.css（沒有 cookie）回應 HTTP $code，應為 303" "sudo rallydrs $RP upgrade（重新產生 nginx 設定：靜態檔改由網頁服務回應）"; fi
  else
    code="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code}' "${via[@]}" "https://$P_HOSTNAME/login" 2>/dev/null || echo 000)"
    if [[ "$code" == 200 ]]; then item ok "$g" "登入頁" "https://$P_HOSTNAME/login（HTTP $code）"
    else item fail "$g" "登入頁" "https://$P_HOSTNAME/login 回應 HTTP $code" "sudo nginx -t；sudo systemctl status nginx rallydrs-web@$P"; fi
  fi
  code="$(curl --noproxy "*" -s -m 10 -o /dev/null -w '%{http_code}' "${via[@]}" "http://$P_HOSTNAME/login" 2>/dev/null || echo 000)"
  item "$([[ "$code" == 301 ]] && echo ok || echo warn)" "$g" "HTTP 轉 HTTPS" "HTTP $code" "sudo rallydrs host-setup"
  if [[ -f "$TLS_CERT" ]]; then
    local end days covers
    end="$(openssl x509 -enddate -noout -in "$TLS_CERT" | cut -d= -f2)"
    days=$(( ( $(date -d "$end" +%s) - $(date +%s) ) / 86400 ))
    cert_covers "$TLS_CERT" "$P_HOSTNAME" && covers="" || covers="，不包含 $P_HOSTNAME"
    if [[ -n "$covers" ]]; then item fail "$g" "憑證" "$TLS_CERT$covers" "sudo rallydrs host-tls --cert <涵蓋 *.$DOMAIN 的憑證> --key <私鑰>"
    else item "$( ((days > 30)) && echo ok || { ((days > 0)) && echo warn || echo fail; })" "$g" "憑證" \
      "$( [[ "$TLS" == self-signed ]] && echo "自簽，" )剩 $days 天到期（主機層，所有專案共用）" "sudo rallydrs host-tls --cert <檔案> --key <檔案>"; fi
  else item fail "$g" "憑證" "沒有主機憑證" "sudo rallydrs host-setup"; fi
  hdr="$(curl --noproxy "*" -skI -m 10 "${via[@]}" "https://$P_HOSTNAME/login" 2>/dev/null | tr -d '\r')"
  if grep -qi '^x-content-type-options: nosniff' <<<"$hdr" && grep -qi '^x-frame-options' <<<"$hdr"; then item ok "$g" "安全標頭" "nosniff、X-Frame-Options"
  else item warn "$g" "安全標頭" "缺少" "sudo rallydrs $RP install"; fi
  if [[ "$TLS" == custom ]]; then
    if grep -qi '^strict-transport-security' <<<"$hdr"; then item ok "$g" "HSTS" "已送出（公司 CA 憑證）"
    else item warn "$g" "HSTS" "使用公司 CA 憑證但沒有送出 HSTS" "sudo rallydrs host-setup"; fi
  fi
  is_portal_p || doctor_legacy_item "$g"
  doctor_instance_ip

  summary_doctor
}

doctor_legacy_item() {  # doctor_legacy_item <分組>：專案的舊網址（LEGACY_HOSTS 301）與 --no-legacy-host 是否一致
  if [[ "${NO_LEGACY_HOST:-}" == 1 && -n "$LEGACY_HOSTS" ]]; then
    item fail "$1" "舊網址" "設定為不保留舊網址（NO_LEGACY_HOST=1），但 $P_CONF 仍有 LEGACY_HOSTS=$LEGACY_HOSTS：這些名稱仍轉到 https://$P_HOSTNAME/，也在自簽憑證上" \
      "不再使用：sudo rallydrs migrate-legacy --project $P --no-legacy-host；要保留：sudo rallydrs migrate-legacy --project $P --legacy-host"
  elif [[ -n "$LEGACY_HOSTS" ]]; then
    item ok "$1" "舊網址" "${LEGACY_HOSTS//,/、} 轉到 https://$P_HOSTNAME/（301）" "不再使用時：sudo rallydrs migrate-legacy --project $P --no-legacy-host"
  elif [[ "${NO_LEGACY_HOST:-}" == 1 ]]; then
    item ok "$1" "舊網址" "不保留（--no-legacy-host）"
  fi
}

doctor_instance_ip() {  # 執行個體的 IP 備援站台：cookie 只轉送本站自己的、直接訪問轉到 IP 的入口
  local g="IP 備援入口" u port body names loc code
  ip_on || return 0
  u="$(ip_url_of "$P")"
  if [[ -z "$u" ]]; then item fail "$g" "網址" "沒有 IP 備援連接埠" "sudo rallydrs ip-access on"; return 0; fi
  port="${u##*:}"; [[ "$port" =~ ^[0-9]+$ ]] || port=443
  local via=(--connect-to "$IP_ADDR:$port:127.0.0.1:$port" -H "X-Rallydrs-Doctor: 1")
  # 其他專案與入口的 cookie（同一個 IP 的其他連接埠）不能送到這個應用程式
  body="$(curl --noproxy "*" -sk -m 10 "${via[@]}" -b "__Host-rallydrs_zzdoctor=1; __Host-rallydrs_${P}x=1; __Host-rallydrs_${P}_seen=1; rallydrs_${P}=1" "$u/healthz" 2>/dev/null || true)"
  if [[ -n "$body" ]] && healthz_ok "$body"; then
    names="$(python3 -c 'import json, sys; d = json.loads(sys.argv[1]); print(" ".join(d.get("cookies") or []) if "cookies" in d else "?")' "$body" 2>/dev/null || echo "?")"
    if [[ "$names" == "?" ]]; then item ok "$g" "網址" "$u/（healthz 正常）"
    elif [[ "$names" == "__Host-rallydrs_${P}_seen" ]]; then item ok "$g" "cookie 隔離" "$u/ 只轉送本站自己的 cookie（其他專案、入口與非 __Host- 的同名 cookie 都不轉送）"
    else item danger "$g" "cookie 隔離" "$u/ 轉送了 ${names:-（沒有）}（應只有 __Host-rallydrs_${P}_seen）" "sudo rallydrs ip-access on（重新產生 nginx 設定）"; fi
  else item fail "$g" "網址" "$u/healthz 沒有正常回應" "sudo rallydrs ip-access on；sudo nginx -t"; fi
  if is_portal_p; then
    code="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code}' "${via[@]}" "$u/admin" 2>/dev/null || echo 000)"
    if [[ "$code" == 200 ]]; then item ok "$g" "後台登入頁" "$u/admin（HTTP 200）"
    else item fail "$g" "後台登入頁" "$u/admin 回應 HTTP $code" "sudo rallydrs portal restart"; fi
  elif [[ "$(auth_mode_of "$P")" == portal ]]; then
    loc="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code} %{redirect_url}' "${via[@]}" "$u/reports" 2>/dev/null || echo 000)"
    if [[ "$loc" == "303 https://$IP_ADDR/go/$P?n="* ]]; then item ok "$g" "直接訪問" "$u/reports 轉到 https://$IP_ADDR/go/$P（HTTP 303）"
    else item fail "$g" "直接訪問" "$u/reports 應 303 轉到 https://$IP_ADDR/go/$P?n=…，實際 ${loc}" "sudo rallydrs ip-access on；sudo rallydrs --project $P restart"; fi
  fi
  code="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code}' "${via[@]}" -H "Host: zz-doctor.invalid" "$u/login" 2>/dev/null || true)"
  if [[ "$code" == 000 || -z "$code" ]]; then item ok "$g" "其他主機名稱" "不回應"
  else item fail "$g" "其他主機名稱" "Host: zz-doctor.invalid 回應 HTTP $code（應直接斷線）" "sudo rallydrs ip-access on"; fi
}

doctor_unknown_hosts() {  # 未知子網域：轉到入口（HTTPS 與 HTTP）、連線紀錄的權限
  local g="主機：未知子網域" h="zz-doctor.$DOMAIN" loc grp=root want perm own
  local via=(--resolve "$h:443:127.0.0.1" --resolve "$h:80:127.0.0.1" -H "X-Rallydrs-Doctor: 1")
  loc="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code} %{redirect_url}' "${via[@]}" "https://$h/x" 2>/dev/null || echo 000)"
  [[ "$loc" == "303 https://$DOMAIN/login" ]] && item ok "$g" "HTTPS" "https://$h/x 轉到 https://$DOMAIN/login" \
    || item fail "$g" "HTTPS" "https://$h/x 回應 $loc（應 303 轉到 https://$DOMAIN/login）" "sudo rallydrs host-setup"
  loc="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code} %{redirect_url}' "${via[@]}" "https://$h/admin/x" 2>/dev/null || echo 000)"
  [[ "$loc" == "303 https://$DOMAIN/admin" ]] && item ok "$g" "HTTPS /admin" "https://$h/admin/x 轉到 https://$DOMAIN/admin" \
    || item fail "$g" "HTTPS /admin" "https://$h/admin/x 回應 $loc（應 303 轉到 https://$DOMAIN/admin）" "sudo rallydrs host-setup"
  loc="$(curl --noproxy "*" -s -m 10 -o /dev/null -w '%{http_code} %{redirect_url}' "${via[@]}" "http://$h/" 2>/dev/null || echo 000)"
  [[ "$loc" == "303 https://$DOMAIN/login" ]] && item ok "$g" "HTTP" "http://$h/ 轉到 https://$DOMAIN/login" \
    || item fail "$g" "HTTP" "http://$h/ 回應 $loc（應 303 轉到 https://$DOMAIN/login）" "sudo rallydrs host-setup"
  getent group "rallydrs_$PORTAL_CODE" >/dev/null 2>&1 && grp="rallydrs_$PORTAL_CODE"
  perm_item "$g" "紀錄資料夾" "$LOG_DIR" "751" "root:$grp" "sudo rallydrs host-setup"
  if [[ -f "$UNKNOWN_LOG" ]]; then
    # 輪替後由 logrotate（create 0640 www-data <群組>）或 nginx 重新開檔：擁有者可以是 root 或 www-data，群組必須是入口
    perm="$(stat -c %a "$UNKNOWN_LOG")"; own="$(stat -c %U:%G "$UNKNOWN_LOG")"
    want="root:$grp|www-data:$grp"
    if [[ "$perm" == 640 && "|$want|" == *"|$own|"* ]]; then item ok "$g" "紀錄檔" "$perm $own"
    else item fail "$g" "紀錄檔" "$UNKNOWN_LOG 權限 $perm $own（應為 640，群組 $grp）" "sudo rallydrs host-setup"; fi
  else item warn "$g" "紀錄檔" "$UNKNOWN_LOG 不存在" "sudo rallydrs host-setup"; fi
  if [[ ! -f "$LOGROTATE_FILE" ]]; then
    item warn "$g" "輪替" "$LOGROTATE_FILE 不存在（紀錄檔會一直變大）" "sudo rallydrs host-setup"
  elif ! command -v logrotate >/dev/null 2>&1; then
    item warn "$g" "輪替" "沒有安裝 logrotate（$LOGROTATE_FILE 不會執行，紀錄檔會一直變大）" "sudo apt-get install -y logrotate"
  else item ok "$g" "輪替" "$LOGROTATE_FILE"; fi
}

doctor_ip() {  # IP 備援入口（DNS 無法使用時）：設定、憑證、連線、防火牆
  local g="主機：IP 備援入口" loc code now probs p port
  if [[ "${IP_ACCESS:-}" == 0 ]]; then
    item event "$g" "狀態" "已關閉（DNS 無法使用時只能用網域連線）" "sudo rallydrs ip-access on"
    return 0
  fi
  if [[ -z "${IP_ACCESS:-}" ]]; then
    item warn "$g" "狀態" "尚未設定：DNS 無法使用時沒有備援入口" "sudo rallydrs ip-access on（或 sudo rallydrs host-setup；指定 IP：--ip <這台主機的 IPv4>）"
    return 0
  fi
  if [[ -z "${IP_ADDR:-}" ]]; then
    item fail "$g" "狀態" "已開啟但沒有 IP（偵測不到預設路由的來源位址）" "sudo rallydrs ip-access on --ip <這台主機的 IPv4>"
    return 0
  fi
  item ok "$g" "狀態" "開啟：入口 https://$IP_ADDR/（$( [[ "$IP_ADDR_SET" == manual ]] && echo "--ip 指定" || echo 自動偵測)；$HOST_CONF）"
  if grep -qxF "$IP_ADDR" <<<"$(local_addrs)"; then item ok "$g" "位址" "$IP_ADDR 是這台主機的位址"
  else item warn "$g" "位址" "$IP_ADDR 不是這台主機的位址（經過 NAT 時可以忽略）" "IP 變更後：sudo rallydrs ip-access on --ip auto（自動偵測）或 sudo rallydrs ip-access on --ip <IPv4>"; fi
  if [[ "$IP_ADDR_SET" != manual ]]; then
    now="$(detect_ip)"
    [[ -z "$now" || "$now" == "$IP_ADDR" ]] || item warn "$g" "位址變更" "這台主機目前的 IP 是 $now，IP 備援入口還是 $IP_ADDR" "sudo rallydrs ip-access on（改用 $now；使用者的書籤要改）"
  fi
  for p in $(projects); do
    port="$(conf_value "$ETC_BASE/$p/install.conf" IP_PORT)"
    if [[ "$port" =~ ^[0-9]+$ ]]; then item ok "$g" "專案 $p" "https://$IP_ADDR:$port/"
    else item fail "$g" "專案 $p" "沒有 IP 備援連接埠" "sudo rallydrs ip-access on"; fi
  done
  for p in $(instances); do
    probs="$(instance_ip_problems "$p")"
    [[ -z "$probs" ]] || item fail "$g" "網址一致：$p" "${probs//$'\n'/；}" "sudo rallydrs ip-access on（重新寫入 app.env 與入口登記資料）"
  done
  if [[ -f "$TLS_IP_CERT" ]]; then
    local days
    days="$(cert_days "$TLS_IP_CERT")"
    if ! cert_covers_name "$TLS_IP_CERT" "$IP_ADDR"; then
      item fail "$g" "憑證" "$TLS_IP_CERT 不包含 IP $IP_ADDR" "sudo rallydrs ip-access on（重新產生）"
    elif (( days > IP_CERT_RENEW_DAYS )); then
      item ok "$g" "憑證" "自簽（IP:$IP_ADDR），剩 $days 天到期；與網域的憑證分開（$TLS_IP_CERT）"
    else
      item "$( ((days > 0)) && echo warn || echo fail)" "$g" "憑證" "自簽（IP:$IP_ADDR），剩 $days 天到期" "sudo rallydrs ip-access on（剩 $IP_CERT_RENEW_DAYS 天以內時重新產生；瀏覽器會再警告一次）"
    fi
  else item fail "$g" "憑證" "沒有 IP 備援入口的憑證" "sudo rallydrs ip-access on"; fi
  local via=(--connect-to "$IP_ADDR:443:127.0.0.1:443" --connect-to "$IP_ADDR:80:127.0.0.1:80" -H "X-Rallydrs-Doctor: 1")
  code="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code}' "${via[@]}" "https://$IP_ADDR/login" 2>/dev/null || true)"
  if [[ "$code" == 200 ]]; then item ok "$g" "入口" "https://$IP_ADDR/login（HTTP 200）"
  else item fail "$g" "入口" "https://$IP_ADDR/login 回應 HTTP ${code:-000}" "sudo rallydrs ip-access on；sudo nginx -t"; fi
  loc="$(curl --noproxy "*" -s -m 10 -o /dev/null -w '%{http_code} %{redirect_url}' "${via[@]}" "http://$IP_ADDR/login" 2>/dev/null || true)"
  if [[ "$loc" == "301 https://$IP_ADDR/login" ]]; then item ok "$g" "HTTP 轉 HTTPS" "http://$IP_ADDR/ → https://$IP_ADDR/"
  else item warn "$g" "HTTP 轉 HTTPS" "http://$IP_ADDR/login 回應 ${loc:-000}" "sudo rallydrs ip-access on"; fi
  # 其他名稱指到這個 IP：不回應（nginx 444 直接斷線，curl 讀不到回應）
  code="$(curl --noproxy "*" -sk -m 10 -o /dev/null -w '%{http_code}' "${via[@]}" -H "Host: zz-doctor.invalid" "https://$IP_ADDR/login" 2>/dev/null || true)"
  if [[ "$code" == 000 || -z "$code" ]]; then item ok "$g" "其他主機名稱" "不回應（只接受 https://$IP_ADDR/）"
  else item fail "$g" "其他主機名稱" "Host: zz-doctor.invalid 回應 HTTP $code（應直接斷線）" "sudo rallydrs ip-access on"; fi
  fw_check
  if [[ -n "$FW_CLOSED" ]]; then
    item warn "$g" "防火牆" "$FW_KIND 啟用中，可能沒有開放 $FW_CLOSED（rallydrs 不會變更防火牆）" "$(fw_fix_cmd)"
  elif [[ -n "$FW_KIND" ]]; then item ok "$g" "防火牆" "$FW_KIND 已開放 $(ip_ports)"
  else item ok "$g" "防火牆" "沒有啟用 ufw 或 nftables 的預設拒絕規則"; fi
}

doctor_host() {  # 主機層與平台入口（rallydrs doctor 不指定專案時，最先檢查）
  N_OK=0; N_EVENT=0; N_WARN=0; N_FAIL=0; LAST_GROUP=""; ABNORMAL=()
  echo "${B}Rally_DailyReportSys 健檢：主機與平台入口${N}  $(date '+%Y-%m-%d %H:%M:%S')  $(hostname)"
  local g p n f kid list bad=() out
  g="主機"
  if getent group "$PORTAL_CLIENT_GROUP" >/dev/null; then
    out="$(getent group "$PORTAL_CLIENT_GROUP" | cut -d: -f4)"
    if [[ -z "$out" ]]; then item ok "$g" "入口用戶端群組" "$PORTAL_CLIENT_GROUP（沒有成員；專案服務在 unit 中取得）"
    else item danger "$g" "入口用戶端群組" "$PORTAL_CLIENT_GROUP 有成員 $out（任何成員都能連到入口內部 API）" "sudo gpasswd -d <帳號> $PORTAL_CLIENT_GROUP"; fi
  else item fail "$g" "入口用戶端群組" "$PORTAL_CLIENT_GROUP 不存在（專案的網頁與維護服務無法啟動）" "sudo rallydrs host-setup"; fi
  # 只數 HTTPS（listen 443）的 server：$DOMAIN 的 HTTP 轉 HTTPS 在主機層設定
  n="$(cat "$NGINX_DIR"/sites-enabled/* 2>/dev/null | awk -v d="$DOMAIN" '
    /^[[:space:]]*server[[:space:]]*\{/ { tls = 0 }
    /^[[:space:]]*listen[[:space:]].*443/ { tls = 1 }
    $1 == "server_name" && $2 == d ";" && NF == 2 && tls { n++ }
    END { print n + 0 }')"
  if [[ "$n" == 1 ]]; then item ok "$g" "nginx：$DOMAIN" "只有一個 HTTPS 站台"
  else item fail "$g" "nginx：$DOMAIN" "HTTPS 站台 $n 個（應為 1：平台入口或靜態入口頁）" "sudo rallydrs host-setup"; fi
  item ok "$g" "網域" "$DOMAIN（入口 https://$DOMAIN/，專案 https://<專案>.$DOMAIN/；$HOST_CONF）"
  if [[ -f "$TLS_CERT" ]]; then
    # 自簽憑證由 host-setup 重新產生（涵蓋目前的網域）；公司 CA 憑證要換一張涵蓋這個網域的
    local tfix="sudo rallydrs host-tls --cert <涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證> --key <私鑰>"
    [[ "$TLS" == custom ]] || tfix="sudo rallydrs host-setup（自簽憑證不包含目前的網域時重新產生）"
    bad=()
    cert_covers "$TLS_CERT" "$DOMAIN" || bad+=("$DOMAIN")
    for p in $(projects); do cert_covers "$TLS_CERT" "$p.$DOMAIN" || bad+=("$p.$DOMAIN"); done
    if ((${#bad[@]} == 0)); then item ok "$g" "憑證涵蓋" "$DOMAIN 與所有專案網址"
    else item fail "$g" "憑證涵蓋" "$( [[ "$TLS" == custom ]] && echo 公司 CA || echo 自簽)憑證不包含 ${bad[*]}（網域是 $DOMAIN）" "$tfix"; fi
    if cert_covers "$TLS_CERT" "$WILDCARD_PROBE.$DOMAIN"; then item ok "$g" "憑證涵蓋未知子網域" "*.$DOMAIN"
    else item "$( [[ "$TLS" == custom ]] && echo warn || echo fail)" "$g" "憑證涵蓋未知子網域" "不涵蓋 *.$DOMAIN：打錯的專案網址會出現憑證錯誤，無法轉到入口與記錄" "$tfix"; fi
  else item fail "$g" "憑證" "沒有主機憑證" "sudo rallydrs host-setup"; fi
  # 每個執行個體的網址（app.env、入口登記資料）都要在 $DOMAIN 之下：不一致時入口無法簽發專案接受的進入票
  local probs
  for p in $(instances); do
    probs="$(instance_domain_problems "$p")"
    if [[ -z "$probs" ]]; then
      item ok "$g" "網址一致：$p" "$( [[ "$p" == "$PORTAL_CODE" ]] && echo "https://$DOMAIN" || echo "https://$p.$DOMAIN")"
    elif [[ "$p" == "$PORTAL_CODE" ]]; then
      item fail "$g" "網址一致：$p" "${probs//$'\n'/；}" "sudo rallydrs portal install（依 $HOST_CONF 重新產生 app.env）"
    else
      item fail "$g" "網址一致：$p" "${probs//$'\n'/；}" \
        "sudo rallydrs --project $p install（依 $HOST_CONF 重新產生 app.env）$(portal_installed && echo "；sudo rallydrs portal enroll --project $p")"
    fi
  done
  doctor_unknown_hosts
  doctor_ip
  if ! portal_installed; then
    item event "平台入口" "安裝" "尚未安裝（各專案使用自己的登入）" "sudo rallydrs portal install --platform-group \"<平台管理員 AD 群組 DN>\""
    summary_doctor
    return
  fi

  g="平台入口：服務"
  local u st en
  for u in "rallydrs-web@$PORTAL_CODE" "rallydrs-maint@$PORTAL_CODE" "$PORTAL_API_UNIT"; do
    st="$(systemctl is-active "$u" 2>/dev/null || true)"
    n="$(systemctl show -p NRestarts --value "$u" 2>/dev/null || echo 0)"; [[ "$n" =~ ^[0-9]+$ ]] || n=0
    if [[ "$st" != active ]]; then
      if portal_running; then item fail "$g" "$u" "${st:-unknown}" "sudo systemctl restart $u；sudo journalctl -u $u -n 50"
      else item warn "$g" "$u" "已停止（rallydrs portal stop）" "sudo rallydrs portal start"; fi
    elif (( n > 3 )); then item warn "$g" "$u" "執行中；重啟 $n 次" "sudo journalctl -u $u -p err --since -1h"
    else item ok "$g" "$u" "執行中"; fi
  done
  en="$(systemctl is-enabled "$PORTAL_API_UNIT" 2>/dev/null || true)"
  [[ "$en" == enabled ]] && item ok "$g" "開機自動啟動" "$PORTAL_API_UNIT" \
    || item warn "$g" "開機自動啟動" "$PORTAL_API_UNIT：${en:-未知}" "sudo systemctl enable $PORTAL_API_UNIT"
  for u in "rallydrs-ocr@$PORTAL_CODE.service" "rallydrs-ai@$PORTAL_CODE.service"; do
    [[ "$(systemctl is-enabled "$u" 2>/dev/null)" == masked ]] && item ok "$g" "$u" "已遮蔽" \
      || item warn "$g" "$u" "沒有遮蔽" "sudo systemctl mask --now $u"
  done

  g="平台入口：權限"
  perm_item "$g" "設定資料夾" "$PORTAL_ETC" "750" "root:rallydrs_portal" "sudo chown root:rallydrs_portal $PORTAL_ETC && sudo chmod 750 $PORTAL_ETC"
  perm_item "$g" "app.env" "$PORTAL_ETC/app.env" "640|600" "root:rallydrs_portal" "sudo chown root:rallydrs_portal $PORTAL_ETC/app.env && sudo chmod 640 $PORTAL_ETC/app.env"
  perm_item "$g" "install.conf" "$PORTAL_ETC/install.conf" "600" "root:root" "sudo chmod 600 $PORTAL_ETC/install.conf"
  perm_item "$g" "進入票金鑰" "$PORTAL_KEYS" "750" "root:rallydrs_portal" "sudo chown -R root:rallydrs_portal $PORTAL_KEYS && sudo chmod 750 $PORTAL_KEYS"
  perm_item "$g" "專案登記資料" "$PORTAL_REG" "750" "root:rallydrs_portal" "sudo rallydrs portal enroll --all"
  perm_item "$g" "socket 資料夾" "$PORTAL_SOCK_DIR" "750" "rallydrs_portal:$PORTAL_CLIENT_GROUP" "sudo rallydrs host-setup（或 sudo systemd-tmpfiles --create $TMPFILES）"
  perm_item "$g" "nginx 設定（含代理權杖）" "$PORTAL_NGINX" "600" "root:root" "sudo rallydrs portal install"
  bad=()
  while IFS= read -r -d '' f; do
    [[ "$(stat -c '%a %U:%G' "$f")" == "640 root:rallydrs_portal" ]] || bad+=("$f")
  done < <(find "$PORTAL_KEYS" -mindepth 2 -maxdepth 2 -type f -print0 2>/dev/null)
  ((${#bad[@]} == 0)) && item ok "$g" "金鑰檔" "0640 root:rallydrs_portal" \
    || item fail "$g" "金鑰檔" "${bad[*]} 權限不正確" "sudo chown root:rallydrs_portal <檔案> && sudo chmod 640 <檔案>"

  g="平台入口：隔離"
  out="$(id -nG rallydrs_portal 2>/dev/null | tr ' ' '\n' | grep -E '^rallydrs_' | grep -vx rallydrs_portal | paste -sd ' ' || true)"
  [[ -z "$out" ]] && item ok "$g" "入口帳號的群組" "不在任何專案的群組" \
    || item danger "$g" "入口帳號的群組" "rallydrs_portal 在 $out（可讀專案的檔案）" "sudo gpasswd -d rallydrs_portal <群組>"
  bad=()
  for p in $(projects); do
    id -nG "rallydrs_$p" 2>/dev/null | tr ' ' '\n' | grep -qxE "rallydrs_portal|$PORTAL_CLIENT_GROUP" && bad+=("rallydrs_$p")
  done
  ((${#bad[@]} == 0)) && item ok "$g" "專案帳號的群組" "沒有專案帳號在入口的群組（/etc/group）" \
    || item danger "$g" "專案帳號的群組" "${bad[*]} 在 rallydrs_portal 或 $PORTAL_CLIENT_GROUP 群組" "sudo gpasswd -d <帳號> <群組>"
  if psql_q "SELECT 1" >/dev/null 2>&1; then
    bad=()
    [[ "$(psql_q "SELECT rolsuper FROM pg_roles WHERE rolname = 'rallydrs_portal'")" == f ]] || bad+=("rallydrs_portal 是超級使用者或不存在")
    for p in $(projects); do
      [[ "$(psql_q "SELECT has_database_privilege('rallydrs_portal', 'rallydrs_$p', 'CONNECT')" 2>/dev/null)" == t ]] && bad+=("rallydrs_portal → rallydrs_$p")
      [[ "$(psql_q "SELECT has_database_privilege('rallydrs_$p', 'rallydrs_portal', 'CONNECT')" 2>/dev/null)" == t ]] && bad+=("rallydrs_$p → rallydrs_portal")
    done
    ((${#bad[@]} == 0)) && item ok "$g" "資料庫權限" "入口與專案互相不能連線" \
      || item danger "$g" "資料庫權限" "${bad[*]}" "sudo rallydrs portal install；sudo rallydrs --project <專案> install（重新撤銷 PUBLIC 的連線權限）"
  else item fail "$g" "資料庫權限" "PostgreSQL 沒有回應" "sudo systemctl restart postgresql"; fi

  g="平台入口：金鑰與登記"
  list="$(projects)"
  for p in $list; do
    kid="$(active_kid "$p")"
    if [[ -z "$kid" ]]; then item fail "$g" "$p 金鑰" "沒有入口金鑰（使用者無法從入口進入）" "sudo rallydrs portal enroll --project $p"; continue; fi
    if pub_kids "$p" | grep -qxF "$kid"; then item ok "$g" "$p 金鑰" "kid $kid（portal.pub $(pub_kids "$p" | wc -l) 把）"
    else item fail "$g" "$p 金鑰" "portal.pub 沒有入口目前使用的公鑰 $kid" "sudo rallydrs portal enroll --project $p"; fi
    out="$(find "$ETC_BASE/$p" -xdev -type f -size -1024k -exec grep -l -- 'PRIVATE KEY-----' {} + 2>/dev/null | head -n3 | paste -sd ' ' || true)"
    [[ -z "$out" ]] || item danger "$g" "$p 私鑰" "專案的設定資料夾有私鑰檔：$out（專案不應持有任何私鑰）" "確認來源後刪除，並執行 sudo rallydrs portal rotate-key --project $p"
    f="$PORTAL_REG/$p.json"
    if [[ ! -f "$f" ]]; then item fail "$g" "$p 登記" "沒有登記資料（入口看不到這個專案）" "sudo rallydrs portal enroll --project $p"; continue; fi
    out="$(python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); print(d.get("auth_mode", ""))' "$f" 2>/dev/null || echo ?)"
    if [[ "$out" != "$(auth_mode_of "$p")" ]]; then
      item warn "$g" "$p 登記" "登記的登入方式 $out 與專案 $(auth_mode_of "$p") 不同" "sudo rallydrs portal enroll --project $p"
    else item ok "$g" "$p 登記" "登入方式 $out、進入票版本 $(json_protocols < "$f")"; fi
  done
  for f in "$PORTAL_REG"/*.json; do
    [[ -f "$f" ]] || continue
    p="$(basename "$f" .json)"
    grep -qxF "$p" <<<"$list" || item warn "$g" "$p 登記" "專案 $p 不在這台主機，登記資料還在" "sudo rm $f"
  done

  g="平台入口：連線"
  local mine other
  mine="$(code_protocols rallydrs_portal "$OPT_BASE/$PORTAL_CODE" "$OPT_BASE/$PORTAL_CODE/.venv")"
  for p in $list; do
    [[ "$(auth_mode_of "$p")" == portal ]] || continue
    other="$(portal_api_as "rallydrs_$p" /v1/hello | json_protocols portal-api)"
    if [[ -z "$other" ]]; then item fail "$g" "$p 內部 API" "rallydrs_$p 連不到 $PORTAL_SOCK" "sudo systemctl status $PORTAL_API_UNIT；sudo rallydrs --project $p restart"
    elif ! common_protocol "$other" "$(json_protocols < "$PORTAL_REG/$p.json" 2>/dev/null)"; then
      item fail "$g" "$p 進入票版本" "入口 $other／專案 $(json_protocols < "$PORTAL_REG/$p.json" 2>/dev/null) 沒有共同的版本" "先升級較舊的一方（sudo rallydrs portal upgrade 或 sudo rallydrs --project $p upgrade）"
    else item ok "$g" "$p 內部 API" "可連線（入口進入票版本 ${mine:-$other}）"; fi
  done
  if [[ -S "$PORTAL_SOCK" ]] && portal_api_as nobody /v1/hello >/dev/null; then
    item danger "$g" "其他帳號" "nobody 可以連到 $PORTAL_SOCK" "sudo systemd-tmpfiles --create $TMPFILES（資料夾 0750 rallydrs_portal:$PORTAL_CLIENT_GROUP）"
  else item ok "$g" "其他帳號" "nobody 不能連到內部 API"; fi
  out="$(cmd_audit_reconcile --days 7 2>&1)" && item ok "$g" "進入紀錄比對" "$(tail -n1 <<<"$out")" \
    || item danger "$g" "進入紀錄比對" "$(grep -F '[危險]' <<<"$out" | sed 's/\x1b\[[0-9;]*m//g' | head -n1 | sed 's/^\[危險\] *//')；$(tail -n1 <<<"$out")" \
       "sudo rallydrs audit-reconcile --days 7；確認後 sudo rallydrs portal rotate-key --all"
  summary_doctor
}

summary_doctor() {
  echo
  echo "${B}結果${N}：${G}正常 $N_OK${N}、事件 $N_EVENT、${Y}注意 $N_WARN${N}、${R}告警 / 危險 / 失敗 $N_FAIL${N}"
  if (( ${#ABNORMAL[@]} )); then
    echo "${B}不是正常的項目${N}："
    printf '  %s\n' "${ABNORMAL[@]}"
  fi
  if (( N_FAIL > 0 )); then echo "依照每一項下方 → 的指令修正後，再執行一次 doctor。"; return 1; fi
  return 0
}

# ---------------------------------------------------------------- 舊版（v4 /opt/dailyreport）轉換

# 轉換狀態寫在快照資料夾的 state（KEY=VALUE，一行一步），重跑時已完成的步驟不會重做
st_get() { [[ -f "$SNAP/state" ]] && sed -n "s/^$1=//p" "$SNAP/state" | tail -n1 || true; }
st_set() { printf '%s=%s\n' "$1" "${2:-1}" >> "$SNAP/state"; }
st_done() { [[ -n "$(st_get "$1")" ]]; }

legacy_conf() {  # legacy_conf 鍵：舊版 /etc/dailyreport/install.conf 的值（在子程序讀取，不污染目前的變數）
  [[ -f "$LEGACY_ETC/install.conf" ]] || return 0
  # shellcheck disable=SC1090,SC1091
  ( source "$LEGACY_ETC/install.conf" >/dev/null 2>&1; printf '%s' "${!1:-}" )
}

legacy_db_path() {
  local url
  url="$(env_get "$LEGACY_DIR/.env" DATABASE_URL)"
  url="${url:-sqlite:///dailyreport.db}"
  [[ "$url" == sqlite:///* ]] || die "舊版 DATABASE_URL 不是 SQLite（$url），無法自動轉換。"
  url="${url#sqlite:///}"
  [[ "$url" == /* ]] && echo "$url" || echo "$LEGACY_DIR/instance/$url"
}

sqlite_setting() {  # sqlite_setting 資料庫 鍵：舊版系統設定（JSON 值解開）
  python3 - "$1" "$2" <<'PY' 2>/dev/null || true
import json, sqlite3, sys
con = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
row = con.execute("SELECT value FROM app_setting WHERE key = ?", (sys.argv[2],)).fetchone()
print(json.loads(row[0]) if row and row[0] else "")
PY
}

same_fs() { [[ "$(stat -c %d "$1")" == "$(stat -c %d "$2")" ]]; }

move_tree() {  # move_tree 來源 目的：同一個檔案系統用 mv（瞬間完成、硬連結不變），否則 rsync -aH（保留硬連結，來源保留）
  local src="$1" dst="$2"
  install -d -m 755 "$(dirname "$dst")"
  if [[ -d "$dst" ]] && [[ -z "$(ls -A "$dst")" ]]; then rmdir "$dst"; fi
  if [[ ! -e "$dst" ]] && same_fs "$src" "$(dirname "$dst")"; then
    mv "$src" "$dst"
    echo mv
  else
    local need free
    need=$(du -sk "$src" | awk '{print $1}')
    free=$(df -Pk "$(dirname "$dst")" | awk 'NR==2 {print $4}')
    (( free > need + need / 10 )) || die "$(dirname "$dst") 空間不足：需要 $((need / 1024)) MB，剩 $((free / 1024)) MB。"
    rsync -aH --delete "$src/" "$dst/"
    echo rsync
  fi
}

legacy_snapshot() {
  step "轉換前快照 $SNAP"
  install -d -m 700 "$SNAP" "$SNAP/systemd" "$SNAP/nginx" "$SNAP/parked"
  cp -a "$LEGACY_DIR/.env" "$SNAP/legacy.env"
  [[ -d "$LEGACY_ETC" ]] && cp -a "$LEGACY_ETC" "$SNAP/etc-dailyreport"
  local f u en=()
  for f in "$SYSTEMD_DIR"/dailyreport*; do [[ -e "$f" ]] && cp -a "$f" "$SNAP/systemd/"; done
  for f in "$NGINX_DIR/sites-available/dailyreport" "$NGINX_DIR/dailyreport-proxy.conf"; do [[ -e "$f" ]] && cp -a "$f" "$SNAP/nginx/"; done
  for u in "${LEGACY_UNITS[@]}"; do [[ "$(systemctl is-enabled "$u" 2>/dev/null)" == enabled ]] && en+=("$u"); done
  local db bset broot
  db="$(legacy_db_path)"
  [[ -f "$db" ]] || die "找不到舊版資料庫 $db"
  bset="$(sqlite_setting "$db" backup_dir)"
  broot="${bset:-$(env_get "$LEGACY_DIR/.env" DR_BACKUP_DIR)}"
  broot="${broot:-$ROOT/var/backups/dailyreport}"
  {
    echo "PROJECT=$P"
    echo "STARTED=$(date '+%Y-%m-%d %H:%M:%S')"
    echo "LEGACY_HEAD=$(git -C "$LEGACY_DIR" rev-parse HEAD 2>/dev/null || echo ?)"
    echo "LEGACY_VERSION=$(cat "$LEGACY_DIR/VERSION" 2>/dev/null || echo ?)"
    echo "LEGACY_ENABLED=${en[*]}"
    echo "LEGACY_NGINX_ENABLED=$([[ -e "$NGINX_DIR/sites-enabled/dailyreport" ]] && echo 1 || echo 0)"
    echo "LEGACY_DB=$db"
    echo "LEGACY_BACKUP_SETTING=$bset"
    echo "LEGACY_BACKUP_ROOT=$broot"
    echo "LEGACY_INST_OWNER=$(stat -c %U:%G "$LEGACY_DIR/instance")"
    echo "LEGACY_INST_MODE=$(stat -c %a "$LEGACY_DIR/instance")"
    echo "LEGACY_BACKUP_OWNER=$( [[ -d "$broot" ]] && stat -c %U:%G "$broot" || true)"
    echo "snapshot=1"
  } >> "$SNAP/state"
  chmod 600 "$SNAP/state"
  info "舊版 v$(st_get LEGACY_VERSION)（$(st_get LEGACY_HEAD | cut -c1-7)），設定、服務與 nginx 設定已複製"
}

legacy_final_backup() {
  step "舊版最後一次備份"
  local db
  db="$(st_get LEGACY_DB)"
  # 一定有的保險：SQLite 線上備份到快照資料夾（不依賴舊版程式）
  python3 - "$db" "$SNAP/final-dailyreport.db" <<'PY' || die "舊版資料庫備份失敗（$db）"
import sqlite3, sys
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
ok = dst.execute("PRAGMA quick_check").fetchone()[0]
dst.close()
sys.exit(0 if ok == "ok" else f"quick_check: {ok}")
PY
  chmod 600 "$SNAP/final-dailyreport.db"
  info "資料庫副本：$SNAP/final-dailyreport.db（$(du -h "$SNAP/final-dailyreport.db" | cut -f1)）"
  # 舊版服務已停止：停止時正在進行的排程備份、或上次轉換中斷的最後一次備份，都留下沒有完成的資料夾
  legacy_set_aside_partial_backups "$(st_get LEGACY_BACKUP_ROOT)"
  # 與網頁相同格式的完整備份（舊版程式還是 v4 時）：可以用舊版還原
  if [[ "$(st_get LEGACY_VERSION)" == 4.* && -f "$LEGACY_DIR/scripts/dailyreport.sh" ]]; then
    local out
    if out="$(bash "$LEGACY_DIR/scripts/dailyreport.sh" backup --no-prune 2>&1)"; then
      info "$(grep -m1 備份完成 <<<"$out" | sed 's/\x1b\[[0-9;]*m//g' || echo 舊版格式備份完成)"
      st_set LEGACY_FINAL_BACKUP "$(grep -oE '/[^ ]+/20[0-9]{6}-[0-9]{6}-[A-Za-z0-9]+' <<<"$out" | head -n1)"
    else
      warn "舊版格式備份失敗（資料庫副本已保存，可繼續）：$(tail -n2 <<<"$out")"
    fi
  fi
}

# 沒有 SHA256SUMS 的備份資料夾 = 建立到一半被中斷（停止舊版服務時正在進行的排程備份、或上次轉換在最後一次備份時中斷）。
# 舊版與新版都不能還原（還原前一定檢查 SHA256SUMS），留著會被列為「最近一次備份」：移到備份位置的子資料夾
# rallydrs-partial-<時間>/（不刪除；同一個檔案系統內搬移，硬連結保留；舊版與新版都不會列出）。呼叫時舊版服務必須已停止
legacy_set_aside_partial_backups() {  # legacy_set_aside_partial_backups 備份位置
  local root="$1" d dest="" n=0
  [[ -d "$root" ]] || return 0
  for d in "$root"/20[0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]-*; do
    [[ -d "$d" && ! -L "$d" && ! -e "$d/SHA256SUMS" ]] || continue
    if [[ -z "$dest" ]]; then
      dest="$root/rallydrs-partial-$(date +%Y%m%d-%H%M%S)"
      install -d -m 700 "$dest"
      chown --reference="$root" "$dest"
    fi
    mv -- "$d" "$dest/"
    n=$((n + 1))
  done
  ((n)) && info "沒有完成的備份 $n 份（建立到一半被中斷，不能還原）移到 $dest"
  return 0
}

# 轉換中途失敗：舊版服務已經停止（kill -9 或斷電時不會顯示，見 docs/deploy.md）
# shellcheck disable=SC2317  # 由 trap 呼叫
legacy_abort_notice() {
  (($1)) || return 0
  echo >&2
  echo "${R}[錯誤]${N} 轉換沒有完成（代碼 $1）：舊版服務已停止，使用者目前無法連線。" >&2
  echo "        修正上面的錯誤後重跑 sudo rallydrs migrate-legacy --project $P（從中斷的地方繼續），" >&2
  echo "        或執行 sudo rallydrs rollback-legacy 退回舊版（資料搬回、舊版服務重新啟動）。" >&2
}

# 轉換後 /opt/dailyreport 只保留給 rollback-legacy：裡面的 v4 dailyreport.sh 直接執行（例如照舊文件跑 install）
# 會重建舊版服務與空的資料庫。換成新版的相容腳本（已轉換時轉給 rallydrs、轉換中途時停止並說明），原本的存在快照，退回時還原
legacy_guard_script() {
  local f="$LEGACY_DIR/scripts/dailyreport.sh" shim="$P_CODE/scripts/dailyreport.sh"
  st_done legacy_script_guarded && return 0
  [[ -f "$f" && -f "$shim" ]] || return 0
  cp -p "$f" "$SNAP/legacy-dailyreport.sh"
  install -m 755 "$shim" "$f.rallydrs-tmp" && mv -f "$f.rallydrs-tmp" "$f"
  st_set legacy_script_guarded
  info "$f 改為轉給 rallydrs 的相容腳本（原本的在 $SNAP/legacy-dailyreport.sh，退回時還原）"
}

legacy_stop() {
  step "停止並停用舊版服務"
  local u
  for u in "${LEGACY_UNITS[@]}"; do systemctl disable --now -q "$u" 2>/dev/null || true; done
  for u in "${LEGACY_UNITS[@]}"; do
    systemctl is-active -q "$u" 2>/dev/null && die "$u 無法停止：sudo systemctl status $u"
  done
  info "${LEGACY_UNITS[*]}"
}

legacy_clone() {  # 全新的程式目錄：從 Git 來源下載；無法連線時從舊版目錄複製後改回原本的 Git 來源
  step "程式碼 $P_CODE"
  if [[ ! -d "$P_CODE/.git" ]]; then
    install -d -m 755 "$OPT_BASE"
    if ! git clone -q --branch "$BRANCH" "$REPO" "$P_CODE" 2>/dev/null; then
      warn "無法從 $REPO 下載，改從 $LEGACY_DIR 複製"
      rm -rf "$P_CODE"
      git clone -q --no-checkout "$LEGACY_DIR" "$P_CODE"
      git -C "$P_CODE" fetch -q "$LEGACY_DIR" "+refs/remotes/origin/*:refs/remotes/origin/*"
      git -C "$P_CODE" checkout -q -B "$BRANCH" "origin/$BRANCH"
    fi
  fi
  git -C "$P_CODE" remote set-url origin "$REPO"
  # 轉換完成前每次執行都取得最新的程式：中途因程式問題失敗時，修正推上去後重跑就會用到修正後的版本
  if git -C "$P_CODE" fetch -q origin "$BRANCH" 2>/dev/null; then git -C "$P_CODE" reset -q --hard "origin/$BRANCH"
  elif st_done code; then warn "無法從 $REPO 取得最新的程式，沿用目前的版本"; fi
  [[ -f "$P_CODE/scripts/rallydrs.sh" && -d "$P_CODE/migrations" ]] \
    || die "$P_CODE 不是 v5 以上的程式（origin/$BRANCH 沒有 migrations/）：確認 Git 來源 $REPO。"
  info "v$(cat "$P_CODE/VERSION" 2>/dev/null || echo ?)（$(git -C "$P_CODE" rev-parse --short HEAD)），Git 來源 $REPO"
  st_done code || st_set code
}

legacy_move_instance() {
  step "搬移資料 $LEGACY_DIR/instance → $P_INST"
  local src="$LEGACY_DIR/instance" mode
  if st_done moved_instance; then info "已搬移（$(st_get moved_instance)）"
  else
    [[ -d "$src" ]] || die "找不到 $src"
    if [[ -d "$P_INST" && -n "$(ls -A "$P_INST" 2>/dev/null)" ]] && same_fs "$src" "$LIB_BASE"; then
      die "$P_INST 已經有資料，不能覆蓋。確認後移走再重跑。"
    fi
    mode="$(move_tree "$src" "$P_INST")"
    st_set moved_instance "$mode"
    info "$( [[ $mode == mv ]] && echo "同一個檔案系統：直接搬移" || echo "不同檔案系統：rsync -aH 複製（舊位置保留）")"
  fi
  # 舊的網頁要求檔不能帶過去（否則新的升級觸發器一啟動就會執行）
  rm -f "$P_INST/upgrade_request/request.json" "$P_INST/tls_request/request.json"
  chown -hR "$P_USER:$P_USER" "$P_INST"
  chmod 700 "$P_INST"
}

legacy_move_backups() {
  step "備份資料夾"
  local broot bset legacy_default="$ROOT/var/backups/dailyreport" mode
  broot="$(st_get LEGACY_BACKUP_ROOT)"; bset="$(st_get LEGACY_BACKUP_SETTING)"
  if st_done moved_backups; then
    info "已處理（$(st_get moved_backups)）"
    claim_backup_root "$( [[ "$(st_get moved_backups)" == custom ]] && echo "$broot" || echo "$P_BAK")"
    return
  fi
  if [[ "$broot" == "$legacy_default" ]]; then
    if [[ -d "$P_BAK" && -n "$(ls -A "$P_BAK" 2>/dev/null)" ]]; then die "$P_BAK 已經有檔案，不能覆蓋。確認後移走再重跑。"; fi
    if [[ -d "$broot" ]]; then
      mode="$(move_tree "$broot" "$P_BAK")"
      chown -hR "$P_USER:$P_USER" "$P_BAK"
      chmod 700 "$P_BAK"
      info "$broot → $P_BAK（$mode，增量備份的硬連結保留）"
    else
      mode=none
    fi
    [[ -n "$bset" ]] && st_set RESET_BACKUP_SETTING 1
  else
    # 自訂位置（例如 NAS）：保留原位，交給專案帳號寫入
    mode=custom
    if [[ -d "$broot" && "$(stat -c %U "$broot")" == "$LEGACY_USER" ]]; then
      if chown -hR "$P_USER:$P_USER" "$broot" 2>/dev/null; then st_set CUSTOM_BACKUP_CHOWN 1
      else warn "無法變更 $broot 的擁有者（NAS 掛載？）：請讓 $P_USER 可以寫入"; fi
    fi
    info "沿用系統設定的備份位置 $broot"
  fi
  st_set moved_backups "$mode"
  claim_backup_root "$( [[ "$mode" == custom ]] && echo "$broot" || echo "$P_BAK")"
}

# v4 的備份沒有專案資訊：服務啟動前就以專案帳號寫入備份位置的標記，舊備份才會被認定為這個專案的
# （沒有標記的位置裡的 v4 備份，任何專案都不能認領）
claim_backup_root() {
  local dir="$1" owner
  [[ -d "$dir" ]] || return 0
  owner="$(as_user python3 -c 'import json, sys
try:
    print(json.load(open(sys.argv[1])).get("project") or "?")
except FileNotFoundError:
    pass
except Exception:
    print("?")' "$dir/.rallydrs-project" 2>/dev/null || true)"
  if [[ -n "$owner" ]]; then
    [[ "$owner" == "$P" ]] || warn "備份位置 $dir 標記為專案 $owner，不是 $P：舊備份不會列在專案 $P，請確認後修正 $dir/.rallydrs-project"
    return 0
  fi
  # shellcheck disable=SC2016  # $1、$2 由 sh 展開
  if as_user sh -c 'umask 077; printf "{\"project\": \"%s\", \"created_at\": \"%s\"}" "$2" "$(date +%Y-%m-%dT%H:%M:%S)" > "$1/.rallydrs-project.tmp" && mv -f "$1/.rallydrs-project.tmp" "$1/.rallydrs-project"' \
       _ "$dir" "$P" 2>/dev/null; then
    info "備份位置 $dir 標記為專案 $P"
  else
    warn "無法在 $dir 寫入專案標記（$P_USER 沒有寫入權限？）：讓 $P_USER 可以寫入後重跑，否則舊備份不會列在專案 $P"
  fi
}

legacy_app_env() {
  local line extra k kv
  # SECRET_KEY 原樣沿用（同一行文字，systemd 解析結果相同）：登入狀態、加密的 AI 金鑰與用戶端密碼都依賴它
  line="$(grep -E '^[[:space:]]*SECRET_KEY[[:space:]]*=' "$SNAP/legacy.env" | tail -n1 | sed -E 's/^[[:space:]]+//')"
  [[ -n "$line" ]] || die "舊版 .env 沒有 SECRET_KEY"
  LEGACY_SECRET_LINE="$line"
  write_app_env
  [[ "$(env_get "$P_ENV" SECRET_KEY)" == "$(env_get "$SNAP/legacy.env" SECRET_KEY)" ]] || die "SECRET_KEY 沿用失敗（解析結果不同）"
  info "SECRET_KEY 已沿用（sha256 $(env_get "$P_ENV" SECRET_KEY | sha256sum | cut -c1-12)… 與舊版相同）"
  # 其他舊版設定（例如 LDAP_CA_CERT）原樣帶到這個專案的 app.env，舊路徑改成新路徑
  local managed=" SECRET_KEY DATABASE_URL PUBLIC_URL BEHIND_PROXY COOKIE_SECURE DR_PROJECT DR_PROJECT_NAME DR_PROFILE DR_PROFILE_DIR DR_INSTANCE_DIR DR_DIR DR_BACKUP_DIR UPGRADE_STATE_DIR DR_NO_DOTENV DR_PORT DR_WEB_WORKERS DR_PROXY_TOKEN FLASK_DEBUG DR_PORTAL_URL DR_PORTAL_PUBKEY_FILE DR_PORTAL_SOCKET DR_KIND DR_PORTAL_DOMAIN DR_PORTAL_KEYS_DIR DR_PORTAL_REGISTRY_DIR DR_IP_URL DR_PORTAL_IP_URL "
  read_envfile "$SNAP/legacy.env"
  for kv in "${ENVV[@]}"; do
    k="${kv%%=*}"
    [[ "$managed" == *" $k "* ]] && continue
    extra="${kv#*=}"
    extra="${extra//"$LEGACY_DIR/instance"/$P_INST}"
    [[ "$extra" == *[[:space:]\"\\]* ]] && { warn "舊版設定 $k 含特殊字元，未帶入，請手動檢查 $P_ENV"; continue; }
    set_env "$P_ENV" "$k" "$extra"
    info "沿用舊版設定 $k"
  done
}

legacy_create_db() {
  if st_done converted; then return; fi
  # 還沒轉換完成：資料庫只有這次轉換寫入的內容，重新建立一個空的
  if [[ "$(psql_q "SELECT 1 FROM pg_database WHERE datname = '$P_DB'")" == 1 ]]; then
    st_done db_created || die "資料庫 $P_DB 已存在而且不是這次轉換建立的，已停止（不會覆蓋）。"
    step "清除上次未完成的轉換（資料庫 $P_DB）"
    terminate_backends
    pg_admin -c "DROP DATABASE \"$P_DB\""
  fi
  provision_db
  st_done db_created || st_set db_created
}

legacy_convert() {
  step "SQLite → PostgreSQL（flask migrate-from-sqlite）"
  if st_done converted; then info "已轉換"; return; fi
  local db rel
  db="$(st_get LEGACY_DB)"
  if [[ "$db" == "$LEGACY_DIR/instance/"* ]]; then
    rel="${db#"$LEGACY_DIR/instance/"}"
    db="$P_INST/$rel"
    st_set LEGACY_DB_REL "$rel"
  else
    install -o "$P_USER" -g "$P_USER" -m 600 "$db" "$P_LIB/legacy-source.db"
    db="$P_LIB/legacy-source.db"
  fi
  [[ -f "$db" ]] || die "找不到要轉換的資料庫 $db"
  local out
  out="$(flask_p db upgrade 2>&1)" || { echo "$out" >&2; die "資料庫結構建立失敗"; }
  flask_p migrate-from-sqlite --source "$db" || die "轉換失敗（見上方訊息）。修正後可直接重跑 migrate-legacy；或 sudo rallydrs rollback-legacy 退回舊版。"
  st_set converted
  rm -f "$P_LIB/legacy-source.db"
}

legacy_park_db() {  # 轉換完成後，把 SQLite 檔移出資料夾（否則每次備份都會複製一份）；退回舊版時移回
  local rel f
  rel="$(st_get LEGACY_DB_REL)"
  [[ -n "$rel" ]] || return 0
  st_done parked_db && return 0
  for f in "$rel" "$rel-wal" "$rel-shm" "$rel-journal"; do
    [[ -e "$P_INST/$f" ]] || continue
    install -d -m 700 "$SNAP/parked/$(dirname "$f")"
    mv "$P_INST/$f" "$SNAP/parked/$f"
  done
  st_set parked_db
  info "舊版資料庫檔移到 $SNAP/parked/（退回舊版時移回）"
}

legacy_cert() {  # 舊版的公司 CA 憑證涵蓋新網址時沿用
  local tls cert key miss=()
  tls="$(legacy_conf TLS)"; cert="$(legacy_conf CERT)"; key="$(legacy_conf KEY)"
  [[ "$tls" == custom && -f "$ROOT$cert" && -f "$ROOT$key" ]] || return 0
  load_host_conf
  [[ "$TLS" == custom ]] && return 0
  # 轉換後使用者連的是 $P.$DOMAIN（入口之後才安裝）：涵蓋它的有效公司 CA 憑證就沿用（比自簽好：瀏覽器信任、送出 HSTS），
  # 少了入口 $DOMAIN 或 *.$DOMAIN 時提醒（doctor 也會列出），安裝平台入口前再換一張涵蓋兩者的憑證
  if cert_covers "$ROOT$cert" "$P.$DOMAIN" && openssl x509 -in "$ROOT$cert" -noout -checkend 0 >/dev/null 2>&1; then
    cert_covers "$ROOT$cert" "$DOMAIN" || miss+=("$DOMAIN（平台入口）")
    cert_covers "$ROOT$cert" "$WILDCARD_PROBE.$DOMAIN" || miss+=("*.$DOMAIN（其他專案與未知子網域）")
    info "舊版的公司 CA 憑證涵蓋 $P.$DOMAIN，沿用"
    cmd_host_tls --cert "$ROOT$cert" --key "$ROOT$key" --force --allow-no-wildcard
    if ((${#miss[@]})); then
      warn "沿用的憑證不包含 ${miss[*]}：安裝平台入口前請取得涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證，執行 sudo rallydrs host-tls --cert … --key …"
    fi
  else
    warn "舊版的憑證不包含 $P.$DOMAIN（或已過期），目前改用自簽憑證：取得涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證後執行 sudo rallydrs host-tls --cert … --key …"
  fi
}

# 轉換的網域（load_host_conf 與 find_snapshot 之後）→ DOMAIN、DOMAIN_FROM（說明來源）：
#   已轉換完成、或這次轉換已完成主機層設定：host.conf 為準；快照已記錄網域（還沒做主機層設定）：沿用快照的；
#   全新轉換：--domain，沒有時沿用上次執行（建立快照前就停止）記下的網域、host.conf（之前轉換後退回舊版留下的），
#   再沒有時用預設網域。
#   已決定網域後又給了不同的 --domain 一律停止（網址、憑證、Cookie 與入口的設定都依網域，不能中途變更）
legacy_pick_domain() {  # legacy_pick_domain <--domain 或空白>
  local want="$1" have="" why="" from=""
  DOMAIN_DEFAULTED=0
  if [[ -n "$SNAP" && "$(st_get STATUS)" == "done" ]]; then
    have="$DOMAIN" from="$HOST_CONF" why="專案 $P 已經以網域 $DOMAIN 轉換完成（$HOST_CONF）"
  elif [[ -n "$SNAP" ]] && st_done host_setup; then
    have="$DOMAIN" from="$HOST_CONF" why="這次轉換已經以網域 $DOMAIN 完成主機層設定（$HOST_CONF）"
  elif [[ -n "$SNAP" && -n "$(st_get DOMAIN)" ]]; then
    have="$(st_get DOMAIN)" from="$SNAP/state" why="上次未完成的轉換使用網域 $(st_get DOMAIN)（$SNAP/state）"
  fi
  local pend=""
  [[ -f "$(legacy_pending_file)" ]] && pend="$(sed -n 's/^DOMAIN=//p' "$(legacy_pending_file)" | tail -n1)"
  if [[ -n "$have" ]]; then
    if [[ -n "$want" && "$want" != "$have" ]]; then
      die "${why}，不能改用 --domain $want。"$'\n'"        繼續：sudo rallydrs migrate-legacy --project $P（不加 --domain，或 --domain $have）"$'\n'"        要換網域：先 sudo rallydrs rollback-legacy 退回舊版，再以新網域重新轉換"
    fi
    DOMAIN="$have" DOMAIN_FROM="沿用 $from"
  elif [[ -n "$want" ]]; then
    DOMAIN="$want" DOMAIN_FROM="--domain"
  elif [[ -n "$pend" ]] && (valid_domain "$pend") >/dev/null 2>&1; then
    # 上次執行在建立快照前就停止（例如 DNS 查不到）：沿用當時的 --domain，不會不知不覺改用預設網域
    DOMAIN="$pend" DOMAIN_FROM="沿用上次執行的 --domain（$(legacy_pending_file)）"
  elif [[ -f "$HOST_CONF" ]]; then
    DOMAIN_FROM="沿用 $HOST_CONF"
  else
    DOMAIN_FROM="預設網域；其他網域請加 --domain <網域>" DOMAIN_DEFAULTED=1
  fi
  return 0
}

# 全新轉換沒有指定 --domain（也沒有沿用的網域）而用預設網域時：預設網域的專案網址要指到這台主機才繼續，
# 否則在變更任何東西前停止。避免不知不覺以預設網域轉換，例如主機上較早的 rallydrs 不認得 --domain，
# 使用者省略 --domain 執行後自動更新到這一版；DNS 經過 NAT 指到別的位址時明確加 --domain <預設網域> 即可
legacy_default_domain_guard() {
  [[ "${DOMAIN_DEFAULTED:-0}" == 1 && "${OPT_SKIP_DNS:-0}" != 1 ]] || return 0
  local addrs a locals
  addrs="$(getent ahosts "$P_HOSTNAME" 2>/dev/null | awk '{print $1}' | sort -u | paste -sd ' ' || true)"
  locals="$(local_addrs)"
  for a in $addrs; do
    if [[ "$a" == 127.* || "$a" == ::1 ]] || grep -qxF "$a" <<<"$locals"; then return 0; fi
  done
  die "沒有指定 --domain，會使用預設網域 $DOMAIN（新網址 https://$P_HOSTNAME/），但 $P_HOSTNAME $( [[ -n "$addrs" ]] && echo "指到 $addrs，不是這台主機" || echo "查不到 DNS 紀錄")。"$'\n'"        請指定這台主機的網域：sudo rallydrs migrate-legacy --project $P --domain <網域>（例如 AD 的 DNS 區域下的 drs.<AD 網域>）；"$'\n'"        主機上的 rallydrs 不認得 --domain 時改用：curl -fsSL $BOOTSTRAP_URL | sudo bash -s -- migrate-legacy --project $P --domain <網域>"$'\n'"        確定要用預設網域（例如 DNS 經過 NAT）：加 --domain $DOMAIN。舊版服務與資料都沒有變更。"
}

# 這次轉換選定的網域，在建立快照前就記下（DNS、主機檢查或套件安裝失敗時還沒有快照）：重跑不加 --domain 時沿用，
# 快照記錄網域後刪除。不符合 _legacy-* 也不是專案資料夾（以點開頭）
legacy_pending_file() { echo "$LIB_BASE/.migrate-legacy-$P.domain"; }
legacy_pending_save() {  # 建立快照前記下明確給的選項（--domain、--no-legacy-host、--ip / --no-ip-access），重跑時沿用
  install -d -m 755 "$LIB_BASE"
  local d
  d="$(legacy_pending_get DOMAIN)"
  [[ "${DOMAIN_FROM:---domain}" == "--domain" ]] && d="$DOMAIN"
  {
    [[ -z "$d" ]] || printf 'DOMAIN=%s\n' "$d"
    [[ -z "${MIG_NOLEG:-}" ]] || printf 'NO_LEGACY_HOST=%s\n' "$MIG_NOLEG"
    [[ -z "${MIG_IPMODE:-}" ]] || printf 'IP_MODE=%s\n' "$MIG_IPMODE"
    [[ -z "${MIG_IP:-}" ]] || printf 'IP=%s\n' "$MIG_IP"
  } > "$(legacy_pending_file).tmp" && mv -f "$(legacy_pending_file).tmp" "$(legacy_pending_file)"
}
legacy_pending_get() { [[ -f "$(legacy_pending_file)" ]] && sed -n "s/^$1=//p" "$(legacy_pending_file)" | tail -n1 || true; }

# 轉換的選項（--no-legacy-host、--ip、--no-ip-access）：這次的選項 > 快照（中途重跑）> 建立快照前記下的 > install.conf
# （退回舊版後再轉換時，install.conf 保留）。決定後記在快照與 install.conf
legacy_pick_options() {  # legacy_pick_options <--no-legacy-host 1 / --legacy-host 0 / 空白> <on|off|空白> <--ip 或空白>
  local v
  MIG_NOLEG="$1" MIG_IPMODE="$2" MIG_IP="$3"
  if [[ -z "$MIG_NOLEG" ]]; then
    v="$( [[ -n "$SNAP" ]] && st_get NO_LEGACY_HOST || true)"
    [[ -n "$v" ]] || v="$(legacy_pending_get NO_LEGACY_HOST)"
    [[ -n "$v" ]] || v="$(conf_value "$P_CONF" NO_LEGACY_HOST)"
    [[ "$v" == 1 ]] && MIG_NOLEG=1
  fi
  if [[ -z "$MIG_IPMODE" ]]; then
    v="$( [[ -n "$SNAP" ]] && st_get IP_MODE || true)"
    [[ -n "$v" ]] || v="$(legacy_pending_get IP_MODE)"
    if [[ "$v" == on || "$v" == off ]]; then
      MIG_IPMODE="$v"
      v="$( [[ -n "$SNAP" ]] && st_get IP || true)"
      [[ -n "$v" ]] || v="$(legacy_pending_get IP)"
      [[ "$MIG_IPMODE" == on && -n "$v" && -z "$MIG_IP" ]] && MIG_IP="$v"
    fi
  fi
  return 0
}

legacy_ad_names() {  # 舊版的 AD 網域與登入頁帳號後綴（.env 的 AD_DOMAIN、系統設定的 ad_domain 與 login_suffix），小寫，一行一個
  local db
  db="$( (legacy_db_path) 2>/dev/null || true)"
  {
    env_get "$LEGACY_DIR/.env" AD_DOMAIN; echo
    if [[ -n "$db" && -f "$db" ]]; then sqlite_setting "$db" ad_domain; echo; sqlite_setting "$db" login_suffix; echo; fi
  } | tr '[:upper:]' '[:lower:]' | sed -E 's/^[[:space:]]*@?//; s/[[:space:].]*$//' | grep -v '^$' | sort -u || true
}

# 主機層設定之前（還沒有停止舊版服務）：網域不能與 AD 網域相同、主機已有其他專案或入口時不能換網域
legacy_check_domain() {
  local n blocking
  while read -r n; do
    [[ -n "$n" && "$n" == "$DOMAIN" ]] && die "網域 $DOMAIN 與舊版設定的 AD 網域（或登入頁帳號後綴）相同：平台入口會佔用 AD 網域本身的名稱。"$'\n'"        請改用 AD 網域下專用的子網域，例如 --domain drs.$DOMAIN（DNS 再加上 *.drs.$DOMAIN 萬用紀錄）。舊版服務與資料都沒有變更。"
  done < <(legacy_ad_names)
  if [[ -f "$HOST_CONF" && "$(conf_value "$HOST_CONF" DOMAIN)" != "$DOMAIN" ]]; then
    blocking="$(RALLYDRS_FROM_MIGRATE=1 MIGRATE_PROJECT="$P" domain_blockers | tr '\n' ' ' | sed 's/ *$//')"
    [[ -z "$blocking" ]] || die "這台主機的網域是 $(conf_value "$HOST_CONF" DOMAIN)（$HOST_CONF），已有 $blocking，不能改成 $DOMAIN。舊版服務與資料都沒有變更。"
  fi
  return 0
}

# 入口 $DOMAIN 與萬用紀錄 *.$DOMAIN（以一個隨機名稱查詢）：查不到或不是這台主機時只提醒，不停止
dns_domain_hints() {
  [[ "${OPT_SKIP_DNS:-0}" == 1 ]] && return 0
  local n what addrs locals a mine
  locals="$(local_addrs)"
  for n in "$DOMAIN" "zz-dns-$(openssl rand -hex 4).$DOMAIN"; do
    if [[ "$n" == "$DOMAIN" ]]; then what="平台入口 $DOMAIN"; else what="萬用紀錄 *.$DOMAIN（以 $n 查詢）"; fi
    addrs="$(getent ahosts "$n" 2>/dev/null | awk '{print $1}' | sort -u | paste -sd ' ' || true)"
    if [[ -z "$addrs" ]]; then
      if [[ "$n" == "$DOMAIN" ]]; then
        warn "查不到$what 的 DNS 紀錄：轉換可以繼續，但安裝平台入口、改用入口登入前要先請 DNS 管理員把 $DOMAIN 指到這台主機"
      else
        warn "查不到$what：打錯的專案網址不會轉到入口，之後新增的專案也要各自設定 DNS；建議請 DNS 管理員加上 *.$DOMAIN 指到這台主機"
      fi
      continue
    fi
    mine=0
    for a in $addrs; do
      if [[ "$a" == 127.* || "$a" == ::1 ]] || grep -qxF "$a" <<<"$locals"; then mine=1; fi
    done
    if [[ $mine == 1 ]]; then info "DNS：$what → $addrs（這台主機）"
    else warn "$what 指到 $addrs，不是這台主機的位址（經過 NAT 或負載平衡器時可以忽略）"; fi
  done
  return 0
}

legacy_host_ok() {  # legacy_host_ok <舊網址>：可以當 LEGACY_HOSTS（轉到新網址）的名稱
  local h="$1" p
  [[ "$h" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ && ! "$h" =~ ^[0-9.]+$ ]] || return 1
  [[ "$h" != "$P_HOSTNAME" && "$h" != "$DOMAIN" ]] || return 1
  for p in $(projects); do [[ "$h" != "$p.$DOMAIN" ]] || return 1; done
  return 0
}

# 舊網址（LEGACY_HOSTS，逗號分隔）→ 新網址（301），在 set_project 與 load_project_conf 之後：
#   之前轉換後又退回舊版時，install.conf 留著當時（可能是另一個網域）選的舊網址：逐一以目前的網域重新檢查，
#   變成新的專案網址、入口（$DOMAIN）或其他專案網址的名稱拿掉（否則 nginx 的 server_name 重複，轉址無效）。
#   沒有舊網址時用舊版的 HOST（主機名稱，不是 IP）。舊網址也可能在新網域之下（例如 report.<網域>）：
#   只排除上面那些名稱，其他名稱一律保留，否則會被當成未知子網域轉到入口
# 已經轉換完成後重跑時給的選項：--no-legacy-host 拿掉舊網址（nginx 與自簽憑證），--ip / --no-ip-access 同 rallydrs ip-access
legacy_done_options() {  # legacy_done_options <o_noleg> <o_ipmode> <o_ip>（主機鎖與專案鎖內）
  if [[ -n "$1" ]]; then
    load_project_conf
    local before="$LEGACY_HOSTS"
    NO_LEGACY_HOST="$1"
    [[ "$1" == 1 ]] && legacy_pick_hosts ""
    save_project_conf
    if [[ -n "$before" && -z "$LEGACY_HOSTS" ]]; then
      step "拿掉舊網址 $before"
      write_project_nginx
      tls_legacy_names
      if [[ "$TLS" == custom ]]; then
        info "舊網址 $before 不再回應（nginx 已拿掉；公司 CA 憑證不會自動變更）；它的 DNS 紀錄可以刪除"
      else
        info "舊網址 $before 不再回應（nginx 與自簽憑證都已拿掉）；它的 DNS 紀錄可以刪除"
      fi
    elif [[ "$1" == 1 ]]; then
      info "沒有舊網址（--no-legacy-host 已記在 $P_CONF）"
    else
      info "--legacy-host：已記在 $P_CONF；要加回舊網址請在 LEGACY_HOSTS 填入名稱後執行 sudo rallydrs --project $P install"
    fi
  fi
  case "$2" in
    on) cmd_ip_access on ${3:+--ip "$3"} ;;
    off) cmd_ip_access off ;;
  esac
  return 0
}

legacy_pick_hosts() {  # legacy_pick_hosts <舊版 .env 的 HOST>
  local lh="${1,,}" h keep=()
  lh="${lh%.}"
  if [[ "${NO_LEGACY_HOST:-}" == 1 ]]; then
    # --no-legacy-host：舊網址不再使用，不轉址、不放進憑證（舊版 install.conf 的 HOST 預設是主機的完整名稱）
    [[ -n "$LEGACY_HOSTS$lh" ]] && info "舊網址 ${LEGACY_HOSTS:-$lh} 不保留（--no-legacy-host）：不轉到新網址、$( [[ "$TLS" == custom ]] && echo "公司 CA 憑證不會自動變更" || echo "不放進自簽憑證")"
    LEGACY_DROPPED="$(tr ', ' '\n\n' <<<"${LEGACY_HOSTS,,} $lh" | sed '/^$/d' | sort -u | tr '\n' ' ')"
    LEGACY_HOSTS=""
    return 0
  fi
  for h in ${LEGACY_HOSTS//,/ }; do
    h="${h,,}"; h="${h%.}"
    [[ -n "$h" ]] || continue
    if legacy_host_ok "$h"; then
      [[ " ${keep[*]} " == *" $h "* ]] || keep+=("$h")
    else
      warn "舊網址 $h 是網域 $DOMAIN 的入口或專案網址，不再當成舊網址轉址（$P_CONF 的 LEGACY_HOSTS）"
    fi
  done
  LEGACY_HOSTS="$(IFS=,; echo "${keep[*]}")"
  if [[ -n "$lh" && -z "$LEGACY_HOSTS" ]] && legacy_host_ok "$lh"; then
    LEGACY_HOSTS="$lh"
  fi
  return 0
}

find_snapshot() {  # find_snapshot <專案|空白> [all]：最近一次（未退回的）轉換快照
  local ds=() d p st i
  for d in "$LIB_BASE"/_legacy-*; do [[ -f "$d/state" ]] && ds+=("$d"); done
  for ((i = ${#ds[@]} - 1; i >= 0; i--)); do
    d="${ds[$i]}"
    p="$(sed -n 's/^PROJECT=//p' "$d/state" | tail -n1)"
    st="$(sed -n 's/^STATUS=//p' "$d/state" | tail -n1)"
    [[ -z "$1" || "$p" == "$1" ]] || continue
    [[ "$st" == rolledback ]] && continue
    echo "$d"
    return 0
  done
  return 0
}

cmd_migrate_legacy() {
  need_root
  [[ -n "${P:-}" ]] || die "用法：rallydrs migrate-legacy --project cfxd [--domain <網域>]"
  local o_repo="" o_branch="" o_domain="" o_noleg="" o_ipmode="" o_ip="" args=("$@") i
  # 先只找 --repo / --branch（不認得的選項先不管）：主機上的 rallydrs 可能是較早的版本，還不認得之後新增的選項
  # （例如 --domain）。先更新成最新版再交給它以完整的規則檢查選項，舊版本才不會在更新自己之前就停止
  for ((i = 0; i < ${#args[@]}; i++)); do
    case "${args[$i]}" in
      --repo) o_repo="${args[$((i + 1))]:-}"; i=$((i + 1)) ;;
      --branch) o_branch="${args[$((i + 1))]:-}"; i=$((i + 1)) ;;
    esac
  done
  [[ -d "$LEGACY_DIR" && -f "$LEGACY_DIR/.env" ]] || die "找不到舊版安裝（$LEGACY_DIR/.env）。"
  legacy_self_update "$o_repo" "$o_branch" "${args[@]}"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --repo|--branch) [[ $# -ge 2 ]] || die "$1 需要一個值"; shift 2 ;;
      --domain) [[ $# -ge 2 ]] || die "--domain 需要網域，例如 --domain drs.example.com.tw"; valid_domain "$2"; o_domain="$REPLY"; shift 2 ;;
      --skip-dns-check) OPT_SKIP_DNS=1; shift ;;
      --no-legacy-host) o_noleg=1; shift ;;
      --legacy-host) o_noleg=0; shift ;;
      --ip) [[ $# -ge 2 ]] || die "--ip 需要這台主機的 IPv4，例如 --ip 192.0.2.10"
            if [[ "$2" == auto ]]; then o_ip=auto; else valid_ipv4 "$2"; o_ip="$REPLY"; fi; o_ipmode=on; shift 2 ;;
      --no-ip-access) o_ipmode=off; shift ;;
      *) die "migrate-legacy 不認得的選項 $1（--domain、--repo、--branch、--skip-dns-check、--no-legacy-host、--ip、--no-ip-access）" ;;
    esac
  done
  [[ "$o_ipmode" == off && -n "$o_ip" ]] && die "--ip 與 --no-ip-access 不能同時使用"
  lock_host
  # 從程式目錄執行（curl 那一行或上面改用的最新版）：先換掉主機上較早放上來的 rallydrs 指令，
  # 中途中斷後重跑 sudo rallydrs migrate-legacy 時才會用到這一版（主機層設定在後面的步驟）
  if [[ -f "$SELF_SRC/deploy/rallydrs-web@.service" ]] && ! cmp -s "$SELF" "$SBIN"; then
    install -d "$(dirname "$SBIN")"
    install -m 755 "$SELF" "$SBIN.tmp" && mv -f "$SBIN.tmp" "$SBIN"
  fi
  load_host_conf
  set_project "$P"
  lock_project
  SNAP="$(find_snapshot "$P")"
  legacy_pick_domain "$o_domain"
  set_project "$P"
  legacy_pick_options "$o_noleg" "$o_ipmode" "$o_ip"
  if [[ -n "$SNAP" && "$(st_get STATUS)" == "done" ]]; then
    echo "${G}專案 $P 已經從舊版轉換完成${N}（$SNAP）：https://$P_HOSTNAME/"
    legacy_done_options "$o_noleg" "$o_ipmode" "$o_ip"
    info "退回舊版：sudo rallydrs rollback-legacy"
    cmd_doctor || true
    return 0
  fi
  if [[ -f "$P_CONF" && -z "$(conf_value "$P_CONF" MIGRATED_FROM)" ]]; then
    die "專案 $P 已經是全新安裝（$P_CONF），不能再從舊版轉換。"
  fi
  if ! st_done host_setup; then
    legacy_check_domain
  fi
  if [[ -z "$SNAP" ]]; then
    legacy_default_domain_guard
    # 只記下明確給的選項（預設網域不必記；沿用上次的已經記著）
    [[ "$DOMAIN_FROM" != "--domain" && -z "$o_noleg$o_ipmode" ]] || legacy_pending_save
  fi
  local t0=$SECONDS
  echo "${B}舊版轉換：$LEGACY_DIR → 專案 $P（https://$P_HOSTNAME/）${N}"
  info "網域：$DOMAIN（$DOMAIN_FROM）；平台入口 https://$DOMAIN/"
  [[ "$MIG_NOLEG" == 1 ]] && info "舊網址：不保留（--no-legacy-host；舊版的主機名稱不轉址、$( [[ "$TLS" == custom ]] && echo "公司 CA 憑證不會自動變更" || echo "不放進自簽憑證")）"
  case "$MIG_IPMODE" in
    off) info "IP 備援入口：關閉（--no-ip-access；之後可用 sudo rallydrs ip-access on 開啟）" ;;
    on) info "IP 備援入口：開啟${MIG_IP:+（--ip $MIG_IP）}" ;;
  esac
  # 停止任何東西之前：新網址查不到 DNS 就停止（中途重跑時舊服務已停止，只提醒）
  dns_preflight "$( [[ -z "$SNAP" ]] && echo die || echo warn)" 轉換 "舊版服務與資料都沒有變更，系統照常可以使用（網域 $DOMAIN 已記下，重跑時不加 --domain 也會沿用）。"
  dns_domain_hints
  # 主機檢查與系統套件（最常因網路、或系統自動更新佔用 apt 而失敗）也在停止舊版服務之前：失敗時舊版照常執行
  if ! st_done stopped && ! st_done host_setup; then
    preflight
    install_packages
    PKGS_DONE=1
  fi
  if [[ -z "$SNAP" ]]; then
    install -d -m 755 "$LIB_BASE"
    SNAP="$LIB_BASE/_legacy-$(date +%Y%m%d-%H%M%S)"
    legacy_snapshot
  else
    info "繼續上次未完成的轉換（$SNAP）"
  fi
  # 這次轉換的網域記在快照（中途重跑時沿用；主機層設定完成後以 host.conf 為準）
  [[ "$(st_get DOMAIN)" == "$DOMAIN" ]] || st_set DOMAIN "$DOMAIN"
  [[ "$(st_get NO_LEGACY_HOST)" == "${MIG_NOLEG:-0}" ]] || st_set NO_LEGACY_HOST "${MIG_NOLEG:-0}"
  if [[ -n "$MIG_IPMODE" ]]; then
    [[ "$(st_get IP_MODE)" == "$MIG_IPMODE" ]] || st_set IP_MODE "$MIG_IPMODE"
    [[ -z "$MIG_IP" || "$(st_get IP)" == "$MIG_IP" ]] || st_set IP "$MIG_IP"
  fi
  rm -f "$(legacy_pending_file)"
  # 1. 停舊服務 → 最後一次備份（停止後不會再有寫入）
  # 從這裡起舊版服務已停止：任何一步失敗都要讓管理員知道使用者目前連不上，以及怎麼繼續或退回
  trap 'legacy_abort_notice $?' EXIT
  st_done stopped || { legacy_stop; st_set stopped; }
  st_done final_backup || { legacy_final_backup; st_set final_backup; }
  # 2. 主機層：套件、PostgreSQL、入口頁、憑證（先拿掉舊版的 default_server 站台）
  if ! st_done host_setup; then
    rm -f "$NGINX_DIR/sites-enabled/dailyreport"
    local ntp
    ntp="$(legacy_conf NTP)"
    # 主機第一次設定：程式來源沿用舊版的 Git 來源（或 --repo）
    local hargs=()
    if [[ ! -f "$HOST_CONF" ]]; then
      hargs+=(--repo "${o_repo:-$(git -C "$LEGACY_DIR" remote get-url origin 2>/dev/null || echo "$DEFAULT_REPO")}")
      [[ -n "$o_branch" ]] && hargs+=(--branch "$o_branch")
    fi
    case "$MIG_IPMODE" in
      off) hargs+=(--no-ip-access) ;;
      on) hargs+=(--ip-access); [[ -n "$MIG_IP" ]] && hargs+=(--ip "$MIG_IP") ;;
    esac
    local want="$DOMAIN"
    RALLYDRS_FROM_MIGRATE=1 MIGRATE_PROJECT="$P" cmd_host_setup ${ntp:+--ntp "$ntp"} --domain "$want" "${hargs[@]}"
    load_host_conf
    [[ "$DOMAIN" == "$want" ]] || die "主機層設定的網域是 $DOMAIN（$HOST_CONF），不是這次轉換的 $want，已停止。"
    legacy_cert
    st_set host_setup
  fi
  load_host_conf
  [[ "$DOMAIN" == "$(st_get DOMAIN)" ]] || die "主機的網域 $DOMAIN（$HOST_CONF）與這次轉換的網域 $(st_get DOMAIN)（$SNAP/state）不同，已停止。"
  set_project "$P"
  # 3. 專案：帳號、程式、套件、資料夾
  load_project_conf
  NAME="${NAME:-$( [[ "$P" == cfxd ]] && echo "CFXD SLA" || echo "${P^^}")}"
  PROFILE=cfxd PROFILE_DIR=""   # v4 只有 CFXD 的日報格式
  REPO="${o_repo:-${REPO:-$(git -C "$LEGACY_DIR" remote get-url origin 2>/dev/null || echo "$HOST_REPO")}}"
  BRANCH="${o_branch:-${BRANCH:-$HOST_BRANCH}}"
  WORKERS="${WORKERS:-$(legacy_conf WORKERS)}"
  local la; la="$(legacy_conf ADMIN_USER)"; [[ -n "$la" && "$ADMIN_USER" == sysadmin ]] && ADMIN_USER="$la"
  # shellcheck disable=SC2034  # save_project_conf 以間接參照寫入
  MIGRATED_FROM="$LEGACY_DIR"
  NO_LEGACY_HOST="${MIG_NOLEG:-}"
  legacy_pick_hosts "$(legacy_conf HOST)"
  validate_project_conf
  alloc_port
  alloc_ip_port
  create_project_user
  FORCE_LDAP=1         # 轉換結果一律是本機登入（AUTH_MODE=ldap），改用入口登入是之後的步驟
  stop_project_units   # 上次未完成的轉換可能已啟動新服務：root 操作資料夾前先停止
  legacy_clone
  legacy_guard_script
  setup_code_perms
  setup_venv
  ensure_ocr_model
  setup_project_dirs_nodata
  # 4. 資料：instance 與備份搬移（硬連結保留）
  legacy_move_instance
  legacy_move_backups
  setup_project_dirs
  legacy_app_env
  save_project_conf
  tls_legacy_names   # 自簽憑證加入舊網址（主機層設定時還不知道舊網址）
  # 5. 資料庫：建立 → 結構 → 轉換 → 基本資料
  legacy_create_db
  legacy_convert
  legacy_park_db
  # 舊版的登入中工作階段不帶過來（轉換程式已清除；再確認一次，可重跑）
  psql_q "DELETE FROM user_session" "$P_DB" >/dev/null 2>&1 || true
  db_migrate
  init_admin   # 舊版已有本機緊急帳號時不變更
  if [[ "$(st_get RESET_BACKUP_SETTING)" == 1 ]] && ! st_done backup_setting_reset; then
    flask_p config-set backup_dir "" >/dev/null && st_set backup_setting_reset && info "備份位置改為預設 $P_BAK"
  fi
  # 6. nginx、服務、健檢
  write_project_nginx
  start_project_units
  wait_healthy
  st_set STATUS "done"
  st_set FINISHED "$(date '+%Y-%m-%d %H:%M:%S')"
  trap - EXIT
  echo
  echo "${G}${B}轉換完成${N}（$(( SECONDS - t0 )) 秒）"
  echo "  新網址：${B}https://$P_HOSTNAME/${N}$([[ -n "$LEGACY_HOSTS" ]] && echo "（舊網址 $LEGACY_HOSTS 自動轉過來）")$([[ "$NO_LEGACY_HOST" == 1 ]] && echo "（舊網址不保留：--no-legacy-host）")"
  [[ -n "$(ip_url_of "$P")" ]] && echo "  IP 備援入口（DNS 無法使用時）：$(ip_url_of "$P")/（平台入口安裝後從 https://$IP_ADDR/ 登入）"
  echo "  網域：$DOMAIN（$HOST_CONF；平台入口安裝後在 https://$DOMAIN/）"
  [[ -n "${ADMIN_PW:-}" ]] && echo "  舊版沒有本機緊急帳號，已建立：${B}$ADMIN_USER${N}  密碼：${B}$ADMIN_PW${N}（也存在 $P_ETC/.admin-initial-password）"
  echo "  轉換前快照：$SNAP（舊版設定、服務、資料庫副本）"
  echo "  舊版程式 $LEGACY_DIR 保留（scripts/dailyreport.sh 改為轉給 rallydrs，退回時還原）；確認新系統正常一段時間後可刪除（刪除後無法退回）。"
  echo "  有問題要退回舊版：sudo rallydrs rollback-legacy（轉換後在新系統的變更不會帶回）"
  echo
  echo "${B}接下來請確認${N}："
  echo "  [ ] DNS：$P_HOSTNAME、$DOMAIN（平台入口）與萬用紀錄 *.$DOMAIN 都指到這台主機$([[ -n "$LEGACY_HOSTS" ]] && echo "；舊網址 $LEGACY_HOSTS 的 DNS 繼續指到這台主機")"
  if [[ "$TLS" == custom ]] && cert_covers_domain "$TLS_CERT"; then
    echo "  [ ] 憑證：公司 CA 憑證（涵蓋 $DOMAIN 與 *.$DOMAIN）"
  elif [[ "$TLS" == custom ]]; then
    echo "  [ ] 憑證：沿用舊版的公司 CA 憑證（涵蓋 $P_HOSTNAME，但不包含 $DOMAIN 或 *.$DOMAIN）；安裝平台入口前換成涵蓋兩者的憑證：sudo rallydrs host-tls --cert <檔案> --key <檔案>"
  else
    echo "  [ ] 憑證：目前是自簽（瀏覽器第一次會警告）；正式使用請換成公司 CA 簽發、涵蓋 $DOMAIN 與 *.$DOMAIN 的憑證：sudo rallydrs host-tls --cert <檔案> --key <檔案>"
  fi
  echo "  [ ] 通知使用者新網址 https://$P_HOSTNAME/（書籤、捷徑與文件裡的連結都要改）"
  if [[ -n "$LEGACY_HOSTS" ]]; then
    local h
    for h in ${LEGACY_HOSTS//,/ }; do echo "  [ ] 舊網址 https://$h/ 會自動轉到新網址（301），過渡期間保留舊網址的 DNS（來自舊版 install.conf 的 HOST；不再使用時重跑 sudo rallydrs migrate-legacy --project $P --no-legacy-host）"; done
  fi
  echo "  [ ] 其他名稱（例如主機的完整網域名稱）連線會被拒絕、不會轉址：請使用者一律改用 https://$P_HOSTNAME/"
  if [[ "$NO_LEGACY_HOST" != 1 ]]; then
    echo "      （其他舊名稱可加到 $P_CONF 的 LEGACY_HOSTS，以逗號分隔，再執行 sudo rallydrs --project $P install）"
  fi
  if ip_on; then
    echo "  [ ] IP 備援入口（DNS 無法使用時）：$(ip_url_of "$P")/；平台入口安裝後 https://$IP_ADDR/ 是入口（自簽憑證，與網域的憑證分開）"
    ip_firewall_hint
  else
    echo "  [ ] IP 備援入口：沒有開啟（開啟：sudo rallydrs ip-access on [--ip <這台主機的 IPv4>]）"
  fi
  echo
  echo "${B}改用平台入口登入（v5.2.0，確認轉換結果正常後再做）${N}："
  echo "  1. sudo rallydrs host-setup"
  echo "  2. sudo rallydrs portal install --import-from $P --platform-group \"<平台管理員 AD 群組 DN>\""
  echo "  3. sudo rallydrs portal import --project $P --emergency-accounts --dry-run（確認後去掉 --dry-run；本機緊急帳號成為平台緊急帳號）"
  echo "  4. 以平台帳號登入 https://$DOMAIN/admin，確認帳號管理（$DOMAIN 的 DNS 要先指到這台主機）"
  echo "  5. sudo rallydrs --project $P portal-enable"
  echo "  6. sudo rallydrs doctor"
  echo "  （安裝平台入口後，要先 portal-disable 與 portal remove 才能用 rollback-legacy 退回舊版）"
  echo
  cmd_doctor || true
}

# 主機上的 rallydrs 指令可能是較早放上來的版本（例如舊版升級時安裝的那一份）：轉換前先從 Git 來源取得最新版，
# 有更新就改用最新版執行，轉換程式的修正不必等主機層設定才生效。從程式目錄執行（bootstrap）時本來就是最新版。
legacy_self_update() {  # legacy_self_update --repo 值 --branch 值 原本的參數…
  local repo="$1" branch="$2"; shift 2
  [[ "${RALLYDRS_SELF_UPDATED:-}" == 1 || -f "$SELF_SRC/deploy/rallydrs-web@.service" ]] && return 0
  load_host_conf
  if [[ ! -f "$HOST_CONF" ]]; then HOST_REPO="$(git -C "$LEGACY_DIR" remote get-url origin 2>/dev/null || echo "$DEFAULT_REPO")"; fi
  HOST_REPO="${repo:-$HOST_REPO}" HOST_BRANCH="${branch:-$HOST_BRANCH}"
  step "取得最新的 rallydrs 指令（$HOST_REPO $HOST_BRANCH）"
  if [[ -d "$HOST_SRC/.git" ]]; then
    git -C "$HOST_SRC" remote set-url origin "$HOST_REPO"
    if ! git -C "$HOST_SRC" fetch -q origin "$HOST_BRANCH" 2>/dev/null; then
      warn "無法連線到 $HOST_REPO，沿用目前的 rallydrs 指令"; return 0
    fi
    git -C "$HOST_SRC" checkout -q -B "$HOST_BRANCH" "origin/$HOST_BRANCH"
    git -C "$HOST_SRC" reset -q --hard "origin/$HOST_BRANCH"
  else
    install -d -m 755 "$OPT_BASE"
    git clone -q --branch "$HOST_BRANCH" "$HOST_REPO" "$HOST_SRC" 2>/dev/null \
      || { rm -rf "$HOST_SRC"; warn "無法從 $HOST_REPO 下載，沿用目前的 rallydrs 指令"; return 0; }
  fi
  if [[ -f "$HOST_SRC/scripts/rallydrs.sh" ]] && ! cmp -s "$HOST_SRC/scripts/rallydrs.sh" "$SELF"; then
    info "改用最新版 $(cat "$HOST_SRC/VERSION" 2>/dev/null || echo ?)（$(git -C "$HOST_SRC" rev-parse --short HEAD)）執行"
    RALLYDRS_SELF_UPDATED=1 exec bash "$HOST_SRC/scripts/rallydrs.sh" migrate-legacy --project "$P" "$@"
  fi
  info "已是最新版"
}

setup_project_dirs_nodata() {  # 搬移資料前：只建立上層資料夾（instance 與備份由搬移產生）
  install -d -m 755 "$ETC_BASE" "$LIB_BASE" "$BAK_BASE"
  install -d -o root -g "$P_USER" -m 750 "$P_ETC" "$P_LIB" "$P_STATE"
}

move_back() {  # move_back 新位置 舊位置 方式：退回時搬回（rsync 方式的舊位置原本就還在）
  local cur="$1" old="$2" mode="$3"
  case "$mode" in
    mv)
      # 舊位置在轉換後又被建立、裡面只有標記或鎖定檔（例如有程式以舊設定寫入過）：移除後照常搬回
      if [[ -d "$cur" && -d "$old" && -z "$(find "$old" -mindepth 1 -maxdepth 1 ! -name .rallydrs-project ! -name .lock -print -quit)" ]]; then
        rm -rf -- "$old"
      fi
      if [[ -d "$cur" && ! -e "$old" ]]; then mv "$cur" "$old"; info "$cur → $old"
      elif [[ -d "$cur" ]]; then warn "$old 與 $cur 都有檔案，沒有搬回：確認後把 $cur 的內容移到 $old（舊版使用 $old）"
      elif [[ -d "$old" ]]; then info "$old 已在原位"
      else warn "找不到 $cur，略過"; fi ;;
    rsync) info "$old 原本就保留（rsync 複製）；新位置 $cur 未刪除" ;;
  esac
}

# 退回時，轉換後產生的 v5 備份（pg_dump 格式）移到備份位置的子資料夾：舊版無法還原它們（會顯示「備份中沒有資料庫」），
# 留在原處會被舊版當成「最近一次備份」、計入保留份數而提早刪掉 v4 備份。同一個檔案系統內搬移，硬連結保留
legacy_park_v5_backups() {  # legacy_park_v5_backups 備份位置
  local root="$1" d dest="" n=0
  [[ -d "$root" ]] || return 0
  for d in "$root"/20*; do
    [[ -d "$d" && ! -L "$d" && -f "$d/database.dump" ]] || continue
    if [[ -z "$dest" ]]; then
      dest="$root/rallydrs-v5-$(date +%Y%m%d-%H%M%S)"
      install -d -m 700 "$dest"
      chown --reference="$root" "$dest"
    fi
    mv -- "$d" "$dest/"
    n=$((n + 1))
  done
  ((n)) && info "轉換後的 v5 備份 $n 份移到 $dest（舊版不能還原；再次轉換後可用 sudo rallydrs --project $P restore <備份資料夾> --other-install 還原）"
  return 0
}

cmd_rollback_legacy() {
  need_root
  lock_host
  load_host_conf
  if portal_installed; then
    die "這台主機已安裝平台入口，無法退回單一系統的舊版。先執行 sudo rallydrs --project ${P:-<專案>} portal-disable 與 sudo rallydrs portal remove"
  fi
  SNAP="$(find_snapshot "${P:-}")"
  [[ -n "$SNAP" ]] || die "找不到轉換快照（$LIB_BASE/_legacy-*），沒有可以退回的轉換。"
  set_project "$(st_get PROJECT)"
  local p others=()
  while read -r p; do [[ -n "$p" && "$p" != "$P" ]] && others+=("$p"); done < <(projects)
  ((${#others[@]})) && die "這台主機已有其他專案（${others[*]}），無法退回單一系統的舊版。"
  lock_project
  # 舊版的資料夾在轉換後又有了檔案（例如手動建立過 $LEGACY_DIR/instance/…）：資料搬不回去，舊版會用空的資料庫啟動。
  # 停止任何東西之前就停止，新系統照常執行
  local li="$LEGACY_DIR/instance" extra
  if [[ "$(st_get moved_instance)" == mv && -d "$P_INST" && -e "$li" ]]; then
    extra="$(find "$li" -mindepth 1 -maxdepth 1 ! -name .rallydrs-project ! -name .lock -printf '%f ' 2>/dev/null | cut -c1-200 | sed 's/ *$//')"
    if [[ -n "$extra" || ! -d "$li" ]]; then
      die "舊版資料夾 $li 在轉換後又有了檔案（${extra:-不是資料夾}），資料無法搬回，沒有做任何變更（新系統照常執行）。"$'\n'"        確認那些檔案不需要後移走（例如 sudo mv $li $li.after-migrate），再重跑 sudo rallydrs rollback-legacy"
    fi
  fi
  echo "${B}退回舊版：專案 $P → $LEGACY_DIR${N}（快照 $SNAP）"
  warn "轉換後在新系統（PostgreSQL）的變更不會帶回舊版；新資料庫改名保留。"
  if [[ "${OPT_YES:-0}" != 1 ]]; then
    if { : < /dev/tty; } 2>/dev/null; then
      local ans
      read -r -p "    確定退回？輸入 yes 繼續：" ans < /dev/tty || ans=""
      [[ "$ans" == yes ]] || die "已取消"
    else
      die "非互動執行請加 --yes"
    fi
  fi
  step "停止並停用新服務"
  systemctl disable --now -q "$P_TARGET" "rallydrs-upgrade@$P.path" 2>/dev/null || true
  systemctl stop "${P_UNITS[@]}" 2>/dev/null || true
  if st_done db_created && [[ "$(psql_q "SELECT 1 FROM pg_database WHERE datname = '$P_DB'" 2>/dev/null)" == 1 ]]; then
    local keep
    keep="${P_DB}_rb_$(date +%Y%m%d%H%M%S)"
    terminate_backends
    pg_admin -c "ALTER DATABASE \"$P_DB\" RENAME TO \"$keep\""
    info "新資料庫改名為 $keep（保留，不再使用時 sudo -u postgres dropdb $keep）"
  fi
  step "nginx"
  if [[ -e "$P_NGINX" ]]; then mv -f "$P_NGINX" "$SNAP/nginx/rallydrs-$P.conf.rolledback"; fi
  rm -f "$NGINX_DIR/sites-enabled/rallydrs-$P.conf" "$NGINX_DIR/sites-enabled/$(basename "$HOST_NGINX")"
  [[ "$(st_get LEGACY_NGINX_ENABLED)" == 1 && -f "$NGINX_DIR/sites-available/dailyreport" ]] \
    && ln -sfn "$NGINX_DIR/sites-available/dailyreport" "$NGINX_DIR/sites-enabled/dailyreport"
  step "資料搬回"
  local rel f
  rel="$(st_get LEGACY_DB_REL)"
  if st_done parked_db && [[ -n "$rel" ]]; then
    for f in "$rel" "$rel-wal" "$rel-shm" "$rel-journal"; do
      [[ -e "$SNAP/parked/$f" ]] || continue
      if [[ "$(st_get moved_instance)" == mv ]]; then
        if [[ -d "$P_INST" ]]; then mv "$SNAP/parked/$f" "$P_INST/$f"; else mv "$SNAP/parked/$f" "$LEGACY_DIR/instance/$f"; fi
      fi
    done
  fi
  st_done moved_instance && move_back "$P_INST" "$LEGACY_DIR/instance" "$(st_get moved_instance)"
  if [[ -d "$LEGACY_DIR/instance" ]]; then
    chown -hR "$(st_get LEGACY_INST_OWNER)" "$LEGACY_DIR/instance"
    if [[ -n "$(st_get LEGACY_INST_MODE)" ]]; then chmod "$(st_get LEGACY_INST_MODE)" "$LEGACY_DIR/instance"; fi
  fi
  local broot bowner
  broot="$(st_get LEGACY_BACKUP_ROOT)"; bowner="$(st_get LEGACY_BACKUP_OWNER)"
  case "$(st_get moved_backups)" in
    mv|rsync) move_back "$P_BAK" "$broot" "$(st_get moved_backups)"
              [[ -d "$broot" && -n "$bowner" ]] && chown -hR "$bowner" "$broot" ;;
  esac
  if [[ "$(st_get CUSTOM_BACKUP_CHOWN)" == 1 && -d "$broot" && -n "$bowner" ]]; then chown -hR "$bowner" "$broot" || true; fi
  legacy_park_v5_backups "$broot"
  legacy_set_aside_partial_backups "$broot"
  if st_done legacy_script_guarded && [[ -f "$SNAP/legacy-dailyreport.sh" ]]; then
    cp -p "$SNAP/legacy-dailyreport.sh" "$LEGACY_DIR/scripts/dailyreport.sh"
    info "$LEGACY_DIR/scripts/dailyreport.sh 還原為舊版的腳本"
  fi
  step "啟動舊版服務"
  systemctl daemon-reload
  local u en
  en="$(st_get LEGACY_ENABLED)"
  for u in $en; do systemctl enable -q "$u" 2>/dev/null || true; done
  for u in $en; do systemctl start "$u" 2>/dev/null || warn "$u 無法啟動"; done
  if nginx_apply; then info "nginx 已改回舊版站台"; else warn "nginx 設定有錯誤：sudo nginx -t"; fi
  local i ok=0
  for i in $(seq 1 60); do
    curl --noproxy "*" -fsS -m 3 "http://127.0.0.1:$LEGACY_PORT/healthz" 2>/dev/null | grep -q '"ok"' && { ok=1; break; }
    sleep 1
  done
  st_set STATUS rolledback
  st_set ROLLED_BACK "$(date '+%Y-%m-%d %H:%M:%S')"
  if [[ $ok == 1 ]]; then echo "${G}${B}已退回舊版${N}：$LEGACY_DIR（127.0.0.1:$LEGACY_PORT 回應正常）"
  else warn "舊版網頁服務 60 秒內沒有回應：sudo journalctl -u dailyreport -n 50"; fi
  info "新系統的程式 $P_CODE 與設定 $P_ETC 保留；要再轉換時重跑 sudo rallydrs migrate-legacy --project $P（網域沿用 $DOMAIN；要換網域加 --domain <網域>）"
}

# ---------------------------------------------------------------- main

usage() { sed -n '2,/^set -euo pipefail/p' "$SELF" | sed '$d' | sed 's/^# \{0,1\}//'; }

PORTAL_SELF_CMDS="install upgrade web-upgrade _post_upgrade backup restore restart status doctor check flask rescue-link platform-admin stop start remove"

main_portal() {  # rallydrs portal <指令>（--project 是 enroll / rotate-key / import 的對象專案）
  local sub="${1:-}"
  shift || true
  load_host_conf
  case "$sub" in
    ""|-h|--help|help) usage; return 0 ;;
    enroll) cmd_portal_enroll "$@"; return ;;
    rotate-key) cmd_portal_rotate_key "$@"; return ;;
    import) cmd_portal_import "$@"; return ;;
  esac
  [[ " $PORTAL_SELF_CMDS " == *" $sub "* ]] || die "rallydrs portal 不認得的指令 $sub（rallydrs --help 查看說明）"
  [[ -z "${PORTAL_TARGET:-}" || "$sub" == flask ]] || die "rallydrs portal $sub 不需要 --project"
  ALLOW_PORTAL=1
  export ALLOW_PORTAL
  set_project "$PORTAL_CODE"
  case "$sub" in
    stop) cmd_portal_stop ;;
    start) cmd_portal_start ;;
    remove) cmd_portal_remove "$@" ;;
    *) run_instance_cmd "$sub" "$@" ;;
  esac
}

run_instance_cmd() {  # run_instance_cmd <指令> 參數…：專案或平台入口（已 set_project）
  local cmd="$1"
  shift
  case "$cmd" in
    install) if is_portal_p; then cmd_portal_install "$@"; else cmd_install "$@"; fi ;;
    upgrade) cmd_upgrade "$@" ;;
    _post_upgrade) cmd_post_upgrade ;;
    web-upgrade) cmd_web_upgrade ;;
    backup) cmd_backup "$@" ;;
    restore) cmd_restore "$@" ;;
    restart) cmd_restart ;;
    status) cmd_status ;;
    doctor|check) need_root; cmd_doctor ;;
    flask) need_root; need_project; flask_p "$@" ;;
    rescue-link) cmd_rescue_link "$@" ;;
    platform-admin) cmd_platform_admin "$@" ;;
    template) is_portal_p && die "平台入口沒有 CheckList 範本"; cmd_template "$@" ;;
    profile) is_portal_p && die "平台入口沒有文件格式設定檔"; cmd_profile "$@" ;;
    pdf-verify) is_portal_p && die "平台入口沒有日報 PDF"; cmd_pdf_verify "$@" ;;
    portal-enable) cmd_portal_enable "$@" ;;
    portal-disable) cmd_portal_disable "$@" ;;
    *) die "不認得的指令 $cmd（rallydrs --help 查看說明）" ;;
  esac
}

# 需要一個值的選項（與 scripts/bootstrap.sh 相同）：指令前面的選項連同它的值一起交給指令，值不會被當成指令
VALUE_OPTS="--domain --repo --branch --ntp --name --profile --profile-dir --port --workers --admin-user --ldap-url --ad-domain
 --base-dn --required-group --template --platform-group --import-from --cert --key --days --user --minutes --base --candidate
 --cand --since --limit --ip"

main() {
  local cmd="" args=() proj="" pre=()
  while (($#)); do
    case "$1" in
      --project|-p) [[ $# -ge 2 ]] || die "--project 需要專案代號"; proj="$2"; shift 2; continue ;;
      --project=*) proj="${1#*=}"; shift; continue ;;
      --yes|-y) OPT_YES=1; shift; continue ;;
    esac
    if [[ -z "$cmd" ]]; then
      # 指令前面的選項（例如 rallydrs --domain <網域> migrate-legacy --project cfxd）：放到指令的參數最前面
      if [[ "$1" == --* && "$1" != --help ]]; then
        if [[ " ${VALUE_OPTS//$'\n'/ } " == *" $1 "* && $# -ge 2 ]]; then pre+=("$1" "$2"); shift 2; else pre+=("$1"); shift; fi
        continue
      fi
      cmd="$1"; shift
      if [[ "$cmd" == flask ]]; then args=("$@"); break; fi
      # rallydrs portal flask …：flask 的參數原樣交給 flask（例如 grant-admin --project <p>）
      if [[ "$cmd" == portal && "${1:-}" == flask ]]; then args=("$@"); break; fi
      continue
    fi
    args+=("$1"); shift
  done
  if [[ "$cmd" == portal && ${#pre[@]} -gt 0 && ${#args[@]} -gt 0 ]]; then args=("${args[0]}" "${pre[@]}" "${args[@]:1}")  # portal <子指令> 選項…
  else args=("${pre[@]}" "${args[@]}"); fi
  P=""
  case "$cmd" in
    ""|-h|--help|help) usage; return 0 ;;
    portal) PORTAL_TARGET="$proj"; main_portal "${args[@]}"; return ;;
    host-setup) cmd_host_setup "${args[@]}"; return ;;
    host-tls) cmd_host_tls "${args[@]}"; return ;;
    ip-access) cmd_ip_access "${args[@]}"; return ;;
    list) cmd_list; return ;;
    audit-reconcile) PORTAL_TARGET="$proj"; cmd_audit_reconcile "${args[@]}"; return ;;
    rollback-legacy) [[ -n "$proj" ]] && P="$proj"; cmd_rollback_legacy; return ;;
    migrate-legacy) [[ -n "$proj" ]] || die "用法：rallydrs migrate-legacy --project cfxd [--domain <網域>] [--repo <Git 來源>] [--branch <分支>] [--skip-dns-check]"; P="$proj"; cmd_migrate_legacy "${args[@]}"; return ;;
  esac
  # 服務範本（rallydrs-upgrade@portal）與升級交接以 --project portal 呼叫：只接受入口本身的指令
  if [[ "$proj" == "$PORTAL_CODE" ]]; then
    [[ " $PORTAL_SELF_CMDS " == *" $cmd "* ]] || die "portal 是平台入口：sudo rallydrs portal <指令>（rallydrs --help 查看說明）"
    ALLOW_PORTAL=1
    export ALLOW_PORTAL
  fi
  case "$cmd" in
    doctor|check) need_root; [[ -n "$proj" ]] && { load_host_conf; set_project "$proj"; }; cmd_doctor; return ;;
  esac
  [[ -n "$proj" ]] || die "指令 $cmd 需要 --project <專案代號>（這台主機的專案：$(projects | tr '\n' ' ')）"
  load_host_conf
  set_project "$proj"
  case "$cmd" in
    stop|start|remove) is_portal_p || die "不認得的指令 $cmd（rallydrs --help 查看說明）"; main_portal "$cmd" "${args[@]}" ;;
    *) run_instance_cmd "$cmd" "${args[@]}" ;;
  esac
}

# 測試（tests/test_host_script.py）以 source 載入函式，不執行 main
[[ "${BASH_SOURCE[0]}" == "$0" ]] || return 0

main "$@"
exit $?
