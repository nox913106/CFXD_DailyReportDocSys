# 教學影片的錄製工具

系統畫面改版後，用這裡的工具重新錄製「系統設定 → 教學影片」裡的影片。產出的影片、字幕、章節**不要提交到 repo**
（畫面上有實際網址與內部畫面，檔案也很大），錄好後直接在系統設定上傳。

| 檔案 | 用途 |
|---|---|
| `narration.json` | 兩支影片的標題與每一句旁白（A = 一線人員：填寫與送出日報；B = 核准人：審核、結案與代理）。改旁白只改這裡 |
| `narrate.py` | 旁白 → `audio/*.wav` 與 `durations.json`（離線語音合成，並用語音辨識轉回文字方便檢查） |
| `record.js` | 用 Playwright 操作系統並錄下畫面（1920x1080），字幕時間依 `durations.json` |
| `build.py` | 畫面 + 旁白 → `A.mp4`、`A.zh-TW.vtt`（字幕）、`A.chapters.vtt`（章節），B 也一樣 |
| `ttslib.py` | 語音合成與辨識（sherpa-onnx） |

## 只在測試主機錄製

錄製會實際新增、送出、核准、結案一份日報。請在**測試主機**（或還原到測試主機的備份）用**測試帳號與示範資料**錄製，
不要在正式主機錄。錄完把測試主機的資料還原。

## 需要的東西

- Node.js 與 Playwright（Chromium）：`npm install playwright && npx playwright install chromium`
- Python 3、ffmpeg：`pip install sherpa-onnx soundfile numpy`
- 語音模型（放在 `TUTORIAL_MODELS`，預設是工作目錄下的 `models/`），從 sherpa-onnx 的 GitHub Releases 下載解壓：
  - `https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_1.tar.bz2`
  - `https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-paraformer-zh-small-2024-03-09.tar.bz2`
- 測試主機的狀態：
  - 一個一線使用者帳號、一個可以審核與結案的帳號（二線或檔案管理員），兩個都能從入口登入。
  - 一份前一天的已結案日報（「複製上一份」用），要錄製的那一天還沒有日報。
  - 一張 1920x1080 的截圖，右下角工作列時鐘顯示要錄製的那一天（截圖時間辨識會通過）。
  - 錄製期間暫時關閉 AI 建議（系統設定 → AI 建議），畫面比較單純；錄完再打開。

## 步驟

在 repo 以外的工作目錄執行（產出都在工作目錄）：

```bash
mkdir -p ~/tutorial-work && cd ~/tutorial-work
python3 <repo>/tools/tutorial/narrate.py            # 旁白 → audio/、durations.json；檢查 asr 欄位念得對不對

export TUTORIAL_PORTAL_URL=https://drs.ad.example.internal   # 測試主機的入口網址
export TUTORIAL_FIRST_USER=wang.xiaoming TUTORIAL_FIRST_PASS='…'
export TUTORIAL_APPROVER_USER=lin.reviewer TUTORIAL_APPROVER_PASS='…'
export TUTORIAL_SCREENSHOT=~/tutorial-work/screenshot.png
export TUTORIAL_REPORT_DAY=12-18                             # 錄製那一天的日報在清單上的寫法
export TUTORIAL_LABEL='Rally_DailyReportSys · 專案名稱 教學影片'  # 片頭的小標題（選填）
# 選填：測試主機的名稱沒有 DNS 時，讓 Chromium 直接連到本機
# export TUTORIAL_RESOLVE='MAP *.drs.ad.example.internal 127.0.0.1, MAP drs.ad.example.internal 127.0.0.1'

node <repo>/tools/tutorial/record.js A    # 一線人員（只錄一支時寫 A 或 B；不寫是兩支都錄）
node <repo>/tools/tutorial/record.js B    # 核准人（要審核 A 送出的那一份，所以先錄 A）
python3 <repo>/tools/tutorial/build.py A
python3 <repo>/tools/tutorial/build.py B
```

錄製時帳號密碼只在環境變數裡，不會寫進任何檔案。畫面操作的步驟寫在 `record.js`：按鈕名稱或版面改了，錄製會在找不到按鈕的地方停下來，
照錯誤訊息修改 `record.js` 對應的那一行（旁白在 `narration.json`）。

## 上傳

系統設定 → 教學影片 → 上傳影片：

| 影片 | 對象角色 |
|---|---|
| `A.mp4`（字幕 `A.zh-TW.vtt`、章節 `A.chapters.vtt`） | 一線使用者（也可以勾二線、檔案管理員） |
| `B.mp4`（字幕 `B.zh-TW.vtt`、章節 `B.chapters.vtt`） | 二線管理員、檔案管理員 |

「錄製版本」填錄製時系統的版本（頁末的 vX.Y.Z）。版本差兩個功能版本以上時，健康檢查會提醒「教學影片可能和目前畫面不同」。
換新影片時先上傳新的、確認可以播放，再刪除舊的。
