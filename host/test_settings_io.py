"""Export / import of the settings (v0.51.1): QSettings in ini files of a temporary folder, never the real ones."""
import json
import os
import tempfile
import unittest

from PySide6 import QtCore

import settings_io


class SettingsIoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def store(self, name):
        return QtCore.QSettings(os.path.join(self.dir, name), QtCore.QSettings.IniFormat)

    def test_round_trip_skips_window_places(self):
        a = self.store("a.ini")
        a.setValue("qrz", "N1CALL")
        a.setValue("zoom", 125)
        a.setValue("profile", json.dumps({"frequency": 2403.75}))
        a.setValue("sstv_screen", "DISPLAY2")
        a.setValue("main_geometry", QtCore.QByteArray(b"\x01\x02\xff"))
        a.sync()
        path = os.path.join(self.dir, "export.json")
        n = settings_io.export_settings(a, path, "0.51.1", {"pluto_uri": "ip:192.168.2.1", "qrz": "OTHER"})
        self.assertEqual(n, 6)
        doc = settings_io.read_export(path)
        self.assertEqual(doc["settings"]["qrz"], "N1CALL")              # the store wins over extra
        self.assertEqual(doc["settings"]["main_geometry"], {"b64": "AQL/"})
        b = self.store("b.ini")
        b.setValue("sstv_screen", "MINE")
        done, skipped = settings_io.import_settings(b, path)
        self.assertEqual((done, skipped), (4, 2))
        self.assertEqual(b.value("qrz"), "N1CALL")
        self.assertEqual(int(b.value("zoom")), 125)
        self.assertEqual(b.value("pluto_uri"), "ip:192.168.2.1")
        self.assertEqual(json.loads(b.value("profile")), {"frequency": 2403.75})
        self.assertEqual(b.value("sstv_screen"), "MINE")
        self.assertIsNone(b.value("main_geometry"))

    def test_wrong_file_refused(self):
        path = os.path.join(self.dir, "x.json")
        with open(path, "w") as f:
            json.dump({"hello": 1}, f)
        with self.assertRaises(ValueError):
            settings_io.read_export(path)
        with self.assertRaises(ValueError):
            settings_io.queue_import(path)

    def test_pending_applied_once(self):
        a = self.store("a.ini")
        a.setValue("lang", "it")
        path = os.path.join(self.dir, "export.json")
        settings_io.export_settings(a, path)
        pending = os.path.join(self.dir, "pending", "settings_import.json")
        os.environ["PD4PDX_SETTINGS_PENDING"] = pending
        try:
            self.assertEqual(settings_io.queue_import(path), 1)
            b = self.store("b.ini")
            self.assertEqual(settings_io.apply_pending(b), (1, 0))
            self.assertEqual(b.value("lang"), "it")
            self.assertIsNone(settings_io.apply_pending(b))           # only once
            self.assertTrue(os.path.exists(pending + ".done"))
        finally:
            del os.environ["PD4PDX_SETTINGS_PENDING"]


if __name__ == "__main__":
    unittest.main()
