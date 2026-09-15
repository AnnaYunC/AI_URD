"""完整度統計（本地決定性計算，不經 AI）。

刻意不讓 AI 打「完整度」分數：同一份文件重跑兩次分數不同，user 一旦發現就
不會再信任任何 AI 輸出。AI 只負責質性的 Quality Score / Suggestions。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from .schema import (
    SECTIONS, SectionSpec, URDDocument,
    SRC_EXTRACTED, SRC_INFERRED, SRC_MISSING,
    ST_CONFIRMED, ST_EDITED,
)


@dataclass
class SectionStat:
    key: str
    title: str
    total: int = 0            # 必填欄位數（requirement section 以需求數計）
    filled: int = 0
    extracted: int = 0
    inferred: int = 0
    missing: int = 0
    confirmed: int = 0
    # 只有參考文件佐證、沒有任何訪談佐證的項目。**不計入 filled。**
    # 文件告訴你「流程現在長什麼樣」，不告訴你「誰需要改成什麼」——
    # 把它算成完成，一份 SOP 跑出來就會顯示 6/6 Sections Filled，
    # 那正是 §11.6 禁止的「變弱而畫面照舊」。
    unconfirmed: int = 0

    @property
    def ratio(self) -> float:
        return (self.filled / self.total) if self.total else 1.0

    @property
    def complete(self) -> bool:
        return self.total > 0 and self.filled >= self.total


@dataclass
class DocStat:
    sections: List[SectionStat] = field(default_factory=list)
    extracted: int = 0
    inferred: int = 0
    missing: int = 0
    confirmed: int = 0
    unconfirmed: int = 0
    total_items: int = 0

    @property
    def sections_filled(self) -> int:
        return sum(1 for s in self.sections if s.complete)

    @property
    def sections_total(self) -> int:
        return len(self.sections)

    @property
    def by_key(self) -> Dict[str, SectionStat]:
        return {s.key: s for s in self.sections}


def _bump(st: SectionStat, source: str, status: str, doc_only: bool = False):
    """`doc_only` 代表這一項的佐證全部來自參考文件，沒有任何訪談佐證。

    這種項目照樣計入 extracted / inferred（那兩個數字量的是「來源誠實度」），
    但**不計入 filled** —— 完整度量的是「這份 URD 完成了沒有」，
    而沒有人確認過的現況記載不等於需求。
    """
    if source == SRC_EXTRACTED:
        st.extracted += 1
        if doc_only:
            st.unconfirmed += 1
        else:
            st.filled += 1
    elif source == SRC_INFERRED:
        st.inferred += 1
        if doc_only:
            st.unconfirmed += 1
        else:
            st.filled += 1
    else:
        st.missing += 1
    if status in (ST_CONFIRMED, ST_EDITED):
        st.confirmed += 1


def _section_stat(doc: URDDocument, spec: SectionSpec) -> SectionStat:
    st = SectionStat(key=spec.key, title=spec.title)

    if spec.kind in ("requirement_list", "requirement_detail"):
        reqs = doc.requirements
        st.total = max(1, len(reqs))
        if not reqs:
            st.missing = 1
            return st
        for r in reqs:
            if spec.kind == "requirement_detail":
                # **三者缺一就不算完整**：情境（在講什麼）、主流程（怎麼做）、
                # 驗收條件（怎麼知道做完了）。
                #
                # 2026-09-15 Emma 的第 22 項：英文版顯示 4/6 Sections Filled
                # 而 Requirement Detail 底下大片「未取得」，使用者因此高估了
                # 那份文件的完整度。舊的判準只看情境與驗收條件兩項，一條沒有
                # 任何主流程的需求照樣算填好了 —— 那不是需求細節，那是標題。
                #
                # `data_fields` / `exception_flow` / `dependencies` **刻意不列入**：
                # 它們依需求型態而定（一條講權限的需求本來就可能沒有資料欄位），
                # 硬性要求會把「這類需求本來就沒有」誤判成「漏了」。
                ok = (bool(r.scenario_description.strip())
                      and bool(r.main_flow)
                      and bool(r.acceptance_criteria))
                src = r.source if ok else SRC_MISSING
            else:
                src = r.source if r.item.strip() else SRC_MISSING
            _bump(st, src, r.status, doc.is_document_only(r.evidence))
        return st

    for fs in spec.fields:
        if fs.optional:
            continue
        f = doc.fields.get(fs.key)
        st.total += 1
        if f is None or f.is_empty():
            _bump(st, SRC_MISSING, "")
        else:
            _bump(st, f.source, f.status, doc.is_document_only(f.evidence))

    # optional 欄位仍計入 extracted/inferred 統計，但不影響 total/filled
    for fs in spec.fields:
        if not fs.optional:
            continue
        f = doc.fields.get(fs.key)
        if f is not None and not f.is_empty():
            if f.source == SRC_INFERRED:
                st.inferred += 1
            else:
                st.extracted += 1
    return st


def compute(doc: URDDocument) -> DocStat:
    ds = DocStat()
    for spec in SECTIONS:
        if spec.optional and spec.key == "appendix":
            st = _section_stat(doc, spec)
            st.total = 0          # Appendix 不列入 n/n Sections Filled 的分母
        else:
            st = _section_stat(doc, spec)
        ds.sections.append(st)
        ds.extracted += st.extracted
        ds.inferred += st.inferred
        ds.missing += st.missing
        ds.confirmed += st.confirmed
        ds.unconfirmed += st.unconfirmed
    ds.total_items = ds.extracted + ds.inferred + ds.missing
    ds.sections = [s for s in ds.sections]
    return ds


def local_coverage(doc: URDDocument) -> int:
    """Coverage 子項 —— **本地決定性計算，不問 AI**（見 schema.LOCAL_SUBSCORES）。

    定義：六大 Section 各自的 `filled / total`，**每個 Section 等權**再取平均。

    刻意不用「全部欄位加總」的算法：需求一多，req_list 與 req_detail 的
    分母（等於需求條數）就會壓過 background 那四個欄位，Coverage 變成
    「需求列了幾條」而不是「六大 Section 是否都問到」——
    那與 QUALITY_SUBSCORES 裡寫給使用者看的說明不符。

    `filled` 的定義直接沿用 `_bump()`：有內容、且**不是只有文件佐證**。
    所以只有一份 SOP 的執行會得到 0 分，而不是像 AI 評分那樣給出 80 分
    卻與旁邊的 `0/6 Sections Filled` 互相矛盾（§11.6）。
    """
    ds = compute(doc)
    ratios = [s.ratio for s in ds.sections if s.total > 0]
    if not ratios:
        return 0
    return int(round(100.0 * sum(ratios) / len(ratios)))


@dataclass
class ConfirmStat:
    """匯出前該不該複核，複核了多少——**不是**「每一格都要按確認」。

    已經逐字對到訪談原文的 extracted 欄位本身就有可驗證的引文撐著，
    要求使用者連那種欄位都逐一按確認鍵，只會讓「確認」這個動作失去意義
    （§0.2「可用性 > 功能完整性」：一個逼死使用者的守門機制，
    價值是負的）。真正該花時間看的只有兩種東西：AI **推導**出來的內容
    （逐字稿沒有明講）、以及**只有參考文件佐證**、沒有訪談背書的內容
    （§11.5：文件講的是現況，不是有人要求要改成什麼）。這兩種才是
    「AI 可能講錯或講得不夠準」的地方，把守門收斂到這個子集，
    分母才不會大到讓使用者乾脆放棄。
    """
    at_risk: int = 0
    reviewed: int = 0
    # 還沒被確認的那幾項**叫什麼名字**。只給數字的話，使用者看到
    # 「0/10」完全不知道是哪十項，只能亂點一通然後發現數字不動
    # （2026-09-04 回報：「點選了已確認，這段文字也沒有動態調整」——
    # 他確認的東西其實不在這份名單裡）。
    pending: List[str] = field(default_factory=list)

    @property
    def rate(self) -> int:
        return int(round(100.0 * self.reviewed / self.at_risk)) if self.at_risk else 100


def confirmation_needed_stats(doc: URDDocument) -> ConfirmStat:
    st = ConfirmStat()

    def _bump(source: str, status: str, doc_only: bool, name: str):
        if not (doc_only or source == SRC_INFERRED):
            return
        st.at_risk += 1
        if status in (ST_CONFIRMED, ST_EDITED):
            st.reviewed += 1
        else:
            st.pending.append(name)

    for spec in SECTIONS:
        for fs in spec.fields:
            f = doc.fields.get(fs.key)
            if f is None or f.is_empty():
                continue
            _bump(f.source, f.status, doc.is_document_only(f.evidence), fs.label)

    # **需求只算一次。** 右上角統計條的 Inferred 是逐 Section 累加的，
    # 而同一批需求同時出現在 Requirement List 與 Requirement Detail 兩節，
    # 所以那個數字裡每條需求會被算兩次。這裡量的是「有幾項東西需要人看過」，
    # 同一條需求看一次就夠了 —— 兩個數字對不起來是這個原因，不是誰算錯
    # （2026-09-04 使用者回報 13 INFERRED vs 0/10）。
    for r in doc.requirements:
        if not r.item.strip():
            continue
        _bump(r.source, r.status, doc.is_document_only(r.evidence),
              "%s %s" % (r.id, r.item[:20]))

    return st


def summary_line(ds: DocStat, doc=None) -> str:
    """統計摘要。**「待訪談確認」那四個字要跟著文件語言走。**

    2026-09-15 實測：把一份 URD 翻成英文之後，不含佐證的匯出裡唯一殘留的
    中文就是這一行 —— 因為它是我們自己印的版面標籤，不是 AI 產的內容，
    所以翻譯視圖碰不到它。跟 Emma 回報的 EN-06／EN-07 完全同一類。
    """
    n_total = sum(1 for s in ds.sections if s.total > 0)
    line = "%d/%d Sections Filled     %d Extracted · %d Inferred · %d Missing" % (
        ds.sections_filled, n_total, ds.extracted, ds.inferred, ds.missing)
    if ds.unconfirmed:
        word = "待訪談確認"
        if doc is not None:
            try:
                from export.labels import label as _LBL
                word = _LBL(doc, "pending_interview")
            except Exception:                              # noqa: BLE001
                pass
        line += " · %d %s" % (ds.unconfirmed, word)
    return line
