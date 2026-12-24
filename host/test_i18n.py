"""v0.26.0: the 12 languages of the GUI."""
import os
import unittest

import i18n


class I18nTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_twelve_languages(self):
        self.assertEqual(len(i18n.LANGUAGES), 12)
        for code, _name in i18n.LANGUAGES:
            if code != "en":
                self.assertGreater(len(i18n.TABLES[code]), 300, code)

    def test_tsv_columns(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "i18n_langs.tsv")
        with open(path, encoding="utf-8") as fh:
            for n, line in enumerate(fh.read().splitlines(), 1):
                if line and not line.startswith("#"):
                    self.assertEqual(len(line.split("\t")), 11, n)

    def test_translate_and_fallback(self):
        i18n.set_language("de")
        self.assertEqual(i18n.T("Settings"), "Einstellungen")
        self.assertEqual(i18n.T("a text nobody translated"), "a text nobody translated")
        i18n.set_language("it")
        self.assertEqual(i18n.T("Satellites"), "Satelliti")
        i18n.set_language("xx")
        self.assertEqual(i18n.LANG, "en")
        self.assertEqual(i18n.T("Settings"), "Settings")


if __name__ == "__main__":
    unittest.main()
