"""Edge Agent release download integrity tests.

Run with:
    python manage.py test tests.test_edge_agent_download -v 2

Guards the distribution contract: the download endpoint serves the exact
verified artifact bytes (hash equals release/release_manifest.json),
with correct headers, and the download page reports signature status
honestly (no 'verified signed' claim for an unsigned build).
"""

import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "securedt.settings")

from django.conf import settings  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

BASE = Path(settings.BASE_DIR)
MANIFEST = json.loads((BASE / "release" / "release_manifest.json").read_text(encoding="utf-8"))
EXE = BASE / "dist" / "SecureDT_Edge_Agent.exe"
DEB = BASE / "release" / "securedt-edge-agent_1.3.1_all.deb"


def release_sums():
    sums = {}
    for line in (BASE / "release" / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            sums[parts[-1].lstrip("*")] = parts[0].lower()
    return sums


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class EdgeAgentDownloadTests(TestCase):
    def test_download_serves_exact_verified_bytes(self):
        self.assertTrue(EXE.exists(), "release artifact missing - build first")
        response = Client().get("/api/app/edge-systems/download-exe/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"], "application/vnd.microsoft.portable-executable"
        )
        self.assertEqual(int(response["Content-Length"]), EXE.stat().st_size)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        body = b"".join(response.streaming_content)
        self.assertEqual(hashlib.sha256(body).hexdigest(), MANIFEST["sha256"])
        self.assertEqual(body[:2], b"MZ")

    def test_download_deb_serves_exact_verified_bytes(self):
        self.assertTrue(DEB.exists(), "release .deb artifact missing - build first")
        response = Client().get("/api/app/edge-systems/download-deb/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"], "application/vnd.debian.binary-package"
        )
        self.assertEqual(int(response["Content-Length"]), DEB.stat().st_size)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        body = b"".join(response.streaming_content)
        self.assertEqual(body[:8], b"!<arch>\n")
        self.assertEqual(hashlib.sha256(body).hexdigest(), release_sums()[DEB.name])

    def test_release_info_matches_manifest(self):
        from datasets.views_pages import edge_agent_release_info

        info = edge_agent_release_info()
        self.assertIsNotNone(info)
        self.assertEqual(info["sha256"], MANIFEST["sha256"])
        self.assertTrue(info["hash_matches_manifest"])
        self.assertEqual(info["signed_valid"], MANIFEST["signature_status"].startswith("Valid"))

    def test_download_page_shows_checksum_and_honest_signature_status(self):
        response = Client().get("/edge-system/")
        if response.status_code == 404:  # page path differs; fall back to view template check
            response = Client().get("/mec-edge/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8", errors="ignore")
        self.assertIn(MANIFEST["sha256"], html)
        # Download button offers both platform artifacts.
        self.assertIn("/api/app/edge-systems/download-exe/", html)
        self.assertIn("/api/app/edge-systems/download-deb/", html)
        if MANIFEST["signature_status"].startswith("Valid"):
            self.assertIn("Verified signed production release", html)
        else:
            self.assertIn("Unsigned development build", html)
            self.assertNotIn("Verified signed production release", html)
