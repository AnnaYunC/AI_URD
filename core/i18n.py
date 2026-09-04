"""介面語系（i18n）。

刻意用字典式而非 Qt Linguist（.ts / .qm）：
- Qt Linguist 需要 lupdate / lrelease 建置步驟，還要把 .qm 打包進 exe。
- 我們的字串全在程式碼裡，不在 .ui 檔裡，Linguist 的優勢用不上。
- **JSON 讓海外同仁自己就能修翻譯** —— 他們最清楚當地 HR 的慣用語，
  不該為了改一個詞而走一輪開發流程。

翻譯檔以「繁體中文原文」當 key：
- 改動最小，程式碼寫 tr("上傳") 就好，不必發明一堆符號常數讓程式難讀。
- 缺翻譯時自動回退繁中，不會出現空白或亂碼。
- 代價是改了中文原文會靜默失去翻譯 —— 所以配一支 tools/i18n_scan.py
  掃出「程式有但翻譯檔沒有」與「翻譯檔有但程式已刪」的 key。
  這與 selfcheck.py 是同一個哲學：能用程式驗證的就不要靠人記得。

含 % 格式的字串一律整句翻譯，不要拆成片段拼接 ——
語序在不同語言差異很大，拼接出來的句子必然不通順。
"""

from __future__ import annotations

import json
import os
from typing import Dict

from .lang import LANGUAGES, DEFAULT
from .project import resource_path, user_config_dir

# 繁中是原文，不需要翻譯檔
SOURCE = DEFAULT

_current = SOURCE
_table: Dict[str, str] = {}
_missing: set = set()          # 執行期遇到但查無翻譯的 key，供 i18n_scan 比對


def _has_real_translations(path: str) -> bool:
    """檔案不只是存在，而且至少有一條非空翻譯。

    純骨架檔（key 都在、value 全是 ""）以前會讓 `available()` 誤判成
    「這個語言可以選」——選了卻整頁中文，比根本不提供這個選項更糟
    （§11.1：變弱但畫面照舊，是詐欺）。2026-09-04 實測 `config/i18n/
    {ja,de}.json` 正是這種狀態：檔案存在、244 個 key 全是空字串。
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    return any(isinstance(v, str) and v.strip()
               for k, v in data.items() if not k.startswith("_"))


def available() -> list:
    """回傳可選的介面語言。翻譯檔不存在、或存在但一條翻譯都沒有的語言
    不會出現在選單裡——後者是空骨架檔（例如剛建立、還沒有人開始填的
    ja/de），列出來會誤導使用者以為選了會變那個語言。"""
    out = [l for l in LANGUAGES if l.code == SOURCE]
    for l in LANGUAGES:
        if l.code == SOURCE:
            continue
        if _has_real_translations(_file_for(l.code)) or _has_real_translations(_user_file_for(l.code)):
            out.append(l)
    return out


def _file_for(code: str) -> str:
    return resource_path("config", "i18n", "%s.json" % code)


def _user_file_for(code: str) -> str:
    """個人覆寫。使用者可以自行修正某幾句翻譯而不必改動程式包內的檔案。"""
    return os.path.join(user_config_dir(), "i18n", "%s.json" % code)


def set_language(code: str) -> str:
    """載入指定語言的翻譯表。**必須在建立任何 widget 之前呼叫。**

    widget 是在建構時取字串的，事後切換不會回溯生效，
    所以換語言的作法是重建整個視窗（見 ui/app.py 的 rebuild_window）。
    """
    global _current, _table
    code = str(code or SOURCE)
    _table = {}
    if code != SOURCE:
        for path in (_file_for(code), _user_file_for(code)):   # 個人檔後載入，優先
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    _table.update({k: v for k, v in data.items()
                                   if isinstance(v, str) and v.strip()})
            except (OSError, ValueError):
                continue
    _current = code if (code == SOURCE or _table) else SOURCE
    return _current


def current() -> str:
    return _current


def tr(text: str) -> str:
    """翻譯一段介面文字。查不到就原樣回傳繁中，絕不回傳空字串。"""
    if _current == SOURCE or not text:
        return text
    hit = _table.get(text)
    if hit:
        return hit
    _missing.add(text)
    return text


def missing() -> list:
    return sorted(_missing)
