"""v0.63.0: second spectrum with the whole band of the SDR (sdr_band.py): frequencies aligned with the one above."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from qt import QtWidgets as W

import sdr_band as S

APP = W.QApplication.instance() or W.QApplication([])


class FakeMain(W.QWidget):
    view, low, high = "70cm", 430.0, 440.0

    def xd(self, f):
        return 20 + (f - self.low) / (self.high - self.low) * 2000

    def bx(self, f):
        return self.xd(f)

    def paint_sdr_marks(self, p, top, trace_h):
        self.seen = (self.low, self.high)


def band(f_sig, centre, span=3.84, n=26214, lvl=40.0):
    db = np.zeros(n, np.float32)
    db[int((f_sig - centre + span / 2) / span * n)] = lvl
    return db


class TestSdrBand(unittest.TestCase):
    def setUp(self):
        self.m = FakeMain()
        self.b = S.SdrBandWidget(self.m)
        self.b.resize(2040, 300)

    def column(self):
        """MHz (own scale) of the brightest column of the newest waterfall row."""
        row = self.b.buf[self.b.head]
        lum = sum((row >> s) & 0xFF for s in (0, 8, 16)).astype(int)
        return self.b.mhz_at(self.b.x0() + int(lum.argmax()) + .5)

    def test_signal_on_its_frequency(self):
        for f in (433.3410, 435.0, 436.9):
            self.b.set_band(435.0, 3.84e6, band(f, 435.0), "PLUTO")
            self.assertLess(abs(self.column() - f), 3.84 / 2000)
            self.assertAlmostEqual(self.b.mhz_at(self.b.xd(f)), f, places=6)

    def test_history_follows_a_retune(self):
        f = 434.5
        self.b.set_band(435.0, 3.84e6, band(f, 435.0), "PLUTO")
        for c in (434.2, 435.3):                         # the old row must stay on the same MHz
            self.b.set_band(c, 3.84e6, band(f, c), "PLUTO")
            n = len(self.b.buf)
            for back in range(2):
                row = self.b.buf[(self.b.head + back) % n]
                lum = sum((row >> s) & 0xFF for s in (0, 8, 16)).astype(int)
                self.assertLess(abs(self.b.mhz_at(self.b.x0() + int(lum.argmax()) + .5) - f), 2.1 * 3.84 / 2000)

    def test_other_rate_or_device_restarts(self):
        self.b.set_band(435.0, 3.84e6, band(435, 435.0), "PLUTO")
        for _ in range(4):
            self.b.set_band(435.0, 3.84e6, band(435, 435.0), "PLUTO")
        self.b.set_band(435.0, 0.96e6, band(435, 435.0, .96, 6553), "RTL")
        dark = (self.b.buf == S.DARK_PX).all(axis=1).sum()
        self.assertEqual(dark, len(self.b.buf) - 1)

    def test_resize_keeps_history(self):
        for _ in range(10):
            self.b.set_band(435.0, 3.84e6, band(435, 435.0), "PLUTO")
        self.b.resize(2040, 700)
        self.b.set_band(435.0, 3.84e6, band(435, 435.0), "PLUTO")
        self.assertEqual((self.b.buf != S.DARK_PX).any(axis=1).sum(), 11)

    def test_ruler_and_scale(self):
        self.assertAlmostEqual(S.ruler_step(3.84, 2000), .2)
        self.assertAlmostEqual(S.ruler_step(.96, 2000), .05)
        self.assertEqual(S.shared((430, 440), (433, 437)), (433, 437))
        self.assertEqual(S.shared((10489.5, 10490), (10488.6, 10492.5)), (10489.5, 10490))
        self.assertIsNone(S.shared((430, 440), (144, 146)))
        self.assertIn("2.6", S.scale_text((430, 440), (433.08, 436.92)))
        self.assertIn("7.7", S.scale_text((10489.5, 10490), (10488.6, 10492.44)))

    def test_narrow_signal_never_lost(self):
        for i in range(0, 26214, 997):
            db = np.zeros(26214, np.float32)
            db[i] = 30
            self.assertEqual(S.per_pixel(db, 2000).max(), 30)
        self.assertEqual(len(S.per_pixel(np.zeros(500), 2000)), 2000)

    def test_main_spectrum_keeps_narrow_signals(self):
        import rx_band
        rb = rx_band.RxBandWidget(self.m)
        rb.set_view("70cm", 430.0, 440.0)
        for f in np.arange(433.2, 436.8, 0.0373):         # one FFT bin wide, points of the view 5 kHz apart
            rb.live = None
            rb.set_live(435.0, 3.84e6, band(f, 435.0))
            db, _ = rb.trace_fresh()
            self.assertLess(abs(rb.freqs[int(np.nanargmax(db))] - f), 0.0051)

    def test_paints(self):
        for alone in (False, True):
            self.b.alone = alone
            self.b.clear()
            self.b.grab()                                 # no data yet
            self.b.set_band(435.0, 3.84e6, band(435, 435.0), "PLUTO")
            self.b.set_sdr_marks([{"kind": "rx", "dial": 435.0}])
            self.b.set_cursor(434.0)
            self.assertFalse(self.b.grab().isNull())


if __name__ == "__main__":
    unittest.main()
