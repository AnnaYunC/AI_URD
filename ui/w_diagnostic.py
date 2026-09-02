"""診斷輸出視窗。

打包後 ``console=False``，`--selftest` 與 `--report` 的 stdout 不會回到終端機，
使用者等於什麼都看不到。這裡把結果顯示成可捲動、可複製的視窗，
並附上檔案路徑，讓回報問題時能直接貼上。
"""

from __future__ import annotations

import os

from core.i18n import tr
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QLabel,
                             QPlainTextEdit, QPushButton, QVBoxLayout)

from . import theme as T
from .widgets.common import hline, label


class DiagnosticDialog(QDialog):
    def __init__(self, title: str, subtitle: str, body: str,
                 file_path: str = "", parent=None):
        super().__init__(parent)
        self.body = body
        self.file_path = file_path
        self.setWindowTitle(title)
        self.resize(T.sp(880), T.sp(640))
        self.setStyleSheet("QDialog { background:%s; }" % T.BG)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S4)
        lay.setSpacing(T.S3)

        lay.addWidget(label(title, "H3"))
        if subtitle:
            sub = label(subtitle, "Muted")
            sub.setWordWrap(True)
            lay.addWidget(sub)
        lay.addWidget(hline())

        self.view = QPlainTextEdit()
        self.view.setPlainText(body)
        self.view.setReadOnly(True)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setStyleSheet(
            "QPlainTextEdit { background:%s; border:1px solid %s; border-radius:%dpx;"
            "padding:%dpx; font-family:%s; font-size:%dpx; color:%s; }"
            % (T.SURFACE, T.BORDER, T.R_CARD, T.S3, T.FONT_MONO, T.FS_SM, T.TEXT))
        lay.addWidget(self.view, 1)

        foot = QHBoxLayout()
        foot.setSpacing(T.S2)
        self.hint = label("", "Faint")
        self.hint.setWordWrap(True)
        foot.addWidget(self.hint, 1)

        if file_path:
            btn_folder = QPushButton(tr("開啟所在資料夾"))
            btn_folder.setObjectName("Pill")
            btn_folder.clicked.connect(self._open_folder)
            foot.addWidget(btn_folder)

        btn_copy = QPushButton(tr("複製全部"))
        btn_copy.setObjectName("Secondary")
        btn_copy.clicked.connect(self._copy)
        foot.addWidget(btn_copy)

        btn_close = QPushButton(tr("關閉"))
        btn_close.setObjectName("Primary")
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        lay.addLayout(foot)

        if file_path:
            self.hint.setText(tr("已存檔：%s") % file_path)

    def _copy(self):
        QApplication.clipboard().setText(self.body)
        self.hint.setText(tr("已複製到剪貼簿，可直接貼進回報信件。"))

    def _open_folder(self):
        from PyQt5.QtCore import QUrl
        from PyQt5.QtGui import QDesktopServices
        folder = os.path.dirname(self.file_path) or "."
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


def show(title: str, subtitle: str, body: str, file_path: str = "") -> int:
    """建立一個臨時 QApplication 顯示結果。供 --selftest / --report 使用。"""
    app = QApplication.instance()
    created = app is None
    if created:
        app = QApplication([])
        app.setStyle("Fusion")
        app.setPalette(T.palette())
        from core import settings
        T.apply_scale(settings.get("ui_scale", 1.0))
        app.setStyleSheet(T.qss())
    dlg = DiagnosticDialog(title, subtitle, body, file_path)
    dlg.exec_()
    return 0
