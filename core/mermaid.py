"""Mermaid flowchart 的解析、序列化與自動排版。

**這個模組存在的理由是「只有一份真相」。** 流程圖有圖形編輯器之後，
最容易犯的錯是讓「圖」和「Mermaid 文字」變成兩份各自可寫的資料 ——
兩者一旦不同步，匯出的內容就會跟畫面上看到的不一樣，而且不會有任何錯誤訊息。

所以這裡的約定是：

* **canonical 永遠是 `Field.value` 裡的那串 Mermaid 文字。**
  圖形編輯器是它的一個視圖，每次改動都立刻 `dumps()` 回字串。
* 節點座標是 Mermaid 語法表達不了的東西，寫在 `%% urd-layout:` 註解裡
  隨字串一起走。`%%` 是 Mermaid 規範的註解，其他渲染器（GitHub、mermaid.js）
  會忽略它，所以匯出的 Markdown 仍然是標準 Mermaid。
* `export/` 完全不需要知道有編輯器這件事，也不必新增 schema 欄位，
  舊的 `.urdproj` 直接相容。

`parse()` 看不懂就回 `None`，**呼叫端必須退回純文字編輯**。
AI 產出的 Mermaid 偶爾會用到這裡不支援的語法（subgraph、classDef），
那時候寧可讓使用者用文字改，也不能把看不懂的內容吃掉 —— 那是資料遺失。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# 支援的方向。其餘（TB/BT/RL）一律正規化到這兩種，排版只需要處理兩個方向。
DIR_LR = "LR"
DIR_TD = "TD"

# 節點形狀。名稱用途語意而非幾何：使用者選的是「這是一個判斷」，
# 不是「這是一個菱形」。
SHAPE_STEP = "step"          # [文字]   矩形，一般步驟
SHAPE_DECISION = "decision"  # {文字}   菱形，判斷
SHAPE_TERMINAL = "terminal"  # ([文字]) 圓角，起訖點

_SHAPE_WRAP = {
    SHAPE_STEP: ("[", "]"),
    SHAPE_DECISION: ("{", "}"),
    SHAPE_TERMINAL: ("([", "])"),
}

_LAYOUT_PREFIX = "%% urd-layout:"

# 方向可以省略（`flowchart` 單獨一行是合法的），行尾的 `;` 也是合法的。
# 早期版本兩者都不收，而**第一行不認得就整份放棄** —— 症狀是使用者在匯出裡
# 看到一段 Mermaid 原始碼而不是圖，畫面上一切正常、沒有任何錯誤訊息。
_HEADER_RE = re.compile(r"^\s*(?:flowchart|graph)(?:\s+([A-Za-z]{2}))?\s*;?\s*$", re.I)
_LAYOUT_RE = re.compile(r"^\s*%%\s*urd-layout:\s*(.*)$", re.I)
_COMMENT_RE = re.compile(r"^\s*%%")
_IGNORABLE_RE = re.compile(r"^\s*(classDef|class|style|linkStyle|click|direction)\b", re.I)
# subgraph / end 目前不支援。碰到就整份放棄，交回文字編輯。
# `subgraph` 一定是關鍵字；`end` 只有**單獨成行**時才是（它是用來關閉
# subgraph 的）。2026-09-23 實測踩到：AI 把終點節點取名 `End`，於是
# `End([完成 SSP 更新且津貼生效])` 被當成關鍵字，**整張圖解析失敗**，
# 匯出靜默退回一段 Mermaid 原始碼。而我們自己的提示詞就寫著「一定要有
# 起點與終點」—— 取名 End 再自然不過，這個坑是我們自己挖的。
_UNSUPPORTED_RE = re.compile(r"^\s*subgraph\b|^\s*end\s*;?\s*$", re.I)

_ID = r"[A-Za-z0-9_][\w\-]*"

# 節點宣告的包裝。**順序就是比對順序，長的必須排在短的前面** ——
# `\[.*?\]` 會把 `[/文字/]` 整段吃掉，斜線就變成節點文字的一部分。
_WRAPS = (
    (SHAPE_TERMINAL, "(((", ")))"),
    (SHAPE_TERMINAL, "([", "])"),
    (SHAPE_STEP, "[[", "]]"),
    (SHAPE_STEP, "[(", ")]"),
    (SHAPE_STEP, "{{", "}}"),
    (SHAPE_STEP, "[/", "/]"),
    (SHAPE_STEP, "[/", "\\]"),
    (SHAPE_STEP, "[\\", "/]"),
    (SHAPE_STEP, "[\\", "\\]"),
    (SHAPE_STEP, ">", "]"),
    (SHAPE_DECISION, "{", "}"),
    (SHAPE_TERMINAL, "((", "))"),
    (SHAPE_STEP, "[", "]"),
    (SHAPE_TERMINAL, "(", ")"),
)

# A[文字] / B{文字} / C([文字]) / D（只有 id）
_NODE_DECL_RE = re.compile(
    r"^(%s)\s*(%s)?$"
    % (_ID, "|".join("%s.*?%s" % (re.escape(o), re.escape(c))
                     for _s, o, c in _WRAPS)))

# 連線的箭頭本體。帶標籤的形式必須先試 —— `-- 是 -->` 的前兩個字元
# 也符合無標籤的 `--`，先試短的會把標籤留在節點文字裡。
_ARROW_LABELLED_RE = re.compile(
    r"-{2}\s*(?P<lab>[^>|]*?)\s*-{2,3}>"        # A -- 是 --> B / A--是-->B
    r"|-\.\s*(?P<lab2>[^>|]*?)\s*\.-*>"         # A -. 否 .-> B
    r"|={2}\s*(?P<lab3>[^>|]*?)\s*={2,3}>")     # A == 是 ==> B
_ARROW_PLAIN_RE = re.compile(r"-{2,3}>|-\.-*>|={2,3}>|-{3,}|={3,}")
_ARROW_PIPE_RE = re.compile(r"\s*\|(?P<lab>[^|]*)\|")

# 這幾個字元開頭代表「連線可能從這裡開始」，掃描時才需要停下來試。
_LINK_LEAD = "-="


@dataclass
class Node:
    id: str
    text: str = ""
    shape: str = SHAPE_STEP
    x: float = 0.0
    y: float = 0.0
    placed: bool = False          # False = 還沒有座標，需要自動排版


@dataclass
class Edge:
    src: str
    dst: str
    label: str = ""


@dataclass
class Flow:
    direction: str = DIR_LR
    nodes: List[Node] = field(default_factory=list)
    edges: List[Edge] = field(default_factory=list)

    def node(self, nid: str) -> Optional[Node]:
        return next((n for n in self.nodes if n.id == nid), None)

    def ensure(self, nid: str) -> Node:
        n = self.node(nid)
        if n is None:
            n = Node(id=nid, text=nid)
            self.nodes.append(n)
        return n

    def new_id(self) -> str:
        """給新節點一個不會撞到的 id。"""
        used = {n.id for n in self.nodes}
        i = 1
        while ("N%d" % i) in used:
            i += 1
        return "N%d" % i

    def remove_node(self, nid: str):
        self.nodes = [n for n in self.nodes if n.id != nid]
        self.edges = [e for e in self.edges if e.src != nid and e.dst != nid]

    def remove_edge(self, src: str, dst: str):
        for i, e in enumerate(self.edges):
            if e.src == src and e.dst == dst:
                del self.edges[i]
                return

    def has_edge(self, src: str, dst: str) -> bool:
        return any(e.src == src and e.dst == dst for e in self.edges)


# --------------------------------------------------------------------------
# 解析
# --------------------------------------------------------------------------
_BR_RE = re.compile(r"<br\s*/?>", re.I)


def _unwrap(raw: str) -> Tuple[str, str]:
    """把 `[文字]` 這種包裝拆成 (形狀, 文字)。"""
    raw = raw.strip()
    for shape, o, c in _WRAPS:
        if raw.startswith(o) and raw.endswith(c) and len(raw) >= len(o) + len(c):
            text = raw[len(o):-len(c)].strip()
            if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
                text = text[1:-1]
            # AI 很愛在節點文字裡用 <br/> 折行。畫在 QGraphicsScene 上它是
            # 五個沒有意義的字元，而節點寬度固定 —— 留著就等於把文字擠掉。
            return shape, _BR_RE.sub(" ", text).strip()
    return SHAPE_STEP, raw


def _split_statements(line: str) -> List[str]:
    """把一行拆成多個敘述。Mermaid 允許用 `;` 分隔，也允許只當行尾符號。

    要避開節點文字裡的 `;`，所以掃描時追蹤括號深度與引號。
    """
    out, buf, depth, quote = [], [], 0, ""
    for ch in line:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            out.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    out.append("".join(buf).strip())
    return [s for s in out if s]


def _split_chain(stmt: str) -> Optional[List]:
    """把 `A --> B -- 是 --> C` 拆成 [節點, 標籤, 節點, 標籤, 節點]。

    回 None 代表這一段裡沒有連線（呼叫端當成單純的節點宣告處理）。

    **AI 產出的長鏈一定要支援。** 舊版只認得單一條連線，
    `A --> B --> C` 會把 `B --> C` 整段當成一個節點 id 去比對、比對不到，
    然後整張圖放棄解析 —— 使用者拿到的是一段程式碼而不是流程圖。
    """
    parts: List = []
    buf: List[str] = []
    depth, quote, i, n = 0, "", 0, len(stmt)
    while i < n:
        ch = stmt[i]
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in "\"'":
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in "([{":
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch in ")]}":
            depth = max(0, depth - 1)
            buf.append(ch)
            i += 1
            continue
        if depth == 0 and ch in _LINK_LEAD:
            m = _ARROW_LABELLED_RE.match(stmt, i) or _ARROW_PLAIN_RE.match(stmt, i)
            if m:
                label = ""
                if m.re is _ARROW_LABELLED_RE:
                    label = (m.group("lab") or m.group("lab2")
                             or m.group("lab3") or "").strip()
                j = m.end()
                pipe = _ARROW_PIPE_RE.match(stmt, j)
                if pipe:
                    label = label or (pipe.group("lab") or "").strip()
                    j = pipe.end()
                parts.append("".join(buf).strip())
                parts.append(label)
                buf = []
                i = j
                continue
        buf.append(ch)
        i += 1
    if not parts:
        return None
    parts.append("".join(buf).strip())
    return parts


def _parse_endpoint(flow: Flow, chunk: str) -> Optional[str]:
    """解析連線的一端。可能同時帶著節點宣告（`A[文字]`）。"""
    m = _NODE_DECL_RE.match(chunk.strip())
    if not m:
        return None
    nid, body = m.group(1), m.group(2)
    n = flow.ensure(nid)
    if body:
        n.shape, n.text = _unwrap(body)
    elif not n.text:
        n.text = nid
    return nid


def parse(text: str) -> Optional[Flow]:
    """把 Mermaid 文字轉成 Flow。看不懂就回 None（呼叫端退回文字編輯）。"""
    if not str(text or "").strip():
        return Flow()

    lines = str(text).splitlines()
    flow = Flow()
    layout: Dict[str, Tuple[float, float]] = {}
    seen_header = False

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        m = _LAYOUT_RE.match(line)
        if m:
            layout.update(_parse_layout(m.group(1)))
            continue
        if _COMMENT_RE.match(line):
            continue
        if not seen_header:
            h = _HEADER_RE.match(line)
            if h:
                flow.direction = _norm_direction(h.group(1))
                seen_header = True
                continue
            # 第一行不是 flowchart/graph 就不是我們認得的圖
            return None

        for stmt in _split_statements(line):
            if _UNSUPPORTED_RE.match(stmt):
                # subgraph 會改變語意，不能忽略 —— 寧可退回文字編輯，
                # 也不要把看不懂的結構默默吃掉一半（§10 第 9 項）。
                return None
            if _IGNORABLE_RE.match(stmt):
                continue          # style / classDef 只影響外觀，忽略不掉內容

            chain = _split_chain(stmt)
            if chain is not None:
                ids = []
                for k in range(0, len(chain), 2):
                    nid = _parse_endpoint(flow, chain[k])
                    if not nid:
                        return None
                    ids.append(nid)
                for k in range(len(ids) - 1):
                    src, dst, label = ids[k], ids[k + 1], chain[k * 2 + 1]
                    if not flow.has_edge(src, dst):
                        flow.edges.append(Edge(src=src, dst=dst, label=label))
                continue

            if _parse_endpoint(flow, stmt):
                continue
            return None

    if not seen_header:
        return None

    for n in flow.nodes:
        if n.id in layout:
            n.x, n.y = layout[n.id]
            n.placed = True
    return flow


def _norm_direction(d: str) -> str:
    d = (d or "").upper()
    return DIR_TD if d in ("TD", "TB", "BT") else DIR_LR


def _parse_layout(blob: str) -> Dict[str, Tuple[float, float]]:
    out: Dict[str, Tuple[float, float]] = {}
    for part in blob.replace(";", " ").split():
        if "=" not in part:
            continue
        nid, _, xy = part.partition("=")
        try:
            xs, _, ys = xy.partition(",")
            out[nid.strip()] = (float(xs), float(ys))
        except ValueError:
            continue
    return out


# --------------------------------------------------------------------------
# 序列化
# --------------------------------------------------------------------------
def _quote(text: str) -> str:
    """節點文字含有括號時要加引號，否則 Mermaid 會解析錯。"""
    t = str(text or "")
    if any(ch in t for ch in "[]{}()|\"<>"):
        return '"%s"' % t.replace('"', "'")
    return t


def dumps(flow: Flow, with_layout: bool = True) -> str:
    """序列化回 Mermaid。座標寫在 `%%` 註解，其他渲染器會忽略。"""
    out = ["flowchart %s" % (flow.direction or DIR_LR)]
    for n in flow.nodes:
        o, c = _SHAPE_WRAP.get(n.shape, _SHAPE_WRAP[SHAPE_STEP])
        out.append("  %s%s%s%s" % (n.id, o, _quote(n.text or n.id), c))
    for e in flow.edges:
        if e.label:
            out.append("  %s -- %s --> %s" % (e.src, e.label, e.dst))
        else:
            out.append("  %s --> %s" % (e.src, e.dst))
    if with_layout:
        placed = [n for n in flow.nodes if n.placed]
        if placed:
            out.append("%s %s" % (_LAYOUT_PREFIX, " ".join(
                "%s=%g,%g" % (n.id, round(n.x, 1), round(n.y, 1)) for n in placed)))
    return "\n".join(out)


def summarize(text: str) -> str:
    """一句話描述這張圖，給圖片的替代文字用。解析不了回空字串。

    **這是本地計算的**，跟圖是同一份資料算出來的，所以不可能跟畫面不一致。
    看不到圖的人（讀螢幕、圖片沒載入、純文字信箱）至少知道它有多大、
    有沒有分岔 —— 原本的 `alt="flow diagram"` 等於什麼都沒說。
    """
    flow = parse(text)
    if flow is None or not flow.nodes:
        return ""
    steps = sum(1 for n in flow.nodes if n.shape != SHAPE_DECISION)
    decisions = len(flow.nodes) - steps
    bits = ["%d 個步驟" % steps]
    if decisions:
        bits.append("%d 個判斷點" % decisions)
    labelled = [e.label for e in flow.edges if e.label]
    if labelled:
        bits.append("分支：%s" % "／".join(dict.fromkeys(labelled)))
    return "，".join(bits)


def strip_layout(text: str) -> str:
    """拿掉座標註解。給「要給人看的 Mermaid」用（例如 Markdown 匯出）。"""
    return "\n".join(l for l in str(text or "").splitlines()
                     if not _LAYOUT_RE.match(l.strip()))


# --------------------------------------------------------------------------
# 自動排版
# --------------------------------------------------------------------------
NODE_W, NODE_H = 168, 56
GAP_MAIN, GAP_CROSS = 92, 40

# 超過這個層數就折行。實測 AI 產出的 as-is 流程常常是 9–12 個節點的長鏈，
# 不折行會排成 2000px 寬的一直線，在卡片裡完全看不完 ——
# 折成格狀之後同樣的內容在 700px 寬就看得完整。
WRAP_RANKS = 4


def rank_nodes(flow: Flow) -> Dict[str, int]:
    """分層：每個節點排在「所有前驅之後」。

    流程圖幾乎一定有回邊（`D -- 否 --> B` 那種重做的迴圈），
    直接算最長路徑會無限遞迴，所以先用 DFS 找出回邊並在分層時忽略它們 ——
    回邊在畫面上仍然會畫出來，只是不參與決定層級。
    """
    adj: Dict[str, List[str]] = {n.id: [] for n in flow.nodes}
    for e in flow.edges:
        if e.src in adj and e.dst in adj:
            adj[e.src].append(e.dst)

    back: set = set()
    state: Dict[str, int] = {n.id: 0 for n in flow.nodes}      # 0 未訪 1 訪問中 2 完成

    def dfs(u: str):
        state[u] = 1
        for v in adj[u]:
            if state[v] == 1:
                back.add((u, v))
            elif state[v] == 0:
                dfs(v)
        state[u] = 2

    for n in flow.nodes:
        if state[n.id] == 0:
            dfs(n.id)

    rank = {n.id: 0 for n in flow.nodes}
    # 節點數不多（實測 8–12），用鬆弛法比拓樸排序好寫也夠快。
    for _ in range(len(flow.nodes) + 1):
        changed = False
        for e in flow.edges:
            if (e.src, e.dst) in back or e.src not in rank or e.dst not in rank:
                continue
            if rank[e.dst] < rank[e.src] + 1:
                rank[e.dst] = rank[e.src] + 1
                changed = True
        if not changed:
            break
    return rank


def auto_layout(flow: Flow, force: bool = False) -> Flow:
    """給沒有座標的節點排版。`force=True` 則全部重排。

    只動 `placed=False` 的節點：使用者手動拖過的位置不該因為
    多加了一個節點就被打亂 —— 那會讓人不敢碰編輯器。
    """
    todo = flow.nodes if force else [n for n in flow.nodes if not n.placed]
    if not todo:
        return flow

    rank = rank_nodes(flow)
    buckets: Dict[int, List[Node]] = {}
    for n in flow.nodes:
        buckets.setdefault(rank.get(n.id, 0), []).append(n)

    horizontal = (flow.direction or DIR_LR) == DIR_LR
    # 每一「帶」（折行後的一列）要留多高，取決於該帶內最寬的分支。
    band_span = {}
    for r in sorted(buckets):
        band = r // WRAP_RANKS
        band_span[band] = max(band_span.get(band, 1), len(buckets[r]))
    band_off, acc = {}, 0.0
    step_cross = (NODE_H + GAP_CROSS) if horizontal else (NODE_W + GAP_CROSS)
    for band in sorted(band_span):
        band_off[band] = acc
        acc += band_span[band] * step_cross + GAP_MAIN

    for r in sorted(buckets):
        col = buckets[r]
        span = len(col)
        band, slot = r // WRAP_RANKS, r % WRAP_RANKS
        # 蛇行：偶數帶由左而右，奇數帶由右而左。折行處的連線因此變成
        # 短距離的垂直跳接，而不是橫跨整張圖的長對角線。
        if band % 2:
            slot = WRAP_RANKS - 1 - slot
        for i, n in enumerate(col):
            if n not in todo:
                continue
            main = slot * ((NODE_W + GAP_MAIN) if horizontal else (NODE_H + GAP_MAIN))
            cross = band_off[band] + (i - (span - 1) / 2.0) * step_cross
            n.x, n.y = (main, cross) if horizontal else (cross, main)
            n.placed = True
    return flow


# 補起訖節點時用的字樣。跟著**輸出語言**走，不是介面語言 ——
# 德國廠拿到的 URD 內文是德文，圖裡卻寫「開始」會很突兀。
TERMINAL_LABELS = {
    "zh-TW": ("開始", "結束"),
    "en": ("Start", "End"),
    "ja": ("開始", "終了"),
    "de": ("Start", "Ende"),
}


def ensure_terminals(flow: Flow, lang_code: str = "zh-TW") -> int:
    """確保流程圖有起點與終點。回傳補了幾個（0、1 或 2）。

    **為什麼一定要有**：一張沒有起訖的流程圖，讀的人無法判斷
    「這是完整的流程，還是被截斷的一段」。那個疑問會讓整張圖失去說服力，
    而它只要兩個節點就能消掉。

    提示詞已經要求 AI 自己畫（`p3b_narrative.md`），但**提示詞不是保證**
    （§4.3 整張表都在講這件事），所以本地補。補的是**結構不是語意** ——
    起訖節點不宣稱任何流程內容，只是把邊界畫出來。

    三種情況不補：

    * 入口／出口本來就是圓角節點 —— AI 自己畫了（而且它取的名字通常
      比「開始」更有資訊，例如「收到 Offer 需求」），不要蓋掉。
    * 找不到入度 0 的節點（純迴圈）—— 我們無從知道它從哪裡開始，
      硬指一個會是錯的。
    * 空圖。

    冪等：補完之後入口就是圓角節點，再跑一次不會重複補。
    """
    if flow is None or not flow.nodes:
        return 0
    start_label, end_label = TERMINAL_LABELS.get(lang_code, TERMINAL_LABELS["en"])

    indeg = {n.id: 0 for n in flow.nodes}
    outdeg = {n.id: 0 for n in flow.nodes}
    for e in flow.edges:
        if e.src in outdeg:
            outdeg[e.src] += 1
        if e.dst in indeg:
            indeg[e.dst] += 1

    entries = [n for n in flow.nodes if indeg.get(n.id, 0) == 0]
    exits = [n for n in flow.nodes if outdeg.get(n.id, 0) == 0]
    added = 0

    if entries and not any(n.shape == SHAPE_TERMINAL for n in entries):
        nid = flow.new_id()
        flow.nodes.insert(0, Node(id=nid, text=start_label, shape=SHAPE_TERMINAL))
        for i, n in enumerate(entries):
            flow.edges.insert(i, Edge(src=nid, dst=n.id))
        added += 1

    if exits and not any(n.shape == SHAPE_TERMINAL for n in exits):
        nid = flow.new_id()
        flow.nodes.append(Node(id=nid, text=end_label, shape=SHAPE_TERMINAL))
        for n in exits:
            flow.edges.append(Edge(src=n.id, dst=nid))
        added += 1
    return added


def normalize(text: str) -> Optional[str]:
    """parse → auto_layout → dumps。看不懂回 None。"""
    flow = parse(text)
    if flow is None:
        return None
    auto_layout(flow)
    return dumps(flow)
