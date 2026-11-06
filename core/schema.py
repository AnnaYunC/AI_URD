"""URD Studio — 資料模型與 Section 規格（權威定義）。

設計要點
--------
1. 文件內容 = ``fields``（key -> Field）+ ``requirements``（list[Requirement]）。
   UI 完全由 ``SECTIONS`` 規格驅動渲染，新增欄位只要改這裡。
2. 每個 Field / Requirement 都帶 source / confidence / evidence / status，
   這是「AI 產出可被信任」的基礎，任何新欄位都必須沿用。
3. Section 標題固定英文（貴司 URD template 用語），內文繁中。
"""

from __future__ import annotations

import copy
import json
import uuid
from dataclasses import dataclass, field, asdict, fields as dataclass_fields
from datetime import date, datetime
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1


def _now_iso() -> str:
    """本地時間到分鐘。Note 只是給人看的，不需要毫秒與時區。"""
    import datetime as _dt
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M")

# --------------------------------------------------------------------------
# 列舉值（字串常數，避免序列化時再轉換）
# --------------------------------------------------------------------------
SRC_EXTRACTED = "extracted"   # 逐字稿明確講到
SRC_INFERRED = "inferred"     # AI 由上下文推導，逐字稿沒有直說
SRC_MISSING = "missing"       # 沒有資料
SOURCES = (SRC_EXTRACTED, SRC_INFERRED, SRC_MISSING)

ST_AI_DRAFT = "ai_draft"
ST_CONFIRMED = "confirmed"
ST_EDITED = "edited"
STATUSES = (ST_AI_DRAFT, ST_CONFIRMED, ST_EDITED)

CONF_HIGH, CONF_MEDIUM, CONF_LOW = "high", "medium", "low"

# 保留給舊專案檔與提示詞的回溯相容值。**新程式不要直接用它**：
# 實務上使用者會標「必要」而不是 MoSCoW 的制式選項，權威來源是
# config/priority_scheme.json，經 core.priority 正規化。見 priorities()。
PRIORITIES = ["Must Have", "Should Have", "Nice to Have"]


def priorities() -> List[str]:
    """UI 下拉要顯示的優先級詞彙，依 rank 排序。

    延遲 import：core.priority 會 import core.project，
    在模組層級 import 會繞回來造成循環相依。
    """
    try:
        from . import priority as _pri
        return _pri.choices()
    except Exception:                                     # noqa: BLE001
        return list(PRIORITIES)
PERMISSIONS = ["View", "Edit", "Approve", "Admin"]



# --------------------------------------------------------------------------
# 值物件
# --------------------------------------------------------------------------
@dataclass
class Evidence:
    """單一逐字稿佐證。line_ref 對應 TranscriptDoc 的行編號（如 L0142）。

    verified 由 core/evidence.py 在本地比對後寫入，不是 AI 自述。
    False 代表引文無法對回逐字稿原文，UI 與匯出都必須標示出來。
    """
    # 哪一份來源。預設 "T1"（訪談逐字稿）讓既有的 .urdproj 直接相容。
    # line_ref 自帶來源前綴（附件是 "D1-0042"），所以 AI 漏填 source_id 時
    # 還救得回來 —— §4.3 那張表說明了為什麼不能假設它會照填。
    source_id: str = "T1"
    line_ref: str = ""
    speaker: str = ""
    quote: str = ""
    verified: bool = True

    @staticmethod
    def from_dict(d: dict) -> "Evidence":
        ref = str(d.get("line_ref", ""))
        return Evidence(
            source_id=resolve_source(str(d.get("source_id", "")), ref),
            line_ref=ref,
            speaker=str(d.get("speaker", "")),
            quote=str(d.get("quote", "")),
            verified=bool(d.get("verified", True)),
        )


SRC_KIND_INTERVIEW = "interview"
SRC_KIND_DOCUMENT = "document"
# 回填的追問表：使用者拿著上一輪產出的問題清單去問人，把答案寫回同一份檔案。
#
# **它算訪談級的佐證，不算文件。** §11.5 的分界不是「有沒有錄音」，是
# 認知範疇：文件告訴你「流程現在長什麼樣」，人告訴你「誰想要改成什麼」。
# 一份被人填過的追問表，內容是後者 —— 把它當文件會讓一個真的有人回答過的
# 欄位被標成「未經訪談確認」，那是反過來說謊。
#
# 但它在畫面與匯出上**必須顯示成「追問表」而不是「訪談逐字稿」**：
# 它沒有語境、沒有發言者輪替，讀的人有權知道這句話是寫下來的還是說出來的。
SRC_KIND_QA = "qa"
# 參考資料裡**記載著有人提出的需求**的那一種：需求單、email 討論串、
# 舊的 URD/PRD、有人在上面提需求的會議 PPT。
#
# 為什麼要跟 `document` 分開（2026-09-15）：§11.5 那條「文件不得產出痛點與
# 需求」的論證用的是 SOP 的語意 —— 「SOP 告訴你流程現在長什麼樣，不告訴你
# 誰需要改成什麼」。那對 SOP、欄位清單、法規成立，對一封主管寫著「我希望
# 能線上訂會議室」的 email **完全不成立**。
#
# 不分開的後果很糟：模型正確地把那封信擷取成需求，`_strip_doc_wants()`
# 把它刪掉，還 log 一則「AI 違規」—— 模型做對了，我們記成它不聽話，
# 而使用者什麼都看不到。那是靜默掉資料。
#
# 分界跟追問表同一條：**認知範疇，不是格式**。文件說「現在長什麼樣」，
# 人說「想要改成什麼」。寫下來的需求仍然是人說的。
SRC_KIND_REQDOC = "req_doc"


@dataclass
class Translation:
    """一份 URD 的另一個語言視圖。**不是第二份文件。**

    canonical 永遠是 `URDDocument` 本身的欄位；這裡只存「哪一段文字譯成
    什麼」。需求條數、REQ-ID、source / confidence / evidence 四個追溯屬性
    因此天然一致 —— 它們根本沒有被重新生成，翻譯動不到它們。

    這跟 §7.1 對流程圖的決定是同一個形狀（Mermaid 文字是唯一真相，圖形
    編輯器只是視圖）。理由也相同：兩份都可寫的資料遲早會不一致，
    而不一致的那天不會有人發現。

    `src_hash` 存的是「翻譯當下原文的雜湊」，它讓「這段過期了沒有」變成
    本地算得出來的事實（鐵則 6）。只存譯文的話，使用者改完中文之後，
    匯出的英文版會理直氣壯地印著舊內容，而且完全沒有徵兆。
    """
    lang: str = ""
    texts: Dict[str, str] = field(default_factory=dict)      # path -> 譯文
    src_hash: Dict[str, str] = field(default_factory=dict)   # path -> 翻譯當下原文的雜湊
    translated_at: str = ""

    @staticmethod
    def from_dict(d: dict) -> "Translation":
        return Translation(
            lang=str(d.get("lang", "")),
            texts={str(k): str(v) for k, v in (d.get("texts") or {}).items()},
            src_hash={str(k): str(v) for k, v in (d.get("src_hash") or {}).items()},
            translated_at=str(d.get("translated_at", "")),
        )


@dataclass
class Source:
    """一份輸入。訪談逐字稿是 T1，參考附件是 D1、D2…

    **只有 `interview` 能單獨支撐一條需求。** 文件告訴你「流程現在長什麼樣」，
    不告訴你「誰需要改成什麼」—— 那是兩個不同的認知範疇（見 §11.5）。
    只有文件佐證的 Requirement 必須在 UI 與匯出標示「未經訪談確認」。
    """
    id: str = "T1"
    kind: str = SRC_KIND_INTERVIEW
    title: str = ""
    # 第幾輪訪談。1 = 第一次，2 = 帶著上一輪的追問清單再問一次（Round 2）。
    # **它只是一個標籤，不改變任何判定**：哪些欄位算 filled、哪則佐證成不成立、
    # 需求要不要標「未經訪談確認」，全部仍然只看 `kind`。輪次的用途是讓
    # 使用者在畫面與匯出上看得出「這句話是第幾輪講的」，以及本地算得出
    # 「這一輪補上了什麼」。
    #
    # 用 `round_no` 而不是 `round`：後者是 Python 內建函式，欄位名撞上去之後
    # 方法內部要用到四捨五入時會安靜地取到欄位，那種 bug 很難查。
    round_no: int = 1

    @property
    def is_interview(self) -> bool:
        """能不能單獨支撐一條需求。追問表算 —— 理由見 `SRC_KIND_QA`。

        這個名字保留成 `is_interview` 而不是改成 `is_human`，是因為外面
        十幾處在問的就是「有沒有人講過這件事」。要分辨「說的還是寫的」
        一律看 `kind`，不要看這個布林值。
        """
        return self.kind in (SRC_KIND_INTERVIEW, SRC_KIND_QA)

    @property
    def kind_label(self) -> str:
        """畫面與匯出用的來源種類名稱。三種來源必須看得出差別。"""
        return {SRC_KIND_INTERVIEW: "訪談逐字稿",
                SRC_KIND_QA: "追問表",
                SRC_KIND_REQDOC: "需求文件",
                SRC_KIND_DOCUMENT: "參考文件"}.get(self.kind, "參考文件")

    @staticmethod
    def from_dict(d: dict) -> "Source":
        try:
            rnd = int(d.get("round_no", 1) or 1)
        except (TypeError, ValueError):
            rnd = 1
        return Source(id=str(d.get("id", "T1")),
                      kind=str(d.get("kind", SRC_KIND_INTERVIEW)),
                      title=str(d.get("title", "")),
                      round_no=max(1, rnd))


def source_of_ref(ref: str) -> str:
    """從行號還原來源 id。`D1-0042` -> `D1`；`L0042` -> `T1`。"""
    r = str(ref or "")
    if "-" in r:
        head = r.split("-", 1)[0].strip()
        if head:
            return head
    return "T1"


def resolve_source(source_id: str, line_ref: str) -> str:
    """決定一則佐證真正屬於哪份來源。**行號優先於 source_id。**

    理由：行號是 AI 真的拿去指某一行的東西，錯了就對不回原文；
    `source_id` 只是一個附帶欄位，實測 AI 常常漏填或填錯（§4.3）。
    兩者衝突時信任行號，才不會讓一則其實對得上的佐證被判成孤兒。

    UI、匯出、驗證都必須走這一個函式，各自判斷遲早會不一致。
    """
    ref = str(line_ref or "")
    if "-" in ref:
        return source_of_ref(ref)
    return str(source_id or "T1")


@dataclass
class Field:
    """URD 的單一欄位。value 型別依 FieldSpec.kind 而定：

    text / mermaid -> str
    list           -> list[str]
    table          -> list[list[str]]（列 × 欄，欄序同 FieldSpec.columns）
    """
    value: Any = ""
    source: str = SRC_MISSING
    confidence: str = CONF_LOW
    evidence: List[Evidence] = field(default_factory=list)
    status: str = ST_AI_DRAFT

    def is_empty(self) -> bool:
        if isinstance(self.value, str):
            return not self.value.strip()
        return not self.value

    @staticmethod
    def from_dict(d: dict) -> "Field":
        return Field(
            value=d.get("value", ""),
            source=d.get("source", SRC_MISSING),
            confidence=d.get("confidence", CONF_LOW),
            evidence=[Evidence.from_dict(e) for e in d.get("evidence", [])],
            status=d.get("status", ST_AI_DRAFT),
        )


@dataclass
class Note:
    """人工補充文字。**絕對不要把它併進 Field.value。**

    Field 帶著 source / confidence / evidence / status 四個追溯屬性。
    混入人工文字之後，一個標著「Extracted / 信心高」的欄位裡就同時有
    「AI 從逐字稿抓的」與「人自己寫的」—— 追溯性當場報廢，
    而那是這個工具唯一的核心價值。

    ``target`` 一套機制涵蓋所有層級：
      - 章節 key（``background``）
      - 欄位 key（``as_is_narrative``）
      - 需求（``req:REQ-01``）

    ``title`` 是選填的小標。一則補充常常不只一句話（「量測方式」「例外情況」
    「跟 IT 確認過的結論」），沒有標題的話同一個章節底下三則補充會糊成一片
    —— 使用者要的是「像 URD 一樣有標題有內容」。舊的 `.urdproj` 沒有這個
    欄位，讀回來就是空字串，畫面上只是不顯示標題那一列。
    """
    target: str = ""
    title: str = ""
    text: str = ""
    author: str = ""
    created_at: str = ""

    def is_empty(self) -> bool:
        """標題與內容都空才算空。

        **只看 text 是不夠的**：使用者可能先打標題再想內容，
        那時候 `prune_empty_notes()` 會把他剛打的標題整筆刪掉。
        """
        return not (self.title or "").strip() and not (self.text or "").strip()

    @staticmethod
    def from_dict(d: dict) -> "Note":
        note = Note()
        for k, v in (d or {}).items():
            if hasattr(note, k):
                setattr(note, k, v)
        return note


@dataclass
class Requirement:
    """Requirement List 與 Requirement Detail 共用同一份資料，避免兩處不同步。"""
    id: str = ""
    # --- Requirement List 欄位 ---
    item: str = ""
    description: str = ""            # User Story / Scenario 一句話
    priority: str = "Should Have"    # 使用者看到與匯出的文字，**自由**
    # 本地從詞彙表推導的整數，**機器用**。排序 / 篩選 / 統計一律看它，
    # 不要拿 label 的字串排（「必要 / 重要 / 加分」按字串排是亂的）。
    # 0 代表尚未推導過，載入舊專案檔時會由 core.priority 補算。
    priority_rank: int = 0
    expected_completion_date: str = ""   # 逐字稿通常沒有 -> 預設留空由人工填
    # --- Requirement Detail 欄位 ---
    scenario_description: str = ""   # 完整段落（3-6 句），供下游 AI 產 PRD
    roles: List[str] = field(default_factory=list)
    preconditions: List[str] = field(default_factory=list)
    main_flow: List[str] = field(default_factory=list)
    exception_flow: List[str] = field(default_factory=list)
    acceptance_criteria: List[str] = field(default_factory=list)  # Given/When/Then
    data_fields: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    flow_mermaid: str = ""
    # --- 追溯 ---
    source: str = SRC_EXTRACTED
    confidence: str = CONF_MEDIUM
    evidence: List[Evidence] = field(default_factory=list)
    status: str = ST_AI_DRAFT

    @staticmethod
    def from_dict(d: dict) -> "Requirement":
        r = Requirement()
        for k, v in d.items():
            if k == "evidence":
                r.evidence = [Evidence.from_dict(e) for e in v]
            elif k == "actors":
                # 2026-09-02 之前這個欄位叫 actors。使用者說「Actor 不直觀」，
                # 顯示名稱與欄位名一起改成 Role。**別名留著**：舊的 .urdproj
                # 不必重跑就讀得回來，而且成本只有兩行。
                r.roles = list(v or [])
            elif hasattr(r, k):
                setattr(r, k, v)
        return r


# --------------------------------------------------------------------------
# Section / Field 規格 —— UI 由此驅動
# --------------------------------------------------------------------------
@dataclass
class FieldSpec:
    key: str
    label: str
    kind: str = "text"               # text | list | table | mermaid
    optional: bool = False
    columns: Optional[List[str]] = None
    hint: str = ""
    rows: int = 5                    # text 欄位預設高度（行）


@dataclass
class SectionSpec:
    key: str
    title: str                       # 英文，對齊公司 template
    subtitle: str = ""               # 繁中補充說明
    fields: List[FieldSpec] = field(default_factory=list)
    kind: str = "fields"             # fields | requirement_list | requirement_detail
    optional: bool = False


SECTIONS: List[SectionSpec] = [
    SectionSpec(
        key="background", title="Background & Objective",
        subtitle="為什麼做、要達成什麼",
        fields=[
            FieldSpec("background", "Background", "text", rows=6,
                      hint="為什麼需要這個專案、現在遇到什麼問題"),
            FieldSpec("purpose_objective", "Purpose / Business Objective", "text", rows=5,
                      hint="要達成的商業目標"),
            FieldSpec("business_kpi", "Business KPI", "table", optional=True,
                      columns=["Metric", "Baseline", "Target"],
                      hint="可量化的成功指標"),
        ],
    ),
    SectionSpec(
        key="overview", title="Overview",
        subtitle="現況流程與期望流程",
        fields=[
            FieldSpec("as_is_narrative", "As-Is — Current Flow", "text", rows=7,
                      hint="現在實際怎麼做，含人工作業"),
            FieldSpec("as_is_flow", "As-Is Flow Diagram", "mermaid", optional=True,
                      hint="按「編輯」可調整流程圖"),
            FieldSpec("to_be_narrative", "To-Be — Desired Flow", "text", rows=7,
                      hint="導入後期望的流程"),
            FieldSpec("to_be_flow", "To-Be Flow Diagram", "mermaid", optional=True,
                      hint="按「編輯」可調整流程圖"),
            FieldSpec("gap_summary", "Gap Summary", "text", rows=4,
                      hint="現況與期望之間的主要落差"),
        ],
    ),
    SectionSpec(
        key="req_list", title="Requirement List",
        subtitle="所有需求與優先級；雙擊看細節",
        kind="requirement_list",
    ),
    SectionSpec(
        key="req_detail", title="Requirement Detail",
        subtitle="每條需求的情境、流程與驗收標準",
        kind="requirement_detail",
    ),
    SectionSpec(
        key="roles_scope", title="User Roles & Scope",
        subtitle="誰會用、有什麼權限、範圍到哪裡",
        fields=[
            # 欄位對齊公司官方 template（見 docs/公司URD_Template.md）。
            # 2026-09-17 之前是 `Role / User Group / Headcount / Sites /
            # Permission`，而 Headcount 與 Sites **不在 template 裡**，也沒有
            # 任何程式在讀它們 —— 真實逐字稿也幾乎不會講（提示詞自己就寫著
            # 「沒講就留空，不要估算」）。實測它們即使全空仍佔掉表格 30% 的
            # 橫向寬度，而 `Field.is_empty()` 對 table 只看有沒有列，
            # 所以那兩欄空著完全不影響任何品質訊號 —— 空得無聲無息。
            # **Group 一格可以放多個群組**（一種角色可以隸屬多個 group），
            # 多值的分隔符跟著文件語言，見 `_punct()`。
            FieldSpec("roles", "User Roles", "table",
                      columns=["User Role", "Group", "Permission Levels", "Notes"],
                      hint="會使用系統的角色與權限"),
            FieldSpec("in_scope", "In Scope", "list", hint="本次要做的範圍"),
            FieldSpec("out_of_scope", "Out of Scope", "list",
                      hint="明確不做的項目"),
        ],
    ),
    SectionSpec(
        key="nfr", title="Non-Functional Requirements",
        subtitle="效能、可用性、資安等系統要求",
        fields=[
            FieldSpec("nfr_access", "Access", "text", rows=4,
                      hint="誰可以看、誰可以改"),
            FieldSpec("nfr_security", "Security / Compliance", "text", rows=4,
                      hint="資安與法規要求"),
            FieldSpec("nfr_performance", "Performance", "text", rows=4,
                      hint="回應速度與處理量"),
            FieldSpec("nfr_availability", "Availability", "text", rows=4,
                      hint="可用時段與可接受的停機時間"),
        ],
    ),
]

# **Appendix 整節已移除**（2026-10-15 使用者決定：公司的 URD 範本沒有這一節）。
# 舊的 `.urdproj` 裡還有這三欄，讀回來時直接丟掉 —— 留著的話它們不會出現在
# 任何章節，卻還是會被翻譯、被語言檢查、被 Transcript 算成「被引用的行」，
# 變成一份看不到、卻還在影響其他東西的內容。
REMOVED_FIELDS = ("open_questions", "assumptions", "glossary")
REMOVED_SECTIONS = ("appendix",)

SECTION_BY_KEY = {s.key: s for s in SECTIONS}
ALL_FIELD_SPECS: List[FieldSpec] = [f for s in SECTIONS for f in s.fields]
FIELD_SPEC_BY_KEY = {f.key: f for f in ALL_FIELD_SPECS}


def default_value(spec: FieldSpec) -> Any:
    if spec.kind in ("list",):
        return []
    if spec.kind == "table":
        return []
    return ""


# --------------------------------------------------------------------------
# 形狀收斂：AI 回來的值不一定是 FieldSpec.kind 承諾的那個型別
# --------------------------------------------------------------------------
def _punct(lang: str) -> tuple:
    """攤平用的標點，**跟著文件語言**。回傳 (清單分隔, 鍵值組分隔, 鍵值分隔)。

    2026-09-17 審視一份 output_lang=en 的 URD 時發現：NFR 四欄的三句英文
    之間印著全角頓號（`...local hires.、Contracted workers...`）。模型回的是
    陣列、欄位的 kind 是 text，於是 `coerce_value()` 用頓號把它攤平 ——
    **那個中文標點是我們自己的程式加上去的**，跟 Emma EN-06／EN-07 完全
    同一類（不是模型翻譯失敗，是我們把中文寫死在輸出路徑上）。
    """
    if str(lang or "").lower().startswith(("zh", "ja")):
        return "、", "；", "："
    return "; ", "; ", ": "


def _cell_text(v: Any, lang: str = "") -> str:
    """把任意一個 JSON 值變成一格看得懂的文字。

    巢狀的 list / dict 不是丟掉，是攤平 —— 掉內容比畫得醜嚴重得多。
    """
    sep, pair_sep, kv = _punct(lang)
    if isinstance(v, dict):
        for k in ("text", "value", "name", "item", "title", "label"):
            if k in v:
                return _cell_text(v[k], lang)
        return pair_sep.join("%s%s%s" % (k, kv, _cell_text(x, lang))
                             for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return sep.join(_cell_text(x, lang) for x in v)
    return "" if v is None else str(v)


def _norm_col(s: Any) -> str:
    return "".join(str(s or "").lower().split()).replace("_", "").replace("-", "")


def _table_row(row: Any, columns: List[str], lang: str = "") -> List[str]:
    """把一列收斂成「欄數固定的字串陣列」，欄序同 `FieldSpec.columns`。"""
    n = len(columns) or 1
    if isinstance(row, dict):
        got = {_norm_col(k): v for k, v in row.items()}
        cells = [_cell_text(got.pop(_norm_col(c), ""), lang) for c in columns] or [""]
        if not any(cells) and row:
            # 一個欄位名都對不上：照物件自己的順序當位置參數，
            # 至少內容還在，而且順序通常就是提示詞給的那個順序。
            vals = [_cell_text(v, lang) for v in row.values()]
            return (vals + [""] * n)[:n]
        _sep, pair_sep, kv = _punct(lang)
        extra = pair_sep.join("%s%s%s" % (k, kv, _cell_text(v, lang))
                              for k, v in got.items() if _cell_text(v, lang).strip())
        if extra:
            # 多出來的 key 不可以就這樣消失（降級可以，掉內容不行）。
            cells[-1] = ("%s　%s" % (cells[-1], extra)).strip() if cells[-1] else extra
        return cells
    if isinstance(row, (list, tuple)):
        cells = [_cell_text(c, lang) for c in row]
        if len(cells) > n:                       # 欄位多過表頭，尾巴併進最後一欄
            cells = cells[:n - 1] + ["　".join(cells[n - 1:])]
        return (cells + [""] * n)[:n]
    return ([_cell_text(row, lang)] + [""] * n)[:n]


def _migrate_roles(value: Any) -> Any:
    """舊的 User Roles 五欄 -> 新的四欄。

    舊：`[Role, User Group, Headcount, Sites, Permission]`
    新：`[User Role, Group, Permission Levels, Notes]`

    **不能就這樣交給 `coerce_value()`。** 它對「格數多於表頭」的處理是把多的
    併進最後一欄，於是 Headcount 會落到 `Permission Levels`、Permission 會跟
    Sites 一起擠進 `Notes` —— 整列錯位，而且不拋錯。

    所以這裡明確對位，並且**把 Headcount 與 Sites 併進 Notes** 而不是丟掉：
    使用者真的填過的人數與廠區是內容，降級可以，掉內容不行。

    只處理「剛好五格」的列 —— 存檔當時的欄位集是固定的，所以五格只可能是
    舊格式。四格（新格式）或其他格數原樣交給 `coerce_value()`。
    """
    if not isinstance(value, list):
        return value
    out = []
    for row in value:
        if isinstance(row, (list, tuple)) and len(row) == 5:
            role, group, headcount, sites, perm = [str(c or "").strip() for c in row]
            notes = "　".join(x for x in (headcount, sites) if x)
            out.append([role, group, perm, notes])
        else:
            out.append(row)
    return out


def coerce_value(spec: Optional[FieldSpec], value: Any, lang: str = "") -> Any:
    """把 AI 回來的值收斂成 `FieldSpec.kind` 承諾的形狀。

    `p3c_roles_nfr.md` 寫著 `roles` 要回 `[[Role, User Group, …]]`，而
    2026-09-14 公司實測收到的不是那個形狀 —— `ui/tab_urd.py` 的
    `row[c]` 當場炸開，User Roles 那一節整個打不開。

    **修的位置是這裡，不是五個消費端。** UI 表格、Markdown、HTML、
    Qt 預覽、DOCX 全都假設 row 是可索引的序列；在那五個地方各補一次
    defensive check，遲早會漏掉一個，而漏掉的那個不拋錯，只會靜默畫歪
    （§4.3 的 `_ev()` / `_norm_source()` 是同一個模式：在 AI 輸出落進
    文件的那一個點收斂型別）。
    """
    kind = spec.kind if spec else "text"
    if kind == "table":
        cols = list(spec.columns or []) if spec else []
        if isinstance(value, dict):
            value = [value]
        elif not isinstance(value, (list, tuple)):
            value = [value] if str(value or "").strip() else []
        rows = [_table_row(r, cols, lang) for r in value if r not in (None, "")]
        return [r for r in rows if any(c.strip() for c in r)]
    if kind == "list":
        if isinstance(value, (str, bytes)):
            one = _cell_text(value, lang).strip()
            return [one] if one else []
        if isinstance(value, dict):
            value = [value]
        elif not isinstance(value, (list, tuple)):
            value = [value] if value not in (None, "") else []
        return [t for t in (_cell_text(x, lang).strip() for x in value) if t]
    if isinstance(value, (list, tuple)):
        # **一段一行，不要用標點串起來。** 這條路徑最常見的來源是 NFR 四欄：
        # 它們的 kind 是 text，而模型回的是三句獨立的敘述。串成一行的話
        # 讀者看到的是一段又長又擠的文字，而且分隔符還得挑一個語言
        # （2026-09-17 在英文 URD 裡看到全角頓號就是這樣來的）。
        # 換行是語言中立的，而且它就是這些內容原本的結構。
        parts = [t for t in (_cell_text(x, lang).strip() for x in value) if t]
        return "\n".join(parts)
    return _cell_text(value, lang)


# --------------------------------------------------------------------------
# AI Analysis 區塊
# --------------------------------------------------------------------------
QUALITY_SUBSCORES = [
    ("coverage", "Coverage", "六大 Section 的必填欄位有訪談佐證的比例"),
    ("specificity", "Specificity", "回答是否具體、可執行"),
    ("quantification", "Quantification", "是否有頻率、人數、工時等量化資訊"),
    ("to_be_clarity", "To-Be Clarity", "期望結果是否明確"),
]

# 本地決定性計算、**不問 AI** 的子項（鐵則 6）。
#
# Coverage 問的是「六大 Section 的必填欄位有沒有訪談佐證」——
# 那是純粹的字典查詢，`completeness.local_coverage()` 一行就算得出來。
# 交給 AI 有三個具體壞處，全部實測得到：
#   1. 同一份逐字稿跑兩次分數會飄，而它就顯示在 `n/n Sections Filled` 旁邊，
#      使用者分不出哪個穩定、哪個會變。
#   2. AI 拿到的是**生成後**的 URD，P3 推導（inferred）填得越多分數越高 ——
#      方向與鐵則 5（source 誠實）相反。
#   3. AI 看不到「只有文件佐證」這件事，會把 SOP 讀來的欄位算成已覆蓋，
#      而 completeness 明確把它們排除在 filled 之外。同一畫面兩套規則。
# 這裡的 key 不會出現在 p4_review.md 的 JSON 結構裡；engine 在
# `_apply_review()` 收到 AI 的值也一律覆寫掉。
LOCAL_SUBSCORES = frozenset({"coverage"})

SEV_HIGH, SEV_MEDIUM, SEV_LOW = "high", "medium", "low"


@dataclass
class Suggestion:
    severity: str = SEV_MEDIUM
    title: str = ""
    detail: str = ""             # 為何重要
    target_section: str = ""     # SectionSpec.key
    target_field: str = ""       # FieldSpec.key（可空）
    # 這則建議在解釋哪一個子項的扣分。QUALITY_SUBSCORES 的 key，可空。
    #
    # 分數不帶出處的話，MiniBar 顯示 68 分、旁邊沒有任何東西解釋那 32 分
    # 扣在哪裡 —— 一個全身都在做「每個結論都能點回出處」的工具，
    # 卻有四個追溯不了的裸數字。刻意複用既有的 Suggestion 而不新增結構：
    # 它已經有 target_section / target_field，接上第三個維度即可。
    target_subscore: str = ""
    # **讓建議可以被執行**（2026-10-14 UI/UX 審查，使用者選擇擴充 P4）。
    # `detail` 講「缺什麼、為何重要」；這兩個講「不補會怎樣」與「要補成
    # 什麼樣子」—— 後者是使用者拿去問人時真正要帶的東西。兩個都是 AI 的
    # 質性產出，**不會被寫進任何 URD 欄位**（沒有「套用建議」：那會讓一段
    # AI 推測掛著原本的來源標籤混進文件裡，鐵則 5）。舊專案檔沒有這兩個鍵，
    # 讀回來是空字串，畫面就不顯示那一段。
    impact: str = ""
    remedy: str = ""
    # **補齊清單的類型**（2026-10-15 使用者：優先修正與追問清單合成一張
    # checklist）。`edit` = 逐字稿裡已經有答案、只是 URD 沒寫好，PM 自己改；
    # `ask` = 要回頭問 Stakeholders 才補得起來，會進匯出的追問表。
    # 空字串是舊專案檔，當成 edit。AI 判斷，使用者可以在畫面上改。
    action: str = ""
    question: str = ""           # action=ask 時，一句可以直接開口問的話
    aspect: str = ""             # 訪談面向（core.aspect 的 key）


ACTION_EDIT, ACTION_ASK = "edit", "ask"


@dataclass
class StrategyItem:
    section: str = ""            # 這一題問到之後會補進哪個 URD Section
    # 訪談面向（業務／流程／權限／串接…）。**畫面與匯出以它為主軸分組**：
    # 會議是照面向問的，同一類問完再換下一類，受訪者的思路才不會被打斷。
    # 值由 core.aspect 收斂，認不出來一律落到 "other"。
    aspect: str = ""
    question: str = ""
    rationale: str = ""
    checked: bool = True
    # "" = AI 建議追問；"user" = 使用者從修正建議「加入追問清單」的補問
    # （2026-10-14）。畫面與追問表都要分得出來 —— 人加的題目不能被說成 AI 建議。
    # 2026-10-15 之後不再產生 "user"：「加入追問清單」改成直接把那則建議的
    # 類型改成 ask。舊專案檔讀回來時由 `Analysis.migrate()` 併回那則建議。
    origin: str = ""
    # 補齊清單的三個維度（2026-10-15）。舊專案檔沒有：重要性當 medium、
    # 對應評分當「其他」，類型永遠是 ask（它本來就是要問人的題目），
    # 但使用者可以在畫面上改成 edit。
    severity: str = ""
    target_subscore: str = ""
    action: str = ""


@dataclass
class CustomQuestion:
    """使用者在補齊清單裡**自己加的**追問題目（2026-11-06）。

    HR 知道很多 AI 不知道的事（上次會議沒講完的點、主管在意的事），這些題目
    要能跟 AI 的題目一起帶進會議、一起回填。三條規則：

    * **不放進 `Analysis`**：重跑 AI 分析會整個換掉 `doc.analysis`
      （`ai/engine.py`），放在那裡的話使用者寫的題目會不聲不響地消失。
    * **不是 URD 內容、不進提示詞**：它只會出現在補齊清單與匯出的追問表上。
      答案回填之後跟其他答案一樣走 P1 擷取與本地引文驗證 —— 題目是誰寫的
      不影響答案的追溯。
    * **Q-ID 一律排在 AI 題目後面**（`checklist._assign_qids`），依加入的
      順序。插在中間的話，已經匯出的追問表題號會整串錯位，回填時答案就
      對到別的欄位，而那不會拋錯。
    """
    id: str = ""                 # 穩定的鍵（勾選狀態靠它），不是 Q-ID
    question: str = ""
    aspect: str = ""             # core.aspect 的 key，空的當「其他」
    severity: str = "medium"
    section: str = ""            # SectionSpec.key，選填（「前往」與追問表的「會補進」）
    created_at: str = ""

    @staticmethod
    def from_dict(d: dict) -> "CustomQuestion":
        keys = {f for f in CustomQuestion.__dataclass_fields__}
        return CustomQuestion(**{k: str(v or "") for k, v in (d or {}).items() if k in keys})


@dataclass
class Analysis:
    subscores: Dict[str, int] = field(default_factory=dict)   # 0-100
    summary: str = ""
    suggestions: List[Suggestion] = field(default_factory=list)
    strategy: List[StrategyItem] = field(default_factory=list)

    def migrate(self):
        """舊版「加入追問清單」留下的補問（`origin == "user"`）：它其實就是那則
        修正建議本身。現在同一件事只出現一次 —— 把那則建議改成 ask、補問拿掉。
        對不到原建議的補問照樣留著（當成一題 ask）。"""
        titles = {s.title: s for s in self.suggestions}
        keep = []
        for st in self.strategy:
            src = titles.get(st.question) if st.origin == "user" else None
            if src is not None:
                src.action = ACTION_ASK
                src.question = src.question or st.question
            else:
                keep.append(st)
        self.strategy = keep
        return self

    @property
    def total(self) -> int:
        if not self.subscores:
            return 0
        vals = [self.subscores.get(k, 0) for k, _, _ in QUALITY_SUBSCORES]
        return int(round(sum(vals) / max(1, len(vals))))


# --------------------------------------------------------------------------
# 文件
# --------------------------------------------------------------------------
@dataclass
class Meta:
    urd_id: str = ""
    title: str = ""
    requestor_name: str = ""
    # 官方 template 的 Basic Information 只有 Requestor Name / Department /
    # Date of Request。2026-09-17 使用者要求拿掉 `location`（廠區）——
    # 它不在 template 裡，而「哪個部門開的需求」才是 IT 收到單子之後分派的鍵。
    #
    # **舊 `.urdproj` 裡還有 `location` 這個 key，一定要過濾掉**：
    # `Meta(**d)` 對 dataclass 不認得的 key 會直接丟
    # `TypeError: unexpected keyword argument`，也就是每一份既有的專案檔
    # 都會打不開。見 `Meta.from_dict()`。
    department: str = ""
    date: str = ""
    transcript_file: str = ""
    # **沒有 `version` 欄位，這是刻意的。**
    #
    # 曾經有過（`0.1`、跟著訪談輪次走的 `0.2`…），2026-09-18 使用者拿掉：
    # 「一個需求只需要一個 URD，不管匯入幾份逐字稿」。一份文件重跑幾次、
    # 補幾輪訪談，產出的都還是**同一份** URD——不是 URD 的第二個版本。
    # 「這一輪補了什麼」該問 `doc.sources`（每份輸入各自的 round_no），
    # 不該假裝整份文件有一個遞增的版本號；官方 template 也沒有這一欄
    # （見 `docs/公司URD_Template.md`）。
    #
    # 舊的 `.urdproj` 裡可能還帶著 `version` 這個 key，`Meta.from_dict()`
    # 本來就只收 dataclass 認得的欄位，所以那些檔案照樣打得開，值直接丟掉。
    #
    # 這個工具產出的永遠是草稿，所以它是常數而不是狀態。留著是因為它對
    # 讀者有意義（「這不是定稿」），不是因為有人會去改它。
    status: str = "Draft"
    output_lang: str = "zh-TW"      # URD 內文語言，見 core/lang.py
    source_lang: str = ""           # 逐字稿偵測到的語言，僅供顯示與參數選擇

    def __post_init__(self):
        if not self.urd_id:
            self.urd_id = "URD-" + uuid.uuid4().hex[:8].upper()
        if not self.date:
            self.date = date.today().isoformat()

    @staticmethod
    def from_dict(d: dict) -> "Meta":
        """**只收 Meta 認得的 key。**

        `Meta(**d)` 對 dataclass 不認得的 key 會丟 `TypeError`，所以任何
        欄位的刪除都會讓既有的 `.urdproj` 全部打不開 —— 2026-09-17 拿掉
        `location` 時當場踩到。舊檔多帶幾個鍵是正常的（欄位會來會去），
        載入端本來就該寬容。
        """
        names = {f.name for f in dataclass_fields(Meta)}
        return Meta(**{k: v for k, v in (d or {}).items() if k in names})


@dataclass
class URDDocument:
    meta: Meta = field(default_factory=Meta)
    fields: Dict[str, Field] = field(default_factory=dict)
    requirements: List[Requirement] = field(default_factory=list)
    analysis: Analysis = field(default_factory=Analysis)
    # 人工補充，與 AI 產出分離。**不計入完整度統計** —— 那些數字量的是
    # 「AI 產出的品質」，把人工補的算進去會讓分數失去意義。
    notes: List[Note] = field(default_factory=list)
    # 這一次分析用到的所有輸入。空的代表舊專案檔（只有逐字稿）。
    sources: List[Source] = field(default_factory=list)
    # 這份文件的其他語言視圖。key 是語言代碼（"en"）。
    # **canonical 永遠是上面那些欄位本身**，這裡只是它的譯文（見 core/translate.py）。
    translations: Dict[str, "Translation"] = field(default_factory=dict)
    # Revert 用的 AI 原版快照（2026-10-14 使用者要求：URD 也要能退回 AI 版本）。
    # 鍵是 "field:<key>" / "req:<REQ-ID>"，**第一次開始編輯時**記下（那時候內容
    # 還是 AI 的）。存進 .urdproj，但**不進 JSON 匯出**（`to_json()`）—— 收到
    # 文件的人不需要、也不該看到 AI 被改掉之前寫了什麼。
    originals: Dict[str, dict] = field(default_factory=dict)
    # 使用者自己加的追問題目（見 `CustomQuestion`）。跟 `analysis` 平行、不在它
    # 裡面，重跑分析才不會被清掉。不進 JSON 匯出（`to_json()`）—— 那是 URD。
    custom_questions: List[CustomQuestion] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    # -- 建構 ------------------------------------------------------------
    @staticmethod
    def blank(meta: Optional[Meta] = None) -> "URDDocument":
        doc = URDDocument(meta=meta or Meta())
        for spec in ALL_FIELD_SPECS:
            doc.fields[spec.key] = Field(value=default_value(spec))
        return doc

    def field(self, key: str) -> Field:
        if key not in self.fields:
            spec = FIELD_SPEC_BY_KEY.get(key)
            self.fields[key] = Field(value=default_value(spec) if spec else "")
        return self.fields[key]

    def requirement(self, rid: str) -> Optional[Requirement]:
        return next((r for r in self.requirements if r.id == rid), None)

    # -- 人工補充 --------------------------------------------------------
    def notes_for(self, target: str) -> List[Note]:
        return [nt for nt in self.notes if nt.target == target]

    def add_note(self, target: str, text: str, author: str = "",
                 title: str = "") -> Note:
        note = Note(target=target, title=title, text=text, author=author,
                    created_at=_now_iso())
        self.notes.append(note)
        return note

    def remove_note(self, note: Note) -> bool:
        try:
            self.notes.remove(note)
            return True
        except ValueError:
            return False

    def note_count(self, target: str) -> int:
        """只算有內容的。剛按下「新增補充」但還沒打字的那一筆不該計入，
        否則清單上會出現「1 則補充」卻點不到東西。"""
        return len([nt for nt in self.notes_for(target) if not nt.is_empty()])

    def prune_empty_notes(self) -> int:
        """移除完全沒有內容的補充，回傳移除筆數。

        判準走 `Note.is_empty()`（標題與內容都空才算空）—— 只看 `text`
        會把「只打了標題、內容還沒寫」的那一筆整個刪掉。
        """
        before = len(self.notes)
        self.notes = [nt for nt in self.notes if not nt.is_empty()]
        return before - len(self.notes)

    # -- 來源 ------------------------------------------------------------
    def source(self, sid: str) -> Optional[Source]:
        return next((s for s in self.sources if s.id == sid), None)

    def has_interview(self) -> bool:
        """有沒有訪談逐字稿。沒有的話產出必須降級為「草稿 + 訪談大綱」（§11.6）。"""
        if not self.sources:
            return True          # 舊專案檔一定是逐字稿產的
        return any(s.is_interview for s in self.sources)

    def evidence_kinds(self, items: List[Evidence]) -> set:
        """這組佐證來自哪些種類的來源。

        找不到來源時的退路分兩種，**不能混為一談**：

        * `sources` 是空的 —— 舊的 `.urdproj`，那時候只有逐字稿一種輸入，
          當成 interview 是對的。
        * `sources` 有值但對不到 —— 那是一個不存在的來源 id。這種情況
          **絕對不能當成 interview**：那等於宣稱「有人確認過」，
          而在只有文件的執行裡，任何 `T1` 佐證本來就不可能是真的。
          往「需要確認」那一側靠，是這裡唯一安全的方向。
        """
        fallback = SRC_KIND_INTERVIEW if not self.sources else SRC_KIND_DOCUMENT
        out = set()
        for ev in items or []:
            sc = self.source(resolve_source(ev.source_id, ev.line_ref))
            out.add(sc.kind if sc else fallback)
        return out

    def is_document_only(self, items: List[Evidence]) -> bool:
        """佐證全部來自文件 —— 需要標「未經訪談確認」。

        空的佐證不算：那是 inferred / missing，已經有自己的標示了。
        """
        kinds = self.evidence_kinds(items)
        return bool(kinds) and kinds == {SRC_KIND_DOCUMENT}

    def next_requirement_id(self) -> str:
        n = 1
        used = {r.id for r in self.requirements}
        while "REQ-%02d" % n in used:
            n += 1
        return "REQ-%02d" % n

    # -- 序列化 ----------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "meta": asdict(self.meta),
            "fields": {k: asdict(v) for k, v in self.fields.items()},
            "requirements": [asdict(r) for r in self.requirements],
            "analysis": asdict(self.analysis),
            "notes": [asdict(nt) for nt in self.notes],
            "sources": [asdict(sc) for sc in self.sources],
            "translations": {k: asdict(t) for k, t in self.translations.items()},
            **({"originals": copy.deepcopy(self.originals)} if self.originals else {}),
            **({"custom_questions": [asdict(q) for q in self.custom_questions]}
               if self.custom_questions else {}),
        }

    # -- 自訂追問題目 ------------------------------------------------------
    def add_custom_question(self, question: str, aspect: str = "",
                            severity: str = "medium", section: str = "") -> CustomQuestion:
        """加一題。`id` 用流水號：刪掉的號碼不回收，勾選狀態才不會被新題目繼承。"""
        used = {q.id for q in self.custom_questions}
        n = len(self.custom_questions) + 1
        while "u%d" % n in used:
            n += 1
        q = CustomQuestion(id="u%d" % n, question=" ".join(str(question).split()),
                           aspect=aspect or "", severity=severity or "medium",
                           section=section or "",
                           created_at=datetime.now().isoformat(timespec="seconds"))
        self.custom_questions.append(q)
        return q

    def remove_custom_question(self, qid: str) -> bool:
        before = len(self.custom_questions)
        self.custom_questions = [q for q in self.custom_questions if q.id != qid]
        return len(self.custom_questions) != before

    # -- Revert：退回 AI 的版本 ---------------------------------------------
    # 需求可以被改的屬性（清單上的日期／優先級，加上細節卡片的全部）。
    REQ_REVERTIBLE = ("item", "description", "priority", "priority_rank",
                      "expected_completion_date", "scenario_description", "roles",
                      "preconditions", "main_flow", "exception_flow",
                      "acceptance_criteria", "data_fields", "dependencies",
                      "flow_mermaid", "source", "status")

    def _target(self, key: str):
        kind, _, ident = key.partition(":")
        if kind == "field":
            return self.fields.get(ident)
        if kind == "req":
            return self.requirement(ident)
        return None

    def _snap(self, key: str) -> Optional[dict]:
        obj = self._target(key)
        if obj is None:
            return None
        if key.startswith("field:"):
            return {"value": copy.deepcopy(obj.value), "source": obj.source,
                    "status": obj.status}
        return {a: copy.deepcopy(getattr(obj, a)) for a in self.REQ_REVERTIBLE}

    def remember(self, key: str):
        """要開始改之前呼叫。**只在內容還是 AI 的時候記**：已經是 Edited 的
        （這個功能上線前就被改過的舊檔）不記 —— 那時候記下來的是人寫的字，
        按 Revert 卻說「回到 AI 的版本」就是在說謊。"""
        if key in self.originals:
            return
        obj = self._target(key)
        if obj is None or obj.status == ST_EDITED:
            return
        snap = self._snap(key)
        if snap is not None:
            self.originals[key] = snap

    def is_changed(self, key: str) -> bool:
        """內容（不含狀態）跟 AI 版本不一樣嗎。"""
        orig = self.originals.get(key)
        cur = self._snap(key)
        if orig is None or cur is None:
            return False
        strip = lambda d: {k: v for k, v in d.items() if k != "status"}   # noqa: E731
        return strip(orig) != strip(cur)

    def can_revert(self, key: str) -> bool:
        return self.is_changed(key)

    def settle(self, key: str):
        """編輯結束、或內容被改回跟 AI 一模一樣時呼叫：沒有差別就把狀態還原、
        丟掉快照。**Edited 由內容決定**，跟 Intake Form 同一條規則。"""
        if key in self.originals and not self.is_changed(key):
            self.revert(key, force=True)

    def revert(self, key: str, force: bool = False) -> bool:
        """把一欄／一條需求退回 AI 的版本，連同來源標籤與狀態。"""
        if not force and not self.can_revert(key):
            return False
        orig = self.originals.pop(key, None)
        obj = self._target(key)
        if orig is None or obj is None:
            return False
        for a, v in orig.items():
            setattr(obj, a, copy.deepcopy(v))
        return True

    @staticmethod
    def from_dict(d: dict) -> "URDDocument":
        doc = URDDocument.blank(Meta.from_dict(d.get("meta", {})))
        for k, v in (d.get("fields") or {}).items():
            if k in REMOVED_FIELDS:
                continue
            f = Field.from_dict(v)
            if k == "roles":
                f.value = _migrate_roles(f.value)
            # 載入時也收斂一次形狀。這一行不是多餘的防呆：2026-09-14 之前
            # 存下來的 `.urdproj` 裡已經有不合約的值（AI 回什麼就存什麼），
            # 只修 engine 的話那些舊檔一打開還是會在 `row[c]` 炸開。
            f.value = coerce_value(FIELD_SPEC_BY_KEY.get(k), f.value,
                                   doc.meta.output_lang)
            doc.fields[k] = f
        doc.requirements = [Requirement.from_dict(r) for r in d.get("requirements", [])]
        doc.notes = [nt for nt in (Note.from_dict(x) for x in (d.get("notes") or []))
                     if nt.target not in REMOVED_FIELDS + REMOVED_SECTIONS]
        doc.sources = [Source.from_dict(sc) for sc in (d.get("sources") or [])]
        # 舊專案檔沒有這個鍵，讀回來就是空 dict，行為完全不變。
        doc.translations = {str(k): Translation.from_dict(v)
                            for k, v in (d.get("translations") or {}).items()
                            if isinstance(v, dict)}
        # 舊專案檔沒有 priority_rank，載入時就地補算。不補的話排序會全部塌成 0，
        # 而且不會報錯 —— 正是最難查的那種失效。
        try:
            from . import priority as _pri
            for r in doc.requirements:
                if not r.priority_rank:
                    r.priority, r.priority_rank = _pri.normalize(r.priority)
        except Exception:                                 # noqa: BLE001
            pass
        a = d.get("analysis") or {}
        doc.analysis = Analysis(
            subscores=a.get("subscores", {}),
            summary=a.get("summary", ""),
            suggestions=[Suggestion(**s) for s in a.get("suggestions", [])],
            strategy=[StrategyItem(**s) for s in a.get("strategy", [])],
        ).migrate()
        doc.originals = {str(k): dict(v) for k, v in (d.get("originals") or {}).items()
                         if isinstance(v, dict)}
        doc.custom_questions = [q for q in (CustomQuestion.from_dict(x)
                                            for x in (d.get("custom_questions") or [])
                                            if isinstance(x, dict))
                                if q.question.strip()]
        doc.schema_version = d.get("schema_version", SCHEMA_VERSION)
        return doc

    def to_json(self, indent: int = 2) -> str:
        """JSON **匯出**。不帶 Revert 快照（見 `originals` 的說明）。"""
        d = self.to_dict()
        d.pop("originals", None)
        d.pop("custom_questions", None)
        return json.dumps(d, ensure_ascii=False, indent=indent)
