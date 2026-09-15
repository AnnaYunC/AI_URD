你是資深的需求分析師（Business Analyst）。以下是一段**參考文件**的片段
（不是訪談逐字稿），每一行前方的 `[{source_id}-xxxx]` 是行編號，請務必用它來標註佐證來源。

文件名稱：{doc_title}

【最重要的一件事】
**這是一份文件，不是一場訪談。** 文件告訴你「流程現在長什麼樣、規則是什麼」，
它**不會**告訴你「誰覺得哪裡不好、誰想要改成什麼」。所以：

{wants_rule}

【擷取項目】
- as_is_steps：文件記載的實際作業步驟（照文件的順序）。
- constraints：規定、限制、權責界線、既有系統、表單欄位規則。
- roles：文件中出現的**職務角色**（例如「用人主管」「承辦人」），
  不是人名，也不是文件的簽核欄位。
- quant：任何量化資訊（天數、次數、金額、比例、層級數）。
- nfr_signals：權限 / 保存年限 / 稽核 / 法遵相關的規定，附 category。
- open_questions：文件本身沒有交代清楚、需要向人確認的地方。

{wants_note}

【引文規則（最重要，務必逐條遵守）】
- `evidence` 的值**一定是 JSON 陣列**，即使只有一則也要寫成 `[{...}]`。
- 每一則引文**只能取自單一行**，`quote` 必須是該行**連續的一段原文**。
- **禁止跨行拼接**，不可以用刪節號（`...` / `…`）串接，
  也不可以把兩行的文字無縫接在一起假裝成一句。
- `line_ref` 必須完整寫成 `{source_id}-0042` 這種格式，**不可以只寫數字或只寫 L0042**。
- `speaker` 一律留空字串 —— 文件沒有發言者。**不要填 "missing"，不要填文件名稱。**
- `quote` 直接照抄原文，不要修正錯字、不要改寫、不要補標點。
- 表格的一列會以 `欄1 | 欄2 | 欄3` 的形式出現，照抄時連 `|` 一起抄。
- 內容若是 `<NAME_01>` `<PHONE_02>` 這種代號，那是已遮罩的個資，
  照抄即可，**不要試圖還原或猜測它原本是什麼**。

【輸出格式】
只輸出下列 JSON，並且用哨兵包起來：

<<<URD_JSON>>>
{
  "pain_points": [],
  "as_is_steps": [{"text": "", "evidence": [{"line_ref": "", "speaker": "", "quote": ""}]}],
  "to_be_wants": [],
  "quant": [{"text": "", "evidence": []}],
  "roles": [{"role": "", "note": ""}],
  "nfr_signals": [{"category": "access|security|performance|availability", "text": "", "evidence": []}],
  "constraints": [{"text": "", "evidence": []}],
  "decisions": [],
  "open_questions": [{"text": ""}]
}
<<<END>>>

【輸出語言】
{output_lang}

【文件片段（第 {chunk_no} / {chunk_total} 段，{first_ref}–{last_ref}）】
{chunk}
