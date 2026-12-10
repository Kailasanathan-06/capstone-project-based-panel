# SecureDT LAN server diagnostics (read-only)
# Run on the server machine:  powershell -ExecutionPolicy Bypass -File scripts\diagnose_lan_server.ps1
# Nothing is changed by this script.

$ErrorActionPreference = "Continue"
$Port = 8000

function Section($text) {
    Write-Host ""
    Write-Host ("=" * 60) -ForegroundColor Cyan
    Write-Host $text -ForegroundColor Cyan
    Write-Host ("=" * 60) -ForegroundColor Cyan
}

Section "SecureDT LAN server diagnostics"
Write-Host ("Host      : {0}" -f $env:COMPUTERNAME)
Write-Host ("Time      : {0}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
Write-Host ("Port      : {0}" -f $Port)

Section "Local IPv4 interfaces"
try {
    $ips = Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" }
    if (-not $ips) { Write-Host "  (none found)" -ForegroundColor Yellow }
    foreach ($ip in $ips) {
        Write-Host ("  {0}/{1}  iface={2}" -f $ip.IPAddress, $ip.PrefixLength, $ip.InterfaceAlias)
    }
} catch { Write-Host ("  unable to read IP addresses: {0}" -f $_) -ForegroundColor Yellow }

Section "Default route"
try {
    Get-NetRoute -DestinationPrefix "0.0.0.0/0" |
        ForEach-Object { Write-Host ("  via {0} iface={1} metric={2}" -f $_.NextHop, $_.InterfaceAlias, $_.RouteMetric) }
} catch { Write-Host ("  unable to read routes: {0}" -f $_) -ForegroundColor Yellow }

Section "Network category (Public networks can block incoming traffic)"
try {
    Get-NetConnectionProfile | ForEach-Object {
        Write-Host ("  {0}  iface={1}  category={2}" -f $_.Name, $_.InterfaceAlias, $_.NetworkCategory)
    }
} catch { Write-Host ("  unable to read network profiles: {0}" -f $_) -ForegroundColor Yellow }

Section "Listener on port $Port"
$listen = $null
try {
    $listen = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop
} catch { }
if (-not $listen) {
    Write-Host "  NO listener on port $Port - the Django server is not running." -ForegroundColor Red
    Write-Host "  Start it with:  run_lan_server.bat   (binds 0.0.0.0:$Port)" -ForegroundColor Yellow
} else {
    foreach ($conn in $listen) {
        $procName = (Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue).ProcessName
        Write-Host ("  {0}:{1} LISTENING  pid={2} process={3}" -f $conn.LocalAddress, $conn.LocalPort, $conn.OwningProcess, $procName)
        if ($conn.LocalAddress -eq "127.0.0.1") {
            Write-Host "  WARNING: bound to 127.0.0.1 only - other computers CANNOT connect." -ForegroundColor Red
            Write-Host "           Use: python manage.py runserver 0.0.0.0:$Port --noreload" -ForegroundColor Yellow
        }
    }
}

Section "Windows Firewall"
try {
    Get-NetFirewallProfile | ForEach-Object {
        Write-Host ("  {0}: Enabled={1} DefaultInboundAction={2}" -f $_.Name, $_.Enabled, $_.DefaultInboundAction)
    }
    Write-Host ""
    Write-Host "  Inbound allow rules for port $Port (TCP):"
    $portRules = Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow -ErrorAction Stop |
        Where-Object {
            ($_ | Get-NetFirewallPortFilter).LocalPort -eq $Port -or
            ($_ | Get-NetFirewallPortFilter).LocalPort -eq "Any"
        }
    if (-not $portRules) {
        Write-Host "  (no explicit TCP $Port allow rule found)" -ForegroundColor Yellow
        Write-Host "  Fix (Administrator): powershell -ExecutionPolicy Bypass -File scripts\allow_lan_port_8000.ps1" -ForegroundColor Yellow
    } else {
        foreach ($rule in $portRules) {
            Write-Host ("  {0}  profiles={1}" -f $rule.DisplayName, $rule.Profile)
        }
    }
} catch { Write-Host ("  unable to read firewall: {0}" -f $_) -ForegroundColor Yellow }

Section "Self tests (from this server)"
foreach ($ip in ($ips | Select-Object -ExpandProperty IPAddress -Unique)) {
    try {
        $tcp = Test-NetConnection -ComputerName $ip -Port $Port -WarningAction SilentlyContinue
        if ($tcp.TcpTestSucceeded) { Write-Host ("  TCP {0}:{1}  OK" -f $ip, $Port) -ForegroundColor Green }
        else { Write-Host ("  TCP {0}:{1}  FAILED" -f $ip, $Port) -ForegroundColor Red }
    } catch { Write-Host ("  TCP {0}:{1}  error: {2}" -f $ip, $Port, $_) -ForegroundColor Yellow }

    foreach ($scheme in @("http", "https")) {
        try {
            $resp = Invoke-WebRequest -Uri ("{0}://{1}:{2}/api/mec/connected/" -f $scheme, $ip, $Port) `
                -UseBasicParsing -TimeoutSec 8 -ErrorAction Stop
            Write-Host ("  {0} {1}:{2}/api/mec/connected/  HTTP {3}" -f $scheme.ToUpper(), $ip, $Port, $resp.StatusCode) -ForegroundColor Green
        } catch {
            $msg = $_.Exception.Message
            Write-Host ("  {0} {1}:{2}  {3}" -f $scheme.ToUpper(), $ip, $Port, $msg) -ForegroundColor DarkGray
        }
    }
    Write-Host ""
}

Section "Summary"
Write-Host "  If the listener shows 0.0.0.0 and the self tests pass but the MEC"
Write-Host "  still times out, check on the MEC: same Wi-Fi/LAN, no VPN (vgate0),"
Write-Host "  and that the server IP has not changed (DHCP)."
Write-Host ""
