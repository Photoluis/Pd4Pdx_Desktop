import unittest

import numpy as np

import sdrplay_hub as hub


class FakeHub:
    running, error = True, ""

    def remove(self, ch):
        pass

    def release(self):
        pass


class FastChannelTest(unittest.TestCase):
    def test_tone_comes_out_exact_and_continuous(self):
        fs, d = hub.WIDE_RATE, 4
        ch = hub.FastChannel(fs, d, 1.0e6)
        n = int(fs * 0.1)
        t = np.arange(n)
        f_tone = 1.0e6 + 3e3
        x = (0.5 * np.exp(2j * np.pi * f_tone / fs * t) + 0.5 * np.exp(-2j * np.pi * 3e6 / fs * t)).astype(np.complex64)
        y = np.concatenate([ch.run(x[i:i + 65536]) for i in range(0, n, 65536)])[1000:]
        self.assertAlmostEqual(ch.rate, 2.5e6)
        ref = np.exp(2j * np.pi * (f_tone - ch.offset_hz) / ch.rate * np.arange(len(y)))
        a = np.vdot(ref, y) / len(y)
        self.assertAlmostEqual(abs(a), 0.5, places=2)
        resid = np.mean(np.abs(y - a * ref) ** 2) / abs(a) ** 2
        self.assertLess(10 * np.log10(resid), -50)                      # the other tone is gone, no phase steps

    def test_decimation_by_symbol_rate(self):
        self.assertEqual(hub.channel_decim(1500e3), 4)
        self.assertEqual(hub.channel_decim(333e3), 8)
        self.assertEqual(hub.channel_decim(125e3), 16)


class HubChannelTest(unittest.TestCase):
    def test_channel_in_and_out_of_the_band(self):
        ch = hub.HubChannel(FakeHub(), 10491.5, 1500e3)                # the beacon: inside
        self.assertAlmostEqual(ch.rate, 2.5e6)
        ch.push(np.zeros(200000, np.complex64))
        self.assertEqual(len(ch.read(10000)), 10000)
        with self.assertRaises(ValueError):
            hub.HubChannel(FakeHub(), 10489.0, 333e3)                  # outside 10490..10500


if __name__ == "__main__":
    unittest.main()
