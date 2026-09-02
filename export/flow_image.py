"""把 Mermaid 文字轉成圖片，給匯出用。

刻意獨立成一個模組，並且**所有失敗都靜默降級**：`export/render.py` 是純文字
邏輯，能在沒有 GUI 的情境被呼叫（`tools/report.py`、`tools/bundle.py`）。
畫圖需要 Qt 的字型系統，那裡不一定有 —— 這時候回空字串，呼叫端退回輸出
Mermaid 原始碼。**降級是可以的，丟掉內容不行。**
"""

from __future__ import annotations

import base64
from typing import Optional, Tuple

_MIME = "image/png"


def png_sized(text: str, width: int = 1100) -> Optional[Tuple[bytes, int, int]]:
    """回傳 (PNG bytes, 像素寬, 像素高)；畫不出來回 None。

    **高度一定要跟著回去。** QTextDocument 的 `<img>` 只給 width 時，
    height 會用圖片的原始像素高度而**不是**按比例縮放 —— 一張 1520x900
    的圖寫成 `width="640"` 會被畫成 640x900，整張圖縱向拉長。
    2026-09-02 公司實測的「PDF 圖片會跑版」就是這個。
    """
    try:
        from PyQt5.QtCore import QBuffer, QByteArray
        from ui.widgets.flow_canvas import render_flow_image

        img = render_flow_image(text, width=width)
        if img is None:
            return None
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QBuffer.WriteOnly)
        if not img.save(buf, "PNG"):
            return None
        return bytes(ba), int(img.width()), int(img.height())
    except Exception:                                       # noqa: BLE001
        # 匯出不該因為畫不出流程圖就整份失敗。
        return None


def png_bytes(text: str, width: int = 1100) -> Optional[bytes]:
    """回傳 PNG bytes；畫不出來（沒有 Qt、沒有 QApplication、解析失敗）回 None。"""
    got = png_sized(text, width=width)
    return got[0] if got else None


def data_uri(text: str, width: int = 1100) -> str:
    """`data:image/png;base64,...`；畫不出來回空字串。"""
    return data_uri_sized(text, width=width)[0]


def data_uri_sized(text: str, width: int = 1100) -> Tuple[str, int, int]:
    """(data URI, 像素寬, 像素高)；畫不出來回 ("", 0, 0)。"""
    got = png_sized(text, width=width)
    if not got:
        return "", 0, 0
    raw, w, h = got
    return ("data:%s;base64,%s" % (_MIME, base64.b64encode(raw).decode("ascii")),
            w, h)
