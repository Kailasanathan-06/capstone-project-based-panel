"""Ingest the 20 new SecureDT library packages (datasets 11-30) into real Local/MEC/Cloud storage.

Uses the existing engine.dataset_store.ingest_zip pipeline (same code path as
the Dataset Library UI "Upload to SecureDT" action). Idempotent: a dataset
whose library slug already has an AVAILABLE/PARTIAL ManagedDataset is skipped.
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "securedt.settings")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402

from datasets.library import DATASETS, ensure_library_entries, package_path  # noqa: E402
from datasets.models import ManagedDataset, StoragePlacement  # noqa: E402
from engine.dataset_store import DatasetStoreError, ingest_zip  # noqa: E402


def main():
    ensure_library_entries()
    owner = get_user_model().objects.filter(is_superuser=True).first() or get_user_model().objects.filter(is_staff=True).first()
    if owner is None:
        raise SystemExit("No staff/superuser account exists to own ingested datasets.")
    print(f"Ingesting as user: {owner.username}")
    failures = []
    for entry in DATASETS:
        slug = entry["slug"]
        if not slug.startswith("secureDT_real_dataset_"):
            continue
        existing = ManagedDataset.objects.filter(
            library_entry__slug=slug, status__in=("AVAILABLE", "PARTIAL")
        ).order_by("-created_at").first()
        if existing:
            print(f"SKIP {slug}: already ingested as {existing.dataset_id} ({existing.status}, {existing.stored_files}/{existing.total_files})")
            continue
        path = package_path(entry)
        if not path.is_file():
            failures.append((slug, f"package missing: {path}"))
            print(f"FAIL {slug}: package missing")
            continue
        try:
            dataset = ingest_zip(
                path.read_bytes(), path.name, owner=owner,
                source_type="LIBRARY", library_slug=slug, source_ip="127.0.0.1",
            )
        except DatasetStoreError as exc:
            failures.append((slug, str(exc)))
            print(f"FAIL {slug}: {exc}")
            continue
        tiers = {}
        for placement in StoragePlacement.objects.filter(dataset=dataset, status="STORED"):
            key = placement.destination.destination_type
            tiers[key] = tiers.get(key, 0) + 1
        print(f"INGESTED {slug}: {dataset.dataset_id} folder={dataset.storage_folder} "
              f"status={dataset.status} stored={dataset.stored_files}/{dataset.total_files} tiers={tiers}")
    if failures:
        print(f"\n{len(failures)} failures:")
        for slug, error in failures:
            print(f"  {slug}: {error}")
        raise SystemExit(1)
    print("All 20 library packages ingested (or already present).")


if __name__ == "__main__":
    main()
