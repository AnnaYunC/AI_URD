# -*- mode: python ; coding: utf-8 -*-
"""URD Studio 打包規格。

用法（在專案根目錄，已啟用 venv）：
    pyinstaller URD_Studio.spec --noconfirm --clean

刻意用 .spec 而不是一長串命令列參數：Playwright 的 driver 收集規則寫在命令列
會非常難讀，而且參數一多就容易漏掉某一項卻不會報錯（打包成功、執行才壞）。

刻意用 onedir 而不是 onefile：
- onefile 每次啟動都要把上百 MB 解壓到 %TEMP%，冷啟動要十幾秒。
- Playwright 的 node driver 從暫存目錄執行時，部分公司防毒會直接攔截。
- onedir 也讓使用者能直接看到 config/ 與 samples/，出問題時容易診斷。
"""

import os
from PyInstaller.utils.hooks import collect_all

block_cipher = None

# ---------------------------------------------------------------------------
# Qt 瘦身
#
# 全專案只用到四個 Qt 模組（原始碼實測：QtWidgets 43 處、QtCore 31、
# QtGui 26、QtPrintSupport 1；QtTest 只出現在 tools/ 的驗收腳本，不出貨）。
# 但 PyInstaller 的 PyQt5 hook 會把整組 Qt 執行檔收進來 —— .venv 裡光
# PyQt5 就 148MB，其中 Qt5/ 佔 123MB。
#
# **兩層過濾缺一不可**：`excludes` 擋的是 Python 綁定（.pyd），
# 下面的 `_drop_binary()` 擋的是 Qt 自己的 DLL。只做前者的話，
# DLL 仍然會因為間接相依被收進去，而那才是佔空間的部分。
# ---------------------------------------------------------------------------

# 圖形後備方案：軟體 OpenGL（opengl32sw.dll，單一檔案 20MB）與 ANGLE
# （d3dcompiler_47 + libGLESv2 + libEGL，約 11MB）。純 QtWidgets 走的是
# raster 繪圖引擎，理論上兩者都用不到（它們是給 QtQuick/QML 場景圖的）。
#
# **但預設保留。** 拿掉之後的失敗長相是「程式啟動了、卻沒有視窗」——
# 部分 VDI／遠端桌面沒有可用的顯示驅動時，Qt 正是靠這條路才畫得出畫面，
# 而那種環境只有在公司才驗得到，在使用者端又極難診斷。
# 公司環境實際開過一次、確認畫面正常之後，把這裡改成 False 就能再省 31MB。
KEEP_GRAPHICS_FALLBACK = True

# 沒有用到的 PyQt5 子模組（擋 .pyd）。QtSvg 一併排除：專案沒有任何 SVG
# 資源，圖示是 None，流程圖匯出走的是 QPixmap 的內建 PNG 編碼器。
_UNUSED_QT_BINDINGS = [
    "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.QtQuickWidgets", "PyQt5.QtQuick3D",
    "PyQt5.QtNetwork", "PyQt5.QtWebSockets", "PyQt5.QtWebChannel",
    "PyQt5.QtMultimedia", "PyQt5.QtMultimediaWidgets", "PyQt5.QtSql",
    "PyQt5.QtTest", "PyQt5.QtDesigner", "PyQt5.QtXmlPatterns", "PyQt5.QtXml",
    "PyQt5.QtBluetooth", "PyQt5.QtNfc", "PyQt5.QtPositioning", "PyQt5.QtLocation",
    "PyQt5.QtSerialPort", "PyQt5.QtSensors", "PyQt5.QtHelp", "PyQt5.QtDBus",
    "PyQt5.QtOpenGL", "PyQt5.QtSvg", "PyQt5.QtTextToSpeech", "PyQt5.QtRemoteObjects",
    "PyQt5.QtWinExtras", "PyQt5.Qt3DCore", "PyQt5.Qt3DRender", "PyQt5.QtChart",
    "PyQt5.QtDataVisualization",
]

# 對應的 Qt DLL（擋二進位檔）。檔名一律小寫比對。
# OpenSSL（libcrypto / libssl / libeay32 / ssleay32）是 Qt5Network 的相依，
# 而程式從未 import QtNetwork —— 所有網路行為都在 Playwright 的 node driver 裡。
_DROP_DLLS = {
    "qt5designer.dll", "qt5quick.dll", "qt5quickwidgets.dll", "qt5quicktemplates2.dll",
    "qt5quickcontrols2.dll", "qt5quickparticles.dll", "qt5quickshapes.dll",
    "qt5quicktest.dll", "qt5qml.dll", "qt5qmlmodels.dll", "qt5qmlworkerscript.dll",
    "qt5xmlpatterns.dll", "qt5xml.dll", "qt5network.dll", "qt5websockets.dll",
    "qt5webchannel.dll", "qt5multimedia.dll", "qt5multimediawidgets.dll",
    "qt5multimediaquick.dll", "qt5sql.dll", "qt5test.dll", "qt5bluetooth.dll",
    "qt5nfc.dll", "qt5positioning.dll", "qt5positioningquick.dll", "qt5location.dll",
    "qt5serialport.dll", "qt5sensors.dll", "qt5help.dll", "qt5dbus.dll",
    "qt5opengl.dll", "qt5svg.dll", "qt5texttospeech.dll", "qt5remoteobjects.dll",
    "qt5winextras.dll", "qt5charts.dll", "qt5datavisualization.dll",
    "qt53dcore.dll", "qt53drender.dll", "qt53dinput.dll", "qt53dlogic.dll",
    "qt53danimation.dll", "qt53dextras.dll", "qt53dquick.dll",
    "libcrypto-1_1-x64.dll", "libssl-1_1-x64.dll", "libeay32.dll", "ssleay32.dll",
}
if not KEEP_GRAPHICS_FALLBACK:
    _DROP_DLLS |= {"opengl32sw.dll", "d3dcompiler_47.dll",
                   "libglesv2.dll", "libegl.dll"}

# Qt 內建的翻譯檔（標準對話框按鈕文字等）。程式自己的介面翻譯走
# config/i18n/*.json，這裡只需要留使用者可能用到的語系；其餘約三十種語言
# 全部拿掉。**留 ja / de 是為了 JASM / ESMC** —— 那兩邊的同仁還沒接手，
# 但把他們的系統對話框變成英文不是我們該替他們做的決定。
_KEEP_QT_LOCALES = ("zh_tw", "zh_cn", "en", "ja", "de")

# --- 隨程式散佈的唯讀資源。core.project.resource_dir() 會去這裡找 ---
datas = [
    ("ai/prompts", "ai/prompts"),        # 提示詞模板，使用者可自行改版
    ("config", "config"),                # 預設的 t-Genie selector 與共用詞表
    ("samples", "samples"),              # 範例逐字稿，讓新使用者能先試跑
    ("tools/report.py", "tools"),        # --report 用 runpy 執行它，必須是實體檔案
]
# Noto Sans TC（OFL，授權檔一起帶）：**有才收**。公司那台下載不到字型檔（2026-10-20），
# 寫死的話 PyInstaller 找不到來源資料夾會直接失敗。沒收進去時介面照樣是微軟正黑體，
# PDF／HTML 的字型清單 Noto 後面接著微軟正黑體。
if os.path.isfile(os.path.join("fonts", "NotoSansTC-VF.ttf")):
    datas.append(("fonts", "fonts"))
    print("[URD Studio] 收進字型 fonts/NotoSansTC-VF.ttf")
else:
    print("[URD Studio] 沒有 fonts/NotoSansTC-VF.ttf：不收字型，匯出改用微軟正黑體")
binaries = []
hiddenimports = []

# --- Playwright ---
# 它的 node driver 是外部執行檔，不會被 PyInstaller 的相依分析找到，
# 必須整包收進來。channel="chrome" 會用系統既有的 Chrome，
# 所以「瀏覽器本體」不需要打包，只需要 driver。
# greenlet 是 Playwright **sync API** 的底層：sync_playwright() 靠它在
# 單一執行緒上同步化非同步呼叫。PyInstaller 的相依分析看不到這層（它是
# 在 C 擴充裡被引用的），漏收的話打包成功、執行才炸，而且錯誤訊息與
# Playwright 無關，非常難查。
for pkg in ("playwright", "greenlet"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += [
    "PyQt5.QtPrintSupport",   # PDF 匯出用，只在 export/pdf_writer.py 內動態 import
    "docx",                   # python-docx，同樣是延遲 import
    "win32com.client",        # 舊版 .doc 轉檔，延遲 import
    "pythoncom",
    "olefile",                # 舊版 .doc / IRM 偵測用，延遲 import
    "pypdf",                  # 參考附件的 PDF，延遲 import
]

a = Analysis(
    ["main.py"],
    pathex=[os.path.abspath(".")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 明確排除沒用到的重量級套件，避免 PyInstaller 因為間接相依而整包拉進來
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "scipy",
              "PyQt5.QtWebEngineWidgets", "PyQt5.QtWebEngineCore",
              "PIL", "pytest", "IPython"] + _UNUSED_QT_BINDINGS,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)


# --- 第二層過濾：把 Qt 的 DLL 與多餘語系檔真的從輸出裡拿掉 ---------------
# Analysis 跑完才做，因為要過濾的是它「分析出來的結果」。
def _drop_binary(entry) -> bool:
    name = str(entry[0]).replace("\\", "/").split("/")[-1].lower()
    if name not in _DROP_DLLS:
        return False
    # **只丟 Qt 自己的檔案。** 判斷條件再加一道來源路徑檢查：
    # `libcrypto` / `libeay32` 這種名字別的套件也可能有（例如 Playwright 的
    # driver），僅憑檔名就刪，會在某天悄悄拆掉別人的相依。
    src = str(entry[1]).replace("\\", "/").lower() if len(entry) > 1 and entry[1] else ""
    return name.startswith("qt5") or "pyqt5" in src or "/qt5/" in src


def _drop_translation(entry) -> bool:
    dest = str(entry[0]).replace("\\", "/").lower()
    if "qt5/translations/" not in dest:
        return False                      # 不是 Qt 翻譯檔，一律保留
    return not any(("_%s.qm" % loc) in dest for loc in _KEEP_QT_LOCALES)


_before = (len(a.binaries), len(a.datas))
a.binaries = [b for b in a.binaries if not _drop_binary(b)]
a.datas = [d for d in a.datas if not _drop_translation(d)]
print("[URD Studio] Qt 瘦身：binaries %d -> %d，datas %d -> %d（圖形後備方案：%s）"
      % (_before[0], len(a.binaries), _before[1], len(a.datas),
         "保留" if KEEP_GRAPHICS_FALLBACK else "已移除"))

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="URD_Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                # UPX 壓縮常被公司防毒誤判為加殼惡意程式，關掉
    console=False,            # 沒有黑色命令列視窗
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,                # 有 .ico 就填路徑
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="URD_Studio",
)
