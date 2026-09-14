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
from core.schema import (resolve_source, SECTIONS, Requirement, URDDocument, SRC_INFERRED,
                         SRC_MISSING)

BADGE = {"extracted": "Extracted", "inferred": "Inferred", "missing": "Missing"}


def footer_text(doc: URDDocument) -> str:
    """匯出文件的頁尾說明，四種格式共用同一句話。

    2026-09-04 發現：`export/` 整個目錄沒有任何 i18n（不 import
    `core.i18n`、零 `tr()` 呼叫），版面上的標籤（已確認、佐證、頁尾…）
    一律是繁體中文，只有 AI 產出的欄位內容會依 `output_lang` 變成目標
    語言——完整把 export/ 在地化是大工程（見 AI_CONTEXT_URD_Studio.md
    §10 第 5 項），不在這次打包前補；但至少不能讓非中文使用者誤以為
    整份文件都是目標語言，那是「變弱但畫面照舊」（§11.1）。所以先加
    這一句最小成本的誠實聲明：`output_lang` 不是 zh-TW 時才出現。
    """
    text = "由 URD Studio 產出　·　%s　·　所有 Inferred 欄位為 AI 推導，請於採用前確認。" % doc.meta.date
    code = getattr(doc.meta, "output_lang", "") or lang.DEFAULT
    if code != lang.DEFAULT:
        text += "　·　版面標籤固定為繁體中文，內容依所選輸出語言（%s）產生。" % lang.label_of(code)
    return text

# QTextDocument 版面裡流程圖的預設最大寬度（畫面預覽用）。
# PDF 另外給更窄的值 —— A4 扣掉左右邊界只剩約 500pt，見 `_qt_flow`。
QT_FLOW_W = 620


# ==========================================================================
# Markdown
# ==========================================================================
def to_markdown(doc: URDDocument, *, with_evidence: bool = True,
                with_appendix: bool = True, with_handoff: bool = True) -> str:
    m = doc.meta
    ds = completeness.compute(doc)
    L: List[str] = []
    L.append("# %s" % (m.title or "User Requirements Document"))
    L.append("")
    L.append("| | |")
    L.append("|---|---|")
    from core import lang as _lang
    rows = [("URD ID", m.urd_id), ("Requestor", m.requestor_name),
            ("Location", m.location), ("Date", m.date),
            ("Version", m.version), ("Status", m.status),
            ("Source Transcript", m.transcript_file)]
    if getattr(m, "source_lang", ""):
        rows.append(("Transcript Language", _lang.label_of(m.source_lang)))
    for k, v in rows:
        L.append("| %s | %s |" % (k, v or "—"))
    L.append("")
    L.append("> %s" % completeness.summary_line(ds))
    L.append("")

    for spec in SECTIONS:
        if spec.key == "appendix" and not with_appendix:
            continue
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
                L.extend(_md_value(fs, f))
                if with_evidence:
                    L.extend(_md_evidence(doc, f.evidence))
                L.append("")
        L.extend(_md_notes(doc, spec.key))
        L.append("")

    if with_handoff:
        L.append(_handoff_block(doc, ds))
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
        out.append("> ⚠ AI 另外引用了 %d 句話，但**在逐字稿裡找不到**，"
                   "已不列為佐證。採用這一欄之前請自行確認。" % len(bad))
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
        head = "> **補充說明（人工）**"
        if (nt.title or "").strip():
            head += "　·　**%s**" % nt.title.strip()
        if stamp:
            head += "　_%s_" % stamp
        out.append(head)
        if body:
            out.append("> %s" % body)
        out.append("")
    return out


def _md_value(fs, f) -> List[str]:
    if f.is_empty():
        return ["_未取得_"]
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
        return ["_尚未產生需求_", ""]
    out = ["| ID | Item | Description (User Story) | Priority | Expected |",
           "|---|---|---|---|---|"]
    for r in doc.requirements:
        out.append("| %s | %s | %s | %s | %s |" % (
            r.id, r.item, r.description.replace("|", "\\|"),
            r.priority, r.expected_completion_date or "—"))
    out.append("")
    return out


def _md_req_detail(doc: URDDocument, with_evidence: bool) -> List[str]:
    out: List[str] = []
    for r in doc.requirements:
        out.append("### %s — %s" % (r.id, r.item))
        out.append("")
        out.append("**Priority**: %s　|　**Source**: %s　|　**Confidence**: %s"
                   % (r.priority, BADGE.get(r.source, "—"), r.confidence))
        out.append("")
        out.append(r.scenario_description or "_未取得_")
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


def _handoff_block(doc: URDDocument, ds) -> str:
    inferred = [fs.label for s in SECTIONS for fs in s.fields
                if doc.field(fs.key).source == SRC_INFERRED]
    oq = doc.field("open_questions").value or []
    asm = doc.field("assumptions").value or []
    lines = [
        "<!-- PRD_HANDOFF_CONTEXT",
        "本區塊供下游 AI 產出 PRD 時參考，請勿當作使用者已確認的事實。",
        "completeness: %s" % completeness.summary_line(ds),
        "inferred_fields: %s" % ("; ".join(inferred) or "無"),
        "open_questions:",
    ]
    lines += ["  - %s" % q for q in oq] or ["  - 無"]
    lines.append("assumptions:")
    lines += ["  - %s" % a for a in asm] or ["  - 無"]
    lines.append("out_of_scope:")
    lines += ["  - %s" % x for x in (doc.field("out_of_scope").value or [])] or ["  - 無"]
    # 人工補充另外開一區。下游 AI 必須分得出哪些是人寫的 ——
    # 它們沒有 evidence，也沒有經過引文驗證。
    lines.append("human_notes:")
    human = ["  - [%s] %s%s"
             % (nt.target,
                ("%s：" % nt.title.strip()) if (nt.title or "").strip() else "",
                " ".join((nt.text or "").split("\n")))
             for nt in doc.notes if not nt.is_empty()]
    lines += human or ["  - 無"]
    lines.append("-->")
    return "\n".join(lines)


# ==========================================================================
# HTML（自包含單檔）
# ==========================================================================
_CSS = """
:root{--bg:#F8F9FA;--sf:#FFF;--bd:#E0E3E7;--dv:#EEF0F2;--tx:#1F2328;--t2:#5F6368;
--t3:#9AA0A6;--pr:#1A73E8;--gn:#1E8E3E;--am:#B06000;--gy:#80868B;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);line-height:1.65;
font-family:"Microsoft JhengHei","Noto Sans TC","PingFang TC",sans-serif;font-size:14px}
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
.p-must{background:#FCE8E6;color:#D93025}
.p-should{background:#FEF7E0;color:var(--am)}
.p-nice{background:#F1F3F4;color:var(--gy)}
.p-custom{background:#F1F3F4;color:#5F6368}
.note{margin:10px 0;padding:10px 12px;background:#FAFBFC;border:1px solid var(--bd);
      border-left:3px solid var(--gy);border-radius:6px;font-size:13px}
.note b{color:#5F6368;font-size:11px;letter-spacing:.04em}
.note .stamp{color:#9AA0A6;font-size:11px;margin-left:6px}
.ev-warn{color:#B06000;font-size:12px;margin:6px 0 0 14px}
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
"""


def _h(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _pill(src: str) -> str:
    return '<span class="pill p-%s">%s</span>' % (src, BADGE.get(src, src))


def _prio_pill(p: str, rank: int = 0) -> str:
    """依 rank 上色。詞彙表可由組織自訂，用 label 當 key 一換用語就全掉回灰色。"""
    if not rank:
        from core import priority as _pri
        _, rank = _pri.normalize(p)
    cls = {1: "must", 2: "should", 3: "nice"}.get(int(rank or 0), "custom")
    return '<span class="pill p-%s">%s</span>' % (cls, _h(p))


def to_html(doc: URDDocument, *, with_evidence: bool = True,
            with_appendix: bool = True) -> str:
    m = doc.meta
    ds = completeness.compute(doc)
    P: List[str] = []
    P.append("<h1>%s</h1>" % _h(m.title or "User Requirements Document"))
    P.append('<div class="meta">')
    for k, v in (("URD ID", m.urd_id), ("Requestor", m.requestor_name),
                 ("Location", m.location), ("Date", m.date),
                 ("Version", m.version), ("Source Transcript", m.transcript_file)):
        P.append("<div><span>%s</span>%s</div>" % (_h(k), _h(v or "—")))
    P.append("</div>")
    P.append('<div class="summary">%s</div>' % _h(completeness.summary_line(ds)))

    for spec in SECTIONS:
        if spec.key == "appendix" and not with_appendix:
            continue
        P.append("<h2>%s</h2>" % _h(spec.title))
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
                P.append(_html_value(fs, f))
                if with_evidence:
                    P.append(_html_evidence(doc, f.evidence))
        P.append(_html_notes(doc, spec.key))
    P.append('<div class="foot">%s</div>' % _h(footer_text(doc)))
    return ("<!DOCTYPE html><html lang=\"zh-Hant\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>%s</title><style>%s</style></head><body><div class=\"wrap\">%s"
            "</div></body></html>" % (_h(m.title or "URD"), _CSS, "".join(P)))


def _html_value(fs, f) -> str:
    if f.is_empty():
        return '<p class="miss">未取得</p>'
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
        return _html_flow(f.value, fs.label)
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
        return sc.title or "參考文件"
    return ""


def _unconfirmed_mark(doc: URDDocument, items) -> str:
    """只有文件佐證的內容必須標出來。匯出的文件會離開這個工具、
    被主管與廠商看到，標示掉了就等於宣稱有人確認過。"""
    return "（未經訪談確認）" if doc.is_document_only(items) else ""


def _html_flow(text: str, label: str = "") -> str:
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
    out.append("<details><summary>流程圖原始碼（Mermaid）</summary>"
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
        out.append('<div class="note"><b>補充說明（人工）</b>'
                   '<span class="stamp">%s</span>%s<div>%s</div></div>'
                   % (_h(stamp), title, _h(nt.text or "").replace("\n", "<br>")))
    return "".join(out)


def _html_req_list(doc: URDDocument) -> str:
    if not doc.requirements:
        return '<p class="miss">尚未產生需求</p>'
    rows = "".join(
        "<tr><td><span class='rid'>%s</span></td><td>%s</td><td>%s</td><td>%s</td>"
        "<td>%s</td></tr>" % (_h(r.id), _h(r.item), _h(r.description),
                              _prio_pill(r.priority, r.priority_rank),
                              _h(r.expected_completion_date or "—"))
        for r in doc.requirements)
    return ("<table><thead><tr><th>ID</th><th>Item</th><th>Description (User Story)</th>"
            "<th>Priority</th><th>Expected</th></tr></thead><tbody>%s</tbody></table>" % rows)


def _html_req_detail(doc: URDDocument, with_evidence: bool) -> str:
    out = []
    for r in doc.requirements:
        b = ["<div class='req'>",
             "<h3><span class='rid'>%s</span>　%s　%s　%s</h3>"
             % (_h(r.id), _h(r.item), _prio_pill(r.priority), _pill(r.source))]
        b.append("<p>%s</p>" % (_h(r.scenario_description) or
                                "<span class='miss'>未取得</span>"))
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
            b.append(_html_flow(r.flow_mermaid, "%s 流程" % r.id))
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
                        "why": "這條需求只有參考文件佐證，沒有任何人提出過"})
            continue
        for fs in spec.fields:
            f = doc.fields.get(fs.key)
            if f is None or f.is_empty():
                if not fs.optional:
                    out.append({"section": spec.title, "field": fs.label,
                                "field_key": fs.key,
                                "aspect": asp.of_field(fs.key, spec.key),
                                "kind": "missing", "why": "目前完全沒有內容"})
            elif doc.is_document_only(f.evidence):
                out.append({"section": spec.title, "field": fs.label,
                            "field_key": fs.key,
                            "aspect": asp.of_field(fs.key, spec.key),
                            "kind": "unconfirmed",
                            "why": "只有參考文件佐證。文件寫的是現行規定，"
                                   "不代表這是使用者想要的"})
    return out


def outline_questions(doc: URDDocument) -> List[dict]:
    """訪談大綱的**每一題**，依面向排好並掛上穩定編號 `Q-01`、`Q-02`…

    回傳 [{qid, aspect, kind, question, why, section, field_key}]，
    kind ∈ gap（本地算出的必問）| ai（AI 建議追問）。

    **為什麼要編號**：編號是「問完之後把答案帶回來」唯一不需要 AI 的接法。
    追問表匯出時印 `Q-03`，使用者填完丟回來，`core/qa.py` 靠這個編號就知道
    這個答案是為了補哪一欄（`field_key`）—— 純本地查表，同一份輸入跑幾次
    都一樣（鐵則 6）。沒有它的話，答案要落到哪一欄就只能問 AI，而那正是
    這個工具最不該交給 AI 的一類判斷。

    **編號的穩定範圍是「這一份 URD」**，不是跨執行。缺口一旦補上，下一次
    產生的清單本來就不同 —— 追問表屬於它被匯出的那一輪，不會、也不應該
    跨輪沿用。
    """
    from core import aspect as asp
    sc = asp.scheme()

    by_aspect: dict = {}
    for g in outline_gaps(doc):
        by_aspect.setdefault(g.get("aspect") or asp.OTHER, []).append(("gap", g))
    for st in doc.analysis.strategy:
        key = asp.normalize(getattr(st, "aspect", "") or "")
        if key == asp.OTHER and st.section:
            key = asp.of_field("", st.section)
        by_aspect.setdefault(key, []).append(("ai", st))

    out: List[dict] = []
    for a in sc.aspects:
        rows = by_aspect.get(a.key) or []
        # 同一個面向裡先列必問再列建議，與 `to_outline_markdown()` 一致。
        # 兩邊順序不同的話，畫面上的 Q-05 會對到追問表的另一題。
        for kind in ("gap", "ai"):
            for k, item in rows:
                if k != kind:
                    continue
                if kind == "gap":
                    out.append({
                        "qid": "", "aspect": a.key, "aspect_label": a.label,
                        "kind": "gap",
                        "question": item["field"], "why": item["why"],
                        "section": item["section"],
                        "field_key": item.get("field_key", ""),
                        "gap_kind": item["kind"]})
                else:
                    out.append({
                        "qid": "", "aspect": a.key, "aspect_label": a.label,
                        "kind": "ai",
                        "question": item.question, "why": item.rationale or "",
                        "section": item.section or "", "field_key": "",
                        "gap_kind": ""})
    for n, q in enumerate(out, 1):
        q["qid"] = "Q-%02d" % n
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
        target = (q["section"] if q["kind"] == "ai"
                  else "%s（%s）" % (q["question"], q["section"]))
        text = (q["question"] if q["kind"] == "ai"
                else "請說明「%s」：%s" % (q["question"], q["why"]))
        if not groups or groups[-1][0] != q["aspect_label"]:
            groups.append((q["aspect_label"], []))
        groups[-1][1].append([q["qid"], " ".join(str(text).split()),
                              " ".join(str(target).split()), "", ""])
    return groups


def qa_sheet_counts(doc: URDDocument) -> tuple:
    """(總題數, 必問, AI 建議)。三個出口都要印同一組數字。"""
    qs = outline_questions(doc)
    gap = sum(1 for q in qs if q["kind"] == "gap")
    return len(qs), gap, len(qs) - gap


def to_qa_sheet_markdown(doc: URDDocument) -> str:
    """可回填的**追問表**：把訪談大綱變成一份帶編號、能填答案的表格。

    這是 Round 2 的入口。以前的大綱是一條死路 —— AI 列出「必問 12 項」，
    使用者帶去問完，回來的答案**沒有任何機制接得回去**，只能自己看著
    逐字稿重打一遍。有了編號的表格之後：帶去會議室填、或直接 email 給
    對方填，填完丟回 Upload 頁，它就成為這一輪的一份正典來源，答案跟
    逐字稿裡的每一句話一樣可以被引用、被本地驗證。

    答案**不會**被自動塞進某個欄位（理由見 `core/qa.py`）—— 但每一題都
    寫著它要補哪一欄，所以線索留在題目本身，人與 AI 都讀得到。

    格式刻意用 Markdown 表格而不是 CSV/xlsx：使用者要能直接看、直接改、
    貼進 Teams 或 email 也不會跑版，而 `core/qa.py` 解析它只需要標準函式庫。
    """
    m = doc.meta
    qs = outline_questions(doc)
    L = ["# 追問表 — %s" % (m.title or m.urd_id), ""]
    L.append("> **填法**：%s" % QA_SHEET_HINT)
    L.append("> 填完存檔，回到 URD Studio 的 Upload 頁，用「加入追問表」把這個檔案加進來。")
    L.append("> 沒問到的題目留白就好 —— 空白會被當成「這一題還沒有答案」，不會亂猜。")
    L.append("")
    L.append("來源：%s　·　%s　·　%s" % (
        "、".join(s.title for s in doc.sources) or m.transcript_file,
        m.location, m.date))
    L.append("")
    if not qs:
        L += ["_沒有待追問的項目：每個必填欄位都有訪談佐證，AI 也沒有其他建議。_", ""]
        return "\n".join(L).rstrip() + "\n"

    for aspect, rows in qa_sheet_groups(doc):
        L += ["", "## %s" % aspect, "",
              "| %s |" % " | ".join(QA_SHEET_COLUMNS),
              "|%s|" % "|".join(["---"] * len(QA_SHEET_COLUMNS))]
        for r in rows:
            L.append("| %s |" % " | ".join(_cell(c) for c in r))
    total, gap, ai = qa_sheet_counts(doc)
    L += ["", "---", "",
          "共 %d 題（必問 %d、AI 建議 %d）" % (total, gap, ai), ""]
    return "\n".join(L).rstrip() + "\n"


def _cell(text: str) -> str:
    """把文字放進 Markdown 表格的一格。

    `|` 一定要跳脫，否則一個問題裡的直線會把那一列切成多欄，
    整張表從那一行開始全部錯位 —— 而 Markdown 不會報錯，只會畫歪。
    """
    return " ".join(str(text or "").split()).replace("|", "\\|")


def to_outline_markdown(doc: URDDocument) -> str:
    """訪談大綱 —— 沒有訪談時，這才是真正的主產出（§11.6）。

    刻意**不叫**「追問清單」：那個名字聽起來像 URD 的附屬品。
    只有文件的時候，工具產不出 URD，能交付的就是這一份
    「已經從文件摸清什麼 ＋ 還必須問人什麼」。

    內容是兩層拼起來的：
      1. `outline_gaps()` —— 本地算出的缺口，決定性、可重現、一定要問。
      2. `doc.analysis.strategy` —— AI 給的質性追問題目，補充用。
    兩層分開列並標明出處，使用者才知道哪些是機器算的、哪些是 AI 建議的。
    """
    m = doc.meta
    has_iv = doc.has_interview()
    L = ["# 訪談大綱 — %s" % (m.title or m.urd_id), ""]
    if has_iv:
        L.append("> 這份清單是 URD 的補充：以下欄位仍需要向使用者確認。")
    else:
        L.append("> **這不是 URD。** 本次沒有訪談逐字稿，"
                 "工具只能從參考文件摸清現況，")
        L.append("> 以下每一項都**必須向人確認**之後，才會成為需求。")
    L.append("")
    L.append("來源：%s　·　%s　·　%s" % (
        "、".join(s.title for s in doc.sources) or m.transcript_file,
        m.location, m.date))
    L.append("")

    gaps = outline_gaps(doc)
    missing = [g for g in gaps if g["kind"] == "missing"]
    unconf = [g for g in gaps if g["kind"] == "unconfirmed"]

    # **主軸是面向，不是 Section。** 使用者在會議室是照面向問的：
    # 先把業務目標問完、再問流程、再問權限，同一類一次問完，
    # 受訪者的思路才不會被打斷（2026-09-02 使用者說明）。
    # 每一題底下仍然標出它會補進 URD 的哪一欄 —— 問到之後才知道往哪裡填。
    # **順序與編號一律走 `outline_questions()`。** 這裡曾經自己再排一次序，
    # 而追問表也排一次 —— 兩份各自維護的排序遲早會分岔，屆時畫面上的
    # Q-05 會對到追問表的另一題，而且不會有任何錯誤訊息。
    from core import aspect as asp
    sc = asp.scheme()
    qs = outline_questions(doc)
    by_aspect = {}
    for q in qs:
        by_aspect.setdefault(q["aspect"], []).append(q)

    if not qs:
        L += ["_沒有缺口：每個必填欄位都有訪談佐證，AI 也沒有其他建議。_", ""]

    for a in sc.aspects:
        rows = by_aspect.get(a.key)
        if not rows:
            continue
        L.append("## %s" % a.label)
        if a.hint:
            L.append("")
            L.append("_%s_" % a.hint)
        L.append("")
        must = [q for q in rows if q["kind"] == "gap"]
        ask = [q for q in rows if q["kind"] == "ai"]
        if must:
            L.append("**必問（本地計算，不是 AI 推測）**")
            L.append("")
            for q in must:
                mark = "只有文件佐證" if q["gap_kind"] == "unconfirmed" else "沒有資料"
                L.append("- [ ] `%s` **%s**（%s）— %s"
                         % (q["qid"], q["question"], mark, q["section"]))
                L.append("      _%s_" % q["why"])
            L.append("")
        if ask:
            L.append("**AI 建議追問**")
            L.append("")
            for q in ask:
                L.append("- [ ] `%s` %s" % (q["qid"], q["question"]))
                if q["why"]:
                    L.append("      _%s_" % q["why"])
            L.append("")

    unconf = [g for g in gaps if g["kind"] == "unconfirmed"]
    if unconf:
        # 已經從文件讀到的東西要一起帶去會議室：訪談時是拿著它逐項核對
        # 「我看到的現況是這樣，對嗎？」—— 只給問題不給現況，
        # 受訪者得從零開始講一遍，那場會議會長很多。
        L += ["## 已從文件掌握的現況", "",
              "以下內容來自參考文件，**尚未經任何人確認**，訪談時請逐項核對：", ""]
        for spec in SECTIONS:
            if spec.kind in ("requirement_list", "requirement_detail"):
                continue
            for fs in spec.fields:
                f = doc.fields.get(fs.key)
                if f is None or f.is_empty() or not doc.is_document_only(f.evidence):
                    continue
                L.append("- **%s**：%s" % (fs.label, _one_line(f.value)))
        L.append("")

    if doc.sources:
        L += ["## 附錄：本次使用的來源", "", "| 代號 | 種類 | 檔名 |", "|---|---|---|"]
        for src in doc.sources:
            L.append("| %s | %s | %s |" % (src.id, src.kind_label, src.title))
        L.append("")

    L.append("---")
    L.append("")
    L.append("必問 %d 項　·　AI 建議追問 %d 題" % (len(gaps), len(doc.analysis.strategy)))
    L.append("")
    return "\n".join(L).rstrip() + "\n"


def _one_line(value) -> str:
    """把欄位值壓成一行。大綱是拿去問人的，不需要完整內文。"""
    if isinstance(value, list):
        flat = []
        for v in value:
            flat.append(" / ".join(str(x) for x in v) if isinstance(v, list) else str(v))
        text = "；".join(flat)
    else:
        text = str(value or "")
    text = " ".join(text.split())
    return text if len(text) <= 90 else text[:88] + "…"


# ==========================================================================
# Qt 預覽（QTextBrowser 只支援有限的 rich-text 子集：
# 不支援 flex/grid/border-radius/letter-spacing，因此預覽另走 table-based 版面。
# 匯出用的 to_html() 仍維持現代 CSS，兩者內容一致、樣式各自最佳化。）
# ==========================================================================
_QP = {"extracted": ("#1E8E3E", "#E6F4EA"), "inferred": ("#B06000", "#FEF7E0"),
       "missing": ("#80868B", "#F1F3F4"), "Must Have": ("#D93025", "#FCE8E6"),
       "Should Have": ("#B06000", "#FEF7E0"), "Nice to Have": ("#80868B", "#F1F3F4")}


def _qpill(text: str, key: str = "") -> str:
    fg, bg = _QP.get(key or text, ("#80868B", "#F1F3F4"))
    return ('<span style="background-color:%s; color:%s; font-size:11px;">'
            '&nbsp;%s&nbsp;</span>' % (bg, fg, _h(BADGE.get(text, text))))


def _qh(level: int, text: str, extra: str = "") -> str:
    size = {1: 22, 2: 17, 3: 13}[level]
    color = "#1F2328"
    top = {1: 0, 2: 22, 3: 14}[level]
    return ('<p style="margin-top:%dpx; margin-bottom:4px; font-size:%dpx; '
            'font-weight:600; color:%s;">%s%s</p>'
            % (top, size, color, _h(text), (" " + extra) if extra else ""))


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
            '<tr><td width="3" bgcolor="#1A73E8"></td>'
            '<td bgcolor="#FAFBFC" style="font-size:12px; color:#5F6368;">'
            '<font color="#1A73E8"><b>%s</b></font>　%s：%s</td></tr></table>'
            % (_h(e.line_ref), _h(_who(doc, e)), _h(e.quote)))


def _qnote(nt) -> str:
    """Qt 預覽版的補充卡片。QTextBrowser 不支援 border-radius 與 flex，
    所以改用 table 畫左側細邊條 —— 與 _qquote 同一套手法。"""
    stamp = " ".join(b for b in (nt.author, nt.created_at) if b)
    title = ('<b>%s</b><br>' % _h(nt.title.strip())) if (nt.title or "").strip() else ""
    return ('<table border="0" cellpadding="6" cellspacing="0" width="100%%">'
            '<tr><td width="3" bgcolor="#80868B"></td>'
            '<td bgcolor="#FAFBFC" style="font-size:12px; color:#1F2328;">'
            '<font color="#5F6368" size="1"><b>補充說明（人工）</b> %s</font><br>%s%s'
            '</td></tr></table>'
            % (_h(stamp), title, _h(nt.text or "").replace("\n", "<br>")))


def _qevidence(doc: URDDocument, items) -> str:
    """QTextDocument 版的佐證。**只列對得回原文的。**"""
    from core import evidence as evcheck
    good, bad = evcheck.cited(items), evcheck.unverified(items)
    out = [_qquote(e, doc) for e in good]
    if bad:
        out.append('<p style="font-size:12px; color:#B06000;">'
                   '⚠ AI 另外引用了 %d 句話，但在逐字稿裡找不到，已不列為佐證。'
                   '採用這一欄之前請自行確認。</p>' % len(bad))
    return "".join(out)


def _qnotes_for(doc: URDDocument, target: str) -> str:
    return "".join(_qnote(nt) for nt in doc.notes_for(target)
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
                  with_appendix: bool = True, flow_width: int = QT_FLOW_W) -> str:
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
    P = ['<body style="font-family:\'Microsoft JhengHei\',\'Noto Sans TC\','
         '\'PingFang TC\',sans-serif; color:#1F2328;">']
    P.append(_qh(1, m.title or "User Requirements Document"))
    meta_rows = [[k, v or "—"] for k, v in
                 (("URD ID", m.urd_id), ("Requestor", m.requestor_name),
                  ("Location", m.location), ("Date", m.date),
                  ("Version", m.version), ("Source Transcript", m.transcript_file))]
    P.append(_qtable(["Field", "Value"], meta_rows))
    P.append('<p style="font-size:12px; color:#5F6368;">%s</p>'
             % _h(completeness.summary_line(ds)))

    for spec in SECTIONS:
        if spec.key == "appendix" and not with_appendix:
            continue
        P.append('<hr>')
        P.append(_qh(2, spec.title))
        if spec.kind == "requirement_list":
            if not doc.requirements:
                P.append('<p style="color:#9AA0A6;"><i>尚未產生需求</i></p>')
            else:
                P.append(_qtable(["ID", "Item", "Description (User Story)", "Priority", "Expected"],
                                 [[r.id, r.item, r.description, r.priority,
                                   r.expected_completion_date or "—"] for r in doc.requirements]))
        elif spec.kind == "requirement_detail":
            for r in doc.requirements:
                P.append(_qh(3, "%s — %s" % (r.id, r.item),
                             _qpill(r.priority) + " " + _qpill(r.source)))
                P.append('<p style="font-size:13px;">%s</p>'
                         % (_h(r.scenario_description) or "<i>未取得</i>"))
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
                        P.append(_qnote(nt))
        else:
            for fs in spec.fields:
                f = doc.field(fs.key)
                if f.is_empty() and fs.optional:
                    continue
                P.append(_qh(3, fs.label, _qpill(f.source)))
                if f.is_empty():
                    P.append('<p style="color:#9AA0A6;"><i>未取得</i></p>')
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
