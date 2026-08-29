"""語言定義、偵測與分語言參數。

三條語言軸刻意分開，不要合併：
- **輸入**（逐字稿）：自動偵測，使用者不必設定。
- **輸出**（URD 內文）：每個專案各自選，存在 Meta.output_lang。
- **UI**（介面）：使用者偏好，存在 settings.json。

為什麼分開：台灣的 HRDS 可能用繁中介面、處理德文逐字稿、產出英文 URD 給德國廠。
把三者綁在一起會逼使用者做出錯誤的組合。

偵測用字元統計，不引入外部套件 —— langdetect / langid 這類套件會多出十幾 MB 的
模型檔，而我們只需要分辨四種差異極大的語系，字元分佈就足夠可靠。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional


@dataclass(frozen=True)
class Language:
    code: str            # zh-TW / en / ja / de
    label: str           # 下拉選單顯示用（一律用該語言自己的寫法）
    prompt_name: str     # 寫進提示詞的名稱，要讓 AI 明確理解
    chunk_chars: int     # 切 chunk 的字元上限
    fillers: str         # 比對引文時要剝除的語助詞


# chunk_chars 的差異很大且必須分開：中日文一個字承載的資訊量遠高於拉丁字母，
# 同一份會議內容轉成英文或德文，字元數約是中文的 2.3 倍。
# 沿用中文的 3500 會把英德逐字稿切得太碎，呼叫次數翻倍且上下文破碎。
LANGUAGES: List[Language] = [
    Language("zh-TW", "繁體中文", "繁體中文（台灣用語）", 3500, "呃嗯欸喔哦啊唉齁蛤"),
    Language("en", "English", "English", 8000, ""),
    Language("ja", "日本語", "日本語", 3500, "えーとえっとあのそのまあ"),
    Language("de", "Deutsch", "Deutsch", 8000, ""),
]

BY_CODE = {l.code: l for l in LANGUAGES}
DEFAULT = "zh-TW"

# 英德文的語助詞是「詞」不是「字」，要整詞剝除，不能逐字元處理
WORD_FILLERS = {
    "en": (" um ", " uh ", " erm ", " you know ", " i mean ", " like ", " sort of "),
    "de": (" äh ", " ähm ", " also ", " halt ", " ja so "),
}


def get(code: str) -> Language:
    return BY_CODE.get(str(code or "").strip(), BY_CODE[DEFAULT])


def label_of(code: str) -> str:
    return get(code).label


# --------------------------------------------------------------------------
# 偵測
# --------------------------------------------------------------------------
_HAN = re.compile(r"[\u4e00-\u9fff]")
_KANA = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")
_LATIN = re.compile(r"[A-Za-zÄÖÜäöüß]")

# 德文與英文都是拉丁字母，靠特徵詞區分。取高頻功能詞，且避開兩者共通的字。
_DE_HINT = re.compile(
    r"\b(?:der|die|das|und|nicht|wir|ist|ein|eine|mit|auch|für|über|"
    r"müssen|können|sollen|werden|dass|weil|aber|sehr|schon)\b", re.I)
_EN_HINT = re.compile(
    r"\b(?:the|and|that|have|with|this|from|they|would|there|"
    r"should|could|because|about|which|their|what|when)\b", re.I)


def detect(text: str) -> str:
    """回傳語言代碼。判斷不出來時回傳 DEFAULT，不猜。"""
    sample = (text or "")[:20000]
    if not sample.strip():
        return DEFAULT

    kana = len(_KANA.findall(sample))
    han = len(_HAN.findall(sample))
    latin = len(_LATIN.findall(sample))
    total = kana + han + latin
    if total < 20:
        return DEFAULT

    # 假名只要有一定比例就是日文 —— 日文一定夾雜漢字，但中文不會有假名
    if kana >= max(10, total * 0.03):
        return "ja"
    if han >= total * 0.2:
        return "zh-TW"
    if latin >= total * 0.6:
        de = len(_DE_HINT.findall(sample))
        en = len(_EN_HINT.findall(sample))
        if de > en:
            return "de"
        if en > 0:
            return "en"
        # 拉丁字母但看不出是哪一種，回英文比回中文合理
        return "en"
    return DEFAULT


def strip_fillers(text: str, code: str) -> str:
    """把語助詞換成空白，供引文比對使用。不改動原始逐字稿。"""
    lang = get(code)
    out = text
    for w in WORD_FILLERS.get(lang.code, ()):
        out = re.sub(re.escape(w), " ", out, flags=re.I)
    return out
