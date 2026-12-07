"""Dataset-aware hover-information tests for the Digital Twin workspace."""

from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from datasets.models import DatasetInventoryItem, DatasetUpload
from engine.storage_manager import ensure_storage_destinations_initialized
from mec_manager.models import MECAgent, Heartbeat


def _flatten(entry):
    rows = {}
    for section in entry.get("sections", []):
        for label, value in section.get("rows", []):
            rows[label] = value
    return rows


class DigitalTwinHoverTests(TestCase):
    def setUp(self):
        ensure_storage_destinations_initialized()
        self.upload = DatasetUpload.objects.create(
            upload_id="UPL-HOVER-01",
            file_name="hover_dataset.zip",
            status="COMPLETED",
            execution_mode="EXECUTION",
            total_files_count=4,
            total_uncompressed_bytes=1000,
        )
        DatasetInventoryItem.objects.create(
            upload=self.upload, file_name="local_a.csv", relative_path="clinical/local_a.csv",
            file_size=100, format="CSV", privacy_policy="LOCAL_ONLY",
            selected_destination="LOCAL_STORAGE", status="STORED_AND_VERIFIED",
        )
        DatasetInventoryItem.objects.create(
            upload=self.upload, file_name="local_b.json", relative_path="clinical/local_b.json",
            file_size=200, format="JSON", privacy_policy="LOCAL_ONLY",
            selected_destination="LOCAL_STORAGE", status="RECOMMENDED",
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
        stale_at = timezone.now() - timedelta(hours=2)
        self.offline = MECAgent.objects.create(
            device_id="MEC-901", auth_token="hover-secret-token",
            system_name="Ward Gateway", hostname="ward-gw",
            operating_system="Linux", agent_version="1.0.0",
            is_online=False, is_approved=True,
            last_seen=stale_at, last_heartbeat=stale_at,
        )
        Heartbeat.objects.create(
            mec=self.offline, timestamp=stale_at, cpu_usage=42.0,
            ram_usage=55.0, network_latency=18.0, status="OFFLINE",
        )
        self.emulator = MECAgent.objects.create(
            device_id="MEC-902", auth_token="hover-emulator-token",
            system_name="Lab MEC Emulator", hostname="lab-emu",
            operating_system="Windows", agent_version="emu-1.0",
            is_online=True, is_approved=True,
            last_seen=timezone.now(), last_heartbeat=timezone.now(),
        )

    def _hover(self, **params):
        resp = self.client.get(reverse("digital_twin_hover"), params)
        self.assertEqual(resp.status_code, 200)
        return resp

    def test_hover_endpoint_is_dataset_scoped_and_sanitized(self):
        resp = self._hover(upload_id=self.upload.upload_id)
        data = resp.json()
        self.assertEqual(data["selected_dataset"]["upload_id"], "UPL-HOVER-01")
        self.assertEqual(data["selected_dataset"]["file_name"], "hover_dataset.zip")
        self.assertEqual(data["selected_dataset"]["partition_count"], 3)

        local = _flatten(data["resources"]["LOCAL"])
        self.assertEqual(local["Storage ID"], "LOCAL_STORAGE")
        self.assertEqual(local["Verified Stored Files (selected dataset)"], 1)
        self.assertEqual(local["Assigned Files (selected dataset)"], 2)
        self.assertEqual(local["Assigned Partition IDs"], "P-02")

        mecTier = _flatten(data["resources"]["MEC_STORAGE"])
        self.assertEqual(mecTier["Verified Stored Files (selected dataset)"], 1)

        cloud = _flatten(data["resources"]["CLOUD"])
        self.assertEqual(cloud["Assigned Files (selected dataset)"], 1)
        self.assertEqual(cloud["Verified Stored Files (selected dataset)"], 0)
        self.assertTrue(data["resources"]["CLOUD"]["is_emulator"])
        self.assertIn("EMULATOR", data["resources"]["CLOUD"]["badge"])
        self.assertIn("LOCAL CLOUD EMULATOR", str(cloud.values()))

        raw = resp.content.decode("utf-8")
        for forbidden in ["auth_token", "hover-secret-token", "last_known_ip",
                          "sha256_checksum", "absolute_path", "base_path", "C:\\"]:
            self.assertNotIn(forbidden, raw)

    def test_hover_offline_and_emulator_mec_devices(self):
        data = self._hover(upload_id=self.upload.upload_id).json()
        offline = data["resources"]["MEC-901"]
        self.assertIn("OFFLINE — LAST KNOWN TELEMETRY", offline["badge"])
        self.assertTrue(offline["is_stale"])
        rows = _flatten(offline)
        self.assertEqual(rows["Hostname"], "ward-gw")
        self.assertEqual(rows["CPU Utilization"], "42.0%")
        self.assertIn("MEC EMULATOR", data["resources"]["MEC-902"]["title"])

        conn = data["connections"]["CENTRAL->MEC-901"]
        self.assertEqual(conn["sections"][0]["rows"][6], ["Connection Status", "OFFLINE"])
        self.assertEqual(data["connections"]["CENTRAL->LOCAL"]["status"], "ONLINE")

    def test_hover_transfers_and_no_dataset_state(self):
        data = self._hover(upload_id=self.upload.upload_id).json()
        self.assertEqual(len(data["transfers"]), 4)
        by_label = {t["label"]: t for t in data["transfers"]}
        self.assertEqual(by_label["local_a.csv"]["destination"], "LOCAL_STORAGE")
        self.assertEqual(by_label["local_a.csv"]["size_bytes"], 100)
        self.assertEqual(by_label["local_a.csv"]["state"], "COMPLETED")
        self.assertEqual(by_label["mec_img.png"]["partition_id"], "P-03")

        bare = self._hover().json()
        self.assertIsNone(bare["selected_dataset"])
        central = _flatten(bare["resources"]["CENTRAL"])
        self.assertEqual(central["Selected Dataset"], "None selected")

    def test_hover_switching_dataset_replaces_details(self):
        other = DatasetUpload.objects.create(
            upload_id="UPL-HOVER-02", file_name="other_dataset.zip",
            status="COMPLETED", execution_mode="SIMULATION",
            total_files_count=1, total_uncompressed_bytes=9,
        )
        DatasetInventoryItem.objects.create(
            upload=other, file_name="only_other.csv", relative_path="only_other.csv",
            file_size=9, format="CSV", privacy_policy="CLOUD_ALLOWED",
            selected_destination="CLOUD_STORAGE", status="RECOMMENDED",
        )
        first = self._hover(upload_id=self.upload.upload_id).json()
        second = self._hover(upload_id=other.upload_id).json()
        self.assertEqual(second["selected_dataset"]["upload_id"], "UPL-HOVER-02")
        self.assertNotIn("hover_dataset", str(second["selected_dataset"]))
        self.assertEqual(
            _flatten(second["resources"]["LOCAL"])["Assigned Files (selected dataset)"], 0,
        )
        self.assertNotEqual(
            first["resources"]["LOCAL"]["sections"],
            second["resources"]["LOCAL"]["sections"],
        )

    def test_hover_unknown_resource_is_404(self):
        resp = self.client.get(reverse("digital_twin_hover"), {"resource_id": "MEC-404"})
        self.assertEqual(resp.status_code, 404)

    def test_workspace_page_and_modules_expose_hover_system(self):
        resp = self.client.get("/digital-twin/")
        self.assertEqual(resp.status_code, 200)
        for needle in [
            'id="dtw-hover-card"',
            'id="dtw-hover-live"',
            'data-hover-url="/api/digital-twin/hover/"',
            "Hover for live details",
        ]:
            self.assertContains(resp, needle)

        module_dir = Path(settings.BASE_DIR) / "static" / "js" / "digital_twin"
        scene = (module_dir / "scene.js").read_text(encoding="utf-8")
        workflow = (module_dir / "workflow.js").read_text(encoding="utf-8")
        css = (Path(settings.BASE_DIR) / "static" / "css" / "digital_twin_workspace.css").read_text(encoding="utf-8")
        for marker in [
            "raycaster.params.Line.threshold",
            "pickDetailed(clientX, clientY)",
            "objectType: 'connection'",
            "objectType: 'packet'",
            "cycleKeyboardNode",
            "intersectObjects(meshes, true)",
        ]:
            self.assertIn(marker, scene)
        for marker in [
            "ensureHoverData",
            "buildHoverDescriptor",
            "renderHoverCard",
            "positionHoverCard",
            "View Stored Files",
            "View Transfer Details",
            "handleObjectSelect",
            "TOPOLOGY LINK — NO ACTIVE TRANSFER",
        ]:
            self.assertIn(marker, workflow)
        self.assertIn(".dtw-hover-card", css)
        self.assertIn(".dtw-hover-badge.is-online", css)
