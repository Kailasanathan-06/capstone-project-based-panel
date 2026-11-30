"""
Build the ten SecureDT-ready dataset library ZIP packages.

Sources are downloaded only from the verified official URLs recorded in
datasets/library.py. Every generated archive contains its manifest, provenance,
license notice, file inventory, and suggested three-tier partition config.
Any derived sample is documented in README.md and dataset_info.json.
"""

import csv
import hashlib
import io
import json
import os
import random
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "securedt.settings")

import django  # noqa: E402

django.setup()

from datasets.library import DATASETS, VERIFIED_ON, library_root  # noqa: E402

CACHE_DIR = BASE_DIR / "data_storage" / "library_source_cache"
PARTITION_NAMES = {
    "PART-LOCAL": "LOCAL_STORAGE",
    "PART-MEC": "MEC_STORAGE",
    "PART-CLOUD": "CLOUD_STORAGE",
}


def download(name: str, url: str, timeout: int = 240) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target = CACHE_DIR / name
    if not target.is_file() or target.stat().st_size == 0:
        response = requests.get(url, timeout=timeout, stream=True)
        response.raise_for_status()
        with open(target, "wb") as handle:
            for chunk in response.iter_content(chunk_size=65536):
                if chunk:
                    handle.write(chunk)
    return target


def read_zip_member(zip_path: Path, member_name: str) -> bytes:
    with zipfile.ZipFile(zip_path) as archive:
        return archive.read(member_name)


def csv_bytes(header, rows) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def csv_rows(path: Path, limit: int):
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        rows = []
        for index, row in enumerate(reader):
            if index >= limit:
                break
            rows.append(row)
    return header, rows


def split_rows(header, rows, count=3, chunk=40):
    result = []
    for index in range(count):
        result.append(csv_bytes(header, rows[index * chunk:(index + 1) * chunk]))
    return result


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_archive(entry: dict, payload: dict, privacy_policy: str, transformation_note: str, file_policies=None):
    library_root().mkdir(parents=True, exist_ok=True)
    target = library_root() / entry["package_filename"]

    metadata = {
        "dataset_id": entry["slug"],
        "dataset_name": entry["name"],
        "category": entry["category"],
        "description": entry["description"],
        "source_name": entry["source_name"],
        "source_url": entry["source_url"],
        "license": entry["license_name"],
        "license_url": entry["license_url"],
        "usage_conditions": entry["usage_conditions"],
        "verified_on": VERIFIED_ON,
        "distribution": "REAL PUBLIC SAMPLE" if entry["slug"] != "secureDT_dataset_10_mixed_formats" else "SYNTHETIC SAMPLE",
        "transformations": transformation_note,
        "privacy_policy": privacy_policy,
        "file_policies": file_policies or {},
    }
    payload["metadata/dataset_info.json"] = json.dumps(metadata, indent=2, sort_keys=True).encode("utf-8")

    readme = [
        f"# {entry['name']}",
        "",
        f"Source: {entry['source_name']} - {entry['source_url']}",
        f"License / usage: {entry['license_name']} - {entry['license_url']}",
        f"Verified: {VERIFIED_ON}",
        f"Distribution: {metadata['distribution']}",
        "",
        "## Transformation and redistribution notes",
        transformation_note,
        "",
        "## Suggested partition placement",
        "local_partition, mec_partition, and cloud_partition describe SUGGESTED placement only.",
        "The backend reads manifest.json, validates current privacy policy and capacity, and performs actual storage placement after upload.",
        "",
        "## Package contents",
    ]
    for path in sorted(payload):
        readme.append(f"- {path}")
    readme.extend(["", "No executable files are included. Downloaded files are never executed by SecureDT."])
    payload["README.md"] = "\n".join(readme).encode("utf-8")

    inventory_header = ["path", "size_bytes", "sha256", "partition_id", "suggested_storage", "privacy_policy"]
    inventory_rows = []
    manifest_files = []
    sorted_paths = sorted(payload)
    for path in sorted_paths:
        data = payload[path]
        first = path.split("/", 1)[0]
        partition_id = {
            "local_partition": "PART-LOCAL",
            "mec_partition": "PART-MEC",
            "cloud_partition": "PART-CLOUD",
        }.get(first, "PART-LOCAL")
        tier = PARTITION_NAMES[partition_id]
        file_policy = metadata.get("file_policies", {}).get(path, privacy_policy)
        digest = sha256(data)
        inventory_rows.append([path, len(data), digest, partition_id, tier, file_policy])
        manifest_files.append(
            {
                "path": path,
                "size_bytes": len(data),
                "partition_id": partition_id,
                "storage_destination": tier,
                "privacy_policy": file_policy,
                "sha256": digest,
                "category": entry["category"],
            }
        )
    payload["inventory.csv"] = csv_bytes(inventory_header, inventory_rows)
    manifest_files.append(
        {
            "path": "inventory.csv",
            "size_bytes": len(payload["inventory.csv"]),
            "partition_id": "PART-LOCAL",
            "storage_destination": "LOCAL_STORAGE",
            "privacy_policy": privacy_policy,
            "sha256": sha256(payload["inventory.csv"]),
            "category": "Manifest",
        }
    )

    manifest = {
        "schema": "securedt.dataset.v1",
        "dataset_id": entry["slug"],
        "dataset_name": entry["name"],
        "description": entry["description"],
        "source_url": entry["source_url"],
        "license": entry["license_name"],
        "privacy_policy": privacy_policy,
        "partitions": [
            {
                "partition_id": partition_id,
                "name": f"Suggested {partition_id} partition",
                "suggested_destination": tier,
                "privacy_policy": privacy_policy,
            }
            for partition_id, tier in PARTITION_NAMES.items()
        ],
        "allocation_config": {
            "strategy": "folder + metadata aware, capacity checked, privacy enforced",
            "allowed_privacy_policies": ["LOCAL_ONLY", "TRUSTED_EDGE", "CLOUD_ALLOWED"],
            "note": "Folder names are suggestions; the backend may block or reroute placement.",
        },
        "files": manifest_files,
    }
    payload["manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, data in sorted(payload.items()):
            archive.writestr(path, data)
    return target


def build_healthcare(entry):
    zip_path = download("mimic-iv-demo-2.2.zip", entry["download_url"])
    subjects = read_zip_member(zip_path, "mimic-iv-clinical-database-demo-2.2/demo_subject_id.csv")
    patients_gz = read_zip_member(zip_path, "mimic-iv-clinical-database-demo-2.2/hosp/patients.csv.gz")
    admissions_gz = read_zip_member(zip_path, "mimic-iv-clinical-database-demo-2.2/hosp/admissions.csv.gz")
    license_text = read_zip_member(zip_path, "mimic-iv-clinical-database-demo-2.2/LICENSE.txt")
    checksums = read_zip_member(zip_path, "mimic-iv-clinical-database-demo-2.2/SHA256SUMS.txt")
    import gzip

    patients = gzip.decompress(patients_gz)
    admissions = gzip.decompress(admissions_gz)
    patient_rows = list(csv.reader(io.StringIO(patients.decode("utf-8"))))
    admission_rows = list(csv.reader(io.StringIO(admissions.decode("utf-8"))))
    summary = csv_bytes(
        ["metric", "value"],
        [
            ["source", "MIMIC-IV Clinical Database Demo v2.2 (de-identified)"],
            ["patient_rows", max(len(patient_rows) - 1, 0)],
            ["admission_rows", max(len(admission_rows) - 1, 0)],
            ["contains_direct_identifiers", "false"],
        ],
    )
    payload = {
        "local_partition/patients_sample.csv": patients,
        "local_partition/admissions_sample.csv": admissions,
        "mec_partition/demo_subject_ids.csv": subjects,
        "cloud_partition/deidentified_summary.csv": summary,
        "metadata/LICENSE.txt": license_text,
        "metadata/SHA256SUMS.txt": checksums,
    }
    file_policies = {
        "local_partition/patients_sample.csv": "LOCAL_ONLY",
        "local_partition/admissions_sample.csv": "LOCAL_ONLY",
        "mec_partition/demo_subject_ids.csv": "TRUSTED_EDGE",
        "cloud_partition/deidentified_summary.csv": "CLOUD_ALLOWED",
        "metadata/LICENSE.txt": "CLOUD_ALLOWED",
        "metadata/SHA256SUMS.txt": "CLOUD_ALLOWED",
    }
    note = (
        "Official Demo ZIP was downloaded unchanged from PhysioNet. Three small CSV tables were copied verbatim "
        "(two were gzip-decompressed only). cloud_partition/deidentified_summary.csv is a derived aggregate with no patient identifiers. "
        "The original LICENSE.txt and SHA256SUMS.txt are retained. ODbL attribution/share-alike terms apply. "
        "No credentialed MIMIC-IV data or identifiable records are included."
    )
    return build_archive(entry, payload, "LOCAL_ONLY", note, file_policies)


def build_medical_images(entry):
    npz = download("breastmnist.npz", entry["download_url"])
    with np.load(npz) as data:
        images = np.concatenate([data["train_images"], data["val_images"], data["test_images"]])
        labels = np.concatenate([data["train_labels"], data["val_labels"], data["test_labels"]]).reshape(-1)
    previews = {}
    for index in range(min(12, len(images))):
        image = Image.fromarray(np.asarray(images[index], dtype=np.uint8).reshape(28, 28))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        previews[f"local_partition/sample_{index:03d}.png"] = buffer.getvalue()
    counts = {}
    for label in labels.tolist():
        counts[str(label)] = counts.get(str(label), 0) + 1
    summary = csv_bytes(["label", "count"], [[key, value] for key, value in sorted(counts.items())])
    payload = {
        "mec_partition/breastmnist.npz": npz.read_bytes(),
        "cloud_partition/class_distribution.csv": summary,
        **previews,
    }
    note = (
        "The official breastmnist.npz file is included unchanged. PNG images are derived previews for safe browser display. "
        "class_distribution.csv is an aggregate derived from labels and contains no patient information. "
        "BreastMNIST is CC BY 4.0; do not assume other MedMNIST subsets share this license."
    )
    file_policies = {path: "TRUSTED_EDGE" for path in previews}
    file_policies["mec_partition/breastmnist.npz"] = "TRUSTED_EDGE"
    file_policies["cloud_partition/class_distribution.csv"] = "CLOUD_ALLOWED"
    return build_archive(entry, payload, "TRUSTED_EDGE", note, file_policies)


def build_csv_sample(entry, cache_name, prefix, rows_limit=150):
    source = download(cache_name, entry["download_url"])
    header, rows = csv_rows(source, rows_limit)
    chunks = split_rows(header, rows, chunk=50)
    payload = {
        "local_partition/sample_01.csv": chunks[0],
        "mec_partition/sample_02.csv": chunks[1],
        "cloud_partition/sample_03.csv": chunks[2],
    }
    note = (
        f"A documented row-wise sample of the official CSV was split into three non-overlapping CSV partitions "
        f"({len(rows)} rows, header repeated). No values were altered and no executable files are included."
    )
    return build_archive(entry, payload, "CLOUD_ALLOWED", note)


def build_iris(entry):
    zip_path = download("iris.zip", entry["download_url"])
    with zipfile.ZipFile(zip_path) as archive:
        archive_names = archive.namelist()
    names = ["iris.data", "bezdekIris.data", "iris.names", "Index"]
    payload = {}
    for name in names:
        member = f"iris/{name}" if f"iris/{name}" in archive_names else (name if name in archive_names else None)
        if member:
            payload[f"local_partition/{name}"] = read_zip_member(zip_path, member)
    data = payload.get("local_partition/iris.data", b"").decode("utf-8", errors="replace").splitlines()
    feature_rows = []
    summary = {}
    for line in data:
        values = [value.strip() for value in line.split(",") if value.strip()]
        if len(values) >= 5:
            feature_rows.append(values[:5])
            summary[values[4]] = summary.get(values[4], 0) + 1
    payload["mec_partition/iris_features.csv"] = csv_bytes(["sepal_length", "sepal_width", "petal_length", "petal_width", "class"], feature_rows)
    payload["cloud_partition/class_counts.csv"] = csv_bytes(["class", "count"], [[key, value] for key, value in sorted(summary.items())])
    note = "Original UCI files are copied unchanged. iris_features.csv and class_counts.csv are derived CSV views used to demonstrate partitioning."
    return build_archive(entry, payload, "CLOUD_ALLOWED", note)


def build_mnist(entry):
    parquet = download("mnist_test.parquet", entry["download_url"])
    frame = pd.read_parquet(parquet).head(30)
    payload = {}
    labels = []
    for index, row in frame.iterrows():
        image_bytes = row["image"]["bytes"]
        partition = ["local_partition", "mec_partition", "cloud_partition"][index % 3]
        name = f"{partition}/digit_{index:03d}_label_{int(row['label'])}.png"
        payload[name] = image_bytes
        labels.append([name.split("/", 1)[1], int(row["label"]), partition])
    payload["local_partition/labels.csv"] = csv_bytes(["filename", "label", "suggested_partition"], labels)
    note = (
        "30 PNG images and labels were sampled from the MIT-licensed Hugging Face MNIST test parquet. "
        "PNG bytes are copied unchanged from the parquet image field. The Hugging Face dataset card and MIT license are cited in dataset_info.json."
    )
    return build_archive(entry, payload, "CLOUD_ALLOWED", note)


def build_paws(entry):
    sample = download("paws_sample.json", entry["download_url"])
    payload_raw = json.loads(sample.read_text(encoding="utf-8"))
    rows = payload_raw["rows"]
    payload = {}
    for index in range(3):
        subset = rows[index * 25:(index + 1) * 25]
        csv_data = csv_bytes(
            ["id", "sentence1", "sentence2", "label"],
            [
                [row["row"]["id"], row["row"]["sentence1"], row["row"]["sentence2"], row["row"]["label"]]
                for row in subset
            ],
        )
        payload[["local_partition", "mec_partition", "cloud_partition"][index] + f"/paws_{index + 1:02d}.csv"] = csv_data
    payload["metadata/google_terms.txt"] = (
        "Dataset card terms (google-research-datasets/paws): The dataset may be freely used for any purpose, "
        "although acknowledgement of Google LLC ('Google') as the data source would be appreciated. "
        'The dataset is provided "AS IS" without any warranty, express or implied. Google disclaims all liability.'
    ).encode("utf-8")
    note = "80 sentence-pair rows were sampled through the official Hugging Face datasets-server row API. Google's exact custom terms are retained in metadata/google_terms.txt."
    return build_archive(entry, payload, "CLOUD_ALLOWED", note)


def build_bike(entry):
    zip_path = download("bike-sharing.zip", entry["download_url"])
    names = zipfile.ZipFile(zip_path).namelist()
    hour_name = next(name for name in names if name.endswith("hour.csv"))
    day_name = next(name for name in names if name.endswith("day.csv"))
    readme_name = next(name for name in names if name.lower().endswith("readme.txt"))
    hour_text = read_zip_member(zip_path, hour_name).decode("utf-8", errors="replace").splitlines()
    day_text = read_zip_member(zip_path, day_name).decode("utf-8", errors="replace").splitlines()
    payload = {
        "local_partition/Readme.txt": read_zip_member(zip_path, readme_name),
        "mec_partition/day_sample.csv": ("\n".join(day_text[:60]) + "\n").encode("utf-8"),
        "cloud_partition/hour_sample.csv": ("\n".join(hour_text[:120]) + "\n").encode("utf-8"),
    }
    note = "Original UCI hour.csv/day.csv/Readme.txt were copied; hour and day CSVs were limited to a documented row sample for manageable package size."
    return build_archive(entry, payload, "CLOUD_ALLOWED", note)


def build_sensor(entry):
    return build_csv_sample(entry, "air4life.csv", "sensor", rows_limit=150)


def build_mixed(entry):
    readme_url = "https://zenodo.org/api/records/23198408/files/README.md/content"
    reference = download("gsbp_cp_README.md", readme_url)
    rng = random.Random(42)
    telemetry = []
    for index in range(80):
        telemetry.append(
            [
                f"EDGE-{index:03d}",
                round(rng.uniform(18.0, 32.0), 2),
                round(rng.uniform(30.0, 80.0), 2),
                round(rng.uniform(0.1, 9.9), 3),
                "normal" if index % 11 else "anomaly",
            ]
        )
    payload = {
        "local_partition/telemetry.csv": csv_bytes(["device_id", "temperature_c", "humidity_pct", "vibration", "label"], telemetry[:30]),
        "mec_partition/telemetry.csv": csv_bytes(["device_id", "temperature_c", "humidity_pct", "vibration", "label"], telemetry[30:55]),
        "cloud_partition/telemetry.csv": csv_bytes(["device_id", "temperature_c", "humidity_pct", "vibration", "label"], telemetry[55:]),
        "mec_partition/task_config.json": json.dumps(
            {"privacy_policy": "CLOUD_ALLOWED", "operations": ["aggregate", "normalize", "classify"], "seed": 42},
            indent=2,
        ).encode("utf-8"),
        "cloud_partition/summary.txt": "Synthetic mixed-format workload generated with seed 42 for SecureDT storage tests.\n".encode("utf-8"),
        "metadata/GSBP-CP_REFERENCE_README.md": reference.read_bytes(),
    }
    rng = random.Random(7)
    image = Image.new("RGB", (32, 32))
    image.putdata([(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(32 * 32)])
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    payload["local_partition/synthetic_sensor_map.png"] = buffer.getvalue()
    note = (
        "All telemetry/task/image files in this package are SYNTHETIC, generated locally with fixed seeds 42 and 7. "
        "They are not copied from GSBP-CP. The CC BY 4.0 GSBP-CP README is included only as a documented reference to a real mixed-format public dataset."
    )
    return build_archive(entry, payload, "CLOUD_ALLOWED", note)


def main():
    builders = {
        "secureDT_dataset_01_healthcare": build_healthcare,
        "secureDT_dataset_02_medical_images": build_medical_images,
        "secureDT_dataset_03_network_traffic": lambda entry: build_csv_sample(entry, "replay_attack.csv", "network"),
        "secureDT_dataset_04_cybersecurity_logs": lambda entry: build_csv_sample(entry, "uav_ground_telemetry.csv", "cyber"),
        "secureDT_dataset_05_tabular_data": build_iris,
        "secureDT_dataset_06_image_classification": build_mnist,
        "secureDT_dataset_07_text_processing": build_paws,
        "secureDT_dataset_08_timeseries": build_bike,
        "secureDT_dataset_09_sensor_telemetry": build_sensor,
        "secureDT_dataset_10_mixed_formats": build_mixed,
    }
    for entry in DATASETS:
        builder = builders[entry["slug"]]
        target = builder(entry)
        with zipfile.ZipFile(target) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f"Generated package failed ZIP integrity: {target} ({bad})")
            count = len([name for name in archive.namelist()])
        print(f"{entry['slug']}: {target.name} {target.stat().st_size} bytes, {count} entries, integrity OK")


if __name__ == "__main__":
    main()
