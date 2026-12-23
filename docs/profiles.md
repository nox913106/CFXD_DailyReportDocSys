# 文件格式設定檔（Profile）

每個專案的日報「長什麼樣子」放在一份文件格式設定檔：文件編號、工作表、CheckList 範本的儲存格位置、封面與截圖的文字、
檢查規則、Mail / SharePoint 預設值、OCR 讀取時鐘的位置，以及檢查項目與截圖章節的主檔。
程式（版面、繪圖、流程）所有專案共用，設定檔只有資料（TOML 與 JSON），**不含也不載入任何程式碼**。

- 完整範例：[`app/profile/builtin/cfxd/profile.toml`](../app/profile/builtin/cfxd/profile.toml)（CFXD，內建）、
  [`tests/profiles/demo/profile.toml`](../tests/profiles/demo/profile.toml)（虛構專案，示範單一文件編號、沒有敘述句、不計 New / Known / False、不做 OCR）。
- 主機上的安裝、更新與 PDF 比對見 [deploy.md](deploy.md#文件格式設定檔)。

## 放在哪裡

| 種類 | 位置 | 說明 |
|---|---|---|
| 內建 | `app/profile/builtin/<代號>/`（repo 內） | 內容已公開的格式，目前只有 `cfxd` |
| 主機 | `/etc/rallydrs/<專案>/profile/`（root:rallydrs_<專案>，目錄 0750、檔案 0640） | 客戶自有、不公開的格式（含由下列「部分」組合出來的），會一起備份 |
| 部分 | `app/profile/partial/<代號>/`（repo 內，只有格式） | 格式可公開、檢查清單（設備清冊）不可公開的客戶（`te`） |

部分設定檔由主機上的 CheckList 範本產生檢查清單後，放進上表的「主機」目錄：

```bash
# 安裝（專案尚未安裝時）或更換範本 / 套用新版格式（已安裝時），同一行
sudo bash /opt/rallydrs/cfxd/scripts/partial-profile.sh te /path/to/CheckList.xlsx
```

用的是哪個專案目錄的腳本，格式就以那個專案目前的版本為準（先升級它）。之後 `rallydrs --project te upgrade`
（或後台的升級按鈕）會在格式有變時，用主機上的範本重新組合。已經寫進資料庫的檢查項目不會因此改動。

**repo 是公開的**：客戶的範本、PDF、真實資料與不公開的文字一律不能放進 repo，只能放在主機的設定檔目錄。
服務帳號可以寫入的設定檔目錄或檔案，正式環境拒絕載入。

一個目錄的內容：

```
profile.toml                  設定（下表）
seed/checklist.json           檢查項目（可為 []，之後在「檢查項目」頁逐項新增）
seed/screenshot_sections.json 截圖章節 [[代碼, 標題], …]
```

## 選用規則

每個程序啟動時載入一份，之後不能更換（沒有任何頁面或設定可以切換）。修改設定檔後要重新啟動服務才生效。

| app.env | 結果 |
|---|---|
| `DR_PROFILE=<代號>` | 內建設定檔 `app/profile/builtin/<代號>/` |
| `DR_PROFILE=<代號>`、`DR_PROFILE_DIR=/etc/rallydrs/<專案>/profile` | 主機設定檔；`profile.toml` 的 `id` 必須等於 `DR_PROFILE` |
| 都沒有設定 | 與專案代號（`DR_PROJECT`）同名的內建設定檔；沒有時拒絕啟動（開發 / 測試模式用 `cfxd` 並記錄警告） |

`rallydrs` 安裝時會寫入這兩個值（`install --profile`），平常不需要手動修改。

## 資料庫綁定

資料庫的 `app_setting` 記錄 `profile_id`，服務啟動時確認與載入的設定檔相同，不同就拒絕啟動：

| 資料庫 | 結果 |
|---|---|
| `profile_id` 與設定檔相同 | 正常 |
| `profile_id` 不同 | 拒絕啟動：「資料庫屬於文件格式設定檔「…」，目前載入的是「…」」 |
| 沒有記錄、資料庫是空的 | `flask seed` 記錄目前的設定檔，再寫入它的主檔 |
| 沒有記錄、已有資料、設定檔是 `cfxd` | v5.1.0 以前的資料庫都是 CFXD 的資料：`flask seed` 記錄 `cfxd` |
| 沒有記錄、已有資料、其他設定檔 | 拒絕啟動；還沒有日報時用 `profile adopt` 以新設定檔的主檔重建 |

已有日報的專案不能更換設定檔。備份的 `meta.json` 記錄設定檔（代號、版本、sha256、來源），
還原其他設定檔的備份會被拒絕（v5.1.0 以前的備份：專案 `cfxd` 與 v4 舊備份視為 `cfxd`，其他提醒後繼續）。

設定檔的 sha256（`profile.toml` 與兩個種子檔）顯示在 `flask profile show`、健康檢查、備份 `meta.json` 與正式 PDF 的發送紀錄；
**不會**寫進 PDF，也不在日報內容的 SHA-256（浮水印）中。

## 哪些在設定檔、哪些不在

| 每個設定檔 | 所有專案共用（不在設定檔） |
|---|---|
| 文件編號公式（基準日、序號、格式、承包商編號） | 浮水印、公司名稱、文件機密等級 |
| 工作表、N / W / F / Note 欄、Alarm Summary 儲存格 | 封面與截圖的版面（座標、字型、行高以外的尺寸） |
| 封面、截圖、PDF 標題與檔名的文字 | Excel 列印引擎的校正值 |
| 記錄欄位與每列高度、告警類別 | OCR 引擎本身（設定檔只決定讀哪裡、是否啟用） |
| 檢查規則（敘述句或逐欄、告警數量規則、同義詞） | 登入、AD、帳號、登入安全（在平台入口設定，所有專案共用，見 [portal.md](portal.md)） |
| Mail 主旨、SharePoint 資料夾、追蹤表名稱、戰情室關鍵字的預設值 | 系統設定頁的其他設定 |
| 檢查項目與截圖章節主檔 | |

系統設定頁儲存過的值優先於設定檔的預設值（資料庫 > app.env > 設定檔 `settings_defaults` > 程式預設）；
之後修改設定檔的預設值，不會改到已經儲存過的設定。

## profile.toml 鍵值

除了標示「選填」的鍵，每個鍵都必須填寫；設定檔要寫出它印出的每一個字，不會從其他設定檔繼承。
不認得的鍵會被拒絕。整數與小數分開保存（`260` 與 `260.0` 不同），列高照原本的數字寫。

| 區段 | 鍵 | 說明 |
|---|---|---|
| （最上層） | `profile_format` | 固定 `1` |
| | `id` | 代號，`^[a-z][a-z0-9_-]{1,31}$` |
| | `version` | 設定檔版本；修改這個檔案或種子檔時調高 |
| `[identity]` | `display_name` | 專案顯示名稱（app.env 沒有 `DR_PROJECT_NAME` 時使用） |
| | `project_title`、`document_title`、`contractor` | 文字中的 `{project_title}` 等 |
| `[doc_sequence]` | `base_date`、`base_seq` | 序號 = `base_seq` + (日期 − `base_date`) 天數 |
| `[[doc_numbers]]` | `field` | 第 1 筆必須是 `doc_no`；第 2 筆（選填）是 `contractor_doc_no` |
| | `label` | 畫面與錯誤訊息的名稱 |
| | `format`、`offset` | 例如 `"XX-{seq:06d}"`；值 = format(seq + offset)，最多 64 字 |
| | `import_regex` | Excel 匯入時找文件編號 |
| | `former_formats`（選填） | 以前用過的編號寫法（例如改正拼字前）。匯入的 Excel 各工作表一致使用舊寫法、且序號符合該日期時接受，日報沿用當初發出的編號；`import_regex` 要同時比對得到 |
| | `import_missing` | `warn`（Excel 沒有編號時提醒）或 `auto`（自動補上） |
| `[report]` | `default_issue_purpose`、`default_inspection_time`、`inspection_time_formats`、`import_time_format` | 新日報的預設值與時間格式 |
| | `narrative` | 是否有「問題 / 現場記錄」的說明文字；`false` 時兩個預設說明必須是 `""` |
| | `default_inspection_summary`、`default_onsite_summary` | 預設說明文字 |
| | `alarm_counts` | 是否計 New / Known / False Alarm |
| | `copy_fields` | 「新增日報」從前一份複製的欄位 |
| `[[sheets]]`（1–8 張） | `key` | 資料庫與網址用的代碼，`^[a-z][a-z0-9_]{0,15}$` |
| | `title`、`workbook_sheet`、`alarm_category` | 網頁標題、範本工作表名稱、告警類別 |
| | `columns` | `{ normal, warning, failed, note }` 欄位字母 |
| | `show_location` | 是否顯示 Location 欄 |
| `[workbook]` | `template_display_name`、`import_glob` | 範本檔名（顯示用）、匯入檔名樣式（說明文字） |
| | `print_sheets`、`checklist_outline` | PDF 列印的工作表與書籤 |
| | `docno_scan_rows`、`header_labels`、`header_value_span`、`chart_anchor_header` | 範本表頭與圖表的定位 |
| | `match_excel_print`（選填） | `true`：範本固定文字超出列高時只印放得下的行；填入備註、告警時依實際換行結果加高列（沒有空格的中文也換行）、壓扁且不屬於任何統計表的圖不印、圖例的整數百分比加總為 100%（同 Excel 列印） |
| `[workbook.alarm_summary]` | `sheet`、`date_cell`、`time_cell`、`revision_cell`、`author_cell`、`first_row`、`style_row_offset`、`no_column`、`columns`、`presence_columns`、`wrap_columns`、`same_text_columns`、`line_height`、`print_area_start`、`false_alarm_yes` | Alarm Summary 的讀取（匯入）與填寫（PDF）用同一組設定。`doc_no_cell`（選填）：範本用公式組文件編號時，填寫 PDF 以日報的編號覆寫該儲存格 |
| `[records.shift]` | `section_title`、`section_height`、`rows` | 值班列：`{ label, value, height, required }`；`value` 為 `first_line_officer`、`second_line_support`、`approver`、`author`；`required`（選填）為 `錯誤` 或 `警告` |
| `[records.issue]`、`[records.onsite]`、`[records.system_update]`、`[records.true_alarm]` | `section_title`、`editor_title`（true_alarm 沒有）、`section_height`、`fields` | 欄位：`{ key, label, height, main, kind, image_height }`；`key` 必須是資料表的欄位；每區正好一個 `main = true`；`kind = "photo"` 只用於 onsite（最多 1 個）與 true_alarm（正好 1 個） |
| `[records.alarm_row]` | `fields` | 告警表的欄位名稱 |
| `[cover]` | `na_text`、`header_line1`、`header_line2`、`title_lines`、`identity_rows`、`contents_title`、`contents`、`tables_title`、`tables`、`revision_title`、`revision_heads`、`revision_bullet`、`reports_control_heads`、`headings`、`alarm_count_lines`、`outline_root`、`outline` | 封面文字。`contents` 6 項（`lot, rev, s1..s4`）、`tables` 4 項、`headings` 4 項、`outline` 7 項、`identity_rows` 1–10 項；`alarm_counts = false` 時 `alarm_count_lines = []` |
| `[cover.layout]`（選填） | `record_table_top_without_narrative`、`true_alarm_table_top_without_counts` | 關閉 `narrative` / `alarm_counts` 時必填：表格起始高度（pt） |
| | `section_heading_top`、`revision_table_top`、`reports_table_top`、`reports_header_height`、`reports_min_rows` | 選填：章節標題高度、修訂表與 Reports Control 表的位置、表頭高度、最少列數（沒寫就是內建版面） |
| `[screenshots]` | `header_line1`、`header_line2`、`title`、`ui_title`、`outline_root`、`contents_title`、`page_breaks`、`legacy_zwsp` | 截圖報告的文字與換頁章節；`title` 可用 `\n` 指定換行 |
| | `level2_x`、`image_sections`（選填） | 第二層章節標題的左緣；有子章節、但本身也要放截圖的大章節（未上傳時提醒） |
| `[screenshots.summary]`（選填） | `title`、`groups = [{ title, items = [...] }]` | 截圖報告最後的文字總結章節（章節 → 群組 → 項目）。日報多一個同名分頁，一行一則條列；要隨「新增日報」帶入前一天的內容，把 `screenshot_summary` 加進 `report.copy_fields` |
| `[ocr]` | `enabled`、`date_order`（`MDY` / `DMY`）、`regions` | `regions`：`{ name, box = [x0, y0, x1, y1] }`（0–1 的比例）；`enabled = false` 時不排入辨識、不檢查截圖日期 |
| `[checks]` | `record_check` | `narrative`（依說明文字）或 `fields`（逐欄：主要欄位空白而其他欄位有填時錯誤） |
| | `no_issue_re`、`no_onsite_re` | 敘述句模式判斷「沒有問題 / 沒有現場作業」 |
| | `alarm_total_rule` | `counts`（New + Known + False = 告警項數）或 `wf_equals_rows`（Warning + Failed 勾選數 = 告警項數） |
| | `equivalent_words` | 比對 Reason / Note 時視為相同的詞，例如 `[["offline", "down"]]` |
| | `not_launched_re`、`approver_required` | 「尚未正式上線」的備註、未指定核准人的嚴重度 |
| `[check_report]` | `type`、`import_docno_re` | 檢查結果.md 的 `type`；`flask import-check-md` 只匯入符合的文件編號 |
| `[pdf]` | `filename`、`purpose_fallback`、`title`、`reissued_by` | PDF 檔名（也是 SharePoint 檔名與 Mail 的 `{filename}`）、`/Title`、匯入日報的浮水印文字 |
| `[settings_defaults]` | `sp_folder`、`mail_subject`、`tracking_name`、`tracking_folder`、`mail_body`、`warroom_known_keywords`、`warroom_types`、`reminder_time`、`deadline_time` | 系統設定的預設值（只能用這些鍵；AD、登入安全等不能放） |
| `[ai]` | `prompt_subject` | AI 提示詞第一行的專案名稱 |
| `[ui]` | `landing_lead`、`checklist_title`、`second_line_placeholder`、`import_example_date`、`short_doc_no_parts`、`section_titles` | 網頁上的說明文字 |
| `[seed]` | `checklist`、`screenshot_sections` | 種子檔的相對路徑（必須在設定檔目錄之下、副檔名 .json） |

### 文字中的欄位（placeholder）

文字用 `{欄位}` 代入，只能用下表的欄位（不能用屬性、索引或 `!r`；可用格式，例如 `{seq:06d}`）。
使用者輸入的內容只會當成值代入，不會被當成格式。載入時以範例值試產生一次：格式不適用欄位的型別
（例如 `{author:d}`；`revision`、`alarm_*` 是整數，其餘是文字）就是格式錯誤。截圖附件的文字與封面用同一組欄位。

| 鍵 | 可用的欄位 |
|---|---|
| `doc_numbers[].format` | `seq` |
| `pdf.filename` | `doc_no`、`contractor_doc_no`、`revision`、`purpose`、`date`、`seq`（文件編號結尾的數字，例如 `{seq:07d}`） |
| `pdf.title` | `doc_no`、`contractor_doc_no` |
| `cover.*`、`screenshots.*` 的文字 | `doc_no`、`contractor_doc_no`、`issue_purpose`、`revision`、`date_dot`、`author`、`approver`、`month_label`、`month_label_upper`、`project_title`、`document_title`、`contractor`、`alarm_new`、`alarm_known`、`alarm_false` |
| `ai.prompt_subject` | 不能有欄位（純文字） |

### 檢查規則摘要

載入時檢查，有錯就拒絕啟動並列出前 10 項（例如 `文件格式設定檔 te 格式錯誤：sheets[1].columns.note：…`）：

- 文件編號：1 或 2 筆；`format` 代入序號 0、1、500、999999 後必須符合 `import_regex`，最多 64 字。
- 工作表：代碼不重複、不是保留字；欄位字母 `A`–`ZZZ`；每個 `workbook_sheet` 與 Alarm Summary 都在 `print_sheets` 中。
- 記錄欄位必須是資料表的欄位（啟動時對照資料表）；`main` 與 `photo` 的數量如上。
- `narrative = false` 需要 `record_check = "fields"` 與 `cover.layout.record_table_top_without_narrative`；
  `alarm_counts = false` 需要 `alarm_count_lines = []`、`alarm_total_rule` 不是 `counts`、`cover.layout.true_alarm_table_top_without_counts`，
  `copy_fields` 不能有 `alarm_false`。
- 正規表示式都要能編譯；`pdf.filename` 代入範例值後只能有英數字、`.`、`-`、`_`、空白，不能有 `/`。
- 種子檔：每列檢查項目的欄位齊全、`sheet` 是設定檔的工作表；章節代碼不重複、格式 `1` 或 `1.2`。
  `page_breaks`、`legacy_zwsp` 列出但種子檔沒有的章節只記錄警告。

## 依客戶範本建立設定檔

1. 複製 `tests/profiles/demo/` 到主機以外的工作目錄（不要放進 repo），改 `id`、`version = "1.0.0"`。
2. 依客戶的 CheckList 範本填 `[[sheets]]`（工作表名稱、N / W / F / Note 欄）、`[workbook]` 與 `[workbook.alarm_summary]`
   （日期、時間、版次、記錄者儲存格、第一列、各欄字母）。
3. 依客戶的範例 PDF 填文件編號（基準日與序號：任選一份已知日期的文件編號換算）、封面與截圖文字、PDF 檔名與 `/Title`。
4. 決定 `narrative`、`alarm_counts`、`record_check`、`alarm_total_rule`、`ocr.enabled`，關閉時補上 `[cover.layout]`。
5. 產生 `seed/checklist.json`：`python tools/checklist/from_xlsx.py <目錄> <CheckList.xlsx>`（依 `[[sheets]]` 與各表的
   「No.」表頭列讀取；欄位規則見該檔開頭的說明）。也可先用 `[]`，之後在「檢查項目」頁新增。另建 `seed/screenshot_sections.json`。
6. 檢查：`sudo rallydrs --project <專案> profile check <目錄>`（不變更任何東西；專案尚未安裝時，
   用這台主機其他已安裝專案的程式檢查）；開發環境在程式目錄執行 `python -m app.profile check <目錄>`
   （不啟動網頁程式，不需要資料庫與 app.env）。
7. 新專案安裝：`sudo rallydrs --project <專案> install --profile <代號> --profile-dir <目錄>`。
   用客戶範本建立幾份日報、匯出 PDF，與客戶的範例 PDF 逐頁對照。

## 修改設定檔

**設定檔會改變 PDF 的內容。** 修改後：

1. `sudo rallydrs --project <專案> profile check <目錄>`
2. `sudo rallydrs --project <專案> profile install <目錄>`（同一個代號；停止服務、換檔、重新啟動）
3. `sudo rallydrs --project <專案> pdf-verify --archive-only --limit 10`：已發出的正式 PDF 若仍「相同」，代表修改沒有影響舊日報；
   「不同」的要確認是不是預期的變更。

修改內建的 `cfxd` 設定檔要走程式改版（commit、CHANGELOG），升級前一樣執行 `pdf-verify`。
