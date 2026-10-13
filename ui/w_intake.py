"""Intake Form — War Room Team 送 IT 之前的初步需求單。

跟 Upload 頁是**平行的兩個入口**，不是同一頁裡的一個勾選項（見
core/intake.py 開頭的理由）。這一頁沒有逐字稿、沒有 AI pipeline，
單純填表 -> 存檔 / 匯出 -> 送 IT；IT 初步點頭之後才回到 Upload 頁走 URD 流程。
"""

from __future__ import annotations

import os

from core.i18n import tr
from core.intake import (BACKGROUND_BULLET_LIMIT, IntakeForm, KPI_POINT_COUNT,
                         KPI_POINT_LIMIT, pain_point_options, scope_options)
from PyQt5.QtCore import QDate, Qt, pyqtSignal
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QFileDialog, QGridLayout,
                             QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                             QVBoxLayout, QWidget)

from . import theme as T
from .widgets.common import card, edit_box, hline, label, spacer

# 「其他」永遠是清單最後一個選項，而且是**特例**：它不是一個純標籤，
# 是一個「打勾才出現的自填欄」，所以不放進 config/intake_*.json 那份詞彙表
# （那份是給複選標籤用的，格式對不上），直接在這一頁的程式碼裡固定加。
OTHERS = "Others"


class IntakeFormPage(QWidget):
    switch_to_urd = pyqtSignal()
    changed = pyqtSignal()
    # 這一頁自己不知道怎麼開新視窗/怎麼存檔——那是 MainWindow 的事，
    # 這裡只負責在使用者按下「以此建立 URD」時，把資料交出去。
    build_urd_requested = pyqtSignal(object)     # IntakeForm

    def __init__(self, parent=None):
        super().__init__(parent)
        self.form = IntakeForm.blank()
        self.path = ""
        self.dirty = False
        self._loading = False
        self._scope_checks = {}
        self._pain_checks = {}
        self.in_kpi = []
        self.lb_kpi_count = []
        self._build()
        self._load_into_ui()

    # ------------------------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(T.S6, T.S6, T.S6, T.S6)
        cl.setSpacing(T.S5)
        cl.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

        head = QWidget(); hl = QVBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(T.S1)
        title_row = QHBoxLayout(); title_row.setSpacing(T.S2)
        title_row.addWidget(label("Intake Form", "H1"), 1)
        # 任務導向的切換，不是身分閘門：問的是「這次要開什麼」，
        # 不是「你是不是 War Room Team」。跟 Upload 頁的切換互為鏡像。
        btn_switch = QPushButton(tr("改開 URD →"))
        btn_switch.setObjectName("Ghost")
        btn_switch.setToolTip(tr("已經有逐字稿或參考資料？直接開始 URD 分析。"))
        btn_switch.clicked.connect(self.switch_to_urd.emit)
        title_row.addWidget(btn_switch, 0, Qt.AlignTop)
        hl.addLayout(title_row)
        hl.addWidget(label(
            tr("送 IT 之前的初步需求單：讓 IT 快速判斷要不要進到 URD 訪談。"),
            "Muted"))
        head.setMaximumWidth(T.sp(720))
        cl.addWidget(head)

        box, bl = card(padding=T.S5, spacing=T.S4)
        box.setMaximumWidth(T.sp(720))
        box.setMinimumWidth(T.sp(640))

        bl.addWidget(label("REQUEST INFORMATION", "Overline"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(T.S4)
        grid.setVerticalSpacing(T.S3)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        self.in_title = QLineEdit()
        self.in_title.setPlaceholderText(tr("例如：Offer 核准流程數位化"))
        self.in_title.textChanged.connect(self._touch)
        grid.addWidget(label("Request Title", "Label"), 0, 0)
        grid.addWidget(self.in_title, 1, 0)

        self.in_requestor = QLineEdit()
        self.in_requestor.setPlaceholderText(tr("例如：陳彥廷"))
        self.in_requestor.textChanged.connect(self._touch)
        grid.addWidget(label("Requestor Name", "Label"), 0, 1)
        grid.addWidget(self.in_requestor, 1, 1)

        self.in_team = QLineEdit()
        self.in_team.textChanged.connect(self._touch)
        grid.addWidget(label("Team", "Label"), 2, 0)
        grid.addWidget(self.in_team, 3, 0)

        self.in_date = QDateEdit()
        self.in_date.setCalendarPopup(True)
        self.in_date.setDisplayFormat("yyyy-MM-dd")
        self.in_date.setDate(QDate.currentDate())
        self.in_date.dateChanged.connect(self._touch)
        grid.addWidget(label("Date", "Label"), 2, 1)
        grid.addWidget(self.in_date, 3, 1)
        bl.addLayout(grid)

        bl.addWidget(spacer(T.S1)); bl.addWidget(hline()); bl.addWidget(spacer(T.S1))

        bl.addWidget(label("BACKGROUND", "Overline"))
        bl.addWidget(label(
            tr("各自列點敘述，建議 1–3 點、每行一點，每點建議在 %d 字以內。")
            % BACKGROUND_BULLET_LIMIT, "Faint"))
        self.in_background = edit_box(rows=3)
        self.in_background.textChanged.connect(self._touch)
        self.in_background.textChanged.connect(self._update_background_hint)
        bl.addWidget(self.in_background)
        self.lb_background_hint = label("", "Faint")
        self.lb_background_hint.setWordWrap(True)
        bl.addWidget(self.lb_background_hint)

        # Request 是獨立欄位（2026-10-13）。這個入口收起來了，但既有檔案仍然
        # 開得起來 —— 少了這一格的話，開舊檔再存一次，Request 會被靜默清掉。
        bl.addWidget(label("REQUEST", "Overline"))
        bl.addWidget(label(tr("希望 IT 協助做什麼，每行一點。"), "Faint"))
        self.in_request = edit_box(rows=3)
        self.in_request.textChanged.connect(self._touch)
        bl.addWidget(self.in_request)

        bl.addWidget(spacer(T.S1)); bl.addWidget(hline()); bl.addWidget(spacer(T.S1))

        self._scope_checks, self.scope_others_check, self.scope_others_edit = \
            self._build_choice_section(bl, "SCOPE", scope_options(),
                                       tr("清單以外的範圍"))

        bl.addWidget(spacer(T.S1)); bl.addWidget(hline()); bl.addWidget(spacer(T.S1))

        self._pain_checks, self.pain_others_check, self.pain_others_edit = \
            self._build_choice_section(bl, "PAIN-POINT", pain_point_options(),
                                       tr("清單以外的痛點"))

        bl.addWidget(spacer(T.S1)); bl.addWidget(hline()); bl.addWidget(spacer(T.S1))

        bl.addWidget(label("BENEFIT (KPI)", "Overline"))
        bl.addWidget(label(
            tr("約列 %d 點，每點是「指標＋基準＋目標」一句話，建議在 %d 字以內。")
            % (KPI_POINT_COUNT, KPI_POINT_LIMIT), "Faint"))
        for i in range(KPI_POINT_COUNT):
            row = QHBoxLayout(); row.setSpacing(T.S2)
            ed = QLineEdit()
            ed.setPlaceholderText(tr("例如：教育訓練完成率從 60% 提升至 90%"))
            cnt = label("0/%d" % KPI_POINT_LIMIT, "Faint")
            cnt.setFixedWidth(T.sp(64))
            cnt.setAlignment(Qt.AlignRight)
            ed.textChanged.connect(self._touch)
            ed.textChanged.connect(
                lambda _t, e=ed, c=cnt: self._update_counter(e, c, KPI_POINT_LIMIT))
            row.addWidget(ed, 1)
            row.addWidget(cnt)
            bl.addLayout(row)
            self.in_kpi.append(ed)
            self.lb_kpi_count.append(cnt)

        bl.addWidget(spacer(T.S1)); bl.addWidget(hline()); bl.addWidget(spacer(T.S1))

        bl.addWidget(label("SYSTEM WISH DATE", "Overline"))
        wish_grid = QGridLayout()
        wish_grid.setHorizontalSpacing(T.S4)
        wish_grid.setVerticalSpacing(T.S3)
        wish_grid.setColumnStretch(0, 1)
        wish_grid.setColumnStretch(1, 1)

        self.in_hris = QLineEdit()
        self.in_hris.setPlaceholderText(tr("例如：Q4 2026"))
        self.in_hris.textChanged.connect(self._touch)
        wish_grid.addWidget(label("HRIS Integration", "Label"), 0, 0)
        wish_grid.addWidget(self.in_hris, 1, 0)

        self.in_lifecycle = QLineEdit()
        self.in_lifecycle.setPlaceholderText(tr("例如：Jan 2027"))
        self.in_lifecycle.textChanged.connect(self._touch)
        wish_grid.addWidget(label("Life Cycle Implementation", "Label"), 0, 1)
        wish_grid.addWidget(self.in_lifecycle, 1, 1)

        self.in_priority = QComboBox()
        self.in_priority.addItem(tr("（未選擇）"), "")
        for code in ("High", "Medium", "Low"):
            self.in_priority.addItem(code, code)
        self.in_priority.currentIndexChanged.connect(self._touch)
        wish_grid.addWidget(label("Priority (H/M/L)", "Label"), 2, 0)
        wish_grid.addWidget(self.in_priority, 3, 0)

        self.in_approver = QLineEdit()
        self.in_approver.setPlaceholderText(tr("例如：王小明"))
        self.in_approver.textChanged.connect(self._touch)
        wish_grid.addWidget(label("Which Manager Approved", "Label"), 2, 1)
        wish_grid.addWidget(self.in_approver, 3, 1)

        bl.addLayout(wish_grid)

        bl.addWidget(spacer(T.S2)); bl.addWidget(hline()); bl.addWidget(spacer(T.S1))

        foot = QHBoxLayout(); foot.setSpacing(T.S3)
        self.lb_hint = label(tr("填完 Title 即可匯出或建立 URD。"), "Faint")
        foot.addWidget(self.lb_hint, 1)
        self.btn_copy = QPushButton(tr("複製 Markdown"))
        self.btn_copy.setObjectName("Ghost")
        self.btn_copy.clicked.connect(self._copy_markdown)
        foot.addWidget(self.btn_copy)
        self.btn_export = QPushButton(tr("匯出給 IT"))
        self.btn_export.setObjectName("Ghost")
        self.btn_export.clicked.connect(self._export_markdown)
        foot.addWidget(self.btn_export)
        self.btn_build_urd = QPushButton(tr("以此建立 URD"))
        self.btn_build_urd.setObjectName("Primary")
        self.btn_build_urd.setToolTip(
            tr("把 Background / Scope / Pain-Point / Benefit(KPI) 帶進新 URD 的背景資料，"
               "標示為「未經訪談確認」——之後仍需要一場訪談才能變成真正的需求。"))
        self.btn_build_urd.clicked.connect(self._build_urd)
        foot.addWidget(self.btn_build_urd)
        bl.addLayout(foot)

        cl.addWidget(box)

        # 同 Upload 頁：捲動區不能省，字級調大時卡片會超出視窗高度（§8）。
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(scroll.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(center)
        outer.addWidget(scroll)

        self._refresh()

    def _build_choice_section(self, bl: QVBoxLayout, title: str, options, others_hint: str):
        """Scope 與 Pain-Point 共用同一套版面：勾選清單 + 一顆「Others」，
        打勾才會冒出一格自填欄。**不是**每次都顯示的自由輸入框——那樣看起來
        像每次都該填，而多數情況下勾完清單就夠了。

        **兩欄，不是一列。** Pain-Point 加上 Others 之後是五個選項，
        「New Regulations / Policies」本身就很長，五個排成一列在卡片寬度
        （640–720px）內會被 Qt 硬擠到看不完整（實測「Unintegrated System」
        被裁成「Unintegrated Syste」）——QHBoxLayout 裝不下就是靜默壓縮，
        不會回報、也不會自動換行。兩欄用 QGridLayout 讓最長的標籤也有
        獨立半欄的寬度，選項變多時往下長而不是往兩側擠。
        """
        bl.addWidget(label(title, "Overline"))
        grid = QGridLayout(); grid.setHorizontalSpacing(T.S4); grid.setVerticalSpacing(T.S2)
        grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)
        checks = {}
        all_opts = list(options) + [OTHERS]
        for i, opt in enumerate(all_opts):
            cb = QCheckBox(tr(opt) if opt == OTHERS else opt)
            cb.stateChanged.connect(self._touch)
            if opt == OTHERS:
                others_check = cb
            else:
                checks[opt] = cb
            grid.addWidget(cb, i // 2, i % 2)
        bl.addLayout(grid)

        others_edit = QLineEdit()
        others_edit.setPlaceholderText(others_hint)
        others_edit.setVisible(False)
        others_edit.textChanged.connect(self._touch)
        others_check.toggled.connect(others_edit.setVisible)
        bl.addWidget(others_edit)
        return checks, others_check, others_edit

    # -- 狀態 -------------------------------------------------------------
    def _touch(self, *_a):
        self.dirty = True
        self._refresh()
        # `_load_into_ui()` 也會觸發這裡（setText/setChecked 都會發訊號）——
        # 那不是使用者的編輯，不該讓 TopBar 顯示「Save *」。
        if not self._loading:
            self.changed.emit()

    def _refresh(self):
        ok = bool(self.in_title.text().strip())
        self.btn_export.setEnabled(ok)
        self.btn_copy.setEnabled(ok)
        self.btn_build_urd.setEnabled(ok)
        self.lb_hint.setText(
            tr("填完 Title 即可匯出或建立 URD。") if not ok
            else tr("已填 Title，可以匯出給 IT 或直接建立 URD。"))

    def _update_background_hint(self):
        lines = [l.strip() for l in self.in_background.toPlainText().split("\n") if l.strip()]
        over = [i + 1 for i, l in enumerate(lines) if len(l) > BACKGROUND_BULLET_LIMIT]
        if not lines:
            text = ""
        elif over:
            text = tr("共 %d 點；第 %s 點超過建議的 %d 字") % (
                len(lines), "、".join(str(n) for n in over), BACKGROUND_BULLET_LIMIT)
        else:
            text = tr("共 %d 點，字數都在建議範圍內") % len(lines)
        self.lb_background_hint.setText(text)
        self.lb_background_hint.setStyleSheet(
            "color:%s; font-size:%dpx;" % (T.AMBER if over else T.TEXT_3, T.FS_XS))

    @staticmethod
    def _update_counter(edit: QLineEdit, counter_label, limit: int):
        n = len(edit.text())
        counter_label.setText("%d/%d" % (n, limit))
        counter_label.setStyleSheet(
            "color:%s; font-size:%dpx;" % (T.AMBER if n > limit else T.TEXT_3, T.FS_XS))

    # -- 資料同步 ----------------------------------------------------------
    def _sync_from_ui(self):
        f = self.form
        f.meta.title = self.in_title.text().strip()
        f.meta.requestor_name = self.in_requestor.text().strip()
        f.meta.team = self.in_team.text().strip() or "War Room Team"
        f.meta.date = self.in_date.date().toString("yyyy-MM-dd")
        f.background = [b.strip() for b in self.in_background.toPlainText().split("\n")
                        if b.strip()]
        f.request = [b.strip() for b in self.in_request.toPlainText().split("\n")
                     if b.strip()]

        f.scope = [k for k, cb in self._scope_checks.items() if cb.isChecked()]
        if self.scope_others_check.isChecked() and self.scope_others_edit.text().strip():
            f.scope.append(self.scope_others_edit.text().strip())

        f.pain_points = [k for k, cb in self._pain_checks.items() if cb.isChecked()]
        if self.pain_others_check.isChecked() and self.pain_others_edit.text().strip():
            f.pain_points.append(self.pain_others_edit.text().strip())

        f.benefit_kpi = [ed.text().strip() for ed in self.in_kpi if ed.text().strip()]

        f.wish_hris_integration = self.in_hris.text().strip()
        f.wish_lifecycle_implementation = self.in_lifecycle.text().strip()
        f.wish_priority = self.in_priority.currentData() or ""
        f.approving_manager = self.in_approver.text().strip()

    def _load_into_ui(self):
        self._loading = True
        f = self.form
        self.in_title.setText(f.meta.title)
        self.in_requestor.setText(f.meta.requestor_name)
        self.in_team.setText(f.meta.team)
        d = QDate.fromString(f.meta.date, "yyyy-MM-dd")
        self.in_date.setDate(d if d.isValid() else QDate.currentDate())
        self.in_background.setPlainText("\n".join(f.background))
        self.in_request.setPlainText("\n".join(f.request))

        known_scope = set(self._scope_checks)
        for k, cb in self._scope_checks.items():
            cb.setChecked(k in f.scope)
        extra_scope = [x for x in f.scope if x not in known_scope]
        self.scope_others_edit.setText("、".join(extra_scope))
        self.scope_others_check.setChecked(bool(extra_scope))

        known_pain = set(self._pain_checks)
        for k, cb in self._pain_checks.items():
            cb.setChecked(k in f.pain_points)
        extra_pain = [x for x in f.pain_points if x not in known_pain]
        self.pain_others_edit.setText("、".join(extra_pain))
        self.pain_others_check.setChecked(bool(extra_pain))

        for i, ed in enumerate(self.in_kpi):
            ed.setText(f.benefit_kpi[i] if i < len(f.benefit_kpi) else "")

        self.in_hris.setText(f.wish_hris_integration)
        self.in_lifecycle.setText(f.wish_lifecycle_implementation)
        idx = self.in_priority.findData(f.wish_priority)
        self.in_priority.setCurrentIndex(idx if idx >= 0 else 0)
        self.in_approver.setText(f.approving_manager)

        self._loading = False
        self.dirty = False
        self._refresh()
        self._update_background_hint()

    def load_form(self, form: IntakeForm, path: str = ""):
        """外部（MainWindow 的 Open）呼叫：載入一份既有的 Intake Form。"""
        self.form = form
        self.path = path
        self._load_into_ui()

    def new_form(self):
        self.load_form(IntakeForm.blank(), "")

    # -- 動作 --------------------------------------------------------------
    def save(self) -> str:
        from core import intake as intake_mod
        self._sync_from_ui()
        self.path = intake_mod.save(self.form, self.path or None)
        self.dirty = False
        return self.path

    def _copy_markdown(self):
        from export.intake_render import to_markdown
        self._sync_from_ui()
        QGuiApplication.clipboard().setText(to_markdown(self.form))
        self.lb_hint.setText(tr("已複製 Markdown 到剪貼簿，可直接貼進信件或 Ticket。"))

    def _export_markdown(self):
        from export.intake_render import to_markdown
        self._sync_from_ui()
        default_name = (self.form.meta.title or "Intake_Form") + ".md"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("匯出 Intake Form"), default_name, "Markdown (*.md)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(to_markdown(self.form))
        self.lb_hint.setText(tr("已匯出：%s") % os.path.basename(path))

    def _build_urd(self):
        self._sync_from_ui()
        r = QMessageBox.question(
            self, tr("以此建立 URD"),
            tr("會用目前的 Background / Scope / Pain-Point / Benefit(KPI) 建立一份新的 "
               "URD 草稿，並標示為「未經訪談確認」。確定要繼續嗎？"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r != QMessageBox.Yes:
            return
        self.build_urd_requested.emit(self.form)
