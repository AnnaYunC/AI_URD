"""回填的追問表（Q&A sheet）—— Round 2 的入口。

上一輪產出的訪談大綱可以匯出成一份帶編號的表格（`export/render.to_qa_sheet_markdown`）。
使用者帶去問人、或直接 email 給對方填，填完把同一個檔案丟回 Upload 頁，
這個模組負責把它讀回來。

## 為什麼要有編號

編號讓「上一輪問了哪些、這一輪回了哪些」變成一個**本地算得出來的數字**
（`closure()`）。那是 Round 2 最值得看的一項，而且它一旦交給 AI 就會飄 ——
一個會自己變來變去的進度數字沒有人會信（鐵則 6）。

**要講清楚編號目前不做什麼**：它**不會**把答案自動寫進某個欄位。
答案跟其他事實一樣走 P1 擷取、走本地引文驗證。這不是偷懶 —— 見下面
「不做的事」。實務上落點的線索已經夠強了：必問那一類的題目本身就寫著
欄位名（「請說明「Business KPI」：…」），AI 讀到答案時看得到它。
`QAItem.field_key` 是本地記下來的對照，給統計與日後用，**不是**一條
會自動填欄位的路徑。

## 產出是什麼

一份 `TranscriptDoc`，`kind="qa"`、`source_id="Q1"`、行號 `Q1-0001`。
**刻意沿用逐字稿的結構**：整條追溯鏈（引文本地驗證、Transcript 分頁的
落點、chunk 切分）只依賴「一份 AI 沒改過的、有行號的文字」。換一套結構
就要把那些邏輯再寫一次，而兩套邏輯遲早會不一致（§11.5 對附件也是這樣決定的）。

每一則問答佔一行，格式是 `Q-03 問題 → 答案`。問題留在同一行裡不是贅字：
evidence 驗證比對的是這份正典文字，而 AI 引用答案時很自然會連問題一起
帶到；把問題丟掉會讓那些引文變成「查無此句」。

## 不做的事

**不直接把答案寫進 `Field.value`。** 答案要跟其他事實一起走 P1 擷取、
走本地引文驗證，才會帶著 source / confidence / evidence 四個追溯屬性。
繞過 pipeline 直接寫欄位，等於生出一個沒有出處的內容 —— 那是鐵則 5
被打穿的另一種形狀。`field_key` 只當**提示**送進提示詞，不是指令。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import pii
from .transcript import Line, TranscriptDoc, sniff_format

# 追問表可以是我們匯出的 .md，也可以是使用者貼進 Word 再存回來的 .docx，
# 或從 Excel 另存的 .csv。三種都要吃 —— 使用者拿到表格之後會用什麼工具填，
# 不是我們能決定的，而「格式不對」是最沒有價值的一種擋門。
ACCEPT = (".md", ".markdown", ".txt", ".csv", ".docx")

_QID_RE = re.compile(r"\bQ-(\d{1,3})\b", re.I)


@dataclass
class QAItem:
    qid: str = ""
    question: str = ""
    answer: str = ""
    respondent: str = ""
    field_key: str = ""          # 由上一輪的 outline_questions() 對回來
    line_ref: str = ""


@dataclass
class QASheet:
    filename: str = ""
    items: List[QAItem] = field(default_factory=list)
    doc: Optional[TranscriptDoc] = None
    source_id: str = "Q1"

    @property
    def answered(self) -> List[QAItem]:
        return [i for i in self.items if i.answer.strip()]

    @property
    def unnumbered(self) -> List[QAItem]:
        """填表的人自己在表格裡加的列（沒有 Q-ID）。見 `parse_file`。"""
        return [i for i in self.items if not i.qid]

    def summary(self) -> str:
        n = len(self.answered)
        return "%d 題中有 %d 題填了答案" % (len(self.items), n)


# --------------------------------------------------------------------------
# 解析
# --------------------------------------------------------------------------
def _read_rows(path: str) -> List[str]:
    """把檔案讀成一行一行的純文字。

    **Word 的表格要保住格子邊界。** 逐字稿用的 `_parse_docx()` 會把一列
    併成 `"第一格：其餘幾格連在一起"` —— 那對逐字稿是對的（一列就是一句
    發言），對追問表卻是災難：答案與回答人被黏進同一串，`_split_row()`
    只看得到一格，於是整份表格讀出來「0 題有答案」，而且不拋錯
    （2026-09-14 發現，追問表改出 Word 版時才浮出來）。

    所以表格自己讀，一列還原成 `| 格 | 格 | … |` 交給 `_split_row()`。
    段落照舊收 —— 使用者可能是把 Markdown 貼進 Word 再存回來的。
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx" or sniff_format(path) == "zip":
        try:
            import docx                                     # type: ignore
        except ImportError:
            raise RuntimeError("需要 python-docx 才能讀取 .docx 的追問表")
        d = docx.Document(path)
        rows = [p.text for p in d.paragraphs]
        for tbl in d.tables:
            rows.append("")                 # 表格之間的分界（`parse_file` 靠它判斷在哪一張表裡）
            for row in tbl.rows:
                cells = [" ".join((c.text or "").split()).replace("|", "\\|")
                         for c in row.cells]
                if any(cells):
                    rows.append("| %s |" % " | ".join(cells))
        return rows
    for enc in ("utf-8-sig", "utf-8", "cp950", "big5", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read().splitlines()
        except (UnicodeDecodeError, LookupError):
            continue
    raise RuntimeError("讀不到這個檔案的文字內容")


def _split_row(line: str) -> List[str]:
    """切一列表格。Markdown 的 `|` 與 CSV 的 `,` 都吃。

    跳脫過的 `\\|` 要還原成字面的直線 —— 匯出時為了不讓表格錯位而跳脫，
    讀回來沒還原的話，使用者看到的答案裡會多出反斜線。
    """
    s = line.strip()
    if s.startswith("|"):
        parts = re.split(r"(?<!\\)\|", s)
        cells = [c.strip().replace("\\|", "|") for c in parts]
        # 前後各有一個空字串（開頭與結尾的 `|`）
        if cells and not cells[0]:
            cells = cells[1:]
        if cells and not cells[-1]:
            cells = cells[:-1]
        return cells
    if "," in s:
        return [c.strip().strip('"') for c in s.split(",")]
    return [s]


def _is_separator(cells: List[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c or "") for c in cells)


def _extra_row(cells: List[str]) -> Optional[QAItem]:
    """追問表那張表格裡、沒有 Q-ID 的一列：有問題也有答案才收（見 `parse_file`）。"""
    if len(cells) < 3:
        return None
    question = cells[1]
    answer = cells[3] if len(cells) >= 4 else cells[2]
    respondent = cells[4] if len(cells) >= 5 else ""
    if not (question.strip() and answer.strip()):
        return None
    return QAItem(qid="", question=question, answer=answer, respondent=respondent)


def parse_file(path: str, source_id: str = "Q1", mask_pii: bool = True,
               field_map: Optional[Dict[str, str]] = None) -> QASheet:
    """讀一份填好的追問表。

    `field_map` 是 `{Q-ID: field_key}`，由上一輪的 `outline_questions()` 得到。
    給了就把答案掛回它要補的欄位；**沒給也照樣讀得完**（那時候答案仍然會
    進 P1 擷取，只是少了落點提示）。這一點很重要：使用者可能換了電腦、
    或手上只剩那份表格 —— 不能因為對不到上一輪就整份拒收。
    """
    rows = _read_rows(path)
    items: List[QAItem] = []
    in_qa = False                          # 目前是不是在追問表的那張表格裡
    for raw in rows:
        line = raw.strip()
        if not line or not (line.startswith("|") or "," in line):
            in_qa = False                  # 空行或一般段落：表格結束了
            continue
        cells = _split_row(raw)
        if _is_separator(cells):
            continue
        first = (cells[0] if cells else "").strip()
        if first.lower().replace(" ", "") in ("q-id", "qid"):
            in_qa = True                   # 追問表的表頭
            continue
        m = _QID_RE.search(first)
        if not m:
            # **填表的人自己在表格裡加的列**（2026-11-06）。最自然的做法就是在
            # Word 表格裡多插一列、Q-ID 那一格空著或隨便寫 —— 以前這一列整個
            # 被略過，答案就不見了，而且不拋錯。只收「追問表那張表格裡、有問題
            # 也有答案」的列：其他表格（本次使用的來源）與說明文字一律不收。
            extra = _extra_row(cells) if in_qa else None
            if extra is not None:
                items.append(extra)
            continue                       # 標題、說明、空行一律略過
        qid = "Q-%02d" % int(m.group(1))
        # 匯出的欄序是 Q-ID / 問題 / 會補進 / 答案 / 回答人。
        # 使用者可能刪掉「會補進」那一欄（它對填表的人沒有用），所以不能
        # 靠固定索引取答案 —— 取**最後兩欄**之前的那一段當問題，
        # 並允許只有 `Q-01 | 問題 | 答案` 這種最短的形狀。
        question = cells[1] if len(cells) > 1 else ""
        answer, respondent = "", ""
        if len(cells) >= 5:
            answer, respondent = cells[3], cells[4]
        elif len(cells) == 4:
            answer, respondent = cells[3], ""
        elif len(cells) == 3:
            answer = cells[2]
        items.append(QAItem(qid=qid, question=question, answer=answer,
                            respondent=respondent,
                            field_key=(field_map or {}).get(qid, "")))

    sheet = QASheet(filename=os.path.basename(path), items=items,
                    source_id=source_id)
    sheet.doc = _to_doc(sheet, source_id, mask_pii=mask_pii)
    return sheet


def _to_doc(sheet: QASheet, source_id: str, mask_pii: bool = True) -> TranscriptDoc:
    """把有答案的題目變成一份有行號的正典文字。

    **沒有答案的題目不進來。** 空白代表「這一題還沒問到」，把它寫成一行
    `Q-05 ... →`（後面什麼都沒有）只會讓 AI 有機會把問題本身當成事實擷取
    —— 那會生出一條沒有人講過的需求，正是 §4.1b 在防的事。
    """
    doc = TranscriptDoc(filename=sheet.filename, kind="qa", source_id=source_id)
    for it in sheet.answered:
        n = len(doc.lines) + 1
        it.line_ref = "%s-%04d" % (source_id, n)
        speaker = (it.respondent or "").strip()
        # 沒有 Q-ID 的列（填表的人自己加的）就只寫問題與答案。
        text = ("%s %s → %s" % (it.qid, it.question.strip(), it.answer.strip()) if it.qid
                else "%s → %s" % (it.question.strip(), it.answer.strip()))
        doc.lines.append(Line(ref=it.line_ref, speaker=speaker,
                              text=" ".join(text.split())))
    doc.speakers = []
    for it in sheet.answered:
        sp = (it.respondent or "").strip()
        if sp and sp not in doc.speakers:
            doc.speakers.append(sp)
    doc.char_count = sum(len(l.text) for l in doc.lines)
    from .lang import detect as _detect
    doc.language = _detect("\n".join(l.text for l in doc.lines))
    if mask_pii:
        # 追問表跟逐字稿走**完全相同**的遮罩規則。它一樣會被送進公司的
        # Web AI，而「這份是表格不是逐字稿」不是個資可以不遮的理由。
        from .transcript import apply_mask
        apply_mask(doc)
    return doc


def field_map_of(doc) -> Dict[str, str]:
    """從上一輪的 URD 算出 `{Q-ID: field_key}`。純本地查表。"""
    from export.render import outline_questions
    return {q["qid"]: q.get("field_key", "") for q in outline_questions(doc)}


def closure(sheet: QASheet, doc) -> Tuple[int, int]:
    """這一輪回答了上一輪的幾項缺口。回傳 `(已回答, 總題數)`。

    這是 Round 2 最值得看的一個數字，而且它**必須是本地算的** ——
    「上一輪問了幾題、這一輪回了幾題」是純計數，一旦交給 AI 就會飄，
    而一個會自己變來變去的進度數字沒有人會信。
    """
    # 只數有 Q-ID 的：填表的人自己加的列不是「上一輪問的題目」，算進來的話
    # 會出現「12 題回了 14 題」。它們的答案照樣進正典文字，只是不算 closure。
    numbered = [i for i in sheet.items if i.qid]
    total = len(field_map_of(doc)) if doc is not None else len(numbered)
    return sum(1 for i in sheet.answered if i.qid), max(total, len(numbered))
