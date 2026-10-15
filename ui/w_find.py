"""全域尋找對話框（Ctrl+F）。**只找，不取代。**

為什麼不做取代：見 `core/search.py` 的模組說明 —— 取代會讓欄位內容與它
自己的佐證引文對不起來，而那是這個工具唯一的核心價值。專有名詞的取代
已經有更好的位置（逐字稿層的詞表，§4.1）。

畫面上刻意把「位置」與「上下文」分成兩行：使用者是拿它來回答
「這個詞在這份文件裡出現在哪」，位置才是他要的答案，上下文只是確認找對了。
"""

from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QPushButton,
                             QVBoxLayout, QWidget)

from core import search
from core.i18n import tr

from . import theme as T
from .widgets.common import label


class FindDialog(QDialog):
    """`jump` 帶出 (section_key, field_key)，由 URDTab 負責跳過去。"""

    jump = pyqtSignal(str, str)

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._hits = []
        self.setWindowTitle(tr("在 URD 中尋找"))
        # 非 modal：使用者會一邊看結果一邊在後面的畫面上比對。
        self.setModal(False)
        self.resize(T.sp(620), T.sp(460))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        lay.setSpacing(T.S3)

        row = QHBoxLayout()
        row.setSpacing(T.S2)
        self.input = QLineEdit()
        self.input.setPlaceholderText(tr("要找什麼？（不分大小寫）"))
        self.input.textChanged.connect(self._run)
        self.input.returnPressed.connect(self._open_current)
        row.addWidget(self.input, 1)
        self.count = label("", "Faint")
        row.addWidget(self.count)
        lay.addLayout(row)

        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        self.list.itemActivated.connect(lambda _i: self._open_current())
        self.list.itemDoubleClicked.connect(lambda _i: self._open_current())
        lay.addWidget(self.list, 1)

        hint = label(tr("找到之後按 Enter 或雙擊就會跳到那個章節。"
                        "這裡只找不改 —— 要換掉一個講錯的專有名詞，"
                        "請在下一次分析的「專有名詞校正」那一步做，"
                        "那裡才會連逐字稿與佐證引文一起改。"), "Faint")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        foot = QHBoxLayout()
        foot.addStretch(1)
        btn = QPushButton(tr("關閉"))
        btn.clicked.connect(self.close)
        foot.addWidget(btn)
        lay.addLayout(foot)

        self.input.setFocus()

    # ------------------------------------------------------------------
    def set_document(self, doc):
        self.doc = doc
        self._run(self.input.text())

    def _run(self, text: str):
        self.list.clear()
        self._hits = []
        q = (text or "").strip()
        if not q or self.doc is None:
            self.count.setText("")
            return
        self._hits = search.find(self.doc, q)
        self.count.setText(tr("%d 處") % len(self._hits))
        if not self._hits:
            it = QListWidgetItem(tr("找不到「%s」") % q)
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
            return
        for h in self._hits:
            it = QListWidgetItem()
            w = QWidget()
            w.setStyleSheet(T.with_tip("background: transparent;"))
            col = QVBoxLayout(w)
            col.setContentsMargins(T.S3, T.S2, T.S3, T.S2)
            col.setSpacing(2)
            where = QLabel(h.where)
            where.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;"
                                % (T.FS_SM, T.TEXT))
            snip = QLabel(h.snippet)
            snip.setWordWrap(True)
            snip.setStyleSheet("font-size:%dpx; color:%s;" % (T.FS_SM, T.TEXT_2))
            col.addWidget(where)
            col.addWidget(snip)
            it.setSizeHint(w.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, w)
        self.list.setCurrentRow(0)

    def _open_current(self):
        row = self.list.currentRow()
        if 0 <= row < len(self._hits):
            h = self._hits[row]
            self.jump.emit(h.section_key, h.field_key)
