"""AO-40 format telemetry chain (v0.42.0): FUNcube (AO-73, JO-97: DBPSK 1200, AO-40 FEC) and the QO-100 / AO-40
PSK beacon (Manchester DBPSK 400: uncoded 512-byte blocks with CRC + FEC blocks). Complex IQ of the RX DSP MONITOR
channel or a recording (real audio, the signal anywhere in it). No Qt. Receive only.

The first seconds are kept to measure the carrier (line of z^2) and the symbol rate (line of |z|^2: recordings are
often resampled, SatNOGS FUNcube audio = 1202-1204 Bd); then everything is demodulated, the carrier is measured
again every 4 s."""
import csv
import datetime
import os

import numpy as np

import ao40
import bpsk
import usp

BASE = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Pd4Pdx_Desktop", "ao40")
DIR = os.environ.get("PD4PDX_AO40_DIR", BASE)

MODES = {"FUNCUBE 1200": (1200.0, False), "AO-40 400": (400.0, True)}      # baud, Manchester
FUNCUBE = ("AO-73", "JO-97", "EO-88", "UKUBE-1", "FUNCUBE-1", "FUNCUBE")
WARMUP_S = 12.0
REFRESH_S = 4.0


def mode_of(name, row):
    """Transmitter row of sat_track.read_tx -> mode of MODES or None."""
    m, baud = (row[5] or "").upper(), int(row[8] or 0)
    if "BPSK" not in m:
        return None
    if baud == 400 or "400" in m:
        return "AO-40 400"
    if baud == 1200 and name.upper() in FUNCUBE:
        return "FUNCUBE 1200"
    return None


def sources(txs):
    """{satellite: [(label, mode, dl MHz, needs the LNB)]}."""
    out = {}
    for name, rows in sorted(txs.items()):
        for r in rows:
            m = mode_of(name, r)
            dl = (r[3] + r[4]) / 2 if r[4] else r[3]
            if m is None or dl <= 0:
                continue
            kind = "DBPSK 1200 · AO-40 FEC" if m == "FUNCUBE 1200" else "BPSK 400 · AO-40 text + FEC"
            label = f"{kind} · {dl:.3f} MHz · {r[9][:32]}".rstrip(" ·")
            out.setdefault(name, []).append((label, m, dl, dl > 6000))
    if "QO-100" not in out:                    # v0.45.0: the QO-100 beacons always in the list (same format as AO-40)
        out["QO-100"] = [(f"BPSK 400 · AO-40 text + FEC · {dl:.3f} MHz · {lab}", "AO-40 400", dl, True)
                         for dl, lab in ((10489.750, "BPSK400 Middle Beacon"), (10489.7975, "BPSK400 Upper Beacon"))]
    return dict(sorted(out.items(), key=lambda kv: (kv[0] != "QO-100", kv[0])))   # QO-100 first


class Ao40Chain:
    """push_iq (complex at fs) / push_audio (real audio at fs) -> frame dicts for the telemetry page."""

    def __init__(self, fs, mode, write=True, src="SDR", freq=0.0):
        self.fs, self.mode, self.src, self.freq = float(fs), mode, src, freq
        self.baud, self.manchester = MODES[mode]
        self.write = write
        self.sink = None
        self.level = 0.0
        self.warm = []                                    # complex baseband kept for the first measurements
        self.demod = None
        self.fec = ao40.FecDeframer()
        self.unc = ao40.UncodedDeframer() if self.manchester else None
        self.mix_hz = None                                # real audio: where the signal is
        self.warm_s = WARMUP_S                            # seconds kept to measure carrier and symbol rate
        self.nco = 0.0
        self.since = 0.0
        self.recent = []
        self.measured = {}

    # --- input ----------------------------------------------------------------------------------------------------
    def push_audio(self, a):
        a = np.asarray(a, np.float32)
        if self.mix_hz is None:
            self.warm_audio = np.concatenate([getattr(self, "warm_audio", np.zeros(0, np.float32)), a])
            if len(self.warm_audio) < self.fs * WARMUP_S:
                return []
            self.mix_hz = self.find_signal(self.warm_audio)
            a, self.warm_audio = self.warm_audio, None
        n = np.arange(len(a))
        w = 2 * np.pi * self.mix_hz / self.fs
        z = (a * np.exp(-1j * (self.nco + w * n))).astype(np.complex64)
        self.nco = float((self.nco + w * len(a)) % (2 * np.pi))
        if not hasattr(self, "lp"):
            self.lp = usp.lowpass(self.baud * (2 if self.manchester else 1) * 2.2, self.fs, 127).astype(np.complex64)
            self.lpz = np.zeros(len(self.lp) - 1, np.complex64)
        x = np.concatenate([self.lpz, z])
        z = np.convolve(x, self.lp, "valid").astype(np.complex64)
        self.lpz = x[-(len(self.lp) - 1):]
        return self.push_iq(z, audio=True)

    def prime_audio(self, a):
        """Whole recording known (decode a file): the carrier is searched over all of it, not only in the first
        seconds (the satellite may still be low there)."""
        self.mix_hz = self.find_signal(a)
        self.warm_s = min(WARMUP_S, 0.9 * len(a) / self.fs)      # a short file still gets decoded

    def find_signal(self, a):
        """Carrier of the BPSK signal in a real audio recording. Candidates: the strongest bands and the strongest
        lines of a^2 / 2 (BPSK squared = a line at 2 fc); the winner is the candidate whose baseband shows the
        clearest symbol-rate line (|z|^2) summed over 6 pieces spread across the recording."""
        a = np.asarray(a, np.float32)
        a = a - a.mean()
        sym = self.baud * (2 if self.manchester else 1)
        n = 1 << 16
        f = np.fft.rfftfreq(n, 1 / self.fs)
        lo, hi = 200 + sym, self.fs / 2 - sym
        nb = max(1, len(a) // n)
        blocks = a[:nb * n].reshape(nb, n) if len(a) >= n else np.pad(a, (0, n - len(a)))[None, :]
        S = (np.abs(np.fft.rfft(blocks * np.hanning(n), axis=1)) ** 2).mean(0)
        X = (np.abs(np.fft.rfft(blocks * blocks, axis=1))).mean(0)
        width = max(3, int(sym / (f[1] - f[0])))
        sm = np.convolve(S, np.ones(width) / width, "same")
        cands = []
        for spec, scale, m in ((sm, 1.0, (f > lo) & (f < hi)), (X, 0.5, (f > 2 * lo) & (f < 2 * hi))):
            v = np.where(m, spec, 0.0)
            for _ in range(5):
                k = int(np.argmax(v))
                if v[k] <= 0:
                    break
                cands.append(float(f[k] * scale))
                v[max(0, k - 4 * width):k + 4 * width] = 0.0
        L = int(self.fs * 3)
        starts = np.linspace(0, max(0, len(a) - L), 6).astype(int)
        segs = [a[s0:s0 + L] for s0 in starts if len(a[s0:s0 + L]) == L] or [np.pad(a, (0, max(0, L - len(a))))[:L]]
        fz = np.fft.fftfreq(L, 1 / self.fs)
        specs = [np.fft.fft(sg) for sg in segs]
        best, bq = (cands[0] if cands else 1500.0), -1.0
        for c in cands:
            q = 0.0
            for F in specs:
                k = int(round(c / (self.fs / L)))
                Z = np.roll(F, -k)                        # mix by c (whole bins)
                Z[np.abs(fz) > sym * 1.2] = 0
                z = np.fft.ifft(Z)
                q += bpsk.estimate_baud(z, self.fs, sym, 0.01)[1]
            if q > bq:
                best, bq = c, q
        return best

    def push_iq(self, iq, audio=False):
        iq = np.asarray(iq, np.complex64)
        if len(iq) == 0:
            return []
        self.level = float(10 * np.log10(np.mean(np.abs(iq) ** 2) + 1e-20))
        out = []
        if self.demod is None:
            self.warm.append(iq)
            if sum(len(x) for x in self.warm) < self.fs * self.warm_s:
                return []
            z = np.concatenate(self.warm)
            self.warm = []
            self.demod = bpsk.BlockDemod(self.fs, self.baud, True, self.manchester)
            sym = self.baud * (2 if self.manchester else 1)
            b, q = bpsk.estimate_baud(z, self.fs, sym, 0.01)
            if q > 3:
                self.demod.set_baud(b / (2 if self.manchester else 1))
            off, q2 = bpsk.coarse_offset(z[:int(self.fs * REFRESH_S)], self.fs, 4000 if not audio else 1500)
            self.demod.set_offset(off)
            self.measured = {"baud": round(self.demod.baud, 2), "offset_hz": round(off, 1)}
            iq = z
        for i in range(0, len(iq), int(self.fs)):
            blk = iq[i:i + int(self.fs)]
            self.recent.append(blk)
            self.since += len(blk) / self.fs
            if self.since >= REFRESH_S:                   # carrier measured again (Doppler)
                z = np.concatenate(self.recent)[-int(self.fs * REFRESH_S):]
                off, q = bpsk.coarse_offset(z, self.fs, 4000 if not audio else 1500)
                if q > 8:
                    self.demod.set_offset(off)
                    self.measured["offset_hz"] = round(off, 1)
                self.recent, self.since = [], 0.0
            out += self.push_soft(self.demod.push(blk))
        return out

    def push_soft(self, soft):
        out = []
        for b in self.fec.push(soft):
            out.append(self.frame("FEC", b["data"], fixed=b["fixed"], ok=True))
        if self.unc is not None:
            for b in self.unc.push((soft < 0).astype(np.uint8)):          # '1' = a phase change (AO-40)
                out.append(self.frame("UNCODED", b["data"], ok=b["crc_ok"]))
        return out

    def frame(self, kind, data, fixed=0, ok=True):
        fr = {"RX_UTC": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
              "AO40": {"kind": kind, "data": data, "fixed": fixed, "ok": ok, "mode": self.mode},
              "MSG": [kind], "FRAME_LEN": len(data), "RS_FIXED": fixed}
        if self.write:
            self.log(fr)
        return fr

    def log(self, fr):
        a = fr["AO40"]
        path = os.path.join(DIR, "ao40_%s.csv" % fr["RX_UTC"][:10].replace("-", ""))
        try:
            os.makedirs(DIR, exist_ok=True)
            new = not os.path.exists(path)
            with open(path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["utc", "source", "mhz", "mode", "kind", "ok", "rs_fixed", "hex"])
                w.writerow([fr["RX_UTC"], self.src, f"{self.freq:.4f}", self.mode, a["kind"], int(a["ok"]),
                            a["fixed"], a["data"].hex()])
        except OSError:
            pass


def block_name(data):
    """First character of an AO-40 / QO-100 text block = its name (A, K, L, M, N...)."""
    c = chr(data[0]) if data and 32 < data[0] < 127 else "?"
    return c


def is_text(data):
    return sum(32 <= c < 127 for c in data[:256]) > 200


FUNCUBE_SAT = {0: "FUNcube-1 (AO-73)", 1: "FUNcube EM", 2: "UKube-1 / Nayif-1", 3: "extended ID"}


def describe(data, kind):
    """(title, text lines) for the beacon view: text blocks as 8 x 64 characters, binary payloads as hex."""
    if is_text(data):
        lines = ao40.text_lines(data, 64)
        return f"{T_block(data)}", [ln for ln in lines if ln.strip()]
    title = ""
    if kind == "FEC" and len(data) == 256:                    # FUNcube: byte 0 = satellite id (2 bits) + type
        title = f"{FUNCUBE_SAT.get(data[0] >> 6, '?')} · frame type {data[0] & 0x3F}"
    hexl = [data[i:i + 32].hex(" ") for i in range(0, min(len(data), 256), 32)]
    return title, hexl


def T_block(data):
    return f"block {block_name(data)}"
