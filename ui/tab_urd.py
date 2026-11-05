"""URD 審核工作台（三欄）：Outline | Editor | Evidence。

核心互動原則
------------
- 唯讀狀態就是純文字，不套任何輸入框樣式；按下 Edit 才變成輸入框並出現藍色 focus。
- 每個欄位都掛 source pill（Extracted / Inferred / Missing），Inferred 一律琥珀色，
  強迫使用者過目 AI 的推導內容。
- 點欄位 -> 右欄立即顯示該欄位的逐字稿佐證；點佐證 -> 跳到 Transcript 對應行。

版面：中欄有行寬上限，不吃滿剩餘寬度
------------------------------------
使用者回報「三窗格讓中間的 URD 不易閱讀」。實際量下來問題不在窗格數，
在**中欄無條件吃掉所有剩餘寬度**：1897px 的視窗上，欄位內文一行約 80 個
全形字，是中文排版舒適區（30–45 字）的兩倍。所以中欄的內容包在一個
`self.column` 裡置中，並依章節套 `T.READ_MAX` / `T.READ_MAX_WIDE`。

這是 max 不是 min —— 1280 的筆電上中欄本來就只有 ~600px，上限不會生效。
換句話說側欄佔的從來不是「閱讀的空間」，是「本來就不該給文字的空間」。
"""

from __future__ import annotations

from typing import List, Optional

from core.i18n import tr
from PyQt5.QtCore import QEvent, QPoint, QRect, QTimer, QSize, Qt, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QKeySequence, QTextCursor,
                         QTextLayout, QTextOption)
from PyQt5.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QPlainTextEdit, QPushButton, QScrollArea, QShortcut, QSizePolicy,
                             QStyledItemDelegate, QTableWidget,
                             QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

from core import completeness
from core import evidence as evcheck
from core import mermaid as MM
from core import settings
from core.schema import (SECTIONS, Evidence, Field, FieldSpec, Requirement,
                         SectionSpec, URDDocument, ST_AI_DRAFT, ST_CONFIRMED, ST_EDITED,
                         SRC_KIND_INTERVIEW, SRC_MISSING, PRIORITIES,
                         resolve_source)
from . import theme as T
from .widgets.flow_canvas import FlowView
from .widgets.common import (toast, InfoDot, InlineInfo, NavRail, RailRow, with_info, ClampedLabel, ClickableFrame, CountBadge, EmptyState, Pill,
                             ProgressDot,
                             card, edit_box, hline, label, body_text,
                             forward_text_clicks,
                             reading_column, rich_body, spacer)
from .widgets.note_card import NotesSection
from .widgets.priority_editor import PriorityEditor


# ==========================================================================
# Summary bar
# ==========================================================================
class SummaryBar(QWidget):
    """完整度統計條。**住在分頁列右側，不是自己一條 bar。**

    原本它是 URD 分頁裡獨立的一列（58px + 12px 間距）。量下來垂直 chrome
    合計 200px —— 1080 螢幕上 18.5%、1440x900 上 22.2%、**1280x800 上整整
    25%**，而垂直正是「捲動閱讀」的那一軸，比水平稀缺得多。

    三條堆疊的 chrome（標題列 / 分頁列 / 統計列）是典型的 layer cake：
    Linear、Notion、GitHub 都是一條。併進分頁列省下 70px。

    寬度不夠時**先丟三個來源計數，永遠保留 `n/n Sections Filled` 與開關** ——
    前者是「AI 產出的組成」，後者是「這份文件完成了多少」與使用者的操作，
    後兩者不能消失。meta（URD-ID / 廠區 / 日期）已經移到 TopBar 的標題。
    """

    find_requested = pyqtSignal()
    evidence_toggled = pyqtSignal(bool)
    outline_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SummaryStrip")
        self.setStyleSheet("QWidget#SummaryStrip { background: transparent; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S4, 0, T.S5, 0)
        lay.setSpacing(T.S4)
        # **徽章，不是裸數字**（2026-10-14 UI/UX 審查）。四個數字以前是同一種
        # 大字＋灰色大寫標籤，Extracted 的綠與 Inferred 的琥珀只在數字上，
        # 一眼看過去分不出哪一顆在講什麼。顏色與欄位左側色條同一套（§6.4）：
        # Missing 維持灰 —— 「沒有資料」不是錯誤，畫成紅色會跟色條的語意打架。
        self.sections = CountBadge("Sections Filled", T.PRIMARY, T.PRIMARY_SOFT)
        lay.addWidget(self.sections)
        self.div = QFrame()
        self.div.setObjectName("VDivider")
        self.div.setFixedWidth(1)
        self.div.setFixedHeight(T.sp(18))
        lay.addWidget(self.div)
        self.extracted = CountBadge("Extracted", T.GREEN, T.GREEN_SOFT)
        self.inferred = CountBadge("Inferred", T.AMBER, T.AMBER_SOFT)
        self.missing = CountBadge("Missing", T.TEXT, T.GREY_SOFT)
        lay.setSpacing(T.S2)
        for w in (self.extracted, self.inferred, self.missing):
            lay.addWidget(w)
        # 兩個側欄開關。**預設都是開的**：可追溯性是這個工具的核心價值
        # （§11.1），把佐證藏起來只能是使用者自己的選擇，不能是預設值。
        # 尋找放在兩個側欄開關左邊：它跟它們一樣是「對整份文件做的事」，
        # 但它是動作不是狀態，所以不做成 checkable。
        self.btn_find = QPushButton(tr("尋找"))
        self.btn_find.setObjectName("Pill")
        self.btn_find.setToolTip(tr("在整份 URD 裡找一個詞（Ctrl+F）。只找不改。"))
        self.btn_find.clicked.connect(self.find_requested.emit)
        lay.addWidget(self.btn_find)
        self.btn_outline = self._toggle(self._on_outline_toggled)
        lay.addWidget(self.btn_outline)
        self.btn_ev = self._toggle(self._on_ev_toggled)
        lay.addWidget(self.btn_ev)
        # Intake Form 分頁自己的狀態：還有幾欄要填。**跟 URD 的統計分開**——
        # 以前 Intake 分頁右上角掛著「5/6 Sections Filled · 19 Extracted」，
        # 那講的是 URD，使用者會以為是這張單子的統計（2026-10-14 SaaS 對照審查）。
        self.intake_badge = CountBadge(tr("欄要填"), T.AMBER, T.AMBER_SOFT)
        lay.addWidget(self.intake_badge)

        # 可被丟掉的那一組。full_width() 會**無視它們的可見狀態**，
        # 否則會出現「藏了所以裝得下、裝得下所以顯示出來」的抖動。
        self._compactable = (self.div, self.extracted,
                             self.inferred, self.missing)
        self._compact = False
        # 現在在哪一個分頁：urd | intake | other。統計只在講得通的分頁出現。
        self._ctx = "urd"
        self._apply_visibility()

    def _toggle(self, slot) -> QPushButton:
        b = QPushButton("")
        b.setObjectName("Pill")
        # 開著的時候不畫成藍底：文字已經講了「按下去會怎樣」（theme 的說明）。
        b.setProperty("plainToggle", True)
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.toggled.connect(slot)
        return b

    # -- 側欄開關 -------------------------------------------------------
    def set_evidence_visible(self, on: bool):
        """外部設定狀態（載入偏好時），不重複發訊號。"""
        self.btn_ev.blockSignals(True)
        self.btn_ev.setChecked(bool(on))
        self.btn_ev.blockSignals(False)
        self._sync_ev_text()

    def set_outline_visible(self, on: bool):
        self.btn_outline.blockSignals(True)
        self.btn_outline.setChecked(bool(on))
        self.btn_outline.blockSignals(False)
        self._sync_outline_text()

    def _on_ev_toggled(self, on: bool):
        self._sync_ev_text()
        self.evidence_toggled.emit(bool(on))

    def _on_outline_toggled(self, on: bool):
        self._sync_outline_text()
        self.outline_toggled.emit(bool(on))

    def _sync_ev_text(self):
        # 按鈕文字寫「按下去會發生什麼」，不是「現在是什麼狀態」——
        # 後者每次都要想一下，而這兩顆按鈕不值得使用者想。
        self.btn_ev.setText(tr("隱藏佐證") if self.btn_ev.isChecked() else tr("顯示佐證"))

    def _sync_outline_text(self):
        self.btn_outline.setText(
            tr("隱藏章節") if self.btn_outline.isChecked() else tr("顯示章節"))

    # -- 寬度預算 -------------------------------------------------------
    def full_width(self) -> int:
        """全部都顯示時需要的寬度。

        不用 `sizeHint()`：那個值會跟著目前藏了什麼而變，拿它去判斷
        「要不要藏」就會抖動。這裡直接加總，且無視可壓縮那組的可見狀態。
        真的被外部隱藏的東西（切到別的分頁時的兩顆開關）則不計入。
        """
        lay = self.layout()
        m = lay.contentsMargins()
        total, n = m.left() + m.right(), 0
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if w is None:
                continue
            if w.isHidden() and w not in self._compactable:
                continue
            total += w.sizeHint().width()
            n += 1
        return total + lay.spacing() * max(0, n - 1)

    def set_compact(self, on: bool):
        """擠不下時先丟三個來源計數。Sections Filled 與開關永遠留著。"""
        on = bool(on)
        if on == self._compact:
            return
        self._compact = on
        self._apply_visibility()

    def set_context(self, ctx: str):
        """目前的分頁（urd / intake / other）。**統計跟著分頁走。**

        URD 的完整度與來源計數只在 URD 分頁顯示；Intake 分頁換成它自己的
        「N 欄要填」；其他分頁（AI Analysis、Transcript、Export）什麼都不掛 ——
        那些數字在那裡沒有對應的東西，留著只會被讀成那一頁的狀態。
        """
        self._ctx = ctx if ctx in ("urd", "intake") else "other"
        self._apply_visibility()

    def set_intake_gaps(self, gaps):
        n = len(gaps or [])
        self.intake_badge.set_text(str(n))
        self.intake_badge.set_muted(n == 0)
        self.intake_badge.setToolTip("、".join(gaps) if gaps else tr("每一欄都填了"))

    def _apply_visibility(self):
        urd = self._ctx == "urd"
        self.sections.setVisible(urd)
        self.btn_find.setVisible(urd)
        self.btn_outline.setVisible(urd)
        self.btn_ev.setVisible(urd)
        for w in self._compactable:
            w.setVisible(urd and not self._compact)
        self.intake_badge.setVisible(self._ctx == "intake")

    def update_stats(self, ds: completeness.DocStat):
        n_total = sum(1 for s in ds.sections if s.total > 0)
        self.sections.set_text("%d/%d" % (ds.sections_filled, n_total))
        # 數量是 0 的徽章退成灰：0 個 Inferred 不該跟 9 個一樣顯眼。
        for badge, n in ((self.extracted, ds.extracted), (self.inferred, ds.inferred),
                         (self.missing, ds.missing)):
            badge.set_text(str(n))
            badge.set_muted(n == 0)


# ==========================================================================
# Outline
# ==========================================================================
class OutlineRow(RailRow):
    """URD 的一個章節。形狀在 `common.RailRow`（AI Analysis 用同一個）。"""

    def __init__(self, idx: int, spec: SectionSpec, parent=None):
        super().__init__(idx, spec.title, parent=parent)


class OutlineRail(NavRail):
    section_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        # **標題與按鈕必須是同一個詞。** 舊版標題寫 OUTLINE、按鈕寫
        # 「隱藏章節」，使用者要自己在腦中把兩者連起來才知道那顆按鈕
        # 管的是這一欄（2026-09-02 回報「對不上、不直覺」）。
        # 這兩個標題是我們自己的 UI 標籤，不是 URD 內容 ——
        # URD 的章節名要維持英文（公司 template），這裡不必。
        super().__init__(tr("章節"), parent)
        lay = self.lay
        self.rows: List[OutlineRow] = []
        for i, spec in enumerate(SECTIONS):
            row = OutlineRow(i, spec)
            row.clicked.connect(lambda k=spec.key: self.select(k))
            self.rows.append(row)
            lay.addWidget(row)
        self.finish()
        self._current = SECTIONS[0].key
        self.rows[0].set_active(True)

    def update_stats(self, ds: completeness.DocStat):
        by = ds.by_key
        for i, spec in enumerate(SECTIONS):
            st = by.get(spec.key)
            ratio = st.ratio if st and st.total else (1.0 if st and st.filled else 0.0)
            self.rows[i].dot.set_ratio(ratio)

    def select(self, key: str):
        for i, spec in enumerate(SECTIONS):
            self.rows[i].set_active(spec.key == key)
        if key != self._current:
            self._current = key
        self.section_selected.emit(key)


# ==========================================================================
# Field card
# ==========================================================================
def _evidence_kind(doc, ev) -> str:
    """一則佐證來自哪一種來源。查不到就當逐字稿 —— 舊專案檔沒有 sources。"""
    if doc is None:
        return SRC_KIND_INTERVIEW
    sc = doc.source(resolve_source(getattr(ev, "source_id", ""), ev.line_ref))
    return sc.kind if sc else SRC_KIND_INTERVIEW


def _source_title(doc, ev) -> str:
    if doc is None:
        return ""
    sc = doc.source(resolve_source(getattr(ev, "source_id", ""), ev.line_ref))
    return sc.title if sc else ""


def as_docs(x) -> dict:
    """把「來源正典文字」收斂成 `{source_id: TranscriptDoc}`。

    刻意同時吃單一 `TranscriptDoc` 與現成的 dict。理由是這個參數只被
    「查無此句要貼出原文」那條路徑用，而**查不到的表現就是不顯示原文** ——
    傳錯型別不會拋錯，只會讓一個功能安靜地消失（`_line_text()` 整段包在
    try/except 裡）。與其相信每個呼叫端都傳對，不如在入口收斂一次。
    """
    if not x:
        return {}
    if isinstance(x, dict):
        return {k: v for k, v in x.items() if v is not None}
    return {getattr(x, "source_id", "") or "T1": x}


def flow_preview(text: str):
    """唯讀的流程圖預覽。解析不了回 None，呼叫端要退回顯示原始碼。

    高度給一個範圍而不是固定值：`FlowView` 在唯讀模式下會自己 fit，
    給死高度的話瘦長的圖會被塞進扁扁的框裡，看起來像壞掉。
    """
    flow = MM.parse(text)
    if flow is None or not flow.nodes:
        return None
    MM.auto_layout(flow)
    view = FlowView(flow, interactive=False)
    view.enable_enlarge(T.sp(200), T.sp(430))
    return view


class CellEditDelegate(QStyledItemDelegate):
    """讓儲存格編輯器**完全蓋住那一格**。

    2026-09-04 使用者回報：「User Roles 表格編輯時點一下框框會浮字出來，
    浮字跟原本底下的字打架，看起來像兩行重複的字串」。

    根因是 QSS：全域有一條 `QTableWidget::item { padding: 9px 12px }`。
    有 `::item` 規則時 Qt 會改用 stylesheet style 去畫儲存格，而它
    **不會因為那一格正在編輯就跳過不畫**；同時編輯器的預設位置是「扣掉
    padding 之後的矩形」，比整格小一圈。於是底下那層文字從編輯器的邊緣
    露出來，看起來就是兩份文字疊在一起。

    解法是把編輯器的幾何改成**整格**（`option.rect`）。編輯器本身是不透明
    的（QSS 給了 `background: surface`），蓋滿整格之後底下畫什麼都看不到，
    不必去猜「哪一格正在編輯」也不必改全域 QSS —— 改 QSS 會動到所有表格
    的間距，那是比這個 bug 更大的風險。順帶還讓編輯器多拿到 padding 那
    18px，可打字的範圍變大。

    **編輯器是多行的**（2026-11-05 使用者回報：點編輯還是看不到全文）。
    單行的 QLineEdit 放長文字只能左右捲。Enter 完成、Shift＋Enter 換行，
    跟 Excel 與 Teams 的習慣一致。格子比 `min_w`×`min_h` 小時（需求清單的
    EXPECTED 欄）編輯器會蓋過去，打字的時候才看得到全部內容。
    """

    def __init__(self, parent=None, min_w: int = 0, min_h: int = 0):
        super().__init__(parent)
        self.min_w, self.min_h = min_w, min_h

    def createEditor(self, parent, option, index):             # noqa: N802
        ed = QPlainTextEdit(parent)
        ed.setFrameShape(QFrame.NoFrame)
        ed.setTabChangesFocus(True)
        # **一定要不透明。** 底下那一格 Qt 照樣會畫，透明的話舊字跟正在打的字疊在
        # 一起（2026-09-04 回報過的「浮字」，換成多行編輯器時又踩到一次）。
        ed.setStyleSheet("QPlainTextEdit { background:%s; color:%s; padding:%dpx %dpx; }"
                         % (T.SURFACE, T.TEXT, T.sp(5), T.sp(8)))
        return ed

    def setEditorData(self, editor, index):                    # noqa: N802
        editor.setPlainText(str(index.data(Qt.EditRole) or ""))
        editor.moveCursor(QTextCursor.End)

    def setModelData(self, editor, model, index):              # noqa: N802
        model.setData(index, editor.toPlainText().strip(), Qt.EditRole)

    def eventFilter(self, editor, e):                          # noqa: N802
        if (e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter)
                and not e.modifiers() & Qt.ShiftModifier):
            self.commitData.emit(editor)
            self.closeEditor.emit(editor, QStyledItemDelegate.NoHint)
            return True
        return super().eventFilter(editor, e)

    def updateEditorGeometry(self, editor, option, index):     # noqa: N802
        r = QRect(option.rect)
        r.setWidth(max(r.width(), self.min_w))
        r.setHeight(max(r.height(), self.min_h))
        vp = editor.parentWidget().rect() if editor.parentWidget() else r
        if r.right() > vp.right():
            r.moveRight(vp.right())
        if r.bottom() > vp.bottom():
            r.moveBottom(vp.bottom())
        editor.setGeometry(r.intersected(vp) if vp.isValid() else r)


def _revert_button(slot) -> QPushButton:
    """「Revert」：Edited 之後退回 AI 的版本。

    **按鈕文字固定是英文 Revert**，跟 Extracted／Inferred／Edited 同一組系統詞
    （2026-10-14 使用者要求統一）—— 它退回的正是那組標籤描述的狀態。
    說明（tooltip）跟著介面語系。只在「內容真的跟 AI 版本不一樣」時出現。
    """
    b = QPushButton("Revert")
    b.setObjectName("Link")
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tr("回到 AI 整理的版本（內容、來源標籤與狀態一起退回）"))
    b.setVisible(False)
    b.clicked.connect(slot)
    return b


class FieldCard(QFrame):
    focused = pyqtSignal(object)          # list[Evidence]
    changed = pyqtSignal()

    def __init__(self, spec: FieldSpec, fld: Field, parent=None, doc=None):
        super().__init__(parent)
        self.spec = spec
        self.fld = fld
        self.doc = doc
        # 「點卡片看佐證」是這個工具的核心手勢，但滑鼠移過去完全沒有任何
        # 提示——沒有游標變化、沒有 hover 底色，使用者只能靠試探發現。
        # 游標交給 Qt 的內建行為（PointingHandCursor），底色交給
        # `_apply_border()` 裡的 `:hover` 規則。
        self.setCursor(Qt.PointingHandCursor)
        self.editing = False
        # 載入時就是「已編輯」的話，代表上一次開檔前人改過它。
        self._touched = fld.status == ST_EDITED
        self.setObjectName("Card")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        self._lay.setSpacing(T.S3)
        self._build_head()
        self.body_holder = QVBoxLayout()
        self.body_holder.setContentsMargins(0, 0, 0, 0)
        self.body_holder.setSpacing(T.S2)
        self._lay.addLayout(self.body_holder)
        self._build_body()
        self._build_foot()
        self._apply_border()

    # -- head ----------------------------------------------------------
    def _build_head(self):
        row = QHBoxLayout(); row.setSpacing(T.S2)
        t = QLabel(self.spec.label)
        t.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
        # **標題要能換行。** 不換行的 QLabel 最小寬度就是整串文字，
        # 而這一列還有來源 pill 與信心度 —— `Security / Compliance` 這種
        # 長標題會把整張卡片的最小寬度撐到 437px，於是視窗拉窄時整個 URD
        # 出現水平捲軸（§6.9 明文禁止的那一種）。標題是內容不是 chrome，
        # 換行不是截斷（同 `RequirementDetailCard` 的處理）。
        t.setWordWrap(True)
        # 欄位說明是標題**最後一個字後面**的 ⓘ（`InlineInfo`）。它是寫給
        # 操作者的指引，不是文件內容，所以跟著介面語系走。標題吃掉 pill 以外
        # 的整段寬度，放不下才換行 —— 舊版標題與 ⓘ 是兩個並排的元件，
        # 「Purpose / Business Objective」被提早折成兩行、ⓘ 浮在旁邊
        # （2026-10-15 使用者回報）。
        InlineInfo(t, tr(self.spec.hint) if self.spec.hint else "")
        row.addWidget(t, 1)
        if self.spec.optional:
            row.addWidget(Pill.plain("Optional"), 0, Qt.AlignTop)
        self.pill_src = Pill.source(self.fld.source)
        row.addWidget(self.pill_src)
        # **「人改過」要在標題列就看得到**，不能只寫在 footer 的狀態文字裡
        # （2026-10-14 UI/UX 審查）。來源 pill 講的是「AI 當初怎麼得到它」，
        # 這顆講的是「現在這段字有人動過」—— 兩個軸，所以是兩顆，不互相取代。
        self.pill_edit = Pill("Edited", T.PRIMARY, T.PRIMARY_SOFT)
        self.pill_edit.setToolTip(tr("這一欄被人改過，內容不再是 AI 的原始產出。"))
        row.addWidget(self.pill_edit)
        self._sync_edit_pill()
        # 只有文件佐證的欄位必須看得出來。文件說明「流程現在長什麼樣」，
        # 不代表有人要求要改成這樣 —— 這是 §11.5 的核心，不能只寫在文件裡。
        if self.doc is not None and self.doc.is_document_only(self.fld.evidence):
            warn = Pill(tr("未經訪談確認"), T.INDIGO, T.INDIGO_SOFT)
            warn.setToolTip(tr("這一欄的佐證全部來自參考文件，沒有任何訪談佐證。"
                               "文件記載的是現況，不等於有人提出的需求，請務必向使用者確認。"))
            row.addWidget(warn)
        # 引文對不回原文是**這個欄位的可信度問題**，不是某一則佐證的問題，
        # 所以標記在欄位上（使用者要看的是「這一欄能不能用」）。
        n_bad = len(evcheck.unverified(self.fld.evidence))
        if n_bad:
            # 標籤本身不寫則數：旁邊的 Extracted / Inferred / Missing 都是
            # 不帶數字的英文短詞，這個 pill 混進「N 則引用查無此句」讀起來
            # 不一致（2026-09-04 使用者回報）。改成同一種風格的短詞，且
            # 刻意不寫「Inferred」——那是 Field.source 的專有值，用在這裡
            # 會讓兩套詞彙互相污染（§4.2a 早有定案）。則數留在 tooltip，
            # 佐證面板本身的設計不動（那邊還是列出實際則數）。
            warn = Pill("Unverified", T.AMBER, T.AMBER_SOFT)
            warn.setToolTip(tr(
                "AI 引用了 %d 句話來支持這一欄，但那些話在逐字稿裡找不到。\n"
                "它們已經不列為佐證。點這一欄，右側面板可以展開看細節。\n\n"
                "要採用這一欄的內容，請自己回逐字稿確認一次。") % n_bad)
            row.addWidget(warn)
        self.lb_conf = QLabel(self._conf_text())
        self.lb_conf.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        row.addWidget(self.lb_conf)
        self._lay.addLayout(row)

    def _conf_text(self) -> str:
        if self.fld.source == SRC_MISSING:
            return ""
        return {"high": tr("信心 高"), "medium": tr("信心 中"), "low": tr("信心 低")}.get(self.fld.confidence, "")

    # -- body ----------------------------------------------------------
    def _clear_body(self):
        while self.body_holder.count():
            it = self.body_holder.takeAt(0)
            if it.widget():
                it.widget().setParent(None)

    def _build_body(self):
        self._clear_body()
        self._fill_body()
        # 每次重建內容都要重接一次：可選取的 QLabel 會吃掉點擊，
        # 不轉發的話「點欄位 -> 顯示佐證」在點到文字時完全失效（§8）。
        forward_text_clicks(self, lambda: self.focused.emit(self.fld.evidence))

    def _fill_body(self):
        kind = self.spec.kind
        if self.fld.is_empty() and not self.editing:
            ph = QLabel(tr("尚無內容　·　逐字稿中未取得，請人工補充"))
            ph.setStyleSheet("color:%s; font-size:%dpx; font-style:italic;" % (T.TEXT_3, T.FS_READ))
            self.body_holder.addWidget(ph)
            return

        if kind == "text":
            self.body_holder.addWidget(self._text_widget())
        elif kind == "mermaid":
            self.body_holder.addWidget(self._mermaid_widget())
        elif kind == "list":
            self.body_holder.addWidget(self._list_widget())
        elif kind == "table":
            self.body_holder.addWidget(self._table_widget())

    def _text_widget(self) -> QWidget:
        if self.editing:
            ed = edit_box(str(self.fld.value or ""), rows=self.spec.rows)
            ed.textChanged.connect(lambda: self._set_value(ed.toPlainText()))
            self._editor = ed
            return ed
        return body_text(str(self.fld.value or ""))

    def _mermaid_widget(self) -> QWidget:
        # 沒有 inline 編輯模式：mermaid 欄位的 Edit 直接開流程圖編輯器
        # （見 `_toggle_edit`），所以這裡只負責「畫出來」。
        view = flow_preview(str(self.fld.value or ""))
        if view is not None:
            return view
        # 解析不了就照原文顯示 —— 使用者至少看得到內容，而不是一片空白。
        lb = QLabel(str(self.fld.value or ""))
        lb.setWordWrap(True)
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lb.setStyleSheet(
            T.with_tip("background:%s; border:1px solid %s; border-radius:%dpx; padding:%dpx;"
            "font-family:%s; font-size:%dpx; color:%s;"
            % (T.SURFACE_ALT, T.DIVIDER, T.R_INPUT, T.S3, T.FONT_MONO, T.FS_SM, T.TEXT_2)))
        return lb

    def _list_widget(self) -> QWidget:
        items = list(self.fld.value or [])
        if self.editing:
            # 一行一項，所以行數就是「項目數 + 一行空的可以繼續打」。
            ed = edit_box("\n".join(str(x) for x in items),
                          rows=len(items) + 1)
            ed.textChanged.connect(
                lambda: self._set_value([l.strip() for l in ed.toPlainText().splitlines() if l.strip()]))
            self._editor = ed
            return ed
        w = QWidget(); w.setStyleSheet(T.with_tip("background:transparent;"))
        # 項目間距 S1 不是 S2：內文已經有 1.65 的行距，單行項目再加 8px，
        # 一份清單就會看起來像好幾段各自獨立的文字。
        l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(T.S1)
        for x in items:
            row = QHBoxLayout(); row.setSpacing(T.S2)
            dot = QLabel("\u2022")
            dot.setStyleSheet("color:%s;" % T.TEXT_3)
            # 寬度跟著字型量（Noto 的「•」比正黑體寬 3px，寫死 10 會被裁掉）。
            dot.ensurePolished()
            dot.setFixedWidth(max(T.sp(10), dot.sizeHint().width()))
            row.addWidget(dot, 0, Qt.AlignTop)
            row.addWidget(body_text(str(x)), 1)
            l.addLayout(row)
        return w

    def _table_widget(self) -> QWidget:
        cols = self.spec.columns or []
        rows = list(self.fld.value or [])
        tb = FitTable(len(rows), len(cols))
        tb.setHorizontalHeaderLabels([c.upper() for c in cols])
        tb.verticalHeader().setVisible(False)
        # 編輯時每一格整段顯示；閱讀時預設精簡，點一下展開。
        tb.set_clamp(0 if self.editing else FitTable.READ_LINES)
        tb.setEditTriggers(QAbstractItemView.AllEditTriggers if self.editing
                           else QAbstractItemView.NoEditTriggers)
        tb.setSelectionMode(QAbstractItemView.NoSelection if not self.editing
                            else QAbstractItemView.SingleSelection)
        tb.setSelectionBehavior(QAbstractItemView.SelectRows)
        # 編輯器要蓋滿整格，不然底下那層文字會從邊緣露出來（見 CellEditDelegate）。
        # delegate 掛在 table 上，parent 也是它 —— 不留參考的話會被 GC 掉，
        # 症狀是編輯時又變回原本的樣子，而且完全不拋錯。
        self._cell_delegate = CellEditDelegate(tb)
        tb.setItemDelegate(self._cell_delegate)
        tb.setAlternatingRowColors(True)
        tb.setStyleSheet("QTableWidget { alternate-background-color:%s; }" % T.SURFACE_ALT)
        tb.setFrameShape(QFrame.NoFrame if not self.editing else QFrame.StyledPanel)
        for r, row in enumerate(rows):
            for c in range(len(cols)):
                val = str(row[c]) if c < len(row) else ""
                it = QTableWidgetItem(val)
                # 列高不一樣時靠上對齊，一列才讀得齊。
                it.setTextAlignment(int(Qt.AlignLeft | Qt.AlignTop))
                # 超過顯示行數時全文也在 tooltip（2026-09-04 回報「看不到完整文字」）。
                if val:
                    it.setToolTip(val)
                tb.setItem(r, c, it)
        self._size_columns(tb, cols)
        # 列高從**實際字型**算，不要寫死。全域 QSS 的
        # `QTableWidget::item { padding: 9px 12px }` 上下各吃 9px，
        # 16px 的字加上去就超過舊的 38px —— 文字會被裁掉而且不拋錯（§8）。
        #
        # **編輯模式再高一點。** 儲存格編輯器的高度是 `visualRect` 扣掉那
        # 18px padding 之後剩下的：40px 的列只給編輯器 20px，而一行字正好
        # 就要 20px —— 等於零餘裕，字一大就看不到自己在打什麼
        # （2026-09-04 實測 editor 高度 20px / 需要 20px）。
        fm = QFontMetrics(tb.font())
        rh = max(T.sp(34), fm.height() + T.sp(20 if not self.editing else 30))
        tb.verticalHeader().setDefaultSectionSize(rh)
        for r in range(tb.rowCount()):
            tb.setRowHeight(r, rh)
        self._fit_table_height(tb, rh)
        if not self.editing:
            return self._table_reader(tb)

        tb.itemChanged.connect(lambda *_: self._sync_table(tb))
        return self._table_editor(tb, rh)

    def _table_reader(self, tb: "FitTable") -> QWidget:
        """閱讀模式的表格 ＋「全部展開」。只有真的有字沒顯示完才出現。"""
        wrap = QWidget(); wrap.setStyleSheet(T.with_tip("background:transparent;"))
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(T.S1)
        wl.addWidget(tb)
        btn = _ExpandAllButton()
        btn.clicked.connect(tb.toggle_all)
        tb.state_changed.connect(btn.on_state)
        tb.refresh_state()
        wl.addWidget(btn, 0, Qt.AlignLeft)
        return wrap

    @staticmethod
    def _size_columns(tb: QTableWidget, cols: list):
        """欄寬依內容給，而且**讓使用者拖得動**。

        2026-09-04 使用者回報「Role 表格編輯時看不到完整文字」。量下來
        `QHeaderView.Stretch` 把五欄平均切成 145px 一欄，而第一欄的內容
        需要 300px —— 被截掉的是最重要的那一欄（角色名稱），而
        `Stretch` 同時**讓表頭拖不動**，使用者連自救都沒辦法。

        改成 `Interactive`：初始寬度照內容算（夾在合理範圍內，一欄不會
        吃掉整張表），最後一欄補滿剩餘寬度不留空隙，而且每一欄都拖得動。
        """
        fm = QFontMetrics(tb.font())
        hh = tb.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        hh.setMinimumSectionSize(T.sp(70))
        ws = []
        for c in range(tb.columnCount()):
            texts = [tb.item(r, c).text() for r in range(tb.rowCount()) if tb.item(r, c)]
            need = max([fm.horizontalAdvance(t) for t in texts] or [0])
            head = fm.horizontalAdvance(str(cols[c]).upper() if c < len(cols) else "")
            # +24 是 QSS `::item` 的左右 padding；上限避免一欄把別欄擠沒
            w = max(T.sp(90), min(T.sp(320), max(need, head) + T.sp(24)))
            ws.append(w)
        # **算出來的是「理想寬度」，不是最終寬度。** 容器放不下時由
        # `FitTable.refit()` 按比例收，收到 `minimumSectionSize` 為止。
        if isinstance(tb, FitTable):
            tb.set_base_widths(ws)
        else:
            for c, w in enumerate(ws):
                tb.setColumnWidth(c, w)

    @staticmethod
    def _fit_table_height(tb: QTableWidget, rh: int):
        """列數變了就要重算高度。表格是 `setFixedHeight` 的（不然它會用
        Qt 預設的 sizeHint 撐開整張卡片），所以新增列之後不重算的話，
        新那一列會直接被切在可視範圍外 —— 看起來就像「按了沒反應」。"""
        if isinstance(tb, FitTable):
            tb.set_row_height(rh)          # resize 時才重算得出來
            tb.relayout()
            return
        fit_table_height(tb, rh)

    def _sync_table(self, tb: QTableWidget):
        """把整張表寫回 `Field.value`。新增/刪除列與逐格編輯共用同一條路徑，
        兩邊各寫一份遲早會不一致。"""
        out = []
        for r in range(tb.rowCount()):
            row = []
            for c in range(tb.columnCount()):
                it = tb.item(r, c)
                txt = it.text() if it else ""
                if it is not None:
                    # tooltip 跟著打的字走，不然改完之後 hover 看到的還是舊值
                    it.setToolTip(txt)
                row.append(txt)
            out.append(row)
        self._set_value(out)
        if isinstance(tb, FitTable):
            tb.relayout()                  # 打了比較長的字，列要跟著長高

    def _table_editor(self, tb: QTableWidget, rh: int) -> QWidget:
        """表格 ＋ 底下的「新增列 / 刪除選取列」。

        2026-09-04 使用者回報：URD 的表格（User Roles、Business KPI、
        Glossary）**沒有任何地方可以增減列**。以前只做了「每一格可以改
        字」，於是 AI 抓到三個角色、實際有四個時，第四個永遠打不進去；
        而 `business_kpi` 是 optional 欄位，逐字稿沒提到就整張空表，
        提示語卻寫著「請人工補充」—— 那是一句做不到的指示。
        跟 §3.3a「需求的標題/描述以前沒有任何地方改得動」是同一類問題。

        **在原地增刪，不重建整張卡片。** `_build_body()` 會把正在被按的
        那顆按鈕一起 `setParent(None)`，等於在按鈕自己的 clicked 處理途中
        把它銷毀（鐵則 14 那一類，這個專案已經為它當機過四次）。
        """
        wrap = QWidget(); wrap.setStyleSheet(T.with_tip("background:transparent;"))
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(T.S2)
        wl.addWidget(tb)

        bar = QHBoxLayout(); bar.setSpacing(T.S2)
        btn_add = QPushButton(tr("＋ 新增列"))
        btn_add.setObjectName("Pill")
        btn_add.setToolTip(tr("在表格最後加一列空白，直接打字填進去。"))
        btn_del = QPushButton(tr("刪除選取列"))
        btn_del.setObjectName("Danger")
        btn_del.setToolTip(tr("先點一下要刪的那一列，再按這裡。"))

        def _add():
            r = tb.rowCount()
            tb.blockSignals(True)          # 逐格塞空字串會連發 itemChanged
            tb.insertRow(r)
            for c in range(tb.columnCount()):
                tb.setItem(r, c, QTableWidgetItem(""))
            tb.setRowHeight(r, rh)
            tb.blockSignals(False)
            self._fit_table_height(tb, rh)
            self._sync_table(tb)
            tb.setCurrentCell(r, 0)
            tb.editItem(tb.item(r, 0))     # 直接進入編輯，少一次點擊
            _refresh_del()

        def _selected_row() -> int:
            """**不要用 `currentRow()`。** 它記的是「游標最後停在哪一列」，
            清掉選取之後照樣回傳那個舊值 —— 刪除鍵於是在沒有任何列被選取
            的情況下仍然可以按，然後刪掉一列使用者沒有指定的資料。
            要問的是「現在有沒有選取」，那是 selectionModel 的事。"""
            sm = tb.selectionModel()
            if sm is not None and sm.selectedRows():
                return sm.selectedRows()[0].row()
            items = tb.selectedItems()
            return items[0].row() if items else -1

        def _remove():
            r = _selected_row()
            if r < 0:
                return
            tb.blockSignals(True)
            tb.removeRow(r)
            tb.blockSignals(False)
            self._fit_table_height(tb, rh)
            self._sync_table(tb)
            _refresh_del()

        def _refresh_del():
            # 沒選任何一列時停用，不要讓人按了才發現沒作用；
            # 也不要「沒選就刪最後一列」——刪除是不可逆的，不猜。
            btn_del.setEnabled(_selected_row() >= 0)

        btn_add.clicked.connect(_add)
        btn_del.clicked.connect(_remove)
        tb.itemSelectionChanged.connect(_refresh_del)
        _refresh_del()

        bar.addWidget(btn_add)
        bar.addWidget(btn_del)
        bar.addStretch(1)
        wl.addLayout(bar)
        return wrap

    # -- foot ----------------------------------------------------------
    def _build_foot(self):
        """**編輯中只留一顆按鈕。**

        舊版不管在不在編輯模式，都同時顯示 `Confirm` 與 `Edit`／`Done`，
        於是編輯時畫面上是「Confirm」和「Done」並排 —— 使用者無從判斷
        哪一顆才是存檔（實際上兩顆都不是：內容每打一個字就寫回去了）。
        而且 `Confirm` 按下去之後就永遠灰掉，**按錯了無法退回**。

        現在的規則：

        * 編輯中 → 只有「完成編輯」。正在改的東西沒有「確認」可言。
        * 沒在編輯 → 「編輯」＋一個**可以再按一次取消**的確認開關。

        確認是使用者對自己的審閱下的判斷，不是不可逆的提交；做成單向的
        只會讓人不敢按。
        """
        # **不是 T.S2。** 「編輯」跟「標為已確認」以前只隔 8px，兩顆又是同一種
        # 灰框 Pill、長得幾乎一樣，語意卻天差地遠——一個是切換編輯模式，
        # 一個是對主管證明「這欄我看過了」。連續審閱多條需求手速一快，
        # 很容易把「我要繼續編輯」點成「我確認這欄沒問題」。拉開距離降低
        # 誤觸機率；真正的視覺區隔在 `_refresh_foot()` 裡另外處理。
        self.foot = QHBoxLayout(); self.foot.setSpacing(T.S4)
        self.btn_edit = QPushButton()
        # 「編輯」是第三層（純文字）。七個章節幾十張卡片，每張兩個外框按鈕
        # 是整頁最吵的東西（2026-10-14 SaaS 對照審查）。**不做「滑過去才出現」**：
        # 藏起來的按鈕 Tab 不到，觸控板使用者也找不到。降低視覺重量就好；
        # 外框留給「標為已確認」—— 它帶著 Inferred 的琥珀提醒，是要被看見的那顆。
        self.btn_edit.setObjectName("Link")
        self.btn_edit.setCursor(Qt.PointingHandCursor)
        self.btn_edit.clicked.connect(self._toggle_edit)
        self.btn_confirm = QPushButton()
        self.btn_confirm.setObjectName("Pill")
        self.btn_confirm.setCheckable(True)
        self.btn_confirm.clicked.connect(self._toggle_confirm)
        self.lb_status = QLabel("")
        self.lb_status.setStyleSheet("color:%s; font-size:%dpx;" % (T.GREEN, T.FS_XS))
        self.btn_revert = _revert_button(self._revert)
        self.foot.addWidget(self.btn_edit)
        self.foot.addWidget(self.btn_confirm)
        self.foot.addWidget(self.btn_revert)
        self.foot.addWidget(self.lb_status)
        self.foot.addStretch(1)
        self.lb_ev = QLabel("")
        self.lb_ev.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        self.foot.addWidget(self.lb_ev)
        self._lay.addLayout(self.foot)
        self._refresh_foot()

    def _refresh_foot(self):
        # **只算真的佐證。** 把查不到的也算進去的話，一個「3 則佐證」的欄位
        # 可能一則都站不住腳 —— 那個數字會變成誤導。
        n = len(evcheck.cited(self.fld.evidence))
        self.lb_ev.setText(tr("%d 則佐證") % n if n else tr("無佐證"))
        st = self.fld.status
        confirmed = st == ST_CONFIRMED

        if self.spec.kind == "mermaid":
            self.btn_edit.setText(tr("編輯流程圖"))
        else:
            self.btn_edit.setText(tr("完成編輯") if self.editing else tr("編輯"))

        # 編輯中不顯示確認鍵 —— 兩顆意義不同的按鈕並排是上一版最被誤解的地方。
        self.btn_confirm.setVisible(not self.editing)
        self.btn_confirm.setChecked(confirmed)
        # 按鈕上寫的是「按下去會發生什麼」，不是「現在是什麼狀態」（§6.5a）。
        self.btn_confirm.setText(tr("取消確認") if confirmed else tr("標為已確認"))
        self.btn_confirm.setToolTip(
            tr("這一欄我看過了，內容沒問題。按錯了可以再按一次退回。"))
        self.btn_confirm.setEnabled(confirmed or not self.fld.is_empty())
        # 兩顆按鈕以前**未確認狀態下長得一模一樣**（都是灰框 Pill）——
        # 已確認之後反而靠 `:checked` 的全域樣式變成最顯眼的藍色，方向恰好
        # 相反：真正該被看見的是「這裡還沒被確認」，不是「這裡確認過了」。
        # 只在 inferred（AI 推導、逐字稿沒有明講）時給琥珀色提醒——沿用
        # 這個工具既有的色彩語意（左側色條、來源徽章都用同一個琥珀色代表
        # 「請多看一眼」），不是另外發明一種新的「需要確認」顏色。
        if not confirmed and self.fld.source == "inferred":
            self.btn_confirm.setStyleSheet(
                "QPushButton { border:1px solid %s; background:%s; color:%s; font-weight:600; }"
                "QPushButton:hover { background:%s; }"
                % (T.AMBER_ACCENT, T.AMBER_SOFT, T.AMBER, T.AMBER_SOFT))
        else:
            self.btn_confirm.setStyleSheet("")   # 交回全域 QSS（含既有的 :checked 藍色）

        self.lb_status.setText(tr("已確認") if confirmed
                               else (tr("已編輯") if st == ST_EDITED else ""))
        self.lb_status.setStyleSheet(
            "color:%s; font-size:%dpx;" % (T.GREEN if confirmed else T.AMBER, T.FS_XS))
        self.btn_revert.setVisible(
            not self.editing and self.doc is not None and self.doc.can_revert(self._key))

    @property
    def _key(self) -> str:
        return "field:" + self.spec.key

    def _revert(self):
        """Revert：回到 AI 的版本，連同來源標籤與狀態。**只改這張卡片自己**，
        不重建章節（按鈕是在自己的 clicked 裡被按的，鐵則 14）。"""
        if self.doc is None or not self.doc.revert(self._key):
            return
        self._touched = self.fld.status == ST_EDITED
        self._build_body()
        self._refresh_foot()
        self._apply_border()
        self.pill_src.setText(
            T.SOURCE_COLORS.get(self.fld.source, T.SOURCE_COLORS["missing"])[2])
        self._sync_edit_pill()
        self.changed.emit()
        toast(self, tr("已還原成 AI 整理的版本"))

    def _settle(self):
        """內容改回跟 AI 一模一樣時，Edited 自己消失（跟 Intake 同一條規則）。"""
        if self.doc is not None:
            self.doc.settle(self._key)
            self._touched = self.fld.status == ST_EDITED
            self._sync_edit_pill()

    def _apply_border(self):
        """**有框 = 要看一眼。**

        舊版每一張卡片都畫 1px 灰框，於是「這張要注意」完全沒有訊號價值 ——
        畫面上是一排盒子，不是三個提醒；再加上外層 `QFrame#Card` 與捲動區，
        使用者看到的是盒子裡的盒子裡的盒子。

        現在預設狀態不畫框，層次交給白底與 #F8F9FA 底色的明度差撐（§6.1
        本來就是這樣寫的），框線保留給三種「請多看一眼」的狀態。
        """
        doc_only = (self.doc is not None
                    and self.doc.is_document_only(self.fld.evidence))
        # **色條顯示的是「來源」，每一張卡片都有。**
        #
        # 舊版只有需要注意的狀態才畫色條，其餘留白 —— 立意是「有框 = 要看
        # 一眼」，但使用者看到的是「有些有顏色有些沒有」，而 Inferred 的
        # 琥珀與來源 pill 的琥珀又是同一個色，於是自然讀成「來源色」，
        # 然後問「那 Extracted 的綠色呢？」（2026-09-02 回報）。
        #
        # 所以改成：**結構一致（每張都有條），顏色帶意義（來源）**。
        # 「已確認」不再靠色條表示 —— 那是另一個軸（誰看過），
        # 由 footer 的「已確認」與確認鍵的狀態負責，不跟來源搶同一個位置。
        if self.editing:
            accent = T.PRIMARY
        elif doc_only:
            accent = T.INDIGO
        elif self.fld.source == "inferred":
            accent = T.AMBER_ACCENT
        elif self.fld.source == SRC_MISSING:
            accent = T.BORDER
        else:
            accent = T.GREEN
        # 卡片坐在白紙上，所以自己不再是一塊白色 —— 背景透明、段與段之間
        # 用一條細分隔線，狀態改用左側色條。三層盒子（紙裡的卡片裡的欄位）
        # 是上一版最被詬病的地方。
        self.setStyleSheet(
            "QFrame#Card { background: transparent; border: none;"
            " border-left: %dpx solid %s; border-bottom: 1px solid %s;"
            " border-radius: 0px; }"
            # hover 底色是唯一的可發現性線索，跟游標一起用——單獨用游標的話
            # 觸控板使用者要移到卡片上才看得到,而底色在螢幕截圖上也看得出來。
            # 用既有的 grey_soft（跟 QPushButton / QListWidget 的 hover 同一色），
            # 不要另開一個新色相，否則「這個顏色代表什麼」又要多記一種。
            "QFrame#Card:hover { background: %s; }"
            "QFrame#Card > QLabel { background: transparent; border: none; }"
            % (T.sp(3), accent, T.DIVIDER, T.GREY_SOFT))

    def _sync_edit_pill(self):
        # 已確認之後仍然顯示：「改過」與「確認過」是兩件事，確認不會抹掉改過的事實。
        self.pill_edit.setVisible(self._touched or self.fld.status == ST_EDITED)

    # -- actions -------------------------------------------------------
    def _set_value(self, v):
        self.fld.value = v
        # 記住「人改過這一欄」。取消確認時要靠它決定退回 ST_EDITED
        # 還是 ST_AI_DRAFT —— 不記的話一按確認再取消，就會謊稱這欄被編輯過。
        self._touched = True
        if self.fld.status != ST_EDITED:
            self.fld.status = ST_EDITED
        if self.fld.source == SRC_MISSING and not self.fld.is_empty():
            self.fld.source = "extracted"
        self._settle()
        self._sync_edit_pill()
        self.changed.emit()

    def _toggle_edit(self):
        if self.spec.kind == "mermaid":
            # 流程圖不走 inline 編輯：畫布需要的空間遠大於一張卡片，
            # 而且工具列放在卡片裡會把整個章節擠爆。
            self._edit_flow()
            return
        self.editing = not self.editing
        if self.doc is not None:
            if self.editing:
                self.doc.remember(self._key)     # 開始改之前記下 AI 的版本
            else:
                self._settle()
        self._build_body()
        self._refresh_foot()
        self._apply_border()
        self.pill_src.setText(T.SOURCE_COLORS.get(self.fld.source, T.SOURCE_COLORS["missing"])[2])
        if not self.editing:
            self.changed.emit()

    def _edit_flow(self):
        from .widgets.flow_editor import edit_flow
        out = edit_flow(str(self.fld.value or ""), title=self.spec.label,
                        parent=self.window())
        if out is None:                      # 取消：一個字都不能動
            return
        if self.doc is not None:
            self.doc.remember(self._key)
        self._set_value(out)
        self._build_body()
        self._refresh_foot()
        self._apply_border()
        self.pill_src.setText(
            T.SOURCE_COLORS.get(self.fld.source, T.SOURCE_COLORS["missing"])[2])

    def _toggle_confirm(self):
        """確認是可以退回的。

        使用者按錯、或後來發現內容其實不對，都必須能改回來 ——
        單向的確認會讓人根本不敢按，而「已確認」的比例正是這個工具
        用來說服主管的東西之一。退回時回到「已編輯」或「AI 草稿」，
        看這一欄有沒有被人改過。
        """
        if self.fld.status == ST_CONFIRMED:
            self.fld.status = ST_EDITED if self._touched else ST_AI_DRAFT
        else:
            self.fld.status = ST_CONFIRMED
        self._refresh_foot()
        self._apply_border()
        self.changed.emit()

    def mouseReleaseEvent(self, e):
        self.focused.emit(self.fld.evidence)
        super().mouseReleaseEvent(e)


# ==========================================================================
# Requirement list / detail
# ==========================================================================
class _ExpandAllButton(QPushButton):
    """表格底下的「全部展開／全部收合」。只有真的有字沒顯示完才出現。"""

    def __init__(self, parent=None):
        super().__init__(tr("全部展開"), parent)
        self.setObjectName("Link")
        self.setToolTip(tr("也可以點一下任一列，只展開那一列"))
        self.setVisible(False)

    def on_state(self, hidden: bool, all_open: bool):
        self.setVisible(hidden or all_open)
        self.setText(tr("全部收合") if all_open else tr("全部展開"))


class FitTable(QTableWidget):
    """欄寬依內容給，但**視窗變窄時要跟著收**，收到下限才讓它自己捲。

    **文字一律換行，不再被單行列高截成「…」**（2026-11-05 使用者回報）。
    閱讀時每格最多 `READ_LINES` 行，比較長的點一下該列就整列展開（也有
    「全部展開」），表格掃得完又看得到全文，跟 Notion／Airtable 同一個做法。
    編輯時一律整段顯示（`set_clamp(0)`）。

    2026-09-23 拖拉視窗時實測：欄寬是建構當下依內容算的，之後完全不管
    容器變多寬 —— 1100px 的視窗下 User Roles 的 PERMISSION LEVELS 那一欄
    被裁掉一半。更糟的是表格是 `setFixedHeight` 的，所以 Qt 生出來的水平
    捲軸被切在高度外面：欄位看不到，也捲不過去。
    """

    READ_LINES = 4
    state_changed = pyqtSignal(bool, bool)      # 有沒有字沒顯示完、是不是全部展開中

    def __init__(self, rows: int, cols: int, parent=None):
        super().__init__(rows, cols, parent)
        self._base_w: List[int] = []
        self._row_h = 0
        self._clamp = 0
        self._open_rows = set()
        self._all_open = False
        self._relaying = False
        self.setWordWrap(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cellClicked.connect(self._on_cell_clicked)
        self.horizontalHeader().sectionResized.connect(self._on_section_resized)

    def set_clamp(self, lines: int):
        self._clamp = int(lines)

    def _cell_lines(self, text: str, width: int) -> int:
        """這段字在這個欄寬要幾行。跟 Qt 畫儲存格一樣的換行規則（QTextLayout）。"""
        if not text:
            return 1
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        total = 0
        for para in text.split("\n"):
            layout = QTextLayout(para, self.font())
            layout.setTextOption(opt)
            layout.beginLayout()
            n = 0
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(max(1, width))
                n += 1
            layout.endLayout()
            total += max(1, n)
        return total

    def _row_lines(self, r: int) -> int:
        most = 1
        for c in range(self.columnCount()):
            it = self.item(r, c)
            if it is not None:
                # 28：QSS 的左右 padding 24 ＋ Qt 畫文字時自己留的邊距。
                # 寧可多算一行，也不要少算一行讓最後一行被截掉。
                most = max(most, self._cell_lines(it.text(),
                                                  self.columnWidth(c) - T.sp(24) - 8))
        return most

    def relayout(self):
        """依目前欄寬重算每一列的高度與整張表的高度。"""
        if self._relaying or not self._row_h:
            return
        self._relaying = True
        try:
            self.ensurePolished()
            fm = QFontMetrics(self.font())
            # 第一行就是原本的單行列高，所以短內容的列高完全不變。
            for r in range(self.rowCount()):
                lines = self._row_lines(r)
                if self._clamp and not self._is_open(r):
                    lines = min(lines, self._clamp)
                h = self._row_h + (lines - 1) * fm.lineSpacing()
                if self.rowHeight(r) != h:
                    self.setRowHeight(r, h)
            fit_table_height(self, self._row_h)
        finally:
            self._relaying = False
        self.refresh_state()

    def _is_open(self, r: int) -> bool:
        return self._all_open or r in self._open_rows

    def _clipped_rows(self) -> list:
        if not self._clamp:
            return []
        return [r for r in range(self.rowCount()) if self._row_lines(r) > self._clamp]

    def refresh_state(self):
        clipped = self._clipped_rows()
        hidden = any(not self._is_open(r) for r in clipped)
        self.viewport().setCursor(Qt.PointingHandCursor if clipped else Qt.ArrowCursor)
        self.state_changed.emit(hidden, bool(clipped) and not hidden)

    def _on_cell_clicked(self, row: int, _col: int):
        if row not in self._clipped_rows():
            return
        if self._is_open(row):
            self._open_rows.discard(row)
            if self._all_open:
                self._all_open = False
                self._open_rows = set(self._clipped_rows()) - {row}
        else:
            self._open_rows.add(row)
        self.relayout()

    def toggle_all(self):
        clipped = self._clipped_rows()
        opening = any(not self._is_open(r) for r in clipped)
        self._all_open = opening
        self._open_rows = set()
        self.relayout()

    def _on_section_resized(self, *_a):
        self.relayout()

    def showEvent(self, e):
        # 建構當下還沒 polish，字型量到的跟實際畫的不一樣（§8）。
        super().showEvent(e)
        self.relayout()

    def set_base_widths(self, widths):
        """依內容算出來的理想寬度。放得下就照用，放不下才按比例收。"""
        self._base_w = [int(w) for w in widths]
        self.refit()

    def set_row_height(self, rh: int):
        self._row_h = int(rh)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.refit()

    def refit(self):
        avail = self.viewport().width()
        if self._base_w and avail > 0:
            floor = self.horizontalHeader().minimumSectionSize()
            widths = list(self._base_w)
            room = sum(max(0, w - floor) for w in widths)
            over = sum(widths) - avail
            if over > 0 and room > 0:
                take, used, last = min(over, room), 0, len(widths) - 1
                for i, w in enumerate(widths):
                    part = (take - used) if i == last else                         max(0, w - floor) * take // room
                    used += part
                    widths[i] = w - part
            for c, w in enumerate(widths[:self.columnCount()]):
                if self.columnWidth(c) != w:
                    self.setColumnWidth(c, w)
        if self._row_h:
            self.relayout()


def fit_table_height(tb: QTableWidget, rh: int):
    """表格的固定高度。**橫向捲軸出現時要把它的高度算進來。**

    不算的話捲軸會被切在固定高度外面 —— 欄位被裁掉了，使用者卻沒有
    任何辦法捲過去看（2026-09-23 實測，需求清單與 User Roles 都中）。
    """
    head_h = tb.horizontalHeader().sizeHint().height() + 2
    # 列高不再一樣，要加實際值。也不再設上限：表格裡面再捲一層，
    # 使用者在同一頁要處理兩種捲動，最後一列也很容易被看漏。
    h = head_h + (sum(tb.rowHeight(r) for r in range(tb.rowCount())) or rh)
    if sum(tb.columnWidth(c) for c in range(tb.columnCount()))             > tb.viewport().width():
        h += tb.horizontalScrollBar().sizeHint().height()
    if tb.height() != h:
        tb.setFixedHeight(h)


class RequirementTable(QFrame):
    row_activated = pyqtSignal(str)
    focused = pyqtSignal(object)
    changed = pyqtSignal()

    COLS = ["ID", "REQUIREMENT", "PRIORITY", "EXPECTED", "SOURCE"]
    # (欄索引, 基準寬度)。REQUIREMENT（索引 1）是 Stretch，吃掉剩下的。
    # ID 欄要放得下 `REQ-01` 加上 QSS 的 item padding（左右各 12px）——
    # 70px 會被截成 `RE…`，而那是這份文件的識別碼，截不得。
    # EXPECTED 從 78 加寬到 150：官方 template 那一格要的是「日期**與理由**」
    # （範例 `2025/12/E，The new regulation takes effect.`），78px 連日期都快放不下。
    # 加寬的空間來自 User Roles 砍掉兩欄之後省下來的橫向預算。
    COL_W = ((0, 86), (2, 126), (3, 150), (4, 104))
    # 視窗變窄時每一欄最少留多少。**ID 不在裡面 —— 它一格都不讓**，
    # `REQ-01` 被截成 `RE…` 就等於這份文件的識別碼不見了。
    # 其餘兩欄的下限是「內容還看得懂」的寬度：優先級要放得下下拉
    # （`PriorityEditor` 的最小寬 76 ＋ QSS 的左右各 12）、完成日要放得下
    # 一個日期（放不下的理由在 tooltip 裡）。
    #
    # **SOURCE 不在這裡，它的寬度是量出來的**（`_source_w()`，2026-10-20
    # 使用者回報「Extracted 右邊被吃掉，150% 只剩 Extracte」）。舊版寫死
    # 104／下限 88，而 pill 實際要 80 ＋ 儲存格 padding 24 ＝ 104 —— 再加上
    # 外層容器多留的左右 8px，100% 就差 17px；150% 被壓到下限時差 40px。
    # pill 是一個標籤不是一段文字，截掉一個字母就讀不出它是什麼，所以一格都不讓。
    COL_MIN = {2: 104, 3: 80}
    # REQUIREMENT 欄的下限。2026-09-23 實測：它是唯一會縮的欄，於是視窗
    # 拉到 1200 時它只剩 **68px**（標題與摘要各剩兩三個字），再窄一點整張
    # 表就被裁掉右半邊 —— 而那才是使用者真正要讀的一欄。
    REQ_MIN = 240

    def __init__(self, doc: URDDocument, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tb = QTableWidget(len(doc.requirements), len(self.COLS))
        self.tb.setHorizontalHeaderLabels(self.COLS)
        self.tb.verticalHeader().setVisible(False)
        # **EXPECTED 那一欄要可以就地打。** 提示詞明文禁止 AI 推測完成日
        # （§3.3），所以那一格永遠是空的，而它是使用者一定會填的東西 ——
        # 為了填一個日期還要跳到 Requirement Detail 是多餘的。
        # 其餘欄位維持唯讀：ID 是對外溝通的鍵不能改，
        # 需求內容統一在 Requirement Detail 編輯（一個東西一個編輯的地方）。
        self.tb.setEditTriggers(QAbstractItemView.DoubleClicked
                                | QAbstractItemView.EditKeyPressed)
        self.tb.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tb.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tb.setAlternatingRowColors(True)
        self.tb.setStyleSheet(
            "QTableWidget { alternate-background-color:%s; border:none; }" % T.SURFACE_ALT)
        h = self.tb.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Fixed)
        # **REQUIREMENT 欄不用 Stretch。** Stretch 的規則是「把剩下的空間
        # 給我」，而空間不夠時它會一路縮到 `minimumSectionSize`（24px），
        # 固定欄則一格都不讓 —— 結果就是最重要的一欄先消失。改成自己算
        # （`_fit_columns`）：先收固定欄，收到下限才讓表格自己捲。
        h.setSectionResizeMode(1, QHeaderView.Interactive)
        for c in (2, 3, 4):
            h.setSectionResizeMode(c, QHeaderView.Fixed)
        # 表格現在與其他章節同寬（不再全寬溢出），四個固定欄因此收窄 ——
        # 不收的話它們會吃掉 426px，需求描述欄只剩三百出頭。
        # 三種來源標籤裡最寬的那一顆（英文常數，不跟介面語系走）。
        # 縮放一變整個視窗會重建，所以在這裡量一次就夠。
        self._src_pill_w = max(Pill.source(k).minimumWidth() for k in T.SOURCE_COLORS)
        for c, wpx in self.COL_W:
            self.tb.setColumnWidth(c, T.sp(wpx))
        self.tb.setFrameShape(QFrame.NoFrame)
        self.tb.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # EXPECTED 那一格很窄，但內容可能是「日期＋一句理由」：
        # 編輯器蓋過格子，打字的時候才看得到全部。
        self.tb.setItemDelegateForColumn(3, CellEditDelegate(
            self.tb, min_w=T.sp(280), min_h=T.sp(120)))
        self._fill()
        self._fit_columns()
        self._apply_row_heights()
        self.tb.itemSelectionChanged.connect(self._on_sel)
        self.tb.itemChanged.connect(self._on_item_changed)
        self.tb.cellDoubleClicked.connect(self._on_double_click)
        self.tb.viewport().setCursor(Qt.PointingHandCursor)
        lay.addWidget(self.tb)

    def _fill(self):
        # 填表期間 itemChanged 會被大量觸發，那不是使用者的編輯。
        self._filling = True
        self.tb.setRowCount(len(self.doc.requirements))
        for r, req in enumerate(self.doc.requirements):
            rid = QTableWidgetItem(req.id)
            rid.setForeground(QColor(T.PRIMARY))
            # 識別碼是這份文件對外溝通的鍵，改掉會讓所有引用它的地方對不上。
            rid.setFlags(rid.flags() & ~Qt.ItemIsEditable)
            self.tb.setItem(r, 0, rid)
            self.tb.setCellWidget(r, 1, self._req_cell(req))
            self.tb.setCellWidget(r, 2, self._priority_cell(req))
            exp = QTableWidgetItem(req.expected_completion_date or "")
            if not req.expected_completion_date:
                exp.setForeground(QColor(T.TEXT_3))
            # 內容可能是一句話（日期＋理由），欄寬放不下時 Qt 會截斷 ——
            # 所以有值就把全文放進 tooltip，沒值才顯示填寫說明。
            exp.setToolTip(req.expected_completion_date or
                           tr("雙擊填寫預計完成日與理由，例如「2025/12/E，"
                              "新法規上路」。AI 不會推測日期，沒有就留空"))
            self.tb.setItem(r, 3, exp)
            self.tb.setCellWidget(r, 4, self._wrap(Pill.source(req.source)))
            self.tb.setRowHeight(r, self._row_height(r))
        self._filling = False

    # 清單是「總表」不是「文件」：標題一行、描述兩行，完整內容在
    # Requirement Detail（§3.3）。行數固定，列高才算得出來。
    TITLE_LINES = 1
    DESC_LINES = 2

    def showEvent(self, e):
        """列高在**顯示之後**再算一次。

        建構當下 widget 還沒 polish，`self.font()` 量出來的行高比實際小
        （實測差 6px），照那個值設列高就會裁掉最後一行的下半截 ——
        又是一個不拋錯的失敗。列高只跟字型與行數有關、與欄寬無關，
        所以重算是決定性的，不會來回抖動。
        """
        super().showEvent(e)
        self._fit_columns()
        self._apply_row_heights()

    def resizeEvent(self, e):
        """欄寬跟著視窗走。**拖拉視窗時這一段才是使用者看得到的東西。**"""
        super().resizeEvent(e)
        self._fit_columns()
        self._apply_row_heights()

    def _fit_columns(self):
        """把可用寬度分給五欄。優先序：ID > REQUIREMENT > 其餘三欄。

        2026-09-23 拖拉視窗時實測的症狀（1920 正常、1100 壞掉）：
        REQUIREMENT 一路被壓到 68px，而 PRIORITY / EXPECTED / SOURCE
        三欄合計 380px 一格都不讓；再窄就整張表被裁掉右半邊，
        而且**看不到水平捲軸** —— 表格是固定高度的，捲軸被切在高度外面。

        所以這裡的規則是：空間夠就用基準寬度；不夠就先按比例收那三欄
        （各自有下限），REQUIREMENT 至少保住 `REQ_MIN`；連下限都放不下時
        讓表格自己橫向捲動，捲軸的高度由 `_apply_row_heights()` 補進去。
        """
        avail = self.tb.viewport().width()
        if avail <= 0:
            return
        full = {c: T.sp(w) for c, w in self.COL_W}
        full[4] = max(full[4], self._source_w())
        want = sum(full.values()) + T.sp(self.REQ_MIN)
        widths = dict(full)
        if avail < want:
            flex = [(c, full[c], T.sp(self.COL_MIN[c])) for c in sorted(self.COL_MIN)]
            room = sum(f - m for _c, f, m in flex)
            take = min(want - avail, room)
            used = 0
            for i, (c, f, m) in enumerate(flex):
                part = (take - used) if i == len(flex) - 1 else (f - m) * take // room
                used += part
                widths[c] = f - part
        widths[1] = max(T.sp(self.REQ_MIN),
                        avail - sum(widths[c] for c in (0, 2, 3, 4)))
        for c, w in widths.items():
            if self.tb.columnWidth(c) != w:
                self.tb.setColumnWidth(c, w)

    def _apply_row_heights(self):
        total = self.tb.horizontalHeader().height() + 2
        # 連欄寬的下限都放不下時表格會自己橫向捲動，而它是固定高度的 ——
        # 不把捲軸的高度加進來，捲軸就被切在高度外面：欄位被裁掉了，
        # 使用者卻連捲過去看的辦法都沒有（2026-09-23 實測）。
        if sum(self.tb.columnWidth(c) for c in range(self.tb.columnCount()))                 > self.tb.viewport().width():
            total += self.tb.horizontalScrollBar().sizeHint().height()
        for r in range(self.tb.rowCount()):
            h = self._row_height(r)
            if self.tb.rowHeight(r) != h:
                self.tb.setRowHeight(r, h)
            total += h
        if self.tb.height() != total:
            self.tb.setFixedHeight(total)
            # 高度一改就讓卡片同步。交給 Qt 排程的話要等到下一次版面更新，
            # 第一次進這一節時，卡片比表格矮的那段時間最後一列會被切掉。
            self.layout().activate()
            self.updateGeometry()

    def _cell_font(self, px: int, bold: bool = False) -> QFont:
        f = QFont(self.font())
        f.setPixelSize(px)
        f.setBold(bold)
        return f

    def _row_height(self, row: int) -> int:
        """這一列需要多高。**問 cell widget，不要自己重算字型度量。**

        `ClampedLabel` 的高度是固定的（它自己用 `heightForWidth` 量過），
        所以 cell widget 的 `sizeHint()` 就是精確值：margins ＋ 各子項的
        固定高 ＋ spacing。在表格裡再算一次等於有兩份真相，
        而兩份真相遲早會不一致 —— 實測就差了 6px，第二行被切掉。
        """
        cw = self.tb.cellWidget(row, 1)
        if cw is None:
            return T.sp(64)
        # **列高不等於 cell widget 的高度。** 全域 QSS 的
        # `QTableWidget::item { padding: 9px 12px }` 會把 cell widget 的
        # 矩形縮掉上下各 9px —— 實測列高 76 時 widget 只有 56，
        # 裡面的標籤因此被壓扁、最後一行被切掉（不拋錯）。
        # 差額直接量出來加回去，不要寫死 padding 的數字：QSS 一改就會不同步。
        overhead = (self.tb.rowHeight(row) - cw.height()) if cw.height() else T.sp(20)
        return max(T.sp(56), cw.sizeHint().height() + max(0, overhead))

    def _priority_cell(self, req: Requirement) -> QWidget:
        """優先級欄。唯讀時是 Pill，點一下才變下拉（§6.2）。

        改完就地寫回 requirement 並標記為人工編輯 —— 使用者動過的欄位不該
        再顯示成 AI 草稿，否則下次審核時分不出哪些已經確認過。
        """
        ed = PriorityEditor(req.priority,
                            lang=getattr(getattr(self.doc, "meta", None),
                                         "output_lang", "") or "")
        # **只補 rank，不要動 label。** rank 是純衍生值，補它沒有語意變化；
        # 但把 "Must Have" 就地改寫成「必要」是在改使用者的資料，而且發生在
        # 繪製路徑上、沒有 emit changed —— 使用者只是「看」一眼需求清單，
        # 文件內容就變了，存不存檔全看他有沒有因為別的原因存檔。
        if not req.priority_rank:
            req.priority_rank = ed.rank()

        def _on(label: str, rank: int, r=req):
            self.doc.remember("req:" + r.id)
            r.priority, r.priority_rank = label, rank
            r.status = ST_EDITED
            self.doc.settle("req:" + r.id)
            self.changed.emit()

        ed.changed.connect(_on)
        return ed

    def _req_cell(self, req: Requirement) -> QWidget:
        # 改為實例方法才能查補充則數。靜態方法看不到 self.doc，
        # 而使用者需要在清單上就看出哪幾條有人工補充，不必逐張點開。
        w = QWidget(); w.setStyleSheet(T.with_tip("background:transparent;"))
        l = QVBoxLayout(w)
        l.setContentsMargins(T.S3, T.S2, T.S3, T.S2)
        l.setSpacing(2)
        # 標題一行、描述兩行，超過就截斷加 `…`，全文在 tooltip 與需求細節。
        # 這是列高能被算出來的前提 —— 不限制行數的話，欄寬一變（縮放、
        # 收合側欄）文字就會被固定列高裁掉，而且不會拋錯（§8）。
        # **字級要同時寫進 QFont 與 QSS。** ClampedLabel 是拿 `self.font()`
        # 去排版的，而 QSS 的 font-size 不一定反映在 QFont 上 —— 只寫 QSS
        # 的話量到的行高與畫出來的不一致，最後一行又會被裁掉（§8 踩過的雷）。
        t = ClampedLabel(req.item, lines=self.TITLE_LINES)
        t.setFont(self._cell_font(T.FS_MD, bold=True))
        t.setStyleSheet(T.with_tip("font-size:%dpx; font-weight:600; color:%s; background:transparent;"
                        % (T.FS_MD, T.TEXT)))
        d = ClampedLabel(req.description, lines=self.DESC_LINES)
        d.setFont(self._cell_font(T.FS_SM))
        d.setStyleSheet(T.with_tip("font-size:%dpx; color:%s; background:transparent;"
                        % (T.FS_SM, T.TEXT_2)))
        l.addWidget(t); l.addWidget(d)
        # 標記列：「未經訪談確認」與「N 則補充」。前者跟 RequirementDetailCard
        # 同一個判定 —— 以前只有點進細節才看得到，而審 20 條需求的人是在
        # 清單上決定先看哪一條的。**不放 SOURCE 欄**：那欄 104px，這幾個字
        # 放不下，被裁掉不會拋錯。列高是從這個 widget 的 sizeHint 算的，
        # 多一列 pill 會自己長高（`_apply_row_heights`）。
        tags = []
        if self.doc.is_document_only(req.evidence):
            warn = Pill(tr("未經訪談確認"), T.INDIGO, T.INDIGO_SOFT)
            warn.setToolTip(tr("這條需求的佐證全部來自參考文件，沒有任何訪談佐證。"
                               "文件記載的是現況，不等於有人提出的需求，請務必向使用者確認。"))
            tags.append(warn)
        cnt = self.doc.note_count("req:%s" % req.id)
        if cnt:
            tags.append(Pill.plain(tr("%d 則補充") % cnt))
        if tags:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(T.S1)
            for p in tags:
                row.addWidget(p, 0, Qt.AlignLeft)
            row.addStretch(1)
            l.addLayout(row)
        return w

    def _source_w(self) -> int:
        """SOURCE 欄要多寬：最寬的來源 pill ＋ 儲存格的 padding。

        padding **量出來**，不寫死：全域 QSS 的 `QTableWidget::item` padding
        會把 cell widget 縮掉左右各一段（與 `_row_height()` 量上下的差額同理），
        QSS 一改寫死的數字就不同步。還沒排版時退回目前的 12 ＋ 12。"""
        cw = self.tb.cellWidget(0, 4) if self.tb.rowCount() else None
        pad = (self.tb.columnWidth(4) - cw.width()) if cw is not None and cw.width() > 0 else 24
        return self._src_pill_w + max(0, pad)

    @staticmethod
    def _wrap(w: QWidget) -> QWidget:
        holder = QWidget(); holder.setStyleSheet(T.with_tip("background:transparent;"))
        w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        l = QHBoxLayout(holder)
        # 左右不再留邊距：儲存格的 QSS padding 已經留了 12px，再加一層就是
        # 重複留白 —— 而且正是它讓 pill 在 100% 就放不下（2026-10-20）。
        l.setContentsMargins(0, 0, 0, 0)
        l.addWidget(w, 0, Qt.AlignVCenter)
        l.addStretch(1)
        return holder

    def _on_double_click(self, row: int, col: int):
        """雙擊：日期欄就地編輯，其餘跳到 Requirement Detail。

        **跳轉必須延後送出。** 接收端會 `show_section()` 重建整個章節，
        而那會把「正在處理這個滑鼠事件的表格」砍掉 —— 控制權回到 Qt 手上時
        底層 C++ 物件已經不存在，整個程式當場結束。這與流程圖 `NodeItem`
        （§7.1）、優先級下拉（§8）是同一類問題，只是這次藏在「雙擊」裡。
        實測會直接 crash，而且不留任何訊息。

        日期欄不跳轉：那一格是**唯一可以就地編輯**的，跳走等於編不到
        （2026-09-03 使用者回報「requirement list 還是都不能編輯」）。
        """
        if not (0 <= row < len(self.doc.requirements)):
            return
        if col == 3:
            return                    # 讓 QTableWidget 自己進入編輯狀態
        rid = self.doc.requirements[row].id
        QTimer.singleShot(0, lambda: self.row_activated.emit(rid))

    def _on_item_changed(self, item):
        """就地編輯完成日之後寫回 model。

        只認 EXPECTED 那一欄：其餘欄位不是唯讀就是 cell widget，
        真的收到別欄的事件代表有人改了 edit trigger 卻沒改這裡。
        """
        if item.column() != 3 or self._filling:
            return
        r = item.row()
        if not (0 <= r < len(self.doc.requirements)):
            return
        req = self.doc.requirements[r]
        text = item.text().strip()
        if text == (req.expected_completion_date or ""):
            return
        self.doc.remember("req:" + req.id)
        req.expected_completion_date = text
        req.status = ST_EDITED
        self.doc.settle("req:" + req.id)
        self.changed.emit()

    def _on_sel(self):
        rows = self.tb.selectionModel().selectedRows()
        if rows:
            req = self.doc.requirements[rows[0].row()]
            self.focused.emit(req.evidence)


def _drop_layout(lay):
    """遞迴清空一個 layout。

    切換版面時一律 `setParent(None)` 而不是只用 `deleteLater()`：
    後者要等事件迴圈，中間會出現疊字（鐵則 11）。
    """
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().setParent(None)
        elif it.layout():
            _drop_layout(it.layout())


def _pager_cursor(*buttons):
    """分頁器按鈕的游標要跟著啟用狀態走。

    `RequirementDetailCard` 自己是 `PointingHandCursor`（「點卡片看佐證」
    的提示），而**游標會被子 widget 繼承** —— 停用的「下一筆」滑過去仍然
    是一隻手，那是在說「這裡可以點」。QSS 的顏色已經講了一半，
    游標是另一半：兩個訊號要一致，不然使用者只會相信比較樂觀的那個。
    """
    for b in buttons:
        b.setCursor(Qt.PointingHandCursor if b.isEnabled() else Qt.ArrowCursor)


def _pri_display(value: str, doc) -> str:
    """優先級的顯示文字，跟著**文件語言**走（與匯出同一個規則）。

    `doc` 可以是 None —— 需求卡片有「不帶 doc」的建構路徑（驗收工具就這樣用），
    那時候退回正式 label 即可，不要讓一顆 pill 把整張卡片炸掉。
    """
    from core import priority as _pri
    lang = getattr(getattr(doc, "meta", None), "output_lang", "") or ""
    return _pri.display(value, lang)


class RequirementDetailCard(QFrame):
    focused = pyqtSignal(object)
    changed = pyqtSignal()
    jump_requested = pyqtSignal(str)      # 目標 Requirement.id

    # 可編輯的欄位。順序就是畫面上的順序（誰做 -> 前提 -> 主流程 -> 例外
    # -> 驗收 -> 資料 -> 相依），`ordered` 只影響前面的編號樣式。
    LIST_FIELDS = (
        # 顯示名稱用 Role：使用者說 Actor 不直觀（2026-09-02）。
        # **資料欄位名 `actors` 不動** —— 改了舊的 .urdproj 就讀不回來。
        ("Role", "roles", False, False),
        ("Preconditions", "preconditions", False, False),
        ("Main Flow", "main_flow", True, False),
        ("Exception Flow", "exception_flow", False, False),
        ("Acceptance Criteria", "acceptance_criteria", False, False),
        ("Data Fields", "data_fields", False, True),
        ("Dependencies", "dependencies", False, True),
    )

    def __init__(self, req: Requirement, req_ids: list = None, index: int = 0,
                 parent=None, doc=None):
        super().__init__(parent)
        self.req = req
        # 供「未經訪談確認」判定用（見 _build_head）。沒給的話（例如舊的
        # 呼叫端或測試）就不畫這個警示，不強制要求呼叫端一定要傳。
        self.doc = doc
        # 這條需求在整份文件裡的位置——用來畫「上一筆／下一筆」。
        # 沒給的話（例如舊的呼叫端或測試）就當成只有自己這一條，不畫分頁器。
        self.req_ids = list(req_ids) if req_ids else [req.id]
        self.index = index
        self.editing = False
        self._touched = req.status == ST_EDITED
        self.setObjectName("Card")
        # 同 FieldCard：坐在白紙上，所以不畫自己的白底與外框，
        # 只用一條細分隔線把一條需求與下一條分開。
        # hover 游標與底色同 FieldCard——「點卡片看佐證」是同一個手勢，
        # 兩種卡片不該一種有提示、一種沒有。
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QFrame#Card { background: transparent; border: none;"
            " border-bottom: 1px solid %s; border-radius: 0px; }"
            "QFrame#Card:hover { background: %s; }"
            "QFrame#Card QLabel { background: transparent; border: none; }"
            % (T.DIVIDER, T.GREY_SOFT))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S3)

        head = QHBoxLayout(); head.setSpacing(T.S2)
        rid = QLabel(req.id)
        rid.setStyleSheet("font-family:%s; font-size:%dpx; font-weight:700; color:%s;"
                          % (T.FONT_MONO, T.FS_SM, T.PRIMARY))
        title = QLabel(req.item)
        # **一定要 wordWrap。** 不換行的 QLabel 最小寬度就是整串文字的寬度，
        # 這一列（ID + 標題 + 兩個 pill）於是把整張卡片的 minimumWidth 撐到
        # 712px；縮放 1.5 時超過 viewport，整個 URD 分頁多出一條水平捲軸，
        # 而且置中的閱讀欄會因此位移 —— 換章節時看起來像版面在抖。
        # 標題是內容不是 chrome，所以換行而不是截斷（截斷要用 ElidedLabel）。
        title.setWordWrap(True)
        title.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_LG, T.TEXT))
        self.lb_title = title
        head.addWidget(rid); head.addWidget(title, 1)
        head.addWidget(Pill.priority(
            _pri_display(req.priority, self.doc)))
        head.addWidget(Pill.source(req.source))
        # 同 FieldCard（§11.5）：這條需求的佐證若全部來自參考文件、沒有任何
        # 訪談佐證，必須在畫面上講出來——文件記載的是現況，不代表有人
        # 提出過這個需求。以前只有 `confirmation_needed_stats()` 在背地裡
        # 把這種需求算進「該複核」的統計，工作台畫面上完全看不出來是
        # 哪一條（2026-09-04 補上，FieldCard 早就有、這裡漏接）。
        if self.doc is not None and self.doc.is_document_only(req.evidence):
            warn = Pill(tr("未經訪談確認"), T.INDIGO, T.INDIGO_SOFT)
            warn.setToolTip(tr("這條需求的佐證全部來自參考文件，沒有任何訪談佐證。"
                               "文件記載的是現況，不等於有人提出的需求，請務必向使用者確認。"))
            head.addWidget(warn)
        lay.addLayout(head)
        # 上一筆／下一筆：審一份有 20 條需求的文件時，唯一的移動方式以前是
        # 「捲回清單、再雙擊下一列」。這裡直接借用使用者已經在 Section 分頁器
        # 學過的同一個手勢（見 URDTab._pager()），不必重新學一套導覽方式。
        if len(self.req_ids) > 1:
            lay.addWidget(self._build_pager())
        lay.addWidget(hline())

        # 內容放進一個可重建的容器：切換編輯模式時整段重畫，
        # 與 FieldCard 的 `body_holder` 同一個做法。
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(T.S3)
        lay.addLayout(self.body)
        self._lay = lay
        self._build_body()
        self._build_foot()

    # -- pager -----------------------------------------------------------
    def _build_pager(self) -> QWidget:
        """跟 `URDTab._pager()` 同一個視覺語言，只是移動的單位換成需求。

        **兩顆按鈕永遠都接訊號**，即使目前就在第一筆／最後一筆——
        `setEnabled(False)` 已經擋掉了實際點擊，這裡只是不留一顆
        「看起來能按、其實沒接線」的按鈕（鐵則：寧可少做一個功能，
        不要多做一個沒接線的功能）。目標索引夾在合法範圍內，
        真的被點到時（理論上不會，因為已停用）也不會索引越界。
        """
        n = len(self.req_ids)
        w = QWidget(); w.setStyleSheet(T.with_tip("background:transparent;"))
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T.S2)
        row.addStretch(1)
        pos = QLabel(tr("需求 %d / %d") % (self.index + 1, n))
        pos.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
        prev_btn = QPushButton(tr("◀ 上一筆"))
        prev_btn.setObjectName("Pill")
        prev_btn.setEnabled(self.index > 0)
        nxt_btn = QPushButton(tr("下一筆 ▶"))
        nxt_btn.setObjectName("Pill")
        nxt_btn.setEnabled(self.index < n - 1)
        prev_btn.clicked.connect(
            lambda: self.jump_requested.emit(self.req_ids[max(0, self.index - 1)]))
        nxt_btn.clicked.connect(
            lambda: self.jump_requested.emit(self.req_ids[min(n - 1, self.index + 1)]))
        _pager_cursor(prev_btn, nxt_btn)
        row.addWidget(pos)
        row.addWidget(prev_btn)
        row.addWidget(nxt_btn)
        return w

    # -- body ----------------------------------------------------------
    def _build_body(self):
        while self.body.count():
            it = self.body.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
            elif it.layout():
                _drop_layout(it.layout())
        self._fill_body(self.body)
        # 重建之後要再接一次：可選取的 QLabel 會吃掉點擊，
        # 不轉發的話「點需求 -> 顯示佐證」在點到文字時完全失效（§8）。
        forward_text_clicks(self, lambda: self.focused.emit(self.req.evidence))

    def _fill_body(self, lay: QVBoxLayout):
        req = self.req
        # 需求的標題與一句話描述以前**沒有任何地方可以改** —— 清單是唯讀的，
        # 細節卡片也只編情境與七個清單。使用者於是完全改不了需求的名字
        # （2026-09-02 回報「requirement list 好像不能編輯?」）。
        self._sub(lay, "Item", req.item, "item")
        self._sub(lay, "Description (User Story)", req.description, "description")
        self._sub(lay, "Expected Completion Date (Date & Reason)",
                  req.expected_completion_date,
                  "expected_completion_date")
        self._sub(lay, "Scenario Description", req.scenario_description,
                  "scenario_description")
        # **單欄，不是兩欄。** 卡片跟章節標題一樣走 760 的窄欄（不然標題會
        # 看起來內縮），兩欄在那個寬度下每欄只剩 ~350px、一行 25 個全形字，
        # 低於中文的舒適區；收成一欄之後每行 45 字，跟其他章節一致。
        # 順序照閱讀順序排：誰做 -> 前提 -> 主流程 -> 例外 -> 驗收 -> 資料。
        # **單欄，不是兩欄。** 卡片跟章節標題一樣走 760 的窄欄（不然標題會
        # 看起來內縮），兩欄在那個寬度下每欄只剩 ~350px、一行 25 個全形字，
        # 低於中文的舒適區；收成一欄之後每行 45 字，跟其他章節一致。
        # 順序照閱讀順序排：誰做 -> 前提 -> 主流程 -> 例外 -> 驗收 -> 資料。
        for title, attr, ordered, inline in self.LIST_FIELDS:
            self._sub_list(lay, title, getattr(req, attr), attr,
                           ordered=ordered, inline=inline)

        # **流程圖一定要有自己的編輯入口。** 需求層級的流程圖以前完全編不了：
        # 這張卡片底下那兩顆 Confirm / Edit 從來沒有接過任何 slot，
        # 按下去什麼都不會發生也不會報錯（2026-09-02 使用者回報「流程圖不能編輯」）。
        lay.addWidget(label("FLOW", "Overline"))
        if req.flow_mermaid:
            view = flow_preview(req.flow_mermaid)
            if view is not None:
                lay.addWidget(view)
            else:
                mm = QLabel(req.flow_mermaid)
                mm.setWordWrap(True)
                mm.setTextInteractionFlags(Qt.TextSelectableByMouse)
                mm.setStyleSheet(
                    T.with_tip("background:%s; border:1px solid %s; border-radius:%dpx; padding:%dpx;"
                    "font-family:%s; font-size:%dpx; color:%s;"
                    % (T.SURFACE_ALT, T.DIVIDER, T.R_INPUT, T.S3,
                       T.FONT_MONO, T.FS_SM, T.TEXT_2)))
                lay.addWidget(mm)
        else:
            e = QLabel(tr("這條需求還沒有流程圖"))
            e.setStyleSheet("color:%s; font-style:italic; font-size:%dpx;"
                            % (T.TEXT_3, T.FS_SM))
            lay.addWidget(e)
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        btn_flow = QPushButton(tr("編輯流程圖") if req.flow_mermaid else tr("繪製流程圖"))
        btn_flow.setObjectName("Ghost")
        btn_flow.clicked.connect(self._edit_flow)
        row.addWidget(btn_flow)
        row.addStretch(1)
        holder = QWidget(); holder.setStyleSheet(T.with_tip("background:transparent;"))
        holder.setLayout(row)
        lay.addWidget(holder)

    # -- foot ----------------------------------------------------------
    def _build_foot(self):
        """與 FieldCard 同一套：編輯中只留一顆，確認可以退回。

        舊版這裡是 `for txt in ("Confirm", "Edit")` 建了兩顆按鈕**然後沒有
        接任何 slot** —— 點下去毫無反應也不報錯。那正是這個專案自己的鐵則
        「寧可少做一個功能，不要多做一個沒接線的功能」講的情形。
        """
        # 距離與視覺區隔的理由跟 FieldCard 一模一樣：兩顆同款灰框 Pill
        # 只隔 8px，語意卻天差地遠（見 FieldCard._build_foot 的說明）。
        foot = QHBoxLayout(); foot.setSpacing(T.S4)
        self.btn_edit = QPushButton()
        self.btn_edit.setObjectName("Link")      # 理由同 FieldCard._build_foot
        self.btn_edit.setCursor(Qt.PointingHandCursor)
        self.btn_edit.clicked.connect(self._toggle_edit)
        self.btn_confirm = QPushButton()
        self.btn_confirm.setObjectName("Pill")
        self.btn_confirm.setCheckable(True)
        self.btn_confirm.clicked.connect(self._toggle_confirm)
        self.lb_status = QLabel("")
        self.btn_revert = _revert_button(self._revert)
        foot.addWidget(self.btn_edit)
        foot.addWidget(self.btn_confirm)
        foot.addWidget(self.btn_revert)
        foot.addWidget(self.lb_status)
        foot.addStretch(1)
        ev = QLabel(tr("%d 則佐證") % len(self.req.evidence))
        ev.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        foot.addWidget(ev)
        self._lay.addLayout(foot)
        self._refresh_foot()

    def _refresh_foot(self):
        confirmed = self.req.status == ST_CONFIRMED
        self.btn_edit.setText(tr("完成編輯") if self.editing else tr("編輯"))
        self.btn_confirm.setVisible(not self.editing)
        self.btn_confirm.setChecked(confirmed)
        self.btn_confirm.setText(tr("取消確認") if confirmed else tr("標為已確認"))
        self.btn_confirm.setToolTip(
            tr("這條需求我看過了，內容沒問題。按錯了可以再按一次退回。"))
        # 同 FieldCard：只在 inferred 且未確認時給琥珀色提醒，沿用既有的
        # 「琥珀 = 請多看一眼」語意，不是額外發明一種顏色。
        if not confirmed and self.req.source == "inferred":
            self.btn_confirm.setStyleSheet(
                "QPushButton { border:1px solid %s; background:%s; color:%s; font-weight:600; }"
                "QPushButton:hover { background:%s; }"
                % (T.AMBER_ACCENT, T.AMBER_SOFT, T.AMBER, T.AMBER_SOFT))
        else:
            self.btn_confirm.setStyleSheet("")
        self.lb_status.setText(tr("已確認") if confirmed
                               else (tr("已編輯") if self.req.status == ST_EDITED else ""))
        self.lb_status.setStyleSheet(
            "color:%s; font-size:%dpx;"
            % (T.GREEN if confirmed else T.AMBER, T.FS_XS))
        self.btn_revert.setVisible(
            not self.editing and self.doc is not None and self.doc.can_revert(self._key))

    @property
    def _key(self) -> str:
        return "req:" + self.req.id

    # -- actions -------------------------------------------------------
    def _mark_edited(self):
        self._touched = True
        if self.req.status != ST_EDITED:
            self.req.status = ST_EDITED
        if self.doc is not None:
            self.doc.settle(self._key)
            self._touched = self.req.status == ST_EDITED
        self.changed.emit()

    def _toggle_edit(self):
        self.editing = not self.editing
        if self.doc is not None:
            if self.editing:
                self.doc.remember(self._key)     # 開始改之前記下 AI 的版本
            else:
                self.doc.settle(self._key)
                self._touched = self.req.status == ST_EDITED
        self._build_body()
        self._refresh_foot()
        if not self.editing:
            self.changed.emit()

    def _revert(self):
        """Revert：回到 AI 的版本（標題、描述、清單、流程圖、優先級、日期一起）。
        只改這張卡片自己，不重建章節（鐵則 14）。"""
        if self.doc is None or not self.doc.revert(self._key):
            return
        self._touched = self.req.status == ST_EDITED
        self.lb_title.setText(self.req.item)
        self._build_body()
        self._refresh_foot()
        self.changed.emit()
        toast(self, tr("已還原成 AI 整理的版本"))

    def _toggle_confirm(self):
        if self.req.status == ST_CONFIRMED:
            self.req.status = ST_EDITED if self._touched else ST_AI_DRAFT
        else:
            self.req.status = ST_CONFIRMED
        self._refresh_foot()
        self.changed.emit()

    def _edit_flow(self):
        from .widgets.flow_editor import edit_flow
        out = edit_flow(str(self.req.flow_mermaid or ""),
                        title="%s — %s" % (self.req.id, self.req.item),
                        parent=self.window())
        if out is None:                      # 取消：一個字都不能動
            return
        if self.doc is not None:
            self.doc.remember(self._key)
        self.req.flow_mermaid = out
        self._mark_edited()
        self._build_body()
        self._refresh_foot()

    def _sub(self, lay: QVBoxLayout, title: str, text: str, attr: str = ""):
        lay.addWidget(label(title.upper(), "Overline"))
        if self.editing and attr:
            # 單行的欄位不要給五行的框：那會讓「這一格要打一段話」的暗示
            # 完全錯掉，也把卡片撐得很長。
            short = attr in ("item", "description", "expected_completion_date")
            ed = edit_box(str(text or ""), rows=1 if short else 5,
                          min_rows=1 if short else None)
            ed.textChanged.connect(
                lambda: (setattr(self.req, attr, ed.toPlainText()), self._mark_edited()))
            lay.addWidget(ed)
            return
        if text:
            lay.addWidget(body_text(text))
        else:
            e = QLabel(tr("未取得"))
            e.setStyleSheet("color:%s; font-style:italic;" % T.TEXT_3)
            lay.addWidget(e)

    def _sub_list(self, lay: QVBoxLayout, title: str, items, attr: str = "",
                  ordered=False, inline=False):
        # Overline 標題與它底下的內容屬於同一組，用外層 S3 會讓標題離自己的
        # 內容跟離上一組一樣遠。負的 spacing 不能用，所以標題自己往下貼。
        head = label(title.upper(), "Overline")
        head.setContentsMargins(0, T.S1, 0, 0)
        lay.addWidget(head)
        if self.editing and attr:
            # 一行一項，與 FieldCard 的 list 編輯器完全一致 —— 使用者只要
            # 學一次「清單就是一行一個」，不必記兩套規則。
            ed = edit_box("\n".join(str(x) for x in (items or [])),
                          rows=len(items or []) + 1)
            ed.textChanged.connect(lambda: (
                setattr(self.req, attr,
                        [l.strip() for l in ed.toPlainText().splitlines() if l.strip()]),
                self._mark_edited()))
            lay.addWidget(ed)
            return
        if not items:
            e = QLabel(tr("未取得"))
            e.setStyleSheet("color:%s; font-style:italic; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
            lay.addWidget(e)
            return
        if inline:
            w = QLabel("　·　".join(str(x) for x in items))
            w.setWordWrap(True)
            w.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_SM))
            lay.addWidget(w)
            return
        # 每個區塊包一層容器：**群組內緊（S1）、群組間鬆（外層的 S3）**。
        # 直接把每一列加進卡片的主 layout 的話，項目之間會拿到 S3=12 再加上
        # 1.65 行距 —— 單行項目的視覺間隔變成字級的 2.8 倍，清單就散掉了。
        box = QWidget(); box.setStyleSheet(T.with_tip("background:transparent;"))
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(T.S1)
        for i, x in enumerate(items, 1):
            row = QHBoxLayout(); row.setSpacing(T.S2)
            row.setContentsMargins(0, 0, 0, 0)
            mark = QLabel("%d." % i if ordered else "\u2022")
            mark.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
            mark.ensurePolished()
            mark.setFixedWidth(max(T.sp(16) if ordered else T.sp(10), mark.sizeHint().width()))
            row.addWidget(mark, 0, Qt.AlignTop)
            t = QLabel(); t.setWordWrap(True)
            t.setTextFormat(Qt.RichText)
            t.setText(rich_body(str(x), size=T.FS_MD))
            t.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row.addWidget(t, 1)
            bl.addLayout(row)
        lay.addWidget(box)

    def mouseReleaseEvent(self, e):
        self.focused.emit(self.req.evidence)
        super().mouseReleaseEvent(e)


# ==========================================================================
# Evidence panel
# ==========================================================================
class EvidencePanel(QWidget):
    goto_line = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RailRight")
        self.setFixedWidth(T.EVIDENCE_W)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S3)
        lay.addWidget(label(tr("佐證"), "Overline"))
        # **還沒選欄位時用空狀態，不是一行灰字**（2026-10-14 SaaS 對照審查）。
        # 一行灰字讀起來像「還在載入」；空狀態講清楚這裡為什麼是空的、要做
        # 什麼它才會有東西。選了欄位之後就再也不需要它，`show_evidence()` 收起。
        self.empty = EmptyState(tr("點一個欄位看佐證"), info=tr(
            "列出該欄位的逐字稿原文，點引文可跳到原文"))
        lay.addWidget(self.empty)
        self.hint = label("", "Faint")
        self.hint.setWordWrap(True)
        self.hint.setVisible(False)
        lay.addWidget(self.hint)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.holder = QWidget(); self.holder.setStyleSheet(T.with_tip("background:transparent;"))
        self.vl = QVBoxLayout(self.holder)
        self.vl.setContentsMargins(0, 0, 0, 0)
        self.vl.setSpacing(T.S3)
        self.vl.addStretch(1)
        self.area.setWidget(self.holder)
        lay.addWidget(self.area, 1)

    def set_document(self, doc, sources=None):
        """佐證的來源種類要查 doc.sources 才知道，所以面板要拿得到 doc。

        `sources` 是為了「查無此句」那一組：我們要把 AI 標註的那一行
        **原文**直接貼出來（見 show_evidence）。可以是單一逐字稿，也可以是
        `Project.docs()` 那種 `{source_id: TranscriptDoc}`。
        """
        self.doc = doc
        self.sources = as_docs(sources)

    def _bad_notice(self, n: int) -> QWidget:
        """「有 N 則引用查不到」的一行警訊，附一顆展開的按鈕。

        它是**這個欄位的品質問題**，不是一則佐證，所以長得跟佐證卡片不一樣：
        沒有卡片外框、沒有行號、沒有引文，只有一句話和一顆按鈕。
        """
        w = QFrame()
        w.setObjectName("BadEv")
        w.setStyleSheet(
            "QFrame#BadEv { background:%s; border:none; border-left:2px solid %s;"
            " border-radius:%dpx; }"
            "QFrame#BadEv QLabel { background: transparent; border: none; }"
            % (T.AMBER_SOFT, T.AMBER_ACCENT, T.R_INPUT))
        l = QVBoxLayout(w)
        l.setContentsMargins(T.S3, T.S2, T.S3, T.S2)
        l.setSpacing(T.S1)
        lb = QLabel(tr("AI 另外引用了 %d 句話，但在逐字稿裡找不到，"
                       "已不列為佐證。") % n)
        lb.setWordWrap(True)
        lb.setStyleSheet("font-size:%dpx; color:%s;" % (T.FS_XS, T.AMBER))
        l.addWidget(lb)
        btn = QPushButton(tr("查看 AI 引用了什麼"))
        btn.setObjectName("Ghost")
        btn.clicked.connect(self._show_bad)
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(btn); row.addStretch(1)
        holder = QWidget(); holder.setStyleSheet(T.with_tip("background:transparent;"))
        holder.setLayout(row)
        l.addWidget(holder)
        return w

    def _show_bad(self):
        """展開細節：AI 引用了什麼、它標的那一行原文又是什麼。

        **不刪掉這些內容** —— 那是 AI 寫出該欄位的依據，使用者有權知道
        它站不住腳。但它的位置在這裡，不在佐證清單裡。
        """
        from PyQt5.QtWidgets import QDialog, QDialogButtonBox, QScrollArea
        bad = getattr(self, "_bad", []) or []
        if not bad:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("AI 引用但查不到的句子"))
        dlg.resize(T.sp(560), T.sp(420))
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        lay.setSpacing(T.S3)
        cap = QLabel(tr("以下是 AI 宣稱引用、但比對不到逐字稿原文的句子。"
                        "它們不是佐證，只是讓你知道上面那個欄位是根據什麼寫的。"
                        "常見原因：把兩句話拼在一起、改寫成書面語、或記錯行號。"))
        cap.setWordWrap(True)
        cap.setStyleSheet("font-size:%dpx; color:%s;" % (T.FS_SM, T.TEXT_2))
        lay.addWidget(cap)
        body = QWidget(); body.setStyleSheet(T.with_tip("background:transparent;"))
        bl = QVBoxLayout(body); bl.setContentsMargins(0, 0, 0, 0); bl.setSpacing(T.S3)
        for ev in bad:
            head = QLabel(tr("AI 標註 %s") % (ev.line_ref or tr("某一行")))
            head.setStyleSheet("font-family:%s; font-size:%dpx; font-weight:700; color:%s;"
                               % (T.FONT_MONO, T.FS_XS, T.AMBER))
            bl.addWidget(head)
            q = QLabel(); q.setWordWrap(True); q.setTextFormat(Qt.RichText)
            q.setText(rich_body(ev.quote, size=T.FS_SM))
            q.setTextInteractionFlags(Qt.TextSelectableByMouse)
            bl.addWidget(q)
            real = self._line_text(ev.line_ref)
            cap2 = QLabel(tr("%s 的原文") % ev.line_ref if real
                          else tr("逐字稿裡沒有這個行號"))
            cap2.setStyleSheet("font-size:%dpx; color:%s;" % (T.FS_XS, T.TEXT_3))
            bl.addWidget(cap2)
            if real:
                orig = QLabel(); orig.setWordWrap(True); orig.setTextFormat(Qt.RichText)
                orig.setText(rich_body(real, size=T.FS_SM, color=T.TEXT_2))
                orig.setTextInteractionFlags(Qt.TextSelectableByMouse)
                orig.setStyleSheet(T.with_tip("background:%s; border-radius:%dpx; padding:%dpx;"
                                   % (T.SURFACE_ALT, T.R_INPUT, T.S2)))
                bl.addWidget(orig)
            bl.addWidget(hline())
        bl.addStretch(1)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setWidget(body)
        sc.setFrameShape(QFrame.NoFrame)
        lay.addWidget(sc, 1)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(dlg.reject)
        lay.addWidget(box)
        dlg.exec_()

    def _line_text(self, ref: str) -> str:
        """AI 標註的那一行，來源裡實際寫的是什麼。查不到就回空字串。

        **每一種來源都查得到**：行號自帶來源前綴（附件是 `D1-0042`、
        回填的追問表是 `Q1-0007`），所以先用 `resolve_source()` 找出是哪一份
        正典文字，再去那一份裡查。以前只查訪談逐字稿，於是附件的引文
        永遠貼不出原文 —— 而那正是使用者要判斷「這則引用能不能信」時
        最需要看到的東西。查不到就照實說，不要硬湊。
        """
        docs = getattr(self, "sources", None) or {}
        if not docs or not ref:
            return ""
        doc = docs.get(resolve_source("", ref))
        if doc is None:
            return ""
        try:
            line = doc.line(ref)
        except Exception:                                 # noqa: BLE001
            return ""
        return line.display() if line else ""

    def show_evidence(self, items: List[Evidence]):
        self.empty.setVisible(False)
        while self.vl.count() > 1:
            it = self.vl.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        if not items:
            self.hint.setText(tr("這個欄位沒有逐字稿佐證，內容可能為 AI 推導或人工填寫，請留意。"))
            self.hint.setVisible(True)
            return
        # **每次都要先關掉提示。** 它是上一個欄位留下來的狀態 ——
        # 不關的話，一個佐證齊全的欄位會頂著「這個欄位沒有任何站得住腳的
        # 佐證」那句話（2026-09-03 使用者回報）。這種殘留不會拋錯，
        # 只是畫面在說謊。
        self.hint.setVisible(False)
        # **這個面板只列佐證。** 對不回原文的引文不是佐證 —— 放在這裡
        # （就算加了「查無此句」的標籤、就算排到最後面）仍然是在暗示它們
        # 是同一種東西。使用者連續問了三次「既然不是證據，為什麼放在
        # 證據裡？」，那個疑問本身就是答案。
        #
        # 它們改成**欄位層級的品質警訊**：面板頂端一行字說明有幾則、
        # 按「查看」才展開細節（含 AI 標註那一行的原文）。
        good = evcheck.cited(items)
        bad = evcheck.unverified(items)
        self._bad = bad
        if bad:
            self.vl.insertWidget(self.vl.count() - 1, self._bad_notice(len(bad)))
        if not good:
            self.hint.setText(tr(
                "這個欄位沒有可用的佐證，內容可能為 AI 推導或人工填寫，請留意。")
                if not bad else tr(
                "這個欄位沒有任何站得住腳的佐證 —— AI 引用的 %d 句話都"
                "對不回逐字稿。請把上面的內容當作未經證實的推論看待。") % len(bad))
            self.hint.setVisible(True)
        for ev in good:
            ok = True
            kind = _evidence_kind(getattr(self, "doc", None), ev)
            kfg, kbg, klabel = T.EVIDENCE_KIND_COLORS.get(
                kind, T.EVIDENCE_KIND_COLORS["interview"])
            f = ClickableFrame()
            f.setObjectName("EvCard")
            # 左邊條有三種：藍＝逐字稿、靛＝參考文件、琥珀＝對不回原文。
            # 「對不回原文」優先，那是可信度問題，比來源種類更該先看到。
            bar = T.AMBER_ACCENT if not ok else kfg
            f.setStyleSheet(
                "QFrame#EvCard { background:%s; border:1px solid %s; border-left:2px solid %s;"
                "border-radius:%dpx; }"
                "QFrame#EvCard QLabel { background: transparent; border: none; }"
                % (T.SURFACE, T.BORDER, bar, T.R_INPUT))
            l = QVBoxLayout(f)
            l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
            l.setSpacing(T.S2)
            head = QHBoxLayout(); head.setSpacing(T.S2)
            # 「查無此句」那一組的行號只能說「AI 標註了它」。
            #
            # **不要寫成「AI 藉由 L0016 推論」。** 我們並不知道那是不是真的
            # 推論的依據 —— 也可能是它把兩句話拼在一起、改寫成書面語，
            # 或者連行號都記錯了。宣稱一個我們驗證不了的因果關係，
            # 正是鐵則 5 禁止的事（而且指錯行會害使用者去看一行無關的話）。
            # 也不能只寫「AI 推論」：`inferred` 在這個產品裡是 Field.source
            # 的專有值，拿來標一則 evidence 會讓兩套詞彙互相污染。
            #
            # 我們知道的只有兩件事：AI 標了這個行號、逐字稿裡找不到這句話。
            # 所以就只講這兩件，剩下的交給下面那一行原文讓使用者自己判斷。
            ref = QLabel(ev.line_ref if ok
                         else tr("AI 標註 %s") % (ev.line_ref or "某一行"))
            ref.setStyleSheet("font-family:%s; font-size:%dpx; color:%s; font-weight:700;"
                              % (T.FONT_MONO, T.FS_XS, T.AMBER if not ok else kfg))
            sp = QLabel(ev.speaker or (_source_title(getattr(self, "doc", None), ev)
                                       if kind == "document" else ""))
            sp.setStyleSheet("font-size:%dpx; color:%s;" % (T.FS_XS, T.TEXT_2))
            head.addWidget(ref); head.addWidget(sp); head.addStretch(1)
            if kind == "document":
                head.addWidget(Pill(klabel, kfg, kbg))
            l.addLayout(head)
            # 引文用 14px 而不是閱讀字級：右欄只有 330px，16px 每行剩不到
            # 20 個字，行寬過短一樣難讀。行距則照樣要有。
            q = QLabel()
            q.setWordWrap(True)
            q.setTextFormat(Qt.RichText)
            q.setText(rich_body(ev.quote, size=T.FS_MD))
            q.setTextInteractionFlags(Qt.TextSelectableByMouse)
            l.addWidget(q)
            f.clicked.connect(lambda r=ev.line_ref: self.goto_line.emit(r))
            # 引文本身是可選取的（使用者要複製原文），所以同樣會吃掉點擊。
            forward_text_clicks(f, lambda r=ev.line_ref: self.goto_line.emit(r))
            self.vl.insertWidget(self.vl.count() - 1, f)


# ==========================================================================
# Tab
# ==========================================================================
class URDTab(QWidget):
    goto_line = pyqtSignal(str)
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[URDDocument] = None
        self.current = SECTIONS[0].key
        self.narrow = None            # 目前章節的窄欄，由 _narrow() 建立
        self._req_cards = {}          # req.id -> RequirementDetailCard，供跳轉/捲動用
        lay = QVBoxLayout(self)
        # margin 收一階（16 -> 12）：省下來的是垂直，而垂直是捲動閱讀的那一軸。
        lay.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        lay.setSpacing(T.S3)

        # 統計條由 MainWindow 掛到分頁列右側（setCornerWidget），
        # **不加進這裡的 layout** —— 那正是要省掉的 70px。
        # 建構時仍給 self 當 parent，避免在沒有 MainWindow 的測試裡變成孤兒視窗。
        self.summary = SummaryBar(self)

        body = QFrame()
        self.body = body
        body.setObjectName("Card")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)

        self.outline = OutlineRail()
        self.outline.section_selected.connect(self.show_section)
        self.summary.find_requested.connect(self.open_find)
        # Ctrl+F 是所有文件工具的通用約定，使用者不必先找到那顆按鈕。
        QShortcut(QKeySequence.Find, self, activated=self.open_find)
        bl.addWidget(self.outline)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        # 捲軸永遠佔位。不這樣的話，內容短的章節（例如需求清單）沒有捲軸、
        # 內容長的有，viewport 差 10px，置中的閱讀欄就左右各位移 5px ——
        # 換章節時看起來像版面在抖。用不到的時候它是 disabled，
        # theme 的 QSS 把 disabled 狀態畫成透明，所以看不見。
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        # **外欄就是那張白紙。** 寬度只跟「側欄收了幾個」有關，與章節無關 ——
        # 它一改，置中的欄就會左右位移，換一節章節標題就跳一次（§6.9）。
        self.editor_holder, self.column, self.editor_lay = reading_column(
            T.PAPER_MAX, spacing=T.S4)
        self.column.setObjectName("Paper")
        # objectName 限定 ＋ 子項重置：不然這段樣式會外洩到底下每一個
        # QFrame 與 QLabel（§8 的第一條坑）。
        self.column.setStyleSheet(
            "QWidget#Paper { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QWidget#Paper > QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        self.editor_lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        self.scroll.setWidget(self.editor_holder)
        bl.addWidget(self.scroll, 1)

        self.evidence = EvidencePanel()
        self.evidence.goto_line.connect(self.goto_line.emit)
        bl.addWidget(self.evidence)

        # 兩個側欄的收合都是個人偏好，存在 user_dir()/config/settings.json。
        # 最後一次選到的佐證要留著：使用者收合又展開時，看到的應該是他剛剛
        # 點的那個欄位，而不是一片空白。
        self._last_ev: List[Evidence] = []
        self.summary.evidence_toggled.connect(self._set_evidence_visible)
        self.summary.outline_toggled.connect(self._set_outline_visible)
        self.summary.set_evidence_visible(
            not bool(settings.get("evidence_collapsed", False)))
        self.summary.set_outline_visible(
            not bool(settings.get("outline_collapsed", False)))
        self.evidence.setVisible(self.summary.btn_ev.isChecked())
        self.outline.setVisible(self.summary.btn_outline.isChecked())

        lay.addWidget(body, 1)

    # ------------------------------------------------------------------
    def _set_evidence_visible(self, on: bool):
        self.evidence.setVisible(bool(on))
        self._fit_side_panels()
        if on:
            self.evidence.show_evidence(self._last_ev)
        settings.set_value("evidence_collapsed", not bool(on))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_side_panels()

    def read_cap(self) -> int:
        """目前的行寬上限。**收起一側就放寬一階。**

        收起側欄是使用者明確的「我要更多空間」的手勢；1920 的螢幕上閱讀欄
        本來就卡在上限，畫面完全不回應的話，那兩顆按鈕等於沒有作用
        （使用者實際回報過這件事）。

        但也不能無條件吃滿 —— 那是 94 個全形字，正是這一輪版面工作最早
        要解決的問題。所以是階梯式而且**單調遞增**：
        兩側都開 760（45 字）、收起一側 830（52 字）、兩側都收 900（54 字）。
        """
        # **用 isHidden() 不是 isVisible()。** Qt 的 isVisible() 會受祖先影響：
        # 只要 URD 不是當前分頁，兩個側欄都會回報「看不見」，行寬就被誤判成
        # 「兩側都收起」。要問的是「這個 widget 自己有沒有被 hide」。
        hidden = (int(self.outline.isHidden()) + int(self.evidence.isHidden()))
        return min(T.READ_MAX_ROOMY, T.READ_MAX + hidden * T.READ_STEP)

    def paper_cap(self) -> int:
        """白紙的寬度。**與 `read_cap()`（文字的行寬）刻意分開。**

        紙盡量寬（灰底因此變少），文字仍然守著行寬上限，多出來的成為
        頁邊距 —— 印刷頁本來就長這樣。兩個上限都跟著側欄收合放寬。
        至少要放得下內容欄加左右內距，否則文字會貼著紙邊。
        """
        hidden = int(self.outline.isHidden()) + int(self.evidence.isHidden())
        return max(self.read_cap() + 2 * T.S5,
                   T.PAPER_MAX + hidden * T.PAPER_STEP)

    def _fit_side_panels(self):
        """寬螢幕上多出來的寬度分一半給佐證面板。

        閱讀欄有上限（那是行寬上限的意義），所以視窗一大就一定會剩空間 ——
        實測 1911px、收起章節清單時，捲動區 1555px 而白底只有 760px，
        **51% 是空的灰底**。那些空間給右欄比留白有用：佐證是 context 不是
        measure，它吃得下寬度，而 330px 的面板裡引文一行只有 20 個字。

        只分**一半**，另一半留給閱讀欄兩側的留白 —— 全部給右欄的話，
        閱讀欄會被擠到貼著左邊，看起來像沒對齊。
        """
        if not hasattr(self, "body"):
            return
        cap = self.read_cap()
        self.column.setMaximumWidth(self.paper_cap())
        if self.narrow is not None:
            self.narrow.setMaximumWidth(cap)
        if self.evidence.isHidden():
            return
        used = 0 if self.outline.isHidden() else self.outline.width()
        free = self.body.width() - used - T.EVIDENCE_W - self.paper_cap()
        extra = max(0, min(free // 2, T.EVIDENCE_W_MAX - T.EVIDENCE_W))
        want = T.EVIDENCE_W + extra
        # **視窗窄的時候反過來：讓寬度給白紙。** 1100x700（最小視窗）下
        # 兩個側欄吃掉 510px，紙就差那二十幾 px 放不下，於是整個 URD 出現
        # 水平捲軸 —— §6.9 明文禁止的那一種，而且拖拉視窗時特別明顯。
        # 基準是紙**真正需要**的最小寬度，不是 `paper_cap()`（那是上限）。
        need = self.editor_holder.minimumSizeHint().width()
        # 分隔線與間距也吃寬度，而且是常數 —— 用現在量得到的差額回推，
        # 比在這裡重數一次 layout 的邊距可靠（數錯了不會拋錯，只會少幾 px，
        # 正好就是那條水平捲軸）。
        chrome = (self.body.width() - used - self.evidence.width()
                  - self.scroll.viewport().width())
        room = self.body.width() - used - chrome - need
        if want > room:
            want = max(T.EVIDENCE_W_MIN, min(want, room))
        self.evidence.setFixedWidth(want)

    def _set_outline_visible(self, on: bool):
        """左欄收合。

        1280x800 上左欄的 250px 是**真的**吃掉閱讀寬度（那個尺寸下閱讀欄
        只有 596px，還沒碰到 760 的上限）；1920 上則完全免費。收合之後
        章節怎麼換？靠章節標題上方的「上一節／下一節」，見 `_pager()`。
        """
        self.outline.setVisible(bool(on))
        self._fit_side_panels()
        settings.set_value("outline_collapsed", not bool(on))

    def _focus_evidence(self, items):
        """欄位被點到。面板收起來時只記著，展開時才畫。"""
        self._last_ev = list(items or [])
        if self.evidence.isVisible():
            self.evidence.show_evidence(self._last_ev)

    def _goto_requirement(self, rid: str):
        """需求清單雙擊、或 RequirementDetailCard 的上一筆/下一筆——
        都要換到 Requirement Detail 章節，並直接捲到那一條需求，
        不是丟給使用者自己找。"""
        self.outline.select("req_detail")
        # `show_section()` 是同步跑完的，但**捲動要等下一輪事件迴圈**：
        # 卡片剛加進 layout，Qt 還沒跑完 geometry 計算，這時候呼叫
        # `ensureWidgetVisible()` 量到的位置是舊的。跟 FlowScene.defer()、
        # PriorityEditor._defer() 同一個理由，不是同一個 bug（鐵則 14 那類）。
        QTimer.singleShot(0, lambda: self._scroll_to_requirement(rid))

    def _scroll_to_requirement(self, rid: str):
        """跳到某條需求時，卡片標題要對齊 viewport 上緣，不是隨便捲到看得到就好。

        `ensureWidgetVisible()` 只做**最小捲動**：卡片如果已經有一部分露出
        viewport，它可能完全不動，或只捲一點點讓卡片停在畫面中段——換章節
        時（`show_section()` 結尾 `verticalScrollBar().setValue(0)`）看起來
        永遠對齊頂端，跳轉卻對不齊，使用者會覺得「跳去了，但沒對齊 REQ-03
        標題」（2026-09-04 回報）。改成直接算出卡片在可捲動內容裡的絕對
        Y 座標，讓它的頂端貼齊 viewport 上緣（留一點與其他捲動情境一致的
        邊距 `T.S3`）。
        """
        c = self._req_cards.get(rid)
        if c is None:
            return
        top = c.mapTo(self.editor_holder, QPoint(0, 0)).y()
        self.scroll.verticalScrollBar().setValue(max(0, top - T.S3))

    # ------------------------------------------------------------------
    def set_document(self, doc: URDDocument, sources=None):
        """`sources` 只給佐證面板用：「查無此句」那一組要把 AI 標註的
        那一行原文貼出來讓使用者自己比對（本地查表，不問 AI）。

        傳 `Project.docs()`（`{source_id: TranscriptDoc}`）就能連附件的行號
        一起查得到；只傳一份逐字稿也還是收得下（`as_docs()`）。
        """
        self.doc = doc
        self.sources = as_docs(sources)
        self.evidence.set_document(doc, self.sources)
        self.refresh_stats()
        self.show_section(self.current)

    def open_find(self):
        """全域尋找。**只找不改**（理由見 core/search.py）。

        對話框是非 modal 的：使用者會一邊看結果、一邊在後面的畫面比對。
        重複開啟時沿用同一個，不要每次都疊一個新視窗。
        """
        if not self.doc:
            return
        from .w_find import FindDialog
        dlg = getattr(self, "_find_dlg", None)
        if dlg is None:
            dlg = FindDialog(self.doc, self)
            dlg.jump.connect(self.focus_field)
            self._find_dlg = dlg
        else:
            dlg.set_document(self.doc)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        dlg.input.setFocus()
        dlg.input.selectAll()

    def refresh_stats(self):
        if not self.doc:
            return
        ds = completeness.compute(self.doc)
        # meta（URD-ID / 廠區 / 日期）現在顯示在 TopBar 的標題那一行 ——
        # 那是文件身分，本來就該跟專案標題放在一起，而且省下統計條的寬度。
        self.summary.update_stats(ds)
        self.outline.update_stats(ds)

    def _clear_editor(self):
        # 離開章節前清掉沒打字的空白補充：使用者點了「新增補充」又反悔的話，
        # 那筆空 Note 會一路留在 .urdproj 裡，還會讓清單顯示「1 則補充」。
        if self.doc:
            self.doc.prune_empty_notes()
        while self.editor_lay.count():
            it = self.editor_lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)

    def show_section(self, key: str):
        if not self.doc:
            return
        self.current = key
        spec = next((s for s in SECTIONS if s.key == key), SECTIONS[0])
        self._clear_editor()

        # 分頁器與章節標題永遠走「窄」的內欄 —— 它們是每一節都有的固定物，
        # 位置一動使用者就會覺得畫面在抖（實測 415 vs 245）。
        narrow = self._narrow()

        head = QVBoxLayout(); head.setSpacing(T.S1)
        # Qt 的 layout 預設有 9px 邊距。沒清掉的話章節標題會比下面的卡片
        # 往右縮 9px —— 該切齊卻差一點點，比差很多更煩人。
        head.setContentsMargins(0, 0, 0, 0)
        h = QLabel(spec.title)
        h.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_XL, T.TEXT))
        # 章節副標收成標題旁的 ⓘ（2026-10-14 使用者：說明文字太多）。
        head.addLayout(with_info(h, tr(spec.subtitle) if spec.subtitle else ""))
        # 分頁器擺在標題那一列的右端 —— 它是導覽不是內容，不值得自己佔一列
        # （原本那一列連間距要 48px，而垂直是捲動閱讀的那一軸）。
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(T.S3)
        row.addLayout(head, 1)
        row.addWidget(self._pager(spec), 0, Qt.AlignTop)
        hw = QWidget(); hw.setStyleSheet(T.with_tip("background:transparent;")); hw.setLayout(row)
        narrow.addWidget(hw)

        if spec.kind == "requirement_list":
            # 表格與其他章節同寬 —— 七個章節的內容欄一模一樣。
            # 固定欄因此收窄過（見 RequirementTable.COL_W），
            # 否則需求描述欄會被四個固定欄擠掉。
            t = RequirementTable(self.doc)
            t.focused.connect(self._focus_evidence)
            # **以前這裡把 rid 直接丟掉**（`lambda _rid: ...`），雙擊哪一條都只是
            # 切到 Requirement Detail 章節的最上面——文件一旦有十幾條需求，
            # 雙擊 REQ-15 卻要自己往下捲過 14 張卡片才找得到它。
            t.row_activated.connect(self._goto_requirement)
            narrow.addWidget(t)
            # 清單是摘要，全文在需求細節。**這條路要看得到**，藏在 ⓘ 裡等於沒有。
            # 放在卡片外面：卡片的高度由表格自己算，塞進去會壓到最後一列。
            narrow.addWidget(label(tr("雙擊任一列看完整內容"), "Faint"))
        elif spec.kind == "requirement_detail":
            if not self.doc.requirements:
                narrow.addWidget(label(tr("尚未產生任何需求。"), "Faint"))
            req_ids = [r.id for r in self.doc.requirements]
            self._req_cards = {}
            for i, req in enumerate(self.doc.requirements):
                c = RequirementDetailCard(req, req_ids=req_ids, index=i, doc=self.doc)
                c.focused.connect(self._focus_evidence)
                # **這條線以前沒接。** 需求細節被改過之後，完整度統計與
                # 「尚未儲存」的標記都不會更新 —— 使用者以為存過了。
                c.changed.connect(self._on_changed)
                c.jump_requested.connect(self._scroll_to_requirement)
                narrow.addWidget(c)
                narrow.addWidget(self._notes("req:%s" % req.id))
                self._req_cards[req.id] = c
        else:
            for fs in spec.fields:
                fc = FieldCard(fs, self.doc.field(fs.key), doc=self.doc)
                fc.focused.connect(self._focus_evidence)
                fc.changed.connect(self._on_changed)
                narrow.addWidget(fc)

        # 章節層級的補充：放在所有欄位之後，視覺上明確與 AI 產出分開。
        # 純欄位的章節跟著內欄走，需求清單跟著它上面那張表走。
        if spec.kind != "requirement_detail":
            narrow.addWidget(self._notes(spec.key))

        self.editor_lay.addStretch(1)
        self.scroll.verticalScrollBar().setValue(0)
        # 換節之後側欄要重算一次：紙需要的最小寬度是**跟著內容變的**
        # （NFR 那一節有四個 pill 的欄位，比別節寬），而換節本身不會觸發
        # resize。延到事件迴圈下一輪才量得到新內容的最小寬度（鐵則 14 的
        # 手法，這裡是為了量測時機，不是為了避免銷毀）。
        QTimer.singleShot(0, self._fit_side_panels)

    def _narrow(self) -> QVBoxLayout:
        """紙裡的內容欄（守行寬上限），回傳它的 layout。

        兩層**同軸置中**：紙的寬度與內容欄的寬度都只跟側欄收合有關、
        與章節無關，所以內容欄的左緣是一個常數 —— 七個章節完全一樣，
        換節不會位移（§6.9）。**每一節都用同一個內容欄寬，包含需求清單。**

        視窗窄到紙本身不足行寬上限時，內容欄跟著縮、兩者重合。
        """
        holder, col, lay = reading_column(self.read_cap(), margin=0, spacing=T.S3)
        holder.setStyleSheet(T.with_tip("background:transparent;"))
        # 留一個參照給驗收工具：行寬上限要量的是這一層，不是那張紙。
        self.narrow = col
        self.editor_lay.addWidget(holder)
        return lay

    def _pager(self, spec: SectionSpec) -> QWidget:
        """章節標題那一列右端的「n / N　上一節　下一節」。

        左欄收合之後總得有辦法換章節，而且就算左欄開著，**循序前進也比
        瞄準清單快**。放在標題那一列的右端而不是自己佔一列：它是導覽不是
        內容，原本那一列連間距要 48px，而垂直是捲動閱讀的那一軸。
        它也不釘在上方 —— 釘住就變成新的 chrome，那正是這一輪要省掉的。
        """
        idx = next((i for i, s in enumerate(SECTIONS) if s.key == spec.key), 0)
        w = QWidget(); w.setStyleSheet(T.with_tip("background:transparent;"))
        l = QHBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(T.S2)

        pos = QLabel("%d / %d" % (idx + 1, len(SECTIONS)))
        pos.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
        prev = QPushButton(tr("上一節"))
        prev.setObjectName("Pill")
        prev.setEnabled(idx > 0)
        prev.clicked.connect(lambda: self.outline.select(SECTIONS[idx - 1].key))
        nxt = QPushButton(tr("下一節"))
        nxt.setObjectName("Pill")
        nxt.setEnabled(idx < len(SECTIONS) - 1)
        nxt.clicked.connect(lambda: self.outline.select(SECTIONS[idx + 1].key))
        _pager_cursor(prev, nxt)

        l.addWidget(pos)
        l.addWidget(prev)
        l.addWidget(nxt)
        return w

    def _notes(self, target: str) -> NotesSection:
        """建立某個 target 的補充區塊並接好訊號。

        補充不計入完整度統計（那些數字量的是 AI 產出的品質），
        所以這裡只發 changed 讓專案標記為已修改，不呼叫 refresh_stats。
        """
        ns = NotesSection(self.doc, target)
        ns.changed.connect(self.changed.emit)
        return ns

    def _on_changed(self):
        self.refresh_stats()
        self.changed.emit()

    def focus_field(self, section_key: str, field_key: str = ""):
        self.outline.select(section_key or SECTIONS[0].key)
