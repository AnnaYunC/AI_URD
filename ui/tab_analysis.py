"""AI Analysis — AI 審查與修正工作台。

這一頁上的每一樣東西都是**對這份 URD 的判斷**，不是 URD 的內容本身 ——
那就是它與 URD 分頁的分界，也是 Solution Preview 落在這裡而不是自己開一個
分頁的理由（2026-09-21）。URD 分頁的每一格都能點回某個人講過的某一句話；
這一頁沒有一樣東西可以。給 Solution Preview 一個獨立分頁，等於讓一段沒有
佐證的 AI 推測跟 URD 平起平坐，而分頁列本來就是整個 UI 最擠的一列（§6.7）。

## 從「報告」到「工作台」（2026-10-14 第二輪 UI/UX 建議）

使用者在這一頁要完成的是五件事：**看結論 → 找問題 → 跳去修 → 產生追問 →
參考解法**。所以：

* 左側是**流程導覽**（① 審查總覽 ② 補齊清單 ③ 可能解法），跟 URD 分頁的
  「章節」同一個元件。
* 第 1 節：分數與 AI 結論摘要。每一項評分底下的「待補 N 項」點了就把補齊
  清單篩成那一項。**「建議下一步」拿掉了**（2026-10-15 使用者：補齊清單已經
  很清楚，同一件事不要講兩處）。
* **補齊清單**（2026-10-15 使用者：優先修正與追問清單合成一張 checklist）。
  每一件事只出現一次，帶「對應評分／類型／重要性／面向」，可以篩選、可以
  依重要性或依面向排列（桌前改 URD 與開會照順序問是兩種場合）。資料與匯出的
  追問表同一份（`core.checklist`），Q-ID 兩邊一樣。
  * **勾選有兩種來源，不加任何「未問／已問」標籤**（使用者：標籤太多）：
    「修正 URD」那一欄改過或標為已確認就自動勾（本地判斷，不可手動取消）；
    其他由使用者自己勾，存在專案檔（`Project.asked`）。
  * 「已回答／已放入 URD」**不是手動的**，只從回填的追問表本地算，而且掛在
    回填的那一份表的題目上（見 `_fill_answered`）。
* 寬度：整頁 `ANALYSIS_MAX` 與每一節 `CARD_MAX` 同寬（1040，2026-10-15 對齊），
  卡片裡的段落仍封頂在 `READ_MAX`（行寬是閱讀，卡片寬是版面）。

**匯出的檔案仍然叫「追問表」**：它是補齊清單裡「問 Stakeholders」的那一半。

三件事在這裡刻意做得和別的分頁不一樣，都是為了同一個理由：
**畫面上不能讓「本地算的」和「AI 評的」看起來一樣可信。**

1. Coverage 標「本地計算」，其餘三項標「AI 評估」並附上幾則建議在解釋它。
2. 沒有訪談逐字稿時**整張評分卡片收起來**。「訪談品質 0 分」與「本次沒有
   訪談」是兩件事，前者是誤導（§11.6）。
3. 補齊清單的「問 Stakeholders」與 `export/docx_writer.write_qa_sheet()` 是
   同一份資料（含本地算出的必問缺口）。舊版畫面只列了 AI 的題目，使用者在
   畫面上看到 6 題、按匯出卻拿到 27 項。
"""

from __future__ import annotations

from html import escape
from typing import List, Optional

from core import i18n
from core.i18n import tr
from PyQt5.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame,
                             QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)

from core.schema import (FIELD_SPEC_BY_KEY, LOCAL_SUBSCORES, QUALITY_SUBSCORES,
                         SECTION_BY_KEY, SECTIONS, ST_CONFIRMED, ST_EDITED,
                         ACTION_ASK, ACTION_EDIT, URDDocument)
from core import checklist as cl
from . import theme as T
from .widgets.common import (Glyph, IconPill, InlineInfo, NavRail, RailRow, glyph_icon,
                             ClampedLabel, EmptyState, Expandable, MiniBar,
                             NumberBadge, Pill, ScoreRing, StatusIcon, card, hline, body_text,
                             edit_box, label, link_button, reading_column, spacer, toast)

SEV_ORDER = {"high": 0, "medium": 1, "low": 2}

SUBSCORE_TITLE = {k: t for k, t, _d in QUALITY_SUBSCORES}


def nav_items():
    """頁內導覽：(節的 key, 導覽上的短名)。順序就是使用者做事的順序。
    **函式不是常數**：`tr()` 在模組層級會在 import 當下凍結成中文（CLAUDE.md）。"""
    return (("overview", tr("審查總覽"), "Review Overview"),
            ("checklist", tr("補齊清單"), "Action Checklist"),
            ("solution", tr("可能解法"), "Possible Solutions"))


def bilingual(zh: str, en: str) -> str:
    """中文介面：「審查總覽 Review Overview」；其他語系：只有英文。
    與 Intake 的欄名（`tab_intake._title`）同一個寫法。"""
    if not i18n.current().startswith("zh") or not zh:
        return en
    return "%s %s" % (zh, en)


def _subscore_zh(key: str) -> str:
    """子項的中文名稱。四個英文抽象名詞（Specificity／Quantification…）
    HR 讀不出它在評什麼（2026-10-14 UI/UX 專家建議）。"""
    return {"coverage": tr("欄位完整度"), "specificity": tr("描述明確度"),
            "quantification": tr("KPI 量化程度"),
            "to_be_clarity": tr("目標流程清楚度")}.get(key, "")


# 四項評分各一個圖示：評分條、篩選鈕、清單每一項用同一個（2026-10-15 使用者）。
# 顏色不另外配 —— 顏色已經在講重要性、分數高低與類型（`common.paint_glyph`）。
SUBSCORE_GLYPH = {"coverage": "cov", "specificity": "spec", "quantification": "quant",
                  "to_be_clarity": "tobe", "other": "other"}
# 解法路線各一個圖示。**不給四種顏色**：顏色會被讀成好壞或優先順序，路線只是種類。
ROUTE_GLYPH = {"it_system": "sys", "ai_self_serve": "ai", "existing_tool": "tool",
               "hrds_tool": "build", "clarify": "clarify"}


def _subscore_short(key: str) -> str:
    """篩選鈕與清單標籤用的短名稱（評分條上用全名）。"""
    if not i18n.current().startswith("zh"):
        return SUBSCORE_TITLE.get(key, tr("其他"))
    return {"coverage": tr("完整度"), "specificity": tr("明確度"),
            "quantification": tr("量化"), "to_be_clarity": tr("流程清楚度")}.get(key, tr("其他"))


def _subscore_name(key: str, both: bool = True) -> str:
    """中文介面：「欄位完整度 Coverage」（`both=False` 時只有中文）；
    其他語系：英文原名。與 Intake 分頁的欄名同一個做法（`tab_intake._title`）。"""
    en = SUBSCORE_TITLE.get(key, key)
    zh = _subscore_zh(key)
    if not i18n.current().startswith("zh") or not zh:
        return en
    return "%s %s" % (zh, en) if both else zh


# 每一項的 ⓘ：**一句定義＋一句扣分條件**（2026-10-15 使用者：要精簡、精準）。
# 使用者讀它是為了決定「下一場訪談要補問什麼」，所以第二句一定講出會扣分的
# 具體說法。「誰算的」不寫在這裡 —— 分數底下那一行已經講了（本地計算／AI 評估）。
SUBSCORE_HELP = {
    "coverage":
        "有訪談佐證的欄位比例；只有文件佐證的不算",
    "specificity":
        "內容是否具體到可以設計\n"
        "扣分：沒講清楚誰做、哪一步、何時",
    "quantification":
        "是否有頻率、人數、工時、金額等數字\n"
        "扣分：只有「很花時間」這類描述",
    "to_be_clarity":
        "改善後的結果能否驗收\n"
        "扣分：只有「希望系統化」這類說法",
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


def _summary(text: str, lines: int = 2, wide: bool = False) -> Expandable:
    """長文字的摘要版：前幾行＋「展開」。全文走 `_read`（真行距、行寬上限）。

    `wide`：卡片裡的整段（AI 結論摘要、選擇原因），行寬放到卡片寬 `CARD_MAX`
    —— 封頂在 760 的話，1040 寬的卡片右邊留四分之一空白，看起來像排版壞了
    （2026-10-14 使用者回報）。1040 @ 16px ≈ 65 字，仍在可讀範圍。"""
    cap = T.CARD_MAX if wide else T.READ_MAX

    def full(t):
        lb = _read(t)
        lb.setMaximumWidth(cap)
        return lb
    return Expandable(text, lines, full_factory=full, max_width=cap)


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


def _section_key(section: str) -> str:
    """AI 回的 section 可能是 key 也可能是顯示標題，一律換成 key。"""
    s = str(section or "").strip()
    if s in SECTION_BY_KEY:
        return s
    return next((sp.key for sp in SECTIONS if sp.title == s), "")


def _equal_height(btn: QPushButton, ref: QPushButton):
    """同一列的文字按鈕跟外框按鈕等高（`uitest_editing` 的按鈕列檢查）。
    用 QSS 的 min-height（會進到 sizeHint），不是 setFixedHeight（不會）。"""
    base = ref.sizeHint().height() - T.sp(14)
    btn.setStyleSheet("QPushButton#Link { min-height: %dpx; }" % base)
    delta = ref.sizeHint().height() - btn.sizeHint().height()
    if delta:
        btn.setStyleSheet("QPushButton#Link { min-height: %dpx; }" % (base + delta))


class _Bar(QWidget):
    """一條細進度條：已完成的部分主色，其餘淡灰。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._done, self._total = 0, 0
        self.setFixedHeight(T.sp(8))

    def set_value(self, done: int, total: int):
        self._done, self._total = done, total
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        r = self.rect()
        rad = r.height() / 2.0
        p.setBrush(QColor(T.GREY_SOFT))
        p.drawRoundedRect(r, rad, rad)
        if self._total:
            w = int(r.width() * min(1.0, self._done / float(self._total)))
            if w:
                from PyQt5.QtGui import QLinearGradient
                g = QLinearGradient(0, 0, max(w, r.height()), 0)
                g.setColorAt(0.0, QColor(T.PRIMARY_TOP).lighter(115))
                g.setColorAt(1.0, QColor(T.PRIMARY))
                p.setBrush(g)
                p.drawRoundedRect(0, 0, max(w, r.height()), r.height(), rad, rad)
        p.end()


def _type_pill(action: str) -> IconPill:
    """類型：只有兩種，顏色（藍／靛）＋圖示（鉛筆／對話框）一起講。
    清單裡是小一號（`small`）：標籤是補充資訊，不能搶標題（2026-10-15 使用者）。"""
    if action == ACTION_ASK:
        p = IconPill("ask", tr("問 Stakeholders"), T.INDIGO, T.INDIGO_SOFT, small=True)
        p.setToolTip(tr("素材裡沒有答案，要回頭問人。會出現在匯出的追問表"))
    else:
        p = IconPill("edit", tr("修正 URD"), T.PRIMARY, T.PRIMARY_SOFT, small=True)
        p.setToolTip(tr("素材裡已經有答案，只是 URD 沒寫好，自己改"))
    return p


def _sub_pill(key: str) -> IconPill:
    """對應評分：白底框線＋圖示（類別，不是狀態，所以不上底色）。"""
    p = IconPill(SUBSCORE_GLYPH.get(key, "other"), _subscore_short(key), T.TEXT_2, outline=True,
                 small=True)
    p.setToolTip(tr("這一項在補哪一項評分的扣分"))
    return p


class _CheckRow(QFrame):
    """補齊清單的一項：

        [ ]  標題                                          前往 ○○
             [High] [修正 URD] [描述明確度] [作業流程]  Q-03   複製問句
             怎麼改／問：……（不截斷，那是要照做或要問人的那一句）     改成問 Stakeholders
             為什麼（兩行，全文在 tooltip）

    勾選框：「修正 URD」的欄位改過就自動勾（灰掉、不能手動取消）；其餘手動。
    **不加「未問／已問」標籤**（2026-10-15 使用者：螢幕上標籤太多）——
    已處理只靠勾選框與刪除線表達。
    """

    def __init__(self, it, texts: dict, done: bool, auto: bool, show_sub: bool,
                 show_aspect: bool, aspect_label: str, on_toggle, on_jump, on_copy,
                 on_swap, show_sev: bool = True, on_edit=None, on_delete=None):
        super().__init__()
        self.item = it
        self.key = it.key
        self.qid = it.qid
        self.setObjectName("CRow")
        self.setStyleSheet(
            "QFrame#CRow { background: transparent; border: none;"
            " border-bottom: 1px solid %s; }"
            "QFrame#CRow QLabel { background: transparent; border: none; }" % T.DIVIDER)
        l = QHBoxLayout(self)
        l.setContentsMargins(0, T.S3, 0, T.S3)
        l.setSpacing(T.S3)
        self.box = QCheckBox()
        self.box.setChecked(done)
        if auto:
            self.box.setEnabled(False)
            self.box.setToolTip(tr("這一欄已經改過或標為已確認，自動算處理過"))
        else:
            self.box.setToolTip(tr("處理完就勾起來"))
        self.box.toggled.connect(lambda on: on_toggle(it, on))
        l.addWidget(self.box, 0, Qt.AlignTop)

        col = QVBoxLayout(); col.setSpacing(T.S1)
        # **標題列：Q-ID 貼在標題前面**（2026-10-15 使用者：標籤太顯眼、看不到標題）。
        # 標籤移到最下面一列、小一號 —— 掃清單時眼睛先落在「要做什麼」。
        head = QHBoxLayout(); head.setSpacing(T.S2)
        if it.qid:
            self.lb_qid = QLabel(it.qid)
            self.lb_qid.setToolTip(tr("與匯出的追問表同一個編號"))
            self.lb_qid.setStyleSheet("QLabel { color:%s; font-size:%dpx; font-weight:600; }"
                                      % (T.TEXT_3, T.FS_MD))
            head.addWidget(self.lb_qid, 0, Qt.AlignTop)
        self.lb_title = QLabel(texts["title"])
        self.lb_title.setWordWrap(True)
        self.lb_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f = self.lb_title.font()
        f.setStrikeOut(done)
        self.lb_title.setFont(f)
        self.lb_title.setStyleSheet("QLabel { font-size:%dpx; font-weight:600; color:%s; }"
                                    % (T.FS_MD, T.TEXT_3 if done else T.TEXT))
        head.addWidget(self.lb_title, 1)
        col.addLayout(head)
        if texts.get("action"):
            act = QLabel("<b>%s</b>%s" % (escape(texts["action_cap"]), escape(texts["action"])))
            act.setTextFormat(Qt.RichText)
            act.setWordWrap(True)
            act.setTextInteractionFlags(Qt.TextSelectableByMouse)
            act.setStyleSheet("QLabel { color:%s; font-size:%dpx; }" % (T.TEXT, T.FS_SM))
            col.addWidget(act)
            self.lb_action = act
        # 面向不做成標籤（2026-10-15 使用者：標籤太多），併到理由那一行的開頭。
        why_text = texts.get("why", "")
        if show_aspect and aspect_label:
            why_text = "%s · %s" % (aspect_label, why_text) if why_text else aspect_label
        if why_text:
            why = ClampedLabel("", 2)
            why.shrink = True        # 一行就講完的理由不要留兩行空白
            why.setText(why_text)
            why.setToolTip(texts.get("why_full") or texts["why"])
            why.setStyleSheet("QLabel { color:%s; font-size:%dpx; }" % (T.TEXT_2, T.FS_SM))
            col.addWidget(why)
        # 標籤列（最下面）。依重要性排列時不印重要性：分組標題已經寫了 High／Medium。
        chips = QHBoxLayout(); chips.setSpacing(T.S1)
        chips.setContentsMargins(0, 2, 0, 0)
        if show_sev:
            chips.addWidget(Pill.severity(it.severity))
        chips.addWidget(_type_pill(it.action))
        if it.origin in (cl.ORIGIN_USER, cl.ORIGIN_CUSTOM):
            # 人寫的題目不能被看成 AI 建議（匯出的追問表也另外分一組）。
            mine = Pill(tr("自行新增"), T.TEXT_2, T.GREY_SOFT, bold=False)
            mine.setToolTip(tr("你自己加的題目，不是 AI 建議"))
            chips.addWidget(mine)
        if show_sub:
            chips.addWidget(_sub_pill(it.subscore))
        chips.addStretch(1)
        col.addLayout(chips)
        # 右邊的動作比左邊的文字高時（自己加的題目有四個動作），多出來的高度
        # 放在最下面 —— 不然會被標題吃掉，標題浮在 Q-ID 下面一大段。
        col.addStretch(1)
        l.addLayout(col, 1)

        acts = QVBoxLayout(); acts.setSpacing(0)
        acts.setAlignment(Qt.AlignTop | Qt.AlignRight)
        self.btn_jump = None
        if texts.get("where"):
            # `&` 在按鈕文字裡是快捷鍵記號，「Background & Objective」會畫成
            # 「Background  Objective」—— 要寫成 `&&`。
            self.btn_jump = link_button(tr("前往 %s") % texts["where"].replace("&", "&&"))
            self.btn_jump.clicked.connect(lambda _c=False: on_jump(it))
            acts.addWidget(self.btn_jump, 0, Qt.AlignRight)
        if it.action == ACTION_ASK:
            cp = link_button(tr("複製問句"), tr("貼到訪談筆記或訊息裡"))
            cp.clicked.connect(lambda _c=False: on_copy(texts.get("copy") or texts["action"], cp))
            acts.addWidget(cp, 0, Qt.AlignRight)
        self.btn_swap = None
        self.btn_edit = self.btn_del = None
        if it.origin == cl.ORIGIN_CUSTOM:
            # 自己加的題目：可以改、可以刪；沒有「改成修正 URD」（它本來就是要問人的）。
            if on_edit is not None:
                self.btn_edit = link_button(tr("編輯"), tr("修改這一題的問句、面向或重要性"))
                self.btn_edit.clicked.connect(lambda _c=False: on_edit(it))
                acts.addWidget(self.btn_edit, 0, Qt.AlignRight)
            if on_delete is not None:
                self.btn_del = QPushButton(tr("刪除"))
                self.btn_del.setObjectName("Danger")
                self.btn_del.setCursor(Qt.PointingHandCursor)
                self.btn_del.clicked.connect(lambda _c=False: on_delete(it))
                acts.addWidget(self.btn_del, 0, Qt.AlignRight)
        elif it.origin != cl.ORIGIN_GAP:
            self.btn_swap = link_button(
                tr("改成修正 URD") if it.action == ACTION_ASK else tr("改成問 Stakeholders"),
                tr("AI 判斷錯了就改；改成「問 Stakeholders」會進追問表"))
            self.btn_swap.clicked.connect(lambda _c=False: on_swap(it))
            acts.addWidget(self.btn_swap, 0, Qt.AlignRight)
        l.addLayout(acts, 0)

    def is_done(self) -> bool:
        return self.box.isChecked()


class AnalysisTab(QWidget):
    jump_requested = pyqtSignal(str, str)      # section_key, field_key
    export_strategy = pyqtSignal()
    # 補齊清單變了（勾選、改類型；工作台把專案標成有未存的變更）。
    asked_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[URDDocument] = None
        self.docs = {}
        self.bars = {}
        self._sections = []          # [(key, wrap)]，頁內導覽依這個順序
        self._nav = {}               # key -> RailRow
        self._rows: List[_CheckRow] = []
        self._visited = set()        # 看過的節（閱讀型的步驟靠它算「已完成」）
        self._items: List = []       # 補齊清單（`core.checklist.build`）
        self._asked: List[str] = []  # 手動勾選的項目鍵，就是 `Project.asked` 那一份
        self._f_sub = "all"          # 篩選：對應評分
        self._f_type = "all"         # 篩選：類型
        self._group = "sev"          # 排列：sev（依重要性）／aspect（依面向）
        self._hide_done = False
        self.bar_links = {}
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        # **外框跟 URD 分頁一模一樣**（2026-10-15 使用者要求兩頁的導覽一致）：
        # 一圈 12px 邊距、裡面一張 `Card`，導覽列與捲動區都在那張卡片裡。
        outer.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        outer.setSpacing(0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 永遠保留捲軸軌道：導覽列在捲動區外面，要跟裡面的欄切齊，
        # 捲軸時有時無的話兩者會差半個捲軸寬（§6.9 同一個坑）。
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.scroll = scroll
        # 步驟導覽改成左側直排（跟 URD 分頁的「章節」同一個形狀，2026-10-14
        # 使用者建議）：四步一眼看完、狀態一直在視線裡，而且不佔垂直空間。
        frame = QFrame()
        frame.setObjectName("Card")
        body = QHBoxLayout(frame)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_nav())
        outer.addWidget(frame, 1)
        holder, self.column, lay = reading_column(T.ANALYSIS_MAX)
        self._holder = holder

        # ======== 審查總覽 Review Overview ========
        # **沒有頁首大標**（2026-10-15）：跟 URD 分頁一樣，畫面從第一節的標題
        # 開始，序號在左邊的導覽列。導讀是這一節的 ⓘ（`lb_intro`）。
        titles = {k: bilingual(zh, en) for k, zh, en in nav_items()}
        _w, sl0, self.lb_intro = self._section(lay, "overview", titles["overview"], "",
                                               narrow=True)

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
            # 分數底下只留「誰算的」一行；一句話說明併進評分依據，按 ⓘ 或
            # 「查看評分依據」才展開（2026-10-14 第二輪：分數卡片的字太多）。
            bar = MiniBar(_subscore_name(key))
            bar.set_glyph(SUBSCORE_GLYPH[key])
            bar.set_help(tr(SUBSCORE_HELP.get(key, desc)))
            self.bars[key] = bar
            # 「待補 N 項」：點了把補齊清單篩成這一項（分數 → 清單是雙向的）。
            # 跟「AI 評估／本地計算」同一行。
            lk = link_button("", tr("在補齊清單裡只看這一項的扣分"))
            lk.setStyleSheet("QPushButton#Link { padding: 0px 4px; }")
            lk.clicked.connect(lambda _c=False, k=key: self.show_checklist(sub=k))
            bar.add_meta_widget(lk)
            self.bar_links[key] = lk
            grid.addWidget(bar, i // 2, i % 2)
        grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)
        # 評分依據在每一項的 ⓘ 裡（點一下開小視窗）。舊版另有一顆「查看評分
        # 依據」把四段一次攤開 —— ⓘ 改成小視窗之後它就是重複的入口。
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

        # **沒有「建議下一步」**（2026-10-15 使用者：補齊清單已經很清楚）。
        # 它列的最嚴重三項、處理進度、匯出追問表，補齊清單都有，而且多一處
        # 講同一件事只會讓人分不出該看哪一個。

        # ======== 2. 補齊清單 Action Checklist ========
        btn = QPushButton(tr("匯出追問表"))
        btn.setObjectName("Secondary")
        btn.setToolTip(tr("把「問 Stakeholders」的項目匯出成可以帶去訪談、填完再丟回 Upload 的追問表"))
        btn.clicked.connect(self.export_strategy.emit)
        _w, slc, self.lb_check_sub = self._section(
            lay, "checklist", titles["checklist"], tr(
                "修正 URD：素材已有答案，直接改\n"
                "問 Stakeholders：要問人，會進追問表"),
            right=btn, narrow=True)
        prog = QHBoxLayout(); prog.setSpacing(T.S3)
        self.lb_progress = label("", "Muted")
        prog.addWidget(self.lb_progress, 0)
        self.prog_bar = _Bar()
        prog.addWidget(self.prog_bar, 1)
        # 自己加題目（2026-11-06）：HR 知道很多 AI 不知道的事，那些題目要能跟
        # AI 的題目一起進追問表。
        self.btn_add_q = QPushButton(tr("新增題目"))
        self.btn_add_q.setObjectName("Secondary")
        self.btn_add_q.setToolTip(tr("自己加一題要問 Stakeholders 的問題，會一起進追問表"))
        self.btn_add_q.clicked.connect(self._open_add_question)
        prog.addWidget(self.btn_add_q, 0)
        slc.addLayout(prog)
        slc.addWidget(self._build_filters())
        self.q_form = self._build_question_form()
        self.q_form.setVisible(False)
        slc.addWidget(self.q_form)
        self.check_holder = QVBoxLayout()
        self.check_holder.setSpacing(0)
        slc.addLayout(self.check_holder)
        # 回填的追問表（上一輪的答案）：本地算的已回答數，放在清單後面。
        self.qa_holder = QVBoxLayout()
        self.qa_holder.setSpacing(T.S2)
        slc.addLayout(self.qa_holder)

        # ======== 4. 可能解法與交付建議 ========
        # **整段隱藏，不是顯示一個空狀態。** 舊專案檔沒有這一段 —— 給他一句
        # 「本次未產出」只會讓他以為東西壞了。導覽列與下一步的那一顆也一起藏。
        tag = Pill(tr("AI 推測"), "#FFFFFF", T.TEXT_2)
        tag.setToolTip(tr("訪談裡沒有人講過，也無法點回逐字稿"))
        self.sol_wrap, sol_lay, _sub = self._section(
            lay, "solution", titles["solution"], "", right=tag, narrow=True)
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
        body.addWidget(scroll, 1)
        # **不要接 lambda、不要用無主的 `QTimer.singleShot`。** 換縮放時整個
        # 視窗會重建，捲軸在銷毀途中還會發 rangeChanged —— 接到 lambda 的話
        # 它會呼叫一個已經拆了一半的分頁，整個程式 access violation
        # （uitest_readability 縮放 1.3 那一輪實測）。接 bound method、
        # 計時器掛在自己底下，物件一銷毀連線就跟著斷。
        self._nav_timer = QTimer(self)
        self._nav_timer.setSingleShot(True)
        self._nav_timer.setInterval(0)
        self._nav_timer.timeout.connect(self._sync_nav)
        # 勾選、改類型、換篩選之後重排清單：**一律延到下一輪**。按下去的那顆
        # 按鈕／勾選框就在清單裡，當場重建等於在它自己的事件裡把它砍掉（鐵則 14）。
        self._list_timer = QTimer(self)
        self._list_timer.setSingleShot(True)
        self._list_timer.setInterval(0)
        self._list_timer.timeout.connect(self._render_list)
        self._form_timer = QTimer(self)
        self._form_timer.setSingleShot(True)
        self._form_timer.setInterval(0)
        self._form_timer.timeout.connect(self._reveal_question_form)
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
        # 節的說明是標題最後一個字後面的 ⓘ（`InlineInfo`），不是一行灰字。
        tl = _head(title)
        sub = InlineInfo(tl, subtitle)
        head.addWidget(tl, 1)
        if right is not None:
            head.addWidget(right, 0, Qt.AlignVCenter)
        v.addLayout(head)
        v.addWidget(spacer(T.S1))
        body = QVBoxLayout()
        body.setSpacing(T.S3)
        v.addLayout(body)
        lay.addWidget(wrap)
        self._sections.append((key, wrap))
        return wrap, body, sub

    # -- 流程導覽 --------------------------------------------------------
    def _build_nav(self) -> QWidget:
        """左側導覽：**跟 URD 分頁的「章節」同一個元件**（`common.NavRail`／
        `RailRow`，2026-10-15 使用者要求）。序號（淡）＋進度圈＋標題，
        中文介面多一行英文名。目前那一節主色淺底。"""
        rail = NavRail(tr("章節"))
        zh = i18n.current().startswith("zh")
        for i, (key, text, en) in enumerate(nav_items()):
            row = RailRow(i, text if zh else en, en if zh else "")
            row.clicked.connect(lambda k=key: self.scroll_to(k))
            rail.add_row(row)
            self._nav[key] = row
        rail.finish()
        self._nav["overview"].set_active(True)
        self._paint_nav()
        return rail

    def _set_current(self, key: str):
        for k, row in self._nav.items():
            row.set_active(k == key)
        self._paint_nav()

    def nav_state(self, key: str) -> str:
        """done / current / todo。

        **「已完成」要是真的做完了，不是捲過去了**：審查總覽與可能解法是閱讀
        —— 看過就算；補齊清單：每一項都勾了（自動或手動）。
        """
        if key in self._nav and self._nav[key].isChecked():
            return "current"
        if key == "checklist":
            its = self._items
            return "done" if its and all(self.is_done(i) for i in its) else "todo"
        return "done" if key in self._visited else "todo"

    def nav_ratio(self, key: str) -> float:
        """導覽列進度圈的比例。補齊清單是「處理了幾項」，其他是看過沒有。"""
        if key == "checklist":
            its = self._items
            if not its:
                return 1.0 if key in self._visited else 0.0
            return sum(1 for i in its if self.is_done(i)) / float(len(its))
        return 1.0 if key in self._visited or self.nav_state(key) == "done" else 0.0

    def _paint_nav(self, *_a):
        tips = {"done": tr("已完成"), "current": tr("目前"), "todo": tr("待處理")}
        for key, row in self._nav.items():
            row.dot.set_ratio(self.nav_ratio(key))
            row.setToolTip(tips[self.nav_state(key)])

    def _section_top(self, wrap) -> int:
        return wrap.mapTo(self._holder, QPoint(0, 0)).y()

    def scroll_to(self, key: str):
        wrap = dict(self._sections).get(key)
        if wrap is None or wrap.isHidden():
            return
        self.scroll.verticalScrollBar().setValue(self._section_top(wrap))
        # 最後一節常常捲不到頂（下面沒有內容了），`_sync_nav` 會判成別節 ——
        # 使用者剛按的那一顆要亮著。
        self._visited.add(key)
        self._set_current(key)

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
        if cur:
            self._visited.add(cur)
        if cur and not self._nav[cur].isChecked():
            self._set_current(cur)
        else:
            self._paint_nav()

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    def set_document(self, doc: URDDocument, solution=None, docs=None, asked=None):
        """`docs` 是 `Project.docs()`（正典文字），用來算回填追問表每一題的狀態。
        `asked` 是 `Project.asked`：補齊清單手動勾選的項目鍵。**直接改那一份
        list**（不複製），存檔時就會跟著專案檔走。"""
        self.doc = doc
        self.docs = dict(docs or {})
        self._asked = asked if asked is not None else []
        a = doc.analysis
        has_iv = doc.has_interview()
        self.score_card.setVisible(has_iv)
        self.no_iv.setVisible(not has_iv)
        self.lb_intro.setText(tr(
            "AI 對這份 URD 的評分；要補的事見補齊清單") if has_iv else tr(
            "本次沒有訪談，無法評分；帶補齊清單去訪談後重跑"))

        self.ring.set_value(a.total)
        from .widgets.common import rich_body
        self.lb_summary.setText(rich_body(a.summary or tr("尚無評語。")))
        self._clear(self.summary_holder)
        self.summary_holder.addWidget(_summary(a.summary or tr("尚無評語。"), 2, wide=True))

        self._close_question_form()
        self._items = cl.build(doc)
        self._render_list()
        self._clear(self.qa_holder)
        self._fill_answered(doc)
        self._fill_solution(solution)
        self.refresh_progress()
        # 節的可見性剛變過，等版面排好再量（同一輪量到的是舊位置）。
        self._nav_timer.start()

    # -- 進度（URD 一改就重算，`MainWindow._on_doc_changed` 呼叫）------------
    def _auto_done(self, it) -> bool:
        """這一項指到的地方，**人已經處理過了嗎**：那一欄改過或標為已確認。
        只適用於「修正 URD」與本地缺口 —— 要問人的事，改了欄位不代表問過了。
        指到整個章節的話，那一節的每一欄都要處理過；需求章節看每一條需求。
        純本地判斷 —— 不問 AI「這樣算不算修好了」。"""
        doc = self.doc
        if doc is None or (it.action == ACTION_ASK and it.origin != cl.ORIGIN_GAP):
            return False
        done = (ST_EDITED, ST_CONFIRMED)
        fk = str(it.field_key or "").strip()
        if fk in doc.fields:
            return doc.fields[fk].status in done
        if it.origin == cl.ORIGIN_GAP:
            return False
        sk = it.section
        if sk in ("req_list", "req_detail"):
            return bool(doc.requirements) and all(r.status in done for r in doc.requirements)
        spec = SECTION_BY_KEY.get(sk)
        if spec is None or not spec.fields:
            return False
        fs = [doc.fields.get(f.key) for f in spec.fields if doc.fields.get(f.key) is not None]
        return bool(fs) and all(f.status in done for f in fs)

    def is_done(self, it) -> bool:
        return self._auto_done(it) or it.key in self._asked

    def refresh_progress(self):
        """處理進度、評分條旁的待補數、勾選框、導覽的完成狀態。URD 一改就重算。"""
        its = self._items
        n_done = sum(1 for i in its if self.is_done(i))
        self.lb_progress.setText(tr("已處理 %d / %d") % (n_done, len(its)))
        self.prog_bar.set_value(n_done, len(its))
        self.prog_bar.setVisible(bool(its))
        a = self.doc.analysis if self.doc is not None else None
        for key, _t, _d in QUALITY_SUBSCORES:
            v = a.subscores.get(key, 0) if a is not None else 0
            n_open = sum(1 for i in its if i.subscore == key and not self.is_done(i))
            n_all = sum(1 for i in its if i.subscore == key)
            self.bars[key].set_value(v)
            self.bars[key].set_meta(self._meta_for(key, v, n_all))
            lk = self.bar_links[key]
            lk.setText(tr("待補 %d 項 ›") % n_open if n_open else "")
            lk.setVisible(bool(n_open))
        # 勾選框跟著重算（自動勾的那幾項）。清單本身沒變，不必整個重建。
        stale = False
        for r in self._rows:
            try:
                if r.box.isChecked() != self.is_done(r.item):
                    stale = True
            except RuntimeError:
                pass
        if stale:
            self._list_timer.start()
        self._refresh_chips()
        self._paint_nav()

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
        row = QHBoxLayout(); row.setSpacing(T.S3)
        known = sp.route in sc.keys() or sp.route == sol.CLARIFY
        if known:
            # **一個路線名稱＋一行「誰來做」**（2026-10-15 使用者：三個標籤太多）。
            # 舊版是路線 pill＋標籤 pill＋「可用：」一列工具 pill，三個講的其實是
            # 路線、誰來做、細項。圖示是路線的分類；選中的路線用靛色底，
            # 回到需求釐清用灰色。**不印「路線 N」**：那是分流的內部編號。
            row.addWidget(self._route_badge(sp.route, sp.route != sol.CLARIFY), 0, Qt.AlignTop)
            col = QVBoxLayout(); col.setSpacing(2)
            name = QLabel(sc.label(sp.route, lang))
            nf = name.font()
            nf.setPixelSize(T.FS_LG)
            nf.setBold(True)
            name.setFont(nf)
            name.setStyleSheet("QLabel { font-size:%dpx; font-weight:700; color:%s; }"
                               % (T.FS_LG, T.TEXT))
            col.addWidget(name)
            if sc.tag(sp.route, lang):
                col.addWidget(label(sc.tag(sp.route, lang), "Muted"))
            row.addLayout(col, 1)
        else:
            # AI 挑了清單外的值（舊格式）。**明講歸不了類並附上原文**，不要硬塞
            # 一個看起來合理的分類 —— 猜錯的話使用者會照著去找錯的人。
            row.addWidget(Pill(tr("歸不了類"), T.TEXT_2, T.GREY_SOFT, bold=False))
            if sp.route_raw:
                row.addWidget(Pill.plain(tr("AI 回的是「%s」") % sp.route_raw))
        row.addStretch(1)
        hl.addLayout(row)
        # 「可用：系統優化、IT System Change…」那一列不印了（2026-10-15 使用者）。
        # AI 點名的工具仍然存在 `sp.options`，PRD 交接註記照樣帶給下游。
        # **例外是「必須點名工具」的路線**（AI 自助、使用既有工具）：那裡點名的是
        # 一個找得到的具體工具，使用者要知道去找哪一個（2026-10-16 使用者）。
        tools = [sc.option_label(o, lang) for o in sp.options
                 if known and sc.option_route(o) == sp.route
                 and any(r.key == sp.route and r.require_option for r in sc.routes)]
        if tools:
            tl = label(tr("建議工具：%s") % "、".join(tools), "Body")
            tl.setWordWrap(True)
            hl.addWidget(tl)
        phases = sc.phases(sp.route, lang)
        if phases:
            ph = label(tr("進行方式：%s") % "　→　".join(phases), "Faint")
            ph.setWordWrap(True)
            hl.addWidget(ph)
        if sp.route_reason:
            hl.addWidget(_summary(sp.route_reason, 2, wide=True))
        # **不印「下一步：找 HRDS…」**：那是每一條路線固定的一句話（查表），
        # 跟這一份需求本身無關，使用者讀到的是一段制式說明（2026-10-14 回報）。
        # 它仍然在 PRD 交接註記裡（`as_handoff` 的 route_owner），給下游看。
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

        # **只讀的內容不要一點一個框**（2026-10-14 使用者：使用者只瀏覽、不編輯）。
        # 「建議的做法」與「業界參考」放同一張卡片、分兩小節 —— 不合併成一張清單：
        # 一個是我們建議的、一個是別人怎麼做，混在一起就分不出哪一句有多少分量。
        if sp.approach or sp.practices:
            self.sol_holder.addWidget(self._list_card(
                tr("做法"),
                [(tr("建議的做法"), sp.approach, True),
                 (tr("業界參考"), sp.practices, False)]))
        if sp.ai_opportunities:
            self.sol_holder.addWidget(self._ai_card(sp.ai_opportunities, lang))
        if sp.constraints:
            self.sol_holder.addWidget(self._list_card(
                tr("相關的公司環境限制"), [("", sp.constraints, False)]))

    @staticmethod
    def _route_badge(route: str, on: bool, size: int = 0) -> QWidget:
        """路線圖示：圓角方塊裡一個單色線條圖示。選中靛色、其他灰色。"""
        size = size or T.sp(32)
        f = QFrame()
        f.setObjectName("RouteBadge")
        f.setFixedSize(size, size)
        f.setStyleSheet("QFrame#RouteBadge { background:%s; border:none; border-radius:%dpx; }"
                        % (T.INDIGO_SOFT if on else T.GREY_SOFT, T.R_INPUT))
        lay = QHBoxLayout(f)
        lay.setContentsMargins(0, 0, 0, 0)
        g = Glyph(ROUTE_GLYPH.get(route, "clarify"), T.INDIGO if on else T.TEXT_2,
                  int(size * 0.56))
        lay.addWidget(g, 0, Qt.AlignCenter)
        return f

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
        # 三條整體原則（正式方案優先…）不印：那是分流的規則，不是這份需求的
        # 結論，使用者看了也不會改變任何決定（2026-10-14 使用者回報）。
        l.addWidget(_caption(tr("分流判斷（依序，第一個「是」就是路線）")))
        by = {t["route"]: t for t in sp.triage}
        decided = False
        for r in sc.routes:
            t = by.get(r.key)
            if t is None:
                continue
            ans = t.get("answer", "")
            rw = QHBoxLayout(); rw.setSpacing(T.S2)
            is_pick = ans == sol.YES and r.key == sp.route
            # 序號換成路線的圖示（跟結論卡片同一組），採用的那一條靛色底。
            rw.addWidget(self._route_badge(r.key, is_pick, T.sp(26)), 0, Qt.AlignTop)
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
    def _list_card(title: str, groups) -> QWidget:
        """一張卡片、幾個小節；每一點是一行字（編號或圓點），不是一個框。"""
        f = _framed("SolList", T.SURFACE, T.BORDER, T.R_CARD)
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S4, T.S3, T.S4, T.S3)
        l.setSpacing(T.S2)
        l.addWidget(_caption(title))
        first = True
        for sub, items, numbered in groups:
            if not items:
                continue
            if sub:
                if not first:
                    l.addWidget(hline())
                st = QLabel(sub)
                st.setStyleSheet("color:%s; font-size:%dpx; font-weight:600;"
                                 % (T.TEXT, T.FS_SM))
                l.addWidget(st)
            first = False
            for i, it in enumerate(items, 1):
                row = QHBoxLayout(); row.setSpacing(T.S2)
                if numbered:
                    n = QLabel("%d." % i)
                    n.setFixedWidth(T.sp(18))
                    n.setStyleSheet("color:%s; font-size:%dpx; font-weight:600;"
                                    % (T.PRIMARY, T.FS_MD))
                    row.addWidget(n, 0, Qt.AlignTop)
                else:
                    row.addWidget(StatusIcon("dot", T.TEXT_3, size=T.sp(18)), 0, Qt.AlignTop)
                t = QLabel(it)
                t.setWordWrap(True)
                # 卡片寬度就是行寬（1040 ≈ 65 字）：封頂 760 的話右邊留一大塊白。
                t.setMaximumWidth(T.CARD_MAX)
                t.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_MD))
                # 文字吃滿這一列（上限就是卡片寬）。不給 stretch 的話會換行的 QLabel
                # 只拿最小寬度，整段被擠成一條窄欄（截圖抓到）。
                row.addWidget(t, 1)
                l.addLayout(row)
        return f

    @staticmethod
    def _ai_card(items, lang) -> QWidget:
        """導入 AI 可能性：每一段一個「高／中／低」chip ＋ 哪一段 ＋ 一句原因。"""
        from core import solution as sol
        f = _framed("SolAi", T.SURFACE, T.BORDER, T.R_CARD)
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S4, T.S3, T.S4, T.S3)
        l.setSpacing(T.S2)
        l.addWidget(_caption(tr("導入 AI 可能性")))
        colors = {"high": (T.GREEN, T.GREEN_SOFT), "medium": (T.AMBER, T.AMBER_SOFT),
                  "low": (T.TEXT_2, T.GREY_SOFT)}
        en = str(lang or "").lower().startswith("en")
        order = {"high": 0, "medium": 1, "low": 2, "": 3}
        for it in sorted(items, key=lambda x: order.get(x.get("level", ""), 3)):
            row = QHBoxLayout(); row.setSpacing(T.S2)
            lv = it.get("level", "")
            if lv in colors:
                fg, bg = colors[lv]
                pill = Pill(sol.AI_LEVEL_LABEL[lv][1 if en else 0], fg, bg)
                # 寬度固定在「最寬的那個等級」，字置中 —— 以前寫死 32px 比 pill
                # 自己的內距還窄，「低」被擠歪（2026-10-14 回報）。
                w = max(Pill(sol.AI_LEVEL_LABEL[k][1 if en else 0], fg, bg).sizeHint().width()
                        for k in sol.AI_LEVELS)
                pill.setFixedWidth(w)
                pill.setAlignment(Qt.AlignCenter)
                row.addWidget(pill, 0, Qt.AlignTop)
            col = QVBoxLayout(); col.setSpacing(1)
            p = QLabel(it.get("part", ""))
            p.setWordWrap(True)
            p.setStyleSheet("color:%s; font-size:%dpx; font-weight:600;" % (T.TEXT, T.FS_MD))
            col.addWidget(p)
            if it.get("reason"):
                r = QLabel(it["reason"])
                r.setWordWrap(True)
                r.setMaximumWidth(T.CARD_MAX)
                r.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_2, T.FS_SM))
                col.addWidget(r)
            row.addLayout(col, 1)
            l.addLayout(row)
        return f

    # -- 補齊清單 --------------------------------------------------------
    def _build_filters(self) -> QWidget:
        """三列篩選：對應評分／類型／排列（＋隱藏已處理）。按鈕是 `Pill`
        （可勾選、互斥）—— 同一套樣式在流程圖編輯器裡也是「模式開著」。"""
        box = _framed("Filters", T.SURFACE_ALT, "", T.R_INPUT)
        v = QVBoxLayout(box)
        v.setContentsMargins(T.S3, T.S2, T.S3, T.S2)
        v.setSpacing(T.S2)
        self._chips = {}

        def row(caption, options, slot, extra=None):
            h = QHBoxLayout(); h.setSpacing(T.S1)
            cap = label(caption, "Faint")
            cap.setFixedWidth(T.sp(64))
            h.addWidget(cap)
            grp = QButtonGroup(box)
            grp.setExclusive(True)
            for key, text in options:
                b = QPushButton(text)
                b.setObjectName("Pill")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _c=False, k=key: slot(k))
                g = SUBSCORE_GLYPH.get(key) or {ACTION_EDIT: "edit", ACTION_ASK: "ask"}.get(key)
                if g:
                    # 圖示不比字高（13px＝FS_SM），不然有圖示的鈕會比「全部」高。
                    b.setIcon(glyph_icon(g, T.TEXT_2, T.sp(13)))
                    b.setIconSize(QSize(T.sp(13), T.sp(13)))
                grp.addButton(b)
                h.addWidget(b)
                self._chips[(caption, key)] = b
            h.addStretch(1)
            if extra is not None:
                h.addWidget(extra)
            v.addLayout(h)

        subs = [("all", tr("全部"))] + [(k, _subscore_short(k)) for k, _t, _d in QUALITY_SUBSCORES]
        subs.append((cl.SUB_OTHER, tr("其他")))
        self._sub_caps = dict(subs)
        row(tr("對應評分"), subs, self._set_sub)
        self._type_caps = {"all": tr("全部"), ACTION_EDIT: tr("修正 URD"),
                           ACTION_ASK: tr("問 Stakeholders")}
        row(tr("類型"), list(self._type_caps.items()), self._set_type)
        self.chk_hide = QCheckBox(tr("隱藏已處理"))
        self.chk_hide.toggled.connect(self._set_hide)
        row(tr("排列"), [("sev", tr("依重要性")), ("aspect", tr("依面向"))], self._set_group,
            self.chk_hide)
        return box

    def _set_sub(self, k):
        self._f_sub = k
        self._list_timer.start()

    def _set_type(self, k):
        self._f_type = k
        self._list_timer.start()

    def _set_group(self, k):
        self._group = k
        self._list_timer.start()

    def _set_hide(self, on):
        self._hide_done = bool(on)
        self._list_timer.start()

    def show_checklist(self, sub: str = "all", kind: str = "all"):
        """從評分條的「待補 N 項」過來：篩成那一項並捲到清單。"""
        self._f_sub, self._f_type = sub, kind
        self._render_list()
        self.scroll_to("checklist")

    def _visible(self, it) -> bool:
        return ((self._f_sub == "all" or it.subscore == self._f_sub)
                and (self._f_type == "all" or it.action == self._f_type)
                and not (self._hide_done and self.is_done(it)))

    def _refresh_chips(self):
        """每一顆篩選鈕上的數字＝套用其他兩個篩選之後，這一類還有幾項。"""
        if not hasattr(self, "_chips"):
            return
        its = [i for i in self._items if not (self._hide_done and self.is_done(i))]
        cap_sub, cap_type, cap_grp = tr("對應評分"), tr("類型"), tr("排列")
        for (cap, key), b in self._chips.items():
            if cap == cap_sub:
                n = sum(1 for i in its if (key == "all" or i.subscore == key)
                        and (self._f_type == "all" or i.action == self._f_type))
                b.setText("%s %d" % (self._sub_caps[key], n))
                b.setChecked(key == self._f_sub)
                if key in SUBSCORE_GLYPH:
                    b.setIcon(glyph_icon(SUBSCORE_GLYPH[key],
                                         T.PRIMARY if key == self._f_sub else T.TEXT_2, T.sp(13)))
            elif cap == cap_type:
                n = sum(1 for i in its if (key == "all" or i.action == key)
                        and (self._f_sub == "all" or i.subscore == self._f_sub))
                b.setText("%s %d" % (self._type_caps[key], n))
                b.setChecked(key == self._f_type)
                if key in (ACTION_EDIT, ACTION_ASK):
                    b.setIcon(glyph_icon("edit" if key == ACTION_EDIT else "ask",
                                         T.PRIMARY if key == self._f_type else T.TEXT_2, T.sp(13)))
            elif cap == cap_grp:
                b.setChecked(key == self._group)

    def _where(self, it) -> str:
        if not it.section:
            return ""
        if it.origin == cl.ORIGIN_GAP and it.field_label:
            return it.field_label
        return _target_name(it.section, it.field_key)

    def _item_texts(self, it) -> dict:
        """一項在畫面上的文字。缺口的標題是我們自己組的（跟著介面語系），
        AI 項目照 AI 寫的。"""
        if it.origin == cl.ORIGIN_GAP:
            title = (tr("%s：沒有內容") if it.gap_kind == "missing"
                     else tr("%s：只有參考文件佐證")) % it.field_label
            ask = it.question or tr("請受訪者說明「%s」的實際情況") % it.field_label
            return {"title": title, "action_cap": tr("問："), "action": ask, "copy": ask,
                    "why": it.detail, "where": self._where(it)}
        copy = ""
        if it.action == ACTION_ASK:
            cap, act = tr("問："), it.question or it.title
            copy = act
            if act == it.title:
                act = ""         # 追問題目本身就是標題，不要同一句印兩次
        else:
            cap, act = tr("怎麼改："), it.remedy
        why = it.detail
        full = "\n\n".join(x for x in (it.detail, it.impact and tr("不補的話：") + it.impact) if x)
        return {"title": it.title, "action_cap": cap, "action": act, "copy": copy, "why": why,
                "why_full": full, "where": self._where(it)}

    def _render_list(self):
        """依篩選與排列重建清單。**只在延後的那一輪呼叫**（`_list_timer`），
        或是 set_document 這種不在清單自己事件裡的地方。"""
        self._clear(self.check_holder)
        self._rows = []
        its = self._items
        if not its:
            self.check_holder.addWidget(EmptyState(
                tr("沒有待補項目"),
                tr("每個必填欄位都有訪談佐證，AI 也沒有提出要補的地方。"), kind="done"))
            self._refresh_chips()
            return
        from core import aspect as asp
        sc = asp.scheme()
        ui_lang = i18n.current()
        shown = [i for i in its if self._visible(i)]
        if not shown:
            self.check_holder.addWidget(label(tr("這個條件下沒有項目。"), "Faint"))
        if self._group == "aspect":
            groups = [(sc.label(a.key, ui_lang), [i for i in shown if i.aspect == a.key])
                      for a in sc.aspects]
        else:
            groups = [(T.SEVERITY_COLORS[k][2], [i for i in shown if i.severity == k])
                      for k in (cl.SEV_HIGH, cl.SEV_MEDIUM, cl.SEV_LOW)]
        for name, rows in groups:
            if not rows:
                continue
            rows = sorted(rows, key=lambda i: (self.is_done(i), cl.SEV_ORDER[i.severity]))
            left = sum(1 for i in rows if not self.is_done(i))
            self.check_holder.addWidget(self._sub_header(
                tr("%s　%d 待處理 · 共 %d") % (name, left, len(rows))))
            for it in rows:
                r = _CheckRow(it, self._item_texts(it), self.is_done(it), self._auto_done(it),
                              show_sub=self._f_sub == "all",
                              show_aspect=self._group != "aspect",
                              aspect_label=sc.label(it.aspect, ui_lang),
                              on_toggle=self._toggle_done, on_jump=self._jump_item,
                              on_copy=self._copy, on_swap=self._swap_action,
                              show_sev=self._group != "sev",
                              on_edit=self._open_edit_question,
                              on_delete=self._delete_question)
                self._rows.append(r)
                self.check_holder.addWidget(r)
        self._refresh_chips()

    def _toggle_done(self, it, on: bool):
        if self._auto_done(it):
            return
        if on and it.key not in self._asked:
            self._asked.append(it.key)
        elif not on and it.key in self._asked:
            self._asked.remove(it.key)
        self.asked_changed.emit()
        self._list_timer.start()
        self.refresh_progress()

    def _jump_item(self, it):
        if it.section:
            self.jump_requested.emit(it.section, it.field_key)

    def _swap_action(self, it):
        """AI 判斷錯了：修正 URD ⇄ 問 Stakeholders。存在那則建議本身
        （`Suggestion.action`），所以重開專案還在，匯出的追問表也跟著變。"""
        new = ACTION_EDIT if it.action == ACTION_ASK else ACTION_ASK
        if not cl.set_action(it, new):
            return
        # Q-ID 會跟著重排（追問表少一題或多一題），整份清單重算。
        self._items = cl.build(self.doc)
        self.asked_changed.emit()
        self._list_timer.start()
        self.refresh_progress()
        toast(self, tr("已改成「問 Stakeholders」") if new == ACTION_ASK
              else tr("已改成「修正 URD」"))

    # -- 自己加的題目（2026-11-06）--------------------------------------------
    def _build_question_form(self) -> QWidget:
        """就地展開的輸入區（不開對話框）：問句、面向、重要性、對應章節（選填）。
        新增與編輯共用；`self._editing` 是正在編輯的那一題，None 就是新增。"""
        box = _framed("QForm", T.SURFACE, T.BORDER, T.R_INPUT)
        v = QVBoxLayout(box)
        v.setContentsMargins(T.S4, T.S3, T.S4, T.S3)
        v.setSpacing(T.S2)
        self.lb_q_form = QLabel()
        self.lb_q_form.setStyleSheet("QLabel { font-size:%dpx; font-weight:600; color:%s; }"
                                     % (T.FS_MD, T.TEXT))
        v.addWidget(self.lb_q_form)
        self.q_text = edit_box("", rows=2, min_rows=2)
        # 一題通常一兩句話；URD 欄位用的輸入框預設很高，這裡封頂在約三行。
        self.q_text.setMaximumHeight(T.sp(96))
        self.q_text.setPlaceholderText(tr("要問什麼？例如：核准超過兩層時，誰有最後決定權？"))
        v.addWidget(self.q_text)
        grid = QGridLayout()
        grid.setHorizontalSpacing(T.S3)
        grid.setVerticalSpacing(T.S1)
        self.q_aspect, self.q_sev, self.q_section = QComboBox(), QComboBox(), QComboBox()
        caps = ((tr("面向"), self.q_aspect), (tr("重要性"), self.q_sev),
                (tr("對應章節（選填）"), self.q_section))
        for col, (cap, combo) in enumerate(caps):
            grid.addWidget(label(cap, "Faint"), 0, col)
            grid.addWidget(combo, 1, col)
            grid.setColumnStretch(col, 1)
        v.addLayout(grid)
        self.lb_q_err = label("", "Faint")
        self.lb_q_err.setStyleSheet("QLabel { color:%s; }" % T.RED)
        self.lb_q_err.setVisible(False)
        v.addWidget(self.lb_q_err)
        foot = QHBoxLayout(); foot.setSpacing(T.S2)
        foot.addStretch(1)
        # **這一頁沒有 Primary**（沒有非按不可的那一顆，`uitest_analysis` 守著）：
        # 儲存用 Secondary、取消用 Link，兩者一眼分得開。
        self.btn_q_cancel = link_button(tr("取消"))
        self.btn_q_cancel.clicked.connect(self._close_question_form)
        self.btn_q_save = QPushButton()
        self.btn_q_save.setObjectName("Secondary")
        self.btn_q_save.clicked.connect(self._save_question)
        foot.addWidget(self.btn_q_cancel)
        foot.addWidget(self.btn_q_save)
        self.btn_q_save.setText(tr("加入清單"))      # 先放字，等高才量得準
        _equal_height(self.btn_q_cancel, self.btn_q_save)
        v.addLayout(foot)
        self._editing = None
        return box

    def _fill_question_combos(self, cq=None):
        """選項在打開的當下才組（介面語系可能換過；面向詞彙表是 config）。"""
        from core import aspect as asp
        sc = asp.scheme()
        ui_lang = i18n.current()
        self.q_aspect.clear()
        for a in sc.aspects:
            self.q_aspect.addItem(sc.label(a.key, ui_lang), a.key)
        self.q_sev.clear()
        for k in (cl.SEV_HIGH, cl.SEV_MEDIUM, cl.SEV_LOW):
            self.q_sev.addItem(T.SEVERITY_COLORS[k][2], k)
        self.q_section.clear()
        self.q_section.addItem(tr("不指定"), "")
        for sp in SECTIONS:
            self.q_section.addItem(_section_title(sp.key), sp.key)

        def pick(combo, value, default):
            i = combo.findData(value)
            combo.setCurrentIndex(i if i >= 0 else max(0, combo.findData(default)))
        pick(self.q_aspect, cq.aspect if cq else "", asp.OTHER)
        pick(self.q_sev, cq.severity if cq else "", cl.SEV_MEDIUM)
        pick(self.q_section, cq.section if cq else "", "")

    def _open_add_question(self):
        if self.doc is None:
            return
        self._editing = None
        self.lb_q_form.setText(tr("新增追問題目"))
        self.btn_q_save.setText(tr("加入清單"))
        self.q_text.setPlainText("")
        self._fill_question_combos()
        self._show_question_form()

    def _open_edit_question(self, it):
        cq = it.ref
        if self.doc is None or not any(q is cq for q in self.doc.custom_questions):
            return
        self._editing = cq
        self.lb_q_form.setText(tr("編輯題目 %s") % it.qid)
        self.btn_q_save.setText(tr("儲存"))
        self.q_text.setPlainText(cq.question)
        self._fill_question_combos(cq)
        self._show_question_form()

    def _show_question_form(self):
        self.lb_q_err.setVisible(False)
        self.q_form.setVisible(True)
        self.q_text.setFocus()
        # 從清單底下按「編輯」時，輸入區在畫面外 —— 下一輪（版面排好之後）捲過去。
        # 計時器掛在自己底下（鐵則 14：不用無主的 singleShot）。
        self._form_timer.start()

    def _reveal_question_form(self):
        try:
            self.scroll.ensureWidgetVisible(self.q_form, 0, T.S5)
        except RuntimeError:
            pass

    def _close_question_form(self):
        self._editing = None
        if hasattr(self, "q_form"):
            self.q_form.setVisible(False)

    def _save_question(self):
        if self.doc is None:
            return
        text = " ".join(self.q_text.toPlainText().split())
        if not text:
            self.lb_q_err.setText(tr("請先寫下要問的問題。"))
            self.lb_q_err.setVisible(True)
            return
        aspect = self.q_aspect.currentData() or ""
        sev = self.q_sev.currentData() or cl.SEV_MEDIUM
        section = self.q_section.currentData() or ""
        if self._editing is not None:
            cq = self._editing
            cq.question, cq.aspect, cq.severity, cq.section = text, aspect, sev, section
            msg = tr("已更新題目")
        else:
            self.doc.add_custom_question(text, aspect=aspect, severity=sev, section=section)
            # 新題目一定要看得到：篩選若擋住它，回到「全部」。
            self._f_sub = self._f_type = "all"
            msg = tr("已加入清單，匯出追問表時會一起帶出去")
        self._close_question_form()
        self._rebuild_items()
        toast(self, msg)

    def _confirm_delete(self, it) -> bool:
        """另外拆成一個方法：驗收工具在 offscreen 跑，不能卡在對話框上。"""
        r = QMessageBox.question(
            self, tr("刪除題目"),
            tr("確定刪除 %s「%s」？如果追問表已經寄出去，請重新匯出一份。")
            % (it.qid, it.question), QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _delete_question(self, it):
        if self.doc is None or it.origin != cl.ORIGIN_CUSTOM:
            return
        if not self._confirm_delete(it):
            return
        self.doc.remove_custom_question(it.ref.id)
        if it.key in self._asked:
            self._asked.remove(it.key)
        if self._editing is it.ref:
            self._close_question_form()
        self._rebuild_items()
        toast(self, tr("已刪除題目"))

    def _rebuild_items(self):
        """題目增減會讓 Q-ID 重排，整份清單重算；存檔狀態交給工作台。"""
        self._items = cl.build(self.doc)
        self.asked_changed.emit()
        self._list_timer.start()
        self.refresh_progress()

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
            self.qa_holder.addWidget(box)

    @staticmethod
    def _toggle_detail(detail: QWidget, btn: QPushButton):
        show = detail.isHidden()
        detail.setVisible(show)
        btn.setText(tr("收起") if show else tr("顯示每一題"))

    def _meta_for(self, key: str, value: int, n_items: int) -> str:
        if key in LOCAL_SUBSCORES:
            # 短寫：跟「待補 N 項」同一行，長了會換行、把隔壁那一格的標題擠歪。
            # 「本地計算」本身就講了它跟 AI 評的分數不同：跑幾次都一樣。
            return tr("本地計算")
        if n_items:
            return tr("AI 評估")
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

    @staticmethod
    def _copy(text: str, btn: QPushButton):
        """複製到剪貼簿。回饋走全視窗共用的提示（`common.toast`）。"""
        QApplication.clipboard().setText(text)
        toast(btn, tr("已複製到剪貼簿"))
