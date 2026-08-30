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

# --- 隨程式散佈的唯讀資源。core.project.resource_dir() 會去這裡找 ---
datas = [
    ("ai/prompts", "ai/prompts"),        # 提示詞模板，使用者可自行改版
    ("config", "config"),                # 預設的 t-Genie selector 與共用詞表
    ("samples", "samples"),              # 範例逐字稿，讓新使用者能先試跑
    ("tools/report.py", "tools"),        # --report 用 runpy 執行它，必須是實體檔案
]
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
              "PIL", "pytest", "IPython"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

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
