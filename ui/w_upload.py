"""Upload — 程式開啟後的第一個畫面。"""

from __future__ import annotations

import os

from core.i18n import tr
from PyQt5.QtCore import QDate, Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QFileDialog, QFrame,
                             QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)

from core import attachment as att, lang, qa, settings, transcript as tscript
from core.glossary import Glossary
from core.project import resource_path, user_config_dir
from core.schema import Meta, SRC_KIND_DOCUMENT, SRC_KIND_REQDOC
from . import theme as T
from .widgets.common import InfoDot, card, hline, label, required_label, spacer, with_info

ACCEPT = (".txt", ".vtt", ".docx", ".doc")

# Intake Form 的入口暫時藏起來（2026-09-04 使用者決定）。
#
# **藏的是入口，不是功能**：`core/intake.py`、`ui/w_intake.py`、
# `export/intake_render.py`、兩份 config 詞彙表、以及 `ui/app.py` 裡
# `_enter_intake()` / `_start_urd_from_intake()` 的接線全部保留，
# `switch_to_intake` 這個 signal 也還在（只是沒有人按得到它）。
# TopBar 的 Open 仍然開得起既有的 `.intakeform` 檔——已經存下來的東西
# 不該因為入口收起來就變成打不開的孤兒。
#
# 為什麼是藏而不是刪：使用者原本想要的是「上傳逐字稿之後 AI 自動填完
# Intake Form」，而那條路現在做不完整（`scope` 欄位沒有任何 URD 資料
# 對應得上，要填得出來得動 P1/P3 的提示詞架構，見 AI_CONTEXT §0.1
# 2026-09-04 兩則 Intake 相關條目）。在那件事定案之前，先不要讓使用者
# 看到一個「要自己從頭手打一整頁」的入口——那不是他要的東西。
#
# **要放回來就把這個常數改成 True，其餘一行都不用動。**
SHOW_INTAKE_ENTRY = False


class DropZone(QFrame):
    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(T.sp(132))
        self._hover = False
        self._paint()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        lay.setSpacing(T.S2)
        lay.setAlignment(Qt.AlignCenter)
        self.title = label(tr("將逐字稿拖曳至此，或點擊選擇檔案"), "H3")
        self.title.setAlignment(Qt.AlignCenter)
        self.sub = label(tr("支援 .txt / .vtt / .docx / .doc"), "Faint")
        self.sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        lay.addWidget(self.sub)

    def _paint(self):
        border = T.PRIMARY if self._hover else T.BORDER
        bg = T.PRIMARY_SOFT if self._hover else T.SURFACE
        self.setStyleSheet(
            "QFrame#DropZone { background:%s; border:1px dashed %s; border-radius:%dpx; }"
            "QFrame#DropZone QLabel { background: transparent; border: none; }"
            % (bg, border, T.R_CARD))

    def set_hover(self, v: bool):
        self._hover = v
        self._paint()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.set_hover(True)

    def dragLeaveEvent(self, _):
        self.set_hover(False)

    def dropEvent(self, e):
        self.set_hover(False)
        for url in e.mimeData().urls():
            p = url.toLocalFile()
            if os.path.splitext(p)[1].lower() in ACCEPT:
                self.file_dropped.emit(p)
                return

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            p, _ = QFileDialog.getOpenFileName(
                self, tr("選擇逐字稿"), "", "Transcript (*.txt *.vtt *.docx *.doc)")
            if p:
                self.file_dropped.emit(p)


class UploadPage(QWidget):
    # Meta, list[TranscriptDoc], list[TranscriptDoc] 附件, list[TranscriptDoc] 追問表
    # 逐字稿可以是空的：只有參考資料時產出降級為草稿（§11.6）；
    # 只有追問表時不降級（那是人回答的），但來源會標明是追問表。
    # 最後一個是「要不要順便產出 Intake Form」。**明確傳遞而不是讓
    # app.py 自己去讀 settings**：engine 不該依賴 UI 層的偏好設定，
    # 而且將來若要加「這次不要但不改偏好」的出口，介面已經在了。
    start_requested = pyqtSignal(object, object, object, object, bool)
    switch_to_intake = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # 逐字稿可以有很多份：同一場會議分兩個檔、兩位受訪者各一份，
        # 或者第二輪訪談（Round 2）帶著上一輪的追問清單再問一次。
        # 順序即來源代號 T1、T2…（由 engine 權威指派，見 PipelineWorker）。
        self.transcripts: list = []          # [(TranscriptDoc, path)]
        # 回填的追問表。[(QASheet, path)]，順序即 Q1、Q2…
        self.qa_sheets: list = []
        # 上一輪的 URD。有的話才算得出 {Q-ID: field_key}；沒有也不影響讀取。
        self.prev_doc = None
        self.path = ""
        # 參考附件。[(TranscriptDoc, AttachmentInfo)]，順序即 D1、D2…
        self.attachments: list = []
        self._lang_touched = False      # 使用者手動改過就不再自動覆蓋
        self._build()
        # 一打開就要說得出還差什麼 —— 不然第一眼看到的是一顆灰掉、沒有任何解釋的按鈕。
        self._refresh()

    # ------------------------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(T.S6, T.S6, T.S6, T.S6)
        cl.setSpacing(T.S5)
        cl.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

        head = QWidget(); hl = QVBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(T.S1)
        title_row = QHBoxLayout(); title_row.setSpacing(T.S2)
        title_row.addWidget(label("URD Studio", "H1"))
        # 一句話介紹收成標題旁的 ⓘ（2026-10-14 使用者：說明文字太多）。
        title_row.addWidget(InfoDot(tr("上傳訪談逐字稿，AI 產出可追溯的 URD 草稿")),
                            0, Qt.AlignVCenter)
        title_row.addStretch(1)
        if SHOW_INTAKE_ENTRY:
            # 任務導向的入口切換，不是身分閘門：問的是「這次要開什麼」，
            # 不是「你是不是 War Room Team」（見 core/intake.py 開頭）。
            btn_switch = QPushButton(tr("改開 Intake Form →"))
            btn_switch.setObjectName("Ghost")
            btn_switch.setToolTip(
                tr("送 IT 之前想先開一張初步需求單？不需要逐字稿，填完即可匯出。"))
            btn_switch.clicked.connect(self.switch_to_intake.emit)
            title_row.addWidget(btn_switch, 0, Qt.AlignTop)
        hl.addLayout(title_row)
        head.setMaximumWidth(T.sp(720))
        cl.addWidget(head)

        box, bl = card(padding=T.S5, spacing=T.S4)
        box.setMaximumWidth(T.sp(720))
        box.setMinimumWidth(T.sp(640))

        bl.addWidget(label("REQUEST INFORMATION", "Overline"))

        grid = QGridLayout()
        grid.setHorizontalSpacing(T.S4)
        grid.setVerticalSpacing(T.S3)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        # 排法照官方 template 的 Basic Information：Requestor Name /
        # Department / Date of Request 先來，其餘是我們自己加的。
        # Department 與 Requestor Name 並排 —— 兩者回答的是同一個問題
        # 「誰開的需求」，而它是 IT 收到單子之後分派的鍵。
        self.in_name = QLineEdit()
        self.in_name.setPlaceholderText(tr("例如：陳彥廷"))
        self.in_name.textChanged.connect(self._refresh)
        # 必填標紅色星號。以前只有 Start Analysis 灰掉，使用者看不出是哪裡沒填
        # （2026-10-20 回報）。星號是 rich text 的一部分，跟標籤黏在一起。
        self.lb_name = label(required_label("Requestor Name"), "Label")
        self.lb_name.setToolTip(tr("必填"))
        grid.addWidget(self.lb_name, 0, 0)
        grid.addWidget(self.in_name, 1, 0)

        self.in_dept = QLineEdit()
        # 預設填好而不是只給 placeholder：這個工具的使用者幾乎都在 HRDS，
        # 每開一份 URD 都要重打一次同樣三個字是純粹的摩擦。它是可編輯的
        # 一般欄位，別的部門直接改掉即可（與 `IntakeMeta.team` 預設
        # "War Room Team" 同一個判斷：預設值是省事，不是身分閘門）。
        self.in_dept.setText("HRDS")
        self.in_dept.setPlaceholderText(tr("例如：HR Digital Solutions"))
        grid.addWidget(label("Department", "Label"), 0, 1)
        grid.addWidget(self.in_dept, 1, 1)

        self.in_date = QDateEdit()
        self.in_date.setCalendarPopup(True)
        self.in_date.setDisplayFormat("yyyy-MM-dd")
        self.in_date.setDate(QDate.currentDate())
        grid.addWidget(label("Date", "Label"), 2, 0)
        grid.addWidget(self.in_date, 3, 0)

        self.in_title = QLineEdit()
        self.in_title.setPlaceholderText(tr("例如：Offer 核准流程數位化"))
        grid.addWidget(label("Project Title", "Label"), 2, 1)
        grid.addWidget(self.in_title, 3, 1)

        # 輸出語言與逐字稿語言刻意分開：可能拿德文逐字稿產出英文 URD 給德國廠。
        # 上傳檔案後會依偵測結果自動建議，但使用者隨時可以改。
        self.in_lang = QComboBox()
        for l in lang.LANGUAGES:
            self.in_lang.addItem(l.label, l.code)
        self.in_lang.activated.connect(
            lambda _i: setattr(self, "_lang_touched", True))
        grid.addLayout(with_info(label("Output Language", "Label"),
                                 tr("URD 內文的語言；引文保留原文")), 4, 0)
        grid.addWidget(self.in_lang, 5, 0)

        bl.addLayout(grid)

        # --- 同時產出 Intake Form -----------------------------------------
        # **這個勾選是整個 Intake 功能的 UX 樞紐。** 使用者分成兩群：
        # War Room Team 每次都要這張單子，其他人一輩子不需要。
        #
        # 所以它既不是「每次跳出來問」（多數人每次被打擾），也不是「藏起來」
        # （需要的人找不到），而是**一次性、可逆的個人化**：勾了就存進
        # settings，之後每次自動帶入。不需要的人看到的只是一個沒勾的選項，
        # 而他們本來就在忽略沒勾的東西（Export 頁三個選項預設都不勾）。
        self.chk_intake = QCheckBox(tr("同時產出 Intake Form"))
        self.chk_intake.setChecked(bool(settings.get("want_intake", False)))
        self.chk_intake.setToolTip(
            tr("另外產出送 IT 的初步需求單，約多 1 分鐘"))
        self.chk_intake.stateChanged.connect(
            lambda s: settings.set_value("want_intake", bool(s)))
        bl.addLayout(with_info(self.chk_intake, tr(
            "另外產出送 IT 的初步需求單，約多 1 分鐘")))

        bl.addWidget(spacer(T.S1))
        bl.addWidget(hline())
        bl.addWidget(spacer(T.S1))

        tr_head = QHBoxLayout(); tr_head.setSpacing(T.S2)
        # 「可以加第二輪、可以加回填的追問表」必須看得見。併進這個 Overline
        # 標籤裡是**零垂直成本**的做法 —— 這一頁多一行就會把下面的
        # QDateEdit 壓到放不下（見下面參考資料那一段的實測記錄），
        # 而 hover 才看得到的說明等於沒有說明。
        tr_head.addWidget(label(tr("TRANSCRIPT · 可多份"), "Overline"))
        tr_head.addStretch(1)
        # **逐字稿的按鈕要排在前面，而且一開始就要在。**
        #
        # 2026-09-15 使用者回報：第一次開啟時這一列唯一的按鈕是「加入追問表」
        # （逐字稿那顆要有檔之後才出現），於是使用者下意識就按了它 ——
        # 而那是他最不該按的那一個。
        #
        # DropZone 本身就能點（「將逐字稿拖曳至此，或點擊選擇檔案」），
        # 但**按鈕讀起來像「該按的東西」，虛線框讀起來像裝飾**。
        # 所以解法不是把說明寫得更清楚，是讓主要動作也有一顆按鈕。
        #
        # 名字也從「再加一份」改成「加入逐字稿」：前者要讀者自己回答
        # 「再加一份什麼」，而旁邊就有另一種可以加的東西。
        # **同一列的兩顆按鈕必須是同一種形狀。** 主次之分靠顏色，不靠大小 ——
        # 舊寫法一顆是 `Pill`（padding 4/12、字級 FS_SM、圓角 pill）、另一顆是
        # `Ghost`（padding 6/10、字級 FS_MD、圓角 r_input），並排就是一高一矮、
        # 一大一小。中文兩顆都是五個字，長度接近所以還看不太出來；換成英文
        # （`Add transcript` / `Add follow-up sheet`）長度一拉開，那個不齊
        # 就變得很明顯（2026-09-17 回報「特別發現在英文版本」）。
        self.btn_add_tr = QPushButton(tr("加入逐字稿"))
        self.btn_add_tr.setObjectName("PillPrimary")
        self.btn_add_tr.setToolTip(
            tr("一份或多份都可以：同一場會議分成多個檔、多位受訪者各一份，"
               "或第二輪訪談的逐字稿。每一份都會標明是第幾輪。"))
        self.btn_add_tr.clicked.connect(self._pick_transcripts)
        tr_head.addWidget(self.btn_add_tr)
        # 追問表排在後面。它是第二輪的入口，**不是**多數人第一次會用到的東西；
        # 但也不能藏起來 —— 「不再開會、只把回填的追問表丟回來」是支援的流程。
        self.btn_add_qa = QPushButton(tr("加入追問表"))
        self.btn_add_qa.setObjectName("Pill")
        self.btn_add_qa.setToolTip(
            tr("第二輪用。上一輪匯出的「追問表（可回填）」，問完把同一個檔案丟回來。\n"
               "支援 %s。答案算訪談級佐證，但匯出時會標明是追問表。")
            % "、".join(qa.ACCEPT))
        self.btn_add_qa.clicked.connect(self._pick_qa)
        tr_head.addWidget(self.btn_add_qa)
        bl.addLayout(tr_head)

        self.drop = DropZone()
        self.drop.file_dropped.connect(self._load_file)
        bl.addWidget(self.drop)

        self.tr_box = QVBoxLayout()
        self.tr_box.setSpacing(T.S2)
        bl.addLayout(self.tr_box)

        self.qa_box = QVBoxLayout()
        self.qa_box.setSpacing(T.S2)
        bl.addLayout(self.qa_box)
        # 讀不了的檔案要留一行訊息在畫面上（以前是寫進那唯一一列的 meta，
        # 改成清單之後沒有那一列可以借了）。
        self.file_err = label("", "Faint")
        self.file_err.setWordWrap(True)
        self.file_err.setVisible(False)
        bl.addWidget(self.file_err)

        bl.addWidget(spacer(T.S2))
        bl.addWidget(hline())
        bl.addWidget(spacer(T.S1))

        # ---- 參考資料（選填）----
        # 刻意放在 TRANSCRIPT 之後而不是之前：訪談逐字稿是主要輸入，
        # 附件是補充。版面順序就是在講這件事。
        ref_head = QHBoxLayout(); ref_head.setSpacing(T.S2)
        # **支援格式寫進這個標題本身，不另外加 widget。** 2026-09-04 使用者
        # 問「能不能吃 PPT/Excel」——一直都可以，只是那份清單掛在按鈕的
        # tooltip 上，不 hover 就不知道（同一天才因為 AI Analysis 的 ⓘ
        # 學過一次：hover 才看得到，對使用者而言等於沒有）。
        #
        # 但它**不能多佔任何垂直空間**：Upload 頁已經緊到多一行就會把下面
        # QDateEdit 裡的文字壓到一行都放不下（`tools/uitest_scale.py` 實測，
        # 加在說明那段會四個級距全 NG，另外拉一個 Faint 標籤放同一列則因為
        # 字級比 Overline 大、把整列撐高，縮放 1.5 時一樣 NG）。
        # 併進同一個 QLabel 就完全不增加高度。垂直是稀缺的那一軸（§6.7）。
        ref_head.addWidget(label("REFERENCE (OPTIONAL) · WORD / EXCEL / PPT / PDF / TXT",
                                 "Overline"))
        # 「參考資料只當佐證」收成 ⓘ（2026-10-14 使用者：說明文字太多）。以前刻意
        # 留在畫面上，是因為 hover 才看得到等於沒有；`InfoDot` 點一下也會出現。
        self.ref_hint = InfoDot(tr("文件只當佐證，經訪談確認才算數"))
        ref_head.addWidget(self.ref_hint, 0, Qt.AlignVCenter)
        ref_head.addStretch(1)
        self.btn_add_ref = QPushButton(tr("加入參考資料"))
        self.btn_add_ref.setObjectName("Pill")
        self.btn_add_ref.setToolTip(
            tr("SOP、表單、流程說明、需求單、email、URD，新舊都可以。支援 %s。\n"
               "加進來之後每一份要選「現況記載」還是「有人提出的需求」。\n"
               "掃描成圖片的 PDF 讀不到文字，請改附可複製文字的版本。")
            % "、".join(att.ACCEPT))
        self.btn_add_ref.clicked.connect(self._pick_refs)
        ref_head.addWidget(self.btn_add_ref)
        bl.addLayout(ref_head)

        # **支援格式要看得到，不要只寫在 tooltip 裡。** 2026-09-04 使用者
        # 問「能不能吃 PPT/Excel」——其實一直都可以，只是那份清單掛在按鈕的
        # tooltip 上，不 hover 就不知道。同一天才因為 AI Analysis 的 ⓘ
        # 學過一次：hover 才看得到，對使用者而言等於沒有。
        #
        # 這一段維持原本的長度。多一行就會壓垮下面的 QDateEdit（見上面的
        # 說明），完整副檔名清單與掃描件 PDF 的邊角情況都在按鈕的 tooltip；
        # 真的踩到掃描件時 `core/attachment.py` 本來就會明確報錯並告訴
        # 使用者該怎麼辦（§4.4），那才是它該出現的時機。

        self.ref_box = QVBoxLayout()
        self.ref_box.setSpacing(T.S2)
        bl.addLayout(self.ref_box)

        bl.addWidget(spacer(T.S2))
        bl.addWidget(hline())
        bl.addWidget(spacer(T.S1))

        # 資料夾名稱獨立一行：估算那一行已經有四段資訊，再塞就沒有人會讀。
        self.folder_hint = label("", "Faint")
        self.folder_hint.setWordWrap(True)
        # 詞表唯一看得到的地方就是估算那一行的「詞表 N 詞」，管理入口跟著放在它
        # 上面這一行。**不要跟估算放同一列**：估算是不換行的，英文版本來就只
        # 剩幾 px 餘裕，多一顆按鈕就被擠到放不下（uitest_scale 量過）。
        hint_row = QHBoxLayout()
        hint_row.setSpacing(T.S3)
        hint_row.addWidget(self.folder_hint, 1)
        self.btn_glossary = QPushButton(tr("管理詞表"))
        self.btn_glossary.setObjectName("Link")
        self.btn_glossary.setToolTip(tr("查看、新增或移除專有名詞校正規則"))
        self.btn_glossary.clicked.connect(self._open_glossary)
        hint_row.addWidget(self.btn_glossary)
        bl.addLayout(hint_row)

        # 按鈕灰掉時說出還差什麼。**獨立一行、可換行**：估算那一行不換行，
        # 英文版本來就只剩幾 px，塞進去會把按鈕擠出去（uitest_scale 量過）。
        self.need_hint = label("", "Body", wrap=True)
        self.need_hint.setStyleSheet("QLabel#Body { color:%s; font-size:%dpx; }" % (T.RED, T.FS_SM))
        self.need_hint.setVisible(False)
        bl.addWidget(self.need_hint)

        foot = QHBoxLayout()
        foot.setSpacing(T.S3)
        self.estimate = label(tr("尚未選擇逐字稿"), "Faint")
        foot.addWidget(self.estimate, 1)
        self.btn_start = QPushButton("Start Analysis")
        self.btn_start.setObjectName("Primary")
        self.btn_start.setEnabled(False)
        self.btn_start.clicked.connect(self._start)
        foot.addWidget(self.btn_start)
        bl.addLayout(foot)

        cl.addWidget(box)

        # **這層捲動區不能省。** 沒有它的話，使用者把字級調到「大」以上時，
        # 卡片需要的高度會超過視窗，而 Qt 在空間不足時會把子 widget 一路壓到
        # minimum 以下且**不拋任何錯誤** —— 實測 1440x900 視窗、縮放 1.3 時
        # QLineEdit 只剩 8px（一行字需要 26px），畫面上就是輸入框變成一條線、
        # 文字被切掉上下半截。tools/uitest_scale.py 就是為了守住這件事。
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(center)
        outer.addWidget(scroll)

    # ------------------------------------------------------------------
    @property
    def transcript(self):
        """主逐字稿（T1）。沒有任何逐字稿時回 None。

        保留這個名字是因為外面有好幾處在問「有沒有訪談」，而那個問題跟
        「有幾份」無關。要對每一份做事的地方用 `self.transcripts`。
        """
        return self.transcripts[0][0] if self.transcripts else None

    def _pick_transcripts(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("選擇逐字稿"), "", "Transcript (*.txt *.vtt *.docx *.doc)")
        for p in paths or []:
            self._load_file(p)

    def _load_file(self, path: str):
        if any(p == path for _d, p in self.transcripts):
            return
        try:
            # 這裡刻意不套用詞表：校正統一在 pipeline 的 Terms 步驟做，
            # 才能與 AI 提案的新詞一起經過守門與使用者確認。
            doc = tscript.parse_file(path, mask_pii=True)
        except Exception as e:                                  # noqa: BLE001
            self._show_file_error(os.path.basename(path), str(e))
            return
        if not doc.lines:
            self._show_file_error(os.path.basename(path),
                                  tr("檔案內容為空或無法解析"))
            return
        # 輪次預設沿用前一份。同一場會議拆成兩個檔是最常見的情況，
        # 讓它預設同一輪；真的是第二輪時使用者改一個下拉就好，而且那個
        # 下拉一直在畫面上，不會是一個藏起來的假設。
        doc.round_no = self.transcripts[-1][0].round_no if self.transcripts else 1
        self.transcripts.append((doc, path))
        if not self.path:
            self.path = path
        self.file_err.setVisible(False)
        self._rebuild_transcript_rows()
        self._update_estimate()
        if not self.in_title.text().strip():
            self.in_title.setText(os.path.splitext(os.path.basename(path))[0])
        # 預設「輸出語言 = 逐字稿語言」，這是多數情況；使用者要換再自己改
        idx = self.in_lang.findData(doc.language or lang.DEFAULT)
        if idx >= 0 and not self._lang_touched:
            self.in_lang.setCurrentIndex(idx)
        self._refresh()

    # -- 逐字稿清單 -----------------------------------------------------
    def _show_file_error(self, name: str, why: str):
        self.file_err.setText("%s：%s" % (name, why))
        self.file_err.setVisible(True)

    def _update_estimate(self):
        """預估要把**全部**逐字稿加起來。

        只算第一份的話，加了第二輪之後畫面上的「約 N 次呼叫 / N 分鐘」會
        原地不動 —— 而使用者正是靠那一行決定現在要不要按下去。
        """
        if not self.transcripts:
            self.estimate.setText(tr("尚未選擇逐字稿"))
            self.folder_hint.setText("")
            return
        ests = [tscript.estimate(d) for d, _p in self.transcripts]
        gl = Glossary.load(os.path.join(user_config_dir(), "glossary.json"),
                           resource_path("config", "glossary.json"))
        n_terms = sum(len(r.get("wrong", [])) for r in gl.rules)
        # 按下去之前就讓他知道會建立哪個資料夾。純說明、沒有控制項 ——
        # 位置的設定只有一個入口（Export 頁），這裡放第二個就是兩份真相。
        first = self.transcripts[0][1] if self.transcripts else ""
        if first:
            from core.project import safe_filename
            name = safe_filename(os.path.splitext(os.path.basename(first))[0])
            self.folder_hint.setText(tr("會建立資料夾：%s") % name)
        else:
            self.folder_hint.setText("")
        self.estimate.setText(
            tr("預估 %d 段　·　約 %d 次 AI 呼叫　·　%d–%d 分鐘　·　詞表 %d 詞")
            % (sum(e["chunks"] for e in ests),
               sum(e["calls"] for e in ests) + 1,
               sum(e["minutes_low"] for e in ests),
               sum(e["minutes_high"] for e in ests), n_terms))

    def _open_glossary(self):
        from .w_glossary import open_glossary
        if open_glossary(self):
            self._update_estimate()
            self._refresh()

    def _rebuild_transcript_rows(self):
        while self.tr_box.count():
            it = self.tr_box.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        for n, (doc, path) in enumerate(self.transcripts, 1):
            self._add_transcript_row(n, doc, path)
        # 有逐字稿之後就收起投放區、改用「再加一份」。投放區很高，
        # 留著會把整張卡片推長，而垂直是這一頁最緊的一軸（§6.7）。
        self.drop.setVisible(not self.transcripts)


    def _add_transcript_row(self, n: int, doc, path: str):
        row = QFrame()
        row.setObjectName("FileRow")
        row.setStyleSheet(
            "QFrame#FileRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#FileRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE_ALT, T.BORDER, T.R_INPUT))
        rl = QHBoxLayout(row)
        rl.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        rl.setSpacing(T.S3)

        est = tscript.estimate(doc)
        bits = [tr("%d 行") % est["lines"], tr("%d 字") % est["chars"],
                tr("%d 位發言者") % max(1, len(doc.speakers)),
                tr("語言：%s") % lang.label_of(doc.language)]
        if doc.masked:
            bits.append(tr("已遮罩個資 %d 處") % len(doc.mask_table))
        col = QVBoxLayout(); col.setSpacing(2)
        col.addWidget(label("T%d　%s" % (n, os.path.basename(path)), "Body"))
        m = label("　·　".join(bits), "Faint")
        m.setWordWrap(True)
        col.addWidget(m)
        rl.addLayout(col, 1)

        # **輪次要看得見，而且要改得動。** 它會印進匯出的文件裡，猜錯就是
        # 在文件上寫了一件不是事實的事（§11.1）。只有兩份以上時才顯示 ——
        # 單一逐字稿沒有「第幾輪」的問題，多一個下拉只是噪音。
        if len(self.transcripts) > 1:
            cb = QComboBox()
            for r in range(1, 6):
                cb.addItem(tr("第 %d 輪") % r, r)
            cb.setCurrentIndex(max(0, min(4, int(doc.round_no or 1) - 1)))
            cb.currentIndexChanged.connect(
                lambda _i, d=doc, c=cb: setattr(d, "round_no", c.currentData() or 1))
            cb.setToolTip(tr("這份逐字稿是第幾次訪談。只是標籤，"
                             "不影響完整度或任何判定。"))
            rl.addWidget(cb, 0, Qt.AlignTop)

        btn = QPushButton(tr("移除"))
        btn.setObjectName("Danger")
        btn.clicked.connect(lambda _c=False, p=path: self._remove_transcript(p))
        rl.addWidget(btn, 0, Qt.AlignTop)
        self.tr_box.addWidget(row)

    def _remove_transcript(self, path: str):
        self.transcripts = [(d, p) for d, p in self.transcripts if p != path]
        self.path = self.transcripts[0][1] if self.transcripts else ""
        self.file_err.setVisible(False)
        self._rebuild_transcript_rows()
        self._update_estimate()
        self._refresh()

    # -- 回填的追問表 ---------------------------------------------------
    def _pick_qa(self):
        pattern = " ".join("*%s" % e for e in qa.ACCEPT)
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("選擇回填的追問表"), "", "Q&A sheet (%s)" % pattern)
        for p in paths or []:
            self._add_qa(p)

    def _add_qa(self, path: str):
        if any(p == path for _s, p in self.qa_sheets):
            return
        sid = "Q%d" % (len(self.qa_sheets) + 1)
        try:
            # `field_map` 要靠上一輪的 URD 才算得出來，而 Upload 頁不一定
            # 拿得到那份專案檔。**拿不到也照樣讀** —— 編號仍然在每一行的
            # 文字裡，追溯不受影響，只是少了本地的落點對照（見 core/qa.py）。
            sheet = qa.parse_file(path, sid, mask_pii=True,
                                  field_map=self._qa_field_map())
        except Exception as e:                                  # noqa: BLE001
            self._show_file_error(os.path.basename(path), str(e))
            return
        if not sheet.answered:
            # 一題都沒填就收下的話，使用者會以為它有作用。空白的追問表
            # 不會產生任何佐證，照實說比安靜收下有用。
            self._show_file_error(
                os.path.basename(path),
                tr("這份追問表裡沒有任何答案。請先把「答案」欄填好再加進來。"))
            return
        self.qa_sheets.append((sheet, path))
        self.file_err.setVisible(False)
        self._rebuild_qa_rows()
        self._refresh()

    def _qa_field_map(self) -> dict:
        doc = getattr(self, "prev_doc", None)
        if doc is None:
            return {}
        try:
            return qa.field_map_of(doc)
        except Exception:                                       # noqa: BLE001
            return {}

    def _rebuild_qa_rows(self):
        while self.qa_box.count():
            it = self.qa_box.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        for sheet, path in self.qa_sheets:
            row = QFrame()
            row.setObjectName("FileRow")
            row.setStyleSheet(
                "QFrame#FileRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
                "QFrame#FileRow QLabel { background: transparent; border: none; }"
                % (T.SURFACE_ALT, T.BORDER, T.R_INPUT))
            rl = QHBoxLayout(row)
            rl.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
            rl.setSpacing(T.S3)
            col = QVBoxLayout(); col.setSpacing(2)
            col.addWidget(label("%s　追問表　%s"
                                % (sheet.source_id, sheet.filename), "Body"))
            bits = [sheet.summary()]
            n_extra = sum(1 for i in sheet.unnumbered if i.answer.strip())
            if n_extra:
                # 填表的人自己在表格裡加的列：講出來，使用者才知道它們沒被丟掉。
                bits.append(tr("其中 %d 題是填表的人自己加的，答案一樣會讀進來") % n_extra)
            if sheet.doc is not None and sheet.doc.mask_table:
                bits.append(tr("已遮罩個資 %d 處") % len(sheet.doc.mask_table))
            m = label("　·　".join(bits), "Faint")
            m.setWordWrap(True)
            col.addWidget(m)
            rl.addLayout(col, 1)
            btn = QPushButton(tr("移除"))
            btn.setObjectName("Danger")
            btn.clicked.connect(lambda _c=False, p=path: self._remove_qa(p))
            rl.addWidget(btn, 0, Qt.AlignTop)
            self.qa_box.addWidget(row)

    def _remove_qa(self, path: str):
        self.qa_sheets = [(s, p) for s, p in self.qa_sheets if p != path]
        # 移除後重新編號，否則 Q1、Q3 這種跳號會讓行號與佐證對不起來
        # （參考資料那邊踩過同一件事）。
        for n, (s, _p) in enumerate(self.qa_sheets, 1):
            sid = "Q%d" % n
            for ln in s.doc.lines:
                ln.ref = "%s-%s" % (sid, ln.ref.split("-", 1)[-1])
            s.doc.source_id = s.source_id = sid
        self.file_err.setVisible(False)
        self._rebuild_qa_rows()
        self._refresh()

    # -- 參考附件 -------------------------------------------------------
    def _pick_refs(self):
        pattern = " ".join("*%s" % e for e in att.ACCEPT)
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("選擇參考資料"), "", "Reference (%s)" % pattern)
        for p in paths or []:
            self._add_ref(p)

    def _add_ref(self, path: str):
        if any(getattr(i, "path", "") == path for _d, i in self.attachments):
            return
        sid = "D%d" % (len(self.attachments) + 1)
        try:
            doc, info = att.parse_file(path, sid, mask_pii=True)
        except Exception as e:                                  # noqa: BLE001
            self._add_ref_row(os.path.basename(path), str(e), error=True)
            return
        info.path = path
        self.attachments.append((doc, info))
        bits = [info.summary()]
        if info.masked_columns:
            bits.append(tr("整欄遮罩：%s") % "、".join(info.masked_columns))
        self._add_ref_row(info.filename, "　·　".join(bits), sid=sid)
        self._refresh()

    def _add_ref_row(self, name: str, meta: str, error: bool = False, sid: str = ""):
        row = QFrame()
        row.setObjectName("RefRow")
        row.setStyleSheet(
            "QFrame#RefRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#RefRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE_ALT, T.RED if error else T.BORDER, T.R_INPUT))
        rl = QHBoxLayout(row)
        rl.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        rl.setSpacing(T.S3)
        col = QVBoxLayout(); col.setSpacing(2)
        title = label(("%s　%s" % (sid, name)) if sid else name, "Body")
        col.addWidget(title)
        m = label(meta, "Faint")
        m.setWordWrap(True)
        col.addWidget(m)
        rl.addLayout(col, 1)
        # **這份文件講的是「現況」還是「有人提出的需求」？**
        #
        # §11.5 那條「文件不得產出痛點與需求」的論證用的是 SOP 的語意，
        # 對 SOP / 欄位清單 / 法規成立，對一封寫著「我希望能線上訂會議室」
        # 的 email 完全不成立。分不出來的話，模型正確擷取到的需求會被
        # `_strip_doc_wants()` 靜默刪掉 —— 使用者永遠不會知道。
        #
        # 判斷這件事的人只能是使用者：他知道那個檔案是誰寫的、為什麼寫。
        # **預設「現況記載」**（安全的那個），要放寬是他自己按的。
        if sid and not error:
            kind_cb = QComboBox()
            kind_cb.addItem(tr("現況記載"), SRC_KIND_DOCUMENT)
            kind_cb.addItem(tr("有人提出的需求"), SRC_KIND_REQDOC)
            kind_cb.setToolTip(
                tr("現況記載：SOP、欄位清單、法規 —— 只當佐證，不會產生需求，\n"
                   "　　　　　欄位會標「未經訪談確認」。\n"
                   "有人提出的需求：需求單、email、URD、提需求的簡報 ——\n"
                   "　　　　　裡面寫的痛點與期望會照實擷取，算訪談級佐證。"))
            kind_cb.setFixedWidth(T.sp(132))
            kind_cb.currentIndexChanged.connect(
                lambda _i, s=sid, c=kind_cb: self._set_ref_kind(s, c.currentData()))
            rl.addWidget(kind_cb, 0, Qt.AlignTop)
        btn = QPushButton(tr("移除"))
        btn.setObjectName("Danger")
        btn.clicked.connect(lambda: self._remove_ref(row, name))
        rl.addWidget(btn, 0, Qt.AlignTop)
        self.ref_box.addWidget(row)

    def _set_ref_kind(self, sid: str, kind: str):
        """就地改掉那一份附件的種類。**在進 pipeline 之前**，所以安全。"""
        for doc, _info in self.attachments:
            if doc.source_id == sid:
                doc.kind = kind or SRC_KIND_DOCUMENT
                break
        self._refresh()

    def _remove_ref(self, row, name: str):
        self.attachments = [(d, i) for d, i in self.attachments if i.filename != name]
        row.setParent(None)
        # 移除後重新編號，否則 D1、D3 這種跳號會讓 log 與佐證對不起來。
        for n, (d, i) in enumerate(self.attachments, 1):
            sid = "D%d" % n
            for ln in d.lines:
                ln.ref = "%s-%s" % (sid, ln.ref.split("-", 1)[-1])
            d.source_id = i.source_id = sid
        self._rebuild_ref_rows()
        self._refresh()

    def _rebuild_ref_rows(self):
        while self.ref_box.count():
            it = self.ref_box.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        for d, i in self.attachments:
            bits = [i.summary()]
            if i.masked_columns:
                bits.append(tr("整欄遮罩：%s") % "、".join(i.masked_columns))
            self._add_ref_row(i.filename, "　·　".join(bits), sid=i.source_id)

    def _clear_file(self):
        self.transcripts = []
        self.qa_sheets = []
        self.path = ""
        self.file_err.setVisible(False)
        self._rebuild_transcript_rows()
        self._rebuild_qa_rows()
        self._update_estimate()
        self._refresh()

    def missing_items(self) -> list:
        """開始分析之前還缺什麼。按鈕的可按與否、提示文字、紅框都從這裡來。"""
        out = []
        if not self.in_name.text().strip():
            out.append(tr("填寫 Requestor Name"))
        if not (self.transcripts or self.qa_sheets or self.attachments):
            out.append(tr("加入至少一份逐字稿、追問表或參考資料"))
        return out

    def _refresh(self):
        has_input = bool(self.transcripts) or bool(self.qa_sheets) or bool(self.attachments)
        missing = self.missing_items()
        self.btn_start.setEnabled(not missing)
        need = tr("開始分析之前還需要：%s") % tr("、").join(missing) if missing else ""
        self.need_hint.setText(need)
        self.need_hint.setVisible(bool(missing))
        # 灰掉的按鈕照樣顯示 tooltip，滑過去就知道為什麼按不下去。
        self.btn_start.setToolTip(need)
        # 名字的紅框只在「已經放了檔案、卻還沒填名字」時出現：
        # 剛打開頁面就整片紅，看起來像是出錯了，而那時候使用者什麼都還沒做。
        want_red = has_input and not self.in_name.text().strip()
        if bool(self.in_name.property("missing")) != want_red:
            self.in_name.setProperty("missing", want_red)
            self.in_name.style().unpolish(self.in_name)
            self.in_name.style().polish(self.in_name)
        if not self.transcripts and self.qa_sheets:
            # 只有追問表也跑得起來（第二輪常常就是這樣：不再開會，
            # 把問題 email 出去請對方書面回覆）。**這不是降級** ——
            # 答案是人回答的，算訪談級佐證。但要講清楚它是追問表。
            self.btn_start.setText("Start Analysis")
            self.estimate.setText(
                tr("沒有逐字稿，人的說法來自回填的追問表（%d 題有答案）。"
                   "算訪談級佐證，匯出時會標明來源是追問表。")
                % sum(len(s.answered) for s, _p in self.qa_sheets))
        elif self.transcript is None and self.attachments:
            # 只有文件的時候**一定要先講清楚產出是什麼**，不能讓人按下去
            # 才發現拿到的不是 URD。這就是 §11.6 的「宣稱強度跟著輸入變」。
            self.btn_start.setText(tr("產生 URD 草稿"))
            self.estimate.setText(
                tr("沒有訪談逐字稿：產出會是「URD 草稿 ＋ 訪談大綱」，"
                   "所有欄位標示「未經訪談確認」且不計入完整度。"))
        else:
            self.btn_start.setText("Start Analysis")

    def _start(self):
        meta = Meta(
            title=self.in_title.text().strip() or "Untitled URD",
            requestor_name=self.in_name.text().strip(),
            department=self.in_dept.text().strip(),
            date=self.in_date.date().toString("yyyy-MM-dd"),
            # 多份就全部列出來。匯出的「Source Transcript」是這份文件的出處，
            # 只印第一份等於少講了一半。
            transcript_file="、".join(os.path.basename(p)
                                      for _d, p in self.transcripts),
            output_lang=self.in_lang.currentData() or lang.DEFAULT,
            source_lang=self.transcript.language if self.transcript else "",
        )
        self.start_requested.emit(meta, [d for d, _p in self.transcripts],
                                  [d for d, _i in self.attachments],
                                  [s.doc for s, _p in self.qa_sheets],
                                  self.chk_intake.isChecked())
