# SecureDT MEC Edge Agent 1.3.1 - Release Notes

Build date: 2026-12-10 (UTC)
Executable: `SecureDT_Edge_Agent.exe`
Python 3.13.17 | PyInstaller 6.19.0 | Windows x64 | unsigned

## What changed in 1.3.1

This release targets intermittent "server unreachable / TCP timeout" failures
by making the connection flow diagnostic and tolerant of transient loss.

- **Seven explicit connection stages** (was five), each printing its real
  result:
  1. address validation
  2. local network interface / subnet check (warns if the server is outside
     every local subnet, e.g. a VPN or different Wi-Fi)
  3. TCP connectivity with up to **3 bounded attempts**, a **10 s** timeout,
     and per-attempt SUCCESS/TIMEOUT output
  4. backend health
  5. MEC API availability
  6. HTTP/HTTPS protocol validation
  7. single-use pairing session
- **Never guesses success**: a stage is `[ OK ]` only when the real host or
  server response succeeded; partial/soft conditions show `[WARN]`.
- **Connection-failure menu** instead of dropping to the main menu:
  `[1] Retry  [2] Change Server IP  [3] Change Port  [4] Run Diagnostics  [5] Exit`,
  with a classified error (e.g. `CONNECTION_TIMEOUT`, `CONNECTION_REFUSED`,
  `DNS_RESOLUTION_FAILED`, `HTTP_PROTOCOL_MISMATCH`) and a concrete checklist.
- **Network-change warning** in the SERVER CONNECTION panel when the
  configured server is no longer on a local subnet (DHCP drift/VPN).
- **Diagnostics** now list local IPv4 interfaces and honor the 10 s connect
  timeout.
- Server-side helpers:
  - `run_lan_server.bat` binds `0.0.0.0:8000 --noreload` and prints this
    server's LAN IPv4 addresses.
  - `scripts/diagnose_lan_server.ps1` (read-only) checks listener bind address,
    firewall profiles/rules, routes, and local self-tests.
  - `scripts/allow_lan_port_8000.ps1` (Administrator) adds a scoped inbound
    TCP 8000 rule for `LocalSubnet` without disabling the firewall.

## Carried forward from 1.3.0

- Interactive CMD agent with SERVER CONNECTION panel, visible one-time pairing
  code entry, real registration/approval block, live heartbeat/telemetry/task
  monitoring, and `--headless` mode.
- Dashboard and connection bundle no longer show an expired, unused pairing
  code.
- Transactional registration (`select_for_update`): the pairing code is marked
  used only after the device row is created; failed attempts do not burn codes.
- A fresh single-use challenge is fetched per pairing attempt.

## Security

- TLS certificate verification is always enabled for HTTPS. There is no
  insecure bypass and no silent downgrade to HTTP.
- HTTP is available only by explicit operator selection (trusted LAN/dev) and
  is clearly marked `[WARN]` as unencrypted.
- Pairing challenges are IP-bound, single-use, and rate-limited server-side.
- Credentials live in `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`,
  DPAPI-encrypted on Windows; never printed or logged.
- Task inputs are downloaded over the authenticated API, SHA-256 verified, and
  never executed.
- This build is **unsigned**. Verify the SHA-256 below; SmartScreen or Smart
  App Control may warn. Do not disable security features.

## Verification performed

- Agent unit tests: **23 passed** (address validation, 7-stage connection
  checks, TCP retry classification, pairing normalization, registration
  persistence, heartbeat, storage).
- Django tests: **17 passed** (pairing expiry/transaction + pairing-security +
  task-file), plus 8 download tests.
- EXE smoke test: `--version` reports `SecureDT MEC Edge Agent 1.3.1`; file and
  product version `1.3.1.0`.

## Artifacts and SHA-256

```
b26f45a97db20e5f927b8a99c45989aad23bb1fab094bb3ac5b3e46ed82f8cbc  SecureDT_Edge_Agent.exe
```

`DEVELOPMENT_SOURCE.zip` checksum is listed in `SHA256SUMS.txt`.

## Install

See `INSTALLATION.md`. First run: option [2] to set the server, option [1] to
connect and pair, then approve the device in MEC Infrastructure. If another
computer cannot reach the server, start it with `run_lan_server.bat` on the
server and run `scripts\diagnose_lan_server.ps1` if it still fails.
