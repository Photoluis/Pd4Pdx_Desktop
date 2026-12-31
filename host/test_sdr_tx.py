"""SSB TX of the narrow modes: IQ from the frequency track, demodulated back by sdr_audio (file only, no RF)."""
import os
import tempfile
import unittest

import numpy as np

import rtty
import sdr_audio
import sdr_tx
import sstv


def demod_all(tones, mode, offset):
    d = sdr_audio.Demod(tones.rate, mode)
    d.offset_hz = offset
    out = []
    while not tones.done():
        x = tones.next(int(tones.rate * .05))
        out.append(d.audio(d.baseband(x)))
    return np.concatenate(out)


class SdrTxTests(unittest.TestCase):
    def test_sstv_usb_and_lsb_loopback(self):
        m = sstv.BY_NAME["Robot 36"]
        yy, xx = np.mgrid[0:m.height, 0:m.width]
        img = np.stack([xx * 255 // m.width, yy * 255 // m.height, (xx + yy) * 255 // (m.width + m.height)],
                       -1).astype(np.uint8)
        track = np.concatenate([np.full(sstv.FS, 1500.0, np.float32), sstv.freq_track(img, m)])
        for mode, lsb in (("USB", False), ("LSB", True)):
            tones = sdr_tx.ToneIq(track, sstv.FS, rate=sdr_tx.RATE, lsb=lsb)
            x0 = tones.next(1000)
            self.assertLess(float(np.std(np.abs(x0))), 1e-3)                    # constant envelope
            tones = sdr_tx.ToneIq(track, sstv.FS, rate=sdr_tx.RATE, lsb=lsb)
            a = demod_all(tones, mode, sdr_tx.LO_OFFSET)
            d = sstv.SstvDecoder()
            ev = []
            for i in range(0, len(a), 600):
                ev += d.feed(a[i:i + 600])
            ev += d.flush()
            self.assertIn(("vis", "Robot 36"), ev, mode)
            err = float(np.mean(np.abs(d.last_image.astype(int) - sstv.fit_image(img, m).astype(int))))
            self.assertLess(err, 12, mode)

    def test_sstv_fm_loopback(self):
        """v0.57.0: SSTV in FM (±2.5 and ±5 kHz) decoded by our FM demodulator."""
        m = sstv.BY_NAME["Robot 36"]
        yy, xx = np.mgrid[0:m.height, 0:m.width]
        img = np.stack([xx * 255 // m.width, yy * 255 // m.height, (xx + yy) * 255 // (m.width + m.height)],
                       -1).astype(np.uint8)
        track = np.concatenate([np.full(sstv.FS, 1500.0, np.float32), sstv.freq_track(img, m)])
        for side in ("FM", "FM wide"):
            tones = sdr_tx.make_tones(track, sstv.FS, side)
            self.assertIsInstance(tones, sdr_tx.FmToneIq)
            self.assertLess(float(np.std(np.abs(tones.next(1000)))), 1e-3)       # constant envelope
            tones = sdr_tx.make_tones(track, sstv.FS, side)
            a = demod_all(tones, "FM", sdr_tx.LO_OFFSET)
            d = sstv.SstvDecoder()
            ev = []
            for i in range(0, len(a), 600):
                ev += d.feed(a[i:i + 600])
            ev += d.flush()
            self.assertIn(("vis", "Robot 36"), ev, side)
            err = float(np.mean(np.abs(d.last_image.astype(int) - sstv.fit_image(img, m).astype(int))))
            self.assertLess(err, 12, side)
        self.assertIsInstance(sdr_tx.make_tones(track, sstv.FS, "LSB"), sdr_tx.ToneIq)

    def test_fsk_to_iq_file(self):
        data = b"$$PDX1,1,12:00:00*0000\n" * 2
        bits = []
        for b in data:
            bits += [0] + [(b >> k) & 1 for k in range(8)] + [1, 1]
        spb = sstv.FS / 300
        seq = [1] * 150 + bits + [1] * 60
        idx = np.minimum((np.arange(int(len(seq) * spb)) / spb).astype(int), len(seq) - 1)
        track = np.where(np.asarray(seq)[idx] == 1, 1700.0, 1200.0)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "tx.cf32")
            s = sdr_tx.PlutoSender(sdr_tx.ToneIq(track, sstv.FS), 2400.3, -30, "file:" + path, log=lambda *_: None)
            s.start()
            s.join(30)
            self.assertFalse(s.running)
            self.assertEqual(s.error, "")
            x = np.fromfile(path, np.complex64)
        self.assertGreaterEqual(len(x), int(len(track) * sdr_tx.RATE / sstv.FS))
        d = sdr_audio.Demod(sdr_tx.RATE, "USB")
        d.offset_hz = sdr_tx.LO_OFFSET
        blk = int(sdr_tx.RATE * .05)
        a = np.concatenate([d.audio(d.baseband(x[i:i + blk])) for i in range(0, len(x), blk)])
        r = rtty.Rtty(300, 8, 2, mark=1700, space=1200)
        out = []
        for i in range(0, len(a), 500):
            out += r.feed(a[i:i + 500])
        self.assertIn(data[:24], bytes(out))


if __name__ == "__main__":
    unittest.main()
