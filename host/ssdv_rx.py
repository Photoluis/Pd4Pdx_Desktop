"""SSDV packets from a byte stream (RTTY / FSK of balloons, QO-100 NB): search of the 256-byte packets, header,
CRC-32, images grouped by callsign + image ID, missing packets; telemetry sentences ($$...) collected on the side.

Packet (UKHAS layout): 0 sync 0x55 · 1 type 0x66 (with Reed-Solomon FEC) / 0x67 (without) · 2-5 callsign base-40 ·
6 image ID · 7-8 packet ID · 9-10 width/height in 16-pixel MCUs · 11 flags (bit 2 = last packet) · 12 MCU offset ·
13-14 MCU index · payload · CRC-32 (from byte 1) · FEC 32 bytes. The JPEG is rebuilt by the reference decoder `ssdv`
(Philip Heron, GPL-3.0) run as a separate program when it is installed (sdr/ssdv/ssdv.exe or in the PATH): it also
corrects packets with the Reed-Solomon code, so packets with a wrong CRC are kept for it."""
import os
import shutil
import subprocess
import time
import zlib
from pathlib import Path

PKT = 256
SYNC = 0x55
TYPE_FEC, TYPE_NOFEC = 0x66, 0x67


def decode_callsign(code):
    out = ""
    while code:
        s = code % 40
        code //= 40
        out += "-" if s == 0 else chr(ord("0") + s - 1) if s < 11 else "-" if s < 14 else chr(ord("A") + s - 14)
    return out


def encode_callsign(call):
    code = 0
    for ch in reversed(call.upper()[:6]):
        if "0" <= ch <= "9":
            s = ord(ch) - ord("0") + 1
        elif "A" <= ch <= "Z":
            s = ord(ch) - ord("A") + 14
        else:
            s = 0
        code = code * 40 + s
    return code


def crc_span(ptype):
    """(first, end) of the bytes covered by the CRC and the CRC position."""
    end = PKT - 4 - (32 if ptype == TYPE_FEC else 0)
    return 1, end


def parse(pkt):
    """Header dict + 'crc_ok' of one 256-byte candidate packet."""
    ptype = pkt[1]
    a, end = crc_span(ptype)
    crc_ok = zlib.crc32(bytes(pkt[a:end])) == int.from_bytes(pkt[end:end + 4], "big")
    return {"type": "FEC" if ptype == TYPE_FEC else "no FEC",
            "callsign": decode_callsign(int.from_bytes(pkt[2:6], "big")),
            "image": pkt[6], "packet": int.from_bytes(pkt[7:9], "big"),
            "width": pkt[9] * 16, "height": pkt[10] * 16, "flags": pkt[11], "last": bool(pkt[11] & 0x04),
            "mcu_offset": pkt[12], "mcu_index": int.from_bytes(pkt[13:15], "big"), "crc_ok": crc_ok}


def make_packet(call, image, packet, width, height, payload=b"", last=False, fec=True):
    """A packet with a correct header and CRC (tests; the FEC bytes are zero, not a real Reed-Solomon code)."""
    ptype = TYPE_FEC if fec else TYPE_NOFEC
    a, end = crc_span(ptype)
    body = bytes([SYNC, ptype]) + encode_callsign(call).to_bytes(4, "big") + bytes([image]) + \
        packet.to_bytes(2, "big") + bytes([width // 16, height // 16, (4 if last else 0), 0]) + (0).to_bytes(2, "big")
    body += payload[:end - len(body)].ljust(end - len(body), b"\0")
    body += zlib.crc32(body[a:end]).to_bytes(4, "big")
    return body.ljust(PKT, b"\0")


class Image:
    def __init__(self, call, image_id, width, height):
        self.call, self.id, self.width, self.height = call, image_id, width, height
        self.packets = {}                       # packet id -> bytes (CRC ok, or the best copy so far)
        self.good = set()
        self.total = None                       # known when the last packet arrives
        self.first = self.last_t = time.time()
        self.utc = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        self.jpeg = None

    def key(self):
        return f"{self.call}_{self.id:03d}"

    def add(self, info, pkt):
        pid = info["packet"]
        if info["crc_ok"] or pid not in self.good:
            self.packets[pid] = bytes(pkt)
            if info["crc_ok"]:
                self.good.add(pid)
        if info["last"]:
            self.total = pid + 1
        self.last_t = time.time()

    def missing(self):
        n = self.total if self.total is not None else (max(self.packets) + 1 if self.packets else 0)
        return [i for i in range(n) if i not in self.good]

    def complete(self):
        return self.total is not None and not self.missing()

    def stream(self):
        return b"".join(self.packets[k] for k in sorted(self.packets))


def ssdv_tool():
    here = Path(__file__).resolve().parent.parent / "sdr" / "ssdv" / ("ssdv.exe" if os.name == "nt" else "ssdv")
    return str(here) if here.exists() else shutil.which("ssdv")


def save_bin(img, folder):
    """All the packets of an image so far, in order (the input of `ssdv -d`)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime(img.first))
    binp = folder / f"{stamp}_SSDV_{img.key()}.bin"
    binp.write_bytes(img.stream())
    return binp


def rebuild_jpeg(img, folder):
    """Packets -> .bin, then `ssdv -d` -> .jpg. Returns the jpg path or None (tool missing / failed)."""
    binp = save_bin(img, folder)
    jpg = binp.with_suffix(".jpg")
    tool = ssdv_tool()
    if not tool:
        return None
    flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
    try:
        r = subprocess.run([tool, "-d", str(binp), str(jpg)], capture_output=True, timeout=30, **flags)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return str(jpg) if r.returncode == 0 and jpg.exists() and jpg.stat().st_size > 0 else None


def plausible(t):
    """Free text worth showing (not the bytes of a packet that happen to be printable)."""
    if len(t) < 4 or "Uf" in t[:3]:
        return False
    if t.startswith("$$"):
        return True
    words = [w for w in t.split() if len(w) >= 2]
    symbols = sum(not (c.isalnum() or c in " .,:-/") for c in t) / len(t)
    letters = sum(c.isalpha() for c in t) / len(t)
    return len(words) >= 2 and symbols <= 0.05 and letters >= 0.4


class SsdvReceiver:
    """feed(bytes) -> events: ("packet", info), ("image", Image) when it changes, ("text", line) telemetry."""
    MAX_TEXT = 200

    def __init__(self):
        self.buf = bytearray()
        self.images = {}
        self.ok = self.bad = 0
        self.line = bytearray()
        self.pending = []                     # damaged packets of an image not seen yet (its first packets)

    def feed(self, data):
        ev = []
        for b in data:                                                  # printable text and $$ telemetry lines
            if b in (10, 13):
                if self.line:
                    t = self.line.decode("ascii", "replace")
                    if "$$" in t or plausible(t):
                        ev.append(("text", t[-self.MAX_TEXT:]))
                    self.line = bytearray()
            elif 32 <= b < 127:
                self.line.append(b)
                if len(self.line) > self.MAX_TEXT:
                    self.line = self.line[-self.MAX_TEXT:]
            elif b == SYNC:
                self.line = bytearray()
        self.buf += bytes(data)
        while True:
            i = self.buf.find(bytes([SYNC]))
            if i < 0:
                self.buf.clear()
                break
            if len(self.buf) - i < 2:
                del self.buf[:i]
                break
            if self.buf[i + 1] not in (TYPE_FEC, TYPE_NOFEC):
                del self.buf[:i + 1]
                continue
            if len(self.buf) - i < PKT:
                del self.buf[:i]
                break
            pkt = self.buf[i:i + PKT]
            info = parse(pkt)
            if info["crc_ok"]:
                del self.buf[:i + PKT]
                self.ok += 1
            elif info["type"] == "FEC" and info["width"] and info["height"]:
                # maybe a packet with errors (the FEC of ssdv can fix it): keep it, but skip only its sync
                del self.buf[:i + 1]
                self.bad += 1
            else:
                del self.buf[:i + 1]
                continue
            key = (info["callsign"], info["image"])
            img = self.images.get(key)
            if img is None and not info["crc_ok"]:                      # a damaged packet of an unknown image:
                self.pending = (self.pending + [(info, bytes(pkt))])[-32:]   # kept until its image shows up
                continue
            if img is None or (info["crc_ok"] and (img.width, img.height) != (info["width"], info["height"])):
                img = self.images[key] = Image(info["callsign"], info["image"], info["width"], info["height"])
                for pinfo, ppkt in [x for x in self.pending if (x[0]["callsign"], x[0]["image"]) == key]:
                    img.add(pinfo, ppkt)
                self.pending = [x for x in self.pending if (x[0]["callsign"], x[0]["image"]) != key]
            img.add(info, pkt)
            ev.append(("packet", info))
            ev.append(("image", img))
        return ev


def encode_jpeg(jpeg_path, callsign, image_id, quality=4):
    """SSDV packets of a JPEG (baseline, 4:2:0, sides multiple of 16) by `ssdv -e`. Raises IOError."""
    tool = ssdv_tool()
    if not tool:
        raise IOError("ssdv decoder/encoder not installed (tools/build_ssdv.sh)")
    import tempfile
    call = "".join(c for c in callsign.upper() if c.isalnum())[:6] or "PD4PDX"
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "packets.bin")
        flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
        r = subprocess.run([tool, "-e", "-c", call, "-i", str(int(image_id) % 256), "-q", str(int(quality)),
                            str(jpeg_path), out], capture_output=True, timeout=30, **flags)
        data = open(out, "rb").read() if os.path.exists(out) else b""
    if not data or len(data) % PKT:
        raise IOError("ssdv -e: " + (r.stderr or r.stdout).decode("ascii", "replace").strip()[-200:])
    return data
