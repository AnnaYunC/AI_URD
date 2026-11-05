"""DOCX 匯出。

用 python-docx 直接建立文件，不套外部範本 —— 公司 URD template 的樣式若之後要對齊，
改這裡的 ``_styles()`` 即可，不需要維護一份 .dotx 檔（範本檔會與程式版本脫節）。

排版原則與 HTML 匯出一致：層次靠字級與間距，不用框線與網底堆疊。
表格用「僅標題列底線 + 交錯列淡底」，與 UI 一致。
"""

from __future__ import annotations

import os
from typing import List, Optional

from core import completeness
from core import mermaid
from core.schema import (SECTIONS, Requirement, URDDocument, SRC_INFERRED,
                         SRC_MISSING)
from export.labels import label as LBL
from export import render as _render
from export.render import _prio, footer_text

BADGE = {"extracted": "Extracted", "inferred": "Inferred", "missing": "Missing"}

# 與 ui/theme.py 對齊的色票（python-docx 用 RGBColor，這裡先存 hex）
C_TEXT = "1F2328"
C_MUTED = "5F6368"
C_FAINT = "6E7378"
C_GREEN = "137333"
C_AMBER = "A85A00"
C_GREY = "646A6F"
C_RED = "C5221F"
C_ROW_ALT = "FAFBFC"
C_LINE = "E0E3E7"

SRC_COLOR = {"extracted": C_GREEN, "inferred": C_AMBER, "missing": C_GREY}
# 依 rank 上色。詞彙表由組織自訂（config/priority_scheme.json），
# 用 label 當 key 一換用語就全部掉回灰色，而且不會報錯。
PRIO_RANK_COLOR = {1: C_RED, 2: C_AMBER, 3: C_GREY}
PRIO_COLOR = {"Must Have": C_RED, "Should Have": C_AMBER, "Nice to Have": C_GREY}


def _prio_color(req) -> str:
    rank = getattr(req, "priority_rank", 0)
    if not rank:
        from core import priority as _pri
        _, rank = _pri.normalize(req.priority)
    return PRIO_RANK_COLOR.get(int(rank or 0), C_GREY)


def _require_docx():
    try:
        import docx  # noqa: F401
        return True
    except ImportError:
        raise RuntimeError(
            "缺少 python-docx，無法匯出 DOCX。請執行：pip install python-docx")


# --------------------------------------------------------------------------
def _shade(cell, hex_color: str):
    """儲存格底色。python-docx 沒有 API，必須直接動 XML。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def _bottom_border(paragraph, hex_color: str = C_LINE, size: int = 6):
    """段落下框線。用來當分隔線，比插入表格乾淨。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    pPr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "6")
    bottom.set(qn("w:color"), hex_color)
    borders.append(bottom)
    pPr.append(borders)


def _run(paragraph, text: str, *, size: int = 10, bold: bool = False,
         color: str = C_TEXT, italic: bool = False, mono: bool = False):
    from docx.shared import Pt, RGBColor
    r = paragraph.add_run(str(text))
    r.font.size = Pt(size)
    r.bold = bold
    r.italic = italic
    r.font.color.rgb = RGBColor.from_string(color)
    if mono:
        r.font.name = "Consolas"
    return r


def _para(doc, text: str = "", *, size: int = 10, bold: bool = False,
          color: str = C_TEXT, italic: bool = False, space_before: int = 0,
          space_after: int = 4, align=None):
    from docx.shared import Pt
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.35
    if align is not None:
        p.alignment = align
    if text:
        _run(p, text, size=size, bold=bold, color=color, italic=italic)
    return p


def _styles(doc, lang_code: str = "zh-TW"):
    """全域字型。中文與英數必須分開設定，否則中文會落到 Times New Roman。

    順序不能顛倒：``style.font.name`` 會順便建出底層的 ``w:rPr`` / ``w:rFonts`` 節點，
    先設它，下一行的 ``rPr.rFonts`` 才不會是 None（實測會丟 AttributeError）。
    這裡仍用 get_or_add 保險，避免日後有人調換順序。
    """
    from docx.oxml.ns import qn
    from docx.shared import Pt
    style = doc.styles["Normal"]
    style.font.name = "Calibri"          # 拉丁字元
    style.font.size = Pt(10)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    # 東亞字型依語言選：日文用微軟正黑體會缺字，德英文則根本用不到這個設定。
    east_asia = {"ja": "Yu Gothic", "zh-TW": "微軟正黑體"}.get(lang_code, "微軟正黑體")
    rfonts.set(qn("w:eastAsia"), east_asia)
    # 標題樣式預設走佈景主題字型：不改的話中文會掉到別的字型，顏色也是藍的。
    # 字級與粗細由各段自己的文字決定，這裡只讓它跟內文同一套字。
    from docx.shared import RGBColor
    for name in ("Heading 1", "Heading 2"):
        hs = doc.styles[name]
        hs.font.name = "Calibri"
        hs.font.color.rgb = RGBColor.from_string(C_TEXT)
        hf = hs.element.get_or_add_rPr().get_or_add_rFonts()
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            hf.attrib.pop(qn("w:%s" % attr), None)
        hf.set(qn("w:eastAsia"), east_asia)


_bookmark_seq = {"n": 0}


def _bookmark_name(anchor: str) -> str:
    """Word 的書籤名稱只能有英數與底線，開頭不能是數字。"""
    return anchor.replace("-", "_")


def _mark_heading(doc, p, level: int, anchor: str):
    """真正的標題＋書籤。

    以前標題只是粗體大字，Word 的「導覽窗格」一項都列不出來（2026-11-06）。
    **只有章節與需求是標題，欄位不是**：欄位也算進來，導覽窗格會長到找不到東西。
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    p.style = doc.styles["Heading %d" % level]
    _bookmark_seq["n"] += 1
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(_bookmark_seq["n"]))
    start.set(qn("w:name"), _bookmark_name(anchor))
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(_bookmark_seq["n"]))
    pPr = p._p.pPr
    if pPr is not None:
        pPr.addnext(start)
    else:
        p._p.insert(0, start)
    p._p.append(end)


def _toc(doc, doc_model):
    """目錄：一行一個連結。**刻意不用 Word 的目錄功能、不放頁碼。**

    Word 的目錄是欄位，頁碼要開檔時更新：不更新就是空的或舊的數字，要更新
    就會跳「這份文件包含可能參照其他檔案的欄位」的提示。這份文件會寄給主管，
    那個提示與錯的頁碼都不該出現。連結直接點就到，左邊還有導覽窗格。
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    _para(doc, LBL(doc_model, "toc"), size=11, bold=True, space_before=8, space_after=3)
    for level, anchor, text in _render.toc_entries(doc_model):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_after = Pt(1)
        pf.left_indent = Pt(0 if level == 1 else 14)
        link = OxmlElement("w:hyperlink")
        link.set(qn("w:anchor"), _bookmark_name(anchor))
        link.set(qn("w:history"), "1")
        run = _run(p, text, size=10 if level == 1 else 9, color="1967D2")
        link.append(run._r)
        p._p.append(link)


def _h1(doc, text: str):
    p = _para(doc, text, size=20, bold=True, space_after=2)
    return p


def _h2(doc, text: str):
    p = _para(doc, text, size=14, bold=True, space_before=18, space_after=6)
    _bottom_border(p)
    return p


def _h3(doc, text: str, badge: str = ""):
    p = _para(doc, "", size=10, space_before=10, space_after=2)
    _run(p, text, size=11, bold=True)
    if badge:
        _run(p, "　" + BADGE.get(badge, badge), size=8,
             color=SRC_COLOR.get(badge, C_GREY), bold=True)
    return p


def _overline(doc, text: str):
    return _para(doc, text.upper(), size=8, bold=True, color=C_MUTED,
                 space_before=8, space_after=2)


def _bullets(doc, items, ordered: bool = False):
    from docx.shared import Pt
    for i, x in enumerate(items, 1):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.left_indent = Pt(14)
        pf.space_after = Pt(2)
        pf.line_spacing = 1.3
        _run(p, ("%d. " % i) if ordered else "• ", size=10, color=C_FAINT)
        _run(p, str(x), size=10)


def _table(doc, cols: List[str], rows: List[List[str]], widths=None):
    from docx.shared import Pt
    t = doc.add_table(rows=1, cols=len(cols))
    t.style = "Table Grid"
    _clear_borders(t)
    hdr = t.rows[0]
    for i, c in enumerate(cols):
        cell = hdr.cells[i]
        cell.text = ""
        _run(cell.paragraphs[0], str(c).upper(), size=8, bold=True, color=C_MUTED)
        _shade(cell, "F1F3F4")
    for ri, row in enumerate(rows):
        cells = t.add_row().cells
        for i in range(len(cols)):
            cells[i].text = ""
            _run(cells[i].paragraphs[0],
                 str(row[i]) if i < len(row) else "", size=9)
            if ri % 2 == 1:
                _shade(cells[i], C_ROW_ALT)
    if widths:
        from docx.shared import Inches
        for ri in t.rows:
            for i, w in enumerate(widths):
                if i < len(ri.cells):
                    ri.cells[i].width = Inches(w)
    _para(doc, "", space_after=2)
    return t


def _clear_borders(table):
    """Table Grid 會畫滿格線，與設計語言不符；只留標題列底線。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement("w:%s" % edge)
        if edge in ("insideH", "bottom", "top"):
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), "4")
            el.set(qn("w:color"), C_LINE)
        else:
            el.set(qn("w:val"), "none")
            el.set(qn("w:sz"), "0")
        borders.append(el)
    tblPr.append(borders)


def _flow(doc, text: str):
    """流程圖插成圖片。畫不出來就退回 Mermaid 原始碼 —— 降級可以，掉內容不行。

    寫成暫存檔再 add_picture：python-docx 也吃 file-like，但暫存檔在
    圖片壞掉時比較容易查（檔案還在，可以直接開來看）。
    """
    from export import flow_image

    raw = flow_image.png_bytes(text)
    if not raw:
        _para(doc, mermaid.strip_layout(text), size=8, color=C_MUTED)
        return
    import tempfile
    from docx.shared import Inches

    fd, path = tempfile.mkstemp(suffix=".png")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        doc.add_picture(path, width=Inches(6.2))
    except Exception:                                       # noqa: BLE001
        _para(doc, mermaid.strip_layout(text), size=8, color=C_MUTED)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _quote(doc, ev):
    from docx.shared import Pt
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Pt(14)
    pf.space_after = Pt(2)
    _run(p, ev.line_ref, size=8, bold=True, color="1967D2", mono=True)
    _run(p, "　%s：%s" % (ev.speaker, ev.quote), size=9, color=C_MUTED)


# --------------------------------------------------------------------------
def write(doc_model: URDDocument, path: str, *, with_evidence: bool = True) -> str:
    _require_docx()
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches

    d = docx.Document()
    _styles(d, getattr(doc_model.meta, "output_lang", "zh-TW"))
    for s in d.sections:
        s.left_margin = s.right_margin = Inches(0.9)
        s.top_margin = s.bottom_margin = Inches(0.8)

    m = doc_model.meta
    ds = completeness.compute(doc_model)

    _h1(d, m.title or "User Requirements Document")
    _para(d, completeness.summary_line(ds), size=9, color=C_MUTED, space_after=10)

    from core import lang as _lang
    meta_rows = [["URD ID", m.urd_id], ["Requestor", m.requestor_name],
                 ["Department", m.department], ["Date", m.date],
                 ["Status", m.status]]
    meta_rows += [[k, v or "—"] for k, v in _render.source_rows(doc_model)]
    if getattr(m, "source_lang", ""):
        meta_rows.append(["Transcript Language", _lang.label_of(m.source_lang)])
    _table(d, ["Field", "Value"], meta_rows, widths=[1.8, 4.6])
    if _render.wants_toc(doc_model):
        _toc(d, doc_model)

    for spec in SECTIONS:
        _mark_heading(d, _h2(d, spec.title), 1, "sec-%s" % spec.key)
        if spec.kind == "requirement_list":
            _req_list(d, doc_model)
        elif spec.kind == "requirement_detail":
            _req_detail(d, doc_model, with_evidence)
        else:
            for fs in spec.fields:
                f = doc_model.field(fs.key)
                if f.is_empty() and fs.optional:
                    continue
                _h3(d, fs.label, f.source)
                if f.is_empty():
                    _para(d, LBL(doc_model, "not_obtained"), italic=True, color=C_FAINT)
                elif fs.kind == "list":
                    _bullets(d, f.value)
                elif fs.kind == "table":
                    _table(d, fs.columns or [], f.value)
                elif fs.kind == "mermaid":
                    _flow(d, str(f.value))
                else:
                    _para(d, str(f.value))
                if with_evidence:
                    _evidence(d, f.evidence, doc_model)
        _notes(d, doc_model, spec.key)

    _para(d, "", space_before=16)
    foot = _para(d, "", space_after=0)
    _bottom_border(foot)
    _para(d, footer_text(doc_model), size=8, color=C_FAINT)

    d.save(path)
    return path


def _evidence(doc, items, doc_model):
    """佐證。**只列對得回原文的。**

    以前是整串印出來，對不回原文的只在後面加一句「[引文未能對回原文]」——
    但它仍然長得像一則引文、仍然帶著行號。收到這份 DOCX 的人會拿那個行號
    回去查逐字稿，然後找不到。查不到的改成一行警訊，不假裝它是引文。
    """
    from core import evidence as evcheck
    good, bad = evcheck.cited(items), evcheck.unverified(items)
    for e in good:
        _quote(doc, e)
    if bad:
        from docx.shared import Pt
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Pt(14)
        _run(p, LBL(doc_model, "evidence_unverified") % len(bad),
             size=8, color=C_AMBER, bold=True)


def _notes(d, doc_model: URDDocument, target: str):
    """人工補充。中性灰底、左側細邊條，刻意不用綠 / 琥珀 ——
    那兩色在本產品代表 Extracted / Inferred，混用會讓來源分類失去意義。"""
    items = [nt for nt in doc_model.notes_for(target) if not nt.is_empty()]
    for nt in items:
        stamp = " ".join(b for b in (nt.author, nt.created_at) if b)
        t = d.add_table(rows=1, cols=1)
        cell = t.rows[0].cells[0]
        _shade(cell, "FAFBFC")
        p = cell.paragraphs[0]
        _run(p, LBL(doc_model, "note_human"), size=8, bold=True, color="5F6368")
        if stamp:
            _run(p, "　" + stamp, size=8, color="6E7378")
        # 標題自己一段並加粗 —— 跟 URD 欄位一樣的「標題 + 內文」結構。
        if (nt.title or "").strip():
            _run(cell.add_paragraph(), nt.title.strip(), size=10, bold=True)
        if (nt.text or "").strip():
            _run(cell.add_paragraph(), nt.text, size=10)
        _clear_borders(t)


def _req_list(d, doc_model: URDDocument):
    if not doc_model.requirements:
        _para(d, LBL(doc_model, "no_requirements"), italic=True, color=C_FAINT)
        return
    rows = [[r.id, r.item, r.description, _prio(doc_model, r),
             r.expected_completion_date or "—"] for r in doc_model.requirements]
    _table(d, ["ID", "Item", "Description (User Story)", "Priority",
                   "Expected (Date & Reason)"],
           rows, widths=[0.7, 1.3, 3.0, 0.9, 0.8])


def _req_detail(d, doc_model: URDDocument, with_evidence: bool):
    for i, r in enumerate(doc_model.requirements):
        p = _para(d, "", space_before=12, space_after=1)
        _run(p, r.id, size=9, bold=True, color="1967D2", mono=True)
        _run(p, "　%s" % r.item, size=12, bold=True)
        _mark_heading(d, p, 2, "req-%d" % i)
        # 優先級與來源另起一行：放在標題裡的話，導覽窗格每一條都會多掛這兩個字。
        tags = _para(d, "", space_after=2)
        tags.paragraph_format.keep_with_next = True
        _run(tags, _prio(doc_model, r), size=8, bold=True, color=_prio_color(r))
        _run(tags, "　%s" % BADGE.get(r.source, ""), size=8, bold=True,
             color=SRC_COLOR.get(r.source, C_GREY))
        _bottom_border(tags)

        _overline(d, "Scenario Description")
        _para(d, r.scenario_description or LBL(doc_model, "not_obtained"),
              italic=not r.scenario_description,
              color=C_TEXT if r.scenario_description else C_FAINT)

        for title, items, ordered in (("Role", r.roles, False),
                                      ("Preconditions", r.preconditions, False),
                                      ("Main Flow", r.main_flow, True),
                                      ("Exception Flow", r.exception_flow, False),
                                      ("Acceptance Criteria", r.acceptance_criteria, False),
                                      ("Data Fields", r.data_fields, False),
                                      ("Dependencies", r.dependencies, False)):
            if not items:
                continue
            _overline(d, title)
            _bullets(d, items, ordered)

        if r.flow_mermaid:
            _overline(d, "Flow")
            _flow(d, r.flow_mermaid)

        if with_evidence:
            _evidence(d, r.evidence, doc_model)

        _notes(d, doc_model, "req:%s" % r.id)


# --------------------------------------------------------------------------
# 追問表：要讓人**填**的那一份
# --------------------------------------------------------------------------
def write_qa_sheet(doc_model: URDDocument, path: str) -> str:
    """把追問表寫成一份真的能填的 Word 表格。

    以前只有 Markdown。對我們很方便，對要填的人不是 —— 使用者回報
    「md 格式不便於操作」（2026-09-14）。實務上這份表會 email 給用人主管
    或受訪者填，而 `| Q-01 | … |` 這種東西多數人不知道是什麼，更不用說
    在裡面打字還要小心不要弄壞直線。Word 的表格是他們每天在用的東西。

    **Markdown 不移除**：貼進 Teams、貼進 GitHub 時它仍然是最好的格式。
    兩者的題目來自 `render.qa_sheet_groups()` 同一份，不會各自漂移。

    往返是閉合的：`core/qa.py` 讀得回 `.docx`（`ACCEPT` 本來就收），
    答案欄留白就是「這一題還沒問到」。
    """
    _require_docx()
    import docx
    from docx.shared import Inches, Pt


    d = docx.Document()
    _styles(d, getattr(doc_model.meta, "output_lang", "zh-TW"))
    for s in d.sections:
        s.left_margin = s.right_margin = Inches(0.7)
        s.top_margin = s.bottom_margin = Inches(0.8)

    m = doc_model.meta
    _h1(d, "%s — %s" % (LBL(doc_model, "qa_title"), m.title or m.urd_id))
    if not doc_model.has_interview():
        # 沒有訪談時這份表就是主產出（§11.6）。「這不是 URD」必須寫在
        # 最上面 —— 拿著一份標滿「未經訪談確認」的東西去見主管，
        # 比不給還糟。
        _para(d, LBL(doc_model, "qa_no_interview"), size=9, bold=True, color=C_MUTED)
    _para(d, LBL(doc_model, "qa_hint"), size=9, color=C_MUTED)
    _para(d, LBL(doc_model, "qa_howto"), size=9, color=C_MUTED)
    src = (LBL(doc_model, "list_sep").join(s.title for s in doc_model.sources)
           or m.transcript_file)
    _para(d, LBL(doc_model, "source_line") % (src, m.department or "—", m.date),
          size=9, color=C_FAINT)

    groups = _render.qa_sheet_groups(doc_model)
    if not groups:
        _para(d, LBL(doc_model, "qa_no_gaps"), italic=True, color=C_FAINT)
        d.save(path)
        return path

    # 答案欄要明顯比其他欄寬 —— 那是唯一要動筆的地方，窄了會讓人以為
    # 只能寫幾個字。Q-ID 反過來要窄，它只有六個字元。
    widths = [0.62, 2.75, 1.45, 2.35, 0.78]
    for aspect, rows in groups:
        _para(d, "", space_before=6)
        _h2(d, aspect)
        _table(d, _qa_columns(doc_model), rows, widths=widths)

    # 已經從文件讀到的現況要跟著帶去會議室：訪談時是拿著它逐項核對
    # 「我看到的現況是這樣，對嗎？」—— 只給問題不給現況，受訪者得從零
    # 講一遍，那場會議會長很多。這一段本來只在訪談大綱裡，2026-09-14
    # 大綱收掉之後搬過來 —— **收掉一個出口不等於可以少掉內容。**
    known = []
    for spec in SECTIONS:
        if spec.kind in ("requirement_list", "requirement_detail"):
            continue
        for fs in spec.fields:
            f = doc_model.fields.get(fs.key)
            if f is None or f.is_empty() or not doc_model.is_document_only(f.evidence):
                continue
            known.append((fs.label, _render._one_line(f.value)))
    if known:
        _para(d, "", space_before=10)
        _h2(d, LBL(doc_model, "qa_known"))
        _para(d, LBL(doc_model, "qa_known_hint"), size=9, color=C_MUTED)
        _bullets(d, ["%s：%s" % (lab, val) for lab, val in known])

    if doc_model.sources:
        _para(d, "", space_before=8)
        _h2(d, LBL(doc_model, "qa_sources"))
        _table(d, [LBL(doc_model, "qa_src_id"), LBL(doc_model, "qa_src_kind"),
                   LBL(doc_model, "qa_src_title")],
               [[s.id, _src_kind(doc_model, s), s.title] for s in doc_model.sources],
               widths=[0.8, 1.2, 4.0])

    total, gap, ai, user = _render.qa_sheet_counts(doc_model)
    _para(d, "", space_before=10)
    _para(d, (LBL(doc_model, "qa_count_user") % (total, gap, ai, user)) if user
          else (LBL(doc_model, "qa_count") % (total, gap, ai)),
          size=9, color=C_MUTED)
    _para(d, footer_text(doc_model), size=8, color=C_FAINT)
    d.save(path)
    return path


def _src_kind(doc_model: URDDocument, src) -> str:
    """來源種類的顯示名稱，跟著文件語言走。

    `Source.kind_label` 是繁中的，而它會印進追問表的「本次使用的來源」——
    那份表是拿去給受訪者填的，2026-09-15 實測英文版整張表只剩這一格是中文。
    """
    return _render.src_kind(doc_model, src)


def _qa_columns(doc_model: URDDocument) -> List[str]:
    """追問表的欄位標題，跟著文件語言走。

    **這張表跟 URD 不同：讀它的人要在上面寫字。** 一位 ESMC 的主管收到一份
    欄位寫著「問題／會補進／答案／回答人」的表格，連哪一欄該填都看不出來。
    """
    return [LBL(doc_model, k) for k in ("qa_col_id", "qa_col_question",
                                      "qa_col_target", "qa_col_answer",
                                      "qa_col_respondent")]


def write_intake(form, path: str) -> str:
    """Intake Form 的 Word 版。**送 IT 的單子多數時候要可列印、可轉寄。**

    內容來自 `intake_render.content()`，與 Markdown / HTML / PDF 是同一份
    組裝結果 —— 四種格式不各自拼裝，理由見那個模組的 docstring。
    """
    _require_docx()
    import docx
    from docx.shared import Inches
    from . import intake_render

    d = docx.Document()
    _styles(d)
    for s in d.sections:
        s.left_margin = s.right_margin = Inches(0.9)
        s.top_margin = s.bottom_margin = Inches(0.8)

    _h1(d, intake_render.title_of(form))
    for kind, title, payload in intake_render.content(form):
        if kind == "meta":
            _table(d, ["Field", "Value"], [[k, v] for k, v in payload],
                   widths=[1.8, 4.6])
            continue
        _h2(d, title)
        if kind == "bullets":
            if payload:
                for b in payload:
                    _para(d, "・" + b, size=10)
            else:
                _para(d, intake_render.EMPTY, size=10, color=C_MUTED)
        elif kind == "inline":
            _para(d, payload or intake_render.EMPTY, size=10,
                  color=C_TEXT if payload else C_MUTED)
        elif kind == "numbered":
            if payload:
                for i, k in enumerate(payload, 1):
                    _para(d, "%d. %s" % (i, k), size=10)
            else:
                _para(d, intake_render.EMPTY, size=10, color=C_MUTED)
        elif kind == "table":
            _table(d, ["Field", "Value"], [[k, v] for k, v in payload],
                   widths=[2.2, 4.2])
        else:
            raise KeyError("DOCX 沒有處理 %r 這種區塊" % kind)

    d.save(path)
    return path
