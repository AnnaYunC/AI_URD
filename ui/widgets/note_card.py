"""人工補充（Note）的卡片與新增器。

為什麼要跟 Field 分開存：``Field`` 帶著 source / confidence / evidence /
status 四個追溯屬性。把人工文字併進 ``Field.value`` 之後，一個標著
「Extracted / 信心高」的欄位裡就同時有「AI 從逐字稿抓的」與「人自己寫的」
—— 追溯性當場報廢，而那是這個工具唯一的核心價值。

視覺上刻意用**中性灰**卡片 + 左側細邊條：綠色與琥珀色在這個產品裡有固定
語意（Extracted / Inferred），拿來標人工補充會讓來源分類失去意義。

樣式全部用 objectName 限定，並在同一段後面補上子 QLabel 的重置 ——
QLabel 繼承自 QFrame，widget-level 的 ``QFrame { ... }`` 會外洩到每一個
子標籤，畫出邊框與底色（§8 第一列踩過的雷）。
"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QTextEdit, QVBoxLayout, QWidget)

from core.i18n import tr
from core.schema import Note, URDDocument

from .. import theme as T
from .common import body_text, edit_box, label, rich_body


class NoteCard(QFrame):
    """單則補充。唯讀時是純文字，按「編輯」才出現輸入框（§6.2）。"""

    changed = pyqtSignal()
    removed = pyqtSignal(object)

    def __init__(self, note: Note, parent=None):
        super().__init__(parent)
        self.note = note
        self.editing = False
        self.setObjectName("NoteCard")
        self._apply_style()

        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(T.S4, T.S3, T.S3, T.S3)
        self.lay.setSpacing(T.S2)

        head = QHBoxLayout()
        head.setSpacing(T.S2)
        head.addWidget(label(tr("補充說明（人工）"), "Overline"))
        head.addStretch(1)
        self.stamp = QLabel(self._stamp_text())
        self.stamp.setStyleSheet(T.with_tip("font-size:%dpx; color:%s; background:transparent;"
                                 % (T.FS_XS, T.TEXT_3)))
        head.addWidget(self.stamp)
        self.lay.addLayout(head)

        # **標題 + 內容，跟 URD 欄位一樣的兩層結構。**
        # 一個章節底下常常有三、四則補充（量測方式、例外情況、跟 IT 確認的
        # 結論…），沒有標題的話它們在畫面上會糊成一整片，也沒辦法在匯出的
        # 文件裡當成小節來讀。標題用與 FieldCard 標題相同的字級與字重，
        # 使用者才會認得那是同一種東西。
        self.title_view = QLabel(note.title)
        self.title_view.setWordWrap(True)
        self.title_view.setStyleSheet(
            T.with_tip("font-size:%dpx; font-weight:600; color:%s; background:transparent;"
            % (T.FS_MD, T.TEXT)))
        self.title_view.setVisible(bool((note.title or "").strip()))
        self.lay.addWidget(self.title_view)

        self.title_edit = QLineEdit(note.title)
        self.title_edit.setPlaceholderText(tr("標題（選填）"))
        self.title_edit.textChanged.connect(self._live_save)
        self.title_edit.hide()
        self.lay.addWidget(self.title_edit)

        # 補充是人寫的、也是拿來讀的，所以跟欄位內文同一組排版
        # （真行距 + 閱讀字級）。走 rich text 是因為 QSS 沒有 line-height。
        self.view = body_text(note.text)
        self.lay.addWidget(self.view)

        # 補充是人寫的長文，跟 URD 欄位共用同一個輸入框（閱讀字級 +
        # 真行距 + 夠高）。舊版是 84px 固定高的 QTextEdit，字還比檢視模式小。
        self.edit = edit_box(note.text, rows=4)
        # **每個按鍵就寫回，與 FieldCard 的既有模式一致。**
        # 只在按「完成」時才存的話，打字打到一半切換章節，URDTab._clear_editor
        # 會直接 setParent(None)，文字無聲消失 —— 使用者不會知道自己剛剛白打。
        self.edit.textChanged.connect(self._live_save)
        self.edit.hide()
        self.lay.addWidget(self.edit)

        foot = QHBoxLayout()
        foot.setSpacing(T.S2)
        foot.addStretch(1)
        self.btn_edit = QPushButton(tr("編輯"))
        self.btn_edit.setObjectName("Ghost")
        self.btn_edit.clicked.connect(self._toggle)
        self.btn_del = QPushButton(tr("刪除"))
        # 破壞性動作用 Danger：靜止時是紅字、沒有框，跟旁邊的「編輯」一眼分得開。
        self.btn_del.setObjectName("Danger")
        self.btn_del.clicked.connect(lambda: self.removed.emit(self.note))
        foot.addWidget(self.btn_edit)
        foot.addWidget(self.btn_del)
        self.lay.addLayout(foot)

    def _live_save(self):
        self.note.title = self.title_edit.text()
        self.note.text = self.edit.toPlainText()
        self.changed.emit()

    def _stamp_text(self) -> str:
        bits = [b for b in (self.note.author, self.note.created_at) if b]
        return " · ".join(bits)

    def _apply_style(self):
        # 左側細邊條當作「這段是人寫的」的視覺記號。
        self.setStyleSheet(
            "QFrame#NoteCard { background:%s; border:1px solid %s;"
            " border-left:3px solid %s; border-radius:%dpx; }"
            "QFrame#NoteCard QLabel { background: transparent; border: none; }"
            % (T.SURFACE_ALT, T.BORDER, T.GREY, T.R_CARD))

    def _toggle(self):
        if self.editing:
            self.note.title = self.title_edit.text().strip()
            self.note.text = self.edit.toPlainText().strip()
            self.title_view.setText(self.note.title)
            self.title_view.setVisible(bool(self.note.title))
            self.view.setText(rich_body(self.note.text))
            self.title_edit.hide()
            self.edit.hide()
            self.view.show()
            self.btn_edit.setText(tr("編輯"))
            self.editing = False
            self.changed.emit()
        else:
            self.title_edit.setText(self.note.title)
            self.edit.setPlainText(self.note.text)
            self.title_view.hide()
            self.view.hide()
            self.title_edit.show()
            self.edit.show()
            # 焦點給標題：新增一則補充之後的第一個動作是替它命名。
            self.title_edit.setFocus()
            self.btn_edit.setText(tr("完成"))
            self.editing = True


class NotesSection(QWidget):
    """某個 target 底下的所有補充，加一顆「新增補充」。

    ``target`` 沿用 schema 的一套機制：章節 key、欄位 key，或 ``req:REQ-01``。
    """

    changed = pyqtSignal()

    def __init__(self, doc: URDDocument, target: str, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.target = target
        self.setStyleSheet(T.with_tip("background: transparent;"))
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, T.S2, 0, 0)
        self.lay.setSpacing(T.S2)
        self._rebuild()

    def _rebuild(self):
        while self.lay.count():
            item = self.lay.takeAt(0)
            w = item.widget()
            if w is not None:
                # 先 setParent(None)：deleteLater 要等事件迴圈，中間會出現疊字。
                w.setParent(None)
                w.deleteLater()

        for note in self.doc.notes_for(self.target):
            card = NoteCard(note, self)
            card.changed.connect(self.changed.emit)
            card.removed.connect(self._remove)
            self.lay.addWidget(card)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        btn = QPushButton(tr("新增補充"))
        btn.setObjectName("Ghost")
        btn.clicked.connect(self._add)
        row.addWidget(btn)
        row.addStretch(1)
        holder = QWidget()
        holder.setStyleSheet(T.with_tip("background: transparent;"))
        holder.setLayout(row)
        self.lay.addWidget(holder)

    def _add(self):
        # 先清掉上一次留下的空白卡片，避免連按兩次就多出兩張都是空的。
        self.doc.prune_empty_notes()
        self.doc.add_note(self.target, "")
        self._rebuild()
        # 新卡片直接進編輯狀態：點了「新增補充」的下一個動作一定是打字，
        # 還要再按一次「編輯」是多餘的。
        for i in range(self.lay.count()):
            w = self.lay.itemAt(i).widget()
            if isinstance(w, NoteCard) and w.note.is_empty():
                w._toggle()
                break
        self.changed.emit()

    def _remove(self, note: Note):
        self.doc.remove_note(note)
        self._rebuild()
        self.changed.emit()
