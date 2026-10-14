"""訪談面向：把追問題目分成「業務／流程／權限／串接…」這幾類。

**為什麼要這個維度。** 追問清單原本只依 URD Section 分組，那回答的是
「這份文件哪一塊還沒填」。但使用者在會議室裡不是照 Section 問的 ——
他是照面向問：先把業務目標問完，再問流程，再問權限。同一個面向的問題
一次問完，受訪者的思路才不會被打斷。

**面向與 URD 欄位是對得起來的**（使用者自己指出這一點）：問「誰核准」
就是在填 `roles`，問「一個月幾次」就是在填 `business_kpi`。所以這裡的
對照表是 `面向 -> URD 欄位 key`，本地算出來的缺口因此**不必問 AI 就知道
自己屬於哪個面向** —— 那是純字典查詢，同一份輸入跑幾次都一樣（鐵則 6）。

AI 只負責一件事：替它自己提的追問題目挑一個面向。挑錯或挑了清單外的值，
`normalize()` 會收斂到「其他待確認」，不會壞掉。

詞彙表外置在 ``config/aspect_scheme.json``，與優先級詞彙表同一個道理：
不同單位對「面向」的切法本來就不一樣，改設定不改程式。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .project import resource_path, seeded_user_config

FILENAME = "aspect_scheme.json"
OTHER = "other"


@dataclass
class Aspect:
    key: str
    label: str
    # 輸出語言是英文時顯示的名稱。**只影響顯示，不影響 key 與分組**——
    # 分組永遠用 key（本地查表，鐵則 6），所以換語言不會改變任何判定。
    label_en: str = ""
    hint: str = ""
    # 面向的一句話說明。**只出現在畫面上**（AI Analysis 的追問表分組），
    # 匯出不印它，所以它跟著介面語系走 —— 與 label 跟著文件語言相反。
    hint_en: str = ""
    # 這一組題目該找誰問（只出現在畫面上，跟 hint 一樣跟著介面語系）。
    # 是查表，不是 AI 猜的 —— 使用者拿它排會議邀請，每次要是同一批人。
    ask: str = ""
    ask_en: str = ""
    fields: List[str] = field(default_factory=list)
    sections: List[str] = field(default_factory=list)


@dataclass
class Scheme:
    aspects: List[Aspect] = field(default_factory=list)

    def by_key(self, key: str) -> Optional[Aspect]:
        return next((a for a in self.aspects if a.key == key), None)

    def keys(self) -> List[str]:
        return [a.key for a in self.aspects]

    def label(self, key: str, lang: str = "") -> str:
        """面向名稱。**英文文件要印英文** —— 追問表是拿去給受訪者填的那一份。

        2026-09-15 實測：把 URD 翻成英文之後，追問表的欄位標題已經是英文，
        面向名稱卻還是「業務目標與效益」。它是我們自己的標籤，不是 AI 產的
        內容，所以翻譯視圖碰不到它 —— 跟 Priority、跟 Emma 的 EN-06／EN-07
        完全同一類。
        """
        a = self.by_key(key)
        if a is None:
            return key
        if str(lang or "").lower().startswith("en"):
            return a.label_en or a.label
        return a.label

    def hint(self, key: str, lang: str = "") -> str:
        """面向的一句話說明。回退到中文而不是留白 —— 少一句說明比看到
        另一個語言的說明更糟（`label()` 同一個原則）。"""
        a = self.by_key(key)
        if a is None:
            return ""
        if str(lang or "").lower().startswith("en"):
            return a.hint_en or a.hint
        return a.hint

    def ask(self, key: str, lang: str = "") -> str:
        """建議詢問對象。回退規則與 `hint()` 相同。"""
        a = self.by_key(key)
        if a is None:
            return ""
        if str(lang or "").lower().startswith("en"):
            return a.ask_en or a.ask
        return a.ask

    def prompt_list(self) -> str:
        """給提示詞用的一行式清單。AI 只能從這裡面挑。"""
        return "、".join("%s（%s）" % (a.key, a.label) for a in self.aspects)


_CACHE: Optional[Scheme] = None


def _load() -> Scheme:
    path = ""
    try:
        path = seeded_user_config(FILENAME)
    except Exception:                                     # noqa: BLE001
        path = ""
    if not path or not os.path.exists(path):
        path = resource_path("config", FILENAME)
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        items = [Aspect(key=str(d.get("key", "")), label=str(d.get("label", "")),
                        label_en=str(d.get("label_en", "")),
                        hint=str(d.get("hint", "")),
                        hint_en=str(d.get("hint_en", "")),
                        ask=str(d.get("ask", "")),
                        ask_en=str(d.get("ask_en", "")),
                        fields=[str(x) for x in d.get("fields", [])],
                        sections=[str(x) for x in d.get("sections", [])])
                 for d in raw.get("aspects", []) if d.get("key")]
    except (OSError, ValueError):
        items = []
    if not items:
        # 設定檔壞掉不該讓大綱整個消失 —— 退成單一面向，內容一項不少。
        items = [Aspect(key=OTHER, label="待確認")]
    if not any(a.key == OTHER for a in items):
        items.append(Aspect(key=OTHER, label="其他待確認"))
    return Scheme(aspects=items)


def scheme() -> Scheme:
    global _CACHE
    if _CACHE is None:
        _CACHE = _load()
    return _CACHE


def reload() -> Scheme:
    global _CACHE
    _CACHE = None
    return scheme()


def of_field(field_key: str, section_key: str = "") -> str:
    """這個 URD 欄位屬於哪個面向。**純查表，不問 AI。**

    欄位對不到就退到 Section，再對不到就是「其他」。
    """
    sc = scheme()
    fk, sk = str(field_key or ""), str(section_key or "")
    for a in sc.aspects:
        if fk and fk in a.fields:
            return a.key
    # AI 回的 `section` 是**顯示標題**（"Non-Functional Requirements"），
    # 而設定檔裡寫的是 key（"nfr"）。不換算的話那一整組會落到「其他」，
    # 而且完全看不出原因 —— 分組的東西只是位置不對，不會拋錯。
    sk = _section_key(sk)
    for a in sc.aspects:
        if sk and sk in a.sections:
            return a.key
    return OTHER


def _section_key(value: str) -> str:
    """把 Section 的顯示標題換算回 key；本來就是 key 就原樣回傳。"""
    v = str(value or "").strip()
    if not v:
        return ""
    try:
        from .schema import SECTIONS
    except Exception:                                     # noqa: BLE001
        return v
    for spec in SECTIONS:
        if v == spec.key or v == spec.title:
            return spec.key
    low = v.lower()
    for spec in SECTIONS:
        if low == spec.title.lower():
            return spec.key
    return v


def normalize(value: str) -> str:
    """把 AI 回的面向收斂成合法 key。

    容忍三種寫法：key 本身、顯示標籤、以及標籤的子字串
    （實測 AI 會回「角色權限」而詞彙表裡寫的是「角色與權限」）。
    認不出來一律回 `other` —— 硬塞一個看起來合理的分類，
    比明講「這題我歸不了類」更糟。
    """
    sc = scheme()
    v = str(value or "").strip()
    if not v:
        return OTHER
    low = v.lower()
    for a in sc.aspects:
        if low == a.key.lower() or v == a.label:
            return a.key
    # 比對前先拿掉連接詞與標點。實測 AI 會回「角色權限」而詞彙表寫的是
    # 「角色與權限」—— 少一個「與」就配不上，然後整題被歸到「其他」。
    def norm(x):
        return "".join(ch for ch in str(x) if ch not in "與及和的、，,/-_ 　")
    nv = norm(v)
    for a in sc.aspects:
        na = norm(a.label)
        if na and nv and (na in nv or nv in na):
            return a.key
    return OTHER


def group(items, key=lambda x: x) -> "Dict[str, list]":
    """依面向分組，並且**照詞彙表的順序**回傳。

    順序固定很重要：使用者會照這個順序把會議開完，
    每次跑出來的順序不一樣的話，他就沒辦法把它當成議程用。
    """
    out: Dict[str, list] = {a.key: [] for a in scheme().aspects}
    for it in items:
        out.setdefault(normalize(key(it)), []).append(it)
    return {k: v for k, v in out.items() if v}
