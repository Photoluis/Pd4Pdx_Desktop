"""CW through an SDR (v0.24.0): keying envelope, IQ source, HackRF int8 conversion and file sender. No RF."""
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np

import hackrf
import lmx_cw
import sdr_cw
import sdr_tx


class TestKeying(unittest.TestCase):
    def test_envelope_timing_and_shape(self):
        env = sdr_cw.keying_envelope("E E", 20)                 # dot, word gap, dot
        unit = 1.2 / 20
        on = env > 0.5
        edges = np.flatnonzero(np.diff(on.astype(int)))
        self.assertEqual(len(edges), 4)
        widths = np.diff(edges)[[0, 2]] / sdr_cw.ENV_RATE
        np.testing.assert_allclose(widths, unit, atol=0.001)     # dots of 60 ms at the 50 % points
        self.assertAlmostEqual((edges[2] - edges[1]) / sdr_cw.ENV_RATE, 7 * unit, delta=0.001)
        self.assertLessEqual(env.max(), 1.0)
        self.assertGreaterEqual(env.min(), 0.0)
        rise = np.flatnonzero((env > 0.1) & (env < 0.9))[:400]
        self.assertGreater(len(rise), 0.5 * sdr_cw.RISE_S * sdr_cw.ENV_RATE)      # shaped, not a step

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            sdr_cw.keying_envelope("", 20)
        with self.assertRaises(ValueError):
            sdr_cw.keying_envelope("CQ", 60)


class TestCwIq(unittest.TestCase):
    def test_one_pass_duration_and_carrier(self):
        iq = sdr_cw.CwIq("T", 20, rate=240000, offset_hz=10000)
        out = []
        while not iq.done():
            out.append(iq.next(24000))
        x = np.concatenate(out)
        self.assertAlmostEqual(len(x) / 240000, iq.seconds(), delta=0.002)
        self.assertLessEqual(np.abs(x).max(), sdr_tx.AMPLITUDE + 1e-4)
        spec = np.abs(np.fft.fft(x))
        f = np.fft.fftfreq(len(x), 1 / 240000)
        self.assertAlmostEqual(f[np.argmax(spec)], 10000, delta=20)                 # carrier on the dial (+offset)

    def test_spectrum_has_no_key_clicks(self):
        rate = 240000
        iq = sdr_cw.CwIq("EEEEEEEEEE", 30, rate=rate, offset_hz=0)
        x = np.concatenate([iq.next(rate) for _ in range(3)])
        p = np.abs(np.fft.fft(x * np.hanning(len(x)))) ** 2
        f = np.abs(np.fft.fftfreq(len(x), 1 / rate))
        near, far = p[f < 200].sum(), p[(f > 1500) & (f < 20000)].sum()
        self.assertLess(10 * np.log10(far / near), -50)                              # clicks would spread energy

    def test_repeat_and_stop_ramp(self):
        rate = 48000
        iq = sdr_cw.CwIq("E", 20, repeat_s=0.2, rate=rate, offset_hz=0)
        self.assertEqual(iq.seconds(), float("inf"))
        x = np.concatenate([iq.next(4800) for _ in range(20)])                    # 2 s: several passes
        on = np.abs(x) > 0.5 * sdr_tx.AMPLITUDE
        starts = np.flatnonzero(np.diff(on.astype(int)) == 1)
        self.assertGreaterEqual(len(starts), 4)
        np.testing.assert_allclose(np.diff(starts) / rate, iq.period_s, atol=0.002)
        tune = sdr_cw.CwIq(tune=True, rate=rate, offset_hz=0)
        tune.next(4800)
        tune.stop()
        tail = []
        while not tune.done():
            tail.append(tune.next(4800))
        y = np.concatenate(tail)
        self.assertLessEqual(len(y), int(sdr_cw.RISE_S * rate) + 2)
        self.assertLess(abs(y[-1]), 0.01)                                           # ends at zero, no click


class TestHackrf(unittest.TestCase):
    def test_int8_and_gain(self):
        iq = np.array([sdr_tx.AMPLITUDE, -sdr_tx.AMPLITUDE * 1j, 0], np.complex64)
        b = np.frombuffer(hackrf.to_int8(iq), np.int8)
        self.assertEqual(len(b), 6)
        self.assertLessEqual(np.abs(b.astype(int)).max(), 127)
        self.assertGreater(b[0], 115)
        self.assertLess(b[3], -115)
        self.assertEqual(hackrf.gain_split(0), 47)
        self.assertEqual(hackrf.gain_split(-20), 27)
        self.assertEqual(hackrf.gain_split(-90), 0)

    def test_file_sender(self):
        path = os.path.join(tempfile.mkdtemp(), "cw.cf32")
        s = hackrf.HackrfSender(sdr_cw.CwIq("E", 40), 144.05, -10, uri="file:" + path, log=lambda *_: None)
        s.start()
        s.join(10)
        self.assertFalse(s.is_alive())
        self.assertEqual(s.error, "")
        x = np.fromfile(path, np.complex64)
        self.assertGreater(len(x), int(0.03 * sdr_tx.RATE))
        s2 = hackrf.HackrfSender(sdr_cw.CwIq("E", 40), 7000.0, -10, uri="file:" + path, log=lambda *_: None)
        s2.start()
        s2.join(5)
        self.assertIn("outside", s2.error)

    def test_presence(self):
        self.assertTrue(hackrf.present(["USB\\VID_1D50&PID_6089\\0000000000000000"]))
        self.assertFalse(hackrf.present(["USB\\VID_0BDA&PID_2838\\1"]))

    def test_helper_refuses_bad_args(self):
        here = os.path.dirname(os.path.abspath(__file__))
        r = subprocess.run([sys.executable, os.path.join(here, "hackrf_pipe.py"), "100", "2400000", "10", "0"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(b"ERR", r.stderr)


class TestSdrplayDirect(unittest.TestCase):
    def test_range_check_before_opening(self):
        import sdr_audio
        with self.assertRaises(ValueError):
            sdr_audio.open_receiver("sdrplay", 2400.2, None)       # LO 9750 by default: -7350 MHz, refused


if __name__ == "__main__":
    unittest.main()
