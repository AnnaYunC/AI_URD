"""補齊清單（Action Checklist）：AI Analysis 讀完評分之後**要做的每一件事**。

2026-10-15 使用者決定把「優先修正」與「追問清單」合成一張 checklist。
兩者原本是兩頁，但同一件事常常兩邊各出現一次（範例的 5 則修正裡有 3 則
跟追問題目講的是同一件事），使用者分不出差別。現在每一件事只出現一次，
帶三個維度：

* **對應評分**：它在解釋四項評分裡哪一項的扣分（沒有就是「其他」）。
* **類型**：`edit` 修正 URD（逐字稿裡有答案，PM 自己改）／
  `ask` 問 Stakeholders（要回頭問人，會進匯出的追問表）。
* **重要性**：high／medium／low。

## 三個來源，一份清單

| 來源 | 誰決定 | 類型 | 對應評分 | 重要性 |
|---|---|---|---|---|
| 本地缺口（`render.outline_gaps`） | **本地** | 一律 ask | 一律 coverage | 空白 high、只有文件佐證 medium |
| AI 修正建議（`Suggestion`） | AI | AI 判斷，可手動改 | AI | AI |
| AI 追問（`StrategyItem`） | AI | 預設 ask，可手動改 | AI，沒給就「其他」 | AI，沒給就 medium |
| Business KPI 空白 | **本地** | ask | quantification | medium |
| 使用者自己加的題目（`CustomQuestion`） | **使用者** | 一律 ask | 「其他」 | 使用者選 |

Business KPI 是選填欄位，空著不算完整度的缺口（改成必填會讓 Coverage 與
`n/6 Sections Filled` 一起掉）。但它是「量化程度」最直接的證據，所以空著時
另外列一項（2026-10-15 使用者同意）。

**必問仍然是本地算的**（鐵則 6）：同一份 URD 跑幾次，這一層都一樣。

## 去重

* AI 的 ask 項目指到的欄位剛好是一項本地缺口 -> 只留缺口，把 AI 的問句
  併進去（問句比「請說明 X」好用，但「這一欄是空的」這個判斷要留本地的）。
* AI 追問的問句跟某一則 ask 建議的問句一樣 -> 只留建議。

## Q-ID

**只發給 ask 項目**，依面向排、同一面向裡依重要性、同重要性時缺口在前。
**使用者自己加的題目一律排在最後**，依加入的順序（2026-11-06）：追問表常常
先匯出、之後才想到要多問一題，新題目插在中間的話，已經寄出去的那份表格
題號會整串錯位，回填時答案就對到別的欄位 —— 而那不會拋錯。
`render.outline_questions()` 與畫面都從這裡拿，所以畫面上的 Q-03 就是追問表
上的 Q-03，回填的答案靠它對回欄位（`core/qa.py`）。

**這裡的任何內容都不會寫進 URD 欄位。** 它是建議，不是內容（鐵則 5）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .schema import (ACTION_ASK, ACTION_EDIT, LOCAL_SUBSCORES, QUALITY_SUBSCORES,
                     SECTIONS, SEV_HIGH, SEV_LOW, SEV_MEDIUM, URDDocument)

SUB_OTHER = "other"
SEV_ORDER = {SEV_HIGH: 0, SEV_MEDIUM: 1, SEV_LOW: 2}
SUBSCORE_KEYS = [k for k, _t, _d in QUALITY_SUBSCORES]

ORIGIN_GAP, ORIGIN_SUG, ORIGIN_Q, ORIGIN_USER = "gap", "sug", "q", "user"
# 使用者在補齊清單裡自己加的題目（`URDDocument.custom_questions`）。跟
# ORIGIN_USER（2026-10-14 舊版「加入追問清單」留下的補問）分開：這一種可以
# 編輯、刪除，題號固定排在最後。匯出時兩者都算「自行新增」。
ORIGIN_CUSTOM = "custom"


@dataclass
class Item:
    # 勾選狀態靠它存進專案檔（`Project.asked`）。前綴 `c:` 跟舊版「已問」的
    # 鍵分開 —— 那些是 2026-10-15 之前的標記，意思不一樣，不能復活成「已處理」。
    key: str
    origin: str              # gap | sug | q | user | custom
    action: str              # edit | ask
    severity: str
    subscore: str            # QUALITY_SUBSCORES 的 key，或 "other"
    aspect: str
    title: str
    question: str = ""       # ask 時要問的那一句
    detail: str = ""
    impact: str = ""
    remedy: str = ""
    section: str = ""        # SectionSpec.key（跳轉用）
    field_key: str = ""
    section_title: str = ""  # 顯示用（缺口原本就帶著的英文章節名）
    field_label: str = ""    # 缺口的欄位名
    gap_kind: str = ""       # missing | unconfirmed（只有缺口有）
    ref: object = None       # 原始的 Suggestion / StrategyItem（改類型用）
    qid: str = ""

    @property
    def is_ask(self) -> bool:
        return self.action == ACTION_ASK


def _sev(v) -> str:
    v = str(v or "").strip().lower()
    return v if v in SEV_ORDER else SEV_MEDIUM


def _sub(v) -> str:
    v = str(v or "").strip()
    return v if v in SUBSCORE_KEYS else SUB_OTHER


def _section_key(value: str) -> str:
    """AI 回的 section 可能是 key 也可能是顯示標題。"""
    v = str(value or "").strip()
    for sp in SECTIONS:
        if v in (sp.key, sp.title):
            return sp.key
    return ""


def _section_title(value: str) -> str:
    """顯示用的章節名：認得就換成正式標題，認不得原樣。"""
    k = _section_key(value)
    return next((sp.title for sp in SECTIONS if sp.key == k), str(value or ""))


KPI_FIELD = "business_kpi"


def _kpi_gap(doc: URDDocument) -> Optional[Item]:
    """Business KPI 空著時的那一項（本地判斷）。欄位本身不存在就不列。"""
    from core import aspect as asp
    from export.render import LBL
    spec_sec = next((sp for sp in SECTIONS for f in sp.fields if f.key == KPI_FIELD), None)
    if spec_sec is None:
        return None
    fs = next(f for f in spec_sec.fields if f.key == KPI_FIELD)
    f = doc.fields.get(KPI_FIELD)
    if f is not None and not f.is_empty():
        return None
    return Item(key="c:gap:%s|%s" % (spec_sec.title, KPI_FIELD), origin=ORIGIN_GAP,
                action=ACTION_ASK, severity=SEV_MEDIUM, subscore="quantification",
                aspect=asp.of_field(KPI_FIELD, spec_sec.key), title=fs.label,
                detail=LBL(doc, "gap_kpi_empty"), section=spec_sec.key,
                field_key=KPI_FIELD, section_title=spec_sec.title, field_label=fs.label,
                gap_kind="missing")


def _gap_for(gaps: dict, s):
    """這則建議指到的欄位是不是一項本地缺口。"""
    return gaps.get(str(s.target_field or "").strip())


def _norm(text: str) -> str:
    return "".join(str(text or "").split()).rstrip("？?。.")


def sug_key(s) -> str:
    return "c:sug:%s" % s.title


def q_key(st) -> str:
    return "c:q:%s" % st.question


def custom_key(q) -> str:
    return "c:u:%s" % q.id


def gap_key(g: dict) -> str:
    return "c:gap:%s|%s" % (g.get("section", ""), g.get("field_key") or g.get("field", ""))


def build(doc: URDDocument) -> List[Item]:
    """這一份 URD 的補齊清單，**已經排好 Q-ID**。順序：ask 項目依 Q-ID，
    其餘依重要性（畫面再依使用者選的排列方式重排）。"""
    from core import aspect as asp
    from export.render import outline_gaps

    items: List[Item] = []
    gaps = {}
    for g in outline_gaps(doc):
        missing = g.get("kind") == "missing"
        it = Item(key=gap_key(g), origin=ORIGIN_GAP, action=ACTION_ASK,
                  severity=SEV_HIGH if missing else SEV_MEDIUM,
                  subscore="coverage" if "coverage" in LOCAL_SUBSCORES else SUB_OTHER,
                  aspect=g.get("aspect") or asp.OTHER,
                  title=g.get("field", ""), detail=g.get("why", ""),
                  section=_section_key(g.get("section", "")),
                  field_key=g.get("field_key", ""), section_title=g.get("section", ""),
                  field_label=g.get("field", ""), gap_kind=g.get("kind", ""))
        items.append(it)
        if it.field_key:
            gaps[it.field_key] = it

    kpi = _kpi_gap(doc)
    if kpi is not None:
        items.append(kpi)
        gaps[kpi.field_key] = kpi

    a = doc.analysis
    ask_questions = set()
    for s in a.suggestions:
        action = ACTION_ASK if s.action == ACTION_ASK else ACTION_EDIT
        q = (s.question or "").strip()
        if action == ACTION_ASK and not q:
            q = s.title
        g = _gap_for(gaps, s)
        if action == ACTION_ASK and g is not None:
            # 併進本地缺口：判斷留本地的，問句用 AI 的。
            g.question = g.question or q
            if SEV_ORDER[_sev(s.severity)] < SEV_ORDER[g.severity]:
                g.severity = _sev(s.severity)
            continue
        if action == ACTION_ASK:
            ask_questions.add(_norm(q))
        aspect = (asp.normalize(s.aspect) if s.aspect
                  else asp.of_field(str(s.target_field or ""), str(s.target_section or "")))
        items.append(Item(
            key=sug_key(s), origin=ORIGIN_SUG, action=action, severity=_sev(s.severity),
            subscore=_sub(s.target_subscore), aspect=aspect, title=s.title, question=q,
            detail=s.detail, impact=s.impact, remedy=s.remedy,
            section=_section_key(s.target_section), field_key=s.target_field or "",
            section_title=_section_title(s.target_section), ref=s))

    for st in a.strategy:
        if _norm(st.question) in ask_questions:
            continue
        action = ACTION_EDIT if st.action == ACTION_EDIT else ACTION_ASK
        key = asp.normalize(st.aspect or "")
        if key == asp.OTHER and st.section:
            key = asp.of_field("", st.section)
        items.append(Item(
            key=q_key(st), origin=ORIGIN_USER if st.origin == "user" else ORIGIN_Q,
            action=action, severity=_sev(st.severity), subscore=_sub(st.target_subscore),
            aspect=key, title=st.question, question=st.question, detail=st.rationale,
            section=_section_key(st.section), section_title=_section_title(st.section), ref=st))

    for cq in getattr(doc, "custom_questions", None) or []:
        if not (cq.question or "").strip():
            continue
        sk = _section_key(cq.section)
        items.append(Item(
            key=custom_key(cq), origin=ORIGIN_CUSTOM, action=ACTION_ASK,
            severity=_sev(cq.severity), subscore=SUB_OTHER,
            aspect=asp.normalize(cq.aspect or ""), title=cq.question, question=cq.question,
            section=sk, section_title=_section_title(sk) if sk else "", ref=cq))

    _assign_qids(items)
    return items


def _assign_qids(items: List[Item]):
    from core import aspect as asp
    order = {k: i for i, k in enumerate(asp.scheme().keys())}
    asks = [it for it in items if it.is_ask and it.origin != ORIGIN_CUSTOM]
    asks.sort(key=lambda it: (order.get(it.aspect, len(order)), SEV_ORDER[it.severity],
                              0 if it.origin == ORIGIN_GAP else 1))
    # 自己加的題目接在最後，依加入的順序（`build` 本來就照 list 的順序放）。
    asks += [it for it in items if it.is_ask and it.origin == ORIGIN_CUSTOM]
    for it in items:
        it.qid = ""
    for n, it in enumerate(asks, 1):
        it.qid = "Q-%02d" % n


def asks(items: List[Item]) -> List[Item]:
    """依 Q-ID 排好的 ask 項目（追問表的內容）。"""
    return sorted((it for it in items if it.is_ask), key=lambda it: it.qid)


def set_action(item: Item, action: str):
    """使用者把一項改成另一種類型。**缺口不能改**：「這一欄沒有訪談佐證」
    只能靠問人補，改成 edit 等於讓使用者自己寫一段沒有出處的內容。"""
    if item.origin in (ORIGIN_GAP, ORIGIN_CUSTOM) or item.ref is None:
        # 自己加的題目本來就是要問人的；改成「修正 URD」沒有意義。
        return False
    item.ref.action = action
    if action == ACTION_ASK and hasattr(item.ref, "question") and not item.ref.question:
        item.ref.question = item.title
    return True


def first(items: List[Item], pred=None) -> Optional[Item]:
    rs = sorted(items, key=lambda it: SEV_ORDER[it.severity])
    return next((it for it in rs if pred is None or pred(it)), None)
