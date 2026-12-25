[Code]
{ Setup and the portable file use the closing code in the same way. }
function AskToClose(Folder: String): Boolean;
begin
  Result := WizardSilent or not IsOpen(Folder) or (SuppressibleMsgBox(CustomMessage('StillOpen'), mbInformation, MB_OKCANCEL, IDOK) = IDOK);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not FreeFolder(ExpandConstant('{app}'), WizardSilent) then
    Result := CustomMessage('NothingChanged');
end;

procedure OnlyClosePrograms(CurPageID: Integer);
begin
  if CurPageID = wpPreparing then begin                                          { "do not close the programs" can only end in an error }
    WizardForm.PreparingYesRadio.Checked := True;
    WizardForm.PreparingNoRadio.Visible := False;
  end;
end;
