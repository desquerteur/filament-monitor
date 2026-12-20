# Rebuild from source before slicing so a failed fit check never feeds the printer profile.
[CmdletBinding()]
param(
    [string]$Python = 'python',
    [string]$Slicer = 'prusa-slicer-console.exe',
    [Parameter(Mandatory)][string]$DataDir
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$dd = (Resolve-Path -LiteralPath $DataDir).Path
& $Python (Join-Path $here 'make_mount.py')
if ($LASTEXITCODE -ne 0) { throw 'CAD export or fit check failed. Do not use any existing slice.' }

$printer = 'Original Prusa MINI & MINI+ Input Shaper'
$print = '0.20mm STRUCTURAL @MINIIS 0.4'
$fil = 'Generic PETG @MINIIS'
$common = @('--datadir', $dd, '--printer-profile', $printer, '--print-profile', $print, '--material-profile', $fil,
            '--load', (Join-Path $here 'overrides.ini'), '--center', '90,90')
$stl = Join-Path $here 'out/logger-cradle.stl'
$out = Join-Path $here 'print'
New-Item -ItemType Directory -Force $out | Out-Null
$tmp = New-Item -ItemType Directory (Join-Path $out ([guid]::NewGuid().ToString()))
try {
    $base = Join-Path $tmp.FullName 'logger-cradle_MINIIS_PETG'
    & $Slicer @common --export-gcode -o "$base.bgcode" $stl
    if ($LASTEXITCODE -ne 0) { throw 'Slice failed' }
    & $Slicer @common --export-3mf -o "$base.3mf" $stl
    if ($LASTEXITCODE -ne 0) { throw 'Project export failed' }

    # Use the printer metadata in the actual binary, not a second slice.
    $bytes = [IO.File]::ReadAllBytes("$base.bgcode")
    $meta = [Text.Encoding]::ASCII.GetString($bytes)
    if (!$meta.StartsWith('GCDE')) { throw 'Expected binary G-code' }
    function Field([string]$Name) {
        $match = [regex]::Match($meta, '(?m)(?:^|\x00)' + [regex]::Escape($Name) + '=([^\r\n]+)')
        if (!$match.Success) { throw "Missing printer metadata: $Name" }
        $match.Groups[1].Value
    }
    if ((Field 'printer_model') -ne 'MINIIS' -or (Field 'filament_type') -ne 'PETG' -or
        (Field 'nozzle_diameter') -ne '0.4') { throw 'Wrong printer, filament or nozzle' }
    $time = Field 'estimated printing time (normal mode)'
    $gram = Field 'filament used [g]'
    $mm = [double]::Parse((Field 'filament used [mm]'), [cultureinfo]::InvariantCulture)
    $length = ($mm / 1000).ToString('0.##', [cultureinfo]::InvariantCulture)
    @"
# Slice report

Printer ``$printer``, print ``$print`` + ``overrides.ini``, filament ``$fil``. PrusaSlicer 2.9.7 (portable).
Orientation: back plate on the bed, as exported. No supports, no brim.

| part | print time | filament | length |
|---|---|---|---|
| logger cradle | $time | $gram g | $length m |
"@ | Set-Content (Join-Path $tmp.FullName 'slice-report.md') -Encoding utf8
    Get-ChildItem -LiteralPath $tmp.FullName -File | Move-Item -Destination $out -Force
} finally {
    Remove-Item -LiteralPath $tmp.FullName -Recurse -Force
}
