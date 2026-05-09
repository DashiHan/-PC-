param(
    [string]$OutputPath = ".\test_zh.wav",
    [string]$Text = "",
    [string]$VoicePattern = "*David*"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($Text)) {
    $Text = "Hello. This is a short audio sample for Doubao speech recognition."
}

$voice = New-Object -ComObject SAPI.SpVoice
$stream = New-Object -ComObject SAPI.SpFileStream
$format = New-Object -ComObject SAPI.SpAudioFormat

# SAFT16kHz16BitMono
$format.Type = 18
$stream.Format = $format
$resolvedOutput = Join-Path (Resolve-Path .).Path ($OutputPath -replace '^[.\\\/]+', '')
$stream.Open($resolvedOutput, 3, $false)
$voice.AudioOutputStream = $stream
$voice.Voice = $voice.GetVoices() | Where-Object { $_.GetDescription() -like $VoicePattern } | Select-Object -First 1

if (-not $voice.Voice) {
    throw "No installed voice matched pattern $VoicePattern."
}

$voice.Speak($Text) | Out-Null
$stream.Close()

Write-Host "Wrote $resolvedOutput"
