import unittest

import lmx2595 as L


class SynthMath(unittest.TestCase):
    def test_state_read_from_the_real_board(self):
        # 21/12/2026 read-only probe of the user's board: reference 10 MHz (firmware default), 10 MHz programmed:
        # R36 = 384 (N), R75 CHDIV 17 (= /768), R9 OSC_2X 1
        s = L.synth(10_000_000, 10_000_000)
        self.assertEqual((s["n"], s["divider"], s["pfd_hz"]), (384, 768, 20_000_000))
        self.assertAlmostEqual(s["out_hz"], 10_000_000, places=3)

    def test_resolution_and_error(self):
        for f in (2_400_250_000, 5_760_100_000, 10_368_100_000, 10_489_750_000, 24_048_200_000 // 2):
            s = L.synth(f, 100_000_000)
            self.assertLessEqual(abs(s["error_hz"]), s["step_hz"] / 2 + 1e-6, f)
        self.assertAlmostEqual(L.synth(10_368_000_000, 100_000_000)["step_hz"], 100.0)      # VCO direct, PFD 100 MHz
        self.assertAlmostEqual(L.synth(2_400_000_000, 100_000_000)["step_hz"], 25.0)        # /4
        self.assertEqual(L.pfd_hz(100_000_000, 54), 200_000_000)                            # 5.4 doubles below 130
        self.assertEqual(L.pfd_hz(100_000_000, 51), 100_000_000)

    def test_doubler_and_limits(self):
        s = L.synth(18_000_000_000, 100_000_000)
        self.assertTrue(s["doubler"])
        self.assertAlmostEqual(s["out_hz"], 18e9, delta=s["step_hz"])
        with self.assertRaises(ValueError):
            L.synth(19_500_000_000, 100_000_000)
        with self.assertRaises(ValueError):
            L.synth(5_000_000, 100_000_000)

    def test_power_steps_round_trip(self):
        for level in range(32):
            self.assertEqual(L.level_for_dbatt(L.dbatt_for_level(level)), level)
        self.assertEqual(L.dbatt_for_level(31), 0)

    def test_transverter(self):
        lo = 8_000_000_000
        for side in L.SIDES:
            rf = 10_368_100_000 if side != "if_minus_lo" else 2_000_000_000
            self.assertEqual(L.rf_from_if(L.if_from_rf(rf, lo, side), lo, side), rf)
        self.assertEqual(L.if_from_rf(10_368_100_000, 8_000_000_000, "sum"), 2_368_100_000)


class Protocol(unittest.TestCase):
    def dev(self, **kw):
        self.fake = L.FakeSerial(**kw)
        return L.Usbdaalbfer("COMX", serial_factory=lambda *a, **k: self.fake)

    def test_identify_and_settings_never_switch_the_output_on(self):
        d = self.dev()
        self.assertEqual(d.identify(), (51, L.DEV_LMX2595))
        d.set_reference(100_000_000)
        with self.assertRaises(L.LmxError):              # powered down (as SATSAGEN leaves it): no lock
            d.set_frequency(10_368_100_250)
        d.power_down(False)
        d.set_xo_correction(-120)
        d.set_frequency(10_368_100_250)
        d.set_level(20)
        self.assertEqual(self.fake.ref_hz, 100_000_000)
        self.assertEqual((self.fake.fkhz, self.fake.fhz), (10_368_100, 250))
        self.assertEqual(self.fake.xo, -120)
        self.assertEqual(L.level_for_dbatt(self.fake.dbatt), 20)
        self.assertEqual(self.fake.outa, 0)
        self.assertFalse(d.output_enabled())
        self.assertEqual(d.read_reg(0x100), (True, 10_368_100))
        d.set_output(True)
        self.assertTrue(d.output_enabled())
        d.close()                                      # close switches the output off
        self.assertEqual(self.fake.outa, 0)
        self.assertTrue(self.fake.closed)

    def test_32bit_byte_order(self):
        for v in (0, 1, 0x12345678, 10_368_100, 0xFFFFFFFF):
            self.assertEqual(L.from_u32(L.u32(v)), v)
        self.assertEqual(L.u32(0x11223344), bytes([0x22, 0x11, 0x44, 0x33]))

    def test_errors(self):
        d = self.dev(fail_freq=True)
        d.identify()
        d.set_reference(100_000_000)
        with self.assertRaises(L.LmxError):
            d.set_frequency(10_000_000_000)
        with self.assertRaises(ValueError):
            d.set_frequency(25_000_000_000)
        other = L.Usbdaalbfer("COMZ", serial_factory=lambda *a, **k: L.FakeSerial(device=2))
        other.identify()
        self.assertFalse(other.is_lmx2595())

    def test_no_answer(self):
        class Mute(L.FakeSerial):
            def write(self, data):
                pass
        d = L.Usbdaalbfer("COMM", serial_factory=lambda *a, **k: Mute())
        with self.assertRaises(L.LmxError):
            d.identify()



class MixerTests(unittest.TestCase):
    def test_check(self):
        self.assertEqual(L.mixer_check(10_368_200_000, 7_968_000_000, 2_400_200_000), [])
        self.assertTrue(L.mixer_check(2_400_000_000, 5_000_000_000, 2_600_000_000))     # RF below 4 GHz
        self.assertTrue(L.mixer_check(5_760_000_000, 3_360_000_000, 2_400_000_000))     # LO below 4 GHz

    def test_plans_6cm_from_2400(self):
        plans = L.mixer_plans(5_760_200_000, [2_400_200_000])
        self.assertEqual(len(plans), 1)                     # LO 3360 is outside: only LO - IF = 8160.4, inverted
        self.assertEqual(plans[0]["lo"], 8_160_400_000)
        self.assertTrue(plans[0]["inverted"])

    def test_plans_3cm(self):
        plans = L.mixer_plans(10_368_200_000, [432_200_000, 2_400_200_000])
        self.assertFalse(plans[0]["inverted"])
        self.assertEqual(plans[0]["lo"], 7_968_000_000)    # image farthest away first

if __name__ == "__main__":
    unittest.main()
