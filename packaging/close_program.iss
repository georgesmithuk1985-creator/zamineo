; Shared by installer.iss and portable.iss: a program that is still open is closed, and no file is replaced before all of them are free.
; The names with "printivo" are the same programs up to version 1.1.
; Without this, Windows refuses to replace the running programs (DeleteFile, code 5, access denied).
[CustomMessages]
fa.StillOpen=برنامهٔ Zamineo هنوز باز است یا در پس‌زمینه کار می‌کند.%n%nبرای ادامه، نصب‌کننده آن را می‌بندد. اگر فیلمی در حال پردازش باشد، دفعهٔ بعد از همان‌جا ادامه پیدا می‌کند.
en.StillOpen=Zamineo is still open or working in the background.%n%nSetup closes it now. A video that is being processed continues from the same place next time.
fa.StillInUse=هنوز یک برنامهٔ دیگر از این فایل استفاده می‌کند:%n%1%n%nآن را ببندید و «تلاش مجدد» را بزنید. اگر نشد، کامپیوتر را یک بار خاموش و روشن کنید و دوباره نصب کنید.
en.StillInUse=Another program is still using this file:%n%1%n%nClose it and press Retry. If that does not help, restart the computer and run Setup again.
fa.NothingChanged=نصب متوقف شد. هیچ فایلی تغییر نکرد.
en.NothingChanged=Setup was stopped. No file was changed.

[Code]
function OurProgram(Name: String): Boolean;
begin
  Name := Lowercase(Name);
  Result := (Name = 'zamineo.exe') or (Name = 'zamineoworker.exe') or (Name = 'zamineocamera.exe') or
    (Name = 'printivoaistudio.exe') or (Name = 'printivoworker.exe') or (Name = 'printivocamera.exe') or (Name = 'ffmpeg.exe') or (Name = 'ffprobe.exe');
end;

{ Process numbers of our programs that run from this folder. Programs with the same name in other folders are never touched. }
function RunningFrom(Folder: String; OnlyWindow: Boolean): TArrayOfString;
var
  Locator, Service, List, P: Variant;
  I, N: Integer;
  Path: String;
begin
  SetArrayLength(Result, 0);
  Folder := Lowercase(AddBackslash(Folder));
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    List := Service.ExecQuery('SELECT ProcessId, Name, ExecutablePath FROM Win32_Process WHERE Name = "Zamineo.exe" OR Name = "ZamineoWorker.exe" OR Name = "ZamineoCamera.exe" OR Name = "PrintivoAIStudio.exe" OR Name = "PrintivoWorker.exe" OR Name = "PrintivoCamera.exe" OR Name = "ffmpeg.exe" OR Name = "ffprobe.exe"');
    for I := 0 to List.Count - 1 do begin
      P := List.ItemIndex(I);
      if VarIsNull(P.ExecutablePath) then
        Continue;
      Path := P.ExecutablePath;
      if (Pos(Folder, Lowercase(Path)) = 1) and OurProgram(ExtractFileName(Path)) and (not OnlyWindow or (CompareText(ExtractFileName(Path), 'Zamineo.exe') = 0) or (CompareText(ExtractFileName(Path), 'PrintivoAIStudio.exe') = 0)) then begin
        N := GetArrayLength(Result);
        SetArrayLength(Result, N + 1);
        Result[N] := IntToStr(P.ProcessId);
        Log('Still running: ' + Path + ' (' + Result[N] + ')');
      end;
    end;
  except
    Log('The list of programs could not be read: ' + GetExceptionMessage);
  end;
end;

function InUse(FileName: String): Boolean;
var
  S: TFileStream;
begin
  Result := False;
  if not FileExists(FileName) then
    Exit;
  try
    S := TFileStream.Create(FileName, fmOpenReadWrite or fmShareDenyNone);      { a running program cannot be opened for writing }
    S.Free;
  except
    Result := True;
  end;
end;

function FirstInUse(Folder: String): String;
var
  Names: TArrayOfString;
  I: Integer;
begin
  Result := '';
  SetArrayLength(Names, 10);
  Names[0] := 'Zamineo.exe'; Names[1] := 'ZamineoWorker.exe'; Names[2] := 'ffmpeg\ffmpeg.exe'; Names[3] := 'ffmpeg\ffprobe.exe';
  Names[4] := 'camera\ZamineoCamera.exe'; Names[5] := 'camera\ZamineoVCam.dll';
  Names[6] := 'PrintivoAIStudio.exe'; Names[7] := 'PrintivoWorker.exe'; Names[8] := 'camera\PrintivoCamera.exe'; Names[9] := 'camera\PrintivoVCam.dll';
  for I := 0 to 9 do
    if InUse(AddBackslash(Folder) + Names[I]) then begin
      Result := AddBackslash(Folder) + Names[I];
      Exit;
    end;
end;

procedure EndProcess(Id, Force: String);
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), Force + '/PID ' + Id, '', SW_HIDE, ewWaitUntilTerminated, Code);
  Log('taskkill ' + Force + '/PID ' + Id + ' -> ' + IntToStr(Code));
end;

{ First the window is asked to close (it saves and stops its work itself), after a few seconds the rest is ended. }
procedure CloseProgram(Folder: String);
var
  Ids: TArrayOfString;
  I, Wait: Integer;
begin
  Ids := RunningFrom(Folder, True);
  for I := 0 to GetArrayLength(Ids) - 1 do
    EndProcess(Ids[I], '');
  if GetArrayLength(Ids) > 0 then
    for Wait := 1 to 20 do begin
      Sleep(500);
      if GetArrayLength(RunningFrom(Folder, False)) = 0 then
        Break;
    end;
  Ids := RunningFrom(Folder, False);
  for I := 0 to GetArrayLength(Ids) - 1 do
    EndProcess(Ids[I], '/F ');
  for Wait := 1 to 20 do begin                                                   { Windows frees the files a moment after the end }
    if FirstInUse(Folder) = '' then
      Break;
    Sleep(250);
  end;
end;

{ True when every file is free. Nothing was changed yet when this returns False. }
function FreeFolder(Folder: String; Quiet: Boolean): Boolean;
var
  Name: String;
begin
  Result := True;
  if not DirExists(Folder) then
    Exit;
  CloseProgram(Folder);
  Name := FirstInUse(Folder);
  while Name <> '' do begin
    Log('In use: ' + Name);
    if Quiet or (SuppressibleMsgBox(FmtMessage(CustomMessage('StillInUse'), [Name]), mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY) then begin
      Result := False;
      Exit;
    end;
    CloseProgram(Folder);
    Name := FirstInUse(Folder);
  end;
end;

function IsOpen(Folder: String): Boolean;
begin
  Result := DirExists(Folder) and ((GetArrayLength(RunningFrom(Folder, False)) > 0) or (FirstInUse(Folder) <> ''));
end;
