"""Processing — AI pipeline 執行中的畫面。

刻意不用單一 spinner：整段流程可能 10–18 分鐘，使用者必須隨時看得出
「現在在做什麼、還剩幾段、有沒有出錯」，否則會直接關掉程式。
"""

from __future__ import annotations

from core.i18n import tr
from PyQt5.QtCore import Qt, QTime, pyqtSignal
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QVBoxLayout, QWidget)

from ai.engine import STEPS
from . import theme as T
from .widgets.common import NumberBadge, card, hline, label, spacer


class StepRow(QWidget):
    def __init__(self, idx: int, title: str, desc: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, T.S2, 0, T.S2)
        lay.setSpacing(T.S3)
        self.badge = NumberBadge(idx + 1, T.sp(24))
        lay.addWidget(self.badge, 0, Qt.AlignTop)
        col = QVBoxLayout(); col.setSpacing(2)
        self.title = label(title, "Body")
        self.title.setStyleSheet("color:%s;" % T.TEXT_3)
        self.desc = label(desc, "Faint")
        col.addWidget(self.title); col.addWidget(self.desc)
        lay.addLayout(col, 1)
        self.note = label("", "Faint")
        self.note.setAlignment(Qt.AlignRight | Qt.AlignTop)
        lay.addWidget(self.note, 0, Qt.AlignTop)

    def set_state(self, state: str, note: str = ""):
        self.badge.set_state(state)
        colors = {"idle": T.TEXT_3, "active": T.PRIMARY, "done": T.TEXT, "error": T.RED}
        weight = 600 if state in ("active",) else 400
        self.title.setStyleSheet("color:%s; font-weight:%d;" % (colors.get(state, T.TEXT_3), weight))
        if note:
            self.note.setText(note)
            self.note.setStyleSheet("color:%s;" % (T.RED if state == "error" else T.TEXT_2))


class ProcessingPage(QWidget):
    cancel_requested = pyqtSignal()
    open_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[StepRow] = []
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ---- 左：步驟 ----
        rail = QWidget(); rail.setObjectName("Rail")
        rail.setFixedWidth(T.sp(310))
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(T.S5, T.S5, T.S4, T.S5)
        rl.setSpacing(T.S2)
        rl.addWidget(label("PIPELINE", "Overline"))
        rl.addWidget(spacer(T.S2))
        for i, (title, desc) in enumerate(STEPS):
            row = StepRow(i, title, desc)
            self.rows.append(row)
            rl.addWidget(row)
        rl.addStretch(1)
        lay.addWidget(rail)

        # ---- 右：狀態 ----
        right = QWidget()
        rr = QVBoxLayout(right)
        rr.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        rr.setSpacing(T.S4)

        head = QVBoxLayout(); head.setSpacing(T.S1)
        self.h_title = label("Analyzing Transcript", "H2")
        self.h_sub = label(tr("AI 正在逐段擷取與收斂，過程中可以離開此畫面之外的其他操作"), "Muted")
        head.addWidget(self.h_title); head.addWidget(self.h_sub)
        rr.addLayout(head)

        # 計數卡
        self.counter_row = QHBoxLayout()
        self.counter_row.setSpacing(T.S3)
        self.counters = {}
        for key, cap in (("calls", "AI Calls"), ("facts", "Facts"),
                         ("requirements", "Requirements"), ("open_questions", "Open Questions")):
            c, cl = card(padding=T.S4, spacing=T.S1)
            v = label("0", "H2")
            cl.addWidget(v)
            cl.addWidget(label(cap, "Faint"))
            self.counters[key] = v
            self.counter_row.addWidget(c, 1)
        rr.addLayout(self.counter_row)

        logbox, ll = card(padding=T.S4, spacing=T.S2)
        ll.addWidget(label("ACTIVITY", "Overline"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFrameShape(QFrame.NoFrame)
        self.log.setStyleSheet(
            "QPlainTextEdit { background:transparent; border:none; color:%s;"
            "font-family:%s; font-size:%dpx; }" % (T.TEXT_2, T.FONT_MONO, T.FS_SM))
        ll.addWidget(self.log, 1)
        rr.addWidget(logbox, 1)

        foot = QHBoxLayout(); foot.setSpacing(T.S3)
        self.status = label("", "Muted")
        foot.addWidget(self.status, 1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.cancel_requested.emit)
        self.btn_open = QPushButton("Open URD")
        self.btn_open.setObjectName("Primary")
        self.btn_open.setVisible(False)
        self.btn_open.clicked.connect(self.open_requested.emit)
        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_open)
        rr.addLayout(foot)

        lay.addWidget(right, 1)

    # ------------------------------------------------------------------
    def reset(self):
        for r in self.rows:
            r.set_state("idle")
            r.note.setText("")
        self.log.clear()
        for v in self.counters.values():
            v.setText("0")
        self.btn_open.setVisible(False)
        self.btn_cancel.setVisible(True)
        self.h_title.setText("Analyzing Transcript")
        self.h_title.setStyleSheet("")
        self.status.setText("")

    # -- worker signal handlers ----------------------------------------
    def on_step_started(self, idx: int, name: str):
        self.rows[idx].set_state("active")
        self.append_log("info", tr("開始：%s") % name)

    def on_step_progress(self, idx: int, done: int, total: int):
        if total:
            self.rows[idx].note.setText("%d / %d" % (done, total))

    def on_step_finished(self, idx: int, ok: bool, note: str):
        self.rows[idx].set_state("done" if ok else "error", note)

    def on_log(self, level: str, text: str):
        self.append_log(level, text)

    def on_counters(self, d: dict):
        for k, v in d.items():
            if k in self.counters:
                self.counters[k].setText(str(v))

    def append_log(self, level: str, text: str):
        prefix = {"warn": "WARN ", "error": "ERROR"}.get(level, "     ")
        ts = QTime.currentTime().toString("HH:mm:ss")
        for line in str(text).rstrip().splitlines():
            self.log.appendPlainText("%s  %s %s" % (ts, prefix, line))
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def set_ready(self):
        self.h_title.setText("Ready")
        self.h_title.setStyleSheet("color:%s;" % T.GREEN)
        self.h_sub.setText(tr("URD 草稿已產生，請進入審核工作台確認每個欄位"))
        self.btn_cancel.setVisible(False)
        self.btn_open.setVisible(True)

    def set_failed(self, msg: str):
        self.h_title.setText("Stopped")
        self.h_title.setStyleSheet("color:%s;" % T.RED)
        self.h_sub.setText(msg)
        self.btn_cancel.setText(tr("回到 Upload"))
        for r in self.rows:
            if r.badge._state == "active":
                r.set_state("error")
