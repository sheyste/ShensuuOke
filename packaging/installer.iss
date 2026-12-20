#ifndef MyAppVersion
  #define MyAppVersion "1.0.45"
#endif

[Setup]
AppId={{8E9B7D4A-4C3B-4A2E-9F1A-6B8D2C5E3A10}
AppName=ShensuuOke
AppVersion={#MyAppVersion}
AppPublisher=ShensuuOke
DefaultDirName={autopf}\ShensuuOke
DefaultGroupName=ShensuuOke
AllowNoIcons=yes
OutputDir=..\dist
OutputBaseFilename=ShensuuOke-Setup-v{#MyAppVersion}
SetupIconFile=..\app\resources\icons\logo.ico
UninstallDisplayIcon={app}\ShensuuOke.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\ShensuuOke\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ShensuuOke"; Filename: "{app}\ShensuuOke.exe"
Name: "{group}\{cm:UninstallProgram,ShensuuOke}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ShensuuOke"; Filename: "{app}\ShensuuOke.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ShensuuOke.exe"; Description: "{cm:LaunchProgram,ShensuuOke}"; Flags: nowait postinstall skipifsilent
