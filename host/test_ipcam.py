"""IP CAM (RTSP): URL encoding, local camera file, redaction, FFmpeg command, errors, reconnecting source."""
import contextlib
import io
import os
import tempfile
import time
import unittest
from pathlib import Path

import ipcam
import tx_media

SECRET = "S3gr3t:o/@x"


class IpCamTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "ipcams.json"
        os.environ["PD4PDX_IPCAM_FILE"] = str(self.file)
        self.cam = ipcam.Camera("Garden", "192.168.1.100", 554, "/stream1", "/stream2", "mail@example.it", SECRET)

    def tearDown(self):
        os.environ.pop("PD4PDX_IPCAM_FILE", None)
        self.tmp.cleanup()

    def test_url_encoding(self):
        url = self.cam.url()
        self.assertEqual(url, "rtsp://mail%40example.it:S3gr3t%3Ao%2F%40x@192.168.1.100:554/stream1")
        self.assertTrue(self.cam.url(sub=True).endswith(":554/stream2"))
        self.assertEqual(self.cam.url(redacted=True), "rtsp://mail%40example.it:***@192.168.1.100:554/stream1")
        self.assertNotIn(SECRET, repr(self.cam))
        self.assertEqual(ipcam.Camera("x", "10.0.0.1").url(), "rtsp://10.0.0.1:554/stream1")

    def test_file_roundtrip_and_checks(self):
        ipcam.save_cameras([self.cam])
        self.assertEqual(ipcam.load_cameras(), [self.cam])
        self.assertEqual(ipcam.get_camera("Garden").password, SECRET)
        with self.assertRaises(ValueError):
            ipcam.get_camera("Nope")
        with self.assertRaises(ValueError):
            ipcam.save_cameras([self.cam, self.cam])                     # same name twice
        with self.assertRaises(ValueError):
            ipcam.Camera("a", "bad host!").check()
        with self.assertRaises(ValueError):
            ipcam.Camera("a", "1.2.3.4", path="stream1").check()

    def test_redact(self):
        text = f"[rtsp @ 0x1] {self.cam.url()}: Server returned 401 and {SECRET}"
        out = ipcam.redact(text, [self.cam])
        self.assertNotIn(SECRET, out)
        self.assertNotIn("S3gr3t", out)
        self.assertIn("rtsp://***@192.168.1.100", out)

    def test_explain(self):
        self.assertIn("Wrong user or password", ipcam.explain("method DESCRIBE failed: 401 (Unauthorized)"))
        self.assertIn("404", ipcam.explain("method DESCRIBE failed: 404 Not Found"))
        self.assertIn("refused", ipcam.explain("Connection refused"))
        self.assertIn("No answer", ipcam.explain("Connection timed out"))
        self.assertNotIn(SECRET, ipcam.explain(f"weird {self.cam.url()}", self.cam))

    def test_command(self):
        v = tx_media.encoding_settings(905_000, 640)
        ipcam.save_cameras([self.cam])
        cmd = tx_media.build_ipcam_command("Garden", 905_000, encoder="x264")
        joined = " ".join(cmd)
        for opt in ("-rtsp_transport tcp", "-timeout 5000000", "nobuffer", "-map 0:v:0 -map 0:a:0",
                    f"scale={v.width}:-2,fps={v.fps}", "-c:a mp2", "-f mpegts", f"-muxrate {v.mux}"):
            self.assertIn(opt, joined)
        silent = " ".join(tx_media.build_ipcam_command("Garden", 905_000, has_audio=False))
        self.assertIn("anullsrc=r=48000:cl=stereo", silent)
        self.assertIn("-map 1:a:0", silent)
        none = " ".join(tx_media.build_ipcam_command("Garden", 905_000, audio="none", sub=True))
        self.assertIn("anullsrc", none)
        self.assertIn("/stream2", none)
        if os.name == "nt":
            dev = tx_media.build_ipcam_command("Garden", 905_000, audio="dshow:Mic (USB)")
            self.assertIn("audio=Mic (USB)", dev)
        with self.assertRaises(ValueError):
            tx_media.build_ipcam_command("Garden", 905_000, audio="bogus")

    def test_settings_argv_has_no_password(self):
        from tx_gui_model import Settings
        ipcam.save_cameras([self.cam])
        s = Settings(source="ipcam", ipcam="Garden", ipcam_sub=True, ipcam_audio="none", pluto="file:x.iq")
        argv = s.argv()
        self.assertIn("--ipcam", argv)
        self.assertIn("--ipcam-sub", argv)
        self.assertNotIn(SECRET, " ".join(argv))
        self.assertNotIn("S3gr3t", " ".join(argv))
        with self.assertRaises(ValueError):
            Settings(source="ipcam", ipcam="").argv()

    def test_probe_unreachable(self):
        dead = ipcam.Camera("dead", "127.0.0.1", 1, user="u@x", password=SECRET)
        r = ipcam.probe(dead, timeout=8)
        self.assertFalse(r["ok"])
        self.assertTrue(r["error"])
        self.assertNotIn(SECRET, r["error"])
        self.assertIn("ERROR", ipcam.describe(r))

    def test_source_reconnects_with_nulls(self):
        import dvbs
        from tx_dvbs import TsSource
        dead = ipcam.Camera("dead", "127.0.0.1", 1, user="u@x", password=SECRET)
        ipcam.save_cameras([dead])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            TsSource.RECONNECT_S = 0.3
            src = TsSource("ipcam", "dead", 905_000)
            time.sleep(6)
            data = src.take(10)
            src.check()                                   # never raises: it keeps trying
            src.close()
        self.assertEqual(data, dvbs.NULL_PACKET * 10)
        text = out.getvalue()
        self.assertIn("new attempt", text)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("S3gr3t", text)


if __name__ == "__main__":
    unittest.main()
