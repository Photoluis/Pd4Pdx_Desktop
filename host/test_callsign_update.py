"""v0.50.0: callsign check, language from the prefix, update version compare (no network)."""
import io
import json
import unittest

import callsign
import update_check


class CallsignTests(unittest.TestCase):
    def test_valid(self):
        for c in ("IQ7GC", "iz7pdx", "K1ABC", "DL1XYZ", "G4ABC", "2E0ABC", "9A1AA", "IQ7GC/P", "HB9/IQ7GC", "JA1ZZZ",
                  "BY1AA", "PY2XX"):
            self.assertTrue(callsign.valid(c), c)

    def test_not_valid(self):
        for c in ("", "N0CALL", "NOCALL", "ABC", "12345", "IQ7", "IQ7GC!", "I Q", "7GC", "MYCALL", "X" * 20):
            self.assertFalse(callsign.valid(c), c)

    def test_language(self):
        cases = {"IQ7GC": "it", "IZ7PDX": "it", "DL1XYZ": "de", "OE3ABC": "de", "F4ABC": "fr", "EA4XX": "es",
                 "LU1AA": "es", "CT1AAA": "pt", "PY2XX": "pt", "PA3ABC": "nl", "ON4AA": "nl", "SP5ABC": "pl",
                 "OK1ABC": "cs", "UA3AA": "ru", "R2AB": "ru", "JA1ZZZ": "ja", "BY1AA": "zh", "K1ABC": "en",
                 "G4ABC": "en", "IQ7GC/P": "it", "HB9/IQ7GC": "it"}
        for c, lang in cases.items():
            self.assertEqual(callsign.language_for(c), lang, c)


class UpdateTests(unittest.TestCase):
    def test_newer(self):
        self.assertTrue(update_check.newer("v0.50.0", "0.49.1"))
        self.assertTrue(update_check.newer("0.49.10", "0.49.9"))
        self.assertFalse(update_check.newer("v0.49.1", "0.49.1"))
        self.assertFalse(update_check.newer("v0.48.0", "0.49.1"))
        self.assertFalse(update_check.newer("", "0.49.1"))

    def test_fetch(self):
        body = json.dumps({"tag_name": "v0.51.0", "html_url": "https://example.invalid/r", "body": "notes"}).encode()

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        got = update_check.fetch(opener=lambda req, timeout: R(body))
        self.assertEqual(got["version"], "0.51.0")

        def fail(req, timeout):
            raise OSError("offline")
        self.assertIsNone(update_check.fetch(opener=fail))
        draft = json.dumps({"tag_name": "v9.0.0", "draft": True}).encode()
        self.assertIsNone(update_check.fetch(opener=lambda req, timeout: R(draft)))


if __name__ == "__main__":
    unittest.main()
