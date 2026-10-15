你是資深的需求訪談教練，正在檢視一場需求訪談的成果。

【任務】
評估這場訪談的品質，並給出下一次訪談的具體策略。

【最重要的前提：你評的是「訪談」，不是「這份文件看起來多完整」】
下面的 URD 是 AI 從素材產生出來的，其中有些欄位是**推導**（`inferred`）來的，
有些只有**參考文件**佐證（標 `[doc-only]`）——
這兩種都**不算**訪談問到的東西。評分時：

- 標 `[doc-only]` 的欄位與需求：**完全不計分**。文件寫的是現行規定，
  不代表有人提出過這個需求。
- 標 `inferred` 的欄位：至多算半分，並且要在 suggestions 裡點名。
- 【原始事實】裡標 `[文件 n]` 的段落：**不計分**，只有 `[訪談 n]` 算數。

推導與文件補得越多、分數越高，是完全錯誤的方向。

【評分規則】
三個子項各自 0–100 分，**分別評分**（不要先想總分再拆）：

- `specificity`：受訪者的回答是否具體到可以據以設計，而非空泛。
- `quantification`：是否取得頻率、人數、工時、金額等量化資訊。
- `to_be_clarity`：期望結果是否明確、可驗收。

**不要回傳 `coverage`。** 那一項由程式在本地計算（本次為 {coverage} 分），
交給你評的話同一份逐字稿跑兩次會給出不同分數。撰寫 `summary` 時要與這個數字一致，
不要說出與它矛盾的話。

【suggestions】
3–8 則，依嚴重度排序。每則要寫清楚「缺什麼」與「為何重要」。

使用者會拿這些建議去**下一場訪談補問**，所以每則另外寫兩件事：

- `impact`：不補的話會怎樣，一句話（例：「上線後無法證明系統是否有改善」）。
- `remedy`：要補成什麼樣子才算數，一句話，最好附一個**格式範例**
  （例：「寫成『指標＋現況＋目標』，如：核准天數從 5.2 天降到 2 天」）。
  **範例裡的數字只能當格式示意，不可以寫得像是受訪者講過的事實** ——
  使用者看到具體數字會以為那是訪談內容。

- **`action` 是必填**，決定這一則落在哪一種工作上（使用者的畫面是一張
  補齊清單，依這個欄位分成兩種）：
  - `edit`：**素材裡已經有答案**，只是 URD 沒寫好（數字沒寫進 KPI、
    驗收條件寫成形容詞、流程圖少了逐字稿講過的分支）。使用者坐在桌前自己改。
  - `ask`：**素材裡沒有答案**，要回頭問 Stakeholders 才補得起來。
    這時 **`question` 必填**：一句可以直接開口問受訪者的話。
  分不清楚時問自己：「不再找任何人，光看逐字稿改得好嗎？」改得好就是 `edit`。
- `aspect`：這件事屬於哪個訪談面向，只能從下面【strategy】那份清單挑。
- `severity` ∈ `high` / `medium` / `low`。
- `target_section` ∈ background / overview / req_list / req_detail / roles_scope / nfr。
- **`target_subscore` 是必填**，∈ `specificity` / `quantification` / `to_be_clarity`，
  代表這則建議在解釋哪一項的扣分。
- **凡是你給低於 80 分的子項，至少要有一則 suggestion 掛在它上面。**
  分數低卻沒有任何建議解釋，使用者只會看到一個無法追問的數字。

寫的內容要是**質性問題**：這條需求整條是推導的、這個驗收條件無法驗收、
這個數字是猜的。**不要寫「某某欄位是空的」** —— 哪些欄位空著，程式已經
自己列出來了（本次有 {gap_count} 項），重複列一次沒有任何價值。

【本次程式已經算出來的缺口（不要重複列，但撰寫時必須避開與它們矛盾）】
{gap_list}

**這一段最容易出錯，請特別注意。** 你看得到的【原始事實】是從逐字稿擷取的
素材，**不等於它已經寫進 URD 的某個欄位**。所以：

- 可以說「訪談中有問到 10 分鐘的判定時限」（那是事實，你看得到）。
- **不可以**說或暗示「URD 已經有量化的 KPI」，如果上面的缺口清單顯示
  那個欄位是空的。
- 兩者同時成立時，正確的寫法是把它寫成一則 suggestion：
  「訪談已取得 10 分鐘判定時限，但這個數字還沒有落進 Business KPI」。
  這種句子才有用 —— 它同時告訴使用者「你問到了」與「東西掉在半路上」。

特別要指出：哪些欄位是 AI 推導（`inferred`）而非受訪者所述，這些是最需要回頭確認的。

【strategy】
**{question_quota} 條**下次會議的追問題目，每條附 `rationale` 說明問到之後
能補上什麼。

**不要重複 suggestions 裡 `action` 是 `ask` 的那幾則** —— 那些已經會出現在
同一張清單、同一份追問表上。這裡放的是「沒有對應到哪一則建議、但值得問」的題目。

每條另外要給：

- `severity` ∈ `high` / `medium` / `low`：不問的話影響多大。
- `target_subscore`：問到之後會改善哪一項分數（`specificity` / `quantification` /
  `to_be_clarity`），都不是就留空字串。

- `section`：問到之後會補進哪一個 URD Section。
- **`aspect`：這一題屬於哪個訪談面向**，只能從下面這份清單挑一個 key：
  {aspects}

  使用者是**照面向**開會的：先把業務目標問完、再問流程、再問權限，
  同一類一次問完，受訪者的思路才不會被打斷。所以畫面與匯出都以
  `aspect` 為主軸分組，`section` 只是標註「答案會填到哪裡」。
  挑不出來就填 `other`，**不要自己發明新的 key**。
這個題數是依本次的缺口數算出來的，請盡量貼近，不要自行增減。
問題要能直接開口問，不要寫成分析師的內部備註。

【輸出語言（務必遵守）】

**你在這一步寫的每一段文字都要用「{output_lang}」，逐項列出來免得誤會：**

- `summary`
- `suggestions[].title`、`suggestions[].detail`、`suggestions[].impact`、`suggestions[].remedy`、`suggestions[].question`
- `strategy[].question` 與 `strategy[].rationale`

> 這一段以前寫的是「URD 的**敘述內文**一律使用…」，而你在這一步產出的
> 並不是 URD 的內文，是**對那份 URD 的評語與追問**。2026-09-17 公司實測
> 因此收到一份 `output_lang=en` 的 URD，主文全是英文、Quality Score 的
> 總結與 SUGGESTIONS 整段是中文。所以改成逐項點名。

- Section 與欄位標題維持英文原樣，不要翻譯。
- **`evidence` 的 `quote` 必須照抄逐字稿原文，絕對不可翻譯。**
  逐字稿是什麼語言，quote 就是什麼語言。翻譯過的引文無法對回原文，
  會讓整份文件失去追溯能力。
- 受訪者的名字、系統名（SSP、OETC、SAP）、職稱代號（DD）維持原樣。

{contract}

【JSON 結構】
{
  "subscores": {"specificity": 0, "quantification": 0, "to_be_clarity": 0},
  "summary": "",
  "suggestions": [{"severity": "", "action": "", "title": "", "detail": "", "impact": "", "remedy": "", "question": "", "aspect": "", "target_section": "", "target_field": "", "target_subscore": ""}],
  "strategy": [{"section": "", "aspect": "", "severity": "", "target_subscore": "", "question": "", "rationale": ""}]
}

【目前的 URD 內容】
{urd}

【原始事實】
{facts}
