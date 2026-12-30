$ErrorActionPreference = 'Stop'
$work = Join-Path $env:RUNNER_TEMP 'vera-setup'
New-Item -ItemType Directory -Path $work -Force | Out-Null
$target = Join-Path (Split-Path $env:GITHUB_WORKSPACE -Parent) 'analysis\tools\verapdf'
$zip = Join-Path $work 'installer.zip'
Invoke-WebRequest 'https://software.verapdf.org/releases/1.30/verapdf-greenfield-1.30.4-installer.zip' -OutFile $zip
if ((Get-FileHash $zip).Hash -ne '04415EF3F149526A3048B9889723E81320DDF013BD891BCC7F0F297F3EADCC23') {
    throw 'Unexpected veraPDF installer checksum'
}
Expand-Archive $zip -DestinationPath $work -Force
$installer = Get-ChildItem $work -Recurse -Filter 'verapdf-izpack-installer-1.30.4.jar' | Select-Object -First 1
[xml]$xml = Get-Content "$PSScriptRoot/vera.xml" -Raw
$xml.SelectSingleNode('//installpath').InnerText = $target
$config = Join-Path $work 'auto.xml'
$xml.Save($config)
& java -jar $installer.FullName $config
if ($LASTEXITCODE -or !(Test-Path "$target/bin/cli-1.30.4.jar")) { throw 'veraPDF installation failed' }
