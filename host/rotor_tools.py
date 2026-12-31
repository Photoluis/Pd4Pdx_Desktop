"""v0.57.1 (the user, 30/12, ideas from PstRotator): tools of the ROTATOR module, without Qt.

  * OffsetRotor  - offset / calibration: a proxy around any rotator, the program sees azimuth + offset (and the
                   elevation + offset); GOTO sends the target minus the offset. "Calibrate" = the reading now is X.
  * Presets      - 12 direction presets (name, AZ, EL) + the PARK position, JSON in the settings.
  * astro_azel   - Moon, Sun or a fixed RA / DEC (J2000) seen from the station, and the time the body sets.
  * wind         - wind speed and direction at the station (Open-Meteo, free, no key; only the centre of the 4
                   character locator square is sent), "point into the wind" above a threshold.
  * Servers      - remote control: UDP in the PstRotator format (loggers and contest programs: N1MM+, Log4OM,
                   DXLog, ...), TCP in the Hamlib rotctld format (Gpredict, loggers, scripts) and a small web page
                   (browser / phone on the LAN, PIN). The servers never move the rotator themselves: they put
                   commands in a queue the window takes on its own timer (limits, ramp and alarms apply as for a
                   GOTO from the window).
"""
import json
import math
import queue
import re
import socket
import socketserver
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

N_PRESETS = 12
UDP_PORT = 12000            # PstRotator default
TCP_PORT = 4533             # Hamlib rotctld default
WEB_PORT = 8090


# --- offset / calibration -----------------------------------------------------------------------------------------
class OffsetRotor:
    """Wraps a rotator: az/el read = raw + offset, GOTO = target - offset. Everything else goes to the rotator."""

    def __init__(self, rot, az_off=0.0, el_off=0.0):
        object.__setattr__(self, "_rot", rot)
        object.__setattr__(self, "az_off", float(az_off))
        object.__setattr__(self, "el_off", float(el_off))

    def __getattr__(self, name):
        return getattr(self._rot, name)

    def __setattr__(self, name, value):
        if name in ("az_off", "el_off", "_rot"):
            object.__setattr__(self, name, value)
        elif name == "az":
            self._rot.az = None if value is None else (value - self.az_off) % 360
        elif name == "el":
            self._rot.el = None if value is None else value - self.el_off
        else:
            setattr(self._rot, name, value)

    @property
    def raw(self):
        return self._rot

    @property
    def az(self):
        a = self._rot.az
        return None if a is None else (a + self.az_off) % 360

    @property
    def el(self):
        e = self._rot.el
        return None if e is None else e + self.el_off

    def goto(self, az, el=None):
        return self._rot.goto((float(az) - self.az_off) % 360, None if el is None else float(el) - self.el_off)

    def stop(self):
        return self._rot.stop()

    def close(self):
        return self._rot.close()


def calibrate(raw_reading, true_value, axis="az"):
    """Offset that makes the raw reading show the true value."""
    if raw_reading is None:
        return None
    d = float(true_value) - float(raw_reading)
    return ((d + 180) % 360) - 180 if axis == "az" else d


# --- presets ------------------------------------------------------------------------------------------------------
def default_presets():
    return [{"name": f"P{i + 1}", "az": None, "el": None} for i in range(N_PRESETS)]


def load_presets(text):
    try:
        data = json.loads(text) if text else []
    except (TypeError, ValueError):
        data = []
    out = default_presets()
    for i, p in enumerate(data[:N_PRESETS]):
        if isinstance(p, dict):
            out[i] = {"name": str(p.get("name") or f"P{i + 1}")[:12],
                      "az": None if p.get("az") is None else float(p["az"]) % 360,
                      "el": None if p.get("el") is None else float(p["el"])}
    return out


def dump_presets(presets):
    return json.dumps(presets[:N_PRESETS])


# --- Moon, Sun, RA/DEC ----------------------------------------------------------------------------------------------
def parse_ra(text):
    """RA as hours: '5h34m31.9s', '5:34:31.9', '5 34 31.9' or decimal hours ('83.63d' = degrees)."""
    t = str(text).strip().lower()
    if t.endswith("d"):
        return float(t[:-1]) / 15.0
    nums = [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", t)]
    if not nums:
        raise ValueError("RA")
    h = nums[0] + (nums[1] / 60 if len(nums) > 1 else 0) + (nums[2] / 3600 if len(nums) > 2 else 0)
    if not 0 <= h < 24:
        raise ValueError("RA")
    return h


def parse_dec(text):
    """DEC as degrees: '+22d00m52s', '22:00:52', '-5 23 28' or decimal."""
    t = str(text).strip().lower()
    neg = t.startswith("-")
    nums = [abs(float(x)) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", t)]
    if not nums:
        raise ValueError("DEC")
    d = nums[0] + (nums[1] / 60 if len(nums) > 1 else 0) + (nums[2] / 3600 if len(nums) > 2 else 0)
    d = -d if neg else d
    if not -90 <= d <= 90:
        raise ValueError("DEC")
    return d


def make_body(target, ra=None, dec=None):
    import ephem
    if target == "moon":
        return ephem.Moon()
    if target == "sun":
        return ephem.Sun()
    if target == "radec":
        b = ephem.FixedBody()
        b._ra = math.radians(float(ra) * 15.0)
        b._dec = math.radians(float(dec))
        b._epoch = ephem.J2000
        return b
    raise ValueError(target)


def astro_azel(target, lat, lon, when=None, ra=None, dec=None):
    """(az, el) in degrees of the Moon / Sun / RA-DEC at `when` (UTC datetime, default now)."""
    import ephem
    import datetime
    obs = ephem.Observer()
    obs.lat, obs.lon = str(lat), str(lon)
    obs.pressure = 0                      # geometric (radio): no optical refraction
    obs.date = when or datetime.datetime.utcnow()
    b = make_body(target, ra, dec)
    b.compute(obs)
    return math.degrees(b.az), math.degrees(b.alt)


def next_setting(target, lat, lon, when=None, ra=None, dec=None):
    """UTC datetime of the next set below the horizon (None: always up / never up)."""
    import ephem
    import datetime
    obs = ephem.Observer()
    obs.lat, obs.lon = str(lat), str(lon)
    obs.pressure = 0
    obs.horizon = "0"
    obs.date = when or datetime.datetime.utcnow()
    try:
        return obs.next_setting(make_body(target, ra, dec)).datetime()
    except (ephem.AlwaysUpError, ephem.NeverUpError):
        return None


# --- wind ---------------------------------------------------------------------------------------------------------
WIND_URL = "https://api.open-meteo.com/v1/forecast?latitude={lat:.1f}&longitude={lon:.1f}" \
           "&current=wind_speed_10m,wind_direction_10m,wind_gusts_10m&wind_speed_unit=kmh"


def parse_wind(text):
    """(speed km/h, gusts km/h, direction the wind comes FROM, degrees) from the Open-Meteo answer."""
    d = json.loads(text)["current"]
    return float(d["wind_speed_10m"]), float(d.get("wind_gusts_10m") or d["wind_speed_10m"]), \
        float(d["wind_direction_10m"]) % 360


def fetch_wind(lat, lon, timeout=8):
    req = urllib.request.Request(WIND_URL.format(lat=lat, lon=lon), headers={"User-Agent": "Pd4Pdx-Desktop"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return parse_wind(r.read().decode("utf-8"))


def bearing(lat1, lon1, lat2, lon2):
    """Great-circle azimuth (degrees) and distance (km) from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    az = (math.degrees(math.atan2(y, x)) + 360) % 360
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)
    return az, 6371.0 * math.acos(max(-1.0, min(1.0, c)))


def wind_target(direction_from, mode="into"):
    """Azimuth to point the antenna: 'into' = boom into the wind (the wind comes from there, least surface),
    'across' = 90 degrees from it."""
    return direction_from % 360 if mode == "into" else (direction_from + 90) % 360


# --- remote control -----------------------------------------------------------------------------------------------
class Remote:
    """Shared by the three servers: commands queue (to the GUI thread) and the last state (from the GUI thread)."""

    def __init__(self):
        self.cmds = queue.Queue()
        self.state = {"az": None, "el": None, "online": False, "has_el": False, "presets": [], "note": ""}
        self.lock = threading.Lock()
        self.log = []

    def put(self, *cmd):
        self.cmds.put(tuple(cmd))

    def take(self):
        out = []
        while True:
            try:
                out.append(self.cmds.get_nowait())
            except queue.Empty:
                return out

    def update(self, **kw):
        with self.lock:
            self.state.update(kw)

    def snapshot(self):
        with self.lock:
            return dict(self.state)


def pst_command(text, remote):
    """PstRotator UDP: <PST><AZIMUTH>123</AZIMUTH><ELEVATION>12</ELEVATION></PST>, <PST><STOP>1</STOP></PST>,
    <PST><PARK>1</PARK></PST>, <PST>AZ?</PST> / <PST>EL?</PST>. Returns the answer text (or '')."""
    t = text.strip()
    up = t.upper()
    if "AZ?" in up:
        s = remote.snapshot()
        return "" if s["az"] is None else f"AZ:{s['az']:.1f}"
    if "EL?" in up:
        s = remote.snapshot()
        return "" if s["el"] is None else f"EL:{s['el']:.1f}"
    if "<STOP>" in up:
        remote.put("stop")
        return ""
    if "<PARK>" in up:
        remote.put("park")
        return ""
    az = re.search(r"<AZIMUTH>\s*([-+]?\d+(?:\.\d+)?)\s*</AZIMUTH>", t, re.I)
    el = re.search(r"<ELEVATION>\s*([-+]?\d+(?:\.\d+)?)\s*</ELEVATION>", t, re.I)
    if az or el:
        remote.put("goto", float(az.group(1)) % 360 if az else None, float(el.group(1)) if el else None)
    return ""


def rotctld_command(line, remote):
    """Hamlib rotctld (TCP, one command a line): p / \\get_pos -> 'az\\nel\\n'; P az el / \\set_pos -> RPRT 0;
    S / \\stop; K / \\park; _ / \\get_info; q = close. Returns (answer, close)."""
    t = line.strip()
    if not t:
        return "", False
    parts = t.split()
    c = parts[0]
    if c in ("q", "Q", "\\quit"):
        return "", True
    if c in ("p", "\\get_pos"):
        s = remote.snapshot()
        return f"{(s['az'] or 0.0):.6f}\n{(s['el'] or 0.0):.6f}\n", False
    if c in ("P", "\\set_pos"):
        try:
            az, el = float(parts[1]), float(parts[2]) if len(parts) > 2 else 0.0
        except (IndexError, ValueError):
            return "RPRT -1\n", False
        remote.put("goto", az % 360, el)
        return "RPRT 0\n", False
    if c in ("S", "\\stop"):
        remote.put("stop")
        return "RPRT 0\n", False
    if c in ("K", "\\park"):
        remote.put("park")
        return "RPRT 0\n", False
    if c in ("_", "\\get_info"):
        return "Pd4Pdx Desktop rotator\n", False
    if c in ("\\dump_state",):
        return "0\n0.000000\n360.000000\n0.000000\n90.000000\n", False
    return "RPRT -4\n", False


WEB_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Pd4Pdx rotator</title><style>
body{background:#0b1018;color:#e6edf3;font-family:Segoe UI,Arial,sans-serif;margin:16px}
h1{font-size:20px;margin:0 0 8px}#pos{font-size:44px;color:#ffc93c;margin:8px 0}
button{background:#1e3a64;color:#fff;border:1px solid #3d5a80;border-radius:6px;padding:10px 12px;margin:3px;
font-size:15px}button.stop{background:#a02020}input{background:#101a28;color:#fff;border:1px solid #3d5a80;
border-radius:6px;padding:9px;width:90px;font-size:15px}#note{color:#9aa8b5;margin-top:8px}</style></head><body>
<h1>Pd4Pdx Desktop · ROTATOR</h1><div id="pos">—</div>
<div>AZ <input id="az" inputmode="decimal"> EL <input id="el" inputmode="decimal">
<button onclick="go()">GOTO</button><button class="stop" onclick="cmd('stop')">STOP</button>
<button onclick="cmd('park')">PARK</button></div><div id="pre"></div><div id="note"></div>
<script>
const pin=new URLSearchParams(location.search).get('pin')||'';
function q(u){return fetch(u+(u.includes('?')?'&':'?')+'pin='+encodeURIComponent(pin)).then(r=>r.json())}
function cmd(c,a){q('/api/'+c+(a?'?'+a:'')).then(show)}
function go(){cmd('goto','az='+document.getElementById('az').value+'&el='+document.getElementById('el').value)}
function show(s){if(s.error){document.getElementById('note').textContent=s.error;return}
document.getElementById('pos').textContent=s.az==null?'—':('AZ '+s.az.toFixed(1)+'°'+(s.has_el&&s.el!=null?
'  EL '+s.el.toFixed(1)+'°':''));document.getElementById('note').textContent=(s.online?'':'offline · ')+s.note;
let h='';(s.presets||[]).forEach((p,i)=>{if(p.az!=null)h+='<button onclick="cmd(\\'preset\\',\\'n='+i+'\\')">'+
p.name+' '+Math.round(p.az)+'°</button>'});document.getElementById('pre').innerHTML=h}
setInterval(()=>q('/api/state').then(show),1000);q('/api/state').then(show);
</script></body></html>"""


class Servers:
    """Starts / stops the UDP, TCP and web servers. bind = '127.0.0.1' (this PC) or '0.0.0.0' (LAN)."""

    def __init__(self, remote):
        self.remote = remote
        self.udp = self.tcp = self.web = None
        self.threads = []
        self.errors = {}

    # UDP (PstRotator)
    def start_udp(self, port=UDP_PORT, bind="127.0.0.1"):
        self.stop_udp()
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind((bind, int(port)))
            s.settimeout(0.5)
        except OSError as e:
            self.errors["udp"] = str(e)
            return False
        self.udp = s
        self.errors.pop("udp", None)
        th = threading.Thread(target=self._udp_loop, args=(s, int(port)), daemon=True)
        th.start()
        return True

    def _udp_loop(self, s, port):
        while self.udp is s:
            try:
                data, addr = s.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            ans = pst_command(data.decode("ascii", "replace"), self.remote)
            if ans:
                try:
                    s.sendto(ans.encode("ascii"), (addr[0], port + 1))       # PstRotator answers on port + 1
                except OSError:
                    pass

    def stop_udp(self):
        s, self.udp = self.udp, None
        if s is not None:
            try:
                s.close()
            except OSError:
                pass

    # TCP (rotctld)
    def start_tcp(self, port=TCP_PORT, bind="127.0.0.1"):
        self.stop_tcp()
        remote = self.remote

        class H(socketserver.StreamRequestHandler):
            def handle(self):
                for raw in self.rfile:
                    ans, close = rotctld_command(raw.decode("ascii", "replace"), remote)
                    if ans:
                        self.wfile.write(ans.encode("ascii"))
                    if close:
                        break

        class Srv(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True
        try:
            self.tcp = Srv((bind, int(port)), H)
        except OSError as e:
            self.errors["tcp"] = str(e)
            return False
        self.errors.pop("tcp", None)
        threading.Thread(target=self.tcp.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()
        return True

    def stop_tcp(self):
        srv, self.tcp = self.tcp, None
        if srv is not None:
            srv.shutdown()
            srv.server_close()

    # web page
    def start_web(self, port=WEB_PORT, bind="127.0.0.1", pin=""):
        self.stop_web()
        remote = self.remote

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, code, body, ctype="application/json"):
                b = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype + "; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                if u.path in ("/", "/index.html"):
                    return self.send(200, WEB_PAGE, "text/html")
                if not u.path.startswith("/api/"):
                    return self.send(404, '{"error":"not found"}')
                if pin and q.get("pin") != pin:
                    return self.send(403, '{"error":"PIN"}')
                c = u.path[5:]
                try:
                    if c == "goto":
                        az = float(q["az"]) % 360 if q.get("az") else None
                        el = float(q["el"]) if q.get("el") else None
                        remote.put("goto", az, el)
                    elif c in ("stop", "park"):
                        remote.put(c)
                    elif c == "preset":
                        remote.put("preset", int(q["n"]))
                    elif c != "state":
                        return self.send(404, '{"error":"command"}')
                except (KeyError, ValueError):
                    return self.send(400, '{"error":"value"}')
                return self.send(200, json.dumps(remote.snapshot()))

        try:
            self.web = ThreadingHTTPServer((bind, int(port)), H)
        except OSError as e:
            self.errors["web"] = str(e)
            return False
        self.web.daemon_threads = True
        self.errors.pop("web", None)
        threading.Thread(target=self.web.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()
        return True

    def stop_web(self):
        srv, self.web = self.web, None
        if srv is not None:
            srv.shutdown()
            srv.server_close()

    def stop_all(self):
        self.stop_udp()
        self.stop_tcp()
        self.stop_web()


def lan_addresses():
    """IPv4 addresses of this PC (for the web page link), loopback excluded."""
    out = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            a = info[4][0]
            if not a.startswith("127.") and a not in out:
                out.append(a)
    except OSError:
        pass
    return out
