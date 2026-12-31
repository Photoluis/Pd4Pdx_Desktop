"""v0.77.0: stations in the same locator, and ESP32 as TX tile outside DVB-S2. No RF, no hardware."""
import os
import unittest
from unittest import mock
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import packet_tx
import tropo
import tx_board


class Near(unittest.TestCase):
    def test_same_square(self):
        n = tropo.near("JN61FV", "jn61fv")
        self.assertTrue(n["same"])
        self.assertEqual(n["km"], 9)                                   # 4.6 x 6.9 km: diagonal 8.4
        self.assertTrue(tropo.near("JN61FV", "JN61FV55")["same"])       # the shorter one says where: not enough
        self.assertEqual(tropo.near("JN61FV55", "JN61FV55")["km"], 1)

    def test_told_apart(self):
        self.assertIsNone(tropo.near("JN61FV", "JN61GV"))
        self.assertIsNone(tropo.near("JN61FV00", "JN61FV99"))
        n = tropo.near("JN61FV55", "JN61FV56")
        self.assertFalse(n["same"])
        self.assertEqual(n["km"], 2)
        self.assertTrue(tropo.near("JN61FV99", "JN61GV09") is not None)  # across the edge of the square

    def test_bad(self):
        self.assertRaises(ValueError, tropo.near, "", "JN61FV")

    def test_log_without_azimuth(self):
        t = tropo.utc_now()
        self.assertIsNone(tropo.make_qso("N1CALL", "JN61FV", "JN61FV", t)["ant_az"])
        self.assertIsNotNone(tropo.make_qso("N1CALL", "JN63GV", "JN61FV", t)["ant_az"])


class Board(unittest.TestCase):
    def test_refused(self):
        said = []
        for b in tx_board.ESP32:
            with mock.patch.multiple(tx_board, BOARD=lambda b=b: b, SHOW=said.append):
                for k in ("pluto", "plutoplus", "hackrf", "file"):
                    self.assertTrue(tx_board.refused(k, "VOICE"))
                for k in ("audio", "lmx", "file"):
                    self.assertFalse(tx_board.refused(k, "CW"))
                self.assertTrue(tx_board.refused("none", "CW"))
        self.assertIn("ESP32-C3", said[0])

    def test_other_tiles_and_alone(self):
        self.assertFalse(tx_board.refused("pluto", "VOICE"))
        with mock.patch.object(tx_board, "BOARD", lambda: "pluto"):
            self.assertFalse(tx_board.refused("pluto", "VOICE"))

    def test_digipeater_sends_nothing(self):
        made = []
        with mock.patch.multiple(tx_board, BOARD=lambda: "esp32s3", SHOW=self.fail):
            self.assertFalse(packet_tx.PacketSender("pluto", 144.8, -10, make_sender=lambda *a, **k: made.append(1)).send(b"x"))
        self.assertEqual(made, [])


if __name__ == "__main__":
    unittest.main()
