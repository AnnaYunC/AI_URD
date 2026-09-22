"""逐字稿前處理（P0，全部在本地執行，不經過 AI）。

責任
----
1. 解析 .txt / .vtt / .docx -> 統一的 ``TranscriptDoc``。
2. 給每一行穩定的 line_ref（L0001…），這是全系統 evidence 追溯的唯一錨點。
3. PII 遮罩（送出前執行；還原表只留在記憶體 / 本地專案檔）。
4. 依字元數切 chunk（含 overlap），供 P1 Extract 使用。
"""

from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple

from . import pii

CHUNK_CHARS = 3500
CHUNK_OVERLAP = 0.10

# 常見贅詞（僅在 normalize 時折疊重複，不整句刪除，以免破壞語意）
_FILLERS = ["嗯", "呃", "欸", "那個那個", "就是就是"]


@dataclass
class Line:
    ref: str = ""          # L0001
    speaker: str = ""
    text: str = ""
    ts: str = ""           # 00:01:23（vtt 才有）

    def display(self) -> str:
        return ("%s：%s" % (self.speaker, self.text)) if self.speaker else self.text


@dataclass
class Chunk:
    index: int
    lines: List[Line] = field(default_factory=list)

    @property
    def first_ref(self) -> str:
        return self.lines[0].ref if self.lines else ""

    @property
    def last_ref(self) -> str:
        return self.lines[-1].ref if self.lines else ""

    def as_text(self) -> str:
        return "\n".join("[%s] %s" % (l.ref, l.display()) for l in self.lines)


def _ref_no(ref: str) -> Optional[int]:
    """行號尾端的數字。`T1-0042` / `L0042` / `0042` 都回 42。"""
    m = re.search(r"(\d+)\s*$", str(ref or ""))
    return int(m.group(1)) if m else None


@dataclass
class TranscriptDoc:
    filename: str = ""
    lines: List[Line] = field(default_factory=list)
    speakers: List[str] = field(default_factory=list)
    char_count: int = 0
    masked: bool = False
    mask_table: Dict[str, str] = field(default_factory=dict)   # 代號 -> 原文（僅本地）
    corrections: List[dict] = field(default_factory=list)      # 專有名詞校正紀錄
    language: str = ""                                        # 偵測到的語言代碼
    # 參考附件也用這個結構（見 core/attachment.py）。整條追溯鏈只依賴
    # 「一份 AI 沒改過的、有行號的文字」，換一套結構就要把 evidence 驗證、
    # Transcript 落點、chunk 切分全部再寫一次 —— 兩套驗證邏輯遲早會不一致。
    kind: str = "interview"                                   # interview | document
    source_id: str = "T1"
    # 第幾輪訪談（見 core.schema.Source.round_no）。附件與追問表沿用預設值 1，
    # 它們沒有「輪次」可言 —— 只有訪談才有第一次問、第二次再問。
    round_no: int = 1

    def line(self, ref: str) -> Optional[Line]:
        hit = next((l for l in self.lines if l.ref == ref), None)
        if hit is not None:
            return hit
        # **容錯：裸行號按編號對。**
        #
        # 2026-09-15 起 T1 的行號也帶前綴（`T1-0042`），但兩種東西還會送進
        # 舊格式的 `L0042`：一是 2026-09-15 之前存的 `.urdproj`，二是模型
        # 偶爾照舊習慣回（§4.3：不要假設它會遵守提示詞）。兩者指的是同一行，
        # 不該因為前綴不同就判成「查無此句」—— 那會讓一整份舊專案的佐證
        # 集體變成未驗證。
        #
        # **只對沒有前綴的行號做這件事。** 帶了前綴就是明確指定來源，
        # `D1-0042` 不可以在 T1 的逐字稿裡找到「第 42 行」。
        if "-" in str(ref or ""):
            return None
        n = _ref_no(ref)
        if n is None:
            return None
        return next((l for l in self.lines if _ref_no(l.ref) == n), None)

    def as_text(self) -> str:
        return "\n".join("[%s] %s" % (l.ref, l.display()) for l in self.lines)

    def chunks(self, size: int = 0, overlap: float = CHUNK_OVERLAP) -> List[Chunk]:
        # size 預設 0 代表「依偵測到的語言決定」。中日文一個字承載的資訊量遠高於
        # 拉丁字母，同一份內容的英德文字元數約是中文的 2.3 倍，沿用同一個上限
        # 會把英德逐字稿切得太碎。
        if not size:
            from .lang import get as _lang
            size = _lang(self.language).chunk_chars
        out: List[Chunk] = []
        buf: List[Line] = []
        n = 0
        for ln in self.lines:
            buf.append(ln)
            n += len(ln.text) + len(ln.speaker) + 8
            if n >= size:
                out.append(Chunk(len(out), list(buf)))
                keep = max(1, int(len(buf) * overlap))
                buf = buf[-keep:]
                n = sum(len(l.text) + len(l.speaker) + 8 for l in buf)
        if buf and (not out or len(buf) > max(1, int(CHUNK_OVERLAP * 20))):
            out.append(Chunk(len(out), list(buf)))
        return out or [Chunk(0, list(self.lines))]

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @staticmethod
    def from_dict(d: dict) -> "TranscriptDoc":
        # `kind` 與 `source_id` **一定要讀回來**。它們是 2026-08-30 加參考附件
        # 時補上的欄位，`to_dict()` 走 `asdict()` 所以一直有寫出去，但這裡漏了
        # 讀回來 —— 於是存檔再開啟之後，每一份輸入都變回 interview / T1。
        # 單一逐字稿的年代剛好都是那個值，所以**完全看不出來**；一旦同一份
        # 專案檔裡有兩份以上的來源，行號前綴與 source_id 就會靜默錯位，
        # 而錯位的結果是佐證掛到別的來源上（§4.3 那整張表講的都是這類失敗）。
        t = TranscriptDoc(
            filename=d.get("filename", ""),
            speakers=d.get("speakers", []),
            char_count=d.get("char_count", 0),
            masked=d.get("masked", False),
            mask_table=d.get("mask_table", {}),
            corrections=d.get("corrections", []),
            language=d.get("language", ""),
            kind=d.get("kind", "") or "interview",
            source_id=d.get("source_id", "") or "T1",
            round_no=max(1, int(d.get("round_no", 1) or 1)),
        )
        t.lines = [Line(**l) for l in d.get("lines", [])]
        return t


# --------------------------------------------------------------------------
# 解析
# --------------------------------------------------------------------------
# 發言者格式在不同語言與工具間差異很大，實測要涵蓋這幾種：
#   王小明：內容              中文 Teams
#   Karen (PM): text          英文會議，常在名字後加角色
#   Marco Rossi: text         純姓名
#   [Karen] text              部分轉錄工具的格式
# 括號一定要納入字元類別 —— 少了它，"Karen (PM):" 會整段被當成內文，
# 導致 evidence 的 speaker 全部落空。
_SPEAKER_RE = re.compile(
    r"^\s*([A-Za-z\u4e00-\u9fff][\w\u4e00-\u9fff .·\-'()（）]{0,28})\s*[:：]\s*(.+)$")
_BRACKET_SPEAKER_RE = re.compile(r"^\s*[\[【]([^\]】]{1,28})[\]】]\s*(.+)$")
_TS_LINE_RE = re.compile(r"^\s*(\d{1,2}:)?\d{1,2}:\d{2}([.,]\d{1,3})?\s*-->")
_TS_PREFIX_RE = re.compile(r"^\s*[\[(]?((?:\d{1,2}:)?\d{1,2}:\d{2})[\])]?\s*")


# 檔案開頭的魔術位元組。副檔名不可信 —— 實務上常見「另存新檔時手動把 .doc
# 改成 .docx」，內容其實還是舊版二進位格式。
_MAGIC = [
    (b"PK\x03\x04", "zip"),                                  # 真正的 .docx（ZIP 容器）
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole"),        # 舊版 .doc（OLE 複合文件）
    (b"{\\rtf", "rtf"),                                      # RTF 被存成 .doc
]


def sniff_format(path: str) -> str:
    """依內容判斷實際格式，回傳 zip / ole / rtf / text。"""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        return "text"
    for sig, kind in _MAGIC:
        if head.startswith(sig):
            return kind
    return "text"


def detect_protection(path: str) -> Optional[str]:
    """判斷 OLE 容器是不是加密的 Office 文件，回傳保護類型。

    加密後的 OOXML 外層是 OLE 容器，魔術位元組與舊版 .doc 完全相同，
    所以必須看串流名稱才分得出來。兩種常見型態的解法不同，要分開告知：
    - IRM / RMS：需向公司權限服務驗證，程式無法解，只能請使用者用 Word 移除保護。
    - 密碼保護：理論上可用密碼解，但本工具不收密碼，一樣請使用者另存未加密版本。
    """
    try:
        import olefile
        if not olefile.isOleFile(path):
            return None
        with olefile.OleFileIO(path) as o:
            names = {"/".join(x) for x in o.listdir()}
    except Exception:                                   # noqa: BLE001
        return None
    if any("DRMEncryptedTransform" in n for n in names):
        return "irm"
    if "EncryptionInfo" in names or "EncryptedPackage" in names:
        return "password"
    return None


def _protected_message(kind: str) -> str:
    if kind == "irm":
        return (
            "這份文件受到公司的權限保護（IRM / 限制存取），內容是加密的，程式無法讀取。\n\n"
            "請用 Word 開啟後擇一處理，再重新上傳：\n"
            "　1. 另存新檔 → 存檔類型選「純文字 (*.txt)」，編碼選 UTF-8　（最單純）\n"
            "　2. 檔案 → 資訊 → 保護文件 → 限制存取 → 不限制存取 → 另存新檔\n\n"
            "注意：直接「另存為 .docx」不會解除保護，仍然無法讀取。")
    return (
        "這份文件有密碼保護，內容是加密的，程式無法讀取。\n\n"
        "請用 Word 開啟並輸入密碼後，另存一份未設密碼的版本再上傳。")


def parse_file(path: str, mask_pii: bool = True, glossary=None) -> TranscriptDoc:
    """解析逐字稿。順序固定：解析 -> 編行號 -> 專有名詞校正 -> PII 遮罩。

    校正必須在編號之後（要記錄哪一行改過）、遮罩之前（校正後的文字才是 canonical，
    evidence 驗證比對的也是它）。
    """
    ext = os.path.splitext(path)[1].lower()
    kind = sniff_format(path)
    if kind == "zip":
        rows = _parse_docx(path)
    elif kind in ("ole", "rtf"):
        # 加密文件的外層也是 OLE，魔術位元組與舊版 .doc 相同，必須先分辨出來，
        # 否則會丟出「舊版 Word 格式」這種完全誤導的訊息。
        protection = detect_protection(path)
        if protection:
            raise RuntimeError(_protected_message(protection))
        rows = _parse_doc_legacy(path)
    elif ext == ".vtt":
        rows = _parse_vtt(_read_text(path))
    else:
        rows = _parse_plain(_read_text(path))

    doc = TranscriptDoc(filename=os.path.basename(path))
    seen: List[str] = []
    for i, (speaker, text, ts) in enumerate(rows, 1):
        text = _normalize(text)
        if not text:
            continue
        doc.lines.append(Line(ref="T1-%04d" % (len(doc.lines) + 1),
                              speaker=speaker, text=text, ts=ts))
        if speaker and speaker not in seen:
            seen.append(speaker)
    doc.speakers = seen
    from .lang import detect as _detect
    doc.language = _detect("\n".join(l.text for l in doc.lines))

    if glossary is not None:
        from .glossary import apply as _apply_glossary
        doc.corrections = [
            {"line_ref": c.line_ref, "wrong": c.wrong, "correct": c.correct}
            for c in _apply_glossary(doc, glossary)]

    doc.char_count = sum(len(l.text) for l in doc.lines)
    if mask_pii:
        apply_mask(doc)
    return doc


def assign_source(doc: TranscriptDoc, source_id: str) -> TranscriptDoc:
    """把一份逐字稿掛到指定的來源代號，並重編行號。就地修改並回傳同一個物件。

    **每一份來源都帶前綴**：`T1-0001`、`T2-0001`、`D1-0001`。

    2026-09-15 之前 T1 刻意保持裸行號 `L0001`，理由是舊的 `.urdproj`、
    mock 資料與提示詞範例全都是那個格式，加前綴會把追溯鏈一次切斷。
    使用者回報那樣「一份逐字稿是 L 開頭、第二份是 T2 開頭」很難理解 ——
    他是對的，一份文件裡兩種行號格式沒有道理。

    切斷追溯鏈的風險改用**查找容錯**解決（見 `TranscriptDoc.line()`）：
    裸行號按編號對得回來，所以舊專案檔與「模型照舊習慣回 L0042」都還是
    查得到。`source_of_ref()` 對沒有 `-` 的行號仍然回 `T1`，那條退路留著。

    只在**還沒有任何 evidence 指向它**的時候呼叫（也就是上傳當下、
    進 pipeline 之前）。之後再改行號會讓已經產生的引文全部對不回去。
    """
    sid = (source_id or "T1").strip() or "T1"
    doc.source_id = sid
    doc.kind = doc.kind or "interview"
    for i, ln in enumerate(doc.lines, 1):
        ln.ref = "%s-%04d" % (sid, i)
    return doc


def _read_text(path: str) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp950", "big5", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, LookupError):
            continue
    with open(path, "rb") as f:
        return f.read().decode("utf-8", errors="replace")


# 一行只有名字時，用來排除「其實是一句很短的話」。
# 名字不會以句末標點結尾 ——「Play.」是內容，「Ethan Chen 陳子立」是發言者。
_SENTENCE_END = ".?!。？！…,，、;；:："


def _looks_like_speaker(s: str) -> bool:
    return bool(s) and len(s) <= 28 and s[-1] not in _SENTENCE_END


def _parse_plain(raw: str) -> List[Tuple[str, str, str]]:
    """純文字／Word 逐字稿 -> `[(speaker, text, ts)]`。

    **Teams 匯出的 Word 逐字稿是「cue 區塊」格式**，三行一組：

        00:13:48.382 --> 00:13:51.822
        Elaine Chen 陳怡芳
        Okay, since it sounds that we have the conclusion...

    2026-09-17 實測，這個格式以前會壞成三件事，而且一件都不拋錯：

    1. 整行時間碼被 `_TS_PREFIX_RE` 剝掉開頭，留下 `.382 --> 00:13:51.822`
       **當成一行內容**。時間碼是 metadata（`Line.ts` 早就有這個欄位），
       給它一個行號等於讓三分之二的行號變成雜訊，也讓 chunk 預算被吃掉。
    2. 發言者自己佔一行、後面沒有冒號，所以 `_SPEAKER_RE` 完全配不到 ——
       `doc.speakers` 是空的，每一行的 speaker 都是空字串。
    3. 於是 `core/evidence.py` 那句 `if line and line.speaker:` 永遠不成立，
       **AI 自己填的 speaker 就原樣留下來了** —— §4.2 承諾的「speaker 一律
       以逐字稿為準，不採信 AI」在這個格式底下整條失效。公司用 Teams，
       這條路徑一定會走到。

    **不吃掉內容的作法**：只有在「時間碼的下一行看起來是名字，**而且這個
    cue 後面還有別的內容**」時才把它當發言者。少了後面那個條件，一個沒有
    發言者行的 cue 會被吃掉它唯一的那句話 —— 降級可以，掉內容不行。
    """
    items: List[Tuple[str, str]] = []
    for line in raw.splitlines():
        s = line.strip()
        if s:
            items.append(("ts" if _TS_LINE_RE.match(s) else "txt", s))

    rows: List[Tuple[str, str, str]] = []
    cur_speaker = ""
    ts = ""
    i, n = 0, len(items)
    while i < n:
        kind, s = items[i]
        if kind == "ts":
            ts = s.split("-->")[0].strip().split(".")[0]
            nxt = items[i + 1] if i + 1 < n else None
            after = items[i + 2] if i + 2 < n else None
            if (nxt and nxt[0] == "txt" and after and after[0] == "txt"
                    and _looks_like_speaker(nxt[1])):
                cur_speaker = nxt[1]
                i += 2                       # 時間碼與發言者都不佔行號
                continue
            i += 1
            continue

        line_ts = ts
        m = _TS_PREFIX_RE.match(s)
        if m and len(s) > len(m.group(0)):
            line_ts = m.group(1)
            s = s[m.end():]
        m = _BRACKET_SPEAKER_RE.match(s) or _SPEAKER_RE.match(s)
        if m and len(m.group(1)) <= 28:
            cur_speaker = m.group(1).strip()
            rows.append((cur_speaker, m.group(2).strip(), line_ts))
        else:
            rows.append((cur_speaker, s, line_ts))
        i += 1
    return rows


# Teams / Stream 的 VTT voice span：<v Speaker Name>內容</v>
_VTT_VOICE_RE = re.compile(r"^<v\s+([^>]+)>(.*)$", re.S)
_VTT_VOICE_ANY_RE = re.compile(r"^\s*<v\s", re.M)


def _parse_vtt(raw: str) -> List[Tuple[str, str, str]]:
    # **沒有 voice span 的 .vtt 是 cue 區塊格式，交給 `_parse_plain`。**
    #
    #     00:13:48.382 --> 00:13:51.822
    #     Elaine Chen 陳怡芳
    #     Okay, since it sounds that we have the conclusion...
    #
    # 從 Teams 網頁複製逐字稿、另存成 .vtt 就是這個樣子。2026-09-22 拿一份
    # 真實的 SSP 會議逐字稿實測：同一份內容存成 .txt 是 169 行、6 位發言者，
    # 存成 .vtt 卻是 338 行、**0 位發言者** —— 每個名字都變成一行內容，
    # 而且不拋錯。`_parse_plain` 在 2026-09-17 已經處理過這個格式，
    # 這裡只剝掉 VTT 自己的外殼（檔頭、cue 編號、樣式標籤），不另寫一套判斷
    # —— 兩套「哪一行是發言者」的規則遲早會不一致。
    if not _VTT_VOICE_ANY_RE.search(raw):
        kept = []
        for line in raw.splitlines():
            s = line.strip()
            if s.upper().startswith("WEBVTT") or s.isdigit():
                continue
            kept.append(re.sub(r"<[^>]+>", "", line))
        return _parse_plain("\n".join(kept))

    rows: List[Tuple[str, str, str]] = []
    ts = ""
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.upper().startswith("WEBVTT") or s.isdigit():
            continue
        if _TS_LINE_RE.match(s):
            ts = s.split("-->")[0].strip().split(".")[0]
            continue
        # Teams / Stream 匯出的 VTT 把發言者放在 voice span 裡：
        #   <v Karen Chen>我們需要一套新系統</v>
        # 先把它取出來再剝標籤 —— 順序反過來的話發言者會被整個吃掉，
        # 而且**不會報錯**：doc.speakers 只會剩 1 個，之後每一則 evidence
        # 都缺 speaker，追溯鏈當場少一半。公司用 Teams 逐字稿，這條路徑會走到。
        vm = _VTT_VOICE_RE.match(s)
        if vm:
            spk, rest = vm.group(1).strip(), vm.group(2)
            rows.append((spk, re.sub(r"<[^>]+>", "", rest).strip(), ts))
            continue
        s = re.sub(r"<[^>]+>", "", s)
        m = _BRACKET_SPEAKER_RE.match(s) or _SPEAKER_RE.match(s)
        if m:
            rows.append((m.group(1).strip(), m.group(2).strip(), ts))
        else:
            rows.append(("", s, ts))
    return rows


def _parse_docx(path: str) -> List[Tuple[str, str, str]]:
    try:
        import docx  # type: ignore
    except ImportError:
        raise RuntimeError("需要 python-docx 才能讀取 .docx；請先安裝或改用 .txt / .vtt")
    d = docx.Document(path)
    texts = [p.text for p in d.paragraphs]
    for tbl in d.tables:
        for row in tbl.rows:
            cells = [c.text.strip() for c in row.cells]
            if len(cells) >= 2 and cells[0] and cells[1]:
                texts.append("%s：%s" % (cells[0], " ".join(cells[1:])))
    return _parse_plain("\n".join(texts))


def _extract_doc_ole(path: str) -> Optional[str]:
    """不依賴 Word / pywin32 的舊版 .doc 文字擷取。

    .doc 是 OLE 複合文件。文字有兩種存法，必須都支援：
    1. **連續**：整段文字放在 WordDocument 的 fcMin..fcMac 區間。
    2. **piece table**：Word 的快速儲存與修訂會把文字切成不連續的片段，
       索引放在 0Table/1Table 的 Clx 結構裡。實務上多數 Word 產生的檔案屬於這種，
       只讀 fcMin..fcMac 會拿到空白或亂碼 —— 這是「偵測到是 .doc 卻讀不出東西」的主因。

    這是盡力而為的擷取：拿不到表格結構與樣式，但逐字稿只需要純文字。
    """
    try:
        import olefile
    except ImportError:
        return None
    try:
        if not olefile.isOleFile(path):
            return None
        with olefile.OleFileIO(path) as o:
            names = {"/".join(x) for x in o.listdir()}
            if "WordDocument" not in names:
                return None
            data = o.openstream("WordDocument").read()
            tbl = None
            if len(data) > 0x0C:
                which = (struct.unpack_from("<H", data, 0x0A)[0] >> 9) & 1
                for cand in ("%dTable" % which, "1Table", "0Table"):
                    if cand in names:
                        tbl = o.openstream(cand).read()
                        break
    except Exception:                                   # noqa: BLE001
        return None

    text = _doc_pieces(data, tbl)
    if text and len(text.strip()) >= 20:
        return text
    return _doc_contiguous(data)


def _doc_contiguous(data: bytes) -> Optional[str]:
    """作法 1：直接取 fcMin..fcMac，兩種編碼都試，取可列印比例高的。"""
    try:
        fc_min = struct.unpack_from("<I", data, 0x18)[0]
        fc_mac = struct.unpack_from("<I", data, 0x1C)[0]
    except struct.error:
        fc_min, fc_mac = 0, len(data)
    if not (0 < fc_min < fc_mac <= len(data)):
        fc_min, fc_mac = 0, len(data)
    blob = data[fc_min:fc_mac]
    best = None
    for enc in ("utf-16-le", "cp1252", "utf-8"):
        txt = blob.decode(enc, errors="ignore")
        score = sum(1 for c in txt if c.isprintable() or c in "\r\n\t") / max(1, len(txt))
        if best is None or score > best[0]:
            best = (score, txt)
    return best[1] if best else None


def _doc_pieces(data: bytes, tbl: Optional[bytes]) -> Optional[str]:
    """作法 2：解 piece table。

    Clx = 一連串 prc（前綴 0x01，可跳過）之後接一個 pcdt（前綴 0x02）。
    pcdt 內是 PlcPcd：(n+1) 個 4-byte CP，之後 n 個 8-byte PCD。
    PCD 的 fc 欄位第 30 位為 1 表示這段是 CP1252（單位元組），且實際位移要除以 2。
    """
    if not tbl or len(data) < 0x01AA:
        return None
    try:
        fc_clx = struct.unpack_from("<I", data, 0x01A2)[0]
        lcb_clx = struct.unpack_from("<I", data, 0x01A6)[0]
    except struct.error:
        return None
    if lcb_clx <= 0 or fc_clx + lcb_clx > len(tbl):
        return None

    clx = tbl[fc_clx:fc_clx + lcb_clx]
    i = 0
    pcdt = None
    while i < len(clx):
        kind = clx[i]
        if kind == 0x01:                       # prc：跳過
            if i + 3 > len(clx):
                break
            cb = struct.unpack_from("<H", clx, i + 1)[0]
            i += 3 + cb
        elif kind == 0x02:                     # pcdt：就是要找的
            if i + 5 > len(clx):
                break
            lcb = struct.unpack_from("<I", clx, i + 1)[0]
            pcdt = clx[i + 5:i + 5 + lcb]
            break
        else:
            break
    if not pcdt or len(pcdt) < 12:
        return None

    n = (len(pcdt) - 4) // 12               # 每片 = 4 bytes CP + 8 bytes PCD
    if n <= 0:
        return None
    cps = [struct.unpack_from("<I", pcdt, k * 4)[0] for k in range(n + 1)]
    pcd_off = (n + 1) * 4

    out = []
    for k in range(n):
        fc = struct.unpack_from("<I", pcdt, pcd_off + k * 8 + 2)[0]
        cb = cps[k + 1] - cps[k]
        if cb <= 0:
            continue
        if fc & 0x40000000:                  # 單位元組（CP1252）
            start = (fc & ~0x40000000) // 2
            out.append(data[start:start + cb].decode("cp1252", errors="ignore"))
        else:                                # UTF-16LE
            out.append(data[fc:fc + cb * 2].decode("utf-16-le", errors="ignore"))
    text = "".join(out)
    # Word 用 \x07 表示儲存格/列結尾，\x0b 表示強制換行
    for ch in ("\x07", "\x0b", "\x0c", "\r"):
        text = text.replace(ch, "\n")
    return "".join(c for c in text if c in "\n\t" or c.isprintable())


def _extract_doc_word(path: str) -> Optional[str]:
    """請本機 Word 轉檔。保真度最好，但需要 Windows + Word + pywin32 三者齊備。"""
    if os.name != "nt":
        return None
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except ImportError:
        return None

    import shutil
    import tempfile
    tmp_dir = tempfile.mkdtemp(prefix="urd_doc_")
    # 副檔名是 .docx 但內容是舊格式時，Word 會依副檔名誤判而開檔失敗。
    # 先複製成 .doc 再開，讓 Word 依內容判斷。
    src = os.path.join(tmp_dir, "source.doc")
    tmp_docx = os.path.join(tmp_dir, "converted.docx")
    word = None
    try:
        shutil.copy2(path, src)
        pythoncom.CoInitialize()
        # DispatchEx 開全新的 Word 行程，不會搶走使用者正在編輯的視窗
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = False
        doc = word.Documents.Open(os.path.abspath(src), ReadOnly=True,
                                  AddToRecentFiles=False, ConfirmConversions=False)
        doc.SaveAs2(tmp_docx, FileFormat=16)      # 16 = wdFormatDocumentDefault
        doc.Close(False)
        rows = _parse_docx(tmp_docx)
        return "\n".join(("%s：%s" % (sp, tx)) if sp else tx for sp, tx, _ in rows)
    except Exception:                                   # noqa: BLE001
        return None
    finally:
        if word is not None:
            try:
                word.Quit()
            except Exception:                           # noqa: BLE001
                pass
        try:
            import pythoncom  # type: ignore
            pythoncom.CoUninitialize()
        except Exception:                               # noqa: BLE001
            pass
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _parse_doc_legacy(path: str) -> List[Tuple[str, str, str]]:
    """舊版 Word（.doc，含副檔名被改成 .docx 的情況）。

    順序刻意是「純 Python 優先、Word COM 其次」：
    前者沒有任何外部依賴、不會彈出 Word 視窗、也不會因為使用者沒裝 Office 而失敗；
    後者保真度較好但前提太多（Windows + Word + pywin32），只當備援。
    """
    text = _extract_doc_ole(path)
    if not text or len(text.strip()) < 20:
        text = _extract_doc_word(path) or text
    if not text or len(text.strip()) < 20:
        raise RuntimeError(
            "無法讀取這個檔案。它是舊版 Word 格式（即使副檔名是 .docx）。\n"
            "請用 Word 開啟後另存為 .docx，或另存為純文字 .txt，再重新上傳。")
    return _parse_plain(text.replace("\r", "\n"))



def _normalize(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    for f in _FILLERS:
        t = re.sub("(%s[ ，,]*){2,}" % re.escape(f), f, t)
    return t


# --------------------------------------------------------------------------
# PII 遮罩
# --------------------------------------------------------------------------
# 規則本體移到 core/pii.py：參考附件要用同一份，而且附件多了「依欄位標題
# 整欄遮罩」那一層（一份 SOP 附錄常常直接是人員名冊）。這裡保留同名匯入，
# 逐字稿這條路徑的行為完全不變。
MASK_RULES = pii.MASK_RULES


def apply_mask(doc: TranscriptDoc) -> TranscriptDoc:
    """就地遮罩。遮罩後 line.text 只含代號，mask_table 保留還原對照（僅本地）。"""
    counters: Dict[str, int] = {}
    reverse: Dict[str, str] = {}
    for ln in doc.lines:
        for tag, rx in MASK_RULES:
            def _sub(m, tag=tag):
                raw = m.group(0)
                if raw in reverse:
                    return reverse[raw]
                counters[tag] = counters.get(tag, 0) + 1
                token = "<%s_%02d>" % (tag, counters[tag])
                reverse[raw] = token
                doc.mask_table[token] = raw
                return token
            ln.text = rx.sub(_sub, ln.text)
    doc.masked = bool(doc.mask_table)
    return doc


def unmask(text: str, mask_table: Dict[str, str]) -> str:
    for token, raw in mask_table.items():
        text = text.replace(token, raw)
    return text


def estimate(doc: TranscriptDoc) -> dict:
    """給 Upload 頁顯示的預估值。"""
    n_chunks = len(doc.chunks())
    calls = n_chunks + 2 + 3 + 3      # extract + consolidate + detail + narrative/roles/review
    return {
        "lines": len(doc.lines),
        "chars": doc.char_count,
        "chunks": n_chunks,
        "calls": calls,
        "minutes_low": max(1, int(calls * 0.7)),
        "minutes_high": max(2, int(calls * 1.3)),
    }
