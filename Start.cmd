@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Setting up PodMinutes for the first time...
    py -3.12 -m venv .venv || goto setup_error
)
".venv\Scripts\python.exe" -c "import bleak, PySide6.QtWidgets, winrt.windows.devices.bluetooth" >nul 2>nul
if errorlevel 1 (
    echo Installing PodMinutes dependencies...
    ".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt || goto setup_error
)
start "" ".venv\Scripts\pythonw.exe" "podminutes.py"
exit /b
:setup_error
echo Setup failed. Check your internet connection and install Python 3.12 with the Windows launcher.
pause
exit /b 1
