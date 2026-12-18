# Validation Report

- Date: 2026-12-17
- Total ZIPs: 35
- Validation passed: 35/35 (all_passed=True)

## Checks Per ZIP
| Dataset | ZIP | ZIP opens | testzip OK | expected entry only | no split markers | file count==1 | zip SHA256 matches | source bytes identical | original SHA256 matches | PASS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Dataset_001 | 01_Success_Datasets/Dataset_001.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_002 | 01_Success_Datasets/Dataset_002.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_003 | 01_Success_Datasets/Dataset_003.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_004 | 01_Success_Datasets/Dataset_004.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_005 | 01_Success_Datasets/Dataset_005.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_006 | 01_Success_Datasets/Dataset_006.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_007 | 01_Success_Datasets/Dataset_007.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_008 | 01_Success_Datasets/Dataset_008.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_009 | 01_Success_Datasets/Dataset_009.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_010 | 01_Success_Datasets/Dataset_010.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_011 | 01_Success_Datasets/Dataset_011.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_012 | 01_Success_Datasets/Dataset_012.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_013 | 01_Success_Datasets/Dataset_013.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_014 | 01_Success_Datasets/Dataset_014.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_015 | 01_Success_Datasets/Dataset_015.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_016 | 01_Success_Datasets/Dataset_016.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_017 | 01_Success_Datasets/Dataset_017.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_018 | 01_Success_Datasets/Dataset_018.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_019 | 01_Success_Datasets/Dataset_019.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_020 | 01_Success_Datasets/Dataset_020.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_021 | 01_Success_Datasets/Dataset_021.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_022 | 01_Success_Datasets/Dataset_022.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_023 | 01_Success_Datasets/Dataset_023.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_024 | 01_Success_Datasets/Dataset_024.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_025 | 01_Success_Datasets/Dataset_025.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_026 | 02_Failed_Datasets/Dataset_026.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_027 | 02_Failed_Datasets/Dataset_027.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_028 | 02_Failed_Datasets/Dataset_028.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_029 | 02_Failed_Datasets/Dataset_029.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_030 | 02_Failed_Datasets/Dataset_030.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_031 | 03_Looped_Datasets/Dataset_031.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_032 | 03_Looped_Datasets/Dataset_032.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_033 | 03_Looped_Datasets/Dataset_033.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_034 | 03_Looped_Datasets/Dataset_034.zip | True | True | True | True | 1 | True | True | True | True |
| Dataset_035 | 03_Looped_Datasets/Dataset_035.zip | True | True | True | True | 1 | True | True | True | True |

## Notes
- All ZIPs contain exactly one original file under `Dataset_XXX/<original_filename>`.
- No Local/MEC/Cloud pre-split folders or generated data files were added.
- Original bytes were compared byte-for-byte against the verified local source copies used to build the ZIPs.
- Files were not executed; only archive/hash/byte validation was performed.
