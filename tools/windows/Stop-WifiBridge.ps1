[CmdletBinding(SupportsShouldProcess=$true)]
param()
$ErrorActionPreference='Stop'
$root=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$path=Join-Path $root 'ops/lan/runtime.local.json'
if(-not(Test-Path $path)){Write-Output 'No tracked Wi-Fi bridge.';return}
$r=Get-Content $path -Raw | ConvertFrom-Json
if($r.role -ne 'FilamentMonitorWifiBridge'){throw 'Invalid bridge runtime identity.'}
$p=Get-Process -Id $r.processId -ErrorAction SilentlyContinue
if(-not $p){Write-Output 'Tracked Wi-Fi bridge is not running.';return}
$expected=if($r.startedAtUtc -is [DateTime]){$r.startedAtUtc.ToUniversalTime()}else{[DateTimeOffset]::Parse([string]$r.startedAtUtc).UtcDateTime}
if([math]::Abs(($p.StartTime.ToUniversalTime()-$expected).TotalSeconds)-gt 1){throw 'PID changed; nothing stopped.'}
$c=Get-CimInstance Win32_Process -Filter "ProcessId=$($r.processId)"
$script=Join-Path $root 'tools/windows/Start-WifiBridge.ps1'
if(-not $c.CommandLine -or $c.CommandLine.IndexOf($script,[StringComparison]::OrdinalIgnoreCase)-lt 0){throw 'Unexpected project command; nothing stopped.'}
if($PSCmdlet.ShouldProcess("own Wi-Fi bridge PID$($r.processId)",'Stop private LAN proxy only')){
    taskkill /PID $r.processId /T /F | Out-Null
    if($LASTEXITCODE -ne 0){throw 'Bridge stop failed.'}
    Remove-Item -LiteralPath $path
    Write-Output 'Wi-Fi bridge stopped. Local USB collector and dashboard were not stopped.'
}
