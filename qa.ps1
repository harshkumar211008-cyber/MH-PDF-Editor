$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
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
