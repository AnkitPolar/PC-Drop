#define MyAppName "PC Drop"
#define MyAppVersion "1.2.0"
#define MyAppPublisher "PC Drop"
#define MyAppExeName "PC Drop.exe"

[Setup]
AppId={{9F4C2A1E-7B34-4D89-B2E1-5C8F90A14E22}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=Output
OutputBaseFilename=PC_Drop_Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupIconFile=icon.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "firewall"; Description: "Allow PC Drop through Windows Firewall (for Wi-Fi & Hotspot sharing)"; GroupDescription: "Network:"

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autoprograms}\{#MyAppName}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""PC Drop HTTP"" dir=in action=allow protocol=TCP localport=8000-8019"; Flags: runhidden; Tasks: firewall
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""PC Drop Discovery"" dir=in action=allow protocol=UDP localport=53318"; Flags: runhidden; Tasks: firewall
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""PC Drop HTTP"""; Flags: runhidden; RunOnceId: "RemoveFirewallHTTP"
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""PC Drop Discovery"""; Flags: runhidden; RunOnceId: "RemoveFirewallUDP"