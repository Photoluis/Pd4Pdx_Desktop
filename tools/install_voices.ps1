# v0.57.0: English voices of Windows for the spoken alerts of Pd4Pdx Desktop (Satellites, rotator).
# Checks first which voices are there; only if some are missing asks for the administrator and adds the Windows
# feature "Text-to-speech" of the language (download from Windows Update, a few MB each).
#   en-US = Microsoft David (male 1), Mark (male 2), Zira (female 1)
#   en-GB = Microsoft Hazel / Susan (female 2), George
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File install_voices.ps1 [-Check] [-Quiet]
#   -Check  only prints what is there and what is missing (exit 0 = all there, 3 = something missing)
#   -Quiet  no pause at the end (installer)
param([switch]$Check, [switch]$Quiet, [switch]$Elevated)
$ErrorActionPreference = "Continue"
$tts = Join-Path $PSScriptRoot "..\host\tts_windows.ps1"
if (-not (Test-Path $tts)) { $tts = Join-Path $PSScriptRoot "tts_windows.ps1" }

function Get-Voices {
    $lines = & powershell -NoProfile -ExecutionPolicy Bypass -File $tts list 2>$null
    $lines | Where-Object { $_ -match '\|' }
}

function Get-Missing($voices) {
    $names = ($voices | ForEach-Object { ($_ -split '\|')[1] }) -join ";"
    $miss = @()
    if ($names -notmatch "David|Zira|Mark") { $miss += "en-US" }
    if ($names -notmatch "Hazel|Susan|Linda|Heera|Catherine|Aria|Jenny|Libby|Sonia|Heather") { $miss += "en-GB" }
    return $miss
}

$voices = Get-Voices
$missing = Get-Missing $voices
if (-not $Elevated) {
    Write-Host "Voices of Windows seen by Pd4Pdx Desktop:"
    $voices | ForEach-Object { Write-Host ("  " + $_) }
    if ($missing.Count -eq 0) { Write-Host "All the 4 alert voices are there: nothing to install." }
    else { Write-Host ("Missing English voices: " + ($missing -join ", ")) }
}
if ($Check) { if ($missing.Count -eq 0) { exit 0 } else { exit 3 } }
if ($missing.Count -eq 0) { if (-not $Quiet) { Start-Sleep 3 }; exit 0 }

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    $a = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Elevated")
    if ($Quiet) { $a += "-Quiet" }
    try { Start-Process powershell -Verb RunAs -ArgumentList $a -Wait } catch { Write-Host "Administrator refused: voices not installed." ; exit 4 }
    exit 0
}
$log = Join-Path $env:LOCALAPPDATA "Pd4Pdx_Desktop\voices.log"
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
try { Start-Transcript -Path $log -Append | Out-Null } catch {}
foreach ($p in $missing) {
    $name = "Language.TextToSpeech~~~$p~0.0.1.0"
    Write-Host "Installing $name (Windows Update)..."
    try {
        $st = Get-WindowsCapability -Online -Name $name -ErrorAction Stop
        Write-Host ("  state before: " + $st.State)
        $r = Add-WindowsCapability -Online -Name $name -ErrorAction Stop
        Write-Host ("  done, restart needed: " + $r.RestartNeeded)
        $st = Get-WindowsCapability -Online -Name $name
        Write-Host ("  state now: " + $st.State)
    }
    catch { Write-Host ("  failed: " + $_.Exception.Message) }
}
try { Stop-Transcript | Out-Null } catch {}
Write-Host "Restart Pd4Pdx Desktop to use the new voices."
if (-not $Quiet) { Start-Sleep 6 }
exit 0
