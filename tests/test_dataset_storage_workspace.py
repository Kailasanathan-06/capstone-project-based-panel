"""Integration coverage for the managed dataset and three-tier storage workspace."""

import io
import json
import zipfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from datasets.library import DATASETS, package_path
from datasets.models import (
    DatasetAccessLog,
    DatasetExportRecord,
    ManagedDataset,
    StoragePlacement,
)
from engine.dataset_store import (
    export_complete_dataset,
    ingest_zip,
    preview_file,
    storage_overview,
    tier_tree,
)
from engine.storage_manager import ensure_storage_destinations_initialized


def streamed_content(response):
    return b"".join(response.streaming_content)


@contextmanager
def isolated_storage():
    with TemporaryDirectory() as tmp:
        storage_root = Path(tmp) / "SecureDT"
        with override_settings(BASE_DIR=Path(tmp), SECUREDT_STORAGE_ROOT=str(storage_root)):
            yield storage_root


def build_test_archive(blocked_cloud_policy="CLOUD_ALLOWED"):
    payload = {
        "local_partition/sample.csv": b"id,name\n1,alpha\n2,beta\n",
        "mec_partition/config.json": b'{"mode":"edge","priority":2}\n',
        "cloud_partition/notes.txt": b"cloud partition note\n",
    }
    partitions = [
        {
            "partition_id": "PART-LOCAL",
            "name": "Local partition",
            "suggested_destination": "LOCAL_STORAGE",
            "privacy_policy": "CLOUD_ALLOWED",
        },
        {
            "partition_id": "PART-MEC",
            "name": "MEC partition",
            "suggested_destination": "MEC_STORAGE",
            "privacy_policy": "CLOUD_ALLOWED",
        },
        {
            "partition_id": "PART-CLOUD",
            "name": "Cloud partition",
            "suggested_destination": "CLOUD_STORAGE",
            "privacy_policy": blocked_cloud_policy,
        },
    ]
    manifest_files = []
    for rel, data in payload.items():
        destination = {
            "local_partition": "LOCAL_STORAGE",
            "mec_partition": "MEC_STORAGE",
            "cloud_partition": "CLOUD_STORAGE",
        }[rel.split("/", 1)[0]]
        partition_id = {
            "local_partition": "PART-LOCAL",
            "mec_partition": "PART-MEC",
            "cloud_partition": "PART-CLOUD",
        }[rel.split("/", 1)[0]]
        manifest_files.append(
            {
                "path": rel,
                "partition_id": partition_id,
                "storage_destination": destination,
                "privacy_policy": blocked_cloud_policy if destination == "CLOUD_STORAGE" else "CLOUD_ALLOWED",
                "size_bytes": len(data),
            }
        )
    manifest = {
        "schema": "securedt.dataset.v1",
        "dataset_name": "Three Tier Integration Sample",
        "description": "Integration fixture with one file per storage tier.",
        "privacy_policy": "CLOUD_ALLOWED",
        "partitions": partitions,
        "files": manifest_files,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
        for rel, data in payload.items():
            archive.writestr(rel, data)
    return buffer.getvalue(), payload


class DatasetLibraryWorkspaceTests(TestCase):
    def test_catalog_has_thirty_verified_packages_with_valid_manifests(self):
        self.assertEqual(len(DATASETS), 30)
        for entry in DATASETS:
            path = package_path(entry)
            self.assertTrue(path.is_file(), f"Missing package: {path}")
            with zipfile.ZipFile(path) as archive:
                self.assertIsNone(archive.testzip(), f"Corrupt package: {path}")
                names = set(archive.namelist())
                for required in ("README.md", "manifest.json", "inventory.csv", "metadata/dataset_info.json"):
                    self.assertIn(required, names, f"{required} missing from {path.name}")
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["schema"], "securedt.dataset.v1")
                self.assertTrue(manifest["files"])
                self.assertEqual(len(manifest["partitions"]), 3)

    def test_library_pages_and_apis_require_authentication(self):
        for url in (reverse("dataset_library"), reverse("storage_explorer")):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login/", response["Location"])
        response = self.client.get(reverse("library_list_api"))
        self.assertIn(response.status_code, (401, 403))

    def test_library_api_lists_filters_and_downloads_real_packages(self):
        user = get_user_model().objects.create_user(username="library-user", password="test-pass-123")
        self.client.force_login(user)

        response = self.client.get(reverse("library_list_api"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["count"], 30)
        self.assertEqual(len(data["categories"]), 30)

        filtered = self.client.get(reverse("library_list_api"), {"search": "medical", "sort": "size_asc"}).json()
        self.assertGreaterEqual(filtered["count"], 1)
        self.assertTrue(all("medical" in item["category"].lower() or "medical" in item["name"].lower() for item in filtered["results"]))

        entry = DATASETS[0]
        detail = self.client.get(reverse("library_detail_api", args=[entry["slug"]]))
        self.assertEqual(detail.status_code, 200)
        self.assertTrue(detail.json()["package_available"])

        download = self.client.get(reverse("library_download_api", args=[entry["slug"]]))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Content-Type"], "application/zip")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(streamed_content(download))))
        self.assertTrue(DatasetAccessLog.objects.filter(user=user, action="LIBRARY_DOWNLOAD").exists())

        manifest = self.client.get(reverse("library_manifest_api", args=[entry["slug"]]))
        self.assertEqual(manifest.status_code, 200)
        self.assertEqual(manifest.json()["manifest"]["schema"], "securedt.dataset.v1")


class ManagedDatasetStorageTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = get_user_model().objects.create_user(username="storage-user", password="test-pass-123")

    def test_physical_three_tier_placement_and_explorer_inventory(self):
        archive_bytes, payload = build_test_archive()
        with isolated_storage() as root:
            dataset = ingest_zip(archive_bytes, "three_tier_sample.zip", owner=self.user, source_ip="127.0.0.1")
            self.assertEqual(dataset.status, "AVAILABLE")
            self.assertEqual(dataset.stored_files, dataset.total_files)

            tier_roots = {
                "LOCAL": root / "Local_Storage",
                "MEC": root / "MEC_Storage",
                "CLOUD": root / "Cloud_Storage",
            }
            expected = {
                "LOCAL": "local_partition/sample.csv",
                "MEC": "mec_partition/config.json",
                "CLOUD": "cloud_partition/notes.txt",
            }
            for tier, rel in expected.items():
                matches = list(tier_roots[tier].rglob(Path(rel).name))
                self.assertTrue(matches, f"No physical file found in {tier} for {rel}")
                self.assertEqual(matches[0].read_bytes(), payload[rel])

            local_folder = root / "Local_Storage" / dataset.storage_folder
            self.assertTrue((local_folder / "original_dataset.zip").is_file())
            self.assertEqual((local_folder / "original_dataset.zip").read_bytes(), archive_bytes)
            for tier in ("LOCAL", "MEC", "CLOUD"):
                manifests = list(tier_roots[tier].rglob("manifest.json"))
                self.assertTrue(manifests, f"No manifest found in {tier}")
                manifest_payload = json.loads(manifests[0].read_text(encoding="utf-8"))
                self.assertEqual(manifest_payload["dataset_id"], dataset.dataset_id)
                self.assertEqual(manifest_payload["storage_tier"], f"{tier}_STORAGE")

            placements = StoragePlacement.objects.filter(dataset=dataset, status="STORED")
            self.assertTrue(placements.filter(destination__destination_type="LOCAL").exists())
            self.assertTrue(placements.filter(destination__destination_type="MEC").exists())
            self.assertTrue(placements.filter(destination__destination_type="CLOUD").exists())
            self.assertTrue(all(p.validation_status == "VERIFIED" for p in placements))

            overview = storage_overview(dataset.dataset_id)
            tiers = {item["tier"]: item for item in overview["tiers"]}
            self.assertEqual(set(tiers), {"LOCAL", "MEC", "CLOUD"})
            self.assertEqual(tiers["MEC"]["connection"], "OFFLINE / NO LIVE AGENT")
            self.assertFalse(tiers["MEC"]["is_live"])
            self.assertTrue(tiers["CLOUD"]["is_emulator"])
            self.assertIn("CLOUD", overview["legend"])

            for tier in ("LOCAL", "MEC", "CLOUD"):
                tree = tier_tree(tier, dataset.dataset_id)
                registered = [item for item in tree["files"] if item["is_registered"]]
                self.assertTrue(registered)
                self.assertTrue(tree["tree"])
                for item in registered:
                    self.assertEqual(item["dataset_id"], dataset.dataset_id)
                    self.assertTrue(item["partition_id"])
                    self.assertIn("/api/storage/files/", item["preview_url"])

    def test_privacy_policy_blocks_cloud_and_records_audit(self):
        archive_bytes, _ = build_test_archive(blocked_cloud_policy="LOCAL_ONLY")
        with isolated_storage():
            dataset = ingest_zip(archive_bytes, "blocked_cloud.zip", owner=self.user)
            blocked = StoragePlacement.objects.filter(dataset=dataset, status="BLOCKED")
            self.assertTrue(blocked.exists())
            self.assertEqual(blocked.first().destination.destination_type, "CLOUD")
            self.assertEqual(blocked.first().validation_status, "POLICY_BLOCKED")
            self.assertFalse(
                StoragePlacement.objects.filter(
                    dataset=dataset,
                    file__relative_path="cloud_partition/notes.txt",
                    destination__destination_type="CLOUD",
                    status="STORED",
                ).exists()
            )

    def test_preview_and_download_apis_expose_metadata_without_filesystem_paths(self):
        archive_bytes, _ = build_test_archive()
        with isolated_storage() as root:
            dataset = ingest_zip(archive_bytes, "preview_sample.zip", owner=self.user)
            self.client.force_login(self.user)

            csv_file = dataset.files.get(relative_path="local_partition/sample.csv")
            preview = self.client.get(reverse("api_storage_file_preview", args=[csv_file.file_id]))
            self.assertEqual(preview.status_code, 200)
            payload = preview.json()
            self.assertEqual(payload["preview"]["kind"], "csv")
            self.assertEqual(payload["storage_tier"], "LOCAL")
            self.assertEqual(payload["dataset_id"], dataset.dataset_id)
            self.assertTrue(payload["partition_id"])
            self.assertNotIn(str(root), json.dumps(payload))

            json_file = dataset.files.get(relative_path="mec_partition/config.json")
            json_preview = preview_file(json_file.file_id, self.user)
            self.assertEqual(json_preview["preview"]["kind"], "json")
            self.assertIn('"mode": "edge"', json_preview["preview"]["content"])

            download = self.client.get(reverse("api_storage_file_download", args=[csv_file.file_id]))
            self.assertEqual(download.status_code, 200)
            self.assertTrue(download["Content-Disposition"].startswith("attachment"))
            self.assertIn(b"alpha", streamed_content(download))

            open_response = self.client.get(reverse("api_storage_file_open", args=[csv_file.file_id]))
            self.assertEqual(open_response.status_code, 200)
            self.assertTrue(open_response["Content-Disposition"].startswith("inline"))

    def test_complete_export_reconstructs_original_paths_and_refuses_missing_files(self):
        archive_bytes, payload = build_test_archive()
        with isolated_storage() as root:
            dataset = ingest_zip(archive_bytes, "export_sample.zip", owner=self.user)

            export = export_complete_dataset(dataset.dataset_id, self.user)
            self.assertEqual(export.status, "COMPLETED")
            export_path = Path(export.relative_path)
            self.assertTrue(export_path.is_file())
            with zipfile.ZipFile(export_path) as archive:
                self.assertIsNone(archive.testzip())
                names = set(archive.namelist())
                for rel, data in payload.items():
                    self.assertIn(rel, names)
                    self.assertEqual(archive.read(rel), data)
                self.assertIn("secureDT_export_manifest.json", names)

            placement = StoragePlacement.objects.filter(
                dataset=dataset, file__relative_path="cloud_partition/notes.txt", status="STORED"
            ).first()
            (root / "Cloud_Storage" / placement.actual_path).unlink()

            failed = export_complete_dataset(dataset.dataset_id, self.user)
            self.assertEqual(failed.status, "FAILED")
            self.assertIn("cloud_partition/notes.txt", failed.missing_files_json)
            self.assertTrue(DatasetExportRecord.objects.filter(dataset=dataset, status="FAILED").exists())

    def test_malformed_manifest_is_rejected_before_storage(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("manifest.json", b"{ not json")
            archive.writestr("local_partition/sample.csv", b"id\n1\n")
        with isolated_storage():
            with self.assertRaises(Exception) as raised:
                ingest_zip(buffer.getvalue(), "bad_manifest.zip", owner=self.user)
            self.assertIn("manifest", str(raised.exception).lower())
            self.assertFalse(ManagedDataset.objects.exists())

    def test_path_traversal_and_executables_are_rejected(self):
        traversal = io.BytesIO()
        with zipfile.ZipFile(traversal, "w") as archive:
            archive.writestr("../../escape.txt", b"escape")
        executable = io.BytesIO()
        with zipfile.ZipFile(executable, "w") as archive:
            archive.writestr("payload.exe", b"MZ")

        with isolated_storage():
            for data, expected in ((traversal.getvalue(), "traversal"), (executable.getvalue(), "disallowed")):
                with self.assertRaises(Exception) as raised:
                    ingest_zip(data, "unsafe.zip", owner=self.user)
                self.assertIn(expected, str(raised.exception).lower())
            self.assertFalse(ManagedDataset.objects.exists())

    def test_api_upload_dataset_filtering_and_digital_twin_storage_share_one_source(self):
        archive_bytes, _ = build_test_archive()
        with isolated_storage() as root:
            ensure_storage_destinations_initialized()
            self.client.force_login(self.user)
            uploaded = SimpleUploadedFile("api_three_tier.zip", archive_bytes, content_type="application/zip")
            response = self.client.post(reverse("managed_dataset_upload_api"), {"file": uploaded})
            self.assertEqual(response.status_code, 201)
            dataset_id = response.json()["dataset"]["dataset_id"]
            stored = ManagedDataset.objects.get(dataset_id=dataset_id)
            original_zip = root / "Local_Storage" / stored.storage_folder / "original_dataset.zip"
            self.assertTrue(original_zip.is_file())
            self.assertEqual(original_zip.read_bytes(), archive_bytes)

            detail = self.client.get(reverse("managed_dataset_detail_api", args=[dataset_id]))
            self.assertEqual(detail.status_code, 200)
            payload = detail.json()
            self.assertEqual(payload["dataset_id"], dataset_id)
            self.assertEqual(len(payload["placements"]), 4)

            inventory = self.client.get(reverse("managed_dataset_inventory_api", args=[dataset_id])).json()
            self.assertEqual(len(inventory["files"]), 4)

            twin = self.client.get(reverse("api_digital_twin_storage"), {"dataset_id": dataset_id})
            self.assertEqual(twin.status_code, 200)
            twin_payload = twin.json()
            self.assertEqual(twin_payload["dataset"]["dataset_id"], dataset_id)
            self.assertEqual(
                {tier["tier"] for tier in twin_payload["tiers"]},
                {"LOCAL", "MEC", "CLOUD"},
            )

            manifest = self.client.get(reverse("dataset_manifest_download_api", args=[dataset_id]))
            self.assertEqual(manifest.status_code, 200)
            self.assertEqual(json.loads(manifest.content)["dataset_id"], dataset_id)

            original = self.client.get(reverse("dataset_original_download_api", args=[dataset_id]))
            self.assertEqual(original.status_code, 200)
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(streamed_content(original))))

            partition_id = payload["partitions"][0]["partition_id"]
            partition_zip = self.client.get(reverse("dataset_partition_download_api", args=[partition_id]))
            self.assertEqual(partition_zip.status_code, 200)
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(partition_zip.content)))

    def test_storage_apis_reject_unauthenticated_access(self):
        for url in (reverse("api_storage_tiers"), reverse("managed_dataset_list_api")):
            response = self.client.get(url)
            self.assertIn(response.status_code, (401, 403))

    def test_managed_dataset_drives_digital_twin_dataset_and_inspection_apis(self):
        archive_bytes, _ = build_test_archive()
        with isolated_storage():
            dataset = ingest_zip(archive_bytes, "managed_twin.zip", owner=self.user, source_ip="127.0.0.1")
            self.client.force_login(self.user)

            listing = self.client.get(reverse("api_dataset_workflow_datasets")).json()
            record = next(item for item in listing["datasets"] if item["upload_id"] == dataset.dataset_id)
            self.assertEqual(record["report_id"], dataset.dataset_id)
            self.assertEqual(record["analysis_status"], "MANAGED_STORAGE")
            self.assertEqual(record["execution_mode"], "EXECUTION")
            self.assertTrue(record["report_available"])

            inspection = self.client.get(
                reverse("api_dataset_workflow_inspect"), {"report_id": dataset.dataset_id}
            )
            self.assertEqual(inspection.status_code, 200)
            data = inspection.json()
            self.assertEqual(data["execution_mode"], "EXECUTION")
            self.assertEqual(data["allocation"]["label"], "ACTUAL STORAGE DISTRIBUTION")
            self.assertFalse(data["allocation"]["simulated"])
            self.assertEqual(data["stats"]["total_files"], dataset.total_files)
            self.assertEqual(len(data["dataset_scheduling"]), dataset.total_files)
            raw = inspection.content.decode("utf-8")
            for forbidden in ["original_zip_path", "sha256_checksum", "C:\\", "/srv/"]:
                self.assertNotIn(forbidden, raw)

            confirm = self.client.post(
                reverse("api_dataset_allocation_confirm"), {"report_id": dataset.dataset_id}
            )
            self.assertEqual(confirm.status_code, 200)
            self.assertFalse(confirm.json()["simulated"])
