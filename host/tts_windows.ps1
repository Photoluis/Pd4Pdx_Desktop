# v0.57.0: speech of the spoken alerts with the voices of Windows 10/11, no extra package.
# Windows PowerShell 5.1 (always present). WinRT Windows.Media.SpeechSynthesis sees every voice of Windows
# (David, Zira, Mark, Hazel, Elsa, Cosimo...); System.Speech (SAPI) only the "Desktop" ones: kept as fallback.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tts_windows.ps1 list
#       -> one line per voice: ENGINE|NAME|LANGUAGE|GENDER   (ENGINE = winrt or sapi)
#   powershell -NoProfile -ExecutionPolicy Bypass -File tts_windows.ps1 say
#       env PDX_VOICE (name), PDX_ENGINE (winrt|sapi), PDX_TEXT, PDX_OUT (WAV path)
param([string]$Mode = "list")
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Get-WinRT {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
    $null = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
}

$asTask = $null
function Await($op, [Type]$type) {
    if (-not $script:asTask) {
        $script:asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
            $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
            $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    }
    $t = $script:asTask.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait(-1) | Out-Null
    $t.Result
}

if ($Mode -eq "list") {
    try {
        Get-WinRT
        foreach ($v in [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices) {
            "winrt|" + $v.DisplayName + "|" + $v.Language + "|" + $v.Gender
        }
    } catch { }
    try {
        Add-Type -AssemblyName System.Speech
        $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
        foreach ($v in $s.GetInstalledVoices()) {
            if ($v.Enabled) { "sapi|" + $v.VoiceInfo.Name + "|" + $v.VoiceInfo.Culture + "|" + $v.VoiceInfo.Gender }
        }
        $s.Dispose()
    } catch { }
    exit 0
}

if ($Mode -eq "say") {
    if ($env:PDX_ENGINE -eq "winrt") {
        Get-WinRT
        $s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
        $v = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.DisplayName -eq $env:PDX_VOICE } | Select-Object -First 1
        if ($v) { $s.Voice = $v }
        $stream = Await ($s.SynthesizeTextToStreamAsync($env:PDX_TEXT)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
        $size = [uint32]$stream.Size
        $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
        $null = Await ($reader.LoadAsync($size)) ([uint32])
        $bytes = New-Object byte[] $size
        $reader.ReadBytes($bytes)
        [System.IO.File]::WriteAllBytes($env:PDX_OUT, $bytes)
        $reader.Dispose(); $stream.Dispose(); $s.Dispose()
    } else {
        Add-Type -AssemblyName System.Speech
        $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
        if ($env:PDX_VOICE) { try { $s.SelectVoice($env:PDX_VOICE) } catch { } }
        $s.Rate = 0
        $f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
        $s.SetOutputToWaveFile($env:PDX_OUT, $f)
        $s.Speak($env:PDX_TEXT)
        $s.Dispose()
    }
    exit 0
}
exit 1
