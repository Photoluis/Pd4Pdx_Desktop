"""v0.64.0: PLUTO+ (10 MS/s receiver of another AD936x board) and the DHCP server of the direct cable. No hardware."""
import os
import socket
import struct
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np

import dhcp_cable as D
import pluto
import pluto_plus as P
import sdr_audio

MAC = bytes.fromhex("02005e102030")


def request(kind, host=b"libresdr", vendor=b"udhcp 1.38.0", want=None, server=None):
    d = struct.pack("!BBBB", 1, 1, 6, 0) + b"\x11\x22\x33\x44" + b"\0" * 20 + MAC + b"\0" * 10 + b"\0" * 192 + D.COOKIE
    d += bytes([53, 1, kind])
    for code, v in ((12, host), (60, vendor), (50, want and socket.inet_aton(want)), (54, server and socket.inet_aton(server))):
        if v:
            d += bytes([code, len(v)]) + v
    return d + b"\xff"


def options(p):
    out, i = {}, 240
    while p[i] != 255:
        out[p[i]] = p[i + 2:i + 2 + p[i + 1]]
        i += 2 + p[i + 1]
    return out


class TestDhcp(unittest.TestCase):
    ME = "169.254.7.7"

    def test_offer_and_ack(self):
        for kind, name, code in ((1, "OFFER", 2), (3, "ACK", 5)):
            k, p = D.answer(D.parse(request(kind, want=D.GIVE if kind == 3 else None)), self.ME)
            self.assertEqual(k, name)
            self.assertEqual(p[4:8], b"\x11\x22\x33\x44")
            self.assertEqual(p[28:34], MAC)
            self.assertEqual(socket.inet_ntoa(p[16:20]), D.GIVE)
            o = options(p)
            self.assertEqual((o[53][0], socket.inet_ntoa(o[54]), socket.inet_ntoa(o[1])), (code, self.ME, D.MASK))
            self.assertFalse({3, 6} & set(o))              # no gateway, no DNS

    def test_only_boards(self):
        for host, vendor in ((b"DESKTOP-1", b"MSFT 5.0"), (b"phone", b"android-dhcp-14"), (None, None)):
            self.assertEqual(D.answer(D.parse(request(1, host, vendor)), self.ME), (None, None))
        self.assertEqual(D.answer(D.parse(request(1, b"pluto", None)), self.ME)[0], "OFFER")

    def test_other_server_and_other_address(self):
        self.assertEqual(D.answer(D.parse(request(3, server="192.168.1.1")), self.ME), (None, None))
        k, p = D.answer(D.parse(request(3, want="192.168.1.50")), self.ME)
        self.assertEqual((k, p[16:20]), ("NAK", b"\0" * 4))

    def test_garbage(self):
        for d in (b"", b"\x01" * 100, request(1)[:250], os.urandom(400), request(1)[:-1] + b"\x0c\xff"):
            D.answer(D.parse(d), self.ME)                  # no exception

    def test_never_on_a_network_with_a_router(self):
        self.assertEqual(D.link_local(["192.168.1.5", "10.0.0.2", "172.16.0.3", "169.254.7.7", D.GIVE]), ["169.254.7.7"])
        s = D.CableDhcp(addresses=lambda: ["192.168.1.5"])
        s._follow()
        self.assertEqual((s.socks, s.status), ({}, "wait"))

    def test_server_over_a_real_socket(self):
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.bind(("127.0.0.1", 0))
        client.settimeout(3)
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        with mock.patch.object(D, "link_local", lambda a: a):
            s = D.CableDhcp(addresses=lambda: ["127.0.0.1"], period=0.2)
            s.PORT, s.CLIENT = port, client.getsockname()
            s.start()
            try:
                time.sleep(0.4)
                client.sendto(request(3, want=D.GIVE), ("127.0.0.1", port))
                self.assertEqual(options(client.recvfrom(2048)[0])[53][0], 5)
                time.sleep(0.1)
                self.assertEqual(s.events, [("libresdr", MAC.hex(":"), D.GIVE)])
            finally:
                s.stop()
                client.close()
        self.assertFalse(s.is_alive())


class Attr:
    def __init__(self, v):
        self.value = v


class Chan:
    def __init__(self, **a):
        self.attrs = {k: Attr(v) for k, v in a.items()}


class Ctx:
    def __init__(self, powerdown):
        self.lo = Chan(powerdown=powerdown)

    def find_device(self, n):
        return self if n == "ad9361-phy" else None

    def find_channel(self, n, out):
        return self.lo if (n, out) == ("altvoltage1", True) else None


class Store(dict):
    def value(self, k, d=None):
        return self.get(k, d)


class TestPlus(unittest.TestCase):
    def test_tx_oscillator_off(self):
        c = Ctx("0")
        self.assertTrue(P.quiet_tx(c))
        self.assertEqual(c.lo.attrs["powerdown"].value, "1")
        self.assertFalse(P.quiet_tx(c))

    def test_address(self):
        self.assertEqual(P.uri_of(Store()), "")
        self.assertEqual(P.uri_of(Store(plutoplus_link="cable")), P.CABLE_URI)
        self.assertEqual(P.uri_of(Store(plutoplus_uri="192.168.1.9", plutoplus_link="cable")), "ip:192.168.1.9")

    def test_never_the_other_pluto(self):
        with self.assertRaises(ValueError):
            P.open_rx(Store(plutoplus_uri="10.0.0.8", pluto_uri="ip:10.0.0.8"), 435e6, 100e3)
        c = Ctx("0")
        c.attrs = {"hw_model": "Pluto", "hw_serial": "abc"}
        c.set_timeout = lambda t: None
        lib = mock.Mock(Context=lambda u: c)
        with mock.patch.object(P, "reachable", lambda *a: True), mock.patch.object(pluto, "available", lambda: True), \
                mock.patch.object(pluto, "load_iio", lambda: lib):
            self.assertTrue(P.probe("ip:10.0.0.9", "ip:10.0.0.8", "abc")["same"])
            self.assertEqual(c.lo.attrs["powerdown"].value, "0")   # the Pluto of the other tile is not touched
            f = P.probe("ip:10.0.0.9", "ip:10.0.0.8", "xyz")
            self.assertTrue(f["quieted"] and not f["same"])

    def test_absent_board_is_quick(self):
        t = time.time()
        self.assertIsNone(P.probe("ip:127.0.0.1"))
        self.assertLess(time.time() - t, 3)

    def test_front_keeps_frequency_and_level(self):
        """10 MS/s -> Front -> Demod: a carrier 1 kHz above the USB dial = a 1 kHz tone, wherever the dial is."""
        rate, n = 10.0e6, 500_000
        for off in (150e3, -3.2e6, 2.71e6):
            fr = sdr_audio.Front(rate)
            dm = sdr_audio.Demod(fr.out_rate, "USB")
            dm.offset_hz = fr.tune(off)
            out, k = [], 0
            for _ in range(24):
                x = 0.1 * np.exp(2j * np.pi * (off + 1000.0) / rate * (k + np.arange(n))).astype(np.complex64)
                k += n
                y = fr.run(x)
                if len(y):
                    out.append(dm.audio(dm.baseband(y)))
            a = np.concatenate(out)[-sdr_audio.FS // 2:]
            S = np.abs(np.fft.rfft(a * np.hanning(len(a))))
            f = np.fft.rfftfreq(len(a), 1 / sdr_audio.FS)
            self.assertLess(abs(f[S.argmax()] - 1000), 3)
            S[abs(f - 1000) < 40] = 0
            self.assertLess(20 * np.log10(S.max() / np.abs(np.fft.rfft(a * np.hanning(len(a)))).max()), -45)

    def test_front_moves_only_when_needed(self):
        fr = sdr_audio.Front(10e6)
        fr.tune(150e3)
        ch = fr.ch
        self.assertAlmostEqual(fr.tune(300e3) + fr.off, 300e3, places=3)
        self.assertIs(fr.ch, ch)
        self.assertAlmostEqual(fr.tune(-2e6) + fr.off, -2e6, places=3)
        self.assertIsNot(fr.ch, ch)


if __name__ == "__main__":
    unittest.main()
