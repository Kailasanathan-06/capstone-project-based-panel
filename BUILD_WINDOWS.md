# Building SecureDT Edge Agent on Windows

## Overview

This document describes the reproducible build pipeline for the SecureDT Edge Agent Windows executable. The pipeline produces a standalone single-file executable using PyInstaller, with pinned dependencies and deterministic outputs.

## Prerequisites

- Windows 10 or Windows 11
- Python 3.13.x (64-bit)
- Windows SDK (for signtool.exe)
- Code-signing certificate from a trusted CA (for production releases)
- Git for source revision tracking

## Build Pipeline Scripts

### Development Build (`scripts/build_dev.ps1`)

Builds an unsigned development executable for local testing and development.

```powershell
# Development build - unsigned, for testing only
.\scripts\build_dev.ps1
```

**Output:** `dist\SecureDT_Edge_Agent.exe` (unsigned)
**Note:** This build will be blocked by Smart App Control and SmartScreen.

### Production Build (`scripts/build_release.ps1`)

Builds a production executable from verified source and pinned dependencies.

```powershell
# Production build - unsigned until signed
.\scripts\build_release.ps1 -SourceRevision <git-commit-hash>
```

**Output:** 
- `dist\SecureDT_Edge_Agent.exe` (unsigned, SHA-256 verified)
- `release\build_manifest.json` (build metadata)
- `release\release_manifest.json` (for Django download endpoint)

**The build script:**
1. Installs pinned dependencies from `requirements-lock.txt`
2. Cleans prior build outputs
3. Builds the PyInstaller executable using `mec_agent.spec`
4. Records SHA-256 hash and file size
5. Generates `build_manifest.json` with complete build metadata
6. Calls `generate_release_manifest.py` to generate `release_manifest.json`

### Production Signing (`scripts/sign_release.ps1`)

Signs the final executable with a genuine trusted code-signing certificate.

```powershell
# Production signing with trusted CA certificate
.\scripts\sign_release.ps1 -CertThumbprint <thumbprint> -TimestampUrl https://timestamp.digicert.com
```

**Output:** Signed `SecureDT_Edge_Agent.exe` with valid Authenticode signature and trusted timestamp.
**Prerequisites:** Code-signing certificate thumbprint, signtool.exe on PATH.

## Dependency Management

### Pinned Dependencies (`requirements-lock.txt`)

All Python dependencies are pinned to exact versions. After `pip install -r requirements\edge_agent_windows.txt`, regenerate:

```powershell
python -m pip freeze > requirements-lock.txt
```

**Core dependencies:**
- `psutil==7.1.3` - System telemetry
- `requests==2.32.5` - HTTP client
- `Pillow==11.1.0` - Image processing
- `numpy==2.2.1` - Numerical computing
- `pyinstaller==6.19.0` - Executable builder

### Recording Dependency Versions

After each build, record the exact installed packages:

```powershell
& python -m pip freeze > dist\dependencies-lock.txt
```

## Build Reproducibility

The build is designed to be repeatable from the same source revision and dependencies:

1. **Source revision**: Pin the exact git commit hash via `-SourceRevision`
2. **Dependencies**: Use `requirements-lock.txt` with exact version pins
3. **Build environment**: Clean build outputs before each build (`--clean` flag)
4. **PyInstaller**: Always use `--clean --noconfirm` flags
5. **Output deterministic**: Given the same inputs, the output SHA-256 will be identical

**Repeatable build workflow:**

```powershell
# Clean build from verified source
.\scripts\build_release.ps1 -SourceRevision <commit-hash>

# Sign the release
.\scripts\sign_release.ps1 -CertThumbprint <thumbprint>

# Verify the release
.\scripts\release_gates.ps1
```

## Excluding Unnecessary Dependencies

The PyInstaller spec (`mec_agent/spec`) deliberately excludes heavy dependencies that are not needed in the Edge Agent runtime:

- `django`, `djangorestframework` - Backend framework (server-side only)
- `pandas`, `sklearn`, `scipy` - Data science / ML (not used by agent)
- `matplotlib`, `reportlab`, `channels` - Not required
- `torch`, `torchvision` - Deep learning (not included)
- `pytest`, `sphinx` - Development tools (not for distribution)

## Avoiding Packers and Obfuscation

- UPX packing: **Disabled** (no `upx=True` in spec)
- Runtime obfuscation: **None**
- The executable is a clean PyInstaller bundle with all scripts and data intact
- This ensures Authenticode signature validity and WDAC compatibility

## Preserving MEC Functionality

The build preserves all MEC (Multi-access Edge Computing) functionality:

- Device registration with Django server
- Periodic heartbeat telemetry
- Task polling and execution
- Digital Twin telemetry submission
- Configuration management under `%LOCALAPPDATA%\SecureDT\EdgeAgent`

No MEC-related features are disabled or removed during the build.