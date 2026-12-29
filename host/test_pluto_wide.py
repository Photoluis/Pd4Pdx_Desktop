"""v0.55.0: wide Pluto RX (4.8 MS/s) and x2 TX interpolation, on a fake AD9361 (no Pluto, no RF)."""
import threading
import time
import unittest

import numpy as np

import pluto


class Attr:
    def __init__(self, v):
        self.value = str(v)


class Chan:
    def __init__(self, **attrs):
        self.attrs = {k: Attr(v) for k, v in attrs.items()}
        self.enabled = False


class Dev:
    def __init__(self, chans):
        self.chans = chans

    def find_channel(self, name, output=False):
        return self.chans.get((name, output))


class FakeAd9361:
    """One baseband clock for RX and TX, as the real chip: a write of either sampling_frequency changes both."""

    def __init__(self, tx_on=False, tx_rate=2.4e6, tone_hz=1.0e6):
        self.clock = Attr(tx_rate)
        rx = Chan(rf_bandwidth=0, gain_control_mode="", hardwaregain=0)
        tx = Chan(rf_bandwidth=0, hardwaregain=0)
        rx.attrs["sampling_frequency"] = tx.attrs["sampling_frequency"] = self.clock
        self.phy = Dev({("voltage0", False): rx, ("voltage0", True): tx,
                        ("altvoltage0", True): Chan(frequency=0),
                        ("altvoltage1", True): Chan(frequency=0, powerdown=0 if tx_on else 1)})
        self.adc = Dev({("voltage0", False): Chan(sampling_frequency=0), ("voltage1", False): Chan()})
        self.dac = Dev({("voltage0", True): Chan(sampling_frequency=0), ("voltage1", True): Chan()})
        self.tone = tone_hz
        self.written = []
        fake = self

        class Context:
            def __init__(self, uri):
                pass

            def find_device(self, name):
                return {"ad9361-phy": fake.phy, "cf-ad9361-lpc": fake.adc,
                        "cf-ad9361-dds-core-lpc": fake.dac}.get(name)

        class Buffer:
            def __init__(self, dev, n, cyclic):
                self.dev, self.n, self.pos = dev, n, 0

            def refill(self):
                time.sleep(self.n / float(fake.clock.value) * 0.2)

            def read(self):
                fs = float(fake.clock.value)
                t = (self.pos + np.arange(self.n)) / fs
                self.pos += self.n
                z = 1000 * np.exp(2j * np.pi * fake.tone * t)
                v = np.empty(2 * self.n, np.int16)
                v[0::2], v[1::2] = z.real, z.imag
                return v.tobytes()

            def write(self, b):
                fake.written.append(len(b) // 4)

            def push(self):
                pass

            def cancel(self):
                pass

        class Iio:
            pass

        self.iio = Iio()
        self.iio.Context, self.iio.Buffer = Context, Buffer


class PlutoWideTest(unittest.TestCase):
    def setUp(self):
        self.saved = pluto._iio

    def tearDown(self):
        pluto._iio = self.saved
        pluto._WIDE_RX.clear()

    def use(self, fake):
        pluto._iio = fake.iio
        saved = pluto.DEFAULT_URI
        pluto.DEFAULT_URI = "usb:fake"                      # v0.56.2: wide only on usb:
        self.addCleanup(setattr, pluto, "DEFAULT_URI", saved)

    def test_wide_rx_rate_and_spectrum(self):
        fake = FakeAd9361(tone_hz=1.5e6)           # 1.5 MHz from the centre: outside the old 0.96 MHz view
        self.use(fake)
        rx = pluto.PlutoRx(432e6, 100e3, None, "usb:fake", wide=True)
        try:
            self.assertTrue(rx.wide)
            self.assertEqual(rx.rate, pluto.WIDE_RATE)
            self.assertEqual(float(fake.clock.value), pluto.WIDE_RATE)
            self.assertTrue(pluto.wide_rx_open())
            x = rx.read(65536)
            f = np.fft.fftshift(np.fft.fftfreq(len(x), 1 / rx.rate))
            peak = f[np.argmax(np.abs(np.fft.fftshift(np.fft.fft(x))))]
            self.assertAlmostEqual(peak, 1.5e6, delta=200)
        finally:
            rx.close()
        self.assertFalse(pluto.wide_rx_open())

    def test_network_link_stays_narrow(self):
        """v0.56.2: on ip: (~5.5 MS/s at most) the 4.8 MS/s lost blocks: 2.4 MS/s there, wide only on usb:."""
        fake = FakeAd9361()
        self.use(fake)
        rx = pluto.PlutoRx(432e6, 100e3, None, "ip:192.168.2.1", wide=True)
        try:
            self.assertFalse(rx.wide)
            self.assertEqual(float(fake.clock.value), pluto.SHARED_RATE)
            self.assertFalse(pluto.wide_rx_open())
        finally:
            rx.close()
        self.assertTrue(pluto.wide_link("usb:1.31.5"))
        self.assertFalse(pluto.wide_link("ip:pluto.local"))

    def test_narrow_when_asked(self):
        fake = FakeAd9361()
        self.use(fake)
        rx = pluto.PlutoRx(432e6, 100e3, None, "ip:fake")
        try:
            self.assertFalse(rx.wide)
            self.assertEqual(rx.rate, 1.2e6)
            self.assertFalse(pluto.wide_rx_open())
        finally:
            rx.close()

    def test_not_wide_under_a_datv_tx(self):
        fake = FakeAd9361(tx_on=True, tx_rate=2.4e6)   # tx_dvbs.py on air at 2.4 MS/s
        self.use(fake)
        rx = pluto.PlutoRx(432e6, 100e3, None, "usb:fake", wide=True)
        try:
            self.assertFalse(rx.wide)
            self.assertEqual(float(fake.clock.value), 2.4e6)   # the TX clock is not touched
        finally:
            rx.close()

    def test_narrow_tx_follows_the_wide_rx(self):
        fake = FakeAd9361(tone_hz=0.2e6)
        self.use(fake)
        rx = pluto.PlutoRx(2400.2e6, 100e3, None, "usb:fake", wide=True)
        try:
            tx = pluto.PlutoTx(2400.1e6, pluto.SHARED_RATE, -30.0, "ip:fake")
            self.assertIsNotNone(tx.up)
            self.assertEqual(tx.dac_rate, pluto.WIDE_RATE)
            self.assertEqual(float(fake.clock.value), pluto.WIDE_RATE)    # the RX clock stays
            self.assertIsNone(tx.foreign_change())
            tx.write(np.ones(3 * tx.block, np.complex64))
            self.assertEqual(sum(fake.written), 6 * tx.block)               # x2 samples to the DAC
            tx.close()
            self.assertIsNone(rx.foreign_rx())
        finally:
            rx.close()

    def test_tx_alone_unchanged(self):
        fake = FakeAd9361()
        self.use(fake)
        tx = pluto.PlutoTx(2400.1e6, pluto.SHARED_RATE, -30.0, "ip:fake")
        self.assertIsNone(tx.up)
        self.assertEqual(float(fake.clock.value), pluto.SHARED_RATE)
        tx.close()

    def test_interp2_clean(self):
        fs = pluto.SHARED_RATE
        for f0 in (100e3, 900e3):
            x = np.exp(2j * np.pi * f0 * np.arange(120000) / fs).astype(np.complex64)
            it = pluto.Interp2()
            y = np.concatenate([it.run(x[i:i + 5003]) for i in range(0, len(x), 5003)])[1000:1000 + 131072]
            self.assertLess(np.max(np.abs(np.abs(y) - 1)), 0.01)            # constant envelope kept
            Y = np.abs(np.fft.fft(y * np.hanning(len(y)))) ** 2
            fr = np.fft.fftfreq(len(y), 1 / (2 * fs))
            main = Y[np.argmin(np.abs(fr - f0))]
            spur = Y[np.abs(fr - f0) > 20e3].max()
            self.assertLess(10 * np.log10(spur / main), -70)

    def test_sdr_audio_wide_receiver(self):
        import sdr_audio
        fake = FakeAd9361(tone_hz=0.0)
        self.use(fake)
        saved, saved_uri = sdr_audio.PLUTO_WIDE_OK, pluto.DEFAULT_URI
        pluto.DEFAULT_URI = "usb:fake"                          # v0.56.2: wide only on the USB link
        try:
            src, centre = sdr_audio.open_receiver("pluto", 432.2, None, lo_mhz=0.0)
            self.assertEqual(src.rate, pluto.WIDE_RATE)
            src.close()
            sdr_audio.PLUTO_WIDE_OK = lambda: False             # DVB-S2 with the Pluto as TX board
            src, centre = sdr_audio.open_receiver("pluto", 432.2, None, lo_mhz=0.0)
            self.assertEqual(src.rate, 1.2e6)
            src.close()
        finally:
            sdr_audio.PLUTO_WIDE_OK, pluto.DEFAULT_URI = saved, saved_uri

    def test_sweep_tunings(self):
        import rx_band
        fake = FakeAd9361()
        self.use(fake)
        narrow = rx_band.PlutoSweep(0.0, None, "ip:fake", low=430.0, high=440.0)
        wide = rx_band.PlutoSweep(0.0, None, "usb:fake", low=430.0, high=440.0, wide=True)
        self.assertLess(len(wide.centers), len(narrow.centers))
        self.assertGreaterEqual(wide.centers[0] - 1.9, 430.0 - 1e-6)
        self.assertLessEqual(wide.centers[-1] + 1.9, 440.0 + 1.0)
        nb = rx_band.PlutoSweep(9750.0, None, "usb:fake", low=10489.5, high=10490.0, wide=True)
        self.assertFalse(nb.wide)                                   # NB keeps its fine bins
        busy = FakeAd9361(tx_on=True)
        self.use(busy)
        sdr = wide.open()                                           # TX on air: back to the 2.4 MS/s sweep
        try:
            self.assertFalse(wide.wide)
            self.assertEqual(wide.rate, 2.4e6)
            self.assertEqual(len(wide.centers), len(narrow.centers))
        finally:
            sdr.close()

    def test_sdr_audio_chain(self):
        """A tone 1 kHz above the dial (USB) through the wide receiver: 1 kHz audio, spectrum 3.84 MHz wide."""
        import sdr_audio
        fake = FakeAd9361(tone_hz=sdr_audio.HW_OFFSET + 1000.0)
        self.use(fake)
        a = sdr_audio.SdrAudio("pluto", 432.2, "USB", None, lo_mhz=0.0)
        try:
            self.assertEqual(a.src.rate, pluto.WIDE_RATE)
            t = time.time() + 8
            got = []
            while time.time() < t and sum(len(c) for c in got) < sdr_audio.FS * 1.5:
                got.append(a.take())
                time.sleep(0.05)
            x = np.concatenate(got)[int(sdr_audio.FS * 0.5):]
            self.assertGreater(len(x), sdr_audio.FS * 0.5)
            f = np.fft.rfftfreq(len(x), 1 / sdr_audio.FS)
            self.assertAlmostEqual(f[np.argmax(np.abs(np.fft.rfft(x * np.hanning(len(x)))))], 1000.0, delta=15)
            self.assertIsNotNone(a.wide)
            self.assertAlmostEqual(a.wide[1], pluto.WIDE_RATE * 0.8)
            lo, hi = a.window_mhz()
            self.assertGreater(hi - lo, 3.5)
        finally:
            a.close()


if __name__ == "__main__":
    unittest.main()
