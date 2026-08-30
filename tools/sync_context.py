"""把外層的 CLAUDE.md 同步成 repo 內的 AI_CONTEXT_URD_Studio.md。

用法（在 urd_studio/ 根目錄）：
    python tools/sync_context.py            # 同步
    python tools/sync_context.py --check    # 只檢查是否已同步，不寫入

為什麼要有這支：這個專案已經因為「文件說有、程式碼沒有」吃過一次大虧，
而兩份幾乎相同的文件手動維護，遲早會變成第二次。權威來源只有一份 ——
**repo 外層的 `CLAUDE.md`**（Claude Code 會自動載入它），
這裡的 `AI_CONTEXT_URD_Studio.md` 是它剝除本機專屬段落之後的可攜版本。

剝除的是 ``<!-- LOCAL-ONLY:START ... LOCAL-ONLY:END -->`` 包起來的區塊：
那裡面寫的是「這台開發機裝了什麼、沒裝什麼」，對拿到 repo 的人沒有意義，
留著只會讓人以為自己的環境也長那樣。

外層檔案不存在時（例如在公司環境 clone 下來）**不是錯誤** ——
那邊沒有外層 CLAUDE.md，AI_CONTEXT 就是現成的權威版本，直接跳過即可。
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(os.path.dirname(ROOT), "CLAUDE.md")
DST = os.path.join(ROOT, "AI_CONTEXT_URD_Studio.md")

LOCAL_ONLY = re.compile(
    r"<!-- LOCAL-ONLY:START.*?<!-- LOCAL-ONLY:END -->\n*", re.S)


def portable(text: str) -> str:
    return LOCAL_ONLY.sub("", text)


def main(argv) -> int:
    check_only = "--check" in argv

    if not os.path.exists(SRC):
        print("外層 %s 不存在，跳過同步。" % os.path.basename(SRC))
        print("（在公司環境 clone 下來時屬正常：AI_CONTEXT 本身就是權威版本。）")
        return 0

    with open(SRC, encoding="utf-8", newline="") as f:
        want = portable(f.read())

    have = ""
    if os.path.exists(DST):
        with open(DST, encoding="utf-8", newline="") as f:
            have = f.read()

    if have == want:
        print("已同步：AI_CONTEXT_URD_Studio.md 與外層 CLAUDE.md 一致。")
        return 0

    if check_only:
        print("**不同步**：AI_CONTEXT_URD_Studio.md 落後於外層 CLAUDE.md。")
        print("請跑：python tools/sync_context.py")
        return 1

    with open(DST, encoding="utf-8", newline="", mode="w") as f:
        f.write(want)
    stripped = len(want) - len(have) if have else len(want)
    print("已同步 AI_CONTEXT_URD_Studio.md（%+d 字）。" % stripped)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
