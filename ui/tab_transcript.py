"""Transcript — 原始逐字稿檢視與追溯落點。"""

from __future__ import annotations

from typing import Dict, List, Optional, Set

from core.i18n import tr
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QTextCursor
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QSizePolicy, QTextBrowser, QVBoxLayout, QWidget)

from core.schema import URDDocument
from core.transcript import TranscriptDoc
from . import theme as T
from .widgets.common import label, reading_column


def _esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# 行號欄的寬度。`T1-0001` 與 `00:00:19` 兩行各自要放得下（實測 mono@11
# 分別是 42px 與 48px），再加上右邊 10px 的 padding。
GUTTER_W = 68


def _gutter_span(text: str) -> str:
    """行號欄的一段文字。**字型一定要寫在 `<span>` 上，不能寫在 `<td>` 上。**

    QTextBrowser 只吃 Qt rich text 支援的那一小塊 CSS，而它會把 `<td>` 上的
    `font-family` / `font-size` / `white-space` **靜默丟掉**（2026-09-17 dump
    產生的 HTML 確認：td 只剩下 padding，span 只剩下 color）。後果是行號用
    預設的 14px 比例字型渲染 —— `T1-0001` 從 42px 變成 54px，欄寬放不下，
    Qt 就在**連字號**處斷行，畫面上看到的是 `T1-` 跟 `0001` 拆成兩行。
    使用者回報的正是這個（加上時間碼之後才撐爆）。
    """
    return ('<span style="font-family:%s; font-size:%dpx; color:%s;">%s</span>'
            % (T.FONT_MONO_HTML, T.FS_XS, T.TEXT_3, text))


class TranscriptTab(QWidget):
    """這一次執行用到的**每一份**正典文字，照來源依序排在同一個捲動區裡。

    2026-09-15 使用者回報「第一段 transcript 沒有三段 input 內容」：這個
    分頁以前只收一份 `TranscriptDoc`，而 `ui/app.py` 傳進來的是
    `project.transcript`，也就是主逐字稿。第二輪、第三輪、參考附件與
    回填的追問表全部看不到，而且**不拋錯** —— 那些行就只是不在那裡。

    所以入口改成 `Project.docs()`（`source_id -> 正典文字`）。那個函式的
    docstring 本來就寫著「Transcript 分頁的追溯落點都該走這裡」。

    全部排在同一份文件裡而不是做成子分頁，是為了讓 `goto()` 一行都不用改：
    行號在跨來源時是唯一的（T1 保持裸行號、T2 以後帶前綴），所以錨點不會撞，
    搜尋也一次涵蓋所有來源。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.docs: Dict[str, TranscriptDoc] = {}
        self.sources: Dict[str, object] = {}
        self.cited: Set[str] = set()
        self._anchor = ""
        self._build()

    def _build(self):
        # **一份要讀的文件，不是一塊滿版的文字區。** 1920 的螢幕上滿版的話，
        # 一行逐字稿橫跨 1800px，讀完一句眼睛要從最右邊找回最左邊
        # （2026-10-14 UI/UX 審查）。跟 Export 預覽同一個紙寬（`T.DOC_MAX`）。
        # 搜尋列也放進同一欄：跟它要找的文字切齊，而不是飄在螢幕右緣。
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        # 1100 而不是文件紙寬的 920（2026-10-14 使用者回報「文字內容寬度太小」）：
        # 逐字稿是拿來對照、找句子的，不是逐字讀完的文件；行號欄還要再吃掉 68px。
        holder, col, lay = reading_column(T.READ_MAX_WIDE, margin=T.S4, spacing=T.S3)
        col.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.addWidget(holder)

        head = QHBoxLayout(); head.setSpacing(T.S3)
        self.title = label("Transcript", "H3")
        head.addWidget(self.title)
        self.meta = label("", "Faint")
        head.addWidget(self.meta)
        head.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("搜尋逐字稿"))
        self.search.setFixedWidth(T.sp(260))
        self.search.returnPressed.connect(self._do_search)
        head.addWidget(self.search)
        btn = QPushButton(tr("尋找"))
        btn.clicked.connect(self._do_search)
        head.addWidget(btn)
        lay.addLayout(head)

        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setStyleSheet(
            "QTextBrowser { background:%s; border:1px solid %s; border-radius:%dpx;"
            "padding:%dpx; }" % (T.SURFACE, T.BORDER, T.R_CARD, T.S4))
        lay.addWidget(self.view, 1)

        self.footer = label("", "Faint")
        lay.addWidget(self.footer)

    # ------------------------------------------------------------------
    def set_data(self, docs: Dict[str, TranscriptDoc], doc: URDDocument):
        """`docs` 就是 `Project.docs()` 的回傳值：`source_id -> 正典文字`。"""
        self.docs = {k: v for k, v in (docs or {}).items() if v and v.lines}
        self.sources = {s.id: s for s in getattr(doc, "sources", [])}
        self.cited = set()
        for f in doc.fields.values():
            for e in f.evidence:
                self.cited.add(e.line_ref)
        for r in doc.requirements:
            for e in r.evidence:
                self.cited.add(e.line_ref)

        total = sum(len(d.lines) for d in self.docs.values())
        self.meta.setText(tr("%d 份來源　·　%d 行　·　%d 行被引用")
                          % (len(self.docs), total, len(self.cited)))

        # 校正與遮罩是逐份統計的，但使用者要看的是「這一次執行」的總量。
        n_corr = sum(len(d.corrections) for d in self.docs.values())
        corr_lines = sum(len({c["line_ref"] for c in d.corrections})
                         for d in self.docs.values())
        n_mask = sum(len(d.mask_table) for d in self.docs.values() if d.masked)
        notes = []
        if n_corr:
            notes.append("已依 config/glossary.json 校正專有名詞 %d 處（%d 行），"
                         "校正後文字即為引文比對的依據。" % (n_corr, corr_lines))
        if n_mask:
            notes.append("已於送出 AI 前遮罩 %d 處個資（顯示為 <TAG_nn> 代號），"
                         "還原對照僅保存於本機專案檔。" % n_mask)
        self.footer.setText("　".join(notes))
        self._render()

    def _source_caption(self, sid: str, td: TranscriptDoc) -> str:
        """一份來源的抬頭：種類、輪次、檔名、行數。

        種類名稱一律走 `schema.Source.kind_label()`，不要在這裡另外寫一份
        對照 —— 追問表在畫面上必須顯示成「追問表」而不是「訪談逐字稿」，
        兩套詞彙遲早會分岔。
        """
        from core.schema import SRC_KIND_INTERVIEW, Source
        src = self.sources.get(sid) or Source(id=sid, kind=td.kind,
                                              title=td.filename,
                                              round_no=td.round_no)
        bits = [src.kind_label]
        if src.kind == SRC_KIND_INTERVIEW:
            bits.append(tr("第 %d 輪") % (src.round_no or 1))
        bits.append(td.filename or src.title or "—")
        bits.append(tr("%d 行") % len(td.lines))
        return "%s　·　%s" % (sid, "　·　".join(bits))

    def _render(self):
        if not self.docs:
            self.view.setHtml("")
            return
        rows = []
        for sid, td in self.docs.items():
            rows.append(
                '<tr><td colspan="2" style="padding:%dpx 10px %dpx 0; color:%s; '
                'font-size:%dpx; font-weight:600; border-bottom:1px solid %s;">%s</td></tr>'
                % (T.S4, T.S2, T.TEXT_2, T.FS_SM, T.BORDER,
                   _esc(self._source_caption(sid, td))))
            prev_ts = ""
            for ln in td.lines:
                is_cited = ln.ref in self.cited
                bar = ("border-left:2px solid %s;" % T.PRIMARY) if is_cited else \
                      ("border-left:2px solid transparent;")
                bg = ("background:%s;" % T.PRIMARY_SOFT) if is_cited else ""
                speaker = ('<span style="color:%s;font-weight:600;">%s</span>　'
                           % (T.TEXT_2, _esc(ln.speaker))) if ln.speaker else ""
                # 時間碼放在行號底下的第二行 —— 它不佔任何橫向寬度（那一欄
                # 本來就只放一個 `T1-0030`），而它是「回到錄音聽那一段」唯一的
                # 入口。`Line.ts` 早就存著，2026-09-17 之前卻沒有任何地方顯示
                # 它：存了不給人看，等於沒有保留。
                # 只在時間變動時印，同一個 cue 的續行不重複。
                stamp = ""
                if ln.ts and ln.ts != prev_ts:
                    stamp = "<br>" + _gutter_span(_esc(ln.ts))
                prev_ts = ln.ts or prev_ts
                rows.append(
                    '<tr id="%s"><td width="%d" style="padding:5px 10px 5px 0; '
                    'vertical-align:top;">'
                    '<a name="%s">%s</a>%s</td>'
                    '<td width="100%%" style="padding:5px 10px; %s %s color:%s; font-size:%dpx; '
                    'line-height:170%%;">%s%s</td></tr>'
                    % (ln.ref, GUTTER_W, ln.ref, _gutter_span(ln.ref), stamp,
                       bar, bg, T.TEXT, T.FS_MD, speaker, _esc(ln.text)))
        html = ('<table cellspacing="0" cellpadding="0" width="100%%">%s</table>'
                % "".join(rows))
        self.view.setHtml(html)

    # ------------------------------------------------------------------
    def goto(self, line_ref: str):
        if not self.docs:
            return
        self.view.scrollToAnchor(line_ref)
        doc = self.view.document()
        cur = QTextCursor(doc)
        cur = doc.find(line_ref, cur)
        if not cur.isNull():
            self.view.setTextCursor(cur)
            self.view.ensureCursorVisible()

    def _do_search(self):
        text = self.search.text().strip()
        if text:
            if not self.view.find(text):
                self.view.moveCursor(QTextCursor.Start)
                self.view.find(text)
