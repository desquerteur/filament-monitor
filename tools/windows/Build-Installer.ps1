# Build an offline per-user installer without installing a compiler or a Python distribution.
[CmdletBinding()]
param([switch]$Test, [switch]$SignUpdate)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$work = Join-Path $root 'build\installer'
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force $work, $dist | Out-Null
if ((Get-Content "$root\pyproject.toml" -Raw) -notmatch '(?m)^version = "(\d+\.\d+\.\d+)"\s*$') {
    throw 'Expected a three-part numeric version in pyproject.toml.'
}
$version = $Matches[1]
& node "$PSScriptRoot\Build-Icon.cjs"
if ($LASTEXITCODE -ne 0) { throw 'Windows icon export failed.' }
$name = "Temperatursensor-$version-x64-Setup.exe"

function Get-Archive($file, $url, $digest) {
    $path = Join-Path $work $file
    if (!(Test-Path $path)) { Invoke-WebRequest -Uri $url -OutFile $path }
    if ((Get-FileHash $path -Algorithm SHA256).Hash -ne $digest) {
        throw "Unexpected SHA-256 for $path. Check the upstream release before rebuilding."
    }
    return $path
}
$python = Get-Archive 'python.zip' 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip' '52B9775FE08EB7344068FB2EA161482CD78FDCCBBE921603271CD60AAAEC5964'
$nsis = Get-Archive 'nsis.zip' 'https://downloads.sourceforge.net/project/nsis/NSIS%203/3.11/nsis-3.11.zip' 'C7D27F780DDB6CFFB4730138CD1591E841F4B7EDB155856901CDF5F214394FA1'

# Never stage the checkout as a tree: ops/, SQLite, logs and local files are private.
$temp = Join-Path $work ([guid]::NewGuid().ToString('N'))
$stage = Join-Path $temp 'payload'
New-Item -ItemType Directory "$stage\filament_monitor", "$stage\web" | Out-Null
try {
    [IO.Compression.ZipFile]::ExtractToDirectory($python, "$stage\runtime")
    [IO.Compression.ZipFile]::ExtractToDirectory($nsis, $temp)
    # Relative to python314.dll, not the current directory. Do not load site or PYTHONPATH.
    Set-Content -Encoding ascii "$stage\runtime\python314._pth" "python314.zip`n.`n.."
    $compilerPath = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    & $compilerPath /nologo /target:winexe /platform:x64 /optimize+ /reference:System.Windows.Forms.dll "/out:$stage\Update.exe" "$PSScriptRoot\Update.cs"
    if ($LASTEXITCODE -ne 0) { throw 'Update verifier compilation failed.' }
    & $compilerPath /nologo /target:winexe /platform:x64 /optimize+ "/win32icon:$root\web\thermometer-red.ico" "/out:$stage\Temperatursensor.exe" "$PSScriptRoot\Launcher.cs"
    if ($LASTEXITCODE -ne 0) { throw 'Window launcher compilation failed.' }
    Set-Content -Encoding ascii "$stage\VERSION" $version
    $modules = '__init__','__main__','csv_import','desktop','diagnostics','device_capture','freetec','history','lan_bridge','server','storage','usb_probe','updates'
    foreach ($module in $modules) {
        Copy-Item "$root\filament_monitor\$module.py" "$stage\filament_monitor"
    }
    foreach ($asset in 'app.js','diagnostics.js','language.js','index.html','styles.css','logo.svg','thermometer-red.ico') {
        Copy-Item "$root\web\$asset" "$stage\web"
    }
    # Uninstall only files this installer supplies, never recursive user-data trees.
    $manifest = foreach ($file in Get-ChildItem $stage -File -Recurse | Sort-Object FullName) {
        'Delete "$INSTDIR\' + $file.FullName.Substring($stage.Length + 1) + '"'
    }
    foreach ($module in $modules) {
        $manifest += 'Delete "$INSTDIR\filament_monitor\__pycache__\' + $module + '.cpython-314.pyc"'
    }
    Set-Content -Encoding ascii "$temp\remove.nsh" $manifest
    $compiler = "$temp\nsis-3.11\makensis.exe"
    function Compile($output, $options) {
        & $compiler /V2 /WX "/DVERSION=$version" "/DSTAGE=$stage" "/DOUTPUT=$output" @options "$PSScriptRoot\FreeTec.nsi"
        if ($LASTEXITCODE -ne 0 -or !(Test-Path $output)) { throw 'NSIS compilation failed.' }
    }
    if ($Test) {
        $sandbox = Join-Path ([IO.Path]::GetTempPath()) "FreeTec test $([guid]::NewGuid().ToString('N'))"
        New-Item -ItemType Directory $sandbox | Out-Null
        Compile "$sandbox\FreeTec-Test.exe" @("/DSANDBOX=$sandbox", "/DTESTID=$(Split-Path $sandbox -Leaf)")
        & "$PSScriptRoot\Test-Installer.ps1" -Sandbox $sandbox -Version $version
        Remove-Item -LiteralPath $sandbox -Recurse -Force
    }
    Compile "$temp\$name" @()
    Copy-Item "$temp\$name" "$dist\$name" -Force
    $digest = (Get-FileHash "$dist\$name").Hash.ToLowerInvariant()
    Set-Content -Encoding ascii "$dist\$name.sha256" "$digest  $name"
    if ($SignUpdate) {
        & "$PSScriptRoot\Sign-Update.ps1" -Installer "$dist\$name"
        $check = Start-Process "$stage\Update.exe" -ArgumentList "$version ""$dist""" -PassThru -Wait
        if ($check.ExitCode -ne 0) { throw 'Update signature verification failed.' }
    } elseif (Test-Path "$dist\$name.sig") {
        Remove-Item -LiteralPath "$dist\$name.sig"
    }
    Write-Output "$dist\$name ($digest)"
} finally {
    # Only the unique build scratch directory is removed; never touch an install or ops/.
    Remove-Item -LiteralPath $temp -Recurse -Force
}
