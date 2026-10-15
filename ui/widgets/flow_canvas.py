"""流程圖畫布：把 `core.mermaid.Flow` 畫出來，並且可以被編輯。

分成兩種用途，共用同一組 item：

* `FlowView(interactive=False)` —— URD 卡片裡的唯讀預覽。
* `FlowView(interactive=True)`  —— `flow_editor.FlowEditorDialog` 裡的編輯畫布。

`render_flow_image()` 給匯出用（DOCX / PDF / HTML）。它走的是同一個 scene，
所以**畫面上看到的和匯出的一定一樣** —— 兩套繪圖是這類功能最典型的裂縫。

顏色一律取自 `ui/theme.py`，這裡不寫死色碼（鐵則 9）。
"""

from __future__ import annotations

import math
from typing import List, Optional

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter,
                         QPainterPath, QPainterPathStroker, QPen, QPolygonF)
from PyQt5.QtWidgets import (QGraphicsItem, QGraphicsObject, QGraphicsScene,
                             QGraphicsView)

from core import mermaid as MM

from .. import theme as T

NODE_W, NODE_H = MM.NODE_W, MM.NODE_H
MARGIN = 28

# 按下與放開超過這個距離就當成拖曳，不是點擊。與 common.CLICK_SLOP 同一個道理：
# 使用者想把節點挪一點位置，不該被判定成「選了連線的起點」。
CLICK_SLOP = 6


def _shape_colors(shape: str):
    """(底色, 邊框色)。判斷節點用琥珀邊框 —— 那是「這裡會分岔」的訊號，
    和 Inferred 用同一個色相，因為兩者都是「請多看一眼」。"""
    if shape == MM.SHAPE_DECISION:
        return QColor(T.SURFACE), QColor(T.AMBER_ACCENT)
    if shape == MM.SHAPE_TERMINAL:
        return QColor(T.PRIMARY_SOFT), QColor(T.PRIMARY)
    return QColor(T.SURFACE), QColor(T.BORDER)


class NodeItem(QGraphicsObject):
    """一個流程節點。位置就是 `Node.x/y`，拖動後直接寫回 model。"""

    # 只有 `moved` 直接掛在 item 上：它不會導致 scene 重建，所以安全。
    # 點擊與雙擊走 `FlowScene.defer()`，理由見下面 mousePressEvent 的註解。
    moved = pyqtSignal()

    def __init__(self, node: MM.Node, interactive: bool, parent=None):
        super().__init__(parent)
        self.node = node
        self._interactive = interactive
        self.setPos(node.x, node.y)
        flags = QGraphicsItem.ItemSendsGeometryChanges
        if interactive:
            flags |= QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable
        self.setFlags(flags)
        self.setZValue(2)

    # -- 幾何 -----------------------------------------------------------
    def boundingRect(self) -> QRectF:
        return QRectF(-2, -2, NODE_W + 4, NODE_H + 4)

    def center(self) -> QPointF:
        return self.pos() + QPointF(NODE_W / 2.0, NODE_H / 2.0)

    def outline(self) -> QPainterPath:
        p = QPainterPath()
        r = QRectF(0, 0, NODE_W, NODE_H)
        if self.node.shape == MM.SHAPE_DECISION:
            poly = QPolygonF([QPointF(r.center().x(), r.top()),
                              QPointF(r.right(), r.center().y()),
                              QPointF(r.center().x(), r.bottom()),
                              QPointF(r.left(), r.center().y())])
            p.addPolygon(poly)
            p.closeSubpath()
        elif self.node.shape == MM.SHAPE_TERMINAL:
            p.addRoundedRect(r, NODE_H / 2.0, NODE_H / 2.0)
        else:
            p.addRoundedRect(r, T.R_CARD, T.R_CARD)
        return p

    # -- 繪製 -----------------------------------------------------------
    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing, True)
        bg, border = _shape_colors(self.node.shape)
        selected = bool(self.isSelected())
        pen = QPen(QColor(T.PRIMARY) if selected else border)
        pen.setWidthF(2.0 if selected else 1.2)
        painter.setPen(pen)
        painter.setBrush(QBrush(bg))
        painter.drawPath(self.outline())

        f = QFont(painter.font())
        f.setPixelSize(T.FS_SM)
        painter.setFont(f)
        painter.setPen(QPen(QColor(T.TEXT)))
        # 判斷節點是菱形，文字要往內縮才不會壓到斜邊。
        inset = 18 if self.node.shape == MM.SHAPE_DECISION else 10
        rect = QRectF(inset, 6, NODE_W - inset * 2, NODE_H - 12)
        painter.drawText(rect, int(Qt.AlignCenter | Qt.TextWordWrap),
                         _fit(self.node.text or self.node.id, rect, f))

    # -- 互動 -----------------------------------------------------------
    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.node.x = float(self.pos().x())
            self.node.y = float(self.pos().y())
            self.node.placed = True
            self.moved.emit()
        return super().itemChange(change, value)

    # 通知一律**經由 scene 延後送出**，絕不在事件處理中直接 emit。
    #
    # 為什麼：接收端（連線模式、改名、刪除）做完事情都會 `rebuild()`，
    # 而 rebuild 的第一步是 `scene.clear()` —— 它會 delete 掉正在處理這個
    # 滑鼠事件的 `self`。控制權回到 Qt 手上時底層 C++ 物件已經不存在：
    #
    #     RuntimeError: wrapped C/C++ object of type NodeItem has been deleted
    #
    # 2026-09-02 公司實測踩到的就是這個，症狀是「按下連線就整個程式跳掉」。
    # scene 的生命週期比 item 長，所以延後的訊號由它發，不由 item 發。
    def mouseDoubleClickEvent(self, e):
        if self._interactive:
            self._notify("node_activated")
        e.accept()

    def mousePressEvent(self, e):
        self._press = e.screenPos()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        # 點擊在**放開**時才算數：按下就算的話，正在被移動的節點會在拖曳
        # 開始的瞬間就被當成連線起點，而畫布同時還在處理拖曳。
        super().mouseReleaseEvent(e)
        if not self._interactive:
            return
        p = getattr(self, "_press", None)
        if p is not None and (abs(e.screenPos().x() - p.x()) > CLICK_SLOP
                              or abs(e.screenPos().y() - p.y()) > CLICK_SLOP):
            return                                # 這是拖曳，不是點擊
        self._notify("node_clicked")

    def _notify(self, signal_name: str):
        scene = self.scene()
        if scene is not None and hasattr(scene, "defer"):
            scene.defer(signal_name, self.node.id)


def _fit(text: str, rect: QRectF, font: QFont) -> str:
    """字太多就截斷。節點是固定大小 —— 讓它隨文字長大會把使用者拖好的版面推歪。"""
    fm = QFontMetricsF(font)
    lines = max(1, int(rect.height() // fm.height()))
    if fm.boundingRect(rect, int(Qt.AlignCenter | Qt.TextWordWrap), text).height() \
            <= lines * fm.height():
        return text
    out = text
    while out and fm.boundingRect(rect, int(Qt.AlignCenter | Qt.TextWordWrap),
                                  out + "…").height() > lines * fm.height():
        out = out[:-1]
    return (out + "…") if out else text[:1]


class EdgeItem(QGraphicsItem):
    """一條連線。端點永遠貼著節點外框，不會插進節點裡。"""

    def __init__(self, edge: MM.Edge, src: NodeItem, dst: NodeItem, parent=None):
        super().__init__(parent)
        self.edge, self.src, self.dst = edge, src, dst
        # 直線會穿過中間的節點時改走弧線。回邊（`D -- 否 --> B` 那種重做迴圈）
        # 幾乎一定會撞到東西，直線畫出來會跟別條線疊在一起看不出誰是誰。
        self.bow = 0.0
        self.setZValue(1)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self._path = QPainterPath()
        self._head = QPolygonF()
        self._label_rect = QRectF()
        self.recompute()

    def recompute(self):
        self.prepareGeometryChange()
        a, b = self.src.center(), self.dst.center()
        if self.src is self.dst:
            # 自迴圈：在節點右上角畫一個小圈，否則兩點重合畫不出東西。
            c = self.src.pos()
            loop = QRectF(c.x() + NODE_W - 18, c.y() - 26, 40, 40)
            self._path = QPainterPath()
            self._path.addEllipse(loop)
            self._head = QPolygonF()
            self._label_rect = QRectF(loop.center(), loop.center())
            return
        p1 = _edge_point(self.src, b)
        p2 = _edge_point(self.dst, a)
        path = QPainterPath(p1)
        if abs(self.bow) < 1e-6:
            path.lineTo(p2)
            self._head = _arrow_head(p1, p2)
            mid = QPointF((p1.x() + p2.x()) / 2.0, (p1.y() + p2.y()) / 2.0)
        else:
            dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
            length = math.hypot(dx, dy) or 1.0
            off = self.bow * length
            ctrl = QPointF((p1.x() + p2.x()) / 2.0 - dy / length * off,
                           (p1.y() + p2.y()) / 2.0 + dx / length * off)
            path.quadTo(ctrl, p2)
            self._head = _arrow_head(ctrl, p2)
            # 二次貝茲在 t=0.5 的點，標籤放這裡才會貼著弧線而不是懸空。
            mid = QPointF((p1.x() + 2 * ctrl.x() + p2.x()) / 4.0,
                          (p1.y() + 2 * ctrl.y() + p2.y()) / 4.0)
        self._path = path
        self._label_rect = QRectF(mid.x() - 46, mid.y() - 11, 92, 22)

    def boundingRect(self) -> QRectF:
        r = self._path.boundingRect().united(self._label_rect)
        return r.adjusted(-14, -14, 14, 14)

    def shape(self) -> QPainterPath:
        """點選判定要比 1.4px 的線寬鬆，否則使用者永遠點不到連線。"""
        stroker = QPainterPathStroker()
        stroker.setWidth(14)
        return stroker.createStroke(self._path)

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing, True)
        selected = bool(self.isSelected())
        pen = QPen(QColor(T.PRIMARY) if selected else QColor(T.TEXT_3))
        pen.setWidthF(2.2 if selected else 1.4)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(self._path)
        if not self._head.isEmpty():
            painter.setBrush(QBrush(QColor(T.PRIMARY) if selected else QColor(T.TEXT_3)))
            painter.drawPolygon(self._head)
        if self.edge.label:
            f = QFont(painter.font())
            f.setPixelSize(T.FS_XS)
            painter.setFont(f)
            fm = QFontMetricsF(f)
            w = fm.horizontalAdvance(self.edge.label) + 12
            r = QRectF(self._label_rect.center().x() - w / 2.0,
                       self._label_rect.top(), w, self._label_rect.height())
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor(T.BG)))
            painter.drawRoundedRect(r, 4, 4)
            painter.setPen(QPen(QColor(T.TEXT_2)))
            painter.drawText(r, int(Qt.AlignCenter), self.edge.label)


def _edge_point(item: NodeItem, toward: QPointF) -> QPointF:
    """從節點中心往目標方向走，取跟外框的交點。"""
    c = item.center()
    dx, dy = toward.x() - c.x(), toward.y() - c.y()
    if dx == 0 and dy == 0:
        return c
    path = item.outline().translated(item.pos())
    lo, hi = 0.0, 1.0
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    # 二分找邊界：對矩形、圓角、菱形都適用，不必各寫一份幾何。
    hi = max(NODE_W, NODE_H)
    for _ in range(24):
        mid = (lo + hi) / 2.0
        if path.contains(QPointF(c.x() + ux * mid, c.y() + uy * mid)):
            lo = mid
        else:
            hi = mid
    return QPointF(c.x() + ux * lo, c.y() + uy * lo)


def _arrow_head(p1: QPointF, p2: QPointF, size: float = 9.0) -> QPolygonF:
    ang = math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
    return QPolygonF([
        p2,
        QPointF(p2.x() - size * math.cos(ang - math.pi / 7),
                p2.y() - size * math.sin(ang - math.pi / 7)),
        QPointF(p2.x() - size * math.cos(ang + math.pi / 7),
                p2.y() - size * math.sin(ang + math.pi / 7)),
    ])


class FlowScene(QGraphicsScene):
    """一張圖的所有 item。model 是 `core.mermaid.Flow`，item 只是它的視圖。"""

    changed_flow = pyqtSignal()
    node_activated = pyqtSignal(str)
    node_clicked = pyqtSignal(str)
    edge_activated = pyqtSignal(str, str)     # src id, dst id

    def __init__(self, flow: MM.Flow, interactive: bool, parent=None):
        super().__init__(parent)
        self.flow = flow
        self._interactive = interactive
        self.nodes: dict = {}
        self.edges: List[EdgeItem] = []
        self.setBackgroundBrush(QBrush(QColor(T.BG)))
        self.rebuild()

    def rebuild(self):
        self.clear()
        self.nodes = {}
        self.edges = []
        for n in self.flow.nodes:
            item = NodeItem(n, self._interactive)
            item.moved.connect(self._on_moved)
            self.addItem(item)
            self.nodes[n.id] = item
        for e in self.flow.edges:
            s, d = self.nodes.get(e.src), self.nodes.get(e.dst)
            if s is None or d is None:
                continue
            item = EdgeItem(e, s, d)
            item.bow = self._bow_for(s, d)
            item.recompute()
            self.addItem(item)
            self.edges.append(item)
        self.setSceneRect(self.itemsBoundingRect().adjusted(
            -MARGIN, -MARGIN, MARGIN, MARGIN))

    def defer(self, signal_name: str, *args):
        """把訊號延到事件迴圈的下一輪再送。

        **這是整個編輯器最重要的一行防護。** 接收端會 `rebuild()`，
        而 rebuild 會 delete 掉發出訊號的那個 item；直接 emit 等於在
        item 自己的事件處理途中把它砍掉，回到 Qt 手上就是 RuntimeError。
        延後之後，滑鼠事件已經完整結束，scene 重建才發生。

        `try/except RuntimeError` 是因為 scene 本身也可能先被關掉
        （使用者按 Esc 關對話框），那時候什麼都不必做。
        """
        sig = getattr(self, signal_name, None)
        if sig is None:
            return

        def fire():
            try:
                sig.emit(*args)
            except RuntimeError:
                pass                              # scene 已經被關掉了

        QTimer.singleShot(0, fire)

    def _bow_for(self, src: NodeItem, dst: NodeItem) -> float:
        """直線會穿過第三個節點就回一個弧度，否則 0。

        用實際的幾何判斷而不是「是不是回邊」：使用者拖動節點之後，
        原本安全的直線也可能開始穿過別人，那時候一樣需要繞。
        """
        a, b = src.center(), dst.center()
        line = QPainterPath(a)
        line.lineTo(b)
        for other in self.nodes.values():
            if other is src or other is dst:
                continue
            if other.outline().translated(other.pos()).intersects(line):
                return 0.16
        return 0.0

    def _on_moved(self):
        for e in self.edges:
            e.bow = self._bow_for(e.src, e.dst)
            e.recompute()
        self.changed_flow.emit()

    def selected_node_ids(self) -> List[str]:
        return [i.node.id for i in self.selectedItems() if isinstance(i, NodeItem)]

    def selected_edges(self) -> List[MM.Edge]:
        return [i.edge for i in self.selectedItems() if isinstance(i, EdgeItem)]

    def mouseDoubleClickEvent(self, e):
        """連線的雙擊在這裡處理 —— EdgeItem 不是 QObject，發不出 signal。"""
        if self._interactive:
            for it in self.items(e.scenePos()):
                if isinstance(it, EdgeItem):
                    # 同樣要延後：`_relabel_edge` 會開 QInputDialog（巢狀
                    # 事件迴圈）然後 rebuild，直接 emit 等於在事件處理途中
                    # 把 `it` 砍掉。
                    self.defer("edge_activated", it.edge.src, it.edge.dst)
                    e.accept()
                    return
        super().mouseDoubleClickEvent(e)


class FlowView(QGraphicsView):
    """畫布。唯讀模式下不吃滑鼠事件，純粹是一張圖。"""

    def __init__(self, flow: MM.Flow, interactive: bool = False, parent=None):
        self.scene_obj = FlowScene(flow, interactive)
        super().__init__(self.scene_obj, parent)
        self._interactive = interactive
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setStyleSheet(T.with_tip("background:%s; border:1px solid %s; border-radius:%dpx;"
                           % (T.BG, T.DIVIDER, T.R_INPUT)))
        if not interactive:
            self.setInteractive(False)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        else:
            self.setDragMode(QGraphicsView.RubberBandDrag)

    def fit(self):
        r = self.scene_obj.itemsBoundingRect().adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        if r.isValid():
            self.fitInView(r, Qt.KeepAspectRatio)
            # 圖比視窗小的時候不要放大 —— 放大只會讓字變糊。
            if self.transform().m11() > 1.0:
                self.resetTransform()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self._interactive:
            self.fit()


# --------------------------------------------------------------------------
def render_flow_image(text: str, width: int = 1200, scale: float = 2.0) -> Optional[QImage]:
    """把 Mermaid 文字畫成圖片，給 DOCX / PDF / HTML 匯出用。

    走的是跟畫面完全相同的 scene，所以匯出的圖和使用者看到的一致。
    解析不了就回 None，呼叫端要退回輸出 Mermaid 原始碼（不能靜默丟掉內容）。
    """
    flow = MM.parse(text)
    if flow is None or not flow.nodes:
        return None
    MM.auto_layout(flow)
    scene = FlowScene(flow, interactive=False)
    rect = scene.itemsBoundingRect().adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
    if not rect.isValid() or rect.width() <= 0:
        return None
    ratio = rect.height() / rect.width()
    w = int(width * scale)
    h = max(1, int(w * ratio))
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor(T.SURFACE))
    painter = QPainter(img)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    scene.render(painter, QRectF(0, 0, w, h), rect, Qt.KeepAspectRatio)
    painter.end()
    return img
