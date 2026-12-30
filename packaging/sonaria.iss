; Inno Setup 설정. 관리자 권한 없이 사용자별로 설치한다. 제거해도 사용자 데이터(%APPDATA%\SONARIA)와 프로젝트는 남긴다.
; ISCC /DAppVersion=0.1.0 packaging\sonaria.iss
#ifndef AppVersion
  #error AppVersion이 필요합니다
#endif

[Setup]
AppId={{6E0B7C0D-6C0B-4B7E-9B7F-5B0B5E0C9A31}
AppName=SONARIA
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\SONARIA
DefaultGroupName=SONARIA
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
MinVersion=10.0.15063
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build\package
OutputBaseFilename=SONARIA-{#AppVersion}-windows-x64-setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
UninstallDisplayName=SONARIA

#if FileExists(CompilerPath + "\Languages\Korean.isl")
[Languages]
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"
#endif

[Files]
Source: "..\build\package\SONARIA\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\SONARIA"; Filename: "{app}\sonaria.exe"
Name: "{autodesktop}\SONARIA"; Filename: "{app}\sonaria.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
