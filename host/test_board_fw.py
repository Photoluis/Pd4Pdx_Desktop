"""v0.48.1: firmware check of the ESP32-S3 / ESP32-C5 tile (fake links, no port is opened)."""
import unittest

import board_fw


class FakeSerial:
    closed = False

    def close(self):
        FakeSerial.closed = True


def link_of(chip):
    class L:
        def __init__(self, _device):
            self.chip = chip
            self.s = FakeSerial()
    return L


def no_answer(_device):
    raise SystemExit("the ESP does not answer INFO")


def busy(_device):
    raise OSError("access denied")


class BoardFwTests(unittest.TestCase):
    def test_ok(self):
        FakeSerial.closed = False
        self.assertEqual(board_fw.probe("COMX", "esp32c5", link_of("ESP32C5"))[0], "ok")
        self.assertTrue(FakeSerial.closed)
        self.assertEqual(board_fw.advice("esp32c5", "ok"), "")

    def test_other_chip(self):
        st, d = board_fw.probe("COMX", "esp32s3", link_of("ESP32C3"))
        self.assertEqual((st, d), ("other_chip", "ESP32C3"))

    def test_no_answer_points_to_the_firmware_and_repo(self):
        st, d = board_fw.probe("COMX", "esp32s3", no_answer)
        self.assertEqual(st, "no_answer")
        t = board_fw.advice("esp32s3", st, d)
        self.assertIn("firmware_s3/", t)
        self.assertIn(board_fw.REPOS["esp32s3"], t)

    def test_busy(self):
        self.assertEqual(board_fw.probe("COMX", "esp32c5", busy)[0], "busy")


if __name__ == "__main__":
    unittest.main()
