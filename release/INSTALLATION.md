# SecureDT Edge Agent (EXE) — installation and use

## Before you start

1. Verify the download: `certutil -hashfile SecureDT_Edge_Agent.exe SHA256`
   must match `SHA256SUMS.txt`. This build is **unsigned**; if Windows
   SmartScreen warns, only continue if you obtained the file from your
   trusted SecureDT source and the checksum matches. Do not disable
   Smart App Control, Defender or app-control policies to run it — if a
   policy blocks it, request approval through your IT process.
2. The SecureDT backend must be updated to this release
   (`python manage.py migrate`, then restart the backend).
3. **HTTPS is required.** The agent only ever connects over verified
   HTTPS — pairing codes are never sent over plaintext HTTP. The server
   certificate must be valid for the address you type (IP or hostname)
   and trusted by this PC:
   - Public deployments: a normal CA-issued certificate in front of
     Django (reverse proxy) — nothing extra needed.
   - LAN/internal CA: serve Django over TLS with your internal server
     certificate, and either install your CA into the machine's trusted
     stores or set the environment variable
     `REQUESTS_CA_BUNDLE` to your CA bundle file before launching.
   - A self-signed certificate for a bare IP will fail verification; the
     agent will stop and explain this rather than connect insecurely.
4. In the SecureDT dashboard (MEC Infrastructure), generate a **pairing
   code**. Codes expire **15 minutes** after generation and are
   single-use — generate one right before connecting.

## Connect

1. Double-click `SecureDT_Edge_Agent.exe`. A CMD window opens with the
   SecureDT menu.
2. Choose **[1] Connect to SecureDT Server**.
3. Enter the server IP address or hostname, the server port, and the
   pairing code (input is masked). Progress steps 1–5 must all succeed:
   address validation → HTTPS connection → pairing validation →
   registration → heartbeat.
4. The device is registered with the ID assigned by the server
   (e.g. `MEC-003`) and shows as **PENDING** until an administrator
   approves it in MEC Infrastructure. Approve it there; only approved
   devices receive tasks. Heartbeat/telemetry already reflect in the
   Digital Twin once the heartbeat is acknowledged.
5. Leave the window open — it polls for authorized tasks, downloads
   assigned files into
   `%USERPROFILE%\SecureDT\<device-id>\<timestamp>_<task-id>\`
   (SHA-256 verified, with `manifest.json` and `transfer_report.json`),
   processes them, and reports results.

Press **CTRL+C** in the window to stop cleanly. Credentials are stored
DPAPI-encrypted in `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`;
logs rotate in `%USERPROFILE%\SecureDT\logs\agent.log`.

## If the connection times out / fails

Use menu **[7] Run Network Diagnostics** first — it pinpoints TCP
reachability, protocol mismatch, TLS, and API availability with exact
error categories, and pairing is not attempted until the server answers.

- **Django bound to localhost only:** plain `runserver` listens on
  `127.0.0.1` — other PCs cannot connect at all. For LAN *development* use
  `python manage.py runserver 0.0.0.0:8000` (the repo `run.bat` already
  binds `0.0.0.0`). Confirm with `netstat -ano | findstr :8000` on the
  server and `Test-NetConnection <server-ip> -Port 8000` on the MEC PC
  (`TcpTestSucceeded : True` = TCP reachable).
- **HTTP development mode:** development Django serves plain HTTP. In the
  agent menu choose **[4] Change Protocol → HTTP** and confirm `DEV` —
  only on a trusted local network; the agent will show a DEVELOPMENT MODE
  warning. Production must use HTTPS with a trusted certificate
  (verification is never disabled). Mis-matched protocol shows up as
  `HTTP_PROTOCOL_MISMATCH` in diagnostics.
- **Firewall:** if TCP times out, allow the Python/Django port (8000)
  through Windows Defender Firewall for the **Private** profile only
  (Inbound Rule → Program → python.exe → TCP 8000 → Private). Never
  disable the firewall.
- The IP/port/protocol you enter are saved immediately and shown in the
  menu header (`Current Server: <ip>:<port>`) — there is no silent
  fallback to `127.0.0.1`. Edit them any time with menu options [2]–[4].
- The pairing code is typed **visibly** by default (you can choose to
  hide it when prompted); it is never written to logs or stored.

## Remove

Stop the agent, delete this EXE (and `%USERPROFILE%\SecureDT` and
`%LOCALAPPDATA%\SecureDT\EdgeAgent` if you want all data/logs gone),
and revoke the device in MEC Infrastructure so its credential can never
be used again.
