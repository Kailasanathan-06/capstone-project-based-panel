# SecureDT Edge Agent — Windows release guide

**Product:** `SecureDT_Edge_Agent.exe` (SecureDT Edge Agent, v1.0.0)
**Build:** PyInstaller single-file console app, UPX **disabled**, no obfuscation.
**Source:** `mec_agent/agent.py` + `mec_agent/version.py`. The agent needs no
admin rights: all writable state is under `%LOCALAPPDATA%\SecureDT\EdgeAgent\`
(config `config.json`, log `agent.log`; override with `SECUREDT_AGENT_HOME`).

## Why Windows blocked the old exe

Inspected `dist/MEC_Agent.exe` (previous build):

| Check | Result |
|---|---|
| Authenticode | `Status: NotSigned` — no signer certificate |
| Version info | `ProductName`, `FileVersion`, `CompanyName` all blank |
| Packer | `upx=True` in the old spec (packed exe = common AV/Smart App trigger) |
| Bundling | Whole `engine/` tree bundled (unnecessary Django-adjacent modules) |

Smart App Control blocks apps it "could not verify" — an **unsigned** exe with
no publisher identity is exactly that case. Signing is necessary but **not
sufficient**: Smart App Control also applies Microsoft reputation/policy, so
even a correctly signed first release may be blocked until reputation accrues.
Never disable Smart App Control/SmartScreen or add Defender exclusions.

## Build (unsigned development build)

```powershell
.\scripts\build_windows_edge_agent.ps1          # pinned deps + clean build + SHA256
```

Output: `dist\SecureDT_Edge_Agent.exe` + `dist\SecureDT_Edge_Agent.exe.sha256`.
This build is **unsigned** and Windows may still block it — that is expected
for a development artifact, not a defect to work around by bypassing controls.

Pinned deps: `requirements\edge_agent_windows.txt`
(psutil 7.1.3, requests 2.32.5, Pillow 11.1.0, numpy 2.2.1, pyinstaller 6.19.0,
verified on Python 3.13 x64. Record `pip freeze` after a clean install.)

## Verify before release

```powershell
.\scripts\verify_windows_release.ps1            # SHA256, signature, version info, Defender scan
```

Checks: signature status/signer, version resources, Defender custom scan,
then functional smoke tests — run `--version`, `status`, registration +
heartbeat against the Django backend, task execution, clean Ctrl+C shutdown.

## Signed production release (requires a real certificate)

1. Obtain a code-signing certificate from a trusted CA (OV/EV). Never invent a
   publisher and never ship a self-signed cert as "trusted".
2. Keep the private key out of source control (PFX via env var, thumbprint, or
   HSM/Azure Key Vault). Renew before expiry; timestamping keeps signatures
   valid after cert expiry.
3. Sign exe **and** installer with SHA-256 + trusted timestamp:

```powershell
$env:SECUREDT_CODESIGN_CERT_PASSWORD = '<from secret store, never commit>'
.\scripts\sign_windows_release.ps1 -CertificatePath C:\secure\codesign.pfx `
  -TimestampUrl https://timestamp.digicert.com
.\scripts\build_installer.ps1 -Sign
```

`signtool verify /pa` is run inside the signing script. An EV certificate /
Microsoft partner attestation only helps reputation — no step here claims
Microsoft approval, which cannot be self-attested.

## Installer

`installer\SecureDT_Edge_Agent.iss` (Inno Setup 6) — per-user install to
`%LOCALAPPDATA%\Programs\SecureDT Edge Agent`, Start-menu/desktop shortcuts,
clean uninstall, no admin elevation, no security-setting changes:

```powershell
.\scripts\build_installer.ps1
```

## Install / run

Either run `dist\SecureDT_Edge_Agent.exe` directly, or install
`SecureDT_Edge_Agent_Setup.exe`. First run: enter the Django server LAN IP and
a pairing code (`SecureDT_Edge_Agent.exe register`), approve the device in the
web UI, then `run` for heartbeat + task polling. Logs:
`%LOCALAPPDATA%\SecureDT\EdgeAgent\agent.log`.

## Unsigned dev vs signed prod

| | Unsigned build | Authenticode-signed |
|---|---|---|
| Publisher shown by Windows | Unknown publisher | Certificate subject (your legal identity) |
| Smart App Control | Usually blocks | May still block until reputation builds |
| Tamper evidence | SHA-256 sidecar only (you must publish it out-of-band) | Signed hash + timestamp chain |
| Use | Local dev/testing only | Distribution |
