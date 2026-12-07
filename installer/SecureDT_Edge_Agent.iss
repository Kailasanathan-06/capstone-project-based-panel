; SecureDT Edge Agent installer (Inno Setup 6). Per-user install: no admin
; elevation required for the agent itself, no Defender exclusions, no changes
; to Windows security settings. Config/logs live under
; %LOCALAPPDATA%\SecureDT\EdgeAgent (written by the agent on first run).
#define MyAppName "SecureDT Edge Agent"
#define MyAppVersion "1.1.0"
#define MyAppExeName "SecureDT_Edge_Agent.exe"
#define MyAppPublisher "SecureDT Project"

[Setup]
AppId={{8A3D5B6C-9E2F-4A1B-8C7D-5E6F7A8B9C0D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\SecureDT Edge Agent
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SecureDT_Edge_Agent_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
; Version must match mec_agent/version.py VERSION and installer/file_version_info.txt.
; To sign the built installer, uncomment after setting SECUREDT_SIGNTOOL_CMD
; (see scripts/sign_edge_agent.ps1). Never sign with a self-signed cert for
; public distribution - Smart App Control requires a trusted-CA publisher.
; SignTool=signtool

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
