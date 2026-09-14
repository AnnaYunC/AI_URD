"""Export — 格式選擇、輸出選項與即時預覽。"""

from __future__ import annotations

import os
from typing import Optional

from core.i18n import tr
from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                             QScrollArea,
                             QMessageBox, QPushButton, QTextBrowser, QVBoxLayout,
                             QWidget)

from core.completeness import confirmation_needed_stats
from core.project import Project, readable_stem, workspace_dir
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
    # 訪談大綱是**獨立的產出**，不是 URD 的附錄。沒有訪談逐字稿時它才是主產物：
    # 那種情況下工具產不出 URD，能交付的就是「已從文件摸清什麼 ＋ 還要問什麼」。
    ("outline", tr("訪談大綱"), tr("必須向使用者確認的缺口清單，可直接帶去訪談"), True),
    # 追問表是訪談大綱的**可回填版本**，不是第二份大綱：同一批題目、同樣的
    # 編號，差別在它排成表格、留了答案欄。它是第二輪訪談的入口 ——
    # 問完把同一個檔案丟回 Upload 頁，答案就成為這一輪的一份正典來源。
    # **預設給 Word 版。** 要填這份表的是用人主管與受訪者，不是我們：
    # `| Q-01 | … |` 多數人不知道是什麼，在裡面打字還要小心不要弄壞直線
    # （2026-09-14 使用者回報「md 格式不便於操作」）。Markdown 版留著，
    # 貼進 Teams 或 GitHub 時它仍然是最好的格式。
    ("qa", tr("追問表（可回填．Word）"),
     tr("帶編號的問答表，答案欄留白；填完丟回 Upload 頁就能跑第二輪"), True),
    ("qa_md", tr("追問表（Markdown）"),
     tr("同一批題目的純文字版，適合貼進 Teams 或 email 內文"), True),
]

# **三個都預設不勾。** 這些是「額外附加在 URD 後面的東西」，而使用者拿去給
# 主管看的是 URD 本身。預設全開的話，第一次匯出就會拿到一份夾滿引文與內部
# 註記的檔案，然後每次都要記得手動取消三個勾 —— 預設值應該是最常用的那個。
# 需要佐證時勾起來即可，資料一直都在。
OPTIONS = [
    ("evidence", tr("包含逐字稿佐證引文"), False),
    ("appendix", tr("包含 Appendix（待確認 / 假設 / 名詞）"), False),
    ("handoff", tr("包含 PRD 交接註記（寫在 Markdown 檔尾，需用文字編輯器開啟才看得到）"), False),
]


class ExportPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Optional[Project] = None
        self.checks = {}
        self.opts = {}
        self._pending = []          # 還沒複核的項目名稱，見 refresh_confirmation()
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
            chk.setChecked(enabled and key == "docx")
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
        # 只針對「真正需要複核」的內容給守門，不是逼使用者對整份文件逐格
        # 點頭——已經逐字對到訪談原文的欄位不必再確認一次（見
        # core.completeness.confirmation_needed_stats）。
        self.lb_confirm = label("", "Faint")
        self.lb_confirm.setWordWrap(True)
        fl.addWidget(self.lb_confirm)
        # **「是哪幾項」要按得到，不能只放在 tooltip 裡。**
        #
        # 2026-09-04 使用者第二次回報「這段數字還是沒有動態調整」。實測
        # 機制是好的（按下 at-risk 項目的確認鍵，數字當場就動），真正的
        # 問題是他確認的東西**不在那份名單裡**，而畫面上看不出名單是誰。
        # 第一次我把解釋寫進 tooltip —— 而同一天已經因為 AI Analysis 的 ⓘ
        # 學過兩次「hover 才看得到 ＝ 等於沒有」，我又犯了同一個錯。
        # 這次照這個專案已經驗證過的做法：一顆按得到的「查看」
        # （§4.2a 的「AI 另外引用了 N 句話…查看」就是同一個模式）。
        self.btn_pending = QPushButton(tr("查看待複核清單"))
        self.btn_pending.setObjectName("Pill")
        self.btn_pending.clicked.connect(self._show_pending)
        self.btn_pending.setVisible(False)
        fl.addWidget(self.btn_pending, 0, Qt.AlignLeft)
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

        # **左欄要包捲動區**，理由與 Upload 頁一模一樣：字級調到「特大」時，
        # FORMAT + OPTIONS 兩張卡片需要的高度會超過視窗，Qt 就把每一列
        # 壓到 minimum 以下且不報錯。實測加上第六種格式（訪談大綱）之後，
        # 縮放 1.3 就會踩到 —— 六個格式名稱全部從 26px 被壓成 20px。
        # tools/uitest_scale.py 就是在守這件事。
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setFixedWidth(T.sp(320))
        left.setFixedWidth(T.sp(320) - T.sp(14))     # 留捲軸寬度，免得橫向溢出
        left_scroll.setWidget(left)
        lay.addWidget(left_scroll)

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
        # **檔案在哪裡，要有一顆按鈕可以按。** 專案檔與執行紀錄寫在
        # `%LOCALAPPDATA%\URD Studio\`（鐵則 8：可寫資料不放程式旁邊），
        # 但使用者只會去程式目錄找 —— 2026-09-02 回報「沒有 runs 資料夾」，
        # 其實它一直都在，只是在一個沒人會去翻的地方。
        self.btn_files = QPushButton(tr("開啟資料夾"))
        self.btn_files.setObjectName("Pill")
        self.btn_files.setToolTip(
            tr("開啟存放專案檔與執行紀錄（runs）的資料夾。\n"
               "那些檔案不在程式目錄，而在你的個人資料夾底下。"))
        self.btn_files.clicked.connect(self._open_data_folder)
        hl.addWidget(self.btn_files)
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
        # 只有參考資料的時候，主產物是訪談大綱而不是 URD。這裡不強制改勾選
        # （使用者仍然可能想要那份草稿），但**必須講出來** —— 讓人拿著一份
        # 標滿「未經訪談確認」的檔案去見主管，比不給還糟。
        doc = project.doc if project else None
        if doc is not None and not doc.has_interview():
            # 主產物要預先勾好。只講一句話而不勾，等於要使用者自己在
            # 六個格式裡找出哪一個才是他真正該拿的 —— 那是我們的判斷，
            # 不該推給他。其他格式維持原本的預設，他仍然拿得到草稿。
            self.checks["outline"].setChecked(True)
            self.status.setText(
                tr("本次沒有訪談逐字稿：URD 只是草稿，"
                   "真正可以帶去用的是已勾選的「訪談大綱」。"))
        else:
            self.status.setText("")
        self.refresh_confirmation()

    def refresh_confirmation(self):
        """更新「需要複核的內容確認了多少」——每次進這頁或文件有異動都要重算，
        它是本地決定性計算，不快取，成本可忽略。"""
        if not self.project:
            self.lb_confirm.setText("")
            return
        st = confirmation_needed_stats(self.project.doc)
        self._pending = list(st.pending)
        if st.at_risk == 0:
            self.lb_confirm.setText(tr("沒有 AI 推導或僅文件佐證的內容需要複核。"))
            self.lb_confirm.setToolTip("")
            self.btn_pending.setVisible(False)
            self.lb_confirm.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
            return
        # 第二句是**看得到的**，不是 tooltip：使用者以為壞掉的原因就是
        # 「我明明按了確認，數字卻不動」——那句「只算這些」必須在他按之前
        # 就讀得到，事後 hover 才解釋等於沒解釋。
        self.lb_confirm.setText(
            tr("%d/%d 項 AI 推導或僅文件佐證的內容已確認\n"
               "（只算這 %d 項，確認其他欄位不會讓數字變動）")
            % (st.reviewed, st.at_risk, st.at_risk))
        self.btn_pending.setVisible(bool(st.pending))
        self.btn_pending.setText(tr("查看待複核的 %d 項") % len(st.pending))
        # **把「是哪幾項」講出來。** 只給 0/10 的話，使用者只能亂點一通，
        # 而且會發現點了半天數字不動——因為他確認的東西根本不在這份名單裡
        # （2026-09-04 回報）。順帶解釋為什麼這個數字跟右上角的 Inferred
        # 對不起來：那個是逐 Section 累加的，同一批需求在 Requirement List
        # 與 Detail 各算一次；這裡同一條需求只算一次，而且還多算了
        # 「只有文件佐證」的項目。
        tip = [tr("這個數字只算兩種內容：AI 推導（Inferred）的，"
                  "以及只有參考文件佐證、沒有訪談背書的。"),
               tr("確認其他欄位不會讓它變動。"),
               "",
               tr("右上角的 Inferred 是另一種算法（逐 Section 累加，"
                  "同一條需求在 List 與 Detail 各算一次），兩個數字本來就不會相等。")]
        if st.pending:
            tip += ["", tr("還沒確認的 %d 項：") % len(st.pending)]
            tip += ["· " + n for n in st.pending[:12]]
            if len(st.pending) > 12:
                tip.append(tr("…另外還有 %d 項") % (len(st.pending) - 12))
        self.lb_confirm.setToolTip("\n".join(tip))
        self.lb_confirm.setStyleSheet(
            "color:%s; font-size:%dpx;" % (T.TEXT_3 if st.reviewed else T.AMBER, T.FS_XS))

    def _show_pending(self):
        """列出還沒複核的項目，並說清楚這個數字的母體。

        用對話框而不是把清單直接攤在頁面上：項目可能有二十幾條，攤開會
        把 Export 頁的左欄變成一面牆，而使用者多數時候只需要那個數字。
        """
        if not self._pending:
            return
        lines = [tr("這 %d 項還沒有人確認過：") % len(self._pending), ""]
        lines += ["· " + n for n in self._pending]
        lines += ["",
                  tr("這個數字只算兩種內容：AI 推導（Inferred）的，"
                     "以及只有參考文件佐證、沒有訪談背書的。"
                     "確認其他欄位不會讓它變動。"),
                  "",
                  tr("右上角統計條的 Inferred 是另一種算法（逐 Section 累加，"
                     "同一條需求在 Requirement List 與 Detail 各算一次），"
                     "兩個數字本來就不會相等。")]
        QMessageBox.information(self, tr("待複核清單"), "\n".join(lines))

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

    def _open_data_folder(self):
        """開啟個人資料夾（專案檔 / runs / config 都在這裡）。

        優先開這一次執行的 `runs/<timestamp>/` —— 使用者想看的通常是
        「剛剛那一次跑的 prompt 與 response」，不是整個資料夾。
        沒有的話退回上層。
        """
        from core.project import runs_dir, user_dir
        target = (self.project.run_dir if self.project else "") or ""
        if not target or not os.path.isdir(target):
            target = runs_dir() if os.path.isdir(runs_dir()) else user_dir()
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(target)):
            QMessageBox.information(self, tr("請手動開啟"),
                                    tr("無法開啟檔案總管，路徑是：\n%s") % target)
            return
        self.status.setText(tr("已開啟：%s") % target)

    def _export(self):
        if not self.project:
            return
        # 只在最危險的邊界攔一次：一項都還沒被人看過。部分複核過的情況
        # 不擋——分數已經顯示在畫面上，要不要先回頭看是使用者的判斷，
        # 不是每次匯出都跳一次對話框（那樣會變成使用者直接點掉的例行公事）。
        st = confirmation_needed_stats(self.project.doc)
        if st.at_risk > 0 and st.reviewed == 0:
            r = QMessageBox.question(
                self, tr("尚未複核"),
                tr("這份文件有 %d 項 AI 推導或僅文件佐證的內容，"
                   "目前一項都還沒有人確認過。確定要匯出嗎？") % st.at_risk,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        d = QFileDialog.getExistingDirectory(self, tr("選擇輸出資料夾"), workspace_dir())
        if not d:
            return
        doc: URDDocument = self.project.doc
        # 易讀檔名，跟 `.urdproj` 同一套規則（`URD_20260902_專案名稱`）——
        # 以前這裡直接用 `doc.meta.urd_id`，匯出的檔案叫
        # `URD-101454A5.html` 這種內部識別碼，跟 2026-09-02 早就修過的
        # `.urdproj` 檔名問題一模一樣，只是當時漏了匯出這條路徑
        # （2026-09-04 使用者回報）。
        base = readable_stem(doc.meta)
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
            if self.checks["outline"].isChecked():
                p = os.path.join(d, base + "_outline.md")
                _write(p, render.to_outline_markdown(doc))
                written.append(p)
            if self.checks["qa"].isChecked():
                written.append(docx_writer.write_qa_sheet(
                    doc, os.path.join(d, base + "_追問表.docx")))
            if self.checks["qa_md"].isChecked():
                p = os.path.join(d, base + "_追問表.md")
                _write(p, render.to_qa_sheet_markdown(doc))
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
        """Analysis 分頁的「匯出訪談大綱」。與 FORMATS 裡的 outline 是**同一份**
        產物，刻意共用 `to_outline_markdown()` —— 兩個入口產出不同內容的話，
        使用者會不知道該信哪一份。"""
        if not self.project:
            return
        p, _ = QFileDialog.getSaveFileName(
            self, tr("匯出訪談大綱"),
            os.path.join(workspace_dir(),
                        "%s_outline.md" % readable_stem(self.project.doc.meta)),
            "Markdown (*.md)")
        if p:
            _write(p, render.to_outline_markdown(self.project.doc))
            self.status.setText(tr("訪談大綱已輸出：%s") % p)


def _write(path: str, text: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
