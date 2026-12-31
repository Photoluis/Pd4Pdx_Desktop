"""v0.76.0: LO / IF of transverters, upconverters and downconverters. Nothing is opened, no RF."""
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

import band_views as B
import converters as C
import harmonic
import sdr_tx


def conv(name, lo, low, high, sides="txrx", on=True):
    c = C.from_plan((name, sides, lo, low, high))
    c["on"] = on
    return c


TR13 = conv("13", 1888.0, 430.0, 440.0)
UP = conv("QO", 1968.0, 432.0, 442.0, "tx")


class Converters(unittest.TestCase):
    def setUp(self):
        self.addCleanup(C.apply, [])
        C.apply([])

    def test_without_converters_nothing_changes(self):
        for f in (144.3, 1296.2, 2320.2, 2400.2, 5760.1, 10368.2):
            self.assertEqual(C.tx_plan(f), (0.0, harmonic.factor(f)))
            self.assertEqual(C.rx_lo(f, 7.0), 7.0)

    def test_frequencies(self):
        self.assertEqual(C.apply([TR13, UP]), ["13", "QO"])
        self.assertEqual((C.tx_lo(2320.2), C.rx_lo(2320.2)), (1888.0, 1888.0))
        self.assertEqual((C.tx_lo(2400.2), C.rx_lo(2400.2)), (1968.0, 0.0))
        self.assertEqual(C.rx_lo(10489.75, 9750.0), 9750.0)              # the LNB stays
        self.assertEqual(C.tx_lo(1296.2), 0.0)                           # other bands direct

    def test_never_direct_in_a_band_with_a_converter(self):
        C.apply([TR13])
        for f in (2300.0, 2317.99, 2328.01, 2372.0, 2400.2):
            with self.assertRaises(ValueError):
                C.tx_plan(f)
        with self.assertRaises(ValueError):
            C.tx_lo(2318.1, 0.25)                                        # the edge of a DATV signal
        self.assertEqual(C.rx_lo(2372.0), 0.0)

    def test_3cm_converter_wins_over_the_harmonic_and_the_lnb(self):
        C.apply([conv("3", 10224.0, 144.0, 146.0)])
        self.assertEqual(C.tx_plan(10368.2), (10224.0, 1))
        self.assertEqual(C.rx_lo(10368.2, 9750.0), 10224.0)

    def test_problems(self):
        bad = [conv("a", 0.0, 144.0, 146.0), conv("b", 1888.0, 440.0, 430.0), conv("c", 700.0, 144.0, 146.0)]
        for c in bad + [{"name": "d", "on": True, "tx": None, "rx": None}]:
            self.assertTrue(C.problem([c], 0), c["name"])
        self.assertEqual(C.apply(bad), [])
        two = [TR13, conv("again", 1886.0, 430.0, 440.0)]
        self.assertTrue(C.problem(two, 1))
        self.assertEqual(C.clean([{"tx": {"lo": "x"}}, 3, None])[0]["tx"], None)
        for p in C.PLANS:
            self.assertEqual(C.problem([C.from_plan(p)], 0), "", p[0])

    def test_band_lamps(self):
        C.apply([TR13])
        self.assertEqual(B.band_access("13cm", "rtl", "pluto"), (True, True))    # the RTL at 430 MHz
        self.assertEqual(B.band_access("13cm", "rtl", "esp32c3"), (True, True))  # the ESP32 makes the band itself
        C.apply([])
        self.assertEqual(B.band_access("13cm", "rtl", "pluto"), (False, True))
        C.apply([conv("low", 2272.0, 28.0, 30.0)])
        self.assertEqual(B.band_access("13cm", "sdrplay", "pluto"), (True, False))   # IF 28 MHz: not the Pluto

    def test_narrow_senders(self):
        opened = []

        class Tx:
            block, file = 1024, None

            def write(self, x): pass
            def foreign_change(self): return None
            def close(self): pass
        C.apply([TR13])
        for dial in (2320.2, 2350.0):
            s = sdr_tx.PlutoSender(sdr_tx.ToneIq(np.full(20, 1e3), 12000), dial, -80, "none", log=lambda *_: None,
                                   open_tx=lambda f, r, g: opened.append(f) or Tx())
            s.run()
        self.assertEqual([round(f) for f in opened], [round(432.2e6 - sdr_tx.LO_OFFSET)])
        self.assertIn("not transmitted", s.error)
        import hackrf
        h = hackrf.HackrfSender(sdr_tx.ToneIq(np.full(20, 1e3), 12000), 2350.0, 0, log=lambda *_: None)
        with mock.patch.object(hackrf.subprocess, "Popen", side_effect=AssertionError("opened")):
            h.run()
        self.assertIn("not transmitted", h.error)

    def test_datv_process(self):
        import pluto
        import tx_dvbs
        a = tx_dvbs.parse_args(["--pluto", "file:x", "--freq", "2320", "--if-lo", "1888", "--dvbs2"]) \
            if hasattr(tx_dvbs, "parse_args") else None
        if a is not None:
            self.assertEqual(a.if_lo, 1888.0)
        got = []

        def stop(f, r, g):
            got.append(f)
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            pluto.transmit(None, None, "qpsk", "1/2", 333000, 2320.2, -80, "x", make_tx=stop, if_lo=1888.0, log=lambda *_: None)
        self.assertAlmostEqual(got[0], 432.2e6, delta=1)

    def test_receiver(self):
        import rx_iq
        import sdr_audio
        C.apply([TR13])
        with mock.patch.object(rx_iq, "RtlSource", side_effect=lambda f, *a: f):
            f, centre = sdr_audio.open_receiver("rtl", 2320.2, None, 0.0)
        self.assertAlmostEqual(f / 1e6 + 1888.0, centre, places=6)

    def test_spectrum_only_inside_the_range(self):
        import rx_band
        s = rx_band.PanoramaSweep(1888.0, low=2300.0, high=2450.0).only(2318.0, 2328.0)
        self.assertTrue(all(2317 < c < 2329 for c in s.centers))
        rng = np.random.default_rng(1)
        parts = [(np.linspace(c - 1.2, c + 1.2, 2048), rng.normal(-60, 1, 2048) + 20 * (c > 2326), c) for c in s.centers]
        out = s.stitch(parts)
        away = out[(s.freqs < 2316) | (s.freqs > 2330)]
        self.assertTrue(np.isfinite(out).all())
        self.assertLess(np.abs(away).max(), 1e-6)                        # flat at the floor, no invented signal

    def test_hackrf_centre(self):
        import rx_band
        self.assertEqual(rx_band.HackrfWide(9750.0).center, 10495.0)
        self.assertEqual(rx_band.HackrfWide(0.0, low=1240.0, high=1300.0).center, 1270.0)
        self.assertEqual(rx_band.HackrfWide(1888.0, low=2300.0, high=2450.0).only(2318.0, 2328.0).center, 2323.0)

    def test_station_file(self):
        import station_ctl
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "station.json")
            station_ctl.save(p, {"converters": [TR13, UP]})
            self.assertEqual(station_ctl.load(p)["converters"], [TR13, UP])
            self.assertEqual(station_ctl.load(p)["setups"], {})


if __name__ == "__main__":
    unittest.main()
