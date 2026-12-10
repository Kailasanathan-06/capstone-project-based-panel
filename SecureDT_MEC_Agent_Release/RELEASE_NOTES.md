# SecureDT MEC Edge Agent 1.3.0 - Release Notes

Build date: 2026-12-10 (UTC)
Executable: `SecureDT_Edge_Agent.exe`
Python 3.13.17 • PyInstaller 6.19.0 • Windows x64 • unsigned

## Highlights

- **New interactive CMD agent** with a compact header and a clear
  SERVER CONNECTION panel (IP, port, protocol, live status).
- **Guided connect flow** with five explicit checks: address, TCP
  connectivity, backend health, MEC API, and secure pairing session.
- **Visible pairing-code entry** (one-time, short-lived, never stored/logged).
- **Real registration block**: assigned MEC device ID, registration status,
  server approval status, token verification, and last acknowledged heartbeat.
- **Live monitoring**: heartbeat, telemetry, and dataset task polling with a
  live status line; Ctrl+C returns to the menu.
- **Headless mode** for scheduled/autostart runs:
  `--headless --server <ip> --port <port> --protocol https --pairing-code <code>`.

## Fixes

- Server no longer displays an expired, unused pairing code. The dashboard and
  connection bundle now return only an unexpired code (or generate a fresh
  one), eliminating the confusing
  "Invalid, expired or already-used pairing code" failure.
- Device registration is now transactional (`select_for_update`), so the
  pairing code is marked used **only after** the device row is created. A
  failed or invalid attempt no longer burns a code or leaves partial rows.
- Each pairing attempt obtains a fresh single-use challenge (the server
  consumes one challenge per registration attempt).
- `--server` loopback addresses are accepted in headless mode for legitimate
  local backends; the interactive UI still avoids silently defaulting to
  localhost.

## Security

- TLS certificate verification is always enabled for HTTPS.
- HTTP is available only by explicit operator selection (trusted LAN/dev),
  with an on-screen warning.
- Pairing challenges are IP-bound, single-use, and rate-limited server-side.
- Credentials are stored in `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`,
  DPAPI-encrypted on Windows; never printed or logged.
- Task inputs are downloaded over the authenticated API, SHA-256 verified, and
  never executed.
- This build is **unsigned**. Verify the SHA-256 below; Windows SmartScreen or
  Smart App Control may warn. Do not disable security features.

## Verification performed

- Agent unit tests: 22 passed (address validation, pairing normalization,
  staged connection checks, registration persistence, heartbeat, storage).
- Django tests: 17 passed, including new pairing expiry/transaction regression
  tests and existing pairing-security and task-file tests.
- End-to-end against a local backend: registered MEC device, 9 verified
  heartbeats, correct PENDING approval status, pairing code consumed once.

## Artifacts and SHA-256

```
6c52705d3face482e07c7a473716f0e164521d26013a01876745cc116ffb3c0f  SecureDT_Edge_Agent.exe
b04bbe8b4954082aa0a2fbdb17110de2e9d7c71e5d49d64c62ac07e1fa35e166  DEVELOPMENT_SOURCE.zip
```

## Install

See `INSTALLATION.md`. First run: option [2] to set the server, option [1] to
connect and pair, then approve the device in MEC Infrastructure.
