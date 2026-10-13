"""Processing — AI pipeline 執行中的畫面。

刻意不用單一 spinner：整段流程可能 10–18 分鐘，使用者必須隨時看得出
「現在在做什麼、還剩幾段、有沒有出錯」，否則會直接關掉程式。
"""

from __future__ import annotations

from core.i18n import tr
from PyQt5.QtCore import Qt, QTime, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
                             QProgressBar, QPushButton, QScrollArea, QStackedWidget,
                             QVBoxLayout, QWidget)

from ai.engine import OPTIONAL_STEPS, ST_INTAKE, ST_SOLUTION, STEPS
from core import feedback, settings
from . import theme as T
from .widgets.common import NumberBadge, card, hline, label, spacer


def _open_external(url: str) -> bool:
    """用預設瀏覽器開網址。獨立成一個函式，驗收工具才攔得到（不會真的開瀏覽器）。"""
    return bool(QDesktopServices.openUrl(QUrl(url)))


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
        # **兩個都要 wordWrap。** 左欄是固定寬度（310px），而英文的步驟說明
        # 比中文長得多 —— 不換行的 QLabel 放不下就被截斷，2026-09-17 使用者
        # 回報「左邊說明會超過框框然後文字就截斷了」，實測
        # `Spot proper nouns the speech recogniser got wrong` 與
        # `Roles, permissions and non-functional requirements` 兩句剛好撐滿。
        # 這是說明文字不是 chrome，換行是對的，截斷不是。
        self.title.setWordWrap(True)
        self.desc.setWordWrap(True)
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

    # 這顆按鈕的**預設**文字。`set_failed()` 會把它改成「回到 Upload」，
    # 所以 `reset()` 必須有一個地方把它改回來 —— 兩處各寫一份字串遲早
    # 會分岔，而分岔的症狀是按鈕文字跟它的行為對不上。
    # 沒有 `tr()`：跟 Export / Save / New 一樣維持英文（也因此放在
    # class 層級是安全的，模組層級的 `tr()` 會凍結在 import 當下的語言）。
    CANCEL_TEXT = "Cancel"
    open_requested = pyqtSignal()

    def __init__(self, parent=None):
        # 先建立進度層的狀態，_build() 與 reset() 都會用到。
        # **`STEPS` 的說明是中文原文，一律在這裡過 `tr()`。** 它定義在
        # `ai/engine.py`（非 UI 層，不該在模組層級求值翻譯），而 PIPELINE
        # 清單與 ACTIVITY 的進度層都是使用者讀的介面文字 —— 不翻的話，
        # 英文介面底下這八行永遠是中文（2026-09-17 回報）。
        self._steps = [{"title": t, "desc": tr(d), "state": "idle", "note": "",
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
        # 八個步驟直向排列，內容的自然高度會隨字級一起放大。以前靠**視窗本身
        # 跟著縮放一起變大**來留出空間；2026-09-04 那個副作用本身被判定
        # 是個 bug 並修掉了（視窗尺寸不再跟著 UI 縮放走，見 ui/app.py），
        # 於是這裡原本被視窗自動變大蓋住的問題就露出來了：縮放到「最大」
        # 時，8 個 StepRow 擠在固定高度的視窗裡，Qt 把每一列壓到一行都放
        # 不下（`tools/uitest_scale.py` 抓到）。跟 Upload / Export 頁同一個
        # 解法——包一層 QScrollArea，讓內容用完整高度渲染、放不下就捲動，
        # 不是被壓扁。
        rail_content = QWidget()
        rl = QVBoxLayout(rail_content)
        rl.setContentsMargins(T.S5, T.S5, T.S4, T.S5)
        rl.setSpacing(T.S2)
        rl.addWidget(label("PIPELINE", "Overline"))
        rl.addWidget(spacer(T.S2))
        for i, (title, desc) in enumerate(STEPS):
            row = StepRow(i, title, tr(desc))
            self.rows.append(row)
            rl.addWidget(row)
        rl.addStretch(1)

        rail = QScrollArea()
        rail.setObjectName("Rail")
        rail.setWidgetResizable(True)
        rail.setFrameShape(QFrame.NoFrame)
        rail.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rail.setFixedWidth(T.sp(310))
        rail.setWidget(rail_content)
        lay.addWidget(rail)

        # ---- 右：狀態 ----
        right = QWidget()
        rr = QVBoxLayout(right)
        rr.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        rr.setSpacing(T.S4)

        head = QVBoxLayout(); head.setSpacing(T.S1)
        self.h_title = label("Analyzing Transcript", "H2")
        self.h_sub = label(self._subtitle_running(), "Muted")
        head.addWidget(self.h_title); head.addWidget(self.h_sub)
        rr.addLayout(head)

        # 計數卡
        # --- 總進度 -------------------------------------------------
        #
        # **依 AI 呼叫數，不依步驟數。** 八個步驟的份量差很多（Extract 是
        # N 個 chunk、Detail 是 ⌈需求數/3⌉ 批），照步驟算的話進度條會在 25%
        # 卡住半場 —— 那比沒有進度條更讓人焦慮。呼叫數才是真正的工作單位。
        #
        # **不顯示「預估剩餘時間」。** 每次呼叫的長短差很多（擷取一段 vs
        # 產出整份 Review），算出來的 ETA 會一路跳動；一個會自己變來變去的
        # 剩餘時間，比只說「7 / 12」更不可信。已經跑了多久是事實，照實說。
        prog_card, pl = card(padding=T.S4, spacing=T.S2)
        prow = QHBoxLayout()
        prow.setSpacing(T.S2)
        prow.addWidget(label(tr("總進度"), "Overline"))
        prow.addStretch(1)
        self.prog_text = label("", "Muted")
        prow.addWidget(self.prog_text)
        pl.addLayout(prow)
        self.prog = QProgressBar()
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(T.sp(8))
        self.prog.setRange(0, 100)
        self.prog.setValue(0)
        self.prog.setStyleSheet(
            "QProgressBar { background:%s; border:none; border-radius:%dpx; }"
            "QProgressBar::chunk { background:%s; border-radius:%dpx; }"
            % (T.GREY_SOFT, T.sp(4), T.PRIMARY, T.sp(4)))
        pl.addWidget(self.prog)
        rr.addWidget(prog_card)

        # 經過時間每秒更新一次。使用者離開座位再回來時，第一個想知道的是
        # 「這到底跑了多久」—— 那是事實，不是預測。
        self._t0 = None
        self._elapsed = QTimer(self)
        self._elapsed.setInterval(1000)
        self._elapsed.timeout.connect(self._tick)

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
        # **與 Cancel 同一種形狀。** 兩顆都是這一列的次要動作，一顆做成
        # Pill（23px）、另一顆是預設按鈕（30px）並排就是一高一矮 ——
        # 與 Upload 那一列同一個毛病。唯一該比別人大的是 Primary
        # （Open URD），那是刻意的層級，不是不一致。
        self.btn_runs = QPushButton(tr("開啟執行紀錄"))
        self.btn_runs.setToolTip(tr("這一次執行的 prompt 與 response 都在裡面。\n"
                                    "它不在程式目錄，而在你的個人資料夾底下。"))
        self.btn_runs.clicked.connect(self._open_runs)
        foot.addWidget(self.btn_runs)
        # **只有失敗時才出現。** 跑到一半停掉的人要填的是「問題回報」表單，
        # 而工程師最需要的「哪一版、哪一份 runs、停在哪一步」使用者自己答不
        # 出來。成功時不顯示 —— 那時候會自動進工作台，代碼在 Export 頁。
        self.btn_fb = QPushButton(tr("複製回饋代碼"))
        self.btn_fb.setToolTip(tr("填「問題回報」表單時貼上，"
                                  "工程師就知道是哪一版、停在哪一步"))
        self.btn_fb.setVisible(False)
        self.btn_fb.clicked.connect(self._copy_feedback_code)
        foot.addWidget(self.btn_fb)
        # 設定了問題回報表單的網址時，旁邊多一顆直接帶到表單 B 的按鈕。
        # 「複製回饋代碼」留著：表單已經開著的人只要代碼。
        self.btn_issue = QPushButton(tr("回報問題"))
        self.btn_issue.setToolTip(tr("複製回饋代碼並開啟問題回報表單"))
        self.btn_issue.setVisible(False)
        self.btn_issue.clicked.connect(self._open_issue_form)
        foot.addWidget(self.btn_issue)
        self._fb_code = ""
        self.btn_open = QPushButton("Open URD")
        self.btn_open.setObjectName("Primary")
        self.btn_open.setVisible(False)
        self.btn_open.clicked.connect(self.open_requested.emit)
        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_open)
        rr.addLayout(foot)

        lay.addWidget(right, 1)

    # -- 總進度 ---------------------------------------------------------
    def on_overall(self, done: int, total: int):
        self._done, self._total = done, max(1, total)
        self._tick()

    def _tick(self):
        done = getattr(self, "_done", 0)
        total = getattr(self, "_total", 1)
        pct = int(round(100.0 * min(done, total) / total))
        self.prog.setValue(pct)
        bits = [tr("AI 呼叫 %d / %d") % (done, total)]
        if self._t0 is not None:
            secs = max(0, self._t0.secsTo(QTime.currentTime()))
            bits.append(tr("已跑 %d 分 %02d 秒") % (secs // 60, secs % 60))
        self.prog_text.setText("　·　".join(bits))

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
            if st.get("hidden"):
                continue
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
    @staticmethod
    def _subtitle_running() -> str:
        """「正在跑」時的副標。**做成方法而不是常數**：`tr()` 寫在模組或
        class 層級會在 import 當下就求值，而那發生在 `i18n.set_language()`
        之前 —— 那句話會永遠凍結在繁體中文（CLAUDE.md §3 第五條）。"""
        return tr("AI 正在逐段擷取與收斂，過程中可以離開此畫面之外的其他操作")

    def reset(self, want_intake: bool = False, want_solution: bool = False):
        """歸零，並依這次的設定決定哪些步驟列要出現。

        沒勾的選配步驟**整列隱藏**，不是留著變灰色：一個從頭到尾停在
        「等待中」的步驟，看起來就是卡住了，而多數使用者根本不知道有這個
        功能、也不需要知道。

        哪些步驟是選配由 `engine.OPTIONAL_STEPS` 說了算，這裡只決定各自
        勾了沒有 —— 兩邊各列一份清單的話，日後加第四個選配步驟時那一列
        會永遠停在灰色，而且不會拋錯。
        """
        want = {ST_INTAKE: bool(want_intake), ST_SOLUTION: bool(want_solution)}
        def _hidden(i):
            return i in OPTIONAL_STEPS and not want.get(i, False)
        for i, r in enumerate(self.rows):
            r.set_state("idle")
            r.note.setText("")
            r.setVisible(not _hidden(i))
        self.log.clear()
        # 進度層的狀態與步驟列表同源，reset 時一起歸零。
        self._steps = [{"title": t, "desc": tr(d), "state": "idle", "note": "",
                        "done": 0, "total": 0, "hidden": _hidden(i)}
                       for i, (t, d) in enumerate(STEPS)]
        self._notices = 0
        self._render_narrative()
        for v in self.counters.values():
            v.setText("0")
        self.btn_open.setVisible(False)
        self.btn_fb.setVisible(False)
        self.btn_issue.setVisible(False)
        self._fb_code = ""
        # **`set_failed()` 與 `set_ready()` 動過的每一個東西，這裡都要還原。**
        #
        # 2026-09-18 使用者回報：跑到一半按 Cancel、回到 Upload、重新開始
        # 之後，按鈕還是寫著「回到 Upload」，副標還停在「已取消」。根因是
        # 這一段以前只還原了**可見性**，沒有還原 `set_failed()` 改掉的
        # 按鈕文字與副標 —— 那顆按鈕於是變成「寫著回到 Upload、按下去卻是
        # 取消」的東西，而畫面同時在說「已取消」跟「正在分析」。
        #
        # 同一個洞對 `set_ready()` 也成立（副標會留著「URD 草稿已產生」）。
        # 這一類 bug 不會拋錯，所以 `tools/uitest_editing.py` 有一條通則
        # 檢查：set_failed / set_ready 之後 reset，狀態必須逐項回到初始值。
        self.btn_cancel.setVisible(True)
        self.btn_cancel.setText(self.CANCEL_TEXT)
        self.h_title.setText("Analyzing Transcript")
        self.h_sub.setText(self._subtitle_running())
        self._done, self._total = 0, 1
        self._t0 = QTime.currentTime()
        self._elapsed.start()
        self._tick()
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
        # 停在 100%：跑完之後那條進度條還卡在 90% 會讓人以為沒做完。
        self._elapsed.stop()
        self._done = self._total = max(getattr(self, "_total", 1),
                                       getattr(self, "_done", 1))
        self._tick()
        self.h_title.setText("Ready")
        self.h_title.setStyleSheet("color:%s;" % T.GREEN)
        self.h_sub.setText(tr("URD 草稿已產生，請進入審核工作台確認每個欄位"))
        self.btn_cancel.setVisible(False)
        self.btn_open.setVisible(True)

    def current_step(self) -> str:
        """正在跑（或剛失敗）的那一步，回饋代碼的 `fail@` 後面接它。"""
        for st in getattr(self, "_steps", []):
            if st["state"] in ("active", "failed"):
                return st["title"]
        return ""

    def set_feedback_code(self, code: str):
        self._fb_code = code or ""
        self.btn_fb.setVisible(bool(self._fb_code))
        self.btn_issue.setVisible(bool(self._fb_code)
                                  and bool(feedback.form_url(feedback.FORM_ISSUE)))

    def _copy_feedback_code(self):
        if not self._fb_code:
            return
        QApplication.clipboard().setText(self._fb_code)
        self.status.setText(tr("已複製回饋代碼：%s") % self._fb_code)

    def _open_issue_form(self):
        url = feedback.form_url(feedback.FORM_ISSUE)
        if not (url and self._fb_code):
            return
        QApplication.clipboard().setText(self._fb_code)
        if _open_external(url):
            self.status.setText(tr("已複製回饋代碼並開啟表單，第二題直接貼上：%s") % self._fb_code)
        else:
            self.status.setText(tr("已複製回饋代碼，但開不了瀏覽器，請自行開啟：%s") % url)

    def set_failed(self, msg: str):
        self._elapsed.stop()
        self.h_title.setText("Stopped")
        self.h_title.setStyleSheet("color:%s;" % T.RED)
        self.h_sub.setText(msg)
        self.btn_cancel.setText(tr("回到 Upload"))
        for r in self.rows:
            if r.badge._state == "active":
                r.set_state("error")
