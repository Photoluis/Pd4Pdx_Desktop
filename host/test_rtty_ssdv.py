"""RTTY demodulator and SSDV packet receiver (no RF, no external tool)."""
import unittest

import numpy as np

import rtty
import ssdv_rx


def run_rtty(audio, **kw):
    r = rtty.Rtty(**kw)
    out = []
    for i in range(0, len(audio), 500):
        out += r.feed(audio[i:i + 500])
    return bytes(out), r


class RttyTests(unittest.TestCase):
    def test_text_auto_tones(self):
        msg = b"$$PDX1,123,12:34:56,41.1,16.8,1234*ABCD\n" * 3
        a = rtty.encode(msg, baud=300, mark=1800, space=1300)
        a = a + np.random.default_rng(1).normal(0, .05, len(a)).astype(np.float32)
        out, r = run_rtty(np.concatenate([np.zeros(6000, np.float32), a]), baud=300)
        self.assertAlmostEqual(r.mark, 1800, delta=15)
        self.assertAlmostEqual(r.space, 1300, delta=15)
        self.assertIn(msg[:40], out)

    def test_bauds_and_formats(self):
        for baud, bits, stop in ((50, 7, 2), (75, 8, 1.5), (600, 8, 2), (1200, 8, 1)):
            data = bytes(range(32, 127)) if bits == 7 else bytes(range(256))
            a = rtty.encode(data, baud=baud, bits=bits, stop=stop, mark=2000, space=1000 if baud > 300 else 1830)
            out, r = run_rtty(a, baud=baud, bits=bits, stop=stop, mark=2000, space=1000 if baud > 300 else 1830)
            self.assertIn(data, out, (baud, bits, stop))

    def test_reverse(self):
        data = b"REVERSE TEST 0123456789"
        a = rtty.encode(data, baud=100, mark=1200, space=1500)            # mark below space
        out, _ = run_rtty(a, baud=100, mark=1500, space=1200, reverse=True)
        self.assertIn(data, out)


class SsdvTests(unittest.TestCase):
    def test_callsign(self):
        for c in ("IZ7PDX", "PDX1", "M0ABC", "A"):
            self.assertEqual(ssdv_rx.decode_callsign(ssdv_rx.encode_callsign(c)), c)

    def test_packets_through_rtty(self):
        pk = [ssdv_rx.make_packet("PDX1", 7, i, 320, 240, bytes([i]) * 300, last=(i == 4)) for i in range(5)]
        stream = b"$$PDX1,1,10:00:00*1234\n" + b"".join(p + b"\x00\x00" for i, p in enumerate(pk) if i != 2)
        a = rtty.encode(stream, baud=600, mark=2000, space=1200)
        a = a + np.random.default_rng(2).normal(0, .08, len(a)).astype(np.float32)
        out, _ = run_rtty(a, baud=600, mark=2000, space=1200)
        rx = ssdv_rx.SsdvReceiver()
        ev = rx.feed(out)
        self.assertIn(("text", "$$PDX1,1,10:00:00*1234"), ev)
        img = rx.images[("PDX1", 7)]
        self.assertEqual((img.width, img.height, img.total), (320, 240, 5))
        self.assertEqual(sorted(img.good), [0, 1, 3, 4])
        self.assertEqual(img.missing(), [2])
        self.assertFalse(img.complete())

    def test_damaged_packet_kept_for_fec(self):
        good = ssdv_rx.make_packet("PDX1", 1, 0, 64, 64)
        bad = bytearray(ssdv_rx.make_packet("PDX1", 1, 1, 64, 64, last=True))
        bad[100] ^= 0xFF
        rx = ssdv_rx.SsdvReceiver()
        rx.feed(good + bytes(bad))
        img = rx.images[("PDX1", 1)]
        self.assertEqual((rx.ok, rx.bad), (1, 1))
        self.assertIn(1, img.packets)
        self.assertEqual(img.missing(), [1])


@unittest.skipUnless(ssdv_rx.ssdv_tool(), "ssdv not built (tools/build_ssdv.sh)")
class SsdvToolTests(unittest.TestCase):
    def test_jpeg_packets_rtty_and_back(self):
        import os
        import tempfile
        from PyQt5 import QtGui
        img = QtGui.QImage(320, 240, QtGui.QImage.Format_RGB888)
        img.fill(QtGui.QColor(30, 70, 170))
        with tempfile.TemporaryDirectory() as tmp:
            jpg = os.path.join(tmp, "a.jpg")
            self.assertTrue(img.save(jpg, "JPG", 85))
            data = ssdv_rx.encode_jpeg(jpg, "IZ7PDX", 9)
            pk = [data[i:i + 256] for i in range(0, len(data), 256)]
            self.assertEqual(ssdv_rx.parse(pk[0])["callsign"], "IZ7PDX")
            self.assertTrue(all(ssdv_rx.parse(p)["crc_ok"] for p in pk))
            bad = bytearray(data)
            bad[256 * 0 + 60] ^= 0x33                                     # one error: fixed by the RS of ssdv
            a = rtty.encode(bytes(bad), baud=600, mark=2000, space=1500)
            out, _ = run_rtty(a + np.random.default_rng(3).normal(0, .1, len(a)).astype(np.float32), baud=600)
            rx = ssdv_rx.SsdvReceiver()
            rx.feed(out)
            im = rx.images[("IZ7PDX", 9)]
            self.assertEqual(im.total, len(pk))
            self.assertEqual(len(im.packets), len(pk))
            res = ssdv_rx.rebuild_jpeg(im, tmp)
            self.assertTrue(res and os.path.getsize(res) > 500)
            q = QtGui.QImage(res)
            self.assertEqual((q.width(), q.height()), (320, 240))
            c = q.pixelColor(160, 120)
            self.assertLess(abs(c.blue() - 170) + abs(c.red() - 30), 30)


if __name__ == "__main__":
    unittest.main()
