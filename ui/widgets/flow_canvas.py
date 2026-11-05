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
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter,
                         QPainterPath, QPainterPathStroker, QPen, QPolygonF)
from PyQt5.QtWidgets import (QGraphicsItem, QGraphicsObject, QGraphicsScene,
                             QGraphicsView, QPushButton)

from core import mermaid as MM
from core.i18n import tr

from .. import theme as T

NODE_W, NODE_H = MM.NODE_W, MM.NODE_H
MARGIN = 28

# 按下與放開超過這個距離就當成拖曳，不是點擊。與 common.CLICK_SLOP 同一個道理：
# 使用者想把節點挪一點位置，不該被判定成「選了連線的起點」。
CLICK_SLOP = 6


# 判斷節點放不下時可以比一般節點寬，文字才不會變成一長條。
DECISION_W_MAX = 216
# 菱形的內接矩形：寬比 + 高比 <= 1 才碰不到斜邊。這裡留一點空：0.60 + 0.36。
DECISION_TEXT_W, DECISION_TEXT_H = 0.60, 0.36
# 節點長大之後跟鄰居至少要留這麼多。
RELIEF_GAP = 16


def node_font() -> QFont:
    """節點文字的字型。**量的與畫的必須是同一個**，所以畫面與匯出都走這裡。"""
    f = QFont()
    f.setPixelSize(T.FS_SM)
    return f


def edge_font() -> QFont:
    f = QFont()
    f.setPixelSize(T.FS_XS)
    return f


def _wrap_flags(text: str, width: float, font: QFont) -> int:
    """一般照字詞換行；一個字（網址、長代碼）比框還寬時才允許從中間斷開。"""
    fm = QFontMetricsF(font)
    r = fm.boundingRect(QRectF(0, 0, width, 100000),
                        int(Qt.AlignCenter | Qt.TextWordWrap), text)
    return int(Qt.AlignCenter | (Qt.TextWrapAnywhere if r.width() > width + 0.5
                                 else Qt.TextWordWrap))


def _text_h(text: str, width: float, font: QFont) -> float:
    fm = QFontMetricsF(font)
    return fm.boundingRect(QRectF(0, 0, width, 100000),
                           _wrap_flags(text, width, font), text).height()


def node_geometry(node: MM.Node) -> Tuple[float, float, QRectF]:
    """(節點寬, 節點高, 文字框)。**文字一律完整畫出來，節點跟著長大。**

    2026-11-05 使用者回報：字太長就變成「…」，畫面、編輯器、匯出的圖都一樣，
    而圖片裡被截掉的字等於從文件上消失。做法跟 Mermaid、draw.io 相同：寬度
    固定、文字換行、高度跟著內容走。

    放得下的節點維持原本的大小與文字框 —— 一般的流程圖長相完全不變。
    """
    text = node.text or node.id
    font = node_font()
    is_decision = node.shape == MM.SHAPE_DECISION
    inset = 18 if is_decision else 10
    base = QRectF(inset, 6, NODE_W - inset * 2, NODE_H - 12)
    if _text_h(text, base.width(), font) <= base.height():
        return float(NODE_W), float(NODE_H), base
    if is_decision:
        w = float(DECISION_W_MAX)
        tw = w * DECISION_TEXT_W
        th = _text_h(text, tw, font)
        h = max(float(NODE_H), th / DECISION_TEXT_H)
        return w, h, QRectF((w - tw) / 2.0, (h - th) / 2.0, tw, th)
    # 圓角起訖節點的四個角比較圓，文字要多內縮一點才不會碰到邊。
    inset = 16 if node.shape == MM.SHAPE_TERMINAL else 10
    tw = NODE_W - inset * 2
    th = _text_h(text, tw, font)
    h = th + 16
    return float(NODE_W), h, QRectF(inset, 8, tw, th)


def relieve_overlaps(nodes: List[MM.Node],
                     sizes: Dict[str, Tuple[float, float]]) -> None:
    """長大的節點壓到別人時，把後面的節點往下推。

    既有的座標是照固定大小排的（AI 產出的流程圖在 pipeline 就存好座標了），
    所以不能只靠 `auto_layout`。只處理「至少一邊長大過」的重疊：
    一般大小的節點疊在一起是使用者自己拖的，不去動它。
    """
    def box(n):
        w, h = sizes[n.id]
        cx, cy = n.x + NODE_W / 2.0, n.y + NODE_H / 2.0
        return cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0

    def grown(n):
        return sizes[n.id][1] > NODE_H or sizes[n.id][0] > NODE_W

    order = sorted(nodes, key=lambda n: (n.y, n.x))
    for _ in range(len(order) + 1):
        moved = False
        for i, n in enumerate(order):
            for m in order[:i]:
                if not (grown(n) or grown(m)):
                    continue
                al, at, ar, ab = box(m)
                bl, bt, br, bb = box(n)
                if bl < ar and al < br and bt < ab + RELIEF_GAP and at < bb:
                    n.y += ab + RELIEF_GAP - bt
                    moved = True
        if not moved:
            break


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
        self.w, self.h, self._text_rect = node_geometry(node)
        # 座標記的是「一般大小的節點放在哪」，長大時以中心為準往四周長 ——
        # 同一列的節點才會繼續對齊，連線也才會維持水平。
        self._dx = (self.w - NODE_W) / 2.0
        self._dy = (self.h - NODE_H) / 2.0
        self.setPos(node.x - self._dx, node.y - self._dy)
        flags = QGraphicsItem.ItemSendsGeometryChanges
        if interactive:
            flags |= QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable
        self.setFlags(flags)
        self.setZValue(2)

    # -- 幾何 -----------------------------------------------------------
    def boundingRect(self) -> QRectF:
        return QRectF(-2, -2, self.w + 4, self.h + 4)

    def center(self) -> QPointF:
        return self.pos() + QPointF(self.w / 2.0, self.h / 2.0)

    def outline(self) -> QPainterPath:
        p = QPainterPath()
        r = QRectF(0, 0, self.w, self.h)
        if self.node.shape == MM.SHAPE_DECISION:
            poly = QPolygonF([QPointF(r.center().x(), r.top()),
                              QPointF(r.right(), r.center().y()),
                              QPointF(r.center().x(), r.bottom()),
                              QPointF(r.left(), r.center().y())])
            p.addPolygon(poly)
            p.closeSubpath()
        elif self.node.shape == MM.SHAPE_TERMINAL:
            # 半徑固定：長高之後還用高度的一半，節點會變成一顆橄欖。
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

        f = node_font()
        painter.setFont(f)
        painter.setPen(QPen(QColor(T.TEXT)))
        text = self.node.text or self.node.id
        rect = self._text_rect
        painter.drawText(rect, _wrap_flags(text, rect.width(), f), text)

    # -- 互動 -----------------------------------------------------------
    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.node.x = float(self.pos().x()) + self._dx
            self.node.y = float(self.pos().y()) + self._dy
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
        self.label_item = None
        self.recompute()

    def recompute(self):
        self.prepareGeometryChange()
        a, b = self.src.center(), self.dst.center()
        if self.src is self.dst:
            # 自迴圈：在節點右上角畫一個小圈，否則兩點重合畫不出東西。
            c = self.src.pos()
            loop = QRectF(c.x() + self.src.w - 18, c.y() - 26, 40, 40)
            self._path = QPainterPath()
            self._path.addEllipse(loop)
            self._head = QPolygonF()
            self._set_label_rect(loop.center(), 120.0)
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
        # 標籤可以用的寬度：水平的線只有節點之間那段空隙，超過就會被節點蓋住；
        # 其他方向旁邊是空的，可以寬一點，少折幾行。
        horizontal = abs(p2.x() - p1.x()) > abs(p2.y() - p1.y())
        self._set_label_rect(mid, max(64.0, abs(p2.x() - p1.x()) - 8.0)
                             if horizontal else 150.0)

    def _set_label_rect(self, mid: QPointF, max_w: float):
        """標籤的框。**字一律畫完**，太長就換行。"""
        if not self.edge.label:
            self._label_rect = QRectF(mid, mid)
            return
        f = edge_font()
        fm = QFontMetricsF(f)
        w = min(max_w, fm.horizontalAdvance(self.edge.label) + 12.0)
        h = _text_h(self.edge.label, w - 8.0, f) + 6.0
        self._label_rect = QRectF(mid.x() - w / 2.0, mid.y() - h / 2.0, w, h)
        if self.label_item is not None:
            self.label_item.sync()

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


class EdgeLabelItem(QGraphicsItem):
    """連線的標籤，**畫在節點上面**。

    跟線畫在同一層的話，分岔的斜線走得比較近時標籤會被節點蓋掉，字就不見了。
    自己不吃滑鼠，點擊照樣落到底下的東西；雙擊由 `FlowScene` 認出來改標籤。
    """

    def __init__(self, edge_item: EdgeItem, parent=None):
        super().__init__(parent)
        self.edge_item = edge_item
        self.setZValue(3)
        self.setAcceptedMouseButtons(Qt.NoButton)
        edge_item.label_item = self

    def sync(self):
        self.prepareGeometryChange()
        self.update()

    def boundingRect(self) -> QRectF:
        return self.edge_item._label_rect.adjusted(-1, -1, 1, 1)

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing, True)
        f = edge_font()
        painter.setFont(f)
        r = self.edge_item._label_rect
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(T.BG)))
        painter.drawRoundedRect(r, 4, 4)
        painter.setPen(QPen(QColor(T.TEXT_2)))
        label = self.edge_item.edge.label
        text_r = r.adjusted(4, 0, -4, 0)
        painter.drawText(text_r, _wrap_flags(label, text_r.width(), f), label)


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
    hi = max(item.w, item.h)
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
        sizes = {}
        for n in self.flow.nodes:
            w, h, _rect = node_geometry(n)
            sizes[n.id] = (w, h)
        relieve_overlaps(self.flow.nodes, sizes)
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
            if e.label:
                self.addItem(EdgeLabelItem(item))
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
                if isinstance(it, EdgeLabelItem):
                    it = it.edge_item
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
        self._zoomable = False
        self._preview_h = None
        self.btn_zoom = None
        if not interactive:
            self.setInteractive(False)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        else:
            self.setDragMode(QGraphicsView.RubberBandDrag)
            self._zoomable = True

    def enable_enlarge(self, min_h: int, max_h: int):
        """URD 卡片裡的預覽：角落一顆「放大檢視」，雙擊也打開。

        預覽要塞進一張卡片，圖一大字就小。看不清楚時要有一步就能放大的路，
        而不是叫使用者去按「編輯」—— 那裡改得到東西，只是想看的人會怕改壞。
        """
        self._preview_h = (min_h, max_h)
        self.setMinimumHeight(min_h)
        self.setMaximumHeight(max_h)
        self.btn_zoom = QPushButton(tr("放大檢視"), self)
        self.btn_zoom.setObjectName("Pill")
        self.btn_zoom.setCursor(Qt.PointingHandCursor)
        self.btn_zoom.setToolTip(tr("開一個大視窗看完整的流程圖，可以放大縮小"))
        self.btn_zoom.clicked.connect(self._open_viewer)
        self._open_timer = QTimer(self)
        self._open_timer.setSingleShot(True)
        self._open_timer.timeout.connect(self._open_viewer)

    def _open_viewer(self):
        from .flow_editor import view_flow
        view_flow(self.scene_obj.flow, parent=self.window())

    def mouseDoubleClickEvent(self, e):
        if self.btn_zoom is not None:
            # 延後：不在這個 widget 自己的滑鼠事件裡開巢狀事件迴圈（鐵則 14）。
            self._open_timer.start(0)
            e.accept()
            return
        super().mouseDoubleClickEvent(e)

    def zoom_by(self, factor: float):
        s = self.transform().m11() * factor
        if 0.2 <= s <= 4.0:
            self.scale(factor, factor)

    def wheelEvent(self, e):
        # 跟瀏覽器、Office 同一個手勢：Ctrl＋滾輪縮放，單獨滾輪照常捲動。
        if self._zoomable and e.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)
            e.accept()
            return
        if self.btn_zoom is not None:
            # 卡片裡的預覽不吃滾輪，整頁才捲得下去。
            e.ignore()
            return
        super().wheelEvent(e)

    def _fit_preview_height(self):
        """預覽的高度跟著圖的比例走，瘦長的圖才不會被塞進扁扁的框裡。"""
        if self._preview_h is None or self.width() <= 0:
            return
        r = self.scene_obj.itemsBoundingRect().adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        if r.width() <= 0:
            return
        scale = min(1.0, self.width() / r.width())
        h = max(self._preview_h[0],
                min(self._preview_h[1], int(r.height() * scale) + self._zoom_band() + 4))
        if self.height() != h:
            self.setFixedHeight(h)

    def _zoom_band(self) -> int:
        """「放大檢視」那顆按鈕佔掉的高度。圖要畫在它底下，不能被它蓋住。"""
        if self.btn_zoom is None:
            return 0
        return self.btn_zoom.sizeHint().height() + T.S2 * 2

    def fit(self):
        r = self.scene_obj.itemsBoundingRect().adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        band = self._zoom_band()
        if band and r.isValid():
            # 先用「扣掉按鈕之後的高度」算出縮放比，再把這段高度換算回圖上的單位。
            avail = max(1, self.height() - band)
            s = min(1.0, self.width() / r.width(), avail / r.height())
            r = r.adjusted(0, -band / s, 0, 0)
            self.setSceneRect(r)
        if r.isValid():
            self.fitInView(r, Qt.KeepAspectRatio)
            # 圖比視窗小的時候不要放大 —— 放大只會讓字變糊。
            if self.transform().m11() > 1.0:
                self.resetTransform()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_preview_height()
        if not self._interactive and not self._zoomable:
            self.fit()
        if self.btn_zoom is not None:
            self.btn_zoom.adjustSize()
            self.btn_zoom.move(self.width() - self.btn_zoom.width() - T.S2, T.S2)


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
