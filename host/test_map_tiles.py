"""Online map tiles (v0.48.0): Web Mercator arithmetic and the tile store with a fake server (no network)."""
import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from qt import QtCore, QtGui, QtWidgets  # noqa: E402

import map_tiles as M  # noqa: E402


def png(color):
    img = QtGui.QImage(256, 256, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor(color))
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


class MercatorTests(unittest.TestCase):
    def test_round_trip(self):
        for lat, lon in ((41.9, 12.5), (-33.9, 151.2), (0.0, 0.0), (60.1, -45.3)):
            for z in (3, 10, 17):
                self.assertAlmostEqual(M.y_to_lat(M.lat_to_y(lat, z), z), lat, places=6)
                self.assertAlmostEqual(M.x_to_lon(M.lon_to_x(lon, z), z), lon, places=6)

    def test_known_tile(self):
        # Rome (41.9, 12.5) at zoom 10 is tile x 547, y 380 (standard slippy map numbering)
        self.assertEqual((int(M.lon_to_x(12.5, 10)), int(M.lat_to_y(41.9, 10))), (547, 380))

    def test_zoom_and_cover(self):
        z = M.zoom_for(800 / 2.0, 18)                   # 2 degrees of longitude over 800 px
        self.assertEqual(z, 10)
        tiles = M.tiles_for((41.4, 42.4, 11.5, 13.5), z)
        xs = {x for x, _ in tiles}
        ys = {y for _, y in tiles}
        self.assertEqual(len(tiles), len(xs) * len(ys))
        t0, t1, l0, l1 = M.tile_bounds(min(xs), min(ys), z)
        self.assertLessEqual(l0, 11.5)
        self.assertGreaterEqual(t0, 42.4)
        self.assertEqual(M.zoom_for(1e9, 18), 18)


class StoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["PD4PDX_TILE_DIR"] = self.tmp.name
        self.saved = {k: os.environ.pop(k, None) for k in ("PD4PDX_NO_MAP_TILES", "PD4PDX_NO_BATC")}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
        os.environ.pop("PD4PDX_TILE_DIR", None)
        self.tmp.cleanup()

    def wait(self, cond, s=3.0):
        t = time.time() + s
        while time.time() < t and not cond():
            self.app.processEvents()
            time.sleep(0.01)
        return cond()

    def test_download_cache_and_failure(self):
        asked = []

        def fetch(url):
            asked.append(url)
            if "/9/" in url:
                raise OSError("no internet")
            return png("#3070a0")
        st = M.TileStore(fetch=fetch, workers=1)
        tpl = "https://example/services/X/MapServer/tile/{z}/{y}/{x}"
        self.assertIsNone(st.image(tpl, 10, 547, 380))
        self.assertTrue(self.wait(lambda: st.image(tpl, 10, 547, 380) is not None))
        self.assertEqual(asked, ["https://example/services/X/MapServer/tile/10/380/547"])
        self.assertTrue(os.path.exists(st.path(tpl, 10, 547, 380)))
        st2 = M.TileStore(fetch=lambda u: asked.append(u), workers=1)     # disk cache: no new download
        self.assertIsNotNone(st2.image(tpl, 10, 547, 380))
        self.assertEqual(len(asked), 1)
        self.assertIsNone(st.image(tpl, 9, 273, 190))
        self.assertTrue(self.wait(lambda: st.errors == 1))
        self.assertIsNone(st.image(tpl, 9, 273, 190))                      # not asked again before RETRY_S
        time.sleep(0.2)
        self.assertEqual(sum("/9/" in u for u in asked), 1)

    def test_no_network_in_tests(self):
        os.environ["PD4PDX_NO_BATC"] = "1"
        st = M.TileStore(fetch=lambda u: self.fail("network used"), workers=1)
        self.assertIsNone(st.image("https://e/services/Y/tile/{z}/{y}/{x}", 5, 1, 1))
        time.sleep(0.1)
        self.assertFalse(M.network_allowed())

    def test_draw_uses_coarser_tile_meanwhile(self):
        st = M.TileStore(fetch=lambda u: png("#aa2020") if "/3/" in u else time.sleep(5), workers=1)
        tpl = M.PROVIDERS["sat"][1]
        st.image(tpl, 3, 4, 2)
        self.assertTrue(self.wait(lambda: st.image(tpl, 3, 4, 2) is not None))
        img = QtGui.QImage(400, 300, QtGui.QImage.Format_RGB32)
        img.fill(QtGui.QColor("#000000"))
        p = QtGui.QPainter(img)
        r = QtCore.QRectF(0, 0, 400, 300)
        b = (41.0, 43.0, 11.0, 14.0)

        def xy(lat, lon):
            return QtCore.QPointF((lon - b[2]) / (b[3] - b[2]) * 400, (b[1] - lat) / (b[1] - b[0]) * 300)
        drawn, want, credit = M.draw_tiles(p, r, b, xy, "sat", st)
        p.end()
        self.assertGreater(want, 0)
        self.assertEqual(drawn, want)                    # all from the zoom-3 parent (5 levels up)
        self.assertIn("Esri", credit)
        self.assertEqual(QtGui.QColor(img.pixel(200, 150)).name(), "#aa2020")


if __name__ == "__main__":
    unittest.main()
