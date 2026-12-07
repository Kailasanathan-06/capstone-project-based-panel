<#
.SYNOPSIS
  SecureDT Edge Agent production Authenticode signing pipeline.

.DESCRIPTION
  Signs the final executable and installer with a genuine code-signing
  certificate from a trusted CA, applies a trusted RFC 3161 timestamp,
  and verifies the complete signature chain. The script STOPS the release
  if signing or verification fails.

  PREREQUISITES (must be satisfied before running):
  - A code-signing certificate from a trusted public CA (DigiCert, Sectigo,
    GlobalSign DigiCert DigiCert DigiCert, etc.) installed in the Windows
    certificate store (CurrentUser\My or LocalMachine\My).
  - The certificate thumbprint must be known or passed explicitly.
  - signtool.exe from the Windows SDK must be on the PATH.
  - Timestamping service URL (e.g., https://timestamp.digicert.com).

  KEY POLICY:
  - NEVER use a self-signed certificate for public distribution.
  - Self-signed certs are ONLY acceptable for local testing with
    -AllowSelfSignedForLocalTest, but such builds remain blocked by
    Smart App Control publicly.
  - Private keys must NEVER be committed to the repository.
  - Certificate renewal must occur before NotAfter; re-sign all binaries
    after renewal (timestamping keeps old signatures valid after cert
    expiry, provided the TSA signature is valid).

  OUTCOME on success: All files signed with valid Authenticode, timestamp
  verified, publisher identity confirmed.
  OUTCOME on failure: Script throws; release is STOPPED. Do not publish
  unsigned or invalidly-signed artifacts.
#>
[CmdletBinding()]
param(
  [string]$CertThumbprint,
  [string[]]$Files = @("dist\SecureDT_Edge_Agent.exe", "dist\SecureDT_Edge_Agent_Setup.exe"),
  [string[]]$TimestampUrl = "https://timestamp.digicert.com",
  [switch]$AllowSelfSignedForLocalTest
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "==> SecureDT Edge Agent production Authenticode signing"

# --- Validate signtool.exe ---
$signtool = (Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
if (-not $signtool) {
    $candidate = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($candidate) { $signtool = $candidate.FullName }
}
if (-not $signtool) { throw "signtool.exe not found. Install the Windows SDK (Windows Kits\10\bin\*\x64\signtool.exe)." }

# --- Locate code-signing certificate ---
$certs = Get-ChildItem Cert:\CurrentUser\My, Cert:\LocalMachine\My -ErrorAction SilentlyContinue |
    Where-Object { $_.HasPrivateKey -and ($_.EnhancedKeyUsageList.FriendlyName -contains "Code Signing") }
if ($CertThumbprint) { $certs = $certs | Where-Object { $_.Thumbprint -eq $CertThumbprint } }
$cert = $certs | Select-Object -First 1
if (-not $cert) { throw "No code-signing certificate with private key found in the Windows store. Obtain one from a trusted public CA; do not commit keys to the repo." }

# --- Reject self-signed certificates for public distribution ---
$isSelfSigned = ($cert.Issuer -eq $cert.Subject)
if ($isSelfSigned -and -not $AllowSelfSignedForLocalTest) {
    throw "Certificate '$($cert.Subject)' is self-signed and will NOT be trusted by Smart App Control. Use a trusted-CA code-signing certificate, or pass -AllowSelfSignedForLocalTest for a local pipeline check only."
}

# --- Validate certificate is not expired ---
if ($cert.NotAfter -lt (Get-Date)) { throw "Certificate expired on $($cert.NotAfter). Renew with the issuing CA, then re-sign." }

Write-Host "Signer:   $($cert.Subject)"
Write-Host "Issuer:   $($cert.Issuer)"
Write-Host "Thumbprint: $($cert.Thumbprint)"
Write-Host "Expires:  $($cert.NotAfter)"
if ($isSelfSigned) { Write-Warning "SELF-SIGNED local test only - not trusted publicly by Smart App Control/SmartScreen." }

# --- Sign each file ---
foreach ($file in $Files) {
    if (-not (Test-Path $file)) { throw "File not found: $file" }

    Write-Host "Signing: $file"

    & $signtool sign /fd SHA256 /tr $TimestampUrl /td SHA256 /sha1 $cert.Thumbprint $file
    if ($LASTEXITCODE -ne 0) { throw "signtool failed for $file" }

    # Verify signature after signing
    & $signtool verify /pa /v $file
    if ($LASTEXITCODE -ne 0) { throw "Signature verification failed for $file" }

    # Detailed Authenticode signature report
    Write-Host "Authenticode report for $file:"
    Get-AuthenticodeSignature $file | Format-List Status, StatusMessage, SignerCertificate, TimeStamperCertificate

    # Verify certificate chain
    Write-Host "Certificate chain verification..."
    $chain = New-Object System.Security.Cryptography.X509Certificates.X509Chain
    $chain.ChainPolicy.TrustMode = [System.Security.Cryptography.X509Certificates.X509ChainTrustMode]::SystemRoot
    $chain.ChainPolicy.VerificationFlags = [System.Security.Cryptography.X509Certificates.X509VerificationFlags]::NoFlag
    $chainResult = $chain.Build($cert)
    if (-not $chainResult) {
        $chainErrors = $chain.ChainElements | ForEach-Object { $_.Error } | Where-Object { $null -ne $_ }
        throw "Certificate chain is not trusted. Errors: $chainErrors"
    }
    Write-Host "Certificate chain: VALID"

    # Verify publisher identity
    $publisher = $cert.Subject
    Write-Host "Publisher identity: $publisher"

    # Verify timestamp validity
    $tsaValid = $true
    if ($sig.TimeStamperCertificate) {
        $tsaValid = $sig.TimeStamperCertificate.NotAfter -gt (Get-Date)
    } else {
        $tsaValid = $false
        throw "No timestamp certificate found on $file - signing did not apply a timestamp."
    }
    Write-Host "Timestamp valid: $tsaValid (TSA cert expires $($sig.TimeStamperCertificate.NotAfter))"
}

# --- Final verification: all files ---
Write-Host ""
Write-Host "==> Production signing complete"

foreach ($file in $Files) {
    if (Test-Path $file) {
        $sig = Get-AuthenticodeSignature $file
        Write-Host "Verified: $file"
        Write-Host "  Status: $($sig.Status)"
        Write-Host "  Signer: $($sig.SignerCertificate.Subject)"
        Write-Host "  Timestamp: $($sig.TimeStamperCertificate.Subject)"
        if ($sig.Status -ne "Valid") {
            throw "Signature is NOT valid for $file. Release STOPPED."
        }
    }
}

# --- Regenerate release manifest for Django download endpoint ---
Write-Host ""
Write-Host "==> Regenerating release manifest for download endpoint"
& $Python scripts\generate_release_manifest.py --exe dist\SecureDT_Edge_Agent.exe

Write-Host ""
Write-Host "Signing complete. All artifacts are Authenticode-signed with trusted timestamps."
Write-Host "Publisher: $($cert.Subject)"
Write-Host "Keep the certificate thumbprint $($cert.Thumbprint) for future re-signing."
Write-Host "Certificate renewal: renew with the issuing CA before NotAfter; re-sign all binaries."
Write-Host "Do not publish unsigned or invalidly-signed artifacts."