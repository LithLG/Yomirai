#ifndef MyAppVersion
  #define MyAppVersion "0.2.2"
#endif

#define MyAppName "Yomirai"
#define MyAppPublisher "LithLG"
#define MyAppURL "https://github.com/LithLG/Yomirai"
#define MyAppExeName "Yomirai.exe"
#define BundleDir AddBackslash(SourcePath) + "dist\Yomirai"
#define SetupIcon AddBackslash(SourcePath) + "Yomirai_Identity\Yomirai.ico"
#define InstallerOutputDir AddBackslash(SourcePath) + "dist"

[Setup]
AppId={{8D36A480-7D6A-4A3C-A7E2-CAADBAA8E8A6}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\Yomirai
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
MinVersion=10.0
LicenseFile={#BundleDir}\LICENSE
SetupIconFile={#SetupIcon}
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir={#InstallerOutputDir}
OutputBaseFilename=Yomirai-Setup-windows-x64
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter=Yomirai.exe
RestartApplications=no
SetupMutex=YomiraiSetupMutex

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos adicionais:"; Flags: unchecked

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Iniciar Yomirai"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent
