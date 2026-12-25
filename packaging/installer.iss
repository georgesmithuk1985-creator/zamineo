; Setup for one Windows user, no administrator rights needed. Called by build.ps1 with /DAppVersion and /DSource.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
; A test Setup has its own number and name, so it never touches the real installation: /DAppNumber=... /DAppTitle=...
#ifndef AppNumber
  #define AppNumber "{{A3F1C7D2-5B84-4E0A-9C36-2D7E81B4F05A}"
#endif
#ifndef AppTitle
  #define AppTitle "Zamineo"
#endif
; The program was called "Printivo AI Studio" up to version 1.1. Setup takes that one away when the new one is in place.
#ifndef OldNumber
  #if AppTitle == "Zamineo"
    #define OldNumber "{6E4E2F0C-3C1B-4D3E-9A5F-7B1C5B0E31A7}"
  #else
    #define OldNumber ""
  #endif
#endif
#ifndef Pack
  #define Pack "lzma2/normal"
#endif
[Setup]
AppId={#AppNumber}
AppName={#AppTitle}
AppVersion={#AppVersion}
AppVerName={#AppTitle} {#AppVersion}
AppPublisher=George Smith
VersionInfoVersion={#AppVersion}
VersionInfoDescription=Zamineo Setup
DefaultDirName={autopf}\{#AppTitle}
DefaultGroupName={#AppTitle}
DisableProgramGroupPage=yes
; for the person who installs it; no question about "all users" (that way was never tested)
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern dark
SetupIconFile={#Root}\assets\brand\app.ico
WizardSmallImageFile={#Root}\assets\brand\setup_55.png,{#Root}\assets\brand\setup_83.png,{#Root}\assets\brand\setup_110.png,{#Root}\assets\brand\setup_138.png
UninstallDisplayIcon={app}\Zamineo.exe
LicenseFile={#Source}\licenses\GPL-3.0.txt
Compression={#Pack}
SolidCompression=no
LZMANumBlockThreads=4
OutputDir={#Out}
OutputBaseFilename=Zamineo_Setup_{#AppVersion}
; close_program.iss closes our own programs before; force: anything else that holds one of our files
CloseApplications=force
RestartApplications=no
SetupMutex={#AppTitle} Setup
SetupLogging=yes
ShowLanguageDialog=no
LanguageDetectionMethod=none
UsePreviousLanguage=no

[Languages]
; English for everybody; Persian is chosen inside the program (/LANG=fa shows Setup in Persian)
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fa"; MessagesFile: "Farsi.isl"

#include "close_program.iss"
#include "setup_pages.iss"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; replaced by model_518x294_fp16.onnx in 1.0.2
Type: files; Name: "{app}\models\depth_anything_v2_small\model_fp16.onnx"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppTitle}"; Filename: "{app}\Zamineo.exe"
Name: "{autodesktop}\{#AppTitle}"; Filename: "{app}\Zamineo.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Zamineo.exe"; Description: "{cm:LaunchProgram,Zamineo}"; Flags: nowait postinstall skipifsilent
; Projects, videos, exports and settings are never touched by the uninstaller.

[CustomMessages]
fa.OldProgram=نسخهٔ قدیمی با نام Printivo AI Studio برداشته می‌شود. پروژه‌ها، تنظیمات و کلیدهای شما می‌مانند.
en.OldProgram=The old version named Printivo AI Studio is removed. Your projects, settings and keys stay.

[Code]
function OldValue(Name: String): String;
begin
  Result := '';
  if '{#OldNumber}' <> '' then
    RegQueryStringValue(HKA, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#OldNumber}_is1', Name, Result);
  Result := RemoveQuotes(Result);
end;

{ The folder of the old program, empty when there is none or when the new one goes into the same folder. }
function OldFolder: String;
begin
  Result := RemoveBackslashUnlessRoot(OldValue('InstallLocation'));
  if (Result <> '') and (not DirExists(Result) or not FileExists(OldValue('UninstallString')) or (CompareText(Result, RemoveBackslashUnlessRoot(ExpandConstant('{app}'))) = 0)) then
    Result := '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := (CurPageID <> wpReady) or (AskToClose(ExpandConstant('{app}')) and ((OldFolder = '') or AskToClose(OldFolder)));
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfo, MemoDir, MemoType, MemoComponents, MemoGroup, MemoTasks: String): String;
begin
  Result := MemoDir;
  if MemoTasks <> '' then
    Result := Result + NewLine + NewLine + MemoTasks;
  if OldFolder <> '' then
    Result := Result + NewLine + NewLine + CustomMessage('OldProgram');
end;

{ After the new files are in place. The old uninstaller closes the old program itself and never touches projects or settings. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Folder, Remover: String;
  Code, Wait: Integer;
begin
  if CurStep <> ssPostInstall then
    Exit;
  Folder := OldFolder;
  if Folder = '' then
    Exit;
  Remover := OldValue('UninstallString');
  if FreeFolder(Folder, True) and Exec(Remover, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    for Wait := 1 to 240 do begin                                                { it works on in a copy of itself and deletes itself last }
      if not FileExists(Remover) then
        Break;
      Sleep(250);
    end;
  if not FileExists(Remover) then
    Log('Old program removed from ' + Folder)
  else
    Log('The old program stays in ' + Folder);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  OnlyClosePrograms(CurPageID);
end;

#if AppTitle == "Zamineo"
{ The virtual camera was set up with administrator rights, so taking it away needs them too. A silent uninstall must not ask: it leaves the camera. }
procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
begin
  if (Step <> usUninstall) or not RegKeyExists(HKLM64, 'Software\Classes\CLSID\{D6BCD9B2-8F3C-47D0-B25B-FF4BAE5C606B}') then
    Exit;
  if UninstallSilent then
    Log('The virtual camera stays: a silent uninstall does not ask for the administrator')
  else if not ShellExec('runas', ExpandConstant('{app}\camera\ZamineoCamera.exe'), 'uninstall', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Log('The virtual camera stays: ' + SysErrorMessage(Code))
  else
    Log('Virtual camera removed, code ' + IntToStr(Code));
end;
#endif

function InitializeUninstall: Boolean;
begin
  Result := UninstallSilent or not IsOpen(ExpandConstant('{app}')) or (SuppressibleMsgBox(CustomMessage('StillOpen'), mbInformation, MB_OKCANCEL, IDOK) = IDOK);
  if Result then
    Result := FreeFolder(ExpandConstant('{app}'), UninstallSilent);
end;
