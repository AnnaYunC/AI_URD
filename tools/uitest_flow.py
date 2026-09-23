"""流程圖的離屏驗收：解析 / 序列化 / 排版 / 編輯操作 / 匯出圖片。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_flow.py

為什麼需要這一支：流程圖是**唯一一個「圖」與「文字」可能不同步**的功能。
不同步不會拋錯，只會讓匯出的內容跟畫面上看到的不一樣 —— 那正是這個專案
最不能發生的事。所以每一項編輯操作做完都要驗一次「序列化回去再讀出來
還是同一張圖」。

字型庫是空的（offscreen）也能跑：這裡驗的是資料，不是版面。
只有最後的「圖片不是全白」需要字型，沒有字型時會自動跳過並說明。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# 有真實平台就用真實平台（圖片內容的檢查需要字型）；沒有才退回 offscreen。
if not os.environ.get("QT_QPA_PLATFORM"):
    pass

from PyQt5.QtGui import QFontDatabase                        # noqa: E402
from PyQt5.QtWidgets import QApplication                     # noqa: E402

from ai import mockdata                                      # noqa: E402
from core import mermaid as MM                               # noqa: E402

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s %s" % (what, detail))


def samples():
    out = [mockdata.NARRATIVE[k]["value"] for k in ("as_is_flow", "to_be_flow")
           if k in mockdata.NARRATIVE]
    for req in mockdata.DETAILS.values():
        if req.get("flow_mermaid"):
            out.append(req["flow_mermaid"])
    return out


def test_roundtrip():
    print("[解析與序列化]")
    for i, text in enumerate(samples()):
        flow = MM.parse(text)
        check(flow is not None, "樣本 %d 可解析" % i)
        if flow is None:
            continue
        MM.auto_layout(flow)
        once = MM.dumps(flow)
        again = MM.parse(once)
        check(again is not None, "樣本 %d 序列化後可再解析" % i)
        if again is None:
            continue
        check(MM.dumps(again) == once, "樣本 %d 往返穩定" % i)
        check(len(again.nodes) == len(flow.nodes) and len(again.edges) == len(flow.edges),
              "樣本 %d 節點與連線數不變" % i)
        check(all(n.placed for n in again.nodes), "樣本 %d 座標有被保留" % i)
        check("urd-layout" not in MM.strip_layout(once), "樣本 %d 可產出乾淨 Mermaid" % i)


def test_reject():
    print("\n[看不懂的要回 None，不能吃掉內容]")
    check(MM.parse("flowchart LR\n subgraph A\n X-->Y\n end") is None, "subgraph 回 None")
    check(MM.parse("sequenceDiagram\n A->>B: hi") is None, "非 flowchart 回 None")
    check(MM.parse("這只是一段文字") is None, "純文字回 None")
    check(MM.parse("") is not None, "空字串回空 Flow 而不是 None")


def test_node_named_end():
    """**節點取名 `End` 不可以讓整張圖失效。**

    2026-09-23 真實產出踩到：AI 畫的 to-be 流程圖終點寫成
    `End([完成 SSP 更新且津貼生效])`，而 `end` 是 Mermaid 關閉 subgraph
    關閉 subgraph 的關鍵字 —— 舊的判斷式把「以 subgraph 或 end 開頭」
    `parse()` 回 None，匯出**靜默退回一段 Mermaid 原始碼**。

    最諷刺的是這個坑是我們自己挖的：`p3b_narrative.md` 明文要求
    「一定要有起點與終點」，而終點節點取名 End 再自然不過。

    關鍵字只有**單獨成行**時才算，所以兩個方向都要驗：End 節點要能畫，
    真正的 subgraph／end 仍然要退回文字（那是 §10 第 9 項的決定）。
    """
    print("\n[節點取名 End]")
    flow = MM.parse("flowchart LR\n  S([開始]) --> A[做事]\n  A --> End([完成])\n")
    check(flow is not None, "**終點節點叫 End，整張圖仍然解析得出來**")
    if flow is not None:
        check(len(flow.nodes) == 3 and len(flow.edges) == 2,
              "節點與邊的數量正確",
              "%d 節點 / %d 邊" % (len(flow.nodes), len(flow.edges)))
        check(any(n.id == "End" for n in flow.nodes), "End 真的變成一個節點")
        check(MM.parse(MM.dumps(flow)) is not None, "序列化回去還讀得回來")

    check(MM.parse("flowchart LR\n  A --> ENDING[尾聲]\n") is not None,
          "以 end 開頭的其他識別字（ENDING）也不受影響")
    check(MM.parse("flowchart LR\n subgraph X\n A-->B\n end\n") is None,
          "真正的 subgraph 仍然退回文字（寧可讓人用文字改，也不要吃掉一半）")
    check(MM.parse("flowchart LR\n A --> B\n end\n") is None,
          "單獨成行的 end 仍然當成關鍵字")


def test_dialects():
    """AI 實際寫得出來的 Mermaid 方言都要畫得出圖。

    **這一整組守的是「使用者看到程式碼而不是圖」。** parse() 回 None 時
    匯出會靜默退回 Mermaid 原始碼 —— 不拋錯、不留 log，只是圖沒了。
    2026-09-02 公司實測就是這個症狀（「不是所有的流程圖都轉成圖片」）。
    """
    print("\n[AI 寫得出來的方言都要解析得動]")
    cases = [
        ("鏈式連線 A --> B --> C", "flowchart LR\n A[收件] --> B[審核] --> C[入帳]", 3, 2),
        ("分號結尾", "graph TD;\n A[收件] --> B[審核];\n B --> C[入帳];", 3, 2),
        ("省略方向", "flowchart\n A --> B", 2, 1),
        ("鏈式帶標籤",
         "flowchart TD\n A[申請] --> B{核准?}\n B -- 是 --> C[入系統] --> D[通知]\n"
         " B -- 否 --> A", 4, 4),
        ("pipe 標籤", "flowchart LR\n A --> |是| B\n A -->|否| C", 3, 2),
        ("虛線與粗線", "flowchart LR\n A -. 補件 .-> B\n B ==> C\n C == 是 ==> D", 4, 3),
        ("平行四邊形／六角／不對稱",
         "flowchart LR\n A[/輸入/] --> B{{子流程}} --> C>備註] --> D(((結束)))", 4, 3),
        ("classDef / class / direction",
         "flowchart LR\n A --> B\n classDef hot fill:#f00;\n class A hot;", 2, 1),
    ]
    for name, text, n_nodes, n_edges in cases:
        flow = MM.parse(text)
        check(flow is not None, "%s 解析得動" % name)
        if flow is None:
            continue
        check(len(flow.nodes) == n_nodes and len(flow.edges) == n_edges,
              "%s 節點／連線數正確" % name,
              "得到 %d/%d，期望 %d/%d"
              % (len(flow.nodes), len(flow.edges), n_nodes, n_edges))
        again = MM.parse(MM.dumps(flow))
        check(again is not None and len(again.edges) == n_edges,
              "%s 往返後不掉連線" % name)

    br = MM.parse("flowchart LR\n A[人資收到<br/>需求單] --> B[確認]")
    check(br is not None and br.nodes[0].text == "人資收到 需求單",
          "節點文字的 <br/> 被換成空白",
          "" if br is None else br.nodes[0].text)
    lab = MM.parse("flowchart TD\n A --> B -- 是 --> C")
    check(lab is not None and [e.label for e in lab.edges] == ["", "是"],
          "鏈式中間的標籤掛在正確的那一段上")


def test_link_mode():
    """連線模式：點兩個節點要真的連起來，而且不可以炸掉。

    這一項守的是 2026-09-02 公司實測的當機：

        RuntimeError: wrapped C/C++ object of type NodeItem has been deleted

    根因是「在 item 自己的滑鼠事件裡 emit，接收端 rebuild 把它 delete 掉」。
    所以這裡**必須走真實的滑鼠事件**（QTest.mouseClick），不能直接呼叫
    `_on_node_clicked` —— 那條捷徑永遠不會重現這個 bug。

    負向控制（2026-09-02 實測）：把 `mousePressEvent` 改回「先 emit 再
    呼叫 super()」，這支工具會直接**整個行程掛掉**（exit -1073740791），
    traceback 與公司現場那份一字不差。異常是從 C++ 呼叫回 Python 的
    虛擬函式裡拋出來的，Python 端的 try/except 攔不到 —— 所以
    「跑得完」本身就是這一項的判準。
    """
    print("\n[連線模式（守 NodeItem 被刪掉的當機）]")
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    from ui.widgets.flow_editor import FlowEditorDialog

    dlg = FlowEditorDialog("flowchart LR\n A[甲] --> B[乙]\n C[丙]")
    dlg.show()
    QTest.qWaitForWindowExposed(dlg)
    dlg.view.fit()
    QApplication.processEvents()

    def click(nid):
        item = dlg.view.scene_obj.nodes[nid]
        p = dlg.view.mapFromScene(item.center())
        QTest.mouseClick(dlg.view.viewport(), Qt.LeftButton, Qt.NoModifier,
                         QPoint(int(p.x()), int(p.y())))
        QApplication.processEvents()          # 延後的訊號在這裡才真的送出

    dlg._on_tool("link")
    check(dlg._mode == "link", "按下連線後進入連線模式")
    crashed = ""
    try:
        click("B")
        click("C")
    except RuntimeError as e:                 # noqa: BLE001
        crashed = str(e)
    check(not crashed, "點兩個節點不會炸掉", crashed)
    check(dlg.flow.has_edge("B", "C"), "B -> C 真的連起來了")
    check(MM.parse(MM.dumps(dlg.flow)) is not None, "連完之後序列化回去仍可解析")
    check(dlg._mode != "link", "連完自動退出連線模式")

    # 拖曳不該被當成點擊 —— 否則使用者挪一下節點就變成選了連線起點。
    dlg._on_tool("link")
    item = dlg.view.scene_obj.nodes["A"]
    p = dlg.view.mapFromScene(item.center())
    QTest.mousePress(dlg.view.viewport(), Qt.LeftButton, Qt.NoModifier,
                     QPoint(int(p.x()), int(p.y())))
    QTest.mouseMove(dlg.view.viewport(), QPoint(int(p.x()) + 40, int(p.y()) + 30))
    QTest.mouseRelease(dlg.view.viewport(), Qt.LeftButton, Qt.NoModifier,
                       QPoint(int(p.x()) + 40, int(p.y()) + 30))
    QApplication.processEvents()
    check(dlg._link_src is None, "拖曳節點不會被當成連線起點")
    dlg.close()


def test_layout():
    print("\n[排版]")
    text = "flowchart LR\n" + "\n".join(
        "  N%d[步驟%d] --> N%d[步驟%d]" % (i, i, i + 1, i + 1) for i in range(1, 12))
    flow = MM.parse(text)
    check(flow is not None, "長鏈可解析")
    MM.auto_layout(flow)
    xs = [n.x for n in flow.nodes]
    ys = [n.y for n in flow.nodes]
    width = max(xs) - min(xs) + MM.NODE_W
    check(width < 1200, "12 個節點的長鏈會折行（寬 %d）" % width, "沒折行會排成一直線")
    check(max(ys) > min(ys), "折行後有多列")

    # 使用者拖過的位置不能被新節點打亂
    flow.nodes[0].x, flow.nodes[0].y = 999.0, 888.0
    flow.nodes[0].placed = True
    flow.nodes.append(MM.Node(id="NEW", text="新的"))
    MM.auto_layout(flow)
    check(flow.nodes[0].x == 999.0 and flow.nodes[0].y == 888.0,
          "既有節點的位置不會被重排")
    check(flow.node("NEW").placed, "新節點有拿到位置")


def test_edit_ops():
    print("\n[編輯操作後仍然只有一份真相]")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from ui.widgets.flow_editor import FlowEditorDialog

    dlg = FlowEditorDialog(mockdata.NARRATIVE["as_is_flow"]["value"])
    n0 = len(dlg.flow.nodes)

    nid = dlg.flow.new_id()
    dlg.flow.nodes.append(MM.Node(id=nid, text="新步驟", placed=True, x=10, y=10))
    dlg._reload_scene()
    check(len(dlg.flow.nodes) == n0 + 1, "新增節點")
    check(MM.parse(MM.dumps(dlg.flow)) is not None, "新增後仍可序列化")

    dlg.flow.edges.append(MM.Edge(src="A", dst=nid, label="測試"))
    dlg._reload_scene()
    round_trip = MM.parse(MM.dumps(dlg.flow))
    check(round_trip is not None and round_trip.has_edge("A", nid), "新增連線會寫進字串")
    check(any(e.label == "測試" for e in round_trip.edges), "連線標籤會寫進字串")

    dlg._snapshot()
    dlg.flow.remove_node(nid)
    dlg._reload_scene()
    check(len(dlg.flow.nodes) == n0, "刪除節點")
    check(not any(e.dst == nid for e in dlg.flow.edges), "刪節點會一起刪掉它的連線")

    dlg._undo_once()
    check(len(dlg.flow.nodes) == n0 + 1, "Undo 還原得回來")

    # 取消不能動到原文
    original = mockdata.NARRATIVE["as_is_flow"]["value"]
    dlg2 = FlowEditorDialog(original)
    dlg2.flow.nodes[0].text = "被改掉了"
    check(dlg2.result_text() == original, "沒按套用時 result_text 維持原文")

    # 解析不了的內容要開在原始碼模式且原文不變
    weird = "flowchart LR\n  subgraph S\n    A-->B\n  end"
    dlg3 = FlowEditorDialog(weird)
    check(dlg3._parse_failed, "不支援的語法會標記 parse 失敗")
    check(dlg3.txt.toPlainText() == weird, "不支援的語法原文完整保留")
    for d in (dlg, dlg2, dlg3):
        d.deleteLater()


def test_image():
    print("\n[匯出圖片]")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from export import flow_image

    raw = flow_image.png_bytes(mockdata.NARRATIVE["as_is_flow"]["value"], width=800)
    check(raw is not None and len(raw) > 2000, "產得出 PNG")
    check(flow_image.png_bytes("這不是流程圖") is None, "解析不了要回 None 讓呼叫端降級")

    if not QFontDatabase().families():
        print("  --  跳過「圖片不是全白」：這個環境沒有字型，量了也不準")
        return
    from PyQt5.QtGui import QImage
    img = QImage()
    img.loadFromData(raw)
    ink = sum(1 for x in range(0, img.width(), 5) for y in range(0, img.height(), 5)
              if img.pixelColor(x, y).lightness() < 200)
    check(ink > 100, "圖片有內容（取樣到 %d 個非白點）" % ink)


def test_qt_sizing():
    """QTextDocument（PDF 與 Export inline 預覽）的圖片尺寸。

    守兩件 2026-09-02 公司實測回報的「PDF 圖片會跑版」：

    1. **只給 width 不給 height**：QTextDocument 不會按比例算高度，
       它用圖片的原始像素高 —— 一張 1520x740 的圖寫成 `width="640"`
       會被畫成 640 寬、740 高，整張縱向拉長。
    2. **寬度超出紙張**：A4 直式扣掉左右邊界只剩約 500pt，
       沿用畫面預覽的寬度會讓圖被裁掉右半邊。

    兩件事都不會拋錯，也不會出現在任何 log 裡。
    """
    print("\n[QTextDocument 的圖片尺寸（PDF 跑版）]")
    import re
    app = QApplication.instance() or QApplication(sys.argv[:1])       # noqa: F841
    from export import flow_image, render

    text = mockdata.NARRATIVE["as_is_flow"]["value"]
    got = flow_image.png_sized(text, width=760)
    check(got is not None and got[1] > 0 and got[2] > 0,
          "png_sized 回得出像素尺寸")

    html = render._qt_flow(text, 480)
    m = re.search(r'width="(\d+)"\s+height="(\d+)"', html)
    check(m is not None, "img 同時帶 width 與 height", html[:80])
    if m and got:
        w, h = int(m.group(1)), int(m.group(2))
        want_h = int(round(w * got[2] / float(got[1])))
        check(w <= 480, "寬度不超過呼叫端給的上限（%d）" % w)
        check(abs(h - want_h) <= 1, "高度按原圖比例算（%d，期望 %d）" % (h, want_h))

    check(render._qt_flow(text, 480) != render._qt_flow(text, 900),
          "上限不同就畫得不一樣（PDF 才不會沿用畫面的寬度）")
    check("<pre" in render._qt_flow("這不是流程圖", 480),
          "畫不出來時退回 Mermaid 原始碼，不是空白")


def test_terminals():
    """**流程圖一定要有起點與終點。**

    沒有起訖的流程圖，讀的人無法判斷「這是完整的流程，還是被截斷的一段」。
    提示詞已經要求 AI 自己畫，但提示詞不是保證（§4.3），所以 engine 本地補。
    這裡兩層都驗。
    """
    print("\n[起訖節點]")
    flow = MM.parse(mockdata.NARRATIVE["as_is_flow"]["value"])
    n = MM.ensure_terminals(flow)
    check(n == 2, "沒有起訖時補兩個（補了 %d）" % n)
    terms = [x.text for x in flow.nodes if x.shape == MM.SHAPE_TERMINAL]
    check(terms == ["開始", "結束"], "起訖各一個且順序正確（%s）" % terms)
    check(MM.parse(MM.dumps(flow)) is not None, "補完仍然是合法 Mermaid")
    check(MM.ensure_terminals(MM.parse(MM.dumps(flow))) == 0, "冪等：不會重複補")

    own = MM.parse("flowchart LR\n  S([收到申請]) --> A[填單]\n  A --> E([結案])")
    check(MM.ensure_terminals(own) == 0, "AI 自己畫了起訖就不蓋掉",
          "它取的名字通常比「開始」更有資訊")

    loop = MM.parse("flowchart LR\n  A[甲] --> B[乙]\n  B --> A")
    check(MM.ensure_terminals(loop) == 0, "純迴圈不硬補",
          "找不到入度 0 的節點，硬指一個起點會是錯的")

    en = MM.parse("flowchart LR\n  A[Fill form] --> B[Approve]")
    MM.ensure_terminals(en, "en")
    check([x.text for x in en.nodes if x.shape == MM.SHAPE_TERMINAL] == ["Start", "End"],
          "字樣跟著輸出語言走")

    prompt = open(os.path.join(ROOT, "ai", "prompts", "p3b_narrative.md"),
                  encoding="utf-8").read()
    check("一定要有起點與終點" in prompt, "提示詞也有要求（兩層防護，缺一不可）")


def test_alt_text():
    """匯出的圖片要有**說得出內容**的替代文字，而且原始碼要一起帶走。

    `alt="flow diagram"` 等於什麼都沒寫。匯出的 HTML 會離開這個工具，
    圖旁邊沒有 UI 可以說明它是 as-is 還是 to-be；圖片載不出來時
    讀者也該還看得到內容。摘要是本地從同一份 Mermaid 算的，
    所以不可能跟圖不一致。
    """
    print("\n[匯出的替代文字與原始碼]")
    from export import render

    text = mockdata.NARRATIVE["as_is_flow"]["value"]
    desc = MM.summarize(text)
    check("步驟" in desc, "摘要說得出步驟數（%s）" % desc)
    check("判斷點" in desc, "有分岔時摘要說得出判斷點")
    check(MM.summarize("這不是流程圖") == "", "解析不了回空字串，不要硬掰")

    html = render._html_flow(text, "As-Is Flow Diagram")
    check("alt=\"As-Is Flow Diagram" in html or "flow diagram" not in html,
          "alt 帶欄位名稱而不是 flow diagram")
    check("<figcaption>" in html, "有圖說")
    check("流程圖原始碼" in html and "flowchart LR" in html,
          "Mermaid 原始碼一起帶走",
          "只給圖等於把 canonical 留在工具裡")
    check("urd-layout" not in html, "帶走的原始碼是乾淨的標準 Mermaid")


def main() -> int:
    app = QApplication(sys.argv[:1])                        # noqa: F841
    test_roundtrip()
    test_reject()
    test_node_named_end()
    test_dialects()
    test_layout()
    test_link_mode()
    test_edit_ops()
    test_image()
    test_qt_sizing()
    test_terminals()
    test_alt_text()
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("流程圖全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
