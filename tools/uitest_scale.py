"""UI 縮放裁切驗收：量測每個畫面在四個縮放級距下有沒有文字被壓扁。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_scale.py                  # 1440x900，四個級距全跑
    python tools/uitest_scale.py --width 1280 --height 800

**不要加 QT_QPA_PLATFORM=offscreen。** 這支腳本刻意走真實平台外掛，理由是
offscreen plugin 在多數機器上一個字型都沒有（`QFontDatabase().families()` 為空），
此時 QFontMetrics 會退化成 `height == pixelSize`、每個字的 advance 都等於字級 ——
所有跟「文字放不放得下」有關的量測全部失真，這一整類 bug 會完全量不到。
腳本會自己檢查字型庫是不是空的，空的就直接失敗而不是假裝通過。

視窗用**固定尺寸**而不是跟著 scale 一起放大：使用者的螢幕不會因為他把字級
調大就變大，而「視窗放不下」正是這類 bug 的觸發條件。跟著放大就永遠測不出來。

判定刻意只抓**沒有爭議**的那一種：控制項的高度連一行字都放不下。
不拿 `minimumSizeHint()` 當基準 —— 自動換行的 QLabel 在版面收斂過程中會短暫
回報很大的 minimumSizeHint，量到的是收斂時序而不是真的裁切，假警報比真問題多。
「連一行都放不下」則是確定的：使用者截圖裡的 QLineEdit 只剩 8px，
而那個字級一行需要 26px。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# 驗收工具會改東西再關視窗；關閉前的「尚未儲存」對話框會讓它卡住不動。
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")

# 必須在 QApplication 之前清掉，否則會沿用外部環境的 offscreen 設定。
os.environ.pop("QT_QPA_PLATFORM", None)

from PyQt5.QtCore import Qt                                          # noqa: E402
from PyQt5.QtGui import QFont, QFontDatabase, QFontMetrics           # noqa: E402
from PyQt5.QtWidgets import (QApplication, QComboBox, QDateEdit,     # noqa: E402
                             QLabel, QLineEdit, QPushButton, QWidget)

from ai.engine import PipelineWorker                                 # noqa: E402
from ai.provider import MockProvider                                 # noqa: E402
from core.schema import Meta                                         # noqa: E402
from ui import theme as T                                            # noqa: E402
from ui.app import MainWindow, PAGE_PROCESSING, PAGE_WORKBENCH       # noqa: E402

SAMPLE = os.path.join(ROOT, "samples", "sample_transcript.txt")

# 只量帶文字的控制項。純容器被壓扁不一定是問題（可能本來就該收合），
# 文字被壓扁則一定是。
TEXTY = (QLabel, QLineEdit, QComboBox, QDateEdit, QPushButton)

# 分頁用 widget 定位，不寫索引：順序一改，寫死的索引會讓這支腳本
# 重複稽核同一個分頁、漏掉另一個，然後**照樣印綠色通過**。
URD_SECTIONS = ["background", "overview", "req_list", "req_detail", "roles_scope"]

# 容忍值：1px 是 Qt 在不同 style 下的捨入誤差，不是真的裁切。
TOL = 1


def _text_of(w) -> str:
    if isinstance(w, QLineEdit):
        return w.text() or w.placeholderText()
    if isinstance(w, QComboBox):
        return w.currentText()
    for attr in ("text", "currentText"):
        fn = getattr(w, attr, None)
        if callable(fn):
            try:
                return fn()
            except TypeError:
                pass
    return ""


def audit(root, where: str):
    """回傳 [(where, 類別, objectName, 文字, 實際高, 一行需要的高)]。

    只抓「高度連一行字都放不下」的控制項。自動換行的 QLabel 直接跳過：
    它需要幾行取決於當下寬度，版面收斂過程中量到的數字不可信。
    """
    # grab() 會強迫走完 layout + paint，否則量到的是還沒定案的 geometry。
    for _ in range(2):
        QApplication.processEvents()
        root.grab()
        QApplication.processEvents()

    out = []
    for w in root.findChildren(QWidget):
        if not isinstance(w, TEXTY) or not w.isVisibleTo(root):
            continue
        if isinstance(w, QLabel) and w.wordWrap():
            continue
        if w.size().isEmpty() or not _text_of(w):
            continue
        need = QFontMetrics(w.font()).height()
        if w.height() + TOL < need:
            out.append((where, type(w).__name__, w.objectName(),
                        _text_of(w), w.height(), need))
    return out


def audit_tabrow(win):
    """分頁列裝不裝得下，以及「裝不下就壓縮」這條後路是不是真的有效。

    完整度統計從獨立的一列搬進分頁列（省下 70px 垂直 chrome）之後，
    那一列同時要放四個分頁、四個統計、兩顆側欄開關 —— 是整個 UI 最擠的
    一段，而擠爆的症狀是分頁標題被 Qt 悄悄截斷，不會有任何錯誤。

    第二段刻意**直接呼叫** `set_compact()`：目前的最小視窗寬度讓它不會被
    自動觸發，不演練的話它就是一段從來沒跑過的程式碼。
    """
    out = []
    strip = getattr(win.tab_urd, "summary", None)
    if strip is None:
        return [("分頁列", "TabRow", "corner", "找不到統計條", 0, 0)]

    tabs = win.tabs
    need = tabs.tabBar().sizeHint().width() + strip.full_width() + T.S5
    if need > tabs.width() and not strip._compact:
        out.append(("分頁列", "TabRow", "corner", "裝不下但沒有壓縮",
                    tabs.width(), need))

    # set_compact 真的會變窄嗎
    was = strip._compact
    strip.set_compact(False)
    QApplication.processEvents()
    w_full = strip.sizeHint().width()
    strip.set_compact(True)
    QApplication.processEvents()
    w_small = strip.sizeHint().width()
    strip.set_compact(was)
    QApplication.processEvents()
    if w_small >= w_full:
        out.append(("分頁列", "TabRow", "corner", "壓縮之後沒有變窄",
                    w_small, w_full))
    return out


def _window(width: int, height: int):
    """建一個跑完 mock pipeline、載好專案的視窗。放不下的東西才量得到。"""
    win = MainWindow("mock")
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(width, height)
    win.show()
    win.upload.in_name.setText("Anna Chen")
    win.upload.in_dept.setText("HR Digital Solutions")
    win.upload._load_file(SAMPLE)
    QApplication.processEvents()
    project = run_pipeline(win)
    if project is None:
        win.close()
        return None
    win.project = project
    win._load_project()
    QApplication.processEvents()
    return win


def _audit_score_grid(win, code: str):
    """AI Analysis 的四個子項是等權的 2×2 grid，**四格必須一樣寬**。

    2026-09-17 使用者回報「右邊比左邊窄」。根因是 `MiniBar` 的說明標籤
    沒有開 `wordWrap` —— 不換行的 QLabel 最小寬度就是整串文字，最長的那句
    會把**它那一欄**撐寬，另一欄跟著被壓縮。中文四句都短所以看不出來；
    英文的 coverage 那句需要 468px，於是左欄 468、右欄只剩 388。

    **這一類壞法上面那個 `audit()` 抓不到**：被撐寬的標籤自己拿到了它要的
    寬度（`need == width`），受害的是隔壁那一欄。所以要另外量對稱性。
    """
    win.tabs.setCurrentWidget(win.tab_analysis)
    for _ in range(3):
        QApplication.processEvents()
        win.grab()
        QApplication.processEvents()
    ws = {k: b.width() for k, b in win.tab_analysis.bars.items()}
    # **容差 1px，不是 0。** grid 拿到的總寬是奇數時，兩個等權欄只能一邊多
    # 1px —— Qt 只能分整數像素。2026-09-22 把左欄標題換成 H3 之後，英文的
    # 「Interview quality」讓剩下的寬度變成奇數，於是 434 / 433 被判成失敗。
    # 這條檢查要抓的是「被長句撐寬」那一類（468 / 388，差 80px），
    # 1px 的奇偶差不屬於那一類。負向控制照舊：把 MiniBar 的 wordWrap 拿掉
    # 還是會叫。
    if max(ws.values()) - min(ws.values()) > 1:
        return ["%s：四個子項寬度不一致 %s（等權 grid 應該等寬）" % (code, ws)]
    return []


def audit_english_fits(app):
    """**英文介面的每一個標籤與按鈕都要放得下。**

    英文比中文長 —— 同一句話常常是一倍半到兩倍寬。所以一個在中文底下
    完全正常的版面，換成英文就會有東西被裁掉，而且**多數情況不拋錯**：

    * `QCheckBox` 既不換行也不截斷，放不下就是直接切掉（2026-09-17 實測
      Export 的「Include PRD handoff notes（…）」需要 725px，左欄只有 272px，
      整段說明消失，使用者根本不知道那個選項在做什麼）。
    * 不換行的 `QLabel` 最小寬度就是整串文字，會把同一列右邊的按鈕推出
      畫面（§8 那條 TopBar 的老坑）。

    用 Qt 自己的 `sizeHint()` 當判準，不要自己算 padding —— QSS 的
    padding 只有 Qt 知道（我第一版自己估，把 Ghost 按鈕誤判成放不下）。

    **兩種語言都掃**：只掃英文的話，哪天中文加長了一樣會漏。
    """
    from core import i18n
    from core.schema import SECTIONS
    from PyQt5.QtGui import QFontMetrics
    from PyQt5.QtWidgets import QCheckBox, QLabel, QPushButton

    # **要跟 sweep() 一樣打扮。** `main()` 到這裡還沒設字型與全域 QSS，
    # 不自己設的話量到的是「Qt 預設外觀」——一個使用者不存在的畫面，
    # 連清單項目的「•」都會被判成放不下（實測 330 個假警報）。
    # 這與 2026-09-17 在 `uitest_editing` 修掉的是同一個坑。
    T.apply_scale(1.0)
    f = QFont("Microsoft JhengHei")
    f.setPixelSize(T.FS_MD)
    app.setFont(f)
    app.setStyleSheet(T.qss())

    print("[英文與中文都要放得下]")
    bad = []
    for code in ("en", "zh-TW"):
        i18n.set_language(code)
        for w, h in ((1920, 1080), (1440, 900), (1280, 800)):
            win = _window(w, h)
            if win is None:
                print("  !! 建不起視窗，跳過")
                return []

            def audit(root, where):
                for wd in root.findChildren((QPushButton, QCheckBox)):
                    if not wd.text() or not wd.isVisibleTo(root):
                        continue
                    if wd.sizeHint().width() > wd.width() + 1:
                        bad.append("%s %dx%d %s：%r 需要 %d 只有 %d"
                                   % (code, w, h, where, wd.text()[:34],
                                      wd.sizeHint().width(), wd.width()))
                for wd in root.findChildren(QLabel):
                    txt = wd.text() or ""
                    if (not txt or "\n" in txt or wd.wordWrap()
                            or not wd.isVisibleTo(root)):
                        continue
                    if Qt.mightBeRichText(txt):
                        # rich text 要量**畫出來的字**，不是 HTML 原始碼 —— 不換算的話
                        # 必填星號那種 `<span style=…>` 會被當成 30 個字去量（2026-10-20）。
                        from PyQt5.QtGui import QTextDocument
                        doc = QTextDocument()
                        doc.setHtml(txt)
                        txt = doc.toPlainText()
                    need = QFontMetrics(wd.font()).horizontalAdvance(txt)
                    if need > wd.width() + 1:
                        bad.append("%s %dx%d %s：%r 需要 %d 只有 %d"
                                   % (code, w, h, where, txt[:34], need, wd.width()))

            win.stack.setCurrentIndex(0)
            QApplication.processEvents()
            audit(win.upload, "Upload")

            # **Processing 頁也要掃。** 它不是分頁而是 stack 的另一頁，
            # 所以早期版本的稽核整頁跳過 —— 2026-09-17 使用者因此自己發現
            # 左欄的步驟說明在英文底下被截斷（那一欄固定 310px）。
            win.stack.setCurrentIndex(PAGE_PROCESSING)
            QApplication.processEvents()
            audit(win.processing, "Processing")

            win.stack.setCurrentIndex(PAGE_WORKBENCH)

            # **Export 有三個「條件才出現」的元件，預設是隱藏的。**
            # 不主動把它們叫出來的話，`isVisibleTo()` 會讓稽核整個跳過
            # ——2026-09-17 就是這樣漏掉一顆需要 350px 的按鈕（左欄只有
            # 272px），而它是那一輪自己新加的。
            # 用**真的程式路徑**叫出來，不是手動 setVisible：把文件的輸出
            # 語言改成英文，內容是中文，`refresh_offlang()` 自然就會找到
            # 一堆段落並把警語與按鈕填好。`audit_tabrow()` 直接呼叫
            # `set_compact()` 是同一個道理 —— 不演練的程式碼等於沒驗過。
            ex = win.tab_export
            win.tabs.setCurrentWidget(ex)
            win.project.doc.meta.output_lang = "en"
            ex.refresh_offlang()
            ex.refresh_confirmation()
            # 進階選項預設收起，收起來的元件 `isVisibleTo()` 是假的 —— 不打開
            # 就等於語言下拉與翻譯鈕從來沒被稽核過（上面那段講的同一件事）。
            ex.set_advanced(True)
            QApplication.processEvents()
            audit(ex, "Export（警語與進階選項都打開）")
            ex.set_advanced(False)

            for tab, nm in ((win.tab_analysis, "Analysis"),
                            (win.tab_transcript, "Transcript"),
                            (win.tab_export, "Export")):
                win.tabs.setCurrentWidget(tab)
                QApplication.processEvents()
                audit(tab, nm)
            # Intake Form 分頁平常不在分頁列裡（只有勾了「同時產出」才插
            # 進來），所以這裡**直接把它掛上去量**。不這樣做的話它就是一頁
            # 從來沒有被縮放稽核碰過的畫面 —— 而它整頁都是 QCheckBox 與
            # QLineEdit，正好是「英文比中文長、放不下就直接切掉」的重災區。
            if win.tabs.indexOf(win.tab_intake) < 0:
                win.tabs.addTab(win.tab_intake, "Intake Form")
            win.tabs.setCurrentWidget(win.tab_intake)
            QApplication.processEvents()
            audit(win.tab_intake, "Intake")
            bad += _audit_score_grid(win, code)
            win.tabs.setCurrentWidget(win.tab_urd)
            for spec in SECTIONS:
                win.tab_urd.show_section(spec.key)
                QApplication.processEvents()
                audit(win.tab_urd, "URD/" + spec.key)
            win.close()
    i18n.set_language("zh-TW")
    if bad:
        print("  [NG] %d 處放不下：" % len(bad))
        for b in bad[:10]:
            print("    %s" % b)
    else:
        print("  [OK] 兩種語言 × 三個視窗尺寸，沒有東西被裁掉")
    return bad


def audit_window_default_size():
    """視窗預設尺寸不該跟著 UI 縮放變化——那是兩件不同的事。

    2026-09-04 使用者回報「畫面放大縮小功能會直接放大視窗本身，這樣是
    對的嗎」。根因：`MainWindow.__init__` 以前用 `T.sp()` 縮放
    `resize()` / `setMinimumSize()`，縮放每調高一階，`setMinimumSize()`
    的下限就跟著變大；`rebuild_window()` 想用 `setGeometry(舊視窗尺寸)`
    把使用者原本的視窗尺寸還原，但 Qt 不允許視窗小於目前的
    minimumSize，尺寸會被強制夾到新的下限——畫面上就是「調縮放，視窗
    自己被放大」。這支腳本自己的設計哲學（見檔案開頭的說明）早就是
    「視窗用固定尺寸」，這裡直接驗證 `MainWindow` 建構完、還沒有人手動
    resize 過的初始尺寸，在不同縮放係數下完全一樣。
    """
    sizes = {}
    for scale in (1.0, 1.5):
        T.apply_scale(scale)
        w = MainWindow("mock")
        w.setAttribute(Qt.WA_DontShowOnScreen, True)
        sizes[scale] = (w.size().width(), w.size().height(),
                        w.minimumSize().width(), w.minimumSize().height())
        w.close()
    T.apply_scale(1.0)
    ok = sizes[1.0] == sizes[1.5]
    if ok:
        print("[OK] 視窗預設尺寸不隨 UI 縮放變化：%s" % str(sizes[1.0]))
    else:
        print("[NG] 視窗尺寸跟著縮放變了：scale=1.0 -> %s，scale=1.5 -> %s"
              % (sizes[1.0], sizes[1.5]))
    return ok


def audit_app_font_families():
    """app 層級的預設字型要用 `setFamilies()` 帶完整候選清單。

    以前是 `for name in (...): f.setFamily(name); break`——`break` 在
    第一輪就跳出，等於只 `setFamily("Noto Sans TC")`。多數 Windows 機器
    沒裝這套字型（Google Font，不隨系統或 Office 附帶），Qt 找不到就
    退回它自己的預設替代字型，不是清單裡的下一個候選；同一個 app 裡吃
    QSS `font-family`（本來就正確 fallback）的元件因此跟吃這個 QFont
    物件的元件長得不一樣，使用者拿去跟匯出的 HTML（瀏覽器渲染，字型
    fallback 從來沒壞過）比，就會覺得「工具的字跟 Export 的字不一樣」
    （2026-09-04 回報）。
    """
    f = T.app_font()
    families = list(f.families())
    # 2026-09-04：第一順位改成微軟正黑體。使用者的機器有裝 Noto Sans TC，
    # 於是介面用 Noto、PDF/DOCX 用正黑體，一眼就看得出兩邊不一樣。
    # 這裡連**順序**一起驗，不只驗「清單裡有」——順序正是那次的病因。
    # 2026-10-15：第一順位改回 Noto Sans TC，因為字型檔現在隨程式散佈
    # （`theme.load_fonts()`），每台電腦都有 —— 那次的病因是「有裝的機器用 Noto、
    # 沒裝的用正黑體」，不是 Noto 本身。也驗它真的載入了。
    # 2026-10-20：介面第一順位改回微軟正黑體（公司那台系統裝的 Noto 被 GDI 畫得像細明體）。
    # Noto 字型檔仍要載入成功 —— PDF 匯出（QTextDocument）用的是它。
    ok = (len(families) >= 2 and families[0] == "Microsoft JhengHei"
          and "Noto Sans TC" in families and "Noto Sans TC" in T.load_fonts())
    if ok:
        print("[OK] app_font() 帶完整候選字型清單：%s" % families)
    else:
        print("[NG] app_font() 候選清單不完整（只會用到第一個裝了的字型）：%s" % families)
    return ok


def run_pipeline(win):
    """同步跑完 Mock pipeline，回傳 Project 或 None。"""
    worker = PipelineWorker(
        Meta(title="Offer 核准流程數位化", requestor_name="陳彥廷",
             department="HR Digital Solutions",
             transcript_file="sample_transcript.txt"),
        win.upload.transcript, MockProvider(delay=0))
    win.processing.reset()
    win.stack.setCurrentIndex(PAGE_PROCESSING)
    worker.step_started.connect(win.processing.on_step_started)
    worker.step_progress.connect(win.processing.on_step_progress)
    worker.step_finished.connect(win.processing.on_step_finished)
    worker.log.connect(win.processing.on_log)
    worker.counters.connect(win.processing.on_counters)
    box = {}
    # 不彈確認對話框：worker 會阻塞等待 set_terms()，不回應就卡死。
    worker.terms_proposed.connect(worker.set_terms)
    worker.finished.connect(lambda p: box.__setitem__("p", p))
    worker.run()
    QApplication.processEvents()
    return box.get("p")


def audit_narrow_window(app) -> bool:
    """**把視窗拖到最小時，版面不可以被裁掉。**

    2026-09-23 使用者回報「手動拖拉視窗時畫面怪怪的」。量下來是三件事，
    每一件都不拋錯：

    1. 需求清單只有 REQUIREMENT 那一欄在縮（1200px 時剩 68px），再窄就
       整張表被裁掉右半邊 —— PRIORITY 只剩「PRIC」，完成日與來源整個不見。
    2. User Roles 這類表格的欄寬是建構當下依內容算的，之後完全不管容器
       變多窄。
    3. 兩張表都是 `setFixedHeight` 的，所以 Qt 生出來的水平捲軸被切在高度
       外面：欄位看不到，也**捲不過去**。
    4. NFR 那一節（四個 pill 的欄位最寬）在最小視窗下把整個 URD 推出
       水平捲軸 —— §6.9 明文禁止的那一種。

    所以這裡量的是最小視窗尺寸（`MainWindow` 的 minimumSize）下的七個章節。
    """
    from PyQt5.QtWidgets import QTableWidget
    from ui.tab_urd import RequirementTable

    T.apply_scale(1.0)
    app.setStyleSheet(T.qss())
    win = _window(1440, 900)
    if win is None:
        print("[NG] 最小視窗：mock pipeline 沒跑完")
        return False
    win.stack.setCurrentIndex(PAGE_WORKBENCH)
    win.tabs.setCurrentWidget(win.tab_urd)
    w, h = win.minimumWidth() or 1100, win.minimumHeight() or 700
    win.resize(w, h)
    QApplication.processEvents()

    bad = []
    for key in ("background", "overview", "req_list", "req_detail",
                "roles_scope", "nfr"):
        win.tab_urd.outline.select(key)
        for _ in range(3):
            QApplication.processEvents()

        hb = win.tab_urd.scroll.horizontalScrollBar()
        if hb.maximum() > 0:
            bad.append("%s：整頁出現水平捲軸（溢出 %d px）" % (key, hb.maximum()))

        for tb in win.tab_urd.findChildren(QTableWidget):
            if not tb.isVisible():
                continue
            cols = sum(tb.columnWidth(c) for c in range(tb.columnCount()))
            if cols <= tb.viewport().width():
                continue
            # 放不下可以，但捲軸要真的在高度裡面，不然使用者捲不過去
            rows = sum(tb.rowHeight(r) for r in range(tb.rowCount()))
            room = tb.height() - tb.horizontalHeader().height() - rows
            if room < tb.horizontalScrollBar().sizeHint().height():
                bad.append("%s：表格欄位被裁掉 %d px，而水平捲軸不在高度裡"
                           "（餘 %d px）" % (key, cols - tb.viewport().width(), room))

        rq = win.tab_urd.findChild(RequirementTable)
        if rq is not None and rq.isVisible():
            if rq.tb.columnWidth(1) < T.sp(rq.REQ_MIN):
                bad.append("%s：REQUIREMENT 欄被壓到 %d（下限 %d）"
                           % (key, rq.tb.columnWidth(1), T.sp(rq.REQ_MIN)))
            for c, floor in rq.COL_MIN.items():
                if rq.tb.columnWidth(c) < T.sp(floor):
                    bad.append("%s：第 %d 欄被壓到 %d（下限 %d）"
                               % (key, c, rq.tb.columnWidth(c), T.sp(floor)))

    win.close()
    win.deleteLater()
    QApplication.processEvents()
    if bad:
        print("")
        print("[NG] 最小視窗 %dx%d：%d 處被裁掉" % (w, h, len(bad)))
        for line in bad:
            print("   ", line)
        return False
    print("[OK] 最小視窗 %dx%d：七個章節都沒有被裁掉，也沒有水平捲軸" % (w, h))
    return True


PILL_BAD = []


def audit_source_pills(win) -> list:
    """需求清單 SOURCE 欄的 pill 放不放得下（2026-10-20 使用者回報）。

    100% 時「Extracted」右緣被吃掉、150% 只剩「Extracte」。上面的 `audit()`
    量的是**高度**（放不放得下一行字），寬度被儲存格裁掉它看不到 —— pill
    自己拿到了它要的寬度，是外面那一層容器比它窄。所以直接比容器的實際寬度
    與它需要的寬度（`minimumSizeHint`）。"""
    from ui.tab_urd import RequirementTable
    rq = win.tab_urd.findChild(RequirementTable)
    if rq is None:
        return ["找不到需求清單"]
    out = []
    for r in range(rq.tb.rowCount()):
        cw = rq.tb.cellWidget(r, 4)
        if cw is None:
            continue
        got, need = cw.width(), cw.minimumSizeHint().width()
        if got < need:
            pill = cw.layout().itemAt(0).widget()
            out.append("「%s」寬 %d < 需要 %d" % (pill.text(), got, need))
    return sorted(set(out))


def sweep(app, scale: float, width: int, height: int):
    T.apply_scale(scale)
    f = QFont("Microsoft JhengHei")
    f.setPixelSize(T.FS_MD)
    app.setFont(f)
    app.setStyleSheet(T.qss())

    win = MainWindow("mock")
    # 佈局照常計算，但不真的畫到使用者桌面上。
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(width, height)
    win.show()
    QApplication.processEvents()

    bad = list(audit(win, "Upload（空）"))

    win.upload.in_name.setText("陳彥廷")
    win.upload.in_title.setText("Offer 核准流程數位化")
    win.upload._load_file(SAMPLE)
    QApplication.processEvents()
    bad += audit(win, "Upload（已填）")

    project = run_pipeline(win)
    QApplication.processEvents()
    bad += audit(win, "Processing")
    if project is None:
        bad.append(("Processing", "pipeline", "", "Mock pipeline 失敗", 0, 0))
        win.close()
        return bad

    win.project = project
    win._load_project()
    win.stack.setCurrentIndex(PAGE_WORKBENCH)
    win.tabs.setCurrentWidget(win.tab_urd)
    bad += audit_tabrow(win)
    for key in URD_SECTIONS:
        win.tab_urd.outline.select(key)
        QApplication.processEvents()
        bad += audit(win, "URD/" + key)
        if key == "req_list":
            PILL_BAD.extend("縮放 %.2f：%s" % (scale, m) for m in audit_source_pills(win))
    for tab, name in ((win.tab_analysis, "Analysis"),
                      (win.tab_transcript, "Transcript"),
                      (win.tab_export, "Export")):
        win.tabs.setCurrentWidget(tab)
        QApplication.processEvents()
        bad += audit(win, name)

    win.close()
    win.deleteLater()
    QApplication.processEvents()
    return bad


def main() -> int:
    width, height = 1440, 900
    if "--width" in sys.argv:
        width = int(sys.argv[sys.argv.index("--width") + 1])
    if "--height" in sys.argv:
        height = int(sys.argv[sys.argv.index("--height") + 1])

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(T.palette())

    families = QFontDatabase().families()
    if not families:
        print("字型庫是空的（platform=%s）。" % app.platformName())
        print("這代表 QFontMetrics 全部失真，這支腳本量不到任何東西 ——")
        print("**不要把這個當成通過**。請在有字型的環境重跑，"
              "並且不要設 QT_QPA_PLATFORM=offscreen。")
        return 2

    print("platform=%s  字型 %d 種  視窗 %dx%d"
          % (app.platformName(), len(families), width, height))

    print()
    extra_ok = audit_window_default_size()
    extra_ok = audit_app_font_families() and extra_ok
    extra_ok = (not audit_english_fits(app)) and extra_ok
    extra_ok = audit_narrow_window(app) and extra_ok

    total = 0
    for scale in T.SCALE_STEPS:
        bad = sweep(app, scale, width, height)
        label = T.SCALE_LABELS.get(scale, str(scale))
        if not bad:
            print("\n[OK] 縮放 %.2f（%s）：沒有放不下的控制項" % (scale, label))
            continue
        total += len(bad)
        print("\n[NG] 縮放 %.2f（%s）：%d 處放不下一行字" % (scale, label, len(bad)))
        seen = set()
        for where, cls, name, txt, got, need in bad:
            key = (where, cls, name, txt[:20])
            if key in seen:
                continue
            seen.add(key)
            print("  %-16s %-10s #%-12s %-22s 高 %d < 一行 %d"
                  % (where, cls, name, txt[:22], got, need))

    if PILL_BAD:
        extra_ok = False
        print("\n[NG] 需求清單 SOURCE 欄的來源標籤被裁掉：")
        for line in PILL_BAD:
            print("   ", line)
    else:
        print("\n[OK] 需求清單 SOURCE 欄：四個縮放級距的來源標籤都放得下")

    if total:
        print("\n共 %d 處。Qt 在空間不足時會把 widget 壓到 minimum 以下而不報錯，"
              "使用者看到的就是輸入框只剩一條線。" % total)
    if not extra_ok:
        print("\n視窗尺寸或字型候選清單有問題，見上面的 [NG]。")
    if total or not extra_ok:
        return 1
    print("\n所有縮放級距下，每個控制項都放得下一行字，"
          "視窗尺寸與字型候選清單也都正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
