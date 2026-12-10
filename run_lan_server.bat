@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   SecureDT MEC backend - LAN mode
echo ============================================================
echo.
echo   Local IPv4 addresses on this server:
powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | ForEach-Object { '     ' + $_.IPAddress + '/' + $_.PrefixLength + '   (' + $_.InterfaceAlias + ')' }"
echo.
echo   Binding to 0.0.0.0:8000 so other computers on this LAN can connect.
echo   Use one of the IPv4 addresses above in the agent's server setting.
echo.
echo   If another computer cannot connect:
echo     - run: powershell -ExecutionPolicy Bypass -File scripts\diagnose_lan_server.ps1
echo     - allow the port once (Administrator):
echo         powershell -ExecutionPolicy Bypass -File scripts\allow_lan_port_8000.ps1
echo.
echo   Press Ctrl+C to stop the server.
echo ============================================================
echo.

python manage.py runserver 0.0.0.0:8000 --noreload
set EXITCODE=%ERRORLEVEL%

echo.
echo Server stopped (exit code %EXITCODE%).
endlocal
