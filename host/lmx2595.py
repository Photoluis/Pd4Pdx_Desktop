"""TI LMX2595 synthesizer (10 MHz .. 19 GHz; 15..19 GHz through the internal VCO doubler) through the USBDAALBFER
interface of albfer.com (IU1KVL, the SATSAGEN interface; Raspberry Pi Pico / Pico 2, Arduino), firmware 5.1 .. 5.4.

Protocol (read from the firmware sources usbdaalbfer5.1 / 5.4): USB CDC serial at 57600 baud, binary.
  command byte (0x80..0xFF) + ENDCMD 0xA4, then the data of the command:
    16-bit value: low byte, high byte
    32-bit value: bytes (v>>16), (v>>24), v, (v>>8)          (the firmware's own order)
  CMDVER 0x92 and CMDCHECKPICO 0xA3 are sent alone (no 0xA4).
  Answers: 0xFF = OK; an error = 0xFE (5.1) or a negative code (5.4, rcusbdaalbfer.h).
  CMDGETEXTDEVICESEL 0x94 -> device type (5 = LMX2595).
  CMDSETREFPLL 0x9E + u32 Hz           reference clock (the firmware starts with 10 MHz!)
  CMDSETFREQPLLHZ 0x98 + u32 kHz + u16 Hz
  CMDSETDBATTPLL 0x96 + u16 "dBAtt"     0 = maximum power .. 130 = minimum (OUTA_PWR 31 .. 0)
  CMDSETOUTPLL 0x97 + u8 0/1           output A off / on (R44 OUTA_PD)
  CMDSETXOCORRPLL 0x99 + u16 (Hz + 8192) correction subtracted from the phase-detector frequency
  CMDREGREAD 0xA1 + u16 register -> STARTFRAME 0x87 (or an error) + 4 bytes in the 32-bit order
  CMDDEVDISCONNECT 0x9F / CMDDEVCONNECT 0xA0 = chip power down / up
Writing a frequency never switches the output on: only CMDSETOUTPLL 1 does (RF on the output).
"""
import math
import threading
import time

BAUD = 57600
ENDCMD = 0xA4
RESPOK, RESPFAIL, STARTFRAME = 0xFF, 0xFE, 0x87
CMDVER, CMDGETEXTDEV, CMDSETFREQ, CMDSETDBATT, CMDSETOUT = 0x92, 0x94, 0x95, 0x96, 0x97
CMDSETFREQHZ, CMDSETXOCORR, CMDSETREF, CMDDISCONNECT, CMDCONNECT = 0x98, 0x99, 0x9E, 0x9F, 0xA0
CMDREGREAD, CMDREGWRITE, CMDCHECKPICO = 0xA1, 0xA2, 0xA3
DEV_LMX2595 = 5
DEVICES = {0: "none", 1: "log detector", 2: "ADF5355", 3: "ADF4351", 4: "Si5351", 5: "LMX2595", 6: "LMX2820"}
USB_VID_PICO = 0x2E8A                       # Raspberry Pi (Pico, Pico 2 with the Arduino core)

F_MIN_HZ, F_MAX_HZ = 9_766_000, 19_000_000_000      # firmware divider table; datasheet top 19 GHz (doubler)
DIVIDE = [1, 2, 4, 6, 8, 12, 16, 24, 32, 48, 64, 72, 96, 128, 192, 256, 384, 512, 768]
# output divider chosen by the firmware for an output frequency (Hz): (lowest, index into DIVIDE)
DIV_TABLE = [(7_500_000_000, 0), (3_750_000_000, 1), (1_875_000_000, 2), (1_250_000_000, 3), (950_000_000, 4),
             (625_000_000, 5), (470_000_000, 6), (320_000_000, 7), (235_000_000, 8), (160_000_000, 9),
             (120_000_000, 10), (105_000_000, 11), (80_000_000, 12), (59_000_000, 13), (40_000_000, 14),
             (29_500_000, 15), (20_000_000, 16), (14_700_000, 17), (9_766_000, 18)]


# ----------------------------------------------------------------------------------- what the firmware programs
def pfd_hz(ref_hz, version=51):
    """Phase-detector frequency: the reference, doubled (OSC_2X) below 100 MHz (5.1) or 130 MHz (5.4)."""
    threshold = 130_000_000 if version >= 54 else 100_000_000
    return ref_hz * 2 if ref_hz < threshold else ref_hz


def synth(freq_hz, ref_hz, xo_corr_hz=0, version=51):
    """Exactly what the firmware programs for freq_hz: N + NUM/DEN with DEN = 10^6 reduced, output divider, VCO
    doubler. Returns a dict with the real output frequency (Hz, float), its error, the VCO and the frequency step."""
    f = int(freq_hz)
    if not F_MIN_HZ <= f <= F_MAX_HZ:
        raise ValueError(f"LMX2595: {f / 1e6:.6f} MHz outside {F_MIN_HZ / 1e6:g}..{F_MAX_HZ / 1e9:g} GHz")
    dub = f > 15_000_000_000
    if dub:
        f //= 2                                             # integer division, as the firmware (long long)
    idx = next(i for low, i in DIV_TABLE if f >= low)
    div = DIVIDE[idx]
    vco = f * div
    pfd = pfd_hz(ref_hz, version) - xo_corr_hz
    n = vco / pfd
    n_int = int(n)
    num = int(round((n - n_int) * 1_000_000))
    den = 1_000_000
    g = math.gcd(num, den) or den
    num, den = num // g, den // g
    vco_real = pfd * (n_int + num / den)
    out = vco_real / div * (2 if dub else 1)
    step = pfd / 1_000_000 / div * (2 if dub else 1)
    return {"out_hz": out, "error_hz": out - freq_hz, "vco_hz": vco_real, "divider": div, "doubler": dub,
            "n": n_int, "num": num, "den": den, "pfd_hz": pfd, "step_hz": step}


# OUTA_PWR 0..31 <-> the firmware's dBAtt (0..130): pwr = 130 - dBAtt, then 0..40 /10, 40..100 (x-40)/5+4,
# 100..130 (x-100)/2+16. Output power is not linear in OUTA_PWR (datasheet: about +7 dBm at 31 below 10 GHz,
# less at higher frequency; levels above ~50 are not more power).
def dbatt_for_level(level):
    level = max(0, min(31, int(level)))
    if level <= 4:
        return 130 - 10 * level
    if level <= 16:
        return 90 - 5 * (level - 4)
    return 30 - 2 * (level - 16)


def level_for_dbatt(dbatt):
    pwr = 130 - int(dbatt)
    if pwr <= 40:
        return pwr // 10
    if pwr <= 100:
        return (pwr - 40) // 5 + 4
    return (pwr - 100) // 2 + 16


def u16(v):
    v = int(v) & 0xFFFF
    return bytes([v & 0xFF, v >> 8])


def u32(v):
    v = int(v) & 0xFFFFFFFF
    return bytes([(v >> 16) & 0xFF, (v >> 24) & 0xFF, v & 0xFF, (v >> 8) & 0xFF])


def from_u32(b):
    return b[0] << 16 | b[1] << 24 | b[2] | b[3] << 8


def find_ports():
    """Serial ports of Raspberry Pi Pico boards (VID 2E8A): candidates for the USBDAALBFER interface."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [p.device for p in list_ports.comports() if p.vid == USB_VID_PICO]


class LmxError(IOError):
    pass


class Usbdaalbfer:
    """One USBDAALBFER interface with an LMX2595. All calls are serialised (lock); every call answers or raises."""

    def __init__(self, port, serial_factory=None, timeout=1.0):
        if serial_factory is None:
            import serial
            serial_factory = serial.Serial
        self.port = port
        self.ser = serial_factory(port, BAUD, timeout=timeout)     # never 1200 baud: that reboots a Pico
        self.lock = threading.Lock()
        time.sleep(0.05)
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass
        self.version = self.device = None
        self.ref_hz = None
        self.xo_corr_hz = 0
        self.freq_hz = None
        self.output = None

    # -- low level
    def _xfer(self, data, answer):
        with self.lock:
            try:
                self.ser.reset_input_buffer()
            except Exception:
                pass
            self.ser.write(bytes(data))
            out = self.ser.read(answer) if answer else b""
        if len(out) < answer:
            raise LmxError(f"USBDAALBFER {self.port}: no answer ({len(out)}/{answer} bytes)")
        return out

    def _cmd(self, cmd, payload=b"", what="command"):
        r = self._xfer(bytes([cmd, ENDCMD]) + payload, 1)[0]
        if r != RESPOK:
            raise LmxError(f"LMX2595 {what}: error 0x{r:02X}" + (" (PLL not locked?)" if cmd in (CMDSETFREQ, CMDSETFREQHZ) else ""))

    # -- identification
    def identify(self):
        """Version (51 = 5.1) and device type; raises if this is not a USBDAALBFER."""
        v = self._xfer([CMDVER], 4)
        if v[:3] != b"UAF":
            raise LmxError(f"{self.port}: not a USBDAALBFER interface (answer {v.hex(' ')})")
        self.version = v[3]
        self.device = self._xfer([CMDGETEXTDEV, ENDCMD], 1)[0]
        return self.version, self.device

    def is_lmx2595(self):
        if self.device is None:
            self.identify()
        return self.device == DEV_LMX2595

    def read_reg(self, reg):
        """LMX2595 register (0..112) read back from the chip (MUXOUT), or a firmware value (0x0100 kHz, 0x0101 Hz,
        0x0105 autostart). Returns (ok, value): ok False = the chip differs from the firmware's copy."""
        b = self._xfer(bytes([CMDREGREAD, ENDCMD]) + u16(reg), 5)
        return b[0] == STARTFRAME, from_u32(b[1:])

    def output_enabled(self):
        """True when output A is powered (R44 bit 6 OUTA_PD = 0), read from the chip."""
        _ok, r44 = self.read_reg(44)
        return not (r44 >> 6) & 1

    # -- settings (none of them switches the output on)
    def set_reference(self, ref_hz):
        self._cmd(CMDSETREF, u32(int(ref_hz)), "reference")
        self.ref_hz = int(ref_hz)

    def set_xo_correction(self, hz):
        hz = int(hz)
        if not -8192 <= hz <= 8191:
            raise ValueError("XO correction -8192..8191 Hz")
        self._cmd(CMDSETXOCORR, u16(hz + 8192), "XO correction")
        self.xo_corr_hz = hz

    def set_frequency(self, freq_hz):
        f = int(round(freq_hz))
        synth(f, self.ref_hz or 10_000_000, self.xo_corr_hz, self.version or 51)     # range check
        self._cmd(CMDSETFREQHZ, u32(f // 1000) + u16(f % 1000), "frequency")
        self.freq_hz = f

    def set_level(self, level):
        """Output power step 0..31 (OUTA_PWR)."""
        self._cmd(CMDSETDBATT, u16(dbatt_for_level(level)), "power")

    # -- RF output: the only call that puts RF on the connector
    def set_output(self, on):
        self._cmd(CMDSETOUT, bytes([1 if on else 0]), "output")
        self.output = bool(on)

    def power_down(self, down=True):
        self._cmd(CMDDISCONNECT if down else CMDCONNECT, b"", "power")

    def close(self, output_off=True):
        try:
            if output_off and self.output:
                self.set_output(False)
        except Exception:
            pass
        try:
            self.ser.close()
        except Exception:
            pass


def probe(port, serial_factory=None):
    """(version, device) of a port, or None. Read-only."""
    try:
        d = Usbdaalbfer(port, serial_factory, timeout=0.5)
    except Exception:
        return None
    try:
        return d.identify()
    except Exception:
        return None
    finally:
        d.close(output_off=False)


# ----------------------------------------------------------------------------------- transverter arithmetic
SIDES = {"sum": "RF = IF + LO", "lo_minus_if": "RF = LO − IF", "if_minus_lo": "RF = IF − LO"}


def rf_from_if(if_hz, lo_hz, side):
    return {"sum": if_hz + lo_hz, "lo_minus_if": lo_hz - if_hz, "if_minus_lo": if_hz - lo_hz}[side]


def if_from_rf(rf_hz, lo_hz, side):
    """IF the board must transmit for an RF, LO and side (LO − IF inverts the spectrum: fine for DVB-S2 QPSK only
    if the receiver accepts the inversion; leandvb and the Pd4Pdx do not invert)."""
    return {"sum": rf_hz - lo_hz, "lo_minus_if": lo_hz - rf_hz, "if_minus_lo": rf_hz + lo_hz}[side]


# The user's mixer: RF and LO ports from 4 to 12 GHz (22/12/2026); IF from the Pluto or the ESP32 boards.
MIXER_RF_HZ = (4_000_000_000, 12_000_000_000)
MIXER_LO_HZ = (4_000_000_000, 12_000_000_000)


def mixer_check(rf_hz, lo_hz, if_hz, rf_lim=MIXER_RF_HZ, lo_lim=MIXER_LO_HZ):
    """Problems of a mixer plan (empty list = fine): RF/LO outside the mixer ports, LO outside the LMX2595,
    IF not positive; plus the image frequency the filter after the mixer must reject."""
    problems = []
    if not rf_lim[0] <= rf_hz <= rf_lim[1]:
        problems.append(f"RF {rf_hz / 1e6:.3f} MHz outside the mixer RF port {rf_lim[0] / 1e9:g}-{rf_lim[1] / 1e9:g} GHz")
    if not lo_lim[0] <= lo_hz <= lo_lim[1]:
        problems.append(f"LO {lo_hz / 1e6:.3f} MHz outside the mixer LO port {lo_lim[0] / 1e9:g}-{lo_lim[1] / 1e9:g} GHz")
    if not 10e6 <= lo_hz <= 19e9:
        problems.append("LO outside the LMX2595 (10 MHz-19 GHz)")
    if if_hz <= 0:
        problems.append("IF must be positive")
    return problems


def mixer_plans(rf_hz, if_choices_hz, rf_lim=MIXER_RF_HZ, lo_lim=MIXER_LO_HZ):
    """For an RF, every IF of the list on both sides: [{if, lo, side, inverted, image}] that fit the mixer,
    best first (no spectrum inversion, then image farthest from the RF)."""
    out = []
    for if_hz in if_choices_hz:
        for side in ("sum", "lo_minus_if"):
            lo = rf_hz - if_hz if side == "sum" else rf_hz + if_hz
            if mixer_check(rf_hz, lo, if_hz, rf_lim, lo_lim):
                continue
            image = lo - if_hz if side == "sum" else lo + if_hz
            out.append({"if": if_hz, "lo": lo, "side": side, "inverted": side == "lo_minus_if", "image": image})
    return sorted(out, key=lambda p: (p["inverted"], -abs(p["image"] - rf_hz)))


# ----------------------------------------------------------------------------------- emulator (tests, no hardware)
class FakeSerial:
    """The firmware 5.1 state machine, enough for the tests: version, device, reference, frequency, power, output,
    register read of R44 and of the saved frequency."""

    def __init__(self, port=None, baud=BAUD, timeout=1.0, version=51, device=DEV_LMX2595, fail_freq=False):
        self.version, self.device, self.fail_freq = version, device, fail_freq
        self.inbuf = bytearray()
        self.out = bytearray()
        self.ref_hz, self.fkhz, self.fhz, self.dbatt, self.outa, self.xo = 10_000_000, 0, 0, 0, 0, 0
        self.powered_down = True                  # as SATSAGEN leaves it (R0 POWERDOWN = 1): the PLL cannot lock
        self.log = []
        self.closed = False

    def reset_input_buffer(self):
        self.out.clear()

    def close(self):
        self.closed = True

    def read(self, n):
        b, self.out[:] = bytes(self.out[:n]), self.out[n:]
        return b

    def write(self, data):
        self.inbuf += data
        self._run()

    def _run(self):
        b = self.inbuf
        while b:
            c = b[0]
            if c in (CMDVER, CMDCHECKPICO):
                del b[0]
                self.out += b"UAF" + bytes([self.version]) if c == CMDVER else b"\x20\x40"
                continue
            if len(b) < 2 or b[1] != ENDCMD:
                return
            need = {CMDGETEXTDEV: 0, CMDSETREF: 4, CMDSETFREQHZ: 6, CMDSETFREQ: 4, CMDSETDBATT: 2, CMDSETOUT: 1,
                    CMDSETXOCORR: 2, CMDREGREAD: 2, CMDDISCONNECT: 0, CMDCONNECT: 0}.get(c, 0)
            if len(b) < 2 + need:
                return
            d = bytes(b[2:2 + need])
            del b[:2 + need]
            self.log.append((c, d))
            if c == CMDGETEXTDEV:
                self.out.append(self.device)
            elif c == CMDSETREF:
                self.ref_hz = from_u32(d)
                self.out.append(RESPOK)
            elif c == CMDSETFREQHZ:
                self.fkhz, self.fhz = from_u32(d[:4]), d[4] | d[5] << 8
                self.out.append(RESPFAIL if self.fail_freq or self.powered_down else RESPOK)
            elif c == CMDSETDBATT:
                self.dbatt = d[0] | d[1] << 8
                self.out.append(RESPOK)
            elif c == CMDSETOUT:
                self.outa = d[0]
                self.out.append(RESPOK)
            elif c == CMDSETXOCORR:
                self.xo = (d[0] | d[1] << 8) - 8192
                self.out.append(RESPOK)
            elif c == CMDREGREAD:
                reg = d[0] | d[1] << 8
                val = {0: 0x2410 | int(self.powered_down), 44: (level_for_dbatt(self.dbatt) << 8) | 0x80 | ((0 if self.outa else 1) << 6) | 0x23,
                       0x100: self.fkhz, 0x101: self.fhz}.get(reg, 0)
                self.out += bytes([STARTFRAME]) + u32(val)
            elif c in (CMDDISCONNECT, CMDCONNECT):
                self.powered_down = c == CMDDISCONNECT
                self.out.append(RESPOK)
            else:
                self.out.append(RESPOK)
