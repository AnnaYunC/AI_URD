"""專有名詞：確認關卡的逾時保護（§10 第 6 項）＋ 詞表管理（§10 第 7 項）。

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_terms.py

**它守的兩類失敗都不拋錯：**

1. 確認關卡沒有上限的話，人離座太久 t-Genie 的 SSO 會過期 —— 回來按確認，
   下一次呼叫才失敗，已經跑掉的時間全部白費。逾時之後必須：pipeline 繼續、
   **一個校正都不套用、也不寫進詞表**（沒人看過的規則不可以改到逐字稿）、
   對話框要被收掉（不然畫面上留著一個按了沒作用的對話框）。
2. 詞表管理：人手打的規則一樣可能每跑一次疊一層（`point -> pain point`），
   而詞表會持久化 —— 所以要走跟 AI 提案同一套守門。共用詞表是唯讀資源，
   「刪掉」必須是在個人檔裡停用，而且**下一次載入時真的不見了**；不然使用者
   會以為刪除沒有作用。

所有詞表寫入都導到暫存目錄，不碰使用者真正的 `%LOCALAPPDATA%` 詞表。
"""

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FAILED = []
BASE = os.path.join(ROOT, "config", "glossary.json")


def check(ok: bool, what: str, detail: str = ""):
    print("  %s  %s%s" % ("OK" if ok else "NG", what, ("  " + detail) if (detail and not ok) else ""))
    if not ok:
        FAILED.append(what)


def _app():
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from ui import theme
    app.setStyleSheet(theme.qss())
    app.setPalette(theme.palette())
    return app


def _worker(tmp, timeout_s):
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    # 範例逐字稿裡沒有 mock 提的那兩個誤植，原樣用的話守門會以「逐字稿中
    # 找不到」全部駁回、確認關卡根本不會出現 —— 這一支就什麼都沒測到。
    # 所以複製一份並把誤植放回去。
    src = os.path.join(ROOT, "samples", "sample_transcript.txt")
    dst = os.path.join(tmp, "terms_%s.txt" % str(timeout_s).replace(".", "_"))
    with open(src, encoding="utf-8") as f:
        text = f.read()
    with open(dst, "w", encoding="utf-8") as f:
        f.write(text.replace("SFSF", "SF SF", 1).replace("級距", "及距", 1))
    t = tr.parse_file(dst)
    w = PipelineWorker(Meta(title="X"), t, MockProvider(delay=0))
    w.glossary_path = os.path.join(tmp, "glossary_%s.json" % str(timeout_s).replace(".", "_"))
    w.terms_timeout_s = timeout_s
    return w


# --------------------------------------------------------------------------
def test_timeout(tmp):
    print("\n[確認關卡逾時：繼續跑、不套用、不寫詞表]")
    _app()
    from core import glossary as G
    w = _worker(tmp, 0.6)
    box, logs, fired, proposed = {}, [], [], []
    w.log.connect(lambda lvl, msg: logs.append((lvl, msg)))
    w.terms_proposed.connect(lambda c: proposed.append(c))      # 沒有人回答
    # 逾時之後 UI 端照樣會呼叫 set_terms（對話框關掉時的 finally），
    # 而且帶的是預設勾選的那些 —— 那一發晚到的結果不可以被讀進去。
    w.terms_timed_out.connect(lambda: (fired.append(1),
                                       w.set_terms(proposed[0] if proposed else [])))
    learned = []
    real_learn = G.Glossary.learn
    G.Glossary.learn = lambda self, rules, path: (learned.append(rules), real_learn(self, rules, path))[1]
    try:
        w.finished.connect(lambda p: box.__setitem__("p", p))
        w.failed.connect(lambda m: box.__setitem__("e", m))
        w.run()
    finally:
        G.Glossary.learn = real_learn
    check(bool(proposed), "mock 真的提出了候選詞（否則這一段什麼都沒測到）")
    check("p" in box, "逾時之後 pipeline 照樣跑完", box.get("e", ""))
    check(len(fired) == 1, "逾時時發出 terms_timed_out（UI 靠它關對話框）",
          "實際 %d 次" % len(fired))
    check(not learned, "**逾時不寫進詞表**", "沒人確認過的規則會永久累積")
    warn = [m for lvl, m in logs if lvl == "warn" and "沒有回應" in m]
    check(bool(warn) and "terms_timeout_min" in warn[0],
          "log 一則 warn，講出跳過了哪些詞、去哪裡改逾時時間")
    # 本地取代的摘要長這樣：「專有名詞校正：1 行 1 處（SF SF→SFSF×1）」。
    # 逾時之後不應該出現任何一則提到 AI 候選詞的取代紀錄。
    applied = [m for _lvl, m in logs if m.startswith("專有名詞校正：")
               and ("→SFSF" in m or "→級距" in m)]
    check(not applied, "逐字稿沒有被 AI 提的校正改到", repr(applied))
    if "p" in box:
        try:
            os.remove(box["p"].path)
        except OSError:
            pass

    # 對照組：有人在時間內回答 -> 不逾時、照常套用
    w2 = _worker(tmp, 30)
    fired2, box2, logs2 = [], {}, []

    def accept_all(cands):                  # 使用者全部勾選再按「套用並繼續」
        for c in cands:
            c.accepted = True
        w2.set_terms(cands)

    w2.terms_proposed.connect(accept_all)
    w2.terms_timed_out.connect(lambda: fired2.append(1))
    w2.log.connect(lambda lvl, msg: logs2.append(msg))
    w2.finished.connect(lambda p: box2.__setitem__("p", p))
    w2.run()
    check("p" in box2 and not fired2, "**對照組**：有人回答就不逾時")
    check(os.path.exists(w2.glossary_path), "**對照組**：有人確認的詞照常寫進詞表")
    check(any(m.startswith("專有名詞校正：") and "→SFSF" in m for m in logs2),
          "**對照組**：有人確認時取代紀錄看得到（上面「沒有被改到」那條才不是空檢查）")
    if "p" in box2:
        try:
            os.remove(box2["p"].path)
        except OSError:
            pass

    from core import settings
    check(settings.DEFAULTS.get("terms_timeout_min") == 10,
          "預設逾時是 10 分鐘（2026-10-19 使用者定）")


def test_dialog_closes():
    print("\n[逾時時 MainWindow 把對話框收掉]")
    app = _app()
    from PyQt5.QtCore import QTimer
    from core.glossary import Candidate
    from ui.app import MainWindow
    from ui.w_terms import TermsDialog

    d = TermsDialog([Candidate(correct="SFSF", wrong=["SF SF"], confidence="high")],
                    timeout_s=600)
    check(d.countdown.isVisibleTo(d) and d.countdown.text()[:4] in ("10 分", "9 分 "),
          "對話框顯示倒數", repr(d.countdown.text()))
    d0 = TermsDialog([Candidate(correct="SFSF", wrong=["SF SF"])], timeout_s=0)
    check(not d0.countdown.isVisibleTo(d0), "不逾時（0）時不顯示倒數")

    win = MainWindow("mock")

    class FakeWorker:
        terms_timeout_s = 600
        got = None

        def set_terms(self, c):
            FakeWorker.got = c

    win.worker = FakeWorker()
    QTimer.singleShot(300, win._on_terms_timed_out)
    guard = QTimer()
    guard.setSingleShot(True)
    guard.timeout.connect(lambda: [w.reject() for w in app.topLevelWidgets()
                                   if isinstance(w, TermsDialog)])
    guard.start(5000)                       # 保險：沒被收掉的話 5 秒後強制關，測試才不會卡死
    import time
    t0 = time.monotonic()
    win._on_terms_proposed([Candidate(correct="SFSF", wrong=["SF SF"], confidence="high")])
    took = time.monotonic() - t0
    guard.stop()
    check(took < 3, "收到 terms_timed_out 之後對話框立刻關掉", "花了 %.1f 秒" % took)
    check(FakeWorker.got is not None, "關掉之後照樣呼叫 set_terms（worker 不會卡住）")
    check(win._terms_dlg is None, "對話框的參照清掉了")
    win.worker = None
    win.close()


# --------------------------------------------------------------------------
def test_editor(tmp):
    print("\n[詞表管理：守門、共用詞停用、存讀往返]")
    from core import glossary as G
    path = os.path.join(tmp, "user_glossary.json")
    e = G.GlossaryEditor(path, BASE)
    n0 = e.count()
    check(n0 > 0, "讀得到共用詞表")

    check(e.add("薪資級距", ["新資級距"]) == [], "合理的規則加得進去")
    bad = dict(e.add("pain point", ["point"]))
    check("point" in bad, "**守門**：錯詞是正確詞的一部分（每跑一次疊一層）會被駁回")
    bad = dict(e.add("必要", ["不必要"]))
    check("不必要" in bad, "**守門**：涉及否定詞的會被駁回")
    bad = dict(e.add("秤台", ["陳仲台"]))
    check("陳仲台" in bad, "**守門**：同一個錯詞不能同時對到兩個正確詞")
    bad = dict(e.add("ABC", ["XYZ1"]) + e.add("XYZ1", ["QQQQ"]))
    check("QQQQ" in bad, "**守門**：連鎖取代（A→B、B→C）會被駁回")
    check(e.add("", ["什麼"]) and e.add("某詞", [" "]), "空的正確詞／錯詞不收")

    e.remove("秤重台", "陳仲台")
    check(e.save() == "", "存得進去")
    e2 = G.GlossaryEditor(path, BASE)
    pairs = {(w, g.correct) for g in e2.groups() for w in g.wrong}
    check(("陳仲台", "秤重台") not in pairs,
          "**共用詞表的規則刪掉之後，重新載入真的不見了**",
          "沒有停用清單的話它會從共用詞表回來")
    check(("新資級距", "薪資級距") in pairs, "自己加的規則存讀往返還在")
    gl = G.Glossary.load(path, BASE)
    check(("陳仲台", "秤重台") not in set(gl.pairs()),
          "pipeline 讀詞表（Glossary.load）也看得到停用", "畫面刪了、分析照樣套用的話等於沒刪")

    import json
    data = json.load(open(path, encoding="utf-8"))
    own = {(w, r["correct"]) for r in data["rules"] for w in r["wrong"]}
    check(("沙反推演", "沙盤推演") not in own,
          "個人檔只寫自己的部分，不拷貝整份共用詞表",
          "拷貝的話新版程式加進共用詞表的修正會被個人檔裡的舊拷貝蓋住")

    # 停用之後若使用者又在確認關卡選了同一個詞，它要回來
    gl.learn([{"correct": "秤重台", "wrong": ["陳仲台"]}], path)
    check(("陳仲台", "秤重台") in set(G.Glossary.load(path, BASE).pairs()),
          "停用過的詞被重新確認時會回來")

    e3 = G.GlossaryEditor(path, BASE)
    check(e3.rename("薪資級距", "薪酬級距") == "", "改正確詞")
    check(any(g.correct == "薪酬級距" and "新資級距" in g.wrong for g in e3.groups())
          and not any(g.correct == "薪資級距" for g in e3.groups()), "改名後整組跟著走")
    check(e3.rename("薪酬級距", "新資級距") != "", "**守門**：改名後變成「錯詞＝正確詞」會被擋")
    e3.remove_group("沙盤推演")
    check(not any(g.correct == "沙盤推演" for g in e3.groups()), "刪除整組")

    blocker = os.path.join(tmp, "a_file")
    open(blocker, "w").close()
    ro = os.path.join(blocker, "g.json")          # 父目錄其實是一個檔案：一定寫不進去
    e4 = G.GlossaryEditor(ro, BASE)
    err = ""
    try:
        err = e4.save()
    except Exception as ex:                                    # noqa: BLE001
        err = "拋例外：%r" % ex
    check(bool(err) and not err.startswith("拋例外"),
          "寫不進去時回傳錯誤訊息，不拋例外", err)


def test_dialog(tmp):
    print("\n[詞表管理對話框]")
    app = _app()
    from PyQt5.QtWidgets import QPushButton
    from ui.w_glossary import GlossaryDialog, WrongItem
    path = os.path.join(tmp, "dlg_glossary.json")
    d = GlossaryDialog(path, BASE)
    n0 = d.editor.count()
    check(len(d.rows) > 0, "列得出詞表")

    dead = [b.text() for b in d.findChildren(QPushButton) if b.receivers(b.clicked) == 0]
    check(not dead, "每一顆按鈕都有接線", "沒接的：%s" % dead)
    from ui import theme as T
    tiers = [b.objectName() for b in d.findChildren(QPushButton)
             if b.objectName() not in T.BUTTON_TIERS]
    check(not tiers, "按鈕的 objectName 都在 BUTTON_TIERS 裡", repr(tiers))
    danger = {b.text() for b in d.findChildren(QPushButton) if b.objectName() == "Danger"}
    check({"移除", "刪除整組"} <= danger, "移除與刪除一律 Danger")

    # 真的按「移除」：清單重建要延後，不能在按鈕自己的 clicked 裡砍掉它
    item = d.findChildren(WrongItem)[0]
    target = (item.correct, item.wrong)
    btn = [b for b in item.findChildren(QPushButton) if b.text() == "移除"][0]
    btn.click()
    check(item.parent() is not None, "按下移除的當下不重建（鐵則 14）")
    app.processEvents()
    check(d.editor.count() == n0 - 1, "按移除之後少一個寫法")
    check(target not in {(w.correct, w.wrong) for w in d.findChildren(WrongItem)
                         if w.parent() is not None},
          "重建之後畫面上那一個不見了")

    d.in_correct.setText("某系統")
    d.in_wrong.setText("某繫統，某系桶")
    d.btn_add.click()
    app.processEvents()
    check(d.editor.count() == n0 + 1, "新增兩個寫法（全形逗號也認得）",
          "實際 %d" % (d.editor.count() - n0 + 1))
    d.in_correct.setText("pain point")
    d.in_wrong.setText("point")
    d.btn_add.click()
    check(d.msg.isVisibleTo(d) and "point" in d.msg.text(), "被駁回時講出理由")

    check(not os.path.exists(path), "按儲存之前不寫檔")
    d.btn_save.click()
    check(d.saved and os.path.exists(path), "按儲存才寫檔")

    d2 = GlossaryDialog(path, BASE)
    d2.editor.add("另一個詞", ["另一各詞"])
    d2.reject()
    from core.glossary import GlossaryEditor
    check(not any(g.correct == "另一個詞" for g in GlossaryEditor(path, BASE).groups()),
          "按取消什麼都不留")

    from ui.w_upload import UploadPage
    up = UploadPage()
    check(hasattr(up, "btn_glossary") and up.btn_glossary.receivers(up.btn_glossary.clicked) > 0,
          "Upload 頁有「管理詞表」入口而且接了線")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="urd_terms_")
    try:
        test_timeout(tmp)
        test_dialog_closes()
        test_editor(tmp)
        test_dialog(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("專有名詞全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
