"""隨程式散佈的檔案清單＋指紋：讓 selfcheck 直接說出「哪幾個檔案還是舊的」。

**為什麼需要它**：公司那台只能一個檔案一個檔案手動貼（不能 git pull）。
2026-10-16 實測：`tools/selfcheck.py` 貼了新版、九個畫面檔還是舊的，
selfcheck 印出 29 條「契約不一致」—— 每一條都在描述舊檔的症狀，
使用者得自己從行號反推「是哪幾個檔案沒貼」。這份清單把答案直接給出來。

指紋比的是**拿掉所有空白之後的內容**（BOM、換行、縮排、行尾空白都不算）。
手動貼上與編輯器存檔常常改到這些 —— 2026-10-16 實測：公司那台的
`config/intake_scope.json` 內容一字不差，只是被編輯器重新排成 4 格縮排，
第一版（只忽略換行與行尾空白）就把它誤報成舊檔，連帶三個九月以後沒動過的檔案。
誤報的清單沒有人會信，所以寧可寬：只差在空白的兩個版本，實務上不會是新舊版。

開發機（有 .git）上 selfcheck 會自動重建這份清單；**commit 時要一起加進去**
（`git add tools/manifest.json`）。公司那台只比對、不重建。

    python tools/manifest.py          # 重建 tools/manifest.json
"""
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = "tools/manifest.json"

# 隨程式散佈、會影響程式行為的檔案。文件、範例、快照不列 —— 它們貼漏了不會壞。
INCLUDE = ("main.py", "requirements.txt", "URD_Studio.spec", "build.bat",
           "core/*.py", "ai/*.py", "ai/prompts/*", "ai/prompts/rules/*",
           "ui/*.py", "ui/widgets/*.py", "export/*.py", "tools/*.py",
           "config/*.json", "config/i18n/*.json")
# **`fonts/` 不列**（2026-10-20）：公司那台下載不到 Noto 字型檔，列進來的話 selfcheck
# 永遠報「沒貼到」、build.bat 因此不准打包。字型是選用的 —— 介面用微軟正黑體，
# 匯出的字型清單在 Noto 後面都接著微軟正黑體，缺檔時 `theme.load_fonts()` 不拋錯。
# 程式自己會寫入的檔案（詞表會隨使用累積），跟 GitHub 版不同是正常的。
EXCLUDE = ("config/glossary.json", MANIFEST)
# 使用者可能在公司自己改過的設定：不同時照樣列出，但註明「是你改的就不用理」。
USER_EDITABLE = ("config/tgenie_profile.json", "config/env_constraints.json",
                 "config/solution_scheme.json", "config/priority_scheme.json",
                 "config/aspect_scheme.json")
_BINARY = (".ttf", ".otf", ".png", ".ico")
# 指紋算法的版本。manifest.py 與 manifest.json 只貼了其中一個的話，兩邊算法不同，
# 每個檔案都會被報成舊的 —— selfcheck 看到版本不同就直接說「這兩個要一起貼」。
# 1 = 只忽略換行與行尾空白（2026-10-16 早上）；2 = 忽略所有空白。
ALGO = 2


def in_scope(rel: str) -> bool:
    if rel in EXCLUDE:
        return False
    return any(fnmatch.fnmatchcase(rel, p) and rel.count("/") == p.count("/")
               for p in INCLUDE)


def fingerprint(data: bytes, rel: str) -> str:
    if not rel.lower().endswith(_BINARY):
        text = data.decode("utf-8", errors="replace").replace("﻿", "")
        data = re.sub(r"\s+", "", text).encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:16]


def _read(rel: str) -> bytes:
    with open(os.path.join(ROOT, rel), "rb") as f:
        return f.read()


def _git(*args, inp=None) -> bytes:
    return subprocess.run(["git", "-C", ROOT] + list(args), input=inp,
                          capture_output=True, check=True).stdout


def is_dev() -> bool:
    return os.path.isdir(os.path.join(ROOT, ".git"))


def tracked() -> list:
    # 也收「新加、還沒 commit」的檔案：清單是在 commit 之前重建的，只看已追蹤的
    # 話，這一輪新增的檔案會漏掉（2026-10-16 manifest.py 自己就漏了一次）。
    out = _git("-c", "core.quotepath=false", "ls-files", "--cached", "--others",
               "--exclude-standard").decode("utf-8")
    return sorted(r for r in out.splitlines() if in_scope(r) and os.path.exists(os.path.join(ROOT, r)))


def _build_stamp() -> str:
    sys.path.insert(0, ROOT)
    from core.version import BUILD
    return BUILD


def build() -> dict:
    return {"build": _build_stamp(), "algo": ALGO,
            "files": {r: fingerprint(_read(r), r) for r in tracked()}}


def write() -> dict:
    m = build()
    with open(os.path.join(ROOT, MANIFEST), "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    return m


def load():
    try:
        with open(os.path.join(ROOT, MANIFEST), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def compare(m: dict) -> dict:
    """回傳 {"missing": [...], "stale": [...], "edited_config": [...]}。"""
    out = {"missing": [], "stale": [], "edited_config": []}
    for rel, want in sorted((m.get("files") or {}).items()):
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            out["missing"].append(rel)
        elif fingerprint(_read(rel), rel) != want:
            out["edited_config" if rel in USER_EDITABLE else "stale"].append(rel)
    return out


def head_consistent() -> list:
    """開發機：HEAD 裡的清單跟 HEAD 裡的檔案對不對得上。

    對不上代表某一次 commit 改了檔案卻沒把重建的清單一起加進去 —— 推上去之後，
    公司那台會把**已經貼對的**檔案誤報成舊的。回傳對不上的檔案。"""
    try:
        m = json.loads(_git("show", "HEAD:" + MANIFEST).decode("utf-8"))
    except Exception:                                     # noqa: BLE001
        return ["（HEAD 裡沒有 %s）" % MANIFEST]
    files = m.get("files") or {}
    names = sorted(files)
    if not names:
        return []
    # HEAD 裡有、清單裡沒有的檔案：公司那台根本不會去比對它，貼漏了也不會被點名。
    head_files = _git("-c", "core.quotepath=false", "ls-tree", "-r", "--name-only",
                      "HEAD").decode("utf-8").splitlines()
    unlisted = [r for r in head_files if in_scope(r) and r not in files]
    req = "".join("HEAD:%s\n" % n for n in names).encode("utf-8")
    raw = _git("cat-file", "--batch", inp=req)
    bad, i = [], 0
    for n in names:
        nl = raw.index(b"\n", i)
        head = raw[i:nl].split()
        if len(head) < 3 or head[1] == b"missing":
            bad.append(n)
            i = nl + 1
            continue
        size = int(head[2])
        body = raw[nl + 1:nl + 1 + size]
        i = nl + 1 + size + 1
        if fingerprint(body, n) != files[n]:
            bad.append(n)
    return bad + ["%s（不在清單裡）" % r for r in unlisted]


if __name__ == "__main__":
    m = write()
    print("%s：%d 個檔案（BUILD %s）" % (MANIFEST, len(m["files"]), m["build"]))
