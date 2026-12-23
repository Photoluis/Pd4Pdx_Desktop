@echo off
rem Pd4Pdx Desktop - drivers for RTL-SDR, HackRF, ADALM-Pluto, SDRplay API, VB-CABLE (asks before each one)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_drivers.ps1" %*
pause
