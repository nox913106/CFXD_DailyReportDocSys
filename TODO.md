# 待辦事項

尚未動工、等待決定或資料的項目。動工時移到對應版本的 CHANGELOG，並從這裡刪除。

## 1. 導入 TotalEnergies 日報（預計 v5.10.0）

**狀態**：等待資料。v5.1.0 已完成文件格式設定檔（見 [docs/profiles.md](docs/profiles.md)），TE 的格式放在主機的
`/etc/rallydrs/te/profile/`（不公開，不放進 repo）。

參考 RLY-ITO_DDoc_compare 的 TE 設定：沒有 New / Known / False 計數、沒有敘述句、沒有 Jira，
工作表只有 Alarm Summary / Software / Physical devices，文件編號格式與 CFXD 不同。

**v5.1.0 已支援並以 demo 設定檔測試**：單一文件編號；不計 New / Known / False，改用 W+F 勾選數與告警項數相符的規則；
逐欄檢查記錄；沒有說明文字；值班列（含 Document Control）全部必填；沒有 Jira 欄；同義詞（equivalent_words）；
兩張工作表與不同位置的 Alarm Summary；不做 OCR；主機上的設定檔；資料庫綁定（不會寫入 CFXD 的主檔）。

**動工前需要的資料**：

- TotalEnergies 的 CheckList Excel 範本與一份範例 PDF（不放進 repo）
  - 工作表名稱、N / W / F / Note 欄、Alarm Summary 儲存格與第一列、表頭文字
  - 是否有 Summary 工作表、是否有 Location 欄
- 文件編號規則：基準日與序號、公司代碼
- 封面與截圖的文字、PDF 檔名與 `/Title`、截圖章節清單與換頁
- 檢查項目（由 TE 的 Excel 轉成 `seed/checklist.json` 的工具在 v5.10.0 製作）
- 幾張匿名的截圖樣本（OCR 讀取時鐘的位置與日期格式依此設定，不對會誤判「日期不符」擋住送審）
- 核准人、SharePoint 資料夾、收件人與信件內容、是否使用追蹤表
- TE 專用的 Microsoft 365 應用程式註冊、Teams Workflow 網址與 AI 金鑰（各專案不共用）

**可能需要的程式擴充**（新增選填的設定檔鍵，預設值讓 CFXD 維持相同，由 golden 測試保護）：封面版面座標（v5.1.0 留在程式中）、
跨日比對以 Item 編號對應。

主機端：`sudo rallydrs --project te install --name "TotalEnergies" --profile te --profile-dir <設定檔目錄>`，
DNS / 憑證涵蓋 `te.drs.rallytech.com.tw`；完成前用 `profile check` 檢查設定檔。

## 2. 封面版面自動比對工具

**狀態**：已提出，等待決定是否製作。

把系統產生的 PDF 與參考 PDF（原始 Word「另存為 PDF」）逐頁轉成圖片疊合比對，用顏色標出差異並列出各頁差異比例。
用於封面改版時的排版調整與驗收，以及每次升級時確認封面沒有被意外影響。

封面改版時請提供：新版 Word 匯出的 PDF、新版 .docx 原檔、一份填好真實內容（記錄多到跨頁）的範例、改版重點說明。

若常改的只是文字（標題、欄位名稱、表頭），可另外把這些文字移到「系統設定」，網頁上修改即可。

## 3. 備份加密與異地存放（ISO 27001 A.8.13 / A.8.24）

**狀態**：暫緩。目前備份仍放在本機（同一個儲存池），未加密。

**缺口**：備份與資料在同一個儲存池，儲存池出問題時會一起遺失；備份檔未加密，含全部日報、截圖，
勾選「包含 app.env」時還含 SECRET_KEY 與發送用憑證。

**預定做法**：

1. 備份密碼：備份還原頁設定，只存在主機、不放進備份；每次備份後以 AES-256 加密資料庫、檔案與 app.env，清單標示「已加密」。
2. 還原：同一台主機自動解密；換主機還原時先輸入同一組密碼。下載的是加密檔，另提供一行指令可在任何 Linux 解開。
3. 密碼遺失則無法還原，需另行保管（密碼管理工具或主管保存），由誰保管待決定。
4. 異地存放：備份位置改到另一個儲存池的虛擬硬碟或 NAS，並定期還原演練、留下紀錄。
5. 替代方案：備份放到本身已加密、有權限控管的 NAS，只取消「包含 app.env」，不另外加密。

## 4. 移除專案的本機登入（入口正式使用一段時間後）

**狀態**：等待入口正式使用一段時間（v5.2.0 為了退回而保留）。

移除專案本機登入（`AUTH_MODE=ldap`）、`password_hash`、`login_failure` 與專案 AD 設定（`ldap_*`、`login_*`、`session_*` 設定列）：

- 前提：所有專案都已 `portal-enable` 並穩定使用，確定不再需要 `portal-disable` 退回本機登入。
- 一併移除：專案的 `/login`、`/admin` 登入頁與本機緊急帳號路由、`create-admin` / `grant-admin` 指令、專案 `install` 的 AD 選項、
  `portal-disable` 與 `rollback-legacy`（或改為只在沒有入口的主機使用），以及本機登入的測試（改成入口登入的測試）。
- 資料：新的 Alembic 版本刪除這些欄位與設定列（先備份）；`migrate-legacy` 轉換 v4 主機後直接接到入口。
- 救援連結（`rescue-link`）保留。
