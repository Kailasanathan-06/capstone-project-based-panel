"""Tests for the authenticated MEC task-file download endpoint.

Run with:  python manage.py test tests.test_mec_task_file -v 2
"""

import os
import shutil
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "securedt.settings")

from django.conf import settings  # noqa: E402
from django.contrib.auth.models import User  # noqa: E402
from django.test import TestCase  # noqa: E402
from PIL import Image  # noqa: E402
from rest_framework.authtoken.models import Token  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

from mec_manager.models import MECAgent, PairingCode  # noqa: E402
from tasks.models import Task  # noqa: E402


class MECTaskFileTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="op", password="pass")
        self.staff = APIClient()
        self.staff.force_authenticate(user=self.user)

        code = PairingCode.generate_new()
        challenge = self.staff.post("/api/mec/pairing-challenge/", {}, format="json")
        self.assertEqual(challenge.status_code, 200, challenge.data)
        res = self.staff.post(
            "/api/mec/register/",
            {"pairing_code": code.code, "challenge_id": challenge.data["challenge_id"],
             "system_name": "TaskFile MEC", "server_url": "http://127.0.0.1:8000"},
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.device_id = res.data["device_id"]
        self.agent = MECAgent.objects.get(device_id=self.device_id)
        self.token = Token.objects.get(user=self.agent.user).key
        self.mec = APIClient()

        # Task files must live under an allowed root (project BASE_DIR here);
        # the endpoint correctly rejects anything outside it.
        self.tmp_dir = Path(settings.BASE_DIR) / "data_storage" / "test_task_files"
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, self.tmp_dir, True)
        self.image_path = self.tmp_dir / "scan.png"
        Image.new("L", (16, 16), color=128).save(self.image_path)

    def _headers(self):
        return {"HTTP_AUTHORIZATION": f"Token {self.token}", "HTTP_X_MEC_ID": self.device_id}

    def _task(self, **overrides):
        defaults = {
            "name": "Downloadable",
            "status": "ASSIGNED",
            "assigned_mec": self.agent,
            "image_path": str(self.image_path),
            "privacy_policy": "TRUSTED_EDGE",
        }
        defaults.update(overrides)
        return Task.objects.create(**defaults)

    def _get(self, task_id):
        return self.mec.get(f"/api/mec/{self.device_id}/task-file/?task_id={task_id}", **self._headers())

    def test_approved_mec_downloads_assigned_file_with_checksum(self):
        self.staff.post(f"/api/mec/{self.device_id}/approve/", {}, format="json")
        task = self._task()
        res = self._get(task.task_id)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["X-File-Name"], "scan.png")
        self.assertEqual(len(res["X-Checksum-Sha256"]), 64)
        body = b"".join(res.streaming_content)
        self.assertTrue(body.startswith(b"\x89PNG"))

    def test_unapproved_mec_cannot_download(self):
        task = self._task()
        self.assertIn(self._get(task.task_id).status_code, (401, 403))

    def test_other_mecs_task_is_not_downloadable(self):
        self.staff.post(f"/api/mec/{self.device_id}/approve/", {}, format="json")
        other = Task.objects.create(
            name="SomeoneElses", status="ASSIGNED", image_path=str(self.image_path),
            privacy_policy="TRUSTED_EDGE",
        )
        self.assertEqual(self._get(other.task_id).status_code, 404)

    def test_local_only_task_blocked_by_policy(self):
        self.staff.post(f"/api/mec/{self.device_id}/approve/", {}, format="json")
        task = self._task(privacy_policy="LOCAL_ONLY")
        self.assertEqual(self._get(task.task_id).status_code, 403)

    def test_completed_task_not_downloadable(self):
        self.staff.post(f"/api/mec/{self.device_id}/approve/", {}, format="json")
        task = self._task(status="COMPLETED")
        self.assertEqual(self._get(task.task_id).status_code, 409)

    def test_path_outside_allowed_roots_blocked(self):
        self.staff.post(f"/api/mec/{self.device_id}/approve/", {}, format="json")
        task = self._task(image_path="C:\\Windows\\win.ini")
        self.assertEqual(self._get(task.task_id).status_code, 403)
