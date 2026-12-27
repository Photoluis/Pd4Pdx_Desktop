"""UmKA-1 (RS40S, NORAD 57172) telemetry: AX.25 frames carrying SPUTNIX USP messages (v0.37.0).
Same reader as the Pd4Pdx EXP on the Raspberry (pd4pdx_exp_umka.py v0122), own code; the field table of the EPS
follows the GPL-3 decoder of DancerVlt69 (github.com/DancerVlt69/UmKA-1_Telemetry_Decoder, 2023).
Frames come from usp.Deframer (our GMSK 9600 demodulator) or from SatNOGS files. Receive only."""
import csv
import datetime
import os
import re

BASE = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Pd4Pdx_Desktop", "umka")
CSVF = os.environ.get("PD4PDX_UMKA_CSV", os.path.join(BASE, "umka_tlm.csv"))
IMGDIR = os.environ.get("PD4PDX_UMKA_IMG", os.path.join(BASE, "img"))
NORAD = 57172
DOWNLINKS_MHZ = (437.625, 437.310)          # SatNOGS DB: GMSK 9k6 USP TLM, GFSK 9k6

A_BEACON, A_EPS = 0x00024246, 0x0004DE21
A_FILE_HDR, A_FILE_BLK, A_FILE_SIZE, A_CONSOLE = 0x000F0C20, 0x000F0C24, 0x000F0C2B, 0x000FFFF1

EPS_FLAGS = (  # (bit, chiave, testo 0, testo 1): bit 0 = bit alto del primo byte dei 4 dei flag
    (0, "BAT_CRITICA", "NO", "SI"), (1, "BAT_MINIMA", "NO", "SI"), (2, "RISC2_MANUALE", "NO", "SI"),
    (3, "RISC1_MANUALE", "NO", "SI"), (4, "RISC2", "OFF", "ON"), (5, "RISC1", "OFF", "ON"),
    (6, "TEMP_SOPRA_MAX", "NO", "SI"), (7, "TEMP_BASSA", "NO", "SI"),
    (8, "CH4", "OFF", "ON"), (9, "CH3", "OFF", "ON"), (10, "CH2", "OFF", "ON"), (11, "CH1", "OFF", "ON"),
    (12, "CH4_SOVRACORR", "NO", "SI"), (13, "CH3_SOVRACORR", "NO", "SI"), (14, "CH2_SOVRACORR", "NO", "SI"),
    (15, "CH1_SOVRACORR", "NO", "SI"), (24, "CARICATORE", "NO", "SI"))


def u16(b, i):
    return int.from_bytes(b[i:i + 2], "little")


def s16(b, i):
    return int.from_bytes(b[i:i + 2], "little", signed=True)


def u32(b, i):
    return int.from_bytes(b[i:i + 4], "little")


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def utc(ts):
    try:
        return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return "-"


def ax25_call(b):
    return "".join(chr(c >> 1) for c in b[:6]).strip() + ("-%d" % ((b[6] >> 1) & 15) if (b[6] >> 1) & 15 else "")


def usp_messages(payload):
    """[(indirizzo, dati)] dei messaggi USP; l'ultimo elemento None se avanza un pezzo non valido"""
    out, i = [], 0
    while i + 8 <= len(payload):
        ln = u16(payload, i + 6)
        if payload[i + 4:i + 6] != b"\x01\x00" or i + 8 + ln > len(payload):
            out.append((None, payload[i:]))
            return out
        out.append((u32(payload, i), payload[i + 8:i + 8 + ln]))
        i += 8 + ln
    return out


def dec_beacon(d):
    if len(d) < 25:
        return {}
    return {"OBC_TIME": utc(u32(d, 8)), "OBC_TS": u32(d, 8), "UPTIME_S": u32(d, 12), "BAUD": u32(d, 16),
            "OBC_TEMP_C": s16(d, 20), "BEACON_VBAT_V": "%.3f" % (u16(d, 22) / 1000.0),
            "BEACON_RAW": d[0:8].hex()}


def dec_eps(d):
    if len(d) < 44:
        return {}
    r = {"SB1_V": "%.3f" % (u16(d, 0) / 1000.0), "SB2_V": "%.3f" % (u16(d, 2) / 1000.0),
         "SB3_V": "%.3f" % (u16(d, 4) / 1000.0), "SB1_MA": u16(d, 6), "SB2_MA": u16(d, 8), "SB3_MA": u16(d, 10),
         "BAT_MA": s16(d, 12), "CH1_MA": u16(d, 14), "CH2_MA": u16(d, 16), "CH3_MA": u16(d, 18),
         "CH4_MA": u16(d, 20), "T_BAT1_RAW": s16(d, 22), "T_BAT2_RAW": s16(d, 24), "T_BAT3_RAW": s16(d, 26),
         "T_BAT4_RAW": s16(d, 28), "BAT_V": "%.3f" % (s16(d, 34) / 1000.0), "TLM_CNT": u32(d, 36),
         "PS_TIME": utc(u32(d, 40))}
    if len(d) > 44:
        r["PS_RESETS"] = d[44]
    bits = int.from_bytes(d[30:34], "big")
    for bit, key, t0, t1 in EPS_FLAGS:
        r["F_" + key] = t1 if bits >> (31 - bit) & 1 else t0
    r["FLAGS_HEX"] = d[30:34].hex()
    r["SUN"] = "SOLE" if max(u16(d, 0), u16(d, 2), u16(d, 4)) > 1000 else "OMBRA"
    return r


class Files:
    """ricomposizione dei file (foto) dai blocchi 0x000F0C24: un file nuovo a ogni messaggio d'inizio (nome);
    i blocchi prima del primo inizio vanno in "umka_senza_nome_N". Trame in ordine di ricezione."""

    def __init__(self):
        self.name, self.size, self.blk = {}, {}, {}
        self.cur, self.anon = None, 0

    def header(self, d):
        m = re.search(rb"/[\x20-\x7e]+", d)
        self.cur = m.group(0).decode("ascii", "replace") if m else "umka_senza_nome_%d" % self.anon
        self.blk.setdefault(self.cur, {})
        self.name[self.cur] = self.cur

    def _key(self):
        if self.cur is None:
            self.anon += 1
            self.cur = "umka_senza_nome_%d" % self.anon
        return self.cur

    def size_msg(self, d):
        if len(d) >= 4:
            self.size[self._key()] = u32(d, 0)

    def block(self, d):
        if len(d) < 6:
            return
        self.blk.setdefault(self._key(), {})[u32(d, 1)] = d[5:]

    def save(self, outdir):
        res = []
        for fid, blocks in self.blk.items():
            if not blocks:
                continue
            size = self.size.get(fid) or max(o + len(b) for o, b in blocks.items())
            buf = bytearray(size)
            got = 0
            for o, b in blocks.items():
                if o < size:
                    buf[o:o + len(b)] = b[:size - o]
                    got += min(len(b), size - o)
            base = os.path.basename(self.name.get(fid, fid))
            if "." not in base:
                base += ".jpg"
            base = re.sub(r"[^A-Za-z0-9_.-]", "_", base) or "umka_file.jpg"
            os.makedirs(outdir, exist_ok=True)
            path = os.path.join(outdir, base)
            with open(path + ".tmp", "wb") as f:
                f.write(bytes(buf))
            os.replace(path + ".tmp", path)
            res.append((path, got, size, len(blocks), buf[:2] == b"\xff\xd8"))
        return res


def decode_frame(b, files=None):
    """dict della trama (FRAME_*, campi dei messaggi) o None se non e' di UmKA-1"""
    if len(b) < 16 or b[14] != 0x00 or b[15] != 0xF0:
        return None
    src = ax25_call(b[7:14])
    if not src.startswith("RS40S"):
        return None
    r = {"FRAME_DEST": ax25_call(b[0:7]), "FRAME_SRC": src, "FRAME_LEN": len(b), "MSG": []}
    for addr, d in usp_messages(b[16:]):
        if addr is None:
            r["MSG"].append("RESTO %d" % len(d))
        elif addr == A_BEACON:
            r["MSG"].append("BEACON")
            r.update(dec_beacon(d))
        elif addr == A_EPS:
            r["MSG"].append("EPS")
            r.update(dec_eps(d))
        elif addr == A_CONSOLE:
            r["MSG"].append("CONSOLE")
            r["CONSOLE"] = r.get("CONSOLE", "") + d.decode("ascii", "replace")
        elif addr in (A_FILE_HDR, A_FILE_BLK, A_FILE_SIZE):
            r["MSG"].append({A_FILE_HDR: "FILE_INIZIO", A_FILE_BLK: "FILE_BLOCCO", A_FILE_SIZE: "FILE_DIM"}[addr])
            if files is not None:
                if addr == A_FILE_HDR:
                    files.header(d)
                elif addr == A_FILE_BLK:
                    files.block(d)
                else:
                    files.size_msg(d)
        else:
            r["MSG"].append("0x%08X:%d" % (addr, len(d)))
    return r


def kiss_frames(data):
    """trame da un flusso KISS (FEND C0, FESC DB); solo comando 0 (dati)"""
    out = []
    for part in data.split(b"\xc0"):
        if len(part) < 2 or part[0] & 0x0F != 0:
            continue
        out.append(part[1:].replace(b"\xdb\xdc", b"\xc0").replace(b"\xdb\xdd", b"\xdb"))
    return out


def read_input(arg):
    """trame da un file (binario, KISS o righe esadecimali) o da una stringa esadecimale"""
    if os.path.isfile(arg):
        data = open(arg, "rb").read()
        if data[:1] == b"\xc0":
            return kiss_frames(data)
        txt = data.decode("ascii", "replace") if all(c in b"0123456789abcdefABCDEF \r\n\t" for c in data) else None
        if txt:
            return [bytes.fromhex(l) for l in txt.split() if len(l) % 2 == 0 and l]
        return [data]
    h = re.sub(r"[^0-9A-Fa-f]", "", arg)
    return [bytes.fromhex(h)] if h and len(h) % 2 == 0 else []


CSV_KEYS = ("RX_UTC", "SRC", "OBC_TIME", "UPTIME_S", "OBC_TEMP_C", "BAT_V", "BAT_MA", "SB1_V", "SB2_V", "SB3_V",
            "SB1_MA", "SB2_MA", "SB3_MA", "CH1_MA", "CH2_MA", "CH3_MA", "CH4_MA", "T_BAT1_RAW", "T_BAT2_RAW",
            "T_BAT3_RAW", "T_BAT4_RAW", "TLM_CNT", "PS_RESETS", "FLAGS_HEX", "SUN")


class Sink:
    """stato (ultimi valori), registro CSV e foto"""

    def __init__(self, src, write=True):
        self.src, self.write, self.files = src, write, Files()
        self.last, self.n, self.n_tlm, self.console = {}, 0, 0, []

    def add(self, frame, rx_utc=None):
        r = decode_frame(frame, self.files)
        if r is None:
            return None
        self.n += 1
        r["RX_UTC"] = rx_utc or now_utc()
        r["SRC"] = self.src
        if "CONSOLE" in r:
            self.console.append(r["CONSOLE"].strip())
        if "BAT_V" in r or "OBC_TIME" in r:
            self.n_tlm += 1
            if int(r.get("OBC_TS", 0)) >= int(self.last.get("OBC_TS", 0)):   # la piu' recente per l'orologio di bordo
                self.last.update({k: v for k, v in r.items() if k != "MSG"})
            if self.write and "BAT_V" in r:
                new = not os.path.exists(CSVF)
                os.makedirs(os.path.dirname(CSVF), exist_ok=True)
                with open(CSVF, "a", newline="") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(CSV_KEYS)
                    w.writerow([r.get(k, "") for k in CSV_KEYS])
        return r

    def finish(self):
        imgs = self.files.save(IMGDIR) if (self.write and self.files.blk) else []
        st = dict(self.last)
        st.update({"FRAMES": self.n, "TLM_FRAMES": self.n_tlm, "SRC": self.src,
                   "UPDATED": now_utc()})
        if self.console:
            st["CONSOLE_LAST"] = self.console[-1][:60]
        for i, (p, got, size, nb, jpg) in enumerate(imgs[:4]):
            st["IMG%d" % (i + 1)] = "%s|%d|%d|%d" % (p, got, size, 1 if jpg else 0)
        st["IMG_N"] = len(imgs)
        return st, imgs


