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
2. `[1] Connect to Server` → the agent runs seven checks and then asks for the
   pairing code shown on the dashboard.
3. Approve the device in the SecureDT **MEC Infrastructure** panel. Until then
   the agent reports `PENDING APPROVAL` and receives no tasks.

## Where data lives

- Config/credentials: `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`
  (tokens DPAPI-encrypted on Windows).
- Logs: `%USERPROFILE%\SecureDT\logs\agent.log` (rotated).
- Datasets/results: `%USERPROFILE%\SecureDT` by default
  (override with `SECUREDT_STORAGE_ROOT`).

## Uninstall

Stop the agent, then remove the EXE and (optionally) the `%USERPROFILE%\SecureDT`
data folder and the `%LOCALAPPDATA%\SecureDT` config folder. Remove the device
from the dashboard so its token is no longer trusted.
