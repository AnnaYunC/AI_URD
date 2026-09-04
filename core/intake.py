"""Intake Form — War Room Team 送 IT 之前的初步需求單。

刻意跟 `URDDocument` 分開，不是 URD 的一個章節、也不是 Upload 頁的一個勾選項：

1. 五個欄位全部是人工選填/手寫，沒有逐字稿、沒有可驗證的 evidence——硬塞進
   `URDDocument` 會把 source/confidence/evidence 追溯模型（鐵則 5）弄髒，
   一份文件裡有的欄位可追溯、有的欄位純粹是選單勾出來的，使用者分不清楚。
2. 一張 Intake Form 到 IT 手上，結果可能是「不用做」「先做一部分」「拆成
   兩個 URD」——不是 1:1 對應到一份 URD，綁在同一份資料結構裡以後很難拆。
3. 符合鐵則 13「一份文件 = 一次執行 = 一組自足的紀錄」：Intake Form 自己
   也該是獨立的一次執行，不是 URD 的前置欄位。

跟 URD 之間有兩條**各自單向**的橋樑，方向不同、性質也不同：

- `build_urd_seed()`：Intake Form -> URD 草稿。使用者手填的內容轉成
  「人工輸入、未經訪談確認」的 URD 背景資料（複用 §11.5 附件已有的
  `Source(kind=document)` 機制），**不自動長成需求**——跟「SOP 不得
  產出 pain_points」是同一條鐵則：Intake Form 也是人寫的，不是訪談
  逐字稿。
- `intake_from_urd()`：URD 分析完成 -> Intake Form 摘要（2026-09-04
  新增）。**純本地映射，不呼叫 AI**——P1–P3 已經把 Background、Business
  KPI、Gap Summary 這類內容擷取出來、帶著 evidence 了，沒有理由讓 AI
  針對同一份逐字稿再猜一次（鐵則 6）。但**不是每一格都填得出來**：
  `scope`（組織/地理範圍）目前沒有任何 URD 欄位問到，刻意留空、不用
  關鍵字瞎猜，要填得出來得先改 P1/P3 的提示詞，是另一件事。細節見函式
  自己的 docstring。

兩條橋樑不會互相牴觸：前者是「還沒有逐字稿，先用人工敘述起個頭」，
後者是「逐字稿分析都做完了，順便投影一份精簡摘要給不需要完整 URD 的人」，
服務的是兩種不同情境，只是剛好共用同一個資料形狀。

入口是任務導向，不是身分導向：不問「你是不是 War Room Team」，
只問「這次要開 URD 還是 Intake Form」（見 ui/w_upload.py 的切換）。
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import List, Optional

from .project import resource_path, safe_filename, unique_path, user_config_dir, workspace_dir
from .schema import (Evidence, Meta, SRC_EXTRACTED, SRC_KIND_DOCUMENT, Source,
                     URDDocument)

INTAKE_EXT = ".intakeform"

# 字數上限是**建議值，不阻擋輸入**——跟 Background 原本「建議 1-3 點」
# 同一個原則：War Room Team 趕著送單時，硬性擋字數只會逼他們刪掉還沒
# 想清楚要不要留的內容。UI 用它畫即時字數提示（超過變琥珀色），
# 常數集中在這裡，UI 與（未來若要加的）匯出前檢查才不會各自寫一份數字。
BACKGROUND_BULLET_LIMIT = 200      # 一點大約是 2-3 句話，足夠交代脈絡
KPI_POINT_LIMIT = 80               # 一條 KPI 是「指標＋基準＋目標」一句話，
                                    # 80 字逼近「教育訓練完成率從 60% 提升至
                                    # 90%」這種長度，太長通常代表夾帶了敘述
KPI_POINT_COUNT = 3                # 「約列三點」——固定三格，不是一份清單


@dataclass
class IntakeMeta:
    intake_id: str = ""
    title: str = ""
    requestor_name: str = ""
    # 預設值是團隊名稱，**不是身分閘門**：純粹的可編輯文字，方便非 War Room
    # Team 的人拿同一張表格用時直接改掉，不需要因為「不是那個身分」而卻步。
    team: str = "War Room Team"
    date: str = ""

    def __post_init__(self):
        if not self.intake_id:
            self.intake_id = "IF-" + uuid.uuid4().hex[:8].upper()
        if not self.date:
            self.date = date.today().isoformat()


@dataclass
class IntakeForm:
    meta: IntakeMeta = field(default_factory=IntakeMeta)
    background: List[str] = field(default_factory=list)      # 1~3 點，各自一句
    scope: List[str] = field(default_factory=list)            # 勾選 + Others 自填
    pain_points: List[str] = field(default_factory=list)      # 勾選 + Others 自填
    # 固定三格，不是一份清單——「約列三點」，每格各自一條 KPI 敘述。
    benefit_kpi: List[str] = field(default_factory=list)
    # System Wish Date 拆成四個具體問題，而不是一個日期欄位：
    # HRIS Integration / Life Cycle Implementation 本來就常用「Q4 2026」
    # 「Jan 2027」這種季度／月份寫法，QDateEdit 逼你選一個不存在的確切日期；
    # Priority 與 Approving Manager 則根本不是日期，硬塞進同一欄只會讓
    # IT 收到單子時要自己再拆一次。
    wish_hris_integration: str = ""
    wish_lifecycle_implementation: str = ""
    wish_priority: str = ""            # "High" | "Medium" | "Low"
    approving_manager: str = ""
    schema_version: int = 2

    @staticmethod
    def blank() -> "IntakeForm":
        return IntakeForm()

    def is_empty(self) -> bool:
        return not (self.background or self.scope or self.pain_points
                    or self.benefit_kpi
                    or self.wish_hris_integration.strip()
                    or self.wish_lifecycle_implementation.strip()
                    or self.wish_priority.strip()
                    or self.approving_manager.strip())

    # -- 序列化 ------------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "kind": "urd_studio_intake",
            "schema_version": self.schema_version,
            "meta": asdict(self.meta),
            "background": list(self.background),
            "scope": list(self.scope),
            "pain_points": list(self.pain_points),
            "benefit_kpi": list(self.benefit_kpi),
            "wish_hris_integration": self.wish_hris_integration,
            "wish_lifecycle_implementation": self.wish_lifecycle_implementation,
            "wish_priority": self.wish_priority,
            "approving_manager": self.approving_manager,
        }

    @staticmethod
    def from_dict(d: dict) -> "IntakeForm":
        meta_d = dict(d.get("meta") or {})
        # 舊格式若混進未知欄位，濾掉再建構，避免 dataclass 因多餘 kwargs 炸掉。
        known = {"intake_id", "title", "requestor_name", "team", "date"}
        meta = IntakeMeta(**{k: v for k, v in meta_d.items() if k in known})
        # schema_version 1 的 benefit_kpi 是單一字串、wish_date 是單一日期——
        # 兩者都沒有乾淨的欄位對欄位映射，舊值直接放棄不搬（這一批專案檔
        # 只存在於這次開發過程中，還沒有真的交給 War Room Team 用過）。
        kpi_raw = d.get("benefit_kpi", [])
        if isinstance(kpi_raw, str):
            kpi = [kpi_raw] if kpi_raw.strip() else []
        else:
            kpi = [str(x) for x in kpi_raw if str(x).strip()]
        return IntakeForm(
            meta=meta,
            background=[str(x) for x in d.get("background", []) if str(x).strip()],
            scope=[str(x) for x in d.get("scope", []) if str(x).strip()],
            pain_points=[str(x) for x in d.get("pain_points", []) if str(x).strip()],
            benefit_kpi=kpi,
            wish_hris_integration=str(d.get("wish_hris_integration", "")),
            wish_lifecycle_implementation=str(d.get("wish_lifecycle_implementation", "")),
            wish_priority=str(d.get("wish_priority", "")),
            approving_manager=str(d.get("approving_manager", "")),
            schema_version=int(d.get("schema_version", 1)),
        )

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


# --------------------------------------------------------------------------
# 檔案 I/O —— 獨立的副檔名，不共用 .urdproj，避免兩種文件被使用者或
# 「開啟」對話框搞混（它們的資料結構完全不相容）。
# --------------------------------------------------------------------------
def default_filename(form: IntakeForm) -> str:
    """`Intake_20260903_Offer核准流程數位化.intakeform`。命名邏輯對齊
    `Project.default_filename()`：日期在前方便排序，標題在後方便肉眼辨識。
    """
    digits = "".join(ch for ch in str(form.meta.date or "") if ch.isdigit())[:8]
    if len(digits) != 8:
        digits = date.today().strftime("%Y%m%d")
    name = safe_filename(form.meta.title) or safe_filename(form.meta.intake_id) or "Untitled"
    return "Intake_%s_%s%s" % (digits, name, INTAKE_EXT)


def save(form: IntakeForm, path: Optional[str] = None) -> str:
    path = path or unique_path(os.path.join(workspace_dir(), default_filename(form)))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(form.to_dict(), f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def load(path: str) -> IntakeForm:
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    return IntakeForm.from_dict(d)


# --------------------------------------------------------------------------
# 選項詞彙表 —— 比照 core/priority.py 的兩層疊加（隨程式散佈的預設 ->
# 個人覆寫），但不需要 rank/alias：Scope 與 Pain-Point 是複選，不是排序值。
# --------------------------------------------------------------------------
DEFAULT_SCOPE = ["All TSMC (Global)", "Region", "Taiwan", "All HR", "Org Requirement"]
DEFAULT_PAIN_POINTS = ["Unintegrated System", "Manual Work", "Manual Report",
                       "New Regulations / Policies"]


def _load_options(filename: str, fallback: List[str]) -> List[str]:
    for base in (resource_path("config", filename), os.path.join(user_config_dir(), filename)):
        if not os.path.exists(base):
            continue
        try:
            with open(base, "r", encoding="utf-8") as f:
                data = json.load(f)
            opts = [str(o).strip() for o in data.get("options", []) if str(o).strip()]
            if opts:
                return opts
        except (OSError, ValueError):
            continue
    return list(fallback)


def scope_options() -> List[str]:
    return _load_options("intake_scope.json", DEFAULT_SCOPE)


def pain_point_options() -> List[str]:
    return _load_options("intake_pain_point.json", DEFAULT_PAIN_POINTS)


# --------------------------------------------------------------------------
# 唯一的橋樑：Intake Form -> URD 草稿（單向，不自動長成需求）
# --------------------------------------------------------------------------
def build_urd_seed(form: IntakeForm) -> URDDocument:
    """把 Intake Form 轉成一份 URD 草稿。

    複用 §11.5 附件已有的 `Source(kind=document)` 機制：Intake Form 本身
    當成一份「文件來源」（IF1），填進去的欄位一律標「未經訪談確認」、
    不計入完整度——這正是這個工具面對「沒有訪談、只有人工敘述」時
    該有的降級行為（§11.6），Intake Form 只是把它換了一個入口而已。

    **不產生任何 Requirement。** War Room Team 填的是「這是什麼問題」，
    不是「系統要長什麼樣」；讓它自動長成需求會複製附件功能踩過的同一個坑
    （§11.5：SOP 告訴你現況，不告訴你要改成什麼）。
    """
    meta = Meta(title=form.meta.title, requestor_name=form.meta.requestor_name)
    doc = URDDocument.blank(meta)
    src_title = "Intake Form"
    if form.meta.title.strip():
        src_title += "：" + form.meta.title.strip()
    doc.sources = [Source(id="IF1", kind=SRC_KIND_DOCUMENT, title=src_title)]

    def _fill_text(key: str, text: str):
        text = (text or "").strip()
        if not text:
            return
        f = doc.field(key)
        f.value = text
        f.source = SRC_EXTRACTED
        f.confidence = "medium"
        f.evidence = [Evidence(source_id="IF1", quote=text, verified=True)]

    def _fill_list(key: str, items: List[str]):
        items = [str(x).strip() for x in items if str(x).strip()]
        if not items:
            return
        f = doc.field(key)
        f.value = list(items)
        f.source = SRC_EXTRACTED
        f.confidence = "medium"
        f.evidence = [Evidence(source_id="IF1", quote="、".join(items), verified=True)]

    if form.background:
        _fill_text("background", "\n".join("- " + b.strip() for b in form.background if b.strip()))
    if form.benefit_kpi:
        _fill_text("purpose_objective",
                   "\n".join("- " + k.strip() for k in form.benefit_kpi if k.strip()))
    if form.pain_points:
        _fill_text("gap_summary", "已知痛點（來自 Intake Form）：" + "、".join(form.pain_points))
    _fill_list("in_scope", form.scope)

    note_lines = ["本 URD 由 Intake Form %s 建立（%s）。" % (form.meta.intake_id, form.meta.date),
                 "Background、Scope、Pain-Point、Benefit(KPI) 等欄位是 War Room Team "
                 "填單時的人工敘述，尚未經訪談逐字稿確認。"]
    doc.add_note("background", "\n".join(note_lines), title="Intake Form 來源")

    wish_lines = []
    if form.wish_hris_integration.strip():
        wish_lines.append("HRIS Integration：%s" % form.wish_hris_integration.strip())
    if form.wish_lifecycle_implementation.strip():
        wish_lines.append("Life Cycle Implementation：%s" % form.wish_lifecycle_implementation.strip())
    if form.wish_priority.strip():
        wish_lines.append("Priority：%s" % form.wish_priority.strip())
    if form.approving_manager.strip():
        wish_lines.append("Approving Manager：%s" % form.approving_manager.strip())
    if wish_lines:
        doc.add_note("background", "\n".join(wish_lines), title="System Wish Date")
    return doc


def intake_from_urd(doc: URDDocument) -> IntakeForm:
    """URD 分析完成後，從結果投影出一份 Intake Form 摘要——`build_urd_seed()`
    的反方向（2026-09-04 使用者提出）。

    **純本地映射，不呼叫 AI。** P1–P3 已經把 Background、Business KPI、
    Gap Summary 這類內容擷取出來、帶著 evidence 了，讓 AI 針對同一份
    逐字稿再重新猜一次 Intake Form 的內容只是重複勞動，而且結果不會
    更可靠，違反鐵則 6（能本地驗證的就不要問 AI）。

    **不是每一格都填得出來，這是誠實的降級，不是沒做完**：

    - `background`：直接搬 URD 的 `background` 欄位全文。
    - `benefit_kpi`：URD 的 `business_kpi` 是表格，欄位剛好是
      Metric / Baseline / Target，跟 Intake 要的「指標＋基準＋目標」
      結構一致，逐列格式化、最多取 `KPI_POINT_COUNT` 列。
    - `pain_points`：URD 的 `gap_summary` 是自由敘述的落差分析，
      不是 Intake 那四個核取方塊分類（Unintegrated System 等）。
      放進去之後 UI 會自動歸進「Others」欄（不在已知詞彙表裡的值
      本來就是這樣顯示，見 `ui/w_intake.py._load_into_ui()`），
      不假裝硬套一個分類。
    - `scope`（All TSMC / Region / Taiwan / All HR / Org Requirement）：
      **刻意留空。** URD 目前沒有任何欄位問「這次上線的組織／地理範圍
      多大」——`in_scope` 問的是另一件事：功能範圍的邊界，不是組織
      範圍，兩者共用「Scope」這個詞但不是同一個軸。用關鍵字去猜文字
      裡有沒有提到「全公司」「海外」這種詞，猜錯比留白更糟（同 §11.5
      附件功能「不要用關鍵字猜」的判準）。要填得出來，得先在 P1/P3
      的提示詞加一個新的擷取目標——那會動到 AI pipeline 的提示詞架構，
      是需要另外討論、不在這次的本地映射範圍內。
    - `wish_hris_integration` / `wish_lifecycle_implementation` /
      `wish_priority` / `approving_manager`：訪談通常不會問到系統
      上線的具體月份或簽核主管，維持空白——跟 `expected_completion_date`
      同一個既有慣例（AI 不得推測日期，見 §3.3a）。
    """
    meta = IntakeMeta(title=doc.meta.title, requestor_name=doc.meta.requestor_name,
                      date=doc.meta.date or date.today().isoformat())
    form = IntakeForm(meta=meta)

    bg = doc.field("background").value
    if isinstance(bg, str) and bg.strip():
        form.background = [bg.strip()]

    rows = doc.field("business_kpi").value
    if not isinstance(rows, list):
        rows = []
    kpi_lines = []
    for row in rows[:KPI_POINT_COUNT]:
        cells = [str(c).strip() for c in row] if isinstance(row, (list, tuple)) else []
        if not cells or not cells[0]:
            continue
        metric, baseline, target = (cells + ["", ""])[:3]
        tail = "，".join(x for x in
                        (("現況 %s" % baseline) if baseline else "",
                         ("目標 %s" % target) if target else "") if x)
        kpi_lines.append("%s（%s）" % (metric, tail) if tail else metric)
    form.benefit_kpi = kpi_lines

    gap = doc.field("gap_summary").value
    if isinstance(gap, str) and gap.strip():
        form.pain_points = [gap.strip()]

    return form
