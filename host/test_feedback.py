"""v0.43.0: feedback, points, ranks, medals and queue (fake server, temporary folder: nothing leaves the PC)."""
import os
import shutil
import tempfile
import unittest

import feedback as F


class FakeServer:
    def __init__(self):
        self.got, self.fail = [], False

    def post(self, url, data, timeout):
        if self.fail:
            raise OSError("offline")
        self.got.append(data)
        return {"ok": True, "points": sum(F.points_of(d) for d in self.got)}

    def get(self, url, timeout):
        self.url = url
        return {"ok": True, "rows": [{"call": "N0CALL", "points": 52, "medals": 2}]}


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.s = F.Store(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_points(self):
        self.assertEqual(F.points_of({"kind": "rating"}), 1)
        self.assertEqual(F.points_of({"kind": "comment", "text": "x" * 25}), 5)
        self.assertEqual(F.points_of({"kind": "bug", "text": "short"}), 1)
        self.assertEqual(F.points_of({"kind": "review", "text": "y" * 45}), 10)

    def test_ranks(self):
        self.assertEqual(F.rank_of(0)[1], "Recluta")
        self.assertEqual(F.rank_of(4)[1], "Recluta")
        self.assertEqual(F.rank_of(5)[1], "Caporale")
        self.assertEqual(F.rank_of(349)[1], "Colonnello")
        idx, name, lo, nxt = F.rank_of(400)
        self.assertEqual((name, nxt), ("Generale", None))
        self.assertEqual(len(F.RANKS), 10)

    def test_registration(self):
        with self.assertRaises(ValueError):
            self.s.register("N0CALL", "A", consent=False)
        with self.assertRaises(ValueError):
            self.s.register("!!", "A", consent=True)
        with self.assertRaises(ValueError):
            self.s.add("rating", "General", 5, "")
        p = self.s.register("n0call", "Test", consent=True)
        self.assertEqual(p["call"], "N0CALL")
        self.assertEqual(len(p["token"]), 32)
        self.assertEqual(self.s.register("N0CALL", "Test 2", True)["token"], p["token"])   # same token
        self.assertTrue(self.s.registered())

    def test_queue_and_send(self):
        self.s.register("N0CALL", "Test", True)
        self.s.add("review", "SSTV", 5, "Tested on QO-100 NB with the Pluto, pictures OK" * 2)
        self.s.add("idea", "CW RX", 4, "A filter of 250 Hz would help a lot")
        srv = FakeServer()
        self.assertEqual(self.s.flush("", srv.post)[0], 0)              # no address: nothing sent
        srv.fail = True
        sent, left, err = self.s.flush("http://x", srv.post)
        self.assertEqual((sent, left), (0, 2))
        self.assertIn("offline", err)
        srv.fail = False
        sent, left, err = self.s.flush("http://x", srv.post)
        self.assertEqual((sent, left, err), (2, 0, ""))
        self.assertEqual(srv.got[0]["call"], "N0CALL")
        self.assertEqual(self.s.profile()["server_points"], 15)
        self.assertEqual(self.s.points(), 15)
        self.assertEqual(len(self.s.history()), 2)

    def test_medals(self):
        long = "z" * 50
        h = [{"kind": "review", "module": m, "text": long} for m in F.REVIEW_MODULES[:5]]
        keys = {m[0] for m in F.medals_of(h)}
        self.assertTrue({"first", "reviewer", "qo100"} <= keys)
        self.assertNotIn("all_modules", keys)
        h = [{"kind": "review", "module": m, "text": long} for m in F.REVIEW_MODULES]
        keys = {m[0] for m in F.medals_of(h)}
        self.assertTrue({"all_modules", "sat", "ten"} <= keys)

    def test_leaderboard(self):
        srv = FakeServer()
        rows = F.leaderboard("https://example/exec", srv.get)
        self.assertEqual(rows[0]["rank"], "Sottotenente")
        self.assertTrue(srv.url.endswith("?action=leaderboard"))


if __name__ == "__main__":
    unittest.main()
