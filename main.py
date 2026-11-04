"""URD Studio — 進入點。

    python main.py                        # 正常啟動（預設接真實的 t-Genie）
    python main.py --provider mock        # 離線示範模式，用內建假資料
    python main.py --selftest             # 只做連線與 selector 自我檢測
    python main.py --report               # 產生最近一次執行的診斷報告
    python main.py --cleanup              # 刪除本工具在 t-Genie 建立的對話
    python main.py --reset-config         # 把個人設定檔還原成隨程式散佈的預設
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from ui import theme
from ui.app import MainWindow


def _diagnostic(args) -> int:
    """--report / --selftest 的共用出口。結果同時寫檔、印到 stdout、顯示視窗。"""
    from ui import w_diagnostic

    ok = False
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
        # 這裡也要接住：打包後沒有主控台，拋出去等於視窗什麼都沒出現就結束。
        try:
            from ai.provider import build as build_provider
            ok, text = build_provider(args.provider).self_test()
        except Exception:                            # noqa: BLE001
            import traceback
            ok, text = False, traceback.format_exc()

    from core.version import stamp
    head = stamp()
    smooth = theme.font_smoothing_status()
    if smooth:
        head += "\n" + smooth
    text = "%s\n\n%s" % (head, text)
    print(text)
    if args.report:
        w_diagnostic.show(title, subtitle, text, path)
    else:
        # 使用者只看成功或失敗（2026-11-04 回報：逐行的 [OK] 太難懂）。
        # 完整內容留在「查看詳細內容」與上面的 stdout，回報問題與驗收都還拿得到。
        w_diagnostic.show_result(ok, text)
    return 0


def _cleanup_shots(prov) -> str:
    """這一次 --cleanup 存的截圖資料夾（沒有就回空字串）。"""
    stamp = getattr(prov, "_debug_stamp", "")
    if not stamp:
        return ""
    from core.project import debug_dir
    d = debug_dir(stamp)
    return d if os.path.isdir(d) else ""


def _cleanup(args) -> int:
    """手動清理 t-Genie 對話。

    刻意不做成自動：pipeline 失敗時會需要回頭看 AI 到底回了什麼，
    而那正是最需要那些對話的時候。清理不可逆，寧可多留。

    只會刪除標題**以標記開頭**的對話，使用者自己的對話不受影響。
    """
    from ui import w_diagnostic
    from ai.provider import build as build_provider

    # **一定要接 on_log。** 沒接的話 `AIProvider.on_log` 是一個 no-op lambda，
    # 於是 `_delete_one` 每一步的 trace、以及「刪除失敗，停止清理：…」整段
    # 診斷**全部被丟掉** —— 使用者看到的只有「已刪除 0 個」。
    # 2026-09-02 就是這樣白跑了一趟：程式其實知道原因，只是沒有地方講。
    # 版本戳記放**第一行**。診斷輸出如果不說自己是哪一版產生的，
    # 回報的人與看報告的人就會對著不同的程式碼討論同一段輸出
    # （2026-09-02 的 --cleanup 除錯為此白跑了一趟）。
    from core.version import stamp
    lines = [stamp(), ""]
    prov = build_provider(args.provider,
                          on_log=lambda lv, msg: lines.append("[%s] %s" % (lv, msg)))
    if not hasattr(prov, "cleanup_conversations"):
        text = "%s 供應者不支援對話清理。" % prov.name
        w_diagnostic.show("清理對話", "", text, "")
        print(text)
        return 0

    try:
        prov.start()
        marker = getattr(prov.cfg, "conversation_marker", "")
        lines.append(prov.probe_cleanup())
        lines.append("")
        done = prov.cleanup_conversations(force=True)
        lines.append("已刪除 %d 個由 URD Studio 建立的對話。" % done)
        lines.append("只會刪除標題以「%s」開頭的對話，你自己的對話不受影響。" % marker)
        if not done:
            # 刪不掉時最需要的是 DOM 現況，而不是一句「失敗」。
            lines.append("")
            lines.append("--- 側欄 DOM ---")
            lines.append(prov.probe_dom())
            lines.append("")
            lines.append("--- hover 前後按鈕 ---")
            lines.append(prov.probe_buttons())
            # 截圖資料夾要講兩次：這是唯一能讓開發機（連不到 t-Genie）
            # 一次就定案的東西，埋在幾十行輸出中間沒有人會看到。
            shots = _cleanup_shots(prov)
            if shots:
                lines.insert(0, "")
                lines.insert(0, "**刪不掉時請把這個資料夾裡的截圖附上**：\n  %s" % shots)
                lines.append("")
                lines.append("--- 截圖 ---")
                lines.append(shots)
    except Exception as e:                            # noqa: BLE001
        import traceback
        lines.append("--- 失敗原因 ---")
        lines.append(traceback.format_exc() if not str(e) else str(e))
    finally:
        try:
            prov.close()
        except Exception:                             # noqa: BLE001
            pass

    text = "\n".join(lines)
    print(text)
    shots = _cleanup_shots(prov) if hasattr(prov, "cfg") else ""
    if shots:
        # 直接把資料夾打開。要使用者自己照著一行路徑去檔案總管翻，
        # 十有八九就不會去了 —— 而那幾張圖是唯一能一次定案的東西。
        try:
            from PyQt5.QtCore import QUrl
            from PyQt5.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(shots))
        except Exception:                             # noqa: BLE001
            pass
    w_diagnostic.show("清理對話", "刪除不可逆，請確認清單無誤。", text, shots)
    return 0


CONFIG_FILES = ("tgenie_profile.json", "priority_scheme.json")


def _reset_config() -> int:
    """把個人設定檔換回隨程式散佈的預設。

    **為什麼需要這個。** 個人覆寫檔在第一次執行時就被種到
    ``%LOCALAPPDATA%\\URD Studio\\config\\``，而讀取是疊加式的 ——
    個人檔說了算。於是「我把預設檔改了」與「程式行為沒變」可以同時為真，
    而且沒有任何錯誤訊息（2026-09-02 換模型時就踩到）。
    手動去那個資料夾刪檔對使用者太苛刻，給一個指令。

    舊檔備份成 ``*.bak``，不直接刪 —— 裡面可能有使用者自己量過的 selector。
    """
    import shutil
    from core.project import resource_path, user_config_dir
    from core.version import stamp

    lines = [stamp(), "", "個人設定目錄：%s" % user_config_dir()]
    for name in CONFIG_FILES:
        dst = os.path.join(user_config_dir(), name)
        src = resource_path("config", name)
        if not os.path.exists(src):
            lines.append("  %s：找不到預設檔，略過" % name)
            continue
        try:
            if os.path.exists(dst):
                shutil.copy2(dst, dst + ".bak")
                lines.append("  %s：舊檔備份為 %s.bak" % (name, name))
            shutil.copy2(src, dst)
            lines.append("  %s：已還原成預設" % name)
        except OSError as e:
            lines.append("  %s：還原失敗 %s" % (name, e))
    lines.append("")
    lines.append("下次啟動就會用新的設定。")
    text = "\n".join(lines)
    print(text)
    try:
        from ui import w_diagnostic
        w_diagnostic.show("還原個人設定", "舊檔已備份成 .bak，需要時可以改回來。",
                          text, user_config_dir())
    except Exception:                                 # noqa: BLE001
        pass                                          # 沒有 GUI 也要能跑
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
    ap.add_argument("--cleanup", action="store_true",
                    help="刪除 t-Genie 側欄中由本工具建立的對話，不開啟 UI")
    ap.add_argument("--reset-config", action="store_true", dest="reset_config",
                    help="把個人設定檔還原成隨程式散佈的預設（舊檔備份為 .bak）")
    # 提示詞語言的對照實驗用。不寫進設定檔，只影響這一次執行 ——
    # A/B 要跑好幾輪，每輪都改設定檔太容易忘了改回去（§5.4 吃過三次虧）。

    args, qt_args = ap.parse_known_args()

    # 把隨程式散佈的預設設定種一份到個人目錄，讓使用者有可編輯的位置。
    # 打包後資源目錄是唯讀的（onefile 甚至是重開就消失的暫存解壓目錄）。
    # 只在檔案不存在時複製，已存在的個人修改原樣保留。
    try:
        from core.project import seeded_user_config
        for _name in CONFIG_FILES:
            seeded_user_config(_name)
    except Exception:                                 # noqa: BLE001
        pass                                          # 種不下去不該擋住啟動

    if args.reset_config:
        return _reset_config()

    if args.cleanup:
        return _cleanup(args)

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
    # **必須明確設調色盤。** Fusion 從系統調色盤取色，使用者的 Windows 開
    # 深色模式時，QSS 蓋不到的表面（下拉清單、QMessageBox、tooltip、
    # 右鍵選單、檔案對話框）全部會變成黑底 —— 2026-09-02 使用者回報
    # 「優先級下拉選單是黑色的、選不到」就是這個。見 theme.palette()。
    app.setPalette(theme.palette())
    app.setApplicationName("URD Studio")
    # 用鍵盤 Tab 到按鈕時畫焦點框（點滑鼠不畫）。見 common.install_focus_ring()。
    from ui.widgets.common import install_focus_ring
    install_focus_ring(app)

    # 使用者偏好的額外縮放。與 DPI 無關：DPI 管「不同螢幕上看起來一樣大」，
    # 這個管「我就是想要更大」。必須在建立任何 widget 之前套用。
    from core import i18n, settings
    theme.apply_scale(settings.get("ui_scale", 1.0))
    i18n.set_language(settings.get("ui_lang", "zh-TW"))

    app.setFont(theme.app_font())
    app.setStyleSheet(theme.qss())

    from ui.app import build_window
    build_window(args.provider)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
