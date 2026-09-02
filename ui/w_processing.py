"""Processing — AI pipeline 執行中的畫面。

刻意不用單一 spinner：整段流程可能 10–18 分鐘，使用者必須隨時看得出
「現在在做什麼、還剩幾段、有沒有出錯」，否則會直接關掉程式。
"""

from __future__ import annotations

from core.i18n import tr
from PyQt5.QtCore import Qt, QTime, pyqtSignal
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from ai.engine import STEPS
from core import settings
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
        # 先建立進度層的狀態，_build() 與 reset() 都會用到。
        self._steps = [{"title": t, "desc": d, "state": "idle", "note": "",
                        "done": 0, "total": 0} for t, d in STEPS]
        self._notices = 0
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

        # ACTIVITY 有兩層，共用同一份事實：
        #   進度   —— 使用者看的。哪一步、第幾段、做出幾條。全部來自
        #             step_* signal 與 STEPS 的中文說明，不解析技術訊息。
        #   技術細節 —— 開發除錯看的。就是原本那份完整 log，一個字都沒少。
        # 之所以不是「拿掉」或「全留」：使用者是 HR，看到
        # 「p1_extract 回應格式不合約」只會以為程式壞了；但那正是我們除錯要的。
        head_row = QHBoxLayout()
        head_row.setSpacing(T.S2)
        head_row.addWidget(label("ACTIVITY", "Overline"))
        head_row.addStretch(1)
        self.btn_tech = QPushButton("")
        self.btn_tech.setObjectName("Pill")
        self.btn_tech.setToolTip(tr("切換「進度」與完整的技術執行紀錄"))
        self.btn_tech.clicked.connect(self._toggle_tech)
        head_row.addWidget(self.btn_tech)
        ll.addLayout(head_row)

        self.view = QStackedWidget()
        # QStackedWidget 也是 QWidget，會吃到全域的 QWidget{background:bg}，
        # 在白色卡片裡會顯示成一塊灰底。
        self.view.setStyleSheet("background: transparent;")

        self.narrative = QPlainTextEdit()
        self.narrative.setReadOnly(True)
        self.narrative.setFrameShape(QFrame.NoFrame)
        self.narrative.setStyleSheet(
            "QPlainTextEdit { background:transparent; border:none; color:%s;"
            "font-size:%dpx; }" % (T.TEXT, T.FS_MD))
        self.view.addWidget(self.narrative)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFrameShape(QFrame.NoFrame)
        self.log.setStyleSheet(
            "QPlainTextEdit { background:transparent; border:none; color:%s;"
            "font-family:%s; font-size:%dpx; }" % (T.TEXT_2, T.FONT_MONO, T.FS_SM))
        self.view.addWidget(self.log)

        ll.addWidget(self.view, 1)
        rr.addWidget(logbox, 1)

        self._tech = bool(settings.get("show_tech_log", False))
        self._apply_tech()

        foot = QHBoxLayout(); foot.setSpacing(T.S3)
        self.status = label("", "Muted")
        foot.addWidget(self.status, 1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.cancel_requested.emit)
        # 執行紀錄（runs）寫在 %LOCALAPPDATA%\URD Studio\，不在程式目錄
        # （鐵則 8）。log 裡印了絕對路徑，但使用者要的是「按一下打開」——
        # 2026-09-02 回報「沒有 runs 資料夾」，其實只是找錯地方。
        self.btn_runs = QPushButton(tr("開啟執行紀錄"))
        self.btn_runs.setObjectName("Pill")
        self.btn_runs.setToolTip(tr("這一次執行的 prompt 與 response 都在裡面。\n"
                                    "它不在程式目錄，而在你的個人資料夾底下。"))
        self.btn_runs.clicked.connect(self._open_runs)
        foot.addWidget(self.btn_runs)
        self.btn_open = QPushButton("Open URD")
        self.btn_open.setObjectName("Primary")
        self.btn_open.setVisible(False)
        self.btn_open.clicked.connect(self.open_requested.emit)
        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_open)
        rr.addLayout(foot)

        lay.addWidget(right, 1)

    def set_run_dir(self, path: str):
        self._run_dir = path or ""

    def _open_runs(self):
        import os
        from PyQt5.QtCore import QUrl
        from PyQt5.QtGui import QDesktopServices
        from core.project import runs_dir
        target = getattr(self, "_run_dir", "") or ""
        if not target or not os.path.isdir(target):
            target = runs_dir()
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    # -- ACTIVITY 兩層 --------------------------------------------------
    def _toggle_tech(self):
        self._tech = not self._tech
        self._apply_tech()
        # 存起來：開發時切過去一次就該記住，不必每跑一次再切一次。
        d = settings.load()
        d["show_tech_log"] = self._tech
        settings.save(d)

    def _apply_tech(self):
        self.view.setCurrentIndex(1 if self._tech else 0)
        self.btn_tech.setText(tr("看進度") if self._tech else tr("技術細節"))

    def _render_narrative(self):
        """把步驟狀態畫成人看得懂的進度。

        刻意不顯示時間戳、tag、例外訊息 —— 那些在技術細節那一層。
        這裡只回答使用者真正想知道的三件事：現在在做什麼、還要多久、有沒有事。
        """
        lines = []
        for st in self._steps:
            mark = {"active": "▶", "done": "✓", "failed": "✕"}.get(st["state"], "·")
            text = "%s  %s" % (mark, st["desc"])
            if st["state"] == "active":
                text += tr("…")
                if st["total"]:
                    text += "（%d / %d）" % (st["done"], st["total"])
            elif st["state"] == "done" and st["note"]:
                text += "　%s" % st["note"]
            lines.append(text)
        if self._notices:
            lines.append("")
            lines.append(tr("提醒 %d 則。這些不會中斷分析，"
                            "按右上角「技術細節」可以看完整紀錄。") % self._notices)
        self.narrative.setPlainText("\n".join(lines))
        bar = self.narrative.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ------------------------------------------------------------------
    def reset(self):
        for r in self.rows:
            r.set_state("idle")
            r.note.setText("")
        self.log.clear()
        # 進度層的狀態與步驟列表同源，reset 時一起歸零。
        self._steps = [{"title": t, "desc": d, "state": "idle", "note": "",
                        "done": 0, "total": 0} for t, d in STEPS]
        self._notices = 0
        self._render_narrative()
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
        self._steps[idx]["state"] = "active"
        self._render_narrative()

    def on_step_progress(self, idx: int, done: int, total: int):
        if total:
            self.rows[idx].note.setText("%d / %d" % (done, total))
        self._steps[idx]["done"] = done
        self._steps[idx]["total"] = total
        self._render_narrative()

    def on_step_finished(self, idx: int, ok: bool, note: str):
        self.rows[idx].set_state("done" if ok else "error", note)
        self._steps[idx]["state"] = "done" if ok else "failed"
        self._steps[idx]["note"] = note or ""
        self._render_narrative()

    def on_log(self, level: str, text: str):
        self.append_log(level, text)

    def on_counters(self, d: dict):
        for k, v in d.items():
            if k in self.counters:
                self.counters[k].setText(str(v))

    def append_log(self, level: str, text: str):
        # 進度層只算「有幾則提醒」，不轉述技術訊息 ——
        # 那些訊息是寫給我們看的，逐字丟給使用者只會製造恐慌。
        if level in ("warn", "error"):
            self._notices += 1
            self._render_narrative()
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
