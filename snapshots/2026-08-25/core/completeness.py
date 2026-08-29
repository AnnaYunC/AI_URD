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


def _bump(st: SectionStat, source: str, status: str):
    if source == SRC_EXTRACTED:
        st.extracted += 1
        st.filled += 1
    elif source == SRC_INFERRED:
        st.inferred += 1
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
                ok = bool(r.scenario_description.strip()) and bool(r.acceptance_criteria)
                src = r.source if ok else SRC_MISSING
            else:
                src = r.source if r.item.strip() else SRC_MISSING
            _bump(st, src, r.status)
        return st

    for fs in spec.fields:
        if fs.optional:
            continue
        f = doc.fields.get(fs.key)
        st.total += 1
        if f is None or f.is_empty():
            _bump(st, SRC_MISSING, "")
        else:
            _bump(st, f.source, f.status)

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
    ds.total_items = ds.extracted + ds.inferred + ds.missing
    ds.sections = [s for s in ds.sections]
    return ds


def summary_line(ds: DocStat) -> str:
    n_total = sum(1 for s in ds.sections if s.total > 0)
    return "%d/%d Sections Filled     %d Extracted · %d Inferred · %d Missing" % (
        ds.sections_filled, n_total, ds.extracted, ds.inferred, ds.missing)
