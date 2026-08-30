"""個人偏好設定（UI 縮放等）。

刻意與 config/glossary.json、config/tgenie_profile.json 分開：
那兩者是「工作資料」，可能需要在團隊間共用或由維護者更新；
這裡放的是純粹的個人喜好，不該被任何人覆寫。

存在 user_dir()/config/settings.json，讀寫失敗一律回退到預設值，
絕不因為設定檔壞掉就讓程式起不來。
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict

from .project import user_config_dir

FILENAME = "settings.json"

DEFAULTS: Dict[str, Any] = {
    "ui_scale": 1.0,          # 1.0 / 1.15 / 1.3 / 1.5
    "ui_lang": "zh-TW",       # 介面語言，見 core/lang.py 的 LANGUAGES
    # Processing 頁預設顯示「進度」而非技術 log。使用者是 HR，看到
    # 「p1_extract 回應格式不合約」只會以為程式壞了。開發除錯時切過去一次，
    # 之後就記住 —— 所以要存成個人偏好，不是每次重開都回到預設。
    "show_tech_log": False,
}


def path() -> str:
    return os.path.join(user_config_dir(), FILENAME)


def load() -> Dict[str, Any]:
    data = dict(DEFAULTS)
    try:
        with open(path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in DEFAULTS:
                if k in raw:
                    data[k] = raw[k]
    except (OSError, ValueError):
        pass
    return data


def save(data: Dict[str, Any]) -> bool:
    """回傳是否成功。失敗不拋例外 —— 設定存不起來不該中斷使用者手上的工作。"""
    merged = dict(DEFAULTS)
    merged.update({k: v for k, v in (data or {}).items() if k in DEFAULTS})
    try:
        with open(path(), "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def get(key: str, default: Any = None) -> Any:
    return load().get(key, DEFAULTS.get(key, default))


def set_value(key: str, value: Any) -> bool:
    data = load()
    data[key] = value
    return save(data)
