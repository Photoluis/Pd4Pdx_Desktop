import unittest

import cw_decoder as C

TXT = "CQ CQ DE IZ7PDX IZ7PDX K IZ7PDX DE DL1ABC TNX FER CALL UR RST 579 579 NAME HANS"


def decode(x, **kw):
    d = C.CwDecoder(8000, **kw)
    out = "".join(d.feed(x[i:i + 1024]) for i in range(0, len(x), 1024)) + d.flush()
    return out, d


def tail(ref, out):
    """Reference without its first 2 words and the same number of last decoded words: the start is the warm-up
    (tone, speed and level are found in the first word or two, as an operator does)."""
    r = ref.split()[2:]
    return " ".join(r), " ".join(out.split()[-len(r):])


class Decoder(unittest.TestCase):
    def check(self, max_cer, **kw):
        out, d = decode(C.synth(TXT, **kw))
        self.assertLessEqual(C.cer(*tail(TXT, out)), max_cer, out)
        return d

    def test_clean_and_speed_and_tone(self):
        d = self.check(0.02, wpm=20, snr_db=20, tone=650)
        self.assertAlmostEqual(d.wpm, 20, delta=1.5)
        self.assertAlmostEqual(d.tone_hz, 650, delta=3)

    def test_hand_keying_heavy_weight(self):
        self.check(0.05, wpm=18, snr_db=15, jitter=0.15, weight=3.4)

    def test_fast_and_slow(self):
        self.assertAlmostEqual(self.check(0.08, wpm=32, snr_db=15).wpm, 32, delta=2.5)
        self.assertAlmostEqual(self.check(0.06, wpm=10, snr_db=15).wpm, 10, delta=1)

    def test_fading_and_drift(self):
        self.check(0.05, wpm=22, snr_db=20, qsb_db=15, qsb_hz=0.15)
        self.check(0.05, wpm=20, snr_db=12, drift_hz=30)

    def test_weak_signal(self):
        self.check(0.20, wpm=20, snr_db=0, jitter=0.1)       # 4-6 % on average over seeds, 16 % on this one

    def test_noise_only_prints_almost_nothing(self):
        out, _d = decode(C.synth("E", wpm=20, snr_db=-60, lead_s=15))     # 30 s of noise
        self.assertLessEqual(len(out.replace(" ", "")), 25, out)

    def test_cer(self):
        self.assertEqual(C.cer("CQ DE", "CQ DE"), 0)
        self.assertAlmostEqual(C.cer("ABCD", "ABXD"), 0.25)


class RxWindowFile(unittest.TestCase):
    def test_wav_file_decoded_in_the_window(self):
        import os
        import tempfile
        import time
        import wave
        import numpy as np
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt5 import QtWidgets
        import cw_rx_window
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        x = C.synth("VVV DE IZ7PDX TEST TEST", wpm=25, snr_db=15, fs=11025, lead_s=0.5)
        path = os.path.join(tempfile.mkdtemp(), "cw.wav")
        with wave.open(path, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(11025)
            y = (np.clip(x, -1, 1) * 20000).astype("<i2")
            w.writeframes(np.repeat(y, 2).tobytes())
        win = cw_rx_window.CwRxWindow(None)
        win.timer.setInterval(5)                     # faster than real time for the test
        win.start(path)
        t = time.time()
        while win.file_x is not None and time.time() - t < 30:
            app.processEvents()
            time.sleep(0.001)
        self.assertIn("IZ7PDX TEST TEST", win.text.toPlainText())
        win.close()


if __name__ == "__main__":
    unittest.main()
