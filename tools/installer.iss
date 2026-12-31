; Pd4Pdx Desktop by IZ7PDX - Windows installer (Inno Setup 6).
; It packs the portable folder built by tools/make_portable.py (python, ffmpeg, leandvb, libiio, libhackrf ...):
;   .venv\Scripts\python.exe tools\make_portable.py --keep
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DVersion=X.Y.Z tools\installer.iss
; Output: dist\Pd4Pdx Desktop Setup X.Y.Z.exe
; Per-user install (no administrator rights): %LOCALAPPDATA%\Programs\Pd4Pdx Desktop. The settings
; (registry SP8ESA\ESP32-DATV, %LOCALAPPDATA%\Pd4Pdx_Desktop) are kept on uninstall and update.
; Drivers are not installed silently: the last page offers Installa_driver.bat (it asks before each driver).

#ifndef Version
  #define Version "0.0.0"
#endif
#define Src "..\dist\Pd4Pdx_Desktop-v" + Version + "-win64"

[Setup]
AppId={{6F1D3C2A-9B47-4E1E-8D5A-3C7E1F0A2B44}
AppName=Pd4Pdx Desktop
AppVersion={#Version}
AppVerName=Pd4Pdx Desktop {#Version}
AppPublisher=IZ7PDX
AppComments=Amateur DATV and narrow-band station - based on ESP32-DATV v0.1.1 by SP8ESA
DefaultDirName={localappdata}\Programs\Pd4Pdx Desktop
DefaultGroupName=Pd4Pdx Desktop
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=Pd4Pdx Desktop Setup {#Version}
SetupIconFile=..\host\pd4pdx_desktop.ico
UninstallDisplayIcon={app}\host\pd4pdx_desktop.ico
UninstallDisplayName=Pd4Pdx Desktop {#Version}
LicenseFile={#Src}\LICENSE
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "pt"; MessagesFile: "compiler:Languages\Portuguese.isl"
Name: "nl"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "cs"; MessagesFile: "compiler:Languages\Czech.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"

[CustomMessages]
en.Drivers=Install the drivers (RTL-SDR, HackRF, ADALM-Pluto, VB-CABLE; asks before each one)
it.Drivers=Installa i driver (RTL-SDR, HackRF, ADALM-Pluto, VB-CABLE; chiede prima di ognuno)
en.Launch=Start Pd4Pdx Desktop
it.Launch=Avvia Pd4Pdx Desktop
en.Voices=Check the 4 English voices of the spoken alerts (installs the missing ones from Windows Update, as administrator)
it.Voices=Controlla le 4 voci inglesi degli avvisi vocali (installa quelle mancanti da Windows Update, come amministratore)
en.DriversIcon=Pd4Pdx Desktop drivers
it.DriversIcon=Driver di Pd4Pdx Desktop

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#Src}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; an update replaces the program; old compiled files and the previous Python libraries go
Type: filesandordirs; Name: "{app}\host\__pycache__"
Type: filesandordirs; Name: "{app}\python\Lib\site-packages"

[Icons]
Name: "{group}\Pd4Pdx Desktop"; Filename: "{app}\python\pythonw.exe"; Parameters: "-B ""{app}\host\tx_gui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\host\pd4pdx_desktop.ico"
Name: "{group}\{cm:DriversIcon}"; Filename: "{app}\Installa_driver.bat"; WorkingDir: "{app}"
Name: "{group}\README"; Filename: "{app}\README.md"
Name: "{group}\{cm:UninstallProgram,Pd4Pdx Desktop}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Pd4Pdx Desktop"; Filename: "{app}\python\pythonw.exe"; Parameters: "-B ""{app}\host\tx_gui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\host\pd4pdx_desktop.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\Installa_driver.bat"; Description: "{cm:Drivers}"; Flags: postinstall shellexec skipifsilent unchecked
; v0.57.1: always, before the last page: checks the 4 English alert voices and installs the missing ones (en-US / en-GB,
; Windows Update, one administrator prompt only if something is missing)
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\install_voices.ps1"" -Quiet"; WorkingDir: "{app}"; StatusMsg: "{cm:Voices}"; Flags: runhidden skipifsilent waituntilterminated
Filename: "{app}\python\pythonw.exe"; Parameters: "-B ""{app}\host\tx_gui.py"""; WorkingDir: "{app}"; Description: "{cm:Launch}"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\host\__pycache__"
