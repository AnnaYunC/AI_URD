"""流程圖編輯器對話框。

使用者是 HR，不是畫圖工具的重度使用者，所以互動刻意做成**模式化**而不是
「拖著端點連線」：按「連線」→ 點起點 → 點終點。拖曳端點在觸控板上很難拉準，
而且失敗時沒有任何提示；模式化則每一步都有一行字告訴你現在要做什麼。

**Mermaid 文字仍然是唯一真相。** 每一次改動都立刻序列化回字串
（`core.mermaid.dumps`），對話框回傳的也只有那串文字。
「原始碼」分頁是逃生門：AI 產出的 Mermaid 若用到這裡不支援的語法
（subgraph 之類），`parse()` 會回 None，這時候直接開在原始碼模式讓人用文字改，
**絕不把看不懂的內容吃掉**。
"""

from __future__ import annotations

from typing import List, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QInputDialog,
                             QMessageBox, QPlainTextEdit, QPushButton, QShortcut,
                             QStackedWidget, QVBoxLayout, QWidget)

from core import mermaid as MM
from core.i18n import tr

from .. import theme as T
from .common import hline, label
from .flow_canvas import FlowView

MODE_IDLE, MODE_LINK = "idle", "link"


class FlowEditorDialog(QDialog):
    """回傳值用 `result_text()` 取，按取消則維持原本的內容不變。"""

    def __init__(self, text: str, title: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title or tr("編輯流程圖"))
        self.setModal(True)
        self._original = str(text or "")
        self._undo: List[str] = []
        self._mode = MODE_IDLE
        self._link_src: Optional[str] = None

        flow = MM.parse(self._original)
        self._parse_failed = flow is None
        self.flow = flow if flow is not None else MM.Flow()
        MM.auto_layout(self.flow)

        self._build()
        if self._parse_failed:
            # 看不懂就直接開在原始碼模式，並且說清楚為什麼 ——
            # 使用者看到空白畫布而沒有解釋，會以為內容被刪掉了。
            self.txt.setPlainText(self._original)
            self._show_source(True)
            self.hint.setText(tr("這張圖用到目前還不支援的 Mermaid 語法（例如 subgraph），"
                                 "已切換為原始碼編輯，內容完整保留。"))

    # ------------------------------------------------------------------
    def _build(self):
        self.resize(T.sp(1000), T.sp(680))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        lay.setSpacing(T.S3)

        bar = QHBoxLayout()
        bar.setSpacing(T.S2)
        self._buttons = {}
        for key, text, tip in (
                ("step", tr("加步驟"), tr("新增一個一般步驟（方框）")),
                ("decision", tr("加判斷"), tr("新增一個判斷點（菱形，會分岔）")),
                ("terminal", tr("加起訖"), tr("新增流程的起點或終點（圓角）")),
                ("link", tr("連線"), tr("按下後，先點起點再點終點")),
                ("delete", tr("刪除"), tr("刪掉選取的節點或連線")),
                ("auto", tr("自動排版"), tr("重新排列所有節點的位置")),
        ):
            b = QPushButton(text)
            b.setObjectName("Pill")
            b.setToolTip(tip)
            if key == "link":
                # 連線是一個「模式」，按鈕必須看得出來現在是不是開著 ——
                # 看不出來的話使用者會以為沒反應，然後亂點。
                b.setCheckable(True)
            b.clicked.connect(lambda _c=False, k=key: self._on_tool(k))
            bar.addWidget(b)
            self._buttons[key] = b

        bar.addSpacing(T.S3)
        self.dir_box = QComboBox()
        self.dir_box.addItem(tr("由左至右"), MM.DIR_LR)
        self.dir_box.addItem(tr("由上而下"), MM.DIR_TD)
        self.dir_box.setCurrentIndex(0 if self.flow.direction == MM.DIR_LR else 1)
        self.dir_box.activated.connect(self._on_direction)
        bar.addWidget(self.dir_box)

        bar.addStretch(1)
        self.btn_source = QPushButton(tr("原始碼"))
        self.btn_source.setObjectName("Pill")
        self.btn_source.setCheckable(True)
        self.btn_source.setToolTip(tr("直接編輯 Mermaid 文字"))
        self.btn_source.clicked.connect(lambda: self._show_source(self.btn_source.isChecked()))
        bar.addWidget(self.btn_source)
        lay.addLayout(bar)

        self.stack = QStackedWidget()
        self.stack.setStyleSheet(T.with_tip("background: transparent;"))

        self.view = FlowView(self.flow, interactive=True)
        self.view.scene_obj.changed_flow.connect(self._on_scene_changed)
        self.view.scene_obj.node_activated.connect(self._rename_node)
        self.view.scene_obj.node_clicked.connect(self._on_node_clicked)
        self.view.scene_obj.edge_activated.connect(self._relabel_edge)
        self.stack.addWidget(self.view)

        self.txt = QPlainTextEdit()
        self.txt.setStyleSheet("font-family:%s; font-size:%dpx;" % (T.FONT_MONO, T.FS_SM))
        self.stack.addWidget(self.txt)
        lay.addWidget(self.stack, 1)

        self.hint = label("", "Faint")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        lay.addWidget(hline())

        foot = QHBoxLayout()
        foot.setSpacing(T.S3)
        foot.addWidget(label(tr("雙擊節點可以改文字，雙擊連線可以改標籤"), "Faint"), 1)
        self.btn_cancel = QPushButton(tr("取消"))
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_ok = QPushButton(tr("套用"))
        self.btn_ok.setObjectName("Primary")
        self.btn_ok.clicked.connect(self._accept)
        foot.addWidget(self.btn_cancel)
        foot.addWidget(self.btn_ok)
        lay.addLayout(foot)

        QShortcut(QKeySequence.Undo, self, activated=self._undo_once)
        QShortcut(QKeySequence(Qt.Key_Delete), self, activated=lambda: self._on_tool("delete"))
        self._set_hint()

    # -- 狀態 -----------------------------------------------------------
    def _snapshot(self):
        """改動前存一份字串。用整份序列化當 undo 單位：節點數不多（實測 8–12），
        比維護一堆命令物件簡單得多，也不可能有漏記錄的操作。"""
        self._undo.append(MM.dumps(self.flow))
        del self._undo[:-40]

    def _undo_once(self):
        if not self._undo:
            return
        text = self._undo.pop()
        flow = MM.parse(text)
        if flow is None:
            return
        self.flow = flow
        self._reload_scene()

    def _reload_scene(self):
        self.view.scene_obj.flow = self.flow
        self.view.scene_obj.rebuild()
        self.view.scene_obj.setSceneRect(
            self.view.scene_obj.itemsBoundingRect().adjusted(-28, -28, 28, 28))

    def _on_scene_changed(self):
        pass          # 座標已經直接寫回 model，這裡不需要再做事

    def _set_hint(self, extra: str = ""):
        if extra:
            self.hint.setText(extra)
            return
        if self._mode == MODE_LINK and self._link_src is None:
            self.hint.setText(tr("連線：請點選起點"))
        elif self._mode == MODE_LINK:
            self.hint.setText(tr("連線：請點選終點（再按一次「連線」可取消）"))
        else:
            self.hint.setText(tr("拖曳可移動節點。所有改動會存回 Mermaid 文字。"))
        self._buttons["link"].setChecked(self._mode == MODE_LINK)

    # -- 工具列 ---------------------------------------------------------
    def _on_tool(self, key: str):
        if self.stack.currentIndex() == 1:
            self._set_hint(tr("目前在原始碼模式，請先關掉「原始碼」再用工具列。"))
            return
        if key in (MM.SHAPE_STEP, MM.SHAPE_DECISION, MM.SHAPE_TERMINAL):
            self._add_node(key)
        elif key == "link":
            self._mode = MODE_IDLE if self._mode == MODE_LINK else MODE_LINK
            self._link_src = None
            self._set_hint()
        elif key == "delete":
            self._delete_selected()
        elif key == "auto":
            self._snapshot()
            MM.auto_layout(self.flow, force=True)
            self._reload_scene()
            self.view.fit()

    def _add_node(self, shape: str):
        self._snapshot()
        nid = self.flow.new_id()
        # 放在畫面中央，使用者一定看得到它 —— 放在 (0,0) 常常在畫面外。
        c = self.view.mapToScene(self.view.viewport().rect().center())
        self.flow.nodes.append(MM.Node(id=nid, text=tr("新步驟"), shape=shape,
                                       x=c.x() - MM.NODE_W / 2, y=c.y() - MM.NODE_H / 2,
                                       placed=True))
        self._reload_scene()
        self._rename_node(nid)

    def _delete_selected(self):
        scene = self.view.scene_obj
        nids = scene.selected_node_ids()
        edges = scene.selected_edges()
        if not nids and not edges:
            self._set_hint(tr("請先點選要刪除的節點或連線。"))
            return
        self._snapshot()
        for e in edges:
            self.flow.remove_edge(e.src, e.dst)
        for nid in nids:
            self.flow.remove_node(nid)
        self._reload_scene()
        self._set_hint()

    def _on_direction(self, _i: int):
        self._snapshot()
        self.flow.direction = self.dir_box.currentData()
        MM.auto_layout(self.flow, force=True)
        self._reload_scene()
        self.view.fit()

    # -- 節點與連線 -----------------------------------------------------
    def _on_node_clicked(self, nid: str):
        if self._mode != MODE_LINK:
            return
        if self._link_src is None:
            self._link_src = nid
            self._set_hint()
            return
        src, dst = self._link_src, nid
        self._link_src = None
        self._mode = MODE_IDLE
        if src == dst:
            self._set_hint(tr("起點與終點相同，沒有建立連線。"))
            return
        if self.flow.has_edge(src, dst):
            self._set_hint(tr("這兩個節點之間已經有連線了。"))
            return
        self._snapshot()
        self.flow.edges.append(MM.Edge(src=src, dst=dst))
        self._reload_scene()
        self._set_hint()

    def _rename_node(self, nid: str):
        n = self.flow.node(nid)
        if n is None:
            return
        # 多行框：長文字一次看得完。Mermaid 一個節點只能有一行，存回去時換行變空白。
        text, ok = QInputDialog.getMultiLineText(self, tr("節點文字"), tr("這個步驟做什麼？"),
                                                 n.text)
        if not ok:
            return
        self._snapshot()
        n.text = " ".join(text.split()) or n.id
        self._reload_scene()

    def _relabel_edge(self, src: str, dst: str):
        edge = next((e for e in self.flow.edges if e.src == src and e.dst == dst), None)
        if edge is None:
            return
        text, ok = QInputDialog.getMultiLineText(self, tr("連線標籤"),
                                                 tr("這條路徑的條件（可留空）"), edge.label)
        if not ok:
            return
        self._snapshot()
        edge.label = " ".join(text.split())
        self._reload_scene()

    # -- 原始碼 ---------------------------------------------------------
    def _show_source(self, on: bool):
        self.btn_source.setChecked(on)
        if on:
            self.txt.setPlainText(MM.dumps(self.flow) if not self._parse_failed
                                  else self.txt.toPlainText() or self._original)
            self.stack.setCurrentIndex(1)
            self._set_hint(tr("直接編輯 Mermaid。關掉這個模式時會嘗試重新解析。"))
            return
        flow = MM.parse(self.txt.toPlainText())
        if flow is None:
            self.btn_source.setChecked(True)
            self._set_hint(tr("這段 Mermaid 目前解析不了，先留在原始碼模式，"
                              "以免內容遺失。"))
            return
        self._snapshot()
        self.flow = flow
        self._parse_failed = False
        MM.auto_layout(self.flow)
        self._reload_scene()
        self.stack.setCurrentIndex(0)
        self.view.fit()
        self._set_hint()

    # -- 結果 -----------------------------------------------------------
    def _accept(self):
        if self.stack.currentIndex() == 1:
            flow = MM.parse(self.txt.toPlainText())
            if flow is None:
                # 解析不了不代表不能存：使用者手寫的 Mermaid 可能用了進階語法，
                # 那仍然是有效的內容，只是這個編輯器畫不出來。
                if QMessageBox.question(
                        self, tr("無法解析"),
                        tr("這段 Mermaid 這個編輯器解析不了，仍然要照原文存回去嗎？"),
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
                    return
                self._result = self.txt.toPlainText()
                self.accept()
                return
            self.flow = flow
            MM.auto_layout(self.flow)
        self._result = MM.dumps(self.flow)
        self.accept()

    def result_text(self) -> str:
        return getattr(self, "_result", self._original)


class FlowViewerDialog(QDialog):
    """唯讀的大視窗。只想看清楚的人不必進編輯器，也就不必擔心改壞。"""

    def __init__(self, flow: MM.Flow, title: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title or tr("流程圖"))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.resize(T.sp(1100), T.sp(720))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S3)

        # 複製一份：這裡只看不改，不能動到卡片手上那一份。
        copy = MM.parse(MM.dumps(flow)) or flow
        self.view = FlowView(copy, interactive=False)
        self.view.setInteractive(False)
        self.view.setDragMode(FlowView.ScrollHandDrag)
        self.view._zoomable = True
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        lay.addWidget(self.view, 1)

        foot = QHBoxLayout()
        foot.setSpacing(T.S2)
        foot.addWidget(label(tr("Ctrl＋滾輪可以縮放，按住拖曳可以移動"), "Faint"), 1)
        for text, slot in ((tr("縮小"), self._zoom_out), (tr("放大"), self._zoom_in),
                           (tr("符合視窗"), self.view.fit)):
            b = QPushButton(text)
            b.setObjectName("Secondary")
            b.clicked.connect(slot)
            foot.addWidget(b)
        close = QPushButton(tr("關閉"))
        close.setObjectName("Primary")
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        lay.addLayout(foot)

    def _zoom_in(self):
        self.view.zoom_by(1.25)

    def _zoom_out(self):
        self.view.zoom_by(0.8)

    def showEvent(self, e):
        super().showEvent(e)
        self.view.fit()


def view_flow(flow: MM.Flow, title: str = "", parent=None) -> None:
    FlowViewerDialog(flow, title=title, parent=parent).exec_()


def edit_flow(text: str, title: str = "", parent=None) -> Optional[str]:
    """開編輯器。按取消回 None（呼叫端要維持原值，不能寫入）。"""
    dlg = FlowEditorDialog(text, title=title, parent=parent)
    dlg.view.fit()
    if dlg.exec_() != QDialog.Accepted:
        return None
    return dlg.result_text()
