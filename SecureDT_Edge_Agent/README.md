# SecureDT Edge Agent (source deployment)

MEC edge agent running from **ordinary Python source** under the official
Python interpreter — no custom `.exe`, no PyInstaller. Same functionality as
the original executable agent: pairing-code registration, authenticated
heartbeat/telemetry, server approval, authorized task execution with
verified file transfer into the local storage root, and clean shutdown.

```bat
install.bat            :: create venv, install pinned deps, validate config
verify_installation.bat
install.bat --register :: one-time pairing-code registration (after setting .env)
start_agent.bat        :: run in the foreground console
stop_agent.bat         :: clean shutdown from another console
```

Requires Python 3.10–3.13 from <https://www.python.org/downloads/windows/>.
See [INSTALLATION.md](INSTALLATION.md) and [SECURITY.md](SECURITY.md).

Optional EXE build (same code, CMD menu on double-click):
`build_exe.bat` → `..\dist\SecureDT_Edge_Agent.exe` (unsigned; see
`..\release\RELEASE_NOTES.md`).

Layout: `agent.py` (CLI/runner), `config.py`, `agent_modules/`
(registration, heartbeat, telemetry, storage/network monitors, task client,
security, logging), `engine/image_processor.py` (unchanged from the main
project), `tools/` (verification + reproducible distribution ZIP),
`logs/`, `data/`.
