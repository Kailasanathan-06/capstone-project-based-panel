"""Dataset-aware three-tier allocation tests for the Digital Twin."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from datasets.models import (
    DatasetInventoryItem,
    DatasetUpload,
    ManagedDataset,
    ManagedDatasetFile,
    ManagedDatasetPartition,
    StorageDestination,
    StoragePlacement,
)
from engine.storage_manager import ensure_storage_destinations_initialized
from mec_manager.models import Heartbeat, MECAgent


class DigitalTwinAllocationTests(TestCase):
    def setUp(self):
        ensure_storage_destinations_initialized()
        self.upload = DatasetUpload.objects.create(
            upload_id="UPL-ALLOC-01",
            file_name="alloc_dataset.zip",
            status="COMPLETED",
            execution_mode="EXECUTION",
            total_files_count=4,
            total_uncompressed_bytes=1000,
            file_size=900,
        )
        DatasetInventoryItem.objects.create(
            upload=self.upload, file_name="local_a.csv", relative_path="clinical/local_a.csv",
            file_size=100, format="CSV", privacy_policy="LOCAL_ONLY",
            selected_destination="LOCAL_STORAGE", status="STORED_AND_VERIFIED",
        )
        DatasetInventoryItem.objects.create(
            upload=self.upload, file_name="mec_img.png", relative_path="imaging/mec_img.png",
            file_size=300, format="PNG", privacy_policy="TRUSTED_EDGE",
            selected_destination="MEC_STORAGE", status="STORED_AND_VERIFIED",
        )
        DatasetInventoryItem.objects.create(
            upload=self.upload, file_name="cloud_rep.json", relative_path="admin/cloud_rep.json",
            file_size=400, format="JSON", privacy_policy="CLOUD_ALLOWED",
            selected_destination="CLOUD_STORAGE", status="RECOMMENDED",
        )
        DatasetInventoryItem.objects.create(
            upload=self.upload, file_name="orphan.txt", relative_path="orphan.txt",
            file_size=200, format="TXT", privacy_policy="LOCAL_ONLY",
            selected_destination="UNASSIGNED", status="UNASSIGNED",
        )
        stale_at = timezone.now() - timedelta(hours=2)
        MECAgent.objects.create(
            device_id="MEC-911", auth_token="alloc-secret-token",
            system_name="Ward Gateway", hostname="ward-gw",
            operating_system="Linux", agent_version="1.0.0",
            is_online=True, is_approved=True,
            last_seen=timezone.now(), last_heartbeat=timezone.now(),
        )
        Heartbeat.objects.create(
            mec=MECAgent.objects.get(device_id="MEC-911"), timestamp=stale_at,
            cpu_usage=42.0, ram_usage=55.0, network_latency=18.0, status="OFFLINE",
        )
        MECAgent.objects.create(
            device_id="MEC-912", auth_token="alloc-emu-token",
            system_name="Lab MEC Emulator", hostname="lab-emu",
            operating_system="Windows", agent_version="emu-1.0",
            is_online=True, is_approved=True,
            last_seen=timezone.now(), last_heartbeat=timezone.now(),
        )

    def _allocation(self, **params):
        resp = self.client.get(reverse("digital_twin_allocation"), params)
        self.assertEqual(resp.status_code, 200)
        return resp

    def test_allocation_groups_actual_files_by_tier(self):
        data = self._allocation(upload_id=self.upload.upload_id).json()
        self.assertEqual(data["dataset"]["upload_id"], "UPL-ALLOC-01")
        self.assertEqual(data["dataset"]["file_name"], "alloc_dataset.zip")

        local_names = [f["file_name"] for f in data["tiers"]["LOCAL_STORAGE"]["files"]]
        self.assertEqual(local_names, ["local_a.csv"])
        self.assertEqual(data["tiers"]["LOCAL_STORAGE"]["files"][0]["status"], "STORED")
        self.assertEqual(data["tiers"]["LOCAL_STORAGE"]["files"][0]["size_bytes"], 100)

        mec_names = [f["file_name"] for f in data["tiers"]["MEC_STORAGE"]["files"]]
        self.assertEqual(mec_names, ["mec_img.png"])

        cloud_names = [f["file_name"] for f in data["tiers"]["CLOUD_STORAGE"]["files"]]
        self.assertEqual(cloud_names, ["cloud_rep.json"])
        self.assertEqual(data["tiers"]["CLOUD_STORAGE"]["files"][0]["status"], "PROPOSED")

        self.assertEqual([f["file_name"] for f in data["unassigned_files"]], ["orphan.txt"])
        self.assertTrue(data["tiers"]["CLOUD_STORAGE"]["is_emulator"])
        self.assertIn("EMULATOR", data["tiers"]["CLOUD_STORAGE"]["provider"])

        sched = {s["file_name"]: s for s in data["scheduling"]["files"]}
        self.assertEqual(sched["local_a.csv"]["selected_destination"], "LOCAL_STORAGE")
        self.assertEqual(sched["cloud_rep.json"]["privacy_policy"], "CLOUD_ALLOWED")

    def test_allocation_without_dataset_has_no_files(self):
        data = self._allocation().json()
        self.assertIsNone(data["dataset"])
        self.assertEqual(data["files"], [])
        for tier in data["tiers"].values():
            self.assertEqual(tier["files"], [])
            self.assertTrue(tier["empty"])

    def test_allocation_mec_devices_and_sanitization(self):
        resp = self._allocation(upload_id=self.upload.upload_id)
        data = resp.json()
        devices = {d["device_id"]: d for d in data["mec_devices"]}
        self.assertIn("MEC-911", devices)
        self.assertIn("MEC-912", devices)
        self.assertEqual(devices["MEC-911"]["hostname"], "ward-gw")
        self.assertTrue(devices["MEC-912"]["is_emulator"])

        raw = resp.content.decode("utf-8")
        for forbidden in ["alloc-secret-token", "alloc-emu-token", "sha256", "C:\\", "absolute_path"]:
            self.assertNotIn(forbidden, raw)

    def test_allocation_switching_dataset_resets_files(self):
        other = DatasetUpload.objects.create(
            upload_id="UPL-ALLOC-02", file_name="other.zip", status="COMPLETED",
            execution_mode="EXECUTION", total_files_count=1, total_uncompressed_bytes=50,
        )
        DatasetInventoryItem.objects.create(
            upload=other, file_name="only_cloud.csv", relative_path="only_cloud.csv",
            file_size=50, format="CSV", privacy_policy="CLOUD_ALLOWED",
            selected_destination="CLOUD_STORAGE", status="STORED_AND_VERIFIED",
        )
        data = self._allocation(upload_id=other.upload_id).json()
        names = [f["file_name"] for f in data["files"]]
        self.assertEqual(names, ["only_cloud.csv"])
        self.assertEqual(data["tiers"]["LOCAL_STORAGE"]["files"], [])
        self.assertEqual(data["tiers"]["MEC_STORAGE"]["files"], [])

    def test_allocation_managed_dataset_uses_placements(self):
        user = get_user_model().objects.create_user(username="alloc-owner", password="test-pass-123")
        dataset = ManagedDataset.objects.create(
            dataset_id="DS-ALLOC-MGD-01", name="Managed Alloc", owner=user,
            original_zip_name="managed_alloc.zip", privacy_policy="CLOUD_ALLOWED",
            total_files=2, total_bytes=300, status="AVAILABLE",
        )
        partition = ManagedDatasetPartition.objects.create(
            partition_id="PART-ALLOC-01", dataset=dataset, name="clinical",
            privacy_policy="CLOUD_ALLOWED",
        )
        local_file = ManagedDatasetFile.objects.create(
            file_id="FILE-ALLOC-LOCAL", dataset=dataset, partition=partition,
            relative_path="clinical/vitals.csv", original_filename="vitals.csv",
            file_format="CSV", size_bytes=120, privacy_policy="CLOUD_ALLOWED",
        )
        cloud_file = ManagedDatasetFile.objects.create(
            file_id="FILE-ALLOC-CLOUD", dataset=dataset, partition=partition,
            relative_path="clinical/report.json", original_filename="report.json",
            file_format="JSON", size_bytes=180, privacy_policy="CLOUD_ALLOWED",
        )
        local_dest = StorageDestination.objects.get(destination_id="LOCAL_STORAGE")
        cloud_dest = StorageDestination.objects.get(destination_id="CLOUD_STORAGE")
        StoragePlacement.objects.create(
            placement_id="PLACE-ALLOC-LOCAL", dataset=dataset, file=local_file,
            partition=partition, destination=local_dest,
            proposed_destination="LOCAL_STORAGE", relative_key="ds/vitals.csv",
            actual_size_bytes=120, status="STORED", validation_status="VERIFIED",
            placed_at=timezone.now(),
        )
        StoragePlacement.objects.create(
            placement_id="PLACE-ALLOC-CLOUD", dataset=dataset, file=cloud_file,
            partition=partition, destination=cloud_dest,
            proposed_destination="CLOUD_STORAGE", relative_key="ds/report.json",
            actual_size_bytes=180, status="STORED", validation_status="VERIFIED",
            placed_at=timezone.now(),
        )
        self.client.force_login(user)
        data = self._allocation(dataset_id=dataset.dataset_id).json()
        self.assertEqual(data["dataset"]["dataset_id"], "DS-ALLOC-MGD-01")
        by_tier = {k: [f["file_name"] for f in v["files"]] for k, v in data["tiers"].items()}
        self.assertEqual(by_tier["LOCAL_STORAGE"], ["vitals.csv"])
        self.assertEqual(by_tier["CLOUD_STORAGE"], ["report.json"])
        self.assertEqual(by_tier["MEC_STORAGE"], [])
        vitals = data["tiers"]["LOCAL_STORAGE"]["files"][0]
        self.assertEqual(vitals["partition_id"], "PART-ALLOC-01")
        self.assertEqual(vitals["file_id"], "FILE-ALLOC-LOCAL")
        self.assertEqual(vitals["storage_key"], "ds/vitals.csv")
