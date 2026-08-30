"""參考附件：把 SOP / 表單 / 簡報讀成「有行號的正典文字」。

**刻意沿用 `TranscriptDoc`**，不另外定義資料結構。理由是整條追溯鏈都建立在
「一份 AI 沒改過的、有行號的文字」上面：`core/evidence.py` 的四級判定、
Transcript 分頁的落點、chunk 切分，全部只需要 `lines[].ref/.text`。
換一個結構就要把那些全部再寫一次，而**兩套驗證邏輯遲早會不一致** ——
那正是這個工具最不能出的事。所以附件也是 `TranscriptDoc`，
只是 `kind="document"`、`speaker` 恆空。

行號格式是 `D1-0042`（來源 id + 序號），**故意讓 source_id 可以從 ref 還原**：
AI 常常漏填欄位（§4.3 有一整張表），ref 自帶來源的話，
就算它忘了寫 `source_id` 我們也還救得回來。

支援格式與相依：

| 格式 | 作法 | 新增相依 |
|---|---|---|
| `.txt` / `.md` | 直接讀 | 無 |
| `.csv` | `csv` 模組，走表格遮罩 | 無 |
| `.docx` | python-docx（本來就有），段落 + 表格 | 無 |
| `.xlsx` | zip + XML 自己解，只取值不取格式 | 無 |
| `.pptx` | zip + XML 自己解，取 `a:t` 文字 | 無 |
| `.pdf` | pypdf | **pypdf** |

不自己解 PDF 的理由：PDF 的文字抽取需要字型與編碼表，不是「解個 zip」的等級。
xlsx / pptx 則相反 —— 我們只要文字，那就真的只是解 zip 讀 XML，
為此多背一個 openpyxl 不划算（§10 第 1 項的打包實測還沒做）。
"""

from __future__ import annotations

import csv
import io
import os
import re
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import pii
from .transcript import Line, TranscriptDoc, detect_protection, sniff_format

ACCEPT = (".txt", ".md", ".csv", ".docx", ".xlsx", ".pptx", ".pdf")

KIND_DOCUMENT = "document"


@dataclass
class AttachmentInfo:
    """解析結果的摘要，給 UI 與 log 用。"""
    filename: str = ""
    source_id: str = ""
    fmt: str = ""
    lines: int = 0
    chars: int = 0
    tables: int = 0
    masked_columns: List[str] = field(default_factory=list)
    mask_count: int = 0

    def summary(self) -> str:
        bits = ["%d 行" % self.lines, "%d 字" % self.chars]
        if self.tables:
            bits.append("%d 張表" % self.tables)
        if self.mask_count:
            bits.append("已遮罩 %d 處" % self.mask_count)
        return "　·　".join(bits)


# --------------------------------------------------------------------------
def parse_file(path: str, source_id: str, mask_pii: bool = True
               ) -> Tuple[TranscriptDoc, AttachmentInfo]:
    """讀一個附件。讀不了就丟 RuntimeError（訊息要讓非工程師看得懂）。"""
    ext = os.path.splitext(path)[1].lower()
    protection = detect_protection(path)
    if protection:
        from .transcript import _protected_message
        raise RuntimeError(_protected_message(protection))

    masker = pii.Masker()
    info = AttachmentInfo(filename=os.path.basename(path), source_id=source_id,
                          fmt=ext.lstrip("."))

    if ext in (".txt", ".md"):
        blocks = _from_text(_read_text(path), masker if mask_pii else None, info)
    elif ext == ".csv":
        blocks = _from_csv(path, masker if mask_pii else None, info)
    elif ext == ".docx":
        blocks = _from_docx(path, masker if mask_pii else None, info)
    elif ext == ".xlsx":
        blocks = _from_xlsx(path, masker if mask_pii else None, info)
    elif ext == ".pptx":
        blocks = _from_pptx(path)
    elif ext == ".pdf":
        blocks = _from_pdf(path)
    else:
        # 副檔名不認得時，看內容是不是 zip 型的 OOXML —— 使用者手動改過副檔名
        # 是實測過的常見情況（§4.4）。
        if sniff_format(path) == "docx":
            blocks = _from_docx(path, masker if mask_pii else None, info)
        else:
            raise RuntimeError(
                "不支援這個檔案格式（%s）。目前可以讀：%s。" % (ext or "無副檔名",
                                                        "、".join(ACCEPT)))

    doc = TranscriptDoc(filename=os.path.basename(path))
    doc.kind = KIND_DOCUMENT
    doc.source_id = source_id
    n = 0
    for text in blocks:
        text = str(text or "").strip()
        if not text:
            continue
        n += 1
        doc.lines.append(Line(ref="%s-%04d" % (source_id, n), speaker="", text=text))
    if not doc.lines:
        raise RuntimeError(
            "這個檔案讀不到任何文字。若是掃描件（整頁都是圖），"
            "請先做文字辨識或改附可複製文字的版本。")

    # 純文字類的格式沒有表格結構，改在整份文字上逐格比對。
    if mask_pii and ext in (".pptx", ".pdf"):
        for ln in doc.lines:
            ln.text = masker.mask_text(ln.text)

    doc.mask_table = masker.table
    doc.masked = bool(masker.table)
    doc.char_count = sum(len(l.text) for l in doc.lines)
    from . import lang as _lang
    doc.language = _lang.detect(doc.as_text())

    info.lines = len(doc.lines)
    info.chars = doc.char_count
    info.mask_count = len(masker.table)
    return doc, info


# --------------------------------------------------------------------------
# 各格式
# --------------------------------------------------------------------------
def _read_text(path: str) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp950", "big5", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, LookupError):
            continue
    with open(path, "rb") as f:
        return f.read().decode("utf-8", "replace")


_MD_SEP = re.compile(r"^\|?[\s:|-]{3,}\|?$")


def _from_text(raw: str, masker: Optional[pii.Masker] = None,
               info: Optional[AttachmentInfo] = None) -> List[str]:
    """純文字 / Markdown。**Markdown 表格要走表格遮罩，不能當一般文字。**

    SOP 用 Markdown 寫的時候，權責分工表就是一張 `| 姓名 | 分機 |` 的表 ——
    當成普通文字處理的話，逐格正規表示式抓不到中文姓名，整欄就裸奔了。
    這正是「資料形態」的問題，跟在哪個國家無關。
    """
    lines = [l.rstrip() for l in str(raw or "").replace("\r", "\n").splitlines()]
    out: List[str] = []
    buf: List[List[str]] = []

    def flush():
        if not buf:
            return
        if info is not None and len(buf) >= 2:
            out.extend(_rows_to_lines(buf, masker, info))
        else:
            for r in buf:
                joined = " | ".join(r)
                out.append(masker.mask_text(joined) if masker else joined)
        del buf[:]

    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith("|") and line.count("|") >= 2:
            if _MD_SEP.match(line):          # |---|---| 分隔列，不是資料
                continue
            buf.append([c.strip() for c in line.strip("|").split("|")])
            continue
        flush()
        out.append(masker.mask_text(line) if masker else line)
    flush()
    return out


def _rows_to_lines(rows: Sequence[Sequence[str]], masker: Optional[pii.Masker],
                   info: AttachmentInfo, caption: str = "") -> List[str]:
    """一張表 -> 每列一行文字。表格結構在遮罩之後就沒有用了，攤平成文字即可。"""
    grid = [[str(c or "").strip() for c in r] for r in rows]
    grid = [r for r in grid if any(r)]
    if not grid:
        return []
    if masker is not None:
        grid, cols = pii.mask_rows(grid, masker)
        for c in cols:
            if c not in info.masked_columns:
                info.masked_columns.append(c)
    info.tables += 1
    out = []
    if caption:
        out.append(caption)
    for r in grid:
        out.append(" | ".join(r))
    return out


def _from_csv(path: str, masker: Optional[pii.Masker],
              info: AttachmentInfo) -> List[str]:
    raw = _read_text(path)
    rows = list(csv.reader(io.StringIO(raw)))
    return _rows_to_lines(rows, masker, info)


def _from_docx(path: str, masker: Optional[pii.Masker],
               info: AttachmentInfo) -> List[str]:
    try:
        import docx                                          # type: ignore
    except ImportError:
        raise RuntimeError("需要 python-docx 才能讀 .docx 附件。")
    d = docx.Document(path)
    out: List[str] = []
    for p in d.paragraphs:
        t = p.text.strip()
        if t:
            out.append(masker.mask_text(t) if masker else t)
    for tbl in d.tables:
        rows = [[c.text for c in row.cells] for row in tbl.rows]
        out.extend(_rows_to_lines(rows, masker, info))
    return out


# -- xlsx（zip + XML，不引入 openpyxl）--------------------------------------
_NS_STRIP = re.compile(r"\{[^}]*\}")
_CELL_REF = re.compile(r"^([A-Z]+)(\d+)$")


def _col_index(ref: str) -> int:
    m = _CELL_REF.match(ref or "")
    if not m:
        return 0
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _from_xlsx(path: str, masker: Optional[pii.Masker],
               info: AttachmentInfo) -> List[str]:
    import xml.etree.ElementTree as ET

    out: List[str] = []
    with zipfile.ZipFile(path) as z:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root:
                shared.append("".join(t.text or "" for t in si.iter()
                                      if _NS_STRIP.sub("", t.tag) == "t"))
        names = _sheet_names(z)
        sheets = sorted(n for n in z.namelist()
                        if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        for i, name in enumerate(sheets):
            root = ET.fromstring(z.read(name))
            rows: List[List[str]] = []
            for row in root.iter():
                if _NS_STRIP.sub("", row.tag) != "row":
                    continue
                cells: List[str] = []
                for c in row:
                    if _NS_STRIP.sub("", c.tag) != "c":
                        continue
                    idx = _col_index(c.get("r", ""))
                    while len(cells) < idx:
                        cells.append("")
                    cells.append(_cell_value(c, shared))
                if any(x.strip() for x in cells):
                    rows.append(cells)
            if rows:
                caption = "【工作表：%s】" % (names[i] if i < len(names) else (i + 1))
                out.extend(_rows_to_lines(rows, masker, info, caption))
    return out


def _sheet_names(z: zipfile.ZipFile) -> List[str]:
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(z.read("xl/workbook.xml"))
    except (KeyError, ET.ParseError):
        return []
    return [s.get("name", "") for s in root.iter()
            if _NS_STRIP.sub("", s.tag) == "sheet"]


def _cell_value(c, shared: List[str]) -> str:
    import xml.etree.ElementTree as ET                        # noqa: F401
    kind = c.get("t", "")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in c.iter()
                       if _NS_STRIP.sub("", t.tag) == "t")
    v = next((x for x in c if _NS_STRIP.sub("", x.tag) == "v"), None)
    if v is None or v.text is None:
        return ""
    if kind == "s":
        try:
            return shared[int(v.text)]
        except (ValueError, IndexError):
            return ""
    return v.text


# -- pptx（zip + XML）-------------------------------------------------------
def _from_pptx(path: str) -> List[str]:
    import xml.etree.ElementTree as ET

    out: List[str] = []
    with zipfile.ZipFile(path) as z:
        slides = sorted(
            (n for n in z.namelist()
             if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=lambda n: int(re.search(r"(\d+)", n).group(1)))
        for i, name in enumerate(slides, 1):
            root = ET.fromstring(z.read(name))
            texts = [t.text.strip() for t in root.iter()
                     if _NS_STRIP.sub("", t.tag) == "t" and (t.text or "").strip()]
            if texts:
                out.append("【投影片 %d】" % i)
                out.extend(texts)
    return out


# -- pdf --------------------------------------------------------------------
def _from_pdf(path: str) -> List[str]:
    try:
        from pypdf import PdfReader                           # type: ignore
    except ImportError:
        raise RuntimeError(
            "需要 pypdf 才能讀 PDF 附件。請改附 .docx / .txt，"
            "或請維護者安裝 pypdf。")
    reader = PdfReader(path)
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception:                                     # noqa: BLE001
            raise RuntimeError("這個 PDF 有密碼保護，請先移除密碼再上傳。")
    out: List[str] = []
    for i, page in enumerate(reader.pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:                                     # noqa: BLE001
            text = ""
        lines = [l.strip() for l in text.replace("\r", "\n").splitlines() if l.strip()]
        if lines:
            out.append("【第 %d 頁】" % i)
            out.extend(lines)
    return out
