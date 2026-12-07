"""Verify the 20 additional datasets and write the Phase-10 collection reports.

Checks, per dataset: package integrity, manifest completeness, reconstruction
of the original/sample content from the three partitions, ingested storage
placements in Local/MEC/Cloud (files present on disk with matching SHA-256),
and writes dataset_collection_report_20.csv,
dataset_collection_manifest_20.json, storage_distribution_report_20.csv and
reconstruction_verification_report.json at the project root. A dataset is
marked VERIFIED only when every check that applies to it passes.
"""

import csv
import hashlib
import io
import json
import os
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "securedt.settings")

import django  # noqa: E402

django.setup()

from datasets.library import DATASETS, VERIFIED_ON_20, package_path  # noqa: E402
from datasets.models import ManagedDataset, StoragePlacement  # noqa: E402
from engine.dataset_store import placement_file_path, sha256_file  # noqa: E402
from engine.storage_manager import storage_root  # noqa: E402


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_row_concat(archive, recon):
    original = archive.read(recon["original_path"])
    orig_lines = original.splitlines()
    header_count = recon.get("header_lines", 0)
    footer_count = recon.get("footer_lines", 0)
    body_end = len(orig_lines) - footer_count if footer_count else len(orig_lines)
    expected = orig_lines[header_count:body_end]
    rebuilt = []
    for path in recon["partition_files"]:
        lines = archive.read(path).splitlines()
        strip = 1 if recon.get("added_header") else header_count
        part = lines[strip:]
        if footer_count and path == recon["partition_files"][-1]:
            part = part[: len(part) - footer_count] if footer_count else part
        rebuilt.extend(part)
    ok = rebuilt == expected
    return ok, {
        "original_data_rows": len(expected),
        "reconstructed_data_rows": len(rebuilt),
        "reconstructed_sha256": sha256(b"\n".join(rebuilt) + b"\n") if rebuilt else sha256(b""),
        "original_sha256": sha256(original),
    }


def verify_npz(archive, recon):
    with np.load(io.BytesIO(archive.read(recon["original_path"]))) as original:
        originals = {key: original[key] for key in original.files}
    details = {}
    ok = True
    for orig_key, location in recon["array_map"].items():
        path, _, part_key = location.partition(":")
        with np.load(io.BytesIO(archive.read(path))) as part:
            equal = orig_key in originals and part_key in part.files and bool(np.array_equal(originals[orig_key], part[part_key]))
        details[orig_key] = {"partition": location, "equal": equal,
                             "shape": list(originals[orig_key].shape) if orig_key in originals else None}
        ok = ok and equal
    return ok, {"arrays": details, "checked": len(recon["array_map"])}


def verify_sample_inventory(archive, recon, method):
    manifest_path = recon["labels_manifest"]
    rows = list(csv.DictReader(io.StringIO(archive.read(manifest_path).decode("utf-8"))))
    names = set(archive.namelist())
    checked = 0
    sha_ok = 0
    tiers = Counter()
    ok = True
    for row in rows:
        stored = row.get("stored_path") or ""
        if stored not in names:
            ok = False
            continue
        tiers[stored.split("/", 1)[0]] += 1
        checked += 1
        if row.get("sha256"):
            if sha256(archive.read(stored)) == row["sha256"]:
                sha_ok += 1
            else:
                ok = False
        if method == "sample_inventory_with_originals":
            orig = row["orig_path"].replace("aclImdb/", "original/aclImdb/", 1) if row["orig_path"].startswith("aclImdb/") else row["orig_path"]
            orig = recon.get("original_prefix", "original/") + row["orig_path"].removeprefix("aclImdb/") if False else orig
            candidates = [n for n in names if n.endswith("/" + Path(row["orig_path"]).name) and n.startswith("original/")]
            if not any(archive.read(c) == archive.read(stored) for c in candidates):
                ok = False
    detail = {"sample_rows": len(rows), "files_present": checked, "sha256_matches": sha_ok,
              "tier_file_counts": dict(tiers)}
    return ok and checked == len(rows), detail


def main():
    new_entries = [e for e in DATASETS if e["slug"].startswith("secureDT_real_dataset_")]
    collection_rows = []
    distribution_rows = []
    reconstruction_results = []
    manifest_datasets = []
    root = storage_root()

    for entry in new_entries:
        slug = entry["slug"]
        errors = []
        package = package_path(entry)
        file_count = 0
        digest = ""
        size = 0
        recon_status = "NOT_RUN"
        recon_detail = {}
        managed = None
        tier_counts = {"LOCAL": 0, "MEC": 0, "CLOUD": 0}
        tier_bytes = {"LOCAL": 0, "MEC": 0, "CLOUD": 0}

        if not package.is_file():
            errors.append("package file missing")
        else:
            size = package.stat().st_size
            digest = sha256_file(package)
            try:
                with zipfile.ZipFile(package) as archive:
                    bad = archive.testzip()
                    if bad:
                        errors.append(f"corrupt zip entry: {bad}")
                    names = set(archive.namelist())
                    file_count = len([n for n in names if not n.endswith("/")])
                    for required in ("README.md", "manifest.json", "inventory.csv", "metadata/dataset_info.json",
                                     "metadata/file_inventory.csv", "metadata/source_and_license.txt",
                                     "partition_plan/local_partition_manifest.json",
                                     "partition_plan/mec_partition_manifest.json",
                                     "partition_plan/cloud_partition_manifest.json"):
                        if required not in names:
                            errors.append(f"missing required member: {required}")
                    manifest = json.loads(archive.read("manifest.json"))
                    listed = {item["path"] for item in manifest.get("files", [])}
                    missing_listed = sorted(listed - names)
                    if missing_listed:
                        errors.append(f"manifest lists missing files: {missing_listed[:5]}")
                    if len(manifest.get("partitions", [])) != 3:
                        errors.append("manifest partitions != 3")
                    info = json.loads(archive.read("metadata/dataset_info.json"))
                    recon = info.get("reconstruction") or manifest.get("reconstruction") or {}
                    method = recon.get("method", "")
                    try:
                        if method in ("row_concat", "row_concat_sample"):
                            ok, recon_detail = verify_row_concat(archive, recon)
                        elif method == "row_concat_multi":
                            ok = True
                            recon_detail = {}
                            for label, sub in recon["files"].items():
                                sub_ok, sub_detail = verify_row_concat(archive, {**sub, "original_path": f"original/{label}.txt"})
                                recon_detail[label] = sub_detail
                                ok = ok and sub_ok
                        elif method == "npz_array_concat":
                            ok, recon_detail = verify_npz(archive, recon)
                        elif method in ("sample_inventory", "sample_inventory_with_originals"):
                            ok, recon_detail = verify_sample_inventory(archive, recon, method)
                        else:
                            ok, recon_detail = False, {"error": f"unknown reconstruction method {method!r}"}
                        recon_status = "PASS" if ok else "FAIL"
                        if not ok:
                            errors.append("reconstruction check failed")
                    except Exception as exc:
                        recon_status = "FAIL"
                        errors.append(f"reconstruction error: {type(exc).__name__}: {exc}")
            except (zipfile.BadZipFile, KeyError, ValueError) as exc:
                errors.append(f"package unreadable: {exc}")

        managed = ManagedDataset.objects.filter(
            library_entry__slug=slug, status__in=("AVAILABLE", "PARTIAL")).order_by("-created_at").first()
        if managed is None:
            errors.append("no ingested ManagedDataset for this library entry")
        else:
            if managed.status != "AVAILABLE":
                errors.append(f"ingested dataset status is {managed.status} (stored {managed.stored_files}/{managed.total_files})")
            for placement in StoragePlacement.objects.filter(dataset=managed, status="STORED"):
                tier = placement.destination.destination_type
                try:
                    actual = placement_file_path(placement)
                    actual_digest = sha256_file(actual)
                except Exception as exc:
                    errors.append(f"placement file unavailable: {placement.placement_id}: {exc}")
                    continue
                if placement.sha256_checksum and actual_digest != placement.sha256_checksum:
                    errors.append(f"placement checksum mismatch: {placement.placement_id}")
                    continue
                tier_counts[tier] = tier_counts.get(tier, 0) + 1
                tier_bytes[tier] = tier_bytes.get(tier, 0) + (actual.stat().st_size if actual.is_file() else 0)
            for tier in ("LOCAL", "MEC", "CLOUD"):
                if tier_counts.get(tier, 0) == 0:
                    errors.append(f"no stored files in {tier} tier")
            for (tier, partition_id), count in Counter(
                (p.destination.destination_type, p.partition.partition_id if p.partition else "")
                for p in StoragePlacement.objects.filter(dataset=managed, status="STORED")
            ).items():
                distribution_rows.append({
                    "slug": slug,
                    "dataset_id": managed.dataset_id,
                    "storage_folder": managed.storage_folder,
                    "tier": tier,
                    "partition_id": partition_id,
                    "stored_files": count,
                })

        status = "VERIFIED" if not errors else "FAILED"
        scope = ""
        try:
            with zipfile.ZipFile(package) as archive:
                scope = json.loads(archive.read("metadata/dataset_info.json")).get("scope", "")
        except Exception:
            scope = ""
        print(f"{slug}: {status} recon={recon_status} tiers={tier_counts} errors={errors}")
        reconstruction_results.append({
            "slug": slug, "status": recon_status, "method": (recon_detail or {}),
            "detail": recon_detail, "errors": errors,
        })
        collection_rows.append({
            "slug": slug, "name": entry["name"], "category": entry["category"], "status": status,
            "scope": scope, "package_filename": entry["package_filename"], "size_bytes": size,
            "file_count": file_count, "sha256": digest, "source_url": entry["source_url"],
            "download_url": entry["download_url"], "license_name": entry["license_name"],
            "privacy_policy": entry["privacy_policy"], "verified_on": VERIFIED_ON_20,
            "reconstruction_status": recon_status,
            "local_files": tier_counts.get("LOCAL", 0), "mec_files": tier_counts.get("MEC", 0),
            "cloud_files": tier_counts.get("CLOUD", 0),
            "storage_folder": managed.storage_folder if managed else "",
            "dataset_id": managed.dataset_id if managed else "",
            "error": "; ".join(errors),
        })
        dest_paths = {}
        if managed:
            for tier, rel in (("LOCAL", "Local_Storage"), ("MEC", f"MEC_Storage/{managed.mec_device_id}"), ("CLOUD", "Cloud_Storage")):
                dest_paths[tier] = str(root / rel / managed.storage_folder)
        manifest_datasets.append({
            "slug": slug, "name": entry["name"], "category": entry["category"], "status": status,
            "scope": scope, "package_filename": entry["package_filename"],
            "package_path": f"data_storage\\dataset_library\\{entry['package_filename']}",
            "size_bytes": size, "file_count": file_count, "sha256": digest,
            "source_name": entry["source_name"], "source_url": entry["source_url"],
            "download_url": entry["download_url"], "license_name": entry["license_name"],
            "license_url": entry["license_url"], "privacy_policy": entry["privacy_policy"],
            "verified_on": VERIFIED_ON_20, "reconstruction_status": recon_status,
            "dataset_id": managed.dataset_id if managed else "",
            "storage_folder": managed.storage_folder if managed else "",
            "tier_file_counts": tier_counts, "tier_bytes": tier_bytes,
            "tier_paths": dest_paths, "errors": errors,
        })

    restricted = [
        {"name": "CIC-DDoS2019", "reason": "Official download requires a registration form (cicresearch.ca); access controls were not bypassed. CTU-13 Virut capture packaged as same-category replacement (dataset 16).",
         "source_url": "https://www.unb.ca/cic/datasets/ddos-2019.html", "status": "NOT_PACKAGED"},
        {"name": "CSE-CIC-IDS2018", "reason": "Official download requires a registration form; access controls were not bypassed. IoT-23 capture 1-1 packaged as same-category replacement (dataset 17).",
         "source_url": "https://www.unb.ca/cic/datasets/ids-2018.html", "status": "NOT_PACKAGED"},
        {"name": "Bot-IoT (UNSW)", "reason": "Official distribution is 69.3 GB pcaps / 16.7 GB flow CSV via SharePoint; not downloadable within deployment limits. SHIoT-DDoS CC BY flows packaged as replacement (dataset 18).",
         "source_url": "https://research.unsw.edu.au/projects/bot-iot-dataset", "status": "NOT_PACKAGED"},
        {"name": "TON_IoT (UNSW)", "reason": "Official distribution via SharePoint (many GB) and UQ NetFlow mirror behind a JS SSO portal; not downloadable in this deployment without authentication. IoTID20 CC BY packet labels packaged as replacement (dataset 19).",
         "source_url": "https://research.unsw.edu.au/projects/toniot-datasets", "status": "NOT_PACKAGED"},
        {"name": "UCI Heart Disease (candidate duplicate)", "reason": "Same UCI Cleveland source as existing library dataset 10; replaced by UCI Heart Failure Clinical Records (dataset 13) to avoid duplication.",
         "source_url": "https://archive.ics.uci.edu/dataset/45/heart+disease", "status": "REPLACED_DUPLICATE"},
        {"name": "CIFAR-10 / CIFAR-100 / GTSRB / IMDB / Electricity full files", "reason": "Full official files (169-678 MB) exceed SecureDT ingest limits (120 MB archive, 100 MB single file, 2000 files); documented samples packaged and full downloads retained in data_storage/library_source_cache with SHA-256 recorded in each package.",
         "source_url": "https://www.cs.toronto.edu/~kriz/cifar.html", "status": "SAMPLE_PACKAGED_FULL_RETAINED_IN_CACHE"},
    ]

    generated_at = datetime.now(timezone.utc).isoformat()
    with open(BASE_DIR / "dataset_collection_report_20.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(collection_rows[0].keys()) if collection_rows else [])
        writer.writeheader()
        writer.writerows(collection_rows)
    with open(BASE_DIR / "storage_distribution_report_20.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["slug", "dataset_id", "storage_folder", "tier", "partition_id", "stored_files"])
        writer.writeheader()
        writer.writerows(distribution_rows)
    (BASE_DIR / "dataset_collection_manifest_20.json").write_text(json.dumps({
        "schema": "securedt.dataset_collection20.v1",
        "catalog_verified_on": VERIFIED_ON_20,
        "generated_at": generated_at,
        "storage_root": str(root),
        "storage_note": "LOCAL is the real local filesystem; MEC and CLOUD are the deployment's labelled local emulators (MEC-EMULATOR / LOCAL CLOUD EMULATOR), not separate physical hardware or a real cloud provider.",
        "constraints": [
            "Only official public source URLs from datasets/library.py are used.",
            "No authentication, paywall, rate-limit, or access control is bypassed.",
            "No synthetic dataset rows are generated; samples are documented subsets of downloaded source files.",
            "Downloaded source files are archived under data_storage/library_source_cache and never executed.",
        ],
        "datasets": manifest_datasets,
        "restricted_sources": restricted,
    }, indent=2, sort_keys=True), encoding="utf-8")
    (BASE_DIR / "reconstruction_verification_report.json").write_text(json.dumps({
        "schema": "securedt.reconstruction_verification.v1",
        "generated_at": generated_at,
        "results": reconstruction_results,
    }, indent=2, sort_keys=True), encoding="utf-8")

    failed = [r for r in collection_rows if r["status"] != "VERIFIED"]
    print(f"\nReports written. VERIFIED: {len(collection_rows) - len(failed)}/{len(collection_rows)}")
    for row in failed:
        print(f"  FAILED {row['slug']}: {row['error']}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
