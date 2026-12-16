# Run only on a trusted build machine. The user-scoped CNG key never leaves Windows.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Installer)
$ErrorActionPreference = 'Stop'
$file = Get-Item -LiteralPath $Installer
if ($file.Name -cnotmatch '^Temperatursensor-\d+\.\d+\.\d+-x64-Setup\.exe$') { throw 'Unexpected installer name' }
$key = [Security.Cryptography.CngKey]::Open('Temperatursensor.Update.2026')
try {
    $public = [Convert]::ToBase64String($key.Export([Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob))
    if (!(Get-Content "$PSScriptRoot\Update.cs" -Raw).Contains('"' + $public + '"')) { throw 'Signing key mismatch' }
    $signer = [Security.Cryptography.ECDsaCng]::new($key)
    $digest = (Get-FileHash $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $message = [Text.Encoding]::ASCII.GetBytes($file.Name + [char]10 + $digest)
    $sig = $signer.SignData($message,[Security.Cryptography.HashAlgorithmName]::SHA256)
    [IO.File]::WriteAllBytes($file.FullName + '.sig', $sig)
} finally {
    if ($signer) { $signer.Dispose() }
    $key.Dispose()
}
