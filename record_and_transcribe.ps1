param(
    [Parameter(Mandatory = $true)]
    [string]$ApiKey,
    [double]$Duration = 5.0,
    [string]$OutputPath = ".\mic_live.wav",
    [string]$ResourceId = "volc.seedasr.sauc.duration"
)

$ErrorActionPreference = "Stop"

$python = "C:\Users\han xiaoshi\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$node = "C:\Users\han xiaoshi\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"

Write-Host "Prepare to speak after the countdown."
3..1 | ForEach-Object {
    Write-Host $_
    Start-Sleep -Seconds 1
}

& $python .\record_mic.py --duration $Duration --output $OutputPath
& $node .\asr_smoke_test.mjs --api-key $ApiKey --resource-id $ResourceId --file $OutputPath
