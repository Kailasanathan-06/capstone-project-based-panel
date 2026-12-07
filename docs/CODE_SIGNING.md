# CODE_SIGNING.md — SecureDT Edge Agent Authenticode

## Current status (honest)
**No trusted code-signing certificate is configured on the build machine, and
`signtool.exe` (Windows SDK) is not installed.** Current artifacts in `dist\`/`release\`
are therefore **unsigned development builds**: `Get-AuthenticodeSignature` → `NotSigned`.
Windows Smart App Control / enforced WDAC will likely block them on other machines.
A self-signed certificate would NOT fix this and must not be presented as trusted.

## Signing workflow (ready to use once a real cert exists)
1. Buy an OV/EV code-signing certificate from a trusted CA for your legal publisher identity.
   Keep the private key out of git (PFX in a secret store / HSM). Renew before expiry;
   the RFC3161 timestamp keeps signatures valid after cert expiry.
2. Install Windows SDK (provides `signtool.exe`).
3. Sign exe + installer (SHA-256, DigiCert timestamp):
```powershell
$env:SECUREDT_CODESIGN_CERT_PASSWORD = '<from secret store — never commit>'
.\scripts\sign_windows_release.ps1 -CertificatePath C:\secure\codesign.pfx -TimestampUrl https://timestamp.digicert.com
# or: -CertificateThumbprint <thumbprint of cert in CurrentUser\My>
.\scripts\build_installer.ps1 -Sign
```
The script runs `signtool verify /pa` after signing and throws if no cert is configured.

## Verify
```powershell
Get-AuthenticodeSignature .\dist\SecureDT_Edge_Agent.exe | Format-List *
.\scripts\verify_windows_release.ps1
```
Confirm: `Status: Valid`, signer subject = your certificate subject, timestamp countersignature present.

## What signing does and does not do
- Does: establishes publisher identity + tamper evidence; allows org WDAC admins to allow-list by signer/hash.
- Does NOT guarantee Smart App Control approval — Microsoft reputation/policy still applies to new signers.
- Never invent a publisher, never use another company's certificate, never embed keys/passwords in source.
