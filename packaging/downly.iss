; Inno Setup script for DOWNLY (free installer).
; Compile after build_windows_exe.ps1 has produced release\DOWNLY\:
;   ISCC.exe /DAppVersion=1.4.1 packaging\downly.iss
; Output: release\DOWNLY-Setup.exe

#ifndef AppVersion
  #define AppVersion "1.4.1"
#endif

#define AppName "Downly"
#define AppPublisher "Xenover !"
#define AppURL "https://github.com/xenover09/downly-"
#define AppExeName "DOWNLY.exe"

[Setup]
AppId={{8F3B2C4E-6A1D-4E7B-9C2A-000000000001}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
LicenseFile=
OutputDir=..\release
OutputBaseFilename=DOWNLY-Setup
SetupIconFile=..\vendor\downly.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; Per-user install: no administrator rights needed. Future downloads are
; saved under the user's own Downloads folder; app data stays in LocalAppData.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
CloseApplicationsFilter=DOWNLY.exe
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; The whole PyInstaller one-directory build, keeping its internal layout.
Source: "..\release\DOWNLY\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
; Register the browser extension's native messaging host for the current user.
; Runs during install (including silent upgrades) before the Finish page.
; HKCU + %LOCALAPPDATA% only: no administrator rights required.
Filename: "{app}\native\downly_native_installer.exe"; Parameters: "install --host-exe ""{app}\native\downly_native_host.exe"" --desktop-exe ""{app}\{#AppExeName}"""; StatusMsg: "Registering the DOWNLY browser extension helper..."; Flags: runhidden waituntilterminated skipifdoesntexist
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; A browser tab may still hold a native host process open; stop it so the
; executable can be removed, then delete the per-user registrations.
Filename: "taskkill.exe"; Parameters: "/IM downly_native_host.exe /F"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: "StopDownlyNativeHost"
Filename: "{app}\native\downly_native_installer.exe"; Parameters: "uninstall"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: "UnregisterDownlyNativeHost"

[InstallDelete]
; Remove the previous version's payload first so stale modules from an older
; install can never survive an upgrade and get loaded instead of new code.
Type: filesandordirs; Name: "{app}\_internal"

[Code]
// CloseApplications (Restart Manager) does not reliably stop a tray app.
// Force-close any running DOWNLY before replacing files, otherwise the old
// exe stays locked/alive and the user keeps running the old version.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec('taskkill.exe', '/IM DOWNLY.exe /F', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  // An open extension port keeps the native host alive; release the lock on
  // native\downly_native_host.exe so the upgrade can replace it.
  Exec('taskkill.exe', '/IM downly_native_host.exe /F', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(500);
  Result := '';
end;

[UninstallDelete]
; Remove runtime leftovers the app may create next to the executable.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\native"
