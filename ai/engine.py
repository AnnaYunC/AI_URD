"""Pipeline 編排（P0–P4）。

在獨立 worker thread 執行；與 UI 之間只透過 Qt signal 溝通。
Playwright sync API 必須在建立它的同一執行緒使用，因此 provider 的
start / send / close 全部發生在 ``run()`` 內部，不對外洩漏。

失敗策略：單一 chunk 或單一 pass 失敗不中斷整條 pipeline，只把對應欄位
留成 missing 並記錄於 log，最後仍會產出一份可編輯的 URD。
"""

from __future__ import annotations

import json
import os
import traceback
import threading
import time
from dataclasses import asdict
from typing import Any, Dict, List, Optional

from PyQt5.QtCore import QObject, pyqtSignal

from core import (aspect, mermaid, completeness, evidence as evcheck, glossary as gloss,
                  lang, priority, project as proj, schema, settings,
                  transcript as tr)
# 這個模組的 `tr` 已經是 core.transcript，所以介面翻譯只能另外取名。
# 只有**會出現在畫面上的**字串走它（步驟結語），log 與例外訊息不走 ——
# 那些是寫給我們除錯看的，翻了反而對不上原始碼。
from core import i18n
from core.i18n import tr as ui_text
from core.schema import (FIELD_SPEC_BY_KEY, SRC_KIND_DOCUMENT, SRC_KIND_REQDOC,
                         SRC_KIND_INTERVIEW, SRC_KIND_QA, Source,
                         Analysis, Evidence, Field, Meta, Requirement,
                         StrategyItem, Suggestion, URDDocument)
from . import contract
from .provider import AIProvider, ProviderError

PROMPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")

STEPS = [
    ("Preprocess", "切分逐字稿與個資遮罩"),
    ("Terms", "辨識語音誤植的專有名詞"),
    ("Extract", "逐段擷取原始事實"),
    ("Consolidate", "收斂為 Requirement List"),
    ("Requirement Detail", "展開每條需求的細節"),
    ("Narrative", "撰寫 Background 與 Overview"),
    ("Roles & NFR", "角色權限與非功能性需求"),
    ("Review", "品質評分與訪談策略"),
    # **只有使用者勾了「同時產出 Intake Form」時才會跑**（見 `want_intake`）。
    # 沒勾的時候這一列在 Processing 頁根本不會出現 —— 一個永遠停在灰色的
    # 步驟列，會讓人以為是壞掉了。
    ("Intake Form", "整理送 IT 的初步需求單"),
    # 同樣是選配（`want_solution`），同樣勾了才會出現在 Processing 頁。
    ("Solution Preview", "推測這個需求的落地方式"),
]
# 用具名常數而非字面數字：日後再插入步驟時不會產生 off-by-one。
(ST_PRE, ST_TERMS, ST_EXTRACT, ST_CONSOLIDATE,
 ST_DETAIL, ST_NARRATIVE, ST_ROLES, ST_REVIEW, ST_INTAKE, ST_SOLUTION) = range(len(STEPS))

# 兩個選配步驟。Processing 頁靠它決定哪幾列要整列隱藏，`ui/w_processing.py`
# 不必自己列一份清單 —— 兩邊各寫一份的話，日後加第三個選配步驟時
# 那一列會永遠停在灰色，而且不會拋錯。
OPTIONAL_STEPS = (ST_INTAKE, ST_SOLUTION)

# 分數門檻。MiniBar 的顏色也用同一組（ui/widgets/common.py），
# 改這裡要同步改那裡 —— 兩邊不一致會出現「綠色的條配一則 high 建議」。
SCORE_GOOD, SCORE_FAIR = 80, 60

# 一次分析**至少**會有幾次 AI 呼叫：Terms / Extract（至少一段）/ Consolidate /
# Requirement Detail（至少一批）/ Narrative / Roles & NFR / Review。
# Preprocess 不呼叫 AI，Intake Form 是選配，兩者都不算在裡面。
#
# 這個值只是進度條在 Preprocess 之前的初始估計，`_plan()` 一算出真正的
# 段數就會往上修。**寧可小，不可以大** —— 進度只往上修不往下，
# 高估的值會讓進度條永遠到不了 100%。
MIN_AI_CALLS = 7

DETAIL_BATCH = 3
TERMS_SAMPLE_CHARS = 12000      # 詞語辨識只需要看到足夠的上下文，不必送全文

# 提示詞長度預算。必須小於 config/tgenie_profile.json 的 max_prompt_chars，
# 差額留給哨兵、模板與變數展開的誤差。
# 為什麼要在 engine 這一層管：provider 遇到過長只能丟錯中止，而長度超標是
# 「可以在本地先處理」的情況 —— 跑了十幾分鐘到最後一步才失敗是最糟的結果。
PROMPT_BUDGET = 18500


# `prompt_lang()` 與整套 `ai/prompts/en/` 已於 2026-09-15 移除。
#
# 那一套的存在理由是一個待驗證的假設：「八份提示詞全是繁體中文，於是
# 英文逐字稿 ＋ 中文指令 ＋ 要求英文輸出，三個語言脈絡互相打架」。
# 2026-09-15 用四次公司實測做了對照（中文提示詞兩次、英文提示詞兩次，
# 同一批英文逐字稿），結論是**沒有可測量的效果**：
#
#     中文組  Sections 6↔5   需求 6↔5
#     英文組  Sections 5↔6   需求 5↔6
#
# 組內變異等於組間變異，兩組範圍完全重疊 —— 分群是「這次抽到好的還是差的」，
# 不是提示詞語言。
#
# 而且在這套系統裡它**更差**：`PROMPT_BUDGET` 是**字元**預算（t-Genie 的
# 網頁輸入上限是 20000 字元），英文提示詞是中文的 2.1 倍字元，平均每次呼叫
# 多吃 2,024 字元 —— 而 `_fit()` 從尾端裁，尾端是資料。換過去不省 token，
# 是**吃掉證據**。英文 token 較少這件事在這裡完全不適用，因為綁住我們的
# 不是 token。
#
# 維護成本也是真的：每加一份提示詞或片段都要寫兩次，而 2026-09-15 已經
# 因為它白跑過一趟（`en/p3a_detail.md` 被貼成 p2 的內容）。
#
# **不要把它加回來。** 「英文提示詞對英文輸出應該比較好」聽起來完全合理，
# 而那正是它當初被做出來的理由 —— 已經量過了，沒有。真要重開這個討論，
# 請先解決「英文提示詞多吃 2,000 字元證據預算」這件事。


def load_rule(name: str, **kw) -> str:
    """讀一段提示詞片段（`ai/prompts/rules/*.md`）。

    **為什麼是片段而不是第二份提示詞。** 「這份文件記載的是現況」與
    「這份文件記載的是有人提出的需求」，差別只有一條規則；擷取項目、
    引文規則、JSON 形狀完全相同。複製成兩份提示詞的話，引文規則
    （最脆弱的那一段）遲早會有一邊改到、另一邊沒改。

    片段放 `.md` 而不是寫進 Python：提示詞文字要能單獨改版、單獨 review，
    這是 §2 檔案地圖對 `ai/prompts/` 的一貫做法。

    片段自己的 `{var}` 跟 `load_prompt` 一樣用 `str.replace` 注入（鐵則 4）。
    """
    path = os.path.join(PROMPT_DIR, "rules", name + ".md")
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read().strip()
    except OSError:
        return ""
    for k, v in kw.items():
        text = text.replace("{%s}" % k, str(v))
    return text


def load_prompt(name: str, **kw) -> str:
    path = os.path.join(PROMPT_DIR, name + ".md")
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    kw.setdefault("contract", contract.CONTRACT_CLAUSE)
    kw.setdefault("output_lang", lang.get(lang.DEFAULT).prompt_name)
    for k, v in kw.items():                 # 用 replace 而非 format：提示詞內含大量 JSON 大括號
        text = text.replace("{%s}" % k, str(v))
    return text


def _fit(text: str, budget: int = PROMPT_BUDGET) -> tuple[str, int]:
    """把提示詞裁到預算內。回傳 (裁切後文字, 被裁掉的字數)。

    從尾端裁：模板與規則在前段，資料在後段，砍資料的損害遠小於砍規則。
    """
    over = len(text) - budget
    if over <= 0:
        return text, 0
    keep = budget - 80
    return text[:keep] + "\n…（內容過長，已截斷 %d 字）" % over, over


_CLIP_MARK = "\n…（後續內容超出長度預算，已截斷）"


def _clip(text: str, limit: int):
    """截斷時**留下痕跡**，回傳 ``(text, clipped)``。

    舊版直接 ``[:limit]``，沒有任何訊號。Review 的輸入被切掉一半時，
    AI 照樣會給出四個看起來很正常的分數，而那是在只看得到前半段的
    情況下打的 —— 沒有人會發現。這正是 §12 說的「不會拋錯的失敗」。
    """
    if len(text) <= limit:
        return text, False
    return text[:limit] + _CLIP_MARK, True


# 內容被縮短時接在後面的標記。**提示詞有對應的規則**（`p4_review.md`）：
# 不講的話 AI 看到半句話，會把「後面沒送進來」當成「訪談沒問到」。
_MORE_MARK = "…（未完）"
_MIN_ITEM_CAP = 20


def _cap_text(text: str, cap: Optional[int]) -> str:
    text = " ".join(str(text or "").split())
    if cap is None or len(text) <= cap:
        return text
    return text[:cap] + _MORE_MARK


def _fit_digest(build, limit: int):
    """摘要放得下就送全文；放不下就**平均縮短每一項**。回傳 ``(text, shortened)``。

    2026-11-05 使用者確認要修：舊版每一項寫死字數（需求描述 120、情境 160、
    欄位 220、清單只取前 4 項、事實 400），短的文件也照切，而且沒有任何標記。
    AI 看到半句話，就會把後面其實有寫的內容判成缺口 —— 而缺口分析是這個工具的
    核心價值（§11.1），畫面上卻完全看不出來。

    放不下時也不從尾端砍：那樣排在後面的章節會整段消失，AI 同樣會以為沒寫。
    用二分搜尋找出「每一項都留多長」剛好放得下，至少每一項的開頭都看得到。
    """
    text = build(None)
    if len(text) <= limit:
        return text, False
    lo, hi = _MIN_ITEM_CAP, max(_MIN_ITEM_CAP, len(text))
    if len(build(lo)) > limit:
        # 項目多到連每項留開頭都放不下，只能從尾端切（`_clip` 會留痕跡）。
        return _clip(build(lo), limit)[0], True
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(build(mid)) <= limit:
            lo = mid
        else:
            hi = mid - 1
    return build(lo), True


def _share_budget(avail: int, urd_len: int, facts_len: int):
    """把提示詞剩下的字數分給 URD 與原始事實。一邊用不完的留給另一邊。"""
    avail = max(2000, int(avail))
    half = avail // 2
    if urd_len + facts_len <= avail:
        return urd_len, facts_len
    if urd_len <= half:
        return urd_len, avail - urd_len
    if facts_len <= half:
        return avail - facts_len, facts_len
    return half, avail - half


def _gap_digest(gaps: List[dict], limit: int = 40) -> str:
    """把本地算出來的缺口列成清單給 P4 看。

    **只給數字是不夠的。** 舊版只傳 `gap_count`，於是 AI 知道「有 21 項缺口」
    但不知道是哪些 —— 它看得到【原始事實】裡有「10 分鐘判定時限」這種量化
    資訊，就據此給 quantification 高分並寫進 summary，而使用者打開 URD 看到
    Business KPI 是空的。**兩句話都對，擺在一起卻像自相矛盾**（2026-09-02
    使用者回報）。給了清單，AI 才寫得出真正有用的那句話：
    「訪談中問到了 10 分鐘判定時限，但它還沒有落進 Business KPI」。

    缺口本身仍然由本地決定性計算，這裡只是把結果告訴 AI（鐵則 6 不變）。
    """
    if not gaps:
        return "（沒有缺口）"
    rows = ["- %s / %s（%s）" % (g.get("section", ""), g.get("field", ""),
                                "沒有資料" if g.get("kind") == "missing"
                                else "只有文件佐證")
            for g in gaps[:limit]]
    if len(gaps) > limit:
        rows.append("- …另外還有 %d 項" % (len(gaps) - limit))
    return "\n".join(rows)


def _urd_digest(doc: URDDocument, limit: int = 5000):
    """給 P4 Review 用的 URD 摘要。回傳 ``(text, clipped)``。

    不要直接丟 ``json.dumps(doc.to_dict())``：那會把每一則 evidence 的原文引文
    都塞進去，對「評估訪談品質」毫無幫助，卻佔掉大半預算。
    Review 真正需要知道的是「哪些欄位有內容、來源是什麼、信心多高」。

    兩處刻意的順序與標記，各自防一個靜默失效：

    * **Requirement List 排在最前面。** 舊版把它接在字串尾端，需求一多就是
      第一個被 ``[:limit]`` 切掉的東西 —— 而需求正是 Specificity 與
      Quantification 主要的評分依據。
    * **只有文件佐證的項目標 ``[doc-only]``。** 不標的話 AI 看不出這個欄位是
      從 SOP 讀來的，會把它算成訪談成果；而 ``completeness`` 明確把這類項目
      排除在 filled 之外（§11.6）。同一份文件兩套規則，數字就會互相矛盾。
    """
    def mark(items) -> str:
        return " [doc-only]" if doc.is_document_only(items) else ""

    def flat(fs, val) -> str:
        if fs.kind == "mermaid":
            # 座標對評分沒有意義，只會吃掉預算。
            return mermaid.strip_layout(str(val or ""))
        if isinstance(val, list):
            return "；".join(" / ".join(str(c) for c in x) if isinstance(x, list) else str(x)
                            for x in val)
        return str(val or "")

    def build(cap: Optional[int]) -> str:
        L: List[str] = ["## Requirement List"]
        for r in doc.requirements:
            L.append("- %s %s [%s/%s]%s 完成日:%s ｜ %s"
                     % (r.id, r.item, r.priority, r.source, mark(r.evidence),
                        r.expected_completion_date or "(空)", _cap_text(r.description, cap)))
            L.append("    scenario: %s" % (_cap_text(r.scenario_description, cap) or "(未取得)"))
            L.append("    AC: %d 條，evidence: %d 則"
                     % (len(r.acceptance_criteria), len(r.evidence)))
        for spec in schema.SECTIONS:
            if spec.kind in ("requirement_list", "requirement_detail"):
                continue
            L.append("## %s" % spec.title)
            for fs in spec.fields:
                f = doc.field(fs.key)
                L.append("- %s [%s/%s]%s %s"
                         % (fs.label, f.source, f.confidence, mark(f.evidence),
                            _cap_text(flat(fs, f.value), cap)))
        return "\n".join(L)

    return _fit_digest(build, limit)


def _quote_digest(doc: URDDocument, limit: int = 4000) -> str:
    """P6 可以引用的原文：URD 裡**已經驗證過**的佐證，一行一句、去重。

    為什麼不直接給逐字稿：P6 拿到的是收斂後的 URD 與事實摘要，逐字稿
    整份塞進去會吃掉提示詞預算（`PROMPT_BUDGET`）；而這些句子已經通過
    一次本地驗證，AI 照抄就對得回去。P6 回來之後**仍然再驗一次** ——
    照抄也可能抄錯，提示詞不是保證（§4.3）。
    """
    seen, L = set(), []
    items = []
    for f in doc.fields.values():
        items.extend(f.evidence)
    for r in doc.requirements:
        items.extend(r.evidence)
    for e in evcheck.cited(items):
        k = (e.line_ref, e.quote)
        if not e.quote or k in seen:
            continue
        seen.add(k)
        who = ("%s：" % e.speaker) if e.speaker else ""
        L.append("[%s] %s%s" % (e.line_ref, who, e.quote))
    text, _clipped = _clip("\n".join(L), limit)
    return text or "（沒有可引用的原文）"


def _facts_digest(facts: List[dict], iv_chunks: Optional[int] = None,
                  limit: int = 6000):
    """給 P4 用的事實摘要：只留 text，丟掉 evidence 引文。回傳 ``(text, clipped)``。

    ``iv_chunks`` 是逐字稿貢獻的段數。``facts`` 是逐字稿段落先、附件段落後
    依序 append 的（見 ``run()``），所以索引小於它的就來自訪談。

    為什麼要標：舊版把兩種來源混在同一串裡只編流水號，**AI 完全分不出
    哪一則是人講的、哪一則是 SOP 寫的**。評「訪談品質」時把文件內容也算進去，
    等於一份沒有訪談的執行也能拿到高分。
    """
    def build(cap: Optional[int]) -> str:
        L: List[str] = []
        for i, chunk in enumerate(facts):
            if not isinstance(chunk, dict):
                continue
            tag = "訪談" if (iv_chunks is None or i < iv_chunks) else "文件"
            for key, items in chunk.items():
                if not isinstance(items, list) or not items:
                    continue
                texts = [_text_of(it) for it in items]
                texts = [t for t in texts if t]
                if texts:
                    L.append("[%s %d] %s: %s" % (tag, i + 1, key,
                                                 _cap_text("；".join(texts), cap)))
        return "\n".join(L)

    return _fit_digest(build, limit)


# 本地計算的子項 → 計算函式。key 必須是 schema.LOCAL_SUBSCORES 的成員。
_LOCAL_SCORERS = {"coverage": completeness.local_coverage}

_SUBSCORE_KEYS = {k for k, _t, _d in schema.QUALITY_SUBSCORES}


def _norm_subscore(v) -> str:
    """把 AI 回的 target_subscore 收斂成合法 key，認不出來就留空。

    實測 AI 會回 "To-Be Clarity" 這種顯示用標題。留空是安全的降級：
    建議照樣顯示，只是不掛到某一條分數上。
    """
    s = str(v or "").strip().lower().replace("-", "_").replace(" ", "_")
    return s if s in _SUBSCORE_KEYS else ""


def _norm_action(v, question: str = "") -> str:
    """補齊清單的類型：edit（PM 自己改）／ask（要問人）。

    AI 沒給或給了別的字時，**有問句就當 ask**（它都寫出要問的那一句了），
    沒有就當 edit。認得幾個常見的寫法（"Ask"、"問"、"修正"）。"""
    t = str(v or "").strip().lower()
    if t in ("ask", "question", "ask_stakeholders", "問", "追問", "問 stakeholders"):
        return schema.ACTION_ASK
    if t in ("edit", "fix", "修正", "修正 urd", "改"):
        return schema.ACTION_EDIT
    return schema.ACTION_ASK if str(question or "").strip() else schema.ACTION_EDIT


def _norm_sev(v) -> str:
    t = str(v or "").strip().lower()
    return t if t in (schema.SEV_HIGH, schema.SEV_MEDIUM, schema.SEV_LOW) else schema.SEV_MEDIUM


def _demote_unbacked(obj, key: str, log=None) -> str:
    """宣稱 `extracted` 就必須拿得出**通過驗證**的佐證，否則降級為 `inferred`。

    2026-09-15 Emma 的第 17 項：同一份逐字稿，中文版的 In Scope 是 Missing，
    英文版卻產出六條並標成 **Extracted**。掛著綠色標籤的幻覺內容比留白危險
    得多 —— 使用者看到 Extracted 就不會再去查證，而那正是鐵則 5 要防的事。
    同一類還有 User Roles（#16）與 NFR（#18）。

    **這件事必須在本地做，不能只寫進提示詞。** 引文驗證已經在前一行跑完，
    所以「有沒有站得住腳的佐證」是這一刻就算得出來的事實（鐵則 6）——
    而 `source` 是 AI 自述的，§4.3 整張表都在講不要採信它。

    降級到 `inferred` 不是丟掉內容：內容留著，只是改成琥珀色要求過目。
    `missing` 由呼叫端依 `is_empty()` 另外處理，這裡不碰。
    """
    src = getattr(obj, "source", "")
    if src != schema.SRC_EXTRACTED:
        return src
    if any(getattr(e, "verified", False) for e in (getattr(obj, "evidence", None) or [])):
        return src
    if log is not None:
        log.emit("warn", "%s 宣稱 extracted 但沒有任何通過驗證的佐證，"
                         "已降級為 inferred" % key)
    return schema.SRC_INFERRED


def _norm_source(v, default: str = schema.SRC_INFERRED) -> str:
    """把 AI 回的 source 收斂成合法列舉值。

    實測 AI 會把 ``source`` 誤解成「來源行號」而填入 "L0014, L0015" 或 "transcript"。
    舊版直接照收，導致 completeness 把它算成 missing —— 統計數字錯了，
    而使用者看到的是「本地決定性計算」的結果，會完全信任它。這種靜默腐蝕最危險。
    """
    t = str(v or "").strip().lower()
    if t in schema.SOURCES:
        return t
    if "infer" in t or "推導" in t:
        return schema.SRC_INFERRED
    if "miss" in t or "無" in t:
        return schema.SRC_MISSING
    if ("extract" in t or "transcript" in t or "逐字稿" in t
            or "原文" in t or t.startswith("l0")):
        return schema.SRC_EXTRACTED
    return default


def _norm_conf(v) -> str:
    t = str(v or "").strip().lower()
    return t if t in (schema.CONF_HIGH, schema.CONF_MEDIUM, schema.CONF_LOW) \
        else schema.CONF_MEDIUM


def _norm_priority(v):
    """把 AI 回的優先級收斂成 (label, rank)。

    委派給 core.priority —— 詞彙表在 config/priority_scheme.json，
    組織換用語時只改設定檔。舊的硬編碼 MoSCoW 對照已移進該檔的 aliases，
    所以 AI 回 `Must Have` 仍然對得回「必要」。

    **rank 一定由本地算，不問 AI。** 同一份輸入問兩次會拿到不同答案，
    使用者一旦發現排序會變，整份文件的可信度就歸零。
    """
    return priority.normalize(v)


def _ev(items) -> List[Evidence]:
    """把 AI 回的 evidence 正規化成 list[Evidence]。

    實測發現同一個模型在不同 chunk 會交替回傳 dict 與 list（提示詞已寫明是陣列
    仍然如此）。舊版直接 `for e in items` 遇到 dict 會迭代出 key 字串，
    isinstance 檢查再把它們全部濾掉 —— evidence 靜默消失且毫無錯誤訊息。
    這裡一律先收斂型別，寧可多包一層也不要無聲掉資料。
    """
    if items is None:
        return []
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, (list, tuple)):
        return []
    return [Evidence.from_dict(e) for e in items if isinstance(e, dict)]


def _text_of(item) -> str:
    """擷取項目有時是字串、有時是 {"text": ...} 物件，兩種都要吃得下。"""
    if isinstance(item, dict):
        return str(item.get("text", ""))
    return str(item or "")


def _shape_note(spec, raw) -> str:
    """描述「會讓消費端炸掉」的形狀，其餘一律沉默。

    只在真的不合約時出聲：Headcount 回 22（數字）這種收斂掉就好，
    每次都 warn 只會讓真正的訊號被雜訊蓋掉。
    """
    if spec is None:
        return ""
    if spec.kind == "table":
        if isinstance(raw, dict):
            return "整個欄位是物件，不是列的陣列"
        if not isinstance(raw, (list, tuple)):
            return "不是陣列（%s）" % type(raw).__name__
        bad = sorted({type(r).__name__ for r in raw
                      if not isinstance(r, (list, tuple))})
        if bad:
            return "%d/%d 列不是陣列（%s）" % (
                sum(1 for r in raw if not isinstance(r, (list, tuple))),
                len(raw), "、".join(bad[:3]))
        return ""
    if spec.kind == "list" and raw not in (None, "") \
            and not isinstance(raw, (list, tuple)):
        return "不是陣列（%s）" % type(raw).__name__
    if spec.kind in ("text", "mermaid") and isinstance(raw, (list, tuple, dict)):
        return "不是字串（%s）" % type(raw).__name__
    return ""


def _cleanup_tgenie_conversations(provider, log_emit, ok: bool) -> None:
    """跑完就把這次建立的 t-Genie 對話清掉 —— **但只在成功結束時**。

    共用給 `PipelineWorker` 與 `TranslateWorker`：兩者都會在 t-Genie 建立
    掛著 `[URD Studio]` 標記的新對話，側欄塞滿的問題對兩邊是一樣的
    （翻譯至少一次呼叫，逐字稿長的話會拆成好幾批）。**曾經只有
    PipelineWorker 接了這條線** —— 翻譯功能是後來加的，加的時候複製了
    `provider.start/send/close` 那一段，卻漏了這一段，於是每翻譯一次
    側欄就多一個洗不掉的對話，而且不會有任何錯誤訊息（2026-09-18 發現）。

    **失敗時一定要留著。** 那正是最需要回頭看「AI 到底回了什麼」的時候，
    而那時候 `runs/` 裡可能連 response 都還沒落盤。這條件不能拿掉。

    成功時刪掉不會損失任何東西：每一次呼叫的 prompt 與 response 都已經
    寫進 `runs/<ts>/`，那份才是我們真正會拿來除錯的東西。

    三個「絕不」：

    * **絕不中斷呼叫端。** URD／譯文已經產好也存檔了，清不掉只是側欄髒一點。
    * **絕不刪標題不以標記開頭的對話**（那是 `cleanup_conversations` 保證的）。
    * **絕不在使用者關掉這個選項時動手** —— `auto_delete_conversations`。

    必須在 `provider.close()` 之前呼叫：關掉之後任何 locator 都查不到東西。
    呼叫端要保證這件事跟自己的 provider 呼叫一樣，發生在同一個 worker
    thread 上（鐵則 2）——這個函式本身不碰執行緒。
    """
    if not ok:
        if hasattr(provider, "cleanup_conversations"):
            log_emit("info", "這次沒有正常結束，t-Genie 的對話保留著，"
                             "可以回去看 AI 實際回了什麼")
        return
    fn = getattr(provider, "cleanup_conversations", None)
    if fn is None:
        return

    # 開關關著的話要**講出來，而且講出它是哪一個檔案關的**。
    # 個人覆寫檔在第一次執行時就被種到 %LOCALAPPDATA%，之後改隨程式
    # 散佈的預設完全沒有效果 —— 而那是靜默的（換模型時已經吃過一次虧）。
    cfg = getattr(provider, "cfg", None)
    if cfg is not None and not getattr(cfg, "auto_delete_conversations", False):
        hint = ""
        try:
            from ai.tgenie import USER_CONFIG_PATH
            if os.path.exists(USER_CONFIG_PATH):
                hint = ("。你的個人設定檔可能把它關著：%s"
                        "（跑 `python main.py --reset-config` 可還原）"
                        % USER_CONFIG_PATH)
        except Exception:                                       # noqa: BLE001
            pass
        # **這一則要用 warn。** ACTIVITY 預設顯示的是「進度」那一層，
        # info 只出現在「技術細節」裡 —— 使用者根本看不到，
        # 於是他會以為功能沒做（2026-09-02 實際發生）。
        log_emit("warn", "未自動清理 t-Genie 對話"
                         "（auto_delete_conversations = false）%s" % hint)
        return

    try:
        n = fn()
        if n:
            log_emit("info", "已清掉 %d 個本次建立的 t-Genie 對話"
                             "（prompt 與 response 都在 runs/ 裡）" % n)
    except Exception as e:                                      # noqa: BLE001
        # 清不掉不是錯誤：URD／譯文已經產好了，側欄髒一點而已。
        log_emit("warn", "自動清理對話失敗（不影響產出）：%s" % e)


class PipelineWorker(QObject):
    step_started = pyqtSignal(int, str)
    step_progress = pyqtSignal(int, int, int)      # step, done, total
    step_finished = pyqtSignal(int, bool, str)     # step, ok, note
    log = pyqtSignal(str, str)                     # level(info|warn|error), text
    counters = pyqtSignal(dict)
    run_dir_ready = pyqtSignal(str)                # 這一次執行的落盤目錄（絕對路徑）
    # (已完成的 AI 呼叫數, 預估總數)。**進度要用「呼叫數」而不是「步驟數」**：
    # 八個步驟的份量差很多（Extract 是 N 個 chunk、Detail 是 ⌈需求數/3⌉ 批），
    # 按步驟算的進度條會在 25% 卡住半場，那比沒有進度條更讓人焦慮。
    overall = pyqtSignal(int, int)
    terms_proposed = pyqtSignal(object)            # list[glossary.Candidate]，等待使用者確認
    # 確認關卡等到逾時、worker 已經自己往下走了。UI 收到要把對話框關掉 ——
    # 不關的話畫面上留著一個按什麼都沒有作用的對話框。
    terms_timed_out = pyqtSignal()
    finished = pyqtSignal(object)                  # core.project.Project
    failed = pyqtSignal(str)

    def __init__(self, meta: Meta, doc_transcript: Optional[tr.TranscriptDoc],
                 provider: AIProvider,
                 attachments: Optional[List[tr.TranscriptDoc]] = None,
                 qa_docs: Optional[List[tr.TranscriptDoc]] = None,
                 want_intake: bool = False, want_solution: bool = False):
        super().__init__()
        self.meta = meta
        # 要不要順便產出 Intake Form。**預設 False，而且預設值很重要**：
        # URD 才是主產出，附加產出要多花一次 AI 呼叫，不該讓沒要求的人
        # 默默付這個成本。勾選與否是 Upload 頁的個人偏好（settings.want_intake）。
        self.want_intake = bool(want_intake)
        # 要不要順便推測落地方式（Solution Preview）。同上，預設 False。
        self.want_solution = bool(want_solution)
        # `doc_transcript` 收斂型別：單一逐字稿、None、或**一串**逐字稿都吃。
        # 收斂而不是新增第二個參數，是這個檔案既有的做法（§4.3 的 `_ev()` /
        # `_text_of()` 同一個模式）—— 十幾個呼叫端傳的是單數，多加一個參數
        # 只會讓「該傳哪一個」變成新的錯誤來源。
        #
        # 逐字稿可以一份都沒有：使用者手上只有 SOP 沒有訪談時，產出會降級為
        # 「URD 草稿 + 訪談大綱」（§11.6），但流程本身照跑。
        raw = (list(doc_transcript)
               if isinstance(doc_transcript, (list, tuple))
               else [doc_transcript])
        self.transcripts: List[tr.TranscriptDoc] = [t for t in raw if t is not None]
        # **來源代號由這裡權威指派，不採信傳進來的值。** 第二輪的逐字稿是
        # 新解析出來的，`source_id` 預設就是 T1 —— 沿用的話會跟第一輪撞在
        # 一起，而撞號的後果是兩份不同的文字共用一組行號，佐證從此指向錯的
        # 那一份。這件事不會拋錯，所以不能靠呼叫端自律。
        for i, t in enumerate(self.transcripts, 1):
            tr.assign_source(t, "T%d" % i)
        self.attachments: List[tr.TranscriptDoc] = list(attachments or [])
        # 回填的追問表。**走訪談那份提示詞，不走附件那份** —— 它是人在回答
        # 「你要什麼」，不是文件在描述「現在長什麼樣」，所以它可以、也應該
        # 產出痛點與需求（`p1_extract_doc` 那條禁令對它不成立，見 core/qa.py）。
        #
        # 但它**不進 Terms**：追問表是打字產物，不會有「秤重台 -> 陳仲台」
        # 這種同音誤植，跟附件同一個理由。
        self.qa_docs: List[tr.TranscriptDoc] = list(qa_docs or [])
        for i, q in enumerate(self.qa_docs, 1):
            q.kind = "qa"
            q.source_id = q.source_id or ("Q%d" % i)
        # 所有正典文字，供 evidence 驗證按 source_id 分流。
        self.docs: Dict[str, tr.TranscriptDoc] = {}
        for t in self.transcripts:
            self.docs[t.source_id] = t
        for q in self.qa_docs:
            self.docs[q.source_id] = q
        for att in self.attachments:
            self.docs[att.source_id] = att
        self.provider = provider
        self._cancel = False
        self.run_dir = ""
        self.output_lang = lang.get(getattr(meta, "output_lang", "") or lang.DEFAULT)
        self.glossary_path = os.path.join(proj.user_config_dir(), "glossary.json")
        self.glossary_base = proj.resource_path("config", "glossary.json")
        self._terms_event = threading.Event()
        self._terms_result: List[gloss.Candidate] = []
        # 確認關卡最多等幾秒（0 = 不逾時）。UI 讀它來顯示倒數，所以在這裡
        # 一次定案，不要讓兩邊各讀一次設定（中途改了設定兩邊就會對不上）。
        try:
            self.terms_timeout_s = max(0.0, float(settings.get("terms_timeout_min", 10))) * 60
        except (TypeError, ValueError):
            self.terms_timeout_s = 600.0
        # ACTIVITY 的每一行都要落盤（見 `_persist_log`）。run_dir 還沒建好
        # 之前先收在這裡，建好之後一起補寫。
        self._log_buffer: List[tuple] = []
        self.log.connect(self._persist_log)
        self._counts = {"facts": 0, "requirements": 0, "calls": 0}
        # 整條 pipeline 有沒有正常跑完。只有 True 時才自動清理 t-Genie 的
        # 對話 —— 失敗時那些對話是唯一能回頭看「AI 到底回了什麼」的地方。
        self._ok = False
        # 預估的 AI 呼叫總數。開跑前不可能知道確切值（需求條數要等 P2），
        # 所以先給一個保守估計，之後每次知道更準的數字就往上修
        # —— **只往上修，不往下**：進度條倒退比不準更難看。
        #
        # **不可以用 `len(STEPS)`。** 步驟數與呼叫數本來就不相等
        # （Preprocess 一次 AI 都不呼叫），綁在一起的後果是：新增一個步驟
        # 就讓初始估計多算一次呼叫，而「只往上修」讓那個多算的值再也降不
        # 回來 —— 進度條於是永遠停在 8/9，跑完也到不了 100%。
        # 2026-09-18 加 Intake 那一步時當場踩到，`uitest_analysis` 抓到。
        # 這是 §4「不要用字面數字／不要跟步驟數綁在一起」的同一類坑。
        self._calls_total = MIN_AI_CALLS

    # -- 來源 ------------------------------------------------------------
    @property
    def transcript(self) -> Optional[tr.TranscriptDoc]:
        """主逐字稿（T1）。`None` 代表這一次完全沒有訪談（§11.6 的降級模式）。

        保留這個名字是因為 pipeline 裡有十幾處在問「有沒有訪談」，而那個
        問題的答案跟「有幾份」無關。要對每一份做事的地方一律用
        `self.transcripts`。
        """
        return self.transcripts[0] if self.transcripts else None

    def all_chunks(self) -> List[tr.Chunk]:
        """走訪談提示詞的全部 chunk：逐字稿 ＋ 回填的追問表。

        每一段自己帶著行號（第二輪是 `T2-0007`、追問表是 `Q1-0003`），
        所以 P1 擷取出來的 `line_ref` 天生就分得出是哪一份來源 ——
        不需要在提示詞裡另外交代，也不需要 AI 填對 `source_id`
        （§4.3 說過它常漏填）。
        """
        return [ck for t in (self.transcripts + self.qa_docs) for ck in t.chunks()]

    # -- 控制 ------------------------------------------------------------
    def cancel(self):
        self._cancel = True

    def _check(self):
        if self._cancel:
            raise InterruptedError("使用者取消")

    def set_terms(self, candidates: List[gloss.Candidate]):
        """由 UI 執行緒呼叫，交回使用者確認後的候選詞並喚醒 worker。"""
        self._terms_result = candidates or []
        self._terms_event.set()

    # -- 單次 AI 呼叫（含 repair 與落盤） --------------------------------
    def _call(self, prompt: str, tag: str) -> Optional[Any]:
        self._check()
        prompt, over = _fit(prompt)
        if over:
            self.log.emit("warn", "%s 提示詞超過預算 %d 字，已截斷尾端資料 %d 字。"
                                  "若經常發生，請調小 core.transcript.CHUNK_CHARS。"
                          % (tag, PROMPT_BUDGET, over))
        self._counts["calls"] += 1
        self.counters.emit(dict(self._counts))
        self._emit_overall()
        raw = ""
        for attempt in range(2):
            try:
                raw = self.provider.send(prompt, tag=tag, new_conversation=(attempt == 0))
            except ProviderError:
                raise
            except Exception as e:                      # noqa: BLE001
                self.log.emit("warn", "%s 呼叫失敗（第 %d 次）：%s" % (tag, attempt + 1, e))
                continue
            self._dump(tag, prompt, raw, attempt)
            data, err = contract.parse(raw)
            if err is None:
                return data
            self.log.emit("warn", "%s 回應格式不合約：%s，進行修補回合" % (tag, err))
            prompt = contract.repair_prompt(err)
        self.log.emit("error", "%s 連續失敗，該段落將標為 Missing" % tag)
        return None

    def _persist_log(self, level: str, text: str):
        """把 ACTIVITY 的每一行寫進 `runs/<ts>/ACTIVITY.log`。

        最有價值的線索全部是 warn（「形狀不合約」「流程圖補上 N 個起訖節點」
        「模型選擇 selector 失效」），它們以前只活在 Processing 頁的畫面上 ——
        要嘛截圖、要嘛手抄，兩種都會掉字，而且不會有人發現掉了哪一行。

        prompt 與 response 早就落盤了，唯獨**我們自己對這次執行的判讀**
        沒有。這一行補上它，跑完之後直接看檔案就有完整記錄，不必回頭翻
        Processing 頁的畫面。

        寫檔失敗一律吞掉：這是診斷用的附帶產物，不值得讓它中斷一條已經
        跑到一半的 pipeline。
        """
        import time
        line = "%s [%s] %s" % (time.strftime("%H:%M:%S"), level.upper(), text)
        if not self.run_dir:
            self._log_buffer.append(line)
            return
        try:
            with open(os.path.join(self.run_dir, "ACTIVITY.log"),
                      "a", encoding="utf-8") as f:
                for buffered in self._log_buffer:
                    f.write(buffered + "\n")
                self._log_buffer.clear()
                f.write(line + "\n")
        except OSError:
            pass

    def _dump(self, tag: str, prompt: str, raw: str, attempt: int):
        if not self.run_dir:
            return
        try:
            base = os.path.join(self.run_dir, "%s_%d" % (tag, attempt))
            with open(base + "_prompt.txt", "w", encoding="utf-8") as f:
                f.write(prompt)
            with open(base + "_response.txt", "w", encoding="utf-8") as f:
                f.write(raw)
        except OSError:
            pass

    # -- 主流程 ----------------------------------------------------------
    def run(self):
        try:
            self.run_dir = proj.new_run_dir()
            # 每一次執行的 ACTIVITY 第一行就是版本。使用者回報問題時貼的
            # 通常是這一段，有了它才不會拿舊版的行為來討論新版的程式碼。
            from core.version import stamp
            self.log.emit("info", stamp())
            # 路徑一定要寫成絕對路徑，而且講清楚它不在程式目錄 ——
            # 可寫資料一律走 user_dir()（鐵則 8），但使用者只會去程式旁邊找。
            self.log.emit("info", "執行紀錄（不在程式目錄，按下方「開啟執行紀錄」）：%s"
                          % self.run_dir)
            # 保留上限要講出來。靜默刪掉舊紀錄的話，之後有人回頭找上個月那一次
            # 會以為是程式弄丟了；講一句就知道那是設計，而且知道去哪裡改。
            _keep = proj.settings_runs_keep()
            if _keep > 0:
                self.log.emit("info", "只保留最近 %d 次執行紀錄（settings.json 的 runs_keep）"
                              % _keep)
            self.run_dir_ready.emit(self.run_dir)
            self.provider.start()
            doc = URDDocument.blank(self.meta)
            # 記下這一次用到的所有輸入。UI 與匯出都靠它判斷哪些內容
            # 只有文件佐證（要標「未經訪談確認」），以及整份是不是只是草稿。
            for t in self.transcripts:
                doc.sources.append(Source(id=t.source_id,
                                          kind=SRC_KIND_INTERVIEW,
                                          title=t.filename,
                                          round_no=max(1, int(t.round_no or 1))))
            for q in self.qa_docs:
                doc.sources.append(Source(id=q.source_id, kind=SRC_KIND_QA,
                                          title=q.filename,
                                          round_no=max(1, int(q.round_no or 1))))
            for att in self.attachments:
                doc.sources.append(Source(id=att.source_id, kind=att.kind or SRC_KIND_DOCUMENT,
                                          title=att.filename))

            # ---- 0 Preprocess ----
            self.step_started.emit(ST_PRE, STEPS[ST_PRE][0])
            chunks = self.all_chunks()
            # 切完就知道 Extract 要幾次呼叫，可以給出第一個像樣的預估：
            # 逐字稿段數 + 附件段數 + Consolidate + Detail（先估 2 批）
            # + Narrative + Roles + Review。Detail 的實際批數等 P2 收斂完才知道。
            self._plan(len(chunks) + sum(len(a.chunks()) for a in self.attachments)
                       + 1 + 2 + 3 + (1 if self.want_intake else 0)
                       + (1 if self.want_solution else 0))
            self.log.emit("info", "逐字稿 %d 份、共 %d 行 / %d 字，切為 %d 段"
                                  "（語言：%s，輸出：%s）"
                          % (len(self.transcripts),
                             sum(len(t.lines) for t in self.transcripts),
                             sum(t.char_count for t in self.transcripts),
                             len(chunks),
                             lang.label_of(self.transcript.language if self.transcript else ""),
                             self.output_lang.label))
            # 每一份各報一行。多輪訪談時使用者最需要確認的就是「兩份都讀進去了
            # 嗎、各自掛在哪個代號上」—— 只印總數的話那件事看不出來。
            for t in self.transcripts:
                self.log.emit("info", "　%s（第 %d 輪）%s：%d 行%s"
                              % (t.source_id, max(1, int(t.round_no or 1)),
                                 t.filename, len(t.lines),
                                 ("，已遮罩 %d 處" % len(t.mask_table))
                                 if t.mask_table else ""))
            for q in self.qa_docs:
                self.log.emit("info", "　%s 追問表 %s：%d 題有答案%s"
                              % (q.source_id, q.filename, len(q.lines),
                                 ("，已遮罩 %d 處" % len(q.mask_table))
                                 if q.mask_table else ""))
            for att in self.attachments:
                self.log.emit("info", "參考附件 %s：%d 行%s"
                              % (att.filename, len(att.lines),
                                 ("，已遮罩 %d 處" % len(att.mask_table))
                                 if att.mask_table else ""))
            # **判斷「有沒有人講過」要看逐字稿與追問表兩者。** 只看逐字稿的話，
            # 一份填滿答案的追問表會被說成「沒有訪談」—— 那是反過來說謊：
            # 那些答案確實是人回答的（見 core/qa.py 對 SRC_KIND_QA 的說明）。
            if not self.transcripts and not self.qa_docs:
                self.log.emit(
                    "warn", "沒有訪談逐字稿，本次產出為「URD 草稿＋訪談大綱」："
                            "只有文件佐證的欄位會標示「待訪談確認」，不計入完整度。")
            elif not self.transcripts:
                self.log.emit(
                    "info", "本次沒有逐字稿，人的說法來自回填的追問表。"
                            "追問表算訪談級佐證，但匯出時會標明是「追問表」而不是逐字稿。")
            # 步驟的 note 會同時出現在左側步驟列與「進度」層。附件的資訊
            # **必須出現在這裡**，不能只寫進技術 log —— 使用者加了參考資料卻
            # 在整個執行畫面看不到它，就無從確認到底有沒有被讀進去，
            # 而「已遮罩 N 處」正是他最需要看到的一行。
            pre_note = ui_text("%d 段") % len(chunks)
            if len(self.transcripts) > 1:
                pre_note += ui_text("　＋ 逐字稿 %d 份") % len(self.transcripts)
            if self.qa_docs:
                pre_note += ui_text("　＋ 追問表 %d 份（%d 題有答案）") % (
                    len(self.qa_docs), sum(len(q.lines) for q in self.qa_docs))
            if self.attachments:
                n_mask = sum(len(a.mask_table) for a in self.attachments)
                pre_note += ui_text("　＋ 參考資料 %d 份") % len(self.attachments)
                if n_mask:
                    pre_note += ui_text("（已遮罩 %d 處）") % n_mask
            self.step_finished.emit(ST_PRE, True, pre_note)

            # ---- 0.5 Terms（AI 提案 -> 本地守門 -> 使用者確認 -> 本地套用）----
            self.step_started.emit(ST_TERMS, STEPS[ST_TERMS][0])
            # 沒有逐字稿就沒有語音誤植的問題，整步跳過。附件是打字產物，
            # 不會有「秤重台 -> 陳仲台」這種同音錯字。
            n_applied = self._run_terms() if self.transcript is not None else 0
            if self.transcripts:
                chunks = self.all_chunks()             # 文字已變動，重新切分
            self.step_finished.emit(
                ST_TERMS, True,
                ui_text("%d 處校正") % n_applied if n_applied else ui_text("無需校正"))

            # ---- 1 Extract（map）----
            self.step_started.emit(ST_EXTRACT, STEPS[ST_EXTRACT][0])
            facts: List[dict] = []
            for i, ck in enumerate(chunks):
                self.step_progress.emit(ST_EXTRACT, i, len(chunks))
                p = load_prompt("p1_extract", chunk=ck.as_text(), chunk_no=i + 1,
                                chunk_total=len(chunks), first_ref=ck.first_ref,
                                last_ref=ck.last_ref,
                                output_lang=self.output_lang.prompt_name)
                d = self._call(p, "p1_extract_%02d" % i)
                if d:
                    facts.append(d)
                    self._counts["facts"] = sum(
                        len(v) for f in facts for v in f.values() if isinstance(v, list))
                    self.counters.emit(dict(self._counts))
                else:
                    self.log.emit("warn", "第 %d 段擷取失敗，已略過" % (i + 1))
            # 逐字稿貢獻了幾段。附件的 facts 接在後面 append，
            # P4 靠這個界線分辨「這則事實是人講的還是文件寫的」。
            iv_facts = len(facts)

            # ---- 1b Extract（參考附件）----
            # 附件走另一份提示詞：文件沒有痛點也沒有需求，硬要它擠出來
            # 會產生一條沒有人要求過的需求（§11.5）。
            doc_chunks = [(att, ck) for att in self.attachments
                          for ck in att.chunks()]
            for j, (att, ck) in enumerate(doc_chunks):
                self.step_progress.emit(ST_EXTRACT, len(chunks) + j,
                                        len(chunks) + len(doc_chunks))
                # 現況記載 vs 有人提出的需求 —— 只有這一條規則不同。
                variant = ("reqdoc" if att.kind == SRC_KIND_REQDOC
                           else "document")
                p = load_prompt("p1_extract_doc",
                                wants_rule=load_rule("wants_" + variant),
                                wants_note=load_rule("note_" + variant),
                                chunk=ck.as_text(),
                                chunk_no=j + 1, chunk_total=len(doc_chunks),
                                first_ref=ck.first_ref, last_ref=ck.last_ref,
                                source_id=att.source_id, doc_title=att.filename,
                                output_lang=self.output_lang.prompt_name)
                d = self._call(p, "p1_extract_doc_%s_%02d" % (att.source_id, j))
                if d:
                    # **只對「現況記載」剝掉痛點與需求。** 使用者標成
                    # 「有人提出的需求」的檔案，那兩項正是我們要的東西 ——
                    # 照舊剝掉的話，模型做對了卻被我們刪掉，而且會 log 成
                    # 「AI 違規」（2026-09-15 改掉的就是這個反過來的訊號）。
                    facts.append(d if att.kind == SRC_KIND_REQDOC
                                 else self._strip_doc_wants(d, att.filename))
                else:
                    self.log.emit("warn", "附件 %s 第 %d 段擷取失敗，已略過"
                                  % (att.filename, j + 1))
            total_chunks = len(chunks) + len(doc_chunks)
            self.step_progress.emit(ST_EXTRACT, total_chunks, total_chunks)
            ev_stats = self._verify_facts(facts)
            self.log.emit("info", evcheck.summarize(ev_stats))
            if ev_stats.get(evcheck.VERIFIED_FAILED):
                self.log.emit("warn", "有 %d 則引文無法對回逐字稿，已標記為未驗證"
                              % ev_stats[evcheck.VERIFIED_FAILED])
            ex_note = ui_text("%d/%d 段成功") % (len(facts), total_chunks)
            if doc_chunks:
                # 分開講逐字稿與參考資料，否則「2/2 段成功」看不出來
                # 那個 2 裡面有沒有他剛剛附上的 SOP。
                ex_note = ui_text("逐字稿 %d 段　＋ 參考資料 %d 段　·　%d/%d 成功") % (
                    len(chunks), len(doc_chunks), len(facts), total_chunks)
            self.step_finished.emit(ST_EXTRACT, bool(facts), ex_note)
            if not facts:
                raise RuntimeError("所有片段都擷取失敗，請檢查 AI 連線設定")
            # 緊湊格式：indent=1 在英文逐字稿上會多出 15-20% 的空白，
            # 那正好是把 p3a / p3b 推過預算的原因。提示詞是機器輸入，
            # 可讀性由 runs/ 裡的 response 檔負責，不需要在這裡花預算。
            facts_json = json.dumps(facts, ensure_ascii=False, separators=(",", ":"))

            # ---- 2 Consolidate（reduce）----
            self.step_started.emit(ST_CONSOLIDATE, STEPS[ST_CONSOLIDATE][0])
            d = self._call(load_prompt("p2_consolidate", facts=facts_json,
                                          priority_labels=priority.scheme().prompt_hint(),
                                          doc_rule=self._p2_doc_rule(),
                                          output_lang=self.output_lang.prompt_name), "p2_consolidate")
            reqs = (d or {}).get("requirements", []) if isinstance(d, dict) else []
            for r in reqs:
                req = Requirement.from_dict(r)
                if not req.id:
                    req.id = doc.next_requirement_id()
                req.source = _norm_source(req.source, schema.SRC_EXTRACTED)
                req.confidence = _norm_conf(req.confidence)
                req.priority, req.priority_rank = _norm_priority(req.priority)
                doc.requirements.append(req)
            for r in doc.requirements:
                r.evidence, _ = evcheck.verify_all(r.evidence, self.docs)
                # 需求的 source 預設就是 extracted（見上面的 _norm_source），
                # 所以沒填 source 的需求會一路掛著綠標籤 —— 同一道守門要在
                # 這裡再做一次，否則整份需求清單是這條規則的漏洞。
                r.source = _demote_unbacked(r, r.id or "需求", self.log)
            self._warn_doc_only_reqs(doc)
            self._counts["requirements"] = len(doc.requirements)
            self.counters.emit(dict(self._counts))
            self.step_finished.emit(ST_CONSOLIDATE, bool(doc.requirements),
                                   ui_text("%d 條需求") % len(doc.requirements))

            # ---- 3 Requirement Detail ----
            self.step_started.emit(ST_DETAIL, STEPS[ST_DETAIL][0])
            req_brief = json.dumps(
                [{"id": r.id, "item": r.item, "description": r.description,
                  "priority": r.priority} for r in doc.requirements],
                ensure_ascii=False, separators=(",", ":"))
            batches = [doc.requirements[i:i + DETAIL_BATCH]
                       for i in range(0, len(doc.requirements), DETAIL_BATCH)] or []
            # 現在知道需求有幾條了，把估計換成實際值（Detail 批數 + 後面三步）。
            self._plan(len(batches) + 3)
            ok_detail = 0
            for bi, batch in enumerate(batches):
                self.step_progress.emit(ST_DETAIL, bi, len(batches))
                ids = ", ".join(r.id for r in batch)
                d = self._call(load_prompt("p3a_detail", req_ids=ids, requirements=req_brief,
                                           facts=facts_json,
                                           output_lang=self.output_lang.prompt_name), "p3a_detail_%02d" % bi)
                details = (d or {}).get("details", {}) if isinstance(d, dict) else {}
                for r in batch:
                    dd = details.get(r.id)
                    if not isinstance(dd, dict):
                        continue
                    for k in ("scenario_description", "roles", "preconditions", "main_flow",
                              "exception_flow", "acceptance_criteria", "data_fields",
                              "dependencies", "flow_mermaid"):
                        if k in dd and dd[k]:
                            setattr(r, k, dd[k])
                    ok_detail += 1
            self.step_progress.emit(ST_DETAIL, len(batches), len(batches))
            self.step_finished.emit(ST_DETAIL, ok_detail > 0,
                                   ui_text("%d/%d 條展開") % (ok_detail, len(doc.requirements)))

            # ---- 4 Narrative ----
            self.step_started.emit(ST_NARRATIVE, STEPS[ST_NARRATIVE][0])
            d = self._call(load_prompt("p3b_narrative", requirements=req_brief, facts=facts_json,
                                       output_lang=self.output_lang.prompt_name),
                           "p3b_narrative")
            n_ok = self._apply_fields(doc, d, ["background", "purpose_objective", "business_kpi",
                                               "as_is_narrative", "as_is_flow", "to_be_narrative",
                                               "to_be_flow", "gap_summary"])
            self.step_finished.emit(ST_NARRATIVE, n_ok > 0, ui_text("%d 欄位") % n_ok)

            # ---- 5 Roles & NFR ----
            self.step_started.emit(ST_ROLES, STEPS[ST_ROLES][0])
            d = self._call(load_prompt("p3c_roles_nfr", facts=facts_json,
                                       output_lang=self.output_lang.prompt_name), "p3c_roles_nfr")
            n_ok = self._apply_fields(doc, d, ["roles", "in_scope", "out_of_scope", "nfr_access",
                                               "nfr_security", "nfr_performance", "nfr_availability"])
            self.step_finished.emit(ST_ROLES, n_ok > 0, ui_text("%d 欄位") % n_ok)

            # ---- 6 Review ----
            self.step_started.emit(ST_REVIEW, STEPS[ST_REVIEW][0])
            # 追問題數由**缺口數**決定，不由分數決定：分數會飄，缺口不會。
            # 一場訪談實際問得完 8–12 題，所以上限 12 —— 丟 30 題給使用者
            # 等於什麼都沒給。
            #
            # 我們要的就是 UI 與匯出那一份大綱的同一個數字，所以直接呼叫
            # `outline_gaps()`，不另外拿 completeness 的統計換算 ——
            # 兩個數字平常相等，但一旦分歧就是「畫面說 12 項、提示詞說 9 項」
            # 這種沒人會發現的不一致。局部 import：`export.render` 只依賴 core，
            # 但放在模組層會讓 ai → export 的相依在 import 時就成立，沒必要。
            from export.render import outline_gaps
            gaps = outline_gaps(doc)
            gap_count = len(gaps)
            review_kw = dict(coverage=completeness.local_coverage(doc),
                             gap_count=gap_count,
                             gap_list=_gap_digest(gaps),
                             aspects=aspect.scheme().prompt_list(),
                             question_quota=max(3, min(12, gap_count)),
                             output_lang=self.output_lang.prompt_name)
            # 模板佔掉多少由實際長度決定，剩下的全部給資料。不留這一步的話，
            # 超過預算時 `_fit()` 會從提示詞尾端砍 —— 而尾端正好是這兩段資料。
            full_urd, _c1 = _urd_digest(doc, limit=10 ** 9)
            full_facts, _c2 = _facts_digest(facts, iv_facts, limit=10 ** 9)
            urd_limit, facts_limit = _share_budget(
                PROMPT_BUDGET - 120 - len(load_prompt("p4_review", urd="", facts="", **review_kw)),
                len(full_urd), len(full_facts))
            review_urd, urd_cut = _urd_digest(doc, limit=urd_limit)
            review_facts, facts_cut = _facts_digest(facts, iv_facts, limit=facts_limit)
            if urd_cut or facts_cut:
                self.log.emit("warn", "Review 的輸入過長（%s），較長的內容只送了前段，已標「未完」"
                              % "、".join([n for n, c in (("URD", urd_cut),
                                                          ("原始事實", facts_cut)) if c]))
            d = self._call(load_prompt("p4_review", urd=review_urd, facts=review_facts,
                                       **review_kw), "p4_review")
            # Intake 與 Solution 的模板不一樣，維持各自原本的摘要長度。
            urd_txt = _urd_digest(doc)[0]
            facts_txt = _facts_digest(facts, iv_facts)[0]
            self._apply_review(doc, d)
            self.counters.emit(dict(self._counts))
            self.step_finished.emit(ST_REVIEW, bool(d), "Score %d" % doc.analysis.total)

            # ---- 7 Intake Form（選配）----
            intake_form = None
            if self.want_intake:
                intake_form = self._run_intake(doc, urd_txt, facts_txt)

            # ---- 8 Solution Preview（選配）----
            solution_preview = None
            if self.want_solution:
                solution_preview = self._run_solution(doc, urd_txt, facts_txt)

            # ---- 收尾 ----
            self._normalize_flows(doc)
            self._check_output_lang(doc)
            # `others` 帶著附件（與日後的第二份逐字稿、回填的追問表）的正典
            # 文字一起存檔。少了它，`.urdproj` 就不是一組自足的證據集 ——
            # 重新開啟之後 `D1-0042` 這種行號再也對不回原文（鐵則 13）。
            p = proj.Project(doc=doc, transcript=self.transcript,
                             others=(list(self.transcripts[1:]) + list(self.qa_docs)
                                     + list(self.attachments)),
                             intake=intake_form,
                             solution=solution_preview,
                             run_dir=self.run_dir)
            p.save()
            ds = completeness.compute(doc)
            self.log.emit("info", completeness.summary_line(ds))
            self._ok = True
            self.finished.emit(p)

        except InterruptedError:
            # **這一則走 `ui_text()`。** `failed` 的內容會直接顯示在
            # Processing 頁的副標上（`set_failed()` 的 `h_sub`），所以它是
            # 介面字串，不是 log ——「已取消」出現在英文介面裡是使用者
            # 2026-09-18 回報的第二件事。
            #
            # 下面兩支**刻意不翻**：那是例外訊息與 provider 的錯誤內容，
            # 翻了會對不回原始碼，而讀它的人是我們，不是使用者（§engine
            # 開頭對 `ui_text` 的說明）。
            self.failed.emit(ui_text("已取消"))
        except ProviderError as e:
            self.failed.emit(str(e))
        except Exception as e:                                  # noqa: BLE001
            self.log.emit("error", traceback.format_exc(limit=3))
            self.failed.emit("%s: %s" % (type(e).__name__, e))
        finally:
            self._auto_cleanup()
            try:
                self.provider.close()
            except Exception:                                   # noqa: BLE001
                pass

    def _plan(self, extra: int):
        """把「還會有幾次呼叫」加進預估總數。

        每一段流程一知道自己的份量就呼叫它（切完 chunk、收斂完需求）。
        只往上加：進度條倒退會讓人以為程式出錯了。
        """
        self._calls_total = max(self._calls_total, self._counts["calls"] + extra)
        self._emit_overall()

    def _emit_overall(self):
        done = self._counts["calls"]
        self.overall.emit(done, max(self._calls_total, done))

    # -- P6 Intake Form ----------------------------------------------------
    def _run_intake(self, doc: URDDocument, urd_txt: str, facts_txt: str):
        """把這次分析整理成一張送 IT 的 Intake Form。**只在使用者勾選時跑。**

        設計上刻意是**獨立的一步，而不是塞進 P1/P3 的提示詞**：

        * 沒勾的人，核心 pipeline 一行都沒動 —— URD 的品質完全不受這個
          附加功能影響。2026-09-04 擱置這件事時，評估的成本正是「要動
          P1/P3 的提示詞架構」，那個成本現在不必付。
        * 它讀的是**已經收斂好的 URD ＋ 原始事實**（跟 P4 同一組輸入），
          所以拿得到全部的資訊，卻不需要更早介入。

        **失敗絕不中斷 pipeline**（鐵則 3）：URD 已經產好了，Intake Form
        產不出來就回 None，使用者照樣拿得到主產出。
        """
        from core import intake as intake_mod
        self.step_started.emit(ST_INTAKE, STEPS[ST_INTAKE][0])

        # **沒有訪談就不產這張單子**，即使使用者勾了。
        #
        # Intake Form 問的是「這是什麼問題、影響多大、誰要批」——
        # `pain_points`、`benefit_kpi`、期望時程**全部是人的判斷**，
        # 而文件只說得出現況（§11.5 的認知範疇分界：SOP 告訴你流程現在
        # 長什麼樣，不告訴你誰覺得哪裡不好、想改成什麼）。
        #
        # 硬產出來的後果比留白嚴重得多：那張單子會被送進 IT 的收件流程，
        # 而收單的人**沒有工具可以查證**，會把它當成「有人提出過這個需求」。
        # 這正是 §11.6 禁止的「變弱而畫面照舊」。
        #
        # 這時候使用者真正該拿的是訪談大綱（§11.6a），那個已經在
        # AI Analysis 分頁，而且 Export 頁會主動指出來。
        if not doc.has_interview():
            self.log.emit("warn", "本次沒有訪談逐字稿，不產出 Intake Form —— "
                                  "那張單子的痛點、效益與期望時程都是人的判斷，"
                                  "文件佐證不出來。請先用訪談大綱問過再送單")
            self.step_finished.emit(ST_INTAKE, False, ui_text("略過（沒有訪談）"))
            return None

        try:
            d = self._call(load_prompt(
                "p6_intake",
                urd=urd_txt,
                facts=facts_txt,
                scope_options="\n".join("- " + o for o in intake_mod.scope_options()),
                pain_point_options="\n".join(
                    "- " + o for o in intake_mod.pain_point_options()),
                quotes=_quote_digest(doc),
                output_lang=self.output_lang.prompt_name), "p6_intake")
        except InterruptedError:
            raise
        except Exception as e:                                  # noqa: BLE001
            self.log.emit("warn", "Intake Form 產生失敗（不影響 URD）：%s" % e)
            self.step_finished.emit(ST_INTAKE, False, "略過")
            return None
        if not isinstance(d, dict):
            self.log.emit("warn", "Intake Form 沒有回傳可用的內容，這一份略過")
            self.step_finished.emit(ST_INTAKE, False, "略過")
            return None

        form = self._build_intake(doc, d)
        n = sum(1 for v in (form.background, form.request, form.scope, form.pain_points,
                            form.benefit_kpi) if v)
        self.step_finished.emit(ST_INTAKE, True, ui_text("%d 欄位") % n)
        return form

    def _build_intake(self, doc: URDDocument, data: dict):
        """把 AI 回的內容收斂成 `IntakeForm`。**本地守門，不採信提示詞。**

        兩件事一定要在這裡做（鐵則 6：能本地驗證的就不要問 AI）：

        1. **`scope` 與 `pain_points` 只收詞彙表裡有的選項。** 它們是 IT 端
           認得的固定詞彙，AI 自己造一個近似詞（`Taiwan Region`、`All HR
           Department`）不會拋錯，只會讓收單系統對不上。認不得的值不丟掉，
           改成 Others 那一組 —— 內容可能是對的，只是不在清單裡。
        2. **`wish_priority` 與 `approving_manager` 一律清空。** 提示詞已經
           明文禁止，但提示詞不是保證（§4.3）；這兩個欄位是送件的人自己要
           下的判斷，AI 填了會讓使用者以為「有人講過」。這跟 `_strip_doc_wants()`
           是同一個模式：本地丟掉兩個 key 是純運算，沒有理由交給 AI 自律。
        """
        from core import intake as intake_mod
        from core.intake import IntakeForm, IntakeMeta

        def _texts(raw, limit):
            out = []
            for x in (raw if isinstance(raw, (list, tuple)) else [raw]):
                s = _text_of(x).strip()
                if s:
                    out.append(s)
            return out[:limit]

        def _pick(raw, options):
            """回傳 (清單裡認得的, 認不得的)。比對忽略大小寫與前後空白，
            但**回傳詞彙表的原始寫法** —— 大小寫不同的同一個選項送到 IT
            端可能就對不上了。"""
            known, others = [], []
            by_norm = {o.strip().lower(): o for o in options}
            for s in _texts(raw, 12):
                hit = by_norm.get(s.strip().lower())
                if hit is not None:
                    if hit not in known:
                        known.append(hit)
                elif s not in others:
                    others.append(s)
            return known, others

        scope_ok, scope_other = _pick(data.get("scope"), intake_mod.scope_options())
        pain_ok, pain_other = _pick(data.get("pain_points"),
                                    intake_mod.pain_point_options())
        if scope_other or pain_other:
            self.log.emit("info", "Intake Form 有 %d 項不在詞彙表裡，已歸到 Others"
                          % (len(scope_other) + len(pain_other)))

        form = IntakeForm(
            meta=IntakeMeta(title=doc.meta.title,
                            requestor_name=doc.meta.requestor_name),
            background=_texts(data.get("background"), 3),
            request=_texts(data.get("request"), intake_mod.REQUEST_POINT_COUNT),
            scope=scope_ok + scope_other,
            pain_points=pain_ok + pain_other,
            benefit_kpi=_texts(data.get("benefit_kpi"),
                               intake_mod.KPI_POINT_COUNT),
            wish_hris_integration=_text_of(data.get("wish_hris_integration")).strip(),
            wish_lifecycle_implementation=_text_of(
                data.get("wish_lifecycle_implementation")).strip(),
        )
        # **這兩個永遠是空的**，由人在 Intake Form 分頁自己填。
        # AI 違規回傳時要 log —— 那是唯一會發現「模型開始不聽話」的管道。
        if str(data.get("wish_priority") or "").strip() \
                or str(data.get("approving_manager") or "").strip():
            self.log.emit("warn", "Intake Form：模型回傳了優先序或核決主管，"
                                  "已在本地清空（那兩欄由送件的人自己填）")
        form.wish_priority = ""
        form.approving_manager = ""
        form.provenance = self._intake_provenance(doc, form, data.get("sources"))
        return form

    def _intake_provenance(self, doc: URDDocument, form, raw) -> dict:
        """每一欄的來源。**Extracted 要靠本地驗證掙來，不是 AI 說了算。**

        規則（與 URD 欄位同一條鐵則 5，驗證走同一支 `verify_all()`）：

        * 欄位是空的 -> missing（不管 AI 說了什麼）
        * AI 說 extracted，而且至少一句引文**對得回訪談原文** -> extracted
        * 對得回的引文全部來自參考文件 -> unconfirmed（文件說的是現況，
          不是有人提出的要求，§11.5）
        * 其餘一律 inferred —— 包含「AI 說 extracted 但引文一句都對不回去」，
          那種情況要 log：那是唯一會發現模型在湊引文的管道

        對不回去的引文**不刪**，標 `verified=False` 留著（§4.2a：使用者有權
        知道 AI 的依據站不住腳），畫面只把對得回的那幾句當佐證。
        """
        from core import intake as intake_mod
        raw = raw if isinstance(raw, dict) else {}
        out, faked = {}, []
        for key in intake_mod.INTAKE_TRACED:
            val = getattr(form, key)
            if not (val.strip() if isinstance(val, str) else val):
                out[key] = {"source": intake_mod.ST_MISSING, "evidence": []}
                continue
            item = raw.get(key) if isinstance(raw.get(key), dict) else {}
            claim = _norm_source(item.get("source"))
            evs, _st = evcheck.verify_all(_ev(item.get("evidence")), self.docs)
            good = evcheck.cited(evs)
            if claim == schema.SRC_EXTRACTED and good:
                kinds = doc.evidence_kinds(good)
                src = (intake_mod.ST_UNCONFIRMED if kinds == {schema.SRC_KIND_DOCUMENT}
                       else intake_mod.ST_EXTRACTED)
            else:
                if claim == schema.SRC_EXTRACTED:
                    faked.append(key)
                src = intake_mod.ST_INFERRED
            out[key] = {"source": src, "evidence": [asdict(e) for e in evs]}
        if faked:
            self.log.emit("warn", "Intake Form：%s 標成 extracted 但引文對不回原文，"
                                  "已降為 inferred" % "、".join(faked))
        return out

    # -- P7 Solution Preview -----------------------------------------------
    def _run_solution(self, doc: URDDocument, urd_txt: str, facts_txt: str):
        """推測這個需求的落地方式。**只在使用者勾選時跑。**

        形狀完全比照 P6（獨立一步、不動核心提示詞、失敗不中斷）。差別只有
        一個，而且是最重要的那個：**它的產出不可追溯**，所以絕對不進
        `URDDocument`，只存在 `Project.solution`（見 `core/solution.py` 開頭）。

        **沒有訪談就不跑**，即使勾了。理由與 Intake Form 同一條（§11.5 的
        認知範疇分界）：只有一份 SOP 的時候，沒有任何人提出過需求，
        而「該找誰把這件事做掉」預設了「有人要求把它做掉」。
        對著一份現況說明推測落地方式，等於替一個不存在的需求安排負責人。
        """
        from core import solution as sol
        self.step_started.emit(ST_SOLUTION, STEPS[ST_SOLUTION][0])

        if not doc.has_interview():
            self.log.emit("warn", "本次沒有訪談逐字稿，不推測落地方式 —— "
                                  "參考文件說明的是流程現在長什麼樣，"
                                  "沒有人提出過需求，也就沒有「該找誰做」這件事")
            self.step_finished.emit(ST_SOLUTION, False, ui_text("略過（沒有訪談）"))
            return None

        constraints = sol.env_constraints()
        if not constraints:
            # 不中止：沒有限制清單也推測得出解法，只是少了一層公司脈絡。
            # 但要講出來 —— 使用者看到 constraints 一片空白時，會分不出
            # 「AI 覺得沒有限制會影響」與「清單根本是空的」。
            self.log.emit("warn", "公司環境限制清單是空的（config/%s），"
                                  "落地方式只會考慮一般性條件"
                          % sol.CONSTRAINTS_FILE)
        try:
            d = self._call(load_prompt(
                "p7_solution",
                urd=urd_txt,
                facts=facts_txt,
                routes=sol.scheme().prompt_block(),
                constraints="\n".join("- " + c for c in constraints) or "（未設定）",
                output_lang=self.output_lang.prompt_name), "p7_solution")
        except InterruptedError:
            raise
        except Exception as e:                                  # noqa: BLE001
            self.log.emit("warn", "落地方式推測失敗（不影響 URD）：%s" % e)
            self.step_finished.emit(ST_SOLUTION, False, "略過")
            return None
        if not isinstance(d, dict):
            self.log.emit("warn", "落地方式沒有回傳可用的內容，這一份略過")
            self.step_finished.emit(ST_SOLUTION, False, "略過")
            return None

        sp = self._build_solution(d, constraints)
        if sp.is_empty():
            self.log.emit("warn", "落地方式的內容全是空的，這一份略過")
            self.step_finished.emit(ST_SOLUTION, False, "略過")
            return None
        self.step_finished.emit(ST_SOLUTION, True,
                                # 步驟備註是介面文字，跟著介面語系（英文介面下印
                                # 「HRDS 小工具」是 2026-09-22 驗語言時抓到的）。
                                sol.scheme().label(sp.route, i18n.current()))
        return sp

    def _build_solution(self, data: dict, constraints):
        """把 AI 回的內容收斂成 `SolutionPreview`。**三道本地守門。**

        0. **路線在本地照分流順序決定**（`sol.decide()`）：AI 只回答四個是非題，
           第一個「是」就是路線。第 2、3 題答「是」卻點不出清單裡的工具，改判為否
           （`sol.gate_answers()`）；AI 自己挑的路線跟它的回答不一致時照順序改正並 log。
        1. **（舊格式）`route` 只收詞彙表裡的 key**，認不出來落 `other` 並保留原文。
           猜錯的代價是使用者拿著「去找 IT」的結論去找 IT，
           而那件事其實他自己就做得到。
        2. **所有自由文字都要清掉行號。** 這一區沒有任何點得回去的東西，
           印一個 `L0042` 等於宣稱有佐證（`core/solution.strip_refs()`）。
        3. **`constraints` 只收清單裡一字不差的條目。** AI 對公司內部環境
           沒有第一手知識，自己編一條出來會被使用者當成事實帶進會議 ——
           這跟 `_strip_doc_wants()` / `_build_intake()` 清空兩個人工欄位
           是同一個模式：提示詞已經禁止，但提示詞不是保證（§4.3）。
        """
        from core import solution as sol

        dirty = [0]

        def _clean(s: str) -> str:
            if sol.has_ref(s):
                dirty[0] += 1
            return sol.strip_refs(s)

        def _texts(raw, limit):
            out = []
            for x in (raw if isinstance(raw, (list, tuple)) else [raw]):
                s = _clean(_text_of(x).strip())
                if s:
                    out.append(s)
            return out[:limit]

        sc = sol.scheme()
        route_raw = _text_of(data.get("route")).strip()

        # --- 數位方案分流：AI 回答四題，路線在本地照順序決定 ---------------
        answers, reasons = {}, {}
        raw_tri = data.get("triage")
        if isinstance(raw_tri, dict):
            raw_tri = [dict(v, route=k) if isinstance(v, dict) else {"route": k, "answer": v}
                       for k, v in raw_tri.items()]
        for i, t in enumerate(raw_tri if isinstance(raw_tri, list) else []):
            if not isinstance(t, dict):
                continue
            key = ""
            step = t.get("step")
            try:
                step = int(step)
            except (TypeError, ValueError):
                step = 0
            if step:
                key = next((r.key for r in sc.routes if r.step == step), "")
            if not key and t.get("route"):
                key = sol.normalize(_text_of(t.get("route")))
            if not key and i < len(sc.routes):
                key = sc.routes[i].key
            if key not in sc.keys():
                continue
            answers[key] = sol.normalize_answer(t.get("answer"))
            reasons[key] = _clean(_text_of(t.get("reason")).strip())

        options, unknown = [], []
        for x in _texts(data.get("options"), 12):
            k = sol.normalize_option(x)
            if k and k not in options:
                options.append(k)
            elif not k:
                unknown.append(x)
        if unknown:
            self.log.emit("warn", "落地方式：模型點名了 %d 個清單外的工具（%s），已丟棄"
                          % (len(unknown), "、".join(unknown[:3])))

        if any(answers.values()):
            flipped = sol.gate_answers(answers, options)
            for k in flipped:
                # 說得出「是」卻點不出是清單裡的哪一個 —— 那是猜的。
                self.log.emit("warn", "落地方式：模型說「%s」可行，卻沒有點名清單裡的"
                                      "任何一項，已改判為否" % sc.question(k))
                reasons[k] = (reasons.get(k, "") + "（沒有點名清單裡的工具，改判為否）").strip()
            route, secondary = sol.decide(answers)
            picked = sol.normalize(route_raw) if route_raw else ""
            if picked and picked not in (sol.OTHER, route):
                self.log.emit("warn", "落地方式：模型挑的是「%s」，但照它自己的四題回答，"
                                      "依分流順序應該是「%s」，已照順序改正"
                              % (sc.label(picked), sc.label(route)))
            route_raw = ""
        else:
            # 舊格式（只回 route、沒有四題）：仍然只收詞彙表裡的 key。
            route = sol.normalize(route_raw)
            if route == sol.OTHER and route_raw:
                self.log.emit("warn", "落地方式：模型回的「%s」不在詞彙表裡，"
                                      "已標成歸不了類（原文保留在畫面上）" % route_raw)
            secondary = []
            self.log.emit("warn", "落地方式：模型沒有回答分流的四個問題，只能照它挑的路線顯示")
        triage = [{"route": r.key, "answer": answers.get(r.key, ""),
                   "reason": reasons.get(r.key, "")}
                  for r in sc.routes if r.key in answers]
        # 只留屬於最後那條路線的點名（第 3 題的工具不會掛在第 1 條路線底下）。
        options = [o for o in options if sc.option_route(o) == route]

        by_norm = {c.strip().lower(): c for c in constraints}
        picked, invented = [], []
        for s in _texts(data.get("constraints"), 20):
            hit = by_norm.get(s.strip().lower())
            if hit is not None:
                if hit not in picked:
                    picked.append(hit)
            else:
                invented.append(s)
        if invented:
            # **丟掉，不歸到 Others。** 這裡跟 Intake Form 的 scope 不一樣：
            # 那邊的 Others 是「內容可能對、只是不在清單裡」，這邊是
            # 「AI 編了一條關於這家公司的事實」，留著就是散布假資訊。
            self.log.emit("warn", "落地方式：模型自己編了 %d 條公司環境限制，"
                                  "已全部丟棄（它只能引用 config/%s 裡的條目）"
                          % (len(invented), sol.CONSTRAINTS_FILE))

        def _ai_items(raw):
            out = []
            for x in (raw if isinstance(raw, (list, tuple)) else [raw]):
                it = sol.ai_item(x)
                it["part"], it["reason"] = _clean(it["part"]), _clean(it["reason"])
                if it["part"]:
                    out.append(it)
            return out[:sol.MAX_AI_IDEAS]

        sp = sol.SolutionPreview(
            route=route,
            triage=triage,
            options=options,
            route_raw=route_raw if route == sol.OTHER else "",
            route_reason=_clean(_text_of(data.get("route_reason")).strip()),
            secondary=secondary,
            approach=_texts(data.get("approach"), sol.MAX_APPROACH),
            practices=_texts(data.get("practices"), sol.MAX_PRACTICES),
            ai_opportunities=_ai_items(data.get("ai_opportunities")),
            constraints=picked)
        if dirty[0]:
            self.log.emit("warn", "落地方式：模型在 %d 處寫了行號，已在本地清掉 —— "
                                  "這一段沒有佐證，行號會讓人以為點得回去" % dirty[0])
        return sp

    def _auto_cleanup(self):
        """跑完就把這次建立的對話清掉 —— **但只在成功結束時**。

        一次分析會在 t-Genie 建立七到十個對話，跑幾次就把使用者的側欄塞滿
        （實測 76 個對話裡有 63 個是本工具建立的）。所以預設清掉。

        實際邏輯在 `_cleanup_tgenie_conversations()`（`TranslateWorker` 也會
        呼叫同一個函式）——這裡只是把 `self._ok` 接上去。
        """
        _cleanup_tgenie_conversations(self.provider, self.log.emit,
                                      getattr(self, "_ok", False))

    # -- Terms 的多來源輔助 ----------------------------------------------
    def _apply_glossary(self, gl) -> List[gloss.Correction]:
        """把詞表套到**每一份**逐字稿上，並各自記錄改了哪些行。

        校正紀錄要寫回它自己那一份（`corrections` 是逐字稿的屬性，
        Transcript 分頁靠它標出哪一行被改過）—— 全部堆到第一份上的話，
        第二輪的行號會標在第一輪的稿子上，指到不存在的行。
        """
        out: List[gloss.Correction] = []
        for t in self.transcripts:
            log = gloss.apply(t, gl)
            if log:
                t.corrections.extend(
                    {"line_ref": c.line_ref, "wrong": c.wrong, "correct": c.correct}
                    for c in log)
                out.extend(log)
        return out

    def _merged_transcript(self) -> tr.TranscriptDoc:
        """把所有逐字稿併成一份**唯讀的**臨時稿，只給守門統計用。

        不要拿它去做任何會寫回去的事：它的 `lines` 是原物件的參考，
        但 `corrections` / `mask_table` 都是空的。
        """
        m = tr.TranscriptDoc(language=(self.transcript.language
                                       if self.transcript else ""))
        for t in self.transcripts:
            m.lines.extend(t.lines)
        return m

    def _terms_sample(self) -> str:
        """送給 AI 看的逐字稿樣本。**額度平均分給每一份**。

        直接把全部接起來再截斷的話，第一輪夠長就會把第二輪整個擠掉 ——
        而第二輪是另一次錄音，有它自己的新誤植（「秤重台 -> 陳仲台」那一類）。
        看不到就提不出來，而且不會有任何訊號說「有一份沒被看過」。
        """
        if not self.transcripts:
            return ""
        per = max(500, TERMS_SAMPLE_CHARS // len(self.transcripts))
        return "\n\n".join(t.as_text()[:per] for t in self.transcripts)

    def _run_terms(self) -> int:
        """P0.5：讓 AI 提案專有名詞校正，但**取代動作永遠在本地做**。

        為什麼不直接叫 AI 改寫逐字稿：
        1. evidence 驗證是拿引文去比對逐字稿。若逐字稿由 AI 改寫、引文也由 AI 產生，
           兩次獨立生成必然對不上，驗證會變成滿江紅的假警報。
        2. 改寫不可重現，同一份稿跑兩次結果不同，與 completeness 同樣的信任問題。
        3. AI 會順手「順稿」，把口語改成書面語、甚至動到否定詞，那是竄改需求。
        因此 AI 的產出限定為一張詞語對照表，經本地守門與使用者確認後才套用。
        """
        gl = gloss.Glossary.load(self.glossary_path, self.glossary_base)

        # 舊詞表可能含有守門規則補上之前存進去的壞規則，先清一次
        removed = gl.sanitize()
        if removed:
            self.log.emit("warn", "已從詞表移除 %d 條有害規則（%s）"
                          % (len(removed),
                             "、".join("%s→%s" % (w, c) for w, c in removed[:5])
                             + ("…" if len(removed) > 5 else "")))
            gl.save(self.glossary_path)

        # 先套用本地既有詞表（不需要 AI，也不需要使用者確認）
        base = self._apply_glossary(gl)
        if base:
            self.log.emit("info", "既有詞表：" + gloss.summarize(base))

        data = self._call(load_prompt("p0_terms", transcript=self._terms_sample()),
                          "p0_terms")
        raw = (data or {}).get("terms", []) if isinstance(data, dict) else []
        cands = [gloss.Candidate(
            correct=str(t.get("correct", "")).strip(),
            wrong=[str(w).strip() for w in (t.get("wrong") or []) if str(w).strip()],
            confidence=str(t.get("confidence", "low")),
            reason=str(t.get("reason", "")),
            line_ref=str(t.get("line_ref", "")),
            quote=str(t.get("quote", ""))) for t in raw if isinstance(t, dict)]

        # 守門要看**全部**逐字稿：「這個錯字在稿子裡找不到」「命中超過 200 處」
        # 都是對整批輸入的判斷。只拿第一份去篩，第二輪才出現的詞會被誤判成
        # 「逐字稿中找不到」而駁回。`screen()` 只讀 `doc.lines`，所以併一份
        # 臨時的就夠，不必動它的簽章。
        gloss.screen(cands, self._merged_transcript(), gl)
        usable = [c for c in cands if not c.reject_reason]
        blocked = [c for c in cands if c.reject_reason]
        for c in blocked:
            self.log.emit("warn", "駁回校正建議 %s：%s" % (c.correct, c.reject_reason))
        if not usable:
            self.log.emit("info", "AI 未提出可用的校正建議")
            return len(base)

        self.log.emit("info", "AI 提出 %d 組校正建議，等待確認" % len(usable))
        chosen = self._wait_terms(usable)
        if chosen is None:
            return len(base)

        rules = gloss.to_rules(chosen)
        for r in rules:                      # 標上語言，避免中文規則污染英德逐字稿
            r["lang"] = self.transcript.language or lang.DEFAULT
        if not rules:
            self.log.emit("info", "未採用任何 AI 校正建議")
            return len(base)

        applied = self._apply_glossary(gl.extend(rules))
        self.log.emit("info", gloss.summarize(applied))
        n_new, err = gl.learn(rules, self.glossary_path)
        if err:
            self.log.emit("warn", "詞表無法寫入 %s：%s。本次校正仍會生效，"
                                  "但下次遇到同樣的詞需要重新確認。"
                                  % (self.glossary_path, err))
        elif n_new:
            self.log.emit("info", "已將 %d 個新詞寫回個人詞表，下次不必再問 AI（%s）"
                          % (n_new, self.glossary_path))
        return len(base) + len(applied)

    # 文件不能產生的兩種事實。提示詞已經明文禁止，但**提示詞不是保證** ——
    # §4.3 整張表都在講「不要假設模型會遵守提示詞」。這兩個 key 一旦漏過去，
    # 就會在 P2 收斂成一條沒有人要求過的需求，而且掛著綠色的 Extracted 標籤，
    # 比留白有害得多。丟掉兩個 key 是純本地運算，沒有理由交給 AI 自律（鐵則 6）。
    DOC_FORBIDDEN = ("pain_points", "to_be_wants")

    def _wait_terms(self, usable: List[gloss.Candidate]) -> Optional[List[gloss.Candidate]]:
        """送出候選詞、等使用者確認。逾時回 ``None``（＝一個都不套用）。

        **逾時不套用預設勾選的那些**（2026-10-19 使用者選 A）：AI 提的校正
        在沒有人看過之前不可以改到逐字稿（鐵則 7 的精神），而確認過的詞
        會永久寫進詞表 —— 逾時自動套用等於讓沒人看過的規則一路累積下去。

        回傳的是**這一刻的快照**：逾時之後 UI 端關對話框時照樣會呼叫
        `set_terms()`，那一發晚到的結果不可以再被讀進來。
        """
        self._terms_event.clear()
        self.terms_proposed.emit(usable)
        deadline = (time.monotonic() + self.terms_timeout_s
                    if self.terms_timeout_s > 0 else None)
        while not self._terms_event.wait(0.2):        # 等使用者，期間仍可取消
            self._check()
            if deadline is not None and time.monotonic() >= deadline:
                break
        if self._terms_event.is_set():                # 剛好在最後一刻按下去也算數
            return list(self._terms_result)
        self.terms_timed_out.emit()
        self.log.emit("warn", "專有名詞確認等了 %d 分鐘沒有回應，已跳過校正、原文不變"
                              "（未採用：%s）。逾時時間在 settings.json 的 terms_timeout_min"
                      % (round(self.terms_timeout_s / 60),
                         "、".join(c.correct for c in usable)))
        return None

    def _has_people(self) -> bool:
        """這一次有沒有「人講的話」：逐字稿或回填的追問表。"""
        return bool(self.transcripts or self.qa_docs)

    def _current_state_docs(self) -> List[tr.TranscriptDoc]:
        """記載現況的附件。使用者標成「有人提出的需求」的不算 —— 那種本來就該生需求。"""
        return [a for a in self.attachments
                if (a.kind or SRC_KIND_DOCUMENT) == SRC_KIND_DOCUMENT]

    def _p2_doc_rule(self) -> str:
        """P2 的「現況文件不能單獨生出需求」禁令（§10 第 12 項）。

        **只在有人講話的時候注入。** 只有參考資料的執行（§11.6 的降級模式）
        本來就沒有訪談佐證，套這條會一條需求都產不出來 —— 那種情況維持
        原樣：照樣產出，全部標「未經訪談確認」，畫面明講這是草稿。

        P1 的 `_strip_doc_wants()` 擋得住「文件產出痛點」，但擋不住 P2 拿
        文件的 constraints／as_is_steps 收斂成一條需求；那一步本地無法事先
        知道 AI 會不會這樣做，所以退而求其次：提示詞禁令 ＋
        `_warn_doc_only_reqs()` 事後計數。
        """
        docs = self._current_state_docs()
        if not docs or not self._has_people():
            return ""
        listing = "\n  ".join("- %s：%s" % (a.source_id, a.filename) for a in docs)
        return load_rule("p2_no_doc_reqs", doc_sources=listing)

    def _warn_doc_only_reqs(self, doc: URDDocument) -> int:
        """P2 之後數「只有文件佐證」的需求。有訪談卻還有這種需求 = AI 沒遵守禁令。

        不刪掉它們：它們照樣掛著「未經訪談確認」（`is_document_only()`），
        使用者看得到、可以自己判斷。這裡只負責讓「模型開始不聽話」留下痕跡 ——
        那是我們唯一會發現這件事的管道（同 `_strip_doc_wants`）。
        """
        if not self._has_people() or not self._current_state_docs():
            return 0
        bad = [r.id for r in doc.requirements if doc.is_document_only(r.evidence)]
        if bad:
            self.log.emit("warn", "有 %d 條需求只有參考文件佐證（%s），AI 未遵守"
                                  "「現況文件不能單獨生出需求」，已標「未經訪談確認」"
                          % (len(bad), "、".join(bad)))
        return len(bad)

    def _strip_doc_wants(self, data: dict, title: str) -> dict:
        """把附件擷取結果裡的痛點與需求丟掉，並記錄 AI 有沒有違規。"""
        if not isinstance(data, dict):
            return data
        dropped = 0
        for key in self.DOC_FORBIDDEN:
            items = data.get(key)
            if isinstance(items, list) and items:
                dropped += len(items)
            data[key] = []
        if dropped:
            # 一定要 log：這是我們唯一會發現「模型開始不聽話」的管道，
            # §4.3 那張表就是這樣一條一條累積出來的。
            self.log.emit("warn",
                          "附件 %s：AI 產出了 %d 條痛點／需求，已依規則丟棄"
                          "（文件記載的是現況，不是有人提出的需求）" % (title, dropped))
        return data

    def _normalize_flows(self, doc: URDDocument):
        """所有流程圖：補起訖節點 + 算好座標，一次寫回 canonical 字串。

        起訖節點只靠提示詞要不到（§4.3），所以在這裡本地補 —— 與
        `_strip_doc_wants()` 同一個道理：能本地做的就不要交給 AI 自律。

        **看不懂的 Mermaid 原樣保留**。`parse()` 回 None 代表用到了不支援的
        語法（subgraph 之類），那時候動它只會把內容弄壞。
        """
        from core import mermaid as mm
        code = getattr(self.output_lang, "code", "") or lang.DEFAULT
        added = 0
        unparsed: List[str] = []

        def norm(text: str, where: str) -> str:
            nonlocal added
            flow = mm.parse(text)
            if flow is None or not flow.nodes:
                if str(text or "").strip():
                    unparsed.append(where)
                return text
            added += mm.ensure_terminals(flow, code)
            mm.auto_layout(flow)
            return mm.dumps(flow)

        for key, f in doc.fields.items():
            spec = FIELD_SPEC_BY_KEY.get(key)
            if spec is not None and spec.kind == "mermaid" and f.value:
                f.value = norm(str(f.value), key)
        for r in doc.requirements:
            if r.flow_mermaid:
                r.flow_mermaid = norm(r.flow_mermaid, r.id)
        if added:
            self.log.emit("info", "流程圖補上 %d 個起訖節點" % added)
        if unparsed:
            # **這是唯一會發現「圖變成一段程式碼」的管道。** parse 失敗時
            # 匯出會靜默退回 Mermaid 原始碼，畫面上不會有任何錯誤 ——
            # 使用者只會覺得「有些流程圖沒有變成圖」。
            self.log.emit("warn", "有 %d 張流程圖解析不了（%s），匯出時會退回顯示"
                                  "Mermaid 原始碼。請到 runs/ 看 AI 產出的語法。"
                          % (len(unparsed), "、".join(unparsed[:6])))

    def _verify_facts(self, facts: List[dict]) -> dict:
        """就地驗證 P1 產出的所有 evidence，並修正可修正的 line_ref。

        本地字串比對，不花 AI 呼叫。目的是在 P2 收斂之前就把錯誤的行號修掉，
        避免錯誤沿著 pipeline 傳遞下去。
        """
        total = {evcheck.VERIFIED_EXACT: 0, evcheck.VERIFIED_NEARBY: 0,
                 evcheck.VERIFIED_FAILED: 0}
        for chunk in facts:
            if not isinstance(chunk, dict):
                continue
            for key, items in list(chunk.items()):
                if not isinstance(items, list):
                    continue
                for it in items:
                    if not isinstance(it, dict) or "evidence" not in it:
                        continue
                    evs = _ev(it["evidence"])
                    evs, st = evcheck.verify_all(evs, self.docs)
                    for k, v in st.items():
                        total[k] = total.get(k, 0) + v
                    it["evidence"] = [
                        {"line_ref": e.line_ref, "speaker": e.speaker,
                         "quote": e.quote, "verified": e.verified} for e in evs]
        return total

    # -- 套用回文件 ------------------------------------------------------
    def _apply_fields(self, doc: URDDocument, data: Any, keys: List[str]) -> int:
        if not isinstance(data, dict):
            return 0
        n = 0
        for k in keys:
            item = data.get(k)
            if not isinstance(item, dict):
                continue
            f = doc.field(k)
            raw_val = item.get("value", f.value)
            spec = schema.FIELD_SPEC_BY_KEY.get(k)
            f.value = schema.coerce_value(spec, raw_val, self.output_lang.code)
            note = _shape_note(spec, raw_val)
            if note:
                # 提示詞寫得再清楚，模型還是會回別的形狀（§4.3）。本地收斂
                # 之後畫面不會炸，但**一定要留一則 warn** —— 那是我們唯一
                # 會發現「公司那個模型開始回別的方言」的管道。
                self.log.emit("warn", "%s 的值形狀不合約：%s，已在本地收斂"
                              % (k, note))
            raw_src = item.get("source")
            f.source = _norm_source(raw_src)
            if raw_src is not None and str(raw_src).strip().lower() not in schema.SOURCES:
                self.log.emit("warn", "%s 的 source 值不合法（%s），已修正為 %s"
                              % (k, str(raw_src)[:40], f.source))
            f.confidence = _norm_conf(item.get("confidence"))
            f.evidence, _ = evcheck.verify_all(_ev(item.get("evidence")), self.docs)
            f.source = _demote_unbacked(f, k, self.log)
            f.status = schema.ST_AI_DRAFT
            if not f.is_empty():
                n += 1
            else:
                f.source = schema.SRC_MISSING
        return n

    def _apply_review(self, doc: URDDocument, data: Any):
        if not isinstance(data, dict):
            return
        a = Analysis()
        a.subscores = {k: int(v) for k, v in (data.get("subscores") or {}).items()
                       if isinstance(v, (int, float))}
        a.summary = data.get("summary", "")
        for s in data.get("suggestions") or []:
            if not isinstance(s, dict):
                continue
            q = _text_of(s.get("question")).strip()
            a.suggestions.append(Suggestion(
                severity=_norm_sev(s.get("severity")), title=s.get("title", ""),
                detail=s.get("detail", ""), target_section=s.get("target_section", ""),
                target_field=s.get("target_field", ""),
                target_subscore=_norm_subscore(s.get("target_subscore")),
                impact=_text_of(s.get("impact")).strip(),
                remedy=_text_of(s.get("remedy")).strip(),
                # 補齊清單的類型（2026-10-15）。AI 判斷，使用者可以在畫面上改。
                action=_norm_action(s.get("action"), q),
                question=q,
                aspect=aspect.normalize(s.get("aspect", "")) if s.get("aspect")
                else aspect.of_field(str(s.get("target_field") or ""),
                                     str(s.get("target_section") or ""))))
        for s in data.get("strategy") or []:
            if not isinstance(s, dict):
                continue
            a.strategy.append(StrategyItem(
                section=s.get("section", ""),
                # AI 挑錯或沒挑都不會壞：normalize() 收斂到合法 key，
                # 完全沒給的話用 Section 反推 —— 面向與 URD 欄位本來就
                # 對得起來，那條退路是本地查表（鐵則 6）。
                aspect=aspect.normalize(s.get("aspect", ""))
                if s.get("aspect") else aspect.of_field("", s.get("section", "")),
                question=s.get("question", ""),
                rationale=s.get("rationale", ""),
                severity=_norm_sev(s.get("severity")),
                target_subscore=_norm_subscore(s.get("target_subscore"))))

        # -- 本地計算的子項一律覆寫 AI 的值（schema.LOCAL_SUBSCORES）--------
        # 提示詞已經要求 AI 不要回傳 coverage，但提示詞不是保證（§4.3 整張表
        # 都在講這件事）。這裡是本地把關，與 `_strip_doc_wants()` 同一個模式。
        for key in schema.LOCAL_SUBSCORES:
            fn = _LOCAL_SCORERS.get(key)
            if fn is None:
                continue
            ai_v = a.subscores.get(key)
            a.subscores[key] = fn(doc)
            if isinstance(ai_v, int) and abs(ai_v - a.subscores[key]) >= 20:
                self.log.emit("warn", "AI 自行給了 %s %d 分，與本地計算的 %d 分差距過大，"
                                      "已採用本地值" % (key, ai_v, a.subscores[key]))

        # -- 低分必須有人解釋 ---------------------------------------------
        # 這是我們唯一會發現「模型開始不聽話」的管道：MiniBar 顯示 68 分卻
        # 一則對應的建議都沒有時，使用者只會看到一個無法追問的數字。
        explained = {s.target_subscore for s in a.suggestions if s.target_subscore}
        explained |= {s.target_subscore for s in a.strategy if s.target_subscore}
        for key, title, _desc in schema.QUALITY_SUBSCORES:
            if key in schema.LOCAL_SUBSCORES:
                continue
            v = a.subscores.get(key, 0)
            if v < SCORE_GOOD and key not in explained:
                self.log.emit("warn", "%s 只有 %d 分，但 AI 沒有給出對應的改善建議"
                              % (title, v))

        doc.analysis = a

    def _check_output_lang(self, doc: URDDocument):
        """輸出語言不是中日文時，檢查有沒有整段還是中文的欄位。

        判定與門檻在 `core.translate.off_language()`，這裡只負責留下紀錄。
        **只 log，不改內容** —— 我們不知道那段中文是模型偷懶還是它真的
        只查得到中文資料，擅自刪掉就是掉內容（§7.1 的降級規則）。
        使用者看得到的那一側由 Export 頁負責（匯出前擋一次）。
        """
        try:
            from core import translate as _tr
            bad = _tr.off_language(doc)
        except Exception as e:                            # noqa: BLE001
            self.log.emit("warn", "輸出語言檢查跳過：%s" % e)
            return
        if not bad:
            return
        self.log.emit("warn",
                      "有 %d 段內容不是「%s」（模型沒有遵守輸出語言）：%s"
                      % (len(bad), self.output_lang.prompt_name,
                         "、".join(p for p, _t in bad[:8])))

# --------------------------------------------------------------------------
# P5 Translate —— 一次生成，兩個語言
#
# **這不是重跑一次 pipeline。** 它對「已經完成的 URD」逐段換字，需求條數、
# REQ-ID、source / confidence / evidence 四個追溯屬性天然一致，因為它們
# 根本沒有被重新生成（設計見 docs/設計_翻譯視圖.md）。
#
# 2026-09-15 Emma 對英文版提了 25 項，其中 13 項的根因是同一件事：
# 兩次獨立生成必然不對齊（實測同一套提示詞跑兩次，需求條數就是 6↔5）。
# --------------------------------------------------------------------------
class TranslateWorker(QObject):
    """把一份 URD 翻成另一個語言。與 PipelineWorker 一樣跑在自己的 QThread 上。

    鐵則 2：provider 的 start / send / close 全部發生在 `run()` 裡，
    不跨執行緒共用。
    """

    log = pyqtSignal(str, str)
    progress = pyqtSignal(int, int)                # (已完成批次, 總批次)
    finished = pyqtSignal(object)                  # {path: 譯文}
    failed = pyqtSignal(str)

    # 一次塞多少段。翻譯要的是**全域一致**（同一個詞在每個章節翻成同一個
    # 說法），所以刻意與 P1「每個 chunk 開新對話」相反 —— 塞得下就一次翻完。
    # 實測一份 6 條需求的 URD 只有 5,093 字元，一次呼叫就夠。
    BATCH_CHARS = 11000

    def __init__(self, doc: URDDocument, lang: str, provider: AIProvider):
        super().__init__()
        self.doc = doc
        self.lang = lang
        self.provider = provider
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        from core import translate as tr_mod
        try:
            items = tr_mod.iter_paths(self.doc)
        except Exception as e:                            # noqa: BLE001
            self.failed.emit("讀不出可翻譯的內容：%s" % e)
            return
        if not items:
            self.failed.emit("這份文件沒有可以翻譯的內容。")
            return

        batches = self._split(items)
        out: Dict[str, str] = {}
        try:
            self.provider.start()
        except Exception as e:                            # noqa: BLE001
            self.failed.emit("AI 供應者啟動失敗：%s" % e)
            return
        # **翻譯跟 pipeline 一樣會在 t-Genie 開新對話，跑完也要清掉**
        # （`_cleanup_tgenie_conversations`，PipelineWorker 用的是同一個函式）。
        # 這裡曾經漏接：翻譯功能是照抄 pipeline 的 start/send/close 那一段寫的，
        # 但清理那一步不在那段程式碼裡，於是每按一次「翻譯」側欄就多一個洗不掉
        # 的 `[URD Studio]` 對話，而且沒有任何錯誤訊息（2026-09-18 發現）。
        interrupted = False
        try:
            terms = tr_mod.protected_terms(self.doc)
            for bi, batch in enumerate(batches, 1):
                if self._cancel:
                    interrupted = True
                    self.failed.emit("已取消。")
                    return
                got = self._translate_batch(batch, terms, bi, len(batches))
                # **單批失敗不中斷**（鐵則 3）：那一段留原文並標示未翻譯，
                # 由 core.translate.status() 回報給使用者。
                if got:
                    out.update(got)
                else:
                    self.log.emit("warn", "第 %d 批翻譯失敗，這 %d 段保留原文"
                                  % (bi, len(batch)))
                self.progress.emit(bi, len(batches))
        finally:
            # 跟 PipelineWorker 一樣：必須在 provider.close() **之前**呼叫，
            # 關掉之後任何 locator 都查不到東西。取消不算失敗，但也不算
            #「乾淨結束」，保守起見跟失敗一樣留著對話讓人回頭查。
            _cleanup_tgenie_conversations(self.provider, self.log.emit,
                                          not interrupted)
            try:
                self.provider.close()
            except Exception:                             # noqa: BLE001
                pass
        self.finished.emit(out)

    def _split(self, items):
        batches, cur, n = [], [], 0
        for path, text in items:
            if cur and n + len(text) > self.BATCH_CHARS:
                batches.append(cur)
                cur, n = [], 0
            cur.append((path, text))
            n += len(text) + 8
        if cur:
            batches.append(cur)
        return batches

    def _translate_batch(self, batch, terms, bi, total):
        # **用數字索引，不要把 path 送給模型。** path 裡有 `:` `[` `]`，
        # 模型回傳時很容易改寫或漏字，對不回來就整段掉了。索引對照留在本地。
        lines = "\n".join("%d | %s" % (i, t) for i, (_p, t) in enumerate(batch, 1))
        prompt = load_prompt("p5_translate",
                             items=lines,
                             terms="、".join(terms) or "（無）",
                             output_lang=lang.get(self.lang).prompt_name)
        prompt, over = _fit(prompt)
        if over:
            self.log.emit("warn", "第 %d 批超過提示詞預算，已截斷 %d 字" % (bi, over))
        raw = ""
        for attempt in range(2):
            try:
                raw = self.provider.send(prompt, tag="p5_translate_%02d" % bi,
                                         new_conversation=(attempt == 0))
            except Exception as e:                        # noqa: BLE001
                self.log.emit("warn", "第 %d 批呼叫失敗（第 %d 次）：%s"
                              % (bi, attempt + 1, e))
                continue
            data, err = contract.parse(raw)
            if err is None:
                return self._collect(data, batch, bi)
            self.log.emit("warn", "第 %d 批回應格式不合約：%s，進行修補回合"
                          % (bi, err))
            prompt = contract.repair_prompt(err)
        return {}

    def _collect(self, data, batch, bi):
        rows = data.get("items") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            self.log.emit("warn", "第 %d 批的 items 不是清單，整批放棄" % bi)
            return {}
        out = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                idx = int(row.get("id"))
            except (TypeError, ValueError):
                continue
            txt = str(row.get("text") or "").strip()
            if txt and 1 <= idx <= len(batch):
                out[batch[idx - 1][0]] = txt
        miss = len(batch) - len(out)
        if miss:
            # 漏掉的段落**不是錯誤**，只是沒翻到：status() 會把它列成缺漏，
            # 視圖也會保留原文。但要 log，否則沒有人會發現模型開始偷懶。
            self.log.emit("warn", "第 %d 批有 %d 段沒有回傳，這些會保留原文"
                          % (bi, miss))
        return out
