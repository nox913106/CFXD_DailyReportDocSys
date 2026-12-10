---
type: "cfxd-daily-report-check"
format_version: 1
doc_no: "CFXD-SCA-RLY-DPR-000954"
report_date: "2026-12-31"
revision: 2
stage: "manual"
report_status: "closed"
errors: 18
warnings: 8
infos: 4
baseline_doc_no: "CFXD-SCA-RLY-DPR-000953"
baseline_date: "2026-12-30"
generated_at: "2026-12-31T13:00:00"
source: "Rally_DailyReportSys"
---

# 日報檢查結果 — CFXD-SCA-RLY-DPR-000954 (2026-12-31)

| 項目 | 今日 | 比對基準（前一份已核准） |
|---|---|---|
| 文件編號 | CFXD-SCA-RLY-DPR-000954 | CFXD-SCA-RLY-DPR-000953 |
| 日期 | 2026-12-31 | 2026-12-30 |
| 版次 | 2 | 0 |
| 撰寫人 | Golden Author | Golden Author |
| 告警項數 | 16 | 16 |
| New / Known / False Alarm | 1 / 9 / 2 | 2 / 13 / 1 |

- 產生時機：手動重新產生（2026-12-31 13:00）
- 結論：有 18 項錯誤需要修正
- 錯誤 18、警告 8、提醒 4

## 總覽

| 步驟 | 檢查 | 錯誤 | 警告 | 提醒 |
|---|---|---|---|---|
| 一-1 | 告警摘要 ↔ 檢查表內容 | 14 | 3 |  |
| 一-2 | 告警數量與告警表 | 1 |  |  |
| 一-3 | 統計表 ↔ 檢查表勾選 |  |  |  |
| 一-4 | 檢查表勾選與備註 | 1 | 1 |  |
| 一-5 | 敘述 ↔ 記錄欄位 |  |  |  |
| 一-6 | 文件資訊（值班人員／核准人） |  |  |  |
| 一-7 | 截圖 | 1 | 3 | 3 |
| 一-8 | 其他 |  | 1 |  |
| 二-1 | 跨日一致性 | 1 |  | 1 |
| 二-2 | 告警差異：新增 2、解除 2、內容變更 1、延續 14 |  |  |  |
| 二-6 | 告警歷程（持續天數／上次發生） |  |  |  |

空白 = 沒有發現問題。

## 一、今日文件內部一致性

### 一-1 告警摘要 ↔ 檢查表內容

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | 告警#3 | ons-esxi-01.cfxd.local Alarm 3: status check reported warning | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#4 | Device 4 Alarm 4: status check reported warning | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#5 | Device 5 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#6 | ONS-STORE-01 Alarm 6: status check reported warning | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#7 | ONS-STORE-01 Alarm 7: status check reported warning | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#8 | ONS-STORE-01 Alarm 8: status check reported warning | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#9 | ONS-STORE-02 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#11 | ONS-NAS-01 Alarm 11: status check reported warning | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#12 | ONS-NAS-01 Alarm 12: status check reported warning | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#14 | ONS-HIST-01 Alarm 14: status check reported warning | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#15 | ONS-HIST-01 Alarm 15: status check reported warning | Reason「Known issue」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 告警#16 | ons-esxi-01.cfxd.local Alarm 16: status check reported warning | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | 檢查表「找不到 / 已勾 Normal」 | Alarm Summary 有此告警，但檢查表沒有對應的 Warning/Failed 勾選 |
| 錯誤 | 1.2 | Check Chart Status | 勾選「Failed」 Note「Chart not updating Service restarted at 10:20 Still failing」 | Alarm Summary「沒有」 | 檢查表勾選 Warning/Failed，但 Alarm Summary 沒有列出 |
| 錯誤 | 1.3 | CFXD_Cluster Storage space | 勾選「Failed」 Note「Deleted item result」 | Alarm Summary「沒有」 | 檢查表勾選 Warning/Failed，但 Alarm Summary 沒有列出 |
| 警告 | 告警#1 | CFXD_Cluster The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | 檢查表 Note「Cluster warning DRS imbalance on host 2」 | 告警 Reason 與檢查表 Note 不一致 |
| 警告 | 告警#10 | ONS-STORE-02 Alarm 10: status check reported warning | Reason「Known issue」 | 檢查表 Note「The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test.」 | 告警 Reason 與檢查表 Note 不一致 |
| 警告 | 告警#13 | ONS-HIST-01 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Known issue」 | 檢查表 Note「Collector restarted」 | 告警 Reason 與檢查表 Note 不一致 |

### 一-2 告警數量與告警表

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | — | 4 Daily Alarm Inspection | New+Known+False = 1+9+2 = 12 | Alarm Summary 16 項 | 告警計數與 Alarm Summary 項數不符 |

### 一-3 統計表 ↔ 檢查表勾選

沒有發現問題。

### 一-4 檢查表勾選與備註

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | 1.3 | ONS-HIST-01 Data updating | — | — | Normal / Warning / Failed 都沒有勾選 |
| 警告 | 1.2 | CFXD_Cluster Event Logs | 勾選「Warning」 | Note「(空白)」 | 勾選 Warning 但 Note 空白 |

### 一-5 敘述 ↔ 記錄欄位

沒有發現問題。

### 一-6 文件資訊（值班人員／核准人）

沒有發現問題。

### 一-7 截圖

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | 第2張 | 2 WhatsUp Gold VM Monitor | 文件日期「2026-12-31」 | 截圖「2026-12-30 9:01 AM」 | 截圖系統日期與文件日期不同 |
| 警告 | — | 16 ONS-OMSRVZ-FW | — | — | 1 個章節沒有上傳截圖 |
| 警告 | 第10張 | 6 Apex One | 文件日期「2026-12-31」 | OCR 讀到「9:06 AM 12/3?/2O26」 | 截圖上有日期，但 OCR 無法辨識，請人工看圖確認 |
| 警告 | — | — | — | OCR 背景服務處理中（約每張 1–2 秒） | 1 張截圖尚未完成日期辨識，結果出來前無法確認截圖日期 |
| 提醒 | 第1張 | 1 vCenter | — | 「2026-12-31, 2026-12-30」 | 時鐘區域讀到多個日期，請人工確認 |
| 提醒 | 1 張 | 3 PI System | — | 時間「9:05 AM」 | 截圖畫面只顯示時間、沒有日期（不是辨識失敗），無法驗證截圖日期 |
| 提醒 | 1 張 | 7 Tripwire | — | — | 截圖畫面沒有時鐘（全螢幕或裁切畫面，不是辨識失敗），無法驗證截圖日期 |

| 截圖總數 | 日期正確 | 日期不符 | 有日期但無法辨識 | 只有時間、畫面沒有日期 | 畫面沒有時鐘 | 等待辨識 |
|---|---|---|---|---|---|---|
| 42 | 37 | 1 | 1 | 1 | 1 | 1 |

<details><summary>截圖逐張明細</summary>

| 編號 | 對象 | 截圖日期 | 截圖時間 | 判定 |
|---|---|---|---|---|
| 第1張 | 1 vCenter | 2026-12-31, 2026-12-30 | 9:02 AM | 日期正確（taskbar） |
| 第2張 | 2 WhatsUp Gold VM Monitor | 2026-12-30 | 9:01 AM | 日期不符（taskbar） |
| 第3張 | 3 PI System | — | 9:05 AM | 只有時間、畫面沒有日期（taskbar） |
| 第4張 | 4.1 ACC | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第5張 | 4.2 AI | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第6張 | 4.3 DI | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第7張 | 4.4 Frame Sent | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第8張 | 5.1 Veeam Backup | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第9張 | 5.2 ONS-OMSRVZ-NAS Vestas VM Backup | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第10張 | 6 Apex One | — | 9:06 AM | 有日期但無法辨識（taskbar） |
| 第11張 | 7 Tripwire | — | — | 畫面沒有時鐘 |
| 第12張 | 8 Kiwi Syslog | — | — | 等待辨識 |
| 第13張 | 9 Record TS | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第14張 | 10 3PAR Store Server | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第15張 | 11 HPE Store | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第16張 | 12 NVR | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第17張 | 13 SCADA | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第18張 | 14.1 HA Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第19張 | 14.2 VPN Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第20張 | 14.3 Security Events | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第21張 | 15.1 HA Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第22張 | 15.2 VPN Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第23張 | 15.3 Security Events | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第24張 | 17.1 HA Status / Syslog | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第25張 | 17.2 Update Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第26張 | 17.3 VPN Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第27張 | 17.3 VPN Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第28張 | 17.3 VPN Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第29張 | 17.4 Threats | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第30張 | 17.5 System Log | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第31張 | 18 ONS-INT-UTM | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第32張 | 18.1 HA Status / Syslog | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第33張 | 18.2 Update Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第34張 | 18.3 VPN Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第35張 | 18.4 Threats | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第36張 | 18.5 System Log | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第37張 | 19 OM-WAN-UTM | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第38張 | 19.1 HA Status / Syslog | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第39張 | 19.2 Update Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第40張 | 19.3 VPN Status | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第41張 | 19.4 Threats | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |
| 第42張 | 19.5 System Log | 2026-12-31 | 9:01 AM | 日期正確（taskbar） |

</details>

### 一-8 其他

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 警告 | 1.2.1 | ONS-STORE-02 Remote Copy | 「未上線」未勾 | Note「Not officially launched」 | Note 寫 Not officially launched，但沒有勾「未上線」；戰情室會把這一項當成異常（勾 Normal 時則不會列在已知狀態） |

## 二、與前一份已核准日報比對

比對基準：CFXD-SCA-RLY-DPR-000953（2026-12-30），間隔 1 天。

### 二-1 跨日一致性

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | — | New Alarm | 與 2026-12-30 比對，實際新增 2 項：ONS-HIST-01 Alarm 15: status check reported warning、ons-esxi-01.cfxd.local Alarm 16: status check reported warning | 填寫「1」 | New Alarm 數與實際新增的告警數不同 |
| 提醒 | — | Old Historian Disk space low、 License warning | — | — | 2 項告警已解除（前一份有、這份沒有），請確認確實已排除 |

### 二-2 告警差異

新增 2 項、解除 2 項、內容變更 1 項、延續 14 項。

| 變化 | 編號 | 對象 | 前一份 | 今日 |
|---|---|---|---|---|
| 新增 | 告警#15 | ONS-HIST-01 Alarm 15: status check reported warning | — | Reason「Known issue」 |
| 新增 | 告警#16 | ons-esxi-01.cfxd.local Alarm 16: status check reported warning | — | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 |
| 解除 | 前一份告警#15 | Old Historian Disk space low | Reason「Cleanup scheduled」 | — |
| 解除 | 前一份告警#16 |  License warning | Reason「Renewal in progress」 | — |
| 變更 | 告警#10 | ONS-STORE-02 Alarm 10: status check reported warning | Reason「Waiting for spare parts」 | Reason「Known issue」 |

### 二-3 統計數字變化

| 分頁 | 分類 | 前一份 N/W/F | 今日 N/W/F |
|---|---|---|---|
| VMs, System and Service Status | （整頁） | 87/1/0 | 86/2/1 |
| Software | WhatsUp Gold | 2/0/0 | 1/0/1 |
| PI System | （整頁） | 5/0/0 | 3/1/0 |

### 二-4 檢查表勾選／備註變化

| 分頁 | 編號 | 對象 | 前一份 | 今日 |
|---|---|---|---|---|
| physical | 1.1.2 | ONS-STORE-01 Event log | 勾選「Normal」 Note「(空白)」 | 勾選「Normal」 Note「Not officially launched」 |
| physical | 1.1.4 | ONS-STORE-01 Disk | 勾選「Failed」 Note「Down」 | 勾選「Normal」 Note「(空白)」 |
| physical | 1.2.1 | ONS-STORE-02 Remote Copy | 勾選「Normal」 Note「(空白)」 | 勾選「Normal」 Note「Not officially launched」 |
| physical | 1.2.3 | ONS-STORE-02 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「Failed」 Note「The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test.」 |
| pi | 1.1 | ONS-HIST-01 Services | 勾選「Normal」 Note「(空白)」 | 勾選「Warning」 Note「Collector restarted」 |
| pi | 1.3 | ONS-HIST-01 Data updating | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| software | 1.2 | Check Chart Status | 勾選「Normal」 Note「(空白)」 | 勾選「Failed」 Note「Chart not updating Service restarted at 10:20 Still failing」 |
| vm | 1.1 | CFXD_Cluster HA/DRS | 勾選「Warning」 Note「Cluster warning」 | 勾選「Warning」 Note「Cluster warning DRS imbalance on host 2」 |
| vm | 1.2 | CFXD_Cluster Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「Warning」 Note「(空白)」 |

### 二-6 告警歷程（回溯 365 天，只計已核准日報）

| 編號 | Category | 對象 | 持續 | 這次開始 | 上次發生 |
|---|---|---|---|---|---|
| 告警#1 | Virtual Machines | CFXD_Cluster 1.1 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#2 | Virtual Machines | CFXD_Cluster 1.2 Alarm 2: status check reported warning | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#3 | Virtual Machines | ons-esxi-01.cfxd.local 2.1 Alarm 3: status check reported warning | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#4 | Software | Device 4 1.1 Alarm 4: status check reported warning | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#5 | Software | Device 5 2.1 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#6 | Physical Devices | ONS-STORE-01 1.1.1 Alarm 6: status check reported warning | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#7 | Physical Devices | ONS-STORE-01 1.1.2 Alarm 7: status check reported warning | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#8 | Physical Devices | ONS-STORE-01 1.1.3 Alarm 8: status check reported warning | 第 12 天 | 2026-12-20 | 365 天內沒有 |
| 告警#9 | Physical Devices | ONS-STORE-02 1.2.1 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | 第 2 天 | 2026-12-30 | 365 天內沒有 |
| 告警#10 | Physical Devices | ONS-STORE-02 1.2.3 Alarm 10: status check reported warning | 第 2 天 | 2026-12-30 | 365 天內沒有 |
| 告警#11 | Physical Devices | ONS-NAS-01 2.1.1 Alarm 11: status check reported warning | 第 2 天 | 2026-12-30 | 365 天內沒有 |
| 告警#12 | Physical Devices | ONS-NAS-01 2.1.3 Alarm 12: status check reported warning | 第 2 天 | 2026-12-30 | 365 天內沒有 |
| 告警#13 | PI | ONS-HIST-01 1.1 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | 第 2 天 | 2026-12-30 | 365 天內沒有 |
| 告警#14 | PI | ONS-HIST-01 1.2 Alarm 14: status check reported warning | 第 2 天 | 2026-12-30 | 365 天內沒有 |
| 告警#15 | PI | ONS-HIST-01 1.3 Alarm 15: status check reported warning | 今日新增 | 2026-12-31 | 365 天內沒有 |
| 告警#16 | Virtual Machines | ons-esxi-01.cfxd.local 2.3 Alarm 16: status check reported warning | 今日新增 | 2026-12-31 | 365 天內沒有 |
