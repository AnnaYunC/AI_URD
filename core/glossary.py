"""專有名詞校正（P0 前處理，本地執行，不經 AI）。

語音辨識的逐字稿會把專有名詞聽錯：「秤重台」變「陳仲台」、「華凱」變「花開」、
「沙盤推演」變「傻反催」、「客製開發」變「剋制開發」。AI 被要求照抄原文（才能
通過 evidence 驗證），所以這些錯字會一路帶到 URD，下游讀的人看不懂。

設計原則
--------
1. **在 P0 做，不要交給 AI**。取代是決定性的，同一份逐字稿每次結果都一樣；
   交給 AI 會變成「有時改有時不改」，且會順手改掉不該改的地方。
2. **先校正、再編行號**。校正後的文字才是全系統的 canonical 原文，
   evidence 驗證比對的也是它，不會出現「引文對不上」的假警報。
3. **逐行記錄**，Transcript 分頁可以顯示哪些行被改過、改了什麼，
   使用者要能推翻工具的判斷。
4. 詞表外置於 ``config/glossary.json``，每個專案的黑話不同，
   使用者自己維護，不必動程式。
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# 預設詞表**只對中文有效**：這些是中文語音辨識的同音誤植。
# 英文 / 德文的逐字稿套用這些規則毫無意義，甚至可能誤改，
# 所以 apply() 會依 doc.language 決定要不要用（見 rules_for）。
DEFAULT_RULES: List[dict] = [
    # 一般製造業 / IT 常見的語音辨識錯誤。使用者可在 config/glossary.json 覆寫或擴充。
    {"correct": "秤重台", "wrong": ["陳仲台", "чен重台", "秤中台", "稱重台"]},
    {"correct": "沙盤推演", "wrong": ["傻反催", "沙反推演", "沙盤推言"]},
    {"correct": "客製開發", "wrong": ["剋制開發", "克制開發", "刻制開發"]},
    {"correct": "客製化", "wrong": ["剋制化", "克制化"]},
    {"correct": "POS 系統", "wrong": ["po系統", "PO系統", "破系統"]},
    {"correct": "條碼", "wrong": ["把扣", "把控", "把call", "巴扣"]},
    {"correct": "托盤", "wrong": ["偷盤", "圖盤", "拖款", "托款", "拖盤"]},
    {"correct": "取餐", "wrong": ["取材", "取參", "取消餐"]},
    {"correct": "例會", "wrong": ["離會", "利會"]},
    {"correct": "試用期", "wrong": ["不是用期", "使用期"]},
]


@dataclass
class Correction:
    line_ref: str
    wrong: str
    correct: str


# --------------------------------------------------------------------------
# AI 提案的候選詞（P0.5）
# --------------------------------------------------------------------------
NEGATION = "不沒無未別非勿莫"

# 常見到不該被整批取代的字詞。AI 若把這些列為 wrong，一律駁回。
COMMON_STOP = {
    "然後", "就是", "這樣", "那個", "可能", "應該", "還有", "或者", "因為", "所以",
    "我們", "他們", "你們", "現在", "目前", "已經", "如果", "但是", "而且", "對於",
    "系統", "資料", "問題", "部分", "時候", "東西", "地方", "方式", "情況",
    # 兩字常用動詞 / 名詞。實測 AI 曾提議「取消 -> 取餐」，
    # 但同一份逐字稿裡「取消資料」是真實術語，全域取代會直接製造假資訊。
    "取消", "完成", "開始", "結束", "確認", "使用", "提供", "需要", "進行", "處理",
    "設定", "顯示", "計算", "選擇", "增加", "減少", "改成", "變成", "決定", "討論",
    "這個", "那些", "什麼", "怎麼", "沒有", "有些", "一個", "兩個", "全部", "其他",
}

MIN_WRONG_LEN = 2
MAX_TERM_LEN = 12
# 拉丁語系的詞本來就長：`session manager -> section manager` 是 15 個字元，
# 用中文的 12 字上限會把它當成「不像專有名詞」擋掉（2026-09-22 真實英文
# 逐字稿實測）。一個單字平均 5–6 個字元，32 大約是四到五個字的片語。
MAX_LATIN_TERM_LEN = 32
MAX_HITS_PER_TERM = 200      # 單一詞取代次數上限，超過代表選到了常用字


@dataclass
class Candidate:
    """AI 提出的一筆校正建議。accepted 由使用者在確認畫面決定。"""
    correct: str = ""
    wrong: List[str] = field(default_factory=list)
    confidence: str = "low"
    reason: str = ""
    line_ref: str = ""
    quote: str = ""
    hits: int = 0                # 實際會影響幾處（本地統計，非 AI 自述）
    accepted: bool = False
    reject_reason: str = ""      # 非空代表被守門規則駁回，不顯示給使用者勾選


def _is_cjk(s: str) -> bool:
    return bool(s) and all("\u4e00" <= ch <= "\u9fff" for ch in s)


def _is_latin(s: str) -> bool:
    """判斷是否為拉丁文字組成的詞（英 / 德）。決定要不要用詞邊界取代。"""
    return bool(s) and any(ch.isascii() and ch.isalpha() for ch in s)


_ACRONYM_RE = re.compile(r"^[A-Z][A-Z0-9]{1,5}$")


def _is_acronym(s: str) -> bool:
    """全大寫縮寫（SFP、DT、SSP）。它們短，但比對時是整個詞、而且大小寫敏感。"""
    return bool(_ACRONYM_RE.match(s or ""))


def _pattern_for(wrong: str):
    """把錯詞編成取代用的 regex；中文回 None（改用純字串取代）。

    **拉丁語系一定要加詞邊界 \\b，這是實測踩到的資料損壞**：
    詞表有一條 goo -> global，英文逐字稿裡的 "Good" 變成 "globald"、
    "goodwill" 變成 "globaldwill"。接著 AI 又提案 globald -> global state
    想修補，結果變成 "global statewill"，錯誤持續放大。
    中文沒有詞邊界的概念，維持純字串取代。

    **全大寫縮寫比對時大小寫敏感**：`DT -> DD` 不可以順手把一般英文裡的
    `dt` 也改掉。縮寫的語意就是「這幾個大寫字母」。
    """
    if _is_acronym(wrong):
        return re.compile(r"\b%s\b" % re.escape(wrong))
    if _is_latin(wrong):
        return re.compile(r"\b%s\b" % re.escape(wrong), re.IGNORECASE)
    return None


def _replace(text: str, wrong: str, correct: str) -> str:
    pat = _pattern_for(wrong)
    return pat.sub(correct, text) if pat else text.replace(wrong, correct)


def _count(text: str, wrong: str) -> int:
    pat = _pattern_for(wrong)
    return len(pat.findall(text)) if pat else text.count(wrong)


def _reject(correct: str, wrong: str, known: set) -> str:
    """守門規則。回傳駁回理由，空字串代表通過。

    AI 提案不能無條件相信：改錯一個詞會讓整份 URD 出現假資訊，
    而且錯誤會透過 evidence 引文一路傳到匯出文件。這裡寧可嚴格。
    """
    if not correct or not wrong or wrong == correct:
        return "空值或未變更"
    if len(wrong) < MIN_WRONG_LEN:
        return "錯詞少於 %d 字，取代範圍過廣" % MIN_WRONG_LEN
    limit = MAX_LATIN_TERM_LEN if (_is_latin(wrong) and _is_latin(correct)) else MAX_TERM_LEN
    if len(wrong) > limit or len(correct) > limit:
        return "詞長超過 %d 字，不像專有名詞" % limit
    if wrong in COMMON_STOP or correct in COMMON_STOP:
        return "屬於常見用語，不應整批取代"
    # 自我放大：wrong 是 correct 的子字串時，每套用一次就會多疊一層。
    # 例：point -> pain point，跑三次會變成 pain pain pain point。
    # 詞表會寫回設定檔並在往後每次執行重跑，所以這是會持續惡化的錯誤。
    if wrong in correct:
        return "錯詞是正確詞的一部分，重複套用會不斷疊加"
    if _is_latin(wrong) and wrong.lower().startswith(correct.lower()):
        # 例：globald -> global state。這種規則多半是為了修補「先前的錯誤取代」
        # 而生的，本身沒有意義，留著只會讓詞表越長越歪。
        return "錯詞是正確詞的延伸，通常是為了修補先前的錯誤取代而生"
    # 例外是**錯詞與正確詞都是全大寫縮寫**（SFP -> SSP、DT -> DD）：
    # 它們用詞邊界＋大小寫敏感比對（`_pattern_for`），命中不了其他單字內部。
    # 2026-09-22 真實英文逐字稿實測，這條規則擋掉的正是系統名稱本身 ——
    # SSP 被聽成 SFP / SSB、DD 被聽成 DT，全部被駁回，詞表因此修不了這份
    # 逐字稿裡最重要的幾個詞。它們仍然算短詞，`screen()` 不會預設勾選，
    # 一定要使用者自己確認。
    if _is_latin(wrong) and len(wrong) < 4 and not (
            _is_acronym(wrong) and _is_acronym(correct)):
        return "拉丁文字少於 4 個字元，極易命中其他單字內部"
    # 否定詞增刪會反轉語意，這是最危險的一類
    if sum(c in NEGATION for c in wrong) != sum(c in NEGATION for c in correct):
        return "涉及否定詞增刪，可能反轉語意"
    if wrong in known:
        return "已存在於詞表"
    return ""


def _idempotent(pairs: List[Tuple[str, str]], sample: str) -> bool:
    """套用兩次的結果必須與套用一次相同。

    單一規則的自我放大由 ``_reject`` 擋掉，但跨規則的連鎖擋不掉
    （A→B、B→C 會讓 A 變成 C）。這裡直接用實際文字驗證，比列舉規則可靠。
    """
    def once(t: str) -> str:
        for w, c in pairs:
            t = _replace(t, w, c)
        return t
    first = once(sample)
    return once(first) == first


def screen(candidates: List["Candidate"], doc, gl: "Glossary") -> List["Candidate"]:
    """本地守門 + 命中次數統計。就地修改並回傳同一份清單。

    doc 為 TranscriptDoc。統計必須在本地做：AI 說某個詞出現很多次不能算數。
    """
    known = {w for _, w in [(c, w) for c, w in _known_pairs(gl)]}
    text = "\n".join(l.text for l in doc.lines)
    for cand in candidates:
        kept, reasons = [], []
        for w in cand.wrong:
            why = _reject(cand.correct, w, known)
            if why:
                reasons.append("%s（%s）" % (w, why))
                continue
            n = _count(text, w)
            if n == 0:
                # 拉丁詞用詞邊界比對。若「純字串搜尋找得到、加詞邊界卻找不到」，
                # 代表它只出現在其他單字內部 —— 那正是最危險的一類。
                if _is_latin(w) and w in text:
                    reasons.append("%s（只出現在其他單字內部，取代會破壞原文）" % w)
                else:
                    reasons.append("%s（逐字稿中找不到）" % w)
                continue
            if n > MAX_HITS_PER_TERM:
                reasons.append("%s（命中 %d 處，過於常見）" % (w, n))
                continue
            cand.hits += n
            kept.append(w)
        cand.wrong = kept
        if not kept:
            cand.reject_reason = "；".join(reasons) or "無有效錯詞"
            continue
        cand.reject_reason = ""
        # 取代範圍過廣的詞一律要人看過，即使 AI 說高信心。
        # 中日文是「兩字以內」，拉丁語系因為單字本來就長，門檻設在六個字元。
        risky = any((len(w) <= 2 and _is_cjk(w)) or (len(w) <= 6 and _is_latin(w))
                    for w in kept)
        cand.accepted = (cand.confidence == "high" and not risky)
        if risky:
            cand.reason = (cand.reason + "　⚠ 短詞取代範圍廣，請確認不會誤改一般用語").strip()

    # 冪等性：把通過的規則放在一起實測，攔掉跨規則的連鎖放大
    ok = [c for c in candidates if not c.reject_reason]
    pairs = gl.pairs() + [(w, c.correct) for c in ok for w in c.wrong]
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    if ok and not _idempotent(pairs, text):
        for c in ok:
            sub = [p for p in pairs if p not in [(w, c.correct) for w in c.wrong]]
            if _idempotent(sub, text):
                c.reject_reason = "與其他規則連鎖，重複套用會不斷疊加"
                pairs = sub
    return candidates


def _known_pairs(gl: "Glossary"):
    for r in gl.rules:
        for w in r.get("wrong", []):
            yield str(r.get("correct", "")), str(w)


def to_rules(candidates: List["Candidate"]) -> List[dict]:
    """把使用者勾選的候選詞轉成 rules 格式。"""
    out: List[dict] = []
    for c in candidates:
        if c.accepted and c.wrong and not c.reject_reason:
            out.append({"correct": c.correct, "wrong": list(c.wrong)})
    return out


@dataclass
class Glossary:
    """詞表。``rules`` 為 correct -> [wrong...]，比對時長詞優先避免部分覆蓋。"""
    rules: List[dict] = field(default_factory=list)
    enabled: bool = True
    # 使用者在詞表管理裡刪掉的**隨程式散佈**規則，[wrong, correct]。
    # 共用詞表是唯讀資源（鐵則 8），刪不掉原檔，只能在個人檔裡記一筆「不要用」。
    # 不記的話下一次載入它又會從共用詞表回來，使用者會以為刪除沒有作用。
    disabled: List[List[str]] = field(default_factory=list)

    @staticmethod
    def _read(path: str) -> Optional[dict]:
        if not path or not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        if isinstance(data, list):                       # 允許直接給 rules 陣列
            return {"rules": data}
        return data if isinstance(data, dict) else None

    @staticmethod
    def load(path: str, base_path: str = "") -> "Glossary":
        """讀取詞表。base_path 是隨程式散佈的共用詞表（唯讀），path 是個人詞表（可寫）。

        兩層設計的理由：共用詞表讓新同事一裝上就有基本的校正能力；
        個人詞表讓每個人的專案領域黑話各自累積，不會互相污染，
        也避免多人同時寫入同一個檔案。
        """
        base = Glossary._read(base_path) or {"rules": list(DEFAULT_RULES)}
        gl = Glossary(rules=[dict(r) for r in base.get("rules", [])],
                      enabled=bool(base.get("enabled", True)))
        user = Glossary._read(path)
        if user is not None:
            gl = gl.extend(user.get("rules", []))
            gl.enabled = bool(user.get("enabled", gl.enabled))
            gl.disabled = [[str(p[0]), str(p[1])] for p in user.get("disabled", [])
                           if isinstance(p, (list, tuple)) and len(p) == 2]
            gl._drop_disabled()
        return gl

    def _drop_disabled(self):
        off = {(w, c) for w, c in self.disabled}
        if not off:
            return
        for r in self.rules:
            c = str(r.get("correct", ""))
            r["wrong"] = [w for w in r.get("wrong", []) if (str(w), c) not in off]
        self.rules = [r for r in self.rules if r.get("wrong")]

    def save(self, path: str):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            data = {"enabled": self.enabled, "rules": self.rules}
            if self.disabled:
                data["disabled"] = self.disabled
            json.dump(data, f, ensure_ascii=False, indent=2)

    def sanitize(self) -> List[Tuple[str, str]]:
        """就地移除有害的既有規則，回傳被移除的 (wrong, correct)。

        守門規則是後來才補上的，先前存進 config/glossary.json 的規則沒有被檢查過，
        而詞表每次執行都會重跑 —— 不清掉的話舊的壞規則會持續破壞逐字稿。
        """
        removed: List[Tuple[str, str]] = []
        for r in self.rules:
            correct = str(r.get("correct", ""))
            keep = []
            for w in r.get("wrong", []):
                w = str(w)
                # 短縮寫的例外要跟 `_reject()` 一致，否則使用者確認過的
                # `SFP -> SSP` 會在下一次載入時被這裡默默刪掉。
                short = len(w) < 4 and not (_is_acronym(w) and _is_acronym(correct))
                bad_latin = _is_latin(w) and (
                    short or w.lower().startswith(correct.lower()))
                if (not w or w == correct or w in correct or w in COMMON_STOP
                        or bad_latin):
                    removed.append((w, correct))
                else:
                    keep.append(w)
            r["wrong"] = keep
        self.rules = [r for r in self.rules if r.get("wrong")]
        return removed

    def extend(self, rules: List[dict]) -> "Glossary":
        """回傳一份合併過的新詞表（不動原本的，避免副作用）。"""
        merged = [dict(r) for r in self.rules]
        index = {str(r.get("correct", "")): r for r in merged}
        for r in rules or []:
            correct = str(r.get("correct", "")).strip()
            if not correct:
                continue
            tgt = index.get(correct)
            if tgt is None:
                tgt = {"correct": correct, "wrong": []}
                merged.append(tgt)
                index[correct] = tgt
            for w in r.get("wrong", []):
                if w and w not in tgt["wrong"]:
                    tgt["wrong"].append(w)
        return Glossary(rules=merged, enabled=self.enabled,
                        disabled=[list(p) for p in self.disabled])

    def learn(self, rules: List[dict], path: str) -> Tuple[int, str]:
        """把新確認的詞寫回設定檔，讓詞表隨著使用累積。

        回傳 (新增筆數, 錯誤訊息)。錯誤訊息為空字串代表成功寫入。

        寫入失敗不應中斷 pipeline（詞表只是輔助），但**必須讓使用者知道**：
        若 exe 放在唯讀路徑（某些網路磁碟機），詞表會學不起來，
        使用者卻以為已經記住了，下一份逐字稿又要重新確認一次同樣的詞。
        """
        before = sum(len(r.get("wrong", [])) for r in self.rules)
        # 使用者剛確認過的詞，就算以前在詞表管理裡停用過，也是他現在要的。
        back = {(str(w), str(r.get("correct", ""))) for r in rules or []
                for w in r.get("wrong", [])}
        self.disabled = [p for p in self.disabled if (p[0], p[1]) not in back]
        merged = self.extend(rules)
        self.rules = merged.rules
        after = sum(len(r.get("wrong", [])) for r in self.rules)
        try:
            self.save(path)
        except OSError as e:
            return after - before, str(e)
        return after - before, ""

    def pairs(self, doc_lang: str = "") -> List[Tuple[str, str]]:
        """展開成 (wrong, correct)，長詞在前——先換長的才不會被短詞切碎。

        doc_lang 非空時，只回傳「沒有標語言」或「語言相符」的規則。
        中文的同音誤植套用在英德逐字稿上毫無意義且有害。
        """
        out: List[Tuple[str, str]] = []
        for r in self.rules:
            correct = str(r.get("correct", "")).strip()
            if not correct:
                continue
            rule_lang = str(r.get("lang", "")).strip()
            if doc_lang and rule_lang and rule_lang != doc_lang:
                continue
            for w in r.get("wrong", []):
                w = str(w).strip()
                if w and w != correct:
                    out.append((w, correct))
        out.sort(key=lambda p: len(p[0]), reverse=True)
        return out


def apply(doc, gl: Glossary) -> List[Correction]:
    """就地校正 doc.lines，回傳所有更動紀錄。必須在編行號之後、送 AI 之前呼叫。

    詞表帶有語言屬性：規則若標了 lang 就只套用在該語言的逐字稿上。
    沒標 lang 的規則視為通用（例如廠商名、系統名的英文縮寫）。
    """
    if not gl.enabled:
        return []
    pairs = gl.pairs(getattr(doc, "language", ""))
    if not pairs:
        return []
    log: List[Correction] = []
    for ln in doc.lines:
        for wrong, correct in pairs:
            if _count(ln.text, wrong):
                ln.text = _replace(ln.text, wrong, correct)
                log.append(Correction(ln.ref, wrong, correct))
    return log


def summarize(log: List[Correction]) -> str:
    if not log:
        return "專有名詞校正：無需更動"
    kinds: Dict[str, int] = {}
    for c in log:
        kinds["%s→%s" % (c.wrong, c.correct)] = kinds.get("%s→%s" % (c.wrong, c.correct), 0) + 1
    top = sorted(kinds.items(), key=lambda kv: -kv[1])[:5]
    detail = "、".join("%s×%d" % (k, v) for k, v in top)
    return "專有名詞校正：%d 行 %d 處（%s%s）" % (
        len({c.line_ref for c in log}), len(log), detail,
        "…" if len(kinds) > 5 else "")


# ---------------------------------------------------------------------------
# 詞表管理（§10 第 7 項）
# ---------------------------------------------------------------------------
# 以前只能手動編輯 `%LOCALAPPDATA%\URD Studio\config\glossary.json`。守門擋得掉
# 子字串、否定詞、常用語，擋不掉「AI 猜錯專有名詞而使用者剛好也沒發現」——
# 那一條錯的規則會在之後每一次執行都改到逐字稿。所以需要一個看得到、刪得掉
# 的地方。
#
# **人手打的規則走跟 AI 提案同一套守門。** `point -> pain point` 這種每跑一次
# 就疊一層的規則，人一樣打得出來；而詞表會持久化，錯了會持續惡化。

@dataclass
class GroupView:
    """管理畫面上的一組：一個正確詞與它的錯誤寫法。"""
    correct: str
    wrong: List[str]
    builtin: List[str]          # wrong 裡面來自隨程式散佈詞表的那些
    lang: str = ""


class GlossaryEditor:
    """在記憶體裡編輯詞表，`save()` 才寫檔。取消就什麼都不留。

    個人檔只寫「跟共用詞表不同的部分」＋停用清單：共用詞表是唯讀資源，
    新版程式加進去的詞要能自動生效，不能被個人檔裡的舊拷貝蓋住。
    """

    def __init__(self, path: str, base_path: str = ""):
        self.path = path
        base = Glossary._read(base_path) or {"rules": list(DEFAULT_RULES)}
        self._base = {(str(w), str(r.get("correct", "")))
                      for r in base.get("rules", []) for w in r.get("wrong", [])}
        self.gl = Glossary.load(path, base_path)

    # -- 讀 ------------------------------------------------------------
    def groups(self) -> List[GroupView]:
        out = []
        for r in self.gl.rules:
            c = str(r.get("correct", ""))
            ws = [str(w) for w in r.get("wrong", [])]
            if not c or not ws:
                continue
            out.append(GroupView(c, ws, [w for w in ws if (w, c) in self._base],
                                 str(r.get("lang", ""))))
        return sorted(out, key=lambda g: g.correct.lower())

    def count(self) -> int:
        return sum(len(g.wrong) for g in self.groups())

    # -- 改 ------------------------------------------------------------
    def _pairs(self) -> List[Tuple[str, str]]:
        return [(str(w), str(r.get("correct", "")))
                for r in self.gl.rules for w in r.get("wrong", [])]

    def _check(self, correct: str, wrong: str, ignore=()) -> str:
        known = {w for w, _c in self._pairs() if (w, _c) not in ignore}
        why = _reject(correct, wrong, known)
        if why:
            return why
        if any(w == correct for w, _c in self._pairs() if (w, _c) not in ignore):
            # 新的正確詞剛好是別組的錯詞：套用時它會先被換掉，這組永遠不生效。
            return "正確詞是另一組的錯誤寫法，兩條規則會互相打架"
        pairs = [(w, c) for w, c in self._pairs() if (w, c) not in ignore]
        pairs.append((wrong, correct))
        pairs.sort(key=lambda p: len(p[0]), reverse=True)
        sample = "\n".join(t for p in pairs for t in p)
        if not _idempotent(pairs, sample):
            return "跟既有規則會連鎖取代（A→B、B→C），套用兩次結果不同"
        return ""

    def add(self, correct: str, wrongs: List[str]) -> List[Tuple[str, str]]:
        """新增錯誤寫法。回傳被駁回的 (wrong, 理由)；通過的直接加進去。"""
        correct = (correct or "").strip()
        rejected: List[Tuple[str, str]] = []
        if not correct:
            return [(w, "沒有填正確詞") for w in wrongs if w.strip()] or [("", "沒有填正確詞")]
        clean = []
        for w in wrongs:
            w = w.strip()
            if w and w not in clean:
                clean.append(w)
        if not clean:
            return [("", "沒有填錯誤寫法")]
        for w in clean:
            why = self._check(correct, w)
            if why:
                rejected.append((w, why))
                continue
            self.gl = self.gl.extend([{"correct": correct, "wrong": [w]}])
            self.gl.disabled = [p for p in self.gl.disabled if (p[0], p[1]) != (w, correct)]
        return rejected

    def remove(self, correct: str, wrong: str):
        for r in self.gl.rules:
            if str(r.get("correct", "")) == correct:
                r["wrong"] = [w for w in r.get("wrong", []) if str(w) != wrong]
        self.gl.rules = [r for r in self.gl.rules if r.get("wrong")]
        if (wrong, correct) in self._base and [wrong, correct] not in self.gl.disabled:
            self.gl.disabled.append([wrong, correct])

    def remove_group(self, correct: str):
        for g in self.groups():
            if g.correct == correct:
                for w in list(g.wrong):
                    self.remove(correct, w)

    def rename(self, old: str, new: str) -> str:
        """改正確詞。整組一起改；有任何一條過不了守門就整組不動，回傳理由。"""
        new = (new or "").strip()
        if new == old:
            return ""
        g = next((x for x in self.groups() if x.correct == old), None)
        if g is None:
            return "找不到這一組"
        mine = {(w, old) for w in g.wrong}
        for w in g.wrong:
            why = self._check(new, w, ignore=mine)
            if why:
                return "%s：%s" % (w, why)
        lang = g.lang
        self.remove_group(old)
        rule = {"correct": new, "wrong": list(g.wrong)}
        if lang:
            rule["lang"] = lang
        self.gl = self.gl.extend([rule])
        return ""

    # -- 存 ------------------------------------------------------------
    def save(self) -> str:
        """寫回個人詞表。回傳錯誤訊息，空字串代表成功。"""
        own = []
        for r in self.gl.rules:
            c = str(r.get("correct", ""))
            ws = [str(w) for w in r.get("wrong", []) if (str(w), c) not in self._base]
            if ws:
                rule = {"correct": c, "wrong": ws}
                if r.get("lang"):
                    rule["lang"] = r["lang"]
                own.append(rule)
        out = Glossary(rules=own, enabled=self.gl.enabled,
                       disabled=[list(p) for p in self.gl.disabled])
        try:
            out.save(self.path)
        except (OSError, ValueError) as e:     # ValueError：路徑含非法字元
            return str(e)
        return ""
