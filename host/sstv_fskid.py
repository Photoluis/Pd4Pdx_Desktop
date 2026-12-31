"""v0.71.0 (the user, 31/12): FSK ID of SSTV: the callsign in tones right after the picture, as MMSSTV, QSSTV, slowrx.

Format by JE3HHT (fskid.txt of MMSSTV, "you can freely use the MMSSTV compatible FSKID in your program"):
1500 Hz 300 ms, 2100 Hz 100 ms, 1900 Hz 22 ms (start), then symbols of 6 bits of 22 ms, 1900 Hz = 1, 2100 Hz = 0:
0x2A, the characters (ASCII - 0x20), 0x01, XOR of the characters. That text says bit 5 first, but the program itself
(and QSSTV, slowrx, pySSTV) sends and reads bit 0 first: done the same here. No Qt."""
import re

import numpy as np

import sstv

BIT_MS = 22.0
MARK, SPACE = 1900.0, 2100.0
MAX_CHARS = 16
CALL = re.compile(r"^(?=.*\d)(?=.*[A-Z])[A-Z0-9/\-]{3,16}$")


def clean(call):
    """The callsign as it can be sent, "" if it is not one."""
    c = "".join(str(call or "").upper().split())
    return c if CALL.match(c) else ""


def symbols(call):
    s = [ord(c) - 0x20 for c in call]
    x = 0
    for v in s:
        x ^= v
    return [0x2A] + s + [0x01, x]


def freq_track(call, fs=sstv.FS):
    """Tone frequency per sample, to add after sstv.freq_track(). Empty if the call is not valid."""
    call = clean(call)
    if not call:
        return np.zeros(0, np.float32)
    parts = [(1500.0, 300.0), (SPACE, 100.0), (MARK, BIT_MS)]
    parts += [(MARK if (v >> b) & 1 else SPACE, BIT_MS) for v in symbols(call) for b in range(6)]
    edges = np.round(np.cumsum([0.0] + [ms for _f, ms in parts]) * fs / 1000).astype(int)
    return np.repeat(np.array([f for f, _ms in parts], np.float32), np.diff(edges))


def seconds(n_chars):
    return (422 + BIT_MS * 6 * (n_chars + 3)) / 1000


LISTEN_S = 1.2 + seconds(MAX_CHARS)                   # audio to keep after the picture


def decode(x, fs=sstv.FS, offset=0.0):
    """The callsign in the audio x that follows a picture (offset = tone offset of the picture, Hz) or "". A bit of
    22 ms hears tones up to ~35 Hz off: also tried a little above and below."""
    return max((_decode(x, fs, offset + o) for o in (0.0, -28.0, 28.0)), key=lambda r: r[1])[0]


def _decode(x, fs, offset):
    x = np.asarray(x, np.float64)
    n = int(round(BIT_MS * fs / 1000))
    if len(x) < n * 40:
        return "", 0.0
    hop = max(1, fs // 500)                            # 2 ms
    t = np.arange(len(x)) / fs
    p = []
    for f in (MARK, SPACE):                            # energy of each tone in a window of one bit
        c = np.concatenate([[0], np.cumsum(x * np.exp(-2j * np.pi * (f + offset) * t))])
        p.append(np.abs(c[n:] - c[:-n])[::hop] ** 2)
    e = p[0] + p[1]                                    # digital silence is not a tone: floor on the energy
    d = (p[0] - p[1]) / (e + 1e-3 * e.max() + 1e-12)   # +1 = mark, -1 = space
    step = BIT_MS * fs / 1000 / hop
    head = np.array([-1, -1, -1, -1, 1] + [1 if (0x2A >> b) & 1 else -1 for b in range(6)], np.float64)
    last = len(d) - int(step * (len(head) + 6 * 4))
    if last <= 0:
        return "", 0.0
    at = np.round(np.arange(len(head)) * step).astype(int)
    score = sum(h * d[a:a + last] for h, a in zip(head, at)) / len(head)
    best = ("", 0.0)
    for s0 in np.argsort(-score)[:60]:                 # the best places of the header, checksum required
        if score[s0] < 0.35:
            break
        first, conf, out, chk = s0 + step * len(head), [], [], None
        for k in range(MAX_CHARS + 2):
            idx = np.round(first + (np.arange(6) + 6 * k) * step).astype(int)
            if idx[-1] >= len(d):
                break
            v = d[idx]
            conf.append(np.abs(v).mean())
            sym = int(sum(1 << b for b in range(6) if v[b] > 0))
            if chk is not None:
                text = "".join(chr(c + 0x20) for c in out)
                q = float(score[s0] + np.mean(conf))
                if sym == chk and CALL.match(text) and q > best[1]:
                    best = (text, q)
                break
            if sym == 0x01:
                chk = 0
                for c in out:
                    chk ^= c
                if len(out) < 3:
                    break
            else:
                out.append(sym)
    return best


class Listener:
    """After each picture: waits for the audio and looks for the ID. offer() at the end of a picture, poll() with the
    ring of audio (raw, absolute index of raw[0]); calls found(tag, call) once per picture."""

    def __init__(self, found, fs=sstv.FS):
        self.fs, self.found, self.jobs = fs, found, []

    def offer(self, tag, start, offset):
        self.jobs.append([tag, int(start), float(offset), 0])

    def poll(self, raw, base, final=False):
        end = base + len(raw)
        for j in list(self.jobs):
            tag, start, offset, tried = j
            have = (end - start) / self.fs
            full = final or have >= LISTEN_S
            if not full and (have < seconds(3) or end - tried < 0.5 * self.fs):
                continue
            j[3] = end
            a = max(0, start - int(0.4 * self.fs) - base)
            call = decode(raw[a:a + int((LISTEN_S + 0.4) * self.fs)], self.fs, offset)
            if call or full:
                self.jobs.remove(j)
            if call:
                self.found(tag, call)
