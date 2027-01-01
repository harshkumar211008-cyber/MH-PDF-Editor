$ErrorActionPreference='Stop'
$root=Join-Path $pwd '.qa\windows6363'
New-Item -Path $root -ItemType Directory -Force|Out-Null
$zip=Join-Path $root 'package.zip'
$setup=Join-Path $root 'MH-PDF-Editor-Setup.exe'
$src=(Resolve-Path '..\Versions\6.36.3').Path
if(!(Test-Path $zip)){[IO.Compression.ZipFile]::CreateFromDirectory($src,$zip)}
& "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 /win32icon:assets/app.ico "/resource:$zip,package.zip" "/out:$setup" /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll WindowsSetup.cs
if($LASTEXITCODE){throw 'Setup compiler error'}
$testRoot=Join-Path $root ([guid]::NewGuid().ToString('N'))
$proc=Start-Process $setup -ArgumentList "/test ""$testRoot""" -WindowStyle Hidden -PassThru
if(!$proc.WaitForExit(180000) -or $proc.ExitCode -ne 0){throw "Installer smoke failed $($proc.ExitCode)"}
$dst=Join-Path $testRoot 'Versions\6.36.3'
$count=0
foreach($f in (Get-ChildItem -LiteralPath $src -Recurse -File)){
 $file=Join-Path $dst $f.FullName.Substring($src.Length+1)
 if((Get-FileHash -LiteralPath $file).Hash -ne (Get-FileHash -LiteralPath $f.FullName).Hash){throw 'Extracted content mismatch'}
 $count++
}
"Verified $count installed files"
Get-Item $setup|Select-Object Name,Length