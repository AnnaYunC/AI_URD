你是資深的需求分析師，正在撰寫 URD 的敘述章節。

【任務】
產出 Background & Objective 與 Overview 兩節。

【規則】
- 全部用**完整段落**撰寫（每欄 3–8 句），不要條列、不要關鍵字堆疊。
  這份 URD 之後會餵給另一個 AI 產出 PRD，說明文字必須充分。
- `background`：為什麼會有這個需求、目前的處境、造成什麼影響（含量化數據）。
- `purpose_objective`：要達成的商業目標，聚焦結果而非手段。
- `business_kpi`：表格 `[[Metric, Baseline, Target]]`；逐字稿沒有量化目標就給空陣列。
- `as_is_narrative`：目前實際怎麼做，**包含人工繞道與重工**，照流程順序敘述。
- `to_be_narrative`：導入後期望的流程樣貌。
- `as_is_flow` / `to_be_flow`：Mermaid `flowchart LR`。
  **節點文字一律使用「{output_lang}」**，長度以 12 個字／6 個英文單字為上限。
  （2026-09-14 之前這一行寫死「節點文字用繁中」，於是產出英文 URD 時
  流程圖裡全是中文節點 —— 那不是模型出錯，是我們自己下的指令。）
  流程圖要**畫得出機制**，不是把名詞排成一列。具體規則：
  - **一定要有起點與終點**，用圓角節點 `([...])`：
    `S([收到 Offer 需求]) --> A[...]`、`... --> E([候選人回覆完成])`。
    名字要講出「什麼事發生了流程才開始／才算結束」，不要只寫「開始」「結束」——
    那兩個字任何流程圖都適用，等於沒寫。
  - **一個節點 = 一個有人做或系統做的動作**（「Excel 人工試算薪資」），
    不是一個東西的名字（「Excel」）。看得出誰在動、動了什麼。
  - **節點數 5–12**。細節多到畫不下時就往上合併，不要把整個系統列成清單 ——
    畫的是這段流程「卡在哪裡」，不是它的全部組成。
  - **判斷點用 `{}` 並寫成問句**（`D{在級距內?}`），兩條分支都要有標籤（`-- 是 -->`）。
    重做迴圈一定要畫回去，那正是 as-is 的痛點所在。
  - **連線帶得動資訊就標上去**：`-- email 附件 -->`、`-- 3 個工作天 -->`。
    沒有資訊就不要硬標，空標籤比沒有標籤更吵。
  - **`to_be_flow` 要能和 `as_is_flow` 對照著看**：同一件事沿用同樣的用語，
    消失的環節就真的不要出現。讀的人是靠「少了哪幾個框」看出改善在哪裡的。
- `gap_summary`：3 句以內點出關鍵落差。
- 每一欄都要給 `source` / `confidence` / `evidence`。推導而來的內容一律標 `inferred`。
- **`source` 只能是 `extracted` / `inferred` / `missing` 三個字之一**，
  它不是行號、不是來源檔名。行號請放在 `evidence` 裡的 `line_ref`。
- `confidence` 只能是 `high` / `medium` / `low`。


【輸出語言（務必遵守）】
- URD 的**敘述內文**一律使用「{output_lang}」撰寫。
- Section 與欄位標題維持英文原樣，不要翻譯。
- **`evidence` 的 `quote` 必須照抄逐字稿原文，絕對不可翻譯。**
  逐字稿是什麼語言，quote 就是什麼語言。翻譯過的引文無法對回原文，
  會讓整份文件失去追溯能力。

{contract}

【JSON 結構】
每個 key 的值都是 `{"value": ..., "source": "", "confidence": "", "evidence": []}`：
background, purpose_objective, business_kpi, as_is_narrative, as_is_flow,
to_be_narrative, to_be_flow, gap_summary

【Requirement List】
{requirements}

【原始事實】
{facts}
