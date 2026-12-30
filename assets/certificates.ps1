# Lists the signing certificates Windows knows, including plugged-in tokens, and signs with one of them.
param([string]$Action, [string]$Thumbprint, [string]$Hash, [string]$Algorithm = 'SHA256', [string]$TestFile, [string]$TestPassword)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Core
$rsaTools = [Security.Cryptography.X509Certificates.RSACertificateExtensions]
if ($Action -eq 'list') {
    $found = @()
    $store = [Security.Cryptography.X509Certificates.X509Store]::new('My','CurrentUser')
    try {
        $store.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadOnly)
        $personal = $store.Certificates
    } finally { $store.Close() }
    foreach ($cert in $personal) {
        if (-not $cert.HasPrivateKey -or $cert.NotAfter -lt (Get-Date) -or $cert.PublicKey.Oid.Value -ne '1.2.840.113549.1.1.1') { continue }
        $chain = New-Object Security.Cryptography.X509Certificates.X509Chain
        $chain.ChainPolicy.RevocationMode = 'NoCheck'
        $null = $chain.Build($cert)
        $found += @{ thumbprint = $cert.Thumbprint; expires = $cert.NotAfter.ToString('yyyy-MM-dd'); key = $rsaTools::GetRSAPublicKey($cert).KeySize
            chain = @($chain.ChainElements | ForEach-Object { [Convert]::ToBase64String($_.Certificate.RawData) }) }
    }
    ConvertTo-Json @{ certificates = @($found) } -Depth 4 -Compress
} else {
    if ($TestFile) { $cert = New-Object Security.Cryptography.X509Certificates.X509Certificate2($TestFile, $TestPassword, 'EphemeralKeySet') }
    else { $cert = Get-Item "Cert:\CurrentUser\My\$Thumbprint" }
    $key = $rsaTools::GetRSAPrivateKey($cert)
    $name = New-Object Security.Cryptography.HashAlgorithmName($Algorithm)
    [Convert]::ToBase64String($key.SignHash([Convert]::FromBase64String($Hash), $name, [Security.Cryptography.RSASignaturePadding]::Pkcs1))
}
