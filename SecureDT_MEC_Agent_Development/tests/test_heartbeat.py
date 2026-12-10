import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_modules.heartbeat import HeartbeatLoop  # noqa: E402


class _FakeConfig:
    def get(self, key, default=None):
        return {"heartbeat_interval": 10, "server_url": "https://example:8000"}.get(key, default)


class _FakeTelemetry:
    def collect(self, server_url=None):
        return {"cpu_usage": 1.0}


class _FakeApi:
    def __init__(self, ok):
        self.ok = ok
        self.sent = None

    def heartbeat_once(self, payload):
        self.sent = payload
        return self.ok


class HeartbeatLoopTests(unittest.TestCase):
    def test_try_once_success_records_timestamp(self):
        api = _FakeApi(True)
        loop = HeartbeatLoop(_FakeConfig(), api, _FakeTelemetry(), None, None, "1.3.0")
        self.assertTrue(loop.try_once())
        self.assertIsNotNone(loop.last_heartbeat_at)
        self.assertEqual(api.sent["agent_version"], "1.3.0")

    def test_try_once_failure_leaves_timestamp_unset(self):
        loop = HeartbeatLoop(_FakeConfig(), _FakeApi(False), _FakeTelemetry(), None, None, "1.3.0")
        self.assertFalse(loop.try_once())
        self.assertIsNone(loop.last_heartbeat_at)


if __name__ == "__main__":
    unittest.main()
