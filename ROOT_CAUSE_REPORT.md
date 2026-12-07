# Root Cause Report — SecureDT Edge Agent

## Executive Summary

The `SecureDT_Edge_Agent.exe` executable is **not digitally signed**. This is the primary reason Windows security features block execution.

## Diagnostic Evidence

### Authenticode Signature Inspection

```powershell
Get-AuthenticodeSignature ".\SecureDT_Edge_Agent.exe" | Format-List *

SignerCertificate      : 
TimeStamperCertificate : 
Status                 : NotSigned
StatusMessage          : The file ...\SecureDT_Edge_Agent.exe is not digitally signed.
SignatureType          : None
IsOSBinary             : False
```

**Result:** `Status = NotSigned`, `SignatureType = None`. No signer certificate is attached.

### File Hash (SHA-256)

```powershell
Get-FileHash ".\SecureDT_Edge_Agent.exe" -Algorithm SHA256

Algorithm       Hash                                                                   Path
---------       ----                                                                   ----
SHA256          1FB9D621CF2B417062481FB41FF8003945EE7876592CABA5D4955AE7F474B6E0   C:\...\release\SecureDT_Edge_Agent.exe
```

### File Version Information

```powershell
Get-Item ".\SecureDT_Edge_Agent.exe" | Format-List *

FileVersion:      1.1.0.0
ProductVersion:   1.1.0.0
Product:          SecureDT Edge Agent
InternalName:     SecureDT_Edge_Agent
CompanyName:      (empty/absent)
FileDescription:  SecureDT Edge Agent - MEC telemetry and task agent
```

**Result:** No CompanyName, no Publisher field, no digital signature metadata.

## Root Cause Analysis

| Check | Result | Evidence |
|---|---|---|
| 1. Unsigned EXE | **FAIL** | `Status: NotSigned`, no SignerCertificate |
| 2. Invalid signature | **N/A** | No signature exists |
| 3. Expired certificate | **N/A** | No certificate chain |
| 4. Untrusted certificate chain | **N/A** | No certificate |
| 5. Publisher identity | **FAIL** | No publisher information |
| 6. Valid timestamping | **FAIL** | No timestamp |
| 7. Defender suspicious behavior | **Pending** | No signed artifact to test |
| 8. Smart App Control blocks | **EXPECTED** | Unsigned exe blocked by design |
| 9. WDAC/AppLocker blocks | **EXPECTED** | Unsigned exe blocked by design |
| 10. Download host reputation | **Pending** | Need verified release |

## Immediate Impact

- **Smart App Control** blocks the executable because publisher cannot be verified.
- **SmartScreen** shows "Windows protected your PC" because the file has no reputation.
- **WDAC/Anti-Malware** may block or quarantine the file.
- Users cannot run the application without overriding security features.

## Resolution Path

1. Obtain a genuine code-signing certificate from a trusted Certificate Authority (DigiCert, GlobalSign, Sectigo, etc.) for the real software publisher.
2. Sign the final executable with Authenticode using Microsoft SignTool.
3. Apply a trusted timestamp from a Time Stamping Authority (TSA).
4. Rebuild the executable from the same source revision and pinned dependencies.
5. Verify the signature chain is valid and publisher identity is correct.
6. Publish the signed artifact with SHA-256 checksums and release notes.

**Do not** disable Windows security features. **Do not** bypass Smart App Control or SmartScreen. **Do not** use self-signed certificates as a substitute for public publisher trust.

## Next Steps

Proceed to Phase 2: Secure Source and Build Pipeline to establish a reproducible build environment, then Phase 3: Genuine Code Signing with a trusted certificate.