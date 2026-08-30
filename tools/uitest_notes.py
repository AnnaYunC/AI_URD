"""離屏 widget 測試：人工補充（Note）的狀態管理。

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_notes.py

為什麼需要真的建 widget 而不是靠 selfcheck 的字串比對：
這支守的是「打字打到一半切換章節，文字還在不在」。`URDTab._clear_editor`
是直接 `setParent(None)` 拆掉 widget 的，若 NoteCard 只在按「完成」時才寫回，
使用者剛打的字就無聲消失 —— **不會拋錯、不會有任何提示**，
而字串比對永遠驗不出這種事。

`FieldCard` 的既有作法是 `textChanged` 每個按鍵即時寫回，NoteCard 必須一致。
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PyQt5.QtWidgets import QApplication                      # noqa: E402

from core.schema import Meta, URDDocument                     # noqa: E402
from ui.widgets.note_card import NoteCard, NotesSection       # noqa: E402


def main() -> int:
    # **一定要留住這個參照。** `QApplication([])` 不指派給變數的話會立刻被
    # 回收，接著建立任何 widget 都會讓行程無聲死掉（exit 127，零輸出）。
    app = QApplication([])                                    # noqa: F841
    fails = []

    def check(label, got, want):
        if got == want:
            print("  OK  %s" % label)
        else:
            print("  NG  %s（期望 %r，實際 %r）" % (label, want, got))
            fails.append(label)

    doc = URDDocument.blank(Meta(title="uitest"))
    sec = NotesSection(doc, "background")

    sec._add()
    check("按新增後文件裡有 1 則", len(doc.notes), 1)

    card = next((sec.lay.itemAt(i).widget() for i in range(sec.lay.count())
                 if isinstance(sec.lay.itemAt(i).widget(), NoteCard)), None)
    check("找得到新卡片", card is not None, True)
    if card is None:
        return 1
    check("新卡片直接進入編輯狀態", card.editing, True)

    # 打字，但**不按完成**
    typed = "這段是打到一半沒按完成的文字"
    card.edit.setPlainText(typed)
    check("即時儲存已寫回 Note", doc.notes[0].text, typed)

    # 模擬切換章節：URDTab._clear_editor 就是這樣拆掉 widget 的
    sec.setParent(None)
    sec.deleteLater()
    check("拆掉 widget 之後文字仍在", doc.notes[0].text, typed)

    # 空白補充不該計入、應可清除
    doc.add_note("background", "")
    doc.add_note("background", "   ")
    check("note_count 不算空白", doc.note_count("background"), 1)
    check("prune 移除 2 筆", doc.prune_empty_notes(), 2)
    check("prune 後剩 1 筆", len(doc.notes), 1)

    # 連按兩次新增不該留下兩張空卡
    sec2 = NotesSection(doc, "overview")
    sec2._add()
    sec2._add()
    check("連按兩次只留 1 則空白",
          len([n for n in doc.notes if not n.text.strip()]), 1)

    print()
    if fails:
        print("失敗 %d 項：%s" % (len(fails), "、".join(fails)))
        return 1
    print("全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
