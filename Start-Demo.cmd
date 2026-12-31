@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo Preparing One Accord. First launch requires internet access and Python 3.13.
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto failed
".venv\Scripts\python.exe" demo.py %1 || goto failed
exit /b 0
:failed
echo Setup failed. Check Python and your connection to the Python package index.
if not "%~1"=="--check" pause
exit /b 1
