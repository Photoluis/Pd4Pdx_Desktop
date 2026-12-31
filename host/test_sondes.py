"""v0.61.0: RS41 decoder (our own) and the SondeHub store, without network and without radio."""
import datetime
import unittest

import rs41
import sondes as S


class Rs41Tests(unittest.TestCase):
    def test_crc_and_frame(self):
        self.assertEqual(rs41.crc16(b"123456789"), 0x29B1)          # CRC-16/CCITT-FALSE check value
        r = rs41.parse_frame(rs41.build_frame(serial="V4730518", frame_nb=321, lat=41.17, lon=15.04, alt=1532.6))
        self.assertEqual(r["serial"], "V4730518")
        self.assertEqual(r["frame"], 321)
        self.assertAlmostEqual(r["lat"], 41.17, places=5)
        self.assertAlmostEqual(r["lon"], 15.04, places=5)
        self.assertAlmostEqual(r["alt"], 1532.6, delta=0.05)
        self.assertEqual(r["time"], datetime.datetime(2026, 12, 30, 12, 0))
        self.assertAlmostEqual(r["vel_v"], 5.0, delta=0.05)
        self.assertAlmostEqual(r["heading"], 306.87, delta=0.2)

    def test_header_matches_mask(self):
        x = rs41.xor_mask(rs41.HEADER_BYTES)
        self.assertEqual(x, bytes((0x10, 0xB6, 0xCA, 0x11, 0x22, 0x96, 0x12, 0xF8)))
        bits = "".join(str((b >> i) & 1) for b in x for i in range(8))
        self.assertEqual(bits, rs41.HEADER_BITS)

    def test_bad_crc_dropped(self):
        f = bytearray(rs41.build_frame())
        f[rs41.BLOCKS_AT + 5] ^= 0xFF                                # inside the status block
        r = rs41.parse_frame(bytes(f))
        self.assertNotIn("serial", r)
        self.assertIn(0x79, r["crc_bad"])
        self.assertIn("lat", r)                                      # the GPS block is still good

    def test_demodulator(self):
        frs = [rs41.build_frame(frame_nb=10 + i, alt=20000 + 5 * i) for i in range(6)]
        for snr, off in ((None, 0.0), (6, 1500.0), (3, -2000.0)):
            iq = rs41.modulate(frs, snr_db=snr, offset_hz=off)
            rx = rs41.Rs41Rx(48000)
            out = []
            for i in range(0, len(iq), 4800):
                out += rx.push_iq(iq[i:i + 4800])
            good = [o for o in out if o.get("serial") == "T1234567" and "lat" in o]
            self.assertGreaterEqual(len(good), 5, (snr, off))
            self.assertEqual(good[-1]["frame"], 15)

    def test_inverted_polarity(self):
        frs = [rs41.build_frame(frame_nb=i) for i in range(4)]
        iq = rs41.modulate(frs).conj()                                # spectrum inverted = bits inverted
        rx = rs41.Rs41Rx(48000)
        out = []
        for i in range(0, len(iq), 4800):
            out += rx.push_iq(iq[i:i + 4800])
        self.assertGreaterEqual(len(out), 3)


class SondeHubTests(unittest.TestCase):
    REC = {"V1": {"serial": "V1", "type": "RS41", "frequency": 405.8, "datetime": "2026-12-30T14:11:19.000Z",
                  "lat": 41.17, "lon": 15.04, "alt": 1532.6, "vel_h": 7.7, "vel_v": -3.1, "heading": 50.0},
           "M1": {"serial": "M1", "type": "M20", "frequency": 403.0, "datetime": "2026-12-30T13:48:21.000Z",
                  "lat": 41.66, "lon": 12.17, "alt": 9000.0, "vel_h": 8.0, "vel_v": 5.4, "heading": 335.0}}

    def test_store_and_landing(self):
        urls = []

        def get(url, timeout=0):
            urls.append(url)
            return self.REC
        d = S.fetch_nearby(41.9, 12.5, 300, get=get)
        self.assertIn("distance=300000", urls[0])
        st = S.Sondes()
        st.add_sondehub(d)
        v = st.get("V1")
        self.assertTrue(v["descending"])
        self.assertEqual(v["src"], {"SondeHub"})
        land = S.landing_estimate(v)
        self.assertIsNotNone(land)
        self.assertLess(land[2], 600)
        self.assertIsNone(S.landing_estimate(st.get("M1")))          # still climbing
        self.assertAlmostEqual(S.fall_time_s(1000, -5), 200 * 1.0, delta=15)

    def test_local_frame_joins(self):
        st = S.Sondes()
        r = rs41.parse_frame(rs41.build_frame(serial="V1", alt=1500.0))
        r["rx_utc"] = datetime.datetime.utcnow()
        st.add_local(r, 405.8)
        s = st.get("V1")
        self.assertIn("local", s["src"])
        self.assertEqual(s["frequency"], 405.8)

    def test_geometry(self):
        km, az = S.distance_az(41.0, 12.0, 42.0, 12.0)
        self.assertAlmostEqual(km, 111.2, delta=0.5)
        self.assertAlmostEqual(az, 0.0, delta=0.1)
        self.assertGreater(S.elevation(41.0, 12.0, 0, 41.5, 12.0, 20000), 15)
        self.assertEqual(S.type_info("RS41-SGP")[2], True)
        self.assertEqual(S.type_info("M20")[0], "Meteomodem")
        self.assertIn("radiosondy.info", S.page_links("V1")["radiosondy.info"])


if __name__ == "__main__":
    unittest.main()
