@echo off
rem Freelance bot: local start on Windows. Double-click this file.
rem The texts below are in English on purpose: cmd.exe shows them correctly on any system.
rem The bot itself talks to you in Russian or Ukrainian.
setlocal
cd /d "%~dp0"
title Freelance bot

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto no_python

%PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 goto old_python

if exist ".venv\Scripts\python.exe" goto have_venv
echo First start: preparing the bot, this takes a minute or two...
%PY% -m venv .venv
if errorlevel 1 goto venv_failed

:have_venv
set "VPY=.venv\Scripts\python.exe"
set "PYTHONUTF8=1"
"%VPY%" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto pip_failed

"%VPY%" -m freelance_bot setup
if errorlevel 1 goto finish

echo.
echo The bot is running. Keep this window open. To stop it press Ctrl+C or close the window.
echo.
"%VPY%" -m freelance_bot serve
goto finish

:no_python
echo Python was not found on this computer.
echo Install Python 3.11 or newer from https://www.python.org/downloads/
echo In the installer tick "Add python.exe to PATH", then start this file again.
goto finish

:old_python
echo This Python is too old. The bot needs Python 3.11 or newer.
echo Install a new one from https://www.python.org/downloads/ and start this file again.
goto finish

:venv_failed
echo Could not create the .venv folder. Try to move the bot folder to a simple path, for example C:\freelance-bot
goto finish

:pip_failed
echo Could not install the libraries. Check the internet connection and start this file again.
goto finish

:finish
echo.
pause
endlocal
