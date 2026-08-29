"""AI 回應的結構化契約。

沒有 API 就沒有 response_format，所以靠三層防線：
  1. 哨兵標記包夾    -> 從一段自然語言回覆中精準切出 JSON
  2. 常見瑕疵修補    -> 去 code fence、去尾逗號、全形引號還原
  3. repair 回合     -> 把解析錯誤訊息回丟給 AI，最多兩次（由 engine 呼叫）
三層都失敗時保留原文，讓該欄位標成 missing，而不是讓整條 pipeline 中斷。
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional, Tuple

BEGIN = "<<<URD_JSON>>>"
END = "<<<END>>>"

CONTRACT_CLAUSE = (
    "【輸出格式（務必嚴格遵守）】\n"
    "- 只輸出一段 JSON，並且用下列兩個哨兵標記包夾：\n"
    "%s\n{ ... }\n%s\n"
    "- 哨兵之外不要有任何說明文字、不要用 Markdown code fence。\n"
    "- 所有字串使用半形雙引號；不得有尾逗號；不得有註解。\n"
    "- 任何你無法從逐字稿判斷的欄位，填空字串或空陣列，並在該項的 source 標 \"missing\"，"
    "不要臆測、不要自行補完。\n"
) % (BEGIN, END)


class ContractError(ValueError):
    pass


_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.I)
_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")


def extract_block(raw: str) -> str:
    """從回覆全文取出 JSON 區塊。哨兵優先，找不到才退回大括號配對。"""
    if BEGIN in raw and END in raw:
        seg = raw.split(BEGIN, 1)[1].split(END, 1)[0]
    else:
        i, j = raw.find("{"), raw.rfind("}")
        if i < 0 or j <= i:
            raise ContractError("回覆中找不到 JSON 區塊（哨兵與大括號皆無）")
        seg = raw[i:j + 1]
    return _FENCE_RE.sub("", seg).strip()


def _repair_text(seg: str) -> str:
    seg = seg.replace("\u201c", '"').replace("\u201d", '"')
    seg = seg.replace("\uff02", '"').replace("\u3001\n", ",\n")
    seg = _TRAILING_COMMA_RE.sub(r"\1", seg)
    return seg


def parse(raw: str) -> Tuple[Optional[Any], Optional[str]]:
    """回傳 (data, error)。error 為 None 代表成功。"""
    try:
        seg = extract_block(raw)
    except ContractError as e:
        return None, str(e)
    for candidate in (seg, _repair_text(seg)):
        try:
            return json.loads(candidate), None
        except json.JSONDecodeError as e:
            err = "JSON 解析失敗：%s（第 %d 行第 %d 字）" % (e.msg, e.lineno, e.colno)
    return None, err


def repair_prompt(err: str) -> str:
    """解析失敗時回丟給 AI 的第二回合指令。"""
    return (
        "你剛才的輸出無法被解析。錯誤訊息：%s\n\n"
        "請「只」重新輸出一次修正後的 JSON，仍然用 %s 與 %s 包夾，"
        "不要任何說明文字，不要 code fence。" % (err, BEGIN, END)
    )
