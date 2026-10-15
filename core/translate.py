"""翻譯視圖：一次生成，兩個語言。

完整設計見 `docs/設計_翻譯視圖.md`。這裡只記實作上最關鍵的三件事。

## 一、canonical 只有一份

英文版**不是**重跑一次 pipeline 的產物，而是 canonical URD 的一個視圖。
需求條數、REQ-ID、source / confidence / evidence 四個追溯屬性因此天然
一致 —— 翻譯根本動不到它們。

2026-09-15 Emma 對英文版提了 25 項，其中 13 項的根因是同一件事：兩次
獨立生成必然不對齊（實測同一套提示詞跑兩次，需求條數就是 6↔5）。

## 二、path 定址讓結構對等變成「建構出來的」而不是「檢查出來的」

每一段可翻譯的文字都有一個位址：

    background                     欄位
    nfr_performance[2]             清單的第 3 項
    business_kpi[1][2]             表格第 2 列第 3 欄
    as_is_flow#n:A                 流程圖節點 A 的文字
    as_is_flow#e:0                 流程圖第 1 條邊的標籤
    req:REQ-01.item                需求的屬性
    req:REQ-01.main_flow[2]        需求清單的第 3 項
    analysis.summary

視圖是**拿 canonical 逐 path 換字**做出來的，所以模型不可能增刪一條需求、
不可能改掉 REQ-ID、不可能動到引文 —— 那些路徑根本不開放。`verify()` 因此
不必檢查結構，只要檢查每一段譯文的內容。

## 三、絕對不翻的東西

`Evidence.quote` 不翻。引文驗證是拿它去比對逐字稿原文，翻了之後每一則都
會變成「查無此句」，追溯鏈當場全毀（鐵則 7 的精神）。所以英文 URD 裡會
掛著受訪者的原話 —— 看起來突兀，但比翻過的引文誠實得多：翻過的引文對不回
原文，等於給了一個假的出處（§4.2a 的教訓）。

`Requirement.id`、`line_ref`、`source` / `confidence` / `status` 同理，
它們是識別碼與列舉值。`priority` 走 `core.priority.display()` 的 label_en，
不走翻譯。Section 與欄位標題走 `export/labels.py`。
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Dict, List, Optional, Tuple

from .schema import SECTIONS, Translation, URDDocument

# 需求屬性裡要翻的那些。`id` / `priority` / 日期 / 列舉值都不在裡面。
REQ_TEXT_ATTRS = ("item", "description", "scenario_description")
REQ_LIST_ATTRS = ("roles", "preconditions", "main_flow", "exception_flow",
                  "acceptance_criteria", "data_fields", "dependencies")

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?%?")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,}\b")
_CJK_RE = re.compile(r"[一-鿿]")


def digest(text: str) -> str:
    """一段原文的指紋。短雜湊就夠 —— 它只用來回答「有沒有變過」。"""
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------
# path 定址
# --------------------------------------------------------------------------
def _flow_paths(key: str, text: str) -> List[Tuple[str, str]]:
    """流程圖只開放節點文字與邊標籤，結構不開放。

    解析不了就回空清單 —— 那張圖整個不翻，原文留著。§7.1 的規則：
    看不懂的語法寧可退回原文，也不要把它吃掉一半。
    """
    from . import mermaid
    flow = mermaid.parse(text or "")
    if flow is None:
        return []
    out = []
    for n in flow.nodes:
        if (n.text or "").strip():
            out.append(("%s#n:%s" % (key, n.id), n.text))
    for i, e in enumerate(flow.edges):
        if (e.label or "").strip():
            out.append(("%s#e:%d" % (key, i), e.label))
    return out


def iter_paths(doc: URDDocument) -> List[Tuple[str, str]]:
    """這份文件裡所有**可翻譯**的文字，`(path, 原文)`。

    這是唯一的列舉入口：翻譯、過期偵測、驗證、產生視圖全部走它。
    各自列舉一次的話，四個地方遲早會不一致（§4.2a 對 `cited()` 的教訓）。
    """
    out: List[Tuple[str, str]] = []
    spec_by_key = {}
    for sec in SECTIONS:
        for fs in sec.fields:
            spec_by_key[fs.key] = fs

    for key, f in doc.fields.items():
        spec = spec_by_key.get(key)
        kind = getattr(spec, "kind", "text") if spec else "text"
        v = f.value
        if kind == "mermaid" and isinstance(v, str):
            out.extend(_flow_paths(key, v))
        elif isinstance(v, str):
            if v.strip():
                out.append((key, v))
        elif isinstance(v, list):
            for i, item in enumerate(v):
                if isinstance(item, list):                  # table
                    for j, cell in enumerate(item):
                        if isinstance(cell, str) and cell.strip():
                            out.append(("%s[%d][%d]" % (key, i, j), cell))
                elif isinstance(item, str) and item.strip():
                    out.append(("%s[%d]" % (key, i), item))

    for r in doc.requirements:
        for a in REQ_TEXT_ATTRS:
            val = getattr(r, a, "") or ""
            if val.strip():
                out.append(("req:%s.%s" % (r.id, a), val))
        for a in REQ_LIST_ATTRS:
            for i, item in enumerate(getattr(r, a, None) or []):
                if isinstance(item, str) and item.strip():
                    out.append(("req:%s.%s[%d]" % (r.id, a, i), item))
        if (getattr(r, "flow_mermaid", "") or "").strip():
            out.extend(_flow_paths("req:%s.flow_mermaid" % r.id, r.flow_mermaid))

    if (doc.analysis.summary or "").strip():
        out.append(("analysis.summary", doc.analysis.summary))
    # **追問表的題目一定要翻。** 它是拿去給受訪者填的那一份，也是這一輪
    # 唯一真正會離開我們手上的東西。2026-09-15 實測漏了這一段：英文視圖
    # 匯出的追問表，欄位標題是英文、題目卻還是中文。
    for i, sg in enumerate(doc.analysis.suggestions):
        for a in ("title", "detail", "question"):
            v = getattr(sg, a, "") or ""
            if v.strip():
                out.append(("analysis.suggestions[%d].%s" % (i, a), v))
    for i, si in enumerate(doc.analysis.strategy):
        for a in ("question", "rationale"):
            v = getattr(si, a, "") or ""
            if v.strip():
                out.append(("analysis.strategy[%d].%s" % (i, a), v))
    return out


def source_map(doc: URDDocument) -> Dict[str, str]:
    return dict(iter_paths(doc))


# --------------------------------------------------------------------------
# 產生路徑的語言一致性（鐵則 6）
# --------------------------------------------------------------------------
# 一段文字裡中文字佔多少比例才算「這段根本不是目標語言」。
#
# **不能用「有沒有中文」當判準**（`verify()` 對譯文可以，因為譯文本來就該
# 全譯完）。產生路徑不一樣：一份英文 URD 裡合理會夾著中文專有名詞、
# 人名、廠區代號，逐個抓出來只會製造一堆假警報，而假警報會讓人學會忽略
# 這個訊號。整段是中文的話比例大約九成，夾一個名字大約 1–2%。
OFF_LANG_RATIO = 0.3


def off_language(doc: URDDocument) -> List[Tuple[str, str]]:
    """`output_lang` 是拉丁語系時，回報哪幾段內容其實還是中文。

    **為什麼一定要本地做。** 七份提示詞每一份都寫著「URD 的敘述內文一律
    使用「{output_lang}」撰寫」，`p4_review.md` 也有 —— 但提示詞不是保證
    （§4.3）。2026-09-17 的實測：一份 output_lang=en 的 URD，主文全是英文，
    **Appendix 三欄整段是中文**，而畫面、統計、頁尾全部顯示正常，
    沒有任何訊號。那是 §11.1 禁止的「變弱而畫面照舊」——
    使用者會直接把它寄給 ESMC。

    這件事百分之百算得出來，所以不該問 AI，也不該只寫進提示詞。

    **刻意複用 `iter_paths()`**：它已經是「哪些文字屬於這份文件的內容」的
    唯一列舉入口，而且它**排除 `Evidence.quote`** —— 引文必須維持受訪者的
    原話，中文引文出現在英文 URD 裡是正確的，不是違規（§三、絕對不翻的
    東西）。另外寫一套列舉遲早會把引文也抓進來。

    回傳 `[(path, 原文)]`，空的代表通過。
    """
    if str(getattr(doc.meta, "output_lang", "") or "").lower().startswith(("zh", "ja")):
        return []
    out = []
    for path, text in iter_paths(doc):
        body = "".join(str(text or "").split())
        if not body:
            continue
        if len(_CJK_RE.findall(body)) / len(body) >= OFF_LANG_RATIO:
            out.append((path, text))
    return out


# --------------------------------------------------------------------------
# 過期與缺漏
# --------------------------------------------------------------------------
def status(doc: URDDocument, lang: str) -> Dict[str, List[str]]:
    """這個語言的翻譯現在是什麼狀態。純本地計算，跑幾次都一樣。

    `stale` 是這整套機制存在的理由：使用者在工作台改了一段中文之後，
    對應的英文就過期了。沒有這個判斷的話，匯出的英文版會理直氣壯地印著
    舊內容，而且完全沒有徵兆。
    """
    tr = doc.translations.get(lang)
    src = source_map(doc)
    if tr is None:
        return {"missing": sorted(src), "stale": [], "orphan": [], "ok": []}
    missing, stale, ok = [], [], []
    for path, text in src.items():
        if path not in tr.texts or not str(tr.texts[path]).strip():
            missing.append(path)
        elif tr.src_hash.get(path) != digest(text):
            stale.append(path)
        else:
            ok.append(path)
    # canonical 已經沒有的 path（例如需求被刪掉）。留著不會出錯，
    # 但要看得見，否則它會一直躺在專案檔裡。
    orphan = [p for p in tr.texts if p not in src]
    return {"missing": sorted(missing), "stale": sorted(stale),
            "orphan": sorted(orphan), "ok": sorted(ok)}


def is_usable(doc: URDDocument, lang: str) -> bool:
    """沒有任何缺漏與過期，這個語言的視圖才算可以拿出去。"""
    st = status(doc, lang)
    return bool(st["ok"]) and not st["missing"] and not st["stale"]


def record(doc: URDDocument, lang: str, texts: Dict[str, str],
           when: str = "") -> Translation:
    """把一批譯文記進文件，同時記下**當下原文的雜湊**。

    兩者一定要一起寫。只寫譯文的話，下一次 `status()` 就分不出
    「翻譯是對著現在這段原文做的」還是「原文後來被改過」。
    """
    src = source_map(doc)
    tr = doc.translations.get(lang) or Translation(lang=lang)
    for path, txt in (texts or {}).items():
        if path not in src or not str(txt).strip():
            continue
        tr.texts[path] = str(txt)
        tr.src_hash[path] = digest(src[path])
    tr.lang = lang
    if when:
        tr.translated_at = when
    doc.translations[lang] = tr
    return tr


# --------------------------------------------------------------------------
# 產生視圖
# --------------------------------------------------------------------------
def _set_flow_label(text: str, kind: str, ident: str, value: str) -> str:
    from . import mermaid
    flow = mermaid.parse(text or "")
    if flow is None:
        return text
    if kind == "n":
        n = flow.node(ident)
        if n is not None:
            n.text = value
    else:
        try:
            idx = int(ident)
        except ValueError:
            return text
        if 0 <= idx < len(flow.edges):
            flow.edges[idx].label = value
    return mermaid.dumps(flow)


def apply_view(doc: URDDocument, lang: str) -> URDDocument:
    """回傳一份**新的** URDDocument，可翻譯的文字換成譯文，其餘原封不動。

    過期或缺漏的段落**保留原文**，不是留白 —— 降級可以，掉內容不行
    （§7.1 對匯出降級的同一條規則）。哪幾段沒翻由 `status()` 回報，
    由呼叫端決定要不要擋。

    `meta.output_lang` 跟著改，所以 `export/labels.py` 的版面標籤與
    `priority.display()` 的優先級說法會自動跟上。
    """
    view = URDDocument.from_dict(doc.to_dict())     # 深拷貝，不動原件
    tr = doc.translations.get(lang)
    if tr is None:
        return view
    view.meta.output_lang = lang
    src = source_map(doc)
    for path, txt in tr.texts.items():
        if path not in src or not str(txt).strip():
            continue
        if tr.src_hash.get(path) != digest(src[path]):
            continue                                 # 過期：保留原文
        _write_path(view, path, str(txt))
    return view


def _write_path(doc: URDDocument, path: str, value: str) -> None:
    if path == "analysis.summary":
        doc.analysis.summary = value
        return
    if path.startswith("analysis."):
        rest = path[len("analysis."):]
        holder, _, attr = rest.rpartition(".")
        name, idx, _flow = _split_suffix(holder)
        seq = getattr(doc.analysis, name, None)
        if isinstance(seq, list) and idx and 0 <= idx[0] < len(seq):
            if hasattr(seq[idx[0]], attr):
                setattr(seq[idx[0]], attr, value)
        return
    if path.startswith("req:"):
        rid, _, rest = path[4:].partition(".")
        req = next((r for r in doc.requirements if r.id == rid), None)
        if req is None:
            return
        attr, idx, flow = _split_suffix(rest)
        if flow:
            cur = getattr(req, attr, "") or ""
            setattr(req, attr, _set_flow_label(cur, flow[0], flow[1], value))
        elif idx is None:
            if hasattr(req, attr):
                setattr(req, attr, value)
        else:
            lst = getattr(req, attr, None)
            if isinstance(lst, list) and 0 <= idx[0] < len(lst):
                lst[idx[0]] = value
        return
    key, idx, flow = _split_suffix(path)
    f = doc.fields.get(key)
    if f is None:
        return
    if flow:
        f.value = _set_flow_label(f.value or "", flow[0], flow[1], value)
    elif idx is None:
        f.value = value
    elif len(idx) == 1:
        if isinstance(f.value, list) and 0 <= idx[0] < len(f.value):
            f.value[idx[0]] = value
    else:
        if (isinstance(f.value, list) and 0 <= idx[0] < len(f.value)
                and isinstance(f.value[idx[0]], list)
                and 0 <= idx[1] < len(f.value[idx[0]])):
            f.value[idx[0]][idx[1]] = value


def _split_suffix(s: str):
    """`key[1][2]` -> ("key", [1, 2], None)；`key#n:A` -> ("key", None, ("n","A"))"""
    if "#" in s:
        key, _, tag = s.partition("#")
        kind, _, ident = tag.partition(":")
        return key, None, (kind, ident)
    idx: List[int] = []
    key = s
    while key.endswith("]") and "[" in key:
        head, _, num = key.rpartition("[")
        try:
            idx.insert(0, int(num[:-1]))
        except ValueError:
            break
        key = head
    return key, (idx or None), None


# --------------------------------------------------------------------------
# 本地驗證（鐵則 6）
# --------------------------------------------------------------------------
def _load_glossary():
    from . import project as proj
    from .glossary import Glossary
    return Glossary.load(os.path.join(proj.user_config_dir(), "glossary.json"),
                         proj.resource_path("config", "glossary.json"))


def protected_terms(doc: URDDocument, glossary=None) -> List[str]:
    """不可以被翻掉的詞：詞表裡的專有名詞，加上文件裡出現的全大寫縮寫。

    Emma 的 #10 #19 #25：OETC 被泛稱成 certifications、point TE step 只剩
    point T。這些是系統名稱與欄位名，翻掉之後讀的人對不回原本的系統。

    **詞表那一半在 2026-09-22 之前從來沒有生效過**，而且沒有任何訊號：
    `Glossary.load()` 少了必要的路徑參數，每次都拋 TypeError，被下面的
    `except` 吞掉；就算讀得到，`pairs()` 回的是 `(wrong, correct)`，
    舊程式取 `pair[0]` 拿到的是**聽錯的那個字**。OETC、SAP 之所以有被
    保護，只是因為全大寫縮寫那條規則剛好接住了它們 —— `point TE step`
    不是縮寫，所以一直沒被保護。

    只收**不含中日文**的詞：`秤重台` 在英文譯文裡本來就不該原樣出現
    （殘留原文檢查會叫），保護它等於讓兩條檢查互相矛盾。要保護的是系統
    名稱、代號、欄位名這類在任何語言裡都寫成同一個樣子的東西。
    """
    terms = set()
    try:
        gl = glossary if glossary is not None else _load_glossary()
        for r in gl.rules:
            correct = str(r.get("correct", "") or "").strip()
            if len(correct) >= 2 and not _CJK_RE.search(correct):
                terms.add(correct)
    except Exception:                                      # noqa: BLE001
        pass                                               # 詞表讀不到不該擋住驗證
    for _path, text in iter_paths(doc):
        for m in _ACRONYM_RE.findall(text):
            if len(m) >= 2:
                terms.add(m)
    return sorted(terms)


def verify(doc: URDDocument, lang: str) -> Dict[str, List[str]]:
    """譯文的本地檢查。**「翻得對不對」驗不了，但「有沒有保住東西」驗得出來。**

    這一節是整個設計安全的關鍵：把 Emma 回報裡可以用算的那一半，
    全部變成決定性檢查（鐵則 6）。結構對等不在這裡 —— path 定址讓它
    變成建構出來的性質，模型根本沒有機會增刪一條需求。

    回傳每一類的 `path: 說明` 清單，空的代表通過。
    """
    tr = doc.translations.get(lang)
    if tr is None:
        return {"numbers": [], "terms": [], "residual": [], "flow": []}
    src = source_map(doc)
    terms = protected_terms(doc)
    latin = not str(lang).lower().startswith(("zh", "ja"))

    numbers, term_miss, residual, flow_bad = [], [], [], []
    for path, text in src.items():
        got = tr.texts.get(path)
        if not got or tr.src_hash.get(path) != digest(text):
            continue                                       # 缺漏／過期由 status() 管

        # 數字保留（#20）：原文的每個數字都要出現在譯文裡
        miss = [n for n in _NUM_RE.findall(text) if n not in got]
        if miss:
            numbers.append("%s：少了 %s" % (path, "、".join(sorted(set(miss))[:6])))

        # 術語保留（#10 #19 #25）
        tmiss = [t for t in terms if t in text and t not in got]
        if tmiss:
            term_miss.append("%s：少了 %s" % (path, "、".join(sorted(set(tmiss))[:6])))

        # 殘留原文（#15）：英文視圖裡不該還有中文
        if latin and _CJK_RE.search(got):
            residual.append("%s：譯文裡還有 %d 個中文字"
                            % (path, len(_CJK_RE.findall(got))))

    # 流程圖結構：視圖重新序列化之後，節點與邊的數量必須跟 canonical 相同
    view = apply_view(doc, lang)
    flow_bad.extend(_flow_diff(doc, view))
    return {"numbers": numbers, "terms": term_miss,
            "residual": residual, "flow": flow_bad}


def _flow_diff(doc: URDDocument, view: URDDocument) -> List[str]:
    from . import mermaid
    out = []

    def cmp(tag, a, b):
        fa, fb = mermaid.parse(a or ""), mermaid.parse(b or "")
        if fa is None or fb is None:
            if (fa is None) != (fb is None):
                out.append("%s：翻譯後解析不了了" % tag)
            return
        if len(fa.nodes) != len(fb.nodes) or len(fa.edges) != len(fb.edges):
            out.append("%s：節點/邊的數量變了（%d/%d -> %d/%d）"
                       % (tag, len(fa.nodes), len(fa.edges),
                          len(fb.nodes), len(fb.edges)))
        elif {n.id for n in fa.nodes} != {n.id for n in fb.nodes}:
            out.append("%s：節點 ID 變了" % tag)

    for key, f in doc.fields.items():
        g = view.fields.get(key)
        if isinstance(f.value, str) and g is not None and "graph" in (f.value or "") \
                or (isinstance(f.value, str) and "flowchart" in (f.value or "")):
            cmp(key, f.value, getattr(g, "value", ""))
    for r in doc.requirements:
        r2 = next((x for x in view.requirements if x.id == r.id), None)
        if r2 is not None and (r.flow_mermaid or "").strip():
            cmp("req:%s.flow_mermaid" % r.id, r.flow_mermaid, r2.flow_mermaid)
    return out
