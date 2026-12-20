@echo off
setlocal
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\hermes\tools\python-3.14.9+20261021-win32-x64\python.exe"
if not exist "%PY%" goto use_launcher
"%PY%" -B -E -S dashboard.py
goto result
:use_launcher
where py >nul 2>&1
if errorlevel 1 goto missing
py -3 -B -E -S dashboard.py
:result
if errorlevel 1 goto failed
exit /b 0
:missing
echo No supported Python launcher was found.
goto failed
:failed
echo OpenWing could not start. See the error above.
pause
exit /b 1
