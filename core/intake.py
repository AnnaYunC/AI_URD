"""Intake Form — War Room Team 送 IT 之前的初步需求單。

刻意跟 `URDDocument` 分開，不是 URD 的一個章節、也不是 Upload 頁的一個勾選項：

1. 五個欄位全部是人工選填/手寫，沒有逐字稿、沒有可驗證的 evidence——硬塞進
   `URDDocument` 會把 source/confidence/evidence 追溯模型（鐵則 5）弄髒，
   一份文件裡有的欄位可追溯、有的欄位純粹是選單勾出來的，使用者分不清楚。
2. 一張 Intake Form 到 IT 手上，結果可能是「不用做」「先做一部分」「拆成
   兩個 URD」——不是 1:1 對應到一份 URD，綁在同一份資料結構裡以後很難拆。
3. 符合鐵則 13「一份文件 = 一次執行 = 一組自足的紀錄」：Intake Form 自己
   也該是獨立的一次執行，不是 URD 的前置欄位。

跟 URD 之間只有一條**單向**橋樑：`build_urd_seed()` 把這裡的內容轉成一份
「人工輸入、未經訪談確認」的 URD 背景資料（複用 §11.5 附件已有的
`Source(kind=document)` 機制），**不自動長成需求**——跟「SOP 不得產出
pain_points」是同一條鐵則：Intake Form 也是人寫的，不是訪談逐字稿。

**反方向有兩種，分清楚**（詳見 `build_urd_seed()` 之後的墓碑註解）：

* ❌ URD 分析完 -> **本地映射 URD 欄位** -> Intake Form。2026-09-04 評估
  後移除：`scope` 問的是組織/地理範圍，URD 裡沒有這個資料。
* ✅ 逐字稿 -> **P6 直接產** -> Intake Form（2026-09-18 落地）。
  資訊一直在逐字稿裡，只是前一條路的中介物把它濾掉了。實作在
  `ai/prompts/p6_intake.md` ＋ `ai/engine.py` 的 `_run_intake()`，
  產出存在 `.urdproj` 裡（`core/project.Project.intake`），
  畫面在 `ui/tab_intake.py`。**那條路不經過這個模組的 `IntakeForm.save()`**
  —— 它跟 URD 是同一次執行的兩種產出，不是另一份獨立文件（鐵則 13）。

這個模組仍然負責：資料模型、選項詞彙表、獨立的 `.intakeform` 存讀
（手填那條路），以及 `build_urd_seed()`。

入口是任務導向，不是身分導向：不問「你是不是 War Room Team」，
只問「這次要開 URD 還是 Intake Form」（見 ui/w_upload.py 的切換）。
"""

from __future__ import annotations

import copy
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Dict, List, Optional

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
REQUEST_POINT_COUNT = 3
KPI_POINT_COUNT = 3                # 「約列三點」——固定三格，不是一份清單

# --------------------------------------------------------------------------
# 來源標示（2026-10-14 使用者選擇「擴充 P6 回傳引文、本地驗證後才標 Extracted」）
#
# P6 產的欄位以前是純字串，畫面上看不出哪一格是受訪者講過的、哪一格是 AI
# 整理出來的。**標 Extracted 的前提是那一格真的有對得回原文的引文** ——
# 跟 URD 欄位同一條鐵則 5，也用同一支 `core/evidence.verify_all()` 驗。
# AI 自稱 extracted 但引文一句都對不回去，一律降成 inferred。
#
# 兩個人工欄位（優先序、核決主管）不在這裡：它們不是 AI 的產出，
# 沒有「來源」可講，只有「填了沒有」。
# --------------------------------------------------------------------------
INTAKE_TRACED = ("background", "request", "scope", "pain_points", "benefit_kpi",
                 "wish_hris_integration", "wish_lifecycle_implementation")
INTAKE_MANUAL = ("wish_priority", "approving_manager")

# field_state() 的回傳值
ST_EXTRACTED = "extracted"        # 有對得回訪談原文的引文
ST_INFERRED = "inferred"          # AI 整理／推導，沒有站得住的引文
ST_UNCONFIRMED = "unconfirmed"    # 引文只對得回參考文件，不是人講的
ST_MISSING = "missing"            # 訪談中沒有談到
ST_EDITED = "edited"              # 使用者改過（不論原本是什麼）
ST_UNKNOWN = "unknown"            # 舊專案檔：那時候還沒有來源標示
ST_TODO = "todo"                  # 人工欄位，還沒填
ST_FILLED = "filled"              # 人工欄位，填了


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
    # 公司範本把「為什麼要做」（Background）與「要 IT 做什麼」（Request）分成
    # 兩格（2026-10-13 使用者要求）。舊檔沒有這個 key，讀回來是空清單，
    # **不會**從 background 自動拆 —— 拆錯比留空更糟。
    request: List[str] = field(default_factory=list)         # 1~3 點，各自一句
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
    # 每個 AI 欄位的來源：{key: {"source": ..., "evidence": [Evidence dict],
    # "edited": bool}}。**空的代表沒有標示**（手填的表、或來源標示上線之前的
    # 舊專案檔）—— 那時候畫面顯示「未標來源」，不假裝知道。
    provenance: Dict[str, dict] = field(default_factory=dict)
    schema_version: int = 4

    @staticmethod
    def blank() -> "IntakeForm":
        return IntakeForm()

    def is_empty(self) -> bool:
        return not (self.background or self.request or self.scope or self.pain_points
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
            "request": list(self.request),
            "scope": list(self.scope),
            "pain_points": list(self.pain_points),
            "benefit_kpi": list(self.benefit_kpi),
            "wish_hris_integration": self.wish_hris_integration,
            "wish_lifecycle_implementation": self.wish_lifecycle_implementation,
            "wish_priority": self.wish_priority,
            "approving_manager": self.approving_manager,
            "provenance": {k: dict(v) for k, v in self.provenance.items()},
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
            request=[str(x) for x in d.get("request", []) if str(x).strip()],
            scope=[str(x) for x in d.get("scope", []) if str(x).strip()],
            pain_points=[str(x) for x in d.get("pain_points", []) if str(x).strip()],
            benefit_kpi=kpi,
            wish_hris_integration=str(d.get("wish_hris_integration", "")),
            wish_lifecycle_implementation=str(d.get("wish_lifecycle_implementation", "")),
            wish_priority=str(d.get("wish_priority", "")),
            approving_manager=str(d.get("approving_manager", "")),
            provenance={str(k): dict(v) for k, v in (d.get("provenance") or {}).items()
                        if isinstance(v, dict) and k in INTAKE_TRACED},
            schema_version=int(d.get("schema_version", 1)),
        )

    # -- 來源 ----------------------------------------------------------------
    def value_of(self, key: str):
        return getattr(self, key, "")

    def evidence_of(self, key: str) -> List[Evidence]:
        return [Evidence.from_dict(e) for e in
                (self.provenance.get(key) or {}).get("evidence", []) if isinstance(e, dict)]

    def mark_edited(self, key: str, before=None):
        """使用者改了一個 AI 欄位。**原本的來源與引文留著**（查得到改之前
        依據的是什麼），只是狀態換成 edited —— 人寫的字不能繼續掛著
        Extracted 的綠標。

        **第一次改的時候把 AI 的版本存下來**（`original`），之後才還原得回去
        （2026-10-14 使用者回報：誤觸一下就只能整份重跑）。只存第一次 ——
        第二次改的時候 `before` 已經是人寫的字了。
        """
        if key in INTAKE_TRACED and self.provenance:
            p = self.provenance.setdefault(key, {"source": ST_MISSING, "evidence": []})
            p["edited"] = True
            if before is not None and "original" not in p:
                p["original"] = copy.deepcopy(before)

    @staticmethod
    def _same(key: str, a, b) -> bool:
        """兩個值算不算同一個內容。勾選類（範圍、痛點）**不看順序**：畫面
        依詞彙表的順序收集，AI 給的可能是別的順序 —— 照順序比的話，一個
        沒碰過的欄位只因為順序不同就會被標成 Edited。"""
        if isinstance(a, str) or isinstance(b, str):
            return str(a or "").strip() == str(b or "").strip()
        a, b = list(a or []), list(b or [])
        if key in ("scope", "pain_points"):
            return sorted(a) == sorted(b)
        return a == b

    def is_edited(self, key: str) -> bool:
        """**由內容決定，不是由「碰過沒有」決定。** 改了又用 Ctrl+Z 改回 AI
        的原文，就不再是 Edited。舊專案檔沒有存 `original`，只能沿用旗標。"""
        p = self.provenance.get(key) or {}
        if not p.get("edited"):
            return False
        if "original" not in p:
            return True
        return not self._same(key, self.value_of(key), p["original"])

    def can_revert(self, key: str) -> bool:
        p = self.provenance.get(key) or {}
        return "original" in p and self.is_edited(key)

    def original_of(self, key: str):
        return copy.deepcopy((self.provenance.get(key) or {}).get("original"))

    def revert(self, key: str) -> bool:
        """把一欄還原成 AI 的版本，連同它原本的來源標籤（Extracted／Inferred…）。"""
        if not self.can_revert(key):
            return False
        p = self.provenance[key]
        setattr(self, key, copy.deepcopy(p["original"]))
        p["edited"] = False
        return True

    def field_state(self, key: str) -> str:
        val = self.value_of(key)
        empty = not (val.strip() if isinstance(val, str) else val)
        if key in INTAKE_MANUAL:
            return ST_TODO if empty else ST_FILLED
        if not self.provenance:
            return ST_MISSING if empty else ST_UNKNOWN
        p = self.provenance.get(key) or {}
        if self.is_edited(key):
            return ST_MISSING if empty else ST_EDITED
        if empty:
            return ST_MISSING
        src = p.get("source")
        return src if src in (ST_EXTRACTED, ST_INFERRED, ST_UNCONFIRMED) else ST_INFERRED

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


def intake_gaps(form: IntakeForm) -> List[str]:
    """還空著的欄位名稱（公司範本的英文欄名，跟畫面上的卡片標題一致）。

    分頁狀態點與畫面提示共用 —— 兩處各自判斷「哪些是空的」遲早會不一致。
    Life Cycle Implementation 不算：受訪者常常只講得出其中一個時程。
    """
    out = []
    for name, empty in (("Background", not form.background),
                        ("Request", not form.request),
                        ("Scope", not form.scope),
                        ("Pain-point", not form.pain_points),
                        ("Benefit (KPI)", not form.benefit_kpi),
                        ("Priority", not form.wish_priority.strip()),
                        ("Approving manager", not form.approving_manager.strip())):
        if empty:
            out.append(name)
    return out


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
    if form.request:
        doc.add_note("background", "\n".join("%d. %s" % (i + 1, r.strip())
                                             for i, r in enumerate(form.request) if r.strip()),
                     title="Request")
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


# --------------------------------------------------------------------------
# intake_from_urd()：2026-09-04 移除，**2026-09-18 以另一條路徑重做**。
#
# 曾經實作過（commit 75b55a8）：URD 分析完成後，從結果本地投影出一份
# Intake Form 摘要，純本地映射、不呼叫 AI。background / benefit_kpi /
# pain_points 三格能可靠映射，但 `scope`（All TSMC (Global) / Region /
# Taiwan / All HR / Org Requirement，問的是組織/地理範圍）**沒有任何
# URD 欄位可以對應**——`in_scope` 問的是功能邊界，是另一個「Scope」。
#
# 那個判斷是對的，但它卡住的是**那條路徑**，不是這個資訊本身：資訊一直
# 都在逐字稿裡（訪談一定會講範圍），是「從 URD 投影」這個中介物把它濾掉
# 了。所以 2026-09-18 改成 **P6：從逐字稿直接產**（`ai/prompts/p6_intake.md`
# ＋ `engine._run_intake()`），`scope` 變成一個封閉選項的分類問題，
# 而核心提示詞（P1/P3）一行都不用動。
#
# **仍然不要把「從 URD 本地投影」那條路加回來。** 現在有 P6 了，再加一條
# 會變成同一份 Intake Form 有兩個來源、兩種內容，而使用者無從判斷該信哪一份
# （§11.6a 對「訪談大綱兩個入口」的同一條教訓）。
