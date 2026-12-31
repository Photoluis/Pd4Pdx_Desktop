"""v0.64.0 (the user, 30/12): a very small DHCP server for a PLUTO+ on a direct cable to this PC.

The board asks the network for its address: with a router the router answers, on a direct cable nobody does. This server
answers there, and only there:
  - it listens only on the PC adapters that have an automatic 169.254.x.x address, i.e. where no DHCP server (router)
    answered: it never works on the home network;
  - it answers only to embedded SDR boards (host name libresdr / pluto / ..., or the udhcp client of their Linux);
  - one address, 169.254.10.20, no gateway and no DNS: the internet connection of the PC is not touched.
Off by default (Settings > PLUTO+ > Connection: direct cable)."""
import os
import re
import socket
import struct
import subprocess
import threading
import time

GIVE = "169.254.10.20"
MASK = "255.255.0.0"
LEASE_S = 7 * 86400
COOKIE = b"\x63\x82\x53\x63"
NAMES = re.compile(r"pluto|libre|tezuka|sdr|antsdr|zynq", re.I)


def pc_addresses():
    """IPv4 addresses of this PC."""
    if os.name == "nt":
        try:
            return sorted(set(socket.gethostbyname_ex(socket.gethostname())[2]) - {"127.0.0.1"})
        except OSError:
            return []
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted(set(re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", out)) - {"127.0.0.1"})


def link_local(addresses):
    """The adapters where no router answered (automatic address), without the one we give to the board."""
    return [a for a in addresses if a.startswith("169.254.") and a != GIVE]


def parse(d):
    """{'type','mac','host','vendor','want','server','xid'} of a DHCP request, or None."""
    if len(d) < 244 or d[0] != 1 or d[1] != 1 or d[2] != 6 or d[236:240] != COOKIE:
        return None
    opt, i = {}, 240
    while i < len(d) and d[i] != 255:
        if d[i] == 0:
            i += 1
            continue
        if i + 1 >= len(d) or i + 2 + d[i + 1] > len(d):
            break
        opt[d[i]] = d[i + 2:i + 2 + d[i + 1]]
        i += 2 + d[i + 1]

    def ip(b):
        return socket.inet_ntoa(b) if b and len(b) == 4 else ""
    return {"type": (opt.get(53) or b"\0")[0], "mac": d[28:34].hex(":"), "host": opt.get(12, b"").decode("latin-1"),
            "vendor": opt.get(60, b"").decode("latin-1"), "want": ip(opt.get(50)) or
            (socket.inet_ntoa(d[12:16]) if d[12:16] != b"\0\0\0\0" else ""), "server": ip(opt.get(54)), "raw": d}


def is_board(q):
    return bool(NAMES.search(q["host"]) or q["vendor"].lower().startswith("udhcp"))


def answer(q, me):
    """(kind, packet) to send for a request: OFFER, ACK, NAK, or (None, None) = silence."""
    if q is None or q["type"] not in (1, 3) or not is_board(q) or (q["server"] and q["server"] != me):
        return None, None
    d = q["raw"]
    kind = "OFFER" if q["type"] == 1 else "ACK"
    if q["type"] == 3 and q["want"] and q["want"] != GIVE:
        kind = "NAK"                                      # an address of another network: ask again
    nak = kind == "NAK"
    r = struct.pack("!BBBB", 2, 1, 6, 0) + d[4:8] + b"\0\0" + b"\x80\0" + b"\0" * 4
    r += socket.inet_aton("0.0.0.0" if nak else GIVE) + socket.inet_aton(me) + b"\0" * 4 + d[28:44] + b"\0" * 192 + COOKIE
    r += bytes([53, 1, {"OFFER": 2, "ACK": 5, "NAK": 6}[kind], 54, 4]) + socket.inet_aton(me)
    if not nak:
        r += bytes([51, 4]) + struct.pack("!I", LEASE_S) + bytes([1, 4]) + socket.inet_aton(MASK)
    return kind, (r + b"\xff").ljust(300, b"\0")


class CableDhcp(threading.Thread):
    """The server: follows the adapters as they come and go. `status` = a key for the GUI, `events` = lines for the log."""
    PORT, CLIENT = 67, ("255.255.255.255", 68)

    def __init__(self, addresses=pc_addresses, period=3.0):
        super().__init__(daemon=True)
        self.addresses, self.period = addresses, period
        self.socks, self.status, self.error, self.events = {}, "wait", "", []
        self.running = True

    def _follow(self):
        now = link_local(self.addresses())
        for ip in [i for i in self.socks if i not in now]:
            self.socks.pop(ip).close()
        self.error = ""
        for ip in now:
            if ip in self.socks:
                continue
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.bind((ip, self.PORT))
                self.socks[ip] = s
            except OSError as e:                          # Linux without root, another DHCP server
                s.close()
                self.error = str(e)
        self.status = "listen" if self.socks else "error" if self.error else "wait"

    def _serve(self, ip, s):
        d, _ = s.recvfrom(2048)
        q = parse(d)
        kind, pkt = answer(q, ip)
        if kind:
            s.sendto(pkt, self.CLIENT)
            if kind == "ACK":
                self.events.append((q["host"] or q["vendor"], q["mac"], GIVE))

    def run(self):
        import select
        t = -1e9
        while self.running:
            if time.monotonic() - t > self.period:
                t = time.monotonic()
                self._follow()
            if not self.socks:
                time.sleep(0.2)
                continue
            try:
                ready = select.select(list(self.socks.values()), [], [], 0.3)[0]
            except (OSError, ValueError):
                ready, t = [], -1e9
            for ip, s in list(self.socks.items()):
                if s in ready:
                    try:
                        self._serve(ip, s)
                    except OSError:                       # cable unplugged in that moment
                        s.close()
                        self.socks.pop(ip, None)
                        t = -1e9
        for s in self.socks.values():
            s.close()
        self.socks = {}

    def stop(self):
        self.running = False
        self.join(2)
