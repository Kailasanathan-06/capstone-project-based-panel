# Authenticode Code Signing for SecureDT Edge Agent

## Overview

This document describes the production Authenticode signing pipeline for the SecureDT Edge Agent executable and installer. The signing process uses a genuine code-signing certificate issued by a trusted Certificate Authority (CA), ensuring that Windows security features (Smart App Control, SmartScreen) trust the executable.

## Signing Pipeline

### Phase 1: Obtain a Genuine Code-Signing Certificate

1. Purchase a code-signing certificate from a trusted CA:
   - DigiCert, GlobalSign, Sectigo, or other recognized CAs
   - Certificate must match the real software publisher identity
   - The certificate must include the Code Signing EKU (Extended Key Usage)

2. Install the certificate in the Windows certificate store:
   - `CurrentUser\My` or `LocalMachine\My`
   - The private key must be accessible from the build environment

3. Record the certificate thumbprint for the build pipeline.

**Never** use a self-signed certificate for public distribution. Self-signed certificates are rejected by Smart App Control and will cause the executable to be blocked.

### Phase 2: Build the Executable

Build the executable using the production release build script:

```powershell
.\scripts\build_release.ps1 -SourceRevision <git-commit-hash>
```

This produces `dist\SecureDT_Edge_Agent.exe` and generates the release manifest.

### Phase 3: Sign the Executable

Sign the executable with the trusted certificate:

```powershell
.\scripts\sign_release.ps1 -CertThumbprint <thumbprint> -TimestampUrl https://timestamp.digicert.com
```

**What this does:**
- Signs the executable with `signtool sign /fd SHA256 /tr <TSA> /td SHA256`
- Applies a trusted RFC 3161 timestamp from the TSA
- Verifies the signature after signing
- Validates the certificate chain is trusted by the system
- Validates publisher identity
- Validates timestamp is still current
- Regenerates `release/release_manifest.json` with accurate signing data

**Required for each signed binary:** If the certificate is renewed, all binaries must be re-signed. Timestamps applied at signing time keep old signatures valid after certificate expiry (provided the TSA signature remains valid).

### Phase 4: Verify the Signature

Verify the signed executable:

```powershell
# Built into sign_release.ps1 - throws on failure
# Also manually:
Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe
```

**Verification checks:**
- Signature status is "Valid"
- Certificate chain is trusted (rooted to Windows System Root)
- Publisher identity matches the expected software publisher
- Timestamp is valid (TSA certificate not expired)
- SHA-256 hash is recorded and matches the manifest

### Phase 5: Sign the Installer (if applicable)

If building the Inno Setup installer, sign it separately after building:

```powershell
# The sign_release.ps1 script also signs the installer if it exists
.\scripts\sign_release.ps1 -CertThumbprint <thumbprint> -TimestampUrl https://timestamp.digicert.com
```

The installer (`SecureDT_Edge_Agent_Setup.exe`) must be signed with the same certificate and timestamp as the executable.

## Certificate Management

### Renewal

- Monitor the certificate `NotAfter` date
- Renew with the issuing CA before the certificate expires
- After renewal, re-sign all shipped binaries
- Trusted timestamps applied at signing keep old signatures valid after cert expiry

### Revocation

- If the private key is compromised, revoke the certificate with the issuing CA
- Immediately re-sign all artifacts with a new certificate
- Do not use revoked certificates for new releases

### Storage

- Private signing keys must NEVER be committed to the repository
- Certificate thumbprints are stored in build scripts, not certificate data
- Use secure key storage (USB token, cloud HSM) if available

## Verification

After signing, verify the complete chain:

```powershell
# Check signature
Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe

# Check all details
Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe | Format-List Status, StatusMessage, SignerCertificate, TimeStamperCertificate

# Verify publisher
$sig = Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe
$sig.SignerCertificate.Subject

# Check timestamp validity
if ($sig.TimeStamperCertificate) {
    $sig.TimeStamperCertificate.NotAfter -gt (Get-Date)
}
```

## Expected Output

On successful signing, the executable will have:

- **Valid Authenticode signature** from a trusted CA
- **Trusted timestamp** from a Time Stamping Authority
- **Verified publisher identity** matching the certificate subject
- **SHA-256 hash** recorded in the release manifest
- **Smart App Control**: Will allow the executable (if publisher is verified)
- **SmartScreen**: Will show the verified publisher name