"""RX-3 self test without RF: TS -> host DVB-S2 encoder (the TX one) -> RRC 0.35 at 4 samples/symbol + noise + offset
-> cf32 -> leandvb.exe (+ ldpc_tool.exe) -> TS, compared with the TS sent.

  python rx/selftest_s2.py [--sr 333000] [--fec 3/4] [--esn0 10] [--offset 2000] [--seconds 6]
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "host"))
import dvbs2          # noqa: E402
import rx_iq          # noqa: E402
import rx_s2          # noqa: E402


def make_ts(path, kbps, seconds):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x240:rate=15:duration={seconds}", "-c:v", "libx264", "-b:v", f"{int(kbps * .6)}k",
                    "-muxrate", f"{int(kbps)}k", "-f", "mpegts", str(path)], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sr", type=int, default=333000)
    ap.add_argument("--fec", default="3/4")
    ap.add_argument("--esn0", type=float, default=10.0)
    ap.add_argument("--offset", type=float, default=2000.0)
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--fs", type=float, default=0, help="sample rate of the receiver (e.g. 2400000 = RTL), 0 = 4 x SR")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="pdx_rx3_"))
    kbps = dvbs2.ts_rate(a.sr, a.fec) / 1000
    make_ts(tmp / "in.ts", kbps * .97, a.seconds)
    ts = (tmp / "in.ts").read_bytes()
    enc = dvbs2.Encoder(a.fec, "normal", False)
    enc.push(ts)
    si, sq = [], []
    while enc.ready():
        i, q = enc.plframe(enc.bbframe())
        si.append(i); sq.append(q)
    sym = (np.concatenate(si) + 1j * np.concatenate(sq)) / np.sqrt(2)
    from fractions import Fraction
    fs = a.fs or 4 * a.sr
    ratio = Fraction(fs / a.sr).limit_denominator(50)          # e.g. 2.4 MS/s / 1500 kS = 8/5
    k = max(1, -(-8 // ratio.numerator))
    up_n, down_n = ratio.numerator * k, ratio.denominator * k   # RRC at up_n samples/symbol, then 1 sample in down_n
    up = np.zeros(len(sym) * up_n, complex)
    up[::up_n] = sym
    x = np.convolve(up, rx_iq.rrc_taps(up_n), mode="same")[::down_n]
    sps = fs / a.sr
    x /= np.sqrt(np.mean(np.abs(x) ** 2) * sps)                   # Es = 1
    rng = np.random.default_rng(7)
    n0 = 10 ** (-a.esn0 / 10)
    x = x + (rng.normal(0, 1, len(x)) + 1j * rng.normal(0, 1, len(x))) * np.sqrt(n0 / 2 / sps)
    x *= np.exp(2j * np.pi * a.offset / fs * np.arange(len(x)))
    x = (x * .3).astype(np.complex64)
    t0 = time.time()
    (tmp / "iq.cf32").write_bytes(x.tobytes())
    proc = subprocess.Popen(rx_s2.leandvb_args(a.sr, fs, "f32"), stdin=open(tmp / "iq.cf32", "rb"),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(rx_s2.BIN))
    info = rx_s2.InfoReader(proc.stderr)
    info.start()
    import threading
    out = bytearray()
    reader = threading.Thread(target=lambda: out.extend(proc.stdout.read()), daemon=True)
    reader.start()
    # the input ends but the LDPC helpers keep the last partial batch: stop when no TS arrived for 5 s
    last, size = time.time(), 0
    while proc.poll() is None and time.time() - t0 < 300:
        time.sleep(0.5)
        if len(out) != size:
            last, size = time.time(), len(out)
        elif time.time() - last > 5 and time.time() - t0 > 8:
            break
    rx_s2.stop(proc)
    reader.join(5)
    dt = time.time() - t0
    NULL_PID = bytes([0x1F, 0xFF])
    sent = {ts[k:k + 188] for k in range(0, len(ts) - 187, 188) if ts[k + 1:k + 3] != b"\x1f\xff"}
    got = [bytes(out[k:k + 188]) for k in range(0, len(out) - 187, 188)]
    real = [p for p in got if p[1:3] != NULL_PID]                # without null packets
    good = sum(1 for p in real if p in sent)
    lost = len(sent) - len(set(real) & sent)
    print(f"fs {fs / 1e6:g} MS/s ({sps:.2f} samples/symbol) SR {a.sr} FEC {a.fec} Es/N0 {a.esn0} dB offset {a.offset:g} Hz: {len(sym)} symbols, decoded in {dt:.1f} s")
    print(f"TS sent {len(sent)} data packets; received {len(got)} ({len(real)} data), identical {good}, "
          f"wrong {len(real) - good}, missing {lost} ({100 * lost / max(1, len(sent)):.1f} %: start before the lock)")
    print("last status:", info.status)
    print("leandvb log:", " | ".join(info.log[-6:]))
    return 0 if good > len(sent) * .8 and good == len(real) else 1


if __name__ == "__main__":
    sys.exit(main())
