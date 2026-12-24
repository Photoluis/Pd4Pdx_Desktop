"""Satellite list and CelesTrak OMM -> TLE (no network: the answers are given here)."""
import json
import os
import tempfile
import unittest

import satellites as S

# CelesTrak 23/12/2026: the same satellite as OMM and as TLE (QMR-KWT-2, 5 digits) and a 6-digit one (SO-131)
OMM_67291 = {"OBJECT_NAME": "QMR-KWT-2 (RS95S)", "OBJECT_ID": "2025-313AV", "EPOCH": "2026-12-23T06:29:28.610592",
             "MEAN_MOTION": 15.30935577, "ECCENTRICITY": 0.00087147, "INCLINATION": 97.3761,
             "RA_OF_ASC_NODE": 70.9291, "ARG_OF_PERICENTER": 50.3566, "MEAN_ANOMALY": 309.8443,
             "EPHEMERIS_TYPE": 0, "CLASSIFICATION_TYPE": "U", "NORAD_CAT_ID": 67291, "ELEMENT_SET_NO": 999,
             "REV_AT_EPOCH": 5487, "BSTAR": 0.00018418158, "MEAN_MOTION_DOT": 5.433e-05, "MEAN_MOTION_DDOT": 0}
TLE1_67291 = "1 67291U 25313AV  26357.27047003  .00005433  00000+0  18418-3 0  9994"
OMM_101101 = dict(OMM_67291, OBJECT_NAME="UNNE-1B (HADES-E2)", OBJECT_ID="2026-227CP", NORAD_CAT_ID=101101,
                  EPOCH="2026-12-23T03:52:53.601600", MEAN_MOTION=15.20008033, REV_AT_EPOCH=1251)


class SatellitesTest(unittest.TestCase):
    def test_list(self):
        names = [s[0] for s in S.SATELLITES]
        self.assertEqual(len(names), 49)
        self.assertEqual(len(set(names)), 49)
        self.assertEqual(len({s[1] for s in S.SATELLITES}), 49)
        self.assertTrue(all(len(n) <= 15 for n in names))           # Pd4Pdx GUI: 15 characters
        self.assertIn("UMKA-1", names)
        self.assertNotIn("IO-117", names)
        self.assertEqual(S.by_name("RS40S")[0], "UMKA-1")
        sstv = dict(S.sstv_satellites())
        self.assertEqual(sstv["UMKA-1"], 437.625)
        self.assertEqual(sstv["JAMX01"], 435.075)

    def test_alpha5(self):
        for n, f in ((25544, "25544"), (100000, "A0000"), (101101, "A1101"), (110000, "B0000"), (180000, "J0000"), (339999, "Z9999")):
            self.assertEqual(S.alpha5_encode(n), f)
            self.assertEqual(S.alpha5_decode(f), n)

    def test_omm_to_tle_matches_celestrak(self):
        name, l1, l2 = S.omm_to_tle(OMM_67291)
        self.assertEqual(l1, TLE1_67291)
        self.assertTrue(l2.startswith("2 67291  97.3761  70.9291 000871"))
        self.assertEqual(len(l1), 69)
        self.assertEqual(len(l2), 69)
        self.assertEqual(int(l2[-1]), S.tle_checksum(l2))

    def test_six_digit_and_cache(self):
        answers = {S.URL_GROUP_JSON: json.dumps([OMM_67291, OMM_101101] + [
            dict(OMM_67291, NORAD_CAT_ID=40000 + i) for i in range(10)])}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tle.txt")
            S.update(path, get=lambda url: answers.get(url, "No GP data found"))
            tle = S.read_tle(path)
        self.assertIn(101101, tle)
        self.assertTrue(tle[101101][1].startswith("1 A1101U 26227CP"))
        self.assertEqual(tle[67291][1], TLE1_67291)

    def test_short_answer_keeps_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tle.txt")
            with self.assertRaises(IOError):
                S.update(path, get=lambda url: "No GP data found")
            self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
