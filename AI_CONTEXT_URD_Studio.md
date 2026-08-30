
# AI Context — URD Studio
 
> **給接手的 AI 代理或工程師**。先讀完本文件再動程式。
> 承接前代 `hr_dx_tool.py`（訪談擷取工具）的角色，但**不是**它的延續：URD 框架改為
> 對齊公司通用 template，並把 AI 放在核心而非附屬。
> 行號會位移，一律以「檔名 / 類別 / 函式名稱」為準。
 
---
 
## 0. 一段話總覽
 
**PyQt5 桌面應用**，多檔專案。流程：**Upload（填單 + 上傳逐字稿）→ Processing（AI pipeline，
8 步）→ Workbench（AI Analysis / URD / Transcript / Export 四分頁）**。
逐字稿經本地前處理（行號 `L0001`、PII 遮罩、切 chunk）後送公司 Web AI（t-Genie，指定使用 Claude Opus 4.6，
無 API，走 Playwright 瀏覽器自動化），產出的每個欄位都帶 **source / confidence /
evidence / status** 四個追溯屬性。完整度統計與引文驗證都由**本地決定性計算**，
只有質性評分交給 AI。
 
---
 
## 0.1 開發原則與驗收用語

> 這一節（連同 §1 的鐵則）另有一份濃縮版在 `urd_studio/CLAUDE.md`，
> 隨 repo 散佈，讓直接在 repo 裡開工的代理立刻拿到取捨順序與用語紀律。
> **權威來源是這份檔案**；改完跑 `python tools/sync_context.py` 同步
> `AI_CONTEXT_URD_Studio.md`（會自動剝除 LOCAL-ONLY 區塊）。

### 開發模式：先確認「驗過沒有」，再說「修好了」

開發環境與驗收環境是分開的：**開發機連不到 t-Genie**（它在公司內網）。
開發機負責「把改動做對、做完、做好看」，然後推上 GitHub；
使用者拉到公司電腦上才能真的接 t-Genie 跑。

**因此不要假裝驗過沒驗過的東西。** 講「已修好」之前先確認是哪一種：

| 說法 | 條件 |
|---|---|
| 「已驗證」 | 在這台機器上實際跑過並看到結果 |
| 「已實作，未驗證」 | 程式寫完、compileall + selfcheck 過，但這台機器跑不到那條路徑 |

t-Genie 相關的每一項都屬於第二類。混用這兩種說法會讓使用者帶著錯誤的信心
進公司環境，浪費的是他往返兩地的時間。

### 兩個 Windows 專屬的陷阱（實測踩過，會靜默毀損程式碼）

1. **不要用 `bash -c "長字串"` 執行含反斜線的 patch script。**
   Windows 的 argv 引號規則疊上 MSYS 重新解析，會吃掉一層反斜線 ——
   patch 裡的 `"\n"` 變成真正的換行，寫出來的 `.py` 是壞的，
   而且要到 `compileall` 才會發現。**把命令寫成 `.sh` 檔再 `bash file.sh`**，
   或直接用 Write 工具寫 Python patch script。

2. **文字 I/O 會把檔案改成 CRLF，讓後續 patch 的 LF 錨點靜默失配。**
   `open(p,'w').write(s)` 在 Windows 上預設 `newline=None`，會把 `\n` 轉成
   `\r\n`。下一輪 `s.replace(old, new)` 的 `old` 是 LF，就對不上了 ——
   **而且這些 script 大多沒有 assert，會安靜跳過**（正是 §9 講的那種失敗模式）。
   一律明寫 `open(p, encoding='utf-8', newline='')`。

### 驗收順序

```bash
python -m compileall -q core ai ui export tools main.py   # 只抓語法
python tools/selfcheck.py                                  # 改動有沒有落檔 + 跨檔案契約
python -c "import ai.engine, ui.app, export.docx_writer, export.pdf_writer"
QT_QPA_PLATFORM=offscreen python tools/shoot.py            # UI 改動後
QT_QPA_PLATFORM=offscreen python tools/uitest_notes.py     # 動到 Note 相關程式後
```

第三步不能省：`compileall` 抓不到 NameError 與漏掉的 import。
沒有 playwright 的機器要把 `ai.tgenie` 從那一行拿掉，改用 `compileall` 與
AST 掃描代替 —— 但要記得那條路徑因此完全沒被驗證過。

**離屏截圖裡的文字若是空白**，那是環境缺 CJK 字型，不是版面壞掉。
判讀截圖時看的是**版面、色塊、間距、有沒有被裁切**，不要因為看不到字就以為有 bug。
色塊仍然有效：優先級 pill 的紅／琥珀／灰、來源 pill 的綠／琥珀，
用取樣顏色（`PIL.Image.getpixel`）驗證比肉眼可靠。

### 優先序：可用性 > UI/UX > 功能完整性

使用者是 HR，不是工程師；他要的是「今天就能拿去用」，不是「功能表很長」。
所以做取捨時一律照這個順序：

1. **可用性** —— 跑得起來、不會炸、出錯時看得懂發生什麼事。
   一個會在使用者端拋 traceback 的新功能，價值是負的。
2. **UI / UX** —— 看得懂、點得到、不用教學就會用。**順帶要好看**：
   對齊、間距、留白、色彩克制。這個工具的使用者要拿它產出的東西去面對主管，
   介面醜會直接折損他對內容的信心。設計 token 一律從 `ui/theme.py` 取。
3. **功能完整性** —— 最後才補。缺一個進階選項不會擋住任何人，
   一個半成品的進階選項會。

**快、狠、準。** 具體是指：

- 有把握就直接做完，不要先問「要不要做」再做。判斷不了才問，
  而且要問「A 還是 B」，不要問「你覺得呢」。
- 一次改到底。不要留 TODO、不要留「之後再接上」的半截函式 ——
  這個專案已經因為「文件說有、程式碼沒有」吃過大虧（見 §10 的歷史）。
- 寧可少做一個功能，不要多做一個沒接線的功能。
- 每加一項功能，同時在 `tools/selfcheck.py` 加一條標記。這一步不是可選的。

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
  priority.py           優先級詞彙表與本地 rank 推導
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
  widgets/priority_editor.py  可編輯的優先級下拉
  widgets/note_card.py  人工補充卡片（NoteCard / NotesSection）
export/
  render.py             to_markdown / to_html / to_qt_preview / to_strategy_markdown
  docx_writer.py        python-docx 實作
  pdf_writer.py         QTextDocument + QPrinter
config/
  tgenie_profile.json   t-Genie selector 與逾時設定（外置）
  priority_scheme.json  優先級詞彙表（label / rank / aliases）
  glossary.json         專有名詞校正表（會被程式寫入，隨使用累積）
tools/
  shoot.py              離屏截圖驗收（13 張）
  selfcheck.py          原始碼自我檢查（143 項，含三項跨檔案契約檢查）
  uitest_notes.py       離屏 widget 測試（Note 的狀態管理）
  sync_context.py       把外層 CLAUDE.md 同步成 AI_CONTEXT（剝除 LOCAL-ONLY）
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
 
### 3.4 優先級：詞彙自由，順序固定
 
實務上使用者會標「必要」而不是 MoSCoW 的制式選項，但排序、篩選、統計與
下游 AI 產 PRD 都需要固定的機器值。所以拆成兩個欄位：
 
| 欄位 | 內容 |
|---|---|
| `Requirement.priority` | 使用者看到與匯出的文字，**自由** |
| `Requirement.priority_rank` | 本地從詞彙表推導的整數，**機器用** |
 
詞彙表在 `config/priority_scheme.json`，`core/priority.py` 負責正規化。
`aliases` 把 AI 回的 `Must Have` 對回 `必要`；認不出來的值原樣保留並給
`custom_rank`（9，排最後），UI 標示「自訂」。
 
**rank 永遠由本地算，不問 AI** —— 與 completeness、引文驗證同一個原則。
排序一律用 rank，不要用 label 的字串（「必要 / 重要 / 加分」按字串排是亂的）。
 
守門細節：包含比對時若命中字串前面緊接著否定詞就跳過，
否則「不必要」會被判成「必要」。
 
### 3.5 Note：人工補充與 AI 產出分離
 
`URDDocument.notes: List[Note]`，`target` 可以是章節 key、欄位 key
或 `req:REQ-01`，一套機制涵蓋所有層級。
 
**絕對不要把補充文字併進 `Field.value`。** 那個欄位帶著四個追溯屬性，
混入人工文字之後，一個標著 `Extracted / 信心高` 的欄位裡就同時有
「AI 從逐字稿抓的」與「人自己寫的」—— 追溯性當場報廢，
而那是這個工具唯一的核心價值。
 
Note 不計入完整度統計（那些數字是「AI 產出的品質」），
但可以另外顯示「N 則補充」。
 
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
 
### 5.4 模型選擇（`preferred_model`）
 
t-Genie 的預設模型是 Flash 等級（輕量快速），適合問答但不適合我們的任務 ——
長逐字稿、嚴格 JSON 契約、逐字精確的引文，這些都吃模型能力。
`config/tgenie_profile.json` 的 `preferred_model` 設為 `"Claude Opus 4.6"`。
 
**最重要的一點：開新對話會整頁重新載入，模型被重設回預設值。**
 
這是實測抓到的缺陷。`_select_model()` 若只在 `start()` 呼叫一次，
則一次分析中只有第一則訊息用到指定的模型，
**其餘七到十次呼叫全部跑在預設的 Flash 上，而且從外部完全看不出來**。
 
所以 `_new_conversation()` 結尾必須呼叫 `_ensure_model()`：
它先比對目前按鈕上的文字，已經正確就不動，成本很低。

**設定檔的載入必須是疊加式，不能「有個人覆寫就整份取代」。**
`%LOCALAPPDATA%\URD Studio\config\tgenie_profile.json` 是舊版留下的話，
新版程式加的 `stop_button` / `preferred_model` 會被舊檔的空字串蓋掉，
而且完全不報錯 —— 只會讓整條 pipeline 安靜地跑在預設模型上。
`TGenieConfig.load()` 因此是三層：dataclass 預設 → 隨程式散佈的預設 → 個人覆寫。
 
其他實作要點：
 
- 模型鈕沒有穩定的 id 或 `data-*`，靠特徵找：文字含 `gemini` / `claude` / `gpt`
  且寬度小於 `model_button_max_width`（400）。
- **找不到指定的模型時沿用預設，絕不中斷** —— 模型清單會隨時間變動，
  寫死名稱又沒有退路的話，哪天下架就整條 pipeline 掛掉。
- 模型清單用 locator 掃描是安全的，不像側欄的 ⋮ 會因為掃描而消失（見 5.5）。
### 5.4a 回覆完成判定（`stop_button`）
 
**兩個條件同時成立才算完成，缺一不可：**
 
1. 停止生成鈕消失（`[data-tooltip-id='stop-tooltip']`）—— 最可靠的訊號
2. 回覆文字連續 `stable_polls` 次不變 —— 鈕消失的瞬間串流可能還在渲染
只靠第 2 條會出事：**模型在開始輸出前的思考期間，文字同樣「連續不變」**。
換成 Opus 之後思考時間變長，driver 在還沒開始講話時就判定講完了，
回傳的只有「Reasoning... Let me identify...」那幾行，真正的 JSON 還沒生成。
Flash 幾乎立刻串流所以從未暴露這個問題。
 
實作要點：
- 停止鈕用 `count() > 0` 判斷，**不要用 `is_visible()`** ——
  它在生成結束後是從 DOM 移除的，對已消失的元素呼叫 `is_visible()` 會拋例外。
- 文字還是空的就不要開始倒數（空白狀態也是「連續不變」）。
- 從頭到尾沒偵測到停止鈕時要 log 一則 warn ——
  代表 selector 失效，完成判定退化成只靠文字穩定，使用者必須知道。
### 5.5 對話清理（`--cleanup`）
 
一次分析會建立七到十個對話，跑幾次就把使用者的側欄塞滿。
 
**標記機制**：`_send_once()` 在每個新對話的第一行加上
`[URD Studio] <pass_tag>`，t-Genie 拿第一行當對話標題，
所以側欄一眼就能辨識，而且可以精準定位。
 
**只刪「標題以標記開頭」的對話**，用 XPath 的 `starts-with(normalize-space(.), ...)`
而不是 `has_text`（子字串比對）—— 使用者自己的對話若剛好提到這個字串就會被誤刪。
刪除不可逆，比對條件寧可嚴格。
 
**hover 狀態極度脆弱，這是整個功能最難的地方**：
 
| 作法 | 結果 |
|---|---|
| `page.evaluate` 掃描 DOM | ⋮ 消失 |
| Playwright 的 `locator.click()` | ⋮ 消失（它會先做 actionability 檢查） |
| **`page.mouse.move` / `click` + 座標** | **可行** |
 
刪除流程（全程用座標，偏移量都在設定裡）：
 
1. hover 該列 → ⋮ 出現在行右緣內縮 `menu_dx_from_right`（14px）
2. 點 ⋮ → 彈出 `div.z-20.w-40`，Delete 在高度的 75% 處
3. 點 Delete → 行內出現 ✓（左）✗（右），點 `confirm_dx_from_right`（62px）處的 ✓
**備援落點不可以盲點。** 選單沒出現有兩種可能：渲染成別的 class（往下點得到
Delete），或前一步點 ⋮ 根本沒點中（往下點會落在**下一列對話**上）。程式分不出
是哪一種，而下一步的確認鍵也是盲點的 —— 兩個盲點串起來就可能刪掉使用者自己的
對話，且不可逆。所以走備援之前先確認畫面上真的有 Delete 元素
（`delete_menu_item_text`），確認不了就放棄這一列。

**每刪一次都驗證數量真的減少**，沒減少就停 —— 否則 selector 失準時會無限點擊。
每一輪都要**重新查詢**對話列：刪掉一列之後側欄會重排，舊的 locator handle
會指向錯的元素。

**`div.z-20.w-40` 偶爾不渲染。** 硬要求它出現（找不到就拋例外）會讓整批刪除
在第一列就中止 —— 實測症狀是「已刪除 0 個」外加 `RuntimeError: 刪除選單沒有出現`。
退到相對 ⋮ 的固定位移點擊即可，偏移量放在 `delete_menu_fallback_dx/dy`。
 
**側欄預設收合，收合時對話列不在 DOM 裡**，任何定位都會命中 0 個。
`_ensure_sidebar()` 先看對話列在不在，不在才點展開鈕
（`.sidebar-bt-lg` / `.sidebar-bt-sm`，是 `<div>` 不是 `<button>`）。
那顆是**切換**鈕，不能盲點，本來就展開的話會被關掉。
 
`auto_delete_conversations` 維持 `false`：pipeline 失敗時會需要回頭看那些對話，
而那正是最需要它們的時候。使用者用 `--cleanup` 手動觸發即可。
 
### 5.6 接入與維護
 
- 所有 selector 在 `config/tgenie_profile.json`，前端改版只改設定不改程式。
- `send_button` / `stop_button` / `new_chat_button` 留空時各自有 fallback
  （Enter 送出 / 只靠文字穩定 / 重新導向 URL 開新對話）。
  **建議實測後補上真實 selector**，尤其 `stop_button`——它是最可靠的完成訊號。
- `python main.py --provider tgenie --selftest` 會逐項回報哪個 selector 失效。
- 長提示詞用 `locator.fill()` 一次寫入，**不要用 `type()`**（數千字會慢到不可用，
  且換行會被前端當成送出）。
### 5.7 已知風險（尚未解決，需實測）
 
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
| 指定了 Opus，實際整條 pipeline 跑在 Flash 上 | 開新對話會整頁重載，模型被重設；`_select_model()` 只在 start() 呼叫一次 | `_new_conversation()` 結尾呼叫 `_ensure_model()` |
| 側欄 selector 全部命中 0 個但看不出原因 | 側欄預設收合，對話列不在 DOM 裡 | `_ensure_sidebar()`，且先判斷狀態再點切換鈕 |
| 自動包 `tr()` 的腳本把程式碼切得亂七八糟 | `ast` 的 `col_offset` 是 **UTF-8 位元組偏移**，中文一字三位元組，直接切 str 會錯位 | 全程用 `bytes` 操作 |
| 切換語言後 Export 頁停在舊語言 | 模組層級的 `tr()` 在 import 當下就求值 | 延到 `_build()` 執行時再翻譯；函式預設參數同理（`padding = padding or T.S4`） |
| 英文逐字稿的發言者全部落空 | `_SPEAKER_RE` 的字元類別不含括號，`Karen (PM):` 整段被當內文 | 字元類別補上 `()`，另加 `[Name]` 格式 |
| 換模型後 `p0_terms` 只收到「Reasoning...」半截內容 | 完成判定只靠文字穩定，模型思考期間文字不變被誤判為結束 | 接上 `stop_button`，雙條件判定（§5.4a） |
| 指定了 Opus，實際整條 pipeline 跑在預設模型上 | 開新對話會整頁重載，模型被重設 | `_new_conversation()` 結尾呼叫 `_ensure_model()` |
| 「不必要」被判成「必要」 | 優先級用包含比對，命中了否定詞後面的字 | 命中位置前緊接否定詞就跳過 |
 
---
 
## 9. 測試與交接工具
 
`tools/` 底下的四支腳本是這個專案最有價值的資產之一。它們的存在理由是同一件事：
**讓「說改好了但其實沒改」無所遁形**。這在人機協作開發時是最常見也最難查的失敗模式 ——
逐條 diff 的錨點對不上會被靜默跳過，而多數缺漏不會拋錯，只會讓功能默默失效。
 
| 工具 | 用途 | 什麼時候跑 |
|---|---|---|
| `tools/selfcheck.py` | 字串比對 + **跨檔案契約檢查**（143 項） | **每次改完、打包前** |
| `tools/uitest_notes.py` | 離屏 widget 測試：補充的即時儲存與空白清除 | 動到 Note 相關程式後 |
| `tools/sync_context.py` | 文件單一權威來源，`--check` 可驗是否落後 | 改完 CLAUDE.md |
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
**不要挑在檔案裡到處都是的通用字**（曾寫過檢查 `"Tuple"` 是否在 glossary.py 裡，
那永遠會通過，等於沒有檢查），也不要挑會被改寫的註解或訊息文字。
 
### 跨檔案契約檢查
 
字串比對只能驗「某個東西在不在」，驗不出「兩個檔案的約定是否一致」。
這類不一致最陰險 —— 不會拋錯，只會讓功能靜默失效。已納入的三項：
 
| 檢查 | 抓什麼 |
|---|---|
| 品質評分 key | `schema.QUALITY_SUBSCORES` 的 key 必須都出現在 `p4_review.md`。實測踩過：key 對不上，AI 回傳的分數被丟掉，UI 顯示 0 分卻毫無異狀 |
| 提示詞變數 | `.md` 裡的 `{var}` 必須都有在 engine 提供。漏了會把 `{priority_labels}` 這串字面文字送給 AI，不報錯但品質變差 |
| schema 冒煙測試 | `blank(meta)` / `to_dict` / `from_dict` 要能跑通。字串比對驗不出函式簽章，少一個參數會在 pipeline 第一步才炸 |
 
### 進公司環境的第一次執行順序

這台開發機連不到 t-Genie，所有 t-Genie 相關的東西都是「已實作，未驗證」。
到公司之後**照這個順序跑**，理由是讓每一步的失敗都便宜 ——
一次完整 pipeline 要十幾分鐘，用它來發現一個 selector 壞掉太浪費。

```
1. python main.py --provider tgenie --selftest
```

先看兩行新加的輸出：

- `[OK] 停止鈕語意正確（閒置時命中 0 個）`
  這行是 NG 的話 **先停下來**，把 `ai/tgenie.py` 的 `count() > 0`
  改成 `is_visible()` 再繼續。不修的話每次呼叫都會跑滿 300 秒，
  八到十次呼叫等於四十分鐘後才發現（§5.4a）。
- `[OK] 往返測試` 若在 45 秒內沒完成，原因幾乎一定是上一行。

還要確認 `[OK] 使用中的模型：Claude Opus 4.6`。落在預設模型上的話，
整條 pipeline 的品質會無聲下降（§5.4）。

```
2. 用一份「短的」逐字稿跑完整流程
```

不要一開始就拿真實的長逐字稿。短稿能在幾分鐘內走完八個步驟，
而且 Terms 確認關卡、evidence 驗證、四個分頁、五種匯出都會被碰到。
跑完看 `runs/<timestamp>/` 裡的 prompt 與 response 是否合理。

```
3. python main.py --cleanup
```

**最後才做，而且先看它印的探測結果。** 確認「標題含標記者」與
「可定位的列數」兩個數字**相等**再讓它真的刪。不相等代表定位條件有偏差，
而刪除不可逆（§5.5）。

```
4. build.bat（打包）
```

`dist\URD_Studio\_internal\playwright\driver\` 要存在，
且**必須拿到沒裝 Python 的機器上測**——開發機上的 exe 會意外借用本機環境，
看不出真正的缺件。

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
 
### 已完成
 
功能開發告一段落，**已能用真實 t-Genie 跑完整條 pipeline 並產出 URD**。
 
| 項目 | 說明 |
|---|---|
| Evidence 本地驗證 | 四級判定 + 自動修正行號 + 跨行自動拆解（§4.2） |
| 專有名詞校正 | AI 提案 / 本地執行 / 詞表自我累積（§4.1）；拉丁語系用詞邊界取代 |
| 列舉值正規化 | `_norm_source` / `_norm_conf` / `_norm_priority` |
| 提示詞長度預算 | `PROMPT_BUDGET` + digest；facts JSON 緊湊格式省 21% |
| 多語 | 輸入偵測 / 輸出語言 / UI 語系三軸獨立 |
| UI 縮放與高 DPI | `PassThrough` + `apply_scale()` |
| DOCX / PDF 匯出 | `export/docx_writer.py` / `pdf_writer.py` |
| 開啟既有專案 | TopBar 的 Open |
| 唯讀資源 / 可寫資料分離 | `resource_dir()` / `user_dir()` |
| 模型選擇 | `preferred_model`，每次開新對話重選（§5.4） |
| **回覆完成判定** | `stop_button` 雙條件（§5.4a）。這是換模型後能跑通的關鍵 |
| 對話清理 | `--cleanup`，標記 + 座標操作（§5.5） |
| 舊版 `.doc` 與加密文件 | piece table 解析 + IRM 偵測（§4.4） |
| **優先級可編輯** | 詞彙表外置 + 本地 rank（§3.4）+ `ui/widgets/priority_editor.py` |
| **人工補充 Note** | 資料結構 + UI + 四種匯出格式（§3.5）。handoff 區塊標 `human_notes:` |
| **`_ensure_model()`** | 開新對話後重選模型（§5.4）。不修的話整條 pipeline 跑在預設模型上 |
| **對話清理可用** | starts-with 定位 + 選單備援落點 + `probe_dom` / `probe_buttons`（§5.5） |
| **`--cleanup`** | `main.py` 手動觸發，刪不掉時直接附上 DOM 探測結果 |
| **路徑韌性** | `_RESOURCE_MARKER` 探測式資源目錄、`seeded_user_config()`、`diagnose_paths()` |
| **設定疊加式載入** | 舊的個人覆寫檔不再蓋掉新版程式加的鍵（§5.4） |
| 打包 | `.spec` + `build.bat` |
| 驗收工具 | selfcheck（含跨檔案契約檢查）/ shoot / report / i18n_scan / bundle / doc_probe |
| Regenerate | **已決定不做**，按鈕已移除 |
 
### 待辦
 
1. **Windows 打包實測**
   `.spec` 與 `build.bat` 寫好但尚未在乾淨環境驗收。
   最大風險是 Playwright 的 node driver。**必須在沒裝 Python 的機器上測**。
2. **PII 多國格式**（合規項，**這不是「少一個功能」**）

   `core/transcript.py` 的 `MASK_RULES` 只認台灣身分證、手機、`NT$`。
   德國電話、`€`、IBAN、美國 SSN、日本マイナンバー 一個都不會被遮罩。

   關鍵在於這件事的性質：程式已經有語言偵測（`core/lang.py`）、日德語系檔、
   英文範例逐字稿 —— **架構上完整假設了 ESMC / JASM 同仁會用它**。
   而遮罩是「逐字稿送進公司 Web AI」這條資料流上唯一的保護措施。
   所以現況不是功能缺一塊，是**海外同仁一旦開始用，未遮罩的個資就已經送出去了**。
   德國適用 GDPR。

   兩條路，**先擋比先補快，而且更安全**：

   - **（建議先做）硬性擋門**：`w_upload.py` 偵測到 `doc.language` 不是 `zh-TW`
     時顯示明確警告並停用「開始分析」，直到規則補齊。幾十行的事。
   - **（本體）補規則**：依 `doc.language` 套用對應國別的 `MASK_RULES`，
     並寫一支遮罩驗收工具，讓 DPO 看得到具體證據而不是口頭保證。

   **決策未定** —— 先擋還是先補需要使用者拍板。在拍板之前，
   請不要讓任何海外同仁拿到這支程式。

3. **日德文翻譯**
   `config/i18n/{ja,de}.json` 是空骨架（94 條）。**現在就可以寄給 JASM / ESMC 同仁填**，
   不必等打包。空著不會壞，會回退顯示繁中。
4. **Terms 確認關卡的逾時保護**
   worker 無限期阻塞等待使用者。離座太久會導致 SSO 過期。
5. **詞表管理介面**
   守門擋得掉子字串、否定詞、常用語，擋不掉「AI 猜錯專有名詞而使用者剛好也沒發現」。
   目前只能手動編輯 JSON。
6. **多語的剩餘部分**
   Mock 假資料與範例逐字稿仍是中文（英文版 `sample_transcript_en.txt` 已有）。
7. **流程圖編輯器移植**（M4 核心）
   讓 AI 產的 to-be Mermaid **回灌成可編輯流程圖**，形成閉環（見 §7）。
   完成後 DOCX / PDF 才能內嵌流程圖。
8. **beta 回饋處理**
   請使用者附上 `--report` 的輸出。
## 11. 一句話給接手者
 
守住鐵則（**provider 抽象不可繞過**、**Playwright sync + 單執行緒、不引入
nest-asyncio**、**source 誠實標註**、**能本地驗證的就不要問 AI**、**AI 不得改寫逐字稿**、
**objectName 限定樣式 + 子 QLabel 重置**、**不裝 WebEngine**、
**可寫檔案一律走 `user_dir()`**）；
改完依序跑 `compileall` → `tools/selfcheck.py` → `tools/shoot.py` 逐張目視驗收，
並記得把新功能加進 selfcheck 的檢查表；
下一個里程碑是 §10 的第 1 項（Windows 打包實測），那是 beta 發布的唯一阻塞項