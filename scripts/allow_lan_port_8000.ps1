# Allow inbound TCP 8000 for the SecureDT Django server (LAN only).
# MUST be run in an elevated (Administrator) PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\allow_lan_port_8000.ps1
#
# Scope: TCP 8000, Private + Public profiles, RemoteAddress = LocalSubnet.
# It does NOT disable the firewall and does NOT open the port to the internet.

$ErrorActionPreference = "Stop"
$Port = 8000
$RuleName = "SecureDT Django LAN $Port"

$principal = New-Object Security.Principal.WindowsPrincipal(
    [Security.Principal.WindowsIdentity]::GetCurrent()
)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "This script must run as Administrator." -ForegroundColor Red
    Write-Host "Right-click PowerShell -> 'Run as administrator', then:" -ForegroundColor Yellow
    Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\allow_lan_port_8000.ps1" -ForegroundColor Yellow
    exit 1
}

Write-Host "Firewall stays enabled; adding a scoped inbound allow rule." -ForegroundColor Cyan

$existing = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Removing existing rule '$RuleName' before re-creating it..."
    $existing | Remove-NetFirewallRule
}

New-NetFirewallRule `
    -DisplayName $RuleName `
    -Description "SecureDT MEC backend (Django) inbound TCP $Port, local subnet only" `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $Port `
    -Profile Private,Public `
    -RemoteAddress LocalSubnet | Out-Null

Write-Host "Created inbound rule '$RuleName' (TCP $Port, Private/Public, LocalSubnet)." -ForegroundColor Green
Get-NetFirewallRule -DisplayName $RuleName |
    Select-Object DisplayName, Enabled, Direction, Action, Profile |
    Format-List
Write-Host "Verify with: powershell -ExecutionPolicy Bypass -File scripts\diagnose_lan_server.ps1" -ForegroundColor Cyan
