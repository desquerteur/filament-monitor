# Render a GitHub release body locally. Never upload assets, create tags or edit releases.
#requires -Version 7.0
[CmdletBinding()]
param(
    [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')]
    [string]$Version,
    [string]$AssetDirectory,
    [string]$OutputDirectory,
    [switch]$Draft
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
if (!$AssetDirectory) { $AssetDirectory = Join-Path $root 'dist' }
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'ops\release-notes' }
if (!$Version) {
    if ((Get-Content "$root\pyproject.toml" -Raw) -notmatch '(?m)^version = "(\d+\.\d+\.\d+)"\s*$') {
        throw 'Expected a three-part numeric version in pyproject.toml.'
    }
    $Version = $Matches[1]
}

# Only level-two headings start releases. Keep the summary and subsections verbatim.
$sections = (Get-Content "$root\CHANGELOG.md" -Raw) -split '(?m)^## '
$prefix = [regex]::Escape($Version)
$entry = @($sections | Where-Object { $_ -match "^$prefix · " })
if ($entry.Count -ne 1 -or $entry[0] -notmatch "(?s)^$prefix · ([^\r\n]+) · \d{4}-\d{2}-\d{2}\r?\n(.+)$") {
    throw "Expected one CHANGELOG.md heading: ## $Version · Title · YYYY-MM-DD"
}
$headline = $Matches[1]
$changes = $Matches[2].Trim()
if (!$changes) { throw "No release notes for $Version." }
$repo = 'https://github.com/desquerteur/filament-monitor'
$raw = "https://raw.githubusercontent.com/desquerteur/filament-monitor/v$Version"
$changes = $changes.Replace('](docs/', "]($raw/docs/")
$product = if ([version]$Version -lt [version]'1.0.5') { 'FreeTec Monitor' } else { 'Temperatursensor' }
$installer = "$($product.Replace(' ', '-'))-$Version-x64-Setup.exe"
$setup = Join-Path $AssetDirectory $installer
$update = if ([version]$Version -ge [version]'1.0.11') {
    'In 1.0.11 and later, open **Settings** and select **Check & install** or **Update now**. The app verifies the separate **.exe.sig** signature before installing and reopens afterward.' +
    "`n`n" +
    'Upgrading from 1.0.6–1.0.9 with automatic updates enabled? The old app can still download this upgrade automatically. Close it when the update is ready, wait for installation to finish and reopen it. Otherwise, use the Setup EXE above for first installs and manual upgrades.'
} elseif ([version]$Version -gt [version]'1.0.6') {
    'If your installed version is at least 1.0.6 and automatic updates are enabled, close the app normally once the update is ready. The updater verifies the separate **.exe.sig** signature. Earlier versions need manual installation.'
} else {
    'Use the Setup EXE above for first installs and manual upgrades, not the source archives.'
}

if ($Draft) {
    $digest = 'DRAFT_REPLACE_WITH_SETUP_SHA256'
    Write-Warning 'Preview only. Regenerate without -Draft before publishing.'
} else {
    $digest = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant()
    $sidecar = (Get-Content -LiteralPath "$setup.sha256" -Raw).Trim()
    if ($sidecar -ne "$digest  $installer") { throw "Checksum or filename mismatch for $installer." }
    if ([version]$Version -ge [version]'1.0.6' -and !(Test-Path -LiteralPath "$setup.sig" -PathType Leaf)) {
        throw "Missing updater signature: $installer.sig"
    }
}

$body = Get-Content "$root\docs\release-template.md" -Raw
$fields = @{
    changes = $changes
    installer = $installer
    asset = "$repo/releases/download/v$Version/$installer"
    guide = "$repo/blob/v$Version/docs/installer.md"
    update = $update
    sha256 = $digest
}
foreach ($key in $fields.Keys) { $body = $body.Replace("{{$key}}", $fields[$key]) }
if ($body -match '{{[^}]+}}' -or !$body.Contains($digest)) { throw 'Check the release template fields.' }

New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$file = Join-Path $OutputDirectory "v$Version.md"
Set-Content -LiteralPath $file -Encoding utf8 -NoNewline -Value ($body.Trim().Replace("`r`n", "`n") + "`n")
[pscustomobject]@{ Title = "$product $Version · $headline"; Notes = $file; Draft = [bool]$Draft }
