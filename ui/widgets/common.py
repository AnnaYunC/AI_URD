"""共用 UI 元件。所有顏色一律取自 theme，元件內不寫死色碼。"""

from __future__ import annotations

import html

from PyQt5.QtCore import (QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt,
                          pyqtSignal)
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                             QVBoxLayout, QWidget)

from core.i18n import tr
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


def required_label(text: str) -> str:
    """必填欄位的標籤：文字後面黏一個紅色星號（rich text，交給 `label()` 用）。"""
    return '%s <span style="color:%s;">*</span>' % (html.escape(text), T.RED)


def rich_body(text: str, *, size: int = 0, color: str = "") -> str:
    """把純文字包成**真的有行距**的 rich text HTML。

    為什麼需要這個函式：**QSS 沒有 `line-height`。**
    `setStyleSheet("line-height:23px")` 會被 Qt 靜默忽略 —— 實測同一段文字、
    同一個寬度，加不加那一行渲染高度完全一樣（65 / 65）；換成 rich text 的
    `<div style="line-height:165%">` 才會變成 113。所以舊版的 `T.LH = 1.65`
    從頭到尾沒有被畫出來過，內文一直跑在字型預設行距（中文字型約 1.15），
    而那是「文字很擠、不好讀」最直接的成因。

    這正是這個專案最怕的那種失敗：**不拋錯、測試全綠、文件上寫著 1.65。**
    `tools/uitest_readability.py` 就是為了讓它不能再默默退回去。

    跳脫與換行要自己處理：純文字進 HTML 之後 `<` 會被當標籤、換行符會被當成空白摺疊掉。
    """
    size = size or T.FS_READ
    color = color or T.TEXT
    esc = html.escape(str(text or "")).replace(chr(10), "<br>")
    return ('<div style="line-height:%d%%; font-size:%dpx; color:%s;">%s</div>'
            % (int(T.LH * 100), size, color, esc))


def body_text(text: str, *, size: int = 0) -> QLabel:
    """正文：真行距、閱讀字級、可選取、自動換行。

    `size` 留給空間本來就窄的地方（例如 330px 的佐證面板）：那裡用 16px
    每行只剩 20 個字，行寬過短一樣不好讀，所以那邊傳 `T.FS_MD`。
    """
    lb = QLabel()
    lb.setObjectName("Body")
    lb.setTextFormat(Qt.RichText)
    lb.setText(rich_body(text, size=size))
    lb.setWordWrap(True)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


# 編輯框最少要這麼多行。rows=4 的欄位算出來只有三行多一點，
# 打兩句話就開始捲動 —— 而使用者是來把 AI 漏掉的東西補上的，不是填表格。
EDIT_MIN_ROWS = 5
# QSS 給輸入框的內距（`padding: 7px 10px`）加上 1px 邊框，上下各一份。
# 不加回去的話算出來的高度剛好少掉一行。
_EDIT_CHROME = (7 + 1) * 2


def edit_box(text: str = "", rows: int = 4, *, min_rows=EDIT_MIN_ROWS):
    """URD 內容的輸入框。**唯一的建立入口**，所有章節共用。

    兩件事以前是壞的（2026-09-02 使用者回報「編輯的框框不好辨識、不好打字」）：

    1. **字會變小。** 唯讀時走 `body_text()`，那是閱讀字級 16px ＋ 真行距
       1.65；一按編輯就換成 QTextEdit，吃全域 QSS 的 `QWidget { font-size:
       14px }`、行距回到字型預設的 1.15。同一段文字在檢視與編輯之間換兩種
       大小，「這是同一個東西」的感覺就沒了，而且變小的那個才是要打字的。
    2. **高度是用寫死的 24px/行 算的**，比一行真正佔的高度（16 × 1.65 ≈ 26）
       還小。rows=4 的欄位因此只有三行多，加上內距實際看得到的更少。

    現在字級與行高都從 `T.FS_READ` / `T.LH` 推導，跟閱讀模式同一組來源。
    **字級要同時寫進 QFont 與 QSS** —— 全域的 `QWidget { font-size }` 會蓋掉
    只設 QFont 的情況，而 QFontMetrics 量的是 QFont，兩邊不一致就會算錯高度
    （§8 踩過的雷）。
    """
    from PyQt5.QtGui import QTextBlockFormat, QTextCursor
    from PyQt5.QtWidgets import QTextEdit

    ed = QTextEdit()
    f = QFont(ed.font())
    f.setPixelSize(T.FS_READ)
    ed.setFont(f)
    ed.setStyleSheet("QTextEdit { font-size:%dpx; }" % T.FS_READ)
    ed.setPlainText(str(text or ""))

    # QSS 沒有 line-height（§6.1），QTextEdit 也不吃 —— 行距只能設在
    # 文件的 block format 上。設一次就好：Qt 在分段時會沿用前一段的格式，
    # 所以之後打的 Enter 也保有行距。
    cur = QTextCursor(ed.document())
    cur.select(QTextCursor.Document)
    bf = QTextBlockFormat()
    bf.setLineHeight(int(T.LH * 100), QTextBlockFormat.ProportionalHeight)
    cur.mergeBlockFormat(bf)
    ed.document().clearUndoRedoStacks()

    line = int(QFontMetrics(f).lineSpacing() * T.LH)
    floor = EDIT_MIN_ROWS if min_rows is None else int(min_rows)
    ed.setMinimumHeight(line * max(floor, int(rows or 0)) + T.sp(_EDIT_CHROME))
    return ed


def reading_column(max_width: int, *, margin: int = None, spacing: int = 0):
    """建一個**置中、有行寬上限**的閱讀欄，回傳 (holder, column, layout)。

    `holder` 塞進 QScrollArea，內容加進 `layout`。

    為什麼需要行寬上限：中欄無條件吃滿剩餘寬度的話，1920 的螢幕上一行會排到
    80 個全形字，是中文排版舒適區（30–45 字）的兩倍 —— 這是使用者實際回報
    「三窗格讓中間的 URD 不易閱讀」的根因。問題不在窗格數：側欄佔的從來不是
    「閱讀的空間」，是「本來就不該給文字的空間」。

    **這是 max 不是 min。** 1280 的筆電上中欄本來就只有 ~600px，上限根本
    不會生效，所以它不會讓小螢幕更擠。

    兩側 stretch 各 1、內容欄 stretch 100：內容欄會吃掉幾乎所有寬度**直到
    自己的 maximumWidth 為止**，剩下的才由兩側平分。用 stretch 而不是固定
    spacer，視窗變窄時內容欄才會跟著縮而不是被擠出畫面。
    """
    holder = QWidget()
    holder.setStyleSheet(T.with_tip("background:%s;" % T.BG))
    outer = QHBoxLayout(holder)
    # `margin or T.S5` 不行：巢狀使用時內層要的正是 0，而 0 是 falsy。
    m = T.S5 if margin is None else margin
    outer.setContentsMargins(m, m, m, m)
    outer.setSpacing(0)

    column = QWidget()
    # 「透明」會套到欄裡每一個子孫，而且蓋過全域 QSS —— Primary 按鈕因此
    # 變透明、白字消失。同一張樣式表裡把它再宣告一次（帶 ID 的規則勝過 `*`；
    # `theme.primary_button_qss()` 的說明）。**要寫成 `* { }`**：裸宣告
    # （`background:transparent;`）後面一接規則，整張樣式表就解析失敗、
    # 被 Qt 靜默丟掉 —— 實測按鈕變成外層的灰底。
    # 提示框也一樣會被 `*` 套成透明（透明的頂層視窗畫出來是**黑的**），所以
    # 同一張表裡再宣告一次提示框的樣子（`theme.tooltip_qss()` 的說明）。
    column.setStyleSheet("* { background: transparent; }" + T.primary_button_qss()
                         + T.card_qss() + T.tooltip_qss())
    column.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    column.setMaximumWidth(max_width)
    lay = QVBoxLayout(column)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing or T.S4)

    outer.addStretch(1)
    outer.addWidget(column, 100)
    outer.addStretch(1)
    return holder, column, lay


# 拖曳選字的容忍值：按下與放開之間超過這個距離就不算「點擊」，
# 使用者是在選字，不該順便觸發別的事。
CLICK_SLOP = 6


class _TextClickForwarder(QObject):
    """把可選取內文吃掉的點擊，轉發給它所在的卡片。**不攔截事件。**

    Qt 的規則是：`TextSelectableByMouse` 的 QLabel 會接受滑鼠事件並停止冒泡。
    所以「點欄位 -> 右欄顯示佐證」在點到空白處時正常、**點到文字就完全失效**
    —— 而文字正是使用者會點的地方。這個 bug 不會拋錯，只會讓人以為功能壞了。

    只掛在「可選取的 QLabel」上，理由是它們一定會吃掉事件，轉發不會與卡片
    自己的 `mouseReleaseEvent` 重複觸發。不可選取的標籤本來就會冒泡上去。

    `eventFilter` 一律回 `False`：選字、雙擊選詞、右鍵選單都要照常運作，
    這裡只是「順便也通知卡片」。
    """

    def __init__(self, parent, on_click):
        super().__init__(parent)
        self._on_click = on_click
        self._press = None

    def attach(self, root):
        for lb in root.findChildren(QLabel):
            if not (lb.textInteractionFlags() & Qt.TextSelectableByMouse):
                continue
            if getattr(lb, "_urd_click_fwd", False):
                continue
            lb._urd_click_fwd = True
            lb.installEventFilter(self)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            self._press = ev.globalPos()
        elif t == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton:
            start, self._press = self._press, None
            if start is not None and (ev.globalPos() - start).manhattanLength() <= CLICK_SLOP:
                self._on_click()
        return False


def forward_text_clicks(root, on_click):
    """讓 `root` 底下可選取的內文也點得到 `root` 自己。

    可以重複呼叫：重建內容（例如切換編輯模式）之後再叫一次即可，
    已經掛過的標籤不會重複掛。
    """
    fwd = getattr(root, "_urd_click_fwd_obj", None)
    if fwd is None:
        fwd = _TextClickForwarder(root, on_click)
        root._urd_click_fwd_obj = fwd
    fwd.attach(root)
    return fwd


# 量文字高度的唯一正確作法：**問那個真正要畫它的 widget。**
#
# 試過三種從字型推算的方式，每一種都比 QLabel 實際畫出來的少，症狀都一樣
# ——最後一行的下半截被切掉，而且不拋錯、離屏截圖也看不出來：
#
#   QFontMetrics.lineSpacing() * n          少最後一行的 leading
#   QFontMetrics.boundingRect("中\n中")     與「自動換行成兩行」的結果不同
#   QTextLayout 的 line.height() 加總        仍比 QLabel 少一截
#
# 所以 ClampedLabel 拿自己當量尺：把 N 行的樣本放進去問 heightForWidth()。


class ClampedLabel(QLabel):
    # 截斷狀態改變時發出（True = 有被截斷）。`Expandable` 靠它決定「展開」
    # 要不要出現 —— 全文本來就放得下時，那顆鈕按了什麼都不會變。
    clamp_changed = pyqtSignal(bool)

    """最多顯示 N 行，超過就截斷加 `…`，全文放 tooltip。

    為什麼需要它：需求清單的列高是固定的（表格要能一眼掃完），而描述長度
    不固定 —— 兩者一定會打架，而 Qt 打架的方式是**把文字裁掉一半**，
    不報錯。與其讓列高跟著內容長（試過，會連動欄寬策略一起壞掉），
    不如明確地限制內容：清單是總表，完整內容在 Requirement Detail（§3.3）。

    水平策略 `Ignored`（同 `ElidedLabel`）：不然它會用完整文字的寬度當下限，
    把整張表的最小寬度撐爆。
    """

    def __init__(self, text: str = "", lines: int = 2, parent=None):
        super().__init__(parent)
        self._full = str(text or "")
        self._lines = max(1, int(lines))
        self._busy = False
        self.clamped = False
        # True：沒被截斷時縮到內容實際的高度（`Expandable` 用）。需求清單要
        # 固定列高，所以預設 False。
        self.shrink = False
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setToolTip(self._full)
        self._apply()

    def setText(self, text: str):
        self._full = str(text or "")
        self.setToolTip(self._full)
        self._apply()

    def fullText(self) -> str:
        return self._full

    def line_count(self) -> int:
        return self._lines

    def setFont(self, f):
        super().setFont(f)
        self._apply()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply()

    def budget(self) -> int:
        """`_lines` 行在目前字型下、這個 QLabel 畫出來需要的高度。"""
        w = max(1, self.width())
        keep = super().text()
        try:
            super().setText("\n".join(["\u4e2d"] * self._lines))
            return max(1, self.heightForWidth(w))
        finally:
            super().setText(keep)

    def _apply(self):
        if self._busy:
            return
        self._busy = True
        try:
            w = max(1, self.width())
            if self.shrink:
                # QLabel 的 heightForWidth 會被自己的最小／最大高度夾住 ——
                # 上一輪 setFixedHeight 過的話，一行字也量成兩行。先放開再量。
                self.setMinimumHeight(0)
                self.setMaximumHeight(16777215)
            budget = self.budget()
            self.setFixedHeight(budget)
            text = self._full
            super().setText(text)
            if self.heightForWidth(w) > budget:
                # 二分搜尋截斷點。條件用 QLabel 自己的 heightForWidth，
                # 量的與畫的因此不可能不一致。
                lo, hi = 0, len(text)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    super().setText(text[:mid].rstrip() + "\u2026")
                    if self.heightForWidth(w) <= budget:
                        lo = mid
                    else:
                        hi = mid - 1
                super().setText(text[:lo].rstrip() + "\u2026")
            was, self.clamped = self.clamped, super().text() != text
            if self.shrink and not self.clamped:
                # heightForWidth 至少回傳 minimumHeight（剛剛設成兩行的預算），
                # 所以要先放開再量，一行字才量得到一行的高度。
                self.setMinimumHeight(0)
                self.setFixedHeight(max(1, self.heightForWidth(w)))
            if was != self.clamped:
                self.clamp_changed.emit(self.clamped)
        finally:
            self._busy = False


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
    w.setStyleSheet(T.with_tip("background: transparent;"))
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
        #
        # **FS_XS（11px）升到 FS_SM（13px）。** 這些徽章承載的是「這句話
        # 能不能信」（Extracted / Inferred）、「這條需求多急」（優先級）
        # 這類重要語意，卻是全頁最小的字——旁邊 16px 的內文一比，
        # 徽章反而是最容易被忽略、最難讀的東西。
        f = self.font()
        f.setPixelSize(T.FS_SM)
        f.setBold(bold)
        self.setFont(f)
        # font-size 必須同時寫進 QSS：全域 QWidget 的 font-size 會蓋掉 setFont()。
        # **帶選擇器**：不帶的話這些宣告也會套到這顆膠囊的 tooltip 上（Qt 把持有者
        # 的樣式表交給提示框），提示框變成淡靛底、圓角膠囊、粗體 —— 2026-10-15 的
        # tooltip 對比檢查抓到。`QLabel { }` 也不行：提示框本身就是 QLabel。
        self.setObjectName("StatusPill")
        self.setStyleSheet(
            "QLabel#StatusPill { background:%s; color:%s; border-radius:%dpx; padding:2px 10px;"
            "font-size:%dpx; font-weight:%d; }"
            % (bg, fg, T.R_PILL, T.FS_SM, 700 if bold else 500))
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
        # 同色系微漸層（亮端在起點），不引入第二個顏色（theme 開頭的視覺語言）。
        from PyQt5.QtGui import QBrush, QLinearGradient
        base = QColor(self._color())
        g = QLinearGradient(rect.topLeft(), rect.bottomRight())
        g.setColorAt(0.0, base.lighter(125))
        g.setColorAt(1.0, base)
        p.setPen(QPen(QBrush(g), self.thickness, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, 90 * 16, -int(360 * 16 * self._value / 100))

        # **把滿分寫出來。** 「87」單獨放在一個圓環裡，使用者第一個問題是
        # 「87 分是滿分幾分？」—— 那個問題不該存在（2026-09-02 回報）。
        # 分子用大字、「/100」用小字接在後面，一眼就看得出比例。
        # 大數字放大、字重變輕：Apple 的儀表數字是細的，粗的大數字讀起來像標語。
        big = QFont(); big.setPixelSize(int(self.height() * 0.31)); big.setWeight(QFont.Light)
        small = QFont(); small.setPixelSize(int(self.height() * 0.15)); small.setBold(True)
        dy = -6 if self._caption else 0
        num, denom = str(self._value), "/100"
        w_num = QFontMetrics(big).horizontalAdvance(num)
        w_den = QFontMetrics(small).horizontalAdvance(denom)
        x0 = rect.center().x() - (w_num + w_den) / 2.0
        base = rect.center().y() + dy + QFontMetrics(big).capHeight() / 2.0
        p.setPen(QColor(T.TEXT))
        p.setFont(big)
        p.drawText(QPointF(x0, base), num)
        p.setFont(small)
        p.setPen(QColor(T.TEXT_3))
        p.drawText(QPointF(x0 + w_num + 1, base), denom)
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
        # 說明 ⓘ：**跟 Intake／URD 同一個元件**（行內、點一下開小視窗）。
        # 2026-09-04 使用者回報兩次「hover 不出現說明」（遠端桌面），所以點擊是
        # 保證會出現的那條路；2026-10-15 使用者要求這四顆也要跟別處一樣是
        # popup —— 舊版是字型字元「ⓘ」的按鈕、點了把說明就地攤開，同一個圖示
        # 在這一頁跟別頁的行為不一樣。
        self.info = InlineInfo(self.lb)
        self.val = label("0", "Label")
        self.val.setAlignment(Qt.AlignRight)
        self._row = row
        row.addWidget(self.lb, 1)
        row.addWidget(self.val, 0, Qt.AlignTop)
        lay.addLayout(row)
        self.bar = _Bar()
        lay.addWidget(self.bar)
        if desc:
            # **wordWrap 一定要開。** 不開的話這個 QLabel 的最小寬度就是整串
            # 文字，而四個 MiniBar 是放在一個等權的 2×2 grid 裡 —— 最長的那句
            # 會把**它那一欄**撐寬，另一欄跟著被壓縮。中文的四句都很短所以
            # 看不出來；英文的 coverage 那句需要 468px，於是左欄 468、
            # 右欄只剩 388，使用者看到的就是「右邊比左邊窄」
            # （2026-09-17 回報）。這跟 `help` 那個標籤是同一個理由。
            d = label(desc, "Faint")
            d.setWordWrap(True)
            lay.addWidget(d)
        self._help = ""
        # 獨立一行而不是接在 desc 後面：接在後面的話字級一大就會超出欄寬，
        # 而 QLabel 被壓縮時是**靜默**裁掉尾巴的（§8）。
        self.meta = label("", "Faint")
        self.meta.setWordWrap(True)
        self.meta.setVisible(False)
        # meta 與它旁邊的連結（AI Analysis 的「待補 N 項」）同一行。
        self._meta_row = QHBoxLayout()
        self._meta_row.setContentsMargins(0, 0, 0, 0)
        self._meta_row.setSpacing(T.sp(8))
        self._meta_row.addWidget(self.meta)
        self._meta_row.addStretch(1)
        lay.addLayout(self._meta_row)

    def set_value(self, v: int):
        self._v = v
        # 與 ScoreRing 一致：分數一定帶滿分，不讓使用者自己猜基準。
        self.val.setText("%d / 100" % v)
        self.bar.set_value(v)

    def set_glyph(self, kind: str):
        """名稱前的分類圖示（補齊清單裡同一項用同一個圖示）。"""
        g = Glyph(kind, T.TEXT_2, T.sp(16))
        self.glyph = g
        self._row.insertWidget(0, g, 0, Qt.AlignVCenter)
        self._row.insertSpacing(1, T.sp(6))

    def set_help(self, text: str):
        """設定說明。空字串就不顯示圖示 —— 一個點了沒反應的 ⓘ 比沒有更糟。"""
        text = (text or "").strip()
        self._help = text
        self.info.setText(text)
        self.bar.setToolTip(text)

    def _toggle_help(self):
        """點 ⓘ：開說明小視窗（`show_info_popup`），不是就地攤開。"""
        if self._help:
            self.info.show_popup()

    def help_visible(self) -> bool:
        return self.info.popup_visible()

    def add_meta_widget(self, w: QWidget):
        """放在 meta 那一行、緊接在文字後面（例如「待補 N 項」）。"""
        self._meta_row.insertWidget(self._meta_row.count() - 1, w, 0, Qt.AlignVCenter)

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
        # 同色系微漸層：左亮右深（theme 開頭的視覺語言）。
        from PyQt5.QtGui import QLinearGradient
        w = self.width() * self._v / 100.0
        g = QLinearGradient(0, 0, max(1.0, w), 0)
        g.setColorAt(0.0, QColor(col).lighter(125))
        g.setColorAt(1.0, QColor(col))
        p.setBrush(g)
        r = self.height() / 2.0
        p.drawRoundedRect(QRectF(0, 0, w, self.height()), r, r)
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


# --------------------------------------------------------------------------
# 狀態符號 —— **一個語意一個形狀**（2026-10-14 UI/UX 審查）
#
# 以前「勾選框」「選中的文件」「題目」「完成」全部是同一塊藍色實心方塊，
# 使用者分不出哪一個能按、哪一個只是在講狀態。現在的分工：
#
#   QCheckBox      能按的開關，打勾（theme.check_image）
#   選中的文件       主色框線（Export 的 DocBlock），不用符號
#   question       一道題目（追問表）—— 只是標記，不能按
#   done           已完成（綠色勾）
#   warn           要注意／缺漏（琥珀驚嘆號）
#   dot            狀態點（分頁列）
#
# 全部用 QPainter 畫，不用 emoji 或字型裡的符號（theme 開頭那條規則：
# 跨系統字型渲染不一致），也不用 SVG（打包後的 qsvg 外掛沒驗過）。
# --------------------------------------------------------------------------
class StatusIcon(QWidget):
    KINDS = ("question", "done", "warn", "dot")

    def __init__(self, kind: str, color: str = "", size: int = 0, parent=None):
        super().__init__(parent)
        self.kind = kind if kind in self.KINDS else "dot"
        self.color = color or {"question": T.PRIMARY, "done": T.GREEN,
                               "warn": T.AMBER, "dot": T.AMBER_ACCENT}[self.kind]
        size = size or T.sp(18)
        self.setFixedSize(size, size)

    def set_kind(self, kind: str, color: str = ""):
        self.kind = kind if kind in self.KINDS else "dot"
        if color:
            self.color = color
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        paint_status(p, float(self.width()), float(self.height()), self.kind, self.color)
        p.end()


_STATUS_DEFAULT = {"question": "PRIMARY", "done": "GREEN", "warn": "AMBER",
                   "dot": "AMBER_ACCENT"}


def paint_status(p, w: float, h: float, kind: str, color: str = ""):
    """StatusIcon 與分頁圖示共用的畫法 —— 同一個語意只能有一種長相。"""
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color or getattr(T, _STATUS_DEFAULT.get(kind, "AMBER_ACCENT")))
    if kind == "dot":
        r = min(w, h) * 0.22
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(w / 2, h / 2), r, r)
        return
    rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
    if kind == "done":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(rect)
        pen = QPen(QColor("#FFFFFF"), max(1.6, w * 0.11), Qt.SolidLine,
                   Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.drawPolyline(QPointF(w * 0.29, h * 0.52), QPointF(w * 0.44, h * 0.67),
                       QPointF(w * 0.72, h * 0.36))
    else:
        # question：空心圓＋問號（是標記，不是按鈕，所以不填色）；
        # warn：實心圓＋白色驚嘆號。文字只是一個字元，粗體、置中。
        if kind == "question":
            p.setPen(QPen(c, max(1.2, w * 0.08)))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            glyph = "?"
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawEllipse(rect)
            glyph = "!"
            c = QColor("#FFFFFF")
        f = QFont()
        f.setPixelSize(int(h * 0.62))
        f.setBold(True)
        p.setFont(f)
        p.setPen(c)
        p.drawText(rect, Qt.AlignCenter, glyph)


# --------------------------------------------------------------------------
# 分類圖示（2026-10-15 使用者：用小圖示把四項評分對到補齊清單、把解法路線分開）
#
# **顏色只表示狀態，類別用圖示**（Linear／GitHub／Lighthouse 同一個做法）：
# 畫面上已經有三組狀態色（重要性、分數高低、類型），再給四項評分各一個顏色，
# 琥珀色的點就分不出是 Medium 還是「量化程度」。這些圖示一律單色線條。
# QPainter 畫（不用字型字元、不用 SVG：鐵則見 CLAUDE.md 第六條）。
# 座標以 16×16 為準，畫的時候等比放大。
GLYPHS = ("cov", "spec", "quant", "tobe", "other", "edit", "ask",
          "sys", "ai", "tool", "build", "clarify")


def paint_glyph(p: QPainter, w: float, kind: str, color: str):
    from PyQt5.QtGui import QPainterPath
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(w / 16.0, w / 16.0)
    pen = QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    def path(*pts, close=False):
        pp = QPainterPath(QPointF(*pts[0]))
        for x, y in pts[1:]:
            pp.lineTo(x, y)
        if close:
            pp.closeSubpath()
        p.drawPath(pp)

    if kind == "cov":            # 網格：欄位一格一格填滿
        for x, y in ((2.5, 2.5), (9, 2.5), (2.5, 9)):
            p.drawRoundedRect(QRectF(x, y, 4.5, 4.5), 1, 1)
        p.setPen(QPen(QColor(color), 1.6, Qt.DotLine, Qt.RoundCap))
        p.drawRoundedRect(QRectF(9, 9, 4.5, 4.5), 1, 1)
    elif kind == "spec":         # 靶心：講得夠具體
        p.drawEllipse(QPointF(8, 8), 5.5, 5.5)
        p.drawEllipse(QPointF(8, 8), 2.0, 2.0)
    elif kind == "quant":        # 長條：數字
        path((2.5, 13.5), (13.5, 13.5))
        path((4.5, 13.5), (4.5, 10))
        path((8, 13.5), (8, 6.5))
        path((11.5, 13.5), (11.5, 3))
    elif kind == "tobe":         # 旗子：目標
        path((3.5, 14), (3.5, 2.5))
        path((3.5, 3), (12, 3), (10, 5.8), (12, 8.6), (3.5, 8.6))
    elif kind == "edit":         # 鉛筆：自己改
        path((10.5, 2.8), (13.2, 5.5), (6, 12.7), (2.7, 13.3), (3.3, 10), close=True)
    elif kind == "ask":          # 對話框：問人
        path((2.5, 3.5), (13.5, 3.5), (13.5, 10.5), (7.5, 10.5), (4.5, 13), (4.5, 10.5),
             (2.5, 10.5), close=True)
    elif kind == "sys":          # 伺服器：正式系統
        p.drawRoundedRect(QRectF(2.5, 2.5, 11, 4.5), 1, 1)
        p.drawRoundedRect(QRectF(2.5, 9, 11, 4.5), 1, 1)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(5, 4.75), 0.8, 0.8)
        p.drawEllipse(QPointF(5, 11.25), 0.8, 0.8)
    elif kind == "ai":           # 四角星：AI
        path((8, 2), (9.4, 6.6), (14, 8), (9.4, 9.4), (8, 14), (6.6, 9.4), (2, 8), (6.6, 6.6),
             close=True)
    elif kind == "tool":         # 扳手：既有工具
        pp = QPainterPath(QPointF(10.2, 2.6))
        pp.cubicTo(7.8, 1.9, 5.6, 4.4, 6.3, 6.7)
        pp.lineTo(2.6, 10.4)
        pp.cubicTo(1.7, 11.3, 3.0, 13.4, 4.6, 12.4)
        pp.lineTo(8.3, 8.7)
        pp.cubicTo(10.6, 9.4, 13.1, 7.2, 12.4, 4.8)
        pp.lineTo(10.6, 6.6)
        pp.lineTo(9.0, 7.0)
        pp.lineTo(9.4, 5.4)
        pp.closeSubpath()
        p.drawPath(pp)
    elif kind == "build":        # 程式碼括號：客製開發
        path((5.5, 4.5), (2, 8), (5.5, 11.5))
        path((10.5, 4.5), (14, 8), (10.5, 11.5))
        path((9, 3), (7, 13))
    elif kind == "clarify":      # 問號：回到需求釐清
        p.drawEllipse(QPointF(8, 8), 6, 6)
        pp = QPainterPath(QPointF(6.2, 6.3))
        pp.cubicTo(6.2, 4.4, 9.8, 4.4, 9.8, 6.3)
        pp.cubicTo(9.8, 7.4, 8.0, 7.6, 8.0, 9.2)
        p.drawPath(pp)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(8, 11.6), 0.9, 0.9)
    else:                        # other：三個點
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        for x in (4, 8, 12):
            p.drawEllipse(QPointF(x, 8), 1.0, 1.0)
    p.restore()


_GLYPH_PM = {}


def glyph_pixmap(kind: str, color: str, size: int):
    """畫成兩倍解析度的 QPixmap（高 DPI 上不糊）。給按鈕的 setIcon 用。"""
    key = (kind, color, size)
    if key not in _GLYPH_PM:
        from PyQt5.QtGui import QPixmap
        pm = QPixmap(size * 2, size * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        paint_glyph(p, float(size * 2), kind, color)
        p.end()
        pm.setDevicePixelRatio(2.0)
        _GLYPH_PM[key] = pm
    return _GLYPH_PM[key]


def glyph_icon(kind: str, color: str, size: int):
    from PyQt5.QtGui import QIcon
    return QIcon(glyph_pixmap(kind, color, size))


class Glyph(QWidget):
    """一個分類圖示（單色線條）。"""

    def __init__(self, kind: str, color: str = "", size: int = 0, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.color = color or T.TEXT_2
        size = size or T.sp(16)
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        paint_glyph(p, float(self.width()), self.kind, self.color)
        p.end()


class IconPill(QFrame):
    """圖示＋文字的標籤。`outline=True`：白底框線（類別，例如對應評分）；
    否則淡色底（狀態，例如類型）。跟 `Pill` 同高，一列裡排起來才整齊。"""

    def __init__(self, glyph: str, text: str, fg: str, bg: str = "", outline: bool = False,
                 parent=None, small: bool = False):
        super().__init__(parent)
        fs = T.FS_XS if small else T.FS_SM
        self.setObjectName("IconPill")
        border = "1px solid %s" % T.BORDER if outline else "none"
        self.setStyleSheet(
            "QFrame#IconPill { background:%s; border:%s; border-radius:%dpx; }"
            "QFrame#IconPill QLabel { background: transparent; border: none; color:%s;"
            " font-size:%dpx; }"
            % (T.SURFACE if outline else bg, border, T.R_PILL, fg, fs))
        f = QFont(self.font())
        f.setPixelSize(fs)
        fm = QFontMetrics(f)
        self.setFixedHeight(fm.height() + T.sp(5 if small else 7))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.sp(6 if small else 8), 0, T.sp(8 if small else 10), 0)
        lay.setSpacing(T.sp(3 if small else 4))
        self.icon = Glyph(glyph, fg, T.sp(11 if small else 13))
        lay.addWidget(self.icon, 0, Qt.AlignVCenter)
        self.lb = QLabel(text)
        self.lb.setFont(f)
        lay.addWidget(self.lb, 0, Qt.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def text(self) -> str:
        return self.lb.text()


def _paint_info(p: QPainter, w: float, color: str):
    """ⓘ 的畫法。InfoDot 與行內 ⓘ 共用 —— 同一個語意只能有一種長相。"""
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    p.setPen(QPen(c, max(1.2, w * 0.08)))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(1.0, 1.0, w - 2.0, w - 2.0))
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(w / 2.0, w * 0.31), w * 0.07, w * 0.07)
    p.drawRoundedRect(QRectF(w * 0.44, w * 0.43, w * 0.12, w * 0.32), w * 0.05, w * 0.05)


_INFO_URI = {}


def _info_uri(color: str, size: int) -> str:
    """ⓘ 畫成 PNG 的 data URI，給 rich text 的 `<img>` 用。畫兩倍大再縮回來，
    高 DPI 螢幕上才不會糊。QTextDocument 吃 data URI（§7.1 匯出那條已驗過）。"""
    key = (color, size)
    if key not in _INFO_URI:
        from PyQt5.QtCore import QBuffer, QByteArray, QIODevice
        from PyQt5.QtGui import QPixmap
        pm = QPixmap(size * 2, size * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        _paint_info(p, float(size * 2), color)
        p.end()
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        _INFO_URI[key] = "data:image/png;base64," + bytes(ba.toBase64()).decode("ascii")
    return _INFO_URI[key]


def show_info_popup(anchor: QWidget, text: str, pos=None):
    """點 ⓘ 開的小視窗。**自己畫的 `Qt.Popup`，不是 QToolTip**：使用者那台的
    tooltip 本身就不可靠（2026-09-04 回報兩次，遠端桌面）—— 用
    `QToolTip.showText()` 的話，hover 不出現的環境裡點了一樣不會出現。
    點外面就自己關。每個 anchor 共用一個視窗。"""
    if not text:
        return None
    pop = getattr(anchor, "_info_popup", None)
    if pop is None:
        # **掛在視窗底下，不掛在 anchor 底下**：anchor 常是一個寫了不帶選擇器
        # 樣式（粗體、20px）的標題，子元件會繼承它 —— 小視窗的字就跟著變粗、
        # 變大，跟 hover 的提示框長得不一樣（2026-10-15 回報）。
        pop = QFrame(anchor.window(), Qt.Popup)
        pop.setObjectName("InfoPop")
        pop.setStyleSheet(
            "QFrame#InfoPop { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#InfoPop QLabel { background: transparent; border: none; color:%s;"
            " font-size:%dpx; font-weight:400; }" % (T.SURFACE, T.BORDER, T.R_INPUT, T.TEXT, T.FS_SM))
        pl = QVBoxLayout(pop)
        pl.setContentsMargins(T.S3, T.S2 + 2, T.S3, T.S2 + 2)
        lb = QLabel()
        lb.setWordWrap(True)
        # 字型也寫進 QFont：寬度是拿 fontMetrics 算的，QSS 要等 polish 才生效。
        f = lb.font()
        f.setPixelSize(T.FS_SM)
        f.setBold(False)
        lb.setFont(f)
        pl.addWidget(lb)
        pop._lb = lb
        anchor._info_popup = pop
    # 寬度自己算：可換行 QLabel 的寬度是 Qt 估的，短短一句也會被折成兩行
    # （「…現在的處／境是什麼？」）。最長的一行有多寬就給多寬，上限 380。
    lb = pop._lb
    fm = lb.fontMetrics()
    longest = max((fm.horizontalAdvance(x) for x in str(text).splitlines() or [""]), default=0)
    lb.setFixedWidth(min(longest + 4, T.sp(380)))
    lb.setText(text)
    lb.setFixedHeight(lb.heightForWidth(lb.width()))
    pop.adjustSize()
    if pos is None:
        pos = anchor.mapToGlobal(anchor.rect().bottomLeft())
    # 不要超出螢幕右緣與下緣（靠右的 ⓘ 會把視窗推出去）。
    from PyQt5.QtWidgets import QApplication
    scr = QApplication.screenAt(pos) or QApplication.primaryScreen()
    if scr is not None:
        g = scr.availableGeometry()
        x = min(pos.x(), g.right() - pop.width() - T.S2)
        y = pos.y() if pos.y() + pop.height() < g.bottom() else pos.y() - pop.height() - T.S5
        pos = pos.__class__(max(g.left(), x), y)
    pop.move(pos)
    pop.show()
    return pop


def info_popup_visible(anchor: QWidget) -> bool:
    pop = getattr(anchor, "_info_popup", None)
    return pop is not None and pop.isVisible()


class InfoDot(QWidget):
    """獨立的 ⓘ。**只給不是文字的東西用**（勾選框、整列控制項）。
    標題旁邊的說明一律走 `InlineInfo`：ⓘ 要黏在最後一個字後面。

    說明文字收成 ⓘ 的理由（2026-10-14 使用者：「使用者除了讀 URD 還要讀工具
    的手冊，有點累」）：只收「怎麼用這個工具」的說明。**警語、結論、狀態不收
    進來**（「AI 推測」、「訪談中沒有談到」）—— 那些是內容本身。
    滑鼠移上去看得到（tooltip），**點一下一定看得到**（`show_info_popup`）。
    """

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._text = ""
        self._hover = False
        s = T.sp(16)
        self.setFixedSize(s, s)
        self.setCursor(Qt.PointingHandCursor)
        self.setText(text)

    def text(self) -> str:
        return self._text

    def setText(self, text: str):
        self._text = str(text or "")
        self.setToolTip(self._text)
        self.setVisible(bool(self._text))

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._text:
            self.show_popup()
        super().mouseReleaseEvent(e)

    def show_popup(self):
        return show_info_popup(self, self._text)

    def popup_visible(self) -> bool:
        return info_popup_visible(self)

    def paintEvent(self, _e):
        p = QPainter(self)
        _paint_info(p, float(self.width()), T.PRIMARY if self._hover else T.TEXT_3)
        p.end()


class InlineInfo(QObject):
    """把 ⓘ 畫進一個 QLabel **最後一個字的後面**（2026-10-15 使用者回報）。

    舊版是「標題 QLabel ＋ 旁邊一顆 InfoDot」兩個元件並排。標題一換行就壞了：
    QLabel 的盒子比最後一行寬，ⓘ 擺在盒子外面，看起來浮在半空中
    （Intake 的「效益指標 Benefit (KPI)」、URD 的「Purpose / Business Objective」）。
    更糟的是，可換行的 QLabel 在 Qt 裡的 sizeHint 是一個「看起來順眼」的估計寬，
    放在有 stretch 的列裡，明明放得下也會提早換行。

    業界的做法（Linear、Notion、Material 的 inline info）是讓圖示**是文字的一部分**：
    rich text 的 `<img>` 跟著最後一個字走，前面一個 `&nbsp;` 讓它不會自己落單到
    下一行。點擊走 `linkActivated`，所以不需要知道圖示畫在哪裡。

    **對外，那個 QLabel 仍然是一個純文字標籤**：`lb.text()` 回傳標題、
    `lb.setText()` 改標題（ⓘ 跟著保留）。不這樣做的話 `text()` 拿到的是 HTML，
    而程式與驗收工具裡到處都在拿標籤文字比對章節名稱 —— 那類比對失敗不拋錯，
    只會讓一條檢查安靜地找不到東西；而之後有人 `setText()` 一個新標題，
    ⓘ 就無聲無息地消失。兩個都在 Python 層蓋掉（Qt 內部用的是 C++ 的版本，
    不受影響）。
    """

    def __init__(self, lb: QLabel, text: str = "", title: str = None):
        super().__init__(lb)
        self.lb = lb
        self._title = lb.text() if title is None else str(title)
        self._text = ""
        self._hover = False
        lb.setTextFormat(Qt.RichText)
        lb.setWordWrap(True)
        lb.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        lb.setOpenExternalLinks(False)
        lb.linkActivated.connect(self._on_link)
        lb.linkHovered.connect(self._on_hover)
        lb._inline_info = self
        lb.text = self.title
        lb.setText = self.set_title
        self.setText(text)

    # -- 給呼叫端 --------------------------------------------------------
    def title(self) -> str:
        return self._title

    def set_title(self, t: str):
        self._title = str(t or "")
        self._render()

    def text(self) -> str:
        return self._text

    def setText(self, text: str):
        self._text = str(text or "")
        self._render()

    def isHidden(self) -> bool:
        """沒有說明就沒有 ⓘ（一個點了沒反應的 ⓘ 比沒有更糟）。"""
        return not self._text

    def show_popup(self, pos=None):
        if pos is None:
            pos = self._icon_pos()
        return show_info_popup(self.lb, self._text, pos)

    def popup_visible(self) -> bool:
        return info_popup_visible(self.lb)

    # -- 內部 ------------------------------------------------------------
    def _icon_pos(self):
        """ⓘ 大概在哪裡：最後一行的尾端。只用來擺小視窗，不必精確。"""
        from PyQt5.QtGui import QCursor
        if self.lb.underMouse():
            return QCursor.pos() + QPoint(0, T.S4)
        return self.lb.mapToGlobal(self.lb.rect().bottomLeft())

    def _render(self):
        t = html.escape(self._title)
        if self._text:
            sz = T.sp(16)
            col = T.PRIMARY if self._hover else T.TEXT_3
            t += ('&nbsp;<a href="urd-info" style="text-decoration:none;">'
                  '<img src="%s" width="%d" height="%d" style="vertical-align:middle;"></a>'
                  % (_info_uri(col, sz), sz, sz))
            self.lb.setToolTip("")
        QLabel.setText(self.lb, t)

    def _on_link(self, _href):
        if self._text:
            self.show_popup()

    def _on_hover(self, href):
        from PyQt5.QtGui import QCursor
        from PyQt5.QtWidgets import QToolTip
        on = bool(href)
        if on != self._hover:
            self._hover = on
            self._render()
        if on and self._text:
            # **不傳 widget**：傳了的話 Qt 會把標題自己的樣式（20px 粗體、深色字）
            # 套到提示框上，ⓘ 的說明就跟別處長得不一樣（2026-10-15 回報）。
            QToolTip.showText(QCursor.pos(), self._text)
        else:
            QToolTip.hideText()


def info_of(lb: QLabel):
    """一個 QLabel 身上的行內 ⓘ（沒有就是 None）。"""
    return getattr(lb, "_inline_info", None)


def with_info(widget: QWidget, text: str) -> QHBoxLayout:
    """標題＋說明 ⓘ。回傳一列 layout，`row.info` 是那顆 ⓘ。

    標題是 QLabel 時走 `InlineInfo`：ⓘ 黏在最後一個字後面，標題吃滿這一列、
    放不下才換行（不再被 Qt 的 sizeHint 估計值提早折行）。其他元件（勾選框）
    才退回並排一顆 `InfoDot`。
    """
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(T.S1 + 2)
    if isinstance(widget, QLabel):
        row.info = InlineInfo(widget, text)
        row.addWidget(widget, 1)
        return row
    row.addWidget(widget)
    dot = InfoDot(text)
    row.addWidget(dot, 0, Qt.AlignVCenter)
    row.addStretch(1)
    row.info = dot
    return row


# --------------------------------------------------------------------------
# 左側導覽列 —— **URD、AI Analysis 共用同一個形狀**（2026-10-15 使用者要求）
#
#     章節
#     1  ◯  Background & Objective        ← 序號（淡）＋ 進度圈 ＋ 標題
#     2  ◯  Overview
#
# 序號是淡灰小字、目前那一列主色淺底＋主色粗體。進度圈是 `ProgressDot`：
# 空＝還沒開始、琥珀＝做了一部分、綠＝完成。每一頁的「完成」各自定義，
# 但長相只有一種。
# --------------------------------------------------------------------------
class RailRow(ClickableFrame):
    def __init__(self, idx: int, title: str, sub: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("OutlineRow")
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S3, T.S2 + 2, T.S3, T.S2 + 2)
        lay.setSpacing(T.S3)
        self.num = QLabel(str(idx + 1))
        self.num.setFixedWidth(T.sp(12))
        self.num.setStyleSheet(T.with_tip("color:%s; font-size:%dpx; background:transparent;"
                               % (T.TEXT_3, T.FS_XS)))
        self.dot = ProgressDot(T.sp(14))
        col = QVBoxLayout(); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(0)
        self.text = QLabel(title)
        self.text.setWordWrap(True)
        col.addWidget(self.text)
        # 第二行（英文名）：只有中英並列的頁面才有。淡、小一階。
        self.sub = QLabel(sub)
        self.sub.setWordWrap(True)
        self.sub.setStyleSheet(T.with_tip("font-size:%dpx; color:%s; background:transparent;"
                               % (T.FS_XS, T.TEXT_3)))
        self.sub.setVisible(bool(sub))
        col.addWidget(self.sub)
        # 序號與圓圈對齊第一行文字的中線，不是整列的中線。
        lay.addWidget(self.num, 0, Qt.AlignTop)
        lay.addWidget(self.dot, 0, Qt.AlignTop)
        lay.addLayout(col, 1)
        self.active = False
        self.set_active(False)

    def isChecked(self) -> bool:
        return self.active

    def set_active(self, on: bool):
        self.active = bool(on)
        self.setStyleSheet(
            "QFrame#OutlineRow { background:%s; border:none; border-radius:%dpx; }"
            "QFrame#OutlineRow QLabel { background: transparent; border: none; }"
            % (T.PRIMARY_SOFT if on else "transparent", T.R_INPUT))
        self.text.setStyleSheet(
            T.with_tip("font-size:%dpx; color:%s; font-weight:%d; background:transparent;"
            % (T.FS_MD, T.PRIMARY if on else T.TEXT, 600 if on else 400)))


class NavRail(QWidget):
    """左側導覽列的外殼：`Rail` 底色、固定寬、上方一個 Overline 標題。"""

    def __init__(self, heading: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Rail")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(T.sp(250))
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(T.S3, T.S4, T.S3, T.S4)
        self.lay.setSpacing(T.S1)
        head = label(heading, "Overline")
        head.setContentsMargins(T.S3, 0, 0, T.S2)
        self.lay.addWidget(head)

    def add_row(self, row: RailRow):
        self.lay.addWidget(row)

    def finish(self):
        self.lay.addStretch(1)


def chevron_qicon(direction: str, color: str = "", size: int = 14):
    """收合鈕的箭頭（▸ 收起、▾ 展開）。**畫的，不是字型字元**（CLAUDE.md 第六條）。"""
    from PyQt5.QtGui import QIcon, QPixmap
    s2 = size * 2
    pm = QPixmap(s2, s2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color or T.TEXT_2), max(2.0, s2 * 0.12), Qt.SolidLine,
               Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    if direction == "down":
        pts = (QPointF(s2 * 0.28, s2 * 0.38), QPointF(s2 * 0.5, s2 * 0.62),
               QPointF(s2 * 0.72, s2 * 0.38))
    else:
        pts = (QPointF(s2 * 0.38, s2 * 0.28), QPointF(s2 * 0.62, s2 * 0.5),
               QPointF(s2 * 0.38, s2 * 0.72))
    p.drawPolyline(*pts)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


def number_qicon(n: int, fg: str, bg: str, size: int = 18):
    """圓形數字圖示（流程導覽的 ① ② ③ ④）。**畫的，不是字型字元** ——
    圈圈數字在不同機器的字型裡長得不一樣，有的甚至沒有（CLAUDE.md 第六條）。"""
    from PyQt5.QtGui import QIcon, QPixmap
    s2 = size * 2
    pm = QPixmap(s2, s2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(bg))
    p.drawEllipse(QRectF(1.0, 1.0, s2 - 2.0, s2 - 2.0))
    f = QFont()
    f.setPixelSize(int(s2 * 0.58))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(fg))
    p.drawText(QRectF(0, 0, s2, s2), Qt.AlignCenter, str(n))
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


class Expandable(QWidget):
    """長文字預設只顯示前幾行，按「展開」看全文（2026-10-14：AI Analysis
    從「報告」改成「工作台」—— 原因、影響、評語都先給摘要）。

    摘要用 `ClampedLabel`（量得出真的放不放得下），全文用呼叫端給的
    `full_factory`（AI Analysis 用它自己的 `_read`：真行距＋行寬上限）。
    **「展開」只在真的被截斷時出現**：全文本來就放得下，那顆鈕按了什麼都
    不會變，只是多一個雜訊。按鈕文字寫按下去會發生什麼（§6.5a）。
    """

    def __init__(self, text: str, lines: int = 2, full_factory=None,
                 max_width: int = 0, color: str = "", size: int = 0, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(T.S1)
        self.short = ClampedLabel(text, lines)
        self.short.shrink = True
        self.short.setStyleSheet("color:%s; font-size:%dpx;"
                                 % (color or T.TEXT, size or T.FS_MD))
        if max_width:
            self.short.setMaximumWidth(max_width)
        lay.addWidget(self.short)
        self.full = full_factory(text) if full_factory else body_text(text)
        self.full.setVisible(False)
        lay.addWidget(self.full)
        self.btn = link_button(tr("展開"))
        self.btn.setVisible(False)
        self.btn.clicked.connect(self.toggle)
        lay.addWidget(self.btn, 0, Qt.AlignLeft)
        self.short.clamp_changed.connect(self._on_clamp)
        # ClampedLabel 在自己的建構子裡就截斷過一次了 —— 那一次的訊號發在接線
        # 之前，不補讀的話「展開」永遠不會出現（驗收實測）。
        self._on_clamp(self.short.clamped)

    def _on_clamp(self, clamped: bool):
        if self.full.isHidden():
            self.btn.setVisible(clamped)

    def is_expanded(self) -> bool:
        return not self.full.isHidden()

    def toggle(self):
        open_ = self.full.isHidden()
        self.full.setVisible(open_)
        self.short.setVisible(not open_)
        self.btn.setText(tr("收起") if open_ else tr("展開"))
        self.btn.setVisible(open_ or self.short.clamped)

    def text(self) -> str:
        return self.short.fullText()


def status_qicon(kind: str, color: str = "", size: int = 16):
    """分頁標籤用的 QIcon。畫 2 倍大再標 devicePixelRatio，高 DPI 不糊。"""
    from PyQt5.QtGui import QIcon, QPixmap
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint_status(p, float(size * 2), float(size * 2), kind, color)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


class _FocusRing(QObject):
    """用**鍵盤**把焦點移到按鈕上時，設 `kbFocus=true` 讓 QSS 畫焦點框。

    兩個設計決定，都是踩過才定的：

    1. **不改按鈕的 focusPolicy。** 改成「點了不拿焦點」看起來比較乾淨，
       但正在編輯的輸入框按按鈕時就不會失焦 —— 優先級下拉靠失焦提交（§8），
       那會變成「打了字、按存檔、存到舊值」。這裡只加視覺，不動行為。
    2. **不用 application 層級的 event filter。** 第一版那樣做，uitest_editing
       三次跑兩次 access violation：Python 的 filter 會被叫去處理每一個
       事件，包括正在被銷毀的 widget 的事件。改聽 `focusChanged` 訊號，
       只有焦點真的換人時才進 Python。

    「是不是鍵盤」用**焦點換人的那一刻滑鼠有沒有按著**判斷：點擊會在
    按下時換焦點，Tab／Shift+Tab 不會。只標 Python 建的按鈕
    （`sip.ispycreated`）：Qt 自己建的（QMessageBox 的按鈕）被刪掉時
    Python 不會知道，延後的那一輪再去碰它就是 access violation。
    """

    def __init__(self, app):
        super().__init__(app)
        self._ringed = None
        app.focusChanged.connect(self._changed)

    @staticmethod
    def _mouse_down() -> bool:
        from PyQt5.QtWidgets import QApplication
        return QApplication.mouseButtons() != Qt.NoButton

    def _changed(self, _old, new):
        prev, self._ringed = self._ringed, None
        if prev is not None:
            _set_ring(prev, False)
        if isinstance(new, QPushButton) and _py_created(new) and not self._mouse_down():
            self._ringed = new
            _set_ring(new, True)


def _py_created(w) -> bool:
    try:
        from PyQt5 import sip
    except ImportError:                                       # pragma: no cover
        return False
    return sip.ispycreated(w)


def _set_ring(widget, on: bool):
    """設屬性、延到下一輪再重新套樣式（鐵則 14：不在別人的事件途中改外觀）。"""
    try:
        widget.setProperty("kbFocus", bool(on))
    except RuntimeError:                  # 已經被砍掉了，沒有東西要畫
        return
    from PyQt5.QtCore import QTimer
    QTimer.singleShot(0, lambda w=widget: _repolish(w))


def _repolish(widget):
    # 延後的這一輪裡，按鈕可能已經被砍掉了（整頁重建）。Python 建的物件被刪掉
    # 時 PyQt 知道，再碰它會丟 RuntimeError —— 那就代表沒有東西要畫了。
    try:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
    except RuntimeError:
        pass


def install_focus_ring(app):
    """在 QApplication 上裝一次（main.py）。重複呼叫不會裝第二個。"""
    if getattr(app, "_urd_focus_ring", None) is None:
        app._urd_focus_ring = _FocusRing(app)
    return app._urd_focus_ring


class Toast(QFrame):
    """右下角的短暫提示。**存檔、複製、翻譯完成、匯出都走這一個**
    （2026-10-14 SaaS 對照審查 P2）。

    以前每個地方各自處理：存檔只寫進 Processing 頁的 log（使用者在工作台
    根本看不到）、複製是把按鈕文字改成「已複製」、匯出是左欄底下一行字。
    同一種「剛剛那個動作成功了」用了三種講法，而第一種等於沒講。

    不搶焦點、不擋滑鼠（`WA_TransparentForMouseEvents`）、幾秒後自己消失；
    同一個視窗只有一個，連續觸發時換字並重新計時，不會疊成一串。
    """

    DURATION_MS = 2600

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            "QFrame#Toast { background:%s; border:none; border-radius:%dpx; }"
            "QFrame#Toast QLabel { background: transparent; border: none; color:#FFFFFF;"
            " font-size:%dpx; }" % (T.TEXT, T.R_INPUT, T.FS_SM))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S3, T.S2, T.S4, T.S2)
        lay.setSpacing(T.S2)
        self.icon = StatusIcon("done", size=T.sp(16))
        lay.addWidget(self.icon)
        self.lb = QLabel("")
        self.lb.setMaximumWidth(T.sp(420))
        self.lb.setWordWrap(True)
        lay.addWidget(self.lb)
        from PyQt5.QtCore import QTimer
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, kind: str = "done"):
        self.icon.set_kind("done" if kind == "done" else "warn",
                           T.GREEN if kind == "done" else T.RED)
        self.lb.setText(text)
        self.adjustSize()
        p = self.parentWidget()
        if p is not None:
            m = T.S5
            self.move(max(m, p.width() - self.width() - m),
                      max(m, p.height() - self.height() - m))
        self.show()
        self.raise_()
        self._timer.start(self.DURATION_MS)

    def text(self) -> str:
        return self.lb.text()


def toast(widget, text: str, kind: str = "done"):
    """在 `widget` 所在的視窗右下角跳一則提示。找不到視窗就安靜地不做事 ——
    提示失敗不該讓原本成功的動作看起來失敗。"""
    try:
        win = widget.window() if widget is not None else None
    except RuntimeError:
        return None
    if win is None:
        return None
    t = getattr(win, "_urd_toast", None)
    if t is None:
        t = Toast(win)
        win._urd_toast = t
    t.show_message(text, kind)
    return t


def link_button(text: str, tip: str = "") -> QPushButton:
    """第三層按鈕（純文字，主色）。「跳至該欄位」「複製問題」這類就地的小動作。

    **以前這類動作常是一個藍字 QLabel**（例如建議卡片的「跳至該欄位」），
    看起來能按、其實要點整張卡片才有反應 —— 而 uitest_editing 的「每顆按鈕都
    要有接收者」那條通則也看不到它，因為它根本不是按鈕。
    """
    b = QPushButton(text)
    b.setObjectName("Link")
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


class Chip(QLabel):
    """中性的資訊標籤（URD-ID、部門、日期）。跟 `Pill` 的差別：Pill 帶語意色、
    講的是「狀態」；Chip 一律灰、講的是「身分資訊」，不搶視線。"""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setStyleSheet(
            T.with_tip("background:%s; color:%s; border:1px solid %s; border-radius:%dpx;"
            "padding:1px 8px; font-size:%dpx;"
            % (T.GREY_SOFT, T.TEXT_2, T.BORDER, T.R_INPUT, T.FS_XS)))
        # **高度要釘死。** 放進 TopBar 的水平 layout 之後，QLabel 預設會被拉成
        # 跟整條標題列一樣高（52px 的灰色長方塊，不是 chip）。
        f = QFont(self.font())
        f.setPixelSize(T.FS_XS)
        self.setFont(f)
        self.setFixedHeight(QFontMetrics(f).height() + T.sp(8))
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


class CountBadge(QFrame):
    """分頁列右側的統計徽章：數字＋名稱，淡色底。

    數字是重點、名稱是說明，所以數字粗、名稱細；兩者同色，一眼看得出
    「這一顆在講 Inferred」。`muted=True` 時（數量是 0）退成灰色 ——
    0 個 Missing 不該跟 9 個 Missing 一樣顯眼。
    """

    def __init__(self, name: str, fg: str, bg: str, parent=None):
        super().__init__(parent)
        self.setObjectName("CountBadge")
        self._name, self._fg, self._bg = name, fg, bg
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.sp(8), T.sp(2), T.sp(10), T.sp(2))
        lay.setSpacing(T.sp(5))
        self.num = QLabel("0")
        self.lb = QLabel(name)
        lay.addWidget(self.num)
        lay.addWidget(self.lb)
        self.set_muted(False)

    def set_text(self, num: str):
        self.num.setText(num)

    def set_muted(self, muted: bool):
        fg, bg = (T.TEXT_3, T.GREY_SOFT) if muted else (self._fg, self._bg)
        self.setStyleSheet(
            "QFrame#CountBadge { background:%s; border:none; border-radius:%dpx; }"
            "QFrame#CountBadge QLabel { background: transparent; border: none; }"
            % (bg, T.R_PILL))
        self.num.setStyleSheet("color:%s; font-size:%dpx; font-weight:700;" % (fg, T.FS_SM))
        self.lb.setStyleSheet("color:%s; font-size:%dpx;" % (fg, T.FS_SM))


class EmptyState(QFrame):
    """空狀態：符號＋一句標題＋一句說明（＋可選的動作）。

    以前散落各處的「尚無建議。」是一行灰字，讀起來像還沒載入。空狀態要回答
    兩件事：**這裡為什麼是空的**、**空的代表好事還是壞事**。所以符號分兩種：
    `done`（沒有缺口 —— 好事）與 `question`（還沒有東西 —— 中性）。
    """

    def __init__(self, title: str, desc: str = "", kind: str = "question", parent=None,
                 info: str = ""):
        """`info`：寫給操作者的指引，收成標題後面的 ⓘ（不是一行灰字）。"""
        super().__init__(parent)
        self.setObjectName("EmptyState")
        self.setStyleSheet(
            "QFrame#EmptyState { background:%s; border:1px dashed %s; border-radius:%dpx; }"
            "QFrame#EmptyState QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S3, T.S4, T.S3)
        lay.setSpacing(T.S3)
        lay.addWidget(StatusIcon(kind, size=T.sp(20)), 0, Qt.AlignTop)
        col = QVBoxLayout(); col.setSpacing(2)
        self.title = QLabel(title)
        self.title.setWordWrap(True)
        self.title.setStyleSheet("color:%s; font-size:%dpx; font-weight:600;" % (T.TEXT, T.FS_MD))
        if info:
            InlineInfo(self.title, info)
        col.addWidget(self.title)
        self.desc = QLabel(desc)
        self.desc.setWordWrap(True)
        self.desc.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_SM))
        self.desc.setVisible(bool(desc))
        col.addWidget(self.desc)
        lay.addLayout(col, 1)
