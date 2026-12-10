import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_modules.pairing import is_plausible_code, normalize_code  # noqa: E402


class PairingCodeTests(unittest.TestCase):
    def test_normalize_strips_and_uppercases(self):
        self.assertEqual(normalize_code("  sdt-ab12-cd  "), "SDT-AB12-CD")

    def test_normalize_handles_none(self):
        self.assertEqual(normalize_code(None), "")

    def test_plausible_accepts_real_shape(self):
        self.assertTrue(is_plausible_code("SDT-AB12-CD"))
        self.assertTrue(is_plausible_code("ABCD1234"))

    def test_plausible_rejects_empty_and_symbols(self):
        self.assertFalse(is_plausible_code(""))
        self.assertFalse(is_plausible_code("bad code!"))
        self.assertFalse(is_plausible_code("x"))


if __name__ == "__main__":
    unittest.main()
