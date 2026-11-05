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

import os

from core.schema import URDDocument
from . import render


def _page_html(doc: URDDocument, body: str) -> str:
    return (
        '<html><head><meta charset="utf-8"></head>'
        # 字型順序跟 ui/theme.FONT_UI 與 render 的 HTML/預覽一致：介面、預覽、
        # PDF 都以 Noto Sans TC 為主（隨程式散佈，PDF 會內嵌），使用者才不會覺得
        # 「工具的字跟匯出的字不一樣」（2026-09-04）。**DOCX 例外**：收件人的 Word
        # 不一定裝了 Noto，那邊維持微軟正黑體（2026-10-15）。
        '<body style="font-family:\'Noto Sans TC\',\'Microsoft JhengHei\','
        '\'PingFang TC\',sans-serif;'
        'color:#1F2328;">%s'
        '<p style="margin-top:24px; font-size:8pt; color:#6E7378;">%s</p>'
        '</body></html>' % (body, render.footer_text(doc)))


def _anchor_positions(td) -> dict:
    """{錨點: (第幾頁, 離該頁內容頂端多遠)}。問 Qt 的版面，不要自己估。"""
    page_h = td.pageSize().height()
    layout = td.documentLayout()
    out = {}
    block = td.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            for name in fmt.anchorNames():
                if name not in out:
                    top = layout.blockBoundingRect(block).top()
                    page = int(top // page_h)
                    out[name] = (page, top - page * page_h)
            it += 1
        block = block.next()
    return out


def _add_navigation(doc: URDDocument, path: str, positions: dict,
                    page_top: float) -> None:
    """補上側邊欄的書籤，並把目錄的連結改成文件內跳轉。

    Qt 印 PDF 時會保留 `href="#x"`，但寫成「開啟網址 #x」，點了沒有作用。
    位置它已經算好了，所以只要把動作換掉。書籤 Qt 完全不做，由 pypdf 補
    （專案本來就帶著它，讀 PDF 附件用的）。

    ``page_top`` 是內容頂端的 PDF 座標（PDF 的 y 軸由下往上）。
    """
    from pypdf import PdfWriter
    from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject,
                               NullObject)
    from pypdf.generic import Fit

    w = PdfWriter(clone_from=path)
    last = len(w.pages) - 1

    def where(name):
        page, y = positions[name]
        return min(page, last), max(0.0, page_top - y)

    parent = None
    for level, anchor, text in render.toc_entries(doc):
        if anchor not in positions:
            continue
        page, top = where(anchor)
        item = w.add_outline_item(text, page, parent=parent if level == 2 else None,
                                  fit=Fit.xyz(top=top))
        if level == 1:
            parent = item

    for pg in w.pages:
        refs = pg.get("/Annots")
        if not refs:
            continue
        keep = ArrayObject()
        for ref in refs:
            annot = ref.get_object()
            action = annot.get("/A")
            action = action.get_object() if action is not None else None
            uri = str(action.get("/URI", "")) if action is not None else None
            # Qt 也把 `<a name>` 寫成一個網址是空字串的連結，蓋在標題的第一個字上。
            # 點到不會去任何地方，有些閱讀器還會跳提示，所以拿掉。
            if uri == "" and action.get("/S") == "/URI":
                continue
            if uri and uri.startswith("#") and uri[1:] in positions:
                page, top = where(uri[1:])
                annot[NameObject("/A")] = DictionaryObject({
                    NameObject("/S"): NameObject("/GoTo"),
                    NameObject("/D"): ArrayObject([w.pages[page].indirect_reference,
                                                   NameObject("/XYZ"), NullObject(),
                                                   FloatObject(top), NullObject()])})
            keep.append(ref)
        pg[NameObject("/Annots")] = keep
    # 打開檔案就看到書籤列，不然很多人不知道有這個東西。
    w.page_mode = "/UseOutlines"
    tmp = path + ".nav.tmp"
    try:
        with open(tmp, "wb") as f:
            w.write(f)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write(doc: URDDocument, path: str, *, with_evidence: bool = True) -> str:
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
    positions = _anchor_positions(td)
    td.print_(printer)
    # 導覽是加分項，文件本身才是重點：沒有 pypdf 或處理失敗，都要交得出 PDF。
    try:
        pr = printer.pageRect(QPrinter.Point)
        paper = printer.paperRect(QPrinter.Point)
        _add_navigation(doc, path, positions, paper.height() - pr.top())
    except Exception:                                       # noqa: BLE001
        pass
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
               '<body style="font-family:\'Noto Sans TC\',\'Microsoft JhengHei\','
               '\'PingFang TC\',sans-serif; color:#1F2328;">%s</body></html>' % body)
    td.setPageSize(QSizeF(printer.pageRect(QPrinter.Point).size()))
    td.print_(printer)
    return path
