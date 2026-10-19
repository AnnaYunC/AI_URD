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
    # URD 分頁的佐證面板是否收合。**預設 False（面板打開）**：
    # 可追溯性是這個工具的核心價值，把佐證藏起來只能是使用者自己按下去的
    # 結果，不能是預設值。存成偏好是因為 1280 筆電上那 330px 很值錢，
    # 而使用者不該每次重開都要再按一次。
    "evidence_collapsed": False,
    # 章節清單（左欄）是否收合。與佐證面板同一個道理，但成本不同：
    # 1280x800 上左欄 250px 是**真的**吃掉閱讀寬度（那個尺寸下閱讀欄
    # 還沒碰到行寬上限），1920 上則完全免費。所以做成可收合而不是拿掉。
    "outline_collapsed": False,
    # `.urdproj` 的存放位置。**留空 = 放在 exe 旁邊的 workspace/**。
    #
    # 2026-09-15 使用者定案：「所有產出都放在 user 開的 .exe 檔旁邊，
    # 除了 URD 或理論上是 user 要看的，才讓他可選放在哪。」
    # 專案檔是他要拿去開、去寄的東西，所以只有這一個開放選位置；
    # `runs/` 是診斷產物，跟著 `project.outputs_root()` 就好，
    # 多一個選項只是多一個可以設錯的地方。
    #
    # **憑證與個人設定不受這個設定影響**：`.browser_profile` 內含 SSO
    # 登入狀態，永遠留在 user_dir()，放到程式旁邊等於多人共用同一份憑證。
    "workspace_dir": "",
    # 保留幾次執行紀錄。每次分析會落盤七到十次呼叫的 prompt/response，
    # 沒有上限的話會一直長在使用者硬碟上（見 project.RUNS_KEEP_DEFAULT）。
    # 設成 0 代表不清理 —— 要保留完整歷程的人有一個明確的出口。
    "runs_keep": 30,
    # 專有名詞確認對話框最多等幾分鐘（§10 第 6 項，2026-10-19 使用者定 10 分鐘）。
    # pipeline 停在這一關時 worker 會一直等，人離座太久 t-Genie 的 SSO 會過期，
    # 回來按下確認之後下一次呼叫才失敗 —— 已經跑掉的時間全部白費。
    # 逾時一律**不套用任何校正**：沒有人確認過的規則不可以改到逐字稿，
    # 而確認過的詞會永久寫進詞表。設成 0 代表不逾時。
    "terms_timeout_min": 10,
    # 分析時要不要順便產出 Intake Form（送 IT 前的初步需求單）。
    #
    # **這個偏好是整個 Intake 功能的 UX 樞紐。** 使用者分成兩群：War Room
    # Team 每次都要這份單子，其他人一輩子不需要。做成「每次問」會讓多數人
    # 每次被打擾，做成「藏起來」則讓需要的人找不到 —— 所以做成**一次性、
    # 可逆的個人化**：勾過一次就一直是勾的，不勾的人看到的是選項清單裡
    # 一個沒勾的項目（Export 頁三個選項預設都不勾，同一個模式）。
    #
    # 預設 False：URD 才是這個工具的主產出（工具就叫 URD Studio），
    # 附加產出要花掉一次 AI 呼叫，不該讓沒要求的人默默付這個成本。
    "want_intake": False,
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
