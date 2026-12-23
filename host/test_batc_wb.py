"""BATC online WB spectrum (v0.15.0): frame parsing and trace, without any network."""
import os
import unittest

import numpy as np

os.environ["PD4PDX_NO_BATC"] = "1"
import batc_wb  # noqa: E402


def fake_frame():
    f = batc_wb.freqs()
    v = np.full(batc_wb.POINTS, 11000.0)
    v[np.abs(f - 10491.5) < 0.7] += 15 * batc_wb.BATC_PER_DB          # beacon, 1.4 MHz flat
    v[np.abs(f - 10494.75) < 0.17] += 8 * batc_wb.BATC_PER_DB
    v[:3] = 0                                                         # no data at the edges
    return v.astype("<u2")


class BatcTest(unittest.TestCase):
    def test_no_network_when_disabled(self):
        self.assertTrue(batc_wb.disabled())
        self.assertFalse(batc_wb.reachable())
        with self.assertRaises(ConnectionError):
            batc_wb.BatcSweep().open()

    def test_frame_to_db_skips_empty_points(self):
        f, db = batc_wb.to_db(fake_frame())
        self.assertEqual(len(f), batc_wb.POINTS - 3)
        self.assertAlmostEqual(f[-1], 10499.5, places=6)
        self.assertAlmostEqual(db.max() - np.median(db), 15.0, places=1)

    def test_trace_on_the_panorama_grid(self):
        sw = batc_wb.BatcSweep()
        f, db = batc_wb.to_db(fake_frame())
        out = sw.stitch([(f, db, 10495.0)])
        self.assertEqual(len(out), len(sw.freqs))
        self.assertTrue(np.isnan(out[sw.freqs < 10490.4]).all())    # outside the BATC span: no data, not invented
        at = lambda mhz: out[np.argmin(np.abs(sw.freqs - mhz))]
        self.assertAlmostEqual(at(10491.5), 15.0, delta=0.5)
        self.assertAlmostEqual(at(10494.75), 8.0, delta=0.5)
        self.assertAlmostEqual(at(10497.0), 0.0, delta=0.5)
        from rx_band import detect_signal
        dl, sr = detect_signal(sw.freqs, np.nan_to_num(out, nan=0.0), 10494.7)[:2]
        self.assertAlmostEqual(dl, 10494.75, delta=0.02)
        self.assertEqual(sr, 333000)


if __name__ == "__main__":
    unittest.main()
