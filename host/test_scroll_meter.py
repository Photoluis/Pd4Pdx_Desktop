import unittest

import scroll_meter as M


class Meter(unittest.TestCase):
    def run_rows(self, step, expected, seconds=20, n=1):
        t = [100.0]
        m = M.ScrollMeter(clock=lambda: t[0])
        for _ in range(int(seconds / step)):
            m.add(n, expected)
            t[0] += step
        return m, t

    def test_steady_is_full(self):
        for step, exp, n in ((.25, 4.0, 1), (.1, 20.0, 2)):
            m, _t = self.run_rows(step, exp, n=n)
            self.assertGreaterEqual(m.value()[1], 95)

    def test_slow_is_red(self):
        m, _t = self.run_rows(.4, 4.0)
        rate, pct = m.value()
        self.assertAlmostEqual(rate, 2.5, delta=.3)
        self.assertLess(pct, M.LOW)
        self.assertEqual(M.color(pct), "#ff5050")

    def test_scan_has_no_percentage(self):
        m, _t = self.run_rows(1.0, None)
        self.assertIsNone(m.value()[1])

    def test_start_and_stop(self):
        m, t = self.run_rows(.25, 4.0, seconds=1)
        self.assertIsNone(m.value())
        m, t = self.run_rows(.25, 4.0)
        t[0] += M.GAP_S + 1
        self.assertIsNone(m.value())


if __name__ == "__main__":
    unittest.main()
