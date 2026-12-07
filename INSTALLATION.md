# Installing SecureDT Edge Agent on Windows

## Overview

This document describes the installation of SecureDT Edge Agent on Windows using the Inno Setup-built installer. The installer is a per-user installation that requires no administrator elevation and does not change Windows security settings.

## Installer Requirements

- **Windows 10 or Windows 11**
- **SecureDT Edge Agent installer** (`SecureDT_Edge_Agent_Setup.exe`)
- **Signed installer** with valid Authenticode signature (for production releases)
- **HTTPS download** from the verified release endpoint

## Installation Steps

### Downloading the Installer

Download the installer from the SecureDT release endpoint over HTTPS:

```powershell
# Example: Using PowerShell to download with integrity verification
$manifest = Invoke-RestMethod -Uri https://<server>/api/app/edge-systems/download-manifest/
$exe_hash = $manifest.sha256

# Download the installer (SHA-256 verified)
$webclient = New-Object System.Net.WebClient
$webclient.DownloadFile("https://<server>/api/app/edge-systems/download-exe/", "SecureDT_Edge_Agent_Setup.exe")

# Verify SHA-256
$computed_hash = (Get-FileHash -Algorithm SHA256 .\SecureDT_Edge_Agent_Setup.exe).Hash
if ($computed_hash -ne $exe_hash) {
    Write-Error "SHA-256 mismatch! Aborting installation."
    exit 1
}
```

Or using the bundle endpoint for the complete package with checksums and instructions.

### Running the Installer

1. **Locate the installer:** `SecureDT_Edge_Agent_Setup.exe`
2. **Run the installer:** Double-click or run from PowerShell:
   ```powershell
   .\SecureDT_Edge_Agent_Setup.exe
   ```
3. **No administrator elevation required:** The installer runs with lowest privileges by default.
4. **Follow the setup wizard:**
   - Click "Next" on the welcome screen
   - Accept the license agreement (if applicable)
   - Choose the installation directory (default: `%LOCALAPPDATA%\Programs\SecureDT Edge Agent`)
   - Choose additional tasks (desktop icon, startup tasks)
   - Click "Install"

### Post-Installation

After installation completes:

1. **Launch the agent:**
   - The agent is automatically added to the start menu
   - Desktop shortcut created (if selected during install)
   - Or launch directly: `%LOCALAPPDATA%\Programs\SecureDT Edge Agent\SecureDT_Edge_Agent.exe`

2. **First-run configuration:**
   - On first launch, the agent prompts for server network IP and pairing code
   - Enter the pairing code from the SecureDT Django admin interface
   - The agent registers with the server and receives a device ID + auth token

3. **Verify installation:**
   - Check the agent is running: `SecureDT_Edge_Agent.exe status`
   - Verify the agent directory: `%LOCALAPPDATA%\SecureDT\EdgeAgent\`
   - Configuration file: `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`

4. **Start the agent:**
   ```powershell
   # Run in background mode
   SecureDT_Edge_Agent.exe run

   # Or check status
   SecureDT_Edge_Agent.exe status
   ```

## Uninstallation

### Using the Installer

1. **Add/Remove Programs:** Find "SecureDT Edge Agent" and click Uninstall
2. **Or run the installer with `/uninstall`:**
   ```powershell
   .\SecureDT_Edge_Agent_Setup.exe /uninstall
   ```

### Manual Uninstallation

1. **Remove the application directory:**
   ```powershell
   Remove-Item -Path "$env:LOCALAPPDATA\Programs\SecureDT Edge Agent" -Recurse -Force
   ```

2. **Remove the config/log directory (optional):**
   ```powershell
   Remove-Item -Path "$env:LOCALAPPDATA\SecureDT\EdgeAgent" -Recurse -Force
   ```

3. **Remove desktop shortcut (if present):**
   ```powershell
   Remove-Item -Path "$env:USERPROFILE\Desktop\SecureDT Edge Agent.lnk" -Force
   ```

4. **Remove start menu shortcut (if present):**
   ```powershell
   Remove-Item -Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\SecureDT Edge Agent.lnk" -Force
   ```

## Upgrading to a New Version

### In-Place Upgrade

1. Download the new installer version
2. Run the new installer - it will upgrade the existing installation
3. The agent will automatically use the new version on next launch

### Fresh Installation

1. Uninstall the existing version (see Uninstallation above)
2. Install the new version (see Installation Steps above)

## Preserving User Settings

User settings are stored in `%LOCALAPPDATA%\SecureDT\EdgeAgent\config.json`. These settings are preserved during upgrade installations. If performing a fresh installation, you must manually transfer the config.json file from the old installation directory to the new one, or re-enter the pairing code and server settings.

## Windows Security Settings

The installer **does not**:
- Add Defender exclusions
- Modify WDAC or AppLocker policies
- Change Windows Firewall settings
- Install system-level drivers or services
- Require administrator privileges

The agent runs with **least-privilege permissions** (lowest) and only accesses:
- `%LOCALAPPDATA%\SecureDT\EdgeAgent\` for configuration and logs
- Outbound HTTPS connections to the SecureDT Django server
- Local system telemetry (CPU, memory, storage) via psutil

## Verifying the Installer Signature

After downloading the installer, verify the Authenticode signature:

```powershell
Get-AuthenticodeSignature .\SecureDT_Edge_Agent_Setup.exe
# Should return "Valid" status
```

If the signature is invalid or the publisher is untrusted, do not run the installer and investigate the signature status.

## Rollback

If the upgrade or installation fails, the Inno Setup installer supports automatic rollback to the previous version if the new installation is incomplete or corrupted.