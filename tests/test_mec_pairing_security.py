"""MEC pairing security: challenge binding, expiry, reuse, rate-limit, audit.

Run with:  python manage.py test tests.test_mec_pairing_security -v 2
"""

import os
from datetime import timedelta

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "securedt.settings")

from django.test import TestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

from datasets.models import SecurityAuditEvent  # noqa: E402
from mec_manager.models import PairingCode  # noqa: E402


class MECPairingSecurityTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

    def challenge(self, ip):
        res = self.client.post("/api/mec/pairing-challenge/", {}, format="json", REMOTE_ADDR=ip)
        self.assertEqual(res.status_code, 200, res.data)
        return res.data["challenge_id"]

    def register(self, code_value, ip, challenge_id=None):
        payload = {"pairing_code": code_value, "system_name": "Pairing Test MEC"}
        if challenge_id is not None:
            payload["challenge_id"] = challenge_id
        return self.client.post("/api/mec/register/", payload, format="json", REMOTE_ADDR=ip)

    def test_register_requires_valid_challenge(self):
        code = PairingCode.generate_new()
        res = self.register(code.code, "10.11.0.1")
        self.assertEqual(res.status_code, 400)
        self.assertIn("challenge", res.data["error"].lower())

    def test_register_with_challenge_succeeds_and_challenge_is_single_use(self):
        ip = "10.11.0.2"
        code = PairingCode.generate_new()
        challenge_id = self.challenge(ip)
        res = self.register(code.code, ip, challenge_id)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertTrue(res.data["device_id"].startswith("MEC-"))

        second_code = PairingCode.generate_new()
        reuse = self.register(second_code.code, ip, challenge_id)
        self.assertEqual(reuse.status_code, 400)

    def test_challenge_bound_to_request_ip(self):
        code = PairingCode.generate_new()
        challenge_id = self.challenge("10.11.0.3")
        res = self.register(code.code, "10.11.0.99", challenge_id)
        self.assertEqual(res.status_code, 400)

    def test_reused_pairing_code_rejected(self):
        ip = "10.11.0.4"
        code = PairingCode.generate_new()
        first = self.register(code.code, ip, self.challenge(ip))
        self.assertEqual(first.status_code, 201, first.data)
        second = self.register(code.code, ip, self.challenge(ip))
        self.assertEqual(second.status_code, 400)

    def test_expired_pairing_code_rejected(self):
        ip = "10.11.0.5"
        code = PairingCode.objects.create(
            code="SDT-EXPIRED1-00",
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        res = self.register(code.code, ip, self.challenge(ip))
        self.assertEqual(res.status_code, 400)
        self.assertIn("expired", res.data["error"].lower())

    def test_failed_attempt_is_audited_without_the_code(self):
        ip = "10.11.0.6"
        res = self.register("SDT-WRONGCODE-AA", ip, self.challenge(ip))
        self.assertEqual(res.status_code, 400)
        event = SecurityAuditEvent.objects.filter(event_type="INVALID_PAIRING_CODE").first()
        self.assertIsNotNone(event)
        self.assertEqual(event.source_ip, ip)
        self.assertNotIn("SDT-WRONGCODE-AA", event.details_json or "")
        self.assertNotIn("SDT-WRONGCODE-AA", event.description or "")

    @override_settings(MEC_PAIRING_MAX_FAILURES=3)
    def test_rate_limit_after_repeated_failures(self):
        ip = "10.11.0.7"
        for _ in range(3):
            res = self.register("SDT-BADCODE1-AA", ip, self.challenge(ip))
            self.assertEqual(res.status_code, 400)
        blocked = self.client.post("/api/mec/pairing-challenge/", {}, format="json", REMOTE_ADDR=ip)
        self.assertEqual(blocked.status_code, 429)
        blocked_register = self.register("SDT-BADCODE1-AA", ip, "whatever")
        self.assertEqual(blocked_register.status_code, 429)
