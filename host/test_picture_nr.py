import unittest

import numpy as np

import picture_nr as P


def scene(h=200, w=240):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (40, 80, 160)
    img[40:160, 30:120] = (220, 200, 40)
    img[90:100, 130:230] = (255, 255, 255)
    return img


class PictureNrTests(unittest.TestCase):
    def test_clean_picture_untouched_in_auto(self):
        img = scene()
        out, lv, s = P.clean(img, -1)
        self.assertEqual(lv, 0)
        self.assertTrue(np.array_equal(out, img))

    def test_noise_measured_and_reduced(self):
        img = scene()
        rng = np.random.default_rng(1)
        for sig, want in ((15, 2), (30, 3)):
            noisy = np.clip(img + rng.normal(0, sig, img.shape), 0, 255).astype(np.uint8)
            out, lv, s = P.clean(noisy, -1)
            self.assertEqual(lv, want, s)
            e0 = np.sqrt(np.mean((noisy.astype(float) - img) ** 2))
            e1 = np.sqrt(np.mean((out.astype(float) - img) ** 2))
            self.assertLess(e1, e0 * 0.7)

    def test_edges_stay(self):
        img = scene()
        noisy = np.clip(img + np.random.default_rng(2).normal(0, 15, img.shape), 0, 255).astype(np.uint8)
        out, _lv, _s = P.clean(noisy, 3)
        self.assertGreater(abs(int(out[100, 33, 0]) - int(out[100, 26, 0])), 120)

    def test_rows_not_received_stay_black(self):
        img = scene()
        img[120:] = 0
        noisy = img.copy()
        noisy[:120] = np.clip(img[:120] + np.random.default_rng(3).normal(0, 20, img[:120].shape), 0, 255)
        out, lv, _s = P.clean(noisy, 2)
        self.assertEqual(lv, 2)
        self.assertEqual(int(out[125:].max()), 0)


    def test_chain_mask_and_colour(self):
        """v0.61.0: NR + MASK + COLOUR: edges sharper, contrast and colour stronger, off = NR alone."""
        img = scene()
        weak = np.clip(img * 0.6 + 40 + np.random.default_rng(4).normal(0, 8, img.shape), 0, 255).astype(np.uint8)
        nr, lv, s = P.process(weak, -1, 0, 0)
        ref, lv2, _ = P.clean(weak, -1)
        self.assertTrue(np.array_equal(nr, ref))
        mk, _, _ = P.process(weak, -1, 2, 0)
        edge = lambda a: float(np.abs(np.diff(P.to_ycc(a)[0][:, 20:40], axis=1)).max())
        self.assertGreater(edge(mk), edge(nr) * 1.3)
        co, _, _ = P.process(weak, -1, 0, 3)
        rng = lambda a: float(np.ptp(np.percentile(P.to_ycc(a)[0], [1, 99])))
        sat = lambda a: float(np.hypot(*P.to_ycc(a)[1:]).mean())
        self.assertGreater(rng(co), rng(nr) * 1.4)
        self.assertGreater(sat(co), sat(nr) * 1.2)

    def test_chain_keeps_black_rows(self):
        img = scene()
        img[120:] = 0
        out, _lv, _s = P.process(img, 1, 3, 3)
        self.assertEqual(int(out[125:].max()), 0)


if __name__ == "__main__":
    unittest.main()
