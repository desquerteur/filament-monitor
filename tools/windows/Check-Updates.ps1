# Read-only GitHub release check. Does not download, install, execute or flash assets.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw 'Install/authenticate GitHub CLI to read releases from this private repository.'
}
$raw = & gh api repos/desquerteur/filament-monitor/releases/latest 2>$null
if ($LASTEXITCODE -ne 0) {
    throw 'No release metadata available. There may be no published release, or GitHub authentication/network access failed. Nothing changed.'
}
$release = $raw | ConvertFrom-Json
if ($release.draft -or $release.prerelease -or -not $release.tag_name) {
    throw 'Refusing draft, prerelease, or malformed release metadata.'
}
if ($release.html_url -notlike 'https://github.com/desquerteur/filament-monitor/releases/tag/*') {
    throw 'Release URL does not match the intended repository.'
}
[pscustomobject]@{
    repository = 'desquerteur/filament-monitor'
    version = $release.tag_name
    url = $release.html_url
    assets = @($release.assets | Select-Object name, size)
    installationEnabled = $false
    reason = 'No supported signed/checksummed update package and verified hardware recovery procedure yet.'
} | ConvertTo-Json -Depth 4
