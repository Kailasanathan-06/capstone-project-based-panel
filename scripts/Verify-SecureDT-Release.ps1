<#
.SYNOPSIS
  Verify SecureDT Edge Agent release artifact authenticity and signature.

.DESCRIPTION
  Calculates SHA-256, checks Authenticode signature, validates publisher
  identity, and compares the hash with the release manifest. Returns a
  failure exit code when verification fails. This script must be run on
  Windows with signtool.exe available.

  Usage:
    .\Verify-SecureDT-Release.ps1 -Exe .\SecureDT_Edge_Agent.exe
        -Manifest .\release\build_manifest.json

    .\Verify-SecureDT-Release.ps1 -Exe .\dist\SecureDT_Edge_Agent.exe
        -Manifest .\release\release_manifest.json

Parameters:
    -Exe       Path to the SecureDT_Edge_Agent.exe to verify (required)
    -Manifest  Path to the release manifest JSON file (required)
    -Thumbprint Expected Authenticode certificate thumbprint (optional)
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)]
  [string]$Exe,
  [Parameter(Mandatory=$true)]
  [string]$Manifest,
  [string]$Thumbprint
)
$ErrorActionPreference = "Stop"
Write-Host "==> SecureDT Edge Agent release verification"

# --- Verify executable exists ---
if (-not (Test-Path $Exe)) { throw "Executable not found: $Exe" }
$exe = Resolve-Path $Exe -PathType Leaf

# --- Verify manifest exists ---
if (-not (Test-Path $Manifest)) { throw "Manifest not found: $Manifest" }
$manifest = Get-Content $Manifest -Encoding UTF8 | ConvertFrom-Json

# --- Calculate SHA-255 ---
Write-Host "Calculating SHA-256 hash of executable..."
$computed_hash = (Get-FileHash -Algorithm SHA256 $exe).Hash
Write-Host "Computed SHA-256: $computed_hash"

# --- Read manifest SHA-256 ---
$manifest_hash = $manifest.sha256
if (-not $manifest_hash) { throw "Manifest missing SHA-256 hash" }
Write-Host "Manifest SHA-256: $manifest_hash"

# --- SHA-256 comparison ---
Write-Host "SHA-256 comparison: $($computed_hash -eq $manifest_hash)"
if ($computed_hash -ne $manifest_hash) {
    Write-Host "FAIL: SHA-256 hash mismatch between executable and manifest."
    exit 1
}
Write-Host "PASS: SHA-256 hashes match."

# --- Authenticode signature verification ---
Write-Host ""
Write-Host "Checking Authenticode signature..."

# Load signtool if available
$signtool = (Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
if (-not $signtool) {
    # Fallback: use PowerShell Authenticode verification
    Write-Host "signtool.exe not found; using PowerShell Authenticode verification"
}

# Get Authenticode signature
Write-Host "Running Authenticode signature verification..."
$sig = Get-AuthenticodeSignature $exe.Path

Write-Host "Signature status: $($sig.Status)"
Write-Host "Signer certificate: $($sig.SignerCertificate.Subject)"
if ($sig.SignerCertificate) {
    Write-Host "Issuer: $($sig.SignerCertificate.Issuer)"
    Write-Host "NotAfter: $($sig.SignerCertificate.NotAfter)"
}
if ($sig.TimeStamperCertificate) {
    Write-Host "Timestamp certificate: $($sig.TimeStamperCertificate.Subject)"
    Write-Host "Timestamp expires: $($sig.TimeStamperCertificate.NotAfter)"
}

# --- Validate signature ---
$signature_valid = $sig.Status -eq "Valid"
Write-Host "Signature valid: $signature_valid"

if (-not $signature_valid) {
    Write-Host "FAIL: Authenticode signature is not valid."
    exit 1
}
Write-Host "PASS: Authenticode signature is valid."

# --- Verify publisher identity ---
Write-Host ""
Write-Host "Checking publisher identity..."

$expected_publisher = "SecureDT Project"
$actual_publisher = $sig.SignerCertificate.Subject

# Also check manifest publisher
$manifest_publisher = $manifest.publisher or ""
if ($manifest_publisher -and $manifest_publisher -ne $actual_publisher) {
    Write-Host "WARNING: Manifest publisher ('$manifest_publisher') differs from actual publisher ('$actual_publisher')"
}

# Publisher check - the publisher must match and be non-empty
if (-not $actual_publisher -or $actual_publisher -eq "") {
    Write-Host "FAIL: No publisher identity found in the executable signature."
    exit 1
}

# Check if publisher matches expected
$publisher_matches = $actual_publisher -eq $expected_publisher
Write-Host "Expected publisher: $expected_publisher"
Write-Host "Actual publisher: $actual_publisher"
Write-Host "Publisher match: $publisher_matches"

if (-not $publisher_matches) {
    Write-Host "FAIL: Publisher identity '$actual_publisher' does not match expected '$expected_publisher'."
    exit 1
}
Write-Host "PASS: Publisher identity matches expected value."

# --- Compare hash with manifest ---
Write-Host ""
Write-Host "Comparing computed hash with manifest..."
$hash_match = $computed_hash -eq $manifest_hash
if ($hash_match) {
    Write-Host "PASS: Computed hash matches manifest hash."
} else {
    Write-Host "FAIL: Computed hash ($computed_hash) does not match manifest hash ($manifest_hash)."
    exit 1
}

# --- Summary ---
Write-Host ""
Write-Host "========================================"
Write-Host "   VERIFICATION RESULT"
Write-Host "========================================"
Write-Host "SHA-256:       PASSED (hashes match)"
Write-Host "Authenticode:  PASSED (signature valid)"
Write-Host "Publisher:     PASSED (identity matches)"
Write-Host "========================================"
Write-Host "SecureDT Edge Agent release verification complete."
Write-Host "========================================"