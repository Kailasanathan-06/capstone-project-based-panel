"""Download verified public datasets and build SecureDT library packages.

Sources are restricted to the official URLs in datasets/library.py. The script
never bypasses authentication, never executes downloaded content, and never
synthesizes dataset rows. It writes a machine-readable collection manifest and
a CSV report on completion.
"""

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "scripts"))

from build_library_packages import BUILDERS, CACHE_DIR  # noqa: E402
from datasets.library import DATASETS, VERIFIED_ON, library_root, package_path  # noqa: E402
from verify_real_datasets import verify_entry  # noqa: E402

REPORT_JSON = BASE_DIR / "dataset_collection_manifest.json"
REPORT_CSV = BASE_DIR / "dataset_collection_report.csv"
RUNTIME_REPORT_JSON = BASE_DIR / "data_storage" / "dataset_collection_manifest.json"
RUNTIME_REPORT_CSV = BASE_DIR / "data_storage" / "dataset_collection_report.csv"


def probe_source(entry):
    if not entry.get("download_url"):
        return {"reachable": False, "status_code": None, "error": "No machine-readable download URL."}
    try:
        response = requests.get(entry["download_url"], stream=True, timeout=90)
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "")
        first = next(response.iter_content(32), b"")
        response.close()
        return {
            "reachable": True,
            "status_code": response.status_code,
            "content_type": content_type,
            "signature": first.hex(),
            "error": "",
        }
    except Exception as exc:  # noqa: BLE001 - reported, never hidden
        return {"reachable": False, "status_code": None, "error": str(exc)}


def main():
    library_root().mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    records = []
    for entry in DATASETS:
        source = probe_source(entry)
        build_error = ""
        try:
            BUILDERS[entry["slug"]](entry)
        except Exception as exc:  # noqa: BLE001 - recorded in report
            build_error = str(exc)
        verification = verify_entry(entry)
        records.append({
            "slug": entry["slug"],
            "name": entry["name"],
            "category": entry["category"],
            "source_name": entry["source_name"],
            "source_url": entry["source_url"],
            "download_url": entry["download_url"],
            "license_name": entry["license_name"],
            "license_url": entry["license_url"],
            "privacy_policy": entry["privacy_policy"],
            "verified_on": VERIFIED_ON,
            "source_probe": source,
            "build_error": build_error,
            **verification,
        })
        print(f"{entry['slug']}: {verification['status']} ({verification.get('sha256', '')[:12]})")

    payload = {
        "schema": "securedt.dataset_collection.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "catalog_verified_on": VERIFIED_ON,
        "constraints": [
            "Only official public source URLs from datasets/library.py are used.",
            "No authentication, paywall, rate-limit, or access control is bypassed.",
            "Downloaded files are archived and never executed.",
            "No synthetic dataset rows are generated.",
        ],
        "restricted_sources": [
            {
                "name": "UNSW-NB15",
                "source_url": "https://research.unsw.edu.au/projects/unsw-nb15-dataset",
                "status": "NOT_PACKAGED",
                "reason": "Observed terms do not provide an explicit redistribution grant for repackaged copies.",
            },
            {
                "name": "CIC-IDS2017",
                "source_url": "https://www.unb.ca/cic/datasets/ids-2017.html",
                "status": "NOT_PACKAGED",
                "reason": "Official access requires a registration form; access controls were not bypassed.",
            },
        ],
        "datasets": records,
    }
    serialized = json.dumps(payload, indent=2, sort_keys=True)
    for target in (REPORT_JSON, RUNTIME_REPORT_JSON):
        target.write_text(serialized, encoding="utf-8")
    fields = [
        "slug", "name", "category", "status", "package_filename", "size_bytes",
        "file_count", "sha256", "source_url", "download_url", "license_name",
        "verified_on", "source_reachable", "error",
    ]
    for target in (REPORT_CSV, RUNTIME_REPORT_CSV):
        with open(target, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for item in records:
                writer.writerow({
                    "slug": item["slug"],
                    "name": item["name"],
                    "category": item["category"],
                    "status": item["status"],
                    "package_filename": item["package_filename"],
                    "size_bytes": item["size_bytes"],
                    "file_count": item["file_count"],
                    "sha256": item["sha256"],
                    "source_url": item["source_url"],
                    "download_url": item["download_url"],
                    "license_name": item["license_name"],
                    "verified_on": item["verified_on"],
                    "source_reachable": item["source_probe"]["reachable"],
                    "error": item.get("error", "") or item.get("build_error", ""),
                })
    print(f"Wrote {REPORT_JSON}")
    print(f"Wrote {REPORT_CSV}")
    return 0 if all(item["status"] == "VERIFIED" for item in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
