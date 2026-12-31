import unittest

import spectrum_rate as R


class Sensor(unittest.TestCase):
    def run_s(self, g, n, cpu=20, gpu=5, lag=.002, t0=0):
        for i in range(n):
            g.step(cpu, gpu, lag, t0 + i)
        return g.rate

    def test_quiet_pc_keeps_the_choice(self):
        for r in R.CHOICES:
            self.assertEqual(self.run_s(R.Governor(r), 60), r)

    def test_overload_lowers_step_by_step(self):
        for kw in ({"cpu": 98}, {"gpu": 100}, {"lag": .2}):
            g = R.Governor(10)
            self.assertEqual(self.run_s(g, 3, **kw), 8)
            self.assertEqual(self.run_s(g, 60, **kw), 2)          # never below the minimum
            self.assertTrue(g.lowered)

    def test_a_short_peak_does_nothing(self):
        g = R.Governor(8)
        for i in range(30):
            g.step(99 if i % 3 == 0 else 20, 5, .002, i)
        self.assertEqual(g.rate, 8)

    def test_comes_back_and_waits_longer_when_it_was_too_much(self):
        g = R.Governor(4)
        self.run_s(g, 3, cpu=99)
        self.assertEqual(g.rate, 3)
        self.run_s(g, 15, t0=10)
        self.assertEqual(g.rate, 4)
        self.run_s(g, 3, cpu=99, t0=30)
        self.assertEqual((g.rate, g.wait_up), (3, 30))

    def test_off_or_unknown(self):
        self.assertEqual(self.run_s(R.Governor(10, adapt=False), 20, cpu=100), 10)
        self.assertEqual(self.run_s(R.Governor(6), 20, cpu=None, gpu=None), 6)
        self.assertEqual(R.Governor(77).rate, R.DEFAULT)


if __name__ == "__main__":
    unittest.main()
