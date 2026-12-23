"""RX-1: I/Q analysis (spectrum, S/N, IQ RAW) on the simulated source, IF of a QO-100 LNB, RTL rates."""
import unittest

import numpy as np

import rx_iq


class RxIqTests(unittest.TestCase):
    def test_if_frequency_of_qo100_lnb(self):
        self.assertAlmostEqual(rx_iq.if_frequency(10497.75, 9750.0), 747.75)
        self.assertEqual(rx_iq.if_frequency(2403.75, 0), 2403.75)

    def test_rtl_rate_has_two_samples_per_symbol(self):
        for sr in (66000, 125000, 250000, 333000, 500000, 1000000, 1500000):
            self.assertGreaterEqual(rx_iq.rtl_rate(sr) / sr, 1.6)          # 1500 kS: 1.6 samples/symbol
            self.assertLessEqual(rx_iq.rtl_rate(sr), 2.4e6)

    def test_simulated_qpsk_spectrum_and_snr(self):
        src = rx_iq.SimSource(sr=250000, sps=4, snr_db=15.0, offset_hz=0)
        src.read = src.read.__func__.__get__(src)            # real-time sleep is short (0.1 s)
        x = src.read(rx_iq.FFT_N * 64)
        avg, db, pts, level, snr = rx_iq.analyse(x, 250000, src.rate)
        self.assertEqual(len(db), rx_iq.FFT_N)
        self.assertEqual(len(pts), 600)
        self.assertTrue(all(abs(i) <= 1.5 and abs(q) <= 1.5 for i, q in pts))
        centre, edge = np.mean(db[480:544]), np.mean(db[:64])
        self.assertGreater(centre - edge, 10)                 # the signal stands above the noise
        self.assertGreater(snr, 5)

    def test_noise_only_has_low_snr(self):
        rng = np.random.default_rng(3)
        x = (rng.normal(0, .1, rx_iq.FFT_N * 32) + 1j * rng.normal(0, .1, rx_iq.FFT_N * 32)).astype(np.complex64)
        self.assertLess(rx_iq.analyse(x, 250000, 1e6)[4], 3)


if __name__ == "__main__":
    unittest.main()
