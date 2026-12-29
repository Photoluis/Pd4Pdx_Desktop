"""v0.56.0: SSTV QSO assistant (callsigns from OCR text, QSO texts) and QR gallery."""
import os
import tempfile
import unittest

import sstv_qso as Q


class CallsignTests(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(Q.callsigns(["CQ DE PY1QRZ"])[0], "PY1QRZ")

    def test_ocr_mixups(self):
        self.assertEqual(Q.callsigns(["CQ DE PYIQRZ", "GG87 RSV 595"])[0], "PY1QRZ")
        self.assertEqual(Q.callsigns(["HA8UM SSTV"])[0], "HA8UM")
        self.assertEqual(Q.callsigns(["IQ7GC DE DLOABC"], own="IQ7GC")[0], "DL0ABC")

    def test_own_and_words_excluded(self):
        c = Q.callsigns(["IQ7GC DE EA4XYZ/P TNX QSO 73 SSTV QO100 PD120"], own="IQ7GC")
        self.assertEqual(c, ["EA4XYZ"])

    def test_after_de_first(self):
        self.assertEqual(Q.callsigns(["G4ABC WORKED", "CQ DE 2E0XYZ"])[0], "2E0XYZ")

    def test_nothing(self):
        self.assertEqual(Q.callsigns(["HELLO WORLD 2026", "GOOD LUCK"]), [])

    def test_texts(self):
        self.assertEqual(Q.qso_texts("cq", "iq7gc", "jn61fv"), ("CQ DE IQ7GC", "JN61FV"))
        self.assertEqual(Q.qso_texts("reply", "IQ7GC", his_call="py1qrz"), ("PY1QRZ DE IQ7GC", "UR RSV 595"))
        self.assertEqual(Q.qso_texts("final", "IQ7GC", his_call="PY1QRZ"), ("PY1QRZ DE IQ7GC", "TNX QSO 73"))
        self.assertIsNone(Q.qso_texts("free", "IQ7GC"))


class QrGalleryTests(unittest.TestCase):
    def test_add_rename_remove(self):
        d = tempfile.mkdtemp()
        src = os.path.join(d, "my qsl.png")
        with open(src, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
        g = Q.QrGallery(os.path.join(d, "qr"))
        k = g.add(src, "QSL page")
        self.assertTrue(g.path(k).exists())
        self.assertEqual(Q.QrGallery(os.path.join(d, "qr")).list(), [(k, "QSL page")])
        g.rename(k, "QRZ.com")
        self.assertEqual(Q.QrGallery(os.path.join(d, "qr")).items[k], "QRZ.com")
        g.remove(k)
        self.assertEqual(Q.QrGallery(os.path.join(d, "qr")).list(), [])
        with self.assertRaises(ValueError):
            g.add(os.path.join(d, "x.txt"), "no")


if __name__ == "__main__":
    unittest.main()
