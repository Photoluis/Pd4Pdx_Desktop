"""v0.51.0: APRS digipeater rules (no Qt, no radio): which heard frames to repeat and the new path.

Modes (New-N paradigm):
  "fillin"  WIDE1-1 only (home fill-in digipeater, the recommended choice for a fixed station)
  "wide"    WIDE1-1 and WIDEn-N (n <= max_hops), for a high site
Always: a path entry equal to MYCALL (or an alias) is repeated; own frames and frames already repeated by us are not;
the same frame (source + destination + information) is not repeated twice within DUPE_S seconds.
The transmitter is separate (packet_tx.py)."""
import re
import time

import ax25

DUPE_S = 30.0
MAX_PATH = 8
_WIDE = re.compile(r"^WIDE([1-7])-([0-7])$")


def base(call):
    return call.rstrip("*").upper()


def enc_call(call, last=False, hbit=False):
    c, _, ssid = base(call).partition("-")
    b = [ord(ch) << 1 for ch in c.ljust(6)[:6]]
    b.append(0x60 | ((int(ssid or 0) & 15) << 1) | (1 if last else 0) | (0x80 if hbit else 0))
    return bytes(b)


def build(dest, src, path, info, ctrl=0x03, pid=0xF0):
    """AX.25 UI frame without FCS; path entries ending with '*' have the H bit (already repeated)."""
    calls = [(dest, False), (src, False)] + [(base(p), p.endswith("*")) for p in path]
    a = b"".join(enc_call(c, i == len(calls) - 1, h) for i, (c, h) in enumerate(calls))
    return a + bytes([ctrl, pid]) + bytes(info)


class Digipeater:
    def __init__(self, mycall, mode="fillin", max_hops=2, aliases=(), clock=time.monotonic):
        self.mycall = base(mycall)
        self.mode = mode if mode in ("fillin", "wide") else "fillin"
        self.max_hops = int(max_hops)
        self.aliases = {base(a) for a in aliases if a}
        self.clock = clock
        self.seen = {}
        self.n_repeated = 0

    def _dupe(self, r):
        now = self.clock()
        for k in [k for k, t in self.seen.items() if now - t > DUPE_S]:
            del self.seen[k]
        key = (base(r["src"]), base(r["dest"]), bytes(r.get("info") or b""))
        if key in self.seen:
            return True
        self.seen[key] = now
        return False

    def new_path(self, r):
        """The path to send, or None (not for us)."""
        if r.get("ctrl") != 0x03 or not self.mycall:
            return None
        path = list(r.get("path") or [])
        if base(r["src"]) == self.mycall or any(p.endswith("*") and base(p) == self.mycall for p in path):
            return None
        i = next((k for k, p in enumerate(path) if not p.endswith("*")), None)
        if i is None:
            return None
        hop = base(path[i])
        if hop == self.mycall or hop in self.aliases:
            out = path[:i] + [self.mycall + "*"] + path[i + 1:]
        else:
            m = _WIDE.match(hop)
            if m is None:
                return None
            n, left = int(m.group(1)), int(m.group(2))
            if left == 0 or left > n:
                return None
            if n == 1:
                if left != 1:
                    return None
                out = path[:i] + [self.mycall + "*", "WIDE1*"] + path[i + 1:]
            else:
                if self.mode != "wide" or n > self.max_hops:
                    return None
                left -= 1
                nxt = f"WIDE{n}*" if left == 0 else f"WIDE{n}-{left}"
                out = path[:i] + [self.mycall + "*", nxt] + path[i + 1:]
        if len(out) > MAX_PATH:
            return None
        return out

    def handle(self, r):
        """A heard frame -> the frame to transmit (bytes without FCS) or None."""
        path = self.new_path(r)
        if path is None or self._dupe(r):
            return None
        self.n_repeated += 1
        return build(r["dest"], r["src"], path, r.get("info") or b"", r.get("ctrl", 0x03), r.get("pid") or 0xF0)


def afsk_line(frame, preamble_flags=40):
    """Frame (no FCS) -> NRZI line bits with HDLC flags (preamble ~ 260 ms at 1200 bd = TX delay)."""
    return ax25.nrzi_encode(ax25.hdlc_bits(frame, flags=preamble_flags))
