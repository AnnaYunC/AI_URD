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


def resource_dir() -> str:
    """**唯讀**資源目錄：提示詞、預設設定、範例逐字稿。

    這些檔案隨程式一起散佈，所有使用者共用同一份，程式不會寫入它們。
    PyInstaller onefile 會把資料解壓到 ``sys._MEIPASS``；onedir 則在 exe 旁邊。
    """
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


def new_run_dir() -> str:
    d = os.path.join(runs_dir(), datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(d, exist_ok=True)
    return d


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
            "transcript": self.transcript.to_dict(),
        }

    def save(self, path: Optional[str] = None) -> str:
        path = path or self.path or os.path.join(
            workspace_dir(), "%s%s" % (self.doc.meta.urd_id, PROJECT_EXT))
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
