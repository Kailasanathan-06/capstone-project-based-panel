# EDGE_DOWNLOAD_AND_SMARTSCREEN.md — why Edge warns, and the legitimate fix path

## Exact causes (measured, not guessed)

### Problem A — Microsoft Edge download warning
Edge SmartScreen warns/blocks downloads when **several risk signals combine**:

1. **Unsigned executable** — the current build has no Authenticode signature, so there is no identifiable publisher and no reputation history for the file hash. SmartScreen treats “unknown publisher + zero reputation” executables cautiously.
2. **Plain HTTP from a LAN IP** — the panel is normally served by the Django dev server at `http://<LAN-IP>:8000`. A download of an `.exe` over cleartext HTTP from a bare IP address (no domain reputation, no TLS identity) is a classic malware-distribution pattern, so Edge raises an “insecure download” warning independent of the file itself.
3. **Mark-of-the-Web** — Edge tags the downloaded file with a `Zone.Identifier` stream; SmartScreen then evaluates reputation at launch. On Low-reputation files it prompts. This metadata is added by the *browser*, correctly.

Not causes here: the served bytes were intact (correct `Content-Length`, PE content type, hash-verifiable — see §Verification), and Microsoft Defender reports **no detection** for this file hash. Edge did not flag corruption; it flagged *unverifiable provenance*.

### Problem B — Smart App Control execution block
Windows 11 Smart App Control enforces a “verified and reputable” policy: an unsigned, zero-reputation executable is blocked at load time (“could not verify its publisher”). The earlier “An Application Control policy has blocked this file” message is the same Code Integrity denial surfaced differently. On a machine where an organization manages App Control for Business/WDAC, only an administrator can allow-list by signer or hash; that approval must be requested legitimately.

### Problem C — “Application Control policy” on managed PCs
If the PC is organization-managed, check *Microsoft-Windows-CodeIntegrity/Operational* events 3077/3089 for the exact policy ID. The fix path is administrator allow-listing by the (future) signer identity or SHA-256 — never policy modification by the user.

## What was fixed in the repository (2026-12-07)

- **Verified download endpoint** (`datasets/views_pages.py: download_edge_agent_exe`): serves only the canonical `dist/` or `release/SecureDT_Edge_Agent.exe` (stale `MEC_Agent.exe` fallbacks that could serve a different build under this name were removed), checks the MZ/PE header, recomputes SHA-256 and **refuses (503) if it disagrees with `release/release_manifest.json`**, and sends exact `Content-Length`, `application/vnd.microsoft.portable-executable`, `nosniff`, and the SHA-256 as `ETag`.
- **Release verification system**: `python scripts/generate_release_manifest.py` writes `release/release_manifest.json` (hash, size, PE validity, version, dependency versions, Authenticode status queried from Windows — never fabricated) and refreshes `docs/RELEASE_CHECKSUMS.txt` + `dist/*.sha256`. The committed copies previously held a stale hash; they are regenerated from the real artifact.
- **Honest download page**: the Edge System page now shows version, compatibility, publisher, signature status, size, SHA-256 and a checksum-verification guide. It shows a green “Verified signed production release” badge **only** when Authenticode status is `Valid`; the current build correctly displays “Unsigned development build”.
- **Production HTTPS switch**: set `DJANGO_HTTPS=true` behind a TLS reverse proxy in any public deployment (redirect + HSTS + secure cookies in `securedt/settings.py`). Local LAN pairing remains HTTP by design; publishing downloads over HTTP is what triggers Edge warnings.

## What code cannot fix (required external steps)

1. **Buy a trusted-CA code-signing certificate** (OV/EV) for the real publisher identity and sign EXE + installer with `scripts/sign_edge_agent.ps1` (RFC 3161 timestamp included). Until then the build *is* an unsigned development build and both warnings are expected behaviour.
2. **Host downloads over HTTPS on a reputable domain** (or GitHub Releases with versioned tags + checksums). Never label an unsigned artifact a trusted production release.
3. **Build reputation legitimately**: consistent signed releases over time accumulate SmartScreen reputation. A signature alone does not guarantee immediate approval.
4. **False-positive handling**: if Defender/SmartScreen ever flags a *signed, hash-verified* release, collect the detection name, SHA-256, signer and build info, review the source/build, and submit the file through Microsoft’s official security analysis / false-positive submission process. Record the submission; do not claim approval without confirmation, and never modify the binary to evade reputation checks.

## User-side verification (always safe to instruct)

```powershell
Get-FileHash .\SecureDT_Edge_Agent.exe -Algorithm SHA256   # must match RELEASE_CHECKSUMS.txt / release_manifest.json
Get-AuthenticodeSignature .\SecureDT_Edge_Agent.exe        # signer identity, once signed
```
Microsoft Defender scanning can be run on the file from Windows Security without disabling anything (`MpCmdRun -Scan -ScanType 3 -File <path>` for administrators/scripts).
