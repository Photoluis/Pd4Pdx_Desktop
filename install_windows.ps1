# Pd4Pdx Desktop by IZ7PDX - installer for Windows 10/11
# Based on ESP32-DATV v0.1.1 by SP8ESA (PolyForm Noncommercial 1.0.0)
#
# Run from the extracted folder:
#   powershell -ExecutionPolicy Bypass -File .\install_windows.ps1
# What it does: creates .venv in this folder, installs PyQt5/pyserial/numpy, checks FFmpeg
# (offers winget Gyan.FFmpeg), creates Desktop and Start menu shortcuts. Nothing outside this
# folder except the shortcuts (and FFmpeg/Python only if you answer yes).
param([switch]$NoShortcuts, [switch]$Yes)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
Write-Host "Pd4Pdx Desktop by IZ7PDX - installation in $Root" -ForegroundColor Cyan

function Ask($q) { if ($Yes) { return $true }; return (Read-Host "$q [s/N]") -match '^(s|si|y|yes)$' }

# 1. Python 3.9+
$py = $null
foreach ($c in @("py -3", "python")) {
    try {
        $v = & cmd /c "$c -c ""import sys;print('%d.%d'%sys.version_info[:2])""" 2>$null
        if ($LASTEXITCODE -eq 0 -and [version]$v -ge [version]"3.9") { $py = $c; break }
    } catch {}
}
if (-not $py) {
    Write-Host "Python 3.9+ non trovato." -ForegroundColor Yellow
    if (Ask "Installare Python 3.12 con winget?") {
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        Write-Host "Chiudi e riapri PowerShell, poi rilancia questo script." -ForegroundColor Yellow
    }
    exit 1
}
Write-Host "Python: $py ($v)"

# 2. Virtual environment and packages
if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) {
    & cmd /c "$py -m venv ""$Root\.venv"""
}
& "$Root\.venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
& "$Root\.venv\Scripts\python.exe" -m pip install -r "$Root\host\requirements-gui.txt" --quiet
& "$Root\.venv\Scripts\python.exe" -c "import PyQt5, serial, numpy, rtlsdr; print('Pacchetti Python OK (GUI, RTL-SDR)')"
& "$Root\.venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, r'$Root\host'); import pluto; pluto.load_iio(); print('ADALM-Pluto: libiio OK')"
if (-not (Test-Path "$Root\sdr\libiio\libiio.dll")) {
    Write-Host "ADALM-Pluto: libiio 0.26 per Windows non trovata in sdr\libiio (vedi README): la Pluto restera' spenta." -ForegroundColor Yellow
}

# 3. FFmpeg (NVENC needs an NVIDIA GPU and an FFmpeg build with nvenc, e.g. Gyan full)
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host "FFmpeg non trovato nel PATH." -ForegroundColor Yellow
    if (Ask "Installare FFmpeg (Gyan.FFmpeg) con winget?") {
        winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
        Write-Host "FFmpeg installato: riapri la sessione perche' il PATH si aggiorni." -ForegroundColor Yellow
    }
} else {
    $enc = (& ffmpeg -hide_banner -encoders 2>$null) -join "`n"
    $list = @("libx264", "libx265", "h264_nvenc", "hevc_nvenc") | Where-Object { $enc -match "\s$_\s" }
    Write-Host ("FFmpeg: " + (Get-Command ffmpeg).Source + " - encoder: " + ($list -join ", "))
}

# 4. Shortcuts
if (-not $NoShortcuts) {
    $shell = New-Object -ComObject WScript.Shell
    $targets = @([Environment]::GetFolderPath("Desktop"), (Join-Path ([Environment]::GetFolderPath("Programs")) ""))
    foreach ($dir in $targets) {
        $lnk = $shell.CreateShortcut((Join-Path $dir "Pd4Pdx Desktop.lnk"))
        $lnk.TargetPath = "$Root\.venv\Scripts\pythonw.exe"
        $lnk.Arguments = "-B `"$Root\host\tx_gui.py`""
        $lnk.WorkingDirectory = $Root
        $lnk.IconLocation = "$Root\host\esp32_datv.ico"
        $lnk.Description = "Pd4Pdx Desktop by IZ7PDX"
        $lnk.Save()
    }
    Write-Host "Collegamenti creati sul Desktop e nel menu Start."
}
Write-Host "Fatto. Avvio: collegamento 'Pd4Pdx Desktop' oppure Pd4Pdx_Desktop.bat" -ForegroundColor Green
