"""STATION CONTROL (v0.73.0): the relays of the station, with named setups.

An output is the RTS or DTR line of a serial port, or a relay of a PDX STATION board (firmware_station: ESP32, ESP32-C3,
ESP8266; over Wi-Fi or USB). Its role:
  tx      at rest in reception, switched for the TX: on_ms after the start of the sequence, back off_ms after the RF ends
  rx      on in reception (preamplifier), off during the TX, with the same two times
  manual  by hand (antenna, power supply); in the same group only one is on: the others open first

key() runs the sequence and returns when the RF may start. If an output does not answer everything goes back to rest and
StationError is raised: no RF. While it is keyed a thread checks the outputs; if one is lost, `lost` tells why and the main
window stops the TX. The relays of a board drop by themselves after TTL_MS without news of the PC.

No Qt here. The setups are in station.json (with the keys of the boards: this file stays on this PC)."""
import http.client
import json
import os
import secrets
import socket
import threading
import time

ROLES = ("tx", "rx", "manual")
TTL_MS = 5000                # board: TX relays back to rest without the PC
KEEP_S = 0.8                 # PC: check of the outputs while keyed
LOST_S = 2.4                 # no answer for so long = RF off (before the board drops the relays)
NET_S = 0.8
UDP_PORT = 47815
MAX_MS = 5000
FW = "PDX-STATION"
GAP_S = 0.03                 # between the relay that opens and the one that closes, in a group


class StationError(RuntimeError):
    pass


# --- setups -----------------------------------------------------------------------------------------------------------
def clean_output(o, i=0):
    """A valid output from anything read from the file."""
    def ms(v):
        try:
            return max(0, min(MAX_MS, int(v)))
        except (TypeError, ValueError):
            return 0
    o = o if isinstance(o, dict) else {}
    try:
        ch = max(1, min(8, int(o.get("ch", 1))))
    except (TypeError, ValueError):
        ch = 1
    esp = o.get("kind") == "esp"                         # its polarity is set in the board (at rest without the PC)
    return {"name": str(o.get("name") or f"OUT {i + 1}")[:24], "kind": "esp" if esp else "serial",
            "port": str(o.get("port") or ""), "line": "DTR" if o.get("line") == "DTR" else "RTS",
            "board": str(o.get("board") or ""), "ch": ch, "invert": bool(o.get("invert")) and not esp,
            "role": o.get("role") if o.get("role") in ROLES else "tx", "group": str(o.get("group") or "")[:16],
            "on_ms": ms(o.get("on_ms", 0)), "off_ms": ms(o.get("off_ms", 0))}


def clean(d):
    d = d if isinstance(d, dict) else {}
    setups = {}
    for name, s in (d.get("setups") if isinstance(d.get("setups"), dict) else {}).items():
        s = s if isinstance(s, dict) else {}
        try:
            gap = max(0, min(MAX_MS, int(s.get("rf_gap_ms", 60))))
        except (TypeError, ValueError):
            gap = 60
        outs = s.get("outputs") if isinstance(s.get("outputs"), list) else []
        setups[str(name)[:40]] = {"rf_gap_ms": gap, "outputs": [clean_output(o, i) for i, o in enumerate(outs)]}
    boards = {str(k): {"name": str(b.get("name", "")), "host": str(b.get("host", "")), "key": str(b.get("key", "")),
                       "chip": str(b.get("chip", "")), "n": int(b.get("n", 0) or 0)}
              for k, b in (d.get("boards") if isinstance(d.get("boards"), dict) else {}).items() if isinstance(b, dict)}
    active = d.get("active") if d.get("active") in setups else next(iter(setups), "")
    import converters
    return {"enabled": bool(d.get("enabled")) and bool(setups), "active": active, "setups": setups, "boards": boards,
            "converters": converters.clean(d.get("converters"))}


def file_path(store=None):
    p = os.environ.get("PD4PDX_STATION_FILE")
    if p:
        return p
    name = str(store.fileName()) if store is not None and hasattr(store, "fileName") else ""
    if name.lower().endswith(".ini"):                    # settings of a test: never the real relays
        return name + ".station.json"
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.path.expanduser("~/.config")
    return os.path.join(base or os.path.expanduser("~"), "Pd4Pdx_Desktop" if os.name == "nt" else "pd4pdx_desktop",
                        "station.json")


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return clean({})


def save(path, d):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(clean(d), f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def problems(setup):
    """[(index of the output, English text)] of what cannot work."""
    out, seen = [], {}
    for i, o in enumerate(setup.get("outputs", [])):
        if not (o["port"] if o["kind"] == "serial" else o["board"]):
            out.append((i, "no serial port" if o["kind"] == "serial" else "board not chosen"))
            continue
        k = (o["port"], o["line"]) if o["kind"] == "serial" else (o["board"], o["ch"])
        if k in seen:
            out.append((i, "same relay as another output"))
        seen[k] = i
    return out


def signature(setup, boards):
    """What decides how the relays move (not the names): equal = the running controller can stay."""
    used = {o["board"] for o in setup["outputs"] if o["kind"] == "esp"}
    return json.dumps([setup["rf_gap_ms"], [{k: v for k, v in o.items() if k != "name"} for o in setup["outputs"]],
                       {m: b.get("key") for m, b in boards.items() if m in used}], sort_keys=True)


def from_relay(cfg):
    """First setup from the PTT relay already in the settings."""
    lines = ["RTS", "DTR"] if cfg.get("line") == "RTS+DTR" else [cfg.get("line") or "RTS"]
    return {"rf_gap_ms": int(cfg.get("pre_ms", 60)),
            "outputs": [clean_output({"name": "PTT" if len(lines) == 1 else f"PTT {ln}", "port": cfg["port"], "line": ln,
                                      "invert": cfg.get("invert"), "off_ms": cfg.get("tail_ms", 150)})
                        for ln in lines] if cfg.get("port") else []}


def new_key():
    return secrets.token_hex(12)


# --- the wires --------------------------------------------------------------------------------------------------------
class SerialLines:
    """RTS and DTR of one port: up to two outputs."""

    def __init__(self, port, factory=None):
        self.port, self.factory, self.ser = port, factory, None

    def open(self, rest):
        """rest = {line: level at rest}: applied before the port opens, so opening it moves nothing."""
        if self.ser is not None:
            return
        if not self.port:
            raise StationError("no serial port")
        if self.factory is not None:
            s = self.factory()
        else:
            import serial
            s = serial.Serial()
        s.port, s.baudrate = self.port, 9600
        s.rts, s.dtr = rest.get("RTS", False), rest.get("DTR", False)
        s.open()
        self.ser = s

    def set(self, line, level):
        setattr(self.ser, "rts" if line == "RTS" else "dtr", bool(level))
        self.check()

    def check(self):
        """Raises if the adapter was unplugged: on Windows pyserial changes RTS / DTR without telling an error."""
        self.ser.in_waiting

    def close(self):
        s, self.ser = self.ser, None
        if s is not None:
            try:
                s.close()
            except Exception:
                pass


def ask_http(host, line, key="", timeout=NET_S):
    c = http.client.HTTPConnection(host, 80, timeout=timeout)
    try:
        c.request("POST", "/cmd", body=line.encode(), headers={"X-Key": key, "Content-Type": "text/plain"})
        return json.loads(c.getresponse().read(2000))
    finally:
        c.close()


class UsbBoard:
    """A board on its USB cable: the port stays open."""

    def __init__(self, port, factory=None):
        if factory is not None:
            s = factory()
        else:
            import serial
            s = serial.Serial()
        s.port, s.baudrate, s.timeout = port, 115200, 0.1
        s.rts = s.dtr = False                            # (the ESP32 boards use these two lines for the reset)
        s.open()
        self.ser = s
        self.lock = threading.Lock()

    def ask(self, line, timeout=NET_S):
        with self.lock:
            self.ser.reset_input_buffer()
            self.ser.write(line.encode() + b"\n")
            end, got = time.monotonic() + timeout, b""
            while time.monotonic() < end:
                got += self.ser.read(max(1, self.ser.in_waiting))
                *lines, got = got.split(b"\n")
                for t in lines:
                    if t.startswith(b"{"):
                        try:
                            return json.loads(t)
                        except ValueError:
                            pass
        raise TimeoutError("no answer")

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass


class Board:
    """One PDX STATION board, over Wi-Fi (host = address) or USB (host = 'usb:COM7')."""

    def __init__(self, mac, cfg, ask=None, find=None):
        self.mac, self.cfg, self.usb = mac, cfg, None
        self.ask_fn, self.find_fn = ask or ask_http, find or discover

    def ask(self, line):
        host = self.cfg.get("host", "")
        if host.startswith("usb:"):
            if self.usb is None:
                self.usb = UsbBoard(host[4:])
            r = self.usb.ask(line)
        elif host:
            r = self.ask_fn(host, line, self.cfg.get("key", ""))
        else:
            raise StationError("no address")
        if not isinstance(r, dict) or not r.get("ok"):
            raise StationError(str(r.get("error") if isinstance(r, dict) else "bad answer"))
        if r.get("mac") and self.mac and r["mac"] != self.mac:
            raise StationError("another board answers at this address")
        return r

    def find(self):
        """The router may have given it another address (or the cable was moved). True = worth trying again."""
        old = self.cfg.get("host", "")
        if old.startswith("usb:"):
            self.close()
            return True
        for b in self.find_fn():
            if b.get("mac") == self.mac and b.get("ip"):
                self.cfg["host"] = b["ip"]
        return self.cfg.get("host", "") != old

    def close(self):
        if self.usb is not None:
            self.usb.close()
            self.usb = None


def broadcast_addresses():
    out = {"255.255.255.255"}
    try:
        for a in socket.gethostbyname_ex(socket.gethostname())[2]:       # /24 of every card (the usual home network)
            out.add(a.rsplit(".", 1)[0] + ".255")
    except OSError:
        pass
    return out


def discover(wait_s=0.7, addresses=None, port=UDP_PORT):
    """Boards of the local network: [{mac, ip, name, chip, ver...}]."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.bind(("", 0))
    s.settimeout(0.1)
    found, end, again = {}, time.monotonic() + wait_s, 0.0
    try:
        while time.monotonic() < end:
            if time.monotonic() >= again:                # (a UDP packet can get lost: asked again)
                again = time.monotonic() + 0.3
                for a in addresses or broadcast_addresses():
                    try:
                        s.sendto(b"PDXSTATION?", (a, port))
                    except OSError:
                        pass
            try:
                data, who = s.recvfrom(2000)
                d = json.loads(data)
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and d.get("fw") == FW and d.get("mac"):
                d["ip"] = who[0]
                found[d["mac"]] = d
    finally:
        s.close()
    return list(found.values())


# --- the controller ---------------------------------------------------------------------------------------------------
class Controller:
    def __init__(self, setup, boards=None, serial_factory=None, ask=None, find=None, sleep=time.sleep):
        self.outs = [dict(o) for o in setup.get("outputs", [])]
        self.gap_s = setup.get("rf_gap_ms", 60) / 1000.0
        self.ports = {}
        for o in self.outs:
            if o["kind"] == "serial":
                self.ports.setdefault(o["port"], SerialLines(o["port"], serial_factory))
        self.boards = {m: Board(m, b, ask, find) for m, b in (boards or {}).items()
                       if any(o["kind"] == "esp" and o["board"] == m for o in self.outs)}
        self.sleep = sleep
        self.on = [None] * len(self.outs)                # None = not known (not opened, or lost)
        self.errors = [""] * len(self.outs)
        self.keyed, self.lost, self.hold_until, self.closed = False, "", 0.0, False
        self.lock = threading.RLock()
        self.cancel = threading.Event()                  # one for each release, set once and never cleared
        self.releasing = None
        self.keep_token = None
        self.dead = set()                                # boards silent in this operation: not asked again and again

    # one output
    def rest(self, o):
        return o["role"] == "rx"

    def write(self, i, v):
        """Switch output i; raises StationError. (lock held)"""
        o = self.outs[i]
        try:
            if o["kind"] == "serial":
                self.write_serial(o, v)
            else:
                self.write_board(o, v)
        except Exception as e:
            self.on[i], self.errors[i] = None, str(e) or type(e).__name__
            raise StationError(f"{o['name']}: {self.errors[i]}") from e
        self.on[i], self.errors[i] = bool(v), ""

    def write_serial(self, o, v):
        p = self.ports[o["port"]]
        level = bool(v) != o["invert"]
        if p.ser is not None:
            try:
                p.set(o["line"], level)
                return
            except Exception:                            # unplugged and plugged again: opened once more
                p.close()
                if self.keyed:
                    raise
        p.open({x["line"]: self.rest(x) != x["invert"] for x in self.outs if x["kind"] == "serial" and x["port"] == o["port"]})
        p.set(o["line"], level)

    def write_board(self, o, v):
        b = self.boards.get(o["board"])
        if b is None:
            raise StationError("board not chosen")
        if b.mac in self.dead:
            raise StationError("no answer")
        level = bool(v)
        # only a TX relay drops without the PC; antennas and preamplifiers stay as they are
        line = f"SET {o['ch']} {int(level)} {TTL_MS if o['role'] == 'tx' and v else 0}"
        try:
            try:
                r = b.ask(line)
            except Exception:
                if self.keyed or not b.find():
                    raise
                r = b.ask(line)
        except Exception:
            self.dead.add(b.mac)
            raise
        if bool(r.get("on", 0) >> (o["ch"] - 1) & 1) != level:
            raise StationError("the board did not switch")

    # whole station
    def start(self):
        """Everything at rest. True = every output answers."""
        with self.lock:
            self.dead.clear()
            for i, o in enumerate(self.outs):
                if self.closed:
                    return False
                try:
                    self.write(i, self.rest(o))
                except StationError:
                    pass
            return not any(self.errors)

    def key(self):
        """TX sequence; the RF may start when it returns."""
        self.cancel.set()                                # a release under way stops where it is
        with self.lock:
            self.cancel.set()                            # (also one that began while we waited)
            self.releasing = None
            self.dead.clear()
            if self.closed:
                return True
            todo = sorted((i for i, o in enumerate(self.outs) if o["role"] != "manual" and
                           self.on[i] is not (o["role"] == "tx")), key=lambda i: self.outs[i]["on_ms"])
            if not todo and self.keyed and not self.lost:
                return True
            self.lost, t0 = "", time.monotonic()
            try:
                for i in todo:
                    self.wait(t0 + self.outs[i]["on_ms"] / 1000.0)
                    self.write(i, self.outs[i]["role"] == "tx")
            except StationError:
                self.keyed = False
                for i in reversed(todo):                 # everything back, whatever happens
                    try:
                        self.write(i, self.rest(self.outs[i]))
                    except StationError:
                        pass
                raise
            if todo:
                self.sleep(self.gap_s)
            self.keyed, self.keep_token = True, object()
            threading.Thread(target=self.keep, args=(self.keep_token,), daemon=True).start()
            return True

    def wait(self, until):
        d = until - time.monotonic()
        if d > 0:
            self.sleep(d)

    def tx_state(self, on_air, now=None):
        """Called often by the main window; the relays go back when the RF is over."""
        if on_air or not self.keyed or self.releasing is not None or time.monotonic() < self.hold_until:
            return
        self.cancel = threading.Event()
        self.releasing = threading.Thread(target=self.release, args=(time.monotonic(), self.cancel), daemon=True)
        self.releasing.start()

    def release(self, t0, cancel):
        for i in sorted((i for i, o in enumerate(self.outs) if o["role"] != "manual"), key=lambda i: self.outs[i]["off_ms"]):
            if cancel.wait(max(0.0, t0 + self.outs[i]["off_ms"] / 1000.0 - time.monotonic())):
                return
            with self.lock:
                if cancel.is_set():
                    return
                try:
                    self.write(i, self.rest(self.outs[i]))
                except StationError:
                    pass
        with self.lock:
            if not cancel.is_set():
                self.keyed, self.releasing = False, None

    def keep(self, token):
        """While keyed: the outputs are still there, and the boards hear that the PC is alive."""
        heard = {}
        while self.keyed and self.keep_token is token and not self.closed:
            for key, idx, fn in self.checks():
                heard.setdefault(key, time.monotonic())
                try:
                    fn()
                    heard[key] = time.monotonic()
                except Exception as e:
                    if key[0] == "esp" and not isinstance(e, StationError) and time.monotonic() - heard[key] <= LOST_S:
                        continue                         # a lost packet is not a lost board
                    if self.keyed and self.keep_token is token and not self.closed:
                        for i in idx:
                            self.on[i], self.errors[i] = None, str(e) or type(e).__name__
                        self.lost = f"{self.outs[idx[0]]['name']}: {self.errors[idx[0]]}"
                        return
            time.sleep(KEEP_S)

    def checks(self):
        out = []
        for port, p in list(self.ports.items()):
            idx = [i for i, o in enumerate(self.outs) if o["kind"] == "serial" and o["port"] == port and o["role"] != "manual"]
            if idx and p.ser is not None:
                out.append((("serial", port), idx, p.check))
        for mac, b in self.boards.items():
            idx = [i for i, o in enumerate(self.outs) if o["kind"] == "esp" and o["board"] == mac and o["role"] == "tx"]
            if idx:
                out.append((("esp", mac), idx, lambda b=b, idx=idx: self.keep_board(b, idx)))
        return out

    def keep_board(self, b, idx):
        before = [i for i in idx if self.on[i]]
        r = b.ask(f"KEEP {TTL_MS}")
        for i in before:                                 # restarted, or it dropped them: they are not where we think
            if self.releasing is None and self.on[i] and not r.get("on", 0) >> (self.outs[i]["ch"] - 1) & 1:
                raise StationError("the relay dropped")

    def set_manual(self, i, v):
        """By hand, never during a TX."""
        with self.lock:
            o = self.outs[i]
            self.dead.clear()
            if self.keyed or self.closed:
                raise StationError("on air")
            if o["role"] != "manual":
                raise StationError("not a manual output")
            if v and o["group"]:
                others = [k for k, x in enumerate(self.outs) if k != i and x["role"] == "manual" and x["group"] == o["group"]
                          and self.on[k] is not False]
                for k in others:
                    self.write(k, False)                 # (if it does not open, the new one does not close)
                if others:
                    self.sleep(GAP_S)
            self.write(i, v)

    def test(self, hold_s=1.0):
        """The sequence without RF."""
        self.hold_until = time.monotonic() + 3600
        try:
            self.key()
            self.hold_until = time.monotonic() + hold_s
        except StationError:
            self.hold_until = 0.0
            raise

    def close(self):
        """Everything off (also the preamplifiers), ports closed."""
        self.cancel.set()
        with self.lock:
            self.closed, self.keyed = True, False
            self.cancel.set()
            self.dead.clear()
            for i in range(len(self.outs)):
                if self.on[i] is not None:
                    try:
                        self.write(i, False)
                    except StationError:
                        pass
            for p in self.ports.values():
                p.close()
            for b in self.boards.values():
                b.close()


def upload_firmware(host, key, data, timeout=60):
    """New firmware over Wi-Fi (refused by the board during a TX); the board checks the MD5 before using it."""
    import hashlib
    mark = "pdx" + secrets.token_hex(12)
    body = (f"--{mark}\r\nContent-Disposition: form-data; name=\"fw\"; filename=\"fw.bin\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{mark}--\r\n".encode()
    c = http.client.HTTPConnection(host, 80, timeout=timeout)
    try:
        c.request("POST", "/update?md5=" + hashlib.md5(data).hexdigest(), body=body,
                  headers={"X-Key": key, "Content-Type": "multipart/form-data; boundary=" + mark})
        r = json.loads(c.getresponse().read(2000))
    finally:
        c.close()
    if not r.get("ok"):
        raise StationError(r.get("error", "refused"))
    return r
