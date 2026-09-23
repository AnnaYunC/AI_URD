"""AI Analysis — 訪談品質評分、改善建議、下次訪談的題目，以及落地方式預覽。

這一頁上的每一樣東西都是**對這份 URD 的判斷**，不是 URD 的內容本身 ——
那就是它與 URD 分頁的分界，也是 Solution Preview 落在這裡而不是自己開一個
分頁的理由（2026-09-21）。URD 分頁的每一格都能點回某個人講過的某一句話；
這一頁沒有一樣東西可以。給 Solution Preview 一個獨立分頁，等於讓一段沒有
佐證的 AI 推測跟 URD 平起平坐，而分頁列本來就是整個 UI 最擠的一列（§6.7）。

頁面分成兩個 part，順序就是使用者的時間順序：
**這次訪談做得怎樣（評分／建議）→ 下次要問什麼（追問表）→ 這件事接下來
會怎麼被做（落地路徑）**。

三件事在這裡刻意做得和別的分頁不一樣，都是為了同一個理由：
**畫面上不能讓「本地算的」和「AI 評的」看起來一樣可信。**

1. Coverage 標「本地計算」，其餘三項標「AI 評估」並附上幾則建議在解釋它。
2. 沒有訪談逐字稿時**整張評分卡片收起來**。「訪談品質 0 分」與「本次沒有
   訪談」是兩件事，前者是誤導（§11.6）。
3. 下方的「追問表」與 `export/docx_writer.write_qa_sheet()` 是同一個結構：
   一、本地算出的必問缺口；二、AI 建議追問。舊版只顯示第二層，使用者在
   畫面上看到 6 題、按匯出卻拿到 27 項。畫面與檔案**連名字都要一樣** ——
   2026-09-14 之前畫面寫「訪談大綱」、匯出的檔案叫「追問表」。
"""

from __future__ import annotations

from typing import Optional

from core import i18n
from core.i18n import tr
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QVBoxLayout, QWidget)

from core.schema import (LOCAL_SUBSCORES, QUALITY_SUBSCORES, SECTION_BY_KEY,
                         URDDocument)
from export.render import outline_gaps
from . import theme as T
from .widgets.common import (ClickableFrame, MiniBar, Pill, ScoreRing, card, hline,
                             body_text, label, reading_column, spacer)

SUBSCORE_TITLE = {k: t for k, t, _d in QUALITY_SUBSCORES}

# 每一項到底在評什麼、扣分的依據是什麼。滑鼠移到 ⓘ 上就看得到。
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
    """第一層標題。**這一頁的每一個 section 都走這裡。**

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
    """第三層：一組列表上方的小標（「必問」「AI 建議追問」）。"""
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_XS, T.TEXT_2))
    return lb


def _section_title(key: str) -> str:
    """AI 有時回 section key（background / req_detail），有時回正式標題。
    一律轉成使用者看得懂的英文章節名，對不上就原樣顯示。"""
    spec = SECTION_BY_KEY.get(str(key or "").strip())
    return spec.title if spec else str(key or "General")


class AnalysisTab(QWidget):
    jump_requested = pyqtSignal(str, str)      # section_key, field_key
    export_strategy = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[URDDocument] = None
        self.bars = {}
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        # 套「寬」的那組上限而不是窄的：這一頁有 ScoreRing、兩欄的 MiniBar
        # grid 與勾選清單，不是純文字，硬套 760 會把 grid 擠成一欄。
        holder, self.column, lay = reading_column(T.READ_MAX_WIDE)

        # ---- 沒有訪談時的替代卡片 ----
        self.no_iv, nl = card(padding=T.S5, spacing=T.S2)
        nl.addWidget(_head(tr("本次沒有訪談逐字稿")))
        nl.addWidget(body_text(tr(
            "只有參考文件時，沒有訪談品質可評。\n"
            "下方的追問表才是這次可以帶去用的東西：拿它去訪談，再回來重跑。")))
        self.no_iv.setVisible(False)
        lay.addWidget(self.no_iv)

        # ---- Quality score ----
        self.score_card, sl = card(padding=T.S5, spacing=T.S4)
        row = QHBoxLayout(); row.setSpacing(T.S6)

        left = QVBoxLayout(); left.setSpacing(T.S2)
        left.setAlignment(Qt.AlignTop)
        left.addWidget(_head(tr("訪談品質")))
        self.ring = ScoreRing(T.sp(124), T.sp(10))
        left.addWidget(self.ring, 0, Qt.AlignLeft)
        cap = label(tr("總分"), "Faint")
        cap.setFixedWidth(T.sp(124))
        cap.setAlignment(Qt.AlignCenter)
        left.addWidget(cap, 0, Qt.AlignLeft)
        row.addLayout(left, 0)

        grid = QGridLayout(); grid.setHorizontalSpacing(T.S5); grid.setVerticalSpacing(T.S3)
        for i, (key, title, desc) in enumerate(QUALITY_SUBSCORES):
            # 子項說明與 ⓘ 的內容都是介面文字（`core/schema.py` 與上面那張表
            # 存的是中文原文），跟著介面語系走。**ⓘ 尤其不能漏** —— 它是
            # 四個裸數字唯一的解釋，hover 出來還是中文等於沒有解釋
            # （2026-09-17 回報「AI Analysis 包含 icon 出來的文字」）。
            bar = MiniBar(title, tr(desc))
            bar.set_help(tr(SUBSCORE_HELP.get(key, desc)))
            self.bars[key] = bar
            grid.addWidget(bar, i // 2, i % 2)
        grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)
        row.addLayout(grid, 1)
        sl.addLayout(row)
        sl.addWidget(hline())
        self.lb_summary = body_text("")
        sl.addWidget(self.lb_summary)
        lay.addWidget(self.score_card)

        # ---- Suggestions ----
        lay.addWidget(spacer(T.S3))
        lay.addWidget(_head(tr("改善建議")))
        self.sug_holder = QVBoxLayout()
        self.sug_holder.setSpacing(T.S3)
        sw = QWidget(); sw.setStyleSheet("background:transparent;"); sw.setLayout(self.sug_holder)
        lay.addWidget(sw)

        # ---- 訪談大綱 ----
        # 名稱與 Export 頁、與 to_outline_markdown() 統一。舊版這裡叫
        # 標題、按鈕、匯出的檔名三者一律同一個詞（追問表）——
        # 同一個東西給兩個名字，使用者不會知道那是同一份。
        lay.addWidget(spacer(T.S3))
        head = QHBoxLayout()
        head.addWidget(_head(tr("追問表")), 1)
        btn = QPushButton(tr("匯出"))
        btn.setObjectName("Pill")
        btn.clicked.connect(self.export_strategy.emit)
        head.addWidget(btn)
        lay.addLayout(head)
        self.lb_outline_sub = label(tr("下次見使用者時要問的問題。"), "Faint")
        self.lb_outline_sub.setWordWrap(True)
        lay.addWidget(self.lb_outline_sub)
        self.outline_holder = QVBoxLayout()
        self.outline_holder.setSpacing(T.S2)
        tw = QWidget(); tw.setStyleSheet("background:transparent;"); tw.setLayout(self.outline_holder)
        lay.addWidget(tw)

        # ---- 落地路徑（選配，沒勾就整段不存在）----
        # **整段隱藏，不是顯示一個空狀態。** 沒勾這個選項的人根本不知道有這個
        # 功能，給他一句「本次未產出落地方式」只會讓他以為東西壞了 ——
        # 與 Processing 頁隱藏整列步驟是同一個判斷。
        self.sol_wrap = QWidget()
        self.sol_wrap.setStyleSheet("background:transparent;")
        sol_lay = QVBoxLayout(self.sol_wrap)
        sol_lay.setContentsMargins(0, 0, 0, 0)
        sol_lay.setSpacing(T.S2)
        sol_lay.addWidget(spacer(T.S3))
        sol_lay.addWidget(_head(tr("可能作法")))
        # **警語放在內容之前，不是之後。** 這一段最大的風險是使用者拿著
        # 「AI 說要用 X」去跟 IT 講，而那件事在他讀完內容的當下就已經形成了 ——
        # 讀完才看到「這只是推測」已經太晚。收尾那一行留給「所以該怎麼用它」。
        self.lb_sol_sub = label(tr(
            "送件之前先有個底：這件事大概會以什麼方式被實現。\n"
            "以下是 AI 依這份 URD 做的判斷，訪談裡沒有人講過，也無法點回逐字稿。"), "Faint")
        self.lb_sol_sub.setWordWrap(True)
        sol_lay.addWidget(self.lb_sol_sub)
        self.sol_holder = QVBoxLayout()
        self.sol_holder.setSpacing(T.S3)
        sw2 = QWidget(); sw2.setStyleSheet("background:transparent;")
        sw2.setLayout(self.sol_holder)
        sol_lay.addWidget(sw2)
        self.sol_wrap.setVisible(False)
        lay.addWidget(self.sol_wrap)

        lay.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll)

    # ------------------------------------------------------------------
    def set_document(self, doc: URDDocument, solution=None):
        self.doc = doc
        a = doc.analysis
        has_iv = doc.has_interview()
        self.score_card.setVisible(has_iv)
        self.no_iv.setVisible(not has_iv)

        self.ring.set_value(a.total)
        counts = {}
        for s in a.suggestions:
            if s.target_subscore:
                counts[s.target_subscore] = counts.get(s.target_subscore, 0) + 1
        for key, _title, _desc in QUALITY_SUBSCORES:
            v = a.subscores.get(key, 0)
            self.bars[key].set_value(v)
            self.bars[key].set_meta(self._meta_for(key, v, counts.get(key, 0)))
        self.lb_summary.setText(a.summary or tr("尚無評語。"))

        self._clear(self.sug_holder)
        order = {"high": 0, "medium": 1, "low": 2}
        for s in sorted(a.suggestions, key=lambda x: order.get(x.severity, 3)):
            self.sug_holder.addWidget(self._suggestion_card(s))
        if not a.suggestions:
            self.sug_holder.addWidget(label(tr("尚無建議。"), "Faint"))

        self._fill_outline(doc)
        self._fill_solution(solution)

    # -- 落地路徑 ------------------------------------------------------
    def _fill_solution(self, sp):
        """Solution Preview。**這一段的每一句話都要說得出自己不是佐證。**

        使用者最可能的誤用是拿著「AI 說要用 X」去跟 IT 講，所以：
        結論那一行用**中性的靛色**（不是 Extracted 的綠，也不是 Inferred 的
        琥珀 —— 那兩個是 `Field.source` 的專有語意，借過來用會污染兩套詞彙），
        而且面板頂端就明寫這是討論起點。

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
        # 詞彙、而且這一段不進匯出的文件本體 —— 與同一頁面向名稱的處理一致
        # （見 `_fill_outline()`）。交接註記那一側才跟著文件語言。
        lang = i18n.current()

        # --- 結論卡片 ---
        head, hl = card(padding=T.S4, spacing=T.S2)
        row = QHBoxLayout(); row.setSpacing(T.S2)
        known = sp.route in sc.keys()
        if known:
            # **只有一顆 pill：類別。** 曾經並排三顆（類別／系統解／找 HRDS），
            # 而「系統解」根本不是分類，使用者讀成第五個選項（2026-09-23 回報）；
            # 「找 HRDS」則跟「HRDS 開發」這個類別名重複。誰做什麼寫在下一步那一行，
            # 那裡才講得完「HRDS 提單、IT 開發」這種兩段式的答案。
            row.addWidget(Pill(sc.label(sp.route, lang), T.INDIGO, T.INDIGO_SOFT))
        else:
            # AI 挑了清單外的值。**明講歸不了類並附上原文**，不要硬塞一個
            # 看起來合理的分類 —— 四選一猜錯，使用者會照著去找錯的人。
            row.addWidget(Pill(tr("歸不了類"), T.TEXT_2, T.GREY_SOFT, bold=False))
            if sp.route_raw:
                row.addWidget(Pill.plain(tr("AI 回的是「%s」") % sp.route_raw))
        row.addStretch(1)
        hl.addLayout(row)
        if sp.route_reason:
            hl.addWidget(body_text(sp.route_reason))
        if known and sc.next_step(sp.route, lang):
            nxt = label(tr("下一步：%s") % sc.next_step(sp.route, lang), "Faint")
            nxt.setWordWrap(True)
            hl.addWidget(nxt)
        if sp.secondary:
            sec = label(tr("也可能涉及：%s")
                        % "、".join(sc.label(k, lang) for k in sp.secondary), "Faint")
            sec.setWordWrap(True)
            hl.addWidget(sec)
        self.sol_holder.addWidget(head)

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

        # 收尾這一行講的是「所以該怎麼用它」—— 「它不是佐證」那句話在
        # 面板頂端就講過了（見 `_build()` 裡 `lb_sol_sub` 的說明）。
        warn = label(tr(
            "這一段不會寫進 URD，也不會出現在匯出的文件裡。"
            "請當成和 IT／HRDS 討論的起點，不是結論。"), "Faint")
        warn.setWordWrap(True)
        self.sol_holder.addWidget(spacer(T.S1))
        self.sol_holder.addWidget(warn)

    @staticmethod
    def _bullet(text: str) -> QWidget:
        f = QFrame()
        f.setObjectName("SolRow")
        f.setStyleSheet(
            "QFrame#SolRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#SolRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_INPUT))
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        l.setSpacing(0)
        l.addWidget(body_text(text))
        return f

    # -- 訪談大綱 ------------------------------------------------------
    def _fill_outline(self, doc: URDDocument):
        """與 `export/render.to_outline_markdown()` 同一個結構。

        兩個入口顯示不同內容的話，使用者不會知道該信哪一份 —— §11.6a 已經
        為了這件事把 Analysis 的按鈕與 Export 頁接到同一個函式，但畫面本身
        當時還是只列了 AI 那一層。
        """
        self._clear(self.outline_holder)
        from core import aspect as asp
        gaps = outline_gaps(doc)
        strategy = doc.analysis.strategy
        sc = asp.scheme()

        self.lb_outline_sub.setText(tr(
            "下次訪談要問的問題，依面向分組。必問 %d 項　·　AI 建議追問 %d 題。")
            % (len(gaps), len(strategy)))

        # 主軸是面向，不是 Section（2026-09-02 使用者說明：會議照面向問，
        # 而面向本來就對得回 URD 的欄位）。每一列仍然標出它會補進哪一欄。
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
            self.outline_holder.addWidget(
                label(tr("沒有缺口：每個必填欄位都有訪談佐證，AI 也沒有其他建議。"),
                      "Faint"))
            return

        # 面向名稱與說明是**我們自己的標籤**，不是 AI 產的內容，所以在畫面上
        # 跟著介面語系（匯出那一側跟著文件語言，見 `Scheme.label`）。
        ui_lang = i18n.current()
        for a in sc.aspects:
            rows = buckets.get(a.key)
            if not rows:
                continue
            n = len(rows["gap"]) + len(rows["ai"])
            self.outline_holder.addWidget(
                self._sub_header(tr("%s　·　%d 題") % (sc.label(a.key, ui_lang), n)))
            hint = sc.hint(a.key, ui_lang)
            if hint:
                self.outline_holder.addWidget(label(hint, "Faint"))
            if rows["gap"]:
                self.outline_holder.addWidget(_caption(tr("必問（依缺漏欄位列出）")))
                for g in rows["gap"]:
                    self.outline_holder.addWidget(self._gap_row(g))
            if rows["ai"]:
                self.outline_holder.addWidget(_caption(tr("AI 建議追問")))
                for st in rows["ai"]:
                    self.outline_holder.addWidget(self._strategy_row(st))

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

    def _gap_row(self, g: dict) -> QWidget:
        f = QFrame()
        f.setObjectName("GapRow")
        f.setStyleSheet(
            "QFrame#GapRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#GapRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_INPUT))
        l = QHBoxLayout(f)
        l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        l.setSpacing(T.S3)
        chk = QCheckBox(); chk.setChecked(True)
        l.addWidget(chk, 0, Qt.AlignTop)
        if g["kind"] == "unconfirmed":
            pill = Pill(tr("未經訪談確認"), T.INDIGO, T.INDIGO_SOFT)
        else:
            pill = Pill(tr("沒有資料"), T.TEXT_2, T.GREY_SOFT, bold=False)
        l.addWidget(pill, 0, Qt.AlignTop)
        col = QVBoxLayout(); col.setSpacing(2)
        q = QLabel("%s — %s" % (g["field"], g["section"])); q.setWordWrap(True)
        q.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_MD))
        r = QLabel(g["why"]); r.setWordWrap(True)
        r.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
        col.addWidget(q); col.addWidget(r)
        l.addLayout(col, 1)
        return f

    @staticmethod
    def _clear(lay):
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)

    def _suggestion_card(self, s) -> QWidget:
        f = ClickableFrame()
        f.setObjectName("Card")
        f.setStyleSheet(
            "QFrame#Card { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#Card QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        l = QVBoxLayout(f)
        l.setContentsMargins(T.S4, T.S4, T.S4, T.S4)
        l.setSpacing(T.S2)
        head = QHBoxLayout(); head.setSpacing(T.S3)
        head.addWidget(Pill.severity(s.severity))
        # 分數 → 建議是雙向的：MiniBar 那邊寫「N 則建議在解釋這個分數」，
        # 這邊寫這則建議屬於哪一項。少了任何一邊都會變成單向的死路。
        if s.target_subscore in SUBSCORE_TITLE:
            head.addWidget(Pill.plain(SUBSCORE_TITLE[s.target_subscore]))
        t = QLabel(s.title)
        t.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
        t.setWordWrap(True)
        head.addWidget(t, 1)
        link = QLabel(tr("跳至該欄位"))
        link.setStyleSheet("color:%s; font-size:%dpx;" % (T.PRIMARY, T.FS_SM))
        head.addWidget(link, 0, Qt.AlignTop)
        l.addLayout(head)
        l.addWidget(body_text(s.detail))
        f.clicked.connect(lambda: self.jump_requested.emit(s.target_section, s.target_field))
        return f

    def _strategy_row(self, s) -> QWidget:
        f = QFrame()
        f.setObjectName("StgRow")
        f.setStyleSheet(
            "QFrame#StgRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#StgRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_INPUT))
        l = QHBoxLayout(f)
        l.setContentsMargins(T.S3, T.S3, T.S3, T.S3)
        l.setSpacing(T.S3)
        chk = QCheckBox(); chk.setChecked(True)
        l.addWidget(chk, 0, Qt.AlignTop)
        col = QVBoxLayout(); col.setSpacing(2)
        q = QLabel(s.question); q.setWordWrap(True)
        q.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT, T.FS_MD))
        r = QLabel(s.rationale); r.setWordWrap(True)
        r.setStyleSheet("color:%s; font-size:%dpx;" % (T.TEXT_3, T.FS_SM))
        col.addWidget(q); col.addWidget(r)
        l.addLayout(col, 1)
        return f
