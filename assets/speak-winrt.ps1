# Offline bilingual playback. Character positions refer to the original UTF-16 input.
param([string]$TextPath, [string]$ControlPath, [int]$Rate = 0, [string]$HindiLanguage = 'hi-IN')
$ErrorActionPreference = 'Stop'

function Test-Stopped { return [IO.File]::Exists($ControlPath) }

. "$PSScriptRoot\passages.ps1"

function Invoke-Passage($Part, $Voice) {
    $synth.Voice = $Voice
    $op = $synth.SynthesizeTextToStreamAsync($Part.Text)
    $task = $asTask.MakeGenericMethod($type).Invoke($null,@($op))
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while (-not $task.IsCompleted) {
        if (Test-Stopped) { return }
        if ($watch.Elapsed.TotalSeconds -gt 30) { throw 'Voice timed out' }
        Start-Sleep -Milliseconds 25
    }
    $stream = $task.GetAwaiter().GetResult()
    $source = $null
    try {
        $cues = @($stream.TimedMetadataTracks | ForEach-Object { $_.Cues } | Sort-Object StartTime)
        if (-not $cues.Count -and $Part.Text -match '\p{L}') { throw 'No word timings' }
        # Headless machines have no playback device. Pace muted events by the
        # real speech stream's word boundaries, without opening an audio sink.
        if ($env:MH_SILENT -eq '1') {
            $watch.Restart()
            foreach ($cue in $cues) {
                while ($watch.Elapsed -lt $cue.StartTime) {
                    if (Test-Stopped) { return }
                    Start-Sleep -Milliseconds 10
                }
                [Console]::Out.WriteLine("at " + ($Part.Offset + $cue.StartPositionInInput))
            }
            return
        }
        $source = [Windows.Media.Core.MediaSource,Windows.Media.Core,ContentType=WindowsRuntime]::CreateFromStream($stream,$stream.ContentType)
        $player.Source = $source
        $session = $player.PlaybackSession
        $script:started = $true
        $player.Play()
        $next = 0
        $last = -1
        $watch.Restart()
        while (-not (Test-Stopped)) {
            $position = $session.Position.Ticks
            if ($position -gt $last) { $last = $position; $watch.Restart() }
            if ($watch.Elapsed.TotalSeconds -gt 12) { throw 'Playback stopped' }
            while ($next -lt $cues.Count -and $cues[$next].StartTime.Ticks -le $position) {
                $at = $Part.Offset + $cues[$next].StartPositionInInput
                [Console]::Out.WriteLine("at $at")
                [Console]::Out.Flush()
                $next++
            }
            if ($session.NaturalDuration.Ticks -gt 0 -and $position -ge $session.NaturalDuration.Ticks - 10000) { break }
            Start-Sleep -Milliseconds 20
        }
    } finally {
        if ($player) {
            $player.Pause()
            $player.Source = $null
        }
        if ($source) { $source.Dispose() }
        $stream.Dispose()
    }
}

$text = [IO.File]::ReadAllText($TextPath, [Text.Encoding]::UTF8)
$started = $false
$synth = $player = $null
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $voices = [Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]::AllVoices
    $hindi = $voices | Where-Object Language -eq $HindiLanguage | Select-Object -First 1
    if (-not $hindi) { throw 'Missing voice' }
    $english = $voices | Where-Object Language -like 'en-*' | Select-Object -First 1
    $synth = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
    $synth.Options.IncludeWordBoundaryMetadata = $true
    $synth.Options.SpeakingRate = [Math]::Pow(1.12,$Rate)
    if ($env:MH_SILENT -ne '1') {
        $player = [Windows.Media.Playback.MediaPlayer,Windows.Media.Playback,ContentType=WindowsRuntime]::new()
    }
    $asTask=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 } | Select-Object -First 1
    $type=[Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
    [Console]::Out.WriteLine("voice " + $hindi.Language)
    foreach ($part in Get-Passages $text) {
        if (Test-Stopped) { exit 0 }
        if ($part.Language -eq 'en' -and $english) { Invoke-Passage $part $english }
        else { Invoke-Passage $part $hindi }
    }
    [Console]::Out.WriteLine('done')
} catch {
    if ($started) {
        [Console]::Error.WriteLine('Windows playback stopped. Check your audio device and try again.')
        exit 1
    }
    if (-not (Test-Stopped)) {
        & "$PSScriptRoot\speak.ps1" -TextPath $TextPath -ControlPath $ControlPath -Rate $Rate -PreferHindi
        exit $LASTEXITCODE
    }
} finally {
    if ($player) { $player.Dispose() }
    if ($synth) { $synth.Dispose() }
}
