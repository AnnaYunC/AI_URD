"""檔案位置驗收：**產出在 exe 旁邊，憑證永遠不跟著走。**

2026-09-15 使用者定案：「所有產出都放在 user 開的 .exe 檔旁邊，除了 URD
或理論上是 user 要看的，才讓他可選放在哪。」

這支守三件事，每一件都不會拋錯：

1. **產出要在看得見的地方。** 放進 `%LOCALAPPDATA%` 的東西，多數使用者
   一輩子不會知道它存在（2026-09-02 回報「沒有 runs 資料夾」，其實一直都在）。
2. **憑證不可以跟著走。** `.browser_profile` 內含 SSO 登入狀態。exe 放在
   共用磁碟時，憑證跟過去就是多人共用同一個登入 —— 而這件事不會拋錯，
   只會在某天變成一個沒有人查得出來的資安事件。
3. **寫不進去要退回，不是拋例外。** exe 常被放在 Program Files。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    print("  %s  %s%s" % ("OK " if ok else "NG ", what,
                          "" if ok else "  <- " + detail))
    if not ok:
        FAILED.append(what)


def test_defaults():
    print("\n[預設位置]")
    from core import project as P
    prog = P.program_dir()
    check(P.outputs_root() == prog, "產出根 = 程式所在目錄",
          "實際：%s" % P.outputs_root())
    check(P.runs_dir().startswith(prog), "runs 在程式旁邊", P.runs_dir())
    check(P.workspace_dir().startswith(prog), "專案檔預設在程式旁邊",
          P.workspace_dir())


def test_credentials_never_move():
    """**這一條是這支工具存在的主要理由。**"""
    print("\n[憑證與個人設定不跟著走]")
    from core import project as P, settings
    prog = P.program_dir()
    keep = settings.get("workspace_dir", "")
    try:
        # 使用者把專案檔指到別的地方 —— 憑證與設定都不可以跟著跑
        import tempfile
        tmp = tempfile.mkdtemp()
        settings.set_value("workspace_dir", tmp)
        check(P.workspace_dir() == tmp, "專案檔跟著設定走", P.workspace_dir())
        check(not P.browser_profile_dir().startswith(tmp),
              "**SSO 登入狀態不跟著走**",
              "憑證跟著使用者選的資料夾跑 = 多人共用同一個登入")
        check(not P.browser_profile_dir().startswith(prog),
              "**SSO 登入狀態也不在程式旁邊**",
              "exe 放在共用磁碟時，那等於把憑證放在大家都拿得到的地方")
        check(P.browser_profile_dir().startswith(P.user_dir()),
              "憑證留在個人目錄")
        check(P.user_config_dir().startswith(P.user_dir()),
              "個人設定留在個人目錄",
              "設定裡有 selector 與詞表，那是「這台機器這個人」的東西")
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    finally:
        settings.set_value("workspace_dir", keep)


def test_fallback():
    print("\n[寫不進去要退回]")
    from core import project as P, settings
    keep = settings.get("workspace_dir", "")
    try:
        bogus = os.path.join(ROOT, "___不存在的磁碟___" ) if os.name != "nt" \
            else "Z:\\__no_such_drive__\\x"
        settings.set_value("workspace_dir", bogus)
        got = P.workspace_dir()
        check(got != bogus and os.path.isdir(got),
              "指到寫不進去的位置 -> 退回預設，而不是拋例外",
              "實際：%s" % got)
    finally:
        settings.set_value("workspace_dir", keep)

    # 負向控制：把 _writable 弄成永遠 True，退回機制就失效了
    real = P._writable
    try:
        P._writable = lambda d: True
        settings.set_value("workspace_dir", bogus)
        check(P.workspace_dir() == bogus,
              "負向控制：_writable 永遠 True 時就不會退回（證明退回真的來自它）")
    finally:
        P._writable = real
        settings.set_value("workspace_dir", keep)


def test_readonly_resources():
    print("\n[唯讀資源]")
    from core import project as P
    check(os.path.exists(os.path.join(P.resource_dir(), "ai", "prompts",
                                      "p1_extract.md")),
          "資源目錄找得到提示詞", P.resource_dir())


def main() -> int:
    test_defaults()
    test_credentials_never_move()
    test_fallback()
    test_readonly_resources()
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("檔案位置全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
