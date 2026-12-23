@echo off
chcp 65001 >nul
title Shiur publishing server - closing this window stops the server
cd /d "%~dp0"
call "%~dp0tools\find-python.cmd"
if errorlevel 1 (
  pause
  exit /b 1
)
"%PY%" -X utf8 -m app serve --open
if errorlevel 1 pause
