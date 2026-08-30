"""URD 審核工作台（三欄）：Outline | Editor | Evidence。

核心互動原則
------------
- 唯讀狀態就是純文字，不套任何輸入框樣式；按下 Edit 才變成輸入框並出現藍色 focus。
- 每個欄位都掛 source pill（Extracted / Inferred / Missing），Inferred 一律琥珀色，
  強迫使用者過目 AI 的推導內容。
- 點欄位 -> 右欄立即顯示該欄位的逐字稿佐證；點佐證 -> 跳到 Transcript 對應行。
"""

from __future__ import annotations

from typing import List, Optional

from core.i18n import tr
from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QPushButton, QScrollArea, QSizePolicy, QTableWidget,
                             QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

from core import completeness
from core import mermaid as MM
from core.schema import (SECTIONS, Evidence, Field, FieldSpec, Requirement,
                         SectionSpec, URDDocument, ST_CONFIRMED, ST_EDITED,
                         SRC_KIND_INTERVIEW, SRC_MISSING, PRIORITIES,
                         resolve_source)
from . import theme as T
from .widgets.flow_canvas import FlowView
from .widgets.common import (ClickableFrame, Pill, ProgressDot, card, hline, label,
                             body_text, spacer)
from .widgets.note_card import NotesSection
from .widgets.priority_editor import PriorityEditor


# ==========================================================================
# Summary bar
# ==========================================================================
class SummaryBar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setFixedHeight(T.sp(58))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S5, 0, T.S5, 0)
        lay.setSpacing(T.S5)
        self.sections = self._stat("Sections Filled", T.TEXT)
        lay.addWidget(self.sections[0])
        d = QFrame(); d.setObjectName("VDivider"); d.setFixedWidth(1)
        lay.addWidget(d)
        self.extracted = self._stat("Extracted", T.GREEN)
        self.inferred = self._stat("Inferred", T.AMBER)
        self.missing = self._stat("Missing", T.GREY)
        for w in (self.extracted[0], self.inferred[0], self.missing[0]):
            lay.addWidget(w)
        lay.addStretch(1)
        self.meta = label("", "Faint")
        lay.addWidget(self.meta)

    def _stat(self, cap: str, color: str):
        w = QWidget(); w.setStyleSheet("background:transparent;")
        l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(T.S2)
        val = QLabel("0")
        val.setStyleSheet("font-size:%dpx; font-weight:700; color:%s;" % (T.FS_LG, color))
        cl = QLabel(cap.upper())
        cl.setStyleSheet("font-size:%dpx; font-weight:700; color:%s; letter-spacing:0.5px;"
                         % (T.FS_XS, T.TEXT_2))
        l.addWidget(val); l.addWidget(cl)
        return w, val

    def update_stats(self, ds: completeness.DocStat, meta_text: str = ""):
        n_total = sum(1 for s in ds.sections if s.total > 0)
        self.sections[1].setText("%d/%d" % (ds.sections_filled, n_total))
        self.extracted[1].setText(str(ds.extracted))
        self.inferred[1].setText(str(ds.inferred))
        self.missing[1].setText(str(ds.missing))
        self.meta.setText(meta_text)


# ==========================================================================
# Outline
# ==========================================================================
class OutlineRow(ClickableFrame):
    def __init__(self, idx: int, spec: SectionSpec, parent=None):
        super().__init__(parent)
        self.setObjectName("OutlineRow")
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S3, T.S2 + 2, T.S3, T.S2 + 2)
        lay.setSpacing(T.S3)
        self.num = QLabel(str(idx + 1))
        self.num.setFixedWidth(T.sp(12))
        self.num.setStyleSheet("color:%s; font-size:%dpx; background:transparent;"
                               % (T.TEXT_3, T.FS_XS))
        self.dot = ProgressDot(T.sp(14))
        self.text = QLabel(spec.title)
        self.text.setWordWrap(True)
        lay.addWidget(self.num, 0, Qt.AlignTop)
        lay.addWidget(self.dot, 0, Qt.AlignTop)
        lay.addWidget(self.text, 1)
        self.set_active(False)

    def set_active(self, on: bool):
        self.setStyleSheet(
            "QFrame#OutlineRow { background:%s; border:none; border-radius:%dpx; }"
            "QFrame#OutlineRow QLabel { background: transparent; border: none; }"
            % (T.PRIMARY_SOFT if on else "transparent", T.R_INPUT))
        self.text.setStyleSheet(
            "font-size:%dpx; color:%s; font-weight:%d; background:transparent;"
            % (T.FS_MD, T.PRIMARY if on else T.TEXT, 600 if on else 400))


class OutlineRail(QWidget):
    section_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Rail")
        self.setFixedWidth(T.sp(250))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S3, T.S4, T.S3, T.S4)
        lay.setSpacing(T.S1)
        head = label("OUTLINE", "Overline")
        head.setContentsMargins(T.S3, 0, 0, T.S2)
        lay.addWidget(head)
        self.rows: List[OutlineRow] = []
        for i, spec in enumerate(SECTIONS):
            row = OutlineRow(i, spec)
            row.clicked.connect(lambda k=spec.key: self.select(k))
            self.rows.append(row)
            lay.addWidget(row)
        lay.addStretch(1)
        self._current = SECTIONS[0].key
        self.rows[0].set_active(True)

    def update_stats(self, ds: completeness.DocStat):
        by = ds.by_key
        for i, spec in enumerate(SECTIONS):
            st = by.get(spec.key)
            ratio = st.ratio if st and st.total else (1.0 if st and st.filled else 0.0)
            self.rows[i].dot.set_ratio(ratio)

    def select(self, key: str):
        for i, spec in enumerate(SECTIONS):
            self.rows[i].set_active(spec.key == key)
        if key != self._current:
            self._current = key
        self.section_selected.emit(key)


# ==========================================================================
# Field card
# ==========================================================================
def _evidence_kind(doc, ev) -> str:
    """一則佐證來自哪一種來源。查不到就當逐字稿 —— 舊專案檔沒有 sources。"""
    if doc is None:
        return SRC_KIND_INTERVIEW
    sc = doc.source(resolve_source(getattr(ev, "source_id", ""), ev.line_ref))
    return sc.kind if sc else SRC_KIND_INTERVIEW


def _source_title(doc, ev) -> str:
    if doc is None:
        return ""
    sc = doc.source(resolve_source(getattr(ev, "source_id", ""), ev.line_ref))
    return sc.title if sc else ""


def flow_preview(text: str):
    """唯讀的流程圖預覽。解析不了回 None，呼叫端要退回顯示原始碼。

    高度給一個範圍而不是固定值：`FlowView` 在唯讀模式下會自己 fit，
    給死高度的話瘦長的圖會被塞進扁扁的框裡，看起來像壞掉。
    """
    flow = MM.parse(text)
    if flow is None or not flow.nodes:
        return None
    MM.auto_layout(flow)
    view = FlowView(flow, interactive=False)
    view.setMinimumHeight(T.sp(200))
    view.setMaximumHeight(T.sp(430))
    return view


class FieldCard(QFrame):
    focused = pyqtSignal(object)          # list[Evidence]
    changed = pyqtSignal()

    def __init__(self, spec: FieldSpec, fld: Field, parent=None, doc=None):
        super().__init__(parent)
        self.spec = spec
        self.fld = fld
        self.doc = doc
        self.editing = False
        self.setObjectName("Card")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        self._lay.setSpacing(T.S3)
        self._build_head()
        self.body_holder = QVBoxLayout()
        self.body_holder.setContentsMargins(0, 0, 0, 0)
        self.body_holder.setSpacing(T.S2)
        self._lay.addLayout(self.body_holder)
        self._build_body()
        self._build_foot()
        self._apply_border()

    # -- head ----------------------------------------------------------
    def _build_head(self):
        row = QHBoxLayout(); row.setSpacing(T.S2)
        t = QLabel(self.spec.label)
        t.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
        row.addWidget(t)
        if self.spec.optional:
            row.addWidget(Pill.plain("Optional"))
        row.addStretch(1)
        self.pill_src = Pill.source(self.fld.source)
        row.addWidget(self.pill_src)
        # 只有文件佐證的欄位必須看得出來。文件說明「流程現在長什麼樣」，
        # 不代表有人要求要改成這樣 —— 這是 §11.5 的核心，不能只寫在文件裡。
        if self.doc is not None and self.doc.is_document_only(self.fld.evidence):
            warn = Pill(tr("未經訪談確認"), T.INDIGO, T.INDIGO_SOFT)
            warn.setToolTip(tr("這一欄的佐證全部來自參考文件，沒有任何訪談佐證。"
                               "文件記載的是現況，不等於有人提出的需求，請務必向使用者確認。"))
            row.addWidget(warn)
        self.lb_conf = QLabel(self._conf_text())
        self.lb_conf.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        row.addWidget(self.lb_conf)
        self._lay.addLayout(row)
        if self.spec.hint:
            self._lay.addWidget(label(self.spec.hint, "Faint"))

    def _conf_text(self) -> str:
        if self.fld.source == SRC_MISSING:
            return ""
        return {"high": tr("信心 高"), "medium": tr("信心 中"), "low": tr("信心 低")}.get(self.fld.confidence, "")

    # -- body ----------------------------------------------------------
    def _clear_body(self):
        while self.body_holder.count():
            it = self.body_holder.takeAt(0)
            if it.widget():
                it.widget().setParent(None)

    def _build_body(self):
        self._clear_body()
        kind = self.spec.kind
        if self.fld.is_empty() and not self.editing:
            ph = QLabel(tr("尚無內容　·　逐字稿中未取得，請人工補充"))
            ph.setStyleSheet("color:%s; font-size:%dpx; font-style:italic;" % (T.TEXT_3, T.FS_MD))
            self.body_holder.addWidget(ph)
            return

        if kind == "text":
            self.body_holder.addWidget(self._text_widget())
        elif kind == "mermaid":
            self.body_holder.addWidget(self._mermaid_widget())
        elif kind == "list":
            self.body_holder.addWidget(self._list_widget())
        elif kind == "table":
            self.body_holder.addWidget(self._table_widget())

    def _text_widget(self) -> QWidget:
        if self.editing:
            ed = QTextEdit()
            ed.setPlainText(str(self.fld.value or ""))
            ed.setMinimumHeight(T.sp(self.spec.rows * 24))
            ed.textChanged.connect(lambda: self._set_value(ed.toPlainText()))
            self._editor = ed
            return ed
        return body_text(str(self.fld.value or ""))

    def _mermaid_widget(self) -> QWidget:
        # 沒有 inline 編輯模式：mermaid 欄位的 Edit 直接開流程圖編輯器
        # （見 `_toggle_edit`），所以這裡只負責「畫出來」。
        view = flow_preview(str(self.fld.value or ""))
        if view is not None:
            return view
        # 解析不了就照原文顯示 —— 使用者至少看得到內容，而不是一片空白。
        lb = QLabel(str(self.fld.value or ""))
        lb.setWordWrap(False)
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lb.setStyleSheet(
            "background:%s; border:1px solid %s; border-radius:%dpx; padding:%dpx;"
            "font-family:%s; font-size:%dpx; color:%s;"
            % (T.SURFACE_ALT, T.DIVIDER, T.R_INPUT, T.S3, T.FONT_MONO, T.FS_SM, T.TEXT_2))
        return lb

    def _list_widget(self) -> QWidget:
        items = list(self.fld.value or [])
        if self.editing:
            ed = QTextEdit()
            ed.setPlainText("\n".join(str(x) for x in items))
            ed.setMinimumHeight(T.sp(max(90, 26 * (len(items) + 1))))
            ed.textChanged.connect(
                lambda: self._set_value([l.strip() for l in ed.toPlainText().splitlines() if l.strip()]))
            self._editor = ed
            return ed
        w = QWidget(); w.setStyleSheet("background:transparent;")
        l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(T.S2)
        for x in items:
            row = QHBoxLayout(); row.setSpacing(T.S2)
            dot = QLabel("\u2022")
            dot.setFixedWidth(T.sp(10))
            dot.setStyleSheet("color:%s;" % T.TEXT_3)
            row.addWidget(dot, 0, Qt.AlignTop)
            row.addWidget(body_text(str(x)), 1)
            l.addLayout(row)
        return w

    def _table_widget(self) -> QWidget:
        cols = self.spec.columns or []
        rows = list(self.fld.value or [])
        tb = QTableWidget(len(rows), len(cols))
        tb.setHorizontalHeaderLabels([c.upper() for c in cols])
        tb.verticalHeader().setVisible(False)
        tb.setEditTriggers(QAbstractItemView.AllEditTriggers if self.editing
                           else QAbstractItemView.NoEditTriggers)
        tb.setSelectionMode(QAbstractItemView.NoSelection if not self.editing
                            else QAbstractItemView.SingleSelection)
        tb.setAlternatingRowColors(True)
        tb.setStyleSheet("QTableWidget { alternate-background-color:%s; }" % T.SURFACE_ALT)
        tb.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        tb.setFrameShape(QFrame.NoFrame if not self.editing else QFrame.StyledPanel)
        for r, row in enumerate(rows):
            for c in range(len(cols)):
                val = str(row[c]) if c < len(row) else ""
                tb.setItem(r, c, QTableWidgetItem(val))
        tb.setFixedHeight(T.sp(min(360, 40 + 38 * max(1, len(rows)))))
        if self.editing:
            tb.itemChanged.connect(lambda *_: self._set_value(
                [[tb.item(r, c).text() if tb.item(r, c) else ""
                  for c in range(tb.columnCount())] for r in range(tb.rowCount())]))
        return tb

    # -- foot ----------------------------------------------------------
    def _build_foot(self):
        self.foot = QHBoxLayout(); self.foot.setSpacing(T.S2)
        self.btn_confirm = QPushButton("Confirm")
        self.btn_confirm.setObjectName("Pill")
        self.btn_confirm.clicked.connect(self._confirm)
        self.btn_edit = QPushButton("Edit")
        self.btn_edit.setObjectName("Pill")
        self.btn_edit.clicked.connect(self._toggle_edit)
        self.lb_status = QLabel("")
        self.lb_status.setStyleSheet("color:%s; font-size:%dpx;" % (T.GREEN, T.FS_XS))
        self.foot.addWidget(self.btn_confirm)
        self.foot.addWidget(self.btn_edit)
        self.foot.addWidget(self.lb_status)
        self.foot.addStretch(1)
        self.lb_ev = QLabel("")
        self.lb_ev.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        self.foot.addWidget(self.lb_ev)
        self._lay.addLayout(self.foot)
        self._refresh_foot()

    def _refresh_foot(self):
        n = len(self.fld.evidence)
        self.lb_ev.setText(tr("%d 則佐證") % n if n else tr("無佐證"))
        self.btn_edit.setText("Done" if self.editing else "Edit")
        st = self.fld.status
        self.lb_status.setText(tr("已確認") if st == ST_CONFIRMED else (tr("已編輯") if st == ST_EDITED else ""))
        self.lb_status.setStyleSheet(
            "color:%s; font-size:%dpx;" % (T.GREEN if st == ST_CONFIRMED else T.AMBER, T.FS_XS))
        self.btn_confirm.setEnabled(st != ST_CONFIRMED and not self.fld.is_empty())

    def _apply_border(self):
        if self.editing:
            col, w = T.PRIMARY, 2
        elif self.fld.source == "inferred":
            col, w = "#F2D9A0", 1
        elif self.fld.status == ST_CONFIRMED:
            col, w = "#C4E3CE", 1
        else:
            col, w = T.BORDER, 1
        self.setStyleSheet(
            "QFrame#Card { background:%s; border:%dpx solid %s; border-radius:%dpx; }"
            "QFrame#Card > QLabel { background: transparent; border: none; }"
            % (T.SURFACE, w, col, T.R_CARD))

    # -- actions -------------------------------------------------------
    def _set_value(self, v):
        self.fld.value = v
        if self.fld.status != ST_EDITED:
            self.fld.status = ST_EDITED
        if self.fld.source == SRC_MISSING and not self.fld.is_empty():
            self.fld.source = "extracted"
        self.changed.emit()

    def _toggle_edit(self):
        if self.spec.kind == "mermaid":
            # 流程圖不走 inline 編輯：畫布需要的空間遠大於一張卡片，
            # 而且工具列放在卡片裡會把整個章節擠爆。
            self._edit_flow()
            return
        self.editing = not self.editing
        self._build_body()
        self._refresh_foot()
        self._apply_border()
        self.pill_src.setText(T.SOURCE_COLORS.get(self.fld.source, T.SOURCE_COLORS["missing"])[2])
        if not self.editing:
            self.changed.emit()

    def _edit_flow(self):
        from .widgets.flow_editor import edit_flow
        out = edit_flow(str(self.fld.value or ""), title=self.spec.label,
                        parent=self.window())
        if out is None:                      # 取消：一個字都不能動
            return
        self._set_value(out)
        self._build_body()
        self._refresh_foot()
        self._apply_border()
        self.pill_src.setText(
            T.SOURCE_COLORS.get(self.fld.source, T.SOURCE_COLORS["missing"])[2])

    def _confirm(self):
        self.fld.status = ST_CONFIRMED
        self._refresh_foot()
        self._apply_border()
        self.changed.emit()

    def mouseReleaseEvent(self, e):
        self.focused.emit(self.fld.evidence)
        super().mouseReleaseEvent(e)


# ==========================================================================
# Requirement list / detail
# ==========================================================================
class RequirementTable(QFrame):
    row_activated = pyqtSignal(str)
    focused = pyqtSignal(object)
    changed = pyqtSignal()

    COLS = ["ID", "REQUIREMENT", "PRIORITY", "EXPECTED", "SOURCE"]

    def __init__(self, doc: URDDocument, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tb = QTableWidget(len(doc.requirements), len(self.COLS))
        self.tb.setHorizontalHeaderLabels(self.COLS)
        self.tb.verticalHeader().setVisible(False)
        self.tb.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tb.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tb.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tb.setAlternatingRowColors(True)
        self.tb.setStyleSheet(
            "QTableWidget { alternate-background-color:%s; border:none; }" % T.SURFACE_ALT)
        h = self.tb.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Fixed)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        for c in (2, 3, 4):
            h.setSectionResizeMode(c, QHeaderView.Fixed)
        for c, wpx in ((0, 82), (2, 132), (3, 92), (4, 120)):
            self.tb.setColumnWidth(c, T.sp(wpx))
        self.tb.setFrameShape(QFrame.NoFrame)
        self.tb.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._fill()
        self.tb.setFixedHeight(
            self.tb.horizontalHeader().height() + T.sp(96) * max(1, len(doc.requirements)) + 2)
        self.tb.itemSelectionChanged.connect(self._on_sel)
        self.tb.cellDoubleClicked.connect(
            lambda r, _c: self.row_activated.emit(self.doc.requirements[r].id))
        lay.addWidget(self.tb)

    def _fill(self):
        self.tb.setRowCount(len(self.doc.requirements))
        for r, req in enumerate(self.doc.requirements):
            rid = QTableWidgetItem(req.id)
            rid.setForeground(QColor(T.PRIMARY))
            self.tb.setItem(r, 0, rid)
            self.tb.setCellWidget(r, 1, self._req_cell(req))
            self.tb.setCellWidget(r, 2, self._priority_cell(req))
            exp = QTableWidgetItem(req.expected_completion_date or "\u2014")
            if not req.expected_completion_date:
                exp.setForeground(QColor(T.TEXT_3))
            self.tb.setItem(r, 3, exp)
            self.tb.setCellWidget(r, 4, self._wrap(Pill.source(req.source)))
            self.tb.setRowHeight(r, T.sp(96))

    def _priority_cell(self, req: Requirement) -> QWidget:
        """優先級欄。唯讀時是 Pill，點一下才變下拉（§6.2）。

        改完就地寫回 requirement 並標記為人工編輯 —— 使用者動過的欄位不該
        再顯示成 AI 草稿，否則下次審核時分不出哪些已經確認過。
        """
        ed = PriorityEditor(req.priority)
        # **只補 rank，不要動 label。** rank 是純衍生值，補它沒有語意變化；
        # 但把 "Must Have" 就地改寫成「必要」是在改使用者的資料，而且發生在
        # 繪製路徑上、沒有 emit changed —— 使用者只是「看」一眼需求清單，
        # 文件內容就變了，存不存檔全看他有沒有因為別的原因存檔。
        if not req.priority_rank:
            req.priority_rank = ed.rank()

        def _on(label: str, rank: int, r=req):
            r.priority, r.priority_rank = label, rank
            r.status = ST_EDITED
            self.changed.emit()

        ed.changed.connect(_on)
        return ed

    def _req_cell(self, req: Requirement) -> QWidget:
        # 改為實例方法才能查補充則數。靜態方法看不到 self.doc，
        # 而使用者需要在清單上就看出哪幾條有人工補充，不必逐張點開。
        w = QWidget(); w.setStyleSheet("background:transparent;")
        l = QVBoxLayout(w)
        l.setContentsMargins(T.S3, T.S2, T.S3, T.S2)
        l.setSpacing(2)
        t = QLabel(req.item)
        t.setStyleSheet("font-size:%dpx; font-weight:600; color:%s; background:transparent;"
                        % (T.FS_MD, T.TEXT))
        d = QLabel(req.description)
        d.setWordWrap(True)
        d.setToolTip(req.description)
        d.setStyleSheet("font-size:%dpx; color:%s; background:transparent;"
                        % (T.FS_SM, T.TEXT_2))
        l.addWidget(t); l.addWidget(d, 1, Qt.AlignTop)
        cnt = self.doc.note_count("req:%s" % req.id)
        if cnt:
            l.addWidget(Pill.plain(tr("%d 則補充") % cnt), 0, Qt.AlignLeft)
        return w

    @staticmethod
    def _wrap(w: QWidget) -> QWidget:
        holder = QWidget(); holder.setStyleSheet("background:transparent;")
        w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        l = QHBoxLayout(holder)
        l.setContentsMargins(T.S2, 0, T.S2, 0)
        l.addWidget(w, 0, Qt.AlignVCenter)
        l.addStretch(1)
        return holder

    def _on_sel(self):
        rows = self.tb.selectionModel().selectedRows()
        if rows:
            req = self.doc.requirements[rows[0].row()]
            self.focused.emit(req.evidence)


class RequirementDetailCard(QFrame):
    focused = pyqtSignal(object)
    changed = pyqtSignal()

    def __init__(self, req: Requirement, parent=None):
        super().__init__(parent)
        self.req = req
        self.setObjectName("Card")
        self.setStyleSheet(
            "QFrame#Card { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#Card QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S3)

        head = QHBoxLayout(); head.setSpacing(T.S2)
        rid = QLabel(req.id)
        rid.setStyleSheet("font-family:%s; font-size:%dpx; font-weight:700; color:%s;"
                          % (T.FONT_MONO, T.FS_SM, T.PRIMARY))
        title = QLabel(req.item)
        title.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_LG, T.TEXT))
        head.addWidget(rid); head.addWidget(title, 1)
        head.addWidget(Pill.priority(req.priority))
        head.addWidget(Pill.source(req.source))
        lay.addLayout(head)
        lay.addWidget(hline())

        self._sub(lay, "Scenario Description", req.scenario_description)
        cols = QHBoxLayout(); cols.setSpacing(T.S4)
        left = QVBoxLayout(); left.setSpacing(T.S3)
        right = QVBoxLayout(); right.setSpacing(T.S3)
        self._sub_list(left, "Actors", req.actors)
        self._sub_list(left, "Preconditions", req.preconditions)
        self._sub_list(left, "Main Flow", req.main_flow, ordered=True)
        self._sub_list(right, "Exception Flow", req.exception_flow)
        self._sub_list(right, "Acceptance Criteria", req.acceptance_criteria)
        self._sub_list(right, "Data Fields", req.data_fields, inline=True)
        self._sub_list(right, "Dependencies", req.dependencies, inline=True)
        cols.addLayout(left, 1); cols.addLayout(right, 1)
        lay.addLayout(cols)

        if req.flow_mermaid:
            lay.addWidget(label("FLOW", "Overline"))
            view = flow_preview(req.flow_mermaid)
            if view is not None:
                lay.addWidget(view)
            else:
                mm = QLabel(req.flow_mermaid)
                mm.setTextInteractionFlags(Qt.TextSelectableByMouse)
                mm.setStyleSheet(
                    "background:%s; border:1px solid %s; border-radius:%dpx; padding:%dpx;"
                    "font-family:%s; font-size:%dpx; color:%s;"
                    % (T.SURFACE_ALT, T.DIVIDER, T.R_INPUT, T.S3,
                       T.FONT_MONO, T.FS_SM, T.TEXT_2))
                lay.addWidget(mm)

        foot = QHBoxLayout(); foot.setSpacing(T.S2)
        for txt in ("Confirm", "Edit"):
            b = QPushButton(txt)
            b.setObjectName("Pill")
            foot.addWidget(b)
        foot.addStretch(1)
        ev = QLabel(tr("%d 則佐證") % len(req.evidence))
        ev.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        foot.addWidget(ev)
        lay.addLayout(foot)

    def _sub(self, lay: QVBoxLayout, title: str, text: str):
        lay.addWidget(label(title.upper(), "Overline"))
        if text:
            lay.addWidget(body_text(text))
        else:
            e = QLabel(tr("未取得"))
            e.setStyleSheet("color:%s; font-style:italic;" % T.TEXT_3)
            lay.addWidget(e)

    def _sub_list(self, lay: QVBoxLayout, title: str, items, ordered=False, inline=False):
        lay.addWidget(label(title.upper(), "Overline"))
        if not items:
            e = QLabel(tr("未取得"))
            e.setStyleSheet("color:%s; font-style:italic; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
            lay.addWidget(e)
            return
        if inline:
            w = QLabel("　·　".join(str(x) for x in items))
            w.setWordWrap(True)
            w.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_SM))
            lay.addWidget(w)
            return
        for i, x in enumerate(items, 1):
            row = QHBoxLayout(); row.setSpacing(T.S2)
            mark = QLabel("%d." % i if ordered else "\u2022")
            mark.setFixedWidth(T.sp(16) if ordered else T.sp(10))
            mark.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
            row.addWidget(mark, 0, Qt.AlignTop)
            t = QLabel(str(x)); t.setWordWrap(True)
            t.setTextInteractionFlags(Qt.TextSelectableByMouse)
            t.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
            row.addWidget(t, 1)
            lay.addLayout(row)

    def mouseReleaseEvent(self, e):
        self.focused.emit(self.req.evidence)
        super().mouseReleaseEvent(e)


# ==========================================================================
# Evidence panel
# ==========================================================================
class EvidencePanel(QWidget):
    goto_line = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RailRight")
        self.setFixedWidth(T.sp(330))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S3)
        lay.addWidget(label("EVIDENCE", "Overline"))
        self.hint = label(tr("點選左側任一欄位，這裡會顯示對應的逐字稿原文。"), "Faint")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.holder = QWidget(); self.holder.setStyleSheet("background:transparent;")
        self.vl = QVBoxLayout(self.holder)
        self.vl.setContentsMargins(0, 0, 0, 0)
        self.vl.setSpacing(T.S3)
        self.vl.addStretch(1)
        self.area.setWidget(self.holder)
        lay.addWidget(self.area, 1)

    def set_document(self, doc):
        """佐證的來源種類要查 doc.sources 才知道，所以面板要拿得到 doc。"""
        self.doc = doc

    def show_evidence(self, items: List[Evidence]):
        while self.vl.count() > 1:
            it = self.vl.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        if not items:
            self.hint.setText(tr("這個欄位沒有逐字稿佐證，內容可能為 AI 推導或人工填寫，請留意。"))
            self.hint.setVisible(True)
            return
        self.hint.setVisible(False)
        for ev in items:
            ok = getattr(ev, "verified", True)
            kind = _evidence_kind(getattr(self, "doc", None), ev)
            kfg, kbg, klabel = T.EVIDENCE_KIND_COLORS.get(
                kind, T.EVIDENCE_KIND_COLORS["interview"])
            f = ClickableFrame()
            f.setObjectName("EvCard")
            # 左邊條有三種：藍＝逐字稿、靛＝參考文件、琥珀＝對不回原文。
            # 「對不回原文」優先，那是可信度問題，比來源種類更該先看到。
            bar = T.AMBER_ACCENT if not ok else kfg
            f.setStyleSheet(
                "QFrame#EvCard { background:%s; border:1px solid %s; border-left:2px solid %s;"
                "border-radius:%dpx; }"
                "QFrame#EvCard QLabel { background: transparent; border: none; }"
                % (T.SURFACE, T.BORDER, bar, T.R_INPUT))
            l = QVBoxLayout(f)
            l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
            l.setSpacing(T.S2)
            head = QHBoxLayout(); head.setSpacing(T.S2)
            ref = QLabel(ev.line_ref)
            ref.setStyleSheet("font-family:%s; font-size:%dpx; color:%s; font-weight:700;"
                              % (T.FONT_MONO, T.FS_XS, T.AMBER if not ok else kfg))
            sp = QLabel(ev.speaker or (_source_title(getattr(self, "doc", None), ev)
                                       if kind == "document" else ""))
            sp.setStyleSheet("font-size:%dpx; color:%s;" % (T.FS_XS, T.TEXT_2))
            head.addWidget(ref); head.addWidget(sp); head.addStretch(1)
            if kind == "document":
                head.addWidget(Pill(klabel, kfg, kbg))
            if not ok:
                warn = Pill(tr("未對回原文"), T.AMBER, T.AMBER_SOFT)
                warn.setToolTip(tr("這段引文無法在逐字稿中找到，可能是 AI 改寫或拼接，請自行核對"))
                head.addWidget(warn)
            l.addLayout(head)
            q = QLabel(ev.quote)
            q.setWordWrap(True)
            q.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
            l.addWidget(q)
            f.clicked.connect(lambda r=ev.line_ref: self.goto_line.emit(r))
            self.vl.insertWidget(self.vl.count() - 1, f)


# ==========================================================================
# Tab
# ==========================================================================
class URDTab(QWidget):
    goto_line = pyqtSignal(str)
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[URDDocument] = None
        self.current = SECTIONS[0].key
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S3)

        self.summary = SummaryBar()
        lay.addWidget(self.summary)

        body = QFrame()
        body.setObjectName("Card")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)

        self.outline = OutlineRail()
        self.outline.section_selected.connect(self.show_section)
        bl.addWidget(self.outline)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.editor_holder = QWidget()
        self.editor_holder.setStyleSheet("background:%s;" % T.BG)
        self.editor_lay = QVBoxLayout(self.editor_holder)
        self.editor_lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        self.editor_lay.setSpacing(T.S4)
        self.scroll.setWidget(self.editor_holder)
        bl.addWidget(self.scroll, 1)

        self.evidence = EvidencePanel()
        self.evidence.goto_line.connect(self.goto_line.emit)
        bl.addWidget(self.evidence)

        lay.addWidget(body, 1)

    # ------------------------------------------------------------------
    def set_document(self, doc: URDDocument):
        self.doc = doc
        self.evidence.set_document(doc)
        self.refresh_stats()
        self.show_section(self.current)

    def refresh_stats(self):
        if not self.doc:
            return
        ds = completeness.compute(self.doc)
        meta = "%s　·　%s　·　%s" % (self.doc.meta.urd_id, self.doc.meta.location, self.doc.meta.date)
        self.summary.update_stats(ds, meta)
        self.outline.update_stats(ds)

    def _clear_editor(self):
        # 離開章節前清掉沒打字的空白補充：使用者點了「新增補充」又反悔的話，
        # 那筆空 Note 會一路留在 .urdproj 裡，還會讓清單顯示「1 則補充」。
        if self.doc:
            self.doc.prune_empty_notes()
        while self.editor_lay.count():
            it = self.editor_lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)

    def show_section(self, key: str):
        if not self.doc:
            return
        self.current = key
        spec = next((s for s in SECTIONS if s.key == key), SECTIONS[0])
        self._clear_editor()

        head = QVBoxLayout(); head.setSpacing(T.S1)
        h = QLabel(spec.title)
        h.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_XL, T.TEXT))
        head.addWidget(h)
        if spec.subtitle:
            s = QLabel(spec.subtitle)
            s.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_SM))
            head.addWidget(s)
        hw = QWidget(); hw.setStyleSheet("background:transparent;"); hw.setLayout(head)
        self.editor_lay.addWidget(hw)

        if spec.kind == "requirement_list":
            t = RequirementTable(self.doc)
            t.focused.connect(self.evidence.show_evidence)
            t.row_activated.connect(lambda _rid: self.outline.select("req_detail"))
            self.editor_lay.addWidget(t)
        elif spec.kind == "requirement_detail":
            if not self.doc.requirements:
                self.editor_lay.addWidget(label(tr("尚未產生任何需求。"), "Faint"))
            for req in self.doc.requirements:
                c = RequirementDetailCard(req)
                c.focused.connect(self.evidence.show_evidence)
                self.editor_lay.addWidget(c)
                self.editor_lay.addWidget(self._notes("req:%s" % req.id))
        else:
            for fs in spec.fields:
                fc = FieldCard(fs, self.doc.field(fs.key), doc=self.doc)
                fc.focused.connect(self.evidence.show_evidence)
                fc.changed.connect(self._on_changed)
                self.editor_lay.addWidget(fc)

        # 章節層級的補充：放在所有欄位之後，視覺上明確與 AI 產出分開。
        if spec.kind != "requirement_detail":
            self.editor_lay.addWidget(self._notes(spec.key))

        self.editor_lay.addStretch(1)
        self.scroll.verticalScrollBar().setValue(0)

    def _notes(self, target: str) -> NotesSection:
        """建立某個 target 的補充區塊並接好訊號。

        補充不計入完整度統計（那些數字量的是 AI 產出的品質），
        所以這裡只發 changed 讓專案標記為已修改，不呼叫 refresh_stats。
        """
        ns = NotesSection(self.doc, target)
        ns.changed.connect(self.changed.emit)
        return ns

    def _on_changed(self):
        self.refresh_stats()
        self.changed.emit()

    def focus_field(self, section_key: str, field_key: str = ""):
        self.outline.select(section_key or SECTIONS[0].key)
