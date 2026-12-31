"""v0.60.0 phase E: HF / MF / LF / VLF bands, memory of the settings of each band, VLF tuning above the dial."""
import os
import tempfile
import unittest

from qt import QtCore

import band_memory
import band_views as BV
import op_modes as O
import sdr_audio


class HfBandTests(unittest.TestCase):
    def test_views_and_keys(self):
        for v in BV.HF_ORDER:
            low, high = BV.VIEW_RANGE[v]
            self.assertLess(low, high)
            self.assertIn(v, BV.BAND_KEYS)
            self.assertTrue(O.allows(O.VOICE, v) and O.allows(O.CW, v) and O.allows(O.SSTV, v))
            self.assertFalse(O.allows(O.DATV_TROPO, v))
        self.assertEqual(BV.view_for_frequency(7.074, "qo100"), "40m")
        self.assertEqual(BV.view_for_frequency(0.0172, "qo100"), "vlf")

    def test_sideband(self):
        self.assertEqual(BV.mode_for("40m", 7.100), "LSB")
        self.assertEqual(BV.mode_for("80m", 3.760), "LSB")
        self.assertEqual(BV.mode_for("20m", 14.200), "USB")
        self.assertEqual(BV.mode_for("60m", 5.360), "USB")
        self.assertEqual(BV.mode_for("10m", 29.600), "FM")
        self.assertEqual(BV.mode_for("40m", 7.020), "USB")          # CW segment: the CW mode picks CW

    def test_access(self):
        self.assertEqual(BV.band_access("40m", "rtl", "esp32c3"), (False, False))
        self.assertEqual(BV.band_access("40m", "sdrplay", "esp32c3"), (True, False))
        self.assertEqual(BV.band_access("vlf", "sdrplay", "hackrf"), (True, False))
        self.assertEqual(BV.band_access("160m", "rtl", "hackrf"), (False, True))

    def test_vlf_tunes_above(self):
        with self.assertRaises(ValueError) as e:                    # RTL cannot, but the message shows the centre
            sdr_audio.open_receiver("rtl", 0.0172, None, 0.0)
        self.assertIn("0.167", str(e.exception))


class BandMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = QtCore.QSettings(os.path.join(self.tmp.name, "t.ini"), QtCore.QSettings.IniFormat)

    def tearDown(self):
        self.st.sync()
        del self.st
        self.tmp.cleanup()

    def test_save_load_changes(self):
        st = self.st
        st.setValue("sdrplay_ant", "B")
        st.setValue("ptt_relay_line", "RTS")
        band_memory.save(st, "2m")
        st.setValue("sdrplay_ant", "A")
        st.setValue("ptt_relay_line", "DTR")
        band_memory.save(st, "40m")
        mem = band_memory.load(st, "2m")
        self.assertEqual(band_memory.changes(st, mem), {"sdrplay_ant": "B", "ptt_relay_line": "RTS"})
        self.assertEqual(band_memory.bands_saved(st), ["2m", "40m"])
        self.assertIn("PTT relay", band_memory.describe(band_memory.changes(st, mem)))
        band_memory.forget(st)
        self.assertEqual(band_memory.bands_saved(st), [])

    def test_disabled(self):
        self.st.setValue("band_memory", "false")
        band_memory.save(self.st, "2m")
        self.assertIsNone(band_memory.load(self.st, "2m"))


if __name__ == "__main__":
    unittest.main()
