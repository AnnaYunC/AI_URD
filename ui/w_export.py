"""Export — 格式選擇、輸出選項與即時預覽。"""

from __future__ import annotations

import os
from typing import Optional

from core.i18n import tr
from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                             QMessageBox, QPushButton, QTextBrowser, QVBoxLayout,
                             QWidget)

from core.project import Project, workspace_dir
from core.schema import URDDocument
from export import docx_writer, pdf_writer, render
from . import theme as T
from .widgets.common import card, hline, label, spacer

FORMATS = [
    ("html", "HTML", tr("自包含單檔，可直接寄信或用瀏覽器開啟"), True),
    ("docx", "DOCX", tr("Word 文件，可再編輯"), True),
    ("pdf", "PDF", tr("列印與歸檔用"), True),
    ("json", "JSON", tr("機器可讀，供下游程式使用"), True),
    ("md", "Markdown", tr("純文字格式，供下游 AI 產出 PRD 使用"), True),
]

OPTIONS = [
    ("evidence", tr("包含逐字稿佐證引文"), True),
    ("appendix", tr("包含 Appendix（待確認 / 假設 / 名詞）"), True),
    ("handoff", tr("包含 PRD 交接註記（寫在 Markdown 檔尾，需用文字編輯器開啟才看得到）"), True),
]


class ExportPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Optional[Project] = None
        self.checks = {}
        self.opts = {}
        self._build()

    def _build(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        lay.setSpacing(T.S4)

        # ---- 左：格式 + 選項 ----
        left = QWidget(); left.setFixedWidth(T.sp(320))
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(T.S4)

        fc, fl = card()
        fl.addWidget(label("FORMAT", "Overline"))
        for key, name, desc, enabled in FORMATS:
            row = QWidget(); row.setStyleSheet("background:transparent;")
            rl = QHBoxLayout(row); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(T.S3)
            chk = QCheckBox()
            chk.setChecked(enabled and key in ("html", "md"))
            chk.setEnabled(enabled)
            chk.stateChanged.connect(self._refresh_btn)
            self.checks[key] = chk
            rl.addWidget(chk, 0, Qt.AlignTop)
            col = QVBoxLayout(); col.setSpacing(1)
            n = QLabel(name)
            n.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;"
                            % (T.FS_MD, T.TEXT if enabled else T.TEXT_3))
            d = QLabel(desc)
            d.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
            d.setWordWrap(True)
            col.addWidget(n); col.addWidget(d)
            rl.addLayout(col, 1)
            fl.addWidget(row)
        ll.addWidget(fc)

        oc, ol = card()
        ol.addWidget(label("OPTIONS", "Overline"))
        for key, name, default in OPTIONS:
            chk = QCheckBox(name)
            chk.setChecked(default)
            chk.stateChanged.connect(self._refresh_preview)
            self.opts[key] = chk
            ol.addWidget(chk)
        ll.addWidget(oc)

        ll.addStretch(1)
        self.btn = QPushButton("Export")
        self.btn.setObjectName("Primary")
        self.btn.clicked.connect(self._export)
        ll.addWidget(self.btn)
        self.status = label("", "Faint")
        self.status.setWordWrap(True)
        ll.addWidget(self.status)
        lay.addWidget(left)

        # ---- 右：預覽 ----
        right, rl = card(padding=0, spacing=0)
        head = QWidget(); head.setStyleSheet("background:transparent;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(T.S4, T.S3, T.S4, T.S3)
        hl.addWidget(label("PREVIEW", "Overline"))
        hl.addStretch(1)
        self.pv_tag = label(tr("樣式為簡化版，實際輸出以瀏覽器為準"), "Faint")
        hl.addWidget(self.pv_tag)
        self.btn_browser = QPushButton(tr("在瀏覽器中開啟"))
        self.btn_browser.setObjectName("Pill")
        self.btn_browser.setToolTip(
            tr("以系統預設瀏覽器開啟完整樣式的 HTML，保真度 100%"))
        self.btn_browser.clicked.connect(self._open_in_browser)
        hl.addWidget(self.btn_browser)
        rl.addWidget(head)
        rl.addWidget(hline())
        self.preview = QTextBrowser()
        self.preview.setFrameShape(QFrame.NoFrame)
        self.preview.setStyleSheet("QTextBrowser { background:%s; border:none; padding:%dpx; }"
                                   % (T.SURFACE, T.S4))
        rl.addWidget(self.preview, 1)
        lay.addWidget(right, 1)

    # ------------------------------------------------------------------
    def set_project(self, project: Project):
        self.project = project
        self._refresh_preview()
        self._refresh_btn()

    def _kw(self) -> dict:
        return {"with_evidence": self.opts["evidence"].isChecked(),
                "with_appendix": self.opts["appendix"].isChecked()}

    def _refresh_btn(self):
        self.btn.setEnabled(bool(self.project) and any(c.isChecked() for c in self.checks.values()))
        self.btn_browser.setEnabled(bool(self.project))

    def _refresh_preview(self):
        if not self.project:
            return
        self.preview.setHtml(render.to_qt_preview(self.project.doc, **self._kw()))

    def _open_in_browser(self):
        """inline 預覽只有 Qt rich-text 子集的樣式；要看真正的輸出就交給瀏覽器。

        刻意不用 QWebEngineView：那會讓 exe 從 80MB 變成 300MB，
        而這裡三行就達到 100% 保真度（決策紀錄見 AI_CONTEXT §7）。
        """
        if not self.project:
            return
        path = os.path.join(workspace_dir(),
                            "preview_%s.html" % self.project.doc.meta.urd_id)
        try:
            _write(path, render.to_html(self.project.doc, **self._kw()))
        except OSError as e:
            QMessageBox.warning(self, tr("無法產生預覽"), str(e))
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            QMessageBox.information(
                self, tr("請手動開啟"), tr("無法呼叫預設瀏覽器，檔案已產生於：\n%s") % path)
            return
        self.status.setText(tr("預覽已在瀏覽器開啟：%s") % path)

    def _export(self):
        if not self.project:
            return
        d = QFileDialog.getExistingDirectory(self, tr("選擇輸出資料夾"), workspace_dir())
        if not d:
            return
        doc: URDDocument = self.project.doc
        base = doc.meta.urd_id
        written = []
        try:
            if self.checks["html"].isChecked():
                p = os.path.join(d, base + ".html")
                _write(p, render.to_html(doc, **self._kw()))
                written.append(p)
            if self.checks["md"].isChecked():
                p = os.path.join(d, base + ".md")
                _write(p, render.to_markdown(
                    doc, with_handoff=self.opts["handoff"].isChecked(), **self._kw()))
                written.append(p)
            if self.checks["json"].isChecked():
                p = os.path.join(d, base + ".json")
                _write(p, doc.to_json())
                written.append(p)
            if self.checks["docx"].isChecked():
                written.append(docx_writer.write(
                    doc, os.path.join(d, base + ".docx"), **self._kw()))
            if self.checks["pdf"].isChecked():
                written.append(pdf_writer.write(
                    doc, os.path.join(d, base + ".pdf"), **self._kw()))
        except Exception as e:                                  # noqa: BLE001
            # 已成功的檔案要保留並告知，不要讓使用者以為整批都失敗
            QMessageBox.warning(
                self, tr("部分輸出失敗"),
                tr("%s: %s\n\n已完成 %d 個檔案。") % (type(e).__name__, e, len(written)))
            self.status.setText(tr("已輸出 %d 個檔案（有錯誤）") % len(written))
            return
        self.status.setText(tr("已輸出 %d 個檔案至 %s") % (len(written), d))

    def export_strategy(self):
        if not self.project:
            return
        p, _ = QFileDialog.getSaveFileName(
            self, tr("匯出追問清單"),
            os.path.join(workspace_dir(), "%s_followup.md" % self.project.doc.meta.urd_id),
            "Markdown (*.md)")
        if p:
            _write(p, render.to_strategy_markdown(self.project.doc))
            self.status.setText(tr("追問清單已輸出：%s") % p)


def _write(path: str, text: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
