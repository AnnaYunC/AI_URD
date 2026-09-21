"""Export — 格式選擇、輸出選項與即時預覽。"""

from __future__ import annotations

import os
from typing import Optional

from core.i18n import tr
from PyQt5.QtCore import Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                             QScrollArea,
                             QMessageBox, QPushButton, QTextBrowser, QVBoxLayout,
                             QWidget)

from core.completeness import confirmation_needed_stats
from core.project import Project, readable_stem, workspace_dir
from core import translate as tr_mod
from core.schema import URDDocument
from export import docx_writer, pdf_writer, render
from . import theme as T
from .widgets.common import ElidedLabel, card, hline, label, spacer

def formats():
    """匯出格式清單。**一定要是函式，不可以是模組層級的常數。**

    `tr()` 寫在模組層級的話會在 **import 當下**就求值，而 `main.py` 的
    import 發生在 `i18n.set_language()` **之前** —— 這一整份清單於是永遠
    凍結在繁體中文，不管使用者選了什麼介面語言。2026-09-17 使用者拿英文
    逐字稿測試時回報「Export 頁的『追問表』與所有說明都是中文」，根因就是
    這個；§8 早就記過同一個坑（「切換語言後 Export 頁停在舊語言」），
    只是當時修的是別的字串，這兩張表漏掉了。

    `tools/selfcheck.py` 的「介面字串不得在模組層級翻譯」契約用 AST 守著
    整個 `ui/`，所以這一類不會再悄悄長回來。
    """
    return [
        ("html", "HTML", tr("自包含單檔，可直接寄信或用瀏覽器開啟"), True),
        ("docx", "DOCX", tr("Word 文件，可再編輯"), True),
        ("pdf", "PDF", tr("列印與歸檔用"), True),
        ("json", "JSON", tr("機器可讀，供下游程式使用"), True),
        ("md", "Markdown", tr("純文字格式，供下游 AI 產出 PRD 使用"), True),
        # **追問表是缺口清單唯一的出口。** 曾經有兩份：訪談大綱（讀的）與
        # 追問表（填的），而它們的題目與編號本來就完全相同 —— 追問表只是多了
        # 答案欄。兩個選項並存只是逼使用者在兩份一樣的東西之間挑一個，
        # 而挑錯的那份收不回來（2026-09-14 使用者要求只留一份）。
        #
        # 只出 Word：要填這份表的是用人主管與受訪者，不是我們。`| Q-01 | … |`
        # 多數人不知道是什麼，在裡面打字還要小心不要弄壞直線。
        ("qa", tr("追問表（可回填）"),
         tr("Word 表格，答案欄留白；問完丟回 Upload 頁就能跑下一輪"), True),
        # **只有這次真的產出 Intake Form 時才看得到**（`set_project()` 會
        # 依 `project.intake` 顯示／隱藏）。多數使用者不需要這份單子，
        # 一個勾了也不會有東西的選項只會讓人以為功能壞了。
        #
        # 它**跟著上面勾選的格式走**，不自己固定出四種：使用者勾 PDF 就是
        # 要 PDF，硬塞三個他沒要的檔案進同一個資料夾只是製造垃圾。
        ("intake", tr("Intake Form（送 IT）"),
         tr("依上面勾選的格式一併輸出；都沒勾時出 Word"), True),
    ]


def options():
    """匯出選項。理由同 `formats()` —— 不可以是模組層級的常數。

    **三個都預設不勾。** 這些是「額外附加在 URD 後面的東西」，而使用者拿去給
    主管看的是 URD 本身。預設全開的話，第一次匯出就會拿到一份夾滿引文與內部
    註記的檔案，然後每次都要記得手動取消三個勾。

    **名稱與說明分成兩欄，不要塞進 QCheckBox 的文字裡** —— `QCheckBox` 不會
    自動換行也不會截斷，放不下就是直接被切掉（英文實測需要 725px，
    左欄只有 272px）。
    """
    return [
        ("evidence", tr("包含逐字稿佐證引文"),
         tr("每個欄位底下附上對得回原文的引文"), False),
        ("appendix", tr("包含 Appendix"),
         tr("待確認事項 / 假設 / 名詞定義"), False),
        ("handoff", tr("包含 PRD 交接註記"),
         tr("寫在 Markdown 檔尾，需用文字編輯器開啟才看得到"), False),
    ]


class ExportPage(QWidget):
    # 翻譯要開瀏覽器呼叫 AI，必須跑在自己的 QThread 上（鐵則 2），
    # 而執行緒是 MainWindow 在管的 —— 這裡只發出請求。
    translate_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Optional[Project] = None
        self.lang = ""                  # "" = canonical，其餘是語言代碼
        self.checks = {}
        self._fmt_rows = {}          # key -> 整列 widget（見 _build 裡的理由）
        self.opts = {}
        self._pending = []          # 還沒複核的項目名稱，見 refresh_confirmation()
        self._offlang = []          # 不是目標語言的段落，見 refresh_offlang()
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
        for key, name, desc, enabled in formats():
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
            # 整列存起來：有些格式（Intake Form）只在這次真的產出時才該
            # 出現，藏 checkbox 而留著說明文字會變成一段沒有勾選框的孤兒。
            self._fmt_rows[key] = row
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
        # **輸出語言沒被遵守，要在匯出之前就看得到。**
        # 2026-09-17 的實測：一份 output_lang=en 的 URD，Appendix 三欄整段是
        # 中文，而畫面、統計、頁尾全部正常 —— 使用者會直接把它寄給 ESMC。
        # 判定在 `core.translate.off_language()`（本地決定性），這裡只呈現。
        self.lb_offlang = label("", "Faint")
        self.lb_offlang.setWordWrap(True)
        self.lb_offlang.setVisible(False)
        fl.addWidget(self.lb_offlang)
        self.btn_offlang = QPushButton(tr("查看不是目標語言的段落"))
        self.btn_offlang.setObjectName("Pill")
        self.btn_offlang.clicked.connect(self._show_offlang)
        self.btn_offlang.setVisible(False)
        fl.addWidget(self.btn_offlang, 0, Qt.AlignLeft)
        ll.addWidget(fc)

        oc, ol = card()
        ol.addWidget(label("OPTIONS", "Overline"))
        for key, name, desc, default in options():
            chk = QCheckBox(name)
            chk.setChecked(default)
            chk.setToolTip(desc)
            chk.stateChanged.connect(self._refresh_preview)
            self.opts[key] = chk
            ol.addWidget(chk)
            # 說明縮排對齊勾選框後面的文字，讀起來才是同一則
            d = QLabel(desc)
            d.setWordWrap(True)
            d.setStyleSheet("color:%s; font-size:%dpx; margin-left:%dpx;"
                            % (T.TEXT_3, T.FS_XS, T.sp(22)))
            ol.addWidget(d)
        ll.addWidget(oc)

        # --- 語言 ---------------------------------------------------------
        # **翻譯是這份 URD 的視圖，不是另一份文件**（docs/設計_翻譯視圖.md）。
        # 所以它放在匯出這裡，而不是做成「再跑一次分析」。
        lc, lcl = card()
        lcl.addWidget(label("LANGUAGE", "Overline"))
        # **翻譯的範圍要寫在畫面上**（2026-09-17 使用者直接問過「翻譯是針對
        # URD Template 還是內容，還是逐字稿？」），但**一行就夠**
        # （2026-09-18 使用者回報太長）。
        #
        # 保留的是兩個必要事實：翻什麼、什麼不翻。拿掉的是理由那一句
        # （「翻過的引文對不回逐字稿，就不能當佐證」）—— 它解釋的是我們的
        # 設計決定，而使用者在這個當下要的是「這顆按鈕會做什麼」。
        # 理由移到翻譯鈕的 tooltip，想知道的人查得到。
        self.lb_scope = label(
            tr("翻譯 URD 內容與版面標籤；逐字稿與佐證引文保留原文。"), "Faint")
        self.lb_scope.setWordWrap(True)
        lcl.addWidget(self.lb_scope)
        self.lang_combo = QComboBox()
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        lcl.addWidget(self.lang_combo)
        self.lb_lang = label("", "Faint")
        self.lb_lang.setWordWrap(True)
        lcl.addWidget(self.lb_lang)
        self.btn_translate = QPushButton(tr("翻譯"))
        self.btn_translate.setObjectName("Pill")
        self.btn_translate.clicked.connect(
            lambda: self.translate_requested.emit(self._target_lang()))
        lcl.addWidget(self.btn_translate, 0, Qt.AlignLeft)
        ll.addWidget(lc)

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
        # **用 ElidedLabel，而且把會變動的那一半放在前面。**
        # 這一列還有兩顆按鈕，而英文比中文長 —— 1280 寬時整串要 634px、
        # 只有 528px，普通 QLabel 的最小寬度就是完整文字寬度，會把按鈕
        # 擠出畫面（§8 那條 TopBar 的老坑）。截斷的是尾端那句靜態說明，
        # 「正在預覽哪一版」永遠留得住，全文在 tooltip。
        self.pv_tag = ElidedLabel("")
        self.pv_tag.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        self.pv_tag.setText(tr("樣式為簡化版，實際輸出以瀏覽器為準"))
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
        # 這次沒有產出 Intake Form 就把那個選項整個藏起來（連同它的說明）。
        # 勾了也不會有東西的選項，使用者只會判定成「功能壞了」。
        has_intake = getattr(project, "intake", None) is not None if project else False
        row = self._fmt_rows.get("intake")
        if row is not None:
            row.setVisible(has_intake)
            if not has_intake:
                self.checks["intake"].setChecked(False)
        self.refresh_languages()
        self._refresh_preview()
        self._refresh_btn()
        # 只有參考資料的時候，主產物是追問表而不是 URD。這裡不強制改勾選
        # （使用者仍然可能想要那份草稿），但**必須講出來** —— 讓人拿著一份
        # 標滿「未經訪談確認」的檔案去見主管，比不給還糟。
        doc = project.doc if project else None
        if doc is not None and not doc.has_interview():
            # 主產物要預先勾好。只講一句話而不勾，等於要使用者自己在
            # 六個格式裡找出哪一個才是他真正該拿的 —— 那是我們的判斷，
            # 不該推給他。其他格式維持原本的預設，他仍然拿得到草稿。
            self.checks["qa"].setChecked(True)
            self.status.setText(
                tr("本次沒有訪談逐字稿：URD 只是草稿，"
                   "真正可以帶去用的是已勾選的「追問表」。"))
        else:
            self.status.setText("")
        self.refresh_confirmation()
        self.refresh_offlang()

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

    def refresh_offlang(self):
        """「有幾段內容不是目標語言」。每次進這頁或文件有異動都重算。

        **看的是 canonical，不是目前選的語言視圖。** 問題出在產生的那一刻，
        而翻譯視圖會把它蓋掉 —— 拿視圖去檢查等於永遠檢查不到。
        """
        self._offlang = []
        if not self.project:
            self.lb_offlang.setVisible(False)
            self.btn_offlang.setVisible(False)
            return
        try:
            self._offlang = tr_mod.off_language(self.project.doc)
        except Exception:                                  # noqa: BLE001
            self._offlang = []                             # 檢查壞掉不該擋住匯出
        n = len(self._offlang)
        self.lb_offlang.setVisible(bool(n))
        self.btn_offlang.setVisible(bool(n))
        if not n:
            return
        self.lb_offlang.setText(
            tr("⚠ 有 %d 段內容不是「%s」——\nAI 沒有遵守輸出語言。"
               "這幾段會原樣印進匯出的檔案裡。")
            % (n, self._lang_name(self.project.doc.meta.output_lang)))
        self.lb_offlang.setStyleSheet(
            "color:%s; font-size:%dpx;" % (T.AMBER, T.FS_XS))

    def _show_offlang(self):
        if not self._offlang:
            return
        lines = [tr("這 %d 段的內容不是「%s」：")
                 % (len(self._offlang),
                    self._lang_name(self.project.doc.meta.output_lang)), ""]
        for path, text in self._offlang[:20]:
            lines.append("· %s" % path)
            lines.append("    %s" % str(text).replace("\n", " ")[:90])
        if len(self._offlang) > 20:
            lines.append(tr("…另外還有 %d 段") % (len(self._offlang) - 20))
        lines += ["",
                  tr("佐證引文不列在這裡：引文必須保留受訪者的原話，"
                     "中文引文出現在英文 URD 裡是正確的。")]
        # **不同來源的段落，修法不一樣，不可以給一句籠統的建議。**
        # URD 欄位在工作台改得動；`analysis.*`（Quality Score 的總結、
        # SUGGESTIONS、追問題目）是唯讀的，只能重跑。而翻譯功能也救不了
        # 這一份 —— 它翻的是「這份文件還沒有的那個語言」，canonical 已經是
        # 英文的話，按下去只會得到一份中文版。
        doc_paths = [p for p, _t in self._offlang if not p.startswith("analysis.")]
        ana_paths = [p for p, _t in self._offlang if p.startswith("analysis.")]
        if doc_paths:
            lines.append(tr("URD 欄位（%d 段）可以在工作台直接改掉。") % len(doc_paths))
        if ana_paths:
            lines.append(tr("AI Analysis 的內容（%d 段）是唯讀的，改不了 —— "
                            "那是 AI 沒有照輸出語言寫。重跑一次分析通常就會正常。")
                         % len(ana_paths))
        QMessageBox.information(self, tr("不是目標語言的段落"), "\n".join(lines))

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

    # -- 語言 --------------------------------------------------------------
    def _doc(self) -> Optional[URDDocument]:
        """要拿去匯出／預覽的那一份。**所有出口都走這裡。**

        各自去取 `project.doc` 的話，遲早會有一個出口漏掉語言選擇，
        而那個出口會安靜地吐出另一個語言的檔案（§4.2a 對 `cited()` 的教訓）。
        """
        if not self.project:
            return None
        if not self.lang:
            return self.project.doc
        return tr_mod.apply_view(self.project.doc, self.lang)

    def _target_lang(self) -> str:
        """要翻成哪個語言：**這份文件還沒有的那一個。**

        中文訪談要英文版給 ESMC，ESMC 的英文訪談要中文版給台灣 —— 兩邊
        是同一件事，所以方向由 canonical 的語言決定，不寫死。

        工具目前收斂成中英兩版（2026-09-15），所以這裡就是二選一。
        """
        cur = str(getattr(self.project.doc.meta, "output_lang", "") or "")
        return "zh-TW" if cur.lower().startswith("en") else "en"

    @staticmethod
    def _lang_name(code: str) -> str:
        """語言的顯示名稱。**不要把語言代碼印給使用者看。**

        舊版下拉印的是 `zh-TW（翻譯）`、`en（翻譯）`。那是我們內部的鍵，
        對一位 HR 而言它既不是「中文」也不是「英文」，只是一串代號 ——
        於是「要切回原文」這件事，得先看懂一個代號才做得到。
        """
        return tr("繁體中文") if str(code or "").lower().startswith("zh") else tr("英文")

    def refresh_languages(self):
        """語言下拉與狀態文字。canonical 永遠在第一個。"""
        if not self.project:
            return
        doc = self.project.doc
        keep = self.lang
        self.lang_combo.blockSignals(True)
        self.lang_combo.clear()
        self.lang_combo.addItem(
            tr("原文（%s）") % self._lang_name(doc.meta.output_lang), "")
        for code in sorted(doc.translations):
            self.lang_combo.addItem(tr("%s翻譯") % self._lang_name(code), code)
        idx = max(0, self.lang_combo.findData(keep))
        self.lang_combo.setCurrentIndex(idx)
        self.lang = self.lang_combo.currentData() or ""
        self.lang_combo.blockSignals(False)

        # **方向由 canonical 決定。** 中文訪談要英文版、ESMC 的英文訪談要
        # 中文版，兩邊都是同一件事 —— 翻成「這份文件還沒有的那個語言」。
        # **翻完而且沒過期的時候，這顆按鈕就收起來。**
        #
        # 2026-09-17 使用者說「翻譯一次就好了，不需要 Re-translate」。他是對的
        # —— 在「已完整翻好」的狀態下，那顆按鈕唯一的效果是再花一兩分鐘的 AI
        # 呼叫產出一份一樣的東西。一個按了只會浪費時間的按鈕，比沒有更糟。
        #
        # 但**不能整顆拿掉**：翻完之後在工作台改了 URD，對應的段落就過期了，
        # 而視圖對過期段落是保留原文的（`apply_view`）。那時候真的需要補翻，
        # 而且那正是使用者自己不會察覺的狀況。所以規則是「有事才出現」：
        #
        #   還沒翻       -> 「翻譯成英文」
        #   翻好且最新   -> **收起來**，改用一行 ✓ 說它已經就緒
        #   有過期／漏翻 -> 「更新英文翻譯（N 段待補）」
        tgt = self._target_lang()
        name = self._lang_name(tgt)
        self._tr_ready = False
        if tgt not in doc.translations:
            self.btn_translate.setText(tr("翻譯成%s") % name)
            self.btn_translate.setVisible(True)
        else:
            st = tr_mod.status(doc, tgt)
            n_redo = len(st["missing"]) + len(st["stale"])
            if n_redo:
                self.btn_translate.setText(
                    tr("更新%s翻譯（%d 段待補）") % (name, n_redo))
                self.btn_translate.setVisible(True)
            else:
                self._tr_ready = True
                self.btn_translate.setVisible(False)
        self.btn_translate.setToolTip(self._translate_tip(tgt, name))
        self.lb_lang.setText(self._lang_note())
        self._refresh_preview_tag()

    def _translate_tip(self, tgt: str, name: str) -> str:
        # **理由寫在這裡，不寫在畫面上。** 卡片上那一行只說「引文保留原文」，
        # 為什麼保留是設計決定的說明 —— 想知道的人 hover 得到，
        # 不想知道的人不必每次都讀一遍（2026-09-18 精簡）。
        why = tr("引文保留原文是刻意的：翻過的引文對不回逐字稿，就不能當佐證。")
        if tgt not in (self.project.doc.translations if self.project else {}):
            return tr("呼叫 AI 把這份 URD 翻成%s，產生一個可以切換的視圖。\n"
                      "原文不會被覆蓋。") % name + "\n" + why
        return tr("%s版已經產好了，在上面的下拉可以切換檢視。\n"
                  "只有在翻譯之後又改了 URD、或有段落沒翻到時，才需要再按一次。")\
            % name + "\n" + why

    def _lang_note(self) -> str:
        if not self.project:
            return ""
        doc = self.project.doc
        # **每一種狀態一行**（2026-09-18 使用者回報這一區太長）。
        # 留下來的都是「看不到就會誤解」的資訊：現在匯出的是哪一版、
        # 切得回去、以及譯文不完整的警訊。拿掉的是「引文保留原話」那一句 ——
        # 上面的 `lb_scope` 已經講過，同一件事在同一張卡片裡講兩次。
        if not self.lang:
            if doc.translations:
                # **「切得回去」要講。** 使用者回報過「翻譯後就不能切換看
                # 原文」—— 下拉一直都在，但翻完會自動跳到譯文，而畫面上
                # 沒有任何一句話說它可以切回來。
                note = tr("目前：原文（%s）。下拉可切換譯文。") \
                    % self._lang_name(doc.meta.output_lang)
                # 翻譯鈕在「已完整翻好」時是收起來的，所以那個狀態要有人講 ——
                # 不講的話畫面上只剩一個下拉，使用者不知道翻譯好了沒有。
                if getattr(self, "_tr_ready", False):
                    note = tr("✓ %s版已就緒。") % self._lang_name(
                        self._target_lang()) + note
                return note
            return tr("目前：原文（%s）。") % self._lang_name(doc.meta.output_lang)
        st = tr_mod.status(doc, self.lang)
        head = tr("目前：%s翻譯。選「原文」可切回。") % self._lang_name(self.lang)
        if st["missing"] or st["stale"]:
            # 這一則是**警訊**，不是說明，所以它值得第二行。
            return head + "\n" + tr(
                "還不完整：%d 段沒翻到、%d 段翻譯後被改過，這些會保留原文。") \
                % (len(st["missing"]), len(st["stale"]))
        return head

    def _refresh_preview_tag(self):
        """預覽標題列要講出「現在看的是哪一版」。

        語言下拉在左欄、預覽在右欄，而使用者的眼睛在預覽上。狀態只寫在
        左欄的話，翻完自動跳過去之後，右欄就只是「內容忽然變英文了」，
        沒有任何東西指回那顆可以切回來的下拉。
        """
        base = tr("樣式為簡化版，實際輸出以瀏覽器為準")
        if not self.project:
            self.pv_tag.setText(base)
            return
        if self.lang:
            who = tr("%s翻譯") % self._lang_name(self.lang)
        else:
            who = tr("原文（%s）") % self._lang_name(
                self.project.doc.meta.output_lang)
        self.pv_tag.setText("%s　·　%s" % (tr("正在預覽：%s") % who, base))

    def _on_lang_changed(self):
        self.lang = self.lang_combo.currentData() or ""
        self.lb_lang.setText(self._lang_note())
        self._refresh_preview_tag()
        self._refresh_preview()

    def _kw(self) -> dict:
        return {"with_evidence": self.opts["evidence"].isChecked(),
                "with_appendix": self.opts["appendix"].isChecked()}

    def _refresh_btn(self):
        self.btn.setEnabled(bool(self.project) and any(c.isChecked() for c in self.checks.values()))
        self.btn_browser.setEnabled(bool(self.project))

    def _refresh_preview(self):
        if not self.project:
            return
        self.preview.setHtml(render.to_qt_preview(self._doc(), **self._kw()))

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
            _write(path, render.to_html(self._doc(), **self._kw()))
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
        from core.project import outputs_root, runs_dir
        target = (self.project.run_dir if self.project else "") or ""
        if not target or not os.path.isdir(target):
            target = runs_dir() if os.path.isdir(runs_dir()) else outputs_root()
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
        # **翻譯不完整時要擋一次。** 過期的段落在視圖裡是保留原文的，所以
        # 匯出的英文版會夾著幾段中文，而檔案本身看起來一切正常 —— 收到的人
        # 沒有辦法知道那幾段是舊的還是沒翻到。這是可以本地判斷的事，
        # 不該讓它靜默發生。
        if self.lang:
            st_tr = tr_mod.status(self.project.doc, self.lang)
            bad = len(st_tr["missing"]) + len(st_tr["stale"])
            if bad:
                r = QMessageBox.question(
                    self, tr("翻譯不完整"),
                    tr("這個語言有 %d 段沒有翻到、%d 段在翻譯後被改過，"
                       "它們會以原文輸出。確定要匯出嗎？")
                    % (len(st_tr["missing"]), len(st_tr["stale"])),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if r != QMessageBox.Yes:
                    return
        d = QFileDialog.getExistingDirectory(self, tr("選擇輸出資料夾"), workspace_dir())
        if not d:
            return
        doc: URDDocument = self._doc()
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
                    doc, with_handoff=self.opts["handoff"].isChecked(),
                    solution=getattr(self.project, "solution", None), **self._kw()))
                written.append(p)
            if self.checks["qa"].isChecked():
                written.append(docx_writer.write_qa_sheet(
                    doc, os.path.join(d, base + "_追問表.docx")))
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
            if self.checks["intake"].isChecked():
                written += self._export_intake(d, base)
        except Exception as e:                                  # noqa: BLE001
            # 已成功的檔案要保留並告知，不要讓使用者以為整批都失敗
            QMessageBox.warning(
                self, tr("部分輸出失敗"),
                tr("%s: %s\n\n已完成 %d 個檔案。") % (type(e).__name__, e, len(written)))
            self.status.setText(tr("已輸出 %d 個檔案（有錯誤）") % len(written))
            return
        self.status.setText(tr("已輸出 %d 個檔案至 %s") % (len(written), d))

    def _export_intake(self, d: str, base: str) -> list:
        """Intake Form 的檔案。**跟著使用者已經勾選的文件格式走。**

        一個文件格式都沒勾（例如只勾了 JSON）時出 Word：這份單子的用途是
        送進 IT 的收件流程，那裡要的是可列印、可轉寄的東西，
        而 `.json` 不是 —— 空手而回比給一個預設格式更糟。
        """
        from export import intake_render
        form = getattr(self.project, "intake", None)
        if form is None:
            return []
        stem = os.path.join(d, base + "_IntakeForm")
        out = []
        want = {k: self.checks[k].isChecked() for k in ("html", "md", "docx", "pdf")}
        if not any(want.values()):
            want["docx"] = True
        if want["html"]:
            p = stem + ".html"
            _write(p, intake_render.to_html(form))
            out.append(p)
        if want["md"]:
            p = stem + ".md"
            _write(p, intake_render.to_markdown(form))
            out.append(p)
        if want["docx"]:
            out.append(docx_writer.write_intake(form, stem + ".docx"))
        if want["pdf"]:
            out.append(pdf_writer.write_intake(form, stem + ".pdf"))
        return out

    def export_strategy(self):
        """Analysis 分頁的「匯出追問表」。與 FORMATS 裡那一項是**同一個檔案**，
        刻意共用 `write_qa_sheet()` —— 兩個入口產出不同內容的話，使用者會
        不知道該信哪一份（§11.6a）。"""
        if not self.project:
            return
        p, _ = QFileDialog.getSaveFileName(
            self, tr("匯出追問表"),
            os.path.join(workspace_dir(),
                        "%s_追問表.docx" % readable_stem(self.project.doc.meta)),
            "Word (*.docx)")
        if p:
            docx_writer.write_qa_sheet(self._doc(), p)
            self.status.setText(tr("追問表已輸出：%s") % p)


def _write(path: str, text: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
