---
type: "cfxd-daily-report-check"
format_version: 1
doc_no: "CFXD-SCA-RLY-DPR-000908"
report_date: "2026-11-15"
revision: 0
stage: "manual"
report_status: "closed"
errors: 646
warnings: 6
infos: 1
baseline_doc_no: "CFXD-SCA-RLY-DPR-000896"
baseline_date: "2026-11-03"
generated_at: "2026-12-31T13:00:00"
source: "Rally_DailyReportSys"
---

# 日報檢查結果 — CFXD-SCA-RLY-DPR-000908 (2026-11-15)

| 項目 | 今日 | 比對基準（前一份已核准） |
|---|---|---|
| 文件編號 | CFXD-SCA-RLY-DPR-000908 | CFXD-SCA-RLY-DPR-000896 |
| 日期 | 2026-11-15 | 2026-11-03 |
| 版次 | 0 | 0 |
| 撰寫人 | Golden Author | Golden Author |
| 告警項數 | 3 | 0 |
| New / Known / False Alarm | 2 / 0 / 1 | 0 / 0 / 0 |

- 產生時機：手動重新產生（2026-12-31 13:00）
- 結論：有 646 項錯誤需要修正
- 錯誤 646、警告 6、提醒 1

## 總覽

| 步驟 | 檢查 | 錯誤 | 警告 | 提醒 |
|---|---|---|---|---|
| 一-1 | 告警摘要 ↔ 檢查表內容 | 2 | 3 |  |
| 一-2 | 告警數量與告警表 | 2 |  |  |
| 一-3 | 統計表 ↔ 檢查表勾選 |  |  |  |
| 一-4 | 檢查表勾選與備註 | 641 |  |  |
| 一-5 | 敘述 ↔ 記錄欄位 |  |  |  |
| 一-6 | 文件資訊（值班人員／核准人） |  | 2 |  |
| 一-7 | 截圖 |  | 1 |  |
| 一-8 | 其他 |  |  |  |
| 二-1 | 跨日一致性 | 1 |  | 1 |
| 二-2 | 告警差異：新增 3、解除 0、內容變更 0、延續 0 |  |  |  |
| 二-6 | 告警歷程（持續天數／上次發生） |  |  |  |

空白 = 沒有發現問題。

## 一、今日文件內部一致性

### 一-1 告警摘要 ↔ 檢查表內容

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | 1.1.2 | ONS-STORE-01 Event log | 勾選「Warning」 Note「Fan speed high checked on site」 | Alarm Summary「沒有」 | 檢查表勾選 Warning/Failed，但 Alarm Summary 沒有列出 |
| 錯誤 | 1.2 | ONS-HIST-01 PI Data Collection Manager | 勾選「Warning」 Note「Fan speed high checked on site」 | Alarm Summary「沒有」 | 檢查表勾選 Warning/Failed，但 Alarm Summary 沒有列出 |
| 警告 | 告警#1 | ONS-STORE-01 Device unreachable | Reason「Power supply replaced」 | 檢查表 Note「Device unreachable」 | 告警 Reason 與檢查表 Note 不一致 |
| 警告 | 告警#2 | Chart not updating | Reason「Service restarted」 | 檢查表 Note「Fan speed high checked on site」 | 告警 Reason 與檢查表 Note 不一致 |
| 警告 | 告警#3 | CFXD_Cluster The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | Reason「Known issue」 | 檢查表 Note「Fan speed high checked on site」 | 告警 Reason 與檢查表 Note 不一致 |

### 一-2 告警數量與告警表

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | 告警#2 | Chart not updating | — | — | 缺 Alarm Category 或 Device Name |
| 錯誤 | — | — | New Alarm「2」 | True Alarm Record「N/A」 | 有 New Alarm，但 True Alarm Record 為 N/A |

### 一-3 統計表 ↔ 檢查表勾選

沒有發現問題。

### 一-4 檢查表勾選與備註

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | 2.2.2 | OM-NAS-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2.3 | OM-NAS-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2.4 | OM-NAS-01 Windows | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2.5 | OM-NAS-01 ApexOne | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 2.2.6 | OM-NAS-01 iLO | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 3.1.1 | Camera Camera | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 4.1.1 | OMSRVZ-NAS Vestas | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 4.1.2 | OMSRVZ-NAS Backup | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.1 | ONS-CCTV-NVR-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.2 | ONS-CCTV-NVR-01 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.3 | ONS-CCTV-NVR-01 Windows | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.4 | ONS-CCTV-NVR-01 ApexOne | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.5 | ONS-CCTV-NVR-01 MileStone | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1.6 | ONS-CCTV-NVR-01 MileStone Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.1 | ONS-CCTV-NVR-02 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.2 | ONS-CCTV-NVR-02 Disk | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.3 | ONS-CCTV-NVR-02 Windows | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.4 | ONS-CCTV-NVR-02 ApexOne | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.5 | ONS-CCTV-NVR-02 MileStone | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2.6 | ONS-CCTV-NVR-02 MileStone Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1.1 | ONS-WAN-FW-01 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1.2 | ONS-WAN-FW-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1.3 | ONS-WAN-FW-01 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1.4 | ONS-WAN-FW-01 SD WAN | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1.5 | ONS-WAN-FW-01 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.2.1 | ONS-WAN-FW-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.2.2 | ONS-WAN-FW-02 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.2.3 | ONS-WAN-FW-02 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.2.4 | ONS-WAN-FW-02 SD WAN | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.2.5 | ONS-WAN-FW-02 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.1.1 | ONS-INT-UTM-01 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.1.2 | ONS-INT-UTM-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.1.3 | ONS-INT-UTM-01 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.1.4 | ONS-INT-UTM-01 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.2.1 | ONS-INT-UTM-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.2.2 | ONS-INT-UTM-02 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.2.3 | ONS-INT-UTM-02 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.2.4 | ONS-INT-UTM-02 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.1.1 | ONS-WAN-UTM-01 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.1.2 | ONS-WAN-UTM-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.1.3 | ONS-WAN-UTM-01 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.1.4 | ONS-WAN-UTM-01 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2.1 | ONS-WAN-UTM-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2.2 | ONS-WAN-UTM-02 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2.3 | ONS-WAN-UTM-02 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2.4 | ONS-WAN-UTM-02 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1.1 | OM-WAN-FW-01 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1.2 | OM-WAN-FW-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1.3 | OM-WAN-FW-01 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1.4 | OM-WAN-FW-01 SD WAN | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1.5 | OM-WAN-FW-01 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2.1 | OM-WAN-FW-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2.2 | OM-WAN-FW-02 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2.3 | OM-WAN-FW-02 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2.4 | OM-WAN-FW-02 SD WAN | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2.5 | OM-WAN-FW-02 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.1.1 | OM-WAN-UTM-01 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.1.2 | OM-WAN-UTM-01 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.1.3 | OM-WAN-UTM-01 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.1.4 | OM-WAN-UTM-01 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2.1 | OM-WAN-UTM-02 HA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2.2 | OM-WAN-UTM-02 IPS,AntiVirus,DDoS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2.3 | OM-WAN-UTM-02 IPSec Tunnel | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2.4 | OM-WAN-UTM-02 Syslog | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.1 | ONS-CCTV-A01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.2 | ONS-CCTV-A02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.3 | ONS-CCTV-A03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.4 | ONS-CCTV-B01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.5 | ONS-CCTV-B02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.6 | ONS-CCTV-B03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.7 | ONS-CCTV-B04 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.8 | ONS-CCTV-B05 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.9 | ONS-CCTV-B06 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.10 | ONS-CCTV-B07 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.11 | ONS-CCTV-C01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.12 | ONS-CCTV-C02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.13 | ONS-CCTV-C03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.14 | ONS-CCTV-C04 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.15 | ONS-CCTV-C05 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.16 | ONS-CCTV-C06 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.17 | ONS-CCTV-C07 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.18 | ONS-CCTV-C08 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.19 | ONS-CCTV-C09 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.20 | ONS-CCTV-C10 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.21 | ONS-CCTV-C11 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.22 | ONS-CCTV-C12 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.23 | ONS-CCTV-C13 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.24 | ONS-CCTV-C14 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.25 | ONS-CCTV-D01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.26 | ONS-CCTV-D02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.27 | ONS-CCTV-D03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.28 | ONS-CCTV-E01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.29 | ONS-CCTV-E02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.30 | ONS-CCTV-E03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 12.1 | ONS-CCTV-NVR-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 12.2 | ONS-CCTV-NVR-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.1 | ONS-INT-UTM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.2 | ONS-INT-UTM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.3 | ONS-WAN-FW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.4 | ONS-WAN-FW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.5 | ONS-WAN-UTM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.6 | ONS-WAN-UTM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.7 | ONS-OMSRVZ-FW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.1 | ONS-ATS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.2 | ONS-ATS-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.3 | ONS-PDU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.4 | ONS-PDU-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.5 | ONS-PDU-03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.6 | ONS-PDU-04 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.7 | ONS-PDU-05 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.8 | ONS-PDU-06 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.9 | ONS-PDU-07 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.10 | ONS-PDU-08 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.1 | ONS-ZN-RADIOLINK-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.2 | ONS-ZN-RADIOLINK-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.3 | ONS-CFXD-RADIOLINK-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.4 | OM-ZN-RADIOLINK-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.5 | OM-ZN-RADIOLINK-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.6 | OM-CFXD-RADIOLINK-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.1 | ONS-ESXi-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.2 | ONS-ESXi-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.3 | ONS-ESXi-03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.4 | ONS-ESXi-04 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.5 | ONS-ESXi-05 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.6 | ONS-ESXi-06 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 17.1 | ONS-NAS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 17.2 | ONS-STORE-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 17.3 | ONS-STORE-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.1 | ONS-CCTV-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.2 | ONS-DMZ3-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.3 | ONS-INT-HA-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.4 | ONS-INT-HA-SW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.5 | ONS-ITMGMT-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.6 | ONS-RTU-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.7 | ONS-SAN-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.8 | ONS-SAN-SW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.9 | ONS-SAN-SW-03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.10 | ONS-SAN-SW-04 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.11 | ONS-SVRFARM-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.12 | ONS-WAN-HA-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.13 | ONS-WAN-HA-SW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.14 | ONS-ISP-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.15 | ONS-ISP-SW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.16 | ONS-WIFI-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 19.1 | ONS-GPS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 19.2 | ONS-GPS-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 20 | ONS-TPC-GW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.1 | ONS-WIFI-AP-A01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.2 | ONS-WIFI-AP-A02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.3 | ONS-WIFI-AP-B01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.4 | ONS-WIFI-AP-B02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.5 | ONS-WIFI-AP-C01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.6 | ONS-WIFI-AP-C02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.7 | ONS-WIFI-AP-C03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.8 | ONS-WIFI-AP-C04 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.9 | ONS-WIFI-AP-D01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.10 | ONS-WiFi-CTRL | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 22.1 | OM-WAN-FW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 22.2 | OM-WAN-FW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 22.3 | OM-WAN-UTM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 22.4 | OM-WAN-UTM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.1 | OM-ATS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.2 | OM-PDU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.3 | OM-PDU-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.4 | OM-PDU-03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.5 | OM-UPS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.6 | OM-UPS-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.7 | OM-UPS-03 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 24 | OM-NAS-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 25.1 | OM-SW | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 25.2 | OM-WAN-HA-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 25.3 | OM-WAN-HA-SW-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 26.1 | OM-AD-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 26.2 | OM-AD-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.1 | OMSRVZ2-SRV | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.2 | OMSRVZ2-Switch | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.3 | SHM-VM | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.4 | SHM-RTU-CF-001 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.5 | SHM-RTU-CF-003 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.6 | SHM-RTU-CF-014 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.7 | SHM-RTU-CF-023 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.8 | SHM-RTU-CF-026 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.9 | SHM-RTU-CF-042 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.10 | SHM-RTU-CF-044 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.11 | SHM-RTU-CF-046 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.12 | SHM-RTU-CF-051 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.13 | SHM-RTU-XD-459 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 28 | (No Device Name for now) | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.1 | TP01-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.2 | TP01-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.3 | TP02-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.4 | TP03-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.5 | TP04-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.6 | TP05-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.7 | TP06-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.8 | TP07-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.9 | TP08-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.10 | TP08-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.11 | TP09-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.12 | TP10-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.13 | TP11-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.14 | TP12-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.15 | TP13-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.16 | TP14-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.17 | TP15-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.18 | TP16-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.19 | TP17-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.20 | TP18-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.21 | TP19-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.22 | TP20-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.23 | TP21-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.24 | TP22-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.25 | TP23-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.26 | TP24-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.27 | TP25-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.28 | TP26-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.29 | TP27-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.30 | TP28-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.31 | TP29-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.32 | TP30-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.33 | TP31-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.34 | TP32-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.35 | TP33-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.36 | TP34-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.37 | TP35-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.38 | TP39-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.39 | TP40-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.40 | TP40-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.41 | TP42-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.42 | TP43-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.43 | TP44-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.44 | TP45-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.45 | TP46-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.46 | TP47-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.47 | TP48-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.48 | TP50-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.49 | TP50-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.50 | TP51-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.51 | TP52-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.52 | TP53-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.53 | TP54-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.54 | TP55-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.55 | TP56-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.56 | TP59-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.57 | TP60-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.58 | TP61-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.59 | TP62-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.60 | TP63-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.61 | TP64-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.62 | TP64-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.63 | TP458-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.64 | TP458-CCTV-CAM-02 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.65 | TP459-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.66 | TP460-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.67 | TP461-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.68 | TP462-CCTV-CAM-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.1 | TP01-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.2 | TP02-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.3 | TP03-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.4 | TP04-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.5 | TP05-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.6 | TP06-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.7 | TP07-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.8 | TP08-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.9 | TP09-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.10 | TP10-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.11 | TP11-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.12 | TP12-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.13 | TP13-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.14 | TP14-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.15 | TP15-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.16 | TP16-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.17 | TP17-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.18 | TP18-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.19 | TP19-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.20 | TP20-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.21 | TP21-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.22 | TP22-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.23 | TP23-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.24 | TP24-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.25 | TP25-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.26 | TP26-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.27 | TP27-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.28 | TP28-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.29 | TP29-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.30 | TP30-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.31 | TP31-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.32 | TP32-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.33 | TP33-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.34 | TP34-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.35 | TP35-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.36 | TP39-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.37 | TP40-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.38 | TP42-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.39 | TP43-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.40 | TP44-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.41 | TP45-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.42 | TP46-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.43 | TP47-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.44 | TP48-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.45 | TP50-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.46 | TP51-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.47 | TP52-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.48 | TP53-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.49 | TP54-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.50 | TP55-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.51 | TP56-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.52 | TP59-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.53 | TP60-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.54 | TP61-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.55 | TP62-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.56 | TP63-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.57 | TP64-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.58 | TP458-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.59 | TP459-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.60 | TP460-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.61 | TP461-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30.62 | TP462-CCTV-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.1 | TP01-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.2 | TP02-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.3 | TP03-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.4 | TP04-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.5 | TP05-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.6 | TP06-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.7 | TP07-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.8 | TP08-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.9 | TP09-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.10 | TP10-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.11 | TP11-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.12 | TP12-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.13 | TP13-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.14 | TP14-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.15 | TP15-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.16 | TP16-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.17 | TP17-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.18 | TP18-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.19 | TP19-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.20 | TP20-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.21 | TP21-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.22 | TP22-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.23 | TP23-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.24 | TP24-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.25 | TP25-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.26 | TP26-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.27 | TP27-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.28 | TP28-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.29 | TP29-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.30 | TP30-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.31 | TP31-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.32 | TP32-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.33 | TP33-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.34 | TP34-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.35 | TP35-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.36 | TP39-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.37 | TP40-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.38 | TP42-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.39 | TP43-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.40 | TP44-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.41 | TP45-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.42 | TP46-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.43 | TP47-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.44 | TP48-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.45 | TP50-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.46 | TP51-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.47 | TP52-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.48 | TP53-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.49 | TP54-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.50 | TP55-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.51 | TP56-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.52 | TP59-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.53 | TP60-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.54 | TP61-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.55 | TP62-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.56 | TP63-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.57 | TP64-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.58 | TP458-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.59 | TP459-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.60 | TP460-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.61 | TP461-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31.62 | TP462-RTU-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.1 | TP01-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.2 | TP02-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.3 | TP03-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.4 | TP04-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.5 | TP05-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.6 | TP06-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.7 | TP07-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.8 | TP08-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.9 | TP09-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.10 | TP10-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.11 | TP11-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.12 | TP12-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.13 | TP13-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.14 | TP14-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.15 | TP15-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.16 | TP16-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.17 | TP17-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.18 | TP18-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.19 | TP19-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.20 | TP20-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.21 | TP21-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.22 | TP22-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.23 | TP23-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.24 | TP24-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.25 | TP25-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.26 | TP26-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.27 | TP27-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.28 | TP28-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.29 | TP29-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.30 | TP30-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.31 | TP31-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.32 | TP32-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.33 | TP33-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.34 | TP34-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.35 | TP35-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.36 | TP39-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.37 | TP40-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.38 | TP42-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.39 | TP43-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.40 | TP44-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.41 | TP45-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.42 | TP46-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.43 | TP47-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.44 | TP48-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.45 | TP50-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.46 | TP51-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.47 | TP52-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.48 | TP53-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.49 | TP54-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.50 | TP55-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.51 | TP56-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.52 | TP59-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.53 | TP60-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.54 | TP61-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.55 | TP62-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.56 | TP63-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.57 | TP64-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.58 | TP458-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.59 | TP459-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.60 | TP460-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.61 | TP461-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32.62 | TP462-RTU-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.1 | TP01-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.2 | TP02-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.3 | TP03-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.4 | TP04-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.5 | TP05-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.6 | TP06-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.7 | TP07-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.8 | TP08-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.9 | TP09-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.10 | TP10-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.11 | TP11-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.12 | TP12-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.13 | TP13-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.14 | TP14-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.15 | TP15-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.16 | TP16-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.17 | TP17-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.18 | TP18-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.19 | TP19-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.20 | TP20-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.21 | TP21-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.22 | TP22-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.23 | TP23-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.24 | TP24-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.25 | TP25-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.26 | TP26-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.27 | TP27-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.28 | TP28-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.29 | TP29-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.30 | TP30-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.31 | TP31-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.32 | TP32-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.33 | TP33-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.34 | TP34-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.35 | TP35-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.36 | TP39-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.37 | TP40-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.38 | TP42-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.39 | TP43-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.40 | TP44-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.41 | TP45-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.42 | TP46-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.43 | TP47-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.44 | TP48-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.45 | TP50-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.46 | TP51-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.47 | TP52-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.48 | TP53-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.49 | TP54-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.50 | TP55-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.51 | TP56-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.52 | TP59-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.53 | TP60-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.54 | TP61-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.55 | TP62-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.56 | TP63-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.57 | TP64-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.58 | TP458-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.59 | TP459-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.60 | TP460-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.61 | TP461-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33.62 | TP462-WIFI-AP-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.1 | TP01-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.2 | TP02-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.3 | TP03-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.4 | TP04-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.5 | TP05-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.6 | TP06-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.7 | TP07-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.8 | TP08-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.9 | TP09-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.10 | TP10-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.11 | TP11-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.12 | TP12-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.13 | TP13-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.14 | TP14-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.15 | TP15-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.16 | TP16-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.17 | TP17-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.18 | TP18-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.19 | TP19-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.20 | TP20-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.21 | TP21-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.22 | TP22-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.23 | TP23-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.24 | TP24-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.25 | TP25-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.26 | TP26-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.27 | TP27-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.28 | TP28-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.29 | TP29-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.30 | TP30-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.31 | TP31-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.32 | TP32-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.33 | TP33-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.34 | TP34-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.35 | TP35-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.36 | TP39-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.37 | TP40-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.38 | TP42-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.39 | TP43-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.40 | TP44-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.41 | TP45-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.42 | TP46-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.43 | TP47-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.44 | TP48-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.45 | TP50-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.46 | TP51-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.47 | TP52-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.48 | TP53-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.49 | TP54-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.50 | TP55-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.51 | TP56-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.52 | TP59-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.53 | TP60-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.54 | TP61-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.55 | TP62-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.56 | TP63-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.57 | TP64-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.58 | TP458-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.59 | TP459-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.60 | TP460-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.61 | TP461-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34.62 | TP462-WIFI-SW-01 | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 1.4 | CFXD_Cluster Cluster status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 4.4 | ons-esxi-03.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.1 | ons-esxi-04.cfxd.local HA/FT/DRS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.2 | ons-esxi-04.cfxd.local Event Logs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.3 | ons-esxi-04.cfxd.local Storage space | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 5.4 | ons-esxi-04.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.1 | ons-esxi-05.cfxd.local HA/FT/DRS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.2 | ons-esxi-05.cfxd.local Event Logs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.3 | ons-esxi-05.cfxd.local Storage space | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 6.4 | ons-esxi-05.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.1 | ons-esxi-06.cfxd.local HA/FT/DRS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.2 | ons-esxi-06.cfxd.local Event Logs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.3 | ons-esxi-06.cfxd.local Storage space | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 7.4 | ons-esxi-06.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.1 | VMs System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.2 | VMs Windows Update | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.3 | VMs Event Logs | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 8.4 | VMs Apex AntiVirus | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.1 | ONS-AD-01 (primary) DNS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.2 | ONS-AD-01 (primary) NPS (Radius) | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.3 | ONS-AD-01 (primary) CA | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.4 | ONS-AD-01 (primary) System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 9.5 | ONS-AD-01 (primary) Domain | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.1 | ONS-AD-02 DNS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.2 | ONS-AD-02 NPS (Radius) | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.3 | ONS-AD-02 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 10.4 | ONS-AD-02 Domain | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 11.1 | ONS-DEV-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 12.1 | ONS-GBSVC-01 WSUS | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 12.2 | ONS-GBSVC-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 13.1 | ONS-HAPROXY-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 14.1 | ONS-HAPROXY-02 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 15.1 | ONS-JH-CCTV System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 16.1 | ONS-JH-MGMT System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 17.1 | ONS-JH-SCADA System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 18.1 | ONS-JH-SCADA-02 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 19.1 | ONS-RSA-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 20.1 | ONS-RSA-02 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 21.1 | ONS-SCADA-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 22.1 | ONS-SCADA-02 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 23.1 | ONS-VSP-01 QW Connection | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 24.1 | ONS-VSP-02 QW Connection | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 25.1 | ONS-WEB-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 26.1 | ONS-WEB-02 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 27.1 | ONS-WHATSUP-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 28.1 | PI Server System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 28.2 | PI Server System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.1 | TPC-GW System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.2 | TPC-GW System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.3 | TPC-GW System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 29.4 | TPC-GW System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 30 | CFXD-QW-01 System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 31 | ONS-AD-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 32 | ONS-AD-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 33 | ONS-DEV-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 34 | ONS-GBSVC-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 35 | ONS-HAPROXY-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 36 | ONS-HAPROXY-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 37 | ONS-HIST-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 38 | ONS-JH-CCTV.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 39 | ONS-JH-MGMT.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 40 | ONS-JH-SCADA.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 41 | ONS-JH-SCADA-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 42 | ONS-OMSRVZ-HIST System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 43 | ONS-RSA-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 44 | ONS-RSA-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 45 | ONS-SCADA-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 46 | ONS-SCADA-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 47 | ONS-VCSA-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 48 | ONS-VSP-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 49 | ONS-VSP-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 50 | ONS-WEB-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 51 | ONS-WEB-02.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 52 | ONS-WEB-Cluster.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |
| 錯誤 | 53 | ONS-WHATSUP-01.cfxd.local System Status | — | — | Normal / Warning / Failed 都沒有勾選 |

### 一-5 敘述 ↔ 記錄欄位

沒有發現問題。

### 一-6 文件資訊（值班人員／核准人）

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 警告 | — | — | — | — | Second Line Backup Support 空白 |
| 警告 | — | — | — | — | 未指定核准人（文件 Approval 欄會是空白） |

### 一-7 截圖

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 警告 | — | 1 vCenter、2 WhatsUp Gold VM Monitor、3 PI System、4.1 ACC、4.2 AI、4.3 DI、4.4 Frame Sent、5.1 Veeam Backup、5.2 ONS-OMSRVZ-NAS Vestas VM Backup、6 Apex One、7 Tripwire、8 Kiwi Syslog… | — | — | 39 個章節沒有上傳截圖 |

### 一-8 其他

沒有發現問題。

## 二、與前一份已核准日報比對

比對基準：CFXD-SCA-RLY-DPR-000896（2026-11-03），間隔 12 天。

### 二-1 跨日一致性

| 等級 | 編號 | 對象 | 依據 | 對照 | 說明 |
|---|---|---|---|---|---|
| 錯誤 | — | New Alarm | 與 2026-11-03 比對，實際新增 3 項：ONS-STORE-01 Device unreachable、Chart not updating、CFXD_Cluster The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | 填寫「2」 | New Alarm 數與實際新增的告警數不同 |
| 提醒 | — | CFXD-SCA-RLY-DPR-000896 | — | — | 比對對象是 2026-11-03 的日報，中間有 11 天沒有已核准日報 |

### 二-2 告警差異

新增 3 項、解除 0 項、內容變更 0 項、延續 0 項。

| 變化 | 編號 | 對象 | 前一份 | 今日 |
|---|---|---|---|---|
| 新增 | 告警#1 | ONS-STORE-01 Device unreachable | — | Reason「Power supply replaced」 |
| 新增 | 告警#2 |  Chart not updating | — | Reason「Service restarted」 |
| 新增 | 告警#3 | CFXD_Cluster The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | — | Reason「Known issue」 |

### 二-3 統計數字變化

| 分頁 | 分類 | 前一份 N/W/F | 今日 N/W/F |
|---|---|---|---|
| VMs, System and Service Status | （整頁） | 88/0/0 | 13/1/0 |
| Software | WhatsUp Gold | 2/0/0 | 1/1/0 |
| Physical devices | CCTV | 31/0/0 | 0/0/0 |
| Physical devices | Firewall | 26/0/0 | 0/0/0 |
| Physical devices | GPS | 2/0/0 | 0/0/0 |
| Physical devices | HPE 3 Par Storage | 8/0/0 | 6/1/1 |
| Physical devices | HPE NAS | 12/0/0 | 7/0/0 |
| Physical devices | Marine Radar | 1/0/0 | 0/0/0 |
| Physical devices | NVR Server | 14/0/0 | 0/0/0 |
| Physical devices | Power System | 17/0/0 | 0/0/0 |
| Physical devices | RTU | 62/0/0 | 0/0/0 |
| Physical devices | RadioLink | 6/0/0 | 0/0/0 |
| Physical devices | SHM | 13/0/0 | 0/0/0 |
| Physical devices | Server | 8/0/0 | 0/0/0 |
| Physical devices | StoreDevice | 6/0/0 | 0/0/0 |
| Physical devices | Switch | 205/0/0 | 0/0/0 |
| Physical devices | TP CCTV | 68/0/0 | 0/0/0 |
| Physical devices | TPC | 1/0/0 | 0/0/0 |
| Physical devices | UTM | 29/0/0 | 0/0/0 |
| Physical devices | WiFi | 72/0/0 | 0/0/0 |
| PI System | （整頁） | 5/0/0 | 4/1/0 |

### 二-4 檢查表勾選／備註變化

| 分頁 | 編號 | 對象 | 前一份 | 今日 |
|---|---|---|---|---|
| physical | 1.1.2 | ONS-STORE-01 Event log | 勾選「Normal」 Note「(空白)」 | 勾選「Warning」 Note「Fan speed high checked on site」 |
| physical | 1.1.3 | ONS-STORE-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「Failed」 Note「Device unreachable」 |
| physical | 1.2.1 | ONS-STORE-02 Remote Copy | 勾選「Normal」 Note「(空白)」 | 勾選「Normal」 Note「Not officially launched」 |
| physical | 2.2.2 | OM-NAS-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.2.3 | OM-NAS-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.2.4 | OM-NAS-01 Windows | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.2.5 | OM-NAS-01 ApexOne | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 2.2.6 | OM-NAS-01 iLO | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 3.1.1 | Camera Camera | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 4.1.1 | OMSRVZ-NAS Vestas | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 4.1.2 | OMSRVZ-NAS Backup | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.1 | ONS-CCTV-NVR-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.2 | ONS-CCTV-NVR-01 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.3 | ONS-CCTV-NVR-01 Windows | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.4 | ONS-CCTV-NVR-01 ApexOne | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.5 | ONS-CCTV-NVR-01 MileStone | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.1.6 | ONS-CCTV-NVR-01 MileStone Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.1 | ONS-CCTV-NVR-02 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.2 | ONS-CCTV-NVR-02 Disk | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.3 | ONS-CCTV-NVR-02 Windows | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.4 | ONS-CCTV-NVR-02 ApexOne | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.5 | ONS-CCTV-NVR-02 MileStone | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 5.2.6 | ONS-CCTV-NVR-02 MileStone Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.1.1 | ONS-WAN-FW-01 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.1.2 | ONS-WAN-FW-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.1.3 | ONS-WAN-FW-01 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.1.4 | ONS-WAN-FW-01 SD WAN | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.1.5 | ONS-WAN-FW-01 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.2.1 | ONS-WAN-FW-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.2.2 | ONS-WAN-FW-02 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.2.3 | ONS-WAN-FW-02 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.2.4 | ONS-WAN-FW-02 SD WAN | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 6.2.5 | ONS-WAN-FW-02 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.1.1 | ONS-INT-UTM-01 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.1.2 | ONS-INT-UTM-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.1.3 | ONS-INT-UTM-01 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.1.4 | ONS-INT-UTM-01 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.2.1 | ONS-INT-UTM-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.2.2 | ONS-INT-UTM-02 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.2.3 | ONS-INT-UTM-02 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 7.2.4 | ONS-INT-UTM-02 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.1.1 | ONS-WAN-UTM-01 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.1.2 | ONS-WAN-UTM-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.1.3 | ONS-WAN-UTM-01 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.1.4 | ONS-WAN-UTM-01 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.2.1 | ONS-WAN-UTM-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.2.2 | ONS-WAN-UTM-02 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.2.3 | ONS-WAN-UTM-02 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 8.2.4 | ONS-WAN-UTM-02 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.1.1 | OM-WAN-FW-01 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.1.2 | OM-WAN-FW-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.1.3 | OM-WAN-FW-01 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.1.4 | OM-WAN-FW-01 SD WAN | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.1.5 | OM-WAN-FW-01 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.2.1 | OM-WAN-FW-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.2.2 | OM-WAN-FW-02 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.2.3 | OM-WAN-FW-02 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.2.4 | OM-WAN-FW-02 SD WAN | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 9.2.5 | OM-WAN-FW-02 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.1.1 | OM-WAN-UTM-01 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.1.2 | OM-WAN-UTM-01 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.1.3 | OM-WAN-UTM-01 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.1.4 | OM-WAN-UTM-01 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.2.1 | OM-WAN-UTM-02 HA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.2.2 | OM-WAN-UTM-02 IPS,AntiVirus,DDoS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.2.3 | OM-WAN-UTM-02 IPSec Tunnel | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 10.2.4 | OM-WAN-UTM-02 Syslog | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.1 | ONS-CCTV-A01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.2 | ONS-CCTV-A02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.3 | ONS-CCTV-A03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.4 | ONS-CCTV-B01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.5 | ONS-CCTV-B02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.6 | ONS-CCTV-B03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.7 | ONS-CCTV-B04 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.8 | ONS-CCTV-B05 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.9 | ONS-CCTV-B06 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.10 | ONS-CCTV-B07 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.11 | ONS-CCTV-C01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.12 | ONS-CCTV-C02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.13 | ONS-CCTV-C03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.14 | ONS-CCTV-C04 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.15 | ONS-CCTV-C05 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.16 | ONS-CCTV-C06 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.17 | ONS-CCTV-C07 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.18 | ONS-CCTV-C08 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.19 | ONS-CCTV-C09 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.20 | ONS-CCTV-C10 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.21 | ONS-CCTV-C11 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.22 | ONS-CCTV-C12 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.23 | ONS-CCTV-C13 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.24 | ONS-CCTV-C14 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.25 | ONS-CCTV-D01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.26 | ONS-CCTV-D02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.27 | ONS-CCTV-D03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.28 | ONS-CCTV-E01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.29 | ONS-CCTV-E02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 11.30 | ONS-CCTV-E03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 12.1 | ONS-CCTV-NVR-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 12.2 | ONS-CCTV-NVR-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.1 | ONS-INT-UTM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.2 | ONS-INT-UTM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.3 | ONS-WAN-FW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.4 | ONS-WAN-FW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.5 | ONS-WAN-UTM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.6 | ONS-WAN-UTM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 13.7 | ONS-OMSRVZ-FW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.1 | ONS-ATS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.2 | ONS-ATS-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.3 | ONS-PDU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.4 | ONS-PDU-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.5 | ONS-PDU-03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.6 | ONS-PDU-04 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.7 | ONS-PDU-05 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.8 | ONS-PDU-06 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.9 | ONS-PDU-07 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 14.10 | ONS-PDU-08 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.1 | ONS-ZN-RADIOLINK-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.2 | ONS-ZN-RADIOLINK-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.3 | ONS-CFXD-RADIOLINK-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.4 | OM-ZN-RADIOLINK-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.5 | OM-ZN-RADIOLINK-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 15.6 | OM-CFXD-RADIOLINK-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.1 | ONS-ESXi-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.2 | ONS-ESXi-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.3 | ONS-ESXi-03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.4 | ONS-ESXi-04 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.5 | ONS-ESXi-05 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 16.6 | ONS-ESXi-06 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 17.1 | ONS-NAS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 17.2 | ONS-STORE-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 17.3 | ONS-STORE-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.1 | ONS-CCTV-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.2 | ONS-DMZ3-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.3 | ONS-INT-HA-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.4 | ONS-INT-HA-SW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.5 | ONS-ITMGMT-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.6 | ONS-RTU-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.7 | ONS-SAN-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.8 | ONS-SAN-SW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.9 | ONS-SAN-SW-03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.10 | ONS-SAN-SW-04 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.11 | ONS-SVRFARM-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.12 | ONS-WAN-HA-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.13 | ONS-WAN-HA-SW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.14 | ONS-ISP-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.15 | ONS-ISP-SW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 18.16 | ONS-WIFI-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 19.1 | ONS-GPS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 19.2 | ONS-GPS-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 20 | ONS-TPC-GW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.1 | ONS-WIFI-AP-A01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.2 | ONS-WIFI-AP-A02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.3 | ONS-WIFI-AP-B01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.4 | ONS-WIFI-AP-B02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.5 | ONS-WIFI-AP-C01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.6 | ONS-WIFI-AP-C02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.7 | ONS-WIFI-AP-C03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.8 | ONS-WIFI-AP-C04 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.9 | ONS-WIFI-AP-D01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 21.10 | ONS-WiFi-CTRL | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 22.1 | OM-WAN-FW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 22.2 | OM-WAN-FW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 22.3 | OM-WAN-UTM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 22.4 | OM-WAN-UTM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.1 | OM-ATS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.2 | OM-PDU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.3 | OM-PDU-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.4 | OM-PDU-03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.5 | OM-UPS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.6 | OM-UPS-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 23.7 | OM-UPS-03 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 24 | OM-NAS-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 25.1 | OM-SW | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 25.2 | OM-WAN-HA-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 25.3 | OM-WAN-HA-SW-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 26.1 | OM-AD-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 26.2 | OM-AD-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.1 | OMSRVZ2-SRV | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.2 | OMSRVZ2-Switch | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.3 | SHM-VM | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.4 | SHM-RTU-CF-001 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.5 | SHM-RTU-CF-003 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.6 | SHM-RTU-CF-014 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.7 | SHM-RTU-CF-023 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.8 | SHM-RTU-CF-026 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.9 | SHM-RTU-CF-042 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.10 | SHM-RTU-CF-044 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.11 | SHM-RTU-CF-046 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.12 | SHM-RTU-CF-051 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 27.13 | SHM-RTU-XD-459 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 28 | (No Device Name for now) | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.1 | TP01-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.2 | TP01-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.3 | TP02-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.4 | TP03-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.5 | TP04-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.6 | TP05-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.7 | TP06-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.8 | TP07-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.9 | TP08-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.10 | TP08-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.11 | TP09-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.12 | TP10-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.13 | TP11-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.14 | TP12-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.15 | TP13-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.16 | TP14-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.17 | TP15-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.18 | TP16-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.19 | TP17-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.20 | TP18-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.21 | TP19-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.22 | TP20-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.23 | TP21-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.24 | TP22-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.25 | TP23-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.26 | TP24-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.27 | TP25-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.28 | TP26-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.29 | TP27-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.30 | TP28-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.31 | TP29-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.32 | TP30-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.33 | TP31-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.34 | TP32-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.35 | TP33-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.36 | TP34-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.37 | TP35-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.38 | TP39-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.39 | TP40-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.40 | TP40-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.41 | TP42-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.42 | TP43-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.43 | TP44-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.44 | TP45-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.45 | TP46-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.46 | TP47-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.47 | TP48-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.48 | TP50-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.49 | TP50-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.50 | TP51-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.51 | TP52-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.52 | TP53-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.53 | TP54-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.54 | TP55-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.55 | TP56-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.56 | TP59-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.57 | TP60-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.58 | TP61-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.59 | TP62-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.60 | TP63-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.61 | TP64-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.62 | TP64-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.63 | TP458-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.64 | TP458-CCTV-CAM-02 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.65 | TP459-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.66 | TP460-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.67 | TP461-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 29.68 | TP462-CCTV-CAM-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.1 | TP01-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.2 | TP02-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.3 | TP03-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.4 | TP04-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.5 | TP05-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.6 | TP06-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.7 | TP07-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.8 | TP08-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.9 | TP09-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.10 | TP10-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.11 | TP11-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.12 | TP12-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.13 | TP13-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.14 | TP14-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.15 | TP15-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.16 | TP16-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.17 | TP17-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.18 | TP18-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.19 | TP19-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.20 | TP20-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.21 | TP21-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.22 | TP22-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.23 | TP23-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.24 | TP24-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.25 | TP25-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.26 | TP26-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.27 | TP27-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.28 | TP28-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.29 | TP29-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.30 | TP30-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.31 | TP31-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.32 | TP32-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.33 | TP33-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.34 | TP34-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.35 | TP35-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.36 | TP39-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.37 | TP40-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.38 | TP42-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.39 | TP43-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.40 | TP44-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.41 | TP45-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.42 | TP46-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.43 | TP47-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.44 | TP48-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.45 | TP50-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.46 | TP51-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.47 | TP52-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.48 | TP53-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.49 | TP54-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.50 | TP55-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.51 | TP56-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.52 | TP59-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.53 | TP60-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.54 | TP61-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.55 | TP62-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.56 | TP63-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.57 | TP64-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.58 | TP458-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.59 | TP459-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.60 | TP460-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.61 | TP461-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 30.62 | TP462-CCTV-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.1 | TP01-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.2 | TP02-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.3 | TP03-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.4 | TP04-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.5 | TP05-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.6 | TP06-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.7 | TP07-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.8 | TP08-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.9 | TP09-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.10 | TP10-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.11 | TP11-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.12 | TP12-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.13 | TP13-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.14 | TP14-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.15 | TP15-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.16 | TP16-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.17 | TP17-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.18 | TP18-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.19 | TP19-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.20 | TP20-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.21 | TP21-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.22 | TP22-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.23 | TP23-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.24 | TP24-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.25 | TP25-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.26 | TP26-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.27 | TP27-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.28 | TP28-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.29 | TP29-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.30 | TP30-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.31 | TP31-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.32 | TP32-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.33 | TP33-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.34 | TP34-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.35 | TP35-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.36 | TP39-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.37 | TP40-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.38 | TP42-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.39 | TP43-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.40 | TP44-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.41 | TP45-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.42 | TP46-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.43 | TP47-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.44 | TP48-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.45 | TP50-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.46 | TP51-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.47 | TP52-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.48 | TP53-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.49 | TP54-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.50 | TP55-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.51 | TP56-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.52 | TP59-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.53 | TP60-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.54 | TP61-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.55 | TP62-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.56 | TP63-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.57 | TP64-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.58 | TP458-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.59 | TP459-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.60 | TP460-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.61 | TP461-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 31.62 | TP462-RTU-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.1 | TP01-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.2 | TP02-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.3 | TP03-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.4 | TP04-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.5 | TP05-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.6 | TP06-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.7 | TP07-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.8 | TP08-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.9 | TP09-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.10 | TP10-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.11 | TP11-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.12 | TP12-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.13 | TP13-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.14 | TP14-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.15 | TP15-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.16 | TP16-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.17 | TP17-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.18 | TP18-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.19 | TP19-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.20 | TP20-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.21 | TP21-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.22 | TP22-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.23 | TP23-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.24 | TP24-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.25 | TP25-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.26 | TP26-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.27 | TP27-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.28 | TP28-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.29 | TP29-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.30 | TP30-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.31 | TP31-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.32 | TP32-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.33 | TP33-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.34 | TP34-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.35 | TP35-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.36 | TP39-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.37 | TP40-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.38 | TP42-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.39 | TP43-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.40 | TP44-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.41 | TP45-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.42 | TP46-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.43 | TP47-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.44 | TP48-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.45 | TP50-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.46 | TP51-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.47 | TP52-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.48 | TP53-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.49 | TP54-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.50 | TP55-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.51 | TP56-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.52 | TP59-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.53 | TP60-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.54 | TP61-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.55 | TP62-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.56 | TP63-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.57 | TP64-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.58 | TP458-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.59 | TP459-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.60 | TP460-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.61 | TP461-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 32.62 | TP462-RTU-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.1 | TP01-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.2 | TP02-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.3 | TP03-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.4 | TP04-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.5 | TP05-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.6 | TP06-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.7 | TP07-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.8 | TP08-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.9 | TP09-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.10 | TP10-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.11 | TP11-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.12 | TP12-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.13 | TP13-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.14 | TP14-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.15 | TP15-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.16 | TP16-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.17 | TP17-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.18 | TP18-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.19 | TP19-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.20 | TP20-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.21 | TP21-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.22 | TP22-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.23 | TP23-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.24 | TP24-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.25 | TP25-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.26 | TP26-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.27 | TP27-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.28 | TP28-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.29 | TP29-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.30 | TP30-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.31 | TP31-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.32 | TP32-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.33 | TP33-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.34 | TP34-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.35 | TP35-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.36 | TP39-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.37 | TP40-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.38 | TP42-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.39 | TP43-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.40 | TP44-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.41 | TP45-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.42 | TP46-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.43 | TP47-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.44 | TP48-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.45 | TP50-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.46 | TP51-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.47 | TP52-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.48 | TP53-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.49 | TP54-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.50 | TP55-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.51 | TP56-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.52 | TP59-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.53 | TP60-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.54 | TP61-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.55 | TP62-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.56 | TP63-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.57 | TP64-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.58 | TP458-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.59 | TP459-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.60 | TP460-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.61 | TP461-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 33.62 | TP462-WIFI-AP-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.1 | TP01-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.2 | TP02-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.3 | TP03-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.4 | TP04-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.5 | TP05-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.6 | TP06-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.7 | TP07-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.8 | TP08-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.9 | TP09-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.10 | TP10-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.11 | TP11-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.12 | TP12-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.13 | TP13-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.14 | TP14-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.15 | TP15-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.16 | TP16-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.17 | TP17-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.18 | TP18-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.19 | TP19-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.20 | TP20-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.21 | TP21-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.22 | TP22-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.23 | TP23-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.24 | TP24-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.25 | TP25-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.26 | TP26-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.27 | TP27-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.28 | TP28-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.29 | TP29-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.30 | TP30-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.31 | TP31-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.32 | TP32-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.33 | TP33-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.34 | TP34-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.35 | TP35-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.36 | TP39-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.37 | TP40-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.38 | TP42-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.39 | TP43-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.40 | TP44-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.41 | TP45-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.42 | TP46-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.43 | TP47-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.44 | TP48-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.45 | TP50-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.46 | TP51-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.47 | TP52-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.48 | TP53-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.49 | TP54-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.50 | TP55-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.51 | TP56-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.52 | TP59-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.53 | TP60-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.54 | TP61-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.55 | TP62-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.56 | TP63-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.57 | TP64-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.58 | TP458-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.59 | TP459-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.60 | TP460-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.61 | TP461-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| physical | 34.62 | TP462-WIFI-SW-01 | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| pi | 1.2 | ONS-HIST-01 PI Data Collection Manager | 勾選「Normal」 Note「(空白)」 | 勾選「Warning」 Note「Fan speed high checked on site」 |
| software | 1.2 | Check Chart Status | 勾選「Normal」 Note「(空白)」 | 勾選「Warning」 Note「Fan speed high checked on site」 |
| vm | 1.2 | CFXD_Cluster Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「Warning」 Note「Fan speed high checked on site」 |
| vm | 1.4 | CFXD_Cluster Cluster status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 4.4 | ons-esxi-03.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 5.1 | ons-esxi-04.cfxd.local HA/FT/DRS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 5.2 | ons-esxi-04.cfxd.local Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 5.3 | ons-esxi-04.cfxd.local Storage space | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 5.4 | ons-esxi-04.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 6.1 | ons-esxi-05.cfxd.local HA/FT/DRS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 6.2 | ons-esxi-05.cfxd.local Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 6.3 | ons-esxi-05.cfxd.local Storage space | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 6.4 | ons-esxi-05.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 7.1 | ons-esxi-06.cfxd.local HA/FT/DRS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 7.2 | ons-esxi-06.cfxd.local Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 7.3 | ons-esxi-06.cfxd.local Storage space | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 7.4 | ons-esxi-06.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 8.1 | VMs System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 8.2 | VMs Windows Update | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 8.3 | VMs Event Logs | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 8.4 | VMs Apex AntiVirus | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 9.1 | ONS-AD-01 (primary) DNS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 9.2 | ONS-AD-01 (primary) NPS (Radius) | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 9.3 | ONS-AD-01 (primary) CA | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 9.4 | ONS-AD-01 (primary) System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 9.5 | ONS-AD-01 (primary) Domain | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 10.1 | ONS-AD-02 DNS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 10.2 | ONS-AD-02 NPS (Radius) | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 10.3 | ONS-AD-02 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 10.4 | ONS-AD-02 Domain | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 11.1 | ONS-DEV-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 12.1 | ONS-GBSVC-01 WSUS | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 12.2 | ONS-GBSVC-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 13.1 | ONS-HAPROXY-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 14.1 | ONS-HAPROXY-02 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 15.1 | ONS-JH-CCTV System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 16.1 | ONS-JH-MGMT System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 17.1 | ONS-JH-SCADA System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 18.1 | ONS-JH-SCADA-02 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 19.1 | ONS-RSA-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 20.1 | ONS-RSA-02 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 21.1 | ONS-SCADA-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 22.1 | ONS-SCADA-02 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 23.1 | ONS-VSP-01 QW Connection | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 24.1 | ONS-VSP-02 QW Connection | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 25.1 | ONS-WEB-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 26.1 | ONS-WEB-02 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 27.1 | ONS-WHATSUP-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 28.1 | PI Server System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 28.2 | PI Server System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 29.1 | TPC-GW System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 29.2 | TPC-GW System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 29.3 | TPC-GW System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 29.4 | TPC-GW System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 30 | CFXD-QW-01 System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 31 | ONS-AD-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 32 | ONS-AD-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 33 | ONS-DEV-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 34 | ONS-GBSVC-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 35 | ONS-HAPROXY-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 36 | ONS-HAPROXY-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 37 | ONS-HIST-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 38 | ONS-JH-CCTV.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 39 | ONS-JH-MGMT.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 40 | ONS-JH-SCADA.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 41 | ONS-JH-SCADA-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 42 | ONS-OMSRVZ-HIST System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 43 | ONS-RSA-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 44 | ONS-RSA-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 45 | ONS-SCADA-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 46 | ONS-SCADA-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 47 | ONS-VCSA-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 48 | ONS-VSP-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 49 | ONS-VSP-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 50 | ONS-WEB-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 51 | ONS-WEB-02.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 52 | ONS-WEB-Cluster.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |
| vm | 53 | ONS-WHATSUP-01.cfxd.local System Status | 勾選「Normal」 Note「(空白)」 | 勾選「未勾選」 Note「(空白)」 |

### 二-6 告警歷程（回溯 365 天，只計已核准日報）

| 編號 | Category | 對象 | 持續 | 這次開始 | 上次發生 |
|---|---|---|---|---|---|
| 告警#1 | Physical Devices | ONS-STORE-01 1.1.3 Device unreachable | 今日新增 | 2026-11-15 | 365 天內沒有 |
| 告警#2 | Software |  1.2 Chart not updating | 今日新增 | 2026-11-15 | 365 天內沒有 |
| 告警#3 | Virtual Machines | CFXD_Cluster 1.2 The monitoring dashboard reported repeated communication timeouts between the station gateway and the historian; the link recovered automatically after the scheduled failover test. | 今日新增 | 2026-11-15 | 365 天內沒有 |
