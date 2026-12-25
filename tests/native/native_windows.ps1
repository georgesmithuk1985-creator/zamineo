# Starts the real program with its real Windows dialogs and uses it the way a screen reader does (Windows UI Automation).
# powershell -ExecutionPolicy Bypass -File tests\native\native_windows.ps1 -Exe <program> [-Arguments "..."] -Video <file> -Out <new folder>
# The program window becomes visible for about a minute. It uses its own empty library in <Out>\home.
# -OwnData <folder>: portable program, which keeps its library in this folder by itself.
param([Parameter(Mandatory)][string]$Exe, [string]$Arguments = "", [Parameter(Mandatory)][string]$Video, [Parameter(Mandatory)][string]$Out, [switch]$Dump, [string]$OwnData)
$ErrorActionPreference = "Stop"
Add-Type -Namespace Native -Name Win -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string cls, string title);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, uint msg, IntPtr w, string text);
[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
[DllImport("user32.dll")] public static extern bool IsWindow(IntPtr h);
'@
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
$A = [System.Windows.Automation.AutomationElement]; $T = [System.Windows.Automation.TreeScope]; $C = [System.Windows.Automation.ControlType]
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$rows = New-Object System.Collections.ArrayList
function Add-Row($what, $ok, $detail) { [void]$rows.Add([pscustomobject]@{ check = $what; ok = [bool]$ok; detail = "$detail" }); "{0} | {1} | {2}" -f $(if ($ok) { "PASS" } else { "FAIL" }), $what, $detail }
function Wait-For([scriptblock]$test, [int]$seconds = 20) { $end = (Get-Date).AddSeconds($seconds); while ((Get-Date) -lt $end) { try { $r = & $test; if ($r) { return $r } } catch {}; [Threading.Thread]::Sleep(200) }; return $null }
function Find-Named($root, [string[]]$names, $type) {
    foreach ($e in $root.FindAll($T::Descendants, (New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, $type)))) { foreach ($n in $names) { if ($e.Current.Name -eq $n) { return $e } } }
}
function Invoke-It($e) { $e.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke() }
$texts = @{}
foreach ($l in "fa", "en") { $texts[$l] = [IO.File]::ReadAllText("$PSScriptRoot\..\..\src\printivo_studio\ui\i18n\$l.json", [Text.Encoding]::UTF8) | ConvertFrom-Json }
function Text-Of($key) { @($texts.fa.$key, $texts.en.$key) }

New-Item -ItemType Directory -Force $Out | Out-Null
if ($OwnData) { Remove-Item env:PRINTIVO_HOME -ErrorAction SilentlyContinue; $data = $OwnData } else { $env:PRINTIVO_HOME = "$Out\home"; $data = "$Out\home\data" }
$start = Get-Date
$info = @{ FilePath = $Exe; PassThru = $true }; if ($Arguments) { $info.ArgumentList = $Arguments }
$p = Start-Process @info
try {
    $win = Wait-For {   # python.exe of a virtual environment starts a second process, so children count too
        $ids = @($p.Id) + @((Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)").ProcessId)
        $A::RootElement.FindAll($T::Children, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $ids -contains $_.Current.ProcessId -and $_.Current.Name -eq "Zamineo" } | Select-Object -First 1 } 60
    Add-Row "window opens" $win ("{0:n1} s after the start" -f ((Get-Date) - $start).TotalSeconds)
    if (-not $win) { return }
    $me = $win.Current.ProcessId
    $isButton = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, $C::Button)
    [void](Wait-For { $win.FindAll($T::Descendants, $isButton).Count -gt 1 } 20)
    $kinds = $C::Button, $C::RadioButton, $C::TabItem, $C::Edit, $C::CheckBox, $C::Slider
    $buttons = @($win.FindAll($T::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $kinds -contains $_.Current.ControlType })
    if ($Dump) { $win.FindAll($T::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | ForEach-Object { "  $($_.Current.ControlType.ProgrammaticName) | $($_.Current.Name) | $($_.Current.IsOffscreen)" } }
    $noname = @($buttons | Where-Object { -not $_.Current.Name -and -not $_.Current.IsOffscreen })
    Add-Row "every control has a name for a screen reader" ($buttons.Count -gt 10 -and $noname.Count -eq 0) "$($buttons.Count) controls, $($noname.Count) without a name"
    $pick = Wait-For { Find-Named $win (Text-Of "pick_video") $C::Button } 10
    Add-Row "import button is found" $pick $pick.Current.Name
    Invoke-It $pick
    $dialogCondition = New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty, "#32770")
    $dialog = Wait-For { $A::RootElement.FindAll($T::Descendants, (New-Object System.Windows.Automation.AndCondition($dialogCondition, (New-Object System.Windows.Automation.PropertyCondition($A::ProcessIdProperty, $me))))) | Select-Object -First 1 } 15
    Add-Row "Windows file dialog opens" $dialog $dialog.Current.Name
    if ($dialog) {
        $h = [IntPtr]$dialog.Current.NativeWindowHandle                         # the file name field of the standard dialog
        $edit = Wait-For { $c = [Native.Win]::FindWindowEx($h, 0, "ComboBoxEx32", $null); $c = [Native.Win]::FindWindowEx($c, 0, "ComboBox", $null); $e = [Native.Win]::FindWindowEx($c, 0, "Edit", $null); if ($e -ne 0) { $e } } 10
        [Threading.Thread]::Sleep(600)
        if ($Dump) { "  dialog $h field $edit" }
        [void][Native.Win]::SendMessage($edit, 0x000C, 0, $Video)               # WM_SETTEXT
        [void][Native.Win]::PostMessage($h, 0x0111, 1, 0)                       # the Open button
        if ($Dump) { [Threading.Thread]::Sleep(3000); "  dialog still open: $([Native.Win]::IsWindow($h))"; Get-ChildItem "$Out\home" -Recurse -File | ForEach-Object { "  " + $_.FullName.Substring($Out.Length) } }
        $ok = Wait-For { Get-ChildItem "$data\projects" -Recurse -Filter "thumb.jpg" -ErrorAction SilentlyContinue | Select-Object -First 1 } 60
        Add-Row "video chosen in the Windows dialog is imported" $ok "project $($ok.Directory.Name)"
    }
    [Threading.Thread]::Sleep(1200)
    $r = $win.Current.BoundingRectangle
    $bmp = New-Object Drawing.Bitmap ([int]$r.Width), ([int]$r.Height)
    $g = [Drawing.Graphics]::FromImage($bmp); $dc = $g.GetHdc(); [void][Native.Win]::PrintWindow([IntPtr]$win.Current.NativeWindowHandle, $dc, 2); $g.ReleaseHdc($dc); $bmp.Save("$Out\native_window.png"); $g.Dispose(); $bmp.Dispose()
    $win.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
    $gone = Wait-For { -not (Get-Process -Id $me -ErrorAction SilentlyContinue) } 20
    Add-Row "the window closes and the program ends" $gone ""
}
finally {
    [IO.File]::WriteAllText("$Out\native.json", ($rows | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
    if (-not $p.HasExited) { Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -Confirm:$false -ErrorAction SilentlyContinue }; Stop-Process -Id $p.Id -Force -Confirm:$false -ErrorAction SilentlyContinue }
}
