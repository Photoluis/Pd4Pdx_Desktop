import time
import unittest

import lmx2595 as L
import lmx_cw as C


class Morse(unittest.TestCase):
    def test_paris_is_50_units(self):
        self.assertEqual(sum(u for _o, u in C.elements("PARIS")) + 7, 50)
        self.assertAlmostEqual(C.duration_s("PARIS", 20), 43 * 0.06)

    def test_elements(self):
        self.assertEqual(C.elements("ET"), [(True, 1), (False, 3), (True, 3)])
        self.assertEqual(C.elements("E E"), [(True, 1), (False, 7), (True, 1)])
        self.assertEqual(C.elements("<AR>"), C.elements("+"))
        self.assertEqual(C.elements("~~"), [])


class Keyer(unittest.TestCase):
    def test_keys_on_the_emulator_and_ends_off(self):
        fake = L.FakeSerial()
        d = L.Usbdaalbfer("COMX", serial_factory=lambda *a, **k: fake)
        log = []
        orig = d.set_output
        d.set_output = lambda on: (log.append((round(time.monotonic(), 3), on)), orig(on))
        done = []
        t0 = time.monotonic()
        k = C.CwKeyer(d, "TEST", wpm=40, on_done=done.append).start()
        k.thread.join(5)
        took = time.monotonic() - t0
        self.assertEqual(done, [""])
        self.assertEqual(fake.outa, 0)
        ons = [on for _t, on in log]
        self.assertEqual(ons.count(True), 6)                      # T E S T = - . ... -
        self.assertAlmostEqual(took, C.duration_s("TEST", 40), delta=0.08)

    def test_stop_and_error_leave_the_output_off(self):
        fake = L.FakeSerial()
        d = L.Usbdaalbfer("COMX", serial_factory=lambda *a, **k: fake)
        k = C.CwKeyer(d, "VVV VVV VVV", wpm=20, repeat_s=1).start()
        time.sleep(0.2)
        k.stop()
        self.assertFalse(k.running())
        self.assertEqual(fake.outa, 0)

        class Broken:
            calls = []
            def set_output(self, on):
                self.calls.append(on)
                if on:
                    raise IOError("USB gone")
        b = Broken()
        k = C.CwKeyer(b, "E", wpm=20).start()
        k.thread.join(2)
        self.assertIn("USB gone", k.error)
        self.assertEqual(b.calls[-1], False)


if __name__ == "__main__":
    unittest.main()
