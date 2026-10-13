"""Intake Form 分頁 —— 這次分析順便產出的「送 IT 初步需求單」。

**跟 `ui/w_intake.py` 是兩個不同的東西，不要合併：**

| | `w_intake.py` | 這一頁 |
|---|---|---|
| 形狀 | 從零填一張空白表 | 看 AI 整理好的內容，補兩格 |
| 場景 | 還沒訪談就要送單 | 訪談完，跟 URD 一起送出去 |
| 入口 | 目前收起來（`SHOW_INTAKE_ENTRY`） | Upload 頁勾「同時產出 Intake Form」|

合併的代價是這一頁會變成「一張大部分欄位已經填好、但看起來仍然像空白
表單」的東西 —— 而這一頁真正要回答的問題只有三個：AI 整理出什麼、
**哪些訪談裡沒談到**、還有哪兩格必須我自己填。

## 這一頁的三條規則

1. **沒談到的欄位要明講「訪談中沒有談到」，不是留白。**
   留白讀起來像「還沒載入」或「工具壞了」；明講它才是一個有用的訊號
   （§11.6：產出的宣稱強度必須跟著輸入變）。
2. **兩個人工欄位要一眼看得出來是人要填的。** `wish_priority` 與
   `approving_manager` 由 AI 一律留空（`engine._build_intake()` 本地
   強制清空），這一頁用琥珀色標「需要你填」。
3. **改得動。** AI 整理的東西不會每次都對，而這張表是要送出去的。
"""

from __future__ import annotations

from core.i18n import tr
from core.intake import (IntakeForm, KPI_POINT_COUNT, pain_point_options,
                         scope_options)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QLineEdit,
                             QScrollArea, QVBoxLayout, QWidget)

from . import theme as T
from .widgets.common import card, edit_box, hline, label, reading_column, spacer

# 與 w_intake.py 用同一個字串。兩邊都是「清單之外的自填項」，
# 換掉其中一個會讓同一份 .urdproj 在兩個入口顯示不一樣。
OTHERS = "Others"

PRIORITY_CHOICES = ("High", "Medium", "Low")


class IntakeTab(QWidget):
    """工作台的 Intake Form 分頁。"""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.form: IntakeForm = IntakeForm.blank()
        self._loading = False
        self._scope_checks = {}
        self._pain_checks = {}
        self._kpi_boxes = []
        self._build()

    # ------------------------------------------------------------------
    # 版面照公司 Intake Form 範本（2026-10-13 使用者要求）：
    #
    #     ┌ Background ／ Request ┐ ┌ Scope ┐
    #     ┌ Pain-point ┐ ┌ Benefit (KPI) ┐ ┌ System wish date ┐
    #
    # 使用者拿這張表去送件時，畫面跟他平常填的範本長得一樣，就不用重新對位。
    # 卡片寬度：上層各半、下層各三分之一，外欄 `READ_MAX_WIDE`（跟 AI Analysis
    # 同一個寬度）。Background 那一格因此約 30 個全形字一行，仍在中文舒適區。
    #
    # **窄的時候改單欄**（`NARROW_W`）：1280 的筆電或縮放 1.5 時，三欄每欄只剩
    # 兩百多 px，勾選項的英文會被切掉（QCheckBox 不換行也不截斷）。
    NARROW_W = 900

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 與 URD 分頁同一個處理：捲軸出現／消失會讓置中的欄位移，
        # 永遠保留軌道就不會跳（§6.9）。
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        holder, col, cl = reading_column(T.READ_MAX_WIDE, margin=T.S4, spacing=T.S3)
        self._col = cl
        self._column = col

        cl.addWidget(label(tr("送 IT 的初步需求單"), "H2"))
        self.lb_intro = label(
            tr("由同一份逐字稿整理。送出前請確認內容，並補上標示「需要你填」的兩欄。"),
            "Muted")
        self.lb_intro.setWordWrap(True)
        cl.addWidget(self.lb_intro)

        self.card_bg = self._card(self._section_background)
        self.card_scope = self._card(self._section_scope)
        self.card_pain = self._card(self._section_pain)
        self.card_kpi = self._card(self._section_kpi)
        self.card_wish = self._card(self._section_wish)

        grid_host = QWidget()
        grid_host.setStyleSheet("background: transparent;")
        self._grid = QGridLayout(grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)   # Qt 預設 9px（§6.9）
        self._grid.setHorizontalSpacing(T.S4)
        self._grid.setVerticalSpacing(T.S4)
        self._narrow = None
        self._place_cards(narrow=False)
        cl.addWidget(grid_host)

        cl.addStretch(1)
        scroll.setWidget(holder)
        lay.addWidget(scroll)

    def _card(self, fill):
        frame, cl = card(spacing=T.S2)
        # 卡片高度跟著同一列最高的那張走（grid 會拉齊），內容靠上。
        fill(cl)
        cl.addStretch(1)
        return frame

    def _place_cards(self, narrow: bool):
        """寬：6 欄格線。上層 Background／Request 佔 4 欄，右緣對齊下層
        Pain-point＋Benefit；Scope 佔 2 欄，跟 System wish date 同寬（2026-10-13
        使用者要求）。下層三張各佔 2。窄：一欄由上往下。"""
        if narrow == self._narrow:
            return
        self._narrow = narrow
        g = self._grid
        cards = (self.card_bg, self.card_scope, self.card_pain, self.card_kpi, self.card_wish)
        for c in cards:
            g.removeWidget(c)
        for i in range(6):
            g.setColumnStretch(i, 0)
        if narrow:
            for r, c in enumerate(cards):
                g.addWidget(c, r, 0, 1, 6)
        else:
            g.addWidget(self.card_bg, 0, 0, 1, 4)
            g.addWidget(self.card_scope, 0, 4, 1, 2)
            g.addWidget(self.card_pain, 1, 0, 1, 2)
            g.addWidget(self.card_kpi, 1, 2, 1, 2)
            g.addWidget(self.card_wish, 1, 4, 1, 2)
        for i in range(6):
            g.setColumnStretch(i, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # 用**這次事件的新寬度**推算欄寬，不能讀 `self._column.width()`：
        # resizeEvent 進來的時候子 layout 還沒重排，讀到的是上一次的寬度，
        # 於是縮窄時永遠判定成「還很寬」（驗收實測）。欄寬 = 新寬度扣掉
        # 兩側邊距與捲軸，再以外欄上限封頂；門檻跟著縮放（`T.sp`）。
        avail = e.size().width() - 2 * T.S4 - self.style().pixelMetric(
            self.style().PM_ScrollBarExtent)
        w = min(avail, T.READ_MAX_WIDE)
        self._place_cards(narrow=w < T.sp(self.NARROW_W))

    # -- 各區塊 ---------------------------------------------------------
    def _head(self, cl, title: str, hint: str = "", gap: int = 0):
        """卡片標題是**視覺錨點**：深色、加粗、比內文大一階（H3）。
        說明用 Muted（不是 Faint）：它講的是這一格該填什麼，要讀得到。
        `gap` 給同一張卡片裡的第二個區塊（Background 下面的 Request）。"""
        if gap:
            cl.addWidget(spacer(gap))
        cl.addWidget(label(title, "H3"))
        if hint:
            h = label(hint, "Muted")
            h.setWordWrap(True)
            cl.addWidget(h)

    def _empty_note(self) -> "QWidget":
        """「訪談中沒有談到」。**留白不夠，要明講。**

        一個空欄位有兩種可能的讀法：「訪談沒問到」與「工具沒跑出來」。
        前者是使用者該去追問的線索，後者會讓他不信任整份產出 ——
        而兩者在畫面上長得一模一樣，所以一定要由我們講出是哪一種。
        """
        lb = label(tr("訪談中沒有談到，這一欄留空。"), "Faint")
        lb.setWordWrap(True)
        lb.setStyleSheet("color:%s; font-size:%dpx;" % (T.AMBER, T.FS_XS))
        return lb

    def _section_background(self, cl):
        self._head(cl, "Background", tr("為什麼需要做這件事，1–3 點業務脈絡。"))
        # 1–3 點、每點一行，三行剛好；URD 欄位那條「至少 5 行」是給長段落的。
        self.box_background = edit_box("", rows=3, min_rows=3)
        self.box_background.textChanged.connect(self._on_edit)
        # 卡片在格線裡會被拉到同一列最高的高度；QTextEdit 預設會吃掉多出來的
        # 空間，三行的框就變成十行高。固定在自己算出來的高度。
        self.box_background.setMaximumHeight(self.box_background.minimumHeight())
        cl.addWidget(self.box_background)
        self.lb_bg_empty = self._empty_note()
        cl.addWidget(self.lb_bg_empty)

        self._head(cl, "Request", tr("希望 IT 協助做什麼，每行一點。"), gap=T.S3)
        self.box_request = edit_box("", rows=3, min_rows=3)
        self.box_request.textChanged.connect(self._on_edit)
        self.box_request.setMaximumHeight(self.box_request.minimumHeight())
        cl.addWidget(self.box_request)
        self.lb_req_empty = self._empty_note()
        cl.addWidget(self.lb_req_empty)

    def _section_scope(self, cl):
        self._head(cl, "Scope",
                   tr("影響到哪些人、哪些地區（組織範圍，不是 URD 的功能範圍）。"))
        # 跟 System wish date 同寬（三分之一），一欄排下來才不會把英文切掉。
        self._scope_checks = self._checks(cl, scope_options(), cols=1)
        self.lb_scope_empty = self._empty_note()
        cl.addWidget(self.lb_scope_empty)
        self.in_scope_other = QLineEdit()
        self.in_scope_other.setPlaceholderText(tr("清單以外的範圍（選填）"))
        self.in_scope_other.textChanged.connect(self._on_edit)
        cl.addWidget(self.in_scope_other)

    def _section_pain(self, cl):
        self._head(cl, "Pain-point", tr("現在的問題出在哪裡。"))
        self._pain_checks = self._checks(cl, pain_point_options(), cols=1)
        self.lb_pain_empty = self._empty_note()
        cl.addWidget(self.lb_pain_empty)
        self.in_pain_other = QLineEdit()
        self.in_pain_other.setPlaceholderText(tr("清單以外的痛點（選填）"))
        self.in_pain_other.textChanged.connect(self._on_edit)
        cl.addWidget(self.in_pain_other)

    def _checks(self, cl, options, cols: int = 1):
        """勾選清單。`cols=2` 時先直後橫（同一欄由上往下），讀的順序跟詞彙表一致。
        下層卡片只有三分之一寬，那裡一律一欄 —— QCheckBox 不換行也不截斷。"""
        out = {}
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        g = QGridLayout(row)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(T.S4)
        g.setVerticalSpacing(T.S2)
        per_col = (len(options) + cols - 1) // cols
        for i, opt in enumerate(options):
            chk = QCheckBox(opt)
            chk.stateChanged.connect(self._on_edit)
            g.addWidget(chk, i % per_col, i // per_col)
            out[opt] = chk
        for c in range(cols):
            g.setColumnStretch(c, 1)
        cl.addWidget(row)
        return out

    def _section_kpi(self, cl):
        self._head(cl, "Benefit (KPI)",
                   tr("量化指標：指標＋現況基準＋目標，最多三點。"))
        self._kpi_boxes = []
        for i in range(KPI_POINT_COUNT):
            box = QLineEdit()
            box.setPlaceholderText(
                tr("例：教育訓練完成率從 60% 提升至 90%") if i == 0 else "")
            box.textChanged.connect(self._on_edit)
            cl.addWidget(box)
            self._kpi_boxes.append(box)
        self.lb_kpi_empty = self._empty_note()
        cl.addWidget(self.lb_kpi_empty)

    def _section_wish(self, cl):
        self._head(cl, "System wish date",
                   tr("照受訪者的說法記錄，例：Q4 2026、法規上路前。"))
        # placeholder **不要重複上面的 label** —— 那是視覺噪音，而且浪費掉
        # 唯一能告訴使用者「這一格該寫成什麼樣子」的位置。
        self.in_hris = QLineEdit()
        self.in_hris.setPlaceholderText(tr("例：Q4 2026"))
        self.in_hris.textChanged.connect(self._on_edit)
        self.in_lifecycle = QLineEdit()
        self.in_lifecycle.setPlaceholderText(tr("例：2027 年 1 月，法規上路前"))
        self.in_lifecycle.textChanged.connect(self._on_edit)
        cl.addWidget(label(tr("1. HRIS Integration"), "Label"))
        cl.addWidget(self.in_hris)
        cl.addWidget(label(tr("2. Life Cycle Implementation"), "Label"))
        cl.addWidget(self.in_lifecycle)

        # --- 兩個人工欄位 ------------------------------------------------
        # 它們**一定**是空的：`engine._build_intake()` 在本地強制清空，
        # 因為優先序是送件時的取捨、核決主管是組織資訊，兩者都不是
        # 受訪者說了算。所以這裡不是「AI 沒填到」，是「設計上就該你填」——
        # 那兩件事在畫面上必須分得出來。
        cl.addWidget(spacer(T.S2))
        cl.addWidget(hline())
        note = label(tr("下面兩欄由你填寫，AI 不會代填。"), "Faint")
        note.setWordWrap(True)
        note.setStyleSheet("color:%s; font-size:%dpx;" % (T.AMBER, T.FS_SM))
        cl.addWidget(note)

        self.in_priority = QComboBox()
        self.in_priority.addItem(tr("（未填）"), "")
        for p in PRIORITY_CHOICES:
            self.in_priority.addItem(p, p)
        self.in_priority.currentIndexChanged.connect(self._on_edit)
        self.in_manager = QLineEdit()
        self.in_manager.setPlaceholderText(tr("誰核准這張單子"))
        self.in_manager.textChanged.connect(self._on_edit)
        cl.addWidget(label(tr("Priority (High / Medium / Low)"), "Label"))
        cl.addWidget(self.in_priority)
        cl.addWidget(label(tr("Which manager approved this project"), "Label"))
        cl.addWidget(self.in_manager)

    # -- 資料進出 -------------------------------------------------------
    def set_form(self, form):
        """把 pipeline 產出的 Intake Form 灌進畫面。`None` 代表這次沒有產。"""
        self._loading = True
        try:
            self.form = form if form is not None else IntakeForm.blank()
            f = self.form
            self.box_background.setPlainText("\n".join(f.background))
            self.box_request.setPlainText("\n".join(f.request))
            known_scope = set(scope_options())
            known_pain = set(pain_point_options())
            for opt, chk in self._scope_checks.items():
                chk.setChecked(opt in f.scope)
            for opt, chk in self._pain_checks.items():
                chk.setChecked(opt in f.pain_points)
            self.in_scope_other.setText(
                "、".join(x for x in f.scope if x not in known_scope))
            self.in_pain_other.setText(
                "、".join(x for x in f.pain_points if x not in known_pain))
            for i, box in enumerate(self._kpi_boxes):
                box.setText(f.benefit_kpi[i] if i < len(f.benefit_kpi) else "")
            self.in_hris.setText(f.wish_hris_integration)
            self.in_lifecycle.setText(f.wish_lifecycle_implementation)
            idx = self.in_priority.findData(f.wish_priority or "")
            self.in_priority.setCurrentIndex(max(0, idx))
            self.in_manager.setText(f.approving_manager)
        finally:
            self._loading = False
        self._refresh_empty_notes()

    def _collect(self) -> IntakeForm:
        f = self.form
        f.background = [ln.strip() for ln
                        in self.box_background.toPlainText().split("\n")
                        if ln.strip()]
        f.request = [ln.strip() for ln
                     in self.box_request.toPlainText().split("\n")
                     if ln.strip()]
        scope = [o for o, c in self._scope_checks.items() if c.isChecked()]
        extra = self.in_scope_other.text().strip()
        if extra:
            scope.append(extra)
        f.scope = scope
        pains = [o for o, c in self._pain_checks.items() if c.isChecked()]
        extra = self.in_pain_other.text().strip()
        if extra:
            pains.append(extra)
        f.pain_points = pains
        f.benefit_kpi = [b.text().strip() for b in self._kpi_boxes if b.text().strip()]
        f.wish_hris_integration = self.in_hris.text().strip()
        f.wish_lifecycle_implementation = self.in_lifecycle.text().strip()
        f.wish_priority = self.in_priority.currentData() or ""
        f.approving_manager = self.in_manager.text().strip()
        return f

    def _on_edit(self, *_a):
        if self._loading:
            return
        self._collect()
        self._refresh_empty_notes()
        self.changed.emit()

    def _refresh_empty_notes(self):
        """哪幾欄是空的，就把「訪談中沒有談到」顯示出來。

        **每次都重算、每次都明確設 True/False。** 只在「是空的」時候
        setVisible(True) 的話，上一份文件的提示會留在畫面上 ——
        那種殘留不拋錯，只是畫面在說謊（§8 佐證面板那條一模一樣的坑）。
        """
        f = self.form
        self.lb_bg_empty.setVisible(not f.background)
        self.lb_req_empty.setVisible(not f.request)
        self.lb_scope_empty.setVisible(not f.scope)
        self.lb_pain_empty.setVisible(not f.pain_points)
        self.lb_kpi_empty.setVisible(not f.benefit_kpi)
