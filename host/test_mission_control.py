"""MISSION CONTROL (v0.39.0): charge estimate, solar power, tiles painted with and without values."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from qt import QtWidgets  # noqa: E402

import mission_control as MC  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class MissionControlTests(unittest.TestCase):
    def test_charge_curve(self):
        self.assertEqual(MC.soc_percent(8.4, 2), 100)
        self.assertEqual(MC.soc_percent(5.5, 2), 0)
        self.assertAlmostEqual(MC.soc_percent(7.4, 2), 40, places=3)
        self.assertIsNone(MC.soc_percent("—"))
        self.assertLess(MC.soc_percent(7.0), MC.soc_percent(7.8))

    def test_solar_power(self):
        self.assertAlmostEqual(MC.solar_mw({"SB1_V": "5.000", "SB1_MA": 100, "SB3_V": "4.0", "SB3_MA": 50}), 700)
        self.assertEqual(MC.solar_mw({}), 0)

    def test_dashboard_paints(self):
        d = MC.Dashboard()
        d.resize(1600, 900)
        d.set_values({}, [])
        self.assertFalse(d.grab().isNull())
        v = {"BAT_V": "7.9", "BAT_MA": 120, "F_CARICATORE": "SI", "SUN": "SOLE", "OBC_TEMP_C": 21, "SB1_V": "5.1",
             "SB1_MA": 80, "CH1_MA": 30, "F_CH1": "ON", "F_CH2_SOVRACORR": "SI", "T_BAT1_RAW": 900}
        d.set_values(v, [(1000.0, dict(v)), (1060.0, dict(v, BAT_V="7.8"))])
        self.assertEqual(d.battery.values["_SOLAR_MW"], 5.1 * 80)
        self.assertFalse(d.grab().isNull())


if __name__ == "__main__":
    unittest.main()
