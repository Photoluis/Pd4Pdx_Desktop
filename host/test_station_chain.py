import json
import os
import unittest

import station_chain as c
import station_ctl as sc
import tx_limit


def block(p, i):
    return next(b for b in p["blocks"] if b["id"] == i)


class ChainTest(unittest.TestCase):
    def test_start_profiles(self):
        for name, f_sdr, f_ant in (("DIRECT", 2320.0, 2320.0), ("TRANSVERTER", 432.2, 2320.2), ("UPCONVERTER + LNB", 432.2, 2400.2)):
            p = c.STARTS[name]()
            tx = c.walk(p, True, f_sdr)
            self.assertEqual(tx["f"], f_ant)
            self.assertEqual(tx["warn"], [], name)
            self.assertTrue(c.walk(p, False, f_ant)["rx"], name)
            self.assertEqual(p, c.clean_profile(json.loads(json.dumps(p))))
        self.assertEqual(c.walk(c.STARTS["UPCONVERTER + LNB"](), False, 10489.7)["f"], 739.7)
        self.assertEqual(c.check(c.STARTS["LNB ONLY"]()), [])
        names = [x["name"] for x in c.MODELS]
        self.assertEqual(len(set(names)), len(names))
        for x in c.MODELS:
            self.assertEqual(set(c.clean_model(x)["p"]), {s["key"] for s in c.SPECS[x["type"]]} | set(x["p"]), x["name"])
        self.assertEqual(set(c.TITLES), set(c.SPECS))

    def test_power_by_hand(self):
        """SDR +5 -10 = -5 dBm, cable 1, driver +20 -> 14, cable 2 -> 12, PA +30 stops at 40, 10 m at 0.2 dB/m -> 38 dBm."""
        p = c.build("X", [("s", "ADALM-Pluto", 0, 0, {"level": -10.0}, ""), ("d", "TX driver", 0, 0, {"max_in": 0.0}, ""),
                          ("a", "Power amplifier (PA)", 0, 0, {"max_out": 40.0, "max_in": 15.0}, ""), ("l", "Coax line 10 m", 0, 0, {}, ""),
                          ("n", "Yagi", 0, 0, {"gain": 10.0}, "")],
                    [("s.tx", "d.in", 1), ("d.out", "a.in", 2), ("a.out", "l.in", 0), ("l.out", "n.ant", 0)])
        w = c.walk(p, True, 1296.0)
        self.assertAlmostEqual(w["antenna"], 38.0)
        self.assertAlmostEqual(w["eirp"], 48.0)
        self.assertEqual(w["ports"][("a", "in")], (12.0, 1296.0))
        self.assertEqual(c.power_text(40.0), "10 W")
        hot = c.walk(p, True, level=-2.0)["warn"]
        self.assertEqual({(i, t[:5]) for i, t, _k in hot}, {("d", "input"), ("a", "input"), ("a", "{a} m")})
        self.assertEqual(c.best_limit(p), -9.0)                              # PA 3 dB over its maximum, driver at -5
        block(p, "s")["p"]["limit"] = -9.0
        self.assertEqual(c.walk(p, True, level=0.0)["warn"], [])

    def test_friis(self):
        """LNA 20 dB NF 1, then 10 dB of cable, then receiver NF 6: F = 1.2589 + 9/100 + 2.981/10."""
        p = c.build("X", [("s", "ADALM-Pluto", 0, 0, {"nf": 6.0}, ""), ("a", "RX preamplifier (LNA)", 0, 0, {"nf": 1.0, "gain": 20.0}, ""), ("n", "Yagi", 0, 0, {}, "")],
                    [("s.rx", "a.in", 10), ("a.out", "n.ant", 0)])
        r = c.walk(p, False)
        self.assertAlmostEqual(r["gain"], 10.0)
        self.assertAlmostEqual(10 ** (r["nf"] / 10), 1.2589 + .09 + .2981, 3)

    def test_relay_and_preamplifier(self):
        p = c.STARTS["DIRECT"]()
        block(p, "rel")["p"]["isolation"] = 20.0
        w = c.walk(p, True)
        self.assertIn("lna", [i for i, _t, _k in w["warn"]])                 # 35 dBm - 20 dB on the preamplifier
        block(p, "rel")["ctl"] = "ANT"
        self.assertIsNone(c.walk(p, True, state={"ANT": False})["antenna"])  # relay still at rest: nothing at the antenna
        self.assertFalse(c.walk(p, False, state={"ANT": True})["rx"])
        block(p, "rel")["p"]["reverse"] = True
        self.assertIsNotNone(c.walk(p, True, state={"ANT": False})["antenna"])

    def test_preamplifier_rules(self):
        p = c.STARTS["DIRECT"]()
        texts = lambda s: [t for i, t, _k in c.check(p, s) if i == "lna"]    # noqa: E731
        self.assertEqual(texts(None), ["no output turns this preamplifier off during the TX"])
        block(p, "lna")["ctl"], block(p, "pa")["ctl"] = "LNA", "PA"
        o = lambda **k: [sc.clean_output(dict(name="LNA", port="A", **k)), sc.clean_output(dict(name="PA", port="B", on_ms=60, off_ms=0))]   # noqa: E731
        self.assertEqual(texts({"outputs": o(role="tx")}), ["its output must be RX only: off during the TX"])
        self.assertEqual(texts({"outputs": o(role="rx", on_ms=60)}), ["it goes off after the PA is on: put it first in the sequence"])
        self.assertEqual(texts({"outputs": o(role="rx", off_ms=0)}), ["it comes back before the PA is off: put it last in the return"])
        self.assertEqual(texts({"outputs": o(role="rx", off_ms=100)}), [])

    def test_relay_four_connectors(self):
        """v0.81.0 (the user): in RX A-C and B-D, in TX A-D and B-C."""
        p = c.build("X", [("t", "SPINNER relay A-B-C-D", 0, 0, {}, "")], [])
        b = block(p, "t")
        for tx, pairs in ((False, ("ac", "bd")), (True, ("ad", "bc"))):
            for x, y in pairs:
                for q, z in ((x, y), (y, x)):
                    good = [g for g in c.through(b, q, 0, True, None, tx) if not g[5]]
                    self.assertEqual([(g[0], g[1]) for g in good], [(z, -0.1)])
        self.assertEqual([g[0] for g in c.through(b, "a", 0, True, True, False) if not g[5]], ["d"])       # the output decides
        b["p"]["reverse"] = True
        self.assertEqual([g[0] for g in c.through(b, "a", 0, True, None, False) if not g[5]], ["d"])
        p = c.STARTS["RELAY A-B-C-D, PROTECTED LNA"]()
        self.assertIsNotNone(c.walk(p, True, 1296.0)["antenna"])
        self.assertTrue(c.walk(p, False, 1296.0)["rx"])
        block(p, "rel")["ctl"] = "R"
        rx = c.walk(p, True, 1296.0, {"R": False})                            # a TX with the relay at rest ends in the load
        self.assertIsNone(rx["antenna"])
        self.assertIn(("dl", "in"), rx["ports"])
        made, names = c.relays_for(p)
        self.assertEqual(names["rel"], "SPINNER A-B-C-D")
        self.assertEqual([o["role"] for o in made["outputs"]], ["rx", "tx", "tx", "tx"])

    def test_wattmeters(self):
        """PA 40 dBm -> meter (0.5 dB) -> line 1 dB -> antenna with SWR 2 (return loss 9.54 dB)."""
        p = c.build("X", [("s", "ADALM-Pluto", 0, 0, {"pout": 40.0, "level": 0.0}, ""), ("m", "Daiwa CN-801G", 0, 0, {"loss": 0.5}, ""), ("b", "Bird 43 with plug-in elements", 0, 0, {"loss": 0.0}, ""),
                          ("l", "Coax line 10 m", 0, 0, {"length": 5.0}, ""), ("a", "Yagi", 0, 0, {"swr": 2.0}, "")],
                    [("s.tx", "m.in", 0), ("m.out", "b.in", 0), ("b.out", "l.in", 0), ("l.out", "a.ant", 0)])
        w = c.walk(p, True, 1296.0)
        back = c.reflected(p, w)
        self.assertAlmostEqual(back["m"][0] - back["m"][1], 9.542 + 3.0, 2)
        self.assertAlmostEqual(back["b"][0] - back["b"][1], 9.542 + 2.0, 2)
        watt, full, s = c.meter_reading(block(p, "m"), w, back)
        self.assertEqual((round(watt, 3), full), (10.0, 20.0))
        self.assertAlmostEqual(s, 1.617, 2)
        said = c.check(p, None, 1296.0)
        self.assertIn(("b", "{a} out of its range {b}"), [(i, t) for i, t, _k in said])                      # element 25D: 200-500 MHz
        block(p, "b")["p"]["element"] = next(k for k in c.BIRD if k.startswith("5D"))
        said = c.check(p, None, 432.0)
        self.assertIn(("b", "{a} above its highest scale {b}"), [(i, t) for i, t, _k in said])
        self.assertIn(("m", "{a} out of its range {b}"), [(i, t) for i, t, _k in said])
        block(p, "b")["p"]["arrow"] = "reflected"
        self.assertLess(c.meter_reading(block(p, "b"), w, back)[0], 1.0)
        block(p, "a")["p"]["swr"] = 0.0
        self.assertIsNone(c.meter_reading(block(p, "m"), w, c.reflected(p, w))[2])
        self.assertEqual(len(c.BIRD), 47)
        for x in c.MODELS:
            if x["type"] in ("meter", "bird"):
                self.assertTrue(c.scales(c.clean_block(x)), x["name"])
        self.assertEqual(c.scales(c.clean_block({"type": "meter", "p": {"scales": "abc; 20 x -3 2"}})), [2.0, 20.0])

    def test_instruments(self):
        p = c.STARTS["MEASURING BENCH: PA UNDER TEST"]()
        self.assertEqual(c.check(p, None, 1296.0), [])
        w = c.walk(p, True, 1296.0)
        lab = c.bench(p, w, True)
        self.assertAlmostEqual(lab["ports"][("sb", "in")][0], w["ports"][("pa", "out")][0] - 40.2)
        block(p, "prb")["p"]["coupling"] = 10.0                              # too close: too much for the little analyzer
        self.assertIn("sb", [i for i, _t, _k in c.check(p, None, 1296.0)])
        block(p, "prb")["p"]["near"] = "gone"
        self.assertIsNone(c.bench(p, w, True))
        p = c.STARTS["MEASURING BENCH: RECEIVER AND ANTENNA"]()
        self.assertAlmostEqual(c.bench(p, None, False)["ports"][("sa", "in")][0], -40.4)
        self.assertEqual(c.check(p), [])

    def test_output_on_the_wrong_block(self):
        """The user, 01/01/2027: the output was given to the filter, so the relay of the diagram had none."""
        p = c.STARTS["DIRECT"]()
        setup = {"outputs": [sc.clean_output({"name": "PTT", "port": "COM5"})], "rf_gap_ms": 60}
        self.assertIn(("rel", "no output moves this relay: choose it in its data, Driven by the output", {}), c.check(p, setup))
        block(p, "cpl")["ctl"] = "PTT"
        self.assertIn("cpl", [i for i, t, _k in c.check(p, setup) if "does not switch" in t])
        block(p, "cpl")["ctl"], block(p, "rel")["ctl"] = "", "PTT"
        self.assertEqual([i for i, _t, _k in c.check(p, setup)], ["lna"])

    def test_loop_and_rubbish(self):
        p = c.clean_profile({"blocks": [{"id": "a", "type": "splitter"}, {"id": "b", "type": "splitter"}, {"id": "s", "type": "sdr"}, {"id": "a"}, 5, {"type": "nope"}],
                             "cables": [{"a": ["a", "a"], "b": ["b", "com"]}, {"a": ["b", "a"], "b": ["a", "b"]}, {"a": ["s", "tx"], "b": ["a", "com"]},
                                        {"a": ["s", "tx"], "b": ["b", "b"]}, {"a": ["s", "zz"], "b": ["b", "b"]}, {}, 3], "future": {"x": 1}})
        self.assertEqual((len(p["blocks"]), len(p["cables"]), p["future"]), (5, 3, {"x": 1}))
        c.walk(p, True)                                                      # a ring of cables ends
        for bad in (None, 3, [], {"blocks": 3, "cables": "x"}, {"blocks": [{"type": "amp", "p": {"gain": "nan", "max_in": "x", "new": 4}, "extra": [["a", 1], 3]}]}):
            p = c.clean_profile(bad)
            c.check(p)
        self.assertEqual((p["blocks"][0]["p"]["gain"], p["blocks"][0]["p"]["new"], p["blocks"][0]["extra"]), (20.0, 4, [["a", "1"]]))

    def test_cables(self):
        p = c.STARTS["DIRECT"]()
        n = len(p["cables"])
        self.assertTrue(c.connect(p, ("sdr", "tx"), ("pa", "in")))
        self.assertEqual(len(p["cables"]), n - 1)                            # the two cables that were there are off
        self.assertFalse(c.connect(p, ("sdr", "tx"), ("sdr", "rx")))
        self.assertFalse(c.connect(p, ("sdr", "tx"), ("pa", "x")))
        c.remove_block(p, "pa")
        self.assertFalse([x for x in p["cables"] if "pa" in (x["a"][0], x["b"][0])])

    def test_use_and_limit(self):
        d = sc.clean({"setups": {"13 cm": {}, "X": {}}, "active": "X", "converters": [{"name": "old", "on": True, "tx": {"lo": 1152, "low": 144, "high": 146}}]})
        p = c.STARTS["TRANSVERTER"]()
        p["setup"] = "13 cm"
        block(p, "sdr")["p"]["limit"] = -12.0
        d["profiles"]["T"] = p
        d = sc.clean(c.use(d, "T"))
        self.assertEqual((d["active"], d["enabled"], [(x["name"], x["on"]) for x in d["converters"]]), ("13 cm", False, [("old", False), ("SG-Lab TR-2300", True)]))
        import converters
        try:
            converters.apply(d["converters"])
            self.assertEqual(converters.tx_lo(2320.2), 1888.0)
        finally:
            converters.apply([])
        self.assertEqual(c.level_limit(d), -12.0)
        before = os.environ.get(tx_limit.ENV)
        try:
            tx_limit.set_limit(c.level_limit(d))
            self.assertEqual((tx_limit.cap(-5), tx_limit.cap(-30)), (-12.0, -30.0))
            import hackrf
            self.assertEqual(hackrf.gain_split(0), 47 - 12)
        finally:
            tx_limit.set_limit(None)
            if before:
                os.environ[tx_limit.ENV] = before
        self.assertEqual(tx_limit.cap(-5), -5.0)

    def test_sensors(self):
        s = lambda **k: c.clean_params("sensor", k)                          # noqa: E731
        ad = s(slope=-25.0, zero=20.0)
        self.assertAlmostEqual(c.sensor_value(ad, 750.0), -10.0)             # AD8318 data sheet: about 0.75 V at -10 dBm
        self.assertAlmostEqual(c.sensor_value({**ad, "divider": 2.0}, 375.0), -10.0)
        self.assertAlmostEqual(c.sensor_mv(ad, -10.0), 750.0)
        cal = {**ad, "points": "500=0 1000=-20; 1600=-50"}
        self.assertEqual([c.sensor_value(cal, v) for v in (750.0, 1300.0, 400.0, 1700.0)], [-10.0, -35.0, 4.0, -55.0])
        self.assertEqual(c.sensor_value(s(unit="°C", slope=10.0, zero=-50.0), 750.0), 25.0)
        self.assertAlmostEqual(c.swr(40.0, 20.0)[0], 1.2222, 3)
        self.assertAlmostEqual(c.swr(40.0, 30.46)[0], 2.0, 2)

    def test_coupler_to_swr(self):
        p = c.build("X", [("s", "ADALM-Pluto", 0, 0, {}, ""), ("k", "Directional coupler 30 dB", 0, 0, {"ref": 20.0, "swr_max": 1.5, "stop": True}, ""), ("l", "Dummy load", 0, 0, {}, ""),
                          ("p", "Attenuator 10 dB", 0, 0, {}, ""), ("f", "AD8318 (1 MHz–8 GHz)", 0, 0, {"alarm": 41.0}, ""), ("r", "AD8318 (1 MHz–8 GHz)", 0, 0, {}, "")],
                    [("s.tx", "k.in", 0), ("k.out", "l.in", 0), ("k.fwd", "p.in", .5), ("p.out", "f.in", .5), ("k.ref", "r.in", 0)])
        mv = {"f": c.sensor_mv(block(p, "f")["p"], -1.0), "r": c.sensor_mv(block(p, "r")["p"], 10.46)}
        vals, lines = c.measures(p, mv)
        self.assertAlmostEqual(vals["f"]["line"], 40.0)                      # -1 + 11 dB + 30 dB
        self.assertAlmostEqual(vals["r"]["line"], 30.46)
        self.assertAlmostEqual(lines["k"][2], 2.0, 2)
        self.assertEqual(c.alarms(p, mv, False), [])
        self.assertEqual(c.alarms(p, mv, True), [("Directional coupler 30 dB: SWR 2.0 > 1.5", True)])
        self.assertEqual(len(c.alarms(p, {"f": c.sensor_mv(block(p, "f")["p"], 1.5)}, False)), 1)

    def test_share(self):
        d = sc.clean({"boards": {"AA": {"key": "secret123", "host": "10.1.1.1"}}, "profiles": {"T": c.STARTS["DIRECT"]()}, "models": [c.MODELS[3]]})
        s = c.from_model(next(x for x in c.MODELS if x["type"] == "sensor"), d["profiles"]["T"], 0, 0)
        s["p"]["board"] = "AA"
        d["profiles"]["T"]["blocks"].append(s)
        text = c.export(d)
        for hidden in ("secret123", "10.1.1.1", '"AA"'):
            self.assertNotIn(hidden, text)
        self.assertEqual(c.import_text(d, text), (["T 2"], 0))
        self.assertEqual(c.import_text(sc.clean({}), text), (["T"], 1))
        self.assertRaises(ValueError, c.import_text, d, "[]")


if __name__ == "__main__":
    unittest.main()
