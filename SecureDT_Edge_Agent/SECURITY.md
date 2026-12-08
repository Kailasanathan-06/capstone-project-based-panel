# SecureDT Edge Agent — security notes (source deployment)

## What this deployment is (and is not)

- Plain Python source executed by the official Python interpreter in a
  per-folder virtual environment. The source deployment needs no
  executable; `build_exe.bat` can optionally package the same code with
  PyInstaller (`--onefile --console`, no packers/obfuscation). Current
  EXE builds are **unsigned** — see `release/SECURITY.md`.
- It does **not** disable or bypass Smart App Control, SmartScreen,
  Microsoft Defender, or any application-control policy, and it adds no
  antivirus exclusions and changes no Windows security policy. If a managed
  policy blocks Python scripts or this folder, request authorized approval
  for the official Python runtime through your IT process.

## Credentials and configuration

- The one-time pairing code is exchanged at registration for a per-device
  `auth_token` and DRF token. They are stored only in
  `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json` (per-user profile), never
  in the source folder, never in `.env.example` or the distribution ZIP.
- `.env` (copied from `.env.example`) holds non-secret settings; do not put
  real tokens/passwords in it and do not commit it.
- Tokens/passwords/pairing codes are **never printed or logged**; `status`,
  logs and error messages show at most the device ID.
- Revoke a device in MEC Infrastructure to permanently block it; delete
  `config.json` to forget it on this machine.

## Transport and authentication

- Backend communication is authenticated: heartbeat uses the per-device
  body credentials; task pull, task-file download and result reporting
  require the DRF token **plus** `X-MEC-ID`, and the backend only accepts
  them from approved, non-revoked devices.
- TLS certificate verification is always enabled (`VERIFY_SSL = True` in
  `agent_modules/security.py` there is deliberately no opt-out). Use a
  proper CA (or `REQUESTS_CA_BUNDLE`) for `https://` backends. Prefer
  `https://` wherever the backend offers it; `http://` on a trusted LAN is
  supported for development, matching the original agent.

## Task and file handling

- The agent only executes tasks the backend assigned to **its own** device
  ID (checked again agent-side), and only from the authenticated
  `next-task` endpoint — never from unauthenticated input.
- Privacy policy is enforced twice: the backend blocks `LOCAL_ONLY` task
  files for the MEC tier, and the agent itself refuses `LOCAL_ONLY` tasks.
- When a task input is not already present locally, it is downloaded from
  the authenticated `task-file` endpoint, written to `<name>.part` while
  hashing, SHA-256-verified (task `input_checksum` or server header), then
  atomically moved into place with `os.replace`. A failed verification
  deletes the partial file and the task is reported FAILED — never marked
  stored/completed before successful write + verification.
- Capacity is checked before download; received files are **never
  executed** (they are only fed to the medical-image processor or stored).
- Inputs/outputs plus `task.json`/`result.json` are kept under the
  configured storage root with a local `index.json` inventory.

## Logging

- Structured, timestamped logs (console + rotating `logs\agent.log`,
  2 MB × 3) record startup/shutdown, registration, heartbeat failures,
  telemetry, task execution, file transfer/verification and policy
  rejections — with device/task IDs but **no secrets and no medical data
  contents** (file names/sizes only).

## Updating / removing

- Update by replacing this folder's source (keep your `.env`,
  `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`, and `data\storage\`),
  then re-run `install.bat` and `verify_installation.bat`.
- Remove per INSTALLATION.md §5; revoke the device server-side.
