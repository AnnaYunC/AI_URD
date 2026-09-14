"""一個指令，產出一份角色 A 可以直接吃的測試報告。

用法（在 urd_studio/ 根目錄）：
    python tools/testkit.py                     # 本機全套，不需要網路
    python tools/testkit.py --tgenie            # 再加上 t-Genie 的 --selftest
    python tools/testkit.py --note "跑了三輪"    # 附一句話

報告寫在 `reports/TESTREPORT_<build>_<時間戳>.txt`（跟 `runs/` 同一層，
就在程式旁邊，不必去 `%LOCALAPPDATA%` 翻）。

## 為什麼要有這支腳本

開發（角色 A）與測試（角色 B）在兩台連不起來的機器上，中間隔著一次
複製貼上。這個迴路最容易壞在兩個地方，而且兩個都不會拋錯：

1. **版本對不上。** 角色 B 回報的行為描述的是一個已經改掉的程式。
   2026-09-02 為此白跑兩趟（`core/version.py` 的存在理由）。
   所以報告的第一行一定是 build 戳記，由程式印、不由人抄。
2. **證據掉在路上。** 最有價值的線索是 warn 與數字，手抄會掉字、
   會失真，而且沒有人會發現掉了哪一行。所以凡是機器量得到的，
   一律由機器採集。

## 這份報告最重要的一條規則

**機器採集**與**人工觀察**必須分開標示，而且不可以混寫。

這就是這個專案一直在守的「已驗證 / 已實作未驗證」紀律（見 `CLAUDE.md`
§2）套用在報告上：角色 A 看到「機器採集」那一段就知道那是量出來的，
看到「人工觀察」就知道那是角色 B 說的。混在一起的話，角色 A 會把一句
推測當成事實，然後據此改程式 —— 那比沒有報告更糟。
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

# 走真實平台外掛的那幾支**絕對不能**設 offscreen：offscreen 在多數機器上
# 一個字型都沒有，QFontMetrics 全部失真，「文字放不放得下」「一行幾個字」
# 這兩整類 bug 就完全量不到（AI_CONTEXT §9）。
REAL_PLATFORM = {"uitest_scale", "uitest_readability", "uitest_priority"}

STEP_TIMEOUT = 900


def _run(cmd, env=None, timeout=STEP_TIMEOUT):
    """跑一個子行程，回傳 (returncode, 輸出)。逾時與例外都當成失敗。"""
    e = dict(os.environ)
    # 子行程的輸出一律要 UTF-8：Windows 主控台預設 cp950，中文會變成亂碼，
    # 而亂碼的報告等於沒有報告。
    e["PYTHONIOENCODING"] = "utf-8"
    e.update(env or {})
    try:
        p = subprocess.run(cmd, cwd=ROOT, env=e, timeout=timeout,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "（逾時 %d 秒，已中止）" % timeout
    except Exception as ex:                                # noqa: BLE001
        return 1, "（無法執行：%s: %s）" % (type(ex).__name__, ex)


def _tail(text: str, n: int = 3) -> str:
    lines = [l for l in text.splitlines() if l.strip()]
    return " / ".join(lines[-n:]) if lines else "（沒有輸出）"


def _ng_lines(text: str, limit: int = 12):
    return [l.strip() for l in text.splitlines() if l.strip().startswith("NG")][:limit]


# --------------------------------------------------------------------------
def collect_env() -> list:
    from core.version import stamp
    out = ["版本戳記   : %s" % stamp().replace("\n", " "),
           "報告時間   : %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
           "機器       : %s / %s" % (platform.node(), platform.platform()),
           "Python     : %s" % sys.version.split()[0],
           "直譯器     : %s" % sys.executable]
    for mod in ("PyQt5", "docx", "pypdf", "playwright"):
        try:
            __import__(mod)
            out.append("套件 %-9s: 有" % mod)
        except ImportError:
            out.append("套件 %-9s: 沒有裝" % mod)
    return out


def collect_local() -> tuple:
    """本機全套。回傳 (報告行, 失敗項目)。不需要網路，公司／家裡都該全綠。"""
    lines, failed = [], []

    rc, out = _run([sys.executable, "-m", "compileall", "-q",
                    "core", "ai", "ui", "export", "tools", "main.py"])
    lines.append("[%s] compileall" % ("OK" if rc == 0 else "NG"))
    if rc != 0:
        failed.append("compileall")
        lines += ["      " + l for l in out.splitlines()[:10]]

    # compileall 抓不到 NameError 與漏掉的 import，一定要真的載入一次。
    rc, out = _run([sys.executable, "-c",
                    "import ai.engine, ui.app, export.docx_writer, export.pdf_writer"])
    lines.append("[%s] import 冒煙測試" % ("OK" if rc == 0 else "NG"))
    if rc != 0:
        failed.append("import")
        lines += ["      " + l for l in out.splitlines()[-6:]]

    rc, out = _run([sys.executable, "tools/selfcheck.py"])
    passed = [l for l in out.splitlines() if "通過" in l]
    lines.append("[%s] selfcheck　%s" % ("OK" if rc == 0 else "NG",
                                        passed[-1].strip() if passed else _tail(out, 1)))
    # **貼漏檔案時這一段是唯一的保險。** selfcheck 的未套用清單會直接指名
    # 是哪個檔案還是舊的 —— 角色 B 把它原樣帶回來，角色 A 就知道要請
    # 使用者重貼哪一個檔。
    miss = out[out.index("以下項目未套用"):] if "以下項目未套用" in out else ""
    if miss:
        lines += ["      " + l for l in miss.splitlines()[:14]]
    if rc != 0:
        failed.append("selfcheck")

    for name in sorted(f[:-3] for f in os.listdir(os.path.join(ROOT, "tools"))
                       if f.startswith("uitest_") and f.endswith(".py")):
        env = {} if name in REAL_PLATFORM else {"QT_QPA_PLATFORM": "offscreen"}
        rc, out = _run([sys.executable, "tools/%s.py" % name], env=env)
        note = "（真實平台）" if name in REAL_PLATFORM else ""
        if rc != 0:
            # **失敗的那一支重跑一次，而且如實說它重跑過。**
            # 實測過一次 uitest_editing 在連續跑的序列裡當掉、單獨跑又通過
            # （Qt ＋ offscreen 的間歇性當機）。兩種處理都是錯的：直接報紅
            # 會讓角色 A 去追一個不存在的 bug；悄悄重跑當沒事，則會把
            # 「每十次壞一次」這種真實缺陷藏起來，而那種缺陷在使用者端
            # 就是「偶爾整個程式關掉」。所以重跑，然後把兩次的結果都寫出來。
            rc2, out2 = _run([sys.executable, "tools/%s.py" % name], env=env)
            if rc2 == 0:
                lines.append("[間歇] %-22s %s第一次失敗、重跑通過 —— "
                             "不是穩定的失敗，但也不是沒事" % (name, note))
                lines += ["      第一次的輸出："]
                lines += ["      " + l for l in
                          (_ng_lines(out) or out.splitlines()[-6:])]
                failed.append(name + "（間歇）")
                continue
            rc, out = rc2, out2
        lines.append("[%s] %-22s %s%s" % ("OK" if rc == 0 else "NG", name, note,
                                          "" if rc == 0 else "　← 見下方"))
        if rc != 0:
            failed.append(name)
            lines += ["      " + l for l in (_ng_lines(out) or out.splitlines()[-6:])]
    return lines, failed


def collect_tgenie() -> tuple:
    """只有公司環境跑得動。輸出原樣帶回來，不要摘要。"""
    rc, out = _run([sys.executable, "main.py", "--provider", "tgenie", "--selftest"],
                   timeout=600)
    lines = ["[%s] --selftest（返回碼 %d）" % ("OK" if rc == 0 else "NG", rc), ""]
    lines += out.splitlines()
    return lines, ([] if rc == 0 else ["tgenie-selftest"])


def collect_runs(limit: int = 2) -> list:
    """最近幾次執行的 ACTIVITY.log —— **這一段是整份報告最有價值的部分**。

    warn 是我們自己對那一次執行的判讀（AI 回的形狀不合約、流程圖沒有自己
    畫起訖節點、selector 失效…）。它們在開發機永遠不會出現，因為開發機
    連不到公司的模型。
    """
    from core.project import runs_dir
    rd = runs_dir()
    lines = ["執行紀錄目錄：%s" % rd]
    if not os.path.isdir(rd):
        return lines + ["（還沒有任何執行紀錄；跑過一次分析之後再產報告）"]
    dirs = sorted((d for d in os.listdir(rd)
                   if os.path.isdir(os.path.join(rd, d))), reverse=True)[:limit]
    if not dirs:
        return lines + ["（還沒有任何執行紀錄；跑過一次分析之後再產報告）"]
    for d in dirs:
        p = os.path.join(rd, d)
        calls = len([f for f in os.listdir(p) if f.endswith("_response.txt")])
        lines += ["", "── %s　（AI 回應檔 %d 個）" % (d, calls)]
        log = os.path.join(p, "ACTIVITY.log")
        if not os.path.exists(log):
            lines.append("   （沒有 ACTIVITY.log —— 這一次是舊版跑的）")
            continue
        body = open(log, encoding="utf-8", errors="replace").read().splitlines()
        warns = [l for l in body if "[WARN]" in l or "[ERROR]" in l]
        lines.append("   全部 %d 行，其中 warn/error %d 行" % (len(body), len(warns)))
        lines += ["   " + l for l in (warns or ["（沒有任何 warn，這是好消息）"])]
    return lines


MANUAL = """\
以下每一項都**只有人（或看得到畫面的代理）判斷得出來**，機器量不到。
照實寫，不確定就寫「不確定」—— 角色 A 會據此改程式，一句沒有把握的
肯定句比一句「不確定」貴得多。

[ ] 1. 這一次測了什麼？（用哪幾份逐字稿／附件／追問表，跑了幾輪）
       →

[ ] 2. 有沒有任何一步拋出 traceback 或整個關掉？
       有的話把**完整**的 traceback 貼在這裡（不要只貼最後一行）。
       →

[ ] 3. 畫面上有沒有看起來不對、但程式沒有報錯的地方？
       （文字被切掉、按鈕按了沒反應、數字前後不一致、空白區塊…）
       每一項寫「在哪一頁 / 我做了什麼 / 我預期看到什麼 / 實際看到什麼」。
       →

[ ] 4. 產出的 URD 內容品質如何？
       欄位有沒有亂填、佐證點回去對不對得上原文、有沒有「查無此句」。
       →

[ ] 5. 這一次有沒有截圖？檔名列在這裡（跟報告放同一個資料夾）。
       →

[ ] 6. 其他想告訴角色 A 的事。
       →
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="產出給角色 A 的測試報告")
    ap.add_argument("--tgenie", action="store_true",
                    help="加跑 t-Genie 的 --selftest（需要公司內網）")
    ap.add_argument("--note", default="", help="一句話說明這次測了什麼")
    ap.add_argument("--out", default="", help="自訂輸出路徑")
    a = ap.parse_args()

    from core.project import runs_dir
    from core.version import BUILD

    print("採集中…（本機全套大約需要兩到三分鐘）")
    parts = ["=" * 72,
             "URD Studio 測試報告",
             "=" * 72, ""]
    parts += collect_env()
    if a.note:
        parts += ["", "本次說明   : %s" % a.note]

    parts += ["", "", "=" * 72,
              "一、機器採集（以下每一行都是程式量出來的，不是人寫的）",
              "=" * 72, ""]
    local, failed = collect_local()
    parts += local

    if a.tgenie:
        parts += ["", "-" * 72, "t-Genie 連線測試", "-" * 72, ""]
        tg, tgf = collect_tgenie()
        parts += tg
        failed += tgf
    else:
        parts += ["", "（沒有加 --tgenie，這次沒有測 t-Genie 連線）"]

    parts += ["", "", "=" * 72,
              "二、執行紀錄裡的 warn（角色 A 最需要的就是這一段）",
              "=" * 72, ""]
    parts += collect_runs()

    parts += ["", "", "=" * 72,
              "三、人工觀察（以下由角色 B 填寫，角色 A 請當成「觀察」不是「量測」）",
              "=" * 72, "", MANUAL]

    parts += ["=" * 72,
              "結論：機器採集的部分 %s" % (
                  "全部通過" if not failed else "有 %d 項失敗 → %s"
                  % (len(failed), "、".join(failed))),
              "=" * 72]

    out = a.out or os.path.join(
        os.path.dirname(runs_dir()), "reports",
        "TESTREPORT_%s_%s.txt" % (BUILD, time.strftime("%Y%m%d_%H%M%S")))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    text = "\n".join(parts) + "\n"
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)

    print(text[-1200:])
    print("\n報告已寫入：\n  %s" % out)
    print("\n下一步：把「三、人工觀察」填完，連同截圖一起交給角色 A。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
