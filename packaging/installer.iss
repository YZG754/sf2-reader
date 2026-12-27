; Inno Setup 安装脚本：在 Windows 上先用 PyInstaller 打出 dist\SF2Reader，
; 再用 Inno Setup 6 编译本文件，得到 Output\SF2Reader-Setup.exe。
; 安装时可自选安装位置；「设为 .sf2 默认打开器」为可勾选任务（默认勾选，
; 取消则不写任何文件关联注册表）。
#define MyAppName "SF2 读取器"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "YZG754"
#define MyAppExeName "SF2Reader.exe"

[Setup]
AppId={{8F3A2C41-5D6E-4B7A-9C1F-2E4D6A8B0C12}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
; 自选安装位置：不禁用目录选择页，默认装到 Program Files
DefaultDirName={autopf}\SF2Reader
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=SF2Reader-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; 允许普通用户安装到自选目录（关联写 HKCU，不需要管理员）
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: unchecked
Name: "associate"; Description: "设为 .sf2 文件的默认打开器（双击打开）"; GroupDescription: "文件关联："

[Files]
Source: "..\dist\SF2Reader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; 以下关联仅在勾选 associate 任务时写入；卸载时自动清除
Root: HKCU; Subkey: "Software\Classes\.sf2"; ValueType: string; ValueName: ""; ValueData: "SF2Reader.File"; Flags: uninsdeletevalue; Tasks: associate
Root: HKCU; Subkey: "Software\Classes\SF2Reader.File"; ValueType: string; ValueName: ""; ValueData: "SoundFont 音色库"; Flags: uninsdeletekey; Tasks: associate
Root: HKCU; Subkey: "Software\Classes\SF2Reader.File\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExeName},0"; Tasks: associate
Root: HKCU; Subkey: "Software\Classes\SF2Reader.File\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: associate
Root: HKCU; Subkey: "Software\Classes\SF2Reader.File\shell\open"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#MyAppName}"; Tasks: associate

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent
