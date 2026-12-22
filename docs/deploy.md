# Rally_DailyReportSys 主機部署與維運（v5）

v5.0.0 起，一台主機可以放多個專案（例如 `cfxd`、`te`）。每個專案是完全獨立的系統，只共用主機、nginx 與 PostgreSQL 服務本身。
v5.2.0 起，所有專案共用**平台入口** `https://drs.rallytech.com.tw/`：一次登入、一份帳號清單（各專案的角色由平台管理員在入口設定），
入口的設計、信任模型與進入票協定見 [portal.md](portal.md)。

**網域**：本文件以預設網域 `drs.rallytech.com.tw` 舉例。網域是主機層設定（`/etc/rallydrs/host.conf` 的 `DOMAIN`），
第一次設定時以 `--domain` 指定（`host-setup`、一行安裝的 `install`、`portal install`、`migrate-legacy` 都接受），
例如公司 AD 的 DNS 區域下的 `--domain drs.ad.example.internal`：平台入口是 `https://drs.ad.example.internal/`、
專案是 `https://cfxd.drs.ad.example.internal/`，DNS 要有 `drs.ad.example.internal` 與 `*.drs.ad.example.internal`。
網域轉成小寫、去掉結尾的點、逐段檢查；已有專案或平台入口後不能再變更。所有網址（`app.env` 的 `PUBLIC_URL`、`DR_PORTAL_URL`、
入口的 `DR_PORTAL_DOMAIN`、入口登記資料、nginx、自簽憑證、入口頁的說明）都依這個網域產生，`rallydrs doctor` 檢查它們是否一致。

| 項目 | 每個專案 `<p>` 各自一份 |
|---|---|
| 網址 | `https://<p>.drs.rallytech.com.tw/`（平台入口 `https://drs.rallytech.com.tw/` 不含任何專案資料） |
| 系統帳號 | `rallydrs_<p>`（服務以這個帳號執行，讀不到其他專案的檔案） |
| 程式 | `/opt/rallydrs/<p>`（root 擁有，含自己的 `.venv`） |
| 設定 | `/etc/rallydrs/<p>/app.env`（640 root:rallydrs_<p>，含 SECRET_KEY）、`install.conf`（600，連接埠、記憶體上限等） |
| 文件格式設定檔 | 內建（`app/profile/builtin/<代號>/`，例如 `cfxd`）或客戶自有的 `/etc/rallydrs/<p>/profile/`（root:rallydrs_<p>，0750 / 0640，會一起備份），見 [profiles.md](profiles.md) |
| 資料 | `/var/lib/rallydrs/<p>/instance`（700） |
| 備份 | `/var/backups/rallydrs/<p>`（700；備份內記錄專案代號與系統實例，不會還原到別的專案） |
| 資料庫 | PostgreSQL 資料庫與角色 `rallydrs_<p>`（peer 驗證，`REVOKE CONNECT … FROM PUBLIC`，C 定序） |
| 服務 | `rallydrs@<p>.target` → `rallydrs-web@<p>`、`-ocr@<p>`、`-ai@<p>`、`-maint@<p>`；網頁升級 `rallydrs-upgrade@<p>.path` |
| nginx | `/etc/nginx/sites-available/rallydrs-<p>.conf`（600 root；自己的登入限流區 `rallydrs_<p>_login`、沒有本專案 cookie 的請求的防洪限流區 `rallydrs_<p>_anon`（每個來源每分鐘 120 次）與帶 cookie 的請求的 `rallydrs_<p>_ck`（每個來源每分鐘 1800 次）、自己的 HTTP 轉 HTTPS；靜態檔與 `/healthz` 由網頁服務回應，與 `AUTH_MODE` 無關；有版本參數的靜態檔與 `vendor/` 套件由瀏覽器快取 7 天，之後的頁面不再經過網頁服務） |
| 網頁服務 | gunicorn 聽 `127.0.0.1:<連接埠>`，只接受 nginx 帶著這個專案代理權杖（app.env 的 `DR_PROXY_TOKEN`）的請求：主機上其他帳號（包括其他專案的服務帳號）直接連線一律 403，不能繞過 nginx 限速或偽造來源 IP |
| 外部服務 | Microsoft 365 寄信 / SharePoint、Teams、AI 金鑰都在各專案自己的系統設定頁設定，不共用 |
| 登入（v5.2.0） | `app.env` 的 `AUTH_MODE`：`portal` = 從平台入口進入（`DR_PORTAL_URL`、`DR_PORTAL_PUBKEY_FILE=/etc/rallydrs/<p>/portal.pub`、`DR_PORTAL_SOCKET`）；`ldap` = 專案自己的登入（v5.1.0 的方式，切換前與退回時使用） |

主機層（所有專案共用，只有主機管理員以 root 執行）：`/etc/rallydrs/host.conf`、憑證 `/etc/rallydrs/tls/`、
預設站台 `/etc/nginx/sites-available/00-rallydrs-host.conf`（其他網域的名稱一律拒絕：HTTP 444；HTTPS 在 IP 備援入口關閉時拒絕交握，
開啟時（預設）先以 IP 的自簽憑證完成交握再斷線（444）；直接用這台主機的 IP 連線時是「IP 備援入口」（見下方，平常開著；
關閉時與其他名稱一樣拒絕：沒有 SNI 的 HTTPS 拒絕交握）；
`*.drs.rallytech.com.tw` 中不是專案也不是入口的名稱（打錯的專案代號）完成 HTTPS 後轉到入口的 `/login`（`/admin` 開頭到 `/admin`）
並記錄在 `/var/log/rallydrs/unknown-host.log`，見下方「未知子網域紀錄」；平台入口沒有安裝或已停止時，
`drs.rallytech.com.tw` 顯示靜態頁）、主機層程式來源 `/opt/rallydrs/_src`、`/usr/local/sbin/rallydrs` 指令、
系統群組 `rallydrs_portalc`（沒有成員；專案的網頁與維護服務以 `SupplementaryGroups=` 取得連到入口內部 API 的權限，寫在每個專案的 drop-in `40-rallydrs-portal-client.conf`，不在服務範本）。

### 平台入口（instance `portal`）

入口與專案用同一套程式，安裝成一個名為 `portal` 的執行個體（`DR_KIND=portal`），有自己的帳號、資料庫與程式目錄：

| 項目 | 平台入口 |
|---|---|
| 網址 | `https://drs.rallytech.com.tw/`（nginx `sites-available/01-rallydrs-portal.conf`，600 root；入口停止時 502/503/504 顯示 `/var/www/rallydrs-portal/index.html`） |
| 系統帳號 / 資料庫 | `rallydrs_portal`（與專案相同的隔離：peer 驗證、撤銷 PUBLIC 連線；不在任何專案的群組裡） |
| 程式 | `/opt/rallydrs/portal`（自己的 git 與 `.venv`，與專案分開升級） |
| 設定 | `/etc/rallydrs/portal/`（750 root:rallydrs_portal）：`app.env`（`DR_KIND=portal`、`DR_PORTAL_DOMAIN`、`DR_PORTAL_KEYS_DIR`、`DR_PORTAL_REGISTRY_DIR`、`DR_PORTAL_SOCKET`、`AUTH_MODE=ldap`）、`install.conf`（`KIND=portal`） |
| 進入票金鑰 | `/etc/rallydrs/portal/keys/<p>/<kid>.key` 與 `active`（640 root:rallydrs_portal）；專案的公鑰 `/etc/rallydrs/<p>/portal.pub`（640 root:rallydrs_<p>）。都不在備份裡 |
| 專案登記 | `/etc/rallydrs/portal/projects.d/<p>.json`（640 root:rallydrs_portal；root 以 `flask portal-info` 產生，網址由 root 決定） |
| 資料、備份 | `/var/lib/rallydrs/portal/`、`/var/backups/rallydrs/portal`（與專案相同的格式；備份不含金鑰） |
| 服務 | `rallydrs@portal.target` → `rallydrs-web@portal`、`rallydrs-maint@portal`（OCR、AI 遮蔽）；`rallydrs-portal-api.service`（內部 API，只聽 `/run/rallydrs-portal/portal.sock`，讀不到金鑰）；網頁升級 `rallydrs-upgrade@portal.path`；HTTPS 憑證上傳 `rallydrs-tls.path`（只在入口主機啟用） |
| socket 資料夾 | `/run/rallydrs-portal`（750 rallydrs_portal:rallydrs_portalc，`/etc/tmpfiles.d/rallydrs-portal.conf` 開機時建立） |

### 隔離（v5.2.0）

| 帳號 ↓ / 對象 → | 專案 p 的 app.env | 專案 p 的資料庫 | 其他專案 | p 的 portal.pub | 入口 app.env | 入口 keys/ | 入口資料庫 | 入口 socket | projects.d |
|---|---|---|---|---|---|---|---|---|---|
| root | 讀寫 | 經 postgres | 讀寫 | 讀寫 | 讀寫 | 讀寫 | 經 postgres | 以專案帳號測試 | 讀寫 |
| `rallydrs_<p>` 網頁、維護 | 讀 | 讀寫 | – | 讀 | – | – | – | 連線（依 uid 限定範圍） | – |
| `rallydrs_<p>` OCR、AI | 讀 | 讀寫 | – | 讀 | – | – | – | –（沒有群組） | – |
| `rallydrs_portal` 網頁、維護 | – | – | – | – | 讀 | 讀 | 讀寫 | – | 讀 |
| `rallydrs_portal` 內部 API | – | – | – | – | 讀 | –（`InaccessiblePaths=`） | 讀寫 | 提供 | 讀 |
| 主機上其他帳號 | – | – | – | – | – | – | – | –（資料夾擋住） | – |

`sudo rallydrs doctor` 的主機與入口段落逐項檢查這張表（群組成員、`has_database_privilege` 兩個方向、檔案權限、
專案目錄下不能有私鑰、socket 以專案帳號可以連、以 `nobody` 必須被拒絕）。

## 安裝

順序：`host-setup` → `portal install` → 專案 `install`。全新主機一行完成（三步依序自動執行）：

```bash
curl -fsSL https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh \
  | sudo bash -s -- --project cfxd install
```

平台入口還沒有安裝時，專案的 `install` 先執行 `rallydrs portal install`（詢問平台緊急帳號與密碼；`--no-prompt` 時產生隨機密碼，
只顯示一次並存在 `/etc/rallydrs/portal/.admin-initial-password`，600）。分開執行時：

```bash
sudo rallydrs host-setup
sudo rallydrs portal install --platform-group "CN=<群組>,OU=Groups,DC=example,DC=com" \
     --ldap-url ldaps://dc01.example.internal:636 --ad-domain example.internal --base-dn "DC=example,DC=internal"
sudo rallydrs --project cfxd install --name "CFXD SLA"
```

- 新安裝的專案直接使用入口登入（`AUTH_MODE=portal`），安裝時產生金鑰與登記資料；完成後到 `https://drs.rallytech.com.tw/admin`
  以平台帳號登入，在「帳號管理」授權這個專案的使用者（至少指派一位系統管理員）。
- AD 設定、允許登入的群組、登入安全與緊急帳號都在入口（`--ldap-url`、`--ad-domain`、`--base-dn`、`--required-group`、`--admin-user`
  是 `portal install` 的選項；入口已安裝時給專案 `install` 會被拒絕「已移到入口」）。
- `--platform-group` 可省略（只有平台緊急帳號能管理入口，健康檢查列為注意），之後在入口後台「AD 驗證」設定。群組 DN 不要寫進 repo。
- 平台管理員有三種來源：平台緊急帳號、平台管理員群組（AD，每次 AD 登入重新判斷）、個別指定的 AD 帳號（群組的判斷不會清除）。
  沒有設定群組時，用平台緊急帳號登入入口後台 → 帳號管理 → 開啟 IT 人員的 AD 帳號 →「設為平台管理員」，或在主機執行
  `sudo rallydrs portal platform-admin add <帳號>`（帳號不存在時預先建立）。說明見 [portal.md](portal.md)「平台管理員」。

同一台主機再加一個專案（連接埠從 8101 起自動分配，不重複）：

```bash
sudo rallydrs --project te install --name "TotalEnergies" --profile te --profile-dir /root/te-profile
```

`--profile` 指定文件格式設定檔：省略時用與專案同名的內建設定檔（`cfxd` 專案就是 `cfxd`），沒有同名的內建設定檔時停止並說明。
客戶自有（不公開）的設定檔加 `--profile-dir <目錄>`：只複製其中的 `.toml` 與 `.json` 到 `/etc/rallydrs/<p>/profile/`，
以服務帳號檢查通過後才停止服務、換檔；有錯誤時停止，不做任何變更。設定檔寫在 `install.conf`（`PROFILE`、`PROFILE_DIR`）
與 `app.env`（`DR_PROFILE`、`DR_PROFILE_DIR`），之後的 `install`、`upgrade` 沿用。

DNS：`drs.rallytech.com.tw` 與 `*.drs.rallytech.com.tw` 指向這台主機。安裝新專案前會先查 `<p>.drs.rallytech.com.tw`
（`getent ahosts`，還沒做任何變更前）：完全查不到就停止，避免裝好後使用者連不到；查到的位址都不是這台主機的
（不是本機介面位址、127.0.0.0/8、::1）只提醒，可能經過 NAT 或負載平衡器。已安裝的專案重跑 `install` 時只提醒。
確定要先安裝、之後再設定 DNS：加 `--skip-dns-check`。

憑證預設自簽（涵蓋 `drs.rallytech.com.tw`（平台入口）、`*.drs.rallytech.com.tw`，以及每個專案 `install.conf` 的 `LEGACY_HOSTS` 舊網址；
專案加入新的舊網址時自動重新產生自簽憑證，公司 CA 憑證不會變更，不包含舊網址時只提醒）。公司 CA 簽發的萬用憑證：

```bash
sudo rallydrs host-tls --cert wildcard.pem --key wildcard.key   # 檢查配對、期限、涵蓋入口、每個專案網址與 *.網域；只有 CA 憑證才加 HSTS
sudo rallydrs host-tls --self-signed                             # 改回自簽
```

憑證必須涵蓋 `*.drs.rallytech.com.tw`：未知子網域（打錯的專案代號）也要完成 HTTPS 才能轉到入口並記錄。
不涵蓋時 `host-tls` 拒絕「憑證必須涵蓋 *.drs.rallytech.com.tw（未知子網域也要完成 HTTPS 後導向入口）」，確定不需要時加
`--allow-no-wildcard`（健康檢查「憑證涵蓋未知子網域」列為注意）；入口後台的憑證上傳一律檢查，沒有例外。
萬用憑證只涵蓋一層：`a.b.drs.rallytech.com.tw` 一樣會轉到入口，但瀏覽器會先出現憑證警告。

入口已安裝時，憑證一定要涵蓋 `drs.rallytech.com.tw`（不涵蓋時拒絕，`--force` 例外）。平台管理員也可以在入口後台「HTTPS 憑證」上傳：
入口檢查格式、配對、期限與涵蓋的網址後寫入要求檔，`rallydrs-tls.path` 以 root 執行 `rallydrs host-tls --from-request`
（同樣的檢查、`nginx -t` 失敗自動還原、舊憑證保留為 `.previous`），結果顯示在同一頁並記入入口的稽核紀錄。專案的 HTTPS 憑證分頁維持唯讀。

## 日常指令

```bash
sudo rallydrs list                              # 這台主機的專案、網址、連接埠、狀態
sudo rallydrs doctor                            # 主機與所有專案的健康檢查（--project <p> 只檢查一個）
sudo rallydrs --project <p> upgrade             # 備份 → 更新程式 → 套件 → flask db upgrade + flask seed → 重啟 → 健檢
sudo rallydrs --project <p> backup | restore <備份> | restart | status | template <xlsx>
sudo rallydrs --project <p> flask <指令…>         # 以專案帳號執行 flask（例如 doctor-json；本機登入的專案：create-admin）
sudo rallydrs --project <p> profile show         # 文件格式設定檔（代號、版本、sha256、資料庫綁定）
sudo rallydrs --project <p> pdf-verify           # 升級前比對新舊程式產生的正式 PDF（見下方「升級前的 PDF 比對」）
sudo rallydrs host-setup                        # 重新套用主機層設定（套件、PostgreSQL、nginx、群組、時間同步、IP 備援入口）
sudo rallydrs ip-access status | on [--ip <IPv4>|auto] | off   # IP 備援入口（DNS 無法使用時，見下方）
sudo rallydrs audit-reconcile [--days 7]        # 比對每個專案接受的進入票都由入口發出（不一致時結束代碼 1）
```

平台入口（`--project` 是 enroll / rotate-key / import 的對象專案）：

```bash
sudo rallydrs portal install [選項]                       # 安裝或重新套用（可重跑；資料、金鑰與密碼不變）
sudo rallydrs portal upgrade | backup | restore <備份> | restart | status | doctor
sudo rallydrs portal flask <指令…>                         # 例如 flask create-admin --username <帳號>（平台緊急帳號、重設密碼）
sudo rallydrs portal import --project <p> [--dry-run] [--overwrite] [--emergency-accounts]   # 專案的帳號與角色匯入入口
sudo rallydrs portal enroll --project <p> | --all          # 專案的進入票金鑰與登記資料（安裝時自動做）
sudo rallydrs portal rotate-key --project <p> | --all      # 更換進入票金鑰（不必重新啟動，約 2 分鐘）
sudo rallydrs portal stop | start                          # 暫停入口（drs. 顯示靜態替代頁）/ 恢復
sudo rallydrs portal remove [--purge] [--yes]              # 移除入口（所有專案都已退回本機登入時）
sudo rallydrs portal rescue-link [--user U] [--admin]      # 入口的一次性救援連結
sudo rallydrs portal platform-admin add <帳號> | remove <帳號> | list   # 個別指定的平台管理員（AD 帳號）與清單
# 從 v5.5.0 以前升級時：rallydrs portal upgrade 只更新程式，主機上的 rallydrs 指令要再執行 sudo rallydrs host-setup 才認得 platform-admin
sudo rallydrs --project <p> portal-enable | portal-disable # 專案改用入口登入 / 退回本機登入
sudo rallydrs --project <p> rescue-link [--user U] [--admin] [--minutes N]   # 專案的一次性救援連結（預設 10 分鐘，最多 60）
```

- 鎖的順序：主機 → 入口 → 專案。`enroll` 與 `rotate-key` 只鎖目標專案（只寫它自己的檔案，tmp + mv；入口依修改時間重新讀取）。
- 入口的網頁升級（入口後台「版本紀錄」）與專案相同，只升級入口；升級時入口網站重新啟動的幾秒內 nginx 顯示替代頁，
  專案的使用者在寬限時間內不受影響。**先升級入口，再升級專案**：升級後兩邊沒有共同的進入票版本時，`_post_upgrade` 自動退回原本的程式
  （「入口版本太舊，請先 sudo rallydrs portal upgrade」）。

- 網頁「升級」按鈕：要求檔 `instance/upgrade_request/request.json` 由 `rallydrs-upgrade@<p>.path` 觸發，
  以 root 執行 `rallydrs --project <p> web-upgrade`；進度與記錄寫在 `/var/lib/rallydrs/<p>/upgrade/`（status.json、upgrade.log）。
  只會動到這個專案的程式、資料庫結構、服務與 nginx 檔；主機層的變更只在 `host-setup` 執行（主機層鎖）。
- 記憶體 / CPU 上限：`/etc/rallydrs/<p>/install.conf` 的 `MEM_WEB`（預設 1G）、`MEM_OCR`（1536M）、`MEM_AI`（512M）、
  `MEM_MAINT`（2G）與 `CPU_*`（預設不限制），修改後重跑 `rallydrs --project <p> install`。

## 文件格式設定檔

格式與鍵值見 [profiles.md](profiles.md)。主機指令：

```bash
sudo rallydrs --project <p> profile show                       # 目前的設定檔與資料庫綁定（JSON）
sudo rallydrs --project <p> profile check <目錄>                # 只檢查，不變更任何東西（專案尚未安裝也可以）
sudo rallydrs --project <p> profile install <目錄>              # 更新客戶自有的設定檔（同一個代號）：檢查 → 停止服務 → 換檔 → 重新啟動
sudo rallydrs --project <p> profile adopt --profile <代號> [--profile-dir <目錄>]
                                                                # 還沒有任何日報時改用另一個設定檔（會詢問；--yes 不詢問）
```

- 資料庫記錄所屬的設定檔（`app_setting` 的 `profile_id`），與載入的設定檔不同時服務拒絕啟動；
  `install` 要換成不同的設定檔時，在停止服務之前就停止並說明。已有日報的專案不能更換設定檔。
- `profile adopt` 刪除檢查項目與截圖章節，改寫入新設定檔的主檔，並記錄在稽核紀錄；已有日報或讀不到資料庫時拒絕。
  `profile install` / `adopt` 在新設定檔無法載入或改寫失敗時，放回原本的設定檔目錄、app.env 與 install.conf 後重新啟動服務。
- **設定檔會改變 PDF 的內容**：修改後執行 `sudo rallydrs --project <p> pdf-verify --archive-only --limit 10`，
  確認已發出的正式 PDF 仍「相同」（不同的要確認是預期的變更）。
- 備份含外部設定檔（備份的 `profile/`）。`restore` 時 `/etc/rallydrs/<p>/profile/` 不存在就從備份放回；已存在時不覆蓋，
  與備份中的不同時提醒（要改用備份中的：`profile install <備份>/profile`）。還原其他設定檔的備份會被拒絕。
- 健康檢查的「文件格式設定檔」一項顯示代號、版本、sha256、來源與資料庫綁定，外部設定檔另外檢查權限。

## 升級前的 PDF 比對（pdf-verify）

```bash
sudo rallydrs --project <p> pdf-verify [--base <commit>] [--candidate <版本>] [--since YYYY-MM-DD] [--limit N | --all] [--archive-only] [--keep]
```

用目前部署的程式（`--base`，預設 `HEAD`）與新版（`--candidate`，預設 `origin/<分支>`，先 `git fetch`）在這台主機、
同一個資料庫、同一份 CheckList 範本與字型，重新產生已結案日報的正式 PDF（預設最新 30 份，`--all` 全部），正規化產生時間與檔案識別碼後逐位元比對：

- 兩版程式以 `git archive` 匯出到 `/var/tmp/rallydrs-verify-<p>-<時間>/`（700，專案帳號），以專案帳號、專案的 venv 與 `app.env` 執行
  新版的 `scripts/pdf_verify.py`；每份日報、每個版本各一個子程序，取得該版本的 PDF 產生鎖，不會與線上的產生重疊。
- 資料庫連線一律唯讀（任何寫入都會失敗並回報）；除了 `instance/pdf_render.lock` 只寫入暫存資料夾，結束時刪除（`--keep` 保留，內含正式 PDF，看完請刪除）。
- logo 一律用目前部署的路徑字串 `--assets-path /opt/rallydrs/<p>/app/pdf/assets`（PDF 以路徑字串命名圖片物件，否則每份與已發出的 PDF 比對都會不同）。
- 結果表：日期 / 文件編號 / 程式比對（相同、不同：第 n 頁起）/ 與已發出 PDF（相同、不同、內容已變更）。
  最後一行「新舊程式產生的 PDF：相同 N 份、不同 M 份；…」。結束代碼 0 = 全部相同、1 = 有不同、2 = 無法比對
  （例如兩版的 `requirements.txt` 或 `migrations/versions/` 不同，不能在同一個環境比對）。
- 「與已發出 PDF」只供參考（舊的 PDF 可能由更舊的版本、字型或範本產生）；「內容已變更」表示結案後範本或圖片被換過。
- `--archive-only`：只用一個版本（預設目前部署的）與已發出的正式 PDF 比對，例如升級後或修改設定檔後。

### v5.0.x → v5.1.0（CFXD）

v5.1.0 把 CFXD 的文件格式移到內建設定檔 `cfxd`，PDF 內容不變。升級步驟：

```bash
sudo rallydrs --project cfxd backup
# 1. 升級前（目前仍是 v5.0.x）比對：必須是「不同 0 份」
#    v5.0.x 的 rallydrs 指令還沒有 pdf-verify：用新版的指令執行（只讀，不會變更程式或資料）
sudo git -C /opt/rallydrs/cfxd fetch -q origin main
sudo git -C /opt/rallydrs/cfxd show origin/main:scripts/rallydrs.sh | sudo tee /root/rallydrs-next.sh > /dev/null
sudo bash /root/rallydrs-next.sh --project cfxd pdf-verify --candidate origin/main --all
# 2. 升級（install.conf 沒有 PROFILE：用內建的 cfxd，寫入 install.conf 與 app.env；flask seed 記錄資料庫綁定）
sudo rallydrs --project cfxd upgrade
# 3. 健康檢查：「文件格式設定檔  cfxd 1.0.0（…），內建；資料庫綁定相符」
sudo rallydrs --project cfxd doctor
# 4. 選擇性：升級後的程式與已發出的正式 PDF 比對（v5.0.x 在這台主機結案的應為「相同」）
sudo rallydrs --project cfxd pdf-verify --archive-only --limit 10
```

升級時新版先以新的 `app.env` 載入設定檔（`flask profile show`），失敗時程式退回原本的版本並重新啟動服務，資料庫不變。
預覽 PDF 的快取鍵含設定檔的 sha256，升級後每份預覽第一次開啟時重新產生一次。

### 不用 rallydrs 指令的比對（手動）

以 root 執行（`<p>` = 專案代號；`<舊>`、`<新>` = commit）：

```bash
W=/var/tmp/rallydrs-verify-<p>-$(date +%Y%m%d-%H%M%S)
install -d -o rallydrs_<p> -g rallydrs_<p> -m 700 $W
runuser -u rallydrs_<p> -- mkdir $W/base $W/cand
git -C /opt/rallydrs/<p> archive <舊> | runuser -u rallydrs_<p> -- tar -C $W/base -xf -
git -C /opt/rallydrs/<p> archive <新> | runuser -u rallydrs_<p> -- tar -C $W/cand -xf -
cd $W
set -a; . /etc/rallydrs/<p>/app.env; set +a     # 與服務相同的環境（值有引號或特殊字元時改用 rallydrs pdf-verify）
runuser -p -u rallydrs_<p> -- /opt/rallydrs/<p>/.venv/bin/python -I $W/cand/scripts/pdf_verify.py run \
  --base $W/base --cand $W/cand --out $W/out --assets-path /opt/rallydrs/<p>/app/pdf/assets --all
cd / && rm -rf $W
```

## v5.1.0 → v5.2.0（CFXD）：改用平台入口

升級程式本身不改變登入方式（專案維持 `AUTH_MODE=ldap`，與 v5.1.0 相同）；第 6 步才切換。每一步都可以停下來，隔天再繼續。

| 步驟 | 指令 | 使用者感受 | 復原 |
|---|---|---|---|
| 0 | `sudo rallydrs --project cfxd backup` | – | – |
| 1 | `sudo rallydrs host-setup`（由目前 v5.1.0 的指令執行：取得新的 `rallydrs` 指令、服務範本、內部 API 服務檔；CFXD 照常執行） | 無 | – |
| 2 | `sudo rallydrs --project cfxd upgrade`（或網頁「升級」）→ v5.2.0，仍是本機登入；建立 `rallydrs_portalc` 群組並寫入專案服務的 drop-in（`SupplementaryGroups=`），重新啟動時取得群組 | 短暫重新啟動 | 先用 v5.2.0 的程式降級資料庫，再換回 v5.1.0 的程式（見下方「退回」表的「專案程式退回 v5.1.0」；v5.1.0 的程式在 v5.2.0 的資料庫結構上不會啟動） |
| 3 | `sudo rallydrs portal install --import-from cfxd --platform-group "CN=<群組>,OU=Groups,DC=example,DC=com"`（AD 與登入安全設定經 root 的管線從專案帶入。一律建立平台緊急帳號 `platform-admin`（隨機密碼，只顯示一次，另存在 `/etc/rallydrs/portal/.admin-initial-password`）；互動執行時會詢問是否改成自己的帳號與密碼，直接按 Enter 沿用。之後第 4 步加 `--emergency-accounts` 時，專案原本的本機緊急帳號也成為平台緊急帳號，兩個都可以用） | `https://drs.rallytech.com.tw/` 顯示入口登入頁；CFXD 卡片顯示「此專案尚未改用入口登入」 | `sudo rallydrs portal stop` |
| 4 | `sudo rallydrs portal import --project cfxd --emergency-accounts --dry-run`，確認表格（特別是「新增：平台緊急帳號」的列）後去掉 `--dry-run` 再執行 | – | 授權可在入口修改 |
| 5 | 到 `https://drs.rallytech.com.tw/admin` 以平台帳號登入，檢查「帳號管理」 | – | – |
| 6 | `sudo rallydrs --project cfxd portal-enable` | 每個人從入口重新進入一次 | `portal-disable` |
| 7 | `sudo rallydrs doctor`；以 Edge 與 Chrome 確認（見下方清單）；通知使用者新的入口網址 | | |

**匯入規則**（`portal import`）：

| 專案的帳號 | 匯入入口後 |
|---|---|
| AD 帳號，角色不是訪客 | 入口帳號（平台帳號）+ CFXD 的授權（角色、系統管理員） |
| AD 帳號，訪客 | 入口帳號，沒有授權（等待開通） |
| 本機緊急帳號（有密碼、名稱沒有 `#`） | 只有加 `--emergency-accounts` 時：平台緊急帳號（同一個密碼雜湊；平台管理員，每個專案都是本機緊急帳號）。與入口既有的本機帳號同名：密碼相同就合併，不同就匯入為 `<名稱>-cfxd` 並列出。沒有加時略過並列出（專案自己的本機帳號留在專案，退回本機登入時使用）。只在第一次轉換時使用：之後的專案（例如 TE）由專案的系統管理員建立的本機帳號不應成為整個平台的管理員 |
| 已停用（`#停用`） | 略過 |
| 同名但 AD / 本機類型不同 | 略過並列出原因 |

可重跑（已存在的授權不變；`--overwrite` 改成專案目前的角色）。表格最後列出專案的系統管理員中不是平台管理員的人
（他們仍是 CFXD 的系統管理員，但不能管理入口；需要時加入平台管理員群組，或 `sudo rallydrs portal platform-admin add <帳號>`）。入口記「匯入帳號」，專案記一筆主機操作。

**`portal-enable` 先檢查，全部通過才切換**：入口網站正常、專案的金鑰已登記且公鑰相符、以專案帳號（加上 `rallydrs_portalc` 群組）
能連到內部 API、兩邊有共同的進入票版本、入口有人能管理這個專案（系統管理員授權或平台緊急帳號）、入口至少有一位平台管理員、
專案與入口的網址（`PUBLIC_URL`、`DR_PORTAL_URL`、入口的 `DR_PORTAL_DOMAIN`、登記資料的 url）都在 `host.conf` 的網域之下。
切換：`AUTH_MODE=portal` → 更新登記 → 重新啟動 → 清除所有登入中的工作階段 → 排入成員同步 → 健康檢查。

**第 7 步確認清單**：卡片進入；直接開專案的網址（深層連結，例如 `https://cfxd.drs.rallytech.com.tw/reports/1`）：
網址列停在 `https://drs.rallytech.com.tw/login`，登入後回到那一份日報；`/admin/…` 停在入口的 `/admin`，登入後回到原頁面；
打錯的專案網址（`https://xxx.drs.rallytech.com.tw/`）轉到入口登入頁，入口的稽核紀錄有「疑似異常連線」；
以後台身分進入與前台降級提示；全部登出（停在入口登入頁並顯示「已登出所有專案。」）；
刪除正式文件與下載備份前的確認身分；在入口變更角色後 2 秒內專案的權限跟著變；停用帳號；入口重新啟動時在寬限內仍可使用；
`rescue-link` 救援連結（確認頁有樣式；用過的連結轉到入口）。

`portal-enable` / `portal-disable` 只改 `app.env` 並重新啟動：專案的 nginx 設定與登入方式無關，不需要重新產生。
切換後第一次開專案網址的瀏覽器若有「登入標記」cookie，記「工作階段過期」而不是「疑似異常連線」。

### 退回

| 層級 | 指令 | 結果 |
|---|---|---|
| 一個專案回到本機登入 | `sudo rallydrs --project cfxd portal-disable` | `AUTH_MODE=ldap`、清除工作階段、入口卡片改連到專案原網址。角色維持最後一次同步的結果；切換前的本機帳號密碼與專案的「AD 驗證」設定恢復使用。**在入口變更的密碼與 AD 設定不會帶回專案**（指令會提醒） |
| 入口暫停對外 | `sudo rallydrs portal stop` | `drs.rallytech.com.tw` 顯示靜態替代頁；入口登入的專案在寬限時間後需要救援連結或 `portal-disable` |
| 移除入口 | `sudo rallydrs portal remove [--purge]` | 只有所有專案都已退回本機登入時可以；刪除金鑰與各專案的 `portal.pub`，`--purge` 另外刪除入口的資料庫、資料與程式（備份保留） |
| 專案程式退回 v5.1.0 | 只限本機登入（入口登入時先 `portal-disable`）：以目前 v5.2.0 的程式執行 `sudo rallydrs --project cfxd flask db downgrade v5_0_0_baseline`，再換回 v5.1.0 的程式。順序不能顛倒：v5.1.0 的程式只接受自己的資料庫版本，在 v5.2.0 的結構上拒絕啟動 | 資料庫回到 v5.1.0 的結構 |
| 程式從 v5.5.0 退回 v5.4.x | v5.5.0 的資料庫版本 `v5_5_0_platform_admin` 套用在入口與每一個專案，v5.4.x 的程式在這個結構上拒絕啟動。先記下個別指定的平台管理員（`sudo rallydrs portal platform-admin list`），再以目前 v5.5.0 的程式對入口與每個專案執行 `sudo rallydrs portal flask db downgrade v5_3_0_access_gate`、`sudo rallydrs --project <p> flask db downgrade v5_3_0_access_gate`，之後才換回 v5.4.x 的程式。順序不能顛倒 | 刪除 `user.platform_admin`：**個別指定的平台管理員全部取消**，入口只剩平台緊急帳號與平台管理員 AD 群組；沒有設定群組時只有平台緊急帳號能管理入口（退回前先設定群組，或之後用平台緊急帳號管理） |
| 程式從 v5.9.0 退回 v5.8.x | v5.9.0 的資料庫版本 `v5_9_0_tutorials` 套用在入口與每一個專案。以目前 v5.9.0 的程式對入口與每個專案執行 `sudo rallydrs portal flask db downgrade v5_5_0_platform_admin`、`sudo rallydrs --project <p> flask db downgrade v5_5_0_platform_admin`，之後才換回 v5.8.x 的程式 | 刪除 `tutorial_video` 與 `user.tutorial_seen_at`：教學影片的設定消失（`instance/tutorials/` 的檔案留著，再升級後要重新上傳） |
| 程式從 v5.10.0 退回 v5.9.x | v5.10.0 的資料庫版本 `v5_10_0_storage_samples` 套用在入口與每一個專案，v5.9.x 的程式在這個結構上拒絕啟動。以目前 v5.10.0 的程式對入口與每個專案執行 `sudo rallydrs portal flask db downgrade v5_9_0_tutorials`、`sudo rallydrs --project <p> flask db downgrade v5_9_0_tutorials`，之後才換回 v5.9.x 的程式 | 刪除 `storage_sample`（儲存空間每日取樣）：之後再升級會從頭累積，AI 分析的「預估剩餘時間」要再等 7 天才有數字 |
| 程式從 v5.11.0 退回 v5.10.x | v5.11.0 的資料庫版本 `v5_11_0_host_analysis` 套用在入口與每一個專案，v5.10.x 的程式在這個結構上拒絕啟動。以目前 v5.11.0 的程式對入口與每個專案執行 `sudo rallydrs portal flask db downgrade v5_10_0_storage_samples`、`sudo rallydrs --project <p> flask db downgrade v5_10_0_storage_samples`，之後才換回 v5.10.x 的程式 | 刪除 `host_analysis`（入口「主機分析」的歷次結果） |
| 程式從 v5.12.0 退回 v5.11.x | v5.12.0 的資料庫版本 `v5_12_0_screenshot_summary` 套用在入口與每一個專案，v5.11.x 的程式在這個結構上拒絕啟動。以目前 v5.12.0 的程式對入口與每個專案執行 `sudo rallydrs portal flask db downgrade v5_11_0_host_analysis`、`sudo rallydrs --project <p> flask db downgrade v5_11_0_host_analysis`，之後才換回 v5.11.x 的程式。使用 v5.12.0 新設定鍵的客戶專案（例如 TE）不能退回 | 刪除 `report.screenshot_summary`（已填寫的文字總結消失） |
| 主機退回 v4 | `portal remove` 之後 `rollback-legacy` | 入口安裝時 `rollback-legacy` 拒絕 |

v5.2.0 不刪除專案的密碼雜湊、專案的 AD 設定與登入失敗紀錄（退回用）；入口正式使用一段時間後再移除（見 TODO.md）。

### 新增專案（例如 TE）

DNS 與憑證涵蓋 `te.drs.rallytech.com.tw` →
`sudo rallydrs --project te install --name "TotalEnergies" --profile te --profile-dir <目錄>`（直接使用入口登入、登記金鑰）→
入口「帳號管理」出現 TE 欄 → 授權或「複製權限」（從 CFXD 複製一個專案的全部授權）、至少指派一位 TE 系統管理員 →
TE 的維護服務 5 分鐘內同步成員，核准人與 Teams @提及在任何人進入之前就能選到。

### 健康檢查

`sudo rallydrs doctor`（不指定專案）先檢查主機與平台入口，再檢查每個專案：

- 主機與入口：入口的服務（啟用、執行中、重啟次數）、OCR / AI 已遮蔽；檔案與資料夾權限（含 socket 資料夾 750
  rallydrs_portal:rallydrs_portalc）；隔離（`rallydrs_portal` 不在任何專案群組、`rallydrs_portalc` 沒有成員、資料庫權限兩個方向都沒有、
  沒有超級使用者）；每個登記專案的私鑰可讀、公鑰在 `portal.pub` 裡、專案目錄下沒有私鑰；登記資料與已安裝的專案相符；
  nginx 443 只有一個 `drs.rallytech.com.tw`；入口 healthz（直接與經過 nginx）與 `/login`；憑證涵蓋入口與每個專案（自簽憑證不涵蓋
  目前的網域時 `host-setup` 會重新產生，公司 CA 憑證要換一張）；「網址一致」：每個執行個體的 `app.env`（`PUBLIC_URL`、
  `DR_PORTAL_URL`、入口的 `DR_PORTAL_DOMAIN`）與入口登記資料的網址都在 `host.conf` 的網域之下（不一致時失敗，附修正指令）；
  每個入口登入的專案帳號都能連到內部 API、`nobody` 被拒絕；進入票版本相容；`audit-reconcile` 7 天；入口程式本身的健康檢查。
- 主機：未知子網域 `https://zz-doctor.drs.rallytech.com.tw/x` 303 到入口 `/login`、`/admin/x` 到 `/admin`、HTTP 也 303；
  `/var/log/rallydrs`（0751 root:rallydrs_portal）與 `unknown-host.log`（0640，群組 rallydrs_portal）、logrotate 設定；
  「憑證涵蓋未知子網域」。
- 專案（入口登入）：沒有 cookie 的 `GET /reports` 303 到 `https://drs.rallytech.com.tw/go/<p>?n=…`、`GET /portal/enter`
  （沒有票）303 到入口、`/static/style.css`（沒有 cookie）303；專案自己的「入口金鑰」「入口連線」「成員同步」
  「系統管理員」「入口網域」「疑似異常連線」等項目（網頁「系統狀態」也有）。入口的系統狀態另有「疑似異常連線（未知子網域）」
  與「未知子網域紀錄」。
- doctor 對專案與未知子網域的每一個請求都帶 `X-Rallydrs-Doctor: 1`：來源是本機時閘門照常轉址但不記「疑似異常連線」。

### 未知子網域紀錄

萬用 DNS 讓 `*.drs.rallytech.com.tw` 的任何名稱都連到這台主機。主機層 nginx 的萬用 server（`server_name *.drs.rallytech.com.tw`，
HTTP 與 HTTPS）一律 303 到入口，並以 JSON 一行一筆（時間、來源 IP、主機名稱、SNI、方法、網址、瀏覽器、狀態、是否 doctor 檢查）
寫入 `/var/log/rallydrs/unknown-host.log`：

- 權限：資料夾 `0751 root:rallydrs_portal`、檔案 `0640`（群組 `rallydrs_portal`；還沒安裝入口時是 `root`，`portal install` 重新設定）。
  資料夾讓其他帳號「只能進入、不能列出」：nginx 收到 USR1（這個輪替與發行版每天的 nginx 輪替）時由 worker（www-data）自己重新開檔，
  進不了資料夾就會一直寫在輪替掉的舊檔（error.log 出現 `open() "/var/log/rallydrs/unknown-host.log" failed (13: Permission denied)`）。
  專案帳號不在 `rallydrs_portal` 群組，讀不到。`host-setup`、`portal install` / `upgrade` 會建立並修正。
- 輪替：`/etc/logrotate.d/rallydrs` 每天一次、保留 60 份、壓縮，輪替後通知 nginx 重新開檔（`host-setup` 安裝 `logrotate`；
  沒有安裝時 doctor 的「輪替」列為注意）。
- 限速：每個來源每分鐘 120 次、可突發 60 次；超過的回 429 且不寫入這個檔案（只在 nginx 的 error.log），
  檔案大小與入口要讀入的量都有上限。
- 讀入：入口的維護服務每輪讀新增的部分（每輪最多 1 MB、5000 行；位置記在入口的系統設定 `unknown_host_log`，
  輪替後 `.1` 剩下的部分在之後幾輪繼續讀完再讀新檔），只認 `*.drs.rallytech.com.tw` 的名稱、略過登記的專案名稱、本機的
  doctor 檢查，以及沒有收到 HTTP 請求的連線（只完成 TLS 交握就關閉，例如憑證監控；nginx 記成 400、主機是 `*.drs.rallytech.com.tw`
  字面、方法是空的，與其他 nginx 層的拒絕一樣只留在檔案裡），以「疑似異常連線：未知子網域 <名稱>」寫入入口的稽核紀錄（同一來源在一輪中合併成一次寫入，10 分鐘合併
  一筆）。含非 UTF-8 位元組或格式不正確的行只要讀得到來源與主機也記錄。入口後台「稽核紀錄」篩選「疑似異常連線」可以看到
  來源 IP 與路徑。
- 不需要以 root 執行任何 Python；檔案讀不到或落後超過 10 MB 時入口的系統狀態「未知子網域紀錄」列為注意（`sudo rallydrs host-setup`）。

## IP 備援入口（DNS 無法使用時）

DNS 失效時使用者查不到 `drs.rallytech.com.tw`，所有網址都連不上。IP 備援入口讓同一套系統也能直接用這台主機的 IP 連線，
**平常一直開著**，不需要在出事時才設定：

| 網址 | 內容 |
|---|---|
| `https://<IP>/` | 平台入口（`/login` 一般登入、`/admin` 後台、專案卡片），與網域上的入口相同的規則 |
| `https://<IP>:<連接埠>/` | 各專案，每個專案一個連接埠：第一個專案 11443、下一個 12443、13443…（每次加 1000），記在 `/etc/rallydrs/<p>/install.conf` 的 `IP_PORT`，之後不變；分配過的連接埠另記在 `/etc/rallydrs/ip-ports`（只增不減），專案的設定刪掉後也不會分給其他專案（IP 上連接埠就是瀏覽器的來源，沿用會讓新專案看到舊專案留在瀏覽器的資料） |
| `http://<IP>/` | 301 轉到 `https://<IP>/`（專案連接埠用 HTTP 連線時 307 轉到同一個連接埠的 HTTPS） |

```bash
sudo rallydrs ip-access status                 # 目前狀態、IP、每個專案的網址、憑證到期日
sudo rallydrs ip-access on                     # 開啟（IP 自動偵測：預設路由的來源 IPv4）
sudo rallydrs ip-access on --ip 192.0.2.10     # 指定 IP（例如有多張網卡；之後不會被自動偵測蓋掉）
sudo rallydrs ip-access on --ip auto           # 改回自動偵測
sudo rallydrs ip-access off                    # 關閉（連接埠保留，重新開啟時不變）
```

- **預設開啟**：`host-setup`、一行安裝（`install`、`portal install`）、`migrate-legacy` 在 `host.conf` 沒有設定過時都會開啟；
  不要開啟時加 `--no-ip-access`，指定 IP 加 `--ip <IPv4>`。設定記在 `/etc/rallydrs/host.conf`：`IP_ACCESS`（1 / 0）、`IP_ADDR`、
  `IP_ADDR_SET`（`auto` / `manual`）。已經在使用的主機升級後執行一次 `sudo rallydrs host-setup`（或 `ip-access on`）才會開啟，
  在那之前 `rallydrs doctor` 列「IP 備援入口：尚未設定」。
- 自動偵測的 IP 變了（例如 DHCP）：下一次 `host-setup` 或 `ip-access on` 改用新的 IP 並提醒「使用者的書籤要改」；
  doctor 在 IP 不是這台主機的位址時提醒。建議主機使用固定 IP。
- **憑證**：IP 用自己的自簽憑證 `/etc/rallydrs/tls/ip-cert.pem`（只有 `IP:<IP>` 一個名稱，825 天），與網域的憑證（自簽或公司 CA）完全分開，
  不會變更網域的憑證。剩 30 天以內或 IP 變更時，`host-setup` / `ip-access on` 重新產生；doctor 顯示到期日。
  瀏覽器第一次連線會顯示憑證警告（自簽），這是預期的；**IP 不送 HSTS**（網域照舊送），以免瀏覽器記住之後無法略過警告。
- **防火牆**：nginx 要能從使用者的網路連到 443 與每個專案的連接埠。`rallydrs` 不會變更防火牆；ufw 或 nftables 啟用且這些連接埠沒有開放時，
  `host-setup`、`ip-access on` 與 doctor 列出要執行的指令，例如 `sudo ufw allow 11443/tcp`。
- **其他名稱**：連到這個 IP、但 Host 不是這個 IP 的請求（例如其他網域的名稱指到這台主機）一律斷線（444），不會當成專案或入口。
- **登入規則與網域相同**：專案只能從入口登入。沒有有效登入的 `https://<IP>:<連接埠>/<任何路徑>` 303 到 `https://<IP>/go/<p>?…`，
  最後停在 `https://<IP>/login`（`/admin` 開頭到 `https://<IP>/admin`），記「疑似異常連線」（含來源 IP，內容加註「經 IP 備援入口」）；
  背景請求回 401。登入後回到原本的 `https://<IP>:<連接埠>/…` 頁面。
- **紀錄**：從 IP 登入入口（一般或後台）、或從 IP 使用主機救援連結（入口或專案）登入時，另外記「IP 備援入口登入」（`ip_login`：帳號、網址、來源 IP）；從 IP 進入專案的
  「進入專案」「從入口進入」也註明「IP 備援入口」。DNS 正常時不應該有人用 IP 登入：入口與專案的健康檢查列出過去 24 小時的
  次數與帳號（有的話是「注意」），請確認是誰、為什麼。`rallydrs ip-access on|off` 記在入口的稽核紀錄「IP 備援入口設定」。
- **只有網址列跟著 IP**：通知信、Teams、PDF、`PUBLIC_URL` 產生的連結一律是網域（DNS 恢復後才能使用）；只有轉址、登出、
  卡片與進入票的網址依目前連線的是網域還是 IP 決定。
- **AD 登入**：AD 驗證設定的網域控制站若用主機名稱（`ldaps://dc01.corp.example.internal`），DNS 失效時也查不到，AD 帳號無法從
  IP 登入；健康檢查列「DNS 失效時的 AD 登入」（注意）。修正：在 AD 驗證設定另外加入網域控制站的 IP（`ldaps://192.0.2.20`；
  使用 ldaps 時網域控制站的憑證要包含這個 IP，AD 驗證設定頁的「測試」會逐台檢查；憑證沒有這個 IP 時會直接說明），加入 IP 後這一項就是「正常」（登入時依序嘗試，主機名稱查不到會改用 IP）；並保留至少一個本機緊急帳號（不經過 AD，DNS 失效時仍可登入）。

**網域與 IP 不混用**（程式：`app/naming.py` 的 `via_ip` / `portal_url_here`）

- 入口的網址由連線決定：從 `https://<IP>/` 登入時，卡片連到 `https://<IP>:<連接埠>/`（入口登記資料的 `ip_url`），進入票的發行者
  （`iss`）是 `https://<IP>`，以 `Origin: https://<IP>` POST 到 `https://<IP>:<連接埠>/portal/enter`；從網域登入時全部是網域的網址。
- 專案依自己被連線的網址檢查：在網域上只接受網域入口發出的票與 `Origin`，在 IP 上只接受 IP 入口的。IP 發出的票送到網域（或反過來）
  一律拒絕，不會退而求其次。專案沒有 IP 連接埠（登記資料沒有 `ip_url`）時，從 IP 入口進入這個專案只顯示說明，不會改用網域發票。
- 專案的工作階段記住建立時的網址種類（網域 / IP）：同一個 cookie 拿到另一種網址使用，視為被複製的 cookie，刪除這個工作階段
  （原本網址上的登入也一併結束）、轉到入口，並一定記一筆「疑似異常連線：cookie 屬於另一種網址」（不受同一來源 10 分鐘合併的限制）。

**cookie 隔離**

瀏覽器的 cookie 只分主機名稱、不分連接埠：在 `https://<IP>/` 與 `https://<IP>:11443/`、`https://<IP>:12443/` 上設定的 cookie
（`__Host-rallydrs_portal`、`__Host-rallydrs_cfxd`、`__Host-rallydrs_te`…）會被送到同一個 IP 的**每一個**連接埠。
為了讓專案之間沒有關聯，nginx 在每個 IP 站台（`/etc/nginx/sites-available/rallydrs-<p>.conf` 與入口的設定，600 root）：

1. 只把這個站台自己的 cookie 轉給網頁服務：`Cookie` 標頭以 `map` 取出 `__Host-rallydrs_<p>`、`__Host-rallydrs_<p>_seen`、
   `__Host-rallydrs_<p>_remember` 三個名稱（大小寫完全相符），其他全部丟掉後才送出（`proxy_set_header Cookie`）。
   入口收不到任何專案的 cookie，專案收不到入口或其他專案的 cookie。
2. 網頁服務送出的 `Set-Cookie` 若不是這個站台自己的 `__Host-` 名稱，拿掉 `Secure`（`proxy_cookie_flags`）：瀏覽器會拒絕
   沒有 `Secure` 的 `__Host-` cookie，所以一個站台的**網頁服務**無法替其他站台設定 cookie。這只擋伺服器送出的 `Set-Cookie`，
   擋不住網頁上的指令碼（見下方「剩下的風險」）。
3. `Host` 固定成 `<IP>:<連接埠>`（入口是 `<IP>`）送給網頁服務，其他名稱在 nginx 就斷線。

`sudo rallydrs doctor` 與 `acceptance.sh` 實際送出其他專案與入口的 cookie，確認網頁服務只收到自己的（`/healthz` 只對本機、
帶 `X-Rallydrs-Doctor: 1` 時回報收到的 cookie 名稱，不含內容）；轉送了其他 cookie 時列為「危險」。

**剩下的風險（請知道）**

- 同一個 IP 上**不是 rallydrs 的其他網站**（其他連接埠上的服務）不經過上面的 nginx 過濾，能讀到所有送到這個 IP 的 cookie，也能設定
  `__Host-rallydrs_<p>` 名稱的 cookie（cookie 注入）。注入的 cookie 只能是某個真的工作階段的值才有用；網域上建立的工作階段拿到 IP 使用
  會被上面的「網址種類」檢查擋下。請不要在這台主機的同一個 IP 上放其他網站。
- **同一個 IP 上的入口與所有專案共用一個 cookie 空間**（`__Host-` cookie 只分主機、不分連接埠；網域上每個專案是不同的子網域，
  彼此無法碰到對方的 `__Host-` cookie，IP 上做不到）：任何一個專案或入口的網頁若被注入指令碼（XSS），指令碼可以用
  `document.cookie` 設定其他專案的 `__Host-rallydrs_<p>`（瀏覽器還沒有那個 cookie、或它已過期時）。nginx 與「網址種類」檢查都擋不住：
  若設定的是攻擊者自己在那個專案、從 IP 登入取得的工作階段，使用者會在不知情下以攻擊者的帳號使用該專案（輸入的資料進到攻擊者的帳號），
  也不會記成「疑似異常連線」。這是 IP 備援入口獨有的風險：只在 DNS 無法使用時用 IP，用完關閉瀏覽器；不需要時可以 `sudo rallydrs ip-access off`。
- 登入標記 `__Host-rallydrs_<p>_seen` 不分網址種類（只有簽章、沒有身分資料，只用來分辨「疑似異常連線」與「工作階段過期」）。
- IP 的憑證是自簽：使用者要自己確認網址列的 IP 正確再略過警告；請把 IP 備援網址事先公告給使用者（不要在 DNS 失效時才用電話告知）。
- 沒有 SNI 的連線（直接用 IP）先拿到 IP 的憑證再被拒絕：其他名稱在 TLS 交握後才斷線，而不是交握時。
- 自簽憑證不會在背景自動更新：`host-setup` 檢查網域的自簽憑證與 IP 憑證、`ip-access on` 檢查 IP 憑證，剩 30 天以內重新產生
  （使用者會再看到一次憑證警告）；公司 CA 憑證不會自動更新。doctor 提前提醒。

## 舊版（v4，/opt/dailyreport）轉換

舊版主機不會自動轉換。v4 的網頁升級或 `dailyreport.sh upgrade` 抓到 v5 時，相容腳本會把程式退回 v4.52.0、
照 v4 的步驟重新安裝並重啟舊版服務，並在升級記錄與結果寫明要執行下面的指令（網頁顯示「升級失敗，請看下方記錄」）。

```bash
# 使用預設網域 drs.rallytech.com.tw 以外的網域時（例如 AD 的 DNS 區域下的 drs.ad.example.internal），一律用這一行：
curl -fsSL https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh \
  | sudo bash -s -- migrate-legacy --project cfxd --domain drs.ad.example.internal
# 預設網域：
sudo rallydrs migrate-legacy --project cfxd
```

**舊網址（`--no-legacy-host`）**：轉換會把舊版 install.conf 的 `HOST` 當成「舊網址」保留（301 轉到新網址、放進自簽憑證）。
舊版安裝時 `HOST` 預設是主機名稱（`hostname -f`），所以這個「舊網址」可能是沒有人用過的主機名稱，而不是使用者的書籤。
舊網址已經不使用時加 `--no-legacy-host`：`LEGACY_HOSTS` 保持空白，舊名稱不在 nginx、也不在自簽憑證裡（連線時與其他名稱一樣被拒絕）：

```bash
curl -fsSL https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh \
  | sudo bash -s -- migrate-legacy --project cfxd --domain drs.ad.example.internal --no-legacy-host
# 已經轉換完成的主機：拿掉舊網址（nginx 與自簽憑證；公司 CA 憑證只提醒），之後重跑也維持
sudo rallydrs migrate-legacy --project cfxd --no-legacy-host
```

這個選擇與 `--domain` 一樣記下來（檢查 DNS 之前記在 `.migrate-legacy-cfxd.domain`，建立快照後記在快照的 `state`，完成後記在
`/etc/rallydrs/cfxd/install.conf` 的 `NO_LEGACY_HOST=1`）：中途重跑、退回舊版後再轉換都沿用，不必再加；要改回保留舊網址加
`--legacy-host`。`acceptance.sh` 與 doctor 在這個設定下把「沒有舊網址」列為正常（設定了卻還有 `LEGACY_HOSTS` 時列為失敗）。

**IP 備援入口**：轉換時與 `host-setup` 相同，`host.conf` 沒有設定過就開啟（`--ip <IPv4>` 指定 IP、`--no-ip-access` 不開啟；
同樣記下來，重跑沿用）；新專案分到第一個 IP 連接埠（11443）。轉換完成的清單列出 IP 備援網址，見上方「IP 備援入口」。

**網域（`--domain`）**：新網址是 `https://cfxd.<網域>/`，之後的平台入口是 `https://<網域>/`。沒有指定時依序沿用
上次執行的 `--domain`（見下）、`/etc/rallydrs/host.conf`（之前轉換後又退回舊版時留下的），再沒有時用預設的 `drs.rallytech.com.tw`；
這時預設網域的新網址 `cfxd.drs.rallytech.com.tw` 必須指到這台主機，否則在變更任何東西前停止並提示加 `--domain`
（DNS 經過 NAT 指到別的位址、確定要用預設網域時，明確加 `--domain drs.rallytech.com.tw`）。
網域不能與舊版設定的 AD 網域（或登入頁帳號後綴）相同（入口會佔用 AD 網域本身的名稱），請用 AD 網域下專用的子網域。
決定的網域在檢查 DNS 之前就記在 `/var/lib/rallydrs/.migrate-legacy-cfxd.domain`（DNS、主機檢查或套件安裝失敗時還沒有快照），
建立快照後改記在快照的 `state`（`DOMAIN=`），主機層設定完成後以 `host.conf` 為準；所以中途重跑（包括在 DNS 檢查就停止的情況）
不必再加 `--domain`，畫面上「網域：…」那一行會寫出沿用的來源，請確認是正確的網域。建立快照後加了不同的網域會停止
（要換網域：先 `rollback-legacy` 退回舊版，再以新網域重新轉換）；還沒有建立快照時（舊版服務還沒停止）以新給的 `--domain` 為準。
轉換完成後也不能用 `--domain` 變更。退回舊版後再轉換時，之前記下的舊網址（`LEGACY_HOSTS`）會以新網域重新檢查，
變成入口或專案網址的名稱會拿掉。

**主機上已經有較早的 `rallydrs` 指令時**（v4 的網頁升級碰到 v5 時由相容腳本放上來的那一份）：那一份不認得 `--domain`，
`sudo rallydrs migrate-legacy --project cfxd --domain …` 會在更新自己之前就停止（「migrate-legacy 不認得的選項 --domain」，
沒有做任何變更）。請改用上面 curl 那一行：bootstrap 先下載最新的程式，再以最新的 `rallydrs` 執行轉換，並把主機上的
`rallydrs` 指令換成這一版；之後中途重跑可以直接用 `sudo rallydrs migrate-legacy --project cfxd`。
不加 `--domain` 執行舊的指令會自動更新後以**預設網域**繼續，不要這樣做：預設網域的新網址沒有指到這台主機時
雖然會在變更任何東西前停止（「沒有指定 --domain，會使用預設網域…」），仍請一律用上面 curl 那一行。
這一版起的 `rallydrs` 先只取 `--repo`、`--branch` 更新自己，再以最新版檢查其他選項，之後新增的選項不會再有這個問題。

v5.0.0 時放到舊版主機上的 `rallydrs` 指令還不會自動更新（沒有下面第 0 步、DNS 檢查、舊網址憑證與其他轉換修正）：
`grep -c legacy_self_update /usr/local/sbin/rallydrs` 是 0 就是這一版。這種主機請改用上面 curl 那一行，或在舊版網頁再按一次
「升級」（相容腳本會把最新的 `rallydrs` 指令放到主機上，舊版照常執行）；已經用舊的指令轉換完成時，
執行 `sudo rallydrs host-tls --self-signed` 把舊網址加入自簽憑證。

轉換前先確認 DNS：`cfxd.<網域>`（或 `*.<網域>`）要指到這台主機，舊網址的 DNS 不用改；平台入口 `<網域>` 與萬用紀錄
`*.<網域>` 查不到時只提醒（安裝平台入口前要設定）。
安排停機時避開舊版的排程備份時間（備份中途被停止的那一份不能還原，會移到 `rallydrs-partial-<時間>/`）。

轉換步驟（每一步完成就記在快照 `/var/lib/rallydrs/_legacy-<時間>/state`，中途失敗修正後重跑會從失敗的地方繼續）：

0. 主機上的 `rallydrs` 指令先從 Git 來源取得最新版（有更新就改用 `/opt/rallydrs/_src` 的最新版執行；無法連線時沿用目前的版本）。
   接著決定網域（見上方「網域」）並查新網址 `cfxd.<網域>` 的 DNS：完全查不到就停止（舊版服務與資料都還沒變更）；
   位址不是這台主機只提醒；`<網域>` 與 `*.<網域>`（以隨機名稱查詢）查不到只提醒；`--skip-dns-check` 全部略過。
   中途失敗重跑時舊服務已經停止，DNS 查不到只提醒。
   主機檢查與系統套件（`apt-get`）也在停止舊版服務之前安裝：失敗時舊版照常執行。系統的自動更新（apt-daily、
   unattended-upgrades）正在使用 apt 時，等它結束（最多約 10 分鐘）再繼續。
1. 快照（舊 .env、install.conf、nginx 站台、服務狀態）→ 停止並停用 `dailyreport*` 服務 → 最後一次備份（SQLite 線上備份 + 完整性檢查）。
   備份位置裡沒有 SHA256SUMS 的備份資料夾（停止時正在進行的排程備份、或上次在最後一次備份中斷的那一份；舊版與新版都不能還原）
   移到 `<備份位置>/rallydrs-partial-<時間>/`，不會被列為最近一次備份。
   從這一步起任何一步失敗，最後都會提醒「舊版服務已停止」，以及重跑或退回的指令。
2. 主機層設定（拿掉舊的 default_server 站台；以 `--domain` 的網域寫入 `host.conf`，完成後確認 `host.conf` 的網域相同）；
   舊的自訂憑證（公司 CA、未過期）涵蓋新網址 `cfxd.<網域>` 時沿用（不包含 `<網域>` 或 `*.<網域>` 時提醒，安裝平台入口前要換一張涵蓋兩者的憑證；`doctor` 也會列出），否則改用自簽。舊網址（舊版 install.conf 的 `HOST`，
   不是 IP 時；在新網域之下也保留，只排除新的專案網址、`<網域>` 與其他專案的網址；`--no-legacy-host` 時不保留）記在新專案的 `LEGACY_HOSTS`；自簽憑證重新產生並加入舊網址，使用者從舊網址連線時不會先出現名稱不符，
   直接轉到新網址（301）。使用公司 CA 憑證而不包含舊網址時只提醒（舊網址會先出現憑證警告）。
3. 建立 `rallydrs_cfxd` 帳號、全新下載程式到 `/opt/rallydrs/cfxd`、建立 venv（OCR 模型可從舊 venv 複製）。
   `/opt/dailyreport/scripts/dailyreport.sh` 換成新版的相容腳本（轉換中途執行時停止並說明，轉換後轉給 `rallydrs`），
   照舊文件直接執行它不會重建舊版服務；原本的腳本存在快照，退回時還原。
4. `instance/` 與備份資料夾搬到新位置：同一個檔案系統用 `mv`，否則 `rsync -aH`（增量備份的硬連結保留）。
5. `app.env`：SECRET_KEY 原樣複製（登入中的工作階段、加密的金鑰都不受影響），其他設定沿用。
6. 建立 PostgreSQL 資料庫 → `flask migrate-from-sqlite --source <instance>/dailyreport.db` → SQLite 檔移到快照的 `parked/`。
   v4 的 AI 設定頁儲存時會把檢查結果.md 匯出位置（`check_md_dir`）以絕對路徑 `/opt/dailyreport/instance/check_reports`
   存起來：舊 instance 底下的位置改成新 instance 底下的相同位置（其他位置與空白不變），否則轉換後每次匯出都會失敗。
7. `flask db upgrade` + `flask seed` → nginx（舊網址轉到新網址）→ 新服務 → healthz 與 doctor。
   最後列出要確認的事項：DNS、憑證、通知使用者新網址、舊網址會自動轉到新網址。
   只有舊版 install.conf 的 `HOST` 會轉址：舊版接受任何名稱與 IP，v5 只接受專案網址與 `LEGACY_HOSTS`，
   其他網域的名稱連線會被拒絕（HTTP 444；HTTPS 在 IP 備援入口開啟時先完成交握再斷線，關閉時拒絕交握），不會轉址；
   直接用 IP 連線是「IP 備援入口」（`migrate-legacy` 預設開啟，`--no-ip-access` 不開啟；見「IP 備援入口」），不會轉到新網址；
   `*.<網域>` 中其他的名稱轉到入口的登入頁並記錄（見「未知子網域紀錄」）。
   其他舊名稱可加到 `/etc/rallydrs/cfxd/install.conf` 的 `LEGACY_HOSTS`（逗號分隔）後執行 `sudo rallydrs --project cfxd install`
   （nginx 轉址與自簽憑證一併更新）。

中途中斷（SSH 斷線、程序被結束）時，舊服務可能已經停止：直接重跑 `sudo rallydrs migrate-legacy --project cfxd`
（從程式目錄執行時，第 0 步之後就先把主機上的 `rallydrs` 指令換成這一版，重跑一定用到最新的轉換程式），
或執行 `rollback-legacy` 退回。重跑時：上次在最後一次備份中斷、沒有完成的那一份備份（沒有 SHA256SUMS）移到
`rallydrs-partial-<時間>/`；已搬移的資料不會再搬；轉換到一半的資料庫（只有這次轉換寫入的內容）刪除後重新轉換。

轉換後，搬過來的 v4 舊備份在「系統設定 → 備份還原」列為「v4 舊備份」，可以直接還原（網頁或
`sudo rallydrs --project cfxd restore <備份>`）：與 v5 備份相同，先自動備份目前的資料（pg_dump 格式），
資料庫在單一交易中重建後經轉換程式（`sqlite_migrate`）轉入，再解開檔案、補 `flask seed`；比備份新的稽核紀錄保留。
系統實例識別碼與備份位置設定不隨備份換回（v4 備份裡的 `/var/backups/dailyreport` 轉換時已搬走），
`check_md_dir` 與轉換時相同改到新 instance，
備份資料夾本身不會被改動（唯讀開啟，不產生 `-wal` / `-shm`）。v4 舊備份與 v5 備份一起依保留份數自動刪除。

退回（只有這台主機沒有其他專案時可以）：

```bash
sudo rallydrs rollback-legacy        # 新資料庫改名保留、資料搬回 /opt/dailyreport、舊服務與 nginx 復原
```

轉換後在新系統的變更不會帶回舊版。轉換中途中斷後也可以退回（還沒做的步驟略過）。退回時：資料夾的擁有者與權限改回舊版的；
轉換後產生的 v5 備份（舊版不能還原）移到備份位置的子資料夾 `rallydrs-v5-<時間>/`，舊版不會把它們當成最近一次備份，
再次轉換後可用 `sudo rallydrs --project cfxd restore <備份位置>/rallydrs-v5-<時間>/<備份> --other-install` 還原；
沒有完成的備份移到 `rallydrs-partial-<時間>/`；`/opt/dailyreport/scripts/dailyreport.sh` 還原為舊版的腳本。
舊的 instance 位置（`/opt/dailyreport/instance`）在轉換後又有了其他檔案時，退回一開始就停止、不做任何變更（新系統照常執行；
否則舊版會用空的資料庫啟動）：確認那些檔案不需要後移走再重跑。舊位置只有標記檔時照常搬回；備份位置兩邊都有檔案時不覆蓋並提醒。
退回後可以再執行 `migrate-legacy`。

v5.2.0：轉換的結果與 v5.0.1 相同（本機登入，`AUTH_MODE=ldap`，v4 的 AD 設定與本機管理員帳號沿用），另外清除從 v4 複製過來的
登入中工作階段。轉換完成後依畫面提示改用平台入口：上方「v5.1.0 → v5.2.0」的第 1、3–7 步（`host-setup`、
`portal install --import-from cfxd`、`portal import --project cfxd --emergency-accounts --dry-run`、`portal-enable`）。只寫在 v4 `.env` 的 AD 設定也會帶入入口。
這些步驟都不用再加 `--domain`：網域沿用 `host.conf`（入口在 `https://<網域>/`，例如 `https://drs.ad.example.internal/`）；
入口的 `<網域>` DNS 要先指到這台主機。`portal-enable` 先確認專案與入口的網址（`PUBLIC_URL`、`DR_PORTAL_URL`、`DR_PORTAL_DOMAIN`、
登記資料）都在 `host.conf` 的網域之下，不一致時停止並列出要執行的修正指令。
平台入口安裝後 `rollback-legacy` 拒絕執行：先 `sudo rallydrs --project cfxd portal-disable` 與 `sudo rallydrs portal remove`。

**驗收（`scripts/acceptance.sh`，只讀）**：`portal-enable` 之後在主機上執行，檢查 DNS（含萬用名稱）、沒有登入的請求一律 303 到入口
`/go/<p>`、入口再轉到 `/login`（`/admin` 開頭到 `/admin`）且不快取、XHR 401、HTTP 轉 HTTPS、未知子網域、入口頁、舊網址 301
（`--no-legacy-host` 時確認沒有舊網址；再加 `--old-host <舊網址>` 確認舊名稱已經不轉址、也不在自簽憑證上）、
憑證涵蓋範圍與期限（列出不在使用中的名稱）、IP 備援入口（`https://<IP>/login` 200、不送 HSTS、專案連接埠沒有登入時 303 到
`https://<IP>/go/<p>?…`、入口再轉到 `https://<IP>/login` 或 `/admin`、XHR 401、HTTP 轉 HTTPS、cookie 只轉送本專案的、其他名稱斷線、
IP 憑證涵蓋 IP 與期限；`host.conf` 沒有開啟時列為提醒）、`rallydrs doctor` 摘要，最後列出專案與入口最近的「疑似異常連線」（含來源 IP）
與 24 小時內的「IP 備援入口登入」。它自己送出的沒有 cookie 的請求也會被記成
「疑似異常連線」（瀏覽器欄位 `rallydrs-acceptance`），這是預期的。入口登入頁有限速（同一個來源每分鐘 10 次），驗收一次只讀網域與
IP 的 `/login`、`/admin` 各一次；剛登入多次或連續執行而出現 HTTP 429 時，結果會說明是限速，等 2 分鐘後再執行。

```bash
sudo bash /opt/rallydrs/_src/scripts/acceptance.sh            # 網域讀 host.conf，專案預設 cfxd
sudo bash /opt/rallydrs/_src/scripts/acceptance.sh --help     # 選項：--domain --project --old-host --resolve --ip --ip-port --no-ip --no-doctor --rows
```

## 相容指令

- `scripts/dailyreport.sh`：新架構主機上轉給 `rallydrs --project <p>`；舊版主機上先退回 v4.52.0 再交給 v4 的腳本。
- `scripts/bootstrap.sh`：舊版主機（尚未轉換）不帶 `--project` 的 `install`、`doctor`、`status`、`backup` 照舊交給 v4；
  `upgrade` 不會跨到 v5。轉換後只有一個專案時，不帶 `--project` 的 `upgrade` / `status` / `backup` 自動用那個專案（`portal` 不算專案）。
  `bootstrap.sh … portal <指令>` 轉給 `rallydrs portal <指令>`（主機還沒設定時先做主機層設定）。
- 專案代號不能用 `portal www admin api static host src`（保留給入口與主機）。
- `scripts/stab-monitor.sh`（暫時性的穩定性驗證）：自動偵測所有專案的服務與平台入口（`web@portal`、`maint@portal`、
  `rallydrs-portal-api`），網站檢查經過 nginx（`https://<p>.drs.rallytech.com.tw/healthz`、`https://drs.rallytech.com.tw/healthz`，
  連本機 443）；舊版主機維持原本的檢查方式。
