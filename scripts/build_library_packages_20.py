"""
Build the twenty additional SecureDT dataset library ZIP packages (datasets 11-30).

Every package is built from files downloaded from the verified URLs recorded
in datasets/library.py (which must already contain the 20 new catalog
entries). Packages follow the same layout as the original ten: manifest.json
at the root, inventory.csv, metadata/dataset_info.json and three suggested
partitions, plus original/ (source files as downloaded, or the documented
sample), metadata/source_and_license.txt, metadata/file_inventory.csv and
partition_plan/*_partition_manifest.json with row ranges and SHA-256 values.

Nothing is generated synthetically: samples are documented contiguous or
stride samples of the real source files, and reconstruction metadata records
exactly how the partitioned content recombines.
"""

import csv
import hashlib
import io
import json
import os
import struct
import sys
import tarfile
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

from datasets.library import DATASETS, VERIFIED_ON_20, library_root  # noqa: E402

CACHE_DIR = BASE_DIR / "data_storage" / "library_source_cache"
PARTITION_NAMES = {
    "PART-LOCAL": "LOCAL_STORAGE",
    "PART-MEC": "MEC_STORAGE",
    "PART-CLOUD": "CLOUD_STORAGE",
}
TIER_DIRS = ["local_partition", "mec_partition", "cloud_partition"]
MAX_ARCHIVE_BYTES = 120 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 100 * 1024 * 1024
MAX_FILE_COUNT = 2000


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(name: str, url: str, timeout: int = 900) -> Path:
    import time

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target = CACHE_DIR / name
    if target.is_file() and target.stat().st_size > 0:
        print(f"  cache hit {name} ({target.stat().st_size} bytes)")
        return target
    partial = CACHE_DIR / (name + ".part")
    last_error = None
    for attempt in range(1, 4):
        try:
            resume_from = partial.stat().st_size if partial.is_file() else 0
            headers = {"Range": f"bytes={resume_from}-"} if resume_from else {}
            print(f"  downloading {name} (attempt {attempt}, resume {resume_from}) from {url}")
            response = requests.get(url, timeout=timeout, stream=True, headers=headers)
            response.raise_for_status()
            if resume_from and response.status_code != 206:
                resume_from = 0
            written = resume_from
            reported = resume_from
            with open(partial, "ab" if resume_from else "wb") as handle:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        handle.write(chunk)
                        written += len(chunk)
                        if written - reported >= 25 * 1024 * 1024:
                            reported = written
                            print(f"    {name}: {written // (1024 * 1024)} MB", flush=True)
            if written == 0:
                raise RuntimeError(f"empty download for {name}")
            os.replace(partial, target)
            print(f"  downloaded {name}: {written} bytes sha256={sha256_file(target)}")
            return target
        except Exception as exc:
            last_error = exc
            print(f"  download attempt {attempt} failed for {name}: {exc} (keeping partial for resume)")
            time.sleep(5 * attempt)
    raise RuntimeError(f"download failed after 3 attempts: {name} from {url}: {last_error}")


def csv_bytes(header, rows) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def read_zip_member(zip_path: Path, predicate):
    with zipfile.ZipFile(zip_path) as archive:
        names = [n for n in archive.namelist() if not n.endswith("/")]
        match = next((n for n in names if predicate(n)), None)
        if match is None:
            raise RuntimeError(f"No member matching predicate in {zip_path}: {names[:10]}")
        return match, archive.read(match)


def line_ranges(total: int, count: int = 3):
    ranges = []
    start = 0
    for index in range(count):
        size = (total - start) // (count - index)
        ranges.append((start, start + size))
        start += size
    return ranges


def row_partitions(raw: bytes, stem: str, header_count: int = 1, footer_count: int = 0, added_header: bytes = None):
    lines = raw.splitlines()
    body_end = len(lines) - footer_count if footer_count else len(lines)
    header = lines[:header_count]
    footer = lines[body_end:]
    data = lines[header_count:body_end]
    payload = {}
    ranges = {}
    paths = []
    for (start, end), tier_dir in zip(line_ranges(len(data)), TIER_DIRS):
        part_lines = []
        if added_header is not None:
            part_lines.append(added_header)
        else:
            part_lines.extend(header)
        part_lines.extend(data[start:end])
        if tier_dir == "cloud_partition":
            part_lines.extend(footer)
        path = f"{tier_dir}/{stem}_part{TIER_DIRS.index(tier_dir) + 1:02d}.txt"
        payload[path] = b"\n".join(part_lines) + b"\n"
        ranges[path] = {"data_rows": [start + 1, end], "header_lines": header_count if added_header is None else 1}
        paths.append(path)
    info = {
        "header_lines": header_count,
        "footer_lines": footer_count,
        "added_header": added_header is not None,
        "data_rows_total": len(data),
        "partition_files": paths,
    }
    return payload, ranges, info


def clinical_policies(partition_paths):
    policies = {}
    for path in partition_paths:
        if path.startswith("mec_partition/"):
            policies[path] = "TRUSTED_EDGE"
        elif path.startswith("cloud_partition/"):
            policies[path] = "CLOUD_ALLOWED"
        else:
            policies[path] = "LOCAL_ONLY"
    return policies


def png_bytes(array) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(np.asarray(array, dtype=np.uint8)).save(buffer, format="PNG")
    return buffer.getvalue()


def build_archive20(entry, payload, privacy_policy, transformation_note, scope="FULL",
                    file_policies=None, ranges=None, reconstruction=None, source_files=None,
                    candidate_disposition=""):
    library_root().mkdir(parents=True, exist_ok=True)
    target = library_root() / entry["package_filename"]
    payload = dict(payload)
    file_policies = file_policies or {}
    ranges = ranges or {}

    def policy_for(path):
        return file_policies.get(path, privacy_policy)

    def tier_for(path):
        first = path.split("/", 1)[0]
        mapping = {
            "local_partition": ("PART-LOCAL", "LOCAL_STORAGE"),
            "mec_partition": ("PART-MEC", "MEC_STORAGE"),
            "cloud_partition": ("PART-CLOUD", "CLOUD_STORAGE"),
        }
        return mapping.get(first, ("PART-LOCAL", "LOCAL_STORAGE"))

    source_text = "\n".join([
        f"Dataset: {entry['name']}",
        f"Source: {entry['source_name']} - {entry['source_url']}",
        f"Direct download URL: {entry['download_url']}",
        f"License: {entry['license_name']} - {entry['license_url']}",
        f"Usage conditions: {entry['usage_conditions']}",
        f"Verified / downloaded: {VERIFIED_ON_20}",
        f"Scope of this package: {scope}",
        "",
        candidate_disposition,
        "",
        "Source files downloaded for this package:",
        *[f"- {item['name']} ({item['size_bytes']} bytes, sha256 {item['sha256']}) from {item['url']}" for item in (source_files or [])],
        "",
        "No executable files are included. Downloaded files are never executed by SecureDT.",
        "",
    ])
    payload["metadata/source_and_license.txt"] = source_text.encode("utf-8")
    payload["metadata/dataset_info.json"] = json.dumps({
        "dataset_id": entry["slug"],
        "dataset_name": entry["name"],
        "category": entry["category"],
        "description": entry["description"],
        "source_name": entry["source_name"],
        "source_url": entry["source_url"],
        "license": entry["license_name"],
        "license_url": entry["license_url"],
        "usage_conditions": entry["usage_conditions"],
        "verified_on": VERIFIED_ON_20,
        "downloaded_on": VERIFIED_ON_20,
        "distribution": "REAL PUBLIC DATA",
        "scope": scope,
        "transformations": transformation_note,
        "candidate_disposition": candidate_disposition,
        "privacy_policy": privacy_policy,
        "source_files": source_files or [],
        "reconstruction": reconstruction or {},
        "file_policies": file_policies,
    }, indent=2, sort_keys=True).encode("utf-8")

    for tier_dir, (partition_id, tier) in zip(TIER_DIRS, PARTITION_NAMES.items()):
        files = []
        tier_policy = privacy_policy
        for path in sorted(p for p in payload if p.startswith(tier_dir + "/")):
            tier_policy = policy_for(path)
            files.append({
                "path": path,
                "size_bytes": len(payload[path]),
                "sha256": sha256(payload[path]),
                "row_range": ranges.get(path),
            })
        payload[f"partition_plan/{tier_dir.replace('_partition', '')}_partition_manifest.json"] = json.dumps({
            "schema": "securedt.partition_plan.v1",
            "dataset_slug": entry["slug"],
            "tier": tier,
            "partition_id": partition_id,
            "privacy_policy": tier_policy,
            "files": files,
            "reconstruction": reconstruction or {},
        }, indent=2, sort_keys=True).encode("utf-8")

    readme = [
        f"# {entry['name']}",
        "",
        f"Source: {entry['source_name']} - {entry['source_url']}",
        f"License / usage: {entry['license_name']} - {entry['license_url']}",
        f"Verified / downloaded: {VERIFIED_ON_20}",
        f"Distribution: REAL PUBLIC DATA ({scope})",
        "",
        "## Transformation and redistribution notes",
        transformation_note,
        "",
        candidate_disposition,
        "",
        "## Reconstruction",
        json.dumps(reconstruction or {}, indent=2, sort_keys=True),
        "",
        "## Suggested partition placement",
        "local_partition, mec_partition, and cloud_partition describe SUGGESTED placement only.",
        "The backend reads manifest.json, validates current privacy policy and capacity, and performs actual storage placement after upload.",
        "partition_plan/*_partition_manifest.json records the actual files, sizes, SHA-256 values and row ranges in each suggested partition.",
        "",
        "## Package contents",
        *[f"- {path}" for path in sorted(payload)],
        "- inventory.csv",
        "- metadata/file_inventory.csv",
        "- manifest.json",
        "",
        "No executable files are included. Downloaded files are never executed by SecureDT.",
        "",
    ]
    payload["README.md"] = "\n".join(readme).encode("utf-8")

    inventory_rows = []
    for path in sorted(payload):
        partition_id, tier = tier_for(path)
        inventory_rows.append([path, len(payload[path]), sha256(payload[path]), partition_id, tier, policy_for(path)])
    inventory = csv_bytes(
        ["path", "size_bytes", "sha256", "partition_id", "suggested_storage", "privacy_policy"],
        inventory_rows,
    )
    payload["metadata/file_inventory.csv"] = inventory
    payload["inventory.csv"] = inventory

    manifest_files = []
    for path in sorted(payload):
        partition_id, tier = tier_for(path)
        manifest_files.append({
            "path": path,
            "size_bytes": len(payload[path]),
            "partition_id": partition_id,
            "storage_destination": tier,
            "privacy_policy": policy_for(path),
            "sha256": sha256(payload[path]),
            "category": entry["category"],
        })

    def dominant_policy(prefix):
        values = [policy_for(p) for p in payload if p.startswith(prefix)]
        return values[0] if values else privacy_policy

    manifest = {
        "schema": "securedt.dataset.v1",
        "dataset_id": entry["slug"],
        "dataset_name": entry["name"],
        "description": entry["description"],
        "source_url": entry["source_url"],
        "license": entry["license_name"],
        "privacy_policy": privacy_policy,
        "scope": scope,
        "partitions": [
            {
                "partition_id": "PART-LOCAL",
                "name": "Local partition",
                "suggested_destination": "LOCAL_STORAGE",
                "privacy_policy": dominant_policy("local_partition/"),
            },
            {
                "partition_id": "PART-MEC",
                "name": "MEC partition",
                "suggested_destination": "MEC_STORAGE",
                "privacy_policy": dominant_policy("mec_partition/"),
            },
            {
                "partition_id": "PART-CLOUD",
                "name": "Cloud partition",
                "suggested_destination": "CLOUD_STORAGE",
                "privacy_policy": dominant_policy("cloud_partition/"),
            },
        ],
        "allocation_config": {
            "strategy": "folder + metadata aware, capacity checked, privacy enforced",
            "allowed_privacy_policies": ["LOCAL_ONLY", "TRUSTED_EDGE", "CLOUD_ALLOWED"],
            "note": "Folder names are suggestions; the backend may block or reroute placement.",
        },
        "reconstruction": reconstruction or {},
        "source_files": source_files or [],
        "files": manifest_files,
    }
    payload["manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")

    if len(payload) > MAX_FILE_COUNT:
        raise RuntimeError(f"{entry['slug']}: {len(payload)} files exceeds the {MAX_FILE_COUNT} file ingest limit")
    for path, data in payload.items():
        if len(data) > MAX_SINGLE_FILE_BYTES:
            raise RuntimeError(f"{entry['slug']}: {path} exceeds the 100 MB single-file ingest limit")

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, data in sorted(payload.items()):
            archive.writestr(path, data)
    size = target.stat().st_size
    if size > MAX_ARCHIVE_BYTES:
        raise RuntimeError(f"{entry['slug']}: package {size} bytes exceeds the 120 MB archive ingest limit")
    with zipfile.ZipFile(target) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"{entry['slug']}: generated package failed ZIP integrity ({bad})")
        count = len(archive.namelist())
    print(f"BUILT {entry['slug']}: {target.name} {size} bytes, {count} entries, integrity OK")
    return target


def source_info(path: Path, url: str):
    return {"name": path.name, "size_bytes": path.stat().st_size, "sha256": sha256_file(path), "url": url}


def build_diabetes130(entry):
    cache = download("uci296_diabetes130.zip", entry["download_url"])
    _, diabetic = read_zip_member(cache, lambda n: n.endswith("diabetic_data.csv"))
    _, mapping = read_zip_member(cache, lambda n: n.endswith("IDS_mapping.csv"))
    parts, ranges, info = row_partitions(diabetic, "diabetic_data")
    payload = {"original/diabetic_data.csv": diabetic, "original/IDS_mapping.csv": mapping, **parts}
    note = "Official UCI zip members are copied unchanged under original/. diabetic_data.csv rows are split into three non-overlapping ranges with the header repeated; no values were altered."
    recon = {"method": "row_concat", "original_path": "original/diabetic_data.csv", **info}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "source_files": [source_info(cache, entry["download_url"])],
    }


def build_pima(entry):
    cache = download("pima-indians-diabetes.data", entry["download_url"])
    raw = cache.read_bytes()
    lines = raw.splitlines()
    assert len(lines) == 768, f"Pima: expected 768 rows, got {len(lines)}"
    for line in lines:
        assert len(line.decode("utf-8", "replace").split(",")) == 9, "Pima: unexpected field count"
    header = b"Pregnancies,PlasmaGlucose,DiastolicBloodPressure,TricepsSkinFoldThickness,2-HourSerumInsulin,BMI,DiabetesPedigreeFunction,Age,Class"
    parts, ranges, info = row_partitions(raw, "pima", header_count=0, added_header=header)
    payload = {"original/pima-indians-diabetes.data": raw, **parts}
    note = (
        "The original UCI headerless data file (via Internet Archive capture of the UCI URL) is preserved unchanged "
        "under original/. Each partition adds the documented column-name header (Pregnancies, PlasmaGlucose, ...) as its "
        "first line; data values are unchanged and in original order."
    )
    disposition = "Candidate as requested (Pima Indians Diabetes). UCI's current repository no longer lists this dataset (verified against the UCI dataset list API on 2026-12-07), so the Internet Archive capture of the original UCI data file (2015-01-18) was used and is documented here."
    recon = {"method": "row_concat", "original_path": "original/pima-indians-diabetes.data", **info}
    return payload, {
        "privacy_policy": "LOCAL_ONLY", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "source_files": [source_info(cache, entry["download_url"])],
        "file_policies": clinical_policies(list(parts)), "candidate_disposition": disposition,
    }


def build_header_csv(entry, cache_name, expected_rows, note_extra=""):
    cache = download(cache_name, entry["download_url"])
    raw = cache.read_bytes()
    lines = raw.splitlines()
    first = lines[0].decode("utf-8", "replace")
    has_header = not first[0].isdigit()
    assert len(lines) - (1 if has_header else 0) == expected_rows, f"{entry['slug']}: expected {expected_rows} rows, got {len(lines)}"
    parts, ranges, info = row_partitions(raw, Path(cache_name).stem, header_count=1 if has_header else 0)
    payload = {f"original/{Path(cache_name).name}": raw, **parts}
    note = "The source CSV is preserved unchanged under original/ and partitioned by contiguous row ranges with the header repeated." + note_extra
    recon = {"method": "row_concat", "original_path": f"original/{Path(cache_name).name}", **info}
    return payload, {
        "privacy_policy": "LOCAL_ONLY", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "source_files": [source_info(cache, entry["download_url"])],
        "file_policies": clinical_policies(list(parts)),
    }


def build_heart_failure(entry):
    return build_header_csv(entry, "uci519_heart_failure.csv", 299)


def build_breast_original(entry):
    return build_header_csv(entry, "uci15_breast_cancer_original.csv", 699)


def build_organamnist(entry):
    cache = download("organamnist.npz", entry["download_url"])
    raw = cache.read_bytes()
    with np.load(io.BytesIO(raw)) as data:
        arrays = {key: data[key] for key in data.files}
    assert {"train_images", "train_labels", "val_images", "val_labels", "test_images", "test_labels"} <= set(arrays)
    payload = {"original/organamnist.npz": raw}
    for split, tier_dir in (("train", "local_partition"), ("val", "mec_partition"), ("test", "mec_partition")):
        buffer = io.BytesIO()
        np.savez_compressed(buffer, images=arrays[f"{split}_images"], labels=arrays[f"{split}_labels"])
        path = f"{tier_dir}/organamnist_{split}.npz"
        payload[path] = buffer.getvalue()
    counts = {}
    for label in arrays["train_labels"].reshape(-1).tolist():
        counts[int(label)] = counts.get(int(label), 0) + 1
    payload["cloud_partition/class_distribution.csv"] = csv_bytes(["label", "train_count"], [[k, counts[k]] for k in sorted(counts)])
    images = arrays["train_images"]
    if images.ndim == 4:
        previews = [images[i, :, :, 0] for i in range(3)]
    else:
        previews = [images[i] for i in range(3)]
    for i, preview in enumerate(previews):
        payload[f"mec_partition/sample_{i:03d}.png"] = png_bytes(preview)
    policies = {
        "original/organamnist.npz": "TRUSTED_EDGE",
        "cloud_partition/class_distribution.csv": "CLOUD_ALLOWED",
    }
    note = (
        "The official organamnist.npz is preserved unchanged under original/. train/val/test arrays are also stored as "
        "split NPZ partitions (train to Local, val+test to MEC) with lossless PNG previews in MEC and a label-count "
        "CSV in Cloud. No pixel or label values were altered."
    )
    recon = {
        "method": "npz_array_concat",
        "original_path": "original/organamnist.npz",
        "array_map": {
            "train_images": "local_partition/organamnist_train.npz:images",
            "train_labels": "local_partition/organamnist_train.npz:labels",
            "val_images": "mec_partition/organamnist_val.npz:images",
            "val_labels": "mec_partition/organamnist_val.npz:labels",
            "test_images": "mec_partition/organamnist_test.npz:images",
            "test_labels": "mec_partition/organamnist_test.npz:labels",
        },
    }
    return payload, {
        "privacy_policy": "TRUSTED_EDGE", "transformation_note": note,
        "file_policies": policies, "reconstruction": recon,
        "source_files": [source_info(cache, entry["download_url"])],
    }


def build_ctu13(entry):
    cache = download("ctu13_capture46.binetflow", entry["download_url"])
    raw = cache.read_bytes()
    readme = download("ctu13_capture46_README.md", "https://mcfp.felk.cvut.cz/publicDatasets/CTU-Malware-Capture-Botnet-46/README.md")
    parts, ranges, info = row_partitions(raw, "capture20110815-2", header_count=1)
    payload = {
        "original/capture20110815-2.binetflow.2format": raw,
        "original/README_scenario46.md": readme.read_bytes(),
        **parts,
    }
    note = "The complete labeled binetflow file and the scenario README are preserved unchanged under original/. Flow rows are split into three contiguous ranges with the header repeated."
    disposition = "REPLACEMENT for CIC-DDoS2019: the official CIC download (cicresearch.ca.CICDataset/CICDDoS2019) requires a registration form; access controls were not bypassed (verified 2026-12-07). CTU-13 scenario 46 (Virut botnet/DDoS capture, CC BY 2.0) is packaged instead in the same DDoS-detection category."
    recon = {"method": "row_concat", "original_path": "original/capture20110815-2.binetflow.2format", **info}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "candidate_disposition": disposition,
        "source_files": [source_info(cache, entry["download_url"]), source_info(readme, "https://mcfp.felk.cvut.cz/publicDatasets/CTU-Malware-Capture-Botnet-46/README.md")],
    }


def build_iot23(entry):
    cache = download("iot23_capture1-1.conn.log.labeled", entry["download_url"])
    raw = cache.read_bytes()
    readme = download("iot23_capture1-1_README.md", "https://mcfp.felk.cvut.cz/publicDatasets/IoT-23-Dataset/IndividualScenarios/CTU-IoT-Malware-Capture-1-1/README.md")
    lines = raw.splitlines()
    header_count = 0
    while header_count < len(lines) and lines[header_count].startswith(b"#"):
        header_count += 1
    footer_count = 0
    while footer_count < len(lines) - header_count and lines[len(lines) - 1 - footer_count].startswith(b"#"):
        footer_count += 1
    parts, ranges, info = row_partitions(raw, "conn_log_labeled", header_count=header_count, footer_count=footer_count)
    payload = {
        "original/CTU-IoT-Malware-1-1.conn.log.labeled": raw,
        "original/README_capture1-1.md": readme.read_bytes(),
        **parts,
    }
    note = "The complete labeled conn log and capture README are preserved unchanged under original/. Zeek header lines (#fields/#types/...) are repeated in every partition and the trailing #close line is kept with the cloud partition."
    disposition = "REPLACEMENT for CSE-CIC-IDS2018: the official CIC dataset page requires a registration form for download (verified 2026-12-07); access controls were not bypassed. IoT-23 capture 1-1 labeled conn log (CC BY 2.0) is packaged instead in the intrusion-detection category."
    recon = {"method": "row_concat", "original_path": "original/CTU-IoT-Malware-1-1.conn.log.labeled", **info}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "candidate_disposition": disposition,
        "source_files": [source_info(cache, entry["download_url"]), source_info(readme, "https://mcfp.felk.cvut.cz/publicDatasets/IoT-23-Dataset/IndividualScenarios/CTU-IoT-Malware-Capture-1-1/README.md")],
    }


def build_zenodo_flow_sample(entry, cache_name, target_rows=12000):
    cache = download(cache_name, entry["download_url"])
    with zipfile.ZipFile(cache) as archive:
        names = [n for n in archive.namelist() if not n.endswith("/")]
        csv_names = [n for n in names if n.lower().endswith(".csv")]
        print(f"  {entry['slug']} zip members: {names[:8]}")
        member = max(csv_names, key=lambda n: archive.getinfo(n).file_size)
        raw = archive.read(member)
    lines = raw.splitlines()
    header, rows = lines[0], lines[1:]
    stride = max(1, len(rows) // target_rows)
    sampled = rows[::stride]
    sample_raw = b"\n".join([header, *sampled]) + b"\n"
    parts, ranges, info = row_partitions(sample_raw, "sample", header_count=1)
    stem = Path(member).stem
    payload = {f"original/{stem}_stride{stride}_sample.csv": sample_raw, **parts}
    note = (
        f"Documented deterministic stride sample (every {stride}-th data row, {len(sampled)} of {len(rows)} rows) of the "
        f"official CSV member {member}; the sample is preserved under original/ and split into three contiguous ranges."
    )
    recon = {"method": "row_concat_sample", "original_path": f"original/{stem}_stride{stride}_sample.csv",
             "source_member": member, "source_data_rows": len(rows), "stride": stride, **info}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "scope": "DOCUMENTED SAMPLE",
        "source_files": [source_info(cache, entry["download_url"])],
    }


def build_shiot(entry):
    payload, kwargs = build_zenodo_flow_sample(entry, "zenodo_shiot_ddos_flows.zip")
    kwargs["candidate_disposition"] = "REPLACEMENT for Bot-IoT: the official UNSW page distributes 69.3 GB of pcaps and a 16.7 GB flow CSV via SharePoint (verified 2026-12-07), which is not downloadable within this deployment's disk/ingest limits. The CC BY 4.0 SHIoT-DDoS flow records are packaged instead in the IoT botnet/DDoS category; official Bot-IoT link: https://research.unsw.edu.au/projects/bot-iot-dataset"
    kwargs["transformation_note"] += " SHIoT-DDoS source zip SHA-256 is recorded in metadata/source_and_license.txt."
    return payload, kwargs


def build_iotid20(entry):
    payload, kwargs = build_zenodo_flow_sample(entry, "zenodo_iotid20_packet_labels.zip")
    kwargs["candidate_disposition"] = "REPLACEMENT for TON_IoT: the official UNSW SharePoint distribution (network/OS/IoT telemetry, many GB) and the University of Queensland NetFlow mirror were not downloadable without authentication in this deployment (verified 2026-12-07). The authors' CC BY 4.0 packet-level IoTID20 labels (derived from the IoTID20 source captures) are packaged instead in the IoT telemetry category; official TON_IoT link: https://research.unsw.edu.au/projects/toniot-datasets"
    return payload, kwargs


def build_nsl_kdd(entry):
    train_url = "https://zenodo.org/records/3768048/files/KDDTrain+.txt?download=1"
    test_url = "https://zenodo.org/records/3768048/files/KDDTest+.txt?download=1"
    train_cache = download("KDDTrain+.txt", train_url)
    test_cache = download("KDDTest+.txt", test_url)
    payload = {}
    ranges = {}
    recon_files = {}
    for cache, label in ((train_cache, "KDDTrain"), (test_cache, "KDDTest")):
        raw = cache.read_bytes()
        payload[f"original/{label}.txt"] = raw
        parts, part_ranges, info = row_partitions(raw, label, header_count=0)
        payload.update(parts)
        ranges.update(part_ranges)
        recon_files[label] = info
    note = "Complete KDDTrain+.txt and KDDTest+.txt are preserved unchanged under original/. Each file's rows are split into three contiguous ranges (no header exists in the source; CSV-style records kept verbatim)."
    recon = {"method": "row_concat_multi", "files": recon_files}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon,
        "source_files": [source_info(train_cache, train_url), source_info(test_cache, test_url)],
    }


def build_mnist(entry):
    cache = download("mnist.npz", entry["download_url"])
    raw = cache.read_bytes()
    with np.load(io.BytesIO(raw)) as data:
        arrays = {key: data[key] for key in data.files}
    assert {"x_train", "y_train", "x_test", "y_test"} <= set(arrays), arrays.keys()
    payload = {"original/mnist.npz": raw}
    buffer = io.BytesIO()
    np.savez_compressed(buffer, images=arrays["x_train"], labels=arrays["y_train"])
    payload["local_partition/mnist_train.npz"] = buffer.getvalue()
    buffer = io.BytesIO()
    np.savez_compressed(buffer, images=arrays["x_test"], labels=arrays["y_test"])
    payload["mec_partition/mnist_test.npz"] = buffer.getvalue()
    label_rows = [[f"train/{i}", int(v)] for i, v in enumerate(arrays["y_train"])]
    label_rows += [[f"test/{i}", int(v)] for i, v in enumerate(arrays["y_test"])]
    payload["cloud_partition/labels.csv"] = csv_bytes(["split_index", "label"], label_rows)
    for split, tier_dir, count in (("x_train", "mec_partition", 15), ("x_test", "cloud_partition", 15)):
        for i in range(count):
            payload[f"{tier_dir}/sample_{split[-5:]}_{i:02d}.png"] = png_bytes(arrays[split][i])
    note = "The complete mnist.npz is preserved unchanged. Train and test arrays are stored as split NPZ partitions (Local/MEC); Cloud holds the full 70,000-row label index and lossless PNG previews sampled from both splits."
    recon = {
        "method": "npz_array_concat",
        "original_path": "original/mnist.npz",
        "array_map": {
            "x_train": "local_partition/mnist_train.npz:images",
            "y_train": "local_partition/mnist_train.npz:labels",
            "x_test": "mec_partition/mnist_test.npz:images",
            "y_test": "mec_partition/mnist_test.npz:labels",
        },
    }
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note,
        "reconstruction": recon, "source_files": [source_info(cache, entry["download_url"])],
    }


def parse_idx_images(gz_path: Path):
    import gzip
    raw = gzip.decompress(gz_path.read_bytes())
    magic, count, rows, cols = struct.unpack(">IIII", raw[:16])
    assert magic == 2051, magic
    return np.frombuffer(raw[16:], dtype=np.uint8).reshape(count, rows, cols)


def parse_idx_labels(gz_path: Path):
    import gzip
    raw = gzip.decompress(gz_path.read_bytes())
    magic, count = struct.unpack(">II", raw[:8])
    assert magic == 2049, magic
    return np.frombuffer(raw[8:], dtype=np.uint8).copy()


def image_sample_payload(samples, labels_header, originals):
    payload = dict(originals)
    manifest_rows = []
    per_tier_rows = {tier_dir: [] for tier_dir in TIER_DIRS}
    for index, (stored_name, label_values, png) in enumerate(samples):
        tier_dir = TIER_DIRS[index % 3]
        path = f"{tier_dir}/{stored_name}"
        payload[path] = png
        manifest_rows.append([*label_values, tier_dir, path, sha256(png)])
        per_tier_rows[tier_dir].append([stored_name, *label_values, sha256(png)])
    payload["original/labels_sample_manifest.csv"] = csv_bytes(
        [*labels_header, "tier", "stored_path", "sha256"], manifest_rows)
    for tier_dir, rows in per_tier_rows.items():
        payload[f"{tier_dir}/labels.csv"] = csv_bytes([ "filename", *labels_header, "sha256"], rows)
    return payload


def build_fashion(entry):
    base = "https://github.com/zalandoresearch/fashion-mnist/raw/master/data/fashion"
    files = {}
    for name in ("train-images-idx3-ubyte.gz", "train-labels-idx1-ubyte.gz", "t10k-images-idx3-ubyte.gz", "t10k-labels-idx1-ubyte.gz"):
        files[name] = download(f"fashion_{name}", f"{base}/{name}")
    license_cache = download("fashion_mnist_LICENSE", "https://raw.githubusercontent.com/zalandoresearch/fashion-mnist/master/LICENSE")
    train_images = parse_idx_images(files["train-images-idx3-ubyte.gz"])
    train_labels = parse_idx_labels(files["train-labels-idx1-ubyte.gz"])
    samples = []
    for cls in range(10):
        indices = [i for i, v in enumerate(train_labels.tolist()) if v == cls][:120]
        for i in indices:
            samples.append((f"class{cls}_idx{i:05d}.png", [cls, i], png_bytes(train_images[i])))
    originals = {f"original/{name}": path.read_bytes() for name, path in files.items()}
    originals["original/LICENSE.txt"] = license_cache.read_bytes()
    payload = image_sample_payload(samples, ["label", "orig_train_index"], originals)
    note = "All four official IDX .gz files are preserved unchanged under original/. The partitioned PNGs are a deterministic stratified sample (first 120 train images per class, lossless PNG encoding of the exact pixels) for inspection; file_for_store limits (100 MB single file / 2000 files) preclude 70,000 individual partition files."
    recon = {"method": "sample_inventory", "labels_manifest": "original/labels_sample_manifest.csv", "sample_count": len(samples),
             "full_source_files": sorted(files)}
    src = [source_info(path, f"{base}/{name}") for name, path in files.items()]
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note,
        "reconstruction": recon, "scope": "FULL ORIGINAL + SAMPLE PARTITIONS", "source_files": src,
    }


def hf_image_png(cell) -> bytes:
    if isinstance(cell, dict) and cell.get("bytes"):
        image = Image.open(io.BytesIO(cell["bytes"]))
    elif isinstance(cell, (bytes, bytearray)):
        image = Image.open(io.BytesIO(bytes(cell)))
    else:
        image = cell
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def build_cifar_hf(entry, cache_name, readme_url, per_class, toronto_note):
    import pyarrow.parquet as pq

    cache = download(cache_name, entry["download_url"])
    readme = download(cache_name.replace("train.parquet", "README.md"), readme_url)
    table = pq.read_table(cache)
    columns = table.column_names
    fine_name = "fine_label" if "fine_label" in columns else "label"
    images = table.column("img").to_pylist()
    fine = table.column(fine_name).to_pylist()
    coarse = table.column("coarse_label").to_pylist() if "coarse_label" in columns else fine
    samples = []
    for cls in sorted(set(fine)):
        indices = [i for i, v in enumerate(fine) if v == cls][:per_class]
        for i in indices:
            samples.append((f"c{int(cls)}_idx{i:05d}.png", [int(cls), int(coarse[i]), i], hf_image_png(images[i])))
    originals = {"original/README_hf_dataset_card.md": readme.read_bytes()}
    payload = image_sample_payload(samples, ["fine_label", "coarse_label", "orig_train_index"], originals)
    note = (
        "PNGs are lossless re-encodings of images from the Hugging Face parquet mirror of the official University of "
        "Toronto CIFAR release (first images per class in train order). " + toronto_note +
        " The full train parquet (SHA-256 recorded) exceeds SecureDT's 120 MB archive limit and is retained in the "
        "local source cache."
    )
    recon = {"method": "sample_inventory", "labels_manifest": "original/labels_sample_manifest.csv", "sample_count": len(samples)}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note,
        "reconstruction": recon, "scope": "DOCUMENTED SAMPLE",
        "source_files": [source_info(cache, entry["download_url"]), source_info(readme, readme_url)],
    }


def build_cifar10(entry):
    return build_cifar_hf(
        entry, "hf_cifar10_train.parquet",
        "https://huggingface.co/datasets/cifar10/resolve/main/README.md",
        per_class=120,
        toronto_note="Official Toronto tar: https://www.cs.toronto.edu/~kriz/cifar-10-python.tar.gz (measured ~0.16 MB/s in this deployment, so the HF mirror of the same release was used).",
    )


def build_cifar100(entry):
    return build_cifar_hf(
        entry, "hf_cifar100_train.parquet",
        "https://huggingface.co/datasets/cifar100/resolve/main/README.md",
        per_class=12,
        toronto_note="Official Toronto tar: https://www.cs.toronto.edu/~kriz/cifar-100-python.tar.gz (measured ~0.16 MB/s in this deployment, so the HF mirror of the same release was used).",
    )


def build_gtsrb(entry):
    cache = download("GTSRB-Training_fixed.zip", entry["download_url"])
    samples = []
    originals = {}
    with zipfile.ZipFile(cache) as archive:
        names = archive.namelist()
        for name in names:
            if name.endswith(".csv") and "/GT-" in name:
                originals[f"original/{name}"] = archive.read(name)
        ppm_by_class = {}
        for name in names:
            if name.lower().endswith(".ppm"):
                parts = name.split("/")
                cls_dir = parts[-2] if len(parts) > 1 and parts[-2].isdigit() else Path(name).stem.split("_", 1)[0]
                ppm_by_class.setdefault(cls_dir, []).append(name)
        for cls_dir in sorted(ppm_by_class, key=lambda v: int(v)):
            for name in sorted(ppm_by_class[cls_dir])[:28]:
                image = Image.open(io.BytesIO(archive.read(name))).convert("RGB")
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                stem = Path(name).stem
                samples.append((f"class{cls_dir}_{stem}.png", [int(cls_dir), name], buffer.getvalue()))
    payload = image_sample_payload(samples, ["class_id", "orig_path"], originals)
    note = "PPM images were converted losslessly to PNG (documented sample: first 28 images per class, 43 classes). All 43 original GT-*.csv annotation files are preserved under original/. The full 187 MB training zip (SHA-256 recorded) exceeds SecureDT's 120 MB archive limit and is retained in the local source cache; the official ERDA URL is recorded."
    recon = {"method": "sample_inventory", "labels_manifest": "original/labels_sample_manifest.csv", "sample_count": len(samples)}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note,
        "reconstruction": recon, "scope": "DOCUMENTED SAMPLE",
        "source_files": [source_info(cache, entry["download_url"])],
    }


def build_imdb(entry):
    cache = download("aclImdb_v1.tar.gz", entry["download_url"])
    payload = {}
    manifest_rows = []
    per_tier = {tier_dir: [] for tier_dir in TIER_DIRS}
    counter = 0
    with tarfile.open(cache, "r|*") as tar:
        taken = {"pos": [], "neg": []}
        for member in tar:
            if not member.isfile() or not member.name.endswith(".txt"):
                continue
            for sentiment in ("pos", "neg"):
                if f"/train/{sentiment}/" in member.name and len(taken[sentiment]) < 300:
                    taken[sentiment].append((member.name, tar.extractfile(member).read()))
                    break
            if len(taken["pos"]) >= 300 and len(taken["neg"]) >= 300:
                break
        for sentiment in ("pos", "neg"):
            for name, data in sorted(taken[sentiment]):
                tier_dir = TIER_DIRS[counter % 3]
                stored = f"{sentiment}_{Path(name).name}"
                payload[f"{tier_dir}/{stored}"] = data
                payload[f"original/aclImdb_train/{sentiment}/{Path(name).name}"] = data
                manifest_rows.append([name, sentiment, tier_dir, f"{tier_dir}/{stored}", sha256(data)])
                per_tier[tier_dir].append([stored, sentiment, sha256(data)])
                counter += 1
    payload["original/labels_sample_manifest.csv"] = csv_bytes(
        ["orig_path", "sentiment", "tier", "stored_path", "sha256"], manifest_rows)
    for tier_dir, rows in per_tier.items():
        payload[f"{tier_dir}/labels.csv"] = csv_bytes(["filename", "sentiment", "sha256"], rows)
    note = "Review .txt files are byte-verbatim copies of the first 300 positive and 300 negative train reviews encountered in the official tar, preserved under original/aclImdb_train/ and partitioned round-robin across tiers. The full 84 MB tar (SHA-256 recorded) is retained in the local source cache."
    recon = {"method": "sample_inventory_with_originals", "labels_manifest": "original/labels_sample_manifest.csv", "sample_count": counter}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note,
        "reconstruction": recon, "scope": "DOCUMENTED SAMPLE",
        "source_files": [source_info(cache, entry["download_url"])],
    }


def build_agnews(entry):
    cache = download("ag_news_train.parquet", entry["download_url"])
    frame = pd.read_parquet(cache)
    assert {"text", "label"} <= set(frame.columns), frame.columns.tolist()
    rows = []
    for cls in sorted(frame["label"].unique().tolist()):
        subset = frame[frame["label"] == cls].head(225)
        rows.extend([[str(text), int(label)] for text, label in zip(subset["text"], subset["label"])])
    sample_raw = csv_bytes(["text", "label"], rows)
    parts, ranges, info = row_partitions(sample_raw, "ag_news_sample", header_count=1)
    payload = {"original/ag_news_train_sample.csv": sample_raw, **parts}
    note = "Documented stratified sample: first 225 train rows per class (900 total) in source order, preserved under original/ and split into three contiguous ranges. Full parquet files remain at the recorded Hugging Face URLs; train parquet SHA-256 is recorded."
    recon = {"method": "row_concat_sample", "original_path": "original/ag_news_train_sample.csv", "source_rows_total": int(len(frame)), **info}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "scope": "DOCUMENTED SAMPLE",
        "source_files": [source_info(cache, entry["download_url"])],
    }


def build_zip_member_csv(entry, cache_name, member_suffix, original_name, disposition=""):
    cache = download(cache_name, entry["download_url"])
    member, raw = read_zip_member(cache, lambda n: n.endswith(member_suffix))
    parts, ranges, info = row_partitions(raw, Path(original_name).stem, header_count=1)
    payload = {f"original/{original_name}": raw, **parts}
    note = f"Official UCI zip member {member} is preserved unchanged under original/ and partitioned by contiguous row ranges with the header repeated."
    recon = {"method": "row_concat", "original_path": f"original/{original_name}", "source_member": member, **info}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "candidate_disposition": disposition,
        "source_files": [source_info(cache, entry["download_url"])],
    }


def build_appliances(entry):
    return build_zip_member_csv(entry, "uci374_appliances.zip", "energydata_complete.csv", "energydata_complete.csv")


def build_beijing(entry):
    try:
        return build_zip_member_csv(entry, "uci381_beijing.zip", ".csv", "PRSA_data_2010.1.1-2014.12.31.csv")
    except Exception:
        cache = download("uci381_beijing_data.csv", "https://archive.ics.uci.edu/static/public/381/data.csv")
        entry = {**entry, "download_url": "https://archive.ics.uci.edu/static/public/381/data.csv"}
        raw = cache.read_bytes()
        parts, ranges, info = row_partitions(raw, "PRSA_data", header_count=1)
        payload = {"original/PRSA_data_2010.1.1-2014.12.31.csv": raw, **parts}
        note = "UCI data.csv for dataset 381 is preserved unchanged under original/ and partitioned by contiguous row ranges with the header repeated."
        recon = {"method": "row_concat", "original_path": "original/PRSA_data_2010.1.1-2014.12.31.csv", **info}
        return payload, {
            "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
            "reconstruction": recon, "source_files": [source_info(cache, entry["download_url"])],
        }


def build_electricity(entry):
    cache = download("uci321_electricity.zip", entry["download_url"])
    digest = hashlib.sha256()
    captured = []
    member_name = None
    with zipfile.ZipFile(cache) as archive:
        member_name = next(n for n in archive.namelist() if n.endswith("LD2011_2014.txt"))
        with archive.open(member_name) as handle:
            for line in handle:
                digest.update(line)
                if len(captured) < 2001:
                    captured.append(line.rstrip(b"\r\n"))
    sample_raw = b"\n".join(captured) + b"\n"
    parts, ranges, info = row_partitions(sample_raw, "LD2011_2014_sample", header_count=1)
    payload = {"original/LD2011_2014_prefix_sample.txt": sample_raw, **parts}
    note = "Documented contiguous prefix sample (header + first 2,000 data rows) of LD2011_2014.txt. The full 678 MB member (SHA-256 recorded from the complete downloaded member) exceeds SecureDT ingest limits and remains at the official UCI URL; the downloaded zip is retained in the local source cache."
    recon = {"method": "row_concat_sample", "original_path": "original/LD2011_2014_prefix_sample.txt",
             "source_member": member_name, "full_member_sha256": digest.hexdigest(), **info}
    return payload, {
        "privacy_policy": "CLOUD_ALLOWED", "transformation_note": note, "ranges": ranges,
        "reconstruction": recon, "scope": "DOCUMENTED SAMPLE",
        "source_files": [source_info(cache, entry["download_url"])],
    }


BUILDERS = {
    "secureDT_real_dataset_11_diabetes_hospital": build_diabetes130,
    "secureDT_real_dataset_12_pima_diabetes": build_pima,
    "secureDT_real_dataset_13_heart_failure": build_heart_failure,
    "secureDT_real_dataset_14_breast_cancer_original": build_breast_original,
    "secureDT_real_dataset_15_organamnist": build_organamnist,
    "secureDT_real_dataset_16_ctu13_virut": build_ctu13,
    "secureDT_real_dataset_17_iot23_connlog": build_iot23,
    "secureDT_real_dataset_18_shiot_ddos": build_shiot,
    "secureDT_real_dataset_19_iotid20_labels": build_iotid20,
    "secureDT_real_dataset_20_nsl_kdd": build_nsl_kdd,
    "secureDT_real_dataset_21_mnist": build_mnist,
    "secureDT_real_dataset_22_fashion_mnist": build_fashion,
    "secureDT_real_dataset_23_cifar10": build_cifar10,
    "secureDT_real_dataset_24_cifar100": build_cifar100,
    "secureDT_real_dataset_25_gtsrb": build_gtsrb,
    "secureDT_real_dataset_26_imdb_reviews": build_imdb,
    "secureDT_real_dataset_27_ag_news": build_agnews,
    "secureDT_real_dataset_28_appliances_energy": build_appliances,
    "secureDT_real_dataset_29_beijing_pm25": build_beijing,
    "secureDT_real_dataset_30_electricity_load": build_electricity,
}


def main():
    filters = [a.lower() for a in sys.argv[1:]]
    failures = []
    for entry in DATASETS:
        if entry["slug"] not in BUILDERS:
            continue
        if filters and not any(f in entry["slug"].lower() for f in filters):
            continue
        print(f"BUILD {entry['slug']}")
        try:
            payload, kwargs = BUILDERS[entry["slug"]](entry)
            build_archive20(entry, payload, **kwargs)
        except Exception as exc:
            failures.append((entry["slug"], f"{type(exc).__name__}: {exc}"))
            print(f"FAILED {entry['slug']}: {exc}")
    if failures:
        print(f"\n{len(failures)} failures:")
        for slug, error in failures:
            print(f"  {slug}: {error}")
        raise SystemExit(1)
    print("All requested packages built successfully.")


if __name__ == "__main__":
    main()
