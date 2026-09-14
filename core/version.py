"""版本戳記。

**存在的理由只有一個：讓「我跑的是哪一版」變成看得見的事。**

2026-09-02 的 `--cleanup` 除錯就吃過這個虧：使用者回傳的診斷輸出裡，
每一行都在描述一個我已經改掉的行為，而我花了一整輪才從輸出的措辭反推出
「那是舊版跑的」。診斷報告如果不說自己是哪一版產生的，兩邊就會對著不同
的程式碼討論同一段輸出。

`BUILD` 是**手動維護**的。自動從 git 取在打包後拿不到（dist 裡沒有 .git），
而 `git` 也不一定在 PATH 上；手動改一行字串沒有任何依賴，
而且改動時間點正好就是「這一批修好了、可以請使用者拉」的那一刻。
"""

from __future__ import annotations

import os

APP_NAME = "URD Studio"

# 每次要請使用者拉新版之前就往上加。格式：日期.當天第幾批
BUILD = "2026-09-14.3"

# 這一批修了什麼 —— 一句話就好，讓使用者對得起來自己拉到的是不是這個
BUILD_NOTE = ("修：AI 把表格回成物件時 User Roles 那一節打不開；"
              "停用的「下一筆」現在看得出來不能按；"
              "缺口清單只剩一個出口「追問表.docx」，訪談大綱與 Markdown 版移除")


def git_head() -> str:
    """開發環境才拿得到的 commit 短碼；打包後回空字串。

    直接讀 `.git/HEAD`，不呼叫 `git` —— 公司環境不保證 git 在 PATH 上，
    而為了一行版本號去 spawn 一個行程也不值得。
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    head = os.path.join(root, ".git", "HEAD")
    try:
        with open(head, "r", encoding="utf-8") as f:
            ref = f.read().strip()
        if ref.startswith("ref:"):
            path = os.path.join(root, ".git", ref[4:].strip())
            with open(path, "r", encoding="utf-8") as f:
                ref = f.read().strip()
        return ref[:7]
    except OSError:
        return ""


def stamp() -> str:
    """一行版本戳記，每一份診斷輸出的第一行都要有它。"""
    head = git_head()
    return "%s build %s%s　·　%s" % (
        APP_NAME, BUILD, ("（%s）" % head) if head else "", BUILD_NOTE)
