"""主視窗：Upload -> Processing -> Workbench(AI Analysis / URD / Transcript / Export)。"""

from __future__ import annotations

import os
from typing import Optional

from core.i18n import tr
from PyQt5.QtCore import QEvent, Qt, QThread
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QAction, QFileDialog, QFrame, QHBoxLayout, QLabel,
                             QMainWindow, QMenu, QMessageBox, QPushButton,
                             QShortcut, QStackedWidget, QTabWidget, QVBoxLayout,
                             QWidget)

from ai.engine import PipelineWorker, TranslateWorker
from ai.provider import build as build_provider
from core import i18n, settings
from core import intake as intake_mod
from core.intake import INTAKE_EXT, build_urd_seed
from core.project import Project, workspace_dir
from core.schema import Meta
from core.transcript import TranscriptDoc
from . import theme as T
from .widgets.common import toast
from .tab_analysis import AnalysisTab
from .tab_intake import IntakeTab
from .tab_transcript import TranscriptTab
from .tab_urd import URDTab
from .w_export import ExportPage
from .w_intake import IntakeFormPage
from .w_processing import ProcessingPage
from .w_terms import TermsDialog
from .w_upload import UploadPage
from .widgets.common import ElidedLabel, hline, label

PAGE_UPLOAD, PAGE_PROCESSING, PAGE_WORKBENCH, PAGE_INTAKE = 0, 1, 2, 3

# 關閉／開新檔／開舊檔之前，有沒存的變更要不要問。**只有驗收工具會把它關掉**：
# 它們會改東西再 `win.close()`，而一個 modal 對話框會讓整支工具卡住不動。
# 正式程式永遠是 True —— 關掉視窗時靜悄悄丟掉使用者改了半小時的內容，
# 是這個工具最不能發生的事（2026-10-14 SaaS 對照審查的 P0）。
CONFIRM_UNSAVED = os.environ.get("URD_STUDIO_NO_CLOSE_PROMPT") != "1"


class TopBar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(T.sp(52))
        self.setObjectName("TopBar")
        # 這條下邊框是整個 chrome 唯一的分隔線，而且是滿版的。
        # 分頁列刻意不畫自己的線（見 theme 的 QTabBar 規則）。
        self.setStyleSheet(
            # 霧面層（`T.CHROME`），不是內容的白 —— 頂列是浮在桌面上的一層。
            "QFrame#TopBar { background:%s; border-bottom:1px solid %s; }"
            "QFrame#TopBar QLabel { background: transparent; border: none; }"
            % (T.CHROME, T.BORDER))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S5, 0, T.S5, 0)
        lay.setSpacing(T.S3)
        brand = QLabel("URD Studio")
        brand.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_LG, T.TEXT))
        lay.addWidget(brand)
        d = QFrame(); d.setObjectName("VDivider"); d.setFixedWidth(1); d.setFixedHeight(T.sp(20))
        lay.addWidget(d)
        # **專案標題深色、身分資訊用灰色 chip**（2026-10-14 UI/UX 審查）。
        # 以前五樣東西用「·」串成一行同色的字，標題跟日期一樣重，眼睛找不到
        # 「這是哪一份」。**不另外加一列 metadata bar**：§6.7 才把三層 chrome
        # 併成兩層（1280x800 上省下 10% 的高度），chip 放在同一列就有層次。
        self.title = ElidedLabel("")
        self.title.setStyleSheet("color:%s; font-size:%dpx; font-weight:600;"
                                 % (T.TEXT, T.FS_MD))
        # **stretch 給標題自己，不要另外放一個 addStretch。**
        # ElidedLabel 的水平策略是 Ignored（那是它能截斷的前提），
        # 旁邊再放一個 stretch 的話，多出來的寬度全被 spacer 拿走，
        # 標題只分到 0px -> 截成空字串 -> 整串專案名／URD-ID 從畫面上消失，
        # 而且不會有任何錯誤訊息。
        lay.addWidget(self.title, 1)
        # chip 放在標題**右邊**、標題吃 stretch：空間不夠時標題先截斷，
        # 再不夠就從最後一顆 chip 開始藏（`_fit_chips`）。chip 不截斷 ——
        # 「URD-FD63…」這種半截的識別碼比沒有更糟。全文一律在標題的 tooltip。
        self.chips = []
        self._chip_row = QHBoxLayout()
        self._chip_row.setSpacing(T.S1)
        lay.addLayout(self._chip_row)
        # provider 刻意**不用** ElidedLabel：那是「示範模式」的警示，
        # 被截成空字串等於警示消失。可截斷的是標題那一串（專案名 · URD-ID ·
        # 廠區 · 日期）—— 那是查閱用的身分資訊，截斷之後全文還在 tooltip 裡，
        # 而警示截斷就真的消失了。
        self.provider = QLabel("")
        self.provider.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        lay.addWidget(self.provider)
        self.btn_scale = QPushButton("Aa")
        self.btn_scale.setObjectName("Pill")
        self.btn_scale.setToolTip(tr("介面顯示設定：文字大小與語言"))
        lay.addWidget(self.btn_scale)
        self.btn_open = QPushButton("Open")
        self.btn_open.setObjectName("Pill")
        self.btn_open.setToolTip(tr("開啟先前分析過的 .urdproj，不必重跑 AI"))
        lay.addWidget(self.btn_open)
        self.btn_save = QPushButton("Save")
        self.btn_save.setObjectName("Pill")
        self.btn_save.setVisible(False)
        lay.addWidget(self.btn_save)
        self.btn_new = QPushButton("New")
        self.btn_new.setObjectName("Pill")
        self.btn_new.setVisible(False)
        lay.addWidget(self.btn_new)

    # 標題至少要留這麼寬，才開始藏 chip。比這個窄的標題已經讀不出是哪一份。
    TITLE_MIN = 160

    def set_identity(self, title: str, chips=()):
        """專案標題＋身分 chip（URD-ID／部門／日期）。空字串的項目不顯示。"""
        from .widgets.common import Chip
        chips = [c for c in chips if c]
        self.title.setText(title or "")
        self.title.setToolTip("　·　".join([title] + chips) if title else "")
        for c in self.chips:
            self._chip_row.removeWidget(c)
            c.setParent(None)
        self.chips = [Chip(c) for c in chips]
        for c in self.chips:
            self._chip_row.addWidget(c)
        self._fit_chips()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_chips()

    def _fit_chips(self):
        """窄的時候從右邊開始藏 chip，直到標題拿得到 `TITLE_MIN`。

        用**沒有 chip 時標題能拿到的寬度**倒推，不讀 `self.title.width()`：
        後者在 layout 重排之前是舊值，藏一顆、量一次會在兩個狀態之間抖動
        （SummaryBar.full_width() 是同一個理由）。
        """
        if not self.chips:
            return
        lay = self.layout()
        m = lay.contentsMargins()
        used = m.left() + m.right()
        n = 0
        for i in range(lay.count()):
            it = lay.itemAt(i)
            w = it.widget()
            if w is None or w is self.title or w.isHidden():
                continue
            used += w.sizeHint().width()
            n += 1
        used += lay.spacing() * (n + 1)
        room = self.width() - used - T.sp(self.TITLE_MIN)
        for c in self.chips:
            need = c.sizeHint().width() + self._chip_row.spacing()
            show = room >= need
            c.setVisible(show)
            if show:
                room -= need


# 保留參考，避免重建後的視窗被垃圾回收
_WINDOWS = []


def build_window(provider_kind: str, project=None, page: int = PAGE_UPLOAD):
    """建立主視窗。切換 UI 縮放時會用同一個入口重建。"""
    win = MainWindow(provider_kind=provider_kind)
    _WINDOWS.append(win)
    if project is not None:
        win.project = project
        win._load_project()
        win._goto(page)
    win.show()
    return win


def rebuild_window(old: "MainWindow", factor: float, ui_lang: str = ""):
    """套用新的縮放 / 語言後重建視窗，並把手上的專案搬過去。

    widget 是在建構時讀取字級常數與翻譯字串的，事後修改都不會回溯生效，
    所以兩者都走同一條重建路徑。
    """
    from PyQt5.QtWidgets import QApplication
    T.apply_scale(factor)
    if ui_lang:
        i18n.set_language(ui_lang)
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(T.qss())
        # 走 T.app_font()，不要拿 app.font() 改 pixelSize 再塞回去——
        # 舊寫法在字型家族本身有問題時（見 app_font() 的說明）會把那個
        # 錯誤原封不動地帶進每一次重建，縮放切幾次都修不好。
        app.setFont(T.app_font())

    project = old.project
    page = old.stack.currentIndex()
    if page == PAGE_PROCESSING:          # 重建後沒有執行中的 pipeline 可看
        page = PAGE_WORKBENCH if project else PAGE_UPLOAD
    geo = old.geometry()

    new = build_window(old.provider_kind, project, page)
    new.setGeometry(geo)
    if old in _WINDOWS:
        _WINDOWS.remove(old)
    # 專案已經搬到新視窗，舊視窗關掉不該再問「要不要存」。
    old._handing_over = True
    old.close()
    old.deleteLater()
    return new


class MainWindow(QMainWindow):
    def __init__(self, provider_kind: str = "mock", parent=None):
        super().__init__(parent)
        self.provider_kind = provider_kind
        self.project: Optional[Project] = None
        # "urd" | "intake" | ""：Save / New / Open 要知道目前手上是哪一種
        # 文件才能分派到對的存檔邏輯——兩者的資料結構完全不同（core/intake.py）。
        self.active_kind = ""
        self.thread: Optional[QThread] = None
        self.worker: Optional[PipelineWorker] = None
        self._terms_dlg = None              # 正在等使用者確認的專有名詞對話框
        self.tr_thread: Optional[QThread] = None
        self.tr_worker = None
        # **版本要在視窗標題上看得到。**
        #
        # 2026-09-04：使用者回報「複核數字按了不動」，我在開發機上怎麼測都
        # 是好的——兩邊其實在討論不同版本的程式，而**沒有任何辦法察覺**：
        # build 戳記只印在 pipeline 的 ACTIVITY 與 `--selftest` / `--report`
        # 這些 CLI 輸出裡，而「開啟一份舊的 .urdproj」這條路徑一次都不會
        # 經過它們。這正是 core/version.py 開頭寫的那個坑（2026-09-02 為此
        # 白跑兩趟），只是那次補的是診斷輸出，這次補的是 UI 本身。
        #
        # 放標題列：零版面成本、每一條路徑都看得到、截圖回報時自動附帶。
        from core.version import BUILD
        self.setWindowTitle("URD Studio  ·  build %s" % BUILD)
        # **刻意不經過 `T.sp()`。** 「UI 縮放」調的是控制項與字級大小，不是
        # OS 視窗本身要佔多少螢幕——那是兩件事，內容變大時本來就該靠捲動
        # 吸收（Upload / Export 頁的 QScrollArea、這裡的 URD 中欄都是為了
        # 這件事而做的）。以前這兩行也套了 `sp()`，於是縮放每調高一階，
        # `setMinimumSize()` 的下限就跟著變大；`rebuild_window()` 想用
        # `setGeometry(舊視窗尺寸)` 把視窗尺寸還原，但 Qt 不允許視窗小於
        # 目前的 minimumSize，尺寸會被強制夾到新的下限——畫面上看起來就是
        # 「調縮放，視窗自己被放大」（2026-09-04 使用者回報：這樣是對的嗎）。
        # 不是對的，維持固定的基準像素值即可。
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        self._handing_over = False
        self._build()
        # Ctrl+S：每一個桌面程式的存檔鍵。以前只有 TopBar 的 Save 按得到，
        # 而那顆按鈕在 Upload 頁是藏起來的 —— 鍵盤使用者根本不知道怎麼存。
        QShortcut(QKeySequence.Save, self, activated=self._save_shortcut)
        # Ctrl + / Ctrl - 是所有桌面應用的通用約定，使用者不必先找到設定選單
        QShortcut(QKeySequence.ZoomIn, self, activated=lambda: self._step_scale(+1))
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self._step_scale(+1))
        QShortcut(QKeySequence.ZoomOut, self, activated=lambda: self._step_scale(-1))
        QShortcut(QKeySequence("Ctrl+0"), self, activated=lambda: self._set_scale(1.0))

    # ------------------------------------------------------------------
    def _build(self):
        root = QWidget()
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        self.top = TopBar()
        self.top.btn_scale.clicked.connect(self._scale_menu)
        self.top.btn_open.clicked.connect(self._open)
        self.top.btn_save.clicked.connect(self._save)
        self.top.btn_new.clicked.connect(self._new)
        if self.provider_kind == "mock":
            # 假資料模式必須一眼可辨，否則使用者會把示範內容當成自己的分析結果
            self.top.provider.setText(tr("示範模式（內容為內建假資料，非你的逐字稿）"))
            # **不可以貼到標題列的下緣。** 有底色的標籤一碰到邊，
            # 就會把那條滿版的分隔線蓋掉一段（實測 x=1384..1641 那一截不見）。
            self.top.provider.setStyleSheet(
                T.with_tip("background:%s; color:%s; font-size:%dpx; font-weight:700;"
                "padding:3px 10px; border-radius:%dpx;"
                % (T.AMBER_SOFT, T.AMBER, T.FS_XS, T.R_PILL)))
            self.top.provider.setMaximumHeight(T.sp(26))
        else:
            self.top.provider.setText("AI Provider: t-Genie")
        rl.addWidget(self.top)

        self.stack = QStackedWidget()
        self.upload = UploadPage()
        self.upload.start_requested.connect(self.start_pipeline)
        self.upload.switch_to_intake.connect(lambda: self._enter_intake())
        self.processing = ProcessingPage()
        self.processing.cancel_requested.connect(self._cancel)
        self.processing.open_requested.connect(lambda: self._goto(PAGE_WORKBENCH))
        self.workbench = self._build_workbench()
        self.intake = IntakeFormPage()
        self.intake.switch_to_urd.connect(lambda: self._goto(PAGE_UPLOAD))
        self.intake.changed.connect(self._on_intake_changed)
        self.intake.build_urd_requested.connect(self._start_urd_from_intake)
        for w in (self.upload, self.processing, self.workbench, self.intake):
            self.stack.addWidget(w)
        rl.addWidget(self.stack, 1)
        self.setCentralWidget(root)

    def _build_workbench(self) -> QWidget:
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        self.tab_analysis = AnalysisTab()
        self.tab_urd = URDTab()
        self.tab_transcript = TranscriptTab()
        self.tab_export = ExportPage()
        self.tab_export.translate_requested.connect(self.start_translate)
        self.tab_export.change_location.connect(self.choose_workspace)
        # URD 放第一格。分頁順序是一種宣告：第一格放什麼，等於告訴使用者
        # 這個工具是做什麼的。AI Analysis 在第一格，它讀起來像評分器；
        # URD 在第一格，才是這個工具真正在賣的東西 —— 一份可追溯的文件（§11.1）。
        tabs.addTab(self.tab_urd, "URD")
        tabs.addTab(self.tab_analysis, "AI Analysis")
        tabs.addTab(self.tab_transcript, "Transcript")
        tabs.addTab(self.tab_export, "Export")
        # Intake Form 分頁**只在這次真的有產出時才插進來**（`_sync_intake_tab`）。
        # 建構時先建好 widget 但不 addTab：多數使用者不需要這份單子，
        # 而一個永遠是空的分頁會讓他們每次都要判斷一次「這是什麼、我要不要點」。
        self.tab_intake = IntakeTab()
        self.tab_intake.changed.connect(self._on_doc_changed)
        self.tab_intake.export_requested.connect(self._export_intake_from_tab)
        # **不要寫 setCurrentIndex(數字)。** 順序一動就會靜默跳到別的分頁，
        # 不報錯、看不出來 —— 與 engine 的 ST_* off-by-one 同一類坑。
        # 真正的落點在 _load_project() 依有沒有訪談決定，這裡只是開檔前的預設。
        tabs.setCurrentWidget(self.tab_urd)
        # 完整度統計掛在分頁列右側，而不是自己佔一列。
        # 三條堆疊的 chrome（標題列 / 分頁列 / 統計列）合計 200px，
        # 在 1280x800 上是整整 25% 的高度 —— 而垂直是捲動閱讀的那一軸。
        tabs.setCornerWidget(self.tab_urd.summary, Qt.TopRightCorner)
        tabs.currentChanged.connect(self._on_tab_changed)
        # 監看分頁列自己的 Resize / Show，而不是只靠 MainWindow.resizeEvent：
        # 工作台是 QStackedWidget 的一頁，視窗 resize 時它可能還沒被顯示過，
        # 那時量到的 tabs.width() 是舊的 —— 於是 1920 的視窗也會判定成
        # 「裝不下」，統計被藏起來而且不會再回來（之後沒有 resize 了）。
        tabs.installEventFilter(self)
        self.tabs = tabs

        self.tab_urd.goto_line.connect(self._goto_line)
        self.tab_urd.changed.connect(self._on_doc_changed)
        self.tab_analysis.jump_requested.connect(self._jump_to_field)
        self.tab_analysis.export_strategy.connect(self._export_strategy)
        # 追問清單的「已問」標記存在專案檔裡，改了就是一筆沒存的變更。
        self.tab_analysis.asked_changed.connect(self._on_doc_changed)
        self.tab_export.exported.connect(self._on_exported)
        self._exported = False
        return tabs

    # -- 分頁狀態 ----------------------------------------------------------
    def _refresh_tab_status(self):
        """分頁標籤前的狀態符號。**只標本地算得出來的狀態。**

        UI/UX 審查建議把分頁做成 1–5 的流程步驟、每一步標「完成」。沒有照做，
        理由是「完成」在這裡沒有誠實的定義：URD 要怎樣才算完成？那是使用者
        的判斷，我們編一個出來，等於在畫面上替他下結論。所以只標三件我們
        **確實知道**的事：

        * URD：還有沒有資料的欄位、或只有文件佐證的欄位 -> 琥珀點
        * Intake Form：還有空欄（包含兩個一定要人填的）-> 琥珀點
        * Export：這次開啟之後已經成功匯出過 -> 綠色勾

        AI Analysis 與 Transcript 不標：前者是判斷不是待辦，後者是參考資料。
        狀態點旁邊一律有 tooltip 講原因 —— 只有一個點而說不出為什麼，
        使用者會以為那是錯誤。
        """
        from core import completeness
        from .widgets.common import status_qicon
        from PyQt5.QtGui import QIcon
        tabs = getattr(self, "tabs", None)
        if tabs is None:
            return

        def put(w, kind, tip):
            i = tabs.indexOf(w)
            if i < 0:
                return
            tabs.setTabIcon(i, status_qicon(kind) if kind else QIcon())
            tabs.setTabToolTip(i, tip)

        doc = self.project.doc if self.project else None
        if doc is not None:
            ds = completeness.compute(doc)
            if ds.missing or ds.unconfirmed:
                parts = []
                if ds.missing:
                    parts.append(tr("%d 項沒有資料") % ds.missing)
                if ds.unconfirmed:
                    parts.append(tr("%d 項只有文件佐證、待訪談確認") % ds.unconfirmed)
                put(self.tab_urd, "dot", "，".join(parts))
            else:
                put(self.tab_urd, "", "")
        form = getattr(self.project, "intake", None) if self.project else None
        if form is not None:
            from core.intake import intake_gaps
            gaps = intake_gaps(form)
            self.tab_urd.summary.set_intake_gaps(gaps)
            self.tab_intake.set_gaps(gaps)
            put(self.tab_intake, "dot" if gaps else "",
                (tr("還有 %d 欄要填：%s") % (len(gaps), "、".join(gaps))) if gaps else "")
        put(self.tab_export, "done" if self._exported else "",
            tr("這次已經匯出過") if self._exported else "")

    def _export_intake_from_tab(self):
        """Intake 分頁的主要動作：到 Export，而且預覽就是這張單子。"""
        self.tabs.setCurrentWidget(self.tab_export)
        ex = self.tab_export
        if "intake" in ex.checks and not ex.checks["intake"].isChecked():
            ex.checks["intake"].setChecked(True)
        ex._focus("intake")

    def _on_exported(self, n: int):
        self._exported = n > 0
        self._refresh_tab_status()

    def _load_intake(self):
        self.tab_intake.set_form(getattr(self.project, "intake", None))
        self._sync_intake_tab()

    def _sync_intake_tab(self):
        """有 Intake Form 就把分頁插進來，沒有就拿掉。

        **插在 URD 前面（第一格），而且是預設落點**（2026-09-22 使用者要求）。
        勾了「同時產出 Intake Form」的人，下一步就是送單 —— Intake Form 是
        他這一趟真正要交出去的第一份東西，URD 是附在後面的完整規格。
        沒勾的人完全不受影響：這個分頁不存在，URD 仍然是第一格（§6.0）。

        **一律用 indexOf / insertTab，不要寫死索引。** 這個分頁會來會去，
        寫死索引的失效方式正是 §6.0 那條坑：不報錯、跳到別的分頁、
        而且截圖與稽核工具都看不出來。
        """
        has = getattr(self.project, "intake", None) is not None if self.project else False
        idx = self.tabs.indexOf(self.tab_intake)
        if has and idx < 0:
            self.tabs.insertTab(self.tabs.indexOf(self.tab_urd),
                                self.tab_intake, tr("Intake Form"))
        elif not has and idx >= 0:
            self.tabs.removeTab(idx)

    # -- pipeline --------------------------------------------------------
    def start_pipeline(self, meta: Meta, transcript, attachments=None, qa_docs=None,
                       want_intake: bool = False):
        """`transcript` 可以是一份，也可以是一串（第二輪訪談）——
        收斂的動作在 `PipelineWorker` 裡做，這裡只是把使用者選的東西轉交。"""
        # **可能作法（Solution Preview）每次都跑**，不給使用者勾（2026-09-22
        # 使用者決定）：每一份 URD 最後都會進開發團隊，「會以什麼方式被實現」
        # 是每個人都該在送件前看一眼的東西，不是少數人的進階選項。
        # engine 那一側仍保留 `want_solution` 參數 —— 驗收工具要能驗「沒跑時
        # 畫面長什麼樣」，而舊的 .urdproj 本來就沒有這一段。
        want_solution = True
        # reset 要先知道這次跑哪幾個選配步驟，否則那幾列會先出現再消失。
        self.processing.reset(want_intake=want_intake, want_solution=want_solution)
        self._goto(PAGE_PROCESSING)

        provider = build_provider(self.provider_kind)
        self.thread = QThread(self)
        self.worker = PipelineWorker(meta, transcript, provider,
                                     attachments=attachments or [],
                                     qa_docs=qa_docs or [],
                                     want_intake=want_intake,
                                     want_solution=want_solution)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.step_started.connect(self.processing.on_step_started)
        self.worker.step_progress.connect(self.processing.on_step_progress)
        self.worker.step_finished.connect(self.processing.on_step_finished)
        self.worker.log.connect(self.processing.on_log)
        self.worker.counters.connect(self.processing.on_counters)
        self.worker.run_dir_ready.connect(self.processing.set_run_dir)
        self.worker.overall.connect(self.processing.on_overall)
        self.worker.terms_proposed.connect(self._on_terms_proposed)
        self.worker.terms_timed_out.connect(self._on_terms_timed_out)
        self.worker.finished.connect(self._on_finished)
        self.worker.failed.connect(self._on_failed)
        self.thread.start()

    def start_translate(self, lang: str):
        """把目前這份 URD 翻成另一個語言。**不是重跑 pipeline。**

        翻譯是 canonical 的視圖（docs/設計_翻譯視圖.md）：需求條數、REQ-ID、
        source / confidence / evidence 全部是複製來的，翻譯動不到它們。

        跟 pipeline 一樣跑在自己的 QThread 上（鐵則 2）—— provider 的
        start / send / close 都必須在建立它的那個執行緒裡發生。
        """
        if not self.project or self.tr_thread is not None:
            return
        from core import translate as tr_mod
        n = len(tr_mod.iter_paths(self.project.doc))
        if not n:
            QMessageBox.information(self, tr("翻譯"),
                                    tr("這份文件沒有可以翻譯的內容。"))
            return

        self.tab_export.btn_translate.setEnabled(False)
        self.tab_export.status.setText(tr("翻譯中…共 %d 段，請不要關閉視窗。") % n)

        provider = build_provider(self.provider_kind)
        self.tr_thread = QThread(self)
        self.tr_worker = TranslateWorker(self.project.doc, lang, provider)
        self.tr_worker.moveToThread(self.tr_thread)
        self.tr_thread.started.connect(self.tr_worker.run)
        self.tr_worker.progress.connect(
            lambda i, t: self.tab_export.status.setText(
                tr("翻譯中… 第 %d / %d 批") % (i, t)))
        self.tr_worker.finished.connect(lambda m: self._on_translated(lang, m))
        self.tr_worker.failed.connect(self._on_translate_failed)
        self.tr_thread.start()

    def _on_translated(self, lang: str, texts):
        from core import translate as tr_mod
        from datetime import datetime
        self._end_translate()
        if not texts:
            self.tab_export.status.setText(tr("翻譯沒有回傳任何內容。"))
            return
        tr_mod.record(self.project.doc, lang, texts,
                      when=datetime.now().isoformat(timespec="seconds"))
        self.project.dirty = True
        st = tr_mod.status(self.project.doc, lang)
        bad = tr_mod.verify(self.project.doc, lang)
        n_bad = sum(len(v) for v in bad.values())
        self.tab_export.refresh_languages()
        # 翻完自動切過去：使用者按這顆按鈕就是為了看那個版本。
        idx = self.tab_export.lang_combo.findData(lang)
        if idx >= 0:
            self.tab_export.lang_combo.setCurrentIndex(idx)
        msg = tr("翻譯完成：%d 段。") % len(st["ok"])
        if st["missing"]:
            msg += tr("　%d 段沒有翻到，會以原文輸出。") % len(st["missing"])
        if n_bad:
            # **檢查沒過要講出來，而且要講是哪一類。** 數字或術語在翻譯中
            # 蒸發是這份文件將來對不回原文的主因（Emma #10 #19 #20 #25）。
            parts = [k for k, v in bad.items() if v]
            msg += tr("　有 %d 項本地檢查沒過（%s），請在預覽裡確認。") % (
                n_bad, "、".join(parts))
        self.tab_export.status.setText(msg)
        toast(self, msg, "warn" if (st["missing"] or n_bad) else "done")

    def _on_translate_failed(self, err: str):
        self._end_translate()
        self.tab_export.status.setText(tr("翻譯失敗：%s") % err)
        toast(self, tr("翻譯失敗：%s") % err, "warn")

    def _end_translate(self):
        self.tab_export.btn_translate.setEnabled(True)
        if self.tr_thread is not None:
            self.tr_thread.quit()
            self.tr_thread.wait(3000)
            self.tr_thread = None
            self.tr_worker = None

    def _on_terms_proposed(self, candidates):
        """worker 在等這個回覆，無論使用者按什麼都必須呼叫 set_terms 喚醒它。

        這一關卡在 8 步驟裡的第 2 步——使用者按下 Start Analysis 後心裡想的
        是「離開座位等 10-20 分鐘」，但 pipeline 幾乎立刻就會停在這裡等人。
        如果視窗當下不是最上層焦點，代表使用者很可能已經離開；
        `QApplication.alert()` 讓工作列圖示閃爍，是不需要任何新相依、
        跨平台都有效的最低成本提醒（Slack / VSCode 等待使用者回應時是同一招）。
        """
        if not self.isActiveWindow():
            from PyQt5.QtWidgets import QApplication
            QApplication.alert(self, 0)
        timeout_s = getattr(self.worker, "terms_timeout_s", 0) if self.worker else 0
        dlg = TermsDialog(candidates, self, timeout_s=timeout_s)
        self._terms_dlg = dlg
        try:
            dlg.exec_()
            result = dlg.result_candidates()
        except Exception:                                   # noqa: BLE001
            result = []
        finally:
            self._terms_dlg = None
            if self.worker:
                self.worker.set_terms(result)

    def _on_terms_timed_out(self):
        """worker 等不到回覆、已經自己往下走了：把對話框收掉。

        不收的話畫面上留著一個按什麼都沒有作用的對話框，使用者回來按了
        「套用並繼續」，以為校正生效了，其實 worker 早就略過了。
        `set_terms()` 照樣會在 `_on_terms_proposed` 的 finally 裡被叫到，
        worker 那邊已經拿快照走了，晚到的結果不會被讀進去。
        """
        dlg = self._terms_dlg
        if dlg is not None:
            dlg.reject()
        self.processing.append_log("warn", tr("專有名詞確認逾時，已略過校正，分析繼續進行。"))

    def _cancel(self):
        if self.worker and self.thread and self.thread.isRunning():
            self.worker.cancel()
            self.processing.append_log("warn", tr("已送出取消要求，等待目前呼叫結束…"))
        else:
            self._goto(PAGE_UPLOAD)

    def _stop_thread(self):
        if self.thread:
            self.thread.quit()
            self.thread.wait(3000)
            self.thread = None
            self.worker = None

    def _on_finished(self, project: Project):
        """跑完就**自動進工作台**，不要停在 Processing 頁等使用者按按鈕。

        一次分析要十幾到二十分鐘，使用者不會盯著看。回到位子上看到一頁
        綠色的「Ready」而東西在別的地方，等於多一個沒有理由的步驟 ——
        而這個工具賣的就是「今天就能拿去用」。

        唯一的例外是有分頁載入失敗：那些訊息只印在 Processing 的 log 裡，
        自動切走就等於把唯一的錯誤訊息藏起來。那時候留在原地，
        「進入工作台」的按鈕仍然在。
        """
        self._stop_thread()
        self.project = project
        self.processing.set_ready()
        if not self._load_project():
            self._goto(PAGE_WORKBENCH)

    def _on_failed(self, msg: str):
        # 回饋代碼要在 `_stop_thread()` **之前**組：它會把 worker 設成 None，
        # 而失敗時「用了哪些素材、runs 在哪」只有 worker 知道。
        code = ""
        if self.worker is not None:
            try:
                from core import feedback
                code = feedback.from_worker(self.worker, self.processing.current_step())
            except Exception:                                  # noqa: BLE001
                code = ""                # 組不出來就不顯示那顆鈕，絕不讓失敗處理本身再失敗
        self._stop_thread()
        self.processing.set_failed(msg)
        self.processing.set_feedback_code(code)

    # -- project ---------------------------------------------------------
    def _load_project(self):
        """把產出灌進四個分頁。

        每個分頁各自 try/except：pipeline 已經跑了十幾分鐘且結果早已存檔，
        不該因為某一個分頁的渲染錯誤就讓整個視窗掛掉、使用者什麼都看不到。
        失敗的分頁會在 Processing 的 log 留下訊息，其餘照常可用。

        回傳有幾個分頁載入失敗 —— 呼叫端要靠它決定「跑完之後要不要
        自動切到工作台」：有錯誤訊息時留在 Processing 頁，使用者才看得到。
        """
        if not self.project:
            return 0
        doc = self.project.doc
        # Upload 頁靠它把回填的追問表對回「這一題本來要補哪一欄」。
        # 沒有也不影響讀取，只是少了本地的落點對照（見 core/qa.py）。
        self.upload.prev_doc = doc
        failed = 0
        for name, fn in (
                ("AI Analysis", lambda: self.tab_analysis.set_document(
                    doc, getattr(self.project, "solution", None), self.project.docs(),
                    asked=self.project.asked)),
                ("URD", lambda: self.tab_urd.set_document(doc, self.project.docs())),
                # 走 docs() 而不是 project.transcript：第二輪以後的逐字稿、
                # 參考附件與回填的追問表都在 others 裡，只傳主逐字稿的話
                # 它們在這個分頁完全看不到，而且不會拋錯（2026-09-15 回報）。
                ("Transcript", lambda: self.tab_transcript.set_data(self.project.docs(), doc)),
                ("Export", lambda: self.tab_export.set_project(self.project)),
                # 分頁的插入與移除也包在同一個 try 裡：它會動到分頁列，
                # 而分頁列壞掉會讓其他三個分頁一起看不到。
                ("Intake Form", self._load_intake)):
            try:
                fn()
            except Exception as e:                              # noqa: BLE001
                failed += 1
                self.processing.append_log(
                    "error", tr("%s 分頁載入失敗：%s: %s") % (name, type(e).__name__, e))
        # 沒有訪談逐字稿時，主產出是訪談大綱（在 AI Analysis 分頁），
        # 不是 URD —— 那時候的 URD 只是一份 0/6 的草稿，落在上面會讓人
        # 以為那就是成果。這正是 §11.6 禁止的「變弱而畫面照舊」。
        # 有 Intake Form 就落在它上面：勾了它的人，這一趟要交出去的就是它。
        self._exported = False
        self._refresh_tab_status()
        if self.tabs.indexOf(self.tab_intake) >= 0:
            self.tabs.setCurrentWidget(self.tab_intake)
        else:
            self.tabs.setCurrentWidget(
                self.tab_urd if doc.has_interview() else self.tab_analysis)
        # 文件身分（URD-ID / 部門 / 日期）跟專案標題放在一起 ——
        # 它們本來就是同一類資訊，而且省下統計條的寬度給分頁列。
        self.top.set_identity(doc.meta.title,
                              (doc.meta.urd_id, doc.meta.department, doc.meta.date))
        self.top.btn_save.setVisible(True)
        self.top.btn_new.setVisible(True)
        self.active_kind = "urd"
        self._on_tab_changed(0)
        return failed

    def eventFilter(self, obj, ev):
        if obj is getattr(self, "tabs", None) and ev.type() in (
                QEvent.Resize, QEvent.Show):
            self._fit_tab_corner()
        return super().eventFilter(obj, ev)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_tab_corner()

    def _on_tab_changed(self, _index: int):
        # 確認度統計是本地決定性計算，不快取；使用者可能在 URD 分頁編輯完
        # 才切過來，這裡是唯一保證「看到的數字是最新的」的地方。
        if self.tabs.currentWidget() is self.tab_export:
            self.tab_export.refresh_confirmation()
        # 右上角的統計與兩顆側欄開關只在 URD 分頁有意義；Intake 分頁換成它
        # 自己的「N 欄要填」，其他分頁什麼都不掛（見 SummaryBar.set_context）。
        strip = getattr(self.tab_urd, "summary", None)
        if strip is None:
            return
        cur = self.tabs.currentWidget()
        strip.set_context("urd" if cur is self.tab_urd
                          else "intake" if cur is self.tab_intake else "other")
        self._fit_tab_corner()

    def _fit_tab_corner(self):
        """分頁列裝不下統計條時，先丟三個來源計數。

        判斷用的是「全部顯示需要多少」而不是「現在有多寬」——
        後者會因為藏了東西而變窄、變窄又判定裝得下，於是每次 resize
        都在兩個狀態之間跳。
        """
        strip = getattr(self.tab_urd, "summary", None)
        if strip is None or not hasattr(self, "tabs"):
            return
        avail = self.tabs.width() - self.tabs.tabBar().sizeHint().width() - T.S5
        strip.set_compact(strip.full_width() > max(0, avail))

    def _on_doc_changed(self):
        if self.project:
            self.project.dirty = True
            self.top.btn_save.setText("Save *")
        # Export 頁的「N/M 項已確認」以前只在切到那一頁時重算，於是在 URD
        # 分頁按了確認、切過去、再切回來的路徑上會看到舊數字
        # （2026-09-04 使用者回報「點了已確認，這段文字也沒有動態調整」）。
        # 它是本地決定性計算、成本可忽略，沒有理由不即時更新。
        self.tab_export.refresh_confirmation()
        # AI Analysis 的「已處理」與導覽的完成狀態跟著 URD 的修改走。
        self.tab_analysis.refresh_progress()
        self._refresh_tab_status()

    # -- UI 縮放 ---------------------------------------------------------
    def _scale_menu(self):
        """文字大小與介面語言合併成同一個選單。

        兩者都需要重建視窗才會生效，操作代價相同；分成兩顆按鈕只會讓
        TopBar 更擁擠，而使用者調整這兩項的頻率都很低。
        """
        menu = QMenu(self)
        menu.addSection(tr("文字大小"))
        for f in T.SCALE_STEPS:
            act = QAction("%s　%d%%" % (T.SCALE_LABELS.get(f, ""), round(f * 100)),
                          self, checkable=True)
            act.setChecked(abs(f - T.UI_SCALE) < 0.01)
            act.triggered.connect(lambda _c=False, v=f: self._set_scale(v))
            menu.addAction(act)

        langs = i18n.available()
        if len(langs) > 1:
            menu.addSeparator()
            menu.addSection(tr("介面語言"))
            cur = i18n.current()
            for l in langs:
                act = QAction(l.label, self, checkable=True)
                act.setChecked(l.code == cur)
                act.triggered.connect(lambda _c=False, v=l.code: self._set_ui_lang(v))
                menu.addAction(act)

        menu.addSeparator()
        # **只有一顆。** 以前這裡有兩項（設定存放位置、開啟資料夾），而且
        # 「產出資料夾」開的其實是專案檔的位置 —— 匯出的 PDF 不一定在那裡。
        # 每個專案有了自己的資料夾之後，「存哪裡」不再是每次要回答的問題，
        # 根位置的設定因此降級到 Export 頁那一行說明後面（一個入口就好）。
        act = QAction(tr("開啟專案資料夾"), self)
        act.triggered.connect(lambda: self._reveal(self._project_folder()))
        menu.addAction(act)

        menu.exec_(self.top.btn_scale.mapToGlobal(
            self.top.btn_scale.rect().bottomLeft()))

    def _project_folder(self) -> str:
        """目前這份專案的資料夾；還沒有專案就開根目錄。"""
        if self.project is not None:
            try:
                return self.project.folder()
            except Exception:                                  # noqa: BLE001
                pass
        return workspace_dir()

    def choose_workspace(self):
        """讓使用者自己決定 `.urdproj` 放哪裡。

        **只有專案檔開放選位置。** 它是使用者要拿去開、去寄的東西；
        `runs/` 是診斷產物，跟著 exe 走就好。而憑證（`.browser_profile`）
        與個人設定永遠留在 `%LOCALAPPDATA%`，不跟著這裡的選擇走 ——
        放到程式旁邊等於多人共用同一份 SSO 登入狀態（鐵則 8）。
        """
        cur = workspace_dir()
        d = QFileDialog.getExistingDirectory(self, tr("選擇專案檔存放位置"), cur)
        if not d:
            return
        from core.project import _writable
        if not _writable(d):
            QMessageBox.warning(self, tr("無法寫入"),
                                tr("這個資料夾寫不進去，位置沒有變更：\n%s") % d)
            return
        settings.set_value("workspace_dir", d)
        # 改完要立刻反映在 Export 頁那一行，否則使用者剛按完「變更…」，
        # 畫面卻還寫著舊位置 —— 他會以為沒有生效（這個專案吃過三次虧）。
        try:
            self.tab_export._sync_location()
        except Exception:                                      # noqa: BLE001
            pass
        QMessageBox.information(
            self, tr("已變更"),
            tr("之後的專案檔會存到：\n%s\n\n"
               "已經存在舊位置的檔案不會自動搬家，用 Open 仍然開得起來。") % d)

    def _reveal(self, path: str):
        from PyQt5.QtCore import QUrl
        from PyQt5.QtGui import QDesktopServices
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _set_ui_lang(self, code: str):
        """切換介面語言。與縮放一樣需要重建視窗才會生效。"""
        if code == i18n.current():
            return
        if self.thread is not None and self.thread.isRunning():
            QMessageBox.information(
                self, tr("分析進行中"),
                tr("AI 分析執行期間無法調整介面大小，請等分析完成後再試。"))
            return
        settings.set_value("ui_lang", code)
        rebuild_window(self, T.UI_SCALE, code)

    def _step_scale(self, direction: int):
        steps = T.SCALE_STEPS
        idx = min(range(len(steps)), key=lambda i: abs(steps[i] - T.UI_SCALE))
        self._set_scale(steps[max(0, min(len(steps) - 1, idx + direction))])

    def _set_scale(self, factor: float):
        """套用新的縮放並重建視窗。

        widget 是在建構時讀取字級與間距常數的，事後修改不會回溯生效，
        所以唯一可靠的作法是整個視窗重建。專案狀態會原封不動搬過去，
        不必重跑分析。
        """
        if abs(factor - T.UI_SCALE) < 0.01:
            return
        if self.thread is not None and self.thread.isRunning():
            QMessageBox.information(
                self, tr("分析進行中"),
                tr("AI 分析執行期間無法調整介面大小，請等分析完成後再試。"))
            return
        settings.set_value("ui_scale", factor)
        rebuild_window(self, factor)

    def _open(self):
        """開啟既有的 .urdproj 或 .intakeform。

        一次分析要跑十幾分鐘且會耗用 t-Genie 額度，結果必須能重複開啟檢視與續編，
        不能只存在於當次的程式生命週期裡。Intake Form 沒有 AI 呼叫成本，
        但同一個道理：War Room Team 沒填完，隔天要能接著填。
        """
        if not self._confirm_discard(tr("目前的變更尚未儲存，確定要開啟另一個檔案？")):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("開啟"), workspace_dir(),
            "URD Project (*.urdproj);;Intake Form (*.intakeform)")
        if not path:
            return
        if os.path.splitext(path)[1].lower() == INTAKE_EXT:
            try:
                form = intake_mod.load(path)
            except Exception as e:                              # noqa: BLE001
                QMessageBox.warning(self, tr("無法開啟"),
                                    "%s\n\n%s: %s" % (path, type(e).__name__, e))
                return
            self.processing.reset()
            self.processing.append_log("info", tr("已開啟 Intake Form：%s") % path)
            self._enter_intake(form, path)
            return
        try:
            project = Project.load(path)
        except Exception as e:                                  # noqa: BLE001
            QMessageBox.warning(self, tr("無法開啟"),
                                "%s\n\n%s: %s" % (path, type(e).__name__, e))
            return
        self.project = project
        self.processing.reset()
        self.processing.append_log("info", tr("已開啟專案：%s") % path)
        self._load_project()
        self._goto(PAGE_WORKBENCH)

    def has_unsaved(self) -> bool:
        return bool(self.project and self.project.dirty) or \
            bool(self.active_kind == "intake" and self.intake.dirty)

    def _ask_unsaved(self, message: str) -> str:
        """問使用者有沒存的變更怎麼辦。回傳 "save" / "discard" / "cancel"。

        **三個選項，不是兩個。** 以前只有「是／否」：使用者想要的通常是
        「先存再繼續」，而那個選項不存在，只好按取消、去按 Save、再重來一次。
        預設鍵是「儲存」—— 按 Enter 的人不該因此丟掉東西。
        """
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(tr("尚未儲存"))
        box.setText(message)
        b_save = box.addButton(tr("儲存"), QMessageBox.AcceptRole)
        b_drop = box.addButton(tr("不儲存"), QMessageBox.DestructiveRole)
        box.addButton(tr("取消"), QMessageBox.RejectRole)
        # 按鈕階層照 theme.BUTTON_TIERS：預設的「儲存」是主要動作，
        # 會丟東西的「不儲存」用 Danger —— 三顆長得一樣的話，
        # 預設鍵是哪一顆、哪一顆會丟資料，都看不出來。
        # addButton() 時已經套過一次樣式，改了 objectName 要重新套才會生效。
        for b, name in ((b_save, "Primary"), (b_drop, "Danger")):
            b.setObjectName(name)
            b.style().unpolish(b)
            b.style().polish(b)
        box.setDefaultButton(b_save)
        box.exec_()
        hit = box.clickedButton()
        if hit is b_save:
            return "save"
        if hit is b_drop:
            return "discard"
        return "cancel"

    def _confirm_discard(self, message: str) -> bool:
        """可以繼續（開新檔、開別的檔、關掉）的話回 True。"""
        if not CONFIRM_UNSAVED or not self.has_unsaved():
            return True
        choice = self._ask_unsaved(message)
        if choice == "save":
            return self._save()
        return choice == "discard"

    def _save_shortcut(self):
        """Ctrl+S。沒有東西可存的時候（Upload 頁、什麼都還沒開）安靜地不做事。"""
        if self.project is not None or self.active_kind == "intake":
            self._save()

    def _save(self) -> bool:
        """存檔。回傳有沒有存成功 —— 關閉前的「儲存」要靠它決定能不能關。

        **寫不進去要講出來。** 以前例外會直接往上拋：按 Save 沒反應、
        關閉時選「儲存」則可能在沒存到的情況下照樣關掉。
        """
        try:
            if self.active_kind == "intake":
                path = self.intake.save()
                if not path:
                    return False
                self.top.btn_save.setText("Save")
                self.top.set_identity(self.intake.form.meta.title or tr("Intake Form"))
                self.processing.append_log("info", tr("已儲存：%s") % path)
                toast(self, tr("已儲存：%s") % os.path.basename(path))
                return True
            if not self.project:
                return False
            path = self.project.save()
        except Exception as e:                                  # noqa: BLE001
            QMessageBox.warning(self, tr("儲存失敗"),
                                tr("檔案沒有存進去，變更還在畫面上：\n%s: %s")
                                % (type(e).__name__, e))
            return False
        self.top.btn_save.setText("Save")
        self.processing.append_log("info", tr("已儲存：%s") % path)
        # 以前只寫進 Processing 頁的 log —— 使用者人在工作台，根本看不到。
        toast(self, tr("已儲存：%s") % os.path.basename(path))
        return True

    def _new(self):
        if not self._confirm_discard(tr("目前的變更尚未儲存，確定要開始新的分析？")):
            return
        self.project = None
        self.active_kind = ""
        self.intake.new_form()
        self.top.btn_save.setVisible(False)
        self.top.btn_new.setVisible(False)
        self.top.set_identity("")
        self._goto(PAGE_UPLOAD)

    # -- Intake Form -------------------------------------------------------
    def _enter_intake(self, form=None, path: str = ""):
        """切到 Intake Form 頁。

        `form` 為 None 時**不重置**——這是從 Upload 頁的切換鈕過來的路徑，
        使用者可能已經填了一半又切去看 URD 那邊，切換頁面不該把資料清掉。
        真正要「開始一份新的 Intake Form」的路徑是 `_new()`，
        那裡會明確呼叫 `self.intake.new_form()`。
        """
        if form is not None:
            self.intake.load_form(form, path)
        self.active_kind = "intake"
        self.top.set_identity(self.intake.form.meta.title or tr("Intake Form"))
        self.top.btn_save.setVisible(True)
        self.top.btn_new.setVisible(True)
        self._goto(PAGE_INTAKE)

    def _on_intake_changed(self):
        if self.active_kind == "intake":
            self.top.btn_save.setText("Save *")

    def _start_urd_from_intake(self, form):
        """Intake Form 到 URD 的單向橋樑（見 core/intake.build_urd_seed）。

        不經過 AI pipeline：Intake Form 的內容已經是結構化資料，
        直接組成一份「未經訪談確認」的 URD 草稿最快，也最誠實——
        跑一次 AI 呼叫只會讓使用者多等，卻不會讓這些欄位變得更可信。
        """
        doc = build_urd_seed(form)
        self.project = Project(doc=doc, transcript=TranscriptDoc())
        self.processing.reset()
        self.processing.append_log(
            "info",
            tr("已從 Intake Form %s 建立 URD 草稿（未經訪談確認）。") % form.meta.intake_id)
        self._load_project()
        self._goto(PAGE_WORKBENCH)

    # -- navigation ------------------------------------------------------
    def _goto(self, page: int):
        self.stack.setCurrentIndex(page)

    def _goto_line(self, ref: str):
        self.tabs.setCurrentWidget(self.tab_transcript)
        self.tab_transcript.goto(ref)

    def _jump_to_field(self, section: str, field: str):
        self.tabs.setCurrentWidget(self.tab_urd)
        self.tab_urd.focus_field(section, field)

    def _export_strategy(self):
        self.tab_export.export_strategy()

    def closeEvent(self, e):
        """關掉之前先問兩件事：分析還在跑嗎、有沒有沒存的變更。

        兩件都是「關掉就回不來」：一次分析十幾到二十分鐘，改過的欄位沒存就
        不見了。以前這裡只負責停掉背景工作，兩件都不問。
        """
        if CONFIRM_UNSAVED and not self._handing_over:
            if self.thread is not None and self.thread.isRunning():
                r = QMessageBox.question(
                    self, tr("分析還在進行"),
                    tr("關掉視窗會中斷這次分析，已經跑的部分不會留下來。確定要關閉嗎？"),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if r != QMessageBox.Yes:
                    e.ignore()
                    return
            elif not self._confirm_discard(tr("有尚未儲存的變更。關閉前要先儲存嗎？")):
                e.ignore()
                return
        if self.worker:
            self.worker.cancel()
        self._stop_thread()
        super().closeEvent(e)
