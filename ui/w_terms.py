"""專有名詞校正確認對話框（P0.5）。

出現在 pipeline 開始後約 30 秒，使用者通常還在看畫面，是要求人工判斷成本最低的時機。
一旦通過這關，後續十幾分鐘都不會再打斷。

設計原則：預設值要對。高信心的預設勾選，低信心的預設不勾，
使用者只需要處理例外，而不是逐條決定。
"""

from __future__ import annotations

from typing import List

from core.i18n import tr
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QVBoxLayout, QWidget)

from core.glossary import Candidate
from . import theme as T
from .widgets.common import Pill, hline, label


class TermRow(QFrame):
    def __init__(self, cand: Candidate, parent=None):
        super().__init__(parent)
        self.cand = cand
        self.setObjectName("TermRow")
        self.setStyleSheet(
            "QFrame#TermRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#TermRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_INPUT))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        lay.setSpacing(T.S3)

        self.chk = QCheckBox()
        self.chk.setChecked(cand.accepted)
        lay.addWidget(self.chk, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(T.S2)

        head = QHBoxLayout()
        head.setSpacing(T.S2)
        wrong = QLabel("　".join(cand.wrong))
        wrong.setStyleSheet(
            "font-size:%dpx; color:%s; text-decoration: line-through;"
            % (T.FS_MD, T.TEXT_3))
        arrow = QLabel("\u2192")
        arrow.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_MD))
        correct = QLabel(cand.correct)
        correct.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;"
                              % (T.FS_MD, T.TEXT))
        head.addWidget(wrong)
        head.addWidget(arrow)
        head.addWidget(correct)
        head.addWidget(Pill(tr("高信心") if cand.confidence == "high" else tr("低信心"),
                            T.GREEN if cand.confidence == "high" else T.AMBER,
                            T.GREEN_SOFT if cand.confidence == "high" else T.AMBER_SOFT))
        head.addStretch(1)
        hits = QLabel(tr("影響 %d 處") % cand.hits)
        hits.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        head.addWidget(hits)
        col.addLayout(head)

        if cand.reason:
            r = QLabel(cand.reason)
            r.setWordWrap(True)
            r.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_SM))
            col.addWidget(r)

        if cand.quote:
            q = QLabel("%s　%s" % (cand.line_ref, cand.quote))
            q.setWordWrap(True)
            q.setStyleSheet(
                T.with_tip("background:%s; color:%s; font-size:%dpx; padding:%dpx;"
                "border-radius:%dpx;" % (T.SURFACE_ALT, T.TEXT_2, T.FS_SM, T.S2, T.R_INPUT)))
            col.addWidget(q)

        lay.addLayout(col, 1)

    def apply(self) -> Candidate:
        self.cand.accepted = self.chk.isChecked()
        return self.cand


class TermsDialog(QDialog):
    def __init__(self, candidates: List[Candidate], parent=None, timeout_s: float = 0):
        super().__init__(parent)
        self.setWindowTitle(tr("確認專有名詞校正"))
        self.setMinimumSize(T.sp(720), T.sp(560))
        self.setStyleSheet("QDialog { background:%s; }" % T.BG)
        self.rows: List[TermRow] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S4)
        lay.setSpacing(T.S3)

        lay.addWidget(label(tr("AI 在逐字稿中找到疑似語音誤植的專有名詞"), "H3"))
        # 不寫檔案路徑：使用者要知道的是「會被記住」，不是存在哪個設定檔
        # （舊版寫的 config/glossary.json 也早就不是實際位置了）。
        lay.addWidget(label(tr("勾選的項目會在本地取代並記進詞表，下次遇到同樣的詞就不必再問 AI。"
                               "未勾選的維持原文。"), "Muted"))
        # 逾時倒數（§10 第 6 項）。**倒數只是顯示，決定權在 worker**：
        # 時間到時 worker 自己往下走並發 `terms_timed_out`，由 MainWindow
        # 關掉這個對話框。兩邊各自計時的話，總有一邊會比另一邊早一點。
        self.countdown = label("", "Muted")
        self.countdown.setVisible(timeout_s > 0)
        lay.addWidget(self.countdown)
        self._deadline = time.monotonic() + timeout_s if timeout_s > 0 else None
        if self._deadline is not None:
            self._tick_timer = QTimer(self)
            self._tick_timer.timeout.connect(self._tick)
            self._tick_timer.start(1000)
            self._tick()
        lay.addWidget(hline())

        area = QScrollArea()
        area.setWidgetResizable(True)
        holder = QWidget()
        holder.setStyleSheet(T.with_tip("background:transparent;"))
        vl = QVBoxLayout(holder)
        vl.setContentsMargins(0, 0, T.S2, 0)
        vl.setSpacing(T.S2)
        for c in candidates:
            row = TermRow(c)
            self.rows.append(row)
            vl.addWidget(row)
        vl.addStretch(1)
        area.setWidget(holder)
        lay.addWidget(area, 1)

        foot = QHBoxLayout()
        foot.setSpacing(T.S2)
        btn_none = QPushButton(tr("全部不選"))
        btn_none.setObjectName("Pill")
        btn_none.clicked.connect(lambda: self._set_all(False))
        btn_all = QPushButton(tr("全部選取"))
        btn_all.setObjectName("Pill")
        btn_all.clicked.connect(lambda: self._set_all(True))
        foot.addWidget(btn_none)
        foot.addWidget(btn_all)
        foot.addStretch(1)
        btn_skip = QPushButton(tr("略過校正"))
        btn_skip.clicked.connect(self._skip)
        btn_ok = QPushButton(tr("套用並繼續"))
        btn_ok.setObjectName("Primary")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        foot.addWidget(btn_skip)
        foot.addWidget(btn_ok)
        lay.addLayout(foot)

    def _tick(self):
        left = max(0, int(self._deadline - time.monotonic()))
        self.countdown.setText(
            tr("%d 分 %02d 秒內沒有回應會自動略過校正（原文不變、不寫入詞表），分析照常繼續。")
            % (left // 60, left % 60))

    def _set_all(self, on: bool):
        for r in self.rows:
            r.chk.setChecked(on)

    def _skip(self):
        self._set_all(False)
        self.accept()

    def result_candidates(self) -> List[Candidate]:
        return [r.apply() for r in self.rows]
