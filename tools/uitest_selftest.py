"""連線測試（--selftest）的「測試成功／失敗」判定與結果畫面。

守的是**不拋錯**的失敗：

* 判定永遠是失敗。2026-11-04 以前 `self_test()` 的 ok 永遠是 False，一直沒人發現，
  因為大家都在讀逐行的 [OK]。畫面改成只顯示結論之後，這種 bug 會讓每一個人都
  看到「測試失敗」。
* 判定太鬆。提示詞寫不進去（2026-09-23 送進去只剩一個 `[`）卻顯示「測試成功」，
  使用者白跑二十分鐘才發現。
* 判定太嚴。對話清理的探測壞掉不影響分析，不該擋住使用者。
* 細節不見了。失敗時「複製結果」要拿得到完整內容，不然開發機無從判斷。

**這裡用假頁面驗判定邏輯，t-Genie 真的回傳什麼仍然是「已實作，未驗證」。**

字型度量有意義才量得到「放不放得下」，所以這支走真實平台（testrun 的 REAL_PLATFORM）。
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                            # noqa: BLE001
    pass

FAILS = []


def check(ok: bool, what: str, detail: str = ""):
    print("  [%s] %s%s" % ("OK" if ok else "NG", what, ("  " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(what)


# --------------------------------------------------------------------------
# 假頁面：走真的 self_test() 與 probe_input()，只換掉瀏覽器
# --------------------------------------------------------------------------
class _Box:
    def evaluate(self, _js):
        return {"tag": "TEXTAREA", "editable": False, "maxlen": -1, "ro": False, "name": ""}


class _Locator:
    def __init__(self, count, box=None):
        self._count = count
        self.first = box or _Box()

    def count(self):
        return self._count


class _Page:
    def __init__(self, provider, stop_hits=0, selector_hits=1):
        self.p, self.stop_hits, self.selector_hits = provider, stop_hits, selector_hits

    def locator(self, sel):
        if sel == self.p.cfg.stop_button:
            return _Locator(self.stop_hits)
        return _Locator(self.selector_hits)

    def wait_for_timeout(self, _ms):
        pass


def make(reply="OK", send_raises=False, start_raises=False, stop_hits=0, selector_hits=1,
         fill_limit=None, other_writers_ok=True, plain_ng=False, probe_raises=False):
    """組一個 provider。fill_limit：fill 寫超過這個長度就只留前面一段（模擬斷點）。"""
    from ai.tgenie import TGenieProvider
    p = TGenieProvider()
    p._page = _Page(p, stop_hits, selector_hits)
    state = {"v": ""}

    def start():
        if start_raises:
            raise RuntimeError("等待登入逾時，請確認 SSO 是否正常後重試。")

    def fill(_box, text):
        if plain_ng and text.startswith("URD Studio probe"):
            state["v"] = ""
            return
        state["v"] = text if fill_limit is None else text[:fill_limit]

    def other(_box, text):
        state["v"] = text if other_writers_ok else ""

    def send(_prompt, tag="", new_conversation=True):
        if send_raises:
            raise TimeoutError("等待回覆穩定逾時")
        return reply

    def probe():
        if probe_raises:
            raise RuntimeError("探測炸了")
        return "..."

    p.start, p.close, p.send = start, (lambda: None), send
    p._write_fill, p._write_insert_text, p._write_js = fill, other, other
    p._read_input = lambda _box: state["v"]
    p.probe_cleanup = p.probe_dom = p.probe_buttons = probe
    return p


def test_verdict():
    print("判定：")
    ok, text = make().self_test()
    check(ok is True, "每一項都通過 -> 成功（2026-11-04 以前這裡永遠是失敗）", text)
    check("--- 長度階梯" in text and "[OK] 往返測試" in text, "完整細節還在回傳內容裡")

    for what, kw in (
            ("登入逾時", dict(start_raises=True)),
            ("AI 沒回 OK", dict(reply="你的訊息好像是空的")),
            ("往返逾時", dict(send_raises=True)),
            ("停止鈕閒置時仍命中", dict(stop_hits=1)),
            ("selector 命中 0 個", dict(selector_hits=0)),
            ("長度階梯有斷點", dict(fill_limit=1000)),
            ("提示詞只寫進一個 [", dict(fill_limit=1, other_writers_ok=False)),
    ):
        ok, text = make(**kw).self_test()
        check(ok is False, "%s -> 失敗" % what, text[:200])

    # 下面這些壞了分析照樣跑得動，判失敗等於白白擋住使用者
    for what, kw in (
            ("對話清理／DOM 探測壞了", dict(probe_raises=True)),
            ("對照組「開頭沒有 [」寫不進去", dict(plain_ng=True)),
    ):
        ok, text = make(**kw).self_test()
        check(ok is True, "%s -> 仍然成功" % what, text[:200])


# --------------------------------------------------------------------------
def _visible_text(dlg):
    from PyQt5.QtWidgets import QAbstractButton, QLabel
    out = []
    for w in dlg.findChildren(QLabel) + dlg.findChildren(QAbstractButton):
        if w.isVisible():
            out.append(w.text())
    return "\n".join(out)


BODY = "URD Studio build x\n\n[OK] 開啟瀏覽器與登入\n--- 輸入框體質 ---\n[NG] 往返測試"


def test_dialog(app):
    from PyQt5.QtWidgets import QPlainTextEdit
    from ui import theme as T, w_diagnostic as W

    print("畫面：")
    good = W.SelfTestResultDialog(True, BODY)
    good.show(); app.processEvents()
    seen = _visible_text(good)
    check("測試成功" in seen and "測試失敗" not in seen, "成功畫面寫「測試成功」")
    check(good.btn_copy is None, "成功時沒有「複製結果」")

    bad = W.SelfTestResultDialog(False, BODY)
    bad.show(); app.processEvents()
    seen = _visible_text(bad)
    check("測試失敗" in seen and "測試成功" not in seen, "失敗畫面寫「測試失敗」")
    check("複製結果" in seen, "失敗時說得出下一步、也有那顆按鈕")

    for name, dlg in (("成功", good), ("失敗", bad)):
        text = _visible_text(dlg)
        check("[OK]" not in text and "[NG]" not in text and "---" not in text,
              "%s畫面看不到逐行檢查結果" % name, text)
        check(not [v for v in dlg.findChildren(QPlainTextEdit) if v.isVisible()],
              "%s畫面沒有文字捲動區" % name)

    # 用假剪貼簿：開發機的系統剪貼簿讀回來是空的（連最單純的 setText／text 都是），
    # 真的貼得上要在公司那台確認（docs/公司環境驗收清單.md §1）。
    class _Clip:
        got = None

        def setText(self, text):
            _Clip.got = text

    class _App:
        @staticmethod
        def clipboard():
            return _Clip()

    real_app = W.QApplication
    W.QApplication = _App
    try:
        bad.btn_copy.click(); app.processEvents()
    finally:
        W.QApplication = real_app
    check(_Clip.got == BODY, "「複製結果」送出完整內容", repr(_Clip.got))
    check(bad.hint.isVisible() and bad.hint.text(), "複製之後有回饋")

    # 細節要開得到：驗收清單要整段抄回來
    opened = []
    real = W.DiagnosticDialog.exec_
    W.DiagnosticDialog.exec_ = lambda self: opened.append(self.body)
    try:
        good.btn_detail.click()
    finally:
        W.DiagnosticDialog.exec_ = real
    check(opened == [BODY], "「查看詳細內容」打得開完整內容")

    for b, want in ((good.btn_close, "primary"), (good.btn_detail, "tertiary"),
                    (bad.btn_copy, "primary"), (bad.btn_close, "secondary")):
        check(T.BUTTON_TIERS.get(b.objectName()) == want,
              "按鈕階層：%s 是 %s" % (b.text(), want), b.objectName())
    good.close(); bad.close()


def test_fits(app):
    """中英文 × 縮放都放得下。英文比中文長，訊息又是整段字。"""
    from PyQt5.QtWidgets import QPushButton
    from core import i18n
    from ui import theme as T, w_diagnostic as W

    print("版面：")
    for lang in ("zh-TW", "en"):
        i18n.set_language(lang)
        for scale in (1.0, 1.5):
            T.apply_scale(scale)
            app.setFont(T.app_font())
            app.setStyleSheet(T.qss())
            for ok in (True, False):
                d = W.SelfTestResultDialog(ok, BODY)
                d.show(); app.processEvents()
                tag = "%s %.2f %s" % (lang, scale, "成功" if ok else "失敗")
                check(d.height() == d.layout().totalHeightForWidth(d.width()),
                      "%s：視窗高度照換行後的行數算，沒有多餘空白" % tag)
                need = d.message.heightForWidth(d.message.width())
                check(d.message.height() >= need, "%s：訊息沒有被裁" % tag,
                      "%d < %d" % (d.message.height(), need))
                btns = [b for b in d.findChildren(QPushButton) if b.isVisible()]
                check(all(b.width() >= b.sizeHint().width() and
                          b.geometry().right() <= d.width() for b in btns),
                      "%s：按鈕都放得下" % tag)
                d.close()
    T.apply_scale(1.0)
    app.setFont(T.app_font())
    app.setStyleSheet(T.qss())
    i18n.set_language("zh-TW")


def test_entry():
    """main._diagnostic：判定接到畫面上；供應者建不起來也要有畫面，不能無聲結束。"""
    import argparse
    import ai.provider as P
    import main as M
    from ui import w_diagnostic as W

    print("入口：")
    args = argparse.Namespace(report=False, provider="mock")
    calls = []
    real_show, real_build = W.show_result, P.build
    W.show_result = lambda ok, body: calls.append((ok, body))
    try:
        M._diagnostic(args)
        check(calls[-1][0] is True, "mock 連線 -> 成功畫面")

        class Bad:
            def self_test(self):
                return False, "[NG] 往返測試"
        P.build = lambda *a, **k: Bad()
        M._diagnostic(args)
        check(calls[-1][0] is False and "[NG] 往返測試" in calls[-1][1], "失敗 -> 失敗畫面，細節帶著")
        check("build" in calls[-1][1].splitlines()[0], "細節第一行是版本戳記")

        def boom(*a, **k):
            raise RuntimeError("設定檔壞了")
        P.build = boom
        M._diagnostic(args)
        check(calls[-1][0] is False and "設定檔壞了" in calls[-1][1], "供應者建不起來 -> 失敗畫面，不拋錯")
    finally:
        W.show_result, P.build = real_show, real_build


# 另開一個行程：這裡的 QApplication 要由 main.py 那條路徑自己建。
# 同一個行程裡測的話 app 已經存在，QApplication 被回收、雙擊就無聲結束那種 bug 量不到。
_REAL_ENTRY = r"""
import os, sys
sys.path.insert(0, os.getcwd())
sys.argv = ["main.py", "--provider", sys.argv[1], "--selftest"]
import main as M
from PyQt5.QtWidgets import QApplication
from ui import w_diagnostic as W
def fake_exec(self):
    self.show(); QApplication.processEvents()
    sys.stderr.write("RESULT %s %s\\n" % (self.ok, QApplication.font().family()))
    return 0
W.SelfTestResultDialog.exec_ = fake_exec
sys.stderr.write("RC %s\\n" % M.main())
"""


def test_real_entry():
    """雙擊「連線測試」實際走的路徑：main() 自己建 app。mock 成功，tgenie 在這台一定失敗。"""
    import subprocess
    print("真實入口：")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        import playwright  # noqa: F401
        kinds = (("mock", "True"),)                # 裝了 playwright 就會真的開瀏覽器
    except ImportError:
        kinds = (("mock", "True"), ("tgenie", "False"))
    for provider, want in kinds:
        p = subprocess.run([sys.executable, "-c", _REAL_ENTRY, provider], cwd=ROOT, env=env,
                           capture_output=True)
        err = (p.stderr or b"").decode("utf-8", "replace")
        check(p.returncode == 0 and "RC 0" in err, "%s：行程正常結束" % provider,
              "rc=%s %s" % (p.returncode, err[-300:]))
        check(("RESULT %s" % want) in err, "%s：畫面顯示 %s" % (provider, want), err[-300:])


def main() -> int:
    from PyQt5.QtWidgets import QApplication
    from ui import theme as T
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setPalette(T.palette())
    T.apply_scale(1.0)
    app.setFont(T.app_font())
    app.setStyleSheet(T.qss())

    test_verdict()
    test_dialog(app)
    test_fits(app)
    test_entry()
    test_real_entry()

    if FAILS:
        print("\n%d 項沒過：" % len(FAILS))
        for f in FAILS:
            print("  - " + f)
        return 1
    print("\n連線測試結果畫面全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
