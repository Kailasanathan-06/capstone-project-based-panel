# INSTALLATION.md — SecureDT Edge Agent

## Option A — portable exe (development)
1. Copy `SecureDT_Edge_Agent.exe` anywhere writable-by-user (e.g. `%LOCALAPPDATA%\Programs\SecureDT Edge Agent`).
2. Run it: `SecureDT_Edge_Agent.exe register --server http://<SERVER-LAN-IP>:8000 --pairing-code <CODE> --name <PC-NAME>`
3. Approve the device in the SecureDT web UI (MEC Infrastructure → Pending approvals).
4. Run: `SecureDT_Edge_Agent.exe run` (prompts for server IP each launch; Enter keeps last).
   `SecureDT_Edge_Agent.exe status` / `--version` for checks. Ctrl+C = clean shutdown.
Config/logs: `%LOCALAPPDATA%\SecureDT\EdgeAgent\` (`config.json`, `agent.log`). No admin rights needed.

## Option B — installer (production)
Config: `installer\SecureDT_Edge_Agent.iss` (Inno Setup 6, per-user install to
`%LOCALAPPDATA%\Programs\SecureDT Edge Agent`, Start-menu/desktop shortcuts, clean uninstall;
user config under `%LOCALAPPDATA%\SecureDT\EdgeAgent` is preserved on upgrade).
**Status on this build machine: ISCC.exe not installed → installer not yet built.**
```powershell
# install Inno Setup 6 once: https://jrsoftware.org/isdl.php  (or: winget install JRSoftware.InnoSetup)
.\scripts\build_installer.ps1            # -> dist\SecureDT_Edge_Agent_Setup.exe
.\scripts\build_installer.ps1 -Sign      # after CODE_SIGNING.md setup
```
The installer makes no changes to Smart App Control, Defender, WDAC or AppLocker settings.

## Update / uninstall
- Update: run the newer setup over the old install (config preserved), or replace the exe.
- Uninstall: Settings → Apps → SecureDT Edge Agent (or the setup's uninstaller). Logs/config remain for reinstall; delete `%LOCALAPPDATA%\SecureDT\EdgeAgent` to wipe.

## Blocked by an application-control policy?
"An Application Control policy has blocked this file" = the machine enforces
Smart App Control/WDAC/AppLocker and the exe is unsigned/untrusted there.
Legitimate paths only: (a) distribute the Authenticode-signed release, or
(b) ask the machine's administrator to allow-list the signer/publisher in their
policy (on the blocked machine: Event Viewer → CodeIntegrity/Operational, events 3076/3077).
Do NOT disable Smart App Control, add Defender exclusions, or move the exe to a "trusted" folder to evade policy.
