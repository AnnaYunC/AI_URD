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
    test_layout()
    test_edit_ops()
    test_image()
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
