"""個資遮罩規則。逐字稿與參考附件共用同一份。

**為什麼要獨立成一個模組**：`MASK_RULES` 原本只服務逐字稿，那是「對話」——
風險是偶爾提到某人的手機。參考附件完全是另一回事：一份 SOP 的附錄常常直接是
人員名冊、分機表、簽核權限表，Excel 更是。**整欄的姓名電話一次送進公司 Web AI**
跟「偶爾提到一次」不是同一個量級的事，而且跟在哪個國家無關 ——
逐格套用正規表示式抓不到中文姓名，抓不到就是整欄裸奔。

所以這裡有兩層：

1. **逐格比對**（`mask_text`）—— 身分證、工號、email、電話、金額。與原本相同。
2. **依欄位標題整欄遮罩**（`mask_rows`）—— 標題寫「姓名」的那一欄，
   不管內容長什麼樣一律遮掉。**標題是最可靠的訊號**：中文姓名沒有可靠的
   pattern，但「姓名」這兩個字有。

遮罩是可還原的（`mask_table` 保留對照，僅存在本地），所以寧可多遮 ——
誤遮一個欄位只是讓 AI 少看到一些資訊，漏遮一欄是個資外洩。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------
# 逐格規則
# --------------------------------------------------------------------------
MASK_RULES = [
    ("ID", re.compile(r"\b[A-Z][12]\d{8}\b")),                      # 身分證
    ("EMP", re.compile(r"\b[A-Za-z]{0,2}\d{6,8}\b")),               # 工號
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")),
    ("PHONE", re.compile(r"\b09\d{2}[- ]?\d{3}[- ]?\d{3}\b")),
    ("MONEY", re.compile(r"(?:NT\$|\$|USD ?)\s?[\d,]{4,}")),
]

# --------------------------------------------------------------------------
# 欄位標題 -> 標籤。比對時一律小寫、去空白後做「包含」判斷。
#
# 只列中文與英文：目前測試範圍限台灣（見 AI_CONTEXT §10 第 2 項），
# 日德文欄位標題要等那一項解禁時一起補，**不要現在偷偷加半套**。
# --------------------------------------------------------------------------
HEADER_PII: List[Tuple[str, Tuple[str, ...]]] = [
    ("ID", ("身分證", "身份證", "identity", "national id", "ssn")),
    ("EMP", ("員編", "工號", "員工編號", "人員編號", "employee id", "emp no",
             "employee no", "staff id", "badge")),
    ("EMAIL", ("email", "e-mail", "電子郵件", "電子信箱", "信箱", "mail")),
    ("PHONE", ("電話", "手機", "分機", "連絡方式", "聯絡方式", "phone", "tel",
               "mobile", "extension", "ext.")),
    ("ADDR", ("地址", "住址", "戶籍", "address")),
    ("NAME", ("姓名", "名字", "員工姓名", "申請人", "承辦人", "負責人", "簽核人",
              "主管", "填表人", "name", "employee", "staff", "owner", "approver",
              "requester", "manager")),
    ("BIRTH", ("生日", "出生", "birth", "dob")),
    ("SALARY", ("薪資", "月薪", "年薪", "薪酬", "底薪", "salary", "compensation",
                "pay rate")),
]


def header_tag(header: str) -> Optional[str]:
    """欄位標題對應到哪一種個資；認不出來回 None。"""
    h = re.sub(r"\s+", "", str(header or "")).lower()
    if not h:
        return None
    for tag, keys in HEADER_PII:
        for k in keys:
            if k in h:
                return tag
    return None


class Masker:
    """一份文件的遮罩狀態。代號在同一份文件內連號，同樣的原文共用同一個代號。"""

    def __init__(self, table: Optional[Dict[str, str]] = None):
        self.table: Dict[str, str] = table if table is not None else {}
        self._counters: Dict[str, int] = {}
        self._reverse: Dict[str, str] = {}
        # 先把既有對照吃進來，續用同一份 mask_table 時代號才不會撞號。
        for token, raw in self.table.items():
            self._reverse[raw] = token
            m = re.match(r"<([A-Z]+)_(\d+)>$", token)
            if m:
                tag, n = m.group(1), int(m.group(2))
                self._counters[tag] = max(self._counters.get(tag, 0), n)

    def token_for(self, raw: str, tag: str) -> str:
        raw = str(raw)
        if raw in self._reverse:
            return self._reverse[raw]
        self._counters[tag] = self._counters.get(tag, 0) + 1
        token = "<%s_%02d>" % (tag, self._counters[tag])
        self._reverse[raw] = token
        self.table[token] = raw
        return token

    def mask_text(self, text: str) -> str:
        """逐格比對，跟逐字稿用的是同一組規則。"""
        out = str(text or "")
        for tag, rx in MASK_RULES:
            out = rx.sub(lambda m, tag=tag: self.token_for(m.group(0), tag), out)
        return out

    def mask_cell(self, value: str, tag: Optional[str]) -> str:
        """一格。`tag` 有值代表這整欄都被標題判定為個資，內容一律換掉。"""
        v = str(value or "")
        if not v.strip():
            return v
        if tag:
            return self.token_for(v.strip(), tag)
        return self.mask_text(v)


def mask_rows(rows: Sequence[Sequence[str]], masker: Masker,
              has_header: bool = True) -> Tuple[List[List[str]], List[str]]:
    """遮罩一張表。回傳 (遮好的列, 被整欄遮掉的標題)。

    第一列當標題。**沒有標題的表就只做逐格比對** —— 猜標題比不猜更危險，
    猜錯會把一整欄有用的流程說明變成 `<NAME_01>`。
    """
    grid = [list(r) for r in rows]
    if not grid:
        return grid, []

    tags: List[Optional[str]] = [None] * max(len(r) for r in grid)
    masked_cols: List[str] = []
    start = 0
    if has_header:
        head = grid[0]
        for i, h in enumerate(head):
            t = header_tag(h)
            if t:
                tags[i] = t
                masked_cols.append(str(h).strip())
        start = 1

    for r in range(start, len(grid)):
        for c in range(len(grid[r])):
            grid[r][c] = masker.mask_cell(grid[r][c],
                                          tags[c] if c < len(tags) else None)
    return grid, masked_cols


def summarize(masker: Masker) -> str:
    """給 log 與 UI 用的一行摘要。"""
    if not masker.table:
        return "未偵測到個資"
    counts: Dict[str, int] = {}
    for token in masker.table:
        m = re.match(r"<([A-Z]+)_", token)
        if m:
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    label = {"ID": "身分證", "EMP": "工號", "EMAIL": "Email", "PHONE": "電話",
             "MONEY": "金額", "NAME": "姓名", "ADDR": "地址", "BIRTH": "生日",
             "SALARY": "薪資"}
    parts = ["%s %d" % (label.get(k, k), v) for k, v in sorted(counts.items())]
    return "已遮罩 %d 處（%s）" % (len(masker.table), "、".join(parts))
