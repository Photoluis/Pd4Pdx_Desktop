"""v0.65.0: frequency correction of the SDRs. Simulated devices with a known crystal error; no hardware, no RF."""
import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np

import freq_cal as F
import pluto


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = os.environ.get("PD4PDX_FREQ_CAL")
        os.environ["PD4PDX_FREQ_CAL"] = os.path.join(self.dir, "a", "c.json")

    def tearDown(self):
        os.environ.pop("PD4PDX_FREQ_CAL")
        if self.old is not None:
            os.environ["PD4PDX_FREQ_CAL"] = self.old


class Air:
    """One transmitter and one receiver, each with its crystal error (ppm)."""
    def __init__(self, tx_ppm=0.0, rx_ppm=0.0, level=0.05, rx_key="rtl", tx_key=""):
        self.tx_ppm, self.rx_ppm, self.level, self.on, self.closed = tx_ppm, rx_ppm, level, None, 0
        self.rx_key, self.tx_key, self.rng = rx_key, tx_key, np.random.default_rng(1)

    def make_tx(self, f, rate, level):
        air = self

        class Tx:
            def write(s, x):
                air.on = F.hw(f, F.ppm(air.tx_key)) * (1 + air.tx_ppm * 1e-6) + 100e3
                time.sleep(0.02)

            def close(s):
                air.on = None
                air.closed += 1
        return Tx()

    def open_rx(self, kind, f, store):
        air = self

        class Rx:
            rate, pos = 2.4e6, 0

            def read(s, n):
                assert n <= 2 * s.rate, "longer than the buffer of a real receiver"
                x = 0.003 * (air.rng.standard_normal(n) + 1j * air.rng.standard_normal(n))
                lo = F.hw(f, F.ppm(air.rx_key)) * (1 + air.rx_ppm * 1e-6)
                k = s.pos + np.arange(n)
                x += 0.02 * np.exp(2j * np.pi * 211e3 / s.rate * k)       # a line of the receiver, always there
                if air.on is not None:
                    x += air.level * np.exp(2j * np.pi * ((air.on - lo) / s.rate * k % 1))
                s.pos += n
                return x.astype(np.complex64)

            def close(s):
                pass
        return Rx()


class TestStore(Tmp):
    def test_kept_and_removed(self):
        self.assertEqual(F.ppm("rtl"), 0)
        F.save("rtl", 12.3456, "x", "RTL")
        F._cache = (None, {})                              # as after a restart of the program
        self.assertAlmostEqual(F.ppm("rtl"), 12.3456)
        self.assertAlmostEqual(F.rtl(740e6), 740e6 / (1 + 12.3456e-6))
        F.save("rtl", None)
        self.assertEqual(F.load(), {})

    def test_bad_values(self):
        for v in (1000, float("nan")):
            with self.assertRaises(ValueError):
                F.save("rtl", v)
        os.makedirs(os.path.dirname(F.path()), exist_ok=True)
        for t in ("", "[1]", '{"rtl": 3}', '{"rtl": {"ppm": "x"}}', '{"rtl": {"ppm": 9999}}'):
            with open(F.path(), "w") as f:
                f.write(t)
            F._cache = (None, {})
            self.assertEqual(F.ppm("rtl"), 0, t)

    def test_pluto_by_serial(self):
        class Attr:
            value = "0"

        class Ctx:
            attrs = {"hw_serial": "abc"}
        F.save(F.ad_key("abc"), -2.3)
        self.assertAlmostEqual(F.ctx_ppm(Ctx()), -2.3)
        self.assertEqual(F.ctx_ppm(None), 0)
        rx = pluto.PlutoRx.__new__(pluto.PlutoRx)          # tune(): the frequency written, and no "changed by another"
        import threading
        lo = type("C", (), {"attrs": {"frequency": Attr()}})()
        rx.ctx, rx.lo, rx.lock, rx.hw_rate = Ctx(), lo, threading.Lock(), 2.4e6
        rx.rx_ch = type("C", (), {"attrs": {"sampling_frequency": type("A", (), {"value": "2400000"})()}})()
        rx.tune(2306.9e6)
        self.assertAlmostEqual(float(lo.attrs["frequency"].value), 2306.9e6 / (1 - 2.3e-6), delta=1)
        self.assertEqual(rx.freq_hz, 2306900000)
        self.assertIsNone(rx.foreign_rx())


class TestPair(Tmp):
    def measure(self, air, f=2306.9):
        j = F.PairTest("rtl", f, -50, "", None, open_rx=air.open_rx, make_tx=air.make_tx)
        j.run()
        self.assertIsNone(air.on)                          # never left on air
        self.assertEqual(air.closed, 1)
        return j

    def test_measure_correct_and_verify(self):
        """Receiver 2.3 ppm fast (the case of the user, 5.3 kHz at 2306.9 MHz): measured, corrected, zero after."""
        air = Air(tx_ppm=1.0, rx_ppm=3.3)
        j = self.measure(air)
        self.assertAlmostEqual(j.result["ppm"], 2.3, delta=0.01)
        self.assertAlmostEqual(j.result["err_hz"], -5306, delta=25)
        F.save("rtl", F.ppm("rtl") + j.result["ppm"])
        air.closed = 0
        self.assertLess(abs(self.measure(air).result["err_hz"]), 10)

    def test_correct_the_transmitter(self):
        air = Air(tx_ppm=-4.0, rx_ppm=0.5, tx_key="t")
        j = self.measure(air)
        F.save("t", F.ppm("t") - j.result["ppm"])
        air.closed = 0
        self.assertLess(abs(self.measure(air).result["err_hz"]), 10)

    def test_no_signal_and_too_strong(self):
        self.assertEqual(self.measure(Air(level=0.0)).error, "none")
        self.assertEqual(self.measure(Air(level=1.2)).error, "strong")

    def test_old_samples_of_the_rtl(self):
        """30/12: the RTL queues up to 2-4 s; while the Pluto was starting (no reads) the queue filled with samples
        without the carrier and they were measured: 'Carrier not received'."""
        on = []

        class Rx:
            rate = 2.4e6

            def __init__(s):
                s.t0, s.pos = time.monotonic(), 0

            def read(s, n):
                while (time.monotonic() - s.t0) * s.rate < s.pos + n:
                    time.sleep(0.005)
                t = s.t0 + s.pos / s.rate                  # when these samples were in the air
                k, s.pos = s.pos + np.arange(n), s.pos + n
                x = 0.02 * noise[:n]
                if on and t >= on[0]:
                    x = x + 0.05 * np.exp(2j * np.pi * ((300e3 + 2000) / s.rate * k % 1))
                return x.astype(np.complex64)

            def close(s):
                pass

        class Tx:
            def write(s, x):
                time.sleep(len(x) / 2.4e6)

            def close(s):
                pass

        def make_tx(*a):
            time.sleep(1.8)                                # context and calibrations of a real Pluto
            on.append(time.monotonic() + 0.3)              # its buffers
            return Tx()
        g = np.random.default_rng(1)
        noise = g.standard_normal(700000) + 1j * g.standard_normal(700000)
        j = F.PairTest("rtl", 433.9, -50, "", None, open_rx=lambda *a: Rx(), make_tx=make_tx)
        j.run()
        self.assertEqual(j.error, "")
        self.assertAlmostEqual(j.result["err_hz"], 2000, delta=3)

    def test_gain_of_the_test(self):
        class S:
            def __init__(s, g): s.g = g
            def value(s, k, d=None): return s.g if k == "rtl_gain" else d
        self.assertEqual([F.test_gain(S(g)) for g in ("10", "42", "auto")], [30.0, 42.0, None])

    def test_transmitter_error(self):
        air = Air()

        def bad(*a):
            raise IOError("Pluto gone")
        j = F.PairTest("rtl", 433.9, -50, "", None, open_rx=air.open_rx, make_tx=bad)
        j.run()
        self.assertEqual((j.error, j.detail), ("device", "Pluto gone"))


def transponder(err_mhz, missing=(), lo=9750.0, ppm=0.0, seed=3, ssb=True):
    """open_rx of a receiver behind an LNB: the shown error is err_mhz (LNB) and ppm (receiver)."""
    opened = []

    def open_rx(kind, f_if, store):
        rng = np.random.default_rng(seed)

        opened.append(f_if)

        class Rx:
            rate = 2.4e6

            def tune(s, f):
                s.f_if = f

            def read(s, n):
                assert n <= 2 * s.rate, "longer than the buffer of a real receiver"
                real = F.hw(s.f_if, F.ppm("rtl")) * (1 + ppm * 1e-6)
                k = np.arange(n) / s.rate
                x = 0.02 * (rng.standard_normal(n) + 1j * rng.standard_normal(n)) + 0.05
                for b, a, bw in ((F.NB[0], .004, 0), (F.NB[1], .0055, 400), (F.NB[2], .004, 0)) + \
                        (((10489.68, .012, 2400), (10489.9, .008, 2400)) if ssb else ()):
                    if b in missing:
                        continue
                    off = (b + err_mhz - lo) * 1e6 - real
                    if abs(off) > 1.15e6:
                        continue
                    if bw:
                        m = int(n * bw / s.rate) + 2
                        env = np.repeat(np.sign(rng.standard_normal(m)), int(np.ceil(n / m)))[:n]
                    else:
                        env = 1
                    x += a * env * np.exp(2j * np.pi * off * k)
                return x.astype(np.complex64)

            def close(s):
                pass
        rx = Rx()
        rx.f_if = f_if
        return rx
    open_rx.opened = opened
    return open_rx


class TestBeacon(Tmp):
    def run_it(self, *a, **k):
        j = F.BeaconTest("rtl", 9750.0, None, open_rx=transponder(*a, **k))
        j.run()
        return j

    def test_errors_also_out_of_the_screen(self):
        for err in (0.0075, 0.31, -0.62, 1.4):
            j = self.run_it(err)
            self.assertIsNotNone(j.result, (err, j.error, j.detail))
            self.assertAlmostEqual(j.result["err_mhz"], err, delta=0.0002)

    def test_receiver_error(self):
        j = self.run_it(0.0, ppm=-35.0)                    # an RTL 35 ppm slow: the beacon 26 kHz to the right
        self.assertAlmostEqual(j.result["err_mhz"], 739.75 * 35e-6, delta=0.0002)
        self.assertAlmostEqual(j.result["ppm"], -35, delta=0.3)
        F.save("rtl", j.result["ppm"])
        self.assertLess(abs(self.run_it(0.0, ppm=-35.0).result["err_mhz"]), 0.0002)

    def test_nothing(self):
        j = self.run_it(0, missing=F.NB)
        self.assertEqual(j.error, "nobeacon")
        self.assertEqual(len(j.open_rx.opened), 1)         # four tunings, the device opened once
        self.assertEqual(self.run_it(0, missing=F.NB[1:]).error, "nobeacon")


if __name__ == "__main__":
    unittest.main()
