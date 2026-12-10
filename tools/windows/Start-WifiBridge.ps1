[CmdletBinding()]
param(
    [ValidateRange(1024,65535)][int]$Port = 8767,
    [string]$InterfaceAlias = 'WLAN',
    [switch]$Worker
)
$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$state = Join-Path $root 'ops/lan'
New-Item -ItemType Directory -Force $state | Out-Null
$profile = Get-NetConnectionProfile -InterfaceAlias $InterfaceAlias -ErrorAction Stop
if ($profile.NetworkCategory -ne 'Private') { throw 'Wi-Fi network must already be Private; no profile was changed.' }
$addresses = @(Get-NetIPAddress -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 | Where-Object {
    $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)'
})
if ($addresses.Count -ne 1) { throw 'Expected one private IPv4 address on the selected interface.' }
$hostAddress = $addresses[0].IPAddress
$network = (& py -3 -c 'import ipaddress,sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$hostAddress/$($addresses[0].PrefixLength)").Trim()
if ($LASTEXITCODE -ne 0) { throw 'Could not derive the private subnet.' }
$cert = Join-Path $state 'server-cert.pem'
$key = Join-Path $state 'server-key.pem'
$credential = Join-Path $state 'password.dpapi.local'
if (-not (Test-Path $cert) -or -not (Test-Path $key) -or -not (Test-Path $credential)) {
    throw 'TLS certificate/key and the current-user protected WLAN credential must be prepared first.'
}
$openssl = 'C:\Program Files\Git\usr\bin\openssl.exe'
if (Test-Path $openssl) {
    & $openssl x509 -in $cert -noout -checkend 0 *> $null
    if ($LASTEXITCODE -ne 0) { throw 'The local TLS certificate expired. Re-pair with a renewed certificate.' }
    & $openssl x509 -in $cert -noout -checkip $hostAddress *> $null
    if ($LASTEXITCODE -ne 0) { throw 'The TLS certificate does not match the current Wi-Fi address.' }
}
if (-not $Worker) {
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
        throw 'Bridge port is already occupied; nothing was stopped.'
    }
    $pwsh = (Get-Command pwsh | Select-Object -First 1).Source
    $script = $PSCommandPath
    if ($script -match '[%"]' -or $state -match '[%"]') { throw 'Unsupported shell metacharacter in local path.' }
    $out = Join-Path $state 'output.local.log'
    $err = Join-Path $state 'error.local.log'
    $command = 'cmd.exe /d /s /c ""'+$pwsh+'" -NoProfile -File "'+$script+'" -Worker -Port '+$Port+' 1>"'+$out+'" 2>"'+$err+'""'
    if ($InterfaceAlias -ne 'WLAN') { throw 'Background helper currently supports the WLAN interface only.' }
    $result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$command;CurrentDirectory=$root}
    if ($result.ReturnValue -ne 0) { throw 'Could not start the private bridge.' }
    $process = Get-Process -Id $result.ProcessId -ErrorAction Stop
    [pscustomobject]@{processId=$process.Id;startedAtUtc=$process.StartTime.ToUniversalTime().ToString('o');role='FilamentMonitorWifiBridge';port=$Port} |
        ConvertTo-Json | Set-Content (Join-Path $state 'runtime.local.json')
    Write-Output "Private Wi-Fi URL: https://$hostAddress`:$Port/"
    Write-Output 'Login: monitor; password is the saved Filament Monitor WLAN access credential.'
    return
}
$secure = (Get-Content $credential -Raw).Trim() | ConvertTo-SecureString
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { $env:FILAMENT_LAN_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
Push-Location $root
try {
    & py -3 -m filament_monitor.lan_bridge --host $hostAddress --network $network --port $Port --cert $cert --key $key
    if ($LASTEXITCODE -ne 0) { throw 'Private bridge exited with an error; see its local error log.' }
} finally {
    $env:FILAMENT_LAN_PASSWORD = $null
    Pop-Location
}
