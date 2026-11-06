"""URD 輸出渲染。

Markdown 為 canonical 格式；HTML 由同一份結構獨立渲染成「自包含單檔」
（inline CSS、無外部資源），可直接寄信或貼上 Wiki。

PRD handoff：Markdown 末尾附一段 HTML 註解區塊，人看 render 後看不到，
下游 AI 讀得到——用來傳遞 scope 邊界、假設與待確認，避免把推測當事實。
"""

from __future__ import annotations

from typing import List

from core import completeness
from core import lang
from core import mermaid
from export import flow_image
from export.labels import label as LBL
from core.schema import (resolve_source, SECTIONS, Requirement, URDDocument, SRC_INFERRED,
                         SRC_MISSING)

BADGE = {"extracted": "Extracted", "inferred": "Inferred", "missing": "Missing"}


def footer_text(doc: URDDocument) -> str:
    """匯出文件的頁尾說明，四種格式共用同一句話。

    **標籤跟著 `Meta.output_lang`，不是 UI 語系**（`export/labels.py`）：
    一位台灣的 HR 可以用中文介面操作，產出一份要寄給 ESMC 的英文 URD。
    """
    # 2026-09-14 之前這裡還附了一句免責聲明：「版面標籤固定為繁體中文」。
    # 那句話是誠實的，但它描述的是一個 bug —— 一份要寄給 ESMC 的英文 URD，
    # 每個空欄位都印著「未取得」。`export/labels.py` 把標籤接上 output_lang
    # 之後，那句免責聲明就不必要了，也不該留著（留著等於在說我們還沒修）。
    return LBL(doc, "footer") % doc.meta.date


def src_kind(doc: URDDocument, src) -> str:
    """來源種類的顯示名稱，跟著文件語言走（`Source.kind_label` 是繁中的）。"""
    return LBL(doc, {"interview": "src_interview",
                     "qa": "src_qa",
                     "req_doc": "src_req_doc"}.get(src.kind, "src_document"))


def source_rows(doc: URDDocument) -> List[tuple]:
    """meta 表裡的來源列 —— **每一份來源各一列，列名就是行號的前綴。**

    匯出裡每一則佐證都寫著 `T1-0030`，而讀者要能查證就必須先知道 T1 是哪一
    份檔案。舊版只有一列 `Source Transcript`，值是 `m.transcript_file`（單一
    字串）：只有一份來源時剛好夠用，**第二輪（T2）或帶參考資料（D1）時就
    完全對不回去了** —— 而逐行可追溯是這個工具唯一的核心價值（§11.1）。
    2026-09-17 審視一份真實輸出時發現這個洞。

    `sources` 是空的（舊 `.urdproj`）就退回原本那一列，行為完全不變。
    四種格式共用這一個函式：各自組一次遲早會有一份漏掉（§4.2a 的教訓）。
    """
    if not doc.sources:
        return [("Source Transcript", doc.meta.transcript_file)]
    out = []
    for s in doc.sources:
        bits = [s.title or "—", src_kind(doc, s)]
        if getattr(s, "round_no", 1) > 1:
            bits.append(LBL(doc, "src_round") % s.round_no)
        out.append((s.id, "　·　".join(bits)))
    return out

# QTextDocument 版面裡流程圖的預設最大寬度（畫面預覽用）。
# PDF 另外給更窄的值 —— A4 扣掉左右邊界只剩約 500pt，見 `_qt_flow`。
QT_FLOW_W = 620


# ==========================================================================
# Markdown
# ==========================================================================
def to_markdown(doc: URDDocument, *, with_evidence: bool = True,
                with_handoff: bool = True,
                solution=None) -> str:
    """`solution` 是 `core.solution.SolutionPreview`，只會出現在 PRD 交接註記裡。

    **刻意不印進文件本體。** 它沒有任何佐證，而收到這份 URD 的人沒有工具
    可以查證（§4.2a 對匯出的同一條判斷）—— 一段排版得跟需求一樣的 AI 推測，
    讀的人會當成有人提出過。交接註記是 HTML 註解，render 後看不到、
    下游 AI 讀得到，而且那一區本來就全部是「關於這份 URD 的後設資訊」。
    """
    m = doc.meta
    ds = completeness.compute(doc)
    L: List[str] = []
    L.append("# %s" % (m.title or "User Requirements Document"))
    L.append("")
    L.append("| | |")
    L.append("|---|---|")
    from core import lang as _lang
    rows = [("URD ID", m.urd_id), ("Requestor", m.requestor_name),
            ("Department", m.department), ("Date", m.date),
            ("Status", m.status)]
    rows += source_rows(doc)
    if getattr(m, "source_lang", ""):
        rows.append(("Transcript Language", _lang.label_of(m.source_lang)))
    for k, v in rows:
        L.append("| %s | %s |" % (k, v or "—"))
    L.append("")
    L.append("> %s" % completeness.summary_line(ds, doc))
    L.append("")

    for spec in SECTIONS:
        L.append("## %s" % spec.title)
        L.append("")
        if spec.kind == "requirement_list":
            L.extend(_md_req_list(doc))
        elif spec.kind == "requirement_detail":
            L.extend(_md_req_detail(doc, with_evidence))
        else:
            for fs in spec.fields:
                f = doc.field(fs.key)
                if f.is_empty() and fs.optional:
                    continue
                L.append("### %s%s" % (fs.label, _unconfirmed_mark(doc, f.evidence)))
                tag = BADGE.get(f.source, "")
                if f.source in (SRC_INFERRED, SRC_MISSING):
                    L.append("")
                    L.append("*[%s]*" % tag)
                L.append("")
                L.extend(_md_value(fs, f, doc))
                if with_evidence:
                    L.extend(_md_evidence(doc, f.evidence))
                L.append("")
        L.extend(_md_notes(doc, spec.key))
        L.append("")

    if with_handoff:
        L.append(_handoff_block(doc, ds, solution))
    return "\n".join(L).rstrip() + "\n"


def _md_evidence(doc: URDDocument, items) -> List[str]:
    """佐證的 Markdown。**只列對得回原文的那些。**

    以前是把 `f.evidence` 整串印出來 —— 包含對不回原文的。收到這份 URD 的人
    會看到一段標著 `L0016` 的引文，回頭查逐字稿卻找不到，而 Markdown 連
    「未能對回原文」的標記都沒有。那不是標示不清，那是給了假的出處。

    查不到的改成一行警訊：告訴讀者這一欄的依據站不住腳，但不假裝它是引文。
    """
    from core import evidence as evcheck
    good, bad = evcheck.cited(items), evcheck.unverified(items)
    out: List[str] = []
    if good:
        out.append("")
        for e in good:
            out.append("> `%s` %s：%s" % (e.line_ref, _who(doc, e), e.quote))
    if bad:
        out.append("")
        out.append("> " + LBL(doc, "evidence_unverified") % len(bad))
    return out


def _md_notes(doc: URDDocument, target: str) -> List[str]:
    """人工補充的 Markdown。用引言區塊並明確標示「（人工）」，
    下游 AI 與審核者都必須一眼看出這段不是從逐字稿擷取的。"""
    notes = doc.notes_for(target)
    if not notes:
        return []
    out = [""]
    for nt in notes:
        if nt.is_empty():
            continue
        body = " ".join((nt.text or "").split("\n"))
        stamp = " ".join(b for b in (nt.author, nt.created_at) if b)
        # 標題單獨成一段小標，跟 URD 欄位一樣是「標題 + 內文」兩層。
        head = "> **%s**" % LBL(doc, "note_human")
        if (nt.title or "").strip():
            head += "　·　**%s**" % nt.title.strip()
        if stamp:
            head += "　_%s_" % stamp
        out.append(head)
        if body:
            out.append("> %s" % body)
        out.append("")
    return out


def _md_value(fs, f, doc) -> List[str]:
    if f.is_empty():
        return ["_%s_" % LBL(doc, "not_obtained")]
    if fs.kind == "list":
        return ["- %s" % x for x in f.value]
    if fs.kind == "table":
        cols = fs.columns or []
        out = ["| %s |" % " | ".join(cols), "|%s|" % "|".join(["---"] * len(cols))]
        for row in f.value:
            cells = [str(row[i]) if i < len(row) else "" for i in range(len(cols))]
            out.append("| %s |" % " | ".join(cells))
        return out
    if fs.kind == "mermaid":
        # Markdown 匯出保留 Mermaid 原始碼（GitHub / Wiki 會自己渲染），
        # 但要拿掉我們自己的座標註解，讓輸出是乾淨的標準 Mermaid。
        return ["```mermaid", mermaid.strip_layout(f.value), "```"]
    return [str(f.value)]


def _md_req_list(doc: URDDocument) -> List[str]:
    if not doc.requirements:
        return ["_%s_" % LBL(doc, "no_requirements"), ""]
    out = ["| ID | Item | Description (User Story) | Priority | Expected (Date & Reason) |",
           "|---|---|---|---|---|"]
    for r in doc.requirements:
        out.append("| %s | %s | %s | %s | %s |" % (
            r.id, r.item, r.description.replace("|", "\\|"),
            _prio(doc, r), r.expected_completion_date or "—"))
    out.append("")
    return out


def _md_req_detail(doc: URDDocument, with_evidence: bool) -> List[str]:
    out: List[str] = []
    for r in doc.requirements:
        out.append("### %s — %s" % (r.id, r.item))
        out.append("")
        out.append("**Priority**: %s　|　**Source**: %s　|　**Confidence**: %s"
                   % (_prio(doc, r), BADGE.get(r.source, "—"), r.confidence))
        out.append("")
        out.append(r.scenario_description or "_%s_" % LBL(doc, "not_obtained"))
        out.append("")
        for title, items, ordered in (("Role", r.roles, False),
                                      ("Preconditions", r.preconditions, False),
                                      ("Main Flow", r.main_flow, True),
                                      ("Exception Flow", r.exception_flow, False),
                                      ("Acceptance Criteria", r.acceptance_criteria, False),
                                      ("Data Fields", r.data_fields, False),
                                      ("Dependencies", r.dependencies, False)):
            if not items:
                continue
            out.append("**%s**" % title)
            out.append("")
            for i, x in enumerate(items, 1):
                out.append(("%d. %s" % (i, x)) if ordered else ("- %s" % x))
            out.append("")
        if r.flow_mermaid:
            out += ["```mermaid", mermaid.strip_layout(r.flow_mermaid), "```", ""]
        if with_evidence:
            out.extend(_md_evidence(doc, r.evidence))
            out.append("")
        out.extend(_md_notes(doc, "req:%s" % r.id))
    return out


def _handoff_block(doc: URDDocument, ds, solution=None) -> str:
    inferred = [fs.label for s in SECTIONS for fs in s.fields
                if doc.field(fs.key).source == SRC_INFERRED]
    _none = LBL(doc, "none")
    lines = [
        "<!-- PRD_HANDOFF_CONTEXT",
        LBL(doc, "handoff_warning"),
        "completeness: %s" % completeness.summary_line(ds, doc),
        "inferred_fields: %s" % ("; ".join(inferred) or _none),
    ]
    lines.append("out_of_scope:")
    lines += (["  - %s" % x for x in (doc.field("out_of_scope").value or [])]
              or ["  - %s" % _none])
    # 人工補充另外開一區。下游 AI 必須分得出哪些是人寫的 ——
    # 它們沒有 evidence，也沒有經過引文驗證。
    lines.append("human_notes:")
    human = ["  - [%s] %s%s"
             % (nt.target,
                ("%s：" % nt.title.strip()) if (nt.title or "").strip() else "",
                " ".join((nt.text or "").split("\n")))
             for nt in doc.notes if not nt.is_empty()]
    lines += human or ["  - %s" % _none]
    # 落地方式另外開一區，理由與 human_notes 完全相同而且更強：它不但沒有
    # evidence，連「有人講過」都不成立 —— 它是 AI 對「這件事該怎麼做」的
    # 推測。所以每一個 key 都掛在 `ai_solution_guess` 底下，而且第一行就是
    # 一句給下游 AI 看的警語（它們也會照字面採信，跟人一樣）。
    if solution is not None:
        from core import solution as _sol
        lines.append("ai_solution_guess:")
        for k, v in _sol.as_handoff(solution, doc.meta.output_lang).items():
            if isinstance(v, list):
                lines.append("  %s:" % k)
                lines += ["    - %s" % " ".join(str(x).split("\n")) for x in v] \
                    or ["    - %s" % _none]
            else:
                lines.append("  %s: %s" % (k, " ".join(str(v).split("\n")) or _none))
    lines.append("-->")
    return "\n".join(lines)


# ==========================================================================
# HTML（自包含單檔）
# ==========================================================================
# 內容少於這個份量就不放目錄：兩三頁的文件翻一下就到了，目錄只是佔版面。
# 導覽本身（Word 的標題、PDF 的書籤、HTML 的錨點）不受影響，一律都有。
# 用內容份量判斷，不用頁數：HTML 沒有頁，同一份文件各格式才會有一樣的結果。
TOC_MIN_SIZE = 3500
# 一張流程圖大約佔掉的份量（文字換算），圖不算字但很佔頁面。
TOC_FLOW_SIZE = 600


def toc_entries(doc: URDDocument) -> List[tuple]:
    """目錄項目 ``(層級, 錨點, 文字)``。**三種格式共用這一份，不要各自組。**

    只有兩層：六個章節，加上 Requirement Detail 底下每一條需求。
    欄位不列，否則目錄會比內容還長。錨點用流水號不用需求編號：編號可能被改，
    而錨點只能有固定幾種字元（Word 的書籤尤其嚴格）。
    """
    out = []
    for spec in SECTIONS:
        out.append((1, "sec-%s" % spec.key, spec.title))
        if spec.kind == "requirement_detail":
            for i, r in enumerate(doc.requirements):
                out.append((2, "req-%d" % i, ("%s  %s" % (r.id, r.item)).strip()))
    return out


def wants_toc(doc: URDDocument) -> bool:
    """這份文件值不值得放目錄。"""
    size = 0
    for spec in SECTIONS:
        for fs in spec.fields:
            f = doc.field(fs.key)
            if fs.kind == "mermaid":
                size += TOC_FLOW_SIZE if f.value else 0
            else:
                size += len(str(f.value or ""))
    for r in doc.requirements:
        size += len(r.item or "") + len(r.description or "") + len(r.scenario_description or "")
        for items in (r.roles, r.preconditions, r.main_flow, r.exception_flow,
                      r.acceptance_criteria, r.data_fields, r.dependencies):
            size += sum(len(str(x)) for x in (items or []))
        size += TOC_FLOW_SIZE if r.flow_mermaid else 0
    return size >= TOC_MIN_SIZE


_CSS = """
:root{--bg:#F8F9FA;--sf:#FFF;--bd:#E0E3E7;--dv:#EEF0F2;--tx:#1F2328;--t2:#5F6368;
--t3:#6E7378;--pr:#1967D2;--gn:#137333;--am:#A85A00;--gy:#646A6F;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);line-height:1.65;
font-family:"Noto Sans TC","Microsoft JhengHei","PingFang TC",sans-serif;font-size:14px}
.wrap{max-width:940px;margin:0 auto;padding:48px 32px 80px}
h1{font-size:28px;font-weight:600;margin:0 0 8px}
h2{font-size:20px;font-weight:600;margin:44px 0 4px;padding-bottom:10px;
border-bottom:1px solid var(--bd)}
h3{font-size:15px;font-weight:600;margin:26px 0 6px}
p{margin:8px 0}
.meta{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;background:var(--sf);
border:1px solid var(--bd);border-radius:8px;padding:20px;margin:20px 0}
.meta div span{display:block;font-size:11px;font-weight:700;letter-spacing:.5px;
color:var(--t2);text-transform:uppercase;margin-bottom:2px}
.summary{background:var(--sf);border:1px solid var(--bd);border-radius:8px;
padding:14px 20px;font-size:13px;color:var(--t2);margin-bottom:8px}
.pill{display:inline-block;border-radius:999px;padding:1px 9px;font-size:11px;
font-weight:700;vertical-align:middle}
.p-extracted{background:#E6F4EA;color:var(--gn)}
.p-inferred{background:#FEF7E0;color:var(--am)}
.p-missing{background:#F1F3F4;color:var(--gy)}
.p-must{background:#FCE8E6;color:#C5221F}
.p-should{background:#FEF7E0;color:var(--am)}
.p-nice{background:#F1F3F4;color:var(--gy)}
.p-custom{background:#F1F3F4;color:#5F6368}
.note{margin:10px 0;padding:10px 12px;background:#FAFBFC;border:1px solid var(--bd);
      border-left:3px solid var(--gy);border-radius:6px;font-size:13px}
.note b{color:#5F6368;font-size:11px;letter-spacing:.04em}
.note .stamp{color:#6E7378;font-size:11px;margin-left:6px}
.ev-warn{color:#A85A00;font-size:12px;margin:6px 0 0 14px}
.note .note-title{font-weight:600;color:#1F2328;margin-top:4px}
table{width:100%;border-collapse:collapse;background:var(--sf);border:1px solid var(--bd);
border-radius:8px;overflow:hidden;margin:10px 0}
th{font-size:11px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;
color:var(--t2);text-align:left;padding:10px 14px;border-bottom:1px solid var(--bd)}
td{padding:10px 14px;border-bottom:1px solid var(--dv);vertical-align:top}
tbody tr:nth-child(even){background:#FAFBFC}
blockquote{margin:8px 0;padding:8px 14px;background:var(--sf);border:1px solid var(--bd);
border-left:2px solid var(--pr);border-radius:6px;color:var(--t2);font-size:13px}
blockquote code{color:var(--pr);font-weight:700}
code,pre{font-family:Consolas,"Noto Sans Mono",monospace;font-size:12px}
pre{background:#FAFBFC;border:1px solid var(--dv);border-radius:6px;padding:14px;
overflow-x:auto;color:var(--t2)}
ul,ol{margin:8px 0;padding-left:22px}
li{margin:3px 0}
.req{background:var(--sf);border:1px solid var(--bd);border-radius:8px;padding:22px;margin:14px 0}
.req h3{margin-top:0}
.rid{font-family:Consolas,monospace;color:var(--pr);font-weight:700;font-size:12px}
.miss{color:var(--t3);font-style:italic}
.foot{margin-top:56px;padding-top:16px;border-top:1px solid var(--bd);
color:var(--t3);font-size:12px}
.toc{background:var(--sf);border:1px solid var(--bd);border-radius:8px;padding:14px 20px;margin:8px 0}
.toc b{display:block;font-size:13px;margin-bottom:6px}
.toc a{display:block;color:var(--pr);text-decoration:none;font-size:13px;padding:2px 0}
.toc a:hover{text-decoration:underline}
.toc a.l2{padding-left:18px;font-size:12px}
html{scroll-behavior:smooth}
h2[id],.req[id]{scroll-margin-top:12px}
"""


def _h(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _pill(src: str) -> str:
    return '<span class="pill p-%s">%s</span>' % (src, BADGE.get(src, src))


def _prio(doc: URDDocument, req: Requirement) -> str:
    """優先級的顯示文字，跟著文件語言走。

    儲存的值是正規化後的正式 label（中文），英文文件要印英文說法 ——
    2026-09-15 公司實測四次全中，英文 URD 的 Priority 欄都是「必要」。
    四種匯出一律走這裡，各自取 `r.priority` 會再分岔一次。
    """
    from core import priority as _p
    return _p.display(req.priority, doc.meta.output_lang)


def _prio_pill(p: str, rank: int = 0) -> str:
    """依 rank 上色。詞彙表可由組織自訂，用 label 當 key 一換用語就全掉回灰色。"""
    if not rank:
        from core import priority as _pri
        _, rank = _pri.normalize(p)
    cls = {1: "must", 2: "should", 3: "nice"}.get(int(rank or 0), "custom")
    return '<span class="pill p-%s">%s</span>' % (cls, _h(p))


def to_html(doc: URDDocument, *, with_evidence: bool = True) -> str:
    m = doc.meta
    ds = completeness.compute(doc)
    P: List[str] = []
    P.append("<h1>%s</h1>" % _h(m.title or "User Requirements Document"))
    P.append('<div class="meta">')
    for k, v in ([("URD ID", m.urd_id), ("Requestor", m.requestor_name),
                  ("Department", m.department), ("Date", m.date)]
                 + source_rows(doc)):
        P.append("<div><span>%s</span>%s</div>" % (_h(k), _h(v or "—")))
    P.append("</div>")
    P.append('<div class="summary">%s</div>' % _h(completeness.summary_line(ds, doc)))
    if wants_toc(doc):
        P.append('<nav class="toc"><b>%s</b>%s</nav>' % (LBL(doc, "toc"), "".join(
            '<a class="l%d" href="#%s">%s</a>' % (lv, a, _h(t))
            for lv, a, t in toc_entries(doc))))

    for spec in SECTIONS:
        P.append('<h2 id="sec-%s">%s</h2>' % (spec.key, _h(spec.title)))
        if spec.kind == "requirement_list":
            P.append(_html_req_list(doc))
        elif spec.kind == "requirement_detail":
            P.append(_html_req_detail(doc, with_evidence))
        else:
            for fs in spec.fields:
                f = doc.field(fs.key)
                if f.is_empty() and fs.optional:
                    continue
                mark = _unconfirmed_mark(doc, f.evidence)
                P.append("<h3>%s %s%s</h3>" % (
                    _h(fs.label), _pill(f.source),
                    ('<span class="pill" style="background:#E8EAF6;color:#3F51B5;">%s</span>'
                     % _h(mark.strip("（）"))) if mark else ""))
                P.append(_html_value(fs, f, doc))
                if with_evidence:
                    P.append(_html_evidence(doc, f.evidence))
        P.append(_html_notes(doc, spec.key))
    P.append('<div class="foot">%s</div>' % _h(footer_text(doc)))
    return ("<!DOCTYPE html><html lang=\"zh-Hant\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>%s</title><style>%s</style></head><body><div class=\"wrap\">%s"
            "</div></body></html>" % (_h(m.title or "URD"), _CSS, "".join(P)))


def _html_value(fs, f, doc) -> str:
    if f.is_empty():
        return '<p class="miss">%s</p>' % LBL(doc, "not_obtained")
    if fs.kind == "list":
        return "<ul>%s</ul>" % "".join("<li>%s</li>" % _h(x) for x in f.value)
    if fs.kind == "table":
        cols = fs.columns or []
        head = "".join("<th>%s</th>" % _h(c) for c in cols)
        rows = "".join("<tr>%s</tr>" % "".join(
            "<td>%s</td>" % _h(row[i] if i < len(row) else "") for i in range(len(cols)))
            for row in f.value)
        return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (head, rows)
    if fs.kind == "mermaid":
        return _html_flow(f.value, fs.label, doc)
    return "<p>%s</p>" % _h(f.value).replace("\n", "<br>")


def _who(doc: URDDocument, ev) -> str:
    """佐證要顯示「誰說的」。文件沒有發言者，改寫來源檔名。

    留空的話匯出會變成「`D1-0007` ：內容」那種看起來像壞掉的樣子，
    而且讀的人無從判斷這句話是人講的還是文件寫的 —— 那正是最需要分辨的事。
    """
    if getattr(ev, "speaker", ""):
        return ev.speaker
    sc = doc.source(resolve_source(getattr(ev, "source_id", ""), ev.line_ref))
    if sc is not None and not sc.is_interview:
        return sc.title or LBL(doc, "reference_doc")
    return ""


def _unconfirmed_mark(doc: URDDocument, items) -> str:
    """只有文件佐證的內容必須標出來。匯出的文件會離開這個工具、
    被主管與廠商看到，標示掉了就等於宣稱有人確認過。"""
    return "（%s）" % LBL(doc, "unconfirmed") if doc.is_document_only(items) else ""


def _html_flow(text: str, label: str = "", doc=None) -> str:
    """HTML 匯出把流程圖畫成內嵌圖片（data URI），畫不出來才退回原始碼。

    內嵌而不是外部檔案：`to_html()` 的定位是「一個可以直接寄出去的單檔」，
    多一個 .png 就會有人只轉寄 html 然後圖破掉。

    三件事是刻意的：

    * `alt` 帶**本地算出來的內容摘要**（`mermaid.summarize`），不是
      「flow diagram」這種等於沒寫的字。看不到圖的人至少知道這張圖多大、
      有沒有分岔。
    * `<figcaption>` 說明這是哪一個欄位的圖 —— 匯出的 HTML 會離開這個工具，
      圖旁邊沒有 UI 可以告訴讀者它是 as-is 還是 to-be。
    * 原始碼收在 `<details>` 裡一起帶走。圖片是渲染結果，Mermaid 才是
      canonical（§7.1）；只給圖等於把唯一的真相留在工具裡。
    """
    clean = mermaid.strip_layout(text)
    uri = flow_image.data_uri(text)
    if not uri:
        return "<pre>%s</pre>" % _h(clean)
    desc = mermaid.summarize(text)
    alt = "；".join(x for x in (label, desc) if x) or "flow diagram"
    out = ['<figure class="flow">',
           '<img src="%s" alt="%s" style="max-width:100%%;height:auto;">' % (uri, _h(alt))]
    if label:
        out.append("<figcaption>%s%s</figcaption>"
                   % (_h(label), ("　·　" + _h(desc)) if desc else ""))
    out.append("<details><summary>%s</summary>" % LBL(doc, "flow_source") +
               "<pre>%s</pre></details>" % _h(clean))
    out.append("</figure>")
    return "".join(out)


def _html_evidence(doc: URDDocument, items) -> str:
    """HTML 的佐證。**只列對得回原文的。** 理由同 `_md_evidence`。"""
    from core import evidence as evcheck
    good, bad = evcheck.cited(items), evcheck.unverified(items)
    out = ["<blockquote><code>%s</code> %s：%s</blockquote>"
           % (_h(e.line_ref), _h(_who(doc, e)), _h(e.quote)) for e in good]
    if bad:
        out.append('<p class="ev-warn">⚠ AI 另外引用了 %d 句話，但在逐字稿裡'
                   '找不到，已不列為佐證。採用這一欄之前請自行確認。</p>' % len(bad))
    return "".join(out)


def _html_notes(doc: URDDocument, target: str) -> str:
    """人工補充的 HTML。中性灰 + 左側細邊條，與 Extracted/Inferred 的配色區隔。"""
    out = []
    for nt in doc.notes_for(target):
        if nt.is_empty():
            continue
        stamp = " ".join(b for b in (nt.author, nt.created_at) if b)
        title = ('<div class="note-title">%s</div>' % _h(nt.title.strip())
                 if (nt.title or "").strip() else "")
        out.append('<div class="note"><b>%s</b>' % LBL(doc, "note_human") +
                   '<span class="stamp">%s</span>%s<div>%s</div></div>'
                   % (_h(stamp), title, _h(nt.text or "").replace("\n", "<br>")))
    return "".join(out)


def _html_req_list(doc: URDDocument) -> str:
    if not doc.requirements:
        return '<p class="miss">%s</p>' % LBL(doc, "no_requirements")
    rows = "".join(
        "<tr><td><span class='rid'>%s</span></td><td>%s</td><td>%s</td><td>%s</td>"
        "<td>%s</td></tr>" % (_h(r.id), _h(r.item), _h(r.description),
                              _prio_pill(_prio(doc, r), r.priority_rank),
                              _h(r.expected_completion_date or "—"))
        for r in doc.requirements)
    return ("<table><thead><tr><th>ID</th><th>Item</th><th>Description (User Story)</th>"
            "<th>Priority</th><th>Expected (Date &amp; Reason)</th></tr></thead><tbody>%s</tbody></table>" % rows)


def _html_req_detail(doc: URDDocument, with_evidence: bool) -> str:
    out = []
    for i, r in enumerate(doc.requirements):
        b = ["<div class='req' id='req-%d'>" % i,
             "<h3><span class='rid'>%s</span>　%s　%s　%s</h3>"
             % (_h(r.id), _h(r.item), _prio_pill(_prio(doc, r)), _pill(r.source))]
        b.append("<p>%s</p>" % (_h(r.scenario_description) or
                                "<span class='miss'>%s</span>" % LBL(doc, "not_obtained")))
        for title, items, ordered in (("Role", r.roles, False),
                                      ("Preconditions", r.preconditions, False),
                                      ("Main Flow", r.main_flow, True),
                                      ("Exception Flow", r.exception_flow, False),
                                      ("Acceptance Criteria", r.acceptance_criteria, False),
                                      ("Data Fields", r.data_fields, False),
                                      ("Dependencies", r.dependencies, False)):
            if not items:
                continue
            tag = "ol" if ordered else "ul"
            b.append("<h3>%s</h3><%s>%s</%s>" % (
                _h(title), tag, "".join("<li>%s</li>" % _h(x) for x in items), tag))
        if r.flow_mermaid:
            b.append(_html_flow(r.flow_mermaid, LBL(doc, "flow_of") % r.id, doc))
        if with_evidence:
            b.append(_html_evidence(doc, r.evidence))
        b.append(_html_notes(doc, "req:%s" % r.id))
        b.append("</div>")
        out.append("".join(b))
    return "".join(out)


def outline_gaps(doc: URDDocument) -> List[dict]:
    """**本地算出**「一定要問的缺口」。不問 AI。

    哪些欄位沒有內容、哪些欄位只有文件佐證，這是純粹的字典查詢 ——
    交給 AI 的話同一份輸入跑兩次會給出不同的清單，而使用者一旦發現
    「該問的問題每次都不一樣」，這份大綱就沒有人會用了（鐵則 6）。

    回傳 [{section, field, kind, why, aspect, field_key}]，
    kind ∈ missing | unconfirmed。

    `aspect` 是**本地查表**得到的訪談面向（`core.aspect`）——
    使用者在會議室是照面向問的，而面向與 URD 欄位本來就對得起來。
    交給 AI 判斷的話同一份輸入跑兩次會分到不同組，那份大綱就沒人敢當議程用。
    """
    from core import aspect as asp
    out: List[dict] = []
    for spec in SECTIONS:
        if spec.kind in ("requirement_list", "requirement_detail"):
            for req in doc.requirements:
                if doc.is_document_only(req.evidence):
                    out.append({
                        "section": spec.title, "field": "%s %s" % (req.id, req.item),
                        "field_key": "", "aspect": asp.of_field("", spec.key),
                        "kind": "unconfirmed",
                        "why": LBL(doc, "gap_req_doc_only")})
            continue
        for fs in spec.fields:
            f = doc.fields.get(fs.key)
            if f is None or f.is_empty():
                if not fs.optional:
                    out.append({"section": spec.title, "field": fs.label,
                                "field_key": fs.key,
                                "aspect": asp.of_field(fs.key, spec.key),
                                "kind": "missing", "why": LBL(doc, "gap_no_content")})
            elif doc.is_document_only(f.evidence):
                out.append({"section": spec.title, "field": fs.label,
                            "field_key": fs.key,
                            "aspect": asp.of_field(fs.key, spec.key),
                            "kind": "unconfirmed",
                            "why": LBL(doc, "doc_only_hint")})
    return out


def outline_questions(doc: URDDocument) -> List[dict]:
    """追問表的**每一題**，依面向排好並掛上穩定編號 `Q-01`、`Q-02`…

    回傳 [{qid, aspect, kind, question, ask, why, section, field_key}]，
    kind ∈ gap（本地算出的必問）| ai（AI 判斷要問人的項目）| user（人自己加的題目）。
    `custom` 為真的是使用者在補齊清單裡新增的題目，Q-ID 一律排在最後。

    **2026-10-15 起題目來自補齊清單**（`core.checklist`）裡類型是「問
    Stakeholders」的那一半。畫面上的 checklist 與這裡同一份資料、同一套
    Q-ID —— 不然畫面上的 Q-03 會對到追問表的另一題。

    **為什麼要編號**：編號是「問完之後把答案帶回來」唯一不需要 AI 的接法。
    追問表匯出時印 `Q-03`，使用者填完丟回來，`core/qa.py` 靠這個編號就知道
    這個答案是為了補哪一欄（`field_key`）—— 純本地查表，同一份輸入跑幾次
    都一樣（鐵則 6）。

    **編號的穩定範圍是「這一份 URD」**，不是跨執行：缺口一旦補上，下一次
    產生的清單本來就不同。使用者把一項改成「修正 URD」也會讓後面的題號
    往前移 —— 追問表屬於它被匯出的那一刻。
    """
    from core import aspect as asp
    from core import checklist as cl
    sc = asp.scheme()
    out: List[dict] = []
    for it in cl.asks(cl.build(doc)):
        gap = it.origin == cl.ORIGIN_GAP
        out.append({
            "qid": it.qid, "aspect": it.aspect,
            "aspect_label": sc.label(it.aspect, doc.meta.output_lang),
            # 「user」= 人自己加的題目（舊版的補問與現在的自訂題目都是）——
            # 算進「AI 建議」就是把人的判斷說成 AI 的。
            "kind": "gap" if gap else ("user" if it.origin in (cl.ORIGIN_USER,
                                                                cl.ORIGIN_CUSTOM) else "ai"),
            "custom": it.origin == cl.ORIGIN_CUSTOM,
            # gap 的 question 是欄位名（追問表「會補進」那一欄要用）；
            # 真正要問的那一句在 ask。
            "question": it.field_label if gap else it.question,
            "ask": it.question if gap else it.question,
            "why": it.detail,
            "section": it.section_title,
            "field_key": it.field_key,
            "gap_kind": it.gap_kind})
    return out


QA_SHEET_HINT = "只填「答案」欄。不要改動 Q-ID，它是答案對回欄位的唯一依據。"

QA_SHEET_COLUMNS = ["Q-ID", "問題", "會補進", "答案", "回答人"]


def qa_sheet_groups(doc: URDDocument) -> List[tuple]:
    """追問表的內容，依面向分組：`[(面向, [[Q-ID, 問題, 會補進, 答案, 回答人], …]), …]`

    **Markdown 與 Word 共用這一份。** 兩個出口各自組一次的話，遲早一邊多
    一題、一邊少一題，而那不會拋錯 —— 使用者只會在兩份檔案之間看到不同的
    題號，然後不知道該信哪一份（§11.6a 對「畫面與匯出」也是這樣決定的）。

    答案與回答人固定留空：那正是要請人填的兩欄。
    """
    groups: List[tuple] = []
    for q in outline_questions(doc):
        target = (q["section"] if q["kind"] != "gap"
                  else "%s（%s）" % (q["question"], q["section"]))
        text = (q["question"] if q["kind"] != "gap"
                else q.get("ask") or LBL(doc, "ask_about") % (q["question"], q["why"]))
        # 自己加的題目自成一組、放在最後（題號本來就排在最後）。放回面向分組
        # 的話，同一個面向的標題會在表格裡出現兩次，而且讀的人分不出哪幾題
        # 是 AI 建議的。
        head = LBL(doc, "qa_group_custom") if q.get("custom") else q["aspect_label"]
        if not groups or groups[-1][0] != head:
            groups.append((head, []))
        groups[-1][1].append([q["qid"], " ".join(str(text).split()),
                              " ".join(str(target).split()), "", ""])
    return groups


def qa_sheet_counts(doc: URDDocument) -> tuple:
    """(總題數, 必問, AI 建議, 補問)。三個出口都要印同一組數字。
    補問是使用者自己加的 —— 算進「AI 建議」就是把人的判斷說成 AI 的。"""
    qs = outline_questions(doc)
    gap = sum(1 for q in qs if q["kind"] == "gap")
    user = sum(1 for q in qs if q["kind"] == "user")
    return len(qs), gap, len(qs) - gap - user, user


def _cell(text: str) -> str:
    """把文字放進 Markdown 表格的一格。

    `|` 一定要跳脫，否則一個問題裡的直線會把那一列切成多欄，
    整張表從那一行開始全部錯位 —— 而 Markdown 不會報錯，只會畫歪。
    """
    return " ".join(str(text or "").split()).replace("|", "\\|")


def _one_line(value) -> str:
    """把欄位值壓成一行。**只壓換行，不截字數**：追問表是拿去問人的，
    「已知內容」少了後半段，對方會以為這份文件只知道這麼多。"""
    if isinstance(value, list):
        flat = []
        for v in value:
            flat.append(" / ".join(str(x) for x in v) if isinstance(v, list) else str(v))
        text = "；".join(flat)
    else:
        text = str(value or "")
    return " ".join(text.split())


# ==========================================================================
# Qt 預覽（QTextBrowser 只支援有限的 rich-text 子集：
# 不支援 flex/grid/border-radius/letter-spacing，因此預覽另走 table-based 版面。
# 匯出用的 to_html() 仍維持現代 CSS，兩者內容一致、樣式各自最佳化。）
# ==========================================================================
_QP = {"extracted": ("#137333", "#E6F4EA"), "inferred": ("#A85A00", "#FEF7E0"),
       "missing": ("#646A6F", "#F1F3F4"), "Must Have": ("#C5221F", "#FCE8E6"),
       "Should Have": ("#A85A00", "#FEF7E0"), "Nice to Have": ("#646A6F", "#F1F3F4")}


def _qpill(text: str, key: str = "") -> str:
    fg, bg = _QP.get(key or text, ("#646A6F", "#F1F3F4"))
    return ('<span style="background-color:%s; color:%s; font-size:11px;">'
            '&nbsp;%s&nbsp;</span>' % (bg, fg, _h(BADGE.get(text, text))))


def _qh(level: int, text: str, extra: str = "", anchor: str = "") -> str:
    size = {1: 22, 2: 17, 3: 13}[level]
    color = "#1F2328"
    top = {1: 0, 2: 22, 3: 14}[level]
    label = ('<a name="%s">%s</a>' % (anchor, _h(text))) if anchor else _h(text)
    return ('<p style="margin-top:%dpx; margin-bottom:4px; font-size:%dpx; '
            'font-weight:600; color:%s;">%s%s</p>'
            % (top, size, color, label, (" " + extra) if extra else ""))


def _qt_toc(doc: URDDocument) -> str:
    """QTextDocument 版的目錄。PDF 的連結由 `pdf_writer` 轉成文件內跳轉。"""
    rows = ['<p style="margin-top:12px; margin-bottom:4px; font-size:13px; font-weight:600;">%s</p>'
            % LBL(doc, "toc")]
    for level, anchor, text in toc_entries(doc):
        rows.append('<p style="margin-top:1px; margin-bottom:1px; margin-left:%dpx; font-size:%dpx;">'
                    '<a href="#%s" style="color:#1967D2; text-decoration:none;">%s</a></p>'
                    % (0 if level == 1 else 16, 12 if level == 1 else 11, anchor, _h(text)))
    return "".join(rows)


def _qtable(cols, rows) -> str:
    head = "".join('<td style="background-color:#F1F3F4; color:#5F6368; font-size:11px;">'
                   '<b>%s</b></td>' % _h(c) for c in cols)
    body = "".join("<tr>%s</tr>" % "".join(
        '<td style="font-size:12px;">%s</td>' % _h(r[i] if i < len(r) else "")
        for i in range(len(cols))) for r in rows)
    return ('<table border="0" cellpadding="6" cellspacing="0" width="100%%" '
            'style="margin-top:6px; margin-bottom:6px;"><tr>%s</tr>%s</table>' % (head, body))


def _qquote(e, doc: URDDocument) -> str:
    return ('<table border="0" cellpadding="6" cellspacing="0" width="100%%">'
            '<tr><td width="3" bgcolor="#1967D2"></td>'
            '<td bgcolor="#FAFBFC" style="font-size:12px; color:#5F6368;">'
            '<font color="#1967D2"><b>%s</b></font>　%s：%s</td></tr></table>'
            % (_h(e.line_ref), _h(_who(doc, e)), _h(e.quote)))


def _qnote(nt, doc) -> str:
    """Qt 預覽版的補充卡片。QTextBrowser 不支援 border-radius 與 flex，
    所以改用 table 畫左側細邊條 —— 與 _qquote 同一套手法。"""
    stamp = " ".join(b for b in (nt.author, nt.created_at) if b)
    title = ('<b>%s</b><br>' % _h(nt.title.strip())) if (nt.title or "").strip() else ""
    return ('<table border="0" cellpadding="6" cellspacing="0" width="100%%">'
            '<tr><td width="3" bgcolor="#646A6F"></td>'
            '<td bgcolor="#FAFBFC" style="font-size:12px; color:#1F2328;">'
            '<font color="#5F6368" size="1"><b>' + LBL(doc, "note_human") + '</b> %s</font><br>%s%s'
            '</td></tr></table>'
            % (_h(stamp), title, _h(nt.text or "").replace("\n", "<br>")))


def _qevidence(doc: URDDocument, items) -> str:
    """QTextDocument 版的佐證。**只列對得回原文的。**"""
    from core import evidence as evcheck
    good, bad = evcheck.cited(items), evcheck.unverified(items)
    out = [_qquote(e, doc) for e in good]
    if bad:
        out.append('<p style="font-size:12px; color:#A85A00;">%s</p>'
                   % (LBL(doc, "evidence_unverified") % len(bad)))
    return "".join(out)


def _qnotes_for(doc: URDDocument, target: str) -> str:
    return "".join(_qnote(nt, doc) for nt in doc.notes_for(target)
                   if not nt.is_empty())


def _qt_flow(text: str, max_w: int = QT_FLOW_W) -> str:
    """QTextDocument 的流程圖。實測它吃 data URI 的 <img>，所以不必註冊 resource。

    這條路徑同時服務 Export 分頁的 inline 預覽與 PDF 匯出（`pdf_writer` 走的是
    同一份 `to_qt_preview`），所以兩邊看到的圖一定一致。

    **width 與 height 必須成對給。** QTextDocument 只給 width 時，height 會
    用圖片的原始像素高度而不是按比例縮放 —— 一張寬 1520 的圖寫成
    `width="640"` 會被畫成 640 寬、900 高，整張縱向拉長。而 `max_w` 要由
    呼叫端給：PDF 的可印寬度（A4 扣掉邊界約 500pt）比畫面預覽窄得多，
    用同一個數字會讓圖片超出紙張右緣被裁掉。兩件事疊起來就是使用者
    2026-09-02 回報的「PDF 圖片會跑版」。
    """
    uri, w, h = flow_image.data_uri_sized(text, width=760)
    if not uri:
        return ('<pre style="background-color:#FAFBFC; color:#5F6368; '
                'font-size:11px;">%s</pre>' % _h(mermaid.strip_layout(text)))
    if w <= 0 or h <= 0:
        return '<p><img src="%s" width="%d"></p>' % (uri, max_w)
    show_w = min(max_w, w)
    show_h = max(1, int(round(show_w * h / float(w))))
    return '<p><img src="%s" width="%d" height="%d"></p>' % (uri, show_w, show_h)


def to_qt_preview(doc: URDDocument, *, with_evidence: bool = True,
                  flow_width: int = QT_FLOW_W) -> str:
    """`flow_width` 是流程圖的最大顯示寬度。

    畫面預覽與 PDF 走同一份 HTML，但**可用寬度差很多**：預覽是幾百 px 的
    QTextBrowser，PDF 是 A4 扣掉左右邊界後約 500pt。給同一個數字的話，
    寬的那一邊留白、窄的那一邊被裁 —— 所以由呼叫端決定。
    """
    m = doc.meta
    ds = completeness.compute(doc)
    # **要有完整的後備清單。** 這裡以前只寫了一種字型（`'Noto Sans TC'`），
    # 沒裝的機器上 Qt 找不到就掉到它自己的預設替代字型——而這是 Export 頁
    # 的即時預覽，正是使用者拿來跟匯出檔對照的那個畫面，字不一樣最容易
    # 在這裡被看出來（2026-09-04 追「工具的字跟 Export 不一樣」時發現）。
    P = ['<body style="font-family:\'Noto Sans TC\',\'Microsoft JhengHei\','
         '\'PingFang TC\',sans-serif; color:#1F2328;">']
    P.append(_qh(1, m.title or "User Requirements Document"))
    meta_rows = [[k, v or "—"] for k, v in
                 ([("URD ID", m.urd_id), ("Requestor", m.requestor_name),
                   ("Department", m.department), ("Date", m.date)]
                  + source_rows(doc))]
    P.append(_qtable(["Field", "Value"], meta_rows))
    P.append('<p style="font-size:12px; color:#5F6368;">%s</p>'
             % _h(completeness.summary_line(ds, doc)))
    if wants_toc(doc):
        P.append(_qt_toc(doc))

    for spec in SECTIONS:
        P.append('<hr>')
        P.append(_qh(2, spec.title, anchor="sec-%s" % spec.key))
        if spec.kind == "requirement_list":
            if not doc.requirements:
                P.append('<p style="color:#6E7378;"><i>%s</i></p>' % LBL(doc, "no_requirements"))
            else:
                P.append(_qtable(["ID", "Item", "Description (User Story)", "Priority",
                   "Expected (Date & Reason)"],
                                 [[r.id, r.item, r.description, _prio(doc, r),
                                   r.expected_completion_date or "—"] for r in doc.requirements]))
        elif spec.kind == "requirement_detail":
            for i, r in enumerate(doc.requirements):
                P.append(_qh(3, "%s — %s" % (r.id, r.item),
                             _qpill(_prio(doc, r)) + " " + _qpill(r.source),
                             anchor="req-%d" % i))
                P.append('<p style="font-size:13px;">%s</p>'
                         % (_h(r.scenario_description) or "<i>%s</i>" % LBL(doc, "not_obtained")))
                # 需求層級的流程圖。Markdown / HTML / DOCX 一直都有，
                # 只有這條路徑漏了 —— 於是 PDF 與 Export 的 inline 預覽
                # 少掉整整一類內容，而且不會有任何錯誤訊息。
                if r.flow_mermaid:
                    P.append(_qt_flow(r.flow_mermaid, flow_width))
                for title, items, ordered in (("Role", r.roles, False),
                                              ("Preconditions", r.preconditions, False),
                                              ("Main Flow", r.main_flow, True),
                                              ("Exception Flow", r.exception_flow, False),
                                              ("Acceptance Criteria", r.acceptance_criteria, False),
                                              ("Data Fields", r.data_fields, False),
                                              ("Dependencies", r.dependencies, False)):
                    if not items:
                        continue
                    P.append('<p style="font-size:11px; color:#5F6368; margin-bottom:2px;">'
                             '<b>%s</b></p>' % _h(title.upper()))
                    tag = "ol" if ordered else "ul"
                    P.append('<%s style="margin-top:0;">%s</%s>'
                             % (tag, "".join('<li style="font-size:12px;">%s</li>' % _h(x)
                                             for x in items), tag))
                if with_evidence:
                    P.append(_qevidence(doc, r.evidence))
                for nt in doc.notes_for("req:%s" % r.id):
                    if not nt.is_empty():
                        P.append(_qnote(nt, doc))
        else:
            for fs in spec.fields:
                f = doc.field(fs.key)
                if f.is_empty() and fs.optional:
                    continue
                P.append(_qh(3, fs.label, _qpill(f.source)))
                if f.is_empty():
                    P.append('<p style="color:#6E7378;"><i>%s</i></p>' % LBL(doc, "not_obtained"))
                elif fs.kind == "list":
                    P.append('<ul style="margin-top:2px;">%s</ul>'
                             % "".join('<li style="font-size:13px;">%s</li>' % _h(x)
                                       for x in f.value))
                elif fs.kind == "table":
                    P.append(_qtable(fs.columns or [], f.value))
                elif fs.kind == "mermaid":
                    P.append(_qt_flow(f.value, flow_width))
                else:
                    P.append('<p style="font-size:13px;">%s</p>'
                             % _h(f.value).replace("\n", "<br>"))
                if with_evidence:
                    P.append(_qevidence(doc, f.evidence))
        # 章節層級的人工補充，四種輸出格式都要有，缺一種就會讓使用者
        # 以為補充沒存進去。
        P.append(_qnotes_for(doc, spec.key))
    P.append("</body>")
    return "".join(P)
