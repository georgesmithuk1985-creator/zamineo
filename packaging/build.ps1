# Builds the program folder, Setup and the portable file.  powershell -ExecutionPolicy Bypass -File packaging\build.ps1 [-Step app|payload|setup|all]
param([string]$Step = "all", [string]$Work = "C:\Users\$env:USERNAME\PrintivoAIStudio_env\build",
      [string]$Python = "C:\Users\$env:USERNAME\PrintivoAIStudio_env\venv\Scripts\python.exe")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$app = "$Work\dist\Zamineo"
$version = [regex]::Match((Get-Content "$root\src\printivo_studio\__init__.py" -Raw), '__version__\s*=\s*"([\d.]+)"').Groups[1].Value
New-Item -ItemType Directory -Force $Work | Out-Null

if ($Step -in "app", "all") {
    & $Python -m PyInstaller "$PSScriptRoot\Zamineo.spec" --noconfirm --log-level WARN --distpath "$Work\dist" --workpath "$Work\work"
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
}
if ($Step -in "payload", "all") {
    $bin = Split-Path (Get-Command ffmpeg).Source
    New-Item -ItemType Directory -Force "$app\ffmpeg", "$app\licenses", "$app\source", "$app\docs" | Out-Null
    Copy-Item "$bin\ffmpeg.exe", "$bin\ffprobe.exe" "$app\ffmpeg" -Force
    & $Python "$PSScriptRoot\payload.py" $app            # models of the production engines, licences, manuals, source code
    if ($LASTEXITCODE) { throw "payload failed" }
}
if ($Step -in "setup", "all") {
    $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    New-Item -ItemType Directory -Force "$root\release" | Out-Null
    $jobs = foreach ($name in "installer", "portable") {                           # both at the same time
        Start-Process $iscc -ArgumentList "/Q", "/DAppVersion=$version", "`"/DSource=$app`"", "`"/DRoot=$root`"", "`"/DOut=$root\release`"", "`"$PSScriptRoot\$name.iss`"" -PassThru -NoNewWindow
    }
    $jobs | ForEach-Object { $null = $_.Handle; $_.WaitForExit(); if ($_.ExitCode) { throw "Inno Setup failed" } }
    Get-ChildItem "$root\release" -Filter "*_$version.exe" | ForEach-Object { "$((Get-FileHash $_.FullName).Hash.ToLower()) *$($_.Name)" } | Out-File "$root\release\SHA256.txt" -Encoding ascii
    Get-ChildItem "$root\release"
}
