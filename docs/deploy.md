# Rally_DailyReportSys 主機部署與維運（v5）

v5.0.0 起，一台主機可以放多個專案（例如 `cfxd`、`te`）。每個專案是完全獨立的系統，只共用主機、nginx 與 PostgreSQL 服務本身：

| 項目 | 每個專案 `<p>` 各自一份 |
|---|---|
| 網址 | `https://<p>.drs.rallytech.com.tw/`（入口頁 `https://drs.rallytech.com.tw/` 不含任何專案資料） |
| 系統帳號 | `rallydrs_<p>`（服務以這個帳號執行，讀不到其他專案的檔案） |
| 程式 | `/opt/rallydrs/<p>`（root 擁有，含自己的 `.venv`） |
| 設定 | `/etc/rallydrs/<p>/app.env`（640 root:rallydrs_<p>，含 SECRET_KEY）、`install.conf`（600，連接埠、記憶體上限等） |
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
sudo rallydrs --project te install --name "TotalEnergies"
```

DNS：`drs.rallytech.com.tw` 與 `*.drs.rallytech.com.tw` 指向這台主機。憑證預設自簽；公司 CA 簽發的萬用憑證：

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
sudo rallydrs host-setup                        # 重新套用主機層設定（套件、PostgreSQL、nginx 入口頁、時間同步）
```

- 網頁「升級」按鈕：要求檔 `instance/upgrade_request/request.json` 由 `rallydrs-upgrade@<p>.path` 觸發，
  以 root 執行 `rallydrs --project <p> web-upgrade`；進度與記錄寫在 `/var/lib/rallydrs/<p>/upgrade/`（status.json、upgrade.log）。
  只會動到這個專案的程式、資料庫結構、服務與 nginx 檔；主機層的變更只在 `host-setup` 執行（主機層鎖）。
- 記憶體 / CPU 上限：`/etc/rallydrs/<p>/install.conf` 的 `MEM_WEB`（預設 1G）、`MEM_OCR`（1536M）、`MEM_AI`（512M）、
  `MEM_MAINT`（2G）與 `CPU_*`（預設不限制），修改後重跑 `rallydrs --project <p> install`。

## 舊版（v4，/opt/dailyreport）轉換

舊版主機不會自動轉換。v4 的網頁升級或 `dailyreport.sh upgrade` 抓到 v5 時，相容腳本會把程式退回 v4.52.0、
照 v4 的步驟重新安裝並重啟舊版服務，並在升級記錄與結果寫明要執行下面的指令（網頁顯示「升級失敗，請看下方記錄」）。

```bash
sudo rallydrs migrate-legacy --project cfxd
# 主機上還沒有 rallydrs 指令時：
curl -fsSL https://raw.githubusercontent.com/nox913106/CFXD_DailyReportDocSys/main/scripts/bootstrap.sh \
  | sudo bash -s -- migrate-legacy --project cfxd
```

轉換步驟（每一步完成就記在快照 `/var/lib/rallydrs/_legacy-<時間>/state`，中途失敗修正後重跑會從失敗的地方繼續）：

1. 快照（舊 .env、install.conf、nginx 站台、服務狀態）→ 停止並停用 `dailyreport*` 服務 → 最後一次備份（SQLite 線上備份 + 完整性檢查）。
2. 主機層設定（拿掉舊的 default_server 站台）；舊的自訂憑證若涵蓋新網址就沿用。
3. 建立 `rallydrs_cfxd` 帳號、全新下載程式到 `/opt/rallydrs/cfxd`、建立 venv（OCR 模型可從舊 venv 複製）。
4. `instance/` 與備份資料夾搬到新位置：同一個檔案系統用 `mv`，否則 `rsync -aH`（增量備份的硬連結保留）。
5. `app.env`：SECRET_KEY 原樣複製（登入中的工作階段、加密的金鑰都不受影響），其他設定沿用。
6. 建立 PostgreSQL 資料庫 → `flask migrate-from-sqlite --source <instance>/dailyreport.db` → SQLite 檔移到快照的 `parked/`。
7. `flask db upgrade` + `flask seed` → nginx（舊網址轉到新網址）→ 新服務 → healthz 與 doctor。

退回（只有這台主機沒有其他專案時可以）：

```bash
sudo rallydrs rollback-legacy        # 新資料庫改名保留、資料搬回 /opt/dailyreport、舊服務與 nginx 復原
```

轉換後在新系統的變更不會帶回舊版。退回後可以再執行 `migrate-legacy`。

## 相容指令

- `scripts/dailyreport.sh`：新架構主機上轉給 `rallydrs --project <p>`；舊版主機上先退回 v4.52.0 再交給 v4 的腳本。
- `scripts/bootstrap.sh`：舊版主機（尚未轉換）不帶 `--project` 的 `install`、`doctor`、`status`、`backup` 照舊交給 v4；
  `upgrade` 不會跨到 v5。轉換後只有一個專案時，不帶 `--project` 的 `upgrade` / `status` / `backup` 自動用那個專案。
- `scripts/stab-monitor.sh`（暫時性的穩定性驗證）：自動偵測所有專案的服務，網站檢查經過 nginx
  （`https://<p>.drs.rallytech.com.tw/healthz`，連本機 443）；舊版主機維持原本的檢查方式。
