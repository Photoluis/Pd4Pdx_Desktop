@echo off
rem Pd4Pdx RTL Debug by IZ7PDX - RX only, receive chain of Pd4Pdx Desktop v0.6.2
cd /d "%~dp0"
set PY=%~dp0..\..\.venv\Scripts\pythonw.exe
if exist "%PY%" (
    start "" "%PY%" -B rtl_debug.py
) else (
    echo .venv of Pd4Pdx Desktop not found: run install_windows.ps1 first.
    pause
)
