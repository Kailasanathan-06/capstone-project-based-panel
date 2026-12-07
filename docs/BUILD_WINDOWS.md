# BUILD_WINDOWS.md — SecureDT Edge Agent

## Entry point & packaging
- Source: `mec_agent/agent.py` (+ `mec_agent/version.py`, product/version metadata)
- Spec: `mec_agent.spec` — PyInstaller one-file, console, **UPX disabled**, no obfuscation
- Version resource: `installer/file_version_info.txt`; icon: `installer/securedt_edge_agent.ico`
- Manifest: `asInvoker` (no admin elevation requested)
- Writable state: `%LOCALAPPDATA%\SecureDT\EdgeAgent\` (`config.json`, `agent.log`; override `SECUREDT_AGENT_HOME`)

## Pinned dependencies
`requirements/edge_agent_windows.txt`: psutil 7.1.3, requests 2.32.5, Pillow 11.1.0,
numpy 2.2.1, pyinstaller 6.19.0 (Python 3.13 x64 verified).

Excluded on purpose: django/scikit-learn/pandas/torch/sphinx/pygame (unused),
and skimage/scipy — `engine/image_processor.py` falls back to PIL
`ImageOps.equalize()` when skimage is absent (fallback tested, see SECURITY_VERIFICATION.md).

## Build (development, unsigned)
```powershell
.\scripts\build_windows_edge_agent.ps1            # install pinned deps + PyInstaller + SHA256
.\scripts\build_windows_edge_agent.ps1 -SkipInstall
```
Output: `dist\SecureDT_Edge_Agent.exe` (+ `.sha256`). No code is downloaded besides pip packages.

## Production build
Identical clean build, then Authenticode-sign (see CODE_SIGNING.md) and copy to `release\`.
Without a trusted certificate the production artifact is still unsigned and may be
blocked on enforced machines — signing is a required release step, not optional polish.

## Size comparison (measured)
| Build | Bytes |
|---|---|
| Previous `MEC_Agent.exe` | 89,684,451 |
| First `SecureDT_Edge_Agent.exe` (UPX off, whole deps) | 87,176,070 |
| **Current trimmed build** | **33,058,149** |

Reduction came from excluding skimage/scipy/torch/sphinx/pygame transitively pulled
by PyInstaller hooks, and bundling only `engine/image_processor.py` instead of all of `engine/`.
