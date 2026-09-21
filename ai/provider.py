"""AI 供應者抽象層。

上層（engine / UI）只認識 ``AIProvider.send()``，完全不知道底下是 Playwright、
是 Mock、還是未來真的有 API。要接入既有的 t-Genie driver，只需實作
``TGenieProvider.send()``，其餘程式一行都不用改。
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from typing import Optional

from . import contract, mockdata


class ProviderError(RuntimeError):
    pass


class AIProvider(ABC):
    name = "base"

    def start(self) -> None:
        """建立連線 / 開瀏覽器。可重複呼叫。"""

    @abstractmethod
    def send(self, prompt: str, tag: str = "", new_conversation: bool = True) -> str:
        """送出一段提示詞，回傳 AI 的完整回覆純文字。

        tag  用於落盤檔名與 Mock 分派，不影響真實供應者的行為。
        """

    def close(self) -> None:
        """釋放資源。"""

    def self_test(self) -> tuple[bool, str]:
        try:
            self.start()
            r = self.send("請只回覆 OK 兩個字。", tag="ping")
            return ("OK" in r.upper()), r[:200]
        except Exception as e:                       # noqa: BLE001
            return False, str(e)


# --------------------------------------------------------------------------
# Mock：離線開發與 UI 驗收用
# --------------------------------------------------------------------------
def _wrap(obj) -> str:
    return "%s\n%s\n%s" % (contract.BEGIN,
                           json.dumps(obj, ensure_ascii=False, indent=2),
                           contract.END)


class MockProvider(AIProvider):
    """回傳與 samples/sample_transcript.txt 對應的假資料。

    延遲刻意保留，讓 Processing 頁的進度動畫能在開發期被真實驗收。
    """
    name = "Mock"

    def __init__(self, delay: float = 0.6, on_log=None):
        self.delay = delay
        # 簽章要跟 TGenieProvider 對齊：`build()` 是共用工廠，呼叫端不該
        # 為了「這個 provider 吃不吃 on_log」而分兩種寫法。
        self.on_log = on_log or (lambda level, msg: None)
        self._counters: dict[str, int] = {}

    def send(self, prompt: str, tag: str = "", new_conversation: bool = True) -> str:
        time.sleep(self.delay)
        n = self._counters.get(tag, 0)
        self._counters[tag] = n + 1

        if tag == "ping":
            return "OK"
        if tag == "p0_terms":
            return _wrap(mockdata.TERMS)
        if tag.startswith("p1_extract_doc"):
            # 文件的擷取結果刻意不含 pain_points / to_be_wants ——
            # 示範模式也要示範「文件產不出需求」這件事，
            # 不然離屏驗收永遠看不到「待訪談確認」的樣子。
            return _wrap(mockdata.DOC_FACTS[n % len(mockdata.DOC_FACTS)])
        if tag.startswith("p1_extract"):
            return _wrap(mockdata.FACTS[n % len(mockdata.FACTS)])
        if tag == "p2_consolidate":
            return _wrap(mockdata.CONSOLIDATE)
        if tag.startswith("p3a_detail"):
            ids = [rid for rid in mockdata.DETAILS if rid in prompt]
            return _wrap({"details": {rid: mockdata.DETAILS[rid] for rid in ids}})
        if tag == "p3b_narrative":
            return _wrap(mockdata.NARRATIVE)
        if tag == "p3c_roles_nfr":
            return _wrap(mockdata.ROLES_NFR)
        if tag == "p4_review":
            return _wrap(mockdata.REVIEW)
        if tag == "p6_intake":
            return _wrap(mockdata.INTAKE)
        if tag == "p7_solution":
            return _wrap(mockdata.SOLUTION)
        return _wrap({})


# --------------------------------------------------------------------------
# t-Genie：真實實作在 ai/tgenie.py（延遲匯入，未安裝 playwright 時不影響 Mock 模式）
# --------------------------------------------------------------------------
def _tgenie(**kw) -> AIProvider:
    from .tgenie import TGenieProvider
    return TGenieProvider(**kw)


PROVIDERS = {"mock": MockProvider, "tgenie": _tgenie}


def build(kind: str = "mock", **kw) -> AIProvider:
    factory = PROVIDERS.get(kind, MockProvider)
    return factory(**kw)
