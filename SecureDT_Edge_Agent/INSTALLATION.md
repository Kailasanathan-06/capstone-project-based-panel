# SecureDT Edge Agent — Installation (source deployment, no EXE)

This agent runs as ordinary Python source through the **official** Python
interpreter. There is no custom `SecureDT_Edge_Agent.exe`, no PyInstaller, no
packer, and nothing here disables Windows security features. If an
organization application-control policy (Smart App Control, WDAC, AppLocker,
…) blocks Python scripts, that policy must be approved through your IT
process — do not try to bypass it; see [SECURITY.md](SECURITY.md).

## 1. Prerequisites

- Windows 10/11 (x64)
- Python **3.10–3.13** from the official website:
  <https://www.python.org/downloads/windows/>
  During setup, tick “Add python.exe to PATH”. The installer detects Python
  itself and will tell you if it is missing or the wrong version; it never
  downloads Python for you.
- Network reachability to the SecureDT backend (LAN IP or `https://` URL).
- A one-time **pairing code** created in the SecureDT web UI
  (MEC Infrastructure page) — only needed for first registration.

## 2. Install

```bat
cd SecureDT_Edge_Agent
install.bat
```

`install.bat` will: check Windows/Python version, create `venv\`, install the
pinned dependencies from `requirements.txt` (PyPI only), create `logs\` and
`data\storage\`, copy `.env.example` to `.env` if missing, validate the
configuration, and probe backend connectivity. It does not register the
device and does not change any Windows security setting.

Edit `.env`:

| Variable | Meaning |
|---|---|
| `SECUREDT_BACKEND_URL` | Backend base URL, e.g. `http://192.168.1.20:8000` or an `https://` URL |
| `SECUREDT_MEC_ID` | Left empty until registration assigns `MEC-XXX`; if set, the agent refuses to run as a different device |
| `SECUREDT_AGENT_VERSION` | Reported to the backend (default `1.2.0`) |
| `SECUREDT_STORAGE_ROOT` | Where assigned files are stored/verified (default `data\storage`) |
| `SECUREDT_HEARTBEAT_INTERVAL` | Heartbeat + telemetry interval, seconds (default `10`) |
| `SECUREDT_TIMEOUT_SECONDS` | Per-request timeout, seconds (default `15`) |
| `SECUREDT_PAIRING_CODE` | One-time pairing code for first registration |
| `SECUREDT_SYSTEM_NAME` | Optional display name (default: hostname) |

Then verify, and register:

```bat
verify_installation.bat
install.bat --register
```

Registration stores the assigned device ID and credentials in
`%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json` (never in this folder, never
in the distribution ZIP). The device starts **PENDING**: approve it in the
SecureDT MEC Infrastructure page before it can receive tasks. Heartbeats
work while pending, so the Digital Twin can already show it connecting.

Optional live check: `verify_installation.bat --live` sends one real
heartbeat after registration.

## 3. Run / stop

```bat
start_agent.bat
```

Runs in the foreground console (`venv\Scripts\python.exe agent.py run
--foreground`); logs stream to the console and to `logs\agent.log`
(rotating). Extra arguments pass through, e.g.
`start_agent.bat --server 192.168.1.20` when the backend IP changed
(hotspot-friendly, same as the original agent).

Stop it with **Ctrl+C** in that console, from another console:

```bat
stop_agent.bat
```

`stop` writes a shutdown-request file that the running agent polls and exits
cleanly (no force-kill, no other Python processes touched).

Other commands (using `venv\Scripts\python.exe agent.py ...`):
`status`, `data`, `view-data --task-id <id>`, `check-config`, `check-backend`.

The original detached-background mode still exists for interactive use
(`python agent.py run` without `--foreground` detaches after the first
acknowledged heartbeat; stop it with `stop_agent.bat`). `start_agent.bat`
deliberately uses the visible foreground mode.

## 3a. Connecting over the LAN (development vs production)

The agent asks for diagnostics before pairing (menu **[7] Run Network
Diagnostics**): IP validation, TCP reachability, backend health,
protocol, TLS, MEC API — each failure is classified
(`CONNECTION_TIMEOUT`, `CONNECTION_REFUSED`, `INVALID_SERVER_CERTIFICATE`,
`HTTP_PROTOCOL_MISMATCH`, …) with a hint. Pairing is not attempted until
the server is actually reachable.

- **Production:** HTTPS only. Serve Django over TLS with a certificate
  valid for the address you enter and trusted by the agent PC (or set
  `REQUESTS_CA_BUNDLE`). Certificate verification is never disabled.
- **Local development:** the repo `run.bat` already starts Django bound
  to `0.0.0.0:8000`, or run manually:
  `python manage.py runserver 0.0.0.0:8000` (development only — plain
  `runserver` without a host binds `127.0.0.1`, reachable only from the
  server PC itself). Then explicitly choose **HTTP development mode**
  in the agent menu ([4] Change Protocol → confirm `DEV`). HTTP is
  plaintext; never use it on untrusted networks.
- On the server PC, confirm the address with `ipconfig` and the bind
  with `netstat -ano | findstr :8000`. On the MEC PC verify reachability
  first: `Test-NetConnection <server-ip> -Port 8000` should show
  `TcpTestSucceeded : True` (that checks TCP only, not TLS/pairing).
- If Windows Firewall blocks the port, allow it narrowly: Windows
  Defender Firewall → Advanced settings → Inbound Rules → New Rule →
  Program → the Python executable running Django → TCP 8000 → **Private
  profile only**. Do not disable the firewall and do not open the port
  on Public networks.
- `ALLOWED_HOSTS`: with `DJANGO_DEBUG` on, any host is accepted; in
  production set `DJANGO_ALLOWED_HOSTS` to your server's hostname/IP.

## 4. Optional: start at logon via Task Scheduler

Only do this explicitly; nothing creates a scheduled task automatically.

1. Open **Task Scheduler** → *Create Task…* (not “Create Basic Task”, so you
   can review settings).
2. **General:** name `SecureDT Edge Agent`; run only when the user is logged
   on; use your normal user account.
3. **Trigger:** *At log on*.
4. **Actions:** Start a program —
   Program: `<this folder>\venv\Scripts\python.exe`,
   Arguments: `agent.py run --foreground`,
   Start in: `<this folder>`.
5. Create it, then test by running it once from Task Scheduler.

To disable/remove: in Task Scheduler, right-click the task → *Disable* or
*Delete*. No service is installed.

## 5. Uninstall / removal

1. Stop the agent (`stop_agent.bat`).
2. If you created the Task Scheduler task, delete it (above).
3. Delete this `SecureDT_Edge_Agent` folder (including `venv\`).
4. Optionally delete `%LOCALAPPDATA%\SecureDT\EdgeAgent` (registration
   credentials + logs) and revoke the device in the SecureDT MEC
   Infrastructure page so it can never be used again.

## 6. Troubleshooting

- **“Python was not found”** — install from <https://www.python.org/downloads/windows/>
  with “Add python.exe to PATH”, then reopen the console and re-run `install.bat`.
- **“Unsupported Python version”** — use 3.10–3.13.
- **Script/Python blocked by Smart App Control or app control** — the policy
  is doing its job. Identify the policy (Event Viewer has the block reason),
  and request approval/entitlement for the official Python interpreter and
  this folder through your organization. This deployment does not bypass,
  disable, or evade application control.
- **Backend unreachable** — check `SECUREDT_BACKEND_URL` (LAN IP changes on
  mobile hotspots), firewall reachability to the backend port, and run
  `venv\Scripts\python.exe agent.py check-backend`.
- **Registration fails** — pairing codes are one-time: generate a fresh one
  in MEC Infrastructure and retry.
- **Device stays PENDING** — approve it in MEC Infrastructure; tasks only go
  to approved, online, non-revoked devices.
- **TLS certificate errors on `https://`** — certificates are always
  verified. Install the proper CA for your backend, or point
  `REQUESTS_CA_BUNDLE` at your CA bundle. Verification is never disabled.

## 7. Distribution ZIP

From this folder (system Python is enough):

```bat
python tools\make_distribution_zip.py
```

Creates `..\SecureDT_Edge_Agent_source.zip` (source + scripts + docs +
`SHA256SUMS.txt` manifest; reproducible: sorted entries, fixed timestamps)
plus a `.sha256` sidecar. It excludes `venv\`, `.env`, logs, stored data and
all credentials. Verify a downloaded ZIP with
`certutil -hashfile SecureDT_Edge_Agent_source.zip SHA256` against the
published digest, then check `SHA256SUMS.txt` inside after extracting.

## 8. Digital Twin behaviour

Once registered/approved and heartbeating, this MEC appears in the SecureDT
Digital Twin with its **real** CPU/RAM/disk/network-latency telemetry, storage
free space, heartbeat freshness and current task — the backend keys
online/offline state off the heartbeat timestamp (30 s timeout by default),
same as with the previous executable agent. Nothing in this agent fabricates
telemetry.
