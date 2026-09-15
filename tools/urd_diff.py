"""把兩份 URD 的**客觀差異**算出來，不問 AI。

    python tools/urd_diff.py A.urdproj B.urdproj
    python tools/urd_diff.py A.json B.json --labels A=中文提示詞 B=英文提示詞

**為什麼不交給 AI 評估。** 提示詞 zh／en 的對照實驗要回答的是「換一套提示詞
之後，英文版的品質有沒有變好」。但 2026-09-15 的第一次對照拿去問 AI，回來的
是「第一份需求拆得比較清楚、第二份的 no-show 機制比較落地」—— 那是在比**兩份
文件的內容取捨**，而內容本來就會飄（同一份逐字稿跑兩次 Coverage 59 vs 60）。
於是 N=1 的比較分不出「語言造成的差異」與「這條 pipeline 本來的變異」。

這支工具只算**同一份輸入下不該變動、或變動就是缺陷**的那些量：欄位缺了幾個、
引文對得回原文的比例、英文文件裡混進多少中文、優先級正規化成什麼。這些是
決定性的，跑幾次都一樣（鐵則 6），所以拿它們比才有意義。

質性的判斷（哪一條需求寫得比較好）仍然要人或 AI 來看 —— 這支工具負責的是
先把「可以用算的」那一半從爭論裡拿掉。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CJK = re.compile(r"[一-鿿]")


def load(path: str):
    """吃 `.urdproj` 也吃匯出的 `.json`。"""
    from core.schema import URDDocument
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if raw.get("kind") == "urd_studio_project":
        return URDDocument.from_dict(raw.get("document", {}))
    return URDDocument.from_dict(raw)


def _texts(doc):
    """AI 產出的文字（不含我們自己印的版面標籤）。"""
    out = []
    for k, f in doc.fields.items():
        v = f.value
        out.append((k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)))
    for r in doc.requirements:
        for attr in ("item", "description", "scenario_description",
                     "priority", "flow_mermaid"):
            out.append(("%s.%s" % (r.id, attr), str(getattr(r, attr, "") or "")))
    return out


def measure(doc) -> dict:
    from core import completeness as C, mermaid, priority
    st = C.compute(doc)
    m = {}
    m["output_lang"] = doc.meta.output_lang
    m["sections"] = {s.key: (s.filled, s.total, s.unconfirmed) for s in st.sections}
    m["filled_sections"] = st.sections_filled
    m["extracted"] = st.extracted
    m["inferred"] = st.inferred
    m["unconfirmed"] = st.unconfirmed

    empty = [k for k, f in doc.fields.items() if f.is_empty()]
    m["empty_fields"] = sorted(empty)

    m["req_count"] = len(doc.requirements)
    m["req_ids"] = [r.id for r in doc.requirements]
    m["priorities"] = [(r.id, r.priority, priority.rank_of(r.priority))
                       for r in doc.requirements]
    m["custom_rank_count"] = sum(1 for r in doc.requirements
                                 if priority.rank_of(r.priority) >= 9)

    ev_all, ev_ok = 0, 0
    for f in doc.fields.values():
        for e in f.evidence:
            ev_all += 1
            ev_ok += 1 if e.verified else 0
    for r in doc.requirements:
        for e in r.evidence:
            ev_all += 1
            ev_ok += 1 if e.verified else 0
    m["evidence"] = (ev_ok, ev_all)

    # 流程圖：有沒有產、解析得了嗎（解析不了的在匯出裡會變成一段程式碼）
    flows = [(k, v) for k, v in _texts(doc)
             if "mermaid" in k or (isinstance(v, str) and "graph " in v[:40])]
    m["flows"] = len(flows)
    m["flows_parsable"] = sum(1 for _k, v in flows if mermaid.parse(v) is not None)

    # **英文文件裡的中文 = 缺陷。** 這是 Emma 那 25 項的核心，而它算得出來。
    if str(doc.meta.output_lang or "").lower().startswith("en"):
        bad = [(k, len(CJK.findall(v))) for k, v in _texts(doc) if CJK.search(v)]
        m["cjk_fields"] = sorted(bad, key=lambda x: -x[1])
        m["cjk_total"] = sum(n for _k, n in bad)
    else:
        m["cjk_fields"] = []
        m["cjk_total"] = None

    m["subscores"] = dict(doc.analysis.subscores)
    m["suggestions"] = len(doc.analysis.suggestions)
    m["strategy"] = len(doc.analysis.strategy)
    m["sources"] = [(s.id, s.kind, s.round_no) for s in doc.sources]
    return m


def row(label, a, b, note=""):
    same = "" if a == b else "  <-- 不同"
    print("  %-26s %-24s %-24s%s%s"
          % (label, str(a)[:24], str(b)[:24], note, same))


def main() -> int:
    ap = argparse.ArgumentParser(description="兩份 URD 的客觀差異（本地計算）")
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--labels", nargs="*", default=[],
                    help="顯示用標籤，例如 A=中文提示詞 B=英文提示詞")
    args = ap.parse_args()

    names = {"A": os.path.basename(args.a), "B": os.path.basename(args.b)}
    for kv in args.labels:
        if "=" in kv:
            k, v = kv.split("=", 1)
            names[k.strip().upper()] = v

    da, db = load(args.a), load(args.b)
    ma, mb = measure(da), measure(db)

    print("\n%-28s %-24s %-24s" % ("", names.get("A", "A"), names.get("B", "B")))
    print("  " + "-" * 74)
    row("output_lang", ma["output_lang"], mb["output_lang"])
    row("Sections 全填", ma["filled_sections"], mb["filled_sections"])
    row("extracted / inferred", "%d / %d" % (ma["extracted"], ma["inferred"]),
        "%d / %d" % (mb["extracted"], mb["inferred"]))
    row("待訪談確認", ma["unconfirmed"], mb["unconfirmed"])
    row("空欄位數", len(ma["empty_fields"]), len(mb["empty_fields"]))
    row("需求條數", ma["req_count"], mb["req_count"])
    row("引文 已驗證/全部",
        "%d / %d" % ma["evidence"], "%d / %d" % mb["evidence"])
    row("流程圖 可解析/全部",
        "%d / %d" % (ma["flows_parsable"], ma["flows"]),
        "%d / %d" % (mb["flows_parsable"], mb["flows"]))
    row("優先級落到 custom", ma["custom_rank_count"], mb["custom_rank_count"],
        "  (>0 代表排序失效)" if (ma["custom_rank_count"] or mb["custom_rank_count"]) else "")
    if ma["cjk_total"] is not None or mb["cjk_total"] is not None:
        row("英文文件裡的中文字", ma["cjk_total"], mb["cjk_total"],
            "  (>0 是缺陷)")

    # 差集才是要看的東西，交集不值得占版面
    ea, eb = set(ma["empty_fields"]), set(mb["empty_fields"])
    if ea - eb:
        print("\n  只有 %s 缺的欄位： %s" % (names.get("A", "A"), sorted(ea - eb)))
    if eb - ea:
        print("  只有 %s 缺的欄位： %s" % (names.get("B", "B"), sorted(eb - ea)))

    for key, m in (("A", ma), ("B", mb)):
        if m["cjk_fields"]:
            print("\n  %s 混進中文的欄位（前 8 個）：" % names.get(key, key))
            for k, n in m["cjk_fields"][:8]:
                print("     %-30s %d 個中文字" % (k, n))

    print("\n  優先級實際值：")
    for key, m in (("A", ma), ("B", mb)):
        vals = sorted({("%s(rank %d)" % (p, r)) for _i, p, r in m["priorities"]})
        print("     %-16s %s" % (names.get(key, key), "、".join(vals) or "—"))

    print("\n  子項評分：")
    row("  ", ma["subscores"], mb["subscores"])

    print("\n※ 這裡只列**算得出來的**差異。需求內容寫得好不好仍然要人看，")
    print("  但先把這一半從爭論裡拿掉，剩下的討論才不會在噪音上打轉。")
    print("※ N=1 的對照分不出「語言的效果」與「pipeline 本來的變異」。")
    print("  要下結論，同一組提示詞至少各跑兩次，先量出自己跟自己的差距。\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
