---
type: "cfxd-daily-report-check"
format_version: 1
doc_no: "CFXD-SCA-RLY-DPR-000958"
report_date: "2027-01-04"
revision: 0
stage: "manual"
report_status: "draft"
errors: 229
warnings: 4
infos: 2
baseline_doc_no: "CFXD-SCA-RLY-DPR-000954"
baseline_date: "2026-12-31"
generated_at: "2026-12-31T13:00:00"
source: "Rally_DailyReportSys"
---

# 日報檢查結果 — CFXD-SCA-RLY-DPR-000958 (2027-01-04)

| 項目 | 今日 | 比對基準（前一份已核准） |
|---|---|---|
| 文件編號 | CFXD-SCA-RLY-DPR-000958 | CFXD-SCA-RLY-DPR-000954 |
| 日期 | 2027-01-04 | 2026-12-31 |
| 版次 | 0 | 2 |
| 撰寫人 | Golden Author | Golden Author |
| 告警項數 | 0 | 16 |
| New / Known / False Alarm | 0 / 0 / 0 | 1 / 9 / 2 |

- 產生時機：手動重新產生（2026-12-31 13:00）
- 結論：有 229 項錯誤需要修正
- 錯誤 229、警告 4、提醒 2

## 總覽

| 步驟 | 檢查 | 錯誤 | 警告 | 提醒 |
|---|---|---|---|---|
| 一-1 | 告警摘要 ↔ 檢查表內容 |  |  |  |
| 一-2 | 告警數量與告警表 |  |  |  |
| 一-3 | 統計表 ↔ 檢查表勾選 |  |  |  |
| 一-4 | 檢查表勾選與備註 | 228 |  |  |
| 一-5 | 敘述 ↔ 記錄欄位 |  |  |  |
| 一-6 | 文件資訊（值班人員／核准人） | 1 | 2 |  |
| 一-7 | 截圖 |  | 2 |  |
| 一-8 | 其他 |  |  |  |
| 二-1 | 跨日一致性 |  |  | 2 |
| 二-2 | 告警差異：新增 0、解除 16、內容變更 0、延續 0 |  |  |  |

空白 = 沒有發現問題。

## 一、今日文件內部一致性

### 一-1 告警摘要 ↔ 檢查表內容

沒有發現問題。

### 一-2 告警數量與告警表

沒有發現問題。

### 一-3 統計表 ↔ 檢查表勾選

沒有發現問題。

### 一-4 檢查表勾選與備註

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | 1.1.1 | ONS-STORE-01 Remote Copy | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 1.1.4 | ONS-STORE-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 1.2.3 | ONS-STORE-02 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.1.2 | ONS-NAS-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.1.5 | ONS-NAS-01 ApexOne | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2.2 | OM-NAS-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2.5 | OM-NAS-01 ApexOne | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 4.1.1 | OMSRVZ-NAS Vestas | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.2 | ONS-CCTV-NVR-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.5 | ONS-CCTV-NVR-01 MileStone | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.2 | ONS-CCTV-NVR-02 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.5 | ONS-CCTV-NVR-02 MileStone | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1.2 | ONS-WAN-FW-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1.5 | ONS-WAN-FW-01 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.2.3 | ONS-WAN-FW-02 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.1.1 | ONS-INT-UTM-01 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.1.4 | ONS-INT-UTM-01 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.2.3 | ONS-INT-UTM-02 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.1.2 | ONS-WAN-UTM-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2.1 | ONS-WAN-UTM-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2.4 | ONS-WAN-UTM-02 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1.3 | OM-WAN-FW-01 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2.1 | OM-WAN-FW-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2.4 | OM-WAN-FW-02 SD WAN | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.1.2 | OM-WAN-UTM-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2.1 | OM-WAN-UTM-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2.4 | OM-WAN-UTM-02 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.3 | ONS-CCTV-A03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.6 | ONS-CCTV-B03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.9 | ONS-CCTV-B06 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.12 | ONS-CCTV-C02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.15 | ONS-CCTV-C05 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.18 | ONS-CCTV-C08 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.21 | ONS-CCTV-C11 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.24 | ONS-CCTV-C14 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.27 | ONS-CCTV-D03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.30 | ONS-CCTV-E03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.1 | ONS-INT-UTM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.4 | ONS-WAN-FW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.7 | ONS-OMSRVZ-FW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.3 | ONS-PDU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.6 | ONS-PDU-04 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.9 | ONS-PDU-07 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.2 | ONS-ZN-RADIOLINK-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.5 | OM-ZN-RADIOLINK-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.2 | ONS-ESXi-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.5 | ONS-ESXi-05 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 17.2 | ONS-STORE-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.2 | ONS-DMZ3-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.5 | ONS-ITMGMT-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.8 | ONS-SAN-SW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.11 | ONS-SVRFARM-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.14 | ONS-ISP-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 19.1 | ONS-GPS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.1 | ONS-WIFI-AP-A01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.4 | ONS-WIFI-AP-B02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.7 | ONS-WIFI-AP-C03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.10 | ONS-WiFi-CTRL | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 22.3 | OM-WAN-UTM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.2 | OM-PDU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.5 | OM-UPS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 24 | OM-NAS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 25.3 | OM-WAN-HA-SW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.1 | OMSRVZ2-SRV | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.4 | SHM-RTU-CF-001 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.7 | SHM-RTU-CF-023 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.10 | SHM-RTU-CF-044 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.13 | SHM-RTU-XD-459 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.2 | TP01-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.5 | TP04-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.8 | TP07-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.11 | TP09-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.14 | TP12-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.17 | TP15-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.20 | TP18-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.23 | TP21-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.26 | TP24-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.29 | TP27-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.32 | TP30-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.35 | TP33-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.38 | TP39-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.41 | TP42-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.44 | TP45-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.47 | TP48-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.50 | TP51-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.53 | TP54-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.56 | TP59-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.59 | TP62-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.62 | TP64-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.65 | TP459-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.68 | TP462-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.3 | TP03-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.6 | TP06-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.9 | TP09-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.12 | TP12-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.15 | TP15-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.18 | TP18-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.21 | TP21-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.24 | TP24-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.27 | TP27-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.30 | TP30-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.33 | TP33-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.36 | TP39-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.39 | TP43-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.42 | TP46-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.45 | TP50-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.48 | TP53-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.51 | TP56-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.54 | TP61-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.57 | TP64-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.60 | TP460-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.1 | TP01-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.4 | TP04-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.7 | TP07-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.10 | TP10-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.13 | TP13-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.16 | TP16-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.19 | TP19-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.22 | TP22-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.25 | TP25-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.28 | TP28-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.31 | TP31-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.34 | TP34-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.37 | TP40-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.40 | TP44-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.43 | TP47-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.46 | TP51-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.49 | TP54-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.52 | TP59-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.55 | TP62-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.58 | TP458-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.61 | TP461-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.2 | TP02-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.5 | TP05-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.8 | TP08-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.11 | TP11-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.14 | TP14-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.17 | TP17-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.20 | TP20-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.23 | TP23-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.26 | TP26-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.29 | TP29-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.32 | TP32-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.35 | TP35-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.38 | TP42-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.41 | TP45-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.44 | TP48-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.47 | TP52-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.50 | TP55-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.53 | TP60-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.56 | TP63-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.59 | TP459-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.62 | TP462-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.3 | TP03-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.6 | TP06-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.9 | TP09-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.12 | TP12-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.15 | TP15-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.18 | TP18-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.21 | TP21-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.24 | TP24-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.27 | TP27-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.30 | TP30-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.33 | TP33-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.36 | TP39-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.39 | TP43-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.42 | TP46-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.45 | TP50-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.48 | TP53-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.51 | TP56-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.54 | TP61-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.57 | TP64-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.60 | TP460-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.1 | TP01-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.4 | TP04-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.7 | TP07-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.10 | TP10-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.13 | TP13-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.16 | TP16-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.19 | TP19-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.22 | TP22-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.25 | TP25-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.28 | TP28-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.31 | TP31-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.34 | TP34-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.37 | TP40-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.40 | TP44-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.43 | TP47-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.46 | TP51-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.49 | TP54-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.52 | TP59-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.55 | TP62-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.58 | TP458-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.61 | TP461-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 1.2 | ONS-HIST-01 PI Data Collection Manager | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2 | ONS-OMSRVZ-HIST Data updating | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.1 | Jobs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.4 | Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1 | Kiwi Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 1.2 | CFXD_Cluster Event Logs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2 | ons-esxi-01.cfxd.local Event Logs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 3.1 | ons-esxi-02.cfxd.local HA/FT/DRS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 3.4 | ons-esxi-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 4.3 | ons-esxi-03.cfxd.local Storage space | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2 | ons-esxi-04.cfxd.local Event Logs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1 | ons-esxi-05.cfxd.local HA/FT/DRS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.4 | ons-esxi-05.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.3 | ons-esxi-06.cfxd.local Storage space | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2 | VMs Windows Update | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1 | ONS-AD-01 (primary) DNS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.4 | ONS-AD-01 (primary) System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2 | ONS-AD-02 NPS (Radius) | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.1 | ONS-DEV-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.1 | ONS-HAPROXY-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.1 | ONS-JH-MGMT System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 19.1 | ONS-RSA-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 22.1 | ONS-SCADA-02 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 25.1 | ONS-WEB-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 28.1 | PI Server System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.2 | TPC-GW System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30 | CFXD-QW-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33 | ONS-DEV-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 36 | ONS-HAPROXY-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 39 | ONS-JH-MGMT.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 42 | ONS-OMSRVZ-HIST System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 45 | ONS-SCADA-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 48 | ONS-VSP-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 51 | ONS-WEB-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |

### 一-5 敘述 ↔ 記錄欄位

沒有發現問題。

### 一-6 文件資訊（值班人員／核准人）

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | — | — | — | — | First Line Duty officer 空白 |
| 警告 | — | — | — | — | Second Line Backup Support 空白 |
| 警告 | — | — | — | — | 未指定核准人（文件 Approval 欄會是空白） |

### 一-7 截圖

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 警告 | — | 2 WhatsUp Gold VM Monitor、3 PI System、4.1 ACC、4.3 DI、4.4 Frame Sent、5.1 Veeam Backup、5.2 ONS-OMSRVZ-NAS Vestas VM Backup、6 Apex One、7 Tripwire、8 Kiwi Syslog、9 Record TS、10 3PAR Store Server… | — | — | 37 個章節沒有上傳截圖 |
| 警告 | — | — | — | OCR 背景服務處理中（約每張 1–2 秒） | 1 張截圖尚未完成日期辨識，結果出來前無法確認截圖日期 |

| 截圖總數 | 日期正確 | 等待辨識 |
|---|---|---|
| 2 | 1 | 1 |

<details><summary>截圖逐張明細</summary>

| 編號 | 對象 | 截圖日期 | 截圖時間 | 判定 |
|---|---|---|---|---|
| 第1張 | 1 vCenter | 2027-01-04 | 9:01 AM | 日期正確（taskbar） |
| 第2張 | 4.2 AI | — | — | 等待辨識 |

</details>

### 一-8 其他

沒有發現問題。

## 二、與前一份已核准日報比對

比對基準：CFXD-SCA-RLY-DPR-000954（2026-12-31），間隔 4 天。

### 二-1 跨日一致性

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 提醒 | — | CFXD-SCA-RLY-DPR-000954 | — | — | 比對對象是 2026-12-31 的日報，中間有 3 天沒有已核准日報 |
| 提醒 | — | CFXD_Cluster The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test.、CFXD_Cluster Alarm 2: status check reported warning、ons-esxi-01.cfxd.local Alarm 3: status check reported warning、Device 4 Alarm 4: status check reported warning、Device 5 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test.、ONS-STORE-01 Alarm 6: status check reported warning | — | — | 16 項告警已解除（前一份有、這份沒有），請確認確實已排除 |

### 二-2 告警差異

新增 0 項、解除 16 項、內容變更 0 項、延續 0 項。

| 變化 | 編號 | 對象 | 前一份 | 今日 |
|---|---|---|---|---|
| 解除 | 前一份告警#1 | CFXD_Cluster The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | — |
| 解除 | 前一份告警#2 | CFXD_Cluster Alarm 2: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#3 | ons-esxi-01.cfxd.local Alarm 3: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#4 | Device 4 Alarm 4: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#5 | Device 5 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Known issue」 | — |
| 解除 | 前一份告警#6 | ONS-STORE-01 Alarm 6: status check reported warning | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | — |
| 解除 | 前一份告警#7 | ONS-STORE-01 Alarm 7: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#8 | ONS-STORE-01 Alarm 8: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#9 | ONS-STORE-02 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Known issue」 | — |
| 解除 | 前一份告警#10 | ONS-STORE-02 Alarm 10: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#11 | ONS-NAS-01 Alarm 11: status check reported warning | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | — |
| 解除 | 前一份告警#12 | ONS-NAS-01 Alarm 12: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#13 | ONS-HIST-01 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Known issue」 | — |
| 解除 | 前一份告警#14 | ONS-HIST-01 Alarm 14: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#15 | ONS-HIST-01 Alarm 15: status check reported warning | Reason「Known issue」 | — |
| 解除 | 前一份告警#16 | ons-esxi-01.cfxd.local Alarm 16: status check reported warning | Reason「Root cause under investigation with the vendor. Follow-up ticket opened.」 | — |

### 二-3 統計數字變化

| 分頁 | 分類 | 前一份 N/W/F | 今日 N/W/F |
|---|---|---|---|
| VMs, System and Service Status | （整頁） | 86/2/0 | 59/0/0 |
| Software | Kiwi Syslog | 1/0/0 | 0/0/0 |
| Software | Veeam Backup | 4/0/0 | 2/0/0 |
| Software | WhatsUp Gold | 1/0/1 | 2/0/0 |
| Physical devices | CCTV | 31/0/0 | 21/0/0 |
| Physical devices | Firewall | 26/0/0 | 18/0/0 |
| Physical devices | GPS | 2/0/0 | 1/0/0 |
| Physical devices | HPE 3 Par Storage | 7/0/1 | 5/0/0 |
| Physical devices | HPE NAS | 12/0/0 | 8/0/0 |
| Physical devices | NVR Server | 14/0/0 | 10/0/0 |
| Physical devices | Power System | 17/0/0 | 12/0/0 |
| Physical devices | RTU | 62/0/0 | 41/0/0 |
| Physical devices | RadioLink | 6/0/0 | 4/0/0 |
| Physical devices | SHM | 13/0/0 | 8/0/0 |
| Physical devices | Server | 8/0/0 | 6/0/0 |
| Physical devices | StoreDevice | 6/0/0 | 3/0/0 |
| Physical devices | Switch | 205/0/0 | 137/0/0 |
| Physical devices | TP CCTV | 68/0/0 | 45/0/0 |
| Physical devices | UTM | 29/0/0 | 18/0/0 |
| Physical devices | WiFi | 72/0/0 | 48/0/0 |
| PI System | （整頁） | 3/1/0 | 3/0/0 |

### 二-4 檢查表勾選／備註變化

| 分頁 | 編號 | 對象 | 前一份 | 今日 |
|---|---|---|---|---|
| physical | 1.1.1 | ONS-STORE-01 Remote Copy | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 1.1.2 | ONS-STORE-01 Event log | 勾選「Normal」 Note「Not officially launched」 | 勾選「Normal」 Note「(空白)」 |
| physical | 1.1.4 | ONS-STORE-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 1.2.1 | ONS-STORE-02 Remote Copy | 勾選「Normal」 Note「Not officially launched」 | 勾選「Normal」 Note「(空白)」 |
| physical | 1.2.3 | ONS-STORE-02 Disk | 勾選「Failed」 Note「The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test.」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.1.2 | ONS-NAS-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.1.5 | ONS-NAS-01 ApexOne | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.2.2 | OM-NAS-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.2.5 | OM-NAS-01 ApexOne | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 4.1.1 | OMSRVZ-NAS Vestas | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.2 | ONS-CCTV-NVR-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.5 | ONS-CCTV-NVR-01 MileStone | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.2 | ONS-CCTV-NVR-02 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.5 | ONS-CCTV-NVR-02 MileStone | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.1.2 | ONS-WAN-FW-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.1.5 | ONS-WAN-FW-01 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.2.3 | ONS-WAN-FW-02 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.1.1 | ONS-INT-UTM-01 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.1.4 | ONS-INT-UTM-01 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.2.3 | ONS-INT-UTM-02 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.1.2 | ONS-WAN-UTM-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.2.1 | ONS-WAN-UTM-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.2.4 | ONS-WAN-UTM-02 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.1.3 | OM-WAN-FW-01 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.2.1 | OM-WAN-FW-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.2.4 | OM-WAN-FW-02 SD WAN | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.1.2 | OM-WAN-UTM-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.2.1 | OM-WAN-UTM-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.2.4 | OM-WAN-UTM-02 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.3 | ONS-CCTV-A03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.6 | ONS-CCTV-B03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.9 | ONS-CCTV-B06 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.12 | ONS-CCTV-C02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.15 | ONS-CCTV-C05 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.18 | ONS-CCTV-C08 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.21 | ONS-CCTV-C11 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.24 | ONS-CCTV-C14 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.27 | ONS-CCTV-D03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.30 | ONS-CCTV-E03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.1 | ONS-INT-UTM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.4 | ONS-WAN-FW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.7 | ONS-OMSRVZ-FW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.3 | ONS-PDU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.6 | ONS-PDU-04 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.9 | ONS-PDU-07 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.2 | ONS-ZN-RADIOLINK-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.5 | OM-ZN-RADIOLINK-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.2 | ONS-ESXi-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.5 | ONS-ESXi-05 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 17.2 | ONS-STORE-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.2 | ONS-DMZ3-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.5 | ONS-ITMGMT-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.8 | ONS-SAN-SW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.11 | ONS-SVRFARM-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.14 | ONS-ISP-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 19.1 | ONS-GPS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.1 | ONS-WIFI-AP-A01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.4 | ONS-WIFI-AP-B02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.7 | ONS-WIFI-AP-C03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.10 | ONS-WiFi-CTRL | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 22.3 | OM-WAN-UTM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.2 | OM-PDU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.5 | OM-UPS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 24 | OM-NAS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 25.3 | OM-WAN-HA-SW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.1 | OMSRVZ2-SRV | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.4 | SHM-RTU-CF-001 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.7 | SHM-RTU-CF-023 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.10 | SHM-RTU-CF-044 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.13 | SHM-RTU-XD-459 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.2 | TP01-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.5 | TP04-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.8 | TP07-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.11 | TP09-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.14 | TP12-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.17 | TP15-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.20 | TP18-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.23 | TP21-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.26 | TP24-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.29 | TP27-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.32 | TP30-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.35 | TP33-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.38 | TP39-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.41 | TP42-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.44 | TP45-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.47 | TP48-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.50 | TP51-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.53 | TP54-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.56 | TP59-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.59 | TP62-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.62 | TP64-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.65 | TP459-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.68 | TP462-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.3 | TP03-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.6 | TP06-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.9 | TP09-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.12 | TP12-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.15 | TP15-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.18 | TP18-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.21 | TP21-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.24 | TP24-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.27 | TP27-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.30 | TP30-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.33 | TP33-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.36 | TP39-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.39 | TP43-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.42 | TP46-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.45 | TP50-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.48 | TP53-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.51 | TP56-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.54 | TP61-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.57 | TP64-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.60 | TP460-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.1 | TP01-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.4 | TP04-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.7 | TP07-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.10 | TP10-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.13 | TP13-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.16 | TP16-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.19 | TP19-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.22 | TP22-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.25 | TP25-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.28 | TP28-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.31 | TP31-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.34 | TP34-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.37 | TP40-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.40 | TP44-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.43 | TP47-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.46 | TP51-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.49 | TP54-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.52 | TP59-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.55 | TP62-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.58 | TP458-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.61 | TP461-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.2 | TP02-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.5 | TP05-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.8 | TP08-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.11 | TP11-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.14 | TP14-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.17 | TP17-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.20 | TP20-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.23 | TP23-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.26 | TP26-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.29 | TP29-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.32 | TP32-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.35 | TP35-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.38 | TP42-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.41 | TP45-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.44 | TP48-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.47 | TP52-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.50 | TP55-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.53 | TP60-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.56 | TP63-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.59 | TP459-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.62 | TP462-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.3 | TP03-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.6 | TP06-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.9 | TP09-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.12 | TP12-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.15 | TP15-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.18 | TP18-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.21 | TP21-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.24 | TP24-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.27 | TP27-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.30 | TP30-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.33 | TP33-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.36 | TP39-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.39 | TP43-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.42 | TP46-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.45 | TP50-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.48 | TP53-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.51 | TP56-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.54 | TP61-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.57 | TP64-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.60 | TP460-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.1 | TP01-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.4 | TP04-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.7 | TP07-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.10 | TP10-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.13 | TP13-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.16 | TP16-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.19 | TP19-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.22 | TP22-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.25 | TP25-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.28 | TP28-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.31 | TP31-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.34 | TP34-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.37 | TP40-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.40 | TP44-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.43 | TP47-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.46 | TP51-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.49 | TP54-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.52 | TP59-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.55 | TP62-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.58 | TP458-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.61 | TP461-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| pi | 1.1 | ONS-HIST-01 Services | 勾選「Warning」 Note「Collector restarted」 | 勾選「Normal」 Note「(空白)」 |
| pi | 1.2 | ONS-HIST-01 PI Data Collection Manager | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| pi | 1.3 | ONS-HIST-01 Data updating | 勾選「未勾選」 Note「(空白)」 | 勾選「Normal」 Note「(空白)」 |
| pi | 2.2 | ONS-OMSRVZ-HIST Data updating | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| software | 1.2 | Check Chart Status | 勾選「Failed」 Note「Chart not updating Service restarted at 10:20 Still failing」 | 勾選「Normal」 Note「(空白)」 |
| software | 2.1 | Jobs | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| software | 2.4 | Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| software | 5.1 | Kiwi Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 1.1 | CFXD_Cluster HA/DRS | 勾選「Warning」 Note「Cluster warning DRS imbalance on host 2」 | 勾選「Normal」 Note「(空白)」 |
| vm | 1.2 | CFXD_Cluster Event Logs | 勾選「Warning」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 2.2 | ons-esxi-01.cfxd.local Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 3.1 | ons-esxi-02.cfxd.local HA/FT/DRS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 3.4 | ons-esxi-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 4.3 | ons-esxi-03.cfxd.local Storage space | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 5.2 | ons-esxi-04.cfxd.local Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 6.1 | ons-esxi-05.cfxd.local HA/FT/DRS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 6.4 | ons-esxi-05.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 7.3 | ons-esxi-06.cfxd.local Storage space | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 8.2 | VMs Windows Update | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 9.1 | ONS-AD-01 (primary) DNS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 9.4 | ONS-AD-01 (primary) System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 10.2 | ONS-AD-02 NPS (Radius) | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 11.1 | ONS-DEV-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 13.1 | ONS-HAPROXY-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 16.1 | ONS-JH-MGMT System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 19.1 | ONS-RSA-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 22.1 | ONS-SCADA-02 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 25.1 | ONS-WEB-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 28.1 | PI Server System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 29.2 | TPC-GW System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 30 | CFXD-QW-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 33 | ONS-DEV-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 36 | ONS-HAPROXY-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 39 | ONS-JH-MGMT.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 42 | ONS-OMSRVZ-HIST System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 45 | ONS-SCADA-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 48 | ONS-VSP-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 51 | ONS-WEB-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
