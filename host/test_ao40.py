"""v0.42.0: AO-40 format (FEC and uncoded), BPSK demodulators, AO-40 chain, Mic-E radio codes, IARU regions."""
import unittest

import numpy as np

import ao40
import ao40_tlm
import ax25
import bpsk


def noisy(z, esn0_db, fs, baud, rng):
    p = np.mean(np.abs(z) ** 2) * (fs / baud)
    s = np.sqrt(p / 10 ** (esn0_db / 10) / 2)
    return z + (rng.normal(0, s, len(z)) + 1j * rng.normal(0, s, len(z))).astype(np.complex64)


class Ao40Format(unittest.TestCase):
    def test_sync_vector_is_the_lfsr(self):
        self.assertTrue(np.array_equal(ao40.lfsr_sync(), ao40.SYNC))

    def test_fec_round_trip_with_noise(self):
        rng = np.random.default_rng(1)
        data = bytes(rng.integers(0, 256, 256, dtype=np.uint8))
        sym = (2.0 * ao40.encode(data) - 1.0).astype(np.float32)
        out, fixed = ao40.decode(sym + rng.normal(0, 0.8, len(sym)).astype(np.float32))
        self.assertEqual(out, data)
        self.assertGreaterEqual(fixed, 0)

    def test_deframer_both_polarities(self):
        rng = np.random.default_rng(2)
        data = bytes(range(256))
        s = (2.0 * ao40.encode(data) - 1.0).astype(np.float32)
        stream = np.concatenate([rng.normal(0, 1, 1234), s, -s, rng.normal(0, 1, 6000)]).astype(np.float32)
        f = ao40.FecDeframer()
        got = []
        for i in range(0, len(stream), 3000):
            got += f.push(stream[i:i + 3000])
        self.assertEqual([g["data"] for g in got], [data, data])
        self.assertEqual([g["inverted"] for g in got], [False, True])

    def test_uncoded_crc_and_deframer(self):
        self.assertEqual(ao40.crc16_ccitt(b"123456789"), 0x29B1)
        block = (b"A  HI, THIS IS A TEST" + b" " * 512)[:512]
        bits = ao40.encode_uncoded(block)
        u = ao40.UncodedDeframer()
        got = u.push(np.concatenate([np.zeros(77, np.uint8), bits, 1 - bits]))
        self.assertEqual(len(got), 2)
        self.assertTrue(all(g["crc_ok"] and g["data"] == block for g in got))


class Demodulators(unittest.TestCase):
    def blocks(self, manchester, baud, esn0):
        rng = np.random.default_rng(7)
        fs = 48000.0
        datas = [bytes(rng.integers(0, 256, 256, dtype=np.uint8)) for _ in range(2)]
        bits = np.concatenate([rng.integers(0, 2, 1000)] + [ao40.encode(d) for d in datas] +
                              [rng.integers(0, 2, 500)])
        z = bpsk.modulate(bits, fs * 1.0007, baud, True, manchester)
        z = noisy(z * np.exp(2j * np.pi * 37.0 * np.arange(len(z)) / fs), esn0, fs, baud, rng)
        off, _q = bpsk.coarse_offset(z[:int(fs * 4)], fs)
        d = bpsk.BlockDemod(fs, baud, True, manchester)
        d.set_offset(off)
        out = np.concatenate([d.push(z[i:i + 4800]) for i in range(0, len(z), 4800)])
        f = ao40.FecDeframer()
        got = f.push(out) + f.push(np.zeros(5200, np.float32))
        return datas, [g["data"] for g in got]

    def test_dbpsk_1200(self):
        datas, got = self.blocks(False, 1200.0, 6.0)
        self.assertEqual(got, datas)

    def test_manchester_400(self):
        datas, got = self.blocks(True, 400.0, 6.0)
        self.assertEqual(got, datas)

    def test_estimate_baud(self):
        fs = 12000.0
        z = bpsk.modulate(np.random.default_rng(3).integers(0, 2, 6000), fs, 1203.8, True, False)
        b, q = bpsk.estimate_baud(z, fs, 1200.0)
        self.assertAlmostEqual(b, 1203.8, delta=1.0)
        self.assertGreater(q, 3)


class Chain(unittest.TestCase):
    def test_chain_on_real_audio_like_signal(self):
        """Uncoded AO-40 text block as SSB audio at 1700 Hz: the chain finds the carrier and the block."""
        rng = np.random.default_rng(4)
        fs = 48000.0
        block = (b"K  TEST BLOCK OF THE CHAIN" + b" " * 512)[:512]
        bits = np.concatenate([rng.integers(0, 2, 300)] + [ao40.encode_uncoded(block)] * 2 +
                              [rng.integers(0, 2, 300)])
        z = bpsk.modulate(bits, fs, 400.0, True, True)
        a = np.real(z * np.exp(2j * np.pi * 1700 * np.arange(len(z)) / fs)).astype(np.float32)
        a = a + rng.normal(0, 0.05, len(a)).astype(np.float32)
        c = ao40_tlm.Ao40Chain(fs, "AO-40 400", write=False)
        c.prime_audio(a)
        self.assertAlmostEqual(c.mix_hz, 1700, delta=60)
        out = []
        for i in range(0, len(a), 24000):
            out += c.push_audio(a[i:i + 24000])
        unc = [o["AO40"] for o in out if o["AO40"]["kind"] == "UNCODED"]
        self.assertTrue(any(u["ok"] and u["data"] == block for u in unc))

    def test_sources(self):
        txs = {"QO-100": [("QO-100", "DOWNLINK", 0, 10489.745, 10489.755, "BPSK 400", "DATA", 0, 400, "Beacon")],
               "AO-73": [("AO-73", "DOWNLINK", 0, 145.935, 145.935, "BPSK 1200", "DATA", 0, 1200, "TLM")],
               "XW-3": [("XW-3", "DOWNLINK", 0, 435.18, 435.18, "BPSK 19200", "DATA", 0, 19200, "x")]}
        src = ao40_tlm.sources(txs)
        self.assertEqual(src["QO-100"][0][1], "AO-40 400")
        self.assertEqual(src["AO-73"][0][1], "FUNCUBE 1200")
        self.assertNotIn("XW-3", src)


class MicE(unittest.TestCase):
    def test_radio_codes(self):
        self.assertEqual(ax25.mic_e_radio("`73 de N0CALL_("), ("73 de N0CALL", "Yaesu FT2D"))
        self.assertEqual(ax25.mic_e_radio(">comment="), ("comment", "Kenwood TH-D72"))
        self.assertEqual(ax25.mic_e_radio("plain"), ("plain", ""))


class Regions(unittest.TestCase):
    def test_iaru(self):
        import mission_control as mc
        self.assertEqual(mc.iaru_region(41.1, 16.9), 1)
        self.assertEqual(mc.iaru_region(41.7, -72.7), 2)
        self.assertEqual(mc.iaru_region(35.7, 139.7), 3)


if __name__ == "__main__":
    unittest.main()
