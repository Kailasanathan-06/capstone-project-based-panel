<#
.SYNOPSIS
  SecureDT Edge Agent development build (unsigned).

.DESCRIPTION
  Builds a clean, unsigned development executable from the verified source.
  Does NOT sign binaries or apply timestamps. This build is NOT trusted by
  Windows Smart App Control or SmartScreen and is intended for development
  and testing only.

  Signing is a separate, explicit step using scripts/sign_release.ps1 with a
  genuine trusted code-signing certificate from a public CA.

.VERSION
  1.0.0

.REFERENCES
  - scripts/sign_release.ps1  (production signing with trusted CA cert)
  - requirements-lock.txt     (pinned dependency versions)
#>
[CmdletBinding()]
param(
  [string]$Python = "python",
  [switch]$SkipInstall
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "==> SecureDT Edge Agent development build"
Write-Host "    Source: $root"
& $Python --version

if (-not $SkipInstall) {
  Write-Host "==> Installing pinned build/runtime dependencies"
  & $Python -m pip install --upgrade pip
  & $Python -m pip install -r requirements\edge_agent_windows.txt
}

Write-Host "==> Recording dependency versions"
& $Python -m pip freeze --all > "dist\pinned-dependencies.txt" 2>$null
& $Python -m pip freeze > "dist\dependencies.txt" 2>$null

Write-Host "==> Cleaning prior build outputs"
foreach ($p in @("build\securedt_edge_agent","dist\SecureDT_Edge_Agent.exe","release\SecureDT_Edge_Agent.exe")) {
  if (Test-Path $p) { Remove-Item -Recurse -Force $p }
}

Write-Host "==> Building single-file executable (no UPX, no obfuscation)"
& $Python -m PyInstaller --clean --noconfirm mec_agent.spec

$exe = Join-Path $root "dist\SecureDT_Edge_Agent.exe"
if (-not (Test-Path $exe)) { throw "Build failed: $exe not produced" }

$hash = (Get-FileHash -Algorithm SHA256 $exe).Hash
$hash | Set-Content -Path (Join-Path $root "dist\SecureDT_Edge_Agent.exe.sha256") -Encoding ASCII

$vi = (Get-Item $exe).VersionInfo
$sig = Get-AuthenticodeSignature $exe

Write-Host ""
Write-Host "BUILD COMPLETE (UNSIGNED DEVELOPMENT BUILD)"
Write-Host "  File:      $exe"
Write-Host "  SHA256:    $hash"
Write-Host "  Product:   $($vi.ProductName)"
Write-Host "  Version:   $($vi.ProductVersion)"
Write-Host "  Company:   $($vi.CompanyName)"
Write-Host "  Signature: $($sig.Status) - $($sig.StatusMessage)"
Write-Host ""
Write-Host "IMPORTANT: This build is NOT Authenticode-signed."
Write-Host "Windows Smart App Control / SmartScreen may block unsigned executables."
Write-Host "For a production release, sign with a genuine trusted certificate:"
Write-Host "  .\scripts\sign_release.ps1 -CertificatePath <cert.pfx> -TimestampUrl https://timestamp.digicert.com"