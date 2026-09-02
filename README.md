# URD Studio

上傳需求訪談逐字稿 → AI 產出**可審核、可追溯**的 URD 草稿 → 人工確認 → 匯出
DOCX / PDF / HTML / Markdown / JSON。

每個欄位都帶 source（Extracted / Inferred / Missing）、confidence、evidence、status
四個追溯屬性；引文由程式在本地比對回逐字稿，對不上的會標示出來。
完整度統計與引文驗證都是**本地決定性計算**，不問 AI —— 同一份輸入問兩次會拿到
不同答案，使用者一旦發現數字會變，整份文件的可信度就歸零。

---

## 環境需求

| 項目 | 版本 | 備註 |
|---|---|---|
| Python | 3.10 – 3.12 | 開發環境是 3.12 |
| 作業系統 | Windows 10 / 11 | 主要目標。macOS / Linux 可跑，但 `.doc` 的 Word 備援與打包腳本是 Windows 專用 |
| Google Chrome | 已安裝即可 | t-Genie driver 用 `channel="chrome"` 直接借用系統 Chrome，**不需要** `playwright install` 下載瀏覽器 |

---

## 安裝

**一定要用虛擬環境。** 不只是衛生問題：`build.bat` 會呼叫 PyInstaller，
而 PyInstaller 是從「目前這個直譯器看得到的套件」推算相依，
裝在全域環境的話會把一堆無關套件打包進 exe。

### Windows（PowerShell）

```powershell
cd urd_studio
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

若 `Activate.ps1` 被執行原則擋下，用 `.\.venv\Scripts\activate.bat`，
或先執行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`。

### macOS / Linux（bash）

```bash
cd urd_studio
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### `.venv` 裡會裝到什麼

`requirements.txt` 刻意保持最小集合——每多一個套件，exe 就變大、公司防毒誤判的機會也變高。

| 套件 | 必要性 | 用途 | 少了會怎樣 |
|---|---|---|---|
| **PyQt5** `>=5.15` | 必要 | 整個桌面介面、PDF 匯出（`QTextDocument` + `QPrinter`） | 完全起不來 |
| **python-docx** `>=1.1` | 必要 | 讀 `.docx` 逐字稿、匯出 DOCX | 只能讀純文字逐字稿，DOCX 匯出停用 |
| **playwright** `>=1.44` | 接 t-Genie 才需要 | 瀏覽器自動化（公司只有 Web 版 AI，無 API） | 只能用 `--provider mock` 離線示範 |
| **olefile** `>=0.46` | 選用 | 舊版 `.doc` 的 piece table 解析、IRM 加密文件偵測 | 讀不了 `.doc`，且無法分辨「舊格式」與「被 IRM 加密」 |
| **pywin32** `>=306` | 選用、僅 Windows | `.doc` 讀不出來時的 Word COM 備援 | 少一層備援；純 Python 那條路仍在 |

版本下限的理由：playwright 1.40–1.43 的 `launch_persistent_context(channel=...)`
行為有過調整，1.44 起才穩定。

**打包才需要**（不在 `requirements.txt`，避免一般使用者也裝）：

```bash
pip install pyinstaller
```

`requirements.txt` 末尾另有一段「**刻意不納入**的套件」決策紀錄
（`PyQtWebEngine` / `nest-asyncio` / `python-dotenv`）。要加回去之前請先讀完理由。

---

## 執行

```bash
python main.py                                # 正常啟動（預設接真實的 t-Genie）
python main.py --provider mock                # 離線示範模式，用內建假資料
python main.py --provider tgenie --selftest   # 只做連線與 selector 自我檢測
python main.py --report                       # 產生最近一次執行的診斷報告
python main.py --cleanup                      # 刪除本工具在 t-Genie 建立的對話
```

`--provider mock` 不需要網路也不需要 t-Genie，可以完整跑通八個步驟，
適合先熟悉流程或做 UI 開發。`samples/sample_transcript.txt` 的行號與 Mock 資料對齊。

---

## 首次接 t-Genie

1. `python main.py --provider tgenie --selftest`
2. 會開啟一個**獨立的** Chrome profile，在裡面手動完成 SSO 登入。
   刻意不用你日常的 Chrome profile：日常 Chrome 開著時 `user_data_dir` 被
   SingletonLock 佔用，Playwright 會直接失敗。
3. 登入 session 保存在 `%LOCALAPPDATA%\URD Studio\.browser_profile\`，之後不必重登。
4. selftest 會逐項回報哪個 selector 失效。公司前端改版時，
   只需要改 `config/tgenie_profile.json`，**不必動程式**。

**模型由 t-Genie 網頁決定，這支程式不去動它。** 想換模型就在網頁上自己選
一次，`use_persistent_profile` 會把選擇留在 `.browser_profile` 裡。
（曾經有 `preferred_model` 設定，2026-09-02 移除，理由見 AI_CONTEXT §5.4。）
t-Genie 的預設模型是 Flash 等級，不適合長逐字稿 + 嚴格 JSON 契約 + 逐字精確引文
這種吃能力的任務。找不到指定的模型時會沿用預設並記錄 warn，不會中斷。

---

## 檔案放哪裡

**唯讀資源與可寫資料是分開的**，這件事在打包後才會咬人，所以先講清楚。

| 種類 | 位置 | 內容 |
|---|---|---|
| 唯讀資源 | 程式目錄（打包後是 exe 旁 / `sys._MEIPASS`） | `ai/prompts/`、`config/`、`samples/` |
| 可寫資料 | `%LOCALAPPDATA%\URD Studio\` | 下表 |

| 路徑 | 說明 |
|---|---|
| `workspace\*.urdproj` | 專案檔（JSON），含 URD、逐字稿、遮罩對照 |
| `runs\<timestamp>\` | 每次 AI 呼叫的 prompt 與 response 原文，可單獨重跑除錯 |
| `config\` | 個人覆寫的 selector 與優先級詞彙表（首次執行時自動從程式目錄複製一份） |
| `.browser_profile\` | t-Genie 登入 session。**內含 SSO 憑證，不要複製給別人、不要進版控** |

設定檔是**疊加式**載入：dataclass 預設 → 程式目錄的預設 → 個人覆寫。
所以升級版本後新增的設定鍵不會被你舊的個人檔蓋掉。
路徑有疑問時跑 `python main.py --report`，裡面附有完整的路徑診斷。

---

## 驗收

改完程式一律照這個順序跑：

```bash
python -m compileall -q core ai ui export tools main.py
```

```bash
python tools/selfcheck.py
```

```bash
python -c "import ai.engine, ai.tgenie, ui.app, export.docx_writer, export.pdf_writer; print('imports OK')"
```

`compileall` 只抓語法錯誤，抓不到 NameError 與漏掉的 import，所以第三步不能省。

`tools/selfcheck.py` 有 143 項，用字串比對確認每一項改動真的落在檔案裡，
外加三項**跨檔案契約檢查**（品質評分 key 對照、提示詞變數對照、schema 冒煙測試）。
人機協作開發最常見也最難查的失敗模式是「說改好了但其實沒改」——
逐條 diff 的錨點對不上會被靜默跳過，而多數缺漏不會拋錯，只會讓功能默默失效。

UI 改動後另外跑離屏截圖，逐張目視：

```bash
QT_QPA_PLATFORM=offscreen python tools/shoot.py
```

動到人工補充（Note）相關的程式時，再跑一支真的建 widget 的測試：

```bash
QT_QPA_PLATFORM=offscreen python tools/uitest_notes.py
```

它守的是「打字打到一半切換章節，文字還在不在」——
切章節時 widget 是直接被拆掉的，若補充不是即時儲存就會無聲消失，
**不會拋錯也不會有任何提示**，字串比對永遠驗不出這種事。

其他工具：`tools/report.py`（把一次執行壓成可貼上的診斷報告）、
`tools/i18n_scan.py`（翻譯覆蓋率）、`tools/bundle.py`（原始碼 ⇄ 單一 Markdown 快照）、
`tools/doc_probe.py`（診斷讀不了的 `.doc`）。

---

## 打包

```bash
build.bat
```

會依序做：語法檢查 → selfcheck → 模組匯入 → 翻譯覆蓋率 → PyInstaller →
產生三個捷徑 `.bat`。任何一關失敗就停下來。

`selfcheck` 驗的是「原始碼有沒有改到」，驗不到「該收的檔案有沒有進 `dist`」——
後者最容易漏的是 Playwright 的 node driver（它是外部執行檔，
PyInstaller 的相依分析找不到，靠 `.spec` 的 `collect_all` 收）。
打包完先確認 `dist\URD_Studio\_internal\playwright\driver\` 在不在。

**必須在沒裝 Python 的機器上實測**——開發機上的 exe 會意外借用到本機環境，
看不出真正的缺件。

---

## 目錄

```
core/     資料模型與 SECTIONS 規格、逐字稿前處理、專有名詞校正、
          引文本地驗證、完整度統計、優先級詞彙表、專案檔與路徑
ai/       AIProvider 抽象、pipeline engine（八步）、七份提示詞模板、
          t-Genie driver（Playwright sync API）
ui/       Upload / Processing / Workbench 三個主畫面、四個分頁、design tokens
export/   Markdown / HTML / Qt 預覽 / DOCX / PDF 五種渲染
tools/    selfcheck / shoot / uitest_notes / report / bundle / i18n_scan /
          doc_probe / sync_context
config/   t-Genie selector、優先級詞彙表、專有名詞表、語系檔
samples/  範例逐字稿（中英各一）
```

架構鐵則、資料模型、pipeline 細節、以及所有踩過的坑，
都在 [`AI_CONTEXT_URD_Studio.md`](AI_CONTEXT_URD_Studio.md)。**動程式之前先讀那份。**
