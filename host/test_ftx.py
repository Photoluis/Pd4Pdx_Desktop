"""v0.62.0: FT8 / FT4 codec (ftx.py) and the helpers of the FT8 · FT4 page (ftx_panel.py, no Qt widgets here)."""
import os
import random
import tempfile
import unittest

import numpy as np

import ftx

MESSAGES = ["CQ K1ABC FN42", "K1ABC W9XYZ EN37", "W9XYZ K1ABC -11", "K1ABC W9XYZ R-09", "W9XYZ K1ABC RR73",
            "K1ABC W9XYZ 73", "CQ DX IQ7GC JN61", "IQ7GC/P K1ABC FN42", "TNX QSO 73", "CQ 123 K1ABC FN42"]


class CodecTests(unittest.TestCase):
    def test_round_trip(self):
        for proto in (ftx.FT8, ftx.FT4):
            for m in MESSAGES:
                tones, msg = ftx.encode_message(m, proto)
                self.assertEqual(len(tones), ftx.PROTO[proto]["nn"])
                cw = np.array(ftx.encode174(msg, proto))
                self.assertTrue(ftx.parity_ok(cw), m)
                self.assertTrue(ftx.check_crc(cw), m)
                b = list(cw[:77])
                if proto == ftx.FT4:
                    b = [x ^ y for x, y in zip(b, ftx.ft4_xor_bits())]
                self.assertEqual(b, list(msg))
                hashes = ftx.CallHash()
                for c in m.split():
                    if "/" in c:
                        hashes.save(c)
                self.assertEqual(ftx.unpack_message(b, hashes), m, (proto, m))

    def test_sync_tones(self):
        tones, _ = ftx.encode_message("CQ K1ABC FN42", ftx.FT8)
        for sym, tone in ftx.PROTO[ftx.FT8]["sync"]:
            self.assertEqual(tones[sym], tone)
        self.assertEqual(list(tones[:7]), [3, 1, 4, 0, 6, 5, 2])

    def test_bad_messages(self):
        for bad in ("", "THIS MESSAGE IS FAR TOO LONG FOR FT8 OK"):
            with self.assertRaises(ValueError):
                ftx.pack_message(bad)

    def test_ldpc_corrects_errors(self):
        _t, msg = ftx.encode_message("W9XYZ K1ABC RR73", ftx.FT8)
        bits = ftx.encode174(msg, ftx.FT8)
        llr = np.where(np.array(bits) == 1, 4.0, -4.0)
        rng = random.Random(3)
        for i in rng.sample(range(174), 12):
            llr[i] = -llr[i] * 0.5
        cw, err = ftx.bp_decode(llr, 30)
        self.assertEqual(err, 0)
        self.assertEqual(list(cw), list(bits))


class DecodeTests(unittest.TestCase):
    def check(self, proto, snr, f0=1200.0, dt=0.3):
        a = ftx.slot_audio([("CQ K1ABC FN42", f0, dt, snr)], proto, seed=5)
        res = ftx.Decoder(proto).decode(a)
        self.assertEqual([d.text for d in res], ["CQ K1ABC FN42"])
        d = res[0]
        self.assertAlmostEqual(d.freq, f0, delta=ftx.PROTO[proto]["spacing"] / 2)
        self.assertAlmostEqual(d.dt, dt, delta=0.12)
        return d

    def test_ft8_strong_and_weak(self):
        self.assertAlmostEqual(self.check(ftx.FT8, 0).snr, 0, delta=3)
        self.assertAlmostEqual(self.check(ftx.FT8, -14, 2100.0, -0.2).snr, -14, delta=3)

    def test_ft4(self):
        self.assertAlmostEqual(self.check(ftx.FT4, -5, 900.0).snr, -5, delta=3)

    def test_two_signals_and_subtraction(self):
        a = ftx.slot_audio([("CQ K1ABC FN42", 1000.0, 0.2, 0), ("K1ABC W9XYZ EN37", 1030.0, 0.5, -6),
                            ("TNX QSO 73", 2400.0, 0.1, -12)], ftx.FT8, seed=9)
        texts = sorted(d.text for d in ftx.Decoder(ftx.FT8).decode(a))
        self.assertEqual(texts, sorted(["CQ K1ABC FN42", "K1ABC W9XYZ EN37", "TNX QSO 73"]))

    def test_noise_only(self):
        rng = np.random.default_rng(1)
        a = rng.normal(0, 0.1, int(15 * ftx.FS)).astype(np.float32)
        self.assertEqual(ftx.Decoder(ftx.FT8).decode(a), [])

    def test_deep_weak_signals(self):
        """v0.70.0: at -20 dB the fast decoder misses most of them, the deep one finds them; the fast list first."""
        for proto, snr, need in ((ftx.FT8, -20, 4), (ftx.FT4, -15, 4)):
            msgs = [("CQ IU7ABC JN80", 500.0), ("K1ABC IU7ABC -12", 900.0), ("W9XYZ G4ABC RR73", 1400.0),
                    ("JA1XYZ DL1ABC JO62", 2000.0), ("CQ EA5XYZ IM98", 2500.0)]
            a = ftx.slot_audio([(m, f, 0.2, snr) for m, f in msgs], proto, seed=4)
            fast, first = ftx.Decoder(proto).decode(a), []
            res = ftx.Decoder(proto, deep=True).decode(a, first=first.append)
            self.assertEqual([d.text for d in first[0]], [d.text for d in fast])
            self.assertLessEqual({d.text for d in res}, {m for m, _f in msgs})
            self.assertGreaterEqual(len(res), need, proto)
            self.assertGreater(len(res), len(fast))

    def test_deep_a_priori(self):
        """Messages for me from the station I am working: found lower than the others."""
        n = [0, 0]
        for s in range(5):
            a = ftx.slot_audio([("IU7ABC K1ABC RR73", 1500.0 + s, 0.1, -22.5)], ftx.FT8, seed=50 + s)
            for i, kw in enumerate(({}, {"mycall": "IU7ABC", "dxcall": "K1ABC"})):
                r = ftx.Decoder(ftx.FT8, deep=True).decode(a, **kw)
                self.assertTrue(all(d.text == "IU7ABC K1ABC RR73" for d in r))
                n[i] += len(r)
        self.assertGreaterEqual(n[1], 3)
        self.assertGreater(n[1], n[0])

    def test_deep_noise_only(self):
        for s in range(3):
            a = np.random.default_rng(s).normal(0, 0.1, int(15 * ftx.FS)).astype(np.float32)
            self.assertEqual(ftx.Decoder(ftx.FT8, deep=True).decode(a, mycall="IU7ABC", dxcall="K1ABC"), [])

    def test_osd(self):
        import ftx_deep
        rng = np.random.default_rng(3)
        cw = np.array(ftx.encode174(ftx.pack_message("CQ K1ABC FN42"), ftx.FT8))
        llr = (cw * 2.0 - 1) * 2 + rng.normal(0, 1.5, 174)
        out, _d, hard = ftx_deep.osd(llr)
        self.assertTrue(np.array_equal(out, cw))
        self.assertGreater(hard, 10)

    def test_wav_file(self):
        import wave
        a = ftx.slot_audio([("CQ DX IQ7GC JN61", 1500.0, 0.5, -6)], ftx.FT8, seed=2)
        pcm = (np.clip(a, -1, 1) * 32000).astype("<i2")
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(ftx.FS)
                w.writeframes(pcm.tobytes())
            self.assertEqual([d.text for d in ftx.decode_wav(path, ftx.FT8)], ["CQ DX IQ7GC JN61"])
        finally:
            os.remove(path)


class PanelHelperTests(unittest.TestCase):
    def test_parse_and_reports(self):
        import ftx_panel as P
        self.assertEqual(P.parse("CQ DX K1ABC FN42"), ("CQ DX", "K1ABC", "FN42"))
        self.assertEqual(P.parse("K1ABC W9XYZ R-09"), ("K1ABC", "W9XYZ", "R-09"))
        self.assertTrue(P.is_grid("FN42") and not P.is_grid("RR73"))
        self.assertTrue(P.is_report("-11") and P.is_rreport("R+05"))
        self.assertEqual(P.band_of(14.0755), "20m")

    def test_adif_record(self):
        import ftx_panel as P
        r = P.adif_record({"call": "K1ABC", "grid": "FN42", "proto": ftx.FT4, "sent": "-10", "rcvd": "-03",
                           "date": "20261230", "time": "101530", "mhz": 14.0815, "mycall": "IQ7GC",
                           "mygrid": "JN61"})
        self.assertIn("<CALL:5>K1ABC", r)
        self.assertIn("<MODE:4>MFSK", r)
        self.assertIn("<SUBMODE:3>FT4", r)
        self.assertIn("<BAND:3>20m", r)
        self.assertTrue(r.endswith("<EOR>\n"))

    def test_tx_waveform(self):
        import ftx_panel as P
        audio, track, env = P.tx_waveform("CQ K1ABC FN42", ftx.FT8, 1500.0, 0.5)
        self.assertEqual(len(audio), len(track))
        self.assertAlmostEqual(len(audio) / ftx.FS, 0.5 + 79 * 0.16, delta=0.05)
        self.assertLessEqual(float(np.abs(audio).max()), 1.0001)
        busy = track[int(0.6 * ftx.FS):-int(0.1 * ftx.FS)]
        self.assertTrue(1490 < busy.min() and busy.max() < 1500 + 8 * 6.25)
        res = ftx.Decoder(ftx.FT8).decode(np.concatenate([audio, np.zeros(ftx.FS * 2, np.float32)]))
        self.assertEqual([d.text for d in res], ["CQ K1ABC FN42"])

    def test_iq_is_the_ssb_of_the_audio(self):
        """FtxIq (Pluto / HackRF): the USB of the audio, at the LO offset; checked through the rate of the phase."""
        import ftx_panel as P
        _a, track, env = P.tx_waveform("CQ K1ABC FN42", ftx.FT8, 1500.0, 0.0)
        iq = P.FtxIq(track, env, rate=48000, offset_hz=10000.0, amplitude=1.0)
        x = iq.next(48000 * 3)
        self.assertFalse(iq.done())
        f = np.angle(x[1:] * np.conj(x[:-1])) * 48000 / (2 * np.pi)
        mid = f[48000:96000]
        self.assertTrue(np.all(mid > 11490) and np.all(mid < 11560))
        self.assertLessEqual(float(np.abs(x).max()), 1.0001)
        while not iq.done():
            iq.next(48000)
        self.assertEqual(len(iq.next(10)), 0)

    def test_dials(self):
        import ftx_panel as P
        self.assertEqual(P.DIAL[ftx.FT8]["20m"], 14.074)
        self.assertEqual(P.DIAL[ftx.FT4]["20m"], 14.080)
        self.assertAlmostEqual(P.DIAL[ftx.FT8]["qo100nb"] - P.QO100_SHIFT, 2400.040, places=6)


if __name__ == "__main__":
    unittest.main()
