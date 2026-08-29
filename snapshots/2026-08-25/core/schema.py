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

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1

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

PRIORITIES = ["Must Have", "Should Have", "Nice to Have"]
PERMISSIONS = ["View", "Edit", "Approve", "Admin"]

LOCATIONS = [
    "HQ (Hsinchu)",
    "USA (AZ)",
    "Japan (JASM)",
    "Germany (ESMC)",
    "China (NJ)",
]


# --------------------------------------------------------------------------
# 值物件
# --------------------------------------------------------------------------
@dataclass
class Evidence:
    """單一逐字稿佐證。line_ref 對應 TranscriptDoc 的行編號（如 L0142）。

    verified 由 core/evidence.py 在本地比對後寫入，不是 AI 自述。
    False 代表引文無法對回逐字稿原文，UI 與匯出都必須標示出來。
    """
    line_ref: str = ""
    speaker: str = ""
    quote: str = ""
    verified: bool = True

    @staticmethod
    def from_dict(d: dict) -> "Evidence":
        return Evidence(
            line_ref=str(d.get("line_ref", "")),
            speaker=str(d.get("speaker", "")),
            quote=str(d.get("quote", "")),
            verified=bool(d.get("verified", True)),
        )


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
class Requirement:
    """Requirement List 與 Requirement Detail 共用同一份資料，避免兩處不同步。"""
    id: str = ""
    # --- Requirement List 欄位 ---
    item: str = ""
    description: str = ""            # User Story / Scenario 一句話
    priority: str = "Should Have"
    expected_completion_date: str = ""   # 逐字稿通常沒有 -> 預設留空由人工填
    # --- Requirement Detail 欄位 ---
    scenario_description: str = ""   # 完整段落（3-6 句），供下游 AI 產 PRD
    actors: List[str] = field(default_factory=list)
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
        subtitle="專案背景、目的與可衡量的商業目標",
        fields=[
            FieldSpec("background", "Background", "text", rows=6,
                      hint="為什麼會有這個需求？現在的處境是什麼？"),
            FieldSpec("purpose_objective", "Purpose / Business Objective", "text", rows=5,
                      hint="這個專案要達成什麼商業目標"),
            FieldSpec("business_kpi", "Business KPI", "table", optional=True,
                      columns=["Metric", "Baseline", "Target"],
                      hint="可量化的成功指標；逐字稿沒提到就留空"),
        ],
    ),
    SectionSpec(
        key="overview", title="Overview",
        subtitle="在進入細節之前，先描述現況與期望的業務流程",
        fields=[
            FieldSpec("as_is_narrative", "As-Is — Current Flow", "text", rows=7,
                      hint="目前實際怎麼做，包含繞道與人工作業"),
            FieldSpec("as_is_flow", "As-Is Flow Diagram", "mermaid", optional=True,
                      hint="Mermaid flowchart 語法"),
            FieldSpec("to_be_narrative", "To-Be — Desired Flow", "text", rows=7,
                      hint="導入後期望的流程樣貌"),
            FieldSpec("to_be_flow", "To-Be Flow Diagram", "mermaid", optional=True),
            FieldSpec("gap_summary", "Gap Summary", "text", rows=4,
                      hint="As-Is 與 To-Be 之間的關鍵落差"),
        ],
    ),
    SectionSpec(
        key="req_list", title="Requirement List",
        subtitle="需求總表；點擊任一列可跳至 Requirement Detail",
        kind="requirement_list",
    ),
    SectionSpec(
        key="req_detail", title="Requirement Detail",
        subtitle="每條需求的完整情境描述、流程與驗收標準",
        kind="requirement_detail",
    ),
    SectionSpec(
        key="roles_scope", title="User Roles & Scope",
        subtitle="使用者族群、角色與權限層級，以及本次範圍界線",
        fields=[
            FieldSpec("roles", "User Roles", "table",
                      columns=["Role", "User Group", "Headcount", "Sites", "Permission"]),
            FieldSpec("in_scope", "In Scope", "list"),
            FieldSpec("out_of_scope", "Out of Scope", "list",
                      hint="明確寫出不做什麼，可避免下游 PRD 擴張"),
        ],
    ),
    SectionSpec(
        key="nfr", title="Non-Functional Requirements",
        subtitle="使用者可能在意的其他面向",
        fields=[
            FieldSpec("nfr_access", "Access", "text", rows=4),
            FieldSpec("nfr_security", "Security / Compliance", "text", rows=4),
            FieldSpec("nfr_performance", "Performance", "text", rows=4),
            FieldSpec("nfr_availability", "Availability", "text", rows=4),
        ],
    ),
    SectionSpec(
        key="appendix", title="Appendix", optional=True,
        subtitle="待確認事項與假設；下游 AI 產 PRD 時據此避免把推測當事實",
        fields=[
            FieldSpec("open_questions", "Open Questions", "list",
                      hint="逐字稿沒問到、但下一步必須釐清的問題"),
            FieldSpec("assumptions", "Assumptions", "list"),
            FieldSpec("glossary", "Glossary", "table", optional=True,
                      columns=["Term", "Definition"]),
        ],
    ),
]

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
# AI Analysis 區塊
# --------------------------------------------------------------------------
QUALITY_SUBSCORES = [
    ("coverage", "Coverage", "六大 Section 是否都問到"),
    ("specificity", "Specificity", "回答是否具體、可執行"),
    ("quantification", "Quantification", "是否有頻率、人數、工時等量化資訊"),
    ("to_be_clarity", "To-Be Clarity", "期望結果是否明確"),
]

SEV_HIGH, SEV_MEDIUM, SEV_LOW = "high", "medium", "low"


@dataclass
class Suggestion:
    severity: str = SEV_MEDIUM
    title: str = ""
    detail: str = ""             # 為何重要
    target_section: str = ""     # SectionSpec.key
    target_field: str = ""       # FieldSpec.key（可空）


@dataclass
class StrategyItem:
    section: str = ""            # 依 URD section 分組
    question: str = ""
    rationale: str = ""
    checked: bool = True


@dataclass
class Analysis:
    subscores: Dict[str, int] = field(default_factory=dict)   # 0-100
    summary: str = ""
    suggestions: List[Suggestion] = field(default_factory=list)
    strategy: List[StrategyItem] = field(default_factory=list)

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
    location: str = ""
    date: str = ""
    transcript_file: str = ""
    version: str = "0.1"
    status: str = "Draft"
    output_lang: str = "zh-TW"      # URD 內文語言，見 core/lang.py
    source_lang: str = ""           # 逐字稿偵測到的語言，僅供顯示與參數選擇

    def __post_init__(self):
        if not self.urd_id:
            self.urd_id = "URD-" + uuid.uuid4().hex[:8].upper()
        if not self.date:
            self.date = date.today().isoformat()


@dataclass
class URDDocument:
    meta: Meta = field(default_factory=Meta)
    fields: Dict[str, Field] = field(default_factory=dict)
    requirements: List[Requirement] = field(default_factory=list)
    analysis: Analysis = field(default_factory=Analysis)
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
        }

    @staticmethod
    def from_dict(d: dict) -> "URDDocument":
        doc = URDDocument.blank(Meta(**d.get("meta", {})))
        for k, v in (d.get("fields") or {}).items():
            doc.fields[k] = Field.from_dict(v)
        doc.requirements = [Requirement.from_dict(r) for r in d.get("requirements", [])]
        a = d.get("analysis") or {}
        doc.analysis = Analysis(
            subscores=a.get("subscores", {}),
            summary=a.get("summary", ""),
            suggestions=[Suggestion(**s) for s in a.get("suggestions", [])],
            strategy=[StrategyItem(**s) for s in a.get("strategy", [])],
        )
        doc.schema_version = d.get("schema_version", SCHEMA_VERSION)
        return doc

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)
