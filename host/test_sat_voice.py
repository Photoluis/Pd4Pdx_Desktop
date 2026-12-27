"""v0.44.0: spoken alerts (Announcer, no audio) and priority of the satellites list."""
import datetime as dt
import unittest

import sat_voice as SV


def p(aos_min, dur_min=10, mx=45.0, base=None):
    base = base or dt.datetime(2026, 12, 27, 12, 0, 0)
    aos = base + dt.timedelta(minutes=aos_min)
    los = aos + dt.timedelta(minutes=dur_min)
    return (aos, aos + dt.timedelta(minutes=dur_min / 2), mx, los, 210.0, 30.0)


class AnnouncerTests(unittest.TestCase):
    T0 = dt.datetime(2026, 12, 27, 12, 0, 0)

    def st(self, el=-10.0, az=200.0):
        return {"az": az, "el": el, "rate_kms": 3.0, "alt_km": 420.0}

    def test_select(self):
        a = SV.Announcer()
        m = a.select("ISS", self.st(), [p(30)], self.T0)
        self.assertIn("Below the horizon", m)
        self.assertIn("30 minutes", m)
        self.assertIn("12 30 UTC", m)
        m = a.select("AO-73", self.st(23, 140), [p(-3)], self.T0)
        self.assertIn("AO 73. In view", m)
        self.assertIn("Loss of signal in 7 minutes", m)
        geo = {"az": 160, "el": 30, "rate_kms": 0.0, "alt_km": 35786}
        self.assertIn("Geostationary", a.select("QO-100", geo, [], self.T0))

    def test_pass_sequence(self):
        a = SV.Announcer()
        passes = [p(6), p(100)]
        a.select("ISS", self.st(), passes, self.T0)
        said = []
        t = self.T0
        while t < self.T0 + dt.timedelta(minutes=18):
            aos, tca, _mx, los = passes[0][:4]
            el = 20.0 if aos <= t <= los else -5.0
            said += a.step(self.st(el), passes, t, every_s=120)
            t += dt.timedelta(seconds=1)
        text = " | ".join(said)
        for want in ("Acquisition of signal in 5 minutes", "One minute to acquisition", "Ten seconds",
                     "Acquisition of signal. ISS is above", "Maximum elevation, 45", "One minute to loss",
                     "Loss of signal. Next pass at 13 40 UTC", "Azimuth 200, elevation 20"):
            self.assertIn(want, text)
        self.assertEqual(sum("Acquisition of signal in" in s for s in said), 1)     # once only
        self.assertEqual(sum(s.startswith("Loss of signal.") for s in said), 1)

    def test_selected_during_pass_no_old_alerts(self):
        a = SV.Announcer()
        passes = [p(-2)]
        a.select("ISS", self.st(15), passes, self.T0)
        said = a.step(self.st(15), passes, self.T0)
        self.assertFalse(any("Acquisition" in s for s in said))

    def test_pitch(self):
        import numpy as np
        x = np.sin(np.arange(22050) / 10).astype(np.float32)
        self.assertEqual(len(SV.shift_pitch(x, 1.1)), int(22050 / 1.1))
        self.assertEqual(SV.pick_voice("m2", ["Microsoft David Desktop"]), ("Microsoft David Desktop", 0.88))
        self.assertEqual(SV.pick_voice("f2", ["Microsoft Zira Desktop", "Microsoft Hazel Desktop"])[1], 1.0)


class PriorityTests(unittest.TestCase):
    def test_prio(self):
        import sat_window as SW
        self.assertEqual(SW.prio_of(5, None), "view")
        self.assertEqual(SW.prio_of(-5, 200), "5")
        self.assertEqual(SW.prio_of(-5, 600), "15")
        self.assertEqual(SW.prio_of(-5, 3000), "60")
        self.assertEqual(SW.prio_of(-5, 9000), "later")
        self.assertIsNone(SW.prio_of(-5, None))


if __name__ == "__main__":
    unittest.main()
