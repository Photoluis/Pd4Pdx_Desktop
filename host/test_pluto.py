import unittest

import numpy as np

import dvbs2
import pluto
import tx_dvbs


class PlutoTxTest(unittest.TestCase):
    TS = (b"\x47\x1f\xff\x10" + bytes(184)) * 60

    def test_qpsk_symbols_match_plframe(self):
        enc = dvbs2.Encoder("3/4", "normal", False)
        ref = dvbs2.Encoder("3/4", "normal", False)
        ref.push(self.TS)
        i, q = ref.plframe(ref.bbframe())
        sym = pluto.symbols(enc.encode(self.TS), "qpsk", "3/4")
        n = min(len(sym), len(i))
        self.assertTrue(np.allclose(sym[:n] * np.sqrt(2), i[:n] + 1j * q[:n]))

    def test_8psk_unit_circle(self):
        enc = dvbs2.Encoder("2/3", "normal", False, mod="8psk")
        sym = pluto.symbols(enc.encode(self.TS), "8psk", "2/3")
        self.assertTrue(np.allclose(np.abs(sym), 1, atol=1e-6))

    def test_shaper_then_matched_filter(self):
        import rx_iq
        sps = 3
        sym = ((2 * (np.random.default_rng(1).integers(0, 2, 400)) - 1) +
               1j * (2 * (np.random.default_rng(2).integers(0, 2, 400)) - 1)).astype(np.complex64) / np.sqrt(2)
        y = pluto.Shaper(sps).run(sym)
        self.assertEqual(len(y), 400 * sps)
        h = rx_iq.rrc_taps(sps, 10)
        z = np.convolve(y, h)                                  # RRC x RRC = raised cosine: no ISI at the symbols
        best = max(range(len(h) + 30), key=lambda d: np.abs(np.vdot(z[d::sps][50:350], sym[50:350])))
        got = z[best::sps][50:350]
        self.assertTrue(np.all(np.sign(got.real) == np.sign(sym[50:350].real)))
        self.assertTrue(np.all(np.sign(got.imag) == np.sign(sym[50:350].imag)))

    def test_tx_sps(self):
        self.assertEqual([pluto.tx_sps(s) for s in (1500000, 1000000, 333000, 125000)], [2, 3, 7, 17])
        for s in (25000, 66000, 500000, 2000000):
            self.assertGreaterEqual(s * pluto.tx_sps(s), pluto.MIN_RATE)

    def test_tx_rate_shared_with_rx(self):
        for s in (25000, 125000, 333000, 500000, 1000000, 1500000):
            self.assertEqual(pluto.tx_rate(s), pluto.rx_rate(s)[0])
        self.assertGreaterEqual(pluto.tx_rate(2000000), pluto.MIN_RATE)

    def test_frac_shaper_then_matched_filter(self):
        import rx_iq
        rng = np.random.default_rng(3)
        sym = ((2 * rng.integers(0, 2, 600) - 1) + 1j * (2 * rng.integers(0, 2, 600) - 1)).astype(np.complex64) / np.sqrt(2)
        f = pluto.FracShaper(500000, 2400000)                  # 4.8 samples per symbol, in pieces
        y = np.concatenate([f.run(c) for c in np.array_split(sym, 9)])
        self.assertLess(abs(len(y) - 600 * 4.8), 30)
        # back to 4 samples per symbol (linear interpolation is enough here), matched filter, symbol signs
        t = np.arange(0, (len(y) - 1) / 4.8, 0.25)
        y4 = np.interp(t * 4.8, np.arange(len(y)), y.real) + 1j * np.interp(t * 4.8, np.arange(len(y)), y.imag)
        z = np.convolve(y4, rx_iq.rrc_taps(4, 10))
        best = max(range(80), key=lambda d: np.abs(np.vdot(z[d::4][50:500], sym[50:500])))
        got = z[best::4][50:500]
        self.assertTrue(np.all(np.sign(got.real) == np.sign(sym[50:500].real)))
        self.assertTrue(np.all(np.sign(got.imag) == np.sign(sym[50:500].imag)))

    def test_resolve_pluto_1500k(self):
        a = tx_dvbs.build_parser().parse_args(["--dvbs2", "--baud", "1500000", "--fec", "4/5", "--freq", "2403.75",
                                               "--test", "--pluto", "file:x.iq"])
        mode = tx_dvbs.resolve_any(a)
        self.assertEqual(mode.sample_hz, 2400000)               # = the RX rate (one clock in the AD9361)
        self.assertGreater(mode.capacity, 2e6)
        with self.assertRaises(ValueError):
            tx_dvbs.resolve_transmission(tx_dvbs.build_parser().parse_args(
                ["--dvbs2", "--baud", "1500000", "--freq", "2403.75", "--test"]))



class _Attr:
    def __init__(self, v):
        self.value = str(v)


class _Ch:
    def __init__(self, **kw):
        self.attrs = {k: _Attr(v) for k, v in kw.items()}


class _Dev:
    def __init__(self, chans):
        self.chans = chans

    def find_channel(self, name, output=False):
        return self.chans[name]


class ForeignChangeTest(unittest.TestCase):
    """11/12: another receiver program on the same Pluto changes the shared clock -> the TX must stop."""

    def make(self, rate=2.4e6, dds=2.4e6, lo=2408.25e6):
        tx = pluto.PlutoTx.__new__(pluto.PlutoTx)
        tx.rate, tx.freq_hz, tx.ctx = 2.4e6, int(2408.25e6), object()
        tx.phy = _Dev({"voltage0": _Ch(sampling_frequency=rate), "altvoltage1": _Ch(frequency=lo)})
        tx.dac = _Dev({"voltage0": _Ch(sampling_frequency=dds)})
        return tx

    def test_untouched(self):
        self.assertIsNone(self.make().foreign_change())

    def test_other_rate_lo_interpolation(self):
        self.assertIn("sample rate", self.make(rate=7.68e6).foreign_change())
        self.assertIn("interpolation", self.make(dds=0.3e6).foreign_change())
        self.assertIn("TX LO", self.make(lo=2400e6).foreign_change())

    def test_file_output_never_checked(self):
        tx = self.make(rate=7.68e6)
        tx.ctx = None
        self.assertIsNone(tx.foreign_change())




class LiveLevelTest(unittest.TestCase):
    """12/12: the Level slider moves the Pluto attenuation while on air (file written by the GUI)."""

    def test_read_level_only_when_changed(self):
        import os
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "level.request")
        self.assertEqual(pluto.read_level(path, None), (None, None))
        with open(path, "w", encoding="ascii") as f:
            f.write("-12.50\n")
        db, m = pluto.read_level(path, None)
        self.assertEqual(db, -12.5)
        self.assertEqual(pluto.read_level(path, m), (None, m))

    def test_set_gain_clamped_without_device(self):
        tx = pluto.PlutoTx.__new__(pluto.PlutoTx)
        tx.ctx = None
        self.assertEqual(tx.set_gain(5), 0.0)
        self.assertEqual(tx.set_gain(-120), -89.75)


if __name__ == "__main__":
    unittest.main()
