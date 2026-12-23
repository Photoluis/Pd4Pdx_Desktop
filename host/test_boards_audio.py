"""v0.5.5: boards recognised by the USB serial number (MAC) without opening the port; audio meter levels."""
import time
import unittest
from types import SimpleNamespace as NS

import numpy as np

import audio_meter
import boards


def fake(device, vid, serial, desc="USB"):
    return NS(device=device, vid=vid, serial_number=serial, description=desc)


class BoardsTests(unittest.TestCase):
    PORTS = [fake("COM14", 0x303A, "3C:DC:75:00:00:01"), fake("COM11", 0x303A, "7C:E8:B1:00:00:02"),
             fake("COM9", 0x0456, "PLUTO"), fake("COM8", 0x1A86, None, "CH343")]

    def test_scan_keeps_esp_ports_and_known_chips(self):
        ports = boards.scan({"3C:DC:75:00:00:01": "esp32c5"}, self.PORTS)
        self.assertEqual([p.device for p in ports], ["COM11", "COM14", "COM8"])     # no Pluto
        self.assertEqual(boards.port_of(ports, "esp32c5").device, "COM14")
        self.assertIsNone(boards.port_of(ports, "esp32c3"))                          # unknown until identified
        self.assertEqual(ports[2].key, "COM8")                                        # bridge without serial

    def test_known_round_trip(self):
        class Store(dict):
            def value(self, k, d=None):
                return self.get(k, d)

            def setValue(self, k, v):
                self[k] = v
        s = Store()
        boards.save_known(s, {"7C:E8:B1:00:00:02": "esp32c3", "X": "bogus"})
        self.assertEqual(boards.load_known(s), {"7C:E8:B1:00:00:02": "esp32c3"})
        self.assertEqual(boards.load_known(None), {})


class MeterTests(unittest.TestCase):
    def test_peak_db(self):
        block = np.array([[16384, -32767], [0, 100]], dtype=np.int16)
        left, right = audio_meter.peak_db(block)
        self.assertAlmostEqual(left, -6.02, places=1)
        self.assertAlmostEqual(right, 0.0, places=1)
        self.assertEqual(audio_meter.peak_db(np.zeros((10, 2), np.int16)), [audio_meter.DB_MIN] * 2)

    def test_reader_with_a_test_tone(self):
        r = audio_meter.LevelReader("lavfi", "aevalsrc=0.5*sin(2*PI*1000*t)|0.5*sin(2*PI*1000*t):s=48000:d=2")
        r.start()
        t0 = time.time()
        while time.time() - t0 < 10 and not r.stamp:
            time.sleep(0.05)
        r.stop()
        self.assertTrue(r.stamp, r.error)
        for lv in r.levels:
            self.assertAlmostEqual(lv, -6.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
