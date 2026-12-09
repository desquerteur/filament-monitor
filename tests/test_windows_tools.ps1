# Deterministic metadata-only tests. No network or device commands are used.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$checker = Join-Path $root 'tools/windows/Check-Updates.ps1'
$global:filamentMockReleaseResponse = ''
$global:filamentMockReleaseExitCode = 0
function gh {
    $global:LASTEXITCODE = $global:filamentMockReleaseExitCode
    $global:filamentMockReleaseResponse
}
function Assert-Rejected([hashtable]$metadata) {
    $global:filamentMockReleaseResponse = $metadata | ConvertTo-Json -Depth 4
    $rejected = $false
    try { & $checker | Out-Null } catch { $rejected = $true }
    if (-not $rejected) { throw 'Unsafe or unavailable release was not rejected.' }
}
$valid = @{
    tag_name = 'v0.1.0'
    html_url = 'https://github.com/desquerteur/filament-monitor/releases/tag/v0.1.0'
    draft = $false
    prerelease = $false
    assets = @()
}
$global:filamentMockReleaseResponse = $valid | ConvertTo-Json -Depth 4
$result = & $checker | ConvertFrom-Json
if ($result.installationEnabled -ne $false -or $result.version -ne 'v0.1.0') {
    throw 'Valid release check must remain metadata-only.'
}
foreach ($patch in @(
    @{html_url='https://github.com/other/project/releases/tag/v0.1.0'},
    @{draft=$true},
    @{prerelease=$true},
    @{tag_name=''}
)) {
    $metadata = $valid.Clone()
    foreach ($key in $patch.Keys) { $metadata[$key] = $patch[$key] }
    Assert-Rejected $metadata
}
$global:filamentMockReleaseExitCode = 1
Assert-Rejected $valid
Get-ChildItem (Join-Path $root 'tools/windows/*.ps1') | ForEach-Object {
    $parseErrors = $null; $tokens = $null
    [System.Management.Automation.Language.Parser]::ParseFile($_.FullName, [ref]$tokens, [ref]$parseErrors) | Out-Null
    if ($parseErrors) { throw $parseErrors }
}
Write-Output 'PASS: six release-check cases and Windows tool syntax; no network/device actions.'
