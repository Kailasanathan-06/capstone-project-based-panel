"""
Verified SecureDT dataset library catalog.

Every entry below was checked against its official source on 2026-11-30.
The catalog never claims an unrestricted redistribution right: entries whose
license is unclear or whose source requires explicit attribution are marked
accordingly, and the generated packages carry the exact license/attribution
notice in README.md and metadata/dataset_info.json.

This module is safe offline: it only contains metadata. Large source files are
downloaded by scripts/build_library_packages.py on explicit request.
"""

import hashlib
import json
import zipfile
from pathlib import Path

from django.conf import settings

VERIFIED_ON = "2026-11-30"
VERIFIED_ON_20 = "2026-12-07"

DATASETS = [
    {
        "slug": "secureDT_dataset_01_healthcare",
        "name": "MIMIC-IV Clinical Database Demo 2.2 (de-identified)",
        "category": "Medical / Healthcare",
        "description": (
            "Public de-identified 100-patient demo from PhysioNet. The package contains a small, "
            "documented CSV extract from the official demo plus the original license and checksum files. "
            "No credentialed or identifiable patient records are included."
        ),
        "source_name": "PhysioNet / MIT LCP (MIMIC-IV Demo v2.2)",
        "source_url": "https://physionet.org/content/mimic-iv-demo/2.2/",
        "license_name": "Open Data Commons Open Database License 1.0 (ODbL)",
        "license_url": "https://opendatacommons.org/licenses/odbl/1-0/",
        "usage_conditions": (
            "ODbL 1.0: attribution, share-alike for the database/derivative database, and preservation "
            "of license notices are required. PhysioNet credentialing is NOT required for the Demo subset."
        ),
        "file_formats": "CSV, TXT",
        "distribution_mode": "PACKAGE",
        "download_url": "https://physionet.org/content/mimic-iv-demo/get-zip/2.2/",
        "privacy_policy": "LOCAL_ONLY",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_01_healthcare.zip",
    },
    {
        "slug": "secureDT_dataset_02_medical_images",
        "name": "BreastMNIST (MedMNIST v2)",
        "category": "Medical Image",
        "description": (
            "28x28 breast ultrasound images from the MedMNIST v2 benchmark. The official NPZ is included "
            "unchanged; PNG previews are documented derived samples for safe browser preview."
        ),
        "source_name": "MedMNIST / Zenodo record 10519652",
        "source_url": "https://zenodo.org/records/10519652",
        "license_name": "CC BY 4.0 (BreastMNIST subset)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required. Other MedMNIST subsets have different licenses; do not generalize.",
        "file_formats": "NPZ, PNG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/records/10519652/files/breastmnist.npz?download=1",
        "privacy_policy": "TRUSTED_EDGE",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_02_medical_images.zip",
    },
    {
        "slug": "secureDT_dataset_03_network_traffic",
        "name": "Water Plant Replay-Attack Network Communications",
        "category": "Network Traffic",
        "description": (
            "CSV of MQTT communications from a water distribution plant under replay attacks. "
            "The package contains a documented row-wise sample of the official CC BY 4.0 CSV."
        ),
        "source_name": "Zenodo record 18405349",
        "source_url": "https://zenodo.org/records/18405349",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required.",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/records/18405349/files/replay%20attack.csv?download=1",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_03_network_traffic.zip",
    },
    {
        "slug": "secureDT_dataset_04_cybersecurity_logs",
        "name": "UAV Ground Telemetry for Intrusion Detection",
        "category": "Cybersecurity",
        "description": (
            "Labeled ground-station telemetry with normal and attack traffic. The package contains a "
            "documented row-wise sample of the official CC BY 4.0 CSV."
        ),
        "source_name": "Zenodo record 19086193",
        "source_url": "https://zenodo.org/records/19086193",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required.",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/api/records/19086193/files/uav_ground_telemetry.csv/content",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_04_cybersecurity_logs.zip",
    },
    {
        "slug": "secureDT_dataset_05_tabular_data",
        "name": "UCI Iris",
        "category": "Structured Tabular",
        "description": "Classic 150-record, four-feature tabular dataset. Original UCI files are included unchanged.",
        "source_name": "UCI Machine Learning Repository (dataset 53)",
        "source_url": "https://archive.ics.uci.edu/dataset/53/iris",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required.",
        "file_formats": "DATA, TXT",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/53/iris.zip",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_05_tabular_data.zip",
    },
    {
        "slug": "secureDT_dataset_06_image_classification",
        "name": "MNIST Handwritten Digits (sample)",
        "category": "Image Classification",
        "description": (
            "30 PNG digit images and labels sampled from the MIT-licensed Hugging Face MNIST parquet "
            "test split. Original source page is cited inside the package."
        ),
        "source_name": "Hugging Face ylecun/mnist (MIT-licensed dataset card)",
        "source_url": "https://huggingface.co/datasets/ylecun/mnist",
        "license_name": "MIT (per Hugging Face dataset card)",
        "license_url": "https://opensource.org/license/mit",
        "usage_conditions": "MIT license text and dataset card attribution are retained in the package.",
        "file_formats": "PNG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://huggingface.co/datasets/ylecun/mnist/resolve/main/mnist/test-00000-of-00001.parquet",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_06_image_classification.zip",
    },
    {
        "slug": "secureDT_dataset_07_text_processing",
        "name": "PAWS-Wiki Paraphrase Sample",
        "category": "Text",
        "description": (
            "80 sentence pairs sampled through the official Hugging Face datasets-server row API. "
            "Google's custom terms from the dataset card are reproduced in the package."
        ),
        "source_name": "Google Research / Hugging Face PAWS",
        "source_url": "https://huggingface.co/datasets/google-research-datasets/paws",
        "license_name": "Custom terms ('other') - Google research use terms",
        "license_url": "https://huggingface.co/datasets/google-research-datasets/paws",
        "usage_conditions": (
            "Card states: may be freely used for any purpose; acknowledgement of Google LLC as data source "
            "is appreciated; provided 'AS IS' without warranty. Exact card language is included."
        ),
        "file_formats": "CSV, TXT",
        "distribution_mode": "PACKAGE",
        "download_url": "https://datasets-server.huggingface.co/rows?dataset=google-research-datasets%2Fpaws&config=labeled_final&split=train&offset=0&length=80",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_07_text_processing.zip",
    },
    {
        "slug": "secureDT_dataset_08_timeseries",
        "name": "UCI Bike Sharing Hourly/Daily Counts",
        "category": "Time Series",
        "description": "Hourly and daily bike rental counts with weather/seasonal features from UCI (2011-2012).",
        "source_name": "UCI Machine Learning Repository (dataset 275)",
        "source_url": "https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required.",
        "file_formats": "CSV, TXT",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_08_timeseries.zip",
    },
    {
        "slug": "secureDT_dataset_09_sensor_telemetry",
        "name": "AIR4LIFE Dual-Node Air Quality Telemetry",
        "category": "Sensor / Telemetry",
        "description": (
            "Environmental sensor readings from a dual-node air-quality monitoring deployment. "
            "The package contains a documented row-wise sample of the official CC BY 4.0 CSV."
        ),
        "source_name": "Zenodo record 17916455",
        "source_url": "https://zenodo.org/records/17916455",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required.",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/api/records/17916455/files/sensebox_combined_full_playing.csv/content",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_09_sensor_telemetry.zip",
    },
    {
        "slug": "secureDT_dataset_10_heart_disease",
        "name": "UCI Heart Disease (Cleveland processed)",
        "category": "Clinical Tabular",
        "description": (
            "Real 303-record Cleveland heart-disease dataset distributed by the UCI Machine Learning Repository. "
            "Original DATA/NAMES files are included unchanged, together with a documented derived CSV view and "
            "provenance metadata. No synthetic records are generated."
        ),
        "source_name": "UCI Machine Learning Repository (dataset 45)",
        "source_url": "https://archive.ics.uci.edu/dataset/45/heart+disease",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required. Source files and citation are retained in the package.",
        "file_formats": "DATA, NAMES, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/45/heart+disease.zip",
        "privacy_policy": "LOCAL_ONLY",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_dataset_10_heart_disease.zip",
    },
    {
        "slug": "secureDT_real_dataset_11_diabetes_hospital",
        "name": "Diabetes 130-US Hospitals for Years 1999-2008",
        "category": "Healthcare Analytics",
        "description": (
            "Complete UCI release: 101,766 de-identified hospital encounter records (1999-2008) plus IDS_mapping.csv. "
            "diabetic_data.csv rows are partitioned across the three tiers without altering any value; concatenation of "
            "the partition data rows reproduces the original rows exactly."
        ),
        "source_name": "UCI Machine Learning Repository (dataset 296)",
        "source_url": "https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required. Public de-identified release (pseudonymous encounter/patient numbers, no direct identifiers).",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/296/diabetes+130-us+hospitals+for+years+1999-2008.zip",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_11_diabetes_hospital.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_12_pima_diabetes",
        "name": "Pima Indians Diabetes Database",
        "category": "Medical Classification",
        "description": (
            "Complete classic UCI/NIDDK file: 768 records of women aged 21+ of Pima Indian heritage with 8 numeric "
            "diagnostic measurements and a diabetes class label. The file has been removed from UCI's new repository "
            "list, so the package carries the original UCI data file retrieved from the Internet Archive capture of the "
            "UCI URL (2015-01-18) and documents that provenance. Rows are partitioned across the three tiers."
        ),
        "source_name": "UCI Machine Learning Repository (classic) / NIDDK via Internet Archive capture",
        "source_url": "https://archive.ics.uci.edu/ml/datasets/Pima+Indians+Diabetes",
        "license_name": "CC BY 4.0 (UCI repository terms)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": (
            "Attribution to UCI Machine Learning Repository and the National Institute of Diabetes and Digestive and "
            "Kidney Diseases (original owner via donor Vincent Sigillito) is required."
        ),
        "file_formats": "DATA, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://web.archive.org/web/20150118224656id_/http://archive.ics.uci.edu/ml/machine-learning-databases/pima-indians-diabetes/pima-indians-diabetes.data",
        "privacy_policy": "LOCAL_ONLY",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_12_pima_diabetes.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_13_heart_failure",
        "name": "Heart Failure Clinical Records",
        "category": "Cardiology / Clinical Records",
        "description": (
            "Complete 299-record clinical dataset of heart-failure patients (follow-up period, 13 clinical features, "
            "death event). Replacement for the requested UCI Heart Disease candidate, which duplicates existing library "
            "dataset 10 (same UCI Cleveland source); this distinct UCI dataset is packaged instead so no source is duplicated."
        ),
        "source_name": "UCI Machine Learning Repository (dataset 519)",
        "source_url": "https://archive.ics.uci.edu/dataset/519/heart+failure+clinical+records",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required (Chicco & Jurman, 2020). Rows partitioned across the three tiers.",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/519/data.csv",
        "privacy_policy": "LOCAL_ONLY",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_13_heart_failure.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_14_breast_cancer_original",
        "name": "Breast Cancer Wisconsin (Original)",
        "category": "Oncology Diagnostics",
        "description": (
            "Complete 699-sample Wisconsin breast-cancer cytology dataset (9 integer attributes graded 1-10, benign/"
            "malignant class) as distributed in UCI data.csv. Rows are partitioned across the three tiers without altering values."
        ),
        "source_name": "UCI Machine Learning Repository (dataset 15)",
        "source_url": "https://archive.ics.uci.edu/dataset/15/breast+cancer+wisconsin+original",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required (Wolberg & Mangasarian).",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/15/data.csv",
        "privacy_policy": "LOCAL_ONLY",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_14_breast_cancer_original.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_15_organamnist",
        "name": "OrganAMNIST (MedMNIST v2)",
        "category": "Medical Image Classification",
        "description": (
            "Complete official organamnist.npz (axial-view abdominal CT slices, 28x28, train/val/test arrays) from the "
            "MedMNIST Zenodo record. The original NPZ is preserved unchanged; train/val/test arrays are also stored as "
            "per-tier split NPZ partitions plus PNG previews and label counts, so the arrays reconstruct exactly."
        ),
        "source_name": "MedMNIST / Zenodo record 10519652",
        "source_url": "https://zenodo.org/records/10519652",
        "license_name": "CC BY 4.0 (per Zenodo record; DermaMNIST is the CC BY-NC exception, not this subset)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required. Cite Yang et al., MedMNIST, Medical Image Analysis 2023.",
        "file_formats": "NPZ, PNG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/records/10519652/files/organamnist.npz?download=1",
        "privacy_policy": "TRUSTED_EDGE",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_15_organamnist.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_16_ctu13_virut",
        "name": "CTU-13 Capture-46 Virut Botnet (DDoS)",
        "category": "Botnet DDoS Traffic",
        "description": (
            "Complete labeled bidirectional flow file (capture20110815-2.binetflow.2format) of CTU-13 scenario 46 "
            "(Virut botnet with normal traffic profile). Replacement for CIC-DDoS2019, whose official download requires "
            "a registration form and was not bypassed. The full flow file is preserved; header+row-range partitions are "
            "stored in each tier and concatenate back to the original rows."
        ),
        "source_name": "Stratosphere Laboratory, CTU-13 (Czech Technical University)",
        "source_url": "https://www.stratosphereips.org/datasets-ctu13",
        "license_name": "CC BY 2.0 (per official dataset page)",
        "license_url": "https://creativecommons.org/licenses/by/2.0/",
        "usage_conditions": "CC BY 2.0: attribution required (Garcia et al., CTU-13, 2014). Malware binaries from the capture directory are NOT included.",
        "file_formats": "BINETFLOW, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://mcfp.felk.cvut.cz/publicDatasets/CTU-Malware-Capture-Botnet-46/capture20110815-2.binetflow.2format",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_16_ctu13_virut.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_17_iot23_connlog",
        "name": "IoT-23 Capture-1-1 Labeled Conn Log",
        "category": "IoT Intrusion Detection",
        "description": (
            "Complete labeled Zeek conn.log.labeled file for IoT-23 capture CTU-IoT-Malware-Capture-1-1 (benign and "
            "malicious IoT connections with detailed_label). Replacement for CSE-CIC-IDS2018, whose official access "
            "requires a registration form. Header lines are preserved in every partition; data rows are split by range."
        ),
        "source_name": "Stratosphere Laboratory, IoT-23 (Czech Technical University)",
        "source_url": "https://www.stratosphereips.org/datasets-iot23",
        "license_name": "CC BY 2.0 (per official dataset page)",
        "license_url": "https://creativecommons.org/licenses/by/2.0/",
        "usage_conditions": "CC BY 2.0: attribution required (Parmisano et al., IoT-23, 2019). PCAPs are not included.",
        "file_formats": "LOG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://mcfp.felk.cvut.cz/publicDatasets/IoT-23-Dataset/IndividualScenarios/CTU-IoT-Malware-Capture-1-1/bro/CTU-IoT-Malware-1-1.conn.log.labeled",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_17_iot23_connlog.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_18_shiot_ddos",
        "name": "SHIoT-DDoS Flow Records",
        "category": "IoT DDoS Flows",
        "description": (
            "Documented row sample of the SHIoT-DDoS flow records (220,643 flows, 103,220 DDoS) published CC BY 4.0 on "
            "Zenodo. Replacement for Bot-IoT, whose official UNSW distribution is a 16.7 GB flow CSV via SharePoint "
            "(pcaps 69.3 GB) and is not downloadable within this deployment's limits; see the collection report for the "
            "official Bot-IoT link."
        ),
        "source_name": "Zenodo record 24514832 (Cvitic & Perakovic, Univ. of Zagreb)",
        "source_url": "https://zenodo.org/records/24514832",
        "license_name": "CC BY 4.0 (deposit LICENSE-DATA for author-created data)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required; cite the deposit DOI 10.5281/zenodo.24514832 and its paper, and indicate changes (documented sampling).",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/records/24514832/files/SHIoT-DDoS_flows.zip?download=1",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_18_shiot_ddos.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_19_iotid20_labels",
        "name": "IoTID20 Packet-Level Flow Labels",
        "category": "IoT Flow Packet Labels",
        "description": (
            "Documented row sample of the authors' CC BY 4.0 packet-level labels for 625,783 IoTID20 flows (rebuilt "
            "from the IoTID20 source captures). Replacement for TON_IoT, whose official UNSW SharePoint distribution "
            "(network/OS/IoT telemetry, many GB) and University of Queensland NetFlow mirror could not be downloaded "
            "without authentication in this deployment; see the collection report for official links."
        ),
        "source_name": "Zenodo record 24514832 (Cvitic & Perakovic, Univ. of Zagreb)",
        "source_url": "https://zenodo.org/records/24514832",
        "license_name": "CC BY 4.0 (deposit LICENSE-DATA for author-created data)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required; cite DOI 10.5281/zenodo.24514832 and its paper, and indicate changes (documented sampling). Source IoTID20 captures remain under their own IEEE DataPort terms.",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/records/24514832/files/IoTID20_packet_level_labels.zip?download=1",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_19_iotid20_labels.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_20_nsl_kdd",
        "name": "NSL-KDD (ISCX)",
        "category": "Network Intrusion Detection",
        "description": (
            "Complete KDDTrain+.txt (125,973 records) and KDDTest+.txt (22,544 records) connection records with attack "
            "labels and difficulty levels, retrieved from the Zenodo mirror of the ISCX release. The ISCX page states "
            "the dataset may be redistributed with citation. Train and test rows are partitioned across the three tiers."
        ),
        "source_name": "Canadian Institute for Cybersecurity (ISCX NSL-KDD) via Zenodo record 3768048",
        "source_url": "https://www.unb.ca/cic/datasets/nsl.html",
        "license_name": "ISCX redistribution terms: may be redistributed/republished/mirrored with citation",
        "license_url": "https://www.unb.ca/cic/datasets/nsl.html",
        "usage_conditions": "Mandatory citation: Tavallaee et al., A Detailed Analysis of the KDD CUP 99 Data Set, CISDA 2009.",
        "file_formats": "TXT, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://zenodo.org/records/3768048/files/KDDTrain+.txt?download=1",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_20_nsl_kdd.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_21_mnist",
        "name": "MNIST Handwritten Digits (complete)",
        "category": "Handwritten Digit Recognition",
        "description": (
            "Complete MNIST (60,000 train + 10,000 test 28x28 images and labels) as mnist.npz from the Keras mirror of "
            "the original MNIST release (yann.lecun.com was unreachable when probed on 2026-12-07). The original NPZ is "
            "preserved; train/test arrays are stored as per-tier split NPZ partitions plus PNG previews, reconstructing "
            "the arrays exactly. Supersedes the 30-image sample in existing dataset 06."
        ),
        "source_name": "MNIST (LeCun et al.) via Keras dataset mirror / Hugging Face ylecun/mnist",
        "source_url": "https://huggingface.co/datasets/ylecun/mnist",
        "license_name": "MNIST terms: free for research/education use with citation (MIT per HF dataset card)",
        "license_url": "https://huggingface.co/datasets/ylecun/mnist",
        "usage_conditions": "Cite LeCun et al., Gradient-Based Learning Applied to Document Recognition, Proc. IEEE 1998. Original source: http://yann.lecun.com/exdb/mnist/",
        "file_formats": "NPZ, PNG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://storage.googleapis.com/tensorflow/tf-keras-datasets/mnist.npz",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_21_mnist.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_22_fashion_mnist",
        "name": "Fashion-MNIST",
        "category": "Fashion Image Classification",
        "description": (
            "Complete Fashion-MNIST IDX files (60,000 train + 10,000 test 28x28 clothing images and labels) from the "
            "official Zalando Research repository, preserved unchanged under original/. Deterministic stratified PNG "
            "samples with labels are partitioned across the three tiers for browser-safe inspection."
        ),
        "source_name": "Zalando Research (official Fashion-MNIST repository)",
        "source_url": "https://github.com/zalandoresearch/fashion-mnist",
        "license_name": "MIT (repository license)",
        "license_url": "https://github.com/zalandoresearch/fashion-mnist",
        "usage_conditions": "MIT terms retained in the package; cite Xiao et al., Fashion-MNIST, arXiv:1708.07747.",
        "file_formats": "GZ, PNG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://github.com/zalandoresearch/fashion-mnist/raw/master/data/fashion/train-images-idx3-ubyte.gz",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_22_fashion_mnist.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_23_cifar10",
        "name": "CIFAR-10",
        "category": "Computer Vision Benchmark",
        "description": (
            "Documented stratified sample (1,200 images, 120 per class) extracted from the Hugging Face parquet "
            "mirror of the official University of Toronto CIFAR-10 release (50,000 train + 10,000 test, 32x32 colour "
            "images), PNG-encoded losslessly and partitioned across the three tiers with a labels manifest. The full "
            "train parquet exceeds SecureDT's 120 MB archive / 100 MB single-file ingest limits, so it is retained in "
            "the local source cache and its URL is recorded in the package (Toronto tar measured at ~0.16 MB/s)."
        ),
        "source_name": "University of Toronto (Krizhevsky et al.) via Hugging Face cifar10 mirror",
        "source_url": "https://www.cs.toronto.edu/~kriz/cifar.html",
        "license_name": "CIFAR terms (free for non-commercial research with attribution; see tar README)",
        "license_url": "https://www.cs.toronto.edu/~kriz/cifar.html",
        "usage_conditions": "Non-commercial research use with attribution; cite Krizhevsky, Learning Multiple Layers of Features from Tiny Images, 2009. Tar README retained in the package.",
        "file_formats": "PNG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://huggingface.co/datasets/cifar10/resolve/main/plain_text/train-00000-of-00001.parquet",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_23_cifar10.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_24_cifar100",
        "name": "CIFAR-100",
        "category": "Fine-grained Image Classification",
        "description": (
            "Documented stratified sample (1,200 images, 12 per fine class) extracted from the Hugging Face parquet "
            "mirror of the official University of Toronto CIFAR-100 release (50,000 train + 10,000 test), PNG-encoded "
            "losslessly and partitioned across the three tiers with fine/coarse labels. The full train parquet exceeds "
            "SecureDT ingest limits and is retained in the local source cache with its URL recorded (Toronto tar "
            "measured at ~0.16 MB/s)."
        ),
        "source_name": "University of Toronto (Krizhevsky et al.) via Hugging Face cifar100 mirror",
        "source_url": "https://www.cs.toronto.edu/~kriz/cifar.html",
        "license_name": "CIFAR terms (free for non-commercial research with attribution; see tar README)",
        "license_url": "https://www.cs.toronto.edu/~kriz/cifar.html",
        "usage_conditions": "Non-commercial research use with attribution; cite Krizhevsky, Learning Multiple Layers of Features from Tiny Images, 2009.",
        "file_formats": "PNG, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://huggingface.co/datasets/cifar100/resolve/main/cifar100/train-00000-of-00001.parquet",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_24_cifar100.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_25_gtsrb",
        "name": "GTSRB German Traffic Sign Recognition Benchmark",
        "category": "Traffic Sign Recognition",
        "description": (
            "Documented stratified sample (1,204 PPM images converted losslessly to PNG, ~28 per class across all 43 "
            "classes) extracted from GTSRB-Training_fixed.zip on the official RUB benchmark ERDA mirror, with the "
            "original per-class GT-*.csv annotation files preserved. The full 187 MB training zip exceeds SecureDT "
            "ingest limits and is retained in the local source cache with its official URL recorded."
        ),
        "source_name": "Ruhr-Universität Bochum GTSRB benchmark (ERDA hosting)",
        "source_url": "https://sid.erda.dk/public/archives/daaeac0d7ce1152aea9b61d9f1e19370/published-archive.html",
        "license_name": "RUB benchmark terms (research use with citation; no commercial license stated)",
        "license_url": "https://benchmark.ini.rub.de/?section=gtsrb&subsection=download",
        "usage_conditions": "Research use with citation: Stallkamp et al., Man vs. computer, Neural Networks 2012. Official benchmark page: https://benchmark.ini.rub.de (now redirects to the maintainers' GitHub mirror).",
        "file_formats": "PNG, CSV, PPM",
        "distribution_mode": "PACKAGE",
        "download_url": "https://sid.erda.dk/public/archives/daaeac0d7ce1152aea9b61d9f1e19370/GTSRB-Training_fixed.zip",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_25_gtsrb.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_26_imdb_reviews",
        "name": "IMDB Movie Reviews (sample)",
        "category": "Sentiment Analysis",
        "description": (
            "Documented sample of 600 verbatim review text files (300 positive + 300 negative from the train split) "
            "extracted from the official Stanford aclImdb_v1.tar.gz, partitioned across the three tiers with a labels "
            "manifest recording each file's original archive path. The full 84 MB tar is retained in the local source "
            "cache with its official URL recorded."
        ),
        "source_name": "Stanford Large Movie Review Dataset (Maas et al.)",
        "source_url": "http://ai.stanford.edu/~amaas/data/sentiment/",
        "license_name": "Stanford terms of use (research purposes with attribution)",
        "license_url": "http://ai.stanford.edu/~amaas/data/sentiment/",
        "usage_conditions": "Research use with citation: Maas et al., Learning Word Vectors for Sentiment Analysis, ACL 2011. Review texts are unchanged source files.",
        "file_formats": "TXT, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "http://ai.stanford.edu/~amaas/data/sentiment/aclImdb_v1.tar.gz",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_26_imdb_reviews.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_27_ag_news",
        "name": "AG News Corpus (sample)",
        "category": "News Text Classification",
        "description": (
            "Documented stratified sample (900 rows, 225 per class) from the AG News train split parquet on Hugging "
            "Face (fancyzhx/ag_news, sourced from the original AG corpus), partitioned across the three tiers as CSV. "
            "The full parquet files are retained in the local source cache with their URLs recorded."
        ),
        "source_name": "AG News Corpus (Zhang et al. 2015) via Hugging Face fancyzhx/ag_news",
        "source_url": "https://huggingface.co/datasets/fancyzhx/ag_news",
        "license_name": "Unknown on HF dataset card (original news-agency articles)",
        "license_url": "https://huggingface.co/datasets/fancyzhx/ag_news",
        "usage_conditions": "Academic research sample with attribution to Zhang et al., Character-level Convolutional Networks, 2015, and the AG corpus sources (Reuters/AFP/AP via AMiner). No explicit redistribution license is stated by the distributor; SecureDT documents this and restricts use accordingly.",
        "file_formats": "CSV, PARQUET",
        "distribution_mode": "PACKAGE",
        "download_url": "https://huggingface.co/datasets/fancyzhx/ag_news/resolve/main/data/train-00000-of-00001.parquet",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_27_ag_news.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_28_appliances_energy",
        "name": "Appliances Energy Prediction",
        "category": "Energy Time-Series",
        "description": (
            "Complete UCI release: energydata_complete.csv (19,735 ten-minute readings with temperature/humidity and "
            "weather variables). Raw lines are partitioned across the three tiers byte-for-byte (header repeated), so "
            "concatenation of partition data rows reproduces the original file exactly."
        ),
        "source_name": "UCI Machine Learning Repository (dataset 374)",
        "source_url": "https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required (Candanedo et al., Energy and Buildings 2017).",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/374/appliances+energy+prediction.zip",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_28_appliances_energy.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_29_beijing_pm25",
        "name": "Beijing PM2.5 Data",
        "category": "Environmental Time-Series",
        "description": (
            "Complete UCI release: hourly PM2.5 and meteorological data for Beijing (2010-2014, 43,824 rows). Raw lines "
            "are partitioned across the three tiers byte-for-byte, so concatenation reproduces the original rows exactly."
        ),
        "source_name": "UCI Machine Learning Repository (dataset 381)",
        "source_url": "https://archive.ics.uci.edu/dataset/381/beijing+pm2+5+data",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required (Liang et al. 2015; UCI dataset 381).",
        "file_formats": "CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/381/beijing+pm2+5+data.zip",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_29_beijing_pm25.zip",
        "verified_on": VERIFIED_ON_20,
    },
    {
        "slug": "secureDT_real_dataset_30_electricity_load",
        "name": "Electricity Load Diagrams 2011-2014",
        "category": "Electricity Consumption Time-Series",
        "description": (
            "Documented contiguous prefix sample: header plus the first 2,000 fifteen-minute rows (370 client series, "
            "semicolon-separated) of LD2011_2014.txt from the UCI zip. The full 678 MB text file exceeds SecureDT "
            "ingest limits; its SHA-256 was computed over the complete downloaded member and the sample rows are "
            "partitioned across the three tiers byte-for-byte."
        ),
        "source_name": "UCI Machine Learning Repository (dataset 321)",
        "source_url": "https://archive.ics.uci.edu/dataset/321/electricityloaddiagrams20112014",
        "license_name": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "usage_conditions": "CC BY 4.0: attribution required (Trindade 2015; UCI dataset 321). Full official file remains at the UCI URL.",
        "file_formats": "TXT, CSV",
        "distribution_mode": "PACKAGE",
        "download_url": "https://archive.ics.uci.edu/static/public/321/electricityloaddiagrams20112014.zip",
        "privacy_policy": "CLOUD_ALLOWED",
        "suggested_partitions": ["PART-LOCAL", "PART-MEC", "PART-CLOUD"],
        "package_filename": "secureDT_real_dataset_30_electricity_load.zip",
        "verified_on": VERIFIED_ON_20,
    },
]


def library_root() -> Path:
    """Return the physical directory holding prepared dataset library packages."""
    return Path(getattr(settings, "BASE_DIR", ".")) / "data_storage" / "dataset_library"


def package_path(entry: dict) -> Path:
    """Resolve the package path for a catalog entry."""
    return library_root() / entry["package_filename"]


def get_entry(slug: str):
    """Return a catalog entry by slug."""
    for entry in DATASETS:
        if entry["slug"] == slug:
            return entry
    return None


def ensure_library_entries():
    """Create/update DatasetLibraryEntry rows from the verified static catalog."""
    from .models import DatasetLibraryEntry

    for entry in DATASETS:
        pkg = package_path(entry)
        size = pkg.stat().st_size if pkg.is_file() else 0
        file_count = 0
        if pkg.is_file():
            try:
                with zipfile.ZipFile(pkg) as archive:
                    file_count = len([name for name in archive.namelist() if not name.endswith("/")])
            except zipfile.BadZipFile:
                file_count = 0
        DatasetLibraryEntry.objects.update_or_create(
            slug=entry["slug"],
            defaults={
                "name": entry["name"],
                "category": entry["category"],
                "description": entry["description"],
                "source_name": entry["source_name"],
                "source_url": entry["source_url"],
                "license_name": entry["license_name"],
                "license_url": entry["license_url"],
                "usage_conditions": entry["usage_conditions"],
                "file_formats": entry["file_formats"],
                "approximate_size_bytes": size,
                "file_count": file_count,
                "package_filename": entry["package_filename"],
                "distribution_mode": entry["distribution_mode"],
                "download_url": entry["download_url"],
                "suggested_partitions_json": json.dumps(entry["suggested_partitions"]),
                "verified_on": entry.get("verified_on", VERIFIED_ON),
                "is_active": True,
            },
        )
    return DatasetLibraryEntry.objects.filter(is_active=True)


def serialize_entry(entry, db_entry=None):
    """Serialize a catalog entry for the Dataset Library API."""
    pkg = package_path(entry)
    available = pkg.is_file()
    digest = ""
    if available:
        hasher = hashlib.sha256()
        with open(pkg, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                hasher.update(chunk)
        digest = hasher.hexdigest()
    return {
        "slug": entry["slug"],
        "name": entry["name"],
        "category": entry["category"],
        "description": entry["description"],
        "source_name": entry["source_name"],
        "source_url": entry["source_url"],
        "license_name": entry["license_name"],
        "license_url": entry["license_url"],
        "usage_conditions": entry["usage_conditions"],
        "file_formats": entry["file_formats"],
        "approximate_size_bytes": db_entry.approximate_size_bytes if db_entry else (pkg.stat().st_size if available else 0),
        "file_count": db_entry.file_count if db_entry else entry.get("file_count", 0),
        "distribution_mode": entry["distribution_mode"],
        "package_filename": entry["package_filename"],
        "download_url": entry["download_url"],
        "privacy_policy": entry["privacy_policy"],
        "verified_on": entry.get("verified_on", VERIFIED_ON),
        "package_available": available,
        "availability_status": "AVAILABLE" if available else "SOURCE_ONLY",
        "package_sha256": digest,
        "manifest_endpoint": f"/api/datasets/library/{entry['slug']}/manifest/" if available else None,
        "download_endpoint": f"/api/datasets/library/{entry['slug']}/download/" if available else None,
    }
