"""參考附件的驗收：解析 / 個資遮罩 / 來源分流 / 完整度降級 / 匯出標示。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_attachment.py

**這一支的第一優先是個資，不是功能。** 附件這條路上真正會出事的不是
「讀不到檔案」（那會拋錯，看得見），而是「讀到了但沒遮乾淨」——
一份 SOP 的權責分工表整欄姓名電話直接送進公司 Web AI，不會有任何錯誤訊息。
所以遮罩的檢查放在最前面，而且用「反向」的方式驗：
**確認原文的姓名與分機不再出現在輸出裡**，而不是只確認代號有出現。

測試檔案全部在執行時就地生成（含最小但合法的 xlsx / pptx），
不依賴任何外部檔案，也不會把任何人的真實資料寫進 repo。
"""

import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FAILED = []




def _qa_text(doc) -> str:
    """匯出的追問表（Word）裡的全部文字 —— 段落與表格儲存格都要收。

    2026-09-14 之前這裡比對的是 `to_outline_markdown()` 的字串。訪談大綱
    與追問表的題目本來就完全相同，只留一份之後大綱那個函式就沒有了
    （使用者要求只留 `追問表.docx`）。守的東西不變：**畫面上看到的缺口，
    匯出的檔案裡一定也要有**。
    """
    import tempfile
    from export import docx_writer
    p = docx_writer.write_qa_sheet(
        doc, os.path.join(tempfile.mkdtemp(), "qa.docx"))
    import docx                                              # type: ignore
    d = docx.Document(p)
    parts = [x.text for x in d.paragraphs]
    for tb in d.tables:
        for row in tb.rows:
            parts += [c.text for c in row.cells]
    return " ".join(parts)

def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s %s" % (what, detail))


# --------------------------------------------------------------------------
# 測試檔案（就地生成）
# --------------------------------------------------------------------------
SECRET_NAMES = ["陳彥廷", "林小美", "王大明"]
SECRET_PHONES = ["2317", "2318", "2319"]

MD_DOC = """# Offer 核准作業辦法

招募專員填寫 Offer 申請單並附上薪資試算表。
用人主管應於三個工作天內完成核准。

| 姓名 | 員工編號 | 分機 | 角色 | 權責 |
| --- | --- | --- | --- | --- |
| 陳彥廷 | A123456 | 2317 | 招募專員 | 填寫申請單 |
| 林小美 | A123457 | 2318 | HR 薪酬 | 複核薪資級距 |
| 王大明 | A123458 | 2319 | 用人主管 | 核准 |

薪資相關欄位僅限 HR 薪酬與用人主管檢視。
核准紀錄應保存五年，供內部稽核查閱。
"""

CSV_DOC = ("姓名,分機,部門,負責流程\n"
           "陳彥廷,2317,HR,Offer 核准\n"
           "林小美,2318,HR,薪資級距維護\n")


def _make_xlsx(path: str):
    """最小但合法的 xlsx：sharedStrings + worksheet + workbook。

    解析器讀的就是這三個部分，所以這份 fixture 走的是真實程式碼路徑，
    不是為了通過測試而簡化的假資料。
    """
    strings = ["姓名", "分機", "負責流程", "陳彥廷", "2317", "Offer 核准",
               "林小美", "2318", "薪資級距維護"]
    ss = ('<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/'
          'spreadsheetml/2006/main" count="%d" uniqueCount="%d">%s</sst>'
          % (len(strings), len(strings),
             "".join("<si><t>%s</t></si>" % s for s in strings)))
    rows = [[0, 1, 2], [3, 4, 5], [6, 7, 8]]
    body = ""
    for r, idxs in enumerate(rows, 1):
        cells = "".join('<c r="%s%d" t="s"><v>%d</v></c>' % (chr(65 + c), r, v)
                        for c, v in enumerate(idxs))
        body += '<row r="%d">%s</row>' % (r, cells)
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.'
             'openxmlformats.org/spreadsheetml/2006/main"><sheetData>%s'
             "</sheetData></worksheet>" % body)
    wb = ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.'
          'org/spreadsheetml/2006/main"><sheets><sheet name="權責" sheetId="1"/>'
          "</sheets></workbook>")
    ct = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
          'package/2006/content-types"><Default Extension="xml" '
          'ContentType="application/xml"/></Types>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/sharedStrings.xml", ss)
        z.writestr("xl/worksheets/sheet1.xml", sheet)


def _make_pptx(path: str):
    texts = ["Offer 核准流程", "步驟一：填寫申請單", "步驟二：主管核准"]
    slide = ('<?xml version="1.0"?><p:sld xmlns:p="http://schemas.openxmlformats'
             '.org/presentationml/2006/main" xmlns:a="http://schemas.'
             'openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree>%s'
             "</p:spTree></p:cSld></p:sld>"
             % "".join("<a:p><a:r><a:t>%s</a:t></a:r></a:p>" % t for t in texts))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        z.writestr("ppt/slides/slide1.xml", slide)


def _make_docx(path: str) -> bool:
    try:
        import docx                                           # type: ignore
    except ImportError:
        return False
    d = docx.Document()
    d.add_paragraph("用人主管應於三個工作天內完成核准。")
    t = d.add_table(rows=3, cols=3)
    data = [["姓名", "分機", "權責"], ["陳彥廷", "2317", "填寫申請單"],
            ["林小美", "2318", "複核薪資"]]
    for r, row in enumerate(data):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.save(path)
    return True


# --------------------------------------------------------------------------
def test_masking(tmp):
    print("[個資遮罩 —— 這一節出事不會有任何錯誤訊息]")
    from core import attachment as A

    md = os.path.join(tmp, "sop.md")
    open(md, "w", encoding="utf-8").write(MD_DOC)
    doc, info = A.parse_file(md, "D1")
    text = doc.as_text()
    check(info.tables == 1, "Markdown 表格有被當成表格處理",
          "當成普通文字的話中文姓名整欄不會被遮")
    for n in SECRET_NAMES:
        check(n not in text, "姓名「%s」不再出現在輸出裡" % n)
    for ph in SECRET_PHONES:
        check(ph not in text, "分機「%s」不再出現在輸出裡" % ph)
    check("填寫申請單" in text, "非個資欄位（權責）完整保留",
          "遮過頭會讓 AI 看不到有用的流程資訊")
    check("姓名" in info.masked_columns and "分機" in info.masked_columns,
          "有回報哪幾欄被整欄遮掉")
    check(all(doc.mask_table.get(t) for t in doc.mask_table),
          "mask_table 保留還原對照（僅本地）")

    csvp = os.path.join(tmp, "roster.csv")
    open(csvp, "w", encoding="utf-8").write(CSV_DOC)
    cdoc, cinfo = A.parse_file(csvp, "D2")
    ctext = cdoc.as_text()
    check(all(n not in ctext for n in SECRET_NAMES[:2]), "CSV 的姓名欄有被遮")
    check("薪資級距維護" in ctext, "CSV 的非個資欄位保留")

    xp = os.path.join(tmp, "duty.xlsx")
    _make_xlsx(xp)
    xdoc, xinfo = A.parse_file(xp, "D3")
    xtext = xdoc.as_text()
    check(xinfo.tables >= 1, "xlsx 解析出表格")
    check(all(n not in xtext for n in SECRET_NAMES[:2]), "xlsx 的姓名欄有被遮")
    check("Offer 核准" in xtext, "xlsx 的非個資欄位保留")
    check("權責" in xtext, "xlsx 讀得到工作表名稱")

    pp = os.path.join(tmp, "flow.pptx")
    _make_pptx(pp)
    pdoc, _ = A.parse_file(pp, "D4")
    check("步驟二：主管核准" in pdoc.as_text(), "pptx 讀得到文字")

    dp = os.path.join(tmp, "sop.docx")
    if _make_docx(dp):
        ddoc, dinfo = A.parse_file(dp, "D5")
        dtext = ddoc.as_text()
        check(dinfo.tables == 1, "docx 的表格有被當成表格")
        check(all(n not in dtext for n in SECRET_NAMES[:2]), "docx 的姓名欄有被遮")
        check("三個工作天" in dtext, "docx 的段落內容保留")
    else:
        print("  --  跳過 docx：這個環境沒有 python-docx")


def test_source_routing(tmp):
    print("\n[來源分流]")
    from core import evidence as ev, transcript as tr
    from core.schema import Evidence, resolve_source

    check(resolve_source("T1", "D1-0007") == "D1",
          "行號優先於 source_id", "AI 常漏填 source_id，行號才是它真的用的東西")
    check(resolve_source("D2", "L0042") == "D2", "行號沒有前綴時採用 source_id")
    check(resolve_source("", "") == "T1", "兩者都空時退回逐字稿")

    d = tr.TranscriptDoc(filename="sop.md")
    d.kind, d.source_id = "document", "D1"
    d.lines = [tr.Line(ref="D1-0001", text="用人主管應於三個工作天內完成核准")]
    t = tr.TranscriptDoc(filename="t.txt")
    t.lines = [tr.Line(ref="L0001", speaker="林PM", text="我們希望一頁填完")]

    items = [Evidence(line_ref="D1-0001", quote="用人主管應於三個工作天內完成核准"),
             Evidence(line_ref="L0001", quote="我們希望一頁填完"),
             Evidence(source_id="D9", line_ref="D9-0001", quote="來源不存在")]
    out, st = ev.verify_all(items, {"T1": t, "D1": d})
    check(out[0].verified and out[0].source_id == "D1", "文件佐證比對到文件")
    check(out[1].verified and out[1].speaker == "林PM", "逐字稿佐證仍照舊，speaker 以原文為準")
    check(not out[2].verified, "來源不存在時判定未驗證",
          "退回去比對逐字稿會讓來源錯誤的引文看起來像通過")
    check(st["unverified"] == 1, "統計正確")


def test_doc_cannot_want():
    """**文件不得產出痛點與需求 —— 這一條必須本地把關，不能只寫在提示詞。**

    提示詞已經明文禁止，但 §4.3 整張表都在講「不要假設模型會遵守提示詞」。
    漏掉的話，AI 從 SOP 推想出來的痛點會在 P2 收斂成一條沒有人要求過的需求，
    掛著綠色的 Extracted 標籤 —— 比留白有害得多。
    """
    print("\n[文件不得產出需求（本地把關，不是只靠提示詞）]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core.schema import Meta

    w = PipelineWorker(Meta(), None, MockProvider(delay=0))
    logs = []
    w.log.connect(lambda lv, t: logs.append((lv, t)))
    out = w._strip_doc_wants({
        "pain_points": [{"text": "核准太慢"}, {"text": "要跑三關"}],
        "to_be_wants": [{"text": "希望一頁填完"}],
        "as_is_steps": [{"text": "填申請單"}],
    }, "sop.md")
    check(out["pain_points"] == [], "AI 硬產的痛點被本地丟掉")
    check(out["to_be_wants"] == [], "AI 硬產的需求被本地丟掉")
    check(out["as_is_steps"], "現況步驟照常保留")
    check(any(lv == "warn" and "丟棄" in t for lv, t in logs),
          "違規時有留下 warn",
          "沒有 log 的話我們永遠不會知道模型開始不聽話")

    # 那條規則 2026-09-15 搬進片段檔（`ai/prompts/rules/`），因為
    # 「現況記載」與「有人提出的需求」只差這一條。兩層防護仍然成立：
    # 提示詞寫了，本地 `_strip_doc_wants()` 也照樣把關。
    from ai.engine import load_rule
    check("一律留空陣列" in load_rule("note_document"),
          "提示詞也有寫（兩層防護，缺一不可）")
    check("照實擷取" in load_rule("wants_reqdoc"),
          "**另一種文件的規則是相反的**",
          "兩種規則若是同一份，標示種類就只是裝飾")


def test_downgrade():
    print("\n[完整度降級]")
    from core import completeness as C
    from core.schema import Evidence, Meta, Source, URDDocument

    doc = URDDocument.blank(Meta())
    doc.sources = [Source(id="D1", kind="document", title="sop.md")]
    f = doc.field("background")
    f.value, f.source = "現況流程如下", "extracted"
    f.evidence = [Evidence(line_ref="D1-0003", quote="x")]
    ds = C.compute(doc)
    st = ds.by_key["background"]
    check(st.unconfirmed == 1, "只有文件佐證 -> 計入待訪談確認")
    check(st.filled == 0, "只有文件佐證 -> **不**計入 filled",
          "算成 filled 的話一份 SOP 會顯示 6/6，那就是在騙人")
    check(st.extracted == 1, "來源統計仍計入（那量的是來源誠實度）")
    check("待訪談確認" in C.summary_line(ds), "摘要行看得到")
    check(not doc.has_interview(), "沒有逐字稿時 has_interview 為 False")

    old = URDDocument.blank(Meta())          # 舊專案檔沒有 sources
    check(old.has_interview(), "舊專案檔一律視為有逐字稿（相容）")


def test_pipeline_and_export(tmp):
    print("\n[整條 pipeline 與匯出]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841

    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import attachment as A, completeness as C, transcript as tr
    from core.schema import Meta
    from export import render

    md = os.path.join(tmp, "sop.md")
    open(md, "w", encoding="utf-8").write(MD_DOC)
    att, _ = A.parse_file(md, "D1")
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))

    box = {}
    w = PipelineWorker(Meta(title="X"), t, MockProvider(delay=0), attachments=[att])
    steps = []
    w.step_finished.connect(lambda i, ok, n: steps.append((i, ok, n)))
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.failed.connect(lambda m: box.__setitem__("e", m))
    w.run()
    check("p" in box, "帶附件跑得完整條 pipeline", box.get("e", ""))
    # 使用者加了參考資料卻在執行畫面看不到它，就無從確認有沒有被讀進去。
    # 這兩行必須出現在**進度層**（step 的 note），不是只在技術 log。
    notes = " ".join(n for _i, _ok, n in steps)
    check("參考資料" in notes, "執行畫面的進度層看得到參考資料",
          "只寫進技術 log 的話使用者不會打開來看")
    check("已遮罩" in notes, "執行畫面的進度層看得到遮罩筆數",
          "這是使用者最需要看到的一行，不能藏在技術細節裡")
    if "p" not in box:
        return
    doc = box["p"].doc
    check([s.id for s in doc.sources] == ["T1", "D1"], "sources 記錄正確")
    docev = [e for f in doc.fields.values() for e in f.evidence if e.source_id != "T1"]
    check(bool(docev), "有文件佐證流進最終文件")
    check(all(e.verified for e in docev), "文件佐證通過本地比對")
    ds = C.compute(doc)
    check(ds.unconfirmed >= 1, "完整度統計有待訪談確認的項目")

    md_out = render.to_markdown(doc)
    check("未經訪談確認" in md_out, "Markdown 匯出有標示未經訪談確認")
    check("sop.md" in md_out, "Markdown 佐證署名寫的是來源檔名，不是空白")
    html = render.to_html(doc)
    check("未經訪談確認" in html, "HTML 匯出有標示")

    # 只有附件、沒有逐字稿
    box2 = {}
    w2 = PipelineWorker(Meta(title="Y"), None, MockProvider(delay=0), attachments=[att])
    w2.terms_proposed.connect(w2.set_terms)
    w2.finished.connect(lambda p: box2.__setitem__("p", p))
    w2.failed.connect(lambda m: box2.__setitem__("e", m))
    w2.run()
    check("p" in box2, "沒有逐字稿也跑得完（產出降級為草稿）", box2.get("e", ""))
    if "p" in box2:
        d2 = box2["p"].doc
        check(not d2.has_interview(), "沒有逐字稿時 has_interview 為 False")
        check([s.id for s in d2.sources] == ["D1"], "sources 只有附件")

        # 沒有訪談來源時，任何宣稱來自 T1 的佐證都不可能是真的。
        # 當成 interview 會讓畫面顯示 5/6 Sections Filled —— 那正是
        # §11.6 禁止的「變弱而畫面照舊」。
        ds2 = C.compute(d2)
        check(ds2.sections_filled == 0,
              "只有文件時 Sections Filled 是 0",
              "算成有填的話一份 SOP 會看起來像完成的 URD")
        check(ds2.unconfirmed > 0, "只有文件時每一項都計入待訪談確認")

        outline = _qa_text(d2)
        check("本次沒有訪談逐字稿" in outline, "追問表開宗明義說自己不是 URD")
        check("已從文件掌握的現況" in outline, "追問表附上已掌握的現況供逐項核對")
        check("本次使用的來源" in outline, "追問表列出本次來源")
        gaps_a = render.outline_gaps(d2)
        gaps_b = render.outline_gaps(d2)
        check(gaps_a == gaps_b, "缺口清單是決定性的（跑兩次一樣）",
              "每次都不一樣的話沒有人會信這份大綱")
        check(bool(gaps_a), "只有文件時算得出缺口")

        # 主產物要預先勾好，不能只講一句話就要使用者自己在六個格式裡找。
        from ui.w_export import ExportPage
        page = ExportPage()
        page.set_project(box2["p"])
        check(page.checks["qa"].isChecked(),
              "只有文件時 Export 預設勾選追問表")
        check("追問表" in page.status.text(), "Export 頁有講清楚主產物是哪一份")
        page.deleteLater()


def test_export_evidence():
    """四種匯出都不可以把「查無此句」的引文當成佐證印出來。

    這一項比畫面更嚴重：收到 URD 的人**沒有工具可以查證**，他看到一段標著
    `L0016` 的引文就會當成真的。舊版的 Markdown 甚至連「未能對回原文」的
    標記都沒有 —— 那不是標示不清，那是給了假的出處。
    """
    print("\n[匯出：只列真的佐證]")
    from core import transcript as tr
    from core.schema import Evidence, URDDocument
    from export import render

    doc = URDDocument.blank()
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    f = doc.field("background")
    f.value, f.source = "測試內容", "extracted"
    f.evidence = [
        Evidence(source_id="T1", line_ref=t.lines[3].ref, speaker="A",
                 quote=t.lines[3].text, verified=True),
        Evidence(source_id="T1", line_ref="L0016", speaker="B",
                 quote="這句話並不存在於逐字稿", verified=False),
    ]
    for name, out in (("Markdown", render.to_markdown(doc)),
                      ("HTML", render.to_html(doc)),
                      ("Qt 預覽（＝PDF）", render.to_qt_preview(doc))):
        check("這句話並不存在於逐字稿" not in out,
              "%s 沒有把查不到的引文當佐證印出來" % name)
        check("不列為佐證" in out, "%s 有一行警訊說明被排除了幾則" % name)
        check(t.lines[3].text[:10] in out, "%s 真的佐證照樣印" % name)


def test_requirement_doc_only_pill():
    """需求卡片也要標「未經訪談確認」，不能只有欄位卡片有。

    2026-09-04 發現：`is_document_only()` 早就存在、`confirmation_needed_stats()`
    也已經拿它來算「該複核」的統計，但 `RequirementDetailCard` 從來沒有像
    `FieldCard` 一樣把它畫出來——工作台畫面上完全看不出是哪一條需求只靠
    參考文件佐證。這支測試連同負向控制一起驗：佐證裡只要混了一筆訪談
    佐證，就不該出現這個警示。
    """
    print("\n[需求卡片：未經訪談確認]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from core.schema import Evidence, Requirement, Source, SRC_KIND_DOCUMENT, \
        SRC_KIND_INTERVIEW, URDDocument, Meta
    from ui.tab_urd import RequirementDetailCard
    from ui.widgets.common import Pill

    doc = URDDocument.blank(Meta())
    doc.sources = [Source(id="T1", kind=SRC_KIND_INTERVIEW, title="逐字稿"),
                  Source(id="D1", kind=SRC_KIND_DOCUMENT, title="sop.md")]

    doc_only = Requirement(id="REQ-01", item="文件推出來的需求",
                           evidence=[Evidence(source_id="D1", line_ref="D1-0001",
                                               quote="用人主管應於三個工作天內完成核准")])
    from_interview = Requirement(id="REQ-02", item="訪談確認過的需求",
                                 evidence=[Evidence(source_id="T1", line_ref="L0001",
                                                     quote="我們希望一頁填完")])

    def has_warn(req):
        c = RequirementDetailCard(req, doc=doc)
        return any(isinstance(p, Pill) and p.text() == "未經訪談確認"
                   for p in c.findChildren(Pill))

    check(has_warn(doc_only),
          "佐證全部來自文件時，需求卡片有「未經訪談確認」")
    check(not has_warn(from_interview),
          "**負向控制**：混了訪談佐證就不該出現這個警示",
          "混進去代表已經有人講過，不是文件單方面記載")

    # 需求清單也要看得到 —— 審 20 條需求的人是在清單上決定先看哪一條的。
    from ui.tab_urd import RequirementTable
    doc.requirements = [doc_only, from_interview]
    tb = RequirementTable(doc)

    def row_warn(r):
        cell = tb.tb.cellWidget(r, 1)
        return any(p.text() == "未經訪談確認" for p in cell.findChildren(Pill))

    check(row_warn(0), "需求清單：只有文件佐證的那一列有「未經訪談確認」")
    check(not row_warn(1), "**負向控制**：需求清單上有訪談佐證的那一列沒有")
    cell0 = tb.tb.cellWidget(0, 1)
    check(tb.tb.rowHeight(0) >= cell0.sizeHint().height(),
          "多了標記列之後列高跟著長高，標記沒被裁掉",
          "列高 %d < 內容 %d" % (tb.tb.rowHeight(0), cell0.sizeHint().height()))

    no_doc_card = RequirementDetailCard(doc_only)   # 不傳 doc（舊呼叫端/測試的情境）
    check(not any(isinstance(p, Pill) and p.text() == "未經訪談確認"
                 for p in no_doc_card.findChildren(Pill)),
          "沒傳 doc 時不畫這個警示（沒有 doc 就沒辦法判斷來源，寧可不畫不要誤判）")


def test_reference_kinds(tmp):
    """參考資料分兩種，而且**只有一種該被剝掉痛點與需求**。

    2026-09-15：§11.5 那條「文件不得產出痛點與需求」的論證用的是 SOP 的
    語意 —— 「SOP 告訴你流程現在長什麼樣，不告訴你誰需要改成什麼」。
    那對 SOP、欄位清單、法規成立，對一封主管寫著「我希望能線上訂會議室」
    的 email **完全不成立**。

    不分開的後果是靜默掉資料：模型正確地把那封信擷取成需求，
    `_strip_doc_wants()` 把它刪掉，還 log 一則「AI 違規」——
    模型做對了，我們記成它不聽話，而使用者什麼都看不到。
    """
    import json
    import os
    print("\n[參考資料的兩種認知範疇]")
    from ai import engine as E
    from ai.provider import AIProvider
    from core import attachment as att
    from core.schema import Meta, SRC_KIND_DOCUMENT, SRC_KIND_REQDOC

    PAYLOAD = {
        "as_is_steps": ["群組喊一聲"],
        "pain_points": [{"text": "訂了沒來浪費", "evidence": [
            {"line_ref": "D1-0003", "quote": "訂了沒來的比例大概三成",
             "source_id": "D1"}]}],
        "to_be_wants": [{"text": "線上看空檔直接訂", "evidence": [
            {"line_ref": "D1-0004", "quote": "我希望能有一個系統",
             "source_id": "D1"}]}],
        "constraints": [], "roles": [], "quant": [],
        "nfr_signals": [], "open_questions": [],
    }

    class Spy(AIProvider):
        def __init__(self):
            self.doc_prompts = []

        def start(self):
            pass

        def close(self):
            pass

        def send(self, prompt, tag="", new_conversation=True):
            if tag.startswith("p1_extract_doc"):
                self.doc_prompts.append(prompt)
                return ("<<<URD_JSON>>>"
                        + json.dumps(PAYLOAD, ensure_ascii=False) + "<<<END>>>")
            return "<<<URD_JSON>>>{}<<<END>>>"

    src = os.path.join(tmp, "req_email.md")
    with open(src, "w", encoding="utf-8") as f:
        f.write("# 需求討論串\n現在借會議室都是在群組喊一聲。\n"
                "訂了沒來的比例大概三成，浪費最多。\n"
                "我希望能有一個系統，線上看到哪間空著就直接訂。\n")

    got = {}
    for kind in (SRC_KIND_DOCUMENT, SRC_KIND_REQDOC):
        a, _info = att.parse_file(src, "D1")
        a.kind = kind
        spy = Spy()
        w = E.PipelineWorker(Meta(title="X"), None, spy, attachments=[a])
        seen = {}
        real = w._verify_facts

        def grab(facts, _r=real, _s=seen):
            _s["facts"] = [dict(x) for x in facts]
            return _r(facts)

        w._verify_facts = grab
        box = {}
        w.terms_proposed.connect(w.set_terms)
        w.finished.connect(lambda p: box.__setitem__("p", p))
        w.run()
        fact = (seen.get("facts") or [{}])[0]
        got[kind] = (len(fact.get("pain_points") or []),
                     len(fact.get("to_be_wants") or []),
                     spy.doc_prompts[0] if spy.doc_prompts else "")
        if "p" in box:
            try:
                os.remove(box["p"].path)
            except OSError:
                pass

    d_pain, d_want, d_prompt = got[SRC_KIND_DOCUMENT]
    r_pain, r_want, r_prompt = got[SRC_KIND_REQDOC]

    check(d_pain == 0 and d_want == 0,
          "現況記載：痛點與需求照樣被剝掉",
          "實際 %d / %d —— SOP 產出的需求沒有人要求過" % (d_pain, d_want))
    check(r_pain == 1 and r_want == 1,
          "**有人提出的需求：痛點與需求照實留下**",
          "實際 %d / %d —— 剝掉的話等於靜默丟掉使用者明確標示過的訊號"
          % (r_pain, r_want))
    check("照實擷取" in r_prompt and "照實擷取" not in d_prompt,
          "兩種送出的提示詞規則不同",
          "同一條規則的話，標示種類就只是裝飾")


def test_p2_doc_rule(tmp):
    """P2 收斂需求時：現況文件不能單獨生出一條需求（§10 第 12 項）。

    P1 的 `_strip_doc_wants()` 擋得住文件產出痛點，但擋不住 P2 拿文件的
    constraints／as_is_steps 收斂成一條需求。那一步本地無法事先擋，所以是
    「提示詞禁令 ＋ 事後計數」。這裡驗三件事：

    * 有訪談＋現況文件 -> 禁令進提示詞，而且點名是哪幾份文件。
    * **只有文件 -> 不注入**。那是 §11.6 的降級模式，套這條會一條需求都
      產不出來；那種情況靠「未經訪談確認」標示，不靠禁令。
    * 文件標成「有人提出的需求」-> 不注入，那種文件本來就該生需求。
    * AI 沒聽話時 log 得出來是哪幾條。
    """
    print("\n[P2：現況文件不能單獨生出需求]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from ai import engine as E
    from ai.provider import MockProvider
    from core import attachment as A, transcript as tr
    from core.schema import (Evidence, Meta, Requirement, Source, SRC_KIND_DOCUMENT,
                             SRC_KIND_INTERVIEW, SRC_KIND_REQDOC, URDDocument)

    md = os.path.join(tmp, "sop_p2.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(MD_DOC)
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))

    def worker(with_tx, kind=SRC_KIND_DOCUMENT):
        a, _ = A.parse_file(md, "D1")
        a.kind = kind
        return E.PipelineWorker(Meta(title="X"), t if with_tx else None,
                                MockProvider(delay=0), attachments=[a])

    both = worker(True)._p2_doc_rule()
    check("現況文件不能單獨生出一條需求" in both and "D1：sop_p2.md" in both,
          "有訪談＋現況文件：禁令注入並點名文件",
          "沒點名的話 AI 不知道哪個 line_ref 前綴算文件")
    check("{doc_sources}" not in both, "禁令裡的文件清單有被填進去")
    check(worker(False)._p2_doc_rule() == "",
          "**只有文件：不注入禁令**",
          "注入的話降級模式一條需求都產不出來")
    check(worker(True, SRC_KIND_REQDOC)._p2_doc_rule() == "",
          "文件標成「有人提出的需求」：不注入")
    prompt = E.load_prompt("p2_consolidate", facts="[]", priority_labels="",
                           doc_rule=both)
    check("現況文件不能單獨生出一條需求" in prompt and "{doc_rule}" not in prompt,
          "p2_consolidate 有 {doc_rule} 插槽而且被換掉")
    plain = E.load_prompt("p2_consolidate", facts="[]", priority_labels="", doc_rule="")
    check("{doc_rule}" not in plain, "沒有禁令時插槽換成空字串，不留字面變數")

    w = worker(True)
    logs = []
    w.log.connect(lambda lvl, msg: logs.append((lvl, msg)))
    doc = URDDocument.blank(Meta())
    doc.sources = [Source(id="T1", kind=SRC_KIND_INTERVIEW, title="逐字稿"),
                   Source(id="D1", kind=SRC_KIND_DOCUMENT, title="sop_p2.md")]
    doc.requirements = [
        Requirement(id="REQ-01", item="文件推出來的",
                    evidence=[Evidence(source_id="D1", line_ref="D1-0001", quote="x")]),
        Requirement(id="REQ-02", item="有人講過的",
                    evidence=[Evidence(source_id="T1", line_ref="L0001", quote="y")]),
    ]
    n = w._warn_doc_only_reqs(doc)
    warned = [m for lvl, m in logs if lvl == "warn" and "REQ-01" in m]
    check(n == 1 and warned and "REQ-02" not in warned[0],
          "AI 沒聽話時 log 一則 warn，只點名只有文件佐證的那一條",
          "實際 n=%d、log=%r" % (n, logs))


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="urd_att_")
    try:
        test_masking(tmp)
        test_source_routing(tmp)
        test_doc_cannot_want()
        test_downgrade()
        test_pipeline_and_export(tmp)
        test_reference_kinds(tmp)
        test_p2_doc_rule(tmp)
        test_export_evidence()
        test_requirement_doc_only_pill()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("參考附件全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
