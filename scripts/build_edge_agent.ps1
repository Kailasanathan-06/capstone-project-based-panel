<#
.SYNOPSIS
  Reproducible clean build of SecureDT Edge Agent (development executable).
.DESCRIPTION
  Uses the pinned Edge dependencies and the canonical root mec_agent.spec
  (one-file, UPX disabled, version info + icon). Output:
    dist\SecureDT_Edge_Agent.exe
  The output is UNSIGNED unless scripts\sign_edge_agent.ps1 is run with a
  trusted-CA code-signing certificate. An unsigned build will still be
  blocked by Smart App Control on Windows 11 machines where it is enabled;
  rebuilding alone does not change that.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\build_edge_agent.ps1
#>
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

python -c "import psutil, requests, PIL, numpy, PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Edge build dependencies missing. Install with: python -m pip install -r requirements\edge_agent_windows.txt"
}

python -m PyInstaller --clean --noconfirm mec_agent.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$exe = "dist\SecureDT_Edge_Agent.exe"
Get-FileHash $exe -Algorithm SHA256 | Format-List
Get-AuthenticodeSignature $exe | Format-List Status, StatusMessage, SignerCertificate
Write-Host "Built: $exe"
Write-Host "NOTE: unsigned unless signed via scripts\sign_edge_agent.ps1 with a trusted-CA cert."
