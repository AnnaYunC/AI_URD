#!/usr/bin/env python3
"""把整個 URD Studio 專案打成一份可貼上的單檔快照 / 從快照還原。

為什麼需要這個：專案知識庫有時只吃純文字，不吃 zip。這支腳本把所有原始碼
串成一個 Markdown 檔（可直接貼進對話或知識庫），需要時再還原成完整目錄。

用法：
    python tools/bundle.py pack            # 產生 URD_Studio_bundle.md
    python tools/bundle.py pack --code     # 只含程式與提示詞，不含文件（檔案較小）
    python tools/bundle.py unpack <file>   # 從快照還原到 ./restored/
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 要收進快照的副檔名。二進位檔（png / docx / zip）一律排除。
EXTS = {".py", ".md", ".json", ".txt", ".spec", ".bat", ".gitignore"}

# 不論如何都跳過的目錄：執行期產物與快取，不屬於原始碼
SKIP_DIRS = {"__pycache__", "runs", "workspace", "shots", "dist", "build",
             ".git", ".venv", ".venv-build", ".browser_profile"}

# --code 模式會略過的路徑前綴（文件與範例佔的篇幅比程式還多）
DOC_PREFIXES = ("docs/", "samples/", "README.md")

FENCE = {".py": "python", ".json": "json", ".md": "markdown",
         ".spec": "python", ".bat": "bat", ".txt": "text"}

MARK = "=== FILE: "


def iter_files(code_only: bool):
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in sorted(files):
            rel = os.path.relpath(os.path.join(base, fn), ROOT).replace("\\", "/")
            ext = os.path.splitext(fn)[1].lower()
            if fn == ".gitignore":
                ext = ".gitignore"
            if ext not in EXTS:
                continue
            # 別把先前產生的快照收進新的快照裡（會滾雪球）
            if fn.startswith("URD_Studio_bundle"):
                continue
            if code_only and rel.startswith(DOC_PREFIXES):
                continue
            yield rel


def pack(code_only: bool) -> int:
    out = ["# URD Studio — 原始碼快照", "",
           "由 `tools/bundle.py` 產生。要還原成目錄，把本檔存成 `bundle.md` 後執行：", "",
           "```", "python tools/bundle.py unpack bundle.md", "```", ""]
    n = 0
    total = 0
    for rel in iter_files(code_only):
        path = os.path.join(ROOT, rel)
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        lang = FENCE.get(os.path.splitext(rel)[1].lower(), "text")
        # 檔案本身可能含有 ``` （例如提示詞模板），用四個反引號當外層圍籬
        out.append("%s%s" % (MARK, rel))
        out.append("````" + lang)
        out.append(text.rstrip("\n"))
        out.append("````")
        out.append("")
        n += 1
        total += len(text)

    name = "URD_Studio_bundle%s.md" % ("_code" if code_only else "")
    dest = os.path.join(ROOT, name)
    with open(dest, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print("已產生 %s" % dest)
    print("%d 個檔案，約 %d 字，估計 %d K tokens" % (n, total, total // 3000))
    return 0


def unpack(src: str) -> int:
    with open(src, "r", encoding="utf-8") as f:
        lines = f.read().split("\n")
    dest_root = os.path.join(os.getcwd(), "restored")
    i, n = 0, 0
    while i < len(lines):
        if not lines[i].startswith(MARK):
            i += 1
            continue
        rel = lines[i][len(MARK):].strip()
        i += 1
        if i < len(lines) and lines[i].startswith("````"):
            i += 1
        body = []
        while i < len(lines) and not lines[i].startswith("````"):
            body.append(lines[i])
            i += 1
        i += 1
        path = os.path.join(dest_root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(body) + "\n")
        n += 1
    print("已還原 %d 個檔案到 %s" % (n, dest_root))
    return 0


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0] not in ("pack", "unpack"):
        print(__doc__)
        return 1
    if args[0] == "pack":
        return pack("--code" in args)
    if len(args) < 2:
        print("用法：python tools/bundle.py unpack <快照檔>")
        return 1
    return unpack(args[1])


if __name__ == "__main__":
    sys.exit(main())
