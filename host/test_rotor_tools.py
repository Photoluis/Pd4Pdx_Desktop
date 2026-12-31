"""v0.57.1: rotor tools (offset, presets, astro, wind, remote servers on 127.0.0.1 only)."""
import datetime
import json
import socket
import time
import unittest
import urllib.request

import rotor_tools as RT


class FakeRot:
    def __init__(self):
        self.az, self.el, self.has_el, self.online = 100.0, 10.0, True, True
        self.sent = []

    def goto(self, az, el=None):
        self.sent.append((az, el))

    def stop(self):
        self.sent.append("stop")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Tests(unittest.TestCase):
    def test_offset(self):
        r = FakeRot()
        o = RT.OffsetRotor(r, az_off=-5, el_off=2)
        self.assertAlmostEqual(o.az, 95.0)
        self.assertAlmostEqual(o.el, 12.0)
        o.goto(0, 30)
        self.assertAlmostEqual(r.sent[-1][0], 5.0)
        self.assertAlmostEqual(r.sent[-1][1], 28.0)
        self.assertTrue(o.has_el)
        self.assertAlmostEqual(RT.calibrate(358, 2), 4.0)
        self.assertAlmostEqual(RT.calibrate(10, 5, "el"), -5.0)

    def test_presets(self):
        p = RT.load_presets("")
        self.assertEqual(len(p), 12)
        p[3] = {"name": "W EUROPE", "az": 300, "el": 0}
        q = RT.load_presets(RT.dump_presets(p))
        self.assertEqual(q[3]["az"], 300.0)
        self.assertEqual(RT.load_presets("garbage")[0]["name"], "P1")

    def test_astro(self):
        self.assertAlmostEqual(RT.parse_ra("5h34m31.9s"), 5.5755, 3)
        self.assertAlmostEqual(RT.parse_dec("+22d00m52s"), 22.0144, 3)
        self.assertAlmostEqual(RT.parse_dec("-5 23 28"), -5.391, 2)
        # Sun at local noon in summer from JN61FV (~41.9 N 12.5 E): high in the south
        t = datetime.datetime(2026, 6, 21, 11, 10)
        az, el = RT.astro_azel("sun", 41.9, 12.5, t)
        self.assertTrue(150 < az < 210 and el > 65, (az, el))
        az, el = RT.astro_azel("radec", 41.9, 12.5, t, ra=RT.parse_ra("5:34:31.9"), dec=RT.parse_dec("22:00:52"))
        self.assertTrue(0 <= az < 360 and -90 <= el <= 90)
        s = RT.next_setting("moon", 41.9, 12.5, t)
        self.assertTrue(s is None or s > t)

    def test_wind(self):
        txt = json.dumps({"current": {"wind_speed_10m": 42.0, "wind_direction_10m": 270, "wind_gusts_10m": 60}})
        self.assertEqual(RT.parse_wind(txt), (42.0, 60.0, 270.0))
        self.assertEqual(RT.wind_target(270), 270)
        self.assertEqual(RT.wind_target(300, "across"), 30)

    def test_commands(self):
        rm = RT.Remote()
        rm.update(az=123.4, el=5.0)
        RT.pst_command("<PST><AZIMUTH>210</AZIMUTH><ELEVATION>15</ELEVATION></PST>", rm)
        self.assertEqual(RT.pst_command("<PST>AZ?</PST>", rm), "AZ:123.4")
        RT.pst_command("<PST><STOP>1</STOP></PST>", rm)
        self.assertEqual(rm.take(), [("goto", 210.0, 15.0), ("stop",)])
        self.assertEqual(RT.rotctld_command("p", rm)[0], "123.400000\n5.000000\n")
        self.assertEqual(RT.rotctld_command("P 45 10", rm)[0], "RPRT 0\n")
        self.assertEqual(RT.rotctld_command("\\set_pos 46 11", rm)[0], "RPRT 0\n")
        self.assertEqual(RT.rotctld_command("XX", rm)[0], "RPRT -4\n")
        self.assertTrue(RT.rotctld_command("q", rm)[1])
        self.assertEqual(rm.take(), [("goto", 45.0, 10.0), ("goto", 46.0, 11.0)])

    def test_servers(self):
        rm = RT.Remote()
        rm.update(az=77.0, el=3.0, online=True)
        sv = RT.Servers(rm)
        pu, pt, pw = free_port(), free_port(), free_port()
        try:
            self.assertTrue(sv.start_udp(pu))
            self.assertTrue(sv.start_tcp(pt))
            self.assertTrue(sv.start_web(pw, pin="1234"))
            # UDP: GOTO, then AZ? answered on port + 1
            ans = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            ans.bind(("127.0.0.1", pu + 1))
            ans.settimeout(2)
            c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            c.sendto(b"<PST><AZIMUTH>200</AZIMUTH></PST>", ("127.0.0.1", pu))
            c.sendto(b"<PST>AZ?</PST>", ("127.0.0.1", pu))
            self.assertEqual(ans.recv(100), b"AZ:77.0")
            ans.close()
            c.close()
            # TCP rotctld
            t = socket.create_connection(("127.0.0.1", pt), timeout=2)
            t.sendall(b"p\nP 10 20\nq\n")
            buf = b""
            while True:
                d = t.recv(100)
                if not d:
                    break
                buf += d
            t.close()
            self.assertEqual(buf, b"77.000000\n3.000000\nRPRT 0\n")
            # web
            base = f"http://127.0.0.1:{pw}"
            self.assertIn(b"ROTATOR", urllib.request.urlopen(base + "/", timeout=2).read())
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(base + "/api/stop", timeout=2)
            s = json.loads(urllib.request.urlopen(base + "/api/goto?az=33&el=4&pin=1234", timeout=2).read())
            self.assertEqual(s["az"], 77.0)
            time.sleep(0.1)
            self.assertEqual(rm.take(), [("goto", 200.0, None), ("goto", 10.0, 20.0), ("goto", 33.0, 4.0)])
        finally:
            sv.stop_all()


if __name__ == "__main__":
    unittest.main()
