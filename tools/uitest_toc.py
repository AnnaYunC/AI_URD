"""匯出文件的導覽：Word 的標題與目錄、PDF 的書籤與連結、HTML 的連結。

守的是**不拋錯**的失敗（2026-11-06 使用者要求加目錄）：

* 目錄連到不存在的地方。點了沒反應，文件看起來完全正常。
* PDF 的連結還是 Qt 寫的「開啟網址 #x」：畫面上是連結，點了什麼都不會發生。
* 書籤指到錯的頁。
* Word 的標題樣式把中文換成別的字型、把字變成藍色。
* Word 目錄用欄位做，開檔跳提示或出現錯的頁碼。
* 欄位也變成標題，導覽窗格長到找不到東西。

字型有意義 PDF 才有內容，所以這支走真實平台（testrun 的 REAL_PLATFORM）。
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unicodedata
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                            # noqa: BLE001
    pass

FAILS = []
TMP = tempfile.mkdtemp(prefix="urd_toc_")


def check(ok: bool, what: str, detail: str = ""):
    print("  [%s] %s%s" % ("OK" if ok else "NG", what, ("  " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(what)


def _docs():
    """(長文件, 短文件)。長的走 mock pipeline，是真實會匯出的形狀。"""
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Field, Meta, Requirement, URDDocument

    box = {}
    w = PipelineWorker(Meta(title="長文件", output_lang="zh-TW"),
                       tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt")),
                       MockProvider(delay=0))
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.run()
    long_doc = box["p"].doc
    short = URDDocument.blank(Meta(title="短文件", output_lang="zh-TW"))
    short.fields["background"] = Field(value="很短的背景。", source="extracted")
    short.requirements = [Requirement(id="REQ-01", item="唯一的需求", description="一句話")]
    return long_doc, short


def test_entries(long_doc, short):
    from core.schema import SECTIONS
    from export import render

    print("目錄項目：")
    es = render.toc_entries(long_doc)
    check([e[2] for e in es if e[0] == 1] == [s.title for s in SECTIONS], "第一層是全部章節")
    check(len([e for e in es if e[0] == 2]) == len(long_doc.requirements), "第二層是每一條需求")
    check(len({e[1] for e in es}) == len(es), "錨點不重複")
    check(all(re.fullmatch(r"[a-z0-9_-]+", e[1]) for e in es), "錨點只有安全的字元")
    labels = [fs.label for s in SECTIONS for fs in s.fields]
    check(not any(e[2] in labels for e in es), "欄位不進目錄")
    check(render.wants_toc(long_doc), "長文件要放目錄")
    check(not render.wants_toc(short), "短文件不放目錄")


def test_html(long_doc, short):
    from export import render

    print("HTML：")
    html = render.to_html(long_doc)
    hrefs = re.findall(r'<a class="l\d" href="#([^"]+)"', html)
    ids = set(re.findall(r"""\bid=['"]([^'"]+)['"]""", html))
    check(len(hrefs) == len(render.toc_entries(long_doc)), "目錄列出每一項", str(len(hrefs)))
    check(all(h in ids for h in hrefs), "每個連結都有落點", str([h for h in hrefs if h not in ids]))
    sshort = render.to_html(short)
    check('class="toc"' not in sshort.split("</style>")[1], "短文件沒有目錄")
    check('id="sec-background"' in sshort, "短文件的章節還是有錨點")


def test_preview(app, long_doc):
    from PyQt5.QtWidgets import QTextBrowser
    from export import render

    print("預覽：")
    v = QTextBrowser()
    v.resize(760, 500)
    v.setHtml(render.to_qt_preview(long_doc))
    v.show(); app.processEvents()
    html = render.to_qt_preview(long_doc)
    for _lv, a, _t in render.toc_entries(long_doc):
        check('href="#%s"' % a in html and 'name="%s"' % a in html, "%s 有連結也有落點" % a)
    bar = v.verticalScrollBar()
    bar.setValue(0)
    v.scrollToAnchor("req-0")
    app.processEvents()
    check(bar.value() > 0, "點目錄真的捲得過去", str(bar.value()))
    v.close()


def _docx_xml(path):
    return zipfile.ZipFile(path).read("word/document.xml").decode("utf8")


def test_docx(long_doc, short):
    import docx
    from core.schema import SECTIONS
    from export import docx_writer

    print("Word：")
    p = os.path.join(TMP, "long.docx")
    docx_writer.write(long_doc, p)
    d = docx.Document(p)
    h1 = [x.text for x in d.paragraphs if x.style.name == "Heading 1"]
    h2 = [x.text for x in d.paragraphs if x.style.name == "Heading 2"]
    check(h1 == [s.title for s in SECTIONS], "章節是真正的標題（導覽窗格列得出來）", str(h1))
    check(len(h2) == len(long_doc.requirements), "每條需求是第二層標題", str(len(h2)))
    check(all(("REQ-" in t) for t in h2), "需求標題帶編號")
    check(not any(k in t for t in h2 for k in ("Extracted", "Inferred", "必要", "重要")),
          "優先級與來源不擠進標題", str(h2[:2]))
    labels = {fs.label for s in SECTIONS for fs in s.fields}
    check(not [x.text for x in d.paragraphs if x.style.name.startswith("Heading")
               and x.text.split("　")[0] in labels], "欄位不是標題")

    xml = _docx_xml(p)
    anchors = re.findall(r'w:hyperlink [^>]*w:anchor="([^"]+)"', xml)
    marks = re.findall(r'w:bookmarkStart [^>]*w:name="([^"]+)"', xml)
    ids = re.findall(r'w:bookmarkStart [^>]*w:id="([^"]+)"', xml)
    check(anchors and all(a in marks for a in anchors), "每個目錄連結都有對應的書籤",
          str([a for a in anchors if a not in marks]))
    check(len(set(marks)) == len(marks) and len(set(ids)) == len(ids), "書籤不重複")
    check(all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", m) for m in marks), "書籤名稱合法")
    check("目錄" in re.sub(r"<[^>]+>", "", xml), "看得到「目錄」")
    check("w:fldChar" not in xml and "w:instrText" not in xml,
          "**沒有用欄位**（開檔不會跳提示，也不會有錯的頁碼）")

    for name in ("Heading 1", "Heading 2"):
        rf = d.styles[name].element.rPr.rFonts
        attrs = {k.split("}")[1]: v for k, v in rf.attrib.items()}
        check(not [k for k in attrs if k.endswith("Theme") or k == "cstheme"],
              "%s 不走佈景主題字型（中文才不會換字型）" % name, str(attrs))
        check(attrs.get("eastAsia") == d.styles["Normal"].element.rPr.rFonts.get(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia"),
              "%s 的中文字型跟內文一樣" % name, str(attrs))
        check(str(d.styles[name].font.color.rgb) == docx_writer.C_TEXT, "%s 不是預設的藍色" % name)

    q = os.path.join(TMP, "short.docx")
    docx_writer.write(short, q)
    x2 = _docx_xml(q)
    check("w:hyperlink" not in x2, "短文件沒有目錄")
    check([x.text for x in docx.Document(q).paragraphs if x.style.name == "Heading 1"],
          "短文件的標題還在，導覽窗格照樣能用")

    # 英文文件的目錄標題
    from core.schema import Meta
    import copy
    en = copy.deepcopy(long_doc)
    en.meta.output_lang = "en"
    r = os.path.join(TMP, "en.docx")
    docx_writer.write(en, r)
    check("Contents" in re.sub(r"<[^>]+>", "", _docx_xml(r)), "英文文件寫 Contents")


def _resolve_dest(reader, dest):
    return reader.get_page_number(dest[0].get_object()) if hasattr(dest[0], "get_object") else dest[0]


def test_pdf(long_doc, short):
    import pypdf
    from export import pdf_writer, render

    print("PDF：")
    p = os.path.join(TMP, "long.pdf")
    pdf_writer.write(long_doc, p)
    r = pypdf.PdfReader(p)
    check(len(r.pages) > 1, "文件有多頁", str(len(r.pages)))
    check(r.trailer["/Root"].get("/PageMode") == "/UseOutlines", "打開就顯示書籤列")

    outline = r.outline
    top = [x for x in outline if not isinstance(x, list)]
    kids = [x for y in outline if isinstance(y, list) for x in y]
    es = render.toc_entries(long_doc)
    check([x.title for x in top] == [e[2] for e in es if e[0] == 1], "書籤第一層是全部章節",
          str([x.title for x in top]))
    check([x.title for x in kids] == [e[2] for e in es if e[0] == 2], "書籤第二層是每一條需求")

    # Qt 的字型對照表會把部分中文抽成相容字形（「⽤」不是「用」），要先正規化才比得到。
    pages = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", pg.extract_text() or ""))
             for pg in r.pages]

    def page_has(text):
        return [i for i, t in enumerate(pages) if text in t]

    # 書籤要指到對的頁：需求的情境內文應該在同一頁或下一頁（剛好在頁尾時）
    bad = []
    for x, q in zip(kids, long_doc.requirements):
        n = r.get_destination_page_number(x)
        # 只取中文：數字與英文在 Qt 的 PDF 裡抽出來可能是亂碼。
        snippet = max(re.findall(r"[\u4e00-\u9fff]+", q.scenario_description), key=len)[:10]
        if not any(i in (n, n + 1) for i in page_has(snippet)):
            bad.append((x.title, n, page_has(snippet)))
    check(not bad, "**每條需求的書籤都指到對的頁**", str(bad))
    nums = [r.get_destination_page_number(x) for x in top]
    check(nums == sorted(nums), "章節書籤的頁碼照順序遞增", str(nums))
    check(all(0 <= float(x.top) <= float(r.pages[0].mediabox.height) for x in top + kids),
          "書籤的高度在頁面範圍內")

    links, leftovers = [], []
    for i, pg in enumerate(r.pages):
        for ref in pg.get("/Annots") or []:
            a = ref.get_object().get("/A")
            if a is None:
                continue
            a = a.get_object()
            if a.get("/S") == "/GoTo":
                links.append((i, a.get("/D")))
            elif str(a.get("/URI", "")).startswith("#") or a.get("/URI") == "":
                leftovers.append(a.get("/URI"))
    check(not leftovers, "**沒有留下點了沒反應的連結**（#x 或空網址）", str(leftovers[:3]))
    # 一行字裡中英文混排時，Qt 會切成好幾段連結，所以比「跳到哪些位置」，不比個數。
    def spot(page, top_):
        return (page, round(float(top_), 1))
    targets = {spot(r.get_page_number(d[0].get_object()), d[3]) for _i, d in links}
    expected = {spot(r.get_destination_page_number(x), x.top) for x in top + kids}
    check(targets == expected, "**目錄的每一項都點得到，跳到的位置跟書籤一樣**",
          "%s vs %s" % (sorted(targets), sorted(expected)))
    check(not os.path.exists(p + ".nav.tmp"), "沒有留下暫存檔")

    # 短文件：沒有目錄，但書籤還在
    q = os.path.join(TMP, "short.pdf")
    pdf_writer.write(short, q)
    rs = pypdf.PdfReader(q)
    check(len(rs.outline) > 0, "短文件也有書籤")
    n = sum(1 for pg in rs.pages for ref in (pg.get("/Annots") or [])
            if ref.get_object().get("/A") is not None)
    check(n == 0, "短文件沒有目錄連結", str(n))

    # 補導覽失敗不能賠上整份 PDF
    real = pdf_writer._add_navigation

    def boom(*a, **k):
        raise RuntimeError("pypdf 壞了")
    pdf_writer._add_navigation = boom
    try:
        z = os.path.join(TMP, "fallback.pdf")
        pdf_writer.write(long_doc, z)
        check(len(pypdf.PdfReader(z).pages) == len(r.pages), "補書籤失敗時，PDF 照樣交得出來")
    finally:
        pdf_writer._add_navigation = real


def test_other_docs_untouched(long_doc):
    """追問表與 Intake 不是這次的範圍：標題樣式與目錄不該跑進去。"""
    import docx
    from export import docx_writer

    print("其他文件：")
    p = os.path.join(TMP, "qa.docx")
    docx_writer.write_qa_sheet(long_doc, p)
    check("w:hyperlink" not in _docx_xml(p), "追問表沒有目錄")
    check(not [x for x in docx.Document(p).paragraphs if x.style.name.startswith("Heading")],
          "追問表沒有多出標題樣式")


def main() -> int:
    from PyQt5.QtWidgets import QApplication
    from ui import theme as T
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setPalette(T.palette())
    T.apply_scale(1.0)
    app.setFont(T.app_font())
    app.setStyleSheet(T.qss())

    long_doc, short = _docs()
    test_entries(long_doc, short)
    test_html(long_doc, short)
    test_preview(app, long_doc)
    test_docx(long_doc, short)
    test_pdf(long_doc, short)
    test_other_docs_untouched(long_doc)

    if FAILS:
        print("\n%d 項沒過：" % len(FAILS))
        for f in FAILS:
            print("  - " + f)
        return 1
    print("\n匯出導覽全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
