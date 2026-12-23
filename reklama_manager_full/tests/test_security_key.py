from __future__ import annotations
import base64
import unittest
from app.keyring import decode_master_key


class MasterKeyFormatTests(unittest.TestCase):
    def test_legacy_64_character_hex_key_is_accepted_without_rotation(self):
        raw = bytes(range(32))
        self.assertEqual(decode_master_key(raw.hex()), raw)

    def test_documented_urlsafe_base64_key_is_accepted(self):
        raw = bytes(reversed(range(32)))
        encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        self.assertEqual(decode_master_key(encoded), raw)

    def test_invalid_or_wrong_length_key_has_clear_error(self):
        for value in (None, "", "not-a-valid-key", "00" * 31):
            with self.subTest(value=value):
                with self.assertRaisesRegex(RuntimeError, "APP_MASTER_KEY"):
                    decode_master_key(value)


if __name__ == "__main__":
    unittest.main()
