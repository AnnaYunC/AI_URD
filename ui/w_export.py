"""Export — 選要交出去的文件（各自選格式）與即時預覽。"""

from __future__ import annotations

import os
from typing import Optional

from core import i18n
from core.i18n import tr
from PyQt5.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QScrollArea,
                             QMessageBox, QPushButton, QSizePolicy, QTextBrowser, QVBoxLayout,
                             QWidget)

from core import feedback
from core.completeness import confirmation_needed_stats
from core.project import Project, readable_stem, workspace_dir
from core import translate as tr_mod
from core.schema import URDDocument
from export import docx_writer, pdf_writer, render
from . import theme as T
from .widgets.common import (ClickableFrame, ElidedLabel, StatusIcon, card,
                             chevron_qicon, hline, label, link_button, reading_column,
                             spacer, status_qicon, toast, with_info)


class StatusLine(QWidget):
    """匯出頁底下那一行狀態。**成功、失敗、一般訊息要長得不一樣**
    （2026-10-14 UI/UX 審查：以前三種都是同一行灰字，匯出成功跟「還沒有
    分析結果」看起來一模一樣）。

    `setText()` 是一般訊息（灰字、沒有符號），所有既有的呼叫端不用改；
    `set_result()` 才帶綠色勾或紅色警示，並可附一顆「開啟資料夾」。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(T.S2)
        self.icon = StatusIcon("done", size=T.sp(16))
        self.icon.setVisible(False)
        lay.addWidget(self.icon, 0, Qt.AlignTop)
        self.lb = QLabel("")
        self.lb.setWordWrap(True)
        lay.addWidget(self.lb, 1)
        self.btn_open = link_button(tr("開啟資料夾"))
        self.btn_open.setVisible(False)
        self.btn_open.clicked.connect(self._open)
        lay.addWidget(self.btn_open, 0, Qt.AlignTop)
        # 「查看詳情」：長的東西（回饋代碼整串）不印在這一行，按了才看
        # （2026-10-14 使用者要求：回饋代碼不要直接顯示整串）。
        self.btn_detail = link_button(tr("查看詳情"))
        self.btn_detail.setVisible(False)
        self.btn_detail.clicked.connect(self._show_detail)
        lay.addWidget(self.btn_detail, 0, Qt.AlignTop)
        self._detail = ("", "")
        self._folder = ""
        self.kind = ""
        self.setText("")

    def text(self) -> str:
        return self.lb.text()

    def setText(self, text: str):
        self._apply(text, "", "")

    def set_detail(self, text: str, title: str, detail: str):
        """一行短訊息＋「查看詳情」。詳情也放 tooltip（hover 有效的人多一條路）。"""
        self._apply(text, "", "")
        self._detail = (title, detail)
        self.lb.setToolTip(detail)
        self.btn_detail.setVisible(bool(detail))

    def detail(self) -> str:
        return self._detail[1]

    def _show_detail(self):
        title, detail = self._detail
        if detail:
            QMessageBox.information(self, title, detail)

    def set_result(self, text: str, kind: str, folder: str = ""):
        """kind：done（成功）或 error（失敗／部分失敗）。"""
        self._apply(text, kind, folder)

    def _apply(self, text, kind, folder):
        self.kind = kind
        self._folder = folder
        self._detail = ("", "")
        self.lb.setToolTip("")
        self.btn_detail.setVisible(False)
        color = {"done": T.GREEN, "error": T.RED}.get(kind, T.TEXT_3)
        self.lb.setStyleSheet("color:%s; font-size:%dpx;%s"
                              % (color, T.FS_SM, " font-weight:600;" if kind else ""))
        self.lb.setText(text or "")
        if kind:
            self.icon.set_kind("done" if kind == "done" else "warn",
                               T.GREEN if kind == "done" else T.RED)
        self.icon.setVisible(bool(kind))
        self.btn_open.setVisible(bool(folder))
        self.setVisible(bool(text))

    def _open(self):
        if self._folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._folder))

def formats():
    """URD 的輸出格式。**一定要是函式，不可以是模組層級的常數。**

    `tr()` 寫在模組層級的話會在 **import 當下**就求值，而 `main.py` 的
    import 發生在 `i18n.set_language()` **之前** —— 這一整份清單於是永遠
    凍結在繁體中文（2026-09-17 回報）。`tools/selfcheck.py` 的「介面字串不得
    在模組層級翻譯」契約用 AST 守著整個 `ui/`。

    **這裡只放 URD 的格式。** 2026-09-22 之前這份清單混了「URD 的五種格式」
    與「追問表」「Intake Form」兩份獨立文件，於是那兩份放在哪裡都不對
    （使用者原話：放在 FORMAT 不對、放在 OPTIONS 也不對）。現在頁面的主軸
    是**文件**，格式是每份文件自己的屬性，見 `documents()`。
    """
    # 第三欄是格式標籤的 tooltip：第一次用的人不知道 JSON、Markdown 是什麼，
    # 但它也不值得在畫面上佔五行。
    # 名稱用短的（MD 不寫 Markdown）：一份文件的格式排成**一列**分段按鈕，
    # 五個要擠進 346px。全名寫在 tooltip 的第一行。
    return [
        ("docx", "DOCX", tr("Word 文件，可再編輯")),
        ("pdf", "PDF", tr("列印與歸檔用")),
        ("html", "HTML", tr("自包含單檔，可直接寄信或用瀏覽器開啟")),
        ("md", "MD", "Markdown — " + tr("純文字格式，供下游 AI 產出 PRD 使用")),
        ("json", "JSON", tr("機器可讀，供下游程式使用")),
    ]


def intake_formats():
    """Intake Form 的輸出格式。它有自己的一組，**不再跟著 URD 勾的走** ——
    以前要 Intake 出 PDF，URD 就得跟著出一份 PDF。"""
    return [f for f in formats() if f[0] != "json"]


def documents():
    """這一頁的主軸：要交出去的三份文件。

    使用者心裡想的是「我要把什麼交出去」，不是「我要 PDF」 —— 所以先選文件，
    再選格式。三份的讀者不同（主管／IT／受訪者），所以各自勾選，
    也刻意不做「全部匯出」。
    """
    return [
        ("intake", tr("Intake Form（送 IT）"), ""),
        ("urd", "URD", ""),
        # 只出 Word：要填這份表的是用人主管與受訪者，不是我們。
        ("qa", tr("追問表（可回填）"),
         tr("Word 表格，答案欄留白；問完丟回 Upload 頁就能跑下一輪")),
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
    # 三個選項各自對應前面的哪裡（2026-10-14 使用者問「是否對應前方的分析」）：
    # 佐證引文 = URD 分頁的「佐證」面板；Appendix = URD 第 7 章；
    # PRD 交接註記 = 給下游 AI 的檔尾註記（含 AI Analysis 的可能解法）。
    return [
        ("evidence", tr("附上佐證引文"),
         tr("每個欄位底下附上它的逐字稿原話（URD 分頁「佐證」面板裡的那些）。"
            "給要查證的人看；交給主管的版本通常不勾。"), False),
        ("appendix", tr("附上 Appendix"),
         tr("URD 第 7 章：待確認事項、假設、名詞定義。"), False),
        # 只有 Markdown 才有這一段：沒勾 MD 時**整個選項不出現**（`_sync_options()`），
        # 不是變灰 —— 灰掉的勾選框讀起來像「被鎖住、不能取消」（2026-10-14 回報）。
        ("handoff", tr("附上 PRD 交接註記"),
         tr("寫在 Markdown 檔尾、畫面上看不到的一段註記，給下游 AI 產 PRD 用："
            "哪些欄位是 AI 推導的、人工補充、AI Analysis 的可能解法。只有 MD 格式才有。"),
         False),
    ]


class ExportPage(QWidget):
    # 翻譯要開瀏覽器呼叫 AI，必須跑在自己的 QThread 上（鐵則 2），
    # 而執行緒是 MainWindow 在管的 —— 這裡只發出請求。
    translate_requested = pyqtSignal(str)
    # 存放位置的設定入口在這一頁（見 `loc_label` 旁邊那一行的理由），
    # 但真正改設定的邏輯在 MainWindow —— 這裡只發出請求。
    change_location = pyqtSignal()
    # 匯出成功（帶檔案數）。工作台用它在 Export 分頁標一個綠色勾。
    exported = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Optional[Project] = None
        self.lang = ""                  # "" = canonical，其餘是語言代碼
        self.checks = {}             # 文件 key -> 勾選框（intake / urd / qa）
        self.fmt = {}                # 文件 key -> {格式 key: 可勾選的 Pill}
        self._blocks = {}            # 文件 key -> 整個區塊（Intake 沒產出時整塊藏）
        self._bodies = {}            # 文件 key -> 區塊的內容（沒勾時變灰）
        self._pv = "urd"             # 右邊正在預覽哪一份
        self.opts = {}
        self._pending = []          # 還沒複核的項目名稱，見 refresh_confirmation()
        self._offlang = []          # 不是目標語言的段落，見 refresh_offlang()
        self._build()

    def _build(self):
        # **設定欄固定寬，預覽吃剩下的**（2026-10-15 使用者：「左側設定寬度好像
        # 太大」）。業界的匯出／列印對話框（Chrome 列印、Figma Export、Google
        # Docs 下載）都是這個比例：設定是一條窄欄、文件本身才是主角。
        # 400 是能讓 URD 的五顆格式（含縮排）一列排完、英文也不截斷的寬度；
        # 舊版 2:3 在 1920 下設定欄有 740px，一半是空白。跟著縮放（`sp`）。
        left_w = T.EXPORT_PANEL_W
        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S5)
        lay.setSpacing(T.S4)

        # ---- 左：「匯出設定」控制面板 ----
        # 2026-10-14 第二輪：三段，照做事的順序 —— ① 選擇文件 ② 設定格式
        # ③ 匯出摘要。文件卡片只剩勾選、名稱與一列格式；URD 的內容選項與語言
        # 是第 ② 段的「進階選項」（預設收起，收起來時有一行摘要講出現在的狀態）；
        # 第 ③ 段釘在底部：將匯出什麼、什麼格式、複核狀態、存到哪、匯出鈕。
        # 長說明一律進 tooltip 或「查看」。
        # **設定欄：預覽 ≈ 2:3**（2026-10-14 使用者：常常不看預覽、直接輸出，
        # 設定欄要大一點）。`left_w` 退成下限 —— 窄視窗時不會被擠扁。
        left = QWidget(); left.setMinimumWidth(left_w)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(T.S2)
        ll.addLayout(self._step_head(1, tr("文件"), "Documents"))

        for key, title, desc in documents():
            block, bl = self._block(key, title, desc)
            if key in ("urd", "intake"):
                bl.addWidget(self._segments(
                    key, formats() if key == "urd" else intake_formats(), "docx"))
            ll.addWidget(block)

        ll.addWidget(spacer(T.S2))
        ll.addLayout(self._step_head(2, tr("選項"), "Options"))
        self._build_advanced(ll)
        ll.addStretch(1)

        # **左欄要包捲動區**，理由與 Upload 頁一模一樣：字級調到「特大」時，
        # 文件區塊需要的高度會超過視窗，Qt 就把每一列壓到 minimum 以下且不報錯。
        # tools/uitest_scale.py 就是在守這件事。
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setMinimumWidth(left_w + T.sp(14))  # 留捲軸寬度，免得橫向溢出
        left_scroll.setWidget(left)

        # ---- ③ 匯出摘要：釘在底部、不跟著捲動 ----
        # **匯出鈕永遠看得到**（2026-09-22 改版時截圖抓到：放在捲動區裡要捲到底
        # 才看得到）。按下去之前，上面幾行講清楚會得到什麼。
        left_col = QWidget()
        lc = QVBoxLayout(left_col)
        lc.setContentsMargins(0, 0, 0, 0)
        lc.setSpacing(T.S2)
        lc.addWidget(left_scroll, 1)
        lc.addWidget(hline())
        lc.addLayout(self._step_head(3, tr("摘要"), "Summary"))
        # **摘要是一張「鍵：值」的小表**（2026-10-15 使用者：「文字有點太多、
        # 沒有重點」）。業界結帳頁／匯出對話框的做法：左邊淡色的短鍵、右邊是值，
        # 掃一眼就讀完；解釋一律進 tooltip 或「查看」。
        self._sum = QGridLayout()
        self._sum.setContentsMargins(T.sp(20), 0, 0, 0)   # 對齊段落標題的文字
        self._sum.setHorizontalSpacing(T.S3)
        self._sum.setVerticalSpacing(T.S1 + 2)
        self._sum.setColumnStretch(1, 1)
        self.lb_sum_docs = self._sum_row(0, tr("文件"))
        self.lb_sum_fmt = self._sum_row(1, tr("格式"))

        # 複核：一個狀態點＋「0/10 已確認」＋「查看」。「只算這 N 項」的解釋在
        # tooltip 與「查看」的對話框裡。
        self.row_confirm = QWidget()
        rc = QHBoxLayout(self.row_confirm)
        rc.setContentsMargins(0, 0, 0, 0); rc.setSpacing(T.S1 + 2)
        self.ic_confirm = StatusIcon("dot", size=T.sp(14))
        rc.addWidget(self.ic_confirm, 0, Qt.AlignVCenter)
        self.lb_confirm = ElidedLabel("")
        self.lb_confirm.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
        rc.addWidget(self.lb_confirm, 1)
        self.btn_pending = link_button(tr("查看"))
        self.btn_pending.clicked.connect(self._show_pending)
        self.btn_pending.setVisible(False)
        rc.addWidget(self.btn_pending, 0, Qt.AlignVCenter)
        self.lb_confirm_key = self._sum_key(tr("複核"))
        self._sum.addWidget(self.lb_confirm_key, 2, 0)
        self._sum.addWidget(self.row_confirm, 2, 1)
        # **輸出語言沒被遵守，要在匯出之前就看得到**（2026-09-17 實測：
        # output_lang=en 的 URD，Appendix 整段是中文，畫面卻一切正常）。一行。
        self.row_offlang = QWidget()
        ro = QHBoxLayout(self.row_offlang)
        ro.setContentsMargins(0, 0, 0, 0); ro.setSpacing(T.S1 + 2)
        ro.addWidget(StatusIcon("warn", size=T.sp(14)), 0, Qt.AlignVCenter)
        self.lb_offlang = ElidedLabel("")
        self.lb_offlang.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
        ro.addWidget(self.lb_offlang, 1)
        self.btn_offlang = link_button(tr("查看"))
        self.btn_offlang.clicked.connect(self._show_offlang)
        ro.addWidget(self.btn_offlang, 0, Qt.AlignVCenter)
        self.row_offlang.setVisible(False)
        self.lb_offlang.setVisible(False)
        self.btn_offlang.setVisible(False)
        self.lb_offlang_key = self._sum_key(tr("語言"))
        self.lb_offlang_key.setVisible(False)
        self._sum.addWidget(self.lb_offlang_key, 3, 0)
        self._sum.addWidget(self.row_offlang, 3, 1)

        # **「檔案會存到哪」只在這一刻有人在意**（§UX：just-in-time），所以
        # 根位置的設定入口在匯出鈕正上方，而不是右上角的選單裡。
        # 整個程式只有這一個入口 —— 兩個地方改同一件事就是兩份真相。
        locw = QWidget()
        loc = QHBoxLayout(locw); loc.setContentsMargins(0, 0, 0, 0); loc.setSpacing(T.S2)
        self.loc_label = ElidedLabel("")
        self.loc_label.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
        loc.addWidget(self.loc_label, 1)
        self.btn_loc = link_button(tr("變更…"))
        self.btn_loc.clicked.connect(self.change_location.emit)
        loc.addWidget(self.btn_loc)
        self._sum.addWidget(self._sum_key(tr("存到")), 4, 0)
        self._sum.addWidget(locw, 4, 1)
        lc.addLayout(self._sum)
        lc.addWidget(spacer(T.S1))

        self.btn = QPushButton()
        self.btn.setObjectName("Primary")
        self.btn.clicked.connect(self._export)
        lc.addWidget(self.btn)

        self.status = StatusLine()
        lc.addWidget(self.status)
        # **回饋三顆留在頁尾、維持三顆獨立的 Link**（不收進「更多」選單）：
        # UAT 的表單說明（`docs/UAT回饋架構.md`）與已經發出去的表單副標題都寫著
        # 「Export 頁左下角按『填使用回饋』」—— 收進選單等於要所有表單重發一次。
        fb = QHBoxLayout(); fb.setContentsMargins(0, 0, 0, 0); fb.setSpacing(0)
        self.btn_fb = link_button(tr("複製回饋代碼"),
                                  tr("填使用回饋表單時，第一題貼上回饋代碼"))
        self.btn_fb.clicked.connect(self._copy_feedback_code)
        fb.addWidget(self.btn_fb)
        # 設定了表單網址（`config/feedback_forms.json`）才出現（`_sync_feedback_buttons`）。
        self.btn_usage = link_button(tr("填使用回饋"),
                                     tr("按下會複製回饋代碼並開啟表單，第一題直接貼上"))
        self.btn_usage.clicked.connect(self._open_usage_form)
        fb.addWidget(self.btn_usage)
        self.btn_issue = link_button(tr("回報問題"), tr("當掉、結果不對，或希望它可以改成怎樣"))
        self.btn_issue.clicked.connect(self._open_issue_form)
        fb.addWidget(self.btn_issue)
        fb.addStretch(1)
        lc.addLayout(fb)
        self._sync_feedback_buttons()
        left_col.setFixedWidth(left_w + T.sp(14))
        lay.addWidget(left_col, 0)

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
        self.btn_files = QPushButton(tr("開啟執行紀錄"))
        self.btn_files.setObjectName("Pill")
        self.btn_files.setToolTip(
            tr("開啟存放專案檔與執行紀錄（runs）的資料夾。\n"
               "那些檔案不在程式目錄，而在你的個人資料夾底下。"))
        self.btn_files.clicked.connect(self._open_data_folder)
        hl.addWidget(self.btn_files)
        rl.addWidget(head)
        rl.addWidget(hline())
        # **預覽是一張紙，不是一塊滿版的文字區。** 寬螢幕上滿版的話，表格被拉到
        # 1400 多 px、一行字橫跨整個螢幕，看起來不像一份文件（2026-10-13 UI/UX
        # 審查）。灰底上放一張有行寬上限的白紙，跟 URD 分頁同一個隱喻（§6.5b）。
        # 紙寬用 `DOC_MAX`（920）而不是工作區的 1100：這是**即將寄出去的文件**，
        # 版心要像 A4 而不是像螢幕。內距 44 像紙的頁邊距。
        # **不畫陰影**（theme 開頭：QSS 沒有 box-shadow，層次一律靠底色明度差）——
        # 灰底畫布上一張白紙＋1px 邊框，已經讀得出「這是一張紙」。
        holder, paper, pl = reading_column(T.DOC_MAX, margin=T.S5)
        paper.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.preview = QTextBrowser()
        self.preview.setFrameShape(QFrame.NoFrame)
        self.preview.setStyleSheet(
            "QTextBrowser { background:%s; border:1px solid %s; border-radius:%dpx; padding:%dpx; }"
            % (T.SURFACE, T.BORDER, T.R_INPUT, T.sp(44)))
        pl.addWidget(self.preview, 1)
        rl.addWidget(holder, 1)
        lay.addWidget(right, 1)

    # -- 文件區塊 ---------------------------------------------------------
    def _block(self, key: str, title: str, desc: str):
        """一份文件的卡片：勾選框＋名稱（＋右側的固定格式）＋縮排的內容。

        點卡片的任何地方（不是按鈕的地方）都會把右邊的預覽換成這份文件 ——
        以前右邊只預覽得到 URD，Intake 與追問表要匯出之後才看得到長什麼樣。
        **說明不印在卡片上**，放在名稱的 tooltip（2026-10-14 UI/UX 審查：
        大段灰字讓左欄像說明書）。
        """
        f = ClickableFrame()
        f.setObjectName("DocBlock")
        f.clicked.connect(lambda k=key: self._focus(k))
        lay = QVBoxLayout(f)
        lay.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        lay.setSpacing(T.S2)
        head = QHBoxLayout(); head.setSpacing(T.S2)
        chk = QCheckBox()
        chk.stateChanged.connect(lambda _s, k=key: self._on_doc_toggled(k))
        head.addWidget(chk, 0, Qt.AlignVCenter)
        n = QLabel(title)
        n.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
        if desc:
            n.setToolTip(desc)
            chk.setToolTip(desc)
        head.addWidget(n, 1)
        if key == "qa":
            # 只出 Word（要填這份表的是用人主管與受訪者），不給選。
            fixed = QLabel(tr("Word"))
            fixed.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
            fixed.setToolTip(desc)
            head.addWidget(fixed, 0, Qt.AlignVCenter)
        lay.addLayout(head)
        body = QWidget()
        body.setObjectName("Clear")
        bl = QVBoxLayout(body)
        # 內容縮排到勾選框後面，讀起來才是「這份文件的」設定
        bl.setContentsMargins(T.sp(26), 0, 0, 0)
        bl.setSpacing(T.S2)
        lay.addWidget(body)
        body.setVisible(key != "qa")
        self.checks[key] = chk
        self._blocks[key] = f
        self._bodies[key] = body
        self._style_block(key)
        return f, bl

    def _style_block(self, key: str):
        """正在預覽的那一塊用主色框線 —— 右邊顯示的是哪一份，要看得出來。"""
        f = self._blocks.get(key)
        if f is None:
            return
        on = key == self._pv
        f.setStyleSheet(
            "QFrame#DocBlock { background:%s; border:%dpx solid %s; border-radius:%dpx; }"
            "QFrame#DocBlock QLabel { background: transparent; border: none; }"
            # 卡片裡的容器與勾選框要透明（不然是全域的灰底），但**一律帶選擇器**：
            # 不帶選擇器的「透明」會連分段按鈕的選取底色一起蓋掉
            # （`theme.primary_button_qss()` 的說明，同一個坑）。
            "QFrame#DocBlock QWidget#Clear, QFrame#DocBlock QCheckBox"
            " { background: transparent; }"
            % (T.SURFACE, 2 if on else 1, T.PRIMARY if on else T.BORDER, T.R_CARD))

    @staticmethod
    def _row_label(text: str) -> QLabel:
        # 小標要比底下的說明文字**深、大一階**，掃視時才找得到每一組從哪裡開始。
        lb = QLabel(text)
        lb.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_SM, T.TEXT))
        return lb

    def _segments(self, doc_key: str, fmts, default: str) -> QWidget:
        """格式：**一列分段按鈕**，可以複選（一次匯出好幾種格式）。

        以前是每列三顆的 Pill 格線，五種格式佔兩列、跟內容選項擠在一起。
        至少要留一個（見 `_on_fmt_toggled`）。`Segment` 是 `BUTTON_TIERS`
        裡的次要層級。
        """
        w = QWidget()
        w.setObjectName("Clear")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.fmt[doc_key] = {}
        n = len(fmts)
        for i, (k, name, tip) in enumerate(fmts):
            b = QPushButton(name)
            b.setToolTip(tip)
            b.setObjectName("Segment")
            b.setProperty("pos", "only" if n == 1 else
                          "first" if i == 0 else "last" if i == n - 1 else "mid")
            b.setCheckable(True)
            b.setChecked(k == default)
            b.setCursor(Qt.PointingHandCursor)
            b.toggled.connect(lambda on, d=doc_key, kk=k: self._on_fmt_toggled(d, kk, on))
            self.fmt[doc_key][k] = b
            h.addWidget(b, 1)
        return w

    @staticmethod
    def _step_head(n: int, text: str, en: str = "") -> QHBoxLayout:
        """段落標題：**跟 URD 左側「章節」同一個序號樣式**（2026-10-15 使用者要求
        每個分頁的呈現統一）—— 淡灰小字的序號＋標題，中文介面標題中英並列。
        不用實心藍圓：藍色實心在這個程式裡的意思是「目前／主要動作」，三個段落
        標題全部塗藍，等於沒有一個是重點。"""
        h = QHBoxLayout(); h.setSpacing(T.S2); h.setContentsMargins(0, T.S2, 0, T.S1)
        num = QLabel(str(n))
        num.setFixedWidth(T.sp(12))
        num.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_XS))
        h.addWidget(num, 0, Qt.AlignVCenter)
        zh = i18n.current().startswith("zh")
        lb = QLabel(("%s %s" % (text, en) if zh else en) if en else text)
        lb.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
        h.addWidget(lb, 1)
        return h

    @staticmethod
    def _sum_key(text: str) -> QLabel:
        lb = QLabel(text)
        lb.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
        return lb

    def _sum_row(self, r: int, key: str) -> "ElidedLabel":
        v = ElidedLabel("")
        v.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
        self._sum.addWidget(self._sum_key(key), r, 0)
        self._sum.addWidget(v, r, 1)
        return v

    def _build_advanced(self, ll):
        """第 ② 段：URD 的內容選項與語言，收在「進階選項」裡。

        **收起來時旁邊一行摘要講出現在的狀態**（匯出的是哪個語言、帶了幾項附加
        內容）—— 不然收起來的設定等於藏起來的設定，使用者會匯出一份不知道是
        什麼語言的檔案。展開鈕的箭頭是畫的（`common.chevron_qicon`）。
        標題寫明「URD」：這些只作用在 URD，不是 Intake 與追問表的設定
        （2026-09-22「放在 FORMAT 不對、放在 OPTIONS 也不對」同一類問題）。
        """
        adv_head = QHBoxLayout(); adv_head.setSpacing(T.S2)
        self.btn_adv = link_button(tr("進階選項（URD）"),
                                   tr("URD 要不要附佐證引文、Appendix、交接註記，以及匯出哪個語言"))
        self.btn_adv.setIcon(chevron_qicon("right", T.PRIMARY))
        self.btn_adv.clicked.connect(lambda: self.set_advanced(self.adv.isHidden()))
        adv_head.addWidget(self.btn_adv, 0, Qt.AlignLeft | Qt.AlignVCenter)
        adv_head.addStretch(1)
        ll.addLayout(adv_head)
        self.lb_adv = ElidedLabel("")
        self.lb_adv.setStyleSheet("color:%s; font-size:%dpx; margin-left:%dpx;"
                                  % (T.TEXT_3, T.FS_XS, T.sp(22)))
        ll.addWidget(self.lb_adv)

        self.adv = QFrame()
        self.adv.setObjectName("AdvBox")
        self.adv.setStyleSheet(
            "QFrame#AdvBox { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#AdvBox QLabel { background: transparent; border: none; }"
            "QFrame#AdvBox QCheckBox { background: transparent; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        al = QVBoxLayout(self.adv)
        al.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        al.setSpacing(T.S2)
        al.addWidget(self._row_label(tr("內容")))
        for key, name, desc, default in options():
            chk = QCheckBox(name)
            chk.setChecked(default)
            # 說明只在 tooltip：三個選項的名字本身就講得出它是什麼。
            chk.setToolTip(desc)
            chk.stateChanged.connect(self._refresh_preview)
            chk.stateChanged.connect(self._refresh_adv_summary)
            self.opts[key] = chk
            al.addWidget(chk)

        # --- 語言 ---------------------------------------------------------
        # **翻譯是這份 URD 的視圖，不是另一份文件**（docs/設計_翻譯視圖.md）。
        # 範圍寫在畫面上、一行就夠（2026-09-17 使用者問過翻的是什麼）——
        # 它在收起來的進階選項裡，只有要動語言的人才會看到。
        al.addWidget(spacer(T.S1))
        # 翻譯範圍收成「語言」旁的 ⓘ（2026-10-14 使用者：說明文字太多）。
        lang_row = with_info(self._row_label(tr("語言")),
                             tr("翻譯 URD 內容與版面標籤；逐字稿與佐證引文保留原文。"))
        self.lb_scope = lang_row.info
        al.addLayout(lang_row)
        self.lang_combo = QComboBox()
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        al.addWidget(self.lang_combo)
        self.lb_lang = label("", "Faint")
        self.lb_lang.setWordWrap(True)
        al.addWidget(self.lb_lang)
        self.btn_translate = QPushButton(tr("翻譯"))
        self.btn_translate.setObjectName("Pill")
        self.btn_translate.clicked.connect(
            lambda: self.translate_requested.emit(self._target_lang()))
        al.addWidget(self.btn_translate, 0, Qt.AlignLeft)
        self.adv.setVisible(False)
        ll.addWidget(self.adv)

    def set_advanced(self, on: bool):
        self.adv.setVisible(on)
        self.btn_adv.setIcon(chevron_qicon("down" if on else "right", T.PRIMARY))
        self._refresh_adv_summary()

    def _refresh_adv_summary(self, *_a):
        """收起來時那一行摘要：語言＋帶了哪些附加內容。展開時不需要它。"""
        if not hasattr(self, "lb_adv"):
            return
        parts = []
        if self.project:
            parts.append(tr("%s翻譯") % self._lang_name(self.lang) if self.lang
                         else tr("原文"))
        extra = [name for k, name, _d, _df in options()
                 if k in self.opts and self.opts[k].isChecked() and not self.opts[k].isHidden()]
        parts.append(tr("含 %d 項附加內容") % len(extra) if extra else tr("不含附加內容"))
        text = "　·　".join(parts)
        self.lb_adv.setText(text)
        self.lb_adv.setToolTip("\n".join(extra))
        self.lb_adv.setVisible(self.adv.isHidden())

    # -- 互動 -------------------------------------------------------------
    def _focus(self, key: str):
        if key not in self._blocks or self._blocks[key].isHidden():
            return
        self._pv = key
        for k in self._blocks:
            self._style_block(k)
        self._refresh_preview_tag()
        self._refresh_preview()

    def _on_doc_toggled(self, key: str):
        body = self._bodies.get(key)
        if body is not None:
            body.setEnabled(self.checks[key].isChecked())
        if self.checks[key].isChecked():
            self._focus(key)
        self._refresh_btn()

    def _on_fmt_toggled(self, doc_key: str, fmt_key: str, on: bool):
        chips = self.fmt.get(doc_key, {})
        # **至少留一個格式。** 勾了文件卻一個格式都沒有，按下匯出什麼都
        # 不會發生 —— 那跟以前「勾了交接註記卻沒勾 Markdown」是同一種靜默。
        if not on and not any(b.isChecked() for b in chips.values()):
            chips[fmt_key].setChecked(True)
            return
        if doc_key == "urd":
            self._sync_options()
        self._refresh_btn()

    def _sync_options(self):
        """PRD 交接註記只在 Markdown 裡，沒勾 Markdown 就變灰，並講為什麼。"""
        h = self.opts.get("handoff")
        md = self.fmt.get("urd", {}).get("md")
        if h is not None and md is not None:
            h.setVisible(md.isChecked())
        self._refresh_adv_summary()

    def _selected(self, doc_key: str) -> list:
        """這份文件要輸出的格式；沒勾文件或區塊被藏起來時是空的。"""
        chk = self.checks.get(doc_key)
        blk = self._blocks.get(doc_key)
        if chk is None or not chk.isChecked() or (blk is not None and blk.isHidden()):
            return []
        if doc_key == "qa":
            return ["docx"]
        return [k for k, b in self.fmt.get(doc_key, {}).items() if b.isChecked()]

    def file_count(self) -> int:
        return sum(len(self._selected(k)) for k in self.checks)

    # ------------------------------------------------------------------
    def set_project(self, project: Project):
        self.project = project
        # 這次沒有產出 Intake Form 就把整個區塊藏起來 —— 勾了也不會有東西的
        # 選項，使用者只會判定成「功能壞了」。有產出就**預設勾起來**：
        # 勾了「同時產出 Intake Form」的人，這一趟要交出去的就是它。
        has_intake = getattr(project, "intake", None) is not None if project else False
        self._blocks["intake"].setVisible(has_intake)
        self.checks["intake"].setChecked(has_intake)
        if not self.checks["urd"].isChecked() and not self.checks["qa"].isChecked():
            self.checks["urd"].setChecked(True)
        self._pv = "intake" if has_intake else "urd"
        for k in self._blocks:
            self._style_block(k)
        for k, chk in self.checks.items():
            self._bodies[k].setEnabled(chk.isChecked())
        self._sync_options()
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
            self._focus("qa")
            self.status.setText(
                tr("本次沒有訪談逐字稿：URD 只是草稿，"
                   "真正可以帶去用的是已勾選的「追問表」。"))
        else:
            self.status.setText("")
        self.refresh_confirmation()
        self.refresh_offlang()
        self._sync_location()


    def _sync_location(self):
        """畫面上寫清楚檔案會落在哪個資料夾。**只寫資料夾名稱，不寫完整路徑**
        —— 完整路徑很長、會把左欄撐爆，而使用者要確認的是「是不是這個案子」。
        完整路徑放 tooltip，選單的「開啟專案資料夾」則直接帶他過去。"""
        if not hasattr(self, "loc_label"):
            return
        try:
            folder = self.project.folder() if self.project else workspace_dir()
        except Exception:                                      # noqa: BLE001
            folder = workspace_dir()
        self.loc_label.setText(os.path.basename(folder))
        self.loc_label.setToolTip(folder)
        self.btn_loc.setToolTip(tr("變更所有專案資料夾的存放位置（一次設定，之後沿用）"))

    def refresh_confirmation(self):
        """更新「需要複核的內容確認了多少」——每次進這頁或文件有異動都要重算，
        它是本地決定性計算，不快取，成本可忽略。"""
        if not self.project:
            self.lb_confirm.setText("")
            self.row_confirm.setVisible(False)
            self.lb_confirm_key.setVisible(False)
            return
        st = confirmation_needed_stats(self.project.doc)
        self._pending = list(st.pending)
        if st.at_risk == 0:
            # 沒事就不佔位置。文字照樣設好（測試與 tooltip 讀得到），整列收起來。
            self.lb_confirm.setText(tr("沒有 AI 推導或僅文件佐證的內容需要複核。"))
            self.lb_confirm.setToolTip("")
            self.btn_pending.setVisible(False)
            self.row_confirm.setVisible(False)
            self.lb_confirm_key.setVisible(False)
            return
        self.row_confirm.setVisible(True)
        self.lb_confirm_key.setVisible(True)
        done = not st.pending
        self.ic_confirm.set_kind("done" if done else "dot", T.GREEN if done else T.AMBER)
        # 第二句是**看得到的**，不是 tooltip：使用者以為壞掉的原因就是
        # 「我明明按了確認，數字卻不動」——那句「只算這些」必須在他按之前
        # 就讀得到，事後 hover 才解釋等於沒解釋。
        # 一行短狀態（2026-10-14 使用者要求）。**「只算這 N 項」移到 tooltip 的
        # 第一行與「查看」的對話框** —— 2026-09-04 曾因為「hover 才看得到」把它
        # 放在畫面上，這次使用者明確要求精簡；「查看」是一顆按得到的鈕，
        # 不只是 hover。
        self.lb_confirm.setText(tr("%d/%d 已確認") % (st.reviewed, st.at_risk))
        self.btn_pending.setVisible(bool(st.pending))
        self.btn_pending.setText(tr("查看"))
        # **把「是哪幾項」講出來。** 只給 0/10 的話，使用者只能亂點一通，
        # 而且會發現點了半天數字不動——因為他確認的東西根本不在這份名單裡
        # （2026-09-04 回報）。順帶解釋為什麼這個數字跟右上角的 Inferred
        # 對不起來：那個是逐 Section 累加的，同一批需求在 Requirement List
        # 與 Detail 各算一次；這裡同一條需求只算一次，而且還多算了
        # 「只有文件佐證」的項目。
        tip = [tr("只算這 %d 項 AI 推導（Inferred）或只有文件佐證的內容；"
                  "到 URD 分頁逐欄按「標為已確認」。") % st.at_risk,
               tr("右上角的 Inferred 逐 Section 累加，同一條需求在 List 與 Detail 各算一次，"
                  "兩個數字不會相等。")]
        if st.pending:
            tip += ["", tr("還沒確認的 %d 項：") % len(st.pending)]
            tip += ["· " + n for n in st.pending[:12]]
            if len(st.pending) > 12:
                tip.append(tr("…另外還有 %d 項") % (len(st.pending) - 12))
        self.lb_confirm.setToolTip("\n".join(tip))

    def refresh_offlang(self):
        """「有幾段內容不是目標語言」。每次進這頁或文件有異動都重算。

        **看的是 canonical，不是目前選的語言視圖。** 問題出在產生的那一刻，
        而翻譯視圖會把它蓋掉 —— 拿視圖去檢查等於永遠檢查不到。
        """
        self._offlang = []
        if not self.project:
            self.row_offlang.setVisible(False)
            self.lb_offlang.setVisible(False)
            self.btn_offlang.setVisible(False)
            self.lb_offlang_key.setVisible(False)
            return
        try:
            self._offlang = tr_mod.off_language(self.project.doc)
        except Exception:                                  # noqa: BLE001
            self._offlang = []                             # 檢查壞掉不該擋住匯出
        n = len(self._offlang)
        self.row_offlang.setVisible(bool(n))
        self.lb_offlang.setVisible(bool(n))
        self.btn_offlang.setVisible(bool(n))
        self.lb_offlang_key.setVisible(bool(n))
        if not n:
            return
        self.lb_offlang.setText(
            tr("%d 段不是%s") % (n, self._lang_name(self.project.doc.meta.output_lang)))
        self.lb_offlang.setToolTip(tr("AI 沒有遵守輸出語言，這幾段會原樣印進匯出的檔案。"
                                      "按「查看」看是哪幾段、怎麼修。"))
        self.lb_offlang.setStyleSheet(
            "color:%s; font-size:%dpx;" % (T.AMBER, T.FS_SM))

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
        lines = [tr("還沒確認的 %d 項：") % len(self._pending), ""]
        lines += ["· " + n for n in self._pending]
        lines += ["", tr("到 URD 分頁逐欄按「標為已確認」。")]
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
        self.lb_lang.setVisible(bool(self.lb_lang.text()))
        self._refresh_preview_tag()
        self._refresh_adv_summary()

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
            # 下拉本身已經寫著「原文（繁體中文）」，再講一次是重複。
            return ""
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
        if not self.project or self._pv != "urd":
            # 翻譯只作用在 URD；預覽別份文件時講「正在看哪一版」只會誤導。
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
        self.lb_lang.setVisible(bool(self.lb_lang.text()))
        self._refresh_adv_summary()
        self._refresh_preview_tag()
        self._refresh_preview()

    def _kw(self) -> dict:
        return {"with_evidence": self.opts["evidence"].isChecked(),
                "with_appendix": self.opts["appendix"].isChecked()}

    def _refresh_summary(self):
        """③ 匯出摘要：將匯出哪幾份、什麼格式。**格式都一樣就只寫一次**，
        不一樣才逐份列（「Intake：DOCX · URD：DOCX、MD」）。"""
        if not hasattr(self, "lb_sum_docs"):
            return
        short = {"intake": "Intake Form", "urd": "URD", "qa": tr("追問表")}
        names = {k: n for k, n, _t in formats()}
        picked = [(k, self._selected(k)) for k in ("intake", "urd", "qa")]
        picked = [(k, f) for k, f in picked if f]
        if not picked:
            self.lb_sum_docs.setText(tr("（還沒有勾選）"))
            self.lb_sum_fmt.setText("")
            self.lb_sum_fmt.setVisible(False)
            return
        self.lb_sum_docs.setText("、".join(short[k] for k, _f in picked))
        label_of = {k: ("Word" if k == "qa" else "、".join(names.get(x, x.upper()) for x in f))
                    for k, f in picked}
        if len(set(label_of.values())) == 1:
            fmt = next(iter(label_of.values()))
        else:
            fmt = "　·　".join("%s：%s" % (short[k], label_of[k]) for k, _f in picked)
        self.lb_sum_fmt.setText(fmt)
        self.lb_sum_fmt.setToolTip(fmt)
        self.lb_sum_fmt.setVisible(True)

    def _refresh_btn(self):
        self._refresh_summary()
        n = self.file_count() if self.project else 0
        # 按鈕寫出會產生幾個檔案：勾完就知道會拿到什麼，不用猜。
        self.btn.setText(tr("匯出 %d 個檔案") % n if n else tr("請勾選要匯出的文件"))
        self.btn.setEnabled(bool(self.project) and n > 0)
        self.btn_browser.setEnabled(bool(self.project))

    def _refresh_preview(self):
        if not self.project:
            return
        if self._pv == "intake" and getattr(self.project, "intake", None) is not None:
            from export import intake_render
            self.preview.setHtml(intake_render.to_qt_preview(self.project.intake))
        elif self._pv == "qa":
            self.preview.setHtml(_qa_preview_html(self._doc()))
        else:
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
            if self._pv == "intake" and getattr(self.project, "intake", None) is not None:
                from export import intake_render
                html = intake_render.to_html(self.project.intake)
            elif self._pv == "qa":
                html = _qa_preview_html(self._doc())
            else:
                html = render.to_html(self._doc(), **self._kw())
            _write(path, html)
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
        d = QFileDialog.getExistingDirectory(
            self, tr("選擇輸出資料夾"),
            self.project.folder() if self.project else workspace_dir())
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
            urd = self._selected("urd")
            if "html" in urd:
                p = os.path.join(d, base + ".html")
                _write(p, render.to_html(doc, **self._kw()))
                written.append(p)
            if "md" in urd:
                p = os.path.join(d, base + ".md")
                _write(p, render.to_markdown(
                    doc, with_handoff=self.opts["handoff"].isChecked(),
                    solution=getattr(self.project, "solution", None), **self._kw()))
                written.append(p)
            if "json" in urd:
                p = os.path.join(d, base + ".json")
                _write(p, doc.to_json())
                written.append(p)
            if "docx" in urd:
                written.append(docx_writer.write(
                    doc, os.path.join(d, base + ".docx"), **self._kw()))
            if "pdf" in urd:
                written.append(pdf_writer.write(
                    doc, os.path.join(d, base + ".pdf"), **self._kw()))
            if self._selected("qa"):
                written.append(docx_writer.write_qa_sheet(
                    doc, os.path.join(d, base + "_追問表.docx")))
            if self._selected("intake"):
                written += self._export_intake(d, base, self._selected("intake"))
        except Exception as e:                                  # noqa: BLE001
            # 已成功的檔案要保留並告知，不要讓使用者以為整批都失敗
            QMessageBox.warning(
                self, tr("部分輸出失敗"),
                tr("%s: %s\n\n已完成 %d 個檔案。") % (type(e).__name__, e, len(written)))
            self.status.set_result(tr("已輸出 %d 個檔案（有錯誤）") % len(written), "error",
                                   d if written else "")
            return
        self.status.set_result(tr("已輸出 %d 個檔案至 %s") % (len(written), d), "done", d)
        toast(self, tr("已輸出 %d 個檔案") % len(written))
        self.exported.emit(len(written))

    def feedback_code(self) -> str:
        if not self.project:
            return ""
        return feedback.from_project(self.project)

    def _copy_feedback_code(self):
        """複製到剪貼簿，**按鈕自己說「已複製」兩秒再變回來**（2026-10-15
        使用者：按下去之後那一塊字太多、沒有重點）。

        這是 GitHub／Stripe／VS Code 的複製鈕做法：回饋出現在手指按的地方，
        不另外冒一行狀態字、也不再疊一個 toast（舊版兩者都有，同一件事講兩次）。
        使用者仍然有權在貼之前看到內容（要貼進一份記名的表單）：按鈕的
        tooltip 就是那一行，而它刻意不含專案名稱、檔名或會議內容
        （`core/feedback.py`）。"""
        code = self.feedback_code()
        if not code:
            self.status.setText(tr("還沒有分析結果，沒有回饋代碼可以複製"))
            return
        QApplication.clipboard().setText(code)
        self.status.setText("")
        self._flash_copied(self.btn_fb, code)

    def _flash_copied(self, btn, code: str):
        if not hasattr(self, "_fb_timer"):
            # 計時器掛在自己底下：視窗重建時跟著銷毀（CLAUDE.md 第六條）。
            self._fb_timer = QTimer(self)
            self._fb_timer.setSingleShot(True)
            self._fb_timer.timeout.connect(self._restore_fb)
        btn.setText(tr("已複製"))
        btn.setIcon(status_qicon("done", T.GREEN, 14))
        btn.setToolTip(tr("已複製：%s") % code)
        self._fb_timer.start(2000)

    def _restore_fb(self):
        try:
            self.btn_fb.setText(tr("複製回饋代碼"))
            self.btn_fb.setIcon(QIcon())
        except RuntimeError:
            pass

    def _open_usage_form(self):
        """複製代碼＋開表單 A。沒有分析結果時不開 —— 表單 A 第二題必填代碼。"""
        url = feedback.form_url(feedback.FORM_USAGE)
        code = self.feedback_code()
        if not url:
            return
        if not code:
            self.status.setText(tr("還沒有分析結果，沒有回饋代碼可以複製"))
            return
        QApplication.clipboard().setText(code)
        if _open_external(url):
            self.status.set_detail(tr("已複製，表單已開啟"), tr("回饋代碼"), code)
        else:
            self.status.setText(tr("已複製回饋代碼，但開不了瀏覽器，請自行開啟：%s") % url)

    def _open_issue_form(self):
        """問題回報不一定發生在失敗時（結果不對、想要新功能），所以這裡也要有入口。
        代碼照樣先複製 —— 表單 B 第二題要它。"""
        url = feedback.form_url(feedback.FORM_ISSUE)
        if not url:
            return
        code = self.feedback_code()
        if code:
            QApplication.clipboard().setText(code)
        if not _open_external(url):
            self.status.setText(tr("開不了瀏覽器，請自行開啟：%s") % url)
        elif code:
            self.status.set_detail(tr("已複製，表單已開啟"), tr("回饋代碼"), code)

    def _sync_feedback_buttons(self):
        """依設定檔決定開表單的按鈕在不在。沒有網址 = 不出現（不是灰掉），
        「複製回饋代碼」永遠都在。"""
        self.btn_usage.setVisible(bool(feedback.form_url(feedback.FORM_USAGE)))
        self.btn_issue.setVisible(bool(feedback.form_url(feedback.FORM_ISSUE)))

    def _export_intake(self, d: str, base: str, fmts: list) -> list:
        """Intake Form 的檔案，**照它自己那一組格式**（2026-09-22 起）。

        以前是跟著 URD 勾的格式走：要 Intake 出 PDF，URD 也得跟著出一份。
        """
        from export import intake_render
        form = getattr(self.project, "intake", None)
        if form is None:
            return []
        stem = os.path.join(d, base + "_IntakeForm")
        out = []
        want = {k: (k in fmts) for k in ("html", "md", "docx", "pdf")}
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
            os.path.join(self.project.folder(),
                        "%s_追問表.docx" % readable_stem(self.project.doc.meta)),
            "Word (*.docx)")
        if p:
            docx_writer.write_qa_sheet(self._doc(), p)
            self.status.setText(tr("追問表已輸出：%s") % p)


def _open_external(url: str) -> bool:
    """用預設瀏覽器開網址。獨立成一個函式，驗收工具才攔得到（不會真的開瀏覽器）。"""
    return bool(QDesktopServices.openUrl(QUrl(url)))


def _qa_preview_html(doc: URDDocument) -> str:
    """追問表的預覽。**題目來自 `render.qa_sheet_groups()`**，跟 Word 版是
    同一份 —— 預覽與檔案各自組一次的話，遲早一邊多一題。"""
    from export.render import LBL, qa_sheet_groups
    esc = lambda x: (str(x or "").replace("&", "&amp;").replace("<", "&lt;")
                     .replace(">", "&gt;"))
    cols = [LBL(doc, k) for k in ("qa_col_id", "qa_col_question", "qa_col_target",
                                  "qa_col_answer", "qa_col_respondent")]
    out = ["<h2>%s</h2>" % esc(LBL(doc, "qa_title")),
           "<p style='color:%s'>%s</p>" % (T.TEXT_3, esc(LBL(doc, "qa_hint")))]
    groups = qa_sheet_groups(doc)
    if not groups:
        out.append("<p><i>%s</i></p>" % esc(LBL(doc, "qa_no_gaps")))
    for aspect, rows in groups:
        out.append("<h3>%s</h3>" % esc(aspect))
        out.append("<table width='100%%' cellspacing='0' cellpadding='6' "
                   "style='border-collapse:collapse' border='1'>")
        out.append("<tr>%s</tr>" % "".join(
            "<th align='left' bgcolor='%s'>%s</th>" % (T.BG, esc(c)) for c in cols))
        for r in rows:
            out.append("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(c) for c in r))
        out.append("</table>")
    return "".join(out)


def _write(path: str, text: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
