"""回饋代碼：把「這一次執行」壓成一行，讓使用者貼進回饋表單。

**存在的理由**：UAT 回饋表單（`docs/UAT回饋架構.md`）原本要使用者每次手填
版本戳記、素材情境、輸出語言三題，而這三件事工具自己全部都知道。
手填的版本最容易錯（要去 log 第一行找），而一則對不回版本的回報，
工程師無法判斷它講的是不是已經修掉的舊行為 —— 跟 `core/version.py`
存在的理由同一件事。

順帶把使用者**答不出來、但工程師一定要**的東西也放進去：
runs 資料夾名稱（AI 品質問題只能靠 `runs/<時間>/` 重現）、
這一次跑了多久、產出幾條需求、失敗在哪一步。

格式是用 ` | ` 分隔的六段，**照閱讀的順序排**（2026-10-15 使用者要求）：
哪一份 → 哪一版 → 結果如何 → 用了什麼素材 → 去哪裡查 → 跑了多久。

    URD 編號 | 版本 | 結果 | 情境 | runs 資料夾 | 耗時
    URD-329B74F6 | 2026-10-16.4 | ok | S1+S4+S6 | 20261007_143200 | 18min

**只留特別的資訊**：需求數拿掉了（打開那份 URD 就知道）。耗時 2026-10-15 拿掉、
**2026-10-16 加回來**：UAT 的總工時＝AI 跑的時間＋A13 人工校正，而 runs 資料夾在
使用者的電腦上，工程師拿不到 —— 不放進代碼就沒有任何地方記得到。
**接在最後面**，已經照五欄拆的人前五欄的位置不變。
輸出語言只有**不是中文時**才出現，接在情境後面（`S1+en`）—— 預設值不佔位置。

拿不到的段落一律寫 `-`，段數永遠是六。分流 Excel 依「`|` 的個數」判斷格式
（`docs/UAT表單設計說明.xlsx` 的「回饋代碼」工作表）：10/15–10/16 的五段、
10/15 之前的七段／八段代碼都照樣拆得開，`parse()` 也一樣。

**這一行不含任何會議內容**：沒有專案名稱、沒有檔名、沒有人名。
它會被貼進一份記名的表單，而表單說明明寫了不收逐字稿與 URD 內文。
**所以第一段是編號而不是 URD 名稱** —— 專案名稱常常就寫著要改的業務
（「Offer 核准流程數位化」），那正是表單說不收的東西。
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Iterable, List, Optional

from .version import BUILD

SEP = " | "
FIELDS = ("urd", "version", "outcome", "scenario", "run", "minutes")
# 2026-10-15 之前的格式（七段，或加了 URD 編號的八段）。只給 `parse()` 讀舊代碼用。
LEGACY_FIELDS = ("version", "scenario", "lang", "run", "minutes", "requirements", "outcome", "urd")
# 預設的輸出語言不寫進代碼（只留特別的資訊）。
DEFAULT_LANG = "zh-TW"
_RUN_FMT = "%Y%m%d_%H%M%S"

# 情境代碼與表單上的選項一一對應（docs/UAT回饋架構.md §1.3）。
_HUMAN = ("interview", "qa")
_DOC = ("document", "req_doc")


def scenario_codes(kinds: Iterable[str], intake: bool = False) -> List[str]:
    """這一次的素材組合 -> 情境代碼。

    S1/S2/S3 是「主體」，三選一；S4/S5/S6 是疊加的，可以同時成立。
    分法照的是**產出會不會降級**：沒有任何人講過的話（S3）整份是草稿，
    那是最需要跟其他情境分開看的一組回饋。
    """
    kinds = [k or "interview" for k in kinds]
    n_iv = sum(1 for k in kinds if k == "interview")
    has_qa = any(k == "qa" for k in kinds)
    has_doc = any(k in _DOC for k in kinds)
    out: List[str] = []
    if n_iv == 0 and not has_qa:
        out.append("S3")
    elif n_iv >= 2:
        out.append("S2")
    elif n_iv == 1:
        out.append("S1")
    if has_doc and (n_iv or has_qa):
        out.append("S4")
    if has_qa:
        out.append("S5")
    if intake:
        out.append("S6")
    return out


def run_minutes(run_dir: str) -> Optional[int]:
    """從 runs 資料夾推算這一次跑了幾分鐘。

    起點是資料夾名稱（`new_run_dir()` 用開跑時間命名），終點是裡面最後
    被寫入的檔案。**不新增專案檔欄位**：舊的 `.urdproj` 一樣算得出來，
    而 runs 被 `prune_runs()` 清掉時就老實回 None。
    """
    if not run_dir:
        return None
    try:
        start = datetime.strptime(os.path.basename(os.path.normpath(run_dir)), _RUN_FMT)
        last = max(os.path.getmtime(os.path.join(run_dir, n))
                   for n in os.listdir(run_dir))
    except (OSError, ValueError):            # 名稱不是時間戳、資料夾不在、或是空的
        return None
    secs = (datetime.fromtimestamp(last) - start).total_seconds()
    return max(0, int(round(secs / 60.0))) if secs >= 0 else None


def build(*, kinds: Iterable[str], intake: bool = False, output_lang: str = "",
          run_dir: str = "", outcome: str = "ok", urd_id: str = "") -> str:
    """組出一行回饋代碼。所有參數都是純資料，方便在沒有 Qt 的地方驗。"""
    run = os.path.basename(os.path.normpath(run_dir)) if run_dir else ""
    mins = run_minutes(run_dir) if run_dir else None
    scen = list(scenario_codes(kinds, intake))
    lang = str(output_lang or "").strip()
    if lang and lang != DEFAULT_LANG:
        scen.append(lang)
    parts = [
        urd_id or "-",
        BUILD or "-",
        _clean(outcome) or "-",
        "+".join(scen) or "-",
        run or "-",
        ("%dmin" % mins) if mins is not None else "-",
    ]
    return SEP.join(_clean(p) or "-" for p in parts)


def from_project(project) -> str:
    """跑完（或打開舊專案）時用。需求數取文件裡實際的條數。"""
    doc = project.doc
    if doc.sources:
        kinds = [s.kind for s in doc.sources]
    else:                                    # 舊專案檔：那時候只有逐字稿一種輸入
        kinds = ["interview"]
    return build(kinds=kinds,
                 intake=getattr(project, "intake", None) is not None,
                 output_lang=getattr(doc.meta, "output_lang", ""),
                 run_dir=getattr(project, "run_dir", "") or "",
                 outcome="ok",
                 urd_id=getattr(doc.meta, "urd_id", "") or "")


def from_worker(worker, failed_step: str = "") -> str:
    """跑到一半失敗時用。這時候還沒有 Project，只有 worker 手上的輸入。"""
    kinds = ([getattr(t, "kind", "") or "interview" for t in worker.transcripts]
             + [getattr(a, "kind", "") or "document" for a in worker.attachments]
             + ["qa" for _ in worker.qa_docs])
    # `worker.output_lang` 是 `core.lang.Language` 物件不是字串 —— 直接塞進去的話
    # 第三段會變成一整串 repr（驗收時抓到的）。取它的 `code`，跟成功時讀
    # `meta.output_lang` 拿到的是同一種值。
    ol = getattr(worker, "output_lang", "")
    ol = getattr(ol, "code", ol) or getattr(getattr(worker, "meta", None), "output_lang", "")
    return build(kinds=kinds,
                 intake=bool(getattr(worker, "want_intake", False)),
                 output_lang=str(ol or ""),
                 run_dir=getattr(worker, "run_dir", "") or "",
                 outcome="fail@" + (failed_step or "?"),
                 urd_id=getattr(getattr(worker, "meta", None), "urd_id", "") or "")


FORMS_FILE = "feedback_forms.json"
FORM_USAGE = "usage"      # 表單 A：使用回饋
FORM_ISSUE = "issue"      # 表單 B：問題回報


def form_url(kind: str) -> str:
    """表單網址，讀隨程式散佈的 `config/feedback_forms.json`。

    **刻意不走個人覆寫檔**：網址是我們發的，不是使用者的偏好；走覆寫檔的話
    換一份表單就要靠三方合併才換得過去（§5.4 的坑）。UAT 結束把它清空，
    按鈕就消失。只收 `https://`，設定檔寫壞時寧可不顯示按鈕，也不要開一個
    使用者看不懂的東西。
    """
    import json
    from .project import resource_dir
    try:
        with open(os.path.join(resource_dir(), "config", FORMS_FILE), encoding="utf-8") as f:
            url = str(json.load(f).get(kind, "") or "").strip()
    except Exception:                                     # noqa: BLE001
        return ""
    return url if url.startswith("https://") else ""


def parse(code: str) -> dict:
    """反向：一行代碼 -> 欄位。給分流與驗收工具用。

    **新舊格式都讀**：段數 ≥ 7 就是 2026-10-15 之前的七段／八段（`LEGACY_FIELDS`），
    換算成新的欄位；舊格式裡的輸出語言併回情境（跟新格式一樣只在非預設時出現）。
    10/15–10/16 的五段代碼沒有耗時，補 `-`。"""
    parts = [p.strip() for p in (code or "").split("|")]
    if len(parts) >= 7:
        parts += ["-"] * (len(LEGACY_FIELDS) - len(parts))
        old = dict(zip(LEGACY_FIELDS, parts[:len(LEGACY_FIELDS)]))
        scen = old["scenario"]
        if old["lang"] not in ("", "-", DEFAULT_LANG):
            scen = (scen + "+" + old["lang"]) if scen not in ("", "-") else old["lang"]
        return {"urd": old["urd"], "version": old["version"], "outcome": old["outcome"],
                "scenario": scen, "run": old["run"], "minutes": old["minutes"]}
    parts += ["-"] * (len(FIELDS) - len(parts))
    return dict(zip(FIELDS, parts[:len(FIELDS)]))


def _clean(s: str) -> str:
    """分隔符號不可以出現在段落裡，否則整排錯位。"""
    return str(s).replace("|", "/").replace("\n", " ").strip()
