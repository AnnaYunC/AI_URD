"""專案檔（.urdproj）讀寫。

鐵則：所有執行期檔案一律放在「程式旁邊」，不是 cwd（沿用前代工具的教訓，
打包成 exe 後 cwd 會是使用者當下的任意目錄）。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Dict, List, Optional

from .schema import SRC_KIND_INTERVIEW, URDDocument
from .transcript import TranscriptDoc

if TYPE_CHECKING:                                  # pragma: no cover
    # 只給型別註解用。**執行期不可以 import**：`core/intake.py` 反過來
    # import 了這個檔案，真的載入會造成循環（`from __future__ import
    # annotations` 讓註解維持字串，所以這樣就夠了）。
    from .intake import IntakeForm
    from .solution import SolutionPreview

PROJECT_EXT = ".urdproj"


APP_NAME = "URD Studio"


# 用來確認「這個目錄真的是資源目錄」的標記檔。
# 只推算路徑而不驗證的話，PyInstaller 在 onefile / onedir 之間換一次，
# 或使用者把 exe 搬到別的資料夾，就會安靜地讀不到提示詞 ——
# 症狀是 AI 收到空白提示詞，回覆看起來像模型變笨，而不是像路徑錯誤。
_RESOURCE_MARKER = os.path.join("ai", "prompts", "p1_extract.md")


def _looks_like_resource_dir(d: str) -> bool:
    return bool(d) and os.path.exists(os.path.join(d, _RESOURCE_MARKER))


def resource_dir() -> str:
    """**唯讀**資源目錄：提示詞、預設設定、範例逐字稿。

    這些檔案隨程式一起散佈，所有使用者共用同一份，程式不會寫入它們。
    PyInstaller onefile 會把資料解壓到 ``sys._MEIPASS``；onedir 則在 exe 旁邊。

    採**探測式**而非單純推算：依序試幾個候選位置，用標記檔驗證，
    第一個通過的就是答案。全部落空時回退到最合理的推算值，
    讓後續的錯誤訊息落在「找不到提示詞」而不是更難懂的地方。
    """
    cands = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", "")
        exe_dir = os.path.dirname(sys.executable)
        cands += [meipass, exe_dir, os.path.join(exe_dir, "_internal")]
    cands.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for d in cands:
        if _looks_like_resource_dir(d):
            return d
    return next((d for d in cands if d), os.getcwd())


def user_dir() -> str:
    """**可寫**的個人目錄：專案檔、執行紀錄、登入 session、個人詞表。

    刻意不放在 exe 旁邊，原因有三：
    1. exe 常被放在共用磁碟或 Program Files，那裡通常沒有寫入權限。
    2. ``.browser_profile`` 內含使用者的 SSO 登入狀態，**絕對不能多人共用**。
    3. 同一台機器多人登入時，各自的專案不該互相看見。
    """
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def app_dir() -> str:
    """相容舊呼叫端。新程式請明確使用 resource_dir() 或 user_dir()。"""
    return resource_dir()


def _sub(base: str, name: str) -> str:
    d = os.path.join(base, name)
    os.makedirs(d, exist_ok=True)
    return d


def outputs_root() -> str:
    """**這個工具的產出放在哪裡。** 預設是使用者按下去的那個 exe 旁邊。

    2026-09-15 使用者定案：「所有產出都放在 user 開的 .exe 檔旁邊，
    除了 URD 或理論上是 user 要看的，才讓他可選放在哪。」

    理由是可發現性：要看執行紀錄的時候，人就在那個資料夾裡；
    跑去 `%LOCALAPPDATA%` 翻是一道沒有必要的門檻，而且多數使用者
    根本不知道那裡有東西。

    **但鐵則 8 的理由仍然成立**，所以寫不進去就自動退回 `user_dir()`：
    exe 常被放在 Program Files 或唯讀的共用磁碟，那裡不保證寫得進去，
    而在使用者端拋 PermissionError 是最糟的結果。判斷用 `_writable()`
    實際寫一個檔案，不用 `os.access`（Windows 上對 ACL 判不準）。

    **憑證與個人設定不歸這裡管**（見 `browser_profile_dir()` /
    `user_config_dir()`）：`.browser_profile` 內含 SSO 登入狀態，
    放到程式旁邊等於多人共用同一份憑證。那條線不跟著這個設定走。
    """
    d = program_dir()
    return d if _writable(d) else user_dir()


def workspace_dir() -> str:
    """`.urdproj` 的預設位置。**這一個使用者可以自己選。**

    專案檔是他要拿去開、去看、去寄的東西，所以位置該由他決定；
    `runs/` 那種診斷產物則沒有選的必要，跟著 `outputs_root()` 就好。

    設定值留空 = 用預設（`outputs_root()/workspace`）。設了就用他指定的，
    但**寫不進去一樣要退回**，否則改錯一個路徑就再也存不了檔。
    """
    custom = _setting("workspace_dir", "")
    if custom:
        try:
            os.makedirs(custom, exist_ok=True)
        except OSError:
            pass
        if _writable(custom):
            return custom
    return _sub(outputs_root(), "workspace")


def program_dir() -> str:
    """「執行程式的那個資料夾」。

    * 開發時：repo 根目錄（`main.py` 旁邊）。
    * 打包後：**exe 所在目錄**，不是 `sys._MEIPASS` —— onefile 的
      `_MEIPASS` 是每次執行都重新解壓、關掉就消失的暫存目錄，
      把執行紀錄寫進去等於沒有寫。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _writable(d: str) -> bool:
    """真的寫得進去嗎。**不要用 `os.access`** —— 它在 Windows 上對
    唯讀屬性與部分 ACL 判斷不準，唯一可靠的方法是實際寫一個檔案。"""
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def runs_dir() -> str:
    """執行紀錄的落腳處。

    **預設放在程式旁邊**（2026-09-02 使用者要求）：他要看的時候人就在那個
    資料夾裡，跑去 `%LOCALAPPDATA%` 翻是多一道沒有必要的門檻。

    但鐵則 8 的理由仍然成立 —— exe 常被放在 Program Files 或共用磁碟，
    那裡不一定寫得進去。所以**寫不進去就自動退回 `user_dir()`**，
    而不是讓程式在使用者端拋 PermissionError。

    `runs/` **刻意不讓使用者選位置**：它是診斷產物，不是他要拿去用的東西，
    多一個選項只是多一個可以設錯的地方。要選位置的是 `workspace_dir()`。

    `.browser_profile`（內含 SSO 登入狀態）與個人設定一律留在 `user_dir()`，
    **不跟著這個設定走**：那些是「這台機器上這個人的東西」，
    放到程式旁邊等於多人共用同一份憑證。
    """
    return _sub(outputs_root(), "runs")


def _setting(key: str, default):
    # 延遲匯入：settings 反過來依賴本模組的 user_config_dir()。
    # 讀不到一律回預設 —— 這是啟動路徑，設定檔壞掉不該讓程式起不來。
    try:
        from . import settings
        return settings.get(key, default)
    except Exception:                                     # noqa: BLE001
        return default


# 可寫設定的資料夾名稱。**刻意不叫 `config`** —— 那個名字已經被
# 「隨程式散佈的預設」用掉了（`resource_dir()/config`），同名會在開發環境
# 直接撞在一起。
USER_CONFIG_DIRNAME = "settings"

_CONFIG_MIGRATED = False


def user_config_dir() -> str:
    """設定與詞彙表。**跟產出放在一起，也就是 exe 旁邊。**

    2026-09-15 使用者問「為什麼放這麼多地方」，而他是對的。原本的分類是
    「這台機器這個人的東西」，但那條界線太寬：`priority_scheme.json` 自己
    就寫著「改這個檔就能換成貴部門的用語」—— 部門用語本來就該跟著工具走，
    glossary 也是團隊共用比各自累積有價值。真正需要隔離的只有憑證。

    所以規則收斂成一句話：**所有東西都在 exe 旁邊，只有登入狀態例外。**
    一個記不住的規則遲早會被繞過。
    """
    d = _sub(outputs_root(), USER_CONFIG_DIRNAME)
    # **絕對不可以跟隨程式散佈的預設是同一個資料夾。** 開發時
    # `outputs_root()` 與 `resource_dir()` 都是 repo 根目錄，所以如果這裡
    # 也叫 `config`，個人設定就會直接寫進版控裡那一份預設 ——
    # 而 `seeded_user_config()` 的 src 與 dst 會變成同一個檔案，
    # 三方合併當場失效（那正是踩過四次的那個坑）。實測 2026-09-15 發生過。
    if os.path.abspath(d) == os.path.abspath(os.path.join(resource_dir(), "config")):
        d = _sub(user_dir(), "config")
    _migrate_config_once(d)
    return d


def _migrate_config_once(new_dir: str) -> None:
    """把舊位置（個人目錄底下的 config）的設定搬過來。

    **不搬的話就是靜默資料遺失**：使用者改過的 selector、累積了半年的
    glossary、還有三方合併賴以判斷「使用者動過沒有」的 `.shipped` 快照，
    全部會被留在一個他不會再打開的資料夾裡，而程式看起來一切正常 ——
    正是這個專案踩過四次的那一種失效。

    只在新位置還沒有那個檔案時複製，所以是冪等的；**舊檔案不刪**，
    萬一搬錯了使用者還找得回來。每個行程只掃一次。
    """
    global _CONFIG_MIGRATED
    if _CONFIG_MIGRATED:
        return
    _CONFIG_MIGRATED = True
    old_dir = os.path.join(user_dir(), "config")
    if os.path.abspath(old_dir) == os.path.abspath(new_dir):
        return                      # exe 旁邊寫不進去，退回來的就是同一個位置
    if not os.path.isdir(old_dir):
        return
    try:
        for name in os.listdir(old_dir):
            src = os.path.join(old_dir, name)
            dst = os.path.join(new_dir, name)
            if os.path.isfile(src) and not os.path.exists(dst):
                shutil.copy2(src, dst)      # `.shipped` 快照也要一起搬
    except OSError:
        pass                        # 搬不動就用新位置的預設，不要讓程式起不來


def debug_dir(stamp: str = "") -> str:
    """除錯截圖（`--cleanup` 失敗時的現場）。**跟產出放在一起。**

    它存在的理由就是要給人看 —— 刪不掉時程式會直接打開這個資料夾。
    放進個人目錄等於埋起來。
    """
    d = _sub(outputs_root(), "cleanup_debug")
    return _sub(d, stamp) if stamp else d


def browser_profile_dir() -> str:
    """SSO 登入狀態。**唯一留在個人目錄的東西，而且不跟著任何設定走。**

    它等於憑證。exe 常被放在共用磁碟或多人共用的機器上，憑證跟過去就是
    多人共用同一個登入 —— 那不會拋錯，只會在某天變成沒有人查得出來的
    資安事件（鐵則 8）。
    """
    return _sub(user_dir(), ".browser_profile")


def resource_path(*parts: str) -> str:
    return os.path.join(resource_dir(), *parts)


def seeded_user_config(name: str) -> str:
    """回傳個人設定檔路徑，第一次執行時從隨程式散佈的預設複製一份。

    為什麼要種子檔：selector 與詞彙表是使用者**應該**要能改的東西，
    但打包後的資源目錄唯讀（onefile 甚至是暫存解壓目錄，重開就沒了）。
    先複製到 ``user_dir()/config/`` 才有一個穩定、可編輯的位置。

    **不覆蓋使用者改過的值**，但**我們改過的預設值要跟著更新** ——
    見 `_merge_shipped_defaults()`。這兩件事以前只做了前者，
    結果是「改了隨程式散佈的預設卻完全沒有效果」，而且是靜默的
    （2026-09-02 為此連續踩了兩次：preferred_model 與 auto_delete_conversations）。
    """
    dst = os.path.join(user_config_dir(), name)
    src = resource_path("config", name)
    if not os.path.exists(src):
        return dst
    if not os.path.exists(dst):
        try:
            shutil.copy2(src, dst)
            shutil.copy2(src, _shipped_snapshot(name))
        except OSError:
            return src                # 複製不了就直接用唯讀的那份，不要中斷
        return dst
    _merge_shipped_defaults(name, src, dst)
    return dst


# 快照機制上線**之前**就已經存在的個人設定檔沒有基準可以比，於是我們的
# 預設值永遠傳不過去。這裡明確列出「曾經是隨程式散佈的預設、現在改掉了」
# 的鍵與它的舊值 —— 個人檔如果還是那個舊值，就代表使用者從來沒動過它。
#
# **這是一次性的補丁，不是通用機制。** 快照存下來之後，往後的預設值變更
# 都走 `_merge_shipped_defaults()` 的三方合併，不需要再加東西進來。
# 每一筆都要能回答「為什麼確定使用者沒改過」，答不出來就不要加。
_LEGACY_DEFAULTS = {
    "tgenie_profile.json": {
        # 2026-09-02 之前一直是 false，而且從來沒有 UI 可以改它 ——
        # 個人檔裡是 false 就一定是繼承來的，不可能是使用者設的。
        "auto_delete_conversations": False,
    },
    "priority_scheme.json": {
        # 2026-09-15 之前的 labels 完全沒有 `label_en`，於是英文 URD 的
        # Priority 欄印的是「必要／重要」（公司實測四次執行全中）。
        #
        # 為什麼確定使用者沒改過：這三筆連 aliases 的順序都要一模一樣才算
        # 相符，而詞彙表存在的理由就是讓各部門換成自己的用語 —— 真的改過
        # 的人不可能剛好逐字等於這一份。不相符就原樣保留他的版本。
        "labels": [
            {"label": "必要", "rank": 1,
             "aliases": ["Must Have", "Must", "M", "必須", "一定要", "高"]},
            {"label": "重要", "rank": 2,
             "aliases": ["Should Have", "Should", "S", "應該", "中"]},
            {"label": "加分", "rank": 3,
             "aliases": ["Nice to Have", "Nice", "N", "可有可無", "低"]},
        ],
    },
}


def _shipped_snapshot(name: str) -> str:
    """種下個人設定的當下，那一份「隨程式散佈的預設」長什麼樣。

    存這一份是三方合併的關鍵：有了它才分得出「使用者自己改的值」與
    「他只是繼承了舊版的預設」。沒有它就只能二選一 —— 不是覆蓋掉
    使用者的修改，就是讓我們的預設永遠傳不過去。
    """
    return os.path.join(user_config_dir(), "." + name + ".shipped")


def _merge_shipped_defaults(name: str, src: str, dst: str) -> None:
    """把「我們這一版改掉的預設」帶進個人設定檔，但不動使用者改過的值。

    三方合併，判準只有一條：

        個人檔的值 == 上次種下時的預設值  ->  使用者沒動過，跟著更新
        個人檔的值 != 上次種下時的預設值  ->  那是他自己改的，原樣保留

    **為什麼一定要做這件事。** 個人設定檔在第一次執行時就被種到
    `%LOCALAPPDATA%`，而讀取是疊加式的（個人檔說了算）。於是我們每改一次
    預設值，對已經跑過一次的使用者都是**完全沒有效果**的 ——
    而且沒有任何錯誤訊息，看起來就只是程式沒聽話。2026-09-02 連續踩兩次：
    先是 `preferred_model` 改成空字串但程式還在切 Opus，
    再是 `auto_delete_conversations` 改成 true 但跑完還是不清對話。

    任何一步失敗都靜默跳過：這是啟動路徑，設定合併不了頂多是預設值沒更新，
    不該讓程式起不來。
    """
    snap = _shipped_snapshot(name)
    try:
        with open(src, "r", encoding="utf-8") as f:
            shipped = json.load(f)
        with open(dst, "r", encoding="utf-8") as f:
            personal = json.load(f)
        old = dict(_LEGACY_DEFAULTS.get(name, {}))
        if os.path.exists(snap):
            with open(snap, "r", encoding="utf-8") as f:
                old.update(json.load(f))
    except (OSError, ValueError):
        return
    if not isinstance(shipped, dict) or not isinstance(personal, dict):
        return

    changed = False
    for k, v in shipped.items():
        if k not in personal:
            personal[k] = v           # 新版新增的鍵，直接補上
            changed = True
        elif k in old and personal[k] == old[k] and v != old[k]:
            personal[k] = v           # 使用者沒動過，跟著我們的新預設走
            changed = True
    try:
        if changed:
            with open(dst, "w", encoding="utf-8") as f:
                json.dump(personal, f, ensure_ascii=False, indent=2)
        shutil.copy2(src, snap)
    except OSError:
        pass


def diagnose_paths() -> str:
    """路徑診斷。打包後最常見的客訴是「在我電腦上好好的」，
    而九成源自資源目錄或個人目錄跑掉。--report 會把這段附上。
    """
    lines = [
        "frozen            : %s" % bool(getattr(sys, "frozen", False)),
        "sys.executable    : %s" % sys.executable,
        "_MEIPASS          : %s" % getattr(sys, "_MEIPASS", "(無)"),
        "cwd               : %s" % os.getcwd(),
        "resource_dir()    : %s" % resource_dir(),
        "  標記檔存在      : %s" % _looks_like_resource_dir(resource_dir()),
        "user_dir()        : %s" % user_dir(),
        "  可寫            : %s" % os.access(user_dir(), os.W_OK),
        "workspace_dir()   : %s" % workspace_dir(),
        "runs_dir()        : %s" % runs_dir(),
        "user_config_dir() : %s" % user_config_dir(),
        "browser_profile   : %s" % browser_profile_dir(),
    ]
    for rel in ("ai/prompts", "config", "samples"):
        d = resource_path(*rel.split("/"))
        cnt = len(os.listdir(d)) if os.path.isdir(d) else -1
        lines.append("resource/%-10s: %s（%s）"
                     % (rel, d, "%d 個檔案" % cnt if cnt >= 0 else "不存在"))
    return "\n".join(lines)


# 執行紀錄的保留筆數。每一次分析會落盤七到十次呼叫的 prompt 與 response，
# 開發機上實測 289 次執行累積 39MB，而**真實逐字稿比 mock 大得多**。
# 沒有上限的話它會一直長在使用者的硬碟上（預設就放在 exe 旁邊），
# 而且裡面是會議的實質內容 —— 那既是磁碟問題也是資料保存問題。
#
# 30 次是「查得到最近一個月的問題」與「不要無限成長」之間的取捨：
# 真的要追更早的紀錄時，那份 .urdproj 本身才是權威資料，runs 只是診斷用。
RUNS_KEEP_DEFAULT = 30

# 只認「YYYYMMDD_HHMMSS」這種我們自己建立的目錄名。
# **刪除不可逆，比對條件寧可嚴格**（與 --cleanup 同一個原則）：
# 使用者可能自己在那個資料夾裡放了東西，那不該被我們清掉。
_RUN_DIR_RE = re.compile(r"^\d{8}_\d{6}$")


def settings_runs_keep() -> int:
    """目前設定的保留筆數。讀不到設定就用預設值——延遲 import 是因為
    settings 反過來依賴本模組的 `user_config_dir()`。"""
    try:
        from . import settings
        return int(settings.get("runs_keep", RUNS_KEEP_DEFAULT))
    except Exception:                                         # noqa: BLE001
        return RUNS_KEEP_DEFAULT



def prune_runs(keep: Optional[int] = None) -> int:
    """只保留最近 `keep` 次執行紀錄，回傳刪掉幾個。

    刻意在**建立新紀錄的時候**清，而不是在啟動時：那正是資料夾要長大的
    時刻，也是使用者最不會察覺延遲的時刻（後面接著就是十幾分鐘的 AI 呼叫）。

    任何一步失敗都靜默跳過。清不掉舊紀錄頂多是磁碟多佔一點，
    **絕不能讓它中斷使用者手上的分析** —— 與 `_auto_cleanup()` 同一條原則。
    """
    if keep is None:
        keep = settings_runs_keep()
    if keep <= 0:                       # 0 或負數 = 不清理（給不想被刪的人一個出口）
        return 0
    base = runs_dir()
    try:
        names = [n for n in os.listdir(base)
                 if _RUN_DIR_RE.match(n) and os.path.isdir(os.path.join(base, n))]
    except OSError:
        return 0
    names.sort()                        # 檔名是時間戳，字典序 == 時間序
    removed = 0
    for n in names[:max(0, len(names) - keep)]:
        try:
            shutil.rmtree(os.path.join(base, n))
            removed += 1
        except OSError:
            continue                    # 檔案被佔用之類的，下次再清
    return removed


def new_run_dir() -> str:
    prune_runs()
    d = os.path.join(runs_dir(), datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(d, exist_ok=True)
    return d


# Windows 檔名不能有的字元，外加控制字元。中文、空白、括號都是合法的，
# 不要為了保險把它們也剝掉 —— 那樣檔名又會變回一串看不懂的東西。
_BAD_FILENAME = set('\\/:*?"<>|')


def safe_filename(text: str, limit: int = 60) -> str:
    """把任意文字收斂成合法檔名片段。**公開函式** —— Intake Form
    （`core/intake.py`）跟 `Project.default_filename()` 共用同一套規則，
    避免兩份文件類型的檔名安全化邏輯各自維護、遲早不一致。"""
    out = "".join(" " if (ch in _BAD_FILENAME or ord(ch) < 32) else ch
                  for ch in str(text or ""))
    out = "_".join(out.split())               # 連續空白收成一個底線
    return out.strip("._")[:limit]


def readable_stem(meta) -> str:
    """`URD_20260902_Offer核准流程數位化`（不含副檔名）。

    `Project.default_filename()` 用它組 `.urdproj` 檔名，`ui/w_export.py`
    也該用同一個函式組匯出檔名（.html / .md / .docx / .pdf…）——2026-09-04
    之前匯出檔名直接用 `doc.meta.urd_id`（`URD-101454A5.html` 這種內部
    識別碼），跟 `.urdproj` 早在 2026-09-02 就修過的問題一模一樣，只是
    當時只改了存檔那一條路徑，匯出那一條漏掉了。**兩處共用同一個函式，
    以後這類命名規則只需要改一個地方。**

    日期優先用文件自己的 `meta.date`（那是這場訪談的日期，不是存/匯出的
    那一刻），格式不足 8 位數字就退回今天的日期。
    """
    date = "".join(ch for ch in str(getattr(meta, "date", "") or "") if ch.isdigit())[:8]
    if len(date) != 8:
        date = datetime.now().strftime("%Y%m%d")
    name = (safe_filename(getattr(meta, "title", "") or "")
           or safe_filename(getattr(meta, "urd_id", "") or "") or "Untitled")
    return "URD_%s_%s" % (date, name)


def folder_name(doc) -> str:
    """這份 URD 的資料夾名稱：**取自逐字稿的檔名**。

    使用者的心智模型是「這個案子的資料夾」，不是「所有專案檔擺在一起」。
    名字用逐字稿檔名而不是 URD 標題，理由是他上傳的那個檔案是他自己命名、
    自己認得的東西；標題可能還沒填，或事後被改掉。

    沒有訪談（只有參考附件）時退回第一份來源，再退回 URD 標題。
    """
    title = ""
    for src in (getattr(doc, "sources", None) or []):
        if getattr(src, "kind", "") == SRC_KIND_INTERVIEW and src.title:
            title = src.title
            break
    if not title:
        for src in (getattr(doc, "sources", None) or []):
            if src.title:
                title = src.title
                break
    if not title:
        title = getattr(getattr(doc, "meta", None), "title", "") or ""
    # 來源標題可能是「transcript (2).docx · 訪談逐字稿」這種帶說明的字串
    title = str(title).split("·")[0].strip()
    stem = os.path.splitext(title)[0]
    return safe_filename(stem) or "URD"


def project_folder(doc, create: bool = True) -> str:
    """這份 URD 專屬的資料夾。`.urdproj` 與六種匯出都落在裡面。

    **同名就沿用，不加 `_2`。** 同一份逐字稿重跑一次是同一個案子，
    檔案本身有 `unique_path()` 擋覆蓋，資料夾再分身只會讓使用者找不到
    上一次的產出。
    """
    path = os.path.join(workspace_dir(), folder_name(doc))
    if create:
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            return workspace_dir()                 # 建不起來就退回根目錄
    return path


def unique_path(path: str) -> str:
    """檔名已存在就加 `_2`、`_3`。

    **不可以直接覆蓋。** 兩場不同的訪談在同一天、標題又相近時，
    自動命名很容易撞在一起 —— 而使用者不會知道自己剛剛蓋掉了什麼。
    """
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    for i in range(2, 1000):
        cand = "%s_%d%s" % (stem, i, ext)
        if not os.path.exists(cand):
            return cand
    return path


@dataclass
class Project:
    doc: URDDocument = field(default_factory=URDDocument.blank)
    transcript: TranscriptDoc = field(default_factory=TranscriptDoc)
    # 這一次執行用到的**其他**正典文字：參考附件（D1、D2…）、
    # 回填的追問表（Q1…），以及第二份以後的逐字稿（T2…）。
    #
    # 為什麼一定要存進專案檔：鐵則 13 說「一份 URD = 一次執行 = **一組自足的
    # 證據集**」，而在這個欄位出現之前，`.urdproj` 只存得下一份逐字稿 ——
    # 存檔再開啟之後，指向 `D1-0042` 的引文就再也對不回原文了。那不是
    # 「少一個功能」，是那份檔案根本沒有兌現「自足」這兩個字。
    #
    # 主逐字稿沒有搬進來，是為了讓舊的 `.urdproj` 與所有讀 `project.transcript`
    # 的呼叫端一行都不用改。要拿「全部的來源」一律走 `docs()`。
    others: List[TranscriptDoc] = field(default_factory=list)
    # 這一次分析順便產出的 Intake Form（送 IT 前的初步需求單），沒有要求
    # 產出時是 None。**跟 URD 存在同一個檔案裡，不另外存一份 `.intakeform`**：
    # 它是同一次執行、同一份逐字稿的第二種產出，不是另一份獨立文件
    # （鐵則 13）。拆成兩個檔案的話，使用者會拿到兩份可以各自被改、各自
    # 過期的東西，而沒有任何機制保證它們講的還是同一件事。
    #
    # 手填的獨立 Intake Form 仍然走 `core/intake.py` 的 `.intakeform`，
    # 那是另一個場景（還沒訪談就要送單），兩者不共用檔案。
    intake: Optional["IntakeForm"] = None      # noqa: F821  （延遲 import，見下）
    # 這一次分析順便產出的落地方式推測（Solution Preview），沒有要求時是 None。
    # 與 `intake` 同一個道理存在同一個檔案裡，但它多一條**不可協商**的性質：
    # 它的內容沒有任何佐證，所以絕對不進 `URDDocument`（見 `core/solution.py`
    # 開頭，以及 selfcheck 的 `_contract_solution_not_in_urd`）。
    solution: Optional["SolutionPreview"] = None   # noqa: F821
    # 補齊清單裡使用者手動勾掉的項目（2026-10-15）。鍵是 `core/checklist.Item.key`
    # （前綴 `c:`；更早版本存的是「已問」的鍵，不會被誤認成已處理）。
    # 「修正 URD」的自動勾選是本地算的，不寫進這裡；「已回答／已放入 URD」
    # 只從回填的追問表本地算（不做第二份真相）。存在專案檔裡，跟這一次執行的
    # 項目一起走；下一輪重跑會產生新的項目，舊的標記自然對不上 —— 那是對的，鐵則 13。
    asked: List[str] = field(default_factory=list)
    path: Optional[str] = None
    run_dir: str = ""
    dirty: bool = False

    # -- 證據集 -----------------------------------------------------------
    def docs(self) -> Dict[str, TranscriptDoc]:
        """`source_id` -> 正典文字。這是「一組自足的證據集」實際的樣子。

        引文驗證、佐證面板的原文回查、Transcript 分頁的追溯落點都該走這裡，
        不要各自去摸 `transcript` 或 `others` —— 兩套查法遲早會不一致，
        而不一致的那一天沒有人會發現（引文只是查不到，不會拋錯）。
        """
        out: Dict[str, TranscriptDoc] = {}
        if self.transcript is not None and self.transcript.lines:
            out[self.transcript.source_id or "T1"] = self.transcript
        for d in self.others:
            if d is not None:
                out[d.source_id or "?"] = d
        return out

    # -- I/O -------------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "kind": "urd_studio_project",
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "run_dir": self.run_dir,
            "document": self.doc.to_dict(),
            # 只有參考資料、沒有訪談時 transcript 會是 None（§11.6 的降級模式）。
            # 存成空的 TranscriptDoc 而不是 null：讀回來的程式碼一律假設它存在，
            # 改成 None 會在四個分頁各炸一次。
            "transcript": (self.transcript.to_dict() if self.transcript
                           else TranscriptDoc().to_dict()),
            "others": [d.to_dict() for d in self.others if d is not None],
            # 沒有產出 Intake Form 時整個鍵不寫進去，而不是寫 null ——
            # 舊檔與「沒勾」的新檔因此長得一模一樣，讀取端只有一條路。
            **({"intake": self.intake.to_dict()} if self.intake is not None else {}),
            **({"solution": self.solution.to_dict()} if self.solution is not None else {}),
            **({"asked": list(self.asked)} if self.asked else {}),
        }

    def default_filename(self) -> str:
        """`URD_20260902_Offer核准流程數位化.urdproj`。

        舊版用的是 `URD-101454A5.urdproj` —— 那串是內部識別碼，**使用者在
        檔案總管裡完全認不出哪一份是哪一份**，而他一週會存好幾份。
        檔名是給人看的，識別碼在檔案內容裡（`meta.urd_id`）一直都在。
        """
        return readable_stem(self.doc.meta) + PROJECT_EXT

    def folder(self) -> str:
        """這份專案的資料夾。已經存過檔就用檔案所在的位置 ——
        使用者自己另存到別的地方之後，匯出不該又跑回預設位置去。"""
        if self.path:
            return os.path.dirname(os.path.abspath(self.path))
        return project_folder(self.doc)

    def save(self, path: Optional[str] = None) -> str:
        path = path or self.path or unique_path(
            os.path.join(project_folder(self.doc), self.default_filename()))
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)
        if os.path.exists(path):                      # 保留一份上一版，避免寫壞
            shutil.copy2(path, path + ".bak")
        os.replace(tmp, path)
        self.path = path
        self.dirty = False
        return path

    @staticmethod
    def load(path: str) -> "Project":
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        # **延遲 import**：`core/intake.py` 在模組層級 import 了這個檔案
        # （resource_path / workspace_dir 等），在這裡反向 import 它會造成
        # 循環。放在函式內部就沒有這個問題，而且成本只有第一次。
        intake_obj = None
        raw_intake = d.get("intake")
        if isinstance(raw_intake, dict):
            try:
                from .intake import IntakeForm
                intake_obj = IntakeForm.from_dict(raw_intake)
            except Exception:                             # noqa: BLE001
                # Intake Form 讀不回來**絕不能讓整份 URD 打不開** ——
                # 它是附加產出，而專案檔裡真正不可取代的是 URD 與證據集。
                intake_obj = None
        solution_obj = None
        raw_solution = d.get("solution")
        if isinstance(raw_solution, dict):
            try:
                from .solution import SolutionPreview
                solution_obj = SolutionPreview.from_dict(raw_solution)
            except Exception:                             # noqa: BLE001
                solution_obj = None
        p = Project(
            doc=URDDocument.from_dict(d.get("document", {})),
            transcript=TranscriptDoc.from_dict(d.get("transcript", {})),
            # 舊的 .urdproj 沒有這個鍵，讀回來就是空的 —— 行為與改動前完全
            # 相同（附件的原文本來就沒存過），不會壞掉，只是仍然查不到。
            others=[TranscriptDoc.from_dict(x) for x in d.get("others", [])],
            intake=intake_obj,
            solution=solution_obj,
            asked=[str(x) for x in (d.get("asked") or []) if str(x).strip()],
            path=path,
            run_dir=d.get("run_dir", ""),
        )
        return p
