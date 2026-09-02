"""可編輯的優先級控制項。

實務上使用者會標「必要」而不是 MoSCoW 的制式選項，但排序、篩選、統計與
下游 AI 產 PRD 都需要固定的機器值。所以顯示的是詞彙（自由），存的是
``(label, rank)`` 兩個欄位 —— rank 由 ``core.priority`` 在本地推導，不問 AI。

互動遵守 §6.2 的規則：**唯讀時完全沒有輸入框外觀**，就是一顆 Pill。
點一下才換成下拉。整張 Requirement List 若一開始就鋪滿 QComboBox，
畫面會變成表單而不是文件，而這個工具的定位是「可審核的文件」。

下拉是 editable 的：詞彙表以外的值（「法規要求」）照樣收下，
只是 rank 落到 custom_rank 排在最後，並在旁邊標「自訂」讓使用者知道
它不會參與標準分組。
"""

import sip
from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QHBoxLayout, QListView, QSizePolicy,
                             QWidget)

from core import priority as pri

from .. import theme as T
from .common import Pill


class PriorityEditor(QWidget):
    """唯讀 Pill / 點擊後變下拉。``changed`` 帶出正規化後的 (label, rank)。"""

    changed = pyqtSignal(str, int)

    def __init__(self, value: str = "", parent=None, editable: bool = True):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._editable = editable
        self._label, self._rank = pri.normalize(value)

        lay = QHBoxLayout(self)
        # 右邊留 S1 就好：這一格很窄，右邊每多 4px，下拉就少 4px。
        lay.setContentsMargins(T.S2, 0, T.S1, 0)
        lay.setSpacing(T.S1)

        self._pill = Pill.priority(self._label, self._rank)
        self._custom = Pill.plain("自訂")
        self._combo: QComboBox = self._build_combo()

        lay.addWidget(self._pill, 0, Qt.AlignVCenter)
        lay.addWidget(self._custom, 0, Qt.AlignVCenter)
        # 下拉吃掉剩下的寬度（stretch 10 對 1），pill 模式下則由 stretch 撐開。
        lay.addWidget(self._combo, 10, Qt.AlignVCenter)
        lay.addStretch(1)

        if editable:
            self.setCursor(Qt.PointingHandCursor)
            self._pill.setToolTip("點一下修改優先級")
        self._show_read_only()

    # -- 對外 ------------------------------------------------------------
    def value(self) -> str:
        return self._label

    def rank(self) -> int:
        return self._rank

    def set_value(self, value: str):
        self._label, self._rank = pri.normalize(value)
        self._refresh_pill()
        self._show_read_only()

    # -- 內部 ------------------------------------------------------------
    def _build_combo(self) -> QComboBox:
        cb = QComboBox(self)
        cb.setEditable(True)
        # 每次建立時重讀詞彙表：那是使用者可以隨時編輯的設定檔，
        # 快取會讓「改了 JSON 卻沒生效」變成難查的問題。
        cb.addItems(pri.choices())
        # **不要寫死一個比容器還大的最小寬度。** 實測這一格只有 107px，
        # 舊的 `setMinimumWidth(120)` 讓下拉右邊那 21px（正好是箭頭）被裁掉，
        # 使用者按不到箭頭 —— 症狀就是「跑版而且打不開清單」。
        # 最小值只要放得下最長的詞彙加箭頭即可，其餘跟著可用寬度伸縮。
        cb.setMinimumWidth(T.sp(76))
        cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        # **自己給一個 QListView 當彈出清單。** 預設的彈出清單在 Windows 上
        # 是一個吃系統調色盤的 top-level 視窗，QSS 蓋不完整 —— 深色 Windows
        # 下就是一片黑（2026-09-02 使用者回報）。全域調色盤已經釘成淺色，
        # 這裡再把顏色與列高明確寫死一次：這一格只有 107px 寬，
        # 清單是使用者唯一看得到選項的地方，不能讓它有任何機會壞掉。
        view = QListView(cb)
        view.setStyleSheet(
            "QListView { background:%s; color:%s; border:1px solid %s;"
            " border-radius:%dpx; padding:%dpx; outline:none; }"
            "QListView::item { min-height:%dpx; padding:%dpx %dpx; color:%s; }"
            "QListView::item:selected, QListView::item:hover {"
            " background:%s; color:%s; }"
            % (T.SURFACE, T.TEXT, T.BORDER, T.R_INPUT, T.S1,
               T.sp(26), T.S1, T.S2, T.TEXT, T.PRIMARY_SOFT, T.TEXT))
        cb.setView(view)
        cb.setCurrentText(self._label)
        cb.installEventFilter(self)
        cb.lineEdit().installEventFilter(self)
        cb.hide()
        # activated 只在使用者真的選了東西時才發，setCurrentText 不會觸發。
        #
        # **不可以在這裡直接 commit。** `_commit()` 會 `hide()` 這顆
        # QComboBox，而 activated 是在 `hidePopup()` 進行到一半時發出的 ——
        # 等於在 widget 自己的事件處理途中把它藏掉，Qt 隨後還要收尾那個
        # 彈出視窗。跟流程圖編輯器的 `NodeItem` 當機是同一類問題
        # （§7.1 的 `FlowScene.defer`），差別只在這裡不一定每次都炸。
        # 延到事件迴圈的下一輪，彈出視窗已經完整關掉，就沒有這個風險。
        cb.activated.connect(lambda _i: self._defer(self._commit))
        cb.lineEdit().returnPressed.connect(lambda: self._defer(self._commit))
        cb.lineEdit().editingFinished.connect(
            lambda: self._defer(self._commit_if_editing))
        return cb

    def _defer(self, fn):
        """把收尾動作延到事件迴圈下一輪。

        `try/except RuntimeError` 是因為這顆編輯器住在表格的儲存格裡，
        重繪需求清單時會被 `setCellWidget` 換掉 —— 那時候底層 C++ 物件
        已經不存在，延後的 lambda 若直接呼叫就會拋
        `wrapped C/C++ object of type PriorityEditor has been deleted`。
        """
        def run():
            try:
                if not sip.isdeleted(self):
                    fn()
            except RuntimeError:
                pass
        QTimer.singleShot(0, run)

    def _refresh_pill(self):
        fg, bg = T.priority_colors(self._rank)
        self._pill.setText(self._label)
        self._pill.set_colors(fg, bg)
        self._custom.setVisible(pri.scheme().is_custom(self._label))

    def _show_read_only(self):
        self._combo.hide()
        self._pill.show()
        self._refresh_pill()

    def _show_editor(self, popup: bool = True):
        """進入編輯。**預設直接把清單打開。**

        這一格實測只有 107px 寬。要使用者先點一下進編輯、再瞄準一顆 22px
        的下拉箭頭，在觸控板上根本點不準 —— 而且箭頭以前還被裁掉。
        一次點擊就看到選項，才是這個尺寸該有的互動。
        """
        if not self._editable:
            return
        self._pill.hide()
        self._custom.hide()
        self._combo.setCurrentText(self._label)
        self._combo.show()
        self._combo.setFocus()
        self._combo.lineEdit().selectAll()
        if popup:
            self._combo.showPopup()

    def _commit_if_editing(self):
        # **清單彈出時不可以 commit。** 清單是另一個視窗，彈出會讓 lineEdit
        # 失焦而觸發 editingFinished —— 舊的寫法會在那一刻把編輯器收掉，
        # 使用者看到的是「清單閃一下就不見」。
        if self._combo.isVisible() and not self._combo.view().isVisible():
            self._commit()

    def eventFilter(self, obj, ev):
        """Esc 取消編輯，退回唯讀的 pill。

        清單開著的時候第一下 Esc 由 QComboBox 自己吃掉（關清單），
        第二下才輪到這裡 —— 這是 Qt 既有的行為，順著它就好。
        """
        if (ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape
                and self._combo.isVisible() and not self._combo.view().isVisible()):
            self._show_read_only()
            return True
        return super().eventFilter(obj, ev)

    def _commit(self):
        raw = self._combo.currentText().strip()
        label, rank = pri.normalize(raw)
        moved = (label, rank) != (self._label, self._rank)
        self._label, self._rank = label, rank
        self._show_read_only()
        if moved:
            self.changed.emit(label, rank)

    def mouseReleaseEvent(self, e):
        if self._editable and self._pill.isVisible():
            self._show_editor()
        super().mouseReleaseEvent(e)
