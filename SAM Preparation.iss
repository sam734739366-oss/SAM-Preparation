; SAM Preparation 1.0.0 - Inno Setup 6 script
; Build dist\SAM Preparation first with build_windows.py.
; User data under %LOCALAPPDATA%\SAM Preparation is intentionally never installed,
; overwritten, or removed by this installer/uninstaller.

#define MyAppName "SAM Preparation"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "SAM Preparation Team"

[Setup]
AppId={{7D5B9B18-0B8E-4B5C-A8FD-9C0F26B8D521}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#SourcePath}installer\Output
OutputBaseFilename=SAM-Preparation-Setup
SetupIconFile={#SourcePath}resources\icons\sam.ico
UninstallDisplayIcon={app}\{#MyAppName}.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
CreateUninstallRegKey=yes
UninstallDisplayName={#MyAppName}
VersionInfoVersion=1.0.0.0
VersionInfoProductName={#MyAppName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: checkedonce

[Files]
Source: "{#SourcePath}dist\SAM Preparation\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourcePath}README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourcePath}docs\USER_GUIDE.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "{#SourcePath}docs\TEST_REPORT.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "{#SourcePath}installer\RELEASE_NOTES.ar.txt"; DestDir: "{app}\docs"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppName}.exe"; WorkingDir: "{app}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppName}.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppName}.exe"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

; Deliberately no [UninstallDelete] entries for LOCALAPPDATA, databases, or backups.
; Inno Setup removes only files it installed in {app} and its own uninstaller.
