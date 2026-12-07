# Microsoft Security Reputation for SecureDT Edge Agent

## Overview

This document describes the Microsoft security reputation process for the SecureDT Edge Agent release. It covers how to properly scan the executable with Microsoft Defender, review detections, and handle false positives through official channels.

## Phase 1: Record Artifact Information

Before scanning, record the following artifact information:

### SHA-256 Hash

The authoritative hash of the verified release artifact:

```powershell
# Record the SHA-256 hash
Get-FileHash -Algorithm SHA256 .\SecureDT_Edge_Agent.exe
# Output: 1FB9D621CF2B417062481FB41FF8003945EE7876592CABA5D4955AE7F474B6E0
# (This is the hash of the current unsigned build; will change after signing)
```

### Authenticode Information

Record the Authenticode signature status:

```powershell
# Record Authenticode status (before signing)
Get-AuthenticodeSignature .\SecureDT_Edge_Agent.exe | Format-List Status, StatusMessage, SignerCertificate, TimeStamperCertificate

# Expected for unsigned build:
# Status: NotSigned
# SignerCertificate: N/A
# TimeStamperCertificate: N/A

# After signing with trusted CA:
# Status: Valid
# SignerCertificate: subject=CN=SecureDT Project, O=SecureDT Project
# TimeStamperCertificate: subject=CN=DigiCert Time Stamp CA, O=DigiCert Inc
```

### File Size

```powershell
(Get-Item .\SecureDT_Edge_Agent.exe).Length
# Output: 33061531 (for current unsigned build)
```

## Phase 2: Scan with Microsoft Defender

### Windows Defender SmartScreen Reputation

After the artifact is published with a valid signature, Microsoft Defender SmartScreen will begin to build reputation based on:

- **Number of downloads** from reputable sources
- **Publisher reputation** over time
- **User feedback** (report not malicious submissions)
- **Download duration** and geographical distribution

**For a newly signed release:**
- SmartScreen may initially show "Windows protected your PC" with "Unknown publisher"
- After several hundred downloads from reputable sources, reputation builds
- Publisher name "SecureDT Project" will appear once reputation is established
- This is a gradual process - signing does not guarantee immediate reputation

### Microsoft Defender Scan

Run a full scan of the executable:

```powershell
# Open Windows Security
Start-Process "ms-settings:windowssecurity"

# Or use Windows Defender Command Line
MpCmdRun.exe -Scan -Signature * -File ".\SecureDT_Edge_Agent.exe"

# Alternative: scan using PowerShell
$session = New-Object -ComObject "Microsoft.Windows.SafetyScanner"
# (Platform-dependent; use GUI security scan for production)
```

**Important:** The scan must be run on a Windows 10/11 system with Microsoft Defender enabled.

### Expected Results for a Properly Signed Release

| Scan Type | Expected Result for Signed Artifact |
|---|---|
| Quick scan | No detections (if reputation is good) |
| Full scan | No detections (if no suspicious behavior) |
| Authenticode check | Status: Valid, Publisher: SecureDT Project |
| Timestamp check | Valid (TSA cert not expired) |

### Recording Detections

If any detections are found, record them exactly:

```powershell
# Example detection recording
$detections = MpCmdRun.exe -ListSignatures -File ".\SecureDT_Edge_Agent.exe"
$detections | Format-Table Name, Path, Severity, Action

# Save to file for tracking
$detections | Out-File -Encoding UTF8 "defender_detections.txt"
```

## Phase 3: Review Detections

### Analyze Detection Type

Classify each detection:

| Detection Category | Action |
|---|---|
| **Trojan/Password Stealer/Worm** | Investigate immediately; may indicate compromise |
| **PUP/Potentially Unwanted** | Review dependency behavior; likely false positive for legitimate tool |
| **Riskware** | Review if legitimate use case justifies the classification |
| **False Positive** | Submit to Microsoft for analysis |
| **No threat found** | Continue with release process |

### Common False Positive Triggers for SecureDT Edge Agent

| Potential Trigger | Likelihood | Resolution |
|---|---|---|
| CPU cryptographic benchmark (SHA-256 hashing) | Medium | This is a genuine computational workload; not malware. Explain in false-positive report. |
| Psutil system telemetry | Low | Legitimate system monitoring; no false positive expected |
| requests HTTP client | Low | Standard network library; no false positive expected |
| PyInstaller bundled executable | Medium | Known packer, but UPX is disabled and Authenticode signing resolves this |
| Unknown publisher initially | High | Resolved by obtaining trusted CA code-signing certificate |
| Low-reputation download source | Medium | Always download from verified HTTPS endpoint |

### When to Suspect a False Positive

A false positive is genuinely suspected when:

1. The executable is **properly signed** with a trusted CA code-signing certificate
2. The publisher identity is **verified** ("SecureDT Project")
3. The SHA-256 hash is **recorded and verified**
4. The behavior is **documented and legitimate** (MEC registration, telemetry, task execution)
5. No **obfuscation, packers, or suspicious runtime behavior** are present
6. The dependencies are **pinned and well-known** (psutil, requests, Pillow, numpy)
7. The executable performs **expected MEC functions** (registration, heartbeat, task execution)

If all above conditions are met, a false positive is likely and should be reported to Microsoft.

## Phase 4: Submit False Positive to Microsoft

### Microsoft Security Intelligence False Positive Reporting

If a false positive is genuinely suspected, submit the artifact using Microsoft's official process:

**Submission method:**
- Use the Microsoft Security Intelligence false positive form
- URL: https://www.microsoft.com/en-us/wdsubmission
- Or via the Microsoft Defender Security Center

**Information to include:**
- **SHA-256 hash** of the executable
- **Authenticode signer** (e.g., "SecureDT Project")
- **Publisher identity** from the certificate
- **File name and path**
- **Version** (e.g., "1.1.0.0")
- **Build environment** (Python 3.13, PyInstaller 6.19, Windows 10/11)
- **Description of the software** (MEC device registration, resource monitoring, heartbeat)
- **Why it's a false positive** (detailed explanation of legitimate functionality)
- **Download source** (verified HTTPS endpoint)
- **Release classification** ("verified signed production release")
- **Contact information** (for Microsoft follow-up)

### Submission Process

1. **Visit** the Microsoft false positive submission URL
2. **Sign in** with a Microsoft account (or create one)
3. **Fill in the form** with all artifact information
4. **Upload** the executable file (or provide SHA-256 hash)
5. **Describe** the legitimate functionality and why it's mistakenly detected
6. **Submit** the form
7. **Track** the submission status via the provided reference number

### Expected Timeline

- **Initial acknowledgment:** Within 1-3 business days
- **Microsoft analysis:** 2-4 weeks (varies)
- **Classification:** Microsoft will classify as True Positive, False Positive, or Unresolved
- **Update:** If confirmed as false positive, Microsoft updates Defender definitions
- **Reputation update:** SmartScreen may take additional time to build publisher reputation

### After Submission

```powershell
# Track the submission outcome
# - If confirmed false positive: Update documentation, release notes
# - If unresolved: Continue monitoring, submit additional information if available
# - If true positive: Investigate dependencies and behavior immediately

# Keep records
Write-Host "Submission reference: <provided by Microsoft>"
Write-Host "Classification outcome: <pending/true positive/false positive>"
```

## Phase 5: Reputation Tracking

### Post-Release Reputation Monitoring

After the signed release is published:

1. **Monitor SmartScreen** for publisher reputation changes
2. **Track download numbers** from the HTTPS endpoint
3. **Record any detections** and their resolution
4. **Submit additional false positives** if new detections appear
5. **Update documentation** with any new information

### SmartScreen Reputation Milestones

| Milestone | Expected Timeframe | Action |
|---|---|---|
| **Initial release** | Day 0 | Sign with trusted CA; SmartScreen shows "Unknown publisher" |
| **First 100 downloads** | Within 1 week | Reputation begins building; may still show warning |
| **First 500 downloads** | Within 2 weeks | Publisher name may start appearing |
| **First 1,000 downloads** | Within 1 month | Reputation more established; warnings reduced |
| **Steady usage** | Ongoing | Minimal warnings after reputation is established |

### Do NOT Claim Without Evidence

- **Do not** claim "Smart App Control approved" without a valid trusted-CA signature
- **Do not** claim "SmartScreen approved" without evidence of reputation building
- **Do not** claim "Windows Defender detects nothing" without running an actual scan
- **Do not** claim immediate reputation after signing - it takes time and downloads

### If No Certificate is Available

If no trusted code-signing certificate is available:

- The executable will be blocked by Smart App Control
- SmartScreen will show "Unknown publisher" warnings
- Reputation cannot be established without a verified publisher
- **Action:** Obtain a code-signing certificate from a trusted CA before pursuing production release
- **Do not** claim the unsigned build is "verified" or "approved" by Microsoft security features