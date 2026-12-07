<#
.SYNOPSIS
  Build the SecureDT Edge Agent installer with Inno Setup (ISCC.exe).
  Optional: pass -Sign to sign the installer afterwards via sign_windows_release.ps1.
#>
[CmdletBinding()]
param([switch]$Sign)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$iscc = $null
foreach ($c in @(
  "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
  "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
  (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
)) { if ($c -and (Test-Path $c)) { $iscc = $c; break } }
if (-not $iscc) { throw "ISCC.exe not found. Install Inno Setup 6 (https://jrsoftware.org/isdl.php)." }

& $iscc (Join-Path $root "installer\SecureDT_Edge_Agent.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
$setup = Join-Path $root "dist\SecureDT_Edge_Agent_Setup.exe"
Write-Host "Installer: $setup"
Write-Host "SHA256: $((Get-FileHash -Algorithm SHA256 $setup).Hash)"
if ($Sign) {
  & (Join-Path $PSScriptRoot "sign_windows_release.ps1") -ExePath "dist\SecureDT_Edge_Agent.exe" -InstallerPath $setup
}
