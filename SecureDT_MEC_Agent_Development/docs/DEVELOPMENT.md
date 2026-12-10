# Development

## Layout

```
agent.py                     CMD UI, connect/registration/monitoring flows
config.py                    layered config + DPAPI credential storage
version.py                   product/version constants (single source)
agent_modules/
  api_client.py              authenticated HTTP client + task-file transfer
  connection.py              seven-stage connection checks (with TCP retries)
  pairing.py                 visible pairing-code entry/validation
  registration.py            server address validation + registration
  heartbeat.py               periodic heartbeat loop
  telemetry.py               real psutil/stdlib telemetry
  storage.py                 storage limits, session dirs, local index
  task_client.py             task polling + verified image processing
  logging_config.py          rotating file logging (secrets never logged)
  security.py                TLS-verify flag + task/privacy validation
  network_monitor.py         latency / reachability helpers
engine/image_processor.py    bundled processing engine (unchanged)
tests/                       stdlib unittest suite
```

## Run and test

```bat
run_development.bat
run_tests.bat
```

`run_tests.bat` runs `python -m unittest discover -s tests -v`. Tests mock all
network I/O and never write outside temporary directories.

## Build

```bat
build_exe.bat
verify_build.bat
```

`build_exe.bat` builds `..\dist\SecureDT_Edge_Agent.exe` with PyInstaller
(`upx=False`, `console=True`). `verify_build.bat` prints size, signature status,
SHA-256, version info, and runs `--version` as a smoke test.

## Versioning

Update `version.py` (`VERSION`, `VERSION_TUPLE`) and `version_info.txt`
(`filevers`/`prodvers` and string fields) together. `config.agent_version` must
match `VERSION` so the server records the correct agent version.

## Conventions

- No hard-coded server IPs, device IDs, tokens, or pairing codes.
- No fabricated success messages; every status reflects a real call.
- Keep TLS verification on. Never add certificate bypasses.
- Keep deviations from the bundled `engine/` minimal.
