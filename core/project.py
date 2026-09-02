"""專案檔（.urdproj）讀寫。

鐵則：所有執行期檔案一律放在「程式旁邊」，不是 cwd（沿用前代工具的教訓，
打包成 exe 後 cwd 會是使用者當下的任意目錄）。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .schema import URDDocument
from .transcript import TranscriptDoc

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


def workspace_dir() -> str:
    return _sub(user_dir(), "workspace")


def runs_dir() -> str:
    return _sub(user_dir(), "runs")


def user_config_dir() -> str:
    return _sub(user_dir(), "config")


def browser_profile_dir() -> str:
    return _sub(user_dir(), ".browser_profile")


def resource_path(*parts: str) -> str:
    return os.path.join(resource_dir(), *parts)


def seeded_user_config(name: str) -> str:
    """回傳個人設定檔路徑，第一次執行時從隨程式散佈的預設複製一份。

    為什麼要種子檔：selector 與詞彙表是使用者**應該**要能改的東西，
    但打包後的資源目錄唯讀（onefile 甚至是暫存解壓目錄，重開就沒了）。
    先複製到 ``user_dir()/config/`` 才有一個穩定、可編輯的位置。

    **只在檔案不存在時複製。** 已經存在就原樣保留 —— 那是使用者的修改，
    覆蓋掉會讓人白做工。設定的讀取端請用疊加式載入（見 TGenieConfig.load），
    這樣程式改版新增的鍵才不會被舊的個人檔擋掉。
    """
    dst = os.path.join(user_config_dir(), name)
    if not os.path.exists(dst):
        src = resource_path("config", name)
        if os.path.exists(src):
            try:
                shutil.copy2(src, dst)
            except OSError:
                return src            # 複製不了就直接用唯讀的那份，不要中斷
    return dst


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


def new_run_dir() -> str:
    d = os.path.join(runs_dir(), datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(d, exist_ok=True)
    return d


# Windows 檔名不能有的字元，外加控制字元。中文、空白、括號都是合法的，
# 不要為了保險把它們也剝掉 —— 那樣檔名又會變回一串看不懂的東西。
_BAD_FILENAME = set('\\/:*?"<>|')


def _safe_filename(text: str, limit: int = 60) -> str:
    out = "".join(" " if (ch in _BAD_FILENAME or ord(ch) < 32) else ch
                  for ch in str(text or ""))
    out = "_".join(out.split())               # 連續空白收成一個底線
    return out.strip("._")[:limit]


def _unique_path(path: str) -> str:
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
    path: Optional[str] = None
    run_dir: str = ""
    dirty: bool = False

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
        }

    def default_filename(self) -> str:
        """`URD_20260902_Offer核准流程數位化.urdproj`。

        舊版用的是 `URD-101454A5.urdproj` —— 那串是內部識別碼，**使用者在
        檔案總管裡完全認不出哪一份是哪一份**，而他一週會存好幾份。
        檔名是給人看的，識別碼在檔案內容裡（`meta.urd_id`）一直都在。

        日期優先用文件自己的 `meta.date`（那是這場訪談的日期，不是存檔日期）。
        """
        m = self.doc.meta
        date = "".join(ch for ch in str(m.date or "") if ch.isdigit())[:8]
        if len(date) != 8:
            date = datetime.now().strftime("%Y%m%d")
        name = _safe_filename(m.title) or _safe_filename(m.urd_id) or "Untitled"
        return "URD_%s_%s%s" % (date, name, PROJECT_EXT)

    def save(self, path: Optional[str] = None) -> str:
        path = path or self.path or _unique_path(
            os.path.join(workspace_dir(), self.default_filename()))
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
        p = Project(
            doc=URDDocument.from_dict(d.get("document", {})),
            transcript=TranscriptDoc.from_dict(d.get("transcript", {})),
            path=path,
            run_dir=d.get("run_dir", ""),
        )
        return p
