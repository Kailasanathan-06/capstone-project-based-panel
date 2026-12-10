# Installation

## Requirements

- Windows 10/11 (x64) for the EXE; Python 3.10-3.13 for source runs.
- Network access from this host to the SecureDT backend (default port 8000).
- A valid TLS certificate on the server when using HTTPS.

## From source

1. Install Python 3.10-3.13 (64-bit) and ensure `python` is on `PATH`.
2. Double-click `install_dependencies.bat` (runs `pip install -r requirements.txt`).
3. Double-click `run_development.bat`.

## From the EXE

1. Copy `SecureDT_Edge_Agent.exe` to the target host.
2. Verify its SHA-256 against the release `SHA256SUMS.txt`:
   ```powershell
   Get-FileHash -Algorithm SHA256 .\SecureDT_Edge_Agent.exe
   ```
3. Run the EXE. Because it is unsigned, Windows SmartScreen may warn; confirm
   the publisher/hash before proceeding. Do not disable security features.

## First run

1. `[2] Change Server Address` → enter server IP or hostname, port, protocol.
   - Use **HTTPS** for any non-local network. HTTP is plaintext and only for
     trusted LAN/development use.
2. `[1] Connect to Server` → the agent runs seven checks (address, local network/subnet, TCP with up to 3 attempts, backend health, MEC API, HTTP/HTTPS protocol, pairing session) and then asks for the
   pairing code shown on the dashboard.
3. Approve the device in the SecureDT **MEC Infrastructure** panel. Until then
   the agent reports `PENDING APPROVAL` and receives no tasks.

## Where data lives

- Config/credentials: `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`
  (tokens DPAPI-encrypted on Windows).
- Logs: `%USERPROFILE%\SecureDT\logs\agent.log` (rotated).
- Datasets/results: `%USERPROFILE%\SecureDT` by default
  (override with `SECUREDT_STORAGE_ROOT`).

## If the server cannot be reached

On the server machine:

1. Start the backend with `run_lan_server.bat` (binds `0.0.0.0:8000` and
   prints the LAN IPv4 address to use in the agent).
2. If another computer still cannot connect, run
   `powershell -ExecutionPolicy Bypass -File scripts\diagnose_lan_server.ps1`
   and check that the listener shows `0.0.0.0` (not `127.0.0.1`).
3. Once, as Administrator, allow the port for the local subnet:
   `powershell -ExecutionPolicy Bypass -File scripts\allow_lan_port_8000.ps1`
   (the firewall stays enabled; the port is not exposed to the internet).

On the agent machine, make sure it is on the same Wi-Fi/LAN, no VPN
(e.g. the `vgate0` tunnel) is routing the traffic, and the server's DHCP
address has not changed.
## Uninstall

Stop the agent, then remove the EXE and (optionally) the `%USERPROFILE%\SecureDT`
data folder and the `%LOCALAPPDATA%\SecureDT` config folder. Remove the device
from the dashboard so its token is no longer trusted.
