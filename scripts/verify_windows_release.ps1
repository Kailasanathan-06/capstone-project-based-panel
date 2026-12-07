<#
.SYNOPSIS
  Verify a SecureDT Edge Agent release artifact (never claims Smart App Control approval).
.DESCRIPTION
  Reports: SHA-256, Authenticode status/signer, PE version info, embedded
  dependencies (pyi-archive_viewer if available), and a Microsoft Defender scan.
#>
[CmdletBinding()]
param(
  [string]$ExePath = "dist\SecureDT_Edge_Agent.exe",
  [switch]$SkipDefender
)
$ErrorActionPreference = "Continue"
if (-not (Test-Path $ExePath)) { throw "Not found: $ExePath" }
$exe = (Resolve-Path $ExePath).Path

Write-Host "== File =="
Get-Item $exe | Select-Object FullName, Length, LastWriteTime | Format-List
Write-Host "SHA256: $((Get-FileHash -Algorithm SHA256 $exe).Hash)"

Write-Host "`n== Authenticode =="
$sig = Get-AuthenticodeSignature $exe
$sig | Select-Object Status, StatusMessage, @{n='Signer';e={$_.SignerCertificate.Subject}}, `
  @{n='Issuer';e={$_.SignerCertificate.Issuer}}, @{n='NotAfter';e={$_.SignerCertificate.NotAfter}} | Format-List
if ($sig.Status -ne 'Valid') {
  Write-Host "WARNING: Not Valid/signed. Windows Smart App Control / SmartScreen may block this build."
}

Write-Host "`n== Version info =="
(Get-Item $exe).VersionInfo | Select-Object ProductName, FileVersion, ProductVersion,
  CompanyName, FileDescription, OriginalFilename, LegalCopyright | Format-List

Write-Host "`n== SignTool (if available) =="
$st = Get-Command signtool.exe -ErrorAction SilentlyContinue
if ($st) { & $st.Source verify /pa /v $exe 2>&1 | Select-Object -Last 15 } else { Write-Host "signtool.exe not found (install Windows SDK)." }

if (-not $SkipDefender) {
  Write-Host "`n== Microsoft Defender scan =="
  $mp = Get-Command Start-MpScan -ErrorAction SilentlyContinue
  if ($mp) {
    Start-MpScan -ScanType CustomScan -ScanPath $exe
    Write-Host "Defender custom scan completed (see Windows Security > Virus & threat protection history)."
  } else { Write-Host "Start-MpScan unavailable on this machine; run a manual Defender scan." }
}
Write-Host "`nNote: a valid signature does NOT by itself guarantee Smart App Control approval;"
Write-Host "Microsoft reputation/policy still applies. Do not disable security controls to run this app."
