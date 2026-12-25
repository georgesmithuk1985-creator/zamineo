; One portable file. The first start unpacks the program beside it, every later start opens it at once. Nothing is registered in Windows.
#ifndef Pack
  #define Pack "lzma2/normal"
#endif
#define Folder "Zamineo Portable"
[Setup]
AppId=ZamineoPortable
AppName=Zamineo Portable
AppVersion={#AppVersion}
AppVerName=Zamineo Portable {#AppVersion}
AppPublisher=George Smith
VersionInfoVersion={#AppVersion}
VersionInfoDescription=Zamineo Portable
DefaultDirName={src}\{#Folder}
AppendDefaultDirName=no
DirExistsWarning=no
UsePreviousAppDir=no
UsePreviousLanguage=no
Uninstallable=no
DisableWelcomePage=yes
DisableDirPage=no
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern dark
SetupIconFile={#Root}\assets\brand\app.ico
WizardSmallImageFile={#Root}\assets\brand\setup_55.png,{#Root}\assets\brand\setup_83.png,{#Root}\assets\brand\setup_110.png,{#Root}\assets\brand\setup_138.png
Compression={#Pack}
SolidCompression=no
LZMANumBlockThreads=4
OutputDir={#Out}
OutputBaseFilename=Zamineo_Portable_{#AppVersion}
CloseApplications=force
RestartApplications=no
SetupMutex=ZamineoPortable
SetupLogging=yes
ShowLanguageDialog=no
LanguageDetectionMethod=none

[Languages]
; English for everybody; Persian is chosen inside the program (/LANG=fa shows Setup in Persian)
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fa"; MessagesFile: "Farsi.isl"

[CustomMessages]
fa.Start=شروع
en.Start=Start

[Messages]
SetupWindowTitle=%1
fa.WizardSelectDir=پوشهٔ برنامهٔ پورتابل
fa.SelectDirDesc=برنامه کجا باز شود؟
fa.SelectDirLabel3=برنامه در این پوشه باز می‌شود. در ویندوز چیزی نصب نمی‌شود.
fa.SelectDirBrowseLabel=«شروع» را بزنید. حدود یک دقیقه بعد برنامه خودش باز می‌شود. دفعه‌های بعد همین فایل فوری برنامه را باز می‌کند.
en.WizardSelectDir=Folder of the portable program
en.SelectDirDesc=Where should the program be unpacked?
en.SelectDirLabel3=The program is unpacked into this folder. Nothing is installed in Windows.
en.SelectDirBrowseLabel=Press Start. The program opens by itself after about a minute. Next time this file opens it at once.

#include "close_program.iss"
#include "setup_pages.iss"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "portable.txt"; DestDir: "{app}"; Flags: ignoreversion

[Run]
Filename: "{app}\Zamineo.exe"; Flags: nowait skipifsilent

[Code]
function InitializeSetup: Boolean;
var
  Exe, Version: String;
  Code: Integer;
begin
  Result := True;
  Exe := ExpandConstant('{src}\{#Folder}\Zamineo.exe');
  if not WizardSilent and FileExists(ExtractFilePath(Exe) + 'portable.txt') and GetVersionNumbersString(Exe, Version) and (Version = '{#AppVersion}.0') then
    Result := not Exec(Exe, '', ExtractFilePath(Exe), SW_SHOWNORMAL, ewNoWait, Code);          { already unpacked: open it }
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectDir then
    WizardForm.NextButton.Caption := CustomMessage('Start');
  OnlyClosePrograms(CurPageID);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := (CurPageID <> wpSelectDir) or AskToClose(WizardDirValue);
end;
