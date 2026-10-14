"""AI Analysis — AI 審查與修正工作台。

這一頁上的每一樣東西都是**對這份 URD 的判斷**，不是 URD 的內容本身 ——
那就是它與 URD 分頁的分界，也是 Solution Preview 落在這裡而不是自己開一個
分頁的理由（2026-09-21）。URD 分頁的每一格都能點回某個人講過的某一句話；
這一頁沒有一樣東西可以。給 Solution Preview 一個獨立分頁，等於讓一段沒有
佐證的 AI 推測跟 URD 平起平坐，而分頁列本來就是整個 UI 最擠的一列（§6.7）。

## 從「報告」到「工作台」（2026-10-14 第二輪 UI/UX 建議）

使用者在這一頁要完成的是五件事：**看結論 → 找問題 → 跳去修 → 產生追問 →
參考解法**。所以：

* 頁首是**流程導覽**（① 審查總覽 ② 優先修正 ③ 追問清單 ④ 可能解法），固定在
  捲動區外面，目前那一步實心主色。它不是 sticky 的模擬 —— Qt 沒有 sticky，
  自己算位置的版本在縮放與捲軸出現時都會抖。
* 第 1 節第一個東西是**狀態橫幅**（這份草稿現在能不能交出去），最後一個是
  **建議下一步**（三步，各一顆按鈕）。分數在中間，詳細評分依據收在 ⓘ 裡。
* 長文字一律**先給摘要**（`common.Expandable`）：原因、影響、評語、解法都是
  兩行加「展開」。**題目本身不截斷** —— 那是要拿去問人的那一句。
* 修正卡片的主要動作「跳至欄位」是外框按鈕，「複製建議」是文字按鈕。
* 追問清單是 checklist：每一題「未問／已問」，「標記已問」是手動的。
  **「已回答／已放入 URD」不是手動的**，只從回填的追問表本地算（2026-10-14
  使用者選擇，不做第二份真相），而且它們掛在**回填的那一份表的題目上**，
  不是這一輪的題目上 —— 這一輪的題目是在答案被吸收之後重新產生的，硬把舊
  答案對到新題目上，會讓一題沒人問過的題目顯示「已回答」。
* 寬度：整頁 `ANALYSIS_MAX`（1200），第 2–4 節的卡片 `CARD_MAX`（1040），
  卡片裡的段落仍封頂在 `READ_MAX`（行寬是閱讀，卡片寬是版面）。

**第 3 節的標題是「下次訪談追問清單」，匯出的檔案仍然叫「追問表」。**
2026-09-14 的規則是「畫面與檔案連名字都要一樣」—— 當時的問題是使用者不
知道兩者是同一份。現在節標題講任務、按鈕寫「匯出追問表」，連結沒有斷
（舊標題 `追問表 · NEXT INTERVIEW` 這種中英混排的寫法已經在 2026-09-22 拿掉）。

三件事在這裡刻意做得和別的分頁不一樣，都是為了同一個理由：
**畫面上不能讓「本地算的」和「AI 評的」看起來一樣可信。**

1. Coverage 標「本地計算」，其餘三項標「AI 評估」並附上幾則建議在解釋它。
2. 沒有訪談逐字稿時**整張評分卡片收起來**。「訪談品質 0 分」與「本次沒有
   訪談」是兩件事，前者是誤導（§11.6）。
3. 追問清單與 `export/docx_writer.write_qa_sheet()` 是同一個結構：
   一、本地算出的必問缺口；二、AI 建議追問。舊版只顯示第二層，使用者在
   畫面上看到 6 題、按匯出卻拿到 27 項。
"""

from __future__ import annotations

from typing import List, Optional

from core import i18n
from core.i18n import tr
from PyQt5.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout,
                             QLabel, QPushButton, QScrollArea, QStyle, QVBoxLayout, QWidget)

from core.schema import (FIELD_SPEC_BY_KEY, LOCAL_SUBSCORES, QUALITY_SUBSCORES,
                         SECTION_BY_KEY, URDDocument)
from export.render import outline_gaps
from . import theme as T
from .widgets.common import (EmptyState, Expandable, MiniBar, NumberBadge, Pill, ScoreRing,
                             StatusIcon, card, hline, body_text, label, link_button,
                             number_qicon, reading_column, spacer, toast)

# 「優先處理的缺口」最多列幾則。三則是一眼看得完的量；全部列出來就變成第 2 節
# 的重複，使用者分不出兩區的差別。
TOP_ISSUES = 3
SEV_ORDER = {"high": 0, "medium": 1, "low": 2}

SUBSCORE_TITLE = {k: t for k, t, _d in QUALITY_SUBSCORES}


def nav_items():
    """頁內導覽：(節的 key, 導覽上的短名)。順序就是使用者做事的順序。
    **函式不是常數**：`tr()` 在模組層級會在 import 當下凍結成中文（CLAUDE.md）。"""
    return (("overview", tr("審查總覽")), ("fixes", tr("優先修正")),
            ("questions", tr("追問清單")), ("solution", tr("可能解法")))


def _subscore_zh(key: str) -> str:
    """子項的中文名稱。四個英文抽象名詞（Specificity／Quantification…）
    HR 讀不出它在評什麼（2026-10-14 UI/UX 專家建議）。"""
    return {"coverage": tr("欄位完整度"), "specificity": tr("描述明確度"),
            "quantification": tr("KPI 量化程度"),
            "to_be_clarity": tr("目標流程清楚度")}.get(key, "")


def _subscore_name(key: str, both: bool = True) -> str:
    """中文介面：「欄位完整度 Coverage」（`both=False` 時只有中文）；
    其他語系：英文原名。與 Intake 分頁的欄名同一個做法（`tab_intake._title`）。"""
    en = SUBSCORE_TITLE.get(key, key)
    zh = _subscore_zh(key)
    if not i18n.current().startswith("zh") or not zh:
        return en
    return "%s %s" % (zh, en) if both else zh


def status_line(total: int, sugs) -> str:
    """狀態橫幅那一句：**這份草稿現在能不能交出去。**

    本地從分數與建議的嚴重度推出來，不問 AI —— 同一份結果每次都說同一句話。
    數字講「幾項」而不是「幾分」：使用者要的是「我還要做多少事」。
    """
    n_high = sum(1 for s in sugs if s.severity == "high")
    n_all = len(sugs)
    if n_high:
        return tr("建議先補齊 %d 項 High 問題，再提交 URD。") % n_high
    if total >= SCORE_GOOD:
        if n_all:
            return tr("可作為 URD 草稿，但建議補強 %d 項內容。") % n_all
        return tr("可作為 URD 草稿。")
    return tr("還不夠完整，建議補強 %d 項內容後再提交。") % n_all


def status_kind(total: int, sugs) -> str:
    """橫幅的顏色：high（紅）／warn（琥珀）／ok（綠）。跟 `status_line` 同一套判斷。"""
    if any(s.severity == "high" for s in sugs):
        return "high"
    return "ok" if total >= SCORE_GOOD else "warn"


def question_key(kind: str, a: str, b: str = "") -> str:
    """追問清單一題的鍵，「已問」的標記靠它存進專案檔（`Project.asked`）。
    必問題目用「章節｜欄位」，AI 題目用題目文字 —— 兩者都在這一次執行裡固定。"""
    return "%s:%s|%s" % (kind, a, b)


# 每一項到底在評什麼、扣分的依據是什麼。點 ⓘ 就地展開。
# 寫得比 QUALITY_SUBSCORES 的一句話 desc 更具體：使用者要拿這份評分去
# 決定「下一場訪談要補問什麼」，含糊的定義幫不了他。
SUBSCORE_HELP = {
    "coverage":
        "六大 Section 的必填欄位有多少比例拿到了訪談佐證。\n\n"
        "· 每個 Section 等權平均，不是所有欄位加總 ——\n"
        "  否則需求條數會壓過其他 Section。\n"
        "· 只有參考文件佐證的欄位不算填好，那是現行規定，\n"
        "  不代表有人提出過這個需求。\n"
        "· 由程式本地計算，同一份輸入跑幾次都一樣。",
    "specificity":
        "受訪者的回答是否具體到可以據以設計。\n\n"
        "扣分的情況：只講「希望比較方便」而沒有講清楚是哪一步、\n"
        "誰做、什麼情況下發生；或整條需求是 AI 從上下文推導的\n"
        "（標 Inferred）而不是受訪者說過的。",
    "quantification":
        "有沒有問到頻率、人數、工時、金額這類可以驗證的數字。\n\n"
        "扣分的情況：講「很花時間」但沒有講幾分鐘、\n"
        "講「常常出錯」但沒有講一個月幾次。\n"
        "沒有數字，之後就無法證明這個系統到底有沒有改善。",
    "to_be_clarity":
        "期望的結果是否明確到可以驗收。\n\n"
        "扣分的情況：只說「希望系統化」而沒有說系統化之後\n"
        "誰在什麼時候看到什麼；或驗收條件寫成\n"
        "「操作順暢」這種無法判斷真假的句子。",
}

# 低於這個分數就該有一則建議解釋它。與 ai/engine.py 的 SCORE_GOOD 同一個值：
# engine 在那裡 log warn，這裡在畫面上呈現，兩邊不一致會出現
# 「顯示 0 項扣分、log 卻說沒有解釋」這種對不上的狀況。
SCORE_GOOD = 80


def _head(text: str) -> QLabel:
    """節標題。**這一頁的每一個 section 都走這裡。**

    2026-09-22 使用者回報：這一頁的標題「大小／語言／字形／粗度不統一」。
    當時有三種寫法並存 —— `INTERVIEW QUALITY`（Overline、純英文）、
    `追問表 · NEXT INTERVIEW`（Overline、中英混排，中文在字距加寬的樣式裡
    看起來比英文小一號）、`本次沒有訪談逐字稿`（Overline、純中文）。
    現在一律是 `H3`、跟著介面語系走。第二層走 `_sub_header()`、第三層走
    `_caption()`，字重全部是 600 —— 層級靠字級分，不靠粗細。
    """
    lb = label(text, "H3")
    lb.setWordWrap(True)
    return lb


def _caption(text: str) -> QLabel:
    """第三層：卡片裡一段內容上方的小標（「問題說明」「可能影響」）。"""
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_XS, T.TEXT_2))
    return lb


class _CappedBody(QLabel):
    """有行寬上限的內文。**高度要用「上限之後的寬度」量。**

    Qt 的 layout 問 `heightForWidth(w)` 時給的是整欄的寬度，不管這個 widget
    自己的 maximumWidth —— 於是 1000px 寬算出兩行、實際只有 760px 寬要
    四行，下半截就被裁掉（uitest_readability 第一次跑就抓到）。
    """

    def heightForWidth(self, w: int) -> int:
        return super().heightForWidth(min(w, self.maximumWidth()))


def _read(text: str) -> QLabel:
    """長段落：真行距＋**行寬上限**。卡片可以寬到 1040，段落不行 ——
    直接攤滿的話一行有六十幾個字（2026-10-14 UI/UX 審查）。"""
    from .widgets.common import rich_body
    lb = _CappedBody()
    lb.setObjectName("Body")
    lb.setTextFormat(Qt.RichText)
    lb.setWordWrap(True)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    lb.setMaximumWidth(T.READ_MAX)
    lb.setText(rich_body(text))
    return lb


def _summary(text: str, lines: int = 2) -> Expandable:
    """長文字的摘要版：前幾行＋「展開」。全文走 `_read`（真行距、行寬上限）。"""
    return Expandable(text, lines, full_factory=_read, max_width=T.READ_MAX)


def _target_name(section: str, field: str) -> str:
    """建議指向的地方，講成使用者看得懂的名字（欄位名優先，其次章節名）。"""
    spec = FIELD_SPEC_BY_KEY.get(str(field or "").strip())
    if spec is not None:
        return spec.label
    return _section_title(section) if section else ""


def _section_title(key: str) -> str:
    """AI 有時回 section key（background / req_detail），有時回正式標題。
    一律轉成使用者看得懂的英文章節名，對不上就原樣顯示。"""
    spec = SECTION_BY_KEY.get(str(key or "").strip())
    return spec.title if spec else str(key or "General")


def _framed(name: str, bg: str = "", border: str = "", radius: int = 0) -> QFrame:
    """一個有底色／框線的容器。樣式表**一律帶選擇器**：不帶的話會蓋掉裡面
    按鈕的底色（`theme.primary_button_qss()` 的說明）。"""
    f = QFrame()
    f.setObjectName(name)
    f.setStyleSheet(
        "QFrame#%s { background:%s; border:%s; border-radius:%dpx; }"
        "QFrame#%s QLabel { background: transparent; border: none; }"
        % (name, bg or T.SURFACE, ("1px solid %s" % border) if border else "none",
           radius or T.R_CARD, name))
    return f


class _QuestionRow(QFrame):
    """追問清單的一題：狀態圖示｜題目＋補充｜狀態｜複製、標記已問。

    **標記已問時就地改這一列，不重建清單**：按鈕是在自己的 clicked 裡被按的，
    重建會把它砍掉（鐵則 14）。
    """

    def __init__(self, key: str, question: str, notes: List[str], pills, asked: bool,
                 on_toggle, on_copy):
        super().__init__()
        self.key = key
        self.question = question
        self.setObjectName("QRow")
        self.setStyleSheet(
            "QFrame#QRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#QRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_INPUT))
        l = QHBoxLayout(self)
        l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        l.setSpacing(T.S3)
        # **題目是問號，不是勾選框。** 以前這裡是一個預設打勾、按了也沒有
        # 任何作用的 QCheckBox（2026-10-14 UI/UX 審查）。已問之後換成勾。
        self.icon = StatusIcon("question")
        l.addWidget(self.icon, 0, Qt.AlignTop)
        col = QVBoxLayout(); col.setSpacing(2)
        if pills:
            pr = QHBoxLayout(); pr.setSpacing(T.S1)
            for p in pills:
                pr.addWidget(p)
            pr.addStretch(1)
            col.addLayout(pr)
        q = QLabel(question); q.setWordWrap(True)
        q.setTextInteractionFlags(Qt.TextSelectableByMouse)
        q.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_MD))
        col.addWidget(q)
        for n in notes:
            if not n:
                continue
            r = QLabel(n); r.setWordWrap(True)
            r.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
            col.addWidget(r)
        l.addLayout(col, 1)
        side = QVBoxLayout(); side.setSpacing(T.S1)
        self.pill_holder = QHBoxLayout()
        side.addLayout(self.pill_holder)
        acts = QHBoxLayout(); acts.setSpacing(0)
        cp = link_button(tr("複製問題"))
        cp.clicked.connect(lambda _c=False: on_copy(question, cp))
        acts.addWidget(cp)
        self.btn_ask = link_button("")
        self.btn_ask.clicked.connect(lambda _c=False: on_toggle(self))
        acts.addWidget(self.btn_ask)
        side.addLayout(acts)
        side.addStretch(1)
        l.addLayout(side, 0)
        self._pill = None
        self.set_asked(asked)

    def set_asked(self, asked: bool):
        self.asked = asked
        self.icon.set_kind("done" if asked else "question",
                           T.PRIMARY if asked else "")
        if self._pill is not None:
            self.pill_holder.removeWidget(self._pill)
            self._pill.setParent(None)
        self._pill = (Pill(tr("已問"), T.PRIMARY, T.PRIMARY_SOFT) if asked
                      else Pill(tr("未問"), T.TEXT_2, T.GREY_SOFT, bold=False))
        self.pill_holder.addWidget(self._pill, 0, Qt.AlignRight)
        # 按鈕文字寫按下去會發生什麼（§6.5a）。
        self.btn_ask.setText(tr("取消已問") if asked else tr("標記已問"))


class AnalysisTab(QWidget):
    jump_requested = pyqtSignal(str, str)      # section_key, field_key
    export_strategy = pyqtSignal()
    # 「已問」的標記變了（工作台把專案標成有未存的變更）。
    asked_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[URDDocument] = None
        self.docs = {}
        self.bars = {}
        self._sections = []          # [(key, wrap)]，頁內導覽依這個順序
        self._nav = {}               # key -> QPushButton
        self._first_fix = None       # 「從第一個問題開始修正」要跳去的建議
        self._asked: List[str] = []  # 跟 Project.asked 是同一個 list（就地改）
        self._rows: List[_QuestionRow] = []
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 永遠保留捲軸軌道：導覽列在捲動區外面，要跟裡面的欄切齊，
        # 捲軸時有時無的話兩者會差半個捲軸寬（§6.9 同一個坑）。
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.scroll = scroll
        outer.addWidget(self._build_nav())
        holder, self.column, lay = reading_column(T.ANALYSIS_MAX)
        self._holder = holder

        # ---- 頁首 ----
        lay.addWidget(label(tr("AI 審查與修正建議"), "H2"))
        self.lb_intro = label("", "Muted")
        self.lb_intro.setWordWrap(True)
        lay.addWidget(self.lb_intro)

        # ======== 1. AI 審查總覽 ========
        _w, sl0, _sub = self._section(
            lay, "overview", tr("1. AI 審查總覽"),
            tr("快速查看目前 URD 草稿的完整度、明確性、KPI 量化程度與 To-Be 流程清楚度。"))

        # 狀態橫幅：一句話結論。顏色跟著結論走（紅／琥珀／綠）。
        self.banner = _framed("Banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(T.S4, T.S3, T.S4, T.S3)
        bl.setSpacing(T.S3)
        self.banner_icon = StatusIcon("warn", size=T.sp(22))
        bl.addWidget(self.banner_icon, 0, Qt.AlignVCenter)
        bcol = QVBoxLayout(); bcol.setSpacing(2)
        self.lb_status = QLabel("")
        self.lb_status.setWordWrap(True)
        bcol.addWidget(self.lb_status)
        self.lb_status_sub = QLabel("")
        self.lb_status_sub.setWordWrap(True)
        bcol.addWidget(self.lb_status_sub)
        bl.addLayout(bcol, 1)
        sl0.addWidget(self.banner)

        # 沒有訪談時的替代卡片
        self.no_iv, nl = card(padding=T.S5, spacing=T.S2)
        nl.addWidget(_head(tr("本次沒有訪談逐字稿")))
        nl.addWidget(body_text(tr(
            "只有參考文件時，沒有訪談品質可評。\n"
            "下方的追問清單才是這次可以帶去用的東西：拿它去訪談，再回來重跑。")))
        self.no_iv.setVisible(False)
        sl0.addWidget(self.no_iv)

        # 分數：只有分數、一句短描述與「誰算的」；評分依據在 ⓘ 裡就地展開。
        self.score_card, sl = card(padding=T.S5, spacing=T.S4)
        row = QHBoxLayout(); row.setSpacing(T.S6)
        left = QVBoxLayout(); left.setSpacing(T.S2)
        left.setAlignment(Qt.AlignTop)
        self.ring = ScoreRing(T.sp(112), T.sp(10))
        left.addWidget(self.ring, 0, Qt.AlignLeft)
        cap = label(tr("總分"), "Faint")
        cap.setFixedWidth(T.sp(112))
        cap.setAlignment(Qt.AlignCenter)
        left.addWidget(cap, 0, Qt.AlignLeft)
        row.addLayout(left, 0)
        grid = QGridLayout(); grid.setHorizontalSpacing(T.S5); grid.setVerticalSpacing(T.S3)
        for i, (key, title, desc) in enumerate(QUALITY_SUBSCORES):
            # 子項說明與 ⓘ 的內容都是介面文字，跟著介面語系走。**ⓘ 尤其不能漏**
            # —— 它是四個裸數字唯一的解釋（2026-09-17 回報）。
            bar = MiniBar(_subscore_name(key), tr(desc))
            bar.set_help(tr(SUBSCORE_HELP.get(key, desc)))
            self.bars[key] = bar
            grid.addWidget(bar, i // 2, i % 2)
        grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)
        row.addLayout(grid, 1)
        sl.addLayout(row)
        sl.addWidget(hline())
        sl.addWidget(_caption(tr("AI 結論摘要")))
        self.summary_holder = QVBoxLayout()
        sl.addLayout(self.summary_holder)
        self.lb_summary = _read("")       # 給測試與舊呼叫端；畫面上的是摘要版
        self.lb_summary.setVisible(False)
        sl.addWidget(self.lb_summary)
        sl0.addWidget(self.score_card)

        # ---- 建議下一步 ----
        # **這一頁要回答的是「接下來做什麼」**。三步各一顆按鈕，一頁只有一顆
        # Primary（第 1 步）。**沒有「匯出 AI 分析」**：沒有這種匯出格式。
        self.next_card, nc = card(padding=T.S4, spacing=T.S3)
        nc.addWidget(_caption(tr("建議下一步")))

        self.btn_fix_first = QPushButton(tr("從第一個問題開始修正"))
        self.btn_fix_first.setObjectName("Primary")
        self.btn_fix_first.clicked.connect(self._jump_first)
        self.issues_wrap = QWidget()
        il = QVBoxLayout(self.issues_wrap)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(T.S1)
        self.issues_holder = QVBoxLayout()
        self.issues_holder.setSpacing(T.S1)
        il.addLayout(self.issues_holder)
        self.step1, self.lb_step1, self.badge1 = self._step(
            nc, 1, self.issues_wrap, self.btn_fix_first)

        self.btn_next_outline = QPushButton(tr("產生追問表"))
        self.btn_next_outline.setObjectName("Secondary")
        self.btn_next_outline.setToolTip(
            tr("把第 3 節的追問清單匯出成一份可以帶去訪談、填完再丟回來的表格"))
        self.btn_next_outline.clicked.connect(self.export_strategy.emit)
        self.lb_step2_sub = label("", "Faint")
        self.lb_step2_sub.setWordWrap(True)
        self.step2, self.lb_step2, self.badge2 = self._step(
            nc, 2, self.lb_step2_sub, self.btn_next_outline)
        self.lb_step2.setText(tr("產生追問清單，帶去下次訪談"))

        self.btn_see_sol = link_button(tr("查看可能解法"))
        self.btn_see_sol.clicked.connect(lambda: self.scroll_to("solution"))
        sub3 = label(tr("AI 推測的實作方向，跟 IT／HRDS 討論之前先看一眼。"), "Faint")
        sub3.setWordWrap(True)
        self.step3, self.lb_step3, self.badge3 = self._step(nc, 3, sub3, self.btn_see_sol)
        self.lb_step3.setText(tr("確認可能解法"))
        sl0.addWidget(self.next_card)

        # ======== 2. URD 優先修正項目 ========
        _w, sl2, _sub = self._section(
            lay, "fixes", tr("2. URD 優先修正項目"),
            tr("以下項目會影響需求可驗收性與後續開發估算，建議先補齊 High / Medium 問題。"),
            narrow=True)
        self.sug_holder = QVBoxLayout()
        self.sug_holder.setSpacing(T.S3)
        sl2.addLayout(self.sug_holder)

        # ======== 3. 下次訪談追問清單 ========
        # 標題講任務，按鈕講檔案：匯出的那一份叫「追問表」（見檔頭說明）。
        btn = QPushButton(tr("匯出追問表"))
        btn.setObjectName("Secondary")
        btn.setToolTip(tr("匯出成可以帶去訪談、填完再丟回 Upload 的追問表"))
        btn.clicked.connect(self.export_strategy.emit)
        _w, sl3, self.lb_outline_sub = self._section(
            lay, "questions", tr("3. 下次訪談追問清單"), "", right=btn, narrow=True)
        self.outline_holder = QVBoxLayout()
        self.outline_holder.setSpacing(T.S2)
        sl3.addLayout(self.outline_holder)

        # ======== 4. 可能解法與交付建議 ========
        # **整段隱藏，不是顯示一個空狀態。** 舊專案檔沒有這一段 —— 給他一句
        # 「本次未產出」只會讓他以為東西壞了。導覽列與下一步的那一顆也一起藏。
        tag = Pill(tr("AI 推測"), "#FFFFFF", T.TEXT_2)
        tag.setToolTip(tr("訪談裡沒有人講過，也無法點回逐字稿"))
        self.sol_wrap, sol_lay, _sub = self._section(
            lay, "solution", tr("4. 可能解法與交付建議"), "", right=tag, narrow=True)
        # **警語放在內容之前，不是之後。** 這一段最大的風險是使用者拿著
        # 「AI 說要用 X」去跟 IT 講，而那件事在他讀完內容的當下就已經形成了。
        note = _framed("SolNote", T.GREY_SOFT, "", T.R_INPUT)
        nl2 = QHBoxLayout(note)
        nl2.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        nl2.setSpacing(T.S2)
        nl2.addWidget(StatusIcon("warn", T.TEXT_2, size=T.sp(18)), 0, Qt.AlignTop)
        ncol = QVBoxLayout(); ncol.setSpacing(2)
        self.lb_sol_sub = QLabel(tr(
            "以下為 AI 根據 URD 推測的可能實作方式，僅供討論參考，不會自動寫入正式 URD。"))
        self.lb_sol_sub.setWordWrap(True)
        self.lb_sol_sub.setStyleSheet("color:%s; font-size:%dpx; font-weight:600;"
                                      % (T.TEXT, T.FS_SM))
        ncol.addWidget(self.lb_sol_sub)
        tail = QLabel(tr("訪談裡沒有人講過，也無法點回逐字稿 —— "
                         "請當成和 IT／HRDS 討論的起點，不是結論。"))
        tail.setWordWrap(True)
        tail.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_XS))
        ncol.addWidget(tail)
        nl2.addLayout(ncol, 1)
        sol_lay.addWidget(note)
        self.sol_holder = QVBoxLayout()
        self.sol_holder.setSpacing(T.S3)
        sol_lay.addLayout(self.sol_holder)
        self.sol_wrap.setVisible(False)

        lay.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)
        # **不要接 lambda、不要用無主的 `QTimer.singleShot`。** 換縮放時整個
        # 視窗會重建，捲軸在銷毀途中還會發 rangeChanged —— 接到 lambda 的話
        # 它會呼叫一個已經拆了一半的分頁，整個程式 access violation
        # （uitest_readability 縮放 1.3 那一輪實測）。接 bound method、
        # 計時器掛在自己底下，物件一銷毀連線就跟著斷。
        self._nav_timer = QTimer(self)
        self._nav_timer.setSingleShot(True)
        self._nav_timer.setInterval(0)
        self._nav_timer.timeout.connect(self._sync_nav)
        scroll.verticalScrollBar().valueChanged.connect(self._sync_nav)
        scroll.verticalScrollBar().rangeChanged.connect(self._on_range)

    def _section(self, lay, key: str, title: str, subtitle: str, right=None,
                 narrow: bool = False):
        """一節：標題（H3，帶序號）＋說明＋內容。回傳 (外框, 內容 layout, 說明標籤)。

        每一節都包在自己的 widget 裡，導覽列才量得到它在哪裡、也才能整節藏起來。
        `narrow`：長文字的節（2–4）封頂在 `CARD_MAX`，靠左。
        """
        wrap = QWidget()
        if narrow:
            wrap.setMaximumWidth(T.CARD_MAX)
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, T.S5, 0, 0)
        v.setSpacing(T.S2)
        head = QHBoxLayout()
        head.setSpacing(T.S2)
        head.addWidget(_head(title), 1)
        if right is not None:
            head.addWidget(right, 0, Qt.AlignVCenter)
        v.addLayout(head)
        sub = label(subtitle, "Muted")
        sub.setWordWrap(True)
        sub.setVisible(bool(subtitle))
        v.addWidget(sub)
        v.addWidget(spacer(T.S1))
        body = QVBoxLayout()
        body.setSpacing(T.S3)
        v.addLayout(body)
        lay.addWidget(wrap)
        self._sections.append((key, wrap))
        return wrap, body, sub

    def _step(self, lay, n: int, body: QWidget, action: QWidget):
        """「建議下一步」的一列：序號｜標題＋內容｜動作。"""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(T.S3)
        badge = NumberBadge(n, T.sp(24))
        badge.set_state("active")
        h.addWidget(badge, 0, Qt.AlignTop)
        col = QVBoxLayout(); col.setSpacing(T.S1)
        title = QLabel("")
        title.setWordWrap(True)
        title.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
        col.addWidget(title)
        col.addWidget(body)
        h.addLayout(col, 1)
        h.addWidget(action, 0, Qt.AlignTop)
        lay.addWidget(w)
        return w, title, badge

    # -- 流程導覽 --------------------------------------------------------
    def _build_nav(self) -> QWidget:
        """頁首固定的一列：① 審查總覽 ② 優先修正 ③ 追問清單 ④ 可能解法。
        目前那一步實心主色。自己的樣式表一律帶選擇器（同 `_framed`）。"""
        bar = QWidget()
        bar.setObjectName("AnaNav")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        bar.setStyleSheet("QWidget#AnaNav { background:%s; border-bottom:1px solid %s; }"
                          % (T.BG, T.DIVIDER))
        h = QHBoxLayout(bar)
        sbw = self.style().pixelMetric(QStyle.PM_ScrollBarExtent)
        h.setContentsMargins(T.S5, T.S2, T.S5 + sbw, T.S2)
        h.setSpacing(0)
        inner = QWidget()
        inner.setObjectName("AnaNavIn")
        inner.setStyleSheet("QWidget#AnaNavIn { background: transparent; }")
        inner.setMaximumWidth(T.ANALYSIS_MAX)
        row = QHBoxLayout(inner)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T.S1)
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        for i, (key, text) in enumerate(nav_items()):
            # 前面一個空白：Qt 的圖示與文字之間沒有可設定的間距，貼太近。
            b = QPushButton(" " + text)
            b.setObjectName("Step")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("step", i + 1)
            b.clicked.connect(lambda _c=False, k=key: self.scroll_to(k))
            self._nav_group.addButton(b)
            self._nav[key] = b
            row.addWidget(b)
        row.addStretch(1)
        h.addStretch(1)
        h.addWidget(inner, 100)
        h.addStretch(1)
        self._nav_group.buttonToggled.connect(self._paint_nav)
        self._nav["overview"].setChecked(True)
        self._paint_nav()
        return bar

    def _paint_nav(self, *_a):
        """序號圖示跟著狀態換色：目前那一步是主色底上的白圈，其他是灰圈。"""
        sz = T.sp(18)
        for b in self._nav.values():
            n = b.property("step")
            if b.isChecked():
                b.setIcon(number_qicon(n, T.PRIMARY, "#FFFFFF", sz))
            else:
                b.setIcon(number_qicon(n, "#FFFFFF", T.TEXT_3, sz))

    def _section_top(self, wrap) -> int:
        return wrap.mapTo(self._holder, QPoint(0, 0)).y()

    def scroll_to(self, key: str):
        wrap = dict(self._sections).get(key)
        if wrap is None or wrap.isHidden():
            return
        self.scroll.verticalScrollBar().setValue(self._section_top(wrap))
        # 最後一節常常捲不到頂（下面沒有內容了），`_sync_nav` 會判成別節 ——
        # 使用者剛按的那一顆要亮著。
        self._nav[key].setChecked(True)

    def current_section(self) -> str:
        """目前畫面上方是哪一節：頂端已經捲過去的最後一節；捲到底就是最後一節。"""
        sb = self.scroll.verticalScrollBar()
        v = sb.value()
        shown = [(k, w) for k, w in self._sections if not w.isHidden()]
        if not shown:
            return ""
        if sb.maximum() > 0 and v >= sb.maximum() - 1:
            return shown[-1][0]
        cur = shown[0][0]
        for k, w in shown:
            if self._section_top(w) <= v + T.S5:
                cur = k
        return cur

    def _on_range(self, *_a):
        self._nav_timer.start()

    def _sync_nav(self, *_a):
        for k, w in self._sections:
            self._nav[k].setVisible(not w.isHidden())
        cur = self.current_section()
        if cur and not self._nav[cur].isChecked():
            self._nav[cur].setChecked(True)

    def _jump_first(self):
        s = self._first_fix
        if s is not None and s.target_section:
            self.jump_requested.emit(s.target_section, s.target_field)
        else:
            self.scroll_to("fixes")

    # ------------------------------------------------------------------
    def set_document(self, doc: URDDocument, solution=None, docs=None, asked=None):
        """`docs` 是 `Project.docs()`（正典文字），用來算回填追問表每一題的狀態。
        `asked` 是 `Project.asked`（**同一個 list，就地改**）；沒給就只存在畫面上。"""
        self.doc = doc
        self.docs = dict(docs or {})
        self._asked = asked if asked is not None else []
        a = doc.analysis
        has_iv = doc.has_interview()
        self.score_card.setVisible(has_iv)
        self.banner.setVisible(has_iv)
        self.no_iv.setVisible(not has_iv)
        self.lb_intro.setText(tr(
            "AI 已根據逐字稿與目前 URD 草稿檢查完整度、明確性、KPI 量化程度與 To-Be 流程清楚度。"
            "請先處理高優先級修正項目，再依追問清單補齊訪談資訊。") if has_iv else tr(
            "這次沒有訪談逐字稿，沒有訪談品質可評。請直接看第 3 節的追問清單，"
            "帶去訪談之後再回來重跑。"))

        self.ring.set_value(a.total)
        counts = {}
        for s in a.suggestions:
            if s.target_subscore:
                counts[s.target_subscore] = counts.get(s.target_subscore, 0) + 1
        for key, _title, _desc in QUALITY_SUBSCORES:
            v = a.subscores.get(key, 0)
            self.bars[key].set_value(v)
            self.bars[key].set_meta(self._meta_for(key, v, counts.get(key, 0)))
        from .widgets.common import rich_body
        self.lb_summary.setText(rich_body(a.summary or tr("尚無評語。")))
        self._clear(self.summary_holder)
        self.summary_holder.addWidget(_summary(a.summary or tr("尚無評語。"), 2))

        ranked = sorted(a.suggestions, key=lambda x: SEV_ORDER.get(x.severity, 3))
        self._fill_banner(a.total, a.suggestions)
        self._first_fix = next((s for s in ranked if s.target_section), None)
        self._fill_issues(ranked[:TOP_ISSUES])
        self._fill_steps(ranked, solution)
        self._clear(self.sug_holder)
        for s in ranked:
            self.sug_holder.addWidget(self._suggestion_card(s))
        if not a.suggestions:
            self.sug_holder.addWidget(EmptyState(
                tr("這次沒有改善建議"),
                tr("AI 沒有提出需要補強的地方。分數低於 80 卻沒有建議時，"
                   "那個分數目前沒有任何東西支撐，請以本地計算的 Coverage 為準。")))

        self._fill_outline(doc)
        self._fill_solution(solution)
        # 節的可見性剛變過，等版面排好再量（同一輪量到的是舊位置）。
        self._nav_timer.start()

    def _fill_banner(self, total: int, sugs):
        kind = status_kind(total, sugs)
        fg, bg, icon = {"high": (T.RED, T.RED_SOFT, "warn"),
                        "warn": (T.AMBER, T.AMBER_SOFT, "warn"),
                        "ok": (T.GREEN, T.GREEN_SOFT, "done")}[kind]
        self.banner_kind = kind
        self.banner.setStyleSheet(
            "QFrame#Banner { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#Banner QLabel { background: transparent; border: none; }"
            % (bg, fg, T.R_CARD))
        self.banner_icon.set_kind(icon, fg)
        self.lb_status.setText(status_line(total, sugs))
        self.lb_status.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;"
                                     % (T.FS_LG, T.TEXT))
        n = {k: sum(1 for s in sugs if s.severity == k) for k in SEV_ORDER}
        self.lb_status_sub.setText(
            tr("總分 %d / 100　·　High %d　·　Medium %d　·　Low %d")
            % (total, n["high"], n["medium"], n["low"]))
        self.lb_status_sub.setStyleSheet("font-size:%dpx; color:%s;" % (T.FS_SM, T.TEXT_2))

    def _fill_steps(self, ranked, solution):
        n_high = sum(1 for s in ranked if s.severity == "high")
        if n_high:
            self.lb_step1.setText(tr("補齊 %d 項 High 問題") % n_high)
        elif ranked:
            self.lb_step1.setText(tr("補強 %d 項修正項目") % len(ranked))
        else:
            self.lb_step1.setText(tr("沒有需要先修的問題"))
        self.badge1.set_state("done" if not ranked else "active")
        self.btn_fix_first.setText(
            tr("從第一個 High 問題開始修正") if n_high else tr("從第一個問題開始修正"))
        self.btn_fix_first.setVisible(bool(ranked))
        self.step3.setVisible(solution is not None)

    def _fill_issues(self, top):
        """最嚴重的幾則建議，一行一則，右邊是「前往 ○○」。"""
        self._clear(self.issues_holder)
        self.issues_wrap.setVisible(bool(top))
        for s in top:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(T.S2)
            h.addWidget(Pill.severity(s.severity), 0, Qt.AlignTop)
            t = QLabel(s.title)
            t.setWordWrap(True)
            t.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
            h.addWidget(t, 1)
            where = _target_name(s.target_section, s.target_field)
            if s.target_section:
                b = link_button(tr("前往 %s") % where if where else tr("跳至該欄位"))
                b.clicked.connect(lambda _c=False, x=s: self.jump_requested.emit(
                    x.target_section, x.target_field))
                h.addWidget(b, 0, Qt.AlignTop)
            self.issues_holder.addWidget(row)

    # -- 可能解法 --------------------------------------------------------
    def _fill_solution(self, sp):
        """Solution Preview。**這一段的每一句話都要說得出自己不是佐證。**

        使用者最可能的誤用是拿著「AI 說要用 X」去跟 IT 講，所以：
        結論那一行用**中性的靛色**（不是 Extracted 的綠，也不是 Inferred 的
        琥珀 —— 那兩個是 `Field.source` 的專有語意，借過來用會污染兩套詞彙），
        而且節首就明寫這是討論起點、不會寫進 URD。

        **「找誰、下一步做什麼」是查表得到的**，不是 AI 寫的（`core/solution.py`）
        —— 所以分類就算飄，後續動作也永遠一致。
        """
        self._clear(self.sol_holder)
        if sp is None:
            self.sol_wrap.setVisible(False)
            return
        from core import solution as sol
        self.sol_wrap.setVisible(True)
        sc = sol.scheme()
        # **跟著介面語系，不是文件語言。** 路徑名稱與「下一步」是我們自己的
        # 詞彙、而且這一段不進匯出的文件本體。
        lang = i18n.current()

        # --- 結論卡片：路線、點名的工具／階段、下一步 ---
        head, hl = card(padding=T.S4, spacing=T.S2)
        row = QHBoxLayout(); row.setSpacing(T.S2)
        known = sp.route in sc.keys() or sp.route == sol.CLARIFY
        if sp.route in sc.keys():
            # 路線編號＋名稱（靛色，不借 Extracted 的綠或 Inferred 的琥珀）＋一句標籤
            # （IT 系統解／HRDS 已開發…）。「該找誰」寫在下一步那一行。
            row.addWidget(Pill(tr("路線 %d") % sc.step_of(sp.route), "#FFFFFF", T.INDIGO))
            row.addWidget(Pill(sc.label(sp.route, lang), T.INDIGO, T.INDIGO_SOFT))
            if sc.tag(sp.route, lang):
                row.addWidget(Pill.plain(sc.tag(sp.route, lang)))
        elif sp.route == sol.CLARIFY:
            row.addWidget(Pill(sc.label(sp.route, lang), T.TEXT_2, T.GREY_SOFT))
            row.addWidget(Pill.plain(sc.tag(sp.route, lang)))
        else:
            # AI 挑了清單外的值（舊格式）。**明講歸不了類並附上原文**，不要硬塞
            # 一個看起來合理的分類 —— 猜錯的話使用者會照著去找錯的人。
            row.addWidget(Pill(tr("歸不了類"), T.TEXT_2, T.GREY_SOFT, bold=False))
            if sp.route_raw:
                row.addWidget(Pill.plain(tr("AI 回的是「%s」") % sp.route_raw))
        row.addStretch(1)
        hl.addLayout(row)
        if sp.options:
            # 點名的工具／改善類型。只會是清單裡的項目（engine 已經過濾）。
            opt = QHBoxLayout(); opt.setSpacing(T.S1)
            opt.addWidget(label(tr("可用："), "Faint"))
            for o in sp.options:
                opt.addWidget(Pill(sc.option_label(o, lang), T.PRIMARY, T.PRIMARY_SOFT, bold=False))
            opt.addStretch(1)
            hl.addLayout(opt)
        phases = sc.phases(sp.route, lang)
        if phases:
            ph = label(tr("進行方式：%s") % "　→　".join(phases), "Faint")
            ph.setWordWrap(True)
            hl.addWidget(ph)
        if sp.route_reason:
            hl.addWidget(_summary(sp.route_reason, 2))
        if known and sc.next_step(sp.route, lang):
            nxt = label(tr("下一步：%s") % sc.next_step(sp.route, lang), "Faint")
            nxt.setWordWrap(True)
            hl.addWidget(nxt)
        if sp.secondary:
            # 後面也答「是」的路線：不足時彈性補位的備選（整體原則第二條）。
            sec = label(tr("不足時的備選：%s")
                        % "、".join(sc.label(k, lang) for k in sp.secondary), "Faint")
            sec.setWordWrap(True)
            hl.addWidget(sec)
        self.sol_holder.addWidget(head)

        # --- 分流判斷：四題、各自的答案與理由 ---
        if sp.triage:
            self.sol_holder.addWidget(self._triage_card(sp, sc, lang))

        for title, items in (
                (tr("建議的做法"), sp.approach),
                (tr("業界常見的做法"), sp.practices),
                (tr("適合交給 AI 的部分"), sp.ai_opportunities),
                (tr("相關的公司環境限制"), sp.constraints)):
            if not items:
                continue
            self.sol_holder.addWidget(self._sub_header(title))
            for it in items:
                self.sol_holder.addWidget(self._bullet(it))

    def _triage_card(self, sp, sc, lang) -> QWidget:
        """數位方案分流的四題。**路線是程式照順序決定的**（`core/solution.decide`），
        這一張把那個判斷攤開：每一題 AI 答是或否、為什麼，第一個「是」標「採用」，
        後面的「是」標「備選」。使用者看得到「為什麼不是正式系統」，才判斷得了
        這個結論站不站得住。"""
        from core import solution as sol
        f = _framed("Triage", T.SURFACE, T.BORDER, T.R_CARD)
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S4, T.S3, T.S4, T.S3)
        l.setSpacing(T.S2)
        cap = _caption(tr("分流判斷（依序，第一個「是」就是路線）"))
        principles = sc.principles_for(lang)
        cap.setToolTip(chr(10).join(principles))
        l.addWidget(cap)
        if principles:
            short = "　·　".join(p.split("：")[0].split(":")[0] for p in principles)
            pl = label(short, "Faint")
            pl.setToolTip(chr(10).join(principles))
            l.addWidget(pl)
        by = {t["route"]: t for t in sp.triage}
        decided = False
        for r in sc.routes:
            t = by.get(r.key)
            if t is None:
                continue
            ans = t.get("answer", "")
            rw = QHBoxLayout(); rw.setSpacing(T.S2)
            badge = NumberBadge(r.step, T.sp(20))
            is_pick = ans == sol.YES and r.key == sp.route
            badge.set_state("done" if is_pick else ("active" if ans == sol.YES else "idle"))
            rw.addWidget(badge, 0, Qt.AlignTop)
            col = QVBoxLayout(); col.setSpacing(2)
            top = QHBoxLayout(); top.setSpacing(T.S2)
            q = QLabel(sc.question(r.key, lang))
            q.setWordWrap(True)
            q.setStyleSheet("color:%s; font-size:%dpx; font-weight:600;" % (T.TEXT, T.FS_SM))
            top.addWidget(q, 1)
            if ans == sol.YES:
                top.addWidget(Pill(tr("是"), T.GREEN, T.GREEN_SOFT))
            elif ans == sol.NO:
                top.addWidget(Pill(tr("否"), T.TEXT_2, T.GREY_SOFT, bold=False))
            if is_pick:
                top.addWidget(Pill(tr("採用"), "#FFFFFF", T.INDIGO))
            elif ans == sol.YES and decided:
                top.addWidget(Pill.plain(tr("備選")))
            col.addLayout(top)
            if t.get("reason"):
                rs = QLabel(t["reason"])
                rs.setWordWrap(True)
                rs.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_SM))
                col.addWidget(rs)
            rw.addLayout(col, 1)
            l.addLayout(rw)
            if is_pick:
                decided = True
        if sp.route == sol.CLARIFY:
            end = label(tr("四題都是「否」：先回到需求釐清，不急著選解法。"), "Faint")
            end.setWordWrap(True)
            l.addWidget(end)
        return f

    @staticmethod
    def _bullet(text: str) -> QWidget:
        f = _framed("SolRow", T.SURFACE, T.BORDER, T.R_INPUT)
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        l.setSpacing(0)
        l.addWidget(_summary(text, 2))
        return f

    # -- 追問清單 --------------------------------------------------------
    def _fill_outline(self, doc: URDDocument):
        """與 `export/render.to_outline_markdown()` 同一個結構。

        兩個入口顯示不同內容的話，使用者不會知道該信哪一份 —— §11.6a 已經
        為了這件事把 Analysis 的按鈕與 Export 頁接到同一個函式。
        """
        self._clear(self.outline_holder)
        self._rows = []
        from core import aspect as asp
        gaps = outline_gaps(doc)
        strategy = doc.analysis.strategy
        sc = asp.scheme()
        self._n_gaps, self._n_ai = len(gaps), len(strategy)

        # 主軸是面向，不是 Section（2026-09-02 使用者說明：會議照面向問，
        # 而面向本來就對得回 URD 的欄位）。每一題仍然標出它會補進哪一欄。
        buckets = {}
        for g in gaps:
            buckets.setdefault(g.get("aspect") or asp.OTHER,
                               {"gap": [], "ai": []})["gap"].append(g)
        for st in strategy:
            key = asp.normalize(getattr(st, "aspect", "") or "")
            if key == asp.OTHER and st.section:
                key = asp.of_field("", st.section)
            buckets.setdefault(key, {"gap": [], "ai": []})["ai"].append(st)

        if not buckets:
            self.outline_holder.addWidget(EmptyState(
                tr("沒有缺口"),
                tr("每個必填欄位都有訪談佐證，AI 也沒有其他建議。"), kind="done"))
        # 面向名稱與說明是**我們自己的標籤**，不是 AI 產的內容，所以在畫面上
        # 跟著介面語系（匯出那一側跟著文件語言，見 `Scheme.label`）。
        ui_lang = i18n.current()
        for a in sc.aspects:
            rows = buckets.get(a.key)
            if not rows:
                continue
            n = len(rows["gap"]) + len(rows["ai"])
            hd = self._sub_header(tr("%s　·　%d 題") % (sc.label(a.key, ui_lang), n))
            hd.setToolTip(sc.hint(a.key, ui_lang))
            self.outline_holder.addWidget(hd)
            # 每一組講兩件事：問完會補齊哪幾欄（從這一組的題目本地收集，不是
            # 寫死的說明）、該找誰問（`aspect_scheme.json` 的 `ask`，查表）。
            meta = self._group_meta(rows, sc.ask(a.key, ui_lang))
            if meta:
                m = label(meta, "Muted")
                m.setWordWrap(True)
                self.outline_holder.addWidget(m)
            for g in rows["gap"]:
                self.outline_holder.addWidget(self._gap_row(g))
            for st in rows["ai"]:
                self.outline_holder.addWidget(self._strategy_row(st))
        self._fill_answered(doc)
        self._refresh_counts()

    def _refresh_counts(self):
        n = len(self._rows)
        done = sum(1 for r in self._rows if r.asked)
        self.lb_outline_sub.setText(tr(
            "以下問題可用於下一次與需求單位／IT／廠商討論，補齊 URD 缺口。"
            "必問 %d 項　·　AI 建議追問 %d 題　·　已問 %d / %d。")
            % (self._n_gaps, self._n_ai, done, n))
        self.lb_outline_sub.setVisible(True)
        self.lb_step2_sub.setText(tr("必問 %d 項、AI 建議 %d 題，已問 %d 題。")
                                  % (self._n_gaps, self._n_ai, done))
        self.badge2.set_state("done" if n and done == n else "active")

    @staticmethod
    def _group_meta(rows, ask: str) -> str:
        """「目的：補齊 Business KPI、Purpose & Objective　·　建議詢問對象：…」"""
        targets = []
        for g in rows["gap"]:
            if g.get("field") and g["field"] not in targets:
                targets.append(g["field"])
        for st in rows["ai"]:
            t = _section_title(st.section) if st.section else ""
            if t and t not in targets:
                targets.append(t)
        parts = []
        if targets:
            parts.append(tr("目的：補齊 %s") % "、".join(targets[:4]))
        if ask:
            parts.append(tr("建議詢問對象：%s") % ask)
        return "　·　".join(parts)

    def _gap_row(self, g: dict) -> QWidget:
        pills = [Pill(tr("必問"), T.TEXT_2, T.GREY_SOFT)]
        if g["kind"] == "unconfirmed":
            pills.append(Pill(tr("未經訪談確認"), T.INDIGO, T.INDIGO_SOFT))
        key = question_key("gap", g["section"], g["field"])
        return self._add_row(key, "%s — %s" % (g["field"], g["section"]), [g["why"]], pills)

    def _strategy_row(self, s) -> QWidget:
        notes = [s.rationale]
        if s.section:
            notes.append(tr("答案補進：%s") % _section_title(s.section))
        return self._add_row(question_key("ai", s.question), s.question, notes,
                             [Pill(tr("AI 建議"), T.PRIMARY, T.PRIMARY_SOFT, bold=False)])

    def _add_row(self, key, question, notes, pills) -> QWidget:
        r = _QuestionRow(key, question, notes, pills, key in self._asked,
                         self._toggle_asked, self._copy)
        self._rows.append(r)
        return r

    def _toggle_asked(self, row: "_QuestionRow"):
        """標記已問／取消。**就地改這一列**，不重建清單（鐵則 14）。"""
        if row.asked:
            while row.key in self._asked:
                self._asked.remove(row.key)
        elif row.key not in self._asked:
            self._asked.append(row.key)
        row.set_asked(not row.asked)
        self._refresh_counts()
        self.asked_changed.emit()

    def _fill_answered(self, doc: URDDocument):
        """回填的追問表：**每一題的狀態都是本地算的**（2026-10-14 使用者選擇）。

        有答案的題目才會變成正典文字的一行（`core/qa._to_doc`）—— 那就是
        「已回答」；那一行出現在 URD 的佐證裡，就是「已放入 URD」。
        **不做手動的「已回答」開關** —— 那會是第二份真相，跟回填的表對不上
        時沒有人知道該信哪一份。預設只顯示一行總數，「顯示每一題」才展開。
        """
        from core.schema import SRC_KIND_QA
        cited_refs = set()
        for f in doc.fields.values():
            cited_refs |= {e.line_ref for e in f.evidence if e.verified}
        for r in doc.requirements:
            cited_refs |= {e.line_ref for e in r.evidence if e.verified}
        for src in doc.sources:
            if src.kind != SRC_KIND_QA:
                continue
            td = self.docs.get(src.id)
            lines = list(td.lines) if td is not None else []
            n = len(lines)
            used = sum(1 for ln in lines if ln.ref in cited_refs)
            box = _framed("QaBox", T.SURFACE, T.BORDER, T.R_INPUT)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
            bl.setSpacing(T.S2)
            head = QHBoxLayout(); head.setSpacing(T.S2)
            head.addWidget(StatusIcon("done" if n else "question", size=T.sp(18)), 0, Qt.AlignTop)
            lb = label(tr("回填的追問表「%s」：%d 題有答案，其中 %d 題的答案已經寫進 URD。")
                       % (src.title or src.id, n, used), "Muted")
            lb.setWordWrap(True)
            head.addWidget(lb, 1)
            detail = QWidget()
            dl = QVBoxLayout(detail)
            dl.setContentsMargins(T.sp(26), 0, 0, 0)
            dl.setSpacing(T.S1)
            for ln in lines:
                rr = QHBoxLayout(); rr.setSpacing(T.S2)
                in_urd = ln.ref in cited_refs
                rr.addWidget(Pill(tr("已放入 URD"), T.GREEN, T.GREEN_SOFT) if in_urd
                             else Pill(tr("已回答"), T.PRIMARY, T.PRIMARY_SOFT, bold=False),
                             0, Qt.AlignTop)
                t = QLabel(ln.text)
                t.setWordWrap(True)
                t.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_SM))
                rr.addWidget(t, 1)
                dl.addLayout(rr)
            detail.setVisible(False)
            if lines:
                more = link_button(tr("顯示每一題"))
                more.clicked.connect(
                    lambda _c=False, d=detail, b=more: self._toggle_detail(d, b))
                head.addWidget(more, 0, Qt.AlignTop)
            bl.addLayout(head)
            bl.addWidget(detail)
            self.outline_holder.addWidget(box)

    @staticmethod
    def _toggle_detail(detail: QWidget, btn: QPushButton):
        show = detail.isHidden()
        detail.setVisible(show)
        btn.setText(tr("收起") if show else tr("顯示每一題"))

    def _meta_for(self, key: str, value: int, n_sug: int) -> str:
        if key in LOCAL_SUBSCORES:
            return tr("本地計算 · 每次跑都一樣")
        if n_sug:
            return tr("AI 評估 · %d 則建議在解釋這個分數") % n_sug
        if value < SCORE_GOOD:
            # 不粉飾。這個狀態代表 AI 沒有照提示詞辦事（engine 同時會 log 一則
            # warn），使用者有權知道這個分數目前沒有任何東西支撐。
            return tr("AI 評估 · 尚無建議解釋扣分")
        return tr("AI 評估")

    @staticmethod
    def _sub_header(text: str) -> QWidget:
        lb = QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet("font-size:%dpx; font-weight:600; color:%s; margin-top:%dpx;"
                         % (T.FS_MD, T.TEXT, T.S3))
        return lb

    @staticmethod
    def _clear(lay):
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)

    # -- 修正卡片 --------------------------------------------------------
    def _suggestion_card(self, s) -> QWidget:
        """一則修正項目，**固定結構**：嚴重度｜類別 → 標題 → 問題說明 → 可能影響
        → 建議寫入 URD → 動作。說明與影響先給兩行摘要。

        **沒有「套用建議」。** 那會把一段 AI 寫的文字直接放進欄位，而欄位還
        掛著原本的來源標籤 —— 一段推測就這樣以 Extracted 的身分進了文件
        （鐵則 5）。能做的是跳過去、複製建議，由人自己改，改完自然標 Edited。
        """
        f = _framed("SugCard", T.SURFACE, T.BORDER, T.R_CARD)
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        l.setSpacing(T.S2)
        badges = QHBoxLayout(); badges.setSpacing(T.S2)
        badges.addWidget(Pill.severity(s.severity))
        # 分數 → 建議是雙向的：MiniBar 那邊寫「N 則建議在解釋這個分數」，
        # 這邊寫這則建議屬於哪一項。
        if s.target_subscore in SUBSCORE_TITLE:
            pl = Pill.plain(_subscore_name(s.target_subscore, both=False))
            pl.setToolTip(SUBSCORE_TITLE[s.target_subscore])
            badges.addWidget(pl)
        badges.addStretch(1)
        l.addLayout(badges)
        t = QLabel(s.title)
        t.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_LG, T.TEXT))
        t.setWordWrap(True)
        l.addWidget(t)
        for cap, text, full in ((tr("問題說明"), s.detail, False),
                                (tr("可能影響"), getattr(s, "impact", ""), False),
                                (tr("建議寫入 URD"), getattr(s, "remedy", ""), True)):
            if not text:
                continue
            l.addWidget(_caption(cap))
            # 「建議寫入 URD」是要照著做的那一段，不截斷；其他先給摘要。
            l.addWidget(_read(text) if full else _summary(text, 2))
        acts = QHBoxLayout()
        acts.setSpacing(T.S2)
        acts.setContentsMargins(0, T.S1, 0, 0)
        if s.target_section:
            # 主要動作是外框按鈕，「複製建議」是文字按鈕 —— 層級看得出來。
            where = _target_name(s.target_section, s.target_field)
            jump = QPushButton(tr("跳至 %s") % where if where else tr("跳至該欄位"))
            jump.setObjectName("Secondary")
            jump.clicked.connect(
                lambda _c=False: self.jump_requested.emit(s.target_section, s.target_field))
            acts.addWidget(jump)
        cp = link_button(tr("複製建議"), tr("複製標題與建議補充，貼到訪談筆記或訊息裡"))
        cp.clicked.connect(lambda _c=False: self._copy(
            "\n".join(x for x in (s.title, getattr(s, "remedy", "") or s.detail) if x), cp))
        if s.target_section:
            # 同一列的兩顆要等高，文字才對得齊（`uitest_editing` 的按鈕列檢查）。
            # 用 QSS 的 min-height（會進到 sizeHint），不是 setFixedHeight（不會）。
            cp.setStyleSheet("QPushButton#Link { min-height: %dpx; }"
                             % (jump.sizeHint().height() - T.sp(14)))
            delta = jump.sizeHint().height() - cp.sizeHint().height()
            if delta:
                cp.setStyleSheet("QPushButton#Link { min-height: %dpx; }"
                                 % (jump.sizeHint().height() - T.sp(14) + delta))
        acts.addWidget(cp)
        acts.addStretch(1)
        l.addLayout(acts)
        return f

    @staticmethod
    def _copy(text: str, btn: QPushButton):
        """複製到剪貼簿。回饋走全視窗共用的提示（`common.toast`）。"""
        QApplication.clipboard().setText(text)
        toast(btn, tr("已複製到剪貼簿"))
