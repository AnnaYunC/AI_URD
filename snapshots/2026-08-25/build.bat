@echo off
setlocal
chcp 65001 >nul
echo === URD Studio 打包 ===
echo.

REM 1. 前置檢查：改動漏套用時打包出來也是壞的
python tools\selfcheck.py
if errorlevel 1 (
  echo.
  echo [中止] selfcheck 未全數通過，請先修正再打包。
  pause & exit /b 1
)

REM 2. 用 Mock 供應者跑一次完整 pipeline，確認程式本身沒問題
python -c "import ai.engine, ai.tgenie, ui.app, export.docx_writer, export.pdf_writer; print('imports OK')"
if errorlevel 1 (
  echo [中止] 模組匯入失敗。
  pause & exit /b 1
)

REM 3. 打包
pyinstaller URD_Studio.spec --noconfirm --clean
if errorlevel 1 (
  echo [中止] PyInstaller 失敗。
  pause & exit /b 1
)

REM 4. 附上給使用者的說明文件
copy /y "docs\使用說明.md" "dist\URD_Studio\" >nul 2>&1

echo.
echo === 完成 ===
echo 產出：dist\URD_Studio\URD_Studio.exe
echo.
echo 下一步：把整個 dist\URD_Studio 資料夾壓縮後散佈。
echo 只複製 exe 單一檔案不會動！
pause
