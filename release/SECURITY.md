# Security

## Transport

- `https` is the default and is required for any non-local network.
- TLS certificate verification is always on (`agent_modules/security.py`,
  `VERIFY_SSL = True`). There is no insecure bypass in any code path.
- `http` is available only by explicit operator choice for trusted LAN or
  local development, and the UI warns that it is unencrypted.

## Pairing and credentials

- Pairing codes are short-lived and single-use; the server binds a one-time
  challenge to the caller's source IP and rate-limits failed attempts.
- The pairing code is entered with visible echo on purpose, used once, and is
  never written to disk or logs.
- The server issues the device ID and a random auth token. On Windows the
  device token and DRF token are DPAPI-encrypted at rest; off Windows the config
  file is written with owner-only permissions.
- Credentials are never printed in the UI or included in log lines.

## Execution safety

- Uploaded/received files are never executed.
- Task inputs are downloaded only from the authenticated API, written to a
  `.part` file, SHA-256 verified, then atomically renamed.
- A task is reported `COMPLETED` only after processing actually succeeds;
  failures are reported as `FAILED` with the real error.
- A device must be approved server-side before it can receive tasks.

## Binary integrity

- The EXE is unsigned unless Authenticode-signed with a trusted certificate.
  Windows SmartScreen may warn; verify the published SHA-256 before running.
- Security features (Defender, SmartScreen, Smart App Control) must remain
  enabled. This project does not add antivirus exclusions.
- No packers/UPX are used; `upx=False` in the build spec for transparency.
- Verify a download:
  ```powershell
  Get-FileHash -Algorithm SHA256 .\SecureDT_Edge_Agent.exe
  Get-AuthenticodeSignature .\SecureDT_Edge_Agent.exe
  ```

## Reporting

Report suspected vulnerabilities to the SecureDT project maintainers with a
description, reproduction steps, and affected version.
