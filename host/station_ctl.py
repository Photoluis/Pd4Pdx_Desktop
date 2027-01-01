"""STATION CONTROL (v0.73.0): the relays of the station, with named setups.

An output is the RTS or DTR line of a serial port, or a relay of a PDX STATION board (firmware_station: ESP32, ESP32-C3,
ESP8266; over Wi-Fi or USB). Its role:
  tx      at rest in reception, switched for the TX: on_ms after the start of the sequence, back off_ms after the RF ends
  rx      on in reception (preamplifier), off during the TX, with the same two times
  manual  by hand (antenna, power supply); in the same group only one is on: the others open first

A bistable (latching) relay has two coils and keeps its position without current: a pulse of pulse_ms on the line of the output
switches it, one on the other line of the same port (or on relay ch2 of the same board) brings it back. Its position is not
known when the program starts: it is always sent to rest there, at the end and when something does not answer. A coax relay
with indicator contacts can tell its position on CTS, DSR, DCD or RI of the port (sense): if it does not get there, no RF.

An output can also be a command of another controller on a serial port (kind text: an Arduino antenna switch, a commercial
relay board): the text that switches it and the one that brings it back (\\r \\n \\xA0 allowed, empty = nothing to send), and
what the controller writes when it is done (on_ok, e.g. ANT=3). The port opens with DTR and RTS low: no reset of an Arduino.
With on_ok the state shown is the one told by the controller, also when somebody turns its knob.

key() runs the sequence and returns when the RF may start. If an output does not answer everything goes back to rest and
StationError is raised: no RF. While it is keyed a thread checks the outputs; if one is lost, `lost` tells why and the main
window stops the TX. The relays of a board drop by themselves after TTL_MS without news of the PC.

No Qt here. The setups are in station.json (with the keys of the boards: this file stays on this PC)."""
import http.client
import json
import os
import re
import secrets
import socket
import threading
import time

import wiring

ROLES = ("tx", "rx", "manual")
TTL_MS = 5000                # board: TX relays back to rest without the PC
KEEP_S = 0.8                 # PC: check of the outputs while keyed
LOST_S = 2.4                 # no answer for so long = RF off (before the board drops the relays)
NET_S = 0.8
UDP_PORT = 47815
MAX_MS = 5000
FW = "PDX-STATION"
SENSES = ("", "CTS", "DSR", "DCD", "RI")
SENSE_S = 0.25               # time for the contacts of a relay to follow it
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
    kind = o.get("kind") if o.get("kind") in ("esp", "text") else "serial"
    esp, text = kind == "esp", kind == "text"
    try:
        baud = max(300, min(3000000, int(o.get("baud", 115200))))
    except (TypeError, ValueError):
        baud = 115200
    # (the polarity of a board relay is set in the board: at rest without the PC)
    try:
        ch2 = max(1, min(8, int(o.get("ch2", ch % 8 + 1))))
    except (TypeError, ValueError):
        ch2 = ch % 8 + 1
    try:
        pulse = max(10, min(1000, int(o.get("pulse_ms", 100))))
    except (TypeError, ValueError):
        pulse = 100
    sense = o.get("sense") if o.get("sense") in SENSES and kind == "serial" else ""
    return {"name": str(o.get("name") or f"OUT {i + 1}")[:24], "kind": kind,
            "port": str(o.get("port") or ""), "line": "DTR" if o.get("line") == "DTR" else "RTS",
            "board": str(o.get("board") or ""), "ch": ch, "invert": bool(o.get("invert")) and kind == "serial",
            "role": o.get("role") if o.get("role") in ROLES else "tx", "group": str(o.get("group") or "")[:16],
            "on_ms": ms(o.get("on_ms", 0)), "off_ms": ms(o.get("off_ms", 0)),
            "latch": bool(o.get("latch")) and not text, "pulse_ms": pulse, "ch2": ch2, "sense": sense,
            "sense_low": bool(o.get("sense_low")) and bool(sense), "baud": baud,
            **{k: str(o.get(k) or "")[:80] for k in ("on_cmd", "off_cmd", "on_ok", "off_ok")}, "wiring": wiring.clean(o.get("wiring"))}


def clean_auto(a):
    """v0.80.0: the antenna of each band: {band view: {group: name of the output, "-" = none}}."""
    a = a if isinstance(a, dict) else {}
    bands = {}
    for view, row in (a.get("bands") if isinstance(a.get("bands"), dict) else {}).items():
        row = {str(g)[:16]: str(n)[:24] for g, n in row.items() if g and n} if isinstance(row, dict) else {}
        if row:
            bands[str(view)[:16]] = row
    return {"on": bool(a.get("on")), "need": bool(a.get("need", True)), "bands": bands}


def groups(setup):
    """{group: [names]} of the outputs switched by hand."""
    out = {}
    for o in (setup or {}).get("outputs", []):
        if o["role"] == "manual" and o["group"]:
            out.setdefault(o["group"], []).append(o["name"])
    return out


def cut_by_tx(setup):
    """Names of the antennas of a switch moved by the PTT sequence: their "back" command opens the whole switch during the TX."""
    outs = (setup or {}).get("outputs", [])
    return [o["name"] for o in outs if o["kind"] == "text" and o["role"] != "manual" and o["off_cmd"] and
            any(x is not o and x["kind"] == "text" and x["port"] == o["port"] and x["off_cmd"] == o["off_cmd"] for x in outs)]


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
        setups[str(name)[:40]] = {"rf_gap_ms": gap, "outputs": [clean_output(o, i) for i, o in enumerate(outs)], "auto": clean_auto(s.get("auto"))}
    boards = {str(k): {"name": str(b.get("name", "")), "host": str(b.get("host", "")), "key": str(b.get("key", "")),
                       "chip": str(b.get("chip", "")), "n": int(b.get("n", 0) or 0)}
              for k, b in (d.get("boards") if isinstance(d.get("boards"), dict) else {}).items() if isinstance(b, dict)}
    active = d.get("active") if d.get("active") in setups else next(iter(setups), "")
    import converters
    import station_chain
    return {"enabled": bool(d.get("enabled")) and bool(setups), "active": active, "setups": setups, "boards": boards,
            "converters": converters.clean(d.get("converters")), "wirings": clean_wirings(d.get("wirings")), **station_chain.clean_file(d)}


def clean_wirings(d):
    """The relays kept by the user for the wiring diagrams."""
    return {str(k)[:40]: wiring.clean(v) for k, v in list(d.items())[:100] if isinstance(v, dict)} if isinstance(d, dict) else {}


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
        if not (o["board"] if o["kind"] == "esp" else o["port"]):
            out.append((i, "board not chosen" if o["kind"] == "esp" else "no serial port"))
            continue
        if o["kind"] == "text" and not o["on_cmd"]:
            out.append((i, "no command to send"))
            continue
        if any(x["port"] == o["port"] and {x["kind"], o["kind"]} == {"serial", "text"} for x in setup["outputs"]):
            out.append((i, "port used both for RTS / DTR and for commands"))
            continue
        for k in wires(o):
            if k in seen:
                out.append((i, "same relay as another output"))
                break
            seen[k] = i
    return out


def wires(o):
    """What an output uses: one line or relay, two for a bistable relay."""
    if o["kind"] == "text":
        return [(o["port"], "text " + o["on_cmd"])]
    if o["kind"] == "serial":
        return [(o["port"], x) for x in ((o["line"], other(o["line"])) if o["latch"] else (o["line"],))]
    return [(o["board"], x) for x in ((o["ch"], o["ch2"]) if o["latch"] else (o["ch"],))]


def other(line):
    return "DTR" if line == "RTS" else "RTS"


def signature(setup, boards):
    """What decides how the relays move (not the names): equal = the running controller can stay."""
    used = {o["board"] for o in setup["outputs"] if o["kind"] == "esp"}
    return json.dumps([setup["rf_gap_ms"], [{k: v for k, v in o.items() if k not in ("name", "wiring")} for o in setup["outputs"]],
                       {m: b.get("key") for m, b in boards.items() if m in used}], sort_keys=True)


def from_relay(cfg):
    """First setup from the PTT relay already in the settings."""
    lines = ["RTS", "DTR"] if cfg.get("line") == "RTS+DTR" else [cfg.get("line") or "RTS"]
    return {"rf_gap_ms": int(cfg.get("pre_ms", 60)),
            "outputs": [clean_output({"name": "PTT" if len(lines) == 1 else f"PTT {ln}", "port": cfg["port"], "line": ln,
                                      "invert": cfg.get("invert"), "off_ms": cfg.get("tail_ms", 150)})
                        for ln in lines] if cfg.get("port") else []}


def same_as_relay(setup, cfg):
    """v0.81.0: [index] of the outputs that send commands on the port of the PTT relay of SETTINGS: that relay follows a line of the
    port (RTS / DTR) and understands no command, so it never moves."""
    return [i for i, o in enumerate((setup or {}).get("outputs", [])) if cfg.get("enabled") and cfg.get("port") and o["kind"] == "text" and o["port"] == cfg["port"]]


def take_relay(setup, cfg):
    """The PTT relay of SETTINGS into this setup: in place of the outputs of same_as_relay(), or added. Index of the output."""
    new, outs = from_relay(cfg)["outputs"], setup["outputs"]
    wrong = same_as_relay(setup, cfg)
    if wrong:
        new[0].update(name=outs[wrong[0]]["name"], wiring=outs[wrong[0]]["wiring"])     # (its name: the diagram refers to it)
    at = wrong[0] if wrong else len(outs)
    keep = [o for i, o in enumerate(outs) if i not in wrong]
    used = {o["name"] for o in keep}
    for o in new:
        name, i = o["name"], 2
        while o["name"] in used:
            o["name"], i = f"{name} {i}", i + 1
        used.add(o["name"])
    setup["outputs"] = (keep[:at] + new + keep[at:])[:16]
    setup["rf_gap_ms"] = max(setup["rf_gap_ms"], int(cfg.get("pre_ms", 60)))
    return at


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

    def read(self, sense):
        return bool(getattr(self.ser, {"CTS": "cts", "DSR": "dsr", "DCD": "cd", "RI": "ri"}[sense]))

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


def unescape(s):
    """What the user wrote -> bytes: \\r \\n \\t \\\\ and \\xA0 (binary protocols)."""
    table = {"r": b"\r", "n": b"\n", "t": b"\t", "\\": b"\\"}
    out = b""
    for part in re.findall(r"\\x[0-9A-Fa-f]{2}|\\[rnt\\]|.", s, re.S):
        out += bytes([int(part[2:], 16)]) if part.startswith("\\x") and len(part) == 4 else \
            table[part[1]] if len(part) == 2 else part.encode("utf-8")
    return out


def says(line, ok):
    """Is ok in the line, whole: ANT=1 is not in ANT=12."""
    return bool(re.search(re.escape(ok) + r"(?![0-9A-Za-z])", line))


def switch_outputs(port, baud, names, on_cmd, on_ok, off_cmd, off_ok, group):
    """Outputs of an antenna switch with commands; {n} = number of the antenna."""
    return [clean_output({"name": name, "kind": "text", "port": port, "baud": baud, "role": "manual", "group": group,
                          **{k: v.replace("{n}", str(i)) for k, v in (("on_cmd", on_cmd), ("on_ok", on_ok), ("off_cmd", off_cmd), ("off_ok", off_ok))}})
            for i, name in enumerate(names, 1)]


class TextPort:
    """A controller with commands of its own. on_line(text) for every line it writes."""
    ANSWER_S = 1.5

    def __init__(self, port, baud, factory=None, on_line=None):
        self.port, self.baud, self.factory, self.on_line = port, baud, factory, on_line
        self.ser, self.lines, self.count, self.error, self.reader = None, [], 0, "", None
        self.news = threading.Condition()

    def open(self):
        if self.ser is not None and not self.error:
            return
        self.close()
        if self.factory is not None:
            s = self.factory()
        else:
            import serial
            s = serial.Serial()
        s.port, s.baudrate, s.timeout, s.write_timeout = self.port, self.baud, 0.1, 1.5
        s.rts = s.dtr = False
        s.open()
        self.ser, self.error = s, ""
        self.reader = threading.Thread(target=self.read, args=(s,), daemon=True)
        self.reader.start()

    def read(self, s):
        """v0.79.1: only this thread closes the port. Closed by another one while a read is under way, Windows goes on writing
        in memory already given back: the program closed by itself at the next opening (the user, 01/01/2027)."""
        try:
            self.listen(s)
        finally:
            try:
                s.close()
            except Exception:
                pass

    def listen(self, s):
        got = b""
        while self.ser is s:
            try:
                got += s.read(max(1, s.in_waiting))
            except Exception as e:
                if self.ser is s:
                    self.error = str(e) or type(e).__name__
                return
            *lines, got = got[-4000:].replace(b"\r", b"\n").split(b"\n")
            for raw in lines:
                text = raw.decode("utf-8", "replace").strip()
                if text and self.ser is s:
                    with self.news:
                        self.lines = self.lines[-19:] + [text]
                        self.count += 1
                        self.news.notify_all()
                    if self.on_line:
                        self.on_line(text)

    def send(self, cmd, ok):
        """Sends, and waits for a line with ok written after the command ('' = no answer expected)."""
        with self.news:
            n = self.count
        if cmd:
            self.ser.write(unescape(cmd))
        if not ok:
            return
        end = time.monotonic() + self.ANSWER_S
        with self.news:
            while True:
                new = self.lines[-(self.count - n):] if self.count > n else []
                if any(says(x, ok) for x in new):
                    return
                no = next((x for x in new if re.match(r"(ERR|ERROR|NAK|FAIL)\b", x, re.I)), "")
                if no:
                    raise StationError("the controller refuses: " + no)
                left = end - time.monotonic()
                if left <= 0 or self.error:
                    raise StationError(self.error or "the controller does not confirm")
                self.news.wait(left)

    def check(self):
        if self.error or self.ser is None:
            raise OSError(self.error or "closed")
        self.ser.in_waiting

    def close(self):
        self.ser, t, self.reader = None, self.reader, None
        if t is not None and t is not threading.current_thread():
            t.join(2.0)                                  # (a read lasts 0.1 s)


def told(o, line):
    """State of a text output in a line of its controller: True, False, None = the line does not speak of it."""
    if o["on_ok"] and says(line, o["on_ok"]):
        return True
    if o["off_ok"] and says(line, o["off_ok"]):
        return False
    name = o["on_ok"].split("=")[0] if "=" in o["on_ok"] else ""
    return False if name and name + "=" in line else None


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
        self.texts = {}
        for o in self.outs:
            if o["kind"] == "text" and o["port"] not in self.texts:
                self.texts[o["port"]] = TextPort(o["port"], o["baud"], serial_factory, lambda s, port=o["port"]: self.hear(port, s))
        self.boards = {m: Board(m, b, ask, find) for m, b in (boards or {}).items()
                       if any(o["kind"] == "esp" and o["board"] == m for o in self.outs)}
        self.sleep = sleep
        self.on = [None] * len(self.outs)                # None = not known (not opened, or lost)
        self.errors = [""] * len(self.outs)
        self.keyed, self.lost, self.hold_until, self.closed = False, "", 0.0, False
        self.lock = threading.RLock()
        self.cancel = threading.Event()                  # one for each release, set once and never cleared
        self.releasing = None
        self.listening = False
        self.keep_token = None
        self.by_hand = set()                             # v0.80.0: groups chosen by hand after the last change of band
        self.plan, self.need = None, False               # plan() = {group: name} for the band of the TX
        self.dead = set()                                # boards silent in this operation: not asked again and again

    def hear(self, port, line):
        """The controller tells its state: what is shown is the truth, also if it was changed on its panel."""
        for i, o in enumerate(self.outs):
            if o["kind"] == "text" and o["port"] == port and o["role"] == "manual":
                v = told(o, line)
                if v is not None:
                    self.on[i], self.errors[i] = v, ""

    def left_alone(self, o):
        """A manual output of a controller that tells its state: the antenna in use stays, with the program open or closed."""
        return o["kind"] == "text" and o["role"] == "manual" and bool(o["on_ok"])

    def listen(self):
        """The ports of the controllers: open, and open again after they were unplugged."""
        while not self.closed:
            for port, t in self.texts.items():
                if (t.ser is None or t.error) and not self.keyed and self.lock.acquire(blocking=False):
                    try:
                        if not self.closed:
                            self.open_text(t)
                    finally:
                        self.lock.release()
            time.sleep(0.5)

    def open_text(self, t):
        mine = [i for i, o in enumerate(self.outs) if o["kind"] == "text" and o["port"] == t.port]
        try:
            t.open()
            for i in mine:
                self.errors[i] = ""
        except Exception as e:
            t.close()
            for i in mine:
                self.on[i], self.errors[i] = None, str(e) or type(e).__name__

    # one output
    def rest(self, o):
        return o["role"] == "rx"

    def write(self, i, v):
        """Switch output i; raises StationError. (lock held)"""
        o = self.outs[i]
        try:
            if o["kind"] == "serial":
                self.write_serial(o, v)
            elif o["kind"] == "text":
                self.write_text(o, v)
            else:
                self.write_board(o, v)
        except Exception as e:
            self.on[i], self.errors[i] = None, str(e) or type(e).__name__
            raise StationError(f"{o['name']}: {self.errors[i]}") from e
        self.on[i], self.errors[i] = bool(v), ""

    def write_text(self, o, v):
        t = self.texts[o["port"]]
        try:
            t.open()
            t.send(o["on_cmd" if v else "off_cmd"], (o["on_ok"] if v else o["off_ok"] if o["off_cmd"] else ""))
        except StationError:
            raise
        except Exception:
            t.close()                                    # unplugged and plugged again: opened once more the next time
            raise

    def write_serial(self, o, v):
        p = self.ports[o["port"]]
        if p.ser is not None:
            try:
                self.drive_serial(p, o, v)
                return
            except StationError:                         # the port works, the relay does not
                raise
            except Exception:                            # unplugged and plugged again: opened once more
                p.close()
                if self.keyed:
                    raise
        rest = {}
        for x in self.outs:
            if x["kind"] == "serial" and x["port"] == o["port"]:
                for _port, line in wires(x):             # (a bistable relay: no coil fed)
                    rest[line] = (self.rest(x) and not x["latch"]) != x["invert"]
        p.open(rest)
        self.drive_serial(p, o, v)

    def drive_serial(self, p, o, v):
        if not o["latch"]:
            p.set(o["line"], bool(v) != o["invert"])
        else:
            line = o["line"] if v else other(o["line"])
            p.set(other(line), o["invert"])              # never both coils together
            p.set(line, not o["invert"])
            try:
                self.sleep(o["pulse_ms"] / 1000.0)
            finally:
                p.set(line, o["invert"])
        if o["sense"]:
            end = time.monotonic() + SENSE_S
            while p.read(o["sense"]) != (bool(v) != o["sense_low"]):
                if time.monotonic() > end:
                    raise StationError("the contacts of the relay do not confirm")
                time.sleep(0.005)

    def write_board(self, o, v):
        b = self.boards.get(o["board"])
        if b is None:
            raise StationError("board not chosen")
        if b.mac in self.dead:
            raise StationError("no answer")
        if o["latch"]:
            ch = o["ch"] if v else o["ch2"]
            self.ask_board(b, f"SET {o['ch2'] if v else o['ch']} 0 0")
            self.ask_board(b, f"SET {ch} 1 {o['pulse_ms']}")        # the board ends the pulse, also without the PC
            self.sleep(o["pulse_ms"] / 1000.0 + 0.06)               # (its timer runs every 50 ms)
            if self.ask_board(b, "INFO").get("on", 0) >> (ch - 1) & 1:
                self.ask_board(b, f"SET {ch} 0 0")
            return
        level = bool(v)
        # only a TX relay drops without the PC; antennas and preamplifiers stay as they are
        r = self.ask_board(b, f"SET {o['ch']} {int(level)} {TTL_MS if o['role'] == 'tx' and v else 0}")
        if bool(r.get("on", 0) >> (o["ch"] - 1) & 1) != level:
            raise StationError("the board did not switch")

    def ask_board(self, b, line):
        try:
            try:
                return b.ask(line)
            except Exception:
                if self.keyed or not b.find():
                    raise
                return b.ask(line)
        except Exception:
            self.dead.add(b.mac)
            raise

    # whole station
    def start(self):
        """Everything at rest. True = every output answers."""
        with self.lock:
            self.dead.clear()
            if self.texts and not self.listening:
                self.listening = True
                for t in self.texts.values():
                    self.open_text(t)
                threading.Thread(target=self.listen, daemon=True).start()
            for i, o in enumerate(self.outs):
                if self.closed:
                    return False
                if self.left_alone(o):
                    continue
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
            wanted = self.antennas_for_tx() if not self.keyed else {}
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
            lost = [n for g, n in wanted.items() if not self.is_on(g, n)]
            if lost:                                     # (an output of the sequence has opened the switch)
                for i in reversed(todo):
                    try:
                        self.write(i, self.rest(self.outs[i]))
                    except StationError:
                        pass
                raise StationError(f"{lost[0]}: antenna not connected")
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
                out.append((("serial", port), idx, lambda p=p, idx=idx: self.keep_serial(p, idx)))
        for port, t in self.texts.items():
            idx = [i for i, o in enumerate(self.outs) if o["kind"] == "text" and o["port"] == port and o["role"] != "manual"]
            if idx:
                out.append((("text", port), idx, lambda t=t, idx=idx: self.keep_text(t, idx)))
        for mac, b in self.boards.items():
            idx = [i for i, o in enumerate(self.outs) if o["kind"] == "esp" and o["board"] == mac and o["role"] == "tx"]
            if idx:
                out.append((("esp", mac), idx, lambda b=b, idx=idx: self.keep_board(b, idx)))
        return out

    def keep_serial(self, p, idx):
        p.check()
        for i in idx:
            o = self.outs[i]
            if o["sense"] and self.releasing is None and self.on[i] is not None:
                if p.read(o["sense"]) != (bool(self.on[i]) != o["sense_low"]):
                    time.sleep(0.05)                     # (a bounce is not a fault)
                    if self.releasing is None and p.read(o["sense"]) != (bool(self.on[i]) != o["sense_low"]):
                        raise StationError("the contacts of the relay do not confirm")

    def keep_text(self, t, idx):
        t.check()
        for i in idx:
            now = next((v for v in (told(self.outs[i], x) for x in reversed(list(t.lines))) if v is not None), None)
            if self.releasing is None and self.on[i] is not None and now is not None and now != self.on[i]:
                raise StationError("the controller changed it")

    def keep_board(self, b, idx):
        before = [i for i in idx if self.on[i] and not self.outs[i]["latch"]]
        if any(x["latch"] and x["board"] == b.mac for x in self.outs):
            with self.lock:                              # a KEEP during a pulse would make it last TTL_MS
                r = b.ask(f"KEEP {TTL_MS}")
        else:
            r = b.ask(f"KEEP {TTL_MS}")
        for i in before:                                 # restarted, or it dropped them: they are not where we think
            if self.releasing is None and self.on[i] and not r.get("on", 0) >> (self.outs[i]["ch"] - 1) & 1:
                raise StationError("the relay dropped")

    def is_on(self, group, name):
        return any(self.on[i] is True for i, o in enumerate(self.outs)
                   if o["role"] == "manual" and o["group"] == group and o["name"] == name)

    def antennas_for_tx(self):
        """v0.80.0: the antenna of the band before the RF; returns what must still be on after the sequence. (lock held)"""
        want = dict(self.plan() or {}) if self.plan is not None else {}
        for g in [g for g in want if g in self.by_hand]:
            if self.need and not (want[g] != "-" and self.is_on(g, want[g])):
                raise StationError("antenna chosen by hand: not the one of this band")
            del want[g]
        if self.need and "-" in want.values():
            raise StationError("no antenna for this band")
        try:
            self.arrange(want)
        except StationError:
            if self.need:
                raise
        return {g: n for g, n in want.items() if n != "-"} if self.need else {}

    def arrange(self, want):
        """{group: name}: these outputs on, the others of their group off. Nothing moves if it is already so. Never during a TX."""
        with self.lock:
            if self.keyed or self.closed:
                raise StationError("on air")
            for g, name in want.items():
                mine = [i for i, o in enumerate(self.outs) if o["role"] == "manual" and o["group"] == g]
                one = next((i for i in mine if self.outs[i]["name"] == name), None)
                if one is None and name != "-":
                    raise StationError(f"{name}: no such output")
                off = [i for i in mine if i != one and self.on[i] is not False]
                if one is not None and self.on[one] is True and not off:
                    continue
                for i in off:
                    self.write(i, False)
                if one is not None:
                    if off:
                        self.sleep(GAP_S)
                    self.write(one, True)

    def set_manual(self, i, v):
        """By hand, never during a TX."""
        with self.lock:
            o = self.outs[i]
            self.dead.clear()
            if self.keyed or self.closed:
                raise StationError("on air")
            if o["role"] != "manual":
                raise StationError("not a manual output")
            self.by_hand.add(o["group"])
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
                if self.left_alone(self.outs[i]):
                    continue
                if self.on[i] is not None or self.outs[i]["latch"]:      # (a bistable relay stays where it is left)
                    try:
                        self.write(i, False)
                    except StationError:
                        pass
            for p in self.ports.values():
                p.close()
            for t in self.texts.values():
                t.close()
            for b in self.boards.values():
                b.close()


class Sensors:
    """Analog inputs of the PDX STATION boards (firmware 0.2.0), read over and over in a thread while it is open.
    wanted = {id: (mac of the board, GPIO)}; mv = {id: (mV, time)}; errors = {mac: text}."""
    PERIOD_S, AGAIN_S, OLD_S = 0.4, 5.0, 2.5

    def __init__(self, wanted, boards, station=lambda: None, ask=None, find=None):
        self.wanted = {k: v for k, v in wanted.items() if v[0] in boards}
        self.boards = {m: Board(m, dict(boards[m]), ask, find) for m in {v[0] for v in self.wanted.values()}}
        self.station, self.mv, self.errors, self.closed = station, {}, {}, threading.Event()
        threading.Thread(target=self.run, daemon=True).start()

    def read(self, mac):
        ctl = self.station()                             # one USB port, one owner: the relays have it
        b = ctl.boards.get(mac) if ctl is not None and not ctl.closed else None
        ids = [k for k, v in self.wanted.items() if v[0] == mac]
        r = (b or self.boards[mac]).ask("ADC " + ",".join(str(int(self.wanted[k][1])) for k in ids))
        now = time.monotonic()
        for k, v in zip(ids, r["mv"]):
            self.mv[k] = (float(v), now)

    def run(self):
        after = {}
        while not self.closed.wait(self.PERIOD_S):
            for mac in self.boards:
                if self.closed.is_set() or time.monotonic() < after.get(mac, 0):
                    continue
                try:
                    self.read(mac)
                    self.errors.pop(mac, None)
                except Exception as e:
                    self.errors[mac] = str(e) or type(e).__name__
                    if not self.closed.is_set():
                        self.boards[mac].close()
                    after[mac] = time.monotonic() + self.AGAIN_S

    def fresh(self):
        """{id: mV} of the readings not too old."""
        now = time.monotonic()
        return {k: v for k, (v, t) in list(self.mv.items()) if now - t <= self.OLD_S}

    def close(self):
        self.closed.set()
        for b in self.boards.values():                   # the USB port is free at once, for the relays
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
