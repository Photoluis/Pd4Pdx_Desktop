"""v0.75.0: FT2 codec, colours of the messages, worked calls, digital voice (RADE). No RF, no sound card."""
import os
import tempfile
import unittest

import numpy as np

import ftx
import ftx_colors as FC
import rade_dv


class Ft2Tests(unittest.TestCase):
    def test_wave_and_decoding(self):
        p = ftx.PROTO[ftx.FT2]
        self.assertAlmostEqual(p["spacing"], 1 / 0.024, places=6)
        self.assertEqual(p["slot_s"], 3.75)
        self.assertEqual(*(list(ftx.encode_message("CQ K1ABC FN42", m)[0]) for m in (ftx.FT2, ftx.FT4)))
        a = ftx.slot_audio([("CQ K1ABC FN42", 900.0, 0.1, -3), ("IQ7GC W9XYZ -11", 1700.0, 0.0, -6)], ftx.FT2, seed=4)
        got = {d.text for d in ftx.Decoder(ftx.FT2).decode(a)}
        self.assertEqual(got, {"CQ K1ABC FN42", "IQ7GC W9XYZ -11"})


    def test_carrier_is_not_a_message(self):
        t = np.arange(int(12000 * 7.5)) / 12000
        x = 0.3 * np.sin(2 * np.pi * 1500 * t) + np.random.default_rng(3).normal(0, .01, len(t))
        for p in (ftx.FT2, ftx.FT4, ftx.FT8):
            a = x if p != ftx.FT8 else np.concatenate([x, x])
            self.assertEqual(ftx.Decoder(p).decode(a[:int(ftx.PROTO[p]["slot_s"] * 12000)]), [])


class ColorTests(unittest.TestCase):
    def cols(self, text, **k):
        return {text[i:i + n]: c for i, n, c in FC.marks(text, **k)}

    def test_words(self):
        w = FC.Worked()
        w.add("K1ABC", "FN42", "20m", "FT8")
        k = dict(me="IQ7GC", dx="W9XYZ", worked=w, band="20m", mode="FT8")
        self.assertEqual(self.cols("CQ DX K1ABC FN42", **k), {"CQ": FC.CQ, "K1ABC": FC.B4, "FN42": FC.LOC})
        self.assertEqual(self.cols("IQ7GC W9XYZ EN37", **k), {"IQ7GC": FC.MY, "W9XYZ": FC.HIS, "EN37": FC.CQ})
        self.assertEqual(self.cols("IQ7GC W9XYZ RR73", **k)["RR73"], FC.CQ)
        self.assertEqual(self.cols("CQ K1ABC FN42", me="", worked=w, band="40m", mode="FT8"), {"CQ": FC.CQ, "FN42": FC.CQ})
        self.assertEqual(self.cols("W9XYZ N1CALL -11", me=""), {})

    def test_log_read_back(self):
        import ftx_panel
        q = dict(call="K1ABC", grid="FN42", proto=ftx.FT2, mhz=14.0855, date="20261231", time="120000", sent=-5, rcvd=-7, mycall="IQ7GC",
                 mygrid="JN61")
        rec = ftx_panel.adif_record(q)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "l.adi")
            with open(p, "w") as f:
                f.write("head\n<EOH>\n" + rec + "\n<CALL:5>W9XYZ <BAND:3>40m <MODE:3>FT8 <eor>\n")
            w = FC.Worked(p)
        self.assertIn(("K1ABC", "20m", "FT2"), w.calls)
        self.assertIn(("FN42", "20m", "FT2"), w.grids)
        self.assertIn(("W9XYZ", "40m", "FT8"), w.calls)


@unittest.skipUnless(rade_dv.available(), "librade not built (tools/build_rade.sh)")
class DvTests(unittest.TestCase):
    def speech(self, s=5.0):
        """A voice-like signal: pulses at 120 Hz through moving formants, with pauses."""
        t = np.arange(int(s * rade_dv.AF)) / rade_dv.AF
        x = sum(np.sin(2 * np.pi * 120 * k * t) * np.exp(-((120 * k - 700 - 300 * np.sin(6 * t)) / 500) ** 2) for k in range(1, 25))
        return 0.1 * x * (np.sin(2 * np.pi * 1.5 * t) > -0.5)

    def test_resampler(self):
        r = rade_dv.Resample(2, 3)
        t = np.arange(12000) / 12000
        x = np.sin(2 * np.pi * 1000 * t)
        y = np.concatenate([r.run(x[i:i + 700]) for i in range(0, 12000, 700)])
        self.assertEqual(len(y), 8000)
        ref = np.fft.rfft(y[2000:6000] * np.hanning(4000))
        self.assertEqual(int(np.abs(ref).argmax()), 500)

    def over(self, mode, side, shift, snr_db):
        a = self.speech()
        iq = rade_dv.DvIq(mode, side, rate=48000, offset_hz=0, amplitude=0.5)
        out = [iq.next(480)]
        for i in range(0, len(a), 480):
            iq.push(a[i:i + 480])
            out.append(iq.next(1920))
        iq.stop()
        while not iq.done():
            out.append(iq.next(1920))
        z = np.concatenate(out)[::4]
        self.assertLessEqual(np.abs(z).max(), 0.5001)
        z = z if side == "USB" else np.conj(z)             # what the LSB receiver does
        n = len(z)
        z = z * np.exp(2j * np.pi * shift * np.arange(n) / 12000)
        z = np.concatenate([z, np.zeros(18000)])
        g = np.sqrt((np.abs(z) ** 2).mean() / 2) * 10 ** (-snr_db / 20) * np.sqrt(2)
        x = z.real + np.random.default_rng(2).normal(0, g, len(z))
        rx, said, seen = rade_dv.Rx(), 0, None
        for i in range(0, len(x), 1200):
            said += len(rx.run(x[i:i + 1200]))
            s = rx.state()
            seen = s if s["sync"] else seen
        rx.close()
        return said / 12000, seen

    def test_v1_usb_off_tune(self):
        s, st = self.over(rade_dv.V1, "USB", 170, 6)
        self.assertGreater(s, 4.0)
        self.assertEqual(st["mode"], rade_dv.V1)
        self.assertAlmostEqual(st["foff"], 170, delta=3)

    def test_v2_lsb(self):
        s, st = self.over(rade_dv.V2, "LSB", -95, 10)
        self.assertGreater(s, 4.0)
        self.assertEqual(st["mode"], rade_dv.V2)
        self.assertAlmostEqual(st["foff"], -95, delta=4)

    def test_noise_does_not_open(self):
        rx = rade_dv.Rx()
        said = sum(len(rx.run(b)) for b in np.random.default_rng(5).normal(0, .1, (100, 1200)))
        rx.close()
        self.assertEqual(said, 0)


if __name__ == "__main__":
    unittest.main()
