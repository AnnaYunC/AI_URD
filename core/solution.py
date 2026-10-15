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

## 數位方案分流：判斷交給 AI，順序在本地（2026-10-14 使用者定案）

四條路線，**照順序問，第一個「是」就是答案**：

    1. 是否可走正式系統改善？   是 -> 正式系統改善（HRDS 協助，IT 開發）
    2. 是否可用公司 AI 自助完成？ 是 -> AI 自助服務
    3. 是否已有工具可套用？      是 -> 使用既有工具（HRDS 已開發）
    4. 是否值得客製開發？        是 -> 客製工具開發（HRDS 尚未開發）
                                 否 -> 回到需求釐清

**AI 只回答四個是非題（各附理由），路線由 `decide()` 在本地照順序決定。**
四題各自是質性判斷，那是 AI 擅長的；「第一個是就停」是純邏輯，交給 AI
的話它可能答了「正式系統可以」卻挑了客製開發 —— 那正好違反「正式方案優先」
這條原則，而且畫面上看不出來。本地決定之後，那種不一致會被改正並 log。

**點名要有清單根據**（`gate_answers()`）：第 2、3 題答「是」時，AI 必須從
`options` 點出是哪一個 AI 工具／哪一個既有工具；點不出清單裡的任何一項就
改判為「否」—— 說得出「已有工具可套用」卻講不出是哪一個，就是在猜，而
使用者會照著去找一個不存在的工具。

**「該找誰、下一步做什麼」不問 AI** —— 每一條路線固定的 `owner` /
`next_step` / `phases`，本地查表。同一份輸入跑兩次，判斷可能會飄，
但「判成客製開發就是先做需求分析」永遠不會飄。

舊專案檔的路徑 key（2026-09-23 的「誰動手」四類）經 `legacy`／`aliases`
對到新路線：`self_serve` -> AI 自助服務、`hrds_tool` 沿用為客製工具開發、
`hrds_advisory`（不需要程式，要的是文件或作法）-> 回到需求釐清。

**不要再加 `nature`（系統解／非系統解）欄位。** 它曾經存在並顯示在畫面上，
而使用者讀到的是「第五個分類」（2026-09-23 回報）；它對使用者也沒有任何
行動含意 —— 知道這是不是系統解，不會改變他下一步要做什麼。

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
# 四題都否的落點。它不是一條「路線」，是「還不能分流」的結論。
CLARIFY = "clarify"

YES, NO = "yes", "no"


@dataclass
class Option:
    """一條路線底下可以點名的項目（AI 工具、既有工具、改善類型）。"""
    key: str
    label: str
    label_en: str = ""
    prompt_hint: str = ""


@dataclass
class Route:
    key: str
    label: str
    label_en: str = ""
    step: int = 0
    tag: str = ""
    tag_en: str = ""
    question: str = ""
    question_en: str = ""
    owner: str = ""
    owner_en: str = ""
    hint: str = ""
    hint_en: str = ""
    next_step: str = ""
    next_step_en: str = ""
    # 只給提示詞看的長說明。畫面上不印它 —— 畫面要的是一句話（`hint`）。
    prompt_hint: str = ""
    options: List[Option] = field(default_factory=list)
    require_option: bool = False
    phases: List[str] = field(default_factory=list)
    phases_en: List[str] = field(default_factory=list)
    aliases: List[str] = field(default_factory=list)


def _pick_lang(zh: str, en: str, lang: str) -> str:
    if str(lang or "").lower().startswith("en"):
        return en or zh
    return zh


@dataclass
class Scheme:
    routes: List[Route] = field(default_factory=list)       # 依 step 排好
    clarify: Optional[Route] = None
    principles: List[str] = field(default_factory=list)
    principles_en: List[str] = field(default_factory=list)

    def _all(self) -> List[Route]:
        return self.routes + ([self.clarify] if self.clarify else [])

    def resolve(self, key: str) -> str:
        """key 或舊 key -> 現在的 key；認不得回原值。"""
        k = str(key or "").strip()
        for r in self._all():
            if k == r.key or k in r.aliases:
                return r.key
        return k

    def by_key(self, key: str) -> Optional[Route]:
        k = self.resolve(key)
        return next((r for r in self._all() if r.key == k), None)

    def keys(self) -> List[str]:
        """四條路線（不含「回到需求釐清」）。"""
        return [r.key for r in self.routes]

    def step_of(self, key: str) -> int:
        r = self.by_key(key)
        return r.step if r is not None else 0

    def label(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        if r is None:
            return "歸不了類" if not str(lang or "").lower().startswith("en") else "Unclassified"
        return _pick_lang(r.label, r.label_en, lang)

    def tag(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.tag, r.tag_en, lang) if r else ""

    def question(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.question, r.question_en, lang) if r else ""

    def owner(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.owner, r.owner_en, lang) if r else ""

    def hint(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.hint, r.hint_en, lang) if r else ""

    def next_step(self, key: str, lang: str = "") -> str:
        r = self.by_key(key)
        return _pick_lang(r.next_step, r.next_step_en, lang) if r else ""

    def phases(self, key: str, lang: str = "") -> List[str]:
        r = self.by_key(key)
        if r is None:
            return []
        if str(lang or "").lower().startswith("en") and r.phases_en:
            return list(r.phases_en)
        return list(r.phases)

    def option_label(self, okey: str, lang: str = "") -> str:
        for r in self.routes:
            for o in r.options:
                if o.key == okey:
                    return _pick_lang(o.label, o.label_en, lang)
        return okey

    def option_route(self, okey: str) -> str:
        for r in self.routes:
            if any(o.key == okey for o in r.options):
                return r.key
        return ""

    def principles_for(self, lang: str = "") -> List[str]:
        if str(lang or "").lower().startswith("en") and self.principles_en:
            return list(self.principles_en)
        return list(self.principles)

    def prompt_block(self) -> str:
        """給提示詞用的四步說明。AI 依序回答四題，點名只能從 options 挑 key。"""
        out = []
        for r in self.routes:
            out.append("步驟 %d：%s　→ 是的話：`%s`（%s，%s）"
                       % (r.step, r.question, r.key, r.label, r.tag))
            out.append("  判斷依據：%s" % (r.prompt_hint or r.hint))
            if r.options:
                need = "（答「是」時**必須**至少點名一項）" if r.require_option else "（選填）"
                out.append("  可以點名的項目%s：" % need)
                for o in r.options:
                    out.append("    - `%s`：%s%s" % (o.key, o.label,
                                                    ("—— " + o.prompt_hint) if o.prompt_hint else ""))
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


def _route_of(d: dict, step: int = 0) -> Route:
    s = lambda k: str(d.get(k, "") or "")                       # noqa: E731
    return Route(
        key=s("key"), label=s("label"), label_en=s("label_en"),
        step=int(d.get("step", step) or step),
        tag=s("tag"), tag_en=s("tag_en"),
        question=s("question"), question_en=s("question_en"),
        owner=s("owner"), owner_en=s("owner_en"),
        hint=s("hint"), hint_en=s("hint_en"),
        next_step=s("next_step"), next_step_en=s("next_step_en"),
        prompt_hint=s("prompt_hint"),
        options=[Option(key=str(o.get("key", "")), label=str(o.get("label", "")),
                        label_en=str(o.get("label_en", "")),
                        prompt_hint=str(o.get("prompt_hint", "")))
                 for o in (d.get("options") or []) if o.get("key")],
        require_option=bool(d.get("require_option", False)),
        phases=[str(x) for x in (d.get("phases") or [])],
        phases_en=[str(x) for x in (d.get("phases_en") or [])],
        aliases=[str(x) for x in (d.get("aliases") or [])])


def _load_scheme() -> Scheme:
    raw = _read_json(SCHEME_FILE)
    routes = [_route_of(d, i + 1) for i, d in enumerate(raw.get("routes", []))
              if d.get("key")]
    routes.sort(key=lambda r: r.step)
    if not routes:
        # 設定檔壞掉不該讓整個功能消失：留一條路線，內容照樣顯示得出來。
        routes = [Route(key="hrds_tool", label="客製工具開發", step=1, owner="HRDS")]
    cl = raw.get("clarify")
    clarify = _route_of(cl) if isinstance(cl, dict) and cl.get("key") else \
        Route(key=CLARIFY, label="回到需求釐清", label_en="Back to Clarification",
              owner="HRDS", aliases=["hrds_advisory"])
    return Scheme(routes=routes, clarify=clarify,
                  principles=[str(x) for x in raw.get("principles", [])],
                  principles_en=[str(x) for x in raw.get("principles_en", [])])


def scheme() -> Scheme:
    global _SCHEME
    if _SCHEME is None:
        _SCHEME = _load_scheme()
    return _SCHEME


def reload() -> Scheme:
    global _SCHEME
    _SCHEME = None
    return scheme()


def _norm(x) -> str:
    return "".join(ch for ch in str(x).lower() if ch not in "與及和的、，,/-_ 　()（）")


def normalize(value: str) -> str:
    """把 AI 回的路線收斂成合法 key（含「回到需求釐清」與舊 key）。

    認不出來一律回 `OTHER` —— 在幾條路線裡猜一個，使用者會照著去找錯的人。
    """
    sc = scheme()
    v = str(value or "").strip()
    if not v:
        return OTHER
    low = v.lower()
    for r in sc._all():
        if low in [x.lower() for x in (r.key, r.label, r.label_en, r.tag, r.tag_en, *r.aliases)
                   if x]:
            return r.key
    nv = _norm(v)
    for r in sc._all():
        for cand in (r.key, r.label, r.label_en, *r.aliases):
            nc = _norm(cand)
            if nc and nv and (nc in nv or nv in nc):
                return r.key
    return OTHER


def normalize_option(value: str) -> str:
    """AI 點名的工具 -> option key；認不得回空字串（丟掉，不硬塞）。"""
    v = str(value or "").strip()
    if not v:
        return ""
    nv = _norm(v)
    for r in scheme().routes:
        for o in r.options:
            for cand in (o.key, o.label, o.label_en):
                if cand and (v.lower() == cand.lower() or _norm(cand) == nv):
                    return o.key
    return ""


def normalize_answer(value) -> str:
    """是／否收斂成 yes / no；看不懂回空字串（當成沒回答）。"""
    if isinstance(value, bool):
        return YES if value else NO
    v = str(value or "").strip().lower()
    if v in ("yes", "y", "true", "是", "可", "可以", "1"):
        return YES
    if v in ("no", "n", "false", "否", "不", "不可", "不行", "0"):
        return NO
    return ""


def gate_answers(answers: Dict[str, str], options: List[str]) -> List[str]:
    """`require_option` 的路線答「是」卻點不出清單裡任何一項 -> 改判「否」。

    就地改 `answers`，回傳被改判的路線 key（給 engine log）。
    """
    sc = scheme()
    flipped = []
    for r in sc.routes:
        if r.require_option and answers.get(r.key) == YES:
            if not any(sc.option_route(o) == r.key for o in options):
                answers[r.key] = NO
                flipped.append(r.key)
    return flipped


def decide(answers: Dict[str, str]):
    """**分流的順序在本地。** 第一個「是」就是路線；後面也答「是」的是
    「不足時彈性補位」的備選（`secondary`）。四題都否 -> 回到需求釐清。

    回傳 (route, secondary)。
    """
    sc = scheme()
    yes = [r.key for r in sc.routes if answers.get(r.key) == YES]
    if not yes:
        return CLARIFY, []
    return yes[0], yes[1:1 + MAX_SECONDARY]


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
    # 分流的四題：[{"route": key, "answer": "yes"/"no"/"", "reason": "..."}]，
    # 依 step 排好。`route` 是 `decide()` 從這裡本地算出來的。舊專案檔沒有它。
    triage: List[dict] = field(default_factory=list)
    # 路線底下點名的項目（AI 工具、既有工具、改善類型）—— 只留屬於 `route` 的。
    options: List[str] = field(default_factory=list)
    # AI 回了清單外的值時保留原文。丟掉的話畫面只剩「歸不了類」，
    # 使用者連 AI 想講什麼都看不到 —— 那比留著更沒用。
    route_raw: str = ""
    route_reason: str = ""
    secondary: List[str] = field(default_factory=list)
    approach: List[str] = field(default_factory=list)
    practices: List[str] = field(default_factory=list)
    # 導入 AI 可能性（2026-10-14）：[{"part", "level": high|medium|low|"", "reason"}]。
    # 舊專案檔是純字串，讀回來 level 是空的（畫面不顯示高中低，不假裝知道）。
    ai_opportunities: List[dict] = field(default_factory=list)
    # **只收 `env_constraints()` 裡一字不差的項目。** 見模組開頭。
    constraints: List[str] = field(default_factory=list)
    schema_version: int = 2

    def is_empty(self) -> bool:
        return not (self.route_reason.strip() or self.approach or self.practices
                    or self.ai_opportunities or self.constraints
                    or self.route in scheme().keys() or self.route == CLARIFY
                    or self.triage)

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
        sc = scheme()
        triage = []
        for t in (d.get("triage") or []):
            if isinstance(t, dict):
                triage.append({"route": sc.resolve(t.get("route", "")),
                               "answer": normalize_answer(t.get("answer", "")),
                               "reason": str(t.get("reason", ""))})
        return SolutionPreview(
            # 舊專案檔的路徑 key 對到新路線（見模組開頭）。
            route=sc.resolve(str(d.get("route", OTHER)) or OTHER),
            triage=triage,
            options=[str(x) for x in (d.get("options") or []) if str(x).strip()],
            route_raw=str(d.get("route_raw", "")),
            route_reason=str(d.get("route_reason", "")),
            secondary=[sc.resolve(k) for k in _list("secondary", MAX_SECONDARY)],
            approach=_list("approach", MAX_APPROACH),
            practices=_list("practices", MAX_PRACTICES),
            ai_opportunities=[ai_item(x) for x in (d.get("ai_opportunities") or [])
                              if ai_item(x)["part"]][:MAX_AI_IDEAS],
            constraints=_list("constraints", 20),
            schema_version=int(d.get("schema_version", 1)))


AI_LEVELS = ("high", "medium", "low")
AI_LEVEL_LABEL = {"high": ("高", "High"), "medium": ("中", "Medium"), "low": ("低", "Low")}


def ai_level(value) -> str:
    v = str(value or "").strip().lower()
    return {"高": "high", "中": "medium", "低": "low", "h": "high", "m": "medium",
            "l": "low", "med": "medium"}.get(v, v if v in AI_LEVELS else "")


def ai_item(x) -> dict:
    """一則「導入 AI 可能性」收斂成 {part, level, reason}；舊格式的字串當成 part。"""
    if isinstance(x, dict):
        return {"part": str(x.get("part") or x.get("text") or "").strip(),
                "level": ai_level(x.get("level")),
                "reason": str(x.get("reason") or "").strip()}
    return {"part": str(x or "").strip(), "level": "", "reason": ""}


def summary_line(sp: "SolutionPreview", lang: str = "") -> str:
    """一行式結論：`HRDS 開發　·　HRDS`。

    **兩個欄位都是查表得到的**，不是 AI 寫的一句話 —— 所以它在畫面、
    在 PRD 交接註記、在任何地方都完全一致。
    """
    sc = scheme()
    parts = [sc.label(sp.route, lang), sc.owner(sp.route, lang)]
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
        "route_step": sc.step_of(sp.route),
        "route_owner": sc.owner(sp.route, lang),
        "route_options": [sc.option_label(o, lang) for o in sp.options],
        "triage": ["%d. %s %s — %s" % (sc.step_of(t["route"]), sc.question(t["route"], lang),
                                       {YES: "是", NO: "否"}.get(t["answer"], "?"),
                                       t.get("reason", ""))
                   for t in sp.triage],
        "route_reason": sp.route_reason,
        "secondary": [sc.label(k, lang) for k in sp.secondary],
        "approach": list(sp.approach),
        "industry_practices": list(sp.practices),
        "ai_opportunities": ["%s%s%s" % (("[%s] " % AI_LEVEL_LABEL.get(o["level"], ("", ""))[0])
                                         if o.get("level") else "",
                                         o["part"],
                                         ("：" + o["reason"]) if o.get("reason") else "")
                             for o in sp.ai_opportunities],
        "env_constraints": list(sp.constraints),
    }
