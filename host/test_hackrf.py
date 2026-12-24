"""HackRF One without the device and without RF: DATV TX to an IQ file, int8 scaling, helper errors, RX helper."""
import os
import subprocess
import sys
import tempfile
import time
import unittest

import numpy as np

import hackrf
import pluto
import rx_iq
import tx_dvbs
from tx_gui_model import Settings


class HackrfTxTest(unittest.TestCase):
    def test_int8_scale_never_clips(self):
        rng = np.random.default_rng(3)
        for sr in (333000, 1000000, 1500000):                      # integer and fractional samples per symbol
            rate = pluto.tx_rate(sr)
            sps = rate / sr
            shaper = pluto.Shaper(int(round(sps))) if abs(sps - round(sps)) < 1e-9 else pluto.FracShaper(sr, rate)
            sym = np.exp(1j * (np.pi / 4) * (2 * rng.integers(0, 8, 20000) + 1)).astype(np.complex64)
            iq = shaper.run(sym)
            peak = float(np.max(np.abs(np.concatenate([iq.real, iq.imag])))) * hackrf.HackrfTx.PEAK
            self.assertLess(peak, 127, f"{sr} S/s")
            self.assertGreater(peak, 60, f"{sr} S/s: int8 range used")

    def test_file_output(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.cf32")
            tx = hackrf.HackrfTx(2403.75e6, 2.4e6, -10, "file:" + path)
            x = (np.ones(70000) * 0.5).astype(np.complex64)
            tx.write(x)
            self.assertIsNone(tx.foreign_change())
            tx.close()
            self.assertEqual(os.path.getsize(path), 65536 * 8)        # whole blocks only (the rest stays pending)
            self.assertEqual(tx.sent, 65536)

    def test_range_and_gain(self):
        with self.assertRaises(ValueError):
            hackrf.HackrfTx(7000e6, 2.4e6, -10, "file:nul")
        tx = hackrf.HackrfTx(145e6, 2.4e6, -90, "file:" + os.devnull)
        self.assertEqual(tx.gain_db, -47.0)
        self.assertEqual(tx.set_gain(5), 0.0)
        tx.close()

    def test_helper_error_stops(self):
        """A helper that cannot open the HackRF (as with no device): foreign_change gives the reason, writes do not hang."""
        real = subprocess.Popen

        def fake(args, **kw):
            code = "import sys; sys.stderr.write('ERR open (HackRF not connected, busy, or no WinUSB driver)\\n'); sys.exit(1)"
            return real([sys.executable, "-c", code], **kw)
        hackrf.subprocess.Popen = fake
        try:
            tx = hackrf.HackrfTx(2403.75e6, 2.4e6, -20, "hackrf")
            t0 = time.time()
            why = None
            while why is None and time.time() - t0 < 5:
                tx.write(np.zeros(65536, np.complex64))
                time.sleep(0.05)
                why = tx.foreign_change()
            self.assertIn("not connected", why or "")
            tx.close()
        finally:
            hackrf.subprocess.Popen = real

    def test_resolve_and_argv(self):
        a = tx_dvbs.build_parser().parse_args(["--dvbs2", "--baud", "333000", "--freq", "145.0", "--test",
                                               "--hackrf", "file:x.iq", "--hackrf-gain", "-12", "--hackrf-amp"])
        self.assertEqual(tx_dvbs.resolve_any(a).sample_hz, 2400000)
        self.assertTrue(a.hackrf_amp)
        a.freq = 7000.0
        with self.assertRaises(ValueError):
            tx_dvbs.resolve_any(a)
        s = Settings(freq=2403.75, baud=333000, hackrf="hackrf", hackrf_gain=-12, hackrf_amp=True, pluto="ip:x")
        argv = s.argv()
        self.assertIn("--hackrf", argv)
        self.assertNotIn("--pluto", argv)                     # one transmitter only
        self.assertIn("--hackrf-amp", argv)


class HackrfRxTest(unittest.TestCase):
    def test_helper_refuses_bad_rate(self):
        """The RX helper checks its arguments before touching the library (never opens the device here)."""
        p = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "hackrf_rx_pipe.py"),
                            "--freq", "745e6", "--rate", "1e6"], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 2)
        self.assertIn("ERR", p.stderr)

    def test_source_reports_helper_error(self):
        with self.assertRaises(IOError) as e:
            rx_iq.HackrfSource(745e6, 1e6)                        # rate below 2 MS/s: the helper refuses at once
        self.assertIn("sample rate", str(e.exception))

    def test_source_reads_int8(self):
        """Data path of HackrfSource with a fake helper (int8 I/Q pairs 64,-32 on stdout): read() gives 0.5-0.25j."""
        real = subprocess.Popen
        code = ("import sys,threading,os\n"
                "sys.stderr.write('OK rate=2000000 board=2 fw=test\\n'); sys.stderr.flush()\n"
                "threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()\n"
                "b = bytes([64, 224]) * 32768\n"
                "while True:\n"
                "    sys.stdout.buffer.write(b); sys.stdout.buffer.flush()\n")

        def fake(args, **kw):
            return real([sys.executable, "-c", code], **kw)
        subprocess.Popen = fake
        try:
            src = rx_iq.HackrfSource(745e6, 2e6)
            x = src.read(100000)
            src.close()
        finally:
            subprocess.Popen = real
        self.assertEqual(len(x), 100000)
        self.assertTrue(np.allclose(x, 0.5 - 0.25j))

    def test_rates(self):
        self.assertEqual(rx_iq.hackrf_rate(1500000), 2.4e6)
        self.assertEqual(rx_iq.hackrf_rate(125000), 2.0e6)
        self.assertIn("hackrf", rx_iq.SOURCES)


if __name__ == "__main__":
    unittest.main()
