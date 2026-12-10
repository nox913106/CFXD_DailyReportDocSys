# Rally_DailyReportSys 主機部署與維運（v5）

v5.0.0 起，一台主機可以放多個專案（例如 `cfxd`、`te`）。每個專案是完全獨立的系統，只共用主機、nginx 與 PostgreSQL 服務本身：

| 項目 | 每個專案 `<p>` 各自一份 |
|---|---|
| 網址 | `https://<p>.drs.rallytech.com.tw/`（入口頁 `https://drs.rallytech.com.tw/` 不含任何專案資料） |
| 系統帳號 | `rallydrs_<p>`（服務以這個帳號執行，讀不到其他專案的檔案） |
| 程式 | `/opt/rallydrs/<p>`（root 擁有，含自己的 `.venv`） |
| 設定 | `/etc/rallydrs/<p>/app.env`（640 root:rallydrs_<p>，含 SECRET_KEY）、`install.conf`（600，連接埠、記憶體上限等） |
| 文件格式設定檔 | 內建（`app/profile/builtin/<代號>/`，例如 `cfxd`）或客戶自有的 `/etc/rallydrs/<p>/profile/`（root:rallydrs_<p>，0750 / 0640，會一起備份），見 [profiles.md](profiles.md) |
| 資料 | `/var/lib/rallydrs/<p>/instance`（700） |
| 備份 | `/var/backups/rallydrs/<p>`（700；備份內記錄專案代號與系統實例，不會還原到別的專案） |
| 資料庫 | PostgreSQL 資料庫與角色 `rallydrs_<p>`（peer 驗證，`REVOKE CONNECT … FROM PUBLIC`，C 定序） |
| 服務 | `rallydrs@<p>.target` → `rallydrs-web@<p>`、`-ocr@<p>`、`-ai@<p>`、`-maint@<p>`；網頁升級 `rallydrs-upgrade@<p>.path` |
| nginx | `/etc/nginx/sites-available/rallydrs-<p>.conf`（600 root；自己的登入限流區 `rallydrs_<p>_login`） |
| 網頁服務 | gunicorn 聽 `127.0.0.1:<連接埠>`，只接受 nginx 帶著這個專案代理權杖（app.env 的 `DR_PROXY_TOKEN`）的請求：主機上其他帳號（包括其他專案的服務帳號）直接連線一律 403，不能繞過 nginx 限速或偽造來源 IP |
| 外部服務 | Microsoft 365 寄信 / SharePoint、Teams、AI 金鑰都在各專案自己的系統設定頁設定，不共用 |

主機層（所有專案共用，只有主機管理員以 root 執行）：`/etc/rallydrs/host.conf`、憑證 `/etc/rallydrs/tls/`、
入口頁與預設站台 `/etc/nginx/sites-available/00-rallydrs-host.conf`（不認得的網址一律 444）、主機層程式來源 `/opt/rallydrs/_src`、
`/usr/local/sbin/rallydrs` 指令。

## 安裝

全新主機，一行完成（主機層設定 → 專案安裝）：

```bash
curl -fsSL https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh \
  | sudo bash -s -- --project cfxd install
```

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

憑證預設自簽（涵蓋 `drs.rallytech.com.tw`、`*.drs.rallytech.com.tw`，以及每個專案 `install.conf` 的 `LEGACY_HOSTS` 舊網址；
專案加入新的舊網址時自動重新產生自簽憑證，公司 CA 憑證不會變更，不包含舊網址時只提醒）。公司 CA 簽發的萬用憑證：

```bash
sudo rallydrs host-tls --cert wildcard.pem --key wildcard.key   # 檢查配對、期限、涵蓋每個專案網址；只有 CA 憑證才加 HSTS
sudo rallydrs host-tls --self-signed                             # 改回自簽
```

## 日常指令

```bash
sudo rallydrs list                              # 這台主機的專案、網址、連接埠、狀態
sudo rallydrs doctor                            # 主機與所有專案的健康檢查（--project <p> 只檢查一個）
sudo rallydrs --project <p> upgrade             # 備份 → 更新程式 → 套件 → flask db upgrade + flask seed → 重啟 → 健檢
sudo rallydrs --project <p> backup | restore <備份> | restart | status | template <xlsx>
sudo rallydrs --project <p> flask <指令…>         # 以專案帳號執行 flask（例如 create-admin）
sudo rallydrs --project <p> profile show         # 文件格式設定檔（代號、版本、sha256、資料庫綁定）
sudo rallydrs --project <p> pdf-verify           # 升級前比對新舊程式產生的正式 PDF（見下方「升級前的 PDF 比對」）
sudo rallydrs host-setup                        # 重新套用主機層設定（套件、PostgreSQL、nginx 入口頁、時間同步）
```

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

## 舊版（v4，/opt/dailyreport）轉換

舊版主機不會自動轉換。v4 的網頁升級或 `dailyreport.sh upgrade` 抓到 v5 時，相容腳本會把程式退回 v4.52.0、
照 v4 的步驟重新安裝並重啟舊版服務，並在升級記錄與結果寫明要執行下面的指令（網頁顯示「升級失敗，請看下方記錄」）。

```bash
sudo rallydrs migrate-legacy --project cfxd
# 主機上還沒有 rallydrs 指令時（這一行一定用最新版）：
curl -fsSL https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh \
  | sudo bash -s -- migrate-legacy --project cfxd
```

v5.0.0 時放到舊版主機上的 `rallydrs` 指令還不會自動更新（沒有下面第 0 步、DNS 檢查、舊網址憑證與其他轉換修正）：
`grep -c legacy_self_update /usr/local/sbin/rallydrs` 是 0 就是這一版。這種主機請改用上面 curl 那一行，或在舊版網頁再按一次
「升級」（相容腳本會把最新的 `rallydrs` 指令放到主機上，舊版照常執行）；已經用舊的指令轉換完成時，
執行 `sudo rallydrs host-tls --self-signed` 把舊網址加入自簽憑證。

轉換前先確認 DNS：`cfxd.drs.rallytech.com.tw`（或 `*.drs.rallytech.com.tw`）要指到這台主機，舊網址的 DNS 不用改。
安排停機時避開舊版的排程備份時間（備份中途被停止的那一份不能還原，會移到 `rallydrs-partial-<時間>/`）。

轉換步驟（每一步完成就記在快照 `/var/lib/rallydrs/_legacy-<時間>/state`，中途失敗修正後重跑會從失敗的地方繼續）：

0. 主機上的 `rallydrs` 指令先從 Git 來源取得最新版（有更新就改用 `/opt/rallydrs/_src` 的最新版執行；無法連線時沿用目前的版本）。
   接著查新網址的 DNS：完全查不到就停止（舊版服務與資料都還沒變更）；位址不是這台主機只提醒；`--skip-dns-check` 略過。
   中途失敗重跑時舊服務已經停止，DNS 查不到只提醒。
   主機檢查與系統套件（`apt-get`）也在停止舊版服務之前安裝：失敗時舊版照常執行。系統的自動更新（apt-daily、
   unattended-upgrades）正在使用 apt 時，等它結束（最多約 10 分鐘）再繼續。
1. 快照（舊 .env、install.conf、nginx 站台、服務狀態）→ 停止並停用 `dailyreport*` 服務 → 最後一次備份（SQLite 線上備份 + 完整性檢查）。
   備份位置裡沒有 SHA256SUMS 的備份資料夾（停止時正在進行的排程備份、或上次在最後一次備份中斷的那一份；舊版與新版都不能還原）
   移到 `<備份位置>/rallydrs-partial-<時間>/`，不會被列為最近一次備份。
   從這一步起任何一步失敗，最後都會提醒「舊版服務已停止」，以及重跑或退回的指令。
2. 主機層設定（拿掉舊的 default_server 站台）；舊的自訂憑證若涵蓋新網址就沿用。舊網址（舊版 install.conf 的 `HOST`，
   不是 IP 時）記在新專案的 `LEGACY_HOSTS`；自簽憑證重新產生並加入舊網址，使用者從舊網址連線時不會先出現名稱不符，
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
   用 IP 或其他名稱（例如完整網域名稱）連線會被拒絕（HTTP 444、HTTPS 拒絕交握），不會轉址。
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

## 相容指令

- `scripts/dailyreport.sh`：新架構主機上轉給 `rallydrs --project <p>`；舊版主機上先退回 v4.52.0 再交給 v4 的腳本。
- `scripts/bootstrap.sh`：舊版主機（尚未轉換）不帶 `--project` 的 `install`、`doctor`、`status`、`backup` 照舊交給 v4；
  `upgrade` 不會跨到 v5。轉換後只有一個專案時，不帶 `--project` 的 `upgrade` / `status` / `backup` 自動用那個專案。
- `scripts/stab-monitor.sh`（暫時性的穩定性驗證）：自動偵測所有專案的服務，網站檢查經過 nginx
  （`https://<p>.drs.rallytech.com.tw/healthz`，連本機 443）；舊版主機維持原本的檢查方式。
