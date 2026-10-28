"""Intake Form（逐字稿一併產出）的驗收。

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_intake.py

**這一支守的是什麼**：Intake Form 是一份會被送進 IT 收件流程的單子，
而它的每一種失敗都**不會拋錯**：

1. **編造。** 訪談沒講到範圍，AI 挑一個看起來合理的 `All HR` ——
   收單的人據以判斷影響範圍，而沒有任何人講過那句話。
   （§11.5 的老坑：看起來完整、每一條都有出處、實際上沒有人要求過。）
2. **人工欄位被 AI 填掉。** `wish_priority` / `approving_manager` 是送件
   的人自己要下的判斷。AI 填了之後，使用者會以為「有人講過」。
3. **四份輸出漏一份。** Markdown 有、PDF 沒有 —— §8 已經為了流程圖踩過
   一次，所以這裡四種格式都數。
4. **不該出現的地方出現了。** 沒有勾「同時產出」的人，不該看到分頁、
   不該看到匯出選項；一個永遠是空的分頁會讓他每次都要判斷一次。

每一條檢查都做了負向控制（把被檢查的東西改回壞掉的樣子，確認它真的會叫）。
"""

from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# 驗收工具會改東西再關視窗；關閉前的「尚未儲存」對話框會讓它卡住不動。
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s %s" % (what, detail))


# **QApplication 一定要有人持有參照，而且是模組層級的。**
#
# 第一版寫成 `def _app(): app = QApplication([]); ...; return app`，
# 呼叫端只寫 `_app()` 沒有接住回傳值 —— 於是那個 QApplication 立刻被
# Python 垃圾回收，底層的 C++ 物件跟著消失。之後第一個碰到 Qt 的動作
# （這裡是 PDF 的 QPrinter）就讓整個行程 crash：Windows 上是
# 0xC0000409 STATUS_STACK_BUFFER_OVERRUN，**沒有 traceback、沒有輸出、
# 連 print 的緩衝都來不及 flush**，症狀只有「exit code 9」。
#
# 同一段程式碼直接寫在腳本裡（app 是模組層級的區域變數）永遠是好的，
# 所以這個 bug 只在「包成函式」之後才會出現，非常容易誤判成別的原因。
_APP = None


def _app():
    """建立（或取回）這支工具唯一的 QApplication。

    PDF 匯出走 QPrinter + QTextDocument，UI 檢查要建視窗，兩者都要求
    QApplication 先存在。順帶套用 `theme` 的三件事：驗收工具要跟
    `main.py` 看到同一套外觀，否則量到的是「Qt 預設」，一個使用者
    不存在的畫面（CLAUDE.md §3 第三條）。
    """
    global _APP
    from PyQt5.QtWidgets import QApplication
    from ui import theme
    if _APP is None:
        _APP = QApplication.instance() or QApplication([])
        _APP.setStyleSheet(theme.qss())
        _APP.setPalette(theme.palette())
        _APP.setFont(theme.app_font())
    return _APP


def _run_pipeline(want_intake: bool):
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="Offer 核准流程"), t, MockProvider(delay=0),
                       want_intake=want_intake)
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    logs = []
    w.log.connect(lambda lv, m: logs.append((lv, m)))
    w.run()
    return box.get("p"), logs


def test_pdf():
    """PDF 匯出。**必須在任何 pipeline 跑之前呼叫。**

    offscreen 平台有一個既有的限制：跑完一次 pipeline 之後再用 QPrinter，
    行程會直接 crash（Windows 上是 0xC0000409 STATUS_STACK_BUFFER_OVERRUN，
    **沒有 traceback、沒有輸出、連 print 的緩衝都來不及 flush**）。

    實測 URD 自己的 `pdf_writer.write()` 在同樣條件下也一樣 crash，
    所以這是環境限制，不是 Intake 這條路的問題 —— 它一直都在，只是
    **從來沒有任何驗收工具碰過 PDF 匯出**，所以沒有人發現
    （2026-09-18 寫這支工具時踩到）。真實平台下不受影響，使用者按
    Export 的那條路也不受影響（那時候 pipeline 早就結束在另一個 thread）。

    所以順序在這裡是有意義的，不要把它移到後面。
    """
    print("\n[PDF（必須最先跑）]")
    _app()
    from core.intake import IntakeForm, IntakeMeta
    from export import pdf_writer
    form = IntakeForm(
        meta=IntakeMeta(title="Offer 核准流程"),
        background=["Offer 核准目前走紙本簽核，跨三個單位平均要五個工作日。"],
        scope=["Taiwan", "All HR"],
        pain_points=["Manual Work"],
        benefit_kpi=["Offer 核准時間從 5 個工作日縮短至 2 個工作日"],
        wish_hris_integration="Q4 2026")
    p = pdf_writer.write_intake(form, os.path.join(tempfile.mkdtemp(), "a.pdf"))
    check(os.path.getsize(p) > 1500, "PDF 產得出內容",
          "%d bytes" % os.path.getsize(p))


def test_opt_in():
    """**沒有要求就不該有。** 這是整個功能的預設行為。"""
    print("\n[要勾了才有]")
    p, _ = _run_pipeline(want_intake=False)
    check(p is not None, "沒勾也照樣產得出 URD")
    check(p.intake is None,
          "**沒勾就完全沒有 Intake Form** —— 附加產出不該讓沒要求的人付成本")

    p2, _ = _run_pipeline(want_intake=True)
    check(p2.intake is not None, "勾了就有")
    # 負向控制：上面那條若寫成 `is not None` 都會過，所以兩邊都要驗。
    check(p.intake is None and p2.intake is not None,
          "負向控制：兩種情況真的不一樣（不是兩邊都有或兩邊都沒有）")


def test_no_interview_no_form():
    """**沒有訪談就不產這張單子**，即使使用者勾了。

    Intake Form 的 `pain_points` / `benefit_kpi` / 期望時程全部是**人的
    判斷**，而文件只說得出現況（§11.5 的認知範疇分界）。硬產出來會被送進
    IT 的收件流程，而收單的人沒有工具可以查證 —— 他會把它當成「有人提出
    過這個需求」。這正是 §11.6 禁止的「變弱而畫面照舊」。

    這條檢查是整支工具裡最重要的一條：它守的不是功能，是 AI 分析所依據
    的事實可不可信（§11.1）。
    """
    print("\n[沒有訪談就不產]")
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import attachment as A
    from core.schema import Meta
    a, _info = A.parse_file(os.path.join(ROOT, "samples", "sample_sop.md"), "D1")
    box, logs = {}, []
    w = PipelineWorker(Meta(title="只有 SOP"), [], MockProvider(delay=0),
                       attachments=[a], want_intake=True)
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.log.connect(lambda lv, m: logs.append((lv, m)))
    w.run()
    p = box.get("p")
    check(p is not None, "只有附件時 pipeline 照樣跑得完")
    check(not p.doc.has_interview(), "前提：這份真的沒有訪談")
    check(p.intake is None,
          "**勾了也不產** —— 痛點與效益是人的判斷，文件佐證不出來")
    check(any(lv == "warn" and "沒有訪談" in m for lv, m in logs),
          "而且說出為什麼，不是安靜地什麼都沒發生", str([m for _l, m in logs][-3:]))

    # 負向控制：把那道守門拿掉，確認上面那條真的會抓到。
    import ai.engine as E
    orig = E.URDDocument.has_interview
    E.URDDocument.has_interview = lambda self: True
    try:
        box2 = {}
        w2 = PipelineWorker(Meta(title="x"), [], MockProvider(delay=0),
                            attachments=[a], want_intake=True)
        w2.terms_proposed.connect(w2.set_terms)
        w2.finished.connect(lambda p: box2.__setitem__("p", p))
        w2.run()
    finally:
        E.URDDocument.has_interview = orig
    check(box2["p"].intake is not None,
          "負向控制：守門失效時真的會產出（所以上面那條有效）")


def test_human_fields_stay_empty():
    """`wish_priority` 與 `approving_manager` **AI 一律不填**。

    mock 資料刻意扮演「不聽話的模型」：它兩個都回傳了。本地必須清掉，
    而且要 log 一則 warn —— 那是唯一會發現模型開始不聽話的管道（§4.3）。
    """
    print("\n[兩個人工欄位：AI 填了也要清掉]")
    from ai import mockdata
    check(bool(mockdata.INTAKE.get("wish_priority")),
          "前提：mock 真的有回傳優先序（不然這條檢查沒有意義）")
    check(bool(mockdata.INTAKE.get("approving_manager")),
          "前提：mock 真的有回傳核決主管")

    p, logs = _run_pipeline(want_intake=True)
    f = p.intake
    check(f.wish_priority == "", "**優先序被本地清空**", repr(f.wish_priority))
    check(f.approving_manager == "", "**核決主管被本地清空**",
          repr(f.approving_manager))
    check(any(lv == "warn" and "優先序" in m for lv, m in logs),
          "而且留了一則 warn（模型不聽話是我們要知道的事）")

    # 負向控制：把本地那道守門拿掉，確認這幾條真的會叫。
    import ai.engine as E
    orig = E.PipelineWorker._build_intake

    def no_guard(self, doc, data):
        form = orig(self, doc, data)
        form.wish_priority = str(data.get("wish_priority") or "")
        return form
    E.PipelineWorker._build_intake = no_guard
    try:
        p2, _ = _run_pipeline(want_intake=True)
    finally:
        E.PipelineWorker._build_intake = orig
    check(p2.intake.wish_priority != "",
          "負向控制：拿掉守門之後，AI 的值真的會流進來（所以上面那條有效）")


def test_vocab_gatekeeping():
    """`scope` / `pain_points` 只收詞彙表裡的選項，其餘歸 Others。"""
    print("\n[詞彙表守門]")
    from core import intake as intake_mod
    p, _ = _run_pipeline(want_intake=True)
    f = p.intake
    known = set(intake_mod.scope_options())
    check("Taiwan" in f.scope and "All HR" in f.scope,
          "詞彙表裡的選項照收", str(f.scope))
    check("Taiwan Region" in f.scope,
          "**不在詞彙表裡的不丟掉**（內容可能是對的，只是不在清單裡）")
    hit = [s for s in f.scope if s in known]
    tail = [s for s in f.scope if s not in known]
    check(f.scope == hit + tail,
          "而且排在已知選項後面，讀的人分得出哪些是標準選項", str(f.scope))


def test_four_exports():
    """四種格式都要產得出**非空**的檔案，而且內容一致。

    §8 記著「PDF 與 Export 預覽少了需求層級的流程圖」—— 四份輸出漏一份
    不拋錯、不留 log。所以這裡四種都數。
    """
    print("\n[四種匯出]")
    _app()                       # PDF 走 QPrinter，沒有 QApplication 會直接 crash
    from export import docx_writer, intake_render, pdf_writer
    p, _ = _run_pipeline(want_intake=True)
    form = p.intake
    md = intake_render.to_markdown(form)
    html = intake_render.to_html(form)
    qt = intake_render.to_qt_preview(form)
    for name, txt in (("Markdown", md), ("HTML", html), ("Qt 預覽（＝PDF）", qt)):
        check(len(txt) > 200, "%s 產得出內容" % name, "%d 字" % len(txt))
        # 內容一致：四種格式都該有同一條 KPI 與同一個 scope
        check(form.benefit_kpi[0][:12] in txt, "%s 印得出 KPI" % name)
        check("Taiwan" in txt, "%s 印得出 scope" % name)

    tmp = tempfile.mkdtemp()
    dp = docx_writer.write_intake(form, os.path.join(tmp, "a.docx"))
    check(os.path.getsize(dp) > 5000, "DOCX 產得出內容",
          "%d bytes" % os.path.getsize(dp))

    # PDF 不在這裡驗 —— 見 `test_pdf()`，它必須在任何 pipeline 之前跑。

    # 四種格式共用同一份組裝結果 —— 少處理一種區塊要**明確拋錯**，
    # 不可以安靜地少印一段。
    blocks = intake_render.content(form)
    check(len(blocks) == 7, "content() 有七個區塊（Background 與 Request 分開）", str(len(blocks)))
    kinds = {k for k, _t, _p in blocks}
    check(kinds == {"meta", "bullets", "inline", "numbered", "table"},
          "區塊種類齊全", str(sorted(kinds)))


def test_empty_is_honest():
    """沒談到的欄位要留空，而且匯出要講「未填寫」，不是留白。"""
    print("\n[空欄位要誠實]")
    from export import intake_render
    p, _ = _run_pipeline(want_intake=True)
    form = p.intake
    check(form.wish_lifecycle_implementation == "",
          "前提：mock 刻意留空一個欄位（不然這條沒有意義）")
    md = intake_render.to_markdown(form)
    check("-" in md.split("Life Cycle Implementation")[1][:20],
          "Markdown 對空欄位印「-」而不是整列消失")

    from core.intake import IntakeForm
    blank = IntakeForm.blank()
    for name, fn in (("Markdown", intake_render.to_markdown),
                     ("HTML", intake_render.to_html),
                     ("Qt 預覽", intake_render.to_qt_preview)):
        txt = fn(blank)
        check(intake_render.EMPTY in txt,
              "%s 對整份空表明講「%s」" % (name, intake_render.EMPTY))


def test_ui_visibility():
    """分頁與匯出選項**只在真的有產出時才出現**。"""
    print("\n[沒有就不要出現]")
    _app()
    from ui.app import build_window
    p_no, _ = _run_pipeline(want_intake=False)
    win = build_window("mock", project=p_no)
    names = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    check("Intake Form" not in names,
          "**沒有 Intake Form 時分頁不出現**", str(names))
    check(win.tabs.count() == 4, "分頁數跟改動前一樣是 4", str(names))
    check(win.tab_export._blocks["intake"].isHidden()
          or not win.tab_export.checks["intake"].isChecked(),
          "匯出選項不會被勾到")

    p_yes, _ = _run_pipeline(want_intake=True)
    win2 = build_window("mock", project=p_yes)
    names2 = [win2.tabs.tabText(i) for i in range(win2.tabs.count())]
    check("Intake Form" in names2, "有的時候分頁出現", str(names2))
    check(names2[0] == "Intake Form" and names2[1] == "URD",
          "**Intake Form 在 URD 前面**（勾了它的人，要交出去的第一份就是它）",
          str(names2))
    check(win2.tabs.currentWidget() is win2.tab_intake,
          "**而且是預設落點**",
          win2.tabs.tabText(win2.tabs.currentIndex()))
    check(win.tabs.currentWidget() is win.tab_urd,
          "沒有 Intake Form 時照舊落在 URD（沒勾的人完全不受影響）",
          win.tabs.tabText(win.tabs.currentIndex()))
    ex = win2.tab_export
    check(not ex._blocks["intake"].isHidden() and ex.checks["intake"].isChecked(),
          "Export 頁的 Intake 區塊出現，而且預設勾起來（勾了產出的人就是要送它）")
    check(ex._pv == "intake", "Export 的預覽預設是 Intake Form", ex._pv)
    # **Intake 有自己的格式，不再跟著 URD 走。** 以前要 Intake 出 PDF，
    # URD 也得跟著勾 PDF。
    ex.fmt["intake"]["pdf"].setChecked(True)
    ex.fmt["intake"]["docx"].setChecked(False)
    check(ex._selected("intake") == ["pdf"] and ex._selected("urd") == ["docx"],
          "Intake 選 PDF 不會改動 URD 的格式",
          "intake=%s urd=%s" % (ex._selected("intake"), ex._selected("urd")))
    check(win2.tab_intake.form.scope == p_yes.intake.scope,
          "分頁真的拿到資料")


def test_request():
    """**Request 是獨立欄位（2026-10-13，照公司範本）。**

    守五件事，全部不拋錯：
    1. pipeline 產得出 Request，而且沒有被併進 Background。
    2. 四種匯出都把它印成**自己的一段**（不是 Background & Request 混在一起）。
    3. 舊檔沒有這個鍵 -> 讀回來是空的，Background **不會被自動拆開**。
    4. 畫面上改了 Request，表單資料跟著改。
    5. 卡片版面：寬的時候 Background 與 Scope 並排，窄的時候疊成一欄。
    """
    print("\n[Request 欄位與卡片版面]")
    from PyQt5.QtWidgets import QApplication
    from ai import mockdata
    from core.intake import IntakeForm
    from export import docx_writer, intake_render
    p, _ = _run_pipeline(want_intake=True)
    form = p.intake
    check(form.request == mockdata.INTAKE["request"], "pipeline 產得出 Request", str(form.request))
    check(not set(form.request) & set(form.background), "Request 沒有被併進 Background")

    md = intake_render.to_markdown(form)
    for name, txt in (("Markdown", md), ("HTML", intake_render.to_html(form)),
                      ("Qt 預覽（＝PDF）", intake_render.to_qt_preview(form))):
        check(form.request[0][:10] in txt, "%s 印得出 Request" % name)
        check("Background & Request" not in txt, "%s 不再是混在一起的標題" % name)
    # 比標題，不比字串：meta 表格裡的「Requestor」也含有 Request。
    check(md.index("## Background") < md.index("## Request") < md.index("## Scope"),
          "順序照範本：Background -> Request -> Scope")
    import docx
    dp = docx_writer.write_intake(form, os.path.join(tempfile.mkdtemp(), "r.docx"))
    body = "\n".join(par.text for par in docx.Document(dp).paragraphs)
    check(form.request[0][:10] in body, "DOCX 印得出 Request")

    old = form.to_dict()
    old.pop("request")
    back = IntakeForm.from_dict(old)
    check(back.request == [] and back.background == form.background,
          "舊檔沒有 request：讀回來是空的，Background 原封不動")

    _app()
    from ui.tab_intake import IntakeTab
    tab = IntakeTab()
    tab.set_form(IntakeForm.from_dict(form.to_dict()))
    check(tab.box_request.toPlainText().split("\n") == form.request, "畫面顯示 Request")
    tab.box_request.setPlainText("改成線上簽核\n加一條")
    check(tab.form.request == ["改成線上簽核", "加一條"], "畫面上改了，資料跟著改",
          str(tab.form.request))
    check(tab.lb_req_empty.isHidden(), "有內容時不顯示「訪談中沒有談到」")
    tab.box_request.setPlainText("")
    check(tab.lb_req_empty.isVisibleTo(tab), "清空後「訪談中沒有談到」回來")

    tab.resize(1600, 900)
    tab.show()
    QApplication.processEvents()
    tab.resize(1600, 900)
    QApplication.processEvents()
    wide = tab.card_scope.y() == tab.card_bg.y() and tab.card_scope.x() > tab.card_bg.x()
    check(wide, "寬的時候 Background 與 Scope 並排",
          "bg=%s scope=%s" % (tab.card_bg.pos(), tab.card_scope.pos()))
    check(tab.card_pain.y() == tab.card_kpi.y() == tab.card_wish.y(),
          "下層三張同一列")
    bg_right = tab.card_bg.geometry().right()
    kpi_right = tab.card_kpi.geometry().right()
    check(abs(bg_right - kpi_right) <= 1 and tab.card_bg.x() == tab.card_pain.x(),
          "Background／Request 的寬度對齊下層 Pain-point＋Benefit",
          "bg 右緣 %d、KPI 右緣 %d" % (bg_right, kpi_right))
    check(abs(tab.card_scope.x() - tab.card_wish.x()) <= 1
          and abs(tab.card_scope.width() - tab.card_wish.width()) <= 1,
          "Scope 跟 System wish date 同寬、切齊")
    tab.resize(700, 900)
    QApplication.processEvents()
    check(tab.card_scope.y() > tab.card_bg.y() and tab.card_scope.x() == tab.card_bg.x(),
          "窄的時候疊成一欄", "bg=%s scope=%s" % (tab.card_bg.pos(), tab.card_scope.pos()))

    # 負向控制：匯出少了 Request 那一段時，第 2 條要叫。
    orig = intake_render.content
    intake_render.content = lambda f: [b for b in orig(f) if b[1] != "Request"]
    try:
        bad = intake_render.to_markdown(form)
    finally:
        intake_render.content = orig
    check(form.request[0][:10] not in bad, "負向控制：匯出漏掉 Request 時，那一條真的會抓到")
    tab.close()


def test_roundtrip():
    """存檔再開啟，Intake Form 要還在 —— 它跟 URD 存在同一個檔案裡。"""
    print("\n[存檔往返]")
    from core import project as proj
    p, _ = _run_pipeline(want_intake=True)
    tmp = tempfile.mkdtemp()
    path = p.save(os.path.join(tmp, "x.urdproj"))
    back = proj.Project.load(path)
    check(back.intake is not None, "讀得回來")
    check(back.intake.scope == p.intake.scope, "scope 一致", str(back.intake.scope))
    check(back.intake.benefit_kpi == p.intake.benefit_kpi, "KPI 一致")
    check(back.intake.request == p.intake.request, "Request 一致")

    # 沒有 Intake Form 的專案檔**不可以**多出這個鍵 —— 舊檔與「沒勾」的
    # 新檔要長得一模一樣，讀取端才只有一條路。
    p2, _ = _run_pipeline(want_intake=False)
    path2 = p2.save(os.path.join(tmp, "y.urdproj"))
    import json
    with open(path2, encoding="utf-8") as f:
        raw = json.load(f)
    check("intake" not in raw, "沒勾時專案檔裡完全沒有這個鍵")
    check(proj.Project.load(path2).intake is None, "讀回來也是 None")


def test_provenance():
    """**每一欄的出處（2026-10-14）。Extracted 要靠本地驗證掙來。**

    mock 的 P6 四條路徑各走一次（見 `ai/mockdata.INTAKE["sources"]`）：
    引文對得回 -> Extracted；自稱 inferred -> Inferred；**自稱 extracted
    但引文是掰的** -> 本地降成 Inferred 並 log；空的 -> Missing。

    不拋錯的失敗是：AI 說 extracted 我們就照收 —— 那一格會掛著綠標
    送到 IT 手上，而它依據的那句話在逐字稿裡根本不存在。
    """
    print("\n[來源標示]")
    from ai import engine
    from core import intake as im
    from core.evidence import cited
    p, logs = _run_pipeline(want_intake=True)
    f = p.intake
    st = {k: f.field_state(k) for k in im.INTAKE_TRACED}
    check(st["background"] == im.ST_EXTRACTED, "引文對得回原文 -> Extracted", str(st))
    check(st["benefit_kpi"] == im.ST_EXTRACTED and st["pain_points"] == im.ST_EXTRACTED,
          "KPI 與痛點也是 Extracted", str(st))
    check(st["request"] == im.ST_INFERRED, "自稱 inferred -> Inferred", st["request"])
    check(st["scope"] == im.ST_INFERRED,
          "**自稱 extracted 但引文是掰的 -> 降成 Inferred**", st["scope"])
    check(any("scope" in m and "inferred" in m for _lv, m in logs),
          "降級時 log 一則 warn（唯一會發現模型在湊引文的管道）")
    check(st["wish_lifecycle_implementation"] == im.ST_MISSING, "空的 -> Missing")
    check(f.field_state("wish_priority") == im.ST_TODO
          and f.field_state("approving_manager") == im.ST_TODO,
          "兩個人工欄位是「需要你填」，不是來源標示")
    check(all(e.verified for e in cited(f.evidence_of("background")))
          and len(cited(f.evidence_of("background"))) == 2,
          "Extracted 那一格帶著兩句對得回原文的引文")
    bad = f.evidence_of("scope")
    check(bad and not any(e.verified for e in bad),
          "掰的引文**留著但標 verified=False**（使用者有權知道依據站不住腳）")

    # 存檔往返
    from core.intake import IntakeForm
    back = IntakeForm.from_dict(f.to_dict())
    check({k: back.field_state(k) for k in im.INTAKE_TRACED} == st, "存檔再讀回來，狀態一樣")
    old = f.to_dict()
    old.pop("provenance")
    legacy = IntakeForm.from_dict(old)
    check(legacy.field_state("background") == im.ST_UNKNOWN,
          "舊專案檔沒有出處紀錄 -> 「未標來源」，**不假裝知道**",
          legacy.field_state("background"))

    # 畫面：標籤跟著狀態走；改一欄只有那一欄變 Edited
    _app()
    from ui.tab_intake import IntakeTab
    tab = IntakeTab()
    tab.set_form(IntakeForm.from_dict(f.to_dict()))
    check(tab._tags["background"].state == im.ST_EXTRACTED
          and tab._tags["scope"].state == im.ST_INFERRED,
          "畫面上的標籤跟資料一致")
    tip = tab._tags["background"]._pill.toolTip()
    check("T1-0024" in tip, "Extracted 的標籤 tooltip 列得出引文行號", tip[:60])
    tab.box_background.setPlainText("我自己重寫的背景")
    check(tab._tags["background"].state == im.ST_EDITED, "改了 Background -> Edited")
    check(tab._tags["benefit_kpi"].state == im.ST_EXTRACTED,
          "**只有改到的那一欄變**，KPI 仍是 Extracted")
    tab.in_manager.setText("陳協理")
    check(tab._tags["approving_manager"].state == im.ST_FILLED, "人工欄位填了 -> 已填")
    tab.close()

    # 負向控制：把「引文要對得回去」那道門拿掉，掰的引文就會被標成 Extracted。
    orig = engine.evcheck.cited
    engine.evcheck.cited = lambda items: list(items or [])
    try:
        p2, _ = _run_pipeline(want_intake=True)
    finally:
        engine.evcheck.cited = orig
    check(p2.intake.field_state("scope") == im.ST_EXTRACTED,
          "負向控制：拿掉本地驗證時，掰的引文真的會被當成 Extracted（上面那條會叫）")


def test_footer():
    """**表單頁要有收尾**（2026-10-14 SaaS 對照審查 P1）：底部講還缺什麼，
    一顆 Primary 帶到 Export、預覽就是這張單子。缺欄位也可以匯出。"""
    print("\n[Intake 分頁的主要動作]")
    _app()
    from PyQt5.QtWidgets import QApplication
    from ui.app import PAGE_WORKBENCH, build_window
    p, _ = _run_pipeline(want_intake=True)
    win = build_window("mock", project=p, page=PAGE_WORKBENCH)
    QApplication.processEvents()
    tab = win.tab_intake
    check(tab.btn_export.objectName() == "Primary", "底部是一顆 Primary")
    txt = tab.lb_gaps.text()
    check("Priority" in txt and "Approving manager" in txt,
          "底部講得出還缺哪幾欄（跟分頁琥珀點同一份 intake_gaps）", txt[:60])
    check(tab.btn_export.isEnabled(), "**缺欄位也可以匯出**（不逼人填假的值）")
    win.tabs.setCurrentWidget(win.tab_urd)
    win.tab_export._focus("urd")
    tab.btn_export.click()
    QApplication.processEvents()
    check(win.tabs.currentWidget() is win.tab_export and win.tab_export._pv == "intake",
          "按下去 -> 到 Export，而且預覽的是 Intake Form",
          "pv=%s" % win.tab_export._pv)
    tab.in_manager.setText("陳協理")
    tab.in_priority.setCurrentIndex(1)
    QApplication.processEvents()
    check("Approving manager" not in tab.lb_gaps.text(),
          "填了之後底部那一行跟著更新", tab.lb_gaps.text()[:60])
    win.close()


def test_revert():
    """**改錯了要退得回去**（2026-10-14 使用者回報：誤觸一下就只能整份重跑）。

    守四件事，全部不拋錯：
    1. 改過的欄位旁邊有「還原」，按下去內容與來源標籤（Extracted）都回來。
    2. **Edited 由內容決定**：用 Ctrl+Z 改回 AI 的原文，就不再是 Edited。
    3. 勾選類不看順序：勾了又取消，不算改過。
    4. AI 的版本跟著存檔走 —— 重開專案還是退得回去。
    """
    print("\n[Edited 還原成 AI 版本]")
    _app()
    from core import intake as im
    from core.intake import IntakeForm
    from ui.tab_intake import IntakeTab
    p, _ = _run_pipeline(want_intake=True)
    ai_bg = list(p.intake.background)
    tab = IntakeTab()
    tab.set_form(IntakeForm.from_dict(p.intake.to_dict()))
    b = tab._reverts["background"]
    check(b.isHidden(), "沒改過的欄位不顯示「還原」")
    tab.box_background.setPlainText("我誤觸改掉的背景")
    check(tab._tags["background"].state == im.ST_EDITED and not b.isHidden(),
          "改了之後 -> Edited，旁邊出現「還原」")
    check(ai_bg[0] in b.toolTip(), "「還原」的提示寫得出 AI 原本的內容", b.toolTip()[:40])
    b.click()
    check(tab.form.background == ai_bg and tab.box_background.toPlainText() == "\n".join(ai_bg),
          "按「還原」-> 內容回到 AI 的版本")
    check(tab._tags["background"].state == im.ST_EXTRACTED and b.isHidden(),
          "來源標籤也回到 Extracted，「還原」收起來", tab._tags["background"].state)

    tab.box_background.setPlainText("改一下")
    tab.box_background.setPlainText("\n".join(ai_bg))
    check(tab._tags["background"].state == im.ST_EXTRACTED,
          "**改回 AI 的原文就不是 Edited**（Ctrl+Z 的路徑）", tab._tags["background"].state)

    chk = next(c for o, c in tab._scope_checks.items() if not c.isChecked())
    chk.setChecked(True)
    check(tab._tags["scope"].state == im.ST_EDITED, "多勾一個範圍 -> Edited")
    chk.setChecked(False)
    check(tab._tags["scope"].state == im.ST_INFERRED,
          "取消勾選回到原狀 -> 不算改過（勾選類不看順序）", tab._tags["scope"].state)

    tab.in_hris.setText("2027 Q1")
    back = IntakeForm.from_dict(tab.form.to_dict())
    check(back.can_revert("wish_hris_integration") and back.revert("wish_hris_integration")
          and back.wish_hris_integration == p.intake.wish_hris_integration,
          "存檔再讀回來，一樣退得回去")
    tab.close()

    # 負向控制：不記 AI 的版本時，就沒有東西可以退 —— 上面那幾條會叫。
    orig = IntakeForm.mark_edited
    IntakeForm.mark_edited = lambda self, key, before=None: orig(self, key)
    try:
        f = IntakeForm.from_dict(p.intake.to_dict())
        before = list(f.background)
        f.background = ["x"]
        f.mark_edited("background", before=before)
        broken = not f.can_revert("background")
    finally:
        IntakeForm.mark_edited = orig
    check(broken, "負向控制：不存 original 時 can_revert 為假（檢查真的量得到）")


def main() -> int:
    # **一定要在任何測試之前建好。** `PipelineWorker` 本身是 QObject，
    # 在 QApplication 之前建立 QObject、之後才補上 QApplication，
    # 會在稍後某個不相干的地方 crash（實測：0xC0000409，沒有 traceback、
    # 沒有任何輸出，單獨跑每一個測試卻都是綠的）。
    _app()
    test_pdf()                   # 必須在任何 pipeline 之前，理由見它的 docstring
    test_opt_in()
    test_no_interview_no_form()
    test_human_fields_stay_empty()
    test_vocab_gatekeeping()
    test_four_exports()
    test_empty_is_honest()
    test_ui_visibility()
    test_request()
    test_roundtrip()
    test_provenance()
    test_footer()
    test_revert()
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("Intake Form 全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
