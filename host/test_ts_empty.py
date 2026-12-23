import unittest

import rx_s2


def packet(pid, payload=b""):
    """One TS packet: payload only; the PAT (PID 0) starts a section (payload_unit_start)."""
    start = 0x40 if pid == 0 else 0x00
    return bytes([0x47, start | (pid >> 8), pid & 0xFF, 0x10]) + (payload + bytes(184))[:184]


def judge(packets):
    info = rx_s2.TsInfo()
    info.feed(b"".join(packets))
    info.win_t -= info.WINDOW_S                    # close the window now
    info.check_window()
    return info.empty


class EmptyStreamTest(unittest.TestCase):
    """11/12: a station on air with the F5OEO filler only (PID 0x1FFE, "F5OEO" + counter bytes): LOCK, TS, no program."""

    def test_f5oeo_filler(self):
        self.assertEqual(judge([packet(0x1FFE, b"F5OEO\t\n\x0b\x0c")] * 300), "f5oeo")

    def test_null_packets(self):
        self.assertEqual(judge([packet(0x1FFF)] * 300), "filler")

    def test_normal_ts_with_pat(self):
        pat = packet(0, bytes([0, 0x00, 0xB0, 0x0D, 0, 1, 0xC1, 0, 0, 0, 1, 0xE1, 0x00, 0, 0, 0, 0]))
        self.assertEqual(judge([pat] + [packet(0x100, b"\x00\x00\x01\xe0")] * 150 + [packet(0x1FFF)] * 150), "")

    def test_too_few_packets(self):
        self.assertEqual(judge([packet(0x1FFE, b"F5OEO")] * 20), "")


if __name__ == "__main__":
    unittest.main()
