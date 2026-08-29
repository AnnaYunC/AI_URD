# AI Context — URD Studio

> **給接手的 AI 代理或工程師**。先讀完本文件再動程式。
> 承接前代 `hr_dx_tool.py`（訪談擷取工具）的角色，但**不是**它的延續：URD 框架改為
> 對齊公司通用 template，並把 AI 放在核心而非附屬。
> 行號會位移，一律以「檔名 / 類別 / 函式名稱」為準。

---

## 0. 一段話總覽

**PyQt5 桌面應用**，多檔專案。流程：**Upload（填單 + 上傳逐字稿）→ Processing（AI pipeline，
8 步）→ Workbench（AI Analysis / URD / Transcript / Export 四分頁）**。
逐字稿經本地前處理（行號 `L0001`、PII 遮罩、切 chunk）後送公司 Web AI（t-Genie，
無 API，走 Playwright 瀏覽器自動化），產出的每個欄位都帶 **source / confidence /
evidence / status** 四個追溯屬性。完整度統計與引文驗證都由**本地決定性計算**，
只有質性評分交給 AI。

---

## 1. 架構鐵則（務必遵守）

1. **上層永遠只認識 `AIProvider.send()`**。engine / UI 不得直接碰 Playwright。
   要換 AI 後端只實作一個 class，其餘一行都不改。
2. **Playwright 用 sync API，且必須在建立它的同一執行緒使用**。
   `provider.start/send/close` 全部發生在 `PipelineWorker.run()` 內，該 worker 在單一
   QThread 上跑。不要把 provider instance 跨執行緒共用，也不要在 UI thread 呼叫它。
   **不要引入 `nest-asyncio`**——需要它就代表這條鐵則已經被破壞，該修的是呼叫端。
3. **AI 輸出一律走哨兵契約** `<<<URD_JSON>>> … <<<END>>>`（`ai/contract.py`）。
   解析失敗 → repair 回合最多 2 次 → 仍失敗只把該段標 Missing，**不中斷 pipeline**。
4. **提示詞用 `str.replace` 注入變數，絕不用 `.format()`**。模板內含大量 JSON 大括號。
5. **`source` 的誠實性是產品價值的核心**。AI 推導的內容必須標 `inferred`，
   不得為了畫面好看而標成 `extracted`。UI 對 `inferred` 一律用琥珀色強迫過目。
6. **凡是能用本地計算驗證的，就不要問 AI**。完整度統計、引文比對、詞語取代次數
   全部在本地做。理由一致：AI 同一份輸入跑兩次結果不同，使用者一旦發現數字會變、
   或引文對不上原文，整份文件的可信度就歸零。
7. **AI 不得改寫逐字稿**。逐字稿是全系統的 canonical 事實來源，也是引文驗證的比對基準。
   需要校正時，AI 只能提出「詞語對照表」，取代動作在本地執行（見 §4.1）。
8. **唯讀資源與可寫資料必須分開**（`core/project.py`）：
   - `resource_dir()` —— 提示詞、預設設定、範例。隨程式散佈，程式不寫入。
     凍結時是 `sys._MEIPASS`（onefile）或 exe 所在目錄（onedir）。
   - `user_dir()` —— `%LOCALAPPDATA%\URD Studio\`。專案檔、runs、登入 session、個人詞表。
   **新增任何會被寫入的檔案時一律走 `user_dir()`**。走錯只會在使用者端爆炸，
   開發機因為專案目錄可寫而完全看不出來。
   `.browser_profile` 尤其重要：它內含 SSO 登入狀態，放共用位置等於多人共用憑證。
   絕對不要用 cwd —— 打包後 cwd 是使用者當下的任意目錄。
9. **UI 顏色一律從 `ui/theme.py` 取，不得在 widget 內寫死色碼**。
10. **QLabel 繼承自 QFrame**。widget-level 的 `setStyleSheet("QFrame { ... }")`
    會外洩到所有子 QLabel（畫出邊框與底色）。→ 一律用 objectName 限定選擇器
    （`QFrame#Card`、`QFrame#EvCard`…），**並且**在同一段樣式後追加
    `QFrame#X QLabel { background: transparent; border: none; }`。見 §8。
11. **切換版面時用 `setParent(None)` 移除舊 widget，不要只用 `deleteLater()`**。
    deleteLater 要等事件迴圈，中間會出現疊字。
12. **不引入 PyQtWebEngine**。理由與替代方案見 §7。

---

## 2. 檔案地圖

```
main.py                 進入點；--provider mock|tgenie，--selftest
core/
  schema.py             資料模型 + SECTIONS 規格（權威定義，UI 由此驅動渲染）
  transcript.py         txt/vtt/docx 解析、行號、chunk、PII 遮罩
  glossary.py           專有名詞校正：詞表、AI 候選詞守門、自我累積
  evidence.py           引文本地驗證（exact / nearby / unverified）
  completeness.py       本地決定性完整度統計
  project.py            .urdproj 讀寫、app_dir / workspace / runs
ai/
  contract.py           哨兵 JSON 契約 + parse + repair
  provider.py           AIProvider 抽象、MockProvider、build() 工廠
  tgenie.py             Playwright 版 t-Genie driver（真實實作）
  mockdata.py           離線假資料，與 samples/sample_transcript.txt 行號對齊
  engine.py             PipelineWorker（QObject + signals），P0–P4 編排
  prompts/*.md          七份提示詞模板（可獨立改版，不必動程式）
ui/
  theme.py              design tokens + 全域 QSS
  app.py                MainWindow、TopBar、頁面路由、QThread 接線
  w_upload.py           Upload 頁 + DropZone
  w_processing.py       Processing 頁（StepRow / log / counters）
  w_terms.py            專有名詞校正確認對話框
  tab_urd.py            三欄工作台（SummaryBar / OutlineRail / FieldCard /
                        RequirementTable / RequirementDetailCard / EvidencePanel）
  tab_analysis.py       Quality Score / Suggestions / Interview Strategy
  tab_transcript.py     逐字稿檢視與追溯落點
  w_export.py           格式選擇 / 選項 / 即時預覽 / 在瀏覽器中開啟
  widgets/common.py     Pill / NumberBadge / ScoreRing / MiniBar / ProgressDot 等
export/
  render.py             to_markdown / to_html / to_qt_preview / to_strategy_markdown
  docx_writer.py        python-docx 實作
  pdf_writer.py         QTextDocument + QPrinter
config/
  tgenie_profile.json   t-Genie selector 與逾時設定（外置）
  glossary.json         專有名詞校正表（會被程式寫入，隨使用累積）
tools/
  shoot.py              離屏截圖驗收（13 張）
  selfcheck.py          安裝自我檢查，確認所有修改都真的落在檔案裡（31 項）
  report.py             把一次執行壓成可貼上的診斷報告
docs/
  使用說明.md            給 beta 使用者
  打包指南.md            給維護者
URD_Studio.spec         PyInstaller 規格
build.bat               打包腳本（含三道前置檢查）
samples/                範例逐字稿
```

---

## 3. 資料模型（權威定義在 `core/schema.py`）

### 3.1 追溯四屬性 —— 整個工具的靈魂

```python
Field = {value, source, confidence, evidence[], status}
#  source     extracted | inferred | missing
#  confidence high | medium | low
#  evidence   [{line_ref: "L0142", speaker, quote, verified}]
#  status     ai_draft | confirmed | edited
```

`Requirement` 也帶同一組屬性。**新增任何欄位都必須沿用這個結構**，否則
completeness 統計、Evidence 面板、匯出的 Inferred 標記全部會漏掉它。

`Evidence.verified` 由 `core/evidence.py` 在本地比對後寫入，**不是 AI 自述**。

### 3.2 Section 規格

`SECTIONS: List[SectionSpec]` 是唯一的來源，UI（OutlineRail / 編輯區 / 匯出）
全部由它驅動。新增章節只要在這裡加一筆。

| key | title（英文，對齊公司 template） | kind |
|---|---|---|
| background | Background & Objective | fields |
| overview | Overview | fields |
| req_list | Requirement List | requirement_list |
| req_detail | Requirement Detail | requirement_detail |
| roles_scope | User Roles & Scope | fields |
| nfr | Non-Functional Requirements | fields |
| appendix | Appendix（optional，不計入 n/n Sections Filled） | fields |

`FieldSpec.kind` ∈ `text | list | table | mermaid`。`table` 必須給 `columns`。

### 3.3 Requirement List 與 Detail 共用同一份資料

刻意不拆成兩個結構，避免兩處不同步。Requirement List 讀 `item / description /
priority / expected_completion_date`，Requirement Detail 讀其餘欄位。

**`expected_completion_date` 一律由 AI 留空**（逐字稿幾乎不會有），由人工在
workbench 填。提示詞已明文禁止推測日期。

---

## 4. AI Pipeline（`ai/engine.py` 的 `STEPS`）

步驟索引一律用具名常數 `ST_PRE / ST_TERMS / ST_EXTRACT / …`，
**不要寫字面數字**——插入新步驟時字面數字會造成 off-by-one，而且 UI 的
StepRow 是照 `STEPS` 順序建的，錯位不會報錯，只會默默把進度標到別的列上。

| # | 常數 | Step | AI 呼叫 | 說明 |
|---|---|---|---|---|
| 0 | `ST_PRE` | Preprocess | 0 | 本地：解析 / 編行號 / PII 遮罩 / 切 chunk |
| 1 | `ST_TERMS` | Terms | 1 | AI 提案專有名詞校正 → 本地守門 → **使用者確認** → 本地取代 |
| 2 | `ST_EXTRACT` | Extract | N（chunk 數） | map：每 chunk 擷取 atomic facts，強制帶 `line_ref`；**結束後跑本地 evidence 驗證** |
| 3 | `ST_CONSOLIDATE` | Consolidate | 1 | reduce：收斂成 Requirement List、給 REQ-ID、MoSCoW |
| 4 | `ST_DETAIL` | Requirement Detail | ⌈REQ/3⌉ | 每批 3 條展開細節 |
| 5 | `ST_NARRATIVE` | Narrative | 1 | Background & Objective + Overview（含 as-is / to-be Mermaid） |
| 6 | `ST_ROLES` | Roles & NFR | 1 | User Roles & Scope + NFR |
| 7 | `ST_REVIEW` | Review | 1 | Quality subscores、Suggestions、Strategy、Open Questions |

- 每次呼叫的 prompt / response 落盤 `runs/<ts>/<tag>_<attempt>_{prompt,response}.txt`，
  可單獨重跑除錯。
- P1 每個 chunk 開新對話，避免 context 污染。
- 單一 chunk 或單一 pass 失敗**不中斷**，只把對應欄位留 missing。
- `CHUNK_CHARS = 3500`（`core/transcript.py`）。調大可減少呼叫數但會降低 extraction
  recall，且要同步確認 `tgenie_profile.json` 的 `max_prompt_chars`。

### 4.1 Terms（P0.5）—— AI 提案、本地執行

語音辨識會把專有名詞聽錯（「秤重台」→「陳仲台」、「華凱」→「花開」、
「沙盤推演」→「傻反催」）。AI 被要求照抄原文才能通過 evidence 驗證，
所以錯字會一路帶進 URD。

**絕對不要讓 AI 改寫逐字稿**，三個理由：

1. evidence 驗證是拿引文比對逐字稿。若逐字稿由 AI 改寫、引文也由 AI 產生，
   兩次獨立生成必然對不上，驗證會變成滿江紅的假警報。
2. 改寫不可重現，同一份稿跑兩次結果不同——與 completeness 相同的信任問題。
3. AI 會順手「順稿」，把口語改成書面語、補標點、甚至動到否定詞，那是竄改需求。

因此 AI 的產出**限定為一張詞語對照表**（`ai/prompts/p0_terms.md`），流程是：

```
既有詞表本地套用（不需 AI、不需確認）
    ↓
AI 提案候選詞（correct / wrong[] / confidence / reason / line_ref / quote）
    ↓
本地守門 core.glossary.screen()
    駁回：否定詞增刪、單字詞、常用語、逐字稿中不存在、命中 > 200 處
    統計：實際命中次數由本地算，不採信 AI 自述
    ↓
使用者確認（ui/w_terms.py，高信心預設勾選、低信心預設不勾）
    ↓
本地決定性取代 + 寫回 config/glossary.json
```

**詞表會自己長大**：確認過的詞寫回設定檔，第二份逐字稿開始不必再問 AI。
這是「不可能事先列完詞表」的解法。

實作注意：
- worker 用 `threading.Event` **阻塞等待** UI 回覆，UI 端無論使用者按什麼
  都必須呼叫 `worker.set_terms()`，否則 pipeline 永遠停在這一步。
  `ui/app.py._on_terms_proposed()` 用 `finally` 保證這件事。
  `tools/shoot.py` 也必須接這個 signal，否則截圖會卡住。
- 校正會改變文字長度，套用後必須 `chunks = self.transcript.chunks()` 重新切分。
- 校正**不在 Upload 頁做**，統一在此步驟，才能與 AI 提案的新詞一起經過守門。
- `Glossary.learn()` 回傳 `(新增筆數, 錯誤訊息)`。寫入失敗不中斷 pipeline，
  但必須 log 一則 warn ——否則使用者會以為詞表已記住，下次又要重新確認一次。

### 4.2 Evidence 本地驗證（`core/evidence.py`）

AI 宣稱某句話出自 L0015 這件事**必須在本地驗證**，理由同 completeness：
使用者一旦發現引文對不上原文，整份 URD 的可信度就歸零，而這是字串比對
百分之百查得出來的。P1 結束後、P2 收斂前執行，避免錯誤沿 pipeline 傳遞。

| 狀態 | 判定 | 動作 |
|---|---|---|
| `exact` | 引文（剝除標點空白後）出現在該行 | 通過 |
| `nearby` | 出現在鄰近 ±3 行，或全文唯一命中 | **自動修正 line_ref** |
| `split` | 引文橫跨連續兩行 | **自動拆成兩則各自成立的 evidence** |
| `unverified` | 找不到 | 保留內容但 `Evidence.verified = False`，UI 標琥珀色 + 「未對回原文」 |

- 比對前剝除所有標點與空白：逐字稿的標點是語音辨識產物，位置本來就不準，
  不該因此判定引文造假。
- `speaker` 一律改以逐字稿為準，不採信 AI（實測 AI 會填 `"missing"` 這種字串）。
- 比對前也剝除語助詞（呃嗯欸…）。AI 抄寫時經常自動略過它們，實測是未驗證的主因之一。
- **AI 會繞過禁令**：禁了刪節號之後，它改成把兩行「無縫拼接」成一句。
  提示詞已補上三個錯誤示範，`split_across_lines()` 則負責把這類引文自動拆開 ——
  內容是對的、只是格式違規，直接標成未驗證會浪費掉一則有效佐證。

### 4.3 已知的 AI 輸出瑕疵（實測，不要假設模型會遵守提示詞）

| 瑕疵 | 對策 |
|---|---|
| `evidence` 在不同 chunk 交替回傳 `dict` 與 `list` | `_ev()` 一律先收斂型別。**這個 bug 曾讓整個 chunk 的 evidence 靜默消失且無任何錯誤訊息** |
| 用刪節號串接跨行引文 | 提示詞禁止 + 本地驗證攔截 |
| `speaker` 填成 `"missing"` | 以逐字稿為準覆寫 |
| 把會議出席者當成系統 roles | 提示詞明確定義 roles 的範圍 |
| 把會議寒暄、出席者個人行程擷取成 pain_points | 提示詞加排除規則 |
| User Story 寫成「身為自助餐系統，我希望…」 | P2 規定角色必須是人或組織 |
| `as_is_steps` 有時回物件、有時回字串 | `_text_of()` 兩種都吃 |
| `source` 填成行號（"L0014, L0015"）或 "transcript" | `_norm_source()` 收斂列舉值。**未修前 completeness 會把它算成 missing，統計數字全錯** |
| 禁了刪節號就改用無縫拼接跨行 | 提示詞加三個錯誤示範 + `split_across_lines()` 自動拆解 |
| 詞表提案 `point → pain point`（wrong 是 correct 的子字串） | 守門駁回 + 冪等性實測。**這類規則每跑一次疊加一層**，且詞表會持久化，會持續惡化 |

### 4.4 逐字稿檔案格式的實測陷阱

| 症狀 | 根因 | 對策 |
|---|---|---|
| 副檔名是 `.docx` 但 python-docx 讀不了 | 使用者手動改過副檔名，內容其實是舊版二進位 `.doc` | `sniff_format()` 依魔術位元組判斷，**不看副檔名** |
| 偵測到是 `.doc` 卻讀不出任何文字 | Word 的快速儲存 / 修訂會把文字切成不連續片段，索引在 `1Table` 的 piece table。只讀 `fcMin..fcMac` 會拿到空白 | `_doc_pieces()` 解 Clx / PlcPcd |
| OLE 容器但沒有 `WordDocument` 串流 | **受公司 IRM（Azure RMS）保護的加密文件**。加密後的 OOXML 外層是 OLE，魔術位元組與舊版 `.doc` 完全相同 | `detect_protection()` 認 `DRMEncryptedTransform` / `EncryptedPackage`，並給出正確指引（**另存為 .docx 沒有用，仍是加密的**；要另存純文字或移除保護） |

`.doc` 解析刻意是「純 Python 優先、Word COM 其次」：前者無外部依賴、不彈 Word 視窗、
不需要使用者裝 Office；後者保真度較好但前提太多（Windows + Word + pywin32），只當備援。

---

## 5. t-Genie driver（`ai/tgenie.py`）

### 5.1 與原始 template 的三處刻意差異

| 項目 | 原 template | 這裡的作法 | 理由 |
|---|---|---|---|
| session 保存 | storage_state JSON 塞進 `.env`（`python-dotenv` 的 `set_key`） | `launch_persistent_context(user_data_dir=.browser_profile)`，另存 `.tgenie_state.json` 備援 | `.env` 是 key=value 純量格式，數 KB 含引號換行的 JSON 會在 cookie 帶 `=`、`#` 或換行時解析失敗；且 SSO 常依賴 localStorage / IndexedDB，只存 cookie 留不住 |
| browser profile | 未指定 | 程式旁的獨立 `.browser_profile/` | 日常 Chrome 開著時預設 profile 被 SingletonLock 佔用，Playwright 會直接失敗 |
| 完成判定 | 固定 sleep / 單一條件 | 停止生成鈕消失 **且** 回覆文字連續 3×800ms 不變 | 只靠其中一個會截斷長回覆 |

### 5.2 為什麼是 sync API 而不是 async

前一版的相依清單有 `nest-asyncio`，代表 Playwright **async API** 被跑在已有
event loop 的環境裡，靠 `nest_asyncio.apply()` 硬把 loop 重入。

巢狀 event loop 會讓 Playwright 的 timeout 與 cancellation 語意失準，
症狀是**偶發的「等待中卻永遠不返回」**，且無法穩定重現——這在一次要跑
10–18 分鐘的 pipeline 上是災難。

本專案改用 **sync API + 單一 QThread**，從根本不需要巢狀 loop。
**若哪天發現「不加 nest-asyncio 就壞掉」，該修的是有人把 provider 呼叫搬到
UI thread 或另一個執行緒，不是把套件加回來。**

### 5.3 瀏覽器提示列

Playwright 的 `chromium_sandbox` **預設是 `False`**，會自動加上 `--no-sandbox`，
Chrome 就會在頁面最上方掛一條「您使用的是不受支援的命令列旗標」黃色提示列。
不影響自動化，但使用者看到會以為程式壞了。

```python
launch = dict(channel=..., headless=...,
              chromium_sandbox=True,                        # 消除 --no-sandbox 提示列
              ignore_default_args=["--enable-automation"],   # 消除「受自動測試軟體控制」
              args=["--disable-blink-features=AutomationControlled",
                    "--no-default-browser-check", "--no-first-run"])
```

啟用沙箱不只消除提示列，安全性也更好——用的是使用者自己的 Chrome，本來就該啟用。
**不要用 `--disable-infobars`**，Chrome 早就忽略它了。

### 5.4 接入與維護

- 所有 selector 在 `config/tgenie_profile.json`，前端改版只改設定不改程式。
- `send_button` / `stop_button` / `new_chat_button` 留空時各自有 fallback
  （Enter 送出 / 只靠文字穩定 / 重新導向 URL 開新對話）。
  **建議實測後補上真實 selector**，尤其 `stop_button`——它是最可靠的完成訊號。
- `python main.py --provider tgenie --selftest` 會逐項回報哪個 selector 失效。
- 長提示詞用 `locator.fill()` 一次寫入，**不要用 `type()`**（數千字會慢到不可用，
  且換行會被前端當成送出）。

### 5.5 已知風險（尚未解決，需實測）

- 公司前端若對貼上內容做長度截斷或格式化，`fill()` 的內容可能被改寫。
- 若 t-Genie 對同一 session 有速率限制或對話輪數上限，P1 的「每 chunk 開新對話」
  會放大這個問題，屆時需改為單一對話 + 明確的分隔提示。
- SSO token 過期時目前是丟 `ProviderError` 中止，尚未做「執行中重新登入」。
  Terms 確認關卡的等待期間尤其危險（見 §10 第 3 項）。

---

## 6. UI 規格

### 6.1 Design tokens（`ui/theme.py`，唯一來源）

背景 `#F8F9FA` / 表面 `#FFFFFF` / 邊框 `#E0E3E7` / 分隔 `#EEF0F2`；
文字 `#1F2328` `#5F6368` `#9AA0A6`；Primary `#1A73E8`（soft `#E8F0FE`）；
Extracted `#1E8E3E`、Inferred `#B06000`（accent `#F9AB00`）、Missing `#80868B`、
Error `#D93025`；圓角 8 / 6 / 999；間距階 4 / 8 / 12 / 16 / 24 / 32；
字級 11 / 12 / 13 / 15 / 19 / 24，行高 1.65。

原則：層次靠**間距 + 1px 細邊框 + 背景明度差**，不用陰影、不用重邊框、
不用裝飾性 Unicode。

### 6.2 可編輯 vs 唯讀

唯讀 = 純文字，完全沒有輸入框外觀。按 `Edit` 才換成 QTextEdit 並出現 2px 藍色邊框。
`FieldCard._apply_border()` 決定卡片外框：編輯中藍色 / inferred 淡琥珀 /
confirmed 淡綠 / 其餘灰。

### 6.3 匯出預覽

`QTextBrowser` 只支援有限的 rich-text 子集（**不支援** flex、grid、border-radius、
letter-spacing）。因此 `export/render.py` 有兩套渲染：
`to_html()` 是給實際輸出的現代 CSS 自包含單檔；`to_qt_preview()` 是 table-based 的
Qt 相容版本，兩者內容一致、樣式各自最佳化。**改了其中一個記得同步另一個。**

inline 預覽的定位是「快速確認要勾哪些選項」，不需要像素級精確。
需要 100% 保真時按「在瀏覽器中開啟」，走 `QDesktopServices.openUrl()`。

---

## 7. 為什麼不用 PyQtWebEngine（重要決策）

前一版的相依清單有 `PyQtWebEngine`。導入它可以解決兩件事：
Export 高保真預覽、以及用 mermaid.js 把流程圖畫出來。**兩件事都有更好的解法。**

| 需求 | WebEngine 方案 | 採用的方案 |
|---|---|---|
| Export 預覽保真度 | `QWebEngineView` 渲染 `to_html()` | **「在瀏覽器中開啟」按鈕**：`to_html()` 寫暫存檔 + `QDesktopServices.openUrl()`。保真度 100%、零依賴、三行程式（已實作） |
| Mermaid 流程圖顯示 | 內嵌 mermaid.min.js 唯讀渲染 | **移植前代 `FlowEditorDialog`**（QGraphicsScene）。不只能畫，還能讓人工調整 AI 產出的 to-be 流程 |

**決定性的理由不是體積，是重複投資。**
M4 原本就規劃移植前代的流程圖編輯器（泳道 × 階段矩陣、`parse_mermaid()`、
`render_flow_image()`）。那條路一次解決三件事：URD 分頁把 as-is / to-be 畫出來、
PDF / DOCX 匯出內嵌流程圖、以及 **AI 產的 Mermaid 可被人工調整後再匯出**——
最後這點是 mermaid.js 給不了的，它只能唯讀渲染。

若先裝 WebEngine 解決「看得到圖」，等 M4 移植編輯器時就會有兩套繪圖並存，
而 WebEngine 那套會變成純負債。

**代價（若日後真要導入，先確認能接受）**：
exe 從約 80MB 膨脹到 250–350MB、多出 `QtWebEngineProcess.exe`（部分公司防毒會額外掃、
首次啟動變慢）、放在 UNC 網路路徑時 sandbox 偶爾起不來、mermaid.min.js 必須內嵌
（公司環境連不到 CDN）。

**唯一該回頭裝的情境**：URD 需要在應用程式內做**互動式 HTML 編輯**
（富文字編輯器、或嵌入公司 Wiki 的所見即所得）。純顯示、純渲染圖表都不值得。

### 順帶：PDF 匯出不要走 Word COM

`pywin32` + `win32com.client` 開 Word 另存 PDF 看似省事，但需要機器真的裝了 Word、
在鎖定的 VDI 上常被政策擋、也無法 headless。前代已驗證
**`QTextDocument` + `QPrinter`** 在公司環境可行，且中文字型與流程圖內嵌都處理過了。
走那條，不要引入新風險。（`pywin32` 另外沒有 Linux/macOS wheel，
寫進 requirements 會讓非 Windows 環境 pip 直接失敗。）

---

## 8. 已修的坑（避免重蹈）

| 症狀 | 根因 | 解法 |
|---|---|---|
| 所有小字標籤後面出現灰色色塊、Evidence 卡片內每個 QLabel 都有藍框 | QLabel 繼承 QFrame，widget-level `QFrame { }` 樣式外洩到子標籤 | objectName 限定選擇器 + 追加 `QFrame#X QLabel { background: transparent; border: none; }` |
| 整個 chunk 的 evidence 消失且無錯誤訊息 | AI 交替回傳 dict 與 list，舊 `_ev()` 迭代 dict 得到 key 字串，`isinstance` 全部濾掉 | `_ev()` 先收斂型別，dict 包成 list |
| Outline 只看得到進度圓點，文字消失 | `QListWidget.setItemWidget` + `w.sizeHint()` 在 offscreen 下算出過小的 item 高度，子 label 被壓成 0 寬高 | 改為自訂 `OutlineRow`（ClickableFrame）直接排進 QVBoxLayout，不用 QListWidget |
| 切換 Section 時新舊標題疊字 | `deleteLater()` 要等事件迴圈 | 先 `setParent(None)` |
| 表格內的 Pill 頭尾被裁掉 | QLabel 的 sizeHint **不計入 QSS 的 padding**，且全域 `QWidget { font-size }` 會蓋掉 `setFont()`，導致字級與量測不一致 | font-size 同時寫進 QSS 與 QFont，再用 `QFontMetrics` 明確算 `setFixedHeight` / `setMinimumWidth` |
| ScoreRing 的 caption 疊在分數上 | 同一 rect 內兩段文字對齊衝突 | caption 移到環外，改用獨立 QLabel |
| QComboBox / QDateEdit 下拉箭頭出現殘影方塊 | `image: none` 單獨使用無效 | 需搭配 `width: 0px; height: 0px;` 再用 border 畫三角形 |
| 真實文字被當成 placeholder 顯示成灰色 | QSS 寫了 `QLineEdit[placeholderText] { color: ... }`，該選擇器會命中所有設過 placeholder 的輸入框 | 移除該規則 |
| 第一個分頁標籤左緣被切 | QTabBar 預設貼齊左緣；選中態加粗後寬度超出預算 | `QTabWidget::tab-bar { left: 20px; }`，且選中態不加粗（用顏色與底線表示） |
| Transcript 行號欄佔掉半個畫面 | HTML table 自動配寬 | 第一欄 `width="58"`、第二欄 `width="100%"` |
| Chrome 頂端出現「不受支援的命令列旗標」 | Playwright `chromium_sandbox` 預設 False，自動加 `--no-sandbox` | `chromium_sandbox=True` + `ignore_default_args=["--enable-automation"]` |

---

## 9. 測試與交接工具

`tools/` 底下的四支腳本是這個專案最有價值的資產之一。它們的存在理由是同一件事：
**讓「說改好了但其實沒改」無所遁形**。這在人機協作開發時是最常見也最難查的失敗模式 ——
逐條 diff 的錨點對不上會被靜默跳過，而多數缺漏不會拋錯，只會讓功能默默失效。

| 工具 | 用途 | 什麼時候跑 |
|---|---|---|
| `tools/selfcheck.py` | 以字串比對驗證 59 項改動是否真的落在檔案裡 | **每次改完、打包前** |
| `tools/shoot.py` | 離屏渲染 13 張截圖 + 匯出 md/html | UI 改動後 |
| `tools/report.py` | 把一次執行壓成可貼上的診斷報告 | 每次真實跑完 pipeline |
| `tools/bundle.py` | 專案原始碼 ⇄ 單一 Markdown 快照 | 交接、開新對話 |
| `tools/doc_probe.py` | 診斷讀不了的 `.doc` / 加密文件 | 使用者回報檔案讀取失敗時 |

### 慣例

- 改完一律 `python3 -m compileall -q .`，再跑 `python3 tools/selfcheck.py`。
  **compileall 只抓語法錯誤，抓不到 NameError 與漏掉的 import**，
  所以還要 `python -c "import ai.engine, ai.tgenie, ui.app"` 真的載入一次。
- **離屏截圖驗收**：`QT_QPA_PLATFORM=offscreen python3 tools/shoot.py` → `shots/01..13.png`。
  UI 改動後必須重跑並逐張目視。加了 UI 縮放後也要跑 `--scale 1.3` 確認沒有截斷。
  截圖腳本**必須接 `terms_proposed` signal**，否則 pipeline 會卡在 Terms 關卡。
- 像素驗證：對可疑區域直接取樣顏色（`PIL.Image.getpixel`），比肉眼可靠——
  §8 第一列的灰色色塊就是這樣才確認的。
- 測完清 `workspace/`、`runs/`、`__pycache__/`。
- Mock 供應者可完整跑通整條 pipeline，不需要網路或 t-Genie。

### 新增功能時，同時更新 selfcheck

每加一項功能就在 `tools/selfcheck.py` 的 `CHECKS` 加一行標記字串。
**這一步不是可選的**：沒加的話下一輪改動漏套用時不會有人發現。
標記要挑「這項功能存在就一定會有」的字串（函式名、關鍵常數），
不要挑會被改寫的註解或訊息文字。

### 交接與開新對話：`tools/bundle.py`

```bash
python tools/bundle.py pack            # 產生 URD_Studio_bundle.md（約 110K tokens）
python tools/bundle.py pack --code     # 只含程式與提示詞，不含文件
python tools/bundle.py unpack <file>   # 還原到 ./restored/
```

為什麼需要它：專案知識庫有時只吃純文字不吃 zip，公司環境也常擋下載。
這支腳本把所有原始碼串成一份 Markdown，可直接貼進對話或知識庫，需要時再還原成完整目錄。

兩個設計細節，改動時不要破壞：

- **外層用四個反引號**。提示詞模板（`ai/prompts/*.md`）內含三個反引號的程式碼區塊，
  用三個當圍籬會提早結束。
- **不收 `runs/` 與 `workspace/`**。那不只是執行期產物，還含有使用者的實際會議內容，
  不該進入會被貼上或分享的快照。

打包後務必做一次往返測試（`unpack` → `compileall` → `selfcheck`），
確認快照真的能還原成可執行的專案，而不是只給人看的。

---

## 10. 待辦（依優先序）

### 已完成（保留紀錄，避免重複投資）

| 項目 | 說明 |
|---|---|
| Export「在瀏覽器中開啟」 | 取代 PyQtWebEngine（見 §7） |
| Evidence 本地驗證 | `core/evidence.py`，四級判定 + 自動修正行號 + 跨行自動拆解（§4.2） |
| 專有名詞校正 | `core/glossary.py` + P0.5 Terms，AI 提案 / 本地執行 / 詞表自我累積（§4.1） |
| 列舉值正規化 | `_norm_source` / `_norm_conf` / `_norm_priority`（§4.3） |
| 提示詞長度預算 | `PROMPT_BUDGET` + `_urd_digest` / `_facts_digest`。修正 P4 因超長而中止 |
| DOCX / PDF 匯出 | `export/docx_writer.py` / `pdf_writer.py` |
| 開啟既有專案 | TopBar 的 Open |
| 唯讀資源 / 可寫資料分離 | `resource_dir()` / `user_dir()`（§1 鐵則 8） |
| 打包 | `URD_Studio.spec` + `build.bat` + `docs/打包指南.md` |
| 驗收工具 | `tools/selfcheck.py`、`tools/report.py` |
| 合規確認 | 逐字稿貼進 t-Genie 沒有問題。PII 遮罩維持開啟作為縱深防禦 |
| Regenerate | **已決定不做**，按鈕已移除。不滿意的欄位直接手動編輯 |

### 待辦

1. **打包實測**（最高優先，beta 發布的唯一阻塞項）
   `.spec` 與 `build.bat` 都寫好但**沒有在 Windows 實測過**。
   最大風險是 Playwright 的 node driver 能否被正確收進包裡。
   驗收步驟見 `docs/打包指南.md` §5，必須在**沒裝 Python 的機器**上測。
   若 Playwright 接不起來，退路是 beta 只散佈 Mock 模式。

2. **補 `stop_button` selector**
   `config/tgenie_profile.json` 目前留空，完成判定只靠「文字連續 3×800ms 不變」。
   t-Genie 生成中途停頓超過 2.4 秒會被誤判為完成而截斷。
   **症狀**：回應的 JSON 缺結尾大括號、`p3a_detail` 出現 repair 回合。
   實測時從 DevTools 抓。

3. **Terms 確認關卡的逾時保護**
   worker 無限期阻塞等待使用者。若使用者離開座位，SSO session 可能過期，
   回來按下確認後整條 pipeline 才失敗。建議等待超過 N 分鐘視同「略過校正」。

4. **詞表管理介面**
   個人詞表會隨使用累積也可能長歪。守門擋得掉子字串、否定詞、常用語，
   擋不掉「AI 猜錯專有名詞而使用者剛好也沒發現」（實測案例：`hrsd → HRIS`，
   但 HRSD 是真實部門名）。目前只能手動編輯 JSON。

5. **流程圖編輯器移植**（M4 核心）
   前代 `hr_dx_tool.py` 的 `FlowEditorDialog`。目標是讓 AI 產的 to-be Mermaid
   **回灌成可編輯流程圖**，調整後再輸出，形成閉環（見 §7）。
   完成後 DOCX / PDF 才能內嵌流程圖，目前只輸出 Mermaid 原始碼。
   注意前代鐵則：QGraphicsItem 的浮點尺寸要用 `QRectF` 不要用 `QRect`。

6. **beta 回饋處理**
   使用者回報時請他們附上 `--report` 的輸出（`runs\<時間>\REPORT.md`）。

## 11. 一句話給接手者

守住鐵則（**provider 抽象不可繞過**、**Playwright sync + 單執行緒、不引入
nest-asyncio**、**source 誠實標註**、**能本地驗證的就不要問 AI**、**AI 不得改寫逐字稿**、
**objectName 限定樣式 + 子 QLabel 重置**、**不裝 WebEngine**、
**可寫檔案一律走 `user_dir()`**）；
改完依序跑 `compileall` → `tools/selfcheck.py` → `tools/shoot.py` 逐張目視驗收，
並記得把新功能加進 selfcheck 的檢查表；
下一個里程碑是 §10 的第 1 項（Windows 打包實測），那是 beta 發布的唯一阻塞項。
