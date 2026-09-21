"""Solution Preview —— 送件前先看一眼「這件事大概會以什麼方式被實現」。

使用者的原話：URD 產完之後會進開發團隊（不一定做成 PRD），他希望在真的走
公司送件流程**之前**，就先知道這個需求會進入哪一種 solution、大概怎麼做、
業界怎麼做、有沒有用 AI 工具的空間，而且要**考量公司內部環境的限制**。

## 這個產出不可追溯，所以它有一條自己的鐵則

URD 的每一個欄位都能點回某個人在某一刻說的某一句話（§11.1），那是這個工具
唯一在賣的東西。**Solution Preview 完全沒有那個性質** —— 它是 AI 對「這件事
該怎麼做」的判斷，訪談裡沒有人講過。所以：

> **它絕對不可以進 `URDDocument`。** 存在 `Project.solution`，跟 URD 是
> 同一次執行的兩種產出（鐵則 13），比照 `Project.intake`。

混進 URD 欄位的後果不是「多了一段文字」，是一段 AI 推測會掛著 `Extracted`
的綠標出現在一份宣稱可追溯的文件裡 —— 鐵則 5 當場被打穿，而且沒有人看得
出來。`tools/selfcheck.py` 的 `_contract_solution_not_in_urd` 守著這件事。

同一個理由，自由文字裡**不可以出現行號**。AI 寫一句「如 L0042 所述」看起來
無害，但這一區沒有任何可以點回去的東西，那個行號只會讓人以為它是佐證。
提示詞禁止，`engine._build_solution()` 再用 `strip_refs()` 本地清一次 ——
提示詞不是保證（§4.3），而這是純字串運算，沒有理由交給 AI 自律（鐵則 6）。

## 分類是判斷題，後果不是

`route` 是四選一（詞彙表在 `config/solution_scheme.json`），AI 只挑一個 key
並說明理由。**「該找誰、下一步做什麼」不問 AI** —— 那是每一條路徑固定的
`owner` / `nature` / `next_step`，本地查表得到。同一份輸入跑兩次，分類可能
會飄，但「判成 hrds_tool 就是找 HRDS」永遠不會飄。

## 公司環境限制的事實來源是一份外置清單

`config/env_constraints.json`，使用者自己維護。AI **只能從那份清單裡引用**，
認不得的一律丟掉並 log：它對公司內部環境沒有第一手知識，自己編一條出來
（「公司規定必須用 SAP」）會被使用者當成事實帶去開會。
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from .project import resource_path, seeded_user_config, user_config_dir

SCHEME_FILE = "solution_scheme.json"
CONSTRAINTS_FILE = "env_constraints.json"

# AI 沒有挑出合法路徑時的落點。**不硬塞一個看起來合理的分類** ——
# 「我歸不了類」是有用的訊息，猜一個不是（與 `core/aspect.OTHER` 同一個原則）。
OTHER = "other"

# 每一組自由文字最多留幾點。這一區是「討論起點」，不是建議書：
# 十二點建議跟沒有建議一樣沒有人會讀。
MAX_APPROACH = 4
MAX_PRACTICES = 3
MAX_AI_IDEAS = 3
MAX_SECONDARY = 2

# 行號長什麼樣：`L0142`（舊格式）、`T1-0012` / `D1-0042` / `Q1-0003`（帶來源前綴）。
_REF_RE = re.compile(r"\b[A-Z]{1,2}\d*-\d{4}\b|\bL\d{4}\b")


def strip_refs(text: str) -> str:
    """把行號從自由文字裡拿掉，順手收乾淨留下的標點與空白。

    **不是為了好看，是為了不說謊。** 這一區沒有任何可以點回去的東西，
    印一個行號等於宣稱「內容就在那一行」，而使用者點不到、也驗不了
    （§4.2a 對「查無此句」的同一條判斷：位置決定語意，措辭救不回來）。
    """
    raw = str(text or "")
    s = _REF_RE.sub("", raw)
    if s == raw:                                   # 沒動到就別碰空白（下面那幾條
        return raw                                 # 規則會改寫原本就正常的句子）
    s = re.sub(r"[（(\[【]\s*[）)\]】]", "", s)      # 只剩空括號的殘骸
    # 中文句子裡被挖走一段之後會留下一個突兀的空格（「如 所述」）。
    # 只在真的清掉東西時才收，否則會動到原本刻意留白的地方。
    s = re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])", "", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"(^|[，。、；：,;:])\s*[，。、；：,;:]", r"\1", s)
    return s.strip(" 　,;:、，；：-–—")


def has_ref(text: str) -> bool:
    return bool(_REF_RE.search(str(text or "")))


# --------------------------------------------------------------------------
# 詞彙表
# --------------------------------------------------------------------------
@dataclass
class Route:
    key: str
    label: str
    label_en: str = ""
    owner: str = ""
    owner_en: str = ""
    nature: str = ""
    nature_en: str = ""
    hint: str = ""
    hint_en: str = ""
    next_step: str = ""
    next_step_en: str = ""
    # 只給提示詞看的長說明（使用者自己的描述）。畫面上不印它 —— 畫面要的是
    # 一句話（`hint`），四段各三行的說明會把真正的內容推到捲軸外面。
    prompt_hint: str = ""


def _pick_lang(zh: str, en: str, lang: str) -> str:
    if str(lang or "").lower().startswith("en"):
        return en or zh
    return zh


@dataclass
class Scheme:
    routes: List[Route] = field(default_factory=list)

    def by_key(self, key: str) -> Optional[Route]:
        return next((r for r in self.routes if r.key == key), None)

    def keys(self) -> List[str]:
        return [r.key for r in self.routes]

    def label(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        if r is None:
            return "歸不了類" if not str(lang or "").lower().startswith("en") else "Unclassified"
        return _pick_lang(r.label, r.label_en, lang)

    def owner(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.owner, r.owner_en, lang) if r else ""

    def nature(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.nature, r.nature_en, lang) if r else ""

    def hint(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.hint, r.hint_en, lang) if r else ""

    def next_step(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.next_step, r.next_step_en, lang) if r else ""

    def prompt_block(self) -> str:
        """給提示詞用的四段說明。AI 只能從這裡面挑一個 key。"""
        out = []
        for r in self.routes:
            out.append("- `%s`（%s，%s，由 %s 負責）：%s"
                       % (r.key, r.label, r.nature, r.owner, r.prompt_hint or r.hint))
        return "\n".join(out)


_SCHEME: Optional[Scheme] = None


def _read_json(name: str) -> dict:
    """個人覆寫優先，其次是隨程式散佈的預設（與 `core/aspect.py` 同一套）。"""
    path = ""
    try:
        path = seeded_user_config(name)
    except Exception:                                     # noqa: BLE001
        path = ""
    if not path or not os.path.exists(path):
        path = resource_path("config", name)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _load_scheme() -> Scheme:
    raw = _read_json(SCHEME_FILE)
    routes = []
    for d in raw.get("routes", []):
        if not d.get("key"):
            continue
        routes.append(Route(
            key=str(d.get("key", "")), label=str(d.get("label", "")),
            label_en=str(d.get("label_en", "")),
            owner=str(d.get("owner", "")), owner_en=str(d.get("owner_en", "")),
            nature=str(d.get("nature", "")), nature_en=str(d.get("nature_en", "")),
            hint=str(d.get("hint", "")), hint_en=str(d.get("hint_en", "")),
            next_step=str(d.get("next_step", "")),
            next_step_en=str(d.get("next_step_en", "")),
            prompt_hint=str(d.get("prompt_hint", ""))))
    if not routes:
        # 設定檔壞掉不該讓整個功能消失：留一條路徑，內容照樣顯示得出來。
        routes = [Route(key="hrds_advisory", label="HRDS 顧問討論",
                        owner="HRDS", nature="非系統解")]
    return Scheme(routes=routes)


def scheme() -> Scheme:
    global _SCHEME
    if _SCHEME is None:
        _SCHEME = _load_scheme()
    return _SCHEME


def reload() -> Scheme:
    global _SCHEME
    _SCHEME = None
    return scheme()


def normalize(value: str) -> str:
    """把 AI 回的路徑收斂成合法 key。容忍 key、中英顯示標籤與去標點的近似。

    認不出來一律回 `OTHER` —— 四選一裡猜一個，有 25% 的機率把「自己就做得到」
    講成「找 IT 開單」，而使用者會照著去做。
    """
    sc = scheme()
    v = str(value or "").strip()
    if not v:
        return OTHER
    low = v.lower()
    for r in sc.routes:
        if low in (r.key.lower(), r.label.lower(), (r.label_en or "").lower()):
            return r.key
    def norm(x):
        return "".join(ch for ch in str(x).lower()
                       if ch not in "與及和的、，,/-_ 　()（）")
    nv = norm(v)
    for r in sc.routes:
        for cand in (r.key, r.label, r.label_en):
            nc = norm(cand)
            if nc and nv and (nc in nv or nv in nc):
                return r.key
    return OTHER


# --------------------------------------------------------------------------
# 公司環境限制
# --------------------------------------------------------------------------
def env_constraints() -> List[str]:
    raw = _read_json(CONSTRAINTS_FILE)
    out = [str(x).strip() for x in raw.get("constraints", []) if str(x).strip()]
    return out


def constraints_path() -> str:
    """畫面上要指得出這份清單在哪裡 —— 使用者才改得動它。"""
    try:
        p = seeded_user_config(CONSTRAINTS_FILE)
        if p:
            return p
    except Exception:                                     # noqa: BLE001
        pass
    return os.path.join(user_config_dir(), CONSTRAINTS_FILE)


# --------------------------------------------------------------------------
# 資料模型
# --------------------------------------------------------------------------
@dataclass
class SolutionPreview:
    """一份 URD 一則。**不是每條需求一則。**

    `0fa2bf2` 已經定下「一個需求只需要一份 URD，不管補幾輪訪談」，所以
    「這件事會以什麼方式被實現」問的是整份 URD，不是裡面的二十條需求。
    逐條分類會得到二十個各自成立卻互相矛盾的 routing decision，
    而使用者要的是一個能拿去開會的結論。
    """

    route: str = OTHER
    # AI 回了清單外的值時保留原文。丟掉的話畫面只剩「歸不了類」，
    # 使用者連 AI 想講什麼都看不到 —— 那比留著更沒用。
    route_raw: str = ""
    route_reason: str = ""
    secondary: List[str] = field(default_factory=list)
    approach: List[str] = field(default_factory=list)
    practices: List[str] = field(default_factory=list)
    ai_opportunities: List[str] = field(default_factory=list)
    # **只收 `env_constraints()` 裡一字不差的項目。** 見模組開頭。
    constraints: List[str] = field(default_factory=list)
    schema_version: int = 1

    def is_empty(self) -> bool:
        return not (self.route_reason.strip() or self.approach or self.practices
                    or self.ai_opportunities or self.constraints
                    or self.route in scheme().keys())

    def to_dict(self) -> dict:
        d = asdict(self)
        d["kind"] = "urd_studio_solution"
        return d

    @staticmethod
    def from_dict(d: dict) -> "SolutionPreview":
        def _list(key, limit):
            raw = d.get(key, [])
            if isinstance(raw, str):
                raw = [raw]
            return [str(x) for x in raw if str(x).strip()][:limit]
        return SolutionPreview(
            route=str(d.get("route", OTHER)) or OTHER,
            route_raw=str(d.get("route_raw", "")),
            route_reason=str(d.get("route_reason", "")),
            secondary=_list("secondary", MAX_SECONDARY),
            approach=_list("approach", MAX_APPROACH),
            practices=_list("practices", MAX_PRACTICES),
            ai_opportunities=_list("ai_opportunities", MAX_AI_IDEAS),
            constraints=_list("constraints", 20),
            schema_version=int(d.get("schema_version", 1)))


def summary_line(sp: "SolutionPreview", lang: str = "") -> str:
    """一行式結論：`HRDS 小工具 · 系統解 · 找 HRDS`。

    **三個欄位全部是查表得到的**，不是 AI 寫的一句話 —— 所以它在畫面、
    在 PRD 交接註記、在任何地方都完全一致。
    """
    sc = scheme()
    parts = [sc.label(sp.route, lang), sc.nature(sp.route, lang),
             sc.owner(sp.route, lang)]
    return "　·　".join(p for p in parts if p)


def as_handoff(sp: "SolutionPreview", lang: str = "") -> Dict[str, object]:
    """給 `export/render._handoff_block()` 的結構。

    每一個 key 都以 `ai_` 開頭或明寫 `_ai_guess`：下游讀它的人（或 AI）
    必須一眼看出這一整組**不是訪談內容**，跟 `human_notes` /
    `inferred_fields` 分開列是同一個理由。
    """
    sc = scheme()
    return {
        "_ai_guess": "以下為 AI 對落地方式的推測，非訪談內容、無逐字稿佐證，不可引用為需求",
        "route": sc.label(sp.route, lang),
        "route_nature": sc.nature(sp.route, lang),
        "route_owner": sc.owner(sp.route, lang),
        "route_reason": sp.route_reason,
        "secondary": [sc.label(k, lang) for k in sp.secondary],
        "approach": list(sp.approach),
        "industry_practices": list(sp.practices),
        "ai_opportunities": list(sp.ai_opportunities),
        "env_constraints": list(sp.constraints),
    }
