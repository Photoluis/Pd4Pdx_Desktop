"""v0.49.0: order and timing of the TX AUTO (no Qt, no clock)."""
import unittest

from sstv_playlist import AutoPlan, GAP_S


class AutoPlanTests(unittest.TestCase):
    def test_one_cycle(self):
        p = AutoPlan(["a", "b", "c"], 60)
        got = [p.take(t) for t in (0, 30, 60, 120)]
        self.assertEqual(got, ["a", None, "b", "c"])
        self.assertTrue(p.done())
        self.assertIsNone(p.take(1000))

    def test_loop_n_cycles(self):
        p = AutoPlan(["a", "b"], 60, loop=True, cycles=3)
        got = [p.take(i * 60) for i in range(8)]
        self.assertEqual(got, ["a", "b"] * 3 + [None, None])
        self.assertEqual(p.sent, 6)

    def test_loop_forever(self):
        p = AutoPlan(["a"], 60, loop=True, cycles=0)
        for i in range(50):
            self.assertEqual(p.take(i * 60), "a")
        self.assertFalse(p.done())

    def test_long_transmission_waits_only_the_gap(self):
        p = AutoPlan(["a", "b"], 60)
        p.take(0)
        p.ended(110)                     # the picture lasted 110 s: longer than the interval
        self.assertFalse(p.due(110))
        self.assertTrue(p.due(110 + GAP_S))

    def test_short_transmission_keeps_the_interval(self):
        p = AutoPlan(["a", "b"], 60)
        p.take(0)
        p.ended(40)
        self.assertFalse(p.due(59))
        self.assertTrue(p.due(60))

    def test_position_and_minimum_interval(self):
        p = AutoPlan(["a", "b", "c"], 1, loop=True, cycles=2)
        self.assertEqual(p.every_s, 10.0)
        p.take(0)
        self.assertEqual(p.position(), (2, 3, 1, 2))


if __name__ == "__main__":
    unittest.main()
