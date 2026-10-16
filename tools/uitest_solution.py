"""Solution Preview（落地路徑）的驗收。

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_solution.py

**這一支守的是什麼**：Solution Preview 是這個工具裡**唯一一段沒有佐證的
產出**，而它就掛在一個賣「每個字都有出處」的產品上（§11.1）。它的每一種
失敗都不會拋錯，只會讓使用者帶著錯的東西去開會：

1. **它跑進 URD 裡。** 一段 AI 推測掛著 `Extracted` 的綠標出現在需求欄位，
   鐵則 5 當場被打穿，而畫面看起來一切正常。
2. **它長出行號。** AI 寫一句「如 T1-0024 所述」，使用者以為點得回去 ——
   這一區沒有任何點得回去的東西（§4.2a：位置決定語意，措辭救不回來）。
3. **AI 自己編了一條公司規定。** 「公司規定所有 HR 系統都必須在 SAP 上
   開發」看起來完全像真的，而使用者會把它當成事實帶進會議。他對這件事
   沒有第二個查證管道。
4. **四選一猜錯。** 分類不在詞彙表裡卻被硬塞成某一類，使用者照著去找錯
   的人。「歸不了類」是有用的訊息，猜一個不是。
5. **不該出現的地方出現了。** 沒勾的人看到一段空白的落地路徑。

每一條檢查都做了負向控制（把被檢查的東西改回壞掉的樣子，確認它真的會叫）。
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s %s" % (what, detail))


# 見 `tools/uitest_intake.py` 對這個模組層級變數的長篇說明：QApplication
# 沒有人持有參照的話會被 GC，而症狀是沒有 traceback 的 crash。
_APP = None


def _app():
    global _APP
    from PyQt5.QtWidgets import QApplication
    from ui import theme
    if _APP is None:
        _APP = QApplication.instance() or QApplication([])
        _APP.setStyleSheet(theme.qss())
        _APP.setPalette(theme.palette())
        _APP.setFont(theme.app_font())
    return _APP


def _run(want_solution: bool, transcript: bool = True):
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    t = (tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
         if transcript else None)
    atts = []
    if not transcript:
        from core import attachment
        a, _info = attachment.parse_file(
            os.path.join(ROOT, "samples", "sample_sop.md"), "D1")
        atts = [a]
    box, logs = {}, []
    w = PipelineWorker(Meta(title="Offer 核准流程"), t, MockProvider(delay=0),
                       attachments=atts, want_solution=want_solution)
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.log.connect(lambda lv, m: logs.append((lv, m)))
    w.run()
    return box.get("p"), logs


# --------------------------------------------------------------------------
def test_opt_in():
    """**沒有要求就不該有。** 這是整個功能的預設行為。"""
    print("\n[要勾了才有]")
    p, _ = _run(want_solution=False)
    check(p is not None, "沒勾也跑得完 pipeline")
    check(getattr(p, "solution", None) is None, "沒勾就沒有 Solution Preview")
    p2, _ = _run(want_solution=True)
    check(getattr(p2, "solution", None) is not None, "勾了就有")
    return p2


def test_never_in_urd(proj):
    """**最重要的一條。** 落地方式的任何一句話都不可以出現在 URD 裡。

    負向控制：把它的一段文字塞進一個 URD 欄位，這條檢查必須叫。
    """
    print("\n[絕對不進 URD]")
    sp = proj.solution
    doc = proj.doc
    blob = doc.to_json()
    needles = [sp.route_reason] + list(sp.approach) + list(sp.practices) \
        + [o["part"] + o["reason"] for o in sp.ai_opportunities] + list(sp.constraints)
    needles = [n for n in needles if len(n) > 12]
    check(bool(needles), "有足夠長的字串可以拿來比對", "%d 條" % len(needles))
    leaked = [n for n in needles if n in blob]
    check(not leaked, "URD 的序列化內容裡找不到落地方式的任何一句話",
          "外洩 %d 條" % len(leaked))

    # 負向控制：真的塞一段進去，確認上面那條抓得到。
    import copy
    bad = copy.deepcopy(doc)
    bad.field("background").value = (bad.field("background").value or "") + needles[0]
    check(needles[0] in bad.to_json(), "（負向控制）塞進 URD 之後確實抓得到")


def test_no_line_refs(proj):
    """行號必須被本地清掉。mock 刻意在 `approach` 第二點寫了 `T1-0024`。"""
    print("\n[不准有行號]")
    from core import solution as sol
    sp = proj.solution
    texts = [sp.route_reason] + list(sp.approach) + list(sp.practices) \
        + [o["part"] + " " + o["reason"] for o in sp.ai_opportunities]
    bad = [t for t in texts if sol.has_ref(t)]
    check(not bad, "產出的自由文字裡沒有任何行號", "; ".join(bad)[:120])

    # 負向控制一：偵測器本身要會叫。
    check(sol.has_ref("如 T1-0024 所述"), "（負向控制）偵測器認得 T1-0024")
    check(sol.has_ref("見 L0042"), "（負向控制）偵測器認得 L0042")
    check(not sol.has_ref("預計 Q4 2026 上線"), "（負向控制）不會誤判 Q4 2026")
    check(not sol.has_ref("符合 ISO-9001"), "（負向控制）不會誤判 ISO-9001")
    # 負向控制二：mock 裡那一句原文確實含行號 —— 否則上面那條「沒有行號」
    # 是因為根本沒有東西可清，永遠會過。
    from ai import mockdata
    check(any(sol.has_ref(x) for x in mockdata.SOLUTION["approach"]),
          "（負向控制）mock 原文確實寫了行號，所以上面那條真的清到東西")
    cleaned = sol.strip_refs("核准狀態用共用檔案集中管理（T1-0024）。")
    check("T1-0024" not in cleaned and "（）" not in cleaned,
          "清掉之後連空括號都不留", cleaned)


def test_constraints_closed_list(proj, logs):
    """公司環境限制只能從外置清單引用，AI 自己編的一律丟棄。"""
    print("\n[環境限制只收清單裡的]")
    from core import solution as sol
    allowed = set(sol.env_constraints())
    check(bool(allowed), "清單讀得到", "%d 條" % len(allowed))
    got = proj.solution.constraints
    check(bool(got), "有挑到限制", "%d 條" % len(got))
    check(all(c in allowed for c in got), "每一條都一字不差在清單裡")

    from ai import mockdata
    invented = [c for c in mockdata.SOLUTION["constraints"] if c not in allowed]
    # 負向控制：mock 確實編了一條，所以上面那條檢查真的過濾到東西。
    check(bool(invented), "（負向控制）mock 確實編了清單外的限制",
          "; ".join(invented)[:80])
    check(all(c not in got for c in invented), "編出來的那條真的被丟掉了")
    check(any(lv == "warn" and "編了" in m for lv, m in logs),
          "丟掉的時候有 log 一則 warn")


def test_route_gatekeeping():
    """四選一的守門：認得的收、認不得的落 other 並保留原文。"""
    print("\n[分類守門]")
    from core import solution as sol
    sc = sol.scheme()
    check(len(sc.keys()) == 4, "詞彙表有四條路徑", str(sc.keys()))
    for k in sc.keys():
        check(sol.normalize(k) == k, "認得 key：%s" % k)
        check(sol.normalize(sc.label(k)) == k, "認得中文標籤：%s" % sc.label(k))
        check(sol.normalize(sc.label(k, "en")) == k,
              "認得英文標籤：%s" % sc.label(k, "en"))
    check(sol.normalize("Robotic Process Automation") == sol.OTHER,
          "清單外的值落到 other")
    check(sol.normalize("") == sol.OTHER, "空值落到 other")
    # **後果是查表得到的，不是 AI 寫的** —— 這是這個設計的核心。
    for k in sc.keys():
        check(bool(sc.owner(k)) and bool(sc.next_step(k)),
              "%s 有 owner / next_step" % k)
    # **不可以再長出 `nature`（系統解／非系統解）。** 它不是分類，而畫面上
    # 一旦顯示就會被讀成第五個選項（2026-09-23 使用者回報）。
    import json as _json
    raw = _json.load(open(os.path.join(ROOT, "config", "solution_scheme.json"),
                          encoding="utf-8"))
    check(not any("nature" in r for r in raw["routes"]),
          "詞彙表沒有 nature 欄位（那不是分類）")


def test_triage(proj, logs):
    """**數位方案分流：判斷交給 AI，順序在本地**（2026-10-14 使用者定案）。

    mock 刻意扮演不聽話的模型（見 `ai/mockdata.SOLUTION` 的說明）。守五件事，
    全部不拋錯：
    1. 路線是「第一個『是』」—— 不是 AI 自己挑的那個（它挑了客製開發）。
    2. 第 2、3 題答「是」卻點不出清單裡的工具 -> 改判為否。
    3. 清單外的工具被丟掉；留下的點名只屬於最後那條路線。
    4. 後面也答「是」的是「不足時彈性補位」的備選。
    5. 四題都否 -> 回到需求釐清；舊專案檔的路徑 key 對得到新路線。
    """
    print("\n[數位方案分流]")
    from core import solution as sol
    sc = sol.scheme()
    sp = proj.solution
    check([r.step for r in sc.routes] == [1, 2, 3, 4], "四條路線依序 1–4",
          str([r.key for r in sc.routes]))
    check(sp.route == "existing_tool",
          "**路線是第一個「是」**（第 3 題：使用既有工具），不是 AI 自己挑的客製開發",
          sp.route)
    check(any(lv == "warn" and "照順序改正" in m for lv, m in logs),
          "AI 挑的路線跟它的回答不一致時 log 一則 warn")
    q2 = next(t for t in sp.triage if t["route"] == "ai_self_serve")
    check(q2["answer"] == sol.NO and any("改判為否" in m for _lv, m in logs),
          "**第 2 題答「是」卻沒點名 AI 工具 -> 改判為否**", str(q2))
    check(sp.options == ["process_automation"],
          "清單外的工具丟掉，點名只留屬於這條路線的", str(sp.options))
    check(sp.secondary == ["hrds_tool"], "後面也答「是」的成為備選", str(sp.secondary))
    check(len(sp.triage) == 4 and all(t["reason"] for t in sp.triage),
          "四題都有答案與理由")

    check(sol.decide({k: sol.NO for k in sc.keys()}) == (sol.CLARIFY, []),
          "四題都否 -> 回到需求釐清")
    check(sol.decide({"it_system": sol.YES, "hrds_tool": sol.YES})[0] == "it_system",
          "正式方案優先：第 1 題是「是」就不看後面")
    old = sol.SolutionPreview.from_dict({"route": "self_serve"})
    old2 = sol.SolutionPreview.from_dict({"route": "hrds_advisory"})
    check(old.route == "ai_self_serve" and old2.route == sol.CLARIFY,
          "舊專案檔的路徑 key 對到新路線", "%s / %s" % (old.route, old2.route))
    for k in sc.keys() + [sol.CLARIFY]:
        check(bool(sc.owner(k)) and bool(sc.next_step(k)), "%s 有 owner / next_step（查表）" % k)

    # 負向控制：順序交給 AI（照它挑的路線）的話，第 1 條會叫。
    orig = sol.decide
    sol.decide = lambda answers: ("hrds_tool", [])
    try:
        p2, _ = _run(want_solution=True)
    finally:
        sol.decide = orig
    check(p2.solution.route != "existing_tool",
          "負向控制：不照順序決定時，路線真的會變（檢查量得到）", p2.solution.route)
    # 負向控制：不檢查點名時，第 2 題的「是」會留下來，路線變成 AI 自助。
    orig_g = sol.gate_answers
    sol.gate_answers = lambda answers, options: []
    try:
        p3, _ = _run(want_solution=True)
    finally:
        sol.gate_answers = orig_g
    check(p3.solution.route == "ai_self_serve",
          "負向控制：不檢查點名時，空口說「AI 可以」就被採用了（上面那條會叫）",
          p3.solution.route)


def test_no_interview_no_preview():
    """只有參考文件時**不推測落地方式**，即使勾了。

    沒有人提出過需求，就沒有「該找誰把它做掉」這件事（§11.5 的認知範疇分界）。
    """
    print("\n[沒有訪談就不推測]")
    p, logs = _run(want_solution=True, transcript=False)
    check(p is not None, "只有附件也跑得完")
    check(getattr(p, "solution", None) is None, "沒有訪談就不產出")
    check(any(lv == "warn" and "落地方式" in m or "沒有訪談" in m for lv, m in logs),
          "有講出為什麼略過")


def test_roundtrip(proj):
    """存檔再讀回來要一模一樣，而且沒有它的舊檔照樣開得起來。"""
    print("\n[專案檔往返]")
    import tempfile
    from core import project as pr
    d = tempfile.mkdtemp()
    path = proj.save(os.path.join(d, "a.urdproj"))
    back = pr.Project.load(path)
    check(back.solution is not None, "讀得回來")
    check(back.solution.route == proj.solution.route, "route 一致")
    check(back.solution.constraints == proj.solution.constraints, "限制一致")
    check(back.solution.approach == proj.solution.approach, "做法一致")

    p2, _ = _run(want_solution=False)
    path2 = p2.save(os.path.join(d, "b.urdproj"))
    import json
    with open(path2, "r", encoding="utf-8") as f:
        raw = json.load(f)
    # 沒勾的檔案不該多出一個 null 鍵 —— 舊檔與新檔長得一樣，讀取端只有一條路。
    check("solution" not in raw, "沒勾的專案檔不寫這個鍵")
    check(pr.Project.load(path2).solution is None, "讀回來也是 None")


def test_handoff(proj):
    """PRD 交接註記：要有，而且要跟訪談內容分得開。"""
    print("\n[PRD 交接註記]")
    from export import render
    md_off = render.to_markdown(proj.doc, solution=None)
    md_on = render.to_markdown(proj.doc, solution=proj.solution)
    check("ai_solution_guess" not in md_off, "沒有 solution 時不出現這一區")
    check("ai_solution_guess" in md_on, "有的時候出現在交接註記裡")
    check("非訪談內容" in md_on, "第一行就講明它不是訪談內容")
    body = md_on.split("<!-- PRD_HANDOFF_CONTEXT")[0]
    leaked = [x for x in proj.solution.approach if x and x in body]
    # **文件本體一個字都不能有。** 收到 URD 的人沒有工具可以查證，
    # 一段排版得跟需求一樣的 AI 推測會被當成有人提出過（§4.2a）。
    check(not leaked, "文件本體（註解以外）完全沒有落地方式的內容",
          "外洩 %d 條" % len(leaked))
    check(proj.solution.approach[0] in md_on, "（負向控制）內容確實在註解裡")


def test_ui(proj):
    """畫面：勾了才出現，而且警語一定在。"""
    print("\n[畫面]")
    _app()
    from ui.tab_analysis import AnalysisTab
    from PyQt5.QtWidgets import QLabel
    t = AnalysisTab()
    t.set_document(proj.doc, None)
    check(not t.sol_wrap.isVisible() or t.sol_holder.count() == 0,
          "沒有 Solution Preview 時整段不顯示內容")
    t.set_document(proj.doc, proj.solution)
    check(t.sol_holder.count() > 0, "有的時候畫得出來",
          "%d 個元件" % t.sol_holder.count())
    texts = " ".join(w.text() for w in t.sol_wrap.findChildren(QLabel)
                     if hasattr(w, "text"))
    check("討論的起點" in texts or "起點" in texts, "警語出現在畫面上")
    check("無法點回逐字稿" in texts, "明講它沒有佐證")
    from core import solution as sol
    sc = sol.scheme()
    # 2026-10-14 使用者：「下一步：找 HRDS…」是每條路線固定的一句話，跟這份
    # 需求無關，不需要給使用者看（它仍在 PRD 交接註記裡）。「路線 N」也不印。
    check(sc.next_step(proj.solution.route) not in texts,
          "**畫面上不印制式的「下一步」**（使用者要求）")
    check(not any(t.startswith("路線 ") for t in texts.split()),
          "不印「路線 N」這種內部編號")
    # 2026-10-14 起第 1 條路線就叫「正式系統改善（IT 系統解）」，所以守的是
    # 那顆被拿掉的「系統解／非系統解」pill 不要回來。
    check("非系統解" not in texts,
          "**畫面上不出現「非系統解」**（那不是分類，使用者會讀成第五個選項）")
    check(all(sc.question(k) in texts for k in sc.keys()) and "採用" in texts,
          "分流的四題攤在畫面上，標得出採用的是哪一題")
    check("流程自動化" in texts, "點名的既有工具顯示出來")
    # 負向控制：把 route 換成清單外的值，畫面要說「歸不了類」而不是硬挑一類。
    import copy
    bad = copy.deepcopy(proj.solution)
    bad.route, bad.route_raw = sol.OTHER, "Robotic Process Automation"
    t.set_document(proj.doc, bad)
    texts2 = " ".join(w.text() for w in t.sol_wrap.findChildren(QLabel)
                      if hasattr(w, "text"))
    check("歸不了類" in texts2, "（負向控制）認不得的分類明講歸不了類")
    check("Robotic Process Automation" in texts2, "而且保留 AI 原本回的值")


def test_processing_rows():
    """Processing 頁：沒勾的選配步驟整列隱藏，不是留著變灰色。"""
    print("\n[Processing 步驟列]")
    _app()
    from ai.engine import ST_INTAKE, ST_SOLUTION
    from ui.w_processing import ProcessingPage
    pg = ProcessingPage()
    pg.reset()
    check(pg._steps[ST_SOLUTION]["hidden"], "沒勾就隱藏")
    check(pg._steps[ST_INTAKE]["hidden"], "Intake 那一列也一樣（沒有回歸）")
    pg.reset(want_solution=True)
    check(not pg._steps[ST_SOLUTION]["hidden"], "勾了就出現")
    check(pg._steps[ST_INTAKE]["hidden"], "只出現勾的那一列")
    pg.reset(want_intake=True, want_solution=True)
    check(not pg._steps[ST_INTAKE]["hidden"] and not pg._steps[ST_SOLUTION]["hidden"],
          "兩個都勾就兩列都出現")


def test_route_card():
    """可能解法的結論卡片：一個路線名稱＋一行「誰來做」＋路線圖示，
    **不印「可用：…」那一列**（2026-10-15 使用者：三個標籤太多）。"""
    print("\n[可能解法：路線卡片]")
    from PyQt5.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from core import solution as sol
    from core.schema import Meta, URDDocument
    from ui import tab_analysis as TA
    from ui.widgets.common import Glyph
    sc = sol.scheme()
    keys = [r.key for r in sc.routes]
    tri = [{"route": k, "answer": "yes" if i == 0 else "no", "reason": "r%d" % i}
           for i, k in enumerate(keys)]
    sp = sol.SolutionPreview.from_dict({"route": keys[0], "options": ["it_change"],
                                        "triage": tri})
    tab = TA.AnalysisTab()
    tab.set_document(URDDocument.blank(Meta(title="t")), sp)
    words = [l.text() for l in tab.sol_wrap.findChildren(QLabel)]
    check(sc.label(keys[0]) in words and sc.tag(keys[0]) in words,
          "路線名稱與「誰來做」都在", str(words[:6]))
    check(sc.tag("it_system") == "HRDS 協助，IT 開發", "正式系統改善：HRDS 協助，IT 開發",
          sc.tag("it_system"))
    check(not any(w.startswith("可用") for w in words)
          and "IT System Change" not in words, "**不印「可用：…」**")
    check(not any(w.startswith("建議工具") for w in words),
          "正式系統改善不印「建議工具」（它點的是改善類型，不是工具）")
    # 使用既有工具：點名的是一個找得到的工具，要印出來（2026-10-16 使用者）
    tri3 = [{"route": k, "answer": "yes" if k == "existing_tool" else "no", "reason": "r"}
            for k in keys]
    sp3 = sol.SolutionPreview.from_dict({"route": "existing_tool",
                                         "options": ["process_automation", "it_change"],
                                         "triage": tri3})
    tab.set_document(URDDocument.blank(Meta(title="t")), sp3)
    w3 = [l.text() for l in tab.sol_wrap.findChildren(QLabel)]
    want = "建議工具：%s" % sc.option_label("process_automation")
    check(want in w3, "使用既有工具印出「建議工具：…」，只列這條路線的工具", str(w3[:8]))
    kinds = [g.kind for g in tab.sol_wrap.findChildren(Glyph)]
    check(all(TA.ROUTE_GLYPH[k] in kinds for k in keys),
          "分流判斷的每一條路線都有自己的圖示", str(kinds))


def main() -> int:
    _app()
    proj = test_opt_in()
    _, logs = _run(want_solution=True)
    test_never_in_urd(proj)
    test_no_line_refs(proj)
    test_constraints_closed_list(proj, logs)
    test_route_gatekeeping()
    test_triage(proj, logs)
    test_no_interview_no_preview()
    test_handoff(proj)
    test_roundtrip(proj)
    test_ui(proj)
    test_processing_rows()
    test_route_card()
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("Solution Preview 全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
