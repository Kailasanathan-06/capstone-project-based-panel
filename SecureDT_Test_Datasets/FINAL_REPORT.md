# Final Report ? SecureDT 35 Dataset ZIP Inputs

## Summary
- Total ZIP files collected: 35
- Successful dataset count: 25 (Dataset_001?Dataset_025)
- Failed dataset count: 5 (Dataset_026?Dataset_030)
- Looped dataset count: 5 (Dataset_031?Dataset_035)
- Total original data size: 939162197 bytes (895.65 MB)
- Total ZIP package size: 855725900 bytes (816.08 MB)
- Formats: BINETFLOW=1, CSV=5, DATA=1, GZ=4, JSON=1, LOG=1, NPZ=3, PARQUET=4, TXT=2, ZIP=13
- Integrity verification: 35/35 passed
- Missing/unavailable datasets: none for the 35 selected; alternatives were used instead of fabrication (e.g., UCI Wine/Adult added to avoid duplicate/derived NSL-KDD combined).

## Dataset List (name / source)
- Dataset_001 (success, normal_processing): UCI Iris ? https://archive.ics.uci.edu/dataset/53/iris [CC BY 4.0]
- Dataset_002 (success, normal_processing): UCI Bike Sharing Dataset ? https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset [CC BY 4.0]
- Dataset_003 (success, normal_processing): UCI Heart Disease ? https://archive.ics.uci.edu/dataset/45/heart+disease [CC BY 4.0]
- Dataset_004 (success, normal_processing): MIMIC-IV Clinical Database Demo v2.2 ? https://physionet.org/content/mimic-iv-demo/2.2/ [Open Data Commons ODbL 1.0]
- Dataset_005 (success, normal_processing): MNIST Handwritten Digits (NPZ) ? https://huggingface.co/datasets/ylecun/mnist [MNIST terms; free for research/education with citation (MIT per HF card)]
- Dataset_006 (success, normal_processing): BreastMNIST (MedMNIST v2) ? https://zenodo.org/records/10519652 [CC BY 4.0]
- Dataset_007 (success, normal_processing): OrganAMNIST (MedMNIST v2) ? https://zenodo.org/records/10519652 [CC BY 4.0]
- Dataset_008 (success, normal_processing): Diabetes 130-US Hospitals (1999-2008) ? https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008 [CC BY 4.0]
- Dataset_009 (success, normal_processing): Breast Cancer Wisconsin (Original) ? https://archive.ics.uci.edu/dataset/15/breast+cancer+wisconsin+original [CC BY 4.0]
- Dataset_010 (success, normal_processing): Heart Failure Clinical Records ? https://archive.ics.uci.edu/dataset/519/heart+failure+clinical+records [CC BY 4.0]
- Dataset_011 (success, normal_processing): Pima Indians Diabetes Database ? https://archive.ics.uci.edu/ml/datasets/Pima+Indians+Diabetes [CC BY 4.0 (UCI repository terms); attribution required]
- Dataset_012 (success, normal_processing): Water Plant Replay-Attack Network Communications ? https://zenodo.org/records/18405349 [CC BY 4.0]
- Dataset_013 (success, normal_processing): UAV Ground Telemetry for Intrusion Detection ? https://zenodo.org/records/19086193 [CC BY 4.0]
- Dataset_014 (success, normal_processing): AIR4LIFE Dual-Node Air Quality Telemetry ? https://zenodo.org/records/17916455 [CC BY 4.0]
- Dataset_015 (success, normal_processing): NSL-KDD Training Set (KDDTrain+) ? https://www.unb.ca/cic/datasets/nsl.html [ISCX redistribution terms with mandatory citation (Tavallaee et al., 2009)]
- Dataset_016 (success, normal_processing): NSL-KDD Test Set (KDDTest+) ? https://www.unb.ca/cic/datasets/nsl.html [ISCX redistribution terms with mandatory citation (Tavallaee et al., 2009)]
- Dataset_017 (success, normal_processing): IoT-23 CTU-IoT-Malware-Capture-1-1 Conn Log Labeled ? https://www.stratosphereips.org/datasets-iot23 [CC BY 2.0]
- Dataset_018 (success, normal_processing): CTU-13 Capture-46 Virut Botnet Binetflow ? https://www.stratosphereips.org/datasets-ctu13 [CC BY 2.0]
- Dataset_019 (success, normal_processing): AG News Train Split (Hugging Face Parquet) ? https://huggingface.co/datasets/ag_news [Custom/academic use per dataset card; attribution required (Zhang et al., 2015)]
- Dataset_020 (success, normal_processing): MNIST Test Split (Hugging Face Parquet) ? https://huggingface.co/datasets/ylecun/mnist [MIT (per HF dataset card)]
- Dataset_021 (success, normal_processing): Fashion-MNIST Training Images (IDX) ? https://github.com/zalandoresearch/fashion-mnist [MIT]
- Dataset_022 (success, normal_processing): Fashion-MNIST Test Images (IDX) ? https://github.com/zalandoresearch/fashion-mnist [MIT]
- Dataset_023 (success, normal_processing): UCI Appliances Energy Prediction ? https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction [CC BY 4.0]
- Dataset_024 (success, normal_processing): UCI Beijing Multi-Site Air Quality ? https://archive.ics.uci.edu/dataset/501/beijing+multi+site+air+quality+data [CC BY 4.0]
- Dataset_025 (success, normal_processing): UCI ElectricityLoadDiagrams20112014 ? https://archive.ics.uci.edu/dataset/321/electricityloaddiagrams20112014 [CC BY 4.0]
- Dataset_026 (failed, mec_unavailable): SHIoT-DDoS Flow Records (Zenodo) ? https://zenodo.org/records/24514832 [CC BY 4.0]
- Dataset_027 (failed, cloud_unavailable): IoTID20 Packet-Level Flow Labels (Zenodo) ? https://zenodo.org/records/24514832 [CC BY 4.0]
- Dataset_028 (failed, storage_capacity_insufficient): CIFAR-10 Train Split (Hugging Face Parquet) ? https://huggingface.co/datasets/cifar10 [CIFAR terms (non-commercial research with attribution)]
- Dataset_029 (failed, transfer_interruption): GTSRB Training Set (Fixed) ? https://sid.erda.dk/public/archives/daaeac0d7ce1152aea9b61d9f1e19370/published-archive.html [Research/benchmark use; attribution required (Stallkamp et al., IJCNN 2011)]
- Dataset_030 (failed, controlled_processing_failure): CIFAR-100 Train Split (Hugging Face Parquet) ? https://huggingface.co/datasets/cifar100 [CIFAR terms (non-commercial research with attribution)]
- Dataset_031 (looped, repeated_scheduling): UCI Wine Dataset ? https://archive.ics.uci.edu/dataset/109/wine [CC BY 4.0]
- Dataset_032 (looped, duplicate_processing_requests): Fashion-MNIST Test Labels (IDX) ? https://github.com/zalandoresearch/fashion-mnist [MIT]
- Dataset_033 (looped, repeated_transfer_retry): Fashion-MNIST Training Labels (IDX) ? https://github.com/zalandoresearch/fashion-mnist [MIT]
- Dataset_034 (looped, circular_task_dependency): PAWS-Wiki Labeled Final Sample (80 pairs) ? https://huggingface.co/datasets/google-research-datasets/paws [Custom terms ('other'); free use with acknowledgement, AS IS]
- Dataset_035 (looped, retry_limit_and_timeout): UCI Adult (Census Income) Dataset ? https://archive.ics.uci.edu/dataset/2/adult [CC BY 4.0]

## Test Scenarios Configured (external)
`Test_Scenarios.json` maps all 35 IDs to category/scenario. It is outside ZIPs.
- Success: normal_processing (SecureDT performs split/distribution under configured healthy environment).
- Failed: mec_unavailable, cloud_unavailable, storage_capacity_insufficient, transfer_interruption, controlled_processing_failure (trigger via environment/test harness; originals remain valid).
- Looped: repeated_scheduling, duplicate_processing_requests, repeated_transfer_retry, circular_task_dependency, retry_limit_and_timeout (trigger via scheduler/test harness; originals remain valid).

## SecureDT Actual Split/Distribution Procedure (project integration)
Based on inspected project components (`datasets/views_storage.py`, `datasets/urls_storage.py`, `engine/dataset_store.py`, `engine/storage_manager.py`, `datasets/library.py`, `data_storage/` tiers):
1. Upload ZIP via existing dataset storage API/UI (`/datasets/managed/upload/` / library import flow). SecureDT validates archive, records metadata, computes SHA-256, stores original ZIP immutably in storage root (Local_Storage source/archive area).
2. SecureDT extracts safely (path traversal/symlink/size/ratio checks in `engine.dataset_store`) and records extracted file inventory; no execution of files.
3. SecureDT inspects dataset structure (manifest/metadata, file types/sizes; format-aware handling in existing store/library pipeline) without mutating original bytes.
4. SecureDT performs actual splitting/partitioning after upload using its configured placement/scheduling policy (`engine.dataset_store` + `engine.storage_manager` + scheduler/twin context). Allocation is policy/capacity/privacy-aware (not hardcoded equal thirds unless policy selects). Split metadata/partitions/placements recorded in DB.
5. SecureDT distributes portions to real configured destinations: Local (`C:\Users\<user>\SecureDT\Local_Storage` by default), MEC (`MEC_Storage/<device>/...` when MEC agent connected), Cloud (`Cloud_Storage/...` emulator/provider path as configured). Transfers verified by SHA-256/size; status recorded as real/staged/failed only.
6. Digital Twin/dashboard consume real backend telemetry (tasks/transfers/storage/alerts). Failed/unavailable tiers must remain failed/staged/retried, never falsely successful.

## License / Redistribution Notes
- UCI datasets marked CC BY 4.0: attribution required.
- PhysioNet MIMIC-IV demo: ODbL 1.0; retain notices/share-alike obligations for derivatives; demo is de-identified/credential-free subset.
- MedMNIST (BreastMNIST/OrganAMNIST): CC BY 4.0 per Zenodo record.
- Zenodo SHIoT/IoTID20/UAV/AIR4LIFE/Replay: CC BY 4.0 (retain attribution/DOI/change notice as applicable).
- NSL-KDD: ISCX redistribution terms require citation; redistribution/mirroring permitted with citation per ISCX page (verify before public redistribution).
- Fashion-MNIST: MIT.
- MNIST: MNIST terms/MIT per HF card; cite LeCun et al.
- CIFAR-10/100: research/non-commercial attribution terms (per CIFAR page); handle redistribution cautiously.
- GTSRB: research benchmark terms; attribution required (Stallkamp et al.).
- AG News: academic/custom dataset-card terms; attribution required.
- PAWS: custom Google terms (free use with acknowledgement, AS IS).
- Pima Indians diabetes: UCI/NIDDK classic; attribution required; source archived capture used for original file provenance.

## Limitations / Honest Notes
- This deliverable prepares the 35 original input ZIPs + external scenarios/inventory/validation. It does not execute live MEC/cloud transfers in this environment; runtime pass/fail/loop outcomes depend on SecureDT deployment config and the external test harness applying `Test_Scenarios.json`.
- Two very large candidates (e.g., full CIFAR train parquet >100MB) are valid originals but may exceed SecureDT per-file/archive limits depending on configured MAX_* settings; scenario 28/30 are useful for controlled capacity/processing-failure tests when limits are tightened, or for normal processing when limits permit.
- No dataset contents were modified, split, or synthesized.
