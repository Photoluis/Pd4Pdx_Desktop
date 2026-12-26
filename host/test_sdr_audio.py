"""SSB / FM demodulator of the SSTV station: an SSTV picture through USB, LSB and FM IQ (no RF)."""
import unittest

import numpy as np

import sdr_audio as sa
import sstv


def iq(mode, rate, off_hz, snr_db=25):
    m = sstv.BY_NAME["Robot 36"]
    yy, xx = np.mgrid[0:m.height, 0:m.width]
    img = np.stack([xx * 255 // m.width, yy * 255 // m.height, (xx + yy) * 255 // (m.width + m.height)],
                   -1).astype(np.uint8)
    a = np.concatenate([np.zeros(sstv.FS, np.float32), sstv.encode(img, m), np.zeros(sstv.FS * 2, np.float32)])
    if mode == "FM":
        bb = np.exp(1j * np.cumsum(2 * np.pi * 3000 * a / sstv.FS))
    else:
        bb = np.fft.ifft(np.fft.fft(a) * np.where(np.fft.fftfreq(len(a)) > 0, 2.0, 0.0))
        if mode == "LSB":
            bb = np.conj(bb)
    t = np.arange(int(len(bb) * rate / sstv.FS)) / rate
    tb = np.arange(len(bb)) / sstv.FS
    x = (np.interp(t, tb, bb.real) + 1j * np.interp(t, tb, bb.imag)) * np.exp(2j * np.pi * off_hz * t)
    rng = np.random.default_rng(1)
    x += 10 ** (-snr_db / 20) * .7 * np.sqrt(rate / 3000) / np.sqrt(2) * \
        (rng.standard_normal(len(x)) + 1j * rng.standard_normal(len(x)))
    return x.astype(np.complex64), sstv.fit_image(img, m)


def demodulate(x, rate, mode, offset):
    d = sa.Demod(rate, mode)
    d.offset_hz = offset
    blk = int(rate * .05)
    return np.concatenate([d.audio(d.baseband(x[i:i + blk])) for i in range(0, len(x), blk)])


def decode(a):
    d = sstv.SstvDecoder()
    ev = []
    for i in range(0, len(a), 600):
        ev += d.feed(a[i:i + 600])
    ev += d.flush()
    return [e for e in ev if e[0] != "frame"], d


class DemodTests(unittest.TestCase):
    def check(self, mode, rate, off, offset):
        x, ref = iq(mode, rate, off)
        a = demodulate(x, rate, mode, offset)
        self.assertLess(abs(len(a) / sstv.FS - len(x) / rate), 0.1)
        ev, d = decode(a)
        self.assertEqual(ev[:2], [("vis", "Robot 36"), ("done", "complete")], mode)
        self.assertLess(float(np.mean(np.abs(d.last_image.astype(int) - ref.astype(int)))), 20, mode)
        self.assertLess(abs(d.slant_ppm), 30)

    def test_usb(self):
        self.check("USB", 96e3, 15e3 + 20, 15e3 + 20)

    def test_lsb(self):
        self.check("LSB", 96e3, -12e3, -12e3)

    def test_fm(self):
        self.check("FM", 96e3, 5e3, 5e3)

    def test_wide_passband(self):
        """HSmodem passband 100..3100 Hz: a 200 Hz tone passes (the SSTV default 300..3000 cuts it)."""
        rate = 96e3
        t = np.arange(int(rate * 2)) / rate
        def level(f, band):
            x = np.exp(2j * np.pi * (5e3 + f) * t).astype(np.complex64)
            d = sa.Demod(rate, "USB", band) if band else sa.Demod(rate, "USB")
            d.offset_hz = 5e3
            out = np.concatenate([d.audio(d.baseband(x[i:i + 4800])) / d.gain for i in range(0, len(x), 4800)])
            return float(np.sqrt(np.mean(out[len(out) // 2:] ** 2)))
        wide, narrow = level(200, (100.0, 3100.0)), level(200, None)
        mid = level(1500, (100.0, 3100.0))
        self.assertGreater(wide, 0.5 * mid)
        self.assertLess(narrow, 0.1 * mid)
        self.assertGreater(level(2950, (100.0, 3100.0)), 0.5 * mid)

    def test_resampler_continuous(self):
        r = sa.Resampler(12019.0, 12000.0)
        t = np.arange(12019 * 3) / 12019.0
        x = np.sin(2 * np.pi * 440 * t).astype(np.float32)
        y = np.concatenate([r.run(x[i:i + 777]) for i in range(0, len(x), 777)])
        self.assertLess(abs(len(y) - 36000), 3)
        ty = np.arange(len(y)) / 12000.0
        self.assertLess(float(np.max(np.abs(y[10:-10] - np.sin(2 * np.pi * 440 * ty[10:-10])))), 0.02)

    def test_window_lo_and_presets(self):
        class Store(dict):
            def value(self, k, d=None):
                return self.get(k, d)
        st = Store(lnb_lo=9739.0)
        # the LO of the window wins over the Settings; LO above the frequency = readable error, no hardware opened
        with self.assertRaises(ValueError) as e:
            sa.open_receiver("rtl", 145.8, st, lo_mhz=9750.0)
        self.assertIn("LO 0", str(e.exception))
        with self.assertRaises(ValueError):                 # direct on 10489 MHz: outside the RTL, before opening it
            sa.open_receiver("rtl", 10489.87, st, lo_mhz=0.0)
        src, centre = sa.open_receiver("sim", 145.8, st, lo_mhz=0.0)
        self.assertAlmostEqual(centre, 145.8 - sa.HW_OFFSET / 1e6)
        self.assertEqual(sa.preset_lo("lnb", st), 9739.0)
        self.assertEqual(sa.match_rx_preset(9739.0, 10489.87, "USB", st), "qo100")
        self.assertEqual(sa.match_rx_preset(0.0, 145.8, "FM", st), "iss")
        self.assertEqual(sa.match_rx_preset(0.0, 145.9, "FM", st), "direct")
        self.assertEqual(sa.match_rx_preset(9750.0, 10489.9, "USB", st), "custom")
        self.assertEqual({k for k, *_ in sa.TX_PRESETS} >= {"qo100", "custom"}, True)


class TapTests(unittest.TestCase):
    def test_tap_gets_the_audio_too(self):
        """v0.33.0: a second reader (CW decoder) gets the same audio as the player of the monitor."""
        import time
        a = sa.SdrAudio("sim", 10489.87, "USB")
        try:
            t = a.add_tap()
            time.sleep(0.6)
            mine, player = a.take_tap(t), a.take()
            self.assertGreater(len(mine), sa.FS // 4)
            self.assertEqual(len(mine), len(player))
            a.remove_tap(t)
            time.sleep(0.2)
            self.assertEqual(len(a.take_tap(t)), 0)
        finally:
            a.close()


class VoiceTests(unittest.TestCase):
    """v0.34.0 FONIA: AM, filter widths, squelch, AGC speeds, level meter."""
    RATE = 96e3

    def run_demod(self, x, mode, setup=None, offset=5e3):
        d = sa.Demod(self.RATE, mode)
        d.offset_hz = offset
        if setup:
            setup(d)
        blk = int(self.RATE * .05)
        out = [d.audio(d.baseband(x[i:i + blk])) for i in range(0, len(x), blk)]
        return np.concatenate(out), d

    def tone_power(self, a, f):
        a = a[len(a) // 3:]
        spec = np.abs(np.fft.rfft(a * np.hanning(len(a)))) ** 2
        fr = np.fft.rfftfreq(len(a), 1 / sstv.FS)
        k = np.argmin(np.abs(fr - f))
        return spec[k - 3:k + 4].sum() / (spec.sum() + 1e-20)

    def test_am_recovers_the_tone(self):
        t = np.arange(int(self.RATE * 2)) / self.RATE
        x = ((1 + 0.6 * np.sin(2 * np.pi * 1000 * t)) * np.exp(2j * np.pi * 5e3 * t)).astype(np.complex64)
        a, d = self.run_demod(x, "AM")
        self.assertGreater(self.tone_power(a, 1000), 0.8)
        self.assertLess(abs(float(np.mean(a[len(a) // 2:]))), 0.05)            # carrier (DC) removed

    def test_am_filter_cuts_the_neighbour(self):
        """An AM signal 4.5 kHz away is outside a 4 kHz filter."""
        t = np.arange(int(self.RATE * 2)) / self.RATE
        x = (0.01 * np.exp(2j * np.pi * 5e3 * t) +
             (1 + 0.8 * np.sin(2 * np.pi * 700 * t)) * np.exp(2j * np.pi * (5e3 + 4.5e3) * t)).astype(np.complex64)
        narrow, _ = self.run_demod(x, "AM", lambda d: d.set_filter(4000, "AM"))
        self.assertLess(self.tone_power(narrow, 700), 0.05)

    def test_ssb_filter_width(self):
        t = np.arange(int(self.RATE * 2)) / self.RATE
        x = np.exp(2j * np.pi * (5e3 + 2500) * t).astype(np.complex64)          # a 2.5 kHz audio tone in USB

        def level(width):
            a, d = self.run_demod(x, "USB", lambda d: (d.set_filter(width), d.set_agc("OFF")))
            return d.level_db
        self.assertGreater(level(3000) - level(1800), 20)

    def test_fm_if_filter_and_meter(self):
        t = np.arange(int(self.RATE * 2)) / self.RATE
        a_in = np.sin(2 * np.pi * 800 * t)
        x = np.exp(1j * np.cumsum(2 * np.pi * 3000 * a_in / self.RATE) + 2j * np.pi * 5e3 * t).astype(np.complex64)
        rng = np.random.default_rng(2)
        x = x + 0.05 * (rng.standard_normal(len(x)) + 1j * rng.standard_normal(len(x))).astype(np.complex64)
        a, d = self.run_demod(x, "FM", lambda d: d.set_filter(12500, "FM"))
        self.assertGreater(self.tone_power(a, 800), 0.6)
        self.assertGreater(d.level_db, -10)

    def test_squelch_mutes_noise_and_opens_on_signal(self):
        rng = np.random.default_rng(3)
        n = int(self.RATE * 3)
        noise = 0.01 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
        t = np.arange(n) / self.RATE
        sig = np.where(t > 1.5, 1.0, 0.0) * np.exp(2j * np.pi * (5e3 + 1000) * t)
        a, d = self.run_demod((noise + sig).astype(np.complex64), "USB", lambda d: d.set_squelch(10))
        half = len(a) // 2
        self.assertLess(float(np.abs(a[int(half * 0.5):int(half * 0.9)]).max()), 1e-6)   # noise only: muted
        self.assertGreater(float(np.sqrt(np.mean(a[-half // 2:] ** 2))), 0.1)               # signal: open
        self.assertGreater(d.snr_db, 20)

    def test_agc_speeds(self):
        """After a strong burst, FAST gives the gain back much sooner than SLOW; OFF keeps it."""
        t = np.arange(int(self.RATE * 3)) / self.RATE
        amp = np.where(t < 1.0, 1.0, 0.01)
        x = (amp * np.exp(2j * np.pi * (5e3 + 1000) * t)).astype(np.complex64)
        gains = {}
        for name in ("FAST", "SLOW", "OFF"):
            _a, d = self.run_demod(x[:int(self.RATE * 1.5)], "USB", lambda d, n=name: d.set_agc(n))
            gains[name] = d.gain
        self.assertGreater(gains["FAST"], 5 * gains["SLOW"])
        self.assertLess(gains["OFF"], gains["SLOW"])


if __name__ == "__main__":
    unittest.main()
