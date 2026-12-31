"""FSK ID of SSTV (v0.71.0): symbols of a known example, noise, frequency error, and after a real decoded picture."""
import unittest

import numpy as np

import sstv
import sstv_fskid as F


def audio(track):
    return np.sin(np.cumsum(2 * np.pi * track / sstv.FS, dtype=np.float64))


class FskId(unittest.TestCase):
    def test_known_symbols(self):                       # example of JL1HIS, from the source of MMSSTV
        self.assertEqual(F.symbols("JL1HIS"), [0x2A, 0x2A, 0x2C, 0x11, 0x28, 0x29, 0x33, 0x01, 0x25])

    def test_bit_order_and_times(self):
        t = F.freq_track("K1A")
        at = lambda ms: t[int(ms * sstv.FS / 1000)]
        self.assertEqual([at(150), at(350), at(411)], [1500, 2100, 1900])
        self.assertEqual([at(422 + 22 * k + 11) for k in range(6)], [2100, 1900] * 3)      # 0x2A, bit 0 first
        self.assertAlmostEqual(len(t) / sstv.FS, F.seconds(3), delta=0.001)

    def test_calls(self):
        self.assertEqual([F.clean(c) for c in ("iq7gc", "EA5/IU7ABC/P", "", "HELLO", "12345", "K!1A")],
                         ["IQ7GC", "EA5/IU7ABC/P", "", "", "", ""])
        self.assertEqual(len(F.freq_track("")), 0)

    def test_noise_and_offset(self):
        rng = np.random.default_rng(2)
        for i, call in enumerate(("IQ7GC", "IU7ABC/P", "K1A", "EA5/DL1ABC/P")):
            y = np.concatenate([np.zeros(4000), audio(F.freq_track(call) + 20 * i), np.zeros(9000)])
            y = y + rng.normal(0, 1.4, len(y))            # about -3 dB in 3 kHz
            self.assertEqual(F.decode(y, offset=20 * i + (45 if i % 2 else -45)), call)
        for _ in range(20):
            self.assertEqual(F.decode(rng.normal(0, 1, 50000)), "")

    def test_long_modes_keep_the_tones(self):
        """v0.71.0: the phase was summed in 32 bits: up to 63 Hz of error at the end of PD 120 / PD 240."""
        m = sstv.BY_NAME["PD 120"]
        track = sstv.freq_track(np.zeros((8, 8, 3), np.uint8), m)
        y = sstv.encode(np.zeros((8, 8, 3), np.uint8), m)
        ref = 0.7 * np.sin(np.cumsum(2 * np.pi * track.astype(np.float64) / sstv.FS))
        self.assertLess(np.abs(y - ref).max(), 0.05)       # < 0.1 rad on the whole picture

    def test_after_a_picture(self):
        m = sstv.BY_NAME["Robot 36"]
        img = np.random.default_rng(1).integers(0, 255, (m.height // 8, m.width // 8, 3), np.uint8).repeat(8, 0).repeat(8, 1)
        x = np.concatenate([np.zeros(sstv.FS), audio(np.concatenate([sstv.freq_track(img, m), F.freq_track("IQ7GC")]) + 35),
                            np.zeros(6 * sstv.FS)]).astype(np.float32)
        d, got, lis = sstv.SstvDecoder(), [], F.Listener(lambda tag, call: got.append((tag, call)))
        ended = 0
        for a in range(0, len(x), 4800):
            for kind, _v in d.feed(x[a:a + 4800]):
                if kind == "done":
                    ended += 1
                    lis.offer("pic", d.last_end, d.last_info["tone_offset_hz"])
            lis.poll(x[:a + 4800], 0)
        self.assertEqual((ended, got, lis.jobs), (1, [("pic", "IQ7GC")], []))


if __name__ == "__main__":
    unittest.main()
