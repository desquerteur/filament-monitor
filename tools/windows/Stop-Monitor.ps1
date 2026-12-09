# Stops only the independently tracked background instance, never an arbitrary port owner.
[CmdletBinding(SupportsShouldProcess = $true)]
param()
$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$runtimePath = Join-Path $root 'ops/monitor-runtime.local.json'
if (-not (Test-Path $runtimePath)) {
    Write-Output 'No tracked background monitor. Foreground sessions stop with Ctrl+C.'
    return
}
$runtime = Get-Content $runtimePath -Raw | ConvertFrom-Json
if ($runtime.role -ne 'FilamentMonitorCombined' -or [int]$runtime.processId -le 0) {
    throw 'Runtime identity is invalid; nothing stopped.'
}
$process = Get-Process -Id $runtime.processId -ErrorAction SilentlyContinue
if (-not $process) {
    Write-Output 'The tracked background monitor is not running.'
    return
}
$expectedUtc = if ($runtime.startedAtUtc -is [DateTime]) {
    $runtime.startedAtUtc.ToUniversalTime()
} else {
    [DateTimeOffset]::Parse([string]$runtime.startedAtUtc).UtcDateTime
}
if ([math]::Abs(($process.StartTime.ToUniversalTime() - $expectedUtc).TotalSeconds) -gt 1) {
    throw 'PID identity changed; nothing stopped.'
}
$owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($runtime.processId)"
$expectedScript = Join-Path $root 'tools/windows/Start-Monitor.ps1'
if (-not $owner.CommandLine -or
    $owner.CommandLine.IndexOf($expectedScript, [StringComparison]::OrdinalIgnoreCase) -lt 0) {
    throw 'Process is not this project launcher; nothing stopped.'
}
if ($PSCmdlet.ShouldProcess("owned monitor PID $($runtime.processId)", 'Stop server and USB collector')) {
    & taskkill /PID $runtime.processId /T /F | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Stop request failed.' }
    Remove-Item -LiteralPath $runtimePath
    Write-Output 'Owned background monitor stopped; measurements and captures preserved.'
}
