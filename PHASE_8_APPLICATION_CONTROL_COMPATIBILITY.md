# Application Control Compatibility for SecureDT Edge Agent

## Overview

This document identifies the exact Windows security policies that may block execution of the SecureDT Edge Agent executable, and how to distinguish between them. It also provides the exact evidence an authorized administrator would need to approve a validly signed application under enforced policy.

## Policy Types and Block Distinction

### 1. Smart App Control

**What it is:** A Windows feature that allows only verified applications to run on Windows 11/10 devices. It blocks executable files that cannot verify their publisher via Authenticode with a trusted Certificate Authority.

**Block signature:**
- "Smart App Control blocked an app that may be unsafe. We blocked SecureDT_Edge_Agent.exe because we could not verify its publisher to confirm it was safe to run."

**When it triggers:**
- The executable is unsigned or has an invalid/untrusted signature
- No valid Authenticode signature from a trusted CA
- Publisher identity cannot be confirmed

**For a validly signed application:**
- Smart App Control **will allow** execution if the executable has a valid Authenticode signature from a trusted CA
- The publisher must match the certificate subject
- The certificate chain must be trusted (rooted to Windows System Root)
- A trusted timestamp must be present

**Evidence for administrator approval (if still blocked despite valid signature):**
- SHA-256 hash of the executable
- Authenticode signature status
- Publisher identity (certificate subject)
- Certificate thumbprint
- Timestamp validity
- Windows version and Smart App Control enabled status

**Administrator approval steps:**
1. Open Windows Security -> App & browser control -> Smart App Control
2. Click "Blocked apps" or "Runtime content"
3. Add the executable hash to the allow list
4. Or use Group Policy: `Computer Configuration -> Administrative Templates -> Windows Components -> Smart App Control -> Allow trusted publisher applications`
5. Provide the publisher, hash, and certificate evidence

### 2. Microsoft Defender SmartScreen

**What it is:** A reputation-based security feature that warns users about files from untrusted sources. It checks the file's reputation based on download count, publisher reputation, and other factors.

**Block signature:**
- "Windows protected your PC" - "Windows prevented running 'SecureDT_Edge_Agent.exe' because it downloaded from the Internet and isn't recognized by Microsoft Edge."
- "The publisher of this file cannot be verified. Your organization might block this app."

**When it triggers:**
- The file has no reputation (newly released)
- The publisher is not recognized by Microsoft
- The file was downloaded from the internet and has not been widely distributed

**For a validly signed application:**
- SmartScreen **will show the verified publisher name** after reputation builds
- Initially may show "Unknown publisher" for new releases
- After several hundred downloads from reputable sources, publisher name appears
- Signing with a trusted CA accelerates reputation building

**Evidence for administrator approval (if still blocked):**
- SHA-256 hash
- Authenticode signature validity
- Publisher certificate details
- Download count and source reputation
- Time since release

**Administrator approval steps:**
1. In SmartScreen, click "More info" -> "Run anyway"
2. Or add the file hash to the allow list via Group Policy
3. Or wait for reputation to build (requires downloads from reputable sources)

### 3. Windows Defender Malware Detection

**What it is:** Real-time protection that detects and blocks malware, potentially unwanted programs, and other threats.

**Block signature:**
- "Windows Defender has blocked this threat" - specific threat name (Trojan, virus, etc.)
- "This file is infected with malware" or "This file is suspicious"

**When it triggers:**
- The executable contains behavior that resembles malware
- Suspicious dependencies or runtime behavior
- Actual virus or malware infection

**For a properly built and signed SecureDT Edge Agent:**
- **No malware detections expected** if:
  - The executable is signed with a trusted CA certificate
  - Dependencies are well-known and pinned (psutil, requests, Pillow, numpy)
  - No packers or obfuscators are used (UPX disabled)
  - The behavior is legitimate (MEC registration, telemetry, task execution)
  - Authenticode signature is valid

**If a malware detection occurs:**
1. **Do not** bypass Windows Defender or add exclusions as a workaround
2. **Investigate** the detection - is it a true positive or false positive?
3. **If false positive**, submit to Microsoft's false-positive reporting process (see Phase 7)
4. **If true positive**, investigate the compromised component and rebuild

**Evidence for administrator approval (if false positive):**
- SHA-256 hash
- Authenticode signature details
- Detection name and category
- Explanation of legitimate functionality
- Submission reference number from Microsoft

### 4. WDAC (Windows Defender Application Control)

**What it is:** A highly restrictive policy that allows only specified applications to run, often used in enterprise and organizational settings. It can block all executables not explicitly allowed.

**Block signature:**
- "Windows has protected your PC because application control software prevents running this application."
- More restrictive than Smart App Control or SmartScreen

**When it triggers:**
- WDAC policy is enforced in the organization
- The executable is not in the allowed list (allowlist)
- Regardless of signature status

**For a validly signed application:**
- WDAC **bypasses signature trust** - the executable must be explicitly in the WDAC allowlist
- Signature trust is irrelevant if WDAC policy doesn't include the file
- This is an organizational policy, not a feature based on signature validity

**Evidence for administrator approval (WDAC allowlist):**
- SHA-256 hash of the executable
- Publisher identity (certificate subject)
- Certificate thumbprint and validity
- Request to add to WDAC allowlist
- Organizational policy change required

**Administrator approval steps:**
1. WDAC is an organizational policy - request allowlist addition from the IT/security team
2. Provide: hash, publisher, certificate details
3. The policy administrator must add the file to the allowlist
4. This is a policy change, not a signature issue

### 5. App Control for Business

**What it is:** A simplified WDAC policy for business editions of Windows 10/11. It manages which applications can run based on publisher and hash.

**Block signature:**
- Similar to WDAC - the executable must be in the allowed list
- May show "App control blocked this application because it isn't allowed to run on this device"

**For a validly signed application:**
- App Control for Business requires the executable to be in the allowlist
- Signature trust may be considered when adding to the allowlist, but is not sufficient alone
- The administrator must explicitly allow the file

**Evidence for administrator approval:**
- SHA-256 hash
- Publisher identity
- Authenticode signature validity
- Certificate details
- Request to add to allowlist

### 6. AppLocker

**What it is:** A policy feature that rules can allow or block executables based on publisher, file hash, or path. More configurable than WDAC but still enforced.

**Block signature:**
- "AppLocker prevented running this executable because it doesn't match any of the established rules."
- Specific rule that was violated

**When it triggers:**
- AppLocker policies are enforced in the organization
- The executable doesn't match any allow rule
- Can be based on publisher, hash, or path

**For a validly signed application:**
- AppLocker **can** be configured to allow by publisher (if the certificate is trusted)
- Or by hash (SHA-256 of the executable)
- Or by path (if the path is in the allowed list)
- Publisher-based rules require the certificate to be trusted on the system

**Evidence for administrator approval:**
- **Publisher-based allowance:**
  - Certificate thumbprint
  - Publisher name (must match certificate subject)
  - Certificate validity and trust status
  - Request to allow publisher

- **Hash-based allowance:**
  - SHA-256 hash of the executable
  - File name (SecureDT_Edge_Agent.exe)
  - Request to allow the hash

- **Path-based allowance:**
  - Full path to the executable
  - Request to allow the path

**Administrator approval steps:**
1. Open Group Policy Management (`gpedit.msc` or Group Policy Manager)
2. Navigate to `Computer Configuration -> Policies -> Windows Settings -> AppLocker -> Executable Rules`
3. Create a new rule:
   - **Publisher rule:** Select the code-signing certificate; allow all files from this publisher
   - **Hash rule:** Browse to the executable and allow its hash
   - **Path rule:** Allow the specific file path
4. Apply the policy and test the executable

**Evidence required by administrator:**
- Publisher rule: Certificate thumbprint, publisher name, certificate validity
- Hash rule: SHA-256 hash (`1FB9D621CF2B417062481FB41FF8003945EE7876592CABA5D4955AE7F474B6E0` for current build, will change after rebuild with same source), file name
- Path rule: Full path to the executable

## Distinguishing Between Policies

| Policy | Block Message | Based On | Can Be Approved By Signature? |
|---|---|---|---|
| **Smart App Control** | "Could not verify its publisher" | Authenticode signature validity | **Yes** - if valid trusted CA sig |
| **SmartScreen** | "Isn't recognized by Microsoft" | Reputation + signature | **Partial** - signature helps, reputation takes time |
| **Windows Defender Malware** | "Threat detected" | Behavior/heuristics | **No** - must resolve detection |
| **WDAC** | "Application control software prevents running" | Allowlist policy | **No** - must add to allowlist |
| **App Control for Business** | "Isn't allowed to run" | Allowlist policy | **Partial** - signature considered but not sufficient |
| **AppLocker** | "Doesn't match any established rules" | Rules (publisher/hash/path) | **Yes** - add appropriate rule |

## Requesting Administrator Approval for a Validly Signed Application

If a validly signed SecureDT Edge Agent executable is blocked by an enforced policy, the authorized administrator needs the following evidence:

### Required Evidence (Minimum)

1. **SHA-256 hash** of the executable
   ```powershell
   Get-FileHash -Algorithm SHA256 .\SecureDT_Edge_Agent.exe
   # Output: <hash value>
   ```

2. **Publisher identity** (from the Authenticode certificate)
   ```powershell
   $sig = Get-AuthenticodeSignature .\SecureDT_Edge_Agent.exe
   $sig.SignerCertificate.Subject
   # Output: "CN=SecureDT Project, O=SecureDT Project" (or similar)
   ```

3. **Certificate thumbprint**
   ```powershell
   $cert = $sig.SignerCertificate
   $cert.Thumbprint
   # Output: <thumbprint value>
   ```

4. **Signature status**
   ```powershell
   Get-AuthenticodeSignature .\SecureDT_Edge_Agent.exe | Format-List Status, StatusMessage
   # Output: Status: Valid, StatusMessage: Good
   ```

5. **Timestamp validity**
   ```powershell
   if ($sig.TimeStamperCertificate) {
       $sig.TimeStamperCertificate.NotAfter -gt (Get-Date)
   }
   # Output: True (if timestamp is still valid)
   ```

6. **Executable file name and path**
   - `SecureDT_Edge_Agent.exe`
   - Typical path: `C:\Program Files\SecureDT\Edge Agent\` or `%LOCALAPPDATA%\Programs\SecureDT Edge Agent\`

### Policy-Specific Evidence

| Policy Type | Additional Evidence Required |
|---|---|
| **Smart App Control** | - Hash + publisher confirmation <br> - May need to add hash to allowlist via "Manage allowed apps" |
| **SmartScreen** | - Hash + download source info <br> - Publisher reputation building info |
| **AppLocker (publisher rule)** | - Certificate thumbprint <br> - Publisher name matching cert subject <br> - Certificate validity period |
| **AppLocker (hash rule)** | - SHA-256 hash <br> - File name and version |
| **AppLocker (path rule)** | - Full executable path <br> - Parent folder path |
| **WDAC** | - Full hash + publisher + cert details <br> - Formal allowlist request <br> - Organizational policy review |

## Does Signing Guarantee Immediate Unrestricted Execution?

**No.** Signing with a trusted CA certificate significantly reduces the likelihood of blocking, but does not guarantee immediate unrestricted execution in all scenarios:

| Scenario | Expected Behavior |
|---|---|
| **Unsigned executable** | Blocked by Smart App Control and SmartScreen |
| **Self-signed or invalid cert** | Blocked by Smart App Control; SmartScreen shows "Unknown publisher" |
| **Valid CA-signed executable (no policy)** | Runs freely on personal Windows 10/11 with default protections |
| **Valid CA-signed + Smart App Control (on)** | Allowed if signature verified (Smart App Control trusted publisher) |
| **Valid CA-signed + SmartScreen (on)** | Initially "Unknown publisher", then shows publisher name after reputation builds |
| **Valid CA-signed + WDAC/AppLocker enforced** | Blocked until added to allowlist (policy, not signature issue) |
| **Valid CA-signed + Defender malware detection** | Blocked until detection resolved (true positive or false positive) |

**Key takeaway:** A valid Authenticode signature from a trusted CA is necessary but not sufficient for unrestricted execution in all organizational environments. WDAC, AppLocker, and Smart App Control may still enforce additional policy requirements. The signature significantly reduces blocking from Smart App Control and accelerates SmartScreen reputation building.

## Summary: Block Resolution Flow

1. **Identify the blocking policy** from the block message
2. **Determine if the executable is signed** with a valid CA certificate
3. **Based on the policy type**, determine the approval path:
   - **Smart App Control:** Provide hash + publisher evidence; may allow via trusted publisher
   - **SmartScreen:** Provide hash; wait for reputation build or request allowlist
   - **Windows Defender Malware:** Investigate; submit false positive if warranted
   - **WDAC/AppLocker/App Control for Business:** Provide hash + publisher + cert evidence; request allowlist addition
4. **Submit the appropriate evidence** to the authorized administrator
5. **Administrator implements the policy change** (allowlist, rule, or exemption)
6. **Test the executable** to confirm it runs successfully