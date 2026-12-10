import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_modules.connection import run_connection_checks  # noqa: E402


class _FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.headers = {}
        self._payload = payload or {}

    def json(self):
        return self._payload


class _FakeSession:
    def get(self, url, timeout=None, allow_redirects=None, **kwargs):
        return _FakeResponse(200)

    def post(self, url, json=None, timeout=None, **kwargs):
        return _FakeResponse(200, {"challenge_id": "chal-1", "expires_in_seconds": 120})


class _FakeConfig:
    def get(self, key, default=None):
        return default


class _FakeClient:
    def __init__(self):
        self.config = _FakeConfig()
        self.session = _FakeSession()

    def request_pairing_challenge(self, server_url):
        return {"challenge_id": "chal-1", "expires_in_seconds": 120}


class _FakeSocket:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class ConnectionChecksTests(unittest.TestCase):
    def test_all_seven_checks_pass(self):
        client = _FakeClient()
        with mock.patch("agent_modules.connection.socket.create_connection", return_value=_FakeSocket()):
            report = run_connection_checks(client, "https://192.168.1.25:8000")
        self.assertEqual(len(report.results), 7)
        self.assertTrue(report.ok)
        self.assertEqual(report.challenge.get("challenge_id"), "chal-1")

    def test_invalid_address_skips_remaining(self):
        client = _FakeClient()
        report = run_connection_checks(client, "https://bad host:99999")
        self.assertFalse(report.ok)
        self.assertEqual(len(report.results), 7)
        self.assertFalse(report.results[0]["ok"])
        self.assertTrue(all(r["skipped"] for r in report.results[1:]))

    def test_tcp_failure_retries_then_skips(self):
        client = _FakeClient()
        with mock.patch(
            "agent_modules.connection.socket.create_connection",
            side_effect=TimeoutError("timed out"),
        ) as connect:
            with mock.patch("agent_modules.connection.time.sleep"):
                report = run_connection_checks(client, "https://192.168.1.25:8000")
        self.assertFalse(report.ok)
        self.assertEqual(connect.call_count, 3)
        self.assertEqual(report.error_category, "CONNECTION_TIMEOUT")
        self.assertEqual(len(report.results), 7)


if __name__ == "__main__":
    unittest.main()
