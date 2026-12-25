# The page Live in the finished program, used through Windows UI Automation. A clip plays the part of the camera; no camera is opened.
# powershell -ExecutionPolicy Bypass -File tests\native\native_live.ps1 -Exe <program> -Clip <video> -Out <new folder>
param([Parameter(Mandatory)][string]$Exe, [Parameter(Mandatory)][string]$Clip, [Parameter(Mandatory)][string]$Out)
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

function Press($keys, $seconds = 15) {
    $e = Wait-For { foreach ($k in $C::Button, $C::TabItem) { $x = Find-Named $win (Text-Of $keys) $k; if ($x -and $x.Current.IsEnabled) { return $x } } } $seconds
    if (-not $e) { return $false }
    $p = $null
    if ($e.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$p)) { $p.Invoke() } elseif ($e.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $p.Select() } else { return $false }
    return $true
}
function Helper { @(Get-CimInstance Win32_Process -Filter "Name='ZamineoWorker.exe'" | Where-Object { $_.CommandLine -match '--live' -and $_.ExecutablePath -eq "$(Split-Path $Exe)\ZamineoWorker.exe" }) }
function Shot($name) {
    $r = $win.Current.BoundingRectangle; $bmp = New-Object Drawing.Bitmap ([int]$r.Width), ([int]$r.Height)
    $g = [Drawing.Graphics]::FromImage($bmp); $dc = $g.GetHdc(); [void][Native.Win]::PrintWindow([IntPtr]$win.Current.NativeWindowHandle, $dc, 2); $g.ReleaseHdc($dc); $bmp.Save("$Out\$name.png"); $g.Dispose(); $bmp.Dispose()
}
New-Item -ItemType Directory -Force $Out | Out-Null
$env:PRINTIVO_HOME = "$Out\home"; $env:PRINTIVO_LIVE_CLIP = "file:$Clip"             # own empty library; a clip plays the part of the camera
$p = Start-Process $Exe -PassThru
try {
    $win = Wait-For { $A::RootElement.FindAll($T::Children, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ProcessId -eq $p.Id -and $_.Current.Name -eq "Zamineo" } | Select-Object -First 1 } 60
    Add-Row "window opens" $win ""
    if (-not $win) { return }
    Add-Row "Live in the menu" (Press "nav_live") ""
    Add-Row "camera is switched on" (Press "live_on") ""
    Add-Row "the finished helper program works" (Wait-For { @(Helper).Count -eq 1 } 15) ""
    $going = Wait-For { [void](Press "live_record" 5); [Threading.Thread]::Sleep(1200); Find-Named $win (Text-Of "live_record_stop") $C::Button } 45
    Add-Row "recording starts as soon as the picture is there" $going ""
    [Threading.Thread]::Sleep(8000); Shot "live"
    Add-Row "stop recording" (Press "live_record_stop") ""
    $file = Wait-For { Get-ChildItem "$Out\home" -Recurse -Filter "Live_*.mp4" | Where-Object { try { $s = $_.Open("Open", "Read", "None"); $s.Close(); $_.Length -gt 100kb } catch { $false } } | Select-Object -First 1 } 20
    Add-Row "the file is finished" $file "$($file.FullName) $($file.Length)"
    Add-Row "camera off" (Press "live_off") ""
    [Threading.Thread]::Sleep(1500)
    $win.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
    Add-Row "window and helper end" (Wait-For { -not (Get-Process -Id $p.Id -ErrorAction SilentlyContinue) -and @(Helper).Count -eq 0 } 20) ""
    $errors = Get-ChildItem "$Out\home" -Recurse -Filter "*.log" | Select-String -Pattern 'ERROR|Traceback' | Select-Object -First 5
    Add-Row "no error in the logs" (-not $errors) "$errors"
}
finally { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -Confirm:$false }; Helper | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -Confirm:$false } }
