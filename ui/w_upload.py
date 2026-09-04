"""Upload — 程式開啟後的第一個畫面。"""

from __future__ import annotations

import os

from core.i18n import tr
from PyQt5.QtCore import QDate, Qt, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QDateEdit, QFileDialog, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                             QVBoxLayout, QWidget)

from core import attachment as att, lang, transcript as tscript
from core.glossary import Glossary
from core.project import resource_path, user_config_dir
from core.schema import LOCATIONS, Meta
from . import theme as T
from .widgets.common import card, hline, label, spacer

ACCEPT = (".txt", ".vtt", ".docx", ".doc")

# Intake Form 的入口暫時藏起來（2026-09-04 使用者決定）。
#
# **藏的是入口，不是功能**：`core/intake.py`、`ui/w_intake.py`、
# `export/intake_render.py`、兩份 config 詞彙表、以及 `ui/app.py` 裡
# `_enter_intake()` / `_start_urd_from_intake()` 的接線全部保留，
# `switch_to_intake` 這個 signal 也還在（只是沒有人按得到它）。
# TopBar 的 Open 仍然開得起既有的 `.intakeform` 檔——已經存下來的東西
# 不該因為入口收起來就變成打不開的孤兒。
#
# 為什麼是藏而不是刪：使用者原本想要的是「上傳逐字稿之後 AI 自動填完
# Intake Form」，而那條路現在做不完整（`scope` 欄位沒有任何 URD 資料
# 對應得上，要填得出來得動 P1/P3 的提示詞架構，見 AI_CONTEXT §0.1
# 2026-09-04 兩則 Intake 相關條目）。在那件事定案之前，先不要讓使用者
# 看到一個「要自己從頭手打一整頁」的入口——那不是他要的東西。
#
# **要放回來就把這個常數改成 True，其餘一行都不用動。**
SHOW_INTAKE_ENTRY = False


class DropZone(QFrame):
    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(T.sp(132))
        self._hover = False
        self._paint()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S2)
        lay.setAlignment(Qt.AlignCenter)
        self.title = label(tr("將逐字稿拖曳至此，或點擊選擇檔案"), "H3")
        self.title.setAlignment(Qt.AlignCenter)
        self.sub = label(tr("支援 .txt / .vtt / .docx / .doc"), "Faint")
        self.sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        lay.addWidget(self.sub)

    def _paint(self):
        border = T.PRIMARY if self._hover else T.BORDER
        bg = T.PRIMARY_SOFT if self._hover else T.SURFACE
        self.setStyleSheet(
            "QFrame#DropZone { background:%s; border:1px dashed %s; border-radius:%dpx; }"
            "QFrame#DropZone QLabel { background: transparent; border: none; }"
            % (bg, border, T.R_CARD))

    def set_hover(self, v: bool):
        self._hover = v
        self._paint()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.set_hover(True)

    def dragLeaveEvent(self, _):
        self.set_hover(False)

    def dropEvent(self, e):
        self.set_hover(False)
        for url in e.mimeData().urls():
            p = url.toLocalFile()
            if os.path.splitext(p)[1].lower() in ACCEPT:
                self.file_dropped.emit(p)
                return

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            p, _ = QFileDialog.getOpenFileName(
                self, tr("選擇逐字稿"), "", "Transcript (*.txt *.vtt *.docx *.doc)")
            if p:
                self.file_dropped.emit(p)


class UploadPage(QWidget):
    # Meta, TranscriptDoc|None, list[TranscriptDoc]
    # 逐字稿可以是 None：只有參考資料時產出降級為草稿（§11.6）。
    start_requested = pyqtSignal(object, object, object)
    switch_to_intake = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.transcript: tscript.TranscriptDoc | None = None
        self.path = ""
        # 參考附件。[(TranscriptDoc, AttachmentInfo)]，順序即 D1、D2…
        self.attachments: list = []
        self._lang_touched = False      # 使用者手動改過就不再自動覆蓋
        self._build()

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
        title_row.addWidget(label("URD Studio", "H1"), 1)
        if SHOW_INTAKE_ENTRY:
            # 任務導向的入口切換，不是身分閘門：問的是「這次要開什麼」，
            # 不是「你是不是 War Room Team」（見 core/intake.py 開頭）。
            btn_switch = QPushButton(tr("改開 Intake Form →"))
            btn_switch.setObjectName("Ghost")
            btn_switch.setToolTip(
                tr("送 IT 之前想先開一張初步需求單？不需要逐字稿，填完即可匯出。"))
            btn_switch.clicked.connect(self.switch_to_intake.emit)
            title_row.addWidget(btn_switch, 0, Qt.AlignTop)
        hl.addLayout(title_row)
        hl.addWidget(label(tr("上傳需求訪談逐字稿，由 AI 產出可審核、可追溯的 URD 草稿"), "Muted"))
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

        self.in_name = QLineEdit()
        self.in_name.setPlaceholderText(tr("例如：陳彥廷"))
        self.in_name.textChanged.connect(self._refresh)
        grid.addWidget(label("Requestor Name", "Label"), 0, 0)
        grid.addWidget(self.in_name, 1, 0)

        self.in_loc = QComboBox()
        self.in_loc.addItems(LOCATIONS)
        grid.addWidget(label("Location", "Label"), 0, 1)
        grid.addWidget(self.in_loc, 1, 1)

        self.in_date = QDateEdit()
        self.in_date.setCalendarPopup(True)
        self.in_date.setDisplayFormat("yyyy-MM-dd")
        self.in_date.setDate(QDate.currentDate())
        grid.addWidget(label("Date", "Label"), 2, 0)
        grid.addWidget(self.in_date, 3, 0)

        self.in_title = QLineEdit()
        self.in_title.setPlaceholderText(tr("例如：Offer 核准流程數位化"))
        grid.addWidget(label("Project Title", "Label"), 2, 1)
        grid.addWidget(self.in_title, 3, 1)

        # 輸出語言與逐字稿語言刻意分開：可能拿德文逐字稿產出英文 URD 給德國廠。
        # 上傳檔案後會依偵測結果自動建議，但使用者隨時可以改。
        self.in_lang = QComboBox()
        for l in lang.LANGUAGES:
            self.in_lang.addItem(l.label, l.code)
        self.in_lang.activated.connect(
            lambda _i: setattr(self, "_lang_touched", True))
        grid.addWidget(label("Output Language", "Label"), 4, 0)
        grid.addWidget(self.in_lang, 5, 0)
        hint = label(tr("URD 內文的語言；逐字稿的引文一律保留原文"), "Faint")
        hint.setWordWrap(True)
        grid.addWidget(hint, 5, 1)

        bl.addLayout(grid)
        bl.addWidget(spacer(T.S1))
        bl.addWidget(hline())
        bl.addWidget(spacer(T.S1))

        bl.addWidget(label("TRANSCRIPT", "Overline"))
        self.drop = DropZone()
        self.drop.file_dropped.connect(self._load_file)
        bl.addWidget(self.drop)

        self.file_row = QFrame()
        self.file_row.setObjectName("CardFlat")
        self.file_row.setObjectName("FileRow")
        self.file_row.setStyleSheet(
            "QFrame#FileRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#FileRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE_ALT, T.BORDER, T.R_INPUT))
        fr = QHBoxLayout(self.file_row)
        fr.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        fr.setSpacing(T.S3)
        self.file_name = label("", "Body")
        self.file_meta = label("", "Faint")
        col = QVBoxLayout(); col.setSpacing(2)
        col.addWidget(self.file_name); col.addWidget(self.file_meta)
        fr.addLayout(col, 1)
        self.btn_clear = QPushButton(tr("移除"))
        self.btn_clear.setObjectName("Ghost")
        self.btn_clear.clicked.connect(self._clear_file)
        fr.addWidget(self.btn_clear, 0, Qt.AlignTop)
        self.file_row.setVisible(False)
        bl.addWidget(self.file_row)

        bl.addWidget(spacer(T.S2))
        bl.addWidget(hline())
        bl.addWidget(spacer(T.S1))

        # ---- 參考資料（選填）----
        # 刻意放在 TRANSCRIPT 之後而不是之前：訪談逐字稿是主要輸入，
        # 附件是補充。版面順序就是在講這件事。
        ref_head = QHBoxLayout(); ref_head.setSpacing(T.S2)
        # **支援格式寫進這個標題本身，不另外加 widget。** 2026-09-04 使用者
        # 問「能不能吃 PPT/Excel」——一直都可以，只是那份清單掛在按鈕的
        # tooltip 上，不 hover 就不知道（同一天才因為 AI Analysis 的 ⓘ
        # 學過一次：hover 才看得到，對使用者而言等於沒有）。
        #
        # 但它**不能多佔任何垂直空間**：Upload 頁已經緊到多一行就會把下面
        # QDateEdit 裡的文字壓到一行都放不下（`tools/uitest_scale.py` 實測，
        # 加在說明那段會四個級距全 NG，另外拉一個 Faint 標籤放同一列則因為
        # 字級比 Overline 大、把整列撐高，縮放 1.5 時一樣 NG）。
        # 併進同一個 QLabel 就完全不增加高度。垂直是稀缺的那一軸（§6.7）。
        ref_head.addWidget(label("REFERENCE (OPTIONAL) · WORD / EXCEL / PPT / PDF / TXT",
                                 "Overline"))
        ref_head.addStretch(1)
        self.btn_add_ref = QPushButton(tr("加入參考資料"))
        self.btn_add_ref.setObjectName("Pill")
        self.btn_add_ref.setToolTip(
            tr("舊 SOP、表單、流程說明。支援 %s。\n"
               "掃描成圖片的 PDF 讀不到文字，請改附可複製文字的版本。")
            % "、".join(att.ACCEPT))
        self.btn_add_ref.clicked.connect(self._pick_refs)
        ref_head.addWidget(self.btn_add_ref)
        bl.addLayout(ref_head)

        # **支援格式要看得到，不要只寫在 tooltip 裡。** 2026-09-04 使用者
        # 問「能不能吃 PPT/Excel」——其實一直都可以，只是那份清單掛在按鈕的
        # tooltip 上，不 hover 就不知道。同一天才因為 AI Analysis 的 ⓘ
        # 學過一次：hover 才看得到，對使用者而言等於沒有。
        #
        # 這一段維持原本的長度。多一行就會壓垮下面的 QDateEdit（見上面的
        # 說明），完整副檔名清單與掃描件 PDF 的邊角情況都在按鈕的 tooltip；
        # 真的踩到掃描件時 `core/attachment.py` 本來就會明確報錯並告訴
        # 使用者該怎麼辦（§4.4），那才是它該出現的時機。
        self.ref_hint = label(
            tr("參考資料只會被當成佐證來源，不會單獨產生需求。"
               "只有文件佐證的欄位會標示「未經訪談確認」。"), "Faint")
        self.ref_hint.setWordWrap(True)
        bl.addWidget(self.ref_hint)

        self.ref_box = QVBoxLayout()
        self.ref_box.setSpacing(T.S2)
        bl.addLayout(self.ref_box)

        bl.addWidget(spacer(T.S2))
        bl.addWidget(hline())
        bl.addWidget(spacer(T.S1))

        foot = QHBoxLayout()
        foot.setSpacing(T.S3)
        self.estimate = label(tr("尚未選擇逐字稿"), "Faint")
        foot.addWidget(self.estimate, 1)
        self.btn_start = QPushButton("Start Analysis")
        self.btn_start.setObjectName("Primary")
        self.btn_start.setEnabled(False)
        self.btn_start.clicked.connect(self._start)
        foot.addWidget(self.btn_start)
        bl.addLayout(foot)

        cl.addWidget(box)

        # **這層捲動區不能省。** 沒有它的話，使用者把字級調到「大」以上時，
        # 卡片需要的高度會超過視窗，而 Qt 在空間不足時會把子 widget 一路壓到
        # minimum 以下且**不拋任何錯誤** —— 實測 1440x900 視窗、縮放 1.3 時
        # QLineEdit 只剩 8px（一行字需要 26px），畫面上就是輸入框變成一條線、
        # 文字被切掉上下半截。tools/uitest_scale.py 就是為了守住這件事。
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(center)
        outer.addWidget(scroll)

    # ------------------------------------------------------------------
    def _load_file(self, path: str):
        try:
            # 這裡刻意不套用詞表：校正統一在 pipeline 的 Terms 步驟做，
            # 才能與 AI 提案的新詞一起經過守門與使用者確認。
            doc = tscript.parse_file(path, mask_pii=True)
        except Exception as e:                                  # noqa: BLE001
            self.file_name.setText(tr("無法讀取檔案"))
            self.file_meta.setText(str(e))
            self.file_row.setVisible(True)
            return
        if not doc.lines:
            self.file_meta.setText(tr("檔案內容為空或無法解析"))
            self.file_row.setVisible(True)
            return
        self.transcript = doc
        self.path = path
        est = tscript.estimate(doc)
        self.file_name.setText(os.path.basename(path))
        bits = [tr("%d 行") % est["lines"], tr("%d 字") % est["chars"],
                tr("%d 位發言者") % max(1, len(doc.speakers)),
                tr("語言：%s") % lang.label_of(doc.language)]
        if doc.masked:
            bits.append(tr("已遮罩個資 %d 處") % len(doc.mask_table))
        self.file_meta.setText("　·　".join(bits))
        self.file_row.setVisible(True)
        self.drop.setVisible(False)
        gl = Glossary.load(os.path.join(user_config_dir(), "glossary.json"),
                           resource_path("config", "glossary.json"))
        n_terms = sum(len(r.get("wrong", [])) for r in gl.rules)
        self.estimate.setText(
            tr("預估 %d 段　·　約 %d 次 AI 呼叫　·　%d–%d 分鐘　·　詞表 %d 詞")
            % (est["chunks"], est["calls"] + 1, est["minutes_low"], est["minutes_high"], n_terms))
        if not self.in_title.text().strip():
            self.in_title.setText(os.path.splitext(os.path.basename(path))[0])
        # 預設「輸出語言 = 逐字稿語言」，這是多數情況；使用者要換再自己改
        idx = self.in_lang.findData(doc.language or lang.DEFAULT)
        if idx >= 0 and not self._lang_touched:
            self.in_lang.setCurrentIndex(idx)
        self._refresh()

    # -- 參考附件 -------------------------------------------------------
    def _pick_refs(self):
        pattern = " ".join("*%s" % e for e in att.ACCEPT)
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("選擇參考資料"), "", "Reference (%s)" % pattern)
        for p in paths or []:
            self._add_ref(p)

    def _add_ref(self, path: str):
        if any(getattr(i, "path", "") == path for _d, i in self.attachments):
            return
        sid = "D%d" % (len(self.attachments) + 1)
        try:
            doc, info = att.parse_file(path, sid, mask_pii=True)
        except Exception as e:                                  # noqa: BLE001
            self._add_ref_row(os.path.basename(path), str(e), error=True)
            return
        info.path = path
        self.attachments.append((doc, info))
        bits = [info.summary()]
        if info.masked_columns:
            bits.append(tr("整欄遮罩：%s") % "、".join(info.masked_columns))
        self._add_ref_row(info.filename, "　·　".join(bits), sid=sid)
        self._refresh()

    def _add_ref_row(self, name: str, meta: str, error: bool = False, sid: str = ""):
        row = QFrame()
        row.setObjectName("RefRow")
        row.setStyleSheet(
            "QFrame#RefRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#RefRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE_ALT, T.RED if error else T.BORDER, T.R_INPUT))
        rl = QHBoxLayout(row)
        rl.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        rl.setSpacing(T.S3)
        col = QVBoxLayout(); col.setSpacing(2)
        title = label(("%s　%s" % (sid, name)) if sid else name, "Body")
        col.addWidget(title)
        m = label(meta, "Faint")
        m.setWordWrap(True)
        col.addWidget(m)
        rl.addLayout(col, 1)
        btn = QPushButton(tr("移除"))
        btn.setObjectName("Ghost")
        btn.clicked.connect(lambda: self._remove_ref(row, name))
        rl.addWidget(btn, 0, Qt.AlignTop)
        self.ref_box.addWidget(row)

    def _remove_ref(self, row, name: str):
        self.attachments = [(d, i) for d, i in self.attachments if i.filename != name]
        row.setParent(None)
        # 移除後重新編號，否則 D1、D3 這種跳號會讓 log 與佐證對不起來。
        for n, (d, i) in enumerate(self.attachments, 1):
            sid = "D%d" % n
            for ln in d.lines:
                ln.ref = "%s-%s" % (sid, ln.ref.split("-", 1)[-1])
            d.source_id = i.source_id = sid
        self._rebuild_ref_rows()
        self._refresh()

    def _rebuild_ref_rows(self):
        while self.ref_box.count():
            it = self.ref_box.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        for d, i in self.attachments:
            bits = [i.summary()]
            if i.masked_columns:
                bits.append(tr("整欄遮罩：%s") % "、".join(i.masked_columns))
            self._add_ref_row(i.filename, "　·　".join(bits), sid=i.source_id)

    def _clear_file(self):
        self.transcript = None
        self.path = ""
        self.file_row.setVisible(False)
        self.drop.setVisible(True)
        self.estimate.setText(tr("尚未選擇逐字稿"))
        self._refresh()

    def _refresh(self):
        has_input = bool(self.transcript) or bool(self.attachments)
        self.btn_start.setEnabled(has_input and bool(self.in_name.text().strip()))
        if self.transcript is None and self.attachments:
            # 只有文件的時候**一定要先講清楚產出是什麼**，不能讓人按下去
            # 才發現拿到的不是 URD。這就是 §11.6 的「宣稱強度跟著輸入變」。
            self.btn_start.setText(tr("產生 URD 草稿"))
            self.estimate.setText(
                tr("沒有訪談逐字稿：產出會是「URD 草稿 ＋ 訪談大綱」，"
                   "所有欄位標示「未經訪談確認」且不計入完整度。"))
        else:
            self.btn_start.setText("Start Analysis")

    def _start(self):
        meta = Meta(
            title=self.in_title.text().strip() or "Untitled URD",
            requestor_name=self.in_name.text().strip(),
            location=self.in_loc.currentText(),
            date=self.in_date.date().toString("yyyy-MM-dd"),
            transcript_file=os.path.basename(self.path),
            output_lang=self.in_lang.currentData() or lang.DEFAULT,
            source_lang=self.transcript.language if self.transcript else "",
        )
        self.start_requested.emit(meta, self.transcript,
                                  [d for d, _i in self.attachments])
