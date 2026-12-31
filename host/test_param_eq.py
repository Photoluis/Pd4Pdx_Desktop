"""v0.57.0: parametric EQ of the received audio."""
import unittest

import numpy as np

import param_eq as PE

FS = 12000


def tone(f, n=FS):
    return (0.3 * np.sin(2 * np.pi * f * np.arange(n) / FS)).astype(np.float32)


def gain_db(eq, f):
    x = tone(f, FS * 2)
    y = np.concatenate([eq.run(x[i:i + 487]) for i in range(0, len(x), 487)])     # odd blocks
    a, b = x[FS:], y[FS:]
    return 20 * np.log10(np.sqrt(np.mean(b ** 2)) / np.sqrt(np.mean(a ** 2)))


class ParamEqTests(unittest.TestCase):
    def test_flat_is_untouched(self):
        eq = PE.ParamEq(FS, [])
        x = tone(1000)
        self.assertFalse(eq.active)
        self.assertTrue(np.array_equal(eq.run(x), x))

    def test_peak_gain_at_its_frequency(self):
        eq = PE.ParamEq(FS, [("peak", 1500, 6, 1.0)])
        self.assertAlmostEqual(gain_db(eq, 1500), 6.0, delta=0.4)
        self.assertLess(abs(gain_db(PE.ParamEq(FS, [("peak", 1500, 6, 1.0)]), 300)), 1.0)
        cut = PE.ParamEq(FS, [("peak", 800, -12, 2.0)])
        self.assertAlmostEqual(gain_db(cut, 800), -12.0, delta=0.8)

    def test_response_matches_the_biquads(self):
        bands = PE.preset_bands("ssb")
        eq = PE.ParamEq(FS, bands)
        for f in (150, 700, 1800, 3500):
            self.assertAlmostEqual(gain_db(PE.ParamEq(FS, bands), f), PE.response_db(bands, FS, [f])[0], delta=1.0)
        self.assertTrue(eq.active)

    def test_streaming_equals_one_block_and_length(self):
        eq1, eq2 = PE.ParamEq(FS, [("peak", 2000, 5, 1.2)]), PE.ParamEq(FS, [("peak", 2000, 5, 1.2)])
        x = np.random.default_rng(1).normal(0, 0.1, 5000).astype(np.float32)
        a = eq1.run(x)
        b = np.concatenate([eq2.run(x[i:i + 113]) for i in range(0, len(x), 113)])
        self.assertEqual(len(a), len(x))
        self.assertEqual(len(b), len(x))
        self.assertLess(float(np.max(np.abs(a - b))), 1e-5)

    def test_json_and_limits(self):
        eq = PE.ParamEq(FS, [("peak", 99999, 50, 99)])
        b = eq.bands[0]
        self.assertEqual((b["f"], b["g"], b["q"]), (5500.0, 15.0, 10.0))
        eq2 = PE.ParamEq.from_json(eq.to_json(), FS)
        self.assertEqual(eq2.bands, eq.bands)
        self.assertEqual(PE.ParamEq.from_json("garbage", FS).bands, [])

    def test_limiter_keeps_below_full_scale(self):
        eq = PE.ParamEq(FS, [("peak", 1000, 15, 0.7)])
        y = eq.run(np.concatenate([tone(1000) * 3] * 2))
        self.assertLessEqual(float(np.max(np.abs(y[FS:]))), 0.96)


if __name__ == "__main__":
    unittest.main()
