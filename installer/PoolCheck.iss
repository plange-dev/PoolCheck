; Inno-Setup-Skript für PoolCheck
; Wird von build.bat aufgerufen:  ISCC.exe /DMyAppVersion=1.0.0 installer\PoolCheck.iss
; Erwartet das Nuitka-Ergebnis in build\PoolCheck.dist

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#define MyAppName "PoolCheck"
#define MyAppExe "PoolCheck.exe"
#define MyAppPublisher "plange-dev"
; Muss zu GITHUB_REPO in poolcheck/__init__.py passen
#define MyAppURL "https://github.com/plange-dev/PoolCheck"

[Setup]
; Die AppId nie ändern: daran erkennt Windows Updates derselben Anwendung.
AppId={{A58541C0-5B37-4594-BD19-6E1B1B0D08BE}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Ohne Administratorrechte installierbar (nach %LOCALAPPDATA%\Programs).
; Im Dialog kann man trotzdem "für alle Benutzer" wählen.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousPrivileges=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=PoolCheck_Setup_{#MyAppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Ein laufendes Programm wird beim Update geschlossen.
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\build\PoolCheck.dist\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
; Ohne "skipifsilent": Nach einem Update (stille Installation) startet das Programm automatisch neu.
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall
