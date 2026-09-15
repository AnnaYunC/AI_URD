"""優先級詞彙表（本地決定性，不經 AI）。

問題：實務上使用者會標「必要」而不是 MoSCoW 的制式選項，但排序、篩選、
統計與下游 AI 產 PRD 都需要固定的機器值。單純改成自由文字會壞掉三件事 ——
Requirement List 沒辦法照優先序排、AI Analysis 的統計失準、
下游 AI 看到「必要」「一定要」「Must」混在一起無法歸類。

解法：**詞彙由組織定義，順序由程式維護。**
- ``Requirement.priority``      使用者看到與匯出的文字，自由
- ``Requirement.priority_rank`` 本地從詞彙表推導的整數，機器用

rank 永遠由本地算，**不問 AI** —— 與 completeness、引文驗證同一個原則：
能用程式決定的事就不要交給會變動的模型。

詞彙表在 ``config/priority_scheme.json``，改那個檔就能換成貴部門的用語，
不必動程式。個人覆寫放在 ``user_dir()/config/priority_scheme.json``。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .project import resource_path, user_config_dir

FILENAME = "priority_scheme.json"

# 預設用中文：實務上使用者會標「必要」而不是 Should Have。
# 英文的 MoSCoW 說法收在 aliases 裡，AI 回傳制式選項時會被正規化回來。
DEFAULT_SCHEME: dict = {
    "allow_custom": True,
    "custom_rank": 9,
    "labels": [
        {"label": "必要", "label_en": "Must Have", "rank": 1,
         "aliases": ["Must Have", "Must", "M", "必須", "一定要", "高"]},
        {"label": "重要", "label_en": "Should Have", "rank": 2,
         "aliases": ["Should Have", "Should", "S", "應該", "中"]},
        {"label": "加分", "label_en": "Nice to Have", "rank": 3,
         "aliases": ["Nice to Have", "Nice", "N", "可有可無", "低"]},
    ],
}

# 自訂值排在所有標準值之後。不用 999 是為了留空間給未來擴充的標準級距。
FALLBACK_RANK = 9

# 包含比對時，命中字串前面若緊接著這些字，代表語意相反，不可採用。
# 例：「不必要」不應該被判成「必要」。
NEGATION_PREFIX = "不沒無未非勿莫免"


@dataclass
class PriorityScheme:
    labels: List[dict] = field(default_factory=list)
    allow_custom: bool = True
    custom_rank: int = FALLBACK_RANK

    # -- 載入 ------------------------------------------------------------
    @staticmethod
    def _read(path: str) -> Optional[dict]:
        if not path or not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def load() -> "PriorityScheme":
        """三層疊加：內建預設 → 隨程式散佈的預設 → 個人覆寫。

        **不是「有個人檔就整份取代」。** 程式第一次執行就會把預設設定種一份到
        個人目錄（``core.project.seeded_user_config``），若採整份取代，
        往後在程式包裡新增的鍵就永遠到不了任何一位既有使用者手上，
        而且不會有任何錯誤訊息 —— 與 t-Genie 設定檔踩過的是同一個坑。

        讀取失敗一律回退到上一層，絕不因為設定檔壞掉就讓程式起不來。
        """
        data = dict(DEFAULT_SCHEME)
        for path in (resource_path("config", FILENAME),
                     os.path.join(user_config_dir(), FILENAME)):
            layer = PriorityScheme._read(path)
            if layer:
                data.update(layer)
        labels = [l for l in data.get("labels", []) if isinstance(l, dict)
                  and str(l.get("label", "")).strip()]
        if not labels:
            labels = list(DEFAULT_SCHEME["labels"])
        return PriorityScheme(
            labels=labels,
            allow_custom=bool(data.get("allow_custom", True)),
            custom_rank=int(data.get("custom_rank", FALLBACK_RANK)),
        )

    # -- 查詢 ------------------------------------------------------------
    def choices(self) -> List[str]:
        """給 UI 下拉選單用，依 rank 排序。"""
        return [l["label"] for l in sorted(self.labels, key=lambda x: x.get("rank", 99))]

    def display(self, value, lang: str = "") -> str:
        """顯示與匯出用的文字，跟著**文件語言**走。

        2026-09-15 公司實測，四次執行全中：模型回 `Must Have`，
        `normalize()` 把它收斂成正式 label「必要」，於是一份要寄給 ESMC 的
        英文 URD，每一條需求的 Priority 都印著兩個中文字。這跟 Emma 回報的
        EN-06／EN-07 是同一類 —— 不是模型翻譯失敗，是我們自己把中文印進去的。

        **儲存的值不動**（仍然是正規化後的 label），只有顯示跟著語言變：
        兩者一綁在一起，舊的 `.urdproj` 就讀不回來了，而 `priority` 是使用者
        可以自由填寫的欄位（§3.4）。

        認不出來的自訂值**原樣保留**。使用者打「法規要求」就該看到
        「法規要求」，翻譯它等於竄改他寫的東西。
        """
        raw = str(value or "").strip()
        if not raw:
            return raw
        label, rank = self.normalize(raw)
        if rank >= self.custom_rank:        # 自訂值：不翻譯
            return raw
        if not str(lang or "").lower().startswith("en"):
            return label
        for l in self.labels:
            if str(l.get("label", "")).strip() == label:
                return str(l.get("label_en") or label).strip() or label
        return label

    def _index(self) -> Dict[str, Tuple[str, int]]:
        """所有可辨識的說法 -> (正式 label, rank)。全部轉小寫比對。"""
        idx: Dict[str, Tuple[str, int]] = {}
        for l in self.labels:
            label = str(l.get("label", "")).strip()
            rank = int(l.get("rank", 99))
            if not label:
                continue
            idx[label.lower()] = (label, rank)
            for a in l.get("aliases", []):
                a = str(a).strip().lower()
                if a and a not in idx:
                    idx[a] = (label, rank)
        return idx

    def normalize(self, value) -> Tuple[str, int]:
        """把任意輸入收斂成 (label, rank)。

        比對順序刻意是「完全相符 -> 包含」：
        AI 有時會回「Must Have（必要）」這種混合寫法，完全相符會落空，
        但包含比對能救回來。反過來先做包含比對則容易誤判
        （「不必要」會命中「必要」）。

        allow_custom 為真時，認不出來的值原樣保留並給 custom_rank ——
        使用者在 UI 打「法規要求」也應該被接受，只是排在標準值之後。
        """
        raw = str(value or "").strip()
        if not raw:
            return self._default()

        idx = self._index()
        hit = idx.get(raw.lower())
        if hit:
            return hit

        low = raw.lower()
        # 長 key 優先：避免「必要」先命中而蓋掉更精確的「非必要」之類的詞彙
        for key in sorted(idx, key=len, reverse=True):
            if len(key) < 2:
                continue
            pos = low.find(key)
            if pos < 0:
                continue
            # 命中字串前面若緊接著否定詞就跳過 —— 「不必要」不是「必要」。
            # 這是自己的註解裡警告過卻仍會犯的錯，所以用程式擋住。
            if pos > 0 and low[pos - 1] in NEGATION_PREFIX:
                continue
            return idx[key]

        if self.allow_custom:
            return raw, self.custom_rank
        return self._default()

    def _default(self) -> Tuple[str, int]:
        """留空或無法辨識時的落點：取中間那一級，不預設成最高。

        預設成「必要」會讓所有沒填的需求看起來都很急，
        使用者反而失去用優先級篩選的意義。
        """
        ordered = sorted(self.labels, key=lambda x: x.get("rank", 99))
        mid = ordered[len(ordered) // 2] if ordered else {"label": "重要", "rank": 2}
        return str(mid.get("label", "重要")), int(mid.get("rank", 2))

    def is_custom(self, value) -> bool:
        """判斷是否為詞彙表之外的自訂值，UI 用來標示「自訂」。

        判斷的是**正規化之後的結果**，不是原始輸入：
        「Must Have（必要）」能對回「必要」，就不該被標成自訂。
        """
        label, _ = self.normalize(value)
        return label.lower() not in self._index()

    def prompt_hint(self) -> str:
        """注入提示詞的說明文字，讓 AI 直接產出正確的詞彙。

        動態組出來而不是寫死在提示詞裡：組織換了用語之後，
        提示詞會自動跟著變，不必記得去改 .md 檔。
        """
        parts = []
        for l in sorted(self.labels, key=lambda x: x.get("rank", 99)):
            aliases = [a for a in l.get("aliases", []) if str(a).strip()][:2]
            if aliases:
                parts.append("`%s`（相當於 %s）" % (l["label"], " / ".join(aliases)))
            else:
                parts.append("`%s`" % l["label"])
        return " / ".join(parts)


# --------------------------------------------------------------------------
# 模組層級的便利函式
#
# 刻意每次都重新 load()：詞彙表是使用者可以隨時編輯的設定檔，
# 快取起來會讓「改了 JSON 卻沒生效」變成難查的問題。
# 檔案很小，讀取成本可忽略。
# --------------------------------------------------------------------------
def scheme() -> PriorityScheme:
    return PriorityScheme.load()


def normalize(value) -> Tuple[str, int]:
    return scheme().normalize(value)


def choices() -> List[str]:
    return scheme().choices()


def rank_of(value) -> int:
    return normalize(value)[1]


def display(value, lang: str = "") -> str:
    """顯示／匯出用的優先級文字，跟著文件語言走。見 PriorityScheme.display。"""
    return scheme().display(value, lang)
