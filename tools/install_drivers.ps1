# Pd4Pdx Desktop by IZ7PDX - drivers for Windows 10/11 x64 (run Installa_driver.bat)
#
#   Installa_driver.bat            asks before each driver
#   Installa_driver.bat -Status    only shows what is installed
#   Installa_driver.bat -Yes       installs everything that is missing without asking
#   Installa_driver.bat -Only rtl,hackrf,pluto,sdrplay,vbcable
#
# RTL-SDR and HackRF: WinUSB with wdi-simple (libwdi, the engine of Zadig), also with the device unplugged
#   (the driver goes into the driver store and is used when the device is plugged in).
# ADALM-Pluto: official ADI installer from GitHub (checked by SHA-256).
# VB-CABLE (VB-Audio, donationware): official zip from vb-audio.com (checked by SHA-256), installed silently.
# SDRplay API 3.x: the SDRplay site does not allow automatic downloads: the download page is opened.
param([switch]$Status, [switch]$Yes, [string]$Only = "")
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$It = (Get-Culture).TwoLetterISOLanguageName -eq "it"
function M($it, $en) { if ($It) { $it } else { $en } }
$LogDir = Join-Path $env:LOCALAPPDATA "Pd4Pdx_Desktop"
New-Item -ItemType Directory -Force $LogDir | Out-Null
$Log = Join-Path $LogDir "drivers.log"
function L($text, $color = "Gray") { Write-Host $text -ForegroundColor $color; Add-Content $Log ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $text) }

# Administrator rights are needed to install drivers (not for -Status)
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $Status -and -not $admin) {
    Write-Host (M "Servono i diritti di amministratore: confermo la richiesta di Windows..." "Administrator rights needed: confirm the Windows prompt...") -ForegroundColor Yellow
    $a = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$($MyInvocation.MyCommand.Path)`"")
    if ($Yes) { $a += "-Yes" }
    if ($Only) { $a += @("-Only", $Only) }
    Start-Process powershell -Verb RunAs -ArgumentList $a -Wait
    exit
}

$Want = if ($Only) { $Only.ToLower().Split(",") | ForEach-Object { $_.Trim() } } else { @("rtl", "hackrf", "pluto", "sdrplay", "vbcable") }
function Ask($q) { if ($Yes) { return $true }; return (Read-Host "$q [s/N]") -match '^(s|si|y|yes)$' }
$Tmp = Join-Path $env:TEMP "pd4pdx_drivers"
New-Item -ItemType Directory -Force $Tmp | Out-Null

function Get-Usb($vidpid) {
    Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -match [regex]::Escape($vidpid) }
}
function Service-Of($dev) {
    try { (Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName DEVPKEY_Device_Service -ErrorAction Stop).Data } catch { "" }
}
function Download($url, $file, $sha) {
    $out = Join-Path $Tmp $file
    if (-not (Test-Path $out) -or (Get-FileHash $out -Algorithm SHA256).Hash -ne $sha.ToUpper()) {
        L ((M "Scarico " "Downloading ") + $url)
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
    }
    $got = (Get-FileHash $out -Algorithm SHA256).Hash
    if ($got -ne $sha.ToUpper()) { throw ((M "SHA-256 diverso per " "SHA-256 mismatch for ") + "$file : $got") }
    return $out
}

# ---------- WinUSB (RTL-SDR, HackRF) ----------
$Wdi = Join-Path $Root "sdr\wdi\wdi-simple.exe"
function WinUsb($label, $name, $vid, $prod, $mi) {
    $vid = [int]$vid; $prod = [int]$prod
    $id = "VID_{0:X4}&PID_{1:X4}" -f $vid, $prod
    $devs = @(Get-Usb $id)
    if ($mi -ne $null) { $devs = @($devs | Where-Object { $_.InstanceId -match ("MI_{0:D2}" -f $mi) }) }
    $winusb = @($devs | Where-Object { (Service-Of $_) -match "^WinUSB$" })
    $present = @($devs | Where-Object { $_.Present })
    if ($winusb.Count -gt 0) { L ("  $label {0}: WinUSB {1}" -f $id, (M "gia' installato" "already installed")) "Green"; return }
    $state = if ($present.Count -gt 0) { (M "collegato, driver " "plugged in, driver ") + (Service-Of $present[0]) } else { M "non collegato" "not plugged in" }
    L "  $label $id : $state" "Yellow"
    if ($Status) { return }
    if (-not (Test-Path $Wdi)) { L (M "  manca sdr\wdi\wdi-simple.exe: usare Zadig (https://zadig.akeo.ie), driver WinUSB" "  sdr\wdi\wdi-simple.exe missing: use Zadig (https://zadig.akeo.ie), WinUSB driver") "Red"; return }
    if (-not (Ask ((M "Installare il driver WinUSB per " "Install the WinUSB driver for ") + "$label ($id)?"))) { return }
    $wargs = @("-n", $name, "-m", "Pd4Pdx Desktop", "-v", ("0x{0:X4}" -f $vid), "-p", ("0x{0:X4}" -f $prod), "-t", "0", "-s", "-o", "120000",
              "-d", (Join-Path $Tmp "wdi_$id"))
    if ($mi -ne $null) { $wargs += @("-i", "$mi") }
    $p = Start-Process $Wdi -ArgumentList $wargs -Wait -PassThru -NoNewWindow
    if ($p.ExitCode -eq 0) { L ((M "  WinUSB installato per " "  WinUSB installed for ") + $label) "Green" }
    else { L ((M "  wdi-simple errore " "  wdi-simple error ") + $p.ExitCode + (M " (piano B: Zadig, Options > List All Devices, WinUSB)" " (fallback: Zadig, Options > List All Devices, WinUSB)")) "Red" }
}

# ---------- ADALM-Pluto ----------
$PlutoUrl = "https://github.com/analogdevicesinc/plutosdr-m2k-drivers-win/releases/download/v0.9/PlutoSDR-M2k-USB-Drivers.exe"
$PlutoSha = "c53dac79be6af8e268b2b5460856d46501f3a61c7b820cbfc3fe24288960550d"
function Pluto-Installed {
    $keys = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*"
    return [bool](Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -match "PlutoSDR|M2k-USB|PlutoSDR-M2k" })
}
function Pluto {
    $ok = Pluto-Installed
    $dev = @(Get-Usb "VID_0456&PID_B673" | Where-Object { $_.Present })
    $d = if ($dev.Count) { M ", collegata" ", plugged in" } else { "" }
    if ($ok) { L ("  ADALM-Pluto: " + (M "driver ADI installati" "ADI drivers installed") + $d) "Green"; return }
    L ("  ADALM-Pluto: " + (M "driver ADI non installati" "ADI drivers not installed") + $d) "Yellow"
    if ($Status) { return }
    if (-not (Ask (M "Scaricare e installare i driver USB ufficiali ADI (v0.9)?" "Download and install the official ADI USB drivers (v0.9)?"))) { return }
    $exe = Download $PlutoUrl "PlutoSDR-M2k-USB-Drivers.exe" $PlutoSha
    $p = Start-Process $exe -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
    L ("  ADALM-Pluto: " + (M "installatore ADI uscito con codice " "ADI installer exit code ") + $p.ExitCode) $(if ($p.ExitCode -eq 0) { "Green" } else { "Red" })
}

# ---------- SDRplay API ----------
function Sdrplay {
    $dll = "C:\Program Files\SDRplay\API\x64\sdrplay_api.dll"
    $svc = Get-Service -Name "SDRplayAPIService" -ErrorAction SilentlyContinue
    if (Test-Path $dll) {
        $v = (Get-Item $dll).VersionInfo.ProductVersion; if (-not $v) { $v = (M "installata" "installed") }
        L ("  SDRplay API: $v" + $(if ($svc) { ", " + (M "servizio " "service ") + $svc.Status } else { "" })) "Green"; return
    }
    L ("  SDRplay API 3.x: " + (M "non installata (serve solo per RSPdx/RSP1/RSP2/RSPduo)" "not installed (only needed for RSPdx/RSP1/RSP2/RSPduo)")) "Yellow"
    if ($Status) { return }
    if (-not (Ask (M "Aprire la pagina ufficiale di download della SDRplay API (licenza SDRplay)?" "Open the official SDRplay API download page (SDRplay licence)?"))) { return }
    Start-Process "https://www.sdrplay.com/api/"
    Write-Host (M "Scarica 'API 3.x for Windows', installala, poi premi INVIO qui." "Download 'API 3.x for Windows', install it, then press ENTER here.") -ForegroundColor Cyan
    if (-not $Yes) { Read-Host | Out-Null }
    if (Test-Path $dll) { L "  SDRplay API OK" "Green" } else { L (M "  SDRplay API ancora assente" "  SDRplay API still missing") "Yellow" }
}

# ---------- VB-CABLE ----------
$VbUrl = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip"
$VbSha = "b950e39f01af1d04ea623c8f6d8eb9b6ea5c477c637295fabf20631c85116bfb"
function VbCable {
    $dev = @(Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match "VB-Audio Virtual Cable|CABLE Input|CABLE Output" })
    if ($dev.Count) { L ("  VB-CABLE: " + (M "installato" "installed")) "Green"; return }
    L ("  VB-CABLE: " + (M "non installato (serve per HSmodem e per i programmi digitali esterni)" "not installed (needed for HSmodem and external digital-mode programs)")) "Yellow"
    if ($Status) { return }
    Write-Host (M "VB-CABLE e' di VB-Audio Software (donationware): installandolo accetti la sua licenza (https://vb-audio.com/Cable/)." "VB-CABLE is by VB-Audio Software (donationware): installing it you accept its licence (https://vb-audio.com/Cable/).") -ForegroundColor Cyan
    if (-not (Ask (M "Scaricare e installare VB-CABLE dal sito ufficiale?" "Download and install VB-CABLE from the official site?"))) { return }
    $zip = Download $VbUrl "VBCABLE_Driver_Pack45.zip" $VbSha
    $dir = Join-Path $Tmp "vbcable"
    if (Test-Path $dir) { Remove-Item -Recurse -Force $dir }
    Expand-Archive $zip $dir
    $p = Start-Process (Join-Path $dir "VBCABLE_Setup_x64.exe") -ArgumentList "-i", "-h" -Wait -PassThru
    L ("  VB-CABLE: " + (M "installatore uscito con codice " "installer exit code ") + $p.ExitCode + (M " (riavvio di Windows consigliato)" " (Windows restart recommended)")) $(if ($p.ExitCode -eq 0) { "Green" } else { "Yellow" })
}

L ("Pd4Pdx Desktop - " + (M "driver" "drivers") + " ($Root)") "Cyan"
try {
    if ($Want -contains "rtl") {
        WinUsb "RTL-SDR (RTL2838)" "RTL2838UHIDIR" 0x0BDA 0x2838 0
        WinUsb "RTL-SDR (RTL2832)" "RTL2832U" 0x0BDA 0x2832 0
    }
    if ($Want -contains "hackrf") { WinUsb "HackRF One" "HackRF One" 0x1D50 0x6089 $null }
    if ($Want -contains "pluto") { Pluto }
    if ($Want -contains "sdrplay") { Sdrplay }
    if ($Want -contains "vbcable") { VbCable }
} catch {
    L ((M "ERRORE: " "ERROR: ") + $_.Exception.Message) "Red"
}
L ((M "Registro: " "Log: ") + $Log) "Cyan"
