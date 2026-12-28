"""v0.51.0: rotators of other makers with fake ports (no hardware): GS-232, SPID, rotctld."""
import time
import unittest

import rotor as R


class FakeGs232:
    def __init__(self, style="B"):
        self.style, self.az, self.el, self.out, self.log = style, 123, 45, b"", []

    def write(self, b):
        self.log.append(b)
        c = b.strip()
        if c in (b"C2", b"C"):
            if self.style == "B":
                t = "AZ=%03d  EL=%03d" % (self.az, self.el) if c == b"C2" else "AZ=%03d" % self.az
            else:
                t = "+0%03d+0%03d" % (self.az, self.el) if c == b"C2" else "+0%03d" % self.az
            self.out += t.encode() + b"\r\n"
        elif c.startswith(b"W"):
            self.az, self.el = int(c[1:4]), int(c[5:8])
            self.out += b"\r"
        elif c.startswith(b"M"):
            self.az = int(c[1:4])
            self.out += b"\r"
        else:
            self.out += b"\r"

    def read(self, n):
        d, self.out = self.out[:n], self.out[n:]
        if not d:
            time.sleep(0.01)
        return d

    def close(self):
        pass


class FakeSpid(FakeGs232):
    def __init__(self):
        super().__init__()
        self.az, self.el, self.ph = 200.5, 30.0, 2

    def write(self, b):
        self.log.append(b)
        k = b[11]
        if k == 0x2F:
            self.az = int(b[1:5]) / b[5] - 360
            self.el = int(b[6:10]) / b[10] - 360
            return
        def digits(v):
            v = v + 360
            return [int(v // 100), int(v // 10 % 10), int(v % 10), int(round(v * 10)) % 10]
        self.out += b"W" + bytes(digits(self.az)) + bytes([self.ph]) + bytes(digits(self.el)) + bytes([self.ph]) + b" "


class FakeRotctld:
    def __init__(self):
        self.az, self.el, self.out, self.log = 10.0, 5.0, b"", []

    def sendall(self, b):
        self.log.append(b)
        c = b.decode().split()
        if c[0] == "p":
            self.out += b"%f\n%f\n" % (self.az, self.el)
        elif c[0] == "P":
            self.az, self.el = float(c[1]), float(c[2])
            self.out += b"RPRT 0\n"
        else:
            self.out += b"RPRT 0\n"

    def recv(self, n):
        d, self.out = self.out[:n], self.out[n:]
        return d

    def close(self):
        pass


def wait(cond, t=3.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class RotorMakers(unittest.TestCase):
    def test_parse_gs232(self):
        self.assertEqual(R.parse_gs232("AZ=123  EL=045\r\n", True), (123.0, 45.0))
        self.assertEqual(R.parse_gs232("+0123+0045\r\n", True), (123.0, 45.0))
        self.assertEqual(R.parse_gs232("+0270", False), (270.0, None))
        self.assertIsNone(R.parse_gs232("?>", True))

    def test_gs232_read_goto_stop(self):
        for style in ("A", "B"):
            f = FakeGs232(style)
            r = R.open_rotor("gs232", port="X", port_factory=lambda p: f)
            try:
                self.assertTrue(wait(lambda: r.online and r.az == 123 and r.el == 45), style)
                r.goto(200.4, 30.6)
                self.assertTrue(wait(lambda: r.az == 200 and r.el == 31))
                r.stop()
                self.assertTrue(wait(lambda: b"S\r" in f.log))
            finally:
                r.close()
        f = FakeGs232("B")
        r = R.open_rotor("gs232_az", port="X", port_factory=lambda p: f)
        try:
            r.goto(90, 40)
            self.assertTrue(wait(lambda: r.az == 90))
            self.assertIsNone(r.el)
            self.assertTrue(all(not x.startswith(b"W") for x in f.log))
        finally:
            r.close()

    def test_spid(self):
        p = R.Spid.packet(0x2F, 123.5, 45.0, 2, 2)
        self.assertEqual(len(p), 13)
        self.assertEqual(p[1:5], b"0967")                      # 2 * (360 + 123.5)
        f = FakeSpid()
        r = R.open_rotor("spid", port="X", port_factory=lambda p: f)
        try:
            self.assertTrue(wait(lambda: r.online and abs(r.az - 200.5) < 0.01 and r.el == 30))
            r.goto(15.0, 60.0)
            self.assertTrue(wait(lambda: abs(r.az - 15) < 0.01 and abs(r.el - 60) < 0.01))
            r.stop()
            self.assertTrue(wait(lambda: any(len(x) == 13 and x[11] == 0x0F for x in f.log)))
        finally:
            r.close()

    def test_rotctld(self):
        f = FakeRotctld()
        r = R.open_rotor("rotctld", address="localhost:4533", http=lambda a: f)
        try:
            self.assertEqual(r.addr, ("localhost", 4533))
            self.assertTrue(wait(lambda: r.online and r.az == 10 and r.el == 5))
            r.goto(181.25, 12.5)
            self.assertTrue(wait(lambda: abs(r.az - 181.2) < 0.1 and abs(r.el - 12.5) < 0.1))
            r.stop()
            self.assertTrue(wait(lambda: b"S\n" in f.log))
        finally:
            r.close()

    def test_last_goto_wins_stop_clears(self):
        f = FakeGs232("B")
        r = R.open_rotor("gs232", port="X", port_factory=lambda p: f)
        try:
            r.running_hold = True
            with r.qlock:
                pass
            r.goto(10, 10)
            r.goto(20, 20)
            r.stop()
            with r.qlock:
                q = list(r.queue)
            self.assertTrue(q == [("stop",)] or q == [])
        finally:
            r.close()


if __name__ == "__main__":
    unittest.main()
