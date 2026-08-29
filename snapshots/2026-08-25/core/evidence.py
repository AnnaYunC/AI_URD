"""Evidence 本地驗證（決定性，不經 AI）。

AI 宣稱某句話出自 L0015，這件事**必須在本地驗證**，理由同 completeness：
一旦使用者發現引文對不上原文，整份 URD 的可信度就歸零，而這是可以用
字串比對百分之百查出來的，沒有理由交給 AI 自律。

驗證結果分三級：
  exact     引文（正規化後）確實出現在該行
  nearby    不在該行，但出現在鄰近 ±3 行 -> 自動修正 line_ref
  unverified 找不到 -> 保留內容但降信心，UI 標示「引文未能對回原文」
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .schema import Evidence
from .transcript import TranscriptDoc

NEARBY_WINDOW = 3

VERIFIED_EXACT = "exact"
VERIFIED_NEARBY = "nearby"
VERIFIED_FAILED = "unverified"
VERIFIED_SPLIT = "split"        # 跨行拼接，已自動拆成多則

# 比對前一律剝除的雜訊：
# 1. 標點 —— 語音辨識常加在奇怪的位置，不該因此判定引文造假。
# 2. 語助詞 —— AI 抄寫時經常自動略過「呃」「嗯」，實測是未驗證的主因之一。
#    這些字不帶語意，剝除後比對只會提高召回率，不會讓錯誤引文被誤判為正確。
_STRIP = re.compile(r"[\s，。、；：！？,.;:!?~'\"「」『』（）()《》\-—…呃嗯欸喔哦啊唉齁蛤]+")


# 目前比對的逐字稿語言。verify_list() 進入時設定，讓 _norm 能剝除對應語言的語助詞。
_ACTIVE_LANG = "zh-TW"


def _norm(s: str) -> str:
    from .lang import strip_fillers
    return _STRIP.sub("", strip_fillers(str(s or ""), _ACTIVE_LANG))


def _fragments(quote: str) -> List[str]:
    """AI 有時會用刪節號串接不連續的兩段話。拆開後逐段驗證。"""
    parts = re.split(r"\.{3,}|…+", str(quote or ""))
    return [p for p in (_norm(x) for x in parts) if len(p) >= 4]


def split_across_lines(ev: Evidence, doc: TranscriptDoc,
                       span: int = 2) -> Optional[List[Evidence]]:
    """跨行拼接的引文 -> 拆成多則各自成立的 evidence。

    提示詞已禁止刪節號，但 AI 改成「無縫拼接」兩行的句子，例如
    L0015 結尾「我們沒有辦法在主餐的成本上面去做」+ L0016 開頭「有效的控制」。
    這種引文語意正確、只是格式違規，直接標成未驗證會浪費掉一則有效佐證。
    這裡嘗試在連續行的邊界切開，切得成就拆成兩則，切不成才判定失敗。
    """
    q = _norm(ev.quote)
    if len(q) < 8:
        return None
    idx = {l.ref: i for i, l in enumerate(doc.lines)}
    start = idx.get(ev.line_ref)
    starts = [start] if start is not None else range(len(doc.lines))

    for i in starts:
        if i is None or i + 1 >= len(doc.lines):
            continue
        for j in range(i, min(i + span, len(doc.lines) - 1) + 1):
            head = _norm(doc.lines[j].text)
            # 找出 quote 的前綴中，最長能落在這一行的部分
            cut = 0
            for k in range(len(q), 3, -1):
                if q[:k] in head:
                    cut = k
                    break
            if cut == 0 or cut == len(q):
                continue
            tail = q[cut:]
            nxt = _norm(doc.lines[j + 1].text)
            if len(tail) >= 4 and tail in nxt:
                return [
                    Evidence(doc.lines[j].ref, doc.lines[j].speaker,
                             ev.quote[:_raw_cut(ev.quote, cut)].strip(), True),
                    Evidence(doc.lines[j + 1].ref, doc.lines[j + 1].speaker,
                             ev.quote[_raw_cut(ev.quote, cut):].strip(), True),
                ]
    return None


def _raw_cut(raw: str, norm_pos: int) -> int:
    """把正規化後的切點換算回原始字串的位置。"""
    seen = 0
    for i, ch in enumerate(raw):
        if not _STRIP.match(ch):
            seen += 1
            if seen >= norm_pos:
                return i + 1
    return len(raw)


def verify_one(ev: Evidence, doc: TranscriptDoc) -> Tuple[str, Optional[str]]:
    """回傳 (狀態, 修正後的 line_ref)。line_ref 為 None 代表不需修正。"""
    frags = _fragments(ev.quote)
    if not frags:
        return VERIFIED_FAILED, None

    idx = {l.ref: i for i, l in enumerate(doc.lines)}
    i = idx.get(ev.line_ref)
    if i is not None and all(f in _norm(doc.lines[i].text) for f in frags):
        return VERIFIED_EXACT, None

    # 鄰近視窗：AI 標錯一兩行是常見誤差，能自動修正就修正
    if i is not None:
        lo, hi = max(0, i - NEARBY_WINDOW), min(len(doc.lines), i + NEARBY_WINDOW + 1)
        for j in range(lo, hi):
            if all(f in _norm(doc.lines[j].text) for f in frags):
                return VERIFIED_NEARBY, doc.lines[j].ref

    # 全文搜尋：只在單一命中時才採用，多重命中無法判斷是哪一句
    hits = [l.ref for l in doc.lines if all(f in _norm(l.text) for f in frags)]
    if len(hits) == 1:
        return VERIFIED_NEARBY, hits[0]
    return VERIFIED_FAILED, None


def verify_list(items: List[Evidence], doc: TranscriptDoc) -> Tuple[List[Evidence], dict]:
    """就地修正 line_ref 與 speaker，回傳 (evidence, 統計)。"""
    global _ACTIVE_LANG
    _ACTIVE_LANG = getattr(doc, "language", "") or "zh-TW"
    stats = {VERIFIED_EXACT: 0, VERIFIED_NEARBY: 0, VERIFIED_FAILED: 0,
             VERIFIED_SPLIT: 0}
    out: List[Evidence] = []
    for ev in items or []:
        state, fixed = verify_one(ev, doc)
        if state == VERIFIED_FAILED:
            parts = split_across_lines(ev, doc)
            if parts:
                stats[VERIFIED_SPLIT] += 1
                out.extend(parts)
                continue
        stats[state] += 1
        if fixed:
            ev.line_ref = fixed
        line = doc.line(ev.line_ref)
        if line and line.speaker:
            ev.speaker = line.speaker          # speaker 以逐字稿為準，不採信 AI
        if state == VERIFIED_FAILED:
            ev.quote = (ev.quote or "").strip()
            ev.verified = False
        else:
            ev.verified = True
        out.append(ev)
    return out, stats


def summarize(stats: dict) -> str:
    parts = ["%d 則對上原文" % stats.get(VERIFIED_EXACT, 0),
             "%d 則自動修正行號" % stats.get(VERIFIED_NEARBY, 0)]
    if stats.get(VERIFIED_SPLIT):
        parts.append("%d 則跨行拼接已拆分" % stats[VERIFIED_SPLIT])
    parts.append("%d 則無法對回原文" % stats.get(VERIFIED_FAILED, 0))
    return "引文驗證：" + "，".join(parts)
