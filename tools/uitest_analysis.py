"""AI Analysis 的驗收：分數是誰算的、扣分有沒有人解釋、畫面等不等於匯出。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_analysis.py

**這一支守的是「分數的可信度分層」。** 這個分頁上同時有兩種數字：
本地決定性計算的（跑幾次都一樣）與 AI 評的（會飄）。三種失效方式全都
**不會拋任何錯誤**，所以只能靠工具攔：

1. Coverage 被 AI 的值蓋掉 —— 畫面照樣標「本地計算」，但那是 AI 給的，
   而且它與旁邊的 `n/n Sections Filled` 用的是相反的規則。
2. 分數低卻沒有任何建議解釋它 —— 使用者看到一個無法追問的數字。
3. 畫面上的補齊清單少了本地算出的那一層、或 Q-ID 跟匯出的追問表對不上 ——
   螢幕顯示 6 題、按下匯出拿到 27 項，使用者不會知道該信哪一份。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# 驗收工具會改東西再關視窗；關閉前的「尚未儲存」對話框會讓它卡住不動。
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# 這幾支的輸出含 ⓘ ⋮ ✓ 這類字元，而 Windows 主控台預設是 cp950，
# 印下去會直接拋 UnicodeEncodeError —— 驗收工具不該因為終端機編碼而失敗。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass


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


def _labels(layout):
    """把一個 layout 底下所有 QLabel 的文字攤平成一個 list。"""
    from PyQt5.QtWidgets import QLabel
    out = []
    for i in range(layout.count()):
        w = layout.itemAt(i).widget()
        if w is None:
            continue
        if isinstance(w, QLabel):
            out.append(w.text())
        out += [lb.text() for lb in w.findChildren(QLabel)]
    return out


def _mock_project():
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="Offer 核准流程數位化"), t, MockProvider(delay=0))
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.failed.connect(lambda m: box.__setitem__("e", m))
    w.run()
    return box


# --------------------------------------------------------------------------
def test_local_coverage(doc):
    print("\n[Coverage 一律以本地計算為準]")
    from core import completeness as C, schema
    from ai import engine

    local = C.local_coverage(doc)
    check(doc.analysis.subscores.get("coverage") == local,
          "pipeline 產出的 coverage 等於本地計算值",
          "得到 %r，本地算出 %r" % (doc.analysis.subscores.get("coverage"), local))

    # LOCAL_SUBSCORES 列了某一項卻沒有計算函式的話，engine 會**原樣沿用
    # AI 的值**，而畫面仍舊標「本地計算」。這是最惡質的那種失效。
    check(set(schema.LOCAL_SUBSCORES) <= set(engine._LOCAL_SCORERS),
          "每個本地子項都有對應的計算函式")
    check(set(schema.LOCAL_SUBSCORES) <= {k for k, _t, _d in schema.QUALITY_SUBSCORES},
          "本地子項都是 QUALITY_SUBSCORES 的成員")

    # AI 硬要回 coverage 時必須被覆寫掉。提示詞已經禁止，但提示詞不是保證。
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core.schema import Meta
    w = PipelineWorker(Meta(), None, MockProvider(delay=0))
    warns = []
    w.log.connect(lambda lv, m: warns.append((lv, m)))
    # 刻意挑一個一定與本地值差得夠遠的數字，測試才不會因為 mock 資料
    # 剛好接近而空轉。
    bogus = 0 if local >= 50 else 100
    w._apply_review(doc, {"subscores": {"coverage": bogus, "specificity": 74,
                                        "quantification": 68, "to_be_clarity": 79},
                          "suggestions": [{"severity": "high", "title": "x",
                                           "target_subscore": "specificity"},
                                          {"severity": "low", "title": "y",
                                           "target_subscore": "quantification"},
                                          {"severity": "low", "title": "z",
                                           "target_subscore": "to_be_clarity"}]})
    check(doc.analysis.subscores["coverage"] == local,
          "AI 自行回傳的 coverage 會被本地值覆寫",
          "得到 %r" % doc.analysis.subscores["coverage"])
    check(any(lv == "warn" and "差距過大" in m for lv, m in warns),
          "AI 的值與本地差距過大時會 log warn",
          "沒有 warn 的話沒有人會發現模型開始不聽話")


def test_subscore_link(doc):
    print("\n[扣分必須有人解釋]")
    from ai import engine
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core.schema import Meta

    check(engine._norm_subscore("To-Be Clarity") == "to_be_clarity",
          "顯示用標題會被收斂成合法 key")
    check(engine._norm_subscore("整體印象") == "",
          "認不出來的值留空，而不是塞一個假的 key")

    w = PipelineWorker(Meta(), None, MockProvider(delay=0))
    warns = []
    w.log.connect(lambda lv, m: warns.append((lv, m)))
    w._apply_review(doc, {"subscores": {"specificity": 40, "quantification": 90,
                                        "to_be_clarity": 90},
                          "suggestions": [{"severity": "high", "title": "x"}]})
    hits = [m for lv, m in warns if lv == "warn" and "沒有給出對應的改善建議" in m]
    check(len(hits) == 1, "低分而沒有建議解釋時會 log warn", "得到 %r" % hits)
    check("Specificity" in hits[0] if hits else False,
          "warn 講得出是哪一項沒有解釋")


def _rows(tab):
    from ui.tab_analysis import _CheckRow
    return [r for r in tab.findChildren(_CheckRow) if r.parent() is not None]


def _row_texts(tab) -> str:
    from PyQt5.QtWidgets import QLabel
    out = []
    for r in _rows(tab):
        out += [lb.text() for lb in r.findChildren(QLabel)]
    return " ".join(out)


def test_screen_equals_export(doc):
    """補齊清單裡「問 Stakeholders」的那一半 == 匯出的追問表。"""
    print("\n[畫面上的補齊清單 == 匯出的追問表]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from export.render import outline_gaps, qa_sheet_groups
    from ui.tab_analysis import AnalysisTab

    tab = AnalysisTab()
    tab.set_document(doc)
    texts = _row_texts(tab)
    gaps = outline_gaps(doc)
    md = _qa_text(doc)

    check(bool(gaps), "這份測試文件確實有缺口可以驗",
          "沒有缺口的話這個測試等於沒跑")
    missed = [g["field"] for g in gaps if g["field"] not in texts]
    check(not missed, "本地算出的每一項缺口都出現在清單上",
          "清單少了 %r —— 螢幕與匯出不一致" % missed[:3])
    check(all(g["field"] in md for g in gaps),
          "同樣每一項也都出現在匯出的追問表裡")
    screen_ids = sorted(r.qid for r in _rows(tab) if r.qid)
    sheet_ids = [r[0] for _a, rr in qa_sheet_groups(doc) for r in rr]
    check(screen_ids == sheet_ids,
          "**清單上的 Q-ID 與追問表一模一樣**（只有「問 Stakeholders」有編號）",
          "%s vs %s" % (screen_ids[:4], sheet_ids[:4]))
    edits = [r for r in _rows(tab) if r.item.action == "edit"]
    check(edits and all(not r.qid for r in edits),
          "「修正 URD」沒有 Q-ID、不進追問表", str(len(edits)))



def test_no_interview(doc):
    print("\n[沒有訪談時不給訪談品質分數]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from core.schema import SRC_KIND_DOCUMENT, Source
    from ui.tab_analysis import AnalysisTab

    tab = AnalysisTab()
    tab.set_document(doc)
    check(tab.score_card.isVisibleTo(tab), "有訪談時評分卡片是顯示的")

    doc.sources = [Source(id="D1", kind=SRC_KIND_DOCUMENT, title="sop.md")]
    tab.set_document(doc)
    # 「訪談品質 0 分」與「本次沒有訪談」是兩件事，前者是誤導（§11.6）。
    check(not tab.score_card.isVisibleTo(tab),
          "沒有訪談時評分卡片收起來")
    check(tab.no_iv.isVisibleTo(tab), "改成顯示「本次沒有訪談逐字稿」")


def test_landing():
    """開啟專案後停在哪一個分頁。

    有訪談 → URD（主產物）。沒有訪談 → AI Analysis，因為那時候主產物是
    訪談大綱，URD 只是一份 0/6 的草稿；落在草稿上會讓人以為那就是成果。
    **這是分頁順序改動後最容易靜默壞掉的一點**：舊版用的是
    `setCurrentIndex(1)`，換順序之後它會安靜地跳到別的分頁。
    """
    print("\n[開啟專案後的落點]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from core.schema import SRC_KIND_DOCUMENT, Source
    from ui.app import MainWindow

    win = MainWindow("mock")
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.show()

    check(win.tabs.tabText(0) == "URD", "URD 是第一格",
          "現在第一格是 %r" % win.tabs.tabText(0))

    box = _mock_project()
    if "p" not in box:
        check(False, "mock pipeline 跑得完")
        return
    win.project = box["p"]
    win._load_project()
    check(win.tabs.currentWidget() is win.tab_urd, "有訪談時落在 URD")

    box2 = _mock_project()
    box2["p"].doc.sources = [Source(id="D1", kind=SRC_KIND_DOCUMENT, title="sop.md")]
    win.project = box2["p"]
    win._load_project()
    check(win.tabs.currentWidget() is win.tab_analysis,
          "沒有訪談時落在 AI Analysis（主產物是訪談大綱）")

    # 跑完 pipeline 要自動離開 Processing 頁。一次分析十幾到二十分鐘，
    # 使用者不會盯著看；回到位子上還要再按一次「進入工作台」是多餘的步驟。
    # 2026-09-02 公司實測回報：「跑完停留在 pipeline 畫面，需要人點選 URD」。
    from ui.app import PAGE_PROCESSING, PAGE_WORKBENCH
    win._goto(PAGE_PROCESSING)
    win._on_finished(_mock_project()["p"])
    check(win.stack.currentIndex() == PAGE_WORKBENCH,
          "跑完自動進工作台，不用再按一次按鈕",
          "現在停在第 %d 頁" % win.stack.currentIndex())
    check(win.tabs.currentWidget() is win.tab_urd, "而且落在 URD 分頁")

    # 反過來：有分頁載入失敗時要留在 Processing —— 那些錯誤訊息只印在
    # 它的 log 裡，自動切走等於把唯一的線索藏起來。
    win._goto(PAGE_PROCESSING)
    orig = win.tab_export.set_project
    win.tab_export.set_project = lambda *_a, **_k: (_ for _ in ()).throw(
        RuntimeError("故意壞掉"))
    try:
        win._on_finished(_mock_project()["p"])
        check(win.stack.currentIndex() == PAGE_PROCESSING,
              "有分頁載入失敗時留在 Processing 讓人看得到錯誤")
    finally:
        win.tab_export.set_project = orig
    win.close()


def test_progress():
    """總進度條：依 AI 呼叫數、只會前進、最後一定到 100%。

    2026-09-02 使用者問「要不要進度條讓人知道還剩多少」。做了，
    但**依呼叫數而不是步驟數** —— 八個步驟的份量差很多（Extract 是 N 個
    chunk），照步驟算會在 25% 卡住半場，那比沒有進度條更讓人焦慮。
    """
    print("\n[總進度條]")
    from PyQt5.QtWidgets import QApplication
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    from ui.w_processing import ProcessingPage
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841

    page = ProcessingPage()
    page.reset()
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    w = PipelineWorker(Meta(title="X"), t, MockProvider(delay=0))
    w.terms_proposed.connect(w.set_terms)
    seen = []
    w.overall.connect(lambda d, tot: seen.append((d, tot)))
    w.overall.connect(page.on_overall)
    w.run()

    check(bool(seen), "pipeline 有發出總進度")
    if not seen:
        return
    dones = [d for d, _t in seen]
    totals = [tot for _d, tot in seen]
    check(dones == sorted(dones), "**進度只會前進，不會倒退**", str(dones))
    check(totals == sorted(totals),
          "預估總數只往上修（往下修會讓進度條倒退）", str(totals))
    check(all(d <= tot for d, tot in seen), "已完成數不會超過總數", str(seen))
    check(dones[-1] == totals[-1],
          "跑完時 done == total（進度條到 100%）", str(seen[-1]))
    check(page.prog.value() == 100, "畫面上的進度條真的是 100%",
          str(page.prog.value()))
    page.set_ready()
    check(page.prog.value() == 100, "set_ready 之後仍然是 100%",
          str(page.prog.value()))
    check("AI 呼叫" in page.prog_text.text() and "已跑" in page.prog_text.text(),
          "旁邊寫得出「呼叫幾次 / 共幾次」與已經跑了多久", page.prog_text.text())
    check("剩餘" not in page.prog_text.text() and "預估" not in page.prog_text.text(),
          "**不顯示預估剩餘時間**（每次呼叫長短差太多，算出來只會一直跳）")


def test_aspects(_doc=None):
    """訪談大綱以**面向**為主軸，而且畫面與匯出必須是同一份結構。

    使用者在會議室是照面向問的（先把業務目標問完、再問流程、再問權限），
    而面向與 URD 欄位本來就對得起來 —— 所以缺口的面向是**本地查表**得到的，
    同一份輸入跑幾次都一樣（鐵則 6）。AI 只負責替它自己提的題目挑一個面向，
    挑錯或沒挑都有本地退路。
    """
    print("\n[訪談大綱依面向分組]")
    from PyQt5.QtWidgets import QApplication, QLabel
    from core import aspect as asp
    from export.render import outline_gaps
    from ui.tab_analysis import AnalysisTab
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841

    # **拿一份乾淨的文件。** 前面幾項檢查會用假的 review 資料呼叫
    # `_apply_review()`，那會把 `analysis.strategy` 整個換掉 —— 沿用同一份
    # doc 的話這裡就只剩缺口、沒有追問題目，分組根本驗不到。
    box = _mock_project()
    if "p" not in box:
        check(False, "mock pipeline 跑得完")
        return
    doc = box["p"].doc

    sc = asp.scheme()
    check(len(sc.aspects) >= 3, "詞彙表載得到（%d 個面向）" % len(sc.aspects))
    check(asp.OTHER in sc.keys(), "一定有「其他」這個收容所")

    # 本地查表：同一個欄位永遠得到同一個面向
    check(asp.of_field("business_kpi") == asp.of_field("business_kpi"),
          "同一個欄位每次都得到同一個面向")
    check(asp.of_field("nfr_access") == asp.of_field("", "roles_scope"),
          "權限相關的欄位與 Section 落在同一個面向")
    check(asp.of_field("", "Non-Functional Requirements") == asp.of_field("", "nfr"),
          "**Section 用顯示標題也對得回 key**（AI 回的是標題）")
    check(asp.normalize("角色權限") == asp.normalize("role"),
          "AI 少寫一個「與」也認得出來")
    check(asp.normalize("亂七八糟") == asp.OTHER,
          "認不出來就落到「其他」，不硬塞一個看起來合理的分類")

    gaps = outline_gaps(doc)
    check(all("aspect" in g for g in gaps), "每一項缺口都帶面向")
    check(all(g["aspect"] in sc.keys() for g in gaps),
          "缺口的面向都是合法 key",
          str({g["aspect"] for g in gaps} - set(sc.keys())))

    # 畫面 == 匯出
    tab = AnalysisTab()
    tab.set_document(doc)
    texts = _row_texts(tab)
    md = _qa_text(doc)
    from core import checklist as cl
    used = {i.aspect for i in cl.build(doc) if i.is_ask}
    shown = [sc.label(k) for k in sc.keys() if k in used]
    # **要真的分得開才算分組。** 全部落到「其他」時上面每一條檢查都還會過
    # （同一份輸入得到同一個答案、合法 key、畫面與匯出一致）—— 但那等於
    # 沒有分組。這一條才是真正在守「面向有意義」。
    check(len(used) >= 3,
          "**至少分成三個面向**（全部落到「其他」等於沒有分組）",
          "只用到 %s" % sorted(used))
    check(used - {asp.OTHER}, "不是每一項都落到「其他」", str(used))
    check(bool(shown), "這份測試資料至少用到一個面向", str(used))
    missing_ui = [t for t in shown if t not in texts]
    missing_md = [t for t in shown if t not in md]
    check(not missing_ui, "每個用到的面向都出現在畫面上", str(missing_ui))
    check(not missing_md, "**匯出的大綱也是同一組面向**", str(missing_md))
    for g in gaps:
        if g["field"] not in texts:
            check(False, "缺口沒有出現在畫面上", g["field"])
            return
    check(True, "本地算出的每一項缺口仍然都在畫面上")


def test_search(doc):
    """全域尋找：找得到、位置說得出來、而且**沒有取代**。"""
    print("\n[全域尋找]")
    from core import search
    check(search.find(doc, "") == [], "空字串不回任何東西")
    hits = search.find(doc, "offer")
    check(bool(hits), "找得到（%d 處）" % len(hits))
    check(all(h.where and h.snippet for h in hits), "每一筆都說得出位置與上下文")
    check(any("【" in h.snippet for h in hits), "命中的字有被框起來")
    lower = search.find(doc, "OFFER")
    check(len(lower) == len(hits), "不分大小寫")
    check(search.find(doc, "這串字絕對不會出現在裡面吧") == [], "找不到就回空")

    src = open(os.path.join(ROOT, "core", "search.py"), encoding="utf-8").read()
    check("def replace" not in src and "取代" not in src.split('"""')[2],
          "**core/search.py 沒有取代功能**（取代會讓欄位與它的引文對不起來）")


def test_digest():
    print("\n[送進 Review 的摘要]")
    from ai import engine

    text, cut = engine._clip("x" * 100, 10)
    check(cut and text.endswith(engine._CLIP_MARK),
          "截斷會留下痕跡，不是安靜切掉")
    check(engine._clip("short", 10) == ("short", False),
          "沒超過長度就原樣回傳")

    from core import attachment as A, transcript as tr
    from core.schema import Meta
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    import tempfile
    tmp = tempfile.mkdtemp(prefix="urd_ana_")
    md = os.path.join(tmp, "sop.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write("# SOP\n\n用人主管應於三個工作天內完成核准。\n核准紀錄保存五年。\n")
    att, _ = A.parse_file(md, "D1")
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="X"), t, MockProvider(delay=0), attachments=[att])
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.run()
    if "p" not in box:
        check(False, "帶附件的 pipeline 跑得完")
        return
    d = box["p"].doc
    urd, _c = engine._urd_digest(d)
    check("[doc-only]" in urd,
          "只有文件佐證的項目在摘要裡標得出來",
          "不標的話 AI 會把 SOP 讀來的內容算成訪談成果")
    check(urd.index("## Requirement List") == 0,
          "Requirement List 排在最前面（截斷時最後才被切）")
    check("urd-layout" not in urd, "流程圖的座標不進摘要（只會吃掉預算）")

    # 放得下就送全文：寫死字數的話，AI 會把後面其實有寫的內容判成缺口
    from core.schema import Field, Requirement, SECTIONS, URDDocument
    long_doc = URDDocument()
    long_doc.requirements = [Requirement(id="REQ-01", item="需求",
                                         description="描" * 300 + "描述尾端",
                                         scenario_description="情" * 300 + "情境尾端")]
    long_doc.fields["background"] = Field(value="背" * 400 + "背景尾端", source="extracted")
    long_doc.fields["in_scope"] = Field(value=["項目%d" % i for i in range(1, 9)], source="extracted")
    long_doc.fields["roles"] = Field(value=[["角色尾端", "G", "P", "N"]], source="extracted")
    text, cut = engine._urd_digest(long_doc, limit=10000)
    check(not cut and all(k in text for k in ("描述尾端", "情境尾端", "背景尾端", "項目8", "角色尾端")),
          "**放得下時每一項都是全文**（包含清單第 5 項以後）")
    check("['" not in text, "表格不是 Python 的 list 寫法", text[:80])
    facts = [{"pain_points": [{"text": "痛" * 600 + "事實尾端"}]}]
    ftext, fcut = engine._facts_digest(facts, 1, limit=10000)
    check(not fcut and "事實尾端" in ftext, "**原始事實放得下時也是全文**")

    # 放不下：平均縮短，每一項都留開頭，而且標得出來
    long_doc.fields["nfr_availability"] = Field(value="最後一欄的開頭" + "可" * 900, source="extracted")
    short, scut = engine._urd_digest(long_doc, limit=1200)
    check(scut and len(short) <= 1200, "放不下時控制在預算內", "%d" % len(short))
    check("最後一欄的開頭" in short and "描描" in short and "項目1" in short,
          "**排在最後的欄位也看得到開頭**（不是從尾端整段砍掉）")
    check("…（未完）" in short, "被縮短的內容標「未完」，AI 才不會當成沒寫")
    check(all(s.key for s in SECTIONS) and "Non-Functional" in short, "每一節的標題都還在")
    tiny, tcut = engine._urd_digest(long_doc, limit=200)
    check(tcut and engine._CLIP_MARK in tiny, "連開頭都放不下時才從尾端切，而且留痕跡")

    # 分配：一邊用不完的留給另一邊
    check(engine._share_budget(10000, 2000, 3000) == (2000, 3000), "都放得下就照實際長度")
    check(engine._share_budget(10000, 2000, 30000) == (2000, 8000), "URD 用不完的給原始事實")
    check(engine._share_budget(10000, 30000, 2000) == (8000, 2000), "原始事實用不完的給 URD")
    check(engine._share_budget(10000, 30000, 30000) == (5000, 5000), "都放不下就對半分")

    # 提示詞要教 AI 怎麼讀「未完」
    from ai.engine import load_prompt
    check("…（未完）" in load_prompt("p4_review"), "評分提示詞有說明「未完」的意思")

    # 實走一次：長內容進得了真正送出去的提示詞，而且沒有被 _fit 從尾端砍掉
    class Spy(MockProvider):
        got = {}

        def send(self, prompt, tag="", new_conversation=True):
            if tag.startswith("p4_review"):
                Spy.got["p"] = prompt
            return super().send(prompt, tag, new_conversation)

    w2 = PipelineWorker(Meta(title="X"), tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt")),
                        Spy(delay=0))
    logs2 = []
    w2.log.connect(lambda lv, m: logs2.append(m))
    w2.terms_proposed.connect(w2.set_terms)
    w2.run()
    sent = Spy.got.get("p", "")
    check(sent and len(sent) <= engine.PROMPT_BUDGET, "送出的提示詞在預算內", "%d" % len(sent))
    check("內容過長，已截斷" not in sent, "**資料沒有被 `_fit` 從尾端砍掉**")
    check(sent.split("【原始事實】")[-1].strip() != "", "提示詞有帶到原始事實")
    check(not [m for m in logs2 if "Review 的輸入過長" in m], "一般長度的文件不會觸發縮短")


def test_appendix_removed():
    """**Appendix 整節已移除**（2026-10-15 使用者決定：公司 URD 範本沒有這一節）。

    守四件事，都不會拋錯：章節不在、AI 不再被要求產出、四種匯出都沒有、
    舊的 `.urdproj` 讀回來不會留下看不到的那三欄（它們會被翻譯、被語言檢查、
    被 Transcript 算成被引用的行，卻沒有任何地方顯示）。
    """
    print("\n[Appendix 已移除]")
    from core import schema
    from core.schema import Meta, Note, SECTIONS, URDDocument
    from export import render
    from ai.engine import load_prompt

    check(all(s.key != "appendix" for s in SECTIONS)
          and not any(f.key in schema.REMOVED_FIELDS for s in SECTIONS for f in s.fields),
          "章節規格裡沒有 Appendix 與它的三欄")
    prompt = load_prompt("p4_review", urd="", facts="", coverage=0, gap_count=0,
                         gap_list="", aspects="", question_quota=3, output_lang="zh-TW")
    check('"open_questions"' not in prompt and '"assumptions"' not in prompt
          and '"glossary"' not in prompt,
          "Review 的 JSON 契約不再要這三欄（AI 不會白花力氣產）")

    doc = _mock_project()["p"].doc
    outs = {"Markdown": render.to_markdown(doc), "HTML": render.to_html(doc),
            "預覽／PDF": render.to_qt_preview(doc)}
    for name, txt in outs.items():
        check("Appendix" not in txt and "Open Questions" not in txt
              and "Assumptions" not in txt, "%s 沒有 Appendix" % name)
    check("open_questions:" not in render.to_markdown(doc, with_handoff=True),
          "PRD 交接註記也不再列 open_questions")

    old = URDDocument.blank(Meta()).to_dict()
    old["fields"]["open_questions"] = {"value": ["舊的待確認事項"], "source": "inferred"}
    old["fields"]["glossary"] = {"value": [["SFSF", "SuccessFactors"]]}
    old["notes"] = [{"target": "appendix", "title": "t", "text": "x"},
                    {"target": "background", "title": "留著", "text": "y"}]
    got = URDDocument.from_dict(old)
    check(not any(k in got.fields for k in schema.REMOVED_FIELDS),
          "**舊專案檔的三欄讀回來時丟掉**（不留看不到的內容）")
    check([n.target for n in got.notes] == ["background"],
          "掛在 Appendix 上的補充一起丟掉，其他補充留著")

    # 負向控制：載入時不再過濾，上面那條會叫。
    orig = schema.REMOVED_FIELDS
    schema.REMOVED_FIELDS = ()
    try:
        leaked = "open_questions" in URDDocument.from_dict(old).fields
    finally:
        schema.REMOVED_FIELDS = orig
    check(leaked, "負向控制：不過濾時舊欄位真的會留下來（檢查量得到）")


def test_extracted_needs_evidence():
    """宣稱 `extracted` 就必須拿得出通過驗證的佐證，否則本地降級為 inferred。

    2026-09-15 Emma 的第 17 項：同一份逐字稿，中文版的 In Scope 是 Missing，
    英文版卻產出六條並標成 **Extracted**。掛著綠色標籤的幻覺內容比留白危險
    得多 —— 使用者看到 Extracted 就不會再去查證。這是鐵則 5 的直接違反。

    這一條守的是「本地算得出來的事實不要交給 AI 自述」（鐵則 6）：引文驗證
    在前一行就跑完了，有沒有佐證是這一刻就確定的事。
    """
    print("\n[extracted 必須有佐證]")
    from ai.engine import _demote_unbacked
    from core.schema import (Evidence, Field, Requirement, SRC_EXTRACTED,
                             SRC_INFERRED)

    f = Field(value="x", source=SRC_EXTRACTED,
              evidence=[Evidence(line_ref="L0001", quote="q", verified=False)])
    check(_demote_unbacked(f, "k") == SRC_INFERRED,
          "宣稱 extracted 但佐證全部未通過驗證 -> 降級為 inferred",
          "不降級的話，那一欄會掛著綠色標籤，而它背後什麼都沒有")

    f2 = Field(value="x", source=SRC_EXTRACTED,
               evidence=[Evidence(line_ref="L0001", quote="q", verified=True)])
    check(_demote_unbacked(f2, "k") == SRC_EXTRACTED,
          "有通過驗證的佐證就維持 extracted",
          "守門不可以把真的有佐證的欄位一起降級")

    f3 = Field(value="x", source=SRC_INFERRED, evidence=[])
    check(_demote_unbacked(f3, "k") == SRC_INFERRED,
          "本來就是 inferred 的不受影響")

    r = Requirement(id="REQ-01", item="i", source=SRC_EXTRACTED, evidence=[])
    check(_demote_unbacked(r, "REQ-01") == SRC_INFERRED,
          "需求層級同一道守門",
          "需求的 source 預設就是 extracted，不守這裡等於整份清單都是漏洞")


def test_detail_needs_main_flow():
    """需求細節要「情境＋主流程＋驗收條件」三者齊全才算填好。

    2026-09-15 Emma 的第 22 項：英文版顯示 4/6 Sections Filled，而
    Requirement Detail 底下大片「未取得」—— 舊判準只看情境與驗收條件，
    一條沒有任何主流程的需求照樣算完整，使用者因此高估了那份文件。
    """
    print("\n[需求細節要三者齊全]")
    from core import completeness as C
    from core.schema import Meta, Requirement, URDDocument

    def detail_stat(**kw):
        d = URDDocument.blank(Meta(title="Y"))
        d.requirements = [Requirement(id="REQ-01", item="A", description="d",
                                      source="extracted", **kw)]
        st = C.compute(d)
        return [s for s in st.sections if s.key == "req_detail"][0]

    full = dict(scenario_description="S", main_flow=["step"],
                acceptance_criteria=["Given..."])
    check(detail_stat(**full).filled == 1, "三者齊全 -> 算填好")
    for drop in ("scenario_description", "main_flow", "acceptance_criteria"):
        kw = dict(full)
        kw[drop] = "" if drop == "scenario_description" else []
        check(detail_stat(**kw).filled == 0,
              "缺 %s -> 不算填好" % drop,
              "少一項就算完整的話，n/n Sections Filled 會高估這份文件")


def test_checklist():
    """**補齊清單**（2026-10-15 使用者：優先修正與追問清單合成一張）。

    守七件事，全部不拋錯：
    1. 每一項只出現一次：AI 的 ask 建議指到本地缺口的欄位時併進缺口；
       AI 追問跟某則 ask 建議同一句時只留建議。
    2. 每一項都帶對應評分／類型／重要性；缺口一律 coverage＋ask，
       空白 high、只有文件佐證 medium（本地規則）。
    3. 篩選真的會篩；評分條的「待補 N 項」點了就篩成那一項。
    4. 改類型：存在那則建議本身，追問表跟著多一題／少一題；缺口不能改。
    5. 勾選：修正 URD 那一欄改過就自動勾（不能手動取消）；其他手動，
       存進 `Project.asked` 並標成有未存的變更。**沒有「未問／已問」標籤**。
    6. 舊專案檔：「加入追問清單」留下的補問併回原建議，不會變成兩項。
    7. AI 給的類型認不得時：有問句就當 ask，沒有就當 edit。
    """
    print("\n[補齊清單]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from ai import engine
    from core import checklist as cl
    from core.schema import (ACTION_ASK, ACTION_EDIT, Analysis, ST_CONFIRMED,
                             StrategyItem, Suggestion)
    from export import render
    from ui.tab_analysis import AnalysisTab

    p = _mock_project()["p"]
    doc = p.doc
    items = cl.build(doc)

    # 7. 類型收斂
    check(engine._norm_action("Ask") == ACTION_ASK and engine._norm_action("修正") == ACTION_EDIT,
          "AI 的類型寫法收斂得回來")
    check(engine._norm_action("??", "誰核准？") == ACTION_ASK
          and engine._norm_action("", "") == ACTION_EDIT,
          "認不得的類型：有問句當 ask、沒有當 edit")

    # 2. 三個維度
    check(all(i.subscore in cl.SUBSCORE_KEYS + [cl.SUB_OTHER] for i in items)
          and all(i.action in (ACTION_ASK, ACTION_EDIT) for i in items)
          and all(i.severity in cl.SEV_ORDER for i in items),
          "每一項都帶對應評分／類型／重要性")
    gaps = [i for i in items if i.origin == cl.ORIGIN_GAP]
    check(gaps and all(g.subscore == "coverage" and g.is_ask for g in gaps
                       if g.field_key != cl.KPI_FIELD),
          "缺口一律對應完整度、類型是問 Stakeholders（本地）")
    check(all(g.severity == ("high" if g.gap_kind == "missing" else "medium") for g in gaps
              if g.field_key != cl.KPI_FIELD),
          "缺口的重要性是本地規則：空白 high、只有文件佐證 medium")
    check({i.action for i in items} == {ACTION_ASK, ACTION_EDIT},
          "這份測試資料兩種類型都有（不然下面驗不到）")

    # 1. 去重
    g0 = gaps[0]
    dup = Suggestion(severity="high", title="AI 也發現了", action=ACTION_ASK,
                     question="AI 寫的問句？", target_field=g0.field_key, target_section="nfr")
    doc.analysis.suggestions.append(dup)
    same_q = doc.analysis.suggestions[0]
    doc.analysis.strategy.append(StrategyItem(question=same_q.question or same_q.title))
    items2 = cl.build(doc)
    g1 = next(i for i in items2 if i.key == g0.key)
    check(len(items2) == len(items) and g1.question == "AI 寫的問句？" and g1.severity == "high",
          "**同一件事只列一次**：AI 指到缺口的欄位就併進缺口（問句用 AI 的、判斷留本地）",
          "%d -> %d" % (len(items), len(items2)))
    # 負向控制：拿掉去重（兩條都拿掉），上面那條會叫。
    o_gap, o_norm = cl._gap_for, cl._norm
    cl._gap_for = lambda gaps, s: None
    cl._norm = lambda t: object()
    try:
        caught = len(cl.build(doc)) == len(items) + 2
    finally:
        cl._gap_for, cl._norm = o_gap, o_norm
    check(caught, "負向控制：沒有去重時多出兩項（上一條量得到）")
    doc.analysis.suggestions.remove(dup)
    doc.analysis.strategy.pop()

    # 畫面
    tab = AnalysisTab()
    tab.setAttribute(Qt.WA_DontShowOnScreen, True)
    tab.resize(1440, 900)
    tab.show()
    changed = []
    tab.asked_changed.connect(lambda: changed.append(1))
    asked = p.asked
    tab.set_document(doc, None, p.docs(), asked=asked)
    for _ in range(3):
        app.processEvents()
    rows = _rows(tab)
    check(len(rows) == len(items), "清單上的列數＝補齊清單的項目數", "%d vs %d" % (len(rows), len(items)))
    words = [l.text() for r in rows for l in r.findChildren(QLabel)]
    check("未問" not in words and "已問" not in words,
          "**沒有「未問／已問」標籤**（使用者：螢幕上標籤太多）")

    # 3. 篩選
    tab._set_sub("quantification")
    app.processEvents()
    rs = _rows(tab)
    check(rs and all(r.item.subscore == "quantification" for r in rs),
          "依對應評分篩選", str([r.item.subscore for r in rs]))
    tab._set_type(ACTION_EDIT)
    tab._set_sub("all")
    app.processEvents()
    check(all(r.item.action == ACTION_EDIT for r in _rows(tab)), "依類型篩選")
    tab._set_type("all")
    lk = tab.bar_links["specificity"]
    n_spec = sum(1 for i in items if i.subscore == "specificity")
    check(not lk.isHidden() and str(n_spec) in lk.text(),
          "評分條寫出「待補 N 項」", lk.text())
    lk.click()
    app.processEvents()
    rs = _rows(tab)
    check(len(rs) == n_spec and all(r.item.subscore == "specificity" for r in rs),
          "**點「待補 N 項」-> 清單只剩那一項的扣分**", "%d / %d" % (len(rs), n_spec))
    tab._set_group("aspect")
    app.processEvents()
    check(len(_rows(tab)) == n_spec, "換成依面向排列，項目數不變")
    tab._set_sub("all")
    tab._set_group("sev")
    app.processEvents()

    # 4. 改類型
    edit_row = next(r for r in _rows(tab) if r.item.action == ACTION_EDIT)
    n_q0 = len(render.outline_questions(doc))
    edit_row.btn_swap.click()
    app.processEvents()
    app.processEvents()
    check(edit_row.item.ref.action == ACTION_ASK and len(render.outline_questions(doc)) == n_q0 + 1,
          "**改成問 Stakeholders -> 存在那則建議上，追問表多一題**")
    check(changed, "改類型算有未存的變更")
    sw = next(r for r in _rows(tab) if r.item.key == edit_row.item.key)
    sw.btn_swap.click()
    app.processEvents()
    app.processEvents()
    check(len(render.outline_questions(doc)) == n_q0, "改回來，追問表也少一題")
    gap_row = next(r for r in _rows(tab) if r.item.origin == cl.ORIGIN_GAP)
    check(gap_row.btn_swap is None, "缺口沒有「改類型」（只能靠問人補）")

    # 5. 勾選
    changed.clear()
    ask_row = next(r for r in _rows(tab) if r.item.origin != cl.ORIGIN_GAP and r.item.is_ask)
    key = ask_row.item.key
    ask_row.box.setChecked(True)
    app.processEvents()
    app.processEvents()
    check(key in asked and changed, "**手動勾選存進專案檔，並標成有未存的變更**")
    check(tab.lb_progress.text().startswith("已處理 1 /"), "進度跟著動", tab.lb_progress.text())
    r2 = next(r for r in _rows(tab) if r.item.key == key)
    r2.box.setChecked(False)
    app.processEvents()
    check(key not in asked, "取消勾選就拿掉")
    edit_it = next(i for i in tab._items if i.action == ACTION_EDIT and i.field_key in doc.fields)
    doc.fields[edit_it.field_key].status = ST_CONFIRMED
    tab.refresh_progress()
    app.processEvents()
    app.processEvents()
    er = next(r for r in _rows(tab) if r.item.key == edit_it.key)
    check(er.box.isChecked() and not er.box.isEnabled(),
          "**修正 URD 那一欄確認過 -> 自動勾、不能手動取消**")
    check(edit_it.key not in asked, "自動勾的不寫進專案檔（那是本地算的，不是第二份真相）")
    # 負向控制：自動判斷壞掉時，上一條會叫。
    orig_auto = AnalysisTab._auto_done
    AnalysisTab._auto_done = lambda self, it: False
    try:
        tab._render_list()
        er = next(r for r in _rows(tab) if r.item.key == edit_it.key)
        broken = not er.box.isChecked()
    finally:
        AnalysisTab._auto_done = orig_auto
    check(broken, "負向控制：自動判斷壞掉時勾選框真的不會勾（檢查量得到）")
    doc.fields[edit_it.field_key].status = "ai_draft"
    tab.close()

    # 8. Business KPI 空白：選填欄位，但另外列一項（量化程度、medium、問人）
    kf = doc.fields["business_kpi"]
    saved = kf.value
    kf.value = []
    kpi = next((i for i in cl.build(doc) if i.field_key == "business_kpi"), None)
    check(kpi is not None and kpi.subscore == "quantification" and kpi.severity == "medium"
          and kpi.is_ask,
          "**Business KPI 空著 -> 列一項（對應 KPI 量化程度、Medium、問 Stakeholders）**")
    check(any(q["field_key"] == "business_kpi" for q in render.outline_questions(doc)),
          "它也在匯出的追問表裡")
    from core import completeness
    cov_empty = completeness.local_coverage(doc)
    kf.value = saved
    check(completeness.local_coverage(doc) == cov_empty,
          "完整度分數不受影響（KPI 仍是選填）")
    check(not any(i.field_key == "business_kpi" and i.origin == cl.ORIGIN_GAP
                  for i in cl.build(doc)),
          "負向控制：KPI 有內容時這一項就不在（檢查量得到）")

    # 9. 圖示：同一項評分在評分條、清單標籤用同一個圖示；路線各一個圖示
    from ui import tab_analysis as TA
    from ui.widgets.common import Glyph, IconPill
    t3 = AnalysisTab()
    t3.set_document(doc, None, p.docs(), asked=[])

    def consistent(tab):
        bars = {k: b.glyph.kind for k, b in tab.bars.items()}
        rows = [(r.item.subscore, pl.icon.kind) for r in _rows(tab)
                for pl in r.findChildren(IconPill) if pl.icon.kind in TA.SUBSCORE_GLYPH.values()
                and pl.icon.kind not in ("edit", "ask")]
        return bool(rows) and all(bars.get(sub, TA.SUBSCORE_GLYPH["other"]) == g
                                  for sub, g in rows if sub in bars)
    check(consistent(t3), "**同一項評分：評分條與清單標籤用同一個圖示**")
    check(len(set(TA.SUBSCORE_GLYPH.values())) == len(TA.SUBSCORE_GLYPH)
          and len(set(TA.ROUTE_GLYPH.values())) == len(TA.ROUTE_GLYPH),
          "每一項評分、每一條路線的圖示都不一樣")
    orig_map = dict(TA.SUBSCORE_GLYPH)
    TA.SUBSCORE_GLYPH["specificity"], TA.SUBSCORE_GLYPH["quantification"] = "quant", "spec"
    try:
        t4 = AnalysisTab()
        t4.set_document(doc, None, p.docs(), asked=[])
        for k, b in t4.bars.items():          # 評分條照舊的對照畫（模擬兩處各自維護）
            b.glyph.kind = orig_map[k]
        caught = not consistent(t4)
    finally:
        TA.SUBSCORE_GLYPH.clear()
        TA.SUBSCORE_GLYPH.update(orig_map)
    check(caught, "負向控制：兩處的圖示對不上時真的會叫")

    # 6. 舊專案檔
    a = Analysis(suggestions=[Suggestion(title="例外核准路徑未定義")],
                 strategy=[StrategyItem(question="例外核准路徑未定義", origin="user"),
                           StrategyItem(question="另一題")]).migrate()
    check(len(a.strategy) == 1 and a.suggestions[0].action == ACTION_ASK,
          "舊版的補問併回原建議（改成 ask），不會變成兩項")


def test_custom_questions():
    """**補齊清單裡自己加題目**（2026-11-06）。守五件不拋錯的事：

    1. 從畫面加得進去：「新增題目」打開就地的輸入區，空白不收，加了之後
       清單多一列、帶「自行新增」、Q-ID 是最後一號，並標成有未存的變更。
    2. 篩選擋住它的時候回到「全部」—— 加了卻看不到，使用者會以為沒加成功。
    3. 可以編輯（同一個 Q-ID）、可以刪除（勾選紀錄一起清掉）；
       沒有「改成修正 URD」，`set_action` 也拒絕。
    4. **重跑 AI 分析不會把它清掉**（engine 會整個換掉 `doc.analysis`）。
    5. 負向控制：題目若放在 `analysis` 裡，第 4 條真的會叫。
    """
    print("\n[自己加題目]")
    from PyQt5.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from core import checklist as cl
    from core.schema import ACTION_EDIT, Analysis
    from export import render
    from ui.tab_analysis import AnalysisTab

    p = _mock_project()["p"]
    doc = p.doc
    n0 = len(cl.build(doc))
    tab = AnalysisTab()
    tab.resize(1440, 900)
    tab.show()
    changed = []
    tab.asked_changed.connect(lambda: changed.append(1))
    tab.set_document(doc, None, p.docs(), asked=p.asked)
    app.processEvents()

    # 1. 新增
    tab._set_type(ACTION_EDIT)              # 先篩成「修正 URD」，新題目會被擋住
    app.processEvents()
    check(tab.q_form.isHidden(), "輸入區平常收著")
    tab.btn_add_q.click()
    app.processEvents()
    check(not tab.q_form.isHidden(), "按「新增題目」打開輸入區")
    tab.btn_q_save.click()
    app.processEvents()
    check(not doc.custom_questions and not tab.lb_q_err.isHidden(),
          "空白的題目不收，而且講出原因")
    text = "上次會議沒講完：海外offer 要不要走同一條簽核？"
    tab.q_text.setPlainText(text)
    tab.q_sev.setCurrentIndex(tab.q_sev.findData("high"))
    tab.q_section.setCurrentIndex(max(1, tab.q_section.findData("background")))
    tab.btn_q_save.click()
    app.processEvents(); app.processEvents()
    check(len(doc.custom_questions) == 1 and doc.custom_questions[0].question == text
          and doc.custom_questions[0].severity == "high", "題目存進 URD 文件（不在 analysis 裡）")
    check(tab.q_form.isHidden() and changed, "加完收起輸入區，並標成有未存的變更")
    rows = [r for r in _rows(tab) if r.item.origin == cl.ORIGIN_CUSTOM]
    qids = [q["qid"] for q in render.outline_questions(doc)]
    check(len(rows) == 1 and rows[0].qid == qids[-1],
          "**加了就看得到**（篩選回到全部），Q-ID 是最後一號",
          "%d 列，%s vs %s" % (len(rows), rows[0].qid if rows else "-", qids[-1:]))
    words = [lb.text() for lb in rows[0].findChildren(QLabel)] if rows else []
    check("自行新增" in words, "標「自行新增」，不會被看成 AI 建議")
    check(rows and rows[0].btn_swap is None and rows[0].btn_edit is not None
          and rows[0].btn_del is not None and rows[0].btn_del.objectName() == "Danger",
          "有編輯與刪除（Danger），沒有「改成修正 URD」")
    check(not cl.set_action(rows[0].item, ACTION_EDIT), "set_action 拒絕改自己加的題目")
    check(len(tab._items) == n0 + 1, "清單多一項")

    # 3. 編輯
    qid = rows[0].qid
    rows[0].btn_edit.click()
    app.processEvents()
    check(not tab.q_form.isHidden() and tab.q_text.toPlainText() == text
          and tab.q_sev.currentData() == "high", "編輯時帶出原本的內容")
    tab.q_text.setPlainText(text + "（含外派）")
    tab.btn_q_save.click()
    app.processEvents(); app.processEvents()
    rows = [r for r in _rows(tab) if r.item.origin == cl.ORIGIN_CUSTOM]
    check(len(doc.custom_questions) == 1 and doc.custom_questions[0].question.endswith("（含外派）")
          and rows and rows[0].qid == qid, "改了問句，題號不變、不會多一題")

    # 4. 重跑 AI 分析
    doc.analysis = Analysis(summary="重跑的結果")
    check(any(i.origin == cl.ORIGIN_CUSTOM for i in cl.build(doc)),
          "**重跑 AI 分析之後，自己加的題目還在**")
    # 5. 負向控制：題目若存在 analysis.strategy（第一版會犯的錯），重跑就沒了。
    from core.schema import StrategyItem
    probe = Analysis(strategy=[StrategyItem(question="放在 analysis 裡的題目", origin="user")])
    holder = type(doc)(); holder.analysis = probe
    holder.analysis = Analysis()
    check(not any("放在 analysis" in i.title for i in cl.build(holder)),
          "負向控制：放在 analysis 裡的題目，重跑之後真的會不見")
    tab.set_document(doc, None, p.docs(), asked=p.asked)
    app.processEvents()

    # 刪除（確認框換成直接同意，offscreen 不能卡在對話框上）
    rows = [r for r in _rows(tab) if r.item.origin == cl.ORIGIN_CUSTOM]
    rows[0].box.setChecked(True)
    app.processEvents(); app.processEvents()
    key = rows[0].item.key
    check(key in p.asked, "自己加的題目也能勾成已處理")
    tab._confirm_delete = lambda _it: False
    rows = [r for r in _rows(tab) if r.item.origin == cl.ORIGIN_CUSTOM]
    rows[0].btn_del.click()
    app.processEvents()
    check(len(doc.custom_questions) == 1, "確認框按「否」就不刪")
    tab._confirm_delete = lambda _it: True
    rows[0].btn_del.click()
    app.processEvents(); app.processEvents()
    check(not doc.custom_questions and key not in p.asked
          and not any(r.item.origin == cl.ORIGIN_CUSTOM for r in _rows(tab)),
          "刪除：題目、勾選紀錄、清單上的那一列一起拿掉")
    tab.close()


def test_page_structure():
    """**一進來就知道這頁做什麼、先做什麼**。

    1. 三節依「總覽 → 補齊清單 → 解法」排列；沒有落地路徑時第 3 節與它的
       導覽鈕一起藏起來。
    2. 頁內導覽點了真的會捲到那一節，捲動時亮的是目前那一節。
    3. 「建議下一步」已拿掉（2026-10-15 使用者：補齊清單已經很清楚）。
    """
    print("\n[AI Analysis 的頁面結構]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from core import checklist as cl
    from ui.tab_analysis import AnalysisTab

    doc = _mock_project()["p"].doc
    tab = AnalysisTab()
    tab.setAttribute(Qt.WA_DontShowOnScreen, True)
    tab.resize(1440, 800)
    tab.show()
    jumps = []
    tab.jump_requested.connect(lambda a, b: jumps.append((a, b)))
    tab.set_document(doc)
    for _ in range(4):
        app.processEvents()

    keys = [k for k, _w in tab._sections]
    check(keys == ["overview", "checklist", "solution"],
          "三節的順序：總覽 → 補齊清單 → 解法", str(keys))
    titles = [lb.text() for lb in tab.column.findChildren(QLabel)]
    for t in ("審查總覽 Review Overview", "補齊清單 Action Checklist"):
        check(t in titles, "頁面上有「%s」" % t)
    check(not any(t.startswith(("優先修正", "追問清單")) for t in titles),
          "沒有舊的「優先修正」「追問清單」兩節")
    check(bool(tab.lb_intro.text()), "第一節的 ⓘ 有一段導讀")
    check(tab.sol_wrap.isHidden() and tab._nav["solution"].isHidden(),
          "沒有落地路徑時第 3 節與導覽鈕一起藏")

    sb = tab.scroll.verticalScrollBar()
    check(sb.maximum() > 0, "這一頁長到需要捲動（下面幾條才量得到東西）", str(sb.maximum()))
    tab.scroll_to("checklist")
    app.processEvents()
    check(sb.value() > 0 and tab._nav["checklist"].isChecked(),
          "按「補齊清單」-> 捲到第 2 節，而且那一顆亮著", "value=%d" % sb.value())
    sb.setValue(0)
    app.processEvents()
    check(tab.current_section() == "overview" and tab._nav["overview"].isChecked(),
          "捲回頂端 -> 亮的是「審查總覽」", tab.current_section())

    check(not hasattr(tab, "next_card") and "建議下一步" not in titles,
          "**沒有「建議下一步」**（同一件事不在兩處講）")
    from PyQt5.QtWidgets import QPushButton
    prim = [b for b in tab.findChildren(QPushButton) if b.objectName() == "Primary"]
    check(not prim, "這一頁沒有 Primary（沒有非按不可的那一顆）", str(len(prim)))

    # 負向控制：量不到節的位置時，按導覽鈕捲不過去 —— 上面那條會叫。
    orig = AnalysisTab._section_top
    AnalysisTab._section_top = lambda self, w: 0
    try:
        sb.setValue(0)
        tab.scroll_to("checklist")
        broken = sb.value() == 0
    finally:
        AnalysisTab._section_top = orig
    check(broken, "負向控制：位置量錯時捲動值真的不會動（檢查量得到）")
    tab.close()


def test_workbench():
    """**AI Analysis 是工作台**：導覽、下一步、摘要、回填的追問表、寬度、
    導覽的完成狀態、ⓘ、導入 AI 可能性。"""
    print("\n[AI 審查與修正工作台]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication, QLabel, QPushButton
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from core.schema import Evidence, SRC_KIND_INTERVIEW, SRC_KIND_QA, ST_CONFIRMED, Source
    from core.transcript import Line, TranscriptDoc
    from ui import theme as T
    from ui.tab_analysis import AnalysisTab
    from ui.widgets.common import Expandable

    p = _mock_project()["p"]
    doc = p.doc
    tab = AnalysisTab()
    tab.setAttribute(Qt.WA_DontShowOnScreen, True)
    tab.resize(1440, 900)
    tab.show()
    jumps = []
    tab.jump_requested.connect(lambda a, b: jumps.append((a, b)))
    tab.set_document(doc, None, p.docs(), asked=p.asked)
    for _ in range(4):
        app.processEvents()

    # 1. 導覽列：跟 URD 的「章節」是同一個元件
    from ui.tab_urd import OutlineRail
    from ui.widgets.common import NavRail, RailRow
    rail = tab._nav["overview"].parentWidget()
    urd_rail = OutlineRail()
    check(all(type(r) is RailRow for r in tab._nav.values()) and isinstance(rail, NavRail)
          and isinstance(urd_rail.rows[0], RailRow),
          "**導覽列與 URD 章節同一個元件**（NavRail＋RailRow）")
    check(rail.width() == urd_rail.minimumWidth() == urd_rail.maximumWidth()
          and rail.objectName() == urd_rail.objectName() == "Rail",
          "寬度與底色也一樣", "%d vs %d" % (rail.width(), urd_rail.minimumWidth()))
    check(tab._nav["checklist"].num.text() == "2"
          and tab._nav["checklist"].sub.text() == "Action Checklist"
          and tab._nav["checklist"].text.text() == "補齊清單",
          "每一列：序號＋中文標題＋英文名")
    urd_rail.deleteLater()

    # 2. 補齊清單的「前往」真的會跳
    from ui.tab_analysis import _CheckRow
    row = next(r for r in tab.findChildren(_CheckRow) if r.btn_jump is not None)
    row.btn_jump.click()
    app.processEvents()
    check(bool(jumps) and jumps[-1][0] == row.item.section,
          "「前往」真的會發出跳轉，而且跳到那一項指的章節", str(jumps[-1:]))

    # 3. 摘要＋展開
    exps = [e for e in tab.findChildren(Expandable) if e.isVisibleTo(tab)]
    check(bool(exps), "長文字走摘要元件（%d 個）" % len(exps))
    check(all(not e.btn.isHidden() for e in exps if e.short.clamped)
          and all(e.btn.isHidden() for e in exps if not e.short.clamped),
          "**真的被截斷才有「展開」**")

    # 4. 導覽的完成狀態：清單每一項都處理過才算完成
    check(tab.nav_state("checklist") == "todo", "② 補齊清單一開始是待處理")
    for it in tab._items:
        if it.key not in p.asked:
            p.asked.append(it.key)
    tab.refresh_progress()
    check(tab.nav_state("checklist") in ("done", "current"),
          "**每一項都勾了 -> ② 已完成**", tab.nav_state("checklist"))
    del p.asked[:]
    tab.refresh_progress()
    check(tab.nav_state("checklist") == "todo", "取消之後又變回待處理")
    orig = AnalysisTab.is_done
    AnalysisTab.is_done = lambda self, it: True
    try:
        t2 = AnalysisTab()
        t2.set_document(_mock_project()["p"].doc)
        broken = t2.nav_state("checklist") != "todo"
    finally:
        AnalysisTab.is_done = orig
    check(broken, "負向控制：處理判斷壞掉時狀態真的會變（檢查量得到）")

    # 5. ⓘ：每一項評分點了開小視窗；分數底下沒有說明句
    texts = [l.text() for l in tab.score_card.findChildren(QLabel) if l.isVisibleTo(tab)]
    from core.schema import QUALITY_SUBSCORES
    check(not [d for _k, _t, d in QUALITY_SUBSCORES if d in texts], "分數底下沒有說明句")
    for b in tab.bars.values():
        b._toggle_help()
        app.processEvents()
        ok = b.help_visible()
        b.lb._info_popup.close()
        check(ok, "%s 的 ⓘ 點了開小視窗" % b.lb.text())

    # 6. 回填的追問表：每一題的狀態（本地算的）
    qa = TranscriptDoc(filename="追問表.docx", kind="qa", source_id="Q1")
    qa.lines = [Line(ref="Q1-0001", speaker="林PM", text="Q-01 KPI？ → 兩天以內"),
                Line(ref="Q1-0002", speaker="林PM", text="Q-02 誰核准？ → 處長")]
    doc.sources = [Source(id="T1", kind=SRC_KIND_INTERVIEW, title="t.txt"),
                   Source(id="Q1", kind=SRC_KIND_QA, title="追問表.docx")]
    f = next(iter(doc.fields.values()))
    f.evidence.append(Evidence(source_id="Q1", line_ref="Q1-0001", quote="兩天以內", verified=True))
    tab.set_document(doc, None, {"Q1": qa})
    out = " ".join(_labels(tab.qa_holder))
    check("2 題有答案，其中 1 題" in out, "回填的追問表：有答案 2 題、寫進 URD 1 題", out[:80])
    pills = [l.text() for l in tab.findChildren(QLabel)]
    check(pills.count("已放入 URD") == 1 and pills.count("已回答") == 1,
          "回填的每一題各自標「已放入 URD」或「已回答」（本地算的）")
    check(not any(b.text() in ("標記已回答",) for b in tab.findChildren(QPushButton)),
          "**沒有手動的「已回答」**（只從回填的表算）")
    f.evidence[-1].verified = False
    tab.set_document(doc, None, {"Q1": qa})
    out = " ".join(_labels(tab.qa_holder))
    check("其中 0 題" in out, "負向控制：對不回原文的引文不算「已寫進 URD」", out[:80])

    # 7. 寬度
    check(tab.column.maximumWidth() == T.ANALYSIS_MAX
          and dict(tab._sections)["checklist"].maximumWidth() == T.CARD_MAX,
          "整頁 %d、清單那一節 %d" % (T.ANALYSIS_MAX, T.CARD_MAX))

    # 8. 導入 AI 可能性
    from ai import mockdata
    from core import solution as sol
    sp = sol.SolutionPreview.from_dict({"route": "existing_tool",
                                        "ai_opportunities": mockdata.SOLUTION["ai_opportunities"]})
    check([o["level"] for o in sp.ai_opportunities] == ["high", "medium", "low"],
          "導入 AI 可能性帶高中低")
    old = sol.SolutionPreview.from_dict({"ai_opportunities": ["舊版的一句話"]})
    check(old.ai_opportunities == [{"part": "舊版的一句話", "level": "", "reason": ""}],
          "舊專案檔的純字串讀得回來（不假裝知道等級）")
    tab.set_document(doc, sp, p.docs(), asked=p.asked)
    lbls = [l.text() for l in tab.sol_wrap.findChildren(QLabel)]
    check("導入 AI 可能性" in lbls and "高" in lbls and "低" in lbls,
          "畫面上有「導入 AI 可能性」與等級 chip")
    tab.close()


def main() -> int:
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    box = _mock_project()
    if "p" not in box:
        print("Mock pipeline 失敗：%s" % box.get("e", ""))
        return 1
    doc = box["p"].doc
    test_local_coverage(doc)
    test_subscore_link(doc)

    # 上面兩支會改寫 doc.analysis，重跑一次拿乾淨的文件給畫面用。
    doc2 = _mock_project()["p"].doc
    test_screen_equals_export(doc2)
    test_no_interview(_mock_project()["p"].doc)
    test_landing()
    test_aspects()
    test_search(doc)
    test_progress()
    test_digest()
    test_appendix_removed()
    test_extracted_needs_evidence()
    test_detail_needs_main_flow()
    test_checklist()
    test_custom_questions()
    test_page_structure()
    test_workbench()

    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("AI Analysis 全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
