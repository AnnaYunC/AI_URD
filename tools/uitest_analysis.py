"""AI Analysis 的驗收：分數是誰算的、扣分有沒有人解釋、畫面等不等於匯出。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_analysis.py

**這一支守的是「分數的可信度分層」。** 這個分頁上同時有兩種數字：
本地決定性計算的（跑幾次都一樣）與 AI 評的（會飄）。三種失效方式全都
**不會拋任何錯誤**，所以只能靠工具攔：

1. Coverage 被 AI 的值蓋掉 —— 畫面照樣標「本地計算」，但那是 AI 給的，
   而且它與旁邊的 `n/n Sections Filled` 用的是相反的規則。
2. 分數低卻沒有任何建議解釋它 —— 使用者看到一個無法追問的數字。
3. 畫面上的訪談大綱少了本地算出的那一層 —— 螢幕顯示 6 題、
   按下匯出拿到 27 項，使用者不會知道該信哪一份。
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


def test_screen_equals_export(doc):
    print("\n[畫面上的訪談大綱 == 匯出的訪談大綱]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from export.render import outline_gaps
    from ui.tab_analysis import AnalysisTab

    tab = AnalysisTab()
    tab.set_document(doc)
    texts = " ".join(_labels(tab.outline_holder))
    gaps = outline_gaps(doc)
    md = _qa_text(doc)

    check(bool(gaps), "這份測試文件確實有缺口可以驗",
          "沒有缺口的話這個測試等於沒跑")
    missed = [g["field"] for g in gaps if g["field"] not in texts]
    check(not missed, "本地算出的每一項缺口都出現在畫面上",
          "畫面少了 %r —— 螢幕與匯出不一致" % missed[:3])
    check(all(g["field"] in md for g in gaps),
          "同樣每一項也都出現在匯出的追問表裡")

    qs = [s.question for s in doc.analysis.strategy]
    check(all(q in texts for q in qs), "AI 建議追問也都在畫面上")
    check("必問" in texts or "必問" in " ".join(_labels(tab.outline_holder)),
          "兩層有分開標示（哪些是本地算的、哪些是 AI 建議的）")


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
    texts = " ".join(_labels(tab.outline_holder))
    md = _qa_text(doc)
    used = {g["aspect"] for g in gaps}
    used |= {asp.normalize(getattr(s, "aspect", "") or "")
             for s in doc.analysis.strategy}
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


def test_appendix_source_honesty():
    """Appendix 三欄不可以宣稱 `extracted`，而且要經過形狀收斂。

    2026-09-17 審視一份真實輸出時發現，`_apply_review()` 寫這三欄的那一段
    是**一條沒有守門的旁路**：

    * `open_questions` 的 source 被寫死成 `extracted`。而 `p4_review.md` 的
      JSON 契約裡這三個 key 回的是純陣列 —— 沒有 source、沒有 evidence。
      也就是說這裡結構上不可能有任何通過驗證的佐證，卻掛著綠色標籤。
      那正是 `_demote_unbacked()` 存在的理由（Emma #17），而它從來沒被套到
      這三欄上。使用者看到 Extracted 就不會再去查證 —— 鐵則 5 被打穿。
    * `f.value = val` 直接落檔，跳過 `coerce_value()`。`glossary` 是 table
      欄位，模型回錯形狀就會繞過 `_table_row()` 直接進文件。

    兩件事都不拋錯，畫面看起來完全正常。
    """
    print("\n[Appendix 三欄的 source 誠實性與形狀]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as _tr
    from core.schema import Meta, URDDocument, SRC_EXTRACTED

    t = _tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    w = PipelineWorker(Meta(title="x"), t, MockProvider(delay=0))
    doc = URDDocument.blank(Meta())
    w._apply_review(doc, {
        "open_questions": ["誰負責治理最低年資的上限？"],
        "assumptions": ["假設 HR 核心系統即時提供職等。"],
        # 刻意回**物件**而不是 [[term, def]] —— 契約寫的是後者。
        "glossary": [{"Term": "SSP", "Definition": "Specialist Skill Program"}],
        "subscores": {}, "summary": "", "suggestions": [], "strategy": [],
    })

    for key in ("open_questions", "assumptions", "glossary"):
        f = doc.field(key)
        check(f.source != SRC_EXTRACTED,
              "%s 沒有宣稱 extracted" % key,
              "source=%s，而這一欄結構上不可能有佐證" % f.source)

    g = doc.field("glossary").value
    check(isinstance(g, list) and g and isinstance(g[0], list) and len(g[0]) == 2,
          "**glossary 收到物件也被收斂成 table**（跟其他欄位走同一條路）",
          "得到 %r" % (g,))
    check(g and g[0][0] == "SSP" and "Specialist" in g[0][1],
          "收斂沒有掉內容", "得到 %r" % (g,))


def test_appendix_guidance():
    """Appendix 三欄：提示詞有說明，而且全空時會留下可判讀的 warn。

    2026-09-04 使用者拿真實逐字稿跑，回報 open_questions / assumptions /
    glossary 三欄都是空的，**而且沒有任何訊息可以判斷是逐字稿沒東西還是
    系統沒做**。根因：`p4_review.md` 以前只在 JSON 結構裡列了這三個 key，
    一句說明都沒有——模型自然回空陣列。而 mock 資料三欄都有值，所以
    開發機上永遠看不到這個問題（典型的「已驗證 vs 未驗證」陷阱）。

    兩層都驗：提示詞真的講了、以及本地真的會發出可判讀的訊號。
    """
    print("\n[Appendix 三欄的提示詞與空值訊號]")
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core.schema import Meta, URDDocument

    prompt = open(os.path.join(ROOT, "ai", "prompts", "p4_review.md"),
                  encoding="utf-8").read()
    check("【Appendix 三欄" in prompt, "提示詞有一段專門講這三欄")
    for key in ("open_questions", "assumptions", "glossary"):
        # 不只是 JSON 結構裡出現一次——要真的有說明文字
        check(prompt.count(key) >= 2, "%s 除了 JSON 結構之外還有說明" % key,
              "出現 %d 次" % prompt.count(key))
    check("不要硬掰" in prompt,
          "**而且明講擷取不到就留空**（硬掰的假設會被當成真的，比留白有害）")

    w = PipelineWorker(Meta(), None, MockProvider(delay=0))
    logs = []
    w.log.connect(lambda lv, t: logs.append((lv, t)))

    doc = URDDocument.blank(Meta())
    facts = [{"open_questions": [{"text": "A 還沒決定"}, {"text": "B 沒結論"}]}]
    w._warn_empty_appendix(doc, facts)
    check(any(lv == "warn" and "Appendix" in t for lv, t in logs),
          "三欄全空時有 warn")
    check(any("素材有" in t for lv, t in logs),
          "**而且分得出「素材有、模型沒收斂」**——這正是使用者問的那個問題",
          str([t[:24] for lv, t in logs]))

    logs.clear()
    doc2 = URDDocument.blank(Meta())
    doc2.field("open_questions").value = ["x"]
    doc2.field("assumptions").value = ["y"]
    doc2.field("glossary").value = [["a", "b"]]
    w._warn_empty_appendix(doc2, facts)
    check(not logs, "**負向控制**：三欄都有值時完全不吵", str(logs))

    logs.clear()
    w._warn_empty_appendix(URDDocument.blank(Meta()), [{"open_questions": []}])
    check(any("Appendix" in t for lv, t in logs)
          and not any("素材有" in t for lv, t in logs),
          "**負向控制**：素材本來就沒有時，不誣賴模型（只說空，不說沒照做）")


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


def test_actionable():
    """**這一頁要回答「接下來做什麼」**（2026-10-14 UI/UX 審查）。

    守四件事，全部不拋錯：
    1. 主要問題最多三則、最嚴重的排前面，每則都有真的會跳的按鈕。
    2. 建議卡片印得出「影響／建議補充」；舊資料沒有這兩個鍵時不印空標題。
    3. **題目不是勾選框。** 以前是一個預設打勾、按了沒作用的 QCheckBox。
    4. 回填的追問表：幾題有答案、幾題被 URD 用上，兩個都是本地數的。
    """
    print("\n[可以行動的分析頁]")
    from PyQt5.QtWidgets import QApplication, QCheckBox, QPushButton
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from core.schema import Evidence, SRC_KIND_INTERVIEW, SRC_KIND_QA, Source, Suggestion
    from core.transcript import Line, TranscriptDoc
    from ui.tab_analysis import TOP_ISSUES, AnalysisTab

    doc = _mock_project()["p"].doc
    sugs = doc.analysis.suggestions
    check(any(s.impact for s in sugs) and any(s.remedy for s in sugs),
          "engine 收得到 impact / remedy（mock 有給）")
    tab = AnalysisTab()
    jumps = []
    tab.jump_requested.connect(lambda a, b: jumps.append((a, b)))
    tab.set_document(doc)
    rows = [tab.issues_holder.itemAt(i).widget() for i in range(tab.issues_holder.count())]
    check(0 < len(rows) <= TOP_ISSUES, "主要問題最多 %d 則" % TOP_ISSUES, str(len(rows)))
    first = " ".join(_labels(tab.issues_holder))
    check("High" in first.split()[0] if first else False, "最嚴重的排第一", first[:40])
    btn = rows[0].findChildren(QPushButton)[0] if rows else None
    if btn is not None:
        btn.click()
        app.processEvents()
    check(bool(jumps) and jumps[0][0] == sorted(
        sugs, key=lambda s: {"high": 0, "medium": 1, "low": 2}.get(s.severity, 3))[0].target_section,
        "「前往」真的會發出跳轉，而且跳到那一則指的章節", str(jumps[:1]))

    texts = " ".join(_labels(tab.sug_holder))
    s0 = next(s for s in sugs if s.remedy)
    check(s0.remedy in texts and s0.impact in texts, "建議卡片印得出影響與建議補充")
    n_caps = texts.count("建議寫入 URD")
    check(n_caps == sum(1 for s in sugs if s.remedy),
          "沒有 remedy 的卡片不印空的「建議寫入 URD」標題",
          "%d 個標題、%d 則有內容" % (n_caps, sum(1 for s in sugs if s.remedy)))
    # 2026-10-15：追問清單改成參考清單，「已問」勾選框整個拿掉。這一頁不該再有
    # 任何勾選框 —— 一個看起來能勾、勾了卻不影響任何東西的框，比沒有更糟。
    boxes = tab.findChildren(QCheckBox)
    check(not boxes, "**分析頁沒有勾選框**（已問拿掉了，不留一個裝飾用的框）", str(len(boxes)))
    old = Suggestion(**{k: v for k, v in s0.__dict__.items() if k not in ("impact", "remedy")})
    check(old.impact == "" and old.remedy == "", "舊專案檔沒有這兩個鍵也讀得回來")

    # 回填的追問表：兩題有答案，其中一題的答案被 URD 引用。
    qa = TranscriptDoc(filename="追問表.docx", kind="qa", source_id="Q1")
    qa.lines = [Line(ref="Q1-0001", speaker="林PM", text="Q-01 KPI？ → 兩天以內"),
                Line(ref="Q1-0002", speaker="林PM", text="Q-02 誰核准？ → 處長")]
    doc.sources = [Source(id="T1", kind=SRC_KIND_INTERVIEW, title="t.txt"),
                   Source(id="Q1", kind=SRC_KIND_QA, title="追問表.docx")]
    f = next(iter(doc.fields.values()))
    f.evidence.append(Evidence(source_id="Q1", line_ref="Q1-0001", quote="兩天以內", verified=True))
    tab.set_document(doc, docs={"Q1": qa})
    out = " ".join(_labels(tab.outline_holder))
    check("2 題有答案，其中 1 題" in out, "回填的追問表：有答案 2 題、寫進 URD 1 題", out[:80])
    # 負向控制：引文標成查無此句時，就不能算「寫進 URD」。
    f.evidence[-1].verified = False
    tab.set_document(doc, docs={"Q1": qa})
    out = " ".join(_labels(tab.outline_holder))
    check("其中 0 題" in out, "負向控制：對不回原文的引文不算「已寫進 URD」", out[:80])


def test_page_structure():
    """**一進來就知道這頁做什麼、先做什麼**（2026-10-14 UI/UX 專家建議）。

    守五件事，全部不拋錯：
    1. 四節依「總覽 → 修正 → 追問 → 解法」排列，各有說明；沒有落地路徑時
       第 4 節與它的導覽鈕一起藏起來（不是留一顆按了沒地方去的鈕）。
    2. 頁內導覽點了真的會捲到那一節，捲動時亮的是目前那一節。
    3. 總覽第一句是本地推出來的結論，Primary 從最嚴重的那一則開始。
    4. 修正卡片三段標題固定（為什麼／影響／補到 URD）。
    5. 追問清單每一組講得出目的與該問誰（查表）。
    """
    print("\n[AI Analysis 的頁面結構]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from core.schema import Suggestion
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
    check(keys == ["overview", "fixes", "questions", "solution"],
          "四節的順序：總覽 → 修正 → 追問 → 解法", str(keys))
    from PyQt5.QtWidgets import QLabel
    titles = [lb.text() for lb in tab.column.findChildren(QLabel)]
    # 2026-10-15：標題中英並列、不帶序號（序號在左邊的導覽列），沒有頁首大標
    # —— 跟 URD 分頁同一個結構。
    for t in ("審查總覽 Review Overview", "優先修正 Priority Fixes",
              "追問清單 Follow-up Questions"):
        check(t in titles, "頁面上有「%s」" % t)
    check("AI 審查與修正建議" not in titles, "沒有頁首大標（跟 URD 一樣從第一節開始）")
    check(bool(tab.lb_intro.text()), "第一節的 ⓘ 有一段導讀")
    check(tab.sol_wrap.isHidden() and tab._nav["solution"].isHidden(),
          "沒有落地路徑時第 4 節與導覽鈕一起藏")

    sb = tab.scroll.verticalScrollBar()
    check(sb.maximum() > 0, "這一頁長到需要捲動（下面幾條才量得到東西）", str(sb.maximum()))
    tab.scroll_to("questions")
    app.processEvents()
    check(sb.value() > 0 and tab._nav["questions"].isChecked(),
          "按「追問清單」-> 捲到第 3 節，而且那一顆亮著", "value=%d" % sb.value())
    sb.setValue(0)
    app.processEvents()
    check(tab.current_section() == "overview" and tab._nav["overview"].isChecked(),
          "捲回頂端 -> 亮的是「審查總覽」", tab.current_section())
    fixes_top = tab._section_top(dict(tab._sections)["fixes"])
    sb.setValue(min(sb.maximum(), fixes_top + 10))
    app.processEvents()
    check(tab.current_section() == "fixes" and tab._nav["fixes"].isChecked(),
          "捲到第 2 節 -> 亮的跟著換", tab.current_section())

    sugs = doc.analysis.suggestions
    # 狀態橫幅 2026-10-14 依使用者要求拿掉；「要先補幾項 High」改由第 1 步的標題講。
    check("High" in tab.lb_step1.text(), "有 High 問題時，第 1 步就講要先補幾項 High",
          tab.lb_step1.text())
    check(not hasattr(tab, "banner"), "狀態橫幅已拿掉（使用者要求）")
    tab.btn_fix_first.click()
    app.processEvents()
    first = sorted(sugs, key=lambda s: {"high": 0, "medium": 1, "low": 2}.get(s.severity, 3))[0]
    check(jumps and jumps[-1][0] == first.target_section,
          "Primary「從第一個問題開始修正」跳到最嚴重那一則指的地方", str(jumps[-1:]))

    cards = " ".join(_labels(tab.sug_holder))
    check(cards.count("問題說明") == len(sugs),
          "每一張修正卡片都有「問題說明」", "%d / %d" % (cards.count("問題說明"), len(sugs)))
    out = " ".join(_labels(tab.outline_holder))
    check("目的：補齊" in out and "建議詢問對象：" in out,
          "追問清單每一組講得出目的與該問誰", out[:80])

    # 負向控制：量不到節的位置時，按導覽鈕捲不過去 —— 上面那條會叫。
    orig = AnalysisTab._section_top
    AnalysisTab._section_top = lambda self, w: 0
    try:
        sb.setValue(0)
        tab.scroll_to("questions")
        broken = sb.value() == 0
    finally:
        AnalysisTab._section_top = orig
    check(broken, "負向控制：位置量錯時捲動值真的不會動（檢查量得到）")
    tab.close()


def test_workbench():
    """**AI Analysis 是工作台，不是報告**（2026-10-14 第二輪 UI/UX 建議）。

    守六件事，全部不拋錯：
    1. 狀態橫幅：一句結論＋顏色跟著結論走（有 High 就是紅）。
    2. 建議下一步：三步各有一顆會動的按鈕；沒有可能解法時第 3 步不出現。
    3. 長文字先給摘要，真的被截斷才有「展開」，按下去看得到全文。
    4. 追問清單是**參考清單**（2026-10-15 使用者）：沒有勾選框、沒有未問／已問；
       每一題的 Q-ID 與匯出的追問表一模一樣。**「已回答」不是手動的**。
    5. 回填的追問表每一題各自標「已回答／已放入 URD」（本地算的）。
    6. 寬度：整頁 ANALYSIS_MAX，第 2–4 節 CARD_MAX。
    """
    print("\n[AI 審查與修正工作台]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication, QLabel, QPushButton
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from core.schema import Evidence, SRC_KIND_INTERVIEW, SRC_KIND_QA, Source
    from core.transcript import Line, TranscriptDoc
    from ui import theme as T
    from ui.tab_analysis import AnalysisTab, _QuestionRow
    from ui.widgets.common import Expandable

    p = _mock_project()["p"]
    doc = p.doc
    tab = AnalysisTab()
    tab.setAttribute(Qt.WA_DontShowOnScreen, True)
    tab.resize(1440, 900)
    tab.show()
    changed = []
    tab.asked_changed.connect(lambda: changed.append(1))
    tab.set_document(doc, None, p.docs(), asked=p.asked)
    for _ in range(4):
        app.processEvents()

    # 1. 導覽列：**跟 URD 的「章節」是同一個元件**（2026-10-15 使用者要求一致）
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
    check(tab._nav["fixes"].num.text() == "2" and tab._nav["fixes"].sub.text() == "Priority Fixes"
          and tab._nav["fixes"].text.text() == "優先修正",
          "每一列：序號＋中文標題＋英文名")
    check(tab._nav["overview"].isChecked() and not tab._nav["fixes"].isChecked(),
          "目前那一節亮著，其他不亮")
    urd_rail.deleteLater()

    # 2. 建議下一步
    check("High" in tab.lb_step1.text() and tab.btn_fix_first.objectName() == "Primary",
          "第 1 步：補 High 問題，一顆 Primary", tab.lb_step1.text())
    check(tab.btn_next_outline.receivers(tab.btn_next_outline.clicked) > 0,
          "第 2 步：產生追問表的按鈕有接線")
    check(tab.step3.isHidden(), "沒有可能解法時，第 3 步不出現")

    # 3. 摘要＋展開
    exps = [e for e in tab.findChildren(Expandable) if e.isVisibleTo(tab)]
    clamped = [e for e in exps if e.short.clamped]
    check(bool(exps), "長文字走摘要元件（%d 個）" % len(exps))
    check(all(not e.btn.isHidden() for e in clamped)
          and all(e.btn.isHidden() for e in exps if not e.short.clamped),
          "**真的被截斷才有「展開」**，放得下的不給一顆沒作用的按鈕",
          "%d 個被截斷" % len(clamped))
    long = Expandable("很長的一段說明。" * 40, 2)
    long.setAttribute(Qt.WA_DontShowOnScreen, True)
    long.resize(400, 200)
    long.show()
    app.processEvents()
    check(long.short.clamped and not long.btn.isHidden(), "長文字會被截斷並出現「展開」")
    long.btn.click()
    check(long.is_expanded() and "收起" in long.btn.text(), "按「展開」看得到全文")
    long.close()
    short = Expandable("一行就講完。", 2)
    short.setAttribute(Qt.WA_DontShowOnScreen, True)
    short.resize(400, 200)
    short.show()
    app.processEvents()
    check(not short.short.clamped and short.btn.isHidden()
          and short.short.height() < short.short.budget(),
          "**放得下的短文字不留兩行的空白**，也沒有「展開」",
          "高 %d / 預算 %d" % (short.short.height(), short.short.budget()))
    short.close()

    # 4. 參考清單：題號＝追問表的 Q-ID，沒有未問／已問
    from PyQt5.QtWidgets import QCheckBox
    from export.render import qa_sheet_groups
    rows = tab.findChildren(_QuestionRow)
    sheet_ids = [r[0] for _a, rr in qa_sheet_groups(doc) for r in rr]
    check([r.qid for r in rows] == sheet_ids,
          "**畫面上每一題的 Q-ID 與匯出的追問表一模一樣**（順序也一樣）",
          "%s vs %s" % ([r.qid for r in rows][:4], sheet_ids[:4]))
    words = [l.text() for r in rows for l in r.findChildren(QLabel)]
    check(not any(r.findChildren(QCheckBox) for r in rows)
          and "未問" not in words and "已問" not in words,
          "**沒有勾選框、沒有「未問／已問」**（使用者：給一份清單參考就好）")
    check(not any(b.text() in ("標記已回答", "已回答") for b in tab.findChildren(QPushButton)),
          "**沒有手動的「已回答」**（只從回填的表算）")
    chips = tab.chart._chips
    check(len(chips) == len(tab._groups) and all(c.receivers(c.clicked) > 0 for c in chips),
          "最上面一列面向索引，每一顆都接了捲動", str(len(chips)))

    # 5. 回填的追問表：每一題的狀態
    qa = TranscriptDoc(filename="追問表.docx", kind="qa", source_id="Q1")
    qa.lines = [Line(ref="Q1-0001", speaker="林PM", text="Q-01 KPI？ → 兩天以內"),
                Line(ref="Q1-0002", speaker="林PM", text="Q-02 誰核准？ → 處長")]
    doc.sources = [Source(id="T1", kind=SRC_KIND_INTERVIEW, title="t.txt"),
                   Source(id="Q1", kind=SRC_KIND_QA, title="追問表.docx")]
    f = next(iter(doc.fields.values()))
    f.evidence.append(Evidence(source_id="Q1", line_ref="Q1-0001", quote="兩天以內", verified=True))
    tab.set_document(doc, None, {"Q1": qa})
    pills = [l.text() for l in tab.findChildren(QLabel)]
    check(pills.count("已放入 URD") == 1 and pills.count("已回答") == 1,
          "回填的每一題各自標「已放入 URD」或「已回答」（本地算的）",
          "%d / %d" % (pills.count("已放入 URD"), pills.count("已回答")))

    # 6. 寬度
    check(tab.column.maximumWidth() == T.ANALYSIS_MAX
          and dict(tab._sections)["fixes"].maximumWidth() == T.CARD_MAX,
          "整頁 %d、長文字的節 %d" % (T.ANALYSIS_MAX, T.CARD_MAX))

    # 負向控制：畫面自己排一套順序（不走 outline_questions）時，Q-ID 那條會叫。
    import ui.tab_analysis as TA
    orig = TA.outline_questions

    def shuffled(d):
        qs = orig(d)
        return list(reversed(qs))
    TA.outline_questions = shuffled
    try:
        t2 = AnalysisTab()
        t2.set_document(_mock_project()["p"].doc)
        d2 = t2.doc
        ids = [r.qid for r in t2.findChildren(_QuestionRow)]
        caught = ids != [r[0] for _a, rr in qa_sheet_groups(d2) for r in rr]
    finally:
        TA.outline_questions = orig
    check(caught, "負向控制：畫面與追問表順序不同時，Q-ID 那條真的會叫")
    tab.close()


def test_workbench_stage2():
    """**AI Analysis 第二階段**（2026-10-14 UI/UX 建議＋使用者建議）。

    守六件事，全部不拋錯：
    1. 導覽有三種狀態，「已完成」要是真的做完（② 修正：建議指到的欄位都處理過；
       ③ 追問：每一題都勾了）。URD 一改，狀態當場跟著動。
    2. 橫幅不是紅色（沒有任何東西擋住提交）。
    3. 分數底下沒有說明句；評分依據在每一項的 ⓘ 裡，點了開小視窗。
    4. 「加入追問清單」：清單多一題「補問」、可以移除；**匯出的追問表也有它，
       而且不算進 AI 建議**。
    6. 導入 AI 可能性有高中低。
    """
    print("\n[AI Analysis 第二階段]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from core.schema import ST_CONFIRMED
    from export import render
    from ui import theme as T
    from ui.tab_analysis import AnalysisTab, _QuestionRow

    p = _mock_project()["p"]
    doc = p.doc
    tab = AnalysisTab()
    tab.setAttribute(Qt.WA_DontShowOnScreen, True)
    tab.resize(1440, 900)
    tab.show()
    changed = []
    tab.asked_changed.connect(lambda: changed.append(1))
    tab.set_document(doc, None, p.docs(), asked=p.asked)
    for _ in range(4):
        app.processEvents()

    # 1. 導覽狀態
    check(tab.nav_state("fixes") == "todo", "② 修正一開始是待處理")
    for s in tab._ranked:
        if s.target_field in doc.fields:
            doc.fields[s.target_field].status = ST_CONFIRMED
    for r in doc.requirements:
        r.status = ST_CONFIRMED
    for f in doc.fields.values():
        f.status = ST_CONFIRMED
    tab.refresh_progress()
    check(tab.nav_state("fixes") in ("done", "current"),
          "**建議指到的欄位都處理過 -> ② 已完成**（URD 一改就重算）", tab.nav_state("fixes"))
    chips = [c for _s, c in tab._sug_chips]
    check(chips and all(not c.isHidden() for c in chips), "每張修正卡片都標出「已處理」")
    for f in doc.fields.values():
        f.status = "ai_draft"
    for r in doc.requirements:
        r.status = "ai_draft"
    tab.refresh_progress()
    check(tab.nav_state("fixes") == "todo" and all(c.isHidden() for c in chips),
          "退回之後又變回待處理")

    # 2. 第 1 步只剩「已處理 x / y」，沒有嚴重度統計（使用者：三層講同一件事）
    sev_txt = [tab.sev_row.itemAt(i).widget().text() for i in range(tab.sev_row.count())
               if tab.sev_row.itemAt(i).widget() is not None]
    check(not any(t.startswith(("High ", "Medium ", "Low ")) for t in sev_txt),
          "第 1 步沒有 High 2 · Medium 2 的統計", str(sev_txt))

    # 3. 分數
    texts = [l.text() for l in tab.score_card.findChildren(QLabel) if l.isVisibleTo(tab)]
    from core.schema import QUALITY_SUBSCORES
    descs = [d for _k, _t, d in QUALITY_SUBSCORES]
    check(not [d for d in descs if d in texts], "分數底下沒有說明句（在評分依據裡）")
    check(not hasattr(tab, "btn_basis"), "沒有「查看評分依據」（ⓘ 已經是入口，不要兩個）")
    for b in tab.bars.values():
        b._toggle_help()
        app.processEvents()
        ok = b.help_visible()
        b.lb._info_popup.close()
        check(ok, "%s 的 ⓘ 點了開小視窗" % b.lb.text())

    # 4. 加入追問清單
    s0 = tab._ranked[0]
    n0 = len(tab.findChildren(_QuestionRow))
    total0, _g0, ai0, user0 = render.qa_sheet_counts(doc)
    tab._add_btns[s0.title].click()
    rows = tab.findChildren(_QuestionRow)
    check(len(rows) == n0 + 1 and any(r.question == s0.title for r in rows) and changed,
          "**加入追問清單 -> 多一題，專案標成有變更**")
    total1, _g1, ai1, user1 = render.qa_sheet_counts(doc)
    check(total1 == total0 + 1 and ai1 == ai0 and user1 == user0 + 1,
          "**匯出的追問表也有這一題，而且算「補問」不算 AI 建議**",
          "%s -> %s" % ((total0, ai0, user0), (total1, ai1, user1)))
    groups = render.qa_sheet_groups(doc)
    check(any(s0.title in r[1] for _a, rr in groups for r in rr), "追問表的題目裡找得到它")
    check("移除" in tab._add_btns[s0.title].text(), "卡片上的按鈕改成「從追問清單移除」")
    tab._add_btns[s0.title].click()
    check(len(tab.findChildren(_QuestionRow)) == n0
          and render.qa_sheet_counts(doc)[3] == user0, "再按一次就拿掉")

    # 5. 面向索引的總數跟著清單走
    check(("共 %d 題" % len(tab.findChildren(_QuestionRow))) == tab.chart.lb_total.text(),
          "面向索引寫出總題數", tab.chart.lb_total.text())

    # 6. 導入 AI 可能性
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

    # 負向控制：把「已處理」判斷改成永遠 True，第 1 條的「一開始是待處理」會叫。
    orig = AnalysisTab._handled
    AnalysisTab._handled = lambda self, s: True
    try:
        t2 = AnalysisTab()
        t2.set_document(_mock_project()["p"].doc)
        broken = t2.nav_state("fixes") != "todo"
    finally:
        AnalysisTab._handled = orig
    check(broken, "負向控制：處理判斷壞掉時狀態真的會變（檢查量得到）")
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
    test_appendix_source_honesty()
    test_appendix_guidance()
    test_extracted_needs_evidence()
    test_detail_needs_main_flow()
    test_actionable()
    test_page_structure()
    test_workbench()
    test_workbench_stage2()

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
