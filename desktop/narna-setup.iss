; Inno Setup script for NARNA Desktop (Windows)
; Built by scripts/build_desktop_exe.ps1 when Inno Setup is available.
; Installers write fresh files, so Mark of the Web from a downloaded zip
; does not land on the installed DLLs.

#define MyAppName "NARNA"
#define MyAppVersion "0.3.1"
#define MyAppPublisher "NARNA"
#define MyAppURL "https://narna.org"
#define MyAppExeName "NARNA.exe"

#ifndef SourceDir
  #define SourceDir "dist\NARNA-Desktop"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{A7C3E91F-4B2D-4E8A-9F1C-6D8B2E0A4C71}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\NARNA
DefaultGroupName=NARNA
DisableProgramGroupPage=yes
OutputDir={#OutputDir}
OutputBaseFilename=NARNA-Desktop-Setup
SetupIconFile=
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
