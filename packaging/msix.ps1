# Makes the package for the Microsoft Store from the program folder that build.ps1 has made. Uses only what Windows itself contains.
#   powershell -ExecutionPolicy Bypass -File packaging\msix.ps1 -Name <..> -Publisher <CN=..> -Shown <..>      the three values of Partner Center, "Product identity"
#   powershell -ExecutionPolicy Bypass -File packaging\msix.ps1 -Test                                          to try it out on this computer, beside the real program
# The Store signs the package. The virtual camera stays out: setting it up needs the administrator.
param([string]$Name, [string]$Publisher, [string]$Shown = "George Smith", [switch]$Test, [string]$Out,
      [string]$Work = "C:\Users\$env:USERNAME\PrintivoAIStudio_env\build",
      [string]$Python = "C:\Users\$env:USERNAME\PrintivoAIStudio_env\venv\Scripts\python.exe")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$Work = (Resolve-Path $Work).Path                   # names inside the package are cut from the full path
$app = "$Work\dist\Zamineo"
$version = [regex]::Match((Get-Content "$root\src\printivo_studio\__init__.py" -Raw), '__version__\s*=\s*"([\d.]+)"').Groups[1].Value
$title = "Zamineo"
if ($Test) {
    # this OID marks a package without a signature, which Windows 11 installs only for the administrator
    $Name, $Publisher, $title = "GeorgeSmith.ZamineoTest", "CN=ZamineoTest, OID.2.25.311729368913984317654407730594956997722=1", "Zamineo Test"
}
if (-not $Name -or -not $Publisher) { throw "Name and Publisher are missing (Partner Center, Product identity)" }
$built = (Get-Item "$app\Zamineo.exe").VersionInfo.ProductVersion
if ($built -ne $version) { throw "The program folder holds version $built, the source code is $version. Run build.ps1 first." }
if (-not $Out) { $Out = "$root\release" }
New-Item -ItemType Directory -Force $Out, "$Work\msix" | Out-Null

& $Python "$PSScriptRoot\msix_images.py" "$Work\msix\Assets"
if ($LASTEXITCODE) { throw "pictures failed" }
$escape = { param($t) [Security.SecurityElement]::Escape($t) }
$xml = [IO.File]::ReadAllText("$PSScriptRoot\AppxManifest.xml")
foreach ($pair in @{ NAME = $Name; PUBLISHER = $Publisher; VERSION = "$version.0"; TITLE = $title; SHOWN = $Shown }.GetEnumerator()) { $xml = $xml.Replace("@$($pair.Key)@", (& $escape $pair.Value)) }
[IO.File]::WriteAllText("$Work\msix\AppxManifest.xml", $xml)

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

public static class Msix {
    [StructLayout(LayoutKind.Sequential)] struct Settings { [MarshalAs(UnmanagedType.Bool)] public bool ForceZip32; public IntPtr HashMethod; }
    [ComImport, Guid("beb94909-e451-438b-b5a7-d79e767b75d8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFactory {
        IWriter CreatePackageWriter(IStream output, ref Settings settings);
        IReader CreatePackageReader(IStream input);
    }
    [ComImport, Guid("9099e33b-246f-41e4-881a-008eb613f858"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IWriter {
        void AddPayloadFile([MarshalAs(UnmanagedType.LPWStr)] string name, [MarshalAs(UnmanagedType.LPWStr)] string type, int compression, IStream input);
        void Close(IStream manifest);
    }
    [ComImport, Guid("b5c49650-99bc-481c-9a34-3d53a4106708"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IReader {
        IntPtr GetBlockMap();
        IntPtr GetFootprintFile(int type);
        IFile GetPayloadFile([MarshalAs(UnmanagedType.LPWStr)] string name);
        IFiles GetPayloadFiles();
        IntPtr GetManifest();
    }
    [ComImport, Guid("f007eeaf-9831-411c-9847-917cdc62d1fe"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFiles {
        IFile GetCurrent();
        [return: MarshalAs(UnmanagedType.Bool)] bool GetHasCurrent();
        [return: MarshalAs(UnmanagedType.Bool)] bool MoveNext();
    }
    [ComImport, Guid("91df827b-94fd-468f-827b-57f41b2f6f2e"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFile {
        int GetCompressionOption();
        [return: MarshalAs(UnmanagedType.LPWStr)] string GetContentType();
        [return: MarshalAs(UnmanagedType.LPWStr)] string GetName();
        ulong GetSize();
        IStream GetStream();
    }
    [DllImport("shlwapi.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHCreateStreamOnFileEx(string file, uint mode, uint attributes, bool create, IntPtr template, out IStream stream);
    [DllImport("urlmon.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void CreateUri(string uri, uint flags, IntPtr reserved, out IntPtr result);

    static IFactory Factory() { return (IFactory)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("5842a140-ff9f-4166-8f5c-62f5b7b0c781"))); }
    static IStream Open(string file, bool write) {
        IStream s;
        SHCreateStreamOnFileEx(file, write ? 0x1012u : 0x20u, 0x80, write, IntPtr.Zero, out s);      // create, read and write, nobody else | read, others may read
        return s;
    }

    // files: name inside the package, tab, file on the disk
    public static void Write(string target, string manifest, string[] files) {
        IntPtr sha;
        CreateUri("http://www.w3.org/2001/04/xmlenc#sha256", 1, IntPtr.Zero, out sha);
        var settings = new Settings { ForceZip32 = false, HashMethod = sha };
        IStream output = Open(target, true);
        IWriter writer = Factory().CreatePackageWriter(output, ref settings);
        foreach (string line in files) {
            string[] part = line.Split('\t');
            string kind = Path.GetExtension(part[0]).ToLowerInvariant();
            bool packed = kind == ".zip" || kind == ".jpg" || kind == ".png" || kind == ".mp4";
            IStream input = Open(part[1], false);
            try { writer.AddPayloadFile(part[0], "application/octet-stream", packed ? 0 : 1, input); }
            catch (Exception e) { throw new Exception(part[0] + ": " + e.Message, e); }
            finally { Marshal.ReleaseComObject(input); }
        }
        IStream text = Open(manifest, false);
        writer.Close(text);
        Marshal.ReleaseComObject(text); Marshal.ReleaseComObject(writer); Marshal.ReleaseComObject(output); Marshal.Release(sha);
    }

    // Windows checks the manifest and the list of checksums while it opens the package.
    public static string[] Read(string file) {
        var names = new List<string>();
        IStream input = Open(file, false);
        IReader reader = Factory().CreatePackageReader(input);
        Marshal.Release(reader.GetManifest());
        IFiles all = reader.GetPayloadFiles();
        for (bool more = all.GetHasCurrent(); more; more = all.MoveNext()) { IFile f = all.GetCurrent(); names.Add(f.GetName() + "\t" + f.GetSize()); }
        Marshal.ReleaseComObject(all); Marshal.ReleaseComObject(reader); Marshal.ReleaseComObject(input);
        return names.ToArray();
    }
}
'@

$files = @(Get-ChildItem $app -Recurse -File | Where-Object { -not $_.FullName.StartsWith("$app\camera\") } | ForEach-Object { $_.FullName.Substring($app.Length + 1) + "`t" + $_.FullName })
$files += @(Get-ChildItem "$Work\msix\Assets" -File | ForEach-Object { "Assets\$($_.Name)`t$($_.FullName)" })
$target = "$Out\Zamineo_$(if ($Test) { 'Test' } else { 'Store' })_$version.msix"
[Msix]::Write($target, "$Work\msix\AppxManifest.xml", $files)
$inside = [Msix]::Read($target)
if (-not ($inside -match "^Zamineo\.exe\t") -or $inside -match "^camera\\") { throw "The package has the wrong files" }
if ($inside.Count -ne $files.Count) { throw "The package holds $($inside.Count) files, expected $($files.Count)" }
"$target  $([math]::Round((Get-Item $target).Length / 1MB)) MB, $($inside.Count) files"
