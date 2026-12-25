$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$savedTEMP = $env:TEMP
$savedTMP = $env:TMP
$savedMH_PDF_DATA = $env:MH_PDF_DATA
$savedPYTHONUTF8 = $env:PYTHONUTF8
$savedPYTHONPATH = $env:PYTHONPATH
$savedPYINSTALLER_CONFIG_DIR = $env:PYINSTALLER_CONFIG_DIR
try {
$env:PYTHONUTF8='1'
$qa=Join-Path $PSScriptRoot '.qa'
New-Item -ItemType Directory -Force -Path $qa | Out-Null
$env:TEMP=$env:TMP=$qa
$env:MH_PDF_DATA=Join-Path $qa ([guid]::NewGuid().ToString('N'))
$python='..\.venv\Scripts\python.exe'
$env:PYTHONPATH=(Resolve-Path '..\analysis\tools').Path
& $python -m pip check
if ($LASTEXITCODE) {throw 'Check the installed packages'}
& $python -m pyflakes (Get-ChildItem -File -Filter '*.py').Name
$lint=$LASTEXITCODE
& $python run_checks.py
if ($LASTEXITCODE) {throw 'Automated tests failed'}
if ($lint) {throw 'Pyflakes reported issues'}
} finally {
    $env:TEMP = $savedTEMP
    $env:TMP = $savedTMP
    $env:MH_PDF_DATA = $savedMH_PDF_DATA
    $env:PYTHONUTF8 = $savedPYTHONUTF8
    $env:PYTHONPATH = $savedPYTHONPATH
    $env:PYINSTALLER_CONFIG_DIR = $savedPYINSTALLER_CONFIG_DIR
}
