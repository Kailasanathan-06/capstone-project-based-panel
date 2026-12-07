# SecureDT Edge Agent Security Verification

## Overview

This document describes the security verification process for the SecureDT Edge Agent release. It covers signature verification, publisher identity, SHA-256 integrity, and security gate checks that must all pass before a release is published.

## Verification Gates

### Gate 1: Source Verification

**Required result:** Passed

- Source code is from the verified repository
- No unauthorized modifications
- Commit hash is recorded and verifiable
- Build pipeline uses the correct source revision

**Verification:**
```powershell
# Check git status and commit
git status
git log --oneline -1
```

### Gate 2: Dependency Verification

**Required result:** Passed

- All dependencies are from `requirements-lock.txt` with exact version pins
- No unexpected or unpacked dependencies
- Dependency tree is reproducible

**Verification:**
```powershell
# Check pinned dependencies
Get-Content requirements-lock.txt

# Verify installed packages match
pip freeze --all | Select-String -Pattern "psutil==7.1.3|requests==2.32.5|Pillow==11.1.0|numpy==2.2.1|pyinstaller==6.19.0"
```

### Gate 3: Clean Build

**Required result:** Passed

- Build produced from clean outputs (no stale artifacts)
- PyInstaller `--clean` flag used
- Build outputs match expected structure

**Verification:**
```powershell
# Check build outputs exist
Test-Path dist\SecureDT_Edge_Agent.exe
Test-Path release\SecureDT_Edge_Agent.exe

# Verify clean build (no temporary files)
ls -exclude "build" -exclude "dist" -exclude "release"
```

### Gate 4: Executable Integrity

**Required result:** Passed

- Executable file exists and is a valid PE file
- SHA-256 hash is recorded and deterministic
- File size matches expected values

**Verification:**
```powershell
# Check PE validity
$exe = "dist\SecureDT_Edge_Agent.exe"
if ((Get-Content "$exe").Read(2)) -eq [byte[]]@(0x4D,0x5A) {
    Write-Host "Valid PE executable"
} else {
    Write-Host "Invalid PE executable"
}

# Check SHA-256
Get-FileHash -Algorithm SHA256 $exe

# Check file size
(Get-Item $exe).Length
```

### Gate 5: Authenticode Signature

**Required result:** Valid for production

- Executable is signed with a genuine code-signing certificate
- Signature status is "Valid"
- Signature covers the entire executable file
- No signature re-use from other binaries

**Verification:**
```powershell
# Get Authenticode signature
Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe

# Expected output:
# Status: Valid
# SignerCertificate: subject=CN=SecureDT Project, O=SecureDT Project
# StatusMessage: Good

# If Status -ne "Valid", the release must STOP
if ((Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe).Status -ne "Valid") {
    throw "Signature not valid - release STOPPED"
}
```

### Gate 6: Publisher Identity

**Required result:** Expected publisher

- Publisher identity matches "SecureDT Project"
- Certificate subject matches the expected publisher
- Publisher cannot be "Unknown" or empty

**Verification:**
```powershell
$sig = Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe
$publisher = $sig.SignerCertificate.Subject
Write-Host "Publisher: $publisher"

if (-not $publisher -or $publisher -eq "Unknown") {
    throw "Publisher identity not verified - release STOPPED"
}

if ($publisher -ne "SecureDT Project") {
    throw "Publisher '$publisher' does not match expected 'SecureDT Project' - release STOPPED"
}
```

### Gate 7: Timestamp

**Required result:** Valid

- Trusted timestamp was applied during signing
- TSA certificate is not expired
- Old signatures remain valid after the signing certificate expires (due to timestamp)

**Verification:**
```powershell
$sig = Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe
if ($sig.TimeStamperCertificate) {
    $tsa_valid = $sig.TimeStamperCertificate.NotAfter -gt (Get-Date)
    Write-Host "Timestamp valid until: $($sig.TimeStamperCertificate.NotAfter)"
    Write-Host "Timestamp currently valid: $tsa_valid"
} else {
    Write-Host "FAIL: No timestamp found on the executable"
    exit 1
}

if (-not $tsa_valid) {
    throw "Timestamp is not valid - release STOPPED"
}
```

### Gate 8: SHA-256 Recorded

**Required result:** Recorded

- SHA-256 hash is present in `release_manifest.json`
- Hash matches the actual executable
- Hash is available for client-side verification

**Verification:**
```powershell
# Read manifest SHA-256
$manifest_hash = (Get-Content "release\release_manifest.json" -Encoding UTF8 | ConvertFrom-Json).sha256

# Compute actual SHA-256
$actual_hash = (Get-FileHash -Algorithm SHA256 "dist\SecureDT_Edge_Agent.exe").Hash

if ($manifest_hash -ne $actual_hash) {
    throw "SHA-256 mismatch between manifest and executable - release STOPPED"
}

Write-Host "SHA-256 verified: $actual_hash"
```

### Gate 9: Security Scan

**Required result:** No unresolved detections

- Microsoft Defender scan of the executable
- No critical/malware detections
- Any detections must be investigated and resolved

**Verification:**
```powershell
# Run Microsoft Defender scan
# (Integration with verify_windows_release.ps1)

# Check for any unresolved detections
# If detections exist, they must be resolved before release
```

### Gate 10: Installer Validation

**Required result:** Passed

- Inno Setup installer is built correctly
- Installer signature is valid (if signed)
- Installer meets least-privilege requirements
- No unexpected registry changes or system modifications

**Verification:**
```powershell
# Check installer exists
Test-Path dist\SecureDT_Edge_Agent_Setup.exe

# Verify installer signature (if signed)
Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent_Setup.exe

# Check Inno Setup script configuration
# - PrivilegesRequired=lowest
# - Correct version and publisher
# - Correct output filename
```

### Gate 11: Release Manifest

**Required result:** Generated

- `release/release_manifest.json` exists and is complete
- All required fields are populated
- Manifest is generated from the actual artifact (not fabricated)

**Verification:**
```powershell
Test-Path "release\release_manifest.json" || throw "Release manifest not found"

# Verify manifest contains all required fields
$manifest = Get-Content "release\release_manifest.json" -Encoding UTF8 | ConvertFrom-Json
required_fields = @("application", "version", "filename", "sha256", 
                    "file_size_bytes", "signature_status", "publisher_identity",
                    "authenticode", "build_date", "pe_valid")

foreach ($field in $required_fields) {
    if (-not $manifest.$field) {
        Write-Host "WARNING: Manifest missing field: $field"
    }
}

Write-Host "Release manifest verification complete"
```

## Summary: Release Pass/Fail Criteria

A release may only be published if **all** 11 gates pass:

| Gate | Passes If |
|---|---|
| 1. Source verification | Source is from verified repo |
| 2. Dependency verification | All deps pinned in requirements-lock.txt |
| 3. Clean build | Executable produced from clean PyInstaller build |
| 4. Executable integrity | Valid PE file, hash recorded |
| 5. Authenticode signature | Status is "Valid" |
| 6. Publisher identity | Matches "SecureDT Project" |
| 7. Timestamp | Valid TSA signature |
| 8. SHA-256 recorded | Hash matches manifest |
| 9. Security scan | No unresolved detections |
| 10. Installer validation | Installer built and signed correctly |
| 11. Release manifest | Generated with all fields populated |

**If ANY gate fails:**
- Stop the release immediately
- Explain the exact failure
- Preserve diagnostic logs
- Do not publish the artifact
- Do not mark an unsigned development build as a verified production release

## Unsigned vs Signed Build Comparison

| Verification Item | Unsigned Development Build | Signed Production Build |
|---|---|---|
| Authenticode Status | `UNSIGNED (NotSigned)` | `Valid (Authenticode)` |
| Publisher Identity | `SecureDT Project (unsigned)` | Verified publisher from CA cert |
| Timestamp | None | Trusted TSA timestamp |
| SHA-256 | Recorded but unsigned | Record + signature verified |
| Smart App Control | Blocks execution | Allows (if publisher verified) |
| SmartScreen | "Windows protected your PC" | Shows verified publisher |
| Release classification | "unsigned development build" | "verified signed production release" |