"""Regression tests for the pairing-code expiry / registration fix."""

from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from mec_manager.models import MECAgent, PairingCode
from mec_manager.services import active_pairing_code, register_mec


class ActivePairingCodeTests(TestCase):
    def test_skips_expired_unused_code(self):
        expired = PairingCode.objects.create(
            code="SDT-EXPIRED-0001", is_used=False,
            expires_at=timezone.now() - timedelta(minutes=5),
        )
        valid = PairingCode.objects.create(
            code="SDT-VALID-0002", is_used=False,
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        self.assertEqual(active_pairing_code().pk, valid.pk)
        self.assertNotEqual(active_pairing_code().pk, expired.pk)

    def test_generates_fresh_code_when_only_expired_exists(self):
        expired = PairingCode.objects.create(
            code="SDT-EXPIRED-0003", is_used=False,
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        chosen = active_pairing_code()
        self.assertNotEqual(chosen.pk, expired.pk)
        self.assertFalse(chosen.is_used)
        self.assertGreater(chosen.expires_at, timezone.now())


@override_settings(MEC_PAIRING_CHALLENGE_REQUIRED=False)
class RegistrationTransactionTests(TestCase):
    def test_expired_code_is_rejected_without_being_consumed(self):
        expired = PairingCode.objects.create(
            code="SDT-EXPIRED-0004", is_used=False,
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        agent, token, error = register_mec(" SDT-EXPIRED-0004 ", system_name="PC", ip="10.0.0.9")
        self.assertIsNone(agent)
        self.assertIsNone(token)
        self.assertIsNotNone(error)
        expired.refresh_from_db()
        self.assertFalse(expired.is_used)
        self.assertEqual(MECAgent.objects.count(), 0)

    def test_valid_code_registers_and_is_consumed_once(self):
        valid = PairingCode.objects.create(
            code="SDT-VALID-0005", is_used=False,
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        agent, token, error = register_mec(
            "sdt-valid-0005", system_name="PC", ip="10.0.0.9",
        )
        self.assertIsNone(error)
        self.assertIsNotNone(agent)
        self.assertTrue(agent.device_id.startswith("MEC-"))
        self.assertTrue(token)
        valid.refresh_from_db()
        self.assertTrue(valid.is_used)
        self.assertEqual(valid.used_by, agent.device_id)

        # Re-using the same code must fail and must not create another agent.
        again, _, err2 = register_mec("SDT-VALID-0005", system_name="PC", ip="10.0.0.9")
        self.assertIsNone(again)
        self.assertIsNotNone(err2)
        self.assertEqual(MECAgent.objects.count(), 1)
