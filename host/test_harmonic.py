"""v0.56.0: 3 cm on the 3rd harmonic: the cube of the pre-distorted samples is the wanted signal."""
import unittest

import numpy as np

import harmonic as H


def qpsk_rrc(n_sym=4000, sps=4, seed=3):
    rng = np.random.default_rng(seed)
    sym = (rng.integers(0, 2, n_sym) * 2 - 1 + 1j * (rng.integers(0, 2, n_sym) * 2 - 1)) / np.sqrt(2)
    up = np.zeros(n_sym * sps, complex)
    up[::sps] = sym
    t = np.arange(-8 * sps, 8 * sps + 1) / sps
    b = 0.35
    with np.errstate(divide="ignore", invalid="ignore"):
        h = (np.sin(np.pi * t * (1 - b)) + 4 * b * t * np.cos(np.pi * t * (1 + b))) / (np.pi * t * (1 - (4 * b * t) ** 2))
    h[np.isclose(t, 0)] = 1 - b + 4 * b / np.pi
    k = np.isclose(np.abs(t), 1 / (4 * b))
    h[k] = b / np.sqrt(2) * ((1 + 2 / np.pi) * np.sin(np.pi / (4 * b)) + (1 - 2 / np.pi) * np.cos(np.pi / (4 * b)))
    x = np.convolve(up, h, mode="same")
    return x / np.max(np.abs(x)) * 0.8


class HarmonicTests(unittest.TestCase):
    def test_factor(self):
        H.CFG["mode"] = "harmonic3"
        self.assertEqual(H.factor(10368.2), 3)
        self.assertEqual(H.factor(5760.0), 1)
        H.CFG["mode"] = "fundamental"
        self.assertEqual(H.factor(10368.2), 1)
        H.CFG["mode"] = "harmonic3"

    def test_cube_of_root_is_the_signal_across_blocks(self):
        x = qpsk_rrc()
        r = H.Root(3)
        y = np.concatenate([r.run(b) for b in np.array_split(x, 37)])   # many blocks: phase must stay continuous
        z = H.power(y, 3)
        err = np.max(np.abs(z - x))
        self.assertLess(err, 1e-5)
        self.assertLessEqual(np.max(np.abs(y)), 1.0 + 1e-6)

    def test_plain_harmonic_would_be_wrong(self):
        x = qpsk_rrc()
        self.assertGreater(np.mean(np.abs(H.power(x, 3) / np.abs(x).clip(1e-9) ** 2 - x)), 0.1)

    def test_tone_offset_divided(self):
        n = 24000
        tone = np.exp(2j * np.pi * 300e3 * np.arange(n) / 2.4e6).astype(np.complex64)
        y = H.Root(3).run(tone)
        f = np.fft.fftfreq(n, 1 / 2.4e6)[np.argmax(np.abs(np.fft.fft(y)))]
        self.assertAlmostEqual(f, 100e3, delta=200)

    def test_pluto_file_path(self):
        import os
        import tempfile
        import pluto
        path = os.path.join(tempfile.mkdtemp(), "iq.cf32")
        tx = pluto.PlutoTx(10368.2e6 / 3, 2.4e6, -20.0, "file:" + path)
        tx.root = H.Root(3)
        x = qpsk_rrc(n_sym=40000).astype(np.complex64)          # > 2 blocks of 65536
        for b in np.array_split(x, 9):
            tx.write(b)
        tx.close()
        y = np.fromfile(path, np.complex64)
        z = H.power(y, 3)
        self.assertLess(np.max(np.abs(z - x[:len(z)])), 1e-4)


if __name__ == "__main__":
    unittest.main()
