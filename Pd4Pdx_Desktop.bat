@echo off
rem Pd4Pdx Desktop by IZ7PDX - launcher (no console window)
rem Portable package: python\ (embedded) and ffmpeg\bin next to this file. Development tree: .venv
cd /d "%~dp0"
if exist "ffmpeg\bin\ffmpeg.exe" set "PATH=%~dp0ffmpeg\bin;%PATH%"
if exist "python\pythonw.exe" (
    start "" "python\pythonw.exe" -B "host\tx_gui.py" %*
) else if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -B "host\tx_gui.py" %*
) else (
    echo Python not found: unzip the portable package again, or run install_windows.ps1 first.
    start "" pyw -3 -B "host\tx_gui.py" %*
)
