"""v0.53.0: rotator motion and alarms (STALLED / BLOCKED / SLOW), simulated positions only."""
import unittest

import rotor_motion as M


def run(motion, t0, t1, pos_fn, dt):
    """Feed positions az(t) from t0 to t1 every dt; returns all alarms raised."""
    out, t = [], t0
    while t <= t1 + 1e-9:
        out += motion.feed(t, pos_fn(t), None)
        t += dt
    return out


class MotionTests(unittest.TestCase):
    def normal(self, dt):
        m = M.Motion()
        m.goto(0.0, 60.0, None, 20.0, None)
        al = run(m, 0.0, 70.0, lambda t: min(60.0, 20.0 + 0.8 * max(0.0, t - 1.0)), dt)
        return m, al

    def test_normal_move_fast_reports(self):
        m, al = self.normal(0.1)
        self.assertEqual(al, [])
        self.assertIsNone(m.az.move)
        self.assertAlmostEqual(m.az.learned[-1], 0.8, delta=0.05)

    def test_normal_move_reports_every_2s(self):
        m, al = self.normal(2.0)
        self.assertEqual(al, [])
        self.assertAlmostEqual(m.az.learned[-1], 0.8, delta=0.1)

    def test_speed_direction_and_eta(self):
        m = M.Motion()
        m.goto(0.0, 100.0, None, 20.0, None)
        run(m, 0.0, 10.0, lambda t: 20.0 + 2.0 * t, 0.1)
        self.assertAlmostEqual(m.az.speed, 2.0, delta=0.05)
        self.assertEqual(m.az.direction(), "CW")
        self.assertAlmostEqual(m.az.eta(40.0), 30.0, delta=1.0)
        m2 = M.Motion()
        run(m2, 0.0, 5.0, lambda t: 50.0 - 1.0 * t, 0.2)
        self.assertEqual(m2.az.direction(), "CCW")

    def test_stalled_at_start(self):
        m = M.Motion()
        m.goto(0.0, 90.0, None, 10.0, None)
        al = run(m, 0.0, 12.0, lambda t: 10.0, 0.5)
        self.assertEqual(al, [("AZ", "STALLED")])           # told once only

    def test_blocked_half_way(self):
        m = M.Motion()
        m.goto(0.0, 90.0, None, 10.0, None)
        al = run(m, 0.0, 40.0, lambda t: 10.0 + 0.8 * min(t, 20.0), 0.25)
        self.assertEqual(al, [("AZ", "BLOCKED")])
        self.assertEqual(m.az.alert, "BLOCKED")
        self.assertEqual(m.az.speed, 0.0)

    def test_slow(self):
        m = M.Motion()
        m.az.learned.extend([2.0, 2.0, 2.1])
        m.goto(0.0, 120.0, None, 0.0, None)
        al = run(m, 0.0, 20.0, lambda t: 0.6 * t, 0.2)       # 0.6 deg/s, usually 2.0
        self.assertEqual(al, [("AZ", "SLOW")])

    def test_wrap_through_north(self):
        m = M.Motion()
        m.goto(0.0, 20.0, None, 350.0, None)
        al = run(m, 0.0, 30.0, lambda t: (350.0 + 1.0 * t) % 360.0, 0.5)
        self.assertEqual(al, [])
        self.assertIsNone(m.az.move)

    def test_stop_clears(self):
        m = M.Motion()
        m.goto(0.0, 90.0, None, 10.0, None)
        run(m, 0.0, 10.0, lambda t: 10.0, 0.5)
        m.stop()
        self.assertEqual(m.alerts(), [])
        self.assertEqual(run(m, 10.5, 20.0, lambda t: 10.0, 0.5), [])


if __name__ == "__main__":
    unittest.main()
