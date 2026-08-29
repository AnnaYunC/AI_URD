"""打包產物驗收：確認該收的檔案真的進到 dist 裡。

用法（在 urd_studio/ 根目錄，pyinstaller 跑完之後）：
    python tools/verify_dist.py [dist/URD_Studio]

為什麼需要一支獨立的工具：``tools/selfcheck.py`` 驗的是「原始碼有沒有改到」，
它在開發機上永遠會通過，因為原始碼就在那裡。但 **exe 是另一回事** ——
提示詞、config、Playwright 的 node driver 都是靠 .spec 的 datas / collect_all
收進去的，漏一項不會讓打包失敗，只會讓使用者端在跑到那一步時才炸，
而且錯誤訊息通常和真正的原因無關（AI 收到空白提示詞看起來像模型變笨，
不像檔案沒收到）。

回傳碼：0 全通過；1 有缺項。build.bat 依此決定要不要停下來提醒。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DIST = os.path.join(ROOT, "dist", "URD_Studio")

# (相對於 dist 根目錄的路徑, 種類, 說明, 是否致命)
#   種類 file / dir / any_of
CHECKS = [
    ("URD_Studio.exe", "file", "主程式", True),

    # --- 唯讀資源。core.project.resource_dir() 會去這裡找 ---
    ("ai/prompts/p0_terms.md", "file", "P0.5 專有名詞提示詞", True),
    ("ai/prompts/p1_extract.md", "file", "P1 擷取提示詞（resource_dir 的標記檔）", True),
    ("ai/prompts/p2_consolidate.md", "file", "P2 收斂提示詞", True),
    ("ai/prompts/p3a_detail.md", "file", "P3a 需求細節提示詞", True),
    ("ai/prompts/p3b_narrative.md", "file", "P3b 敘事提示詞", True),
    ("ai/prompts/p3c_roles_nfr.md", "file", "P3c 角色與 NFR 提示詞", True),
    ("ai/prompts/p4_review.md", "file", "P4 審查提示詞", True),

    ("config/tgenie_profile.json", "file", "t-Genie selector 設定", True),
    ("config/priority_scheme.json", "file", "優先級詞彙表", True),
    ("config/glossary.json", "file", "共用專有名詞詞表", False),
    ("config/i18n/en.json", "file", "英文語系", False),

    ("samples/sample_transcript.txt", "file", "範例逐字稿", False),
    ("tools/report.py", "file", "--report 用 runpy 執行，必須是實體檔案", True),

    # --- Playwright。node driver 是外部執行檔，相依分析找不到 ---
    ("playwright/driver", "dir", "Playwright node driver（最容易漏的一項）", True),
]

# onedir 打包會把大部分東西放進 _internal/。兩個位置都找。
PREFIXES = ["", "_internal"]


def _resolve(dist: str, rel: str):
    for pre in PREFIXES:
        p = os.path.join(dist, pre, *rel.split("/")) if pre \
            else os.path.join(dist, *rel.split("/"))
        if os.path.exists(p):
            return p
    return None


def main(argv) -> int:
    dist = argv[1] if len(argv) > 1 else DEFAULT_DIST
    if not os.path.isdir(dist):
        print("找不到打包產物：%s" % dist)
        print("請先執行 build.bat 或 pyinstaller URD_Studio.spec --noconfirm --clean")
        return 1

    print("驗收目錄：%s" % dist)
    missing, warn = [], []
    for rel, kind, desc, fatal in CHECKS:
        p = _resolve(dist, rel)
        ok = bool(p) and (os.path.isdir(p) if kind == "dir" else os.path.isfile(p))
        if not ok:
            (missing if fatal else warn).append((rel, desc))

    total = len(CHECKS)
    print("通過 %d / %d" % (total - len(missing) - len(warn), total))

    if warn:
        print("\n以下缺項不致命，但功能會少一塊：")
        for rel, desc in warn:
            print("  %-34s %s" % (rel, desc))
    if missing:
        print("\n以下缺項會讓 exe 在使用者端失敗：")
        for rel, desc in missing:
            print("  %-34s %s" % (rel, desc))
        print("\n修法：檢查 URD_Studio.spec 的 datas / collect_all 是否涵蓋這些路徑。")
        return 1

    print("\ndist 內容完整。")
    print("提醒：**必須在沒裝 Python 的機器上實測**，開發機上的 exe 會意外地")
    print("      借用到本機環境，看不出真正的缺件。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
