<#
.SYNOPSIS
  Authenticode-sign SecureDT Edge Agent release artifacts with a REAL certificate.

.DESCRIPTION
  Requires a genuine code-signing certificate issued by a trusted CA.
  Never uses a self-signed certificate and never claims public trust.
  Never embeds private keys or passwords in source code.
#>
[CmdletBinding()]
param(
  [string]$ExePath = "dist\SecureDT_Edge_Agent.exe",
  [string]$InstallerPath = "",
  [string]$CertificatePath = $env:SECUREDT_CODESIGN_CERT_PATH,
  [string]$CertificateThumbprint = $env:SECUREDT_CODESIGN_CERT_THUMBPRINT,
  [string]$TimestampUrl = $env:SECUREDT_CODESIGN_TIMESTAMP_URL,
  [string]$Description = "SecureDT Edge Agent",
  [string]$DescriptionUrl = "https://github.com/Kailasanathan-06/capstone-project-based-panel"
)
$ErrorActionPreference = "Stop"

function Get-SignTool {
  $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  $kits = Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"
  if (Test-Path $kits) {
    $found = Get-ChildItem $kits -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
      Where-Object { $_.FullName -match "x64" } | Sort-Object FullName -Descending | Select-Object -First 1
    if ($found) { return $found.FullName }
  }
  throw "signtool.exe not found. Install Windows SDK (App Certification Kit / Signing Tools)."
}

if (-not $CertificatePath -and -not $CertificateThumbprint) {
  throw @"
No trusted signing certificate configured.
Provide -CertificatePath <PFX> or -CertificateThumbprint <thumbprint>.
The certificate must be a genuine code-signing certificate issued by a trusted CA.
A self-signed certificate does NOT provide Smart App Control / public publisher trust.
"@
}

$targets = @($ExePath)
if ($InstallerPath) { $targets += $InstallerPath }
$targets = $targets | Where-Object { $_ -and (Test-Path $_) }
if (-not $targets) { throw "No files found to sign." }

$signtool = Get-SignTool
$ts = if ($TimestampUrl) { $TimestampUrl } else { "https://timestamp.digicert.com" }

foreach ($target in $targets) {
  $args = @("sign","/fd","SHA256","/tr",$ts,"/td","SHA256","/d",$Description,"/du",$DescriptionUrl)
  if ($CertificateThumbprint) {
    $args += @("/sha1",$CertificateThumbprint)
  } else {
    $args += @("/f",(Resolve-Path $CertificatePath).Path)
    if ($env:SECUREDT_CODESIGN_CERT_PASSWORD) {
      # Password is read from an environment variable only; never stored in source.
      $args += @("/p",$env:SECUREDT_CODESIGN_CERT_PASSWORD)
    }
  }
  $args += (Resolve-Path $target).Path
  Write-Host "==> Signing $target"
  & $signtool @args
  if ($LASTEXITCODE -ne 0) { throw "signtool failed for $target" }
  & $signtool verify /pa /v (Resolve-Path $target).Path
}

Write-Host "Signing complete. Verify the publisher is the expected trusted certificate subject."
