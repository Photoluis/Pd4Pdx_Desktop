"""Satellite pictures (v0.37.0): checks, conversion, user folder with credits, lookup order. Temporary folders only."""
import os
import pathlib
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from qt import QtGui, QtWidgets as W  # noqa: E402

APP = W.QApplication.instance() or W.QApplication([])

import sat_img_window as S  # noqa: E402
import source_info as si  # noqa: E402


def picture(folder, name, w, h, fmt="PNG"):
    img = QtGui.QImage(w, h, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor("#4060a0"))
    f = pathlib.Path(folder) / name
    img.save(str(f), fmt)
    return f


class SatImgTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.user = self.dir / "user"
        self.old = os.environ.get("PD4PDX_SAT_IMG")
        os.environ["PD4PDX_SAT_IMG"] = str(self.user)        # searched first, like the user's folder

    def tearDown(self):
        if self.old is None:
            os.environ.pop("PD4PDX_SAT_IMG", None)
        else:
            os.environ["PD4PDX_SAT_IMG"] = self.old
        self.tmp.cleanup()

    def test_rules(self):
        self.assertTrue(S.check_image(picture(self.dir, "a.png", 300, 300))[1])          # too small
        self.assertTrue(S.check_image(picture(self.dir, "b.png", 3000, 600))[1])         # 5:1
        img, err, warn = S.check_image(picture(self.dir, "c.png", 800, 600))
        self.assertFalse(err)
        self.assertTrue(warn)
        img, err, warn = S.check_image(picture(self.dir, "d.jpg", 2400, 1600, "JPG"))
        self.assertFalse(err or warn)
        (self.dir / "e.gif").write_bytes(b"GIF89a")
        self.assertTrue(S.check_image(self.dir / "e.gif")[1])

    def test_square_and_weight(self):
        img = S.check_image(picture(self.dir, "d.png", 3000, 1500))[0]
        sq = S.to_square(img)
        self.assertEqual((sq.width(), sq.height()), (S.OUT_SIDE, S.OUT_SIDE))
        self.assertEqual(sq.pixelColor(500, 50).name(), S.MATTE)          # matte above, not cropped
        self.assertLessEqual(len(S.jpeg_bytes(sq)), S.OUT_MAX_KB * 1024)

    def test_save_find_credit_remove(self):
        img = S.check_image(picture(self.dir, "p.png", 1200, 1200))[0]
        cr = {"asset_type": "PHOTO", "author": "A. Author", "license": "CC BY 4.0", "license_url": "u",
              "source_page": "s"}
        path = S.save_user_image("ISS", img, cr, self.user)
        self.assertEqual(si.photo_path("ISS"), path)                    # wins over the program's ISS
        self.assertIn("A. Author", si.credit_line(si.photo_credit("ISS", path)))
        S.save_user_image("ISS", img, cr, self.user)                     # saved again: still one file, one credit
        self.assertEqual(len(S.read_credits(self.user)), 1)
        self.assertEqual(S.remove_user_image("ISS", self.user), 1)
        self.assertNotEqual(si.photo_path("ISS"), path)
        self.assertEqual(S.read_credits(self.user), [])

    def test_placeholders_ignored(self):
        ph = self.user / "optional-placeholders"
        ph.mkdir(parents=True)
        picture(ph, "QO-100.jpg", 500, 500, "JPG")
        self.assertEqual(si.photo_path("QO-100").parent.name, "sat_img")          # the program's, not the placeholder
        ok = self.user / "images" / "photos"
        ok.mkdir(parents=True)
        f = picture(ok, "QO-100.jpg", 500, 500, "JPG")
        self.assertEqual(si.photo_path("QO-100"), f)


if __name__ == "__main__":
    unittest.main()
