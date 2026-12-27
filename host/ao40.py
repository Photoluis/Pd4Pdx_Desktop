"""AO-40 telemetry formats (v0.42.0): the FEC block of Phil Karn KA9Q (AO-40, QO-100 PSK beacon, FUNcube) and the
uncoded 512-byte block of AO-40 / QO-100. Written from the published descriptions (ka9q.net/papers/ao40tlm.html,
G3RUH 'AO-40 FEC'); the Reed-Solomon, scrambler, convolutional code and Viterbi are those of usp.py (same
parameters: CCSDS RS(255,223) in conventional basis, PN x^8+x^7+x^5+x^3+1, K=7 171/133 with G2 inverted).

FEC block: 256 bytes -> two interleaved RS(160,128) codewords (even bytes -> 1, odd -> 2) -> 320 bytes scrambled
-> convolutional code + 6 zero tail bits = 5132 symbols -> written by rows (from row 1) into 80 x 65, row 0 = the
65-bit sync vector, read by columns: 5200 symbols. Sync bit j is at symbol 80*j. No Qt."""
import numpy as np

import usp

ROWS, COLS = 80, 65
NSYM = ROWS * COLS                                   # 5200
NCODED = (320 * 8 + 6) * 2                           # 5132
SYNC = np.array([int(c) for c in "11111110000111011110010110010010000001000100110001011101011011000"], np.uint8)
SYNC_BIPOLAR = 2.0 * SYNC - 1.0
SYNC_POS = np.arange(COLS) * ROWS                    # where the sync bits are in the 5200 symbols
_INFO = np.setdiff1d(np.arange(NSYM), SYNC_POS)      # data positions, in column order


def _order():
    """Transmitted position of coded symbol k: written by rows from row 1, read by columns."""
    pos = np.empty(NCODED, np.int64)
    for k in range(NCODED):
        r, c = 1 + k // COLS, k % COLS
        pos[k] = c * ROWS + r
    return pos


ORDER = _order()

PN320 = np.frombuffer(bytes(usp._pn(320)), np.uint8)


def lfsr_sync():
    """The sync vector from its generator (x^7 + x^3 + 1, all ones): a check of the table above."""
    sr, out = 0x7F, []
    for _ in range(COLS):
        out.append(sr & 1)
        fb = (sr ^ (sr >> 3)) & 1
        sr = (sr >> 1) | (fb << 6)
    return np.array(out, np.uint8)


def encode(data):
    """256 bytes -> 5200 symbols (0/1). Test and TX use."""
    data = bytes(data)
    assert len(data) == 256
    rs = bytearray(320)
    rs[:256] = data
    for k in (0, 1):
        par = usp.rs_encode(data[k::2])
        rs[256 + k::2] = par
    sc = np.frombuffer(bytes(rs), np.uint8) ^ PN320
    bits = np.unpackbits(sc)
    coded = usp.conv_encode(np.concatenate([bits, np.zeros(6, np.uint8)]))
    out = np.zeros(NSYM, np.uint8)
    out[SYNC_POS] = SYNC
    out[ORDER] = coded
    return out


def decode(soft):
    """5200 soft symbols (positive = 1), aligned on the block -> (256 bytes, n RS corrections) or (None, -1)."""
    soft = np.asarray(soft, np.float32)
    coded = soft[ORDER]
    bits = usp.viterbi(coded)[:2560]
    sc = np.packbits(bits) ^ PN320
    data, fixed = bytearray(256), 0
    for k in (0, 1):
        cw = bytes(sc[k:256:2]) + bytes(sc[256 + k::2])
        out, n = usp.rs_decode(cw)
        if out is None:
            return None, -1
        data[k::2] = out[:128]
        fixed += n
    return bytes(data), fixed


class FecDeframer:
    """Stream of soft symbols -> decoded blocks. Looks for the 65 sync bits (stride 80, both polarities)."""
    MAX_ERR = 14                                      # sync bits allowed wrong (of 65)

    def __init__(self):
        self.buf = np.zeros(0, np.float32)
        self.base = 0                                 # symbol count of buf[0]
        self.n_bad = 0

    def push(self, soft):
        self.buf = np.concatenate([self.buf, np.asarray(soft, np.float32)])
        out = []
        while len(self.buf) >= NSYM:
            hard = np.where(self.buf > 0, 1.0, -1.0)
            n = len(self.buf) - NSYM + 1
            # correlation with the sync at stride 80 for every start (vectorised over starts)
            idx = np.arange(n)[:, None] + SYNC_POS[None, :]
            if n * COLS > 4_000_000:
                n = 4_000_000 // COLS
                idx = idx[:n]
            corr = hard[idx] @ SYNC_BIPOLAR
            good = np.nonzero((COLS - np.abs(corr)) / 2 <= self.MAX_ERR)[0]
            if len(good):                                 # the FIRST block in the window (not the strongest:
                first = int(good[0])                     # with two blocks buffered the first was skipped)
                best = first + int(np.argmax(np.abs(corr[first:first + 40])))
            else:
                best = int(np.argmax(np.abs(corr)))
            err = (COLS - abs(corr[best])) / 2
            if err > self.MAX_ERR:
                drop = max(1, n - 1)                 # no sync in this window: keep the last block length
                self.buf = self.buf[drop:]
                self.base += drop
                break
            pol = 1.0 if corr[best] > 0 else -1.0
            blk = self.buf[best:best + NSYM] * pol
            data, fixed = decode(blk)
            if data is None:
                self.n_bad += 1
            else:
                out.append({"data": data, "fixed": fixed, "sync_err": int(err), "inverted": pol < 0,
                            "pos": self.base + best})
            cut = best + (NSYM if data is not None else 1)
            self.buf = self.buf[cut:]
            self.base += cut
        return out


# --- uncoded AO-40 / QO-100 block -----------------------------------------------------------------------------------
UNCODED_SYNC = 0x3915ED30                            # MSB first (CasualArclamp/QO100-Beacon p3beacon.rs)
UNCODED_LEN = 512


def crc16_ccitt(data, init=0xFFFF):
    crc = init
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def encode_uncoded(data):
    """512 bytes -> bits: 32-bit sync + data + CRC16 (big endian). Test use."""
    data = bytes(data)
    assert len(data) == UNCODED_LEN
    c = crc16_ccitt(data)
    raw = UNCODED_SYNC.to_bytes(4, "big") + data + bytes([c >> 8, c & 0xFF])
    return np.unpackbits(np.frombuffer(raw, np.uint8))


class UncodedDeframer:
    """Hard bits -> 512-byte blocks after the 32-bit sync (up to 2 bit errors, both polarities); crc_ok tells if
    the CRC16-CCITT agrees (the CRC is reported, the block is kept anyway: the text is readable with a few errors)."""
    NBITS = (4 + UNCODED_LEN + 2) * 8

    def __init__(self):
        self.bits = np.zeros(0, np.uint8)
        self.sync = np.unpackbits(np.frombuffer(UNCODED_SYNC.to_bytes(4, "big"), np.uint8)).astype(np.int8)

    def push(self, bits):
        self.bits = np.concatenate([self.bits, np.asarray(bits, np.uint8)])
        out = []
        while len(self.bits) >= self.NBITS:
            b = self.bits.astype(np.int8) * 2 - 1
            n = len(self.bits) - self.NBITS + 1
            win = np.lib.stride_tricks.sliding_window_view(b[:n + 31], 32)
            corr = win @ (self.sync * 2 - 1)
            k = int(np.argmax(np.abs(corr)))
            if abs(corr[k]) < 32 - 4:
                self.bits = self.bits[n:]
                break
            blk = self.bits[k:k + self.NBITS]
            if corr[k] < 0:
                blk = 1 - blk
            raw = np.packbits(blk).tobytes()
            data = raw[4:4 + UNCODED_LEN]
            crc = int.from_bytes(raw[4 + UNCODED_LEN:], "big")
            out.append({"data": data, "crc_ok": crc == crc16_ccitt(data), "inverted": bool(corr[k] < 0)})
            self.bits = self.bits[k + self.NBITS:]
        return out


def text_lines(data, width=64):
    """The beacon text: 8 lines of 64 characters (non printable as '.')."""
    s = "".join(chr(c) if 32 <= c < 127 else "." for c in data)
    return [s[i:i + width] for i in range(0, len(s), width)]
