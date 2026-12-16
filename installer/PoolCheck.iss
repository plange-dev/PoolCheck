; Inno-Setup-Skript für PoolCheck
; Wird von build.bat aufgerufen:  ISCC.exe /DMyAppVersion=1.0.0 /DKanal=stable installer\PoolCheck.iss
; Erwartet das Nuitka-Ergebnis in build\PoolCheck.dist
;
; Kanal "nightly" ergibt eine eigene Anwendung "PoolCheck Nightly" mit eigener AppId,
; eigenem Ordner und eigenen Verknüpfungen. Sie lässt sich neben PoolCheck installieren.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#ifndef Kanal
  #define Kanal "stable"
#endif

#if Kanal == "nightly"
  #define MyAppName "PoolCheck Nightly"
  #define MyAppId "{{D924B235-8102-452B-9753-983638D124CB}"
  #define MySetupName "PoolCheck-Nightly_Setup_" + MyAppVersion
  #define MyIcon "icon-nightly.ico"
#else
  #define MyAppName "PoolCheck"
  #define MyAppId "{{A58541C0-5B37-4594-BD19-6E1B1B0D08BE}"
  #define MySetupName "PoolCheck_Setup_" + MyAppVersion
  #define MyIcon "icon.ico"
#endif
#define MyAppExe "PoolCheck.exe"
#define MyAppPublisher "plange-dev"
; Muss zu GITHUB_REPO in poolcheck/__init__.py passen
#define MyAppURL "https://github.com/plange-dev/PoolCheck"

[Setup]
; Die AppIds nie ändern: daran erkennt Windows Updates derselben Anwendung.
AppId={#MyAppId}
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
OutputBaseFilename={#MySetupName}
SetupIconFile=..\assets\{#MyIcon}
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
