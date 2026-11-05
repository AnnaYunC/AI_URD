"""長文字有沒有地方看得到全文。

守的是**不拋錯**的失敗（2026-11-05 使用者回報「致命傷」）：表格與流程圖節點的字
太長就變成「…」，按兩下、按編輯都看不到全文，匯出的流程圖圖片裡更是直接消失。
程式一切正常、畫面也整齊，只有讀的人知道少了字。

規則：**文字可以預設精簡，但一定要一步就看得到全文。**

* 流程圖：字一律畫完，節點跟著長大，畫面、編輯器、匯出的圖走同一個 scene。
* 表格：換行，超過行數點一下展開；編輯時用多行輸入框。
* 匯出：表格與文字一個字都不能少。

字型度量有意義才量得到「放不放得下」，所以這支走真實平台（testrun 的 REAL_PLATFORM）。
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                            # noqa: BLE001
    pass

FAILS = []
LONG = "這是一段很長的內容用來測試文字是否會被截斷而且使用者是否看得到全文，" * 3
NODE = "很長的節點文字用來測試流程圖節點到底能顯示多少個字會不會被截斷看不到完整內容"
LABEL = "一段很長的連線標籤文字一段很長的連線標籤文字"
LONG_FLOW = ("flowchart LR\n  S([%s]) --> A[%s]\n  A --> D{%s}\n  D -- %s --> E([%s])\n"
             "  D -- 否 --> F[短步驟]\n" % (NODE, NODE, NODE, LABEL, NODE))
SHORT_FLOW = "flowchart LR\n  S([開始]) --> A[填寫申請單]\n  A --> D{主管核准?}\n  D -- 是 --> E([結束])\n"


def check(ok: bool, what: str, detail: str = ""):
    print("  [%s] %s%s" % ("OK" if ok else "NG", what, ("  " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(what)


# --------------------------------------------------------------------------
def test_flow_nodes(app):
    from PyQt5.QtCore import QRectF
    from PyQt5.QtGui import QFontMetricsF
    from core import mermaid as MM
    from ui.widgets import flow_canvas as FC

    print("流程圖節點：")
    flow = MM.parse(SHORT_FLOW)
    for n in flow.nodes:
        w, h, _r = FC.node_geometry(n)
        check((w, h) == (MM.NODE_W, MM.NODE_H), "短文字維持原本大小：%s" % n.text, "%sx%s" % (w, h))

    flow = MM.parse(LONG_FLOW)
    MM.auto_layout(flow)
    scene = FC.FlowScene(flow, interactive=False)
    f = FC.node_font()
    fm = QFontMetricsF(f)
    for item in scene.nodes.values():
        text = item.node.text
        rect = item._text_rect
        need = fm.boundingRect(QRectF(0, 0, rect.width(), 100000),
                               FC._wrap_flags(text, rect.width(), f), text).height()
        check(need <= rect.height() + 0.5, "「%s…」的字全部放得進文字框" % text[:6],
              "%.0f > %.0f" % (need, rect.height()))
        check(item.outline().boundingRect().contains(rect.translated(0, 0)),
              "文字框沒有超出節點", str(rect))
        if item.node.shape == MM.SHAPE_DECISION:
            corners = (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight())
            check(all(item.outline().contains(c) for c in corners),
                  "判斷節點的字在菱形裡面，沒有壓到斜邊")
    items = list(scene.nodes.values())
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            check(not a.sceneBoundingRect().intersects(b.sceneBoundingRect()),
                  "%s 跟 %s 沒有疊在一起" % (a.node.id, b.node.id))

    # 同一層的分支都很長：長大之後會壓到彼此，要被推開
    big = NODE * 3
    stacked = MM.parse("flowchart LR\n  A[起] --> B[%s]\n  A --> C[%s]\n  A --> D[%s]\n" % (big, big, big))
    MM.auto_layout(stacked)
    sc = FC.FlowScene(stacked, interactive=False)
    its = [sc.nodes[k] for k in "BCD"]
    check(not any(a.sceneBoundingRect().intersects(b.sceneBoundingRect())
                  for i, a in enumerate(its) for b in its[i + 1:]),
          "同一層的長節點互相推開，不會疊在一起")

    # 連線標籤：長標籤要換行，而且不能被節點蓋住（節點畫在線上面）
    lab = [e for e in scene.edges if e.edge.label == LABEL][0]
    r = lab._label_rect
    tw = r.width() - 8
    need = QFontMetricsF(FC.edge_font()).boundingRect(
        QRectF(0, 0, tw, 100000), FC._wrap_flags(LABEL, tw, FC.edge_font()), LABEL).height()
    check(need <= r.height(), "長連線標籤的字全部放得進框")
    check(lab.label_item is not None and lab.label_item.scene() is scene and
          lab.label_item.zValue() > lab.src.zValue(),
          "長連線標籤畫在節點上面，不會被蓋住")
    check(lab.label_item.boundingRect().contains(r), "標籤的繪製範圍包得住整段字")

    # 匯出走同一個 scene：圖要跟著變高，不是把字截掉
    tall = FC.render_flow_image(LONG_FLOW, width=1100)
    short = FC.render_flow_image(SHORT_FLOW, width=1100)
    check(tall is not None and short is not None and
          tall.height() / tall.width() > short.height() / short.width(),
          "匯出的圖跟著長高")

    # 拖曳後存回的座標是「一般大小的基準點」，不是長大後的左上角
    flow = MM.parse(LONG_FLOW)
    MM.auto_layout(flow)
    y0 = next(n for n in flow.nodes if n.id == "A").y
    sc = FC.FlowScene(flow, interactive=True)
    it = sc.nodes["A"]
    it.setPos(it.pos())                # 沒移動不會發 change；實際移一點
    it.setPos(it.pos().x(), it.pos().y() + 10)
    check(abs(it.node.y - (y0 + 10)) < 0.01 or abs(it.center().y() - (it.node.y + MM.NODE_H / 2.0)) < 0.01,
          "移動節點後，座標還是以節點中心為準")
    again = MM.parse(MM.dumps(flow))
    sc2 = FC.FlowScene(again, interactive=False)
    check(abs(sc2.nodes["A"].center().y() - it.center().y()) < 1.0,
          "存檔再打開，節點位置不會飄")


def test_flow_views(app):
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    from ui import tab_urd as U
    from ui.widgets import flow_editor as FE

    print("流程圖預覽與放大：")
    view = U.flow_preview(LONG_FLOW)
    view.resize(725, 300)
    view.show(); app.processEvents()
    check(view.btn_zoom is not None and view.btn_zoom.isVisible(), "預覽有「放大檢視」")
    # 寬的、高的圖都要驗：按鈕不能蓋住任何節點
    from core import mermaid as MM
    many = "flowchart LR\n" + "\n".join("  N%d[步驟%d] --> N%d[步驟%d]" % (i, i, i + 1, i + 1)
                                         for i in range(11))
    for name, text, size in (("長文字", LONG_FLOW, (725, 300)), ("一般", many, (725, 300)),
                             ("窄視窗", many, (420, 300))):
        v = U.flow_preview(text)
        v.resize(*size)
        v.show(); app.processEvents(); app.processEvents()
        btn = v.btn_zoom.geometry()
        hit = [n.node.id for n in v.scene_obj.nodes.values()
               if v.mapFromScene(n.sceneBoundingRect()).boundingRect().intersects(btn)]
        check(not hit, "%s：「放大檢視」沒有蓋住節點" % name, str(hit))
        v.close()
    opened = []
    real = FE.FlowViewerDialog.exec_
    FE.FlowViewerDialog.exec_ = lambda self: opened.append(self) or 0
    try:
        view.btn_zoom.click(); app.processEvents()
        check(len(opened) == 1, "按「放大檢視」打得開")
        _real_double_click(view.viewport(), QPoint(50, 150))
        QTest.qWait(30)
        check(len(opened) == 2, "雙擊預覽也打得開（使用者本來就會雙擊）")
    finally:
        FE.FlowViewerDialog.exec_ = real
    dlg = opened[0]
    dlg.show(); app.processEvents()
    before = dlg.view.transform().m11()
    dlg._zoom_in(); app.processEvents()
    check(dlg.view.transform().m11() > before, "可以放大")
    dlg.view.fit(); app.processEvents()
    check(not dlg.view.isInteractive(), "放大視窗是唯讀的")
    node = next(iter(dlg.view.scene_obj.nodes.values())).node
    node.text = "改過"
    check(view.scene_obj.flow.nodes[0].text != "改過", "放大視窗用的是複本，動不到卡片的資料")
    dlg.close(); view.close()

    # 改節點文字：多行框，換行存回去變空白（Mermaid 一個節點只能一行）
    ed = FE.FlowEditorDialog(LONG_FLOW)
    calls = []

    def fake(_p, _t, _l, text=""):
        calls.append(text)
        return "第一行\n第二行", True
    real_ml = FE.QInputDialog.getMultiLineText
    FE.QInputDialog.getMultiLineText = staticmethod(fake)
    try:
        ed._rename_node("A")
        check(calls and calls[0] == NODE, "改節點文字時，框裡是完整的全文", str(calls)[:40])
        check(ed.flow.node("A").text == "第一行 第二行", "換行存回去變空白", ed.flow.node("A").text)
        from core import mermaid as MM
        check(MM.parse(MM.dumps(ed.flow)) is not None, "存回去的 Mermaid 解析得了")
    finally:
        FE.QInputDialog.getMultiLineText = real_ml
    ed.reject()


# --------------------------------------------------------------------------
def _real_double_click(w, pos):
    """真的滑鼠雙擊送出的完整事件序列：按、放、雙擊、放。

    `QTest.mouseDClick` 只送其中一部分，而「點一下展開」會不會被雙擊的第二下
    收回去，正好要看完整序列才測得出來。
    """
    from PyQt5.QtCore import QEvent, Qt
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtWidgets import QApplication
    g = w.mapToGlobal(pos)
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton),
                          (QEvent.MouseButtonRelease, Qt.NoButton),
                          (QEvent.MouseButtonDblClick, Qt.LeftButton),
                          (QEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(w, QMouseEvent(kind, pos, g, Qt.LeftButton, buttons, Qt.NoModifier))


def _card(key, value):
    from core.schema import SECTIONS, Field
    from ui import tab_urd as U
    spec = next(f for s in SECTIONS for f in s.fields if f.key == key)
    c = U.FieldCard(spec, Field(value=value, source="extracted"))
    c.resize(760, 500)
    return c


def test_tables(app):
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtGui import QColor, QFontMetrics
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication, QPlainTextEdit, QPushButton, QTableWidget

    print("表格（User Roles／Business KPI）：")
    for key, cols in (("roles", 4), ("business_kpi", 3)):
        value = [[LONG + str(c) for c in range(cols)], ["短"] * cols]
        card = _card(key, value)
        card.show(); app.processEvents()
        tb = card.findChild(QTableWidget)
        fm = QFontMetrics(tb.font())
        h0, h1 = tb.rowHeight(0), tb.rowHeight(1)
        check(tb.wordWrap(), "%s：文字會換行" % key)
        check(h0 > h1, "%s：長內容那一列比較高" % key, "%d vs %d" % (h0, h1))
        check(h0 <= h1 + (tb.READ_LINES - 1) * fm.lineSpacing(),
              "%s：閱讀時最多 %d 行，表格還掃得完" % (key, tb.READ_LINES))
        check(tb.height() >= tb.horizontalHeader().height() + h0 + h1, "%s：整張表都看得到，不用在裡面捲" % key)
        btn = [b for b in card.findChildren(QPushButton) if b.isVisible() and b.text() == "全部展開"]
        check(len(btn) == 1, "%s：有字沒顯示完時出現「全部展開」" % key)

        # 使用者本來就會雙擊：雙擊要展開，不能開了又關
        y = tb.rowViewportPosition(0) + 5
        _real_double_click(tb.viewport(), QPoint(30, y))
        app.processEvents()
        full = tb.rowHeight(0)
        lines = tb._row_lines(0)
        check(full >= h1 + (lines - 1) * fm.lineSpacing(), "%s：雙擊整列展開" % key, "%d" % full)
        check(lines > tb.READ_LINES, "%s：這一列真的有超過行數" % key, str(lines))
        QTest.mouseClick(tb.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(30, y))
        app.processEvents()
        check(tb.rowHeight(0) == h0, "%s：再點一下收回去" % key)

        btn[0].click(); app.processEvents()
        check(tb.rowHeight(0) == full and btn[0].text() == "全部收合", "%s：全部展開" % key)
        btn[0].click(); app.processEvents()
        check(tb.rowHeight(0) == h0 and btn[0].text() == "全部展開", "%s：全部收合" % key)
        check(tb.item(0, 0).toolTip() == value[0][0], "%s：滑鼠移上去也有全文" % key)

        # 欄寬變了列高要跟著走
        tb.setColumnWidth(0, tb.columnWidth(0) + 60)
        app.processEvents()
        tb.setColumnWidth(0, tb.columnWidth(0) - 60)
        app.processEvents()
        check(tb.rowHeight(0) == h0, "%s：拖欄寬之後列高重算" % key)

        # 編輯模式：整段看得到，編輯器多行
        card._toggle_edit(); app.processEvents()
        tb2 = card.findChild(QTableWidget)
        check(tb2.rowHeight(0) >= h1 + (tb2._row_lines(0) - 1) * fm.lineSpacing(),
              "%s：編輯時每一格整段顯示" % key)
        tb2.editItem(tb2.item(0, 0)); app.processEvents()
        ed = tb2.findChild(QPlainTextEdit)
        check(ed is not None and ed.toPlainText() == value[0][0], "%s：編輯器裡是完整全文" % key)
        if ed is not None:
            check(ed.verticalScrollBar().maximum() == 0, "%s：編輯器不用捲就看得完" % key,
                  str(ed.verticalScrollBar().maximum()))
            # 編輯器要蓋得住底下的舊字：清空之後那塊範圍不該有任何深色的字
            ed.setPlainText("")
            ed.setCursorWidth(0)           # 游標本身也是深色的
            app.processEvents()
            shot = tb2.viewport().grab().toImage()
            g = ed.geometry().adjusted(3, 3, -3, -3)
            dark = sum(1 for yy in range(g.top(), g.bottom(), 2) for xx in range(g.left(), g.right(), 2)
                       if QColor(shot.pixel(xx, yy)).lightness() < 110)
            check(dark < 5, "%s：編輯器不透明，舊字不會浮出來" % key, "深色點 %d" % dark)
            ed.setPlainText("改過的內容")
            QTest.keyClick(ed, Qt.Key_Return)
            app.processEvents()
            check(tb2.item(0, 0).text() == "改過的內容", "%s：Enter 完成編輯" % key, tb2.item(0, 0).text()[:20])
            check(card.fld.value[0][0] == "改過的內容", "%s：改的內容寫回資料" % key)
        card.close()

    # 全都放得下時不該多一顆按鈕
    card = _card("roles", [["短", "短", "短", "短"]])
    card.show(); app.processEvents()
    check(not [b for b in card.findChildren(QPushButton) if b.isVisible() and b.text() == "全部展開"],
          "內容放得下時沒有「全部展開」")
    card.close()


def test_expected_cell(app):
    from PyQt5.QtWidgets import QPlainTextEdit
    from core.schema import Requirement, URDDocument
    from ui import tab_urd as U

    print("需求清單：")
    doc = URDDocument()
    doc.requirements = [Requirement(id="REQ-%02d" % i, item="很長的標題" * 12, description=LONG,
                                    expected_completion_date="2027/1/1，因為" + LONG)
                        for i in range(1, 5)]
    t = U.RequirementTable(doc)
    t.resize(760, 400); t.show(); app.processEvents()
    tb = t.tb
    tb.editItem(tb.item(0, 3)); app.processEvents()
    ed = tb.findChild(QPlainTextEdit)
    check(ed is not None and ed.toPlainText() == doc.requirements[0].expected_completion_date,
          "EXPECTED 編輯器裡是完整全文")
    if ed is not None:
        check(ed.height() >= 120 and ed.width() >= 280, "EXPECTED 的編輯器比格子大，打字看得到內容",
              "%dx%d" % (ed.width(), ed.height()))
        check(tb.viewport().rect().contains(ed.geometry()), "編輯器沒有跑出表格外")
    t.close()

    # 「雙擊看全文」的提示要看得到，不能壓在表格上
    from PyQt5.QtWidgets import QLabel
    tab = U.URDTab()
    tab.resize(1200, 800)
    tab.set_document(doc)
    tab.show(); app.processEvents()
    tab.show_section("req_list")
    for _ in range(4):
        app.processEvents()
    hint = [x for x in tab.findChildren(QLabel) if x.text() == "雙擊任一列看完整內容" and x.isVisible()]
    table = [x for x in tab.findChildren(U.RequirementTable) if x.isVisible()]
    check(len(hint) == 1 and len(table) == 1, "需求清單看得到「雙擊看全文」的提示")
    if hint and table:
        bottom = table[0].mapToGlobal(table[0].rect().bottomLeft()).y()
        check(hint[0].mapToGlobal(hint[0].rect().topLeft()).y() >= bottom,
              "提示在表格下面，沒有壓到最後一列")
        from PyQt5.QtTest import QTest
        QTest.qWait(300)
        check(table[0].height() >= table[0].tb.height(), "卡片包得住整張表，最後一列沒有被切掉",
              "%d < %d" % (table[0].height(), table[0].tb.height()))
    tab.close()


# --------------------------------------------------------------------------
def test_exports(app):
    from core.schema import SECTIONS, Field, Requirement, URDDocument, Source
    from export import docx_writer, pdf_writer, render

    print("匯出：")
    doc = URDDocument()
    marks = []

    def mark(s):
        m = "END%03d" % len(marks)
        marks.append(m)
        return s + m

    for s in SECTIONS:
        for fs in s.fields:
            if fs.kind == "text":
                doc.fields[fs.key] = Field(value=mark(LONG * 4), source="extracted")
            elif fs.kind == "list":
                doc.fields[fs.key] = Field(value=[mark(LONG)], source="extracted")
            elif fs.kind == "table":
                doc.fields[fs.key] = Field(value=[[mark(LONG) for _c in fs.columns]], source="extracted")
            elif fs.kind == "mermaid":
                doc.fields[fs.key] = Field(value=LONG_FLOW, source="extracted")
    doc.requirements = [Requirement(id="REQ-01", item=mark("長標題" * 12), description=mark(LONG * 2),
                                    expected_completion_date=mark("2027/1/1，" + LONG),
                                    scenario_description=mark(LONG * 2), flow_mermaid=LONG_FLOW)]

    tmp = tempfile.mkdtemp(prefix="urd_longtext_")
    dp = os.path.join(tmp, "a.docx")
    docx_writer.write(doc, dp)
    dx = re.sub(r"<[^>]+>", "", zipfile.ZipFile(dp).read("word/document.xml").decode("utf8"))
    outs = {"Markdown": render.to_markdown(doc), "HTML": render.to_html(doc), "Word": dx}
    for name, text in outs.items():
        miss = [m for m in marks if m not in text]
        check(not miss, "%s：每一段都完整" % name, str(miss[:5]))
        check("…" not in text, "%s：沒有被截斷的「…」" % name)

    pp = os.path.join(tmp, "a.pdf")
    pdf_writer.write(doc, pp)
    import pypdf
    pdf = re.sub(r"\s+", "", "".join((p.extract_text() or "") for p in pypdf.PdfReader(pp).pages))
    # PDF 抽字時數字可能抽壞，只比「END」出現的次數
    check(pdf.count("END") >= len(marks), "PDF：每一段都完整", "%d < %d" % (pdf.count("END"), len(marks)))
    check("…" not in pdf, "PDF：沒有被截斷的「…」")

    # 追問表的「已知內容」：只有文件佐證的欄位才會列
    doc2 = URDDocument()
    doc2.sources = [Source(id="D1", kind="document", title="a.md")]
    from core.schema import Evidence
    doc2.fields["background"] = Field(value=mark(LONG * 4), source="extracted",
                                      evidence=[Evidence(line_ref="D1-0001", quote="x")])
    qp = os.path.join(tmp, "q.docx")
    docx_writer.write_qa_sheet(doc2, qp)
    qx = re.sub(r"<[^>]+>", "", zipfile.ZipFile(qp).read("word/document.xml").decode("utf8"))
    if doc2.is_document_only(doc2.fields["background"].evidence):
        check(marks[-1] in qx, "追問表的「已知內容」是完整全文")
    else:
        check(False, "測試資料沒有走到追問表的「已知內容」")


def main() -> int:
    from PyQt5.QtWidgets import QApplication
    from ui import theme as T
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setPalette(T.palette())
    T.apply_scale(1.0)
    app.setFont(T.app_font())
    app.setStyleSheet(T.qss())

    test_flow_nodes(app)
    test_flow_views(app)
    test_tables(app)
    test_expected_cell(app)
    test_exports(app)

    if FAILS:
        print("\n%d 項沒過：" % len(FAILS))
        for f in FAILS:
            print("  - " + f)
        return 1
    print("\n長文字全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
