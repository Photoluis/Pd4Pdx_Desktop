import unittest

import rotor_limits as RL


class LimitTests(unittest.TestCase):
    def test_full_range_untouched(self):
        lim = RL.Limits()
        self.assertTrue(lim.az_full())
        self.assertEqual(lim.clamp(359.0, 45.0), (359.0, 45.0, False))

    def test_arc_and_clamp(self):
        lim = RL.Limits(20, 340, 0, 80)
        self.assertEqual(lim.clamp(10.0, 85.0), (20.0, 80.0, True))       # 10 nearer AZ MIN, EL to 80
        self.assertEqual(lim.clamp(350.0, None)[0], 340.0)               # nearer AZ MAX
        self.assertEqual(lim.clamp(180.0, 10.0), (180.0, 10.0, False))

    def test_arc_across_north(self):
        lim = RL.Limits(300, 60)
        self.assertAlmostEqual(lim.arc(), 120.0)
        self.assertTrue(lim.az_ok(10.0))
        self.assertFalse(lim.az_ok(180.0))
        self.assertEqual(lim.clamp(100.0)[0], 60.0)
        self.assertEqual(lim.clamp(250.0)[0], 300.0)

    def test_plan_off_and_short(self):
        lim = RL.Limits()
        self.assertEqual(RL.plan(lim, 100, 0, 300, 0, 10, "off"), [(300, 0)])
        self.assertEqual(RL.plan(lim, 100, 0, 105, 0, 10, "always"), [(105, 0)])

    def test_plan_always_ramps_both_ends(self):
        lim = RL.Limits()
        pts = RL.plan(lim, 100.0, None, 200.0, None, 10, "always")
        self.assertEqual(pts[-1], (200.0, None))
        azs = [p[0] for p in pts]
        self.assertEqual(azs, sorted(azs))                               # one direction, no detour
        self.assertAlmostEqual(azs[0], 102.5)                            # first step = 1/4 of the ramp
        self.assertAlmostEqual(azs[-2], 198.5)                           # last step = 15 % of the ramp
        steps = [b - a for a, b in zip([100.0] + azs, azs)]
        self.assertGreater(max(steps), 50)                               # the long middle step

    def test_plan_limits_mode_only_near_a_limit(self):
        lim = RL.Limits(20, 340)
        self.assertEqual(len(RL.plan(lim, 100, None, 200, None, 10, "limits")), 1)   # middle of the arc
        pts = RL.plan(lim, 100, None, 335, None, 10, "limits")                       # arrives at the stop
        self.assertGreater(len(pts), 1)
        self.assertTrue(all(lim.az_ok(a) for a, _ in pts))

    def test_plan_across_north_never_in_dead_zone(self):
        lim = RL.Limits(300, 60)
        pts = RL.plan(lim, 310.0, None, 50.0, None, 10, "always")
        self.assertTrue(all(lim.az_ok(a) for a, _ in pts))
        self.assertEqual(pts[-1][0], 50.0)

    def test_driver(self):
        d = RL.RampDriver()
        first = d.start([(10.0, None), (50.0, None), (60.0, None)], 0.0)
        self.assertEqual(first, (10.0, None))
        self.assertIsNone(d.feed(1.0, 5.0, None))
        self.assertEqual(d.feed(2.0, 9.0, None), (50.0, None))
        self.assertIsNone(d.feed(3.0, 20.0, None))
        self.assertEqual(d.feed(100.0, 20.0, None), (60.0, None))        # time-out: the next anyway
        self.assertFalse(d.active())


if __name__ == "__main__":
    unittest.main()
