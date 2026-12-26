import unittest

import numpy as np

import sstv


def picture(w, h):
    y, x = np.mgrid[0:h, 0:w]
    img = np.zeros((h, w, 3), np.uint8)
    img[..., 0] = x * 255 // w
    img[..., 1] = y * 255 // h
    img[..., 2] = ((x // 40 + y // 40) % 2) * 200 + 20
    return img


def shifted(img, m, offset_hz):
    """Transmission mistuned by offset_hz (all tones moved, as an SSB receiver off frequency)."""
    f = sstv.freq_track(img, m).astype(np.float64) + offset_hz             # float64: phase exact over minutes
    return (0.7 * np.sin(np.cumsum(2 * np.pi * f / sstv.FS))).astype(np.float32)


def run(mode_name, snr_db=None, clock_ppm=0, seed=1, offset_hz=0):
    rng = np.random.default_rng(seed)
    m = sstv.BY_NAME[mode_name]
    img = sstv.fit_image(picture(m.width, m.height), m)
    a = shifted(img, m, offset_hz) if offset_hz else sstv.encode(img, m)
    if clock_ppm:
        a = sstv.resample(a, sstv.FS * (1 + clock_ppm * 1e-6), sstv.FS)
    a = np.concatenate([rng.normal(0, .05, 7000).astype(np.float32), a, np.zeros(6000, np.float32)])
    if snr_db is not None:                                   # S/N in 3 kHz
        n = np.mean(a ** 2) / 10 ** (snr_db / 10) * (sstv.FS / 2) / 3000
        a = a + rng.normal(0, np.sqrt(n), len(a)).astype(np.float32)
    d = sstv.SstvDecoder()
    ev = []
    for i in range(0, len(a), 600):
        ev += d.feed(a[i:i + 600])
    ev += d.flush()
    out = getattr(d, "last_image", None)
    err = float(np.mean(np.abs(out.astype(int) - img.astype(int)))) if out is not None else None
    return [e for e in ev if e[0] != "frame"], d, err


class SstvTest(unittest.TestCase):
    def test_modes_table(self):
        self.assertEqual(len(sstv.BY_VIS), len(sstv.MODES))
        self.assertAlmostEqual(sstv.BY_NAME["Martin M1"].frame_ms, 446.446, 2)
        self.assertAlmostEqual(sstv.BY_NAME["Scottie S1"].frame_ms, 428.22, 2)
        self.assertAlmostEqual(sstv.BY_NAME["Robot 36"].frame_ms, 300.0, 2)
        self.assertAlmostEqual(sstv.BY_NAME["PD 120"].frame_ms, 508.48, 2)

    def test_colour_round_trip(self):
        rgb = np.random.default_rng(0).integers(0, 256, (2, 64, 3))
        y, u, v = sstv.rgb_to_yuv(rgb)
        self.assertLess(np.max(np.abs(sstv.yuv_to_rgb(y, u, v) - rgb)), 1.0)

    def test_robot36_clean(self):
        ev, d, err = run("Robot 36")
        self.assertEqual(ev, [("vis", "Robot 36"), ("done", "complete")])
        self.assertLess(err, 10)

    def test_martin_m2_clock_and_noise(self):
        ev, d, err = run("Martin M2", snr_db=10, clock_ppm=900)
        self.assertEqual(ev, [("vis", "Martin M2"), ("done", "complete")])
        self.assertLess(abs(d.slant_ppm + 900), 60)          # the decoder measures the clock error and corrects it
        self.assertLess(err, 30)

    def test_scottie_s2_and_pd50(self):
        for name in ("Scottie S2", "PD 50"):
            ev, d, err = run(name, snr_db=20, clock_ppm=-1200)
            self.assertEqual(ev, [("vis", name), ("done", "complete")], name)
            self.assertLess(err, 25, name)

    def test_vis_weak_signal(self):
        ev, d, err = run("Robot 36", snr_db=0)
        self.assertEqual(ev[0], ("vis", "Robot 36"))

    def test_start_without_vis(self):
        m = sstv.BY_NAME["Scottie S2"]
        img = sstv.fit_image(picture(m.width, m.height), m)
        a = sstv.encode(img, m)
        cut = int((0.94 + 30 * m.frame_ms / 1000) * sstv.FS)          # VIS and the first 30 lines missing
        a = np.concatenate([np.zeros(3000, np.float32), a[cut:], np.zeros(6000, np.float32)])
        d = sstv.SstvDecoder()
        ev = []
        for i in range(0, len(a), 600):
            ev += d.feed(a[i:i + 600])
        ev += d.flush()
        self.assertEqual([e for e in ev if e[0] != "frame"][0], ("sync", "Scottie S2"))
        self.assertTrue(any(e[0] == "done" for e in ev))
        self.assertEqual(d.last_info["start"], "sync")

    def test_read_audio_flac(self):
        import os
        import shutil
        import tempfile
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg missing")
        m = sstv.BY_NAME["Robot 36"]
        a = sstv.encode(sstv.fit_image(picture(320, 240), m), m)
        with tempfile.TemporaryDirectory() as tmp:
            wav, flac = os.path.join(tmp, "a.wav"), os.path.join(tmp, "a.flac")
            sstv.write_wav(wav, sstv.resample(a, sstv.FS, 44100), 44100)
            import subprocess
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", wav, flac], check=True)
            x = sstv.read_audio(flac)
        self.assertLess(abs(len(x) - len(a)), sstv.FS // 10)
        d = sstv.SstvDecoder()
        ev = []
        for i in range(0, len(x), 600):
            ev += d.feed(x[i:i + 600])
        self.assertIn(("vis", "Robot 36"), ev)

    def test_snr_estimate(self):
        m = sstv.BY_NAME["Martin M1"]
        a = sstv.encode(picture(m.width, m.height), m, max_seconds=25)
        for snr in (25, 10, 3):
            sig = np.sqrt(np.mean(a ** 2) / 10 ** (snr / 10) * 2)           # noise of `snr` dB in 3 kHz
            x = a + np.random.default_rng(2).normal(0, sig, len(a)).astype(np.float32)
            d = sstv.SstvDecoder()
            for i in range(0, len(x), 600):
                d.feed(x[i:i + 600])
            self.assertAlmostEqual(d.snr_db(), snr, delta=1.5)

    def test_noise_only(self):
        d = sstv.SstvDecoder()
        x = np.random.default_rng(3).normal(0, .3, sstv.FS * 30).astype(np.float32)
        ev = []
        for i in range(0, len(x), 600):
            ev += d.feed(x[i:i + 600])
        self.assertEqual([e for e in ev if e[0] == "vis"], [])
        self.assertEqual([e for e in ev if e[0] == "done"], [])   # no picture "started from the syncs" of the noise

    def test_mistuned_vis(self):
        # 24/12: QO-100 NB stations heard 50..260 Hz off: the VIS was never found (+-60 Hz) and the syncs at +112 Hz
        # were above the 1300 Hz threshold
        for off in (-260, 120, 250):
            ev, d, err = run("Scottie S1", snr_db=15, offset_hz=off)
            self.assertEqual(ev, [("vis", "Scottie S1"), ("done", "complete")], off)
            self.assertLess(abs(d.last_info["tone_offset_hz"] - off), 15, off)
            self.assertLess(err, 25, off)

    def test_mistuned_start_without_vis(self):
        m = sstv.BY_NAME["Scottie S1"]
        img = sstv.fit_image(picture(m.width, m.height), m)
        for off in (-250, 115):
            a = shifted(img, m, off)
            cut = int((0.94 + 20 * m.frame_ms / 1000) * sstv.FS)      # VIS and the first 20 lines missing
            a = np.concatenate([np.zeros(3000, np.float32), a[cut:], np.zeros(6000, np.float32)])
            a = a + np.random.default_rng(4).normal(0, .05, len(a)).astype(np.float32)
            d = sstv.SstvDecoder()
            ev = []
            for i in range(0, len(a), 600):
                ev += d.feed(a[i:i + 600])
            ev += d.flush()
            ev = [e for e in ev if e[0] != "frame"]
            self.assertEqual(ev[0], ("sync", "Scottie S1"), off)
            self.assertIn(d.last_info["end"], ("complete", "audio ended"), off)   # the 20 lines cut are missing
            self.assertGreater(d.last_info["lines"], 200, off)
            self.assertLess(abs(d.last_info["tone_offset_hz"] - off), 15, off)

    def test_joined_late_goes_to_the_bottom(self):
        """v0.29.0: a picture heard from its middle (no VIS) that then ends: the lines are the end of the picture,
        and the noise after it adds no lines."""
        m = next(x for x in sstv.MODES if x.name == "Martin M1")
        h, w = m.height, m.width
        img = np.zeros((h, w, 3), np.uint8)
        img[..., 0] = (np.arange(h) * 255 // (h - 1))[:, None]
        img[..., 1:] = 128
        x = sstv.encode(img, m)
        x = x[int(len(x) * 0.4):]
        fs = sstv.FS
        sig = np.concatenate([np.zeros(2 * fs), x, np.zeros(14 * fs)]).astype(np.float32)
        rng = np.random.default_rng(5)
        sig += rng.normal(0, np.sqrt(np.mean(x ** 2) / 100 * 2), len(sig)).astype(np.float32)
        d = sstv.SstvDecoder(fs)
        ev = []
        for i in range(0, len(sig), 600):
            ev += d.feed(sig[i:i + 600])
        ev += d.flush()
        self.assertIn(("done", "signal lost"), ev)
        info = d.last_info
        self.assertEqual(info["placed"], "bottom")
        self.assertLessEqual(info["lines"], h - int(0.4 * h) + 2)       # no noise lines added
        red = d.last_image[:, :, 0].astype(int).mean(axis=1)
        self.assertGreater(red[-1], 230)                                # the last line is the end of the picture
        self.assertEqual(int(red[:40].max()), 0)                        # the top was not received: black
        good = np.abs(red - img[:, 0, 0].astype(int)) < 25
        self.assertGreater(good[h - info["lines"]:].mean(), 0.75)       # (before v0.29.0: ~0)


if __name__ == "__main__":
    unittest.main()
