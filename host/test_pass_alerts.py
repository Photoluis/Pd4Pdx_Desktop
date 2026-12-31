"""v0.68.0: alerts of the satellite passes on the phone: plan, scheduling, limits (no network)."""
import json
import os
import tempfile
import time
import unittest

import pass_alerts as P
import qr_small
import satellites

L1, L2 = ("1 25544U 98067A   26365.00000000  .00010000  00000-0  18000-3 0  9990",
          "2 25544  51.6400 100.0000 0005000  50.0000 310.0000 15.50000000400000")
ISS = ("ISS",) + tuple(x[:68] + str(satellites.tle_checksum(x[:68])) for x in (L1, L2))
NOW = 1798714800.0            # 31/12/2026 11:00 UTC


class Server:
    """A fake ntfy server."""

    def __init__(self, limit=None):
        self.q, self.calls, self.limit = {}, 0, limit

    def __call__(self, method, url, data=None, headers=None, timeout=0):
        self.calls += 1
        if self.limit is not None and self.calls > self.limit:
            return 429, ""
        if method == "DELETE":
            topic, seq = url.split("/")[-2:]
            return (200, "") if self.q.pop((topic, seq), None) else (404, "")
        d = json.loads(data)
        self.q[(d["topic"], d["sequence_id"])] = d
        return 200, "{}"


class PassAlertsTest(unittest.TestCase):
    def setUp(self):
        n = satellites.by_name("ISS")[1]
        self.tle = {n: ISS}
        self.cfg = dict(P.DEFAULTS, on=True, topic="t1", quiet_on=False, min_el=10, sats=["ISS"])
        self.state = {"sent": {}, "wa": {}, "log": []}

    def plan(self, now=NOW, **kw):
        return P.plan(dict(self.cfg, **kw), 41.9, 12.5, self.tle, {"ISS": [("t", 0, 0, 145.8, 145.8, "FM", "SSTV",
                                                                          0, 0, "x")]}, now)

    def sync(self, alerts, srv, now=NOW, **kw):
        return P.sync(dict(self.cfg, **kw), self.state, alerts, now, srv)

    def test_plan(self):
        a = self.plan()
        self.assertGreater(len(a), 8)
        self.assertEqual({x["lead"] for x in a}, {5, 30})
        for x in a:
            self.assertGreaterEqual(x["el"], 10)
            self.assertAlmostEqual(x["aos"] - x["at"], x["lead"] * 60, delta=1)
            self.assertLess(x["at"], NOW + 72 * 3600)
        self.assertIn("145.800 MHz SSTV", a[0]["text"])
        self.assertLess(len(self.plan(min_el=50)), len(a))
        self.assertEqual(self.plan(sats=["QO-100"]), [])

    def test_quiet_hours(self):
        def at(h):
            return time.mktime((2026, 12, 31, h, 30, 0, 0, 0, -1))
        c = dict(self.cfg, quiet_on=True, quiet_from=23, quiet_to=7)
        self.assertEqual([P.quiet(at(h), c) for h in (22, 23, 3, 6, 7)], [False, True, True, True, False])
        c.update(quiet_from=13, quiet_to=15)
        self.assertEqual([P.quiet(at(h), c) for h in (12, 13, 14, 15)], [False, True, True, False])

    def test_schedule_once_move_cancel(self):
        srv, a = Server(), self.plan()
        r = self.sync(a, srv)
        self.assertEqual((r["new"], r["pending"], len(srv.q)), (len(a), len(a), len(a)))
        n = srv.calls
        self.assertEqual(self.sync(a, srv)["new"], 0)                     # nothing twice
        self.assertEqual(srv.calls, n)
        near = [dict(x, at=x["at"] + 20, aos=x["aos"] + 20) for x in a]
        self.sync(near, srv)
        self.assertEqual(srv.calls, n)                                    # 20 s: not worth a message
        far = [dict(x, at=x["at"] + 200, aos=x["aos"] + 200) for x in a]
        r = self.sync(far, srv)
        self.assertEqual((r["moved"], len(srv.q)), (len(a), len(a)))      # same id: replaced, no double alert
        self.assertEqual(sorted(int(d["delay"]) for d in srv.q.values()), sorted(int(x["at"]) for x in far))
        self.assertEqual(self.sync(far, srv, on=False)["cancelled"], len(a))
        self.assertEqual(srv.q, {})

    def test_new_channel(self):
        srv, a = Server(), self.plan()
        self.sync(a, srv)
        self.sync(a, srv, topic="t2")
        self.assertEqual({k[0] for k in srv.q}, {"t2"})

    def test_limits(self):
        a = self.plan()
        r = self.sync(a, Server(limit=3))
        self.assertEqual((r["new"], r["left"]), (3, len(a) - 3))
        self.state = {"sent": {}, "wa": {}, "log": [NOW - 10] * P.DAY_BUDGET}
        srv = Server()
        self.sync(a, srv)
        self.assertEqual(srv.calls, 0)
        self.state["log"] = []
        many = [dict(a[0], sat=f"S{i}") for i in range(60)]              # rounds of BURST, never blocked
        for new, left in ((P.BURST, 60 - P.BURST), (60 - P.BURST, 0)):
            r = self.sync(many, srv)
            self.assertEqual((r["new"], r["left"]), (new, left))
        with self.assertRaises(OSError):
            self.state["log"] = []
            self.sync(a, lambda *x, **k: (500, ""))

    def test_whatsapp(self):
        a = [{"sat": "ISS", "lead": 5, "at": NOW}]
        self.assertEqual(P.due_whatsapp(a, self.state, NOW - 1), [])
        self.assertEqual(len(P.due_whatsapp(a, self.state, NOW + 10)), 1)
        self.assertEqual(P.due_whatsapp(a, self.state, NOW + 30), [])
        self.assertEqual(P.due_whatsapp([dict(a[0], at=NOW + 6000)], self.state, NOW + 7000), [])
        url = []
        ok, _ = P.whatsapp(dict(self.cfg, wa_phone="+39 000 111", wa_key=" k "), "a b",
                           lambda m, u, *x: (url.append(u), (200, "<p>Message queued</p>"))[1])
        self.assertTrue(ok)
        self.assertIn("phone=%2B39000111&text=a+b&apikey=k", url[0])
        self.assertFalse(P.whatsapp(self.cfg, "x", lambda *x: (200, "APIKey is invalid"))[0])

    def test_file(self):
        p = os.path.join(tempfile.mkdtemp(), "a.json")
        cfg, st = P.load(p)
        self.assertRegex(cfg["topic"], r"^pd4pdx-[a-z2-9]{14}$")
        self.assertFalse(cfg["on"])
        P.save(cfg, st, p)
        self.assertEqual(P.load(p), (cfg, st))

    def test_qr(self):
        m = qr_small.matrix("https://ntfy.sh/pd4pdx-abcdefghjkmnpq")
        self.assertEqual((len(m), len(m[0])), (29, 29))
        self.assertEqual(len(qr_small.matrix("x" * 80)), 37)
        self.assertRaises(ValueError, qr_small.matrix, "x" * 107)


if __name__ == "__main__":
    unittest.main()
