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
        # 設定 2026-09-15 起跟著產出放在 exe 旁邊（詞彙表本來就該跟著工具走），
        # 但它**不跟著使用者選的專案資料夾跑** —— 那是兩件事。
        check(not P.user_config_dir().startswith(tmp),
              "設定不跟著「專案檔位置」的設定跑",
              "跟著跑的話，換一次專案資料夾就等於換掉整份 selector 與詞表")
        check(P.user_config_dir().startswith(P.outputs_root()),
              "設定跟產出放在一起（exe 旁邊）", P.user_config_dir())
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


def test_config_next_to_exe():
    """設定與詞彙表也在 exe 旁邊 —— 但**不可以和隨程式散佈的預設同名**。

    2026-09-15 實測踩過：一開始把可寫設定也叫 `config`，於是開發環境下
    `outputs_root()/config` 就是 repo 裡那份進了版控的預設 ——
    個人設定直接寫進版控，而且 `seeded_user_config()` 的來源與目的地變成
    同一個檔案，三方合併當場失效（那正是「改了預設卻沒生效」踩過四次的坑）。
    """
    print("\n[設定在 exe 旁邊，但不跟預設同名]")
    from core import project as P
    cfg = P.user_config_dir()
    shipped = os.path.join(P.resource_dir(), "config")
    check(cfg.startswith(P.outputs_root()), "設定在產出根底下", cfg)
    check(os.path.abspath(cfg) != os.path.abspath(shipped),
          "**可寫設定與隨程式散佈的預設不是同一個資料夾**",
          "同名的話個人設定會寫進版控，而三方合併會靜默失效")
    check(os.path.isdir(shipped), "隨程式散佈的預設還在原地", shipped)


def test_migration():
    """舊位置的設定要搬過來。**不搬就是靜默資料遺失。**

    使用者改過的 selector、累積的 glossary、還有三方合併賴以判斷
    「使用者動過沒有」的 `.shipped` 快照，全部會被留在一個他不會再打開的
    資料夾裡，而程式看起來一切正常。
    """
    print("\n[舊設定會搬過來]")
    import shutil
    import tempfile
    from core import project as P

    old_dir = os.path.join(P.user_dir(), "config")
    os.makedirs(old_dir, exist_ok=True)
    probe = "__migrate_probe__.json"
    src = os.path.join(old_dir, probe)
    with open(src, "w", encoding="utf-8") as f:
        f.write('{"x": 1}')
    try:
        P._CONFIG_MIGRATED = False              # 重新跑一次搬遷
        dst = os.path.join(P.user_config_dir(), probe)
        check(os.path.exists(dst), "舊位置的檔案被複製過來", dst)
        check(os.path.exists(src), "**舊檔案不刪**（搬錯了還找得回來）")
        # 冪等：再跑一次不該出錯，也不該覆蓋
        with open(dst, "w", encoding="utf-8") as f:
            f.write('{"x": 2}')
        P._CONFIG_MIGRATED = False
        P.user_config_dir()
        with open(dst, encoding="utf-8") as f:
            check('"x": 2' in f.read(),
                  "已經存在的檔案不會被舊版蓋回去（冪等）")
    finally:
        for f in (src, dst):
            try:
                os.remove(f)
            except OSError:
                pass


def test_readonly_resources():
    print("\n[唯讀資源]")
    from core import project as P
    check(os.path.exists(os.path.join(P.resource_dir(), "ai", "prompts",
                                      "p1_extract.md")),
          "資源目錄找得到提示詞", P.resource_dir())


def test_project_folder():
    """**每個專案一個資料夾，名字取自逐字稿。**

    2026-09-23 使用者要求：`.urdproj` 與匯出檔散在同一層，他分不出哪一份
    屬於哪一個案子。每案一個資料夾之後，「存哪裡」不再是每次要回答的問題
    —— 存放位置的設定因此從右上角選單降級成 Export 頁的一行說明。

    這條檢查守的是那個前提：資料夾名稱要對、存檔要真的落在裡面、
    使用者另存到別處之後匯出要跟著他走（不可以又跳回預設位置）。
    """
    import shutil
    import tempfile
    from core import project as P
    from core import settings
    from core.schema import Meta, Source, URDDocument

    print("\n[每個專案一個資料夾]")
    tmp = tempfile.mkdtemp(prefix="urd_folder_")
    old = settings.get("workspace_dir", "")
    try:
        settings.set_value("workspace_dir", tmp)

        doc = URDDocument.blank(Meta(title="SSP 提名", date="2026-09-22"))
        doc.sources = [Source(id="T1", kind="interview",
                              title="transcript (2).docx · 訪談逐字稿")]
        check(P.folder_name(doc) == "transcript_(2)",
              "資料夾名稱取自逐字稿檔名（去掉副檔名與來源說明）",
              P.folder_name(doc))

        folder = P.project_folder(doc)
        check(os.path.isdir(folder) and os.path.dirname(folder) == tmp,
              "資料夾建在存放位置底下", folder)
        check(P.project_folder(doc) == folder,
              "**同一份逐字稿重跑沿用同一個資料夾**（不加 _2，否則上一次的產出就找不到了）")

        proj = P.Project(doc=doc)
        path = proj.save()
        check(os.path.dirname(os.path.abspath(path)) == folder,
              ".urdproj 存進那個資料夾", path)
        check(proj.folder() == folder, "Project.folder() 指向同一個地方")

        # 使用者自己另存到別處之後，匯出要跟著檔案走
        other = os.path.join(tmp, "另一個位置")
        os.makedirs(other, exist_ok=True)
        proj.save(os.path.join(other, "手動命名.urdproj"))
        check(os.path.normpath(proj.folder()) == os.path.normpath(other),
              "**另存到別處之後，folder() 跟著檔案走**，不會跳回預設位置",
              proj.folder())

        # 只有附件、沒有訪談時也要有名字
        doc2 = URDDocument.blank(Meta(title="只有 SOP"))
        doc2.sources = [Source(id="D1", kind="document", title="sample_sop.md")]
        check(P.folder_name(doc2) == "sample_sop",
              "沒有訪談時退回第一份來源的檔名", P.folder_name(doc2))
        doc3 = URDDocument.blank(Meta(title="連來源都沒有"))
        check(P.folder_name(doc3), "連來源都沒有時仍然給得出名字",
              P.folder_name(doc3))
    finally:
        settings.set_value("workspace_dir", old)
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    test_defaults()
    test_credentials_never_move()
    test_fallback()
    test_config_next_to_exe()
    test_migration()
    test_readonly_resources()
    test_project_folder()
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
