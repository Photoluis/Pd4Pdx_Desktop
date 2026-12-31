"""v0.72.0: transmission of the PLUTO+, dry: a fake board records every command. No hardware, no RF."""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np

import band_views
import pluto
import pluto_plus as P
import sdr_tx


class Attr:
    def __init__(self, board, name, value):
        self.board, self.name, self.v = board, name, value

    @property
    def value(self):
        return self.v

    @value.setter
    def value(self, v):
        if self.name == self.board.fail:
            raise OSError("fake fault")
        self.v = v
        self.board.log.append((self.name, v))
        self.board.check()


class Ch:
    def __init__(self, board, prefix, **kw):
        self.attrs = {k: Attr(board, prefix + k, v) for k, v in kw.items()}
        self.enabled = False


class Board:
    """AD9361 with 2 TX: `loud` = the TX oscillator on, not at the minimum level, before our samples run."""
    def __init__(self, lo_on=False, fail=""):
        self.log, self.fail, self.pushed, self.loud, self.samples = [], "", 0, False, []
        self.tx1 = Ch(self, "tx1.", hardwaregain="-10 dB", sampling_frequency="10000000", rf_bandwidth="18000000")
        self.tx2 = Ch(self, "tx2.", hardwaregain="-10 dB", sampling_frequency="10000000")
        self.lo = Ch(self, "lo.", frequency="2450000000", powerdown="0" if lo_on else "1")
        self.dac = {n: Ch(self, n + ".", sampling_frequency="10000000") for n in ("voltage0", "voltage1")}
        self.fail = fail
        self.attrs = {}

    def on(self):
        return int(self.lo.attrs["powerdown"].v) == 0

    def level(self, ch):
        return float(str(ch.attrs["hardwaregain"].v).split()[0])

    def check(self):
        if self.on() and not self.pushed and self.level(self.tx1) > -89:
            self.loud = True

    def find_device(self, name):
        phy = {"voltage0": self.tx1, "voltage1": self.tx2, "altvoltage1": self.lo}
        chans = phy if name == "ad9361-phy" else self.dac
        return mock.Mock(find_channel=lambda n, out=False: chans.get(n))

    def set_timeout(self, t):
        pass

    def iio(self):
        board = self

        class Buffer:
            def __init__(self, dev, n, cyclic):
                assert not cyclic

            def write(self, b):
                self.b = b

            def push(self):
                board.pushed += 1
                v = np.frombuffer(self.b, np.int16)
                board.samples.append((board.level(board.tx1), int(np.abs(v).max()), v))
        return mock.Mock(Context=lambda uri: board, Buffer=Buffer)


class Store(dict):
    def value(self, k, d=None):
        return self.get(k, d)


ON = dict(plutoplus_tx="true", plutoplus_uri="ip:10.0.0.9", pluto_uri="ip:10.0.0.8")


class PlusTx(unittest.TestCase):
    def use(self, board):
        for p in (mock.patch.object(pluto, "load_iio", board.iio), mock.patch.object(P, "reachable", lambda *a: True),
                  mock.patch.object(pluto.freq_cal, "ctx_ppm", lambda c: 0.0)):
            p.start()
            self.addCleanup(p.stop)
        P._ON_AIR.clear()
        P._WIDE.clear()
        return board

    def test_off_until_the_user_switches_it_on(self):
        b = self.use(Board())
        for st in (Store(), Store(ON, plutoplus_tx="false"), Store(ON, plutoplus_uri=""),
                   Store(ON, pluto_uri="ip:10.0.0.9")):
            with self.assertRaises(ValueError):
                P.open_tx(st, 435e6, 2.4e6, -40)
        P._WIDE.add(1)
        with self.assertRaises(ValueError):                 # its receiver works at 10 MS/s: the clock would change
            P.open_tx(Store(ON), 435e6, 2.4e6, -40)
        self.assertEqual((b.log, b.on()), ([], False))      # nothing was written
        self.assertEqual(P.tx_level(Store()), -40.0)

    def test_wide_receiver_of_the_tx_board(self):
        """v0.75.1: DATV asks tx_idle (wide until the PTT); the other modes stay at the clock of the TX."""
        asked = []
        with mock.patch.object(pluto.PlutoRx, "__init__", lambda s, *a, wide=False: asked.append(wide)), \
                mock.patch.object(P, "reachable", lambda *a: True), mock.patch.object(P, "NARROW_RX", lambda: True):
            P._ON_AIR.clear()
            P.open_rx(Store(ON), 5760e6, 333e3, wide=True)
            P.open_rx(Store(ON), 5760e6, 333e3, wide=True, tx_idle=True)
            with mock.patch.object(P, "DATV_ON_AIR", lambda: True):         # never under a TX
                P.open_rx(Store(ON), 5760e6, 333e3, wide=True, tx_idle=True)
        self.assertEqual(asked, [False, True, False])

    def test_minimum_level_until_the_samples_run(self):
        b = self.use(Board())
        tx = P.open_tx(Store(ON), 435e6, 2.4e6, -33)
        self.assertTrue(b.on())
        self.assertFalse(b.loud)
        self.assertEqual([s[:2] for s in b.samples], [(-89.75, 0)] * 2)     # zeros at the minimum level
        self.assertEqual((b.level(b.tx1), b.level(b.tx2)), (-33, -89.75))
        self.assertIsNone(tx.foreign_change())
        tx.close()
        self.assertEqual((b.on(), b.level(b.tx1), P.on_air()), (False, -89.75, False))

    def test_a_fault_at_the_start_leaves_it_off(self):
        for fail in ("lo.powerdown", "tx1.rf_bandwidth"):
            b = self.use(Board(fail=fail))
            with self.assertRaises(OSError):
                P.open_tx(Store(ON), 435e6, 2.4e6, -33)
            self.assertFalse(b.on() or P.on_air(), fail)
        b = self.use(Board())
        with mock.patch.object(P.PlusTx, "set_gain", side_effect=OSError("gone")), self.assertRaises(OSError):
            P.open_tx(Store(ON), 435e6, 2.4e6, -33)
        self.assertFalse(b.on() or P.on_air())

    def test_receiver_and_search_do_not_switch_our_tx_off(self):
        b = self.use(Board())
        tx = P.open_tx(Store(ON), 435e6, 2.4e6, -33)
        self.assertFalse(P.quiet_tx(b))
        with mock.patch.object(pluto, "available", lambda: True):
            self.assertFalse(P.probe("ip:10.0.0.9")["quieted"])
        self.assertTrue(b.on())
        tx.close()
        with mock.patch.object(P, "DATV_ON_AIR", lambda: True):
            b.lo.attrs["powerdown"].v = "0"
            self.assertFalse(P.quiet_tx(b))
        self.assertTrue(P.quiet_tx(b))                      # nobody of ours: off
        self.assertFalse(b.on())

    def test_oscillator_that_does_not_switch_off_is_an_error(self):
        b = self.use(Board())
        tx = P.open_tx(Store(ON), 435e6, 2.4e6, -33)
        b.fail = "lo.powerdown"
        with self.assertRaises(OSError):
            tx.close()
        self.assertFalse(P.on_air())

    def test_sender_of_the_narrow_modes(self):
        b = self.use(Board())
        s = sdr_tx.plus_sender(sdr_tx.ToneIq(np.full(6000, 1500.0), 12000), 145.5, -33, Store(ON), log=lambda *_: None)
        s.run()                                             # in this thread
        self.assertEqual(s.error, "")
        self.assertIn(("lo.frequency", str(int(145.5e6 - sdr_tx.LO_OFFSET))), b.log)
        self.assertFalse(b.on() or b.loud)
        v = np.concatenate([x[2] for x in b.samples[2:]]).astype(float)
        z = (v[0::2] + 1j * v[1::2])[:1 << 19]
        f = np.fft.fftfreq(len(z), 1 / 2.4e6)[np.abs(np.fft.fft(z)).argmax()]
        self.assertAlmostEqual(f, sdr_tx.LO_OFFSET + 1500, delta=5)
        self.assertLess(np.abs(v).max(), 32767)
        s = sdr_tx.plus_sender(sdr_tx.ToneIq(np.full(600, 1500.0), 12000), 145.5, -33, Store(), log=lambda *_: None)
        s.run()
        self.assertIn("PLUTO+", s.error)                    # switch off: refused

    def test_datv(self):
        b = self.use(Board())
        tx = pluto.open_tx(2403.75e6, 2.4e6, -30, P.PREFIX + "ip:10.0.0.9")
        self.assertIsInstance(tx, P.PlusTx)
        tx.write(np.ones(1 << 17, np.complex64))
        self.assertEqual(b.samples[-1][0], -30)
        tx.close()
        self.assertFalse(b.on())

    def test_board_tables(self):
        for t in (band_views.BOARD_BANDS, band_views.BOARD_LABELS, band_views.BOARD_MODS, band_views.BOARD_RATES,
                  band_views.BOARD_SR_LIMITS, band_views.TX_RANGES):
            self.assertIn("plutoplus", t)
        self.assertEqual(band_views.band_access("70cm", "rtl", "plutoplus"), (True, True))


if __name__ == "__main__":
    unittest.main()
