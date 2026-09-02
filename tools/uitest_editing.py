"""編輯與確認控制項的離屏驗收。

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_editing.py

**這一支守的是「按鈕看起來能按、其實沒接線」。**

2026-09-02 公司實測回報「流程圖不能編輯」，追下去發現
`RequirementDetailCard` 的 footer 是這樣寫的：

    for txt in ("Confirm", "Edit"):
        b = QPushButton(txt)
        b.setObjectName("Pill")
        foot.addWidget(b)

兩顆按鈕**從來沒有接過任何 slot**。點下去什麼都不會發生，也不會拋錯、
不會留 log —— 使用者只會覺得「這個功能壞了」。同一張卡片的 `changed`
訊號也沒有接出去，所以就算改得動，完整度統計與「尚未儲存」也不會更新。

所以這裡有一條**通則檢查**：工作台裡每一顆 QPushButton 都必須至少有一個
接收者。它抓的不是某個特定 bug，是整類「做了一半的 UI」。

順帶守住同一輪的三件事：確認可以退回、編輯中不會同時出現兩顆意義不同的
按鈕、以及人工補充的標題有沒有真的走進四種匯出。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import Qt, QTimer                          # noqa: E402
from PyQt5.QtWidgets import (QApplication, QDialog,          # noqa: E402
                             QPushButton)

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s %s" % (what, detail))


def _project():
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="Offer 核准流程數位化", date="2026-09-02"),
                       t, MockProvider(delay=0))
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.run()
    return box.get("p")


def _window(project):
    from ui.app import MainWindow
    win = MainWindow("mock")
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.show()
    win.project = project
    win._load_project()
    return win


# --------------------------------------------------------------------------
def test_no_dead_buttons(win, app):
    """工作台裡的每一顆按鈕都必須接到東西。

    `QObject.receivers(signal)` 回傳接收者數量。0 就代表這顆按鈕是裝飾品。
    走遍四個章節與需求細節，因為卡片是切章節時才建的。
    """
    print("\n[沒有裝飾用的按鈕]")
    from core.schema import SECTIONS
    dead = []
    for spec in SECTIONS:
        win.tab_urd.show_section(spec.key)
        app.processEvents()
        for b in win.tab_urd.findChildren(QPushButton):
            if b.receivers(b.clicked) == 0:
                dead.append("%s / %r" % (spec.key, b.text()))
    for page in (win.tab_analysis, win.tab_export, win.tab_transcript,
                 win.processing, win.upload):
        for b in page.findChildren(QPushButton):
            if b.receivers(b.clicked) == 0:
                dead.append("%s / %r" % (type(page).__name__, b.text()))
    check(not dead, "每一顆按鈕都有接線", "沒接線的：%s" % "、".join(dead[:6]))


def test_field_card(win, app):
    """欄位卡片：編輯中只有一顆按鈕，確認可以退回。"""
    print("\n[欄位卡片的編輯與確認]")
    from core.schema import ST_AI_DRAFT, ST_CONFIRMED, ST_EDITED
    from ui.tab_urd import FieldCard
    win.tab_urd.show_section("background")
    app.processEvents()
    cards = win.tab_urd.findChildren(FieldCard)
    check(bool(cards), "background 上有欄位卡片")
    if not cards:
        return
    fc = cards[0]

    check(not fc.btn_confirm.isHidden(), "唯讀時看得到確認鍵")
    fc._toggle_edit()
    check(fc.btn_confirm.isHidden(),
          "**編輯中不會同時出現兩顆意義不同的按鈕**")
    check(fc.btn_edit.text() != fc.btn_confirm.text(), "兩顆按鈕的字不一樣")
    fc._toggle_edit()

    before = fc.fld.status
    fc._toggle_confirm()
    check(fc.fld.status == ST_CONFIRMED, "按一下標為已確認")
    fc._toggle_confirm()
    check(fc.fld.status != ST_CONFIRMED,
          "**再按一次退得回來**（確認不是不可逆的提交）", fc.fld.status)
    check(fc.fld.status in (ST_AI_DRAFT, ST_EDITED),
          "退回的狀態是草稿或已編輯，不是別的東西", fc.fld.status)

    # 改過內容再確認、再取消，要退回「已編輯」而不是「AI 草稿」
    fc._set_value("人工改過的內容")
    fc._toggle_confirm()
    fc._toggle_confirm()
    check(fc.fld.status == ST_EDITED,
          "改過的欄位取消確認後退回「已編輯」，不會謊稱沒被改過", fc.fld.status)
    fc.fld.status = before

    # mermaid 欄位的按鈕要講清楚它會開一個編輯器，不是就地編輯
    win.tab_urd.show_section("overview")
    app.processEvents()
    mm = [c for c in win.tab_urd.findChildren(FieldCard) if c.spec.kind == "mermaid"]
    check(bool(mm), "overview 上有流程圖欄位")
    if mm:
        check("流程圖" in mm[0].btn_edit.text(),
              "流程圖欄位的按鈕寫明是編輯流程圖", mm[0].btn_edit.text())


def test_requirement_card(win, app):
    """需求細節：按鈕真的會做事，流程圖編得動。"""
    print("\n[需求細節卡片]")
    from core.schema import ST_CONFIRMED
    from ui.tab_urd import RequirementDetailCard
    win.tab_urd.show_section("req_detail")
    app.processEvents()
    cards = win.tab_urd.findChildren(RequirementDetailCard)
    check(bool(cards), "有需求細節卡片")
    if not cards:
        return
    rc = cards[0]

    fired = []
    rc.changed.connect(lambda: fired.append(1))
    rc._toggle_confirm()
    check(rc.req.status == ST_CONFIRMED, "確認鍵真的改到 req.status")
    check(bool(fired), "**changed 訊號有發出去**（完整度統計才會更新）")
    rc._toggle_confirm()
    check(rc.req.status != ST_CONFIRMED, "需求的確認也退得回")

    rc._toggle_edit()
    check(rc.btn_confirm.isHidden(), "編輯中不顯示確認鍵")
    from PyQt5.QtWidgets import QTextEdit
    eds = rc.findChildren(QTextEdit)
    check(len(eds) >= 3, "編輯模式真的換成輸入框", "只有 %d 個" % len(eds))
    if eds:
        eds[0].setPlainText("人工改寫的情境描述")
        app.processEvents()
        check(rc.req.scenario_description == "人工改寫的情境描述",
              "打字就寫回 model（切章節不會白打）")
    rc._toggle_edit()

    # 流程圖：這是 2026-09-02 回報的那一項
    seen = {}

    def close_dlg():
        for wd in QApplication.topLevelWidgets():
            if isinstance(wd, QDialog) and wd.isVisible():
                seen["dlg"] = type(wd).__name__
                wd.reject()

    QTimer.singleShot(200, close_dlg)
    rc._edit_flow()
    check(seen.get("dlg") == "FlowEditorDialog",
          "**需求層級的流程圖打得開編輯器**", str(seen))


def test_note_title():
    """人工補充的標題要走進四種匯出。"""
    print("\n[人工補充的標題]")
    from core.schema import URDDocument
    from export import render
    doc = URDDocument.blank()
    doc.add_note("background", "每週抽 10 筆核對。", title="量測方式")
    only_title = doc.add_note("background", "", title="待補")

    check(not only_title.is_empty(), "只有標題也不算空（不然打到一半會被刪掉）")
    check(doc.prune_empty_notes() == 0, "prune 不會刪掉只有標題的那一筆")
    check(doc.note_count("background") == 2, "note_count 把它算進去")

    md = render.to_markdown(doc)
    check("**量測方式**" in md, "Markdown 帶標題")
    check("每週抽 10 筆核對。" in md, "Markdown 帶內容")
    html = render.to_html(doc)
    check("note-title" in html and "量測方式" in html, "HTML 帶標題")
    qt = render.to_qt_preview(doc)
    check("量測方式" in qt, "Qt 預覽（＝PDF）帶標題")
    try:
        import docx                                            # noqa: F401
        import tempfile
        from export import docx_writer
        p = os.path.join(tempfile.gettempdir(), "urd_note_title.docx")
        docx_writer.write(doc, p)
        check(os.path.getsize(p) > 2000, "DOCX 產得出來")
    except ImportError:
        print("  --  跳過 DOCX：這個環境沒有 python-docx")


def test_export_defaults(win):
    """三個附加選項預設都不勾。"""
    print("\n[Export 選項的預設值]")
    on = [k for k, c in win.tab_export.opts.items() if c.isChecked()]
    check(not on, "三個選項預設都不勾", "被勾起來的：%s" % on)


def test_filename(project):
    """檔名要讓人在檔案總管裡認得出來。"""
    print("\n[專案檔的檔名]")
    name = project.default_filename()
    check(name.startswith("URD_"), "以 URD_ 開頭", name)
    check(name.endswith(".urdproj"), "副檔名正確", name)
    parts = name[:-len(".urdproj")].split("_")
    check(len(parts) >= 3 and parts[1].isdigit() and len(parts[1]) == 8,
          "第二段是 8 位數日期", name)
    check(project.doc.meta.title.split()[0] in name,
          "**檔名裡看得到專案名稱**（舊版只有一串識別碼）", name)

    from core.project import _safe_filename
    bad = _safe_filename('a/b:c*d?e"f<g>h|i')
    check(not any(ch in bad for ch in '\\/:*?"<>|'),
          "Windows 不允許的字元都被拿掉", bad)


def main() -> int:
    app = QApplication(sys.argv[:1])
    project = _project()
    if project is None:
        print("mock pipeline 跑不完，無法繼續")
        return 1
    win = _window(project)

    test_no_dead_buttons(win, app)
    test_field_card(win, app)
    test_requirement_card(win, app)
    test_note_title()
    test_export_defaults(win)
    test_filename(project)
    win.close()

    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("編輯與確認控制項全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
