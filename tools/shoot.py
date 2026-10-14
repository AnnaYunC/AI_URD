"""離屏截圖驗收工具。

用法：
    QT_QPA_PLATFORM=offscreen python3 tools/shoot.py

會把每個畫面渲染成 PNG 存到 shots/，並額外輸出一份 Markdown 與 HTML 匯出結果。
UI 改動後務必重跑並逐張目視 —— 過去所有的樣式外洩、文字消失、疊字問題都是靠
這個工具加上像素取樣才發現的（見 AI_CONTEXT §8）。

刻意用同步方式跑 pipeline（直接呼叫 worker.run()，不開 QThread），
因為截圖需要在確定的時間點抓畫面，非同步反而難以控制。
真實執行路徑仍然是 QThread，見 ui/app.py 的 start_pipeline()。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# 驗收工具會改東西再關視窗；關閉前的「尚未儲存」對話框會讓它卡住不動。
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication

from ai.engine import PipelineWorker
from ai.provider import MockProvider
from core.glossary import Candidate
from core.schema import Meta
from export import render
from ui import theme
from ui.app import MainWindow, PAGE_PROCESSING, PAGE_WORKBENCH
from ui.w_terms import TermsDialog
from ui.widgets.flow_editor import FlowEditorDialog

OUT = os.path.join(ROOT, "shots")
SAMPLE = os.path.join(ROOT, "samples", "sample_transcript.txt")

WIN_W, WIN_H = 1440, 900

# 分頁一律用 widget 定位，**不要寫索引**。寫死索引的話，ui/app.py 改了
# 分頁順序這裡不會報錯 —— 只會把 URD 的畫面存成 10_analysis.png，
# 而離屏截圖沒有字型，目視完全看不出來。

# URD 分頁要逐一截圖的 section
URD_SECTIONS = [
    ("background", "05_urd_background"),
    ("overview", "06_urd_overview"),
    ("req_list", "07_urd_req_list"),
    ("req_detail", "08_urd_req_detail"),
    ("roles_scope", "09_urd_roles"),
]

# Terms 對話框的示範資料。刻意混合高/低信心與多個錯詞，
# 才能一次驗收四種渲染狀態（預設勾選、預設不勾、多錯詞、單錯詞）。
DEMO_TERMS = [
    Candidate(correct="秤重台", wrong=["陳仲台", "秤中台"], confidence="high", hits=4,
              reason="上下文在談每道菜下方的重量感測設備，同音誤植",
              line_ref="L0008", quote="那用那個陳仲台，他就是用倒扣的方式去計算",
              accepted=True),
    Candidate(correct="華凱", wrong=["花開"], confidence="high", hits=3,
              reason="同一份逐字稿中「華凱」與「花開」交替出現，指同一家廠商",
              line_ref="L0184", quote="目前硬體還沒有到花開裡面", accepted=True),
    Candidate(correct="沙盤推演", wrong=["傻反催"], confidence="high", hits=1,
              reason="談論尚未進入實作的規劃階段",
              line_ref="L0184", quote="目前還是傻反催，因為目前硬體還沒有到",
              accepted=True),
    Candidate(correct="客製開發", wrong=["剋制開發"], confidence="low", hits=2,
              reason="推測為客製化開發，但逐字稿中無其他寫法可互相印證",
              line_ref="L0205", quote="所有的軟體都是由華凱這邊再重新剋制開發的",
              accepted=False),
]


def shot(widget, name: str):
    QApplication.processEvents()
    path = os.path.join(OUT, name + ".png")
    widget.grab().save(path)
    print("saved", name)


def build_app(scale: float = 1.0) -> QApplication:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(theme.palette())
    theme.apply_scale(scale)
    f = QFont("Noto Sans CJK TC")
    f.setPixelSize(theme.FS_MD)
    app.setFont(f)
    app.setStyleSheet(theme.qss())
    return app


def run_pipeline(win: MainWindow) -> dict:
    """同步跑完 Mock pipeline，回傳 {"p": Project} 或 {"err": str}。"""
    worker = PipelineWorker(
        Meta(title="Offer 核准流程數位化", requestor_name="陳彥廷",
             department="HR Digital Solutions",
             transcript_file="sample_transcript.txt"),
        win.upload.transcript,
        MockProvider(delay=0))

    win.processing.reset()
    win.stack.setCurrentIndex(PAGE_PROCESSING)
    worker.step_started.connect(win.processing.on_step_started)
    worker.step_progress.connect(win.processing.on_step_progress)
    worker.step_finished.connect(win.processing.on_step_finished)
    worker.log.connect(win.processing.on_log)
    worker.counters.connect(win.processing.on_counters)

    result: dict = {}
    # 截圖模式不彈確認對話框，直接全部接受，讓 pipeline 一路跑完。
    # worker 會阻塞等待 set_terms()，不回應就會卡死。
    worker.terms_proposed.connect(worker.set_terms)
    worker.finished.connect(lambda p: result.__setitem__("p", p))
    worker.failed.connect(lambda m: result.__setitem__("err", m))
    worker.run()
    QApplication.processEvents()
    return result


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    # 可用 `python tools/shoot.py --scale 1.3` 驗收放大後的版面
    scale = 1.0
    if "--scale" in sys.argv:
        scale = float(sys.argv[sys.argv.index("--scale") + 1])
    app = build_app(scale)

    win = MainWindow("mock")
    win.resize(int(WIN_W * scale), int(WIN_H * scale))
    win.show()
    shot(win, "01_upload_empty")

    # --- Upload：填表 + 載入範例逐字稿 ---
    win.upload.in_name.setText("陳彥廷")
    win.upload.in_title.setText("Offer 核准流程數位化")
    win.upload.in_dept.setText("HR Digital Solutions")
    win.upload._load_file(SAMPLE)
    shot(win, "02_upload_ready")

    # --- Processing ---
    result = run_pipeline(win)

    # 進行中的樣子：把最後一步倒回 active（用 -1 才不會因步驟數增減而失效）
    win.processing.rows[-1].set_state("active")
    shot(win, "03_processing")

    score = result["p"].doc.analysis.total if "p" in result else 0
    win.processing.rows[-1].set_state("done", "Score %d" % score)
    win.processing.set_ready()
    shot(win, "04_ready")

    if "p" not in result:
        print("PIPELINE FAILED:", result.get("err"))
        return 1

    # --- Workbench ---
    win.project = result["p"]
    win._load_project()
    win.stack.setCurrentIndex(PAGE_WORKBENCH)

    win.tabs.setCurrentWidget(win.tab_urd)
    for key, name in URD_SECTIONS:
        win.tab_urd.outline.select(key)
        QApplication.processEvents()
        if key == "background":
            # 順便把 Evidence 面板填滿，否則右欄只會顯示提示文字
            win.tab_urd.evidence.show_evidence(win.tab_urd.doc.field(key).evidence)
        shot(win, name)

    for tab, name in ((win.tab_analysis, "10_analysis"),
                      (win.tab_transcript, "11_transcript"),
                      (win.tab_export, "12_export")):
        win.tabs.setCurrentWidget(tab)
        shot(win, name)

    # --- Terms 確認對話框（獨立於 pipeline，用示範資料渲染）---
    dlg = TermsDialog(DEMO_TERMS, win)
    dlg.resize(760, 580)
    dlg.show()
    shot(dlg, "13_terms_dialog")
    dlg.close()

    # --- 流程圖編輯器（M4）---
    # 離屏環境沒有字型，這張看的是版面：工具列有沒有被擠掉、畫布佔多少、
    # 底部按鈕在不在。節點形狀（方框 / 菱形 / 圓角）不靠文字也看得出來。
    flow_text = result["p"].doc.field("as_is_flow").value
    fdlg = FlowEditorDialog(str(flow_text or ""), title="As-Is Flow Diagram")
    fdlg.resize(int(1000 * scale), int(680 * scale))
    fdlg.show()
    QApplication.processEvents()
    fdlg.view.fit()
    shot(fdlg, "14_flow_editor")
    fdlg.close()

    # --- 匯出實檔，方便直接檢查 Markdown 與 HTML 的排版 ---
    doc = result["p"].doc
    for filename, text in (("sample_urd.md", render.to_markdown(doc)),
                           ("sample_urd.html", render.to_html(doc))):
        with open(os.path.join(OUT, filename), "w", encoding="utf-8") as f:
            f.write(text)
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
