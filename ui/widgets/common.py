"""共用 UI 元件。所有顏色一律取自 theme，元件內不寫死色碼。"""

from __future__ import annotations

from PyQt5.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout,
                             QWidget)

from .. import theme as T


# --------------------------------------------------------------------------
def hline() -> QFrame:
    f = QFrame(); f.setObjectName("Divider"); f.setFixedHeight(1)
    return f


def vline() -> QFrame:
    f = QFrame(); f.setObjectName("VDivider"); f.setFixedWidth(1)
    return f


def card(*, padding: int = 0, spacing: int = 0) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame(); f.setObjectName("Card")
    padding = padding or T.S4
    spacing = spacing or T.S3
    lay = QVBoxLayout(f)
    lay.setContentsMargins(padding, padding, padding, padding)
    lay.setSpacing(spacing)
    return f, lay


def label(text: str, kind: str = "Body", wrap: bool = False) -> QLabel:
    lb = QLabel(text); lb.setObjectName(kind)
    lb.setAttribute(Qt.WA_StyledBackground, False)
    lb.setAutoFillBackground(False)
    if wrap:
        lb.setWordWrap(True)
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def body_text(text: str) -> QLabel:
    """正文：大行距、可選取、自動換行。"""
    lb = QLabel(text)
    lb.setObjectName("Body")
    lb.setWordWrap(True)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    lb.setStyleSheet("line-height:%dpx;" % int(T.FS_MD * T.LH))
    return lb


class ElidedLabel(QLabel):
    """寬度不夠時把自己的文字截成「…」，而不是把旁邊的元件擠出畫面。

    QLabel 的最小寬度就是完整文字的寬度，放進 QHBoxLayout 之後，
    文字一長就會把同一列右邊的東西推出視窗外 —— 而且**不會有任何錯誤**，
    使用者只會發現按鈕不見了。實測：縮放 1.5、視窗 1440 寬時，
    TopBar 的 Save 與 New 完全按不到。

    水平策略設 Ignored 是關鍵：Preferred 仍然會拿完整文字寬度當下限，
    版面照樣擠不下。截斷後全文放進 tooltip，資訊不會消失。
    """

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text: str):
        self._full = text or ""
        self.setToolTip(self._full)
        super().setText(self._elided())

    def fullText(self) -> str:
        return self._full

    def _elided(self) -> str:
        return QFontMetrics(self.font()).elidedText(
            self._full, Qt.ElideRight, max(0, self.width()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        super().setText(self._elided())


def spacer(h: int = 0) -> QWidget:
    w = QWidget()
    if h:
        w.setFixedHeight(h)
    else:
        w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    w.setStyleSheet("background: transparent;")
    return w


# --------------------------------------------------------------------------
class Pill(QLabel):
    """狀態膠囊：小圓角、淡色底、深色字。"""

    def __init__(self, text: str, fg: str, bg: str, parent=None, bold: bool = True):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.set_colors(fg, bg, bold)

    def set_colors(self, fg: str, bg: str, bold: bool = True):
        # 字級用 QFont 設定而非 QSS：QSS 的 font-size 不一定會反映到 sizeHint，
        # 放進 QTableWidget 的 cellWidget 時會被裁掉頭尾（踩過的雷）。
        f = self.font()
        f.setPixelSize(T.FS_XS)
        f.setBold(bold)
        self.setFont(f)
        # font-size 必須同時寫進 QSS：全域 QWidget 的 font-size 會蓋掉 setFont()。
        self.setStyleSheet(
            "background:%s; color:%s; border-radius:%dpx; padding:2px 10px;"
            "font-size:%dpx; font-weight:%d;"
            % (bg, fg, T.R_PILL, T.FS_XS, 700 if bold else 500))
        # QLabel 的 sizeHint 不會計入 QSS 的 padding，放進 table cellWidget 會被裁頭尾，
        # 因此明確算一次寬高。
        fm = QFontMetrics(f)
        self.setFixedHeight(fm.height() + T.sp(7))
        self.setMinimumWidth(fm.horizontalAdvance(self.text()) + T.sp(22))

    @staticmethod
    def source(src: str) -> "Pill":
        fg, bg, txt = T.SOURCE_COLORS.get(src, T.SOURCE_COLORS["missing"])
        return Pill(txt, fg, bg)

    @staticmethod
    def severity(sev: str) -> "Pill":
        fg, bg, txt = T.SEVERITY_COLORS.get(sev, T.SEVERITY_COLORS["low"])
        return Pill(txt, fg, bg)

    @staticmethod
    def priority(p: str, rank: int = 0) -> "Pill":
        """給了 rank 就依 rank 上色；沒給則退回舊的 label 對照（回溯相容）。"""
        if rank:
            fg, bg = T.priority_colors(rank)
        else:
            fg, bg = T.PRIORITY_COLORS.get(p, (T.GREY, T.GREY_SOFT))
        return Pill(p, fg, bg)

    @staticmethod
    def plain(text: str) -> "Pill":
        return Pill(text, T.TEXT_2, T.GREY_SOFT, bold=False)


# --------------------------------------------------------------------------
class NumberBadge(QWidget):
    """流程序號徽章：圓形數字，避免使用裝飾性 Unicode。"""

    STATE_COLORS = {
        "idle": (T.TEXT_3, T.GREY_SOFT, T.GREY_SOFT),
        "active": ("#FFFFFF", T.PRIMARY, T.PRIMARY),
        "done": ("#FFFFFF", T.GREEN, T.GREEN),
        "error": ("#FFFFFF", T.RED, T.RED),
    }

    def __init__(self, n: int, size: int = 0, parent=None):
        super().__init__(parent)
        self.n = n
        self._state = "idle"
        size = size or T.sp(24)
        self.setFixedSize(size, size)

    def set_state(self, s: str):
        if s != self._state:
            self._state = s
            self.update()

    def paintEvent(self, _):
        fg, bg, bd = self.STATE_COLORS.get(self._state, self.STATE_COLORS["idle"])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(QColor(bd), 1))
        p.setBrush(QColor(bg))
        p.drawEllipse(r)
        f = QFont(); f.setPixelSize(int(self.height() * 0.5)); f.setBold(True)
        p.setFont(f); p.setPen(QColor(fg))
        text = "\u2713" if self._state == "done" else ("!" if self._state == "error" else str(self.n))
        p.drawText(r, Qt.AlignCenter, text)
        p.end()


# --------------------------------------------------------------------------
class ScoreRing(QWidget):
    """0–100 分環。厚度細、留白足，不做漸層或陰影。"""

    def __init__(self, size: int = 0, thickness: int = 0, parent=None):
        super().__init__(parent)
        self._value = 0
        self._caption = ""
        self.thickness = thickness or T.sp(9)
        size = size or T.sp(116)
        self.setFixedSize(size, size)

    def set_value(self, v: int, caption: str = ""):
        self._value = max(0, min(100, int(v)))
        self._caption = caption
        self.update()

    def _color(self) -> str:
        if self._value >= 80:
            return T.GREEN
        if self._value >= 60:
            return T.AMBER_ACCENT
        return T.RED

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        m = self.thickness / 2 + 1
        rect = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)
        p.setPen(QPen(QColor(T.DIVIDER), self.thickness, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, 0, 360 * 16)
        p.setPen(QPen(QColor(self._color()), self.thickness, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, 90 * 16, -int(360 * 16 * self._value / 100))

        f = QFont(); f.setPixelSize(int(self.height() * 0.29)); f.setBold(True)
        p.setFont(f); p.setPen(QColor(T.TEXT))
        p.drawText(rect.adjusted(0, -6 if self._caption else 0, 0, -6 if self._caption else 0),
                   Qt.AlignCenter, str(self._value))
        if self._caption:
            f2 = QFont(); f2.setPixelSize(T.FS_XS)
            p.setFont(f2); p.setPen(QColor(T.TEXT_2))
            p.drawText(rect.adjusted(0, int(rect.height() * 0.42), 0, 0),
                       Qt.AlignHCenter | Qt.AlignTop, self._caption)
        p.end()


# --------------------------------------------------------------------------
class MiniBar(QWidget):
    """子項分數橫條。左標籤、右數值、下方細條，最後一行是 meta。

    meta 這一行是刻意加的，它回答使用者看到分數時的第一個問題：
    **「這個數字是誰算的、那些扣掉的分扣在哪裡？」**

    畫面上同時存在兩種可信度完全不同的數字 —— 本地決定性計算的（跑幾次都
    一樣）與 AI 評的（會飄）—— 兩者長得一模一樣的話，使用者第二天重跑看到
    分數變了，會連帶不信任旁邊那些本來絕對可靠的統計。
    """

    def __init__(self, title: str, desc: str = "", parent=None):
        super().__init__(parent)
        self._v = 0
        self.setMinimumHeight(T.sp(44))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(4)
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        self.lb = label(title, "Label")
        self.val = label("0", "Label")
        self.val.setAlignment(Qt.AlignRight)
        row.addWidget(self.lb); row.addStretch(1); row.addWidget(self.val)
        lay.addLayout(row)
        self.bar = _Bar()
        lay.addWidget(self.bar)
        if desc:
            lay.addWidget(label(desc, "Faint"))
        # 獨立一行而不是接在 desc 後面：接在後面的話字級一大就會超出欄寬，
        # 而 QLabel 被壓縮時是**靜默**裁掉尾巴的（§8）。
        self.meta = label("", "Faint")
        self.meta.setWordWrap(True)
        self.meta.setVisible(False)
        lay.addWidget(self.meta)

    def set_value(self, v: int):
        self._v = v
        self.val.setText(str(v))
        self.bar.set_value(v)

    def set_meta(self, text: str):
        self.meta.setText(text or "")
        self.meta.setVisible(bool(text))


class _Bar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._v = 0
        self.setFixedHeight(T.sp(6))

    def set_value(self, v: int):
        self._v = max(0, min(100, int(v)))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.DIVIDER))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 3, 3)
        col = T.GREEN if self._v >= 80 else (T.AMBER_ACCENT if self._v >= 60 else T.RED)
        p.setBrush(QColor(col))
        p.drawRoundedRect(QRectF(0, 0, self.width() * self._v / 100.0, self.height()), 3, 3)
        p.end()


# --------------------------------------------------------------------------
class ProgressDot(QWidget):
    """Section 完整度的小圓環（大綱樹用）。"""

    def __init__(self, size: int = 0, parent=None):
        super().__init__(parent)
        self._ratio = 0.0
        size = size or T.sp(14)
        self.setFixedSize(size, size)

    def set_ratio(self, r: float):
        self._ratio = max(0.0, min(1.0, r))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        p.setPen(QPen(QColor("#DFE3E7"), 3))
        p.drawArc(rect, 0, 360 * 16)
        col = T.GREEN if self._ratio >= 1.0 else (T.AMBER_ACCENT if self._ratio > 0 else T.TEXT_3)
        p.setPen(QPen(QColor(col), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, 90 * 16, -int(360 * 16 * self._ratio))
        p.end()


# --------------------------------------------------------------------------
class ClickableFrame(QFrame):
    clicked = pyqtSignal()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)
