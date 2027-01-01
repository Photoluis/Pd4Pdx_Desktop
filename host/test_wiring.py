"""v0.80.0: wiring of a relay, flipped blocks and complete example stations."""
import unittest

import station_chain as ch
import station_ctl as sc
import wiring as wr


def bad(w, o=None):
    return [t for a, t, _v in wr.check(wr.clean(w), o) if a == "bad"]


class Wiring(unittest.TestCase):
    def test_presets_are_sound(self):
        for name, w in wr.PRESETS.items():
            self.assertEqual(bad(w), [], name)

    def test_what_breaks(self):
        self.assertEqual(len(bad({"driver": "none"})), 2)                                   # too much current, 12 V on the pin
        self.assertTrue(any("resistor is needed" in t for t in bad({"r_drive": 0})))
        self.assertTrue(any("at most: resistor" in t for t in bad({"r_drive": 47})))
        self.assertTrue(any("switches to ground" in t for t in bad({"active": "plus"})))
        self.assertTrue(any("more than its" in t for t in bad({"supply_v": 24})))
        self.assertTrue(any("it needs" in t for t in bad({"r_pin": 100})))                  # the limiting resistor takes the voltage
        self.assertTrue(any("blows" in t for t in bad({"fuse_a": 0.1})))
        self.assertTrue(any("pulse of" in t for t in bad({"kind": "bistable", "pulse_ms": 50}, {"latch": True, "pulse_ms": 20, "kind": "esp"})))

    def test_sums(self):
        ma, v = wr.pin_ma(wr.clean({"coil_v": 24, "coil_ma": 100, "supply_v": 28, "r_pin": 40}))
        self.assertAlmostEqual(ma, 100.0)
        self.assertAlmostEqual(v, 24.0)
        self.assertEqual(wr.best_r(wr.clean({})), 347)

    def test_anything_from_the_file(self):
        self.assertIsNone(wr.clean("x"))
        for v in (None, [], {}, "nan", float("inf"), -5, "ß" * 500):
            w = wr.clean({k: v for k in wr.SPEC})
            wr.check(w, sc.clean_output({}))
            self.assertEqual(w, wr.clean(w))


class Stations(unittest.TestCase):
    def test_examples_work(self):
        f = {"TRANSVERTER 23 cm, MASTHEAD LNA": 145, "TRANSVERTER": 435, "UPCONVERTER + LNB": 435, "SATELLITE 2 m UP / 70 cm DOWN": 145,
             "QO-100 WB + NB, TWO RECEIVERS": 2405}
        for k, make in ch.STARTS.items():
            if k == "EMPTY":
                continue
            p = make()
            made, names = ch.relays_for(p)
            s = sc.clean({"setups": {"a": {**made}}})["setups"]["a"]
            self.assertEqual(len({o["name"] for o in s["outputs"]}), len(s["outputs"]))
            for b in p["blocks"]:
                b["ctl"] = names.get(b["id"], "")
            self.assertEqual(ch.check(p, s, f.get(k, 0)), [], k)
            self.assertEqual(ch.walk(p, False)["rx"], {"sdr", "antenna"} <= {b["type"] for b in p["blocks"]}, k)
            self.assertEqual(ch.clean_profile(p), p)

    def test_flip_changes_only_the_drawing(self):
        p = ch.STARTS["DIRECT"]()
        a = ch.walk(p, True, 2400.0)
        plain = [ch.ports(b) for b in p["blocks"]]
        for b in p["blocks"]:
            b["flip"] = b["turn"] = True
        self.assertEqual(ch.walk(p, True, 2400.0), a)
        for b, old in zip(p["blocks"], plain):
            new = ch.ports(b)
            self.assertEqual(list(new), list(reversed(old)))
            self.assertTrue(all({s, old[q][0]} in ({"l", "r"}, {"b"}) for q, (s, _t) in new.items()))

    def test_missing_antenna_and_cables(self):
        p = ch.STARTS["DIRECT"]()
        ch.remove_block(p, "ant")
        texts = [t for _i, t, _k in ch.check(p)]
        self.assertIn("no antenna in the diagram", texts)
        self.assertNotIn("connector without a cable: {a}", [t for i, t, _k in ch.check(ch.STARTS["DIRECT"]())])


if __name__ == "__main__":
    unittest.main()
