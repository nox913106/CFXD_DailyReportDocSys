# 平台入口（v5.2.0）

平台入口 `https://drs.rallytech.com.tw/` 讓所有專案共用一份帳號清單與一次登入：使用者以公司 AD 帳號登入入口，
首頁列出有權限的專案卡片，點「進入」或「後台」就轉到 `https://<專案>.drs.rallytech.com.tw/`，不需要再輸入密碼。
同一個帳號在各專案可以有不同的角色與系統管理員身分，由平台管理員在入口後台的「帳號管理」設定。

專案的資料（日報、檔案、資料庫、備份、寄信 / SharePoint / Teams / AI 設定）仍各自獨立；入口只保存帳號、各專案的授權、
AD 與登入安全設定、入口的工作階段與稽核紀錄。部署與指令見 [deploy.md](deploy.md)。

## 組成

| 元件 | 說明 |
|---|---|
| `rallydrs-web@portal` | 入口網站（與專案同一套程式，`DR_KIND=portal`）：`/login`、`/admin`、專案卡片、`/go/<專案>`、入口後台 |
| `rallydrs-maint@portal` | 入口的維護背景服務：備份、健康檢查、稽核清除、Teams 通知、工作階段與發出紀錄清除；**不做**任何專案工作（PDF、發送、提醒、OCR、AI） |
| `rallydrs-portal-api.service` | 入口內部 API，只聽 Unix socket `/run/rallydrs-portal/portal.sock`，專案用來檢查工作階段、取得成員名單、登出與確認身分 |
| `rallydrs-ocr@portal`、`rallydrs-ai@portal` | 遮蔽（入口沒有 OCR 與 AI 背景服務） |
| 系統帳號 / 資料庫 | `rallydrs_portal`（與專案相同的隔離方式：peer 驗證、撤銷 PUBLIC 連線） |
| 進入票金鑰 | 每個專案一組 Ed25519 金鑰：私鑰 `/etc/rallydrs/portal/keys/<專案>/<kid>.key`（只有入口網站與 root 可讀），公鑰 `/etc/rallydrs/<專案>/portal.pub` |
| 專案登記資料 | `/etc/rallydrs/portal/projects.d/<專案>.json`，由 root 以 `flask portal-info` 產生（專案名稱、網址、kid、版本、登入方式、角色與權限矩陣） |

入口後台分頁（標準順序）：系統狀態、AD 驗證、帳號管理、登入安全、稽核紀錄、代理權限、備份還原、HTTPS 憑證、通知、AI 設定、專案、
系統資訊、版本紀錄。入口只開放這些頁面，其餘網址一律 404（`app/portal/__init__.py` 的 `PORTAL_ENDPOINTS`，測試逐一檢查）。

## 誰能做什麼

| 身分 | 入口 | 專案 |
|---|---|---|
| 平台管理員（`--platform-group` 指定的 AD 群組成員，含巢狀；或平台緊急帳號） | 入口後台全部分頁；帳號管理（各專案的角色、系統管理員、停用帳號） | 依授權的角色；平台緊急帳號在每個已登記的專案都是本機緊急帳號（`admin`） |
| 專案的系統管理員（在入口被授權） | 卡片頁；可用「後台」進入專案後台 | 專案的系統設定（AD 驗證、登入安全除外）；「專案成員」唯讀 |
| 一般成員 | 卡片頁（只列出有授權的專案） | 依授權的角色 |
| 沒有任何授權的 AD 帳號 | 歡迎頁「帳號已建立，等待平台管理員開通專案權限。」 | 不能進入 |

- 平台管理員群組在安裝時以 `sudo rallydrs portal install --platform-group "CN=<群組>,OU=Groups,DC=example,DC=com"` 指定，
  之後在入口後台「AD 驗證」修改（需要再次確認身分；儲存後自己不再是成員時拒絕）。群組 DN 不放進 repo。
- 沒有指定群組時只有平台緊急帳號能管理入口（健康檢查列為注意）。
- 角色的意義（誰能核准、結案、刪除）仍由各專案決定：入口的授權表依各專案登記的角色清單與權限矩陣顯示。

## 信任模型

入口是所有專案共同信任的登入點，與 nginx、憑證同一層，需比照主機層保護。

| 被入侵的是 | 能做到 | 做不到 |
|---|---|---|
| 一個專案（`rallydrs_<p>` 帳號） | 讀寫自己專案的資料；向入口內部 API 查詢**自己專案**的成員與自己專案發出的工作階段 | 簽發任何進入票（專案只有公鑰）；讀入口資料庫或其他專案；以 API 測試任意帳號的密碼（`/v1/reauth` 只接受「持有該專案的有效入口工作階段的本人」） |
| 入口內部 API（`rallydrs-portal-api`） | 讀寫入口資料庫、驗證密碼；因此可以改寫帳號或工作階段，間接取得入口網站的平台管理員權限，再由入口網站簽發進入票——**影響與入口網站相同** | 直接讀進入票私鑰（`InaccessiblePaths=`）或入口網站簽署 cookie 的 `SECRET_KEY`（`UnsetEnvironment=`）；寫入任何專案 |
| 入口網站（`rallydrs_portal`） | 以任何身分簽發任何已登記專案的進入票 | 讀寫專案的資料庫或檔案；寫入 `/etc/rallydrs/<專案>/` |

內部 API 與入口網站用同一個系統帳號與資料庫帳號，兩者的隔離只是減少直接取得金鑰的途徑，不是安全界線；
入口網站與內部 API 都比照主機層保護（只聽本機 socket／nginx，AD 連線只用 LDAPS）。

因應方式：

- 專案自己記錄每一次進入（稽核「從入口進入」：角色、系統管理員、後台、登入方式、psid 與 jti 雜湊前綴、IP）。
- 入口讓某人的權限提升時，專案同步後記「入口權限提升」，並可透過專案自己的 Teams 通知（「專案成員」頁的開關）。
- `sudo rallydrs audit-reconcile [--days 7]` 比對每個專案接受的進入票都由入口發出；有不是入口發出的就列為危險。
  入口的發出紀錄只保留 30 天（`--days` 最多 30）；入口還原後，還原之前的進入紀錄無法比對，只列為「無法比對」。
- 金鑰不在任何備份裡；懷疑外洩時 `sudo rallydrs portal rotate-key --all`。

## 進入專案（交接）

1. 卡片的「進入」/「後台」連到專案的 `/portal/start?bo=0|1`（專案還沒有登入時開任何頁面也會到這裡，`/admin` 開頭的網址帶 `bo=1`）。
2. 專案產生隨機 state 存在這個瀏覽器的專案工作階段，轉到入口 `/go/<專案>?n=<sha256(state)>&bo=…`。
3. 入口檢查：已登入（後台進入要用後台登入）、專案已登記且使用入口登入、版本相容、有授權且帳號沒有停用、後台進入時角色可以進後台。
   通過後簽發進入票、記錄發出紀錄，以自動送出的表單 **POST** 到專案的 `/portal/enter`（票不會出現在網址、瀏覽紀錄或記錄檔）。
4. 專案驗證進入票（下一節），在同一個交易中記下 jti、同步這個人的資料、建立工作階段，再回到原本要開的頁面。

失敗時專案顯示「登入連結無效或已過期，請回入口重新進入。」與「回入口」，稽核「入口登入連結無效」（同一來源同一原因每分鐘最多一筆）。

## 進入票協定 v1

```
RDT1.<kid>.<payload>.<sig>
payload = base64url（無補位）的 UTF-8 JSON（鍵排序、無空白）
sig     = base64url(Ed25519 簽章，簽的是 b"rallydrs-ticket\x00v1\x00" + kid + b"." + payload)
```

- 最長 4096 位元組；`kid` = 原始 32 位元組公鑰的 sha256 前 16 個十六進位字。
- 驗證順序（每一步失敗都拒絕）：格式 → kid 在 `portal.pub` → **先驗簽章再解析 JSON** → 鍵完全相符、型別嚴格（布林不是整數）→
  `typ`、`iss`（= `DR_PORTAL_URL`）、`aud`（= 專案代號）、`iid`（= 專案的系統實例識別碼）→ 時間 → nonce 與這個瀏覽器的 state →
  角色規則 → 寫入 jti（重複 = 重送攻擊）。
- 時間：`iat` 不晚於現在 + 5 秒、`exp` 不早於現在 − 5 秒，且 `exp − iat` 不超過 60 秒（專案自己限制，不論簽了多久）。
  入口簽發的有效時間預設 30 秒（入口後台「登入安全」的「進入票有效時間」，10–60 秒）。
- 宣告（全部必填，不認得的鍵拒絕）：`typ`、`iss`、`aud`、`iid`、`iat`、`exp`、`jti`、`nonce`、`sub`（入口帳號編號）、`usr`、`name`、
  `email`、`amr`（`ad` / `local`）、`role`、`sa`、`bo`、`gver`（授權版本）、`psid`（入口工作階段的公開編號）、`idle`、`abs`、`grace`。
- 角色：`guest` 不會出現在票裡；`admin`（本機緊急帳號）只接受 `amr=local`；`sa` 只在角色可擔任系統管理員時套用；
  `bo`（以後台身分進入）只給可進後台的角色或系統管理員。
- 版本：專案在 `flask portal-info` 與 `/healthz`（`portal_protocols`）列出接受的版本，入口在 `/v1/hello` 列出自己的版本，
  入口用兩邊都有的最高版本簽發。新增 v2 的版本仍接受並簽發 v1；要等入口的健康檢查顯示每個專案都接受 v2，之後的版本才能移除 v1。

## 每一次專案請求的檢查

- 入口登入的專案工作階段，每次請求都向入口內部 API 確認（`/v1/check`，同一個 worker 快取 2 秒）。
- 入口登出、入口工作階段逾時、帳號停用、授權移除、角色或系統管理員變更（授權版本 `gver` 不同）、入口還原備份後，
  專案在下一個請求就刪除工作階段：GET 自動回入口重新進入（入口仍登入時不用輸入密碼，帶著新的角色回來）；
  POST 顯示「權限已變更，請重新操作。」；背景請求回 401。
- 入口內部 API 無法連線時，已登入的工作階段在最後一次確認後還能用「寬限」時間（預設 300 秒，入口後台「登入安全」0–1800 秒，0 = 立即登出），
  頁面上方顯示「入口暫時無法連線。你已登入的工作階段可使用到 HH:MM；需要再次確認身分的操作暫時無法執行。」；
  超過後顯示「入口暫時無法確認登入狀態，請稍後再試。」（工作階段保留，入口恢復後可繼續）。
- 入口網站停止（`sudo rallydrs portal stop` 或升級中）時，`https://drs.rallytech.com.tw/` 顯示靜態替代頁
  「入口暫時無法使用，請稍後再試；緊急時請洽主機管理員。」；內部 API 仍在時專案照常使用。

## 成員同步

專案的維護背景服務每 5 分鐘（以及入口的名單版本變更、`portal-enable`、還原備份後）從 `/v1/members` 取得這個專案的成員：

- 以入口帳號編號對應專案的使用者，第一次以帳號名稱綁定；帳號名稱已綁定到另一個入口帳號時略過並列為「帳號連結衝突」。
- 更新名稱、Email、角色與系統管理員；角色不再是二線管理員時自動撤銷他的代理（與原本帳號管理相同）。
- 名單中沒有的人改為訪客（沒有權限；日報上的作者、核准人等紀錄仍然有效，使用者資料不刪除）。
- 一次會讓 3 人以上、而且超過一半的成員失去權限時暫停套用，健康檢查列為危險；確認是預期的變更後執行
  `sudo rallydrs --project <p> flask portal-sync --force`。
- 核准人、撰寫人、Teams @提及與代理的選單都來自同步的名單，沒進過專案的成員也會出現；訪客不會出現。

## 登出與確認身分

- 在專案或入口按「登出」都是全部登出（入口與所有專案）；頁首的「入口」連結切換專案，不會登出。
- 刪除正式文件、還原、刪除或下載備份前的確認身分，專案把帳號密碼交給入口內部 API 驗證（AD 帳號用 AD 密碼，平台緊急帳號用入口的密碼），
  只能確認目前登入的本人，失敗次數計入入口的登入鎖定。入口無法連線時不執行該操作。

## 金鑰與更換

- `sudo rallydrs portal enroll --project <p> | --all`：產生（已有就沿用）專案的金鑰並寫入 `portal.pub` 與登記資料。安裝時自動執行。
- `sudo rallydrs portal rotate-key --project <p> | --all`：新公鑰先加入 `portal.pub`（專案同時接受新舊兩把）→ 入口改用新私鑰 →
  等舊票過期（預設 120 秒）→ 移除舊公鑰與舊私鑰。兩邊依檔案修改時間重新讀取，不需要重新啟動；入口與專案都記稽核。
- 健康檢查：專案目錄下出現任何私鑰檔時列為失敗；金鑰超過 365 天列為事件。

## 救援

入口無法使用時，主機管理員以 root 對單一專案產生一次性的登入連結（入口的服務、資料庫與金鑰都不可用時也能用）：

```bash
sudo rallydrs --project <p> rescue-link [--user <帳號>] [--admin] [--minutes N]   # 預設 10 分鐘，最多 60
sudo rallydrs portal rescue-link [--user <帳號>] [--admin]                        # 入口本身
```

- 連結只顯示一次，資料庫只存雜湊；開啟後先顯示確認頁，按「進入」才使用（只能用一次）。
- 救援登入的頁面上方有紅色提示「主機救援登入（由主機管理員以 root 指令產生），HH:MM 自動登出。」；不能執行需要確認身分的操作
  （還原請用 `sudo rallydrs --project <p> restore`）。產生與使用都記稽核，並可透過專案的 Teams 通知。
- 平台緊急帳號忘記密碼：`sudo rallydrs portal flask create-admin --username <帳號>`。
- 入口長時間無法使用：`sudo rallydrs --project <p> portal-disable` 退回專案自己的登入（見 deploy.md「退回」）。

## 同一個網域

入口與所有專案必須在同一個上層網域（`drs.rallytech.com.tw` 與 `<專案>.drs.rallytech.com.tw`）：專案的 cookie 是 `SameSite=Lax`，
入口送到專案的 POST 是同站請求才會帶著專案的 cookie（驗證 state）。不同網域時專案的健康檢查列為失敗。
憑證要涵蓋 `drs.rallytech.com.tw` 與 `*.drs.rallytech.com.tw`。

## 內部 API

只聽 Unix socket；資料夾 `/run/rallydrs-portal`（0750 `rallydrs_portal:rallydrs_portalc`）擋住其他帳號。專案的網頁與維護服務以
`SupplementaryGroups=rallydrs_portalc` 取得連線權限（寫在每個專案的 drop-in `rallydrs-<web|maint>@<專案>.service.d/40-rallydrs-portal-client.conf`；`/etc/group` 裡沒有成員；專案的 OCR 與 AI 服務沒有）。
呼叫者由核心回報的 uid 判斷是哪個專案，請求內容不帶專案代號；每個專案每秒 50 次（可突發 200）。

| 端點 | 用途 |
|---|---|
| `GET /v1/hello` | 服務、版本、接受的進入票版本、寬限與進入票有效時間 |
| `POST /v1/check` `{psid, sub, gver}` | 這個專案發出的入口工作階段是否仍有效（無效原因：`unknown`、`disabled`、`logged_out`、`expired`、`grant_removed`、`gver_changed`；入口還原備份後所有工作階段都已刪除，回 `logged_out`） |
| `GET /v1/members` | 這個專案的成員（有授權且未停用的帳號，加上所有平台緊急帳號） |
| `POST /v1/logout` `{psid}` | 登出（只限這個專案發出的工作階段） |
| `POST /v1/reauth` `{psid, username, password, purpose, ip}` | 確認身分（只限本人；計入入口的登入鎖定；密碼不寫入記錄） |

請求內容最多 4 KB、欄位完全相符、型別嚴格；沒有任何端點能寫入帳號、授權或設定。

## 稽核代碼

- 入口：`project_enter`「進入專案」、`project_enter_denied`「拒絕進入專案」、`reauth_ok`「身分確認（專案）」、
  `reauth_fail`「身分確認失敗（專案）」、`grant_set`「專案權限」、`grant_copy`「複製權限」、`user_create`「建立帳號」、
  `user_disable`「停用帳號」、`user_enable`「啟用帳號」、`platform_group`「平台管理員群組」、`import_accounts`「匯入帳號」、
  `import_login_config`「匯入登入設定」、`key_enroll`「專案金鑰」、`key_rotate`「更換專案金鑰」、`tls_request`、`tls_apply`，
  以及沿用的登入、登入安全、緊急帳號、設定、備份還原、升級代碼。
- 專案：`portal_enter`「從入口進入」、`portal_reject`「入口登入連結無效」、`portal_sync`「入口同步」、`portal_revoke`「入口撤銷工作階段」、
  `portal_privilege`「入口權限提升」、`rescue_link`「產生救援連結」、`rescue_login`「救援登入」、`auth_mode`「登入方式切換」、
  `key_enroll`、`key_rotate`。

## 版本相容

| 入口 | 專案 | 結果 |
|---|---|---|
| 未安裝 | v5.1 / v5.2（本機登入） | 與 v5.1.0 相同；v5.2 專案的健康檢查列事件「入口尚未安裝」 |
| v5.2 | v5.1 | 卡片「此專案尚未改用入口登入」；`portal import` 拒絕「請先升級此專案到 v5.2.0 以上」 |
| v5.2 | v5.2（本機登入） | 卡片連到專案原網址；可以匯入與切換 |
| v5.2 | v5.2（入口登入） | 正常 |
| 較新 | v5.2（入口登入） | 有共同的進入票版本就能使用 |

先升級入口，再升級專案。升級後的檢查（`_post_upgrade`）在兩邊沒有共同版本時自動退回原本的程式。
