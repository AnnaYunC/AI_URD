"""AI Analysis — 訪談品質評分、改善建議與下次訪談策略。"""

from __future__ import annotations

from typing import Optional

from core.i18n import tr
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QVBoxLayout, QWidget)

from core.schema import QUALITY_SUBSCORES, SECTION_BY_KEY, URDDocument
from . import theme as T
from .widgets.common import (ClickableFrame, MiniBar, Pill, ScoreRing, card, hline,
                             body_text, label)


def _section_title(key: str) -> str:
    """AI 有時回 section key（background / req_detail），有時回正式標題。
    一律轉成使用者看得懂的英文章節名，對不上就原樣顯示。"""
    spec = SECTION_BY_KEY.get(str(key or "").strip())
    return spec.title if spec else str(key or "General")


class AnalysisTab(QWidget):
    jump_requested = pyqtSignal(str, str)      # section_key, field_key
    export_strategy = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[URDDocument] = None
        self.bars = {}
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        holder = QWidget(); holder.setStyleSheet("background:%s;" % T.BG)
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        lay.setSpacing(T.S4)

        # ---- Quality score ----
        score_card, sl = card(padding=T.S5, spacing=T.S4)
        row = QHBoxLayout(); row.setSpacing(T.S6)

        left = QVBoxLayout(); left.setSpacing(T.S2)
        left.setAlignment(Qt.AlignTop)
        left.addWidget(label("INTERVIEW QUALITY", "Overline"))
        self.ring = ScoreRing(T.sp(124), T.sp(10))
        left.addWidget(self.ring, 0, Qt.AlignLeft)
        cap = label("OVERALL SCORE", "Faint")
        cap.setFixedWidth(T.sp(124))
        cap.setAlignment(Qt.AlignCenter)
        left.addWidget(cap, 0, Qt.AlignLeft)
        row.addLayout(left, 0)

        grid = QGridLayout(); grid.setHorizontalSpacing(T.S5); grid.setVerticalSpacing(T.S3)
        for i, (key, title, desc) in enumerate(QUALITY_SUBSCORES):
            bar = MiniBar(title, desc)
            self.bars[key] = bar
            grid.addWidget(bar, i // 2, i % 2)
        grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)
        row.addLayout(grid, 1)
        sl.addLayout(row)
        sl.addWidget(hline())
        self.lb_summary = body_text("")
        sl.addWidget(self.lb_summary)
        lay.addWidget(score_card)

        # ---- Suggestions ----
        lay.addWidget(label("SUGGESTIONS", "Overline"))
        self.sug_holder = QVBoxLayout()
        self.sug_holder.setSpacing(T.S3)
        sw = QWidget(); sw.setStyleSheet("background:transparent;"); sw.setLayout(self.sug_holder)
        lay.addWidget(sw)

        # ---- Strategy ----
        head = QHBoxLayout()
        head.addWidget(label("INTERVIEW STRATEGY", "Overline"), 1)
        btn = QPushButton(tr("匯出追問清單"))
        btn.setObjectName("Pill")
        btn.clicked.connect(self.export_strategy.emit)
        head.addWidget(btn)
        lay.addLayout(head)
        self.stg_holder = QVBoxLayout()
        self.stg_holder.setSpacing(T.S2)
        tw = QWidget(); tw.setStyleSheet("background:transparent;"); tw.setLayout(self.stg_holder)
        lay.addWidget(tw)

        lay.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll)

    # ------------------------------------------------------------------
    def set_document(self, doc: URDDocument):
        self.doc = doc
        a = doc.analysis
        self.ring.set_value(a.total)
        for key, _t, _d in QUALITY_SUBSCORES:
            self.bars[key].set_value(a.subscores.get(key, 0))
        self.lb_summary.setText(a.summary or tr("尚無評語。"))

        self._clear(self.sug_holder)
        order = {"high": 0, "medium": 1, "low": 2}
        for s in sorted(a.suggestions, key=lambda x: order.get(x.severity, 3)):
            self.sug_holder.addWidget(self._suggestion_card(s))
        if not a.suggestions:
            self.sug_holder.addWidget(label(tr("尚無建議。"), "Faint"))

        self._clear(self.stg_holder)
        last = None
        for s in a.strategy:
            if s.section != last:
                last = s.section
                lb = QLabel(_section_title(s.section))
                lb.setStyleSheet("font-size:%dpx; font-weight:600; color:%s; margin-top:%dpx;"
                                 % (T.FS_SM, T.TEXT_2, T.S2))
                self.stg_holder.addWidget(lb)
            self.stg_holder.addWidget(self._strategy_row(s))
        if not a.strategy:
            self.stg_holder.addWidget(label(tr("尚無追問建議。"), "Faint"))

    @staticmethod
    def _clear(lay):
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)

    def _suggestion_card(self, s) -> QWidget:
        f = ClickableFrame()
        f.setObjectName("Card")
        f.setStyleSheet(
            "QFrame#Card { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#Card QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        l.setSpacing(T.S2)
        head = QHBoxLayout(); head.setSpacing(T.S3)
        head.addWidget(Pill.severity(s.severity))
        t = QLabel(s.title)
        t.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
        t.setWordWrap(True)
        head.addWidget(t, 1)
        link = QLabel(tr("跳至該欄位"))
        link.setStyleSheet("color:%s; font-size:%dpx;" % (T.PRIMARY, T.FS_SM))
        head.addWidget(link, 0, Qt.AlignTop)
        l.addLayout(head)
        l.addWidget(body_text(s.detail))
        f.clicked.connect(lambda: self.jump_requested.emit(s.target_section, s.target_field))
        return f

    def _strategy_row(self, s) -> QWidget:
        f = QFrame()
        f.setObjectName("StgRow")
        f.setStyleSheet(
            "QFrame#StgRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#StgRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_INPUT))
        l = QHBoxLayout(f)
        l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        l.setSpacing(T.S3)
        chk = QCheckBox(); chk.setChecked(True)
        l.addWidget(chk, 0, Qt.AlignTop)
        col = QVBoxLayout(); col.setSpacing(2)
        q = QLabel(s.question); q.setWordWrap(True)
        q.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_MD))
        r = QLabel(s.rationale); r.setWordWrap(True)
        r.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
        col.addWidget(q); col.addWidget(r)
        l.addLayout(col, 1)
        return f
