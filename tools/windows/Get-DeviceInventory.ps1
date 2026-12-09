# Descriptor inventory only: no HID handles, control transfers, resets or driver changes.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$candidates = @(
    @{ Vendor = '1941'; Product = '8021'; Evidence = 'Physically correlated to photographed FreeTec on 2026-12-09; protocol unverified' },
    @{ Vendor = '10C4'; Product = '8468'; Evidence = 'Public NC7004 reader candidate; revision association unproven' }
)
$result = foreach ($candidate in $candidates) {
    $pattern = '^(USB|HID)\\VID_' + $candidate.Vendor + '&PID_' + $candidate.Product
    $devices = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match $pattern })
    [pscustomobject]@{
        vendorId = $candidate.Vendor
        productId = $candidate.Product
        evidence = $candidate.Evidence
        present = ($devices.Count -gt 0)
        interfaces = @($devices | Select-Object Status, Class, FriendlyName)
    }
}
[pscustomobject]@{
    observedAtUtc = [DateTime]::UtcNow.ToString('o')
    candidates = @($result)
    modelFromPhoto = 'FreeTec NC7004-675'
    photoToUsbAssociationVerified = $true
    associationEvidenceDate = '2026-12-09'
    associationScope = 'Historical USB unplug/replug correlation on this project PC, not serial authentication'
    protocolVerified = $false
    firmwareReplacementSupported = $false
    wifiVerified = $false
} | ConvertTo-Json -Depth 6
