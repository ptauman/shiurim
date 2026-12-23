@echo off
rem Finds Python 3.12 (64-bit) and puts its full path in PY. The packages in libs\ work only with this version.
rem Called by the .cmd files in the project folder. Returns errorlevel 1 when it is not found.
set "PY="
call :try "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
call :try "%ProgramFiles%\Python312\python.exe"
for /f "delims=" %%P in ('py -3.12 -c "import sys; print(sys.executable)" 2^>nul') do call :try "%%P"
if defined PY exit /b 0
echo Python 3.12 (64-bit) was not found.
echo Install it from https://www.python.org/downloads/release/python-31210/ and try again.
exit /b 1

:try
if defined PY exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "import sys; sys.exit(sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32)" >nul 2>nul
if not errorlevel 1 set "PY=%~1"
exit /b 0
