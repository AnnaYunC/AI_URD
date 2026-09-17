
# AI Context — URD Studio
 
> **給接手的 AI 代理或工程師**。先讀完本文件再動程式。
> 承接前代 `hr_dx_tool.py`（訪談擷取工具）的角色，但**不是**它的延續：URD 框架改為
> 對齊公司通用 template，並把 AI 放在核心而非附屬。
> 行號會位移，一律以「檔名 / 類別 / 函式名稱」為準。
 
---
 
## 0. 一段話總覽
 
**PyQt5 桌面應用**，多檔專案。流程：**Upload（填單 + 上傳逐字稿）→ Processing（AI pipeline，
8 步）→ Workbench（AI Analysis / URD / Transcript / Export 四分頁）**。
逐字稿經本地前處理（行號 `L0001`、PII 遮罩、切 chunk）後送公司 Web AI（t-Genie，用它網頁上的預設模型，
無 API，走 Playwright 瀏覽器自動化），產出的每個欄位都帶 **source / confidence /
evidence / status** 四個追溯屬性。完整度統計與引文驗證都由**本地決定性計算**，
只有質性評分交給 AI。
 
---
 
## 0.1 現在走到哪裡（2026-09-02 交接快照）

**接手第一件事：跑一次驗收,確認你拿到的是綠的。**

```bash
cd urd_studio
python -m compileall -q core ai ui export tools main.py
python tools/selfcheck.py            # 應該是 530 / 531（唯一的 NG 是「文件同步」契約，
                                      # 因為外層 CLAUDE.md 已不追蹤，見 §0.2 開頭）
python tools/uitest_sources.py       # 應該印「證據集自足性全部通過」
python tools/uitest_attachment.py    # 應該印「參考附件全部通過」
python tools/uitest_analysis.py      # 應該印「AI Analysis 全部通過」
python tools/uitest_flow.py          # 應該印「流程圖全部通過」
python tools/uitest_scale.py         # 不要加 QT_QPA_PLATFORM=offscreen
python tools/uitest_readability.py   # 同上，而且它刻意開 1920 寬的視窗
python tools/uitest_priority.py      # 同上，量的是表格儲存格裡的下拉
```

**要進公司驗收的話，帶著 `docs/公司環境驗收清單.md` 去。**
那份是可勾選的清單：每一項寫了為什麼要驗、通過長什麼樣、NG 時先修哪裡，
最後有一張記錄表可以直接填完貼回來。

```bash
# 下面這些只有在公司環境跑得動
python main.py --provider tgenie --selftest
```

### 這個工具現在能做什麼

| 輸入 | 產出 | 完整度顯示 |
|---|---|---|
| 訪談逐字稿 | **URD**，每個欄位可追溯到行號 | 現況（例：5/6 Sections Filled） |
| 逐字稿 ＋ 參考資料 | **URD**，文件佐證的欄位標「未經訪談確認」 | 那些欄位不計入 filled |
| **只有參考資料** | **URD 草稿 ＋ 訪談大綱** | **0/6 Sections Filled ＋ N 待訪談確認** |
| **War Room Team 只填 Intake Form**（無逐字稿） | Intake Form 匯出（Markdown）；可另外一鍵轉成 URD 草稿 | 轉成 URD 草稿後併入「只有參考資料」那一列的規則 |
| **多份逐字稿（第二輪訪談）** | **URD**，每一則佐證看得出是第幾輪、哪一份講的 | 照常。輪次只是標籤，不影響任何判定 |
| **回填的追問表**（可搭配逐字稿，也可以單獨） | **URD**，答案算訪談級佐證，來源標「追問表」 | 照常，不降級 |

流程圖（as-is / to-be）在 URD 分頁直接畫出來，`Edit` 開圖形編輯器，
四種匯出都內嵌圖片。

### 2026-09-17（第四批）：三個小問題，兩個是「英文才看得到」

| 回報 | 根因 |
|---|---|
| **Version: 0.1 是什麼意思？它應該不會變吧** | 會問就代表它沒有意義。`Meta.version` 全程**只有被讀、從來沒有被寫過** —— 每一份 URD 都印 0.1，連第二輪重跑的也是。那比不顯示更糟：讀的人以為那是版本資訊，而它是個常數 |
| **四個評分子項右邊比左邊窄** | `MiniBar` 的說明標籤沒開 `wordWrap`。不換行的 QLabel 最小寬度就是整串文字，最長的那句會把**它那一欄**撐寬，另一欄跟著被壓縮。中文四句都短所以看不出來；英文的 coverage 那句要 468px，於是左欄 468、右欄只剩 388 |
| **英文檢查是不是沒測到 Export？** | 有掃 Export，但 `isVisibleTo()` 會**跳過預設隱藏的元件**。於是「查看不是目標語言的段落」這顆按鈕（英文 350px，左欄只有 272px）從來沒被量到 —— 而它是前一批自己新加的 |

**Version 改成跟著訪談輪次**（第二輪＝0.2），由 engine 在建立 `sources` 之後
本地算（鐵則 6）。**永遠留在 0.x** —— 定案與 1.0 是人決定的事，不是工具。
`Meta.status` 維持常數 `Draft`：它與 version 不同，對讀者是有意義的
（「這不是定稿」），留著不是因為有人會改它。

**兩個稽核盲點一起補掉：**

1. **等權 grid 的對稱性。** 上面那個「放不放得下」的稽核**抓不到**這一類：
   被撐寬的標籤自己拿到了它要的寬度（`need == width`），受害的是隔壁那一欄。
   所以另外量對稱性（`_audit_score_grid`）。
2. **預設隱藏的元件。** 改成用**真的程式路徑**叫出來 —— 把文件的
   `output_lang` 設成 en（內容是中文），`refresh_offlang()` 自然就會找到
   一堆段落並把警語與按鈕填好。跟 `audit_tabrow()` 直接呼叫 `set_compact()`
   同一個道理：**不演練的程式碼等於沒驗過**。

兩條都做過負向控制（關掉 wordWrap 會叫出 468/388；把按鈕文字改回長版會叫出 6 處）。

### 2026-09-17（第三批）：AI Analysis 不照輸出語言寫，以及行號欄從來不是等寬字

#### 一、P4 的語言規則含糊，模型照字面理解了

公司實測一份 `output_lang=en` 的 URD：主文全是英文，**Quality Score 的總結
與 SUGGESTIONS 整段是中文**，`off_language()` 抓出 15 段。

根因不是模型不聽話，是**提示詞寫錯了**。`p4_review.md` 原本寫的是：

> URD 的**敘述內文**一律使用「{output_lang}」撰寫。

而 P4 產出的東西**不是 URD 的內文** —— 是 `summary`、`suggestions`、
`strategy`、以及 Appendix 三欄，那是「對那份 URD 的評語與追問」。
模型的理解完全合理。其他六份提示詞沒事，因為它們產的真的是 URD 內文。

改法是**逐項點名**它自己的每一個輸出鍵，並說明術語與人名維持原樣。

> **教訓**：提示詞裡的「URD 的敘述內文」這種說法，只在產 URD 內文的那幾步
> 成立。新增產出別種東西的步驟時，語言規則要照著那一步的實際輸出重寫。

順帶修正 Export 那個警示對話框給的建議 —— 它原本說「在工作台直接改掉，
或用翻譯功能」，**兩條在這個情境下都是錯的**：`analysis.*` 在畫面上是唯讀的，
而翻譯功能翻的是「這份文件還沒有的那個語言」（canonical 已經是英文，
按下去只會得到中文版）。現在分成兩類講：URD 欄位改得動，AI Analysis 只能重跑。

#### 二、逐字稿的行號欄從來沒有真的是等寬字

使用者回報行號在畫面上斷成 `T1-` / `0001`。追下去發現的是一個**一直都在、
只是這次才被撐出來**的 bug：

```python
'<td style="... font-family:%s ...">' % T.FONT_MONO
# FONT_MONO = '"Cascadia Mono", "Consolas", …'   ← 字串裡有雙引號
```

那個字串塞進**雙引號界定的 HTML 屬性**，屬性當場提早結束，Qt 把整條宣告
丟掉 —— 不報錯，字型悄悄變回預設的 14px 比例字型。`T1-0001` 因此從 42px
變成 54px；以前欄寬 58px 剛好還撐得住，加上時間碼之後就撐不住，
Qt 在**連字號**處斷行。

兩件事一起修：

* `theme.FONT_MONO_HTML`：同一份字型清單，但用單引號（在雙引號屬性裡合法）。
* 字型寫在 `<span>` 上而不是 `<td>` 上 —— dump 產生的 HTML 確認 Qt 會把
  `<td>` 的 `font-family` / `font-size` / `white-space` 全部丟掉，
  只留下 padding。
* 欄寬 58 → 68（`T1-0001` 42px 與 `00:00:19` 48px 各自要放得下）。

> **通則**：任何要塞進 HTML `style="…"` 的 design token，都要先確認它自己
> 沒有雙引號。QSS 沒有這個問題，所以同一個常數在 `setStyleSheet()` 那五處
> 一直都是對的 —— 這也是為什麼它潛伏了這麼久。

### 2026-09-17：拿掉 Location，並把英文版面修到零裁切

**Location 整個拿掉。** 它不在官方 template 的 Basic Information 裡，
而「哪個部門開的需求」（Department）才是 IT 分派的鍵。

> **刪 dataclass 欄位會讓既有的 `.urdproj` 全部打不開。**
> `Meta(**d)` 對不認得的 key 會丟 `TypeError: unexpected keyword argument`，
> 而舊檔裡就有 `location`。改動當下就踩到了。解法是新增 `Meta.from_dict()`
> 只收認得的 key —— 載入端本來就該寬容，欄位會來會去是常態。
> **日後再刪任何 Meta 欄位都不必再處理一次。**

#### 英文比中文長，而那會讓東西被裁掉

使用者要求「當個龜毛的使用者調整 UI/UX，英文字比中文長一些」。
量下來（1920 / 1440 / 1280 三種視窗 × 中英文）有四處真的放不下：

| 哪裡 | 症狀 | 修法 |
|---|---|---|
| **Export 的三個選項** | `QCheckBox` **既不換行也不截斷，放不下就是直接切掉**。英文的「Include PRD handoff notes（…）」需要 725px，左欄只有 272px —— **整段說明消失**，使用者根本不知道那個選項在做什麼 | 改用這一頁 FORMAT 清單早就在用的排法：勾選框帶短名稱，說明另起一個會換行的 QLabel |
| **章節副標**（Appendix 那句） | 不換行的 QLabel 最小寬度就是整串文字（584px 擠在 481px 裡），會被裁或逼出水平捲軸，破壞 §6.9 的「換章節不位移」 | `setWordWrap(True)` |
| **Upload 的 TRANSCRIPT 標題** | 英文譯文 427px，那一列只有 392px | 縮短英文譯文（353px）|
| **Export 預覽的「正在預覽：X」** | 1280 時整串 634px、只有 528px，會把同列兩顆按鈕推出畫面 | 改用 `ElidedLabel`，**會變動的那一半放在前面**，截掉的是尾端的靜態說明，全文在 tooltip |

**防線**：`tools/uitest_scale.audit_english_fits()` —— **兩種語言 × 三個視窗
尺寸**掃過每一個 QLabel / QPushButton / QCheckBox。判準用 Qt 自己的
`sizeHint()`，不要自己算 padding（第一版自己估，把 Ghost 按鈕誤判成放不下）。
負向控制：把說明塞回 QCheckBox 的文字裡，它會叫出 18 處。

**順帶又踩到同一個坑**：`uitest_scale.main()` 到那一步還沒設字型與全域 QSS，
所以新檢查第一次跑量到的是「Qt 預設外觀」，連清單的「•」都被判成放不下
（330 個假警報）。**驗收工具一定要跟 `main.py` 一樣打扮** —— 這已經是這一天
第二次（`uitest_editing` 是第一次），所以寫進 `CLAUDE.md` 的第三條地雷。

### 2026-09-17：對齊公司官方 URD template

使用者提供了官方 template 的原文，存成 `docs/公司URD_Template.md`（權威來源，
不要改它的內容）。**在那份檔案出現之前，`SECTIONS` 宣稱「對齊公司 template」
而沒有任何東西可以核對** —— 於是 `User Roles` 的 `Headcount` / `Sites` 在
工具裡活了很久，沒有人回答得出「這是 template 要求的，還是我們自己加的」。

| 項目 | 改成 | 為什麼 |
|---|---|---|
| **User Roles 欄位** | `User Role` ／ `Group` ／ `Permission Levels` ／ `Notes`（四欄）| `Headcount` / `Sites` 不在 template 裡、**沒有任何程式讀它們**、提示詞自己就寫著「沒講就留空不要估算」，而且實測它們即使全空仍佔掉表格 30% 的橫向寬度。`Field.is_empty()` 對 table 只看有沒有列，所以那兩欄空著不影響任何品質訊號 —— 空得無聲無息 |
| **一種角色可以多 group** | 提示詞要求多值回**陣列**，不要自己串標點 | 分隔符由 `schema._punct()` 依文件語言決定（英文 `; `、中文 `、`）。模型自己串的話，英文文件裡就會出現頓號 |
| **Basic Information** | 補上 `Meta.department` | template 要 Requestor Name / **Department** / Date。送件給 IT 時「哪個部門開的需求」是分派的鍵，廠區代替不了。**`location` 保留** —— 權限與範圍常照廠區切，拿掉等於掉內容 |
| **Expected completion date** | 表頭改 `Expected (Date & Reason)`，提示詞要求日期後面接理由，欄寬 78 → 150px | template 的範例是 `2025/12/E，The new regulation takes effect.`。少了理由，IT 分不出這個時程是法規硬性要求還是隨口說的。**資料型別不動**（仍是單一字串，與 template 的單一格一致），所以就地編輯與 Requirement Detail 都不用改 |

**舊專案檔有做遷移。** `schema._migrate_roles()` 把五欄對位搬成四欄，
並且**把 Headcount 與 Sites 併進 `Notes` 而不是丟掉** —— 那是使用者真的填過
的內容。不做遷移的話 `coerce_value()` 會把多出來的格併進最後一欄，於是
Permission 跟 Sites 一起擠進 `Notes`、Headcount 落到 `Permission Levels`：
整列錯位而且不拋錯。`tools/uitest_shapes.test_roles_migration` 守這件事，
含負向控制。

**還沒對齊的差異**（都是我們刻意多做的，理由記在 `docs/公司URD_Template.md`
第二節）：流程圖、Gap Summary、In/Out of Scope、Requirement Detail 的七個
子欄位、整個 Appendix、以及四個追溯屬性。

### 2026-09-17：Teams 匯出的 Word 逐字稿 —— 佐證的發言者其實一直是 AI 說的

使用者看了 Transcript 分頁，問「時間碼存成這樣是設計期待的結果嗎」。
不是。而追下去發現的比時間碼嚴重得多。

**Teams 的 Word 逐字稿是「cue 區塊」格式，三行一組：**

```
00:13:48.382 --> 00:13:51.822
Elaine Chen 陳怡芳
Okay, since it sounds that we have the conclusion...
```

這個形狀以前壞成三件事，**一件都不拋錯**：

1. 整行時間碼被 `_TS_PREFIX_RE` 剝掉開頭（它只認得「行首帶時間戳」的格式），
   留下 `.382 --> 00:13:51.822` **當成一行內容** —— 那就是使用者看到的畫面。
2. 發言者自己佔一行、後面**沒有冒號**，所以 `_SPEAKER_RE` 完全配不到。
   `doc.speakers` 是空的，每一行的 speaker 都是空字串。
3. 於是 `core/evidence.py` 的 `if line and line.speaker:` **永遠不成立**，
   AI 自己填的 speaker 就原樣留下來了 —— §4.2 承諾的「speaker 一律以逐字稿
   為準，不採信 AI」在這個格式底下整條失效。

**第 3 點是真正的傷害。** 那份英文 URD 裡每一則佐證的發言者
（`Ethan Chen 陳子立`、`Steve Hsu`）**全部是 AI 宣稱的，沒有經過任何驗證**。
這次它猜對了（名字就在上一行，模型抄得到），所以看起來完全正常 ——
而 §4.3 記著 AI 會把 `speaker` 填成 `"missing"` 這種字串。§11.4 早就寫過
這件事會怎麼死（「追溯鏈當場少一半，而且不會報錯」），只是當時假設的是
麥克風沒有講者分離，沒想到是我們自己沒認得 Teams 的 Word 格式。
§0.1 那句「Teams 逐字稿的解析只在合成樣本上驗過」講的是 **`.vtt`**；
使用者匯出的是 **`.docx`**，形狀完全不同，而那個形狀從來沒被處理過。

**順帶排除一個嫌疑**：個資遮罩是無辜的。實測時間碼、`61.3` 這種職等、
分機號都原樣通過 —— `.382` 是我們的正規表示式剝掉的，不是遮罩吃掉的。

#### 時間要不要留？要，但不能留成「內容行」

`Line.ts` 這個欄位**本來就存在**，`_parse_vtt` 也一直在用它。所以修法是讓
`_parse_plain` 也認得 cue 區塊，而不是新增結構。實測一份 200 個 cue 的稿：

| | 修好前 | 修好後 |
|---|---|---|
| 行數 | 600 | **200** |
| 發言者 | **0** | 3 |
| chunk 數（＝ P1 的 AI 呼叫數） | 6 | **5**（少 17%）|

**「不吃掉內容」是這個改動最關鍵的約束。** 只有在「時間碼的下一行看起來
是名字，**而且這個 cue 後面還有別的內容**」時才把它當發言者 —— 少了後面
那個條件，一個沒有發言者行的 cue 會被吃掉它唯一的那句話（降級可以，
掉內容不行）。判斷名字用「≤ 28 字且不以句末標點結尾」：`Play.` 是內容，
`Ethan Chen 陳子立` 是發言者。

**時間碼現在顯示在 Transcript 分頁**，放在行號底下的第二行（那一欄本來就
只放一個 `T1-0030`，所以零橫向成本），同一個 cue 的續行不重複印。
`Line.ts` 在這之前**存了但沒有任何地方顯示** —— 存了不給人看等於沒有保留，
那正是「寧可少做一個功能，也不要多做一個沒接線的功能」要避免的東西。

**行號會重新編號**，所以這之前存的 `.urdproj` 裡的 `T1-00xx` 會指到不同的
內容。2026-09-17 使用者確認可以接受（那些都是測試用的專案），所以沒有寫
遷移。日後若有正式專案檔要保，這一點要先想清楚。

### 2026-09-17（審視英文版真實輸出）：五個破口，四個落在同一條旁路上

拿一份英文逐字稿（Emma 那 25 項的 test case）跑出來的 URD 逐項審視。
結構與追溯都對 —— 六個 Section 齊備、推導內容都標 Inferred、優先級是
`Must Have`、期望完成日全空、對不回原文的引文已被排除在佐證之外。
**破口全部集中在「語言一致性」與「source 誠實性」，而且有一個共同形狀：**

> **偵測器早就寫好了，只是沒接到這條路徑上。**

| 破口 | 根因 | 嚴重度 |
|---|---|---|
| **Appendix 三欄（Open Questions／Assumptions／Glossary）整段是中文，而文件語言是 English** | 七份提示詞都寫著「內文一律使用 {output_lang}」，模型沒遵守。而 `core/translate.py` 的 `_CJK_RE` 殘留檢查**只接在翻譯路徑上，產生路徑完全沒有** —— 一份混語言的文件就這樣通過，畫面、統計、頁尾全部正常 | 🔴 §11.1「變弱而畫面照舊」 |
| **Open Questions 永遠標 `Extracted`，而且永遠沒有佐證** | `_apply_review()` 寫這三欄的那一段是**一條沒有守門的旁路**：source 寫死成 `extracted`，而 `p4_review.md` 的契約裡這三個 key 回的是純陣列 —— 沒有 source、沒有 evidence，**結構上不可能有任何通過驗證的佐證**。`_demote_unbacked()`（Emma #17 的解法）從來沒被套到這三欄上 | 🔴 鐵則 5 被打穿 |
| 同一段也跳過 `coerce_value()` | `f.value = val` 直接落檔。`glossary` 是 table 欄位，模型回錯形狀就繞過 `_table_row()` 進文件 —— 2026-09-14「User Roles 整節打不開」同一個坑 | 🟡 |
| **NFR 的三句英文之間印著全角頓號** | `_cell_text()` 用 `"、".join()` 攤平，不分語言。**那個中文標點是我們自己加的** —— 跟 Emma EN-06／EN-07 完全同一類（不是模型翻譯失敗，是我們把中文寫死在輸出路徑上）| 🟡 |
| **匯出從來沒說 `T1` 是哪一份檔案** | meta 表只有一列 `Source Transcript`，值是 `m.transcript_file`（單一字串）。單一來源剛好夠用，**第二輪（T2）或帶參考資料（D1）時就完全對不回去** —— 而一個解析不了的行號前綴等於沒有出處（§11.1）。`id → 檔名` 的對照表只存在於追問表 | 🟡 |
| `⚠ ... cited 1 passages` 單複數 | 而這句話會出現在寄給 ESMC 的文件裡 | 🟢 |

**修法**

* `core/translate.off_language(doc)`：`output_lang` 是拉丁語系時回報哪幾段其實
  還是中文。**刻意複用 `iter_paths()`** —— 它已經是「哪些文字屬於這份文件的
  內容」的唯一入口，而且它**排除 `Evidence.quote`**（引文必須維持受訪者原話，
  中文引文出現在英文 URD 裡是正確的，不是違規）。另外寫一套列舉遲早會把引文
  也抓進來。
* **門檻是比例（`OFF_LANG_RATIO` = 0.3）不是「有沒有中文」。** 翻譯視圖可以
  用後者（譯文本來就該全譯完），產生路徑不行：一份英文 URD 裡合理會夾著中文
  人名與廠區代號，逐個抓只會製造假警報，而假警報會讓人學會忽略這個訊號。
  整段中文約九成、夾一個名字約 1–2%。
* Appendix 三欄改走跟其他欄位一樣的路徑（`coerce_value` ＋ 形狀 warn），
  三欄一律 `inferred` —— 那是它誠實的標籤，而且語意上也對（Open Questions
  本來就是「訪談還沒解決的事」，標 Extracted 方向剛好相反）。
* `schema._punct(lang)`：攤平用的標點跟著文件語言。`text` 欄位收到陣列改用
  **換行**串接 —— 語言中立，而且那就是那些內容原本的結構（三句 NFR 敘述）。
* `render.source_rows(doc)`：meta 表改成**每一份來源各一列，列名就是行號的
  前綴**，四種格式共用同一個函式。舊 `.urdproj`（沒有 `sources`）退回原本
  那一列，行為不變。

**使用者看得到的那一側**：Export 頁在有語言不符時顯示一行琥珀色警語加一顆
「查看不是目標語言的段落」，照 §4.2a 已經驗證過的模式（不要只放 tooltip）。
判定看的是 **canonical 而不是目前選的語言視圖** —— 問題出在產生的那一刻，
拿視圖去檢查等於永遠檢查不到。

**不是工具的問題，記錄備查**：`Tainee` 拼錯、`DATA FIELDS` 填成「61 Trainee」
（那是等級值不是資料欄位）、User Roles 引的佐證其實在講年資提名。最後一項
值得單獨講一次：**引文驗證只驗「這句話在不在那一行」，驗不了「這句話跟這個
欄位有不有關」** —— 這是設計上就承認的邊界，意味著 `Extracted` 只保證
出處真實，不保證出處相關。

### 2026-09-17：英文介面的六項回報

使用者實際切到英文介面走一遍，回報六項。四項是 bug，兩項是提問 ——
而**那兩個提問本身就是 bug**：使用者得開口問，代表畫面沒講清楚。

| 回報 | 一句話根因 |
|---|---|
| 英文介面裡 pipeline／activity／AI Analysis 的 ⓘ／URD Appendix 還是中文 | 那些字串存在**資料結構**裡（`STEPS`、`SectionSpec.subtitle`、`FieldSpec.hint`、`QUALITY_SUBSCORES`、`SUBSCORE_HELP`、面向詞彙表），不是寫在 `tr()` 裡，所以 `i18n_scan` 掃不到它們，一直理直氣壯地印「全部翻好了」 |
| 首頁兩顆按鈕大小不同，英文版特別明顯 | 同一列一顆 `Pill`（padding 4/12、FS_SM）、一顆 `Ghost`（padding 6/10、FS_MD）。中文兩顆都五個字看不太出來，英文長度一拉開就很刺眼 |
| 英文版 Priority 顯示 `MUST HAVE`，一點下去編輯卻變中文，上面又浮一個英文清單 | `_show_editor()` 把 canonical label（「必要」）填進輸入框，而清單是 `_shown()` 出來的英文 —— 同一顆控制項同時講兩種語言 |
| 翻譯到底翻什麼？template？內容？逐字稿？ | 畫面從來沒說。範圍現在寫在 LANGUAGE 卡片上，按下去之前就讀得到 |
| 翻譯後切不回原文 | 切換鍵一直都在（Export 的 LANGUAGE 下拉），但翻完會**自動跳到譯文**，而畫面上沒有任何一句話說那個下拉可以切回來；下拉印的還是 `en（翻譯）` 這種語言代碼 |
| 「重新翻成中文」是什麼意思？ | 那句話只說了動作，沒說時機。真正的時機有兩個：翻完之後又改了 URD，或第一次沒翻完 |

**兩條軸的分界在這一輪講清楚了**，改動時照它判斷：

| 這段文字 | 跟著誰 | 例子 |
|---|---|---|
| 我們寫給操作者看的 | **介面語系**（`tr()`） | 步驟說明、章節副標、欄位說明、ⓘ、面向名稱與說明、按鈕 |
| 會被匯出、會被寄出去的 | **文件語言**（`Meta.output_lang`） | 優先級詞彙、`export/labels.py`、追問表裡的面向名稱 |

所以 `core/aspect.py` 同時有 `label()`（文件語言）與 `hint()`（介面語系）——
**兩者的軸不同，不要合併**；`config/aspect_scheme.json` 的 `label_en` 與
`hint_en` 也是這個道理。

#### 語言清單：三條軸，可用的種類各不相同

改任何跟語言有關的東西之前先看這張表。**「程式認得幾種」與「真的可以用
幾種」是兩回事**，混在一起講就會做出「選單列了四種、選下去一半是中文」
這種畫面（§11.1：變弱而畫面照舊）。

| 軸 | 定義在 | 程式認得 | **真的可用** | 存在哪 |
|---|---|---|---|---|
| **輸入偵測**（逐字稿） | `core/lang.py` | 4：zh-TW / en / ja / de | **4 種全可用**，自動，使用者不必設 | `Meta.source_lang` |
| **輸出語言**（URD 內文） | 同上 | 4（Upload 頁下拉列 4 種） | **只有 zh-TW / en 驗過** | `Meta.output_lang` |
| **介面語系**（UI） | `config/i18n/*.json` | 看檔案 | **2：zh-TW、en**（`available()` 只列真的有翻譯的）| `settings.json` 的 `ui_lang` |

**翻譯視圖不是第四條軸**，它是輸出語言那條軸的第二個實例：同一份 canonical
再生一份譯文（`doc.translations`），目前收斂成中↔英**二選一**，方向由文件
原本的語言決定（`_target_lang()`）。

另外兩件容易誤會的事：

* **提示詞只有一套，中文。** 英文提示詞集已移除 —— 公司實測四次量過
  （中文兩次、英文兩次），組內變異等於組間變異，提示詞語言沒有可測量的
  效果，而它還在吃證據預算。
* **偵測需要字量。** 少於 20 個字元一律回 `DEFAULT`（zh-TW），**不猜**。
  短的日文樣本會被判成 zh-TW，那是刻意的。
* `chunk_chars` 跟著語言走：中日文 3500、英德文 8000。同一份會議轉成拉丁
  字母約是中文的 2.3 倍，沿用 3500 會切太碎、呼叫次數翻倍。

⚠️ **輸入偵測與輸出語言雖然架構上支援 ja / de，但個資遮罩規則只有台灣格式**
（`core/pii.py`、`MASK_RULES`）。海外同仁實際拿去用之前必須先補規則或先擋門
—— 這是合規前置條件，不是「少一個功能」，見 §10 第 2 項。

順帶修掉兩個沒人回報的洞：

* **Processing 頁腳的「開啟執行紀錄」比旁邊的 Cancel 矮 7px** —— 與首頁同一個毛病。
  唯一可以比別人大的是 Primary，那是刻意的層級。
* **`tools/uitest_editing.py` 從來沒有套用全域 QSS 與調色盤**，所以它量到的
  按鈕高度是「Qt 預設外觀」，不是使用者看到的畫面。行為類的檢查不受影響，
  所以一直沒人發現 —— 但只要有一條檢查開始量幾何，它量到的就是一個不存在
  的畫面。現在它跟 `main.py` 一樣打扮。

**防線**（每一條都做過負向控制）：

* `tools/i18n_scan.py` 新增 `data_keys()`：把「存在資料結構裡、顯示時才翻譯」
  的字串一起掃進來，並認得 `ai/engine.py` 的 `ui_text`（那裡的 `tr` 已經是
  `core.transcript`）。**而且它進了 `tools/testrun.py`** —— 少一條翻譯的症狀是
  「英文介面底下那一句變回中文」，不拋錯、離屏截圖也看不出來（那邊沒有字型），
  使用者是唯一會發現的人。
* `tools/uitest_priority.py` 的 `audit_edit_language()`：同一顆控制項不可以
  講兩種語言，而且 `value()` 永遠是 canonical。
* `tools/uitest_editing.py` 的 `test_button_rows_line_up()`：同一列的次要按鈕
  必須等高（Primary 除外）。

### 2026-09-15：Emma 的 25 項、翻譯視圖、檔案位置

這一輪的起點是 Emma 對英文版 URD 的 25 項回報。逐項分類之後，**20 項有對應
的處理，4 項沒有，1 項只做了一半**。下面這張表就是進度，測試時照它核對。

先講最重要的一件事：**「主要是 AI 隨機性」是錯的。** 隨機性只解釋得了 5 項
（#3 #5 #8 #22 #23），其餘 20 項都有具體根因。四次公司實測（中文提示詞兩次、
英文提示詞兩次）量化了隨機性的大小 —— 同一套提示詞自己跑兩次，需求條數就是
6↔5、Sections Filled 也是 6↔5，**組內變異等於組間變異**，所以提示詞語言
沒有可測量的效果，維持中文提示詞。

#### 進度表

| # | 回報 | 處理 | 狀態 |
|---|---|---|---|
| 1 | As-Is 按鈕狀態寫反 | P3b 一致性要求 | 已實作，未驗證 |
| 2 | 核心 Gap 未呈現 | 同上 | 已實作，未驗證 |
| 3 | 漏掉 REQ-02 | 翻譯視圖 | **結構上不可能再發生** |
| **4** | **「未晉升前限制」混入例外審批** | — | **未處理** |
| 5 | 漏掉 REQ-03 | 翻譯視圖 | 結構上不可能再發生 |
| 6 | Data Fields 未保留 | 翻譯視圖 ＋ labels | 結構已解，內容未驗證 |
| 7 | Requirement Detail 不完整 | 翻譯視圖 | 同上 |
| 8 | 中英需求數不一致 | 翻譯視圖 | 結構上不可能再發生 |
| 9 | 前置條件變成獨立需求 | `_demote_unbacked` | **只解一半**（沒佐證才降級）|
| 10 | OETC 被泛稱 | `translate.verify` 術語檢查 | 機制已驗證 |
| **11** | **SAP 與 config 共同判斷被簡化** | — | **未處理** |
| 12 | Gap Summary 沿用錯誤 As-Is | P3b 一致性要求 | 已實作，未驗證 |
| 13 | As-Is 流程圖不一致 | 同上 | 已實作，未驗證 |
| **14** | **To-Be 流程圖漏掉判斷節點** | — | **未處理** |
| 15 | 流程圖殘留中文節點 | `p3b` 修正 ＋ 零殘留檢查 | **已驗證** |
| 16 | User Roles 推導未標示 | `_demote_unbacked` | **已驗證** |
| 17 | In Scope 標成 Extracted | `_demote_unbacked` | **已驗證** |
| 18 | NFR 推導未標示 | `_demote_unbacked` | **已驗證** |
| 19 | point TE step 術語流失 | `translate.verify` | 機制已驗證 |
| 20 | 具體數字被概括 | `translate.verify` 數字檢查 | 機制已驗證 |
| **21** | **「導引教材提醒主管」漏抽** | — | **未處理** |
| 22 | Sections Filled 高估 | 完整度要三者齊全 | **已驗證** |
| 23 | 英文版像獨立生成 | 翻譯視圖（根本解）| 結構上不可能再發生 |
| 24 | 推導與擷取未區分 | 翻譯視圖 ＋ `_demote_unbacked` | 已驗證 |
| 25 | 術語一致性不足 | `translate.verify` ＋ 一次翻完 | 機制已驗證 |

**沒處理的四項（#4 #11 #14 #21）是同一類**：模型**漏抽或簡化了素材裡真的
有的東西**。那是生成品質，不是結構問題 —— 翻譯視圖救不了（原文漏了，翻譯
只會忠實地把漏掉的狀態翻成英文），本地也驗不出來（我們沒有辦法算出「素材裡
本來有幾件事」）。要處理只能從提示詞下手，而且**要先有真實 response 才知道
改哪裡**。等你手上有一份真的跑出來的 URD 再說。

#### 三個修法，照嚴重度排

**一、`_demote_unbacked()` —— 宣稱 extracted 就必須拿得出通過驗證的佐證。**
Emma 的 #17：同一份逐字稿，中文版 In Scope 是 Missing，英文版產出六條並標成
Extracted。掛著綠色標籤的幻覺內容比留白危險得多 —— 使用者看到 Extracted 就
不會再查證，那是鐵則 5 被直接打穿。引文驗證在前一行就跑完了，所以「有沒有
站得住腳的佐證」是這一刻算得出來的事實（鐵則 6），不該採信 AI 自述的 source。
沒有通過驗證的佐證就降級成 `inferred`（內容留著，改成琥珀色要求過目）。
**這道守門在我們自己的 mock 資料上就抓到兩筆**（`in_scope` 與
`nfr_availability`），等於現場重現了她的回報。

**二、P3b 一致性要求。** `as_is_narrative`、`gap_summary`、`as_is_flow`
**本來就是同一次呼叫產出的**，而提示詞當時對 gap_summary 只寫了一句「3 句
以內點出關鍵落差」，沒有任何一致性要求 —— 模型等於被允許回頭重新判斷一次。
現在明文規定它必須從剛寫好的 as_is/to_be 推導，三個欄位對「到底擋不擋」
必須是同一個答案，並點名狀態類描述最容易寫反（顯示提示 vs 停用按鈕）。

**三、完整度要三者齊全。** 舊判準只看情境與驗收條件，一條沒有任何主流程的
需求照樣算填好 —— 所以英文版顯示 4/6 Sections Filled 而 Requirement Detail
底下大片「未取得」。改成情境＋主流程＋驗收條件。**這會讓既有專案的數字變低**，
那是誠實的修正。

#### 翻譯視圖：一次生成，兩個語言

Emma 的 25 項裡有 11 項的根因是同一件事，而且她自己點破了：「缺少 shared
intermediate structure」。要英文版只能把整條 pipeline 再跑一次，而兩次獨立
生成必然不對齊。

**canonical 只有一份，翻譯是它的視圖**（設計見 `docs/設計_翻譯視圖.md`）。
每一段可翻譯的文字有一個位址（`req:REQ-01.main_flow[2]`、`as_is_flow#n:A`），
視圖是拿 canonical 逐 path 換字做出來的 —— 模型**不可能**增刪一條需求、
改掉 REQ-ID、或動到引文，那些路徑根本不開放。

三個關鍵決定：

* **引文（quote）絕對不翻。** 引文驗證是拿它比對逐字稿原文，翻了之後每一則
  都會變成「查無此句」。所以英文 URD 裡會掛著受訪者的原話 —— 看起來突兀，
  但比翻過的引文誠實得多（翻過的引文對不回原文，等於給了假的出處）。
* **存「翻譯當下原文的雜湊」。** 使用者改了中文之後英文就過期了，只存譯文
  的話匯出會理直氣壯印著舊內容且毫無徵兆。有雜湊才能本地算出「過期了沒有」。
* **少量大批，刻意與 P1 相反。** P1 每個 chunk 開新對話是為了避免 context
  污染；翻譯要的正好是全域一致（同一個詞在每個章節翻成同一個說法）。實測
  一份 6 條需求的 URD 只有 5,093 字元可翻，**一次呼叫就夠**（約 1–3 分鐘）。

**英文成品現在零中文殘留**：追問表從 10 個中文片段降到 0，URD（不含佐證）
也是 0。含佐證時剩下的只有引文與發言者姓名，那是設計要的。

#### 順帶定案的四件事

| 事 | 結論 |
|---|---|
| 提示詞要不要換英文 | **不換，而且整套 `ai/prompts/en/` 已移除。** 四次實測沒有可測量的效果；而且英文提示詞多 2,024 字元／次，`PROMPT_BUDGET` 是**字元**預算（t-Genie 網頁上限 20000 字元），`_fit()` 砍的是資料 —— 換過去不省 token，是**吃掉證據**。墓碑在 `ai/engine.py`，`--prompt-lang` 旗標也一併拿掉 |
| 優先級要不要改 H/M/L | **不改。** MoSCoW 講範圍、H/M/L 講緊急，URD 要答的是前者。英文匯出走 `label_en` |
| 參考資料改用 t-Genie 上傳附件 | **不改。** 會一次拆掉個資遮罩、引文驗證、證據集自足三個保證。真的遇到讀不好的檔案再說 |
| 檔案位置 | 收斂成一句話：**全部在 exe 旁邊，只有 SSO 登入狀態例外**（見下） |

#### 參考資料分兩種（這一項是新增的功能，不在 Emma 的清單裡）

§11.5 那條「文件不得產出痛點與需求」的論證用的是 SOP 的語意，對 SOP、
欄位清單、法規成立，**對一封主管寫著「我希望能線上訂會議室」的 email 完全
不成立**。不分開的後果是靜默掉資料，而且訊號是反的：模型正確地把那封信擷取
成需求，`_strip_doc_wants()` 把它刪掉，還 log 一則「AI 違規」。

Upload 頁每一份參考資料多一個下拉，**預設「現況記載」**（安全的那個）：

| 選項 | 適用 | 行為 |
|---|---|---|
| 現況記載 | SOP、欄位清單、法規 | 剝掉痛點與需求、不計入完整度、標「未經訪談確認」|
| 有人提出的需求 | 需求單、email、舊 URD、提需求的簡報 | 痛點與期望照實擷取、算訪談級佐證、來源標「需求文件」|

分界沿用 §11.5 對追問表的同一條判準：**認知範疇，不是格式**。

#### 檔案位置

```
exe 旁邊     workspace/（可自選）、runs/、settings/、cleanup_debug/
             config/ ← 隨程式散佈的預設（唯讀，在版控裡）
個人目錄     .browser_profile、.tgenie_state.json —— 就這兩個
```

`.browser_profile` 是 SSO 登入狀態，等於憑證：exe 常被放在共用磁碟，憑證跟
過去就是多人共用同一個登入，而那不會拋錯（鐵則 8）。**可寫設定刻意叫
`settings/` 不叫 `config/`** —— 同名的話開發環境下就是版控裡那份預設，
個人設定會直接寫進版控，而 `seeded_user_config()` 的來源與目的地會變成同一
個檔案，三方合併當場失效。舊位置的設定第一次讀取時自動搬過來，舊檔不刪。

#### 新增的驗收工具

| 工具 | 守什麼 |
|---|---|
| `tools/testrun.py` | 一個指令跑完整套，平台規則寫在程式裡 |
| `tools/uitest_translate.py` | 引文不在可翻譯清單裡／過期偵測／英文成品零中文殘留 |
| `tools/uitest_paths.py` | 憑證不跟著搬／設定不跟預設同名／寫不進去要退回 |
| `tools/urd_diff.py` | 兩份 URD 的**客觀**差異（不問 AI），A/B 實驗用 |

### 2026-09-09：第二輪訪談（Round 2）—— 多份逐字稿 ＋ 可回填的追問表

使用者的問題是：「第一輪跑完拿到 URD 與待問清單，第二輪問完之後，
多份逐字稿或補齊的 QA 資料要怎麼進來？」完整的設計與外部業界解法的
對照寫在 **§11.10**，這裡只記落地了什麼。

**心智模型（最重要的一句）：Round 2 不是「在既有 URD 上增補」，
是「用更大的證據集重跑一次，然後把兩次的差異算給你看」。**
所以鐵則 13 一個字都不用改 —— 素材是使用者重新給的，工具沒有留任何索引。

順帶抓到兩個潛伏很久、而且完全不拋錯的洞：

| 洞 | 症狀 |
|---|---|
| `Project` 只存得下**一份**逐字稿，附件的正典文字根本沒寫進 `.urdproj` | 存檔再開啟之後，`D1-0042` 的引文再也對不回原文。那份檔案並沒有兌現「一組自足的證據集」這幾個字 |
| `TranscriptDoc.from_dict()` 漏讀 `kind` 與 `source_id` | `to_dict()` 走 `asdict()` 所以一直有寫出去。單一逐字稿時那兩個值剛好都是 `interview` / `T1`，**完全看不出來**；多來源之後佐證會靜默掛到別的來源上 |

落地的三塊：

1. **證據集自足** —— `Project.others` 存下附件／追問表／第二份以後的逐字稿，
   `Project.docs()` 是拿全部來源的唯一入口。佐證面板的「查無此句」現在
   **每一種來源都貼得出原文**（以前只查訪談逐字稿，附件的引用永遠貼不出來，
   而那正是使用者最需要看到的東西）。
2. **多份逐字稿 ＋ 輪次** —— `tr.assign_source()` 指派 T1、T2…（**T1 保持裸
   行號 `L0001`**，加前綴會把所有既有 `.urdproj`、mockdata 與提示詞範例的
   追溯鏈一次切斷）。`Source.round_no` 記輪次，Upload 頁每一列一個下拉。
   **輪次刻意只是標籤**：它一旦參與任何判定，`n/n Sections Filled` 就會變成
   一個沒有人算得出來的數字。
3. **追問表閉環（這一塊價值最高）** —— 訪談大綱的每一題有穩定編號
   `Q-01`，可以匯出成一份帶「答案」欄的表格。帶去會議室填、或直接 email
   給對方填，填完丟回 Upload 頁就成為這一輪的一份正典來源。
   以前那份大綱是條死路：AI 列出 12 題，問完回來的答案**沒有任何機制
   接得回去**。整條路徑是本地的 —— 表格是我們印的、編號是我們算的。

**刻意沒做、而且要講清楚的一件事**：`field_key` **不會**把答案自動寫進某個
欄位。答案跟其他事實一樣走 P1 擷取、走本地引文驗證，才會帶著四個追溯屬性；
繞過 pipeline 直接寫欄位等於生出一個沒有出處的內容。實務上落點的線索已經
夠強 —— 必問那類題目本身就寫著欄位名（「請說明「Business KPI」：…」）。

新增 `tools/uitest_sources.py`（含負向控制）。**驗證狀態：`--provider mock`
全流程已在開發機跑過，公司環境的真實 t-Genie 尚未跑過第二輪。**

### 2026-09-04：版本戳記補進視窗標題（同一個坑第二次）

使用者第三次回報「複核數字按了不動」，而且明確說他按的是 To-Be Flow
Diagram —— 那**確實在待複核名單裡**。我在開發機上把兩條最可疑的路徑都
測了（`mermaid` 欄位、以及存成 `.urdproj` 再開回來），**兩條都正常**。

追下去發現真正的問題不是那個功能，是**我們沒有辦法確認彼此在講同一版
程式**：

* `core/version.py` 的 `BUILD` 從早上到現在一直是 `2026-09-03.3`，而
  今天已經 commit 了十幾次。那個檔案自己的說明就寫著「每次要請使用者
  拉新版之前就往上加一號」——**我整天都在違反它**。
* 更關鍵：build 戳記只出現在 pipeline 的 ACTIVITY 與 `--selftest` /
  `--report` / `--reset-config` 這些 CLI 輸出裡。而「**開啟一份既有的
  `.urdproj`**」這條路徑一次都不會經過它們——使用者在那個情境下
  **完全看不到自己跑的是哪一版**。

這正是 `core/version.py` 開頭記錄的那個坑（2026-09-02 為此白跑兩趟），
只是那次補的是**診斷輸出**，這次露出來的是 **UI 本身**。

修法：`BUILD` 更新為 `2026-09-04.1`，並把戳記放進**視窗標題**
（`URD Studio · build 2026-09-04.1`）。放標題列的理由：零版面成本、
每一條路徑都看得到（不必跑 pipeline、不必開終端機）、而且使用者截圖
回報時會**自動附帶**——不用再請他去查。

> **請使用者拉新版之前，記得把 `BUILD` 往上加。** 這件事沒有自動化，
> 而漏掉的代價是兩邊對著不同的程式碼討論同一個症狀。

### 2026-09-04（公司驗收）：儲存格浮字打架、Appendix 缺說明、複核數字看起來不會動

**一、表格編輯時「浮字跟底下的字打架」**（`ui/tab_urd.CellEditDelegate`）
根因是 QSS：全域有一條 `QTableWidget::item { padding: 9px 12px }`。有
`::item` 規則時 Qt 會改用 stylesheet style 畫儲存格，而它**不會因為那一格
正在編輯就跳過不畫**；同時編輯器的預設幾何是「扣掉 padding 之後的矩形」，
比整格小一圈。底下那層文字就從編輯器邊緣露出來，看起來像兩份文字疊著。

修法是加一個 `QStyledItemDelegate`，`updateEditorGeometry()` 把編輯器設成
**整格**（`option.rect`）。編輯器本身是不透明的（QSS 給了 background），
蓋滿就看不到底下，不必去猜哪一格在編輯，也**不必改全域 QSS**——改 QSS
會動到所有表格的間距，那是比這個 bug 更大的風險。順帶讓編輯器多拿到
那 18px。

**二、Appendix 的 Assumptions 與 Glossary 沒有說明**（`core/schema.py`）
`FieldSpec.hint` 只有 `open_questions` 有，另外兩個是空的——而 `FieldCard`
本來就會把 hint 畫成一行灰字，所以那兩欄看起來就是沒人解釋。補上，用字
跟 `p4_review.md` 的【Appendix 三欄】一致，免得畫面講一套、提示詞要求
另一套。

**三、「0/N 項已確認」看起來還是不會動**（`ui/w_export.py`）
**機制是好的**——實測按下 at-risk 項目的確認鍵，數字當場就從 0/8 變 1/8
（欄位卡片與需求卡片兩條路徑都驗過）。使用者看到不動，是因為他確認的
東西**不在那份名單裡**（一般 `extracted` 欄位本來就不該計入）。

**但我上一輪的處置是錯的：我把解釋放進 tooltip。** 同一天已經因為
AI Analysis 的 ⓘ 學過兩次「hover 才看得到 ＝ 等於沒有」，我又犯了同一個
錯。這次改成：

* 「（只算這 N 項，確認其他欄位不會讓數字變動）」是**看得到的第二行**，
  在使用者按下去之前就讀得到——事後 hover 才解釋等於沒解釋。
* 一顆**按得到的**「查看待複核的 N 項」，點開列出每一項的名字，
  並解釋為什麼跟右上角的 Inferred 對不起來。這是這個專案已經驗證過的
  模式（§4.2a 的「AI 另外引用了 N 句話…查看」）。

驗證：`test_table_geometry()` 補驗「編輯器蓋滿整格」，
`test_confirm_stats_are_navigable()` 補驗「說明是看得到的文字」與
「清單按得到且有接線」。全套 uitest 與 shoot.py 重跑，selfcheck 490 → 495。

### 2026-09-04：介面與四種匯出統一用微軟正黑體

使用者發現介面看起來是 Noto Sans TC，指定改成微軟正黑體。清點之後發現
**同一套「中文字型」其實散在五個地方，而且順序不一致**：

| 在哪裡 | 原本的順序 |
|---|---|
| 介面（`ui/theme.FONT_UI`） | Noto Sans TC → 微軟正黑體 → … |
| HTML 匯出 | Noto Sans TC → 微軟正黑體 → Segoe UI |
| PDF 匯出 | 微軟正黑體 → Noto Sans TC（**反的**） |
| DOCX 匯出 | 微軟正黑體（日文 Yu Gothic） |
| Export 頁的即時預覽 | **只有 `Noto Sans TC`，沒有任何後備** |

在**沒有**裝 Noto Sans TC 的機器上，前四個都會落到微軟正黑體，看起來
一致——所以這個不一致一直沒被發現。使用者的機器**有裝**，於是介面用
Noto、PDF 用正黑體，一眼就看得出來。即時預覽那個單一字型的寫法更糟：
沒裝就直接掉到 Qt 的預設替代字型，而它偏偏是使用者拿來跟匯出檔對照的
那個畫面。

全部統一成 `微軟正黑體 → Noto Sans TC → PingFang TC → sans-serif`
（後面幾個給 macOS / Linux）。選正黑體不是因為它比較好看，是因為
**PDF 與 DOCX 本來就用它，而使用者是拿那兩個檔案去面對主管的**——
介面跟產出用同一套字，看起來才像同一個工具做的東西。

順帶記一個查證時的坑：在 zh-TW Windows 上
`QFontDatabase().families()` 回傳的是**在地化名稱**「微軟正黑體」，
所以拿 `"Microsoft JhengHei" in families` 去判斷會得到 False——
但 Qt 自己認得英文別名，`QFontInfo(...).family()` 解析出來確實是
微軟正黑體。**要驗有沒有生效，要看解析結果，不要看名稱清單。**

`tools/uitest_scale.py` 的 `audit_app_font_families()` 跟著改成連**順序**
一起驗（不只驗「清單裡有」）——順序正是這次的病因。

### 2026-09-04（參考資料三題評估）：只補了說明，另外兩題記錄後不做

使用者針對「參考資料」提了三題，要求先評估放這版還是未來的 cowork
skill。結論與處置：

| 題目 | 結論 | 處置 |
|---|---|---|
| 1. 支援 PPT/Excel 等來源 | **早就支援**（`core/attachment.py` 七種格式），問題只是使用者不知道 | **只補說明**（見下） |
| 2. 多份輸入 ＋ 同一份紀錄持續增補 | 拆兩半：同一次執行多份逐字稿可做、跨執行累積違反鐵則 13 | 記錄成 §10 待辦第 13 項，**不做** |
| 3. 語音即時描述 -> 即時產 URD | 整包是 3.0（§11.2 的「一場對話」＋ §11.4 即時錄音已定案不做） | 沿用既有決策，**不做** |

**第 1 題補的是「看得到」，不是新功能。** 支援格式一直只寫在「加入參考
資料」按鈕的 tooltip 裡——不 hover 就不知道，同一天才因為 AI Analysis
的 ⓘ 學過一次「hover 才看得到＝等於沒有」。改成寫進
`REFERENCE (OPTIONAL) · WORD / EXCEL / PPT / PDF / TXT` 這個標題本身。

**過程中被 `tools/uitest_scale.py` 擋了兩次，兩次都是同一個原因**：
Upload 頁的垂直空間已經緊到**多一行就會把下面 QDateEdit 裡的文字壓到
一行都放不下**（Qt 會靜默把 widget 壓到 minimum 以下）。

1. 第一版把格式與掃描件說明加進下面那段 hint（兩行變三行）→ 四個縮放
   級距全 NG。
2. 第二版改成同一列另外加一個 `Faint` 標籤 → 它的字級比 `Overline` 大，
   把整列撐高，縮放 1.5 時仍然 NG。

最後併進同一個 `QLabel`，完全不增加高度才過。**垂直是稀缺的那一軸，
水平不是（§6.7）** —— 這一輪等於把那條原則又驗證了一次。完整副檔名
清單與掃描件 PDF 的邊角情況留在 tooltip；真的踩到掃描件時
`core/attachment.py` 本來就會明確報錯並告訴使用者怎麼辦（§4.4），
那才是它該出現的時機。

### 2026-09-04（公司驗收）：表格編輯看不到字、Export 複核數字對不起來

**一、Role 表格編輯時看不到完整文字**（`ui/tab_urd.py`）
量出來是兩件事疊在一起，各自都不拋錯：

| 量到的 | 根因 |
|---|---|
| 五欄一律 145px，而第一欄（角色名稱）的內容需要 300px | `QHeaderView.Stretch` 平均切分，而且**同時讓表頭拖不動**——使用者連自救都沒辦法 |
| 儲存格編輯器只有 20px 高，而一行字正好要 20px | 編輯器高度 ＝ 列高（40px）扣掉 QSS `::item` 的上下各 9px padding。**零餘裕**，字級一大就看不到自己在打什麼 |

改成 `Interactive` ＋ `stretchLastSection`，初始寬度照內容算（夾在
`sp(90)`–`sp(320)` 之間，一欄不會吃掉整張表），每一欄都拖得動；編輯模式
的列高多給 `sp(10)`（實測編輯器 20px → 30px）。被截掉的內容補一個
**逐格 tooltip**，而且打字之後 tooltip 跟著更新（不然 hover 看到舊值）。

**二、Export 的「0/10 項已確認」跟右上角「13 INFERRED」對不起來，
而且點了確認也不動**（`core/completeness.py` / `ui/w_export.py` / `ui/app.py`）

三個回報其實是三件事，數字本身**沒有算錯**：

1. **為什麼對不起來**：右上角的 Inferred 是逐 Section 累加的，而同一批
   需求同時出現在 Requirement List 與 Requirement Detail 兩節，**每條需求
   被算兩次**；Export 這個數字同一條需求只算一次，而且還多算了「只有
   文件佐證」的項目（那些是 `extracted` 但沒有訪談背書）。兩個數字量的
   是不同的東西，本來就不會相等。
2. **為什麼點了不動**：這個數字只算 inferred 或僅文件佐證的項目。使用者
   確認的若是一般 extracted 欄位，它本來就不該動——**但畫面上完全沒有
   辦法知道是哪幾項**，只能亂點，然後以為壞了。
3. **真的有一個 bug**：以前只在切換到 Export 頁時才重算，在 URD 分頁按
   確認之後不會即時更新。

三個都修：`ConfirmStat` 新增 `pending`（還沒確認的項目名稱），Export 頁
把它列進 tooltip 並解釋這個數字的母體與「為什麼跟 Inferred 不同」；
`_on_doc_changed()` 接上 `refresh_confirmation()`，文件一改就即時重算
（本地決定性計算，成本可忽略）。

驗證：新增 `test_table_geometry()` 與 `test_confirm_stats_are_navigable()`
共 15 項全過，含負向控制（確認不在名單裡的欄位，數字不該動——那正是
使用者以為壞掉的地方，現在 tooltip 會解釋）。selfcheck 480 → 487。

**使用者接著追問「確定我點了 inferred 內容會動嗎？」——問得對。**
第一版的那支測試是直接 `doc.fields[key].status = ST_CONFIRMED` 再手動
呼叫 `_on_doc_changed()`，**等於跳過了整條真實路徑**（按鈕 -> 卡片的
`_toggle_confirm()` -> `changed` -> URDTab -> MainWindow -> Export）。
那種測試在「按鈕根本沒接線」的情況下照樣會印綠色——正是這支腳本當初
被寫出來要防的那一類（§9 的開頭就是這個故事）。

改成**真的 `btn_confirm.click()`**，而且欄位卡片與需求卡片兩條路徑都驗
（`FieldCard` 與 `RequirementDetailCard` 是兩個不同的 class，不能假設
其中一個接對了另一個也會）。實測兩條都是 0/8 -> 1/8 -> 再按退回 0/8。

### 2026-09-04（公司驗收）：Appendix 三欄在真實逐字稿上全是空的

使用者拿真實逐字稿跑完，回報 `open_questions` / `assumptions` /
`glossary` 三欄都是空的，而且**沒有任何訊息可以判斷是逐字稿沒東西、
還是系統沒做**。

追出來是**系統的問題**：`ai/prompts/p4_review.md` 對 `subscores`、
`summary`、`suggestions`、`strategy` 都有整段規則，但這三個 key
**只出現在最後的 JSON 結構骨架裡，一句說明都沒有**——沒有定義、沒有
要求、沒有例子。模型被要求輸出三個它從來沒被告知內容為何的欄位，
回空陣列是最省事也最合理的答案。

`_apply_review()` 那一段程式是好的（`if val:` 只會跳過空值），
`_facts_digest()` 也確實把 P1 擷取到的 `open_questions` 傳給了 P4
（它逐 key 展開，不挑欄位）。**素材有、程式有、就是沒人叫模型做。**

**為什麼開發機從來沒看到**：`ai/mockdata.py` 三欄都有值（401–413 行），
所以 `--provider mock` 每一次跑都是滿的。這正是 §0.2 那條「已驗證 vs
未驗證」的陷阱——mock 讓這個洞在開發機上完全隱形。

兩層都補上：

1. **提示詞**（`p4_review.md` 新增【Appendix 三欄】）：逐欄講清楚該放
   什麼、彼此不要重複（`open_questions` 是「懸而未決的事」、`strategy`
   是「下次要問的題目」，同一件事可以兩邊都出現），並明講
   **擷取不到就給空陣列、不要硬掰**——編出來的假設與名詞定義會掛著
   AI 的名義被當成真的，比留白有害得多（同 §4.1b 的判準）。
2. **本地訊號**（`engine._warn_empty_appendix()`）：三欄全空時 log 一則
   warn；而且因為 P1 每個 chunk 都會擷取 `open_questions`，本地知道素材
   裡到底有沒有——**有素材卻回空，就明講「是模型沒照做，不是逐字稿沒
   東西」**。只 log 不補值，理由同上。

驗證：`tools/uitest_analysis.py` 新增 `test_appendix_guidance()`，9 項
全過，含兩項負向控制（三欄都有值時完全不吵、素材本來就沒有時不誣賴
模型）。selfcheck 476 → 480。

### 2026-09-04（公司驗收，同一件事第二次回報）：AI Analysis 的 ⓘ 改成可點擊

使用者原話：「the mouse hover show a question mark rather a short instruction
for the score means」。**這是同一件事第二次回報**——第一次（見下方「六個
小問題」第 6 項）我把熱區從 12x19 放大到 20x20 並加上 `WhatsThisCursor`，
而使用者這次看到的那個問號**正是我加的游標**，說明文字還是沒出現。

第一次的診斷只做對了一半：熱區確實太小，但**真正的問題是「只靠 hover」**。
tooltip 要不要彈、彈多久、在遠端桌面／VDI 上會不會被吃掉，都不是我們控制
得了的；它在截圖裡也不存在，所以使用者截圖回報時我們也看不到。
`MiniBar.set_help()` 的 docstring 本來就寫著「一個點了沒反應的 ⓘ 比沒有
更糟」——那句話其實已經指出了正解，只是當時只做了 hover。

現在 ⓘ 是**一顆真的 `QPushButton`**：點一下就地展開該項的完整說明
（`help_box`），再點一次收起。tooltip 保留（hover 有效的人多一條路），
游標改成 `PointingHandCursor`——那才是「這裡可以點」的標準訊號，問號游標
反而在誤導。預設收起：四個子項的說明各三四行，全攤開會把評分卡片變成
一面牆。

**寫這一版時自己踩了一個這個專案早就記錄過的坑**：切換狀態原本寫成
`not self.help_box.isVisible()`，而 `isVisible()` 會被祖先影響——只要
AI Analysis 不是當前分頁，整條鏈都回報「看不見」，點兩次都只會展開。
§6.4 為了側欄收合踩過一模一樣的坑（「判斷用 `isHidden()` 不是
`isVisible()`」）。**是新測試的斷言當場抓出來的**，不是我自己看出來的。

驗證：`tools/uitest_editing.py` 的 `test_score_denominator()` 改成驗
「點得到、點了會展開、再點會收起、tooltip 仍在」這條可靠路徑，四個子項
各 6 項全過。selfcheck 473 → 476。

### 2026-09-04（公司驗收）：URD 的表格欄位增不了列

使用者回報「URD 表格可以新增列 EX: ROLE」。追下去發現不只是缺一顆按鈕，
是**整個維度沒做**：`FieldCard._table_widget()` 建表時列數就是
`len(fld.value)` 寫死的，編輯模式只讓每一格可以改字。後果有兩層：

* AI 抓到三個角色、實際有四個時，**第四個永遠打不進去**。
* `business_kpi` 是 optional 欄位（「逐字稿沒提到就留空」），空的時候
  是一張零列的表，畫面卻寫著「請人工補充」——**那是一句做不到的指示**。

跟 §3.3a「需求的標題／描述以前沒有任何地方改得動」是同一類問題：
看起來能編輯，但少了一整個維度，而且不拋任何錯。

修法（`ui/tab_urd.py`）：編輯模式下表格底下多一列「＋ 新增列 / 刪除選取列」。

| 細節 | 為什麼 |
|---|---|
| **在原地增減，不呼叫 `_build_body()`** | 重建會把正在被按的那顆按鈕一起 `setParent(None)`，等於在按鈕自己的 clicked 處理途中銷毀它（鐵則 14，這個專案為它當機過四次）|
| `_fit_table_height()` 重算 `setFixedHeight` | 表格是固定高度的，不重算的話新增的那一列會被切在可視範圍外——看起來就像「按了沒反應」|
| `_sync_table()` 一條寫回路徑 | 增減列與逐格編輯共用，兩邊各寫一份遲早不一致 |
| 刪除鍵看 `selectionModel()`，**不看 `currentRow()`** | `currentRow()` 記的是「游標最後停在哪一列」，清掉選取之後照樣回傳舊值——刪除鍵會在沒選任何列時仍可按，然後刪掉使用者沒指定的資料。**這一條是新測試的負向控制當場抓出來的**，第一版就是寫錯的 |
| 沒選列時停用刪除鍵，不「沒選就刪最後一列」 | 刪除不可逆，不猜（同 `--cleanup` 的判準）|
| `blockSignals` 包住程式化的增減列 | 逐格塞空字串會連發 `itemChanged`，寫回會被打斷成半截狀態 |

驗證：新增 `tools/uitest_editing.py` 的 `test_table_rows()`，11 項全過，
**每一項都同時驗畫面與 `Field.value`**——真正會靜默失敗的是寫回那一步
（畫面多一列、資料沒跟上，存檔後就不見了）。含三項負向控制：唯讀時
沒有那兩顆按鈕、沒選列時刪除鍵停用、空的 optional 表格從零建得起來。
selfcheck 468 → 473（472/473，唯一 NG 是既有的文件同步已知例外）。

### 2026-09-04（決定不做）：URD → Intake Form 摘要，程式碼已移除

下面這則是同一天稍早的提案與實作記錄（`intake_from_urd()`，commit
`75b55a8`）。評估完成後發現：`background`／`benefit_kpi`／`pain_points`
三格能可靠、完整地本地映射，但 `scope`（All TSMC (Global) / Region /
Taiwan / All HR / Org Requirement，問的是這次上線的組織／地理範圍）
**沒有任何 URD 欄位可以對應**——`in_scope` 問的是功能邊界，是另一個
「Scope」。要填得出來必須改 P1/P3 的提示詞架構，加一個新的擷取目標。

使用者的決定：**與其上線一個「填不滿」的附加產出，不如先不做**，等
真的要決定值不值得為此改動核心分析提示詞時再一次做完整，不要先做
一半。已移除的部分：

- `core/intake.py` 的 `intake_from_urd()`（留了一段墓碑註解，含完整
  理由與「不要加回來的條件」）
- `ui/w_export.py` 的「Intake Form 摘要」匯出選項
- 對應的回歸測試 `tools/uitest_editing.py.test_intake_from_urd()`
- 對應的 selfcheck 標記（改成守「墓碑註解還在」，不是守「功能還在」）

`build_urd_seed()`（Intake→URD，2026-08-30 就有的那個方向）完全不受
影響，繼續運作。selfcheck 總項目數 469 → 467（拿掉 3 條、加回 1 條）。

> **不要把這個功能加回來，除非同時解決了 `scope` 欄位怎麼填的問題。**
> 只做「填得動的先填」等於是拿殘缺的自動化交換使用者對這個附加產出的
> 信任——跟模型選擇（§5.4）被整組移除是同一個判準。真要重新開放這個
> 討論，先確認「怎麼讓 P1/P3 可靠地問出組織/地理範圍」，不要只把程式
> 加回來。

**接著使用者問「為何工具首頁還有『改開 Intake Form』？」** —— 上面移除的
只有自動投影那條路徑，手填 Intake Form 整組都還在。討論後的決定是
**藏入口、留程式碼**（`ui/w_upload.py` 的 `SHOW_INTAKE_ENTRY = False`）：

| 藏起來的 | 留著的 |
|---|---|
| Upload 頁的「改開 Intake Form →」切換鈕 | `core/intake.py` / `ui/w_intake.py` / `export/intake_render.py` / 兩份 config 詞彙表，一行沒動 |
| —— | `ui/app.py` 的 `_enter_intake()`、`_start_urd_from_intake()` 接線與 `switch_to_intake` signal |
| —— | TopBar 的 Open 仍開得起既有 `.intakeform` 檔（存下來的東西不該因為入口收起來就變孤兒） |

理由：使用者原本要的是「上傳逐字稿 → AI 自動填完 Intake Form」，在那條
路做得完整之前，首頁擺一個「要自己從頭手打一整頁」的入口並不是他要的
東西。**要放回來就把 `SHOW_INTAKE_ENTRY` 改成 `True`，其餘一行都不用動。**
selfcheck 只驗這個旗標與說明還在，**不驗它的值**——改回 `True` 是刻意的
產品決定，不是回歸。

### 2026-09-04（使用者提案，已於上方決定不做）：URD 分析完成後反向投影出 Intake Form

使用者的原話：「起初加上這個功能，我是想說一樣透過 user 上傳逐字稿，
讓 AI 自動填完 Intake Form……我認為這個沒有很難的原因，是因為我們本來
AI URD 流程就有分析到類似或一致的內容了。」——判斷正確，而且比「讓 AI
再跑一次」更好的做法是**完全不新增 AI 呼叫**：P1–P3 已經把
Background、Business KPI、Gap Summary 這類內容擷取出來、帶著
evidence，直接本地映射即可（鐵則 6）。

新增 `core.intake.intake_from_urd(doc) -> IntakeForm`，是既有
`build_urd_seed()`（Intake→URD）的反方向。**逐項評估過每一格填不填
得出來，不是全部硬填**：

| Intake Form 欄位 | 映射來源 | 為什麼 |
|---|---|---|
| `background` | URD 的 `background` 欄位全文 | 概念上就是同一件事 |
| `benefit_kpi` | URD 的 `business_kpi` 表格（逐列，最多 `KPI_POINT_COUNT` 列） | 表格欄位剛好是 Metric / Baseline / Target，跟 Intake 要的「指標＋基準＋目標」結構一致 |
| `pain_points` | URD 的 `gap_summary` 全文 | 落進 UI 既有的「Others」自由欄（`ui/w_intake.py._load_into_ui()` 本來就會把詞彙表以外的值歸進那裡），不假裝分類對得上四個核取方塊 |
| `scope` | **刻意留空** | URD 目前沒有任何欄位問「這次上線的組織/地理範圍多大」——`in_scope` 問的是功能邊界，是另一個「Scope」。用關鍵字猜文字裡有沒有提到「全公司」「海外」，猜錯比留白更糟（同 §11.5 判準）。要填得出來，得先在 P1/P3 的提示詞加新的擷取目標——**這會動到 AI pipeline 的提示詞架構，這次刻意不做，留待另外討論** |
| `wish_*` / `approving_manager` | 留空 | 跟 `expected_completion_date` 同一個既有慣例（AI 不得推測日期，§3.3a） |

也就是說：**這次沒有動到任何一份 `ai/prompts/*.md`**，`intake_from_urd()`
是純函式、不呼叫 provider，不增加分析時間或 AI 呼叫次數。

UI 接法：`ui/w_export.py` 的 FORMATS 加一個「Intake Form 摘要」選項，
跟另外三個附加產出（訪談大綱等）一樣**預設不勾**——不是每個人都需要，
使用者原話已經講明。勾選後輸出 `<檔名>_intake.md`。

**跟原本的 Intake Form 定位不衝突，是互補**：原本的 Intake Form
（`build_urd_seed()`那個方向）服務的是「還沒有逐字稿，War Room Team
先手填一份送 IT 判斷要不要進到訪談」；這次新增的方向服務的是「逐字稿
分析都做完了，想要一份精簡的一頁式摘要」——兩種情境剛好共用同一個
資料形狀，不代表其中一個過時或該被取代。

驗證：`compileall`、`selfcheck` 468/469（唯一 NG 是既有的「文件同步」
已知例外）、新增 `tools/uitest_editing.py` 的 `test_intake_from_urd()`
（含負向控制：確認 `scope`／`wish_*` 真的維持空白，不是被關鍵字誤猜出
什麼東西；並且真的跑一次 `intake_render.to_markdown()` 確認整條路徑
接得起來，不是只有資料結構對）、全套既有 uitest、`shoot.py` 14 張，
全部在本機重新跑過一次，全部通過。

### 2026-09-04（公司驗收）：六個小問題

使用者實際操作後回報六項，逐一追出根因並修掉：

| 回報 | 一句話根因 |
|---|---|
| 「N 則引用查無此句」跟 Extracted/Inferred 讀起來不一致 | 標籤混了英文短詞與中文長句 + 數字 |
| 匯出檔名想要易讀 | 匯出那條路徑漏套用 2026-09-02 已經修過的 `.urdproj` 命名規則 |
| 上一筆/下一筆跳轉沒對齊 REQ-03 標題 | `ensureWidgetVisible()` 只做最小捲動，不是捲到頂端 |
| UI 縮放會直接放大視窗本身 | `resize()`/`setMinimumSize()` 誤套 `T.sp()`，縮放推高 minimumSize 下限 |
| 程式的中文字跟 Export 的字看起來不一樣 | `app.setFont()` 的候選字型清單其實只取了第一個就 `break` |
| AI Analysis 的 ⓘ 沒有跳出說明 | 熱區只有 12x19px，不是 tooltip 機制壞了 |

**標籤改成「Unverified」**（`ui/tab_urd.py` FieldCard）：跟 `Extracted` /
`Inferred` / `Missing` 同一種不帶數字的英文短詞風格。**刻意不用
「Inferred」或任何「推論」字樣**——那是 `Field.source` 的專有值，混用
會讓兩套詞彙互相污染，§4.2a 早有定案（那次也是使用者連續問了三次才
定案的用語，這次不重蹈覆轍）。則數保留在 tooltip，佐證面板本身（列
`cited()`/`unverified()`）的設計完全不動。

**匯出檔名改用 `core.project.readable_stem()`**：`ui/w_export.py` 原本
直接拿 `doc.meta.urd_id` 當檔名主體（`URD-101454A5.html` 這種內部識別
碼），跟 2026-09-02 就修過的 `.urdproj` 檔名問題一模一樣，只是當時只
改了存檔路徑，匯出路徑漏掉了。抽出 `readable_stem(meta)` 給兩條路徑
共用（`URD_20260902_專案名稱`），以後只需要改一個地方。

**需求跳轉改成精確捲動到卡片頂端**（`URDTab._scroll_to_requirement()`）：
`ensureWidgetVisible()` 是「最小捲動到看得見就好」，卡片可能停在
viewport 中段。改成直接算卡片在 `editor_holder`（可捲動內容）裡的絕對
Y 座標，`verticalScrollBar().setValue()` 直接定位，讓標題貼齊上緣
（留 `T.S3` 邊距），跟換整個 Section 時「捲軸重置為 0」的對齊觀感一致。

**視窗預設尺寸不再隨 UI 縮放變化**（`ui/app.py` `MainWindow.__init__`）：
`self.resize(T.sp(1440), T.sp(900))` / `self.setMinimumSize(T.sp(1100),
T.sp(700))` 改成不經過 `sp()` 的固定值。UI 縮放調的是控制項與字級大小，
不是 OS 視窗要佔多少螢幕——那是兩件事，以前套 `sp()` 的後果是縮放每
調高一階，`setMinimumSize()` 的下限就跟著變大，`rebuild_window()` 想用
`setGeometry(舊視窗尺寸)` 還原使用者原本的視窗大小，卻被 Qt 強制夾到
新的（更大的）下限，畫面上看起來就是「調縮放，視窗自己被放大」。

**這個修法引爆了一個被視窗自動變大蓋住十天的舊 bug**：Processing 頁的
8 個步驟列表（`ui/w_processing.py` 的 `rail`）沒有捲動保護，縮放 1.5
時視窗不再自動變大，`tools/uitest_scale.py` 立刻抓到「高 25 < 一行
30」——8 個步驟擠在固定高度的視窗裡被壓扁。跟 Upload / Export 頁同一個
解法：包一層 `QScrollArea`，內容用完整高度渲染，放不下就捲動，不是被
壓扁。**這正是這一類「視窗自動變大」修法最危險的地方**：它會不聲不響
地讓其他頁面「看起來沒問題」，直到有一天真的把它拿掉。

**app 字型改用 `QFont.setFamilies()`**（新增 `ui/theme.app_font()`，
`main.py` 與 `ui/app.py` 的 `rebuild_window()` 共用）：原本的寫法是

```python
for name in ("Noto Sans TC", "Microsoft JhengHei", "PingFang TC", ...):
    f.setFamily(name)
    break
```

`break` 在第一輪就跳出，等於 `f.setFamily("Noto Sans TC")`——多數
Windows 機器沒裝這套字型（Google Font，不隨系統或 Office 附帶），Qt
找不到就退回它自己的預設替代字型，**不是清單裡的下一個候選**。QSS 的
`font-family` 屬性本來就會正確依序 fallback，於是同一個 app 裡吃 QSS
的元件（例如 Export 預覽用的 `to_qt_preview`）跟吃這個 `QFont` 物件的
元件字型不一樣，使用者拿去跟匯出的 HTML（在瀏覽器裡渲染，字型
fallback 從來沒壞過）一比，自然覺得「工具的字跟 Export 的字不一樣」。
`setFamilies()`（Qt 5.13+）才是做「依序找第一個裝了的字型」該用的 API。

**AI Analysis 的 ⓘ 圖示放大熱區**（`ui/widgets/common.py` `MiniBar`）：
實測它的自然 sizeHint 只有 12x19px——不是 tooltip 機制壞了（hover 到
旁邊的標題文字或整條分數橫條一樣看得到說明，`set_help()` 三個 widget
都掛了 tooltip），是熱區小到滑鼠很容易略過。改成固定 20x20（隨縮放）、
置中對齊、加大字級，並換成 `Qt.WhatsThisCursor` 讓使用者移過去就知道
「這裡有東西」。

驗證：`compileall`、`selfcheck` 465/466（唯一 NG 是既有的「文件同步」
已知例外）、`uitest_editing`（含新增的 `test_requirement_scroll_alignment`
與擴充的 `test_filename`，都含負向控制）、`uitest_scale`（新增
`audit_window_default_size()` 與 `audit_app_font_families()`，兩者都
做過負向控制：把視窗尺寸改回套 `sp()`、把字型改回單一 `setFamily()`，
確認真的會叫）、其餘 uitest 全套、`shoot.py` 14 張，全部在本機重新跑過
一次，全部通過。

### 2026-09-04（打包前稽核）：語言選單誠實化、需求卡片補標記、匯出頁尾聲明

使用者準備打包前提了兩個要釐清的問題：「四國語言是不是都支援了」、
「參考資料實際餵給了哪些 AI 分析」。追完程式碼與提示詞之後，除了確認
既有文件記錄的缺口，多挖到三個沒人記錄過的洞，都已修：

**語言選單只列真的有翻譯的語言（`core/i18n.available()`）**
`config/i18n/{ja,de}.json` 確認是純骨架——244 個 key 全是空字串（不是
文件寫的「94 條」，程式長大之後那個數字早就過期了）。但 `available()`
以前只檢查「檔案存在」，於是 UI 語言選單照樣把「日本語」「Deutsch」
列出來——選了卻整頁中文，比根本不提供這個選項更糟，正是 §11.1 講的
「變弱但畫面照舊，是詐欺」。改成檢查「至少有一條真的翻譯」，ja/de
在有人開始填之前不會出現在選單裡；`en` 有 94/244（38.5%）是真翻譯，
繼續列出，未翻譯的字串照樣個別回退顯示中文。

**需求卡片補上「未經訪談確認」標記（`ui/tab_urd.py`）**
`is_document_only()` 早就存在，`confirmation_needed_stats()`
（2026-09-04 稍早那批改動）也已經拿它算「該複核」的統計，但只有
`FieldCard` 把它畫成琥珀／靛色 pill，`RequirementDetailCard` 從來沒接——
工作台畫面上完全看不出是哪一條需求只靠參考文件佐證、沒有任何人講過。
典型的「算了但沒接線」（§8 最常見的失敗模式）。照抄 `FieldCard` 的邏輯
補上，`RequirementDetailCard` 現在多一個 `doc` 參數（不傳的話不畫，
不硬猜）。**`RequirementTable`（需求清單那張表）還沒有補**——表格欄位
已經很擠（§6.5b），沒有現成的位置塞第二顆 pill，列為待辦不是這次做。

**匯出文件加一句語言誠實聲明（`export/render.footer_text()`）**
這次才發現：`export/` 整個目錄（`render.py` / `docx_writer.py` /
`pdf_writer.py` / `intake_render.py`）**沒有一個檔案 import `core.i18n`，
零 `tr()` 呼叫**。匯出的 Markdown / HTML / DOCX / PDF 裡「已確認」
「查無此句」「佐證」這類版面標籤永遠是繁體中文，只有 AI 產出的欄位
內容會依 `output_lang` 變成目標語言——即使使用者已經在 UI 選了英文。
完整在地化 export/ 是大工程（見下方 §10 第 5 項的更新），不卡這次打包；
先加最小成本的誠實聲明：`output_lang` 不是 `zh-TW` 時，四種格式
（Markdown 除外，它本來就沒有頁尾機制）共用的頁尾會多一句「版面標籤
固定為繁體中文，內容依所選輸出語言（Deutsch）產生」這樣的說明，三個
渲染器（HTML / DOCX / PDF）改叫同一個函式，不再各自維護一份幾乎一樣
的頁尾字串。

**參考資料實際餵給哪些 AI 分析（純釐清，沒有改程式）**：追了
`ai/engine.py` 的資料流，附件經 P1b 擷取出的 facts 會 append 進跟
逐字稿 facts 同一個陣列，接著餵給 P2 Consolidate（含 **Requirement
List 本身**，不是只有背景敘述）、P3a Detail、P3b Narrative、P3c
Roles/NFR、P4 Review。唯一鎖死的是 `pain_points`／`to_be_wants`
（提示詞禁令 + `_strip_doc_wants()` 本地強制清空，雙重防護）。
`p2_consolidate.md` 本身**沒有**明文禁止「只憑文件事實、無任何
pain_point 佐證就生出一條需求」——目前擋住這件事的是生成之後的
`is_document_only()` 標記（事後過濾），不是生成當下的禁止。要補這條
禁令列進 §10 待辦，不在這次打包前做。

驗證：`compileall`、`selfcheck`（454/455，唯一的 NG 是預期中的
「文件同步」契約——`AI_CONTEXT_URD_Studio.md` 現在領先外層 CLAUDE.md，
見前一則交接記錄的說明）、`uitest_attachment`（新增
`test_requirement_doc_only_pill`，含負向控制：混了訪談佐證就不該出現
警示、沒傳 `doc` 也不該出現）、`uitest_editing` / `uitest_analysis` /
`uitest_flow` / `uitest_notes` / `uitest_scale`（1440×900 四級距）/
`uitest_readability`（1920×1080 四級距）/ `uitest_priority`（四級距）
/ `shoot.py`（14 張、pipeline 到底不卡關），全部在本機重新跑過，全部通過。

### 2026-09-04 落地：Intake Form，以及一批累積的可用性改動

上一輪交接後累積在本機、還沒進 repo 的改動，這次一次落地（commit
`1b11f96`）。不是單一功能，是好幾條並行的線一起收尾：

**Intake Form（新功能，`core/intake.py` / `ui/w_intake.py` / `export/intake_render.py`）**
War Room Team 送 IT 之前的初步需求單：Title / Requestor / Team / Date、
Background（1–3 點）、Scope（勾選 + 自訂）、Pain-Point（勾選 + 自訂）、
Benefit(KPI)（固定三格）、System Wish Date（HRIS Integration / Life Cycle
Implementation / Priority / Approving Manager 四個獨立欄位，不是一個
QDateEdit——這四樣本來就不是同一種資料）。

刻意跟 `URDDocument` 分開，不是 Upload 頁的一個勾選項（理由見
`core/intake.py` 開頭的文件字串，摘要見本檔 §11 附近的既有原則）：
Intake Form 的欄位全是人工填寫、沒有可驗證 evidence，混進 URD 會弄髒
鐵則 5 的追溯模型；而且一張 Intake Form 到 IT 手上不一定 1:1 對應一份
URD。與 URD 之間只有一條**單向**橋樑 `build_urd_seed()`：複用 §11.5
附件已有的 `Source(kind=document)` 機制，把內容轉成「未經訪談確認」的
URD 背景資料，**不自動長成需求**——跟「SOP 不得產出 pain_points」同一條
鐵則。入口是任務導向（Upload 頁與 Intake 頁互為鏡像，各自有一顆「改開
XXX」的切換鈕），不是身分導向，不問使用者是不是 War Room Team。
獨立副檔名 `.intakeform`，不共用 `.urdproj`。

**執行紀錄保留上限（`core/project.prune_runs()`）**
開發機實測 289 次執行累積 39MB，而真實逐字稿比 mock 大得多，`runs/`
沒有上限會一直長在使用者硬碟上（且內容是會議實質文字）。新增
`settings.runs_keep`（預設 30，設 0 = 不清理），在**建立新紀錄時**清
（那正是資料夾要長大、也是使用者最不介意多等一點點的時刻），且只認
`YYYYMMDD_HHMMSS` 這種自己建的目錄名——刪除不可逆，比對條件寧可嚴格，
同 `--cleanup` 的原則。

**匯出前的複核守門（`core/completeness.confirmation_needed_stats()`）**
不是要求使用者對整份文件逐格點頭——已經逐字對到訪談原文的 extracted
欄位本身有可驗證的引文撐著，再要求按確認鍵只會讓「確認」這個動作失去
意義。真正該花時間看的只有兩種：AI **推導**出來的內容、以及**只有參考
文件佐證**的內容。Export 頁常駐顯示「N/M 項已確認」，且**只在最危險的
邊界**（一項都還沒被人看過）攔一次匯出，不是每次都跳對話框。

**需求審閱動線**：需求清單雙擊以前只切到 Requirement Detail 章節最上面，
文件一多還要自己往下捲；現在直接捲到那一條（`URDTab._goto_requirement()`）。
`RequirementDetailCard` 也加了「上一筆／下一筆」分頁器，跟 Section 分頁器
同一個視覺語言。`FieldCard` / `RequirementDetailCard` 補上 hover 游標與
底色（以前「點卡片看佐證」完全沒有可發現性線索）；「編輯」與「標為已
確認」兩顆按鈕間距從 `T.S2` 拉開到 `T.S4`——以前只隔 8px、又是同一種灰框
Pill，連續審閱時很容易誤觸；未確認且來源是 `inferred` 的確認鍵改琥珀色
強調（沿用既有「琥珀＝請多看一眼」語意，不是新色）。

**其餘小改動**：Terms 對話框彈出時視窗不是焦點就呼叫 `QApplication.alert()`
（pipeline 常在這裡停 10–20 分鐘等人回來）；Export 頁格式勾選預設改成
只勾 DOCX（原本 html/md 都勾，多數情境只需要一種）；`Pill` 字級從
`FS_XS`（11px）升到 `FS_SM`（13px，來源／優先級徽章以前是全頁最小字）；
`QPushButton#Ghost` 靜止時也給 1px `divider` 邊框（純文字外觀的按鈕以前
只能靠 hover 才發現能點）；`ui/tab_analysis.py` 的評分說明文字拿掉了
Markdown 星號強調——QLabel／tooltip 不吃 Markdown，星號會原樣印出來，
是 §8 那條「畫面字串不得含 Markdown」契約本來就該擋住的東西。

**打包瘦身（`URD_Studio.spec`，未驗證）**：排除專案沒用到的 PyQt5 子模組
（QtQml/QtNetwork/QtSql…共 29 個）與對應 DLL，Qt 內建翻譯檔只留
`zh_tw/zh_cn/en/ja/de`。理由是 PyInstaller 的 PyQt5 hook 預設收進整組
Qt（.venv 裡 Qt5/ 佔 123MB），而全專案只用到 QtWidgets/QtCore/QtGui/
QtPrintSupport 四個模組。**軟體 OpenGL 與 ANGLE 後備方案預設保留**——
拿掉的失敗長相是「程式啟動了、卻沒有視窗」，只有部分 VDI／遠端桌面會
踩到，且只有公司環境驗得到。**這個項目完全沒有在乾淨機器上打包驗證
過**，是 §10 第 1 項既有阻塞（Windows 打包實測）之外，這批改動疊加上去
的新風險，一起等那次公司環境測試。

**驗證狀態**：`compileall`、`selfcheck`（451/451）、模組匯入（含三個新
模組）、`uitest_editing`、`uitest_cleanup`（含新的 `test_prune_runs`）、
`uitest_analysis`、`uitest_scale`（1440×900 四級距）、`uitest_readability`
（1920×1080 四級距）、`uitest_priority`（四級距）、`uitest_flow`、
`uitest_attachment`、`uitest_notes`、`shoot.py`（14 張、pipeline 到底
不卡關）**全部在本機重新跑過一次，全部通過**——這批改動是先前某次會話
做完但只停在一個 teleport auto-stash 裡、沒有進 repo，這次拉回來後才
補的驗證。**唯一沒有專屬驗證的是 Intake Form 頁面本身**：`uitest_editing`
的通用「按鈕都要接線」規則掃到了它（因為它是 `MainWindow` 的子頁），
但沒有一支測試驗過它的表單邏輯細節（字數提示、Scope/Pain-Point 的勾選
與自訂輸入、`.intakeform` 存檔/開啟往返、`build_urd_seed()` 產出的 URD
草稿內容），`shoot.py` 也還沒加它的截圖。下一次動這一頁之前應該先補這支。

### 2026-09-03 第五批：面向分組與全域尋找

第四批的四個追問，全部做完：

| 回報 | 處理 |
|---|---|
| 「AI 宣稱 L0016」要不要改成「AI 藉由 L0016 推論」？ | **都不要**。我們驗證不了那個因果關係 —— 改成「AI 標註 L0016」，並且**直接把那一行的原文貼在下面**讓使用者自己判斷（§4.2a）|
| 資料欄位名可以動 | `Requirement.actors` -> `roles`。舊的 `.urdproj` 仍然讀得回來（別名兩行）|
| 會議是照面向問的，而面向對得回 URD 內容 | 訪談大綱主軸改成**面向**，每題仍標出會補進哪一欄（§4.5a）|
| 尋找／取代 -> 只做尋找 | `core/search.py` ＋ Ctrl+F（§11.9）|

### 2026-09-02（深夜）第四批：完整流程再跑一次

自動刪對話已確認可用。這一批處理的是 UI 的可用性與語意：

| 回報 | 處理 |
|---|---|
| 優先級「自訂」打不進去了、點一點又掛機 | 清單一開就把鍵盤搶走 -> 加一個明確的「自訂…」項目；掛機是**藏 QComboBox 時沒先關掉彈出清單**，滑鼠 grab 留在一個看不見的視窗上（§8） |
| requirement list 不能編輯 | 需求的標題／描述／完成日**以前沒有任何地方改得動**。完成日在清單就地編輯，其餘在 Requirement Detail（§3.3a） |
| 「查無此句」為什麼還在證據裡、為什麼有行號 | 另外分一組並加一條「以下不是佐證」的分隔；行號改成「AI 宣稱 L0016」（§4.2） |
| inferred 有琥珀色條，extracted 沒有綠色 | 色條的語意改成**來源**，每張卡片都有（§6.4） |
| 分數不知道滿分幾分 | ScoreRing 與 MiniBar 都寫成 `87/100` |
| 四個子項不知道在評什麼 | 每一項加 ⓘ，hover 顯示評分依據與扣分情況 |
| Actors 不直觀 | 顯示名稱改成 Role，**資料欄位名 `actors` 不動**（改了舊 .urdproj 讀不回來）|

**還沒做、要先討論的兩項**：追問清單改用業務／流程／權限這類面向分類（§11.8）、
以及全域尋找取代（§11.9）。

### 2026-09-02（晚）第三批：完整流程試跑之後的七項

| 回報 | 一句話根因 |
|---|---|
| 「優先級下拉是黑色的、選不到，按幾次工具就跳掉」 | **使用者的 Windows 是深色模式，而程式從來沒有設定調色盤**（§6.1a）。另外下拉的收尾在自己的訊號裡執行（§8） |
| 「隱藏章節／隱藏佐證跟 OUTLINE／EVIDENCE 對不上」 | 面板標題與按鈕用了兩套詞 |
| 「編輯的框框不夠大、不好打字」 | 按下編輯，字級從 16px 掉到 14px、行距從 1.65 掉到 1.15，而高度是用寫死的 24px/行 算的（§6.2） |
| 「未對回原文是什麼意思？點回去根本不是那句話」 | 標籤太短，講不出它的性質。改成「查無此句」＋明講不能當證據（§4.2） |
| 「要不要進度條」 | 做了，**依 AI 呼叫數不依步驟數**（§6.8） |
| 「跑完還是沒有自動刪對話」 | 個人設定檔的舊值蓋掉新預設 —— **同一個坑第三次**。這次修的是機制本身（§5.4a） |
| 「runs 想放在程式旁邊」 | 照做，寫不進去時自動退回 `user_dir()`（鐵則 8 的例外，§0.3） |

**其中兩項是同一類**：深色調色盤與個人設定檔，都是「環境／舊資料把我們的
設定悄悄換掉」，而且都不拋錯。

### 2026-09-02（下午）第二批：驗收 §1 §2 通過之後回報的七項

模型選擇移除後重跑，連線與 selector 全綠、短逐字稿走得完。使用者接著
逐項挑出七個問題，全部已修：

| 回報 | 一句話根因 |
|---|---|
| 「沒有 runs 資料夾」 | 它在 `%LOCALAPPDATA%\URD Studio\runs\`（鐵則 8），但使用者只會去程式目錄找。**不是 bug，是找不到** —— 兩頁各加一顆按鈕 |
| 「流程圖不能編輯」 | `RequirementDetailCard` 的 Confirm / Edit **從來沒有接過任何 slot**，`changed` 也沒有接出去（§8） |
| 「Confirm 跟 Done 兩顆易誤導，而且 Confirm 後不能取消」 | 兩顆意義不同的按鈕並排；確認做成單向不可逆（§6.2） |
| 「KPI 是空的，但 AI 說取得了量化數據」 | P4 只拿到缺口的**數量**，不知道是哪些欄位空著（§4.5） |
| 「Export 三個選項想預設不勾」 | 預設全開，每次匯出都要手動取消 |
| 「`URD-101454A5.urdproj` 看不懂」 | 檔名用內部識別碼。改成 `URD_20260902_專案名稱` |
| 「補充說明要有標題，而且可以多筆」 | `Note` 只有 `text`。加上 `title`，四種匯出都跟著改 |

**其中兩項是同一個病**：按鈕做出來了但沒接線、卡片的 `changed` 沒接出去。
它們不拋錯、不留 log，使用者只會覺得「這個功能壞了」。所以新增
`tools/uitest_editing.py`，裡面有一條**通則檢查**：工作台裡每一顆
QPushButton 都必須至少有一個接收者（`receivers(clicked) > 0`）。
它抓的不是某個特定 bug，是整類「做了一半的 UI」。

### 2026-09-02 這一輪做了什麼（**第一次公司實測的回歸**）

使用者帶著 `docs/公司環境驗收清單.md` 進公司跑了第一次真實 t-Genie。
**前四項通過，後四項 NG。** 這一輪處理的就是那四項，全部已修並在開發機
驗證（含負向控制）。

| 現場回報 | 一句話根因 | 狀態 |
|---|---|---|
| 想改回預設模型，Opus 一次要跑 20 分鐘；而且每次呼叫都在眼前開一次模型選單 | 開新對話會整頁重載、模型被重設，所以正確的實作必須每次呼叫都重選一次 | **模型選擇整組移除**（§5.4） |
| 跑完停在 pipeline 畫面，要人自己點 URD | `_on_finished()` 沒有換頁 | 自動進工作台（§8） |
| 按「連線」整個工具跳掉 | 在 item 的滑鼠事件裡 emit，接收端 rebuild 把它 delete 掉 | `FlowScene.defer()`（§7.1） |
| 不是所有流程圖都變成圖片 | 解析器不認得 AI 常寫的 Mermaid 方言，失敗後**靜默**退回原始碼 | 補方言 ＋ log warn（§7.1、§8） |
| PDF 圖片跑版 | `<img>` 只給 width，QTextDocument 用原圖高度；而 640 比 A4 可印寬度還寬 | 寬高成對 ＋ 寬度跟著紙走（§8） |
| `--cleanup` 數字全對卻一個都沒刪掉 | 三步全程盲點，失敗沒有任何線索 | 每步驗證 ＋ `_delete_diagnosis()`（§5.5） |

**`--cleanup` 是唯一沒有真正修好的一項**，因為根因只有在公司環境看得到。
改的是「讓下一次進公司就能定案」：每一步都先確認前一步成功才往下走
（不再盲點，避免誤刪），失敗時把列內每個可點元件「距離行右緣多少 px」
印出來 —— 那正好就是 `menu_dx_from_right` / `confirm_dx_from_right` 要填的值。

順帶補了兩個一直存在但沒人發現的洞：**PDF 與 Export 預覽從來沒有畫過
需求層級的流程圖**（Markdown / HTML / DOCX 三種都有），以及
**個人覆寫設定檔會讓改設定完全沒有效果**（`--reset-config` ＋ selftest 印來源）。

### 2026-08-31 這一輪做了什麼（UI 可讀性與版面）

使用者回報「三窗格讓中間的 URD 不易閱讀」，往下追出一整串**不會拋錯**的
問題。全部已修並在開發機驗證，PR：`ui/readability-and-layout`。

| 修了什麼 | 一句話根因 |
|---|---|
| 內文行距 | **QSS 沒有 `line-height`**，設計 token 寫著 1.65 但畫出來是 1.15（§6.1） |
| 行寬 | 中欄無條件吃滿寬度，1897px 下一行 80 個全形字（§6.4） |
| 垂直 chrome | 三條堆疊的 chrome 佔 1280×800 的 25%，併成兩條後剩 15%（§6.7） |
| 點文字沒反應 | 可選取的 QLabel 吃掉滑鼠事件、不冒泡（§6.6） |
| 換章節版面跳 | 外欄寬度依章節切換 ＋ 捲軸出現／消失 ＋ Qt 預設 9px 邊距（§6.9） |
| Priority 下拉點不到 | QComboBox 的 minimumWidth 比容器大，箭頭被裁（§8） |
| 需求描述被列高裁掉 | QSS 的 `QTableWidget::item` padding 會把 cell widget 縮掉上下各 9px（§8） |
| 分頁列右半邊沒有線 | Fusion 的 QTabBar 基線只畫到分頁列寬度為止，統計條在它右邊（§8） |
| 灰底佔比太大 | 紙的寬度與文字的行寬綁在一起。分家之後灰底 32% → 15%（§6.5b） |
| 每一節寬度不一 | 需求清單曾經全寬溢出。改成七節同寬，表格的固定欄跟著收窄（§6.5b） |

**基準螢幕：1920×1080、縮放 1.0**（使用者的實際環境）。所有版面數字都是
在那個尺寸下量的；`tools/uitest_readability.py` 與 `tools/uitest_priority.py`
也用它，`tools/uitest_scale.py` 刻意用 1440×900 量相反方向的失敗。

新增兩支驗收工具：`tools/uitest_readability.py`、`tools/uitest_priority.py`。
**每一項新檢查都做過負向控制**（改回舊行為會叫）—— 這幾類 bug 的共同點是
不拋錯，沒有負向控制的驗收工具等於沒有驗收。

### 已驗證 vs 未驗證（**這一段最重要，不要搞混**）

**已在開發機實際跑過**：`--provider mock` 全流程、四個分頁、六種匯出、
流程圖編輯器、參考附件的七種格式（含使用者機器上的真實 xlsx / pptx / pdf / docx）、
四個縮放級距、個資遮罩的反向驗證。

**已在公司環境跑過（2026-09-02，真實 t-Genie）**：`--selftest` 全綠、
一份短逐字稿走完八個步驟（約 20 分鐘）、同一份跑兩次 Coverage 59 vs 60
（本地計算，差異來自兩次生成的 URD 不同，不是評分不穩）。
**`ai/tgenie.py` 因此不再是「完全沒被驗證過」** —— 送出、完成判定、
模型選擇、SSO session 都真的動過了。

**仍然沒被驗證過**：

1. **`--cleanup` 的刪除路徑**。探測數字全對（「標題含標記者」＝「可定位的列數」）
   但一個都沒刪掉。已改成每步驗證＋失敗時印出該改哪個偏移量（§5.5），
   **但正確的數值只有在公司量得到**。
2. **這一輪所有的修復**。連線當機、Mermaid 方言、PDF 圖片、自動進工作台
   四項都只在開發機驗過（含負向控制）；真實 AI 產出的 Mermaid 會不會又出現
   沒見過的方言，要跑過才知道 —— 現在至少會 log 一則 warn 告訴你。
3. `p1_extract_doc.md` 的「痛點與需求一律留空陣列」。本地有
   `_strip_doc_wants()` 把關（§4.1b），但**AI 聽不聽話還沒看過 response**。
4. `p3b_narrative.md` 的流程圖六條規則。起訖節點本地一定會補，
   **但「AI 自己畫了沒有、名字取得好不好」只能看 response**；
   log 出現「流程圖補上 N 個起訖節點」就代表 AI 沒自己畫。
5. Teams 逐字稿的 `<v Speaker>` 解析只在合成樣本上驗過。
6. **Windows 打包**（§10 第 1 項，beta 唯一阻塞項）。

### 下一步

**唯一擋住 beta 的是 §10 第 1 項：Windows 打包實測**，而且現在多了 `pypdf`
這個新相依（已加進 `.spec` 的 hiddenimports，但沒在乾淨機器驗過）。
那件事只能在公司環境做。其餘待辦見 §10，沒有一項是阻塞的。

**進公司時帶三件事回來**（都只有使用者拿得到，比繼續猜有價值得多）：

1. `--cleanup` 失敗時 log 裡那一段 `dx=...` 的清單 —— 有了它就能一次定案。
2. 一份真實長度的逐字稿跑出來的 URD。目前所有版面數字都是拿 mock 的
   **6 條需求**量的，真實 URD 可能 20 條，捲動與列高是完全不同的問題。
3. 真實（或去識別化）的 Teams `.vtt` 匯出檔。

視覺取捨已全數定案並實作（白色頁面、需求清單兩行摘要），見 §6.5b。

---

## 0.2 開發原則與驗收用語

> 這一節（連同 §1 的鐵則）另有一份濃縮版在 `urd_studio/CLAUDE.md`，
> 隨 repo 散佈，讓直接在 repo 裡開工的代理立刻拿到取捨順序與用語紀律。
>
> **這份檔案設計上原本是由 repo 外層的 `../CLAUDE.md` 用
> `tools/sync_context.py` 同步下來的**（那份才是原本定義的權威來源，
> 改完跑那支腳本同步）。但外層檔案不在 `urd_studio` 這個 git repo 裡，
> 永遠不會被 commit——**2026-09-04 起實務上改成直接編輯這份檔案與
> `urd_studio/CLAUDE.md`**，不再經過外層檔案與同步腳本。這也是為什麼
> `selfcheck.py` 的「文件同步」契約會**持續顯示 NG**：它比對的是外層
> 檔案有沒有跟這份同步，而外層檔案從那之後就不會再更新了。這是已知、
> 刻意的例外，不代表驗收沒過。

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
QT_QPA_PLATFORM=offscreen python tools/shoot.py            # UI 改動後（14 張）
python tools/uitest_scale.py                               # 動到版面／間距／字級後
QT_QPA_PLATFORM=offscreen python tools/uitest_notes.py     # 動到 Note 相關程式後
python tools/uitest_flow.py                                # 動到 core/mermaid.py 或流程圖 UI 後
python tools/uitest_attachment.py                          # 動到 pii / attachment / 任何遮罩規則後
python tools/uitest_analysis.py                            # 動到品質評分／訪談大綱後
python tools/uitest_readability.py                         # 動到內文字級／行距／行寬後
python tools/uitest_priority.py                            # 動到優先級控制項／需求清單欄寬後
QT_QPA_PLATFORM=offscreen python tools/uitest_editing.py   # 動到編輯／確認控制項、Note、匯出選項後
python tools/uitest_cleanup.py                             # 動到對話清理的落點計算後
QT_QPA_PLATFORM=offscreen python tools/uitest_sources.py   # 動到來源／輪次／追問表／專案檔存讀
```

**`uitest_scale.py` 與 `uitest_readability.py` 千萬不要加
`QT_QPA_PLATFORM=offscreen`。** 它們刻意走真實平台外掛，因為 offscreen 在多數
機器上一個字型都沒有，QFontMetrics 會全部失真，「文字放不放得下」「一行幾個字」
這兩整類 bug 就完全量不到（實測踩過，見 §8）。
前者開 1440x900、後者開 1920x1080：**量的是相反方向的失敗** ——
放不下是窄視窗才會踩到的，一行 80 個字讀不下去是寬視窗才會踩到的。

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

   **唯一的例外是 `runs/`**（2026-09-02 使用者要求）：它預設放在
   `program_dir()`（開發時是 repo 根目錄、打包後是 exe 所在目錄，
   **不是 `_MEIPASS`** —— 那是重開就消失的暫存目錄）。理由是使用者要看
   執行紀錄的時候人就在那個資料夾裡。但鐵則的理由仍然成立，所以
   `runs_dir()` 會**實際寫一個測試檔**確認寫得進去，寫不進去就自動退回
   `user_dir()`（不要用 `os.access`，它在 Windows 上對 ACL 判斷不準）。
   `workspace`、`config`、`.browser_profile` 一律不搬。
9. **UI 顏色一律從 `ui/theme.py` 取，不得在 widget 內寫死色碼**。
10. **QLabel 繼承自 QFrame**。widget-level 的 `setStyleSheet("QFrame { ... }")`
    會外洩到所有子 QLabel（畫出邊框與底色）。→ 一律用 objectName 限定選擇器
    （`QFrame#Card`、`QFrame#EvCard`…），**並且**在同一段樣式後追加
    `QFrame#X QLabel { background: transparent; border: none; }`。見 §8。
11. **切換版面時用 `setParent(None)` 移除舊 widget，不要只用 `deleteLater()`**。
    deleteLater 要等事件迴圈，中間會出現疊字。
12. **不引入 PyQtWebEngine**。理由與替代方案見 §7。
14. **絕對不要在一個 widget 自己的事件處理途中，做會導致它被銷毀的事。**
    這是這個專案**發生最多次**的當機（四次，每次換一個地方）：

    | 哪裡 | 怎麼死的 |
    |---|---|
    | 流程圖 `NodeItem.mousePressEvent` | emit -> 接收端 `rebuild()` -> `scene.clear()` 砍掉 self |
    | 優先級下拉的 `activated` | commit -> `hide()` 那顆 QComboBox（而它的彈出視窗還在關） |
    | 優先級 `_show_read_only()` | 彈出清單還開著就 hide -> 滑鼠 grab 留在看不見的視窗上，**整個程式沒反應** |
    | 需求清單 `cellDoubleClicked` | emit -> 接收端 `show_section()` 重建章節 -> 砍掉整張表 |

    症狀有兩種：`RuntimeError: wrapped C/C++ object ... has been deleted`
    直接讓行程結束（**Python 的 try/except 攔不到**，它是從 C++ 呼叫回來的
    虛擬函式裡拋的），或者更難查的「程式還活著但收不到任何輸入」。

    **做法一律相同：把通知延到事件迴圈的下一輪**
    （`QTimer.singleShot(0, ...)`，見 `FlowScene.defer()`、
    `PriorityEditor._defer()`、`RequirementTable._on_double_click()`）。
    延後之後，滑鼠事件已經完整結束，重建才發生。
    順帶：**藏一個有彈出視窗的控制項之前，先 `hidePopup()`。**

13. **一份 URD = 一次執行 = 一組自足的證據集。** 所有輸入在該次執行內被
    完整讀入並落盤，**不跨執行保留、不建索引、不檢索**。讓工具變成系統的不是
    入口數量，是跨次執行的狀態累積。判準與例外見 §11.3。
---
 
## 2. 檔案地圖
 
```
main.py                 進入點；--provider mock|tgenie，--selftest / --report / --cleanup / --reset-config
core/
  schema.py             資料模型 + SECTIONS 規格（權威定義，UI 由此驅動渲染）
  transcript.py         txt/vtt/docx 解析、行號、chunk、PII 遮罩
  attachment.py         參考附件解析（txt/md/csv/docx/xlsx/pptx/pdf）（§11.5）
  pii.py                遮罩規則。逐字稿與附件共用，附件多一層「依欄位標題整欄遮罩」
  glossary.py           專有名詞校正：詞表、AI 候選詞守門、自我累積
  priority.py           優先級詞彙表與本地 rank 推導
  aspect.py             訪談面向詞彙表；欄位 -> 面向的本地對照（§4.5a）
  search.py             全域尋找（**只找不取代**，§11.9）
  qa.py                 回填的追問表：解析、Q-ID 對欄位、closure 計數（§11.10）
  evidence.py           引文本地驗證（exact / nearby / unverified）
  mermaid.py            流程圖：Mermaid 解析 / 序列化 / 自動排版（§7.1）
  completeness.py       本地決定性完整度統計；`confirmation_needed_stats()`
                        算「AI 推導／僅文件佐證」裡複核了多少（§0.1 2026-09-04）
  project.py            .urdproj 讀寫、app_dir / workspace / runs；
                        `prune_runs()` 只保留最近 N 次執行紀錄（§0.1 2026-09-04）
  intake.py             Intake Form 資料模型 + 讀寫 + `build_urd_seed()`
                        單向橋樑（§0.1 2026-09-04，新增）
  version.py            版本戳記（每份診斷輸出的第一行）
ai/
  contract.py           哨兵 JSON 契約 + parse + repair
  provider.py           AIProvider 抽象、MockProvider、build() 工廠
  tgenie.py             Playwright 版 t-Genie driver（真實實作）
  mockdata.py           離線假資料，與 samples/sample_transcript.txt 行號對齊
  engine.py             PipelineWorker（QObject + signals），P0–P4 編排
  prompts/*.md          八份提示詞模板（可獨立改版，不必動程式）
                        含 p1_extract_doc.md：附件專用，**禁止產出痛點與需求**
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
  w_export.py           格式選擇 / 選項 / 即時預覽 / 在瀏覽器中開啟；
                        匯出前的複核守門（§0.1 2026-09-04）
  w_find.py             全域尋找對話框（Ctrl+F）
  w_intake.py           Intake Form 填單頁（§0.1 2026-09-04，新增）
  widgets/common.py     Pill / NumberBadge / ScoreRing / MiniBar / ProgressDot 等
  widgets/priority_editor.py  可編輯的優先級下拉
  widgets/note_card.py  人工補充卡片（NoteCard / NotesSection）
  widgets/flow_canvas.py  流程圖畫布：NodeItem / EdgeItem / FlowView / 匯出用渲染
  widgets/flow_editor.py  流程圖編輯器對話框（§7.1）
export/
  render.py             to_markdown / to_html / to_qt_preview / to_outline_markdown
  flow_image.py         Mermaid → PNG / data URI，失敗一律靜默降級
  docx_writer.py        python-docx 實作
  pdf_writer.py         QTextDocument + QPrinter
  intake_render.py      Intake Form 匯出（v1 只有 Markdown，§0.1 2026-09-04，新增）
config/
  tgenie_profile.json   t-Genie selector 與逾時設定（外置）
  priority_scheme.json  優先級詞彙表（label / rank / aliases）
  glossary.json         專有名詞校正表（會被程式寫入，隨使用累積）
  intake_scope.json     Intake Form 的 Scope 勾選清單（§0.1 2026-09-04，新增）
  intake_pain_point.json Intake Form 的 Pain-Point 勾選清單（§0.1 2026-09-04，新增）
tools/
  shoot.py              離屏截圖驗收（13 張）
  selfcheck.py          原始碼自我檢查（496 項，含九項跨檔案契約檢查）
  uitest_notes.py       離屏 widget 測試（Note 的狀態管理）
  uitest_scale.py       四個縮放級距的裁切驗收（走真實平台，見 §9）
  uitest_flow.py        流程圖往返 / 編輯操作 / 匯出圖片驗收
  uitest_attachment.py  附件：遮罩 / 來源分流 / 完整度降級 / 匯出標示
  uitest_analysis.py    品質評分：本地 coverage / 扣分可追溯 / 畫面＝匯出
  uitest_readability.py 內文：行距真的存在 / 行寬有上限 / 沒被裁掉 / 點得到
  uitest_priority.py    優先級下拉：點得到 / 打得開 / 選得中 / 退得回
  uitest_editing.py     按鈕有沒有接線 / 確認退不退得回 / 補充標題 / 檔名
  uitest_cleanup.py     對話清理的落點計算（純函式，不需要連 t-Genie）
  uitest_sources.py     證據集自足性 / 多份逐字稿與輪次 / 回填的追問表（§11.10）
  sync_context.py       把外層 CLAUDE.md 同步成 AI_CONTEXT（剝除 LOCAL-ONLY）
  report.py             把一次執行壓成可貼上的診斷報告
docs/
  使用說明.md            給 beta 使用者
  打包指南.md            給維護者
  公司環境驗收清單.md    **開發機驗不到、只能在公司做的項目**（§9）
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

### 3.6 Source：一則佐證來自哪一份輸入

```python
Source = {id, kind, title}        # id: T1（訪談）/ D1、D2…（參考附件）
Evidence.source_id                # 預設 "T1"，舊的 .urdproj 直接相容
```

行號自帶來源前綴（附件是 `D1-0042`），而 **`resolve_source()` 讓行號優先於
`source_id`**：行號是 AI 真的拿去指某一行的東西，`source_id` 只是附帶欄位，
實測它常漏填或填錯（§4.3）。UI、匯出、驗證都必須走這同一個函式。

**`Evidence` 一律用具名參數建構。** `source_id` 是第一個欄位，
用位置參數會整排錯位（`quote` 變成 `speaker`）而且不拋錯 —— 見 §8。
 
### 3.3a 一個需求，一個編輯的地方

需求的每個欄位只有一個可以改它的地方，**不要讓同一個東西在兩處都能編輯** ——
兩份真相遲早會不一致，而使用者會分不清哪一份才算數。

| 欄位 | 在哪裡改 |
|---|---|
| `expected_completion_date` | **需求清單就地雙擊**。提示詞明文禁止 AI 推測日期，所以那一格永遠是空的，而它是使用者一定會填的東西 —— 為了一個日期跳到別的章節是多餘的 |
| `id` | **不能改**。它是這份文件對外溝通的鍵，改掉會讓所有引用它的地方對不上 |
| 其他欄位的**雙擊** | 跳到 Requirement Detail。**但跳轉必須延後送出**（鐵則 14）—— 接收端會重建整個章節，當場 emit 等於在表格自己的滑鼠事件裡把它砍掉 |
| 其餘全部 | **Requirement Detail** 的「編輯」。含 `item` / `description` / `scenario_description` 與七個清單 |

2026-09-02 之前 `item` 與 `description` **沒有任何地方改得動**：清單整張唯讀，
細節卡片也只編情境與清單。使用者於是完全改不了需求的名字。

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

**`Note` 有 `title` 與 `text` 兩層，跟 URD 欄位一樣。** 一個章節底下
常常有三四則補充（量測方式、例外情況、跟 IT 確認過的結論…），
沒有標題的話它們在畫面上會糊成一片，匯出的文件也讀不出結構。
`title` 是後加的欄位，舊的 `.urdproj` 讀回來是空字串，只是不顯示標題那一列。

**空的判準走 `Note.is_empty()`（標題與內容都空才算空）**，不要只看
`text` —— 使用者常常先打標題再想內容，只看 text 的話
`prune_empty_notes()` 會把他剛打的標題整筆刪掉。
 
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
| 2 | `ST_EXTRACT` | Extract | N（逐字稿 chunk）＋ M（附件 chunk） | map：每 chunk 擷取 atomic facts，強制帶 `line_ref`。**附件走另一份提示詞** `p1_extract_doc`（見下）。結束後跑本地 evidence 驗證（多來源） |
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
### 4.1b 參考附件（P1b）—— 文件不得產出需求

附件走 `ai/prompts/p1_extract_doc.md`，與逐字稿的提示詞**刻意分開**：

> **這是一份文件，不是一場訪談。** 文件告訴你「流程現在長什麼樣」，
> 不告訴你「誰覺得哪裡不好、誰想要改成什麼」。

所以那份提示詞明文要求 `pain_points` 與 `to_be_wants` **一律留空陣列**。
擷取不到痛點是正確結果 —— 硬掰出來的痛點會變成一條沒有人要求過的需求，
而它會掛著綠色的 `Extracted` 標籤，比留白有害得多。

**但提示詞不是保證。** §4.3 整張表都在講「不要假設模型會遵守提示詞」，
所以 `engine._strip_doc_wants()` 在本地把這兩個 key 清空，並在 AI 違規時
log 一則 warn（那是我們唯一會發現「模型開始不聽話」的管道）。
丟掉兩個 key 是純本地運算，沒有理由交給 AI 自律 —— 這就是鐵則 6。
**兩層防護缺一不可**，`tools/uitest_attachment.py` 兩層都驗。

驗證與逐字稿走**完全相同**的邏輯（`verify_all` 只是按 `source_id` 分流），
刻意不為附件另寫一套：兩套驗證邏輯遲早會不一致，而不一致的那天沒有人會發現。

### 4.2 Evidence 本地驗證（`core/evidence.py`）
 
AI 宣稱某句話出自 L0015 這件事**必須在本地驗證**，理由同 completeness：
使用者一旦發現引文對不上原文，整份 URD 的可信度就歸零，而這是字串比對
百分之百查得出來的。P1 結束後、P2 收斂前執行，避免錯誤沿 pipeline 傳遞。
 
| 狀態 | 判定 | 動作 |
|---|---|---|
| `exact` | 引文（剝除標點空白後）出現在該行 | 通過 |
| `nearby` | 出現在鄰近 ±3 行，或全文唯一命中 | **自動修正 line_ref** |
| `split` | 引文橫跨連續兩行 | **自動拆成兩則各自成立的 evidence** |
| `unverified` | 找不到 | 保留內容但 `Evidence.verified = False`。**UI 把這一組排到最後、加一條「以下不是佐證」的分隔線，行號也改印成「AI 宣稱 L0016」** —— 混在證據裡就是在暗示它們是同一種東西，而直接印行號等於說「內容就在那一行」，點過去發現不是，使用者會連帶不信任其他真的對得上的佐證（2026-09-02 問了兩次）|
 
- 比對前剝除所有標點與空白：逐字稿的標點是語音辨識產物，位置本來就不準，
  不該因此判定引文造假。
- `speaker` 一律改以逐字稿為準，不採信 AI（實測 AI 會填 `"missing"` 這種字串）。
- 比對前也剝除語助詞（呃嗯欸…）。AI 抄寫時經常自動略過它們，實測是未驗證的主因之一。
- **AI 會繞過禁令**：禁了刪節號之後，它改成把兩行「無縫拼接」成一句。
  提示詞已補上三個錯誤示範，`split_across_lines()` 則負責把這類引文自動拆開 ——
  內容是對的、只是格式違規，直接標成未驗證會浪費掉一則有效佐證。
### 4.2a 對不回原文的引文：**不是佐證，就不要放在佐證裡**

使用者為這件事問了三次。前兩次我都在改措辭 —— 先加標籤「未對回原文」、
再改成「查無此句」、再分組、再貼原文。第三次他說「非常奇怪」，
而那個疑問本身就是答案：

> **東西放在標題寫著「佐證」的面板裡，無論加什麼標籤，都還是在說它是佐證。**

所以現在的規則是位置，不是措辭：

| 在哪裡 | 放什麼 |
|---|---|
| 佐證面板 | **只有 `verified=True` 的引文。** 沒有例外 |
| 欄位卡片的標題列 | 琥珀色 pill「N 則引用查無此句」—— 使用者要判斷的是「這一欄能不能用」，那才是他要的訊號 |
| 佐證面板頂端一行字 | 「AI 另外引用了 N 句話，但在逐字稿裡找不到，已不列為佐證」＋一顆「查看」 |
| 「查看」展開的對話框 | AI 引用了什麼、它標註那一行的**原文**是什麼，兩者並排讓人自己比對 |

`core/evidence.py` 的 `cited()` / `unverified()` 是唯一的分界入口，
UI 與四種匯出都走它 —— 各自過濾遲早會不一致。

**匯出比畫面更嚴重。** 收到 URD 的人**沒有工具可以查證**，看到一段標著
`L0016` 的引文就會當成真的。而舊版的 Markdown 甚至連「未能對回原文」的
標記都沒有 —— 那不是標示不清，那是給了假的出處。四種格式現在一律只印
真的佐證，被排除的改成一行警訊。

**不刪掉那些內容**：它們是 AI 寫出該欄位的依據，使用者有權知道它站不住腳
（鐵則 5）。但它的位置是「這個欄位的品質警訊」，不是「這個欄位的佐證」。

至於措辭，順帶記錄結論：不要寫「AI 藉由 L0016 推論」（宣稱了一個驗證不了的
因果關係，它也可能連行號都記錯），也不要寫「AI 推論」（`inferred` 是
`Field.source` 的專有值，會讓兩套詞彙互相污染）。寫「AI 標註 L0016」，
然後把那一行的原文貼在旁邊。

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
| **表格欄位回成「每列一個物件」而不是提示詞寫的 `[[…]]`** | `schema.coerce_value()` 在本地收斂成 `list[list[str]]`。**2026-09-14 公司實測踩到，User Roles 那一節直接打不開**（`row[c]` -> `KeyError: 0`），Business KPI 與 Glossary 是同一個病 |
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
 
### 4.5 品質評分：哪一項該問 AI，哪一項不該

AI Analysis 分頁上有四個數字，但**它們的可信度不同，畫面必須講出這件事**。

| 子項 | 誰算 | 為什麼 |
|---|---|---|
| `coverage` | **本地**（`completeness.local_coverage()`） | 見下 |
| `specificity` / `quantification` / `to_be_clarity` | AI | 質性判斷，本地算不出來 |

Coverage 本來是 AI 評的，三個具體壞處讓它非搬回本地不可：

1. **不可重現。** 它就顯示在 `n/n Sections Filled` 旁邊，而那個數字跑幾次都
   一樣。使用者第二天重跑看到分數變了，會連帶不信任旁邊所有統計。
2. **方向與鐵則 5 相反。** P4 拿到的是**生成後**的 URD，
   AI 在 P3 推導（`inferred`）補得越多，Coverage 看起來越高。
3. **與 completeness 用相反的規則。** `completeness` 明確把只有文件佐證的欄位
   排除在 filled 之外（§11.6），但 P4 完全不知道有這條規則 ——
   同一份 SOP 可以同時顯示「0/6 Sections Filled」與「Coverage 80」。

公式是**每個 Section 等權**的 `filled / total` 平均，不是所有欄位加總 ——
後者會讓需求條數壓過其他 Section，Coverage 變成「需求列了幾條」。

其餘設計：

- **`Suggestion.target_subscore`**：每則建議要說明自己在解釋哪一項的扣分。
  沒有它的話 MiniBar 顯示 68 分而旁邊沒有任何東西解釋那 32 分 ——
  一個全身都在做「每個結論都能點回出處」的工具，卻有四個追溯不了的裸數字。
  低於 `SCORE_GOOD`（80）而沒有任何建議掛上來時，engine **log 一則 warn**，
  UI 也照實寫「尚無建議解釋扣分」。不粉飾。
- **追問題數由缺口數決定，不由分數決定**（`question_quota`）。
  分數會飄，題數跟著飄的話那份大綱沒有人敢用。上限 12：一場訪談問得完
  8–12 題，丟 30 題等於什麼都沒給。
- **送進 P4 的摘要要標得出**「哪些欄位是空的」，不只是空了幾個。
  舊版只傳 `gap_count`，於是 AI 知道有 21 項缺口但不知道是哪些 —— 它看到
  【原始事實】裡有「10 分鐘判定時限」就給 quantification 高分並寫進 summary，
  而使用者打開 URD 看到 Business KPI 是空的。**兩句話都對，擺在一起卻像
  自相矛盾**（2026-09-02 使用者回報）。`_gap_digest()` 把本地算出來的缺口
  清單一起送過去，AI 才寫得出真正有用的那句話：「訪談問到了 10 分鐘判定
  時限，但它還沒有落進 Business KPI」。缺口本身仍然是本地決定性計算，
  這裡只是把結果告訴 AI，鐵則 6 不變。
- **送進 P4 的摘要要標得出來源**：`_urd_digest()` 每個項目標 `[doc-only]`、
  `_facts_digest()` 每段標 `[訪談]` / `[文件]`。不標的話 AI 分不出哪一則是人
  講的、哪一則是 SOP 寫的，一份沒有訪談的執行也能拿到高分。
- **截斷要留痕跡**（`_clip()`）。舊版直接 `[:limit]`，而 Requirement List 排在
  字串尾端 —— 需求一多就是第一個被切掉的，AI 於是在只看得到前半段的情況下
  評分，沒有任何訊號。現在 Requirement List 排最前面，被切到時 log 一則 warn。
- **沒有訪談時整張評分卡片收起來**，不是給一個很低的分數。
  「訪談品質 12 分」與「本次沒有訪談」是兩件事，前者是誤導（§11.6）。
- **畫面上的訪談大綱與 `to_outline_markdown()` 同一個結構**：一、本地算出的
  必問缺口；二、AI 建議追問。舊版畫面只列了第二層，螢幕顯示 6 題、
  按匯出拿到 27 項。

`ai/prompts/p4_review.md` 已明文要求 AI 不要回傳 `coverage`，但**提示詞不是保證**
（§4.3）：`_apply_review()` 一律用 `_LOCAL_SCORERS` 的值覆寫，差距 ≥ 20 分時 log
一則 warn。兩層防護缺一不可，`tools/uitest_analysis.py` 兩層都驗。

### 4.5a 訪談大綱的主軸是「面向」，不是 Section

`strategy` 與本地缺口都以**訪談面向**分組（業務／流程／權限／串接／
資料／非功能／其他），詞彙表外置在 `config/aspect_scheme.json`。

**為什麼是面向。** 使用者在會議室不是照 URD Section 問的 —— 他是照面向問：
先把業務目標問完、再問流程、再問權限。同一類一次問完，受訪者的思路才不會
被打斷。使用者自己指出的第二點同樣重要：**面向與 URD 欄位本來就對得起來**
（問「誰核准」就是在填 `roles`，問「一個月幾次」就是在填 `business_kpi`），
所以換主軸並不會失去「答案要填到哪裡」這個資訊 —— 每一題底下照樣標。

**分配的方式決定了它可不可信：**

* **本地缺口的面向是查表得到的**（`aspect.of_field()`：欄位 key -> 面向，
  對不到再退到 Section）。純字典查詢，同一份輸入跑幾次都一樣（鐵則 6）——
  使用者要拿這份大綱當議程用，順序每次都不一樣的話就沒有人敢用。
* **AI 只負責替它自己提的題目挑一個面向**，而且只能從清單裡挑。
  `aspect.normalize()` 收斂：認得 key、認得標籤、也認得少寫一個「與」的
  變體（實測 AI 會回「角色權限」而詞彙表寫的是「角色與權限」）。
  完全認不出來就落到 `other` —— 硬塞一個看起來合理的分類，比明講
  「這題我歸不了類」更糟。沒給 aspect 的話用 `section` 反推，
  而 **Section 要先從顯示標題換算回 key**（AI 回的是
  「Non-Functional Requirements」不是 `nfr`），不換算的話整組會靜默落到「其他」。

畫面與匯出走同一份結構，`tools/uitest_analysis.test_aspects` 兩邊都驗，
並且有一條「至少分成三個面向」—— 全部落到「其他」時其他每一條檢查都還會過，
但那等於沒有分組。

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
 
### 5.4 **不做模型選擇**（2026-09-02 整組移除）

程式**完全不去動 t-Genie 的模型**。`preferred_model`、
`model_button_keywords`、`model_button_max_width` 三個設定鍵，
以及 `_select_model()` / `_ensure_model()` / `_find_model_button()`
三個函式都已刪除。`selfcheck` 的「模型選擇必須維持移除」契約守著這件事
（用 AST，因為程式裡刻意留了一段墓碑註解說明它們去哪了）。

**兩個理由，第二個才是關鍵：**

1. **使用者要的是預設模型。** 曾經指定 `"Claude Opus 4.6"`，理由是長逐字稿、
   嚴格 JSON 契約、逐字精確引文都吃模型能力。使用者實際兩邊跑過之後選擇
   預設：產出品質沒有輸，而 Opus 一次完整 pipeline 要 **20 分鐘**。
   取捨順序是可用性 > UI/UX > 功能完整性 —— 一個每天要用的工具，
   二十分鐘的等待本身就是可用性問題。
2. **代價不在程式，在畫面。** 開新對話會整頁重載、模型被重設回預設，
   所以正確的實作必須在**每一次呼叫**都重選一次。一次分析七到十次呼叫，
   使用者就看著瀏覽器自己開七到十次模型選單 —— 那是很嚇人的畫面，
   而且它換來的東西我們並不想要。使用者的原話是「請移除」。

**要換模型的話在 t-Genie 網頁上自己選一次就好**：
`use_persistent_profile` 會把那個選擇留在 `.browser_profile` 裡。

> **不要把這套機制加回來。** 它很容易被好意加回去 —— 「指定強一點的模型，
> 產出品質應該會更好」聽起來完全合理，程式碼也只有五十行。
> 真要重新開放這個討論，請連同上面第 2 點一起解決（也就是先找到
> 「開新對話不會重設模型」的方法），不要只把程式加回來。

#### 個人覆寫檔會讓你改了設定卻沒有效果

移除模型選擇的過程中順手抓到的，**而且它適用於每一個設定鍵**：

`config/tgenie_profile.json` 改了之後程式行為完全沒變。因為個人覆寫檔
（`%LOCALAPPDATA%\URD Studio\config\`）在第一次執行時就被種下，
而載入是疊加式的 —— **個人檔說了算**。於是「我明明改了」與「程式沒變」
同時為真，而且沒有任何錯誤訊息。

**根本解法（2026-09-02 第三次踩到之後才做對）：三方合併。**
`core/project.py` 的 `seeded_user_config()` 現在會在種下個人檔的同時，
把「那一刻的隨程式散佈預設」另存一份快照（`.<name>.shipped`）。
之後每次啟動比對三方：

    個人檔的值 == 快照裡的值  ->  使用者沒動過，跟著我們的新預設更新
    個人檔的值 != 快照裡的值  ->  那是他自己改的，原樣保留
    個人檔沒有這個鍵          ->  新版新增的，直接補上

快照機制上線之前就存在的個人檔沒有基準可比，所以另有一張
`_LEGACY_DEFAULTS` 明確列出「曾經是預設、現在改掉了」的鍵與舊值。
**那是一次性的補丁，不是通用機制** —— 快照存下來之後就用不到了，
每一筆都要能回答「為什麼確定使用者沒改過」。

順帶的兩道解法也留著，缺一不可：

* `TGenieConfig.provenance()` 把兩層各自的值與來源印出來，
  `--selftest` 一定會印。看到「來自 個人覆寫 <- 這一份說了算」就知道原因。
* `python main.py --reset-config` 一鍵還原（舊檔備份成 `.bak`，不直接刪 ——
  裡面可能有使用者自己量過的 selector）。

**設定檔的載入必須是疊加式，不能「有個人覆寫就整份取代」。**
`%LOCALAPPDATA%\URD Studio\config\tgenie_profile.json` 是舊版留下的話，
新版程式加的鍵（例如 `stop_button`）會被舊檔的空字串蓋掉，而且完全不報錯
—— 只會讓完成判定安靜地退化成「只靠文字穩定」。
`TGenieConfig.load()` 因此是三層：dataclass 預設 → 隨程式散佈的預設 → 個人覆寫。
反過來，個人檔裡有而程式已經拿掉的鍵（例如舊的 `preferred_model`）
會被 `_overlay()` 的 `hasattr` 過濾掉，不會出事。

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

**每一步都要確認前一步真的成功，不准連續盲點。**
2026-09-02 公司實測的症狀是：探測數字全對（「標題含標記者」＝「可定位的列數」），
但一個都沒刪掉，而且**沒有任何線索**。三步全程盲點的話，失敗只會表現成
「已刪除 0 個」。現在的規則是：

* 點完 ⋮ 之後，`delete_menu` 與畫面上的 Delete **兩者都命中 0 就直接放棄這一列**
  （代表 ⋮ 根本沒點中，再往下點會落到別的地方，而刪除不可逆）。
* 點完 Delete 之後，**選單必須關掉**才准按確認鍵。還開著代表沒點中，
  這時候往 `x = right - 62` 盲點，落點可能在下一列對話上。
* **⋮ 與確認鍵都是先量再點，不用固定位移。** 2026-09-02 公司現場量到的
  數字說明了為什麼：同一列的 `bounding_box()` 在兩次呼叫之間回報寬度
  **287 與 295**（側欄捲軸出現／消失），於是 `right - 14` 一次算出 285、
  一次算出 293 —— 而 ⋮ 這顆按鈕的實際範圍是 `x=261..289`。
  **293 落在按鈕外面 4px 的空白處**，點下去畫面毫無反應，
  症狀就是「探測數字全對，卻一個都沒刪掉」。
  `pick_hotspots()` 只認 8–40px、且與該列同一水平線的元件（整列本身是
  287x36，會被排除），⋮ 取最右邊那一顆。落點計算抽成純函式，
  用現場那組座標寫成回歸測試（`tools/uitest_cleanup.py`）——
  **這是唯一能在開發機驗到的部分。**
* **✓ ✗ 是「就地換掉」原本那兩顆，不是額外冒出來的。** 這一點猜錯過一次：
  第一版去找「點完 Delete 之後新出現的位置」，而實測（第二次跑）圖示
  數量不變、位置只挪了 2–3px（`dx=[273,62,59,32,32]` -> `[273,60,57,34,31]`），
  於是「新出現」永遠是空的，退路又取了**整列**最左邊那一顆 —— 那是標題
  左邊的裝飾圖示（x=34），確認鍵就點到標題上去了。
  正解是把過濾做對：只看列的右端（後 40%），並把 `button` 與它內部的
  `svg`（中心差 2–3px）合併成一顆。這樣右端永遠穩定是兩顆，
  **⋮ 取最右邊、✓ 取最左邊**。第一顆沒生效時試另一顆 —— 兩顆都在同一個
  確認元件上（一個確認、一個取消），最壞只是取消掉這次刪除，
  而且不會點到這一列以外的任何地方。
* **`--cleanup` 一定要接 `on_log`。** `build_provider()` 不傳 `on_log` 的話，
  `AIProvider.on_log` 是一個 no-op lambda，於是 `_delete_one` 每一步的
  trace 與整段失敗診斷**全部被丟掉** —— 使用者看到的只有「已刪除 0 個」。
  2026-09-02 就是這樣白跑了一趟：程式其實知道原因，只是沒有地方講。
  （順帶把 `MockProvider` 的簽章也對齊，工廠的呼叫端不該分兩種寫法。）

  舊版盲點 `right - confirm_dx_from_right`（62px），而那個數字是某一次視窗寬度下量出來的 —— 側欄寬度、縮放或
  前端改版動一點它就落在空白處，而畫面上什麼都不會發生。
  `_row_hotspots()` 在滑鼠留在列上的情況下用 `bounding_box()` 量出列內
  真正的小圖示（✓ 在左、✗ 在右，取最左邊），量不到才退回固定位移。
  `bounding_box()` 不移動滑鼠，所以 hover 保得住 —— 會弄掉 hover 的是
  `page.evaluate` 與 `locator.click()`。
* **每一步都留一張截圖**（`user_dir()/cleanup_debug/<時間戳>/`）。
  座標偏移是網站與視窗尺寸的函數，而開發機連不到 t-Genie；靠文字描述
  來回猜要好幾趟，一張圖直接看得出 ⋮ 與 ✓ 在哪裡。
  `--cleanup` 刪不掉時會**自動打開那個資料夾**，因為埋在幾十行輸出
  中間的一行路徑沒有人會去翻。
* 失敗時呼叫 `_delete_diagnosis()`：印出刪除步驟的 trace，
  以及列內每一個可點元件「距離行右緣多少 px」—— 那正好就是
  `menu_dx_from_right` / `confirm_dx_from_right` 要填的值。
  它只在**已經放棄這一列之後**才跑，因為掃描 DOM 會破壞 hover 狀態。

**每刪一次也要驗證數量真的減少**，沒減少就停 —— 否則 selector 失準時會無限點擊。
每一輪都要**重新查詢**對話列：刪掉一列之後側欄會重排，舊的 locator handle
會指向錯的元素。

**`div.z-20.w-40` 偶爾不渲染。** 硬要求它出現（找不到就拋例外）會讓整批刪除
在第一列就中止 —— 實測症狀是「已刪除 0 個」外加 `RuntimeError: 刪除選單沒有出現`。
退到相對 ⋮ 的固定位移點擊即可，偏移量放在 `delete_menu_fallback_dx/dy`。
 
**側欄預設收合，收合時對話列不在 DOM 裡**，任何定位都會命中 0 個。
`_ensure_sidebar()` 先看對話列在不在，不在才點展開鈕
（`.sidebar-bt-lg` / `.sidebar-bt-sm`，是 `<div>` 不是 `<button>`）。
那顆是**切換**鈕，不能盲點，本來就展開的話會被關掉。
 
**`auto_delete_conversations` 現在預設 `true`（2026-09-02 使用者要求，
刪除路徑已在公司環境驗證可行）。** 一次分析建立七到十個對話，實測跑幾次
之後側欄 76 個對話裡有 63 個是本工具建立的 —— 那已經是在弄髒使用者自己的
工作環境。

**但只在成功結束時清（`engine._auto_cleanup()`）。** 原本不做自動清理的
理由仍然成立，只是它只適用於失敗的那一半：

* pipeline **失敗**時，那些對話是唯一能回頭看「AI 到底回了什麼」的地方，
  而那時候 `runs/` 裡可能連 response 都還沒落盤。**這個條件不能拿掉。**
* pipeline **成功**時刪掉不損失任何東西：每一次呼叫的 prompt 與 response
  都已經寫進 `runs/<ts>/`，那份才是我們真正拿來除錯的東西。

三個「絕不」（`tools/uitest_cleanup.test_auto_cleanup` 逐條驗，
而且每一條都做過負向控制）：

* **絕不中斷 pipeline。** URD 已經產好也存檔了，清不掉只是側欄髒一點 ——
  讓它把整條 pipeline 拖垮是完全不成比例的。所以整段包在 try/except 裡，
  失敗只 log 一則 warn。
* **絕不刪標題不以標記開頭的對話**（`cleanup_conversations` 保證）。
* **開關關著時絕不動手，而且要說出是哪一個檔案關的。** 個人覆寫檔會靜默
  蓋掉隨程式散佈的預設（§5.4 吃過一次虧），所以那則訊息會直接印出
  `%LOCALAPPDATA%` 的路徑並提示 `--reset-config`。

必須在 `provider.close()` **之前**呼叫：關掉之後任何 locator 都查不到東西。
它跟整條 pipeline 一樣跑在同一個 worker thread 上（鐵則 2）。

要關掉就把 `auto_delete_conversations` 改回 `false`。
 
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
 
### 6.0 分頁順序：URD 第一格，落點依有沒有訪談分流

順序固定 **URD / AI Analysis / Transcript / Export**。

**分頁順序是一種宣告** —— 第一格放什麼，等於告訴使用者這個工具是做什麼的。
AI Analysis 在第一格，它讀起來像評分器；URD 在第一格，才是這個工具真正在賣的
東西（§11.1）。舊版順序相反卻又硬跳到 index 1，等於設計上早就承認 URD 是主角，
只是版面沒跟上。

**落點不是固定的**：`_load_project()` 依 `doc.has_interview()` 決定 ——
有訪談落 URD，沒有訪談落 AI Analysis。沒有訪談時主產出是訪談大綱，
URD 只是一份 0/6 的草稿，落在草稿上會讓人以為那就是成果（§11.6）。

**絕對不要寫 `tabs.setCurrentIndex(數字)`**，一律 `setCurrentWidget(self.tab_x)`。
寫死索引的失效方式是這樣的：改了順序之後 UI 安靜地跳到別的分頁、
`tools/shoot.py` 把 URD 的畫面存成 `10_analysis.png`（離屏沒字型，目視看不出來）、
`tools/uitest_scale.py` 重複稽核同一頁再漏掉另一頁，然後**照樣印綠色通過**。
`selfcheck` 的「分頁順序與索引」契約檢查同時守這兩件事。

### 6.1 Design tokens（`ui/theme.py`，唯一來源）
 
背景 `#F8F9FA` / 表面 `#FFFFFF` / 邊框 `#E0E3E7` / 分隔 `#EEF0F2`；
文字 `#1F2328` `#5F6368` `#9AA0A6`；Primary `#1A73E8`（soft `#E8F0FE`）；
Extracted `#1E8E3E`、Inferred `#B06000`（accent `#F9AB00`）、Missing `#80868B`、
Error `#D93025`；圓角 8 / 6 / 999；間距階 4 / 8 / 12 / 16 / 24 / 32；
UI 字級 11 / 13 / 14 / 16 / 20 / 26；**內文另有一個 token `FS_READ` = 16**。
 
原則：層次靠**間距 + 背景明度差**（白卡片 `#FFFFFF` 疊在 `#F8F9FA` 上），
不用陰影、不用裝飾性 Unicode。**框線本身是訊號，不是裝飾** —— 見 §6.4。

#### 必須明確設定 QPalette（深色 Windows）

`main.py` 一定要 `app.setPalette(theme.palette())`。

Qt 的 Fusion style 是從**系統調色盤**取色的。使用者的 Windows 開深色模式時，
任何沒有被 QSS 明確蓋到的表面都會用系統的深色 —— 而 QSS 蓋不到的地方比
想像的多：**QComboBox 彈出的清單**（它是另一個 top-level 視窗）、
QMessageBox、QInputDialog、tooltip、右鍵選單、QFileDialog。

2026-09-02 使用者回報「優先級下拉選單是黑色的、選不到」，根因就是這個。
整個產品的視覺設計是一套淺色系統，沒有第二套；與其逐個 widget 補 QSS，
不如把調色盤一次釘死。色碼一律取自 `ui/theme.py` 的 token（鐵則 9）。

**每一個建立 QApplication 的地方都要設**，包括 `tools/` 底下的驗收工具 ——
不然它們量到的東西跟使用者看到的不一樣。
`tools/uitest_readability.py` 的 `audit_palette()` 守這一條，
負向控制是「塞一個深色系統調色盤」，會叫出九處。

#### 內文字級與 UI chrome 字級為什麼要分開

內文是要一句一句讀完的，chrome（按鈕、pill、表頭）是要一眼掃過的，
兩者的最佳字級本來就不同。共用同一個 token 的結果是「內文想大一點」會連
按鈕標籤一起放大，於是誰都不敢調 —— 這正是內文長期卡在 14px 的原因。
`FS_READ` 只給欄位內文、佐證引文與人工補充，chrome 維持 `FS_MD`。

#### 行高 1.65 —— **只有 rich text 有效，QSS 沒有 line-height**

`T.LH = 1.65` 曾經只寫在 `setStyleSheet("line-height:...")` 裡，
而 **Qt 的 widget stylesheet 根本沒有這個屬性，會被靜默忽略**。
實測（真實平台、同一段文字、同一個寬度）：

| 寫法 | 渲染高度 |
|---|---|
| 無樣式 | 65 |
| QSS `line-height:23px` | 65 ← **完全沒作用** |
| rich text `<div style="line-height:165%">` | 113 |

也就是說設計 token 寫著 1.65、這份文件寫著 1.65、程式碼也寫著 1.65，
實際畫出來的卻是字型預設的 1.15（中文字型），而且**沒有任何錯誤訊息、
離屏截圖也看不出來**（那邊沒有字型）。這是這個專案最典型的失敗形狀。

**唯一正確的寫法是 `ui/widgets/common.rich_body()`**，它把純文字包成帶
`line-height` 的 rich text（要自己做 HTML escape、換行轉 `<br>`）。
`tools/selfcheck.py` 的「行距不得寫進 QSS」契約用 **AST** 掃描 ——
只抓真的傳給 `setStyleSheet()` 的字串，註解裡的說明不算違規。
 
### 6.2 可編輯 vs 唯讀

唯讀 = 純文字，完全沒有輸入框外觀。按 `Edit` 才換成 QTextEdit 並出現 2px 藍色邊框。

#### 編輯框：字級與行高跟閱讀模式同源

所有 URD 內容的輸入框一律走 `ui/widgets/common.edit_box()`，
**不要自己 new 一個 QTextEdit**。

以前唯讀時走 `body_text()`（閱讀字級 16px ＋ 真行距 1.65），一按編輯就換成
吃全域 QSS 的 QTextEdit（14px、行距 1.15）—— **同一段文字在檢視與編輯之間
換兩種大小，而且變小的那個才是要打字的**。高度又是用寫死的 24px/行 算的，
比一行真正佔的高度（16 × 1.65 ≈ 26）還小，rows=4 的欄位實際只有三行多。

`edit_box()` 的三件事：字級 = `T.FS_READ`（同時寫進 QFont 與 QSS，
因為全域 `QWidget { font-size }` 會蓋掉只設 QFont 的情況）、
行距用 `QTextBlockFormat` 設在文件上（QSS 沒有 `line-height`，§6.1）、
高度 = 實際行高 × 行數，且**最少 `EDIT_MIN_ROWS`（5）行**。

#### 按鈕的兩條規則（2026-09-02 使用者回報後定案）

1. **編輯中只留一顆按鈕。** 舊版不管在不在編輯模式都同時顯示 `Confirm`
   與 `Edit`／`Done`，於是編輯時畫面上是「Confirm」和「Done」並排 ——
   使用者無從判斷哪一顆是存檔（實際上兩顆都不是：內容每打一個字就寫回去了）。
2. **確認是可以退回的開關，不是不可逆的提交。** 舊版按下 `Confirm` 之後
   按鈕永遠灰掉。單向的確認會讓人根本不敢按，而「已確認的比例」正是這個
   工具用來說服主管的東西之一。退回時回到「已編輯」或「AI 草稿」，
   看這一欄有沒有真的被人改過（`_touched`）—— 不記的話一按一退就會謊稱
   這欄被編輯過。

按鈕文字一律寫「按下去會發生什麼」（標為已確認／取消確認），不是「現在是
什麼狀態」，與 §6.5a 的佐證開關同一個原則。

`FieldCard` 與 `RequirementDetailCard` 用同一套，`tools/uitest_editing.py` 兩邊都驗。
`FieldCard._apply_border()` 決定卡片外框：編輯中藍色 / inferred 淡琥珀 /
confirmed 淡綠 / 其餘灰。
 
### 6.4 三欄版面：中欄不吃滿剩餘寬度

使用者回報「三窗格讓中間的 URD 閱讀不易」。量下來**問題不在窗格數**：

| 量到的 | 值 |
|---|---|
| 1897px 視窗下的欄位內文寬 | 約 1116px |
| 換算成全形字 | **約 80 字/行**（中文舒適區是 30–45） |
| 行距 | 字型預設約 1.15（設計值 1.65，見 §6.1） |

側欄（Outline 250 + Evidence 330）佔的從來不是「閱讀的空間」，
是「本來就不該給文字的空間」—— 閱讀欄只需要 ~700px。所以解法是給中欄
**行寬上限並置中**，而不是動窗格：

- `ui/widgets/common.reading_column(max_width)` 是共用元件。
  兩側 stretch 各 1、內容欄 stretch 100 —— 內容欄吃滿寬度**直到自己的
  `maximumWidth` 為止**，剩下的由兩側平分。用 stretch 而不是固定 spacer，
  視窗變窄時內容欄才會跟著縮而不是被擠出畫面。
- `T.READ_MAX`（760）給純欄位的章節；`T.READ_MAX_WIDE`（1100）給
  Requirement List / Detail 與 AI Analysis —— 那些版面有表格、流程圖、
  ScoreRing 與兩欄 grid，硬套 760 只會逼出橫向捲軸。
- 兩個值都走 `sp()`，**跟著縮放一起放大**。不然調到「最大」時每行字數
  反而變少，而使用者調大字級是想看得清楚，不是想每行只剩 28 個字。
- **行寬上限會隨側欄收合而放寬**（`URDTab.read_cap()`）。收起側欄是使用者
  明確的「我要更多空間」的手勢，1920 的螢幕上閱讀欄本來就卡在上限，
  畫面完全不回應的話那兩顆按鈕等於沒有作用 —— 使用者實際回報過這件事。

  | 狀態 | 行寬 | 每行字數 |
  |---|---|---|
  | 兩側都開 | `READ_MAX` 760 | 45（舒適區中段） |
  | 收起一側 | 830 | 50 |
  | 兩側都收 | `READ_MAX_ROOMY` 900 | 54（可接受範圍上緣） |

  **單調遞增**，所以「收起來一定會變寬」永遠成立。再寬就退回原本被抱怨的
  「一行 80 個字」了 —— 灰底不可能歸零，那是行寬上限的必然結果。

  判斷用 `isHidden()` **不是** `isVisible()`：後者會受祖先影響，只要 URD
  不是當前分頁，兩個側欄都會回報「看不見」，行寬就被誤判成「兩側都收起」。

**這是 max 不是 min。** 1280 的筆電上中欄本來就只有 ~600px，上限不會生效。

#### 左側色條顯示的是「來源」，而且每一張卡片都有

原本的設計是「有框 = 要看一眼」：只有 inferred／未經訪談確認／已確認／
編輯中才畫色條，其餘留白。立意沒錯，但**使用者讀到的不是那個意思** ——
他看到的是「有些有顏色有些沒有」，而 Inferred 的琥珀跟來源 pill 是同一個色，
於是自然讀成「來源色」，然後問「那 Extracted 的綠色呢？」（2026-09-02 回報）。

現在的規則是**結構一致、顏色帶意義**：

| 色條 | 意義 |
|---|---|
| 綠 | Extracted —— 逐字稿裡明確講過 |
| 琥珀 | Inferred —— AI 推導的，請過目 |
| 靛 | 只有參考文件佐證，未經訪談確認 |
| 灰 | 沒有資料 |
| 藍 | 正在編輯 |

**「已確認」不再用色條表示。** 那是另一個軸（誰看過），與來源無關；
它由 footer 的狀態文字與確認鍵負責，不跟來源搶同一個位置。

### 6.5 佐證面板可收合，而且在寬螢幕上會變寬

`SummaryBar` 右端的按鈕切換 Evidence 面板，偏好存在
`user_dir()/config/settings.json` 的 `evidence_collapsed`。

**寬度不是固定值。** 閱讀欄有行寬上限，所以視窗一大就一定會剩下空間 ——
實測 1911px、收起章節清單時，捲動區 1555px 而白底只有 760px，
**51% 是空的灰底**。那些空間給右欄比留白有用：佐證是 context 不是 measure，
它吃得下寬度，而 330px 的面板裡 14px 的引文一行只有 20 個字。

`URDTab._fit_side_panels()` 因此把多出來的寬度**分一半**給佐證面板
（`T.EVIDENCE_W` 330 → 最多 `T.EVIDENCE_W_MAX` 520），另一半留給閱讀欄兩側
的留白 —— 全部給右欄的話，閱讀欄會被擠到貼著左邊，看起來像沒對齊。
1911px 下灰底因此從 42% 降到 32%（章節展開）。

**白底不會因為收起側欄而變寬**，這是行寬上限的必然結果，不是 bug：
1920 的螢幕上閱讀欄早就卡在 760 的上限，收起章節清單只是把 250px 從側欄
換成留白。收合對 1280 的筆電才有意義（那裡閱讀欄是 604px，收起來會長到 760）。

### 6.5a 收合的其他細節

`SummaryBar` 右端的按鈕切換 Evidence 面板，偏好存在
`user_dir()/config/settings.json` 的 `evidence_collapsed`。

**預設一定是打開的。** 可追溯性是這個工具的核心價值（§11.1），把佐證藏起來
只能是使用者自己按下去的結果，不能是預設值。面板收起來時 `_focus_evidence()`
仍然記著最後選到的佐證，展開時直接畫出來 —— 不然使用者展開後看到一片空白，
會以為壞掉。

按鈕文字寫「按下去會發生什麼」（顯示佐證／隱藏佐證），不是「現在是什麼狀態」。
後者每次都要想一下，而這顆按鈕不值得使用者想。

### 6.5b 閱讀欄是一張白紙 —— **紙的寬度 ≠ 文字的行寬**

使用者兩次回報「灰色底空間佔比太大」。但白底不能無限變寬 —— 那就退回
「一行 80 個字」。**印刷頁早就解決過這個矛盾：頁面很寬，但版心有邊界。**

所以有兩個上限，兩個都跟著側欄收合放寬：

| | 兩側都開 | 收起一側 | 兩側都收 |
|---|---|---|---|
| `paper_cap()` 白紙 | 1120 | 1230 | 1340 |
| `read_cap()` 文字 | 760（45 字） | 830（50 字） | 900（54 字） |
| 差額 → 頁邊距（單側） | 180 | 200 | 220 |

1920×1080、兩側都開的實測：灰底從 **32% 降到 15%**，而每行字數不變。
兩側都收時 52% → 29%。

**七個章節的內容欄完全同寬，需求清單也在紙上**（曾經讓它全寬溢出，
結果是「每一頁比例都不一樣」）。表格的四個固定欄因此收窄
（`RequirementTable.COL_W`），否則需求描述欄會被擠掉；ID 欄不能低於 86px，
`REQ-01` 加上 QSS 的 item padding 就要那麼寬，再窄會被截成 `RE…`。

分頁器（上一節／下一節）移到**章節標題那一列的右端**：它是導覽不是內容，
不值得自己佔一列（原本連間距要 48px，而垂直是捲動閱讀的那一軸）。
它在七個章節之間的位置固定，`audit_alignment()` 守這一點 ——
但**不與標題比左緣**，它本來就是靠右的。

佐證面板同時收窄一半（330 → 260，上限 520 → 320）：引文通常只有一兩句，
省下來的寬度給白紙更有用。

#### 原本的說明（仍然有效）

行寬有上限之後，寬螢幕上一定會剩下灰底（1911px、兩側都收時 52%）。
那是算術必然，不是 bug —— 白底再寬就退回「一行 80 個字」。所以剩下的槓桿
是**視覺處理**：把閱讀欄畫成一張連續的白紙（`QWidget#Paper`），欄位不再是
各自漂浮的白卡片，改成細分隔線分段、狀態用**左側 3px 色條**。
灰底於是讀成 Google Docs 那種「桌面」，而不是空洞。

三件事跟著改：

- `FieldCard` / `RequirementDetailCard` 背景透明、不畫外框。三層盒子
  （紙裡的卡片裡的欄位）是上一版最被詬病的地方。
- **需求清單那一節不畫紙**（`paper=False`）：它的內容是紙外面的全寬表格，
  紙裡只剩標題，看起來會像一個裝著標題的小盒子。**但邊距照樣要留** ——
  否則章節標題的左緣會差一個 padding，破壞 §6.9 的對齊不變量。
- `paper_cap()` 與 `read_cap()` **分開**：前者是紙的寬度，後者是文字的
  行寬上限（紙比文字寬一個左右內距）。驗收工具要拿對的那一個來比，
  拿錯會永遠失敗。

### 6.6 可選取的內文不能吃掉點擊

「點欄位 → 右欄顯示佐證」是這個工具的核心互動，但它一直只有一半能用：
點卡片空白處正常，**點到文字就沒反應**。

根因是 Qt 的事件規則 —— `setTextInteractionFlags(TextSelectableByMouse)` 的
QLabel 會**接受**滑鼠事件並停止冒泡，`FieldCard.mouseReleaseEvent()` 根本
收不到。而文字佔了卡片絕大部分面積，也正是使用者會點的地方。

`ui/widgets/common.forward_text_clicks(root, on_click)` 在可選取的標籤上掛
event filter，規則有三條：

1. **一律回 `False`，不攔截。** 選字、雙擊選詞、右鍵選單都要照常運作，
   這裡只是「順便也通知卡片」。
2. **只掛在可選取的 QLabel 上。** 它們一定會吃掉事件，所以轉發不會與卡片
   自己的 `mouseReleaseEvent` 重複觸發；不可選取的標籤本來就會冒泡上去。
3. **按下與放開的距離超過 `CLICK_SLOP`（6px）就不算點擊。**
   否則想複製一段話，右欄會在放開的瞬間換掉內容。

重建內容之後（例如切換編輯模式）要再呼叫一次，函式本身是冪等的。
用到它的有三處：`FieldCard._build_body()`、`RequirementDetailCard.__init__()`、
以及 `EvidencePanel` 的每張引文卡片 —— 引文也是可選取的（使用者要複製原文）。

### 6.7 版面帳：垂直 chrome 才是稀缺資源

使用者問「outline 換到上方橫的一列會不會比較好」。量完之後答案是**不會**，
而且真正該省的是別的地方。

**改動前後（縮放標準、兩側都開）**

| | 1920×1080 | 1440×900 | 1280×800 |
|---|---|---|---|
| 垂直 chrome（改前：52 + 44 + 58 + 間距 46） | 200px = 18.5% | 200px = 22.2% | 200px = **25.0%** |
| 垂直 chrome（改後：52 + 44 + 間距 26） | 122px = 11.3% | 122px = 13.6% | 122px = 15.2% |
| 閱讀欄面積佔比（改前 → 改後） | 32.3% → 35.1% | 40.6% → 45.6% | 34.9% → 40.0% |

**為什麼 outline 不搬到上方**（兩個理由都量得出來）：

1. **橫排放不下。** 七個章節標題橫排（含序號、進度圓點、padding、間距）
   需要 **1377px**：1280 短少 129px；縮放「大」需 1584px，1440 放不下；
   「最大」需 2066px，連 1920 都放不下。屆時只能截字或加橫向捲軸。
2. **它是在有多餘的軸上省錢，卻在已經很缺的軸上花錢。**
   1920 下閱讀欄已經卡在 760 的上限、捲動區還空著 1100px —— 左欄那 250px
   是**免費的**，搬走一分閱讀寬度也拿不到，卻要付 ~50px 垂直。
   唯一真的能換到寬度的是 1280（604 → 760），而那正是橫排放不下的尺寸。

所以做的是三件別的事：

- **統計條併進分頁列**（`tabs.setCornerWidget(...)`）。三條堆疊的 chrome
  是典型的 layer cake，Linear / Notion / GitHub 都是一條。省 70px。
  meta（URD-ID / 廠區 / 日期）移到 TopBar 的標題 —— 那本來就是文件身分。
- **左欄可收合**，與佐證面板同一組開關。1280 上收起來閱讀欄 604 → 760
  （碰到上限），而且零永久成本。
- **margin 收一階**（S4 → S3）。

**分頁列因此變成整個 UI 最擠的一列**（四個分頁 + 四個統計 + 兩顆開關），
擠爆的症狀是 Qt 把分頁標題悄悄截斷、不報錯。所以：

- `SummaryBar.full_width()` **不用 `sizeHint()`** —— 那個值會跟著目前藏了
  什麼而變，拿它判斷「要不要藏」會在兩個狀態之間抖動。它直接加總，
  並無視可壓縮那組的可見狀態。
- 擠不下時 `set_compact()` **先丟三個來源計數**，`n/n Sections Filled`
  與兩顆開關永遠留著。
- 觸發時機是**監看 QTabWidget 自己的 Resize / Show**，不是只靠
  `MainWindow.resizeEvent`：工作台是 QStackedWidget 的一頁，視窗 resize 時
  它可能還沒被顯示過，那時量到的寬度是舊的 —— 於是 1920 的視窗也會判定成
  裝不下，統計被藏起來而且不會再回來（之後沒有 resize 了）。實測踩過。
- 目前的最小視窗寬度讓 `set_compact()` 不會被自動觸發，所以
  `tools/uitest_scale.py` 的 `audit_tabrow()` **直接呼叫它並確認真的變窄** ——
  否則它就是一段寫了但從來沒跑過的程式碼。

**左欄收合之後怎麼換章節**：章節標題上方的「上一節／下一節　n / N」
（`URDTab._pager()`）。它放在捲動內容裡而不是釘在上方 —— 釘住就變成新的
chrome，那正是這一輪要省掉的東西。

### 6.8 Processing 的總進度：依 AI 呼叫數，不依步驟數

八個步驟的份量差非常多：Extract 是 N 個 chunk、Requirement Detail 是
⌈需求數/3⌉ 批，其餘各一次。**照步驟算的進度條會在 25% 卡住半場**，
那比沒有進度條更讓人焦慮。呼叫數才是真正的工作單位。

總數在開跑前不可能算準（需求條數要等 P2 收斂完），所以 `engine._plan()`
分兩次修正：切完 chunk 時知道 Extract 的份量，收斂完需求時知道 Detail 的
批數。**只往上修，不往下** —— 進度條倒退會讓人以為程式出錯了。

**不顯示「預估剩餘時間」。** 每次呼叫的長短差很多（擷取一段 vs 產出整份
Review），算出來的 ETA 會一路跳動；一個會自己變來變去的剩餘時間，
比只說「AI 呼叫 7 / 12」更不可信。已經跑了多久是事實，照實說。

### 6.9 換章節時版面不可以位移

使用者按「下一節」，回報「URD 左上角的位置不一樣」。三個來源，全部不拋錯：

| 位移量 | 根因 | 解法 |
|---|---|---|
| **170px** | 外欄的 `maximumWidth` 依章節在 760 / 1100 之間切換，而欄是置中的 | 外欄**固定** `READ_MAX_WIDE`，永遠不改 |
| **5px** | 內容短的章節沒有垂直捲軸、長的有，viewport 差 10px，置中的欄各位移 5px | `ScrollBarAlwaysOn` + QSS 把 disabled 的捲軸畫成透明（等同 CSS 的 `scrollbar-gutter: stable`） |
| **5px** | `RequirementDetailCard` 的標題 QLabel 沒有 `wordWrap`，最小寬度就是整串文字（實測撐到 712px），縮放 1.5 時超過 viewport 逼出水平捲軸 | 標題 `setWordWrap(True)`。標題是內容不是 chrome，所以換行不是截斷 |
| **9px** | Qt 的 layout 預設有 9px 邊距，章節標題那個 `QVBoxLayout` 忘了清 | `setContentsMargins(0, 0, 0, 0)` |

版面因此變成兩層同軸置中：

- **外欄** `READ_MAX_WIDE`（1100），固定不動。
- **內欄** `READ_MAX`（760），由 `URDTab._narrow()` 建立。
  分頁器、章節標題、FieldCard、需求細節卡片、章節補充**全部走內欄**。

**整份 URD 只有一個東西用滿外欄：需求清單那張表格。** 它的固定欄就吃掉
426px，塞進 760 會把需求描述擠成一條，而列高是固定的（文字會被裁掉）。
「只有表格比較寬」很好理解；「有時候寬有時候窄」不好理解 —— 所以需求細節
的卡片跟著內欄走，不跟著表格走。

順帶兩件事跟著改：

- **需求細節從兩欄收成一欄。** 卡片改成 760 之後，兩欄每欄只剩 ~350px、
  一行 25 個全形字，低於中文的舒適區；收成一欄之後每行 45 字，
  與其他章節一致。順序照閱讀順序：誰做 → 前提 → 主流程 → 例外 → 驗收 → 資料。
- **條列的間距改成群組內緊（S1）、群組間鬆（S3）。** 內文已經有 1.65 行距，
  單行項目之間再加 12px，一份清單會看起來像好幾段各自獨立的文字
  （實測項目間距是字級的 2.8 倍）。

`tools/uitest_readability.py` 的 `audit_alignment()` 守這一整條：七個章節的
標題左緣必須完全一樣、分頁器／標題／卡片三者切齊、不可以有水平捲軸。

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
| Mermaid 流程圖顯示 | 內嵌 mermaid.min.js 唯讀渲染 | **自製 QGraphicsScene 編輯器**（§7.1，已實作）。不只能畫，還能讓人工調整 AI 產出的 to-be 流程 |

**決定性的理由不是體積，是 mermaid.js 只能唯讀。**
這條路一次解決三件事：URD 分頁把 as-is / to-be 畫出來、
PDF / DOCX / HTML 匯出內嵌流程圖、以及 **AI 產的 Mermaid 可被人工調整後再匯出** ——
最後這點是 mermaid.js 給不了的。編輯器已經做完，WebEngine 現在只會是第二套繪圖。

> 註：舊版文件寫「M4 移植前代的 `FlowEditorDialog` / `parse_mermaid()`」。
> **前代那些程式碼在這個 repo 裡不存在**（2026-08-30 全樹搜尋確認），
> 所以是從頭寫的。不要再去找那份「要移植的舊程式」。

**代價（若日後真要導入，先確認能接受）**：
exe 從約 80MB 膨脹到 250–350MB、多出 `QtWebEngineProcess.exe`（部分公司防毒會額外掃、
首次啟動變慢）、放在 UNC 網路路徑時 sandbox 偶爾起不來、mermaid.min.js 必須內嵌
（公司環境連不到 CDN）。

**唯一該回頭裝的情境**：URD 需要在應用程式內做**互動式 HTML 編輯**
（富文字編輯器、或嵌入公司 Wiki 的所見即所得）。純顯示、純渲染圖表都不值得。
 
### 7.1 流程圖編輯器：Mermaid 文字是唯一真相

**這個功能唯一的風險是「圖」與「文字」變成兩份各自可寫的資料。**
不同步不會拋錯，只會讓匯出的內容跟畫面上看到的不一樣 —— 對一個賣「可追溯」
的工具來說那是致命傷。所以整個設計圍繞一條約定：

> **canonical 永遠是 `Field.value` 裡的那串 Mermaid 文字。**
> 圖形編輯器是它的一個視圖，每一次改動都立刻 `dumps()` 回字串。

節點座標是 Mermaid 語法表達不了的東西，寫在 `%% urd-layout: A=0,0 B=260,0`
註解裡隨字串一起走。`%%` 是 Mermaid 規範的註解，GitHub 與 mermaid.js 都會忽略，
所以**匯出的 Markdown 仍然是標準 Mermaid**（`strip_layout()` 會再把它拿掉）。

因此：**不必新增 schema 欄位、舊的 `.urdproj` 直接相容、`export/` 的資料流不變。**

實作要點（改動前先看，每一條都有踩過的理由）：

| 主題 | 決定 |
|---|---|
| 方言容忍 | AI 寫得出來的 Mermaid 比想像的多樣：`A --> B --> C` 鏈式、`;` 分隔、省略方向、`[/…/]`／`{{…}}`／`>…]` 形狀、節點文字裡的 `<br/>`。**這些全部要吃下來**（`_split_statements` / `_split_chain` / `_WRAPS`）—— 少吃一種，那張圖就在匯出裡變成一段程式碼，而且不拋錯、沒有 log。2026-09-02 公司實測回報的「不是所有的流程圖都轉成圖片」就是這個 |
| 解析不了時 | `parse()` 回 `None`，**呼叫端一律退回純文字**。AI 偶爾會產 `subgraph`，那時候寧可讓人用文字改，也不能把看不懂的內容吃掉 —— 那是資料遺失 |
| 分層排版 | 流程圖幾乎一定有回邊（`D -- 否 --> B` 的重做迴圈）。先 DFS 找出回邊並在分層時忽略，否則最長路徑會無限遞迴 |
| 長鏈折行 | AI 產的 as-is 常是 9–12 個節點的長鏈，不折行會排成 2000px 寬的一直線。`WRAP_RANKS=4` 折成格狀，而且**蛇行**（偶數帶由左而右、奇數帶由右而左），折行處才會是短的垂直跳接而不是橫跨整張圖的對角線 |
| 已排好的位置 | `auto_layout()` 只動 `placed=False` 的節點。使用者拖過的位置不能因為多加一個節點就被打亂 —— 那會讓人不敢碰編輯器 |
| 連線繞行 | 直線會穿過第三個節點時改走弧線。判斷用**實際幾何**（`_bow_for`）而不是「是不是回邊」：使用者拖動之後，原本安全的直線也可能開始穿過別人 |
| 事件安全 | **絕對不要在 item 的滑鼠事件裡直接 emit 訊號。** 接收端做完事都會 `rebuild()`，而 rebuild 的第一步 `scene.clear()` 會 delete 掉正在處理那個事件的 item —— 控制權回到 Qt 就是 `RuntimeError: wrapped C/C++ object of type NodeItem has been deleted`，整個程式當場結束。一律走 `FlowScene.defer()`（`QTimer.singleShot(0)`），而且點擊在**放開**時才算數 |
| 互動方式 | 連線做成**模式**（按「連線」→ 點起點 → 點終點），不做拖曳端點。使用者是 HR，拖端點在觸控板上很難拉準，失敗時又沒有提示 |
| Undo | 用整份序列化的字串當快照。節點數不多（實測 8–12），比維護命令物件簡單，而且**不可能有漏記錄的操作** |
| 匯出 | Markdown 保留 Mermaid 原始碼（GitHub 會自己渲染）；HTML / DOCX / PDF 內嵌 PNG。PDF 走 `to_qt_preview`，實測 **QTextDocument 吃 data URI 的 `<img>`**，不必註冊 resource |
| 降級 | `export/flow_image.py` 的所有失敗都靜默回 None／空字串。`render.py` 會在沒有 GUI 的情境被呼叫（`tools/report.py`），畫不出來就退回原始碼。**降級可以，掉內容不行** |

驗收跑 `python tools/uitest_flow.py`：它會驗每一項編輯操作之後
「序列化回去再讀出來還是同一張圖」。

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
| 換了分頁順序之後 UI 停在錯的分頁、截圖檔名與內容對不上、縮放稽核漏掉一整頁（三者都不報錯） | `setCurrentIndex(1)` 這種字面索引，以及 `tools/` 裡各自寫死的 `TAB_* = 0, 1, 2, 3` | 一律 `setCurrentWidget(widget)`；selfcheck 加「分頁順序與索引」契約檢查 |
| 按下流程圖編輯器的「連線」就整個程式跳掉 | `NodeItem.mousePressEvent` 先 `emit` 再呼叫 `super()`；接收端 `_on_node_clicked` 會 `_reload_scene()` -> `scene.clear()` 把 `self` delete 掉，回到 `super().mousePressEvent(e)` 時底層物件已經不存在 | 訊號改由 `FlowScene.defer()` 延到事件迴圈下一輪送出，並改在 `mouseReleaseEvent` 判定（超過 `CLICK_SLOP` 當拖曳）。`tools/uitest_flow.test_link_mode` 走真實的 `QTest.mouseClick` —— 直接呼叫 `_on_node_clicked` 那條捷徑永遠重現不了這個 bug |
| 匯出裡有些流程圖是圖、有些是一段 Mermaid 程式碼 | `parse()` 不認得 AI 常寫的方言（`A --> B --> C`、`;` 結尾、省略方向、`[/…/]`），回 `None` 之後**匯出靜默退回原始碼**：不拋錯、沒有 log、畫面一切正常 | 解析器補上這些方言；`engine._normalize_flows()` 在解析失敗時 log 一則 warn 並列出是哪些欄位 —— 那是唯一會發現這件事的管道 |
| PDF 裡的流程圖被縱向拉長、右半邊被裁掉 | 兩個原因疊在一起：`<img>` 只給 `width` 時 **QTextDocument 用的是原圖的像素高度**（不是按比例縮放）；而 640 又比 A4 扣掉邊界後的約 500pt 寬 | `flow_image.png_sized()` 回傳實際像素尺寸，`_qt_flow()` 同時寫入 width 與 height，寬度上限由呼叫端給 —— `pdf_writer` 從 `printer.pageRect()` 算，畫面預覽用 `QT_FLOW_W` |
| PDF 與 Export 預覽少了需求層級的流程圖 | `to_qt_preview()` 的需求細節區塊根本沒有處理 `r.flow_mermaid`，而 Markdown / HTML / DOCX 三種都有 —— 典型的「四份輸出漏一份」 | 補上，並在 `uitest_flow` 數每一種格式的圖片數 |
| pipeline 跑完停在 Processing 頁，要再按一次才進工作台 | `_on_finished()` 只做了`set_ready()` 與 `_load_project()`，沒有換頁 | 自動 `_goto(PAGE_WORKBENCH)`；**但有分頁載入失敗時留在原地** —— 那些錯誤訊息只印在 Processing 的 log 裡，自動切走等於把唯一的線索藏起來 |
| 改了 `config/tgenie_profile.json` 但程式行為完全沒變 | 個人覆寫檔在第一次執行就被種到 `%LOCALAPPDATA%`，而載入是疊加式的：個人檔說了算。「我改了」與「沒生效」同時為真且無任何訊息 | `TGenieConfig.provenance()` 把兩層的值與來源印進 `--selftest`；`main.py --reset-config` 一鍵還原（備份 .bak）|
| `--selftest` 每次都在使用者眼前開一次模型選單 | 程式會把 t-Genie 切到指定模型，而開新對話會整頁重載、模型被重設，所以每一次呼叫都要重選一次（一次分析七到十次）| **整組移除**（§5.4）。`selfcheck` 加「模型選擇必須維持移除」契約，用 AST 掃描以免誤判墓碑註解 |
| 需求細節的 Confirm / Edit 按下去毫無反應 | 那兩顆按鈕是 `for txt in ("Confirm", "Edit")` 建出來的，**從來沒有接過任何 slot**；同一張卡片的 `changed` 也沒有接出去 | 全部接上，並新增 `tools/uitest_editing.py` 的通則檢查：工作台裡每一顆 QPushButton 的 `receivers(clicked)` 都必須 > 0 |
| 編輯欄位時畫面上同時有「Confirm」與「Done」，而且 Confirm 按了不能退 | 兩顆意義不同的按鈕並排；確認做成單向 | 編輯中只留一顆；確認改成可退回的開關（§6.2）|
| 使用者找不到 `runs` 資料夾 | 它在 `%LOCALAPPDATA%\URD Studio\`（鐵則 8），但沒有任何 UI 指得到那裡 | Processing 與 Export 兩頁各加一顆「開啟」按鈕；log 明講「不在程式目錄」|
| 專案檔叫 `URD-101454A5.urdproj`，使用者認不出哪份是哪份 | 檔名用了內部識別碼 | `Project.default_filename()` 改成 `URD_日期_專案名稱`，撞名時加序號**不覆蓋**舊檔 |
| AI Analysis 說「已取得關鍵量化數據」，但 URD 的 Business KPI 是空的 | P4 只拿到缺口的**數量**，不知道是哪些欄位空著，於是拿【原始事實】評分卻照著 URD 的口吻寫 | `_gap_digest()` 把缺口清單一起送進提示詞（§4.5）|
| 優先級下拉是一片黑、選不到；按幾次程式就跳掉 | 兩件事：(1) 使用者的 Windows 是深色模式，而程式**從來沒有設定 QPalette**，Fusion 於是沿用系統的深色 —— QSS 蓋不到彈出清單那個 top-level 視窗；(2) `activated` 的處理函式裡直接 `hide()` 那顆 QComboBox，等於在 `hidePopup()` 進行到一半時把它藏掉 | `app.setPalette(theme.palette())`（§6.1a）＋ 自己給一個 QListView 並明確寫死顏色 ＋ 收尾一律走 `_defer()` 延到事件迴圈下一輪 |
| 按下「編輯」之後字變小、框變窄 | 唯讀走 `body_text()`（16px / 1.65），編輯走吃全域 QSS 的 QTextEdit（14px / 1.15）；高度用寫死的 24px/行 算，比真正的行高還小 | 統一走 `common.edit_box()`（§6.2）|
| 側欄標題寫 OUTLINE / EVIDENCE，按鈕寫「隱藏章節」/「隱藏佐證」 | 同一個東西用了兩套詞 | 標題改用 `tr("章節")` / `tr("佐證")`。那兩個是我們自己的 UI 標籤，不是 URD 內容（URD 的章節名要維持英文）|
| 改了隨程式散佈的預設，使用者端完全沒有效果（**三次**）| 個人設定檔在第一次執行就被種下，而讀取是疊加式的 | `seeded_user_config()` 改成三方合併，另存一份「種下當時的預設」快照當基準（§5.4）|
| 優先級下拉點一點整個程式沒反應（**掛機不是當機**）| `_show_read_only()` 在彈出清單還開著的時候就 `hide()` 那顆 QComboBox。清單是一個會抓住滑鼠的彈出視窗，藏掉之後沒有人負責關它 —— grab 留在一個看不見的東西上，之後每一次點擊都被它吃掉。程式其實還活著，只是收不到任何輸入 | 藏之前先 `hidePopup()`；`_defer()` 也加上「清單開著就再等一輪」|
| 優先級打不進詞彙表以外的值 | 為了讓 107px 的儲存格好點，改成一點就`showPopup()` —— 但清單一開，鍵盤就歸清單管 | 清單最後加一個 `自訂…` 項目：選它就關掉清單、游標進輸入框、全選現有文字 |
| 需求的標題與描述沒有任何地方改得動 | 清單整張 `NoEditTriggers`，細節卡片也只編情境與七個清單 | 完成日在清單就地編輯，其餘進 Requirement Detail（§3.3a）|
| 改寫 `to_outline_markdown()` 時整段替換，連帶砍掉「已從文件掌握的現況」與「本次使用的來源」兩個章節 | 整段替換沒有逐條核對原本有什麼 | `uitest_attachment` 當場叫出三項 —— **這正是那些 uitest 存在的理由**：少兩個章節不會拋錯，匯出的檔案照樣產得出來 |
| 畫面上出現「但**在逐字稿裡找不到**，」這種帶星號的字 | QLabel 與 tooltip 都不吃 Markdown，兩個星號會原樣印出來。tooltip 吃的是 HTML、QLabel 要 `setTextFormat(RichText)` | **畫面字串一律不用強調語法**（要強調就寫成獨立的一句）；selfcheck 加「畫面字串不得含 Markdown」契約 —— 這種錯誤不拋例外，離屏截圖也看不出來（那邊沒有字型）|
| 匯出的 Markdown 把對不回原文的引文跟真的引文排在一起，**連標記都沒有** | 匯出直接印 `f.evidence` 整串 | 四種格式一律走 `evidence.cited()`（§4.2a）|
| 佐證全部對得上，面板卻顯示「這個欄位沒有任何站得住腳的佐證」 | 改寫 `show_evidence()` 時把無條件的 `hint.setVisible(False)` 一起弄丟了，上一個欄位的提示就留在畫面上 | 每次進來先關掉提示。殘留不拋錯，只是畫面在說謊 |
| 需求清單雙擊之後整個程式結束（exit 5，沒有任何輸出）| `cellDoubleClicked` 當場 emit `row_activated`，接收端 `show_section()` 重建章節 —— 等於在表格自己的滑鼠事件裡把它砍掉（鐵則 14）| 跳轉改用 `QTimer.singleShot(0, ...)`；**日期欄根本不跳**，那一格是唯一可以就地編輯的，跳走等於編不到 |
| 優先級選了「自訂…」卻打不了字，打了按 Enter 值又變回去 | `editingFinished` 在**清單彈出／關閉造成的失焦**時也會發，而那一發是延後送到的 —— 它會在使用者開始打字之前就把編輯器收掉並 commit 回舊值 | 不再接 `editingFinished`。只認 Enter，以及 `FocusOut` 且 `reason()` 不是 `PopupFocusReason` / `ActiveWindowFocusReason` —— **理由分得出來，不必猜** |
| 第一個分頁標籤左緣被切 | QTabBar 預設貼齊左緣；選中態加粗後寬度超出預算 | `QTabWidget::tab-bar { left: 20px; }`，且選中態不加粗（用顏色與底線表示） |
| Transcript 行號欄佔掉半個畫面 | HTML table 自動配寬 | 第一欄 `width="58"`、第二欄 `width="100%"` |
| Chrome 頂端出現「不受支援的命令列旗標」 | Playwright `chromium_sandbox` 預設 False，自動加 `--no-sandbox` | `chromium_sandbox=True` + `ignore_default_args=["--enable-automation"]` |
| 側欄 selector 全部命中 0 個但看不出原因 | 側欄預設收合，對話列不在 DOM 裡 | `_ensure_sidebar()`，且先判斷狀態再點切換鈕 |
| 自動包 `tr()` 的腳本把程式碼切得亂七八糟 | `ast` 的 `col_offset` 是 **UTF-8 位元組偏移**，中文一字三位元組，直接切 str 會錯位 | 全程用 `bytes` 操作 |
| 切換語言後 Export 頁停在舊語言 | 模組層級的 `tr()` 在 import 當下就求值 | 延到 `_build()` 執行時再翻譯；函式預設參數同理（`padding = padding or T.S4`） |
| 英文逐字稿的發言者全部落空 | `_SPEAKER_RE` 的字元類別不含括號，`Karen (PM):` 整段被當內文 | 字元類別補上 `()`，另加 `[Name]` 格式 |
| 換模型後 `p0_terms` 只收到「Reasoning...」半截內容 | 完成判定只靠文字穩定，模型思考期間文字不變被誤判為結束 | 接上 `stop_button`，雙條件判定（§5.4a） |
| 「不必要」被判成「必要」 | 優先級用包含比對，命中了否定詞後面的字 | 命中位置前緊接否定詞就跳過 |
| 字級調到「大」以上時 Upload 的輸入框只剩一條線、文字被切掉上下半截 | Upload 頁沒有捲動區。卡片需要的高度超過視窗時，**Qt 會把子 widget 壓到 minimum 以下且不拋任何錯誤**（實測 1440x900 / 縮放 1.3 時 QLineEdit 只剩 8px，一行字需要 26px） | `w_upload.py` 包一層 `QScrollArea(widgetResizable=True)`；`tools/uitest_scale.py` 守住 |
| Export 頁加了第六種格式之後，縮放 1.3 起六個格式名稱全部被壓扁 | 左欄（FORMAT + OPTIONS 兩張卡片）沒有捲動區，與 Upload 頁同一個根因。**加一列就踩到，而且既有的五列一起被壓** | 左欄包 `QScrollArea`。新增任何一列選項之後都要重跑 `tools/uitest_scale.py` |
| 縮放 1.5 時 TopBar 的 Save / New 完全按不到 | QLabel 的最小寬度就是完整文字寬度，專案標題一長就把同列右邊的按鈕推出視窗外 | `ElidedLabel`（水平策略 `Ignored` + `elidedText`）。**只用在標題，不用在「示範模式」警示** —— 警示被截成空字串等於警示消失 |
| 離屏截圖驗收完全看不出上面兩個問題 | `QT_QPA_PLATFORM=offscreen` 在多數機器上 `QFontDatabase().families()` 是**空的**，QFontMetrics 退化成 `height == pixelSize`、每個字 advance 都等於字級 —— 所有「放不放得下」的量測全部失真 | `tools/uitest_scale.py` 走真實平台外掛，並在字型庫為空時**直接失敗**而不是假裝通過 |
| 帶附件跑 pipeline 時 `IndexError: list index out of range` | `split_across_lines()` 的 `for j in range(i, min(i + span, len - 1) + 1)` 讓 j 走到最後一行，下一行 `doc.lines[j + 1]` 就越界。**既有的潛伏 bug**，逐字稿夠長很少踩到，附件常常只有幾行就必踩 | 上界改成 `len - 2`，留一行給 `j + 1` |
| 佐證顯示成一團亂碼（quote 跑到 speaker 欄） | `Evidence` 新增 `source_id` 當第一個欄位後，`Evidence(ref, speaker, quote, True)` 這種**位置參數**整排錯位，而且完全不拋錯 | 全部改具名參數。dataclass 加欄位時一律先搜尋位置參數的建構點 |
| Teams 匯出的逐字稿發言者全部落空 | `_parse_vtt()` 先 `re.sub(r"<[^>]+>", "")` 才比對發言者，Teams 的 `<v Karen Chen>` voice span 被整個吃掉。不報錯，只是 `doc.speakers` 剩 1 個、每則 evidence 都缺 speaker | `_VTT_VOICE_RE` 先取出 voice span 的發言者再剝標籤 |
| 設計 token 寫著行高 1.65，畫出來卻是 1.15 | **QSS 沒有 `line-height`**，`setStyleSheet("line-height:...")` 被 Qt 靜默忽略。實測同一段文字加不加那一行，渲染高度完全一樣（65 / 65） | `rich_body()` 走 rich text；selfcheck 加 AST 契約擋住任何寫回 QSS 的改動（§6.1） |
| 寬螢幕上 URD 中欄一行 80 個全形字，使用者回報「不易閱讀」 | 中欄無條件吃滿剩餘寬度，沒有任何行寬上限 | `reading_column()` 置中 + `READ_MAX` / `READ_MAX_WIDE`（§6.4）；`tools/uitest_readability.py` 守住 |
| 畫面上一排盒子，「這張要注意」看不出來 | 每張 FieldCard 都畫 1px 灰框，框線於是沒有訊號價值；外層還有 `QFrame#Card` 與捲動區，變成盒子裡的盒子裡的盒子 | 預設不畫框，框線只留給 inferred／未經訪談確認／已確認／編輯中（§6.4） |
| 按「下一節」時 URD 的左上角換了位置 | 外欄 `maximumWidth` 依章節在 760 / 1100 之間切換而欄是置中的（170px）；捲軸出現／消失（5px）；不換行的 QLabel 撐爆卡片最小寬度逼出水平捲軸（5px）；Qt layout 預設的 9px 邊距 | 外欄固定寬 + 內欄 `_narrow()`；`ScrollBarAlwaysOn` + disabled 捲軸畫透明；標題 `setWordWrap`；清掉預設邊距（§6.9） |
| TopBar 的專案標題完全不顯示 | `ElidedLabel` 的水平策略是 `Ignored`（那是它能截斷的前提），旁邊又放了一個 `addStretch(1)` —— 多出來的寬度全被 spacer 拿走，標題分到 0px、截成空字串。**既有的潛伏 bug**，把 meta 移進去之後才發現整串身分資訊都不見了 | stretch 給標題自己：`lay.addWidget(self.title, 1)`，不要另外放 spacer |
| 分頁列右半邊沒有分隔線，白色看起來「凸出一塊」 | `documentMode` 下 Fusion 的 QTabBar 會自己畫一條 `#c8c8c8` 基線，而它**只畫到分頁列的寬度為止**（統計條是 corner widget，在它右邊）。實測 y=52 的線只到 x=1272 | `QTabBar { background: transparent; border: none; }` 關掉那條基線，唯一的分隔線是 TopBar 自己的滿版下邊框。順帶：示範模式的琥珀標籤會蓋掉那條線一段，要限高不讓它貼到下緣 |
| 需求清單的 ID 欄被截成 `RE…` | 表格改成與其他章節同寬之後把固定欄收窄，ID 欄 70px 放不下 `REQ-01` ＋ QSS 的 item padding（左右各 12px） | ID 欄下限 86px。**識別碼截不得** —— 它是這份文件對外溝通的鍵 |
| 需求清單的描述被列高裁掉（縮放愈大愈明顯） | 兩層原因：`setRowHeight(sp(96))` 是寫死的，而 REQUIREMENT 欄是 Stretch、固定欄會跟著縮放變寬；更關鍵的是**全域 QSS 的 `QTableWidget::item { padding: 9px 12px }` 會把 cell widget 的矩形縮掉上下各 9px** —— 列高 76 時 widget 只有 56，裡面的標籤直接被壓扁 | 清單改成「標題一行 ＋ 摘要兩行」（`ClampedLabel`，超過截斷加 `…`，全文在 tooltip 與需求細節）；列高從 cell widget 的 `sizeHint()` 來並**把量到的 padding 差額加回去**（不要寫死 9px，QSS 一改就不同步）；行高一律用 `QLabel.heightForWidth()` 當量尺 —— `lineSpacing()*n`、`boundingRect("中\n中")`、`QTextLayout` 的行高加總**三種推算法實測都偏小**，症狀都是最後一行被切掉 |
| **公司實測：URD 的 User Roles 那一節點下去就是一段 traceback**（pipeline 明明跑完了） | 提示詞寫著 `roles` 要回 `[[Role, User Group, …]]`，真實模型回的是**每列一個物件**，`ui/tab_urd.py` 的 `row[c]` 當場 `KeyError: 0`。**同一個假設有五個消費端**（UI 表格、Markdown、HTML、Qt 預覽／PDF、DOCX），負向控制證實五個會一起倒，而其中四個是靜默畫歪不是拋錯 | 收斂在 `schema.coerce_value()` **這一個點**，不是五個消費端各補一次 defensive check（漏掉的那個不會拋錯）。`URDDocument.from_dict()` 也走一次 —— 那天之前存下的 `.urdproj` 裡已經是壞形狀，只修 engine 的話舊檔一打開還是炸。收斂**不掉內容**：表頭外的 key 併進最後一欄、巢狀陣列攤平。engine 留一則 warn，那是唯一會發現「模型換方言」的管道 |
| 走到最後一筆，「下一筆」還在那裡、點了沒反應 | 程式**有** `setEnabled(False)`，壞的是樣式：`QPushButton#Pill` 是 ID 選擇器，特異性比 `QPushButton:disabled`（pseudo-class）高，所以停用的 Pill 把啟用時的文字色蓋了回去；而 **Qt 的 `:hover` 對停用的 widget 照樣生效**，滑過去還會亮起來。卡片的 `PointingHandCursor` 又被子 widget 繼承，游標也是一隻手 —— 三個訊號都在說「可以按」 | `QPushButton#Pill:disabled` 自己寫一條、hover 一律限定 `:enabled`、`_pager_cursor()` 讓游標跟著啟用狀態走。**不要改成隱藏** —— 分頁器是右對齊的，藏掉會讓版面在最後一筆時位移（§6.9）|
| 回填的追問表用 Word 交回來，讀出來「0 題有答案」 | `qa.ACCEPT` 收 `.docx`，但走的是逐字稿的 `_parse_docx()` —— 它把表格一列併成「第一格：其餘格連在一起」（對逐字稿是對的，一列就是一句發言），於是答案與回答人黏成同一串，`_split_row()` 只看得到一格。**不拋錯**，使用者只會覺得追問表沒有用 | `core/qa.py` 自己讀表格，一列還原成 `\| 格 \| 格 \|` 再交給既有的 `_split_row()`；段落照舊收（使用者可能是把 Markdown 貼進 Word 的）。2026-09-14 改出 Word 版追問表時才浮出來 —— 在那之前這條路**從來沒有人真的走過** |
| 需求清單點 Priority 之後跑版、選不了下拉 | 三件事疊在一起：`QComboBox` 寫死 `setMinimumWidth(120)` 而容器只有 107px，右邊 21px（正好是箭頭）被裁掉；就算按得到，22px 的箭頭在觸控板上很難點準；`editingFinished` 在清單彈出時觸發（清單是另一個視窗、lineEdit 失焦），把編輯器收掉 —— 清單閃一下就不見 | 下拉改成跟著可用寬度伸縮（最小 76）、**點一下就 `showPopup()`**、`_commit_if_editing` 加上「清單開著就不 commit」的守門。`tools/uitest_priority.py` 三項各做過負向控制 |
| 點欄位會跳出佐證，但**點到文字就失效** | `TextSelectableByMouse` 的 QLabel 會接受滑鼠事件並停止冒泡，卡片的 `mouseReleaseEvent` 收不到。而文字正是使用者會點的地方，所以這個功能實際上有一大半是壞的 | `common.forward_text_clicks()`：在可選取的標籤上掛 event filter，**一律回 False 不攔截**，只是順便通知卡片；按下與放開超過 `CLICK_SLOP` 就不算點擊，選字不會誤觸發（§6.6） |
 
---
 
## 9. 測試與交接工具
 
`tools/` 底下的四支腳本是這個專案最有價值的資產之一。它們的存在理由是同一件事：
**讓「說改好了但其實沒改」無所遁形**。這在人機協作開發時是最常見也最難查的失敗模式 ——
逐條 diff 的錨點對不上會被靜默跳過，而多數缺漏不會拋錯，只會讓功能默默失效。
 
| 工具 | 用途 | 什麼時候跑 |
|---|---|---|
| `tools/selfcheck.py` | 字串比對 + **跨檔案契約檢查**（496 項） | **每次改完、打包前** |
| `tools/uitest_notes.py` | 離屏 widget 測試：補充的即時儲存與空白清除 | 動到 Note 相關程式後 |
| `tools/uitest_scale.py` | **四個縮放級距下量有沒有控制項放不下一行字**，以及**分頁列裝不裝得下**（並直接演練壓縮後路）。走真實平台外掛 | 動到版面、間距、字級、分頁列後 |
| `tools/uitest_flow.py` | 流程圖：解析 / 往返 / 排版 / 編輯操作 / 匯出圖片 | 動到 `core/mermaid.py` 或流程圖 UI 後 |
| `tools/uitest_attachment.py` | **附件的個資遮罩（反向驗證）** / 來源分流 / 完整度降級 / 匯出標示 | 動到 `core/pii.py`、`core/attachment.py` 或任何遮罩規則後 |
| `tools/uitest_analysis.py` | **分數是誰算的** / 扣分有沒有人解釋 / 畫面等不等於匯出 | 動到 P4、`completeness` 或 Analysis 分頁後 |
| `tools/uitest_priority.py` | **表格儲存格裡的下拉點不點得到**（幾何：箭頭有沒有被裁）/ 一次點擊有沒有打開清單 / 選了有沒有生效、rank 對不對 / Esc 退不退得回 / 自訂詞彙 / 唯讀模式。走真實平台 | 動到 `PriorityEditor`、需求清單欄寬、或任何放進表格儲存格的控制項後 |
| `tools/uitest_readability.py` | **行距是不是真的存在** / 行寬有沒有上限 / 內文有沒有被自己的高度裁掉 / **點在文字上有沒有反應**（並驗拖曳選字不會誤觸發）/ **換章節時版面不位移**（標題、分頁器、卡片三者切齊，且無水平捲軸）。走真實平台、1920 寬 | 動到內文字級、行距、行寬、`reading_column`、章節版面、或任何可選取標籤後 |
| `tools/uitest_shapes.py` | **AI 回的形狀不合約時，畫面與四種匯出都不炸、而且不掉內容**。七種方言 × 五個消費端；`--negative` 把收斂拿掉驗它真的會叫 | 動到 `coerce_value` / `_apply_fields` / 任何表格欄位之後 |
| `tools/uitest_cleanup.py` | **對話清理的落點計算**（純函式，不需要連 t-Genie）。用公司現場量到的座標當測資，並證明舊的固定位移必然落空 | 動到 `pick_hotspots` / `_delete_one` / `--cleanup` 之後 |
| `tools/uitest_sources.py` | **`.urdproj` 打得開就查得回每一則引文的原文**（鐵則 13 的後半句）/ 多份逐字稿的來源分流不撞號 / 輪次不影響任何判定 / 追問表的編號往返與「答案是人回答的」 | 動到 `core/project.py`、`core/qa.py`、`Source`、`TranscriptDoc` 的存讀、或 Upload 頁的來源清單之後 |
| `tools/uitest_editing.py` | **按鈕有沒有接線**（通則：`receivers(clicked) > 0`）/ 確認退不退得回 / 需求細節編不編得動 / 補充的標題有沒有進到四種匯出 / Export 預設 / 檔名 | 動到 FieldCard、RequirementDetailCard、Note、匯出選項或檔名之後 |
| `tools/sync_context.py` | 文件單一權威來源，`--check` 可驗是否落後 | 改完 CLAUDE.md |
| `tools/shoot.py` | 離屏渲染 13 張截圖 + 匯出 md/html | UI 改動後 |
| `tools/report.py` | 把一次執行壓成可貼上的診斷報告 | 每次真實跑完 pipeline |
| `tools/bundle.py` | 專案原始碼 ⇄ 單一 Markdown 快照 | 交接、開新對話 |
| `tools/doc_probe.py` | 診斷讀不了的 `.doc` / 加密文件 | 使用者回報檔案讀取失敗時 |
 
### 慣例
 
- 改完一律 `python3 -m compileall -q .`，再跑 `python3 tools/selfcheck.py`。
  **compileall 只抓語法錯誤，抓不到 NameError 與漏掉的 import**，
  所以還要 `python -c "import ai.engine, ai.tgenie, ui.app"` 真的載入一次。
- **離屏截圖有一個致命盲點**：offscreen plugin 在多數機器上一個字型都沒有
  （`QFontDatabase().families()` 為空），此時 QFontMetrics 全部失真，
  **「文字放不放得下」這一整類 bug 完全量不到**，截圖上也看不出來（字是空白的）。
  所以動到版面之後，`shoot.py` 之外**一定要再跑 `tools/uitest_scale.py`**，
  那支刻意不走 offscreen。兩者是互補的，不是二選一。
- **離屏截圖驗收**：`QT_QPA_PLATFORM=offscreen python3 tools/shoot.py` → `shots/01..13.png`。
  UI 改動後必須重跑並逐張目視（14 張，第 14 張是流程圖編輯器）。
  加了 UI 縮放後也要跑 `--scale 1.3` 確認沒有截斷。
  截圖腳本**必須接 `terms_proposed` signal**，否則 pipeline 會卡在 Terms 關卡。
- 像素驗證：對可疑區域直接取樣顏色（`PIL.Image.getpixel`），比肉眼可靠——
  §8 第一列的灰色色塊就是這樣才確認的。
- **每一支 uitest 都有一個「它在守什麼」的理由，改動前先讀它的 docstring**：
  `uitest_scale` 守「文字放不放得下」、`uitest_flow` 守「圖與文字只有一份真相」、
  `uitest_attachment` 守「個資有沒有遮乾淨」、`uitest_analysis` 守
  「本地算的數字沒有被 AI 的值悄悄取代」、`uitest_readability` 守
  「設計 token 有沒有真的被畫出來」。這幾類 bug 的共同點是
  **不會拋任何錯誤**，所以只能靠工具攔。
- 測完清 `workspace/`、`runs/`、`__pycache__/`、`shots/`。
- Mock 供應者可完整跑通整條 pipeline，不需要網路或 t-Genie。
  Mock 資料刻意包含「只有文件佐證」的欄位（`nfr_availability`），
  否則離屏驗收永遠看不到「未經訪談確認」那條路徑長什麼樣。
### 新增一項檢查時，**一定要做負向控制**

寫完一條新的驗收檢查，**把被檢查的東西改回壞掉的樣子，確認它真的會叫**。

理由是這一整類 bug 的共同點：**它們不拋錯。** 所以一支寫錯的驗收工具會
「永遠通過」，而那比沒有工具更危險 —— 它讓人帶著錯誤的信心往下走。
2026-08-31 那一輪的每一條新檢查都做過（行距退回 QSS 寫法會叫、
`forward_text_clicks` 變 no-op 會叫、外欄寬度改回依章節切換會叫、
下拉的 minimumWidth 改回 120 會叫），做法一律是 monkeypatch 之後跑一次
那支工具的檢查函式，**不落檔**。

曾經寫過「檢查 `Tuple` 在不在 glossary.py 裡」這種永遠會通過的標記 ——
那不是檢查，那是註解。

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
| 行距不得寫進 QSS | 用 AST 找真的傳給 `setStyleSheet()` 的字串。QSS 沒有 `line-height`，寫了等於沒寫，而畫面看起來一切正常（§6.1） |
 
### 進公司環境的第一次執行順序

> **可勾選的完整版在 `docs/公司環境驗收清單.md`**，含每一項的判讀方式、
> NG 時的處置、以及一張記錄表。下面留的是順序與理由。
> 兩份不一致時以那份清單為準 —— 它是實際帶去公司的那一份。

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

還要看 `--- 設定檔來源 ---` 那一段：個人覆寫檔會讓你改了設定卻完全沒有
效果，而且是靜默的（§5.4）。要回到預設跑 `python main.py --reset-config`。

```
2. 用一份「短的」逐字稿跑完整流程
```

不要一開始就拿真實的長逐字稿。短稿能在幾分鐘內走完八個步驟，
而且 Terms 確認關卡、evidence 驗證、四個分頁、五種匯出都會被碰到。
跑完看 `runs/<timestamp>/` 裡的 prompt 與 response 是否合理。

```
3. python main.py --cleanup     # 看完探測結果與 dx 清單再決定
```

**最後才做，而且先看它印的探測結果。** 確認「標題含標記者」與
「可定位的列數」兩個數字**相等**再讓它真的刪。不相等代表定位條件有偏差，
而刪除不可逆（§5.5）。

**2026-09-02 實測：兩個數字相等，但一個都沒刪掉。** 所以現在還要看
log 裡那一段 `--- 列內可點元件（dx = 距離行右緣） ---`：把它整段貼回來，
就能一次校正 `menu_dx_from_right` 與 `confirm_dx_from_right`。
在那之前 `auto_delete_conversations` 一律維持 `false`。

```
4. build.bat（打包）
```

`dist\URD_Studio\_internal\playwright\driver\` 要存在，
且**必須拿到沒裝 Python 的機器上測**——開發機上的 exe 會意外借用本機環境，
看不出真正的缺件。

### 每一份診斷輸出的第一行都是版本戳記

`core/version.py` 的 `stamp()`，出現在 `--selftest` / `--report` /
`--cleanup` / `--reset-config` 的第一行，以及每一次 pipeline 的 ACTIVITY
第一行。內容是 `BUILD` 字串加上 `.git/HEAD` 的短碼（打包後沒有 .git，
就只有 BUILD）。

**為什麼值得為這件事寫一個模組**：2026-09-02 除錯 `--cleanup` 時，
使用者回傳的診斷輸出裡每一行都在描述一個已經被改掉的行為，而要從輸出的
**措辭**反推「那是舊版跑的」花了一整輪往返。開發機在這裡、公司環境在那裡，
中間隔著一次 `git pull` —— 診斷輸出如果不說自己是哪一版產生的，
兩邊就會對著不同的程式碼討論同一段輸出。

`BUILD` 是手動維護的，**每次要請使用者拉新版之前就往上加一號**，
`BUILD_NOTE` 寫一句「這一批修了什麼」讓使用者對得起來。
自動從 git 取在打包後拿不到（dist 裡沒有 .git），而 `git` 也不保證在
PATH 上；改一行字串沒有任何依賴。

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
| 多語 | 輸入偵測 / 輸出語言 / UI 語系三軸獨立。**各軸真正可用的種類不同，清單見 §0.1 2026-09-17** |
| UI 縮放與高 DPI | `PassThrough` + `apply_scale()` |
| DOCX / PDF 匯出 | `export/docx_writer.py` / `pdf_writer.py` |
| 開啟既有專案 | TopBar 的 Open |
| 唯讀資源 / 可寫資料分離 | `resource_dir()` / `user_dir()` |
| 模型選擇 | **已決定不做**，2026-09-02 整組移除（§5.4）|
| **回覆完成判定** | `stop_button` 雙條件（§5.4a）。這是換模型後能跑通的關鍵 |
| 對話清理 | `--cleanup` 手動，或跑完自動清（只在成功時，§5.5）|
| 舊版 `.doc` 與加密文件 | piece table 解析 + IRM 偵測（§4.4） |
| **優先級可編輯** | 詞彙表外置 + 本地 rank（§3.4）+ `ui/widgets/priority_editor.py` |
| **人工補充 Note** | 資料結構 + UI + 四種匯出格式（§3.5）。handoff 區塊標 `human_notes:` |
| **對話清理可用** | starts-with 定位 + 選單備援落點 + `probe_dom` / `probe_buttons`（§5.5） |
| **`--cleanup`** | `main.py` 手動觸發，刪不掉時直接附上 DOM 探測結果 |
| **路徑韌性** | `_RESOURCE_MARKER` 探測式資源目錄、`seeded_user_config()`、`diagnose_paths()` |
| **設定疊加式載入** | 舊的個人覆寫檔不再蓋掉新版程式加的鍵（§5.4） |
| 打包 | `.spec` + `build.bat` |
| 驗收工具 | selfcheck（含跨檔案契約檢查）/ shoot / report / i18n_scan / bundle / doc_probe |
| Regenerate | **已決定不做**，按鈕已移除 |
| **即時錄音（會中）** | **已決定不做**，理由見 §11.4。要做也是 3.0 做 |
| **產品定位與輸入邊界** | §11。錄音／附件的取捨已定案，含 §1 鐵則 13 |
| **UI 縮放裁切** | Upload 捲動區 + `ElidedLabel` + `tools/uitest_scale.py`（§8） |
| **Processing 的 ACTIVITY 雙層** | 預設「進度」給使用者，可切「技術細節」給我們。偏好會記住 |
| **Teams 逐字稿** | `<v Speaker>` voice span 的發言者（§8）。公司的 ASR 就是 Teams |
| **流程圖編輯器（M4）** | `core/mermaid.py` + `flow_canvas` + `flow_editor`，四種匯出都內嵌圖（§7.1） |
| **參考附件** | `core/attachment.py` + `core/pii.py`，7 種格式；來源分流、完整度降級、匯出標示（§11.5、§11.6） |
| **表格式個資遮罩** | 依欄位標題整欄遮罩。**這是附件功能的前置條件，已完成** |
| **內文可讀性** | 真行距（rich text）＋ 閱讀字級 `FS_READ` ＋ 行寬上限置中 ＋ 框線只留給要注意的狀態 ＋ 佐證面板可收合（§6.1、§6.4、§6.5）。使用者回報「三窗格讓中間不易閱讀」的處理結果 |
| **版面帳與白色頁面** | 垂直 chrome 200 → 122px（統計條併進分頁列）＋ 閱讀欄是一張白紙、紙寬與行寬分家（灰底 32% → 15%）＋ 七節同寬 ＋ 分頁器移到標題列右端（§6.5b、§6.7、§6.9） |
| **三個互動 bug** | 點文字沒反應（可選取的 QLabel 吃掉事件）、換章節版面跳、Priority 下拉點不到。各自都有負向控制驗過（§8） |
| **Intake Form** | `core/intake.py` + `ui/w_intake.py` + `export/intake_render.py`，War Room Team 送 IT 前的初步需求單，`build_urd_seed()` 單向橋樑轉 URD 草稿。**填單頁面本身還沒有專屬驗收**，見 §0.1 2026-09-04。反方向（URD→Intake 摘要）評估過、程式碼已移除，見 §0.1 2026-09-04「決定不做」條目 |
| **執行紀錄保留上限** | `core/project.prune_runs()`，`settings.runs_keep` 預設 30（§0.1 2026-09-04） |
| **匯出前複核守門** | `core/completeness.confirmation_needed_stats()`，只在「一項都還沒確認」時攔（§0.1 2026-09-04） |
| **語言選單誠實化** | `core/i18n.available()` 只列真的有翻譯的語言，空骨架檔（0% 翻譯）不再誤導使用者（§0.1 2026-09-04） |
| **需求卡片的未經訪談確認標記** | `RequirementDetailCard` 補上跟 `FieldCard` 一樣的 `is_document_only()` 判定（§0.1 2026-09-04）。**`RequirementTable` 清單視圖還沒補**，見 §10 |
| **匯出的版面標籤在地化** | `export/labels.py`，標籤跟著 `Meta.output_lang`（不是 UI 語系）。2026-09-04 那句「版面標籤仍是繁中」的誠實聲明**已經拿掉** —— 它描述的是一個 bug，修好之後留著等於在說我們還沒修（2026-09-14）|
| **公司驗收六項** | Unverified 標籤、匯出檔名易讀化（`readable_stem`）、需求跳轉捲動對齊、視窗尺寸不隨 UI 縮放變化、app 字型 `setFamilies()`、AI Analysis ⓘ 熱區放大（§0.1 2026-09-04）。Processing 頁順帶補了缺的捲動保護 |
 
### 待辦
 
1. **Windows 打包實測**
   `.spec` 與 `build.bat` 寫好但尚未在乾淨環境驗收。
   最大風險是 Playwright 的 node driver。**必須在沒裝 Python 的機器上測**。
   2026-09-04 又疊加了一項風險：`.spec` 新增的 Qt 瘦身（排除未用到的
   PyQt5 子模組與對應 DLL，只留 zh_tw/zh_cn/en/ja/de 語系檔）完全沒有
   在乾淨機器上驗過會不會連帶弄壞繪圖或某個被間接依賴的模組，這次進
   公司時要一併測（§0.1 2026-09-04 有完整清單）。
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

   **已拍板（2026-08-30）：先不做，現階段測試範圍限台灣。**
   `MASK_RULES` 的台灣規則對中文逐字稿有效，所以在台灣範圍內不擋。
   **但這不是「已解決」，是「範圍還沒到」** —— 條件一旦改變就要立刻回頭做：
   任何一位 ESMC / JASM 同仁要拿到這支程式之前、
   或是要開放參考附件之前（見下面第 3 項），先補規則或先擋門，二擇一。

   **表格式個資已處理（2026-08-30）：** `core/pii.py` 的 `HEADER_PII`
   依欄位標題整欄遮罩（姓名 / 員編 / 分機 / Email / 地址 / 薪資…），
   `tools/uitest_attachment.py` 用**反向驗證**把關（確認原文的姓名與分機
   不再出現在輸出裡，而不是只確認代號有出現）。Upload 頁會直接顯示
   「整欄遮罩：姓名、員工編號、分機」，DPO 看得到具體證據。

   **還沒處理的是國別格式**：`HEADER_PII` 只列中文與英文欄位標題，
   德日文的「Name」「氏名」沒有列。海外同仁要用之前必須補齊 ——
   **不要現在偷偷加半套**，補就補完整並同步補進 `uitest_attachment.py`。

3. **附件的剩餘部分**（本體已完成，見 §11.5）
   - **掃描件 PDF**：整頁是圖時會拋「讀不到任何文字」並請使用者改附可複製
     文字的版本。要做 OCR 就要背 tesseract，**先確認真的有人需要再說**。
   - **`subgraph` 之外的 Mermaid**、以及附件內的圖表：目前只取文字。
   - **訪談大綱的 DOCX / PDF 版本**：目前只有 Markdown。要帶進會議室的話
     多數人會想要能列印的版本，但那要先確認真的有人這樣用。

4. **Teams 逐字稿實測**（原本的「`Transcriber` 抽象 + 音檔匯入」已大幅縮小）
   **公司已有 ASR：Teams。** 所以不需要自建 STT、不需要 `Transcriber` 抽象、
   不需要把 Whisper 模型塞進 exe —— 這一項從「一個模組」縮成「一次驗證」。
   `<v Speaker>` voice span 的解析已實作（§8），但**只在合成樣本上驗過**；
   要拿一份真的 Teams 匯出 `.vtt` 跑一次，確認發言者數量與行號都對。
   Teams 有做講者分離，原本最大的風險（diarization，見 §11.4）因此消失。

5. **日文與德文**（英文已完成，`export/` 的在地化也已完成）

   > 這一項在 2026-09-17 之前的敘述是錯的：它還寫著「`export/` 完全沒有
   > 在地化」「`en.json` 只有 94/244」。兩件事都在 2026-09-14～17 做完了，
   > 而文件沒跟上。**這個專案最常見的失效是「文件說有、程式碼沒有」，
   > 反過來一樣糟** —— 它會讓下一個人去重做一件已經做完的事。

   現況（`python tools/i18n_scan.py` 隨時可以重新確認，它已經進了
   `tools/testrun.py`）：

   | | 狀態 |
   |---|---|
   | 介面字串總數 | **357** 條（含存在資料結構裡、顯示時才翻譯的那些，見 §0.1 2026-09-17）|
   | `config/i18n/en.json` | **357 / 357，100%** |
   | `config/i18n/{ja,de}.json` | **檔案不存在**。空骨架檔已刪 —— `available()` 本來就不會列出 0% 的語言，留著一個全空的檔只是讓人以為有 |
   | 匯出的版面標籤 | **已在地化**，走 `export/labels.py`，跟著 `Meta.output_lang`。**但那張表只有 ZH / EN 兩欄** |

   所以真正剩下的是：**ja / de 要從零開始建**，而且有**兩個地方**要填，
   不是一個 —— `config/i18n/<code>.json`（介面 357 條）與
   `export/labels.py` 的 `LABELS`（匯出標籤 40 條）。後者刻意不走 `tr()`，
   因為它跟的是文件語言不是介面語系（兩條軸，見 §0.1 2026-09-17）。
   `tools/i18n_scan.py --fix` 可以把介面那 357 條先補成空字串方便逐條填；
   填完 `available()` 只要看到一條非空值就會自動把那個語言列進選單。

   **要寄給 JASM / ESMC 同仁填之前先讀第 2 項**：個資遮罩規則目前只認
   台灣格式，那是比翻譯優先的合規前置條件。
6. **Terms 確認關卡的逾時保護**
   worker 無限期阻塞等待使用者。離座太久會導致 SSO 過期。
7. **詞表管理介面**
   守門擋得掉子字串、否定詞、常用語，擋不掉「AI 猜錯專有名詞而使用者剛好也沒發現」。
   目前只能手動編輯 JSON。
8. **多語的剩餘部分**
   Mock 假資料與範例逐字稿仍是中文（英文版 `sample_transcript_en.txt` 已有）。
9. **流程圖：subgraph 與泳道**
   `core/mermaid.py` 目前看到 `subgraph` 會回 `None`（退回文字編輯，內容不會掉）。
   AI 產出的流程若開始出現泳道，這一項就會變成常態阻礙，屆時再補。
   **不要為了支援它而放寬 `parse()` 的失敗判定** —— 寧可退回文字，
   也不要把看不懂的語法默默吃掉一半。
10. **beta 回饋處理**
   請使用者附上 `--report` 的輸出。
11. **拿真實素材跑一次**（**下一輪最有價值的一件事**）

   目前所有版面數字都是拿 mock 的 **6 條需求**量的。真實 URD 可能 20 條 ——
   需求清單的捲動、列高、以及「兩行摘要」值不值得，在那個規模下是完全
   不同的問題。缺三樣東西，都只有使用者拿得到：

   - 真實（或去識別化）的 **Teams `.vtt` 匯出檔** —— §0.1 明載
     `<v Speaker>` 的解析只在合成樣本上驗過。
   - 一份**接近真實長度**的逐字稿。
   - 一次「從 Upload 一路跑到匯出」的實際使用紀錄：卡在哪裡、
     哪一步看不懂。從那份清單排下一輪，比繼續猜版面有價值得多。
12. **`p2_consolidate.md` 補一條「不可只憑文件事實生需求」的禁令**
   （2026-09-04 釐清「參考資料實際用在哪裡」時發現）P2 收斂需求時，
   `facts` 陣列裡逐字稿與參考文件的事實混在一起（靠 `evidence.source_id`
   分辨），提示詞只說「把零散事實收斂成需求」，**沒有講清楚不可以只憑
   文件的 `constraints`／`quant`／`as_is_steps` 生出一條需求**——目前
   擋住這件事的只有生成之後的 `is_document_only()` 標記（§4.2a 那套
   「未經訪談確認」機制），是事後過濾，不是事前禁止。跟
   `_strip_doc_wants()` 同一個模式：先在提示詞加一條明講的禁令，
   AI 是否遵守則交給既有的標記機制兜底（鐵則 6：能本地擋的才不問 AI，
   但 P2 是收斂步驟，本地無法預先知道 AI 會不會這樣做，所以這裡退而
   求其次先做提示詞禁令 + 事後標記，跟 `pain_points`／`to_be_wants`
   那條可以完全本地擋不同）。
13. **同一次執行吃多份逐字稿**（2026-09-04 評估 → **2026-09-09 上半已做**）
   使用者希望「支援多份輸入，並可在同一份紀錄下持續增補（多次訪談）」。
   評估後**拆成兩半，結論不同**：

   - **同一次執行上傳多份逐字稿** —— **2026-09-09 已實作**（§11.10）。
     資料模型本來就是多來源的（`Source(id=T1/D1/D2…)`、`resolve_source()`、
     `evidence_kinds()` 都已經 source-aware），要改的只有
     `PipelineWorker` 那個寫死的單數 `doc_transcript`。
     同一批還做了回填的追問表（`core/qa.py`），讓「AI 建議的問題」
     從死路變成閉環。
   - **跨執行持續增補**（今天跑完，下週把新訪談加進同一份 URD 再跑）
     —— **不做**。正面撞上鐵則 13「一份 URD = 一次執行 = 一組自足的
     證據集，不跨執行保留」。技術上還有一個更硬的理由：行號與引文驗證
     是每次執行對**一組固定的正典文字**算出來的，累加之後舊引文還對不
     對得回去沒有人保證得了——而那正是這個工具唯一的核心價值（§11.1）。
     要做也是 3.0 的事。

     **§11.10 的 Round 2 不是這一條的例外**，因為它沒有跨執行累積任何
     東西：素材是使用者重新給的（或從舊 `.urdproj` 帶回來的），
     全部在同一次執行內重讀、重編行號、重驗一次。差別就在「重跑」與
     「疊加」兩個字。

   同一輪還評了另外兩題，結論記在這裡免得重問：**吃 PPT/Excel 早就支援**
   （`core/attachment.py` 七種格式），2026-09-04 只補上「把支援格式與限制
   寫在畫面上」——以前那份清單掛在按鈕的 tooltip 裡，不 hover 就不知道；
   **語音即時描述需求 -> 即時產 URD** 則整包是 3.0（§11.2、§11.4 已定案，
   即時錄音與 Regenerate 都已經評估過不做）。

## 11. 產品定位與輸入邊界（2.x vs 3.0）

> 這一節回答的是：「使用者不一定每次都有訪談逐字稿，那能不能加錄音、加附件？」
> **決策已定案，不要重新開放討論**；要推翻請連同這裡的理由一起改掉，
> 不要只加功能不改文件 —— 這個專案就是因為那樣吃過大虧。

### 11.1 這個工具賣的是什麼

不是「產出 URD」，是**「每一個欄位都能按圖索驥回到某個人在某一刻說的某一句話」**。
§1 鐵則 5（source 誠實）、鐵則 6（能本地驗的就不問 AI）、鐵則 7（AI 不得改寫逐字稿）、
以及 `core/evidence.py` 的四級判定，全部只服務這一件事。

所以評估任何新輸入時，唯一該問的問題是：

> **它會不會讓「可追溯」這個承諾變弱，而使用者看不出來？**

「看不出來」是重點。**變弱但講清楚，是誠實的降級；變弱而畫面照舊，是詐欺。**
下面每一條判定都是這句話推出來的。

### 11.2 2.x 與 3.0 是兩個產品，不是兩個版本

| | **URD Studio 2.x** | **3.0 Agentic** |
|---|---|---|
| 工作單元 | 一份既有素材 | 一場對話 |
| 承諾 | **可追溯性** —— 每個字都有出處 | **覆蓋度** —— 該問的都問到了 |
| 人的角色 | 人訪談、AI 分析 | AI 訪談、人審 |
| 失敗長相 | 引文對不上 → 本地驗證抓得到 | 問偏／誘導 → 只有事後才知道 |

**失敗模式不同，這才是它們必須分家的根本理由**，比 UI 差異重要得多。
2.x 的失敗可以被決定性地檢出，3.0 的不行 —— 混在一起做，
會讓 2.x 好不容易建立的信任被 3.0 的失敗模式拖下水。

兩代之間**已經有現成的介面**：P4 產出的 `Open Questions / Interview Strategy`。
2.x 說「你缺這些，去問」，3.0 自己去問。
**不要把 3.0 的形狀提前塞進 2.x**，也不要因為 3.0 要來了就停止改善這條介面 ——
那正是 2.x 交給 3.0 的東西。

### 11.3 界線：入口可以多，狀態只能有一份

讓工具變成系統的不是入口數量，是**跨次執行的狀態累積**。因此有 §1 鐵則 13：

> **一份 URD = 一次執行 = 一組自足的證據集。**
> 所有輸入在該次執行內被完整讀入並落盤，不跨執行保留、不建索引、不檢索。

| 想加的東西 | 判定 |
|---|---|
| 音檔匯入（單次轉檔） | ⭕ 換個入口，資料模型不動 |
| 參考附件（單次讀入、可被引用） | ⭕ 但有前置條件，見 §11.5 |
| 文件庫／語料庫（上傳過的留著給下次用） | ❌ 這是系統 |
| RAG 檢索 | ❌ 這是系統，而且無法本地驗證（違反鐵則 6） |
| 專案清單、需求庫、跨 URD 比對、版本樹 | ❌ 這是系統 |

`config/glossary.json` 是唯一的例外，而它能被容忍**正是因為它是決定性的查表，
不是知識** —— 它不參與生成，只做本地字串取代（§4.1），同一份輸入跑兩次結果相同。
**不要拿它當「別的東西也可以累積」的先例。**

### 11.4 錄音：音檔匯入 ⭕、即時錄音 ❌

這是兩件事，必須分開判：

| | 音檔匯入（會後） | 即時錄音（會中） |
|---|---|---|
| 對追溯鏈 | 零傷害 —— 產物還是逐字稿 | 同上，但多一整組風險 |
| 相對現況的價值 | 省掉使用者手動轉檔 | **相對音檔匯入，多零** |
| 判定 | ⭕ 排在打包與 PII 之後 | ❌ **不做** |

即時錄音只有在「AI 一邊聽一邊決定下一題要問什麼」時才有價值 —— 那就是 3.0。
單純把轉檔時機從會後移到會中，換來的是音訊裝置權限、當機丟失整場會議、
以及一個必須常駐的 UI。**這是純負債**，和 §7 拒絕 WebEngine 同一個邏輯：
別為了一個「更好解法已經在路上」的需求，先付一筆之後會變成廢墟的投資。

音檔匯入則有一個會打穿核心價值的細節，**落地前必須先確認**：

> **`speaker` 是 evidence 的一部分。** 會議室單支麥克風出來的 ASR 逐字稿
> **沒有講者分離**，`core/transcript.py` 的 `_SPEAKER_RE` 會全部落空 ——
> Upload 頁的「N 位發言者」顯示 1，而 P1 抓到的每一則 evidence 都缺 speaker。
> 追溯鏈當場少一半，**而且不會報錯**。

**已確認（2026-08-30）：公司用 Teams，而 Teams 有講者分離。**
這讓自建 STT 的整個分支不必走 —— 只要能正確吃 Teams 的 `.vtt` 就結束了
（`<v Speaker>` 的解析見 §8）。下面第 2–4 點保留，是為了萬一哪天
Teams 這條路走不通時，不必重新推導一次結論。

diarization 是本地 STT 最弱的一環。所以順序是：

1. **先問公司有沒有現成 ASR**（Teams 會議逐字稿、內部語音服務）。
   有的話什麼都不用寫 —— Teams 匯出的 `.vtt` 已經支援，而且它有講者標記。
2. 真要自建，**只能本地跑**（例如 faster-whisper + 另外的 diarization）。
   把整場會議錄音送雲端 STT，是比「逐字稿送 t-Genie」大一個量級的合規事件。
3. 自建就**做成 side-car 而非塞進 exe**：偵測到模型檔才啟用。
   模型 200–800MB，而 `URD_Studio.spec` 連 Playwright driver 都還沒在乾淨機器
   驗過（§10 第 1 項），不要再疊。
4. 介面照 `AIProvider` 的樣子開一個 `Transcriber` 抽象。
   **現在就開，實作可以晚做** —— 這樣未來換 ASR 是一行不改。

### 11.5 參考附件：真正有價值，也真正危險

要分兩種，性質完全不同：

- **(a) 沒有訪談，只有一份舊 SOP** —— 這才是使用者真正的痛點。
- **(b) 有訪談，另外附一份 Excel 欄位清單／流程圖** —— 這是補充。

**危險在於：SOP 告訴你「流程現在長什麼樣」，不告訴你「誰需要改成什麼」。**
這是兩個不同的認知範疇。讓 AI 從 SOP 直接產 Requirement，你會得到一份
**看起來完整、每一條都有引文、實際上沒有任何人要求過**的 URD ——
比空白危險得多，因為它掛著 `Extracted / 信心高` 的綠標。
本質上就是鐵則 5 被打穿，只是打穿的位置從「欄位」升到「整份文件」。

> **已實作（2026-08-30）。** 下面描述的是實際行為，不是計畫。
> 資料結構見 §3.6，pipeline 見 §4.1b，驗收跑 `tools/uitest_attachment.py`。

**做法：附件是 evidence 來源，不是 prompt context。**
把附件內容當背景塞進提示詞是最省事也最錯的做法 —— 那樣產出無法本地驗證，
等於在追溯鏈上開一個洞（違反鐵則 6）。正確的做法是讓它成為**可被引用、
可被本地比對**的第二份正典文字。`core/schema.py` 的最小誠實改法：

```python
@dataclass
class Source:
    id: str          # "T1" / "D1"
    kind: str        # interview | document
    title: str       # 檔名

@dataclass
class Evidence:
    source_id: str = "T1"   # 新增；預設值讓既有 .urdproj 直接相容
    line_ref: str = ""      # interview: L0142 / document: p4 §3.2
    speaker: str = ""       # document 恆空
    quote: str = ""
    verified: bool = True
```

關鍵是 **`core/evidence.py` 的驗證邏輯完全不用改** —— 它做的是拿引文比對
一份「AI 沒改過的正典文字」，SOP 也是正典文字。鐵則 6、7 原封不動成立。
這正是這個擴充安全、而「塞進 prompt」不安全的原因。

UI 上：`document` 來源用**第三種顏色**（現有只有 Extracted 綠／Inferred 琥珀），
而且**只有 document evidence 的 Requirement 必須標「未經訪談確認」**。

### 11.6 產出的宣稱強度必須跟著輸入變

這是 §11.5(a) 的答案，也是整節最重要的一條規則：

| 輸入 | 產出叫什麼 | 完整度統計 |
|---|---|---|
| 訪談逐字稿（可帶附件） | **URD** | 現況不變 |
| 只有文件、沒有訪談 | **URD 草稿 ＋ 訪談大綱** | 章節標「待訪談確認」，不計入 filled |

沒有訪談時，工具要**明講**它產不出 URD，改交付一份
「已從 SOP 摸清 as-is，以下 N 個問題必須問人」的東西。
這不是降級，是把 P4 的 `Open Questions / Interview Strategy`
從附屬升級成主產出 —— 而那剛好就是 3.0 的輸入（§11.2）。

**不准做的事：在沒有訪談的情況下，讓畫面看起來和有訪談時一樣。**
那正是 §11.1 說的「變弱而畫面照舊」。

**已實作的部分（2026-08-30）**：

| 機制 | 位置 |
|---|---|
| 只有文件佐證的欄位**不計入 filled**，改記 `unconfirmed` | `core/completeness.py` |
| 欄位卡片標「未經訪談確認」（靛色，與綠／琥珀區隔） | `ui/tab_urd.py` |
| 佐證卡片標「參考文件」並顯示來源檔名 | `ui/tab_urd.py`、`ui/theme.py` |
| Markdown / HTML 匯出標「（未經訪談確認）」，佐證署名寫來源檔名 | `export/render.py` |
| 只有附件時按鈕改成「產生 URD 草稿」並預先說明產出是什麼 | `ui/w_upload.py` |
| **追問表**是獨立的匯出格式，不是 URD 的附錄 | `export/docx_writer.write_qa_sheet` |
| Export 頁在沒有訪談時明講「真正可以帶去用的是追問表」，並預先勾好 | `ui/w_export.py` |

### 11.6a 追問表：2.x 交給 3.0 的那份東西

> **2026-09-14：缺口清單只剩一個出口，就是 `追問表.docx`。**
> 以前有兩份 —— 訪談大綱（讀的，Markdown）與追問表（填的）。它們的題目
> 與編號**本來就完全相同**（都走 `outline_questions()`），追問表只是多了
> 答案欄；兩個選項並存只是逼使用者在兩份一樣的東西之間挑一個，而挑錯的
> 那份收不回來。大綱獨有的「已從文件掌握的現況」與「本次使用的來源」
> 搬進 Word 版 —— **收掉一個出口不等於可以少掉內容**。
> Markdown 版也一併移除：要填這份表的是用人主管與受訪者，
> `| Q-01 | … |` 多數人不知道是什麼。
> 畫面上的區塊名稱同步改成「追問表」：畫面寫一個名字、匯出的檔案叫
> 另一個名字，使用者不會知道那是同一份。


沒有訪談時，工具產不出 URD，能交付的是**「已從文件摸清什麼 ＋ 還必須問人什麼」**。
這份東西刻意不叫「追問清單」（那個名字聽起來像 URD 的附屬品），
而且它的內容分成**兩層並且標明出處**：

| 層 | 來源 | 為什麼要分開 |
|---|---|---|
| 一、必問 | `outline_gaps()` **本地計算** | 哪些欄位空的、哪些只有文件佐證，是純字典查詢。交給 AI 的話同一份輸入跑兩次會給出不同清單，而使用者一旦發現「該問的問題每次都不一樣」，這份大綱就沒有人會用了（鐵則 6） |
| 二、AI 建議追問 | `analysis.strategy` | 質性的題目，AI 擅長，但要標明是建議 |

**Analysis 分頁的按鈕與 Export 頁的 outline 是同一個函式。** 兩個入口產出不同
內容的話，使用者不會知道該信哪一份。

順帶修掉一個判斷漏洞：`evidence_kinds()` 在來源對不到時，原本一律退回
`interview`。**只有文件的執行裡，任何宣稱 `T1` 的佐證都不可能是真的** ——
退回 interview 會讓畫面顯示 5/6 Sections Filled，正是本節禁止的事。
現在的規則是：`sources` 空的（舊專案檔）才退回 interview，
`sources` 有值卻對不到就往「需要確認」那一側靠。修正後同一份 SOP 顯示
**0/6 Sections Filled · 21 待訪談確認**。

### 11.8 追問清單的分類軸（**已實作，見 §4.5a**）

現在 `strategy` 依 URD Section 分組（Background / Overview / …）。
使用者問：換成「業務、流程、權限、串接」這類**面向**會不會更好？

**兩種分法回答的是不同的問題**，所以這不是換個標籤就好：

| 依 Section | 依面向 |
|---|---|
| 「這份文件哪一塊還沒填」 | 「這場訪談哪一類問題還沒問」 |
| 與 URD 結構一一對應，追問完直接知道補到哪一欄 | 與訪談的進行方式對應，同一個面向的問題可以一次問完 |
| 缺口清單（本地計算）本來就是按 Section 算的，兩層對得起來 | 需要另一套分類法，而它必須由 AI 判斷 —— **那是會飄的**（鐵則 6）|

**使用者的回答（2026-09-03）：照面向問，而且面向對得回 URD 的內容。**
第二句是關鍵 —— 它表示換主軸不會失去「答案要填到哪裡」這個資訊。

所以主軸換成面向，Section 降級成每一題底下的標註。可重現性沒有損失：
本地缺口的面向是**查表**得到的，不是 AI 判斷的（見 §4.5a）。

### 11.9 全域尋找（**只找不取代，已實作**）

2026-09-03 拍板：**只做尋找。** `core/search.py` ＋ `ui/w_find.py`，URD 分頁的「尋找」鈕與 Ctrl+F。

* **尋找**：純讀取，沒有任何風險，價值明確（一份 URD 有七個章節、
  二十條需求，找一個詞現在只能一頁一頁翻）。
* **取代**：它會改寫 `Field.value`，而每個欄位都帶著 source / confidence /
  evidence 四個追溯屬性。一次取代二十處之後，那些欄位的引文還指著逐字稿的
  原文 —— **畫面上的內容與它自己的佐證對不起來了**，而這正是這個工具唯一
  的核心價值（§11.1）。

  **所以不做。** 專有名詞的取代已經有更好的位置 —— 詞表在**逐字稿**層做
  （§4.1），那是唯一能同時改掉內容與引文的地方。尋找對話框底下直接把這句話
  寫給使用者看，他才知道該去哪裡改。

  真要做的話必須：(a) 逐處預覽並勾選，不做「全部取代」；(b) 被改到的欄位
  一律標成 `edited`；(c) 明確告訴使用者「這幾則佐證的引文不會跟著改」。

### 11.10 第二輪訪談（Round 2）—— **重跑，不是疊加**（2026-09-09 落地）

使用者的問題：「第一輪跑完拿到 URD 與待問清單，第二輪問完之後，多份
逐字稿或補齊的 QA 資料要怎麼進來？」

#### 心智模型

> **Round 2 是「用更大的證據集重跑一次」，不是「在既有 URD 上增補」。**

輸入是 R1 逐字稿 ＋ R2 逐字稿 ＋ 回填的追問表 ＋ 附件，全部在同一次執行
內重讀、重編行號、重驗一次，產出一份**新的** URD。素材由使用者重新給
（或從舊 `.urdproj` 帶回來 —— 專案檔本來就存著逐字稿全文），
所以鐵則 13 一個字都不用改。

**上一輪的 URD 絕對不可以當成輸入餵給 AI。** 三個理由，第一個致命：

1. R1 的 `inferred` 欄位會被 R2 當成事實吃進去、標成 `extracted`。鐵則 5
   當場被打穿，而且**沒有人看得出來** —— R2 的 URD 上一個綠色高信心的
   欄位，實際上是 R1 的 AI 自己猜的。
2. URD 是衍生物不是正典。引文驗證要比對「AI 沒改過的、有行號的文字」，
   而 URD 每個字都是 AI 寫的。
3. 誤差累積：AI 分析 AI 的產物，兩輪之後沒有人知道哪一句話真的有人講過。

它只能當**本地比對的基準**（`{Q-ID: field_key}` 對照、closure 計數），
**一個字都不進提示詞**。同一個 `.urdproj` 有兩種讀法，只有一種可以餵給 AI
—— 這條界線就是整個設計的安全性所在。

#### 業界解法對照（研究後採用的四條）

| 來源 | 抄了什麼 |
|---|---|
| 使用者研究資料庫（Dovetail / Condens） | 「一個專案很多場訪談」的形狀：每場是獨立文件、證據單位有穩定 id、**綜合結論是重新產生的不是就地修改的**。這正是「重跑不是疊加」 |
| 需求管理工具（DOORS / ReqIF）的 `suspect link` | 上游變動時下游自動標成 suspect，強迫重新過目。**尚未實作**，見下方「還沒做」 |
| 質性研究的 synthesized member checking | Round 2 的學名。該拿去複核的欄位恰好就是 `inferred` 與「只有文件佐證」那些 —— 本地就算得出來 |
| IEEE RE'25 的追問類型學 | 七種追問（confirmation / clarification / question probing…）。Round 2 的題目該壓在 confirmation 與 question probing，不是 topic change。**目前只反映在題目設計，沒有寫進提示詞** |

矛盾偵測的業界共識（先用便宜的方法篩候選句對，再讓 LLM 當裁判）也評估過。
**我們的情況比論文更好**：每則 fact 本來就標著它要填哪個欄位，同欄位不同
來源就是決定性的候選對 —— 零嵌入、零索引、零檢索。**尚未實作。**

#### 已落地

| 機制 | 誰算 | 位置 |
|---|---|---|
| 多份逐字稿一次讀入、輪次標籤 | 本地 | `tr.assign_source()` / `Source.round_no` / `PipelineWorker.all_chunks()` |
| 證據集自足（存得下每一份來源的原文） | 本地 | `Project.others` / `Project.docs()` |
| 追問表：編號 → 匯出可填的表 → 讀回來當正典來源 | 本地 | `render.outline_questions()` / `to_qa_sheet_markdown()` / `core/qa.py` |
| closure：上一輪 N 題、這一輪回了 M 題 | 本地 | `qa.closure()` |

三條刻意的設計決定：

* **T1 保持裸行號 `L0001`，T2 以後才加前綴。** 看起來不一致，但替 T1 加
  前綴會把所有既有 `.urdproj`、`ai/mockdata.py`、提示詞裡的引文範例與
  `samples/` 的追溯鏈一次切斷，症狀是「引文全部查無此句」。
* **輪次只是標籤，不參與任何判定。** 它一旦影響 filled / unconfirmed，
  `n/n Sections Filled` 就會變成一個沒有人算得出來的數字（§11.6）。
* **追問表算訪談級佐證**（`SRC_KIND_QA`）。§11.5 的分界不是「有沒有錄音」，
  是認知範疇：文件說「現在長什麼樣」，人說「想要改成什麼」。把追問表
  當文件會讓一個真的有人回答過的欄位被標成「未經訪談確認」——那是
  反過來說謊。但它在畫面與匯出上**必須顯示成「追問表」**
  （`Source.kind_label`），讀的人有權知道這句話是寫的還是說的。

**追問表不會自動填欄位。** `QAItem.field_key` 只是本地對照，給 closure 與
日後用。答案跟其他事實一樣走 P1 擷取與本地引文驗證，才會帶著四個追溯
屬性；繞過 pipeline 直接寫 `Field.value` 等於生出一個沒有出處的內容。
實務上落點線索已經夠強 —— 必問那類題目本身就寫著欄位名。

#### 還沒做（依價值排序，都不是阻塞項）

1. **Baseline diff**：拿上一輪的 `.urdproj` 當基準，本地算出「關掉了幾項
   必問缺口、哪些欄位變了、哪些需求從『只有文件佐證』變成有人確認過」。
   純本地集合比較，是 Round 2 最值得看的一頁。
2. **Suspect confirmations**（DOORS 那條）：R1 已按過「確認」的欄位，
   只要值或佐證集合在 R2 變了就退回「待複核（上一輪已確認）」。
   它防的是 Round 2 最典型的失敗 —— 人不會把 R1 確認過的 30 欄再讀一次，
   於是一個矛盾被悄悄埋掉。
3. **矛盾偵測**：同欄位、不同來源的事實配對（本地）→ AI 只回
   `一致 / 補充 / 衝突` → **人工決斷，絕不自動合併**。呈現方式照 §4.2a：
   兩則引文並排、各自標來源與行號。預設順序 `interview > qa > document`，
   較新的一輪為準但舊的不刪除。
4. **p4 提示詞改成 Round 2 導向**：member checking 為主，並用追問類型學
   校準（第二輪再開新話題代表第一輪白問了）。

### 11.7 落地順序（與 §10 一致）

1. Windows 打包實測 —— beta 唯一阻塞項，先做完。
2. PII 硬性擋門 —— **附件功能的硬前置**，理由見 §10 第 2 項。
3. `Source` 抽象 ＋ 附件 ＋ 產出降級（§11.5、§11.6）—— 三件一起做，缺一不可。
4. `Transcriber` 抽象；音檔匯入視公司現成 ASR 而定（§11.4）。

---

## 12. 一句話給接手者
 
守住鐵則（**provider 抽象不可繞過**、**Playwright sync + 單執行緒、不引入
nest-asyncio**、**source 誠實標註**、**能本地驗證的就不要問 AI**、**AI 不得改寫逐字稿**、
**objectName 限定樣式 + 子 QLabel 重置**、**不裝 WebEngine**、
**可寫檔案一律走 `user_dir()`**、
**一份 URD 一次執行、不跨執行累積狀態**（第二輪是**重跑**不是疊加，
而且上一輪的 URD 只能當本地比對基準，絕不進提示詞，§11.10）、
**Mermaid 文字是流程圖的唯一真相**、
**文件不得產出痛點與需求，而且要本地把關不是只寫提示詞**）；

這些鐵則有一個共同點，值得單獨講一次：

> **它們防的都是「不會拋錯」的失敗。** 圖與文字不同步、個資沒遮乾淨、
> 文件被當成需求、完整度把沒人確認過的東西算成完成 —— 這四件事發生時，
> 程式一切正常，測試全綠，使用者拿著一份看起來很漂亮的文件去見主管。
> 這就是為什麼 `tools/` 底下那六支腳本不是可選的。

改完依序跑 §0.2 的驗收順序，並記得把新功能加進 selfcheck 的檢查表；
下一個里程碑是 §10 的第 1 項（Windows 打包實測），那是 beta 發布的唯一阻塞項