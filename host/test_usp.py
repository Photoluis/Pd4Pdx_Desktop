"""USP framing (UmKA-1 / SPUTNIX) and the UmKA-1 telemetry reader: our own code, tested offline."""
import os
import random
import unittest

import numpy as np

import umka_tlm
import usp

HERE = os.path.dirname(os.path.abspath(__file__))


def real_frames():
    with open(os.path.join(HERE, "testdata", "umka1_satnogs_15725427.hex")) as f:
        return [bytes.fromhex(l.strip()) for l in f if l.strip() and not l.startswith("#")]


def gmsk_audio(bits, fs=48000, baud=usp.BAUD, bt=0.5, noise=0.0, clock_ppm=0.0, seed=1):
    """FM-discriminator output of a GMSK signal: NRZ through a Gaussian filter, plus noise."""
    rng = np.random.default_rng(seed)
    sps = fs / baud * (1 + clock_ppm * 1e-6)
    n = int(len(bits) * sps) + 1
    t = np.arange(n) / sps
    nrz = (2.0 * np.asarray(bits, np.float32) - 1)[np.minimum(t.astype(int), len(bits) - 1)]
    sig = bt * baud / fs / np.sqrt(np.log(2)) * np.sqrt(2 * np.pi) / (2 * np.pi)
    k = np.arange(-int(4 * sps), int(4 * sps) + 1)
    g = np.exp(-0.5 * (k * sig * 2 * np.pi) ** 2)
    y = np.convolve(nrz, g / g.sum(), "same").astype(np.float32)
    return 0.3 * y + noise * rng.standard_normal(len(y)).astype(np.float32) + 0.05


class UspTests(unittest.TestCase):
    def test_reed_solomon_corrects_16(self):
        rnd = random.Random(3)
        for n in (223, 48):
            data = bytes(rnd.randrange(256) for _ in range(n))
            cw = bytearray(usp.rs_encode_dual(data))
            for p in rnd.sample(range(len(cw)), 16):
                cw[p] ^= rnd.randrange(1, 256)
            out, fixed = usp.rs_decode_dual(cw)
            self.assertEqual(out, data)
            self.assertEqual(fixed, 16)

    def test_reed_solomon_refuses_17(self):
        rnd = random.Random(4)
        data = bytes(rnd.randrange(256) for _ in range(223))
        cw = bytearray(usp.rs_encode_dual(data))
        for p in rnd.sample(range(255), 17):
            cw[p] ^= rnd.randrange(1, 256)
        out, _ = usp.rs_decode_dual(cw)
        self.assertNotEqual(out, data)

    def test_ccsds_scrambler_sequence(self):
        self.assertEqual(usp.PN[:5].tobytes().hex(), "ff480ec09a")

    def test_viterbi_in_noise(self):
        rng = np.random.default_rng(5)
        bits = rng.integers(0, 2, 2000)
        soft = 2.0 * usp.conv_encode(bits) - 1 + rng.standard_normal(4000) * 0.7
        self.assertEqual(int((usp.viterbi(soft) != bits).sum()), 0)

    def test_frame_loopback_soft_inverted(self):
        rng = np.random.default_rng(6)
        for ax in real_frames():
            bits = usp.encode_frame(ax)
            soft = -(2.0 * bits - 1) + rng.standard_normal(len(bits)) * 0.6
            got = usp.Deframer().push(np.concatenate([rng.standard_normal(500), soft, rng.standard_normal(300)]))
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["ax25"], ax)
            self.assertTrue(got[0]["inverted"])

    def test_gmsk_audio_chain(self):
        frames = real_frames()
        bits = np.concatenate([np.random.default_rng(7).integers(0, 2, 400)] +
                              [np.concatenate([usp.encode_frame(f), np.zeros(200, np.uint8)]) for f in frames])
        x = gmsk_audio(bits, noise=0.08, clock_ppm=150)
        g, dfr, got = usp.GmskBits(48000), usp.Deframer(), []
        for i in range(0, len(x), 4800):
            got += dfr.push(g.push(x[i:i + 4800]))
        self.assertEqual([r["ax25"] for r in got], frames)


class ChainTests(unittest.TestCase):
    def test_iq_chain_with_offset(self):
        """FM IQ of a GMSK signal 3 kHz off the dial, as from the RX DSP MONITOR tap, through the telemetry chain."""
        import tlm_panel
        frames = real_frames()
        bits = np.concatenate([np.zeros(300, np.uint8)] +
                              [np.concatenate([usp.encode_frame(f), np.zeros(150, np.uint8)]) for f in frames])
        fs = 48000
        f_inst = (gmsk_audio(bits, fs=fs, noise=0.0) - 0.05) / 0.3 * 2400 + 3000     # +-2.4 kHz, +3 kHz offset
        ph = np.cumsum(2 * np.pi * f_inst / fs)
        rng = np.random.default_rng(9)
        iq = (np.exp(1j * ph) + 0.15 * (rng.standard_normal(len(ph)) + 1j * rng.standard_normal(len(ph))))
        ch = tlm_panel.TlmChain(fs, 9600, write=False)
        got = []
        for i in range(0, len(iq), 9600):
            got += ch.push_iq(iq[i:i + 9600].astype(np.complex64))
        self.assertEqual(len(got), 3)
        self.assertEqual(got[0]["MSG"], ["BEACON", "EPS"])


class UmkaTests(unittest.TestCase):
    def test_real_beacon_and_eps(self):
        r = umka_tlm.decode_frame(real_frames()[0])
        self.assertEqual(r["FRAME_SRC"], "RS40S-1")
        self.assertEqual(r["FRAME_DEST"], "R3DDF")
        self.assertEqual(r["MSG"], ["BEACON", "EPS"])
        self.assertEqual(r["BAUD"], 9600)
        self.assertTrue(5.0 < float(r["BAT_V"]) < 9.0)
        self.assertEqual(r["OBC_TIME"][:10], "2026-12-23")

    def test_console_and_file_block(self):
        fr = real_frames()
        self.assertIn("CONSOLE", umka_tlm.decode_frame(fr[1])["MSG"])
        files = umka_tlm.Files()
        self.assertIn("FILE_BLOCCO", umka_tlm.decode_frame(fr[2], files)["MSG"])
        self.assertEqual(len(files.blk), 1)

    def test_foreign_frame(self):
        self.assertIsNone(umka_tlm.decode_frame(b"\x00" * 30))


if __name__ == "__main__":
    unittest.main()
