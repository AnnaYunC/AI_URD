"""編輯與確認控制項的離屏驗收。

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_editing.py

**這一支守的是「按鈕看起來能按、其實沒接線」。**

2026-09-02 公司實測回報「流程圖不能編輯」，追下去發現
`RequirementDetailCard` 的 footer 是這樣寫的：

    for txt in ("Confirm", "Edit"):
        b = QPushButton(txt)
        b.setObjectName("Pill")
        foot.addWidget(b)

兩顆按鈕**從來沒有接過任何 slot**。點下去什麼都不會發生，也不會拋錯、
不會留 log —— 使用者只會覺得「這個功能壞了」。同一張卡片的 `changed`
訊號也沒有接出去，所以就算改得動，完整度統計與「尚未儲存」也不會更新。

所以這裡有一條**通則檢查**：工作台裡每一顆 QPushButton 都必須至少有一個
接收者。它抓的不是某個特定 bug，是整類「做了一半的 UI」。

順帶守住同一輪的三件事：確認可以退回、編輯中不會同時出現兩顆意義不同的
按鈕、以及人工補充的標題有沒有真的走進四種匯出。
"""

import os
import re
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


from PyQt5.QtCore import Qt, QTimer                          # noqa: E402
from PyQt5.QtWidgets import (QApplication, QDialog,          # noqa: E402
                             QPushButton)

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s %s" % (what, detail))


def _project():
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="Offer 核准流程數位化", date="2026-09-02"),
                       t, MockProvider(delay=0))
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.run()
    return box.get("p")


def _window(project):
    from ui.app import MainWindow
    win = MainWindow("mock")
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.show()
    win.project = project
    win._load_project()
    return win


# --------------------------------------------------------------------------
def test_no_dead_buttons(win, app):
    """工作台裡的每一顆按鈕都必須接到東西。

    `QObject.receivers(signal)` 回傳接收者數量。0 就代表這顆按鈕是裝飾品。
    走遍四個章節與需求細節，因為卡片是切章節時才建的。

    **可勾選的按鈕接 `toggled` 也算接線**（2026-09-22，Export 頁的格式標籤）：
    它們要在程式設定勾選時也觸發（「至少留一個格式」靠這個），所以接的是
    `toggled` 而不是 `clicked`。兩個都沒接的照樣算裝飾品。
    """
    print("\n[沒有裝飾用的按鈕]")
    from core.schema import SECTIONS

    def wired(b):
        return (b.receivers(b.clicked) > 0
                or (b.isCheckable() and b.receivers(b.toggled) > 0))
    dead = []
    for spec in SECTIONS:
        win.tab_urd.show_section(spec.key)
        app.processEvents()
        for b in win.tab_urd.findChildren(QPushButton):
            if not wired(b):
                dead.append("%s / %r" % (spec.key, b.text()))
    for page in (win.tab_analysis, win.tab_export, win.tab_transcript,
                 win.processing, win.upload):
        for b in page.findChildren(QPushButton):
            if not wired(b):
                dead.append("%s / %r" % (type(page).__name__, b.text()))
    check(not dead, "每一顆按鈕都有接線", "沒接線的：%s" % "、".join(dead[:6]))


def _off_tier(buttons):
    """objectName 不在 `theme.BUTTON_TIERS` 裡、又沒有自己的樣式表的按鈕。"""
    from ui import theme as T
    return ["%r(%s)" % (b.text(), b.objectName()) for b in buttons
            if b.objectName() not in T.BUTTON_TIERS and not b.styleSheet()]


def test_button_tiers(win, app):
    """**每一顆按鈕都屬於四個層級之一**（2026-10-14 設計系統）。

    拼錯的 objectName（`"Primay"`）不會拋錯，那顆按鈕只會悄悄退回預設的
    白底樣式 —— 主要動作看起來跟「變更…」一樣，而截圖上看不出原因。
    有自己樣式表的按鈕（例如 ⓘ）不在此限：那是刻意的特例。

    另外守一條語意：**「移除」「刪除」一律是 Danger**。破壞性動作跟一般
    按鈕長得一樣的話，「編輯」與「刪除」並排時只差在字。
    """
    print("\n[按鈕階層]")
    from core.schema import SECTIONS
    from core.i18n import tr
    bad, danger_wrong = [], []
    pages = [win.top, win.tab_analysis, win.tab_export, win.tab_transcript,
             win.processing, win.upload, win.tab_intake]
    for spec in SECTIONS:
        win.tab_urd.show_section(spec.key)
        app.processEvents()
        pages.append(win.tab_urd)
        bad += _off_tier(win.tab_urd.findChildren(QPushButton))
    for page in pages:
        bs = page.findChildren(QPushButton)
        bad += _off_tier(bs)
        for b in bs:
            t = b.text()
            if t in (tr("移除"), tr("刪除"), tr("刪除選取列")) and b.objectName() != "Danger":
                danger_wrong.append(t)
    check(not bad, "每一顆按鈕都屬於一個層級", "不在清單裡：%s" % "、".join(sorted(set(bad))[:6]))
    check(not danger_wrong, "移除／刪除一律是 Danger", "、".join(danger_wrong))
    # 負向控制：一顆拼錯 objectName 的按鈕，上面那條要叫得出來。
    typo = QPushButton("x")
    typo.setObjectName("Primay")
    check(_off_tier([typo]) != [], "負向控制：拼錯的 objectName 會被抓到")


def test_unsaved_guard(project, app):
    """**關掉視窗不可以靜悄悄丟掉沒存的變更**（2026-10-14 SaaS 對照審查 P0）。

    以前 `closeEvent` 只停背景工作，改了半小時的欄位一關就沒了，不拋錯、
    不留痕跡。這裡把對話框換成假的回答，逐一驗三個選項與存檔失敗。
    """
    print("\n[關閉前問有沒有存]")
    import tempfile
    from PyQt5.QtGui import QKeySequence
    from PyQt5.QtWidgets import QShortcut
    import ui.app as app_mod

    keep = app_mod.CONFIRM_UNSAVED, project.path, project.dirty
    app_mod.CONFIRM_UNSAVED = True
    tmp = tempfile.mkdtemp()
    alive = []
    try:
        # 共用同一份 project（其他測試也要用），存檔路徑導到暫存目錄，結束後還原。
        p = project
        p.path = os.path.join(tmp, "x.urdproj")
        w = _window(p); alive.append(w)
        asked = []
        # 關掉的視窗**要一直留著參照**：被 Python 回收時，它排在事件迴圈裡
        # 的延後呼叫（QTimer.singleShot）會打到已刪除的物件，整個行程 segfault。

        def answer(choice):
            def f(msg):
                asked.append(msg)
                return choice
            return f

        w.project.dirty = False
        w._ask_unsaved = answer("cancel")
        check(w.close() and not asked, "沒有變更時直接關，不問")
        w = _window(p); alive.append(w)
        w.project.dirty = True
        w._ask_unsaved = answer("cancel")
        check(not w.close() and w.isVisible(), "有變更、選「取消」-> 視窗留著")
        w._ask_unsaved = answer("save")
        check(w.close() and os.path.exists(p.path) and not w.project.dirty,
              "選「儲存」-> 真的存進檔案，然後關掉")
        w = _window(p); alive.append(w)
        w.project.dirty = True
        import types

        def boom(*_a, **_k):
            raise OSError("disk full")
        # 換掉的是 ui.app 模組裡的 QMessageBox 名稱，**不要直接改 Qt 類別本身**：
        # 在 sip 包裝的類別上指派屬性，實測會讓之後的 Qt 呼叫 segfault。
        orig_save, orig_mb = w.project.save, app_mod.QMessageBox
        w.project.save = boom
        app_mod.QMessageBox = types.SimpleNamespace(warning=lambda *a, **k: None)
        w._ask_unsaved = answer("save")
        try:
            check(not w.close() and w.isVisible(),
                  "**存檔失敗 -> 不關**（不然選了「儲存」反而把東西弄丟）")
        finally:
            w.project.save, app_mod.QMessageBox = orig_save, orig_mb
        w._ask_unsaved = answer("discard")
        check(w.close(), "選「不儲存」-> 照使用者的意思關掉")
        keys = [s.key() for s in w.findChildren(QShortcut)]
        check(QKeySequence(QKeySequence.Save) in keys, "有 Ctrl+S")

        # 負向控制：把守門關掉，有變更也照樣關 —— 上面那幾條真的在測守門。
        app_mod.CONFIRM_UNSAVED = False
        w = _window(p); alive.append(w)
        w.project.dirty = True
        w._ask_unsaved = answer("cancel")
        check(w.close(), "負向控制：沒有守門時，有變更也會直接關掉")
    finally:
        app_mod.CONFIRM_UNSAVED, project.path, project.dirty = keep


def test_chrome_context(win, app):
    """**右上角的統計跟著分頁走；開關不畫成選中；Tab 才畫焦點框**
    （2026-10-14 SaaS 對照審查 P1）。三件事都不拋錯，只是畫面在誤導。"""
    print("\n[分頁列的狀態跟著分頁走]")
    from PyQt5.QtWidgets import QApplication
    strip = win.tab_urd.summary
    win.tabs.setCurrentWidget(win.tab_urd)
    app.processEvents()
    check(not strip.sections.isHidden() and not strip.btn_find.isHidden(),
          "URD 分頁：完整度與尋找都在")
    win.tabs.setCurrentWidget(win.tab_analysis)
    app.processEvents()
    hidden = all(w.isHidden() for w in (strip.sections, strip.extracted, strip.inferred,
                                         strip.missing, strip.btn_find, strip.btn_ev))
    check(hidden, "**AI Analysis 分頁不掛 URD 的統計**（不然會被讀成那一頁的狀態）")
    strip.set_context("intake")
    strip.set_intake_gaps(["Priority", "Approving manager"])
    check(not strip.intake_badge.isHidden() and strip.sections.isHidden()
          and strip.intake_badge.num.text() == "2",
          "Intake 分頁：換成「2 欄要填」，不是 URD 的數字")
    win.tabs.setCurrentWidget(win.tab_urd)
    app.processEvents()
    check(strip.intake_badge.isHidden() and not strip.sections.isHidden(),
          "切回 URD：統計回來、Intake 徽章收起")
    # 負向控制：把 set_context 換成什麼都不做，AI Analysis 上又會掛著 URD 的數字。
    orig = type(strip).set_context
    type(strip).set_context = lambda self, ctx: None
    try:
        win.tabs.setCurrentWidget(win.tab_analysis)
        app.processEvents()
        check(not strip.sections.isHidden(), "負向控制：沒有切換時，統計真的會留在別的分頁")
    finally:
        type(strip).set_context = orig
        win.tabs.setCurrentWidget(win.tab_urd)
        app.processEvents()

    check(all(b.property("plainToggle") for b in (strip.btn_outline, strip.btn_ev)),
          "側欄開關開著時不畫成選中的藍底（plainToggle）")

    from ui.widgets.common import install_focus_ring
    ring = install_focus_ring(QApplication.instance())
    b, other = win.top.btn_open, win.top.btn_scale
    orig_mouse = ring._mouse_down
    try:
        ring._mouse_down = lambda: True
        ring._changed(None, b)
        check(not b.property("kbFocus"), "滑鼠點的焦點不畫框")
        ring._mouse_down = lambda: False
        ring._changed(None, b)
        check(bool(b.property("kbFocus")), "**Tab 過去的焦點畫框**（看得出停在哪一顆）")
        ring._changed(b, other)
        check(not b.property("kbFocus") and bool(other.property("kbFocus")),
              "移到下一顆：上一顆的框消失、這一顆出現")
        ring._changed(other, None)
        check(not other.property("kbFocus"), "焦點離開按鈕之後框消失")
    finally:
        ring._mouse_down = orig_mouse
    check(QApplication.instance().receivers(QApplication.instance().focusChanged) > 0,
          "focus ring 真的接在 focusChanged 上")
    # 負向控制：換成什麼都不做的 ring，Tab 過去也不會有任何標記。
    orig = type(ring)._changed
    type(ring)._changed = lambda self, o, n: None
    try:
        ring._changed(None, b)
        check(not b.property("kbFocus"), "負向控制：沒有 focus ring 時真的沒有標記")
    finally:
        type(ring)._changed = orig
    app.processEvents()


def test_feedback_surfaces(project, app):
    """**同一種「剛剛成功了」只有一種講法**（2026-10-14 SaaS 對照審查 P2）。

    以前存檔只寫進 Processing 頁的 log —— 人在工作台，看不到。現在存檔、
    複製、翻譯、匯出都走右下角同一個提示。另外驗佐證面板的空狀態與
    卡片「編輯」降成純文字按鈕。
    """
    print("\n[提示、空狀態、卡片按鈕的重量]")
    import tempfile
    from PyQt5.QtWidgets import QWidget
    import ui.app as app_mod
    from core.schema import SECTIONS
    keep = project.path, project.dirty
    w = _window(project)
    try:
        panel = w.tab_urd.evidence
        check(not panel.empty.isHidden() and panel.hint.isHidden(),
              "還沒選欄位時是空狀態，不是一行灰字")
        w.tab_urd.show_section(SECTIONS[0].key)
        app.processEvents()
        cards = [c for c in w.tab_urd.findChildren(QWidget) if hasattr(c, "btn_edit")]
        check(cards and all(c.btn_edit.objectName() == "Link" for c in cards),
              "卡片的「編輯」是純文字按鈕（外框留給「標為已確認」）")
        f = next(iter(project.doc.fields.values()))
        panel.show_evidence(f.evidence)
        check(panel.empty.isHidden(), "選了欄位之後空狀態收起來")

        project.path = os.path.join(tempfile.mkdtemp(), "t.urdproj")
        project.dirty = True
        check(w._save(), "存得進去")
        t = getattr(w, "_urd_toast", None)
        check(t is not None and t.isVisible() and "t.urdproj" in t.text(),
              "**存檔之後右下角有提示**（以前只寫進看不到的 log）",
              t.text() if t else "沒有提示")
        check(t.testAttribute(Qt.WA_TransparentForMouseEvents), "提示不擋滑鼠")
        from ui.widgets.common import toast
        check(toast(w, "x") is t, "同一個視窗只有一個提示（連續觸發不會疊成一串）")
        t._timer.timeout.emit()
        check(t.isHidden(), "時間到自己消失")
        # 負向控制：把 app.py 用的 toast 換成什麼都不做，存檔就沒有任何回饋。
        orig = app_mod.toast
        app_mod.toast = lambda *a, **k: None
        try:
            project.dirty = True
            w._save()
            check(t.isHidden(), "負向控制：沒有 toast 時存檔真的沒有提示")
        finally:
            app_mod.toast = orig
    finally:
        project.path, project.dirty = keep
        w.close()


def test_button_rows_line_up(win, app):
    """**同一列裡的次要按鈕必須一樣高。**

    唯一可以比別人大的是 Primary —— 那是刻意的層級（「這顆才是主要動作」）。
    除此之外，同一列出現兩種高度就只是不一致：使用者讀到的不是「這顆比較
    重要」，是「這個畫面沒做好」。

    2026-09-17 回報「首頁 import data 的兩個 button 大小不同，特別發現在
    英文版本」。根因是那一列一顆用 `Pill`（padding 4/12、字級 FS_SM）、
    另一顆用 `Ghost`（padding 6/10、字級 FS_MD）。中文兩顆都是五個字，
    寬度接近所以不明顯；換成英文長度一拉開就很刺眼 —— 這也是為什麼
    這一條要用**幾何**去量，不是靠看截圖（離屏截圖沒有字型）。
    """
    print("\n[同一列的次要按鈕要等高]")
    from PyQt5.QtWidgets import QHBoxLayout
    bad = []
    pages = [win.tab_urd, win.tab_analysis, win.tab_export,
             win.tab_transcript, win.processing, win.upload]
    for page in pages:
        for lay in page.findChildren(QHBoxLayout):
            btns = [lay.itemAt(i).widget() for i in range(lay.count())
                    if isinstance(lay.itemAt(i).widget(), QPushButton)]
            minor = [b for b in btns if b.objectName() != "Primary"]
            if len(minor) < 2:
                continue
            hs = {b.sizeHint().height() for b in minor}
            if len(hs) > 1:
                bad.append("%s：%s 高度 %s"
                           % (type(page).__name__,
                              [b.text()[:14] for b in minor], sorted(hs)))
    check(not bad, "同一列的次要按鈕等高", "；".join(bad[:4]))


def test_table_rows(app):
    """URD 的表格欄位（User Roles / Business KPI / Glossary）要增得了列。

    2026-09-04 使用者回報。以前只做了「每一格可以改字」，列數是建表當下
    就固定的：AI 抓到三個角色、實際有四個時，第四個永遠打不進去；而
    `business_kpi` 是 optional，逐字稿沒提到就是整張空表，畫面卻寫著
    「請人工補充」——一句做不到的指示。跟 §3.3a「需求的標題/描述沒有
    任何地方改得動」是同一類問題：看起來能編輯，但少了一整個維度。

    真正會靜默失敗的是**寫回 `Field.value`**（畫面多一列、資料沒跟上，
    存檔後就不見了），所以每一項都同時驗畫面與資料。
    """
    print("\n[表格欄位可以增減列]")
    from PyQt5.QtWidgets import QPushButton, QTableWidget
    from core.schema import SECTIONS, Field
    from ui.tab_urd import FieldCard

    spec = next(f for s in SECTIONS for f in s.fields if f.key == "roles")
    fld = Field(value=[["招募專員", "HR", "20", "HQ", "編輯"]], source="extracted")
    card = FieldCard(spec, fld)
    app.processEvents()

    def buttons(c):
        return {b.text(): b for b in c.findChildren(QPushButton) if not b.isHidden()}

    check(not any("新增列" in t for t in buttons(card)),
          "**負向控制**：唯讀時沒有新增/刪除列的按鈕", str(list(buttons(card))))

    card._toggle_edit()
    app.processEvents()
    b = buttons(card)
    tb = card.findChild(QTableWidget)
    check("＋ 新增列" in b and "刪除選取列" in b,
          "編輯模式才出現新增/刪除列", str(list(b)))

    h_before, n_before = tb.height(), tb.rowCount()
    b["＋ 新增列"].click()
    app.processEvents()
    check(tb.rowCount() == n_before + 1, "按新增列，畫面真的多一列",
          "%d -> %d" % (n_before, tb.rowCount()))
    check(len(fld.value) == n_before + 1,
          "**而且寫回 Field.value**（只加畫面不加資料的話，存檔後就不見了）",
          str(fld.value))
    check(tb.height() > h_before,
          "**表格高度跟著重算**（`setFixedHeight` 沒重算的話新列會被切在畫面外，"
          "看起來就像按了沒反應）", "%d -> %d" % (h_before, tb.height()))

    tb.item(1, 0).setText("用人主管")
    app.processEvents()
    check(fld.value[1][0] == "用人主管", "新列打字也寫得回去", str(fld.value[1]))

    tb.setCurrentCell(1, 0)
    app.processEvents()
    check(b["刪除選取列"].isEnabled(), "選了列之後刪除鍵才可以按")
    b["刪除選取列"].click()
    app.processEvents()
    check(tb.rowCount() == n_before and len(fld.value) == n_before,
          "刪除選取列，畫面與資料一起縮回去", str(fld.value))

    tb.clearSelection()
    tb.setCurrentCell(-1, -1)
    app.processEvents()
    check(not b["刪除選取列"].isEnabled(),
          "**負向控制**：沒選任何列時刪除鍵停用（刪除不可逆，不猜要刪哪一列）")

    # optional 的空表格也要建得起來——這是「請人工補充」那句話能不能兌現
    spec2 = next(f for s in SECTIONS for f in s.fields if f.key == "business_kpi")
    fld2 = Field(value=[], source="missing")
    card2 = FieldCard(spec2, fld2)
    card2._toggle_edit()
    app.processEvents()
    b2 = buttons(card2)
    tb2 = card2.findChild(QTableWidget)
    check(tb2 is not None and "＋ 新增列" in b2,
          "空的 optional 表格在編輯模式下也有表頭與新增列")
    b2["＋ 新增列"].click()
    app.processEvents()
    check(tb2.rowCount() == 1 and len(fld2.value) == 1
          and len(fld2.value[0]) == len(spec2.columns),
          "**從零建得起來**，而且欄數對得上 spec", str(fld2.value))


def test_table_geometry(app):
    """表格編輯時看得看不到自己在打的字。

    2026-09-04 使用者回報「Role table 編輯時輸入框不夠大，看不到完整文字」。
    量出來是兩件事疊在一起：

    1. `QHeaderView.Stretch` 把五欄平均切成 145px，而第一欄的內容需要
       300px —— 被截掉的正是最重要的那一欄（角色名稱）；而 Stretch 同時
       **讓表頭拖不動**，使用者連自救都沒辦法。
    2. 儲存格編輯器的高度是列高扣掉 QSS `::item` 的 18px padding：40px 的
       列只給編輯器 20px，而一行字正好要 20px —— 零餘裕。

    這裡驗的是**性質**不是像素（offscreen 沒有字型，量寬度會失真）：
    欄寬拖得動、編輯模式的列比較高、tooltip 補得回被截掉的全文。
    """
    print("\n[表格：欄寬拖得動、編輯框有餘裕]")
    from PyQt5.QtWidgets import QHeaderView, QTableWidget
    from core.schema import SECTIONS, Field
    from ui.tab_urd import FieldCard

    spec = next(f for s in SECTIONS for f in s.fields if f.key == "roles")
    long_txt = "招募專員（含 HQ 與四個海外廠區的 HRBP）"
    fld = Field(value=[[long_txt, "HR", "20", "HQ", "可編輯"]], source="extracted")

    card = FieldCard(spec, fld)
    app.processEvents()
    tb = card.findChild(QTableWidget)
    hh = tb.horizontalHeader()
    check(hh.sectionResizeMode(0) == QHeaderView.Interactive,
          "**欄寬是 Interactive，使用者拖得動**（Stretch 會鎖死，內容被截了也沒救）",
          str(hh.sectionResizeMode(0)))
    check(hh.stretchLastSection(), "最後一欄補滿剩餘寬度，右邊不留空隙")
    check(tb.item(0, 0).toolTip() == long_txt,
          "**被截掉的全文放在 tooltip 裡**，hover 看得到", tb.item(0, 0).toolTip()[:20])
    rh_read = tb.rowHeight(0)

    card._toggle_edit()
    app.processEvents()
    tb2 = card.findChild(QTableWidget)
    check(tb2.rowHeight(0) > rh_read,
          "**編輯模式的列更高**（編輯器高度＝列高扣掉 18px padding，"
          "不加高的話一行字就把它塞滿，零餘裕）",
          "%d -> %d" % (rh_read, tb2.rowHeight(0)))

    # 打字之後 tooltip 要跟著走，不然 hover 看到的是舊值
    tb2.item(0, 0).setText("改過的角色名稱")
    app.processEvents()
    check(tb2.item(0, 0).toolTip() == "改過的角色名稱",
          "改完之後 tooltip 跟著更新，不是舊值", tb2.item(0, 0).toolTip())

    # 編輯器要蓋滿整格，否則底下那層文字會從邊緣露出來，看起來像兩份
    # 文字疊在一起（2026-09-04 使用者回報「浮字跟底下的字打架」）。
    # 根因是 QSS 的 `QTableWidget::item { padding }`：有 ::item 規則時
    # Qt 照樣會畫那一格，而編輯器預設只拿到扣掉 padding 的矩形。
    from PyQt5.QtWidgets import QPlainTextEdit
    cell = tb2.visualItemRect(tb2.item(0, 0))
    tb2.editItem(tb2.item(0, 0))
    app.processEvents()
    ed = tb2.findChild(QPlainTextEdit)
    check(ed is not None, "點下去真的開得出編輯器")
    if ed is not None:
        check(ed.geometry().contains(cell),
              "**編輯器蓋滿整格**（沒蓋滿的話底下的字會從邊緣露出來）",
              "editor=%s cell=%s" % (ed.geometry(), cell))


def test_confirm_stats_are_navigable(win, app):
    """Export 頁的「N/M 項已確認」要說得出是哪幾項，而且會即時更新。

    2026-09-04 使用者回報三件事：這個數字哪裡來的、跟右上角 13 INFERRED
    對不起來、以及「點了已確認但文字沒動」。追出來：

    * 數字沒錯，但**只算 inferred 或僅文件佐證的項目**——使用者確認的
      若是一般 extracted 欄位，它本來就不該動。而畫面上完全沒有辦法知道
      是哪幾項，只能亂點。
    * 跟 INFERRED 對不起來是因為那個數字逐 Section 累加，同一批需求在
      Requirement List 與 Detail 各算一次；這裡同一條需求只算一次。
    * 沒有即時更新是因為以前只在切到 Export 頁時才重算。
    """
    print("\n[Export 的複核數字：說得出是哪幾項，而且會動]")
    from core.completeness import confirmation_needed_stats
    from core.schema import SRC_INFERRED, ST_AI_DRAFT, ST_CONFIRMED

    doc = win.tab_urd.doc
    st = confirmation_needed_stats(doc)
    check(st.at_risk > 0, "這份測試資料真的有需要複核的項目", str(st.at_risk))
    check(len(st.pending) == st.at_risk - st.reviewed,
          "**pending 的長度等於「還沒確認的數量」**", 
          "%d vs %d-%d" % (len(st.pending), st.at_risk, st.reviewed))
    check(all(n.strip() for n in st.pending),
          "每一項都說得出名字（不是空字串）", str(st.pending[:3]))

    win.tab_export.refresh_confirmation()
    app.processEvents()
    tip = win.tab_export.lb_confirm.toolTip()
    check(st.pending[0] in tip, "**tooltip 裡列得出待確認的項目名稱**", tip[-40:])
    check("Inferred" in tip and "各算一次" in tip,
          "**而且解釋了為什麼跟右上角的 Inferred 對不起來**")

    # 即時更新：**真的按下那顆按鈕**，不是直接改 model。
    #
    # 使用者問「確定我點了 inferred 內容會動嗎？」——問得對：第一版的
    # 這段測試是 `doc.fields[key].status = ST_CONFIRMED` 再手動呼叫
    # `_on_doc_changed()`，等於**跳過了整條真實路徑**（按鈕 -> 卡片的
    # `_toggle_confirm()` -> `changed` -> URDTab -> MainWindow -> Export）。
    # 那種測試在按鈕沒接線時照樣會綠——正是這支腳本存在要防的那件事。
    from core.schema import SECTIONS as _SECTIONS
    from ui.tab_urd import FieldCard, RequirementDetailCard

    key, sect = None, None
    for spec in _SECTIONS:
        for fs in spec.fields:
            f = doc.fields.get(fs.key)
            if f is not None and not f.is_empty() and f.source == SRC_INFERRED \
                    and f.status != ST_CONFIRMED:
                key, sect = fs.key, spec.key
                break
        if key:
            break
    check(key is not None, "測試資料裡有 inferred 欄位可以點", str(key))
    if key:
        win.tab_urd.show_section(sect)
        app.processEvents()
        win.tab_export.refresh_confirmation()
        app.processEvents()
        before = win.tab_export.lb_confirm.text()
        card = next(c for c in win.tab_urd.findChildren(FieldCard)
                    if c.spec.key == key)
        card.btn_confirm.click()          # ← 真的按下去
        app.processEvents()
        check(doc.fields[key].status == ST_CONFIRMED, "按鈕真的把狀態改成已確認")
        check(win.tab_export.lb_confirm.text() != before,
              "**按下欄位的「標為已確認」，Export 的數字當場就動**（走完整條訊號鏈）",
              "%s -> %s" % (before, win.tab_export.lb_confirm.text()))
        card.btn_confirm.click()          # 退回，不要影響後面的測試
        app.processEvents()

    # 需求走的是另一張卡片（RequirementDetailCard），也要驗
    rid = next((r.id for r in doc.requirements
                if r.source == SRC_INFERRED and r.status != ST_CONFIRMED), None)
    if rid:
        win.tab_urd.show_section("req_detail")
        app.processEvents()
        win.tab_export.refresh_confirmation()
        app.processEvents()
        before = win.tab_export.lb_confirm.text()
        rcard = next(c for c in win.tab_urd.findChildren(RequirementDetailCard)
                     if c.req.id == rid)
        rcard.btn_confirm.click()
        app.processEvents()
        check(win.tab_export.lb_confirm.text() != before,
              "**需求卡片的確認鍵也一樣會讓數字動**（那是另一個 class，"
              "不能假設它跟欄位卡片接得一樣）",
              "%s -> %s" % (before, win.tab_export.lb_confirm.text()))
        rcard.btn_confirm.click()
        app.processEvents()

    # 負向控制：確認一個「不在名單裡」的欄位，數字不該動
    win.tab_export.refresh_confirmation()
    app.processEvents()
    mid = win.tab_export.lb_confirm.text()
    ext = next(k for k, f in doc.fields.items()
               if not f.is_empty() and f.source == "extracted"
               and not doc.is_document_only(f.evidence) and f.status != ST_CONFIRMED)
    doc.fields[ext].status = ST_CONFIRMED
    win._on_doc_changed()
    app.processEvents()
    check(win.tab_export.lb_confirm.text() == mid,
          "**負向控制**：確認不在名單裡的欄位，數字不動（這正是使用者以為壞掉的地方）",
          win.tab_export.lb_confirm.text())

    # 使用者第二次回報「還是沒有動態調整」——機制沒問題，是他確認的東西
    # 不在名單裡，而名單只放在 tooltip（hover 才看得到＝等於沒有，同一天
    # 已經因為 AI Analysis 的 ⓘ 學過兩次）。所以「只算這幾項」必須是
    # **看得到的文字**，清單必須是**按得到的按鈕**。
    # 2026-10-14 使用者要求改成一行短狀態（「複核狀態：1/7 已確認　查看」）。
    # 「只算這 N 項」因此移到 tooltip 第一行與「查看」的對話框 —— 「查看」是一顆
    # 按得到的鈕，所以 2026-09-04 那個「hover 才看得到＝等於沒有」的問題不會回來。
    # 2026-10-15：摘要改成「鍵：值」小表，鍵是「複核」、值只剩「1/7 已確認」。
    check(win.tab_export.lb_confirm.text().endswith("已確認")
          and chr(10) not in win.tab_export.lb_confirm.text()
          and win.tab_export.lb_confirm_key.text() == "複核"
          and not win.tab_export.lb_confirm_key.isHidden(),
          "**複核狀態是摘要表裡的一格**（鍵「複核」＋短值）", win.tab_export.lb_confirm.text())
    check("只算這" in win.tab_export.lb_confirm.toolTip(),
          "「只算這 N 項」仍然在 tooltip 第一行", win.tab_export.lb_confirm.toolTip()[:30])
    check(not win.tab_export.btn_pending.isHidden()
          and win.tab_export.btn_pending.receivers(win.tab_export.btn_pending.clicked) > 0,
          "**有一顆按得到的「查看待複核清單」**（§4.2a 的「查看」同一個模式）",
          win.tab_export.btn_pending.text())
    doc.fields[key].status = ST_AI_DRAFT
    doc.fields[ext].status = ST_AI_DRAFT


def test_field_card(win, app):
    """欄位卡片：編輯中只有一顆按鈕，確認可以退回。"""
    print("\n[欄位卡片的編輯與確認]")
    from core.schema import ST_AI_DRAFT, ST_CONFIRMED, ST_EDITED
    from ui.tab_urd import FieldCard
    win.tab_urd.show_section("background")
    app.processEvents()
    cards = win.tab_urd.findChildren(FieldCard)
    check(bool(cards), "background 上有欄位卡片")
    if not cards:
        return
    fc = cards[0]

    check(not fc.btn_confirm.isHidden(), "唯讀時看得到確認鍵")
    fc._toggle_edit()
    check(fc.btn_confirm.isHidden(),
          "**編輯中不會同時出現兩顆意義不同的按鈕**")
    check(fc.btn_edit.text() != fc.btn_confirm.text(), "兩顆按鈕的字不一樣")
    fc._toggle_edit()

    before = fc.fld.status
    fc._toggle_confirm()
    check(fc.fld.status == ST_CONFIRMED, "按一下標為已確認")
    fc._toggle_confirm()
    check(fc.fld.status != ST_CONFIRMED,
          "**再按一次退得回來**（確認不是不可逆的提交）", fc.fld.status)
    check(fc.fld.status in (ST_AI_DRAFT, ST_EDITED),
          "退回的狀態是草稿或已編輯，不是別的東西", fc.fld.status)

    # 改過內容再確認、再取消，要退回「已編輯」而不是「AI 草稿」
    fc._set_value("人工改過的內容")
    fc._toggle_confirm()
    fc._toggle_confirm()
    check(fc.fld.status == ST_EDITED,
          "改過的欄位取消確認後退回「已編輯」，不會謊稱沒被改過", fc.fld.status)
    fc.fld.status = before

    # mermaid 欄位的按鈕要講清楚它會開一個編輯器，不是就地編輯
    win.tab_urd.show_section("overview")
    app.processEvents()
    mm = [c for c in win.tab_urd.findChildren(FieldCard) if c.spec.kind == "mermaid"]
    check(bool(mm), "overview 上有流程圖欄位")
    if mm:
        check("流程圖" in mm[0].btn_edit.text(),
              "流程圖欄位的按鈕寫明是編輯流程圖", mm[0].btn_edit.text())


def test_disabled_pager(win, app):
    """走到最後一筆時，「下一筆」必須**看起來**就是不能按的。

    2026-09-14 使用者回報「最後一筆還是有『下一筆』，點了沒反應」。
    程式其實有 `setEnabled(False)`，壞的是樣式：`QPushButton#Pill` 是
    ID 選擇器，特異性比 `QPushButton:disabled`（pseudo-class）高，
    所以停用的 Pill 把啟用時的文字顏色蓋了回去 —— 停用與可按長得一模一樣。
    Qt 的 `:hover` 對停用的 widget 又照樣生效，滑過去還會亮起來。

    所以這裡量的是**畫出來的顏色**，不是 `isEnabled()`（那個一直都是對的，
    正因為它是對的，這個 bug 才活了這麼久）。
    """
    print("\n[停用的分頁器看得出來是停用的]")
    from PyQt5.QtWidgets import QPushButton
    from ui import theme as T

    win.tab_urd.show_section("req_detail")
    app.processEvents()
    cards = [c for c in win.tab_urd.findChildren(QPushButton)
             if c.text().startswith(("下一筆", "◀ 上一筆", "上一節", "下一節"))]
    check(bool(cards), "找得到分頁器按鈕")
    dis = [b for b in cards if not b.isEnabled()]
    en = [b for b in cards if b.isEnabled()]
    check(bool(dis), "第一筆時「上一筆」是停用的")
    if not dis or not en:
        return

    # 量的是樣式表裡的選擇器，因為這個 bug 就是選擇器特異性 —— `isEnabled()`
    # 一直都是對的，正因為它是對的，這個 bug 才活了這麼久。離屏沒有字型，
    # 取樣文字像素量不到東西（§9），所以守在合約這一層。
    qss = T.qss()
    check("QPushButton#Pill:disabled" in qss,
          "Pill 有自己的停用樣式（ID 選擇器蓋得過 :disabled）")
    check("QPushButton#Pill:hover:enabled" in qss and
          "QPushButton#Pill:hover {" not in qss,
          "Pill 的 hover 限定 :enabled")
    check(all(b.cursor().shape() != Qt.PointingHandCursor for b in dis),
          "停用的按鈕不是手指游標（卡片的游標會被子 widget 繼承）")


def test_requirement_card(win, app):
    """需求細節：按鈕真的會做事，流程圖編得動。"""
    print("\n[需求細節卡片]")
    from core.schema import ST_CONFIRMED
    from ui.tab_urd import RequirementDetailCard
    win.tab_urd.show_section("req_detail")
    app.processEvents()
    cards = win.tab_urd.findChildren(RequirementDetailCard)
    check(bool(cards), "有需求細節卡片")
    if not cards:
        return
    rc = cards[0]

    fired = []
    rc.changed.connect(lambda: fired.append(1))
    rc._toggle_confirm()
    check(rc.req.status == ST_CONFIRMED, "確認鍵真的改到 req.status")
    check(bool(fired), "**changed 訊號有發出去**（完整度統計才會更新）")
    rc._toggle_confirm()
    check(rc.req.status != ST_CONFIRMED, "需求的確認也退得回")

    rc._toggle_edit()
    check(rc.btn_confirm.isHidden(), "編輯中不顯示確認鍵")
    from PyQt5.QtWidgets import QTextEdit
    eds = rc.findChildren(QTextEdit)
    check(len(eds) >= 3, "編輯模式真的換成輸入框", "只有 %d 個" % len(eds))
    # 需求的標題 / 描述 / 完成日以前**沒有任何地方改得動**：清單唯讀、
    # 細節卡片也只編情境與七個清單（2026-09-02 回報「requirement list
    # 好像不能編輯?」）。現在它們排在最前面，所以前三個框就是它們。
    if len(eds) >= 4:
        for i, (text, attr) in enumerate((("改過的需求名稱", "item"),
                                          ("改過的一句話描述", "description"),
                                          ("2026-12-31", "expected_completion_date"),
                                          ("人工改寫的情境描述", "scenario_description"))):
            eds[i].setPlainText(text)
            app.processEvents()
            check(getattr(rc.req, attr) == text,
                  "打字就寫回 model：%s" % attr,
                  "得到 %r" % getattr(rc.req, attr))
    rc._toggle_edit()

    # 流程圖：這是 2026-09-02 回報的那一項
    seen = {}

    def close_dlg():
        for wd in QApplication.topLevelWidgets():
            if isinstance(wd, QDialog) and wd.isVisible():
                seen["dlg"] = type(wd).__name__
                wd.reject()

    QTimer.singleShot(200, close_dlg)
    rc._edit_flow()
    check(seen.get("dlg") == "FlowEditorDialog",
          "**需求層級的流程圖打得開編輯器**", str(seen))


def test_note_title():
    """人工補充的標題要走進四種匯出。"""
    print("\n[人工補充的標題]")
    from core.schema import URDDocument
    from export import render
    doc = URDDocument.blank()
    doc.add_note("background", "每週抽 10 筆核對。", title="量測方式")
    only_title = doc.add_note("background", "", title="待補")

    check(not only_title.is_empty(), "只有標題也不算空（不然打到一半會被刪掉）")
    check(doc.prune_empty_notes() == 0, "prune 不會刪掉只有標題的那一筆")
    check(doc.note_count("background") == 2, "note_count 把它算進去")

    md = render.to_markdown(doc)
    check("**量測方式**" in md, "Markdown 帶標題")
    check("每週抽 10 筆核對。" in md, "Markdown 帶內容")
    html = render.to_html(doc)
    check("note-title" in html and "量測方式" in html, "HTML 帶標題")
    qt = render.to_qt_preview(doc)
    check("量測方式" in qt, "Qt 預覽（＝PDF）帶標題")
    try:
        import docx                                            # noqa: F401
        import tempfile
        from export import docx_writer
        p = os.path.join(tempfile.gettempdir(), "urd_note_title.docx")
        docx_writer.write(doc, p)
        check(os.path.getsize(p) > 2000, "DOCX 產得出來")
    except ImportError:
        print("  --  跳過 DOCX：這個環境沒有 python-docx")


def test_edit_box(win, app):
    """每個章節的編輯框都要夠大、而且字級不能比檢視模式小。

    2026-09-02 使用者回報「編輯的框框不好辨識、不好打字」。兩個原因：

    * 唯讀時走 `body_text()`（閱讀字級 16px ＋ 真行距 1.65），一按編輯就
      換成吃全域 QSS 的 QTextEdit（14px、行距 1.15）。**同一段文字在檢視
      與編輯之間換兩種大小，而且變小的那個才是要打字的。**
    * 高度用寫死的 24px/行 算，比一行真正佔的高度（16 × 1.65 ≈ 26）還小。
    """
    print("\n[每個章節的編輯框]")
    from PyQt5.QtGui import QFontMetrics
    from PyQt5.QtWidgets import QTextEdit
    from core.schema import SECTIONS
    from ui import theme as T
    from ui.tab_urd import FieldCard
    from ui.widgets.common import EDIT_MIN_ROWS, edit_box

    probe = edit_box("x", rows=4)
    check(probe.font().pixelSize() == T.FS_READ,
          "**編輯框的字級 == 閱讀字級**（按編輯不會突然變小）",
          "%d vs %d" % (probe.font().pixelSize(), T.FS_READ))
    line = int(QFontMetrics(probe.font()).lineSpacing() * T.LH)
    check(line > 24, "一行的高度是量出來的，不是寫死的 24px", str(line))

    thin = []
    for spec in SECTIONS:
        win.tab_urd.show_section(spec.key)
        app.processEvents()
        for card in win.tab_urd.findChildren(FieldCard):
            if card.spec.kind not in ("text", "list"):
                continue
            card._toggle_edit()
            app.processEvents()
            for ed in card.findChildren(QTextEdit):
                rows = (ed.minimumHeight() - T.sp(16)) / float(line)
                if rows < EDIT_MIN_ROWS - 0.2:
                    thin.append("%s/%s=%.1f 行" % (spec.key, card.spec.key, rows))
                if ed.font().pixelSize() != T.FS_READ:
                    thin.append("%s/%s 字級 %d" % (spec.key, card.spec.key,
                                                   ed.font().pixelSize()))
            card._toggle_edit()
            app.processEvents()
    check(not thin, "**每一個編輯框都至少 %d 行、字級正確**" % EDIT_MIN_ROWS,
          "、".join(thin[:6]))


def test_evidence_grouping(win, app):
    """**佐證面板裡只能有佐證。**

    使用者問了三次「既然不是證據，為什麼放在證據裡？」。前兩次的回應都是
    「留著但標清楚」—— 先加標籤、再分組、再貼原文。第三次他說「非常奇怪」，
    那個疑問本身就是答案：對不回原文的引文放在標題寫著「佐證」的面板裡，
    無論加什麼標籤，都還是在暗示它是同一種東西。

    現在它們是**欄位層級的品質警訊**：面板頂端一行字說有幾則、按「查看」
    才展開細節。欄位卡片上另外掛一個 pill —— 使用者要判斷的是
    「這一欄能不能用」，那才是他要的訊號。
    """
    print("\n[佐證面板裡只有佐證]")
    from PyQt5.QtWidgets import QLabel
    from core import evidence as evcheck
    from core import transcript as tr
    from core.schema import Evidence, SECTIONS
    from ui.tab_urd import EvidencePanel, FieldCard

    tsc = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    real_line = tsc.lines[15]
    items = [
        Evidence(source_id="T1", line_ref=tsc.lines[3].ref, speaker="A",
                 quote=tsc.lines[3].text, verified=True),
        Evidence(source_id="T1", line_ref=real_line.ref, speaker="B",
                 quote="這句話根本不在逐字稿裡", verified=False),
        Evidence(source_id="T1", line_ref=tsc.lines[5].ref, speaker="C",
                 quote=tsc.lines[5].text, verified=True),
    ]
    check(len(evcheck.cited(items)) == 2 and len(evcheck.unverified(items)) == 1,
          "cited / unverified 分得開")

    panel = EvidencePanel()
    panel.set_document(win.tab_urd.doc, tsc)
    panel.show_evidence(items)
    app.processEvents()
    texts = [lb.text() for lb in panel.findChildren(QLabel)]
    joined = " ".join(texts)

    check("這句話根本不在逐字稿裡" not in joined,
          "**查不到的引文不會出現在面板的佐證清單裡**", joined[:120])
    check(real_line.ref not in [t.strip() for t in texts],
          "也不會出現一個看起來像佐證出處的行號")
    check(any("不列為佐證" in t for t in texts),
          "但有一行字說明「有幾則被排除了」", str(texts[:6]))
    check(tsc.lines[3].text[:10] in joined, "真的佐證照樣列出來")

    # 展開之後才看得到細節，而且要附上 AI 標註那一行的原文
    panel._show_bad_for_test = True
    bad = getattr(panel, "_bad", [])
    check(len(bad) == 1, "面板記得被排除的是哪幾則")
    check(panel._line_text(real_line.ref) == real_line.display(),
          "查得到 AI 標註那一行的原文（展開時要貼出來比對）")
    check(panel._line_text("L9999") == "", "行號是假的時候回空字串，不硬湊")

    # 欄位卡片上的警訊
    doc = win.tab_urd.doc
    spec = next(sp for sp in SECTIONS if sp.key == "background")
    fs = spec.fields[0]
    f = doc.field(fs.key)
    keep = list(f.evidence)
    f.evidence = items
    card = FieldCard(fs, f, doc=doc)
    app.processEvents()
    # 2026-09-04：標籤本身改成跟 Extracted/Inferred/Missing 同一種風格的
    # 短詞「Unverified」，不再把則數寫進標籤文字裡（跟旁邊的英文短詞放
    # 在一起才不會讀起來不一致）——則數改放 tooltip，這裡驗兩者都在。
    pills = [lb for lb in card.findChildren(QLabel) if lb.text() == "Unverified"]
    check(bool(pills), "**欄位卡片上看得到「Unverified」標籤**", str(pills))
    check(pills and "1" in pills[0].toolTip(),
          "則數放進 tooltip，不再寫進標籤文字本身（這份測試資料剛好 1 則）",
          pills[0].toolTip()[:40] if pills else "")
    check("2" in card.lb_ev.text(),
          "佐證則數只算真的佐證（3 則裡只有 2 則算數）", card.lb_ev.text())
    f.evidence = keep


def test_hint_reset(win, app):
    """佐證齊全的欄位不可以頂著上一個欄位留下來的警告。

    2026-09-03 回報：「儘管佐證中全部都是可對應的，上面還是顯示
    這個欄位沒有任何站得住腳的佐證」。改寫 `show_evidence()` 時把
    無條件的 `hint.setVisible(False)` 一起弄丟了 —— 殘留不會拋錯，
    只是畫面在說謊。
    """
    print("\n[佐證面板的提示不可以殘留]")
    from core.schema import Evidence
    from core import transcript as tr
    from ui.tab_urd import EvidencePanel
    tsc = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    panel = EvidencePanel()
    panel.set_document(win.tab_urd.doc, tsc)

    # 先看一個「全部查不到」的欄位 —— 提示應該出現
    panel.show_evidence([Evidence(source_id="T1", line_ref="L0016",
                                  quote="查不到", verified=False)])
    app.processEvents()
    check(not panel.hint.isHidden(), "全部查不到時有提示")

    # 再看一個佐證齊全的欄位 —— 提示必須消失
    panel.show_evidence([Evidence(source_id="T1", line_ref=tsc.lines[3].ref,
                                  quote=tsc.lines[3].text, verified=True)])
    app.processEvents()
    check(panel.hint.isHidden(),
          "**換到佐證齊全的欄位時，上一個欄位的警告要消失**",
          panel.hint.text()[:40])


def test_req_list_edit(win, app):
    """需求清單：日期欄就地編輯，其他欄跳到細節 —— 而且跳轉必須延後。

    2026-09-03 回報「requirement list 還是都不能編輯」。兩件事疊在一起：
    雙擊日期欄會先觸發跳轉，而跳轉會 `show_section()` 重建整個章節 ——
    等於在表格自己的滑鼠事件裡把它砍掉。實測直接讓行程結束
    （exit 5、沒有任何輸出），跟流程圖 `NodeItem` 是同一類問題。

    這裡不送真實滑鼠事件：這支工具的視窗是 `WA_DontShowOnScreen` 的，
    那種環境下的滑鼠事件本來就不可靠。改成驗分流邏輯 ＋ 編輯觸發，
    兩者合起來等價，而且是決定性的。
    """
    print("\n[需求清單的就地編輯]")
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QAbstractItemView
    from ui.tab_urd import RequirementTable

    win.tab_urd.show_section("req_list")
    app.processEvents()
    tables = win.tab_urd.findChildren(RequirementTable)
    check(bool(tables), "找得到需求清單")
    if not tables:
        return
    tb = tables[0]
    table = tb.tb

    check(bool(table.item(0, 3).flags() & Qt.ItemIsEditable),
          "完成日那一格可以編輯")
    check(not (table.item(0, 0).flags() & Qt.ItemIsEditable),
          "ID 那一格不能編輯（它是對外溝通的鍵）")
    trig = int(table.editTriggers())
    check(trig & int(QAbstractItemView.DoubleClicked),
          "雙擊是編輯觸發之一", str(trig))

    # 分流：日期欄不跳、其他欄跳（而且是延後的）
    jumped = []
    tb.row_activated.connect(lambda rid: jumped.append(rid))
    tb._on_double_click(0, 3)
    app.processEvents()
    check(not jumped, "**雙擊日期欄不會跳走**（跳走就編不到了）", str(jumped))
    before_sec = win.tab_urd.current
    tb._on_double_click(0, 1)
    check(win.tab_urd.current == before_sec,
          "雙擊其他欄時，跳轉不是當場送出的")
    # 觀察「章節有沒有換過去」而不是自己的 lambda：真正的接收端會
    # `show_section()` 重建章節，那會把這張表連同它的訊號一起銷毀，
    # 後面掛的 slot 因此不一定收得到。章節才是使用者看得到的結果。
    from PyQt5.QtTest import QTest
    for _ in range(6):
        app.processEvents()
        QTest.qWait(10)
    check(win.tab_urd.current == "req_detail",
          "**延後一輪之後才跳** —— 那時候表格已經處理完事件了",
          win.tab_urd.current)
    win.tab_urd.show_section("req_list")
    app.processEvents()
    tb = win.tab_urd.findChildren(RequirementTable)[0]
    table = tb.tb

    # 真的進得了編輯狀態
    ok = table.edit(table.model().index(0, 3),
                    QAbstractItemView.DoubleClicked, None)
    app.processEvents()
    check(ok and table.state() == QAbstractItemView.EditingState,
          "雙擊日期欄真的進入編輯狀態", "edit=%s state=%d"
          % (ok, int(table.state())))
    table.setState(QAbstractItemView.NoState)
    app.processEvents()

    # 改完要寫回 model 並發 changed
    fired = []
    tb.changed.connect(lambda: fired.append(1))
    table.item(0, 3).setText("2027-01-15")
    app.processEvents()
    check(tb.doc.requirements[0].expected_completion_date == "2027-01-15",
          "改完的日期寫回 model",
          tb.doc.requirements[0].expected_completion_date)
    check(bool(fired), "而且發出 changed（完整度統計與存檔標記才會更新）")


def test_requirement_scroll_alignment(win, app):
    """跳到某條需求，卡片標題要對齊 viewport 上緣，不是捲到「看得到就好」。

    2026-09-04 使用者回報：按 Requirement Detail 的「上一筆／下一筆」，
    跳轉之後畫面沒有對齊 REQ-03 的標題，停在片段中間。根因是
    `ensureWidgetVisible()` 只做最小捲動；改成直接算卡片在可捲動內容裡
    的絕對 Y 座標，讓標題貼齊上緣（留 `T.S3` 邊距）。
    """
    print("\n[需求卡片跳轉：對齊 viewport 上緣]")
    from PyQt5.QtCore import QPoint
    from ui import theme as T

    tab = win.tab_urd
    reqs = tab.doc.requirements
    if len(reqs) < 2:
        check(False, "測試資料至少要有兩條需求才驗得出跳轉", str(len(reqs)))
        return
    # 這支 fixture 建立的 win 從來沒有真的切到 Workbench 分頁（其他測試
    # 只驗 styleSheet 字串，不需要真的排版）。量卡片的實際像素位置需要
    # URD 分頁真的是目前顯示中的那一頁，不然量到的都是 Qt 沒排版過的
    # 預設尺寸（640x480）。同時縮小視窗高度，確保 6 條需求真的會超出
    # viewport、非捲不可——不然 mock 資料可能整份都放得下，捲軸的
    # maximum 是 0，任何 setValue() 都會被 Qt 夾成 0，驗不出對不對齊。
    from ui.app import PAGE_WORKBENCH
    win._goto(PAGE_WORKBENCH)
    win.tabs.setCurrentWidget(tab)
    win.resize(1440, 500)
    app.processEvents()
    tab.show_section("req_detail")
    app.processEvents()

    target = reqs[-1].id     # 最後一條，通常需要真的捲動才看得到
    tab._scroll_to_requirement(target)
    app.processEvents()

    card = tab._req_cards.get(target)
    check(card is not None, "找得到目標需求的卡片", target)
    if card is None:
        return
    expect = max(0, card.mapTo(tab.editor_holder, QPoint(0, 0)).y() - T.S3)
    got = tab.scroll.verticalScrollBar().value()
    # 卡片位置在呼叫當下量、捲動之後再量一次會因為自己剛捲動過而不同，
    # 所以這裡只驗證「捲動後的位置」與「呼叫當下算出的目標」一致──
    # 兩次呼叫都是同一個函式、同一個當下，兩者理論上要相等。
    check(got == expect, "**捲軸位置對齊卡片頂端（含邊距）**，不是隨便捲到看得到",
          "value=%d expect=%d" % (got, expect))

    # 負向控制：跳去清單第一條，捲軸位置應該明顯不同（不是每次都捲到
    # 同一個地方，證明真的是照目標卡片算的，不是巧合對上）
    tab._scroll_to_requirement(reqs[0].id)
    app.processEvents()
    got_first = tab.scroll.verticalScrollBar().value()
    check(got_first != got or got == 0,
          "**負向控制**：跳到不同需求，捲動位置不會是同一個值",
          "第一條=%d 最後一條=%d" % (got_first, got))


def test_source_bar(win, app):
    """每張欄位卡片都有左側色條，顏色代表**來源**。

    舊版只有需要注意的狀態才畫色條，其餘留白。使用者看到的是
    「有些有顏色有些沒有」，而 Inferred 的琥珀跟來源 pill 是同一個色，
    於是讀成「來源色」，然後問「那 Extracted 的綠色呢？」
    """
    print("\n[欄位左側色條 = 來源]")
    from core.schema import SECTIONS, SRC_INFERRED, SRC_MISSING
    from ui import theme as T
    from ui.tab_urd import FieldCard

    seen = {}
    for spec in SECTIONS:
        win.tab_urd.show_section(spec.key)
        app.processEvents()
        for c in win.tab_urd.findChildren(FieldCard):
            css = c.styleSheet()
            has_bar = "border-left:" in css.replace(" ", "")
            src = c.fld.source
            seen.setdefault(src, []).append(has_bar)
            if src == "extracted" and not c.doc.is_document_only(c.fld.evidence):
                if T.GREEN not in css:
                    check(False, "extracted 的色條是綠的", "%s / %s"
                          % (spec.key, c.spec.key))
                    return
            # 只有文件佐證的欄位畫的是靛色（§6.4），那是另一個類別 ——
            # extracted 分支本來就排除了它，inferred 分支漏了。
            # 2026-09-15 加上「宣稱 extracted 就要拿得出佐證」的守門之後，
            # nfr_availability 從 extracted 降級成 inferred，這個漏洞才浮出來。
            if (src == SRC_INFERRED and not c.doc.is_document_only(c.fld.evidence)
                    and T.AMBER_ACCENT not in css):
                check(False, "inferred 的色條是琥珀", "%s / %s"
                      % (spec.key, c.spec.key))
                return
    check(bool(seen), "掃到欄位卡片", str(list(seen)))
    check(all(all(v) for v in seen.values()),
          "**每一張卡片都有色條**（不再是有些有、有些沒有）", str(seen))
    check("extracted" in seen and SRC_INFERRED in seen,
          "這份測試資料同時有 extracted 與 inferred，才驗得到對比", str(list(seen)))


def test_score_denominator(win):
    """分數一定要帶滿分。"""
    print("\n[分數帶滿分]")
    from ui.tab_analysis import SUBSCORE_HELP, SUBSCORE_TITLE
    tab = win.tab_analysis
    vals = [b.val.text() for b in tab.bars.values()]
    check(all("/ 100" in v for v in vals), "四個子項都寫成 N / 100", str(vals))
    check(all(SUBSCORE_HELP.get(k) for k in SUBSCORE_TITLE),
          "每一項都有說明文字（ⓘ 才不會是個點了沒用的圖示）",
          str([k for k in SUBSCORE_TITLE if not SUBSCORE_HELP.get(k)]))
    # 2026-09-04 使用者連續回報兩次「ⓘ 沒有跳出說明文字」，第二次的原話是
    # 「hover 只出現一個問號」（那是上一版加的 WhatsThisCursor）。結論是
    # **不要只靠 hover**：tooltip 彈不彈、彈多久、在遠端桌面會不會被吃掉
    # 都不是我們控制得了的，截圖裡也看不到。所以現在 ⓘ 是一顆真的按鈕，
    # 點下去把說明就地展開。這裡驗的是那條可靠的路徑，不是 tooltip。
    # 2026-10-15：四顆 ⓘ 跟其他頁同一個元件（`InlineInfo`，標題後面的行內圖示），
    # 點了開小視窗 —— 不再是字型字元的按鈕、點了就地攤開。
    from ui.widgets.common import InlineInfo
    for k, b in tab.bars.items():
        check(isinstance(b.info, InlineInfo) and not b.info.isHidden(),
              "%s 的 ⓘ 是行內 ⓘ 而且看得到" % k, type(b.info).__name__)
        check(b.lb.receivers(b.lb.linkActivated) > 0,
              "%s 的 ⓘ 有接線（點了要真的有反應）" % k)
        check(not b.help_visible(), "%s 的說明預設收起" % k)
        b.lb.linkActivated.emit("urd-info")
        QApplication.processEvents()
        pop = getattr(b.lb, "_info_popup", None)
        check(b.help_visible() and pop is not None and SUBSCORE_HELP[k][:12] in pop._lb.text(),
              "**%s 點一下開說明小視窗**，不依賴 hover" % k,
              pop._lb.text()[:30] if pop is not None else "")
        if pop is not None:
            pop.close()
        check(not b.help_visible(), "%s 點外面（關掉）就收起來" % k)
        check(bool(b.bar.toolTip()),
              "%s 的 tooltip 仍然掛著（hover 有效的人多一條路）" % k)


def test_role_label(win, app):
    """Requirement Detail 的 Actors 改叫 Role。"""
    print("\n[Actors -> Role]")
    from PyQt5.QtWidgets import QLabel
    from export import render
    from ui.tab_urd import RequirementDetailCard
    win.tab_urd.show_section("req_detail")
    app.processEvents()
    cards = win.tab_urd.findChildren(RequirementDetailCard)
    if not cards:
        check(False, "有需求細節卡片")
        return
    texts = [lb.text() for lb in cards[0].findChildren(QLabel)]
    check("ROLE" in texts, "畫面上寫 ROLE", str([t for t in texts if t.isupper()][:6]))
    check("ACTORS" not in texts, "不再出現 ACTORS")
    md = render.to_markdown(win.tab_urd.doc)
    check("**Role**" in md and "**Actors**" not in md, "Markdown 也跟著改")
    # 使用者說「欄位名可以動，我直接重跑」，所以 2026-09-02 連 schema 一起改
    # 成 roles。但**舊的 .urdproj 仍然要讀得回來** —— 別名只有兩行，
    # 而讓人的舊檔案打不開是完全不成比例的代價。
    from core.schema import Requirement
    check(hasattr(cards[0].req, "roles") and not hasattr(cards[0].req, "actors"),
          "schema 的欄位名已經改成 roles")
    old_file = Requirement.from_dict({"id": "REQ-99", "actors": ["招募專員"]})
    check(old_file.roles == ["招募專員"],
          "**舊專案檔裡的 actors 仍然讀得回來**", str(old_file.roles))


def test_panel_labels(win):
    """側欄標題與切換按鈕必須是同一個詞。

    舊版標題寫 OUTLINE / EVIDENCE、按鈕寫「隱藏章節」/「隱藏佐證」，
    使用者要自己在腦中把兩者連起來才知道那顆按鈕管的是哪一欄
    （2026-09-02 回報「對不上、使用不直覺」）。
    """
    print("\n[側欄標題與按鈕用同一個詞]")
    from PyQt5.QtWidgets import QLabel
    texts = [w.text() for w in win.tab_urd.findChildren(QLabel)]
    btn_outline = win.tab_urd.summary.btn_outline.text()
    btn_ev = win.tab_urd.summary.btn_ev.text()
    check(any("章節" in t for t in texts),
          "章節欄的標題就叫「章節」", btn_outline)
    check("章節" in btn_outline, "按鈕也用「章節」", btn_outline)
    check("佐證" in btn_ev, "佐證欄的按鈕用「佐證」", btn_ev)
    check("OUTLINE" not in texts and "EVIDENCE" not in texts,
          "**畫面上不再出現與按鈕對不起來的 OUTLINE / EVIDENCE**")


def test_export_defaults(win):
    """三個附加選項預設都不勾。"""
    print("\n[Export 選項的預設值]")
    on = [k for k, c in win.tab_export.opts.items() if c.isChecked()]
    check(not on, "三個選項預設都不勾", "被勾起來的：%s" % on)


def test_urd_revert(project, app):
    """**URD 也要能退回 AI 的版本**（2026-10-14 使用者要求，同 Intake 的 Revert）。

    守六件事，全部不拋錯：
    1. 欄位：改了之後出現 Revert，按下去內容、來源標籤、狀態一起回來。
    2. 改回跟 AI 一模一樣的字，Edited 自己消失（Edited 由內容決定）。
    3. 需求：細節卡片改了標題，Revert 回得來；清單上改優先級也算。
    4. 快照存進 .urdproj，**不進 JSON 匯出**。
    5. 這個功能上線前就被改過的欄位**不給 Revert**（記下來的會是人寫的字）。
    6. 按鈕文字是英文 Revert（跟 Extracted／Inferred／Edited 同一組）。
    """
    print("\n[URD 的 Revert]")
    import copy as _copy
    import json as _json
    from core.schema import (FIELD_SPEC_BY_KEY, ST_AI_DRAFT, ST_EDITED, URDDocument)
    from ui.tab_urd import FieldCard, RequirementDetailCard
    doc = URDDocument.from_dict(_copy.deepcopy(project.doc.to_dict()))
    key = next(k for k, f in doc.fields.items()
               if FIELD_SPEC_BY_KEY.get(k) is not None
               and FIELD_SPEC_BY_KEY[k].kind == "text" and not f.is_empty()
               and f.status == ST_AI_DRAFT)
    fld = doc.fields[key]
    ai_val, ai_src = fld.value, fld.source
    card = FieldCard(FIELD_SPEC_BY_KEY[key], fld, doc=doc)
    check(card.btn_revert.isHidden() and card.btn_revert.text() == "Revert",
          "沒改過時不顯示；按鈕文字是英文 Revert", card.btn_revert.text())
    card.btn_edit.click()
    card._set_value("我自己重寫的內容")
    card.btn_edit.click()
    check(fld.status == ST_EDITED and not card.btn_revert.isHidden(),
          "改了 -> Edited，出現 Revert")
    card.btn_revert.click()
    check(fld.value == ai_val and fld.source == ai_src and fld.status == ST_AI_DRAFT
          and card.btn_revert.isHidden() and card.pill_edit.isHidden(),
          "**按 Revert -> 內容、來源、狀態一起回到 AI 版本**", fld.status)
    card.btn_edit.click()
    card._set_value("改一下")
    card._set_value(ai_val)
    card.btn_edit.click()
    check(fld.status == ST_AI_DRAFT and card.pill_edit.isHidden(),
          "改回跟 AI 一模一樣的字 -> 不是 Edited", fld.status)

    req = next(r for r in doc.requirements if r.status != ST_EDITED)
    ai_item, ai_status = req.item, req.status
    rc = RequirementDetailCard(req, doc=doc)
    rc.btn_edit.click()
    req.item = "改過的需求標題"
    rc._mark_edited()
    rc.btn_edit.click()
    check(not rc.btn_revert.isHidden(), "需求改了標題 -> 細節卡片出現 Revert")
    rc.btn_revert.click()
    check(req.item == ai_item and rc.lb_title.text() == ai_item
          and req.status == ai_status,
          "需求 Revert -> 標題回來、狀態回到改之前，卡片標題也跟著換",
          "%s / %s" % (req.item, req.status))
    doc.remember("req:" + req.id)
    req.priority = "Could Have"
    req.status = ST_EDITED
    check(doc.can_revert("req:" + req.id), "清單上改優先級也退得回去")

    d = doc.to_dict()
    check("originals" in d and "originals" not in _json.loads(doc.to_json()),
          "**快照存進專案檔，不進 JSON 匯出**")
    back = URDDocument.from_dict(d)
    check(back.can_revert("req:" + req.id), "存檔再讀回來仍然退得回去")

    other = next(k for k, f in doc.fields.items() if k != key and not f.is_empty())
    doc.fields[other].status = ST_EDITED
    doc.remember("field:" + other)
    check("field:" + other not in doc.originals,
          "**已經是 Edited 的舊欄位不記快照**（記下來的是人寫的字，Revert 會說謊）")

    # 負向控制：不記快照時，改了也沒有 Revert —— 第一條會叫。
    orig = URDDocument.remember
    URDDocument.remember = lambda self, key: None
    try:
        d2 = URDDocument.from_dict(_copy.deepcopy(project.doc.to_dict()))
        c2 = FieldCard(FIELD_SPEC_BY_KEY[key], d2.fields[key], doc=d2)
        c2.btn_edit.click(); c2._set_value("x"); c2.btn_edit.click()
        broken = c2.btn_revert.isHidden()
    finally:
        URDDocument.remember = orig
    check(broken, "負向控制：不記 AI 版本時就沒有 Revert（檢查量得到）")


def test_export_panel(win, app):
    """**左欄是匯出控制面板，不是設定說明書**（2026-10-14 UI/UX 審查）。

    守五件事，全部不拋錯：
    1. 每份文件的格式排成**一列**（分段按鈕），不是兩列的格線。
    2. 選項的長說明**不在畫面上**（在 tooltip），左欄沒有大段灰字。
    3. URD 的進階選項預設收起，但**收起來時有一行摘要講出現在的狀態** ——
       收起來的設定不可以變成藏起來的設定（匯出的是哪個語言要看得到）。
    4. 交接註記變灰時講得出為什麼（只有那時候才出現）。
    5. 匯出鈕不在捲動區裡：不管左欄多長，它永遠看得到。
    """
    print("\n[Export 左欄是控制面板]")
    from PyQt5.QtWidgets import QLabel, QScrollArea
    from ui.w_export import options
    ex = win.tab_export
    win.tabs.setCurrentWidget(ex)
    app.processEvents()
    for doc in ("urd", "intake"):
        ys = {b.mapTo(ex, b.rect().topLeft()).y() for b in ex.fmt.get(doc, {}).values()}
        check(len(ys) <= 1, "%s 的格式排成一列" % doc, str(sorted(ys)))
        check(all(b.objectName() == "Segment" for b in ex.fmt.get(doc, {}).values()),
              "%s 的格式是分段按鈕" % doc)
    check(ex.adv.isHidden(), "URD 的進階選項預設收起")
    shown = [lb.text() for lb in ex.findChildren(QLabel) if lb.isVisibleTo(ex)]
    descs = [d for _k, _n, d, _df in options()]
    check(not [d for d in descs if d in shown],
          "選項的長說明不印在畫面上", str([d for d in descs if d in shown]))
    check(all(ex.opts[k].toolTip() == d for k, _n, d, _df in options()),
          "說明在 tooltip 裡（hover 拿得到）")
    s0 = ex.lb_adv.text()
    check(not ex.lb_adv.isHidden() and "原文" in s0, "收起來時有摘要，講得出匯出的是原文", s0)
    urd_block = ex._blocks["urd"]
    check(not urd_block.isAncestorOf(ex.adv) and not urd_block.isAncestorOf(ex.btn_adv),
          "**文件卡片只剩勾選、名稱與格式**（進階選項在第 ② 段，不在卡片裡）")
    check(not ex.btn_adv.icon().isNull(), "進階選項的箭頭是畫出來的圖示")
    ex.checks["intake"].setChecked(True) if not ex._blocks["intake"].isHidden() else None
    # 2026-10-15：匯出鈕上方不再重複「文件／格式」（上面看得到、按鈕寫了檔案數），
    # 只留存到哪＋有事才出現的警告。檔案數要跟著勾選走。
    keys = [l.text() for l in ex._sum.parentWidget().findChildren(QLabel)
            if ex._sum.indexOf(l) >= 0]
    check("文件" not in keys and "格式" not in keys and "存到" in keys,
          "**匯出鈕上方沒有重複的文件／格式**，只留存到哪", str(keys))
    n0 = ex.file_count()
    ex.fmt["urd"]["pdf"].setChecked(True)
    check(ex.file_count() == n0 + 1 and ("%d" % (n0 + 1)) in ex.btn.text(),
          "多勾一種格式，按鈕上的檔案數跟著加一", ex.btn.text())
    ex.fmt["urd"]["pdf"].setChecked(False)
    ex.opts["evidence"].setChecked(True)
    check(ex.lb_adv.text() != s0 and "1" in ex.lb_adv.text(),
          "**勾了附加內容，摘要跟著變**（收起來也看得到）", ex.lb_adv.text())
    ex.opts["evidence"].setChecked(False)
    ex.set_advanced(True)
    check(not ex.adv.isHidden() and ex.lb_adv.isHidden(),
          "展開之後摘要收起（箭頭換成向下）")
    md = ex.fmt["urd"]["md"]
    md.setChecked(False)
    # 2026-10-14 回報：灰掉的勾選框讀起來像「預設勾著、不能取消」。
    # 沒勾 MD 時整個選項不出現，勾了才出現、而且可以勾也可以取消。
    check(ex.opts["handoff"].isHidden(), "沒勾 MD 時，交接註記選項不出現（不是變灰）")
    md.setChecked(True)
    check(not ex.opts["handoff"].isHidden() and ex.opts["handoff"].isEnabled()
          and not ex.opts["handoff"].isChecked(),
          "勾了 MD 才出現，預設不勾、可以操作")
    md.setChecked(False)
    ex.set_advanced(False)

    def in_scroll(w):
        return any(sa.isAncestorOf(w) for sa in ex.findChildren(QScrollArea))
    check(in_scroll(ex.checks["urd"]), "（量尺本身：卡片裡的勾選框確實在捲動區裡）")
    check(not in_scroll(ex.btn), "**匯出鈕不在捲動區裡**，永遠看得到")


def test_export_documents(win):
    """Export 頁的主軸是**文件**，格式是每份文件自己的屬性（2026-09-22）。

    以前 FORMAT 那張清單混了 URD 的五種格式與追問表、Intake Form 兩份獨立
    文件，於是它們放在哪裡都不對；PRD 交接註記勾了卻沒勾 Markdown 時什麼都
    不會發生；按鈕只寫「Export」，勾完不知道會拿到幾個檔案。
    """
    print("\n[Export：先選文件，再選格式]")
    from export.render import LBL
    ex = win.tab_export
    check(ex.checks["urd"].isChecked(), "URD 預設勾起來")
    check([k for k, b in ex.fmt["urd"].items() if b.isChecked()] == ["docx"],
          "URD 預設只出 DOCX")
    check(not ex.checks["qa"].isChecked(), "有訪談時追問表預設不勾")
    check(ex.opts["handoff"].isHidden(),
          "**沒勾 Markdown 時 PRD 交接註記不出現**（以前勾了也不會有任何效果）")
    ex.fmt["urd"]["md"].setChecked(True)
    check(not ex.opts["handoff"].isHidden(), "勾了 Markdown 就選得到")
    check(ex.file_count() == 2 and "2" in ex.btn.text(),
          "按鈕寫出會產生幾個檔案", ex.btn.text())
    ex.fmt["urd"]["md"].setChecked(False)
    ex.fmt["urd"]["docx"].setChecked(False)
    check(ex.fmt["urd"]["docx"].isChecked(),
          "最後一個格式取消不掉（勾了文件卻零個檔案，按下去什麼都不會發生）")
    ex.checks["qa"].setChecked(True)
    check(ex._pv == "qa" and LBL(ex.project.doc, "qa_title") in ex.preview.toPlainText(),
          "勾了追問表，右邊預覽就換成追問表", ex._pv)
    check(ex.file_count() == 2, "追問表只有 Word 一種，算一個檔案", str(ex.file_count()))
    ex.checks["urd"].setChecked(False)
    ex.checks["qa"].setChecked(False)
    check(not ex.btn.isEnabled(), "什麼都沒勾時匯出鈕停用", ex.btn.text())
    ex.checks["urd"].setChecked(True)
    ex._focus("urd")


def test_processing_reset_restores_everything(app):
    """**Processing 頁的兩個終態之後，`reset()` 必須逐項回到初始值。**

    這是一條**通則檢查**，不是針對某一個欄位：做法是把 `reset()` 之後的
    狀態整組拍下來當基準，跑完 `set_failed()` / `set_ready()` 再 `reset()`，
    然後比對每一項。任何人日後在終態裡多動一個東西卻忘了還原，這裡就會叫。

    2026-09-18 使用者實際踩到的版本：跑到一半按 Cancel、回到 Upload、
    重新開始之後，**按鈕還寫著「回到 Upload」、副標還停在「已取消」**——
    也就是畫面同時在說「已取消」和「正在分析」，而那顆按鈕的文字跟它按下
    去的行為（送出取消）對不上。根因是 `reset()` 當時只還原了可見性。

    這一類 bug 不拋錯、離屏截圖也看不出來（那邊沒有字型），只能靠這種
    「狀態機回得去嗎」的檢查攔。
    """
    print("\n[Processing：終態之後 reset 要完全回得去]")
    from ui.w_processing import ProcessingPage
    page = ProcessingPage()

    def snapshot():
        return {
            "cancel_text": page.btn_cancel.text(),
            "cancel_visible": page.btn_cancel.isVisible(),
            "open_visible": page.btn_open.isVisible(),
            "feedback_visible": page.btn_fb.isVisible(),
            "title": page.h_title.text(),
            "title_style": page.h_title.styleSheet(),
            "subtitle": page.h_sub.text(),
            "status": page.status.text(),
        }

    page.reset()
    app.processEvents()
    base = snapshot()
    check(base["cancel_text"] == ProcessingPage.CANCEL_TEXT,
          "基準：按鈕是 Cancel", base["cancel_text"])

    page.set_failed("已取消")
    page.set_feedback_code("- | 2026-01-01.1 | fail@Extract | S1 | -")
    app.processEvents()
    hurt = snapshot()
    check(hurt != base, "前提：set_failed 真的改變了畫面（不然這條沒有意義）")
    page.reset()
    app.processEvents()
    after = snapshot()
    for k in base:
        check(after[k] == base[k],
              "set_failed -> reset 之後 %s 回到初始值" % k,
              "%r != %r" % (after[k], base[k]))

    page.set_ready()
    app.processEvents()
    page.reset()
    app.processEvents()
    after2 = snapshot()
    for k in base:
        check(after2[k] == base[k],
              "set_ready -> reset 之後 %s 回到初始值" % k,
              "%r != %r" % (after2[k], base[k]))

    # 負向控制：把還原按鈕文字那一行拿掉，確認這條檢查真的會抓到。
    orig = ProcessingPage.reset

    def half_reset(self, want_intake=False):
        orig(self, want_intake)
        self.btn_cancel.setText("回到 Upload")           # 模擬「忘了還原」
    ProcessingPage.reset = half_reset
    try:
        page.set_failed("x")
        page.reset()
        app.processEvents()
        broken = snapshot()
    finally:
        ProcessingPage.reset = orig
    check(broken["cancel_text"] != base["cancel_text"],
          "負向控制：忘了還原按鈕文字時，這條檢查真的會抓到")
    page.reset()


def test_feedback_code(win, project, app):
    """**回饋代碼：工具自己知道的事，不要叫使用者手填。**

    UAT 的使用回饋表單原本要使用者每次手填版本、素材情境、輸出語言，
    手填的版本最容易錯，而對不回版本的回報工程師沒辦法處理。現在由
    `core/feedback.py` 組成一行，Export 頁一鍵複製。

    守四件事，全部不拋錯：
    1. **段數永遠是五、順序固定**。分流 Excel 用欄位位置拆，少一段整排錯位。
    2. **情境代碼要對**。只有參考資料的執行若被標成 S1，那一組回饋會跟
       「有訪談」的混在一起看 —— 正好是最需要分開看的那一組。
    3. **不含會議內容**。它要被貼進記名表單，而表單明寫不收 URD 內文。
    4. 按鈕真的把代碼放進剪貼簿。
    """
    print("\n[回饋代碼]")
    from core import feedback
    from core.version import BUILD

    code = win.tab_export.feedback_code()
    f = feedback.parse(code)
    parts = [x.strip() for x in code.split("|")]
    check(len(parts) == len(feedback.FIELDS) == 6, "代碼固定六段", code)
    # 2026-10-15 使用者：照閱讀順序排 —— 哪一份 → 哪一版 → 結果 → 素材 → 去哪裡查。
    check(parts[0] == project.doc.meta.urd_id and parts[0].startswith("URD-")
          and parts[1] == BUILD and parts[2] == "ok",
          "**順序：URD 編號 → 版本 → 結果 → 情境 → runs → 耗時**", code)
    check(f["scenario"] == "S1", "單份逐字稿 -> S1（中文輸出不寫語言）", f["scenario"])
    check(f["run"] not in ("", "-"), "帶著 runs 資料夾名稱", f["run"])
    # 2026-10-16 使用者：耗時加回來（UAT 的總工時要用），接在最後面；需求數仍然不放。
    check(re.fullmatch(r"\d+min", parts[5]) is not None and "REQ" not in code,
          "**耗時接在最後一段**（例：18min），沒有需求數", code)
    check(feedback.parse("URD-1 | 2026-10-15.6 | ok | S1 | 20261015_143200")["minutes"] == "-"
          and feedback.parse("URD-1 | 2026-10-15.6 | ok | S1 | 20261015_143200")["run"]
          == "20261015_143200", "10/15–10/16 的五段代碼照樣拆得開（耗時補 -）")
    check(feedback.parse(feedback.build(kinds=["interview"], output_lang="en"))["scenario"]
          == "S1+en", "輸出語言不是中文時才出現，接在情境後面")
    old = "2026-10-13.1 | S1 | zh-TW | 20261013_143200 | 18min | 12REQ | ok"
    of = feedback.parse(old)
    check(of["outcome"] == "ok" and of["urd"] == "-" and of["version"] == "2026-10-13.1"
          and of["run"] == "20261013_143200"
          and of["minutes"] == "18min",
          "舊的七段代碼照樣拆得開（換算成新欄位）", str(of))
    old8 = old + " | URD-11112222"
    check(feedback.parse(old8)["urd"] == "URD-11112222", "舊的八段代碼帶得出 URD 編號")
    check(feedback.parse("2026-10-13.1 | S2 | en | r | 3min | 1REQ | ok")["scenario"] == "S2+en",
          "舊代碼裡的英文輸出也換算成新的寫法")
    title = project.doc.meta.title
    check(title and title not in code, "代碼不含專案名稱（會議內容）", code)

    cases = [
        (["document"], False, "S3"),
        (["interview", "interview", "document"], False, "S2+S4"),
        (["interview", "qa"], True, "S1+S5+S6"),
        (["qa"], False, "S5"),
        (["interview", "req_doc"], False, "S1+S4"),
    ]
    for kinds, intake, want in cases:
        got = "+".join(feedback.scenario_codes(kinds, intake))
        check(got == want, "情境 %s%s -> %s" % (kinds, "+intake" if intake else "", want), got)

    check(len(feedback.build(kinds=[], run_dir="").split("|")) == len(feedback.FIELDS),
          "什麼都拿不到時仍然是六段（寫 -）")
    check(len(feedback.build(kinds=["interview"], outcome="fail@a|b").split("|"))
          == len(feedback.FIELDS),
          "段落裡有 | 也不會多拆一段")

    # 失敗路徑：還沒有 Project，只有 worker。它的 output_lang 是 Language 物件，
    # 曾經整個 repr 被塞進第三段。
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    att = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    att.kind = "document"
    wk = PipelineWorker(Meta(title="x"), t, MockProvider(delay=0),
                        attachments=[att], want_intake=True)
    fc = feedback.from_worker(wk, "Extract")
    ff = feedback.parse(fc)
    check(len(fc.split("|")) == len(feedback.FIELDS), "失敗時的代碼也是六段", fc)
    check(ff["urd"] == wk.meta.urd_id, "失敗時也帶得出 URD 編號", ff["urd"])
    check("Language" not in fc and "<" not in fc, "失敗時的輸出語言是代碼，不是物件", fc)
    check(ff["scenario"] == "S1+S4+S6", "失敗時的情境從 worker 的輸入判定", ff["scenario"])
    check(ff["outcome"] == "fail@Extract", "失敗時標出停在哪一步", fc)

    app.clipboard().setText("")
    # 設定了表單網址時這顆鈕也會開瀏覽器；驗收不可以真的開。
    from ui import w_export
    orig_open = w_export._open_external
    w_export._open_external = lambda u: True
    try:
        win.tab_export.btn_fb.click()
        app.processEvents()
    finally:
        w_export._open_external = orig_open
    check(app.clipboard().text() == code, "按下複製鈕，剪貼簿裡就是那一行",
          app.clipboard().text())
    # 2026-10-15 使用者：按下去之後那一塊字太多。**回饋出現在按的地方**：按鈕
    # 自己變成「已複製」兩秒，不另外冒一行狀態字、也不疊 toast。
    # 使用者仍然看得到自己要貼的是什麼 —— 在那顆按鈕的 tooltip 裡。
    st = win.tab_export.status
    fb = win.tab_export.btn_fb
    check(fb.text() == "已複製" and not fb.icon().isNull(),
          "**按鈕自己說「已複製」並帶一個勾**", fb.text())
    check(not st.text() and code not in st.text(),
          "**沒有另外一行狀態字**（同一件事不講兩次）", st.text())
    check(code in fb.toolTip(), "tooltip 看得到複製了什麼（使用者有權在貼之前看到內容）")
    win.tab_export._fb_timer.timeout.emit()
    check(fb.text() == "複製回饋代碼" and fb.icon().isNull(), "兩秒後變回原本的樣子")

    # 負向控制：情境判斷退化成「永遠是 S1」時，只有參考資料那一組要叫。
    orig = feedback.scenario_codes
    feedback.scenario_codes = lambda kinds, intake=False: ["S1"]
    try:
        bad = feedback.parse(feedback.build(kinds=["document"]))["scenario"]
    finally:
        feedback.scenario_codes = orig
    check(bad != "S3", "負向控制：情境判斷壞掉時，S3 那一條檢查真的會抓到")


def test_feedback_forms(win, app):
    """**按鈕直接帶到 UAT 表單：複製代碼＋開表單一次做完。**

    守四件事，全部不拋錯：
    1. A／B 不可以接反。使用回饋開到問題回報，那一批回應全部進錯表單。
    2. 開表單之前代碼已經在剪貼簿裡 —— 第一題要貼的就是它。
    3. 設定檔沒有網址時退回「只複製」，回報問題的按鈕不出現（不是灰掉）。
    4. 只收 https://，設定檔寫壞時不開一個看不懂的東西。
    """
    print("\n[回饋表單按鈕]")
    from core import feedback
    from ui import w_export, w_processing

    url_a = feedback.form_url(feedback.FORM_USAGE)
    url_b = feedback.form_url(feedback.FORM_ISSUE)
    check(url_a.startswith("https://") and url_b.startswith("https://") and url_a != url_b,
          "設定檔裡有兩份不同的表單網址", "%s / %s" % (url_a, url_b))

    opened = []
    orig_e, orig_p = w_export._open_external, w_processing._open_external
    w_export._open_external = lambda u: opened.append(u) or True
    w_processing._open_external = lambda u: opened.append(u) or True
    page = win.tab_export
    try:
        page._sync_feedback_buttons()
        code = page.feedback_code()
        # 單獨的「複製回饋代碼」一定要在，而且只複製、不開表單
        # （2026-10-13 使用者回報：改成開表單之後，表單已經開著的人反而拿不到代碼）。
        check(not page.btn_fb.isHidden() and not page.btn_usage.isHidden(),
              "有表單網址時，「複製回饋代碼」與「填使用回饋」兩顆都在")
        app.clipboard().setText("")
        n = len(opened)
        page.btn_fb.click(); app.processEvents()
        check(len(opened) == n and app.clipboard().text() == code,
              "「複製回饋代碼」只複製，不開表單")
        app.clipboard().setText("")
        page.btn_usage.click(); app.processEvents()
        check(opened[-1:] == [url_a], "「填使用回饋」開的是表單 A", str(opened))
        check(app.clipboard().text() == code, "開表單時代碼已經在剪貼簿裡")
        check(not page.btn_issue.isHidden(), "有表單 B 網址時，Export 頁有「回報問題」")
        page.btn_issue.click(); app.processEvents()
        check(opened[-1:] == [url_b], "「回報問題」開的是表單 B", str(opened))

        pp = win.processing
        pp.set_feedback_code("- | 2026-01-01.1 | fail@Extract | S1 | -")
        check(not pp.btn_fb.isHidden() and not pp.btn_issue.isHidden(),
              "失敗時「複製回饋代碼」與「回報問題」兩顆都在")
        app.clipboard().setText("")
        n = len(opened)
        pp.btn_fb.click(); app.processEvents()
        check(len(opened) == n, "失敗時的「複製回饋代碼」只複製，不開表單")
        app.clipboard().setText("")
        pp.btn_issue.click(); app.processEvents()
        check(opened[-1:] == [url_b], "失敗時的「回報問題」開的是表單 B", str(opened))
        check(feedback.parse(app.clipboard().text())["outcome"] == "fail@Extract", "失敗時代碼也先複製了")
        pp.reset()
        check(pp.btn_issue.isHidden(), "reset 之後「回報問題」也收起來")

        # 沒有網址：退回只複製，回報問題的按鈕不出現。
        orig_url = feedback.form_url
        feedback.form_url = lambda kind: ""
        try:
            page._sync_feedback_buttons()
            check(page.btn_usage.isHidden() and page.btn_issue.isHidden(),
                  "設定檔沒有網址時，開表單的兩顆按鈕都不出現")
            check(not page.btn_fb.isHidden(), "沒有網址時「複製回饋代碼」照樣在")
        finally:
            feedback.form_url = orig_url
            page._sync_feedback_buttons()

        # 設定檔寫壞（不是 https）就當作沒有。
        import json, tempfile
        from core import project as proj
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "config"))
        with open(os.path.join(d, "config", feedback.FORMS_FILE), "w", encoding="utf-8") as f:
            json.dump({"usage": "javascript:alert(1)", "issue": "http://x"}, f)
        orig_rd = proj.resource_dir
        proj.resource_dir = lambda: d
        try:
            check(feedback.form_url(feedback.FORM_USAGE) == "" and feedback.form_url(feedback.FORM_ISSUE) == "",
                  "不是 https:// 的網址一律不收")
        finally:
            proj.resource_dir = orig_rd

        # 負向控制：A／B 接反時，第一條要叫。
        orig_url = feedback.form_url
        feedback.form_url = lambda kind: orig_url(feedback.FORM_ISSUE if kind == feedback.FORM_USAGE
                                                  else feedback.FORM_USAGE)
        try:
            page.btn_usage.click(); app.processEvents()
            check(opened[-1] != url_a, "負向控制：表單接反時，「開的是表單 A」那一條真的會抓到")
        finally:
            feedback.form_url = orig_url
    finally:
        w_export._open_external, w_processing._open_external = orig_e, orig_p


def test_cancel_message_is_translatable(app):
    """「已取消」會顯示在畫面上，所以它必須走 `tr()`。

    `ai/engine.py` 的通則是「log 與例外訊息不走 `ui_text()`」—— 那是對的，
    因為讀它們的是我們，翻了反而對不回原始碼。但 `failed` 這個 signal 的
    內容會被 `set_failed()` 直接放進副標，所以它是**介面字串**。
    使用者 2026-09-18 在英文介面下看到中文的「已取消」。
    """
    print("\n[取消訊息要能翻譯]")
    src = open(os.path.join(ROOT, "ai", "engine.py"), encoding="utf-8").read()
    check('self.failed.emit(ui_text("已取消"))' in src,
          "**InterruptedError 的訊息走 ui_text()**（它會顯示在副標上）")
    check('self.failed.emit("已取消")' not in src,
          "負向控制：沒有留下沒包 tr 的舊寫法")
    import json
    with open(os.path.join(ROOT, "config", "i18n", "en.json"), encoding="utf-8") as f:
        en = json.load(f)
    check("已取消" in en, "而且英文翻譯檔裡有這一條", str("已取消" in en))


def test_upload_required(app):
    """Upload 頁：Start Analysis 按不下去的時候，畫面要說得出還差什麼。

    2026-10-20 使用者回報：按鈕灰掉但沒有任何解釋，猜不到是 Requestor Name 沒填。
    負向控制：`_refresh()` 不更新 need_hint（或 missing_items 回空）時，這裡會叫。
    """
    print("\n[Upload 頁的必填提示]")
    from ui.w_upload import UploadPage
    page = UploadPage()
    page.show()
    app.processEvents()

    check("*" in page.lb_name.text(), "Requestor Name 標了必填星號")
    check(not page.btn_start.isEnabled(), "什麼都沒填時按不下去")
    hint = page.need_hint.text()
    check(not page.need_hint.isHidden() and "Requestor Name" in hint and "逐字稿" in hint,
          "一打開就說得出兩件還差的事", repr(hint))
    check(page.btn_start.toolTip() == hint, "灰掉的按鈕滑過去也看得到原因")
    check(not page.in_name.property("missing"),
          "什麼都還沒做時名字不畫紅框（一打開就整片紅會像是出錯）")

    page._load_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    app.processEvents()
    hint = page.need_hint.text()
    check(not page.btn_start.isEnabled() and "Requestor Name" in hint and "逐字稿" not in hint,
          "放了逐字稿、沒填名字：只剩名字一項", repr(hint))
    check(bool(page.in_name.property("missing")), "這時候名字畫紅框")

    page.in_name.setText("陳彥廷")
    app.processEvents()
    check(page.btn_start.isEnabled(), "都填好就按得下去")
    check(page.need_hint.isHidden() and not page.btn_start.toolTip(), "提示與 tooltip 一起消失")
    check(not page.in_name.property("missing"), "紅框也消失")
    page.close()


def test_filename(project):
    """檔名要讓人在檔案總管裡認得出來。"""
    print("\n[專案檔的檔名]")
    name = project.default_filename()
    check(name.startswith("URD_"), "以 URD_ 開頭", name)
    check(name.endswith(".urdproj"), "副檔名正確", name)
    parts = name[:-len(".urdproj")].split("_")
    check(len(parts) >= 3 and parts[1].isdigit() and len(parts[1]) == 8,
          "第二段是 8 位數日期", name)
    check(project.doc.meta.title.split()[0] in name,
          "**檔名裡看得到專案名稱**（舊版只有一串識別碼）", name)

    from core.project import safe_filename
    bad = safe_filename('a/b:c*d?e"f<g>h|i')
    check(not any(ch in bad for ch in '\\/:*?"<>|'),
          "Windows 不允許的字元都被拿掉", bad)

    # 2026-09-04 使用者回報：匯出的檔名（.html/.md/.docx/.pdf…）跟
    # `.urdproj` 走的是兩套規則——存檔那條路徑 2026-09-02 就修過（改成
    # `URD_日期_專案名稱`），匯出那條路徑當時漏掉了，還在用
    # `doc.meta.urd_id` 這種內部識別碼。兩者現在共用同一個
    # `core.project.readable_stem()`，這裡驗它們產出同一種檔名骨架。
    from core.project import readable_stem
    stem = readable_stem(project.doc.meta)
    check(stem == name[:-len(".urdproj")],
          "**匯出檔名跟 .urdproj 是同一套規則**（readable_stem 共用）",
          "%s vs %s" % (stem, name))
    check(not stem.startswith("URD-"),
          "**負向控制**：不會是內部識別碼那種帶連字號的格式", stem)


def _primary_colors(app):
    """每一顆看得到的 Primary 按鈕，取樣它左側內距的底色。回傳 [(頁, 文字, 顏色)]。"""
    from PyQt5.QtCore import QPoint, QRect
    from PyQt5.QtWidgets import QPushButton, QScrollArea
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    from ui.app import PAGE_WORKBENCH, build_window
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="x"), t, MockProvider(delay=0), want_intake=True)
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.run()
    win = build_window("mock", project=box["p"], page=PAGE_WORKBENCH)
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(1440, 900)
    win.show()
    out = []
    for i in range(win.tabs.count()):
        page = win.tabs.widget(i)
        win.tabs.setCurrentWidget(page)
        for _ in range(4):
            app.processEvents()
        for b in page.findChildren(QPushButton, "Primary"):
            if not b.isVisibleTo(page):
                continue
            for sa in page.findChildren(QScrollArea):
                if sa.isAncestorOf(b):
                    sa.ensureWidgetVisible(b)
            for _ in range(3):
                app.processEvents()
            img = win.grab(QRect(b.mapTo(win, QPoint(0, 0)), b.size())).toImage()
            out.append((win.tabs.tabText(i), b.text(),
                        img.pixelColor(6, img.height() // 2).name().upper()))
    win.close()
    return out


def _intake_card_color(app):
    from PyQt5.QtCore import QPoint, QRect
    from core.intake import IntakeForm
    from ui.tab_intake import IntakeTab
    t = IntakeTab()
    t.setAttribute(Qt.WA_DontShowOnScreen, True)
    t.resize(1400, 900)
    t.show()
    t.set_form(IntakeForm.blank())
    for _ in range(4):
        app.processEvents()
    f = t.card_bg
    img = t.grab(QRect(f.mapTo(t, QPoint(0, 0)), f.size())).toImage()
    c = img.pixelColor(f.width() // 2, f.height() - 6).name().upper()
    t.close()
    return c


def test_info_dots(win, app):
    """**說明文字收成 ⓘ**（2026-10-14 使用者：「除了讀 URD 還要讀工具的手冊，有點累」）。

    守三件事：
    1. ⓘ 滑鼠移上去有說明（tooltip），**點一下也會出現** —— 2026-09-04 回報過
       兩次 hover 的說明在使用者那台不跳出來。
    2. URD 每一欄的說明不再是一行灰字，而是標題旁的 ⓘ（內容一字不少）。
    3. 沒有說明的地方不放一顆空的 ⓘ。
    """
    print("\n[說明收成 ⓘ]")
    from PyQt5.QtCore import QPoint
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtCore import QEvent
    from PyQt5.QtWidgets import QLabel, QToolTip
    from core.schema import FIELD_SPEC_BY_KEY
    from ui.tab_urd import FieldCard
    from ui.widgets.common import InfoDot
    d = InfoDot("這是一段說明")
    d.setAttribute(Qt.WA_DontShowOnScreen, True)
    d.show()
    check(d.toolTip() == "這是一段說明", "滑鼠移上去有說明")
    ev = QMouseEvent(QEvent.MouseButtonRelease, QPoint(4, 4), Qt.LeftButton,
                     Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(d, ev)
    app.processEvents()
    pop = getattr(d, "_info_popup", None)
    check(pop is not None and pop.isVisible() and pop._lb.text() == "這是一段說明",
          "**點一下就開一個小視窗**（不是 QToolTip —— 使用者那台的 tooltip 不可靠）")
    if pop is not None:
        pop.close()
    check(InfoDot("").isHidden(), "沒有說明時不放一顆空的 ⓘ")
    d.close()

    doc = win.project.doc
    key = next(k for k, s in FIELD_SPEC_BY_KEY.items() if s.hint and k in doc.fields)
    card = FieldCard(FIELD_SPEC_BY_KEY[key], doc.fields[key], doc=doc)
    from core.i18n import tr
    hint = tr(FIELD_SPEC_BY_KEY[key].hint)
    from ui.widgets.common import info_of
    labels = [l.text() for l in card.findChildren(QLabel)]
    dots = [info_of(l).text() for l in card.findChildren(QLabel) if info_of(l) is not None]
    check(hint not in labels and hint in dots,
          "URD 欄位說明是標題後面的 ⓘ，不是一行灰字", key)
    card.close()


def test_card_surface(app):
    """**閱讀欄裡的卡片是白底**（2026-10-14 使用者回報 Intake「每個區塊的白底不見了」）。

    根因跟 Primary 按鈕看不到字同一類：容器上的「透明」（widget 層級樣式表）
    蓋過全域 QSS 的 `QFrame#Card`。不拋錯，卡片只剩框線、底色跟頁面一樣。
    """
    print("\n[卡片的白底]")
    from ui import theme as T
    got = _intake_card_color(app)
    check(got == T.SURFACE.upper(), "Intake 的卡片是白底", got)
    orig = T.card_qss
    T.card_qss = lambda: ""
    try:
        bad = _intake_card_color(app)
    finally:
        T.card_qss = orig
    check(bad != T.SURFACE.upper(), "負向控制：閱讀欄不補宣告卡片規則時，真的量得到底色不對", bad)


def test_primary_visible(app):
    """**Primary 按鈕真的畫成藍底白字**（2026-10-14 使用者回報：Intake 右下角
    的按鈕看不到文字）。

    根因：Qt 的 widget 層級樣式表蓋過全域 QSS，`reading_column()` 那句「透明」
    把按鈕的底色一起變透明 —— 白字疊在白底上。不拋錯，objectName 也是對的，
    所以 `test_button_tiers` 照樣通過。這裡直接取樣畫出來的顏色。
    """
    print("\n[Primary 按鈕看得到]")
    from ui import theme as T
    # 2026-10-14 起 Primary 是同色系的上下漸層，取樣點落在中間 —— 不再比對
    # 某一個精確的色碼，而是「這是主色藍，不是底色」：藍色通道明顯高於紅色、
    # 而且夠深（白底上的白字要讀得到）。按鈕變透明時取到的是近白的底色，會叫。
    def is_primary(hexc):
        r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
        return b - r > 120 and (r + g + b) / 3 < 150

    got = _primary_colors(app)
    pages = {pg for pg, _t, _c in got}
    # AI Analysis 的 Primary（建議下一步）2026-10-15 拿掉了；閱讀欄裡還有 Primary 的
    # 是 Intake 與 Export。
    check(len(got) >= 2 and "Intake Form" in pages and "Export" in pages,
          "量得到 Intake 與 Export 頁的 Primary（閱讀欄裡的那幾顆）", str(got))
    bad = [(pg, c) for pg, _t, c in got if not is_primary(c)]
    check(not bad, "每一顆 Primary 的底色都是 Primary 藍", str(bad))

    # 負向控制：閱讀欄不再補宣告 Primary 的規則 -> 按鈕變透明，上面那條會叫。
    from ui.widgets import common
    orig = T.primary_button_qss
    T.primary_button_qss = lambda: ""
    try:
        got2 = _primary_colors(app)
    finally:
        T.primary_button_qss = orig
    check(any(not is_primary(c) for _p, _t, c in got2),
          "負向控制：拿掉補宣告時真的量得到底色不對（%s）" % common.__name__,
          str(got2))


def main() -> int:
    app = QApplication(sys.argv[:1])
    # **要跟 main.py 一樣打扮。** 這支以前只建了 QApplication 就開始量東西，
    # 於是量到的是「沒有套用全域 QSS 的 Qt 預設外觀」—— Pill 沒有它的
    # padding 與字級，按鈕高度全都不是使用者看到的那個數字。行為類的檢查
    # 不受影響，所以一直沒有人發現；但只要有一條檢查開始量幾何，
    # 它量到的就是一個不存在的畫面。
    # 調色盤尤其不能省：深色 Windows 下沒設調色盤的 Qt 會用系統深色（§6.1a）。
    from ui import theme as _theme
    app.setStyle("Fusion")
    app.setPalette(_theme.palette())
    app.setFont(_theme.app_font())
    app.setStyleSheet(_theme.qss())
    project = _project()
    if project is None:
        print("mock pipeline 跑不完，無法繼續")
        return 1
    win = _window(project)

    test_no_dead_buttons(win, app)
    test_button_tiers(win, app)
    test_primary_visible(app)
    test_card_surface(app)
    test_info_dots(win, app)
    test_unsaved_guard(project, app)
    test_chrome_context(win, app)
    test_feedback_surfaces(project, app)
    test_button_rows_line_up(win, app)
    test_disabled_pager(win, app)
    test_field_card(win, app)
    test_table_rows(app)
    test_table_geometry(app)
    test_confirm_stats_are_navigable(win, app)
    test_requirement_card(win, app)
    test_note_title()
    test_edit_box(win, app)
    test_evidence_grouping(win, app)
    test_hint_reset(win, app)
    test_req_list_edit(win, app)
    test_requirement_scroll_alignment(win, app)
    test_source_bar(win, app)
    test_score_denominator(win)
    test_role_label(win, app)
    test_panel_labels(win)
    test_export_defaults(win)
    test_export_documents(win)
    test_export_panel(win, app)
    test_urd_revert(project, app)
    test_processing_reset_restores_everything(app)
    test_cancel_message_is_translatable(app)
    test_feedback_code(win, project, app)
    test_feedback_forms(win, app)
    test_filename(project)
    test_upload_required(app)
    win.close()

    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("編輯與確認控制項全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
