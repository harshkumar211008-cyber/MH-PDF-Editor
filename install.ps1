# Check a built version, then point the shortcuts and Windows' PDF entry to it. Settings and documents are not touched.
param([Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$dir = Join-Path $root "Versions\$Version"
$exe = Join-Path $dir 'MH PDF Editor.exe'
$work = Join-Path ([IO.Path]::GetTempPath()) ("mh-check-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $work | Out-Null
$old = $env:MH_PDF_DATA
try {
    $env:MH_PDF_DATA = Join-Path $work 'data'
    $file = Join-Path $work 'my test file.pdf'
    $text = "%PDF-1.4`n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj`n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj`n3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]>>endobj`ntrailer<</Root 1 0 R>>`n"
    [IO.File]::WriteAllText($file, $text, [Text.Encoding]::ASCII)
    $app = Start-Process $exe -ArgumentList "`"$file`"" -PassThru
    for ($n = 0; $n -lt 60; $n++) { Start-Sleep -Milliseconds 400; $app.Refresh(); if ($app.HasExited -or $app.MainWindowTitle -like '*my test file*') { break } }
    $title = $app.MainWindowTitle
    if (-not $app.HasExited) { [void]$app.CloseMainWindow() }
    $closed = $app.WaitForExit(10000)
    if (-not $closed) { Stop-Process -Id $app.Id }
    if (-not $closed -or $app.ExitCode -ne 0 -or $title -notlike "*my test file*$Version*") { throw "Version $Version did not open and close properly (title '$title'). Nothing was changed." }
} finally {
    $env:MH_PDF_DATA = $old
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
$shell = New-Object -ComObject WScript.Shell
foreach ($path in (Join-Path ([Environment]::GetFolderPath('Desktop')) 'MH PDF Editor.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'MH PDF Editor.lnk')) {
    if (Test-Path -LiteralPath $path) {
        $link = $shell.CreateShortcut($path)
        $link.TargetPath = $exe; $link.WorkingDirectory = $dir; $link.IconLocation = "$exe,0"
        $link.Save()
        "Shortcut: $path"
    }
}
$classes = 'HKCU:\Software\Classes'
$command = "`"$exe`" `"%1`""
foreach ($key in "$classes\Applications\MH PDF Editor.exe\shell\open\command", "$classes\MHPDFEditor.Document\shell\open\command") { Set-Item $key $command }
Set-Item "$classes\MHPDFEditor.Document\DefaultIcon" "$exe,0"
$entry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{403BD81D-0578-4C1D-95CB-F925C83317C3}_is1'
$parts = $Version.Split('.')
foreach ($pair in @{InstallLocation = "$dir\"; DisplayIcon = $exe; DisplayVersion = $Version; InstallDate = (Get-Date -Format yyyyMMdd); MajorVersion = [int]$parts[0]; MinorVersion = [int]$parts[1]; VersionMajor = [int]$parts[0]; VersionMinor = [int]$parts[1]}.GetEnumerator()) { Set-ItemProperty $entry -Name $pair.Key -Value $pair.Value }
Add-Type -Namespace W -Name S -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, int f, System.IntPtr a, System.IntPtr b);'
[W.S]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
"Installed: $title"
