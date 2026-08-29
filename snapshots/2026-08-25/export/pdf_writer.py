"""PDF 匯出。

走 ``QTextDocument`` + ``QPrinter``，不引入 reportlab / weasyprint / Word COM：
- Qt 已經在相依裡，不增加打包體積，也不需要機器上裝 Word。
- 中文字型由 Qt 處理，公司環境不必額外部署字型檔。
- 前代 hr_dx_tool.py 已在同樣環境驗證過這條路可行。

限制：QTextDocument 只吃 rich-text 子集（無 flex / grid / border-radius），
因此版面用 table-based 的 ``export/render.to_qt_preview`` 同一套語法，
不是匯出用的現代 CSS 版本。兩者內容一致、樣式各自最佳化。
"""

from __future__ import annotations

from core.schema import URDDocument
from . import render


def _page_html(doc: URDDocument, body: str) -> str:
    m = doc.meta
    return (
        '<html><head><meta charset="utf-8"></head>'
        '<body style="font-family:\'Microsoft JhengHei\',\'Noto Sans TC\',sans-serif;'
        'color:#1F2328;">%s'
        '<p style="margin-top:24px; font-size:8pt; color:#9AA0A6;">'
        '由 URD Studio 產出　·　%s　·　所有 Inferred 欄位為 AI 推導，請於採用前確認。</p>'
        '</body></html>' % (body, m.date))


def write(doc: URDDocument, path: str, *, with_evidence: bool = True,
          with_appendix: bool = True) -> str:
    from PyQt5.QtCore import QMarginsF, QSizeF
    from PyQt5.QtGui import QPageLayout, QPageSize, QTextDocument
    from PyQt5.QtPrintSupport import QPrinter

    body = render.to_qt_preview(doc, with_evidence=with_evidence,
                                with_appendix=with_appendix)
    # to_qt_preview 已含 <body>，這裡只取內容避免巢狀 body
    if "<body" in body:
        body = body.split(">", 1)[1] if body.startswith("<body") else body
        body = body.replace("</body>", "")

    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(path)
    layout = QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                         QMarginsF(16, 14, 16, 14), QPageLayout.Millimeter)
    printer.setPageLayout(layout)

    td = QTextDocument()
    td.setDefaultStyleSheet("body { font-size: 10pt; }")
    td.setHtml(_page_html(doc, body))
    # 版面寬度要跟著紙張走，否則表格會被裁掉
    td.setPageSize(QSizeF(printer.pageRect(QPrinter.Point).size()))
    td.print_(printer)
    return path
