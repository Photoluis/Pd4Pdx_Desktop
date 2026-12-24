"""v0.26.0: satellite tracking, transmitters, signal following, rotators (fakes, no hardware, no network)."""
import datetime
import os
import tempfile
import unittest

import numpy as np

import lmx_cw
import rotor as R
import rx_iq
import sat_track as S

import satellites

_L1 = "1 25544U 98067A   26357.50000000  .00016717  00000-0  30000-3 0  999"
_L2 = "2 25544  51.6400 120.0000 0005000  90.0000 270.0000 15.50000000 4000"
ISS_TLE = ("ISS (ZARYA)", _L1 + str(satellites.tle_checksum(_L1)), _L2 + str(satellites.tle_checksum(_L2)))


class TxTest(unittest.TestCase):
    def test_bundled_file(self):
        tx = S.read_tx(S.BUNDLED_TX)
        self.assertGreater(len(tx), 40)
        umka = tx["UMKA-1"]
        self.assertTrue(any(r[6] == "SSTV" and abs(r[3] - 437.625) < 1e-6 for r in umka))
        self.assertTrue(any(r[6] == "DATV" for r in tx["QO-100"]))

    def test_classes(self):
        self.assertEqual(S.tx_class("FM", "SSTV downlink", 437.6, 0), "SSTV")
        self.assertEqual(S.tx_class("USB", "", 435.6, 145.9, "TRANSPONDER"), "SSB")
        self.assertEqual(S.tx_class("AFSK", "", 145.825, 0), "APRS")
        self.assertEqual(S.tx_class("GMSK", "", 437.0, 0), "DATA")
        self.assertEqual(S.tx_label("TRANSPONDER", "SSB", 1), "LINEAR INVERTING")
        self.assertEqual(S.demod_of(("DOWNLINK", 0, 0, 437.6, 437.6, "SSTV", "SSTV", 0, 0, "")), "FM")
        self.assertEqual(S.demod_of(("DOWNLINK", 0, 0, 145.9, 145.9, "CW", "CW", 0, 0, "")), "CW")

    def test_satnogs_rows_and_tags(self):
        data = [{"norad_cat_id": 57172, "alive": True, "status": "active", "downlink_low": 437625000,
                 "mode": "FM", "description": "SSTV", "service": "Amateur", "type": "Transmitter"},
                {"norad_cat_id": 57172, "alive": False, "status": "active", "downlink_low": 437000000,
                 "mode": "CW", "service": "Amateur"}]
        rows = S.satnogs_rows(data)
        self.assertEqual(len(rows["UMKA-1"]), 1)
        cls, bands = S.tx_tags(rows["UMKA-1"])
        self.assertEqual((cls, bands), (["SSTV"], ["70CM"]))
        self.assertEqual(len(rows["QO-100"]), 2)           # the Pd4Pdx additions without SatNOGS rows

    def test_write_read_and_italian_words(self):
        d = tempfile.mkdtemp(prefix="pd4pdx_test_")
        p = os.path.join(d, "tx.conf")
        with open(p, "w", encoding="utf-8") as f:
            f.write("ISS|RIPETITORE|145.99|145.99|437.8|437.8|FM STRETTA|FM|0|0|repeater\n")
        r = S.read_tx(p)["ISS"][0]
        self.assertEqual((r[0], r[5]), ("REPEATER", "FM NARROW"))
        S.write_tx(p, {"ISS": [r]}, "test")
        self.assertEqual(S.read_tx(p)["ISS"][0], r)


class OrbitTest(unittest.TestCase):
    def setUp(self):
        import ephem
        self.sat = ephem.readtle(*ISS_TLE)
        lat, lon = S.loc_to_ll("JN80PS")
        self.obs = S.observer(lat, lon)
        self.t0 = datetime.datetime(2026, 12, 23, 12, 0, 0)

    def test_locator(self):
        lat, lon = S.loc_to_ll("JN80PS")
        self.assertAlmostEqual(lat, 40.77, 1)
        self.assertAlmostEqual(lon, 17.29, 1)
        with self.assertRaises(ValueError):
            S.loc_to_ll("X1")

    def test_passes_and_doppler(self):
        ps = S.passes(self.sat, self.obs, self.t0, 24, 4)
        self.assertGreaterEqual(len(ps), 3)
        for aos, tca, mx, los, _a, _b in ps:
            self.assertTrue(aos < tca < los)
            self.assertTrue(0 < mx <= 90)
            self.assertLess((los - aos).total_seconds(), 16 * 60)
        aos, tca, _mx, los, _a, _b = ps[0]
        early = S.state(self.sat, self.obs, aos + datetime.timedelta(seconds=30), dl_mhz=437.8)
        late = S.state(self.sat, self.obs, los - datetime.timedelta(seconds=30), dl_mhz=437.8)
        self.assertGreater(early["dl_doppler_hz"], 3000)       # approaching: higher
        self.assertLess(late["dl_doppler_hz"], -3000)          # going away: lower
        self.assertLess(abs(early["dl_doppler_hz"]), 12000)


class FollowTest(unittest.TestCase):
    def tone(self, f_hz, snr_db, rate=48000.0, n=16384, seed=1):
        rng = np.random.default_rng(seed)
        t = np.arange(n) / rate
        noise = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
        a = 10 ** (snr_db / 20) * 0.05
        return (a * np.exp(2j * np.pi * f_hz * t) + noise * 0.05 / 10).astype(np.complex64)

    def test_lock_and_follow(self):
        f = S.Follower()
        x = self.tone(2500, 40)
        for _ in range(20):
            f.step(S.spectrum_db(x, 1024), 48000.0, 6000.0, True)
        self.assertTrue(f.locked)
        self.assertLess(abs(f.offset - 2500), 60)

    def test_outside_window_and_follow_off(self):
        f = S.Follower()
        x = self.tone(9000, 40)                                # outside +-3 kHz: not followed
        f.step(S.spectrum_db(x, 1024), 48000.0, 3000.0, True)
        self.assertLess(abs(f.offset), 1)
        g = S.Follower()
        g.step(S.spectrum_db(self.tone(1000, 40), 1024), 48000.0, 3000.0, False)
        self.assertTrue(g.locked)
        self.assertEqual(g.offset, 0.0)

    def test_lost_in_noise(self):
        f = S.Follower()
        f.locked, f.offset = True, 500.0
        rng = np.random.default_rng(3)
        x = (rng.standard_normal(16384) + 1j * rng.standard_normal(16384)).astype(np.complex64)
        f.step(S.spectrum_db(x, 1024), 48000.0, 3000.0, True)
        self.assertFalse(f.locked)
        self.assertEqual(f.offset, 0.0)


class FakeSerial:
    def __init__(self, combi):
        self.combi = combi
        self.written = []
        self.pending = b""

    def write(self, b):
        self.written.append(b)
        if b == b"\x02A?\r":
            self.pending += b"\x02A,?,%s,R\r" % (b"1805" if self.combi else b"181")
        elif b == b"\x02B?\r":
            self.pending += b"\x02B,?,0452,R\r"

    def read(self, n):
        d, self.pending = self.pending[:n], self.pending[n:]
        if not d:
            import time
            time.sleep(0.01)
        return d

    def close(self):
        pass


class RotorTest(unittest.TestCase):
    def wait(self, r):
        import time
        t = time.time()
        while time.time() - t < 3 and not (r.online and r.az is not None and (not r.has_el or r.el is not None)):
            time.sleep(0.05)

    def test_combitrack(self):
        fake = FakeSerial(True)
        r = R.open_rotor("combitrack", port="COMX", port_factory=lambda p: fake)
        self.wait(r)
        self.assertEqual((r.az, r.el), (180.5, 45.2))
        r.goto(200.04, 30.0)
        r.stop()
        r.close()
        sent = b"".join(fake.written)
        self.assertIn(b"\x02AG2000\r", sent)
        self.assertIn(b"\x02BG0300\r", sent)
        self.assertIn(b"\x02AG9999\r", sent)
        for c in (b"W", b"\x02AE", b"\x02AD", b"\x02AC", b"\x02AK", b"\x02AF", b"\x02AI"):
            self.assertNotIn(c, sent.replace(b"\x02AG", b"").replace(b"\x02BG", b""))

    def test_prosistel_serial(self):
        fake = FakeSerial(False)
        r = R.open_rotor("prosistel_usb", port="COMX", port_factory=lambda p: fake)
        self.wait(r)
        self.assertEqual(r.az, 181)
        self.assertIsNone(r.el)
        r.goto(361.2, 40)
        r.stop()
        r.close()
        sent = b"".join(fake.written)
        self.assertIn(b"\x02AG001\r", sent)
        self.assertIn(b"\x02AG997\r", sent)
        self.assertNotIn(b"\x02B", sent)

    def test_prosistel_wifi(self):
        calls = []

        def http(path, data=None):
            calls.append((path, data))
            if path == "/api/status":
                return 200, '{"currentAzimuth": 123, "positionValid": true}'
            return 200, "OK"
        r = R.open_rotor("prosistel_wifi", "10.0.0.9", http=http)
        self.assertTrue(r.read())
        self.assertEqual(r.az, 123)
        r.goto(90.4)
        r.stop()
        self.assertIn(("/goto", {"az": 90}), calls)
        self.assertIn(("/stop", {}), calls)

    def test_aim(self):
        self.assertIsNone(R.aim(100, -2, True, 0))
        self.assertEqual(R.aim(370, 95, True), (10, 90.0))
        self.assertEqual(R.aim(10, 20, False), (10, None))
        self.assertFalse(R.needs_move(359, 10, 1, 10, 2.5))
        self.assertTrue(R.needs_move(355, 10, 1, 10, 2.5))
        self.assertTrue(R.needs_move(None, None, 1, None))


class CwScheduleTest(unittest.TestCase):
    def test_schedule_matches_elements(self):
        text = "CQ DE IZ7PDX <AR>"
        sc = lmx_cw.char_schedule(text, 20)
        self.assertEqual([text[a:b] for _s, _e, a, b, _c in sc],
                         ["C", "Q", "D", "E", "I", "Z", "7", "P", "D", "X", "<AR>"])
        self.assertAlmostEqual(sc[-1][1], lmx_cw.duration_s(text, 20), 6)
        for (s0, e0, *_r), (s1, _e1, *_q) in zip(sc, sc[1:]):
            self.assertGreater(s1, e0)


class LnbTest(unittest.TestCase):
    def test_uplink_in_rx_field(self):
        self.assertAlmostEqual(rx_iq.rx_downlink(2400.216, 9750), 10489.716, 6)
        self.assertEqual(rx_iq.rx_downlink(2400.216, 0), 2400.216)
        self.assertAlmostEqual(rx_iq.if_frequency(10489.716, 9750), 739.716, 6)
        self.assertEqual(rx_iq.if_frequency(2400.216, 9750), 2400.216)      # was -7349.784


if __name__ == "__main__":
    unittest.main()
