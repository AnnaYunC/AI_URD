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
        # `READ_MAX`（760）而不是 `READ_MAX_WIDE`：這一頁沒有表格、沒有
        # 流程圖，全部是勾選框與單行輸入框（§6.4 的判準）。用 1100 的話
        # Background 那個輸入框一行會排到 60 幾個全形字，超出中文的舒適區，
        # 而右邊那一大片空白也不會因此變得有用。
        # **放在一張白紙上**，跟 URD 分頁同一個隱喻（§6.5b）。直接浮在灰底上的話，
        # 輸入框、勾選框跟背景幾乎融在一起，看不出「這是一張要送出去的單子」
        # （2026-10-13 UI/UX 審查）。紙寬 = 行寬 + 左右內距，文字行寬仍是 760。
        holder, col, cl = reading_column(T.READ_MAX + 2 * T.S5, margin=T.S4, spacing=T.S2)
        col.setObjectName("Paper")
        # objectName 限定 ＋ 子項重置（§8 第一條坑）。全域 `QWidget { background }`
        # 會讓勾選框與兩欄容器在白紙上各畫一塊灰底。
        col.setStyleSheet(
            "QWidget#Paper { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QWidget#Paper QLabel, QWidget#Paper QCheckBox, QWidget#Paper QWidget#PaperRow"
            " { background: transparent; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        cl.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        self._col = cl

        cl.addWidget(label(tr("送 IT 的初步需求單"), "H2"))
        self.lb_intro = label(
            tr("由同一份逐字稿整理。送出前請確認內容，並補上標示「需要你填」的兩欄。"),
            "Faint")
        self.lb_intro.setWordWrap(True)
        cl.addWidget(self.lb_intro)
        cl.addWidget(spacer(T.S2))

        self._section_background(cl)
        self._section_choices(cl)
        self._section_kpi(cl)
        self._section_wish(cl)

        cl.addStretch(1)
        scroll.setWidget(holder)
        lay.addWidget(scroll)

    # -- 各區塊 ---------------------------------------------------------
    def _head(self, cl, title: str, hint: str = ""):
        """區塊標題要是**視覺錨點**：深色、加粗、比內文大一階（H3）。
        以前是 11px 的灰色 Overline，跟底下同樣灰色的說明分不出層級，
        掃視時找不到每一區從哪裡開始。

        間距照親密性：區塊之間空一大段（S5），標題、說明、欄位之間只留
        layout 的 S2 —— 標題屬於底下的欄位，不屬於上面那一區。"""
        cl.addWidget(spacer(T.S5))
        cl.addWidget(label(title, "H3"))
        if hint:
            h = label(hint, "Muted")
            h.setWordWrap(True)
            cl.addWidget(h)

    @staticmethod
    def _pair(cl, left, right):
        """兩個短欄位並排（各自是 [標題, 輸入框]）。只用在短欄位上 —— 長文字
        並排會讓每一欄只剩 20 幾個字，比一欄更難讀。"""
        row = QWidget()
        row.setObjectName("PaperRow")
        g = QGridLayout(row)
        g.setContentsMargins(0, 0, 0, 0)       # Qt 預設 9px，會讓這一列比其他欄位內縮
        g.setHorizontalSpacing(T.S4)
        g.setVerticalSpacing(T.S2)
        for c, (title, w) in enumerate((left, right)):
            g.addWidget(label(title, "Label"), 0, c)
            g.addWidget(w, 1, c)
            g.setColumnStretch(c, 1)
        cl.addWidget(row)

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
        self._head(cl, "Background",
                   tr("為什麼需要做這件事，1–3 點業務脈絡。"))
        self.box_background = edit_box("", rows=4)
        self.box_background.textChanged.connect(self._on_edit)
        cl.addWidget(self.box_background)
        self.lb_bg_empty = self._empty_note()
        cl.addWidget(self.lb_bg_empty)

    def _section_choices(self, cl):
        self._head(cl, "Scope",
                   tr("影響到哪些人、哪些地區（組織範圍，不是 URD 的功能範圍）。"))
        self._scope_checks = self._checks(cl, scope_options())
        self.lb_scope_empty = self._empty_note()
        cl.addWidget(self.lb_scope_empty)
        self.in_scope_other = QLineEdit()
        self.in_scope_other.setPlaceholderText(tr("清單以外的範圍（選填）"))
        self.in_scope_other.textChanged.connect(self._on_edit)
        cl.addWidget(self.in_scope_other)

        self._head(cl, "Pain Points", tr("現在的問題出在哪裡。"))
        self._pain_checks = self._checks(cl, pain_point_options())
        self.lb_pain_empty = self._empty_note()
        cl.addWidget(self.lb_pain_empty)
        self.in_pain_other = QLineEdit()
        self.in_pain_other.setPlaceholderText(tr("清單以外的痛點（選填）"))
        self.in_pain_other.textChanged.connect(self._on_edit)
        cl.addWidget(self.in_pain_other)

    def _checks(self, cl, options):
        """選項排成兩欄：一欄一個短詞的話，右邊三分之二都是空的，整頁被拉得
        又長又稀。先直後橫（同一欄由上往下），讀的順序跟詞彙表一致。"""
        out = {}
        row = QWidget()
        row.setObjectName("PaperRow")
        g = QGridLayout(row)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(T.S4)
        g.setVerticalSpacing(T.S2)
        per_col = (len(options) + 1) // 2
        for i, opt in enumerate(options):
            chk = QCheckBox(opt)
            chk.stateChanged.connect(self._on_edit)
            g.addWidget(chk, i % per_col, i // per_col)
            out[opt] = chk
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        cl.addWidget(row)
        return out

    def _section_kpi(self, cl):
        self._head(cl, "Benefit / KPI",
                   tr("指標＋現況基準＋目標，最多三點。"))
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
        self._head(cl, "System Wish Date",
                   tr("照受訪者的說法記錄，例：Q4 2026、法規上路前。"))
        # placeholder **不要重複上面的 label** —— 那是視覺噪音，而且浪費掉
        # 唯一能告訴使用者「這一格該寫成什麼樣子」的位置。
        self.in_hris = QLineEdit()
        self.in_hris.setPlaceholderText(tr("例：Q4 2026"))
        self.in_hris.textChanged.connect(self._on_edit)
        self.in_lifecycle = QLineEdit()
        self.in_lifecycle.setPlaceholderText(tr("例：2027 年 1 月，法規上路前"))
        self.in_lifecycle.textChanged.connect(self._on_edit)
        self._pair(cl, (tr("HRIS Integration"), self.in_hris),
                   (tr("Life Cycle Implementation"), self.in_lifecycle))

        # --- 兩個人工欄位 ------------------------------------------------
        # 它們**一定**是空的：`engine._build_intake()` 在本地強制清空，
        # 因為優先序是送件時的取捨、核決主管是組織資訊，兩者都不是
        # 受訪者說了算。所以這裡不是「AI 沒填到」，是「設計上就該你填」——
        # 那兩件事在畫面上必須分得出來。
        cl.addWidget(spacer(T.S4))
        cl.addWidget(hline())
        # **直接 addWidget，不要包一層 QHBoxLayout。** 包了之後 Qt 的
        # layout 預設邊距（9px）會把這個標題推得比其他標題靠右，
        # 而其他每一節的標題都切齊 —— §6.9 記過同一個坑（章節標題那個
        # QVBoxLayout 忘了清邊距，換章節時版面位移 9px）。
        self._head(cl, tr("需要你填"))
        note = label(
            tr("這兩欄由你填寫，AI 不會代填。"), "Faint")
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
        self._pair(cl, (tr("Priority"), self.in_priority),
                   (tr("Approving Manager"), self.in_manager))

    # -- 資料進出 -------------------------------------------------------
    def set_form(self, form):
        """把 pipeline 產出的 Intake Form 灌進畫面。`None` 代表這次沒有產。"""
        self._loading = True
        try:
            self.form = form if form is not None else IntakeForm.blank()
            f = self.form
            self.box_background.setPlainText("\n".join(f.background))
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
        self.lb_scope_empty.setVisible(not f.scope)
        self.lb_pain_empty.setVisible(not f.pain_points)
        self.lb_kpi_empty.setVisible(not f.benefit_kpi)
