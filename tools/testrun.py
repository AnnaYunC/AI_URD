"""一個指令跑完整套回歸，並印出一份可以直接貼走的摘要。

    python tools/testrun.py            # 全部
    python tools/testrun.py -k flow    # 只跑名字含 flow 的

**為什麼是一支腳本而不是 pytest。** 這套測試的價值不在 runner，在每一支
工具的 docstring 所記的「它守哪一類不拋錯的失敗」。換成 pytest 不會多出
任何一條防護，卻會踩到兩個真實的坑：

1. `uitest_scale` / `uitest_readability` / `uitest_priority` **必須走真實
   Qt 平台**。offscreen 在多數機器上一個字型都沒有，QFontMetrics 會全部
   失真 —— 「文字放不放得下」「一行幾個字」那兩整類 bug 就完全量不到，
   而且照樣印綠燈。pytest 的平行與統一收集慣例會鼓勵人把它們一起跑掉。
2. pytest 不在這個專案的執行環境裡（公司那台用系統 `py` 跑，裝不裝得了
   套件不是我們能決定的）。測試路徑多一個安裝步驟，就會有人跳過測試。

所以平台規則寫在 `REAL_PLATFORM` 裡，由程式記得，不靠人記。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# **這一段不能省。** 失敗細節是子行程的輸出，裡面可能有 cp950 編不出來的
# 字元（例如解碼失敗留下的 �）。不設 errors="replace" 的話，
# 這支腳本會在**印出壞消息的那一刻**自己崩潰 —— 一個只有在有問題時才會
# 壞掉的報告工具，等於在最需要它的時候消失。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

# **這幾支絕對不能設 QT_QPA_PLATFORM=offscreen。**
# 它們量的是字型度量（放不放得下、一行幾個字、下拉的箭頭有沒有被裁），
# 而 offscreen 沒有字型，量到的每一個數字都是假的。
REAL_PLATFORM = {"uitest_scale", "uitest_readability", "uitest_priority", "uitest_selftest",
                 "uitest_longtext", "uitest_toc"}

# 順序刻意由便宜到昂貴：語法 -> 落檔 -> 載入 -> 行為。
# 前三項任何一項紅了，後面的失敗都只是它的回聲，沒有獨立的資訊量。
STEPS = [
    ("compileall", [sys.executable, "-m", "compileall", "-q",
                    "core", "ai", "ui", "export", "tools", "main.py"]),
    ("selfcheck", [sys.executable, "tools/selfcheck.py"]),
    # **翻譯覆蓋率要進這一套，不能只靠人記得去跑。**
    # 翻譯檔用中文原文當 key，所以少一條翻譯的症狀是「英文介面底下那一句
    # 變回中文」—— 不拋錯、截圖看不出來（離屏沒有字型），使用者是唯一會
    # 發現的人。2026-09-17 回報的第一項就是這樣累積出來的。
    ("i18n_scan", [sys.executable, "tools/i18n_scan.py"]),
    ("import", [sys.executable, "-c",
                "import ai.engine, ui.app, export.docx_writer, export.pdf_writer"]),
]

UITESTS = ["uitest_paths", "uitest_sources", "uitest_translate", "uitest_attachment", "uitest_analysis",
           "uitest_flow", "uitest_shapes", "uitest_notes", "uitest_editing", "uitest_terms",
           "uitest_intake", "uitest_solution", "uitest_cleanup", "uitest_selftest", "uitest_longtext", "uitest_toc", "uitest_scale",
           "uitest_readability", "uitest_priority"]


def run(name: str, cmd, offscreen: bool) -> dict:
    env = dict(os.environ)
    if offscreen:
        env["QT_QPA_PLATFORM"] = "offscreen"
    else:
        env.pop("QT_QPA_PLATFORM", None)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True)
    out = (p.stdout or b"").decode("utf-8", "replace")
    err = (p.stderr or b"").decode("utf-8", "replace")
    return {"name": name, "rc": p.returncode, "secs": time.time() - t0,
            "out": out, "err": err,
            "platform": "offscreen" if offscreen else "real"}


def main() -> int:
    ap = argparse.ArgumentParser(description="跑完整套回歸並印出摘要")
    ap.add_argument("-k", dest="filter", default="",
                    help="只跑名字含這個字串的項目")
    args = ap.parse_args()

    sys.path.insert(0, ROOT)
    try:
        from core.version import stamp
        print(stamp())
    except Exception:                                      # noqa: BLE001
        print("（讀不到 core/version.py）")
    print()

    plan = [(n, c, False) for n, c in STEPS]
    plan += [(n, [sys.executable, "tools/%s.py" % n], n not in REAL_PLATFORM)
             for n in UITESTS]
    if args.filter:
        plan = [p for p in plan if args.filter in p[0]]

    results = []
    for name, cmd, offscreen in plan:
        r = run(name, cmd, offscreen)
        # **失敗的重跑一次，而且如實標記。**
        #
        # 實測 `uitest_editing` 會在連續序列裡偶爾當掉、單獨跑又通過
        # （Qt 在 offscreen 下的清理時序）。兩種處理方式都不對：
        # 直接報紅會讓人去追一個不存在的 bug；悄悄重跑當沒事，則會把
        # 「每十次壞一次」藏起來 —— 而那在使用者端就是「偶爾整個程式關掉」。
        #
        # 所以重跑，然後把「第一次失敗、重跑通過」講出來。一個會隨機變紅
        # 的檢查最危險的地方，是它訓練人忽略紅色。
        if r["rc"] != 0:
            again = run(name, cmd, offscreen)
            again["flaky"] = (again["rc"] == 0)
            again["secs"] += r["secs"]
            if again["rc"] == 0:
                again["first_fail"] = r
            r = again
        results.append(r)
        mark = ("OK " if r["rc"] == 0 else "NG ")
        if r.get("flaky"):
            mark = "間歇"
        tag = "" if r["platform"] == "real" else "  (offscreen)"
        print("  %s %-22s %5.1fs%s" % (mark, name, r["secs"], tag))

    bad = [r for r in results if r["rc"] != 0]
    flaky = [r for r in results if r.get("flaky")]
    print("\n%d / %d 通過　·　共 %.0f 秒"
          % (len(results) - len(bad), len(results),
             sum(r["secs"] for r in results)))
    if flaky:
        print("\n%d 項是**第一次失敗、重跑通過**（間歇性，不是穩定的失敗）："
              % len(flaky))
        for r in flaky:
            print("    %s" % r["name"])
        print("  它們不算紅，但也不該被當成沒發生 —— 連續出現就要查。")

    # 失敗的細節要**印在摘要下面**，不要只留返回碼：一份只說「NG」的報告
    # 會逼人把每一支再跑一次，而那正是這支腳本想省掉的事。
    for r in bad:
        print("\n" + "=" * 60)
        print("NG  %s  (rc=%d)" % (r["name"], r["rc"]))
        print("=" * 60)
        tail = [l for l in (r["out"] + r["err"]).splitlines() if l.strip()]
        for line in tail[-25:]:
            print("   " + line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
