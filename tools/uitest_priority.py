"""優先級控制項的互動驗收：點得到、打得開、選得中、改得掉、退得回。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_priority.py

**不要加 QT_QPA_PLATFORM=offscreen。** 這支腳本量的是幾何（下拉有沒有被
裁掉）與真實的滑鼠事件路徑，offscreen 沒有字型時 QFontMetrics 全部失真，
「箭頭在不在可視範圍內」就量不到了。

為什麼這一個控制項值得一支腳本
------------------------------
它是整個 URD 分頁裡**唯一一個放在表格儲存格裡的可編輯控制項**，而儲存格
只有一百出頭的像素寬。使用者實際回報：點下去之後「跑版、不能選下拉選單」。

實測根因是三件事疊在一起，**每一件都不會拋錯**：

1. `QComboBox` 被寫死 `setMinimumWidth(120)`，而它的容器只有 107px ——
   右邊那 21px（正好是下拉箭頭）被裁掉，使用者按不到。
2. 就算按得到，那顆箭頭只有 22px 寬，在觸控板上很難點準。
3. `editingFinished` 在清單彈出時會觸發（清單是另一個視窗，lineEdit 失焦），
   舊的寫法會在那一刻把編輯器收掉 —— 清單閃一下就不見。

所以這支腳本驗的是「這個控制項在四個縮放級距下都真的能用」，
而不只是「它存在」。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# 驗收工具會改東西再關視窗；關閉前的「尚未儲存」對話框會讓它卡住不動。
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")

# 這幾支的輸出含 ⓘ ⋮ ✓ 這類字元，而 Windows 主控台預設是 cp950，
# 印下去會直接拋 UnicodeEncodeError —— 驗收工具不該因為終端機編碼而失敗。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass


os.environ.pop("QT_QPA_PLATFORM", None)

from PyQt5.QtCore import QEvent, QPoint, Qt                          # noqa: E402
from PyQt5.QtGui import QFont, QFontDatabase, QKeyEvent, QMouseEvent  # noqa: E402
from PyQt5.QtWidgets import QApplication                             # noqa: E402

from core import priority as pri                                     # noqa: E402
from core.schema import ST_EDITED                                    # noqa: E402
from ui import theme as T                                            # noqa: E402
from ui.app import MainWindow, PAGE_WORKBENCH                        # noqa: E402
from ui.tab_urd import RequirementTable                              # noqa: E402
from ui.widgets.priority_editor import PriorityEditor                # noqa: E402

import tools.uitest_readability as R                                 # noqa: E402

TOL = 1


# --------------------------------------------------------------------------
def _click(w, pos=None):
    pos = pos or QPoint(max(2, w.width() // 4), max(2, w.height() // 2))
    for et in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
        QApplication.sendEvent(w, QMouseEvent(
            et, pos, w.mapToGlobal(pos), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    QApplication.processEvents()


def _key(w, key):
    QApplication.sendEvent(w, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))
    QApplication.processEvents()


def _settle(win, times=3):
    for _ in range(times):
        QApplication.processEvents()
        win.grab()
        QApplication.processEvents()


# --------------------------------------------------------------------------
def check_geometry(ed, cell_w: int) -> list:
    """編輯狀態下，下拉必須整個在容器裡 —— 含最右邊的箭頭。"""
    out = []
    cb = ed._combo
    if not cb.isVisible():
        return [("幾何", "點下去沒有進入編輯", "")]
    right = cb.x() + cb.width()
    if right > ed.width() + TOL:
        out.append(("幾何", "下拉超出容器（箭頭會被裁掉）",
                    "右緣 %d > 容器 %d" % (right, ed.width())))
    if ed.width() > cell_w + TOL:
        out.append(("幾何", "控制項超出儲存格",
                    "%d > %d" % (ed.width(), cell_w)))
    if cb.width() < cb.minimumSizeHint().width():
        out.append(("幾何", "下拉比它自己需要的還窄",
                    "%d < %d" % (cb.width(), cb.minimumSizeHint().width())))
    return out


def check_interaction(win, tbl) -> list:
    """點一下就要看到清單；選了要生效；Esc 要能退回。"""
    out = []
    eds = tbl.findChildren(PriorityEditor)
    if len(eds) < 2:
        return [("互動", "找不到優先級控制項", "")]

    # --- 1. 一次點擊 -> 進入編輯 **而且清單已經打開** ---
    ed = eds[0]
    _click(ed)
    _settle(win)
    if not ed._combo.isVisible():
        out.append(("互動", "點一下沒有進入編輯", ""))
    elif not ed._combo.view().isVisible():
        out.append(("互動", "點一下沒有把清單打開",
                    "這一格只有 %dpx，要使用者再瞄準箭頭並不合理" % ed.width()))

    # --- 2. 清單開著時，editingFinished 不可以把編輯器收掉 ---
    ed._commit_if_editing()
    QApplication.processEvents()
    if not ed._combo.isVisible():
        out.append(("互動", "清單彈出時被 editingFinished 收掉",
                    "使用者會看到清單閃一下就不見"))
    ed._combo.hidePopup()
    QApplication.processEvents()

    # --- 3. 從清單選一個不同的值 -> 提交、回到 pill、rank 正確 ---
    labels = pri.choices()
    before = ed.value()
    target = next((x for x in labels if x != before), None)
    got = []
    ed.changed.connect(lambda l, r: got.append((l, r)))
    idx = ed._combo.findText(target)
    ed._combo.setCurrentIndex(idx)
    ed._combo.activated.emit(idx)
    QApplication.processEvents()
    if ed.value() != target:
        out.append(("互動", "選了值但沒有生效", "%s -> %s" % (target, ed.value())))
    if ed._combo.isVisible() or not ed._pill.isVisible():
        out.append(("互動", "提交後沒有退回唯讀的 pill", ""))
    if not got:
        out.append(("互動", "沒有發出 changed", ""))
    elif got[-1][1] != pri.rank_of(target):
        out.append(("互動", "rank 不對", "%s 應該是 %d，拿到 %d"
                    % (target, pri.rank_of(target), got[-1][1])))
    if ed._pill.text() != target:
        out.append(("互動", "pill 沒有跟著換文字", ed._pill.text()))

    # --- 4. 同一個值不可以重複發 changed ---
    got.clear()
    _click(ed)
    QApplication.processEvents()
    ed._combo.hidePopup()
    i2 = ed._combo.findText(target)
    ed._combo.setCurrentIndex(i2)
    ed._combo.activated.emit(i2)
    QApplication.processEvents()
    if got:
        out.append(("互動", "選了同一個值還是發了 changed", str(got)))

    # --- 5. Esc 取消：值不變、退回 pill ---
    ed2 = eds[1]
    keep = ed2.value()
    _click(ed2)
    _settle(win)
    ed2._combo.hidePopup()
    QApplication.processEvents()
    ed2._combo.setCurrentText("亂打的值")
    _key(ed2._combo, Qt.Key_Escape)
    if ed2.value() != keep:
        out.append(("互動", "Esc 之後值被改掉了", "%s -> %s" % (keep, ed2.value())))
    if not ed2._pill.isVisible():
        out.append(("互動", "Esc 之後沒有退回 pill", ""))

    # --- 6. 自訂詞彙收得下，而且標得出來 ---
    ed3 = eds[2] if len(eds) > 2 else eds[1]
    _click(ed3)
    QApplication.processEvents()
    ed3._combo.hidePopup()
    ed3._combo.setCurrentText("法規要求")
    ed3._commit()
    QApplication.processEvents()
    if ed3.value() != "法規要求":
        out.append(("互動", "自訂詞彙沒有被收下", ed3.value()))
    if ed3.rank() != pri.scheme().custom_rank:
        out.append(("互動", "自訂詞彙的 rank 不對",
                    "%d 應該是 %d" % (ed3.rank(), pri.scheme().custom_rank)))
    if not ed3._custom.isVisible():
        out.append(("互動", "自訂詞彙沒有標「自訂」徽章", ""))

    # --- 7. 改過的需求要被標成人工編輯 ---
    edited = [r for r in tbl.doc.requirements if r.status == ST_EDITED]
    if not edited:
        out.append(("互動", "改了優先級但需求沒有標成已編輯",
                    "下次審核時會分不出哪些人工確認過"))
    return out


def check_read_only() -> list:
    """editable=False 時點下去不可以進入編輯。"""
    ed = PriorityEditor("必要", editable=False)
    ed.resize(140, 40)
    _click(ed)
    if ed._combo.isVisible():
        return [("唯讀", "唯讀模式仍然點得進去編輯", "")]
    return []


# --------------------------------------------------------------------------
def sweep(app, scale: float) -> list:
    T.apply_scale(scale)
    f = QFont("Microsoft JhengHei")
    f.setPixelSize(T.FS_MD)
    app.setFont(f)
    app.setStyleSheet(T.qss())

    bad = list(check_read_only())

    win = MainWindow("mock")
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(1440, 900)
    win.show()
    QApplication.processEvents()
    win.upload.in_name.setText("陳彥廷")
    win.upload.in_title.setText("Offer 核准流程數位化")
    win.upload._load_file(R.SAMPLE)
    QApplication.processEvents()

    project = R.run_pipeline(win)
    if project is None:
        win.close()
        return bad + [("pipeline", "Mock pipeline 失敗", "")]

    win.project = project
    win._load_project()
    win.stack.setCurrentIndex(PAGE_WORKBENCH)
    win.tabs.setCurrentWidget(win.tab_urd)
    win.tab_urd.outline.select("req_list")
    _settle(win, 4)

    tables = win.tab_urd.column.findChildren(RequirementTable)
    if not tables:
        win.close()
        return bad + [("表格", "找不到 RequirementTable", "")]
    tbl = tables[0]
    eds = tbl.findChildren(PriorityEditor)
    if not eds:
        win.close()
        return bad + [("表格", "表格裡沒有優先級控制項", "")]

    _click(eds[0])
    _settle(win)
    bad += check_geometry(eds[0], tbl.tb.columnWidth(2))
    eds[0]._combo.hidePopup()
    eds[0]._show_read_only()
    QApplication.processEvents()

    bad += check_interaction(win, tbl)

    win.close()
    win.deleteLater()
    QApplication.processEvents()
    return bad


def audit_custom_entry():
    """清單裡要有明確的「自訂…」入口，而且選它不會 commit。

    這一格只有 107px，所以點一下就把清單打開 —— 但清單一開，鍵盤就歸清單
    管，使用者於是打不出詞彙表以外的值（2026-09-02 回報「之前可以編輯
    自訂，現在不行了」）。給一個明確的入口才是這個尺寸該有的解法。
    """
    from ui.widgets.priority_editor import CUSTOM_ITEM, PriorityEditor
    out = []
    ed = PriorityEditor("必要")
    cb = ed._combo
    if cb.itemText(cb.count() - 1) != CUSTOM_ITEM:
        out.append("清單最後一項不是「%s」" % CUSTOM_ITEM)
    before = ed.value()
    ed._show_editor(popup=False)
    ed._on_activated(cb.count() - 1)
    QApplication.processEvents()
    for _ in range(6):
        QApplication.processEvents()
    if ed.value() != before:
        out.append("選了「自訂…」竟然就 commit 了（值變成 %r）" % ed.value())
    if cb.isHidden():
        out.append("選了「自訂…」之後輸入框沒有留著")
    # 打一個詞彙表以外的值，要收得下並且標成自訂
    cb.setCurrentText("法規要求")
    ed._commit()
    if ed.value() != "法規要求":
        out.append("自訂值沒有被收下（得到 %r）" % ed.value())
    from core import priority as pri
    if not pri.scheme().is_custom(ed.value()):
        out.append("自訂值沒有被標成 custom")
    ed.close()
    return out


def audit_edit_language():
    """**按下編輯之後，輸入框裡的字必須跟清單是同一種語言。**

    2026-09-17 回報：英文版的 Priority 顯示 `MUST HAVE`，但一點下去編輯，
    輸入框寫的是「必要」、浮在上面的清單寫的是 `Must Have` —— 同一顆控制項
    在同一個瞬間講兩種語言。根因是 `_show_editor()` 填的是 canonical label
    而不是 `_shown()` 的顯示文字。

    這個 bug 不會拋錯，也不會讓功能失效（`normalize()` 兩種寫法都收得回
    canonical），所以只有使用者看得到 —— 正是必須用工具攔的那一類。

    順帶驗**存起來的值不可以跟著語言變**：顯示歸顯示，`value()` 永遠是
    canonical，否則換個語言檢視就會改掉文件內容。
    """
    from ui.widgets.priority_editor import PriorityEditor
    out = []
    for lang, want_pill in (("zh-TW", "必要"), ("en", "Must Have")):
        ed = PriorityEditor("必要", lang=lang)
        items = [ed._combo.itemText(i) for i in range(ed._combo.count())]
        if ed._pill.text() != want_pill:
            out.append("lang=%s：pill 顯示 %r，應該是 %r"
                       % (lang, ed._pill.text(), want_pill))
        ed._show_editor(popup=False)
        QApplication.processEvents()
        shown = ed._combo.currentText()
        if shown not in items:
            out.append("lang=%s：編輯中輸入框是 %r，但清單是 %s —— "
                       "同一顆控制項講兩種語言" % (lang, shown, items[:3]))
        ed._commit()
        if ed.value() != "必要":
            out.append("lang=%s：commit 之後存的值變成 %r，應該永遠是 canonical"
                       % (lang, ed.value()))
        ed.close()
    return out


def audit_custom_flow():
    """自訂值：選「自訂…」-> 打字 -> **值不可以被別的訊號吃掉**。

    2026-09-03 回報「自訂選不了、也不能打字」。根因是 `editingFinished`：
    它在按 Enter、焦點離開、**以及清單彈出／關閉造成的失焦**時都會發，
    而第三種會在使用者開始打字之前就把編輯器收掉並 commit 回舊值。

    改成只認 Enter 與「真的離開」（FocusOut 且理由不是彈出視窗或切換
    應用程式）。這裡用 `QFocusEvent` 指定 reason 來驗，不必靠實際焦點 ——
    表格儲存格裡的焦點在測試環境本來就不穩。
    """
    from PyQt5.QtCore import QEvent, Qt
    from PyQt5.QtGui import QFocusEvent
    from PyQt5.QtTest import QTest
    from core import priority as pri
    from ui.widgets.priority_editor import CUSTOM_ITEM, PriorityEditor

    def spin(n=12):
        for _ in range(n):
            QApplication.processEvents()
            QTest.qWait(10)

    out = []
    ed = PriorityEditor("必要")
    ed.resize(220, 40)
    ed.show()
    QTest.qWaitForWindowExposed(ed)
    spin()

    ed._show_editor(popup=False)
    spin()
    if ed._combo.isHidden():
        out.append("點一下沒有進入編輯")

    ed._combo.activated.emit(ed._combo.count() - 1)      # 選「自訂…」
    spin()
    if ed.value() != "必要":
        out.append("選了「%s」竟然就把值改掉了（%r）" % (CUSTOM_ITEM, ed.value()))
    if ed._combo.isHidden():
        out.append("選了「%s」之後編輯器被收掉了" % CUSTOM_ITEM)
    if ed._combo.currentText() != "必要":
        out.append("輸入框裡不是原值（%r）—— 使用者要能直接覆寫"
                   % ed._combo.currentText())

    ed._combo.lineEdit().setText("法規要求")
    spin(20)                                             # 讓延後的訊號都跑完
    if ed._combo.currentText() != "法規要求":
        out.append("打進去的字被吃掉了（剩 %r）" % ed._combo.currentText())
    if ed._combo.isHidden():
        out.append("打字的時候編輯器被收掉了")

    # 彈出視窗造成的失焦不算「輸入完了」
    ed._combo.lineEdit().setFocus()
    spin(3)
    QApplication.sendEvent(ed._combo.lineEdit(),
                           QFocusEvent(QEvent.FocusOut, Qt.PopupFocusReason))
    spin(10)
    if ed._combo.isHidden() or ed._combo.currentText() != "法規要求":
        out.append("彈出視窗造成的失焦把編輯收掉了（%r）" % ed._combo.currentText())

    # 真的離開才 commit
    QApplication.sendEvent(ed._combo.lineEdit(),
                           QFocusEvent(QEvent.FocusOut, Qt.MouseFocusReason))
    spin(10)
    if ed.value() != "法規要求":
        out.append("離開之後沒有收下自訂值（得到 %r）" % ed.value())
    elif not pri.scheme().is_custom(ed.value()):
        out.append("自訂值沒有被標成 custom")
    if not ed._combo.isHidden():
        out.append("離開之後沒有退回 pill")
    ed.close()
    return out


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(T.palette())

    families = QFontDatabase().families()
    if not families:
        print("字型庫是空的（platform=%s）。" % app.platformName())
        print("量不到「箭頭有沒有被裁掉」，**不要把這個當成通過**。")
        return 2

    print("platform=%s  字型 %d 種" % (app.platformName(), len(families)))

    custom_bad = audit_custom_entry() + audit_custom_flow()
    if custom_bad:
        print("[NG] 自訂入口：%d 處" % len(custom_bad))
        for x in custom_bad:
            print("  %s" % x)
    else:
        print("[OK] 自訂入口：選得到「自訂…」，打得進詞彙表以外的值")

    lang_bad = audit_edit_language()
    if lang_bad:
        print("[NG] 編輯語言：%d 處" % len(lang_bad))
        for x in lang_bad:
            print("  %s" % x)
    else:
        print("[OK] 編輯語言：輸入框與清單同語言，存的值仍是 canonical")

    total = len(custom_bad) + len(lang_bad)
    for scale in T.SCALE_STEPS:
        bad = sweep(app, scale)
        name = T.SCALE_LABELS.get(scale, str(scale))
        if not bad:
            print("\n[OK] 縮放 %.2f（%s）：點得到、打得開、選得中、退得回"
                  % (scale, name))
            continue
        total += len(bad)
        print("\n[NG] 縮放 %.2f（%s）：%d 處" % (scale, name, len(bad)))
        seen = set()
        for where, what, detail in bad:
            if (where, what) in seen:
                continue
            seen.add((where, what))
            print("  %-6s %-30s %s" % (where, what, detail))

    if total:
        print("\n共 %d 處。表格儲存格裡的控制項壞掉時不會拋錯 ——"
              "使用者只會發現「點了沒反應」。" % total)
        return 1
    print("\n優先級控制項全部通過。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
