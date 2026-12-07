<#
.SYNOPSIS
  Build the SecureDT Edge Agent Inno Setup installer, if Inno Setup is present.
.DESCRIPTION
  Per-user install (PrivilegesRequired=lowest): installs to
  %LOCALAPPDATA%\Programs\SecureDT Edge Agent. Agent config/logs are NOT in
  {app} - the agent writes them to %LOCALAPPDATA%\SecureDT\EdgeAgent - so
  uninstall/update preserves user configuration by default.
  After building, sign dist\SecureDT_Edge_Agent_Setup.exe with
  scripts\sign_edge_agent.ps1.
#>
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) {
    foreach ($p in @("C:\Program Files (x86)\Inno Setup 6\ISCC.exe", "C:\Program Files\Inno Setup 6\ISCC.exe")) {
        if (Test-Path $p) { $iscc = $p; break }
    }
}
if (-not $iscc) { throw "Inno Setup (iscc.exe) not found. Install Inno Setup 6, then re-run. The .iss source is installer\SecureDT_Edge_Agent.iss." }
if (-not (Test-Path "dist\SecureDT_Edge_Agent.exe")) { throw "dist\SecureDT_Edge_Agent.exe missing. Run scripts\build_edge_agent.ps1 first." }

& $iscc "installer\SecureDT_Edge_Agent.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup build failed." }
Get-FileHash "dist\SecureDT_Edge_Agent_Setup.exe" -Algorithm SHA256 | Format-List
Get-AuthenticodeSignature "dist\SecureDT_Edge_Agent_Setup.exe" | Format-List Status, StatusMessage
Write-Host "Installer built. Sign it (and the exe inside it) before public distribution."
