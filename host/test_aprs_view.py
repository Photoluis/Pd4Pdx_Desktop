"""v0.59.0 APRS (ideas from aprs.fi): course/speed, altitude, weather, symbols, tracks, digipeater paths, filters."""
import unittest

import ax25
import packet_tlm


def a(info, dest="APRS"):
    return ax25.aprs({"info": info.encode("latin-1"), "dest": dest})


def frame(src, info, path=()):
    return {"src": src, "dest": "APRS", "path": list(path), "aprs": a(info), "text": info}


class AprsExtrasTests(unittest.TestCase):
    def test_course_speed_altitude(self):
        r = a("!4903.50N/07201.75W>088/036/A=001234 on the road")
        self.assertEqual((r["course"], r["speed_kmh"], r["alt_m"]), (88, 67, 376))
        self.assertEqual(r["comment"], "on the road")

    def test_weather_position(self):
        r = a("@092345z4903.50N/07201.75W_220/004g005t077r001p010P020h50b09900wRSW")
        wx = r["wx"]
        self.assertEqual(wx["wind_dir"], 220)
        self.assertAlmostEqual(wx["wind_kmh"], 6.4, places=1)
        self.assertAlmostEqual(wx["temp_c"], 25.0, places=1)
        self.assertEqual((wx["hum"], wx["press_hpa"]), (50, 990.0))
        self.assertAlmostEqual(wx["rain1h_mm"], 0.3, places=1)
        self.assertNotIn("course", r)

    def test_weather_positionless_and_missing(self):
        r = a("_10090556c220s004g...t-05h00b10132")
        wx = r["wx"]
        self.assertAlmostEqual(wx["temp_c"], -20.6, places=1)
        self.assertEqual((wx["hum"], wx["press_hpa"]), (100, 1013.2))
        self.assertNotIn("gust_kmh", wx)

    def test_symbols(self):
        self.assertEqual(ax25.symbol_info("/>")[1], "Car")
        self.assertEqual(ax25.symbol_info("S#")[1], "Digipeater")        # overlay on the alternate table
        self.assertEqual(ax25.symbol_info("/~")[0], "•")


class StationsTests(unittest.TestCase):
    def test_track_and_digis(self):
        st = packet_tlm.Stations((41.0, 16.0))
        st.add(frame("N0CALL-9", "!4100.00N/01600.00E>", ["IQ7GC-3*", "WIDE2-1"]), t=1000)
        st.add(frame("N0CALL-9", "!4100.01N/01600.00E>", ["IQ7GC-3*"]), t=1010)      # 18 m: no new point
        st.add(frame("N0CALL-9", "!4100.50N/01600.00E>", ["IQ7GC-3*"]), t=1060)
        st.add(frame("N0CALL-9", "!4100.50N/01600.00E>", []), t=1800)               # 10 min later: new point
        s = st.by["N0CALL-9"]
        self.assertEqual(len(s["track"]), 3)
        self.assertEqual(s["digis"], [])
        st.add(frame("IQ7GC-3", "!4110.00N/01610.00E#digi"), t=1900)
        st.add(frame("N0CALL-9", "!4100.60N/01600.00E>", ["IQ7GC-3*", "WIDE2*"]), t=1950)
        self.assertEqual(st.by["N0CALL-9"]["digis"], ["IQ7GC-3", "WIDE2"])
        self.assertEqual(st.position_of("IQ7GC-3"), (41 + 10 / 60, 16 + 10 / 60))
        self.assertEqual(st.position_of("IQ7GC"), (41 + 10 / 60, 16 + 10 / 60))
        self.assertIsNone(st.position_of("WIDE2"))

    def test_track_trim(self):
        st = packet_tlm.Stations()
        for i in range(st.TRACK_MAX + 20):
            st.add(frame("N1CALL", f"!{4100 + i * 0.05:07.2f}N/01600.00E>"), t=1000 + i)
        self.assertEqual(len(st.by["N1CALL"]["track"]), st.TRACK_MAX)


class FilterTests(unittest.TestCase):
    def test_classes_and_age(self):
        import mission_control as M
        v = M.AprsView()
        st = packet_tlm.Stations()
        st.add(frame("FIX", "!4100.00N/01600.00E-home"), t=100)
        st.add(frame("WX", "!4100.00N/01600.00E_220/004t077"), t=100)
        st.add(frame("DIG", "!4100.00N/01600.00E#"), t=100)
        st.add(frame("MOB", "!4100.00N/01600.00E>090/010"), t=100)
        st.add(frame("MSG", ":N0CALL   :hi"), t=100)
        cls = {k: M.station_class(s) for k, s in st.by.items()}
        self.assertEqual(cls, {"FIX": "fixed", "WX": "wx", "DIG": "digi", "MOB": "mobile", "MSG": "nopos"})
        v.kinds = {"wx", "digi"}
        self.assertEqual(sorted(k for k, s in st.by.items() if M.shown(s, 200, v)), ["DIG", "WX"])
        v.kinds = {k for k, _ in M.APRS_KINDS}
        v.age_min = 10
        self.assertFalse(M.shown(st.by["FIX"], 100 + 601, v))
        self.assertTrue(M.shown(st.by["FIX"], 100 + 599, v))


if __name__ == "__main__":
    unittest.main()
