import os
import tempfile
import unittest

import tropo


class LocatorTests(unittest.TestCase):
    def test_round_trip(self):
        for loc in ("JN63gv", "IO91wm", "JN61fv", "AA00aa", "RR99xx"):
            self.assertEqual(tropo.ll_to_loc(*tropo.loc_to_ll(loc)), loc)

    def test_validity(self):
        for good in ("JN63", "jn63gv", "JN63GV12"):
            self.assertTrue(tropo.loc_ok(good), good)
        for bad in ("", "JN8", "ZZ00", "JN63GZ", "JN63GV1", "JN63GVAB"):
            self.assertFalse(tropo.loc_ok(bad), bad)
        with self.assertRaises(ValueError):
            tropo.loc_to_ll("ZZ00")

    def test_known_path(self):
        p = tropo.path("IO91WM", "JN18EU")                 # London -> Paris: ~344 km toward SE
        self.assertAlmostEqual(p["km"], 345, delta=5)
        self.assertAlmostEqual(p["az"], 148, delta=2)
        self.assertAlmostEqual(p["back_az"], 330, delta=2)
        self.assertAlmostEqual(p["km"] + p["long_km"], 2 * 3.141592653589793 * tropo.EARTH_KM, delta=1)

    def test_same_square(self):
        p = tropo.path("JN63GV", "JN63GV")
        self.assertEqual((p["km"], p["az"]), (0.0, 0.0))

    def test_band_and_modcod(self):
        self.assertEqual(tropo.adif_band(2395.0), "13cm")
        self.assertEqual(tropo.adif_band(1255.0), "23cm")
        self.assertEqual(tropo.adif_band(5760.0), "6cm")
        self.assertEqual(tropo.adif_band(145.0), "")
        self.assertEqual(tropo.modcod_name(4), "QPSK 1/2")
        self.assertEqual(tropo.modcod_name("13.0"), "8PSK 2/3")
        self.assertEqual(tropo.modcod_name(None), "")


class LogTests(unittest.TestCase):
    def test_add_reload_delete(self):
        with tempfile.TemporaryDirectory() as d:
            fn = os.path.join(d, "sub", "qso.jsonl")
            log = tropo.QsoLog(fn)
            t = tropo.utc_now()
            q = tropo.make_qso(" n1call ", "jn61fv", "JN63GV", t, freq_tx=2395.25, freq_rx=2395.25, sr_ks=333,
                               modcod="QPSK 2/3", mer_db=8.44, rst_sent="MER 9", rst_rcvd="D5")
            self.assertEqual((q["call"], q["gridsquare"], q["band"], q["mode"]), ("N1CALL", "JN61FV", "13cm", "DATV"))
            self.assertEqual(q["distance"], 222)
            self.assertEqual(q["mer_db"], 8.4)
            a = log.add(q)
            b = log.add(tropo.make_qso("N2CALL", "", "JN63GV", t))
            self.assertIsNone(b["distance"])
            again = tropo.QsoLog(fn)
            self.assertEqual([x["call"] for x in again.items], ["N1CALL", "N2CALL"])
            self.assertTrue(again.delete(a["id"]))
            self.assertFalse(again.delete("nothing"))
            self.assertEqual([x["call"] for x in tropo.QsoLog(fn).items], ["N2CALL"])

    def test_bad_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            fn = os.path.join(d, "qso.jsonl")
            with open(fn, "w", encoding="utf-8") as f:
                f.write('{"call": "A"}\nnot json\n\n[1]\n{"call": "B"}\n')
            self.assertEqual([x["call"] for x in tropo.QsoLog(fn).items], ["A", "B"])


if __name__ == "__main__":
    unittest.main()
