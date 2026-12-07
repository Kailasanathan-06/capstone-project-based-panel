# Secure Downloads for SecureDT Edge Agent

## Overview

This document describes the secure download infrastructure for the SecureDT Edge Agent executable and installer. The download endpoint is hosted by the SecureDT Django application and provides verified, integrity-checked artifacts to users.

## Download Endpoints

### Edge Agent Executable Download

**URL:** `GET /api/app/edge-systems/download-exe/`

**Description:** Serves the verified `SecureDT_Edge_Agent.exe` executable with full integrity verification.

**Integrity verification:**
- SHA-256 hash is computed from the actual executable file
- Hash is compared against `release/release_manifest.json`
- If the hash does not match, the endpoint returns HTTP 503 and refuses to serve the file
- This ensures users always receive byte-for-byte identical to the verified release artifact

**Response headers:**
- `Content-Type: application/vnd.microsoft.portable-executable`
- `Content-Length: <actual file size in bytes>`
- `ETag: <SHA-256 hash>` - for client-side verification
- `X-Content-Type-Options: nosniff`
- `X-Authenticode-Signature: <signature status>` - for client verification
- `X-Authenticode-Publisher: <publisher identity>` - for client verification
- `X-Authenticode-Timestamp-Valid: <true|false>` - for client verification

**Security features:**
- Refuses to serve if SHA-256 verification fails (503 response)
- Only serves the exact artifact that matches the manifest
- No unexpected redirects
- Transport security via HTTPS (deployment-level, see Django settings)

### Edge Agent Bundle Download

**URL:** `GET /api/app/edge-systems/download-bundle/`

**Description:** Downloads a ZIP bundle containing:
- `SecureDT_Edge_Agent.exe` (the verified executable)
- `SHA256SUMS.txt` (checksum file)
- `release_manifest.json` (full release metadata)
- `connect_friend_edge.bat` (connection script)
- `README_SETUP.txt` (installation instructions)

**Integrity:** The ZIP includes the SHA-256 checksum of the executable so users can verify after download.

## HTTPS and Deployment

### HTTPS Requirements

All downloads must be served over HTTPS. In the Django deployment:

- `DJANGO_HTTPS` must be enabled in `securedt/settings.py`
- SSL/Termination must occur at the reverse proxy (nginx, Apache) or load balancer
- HTTP Strict Transport Security (HSTS) should be configured
- No mixed content (all resources must load over HTTPS)

### Stable Versioned Release URLs

The download endpoint serves the latest verified release. For versioned releases:

- Use Git tags or release commits to pin specific versions
- The `release_manifest.json` includes `version` and `build_date` fields
- Users can verify they are downloading the correct version by checking the manifest

### Correct MIME Type

The download view sets the correct MIME type:
- `application/vnd.microsoft.portable-executable` for the .exe file
- This helps Windows and download managers correctly identify and handle the file

### Correct Content-Length

The `Content-Length` header is set to the exact file size in bytes:
```python
resp["Content-Length"] = info["size_bytes"]
```
This prevents:
- Content-length mismatch warnings
- Partial or truncated downloads
- Download client errors

### No Unexpected Redirects

The download endpoint does not perform redirects. The file is served directly from the executable path on the server. Any redirect would break the SHA-256 integrity verification chain.

### Complete Downloads

The `FileResponse` with `as_attachment=True` ensures:
- The download is treated as an attachment (prompted for filename)
- The full file is sent without chunked encoding issues
- The `Content-Disposition` header prompts the user to save the file

### Exact Artifact Integrity

The download endpoint verifies exact artifact integrity:

1. **SHA-256 match:** The computed hash of the served file must match the manifest
2. **PE validity:** The first two bytes must be `MZ` (valid PE executable)
3. **Hash in ETag:** The SHA-256 is exposed in the ETag header for client-side verification
4. **No archive wrapping:** The EXE is served byte-for-byte, not wrapped or repacked
5. **No extension changes:** The file is always `SecureDT_Edge_Agent.exe`, never renamed

### SHA-256 Verification

After downloading, users can verify integrity:

```powershell
# Using certutil
certutil -hashfile SecureDT_Edge_Agent.exe SHA256

# Using PowerShell
Get-FileHash .\SecureDT_Edge_Agent.exe -Algorithm SHA256

# Compare with release_manifest.json sha256 field
```

The manifest SHA-256 is the authoritative source for integrity verification.

### Release Version Metadata

Each `release_manifest.json` includes:
- `application`: "SecureDT Edge Agent"
- `version`: "1.1.0" (or current version)
- `filename`: "SecureDT_Edge_Agent.exe"
- `sha256`: the verified hash
- `file_size_bytes`: exact file size
- `build_date`: when the build was produced
- `signature_status`: "Valid" or "UNSIGNED (NotSigned)"
- `publisher_identity`: verified publisher or "unsigned" notice
- `authenticode`: full Authenticode signature details
- `pe_valid`: whether the PE header is valid
- `build_environment`: Python version, platform, PyInstaller version
- `dependency_versions`: pinned dependency versions

### Published Signing Information

When the artifact is signed, the manifest includes:
- `signature_status`: "Valid (Authenticode)"
- `publisher_identity`: the verified publisher name from the certificate
- `authenticode`: full signature details (signer, issuer, timestamp, etc.)
- `release_classification`: "verified signed production release"
- `smart_app_control`: status regarding Smart App Control compatibility

### False Positive Reporting

If Microsoft Defender detects a false positive on a properly signed and verified artifact:

1. **Do not** modify the executable to evade detection
2. **Do not** add Defender exclusions as a workaround
3. Submit the artifact to Microsoft's official false-positive reporting process
4. Track the submission outcome and update the release classification
5. Document any false positives in the release notes

**Microsoft False Positive Reporting:**
- Use the Microsoft Security Intelligence false positive form
- Include the SHA-256 hash, Authenticode details, and build information
- Wait for Microsoft's analysis and classification
- If confirmed as a false positive, update documentation and release notes

### Download Workflow

```powershell
# User downloads the executable
# 1. Client requests /api/app/edge-systems/download-exe/
# 2. Django verifies SHA-256 against release_manifest.json
# 3. If valid, serves the file with correct headers
# 4. Client saves SecureDT_Edge_Agent.exe
# 5. Client verifies:
   certutil -hashfile SecureDT_Edge_Agent.exe SHA256
   # Compare with manifest sha256

# Or with PowerShell:
Get-FileHash .\SecureDT_Edge_Agent.exe -Algorithm SHA256
# Must match release_manifest.json sha256 field
```

## Release Classification

| Classification | Signature Status | Smart App Control | SmartScreen |
|---|---|---|---|
| Verified signed production release | Valid (Authenticode) | Allows execution (verified publisher) | Shows verified publisher |
| unsigned development build | UNSIGNED (NotSigned) | Blocks execution | Shows "Windows protected your PC" |
| Unknown / corrupted | Unknown | Blocks execution | May show error |