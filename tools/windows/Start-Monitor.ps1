[CmdletBinding()]
param(
    [ValidateRange(1024,65535)][int]$Port = 8766,
    [string]$Database = ''
)
$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (-not $Database) {
    $Database = Join-Path $env:LOCALAPPDATA 'FilamentMonitor/readings.sqlite3'
}
$Database = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Database)
$parent = Split-Path $Database -Parent
if ($parent) { New-Item -ItemType Directory -Force $parent | Out-Null }
Push-Location $root
try {
    Write-Host "Local dashboard: http://127.0.0.1:$Port — Ctrl+C to stop."
    Write-Host 'No automatic hardware acquisition or Wi-Fi provisioning is enabled.'
    & py -3 -m filament_monitor --db $Database serve --port $Port
    if ($LASTEXITCODE -ne 0) { throw "Monitor exited with code $LASTEXITCODE." }
} finally {
    Pop-Location
}
