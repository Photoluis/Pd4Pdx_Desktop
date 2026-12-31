"""v0.74.0: the RX / TX lamps of the bands for every receiver and every TX board."""
import unittest
import band_views as B
import harmonic

ALL = B.BAND_ORDER
UHF = ("4m", "2m", "70cm", "23cm")
MICRO = ("13cm", "9cm", "6cm")
LNB = ("3cm", "qo100", "qo100nb")


class Lamps(unittest.TestCase):
    def tearDown(self):
        B.MEASURED.clear()

    def rx(self, kind, tx="esp32c3", **k):
        return tuple(v for v in ALL if B.band_access(v, kind, tx, **k)[0])

    def tx(self, board, **k):
        return tuple(v for v in ALL if B.band_access(v, "rtl", board, **k)[1])

    def test_receivers(self):
        for tx in B.BOARD_BANDS:                              # the TX board never lights an RX lamp
            for kind in ("rtl", "sdrplay"):
                self.assertEqual(self.rx(kind, tx), UHF + LNB, (kind, tx))
            for kind in ("pluto", "plutoplus", "hackrf", "sim"):
                self.assertEqual(self.rx(kind, tx), UHF + MICRO + LNB, (kind, tx))

    def test_boards(self):
        old = harmonic.CFG.get("mode")
        try:
            harmonic.CFG["mode"] = "harmonic3"
            for b in ("esp32c3", "esp32s3"):
                self.assertEqual(self.tx(b), ("13cm", "qo100", "qo100nb"))
            self.assertEqual(self.tx("esp32c5"), ("13cm", "6cm", "qo100", "qo100nb"))
            for b in ("pluto", "plutoplus", "hackrf"):
                self.assertEqual(self.tx(b), ALL)
            self.assertEqual(self.tx("plutoplus", tx_enabled=False), ())
            harmonic.CFG["mode"] = "fundamental"
            self.assertNotIn("3cm", self.tx("pluto"))
        finally:
            harmonic.CFG["mode"] = old

    def test_same_limits_as_the_drivers(self):
        import hackrf
        import pluto
        import rx_iq
        for k, r in (("rtl", rx_iq.RTL_RANGE_MHZ), ("sdrplay", rx_iq.SDRPLAY_RANGE_MHZ), ("hackrf", rx_iq.HACKRF_RANGE_MHZ),
                     ("pluto", pluto.RANGE_MHZ), ("plutoplus", pluto.RANGE_MHZ)):
            self.assertEqual(B.RX_RANGES[k], (tuple(r),), k)
        self.assertEqual(B.TX_RANGES["hackrf"], (tuple(hackrf.RANGE_MHZ),))

    def test_hf(self):
        low = [v for v in B.HF_ORDER if B.band_access(v, "rtl", "pluto")[0]]
        self.assertTrue(all(B.VIEW_RANGE[v][0] >= 24 for v in low), low)
        self.assertFalse(any(B.band_access(v, "pluto", "pluto")[0] for v in B.HF_ORDER if B.VIEW_RANGE[v][1] < 70))

    def test_stock_pluto_and_other_lnb(self):
        B.MEASURED["pluto"] = (325.0, 3800.0)
        self.assertEqual(self.rx("pluto"), ("70cm", "23cm", "13cm", "9cm", "qo100", "qo100nb"))
        self.assertEqual(self.rx("rtl", lnb_lo=0), UHF + LNB)          # no LO written: the usual 9750
        self.assertNotIn("qo100", self.rx("rtl", lnb_lo=8000.0))       # IF 2490 MHz: not with a RTL

    def test_who_receives(self):
        self.assertEqual(B.receivers_for(2375, 2375), ["pluto", "plutoplus", "hackrf"])


if __name__ == "__main__":
    unittest.main()
