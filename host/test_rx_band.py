import unittest

import numpy as np

import rx_band


class RxBandTest(unittest.TestCase):
    def setUp(self):
        sw = rx_band.SimSweep(0)
        self.sweep = sw
        self.db = sw.stitch([(f, db, c) for c in sw.centers for f, db in [sw.measure(None, c)]])

    def test_centers_cover_the_transponder(self):
        c = self.sweep.centers
        self.assertLessEqual(c[0] - self.sweep.half, rx_band.PAN_LOW)
        self.assertGreaterEqual(c[-1] + self.sweep.half, rx_band.PAN_HIGH)

    def test_stitched_trace_is_complete_with_floor_near_zero(self):
        self.assertTrue(np.isfinite(self.db).all())
        self.assertLess(abs(float(np.percentile(self.db, 10))), 1.0)

    def test_parked_trace_has_only_the_own_downlink(self):
        sw = rx_band.SimSweep(0).park(10494.75)                     # Pluto TX: own downlink only
        self.assertEqual(sw.centers, [10494.75])
        db = sw.stitch([(f, d, c) for c in sw.centers for f, d in [sw.measure(None, c)]])
        f = sw.freqs
        self.assertTrue(np.isfinite(db).all())
        self.assertGreater(db[np.abs(f - 10494.75) < .1].max(), 6)  # the own signal
        self.assertEqual(float(np.abs(db[np.abs(f - 10491.5) < .5]).max()), 0.0)   # beacon area = floor
        self.assertEqual(float(np.abs(db[np.abs(f - 10498.25) < .1]).max()), 0.0)

    def test_detect_signals(self):
        f = self.sweep.freqs
        for fc, sr, _snr in rx_band.SimSweep.SIGNALS:
            hit = rx_band.detect_signal(f, self.db, fc + 0.05)
            self.assertIsNotNone(hit, fc)
            self.assertAlmostEqual(hit[0], fc, delta=0.03)
            self.assertEqual(hit[1], sr)

    def test_no_signal_on_empty_spot(self):
        self.assertIsNone(rx_band.detect_signal(self.sweep.freqs, self.db, 10493.2))

    def test_snap_sr(self):
        self.assertEqual(rx_band.snap_sr(1480e3), 1500000)
        self.assertEqual(rx_band.snap_sr(340e3), 333000)
        self.assertEqual(rx_band.snap_sr(118e3), 125000)


if __name__ == "__main__":
    unittest.main()
