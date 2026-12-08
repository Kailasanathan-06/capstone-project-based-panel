# SecureDT Edge Agent — release notes

## Artifact

- `SecureDT_Edge_Agent.exe` — Windows console (CMD) MEC Edge Agent, v1.2.0
- Size: 25,248,086 bytes
- SHA-256: `a803a2b84d6b7ed460ff3676eee53a1873021308827d09d11e28ee9312e6fb23`
  (see `SHA256SUMS.txt`; verify with `certutil -hashfile SecureDT_Edge_Agent.exe SHA256`)
- **Unsigned build.** No Authenticode certificate was available for this
  build, so no publisher verification is claimed. Windows SmartScreen /
  Smart App Control may warn or block it — see SECURITY.md. Nothing in this
  package disables or bypasses Windows security protections.
- Built with PyInstaller 6.19.0 (`--onefile --console`, not windowed) on
  Python 3.13.17 / Windows 11, from `SecureDT_Edge_Agent/agent.py`
  (reproduce with `SecureDT_Edge_Agent\build_exe.bat`, which builds in a
  clean venv with pinned dependencies).

## What it does

Double-clicking the EXE opens a CMD window with a menu:

1. **Connect to SecureDT Server** — enter server IP/hostname and port, then
   the pairing code (masked input). The agent connects over **verified
   HTTPS only**, requests a single-use pairing challenge, registers the
   device, and starts heartbeat/telemetry and authorized task polling.
2. **View Device Information** — real hostname/OS/CPU/RAM/storage/network data.
3. **Check Connection Status** — live heartbeat acknowledgement + telemetry sample.
4. **Exit**

Backend pairing is now expiry- and challenge-bound (codes expire after
15 minutes by default, are single-use, registration attempts are
rate-limited per IP and audited), credentials are stored DPAPI-encrypted
per user, and received task files land in timestamped session folders
under `%USERPROFILE%\SecureDT\<device>\<timestamp>_<task>\` with
`manifest.json` and `transfer_report.json`, SHA-256-verified before use.

## Test results (actually executed)

| Check | Result |
|---|---|
| EXE launches, CMD menu opens, Exit works | PASS (built EXE, menu → Exit) |
| Menu options Device Information / Status | PASS on the identical source build (same code path); EXE exercised options 1 and 4 directly |
| HTTPS connect + pairing + registration + heartbeat | PASS — built EXE against the real Django backend served over TLS (local test CA), steps 1–5 all SUCCESS, device registered (MEC-003 in test) |
| Pairing code masked / not echoed or logged | PASS — code absent from captured console output |
| Credentials encrypted at rest | PASS — `config.json` tokens start with `dpapi:` (Windows DPAPI) |
| Authorized file transfer + SHA-256 + processing | PASS — EXE downloaded the assigned task image via the authenticated task-file endpoint, processed it, stored input/output + manifest + transfer report; backend task reached COMPLETED |
| Wrong pairing code rejected + audited (no code in audit log) | PASS — `tests.test_mec_pairing_security` |
| Expired pairing code rejected | PASS — `tests.test_mec_pairing_security` |
| Reused pairing code / reused challenge rejected | PASS — `tests.test_mec_pairing_security` |
| Rate limiting after repeated failures (HTTP 429) | PASS — `tests.test_mec_pairing_security` |
| Challenge required and bound to requesting IP | PASS — `tests.test_mec_pairing_security` |
| LAN diagnostics before pairing (refused / timeout / protocol mismatch / bad certificate) | PASS — source agent against closed port, unroutable IP, HTTPS→plain-HTTP Django, and untrusted-cert HTTPS server; each classified (`CONNECTION_REFUSED`, `CONNECTION_TIMEOUT`, `HTTP_PROTOCOL_MISMATCH`, `INVALID_SERVER_CERTIFICATE`) and pairing not attempted |
| Explicit HTTP development mode pairing over LAN | PASS — menu protocol change (DEV confirm) → diagnostics → visible pairing code → registration (PENDING) + heartbeat against HTTP Django on 0.0.0.0:8000; DEVELOPMENT MODE warning shown |
| Wrong pairing code in dev mode | PASS — rejected, code absent from console output, entered server address retained |
| No stale server fallback | PASS — entered IP/port/protocol saved immediately and shown in menu header (`Current Server: host:port`, Protocol) across failures |
| Visible pairing-code input (with optional hide) | PASS — characters visible by default on a terminal; code never logged/echoed to logs |
| Rebuilt EXE diagnostics smoke test | PASS — built EXE menu [7] correctly reports `CONNECTION_REFUSED` for a closed port |
| Ctrl+C shutdown | NOT VERIFIED in the automated harness — a synthetic console Ctrl+C cannot be delivered to a piped, console-less subprocess on Windows. The SIGINT handler and clean stop-event path are installed and were verified live on the source agent via the equivalent clean-shutdown request. |
| Clean-machine (separate Windows 11) install test | NOT DONE — tested on the build/development machine only |
| Smart App Control / SmartScreen behaviour | NOT TESTED and NOT CLAIMED — unsigned build, expect warnings |

Existing backend suites still pass: `tests.test_mec_pairing_security`,
`tests.test_mec_task_file`, `tests.test_api_smoke` (26 tests total).

## Linux package (.deb)

- `securedt-edge-agent_1.2.0_all.deb` — Debian/Ubuntu package
  (Architecture: all, 40,368 bytes), same agent and interactive menu.
- SHA-256: `8aa81487c5fe90c65d16f669368b8df5e6c54082b6a244d1680532daae599d95`
  (also in `SHA256SUMS.txt`; build is reproducible — rebuilds are byte-identical).
- Install: `sudo apt install ./securedt-edge-agent_1.2.0_all.deb`
  (deps via apt: `python3`, `python3-psutil`, `python3-requests`,
  `python3-pil`, `python3-numpy`); run `securedt-edge-agent`.
  See `LINUX_INSTALLATION.md` in the package / repo.
- Validated: `dpkg-deb --info` accepts the package; extracted contents ran
  on Kali Linux (Debian) — Linux paths verified (`~/SecureDT` storage,
  XDG config) and the interactive menu works. A root `dpkg -i` install
  test was not run (no sudo in the test WSL), and the EXE live-pairing
  test above was Windows-only.

## Upgrading the backend

This release expects the matching backend changes in this repository
(pairing expiry/challenge/rate-limit). Run `python manage.py migrate`
after updating, and restart the backend. Pairing codes now expire
15 minutes after generation (generate one right before connecting).
