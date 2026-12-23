@echo off
chcp 65001 >nul
title Shiur publishing - connections
cd /d "%~dp0"
call "%~dp0tools\find-python.cmd"
if errorlevel 1 (
  pause
  exit /b 1
)
:menu
echo.
echo   1  Connect the Google API (not needed: Drive and Gmail work through Chrome)
echo   2  Open the publishing Chrome (log in to WhatsApp and Kol HaLashon)
echo   3  Check every connection (read only, sends nothing)
echo   4  Save the Playwright Extension token (copied from the extension)
echo   0  Exit
echo.
set "CHOICE="
set /p CHOICE=Choice:
if "%CHOICE%"=="1" "%PY%" -X utf8 -m app connect-google
if "%CHOICE%"=="2" "%PY%" -X utf8 -m app open-browser
if "%CHOICE%"=="3" "%PY%" -X utf8 -m app check
if "%CHOICE%"=="4" (
  set "TOKEN="
  set /p TOKEN=Token: 
  call "%PY%" -X utf8 -m app save-extension-token %%TOKEN%%
)
if "%CHOICE%"=="0" exit /b 0
goto menu
