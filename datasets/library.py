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
                "verified_on": VERIFIED_ON,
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
        "verified_on": VERIFIED_ON,
        "package_available": available,
        "availability_status": "AVAILABLE" if available else "SOURCE_ONLY",
        "package_sha256": digest,
        "manifest_endpoint": f"/api/datasets/library/{entry['slug']}/manifest/" if available else None,
        "download_endpoint": f"/api/datasets/library/{entry['slug']}/download/" if available else None,
    }
