; DDShift Windows x64 Installer (Inno Setup 6)
; Produces: DDShift-<Version>-Setup-x64.exe (per-user install, zero UAC prompt required)
;
; Build via release\windows\build_release.ps1 or directly:
;   ISCC.exe /DAppVersion=158.0.8127.88 /DBundleDir=dist\DDShift-158.0.8127.88-Windows-x64 release\windows\DDShiftSetup.iss

#ifndef AppVersion
  #define AppVersion "158.0.8127.88"
#endif
#ifndef BundleDir
  #define BundleDir "..\..\dist\DDShift-" + AppVersion + "-Windows-x64"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif
#ifndef SetupCompression
  #define SetupCompression "lzma2/ultra64"
#endif

[Setup]
AppId={{6617DC40-FA5F-40BC-A900-174D638AA176}
AppName=DD Shift
AppVersion={#AppVersion}
AppVerName=DD Shift {#AppVersion}
AppPublisher=DD Shift
AppPublisherURL=https://github.com/MSDFC88/DDShift-Browser
AppSupportURL=https://github.com/MSDFC88/DDShift-Browser/issues
DefaultDirName={localappdata}\DD Shift
DefaultGroupName=DD Shift
DisableDirPage=no
DisableWelcomePage=no
AllowNoIcons=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline dialog
SetupIconFile=ddshift.ico
UninstallDisplayIcon={app}\DD Shift.exe
Compression={#SetupCompression}
SolidCompression=yes
WizardStyle=modern
OutputDir={#OutputDir}
OutputBaseFilename=DD Shift-{#AppVersion}-Setup-x64
ChangesEnvironment=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\DD Shift"; Filename: "{app}\DD Shift.exe"; IconFilename: "{app}\ddshift.ico"
Name: "{group}\卸载 DD Shift"; Filename: "{uninstallexe}"
Name: "{autodesktop}\DD Shift"; Filename: "{app}\DD Shift.exe"; IconFilename: "{app}\ddshift.ico"; Tasks: desktopicon

[Registry]
; Register ddshift:// custom URL scheme for current user (mobile pairing / deep links)
Root: HKCU; Subkey: "Software\Classes\ddshift"; ValueType: string; ValueName: ""; ValueData: "URL:DD Shift Protocol"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\ddshift"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\ddshift\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\DD Shift.exe,0"
Root: HKCU; Subkey: "Software\Classes\ddshift\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\DD Shift.exe"" ""%1"""

[Run]
Filename: "{app}\DD Shift.exe"; Description: "{cm:LaunchProgram,DD Shift}"; Flags: nowait postinstall skipifsilent

[Code]
const
  PROCESS_TERMINATE = $0001;
  PROCESS_QUERY_LIMITED_INFORMATION = $1000;
  SYNCHRONIZE = $00100000;
  PID_ARRAY_MAX = 4095;
  PID_ARRAY_BYTES = 16384;

type
  TPidArray = array[0..4095] of DWORD;

function GetCurrentProcessId(): DWORD;
  external 'GetCurrentProcessId@kernel32.dll stdcall';
function K32EnumProcesses(var lpidProcess: TPidArray; cb: DWORD; var lpcbNeeded: DWORD): Boolean;
  external 'K32EnumProcesses@kernel32.dll stdcall';
function OpenProcess(dwDesiredAccess: DWORD; bInheritHandle: Boolean; dwProcessId: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function QueryFullProcessImageNameW(hProcess: THandle; dwFlags: DWORD; lpExeName: String; var lpdwSize: DWORD): Boolean;
  external 'QueryFullProcessImageNameW@kernel32.dll stdcall';
function TerminateProcess(hProcess: THandle; uExitCode: UINT): Boolean;
  external 'TerminateProcess@kernel32.dll stdcall';
function WaitForSingleObject(hHandle: THandle; dwMilliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(hObject: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
procedure SHChangeNotify(wEventId: Integer; uFlags: Cardinal; dwItem1, dwItem2: Integer);
  external 'SHChangeNotify@shell32.dll stdcall';

function GetProcessImagePath(const Pid: DWORD): String;
var
  ProcHandle: THandle;
  Buf: String;
  BufLen: DWORD;
begin
  Result := '';
  if (Pid <= 4) or (Pid = GetCurrentProcessId()) then
    Exit;
  ProcHandle := OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, Pid);
  if ProcHandle = 0 then
    Exit;
  try
    BufLen := 2048;
    SetLength(Buf, BufLen);
    if QueryFullProcessImageNameW(ProcHandle, 0, Buf, BufLen) and (BufLen > 0) then
    begin
      SetLength(Buf, BufLen);
      Result := Buf;
    end;
  finally
    CloseHandle(ProcHandle);
  end;
end;

function IsProcessUnderRoot(const Pid: DWORD; const RootPrefixLower: String): Boolean;
var
  ImgLower: String;
begin
  ImgLower := LowerCase(GetProcessImagePath(Pid));
  Result := (ImgLower <> '') and (Copy(ImgLower, 1, Length(RootPrefixLower)) = RootPrefixLower);
end;

function CountProcessesUnderRoot(const RootPrefixLower: String): Integer;
var
  Pids: TPidArray;
  BytesNeeded: DWORD;
  Count, I: Integer;
begin
  Result := 0;
  BytesNeeded := 0;
  if not K32EnumProcesses(Pids, PID_ARRAY_BYTES, BytesNeeded) then
    Exit;
  Count := Integer(BytesNeeded div 4);
  if Count > (PID_ARRAY_MAX + 1) then
    Count := PID_ARRAY_MAX + 1;
  if Count <= 0 then
    Exit;
  for I := 0 to Count - 1 do
  begin
    if IsProcessUnderRoot(Pids[I], RootPrefixLower) then
      Result := Result + 1;
  end;
end;

function TerminateProcessesUnderRoot(const RootPrefixLower: String; var DeniedPidArgs: String): Integer;
var
  Pids: TPidArray;
  BytesNeeded, Pid: DWORD;
  Count, I: Integer;
  ProcHandle: THandle;
begin
  Result := 0;
  DeniedPidArgs := '';
  BytesNeeded := 0;
  if not K32EnumProcesses(Pids, PID_ARRAY_BYTES, BytesNeeded) then
    Exit;
  Count := Integer(BytesNeeded div 4);
  if Count > (PID_ARRAY_MAX + 1) then
    Count := PID_ARRAY_MAX + 1;
  if Count <= 0 then
    Exit;
  for I := 0 to Count - 1 do
  begin
    Pid := Pids[I];
    if IsProcessUnderRoot(Pid, RootPrefixLower) then
    begin
      Result := Result + 1;
      ProcHandle := OpenProcess(PROCESS_TERMINATE or SYNCHRONIZE or PROCESS_QUERY_LIMITED_INFORMATION, False, Pid);
      if ProcHandle = 0 then
        ProcHandle := OpenProcess(PROCESS_TERMINATE, False, Pid);
      if ProcHandle <> 0 then
      begin
        TerminateProcess(ProcHandle, 0);
        WaitForSingleObject(ProcHandle, 2000);
        CloseHandle(ProcHandle);
      end
      else
        DeniedPidArgs := DeniedPidArgs + ' /PID ' + IntToStr(Pid);
    end;
  end;
end;

const
  SHCNE_ASSOCCHANGED = $08000000;
  SHCNF_IDLIST = $0000;

procedure GrantSandboxAccessAndMark(const AppDir: String);
var
  ResultCode: Integer;
  Sentinel: String;
begin
  Sentinel := AddBackslash(AppDir) + 'Browser\.ddshift-acl-ok';
  if not DirExists(AddBackslash(AppDir) + 'Browser') then
    Exit;
  // Pre-grant Chromium AppContainer read/execute ACL so the first launch skips the slow scan.
  if Exec(ExpandConstant('{sys}\icacls.exe'), '"' + AddBackslash(AppDir) + 'Browser" /grant *S-1-15-2-1:(OI)(CI)RX /T /Q', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    if ResultCode = 0 then
      SaveStringToFile(Sentinel, 'ok' + #13#10, False);
  end;
  // Refresh desktop / start menu icons so the new "DD Shift" shortcut takes effect immediately.
  SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, 0, 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    GrantSandboxAccessAndMark(ExpandConstant('{app}'));
end;

procedure StopRunningDDShift(const AppDir: String);
var
  CleanDir, RootPrefixLower, PythonwExe, OpenPanelPy, DeniedPidArgs: String;
  InitialCount, Remaining, Attempt, ResultCode: Integer;
begin
  CleanDir := RemoveBackslashUnlessRoot(AppDir);
  if (CleanDir = '') or (not DirExists(CleanDir)) then
    Exit;

  RootPrefixLower := LowerCase(AddBackslash(CleanDir));
  InitialCount := CountProcessesUnderRoot(RootPrefixLower);
  if InitialCount <= 0 then
    Exit;

  Log('PrepareToInstall: found ' + IntToStr(InitialCount) + ' running DDShift process(es) under ' + CleanDir);

  // 1) Launch open_panel.py --quit asynchronously (bounded 6s poll) so active fingerprint windows
  //    flush Cookies/LocalStorage/SQLite WAL cleanly via WM_CLOSE before any hard termination (#384).
  PythonwExe := CleanDir + '\python\pythonw.exe';
  OpenPanelPy := CleanDir + '\chromium\open_panel.py';
  if FileExists(PythonwExe) and FileExists(OpenPanelPy) then
  begin
    if Exec(PythonwExe, '"' + OpenPanelPy + '" --quit', CleanDir, SW_HIDE, ewNoWait, ResultCode) then
    begin
      for Attempt := 1 to 40 do
      begin
        Sleep(150);
        if CountProcessesUnderRoot(RootPrefixLower) = 0 then
        begin
          Log('PrepareToInstall: all DDShift processes exited cleanly via --quit');
          Exit;
        end;
      end;
    end;
  end;

  // 2) Pure Win32 TerminateProcess sweep strictly scoped to {app}\* (zero PowerShell/WMI dependency)
  //    to terminate headless pythonw.exe --serve stragglers that Windows Restart Manager cannot close.
  DeniedPidArgs := '';
  for Attempt := 1 to 15 do
  begin
    Remaining := TerminateProcessesUnderRoot(RootPrefixLower, DeniedPidArgs);
    if Remaining = 0 then
      Break;
    Sleep(150);
    if CountProcessesUnderRoot(RootPrefixLower) = 0 then
      Break;
    if DeniedPidArgs <> '' then
      Break;
  end;

  // 3) Interactive UAC fallback only if the user previously ran DDShift "As Administrator"
  if (CountProcessesUnderRoot(RootPrefixLower) > 0) and (DeniedPidArgs <> '') and (not WizardSilent()) then
  begin
    Log('PrepareToInstall: requesting elevated taskkill for high-integrity PIDs:' + DeniedPidArgs);
    ShellExec('runas', ExpandConstant('{sys}\taskkill.exe'), '/F' + DeniedPidArgs, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    for Attempt := 1 to 10 do
    begin
      if CountProcessesUnderRoot(RootPrefixLower) = 0 then
        Break;
      Sleep(150);
    end;
  end;

  Log('PrepareToInstall: remaining DDShift processes under ' + CleanDir + ' = ' + IntToStr(CountProcessesUnderRoot(RootPrefixLower)));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningDDShift(ExpandConstant('{app}'));
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopRunningDDShift(ExpandConstant('{app}'));
  Result := True;
end;
