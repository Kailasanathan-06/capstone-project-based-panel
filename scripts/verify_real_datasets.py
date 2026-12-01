"""Offline integrity verification for SecureDT dataset library packages."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from datasets.library import DATASETS, package_path  # noqa: E402

REQUIRED_MEMBERS = ("README.md", "manifest.json", "inventory.csv", "metadata/dataset_info.json")


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_entry(entry) -> dict:
    path = package_path(entry)
    result = {
        "status": "FAILED",
        "package_filename": entry["package_filename"],
        "package_path": str(path.relative_to(BASE_DIR)) if path.is_relative_to(BASE_DIR) else path.name,
        "size_bytes": 0,
        "file_count": 0,
        "sha256": "",
        "manifest_schema": "",
        "verified_members": 0,
        "error": "",
    }
    if not path.is_file():
        result["error"] = "Package file is missing."
        return result
    result["size_bytes"] = path.stat().st_size
    result["sha256"] = sha256_file(path)
    if not zipfile.is_zipfile(path):
        result["error"] = "Package is not a valid ZIP archive."
        return result
    try:
        with zipfile.ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                result["error"] = f"ZIP integrity failed at {bad}."
                return result
            names = set(archive.namelist())
            result["file_count"] = len([name for name in names if not name.endswith("/")])
            missing = [name for name in REQUIRED_MEMBERS if name not in names]
            if missing:
                result["error"] = "Missing required members: " + ", ".join(missing)
                return result
            manifest = json.loads(archive.read("manifest.json"))
            result["manifest_schema"] = manifest.get("schema", "")
            if manifest.get("schema") != "securedt.dataset.v1":
                result["error"] = "Unexpected manifest schema."
                return result
            if len(manifest.get("partitions") or []) != 3:
                result["error"] = "Manifest must declare exactly three storage partitions."
                return result
            for item in manifest.get("files") or []:
                member = item.get("path")
                if member not in names:
                    result["error"] = f"Manifest member missing: {member}"
                    return result
                digest = hashlib.sha256(archive.read(member)).hexdigest()
                if digest != item.get("sha256"):
                    result["error"] = f"SHA-256 mismatch: {member}"
                    return result
                result["verified_members"] += 1
    except Exception as exc:  # noqa: BLE001 - recorded in report
        result["error"] = str(exc)
        return result
    result["status"] = "VERIFIED"
    return result


def main():
    failed = False
    for entry in DATASETS:
        result = verify_entry(entry)
        print(f"{entry['slug']}: {result['status']} {result['sha256'][:16]} {result['error']}")
        failed = failed or result["status"] != "VERIFIED"
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
