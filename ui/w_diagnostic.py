"""診斷輸出視窗。

打包後 ``console=False``，`--selftest` 與 `--report` 的 stdout 不會回到終端機，
使用者等於什麼都看不到。這裡把結果顯示成可捲動、可複製的視窗，
並附上檔案路徑，讓回報問題時能直接貼上。

連線測試另外有 ``SelfTestResultDialog``：使用者是 HR，只需要知道成功或失敗，
逐行的檢查結果收在「查看詳細內容」後面。
"""

from __future__ import annotations

import os

from core.i18n import tr
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QLabel,
                             QPlainTextEdit, QPushButton, QVBoxLayout)

from . import theme as T
from .widgets.common import StatusIcon, hline, label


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


class SelfTestResultDialog(QDialog):
    """連線測試的結果：只有成功或失敗，下一步一句話講完。"""

    def __init__(self, ok: bool, body: str, parent=None):
        super().__init__(parent)
        self.ok = ok
        self.body = body
        self.setWindowTitle(tr("連線測試"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setFixedWidth(T.sp(480))
        self.setStyleSheet("QDialog { background:%s; }" % T.BG)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S4)
        lay.setSpacing(T.S3)

        self.icon = StatusIcon("done" if ok else "warn", T.GREEN if ok else T.RED,
                               T.sp(56))
        lay.addWidget(self.icon, 0, Qt.AlignHCenter)

        self.title_label = label(tr("測試成功") if ok else tr("測試失敗"), "H1")
        self.title_label.setAlignment(Qt.AlignHCenter)
        self.title_label.setStyleSheet(
            "QLabel#H1 { background: transparent; color:%s; }" % (T.GREEN if ok else T.RED))
        lay.addWidget(self.title_label)

        self.message = label(
            tr("已連上公司 AI，可以開始使用了。") if ok else
            tr("沒有連上公司 AI。\n請確認公司網路正常、已完成 SSO 登入，並關掉之前開啟的 "
               "Chrome 視窗，再雙擊「連線測試」試一次。\n仍然失敗的話，請按「複製結果」貼給 HRDS。"),
            "Body", wrap=True)
        self.message.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.message)

        self.hint = label("", "Faint", wrap=True)
        self.hint.setAlignment(Qt.AlignHCenter)
        self.hint.setVisible(False)
        lay.addWidget(self.hint)
        lay.addSpacing(T.S3)

        foot = QHBoxLayout()
        foot.setSpacing(T.S2)
        self.btn_detail = QPushButton(tr("查看詳細內容"))
        self.btn_detail.setObjectName("Link")
        self.btn_detail.clicked.connect(self._show_detail)
        foot.addWidget(self.btn_detail)
        foot.addStretch(1)

        self.btn_copy = None
        if not ok:
            self.btn_copy = QPushButton(tr("複製結果"))
            self.btn_copy.setObjectName("Primary")
            self.btn_copy.clicked.connect(self._copy)
            foot.addWidget(self.btn_copy)

        self.btn_close = QPushButton(tr("關閉"))
        self.btn_close.setObjectName("Primary" if ok else "Secondary")
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        lay.addLayout(foot)

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def _fit(self):
        # 高度要照換行後的實際行數算。交給 sizeHint 的話，Qt 用換行前的估值決定
        # 視窗高度，多出來的空間會平分進標題與訊息之間，失敗畫面看起來鬆掉。
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))

    def _copy(self):
        QApplication.clipboard().setText(self.body)
        self.hint.setText(tr("已複製到剪貼簿，可直接貼進回報信件。"))
        self.hint.setVisible(True)
        self._fit()

    def _show_detail(self):
        DiagnosticDialog(tr("連線測試詳細內容"), "", self.body, parent=self).exec_()


_app = None


def _ensure_app():
    """臨時的 QApplication，外觀設定跟 main.py 一致。

    這條路徑不經過 main.py 的正常啟動，少設哪一樣畫面就跟使用者平常看到的不一樣
    （語言沒設的話，英文介面的使用者會看到中文）。

    **一定要留一個參照（``_app``）**：沒有人接住的話 QApplication 一離開這個函式就被
    回收，下一行建視窗時整個行程無聲結束 —— 使用者雙擊之後什麼都看不到。
    """
    global _app
    app = QApplication.instance()
    if app is None:
        if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
            QApplication.setHighDpiScaleFactorRoundingPolicy(
                Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
        app = QApplication([])
        app.setStyle("Fusion")
        app.setPalette(T.palette())
        from core import i18n, settings
        T.apply_scale(settings.get("ui_scale", 1.0))
        i18n.set_language(settings.get("ui_lang", "zh-TW"))
        app.setFont(T.app_font())
        app.setStyleSheet(T.qss())
        _app = app
    return app


def show(title: str, subtitle: str, body: str, file_path: str = "") -> int:
    """建立一個臨時 QApplication 顯示結果。供 --report / --cleanup 使用。"""
    _ensure_app()
    dlg = DiagnosticDialog(title, subtitle, body, file_path)
    dlg.exec_()
    return 0


def show_result(ok: bool, body: str) -> int:
    """連線測試（--selftest）的結果視窗。"""
    _ensure_app()
    dlg = SelfTestResultDialog(ok, body)
    dlg.exec_()
    return 0
