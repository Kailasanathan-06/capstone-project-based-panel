# SecureDT Edge Agent — Linux (.deb) installation

Same agent as the Windows EXE/source build: an interactive terminal menu
where you enter the SecureDT server IP/port and a one-time pairing code,
then it registers over **verified HTTPS**, heartbeats telemetry, and
receives authorized tasks into `~/SecureDT/...` with SHA-256 verification.

## Install

```bash
sudo apt install ./securedt-edge-agent_1.2.0_all.deb
```

`apt` resolves the runtime dependencies automatically
(`python3`, `python3-psutil`, `python3-requests`, `python3-pil`,
`python3-numpy`). Architecture is `all` (pure Python source in
`/opt/securedt-edge-agent/`); Python 3.10+ is required.

Remove with `sudo apt remove securedt-edge-agent`
(configuration/data under `~/.local/share/SecureDT` and `~/SecureDT`
belong to your user and are left in place).

## Before first connect

- The SecureDT backend must be updated to this release
  (`python manage.py migrate`, restart backend).
- **HTTPS is required** — certificates are always verified and pairing
  codes are never sent over plaintext HTTP. Serve Django over TLS with a
  certificate valid for the address you will type and trusted by this
  machine. For an internal CA, either trust it system-wide or set
  `REQUESTS_CA_BUNDLE=/path/to/ca.pem` in the environment.
- Generate a pairing code in the dashboard (MEC Infrastructure) right
  before connecting — codes expire after 15 minutes and are single-use.
  Pairing codes are never printed by the agent.

## Run

```bash
securedt-edge-agent            # interactive menu (also: show Applications → SecureDT Edge Agent)
systemctl --user enable --now securedt-edge-agent   # optional: start at login
systemctl --user status securedt-edge-agent
```

In the menu choose **[1] Connect to SecureDT Server**, enter the server
IP/hostname, port, and pairing code. After registration the device is
**PENDING** until an administrator approves it in MEC Infrastructure;
only then does it receive tasks. Stop a foreground run with Ctrl+C
(clean shutdown: stops polling, flushes logs, exits).

Settings come from environment variables (see `.env.example` shipped in
`/opt/securedt-edge-agent/`), e.g. `SECUREDT_BACKEND_URL`,
`SECUREDT_STORAGE_ROOT`, `SECUREDT_HEARTBEAT_INTERVAL`. The service unit
(`/usr/lib/systemd/user/securedt-edge-agent.service`) shows where to set
them persistently with `systemctl --user edit securedt-edge-agent`.

## Data locations (per user)

| What | Where |
|---|---|
| Received task files (timestamped sessions, manifest + transfer report) | `~/SecureDT/<device-id>/<timestamp>_<task-id>/` |
| Logs (rotating) | `~/SecureDT/logs/agent.log` |
| Registration credentials (`config.json`, owner-only 0600) | `${XDG_DATA_HOME:-~/.local/share}/SecureDT/EdgeAgent/` |
| Program source | `/opt/securedt-edge-agent/` |

Revoke the device in MEC Infrastructure to permanently block its
credential, then delete the config folder above to forget it locally.
