"""全域尋找：在一份 URD 裡找一個詞，回傳「在哪裡、上下文長什麼樣」。

**只做尋找，不做取代**（2026-09-02 與使用者確認）。

取代會改寫 ``Field.value``，而每個欄位都帶著自己的佐證引文。一次取代二十處
之後，那些欄位的內容就跟它自己的引文對不起來了 —— 而「每個字都能對回某個
人說過的某句話」正是這個工具唯一的核心價值（§11.1）。

而且**專有名詞的取代已經有更好的位置**：詞表在逐字稿層做（§4.1），
那是唯一能同時改掉內容與引文的地方。在 URD 層取代只會把兩者拆開。

尋找則是純讀取、零風險，而且價值明確：一份 URD 有七個章節、二十條需求，
要確認某個詞出現在哪裡，現在只能一頁一頁翻。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .schema import SECTIONS, URDDocument

CONTEXT = 28          # 命中處前後各留幾個字當上下文


@dataclass
class Hit:
    """一筆命中。

    ``section_key`` / ``field_key`` 是給 UI 用來跳過去的落點；
    ``where`` 是給人看的位置描述。
    """
    section_key: str
    field_key: str
    where: str
    snippet: str
    req_id: str = ""


def _snippet(text: str, needle_low: str) -> str:
    """把命中處連同前後文剪出來，命中的字用「【】」框起來。

    不用 HTML 標記：這段字會被塞進 QLabel 也可能被印進 log，
    夾雜標籤只會讓兩邊都要各自處理一次。
    """
    t = str(text or "")
    i = t.lower().find(needle_low)
    if i < 0:
        return t[:CONTEXT * 2]
    a = max(0, i - CONTEXT)
    b = min(len(t), i + len(needle_low) + CONTEXT)
    out = "%s【%s】%s" % (t[a:i], t[i:i + len(needle_low)],
                          t[i + len(needle_low):b])
    return ("…" if a > 0 else "") + out.replace("\n", " ") + ("…" if b < len(t) else "")


def _texts(value) -> List[str]:
    """把欄位的值攤平成一串可搜尋的文字。table 是 list[list[str]]。"""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        out = []
        for x in value:
            out.extend(_texts(x))
        return out
    return [str(value)] if value else []


def find(doc: URDDocument, needle: str) -> List[Hit]:
    """在整份 URD 裡找。回傳的順序就是畫面上章節的順序。

    搜尋範圍刻意包含**人工補充**與**佐證引文**：使用者要找一個詞的時候，
    他要的是「這個詞在這份文件裡出現在哪」，不是「AI 寫的部分出現在哪」。
    但每一筆都標清楚位置，他才知道找到的是正文還是註記。
    """
    q = str(needle or "").strip()
    if not q:
        return []
    low = q.lower()
    hits: List[Hit] = []

    for spec in SECTIONS:
        if spec.kind in ("requirement_list", "requirement_detail"):
            if spec.kind == "requirement_detail":
                continue          # 需求只掃一次，掛在 req_list 底下
            for r in doc.requirements:
                pairs = [("Item", r.item), ("Description", r.description),
                         ("Priority", r.priority),
                         ("Scenario", r.scenario_description),
                         ("Role", "；".join(r.roles)),
                         ("Preconditions", "；".join(r.preconditions)),
                         ("Main Flow", "；".join(r.main_flow)),
                         ("Exception Flow", "；".join(r.exception_flow)),
                         ("Acceptance Criteria", "；".join(r.acceptance_criteria)),
                         ("Data Fields", "；".join(r.data_fields)),
                         ("Dependencies", "；".join(r.dependencies))]
                for name, text in pairs:
                    if low in str(text or "").lower():
                        hits.append(Hit(section_key="req_detail", field_key="",
                                        req_id=r.id,
                                        where="%s / %s" % (r.id, name),
                                        snippet=_snippet(text, low)))
                for e in r.evidence:
                    if low in str(e.quote or "").lower():
                        hits.append(Hit(section_key="req_detail", field_key="",
                                        req_id=r.id,
                                        where="%s / 佐證 %s" % (r.id, e.line_ref),
                                        snippet=_snippet(e.quote, low)))
            continue

        for fs in spec.fields:
            f = doc.field(fs.key)
            for text in _texts(f.value):
                if low in str(text).lower():
                    hits.append(Hit(section_key=spec.key, field_key=fs.key,
                                    where="%s / %s" % (spec.title, fs.label),
                                    snippet=_snippet(text, low)))
            for e in f.evidence:
                if low in str(e.quote or "").lower():
                    hits.append(Hit(section_key=spec.key, field_key=fs.key,
                                    where="%s / %s 的佐證 %s"
                                          % (spec.title, fs.label, e.line_ref),
                                    snippet=_snippet(e.quote, low)))

    for nt in doc.notes:
        blob = "%s %s" % (nt.title or "", nt.text or "")
        if low in blob.lower():
            target = nt.target or ""
            sec = target.split(":", 1)[0] if not target.startswith("req:") else "req_detail"
            hits.append(Hit(section_key=sec, field_key="",
                            where="補充說明（%s）" % (nt.title or target or "未命名"),
                            snippet=_snippet(blob, low)))
    return hits
