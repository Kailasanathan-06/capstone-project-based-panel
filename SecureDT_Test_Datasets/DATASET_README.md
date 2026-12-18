# SecureDT Test Datasets (35 Original ZIP Inputs)

Generated: 2026-12-17

## Purpose
This package contains exactly 35 individual ZIP files, each wrapping one original, unmodified public dataset file/archive for SecureDT upload testing. SecureDT must perform extraction, inspection, splitting, and Local/MEC/Cloud distribution after upload. No dataset is pre-split.

## Structure
- `01_Success_Datasets/` Dataset_001-025 (25)
- `02_Failed_Datasets/` Dataset_026-030 (5; valid originals, failures triggered by external config/environment)
- `03_Looped_Datasets/` Dataset_031-035 (5; valid originals, loop/retry scenarios triggered by external config)
- `Dataset_Inventory.csv` / `Dataset_Inventory.json`
- `Test_Scenarios.json` (external test config; not inside dataset ZIPs)
- `SHA256SUMS.txt`
- `VALIDATION_REPORT.md`
- `FINAL_REPORT.md`

## Integrity & Handling Rules
- Original dataset bytes preserved verbatim inside each ZIP (`Dataset_XXX/<original_filename>`).
- No Local/MEC/Cloud split folders inside ZIPs; no generated data rows/files added.
- Do not execute dataset files. Treat downloads/archives as untrusted; extract safely (ZIP Slip checks).
- Some sources have custom/terms-based redistribution language (e.g., NSL-KDD ISCX citation/redistribution terms; PAWS custom terms; CIFAR/GTSRB research terms). Retain attribution/license notices; do not redistribute where terms prohibit.

## Counts
- Total ZIP files: 35
- Success: 25
- Failed: 5
- Looped: 5
- Total original source bytes: 939162197
- Total ZIP bytes: 855725900

## Usage
1. Start SecureDT with configured Local/MEC/Cloud storage.
2. Upload one ZIP from the appropriate category via SecureDT dataset upload.
3. Let SecureDT extract, inspect, split, and distribute per its scheduling/security policy.
4. For failed/looped categories, apply the matching external scenario from `Test_Scenarios.json` (environment/test harness), not by modifying ZIP contents.
5. Verify dashboard/Digital Twin show real states only; no false-success for incomplete transfers.
