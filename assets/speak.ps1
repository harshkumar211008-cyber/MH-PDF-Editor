# Reads a text file aloud with the Windows voice and reports each word as it is spoken.
# Output lines: "voice <culture>", "ready", "at <position> <length>", "done".
# Writing stop in the control file ends it.
param([string]$TextPath, [string]$ControlPath, [int]$Rate = 0, [switch]$PreferHindi)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($PreferHindi) {
    $voice = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'hi-IN' } | Select-Object -First 1
    if ($voice) { $s.SelectVoice($voice.VoiceInfo.Name) }
}
$s.Rate = [Math]::Max(-10, [Math]::Min(10, $Rate))
if ($env:MH_SILENT -eq '1') { $s.SetOutputToNull() } else { $s.SetOutputToDefaultAudioDevice() }
$text = [IO.File]::ReadAllText($TextPath, [Text.Encoding]::UTF8)
Register-ObjectEvent -InputObject $s -EventName SpeakProgress -SourceIdentifier said | Out-Null
Register-ObjectEvent -InputObject $s -EventName SpeakCompleted -SourceIdentifier done | Out-Null
[Console]::Out.WriteLine("voice " + $s.Voice.Culture.Name)
[Console]::Out.WriteLine("ready")
[Console]::Out.Flush()
$null = $s.SpeakAsync($text)
$seen = ''
while ($true) {
  # Words can arrive together and out of order, so they are put in spoken order; the end comes last.
  $events = @(Get-Event -ErrorAction SilentlyContinue)
  $finished = $false
  foreach ($e in $events) { Remove-Event -EventIdentifier $e.EventIdentifier -ErrorAction SilentlyContinue }
  foreach ($e in @($events | Where-Object { $_.SourceIdentifier -eq 'said' } | Sort-Object { $_.SourceEventArgs.CharacterPosition })) {
    [Console]::Out.WriteLine("at " + $e.SourceEventArgs.CharacterPosition + " " + $e.SourceEventArgs.CharacterCount)
  }
  if (@($events | Where-Object { $_.SourceIdentifier -eq 'done' }).Count) {
    [Console]::Out.WriteLine("done"); [Console]::Out.Flush(); exit 0
  }
  [Console]::Out.Flush()
  if (Test-Path -LiteralPath $ControlPath) {
    $word = ''
    try { $word = ([IO.File]::ReadAllText($ControlPath)).Trim() } catch { }
    if ($word -and $word -ne $seen) {
      $seen = $word
      if ($word -eq 'stop') { $s.SpeakAsyncCancelAll(); exit 0 }
    }
  }
  Start-Sleep -Milliseconds 40
}
