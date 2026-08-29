@echo off
setlocal
chcp 65001 >nul
echo === URD Studio 打包 ===
echo.

REM 1. 語法檢查。只掃自己的程式：compileall . 會連 .venv 裡的第三方
REM    Python 2 舊檔一起掃，產生與本專案無關的錯誤。
python -m compileall -q core ai ui export tools main.py
if errorlevel 1 (
  echo.
  echo [中止] 語法檢查失敗。
  pause & exit /b 1
)

REM 2. 改動是否全數套用。漏套用會打包出「看起來正常但功能失效」的版本。
python tools\selfcheck.py
if errorlevel 1 (
  echo.
  echo [中止] selfcheck 未全數通過，請先修正再打包。
  pause & exit /b 1
)

REM 3. 真的載入一次模組。compileall 只看語法，抓不到 import 錯誤與名稱遮蔽。
python -c "import ai.engine, ai.tgenie, ui.app, export.docx_writer, export.pdf_writer; print('imports OK')"
if errorlevel 1 (
  echo [中止] 模組匯入失敗。
  pause & exit /b 1
)

REM 4. 翻譯覆蓋率。缺翻譯不會擋打包，只提醒。
python tools\i18n_scan.py

REM 5. 打包
pyinstaller URD_Studio.spec --noconfirm --clean
if errorlevel 1 (
  echo [中止] PyInstaller 失敗。
  pause & exit /b 1
)

REM 6. 驗收打包產物。selfcheck 驗的是「原始碼有沒有改到」，
REM    這支驗的是「該收的檔案有沒有進到 dist 裡」，兩件事都會出錯。
python tools\verify_dist.py
if errorlevel 1 (
  echo.
  echo [警告] dist 內容不完整，請見上方清單。exe 可能在使用者端才失敗。
  pause
)

REM 7. 附上給使用者的說明文件與捷徑
copy /y "docs\URD_Studio_使用說明.docx" "dist\URD_Studio\" >nul 2>&1

> "dist\URD_Studio\連線測試.bat" echo @echo off
>> "dist\URD_Studio\連線測試.bat" echo cd /d "%%~dp0"
>> "dist\URD_Studio\連線測試.bat" echo start "" "URD_Studio.exe" --provider tgenie --selftest

> "dist\URD_Studio\產生診斷報告.bat" echo @echo off
>> "dist\URD_Studio\產生診斷報告.bat" echo cd /d "%%~dp0"
>> "dist\URD_Studio\產生診斷報告.bat" echo start "" "URD_Studio.exe" --report

> "dist\URD_Studio\清理對話.bat" echo @echo off
>> "dist\URD_Studio\清理對話.bat" echo cd /d "%%~dp0"
>> "dist\URD_Studio\清理對話.bat" echo start "" "URD_Studio.exe" --cleanup

echo.
echo === 完成 ===
echo 產出：dist\URD_Studio\URD_Studio.exe
echo.
echo 下一步：把整個 dist\URD_Studio 資料夾壓縮後散佈。
echo 只複製 exe 單一檔案不會動！
pause
