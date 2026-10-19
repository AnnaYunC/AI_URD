"""詞表管理對話框（§10 第 7 項）。

分析時會先用這張表在本地把逐字稿裡聽錯的專有名詞換掉（§4.1）。以前它只能
手動編輯 JSON，而守門擋不掉「AI 猜錯、使用者也沒發現」的那一條 —— 錯的規則
會在之後每一次執行都改到逐字稿。這裡讓人看得到、刪得掉、也加得進去。

設計原則：

* **在記憶體裡改，按「儲存」才寫檔**（`core.glossary.GlossaryEditor`）。
  取消就什麼都不留，不必擔心點錯。
* **人手打的規則走跟 AI 提案同一套守門**，被駁回時講出理由。
* **重建清單一律延後**（鐵則 14）：移除鈕在自己的 clicked 處理途中，
  當場重建等於把它自己砍掉。延後用掛在自己底下的 `QTimer(self)`。
"""

from __future__ import annotations

from typing import List, Optional

from core.i18n import tr
from PyQt5.QtCore import QTimer, pyqtSignal
from PyQt5.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLineEdit, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)

from core.glossary import GlossaryEditor, GroupView
from . import theme as T
from .widgets.common import Pill, hline, label


class WrongItem(QWidget):
    """一個錯誤寫法：文字＋（共用）＋移除。"""
    removed = pyqtSignal(str, str)          # correct, wrong

    def __init__(self, correct: str, wrong: str, builtin: bool, parent=None):
        super().__init__(parent)
        self.correct, self.wrong = correct, wrong
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(T.S2)
        lay.addWidget(label(wrong, "Body"))
        if builtin:
            p = Pill.plain(tr("共用"))
            p.setToolTip(tr("來自隨程式散佈的共用詞表。移除只會在你自己的詞表裡停用，"
                            "不會影響其他人。"))
            lay.addWidget(p)
        lay.addStretch(1)
        btn = QPushButton(tr("移除"))
        btn.setObjectName("Danger")
        btn.clicked.connect(self._on_remove)
        lay.addWidget(btn)

    def _on_remove(self):
        self.removed.emit(self.correct, self.wrong)


class GroupRow(QFrame):
    """一組：正確詞（可改）＋它的錯誤寫法。"""
    renamed = pyqtSignal(str, str)          # old, new
    removed = pyqtSignal(str, str)
    group_removed = pyqtSignal(str)

    def __init__(self, g: GroupView, parent=None):
        super().__init__(parent)
        self.correct = g.correct
        self.setObjectName("GlossRow")
        self.setStyleSheet(
            "QFrame#GlossRow { background:%s; border:1px solid %s; border-radius:%dpx; }"
            "QFrame#GlossRow QLabel { background: transparent; border: none; }"
            % (T.SURFACE, T.BORDER, T.R_CARD))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S3, T.S2, T.S3, T.S2)
        lay.setSpacing(T.S1)

        head = QHBoxLayout()
        head.setSpacing(T.S2)
        self.ed = QLineEdit(g.correct)
        self.ed.setToolTip(tr("正確詞。改完按 Enter 或點別的地方就會套用到這一組。"))
        self.ed.editingFinished.connect(self._on_rename)
        head.addWidget(self.ed, 1)
        if g.lang:
            head.addWidget(Pill.plain(g.lang))
        btn = QPushButton(tr("刪除整組"))
        btn.setObjectName("Danger")
        btn.clicked.connect(self._on_remove_group)
        head.addWidget(btn)
        lay.addLayout(head)

        lay.addWidget(label(tr("會被換成上面這個詞的寫法："), "Faint"))
        for w in g.wrong:
            it = WrongItem(g.correct, w, w in g.builtin)
            it.removed.connect(self.removed)
            lay.addWidget(it)

    def _on_rename(self):
        new = self.ed.text().strip()
        # 先把文字還原再送出：清單會重建，成功的話新的那一列自然顯示新名字。
        # 不還原的話，這一列被移除時的失焦會再觸發一次 editingFinished，
        # 同一個（可能被駁回的）名字又送一次。
        self.ed.setText(self.correct)
        if new and new != self.correct:
            self.renamed.emit(self.correct, new)

    def _on_remove_group(self):
        self.group_removed.emit(self.correct)


class GlossaryDialog(QDialog):
    def __init__(self, path: str, base_path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("管理詞表"))
        self.setMinimumSize(T.sp(720), T.sp(600))
        self.setStyleSheet("QDialog { background:%s; }" % T.BG)
        self.editor = GlossaryEditor(path, base_path)
        self.dirty = False
        self.saved = False
        self.rows: List[GroupRow] = []
        self._rebuild_timer = QTimer(self)
        self._rebuild_timer.setSingleShot(True)
        self._rebuild_timer.timeout.connect(self._rebuild)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S5, T.S5, T.S5, T.S4)
        lay.setSpacing(T.S3)
        lay.addWidget(label(tr("專有名詞詞表"), "H3"))
        lay.addWidget(label(
            tr("分析開始時，會先用這張表在本地把逐字稿裡聽錯的詞換成正確的詞，"
               "再送給 AI。這裡的修改只影響之後的分析，已經產出的 URD 不會變。"),
            "Muted", wrap=True))

        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("篩選…"))
        self.filter.textChanged.connect(self._apply_filter)
        lay.addWidget(self.filter)

        area = QScrollArea()
        area.setWidgetResizable(True)
        holder = QWidget()
        holder.setObjectName("GlossList")
        holder.setStyleSheet(T.with_tip("background:transparent;"))
        self.list_box = QVBoxLayout(holder)
        self.list_box.setContentsMargins(0, 0, T.S2, 0)
        self.list_box.setSpacing(T.S2)
        area.setWidget(holder)
        lay.addWidget(area, 1)

        lay.addWidget(hline())
        lay.addWidget(label(tr("新增"), "Label"))
        add = QHBoxLayout()
        add.setSpacing(T.S2)
        self.in_correct = QLineEdit()
        self.in_correct.setPlaceholderText(tr("正確詞，例如：秤重台"))
        self.in_wrong = QLineEdit()
        self.in_wrong.setPlaceholderText(tr("聽錯的寫法，多個用逗號分隔，例如：陳仲台, 秤中台"))
        self.in_wrong.returnPressed.connect(self._on_add)
        self.btn_add = QPushButton(tr("新增"))
        self.btn_add.clicked.connect(self._on_add)
        add.addWidget(self.in_correct, 2)
        add.addWidget(self.in_wrong, 3)
        add.addWidget(self.btn_add)
        lay.addLayout(add)

        self.msg = label("", "Muted", wrap=True)
        self.msg.setVisible(False)
        lay.addWidget(self.msg)

        foot = QHBoxLayout()
        foot.setSpacing(T.S2)
        self.count = label("", "Faint")
        foot.addWidget(self.count, 1)
        btn_cancel = QPushButton(tr("取消"))
        btn_cancel.clicked.connect(self.reject)
        self.btn_save = QPushButton(tr("儲存"))
        self.btn_save.setObjectName("Primary")
        self.btn_save.clicked.connect(self._on_save)
        foot.addWidget(btn_cancel)
        foot.addWidget(self.btn_save)
        lay.addLayout(foot)

        self._rebuild()

    # -- 清單 ------------------------------------------------------------
    def _rebuild(self):
        while self.list_box.count():
            it = self.list_box.takeAt(0)
            if it.widget():
                it.widget().setParent(None)          # 鐵則 11：不要只 deleteLater
        self.rows = []
        groups = self.editor.groups()
        if not groups:
            self.list_box.addWidget(label(tr("詞表是空的。"), "Faint"))
        for g in groups:
            row = GroupRow(g)
            row.renamed.connect(self._on_rename)
            row.removed.connect(self._on_remove)
            row.group_removed.connect(self._on_remove_group)
            self.rows.append(row)
            self.list_box.addWidget(row)
        self.list_box.addStretch(1)
        self._apply_filter(self.filter.text())
        self.count.setText(tr("%d 組・%d 個寫法") % (len(groups), self.editor.count()))

    def _apply_filter(self, text: str):
        q = (text or "").strip().lower()
        groups = {g.correct: g for g in self.editor.groups()}
        for row in self.rows:
            g = groups.get(row.correct)
            hay = " ".join([row.correct] + (g.wrong if g else [])).lower()
            row.setVisible(not q or q in hay)

    def _later(self):
        self.dirty = True
        self._rebuild_timer.start(0)

    def _say(self, text: str, error: bool = False):
        self.msg.setText(text)
        self.msg.setStyleSheet("QLabel#Muted { background: transparent; color:%s; }"
                               % (T.RED if error else T.TEXT_2))
        self.msg.setVisible(bool(text))

    # -- 動作 ------------------------------------------------------------
    def _on_add(self):
        correct = self.in_correct.text().strip()
        wrongs = [w for w in self.in_wrong.text().replace("，", ",").split(",")]
        before = self.editor.count()
        bad = self.editor.add(correct, wrongs)
        added = self.editor.count() - before
        if bad:
            self._say("；".join(("%s：%s" % (w, why)) if w else why for w, why in bad)
                      + (tr("（其餘 %d 個已加入）") % added if added else ""), error=True)
        else:
            self._say(tr("已加入 %d 個寫法，按「儲存」後生效。") % added)
            self.in_correct.clear()
            self.in_wrong.clear()
        if added:
            self._later()

    def _on_remove(self, correct: str, wrong: str):
        self.editor.remove(correct, wrong)
        self._say(tr("已移除「%s → %s」，按「儲存」後生效。") % (wrong, correct))
        self._later()

    def _on_remove_group(self, correct: str):
        self.editor.remove_group(correct)
        self._say(tr("已刪除「%s」整組，按「儲存」後生效。") % correct)
        self._later()

    def _on_rename(self, old: str, new: str):
        why = self.editor.rename(old, new)
        if why:
            self._say(tr("無法改成「%s」：%s") % (new, why), error=True)
        else:
            self._say(tr("已把「%s」改成「%s」，按「儲存」後生效。") % (old, new))
        self._later()                                 # 失敗時也重建，把輸入框還原

    def _on_save(self):
        err = self.editor.save()
        if err:
            self._say(tr("詞表無法寫入：%s") % err, error=True)
            return
        self.saved = True
        self.accept()


def open_glossary(parent: Optional[QWidget] = None) -> bool:
    """開詞表管理。回傳使用者有沒有存檔（呼叫端據此更新「詞表 N 詞」）。"""
    import os
    from core.project import resource_path, user_config_dir
    dlg = GlossaryDialog(os.path.join(user_config_dir(), "glossary.json"),
                         resource_path("config", "glossary.json"), parent)
    dlg.exec_()
    return dlg.saved
