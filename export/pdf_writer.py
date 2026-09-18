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
    return (
        '<html><head><meta charset="utf-8"></head>'
        # 字型順序跟 ui/theme.FONT_UI 與 render 的 HTML/預覽一致：
        # 介面、預覽、PDF、DOCX 全部以微軟正黑體為主，使用者才不會覺得
        # 「工具的字跟匯出的字不一樣」（2026-09-04）。
        '<body style="font-family:\'Microsoft JhengHei\',\'Noto Sans TC\','
        '\'PingFang TC\',sans-serif;'
        'color:#1F2328;">%s'
        '<p style="margin-top:24px; font-size:8pt; color:#9AA0A6;">%s</p>'
        '</body></html>' % (body, render.footer_text(doc)))


def write(doc: URDDocument, path: str, *, with_evidence: bool = True,
          with_appendix: bool = True) -> str:
    from PyQt5.QtCore import QMarginsF, QSizeF
    from PyQt5.QtGui import QPageLayout, QPageSize, QTextDocument
    from PyQt5.QtPrintSupport import QPrinter

    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(path)
    layout = QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                         QMarginsF(16, 14, 16, 14), QPageLayout.Millimeter)
    printer.setPageLayout(layout)

    # 流程圖的寬度要跟**紙**走，不是跟畫面走。A4 直式扣掉左右各 16mm
    # 之後只剩約 500pt；沿用畫面預覽的寬度會讓圖超出右緣被裁掉，
    # 而 QTextDocument 不會為此發出任何警告。
    page_w = printer.pageRect(QPrinter.Point).width()
    body = render.to_qt_preview(doc, with_evidence=with_evidence,
                                with_appendix=with_appendix,
                                flow_width=max(240, int(page_w) - 8))
    # to_qt_preview 已含 <body>，這裡只取內容避免巢狀 body
    if "<body" in body:
        body = body.split(">", 1)[1] if body.startswith("<body") else body
        body = body.replace("</body>", "")

    td = QTextDocument()
    td.setDefaultStyleSheet("body { font-size: 10pt; }")
    td.setHtml(_page_html(doc, body))
    # 版面寬度要跟著紙張走，否則表格會被裁掉
    td.setPageSize(QSizeF(printer.pageRect(QPrinter.Point).size()))
    td.print_(printer)
    return path


def write_intake(form, path: str) -> str:
    """Intake Form 的 PDF。走 `intake_render.to_qt_preview()`，與 URD 同一條路。

    刻意不重用上面的 `write()`：那一支的簽章、頁尾與流程圖寬度計算全部
    綁在 `URDDocument` 上，硬要共用會讓兩種文件的版面互相牽制。
    共用的是**渲染語法的限制**（table-based rich text），不是函式。
    """
    from PyQt5.QtCore import QMarginsF, QSizeF
    from PyQt5.QtGui import QPageLayout, QPageSize, QTextDocument
    from PyQt5.QtPrintSupport import QPrinter
    from . import intake_render

    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(path)
    printer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                                      QMarginsF(16, 14, 16, 14),
                                      QPageLayout.Millimeter))
    body = intake_render.to_qt_preview(form)
    if body.startswith("<body"):
        body = body.split(">", 1)[1].replace("</body>", "")
    td = QTextDocument()
    td.setDefaultStyleSheet("body { font-size: 10pt; }")
    td.setHtml('<html><head><meta charset="utf-8"></head>'
               '<body style="font-family:\'Microsoft JhengHei\',\'Noto Sans TC\','
               '\'PingFang TC\',sans-serif; color:#1F2328;">%s</body></html>' % body)
    td.setPageSize(QSizeF(printer.pageRect(QPrinter.Point).size()))
    td.print_(printer)
    return path
