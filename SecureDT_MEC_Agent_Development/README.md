# SecureDT MEC Edge Agent (Development Source)

Interactive Windows console client for the SecureDT MEC backend. It pairs a
workstation or edge node to the server with a one-time pairing code, then sends
verified heartbeats/telemetry and processes assigned medical-image dataset
tasks.

Version: **1.3.1**  •  Executable: `SecureDT_Edge_Agent.exe`

## Quick start

```bat
install_dependencies.bat
run_development.bat
```

On first run:

1. Choose **[2] Change Server Address** and enter the backend IP, port, and
   protocol (HTTPS recommended; HTTP only on a trusted LAN).
2. Choose **[1] Connect to Server**. Seven checks run: address, local network/subnet, TCP (up to 3 attempts),
   backend health, MEC API, protocol, and pairing session.
3. When prompted, type the temporary **pairing code** shown in the SecureDT
   dashboard (visible input, one-time use).
4. The REGISTRATION block shows the assigned **MEC device ID**, approval
   status, and token verification. Approve the device in **MEC Infrastructure**
   to enable dataset tasks.
5. Leave the agent running: heartbeats, telemetry, and task polling continue.
   Press **Ctrl+C** to return to the menu.

Build the EXE:

```bat
build_exe.bat        REM -> ..\dist\SecureDT_Edge_Agent.exe
verify_build.bat     REM hash + version + launch smoke test
```

## Menu

| Option | Action |
|--------|--------|
| 1 | Connect to server (5 checks, pairing, registration, monitoring) |
| 2 | Change server IP / port / protocol (validated, persisted) |
| 3 | Six-stage network diagnostics with failure classification |
| 4 | Device information (host, CPU/RAM, storage, server latency) |
| 5 | Exit |

## Headless / scheduled mode

```bat
SecureDT_Edge_Agent.exe --headless --server 192.168.1.50 --port 8000 ^
    --protocol https --pairing-code SDT-XXXX-XXXX --name Ward-PC-01
```

## What is real (never fabricated)

- Server IP/port/protocol come from operator input and are validated.
- Device ID, auth token, and DRF token are issued by the server at registration.
- Pairing codes expire and are single-use; a challenge is bound to the caller IP.
- Heartbeat values are measured with `psutil`/stdlib; unavailable metrics are 0.
- Task files are downloaded over the authenticated API and SHA-256 verified.
- Approval state is read from the server; PENDING devices receive no tasks.

## Safety

- TLS certificates are **always** verified (`agent_modules/security.py`).
- Credentials are stored in `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`,
  DPAPI-encrypted on Windows. They are never printed or logged.
- Uploaded/received files are never executed.
- The EXE is unsigned unless Authenticode-signed; always verify the published
  SHA-256 before use.

See `docs/` for installation, development, API, and security details.
