"""Upload — 程式開啟後的第一個畫面。"""

from __future__ import annotations

import os

from core.i18n import tr
from PyQt5.QtCore import QDate, Qt, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QDateEdit, QFileDialog, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                             QWidget)

from core import lang, transcript as tscript
from core.glossary import Glossary
from core.project import resource_path, user_config_dir
from core.schema import LOCATIONS, Meta
from . import theme as T
from .widgets.common import card, hline, label, spacer

ACCEPT = (".txt", ".vtt", ".docx", ".doc")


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
    start_requested = pyqtSignal(object, object)      # Meta, TranscriptDoc

    def __init__(self, parent=None):
        super().__init__(parent)
        self.transcript: tscript.TranscriptDoc | None = None
        self.path = ""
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
        hl.addWidget(label("URD Studio", "H1"))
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
        outer.addWidget(center)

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

    def _clear_file(self):
        self.transcript = None
        self.path = ""
        self.file_row.setVisible(False)
        self.drop.setVisible(True)
        self.estimate.setText(tr("尚未選擇逐字稿"))
        self._refresh()

    def _refresh(self):
        ok = bool(self.transcript) and bool(self.in_name.text().strip())
        self.btn_start.setEnabled(ok)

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
        self.start_requested.emit(meta, self.transcript)
