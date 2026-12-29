"""v0.56.0: noise reduction of the received audio (denoise.py)."""
import unittest

import numpy as np

import denoise

FS = 12000


def speechlike(seconds=6.0, seed=5):
    """Bursts of a few harmonics (voiced sounds) with pauses: 0.4 s on, 0.3 s off."""
    t = np.arange(int(seconds * FS)) / FS
    x = np.zeros_like(t)
    rng = np.random.default_rng(seed)
    start = 0.0
    while start < seconds:
        f0 = rng.uniform(110, 220)
        m = (t >= start) & (t < start + 0.4)
        env = np.sin(np.pi * (t[m] - start) / 0.4)
        x[m] = env * sum(np.sin(2 * np.pi * k * f0 * t[m]) / k for k in range(1, 9))
        start += 0.7
    return x / np.max(np.abs(x)) * 0.5, t


def run_blocks(nr, x, n=600):
    return np.concatenate([nr.run(x[i:i + n]) for i in range(0, len(x), n)])


class DenoiseTests(unittest.TestCase):
    def test_off_is_transparent(self):
        x = np.random.default_rng(1).normal(0, .1, 5000)
        y = denoise.NoiseReducer(FS, 0).run(x)
        self.assertTrue(np.allclose(y, x, atol=1e-6))

    def test_clean_signal_is_kept(self):
        """No noise: after the learning frames the output is the input delayed by N - HOP."""
        x, _ = speechlike(3)
        y = run_blocks(denoise.NoiseReducer(FS, 2), x)
        d = denoise.N - denoise.HOP
        a, b = x[FS:len(y) - d], y[FS + d:len(y)]
        err = np.sqrt(np.mean((a[:len(b)] - b[:len(a)]) ** 2)) / np.sqrt(np.mean(a ** 2))
        self.assertLess(err, 0.35)

    def test_noise_goes_down_and_speech_stays(self):
        x, t = speechlike(8)
        noise = np.random.default_rng(2).normal(0, 0.12, len(x))
        y_in = x + noise
        res = {}
        for level in (1, 2, 3):
            y = run_blocks(denoise.NoiseReducer(FS, level), y_in)
            d = denoise.N - denoise.HOP
            y = y[d:]
            ref, nn = x[:len(y)], noise[:len(y)]
            sel = slice(2 * FS, len(y))                     # after the noise has been learnt
            pauses = np.abs(ref[sel]) < 1e-9
            out_noise = np.sqrt(np.mean(y[sel][pauses] ** 2))
            in_noise = np.sqrt(np.mean(nn[sel][pauses] ** 2))
            snr_in = 10 * np.log10(np.mean(ref[sel] ** 2) / np.mean(nn[sel] ** 2))
            snr_out = 10 * np.log10(np.mean(ref[sel] ** 2) / np.mean((y[sel] - ref[sel]) ** 2))
            res[level] = (20 * np.log10(in_noise / out_noise), snr_out - snr_in)
        print("noise reduction in the pauses / SNR gain (dB):", {k: tuple(round(v, 1) for v in r) for k, r in res.items()})
        self.assertGreater(res[1][0], 6)
        self.assertGreater(res[3][0], res[1][0])
        self.assertGreater(res[2][1], 3)


if __name__ == "__main__":
    unittest.main()
