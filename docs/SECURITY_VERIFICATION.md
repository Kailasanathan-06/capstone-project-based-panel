# SECURITY_VERIFICATION.md — diagnosis & verification report (actual results)

## Diagnosis (measured on the build machine, 2026-12-07)
| Check | Result |
|---|---|
| `Get-AuthenticodeSignature dist\SecureDT_Edge_Agent.exe` | **NotSigned** (no signer certificate) |
| Version info (old MEC_Agent.exe) | ProductName/FileVersion/CompanyName blank → now populated (SecureDT Edge Agent / 1.0.0.0 / SecureDT Project) |
| Manifest | `requestedExecutionLevel level="asInvoker"` — no admin/UAC elevation |
| Smart App Control state (this PC) | `HKLM\...\CI\Policy VerifiedAndReputablePolicyState = 0` (off on dev PC) |
| CodeIntegrity/Operational (30d) | No SecureDT/MEC block events on this PC (only OS policy refresh 3099/3116) |
| AppLocker/EXE (14d) | No events |
| Defender `Get-MpThreatDetection` | No detection referencing `SecureDT_Edge_Agent.exe` |
| `Start-MpScan` custom scan of new exe | Completed, 0 detections for this file |

**Conclusion:** the two user-visible errors ("Smart App Control blocked…" and
"An Application Control policy has blocked this file") are the same root trust
decision — **unsigned exe with no publisher reputation, denied by Code Integrity
(Smart App Control/WDAC) on the enforcing machine**. They were not reproduced on
this dev PC because SAC is off here; exact policy ID must be read from the blocked
machine's CodeIntegrity log (events 3077/3089), not guessed. Fix = Authenticode
signing with a real CA cert (CODE_SIGNING.md) and/or admin allow-listing by signer.
Rebuilding unsigned does not fix enforced machines — documented honestly, not bypassed.

## Size / dependency trim
87,176,070 → **33,058,149 bytes** by excluding skimage/scipy/torch/sphinx/pygame
(transitively hook-pulled) and bundling only `engine/image_processor.py`.
CLAHE fallback verified: with skimage blocked, `MedicalImageProcessor.process(normalize_clahe)`
on `sample_upload_datasets/chest_xray_scan.png` → `success=True`, `SKIMAGE_AVAILABLE=False` (PIL equalize path).

## Functional tests (actually executed)
- `SecureDT_Edge_Agent.exe --version` → `SecureDT Edge Agent 1.0.0` ✔
- `status` → runs, "Agent not registered" (clean profile) ✔
- Live MEC test vs local backend (fresh `runserver 127.0.0.1:8001`):
  `register` with pairing code → **MEC-003 created (PENDING approval)**;
  `run` → **2 heartbeats recorded in DB**, agent log "Awaiting SERVER APPROVAL" ✔
- Bug found & fixed during test: `mec_manager/views.py` — pairing registration returned
  403 CSRF (SessionAuthentication + `self.action is None` at dispatch). Register/heartbeat
  now use TokenAuthentication (path-inferred action). Verified 201 via test client + exe.
- Not tested: install/uninstall (ISCC absent on this machine), SAC-enforced machine launch,
  signed-build verification (no cert/signtool). No compatibility claim made for those.

## Integrity
SHA-256 of current exe: see RELEASE_CHECKSUMS.txt. Signature: NotSigned (see CODE_SIGNING.md).
Windows security controls were not modified at any point.
