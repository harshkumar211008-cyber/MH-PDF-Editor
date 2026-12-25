# Run the checks, build the app folder, self-test it and place it in Versions.
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $project '.venv\Scripts\python.exe'
Set-Location -LiteralPath $PSScriptRoot
$savedTEMP = $env:TEMP
$savedTMP = $env:TMP
$savedMH_PDF_DATA = $env:MH_PDF_DATA
$savedPYTHONUTF8 = $env:PYTHONUTF8
$savedPYTHONPATH = $env:PYTHONPATH
$savedPYINSTALLER_CONFIG_DIR = $env:PYINSTALLER_CONFIG_DIR
try {
$env:TEMP = $env:TMP = Join-Path $PSScriptRoot '.qa'
$env:MH_PDF_DATA = Join-Path $env:TEMP ('build-' + [guid]::NewGuid().ToString('N'))
$env:PYINSTALLER_CONFIG_DIR = Join-Path $env:TEMP 'pyinstaller'
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
& $Python run_checks.py
if ($LASTEXITCODE -ne 0) { throw 'Automated checks failed' }
$version = (Select-String -LiteralPath main.py -Pattern '^VERSION = "([\d.]+)"').Matches[0].Groups[1].Value
# A folder build starts faster and does not unpack itself to drive C.
& $Python -m PyInstaller --noconfirm --onedir --windowed --log-level ERROR --version-file version_info.txt --name 'MH PDF Editor' --icon assets/app.ico --add-data 'assets:assets' --exclude-module pymupdf.layout --exclude-module pymupdf4llm --exclude-module onnxruntime --exclude-module numpy --exclude-module networkx --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtTest --exclude-module tkinter main.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
$built = Join-Path $PSScriptRoot 'dist\MH PDF Editor'
$test = Start-Process -FilePath (Join-Path $built 'MH PDF Editor.exe') -ArgumentList '--self-test' -PassThru
$null = $test.Handle
# A failure shows a window and would wait forever.
if (-not $test.WaitForExit(90000)) { Stop-Process -Id $test.Id; throw 'The built app showed an error or got stuck in its self-test' }
if ($test.ExitCode -ne 0) { throw "The built app failed its self-test ($($test.ExitCode))" }
$target = Join-Path $project "Versions\$version"
if (Test-Path -LiteralPath $target) { throw "Versions\$version already exists. Raise the version, or move that folder first." }
Copy-Item -LiteralPath $built -Destination $target -Recurse
New-Item -ItemType Directory -Force (Join-Path $target 'Licenses') | Out-Null
Copy-Item -Path 'assets\*.txt' -Destination (Join-Path $target 'Licenses')
Write-Output "Built and tested: $target"
} finally {
    $env:TEMP = $savedTEMP
    $env:TMP = $savedTMP
    $env:MH_PDF_DATA = $savedMH_PDF_DATA
    $env:PYTHONUTF8 = $savedPYTHONUTF8
    $env:PYTHONPATH = $savedPYTHONPATH
    $env:PYINSTALLER_CONFIG_DIR = $savedPYINSTALLER_CONFIG_DIR
}
