param([Parameter(Mandatory)][string]$Tools,[Parameter(Mandatory)][string]$Platform,[Parameter(Mandatory)][string]$Box,[Parameter(Mandatory)][string]$Dest)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Path $Dest -Force|Out-Null
$Dest=(Resolve-Path $Dest).Path
$bu=Join-Path $Dest ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path "$bu/classes","$bu/dex","$bu/java" -Force|Out-Null
& "$Tools/aapt2" compile --dir res -o "$bu/res.zip"
& "$Tools/aapt2" link -o "$bu/base.apk" --manifest AndroidManifest.xml -I $Platform --java "$bu/java" "$bu/res.zip"
jar uMf "$bu/base.apk" -C $Box assets -C $PSScriptRoot assets
$entries=jar tf "$bu/base.apk"
if($entries -notcontains 'assets/com/tom_roush/pdfbox/resources/afm/Helvetica.afm'){throw "Missing PDF font assets"}
$cp=$Platform+[IO.Path]::PathSeparator+"$Box/classes.jar"
$files=(Get-ChildItem -Path src,"$bu/java" -Filter '*.java' -Recurse).FullName
javac -encoding UTF-8 --release 11 -cp $cp -d "$bu/classes" $files
jar cf "$bu/app.jar" -C "$bu/classes" .
java -cp "$Tools/lib/d8.jar" com.android.tools.r8.D8 --min-api 26 --release --lib $Platform --output "$bu/dex" "$bu/app.jar" "$Box/classes.jar"
$files=(Get-ChildItem -LiteralPath "$bu/dex" -Filter '*.dex').Name
foreach($file in $files){jar uMf "$bu/base.apk" -C "$bu/dex" $file}
& "$Tools/zipalign" -f 4 "$bu/base.apk" "$Dest/unsigned.apk"
