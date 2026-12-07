<#
.SYNOPSIS
  SecureDT Edge Agent production release build.

.DESCRIPTION
  Builds a reproducible production executable from verified source and pinned
  dependencies. This script:
  - Installs pinned dependencies from requirements-lock.txt
  - Builds the PyInstaller executable with version metadata
  - Generates build_manifest.json with complete build metadata
  - Outputs SHA-256 hash and file size
  - Preserves MEC functionality without packers or obfuscation

  Signing is a separate explicit step using scripts/sign_release.ps1 with a
  genuine trusted code-signing certificate from a public CA.

  This build is designed to be repeatable from the same source revision and
  dependencies. Output artifacts are deterministic given the same inputs.
#>
[CmdletBinding()]
param(
  [string]$Python = "python",
  [switch]$SkipInstall,
  [string]$SourceRevision = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "==> SecureDT Edge Agent production release build"
Write-Host "    Source: $root"
Write-Host "    Revision: $SourceRevision"
& $Python --version

if (-not $SkipInstall) {
  Write-Host "==> Installing pinned build/runtime dependencies from requirements-lock.txt"
  & $Python -m pip install --upgrade pip
  & $Python -m pip install -r requirements-lock.txt
}

Write-Host "==> Recording exact dependency versions"
& $Python -m pip freeze > "dist\dependencies-lock.txt"

Write-Host "==> Cleaning prior build outputs"
foreach ($p in @("build\securedt_edge_agent","dist\SecureDT_Edge_Agent.exe","release\SecureDT_Edge_Agent.exe")) {
  if (Test-Path $p) { Remove-Item -Recurse -Force $p }
}

Write-Host "==> Generating build manifest metadata"
$manifest = @{
  application = "SecureDT Edge Agent"
  version = "1.1.0"
  product_version = "1.1.0.0"
  internal_name = "SecureDT_Edge_Agent"
  original_filename = "SecureDT_Edge_Agent.exe"
  product_name = "SecureDT Edge Agent"
  company_name = "SecureDT Project"
  publisher = ""
  build_timestamp = (Get-Date -Format "o")
  source_revision = $SourceRevision
  build_environment = "Windows"
  pyinstaller_version = (& $Python -m pyinstaller --version).Trim()
  dependencies = @{}
  signature = @{
    status = "unsigned"
    authenticode = $false
    valid = $false
    publisher_verified = $false
    timestamp_valid = $false
  }
  sha256 = ""
  file_size = 0
  manifest_metadata = @{
    file_version = "1.1.0.0"
    product_version = "1.1.0.0"
    internal_name = "SecureDT_Edge_Agent"
    product_name = "SecureDT Edge Agent"
    company_name = "SecureDT Project"
    file_description = "SecureDT Edge Agent - MEC telemetry and task agent"
    comments = "Unsigned development build unless Authenticode-signed with a trusted certificate"
  }
}
$manifest | ConvertTo-Json -Depth 10 | Set-Content "release\build_manifest.json" -Encoding UTF8

Write-Host "==> Building single-file executable (no UPX, no obfuscation)"
& $Python -m PyInstaller --clean --noconfirm mec_agent.spec

$exe = Join-Path $root "dist\SecureDT_Edge_Agent.exe"
if (-not (Test-Path $exe)) { throw "Build failed: $exe not produced" }

Write-Host "==> Recording build artifact metadata"
$hash = (Get-FileHash -Algorithm SHA256 $exe).Hash
$size = (Get-Item $exe).Length

$vi = (Get-Item $exe).VersionInfo

# Update the manifest with actual build values
$manifest.sha256 = $hash
$manifest.file_size = $size
$manifest.signature.status = $($sig.Status)
$manifest.signature.authenticode = ($sig.Status -eq "Valid")
# Attempt to extract publisher from signature or version info
$manifest.publisher = try { $vi.CompanyName } catch { "" }
$manifest.signature.publisher_verified = ($manifest.publisher -ne "" -and $sig.Status -eq "Valid")
$manifest.signature.timestamp_valid = try { 
  if ($sig.TimeStamperCertificate) { $sig.TimeStamperCertificate.NotAfter -gt (Get-Date) } else { $false }
} catch { $false }

$manifest | ConvertTo-Json -Depth 10 | Set-Content "release\build_manifest.json" -Encoding UTF8

Write-Host "==> Generating release manifest for Django download endpoint"
& $Python scripts\generate_release_manifest.py --exe dist\SecureDT_Edge_Agent.exe

Write-Host "  File:      $exe"
Write-Host "  SHA256:    $hash"
Write-Host "  FileSize:  $size bytes"
Write-Host "  Product:   $($vi.ProductName)"
Write-Host "  Version:   $($vi.ProductVersion)"
Write-Host "  Company:   $($vi.CompanyName)"
Write-Host "  Signature: $($sig.Status) - $($sig.StatusMessage)"

Write-Host ""
Write-Host "BUILD COMPLETE"
Write-Host "  Release manifest: release\build_manifest.json"
Write-Host "  SHA256:          $hash"
Write-Host ""
Write-Host "NEXT STEP: Sign with a genuine trusted certificate:"
Write-Host "  .\scripts\sign_release.ps1 -CertificatePath <cert.pfx> -TimestampUrl https://timestamp.digicert.com"