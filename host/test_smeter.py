"""v0.56.3: S-meter floor measured beside the passband: a continuous signal keeps its S/N (before: S0 after ~20 s)."""
import unittest
import numpy as np
import sdr_audio


def run(mode, tone_hz, snr_db, seconds, extra=None):
    rate = 240000.0
    d = sdr_audio.Demod(rate, mode)
    rng = np.random.default_rng(3)
    blk = int(rate * 0.1)
    noise_per_hz = 1.0 / rate                     # unit noise power over the whole rate
    width = d.passband()[1]
    sig_amp = np.sqrt(noise_per_hz * width * 10 ** (snr_db / 10)) if snr_db is not None else 0.0
    out, t0 = [], 0
    for i in range(int(seconds / 0.1)):
        t = (t0 + np.arange(blk)) / rate
        t0 += blk
        x = (rng.normal(0, np.sqrt(.5), blk) + 1j * rng.normal(0, np.sqrt(.5), blk)).astype(np.complex64)
        x += np.complex64(sig_amp) * np.exp(2j * np.pi * tone_hz * t).astype(np.complex64)
        if extra:
            x += np.complex64(extra[1]) * np.exp(2j * np.pi * extra[0] * t).astype(np.complex64)
        d.audio(d.baseband(x))
        out.append(d.snr_db)
    return np.array(out)


class SMeterTests(unittest.TestCase):
    def test_continuous_carrier_keeps_its_snr(self):
        s = run("USB", 1700.0, 20.0, 40.0)
        self.assertGreater(s[-50:].min(), 16.0)          # after 35-40 s still ~20 dB
        self.assertLess(abs(np.median(s[-100:]) - 20.0), 3.0)

    def test_noise_reads_zero(self):
        s = run("USB", 1700.0, None, 10.0)
        self.assertLess(np.median(s[-50:]), 2.5)

    def test_station_beside_is_not_the_floor(self):
        s = run("USB", 1700.0, 15.0, 15.0, extra=(9000.0, 0.05))
        self.assertLess(abs(np.median(s[-50:]) - 15.0), 3.0)

    def test_fm_and_am(self):
        for mode in ("FM", "AM"):
            d = sdr_audio.Demod(240000.0, mode)
            if mode == "FM":
                d.set_filter(12500, "FM")
            self.assertIsNotNone(d.passband()[0])


if __name__ == "__main__":
    unittest.main()
