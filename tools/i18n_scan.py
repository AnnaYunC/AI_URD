"""翻譯檔覆蓋率檢查。

用法（在專案根目錄）：
    python tools/i18n_scan.py           # 檢查所有語言
    python tools/i18n_scan.py --fix     # 把缺少的 key 補成空字串，方便逐條填

為什麼需要這支：翻譯檔用「中文原文」當 key，改了程式裡的中文就會靜默失去翻譯，
畫面上不會報錯，只會默默變回中文。這與 selfcheck.py 是同一個問題與同一個解法 ——
能用程式驗證的，就不要靠人記得。
"""

import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

I18N_DIR = os.path.join(ROOT, "config", "i18n")
SCAN_DIRS = ("ui",)


def collect_keys() -> set:
    """掃出程式碼裡所有 tr("...") 的字面字串。

    只認字面值：tr(variable) 這種動態呼叫無法靜態掃描，
    所以慣例上不要那樣寫 —— 要翻譯的字串一律直接寫在 tr() 裡。
    """
    keys = set()
    for base in SCAN_DIRS:
        for r, _, fs in os.walk(os.path.join(ROOT, base)):
            for fn in fs:
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(r, fn)
                try:
                    tree = ast.parse(open(path, encoding="utf-8").read())
                except SyntaxError:
                    continue
                for nd in ast.walk(tree):
                    if (isinstance(nd, ast.Call) and isinstance(nd.func, ast.Name)
                            and nd.func.id == "tr" and nd.args
                            and isinstance(nd.args[0], ast.Constant)
                            and isinstance(nd.args[0].value, str)):
                        keys.add(nd.args[0].value)
    return keys


def clip(s, n=42):
    s = s.replace("\n", "\\n")
    return s if len(s) <= n else s[:n] + "…"


def main() -> int:
    fix = "--fix" in sys.argv
    keys = collect_keys()
    print("程式碼中的可翻譯字串：%d 條" % len(keys))

    if not os.path.isdir(I18N_DIR):
        print("找不到 %s" % I18N_DIR)
        return 1

    bad = 0
    for fn in sorted(os.listdir(I18N_DIR)):
        if not fn.endswith(".json"):
            continue
        path = os.path.join(I18N_DIR, fn)
        try:
            data = json.load(open(path, encoding="utf-8"))
        except ValueError as e:
            print("\n%-8s [NG] JSON 格式錯誤：%s" % (fn, e))
            bad += 1
            continue

        have = {k for k in data if not k.startswith("_")}
        filled = {k for k in have if str(data.get(k, "")).strip()}
        missing = keys - filled
        orphan = have - keys

        status = "OK" if not missing and not orphan else "NG"
        print("\n%-8s [%s] 已譯 %d / %d" % (fn, status, len(filled), len(keys)))
        if missing:
            print("  缺少 %d 條：" % len(missing))
            for k in sorted(missing)[:8]:
                print("    - %s" % clip(k))
            if len(missing) > 8:
                print("    …其餘 %d 條" % (len(missing) - 8))
        if orphan:
            print("  已無對應程式碼、可刪除 %d 條：" % len(orphan))
            for k in sorted(orphan)[:5]:
                print("    - %s" % clip(k))

        if fix and missing:
            for k in missing:
                data.setdefault(k, "")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            print("  已補上 %d 條空白項目，請逐條填寫。" % len(missing))
        if missing or orphan:
            bad += 1

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
