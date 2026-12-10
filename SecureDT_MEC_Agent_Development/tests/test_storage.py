import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_modules import storage  # noqa: E402


class StorageTests(unittest.TestCase):
    def test_safe_task_id_strips_unsafe_characters(self):
        self.assertEqual(storage.safe_task_id("../../etc/passwd"), "etc-passwd")
        self.assertEqual(storage.safe_task_id("task 1:2*3"), "task-1-2-3")

    def test_disk_usage_returns_expected_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = storage.disk_usage_for(Path(tmp))
        for key in ("total_storage_gb", "available_storage_gb", "disk_usage_pct"):
            self.assertIn(key, info)

    def test_has_capacity_true_for_small_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(storage.has_capacity(Path(tmp), 1024))

    def test_session_dir_is_created_and_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = storage.session_dir(Path(tmp), "MEC-123", "../evil/task")
            self.assertTrue(folder.is_dir())
            self.assertEqual(folder.parent, Path(tmp) / "MEC-123")


if __name__ == "__main__":
    unittest.main()
