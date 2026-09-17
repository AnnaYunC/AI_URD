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
SCAN_DIRS = ("ui", "ai")

# 介面翻譯的呼叫名稱。`ai/engine.py` 的 `tr` 已經是 core.transcript，
# 所以那裡把 core.i18n.tr 取名成 ui_text —— 不把它列進來的話，
# 步驟結語那幾條會永遠掃不到，而這支工具會理直氣壯地說「全部翻好了」。
CALL_NAMES = ("tr", "ui_text")

# **UI 會翻譯、但字串不在 tr() 裡的資料來源。**
#
# 章節副標、欄位說明、步驟說明、評分子項的說明與 ⓘ 內容都存在資料結構裡
# （它們屬於規格，不屬於畫面），UI 是在顯示的時候才過 tr()。純掃 tr("...")
# 看不到它們 —— 於是新增一個 Section 之後，它的副標會在英文介面底下靜默
# 變回中文，而這支工具照樣印 OK。那正是這個專案最怕的那種失效。
#
# 用 AST 讀而不是 import：這支工具要能在沒有 PyQt5 的環境跑。
# (檔案, 常數名稱, 取哪一個位置) —— 位置是 tuple 的索引，None 代表取 dict 的值。
DATA_TUPLES = (
    ("ai/engine.py", "STEPS", 1),                 # 步驟說明
    ("core/schema.py", "QUALITY_SUBSCORES", 2),   # 評分子項說明
)
DATA_DICTS = (
    ("ui/tab_analysis.py", "SUBSCORE_HELP"),      # 評分子項的 ⓘ 內容
)
# 這些關鍵字參數的字面值一律是介面文字（SectionSpec / FieldSpec）。
DATA_KWARGS = (("core/schema.py", ("subtitle", "hint")),)


def _parse(rel: str):
    try:
        return ast.parse(open(os.path.join(ROOT, rel), encoding="utf-8").read())
    except (OSError, SyntaxError):
        return None


def _assigned(tree, name):
    for nd in ast.walk(tree):
        if isinstance(nd, ast.Assign):
            for t in nd.targets:
                if isinstance(t, ast.Name) and t.id == name:
                    return nd.value
    return None


def _str(nd):
    return nd.value if isinstance(nd, ast.Constant) and isinstance(nd.value, str) else None


def data_keys() -> set:
    """資料結構裡、由 UI 在顯示時才翻譯的字串。"""
    keys = set()
    for rel, name, idx in DATA_TUPLES:
        tree = _parse(rel)
        seq = _assigned(tree, name) if tree else None
        for item in getattr(seq, "elts", []):
            elts = getattr(item, "elts", [])
            if len(elts) > idx:
                s = _str(elts[idx])
                if s:
                    keys.add(s)
    for rel, name in DATA_DICTS:
        tree = _parse(rel)
        node = _assigned(tree, name) if tree else None
        for v in getattr(node, "values", []):
            s = _str(v)
            if s:
                keys.add(s)
    for rel, names in DATA_KWARGS:
        tree = _parse(rel)
        for nd in ast.walk(tree) if tree else []:
            if isinstance(nd, ast.Call):
                for kw in nd.keywords:
                    if kw.arg in names:
                        s = _str(kw.value)
                        if s:
                            keys.add(s)
    return keys


def collect_keys() -> set:
    """掃出程式碼裡所有 tr("...") / ui_text("...") 的字面字串，
    再加上 `data_keys()` 那些存在資料結構裡、顯示時才翻譯的字串。

    tr(variable) 這種動態呼叫無法靜態掃描，所以慣例上不要那樣寫 ——
    唯一的例外是上面那張表列出來的資料來源，它們由 `data_keys()` 負責。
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
                            and nd.func.id in CALL_NAMES and nd.args
                            and isinstance(nd.args[0], ast.Constant)
                            and isinstance(nd.args[0].value, str)):
                        keys.add(nd.args[0].value)
    return keys | data_keys()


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
