[CmdletBinding()]
param(
    [ValidateRange(1024,65535)][int]$Port = 8766,
    [string]$Database = '',
    [switch]$CollectUsb,
    [ValidateRange(60,86400)][int]$IntervalSeconds = 60
)
$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (-not $Database) {
    $Database = Join-Path $env:LOCALAPPDATA 'FilamentMonitor/readings.sqlite3'
}
$Database = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Database)
$parent = Split-Path $Database -Parent
if ($parent) { New-Item -ItemType Directory -Force $parent | Out-Null }
$collector = $null
Push-Location $root
try {
    if ($CollectUsb) {
        if ($PSVersionTable.PSVersion.Major -lt 7) {
            throw 'The combined USB collector launcher requires PowerShell 7 (pwsh).'
        }
        $pythonLauncher = (Get-Command py -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
        $start = [System.Diagnostics.ProcessStartInfo]::new()
        $start.FileName = $pythonLauncher
        $start.WorkingDirectory = $root
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        foreach ($argument in @('-3','-m','filament_monitor','--db',$Database,
                                 'capture-usb','--watch','--interval',"$IntervalSeconds")) {
            $start.ArgumentList.Add($argument)
        }
        $collector = [System.Diagnostics.Process]::Start($start)
        if (-not $collector) { throw 'Could not start the USB collector.' }
        Write-Host 'Explicit USB collection enabled. Original sample timestamps remain unknown.'
    } else {
        Write-Host 'USB collection is off. Add -CollectUsb explicitly to enable bounded reads.'
    }
    Write-Host "Local dashboard: http://127.0.0.1:$Port — Ctrl+C to stop."
    Write-Host 'No Wi-Fi provisioning, firewall change or firmware update is performed.'
    & py -3 -m filament_monitor --db $Database serve --port $Port
    if ($LASTEXITCODE -ne 0) { throw "Monitor exited with code $LASTEXITCODE." }
} finally {
    if ($collector) {
        try {
            if (-not $collector.HasExited) {
                $collector.Kill($true)
                if (-not $collector.WaitForExit(2000)) {
                    Write-Warning 'Collector termination requested; process has not exited yet.'
                }
            }
        } finally {
            $collector.Dispose()
        }
    }
    Pop-Location
}
