import unittest

import rx_s2
import sounds


class SoundsTest(unittest.TestCase):
    def test_lengths_as_pd4pdx(self):
        # TIC 35 ms, SOFFIO 90 ms, TRE TONI 3 x (160 + 20) ms at 22050 Hz, 16 bit
        self.assertEqual(len(sounds.synth(8)), int(22050 * .035) * 2)
        self.assertEqual(len(sounds.synth(6)), int(22050 * .09) * 2)
        self.assertEqual(len(sounds.synth(3)), 3 * (int(22050 * .16) + int(22050 * .02)) * 2)

    def test_volume_zero_is_silent(self):
        self.assertEqual(set(sounds.synth(1, 0)), {0})

    def test_wav_header(self):
        w = sounds.wav_bytes(sounds.synth(1))
        self.assertEqual(w[:4], b"RIFF")
        self.assertEqual(w[8:16], b"WAVEfmt ")


class TsInfoTest(unittest.TestCase):
    @staticmethod
    def packet(pid, section):
        body = bytes([0]) + section                          # pointer field
        return bytes([0x47, 0x40 | (pid >> 8), pid & 0xFF, 0x10]) + body + b"\xff" * (184 - len(body))

    def test_sdt_and_pmt(self):
        name, prov = b"A71A", b"QARS"
        desc = bytes([0x48, 3 + len(prov) + len(name), 0x01, len(prov)]) + prov + bytes([len(name)]) + name
        svc = bytes([0x00, 0x01, 0xFC, 0x80, len(desc)]) + desc
        body = bytes([0x00, 0x01, 0xC1, 0, 0, 0x00, 0x01, 0xFF]) + svc + b"\0\0\0\0"
        sdt = bytes([0x42, 0xF0, len(body)]) + body
        pat_body = bytes([0x00, 0x01, 0xC1, 0, 0, 0x00, 0x01, 0xE1, 0x00]) + b"\0\0\0\0"
        pat = bytes([0x00, 0xB0, len(pat_body)]) + pat_body
        es = bytes([0x1B, 0xE1, 0x00, 0xF0, 0x00, 0x03, 0xE1, 0x01, 0xF0, 0x00])
        pmt_body = bytes([0x00, 0x01, 0xC1, 0, 0, 0xE1, 0x00, 0xF0, 0x00]) + es + b"\0\0\0\0"
        pmt = bytes([0x02, 0xB0, len(pmt_body)]) + pmt_body
        info = rx_s2.TsInfo()
        info.feed(self.packet(0x11, sdt) + self.packet(0, pat) + self.packet(0x100, pmt))
        self.assertEqual((info.provider, info.name), ("QARS", "A71A"))
        self.assertEqual((info.video, info.audio), ("H.264", "MPEG audio"))


if __name__ == "__main__":
    unittest.main()
