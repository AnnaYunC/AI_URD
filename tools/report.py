"""把一次執行的結果壓成一份可直接貼上的診斷報告。

用法（在 urd_studio/ 根目錄）：
    python3 tools/report.py              # 讀最新一次 runs/
    python3 tools/report.py 20251209_1430   # 指定某一次

輸出到畫面，同時寫入 runs/<ts>/REPORT.md。

為什麼不直接貼 runs/ 原始檔：一次執行的 prompt + response 動輒數萬字，
貼上很痛苦、讀起來也慢。這支腳本只留下判斷品質真正需要的東西：
統計數字、以及**自動偵測出的異常樣本**（每類最多三筆）。
"""

import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.project import runs_dir, workspace_dir

RUNS = runs_dir()
WORKSPACE = workspace_dir()
MAX_SAMPLES = 3          # 每類異常最多列幾筆，避免報告爆長
QUOTE_CLIP = 46


# --------------------------------------------------------------------------
def latest_run(name=None) -> str:
    if not os.path.isdir(RUNS):
        sys.exit("找不到 runs/，請先執行一次分析。")
    dirs = sorted(d for d in os.listdir(RUNS) if os.path.isdir(os.path.join(RUNS, d)))
    if not dirs:
        sys.exit("runs/ 是空的，請先執行一次分析。")
    if name:
        hit = [d for d in dirs if d.startswith(name)]
        if not hit:
            sys.exit("找不到符合 %s 的執行紀錄。可用：%s" % (name, ", ".join(dirs[-5:])))
        return os.path.join(RUNS, hit[-1])
    return os.path.join(RUNS, dirs[-1])


def read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def parse_json_block(raw: str):
    """從回應中取出 JSON。與 ai/contract.py 同邏輯，但這裡容錯即可。"""
    seg = raw
    if "<<<URD_JSON>>>" in raw and "<<<END>>>" in raw:
        seg = raw.split("<<<URD_JSON>>>", 1)[1].split("<<<END>>>", 1)[0]
    seg = re.sub(r"^\s*```(?:json)?|```\s*$", "", seg.strip())
    try:
        return json.loads(seg)
    except Exception:
        try:
            return json.loads(re.sub(r",(\s*[}\]])", r"\1", seg))
        except Exception:
            return None


def clip(s, n=QUOTE_CLIP) -> str:
    s = str(s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[:n] + "…"


def latest_project():
    if not os.path.isdir(WORKSPACE):
        return None
    files = [f for f in os.listdir(WORKSPACE) if f.endswith(".urdproj")]
    if not files:
        return None
    newest = max(files, key=lambda f: os.path.getmtime(os.path.join(WORKSPACE, f)))
    try:
        with open(os.path.join(WORKSPACE, newest), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


# --------------------------------------------------------------------------
# 異常偵測：把我每次會人工檢查的項目自動化
# --------------------------------------------------------------------------
MEETING_NOISE = ["發言", "提問", "與會", "出席", "主持", "轉錄", "說明者", "打斷"]
# 角色若以這些字結尾就是人或組織，不算「以系統為主體」。
# 「身為系統維運人員」是合法的人類角色，早期版本會誤判成違規。
HUMAN_SUFFIX = ("人員", "員", "主管", "同仁", "使用者", "用戶", "團隊", "部門",
                "廠商", "供應商", "專員", "工程師", "管理者", "負責人", "客戶", "人")
ACTOR_RE = re.compile(r"身為\s*([^，,。]{1,20})")


def _system_actor(desc: str) -> bool:
    """判斷 User Story 是否把系統當成主體。"""
    m = ACTOR_RE.search(desc or "")
    if not m:
        return False
    actor = m.group(1).strip()
    if actor.endswith(HUMAN_SUFFIX):
        return False
    return any(w in actor for w in ("系統", "平台", "程式", "控制器", "機台", "軟體"))


def scan_extract(run_dir: str) -> dict:
    """掃描所有 p1_extract 回應，找出結構與引文層級的問題。"""
    out = {
        "chunks": 0, "parse_fail": [], "evidence_dict": [],
        "ellipsis": [], "speaker_missing": [], "noise_roles": [],
        "total_evidence": 0, "verified_false": 0,
    }
    files = sorted(f for f in os.listdir(run_dir)
                   if f.startswith("p1_extract") and f.endswith("_response.txt"))
    for fn in files:
        out["chunks"] += 1
        data = parse_json_block(read(os.path.join(run_dir, fn)))
        if not isinstance(data, dict):
            out["parse_fail"].append(fn)
            continue
        for key, items in data.items():
            if key == "roles" and isinstance(items, list):
                for r in items:
                    note = str((r or {}).get("note", "")) if isinstance(r, dict) else ""
                    if any(w in note for w in MEETING_NOISE):
                        out["noise_roles"].append("%s（%s）"
                                                  % (clip((r or {}).get("role"), 18), clip(note, 24)))
                continue
            if not isinstance(items, list):
                continue
            for it in items:
                if not isinstance(it, dict) or "evidence" not in it:
                    continue
                ev = it["evidence"]
                if isinstance(ev, dict):
                    out["evidence_dict"].append("%s / %s" % (fn.split("_response")[0], key))
                    ev = [ev]
                if not isinstance(ev, list):
                    continue
                for e in ev:
                    if not isinstance(e, dict):
                        continue
                    out["total_evidence"] += 1
                    if e.get("verified") is False:
                        out["verified_false"] += 1
                    q = str(e.get("quote", ""))
                    if "..." in q or "…" in q:
                        out["ellipsis"].append("%s %s" % (e.get("line_ref", "?"), clip(q)))
                    if str(e.get("speaker", "")).strip() in ("missing", "unknown", "null"):
                        out["speaker_missing"].append(str(e.get("line_ref", "?")))
    return out


def scan_consolidate(run_dir: str) -> dict:
    out = {"count": 0, "system_actor": [], "no_evidence": [], "priorities": Counter(),
           "has_date": 0, "sources": Counter()}
    files = sorted(f for f in os.listdir(run_dir)
                   if f.startswith("p2_consolidate") and f.endswith("_response.txt"))
    for fn in files:
        data = parse_json_block(read(os.path.join(run_dir, fn)))
        reqs = (data or {}).get("requirements") if isinstance(data, dict) else None
        if not isinstance(reqs, list):
            continue
        for r in reqs:
            if not isinstance(r, dict):
                continue
            out["count"] += 1
            desc = str(r.get("description", ""))
            if _system_actor(desc):
                out["system_actor"].append("%s %s" % (r.get("id", "?"), clip(desc, 40)))
            if not r.get("evidence"):
                out["no_evidence"].append(str(r.get("id", "?")))
            out["priorities"][str(r.get("priority", "?"))] += 1
            out["sources"][str(r.get("source", "?"))] += 1
            if str(r.get("expected_completion_date", "")).strip():
                out["has_date"] += 1
    return out


def prompt_markers(run_dir: str) -> list:
    """確認送出的 prompt 真的是新版 —— 這是上一輪誤判的主因。"""
    p1 = ""
    for fn in sorted(os.listdir(run_dir)):
        if fn.startswith("p1_extract") and fn.endswith("_prompt.txt"):
            p1 = read(os.path.join(run_dir, fn))
            break
    return [
        ("P1 引文規則", "【引文規則" in p1),
        ("P1 禁跨行拼接", "禁止跨行拼接" in p1),
        ("P1 排除規則", "【排除規則" in p1),
        ("P1 正反示範", "【正確與錯誤的引文示範】" in p1),
    ]


def mark(ok: bool) -> str:
    return "OK" if ok else "**NG**"


def section(lines: list, title: str, items: list, note: str = "", limit: int = MAX_SAMPLES):
    lines.append("")
    lines.append("**%s**：%d 筆%s" % (title, len(items), ("　" + note) if note else ""))
    for x in items[:limit]:
        lines.append("- %s" % x)
    if len(items) > limit:
        lines.append("- …其餘 %d 筆省略" % (len(items) - limit))


# --------------------------------------------------------------------------
def build_report(name=None) -> tuple:
    """產生報告內容。回傳 (報告文字, 存檔路徑)。供 main.py --report 直接呼叫。"""
    run_dir = latest_run(name)
    ts = os.path.basename(run_dir)
    files = sorted(os.listdir(run_dir))

    from core.version import stamp
    # 版本戳記要在最前面：報告不說自己是哪一版產生的，回報的人與看報告的人
    # 就會對著不同的程式碼討論同一段輸出（2026-09-02 為此白跑了一趟）。
    L = ["# URD Studio 執行診斷報告", "",
         stamp(), "",
         "執行時間　`%s`　·　落盤檔案 %d 個" % (ts, len(files)), ""]

    # --- 1 提示詞版本 ---
    L.append("## 1. 送出的提示詞版本")
    L.append("")
    L.append("| 標記 | 狀態 |")
    L.append("|---|---|")
    markers = prompt_markers(run_dir)
    for name, ok in markers:
        L.append("| %s | %s |" % (name, mark(ok)))
    if not all(ok for _, ok in markers):
        L.append("")
        L.append("> 有 NG 代表 `ai/prompts/` 底下的檔案還是舊版，"
                 "本次測試結果不能用來評估新提示詞。先跑 `tools/selfcheck.py`。")

    # --- 2 各步驟呼叫 ---
    L.append("")
    L.append("## 2. 各步驟落盤")
    L.append("")
    tags = Counter(f.split("_response")[0].rsplit("_", 1)[0]
                   for f in files if f.endswith("_response.txt"))
    L.append("| 步驟 | 呼叫數 |")
    L.append("|---|---|")
    for tag in sorted(tags):
        L.append("| `%s` | %d |" % (tag, tags[tag]))
    if not any(f.startswith("p0_terms") for f in files):
        L.append("")
        L.append("> 沒有 `p0_terms` —— Terms 步驟沒有執行，`ai/engine.py` 可能未更新。")

    # --- 3 Extract 品質 ---
    ex = scan_extract(run_dir)
    L.append("")
    L.append("## 3. Extract - P1 品質")
    L.append("")
    L.append("| 指標 | 數值 |")
    L.append("|---|---|")
    L.append("| chunk 數 | %d |" % ex["chunks"])
    L.append("| 解析失敗 | %d |" % len(ex["parse_fail"]))
    L.append("| evidence 總數 [AI 原始輸出] | %d |" % ex["total_evidence"])
    L.append("| evidence 誤用物件而非陣列 | %d |" % len(ex["evidence_dict"]))
    L.append("| 引文含刪節號 | %d |" % len(ex["ellipsis"]))
    L.append("| speaker 填 missing | %d |" % len(ex["speaker_missing"]))
    L.append("| roles 混入會議角色 | %d |" % len(ex["noise_roles"]))

    if ex["ellipsis"]:
        section(L, "引文含刪節號 - 跨行拼接，無法對回原文", ex["ellipsis"])
    if ex["evidence_dict"]:
        section(L, "evidence 是物件不是陣列", ex["evidence_dict"],
                "若 `_ev()` 未修，這些會靜默消失")
    if ex["noise_roles"]:
        section(L, "roles 混入會議角色", ex["noise_roles"])
    if ex["speaker_missing"]:
        section(L, "speaker 填 missing", ex["speaker_missing"])
    if ex["parse_fail"]:
        section(L, "解析失敗的回應", ex["parse_fail"])

    # --- 4 Consolidate 品質 ---
    cs = scan_consolidate(run_dir)
    L.append("")
    L.append("## 4. Consolidate - P2 品質")
    L.append("")
    L.append("| 指標 | 數值 |")
    L.append("|---|---|")
    L.append("| 需求數 | %d |" % cs["count"])
    L.append("| 優先序分佈 | %s |" %
             ("　".join("%s×%d" % (k, v) for k, v in cs["priorities"].items()) or "—"))
    L.append("| source 分佈 | %s |" %
             ("　".join("%s×%d" % (k, v) for k, v in cs["sources"].items()) or "—"))
    L.append("| 有填完成日 | %d |" % cs["has_date"])
    L.append("| User Story 以系統為主體 | %d |" % len(cs["system_actor"]))
    L.append("| 無 evidence 的需求 | %d |" % len(cs["no_evidence"]))
    if cs["system_actor"]:
        section(L, "User Story 以系統為主體", cs["system_actor"])
    if cs["no_evidence"]:
        section(L, "無 evidence 的需求", cs["no_evidence"])

    # --- 5 專案檔 ---
    proj = latest_project()
    if proj:
        tdoc = proj.get("transcript", {})
        doc = proj.get("document", {})
        corr = tdoc.get("corrections", [])
        L.append("")
        L.append("## 5. 產出的專案")
        L.append("")
        L.append("| 項目 | 數值 |")
        L.append("|---|---|")
        L.append("| 逐字稿 | %s / %d 行 |"
                 % (tdoc.get("filename", "—"), len(tdoc.get("lines", []))))
        L.append("| 專有名詞校正 | %d 處 |" % len(corr))
        L.append("| PII 遮罩 | %d 處 |" % len(tdoc.get("mask_table", {})))
        L.append("| 需求數 | %d |" % len(doc.get("requirements", [])))
        # 引文驗證：只有專案檔才有 verified（P1 落盤的是 AI 原始輸出，還沒驗證過）
        evs = []
        for v in (doc.get("fields") or {}).values():
            evs += v.get("evidence") or []
        for r in doc.get("requirements") or []:
            evs += r.get("evidence") or []
        bad = [e for e in evs if e.get("verified") is False]
        L.append("| 引文總數 | %d |" % len(evs))
        if evs:
            L.append("| 未能對回原文 | %d [%.0f%%] |"
                     % (len(bad), 100.0 * len(bad) / len(evs)))

        srcs = Counter(v.get("source", "?") for v in (doc.get("fields") or {}).values())
        legal = {"extracted", "inferred", "missing"}
        illegal = {k: n for k, n in srcs.items() if k not in legal}
        L.append("| 欄位 source 分佈 | %s |" %
                 "　".join("%s×%d" % (k, v) for k, v in srcs.items() if k in legal))
        if illegal:
            L.append("| **source 值不合法** | %s |" %
                     "　".join("%s×%d" % (clip(k, 24), v) for k, v in illegal.items()))
        if bad:
            section(L, "未能對回原文的引文",
                    ["%s %s" % (e.get("line_ref", "?"), clip(e.get("quote"))) for e in bad])
        if corr:
            kinds = Counter("%s→%s" % (c.get("wrong"), c.get("correct")) for c in corr)
            section(L, "校正樣本 - 請確認沒有誤改常用詞",
                    ["%s ×%d" % (k, v) for k, v in kinds.most_common()], limit=14)

    # --- 6 結論 ---
    L.append("")
    L.append("## 6. 需要人工判讀的部分")
    L.append("")
    L.append("- 上面各節標示 **NG** 或數字不為 0 的項目")
    L.append("- 若要看完整回應，檔案在 `runs/%s/`" % ts)

    text = "\n".join(L) + "\n"
    out_path = os.path.join(run_dir, "REPORT.md")
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        out_path = ""
    return text, out_path


def main() -> int:
    # 從 exe 以 --report 呼叫時 argv 會含旗標，只取不以 - 開頭的參數當時間戳
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    text, out_path = build_report(args[0] if args else None)
    print(text)
    print("=" * 60)
    print("報告已存至：%s" % (out_path or "(無法寫入)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
