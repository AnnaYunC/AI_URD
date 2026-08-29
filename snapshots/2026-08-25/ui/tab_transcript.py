"""Transcript — 原始逐字稿檢視與追溯落點。"""

from __future__ import annotations

from typing import Dict, List, Optional, Set

from core.i18n import tr
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QTextCursor
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QTextBrowser, QVBoxLayout, QWidget)

from core.schema import URDDocument
from core.transcript import TranscriptDoc
from . import theme as T
from .widgets.common import label


def _esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


class TranscriptTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.transcript: Optional[TranscriptDoc] = None
        self.cited: Set[str] = set()
        self._anchor = ""
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S4, T.S5, T.S4)
        lay.setSpacing(T.S3)

        head = QHBoxLayout(); head.setSpacing(T.S3)
        self.title = label("Transcript", "H3")
        head.addWidget(self.title)
        self.meta = label("", "Faint")
        head.addWidget(self.meta)
        head.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("搜尋逐字稿"))
        self.search.setFixedWidth(T.sp(260))
        self.search.returnPressed.connect(self._do_search)
        head.addWidget(self.search)
        btn = QPushButton(tr("尋找"))
        btn.clicked.connect(self._do_search)
        head.addWidget(btn)
        lay.addLayout(head)

        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setStyleSheet(
            "QTextBrowser { background:%s; border:1px solid %s; border-radius:%dpx;"
            "padding:%dpx; }" % (T.SURFACE, T.BORDER, T.R_CARD, T.S4))
        lay.addWidget(self.view, 1)

        self.footer = label("", "Faint")
        lay.addWidget(self.footer)

    # ------------------------------------------------------------------
    def set_data(self, transcript: TranscriptDoc, doc: URDDocument):
        self.transcript = transcript
        self.cited = set()
        for f in doc.fields.values():
            for e in f.evidence:
                self.cited.add(e.line_ref)
        for r in doc.requirements:
            for e in r.evidence:
                self.cited.add(e.line_ref)
        self.meta.setText(tr("%s　·　%d 行　·　%d 行被引用")
                          % (transcript.filename or "—", len(transcript.lines), len(self.cited)))
        notes = []
        if transcript.corrections:
            n_lines = len({c["line_ref"] for c in transcript.corrections})
            notes.append("已依 config/glossary.json 校正專有名詞 %d 處（%d 行），"
                         "校正後文字即為引文比對的依據。"
                         % (len(transcript.corrections), n_lines))
        if transcript.masked:
            notes.append("已於送出 AI 前遮罩 %d 處個資（顯示為 <TAG_nn> 代號），"
                         "還原對照僅保存於本機專案檔。" % len(transcript.mask_table))
        self.footer.setText("　".join(notes))
        self._render()

    def _render(self):
        if not self.transcript:
            return
        rows = []
        for ln in self.transcript.lines:
            is_cited = ln.ref in self.cited
            bar = ("border-left:2px solid %s;" % T.PRIMARY) if is_cited else \
                  ("border-left:2px solid transparent;")
            bg = ("background:%s;" % T.PRIMARY_SOFT) if is_cited else ""
            speaker = ('<span style="color:%s;font-weight:600;">%s</span>　'
                       % (T.TEXT_2, _esc(ln.speaker))) if ln.speaker else ""
            rows.append(
                '<tr id="%s"><td width="58" style="padding:5px 10px 5px 0; color:%s; '
                'font-family:%s; font-size:%dpx; vertical-align:top; white-space:nowrap;">'
                '<a name="%s">%s</a></td>'
                '<td width="100%%" style="padding:5px 10px; %s %s color:%s; font-size:%dpx; '
                'line-height:170%%;">%s%s</td></tr>'
                % (ln.ref, T.TEXT_3, T.FONT_MONO, T.FS_XS, ln.ref, ln.ref,
                   bar, bg, T.TEXT, T.FS_MD, speaker, _esc(ln.text)))
        html = ('<table cellspacing="0" cellpadding="0" width="100%%">%s</table>'
                % "".join(rows))
        self.view.setHtml(html)

    # ------------------------------------------------------------------
    def goto(self, line_ref: str):
        if not self.transcript:
            return
        self.view.scrollToAnchor(line_ref)
        doc = self.view.document()
        cur = QTextCursor(doc)
        cur = doc.find(line_ref, cur)
        if not cur.isNull():
            self.view.setTextCursor(cur)
            self.view.ensureCursorVisible()

    def _do_search(self):
        text = self.search.text().strip()
        if text:
            if not self.view.find(text):
                self.view.moveCursor(QTextCursor.Start)
                self.view.find(text)
