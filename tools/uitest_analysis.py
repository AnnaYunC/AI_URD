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
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FAILED = []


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
    from export.render import outline_gaps, to_outline_markdown
    from ui.tab_analysis import AnalysisTab

    tab = AnalysisTab()
    tab.set_document(doc)
    texts = " ".join(_labels(tab.outline_holder))
    gaps = outline_gaps(doc)
    md = to_outline_markdown(doc)

    check(bool(gaps), "這份測試文件確實有缺口可以驗",
          "沒有缺口的話這個測試等於沒跑")
    missed = [g["field"] for g in gaps if g["field"] not in texts]
    check(not missed, "本地算出的每一項缺口都出現在畫面上",
          "畫面少了 %r —— 螢幕與匯出不一致" % missed[:3])
    check(all(g["field"] in md for g in gaps),
          "同樣每一項也都出現在匯出的大綱裡")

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
    test_progress()
    test_digest()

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
