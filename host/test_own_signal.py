"""v0.69.0: monitor of my own signal on synthetic spectra of the QO-100 and of linear transponders."""
import unittest

import numpy as np

import own_signal as O

LIN = ("TRANSPONDER", 145.935, 145.995, 435.610, 435.670, "SSB", "SSB", 1, 0, "inverting")
FM = ("TRANSPONDER", 145.850, 145.850, 436.795, 436.795, "FM", "FM", 0, 0, "repeater")


def spectrum(rng, centre, span, n, signals, averages=8):
    """dB spectrum: noise density 1; signals = [(low MHz, high MHz, power over the noise of 1 Hz)]"""
    f = centre + (np.arange(n) - n / 2) * span / n / 1e6
    lin = np.ones(n)
    for lo, hi, p in signals:
        sel = (f >= lo) & (f <= hi)
        if not sel.any():
            sel = np.arange(n) == np.argmin(np.abs(f - (lo + hi) / 2))
        lin[sel] += p / (sel.sum() * span / n)
    return 10 * np.log10(lin * rng.gamma(averages, 1 / averages, n))


class OwnSignalTest(unittest.TestCase):
    BEACON = (10489.749, 10489.751, 2e5)

    def run_nb(self, mine, other=(), side="USB", dial=2400.300, tone=None, secs=6.0, seed=1, err=0.0):
        rng, o, t = np.random.default_rng(seed), O.OwnSignal(), 1000.0
        ch = O.channel(dial, side)
        for k in range(int((4 + secs) * 4)):
            on = k >= 16
            sig = [self.BEACON, *other]
            if on and k >= 17 and mine:
                a, b = (ch if side != "CW" else (dial + O.QO100_SHIFT + err / 1e6,) * 2)
                talk = 1.0 if side == "CW" or k % 3 else 0.02                          # voice: comes and goes
                sig.append((a, b, mine * talk))
            o.feed(10489.75, 960e3, spectrum(rng, 10489.75, 960e3, 6552, sig), ch, on, t + k / 4,
                   tone_mhz=dial + O.QO100_SHIFT if side == "CW" else None)
        return o

    def test_level_against_the_beacon(self):
        for mine, want, verdict in ((2e4, -10, "ok"), (2e5 * 0.75, -1.2, "near"), (6e5, 4.8, "over")):
            o = self.run_nb(mine)
            self.assertEqual(o.state, O.HEARD)
            self.assertAlmostEqual(o.rel_db, want, delta=1.0)
            self.assertEqual(o.verdict(), verdict)

    def test_not_heard_and_busy(self):
        for seed in range(12):                                            # noise alone is never "heard"
            self.assertEqual(self.run_nb(0, seed=seed).state, O.MISSING)
        ch = O.channel(2400.300, "USB")
        o = self.run_nb(0, other=[(ch[0], ch[1], 5e4)])
        self.assertEqual(o.state, O.BUSY)
        self.assertEqual(o.verdict(), "")

    def test_cw_error(self):
        o = self.run_nb(3e4, side="CW", err=230.0)
        self.assertEqual(o.state, O.HEARD)
        self.assertAlmostEqual(o.err_hz, 230, delta=40)

    def test_out_of_the_received_band(self):
        rng, o = np.random.default_rng(1), O.OwnSignal()
        db = spectrum(rng, 10489.6, 100e3, 1000, [])
        self.assertEqual(o.feed(10489.6, 100e3, db, O.channel(2400.450, "USB"), True), O.NONE)

    def test_wb_density(self):
        for level, verdict in ((2.0, "ok"), (20.0, "over")):
            rng, o = np.random.default_rng(3), O.OwnSignal()
            ch = O.channel(2406.75, "", sr=333e3)
            for k in range(30):
                sig = [(10490.85, 10492.15, 10 * 1.3e6)] + ([(10494.25 + 1.8335, 10494.25 + 2.1665, level * 333e3)] if k > 12 else [])
                o.feed(10495.0, 10e6, spectrum(rng, 10495.0, 10e6, 2000, sig), ch, k > 11, 50 + k * 0.5, wide=True)
            self.assertEqual((o.state, o.verdict(True)), (O.HEARD, verdict))

    def test_transponders(self):
        self.assertAlmostEqual(O.downlink(2400.25), 10489.75)
        self.assertIsNone(O.downlink(432.2))
        self.assertAlmostEqual(O.downlink(145.940, LIN), 435.665)
        lo, hi = O.channel(145.950, "LSB", LIN)                           # inverting: LSB up = USB down
        self.assertAlmostEqual((lo - 435.655) * 1e6, 300, delta=1)
        self.assertAlmostEqual((hi - 435.655) * 1e6, 2700, delta=1)
        self.assertIsNone(O.downlink(146.2, LIN))
        d = O.downlink(145.940, LIN, 5.0)                                 # going away at 5 km/s
        k = 1 - 5.0 / O.C_KMS
        self.assertAlmostEqual(d, (435.670 - (145.940 * k - 145.935)) * k, places=9)
        lo, hi = O.channel(145.850, "FM", FM)
        self.assertAlmostEqual((lo + hi) / 2, 436.795)
        self.assertAlmostEqual((hi - lo) * 1e3, 12.0, places=6)


if __name__ == "__main__":
    unittest.main()
