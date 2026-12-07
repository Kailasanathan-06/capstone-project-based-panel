<#
.SYNOPSIS
  Authenticode-sign SecureDT Edge Agent with a genuine trusted-CA certificate.
.DESCRIPTION
  Signs the executable (and optionally the installer) with RFC 3161
  timestamping, then verifies chain + signature. The private key is NEVER
  read from the repo: the certificate must already be in the Windows
  certificate store (CurrentUser\My or LocalMachine\My), e.g. a USB token /
  cloud HSM issued by a public CA (DigiCert, Sectigo, GlobalSign, ...).

  A self-signed certificate is refused by default. -AllowSelfSignedForLocalTest
  exists only so a developer can verify the signing pipeline locally; such a
  build is still untrusted and still blocked by Smart App Control publicly.

  Certificate renewal: renew with the issuing CA before NotAfter; re-sign
  every shipped binary after renewal (timestamping keeps old signatures
  valid after the cert expires, provided the timestamp was applied).
.PARAMETER CertThumbprint
  Thumbprint of the code-signing cert in the Windows store. If omitted, the
  first cert with a private key + Code Signing EKU is used.
.PARAMETER Files
  Files to sign. Defaults to dist\SecureDT_Edge_Agent.exe.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\sign_edge_agent.ps1 -CertThumbprint AB12...
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\sign_edge_agent.ps1 -Files dist\SecureDT_Edge_Agent_Setup.exe
#>
param(
    [string]$CertThumbprint,
    [string[]]$Files = @("dist\SecureDT_Edge_Agent.exe"),
    [switch]$AllowSelfSignedForLocalTest
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$signtool = (Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
if (-not $signtool) {
    $candidate = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($candidate) { $signtool = $candidate.FullName }
}
if (-not $signtool) { throw "signtool.exe not found. Install the Windows SDK (Windows Kits\10\bin\*\x64\signtool.exe)." }

$certs = Get-ChildItem Cert:\CurrentUser\My, Cert:\LocalMachine\My -ErrorAction SilentlyContinue |
    Where-Object { $_.HasPrivateKey -and ($_.EnhancedKeyUsageList.FriendlyName -contains "Code Signing") }
if ($CertThumbprint) { $certs = $certs | Where-Object { $_.Thumbprint -eq $CertThumbprint } }
$cert = $certs | Select-Object -First 1
if (-not $cert) { throw "No code-signing certificate with private key found in the Windows store. Obtain one from a trusted public CA; do not commit keys to the repo." }

$isSelfSigned = ($cert.Issuer -eq $cert.Subject)
if ($isSelfSigned -and -not $AllowSelfSignedForLocalTest) {
    throw "Certificate '$($cert.Subject)' is self-signed and will NOT be trusted by Smart App Control. Use a trusted-CA cert, or pass -AllowSelfSignedForLocalTest for a local pipeline check only."
}
if ($cert.NotAfter -lt (Get-Date)) { throw "Certificate expired on $($cert.NotAfter). Renew with the issuing CA, then re-sign." }

Write-Host "Signer: $($cert.Subject)"
Write-Host "Issuer: $($cert.Issuer)"
Write-Host "Thumbprint: $($cert.Thumbprint)  Expires: $($cert.NotAfter)"
if ($isSelfSigned) { Write-Warning "SELF-SIGNED local test only - not trusted publicly." }

foreach ($file in $Files) {
    if (-not (Test-Path $file)) { throw "File not found: $file" }
    & $signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /sha1 $cert.Thumbprint $file
    if ($LASTEXITCODE -ne 0) { throw "signtool failed for $file" }
    & $signtool verify /pa /v $file
    if ($LASTEXITCODE -ne 0) { throw "Signature verification failed for $file" }
    Get-AuthenticodeSignature $file | Format-List Status, StatusMessage, SignerCertificate, TimeStamperCertificate
    Get-FileHash $file -Algorithm SHA256 | Format-List
}
Write-Host "Signing complete. Ship the signed file(s) above; keep this thumbprint + CA name in the release notes."
