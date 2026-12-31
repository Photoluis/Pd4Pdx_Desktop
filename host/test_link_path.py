"""v0.74.0: radio path on the ground (no network) and the wide DVB-S2 source."""
import math
import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PD4PDX_NO_MAP_TILES"] = "1"
import numpy as np
import datv_wide
import link_path as L
import source_info as S


class Path(unittest.TestCase):
    def test_sphere(self):
        km, az = L.inverse(41.0, 12.0, 45.0, 9.0)
        la, lo = L.destination(41.0, 12.0, az, km)
        self.assertAlmostEqual(float(la), 45.0, 6)
        self.assertAlmostEqual(float(lo), 9.0, 6)

    def test_flat_path(self):
        b = tuple(float(v) for v in L.destination(41.0, 12.0, 90, 20))
        p = L.profile((41.0, 12.0), b, 100, 100, 2375, None)
        self.assertEqual(p["state"], "clear")
        self.assertAlmostEqual(p["f1_mid"], 17.32 * math.sqrt(100 / (2.375 * 20)), 1)
        self.assertAlmostEqual(p["fspl"], 32.45 + 20 * math.log10(20 * 2375), 2)
        self.assertAlmostEqual(p["bulge_mid"], 5.9, 1)                 # 10 km x 10 km / (2 x 8495 km)
        far = tuple(float(v) for v in L.destination(41.0, 12.0, 90, 200))
        self.assertEqual(L.profile((41.0, 12.0), far, 10, 10, 2375, None)["state"], "blocked")
        self.assertLess(L.profile((41.0, 12.0), (41.0, 12.0), 10, 10, 2375, None)["km"], .1)

    def test_obstacle(self):
        class Hill:
            missing = 0

            def heights(self, lat, lon, z, max_tiles=0):
                h = np.zeros(len(lat))
                h[len(h) // 2] = 300
                return h
        b = tuple(float(v) for v in L.destination(41.0, 12.0, 0, 30))
        p = L.profile((41.0, 12.0), b, 50, 50, 432, Hill())
        self.assertEqual(p["state"], "blocked")
        self.assertAlmostEqual(p["worst_km"], 15, 0)
        self.assertGreater(p["knife"], 20)

    def test_landscape_without_internet(self):
        t = L.Tiles()
        img, cam = L.landscape((41.0, 12.0), (43.0, 13.0), 240, 135, t)
        self.assertEqual(img.shape, (135, 240, 3))
        beam = L.Beam(cam, 0, 0, 27, 10)
        self.assertTrue(np.isfinite(beam.outline).all() and np.isfinite(beam.ring(.5)).all())
        (ax, ay), (bx, by) = beam.foot
        self.assertTrue(0 < ax < bx < 240 and 0 < by < ay < 135)

    def test_satellite_or_ground(self):
        f = S.satellite_for
        self.assertEqual(f("iss", 145.8, 0), "ISS")
        self.assertIsNone(f("iss", 14.23, 0))
        self.assertIsNone(f("custom", 144.5, 9750.0))
        self.assertIsNone(f("custom", 10368.2, 9750.0))
        self.assertEqual(f("custom", 10489.7, 9750.0), "QO-100")
        self.assertEqual(f("custom", 10495.0, 9750.0), "QO-100")


class Wide(unittest.TestCase):
    def test_decimation(self):
        self.assertEqual(datv_wide.decim_for(10e6, 333e3), 8)
        self.assertEqual(datv_wide.decim_for(10e6, 1500e3), 4)
        self.assertEqual(datv_wide.decim_for(2.4e6, 333e3), 4)
        self.assertEqual(datv_wide.decim_for(2.4e6, 1500e3), 1)

    def test_channel_and_whole_band(self):
        class Tone:
            rate, n, closed = 10e6, 0, False

            def read(self, n):
                t = (self.n + np.arange(n)) / self.rate
                self.n += n
                return (np.exp(2j * np.pi * 100e3 * t) + np.exp(2j * np.pi * 3e6 * t)).astype(np.complex64)

            def close(self):
                self.closed = True
        t = Tone()
        w = datv_wide.wrap(t, 333e3, 2373.5)
        x = np.concatenate([w.read(100000) for _ in range(4)])[200000:]
        self.assertEqual(w.rate, 1.25e6)
        s = np.abs(np.fft.fft(x * np.hanning(len(x))))
        self.assertAlmostEqual(np.fft.fftfreq(len(x), 1 / w.rate)[int(s.argmax())], 100e3, delta=50)
        far = np.abs(np.fft.fftfreq(len(x), 1 / w.rate) - 100e3) > 2e3
        self.assertLess(20 * np.log10(s[far].max() / s.max()), -60)       # the other signal does not fold in
        c, span, db = w.wides_after(None)[-1]
        self.assertEqual(c, 2373.5)
        self.assertAlmostEqual(span / 1e6, 8.0, 1)
        span /= 1e6
        f = np.linspace(-span / 2, span / 2, len(db))
        self.assertTrue(db[np.abs(f - 3).argmin() - 5:np.abs(f - 3).argmin() + 6].max() > np.median(db) + 30)
        w.close()
        self.assertTrue(t.closed)


if __name__ == "__main__":
    unittest.main()
