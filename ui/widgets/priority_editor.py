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

# PyQt5 >= 5.11 把 sip 搬進 `PyQt5.sip`，而 `requirements.txt` 釘的是
# `PyQt5>=5.15.0` —— 所以這一行在任何支援的環境裡都會成功。
#
# 這裡**曾經**還有一層 `import sip` 的退路（PyQt5 < 5.11 的寫法）。
# 它於 2026-09-21 拿掉，因為它同時是兩種問題：對執行期是永遠走不到的
# 死分支，對靜態檢查是一個解不開的 import（`sip` 不是頂層套件，它住在
# `PyQt5/` 裡面）—— Pylance 會在那一行掛一條 `reportMissingImports`。
# 一條永遠不會消失的假警報會訓練人忽略警告，而那才是真正的代價。
try:
    from PyQt5 import sip as _sip
except ImportError:                                       # pragma: no cover
    _sip = None


def _is_deleted(obj) -> bool:
    """底層 C++ 物件是不是已經被砍掉了。

    包成函式而不是把 `sip` 換成一個假物件：後者要把一個非 module 指派給
    `import` 綁定的名字，靜態檢查會換一條警告來抱怨，等於把問題搬了個家。

    sip 真的載不進來時一律回 `False`（假設還活著）。`_defer()` 另外有
    `try/except RuntimeError` 兜底，所以少這一層檢查不會出事 ——
    但整個模組 import 失敗會讓 URD 分頁開不起來，那是完全不成比例的。
    """
    if _sip is None:
        return False
    return _sip.isdeleted(obj)

from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QHBoxLayout, QListView, QSizePolicy,
                             QWidget)

from core import priority as pri
from core.i18n import tr

from .. import theme as T
from .common import Pill

# 清單最後一項：明確的「我要自己打」入口。
CUSTOM_ITEM = "自訂…"
# **靠 itemData 認它，不要比對顯示文字。** 詞彙跟著文件語言、這一項跟著
# 介面語系，兩邊各自會變 —— 用文字比對的話，只要有一邊翻譯了，
# 「選了自訂…卻直接 commit 成一個叫『Custom…』的優先級」就會靜默發生。
CUSTOM_ROLE = "__urd_custom__"


class PriorityEditor(QWidget):
    """唯讀 Pill / 點擊後變下拉。``changed`` 帶出正規化後的 (label, rank)。"""

    changed = pyqtSignal(str, int)

    def __init__(self, value: str = "", parent=None, editable: bool = True,
                 lang: str = ""):
        """`lang` 是**文件的語言**（`doc.meta.output_lang`），不是介面語系。

        優先級是文件內容 —— 它會被匯出、會被寄出去，所以它跟著文件走才會
        與匯出一致（這個專案的「畫面＝匯出」原則）。2026-09-15 使用者回報
        英文版的 Priority 還是「必要／重要／加分」，匯出那一側當天稍早已經
        修好，畫面這一側漏了。

        **儲存的值不動。** `value()` 回傳的永遠是正規化後的正式 label，
        顯示才跟著語言變 —— 兩者一綁在一起，換個語言檢視就會改掉文件內容。
        """
        super().__init__(parent)
        self.setStyleSheet(T.with_tip("background: transparent;"))
        self._editable = editable
        self._lang = lang
        self._label, self._rank = pri.normalize(value)

        lay = QHBoxLayout(self)
        # 右邊留 S1 就好：這一格很窄，右邊每多 4px，下拉就少 4px。
        lay.setContentsMargins(T.S2, 0, T.S1, 0)
        lay.setSpacing(T.S1)

        self._pill = Pill.priority(self._shown(self._label), self._rank)
        self._custom = Pill.plain(tr("自訂"))
        self._combo: QComboBox = self._build_combo()

        lay.addWidget(self._pill, 0, Qt.AlignVCenter)
        lay.addWidget(self._custom, 0, Qt.AlignVCenter)
        # 下拉吃掉剩下的寬度（stretch 10 對 1），pill 模式下則由 stretch 撐開。
        lay.addWidget(self._combo, 10, Qt.AlignVCenter)
        lay.addStretch(1)

        if editable:
            self.setCursor(Qt.PointingHandCursor)
            self._pill.setToolTip(tr("點一下修改優先級"))
        self._show_read_only()

    def _shown(self, label: str) -> str:
        """顯示用的文字。自訂值原樣保留（翻譯它等於竄改使用者寫的東西）。"""
        return pri.display(label, self._lang)

    # -- 對外 ------------------------------------------------------------
    def value(self) -> str:
        """**儲存用的值，永遠是正式 label。** 顯示語言不影響它。"""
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
        # 下拉也跟著語言。選到之後 normalize() 會用 aliases 對回正式
        # label（`Must Have` -> 必要），所以儲存的值仍然是 canonical。
        cb.addItems([self._shown(x) for x in pri.choices()])
        # **最後一項是「自訂…」。** 這一格只有 107px，點一下就把清單打開
        # （不然那顆 22px 的箭頭在觸控板上點不準），但清單一開，鍵盤就歸
        # 清單管 —— 使用者於是打不出詞彙表以外的值（2026-09-02 回報
        # 「之前可以編輯自訂，現在不行了」）。
        # 給一個明確的入口：選它就關掉清單、把游標放進輸入框、全選現有文字。
        # 字串直接寫在 tr() 裡（而不是 tr(CUSTOM_ITEM)），
        # 否則 tools/i18n_scan.py 靜態掃不到它，這一項會漏翻而且沒有人會發現。
        cb.addItem(tr("自訂…"), CUSTOM_ROLE)
        # **不要寫死一個比容器還大的最小寬度。** 實測這一格只有 107px，
        # 舊的 `setMinimumWidth(120)` 讓下拉右邊那 21px（正好是箭頭）被裁掉，
        # 使用者按不到箭頭 —— 症狀就是「跑版而且打不開清單」。
        # 最小值只要放得下最長的詞彙加箭頭即可，其餘跟著可用寬度伸縮。
        cb.setMinimumWidth(T.sp(76))
        cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        # **不要讓儲存格的寬度跟著清單內容跑。** 預設的 SizeAdjustPolicy
        # 會把彈出清單的內容寬度算進 minimumSizeHint —— 清單多一項、
        # 或它的 padding 大一點，這顆下拉就會變得比儲存格還寬，
        # 右邊的箭頭又被裁掉（就是先前「點不到」的老問題）。
        # 彈出清單本來就可以比按鈕寬，兩者不必互相牽制。
        cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLength)
        cb.setMinimumContentsLength(3)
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
        cb.setCurrentText(self._shown(self._label))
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
        cb.activated.connect(self._on_activated)
        cb.lineEdit().returnPressed.connect(lambda: self._defer(self._commit))
        # **不要接 editingFinished。** 它在三種情況下都會發：按 Enter、
        # 焦點離開、以及**清單彈出／關閉造成的失焦**。第三種是致命的 ——
        # 使用者選了「自訂…」之後，關閉清單所產生的那一發會在他開始打字
        # 之前就把編輯器收掉並 commit 回舊值。症狀是「自訂選不了、
        # 打了字按 Enter 值又變回去」（2026-09-03 回報）。
        #
        # 改成只認兩件事：按 Enter（returnPressed），以及**真的**離開這個
        # 控制項（FocusOut，而且理由不是彈出視窗或切換應用程式）。
        # `FocusOut.reason()` 分得出來，不必猜。
        return cb

    def _on_activated(self, index: int):
        if self._combo.itemData(index) == CUSTOM_ROLE:
            # 不 commit：使用者才剛說「我要自己打」。
            self._defer(self._start_custom)
            return
        self._defer(self._commit)

    def _start_custom(self):
        """關掉清單、把游標放進輸入框、全選目前的值。"""
        cb = self._combo
        cb.hidePopup()
        cb.setCurrentText(self._shown(self._label))
        le = cb.lineEdit()
        le.setFocus()
        le.selectAll()
        # 打完按 Enter 或點別的地方就會 commit（returnPressed / editingFinished）。

    def _defer(self, fn):
        """把收尾動作延到事件迴圈下一輪。

        `try/except RuntimeError` 是因為這顆編輯器住在表格的儲存格裡，
        重繪需求清單時會被 `setCellWidget` 換掉 —— 那時候底層 C++ 物件
        已經不存在，延後的 lambda 若直接呼叫就會拋
        `wrapped C/C++ object of type PriorityEditor has been deleted`。
        """
        def run():
            try:
                if _is_deleted(self):
                    return
                if self._combo.view().isVisible():
                    # 清單還開著就再等一輪。這時候動它等於在彈出視窗關到
                    # 一半時把它砍掉 —— 不是掛掉就是留下一個抓著滑鼠的鬼視窗。
                    QTimer.singleShot(50, run)
                    return
                fn()
            except RuntimeError:
                pass
        QTimer.singleShot(0, run)

    def _refresh_pill(self):
        fg, bg = T.priority_colors(self._rank)
        self._pill.setText(self._shown(self._label))
        self._pill.set_colors(fg, bg)
        self._custom.setVisible(pri.scheme().is_custom(self._label))

    def _show_read_only(self):
        # **先把彈出清單關掉，再藏 QComboBox。**
        #
        # 清單是一個會抓住滑鼠的彈出視窗。在它還開著的時候把 QComboBox 藏掉，
        # 那個視窗就沒有人負責關 —— 滑鼠 grab 留在一個看不見的東西上，
        # 之後每一次點擊都被它吃掉，整個程式看起來就像當掉了。
        # 2026-09-02 使用者回報「點一點又掛機」的症狀正是如此，而且它不會
        # 拋任何錯誤：程式其實還活著，只是收不到任何輸入。
        if self._combo.view().isVisible():
            self._combo.hidePopup()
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
        # **一定要用顯示文字，不能用 canonical label。** 清單的每一項都是
        # `_shown()` 出來的（英文文件是 `Must Have`），輸入框若填 canonical
        # 的「必要」，使用者按下編輯之後看到的就是「輸入框寫中文、浮在上面的
        # 清單寫英文」—— 2026-09-17 回報的正是這個畫面。
        # 收下之後 `normalize()` 會透過 aliases 把 `Must Have` 對回「必要」，
        # 所以存起來的值仍然是 canonical，這裡只動顯示。
        self._combo.setCurrentText(self._shown(self._label))
        self._combo.show()
        self._combo.setFocus()
        self._combo.lineEdit().selectAll()
        if popup:
            self._combo.showPopup()

    def _commit_if_editing(self):
        """`editingFinished` 來的時候該不該收掉編輯器。

        三道守門，每一道都對應一個實際壞掉過的情境：

        * 編輯器已經收起來了 -> 不做事。
        * **清單還開著** -> 不做事。清單是另一個視窗，彈出會讓 lineEdit
          失焦而觸發 editingFinished，舊寫法會在那一刻把編輯器收掉，
          使用者看到「清單閃一下就不見」。
        * **lineEdit 還有焦點 -> 不做事。** 選了「自訂…」之後我們把游標放
          回輸入框，但關閉清單所產生的那個 editingFinished 是**延後**送到的
          —— 它會在使用者開始打字之前就把編輯器收掉並 commit 回舊值。
          症狀正是 2026-09-03 回報的「自訂不能選、也不能打字」：
          打完 Enter，值卻變回原本的。
          焦點還在輸入框就代表使用者還在輸入，真的離開時 Qt 會再送一次。

        判斷可見狀態一律用 `isHidden()`，不要用 `isVisible()` ——
        後者受祖先影響（§6.4 踩過的雷）。
        """
        if self._combo.isHidden():
            return
        if self._combo.view().isVisible():
            return
        self._commit()

    # 這兩個失焦理由不代表使用者輸入完了：
    #   PopupFocusReason      —— 下拉清單彈出／關閉
    #   ActiveWindowFocusReason —— 切到別的應用程式（Alt-Tab）
    _IGNORED_FOCUS = (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason)

    def eventFilter(self, obj, ev):
        """Esc 取消編輯；真的離開控制項時才收掉編輯器。

        清單開著的時候第一下 Esc 由 QComboBox 自己吃掉（關清單），
        第二下才輪到這裡 —— 這是 Qt 既有的行為，順著它就好。
        """
        t = ev.type()
        if (t == QEvent.KeyPress and ev.key() == Qt.Key_Escape
                and not self._combo.isHidden()
                and not self._combo.view().isVisible()):
            self._show_read_only()
            return True
        if t == QEvent.FocusOut and ev.reason() not in self._IGNORED_FOCUS:
            self._defer(self._commit_if_editing)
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
