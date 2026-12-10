import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import AgentConfig  # noqa: E402
from agent_modules.registration import register_device, validate_server_input  # noqa: E402


class _FakeApi:
    def __init__(self, result):
        self.result = result

    def register(self, server_url, pairing_code, system_name=None, agent_version=None, challenge_id=None):
        return dict(self.result)


class _FakeLogger:
    def info(self, *a, **k):
        pass

    def error(self, *a, **k):
        pass


class ValidateServerInputTests(unittest.TestCase):
    def test_ipv4_https(self):
        url, error = validate_server_input("192.168.1.25", "8000", "https")
        self.assertIsNone(error)
        self.assertEqual(url, "https://192.168.1.25:8000")

    def test_hostname_http(self):
        url, error = validate_server_input("secure.example.org", 8000, "http")
        self.assertIsNone(error)
        self.assertEqual(url, "http://secure.example.org:8000")

    def test_ipv6_bracketed(self):
        url, error = validate_server_input("::1", "8000", "https")
        self.assertIsNone(error)
        self.assertEqual(url, "https://[::1]:8000")

    def test_rejects_scheme_in_host(self):
        _, error = validate_server_input("https://example.org", "8000", "https")
        self.assertIsNotNone(error)

    def test_rejects_path_and_credentials(self):
        self.assertIsNotNone(validate_server_input("example.org/path", "80", "https")[1])
        self.assertIsNotNone(validate_server_input("user@example.org", "80", "https")[1])

    def test_rejects_bad_port(self):
        self.assertIsNotNone(validate_server_input("example.org", "0", "https")[1])
        self.assertIsNotNone(validate_server_input("example.org", "70000", "https")[1])
        self.assertIsNotNone(validate_server_input("example.org", "abc", "https")[1])

    def test_rejects_bad_scheme(self):
        self.assertIsNotNone(validate_server_input("example.org", "80", "ftp")[1])

    def test_rejects_empty_host(self):
        self.assertIsNotNone(validate_server_input("", "80", "https")[1])


class RegisterDeviceTests(unittest.TestCase):
    def _config(self):
        config = AgentConfig()
        config.save_credentials = lambda: None
        return config

    def test_success_persists_server_fields(self):
        config = self._config()
        api = _FakeApi({
            "device_id": "MEC-7A1",
            "auth_token": "secret-token",
            "token": "drf-token",
        })
        ok = register_device(config, api, _FakeLogger(), "https://10.0.0.5:8000", "SDT-AAAA-BBBB")
        self.assertTrue(ok)
        self.assertEqual(config.server_url, "https://10.0.0.5:8000")
        self.assertEqual(config.device_id, "MEC-7A1")
        self.assertEqual(config.auth_token, "secret-token")
        self.assertEqual(config.token, "drf-token")
        self.assertTrue(config.is_registered())

    def test_server_error_does_not_persist(self):
        config = self._config()
        api = _FakeApi({"error": "Invalid, expired or already-used pairing code"})
        ok = register_device(config, api, _FakeLogger(), "https://10.0.0.5:8000", "SDT-BAD")
        self.assertFalse(ok)
        self.assertIsNone(config.device_id)
        self.assertFalse(config.is_registered())


if __name__ == "__main__":
    unittest.main()
