"""Antenna rotators for the satellite tracking (as the Pd4Pdx EXP v0120-v0122 rotator.py).

- Prosistel D (azimuth only) through its Wi-Fi board (ESP8266, http://ADDRESS/api/status, POST /goto az=, /stop)
- Prosistel D (azimuth only) on a USB serial port, 9600 8N1: <STX>A?<CR> -> "A,?,180,R"; <STX>AGnnn<CR>; AG997 = stop
- Prosistel Combi-Track (AZ + EL) on a USB serial port, 9600 8N1: <STX>A?<CR> / <STX>B?<CR> -> "A,?,1800,R" (tenths);
  <STX>AGnnnn<CR> / <STX>BGnnnn<CR> = GOTO in tenths, G9999 = fast stop.
  Only these commands are ever sent: never W (EEPROM), C/c/z/K/F (calibration), I (labels), D (disable rotation).

A rotator moves only on goto() / stop(), called by the tracking the user starts. `port_factory` and `http` are for
the tests (no hardware)."""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

KINDS = (("none", "No rotator"), ("prosistel_wifi", "Prosistel D (AZ) · Wi-Fi"),
         ("prosistel_usb", "Prosistel D (AZ) · USB 9600"), ("combitrack", "Prosistel Combi-Track (AZ+EL) · USB 9600"))
STX, CR = b"\x02", b"\r"
ALLOWED = {b"A?", b"B?"}                    # read commands; G commands are built by goto()/stop() only


def frames(buf):
    """(frames without STX/CR, rest of the buffer)"""
    out = []
    while CR in buf:
        fr, buf = buf.split(CR, 1)
        i = fr.rfind(STX)
        out.append((fr[i + 1:] if i >= 0 else fr).decode("ascii", "replace").strip())
    return out, buf[-256:]


def parse_pos(fr):
    """'A,?,1800,R' -> ('A', 1800, 'R'); else None"""
    p = fr.split(",")
    if len(p) == 4 and p[0] in ("A", "B") and p[1] == "?" and p[2].strip().lstrip("-").isdigit():
        return p[0], int(p[2]), p[3].strip()[:1]
    return None


class Rotor:
    """Common interface: az, el (None = no elevation axis), online, error; read() refreshes, goto(), stop()."""
    has_el = False

    def __init__(self):
        self.az = self.el = None
        self.online = False
        self.error = ""
        self.lock = threading.Lock()

    def read(self):
        return self.online

    def goto(self, az, el=None):
        raise NotImplementedError

    def stop(self):
        pass

    def close(self):
        pass


class ProsistelWifi(Rotor):
    PERIOD_S = 2.0

    def __init__(self, address, http=None, timeout=2.5, background=False):
        super().__init__()
        a = (address or "prosistel.local").strip()
        self.base = a if a.startswith("http") else "http://" + a
        self.timeout = timeout
        self.http = http or self._http
        # v0.27.0: background=True (the GUI) = all the HTTP in a thread of its own; read()/goto()/stop() never wait.
        # Before, the 1 s tick of the satellite window read the status in the GUI thread: 80-100 ms every 2 s and
        # ~2.8 s for each new resolution of 'prosistel.local' (mDNS) = the whole program frozen for ~3 s.
        self.background = background
        self.ip_base = None                      # base URL with the address resolved once (mDNS is slow)
        self.cmds = []
        self.wake = threading.Event()
        self.running = background
        self.thread = None
        if background:
            self.thread = threading.Thread(target=self.loop, daemon=True)
            self.thread.start()

    def _resolved(self):
        """self.base with the host name replaced by its address, resolved once (again after a failure)."""
        if self.ip_base:
            return self.ip_base
        import socket
        u = urllib.parse.urlsplit(self.base)
        try:
            host = u.hostname or ""
            socket.inet_aton(host)
            self.ip_base = self.base                         # already an address
        except OSError:
            try:
                ip = socket.getaddrinfo(u.hostname, u.port or 80, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
                self.ip_base = u._replace(netloc=ip + (":%d" % u.port if u.port else "")).geturl()
            except (OSError, IndexError, UnicodeError):
                return self.base
        return self.ip_base

    def loop(self):
        next_read = 0.0
        while self.running:
            cmd = None
            with self.lock:
                if self.cmds:
                    cmd = self.cmds.pop(0)
            if cmd is not None:
                ok = cmd[0](*cmd[1:])
                if not ok and self.ip_base and self.ip_base != self.base:
                    self.ip_base = None                       # address changed? resolve again next time
                next_read = 0.0
                continue
            if time.time() >= next_read:
                if not self._read_now() and self.ip_base and self.ip_base != self.base:
                    self.ip_base = None
                next_read = time.time() + self.PERIOD_S
            self.wake.wait(max(0.05, next_read - time.time()))
            self.wake.clear()

    def _queue(self, *cmd):
        with self.lock:
            if cmd[0] == self._goto_now:                     # only the newest GOTO counts
                self.cmds = [c for c in self.cmds if c[0] != self._goto_now]
            self.cmds.append(cmd)
        self.wake.set()

    def close(self):
        self.running = False
        self.wake.set()

    def _http(self, path, data=None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(self._resolved() + path, data=body, headers={"Accept": "text/plain"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError) as e:
            return 0, str(getattr(e, "reason", e))

    def read(self):
        if self.background:
            return self.online                       # kept fresh by the thread
        return self._read_now()

    def _read_now(self):
        code, text = self.http("/api/status")
        if code != 200:
            self.online, self.error = False, ("HTTP %d" % code) if code else "no network"
            return False
        try:
            j = json.loads(text)
        except ValueError:
            self.online, self.error = False, "bad answer"
            return False
        self.online, self.error = True, ""
        if j.get("positionValid", True):
            self.az = float(j.get("currentAzimuth", -1)) % 360
        return True

    def goto(self, az, el=None):
        if self.background:
            self._queue(self._goto_now, az)
            return True
        return self._goto_now(az)

    def _goto_now(self, az):
        a = int(round(az)) % 360
        code, _t = self.http("/goto", {"az": a})
        if code in (404, 405):                    # firmware 1.1: GET only
            code, _t = self.http("/goto?az=%d" % a)
        if code != 200:
            self.error = "GOTO: HTTP %d" % code
        return code == 200

    def stop(self):
        if self.background:
            with self.lock:
                self.cmds = []                       # STOP wins over queued GOTOs
            self._queue(self._stop_now)
            return True
        return self._stop_now()

    def _stop_now(self):
        code, _t = self.http("/stop", {})
        return code == 200


class SerialRotor(Rotor):
    """Prosistel serial protocol (D or Combi-Track): a reader thread keeps the last positions."""

    def __init__(self, port, combitrack, port_factory=None):
        super().__init__()
        self.has_el = combitrack
        self.combi = combitrack
        self.port_name = port
        if port_factory is None:
            import serial
            port_factory = lambda p: serial.Serial(p, 9600, timeout=0.2)   # noqa: E731
        self.ser = port_factory(port)
        self.buf = b""
        self.last_rx = 0.0
        self.running = True
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def send(self, cmd):
        with self.lock:
            self.ser.write(STX + cmd + CR)

    def loop(self):
        axes = (b"A?", b"B?") if self.combi else (b"A?",)
        i = 0
        while self.running:
            try:
                self.send(axes[i % len(axes)])
                i += 1
                t_end = time.time() + 0.35
                while time.time() < t_end and self.running:
                    d = self.ser.read(64)
                    if d:
                        self.buf += d
                        frs, self.buf = frames(self.buf)
                        for fr in frs:
                            p = parse_pos(fr)
                            if p is None:
                                continue
                            ax, v, _st = p
                            if self.combi:                   # tenths of a degree
                                v = v / 10.0
                            if ax == "A":
                                self.az = v % 360 if not self.combi else v
                            else:
                                self.el = v
                            self.last_rx = time.time()
            except Exception as e:                           # port removed
                self.error = f"{type(e).__name__}: {e}"
                self.online = False
                time.sleep(1)
                continue
            self.online = time.time() - self.last_rx < 3
            if not self.online and not self.error:
                self.error = "no answer"
            elif self.online:
                self.error = ""

    def read(self):
        return self.online

    def goto(self, az, el=None):
        if self.combi:
            self.send(b"AG%04d" % max(0, min(3600, int(round(az * 10)))))
            if el is not None:
                self.send(b"BG%04d" % max(0, min(1800, int(round(el * 10)))))
        else:
            self.send(b"AG%03d" % (int(round(az)) % 360))
        return True

    def stop(self):
        if self.combi:
            self.send(b"AG9999")
            self.send(b"BG9999")
        else:
            self.send(b"AG997")
        return True

    def close(self):
        self.running = False
        self.thread.join(timeout=1.5)
        try:
            self.ser.close()
        except Exception:
            pass


def open_rotor(kind, address="", port="", port_factory=None, http=None, background=False):
    if kind == "prosistel_wifi":
        return ProsistelWifi(address, http=http, background=background)
    if kind == "prosistel_usb":
        return SerialRotor(port, False, port_factory)
    if kind == "combitrack":
        return SerialRotor(port, True, port_factory)
    return None


def aim(az, el, has_el, min_el=0.0):
    """Where to point for a satellite at az/el: None below min_el (wait), EL clamped to 0..90."""
    if el < min_el:
        return None
    return az % 360, (max(0.0, min(90.0, el)) if has_el else None)


def needs_move(cur_az, cur_el, az, el, step=2.0):
    """True if the antenna is more than `step` degrees from the target on an axis (or the position is unknown)."""
    if cur_az is None:
        return True
    d = abs((az - cur_az + 180) % 360 - 180)
    if d >= step:
        return True
    return el is not None and (cur_el is None or abs(el - cur_el) >= step)
