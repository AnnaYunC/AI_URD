"""URD Studio — 進入點。

    python main.py                 # 使用 Mock 供應者（離線可跑，附範例資料）
    python main.py --provider tgenie
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication

from ui import theme
from ui.app import MainWindow


def _diagnostic(args) -> int:
    """--report / --selftest 的共用出口。結果同時寫檔、印到 stdout、顯示視窗。"""
    from ui import w_diagnostic

    if args.report:
        try:
            # 用 importlib 動態載入：tools/ 不是套件，靜態分析器解析不到 `import report`，
            # 會一直亮黃底警告。改成從檔案路徑載入，執行結果相同且沒有假警告。
            import importlib.util
            rp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "tools", "report.py")
            spec = importlib.util.spec_from_file_location("urd_report", rp)
            report_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(report_mod)
            text, path = report_mod.build_report()
            title, subtitle = "執行診斷報告", "把內容整段貼進回報信件即可。"
        except SystemExit as e:                      # latest_run() 找不到紀錄時會 exit
            text, path = str(e), ""
            title, subtitle = "執行診斷報告", "尚未有可用的執行紀錄。"
        except Exception as e:                       # noqa: BLE001
            import traceback
            text, path = traceback.format_exc(), ""
            title, subtitle = "執行診斷報告", "產生報告時發生錯誤。"
    else:
        from ai.provider import build as build_provider
        ok, text = build_provider(args.provider).self_test()
        title = "連線自我檢測"
        subtitle = "全部 OK 才代表可以正式使用。" if ok else "有 NG 項目，請見下方訊息。"
        path = ""

    print(text)
    w_diagnostic.show(title, subtitle, text, path)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    # 預設用真實的 t-Genie：使用者雙擊 exe 不會帶參數，若預設是 mock
    # 就會拿到一份與自己逐字稿無關的假 URD，而且看不出哪裡不對。
    ap.add_argument("--provider", default="tgenie", choices=["mock", "tgenie"],
                    help="mock 為離線示範模式，產出的是內建假資料")
    ap.add_argument("--selftest", action="store_true",
                    help="只做 AI 供應者連線自我檢測，不開啟 UI")
    ap.add_argument("--report", action="store_true",
                    help="產生最近一次執行的診斷報告，不開啟 UI")
    args, qt_args = ap.parse_known_args()

    if args.report or args.selftest:
        # 打包後 console=False，stdout 不會回到終端機，因此結果用視窗顯示。
        # 視窗可捲動、可一鍵複製，回報問題時直接貼上即可。
        return _diagnostic(args)

    # 高 DPI 設定必須在建立 QApplication 之前完成，之後再設無效。
    #
    # PassThrough 是關鍵：Qt5 預設會把螢幕縮放無條件捨去成整數，
    # 因此 Windows 的 125% 與 150%（筆電最常見的兩個值）都會被當成 100%，
    # 整個介面比作業系統預期小 20-33%。使用者其他程式都正常，只有這支偏小。
    if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication([sys.argv[0]] + qt_args)
    app.setStyle("Fusion")
    app.setApplicationName("URD Studio")

    # 使用者偏好的額外縮放。與 DPI 無關：DPI 管「不同螢幕上看起來一樣大」，
    # 這個管「我就是想要更大」。必須在建立任何 widget 之前套用。
    from core import i18n, settings
    theme.apply_scale(settings.get("ui_scale", 1.0))
    i18n.set_language(settings.get("ui_lang", "zh-TW"))

    f = QFont()
    for name in ("Noto Sans TC", "Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC"):
        f.setFamily(name)
        break
    f.setPixelSize(theme.FS_MD)
    app.setFont(f)
    app.setStyleSheet(theme.qss())

    from ui.app import build_window
    build_window(args.provider)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
