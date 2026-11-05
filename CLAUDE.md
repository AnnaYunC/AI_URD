# URD Studio — 給 AI 代理的入口

**動任何程式之前，先完整讀 [`AI_CONTEXT_URD_Studio.md`](AI_CONTEXT_URD_Studio.md)。**
那份是這個專案的權威文件：架構鐵則、資料模型、AI pipeline、t-Genie driver、
UI 規格、已修的坑、以及待辦。

**接手的話從它的 §0.1「現在走到哪裡」開始讀** —— 那一節寫了現在能做什麼、
哪些已驗證、哪些只是「已實作未驗證」、以及下一步是什麼。

**核心價值是 AI 分析**（AI_CONTEXT §11.1）：讓使用者透過 AI 輔助，快速找到
缺口、補齊問題，並且馬上知道業界作法與可能的解法，不用等。自動產出 URD 是
基本功能；每個欄位追溯回逐字稿是輔助 —— 它讓分析可信，所以相關鐵則一條都
不鬆，但它不是賣點。取捨新功能時先問「有沒有讓使用者更快找到缺口、看到解法」，
再問「會不會讓分析依據的事實變得不可信而沒人看得出來」。

這裡只放「立刻就必須知道」的五件事。

---

## 1. 取捨順序：可用性 > UI/UX > 功能完整性

使用者是 HR，不是工程師。他要的是「今天就能拿去用」，不是「功能表很長」。

1. **可用性** —— 跑得起來、不會炸、出錯時看得懂發生什麼事。
   一個會在使用者端拋 traceback 的新功能，價值是負的。
2. **UI / UX** —— 看得懂、點得到、不用教學就會用。**順帶要好看**：
   對齊、間距、留白、色彩克制。這個工具的產出要拿去面對主管，
   介面醜會直接折損使用者對內容的信心。設計 token 一律從 `ui/theme.py` 取。
3. **功能完整性** —— 最後才補。缺一個進階選項不會擋住任何人，
   一個半成品的進階選項會。

**快、狠、準**：有把握就直接做完，不要先問「要不要做」；判斷不了才問，
而且要問「A 還是 B」。一次改到底，不要留 TODO、不要留「之後再接上」的半截函式
—— 這個專案已經因為「文件說有、程式碼沒有」吃過大虧。
寧可少做一個功能，也不要多做一個沒接線的功能。

## 2. 用語紀律：「已驗證」與「已實作，未驗證」不可混用

| 說法 | 條件 |
|---|---|
| 「已驗證」 | 在手上這台機器實際跑過並看到結果 |
| 「已實作，未驗證」 | 程式寫完、`compileall` + `selfcheck` 過，但這台機器跑不到那條路徑 |

**開發機連不到 t-Genie**（它在公司內網），所以 `ai/tgenie.py` 的每一項都屬於
第二類。混用這兩種說法會讓使用者帶著錯誤的信心進公司環境，
浪費的是他往返兩地的時間。

## 3. 改完一定要跑的驗收

**一個指令跑完整套**（推薦，平台規則寫在程式裡，不靠人記）：

```bash
python tools/testrun.py            # 全部，約 65 秒
python tools/testrun.py -k flow    # 只跑名字含 flow 的
```

它照「便宜到昂貴」的順序跑 compileall → selfcheck → i18n_scan → import 冒煙
→ 19 支 uitest，失敗的細節直接印在摘要下面。**不要改用 pytest**：這套測試的價值在
每一支工具的 docstring 所記的「它守哪一類不拋錯的失敗」，換 runner 不會多
一條防護，卻會踩到兩件事 —— `uitest_scale` / `uitest_readability` /
`uitest_priority` 必須走真實 Qt 平台（offscreen 沒有字型，量到的每個數字都
是假的），而且 pytest 不在公司那台的環境裡，測試路徑多一個安裝步驟就會有人
跳過測試。

下面是手動逐項跑的版本。前三行**每次都要跑**，後面幾行看你動到什麼：

```bash
python -m compileall -q core ai ui export tools main.py
python tools/selfcheck.py                                # 應該全過、返回碼 0
                                                           # （通過數不寫死，項目數會一直加；
                                                           #   看 rc，不要看記在文件裡的舊數字）
python tools/i18n_scan.py                                # 動到任何畫面文字都要跑
python -c "import ai.engine, ui.app, export.docx_writer, export.pdf_writer"

QT_QPA_PLATFORM=offscreen python tools/shoot.py          # 動到 UI（14 張截圖）
QT_QPA_PLATFORM=offscreen python tools/uitest_sources.py # 動到來源／輪次／追問表／專案檔存讀
QT_QPA_PLATFORM=offscreen python tools/uitest_translate.py # 動到翻譯視圖／英文匯出的標籤
QT_QPA_PLATFORM=offscreen python tools/uitest_paths.py   # 動到檔案位置／設定搬遷
python tools/uitest_scale.py                             # 動到版面／間距／字級
QT_QPA_PLATFORM=offscreen python tools/uitest_notes.py   # 動到人工補充（Note）
python tools/uitest_flow.py                              # 動到 core/mermaid.py 或流程圖
python tools/uitest_attachment.py                        # 動到 pii / attachment / 遮罩規則
python tools/uitest_analysis.py                          # 動到品質評分／訪談大綱
python tools/uitest_readability.py                       # 動到內文字級／行距／行寬
python tools/uitest_priority.py                          # 動到優先級控制項／需求清單
QT_QPA_PLATFORM=offscreen python tools/uitest_editing.py # 動到編輯／確認控制項、Note、匯出選項
QT_QPA_PLATFORM=offscreen python tools/uitest_terms.py   # 動到專有名詞確認關卡／詞表／詞表管理
QT_QPA_PLATFORM=offscreen python tools/uitest_intake.py  # 動到 Intake Form（P6／分頁／匯出）
QT_QPA_PLATFORM=offscreen python tools/uitest_solution.py # 動到 Solution Preview（P7／落地路徑）
python tools/uitest_cleanup.py                           # 動到對話清理的落點計算
python tools/uitest_selftest.py                          # 動到連線測試的判定或結果畫面（走真實平台）
python tools/uitest_longtext.py                          # 動到表格、流程圖節點、會截斷文字的地方（走真實平台）
python tools/uitest_toc.py                               # 動到匯出的標題、目錄、書籤（走真實平台）
QT_QPA_PLATFORM=offscreen python tools/uitest_shapes.py  # 動到表格欄位／AI 輸出形狀收斂
```

第三行不能省：`compileall` 抓不到 NameError 與漏掉的 import。

**`uitest_scale.py` 與 `uitest_readability.py` 千萬不要加
`QT_QPA_PLATFORM=offscreen`。** 它們刻意走真實平台外掛 —— offscreen 在多數
機器上一個字型都沒有，QFontMetrics 會全部失真，「文字放不放得下」「一行幾個字」
這兩整類 bug 就完全量不到。前者開 1440x900、後者開 1920x1080，
量的是相反方向的失敗。

另一條同類的地雷：**QSS 沒有 `line-height`**，寫了會被 Qt 靜默忽略。
內文行距只有走 `ui/widgets/common.rich_body()` 的 rich text 才有效
（詳見 AI_CONTEXT §6.1）。

第三條：**驗收工具自己也要跟 `main.py` 一樣套用 `theme.qss()`、
`theme.palette()` 與 `theme.app_font()`**，否則它量到的是「Qt 預設外觀」——
一個使用者不存在的畫面。2026-09-17 同一天踩到兩次：`uitest_editing.py`
量了很久的錯高度（行為類的檢查剛好不受影響，所以一直沒人發現），
`uitest_scale.audit_english_fits()` 第一版則因為還沒設字型，
連清單的「•」都被判成放不下（330 個假警報）。

第四條：**英文比中文長，中文放得下不代表英文放得下。**
`QCheckBox` 既不換行也不截斷，放不下就直接切掉；不換行的 `QLabel`
最小寬度就是整串文字，會把同列右邊的按鈕推出畫面。
`tools/uitest_scale.audit_english_fits()` 兩種語言 × 三個視窗尺寸都掃，
判準用 Qt 自己的 `sizeHint()`（自己算 QSS padding 一定會錯）。

第五條：**`tr()` 不可以出現在模組層級。** 它會在 import 當下就求值，而
`main.py` 的 `from ui.app import …` 發生在 `i18n.set_language()` 之前 ——
那些字串會永遠凍結在繁體中文。症狀是「某一塊畫面永遠是中文」，而
`i18n_scan` 照樣印 100%（翻譯檔裡有，只是沒人去查表），
`audit_english_fits` 也抓不到（中文比英文短，永遠放得下）。
清單一律包成函式，在 `_build()` 執行時才呼叫；
`selfcheck` 的 AST 契約「介面字串不得在模組層級翻譯」守著整個 `ui/`。

第六條（2026-10-14 設計系統）：**新按鈕的 objectName 只能從
`theme.BUTTON_TIERS` 挑**（Primary／Secondary 系／Link／Danger），移除與刪除
一律 Danger；`uitest_editing.test_button_tiers` 會走過整個工作台。
**符號不用字型字元、不用 SVG**：勾、箭頭、狀態點都是 QPainter 畫的
（`theme.check_image()`、`common.StatusIcon`）—— 字型字元跨機器長得不一樣，
qsvg 外掛打包後有沒有被收進去沒有人驗過。
**不要加 application 層級的 Python event filter**（`app.installEventFilter`）：
它會被叫去處理每一個事件，包括正在被銷毀的 widget 的，2026-10-14 實測三次
access violation 兩次。要全域監聽就接訊號（例如 `QApplication.focusChanged`）。
同一類的另一條：**子元件的訊號不要接到呼叫 `self` 的 lambda**，接 bound method，
延後執行用掛在自己底下的 `QTimer(self)`。換縮放時整個視窗重建，子元件在銷毀
途中還會發訊號，lambda 會打進一個拆了一半的物件（2026-10-14 導覽列實測）。
**標題旁的說明一律走 `common.with_info()`／`InlineInfo`**（ⓘ 是標題 rich text 的一部分，
黏在最後一個字後面），**不要再「標題 QLabel ＋ 並排一顆 InfoDot」**：可換行標籤的寬度是
Qt 估的，放得下也會提早換行、ⓘ 浮在旁邊（2026-10-15 使用者回報，`uitest_readability`
第 6 項守著）。`InfoDot` 只給勾選框這類不是文字的東西。左側導覽列一律用
`common.NavRail`／`RailRow`（URD 與 AI Analysis 共用）。
AI Analysis 的**補齊清單與匯出的追問表是同一份資料**（`core/checklist.build()`），
不要在畫面或匯出端各自組題目 —— Q-ID 會對不上，而那不會拋錯。
**設了 background 的樣式表不准裸寫**：裸宣告與 `* { }` 會往下傳到每一個子孫的提示框，
透明的提示框畫出來是黑的（2026-10-15，214 個全中）。裸宣告走 `T.with_tip()`，`* { }` 接
`T.tooltip_qss()`；selfcheck 契約與 `uitest_readability` 第 7 項（量底色）守著。
**有 tooltip 的元件，樣式表一律帶選擇器**：Qt 會把持有者自己的樣式表套到提示框上
（widget 層級永遠贏過全域 QSS），不帶選擇器的 `color:` 會跑進提示框
（2026-10-15 實測 27 處深底深字，`uitest_readability` 第 7 項守著）。
**容器的樣式表一律帶選擇器**（`* { }` 或 `QWidget#X { }`）：不帶選擇器的
「透明」會蓋掉裡面每一顆按鈕的底色（全域 QSS 再具體也蓋不回來），而裸宣告
後面一接規則，整張樣式表會被 Qt 靜默丟掉。`uitest_editing.test_primary_visible`
取樣畫出來的顏色。

還有一條專屬於介面文字：**要翻譯的字串直接寫在 `tr("...")` 裡。**
寫成 `tr(變數)` 的話 `tools/i18n_scan.py` 靜態掃不到，那一句會漏翻而且
沒有人會發現。唯一的例外是存在資料結構裡的字串（`STEPS`、`SectionSpec.
subtitle`、`FieldSpec.hint`、`QUALITY_SUBSCORES`、`SUBSCORE_HELP`）——
它們由 `i18n_scan.data_keys()` 那張表負責，**新增這類來源時要同時加進那張表**。

這幾支工具防的都是**不會拋錯**的失敗：圖與文字不同步、個資沒遮乾淨、
文字被壓扁、文件被當成需求、本地算的分數被 AI 的值悄悄取代、
設計 token 寫著行高 1.65 但畫出來是 1.15、
專案檔沒存到附件的原文所以重開之後引文查不回去。
程式一切正常、畫面看起來也正常，
所以只能靠工具攔。**它們不是可選的。**

**每加一項功能，同時在 `tools/selfcheck.py` 加一條標記。這一步不是可選的。**
**而每寫一條新的驗收檢查，一定要做負向控制**：把被檢查的東西改回壞掉的
樣子（monkeypatch 即可，不要落檔），確認它真的會叫。這類 bug 都不拋錯，
所以一支寫錯的驗收工具會「永遠通過」—— 那比沒有工具更危險。
標記要挑「這項功能存在就一定會有」的字串（函式名、關鍵常數），
不要挑檔案裡到處都是的通用字，也不要挑會被改寫的註解或訊息文字。

### 3a. 全綠不等於沒問題 —— 這套測試涵蓋不到什麼

**2026-09-15 的實例：`testrun.py` 14/14 全綠的同一天，整個 Transcript
分頁只顯示得出第一份逐字稿**（第二輪以後、參考附件、回填的追問表全部看
不到）。每一支 uitest 的設計是「每一支守一類**已知**的失敗」，所以它們天生
涵蓋不到「一個還沒有人想過的組合會不會壞」。

所以動完之後，除了跑套件，還要照這張矩陣用 mock 實走一遍。跑一次約兩分鐘，
而它抓到的正是套件抓不到的那一類：

| 情境 | 輸入 | 應該看到 |
|---|---|---|
| 中文單輪 | `sample_transcript.txt` | 基準：各章節 filled 正常 |
| 英文多輪 | `round_test_en_r1..r3` ＋ Output Language = English | 三份來源、輪次 1/2/3、行號 T2-/T3- 查得回原文 |
| 只有附件 | `sample_sop.md` | **降級**：0/6 Sections Filled ＋ N 待訪談確認 |
| 逐字稿＋附件 | 上面兩個一起 | 只有文件佐證的欄位標「未經訪談確認」 |
| 追問表回填 | 匯出追問表 → 填答案 → 丟回 Upload | 來源多一個 Q1（顯示為「追問表」），closure 算得出幾題回了 |

每一個情境都要確認：四個分頁都打得開、七個章節都切得過去、六種匯出都產得
出非空的檔案。

### 3b. 這台機器**測不到**什麼（要帶去公司的）

開發機連不到 t-Genie，所以下面每一項在這裡都只能說「已實作，未驗證」。
**不要因為 mock 全綠就宣稱它們沒問題**，可勾選的完整版在
[`docs/公司環境驗收清單.md`](docs/公司環境驗收清單.md)：

| 測不到的 | 為什麼 mock 代替不了 |
|---|---|
| t-Genie driver（送出／完成判定／SSO） | 只有真的瀏覽器自動化跑得到 |
| `--cleanup` 的刪除路徑 | 座標偏移量只有現場量得到 |
| **模型遵不遵守提示詞** | mock 回的是罐頭資料，它「永遠聽話」。`_strip_doc_wants`、流程圖六條規則、引文逐字精確度，全部只能看真實 response |
| **英文 URD 的內容品質** | mock 的內容固定是中文，跟輸入語言無關。`output_lang` 只換得了版面標籤 |
| 提示詞 zh／en 對照實驗 | 需要同一份輸入、真實模型跑兩次 |
| 真實長度逐字稿的版面 | 目前所有版面數字都是拿 mock 的 6 條需求量的，真實 URD 可能 20 條 |
| Windows 打包 | 必須在沒裝 Python 的機器上測（beta 唯一阻塞項）|

## 4. 驗收綠了就 commit 並 push —— **沒推上 GitHub 等於沒做**

一輪工作的結尾不是「程式改完了」，是 **`git push` 成功了**。

```bash
python -m compileall -q core ai ui export tools main.py
python tools/selfcheck.py            # rc=0 才往下；它也會重建 tools/manifest.json
git add <動到的檔案> tools/manifest.json   # 不要 git add -A，會掃進逐字稿與 runs
git commit                            # 訊息寫「為什麼」，不是「改了哪幾行」
git push origin main                  # ← 這一步才算交付
```

**理由是使用者只從 GitHub 看最新的東西。** 他不會來翻開發機的工作目錄，
所以留在本機的 commit 對他而言不存在；他會拿著舊版去公司跑，然後回報一個
已經被改掉的行為 —— 這個專案為此白跑過兩趟，`core/version.py` 的版本戳記
就是那兩趟的產物。**未推送的修改比沒有修改更糟**，因為兩邊都以為它在。

配套的兩件事：

- **要請使用者拉新版之前，先把 `core/version.py` 的 `BUILD` 往上加一號**，
  `BUILD_NOTE` 寫一句這一批修了什麼。那一行會印在每一份診斷輸出的第一行，
  是唯一能確認「兩邊在討論同一版程式」的東西。
- **push 完把 commit 的短碼告訴使用者**，他才對得起來自己拉到的是不是這一版。
- **公司那台不能 `git pull`，只能一個檔案一個檔案手動貼**（2026-10-16 使用者確認）。
  所以 `selfcheck` 一開頭就要**直接列出哪幾個檔案沒貼到或還是舊版**，不能讓使用者
  從契約訊息的行號反推。做法是 `tools/manifest.json`：每個隨程式散佈的檔案一個指紋
  （拿掉所有空白後比對：換行、BOM、縮排都不算 —— 編輯器重排縮排曾造成誤報），由 `tools/manifest.py` 產生。
  - 開發機跑 `selfcheck` 會**自動重建**它 —— **每次 commit 都要把它一起加進去**，
    而且要在改完 `core/version.py` 的 `BUILD` **之後**才跑 selfcheck。
    漏加的話下一次 selfcheck 會在開發機上叫（「上一個 commit 的 manifest 對不上」），
    推上去則會讓公司那台把**已經貼對的**檔案誤報成舊的。
  - 新增一類隨程式散佈的檔案（新資料夾、新副檔名）時，要加進 `manifest.INCLUDE`。
  - 請使用者更新時，告訴他「這一版動到哪些檔案」之外，也提醒**一定要連
    `tools/manifest.json`、`tools/manifest.py`、`tools/selfcheck.py`、`core/version.py`
    一起貼**；貼完跑 selfcheck，照它列出的清單補貼到全過為止。

不確定該不該推的時候就推：這個 repo 的預設分支是 `main`，
歷史是線性的，推錯一版的代價遠小於讓使用者帶著舊版進公司。

## 5. 輸入邊界：一份 URD = 一次執行 = 一組自足的證據集

新增輸入或功能之前先看這條（完整判準在 `AI_CONTEXT_URD_Studio.md` §11）：

> 所有輸入在該次執行內被完整讀入並落盤，
> **不跨執行保留、不建索引、不檢索**。

讓工具變成系統的不是入口數量，是**跨次執行的狀態累積**。
所以「音檔匯入」「參考附件」⭕（單次讀入），
「文件庫」「RAG 檢索」「跨 URD 比對」❌（那是 3.0 之後的事）。
`config/glossary.json` 是唯一例外，因為它是決定性的查表、不參與生成。

另外兩條同樣不可繞過：
**即時錄音已決定不做**（§11.4）；
**附件只能當 evidence 來源，不能當 prompt context** —— 後者無法本地驗證，
等於在追溯鏈上開洞（§11.5）。而**沒有訪談時產出必須降級**為
「URD 草稿 ＋ 訪談大綱」，不可以讓畫面看起來和有訪談時一樣（§11.6）。

**第二輪訪談（Round 2，2026-09-09 落地）不是這條鐵則的例外，因為它沒有
跨執行累積任何東西。** 做法是「用更大的證據集**重跑一次**」：R1 逐字稿
＋ R2 逐字稿 ＋ 回填的追問表 ＋ 附件，全部在同一次執行內重讀、重編行號、
重驗一次，產出一份**新的** URD。素材是使用者自己重新給的（或從舊
`.urdproj` 裡帶回來的），工具沒有偷偷留著任何索引。

**絕對不要改成「在既有 URD 上增量疊加」。** 引文驗證是拿引文去比對
「該次執行固定的那份正典文字」，一旦允許疊加，舊引文還對不對得回去
就沒有人保證得了 —— 而缺口分析與完整度都是建在這些引文上的（§11.1）。
同理，**上一輪的 URD 絕對不可以當成輸入餵給 AI**：那樣 R1 的 `inferred`
欄位會被 R2 當成事實吃進去、標成 `extracted`，鐵則 5 當場被打穿而且
沒有人看得出來。它只能當**本地比對的基準**（`{Q-ID: field_key}` 對照、
closure 計數），一個字都不進提示詞。

回填的追問表（`core/qa.py`，`SRC_KIND_QA`）**算訪談級佐證**：§11.5 的分界
不是「有沒有錄音」，是認知範疇 —— 文件說「現在長什麼樣」，人說「想要
改成什麼」。但它在畫面與匯出上必須顯示成「追問表」而不是「訪談逐字稿」
（`Source.kind_label`），讀的人有權知道這句話是寫的還是說的。

**Solution Preview（P7，2026-09-21）是這條鐵則的延伸，不是例外。**
它推測「這個需求會進入哪一種 solution、大概怎麼做」，讀的人是送件前的
使用者自己。它沒有跨執行累積任何東西，但它有一條自己的規則：
**它的產出完全沒有佐證，所以絕對不進 `URDDocument`** —— 存在
`Project.solution`，畫面在 AI Analysis 的最後一段（「可能作法」，每次都跑、
不給使用者勾），匯出只進 Markdown 的
PRD 交接註記（HTML 註解），文件本體一個字都不印。混進 URD 欄位的話，
一段 AI 推測會掛著 `Extracted` 的綠標出現在一份宣稱可追溯的文件裡，
而畫面看起來一切正常。`selfcheck` 的 AST 契約「落地方式不得流進 URD」
守著依賴方向。同理，它的自由文字裡**不准出現行號**（提示詞禁止 ＋
`core/solution.strip_refs()` 本地再清一次），而公司環境限制**只能從
`config/env_constraints.json` 一字不差地引用**，AI 自己編的整條丟棄。
**分類走「數位方案分流」**（2026-10-14）：AI 只回答四個是非題（正式系統？AI 自助？
既有工具？值得客製？），**路線由 `core/solution.decide()` 在本地照順序決定**，
第一個「是」就是答案、四題都否回到需求釐清；說「有工具」卻點不出
`config/solution_scheme.json` 清單裡的哪一個，本地改判為否。

**Intake Form 有兩條路，不要混在一起：**

1. **手填**（`core/intake.py` / `ui/w_intake.py`，2026-09-04）：War Room Team
   還沒訪談就要送單。獨立副檔名 `.intakeform`、不共用 `URDDocument`，
   跟 URD 之間只有 `build_urd_seed()` 一條**單向**橋樑（複用附件的
   `Source(kind=document)` 機制轉成「未經訪談確認」的背景資料，**不自動
   長成需求**）。**入口目前收起來**（`w_upload.SHOW_INTAKE_ENTRY = False`，
   2026-09-18 使用者確認維持），既有檔案仍然開得起來。
2. **逐字稿一併產出**（P6，2026-09-18）：Upload 頁勾「同時產出 Intake Form」
   之後多跑一步，產出存在 `.urdproj` 裡（`Project.intake`），
   畫面在 `ui/tab_intake.py`。**這是現在的主要路徑。**

第 2 條推翻了 2026-09-04「決定不做」的結論，但**推翻的是路徑不是判斷**：
當時卡在「`scope` 沒有對應的 URD 欄位」，而那條路是從 URD 本地投影；
從逐字稿直接產就沒有這個問題（訪談一定會講範圍）。所以仍然
**不要把「從 URD 本地投影」那條加回來** —— 兩個來源會讓同一份 Intake Form
有兩種內容，而使用者無從判斷該信哪一份。

版面照公司範本排成卡片（上：Background＋Request／Scope；下：Pain-point／Benefit／
System wish date），Request 是獨立欄位（2026-10-13）。

第 2 條的三條規則：**沒勾就完全不存在**（分頁、步驟列、匯出選項都不出現，
不是灰掉）；**`wish_priority` 與 `approving_manager` 由 AI 一律留空**，
提示詞禁止之外還要本地強制清空（提示詞不是保證）；**`scope` / `pain_points`
只收詞彙表裡的選項**，認不得的歸 Others 而不是丟掉。

---

> **權威來源就是 repo 內的這份與 `AI_CONTEXT_URD_Studio.md`**，直接改、
> 跟著程式一起 commit。repo 外層的 `CLAUDE.md` 與 `tools/sync_context.py`
> 已於 2026-10-28 收掉（理由見 AI_CONTEXT §0.2），不要再加回來。
> 開發機專屬的資訊（venv、`gh` 的路徑）在 `CLAUDE.local.md`，不進版控；
> Windows 的 patch 陷阱在 AI_CONTEXT §0.2。
