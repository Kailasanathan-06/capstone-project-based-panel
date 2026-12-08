"""Clean-session dashboard reset + live upload-session sharing tests."""

import io
import zipfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from datasets.models import DashboardEpoch, DatasetUpload, UploadSession
from engine.storage_manager import ensure_storage_destinations_initialized


def _zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("clinical/vitals.csv", "id,hr\n1,72\n")
        z.writestr("imaging/scan.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
        z.writestr("admin/schedule.json", '{"schedule_id": "BATCH-99"}')
    return buf.getvalue()


class CleanSessionDashboardTests(TestCase):
    def setUp(self):
        ensure_storage_destinations_initialized()
        self.staff = get_user_model().objects.create_user(
            username="reset-admin", password="test-pass-123", is_staff=True
        )
        self.user = get_user_model().objects.create_user(
            username="reset-user", password="test-pass-123"
        )
        DatasetUpload.objects.create(
            upload_id="UPL-OLD-SESSION-01", file_name="old_demo.zip",
            status="COMPLETED", execution_mode="SIMULATION",
            total_files_count=3, total_uncompressed_bytes=500,
        )

    def test_reset_requires_staff_and_zeroes_counts(self):
        # Anonymous / non-staff cannot reset.
        self.assertIn(self.client.post(reverse("api_dashboard_reset")).status_code, (401, 403, 302))
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse("api_dashboard_reset")).status_code, 403)
        # Before reset the old upload is counted.
        stats = self.client.get(reverse("api_dashboard_stats")).json()
        self.assertEqual(stats["total_uploads"], 1)

        self.client.force_login(self.staff)
        resp = self.client.post(reverse("api_dashboard_reset"))
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["total_uploads"], 0)
        self.assertEqual(data["datasets_analyzed"], 0)
        self.assertEqual(data["analyzed_reports"], 0)
        self.assertEqual(data["tasks_completed"], 0)
        self.assertEqual(data["tasks_failed"], 0)
        self.assertEqual(data["tasks_pending"], 0)

        stats = self.client.get(reverse("api_dashboard_stats")).json()
        self.assertEqual(stats["total_uploads"], 0)
        self.assertIsNone(stats["latest_upload"])
        self.assertEqual(self.client.get(reverse("api_task_history")).json()["count"], 0)
        self.assertEqual(self.client.get(reverse("api_dataset_reports")).json()["count"], 0)
        # Record retained in DB (not deleted), epoch row exists.
        self.assertTrue(DatasetUpload.objects.filter(upload_id="UPL-OLD-SESSION-01").exists())
        self.assertTrue(DashboardEpoch.objects.exists())

    def test_new_upload_after_reset_counts_from_zero(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(reverse("api_dashboard_reset")).status_code, 200)
        uploaded = SimpleUploadedFile("live_session.zip", _zip_bytes(), content_type="application/zip")
        resp = self.client.post(reverse("api_upload_dataset"), {"file": uploaded, "execution_mode": "SIMULATION"})
        self.assertEqual(resp.status_code, 200, resp.content)
        payload = resp.json()
        self.assertTrue(payload["success"])
        self.assertIn("session_id", payload)
        self.assertTrue(payload["session_id"].startswith("SES-"))
        stats = self.client.get(reverse("api_dashboard_stats")).json()
        self.assertEqual(stats["total_uploads"], 1)


class LiveSharingSessionTests(TestCase):
    def setUp(self):
        ensure_storage_destinations_initialized()
        self.user = get_user_model().objects.create_user(
            username="live-owner", password="test-pass-123", is_staff=True
        )
        self.client.force_login(self.user)

    def _upload(self, name, mode="SIMULATION"):
        uploaded = SimpleUploadedFile(name, _zip_bytes(), content_type="application/zip")
        resp = self.client.post(reverse("api_upload_dataset"), {"file": uploaded, "execution_mode": mode})
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()

    def test_upload_creates_unique_session_and_live_payload(self):
        first = self._upload("session_one.zip")
        second = self._upload("session_two.zip")
        self.assertNotEqual(first["session_id"], second["session_id"])
        self.assertEqual(UploadSession.objects.filter(session_id=first["session_id"]).count(), 1)

        resp = self.client.get(reverse("digital_twin_session_live", args=[first["session_id"]]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["session"]["session_id"], first["session_id"])
        self.assertEqual(data["session"]["original_zip_name"], "session_one.zip")
        names = {row["file_name"] for row in data["live_transfers"]}
        self.assertEqual(names, {"vitals.csv", "scan.png", "schedule.json"})
        for row in data["live_transfers"]:
            self.assertEqual(row["source_resource_id"], "CENTRAL")
            self.assertIn(row["status"], {"SCHEDULED", "QUEUED", "BLOCKED", "FAILED"})
            self.assertEqual(row["session_id"], first["session_id"])
        # Simulation must never claim STORED.
        self.assertNotIn("STORED", {row["status"] for row in data["live_transfers"]})
        self.assertTrue(data["summary"]["processing_result"].startswith("SCHEDULED"))
        self.assertEqual(data["summary"]["extracted_files"], 3)
        # GA/scheduling rows present with real destinations.
        sched = {s["file_name"]: s for s in data["scheduling"]["files"]}
        self.assertEqual(set(sched), names)

    def test_session_isolation_and_report_csv(self):
        first = self._upload("iso_one.zip")
        second = self._upload("iso_two.zip")
        one = self.client.get(reverse("digital_twin_session_live", args=[first["session_id"]])).json()
        two = self.client.get(reverse("digital_twin_session_live", args=[second["session_id"]])).json()
        self.assertEqual(one["dataset"]["upload_id"], first["upload_id"])
        self.assertEqual(two["dataset"]["upload_id"], second["upload_id"])
        self.assertNotEqual(one["dataset"]["upload_id"], two["dataset"]["upload_id"])

        report = self.client.get(reverse("digital_twin_session_report_csv", args=[first["session_id"]]))
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report["Content-Type"], "text/csv")
        body = report.content.decode("utf-8")
        self.assertIn(first["session_id"], body)
        self.assertIn("vitals.csv", body)
        self.assertIn("SCHEDULED", body)

    def test_unknown_session_returns_empty_live_payload(self):
        resp = self.client.get(reverse("digital_twin_session_live", args=["SES-DOES-NOT-EXIST"]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIsNone(data["session"])
        self.assertEqual(data["live_transfers"], [])
        for tier in data["tiers"].values():
            self.assertEqual(tier["files"], [])
