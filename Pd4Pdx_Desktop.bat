@echo off
rem Pd4Pdx Desktop by IZ7PDX - launcher (no console window)
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -B "host\tx_gui.py" %*
) else (
    echo .venv not found: run install_windows.ps1 first, or starting with the system Python.
    start "" pyw -3 -B "host\tx_gui.py" %*
)
