"""Block diagram of the station (v0.79.0): which apparatus is connected to which, from the SDR to the antenna.

A profile: {"v", "name", "setup", "blocks", "cables"}. A block: {"id", "type", "name", "x", "y", "p", "ctl", "note", "extra"}:
p = its numbers (SPECS below), ctl = the output of STATION CONTROL that drives it, extra = rows written freely by the user.
A cable: {"a": [id, port], "b": [id, port], "loss"} (dB). What this version does not know is kept in the file.

walk() follows the power from the transmitter to the antenna and from the antenna to the receiver through cables, relays and
amplifiers; check() tells what would break or not work. The numbers are an estimate from the data of the blocks, not a
measurement. Sensors: volts -> dBm, degrees, amperes..., straight line or calibration points. No Qt here; in station.json."""
import copy
import json
import math

VERSION = 1
MAX_BLOCKS, MAX_CABLES, MAX_PROFILES = 60, 120, 60
NUM, TXT, YES, PICK = "num", "txt", "yes", "pick"
ACTIVE_IN = ("tx", "rx", "always", "never")
INF = float("inf")


def n(key, label, unit="", default=0.0, low=-1e6, high=1e6):
    return dict(key=key, label=label, kind=NUM, unit=unit, default=default, low=low, high=high)


def pick(key, label, options, default=None):
    return dict(key=key, label=label, kind=PICK, options=tuple(options), default=default if default is not None else options[0])


def yes(key, label, default=False):
    return dict(key=key, label=label, kind=YES, default=default)


_BAND = [n("f_low", "Lowest frequency", "MHz", 0.0, 0), n("f_high", "Highest frequency", "MHz", 0.0, 0)]     # 0, 0 = any
_IN = n("max_in", "Highest input power (99 = not known)", "dBm", 99.0, -60, 99)                                              # 99 = not known
_LO = [n("lo", "LO", "MHz", 0.0, 0), n("if_low", "Lowest IF", "MHz", 0.0, 0), n("if_high", "Highest IF", "MHz", 0.0, 0)]
_TX = [n("gain_tx", "TX gain", "dB", 0.0), n("max_out", "Highest TX output (99 = not known)", "dBm", 99.0, -60, 99)]
_RX = [n("gain_rx", "RX gain", "dB", 0.0), n("nf", "Noise figure", "dB", 0.0, 0, 60)]

_SWR = n("swr", "Its SWR (0 = not known)", "", 0.0, 0, 100)
# Plug-in elements of the Bird 43 line wattmeter: letter = band, number = full scale in W (table of its standard elements)
BIRD_BANDS = {"H": (2, 30), "A": (25, 60), "B": (50, 125), "C": (100, 250), "D": (200, 500), "E": (400, 1000)}
BIRD = {f"{w}{k} · {a}–{b} MHz · {w} W": (w, a, b) for k, (a, b) in BIRD_BANDS.items()
        for w in ((50, 100, 250, 500, 1000, 2500, 5000) if k == "H" else (5, 10, 25, 50, 100, 250, 500, 1000))}
OTHER = "other element"

# type: what it is, and its numbers
SPECS = {
    "sdr": [n("pout", "Output at the highest level", "dBm", 5.0, -60, 60), n("level", "Level set in the program", "dB", -20.0, -90, 0),
            n("limit", "Highest level allowed (0 = no limit)", "dB", 0.0, -90, 0), n("max_in", "Highest RX input power", "dBm", 2.5, -60, 99),
            n("nf", "Noise figure", "dB", 5.0, 0, 60)],
    "amp": [pick("active", "It amplifies in", ACTIVE_IN), n("gain", "Gain", "dB", 20.0, -60, 90),
            n("max_out", "Highest output", "dBm", 20.0, -60, 99), _IN, n("nf", "Noise figure", "dB", 3.0, 0, 60), *_BAND,
            yes("bypass", "Internal relay: passes through when off"), n("loss", "Loss when it passes through", "dB", 0.5, 0, 60)],
    "transverter": [*_LO, *_TX, _IN, *_RX, n("ptt_ms", "Time to go to TX", "ms", 0.0, 0, 5000), yes("split_if", "Separate TX and RX on the IF side"),
                    yes("split_rf", "Separate TX and RX on the antenna side")],
    "upconverter": [*_LO, *_TX, _IN, n("ptt_ms", "Time to go to TX", "ms", 0.0, 0, 5000)],
    "lnb": [*_LO, *_RX, pick("supply", "Supply", ("12 V", "18 V", "other"))],
    "relay": [n("loss", "Loss", "dB", 0.1, 0, 60), n("isolation", "Isolation of the open contact", "dB", 60.0, 0, 120), _IN,
              yes("reverse", "At rest it is on TX")],
    "transfer": [n("loss", "Loss", "dB", 0.1, 0, 60), n("isolation", "Isolation of the open contact", "dB", 60.0, 0, 120), _IN,
                 yes("reverse", "At rest it is on TX")],
    "selector": [n("ways", "Ways", "", 2.0, 2, 8), n("way", "Way in use", "", 1.0, 1, 8), n("loss", "Loss", "dB", 0.1, 0, 60),
                 n("isolation", "Isolation of the open contact", "dB", 60.0, 0, 120), _IN],
    "line": [n("length", "Length", "m", 1.0, 0, 10000), n("loss_100", "Loss every 100 m at this frequency", "dB", 0.0, 0, 1000),
             n("loss", "Connectors and other loss", "dB", 0.0, 0, 60), _IN],
    "pad": [n("loss", "Attenuation", "dB", 10.0, 0, 120), _IN],
    "filter": [n("loss", "Loss in the band", "dB", 1.0, 0, 60), *_BAND, n("reject", "Attenuation out of the band", "dB", 40.0, 0, 120), _IN],
    "bias": [n("loss", "Loss", "dB", 0.2, 0, 60), n("volt", "Voltage on the cable", "V", 12.0, 0, 60), _IN],
    "isolator": [n("loss", "Loss", "dB", 0.4, 0, 60), n("isolation", "Isolation", "dB", 20.0, 0, 120), _IN],
    "coupler": [n("loss", "Loss", "dB", 0.2, 0, 60), n("fwd", "Coupled port, forward", "dB", 30.0, 0, 120),
                n("ref", "Coupled port, reflected", "dB", 30.0, 0, 120), n("directivity", "Directivity", "dB", 20.0, 0, 80),
                n("swr_max", "SWR alarm above (0 = none)", "", 0.0, 0, 100), yes("stop", "The alarm stops the TX"), _IN, *_BAND],
    "splitter": [n("loss", "Loss to each port", "dB", 3.5, 0, 60), n("isolation", "Isolation between the ports", "dB", 20.0, 0, 120), _IN],
    "duplexer": [n("loss", "Loss", "dB", 1.0, 0, 60), n("isolation", "Isolation between TX and RX", "dB", 60.0, 0, 150), _IN],
    "sensor": [pick("unit", "It measures", ("dBm", "°C", "A", "V", "W")), n("slope", "Slope", "mV/unit", -25.0, -1e5, 1e5),
               n("zero", "Value at 0 mV", "", 20.0, -1e5, 1e5), n("divider", "Divider before the board (x)", "", 1.0, 0.01, 1000),
               dict(key="points", label="Calibration: mV=value, separated by spaces", kind=TXT, default=""), _IN,
               dict(key="board", label="PDX STATION board", kind="board", default=""), n("gpio", "Analog GPIO", "", 34.0, 0, 99),
               n("alarm", "Alarm above (0 = none)", "", 0.0, -1e5, 1e5), yes("stop", "The alarm stops the TX")],
    "antenna": [n("gain", "Gain", "dBi", 0.0, -60, 90), *_BAND, yes("split", "Two ports: TX and RX"), _SWR],
    "load": [_IN, *_BAND, _SWR],
    "meter": [pick("shows", "It measures", ("power and SWR", "power", "SWR")), dict(key="scales", label="Scales in W, separated by spaces", kind=TXT, default="20 200"),
              *_BAND, n("loss", "Loss", "dB", 0.2, 0, 60), _IN],
    "bird": [pick("element", "Plug-in element", (*BIRD, OTHER), next(k for k in BIRD if k.startswith("25D"))), pick("arrow", "Arrow of the element", ("forward", "reflected")),
             n("full", "Full scale of another element", "W", 100.0, 0.001, 100000), *_BAND, n("loss", "Loss", "dB", 0.1, 0, 60), _IN],
    "analyzer": [pick("what", "Instrument", ("spectrum analyzer", "power meter", "frequency counter", "oscilloscope", "noise figure meter", "receiver")), _IN, *_BAND,
                 n("floor", "Lowest level it shows", "dBm", -100.0, -200, 60)],
    "generator": [n("pout", "Output level", "dBm", -30.0, -150, 60), n("freq", "Frequency", "MHz", 0.0, 0)],
    "vna": [yes("two", "Two ports", True), _IN, *_BAND],
    "probe": [pick("what", "Probe", ("magnetic field (H)", "electric field (E)", "contact")), dict(key="near", label="It measures on the block", kind="near", default=""),
              n("coupling", "Attenuation of the coupling", "dB", 40.0, 0, 150), n("gain", "Gain of its preamplifier", "dB", 0.0, 0, 90)],
    "bench": [pick("what", "It measures", ("V", "A", "Ω", "°C")), dict(key="near", label="It measures on the block", kind="near", default="")],
    "supply": [n("volt", "Voltage", "V", 12.0, 0, 1000), n("amp", "Highest current", "A", 0.0, 0, 1000)],
    "fan": [n("volt", "Voltage", "V", 12.0, 0, 1000)],
    "custom": [n("inputs", "Ports on the left", "", 1.0, 0, 6), n("outputs", "Ports on the right", "", 1.0, 0, 6),
               n("gain_tx", "Gain from left to right", "dB", 0.0), n("gain_rx", "Gain from right to left", "dB", 0.0), _IN,
               n("max_out", "Highest output", "dBm", 99.0, -60, 99), n("nf", "Noise figure", "dB", 0.0, 0, 60), n("lo", "LO to add from left to right", "MHz", 0.0),
               *_BAND],
}
TITLES = {"sdr": "SDR / TRANSCEIVER", "amp": "AMPLIFIER", "transverter": "TRANSVERTER", "upconverter": "UPCONVERTER", "lnb": "LNB / DOWNCONVERTER",
          "relay": "COAX RELAY TX / RX", "transfer": "COAX RELAY A-B-C-D", "selector": "ANTENNA SELECTOR", "line": "COAX LINE", "pad": "ATTENUATOR", "filter": "FILTER", "bias": "BIAS-TEE",
          "isolator": "ISOLATOR", "coupler": "DIRECTIONAL COUPLER", "splitter": "SPLITTER / COMBINER", "duplexer": "DUPLEXER / DIPLEXER",
          "sensor": "SENSOR", "antenna": "ANTENNA", "load": "DUMMY LOAD", "meter": "WATTMETER / SWR METER", "bird": "WATTMETER WITH PLUG-IN ELEMENTS", "analyzer": "MEASURING INSTRUMENT", "generator": "GENERATOR",
          "vna": "VNA / ANTENNA ANALYZER", "probe": "PROBE", "bench": "BENCH METER", "supply": "POWER SUPPLY", "fan": "FAN", "custom": "CUSTOM"}
PASSIVE = ("line", "pad", "filter", "bias", "isolator", "meter", "bird")
SWITCHES = ("relay", "transfer", "selector", "amp", "transverter", "upconverter", "lnb", "supply", "fan", "bias", "custom")     # an output can drive them
# contacts of a relay with four connectors: at rest (RX) and switched (TX)
CROSS = {False: {"a": "c", "c": "a", "b": "d", "d": "b"}, True: {"a": "d", "d": "a", "b": "c", "c": "b"}}


def m(name, type_, source="", **p):
    return {"name": name, "type": type_, "source": source, "p": p}


def _log(name, slope, zero, top, low, high):
    return m(name, "sensor", "typical data of the chip: calibrate it", unit="dBm", slope=slope, zero=zero, max_in=top, f_low=low, f_high=high)


def _meter(name, scales, low, high, loss=0.2, source="data sheet (rigpix.com)", shows="power and SWR"):
    return m(name, "meter", source, scales=scales, f_low=low, f_high=high, loss=loss, shows=shows, max_in=round(10 * math.log10(float(scales.split()[-1])) + 30, 2))


# models to start from. source: where the numbers come from ("" = an example to be corrected)
MODELS = [
    m("ADALM-Pluto", "sdr", "typical"), m("PLUTO+ / LibreSDR", "sdr", "typical"), m("HackRF One", "sdr", "typical", pout=5.0, max_in=-5.0, nf=11.0),
    m("SDR RX", "sdr", "", pout=-60.0, max_in=0.0, nf=6.0), m("IF transceiver 2 m / 70 cm", "sdr", "", pout=37.0, level=0.0, max_in=10.0, nf=5.0),
    m("SG-Lab TR-1300 (23 cm, IF 2 m)", "transverter", "manual v2.2", lo=1152.0, if_low=144.0, if_high=146.0, gain_tx=0.0, max_out=33.0, max_in=37.0, ptt_ms=25.0),
    m("SG-Lab TR-2300 (13 cm, IF 70 cm)", "transverter", "manual v1.4", lo=1888.0, if_low=430.0, if_high=440.0, gain_tx=0.0, max_out=33.0, max_in=37.0, ptt_ms=60.0),
    m("SG-Lab TR-2300 (QO-100, IF 70 cm)", "transverter", "manual v1.4", lo=1968.0, if_low=430.0, if_high=440.0, gain_tx=0.0, max_out=33.0, max_in=37.0, ptt_ms=60.0),
    m("DX Patrol Mk4 (QO-100, IF 70 cm)", "upconverter", "manual", lo=1968.0, if_low=432.0, if_high=442.0, gain_tx=-10.0, max_out=23.0, max_in=37.8, ptt_ms=250.0),
    m("DX Patrol Mk4 (QO-100, IF 2 m)", "upconverter", "manual", lo=2256.0, if_low=144.0, if_high=146.0, gain_tx=-10.0, max_out=23.0, max_in=37.8, ptt_ms=250.0),
    m("LNB QO-100 9750", "lnb", "typical", lo=9750.0, if_low=739.5, if_high=749.5, gain_rx=55.0, nf=0.7),
    m("TX driver", "amp", "", active="tx", gain=20.0, max_out=20.0, max_in=10.0), m("IF driver 2 W", "amp", "", active="tx", gain=33.0, max_out=33.0, max_in=10.0),
    m("Power amplifier (PA)", "amp", "", active="tx", gain=30.0, max_out=43.0, max_in=20.0, bypass=False),
    m("PA with internal relay", "amp", "", active="tx", gain=14.0, max_out=43.0, max_in=35.0, bypass=True),
    m("RX preamplifier (LNA)", "amp", "", active="rx", gain=20.0, max_out=15.0, max_in=10.0, nf=0.8),
    m("Masthead preamplifier with relay", "amp", "", active="rx", gain=20.0, max_out=15.0, max_in=50.0, nf=0.8, bypass=True),
    m("SPINNER coax relay", "relay", "typical", loss=0.1, isolation=70.0, max_in=50.0), m("Coax relay", "relay", "", loss=0.2, isolation=50.0),
    m("SPINNER relay A-B-C-D", "transfer", "typical", loss=0.1, isolation=70.0, max_in=50.0), m("Coax relay A-B-C-D", "transfer", "", loss=0.2, isolation=50.0),
    m("Antenna selector, 4 ways", "selector", "", ways=4.0),
    m("Coax line 10 m", "line", "", length=10.0, loss_100=20.0), m("Attenuator 10 dB", "pad", "", loss=10.0, max_in=33.0),
    m("Attenuator 30 dB", "pad", "", loss=30.0, max_in=40.0), m("Band-pass filter", "filter"), m("Bias-tee", "bias"), m("Isolator / circulator", "isolator"),
    m("Directional coupler 20 dB", "coupler", "", fwd=20.0, ref=20.0), m("Directional coupler 30 dB", "coupler", "", fwd=30.0, ref=30.0),
    m("Directional coupler 40 dB", "coupler", "", fwd=40.0, ref=40.0), m("2-way splitter", "splitter"), m("Duplexer", "duplexer"),
    _log("AD8318 (1 MHz–8 GHz)", -25.0, 20.0, 12.0, 1.0, 8000.0), _log("AD8317 (1 MHz–10 GHz)", -22.0, 15.0, 12.0, 1.0, 10000.0),
    _log("AD8313 (0.1–2.5 GHz)", 18.0, -100.0, 20.0, 100.0, 2500.0), _log("AD8307 (DC–500 MHz)", 25.0, -84.0, 15.0, 0.0, 500.0),
    m("LM35 temperature", "sensor", "typical data of the chip: calibrate it", unit="°C", slope=10.0, zero=0.0),
    m("TMP36 temperature", "sensor", "typical data of the chip: calibrate it", unit="°C", slope=10.0, zero=-50.0),
    m("Current sensor (Hall)", "sensor", "", unit="A", slope=66.0, zero=-25.0), m("Supply voltage", "sensor", "", unit="V", slope=100.0, zero=0.0),
    m("Yagi", "antenna", "", gain=15.0), m("Dish with one feed", "antenna", "", gain=27.0), m("Dish with TX feed and LNB", "antenna", "", gain=24.0, split=True),
    m("Dummy load", "load", "", max_in=47.0), m("Dummy load 2 W (SMA)", "load", "", max_in=33.0, f_high=6000.0), m("Dummy load 10 W", "load", "", max_in=40.0, f_high=3000.0),
    m("Dummy load 100 W", "load", "", max_in=50.0, f_high=2500.0), m("Dummy load 300 W", "load", "", max_in=54.77, f_high=1000.0),
    m("Dummy load 1 kW", "load", "", max_in=60.0, f_high=500.0),
    m("Wattmeter", "meter", "", shows="power", scales="5 20 200"), m("SWR meter", "meter", "", shows="SWR", scales="200"),
    _meter("Daiwa CN-501H", "15 150 1500", 1.8, 150.0), _meter("Daiwa CN-801HP", "20 200 2000", 1.8, 200.0), _meter("Daiwa CN-801V", "20 200", 140.0, 525.0),
    _meter("Daiwa CN-801G", "2 20", 900.0, 1300.0), _meter("Daiwa CN-801GII", "0.2 2", 2200.0, 2450.0), _meter("Daiwa CN-901HP", "20 200 2000", 1.8, 200.0),
    _meter("Daiwa CN-901HP3", "30 300 3000", 1.8, 200.0), _meter("Daiwa CN-901V", "20 200", 140.0, 525.0),
    _meter("Diamond SX-200", "5 20 200", 1.8, 200.0), _meter("Diamond SX-400", "5 20 200", 140.0, 525.0, 0.3), _meter("Diamond SX-600 (sensor 1, HF / VHF)", "5 20 200", 1.8, 160.0, 0.3),
    _meter("Diamond SX-600 (sensor 2, VHF / UHF)", "5 20 200", 140.0, 525.0, 0.3), _meter("Diamond SX-1100 (sensor 1, HF / VHF)", "5 20 200", 1.8, 160.0),
    _meter("Diamond SX-1100 (70 cm)", "5 20 200", 430.0, 450.0), _meter("Diamond SX-1100 (23 cm)", "5 20 200", 1240.0, 1300.0),
    m("Bird 43 with plug-in elements", "bird", "table of its standard elements"),
    m("Spectrum analyzer", "analyzer", "", max_in=30.0, f_low=0.009, f_high=3000.0, floor=-120.0), m("tinySA Ultra", "analyzer", "check its manual", max_in=6.0, f_low=0.1, f_high=5300.0),
    m("RTL-SDR as an analyzer", "analyzer", "", max_in=-10.0, f_low=24.0, f_high=1766.0, what="receiver"), m("Power meter with sensor", "analyzer", "", what="power meter", max_in=20.0, floor=-30.0),
    m("Frequency counter", "analyzer", "", what="frequency counter", max_in=15.0, floor=-20.0), m("Oscilloscope (50 Ω input)", "analyzer", "", what="oscilloscope", max_in=27.0, f_high=200.0, floor=-50.0),
    m("Noise figure meter", "analyzer", "", what="noise figure meter", max_in=0.0), m("Signal generator", "generator"), m("Noise source", "generator", "", pout=-80.0),
    m("NanoVNA", "vna", "", max_in=10.0, f_low=0.05, f_high=900.0), m("Antenna analyzer", "vna", "", two=False, max_in=10.0, f_low=1.8, f_high=500.0),
    m("Near-field probe H (loop)", "probe"), m("Near-field probe E (stub)", "probe", "", what="electric field (E)", coupling=50.0),
    m("Oscilloscope probe ×10", "probe", "", what="contact", coupling=20.0), m("Multimeter", "bench"), m("Clamp ammeter", "bench", "", what="A"), m("Thermometer", "bench", "", what="°C"),
    m("Power supply", "supply"), m("Fan", "fan"), m("Custom block", "custom"),
]


# --- data -------------------------------------------------------------------------------------------------------------
def spec(type_, key):
    return next((s for s in SPECS.get(type_, ()) if s["key"] == key), None)


def number(v, default=0.0, low=-1e6, high=1e6):
    try:
        v = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, v)) if math.isfinite(v) else default


def clean_params(type_, p):
    p = p if isinstance(p, dict) else {}
    out = {str(k)[:40]: v for k, v in p.items() if isinstance(v, (str, int, float, bool))}     # also those not known here
    for s in SPECS[type_]:
        v = p.get(s["key"], s["default"])
        if s["kind"] == NUM:
            v = number(v, s["default"], s["low"], s["high"])
        elif s["kind"] == YES:
            v = bool(v)
        elif s["kind"] == PICK:
            v = v if v in s["options"] else s["default"]
        else:
            v = str(v)[:400]
        out[s["key"]] = v
    return out


def clean_block(b, i=0):
    b = b if isinstance(b, dict) else {}
    t = b.get("type") if b.get("type") in SPECS else "custom"
    out = {k: v for k, v in b.items() if k not in ("type",)}
    extra = [[str(x[0])[:40], str(x[1])[:80]] for x in b.get("extra", []) if isinstance(x, (list, tuple)) and len(x) == 2] \
        if isinstance(b.get("extra"), list) else []
    out.update(id=str(b.get("id") or f"b{i + 1}")[:24], type=t, name=str(b.get("name") or TITLES[t])[:40],
               x=number(b.get("x"), 0.0, 0, 20000), y=number(b.get("y"), 0.0, 0, 20000), p=clean_params(t, b.get("p")),
               flip=bool(b.get("flip")), turn=bool(b.get("turn")), ctl=str(b.get("ctl") or "")[:24], note=str(b.get("note") or "")[:400], extra=extra[:20])
    return out


def clean_profile(d, name=""):
    d = d if isinstance(d, dict) else {}
    blocks, seen = [], set()
    for i, b in enumerate(d.get("blocks") if isinstance(d.get("blocks"), list) else []):
        b = clean_block(b, i)
        if b["id"] not in seen and len(blocks) < MAX_BLOCKS:
            seen.add(b["id"])
            blocks.append(b)
    at = {b["id"]: b for b in blocks}
    cables, used = [], set()
    for c in d.get("cables") if isinstance(d.get("cables"), list) else []:
        try:
            a, b = (str(c["a"][0]), str(c["a"][1])), (str(c["b"][0]), str(c["b"][1]))
        except (KeyError, IndexError, TypeError):
            continue
        ok = a[0] in at and b[0] in at and a[0] != b[0] and a[1] in ports(at[a[0]]) and b[1] in ports(at[b[0]])
        if ok and a not in used and b not in used and len(cables) < MAX_CABLES:           # one cable for each connector
            used |= {a, b}
            cables.append({**c, "a": list(a), "b": list(b), "loss": number(c.get("loss"), 0.0, 0, 200)})
    out = dict(d)
    out.update(v=VERSION, name=str(d.get("name") or name or "STATION")[:40], setup=str(d.get("setup") or "")[:40], blocks=blocks, cables=cables)
    return out


def clean_model(d):
    d = d if isinstance(d, dict) else {}
    b = clean_block(d)
    return {"name": b["name"], "type": b["type"], "source": str(d.get("source") or "")[:80], "p": b["p"], "note": b["note"], "extra": b["extra"]}


def clean_file(d):
    """The keys of station.json that belong to this module."""
    profiles = {}
    raw = d.get("profiles") if isinstance(d.get("profiles"), dict) else {}
    for name, p in list(raw.items())[:MAX_PROFILES]:
        name = str(name)[:40]
        profiles[name] = {**clean_profile(p, name), "name": name}
    models = [clean_model(x) for x in (d.get("models") if isinstance(d.get("models"), list) else [])[:300]]
    used = d.get("profile_in_use") if d.get("profile_in_use") in profiles else ""
    return {"profiles": profiles, "models": models, "profile_in_use": used,
            "profile_shown": d.get("profile_shown") if d.get("profile_shown") in profiles else used or next(iter(profiles), "")}


def ports(b):
    """{port: (side, text)} as drawn: a block can be flipped left / right and top / bottom (v0.80.0); the signal does not change."""
    out = plain_ports(b)
    if b.get("flip"):
        out = {k: ({"l": "r", "r": "l"}.get(s, s), text) for k, (s, text) in out.items()}
    return dict(reversed(out.items())) if b.get("turn") else out


def plain_ports(b):
    """side l = left (towards the SDR), r = right (towards the antenna), b = below (measure)."""
    t, p = b["type"], b["p"]
    if t == "sdr":
        return {"tx": ("r", "TX"), "rx": ("r", "RX")}
    if t == "transverter":
        left = {"iftx": ("l", "IF TX"), "ifrx": ("l", "IF RX")} if p["split_if"] else {"if": ("l", "IF")}
        return {**left, **({"rftx": ("r", "TX"), "rfrx": ("r", "RX")} if p["split_rf"] else {"rf": ("r", "RF")})}
    if t in ("upconverter", "lnb"):
        return {"if": ("l", "IF"), "rf": ("r", "RF")}
    if t in ("relay", "duplexer"):
        return {"tx": ("l", "TX"), "rx": ("l", "RX"), "com": ("r", "COM" if t == "relay" else "ANT")}
    if t == "transfer":
        return {"a": ("l", "A"), "b": ("l", "B"), "c": ("r", "C"), "d": ("r", "D")}
    if t in ("generator", "probe"):
        return {"out": ("r", "")}
    if t == "vna":
        return {"p1": ("r", "1"), **({"p2": ("r", "2")} if p["two"] else {})}
    if t == "selector":
        return {"com": ("l", "COM"), **{str(i): ("r", str(i)) for i in range(1, int(p["ways"]) + 1)}}
    if t == "splitter":
        return {"com": ("l", "COM"), "a": ("r", "A"), "b": ("r", "B")}
    if t == "coupler":
        return {"in": ("l", "IN"), "out": ("r", "OUT"), "fwd": ("b", "FWD"), "ref": ("b", "REF")}
    if t == "antenna":
        return {"tx": ("l", "TX"), "rx": ("l", "RX")} if p["split"] else {"ant": ("l", "")}
    if t in ("sensor", "load", "analyzer"):
        return {"in": ("l", "")}
    if t in ("supply", "fan", "bench"):
        return {}
    if t == "custom":
        return {**{f"l{i + 1}": ("l", str(i + 1)) for i in range(int(p["inputs"]))},
                **{f"r{i + 1}": ("r", str(i + 1)) for i in range(int(p["outputs"]))}}
    return {"in": ("l", ""), "out": ("r", "")}


def new_id(profile):
    used = {b["id"] for b in profile["blocks"]}
    return next(f"b{i}" for i in range(1, 10000) if f"b{i}" not in used)


def from_model(model, profile, x, y):
    b = clean_block({**copy.deepcopy(model), "id": new_id(profile), "x": x, "y": y})
    b.pop("source", None)
    return b


def connect(profile, a, b, loss=0.0):
    """Cable between two connectors; the cables already there are taken off. False = not possible."""
    at = {x["id"]: x for x in profile["blocks"]}
    a, b = list(a), list(b)
    if a[0] == b[0] or any(q[0] not in at or q[1] not in ports(at[q[0]]) for q in (a, b)):
        return False
    profile["cables"] = [c for c in profile["cables"] if not ({tuple(c["a"]), tuple(c["b"])} & {tuple(a), tuple(b)})]
    profile["cables"].append({"a": a, "b": b, "loss": float(loss)})
    return True


def remove_block(profile, bid):
    profile["blocks"] = [b for b in profile["blocks"] if b["id"] != bid]
    profile["cables"] = [c for c in profile["cables"] if bid not in (c["a"][0], c["b"][0])]


# --- the walk of the signal -------------------------------------------------------------------------------------------
def dbm_w(dbm):
    return 10 ** ((dbm - 30) / 10)


def power_text(dbm):
    w = dbm_w(dbm)
    for k, u in ((1.0, "W"), (1e-3, "mW"), (1e-6, "µW"), (1e-9, "nW")):
        if w >= k * .9995:
            return f"{w / k:.3g} {u}"
    return f"{dbm:.0f} dBm"


def relay_on(b, tx, ctl_on):
    """Is the relay on its TX contact? ctl_on = state of its output (None = not known: as it should be)."""
    return (tx if ctl_on is None else bool(ctl_on)) != b["p"]["reverse"]


def amplifies(b, tx, ctl_on):
    a = b["p"]["active"]
    want = a == "always" or a == ("tx" if tx else "rx")
    return want if ctl_on is None or a in ("always", "never") else bool(ctl_on)


def through(b, port, f, tx, ctl_on, keyed):
    """[(port out, gain dB, highest output, frequency, noise figure, leak)] of a signal that enters b at port.
    tx = the signal comes from the transmitter; keyed = the station is in TX (a receiver can go on, QO-100)."""
    t, p = b["type"], b["p"]
    if t in PASSIVE:
        loss = p["loss"]
        if t == "line":
            loss += p["length"] * p["loss_100"] / 100
        if t == "filter" and not in_band(p, f):
            loss += p["reject"]
        if t == "isolator" and port == "out":
            loss = p["isolation"]
        return [("out" if port == "in" else "in", -loss, INF, f, loss, False)]
    if t == "amp":
        if amplifies(b, keyed, ctl_on) and port == ("in" if p["active"] != "rx" and not (p["active"] == "always" and not tx) else "out"):
            return [("out" if port == "in" else "in", p["gain"], p["max_out"], f, p["nf"], False)]
        if amplifies(b, keyed, ctl_on):
            return []                                    # against the arrow of an amplifier that is on
        return [("out" if port == "in" else "in", -p["loss"], INF, f, p["loss"], False)] if p["bypass"] else []
    if t == "transverter":
        if port in ("if", "iftx") and tx and keyed:
            return [("rftx" if p["split_rf"] else "rf", p["gain_tx"], p["max_out"], f + p["lo"], 0.0, False)]
        if port in ("rf", "rfrx") and not tx and not keyed:
            return [("ifrx" if p["split_if"] else "if", p["gain_rx"], INF, f - p["lo"], p["nf"], False)]
        return []
    if t == "upconverter":
        return [("rf", p["gain_tx"], p["max_out"], f + p["lo"], 0.0, False)] if port == "if" else []
    if t == "lnb":
        return [("if", p["gain_rx"], INF, f - p["lo"], p["nf"], False)] if port == "rf" else []
    if t == "relay":
        on, off = ("tx", "rx") if relay_on(b, keyed, ctl_on) else ("rx", "tx")
        good, leak = -p["loss"], -p["isolation"]
        if port == "com":
            return [(on, good, INF, f, p["loss"], False), (off, leak, INF, f, 0.0, True)]
        return [("com", good, INF, f, p["loss"], False), (off, leak, INF, f, 0.0, True)] if port == on else [("com", leak, INF, f, 0.0, True)]
    if t == "transfer":
        to = CROSS[relay_on(b, keyed, ctl_on)][port]
        return [(to, -p["loss"], INF, f, p["loss"], False), *((q, -p["isolation"], INF, f, 0.0, True) for q in "abcd" if q not in (port, to))]
    if t == "selector":
        # (driven by a group of outputs, an antenna switch: the number of the one that is on, 0 = none)
        way = str(int(min(p["way"], p["ways"])) if ctl_on is None else int(ctl_on))
        if port == "com":
            return [(way, -p["loss"], INF, f, p["loss"], False)]
        return [("com", -p["loss"], INF, f, p["loss"], False)] if port == way else []
    if t == "splitter":
        if port == "com":
            return [(q, -p["loss"], INF, f, p["loss"], False) for q in ("a", "b")]
        return [("com", -p["loss"], INF, f, p["loss"], False), ("b" if port == "a" else "a", -p["isolation"], INF, f, 0.0, True)]
    if t == "duplexer":
        if port == "com":
            return [("rx", -p["loss"], INF, f, p["loss"], False)]
        return [("com", -p["loss"], INF, f, p["loss"], False), ("rx" if port == "tx" else "tx", -p["isolation"], INF, f, 0.0, True)]
    if t == "coupler":
        if port == "in":
            return [("out", -p["loss"], INF, f, p["loss"], False), ("fwd", -p["fwd"], INF, f, 0.0, True)]
        return [("in", -p["loss"], INF, f, p["loss"], False), ("ref", -p["ref"], INF, f, 0.0, True)] if port == "out" else []
    if t == "custom":
        left = port.startswith("l")
        return [(("r" if left else "l") + port[1:], p["gain_tx"] if left else p["gain_rx"], p["max_out"], f + (p["lo"] if left else -p["lo"]),
                 p["nf"], False)]
    return []                                            # sdr, antenna, load, sensor: the signal ends here


def in_band(p, f):
    return not p.get("f_high") or p.get("f_low", 0) <= f <= p["f_high"]


def scales(b):
    """Full scales in W of a wattmeter, in order."""
    if b["type"] == "bird":
        return [float(BIRD[b["p"]["element"]][0]) if b["p"]["element"] in BIRD else b["p"]["full"]]
    out = [number(w, 0.0) for w in b["p"]["scales"].replace(";", " ").split()]
    return sorted({w for w in out if w > 0})


def band(b):
    """{"f_low", "f_high"} of a block: of its element for a wattmeter with plug-in elements."""
    e = BIRD.get(b["p"].get("element")) if b["type"] == "bird" else None
    return {"f_low": e[1], "f_high": e[2]} if e else {"f_low": b["p"].get("f_low", 0), "f_high": b["p"].get("f_high", 0)}


def walk(profile, tx, f=0.0, state=None, level=None, keyed=None, sources=None):
    """The signal in TX (from the SDR) or in RX (-100 dBm at the antenna). state = {name of an output: on}.
    {"ports": {(id, port): (dBm, MHz)}, "cables": {index: (dBm, forward)}, "antenna": dBm or None, "eirp", "f", "gain", "nf",
     "rx": reached, "warn": [(id, English text, numbers)], "leak": {(id, port): dBm}, "from": {connector: the one before}}.
    sources = [((id, port), dBm, MHz)]: other signals in place of the SDR (see bench())."""
    state = state or {}
    keyed = tx if keyed is None else keyed
    at = {b["id"]: b for b in profile["blocks"]}
    link = {}
    for i, c in enumerate(profile["cables"]):
        link[tuple(c["a"])] = (i, tuple(c["b"]), True)
        link[tuple(c["b"])] = (i, tuple(c["a"]), False)
    out = {"ports": {}, "cables": {}, "antenna": None, "eirp": None, "f": None, "gain": None, "nf": None, "rx": False, "warn": [], "leak": {}, "from": {}}
    want = "sdr" if tx else "antenna"
    queue = [(where, dbm, mhz, 0.0, 1.0, False, 0) for where, dbm, mhz in sources or ()]
    for b in profile["blocks"]:
        if b["type"] != want or sources is not None:
            continue
        if tx:
            db = b["p"]["level"] if level is None else level
            queue.append(((b["id"], "tx"), b["p"]["pout"] + min(db, b["p"]["limit"] or 0.0), f, 0.0, 1.0, False, 0))
        else:
            queue.append(((b["id"], "rx" if b["p"]["split"] else "ant"), -100.0, f, 0.0, 1.0, False, 0))
    warned = set()

    def warn(bid, text, **k):
        if (bid, text) not in warned:
            warned.add((bid, text))
            out["warn"].append((bid, text, k))

    while queue:
        where, dbm, freq, gain, noise, leak, steps = queue.pop(0)          # where = connector the signal goes out of
        if (where in out["ports"] or where in out["leak"]) or steps > 60:
            continue
        (out["leak"] if leak else out["ports"]).__setitem__(where, dbm if leak else (dbm, freq))
        if where not in link:
            continue
        i, there, forward = link[where]
        loss = profile["cables"][i]["loss"]
        dbm, gain, noise = dbm - loss, gain - loss, friis(noise, gain, loss)
        if not leak:
            out["cables"].setdefault(i, (dbm, forward))
            out["from"].setdefault(there, where)
        b, p, ctl = at[there[0]], at[there[0]]["p"], state.get(at[there[0]]["ctl"]) if at[there[0]]["ctl"] else None
        if there in out["ports"] or there in out["leak"]:
            continue
        (out["leak"] if leak else out["ports"]).__setitem__(there, dbm if leak else (dbm, freq))
        top = p.get("max_in", 99.0)
        if tx and top < 99 and dbm > top + 0.05:
            warn(b["id"], "input {a} above its limit {b}", a=f"{dbm:.0f} dBm", b=f"{top:g} dBm")
        if not leak and b["type"] in ("transverter", "upconverter") and tx and p["if_high"] and freq and not p["if_low"] <= freq <= p["if_high"]:
            warn(b["id"], "IF {a} out of its range {b}", a=f"{freq:.3f} MHz", b=f"{p['if_low']:g}–{p['if_high']:g}")
        lim = band(b)
        if not leak and freq and b["type"] in ("amp", "filter", "coupler", "antenna", "custom", "load", "meter", "bird", "analyzer") and not in_band(lim, freq):
            warn(b["id"], "{a} out of its range {b}", a=f"{freq:.1f} MHz", b=f"{lim['f_low']:g}–{lim['f_high']:g}")
        if b["type"] == "antenna" and not leak and tx:
            out.update(antenna=dbm, eirp=dbm + p["gain"], f=freq)
        if b["type"] == "sdr":
            if tx and there[1] == "tx" and not leak:
                warn(b["id"], "the TX power comes back into the transmitter")
            if not tx and there[1] == "rx" and not leak:
                out.update(rx=True, gain=gain, nf=10 * math.log10(friis(noise, gain, p["nf"])), f=freq)
        for port, g, top, f2, nf, lk in through(b, there[1], freq, tx, ctl, keyed):
            o = dbm + g
            f2 = round(f2, 6)
            if o > top + 0.05:
                if tx and not leak and o > top + 3:
                    warn(b["id"], "{a} more than it can give: the signal is distorted", a=f"{o - top:.0f} dB")
                o = top
            if not lk and not leak:
                out["from"].setdefault((b["id"], port), there)
            queue.append(((b["id"], port), o, f2, gain + g, friis(noise, gain, nf) if nf or g else noise, leak or lk, steps + 1))
    return out


def bench(profile, w, keyed, state=None):
    """What the generators and the probes send to the instruments: a walk of their signals. w = the walk of the TX, or None."""
    src = []
    for b in profile["blocks"]:
        p = b["p"]
        if b["type"] == "generator":
            src.append(((b["id"], "out"), p["pout"], p["freq"]))
        elif b["type"] == "probe" and w:
            there = [v for (i, _q), v in w["ports"].items() if i == p["near"]]
            if there:
                dbm, mhz = max(there)
                src.append(((b["id"], "out"), dbm - p["coupling"] + p["gain"], mhz))
    return walk(profile, True, state=state, keyed=keyed, sources=src) if src else None


def loss_of_swr(s):
    """Return loss (dB) of an SWR."""
    return -20 * math.log10((s - 1) / (s + 1)) if s > 1.002 else 60.0


def reflected(profile, w):
    """{id of a wattmeter or coupler: (forward dBm, reflected dBm)}: the power that comes back from an antenna or a load whose SWR
    is written in its block, through the losses met on the way (they make the SWR look better than it is)."""
    at = {b["id"]: b for b in profile["blocks"]}
    out = {}
    for b in profile["blocks"]:
        here = next(((b["id"], q) for q in ("tx", "ant", "in") if (b["id"], q) in w["ports"]), None) if b["type"] in ("antenna", "load") and b["p"]["swr"] else None
        if here is None:
            continue
        fwd = w["ports"][here][0]
        ref = fwd - loss_of_swr(b["p"]["swr"])
        for _ in range(200):
            here = w["from"].get(here)
            if here is None or at[here[0]]["type"] not in ("relay", "transfer", "selector", "duplexer", "coupler", *PASSIVE) or at[here[0]]["type"] == "isolator":
                break
            now = w["ports"][here][0]
            fwd, ref = now, ref - (now - fwd)
            if at[here[0]]["type"] in ("meter", "bird", "coupler"):
                out[here[0]] = (fwd, ref)
    return out


def meter_reading(b, w, back):
    """(W on the instrument, full scale in use, SWR or None) of a wattmeter in TX; None = no signal. back = reflected()."""
    got = max((v[0] for (i, _q), v in w["ports"].items() if i == b["id"]), default=None)
    if got is None:
        return None
    fwd, ref = back.get(b["id"], (got, None))
    if b["type"] == "bird" and b["p"]["arrow"] == "reflected":
        if ref is None:
            return None
        fwd = ref
    watt, all_ = dbm_w(fwd), scales(b)
    full = next((x for x in all_ if watt <= x * 1.02), all_[-1] if all_ else 0.0)
    return watt, full, swr(back[b["id"]][0], ref)[0] if ref is not None else None


def friis(noise, gain, nf):
    """Noise factor after one more stage with noise figure nf (dB), behind the gain (dB) already there."""
    return noise + (10 ** (nf / 10) - 1) / 10 ** (gain / 10)


def check(profile, setup=None, f=0.0, level=None):
    """[(id, text, numbers)]: what would break or not work, before any RF. Each text is English (translated by the window)."""
    tx = walk(profile, True, f, level=level)
    out = list(tx["warn"])
    other = bench(profile, tx, True)
    out += [x for x in (other["warn"] if other else []) if x not in out]
    back = reflected(profile, tx)
    for b in profile["blocks"]:
        got = meter_reading(b, tx, back) if b["type"] in ("meter", "bird") and not (b["type"] == "meter" and b["p"]["shows"] == "SWR") else None
        if got and got[1] and got[0] > got[1] * 1.02:
            out.append((b["id"], "{a} above its highest scale {b}", {"a": power_text(10 * math.log10(got[0]) + 30), "b": f"{got[1]:g} W"}))
    outputs = {o["name"]: o for o in (setup or {}).get("outputs", [])}
    has = {b["type"] for b in profile["blocks"]}
    sends = any([b["id"], "tx"] in (c["a"], c["b"]) for b in profile["blocks"] if b["type"] == "sdr" for c in profile["cables"])
    if sends and tx["antenna"] is None and not any(b["type"] in ("load", "analyzer") and (b["id"], "in") in tx["ports"] for b in profile["blocks"]):
        out.append(("", "in TX the signal does not reach the antenna", {}))
    if "antenna" in has and "sdr" in has and not walk(profile, False, f)["rx"]:
        out.append(("", "in RX the antenna does not reach the receiver", {}))
    if profile["blocks"] and not has & {"antenna", "load", "analyzer"}:
        out.append(("", "no antenna in the diagram", {}))
    wired = {tuple(q) for c in profile["cables"] for q in (c["a"], c["b"])}
    for b in profile["blocks"]:
        if b["type"] in ("relay", "transfer", "amp", "transverter", "upconverter", "lnb", "duplexer") or b["type"] in PASSIVE:
            free = [text or {"in": "1", "out": "2"}.get(q, q) for q, (_s, text) in plain_ports(b).items() if (b["id"], q) not in wired]
            if free:
                out.append((b["id"], "connector without a cable: {a}", {"a": ", ".join(free)}))
    pa = [outputs[b["ctl"]] for b in profile["blocks"] if b["type"] == "amp" and b["p"]["active"] == "tx" and b["ctl"] in outputs]
    for b in profile["blocks"]:
        o = outputs.get(b["ctl"])
        if b["ctl"] and o is None and not (b["type"] == "selector" and any(x["group"] == b["ctl"] for x in outputs.values())):
            out.append((b["id"], "its output {a} is not in the relay setup", {"a": b["ctl"]}))
        if b["ctl"] and b["type"] not in SWITCHES:
            out.append((b["id"], "this block does not switch: give its output {a} to the relay", {"a": b["ctl"]}))
        elif not b["ctl"] and b["type"] in ("relay", "transfer") and any(x["role"] != "manual" for x in outputs.values()):
            out.append((b["id"], "no output moves this relay: choose it in its data, Driven by the output", {}))
        if b["type"] == "amp" and b["p"]["active"] == "rx":
            if o is None:
                if sends:
                    out.append((b["id"], "no output turns this preamplifier off during the TX", {}))
            elif o["role"] != "rx":
                out.append((b["id"], "its output must be RX only: off during the TX", {}))
            elif any(x["on_ms"] <= o["on_ms"] for x in pa):
                out.append((b["id"], "it goes off after the PA is on: put it first in the sequence", {}))
            elif any(x["off_ms"] >= o["off_ms"] for x in pa):
                out.append((b["id"], "it comes back before the PA is off: put it last in the return", {}))
        if b["type"] in ("relay", "transfer") and o is not None and o["role"] != "tx":
            out.append((b["id"], "its output must have the use TX (sequence)", {}))
        if b["type"] in ("transverter", "upconverter") and o is not None and setup:
            start = max((x["on_ms"] for x in outputs.values() if x["role"] != "manual"), default=0) + setup.get("rf_gap_ms", 0)
            if start < o["on_ms"] + b["p"]["ptt_ms"]:
                out.append((b["id"], "the RF starts {a} before it is ready", {"a": f"{o['on_ms'] + b['p']['ptt_ms'] - start:.0f} ms"}))
    return out


def best_limit(profile, f=0.0):
    """Highest level (dB, 0.. -89) of the transmitter that overloads nothing; None = not even the lowest one."""
    sdr = next((b for b in profile["blocks"] if b["type"] == "sdr"), None)
    if sdr is None:
        return None
    test = copy.deepcopy(profile)
    for b in test["blocks"]:
        if b["type"] == "sdr":
            b["p"]["limit"] = 0.0
    bad = lambda db: any("limit" in t or "distorted" in t for _i, t, _k in walk(test, True, f, level=db)["warn"])   # noqa: E731
    return next((float(db) for db in range(0, -90, -1) if not bad(db)), None)


def level_limit(d):
    """Highest level (dB) allowed by the profile in use, None = no limit. d = the station file."""
    p = d.get("profiles", {}).get(d.get("profile_in_use", ""))
    vals = [b["p"]["limit"] for b in p["blocks"] if b["type"] == "sdr" and b["p"]["limit"] < 0] if p else []
    return min(vals) if vals else None


def converters_of(profile):
    """The transverters and upconverters of the profile as converters.py wants them. (The LO of a QO-100 LNB stays in SETTINGS.)"""
    out = []
    for b in profile["blocks"]:
        p = b["p"]
        if b["type"] in ("transverter", "upconverter") and p["lo"] > 0 and p["if_high"] > p["if_low"] > 0:
            side = {"lo": p["lo"], "low": p["if_low"], "high": p["if_high"]}
            out.append({"name": b["name"][:28], "on": True, "tx": dict(side), "rx": dict(side) if b["type"] == "transverter" else None})
    return out


def use(d, name):
    """The profile becomes the one in use: its converters on and every other off, its relay setup chosen."""
    p = d["profiles"][name]
    mine = converters_of(p)
    names = {c["name"] for c in mine}
    d["converters"] = [{**c, "on": False} for c in d.get("converters", []) if c["name"] not in names] + mine
    d["profile_in_use"] = name
    if p["setup"] in d["setups"]:
        d["active"] = p["setup"]
    return d


# --- sensors ----------------------------------------------------------------------------------------------------------
def points(text):
    """'1500=-40 600=0' -> [(mV, value)] sorted; ValueError if it cannot be read."""
    out = []
    for w in str(text).replace(";", " ").split():
        a, b = w.split("=")
        out.append((float(a.replace(",", ".")), float(b.replace(",", "."))))
    if len({a for a, _b in out}) != len(out) or len(out) == 1:
        raise ValueError("two different points at least")
    return sorted(out)


def sensor_value(p, mv):
    """What a sensor measures, from the mV read by the board."""
    mv = mv * p["divider"]
    try:
        pts = points(p["points"])
    except ValueError:
        pts = []
    if pts:                                              # between the points, and straight on outside
        k = next((i for i in range(1, len(pts) - 1) if mv <= pts[i][0]), len(pts) - 1)
        (a, va), (b, vb) = pts[k - 1], pts[k]
        return va + (mv - a) * (vb - va) / (b - a)
    return mv / p["slope"] + p["zero"] if p["slope"] else p["zero"]


def sensor_mv(p, value):
    """The voltage for a value (straight line): to try the alarms."""
    return (value - p["zero"]) * p["slope"] / p["divider"]


def swr(fwd_dbm, ref_dbm):
    """(SWR, return loss dB) from the two powers."""
    rl = fwd_dbm - ref_dbm
    g = 10 ** (-rl / 20)
    return ((1 + g) / (1 - g) if g < 0.999 else 999.0), rl


def line_power(profile, bid, dbm):
    """(power on the line, "fwd" | "ref" | "") seen by sensor bid: back through cables and attenuators to the coupler."""
    at = {b["id"]: b for b in profile["blocks"]}
    here = (bid, "in")
    for _ in range(20):
        c = next((c for c in profile["cables"] if list(here) in (c["a"], c["b"])), None)
        if c is None:
            return dbm, ""
        there = tuple(c["b"] if list(here) == c["a"] else c["a"])
        dbm += c["loss"]
        b = at[there[0]]
        if b["type"] == "coupler" and there[1] in ("fwd", "ref"):
            return dbm + b["p"][there[1]], there[1]
        if b["type"] not in PASSIVE:
            return dbm, ""
        g = through(b, there[1], 0.0, True, None, True)[0]
        dbm -= g[1]
        here = (b["id"], g[0])
    return dbm, ""


def measures(profile, mv):
    """{id: {"value", "unit", "line", "side", "alarm"}} and {coupler id: (fwd, ref, SWR, return loss)}. mv = {sensor id: mV}."""
    out, lines = {}, {}
    for b in profile["blocks"]:
        if b["type"] != "sensor" or mv.get(b["id"]) is None:
            continue
        p = b["p"]
        v = sensor_value(p, mv[b["id"]])
        r = {"value": v, "unit": p["unit"], "line": None, "side": "", "alarm": False}
        if p["unit"] == "dBm":
            r["line"], r["side"] = line_power(profile, b["id"], v)
            if r["side"]:
                c = coupler_of(profile, b["id"])
                lines.setdefault(c, {})[r["side"]] = r["line"]
        r["alarm"] = bool(p["alarm"]) and (r["line"] if r["line"] is not None else v) > p["alarm"]
        out[b["id"]] = r
    return out, {c: (x["fwd"], x["ref"], *swr(x["fwd"], x["ref"])) for c, x in lines.items() if len(x) == 2}


def alarms(profile, mv, on_air):
    """[(text, stops the TX)] of the sensors above their alarm and of the SWR, which has a meaning only on the air."""
    vals, lines = measures(profile, mv)
    out = []
    for b in profile["blocks"]:
        v = vals.get(b["id"])
        if v and v["alarm"]:
            x = v["line"] if v["line"] is not None else v["value"]
            out.append((f"{b['name']}: {x:.1f} {v['unit']} > {b['p']['alarm']:g}", b["p"]["stop"]))
        if b["id"] in lines and on_air and b["p"]["swr_max"] and lines[b["id"]][2] > b["p"]["swr_max"]:
            out.append((f"{b['name']}: SWR {lines[b['id']][2]:.1f} > {b['p']['swr_max']:g}", b["p"]["stop"]))
    return out


def coupler_of(profile, bid):
    at = {b["id"]: b for b in profile["blocks"]}
    seen, todo = set(), [bid]
    while todo:
        x = todo.pop()
        seen.add(x)
        if at[x]["type"] == "coupler":
            return x
        if x == bid or at[x]["type"] in PASSIVE:
            todo += [q[0] for c in profile["cables"] for o, q in ((c["a"], c["b"]), (c["b"], c["a"])) if o[0] == x and q[0] not in seen]
    return ""


# --- starting profiles ------------------------------------------------------------------------------------------------
def build(name, blocks, cables):
    """blocks: [(id, model name, x, y, {changes}, name or "")]"""
    by = {x["name"]: x for x in MODELS}
    p = {"name": name, "blocks": [], "cables": [{"a": a.split("."), "b": b.split("."), "loss": loss} for a, b, loss in cables]}
    for bid, model, x, y, change, title in blocks:
        b = copy.deepcopy(by[model])
        b.pop("source")
        flags = {k: True for k in ("flip", "turn") if change.get(k)}
        b["p"].update({k: v for k, v in change.items() if k not in flags})
        b.update(flags)
        p["blocks"].append({**b, "id": bid, "x": x, "y": y, "name": title or b["name"]})
    return clean_profile(p)


_TAIL = [("lna", "RX preamplifier (LNA)", 560, 330, {}, "LNA RX"), ("rel", "SPINNER coax relay", 860, 150, {}, "SPINNER")]
STARTS = {
    "DIRECT": lambda: build("DIRECT", [
        ("sdr", "ADALM-Pluto", 40, 130, {}, ""), ("drv", "TX driver", 300, 60, {}, "LNA TX"), ("pa", "Power amplifier (PA)", 560, 60, {"max_in": 23.0}, "PA"), *_TAIL,
        ("cpl", "Directional coupler 30 dB", 1120, 150, {}, ""), ("ant", "Yagi", 1400, 150, {}, "")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "pa.in", .3), ("pa.out", "rel.tx", .2), ("rel.rx", "lna.out", .2), ("lna.in", "sdr.rx", .5),
         ("rel.com", "cpl.in", .1), ("cpl.out", "ant.ant", 1.0)]),
    "TRANSVERTER": lambda: build("TRANSVERTER", [
        ("sdr", "ADALM-Pluto", 40, 130, {"level": -3.0}, ""), ("drv", "IF driver 2 W", 300, 60, {"max_out": 30.0, "gain": 30.0}, "IF DRIVER"),
        ("rel", "SPINNER coax relay", 560, 130, {}, "SPINNER"), ("trv", "SG-Lab TR-2300 (13 cm, IF 70 cm)", 820, 130, {}, "SG-Lab TR-2300"),
        ("pa", "PA with internal relay", 1090, 130, {}, "PA 13 cm"), ("ant", "Yagi", 1400, 130, {}, "")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "rel.tx", .2), ("sdr.rx", "rel.rx", .5), ("rel.com", "trv.if", .2), ("trv.rf", "pa.in", .3), ("pa.out", "ant.ant", 1.0)]),
    "UPCONVERTER + LNB": lambda: build("UPCONVERTER + LNB", [
        ("sdr", "ADALM-Pluto", 40, 150, {"level": -3.0}, ""), ("drv", "IF driver 2 W", 300, 60, {"max_out": 33.0, "gain": 30.0}, "IF DRIVER"),
        ("upc", "DX Patrol Mk4 (QO-100, IF 70 cm)", 560, 60, {}, "DX Patrol Mk4"), ("pa", "Power amplifier (PA)", 840, 60, {"max_in": 24.0, "gain": 20.0}, "PA 13 cm"),
        ("bias", "Bias-tee", 560, 330, {}, ""), ("lnb", "LNB QO-100 9750", 840, 330, {}, "LNB"), ("ant", "Dish with TX feed and LNB", 1140, 150, {}, "")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "upc.if", .2), ("upc.rf", "pa.in", .2), ("pa.out", "ant.tx", 1.0), ("sdr.rx", "bias.in", .3), ("bias.out", "lnb.if", 3.0),
         ("lnb.rf", "ant.rx", 0.0)]),
    "LNB ONLY": lambda: build("LNB ONLY", [
        ("sdr", "SDR RX", 40, 130, {}, ""), ("bias", "Bias-tee", 320, 130, {}, ""), ("lnb", "LNB QO-100 9750", 600, 130, {}, "LNB"), ("ant", "Dish with one feed", 880, 130, {}, "")],
        [("sdr.rx", "bias.in", .3), ("bias.out", "lnb.if", 3.0), ("lnb.rf", "ant.ant", 0.0)]),
    "QO-100 WB + NB, TWO RECEIVERS": lambda: build("QO-100 WB + NB, TWO RECEIVERS", [
        ("sdr", "ADALM-Pluto", 40, 60, {}, "PLUTO TX + RX"), ("drv", "TX driver", 300, 60, {}, "DRIVER"),
        ("bpf", "Band-pass filter", 560, 60, {"f_low": 2390.0, "f_high": 2420.0}, "BPF 13 cm"), ("pa", "Power amplifier (PA)", 820, 60, {"max_in": 23.0}, "PA 13 cm"),
        ("cpl", "Directional coupler 30 dB", 1080, 60, {"swr_max": 2.0, "stop": True}, "COUPLER"), ("ant", "Dish with TX feed and LNB", 1560, 40, {}, "DISH"),
        ("a1", "Attenuator 10 dB", 820, 210, {"flip": True}, "PAD FWD"), ("s1", "AD8318 (1 MHz–8 GHz)", 560, 210, {"flip": True}, "AD8318 FWD"),
        ("a2", "Attenuator 10 dB", 820, 345, {"flip": True}, "PAD REF"), ("s2", "AD8318 (1 MHz–8 GHz)", 560, 345, {"flip": True}, "AD8318 REF"),
        ("two", "2-way splitter", 300, 480, {"flip": True}, ""), ("rx2", "SDR RX", 40, 560, {}, "SECOND RECEIVER"), ("bias", "Bias-tee", 560, 490, {}, ""),
        ("line", "Coax line 10 m", 820, 490, {}, "IF LINE"), ("lnb", "LNB QO-100 9750", 1080, 490, {}, "LNB"), ("t", "LM35 temperature", 1560, 420, {"alarm": 70.0, "stop": True}, "PA TEMPERATURE")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "bpf.in", .2), ("bpf.out", "pa.in", .2), ("pa.out", "cpl.in", .2), ("cpl.out", "ant.tx", .8),
         ("cpl.fwd", "a1.in", .1), ("a1.out", "s1.in", 0.0), ("cpl.ref", "a2.in", .1), ("a2.out", "s2.in", 0.0),
         ("ant.rx", "lnb.rf", 0.0), ("lnb.if", "line.out", .2), ("line.in", "bias.out", .2), ("bias.in", "two.com", .2), ("two.a", "sdr.rx", .3), ("two.b", "rx2.rx", .3)]),
    "TROPO, TWO RELAYS AND PROTECTED LNA": lambda: build("TROPO, TWO RELAYS AND PROTECTED LNA", [
        ("sdr", "ADALM-Pluto", 40, 200, {}, ""), ("drv", "TX driver", 300, 60, {}, "DRIVER"), ("bpf", "Band-pass filter", 560, 60, {}, "BPF TX"),
        ("pa", "Power amplifier (PA)", 820, 60, {"max_in": 23.0}, "PA"), ("bpr", "Band-pass filter", 300, 340, {}, "BPF RX"),
        ("lna", "RX preamplifier (LNA)", 560, 340, {}, "LNA"), ("rel2", "Coax relay", 820, 320, {"flip": True}, "RELAY 2 (LNA)"),
        ("dl", "Dummy load", 1080, 440, {}, "50 Ω LOAD"), ("rel", "SPINNER coax relay", 1120, 150, {}, "RELAY 1 (ANTENNA)"),
        ("cpl", "Directional coupler 30 dB", 1390, 150, {}, ""), ("ant", "Yagi", 1660, 150, {}, "")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "bpf.in", .2), ("bpf.out", "pa.in", .2), ("pa.out", "rel.tx", .2), ("rel.com", "cpl.in", .1), ("cpl.out", "ant.ant", 1.0),
         ("rel.rx", "rel2.rx", .1), ("rel2.tx", "dl.in", .1), ("rel2.com", "lna.out", .1), ("lna.in", "bpr.out", .2), ("bpr.in", "sdr.rx", .3)]),
    "TRANSVERTER 23 cm, MASTHEAD LNA": lambda: build("TRANSVERTER 23 cm, MASTHEAD LNA", [
        ("sdr", "ADALM-Pluto", 40, 130, {"level": -3.0}, ""), ("drv", "IF driver 2 W", 300, 60, {"max_out": 30.0, "gain": 30.0}, "IF DRIVER"),
        ("rel", "Coax relay", 560, 130, {}, "IF RELAY"), ("trv", "SG-Lab TR-1300 (23 cm, IF 2 m)", 820, 130, {}, "SG-Lab TR-1300"),
        ("pa", "PA with internal relay", 1080, 130, {}, "PA 23 cm"), ("line", "Coax line 10 m", 1080, 330, {"flip": True}, "LINE TO THE MAST"),
        ("lna", "Masthead preamplifier with relay", 820, 330, {"flip": True}, "MASTHEAD LNA"), ("ant", "Yagi", 560, 330, {"flip": True}, "YAGI 23 cm")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "rel.tx", .2), ("sdr.rx", "rel.rx", .5), ("rel.com", "trv.if", .2), ("trv.rf", "pa.in", .3), ("pa.out", "line.in", .3),
         ("line.out", "lna.in", .2), ("lna.out", "ant.ant", .2)]),
    "SATELLITE 2 m UP / 70 cm DOWN": lambda: build("SATELLITE 2 m UP / 70 cm DOWN", [
        ("sdr", "ADALM-Pluto", 40, 170, {}, ""), ("drv", "TX driver", 300, 60, {}, "DRIVER 2 m"), ("pa", "Power amplifier (PA)", 560, 60, {"max_in": 23.0}, "PA 2 m"),
        ("lpf", "Band-pass filter", 820, 60, {"f_low": 144.0, "f_high": 146.0, "reject": 70.0}, "FILTER 2 m"), ("a1", "Yagi", 1080, 60, {"gain": 11.0}, "YAGI 2 m"),
        ("bpf", "Band-pass filter", 560, 300, {"f_low": 430.0, "f_high": 440.0, "reject": 60.0}, "FILTER 70 cm"), ("lna", "RX preamplifier (LNA)", 820, 300, {}, "LNA 70 cm"),
        ("a2", "Yagi", 1080, 300, {"gain": 15.0}, "YAGI 70 cm")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "pa.in", .2), ("pa.out", "lpf.in", .2), ("lpf.out", "a1.ant", 1.0), ("sdr.rx", "bpf.in", .5), ("bpf.out", "lna.in", .2),
         ("lna.out", "a2.ant", .5)]),
    "HF, PA AND FIVE ANTENNAS": lambda: build("HF, PA AND FIVE ANTENNAS", [
        ("sdr", "HackRF One", 40, 250, {}, "HF TRANSMITTER"), ("drv", "TX driver", 300, 120, {"gain": 30.0, "max_out": 30.0}, "HF DRIVER"),
        ("rel", "Coax relay", 560, 250, {}, "TX / RX RELAY"), ("pa", "PA with internal relay", 820, 250, {}, "HF PA"), ("lpf", "Band-pass filter", 1080, 250, {}, "LOW-PASS FILTER"),
        ("cpl", "Directional coupler 30 dB", 1340, 250, {"swr_max": 3.0, "stop": True}, "SWR"), ("sel", "Antenna selector, 4 ways", 1620, 190, {"ways": 6.0, "max_in": 50.0}, "ANTENNA SWITCH"),
        ("a1", "Yagi", 1940, 20, {"gain": 7.0}, "YAGI 10 / 20 m"), ("a2", "Yagi", 1940, 150, {"gain": 7.0}, "YAGI 15 m"), ("a3", "Yagi", 1940, 280, {"gain": 8.0}, "YAGI 6 m"),
        ("a4", "Yagi", 1940, 410, {"gain": 2.0}, "DIPOLE 40 / 80 m"), ("a5", "Yagi", 1940, 540, {"gain": 0.0}, "VERTICAL 160 m"), ("dl", "Dummy load", 1620, 560, {}, "")],
        [("sdr.tx", "drv.in", .2), ("drv.out", "rel.tx", .2), ("sdr.rx", "rel.rx", .2), ("rel.com", "pa.in", .1), ("pa.out", "lpf.in", .1), ("lpf.out", "cpl.in", .1),
         ("cpl.out", "sel.com", .1), ("sel.1", "a1.ant", .5), ("sel.2", "a2.ant", .5), ("sel.3", "a3.ant", .7), ("sel.4", "a4.ant", .3), ("sel.5", "a5.ant", .2), ("sel.6", "dl.in", .1)]),
    "23 cm + 13 cm, TWO CHAINS": lambda: build("23 cm + 13 cm, TWO CHAINS", [
        ("sdr", "ADALM-Pluto", 40, 180, {}, ""), ("st", "Antenna selector, 4 ways", 300, 60, {"ways": 2.0}, "TX BAND"), ("sr", "Antenna selector, 4 ways", 300, 250, {"ways": 2.0}, "RX BAND"),
        ("d1", "TX driver", 640, 20, {}, "DRIVER 23 cm"), ("p1", "Power amplifier (PA)", 900, 20, {"max_in": 23.0}, "PA 23 cm"), ("l1", "RX preamplifier (LNA)", 900, 180, {}, "LNA 23 cm"),
        ("r1", "SPINNER coax relay", 1180, 90, {}, "RELAY 23 cm"), ("a1", "Yagi", 1460, 90, {"gain": 18.0}, "YAGI 23 cm"),
        ("d2", "TX driver", 640, 500, {}, "DRIVER 13 cm"), ("p2", "Power amplifier (PA)", 900, 500, {"max_in": 23.0}, "PA 13 cm"), ("l2", "RX preamplifier (LNA)", 900, 340, {}, "LNA 13 cm"),
        ("r2", "SPINNER coax relay", 1180, 410, {"turn": True}, "RELAY 13 cm"), ("a2", "Dish with one feed", 1460, 410, {}, "DISH 13 cm")],
        [("sdr.tx", "st.com", .2), ("sdr.rx", "sr.com", .2), ("st.1", "d1.in", .2), ("d1.out", "p1.in", .2), ("p1.out", "r1.tx", .2), ("r1.rx", "l1.out", .2), ("l1.in", "sr.1", .3),
         ("r1.com", "a1.ant", 1.0), ("st.2", "d2.in", .2), ("d2.out", "p2.in", .2), ("p2.out", "r2.tx", .2), ("r2.rx", "l2.out", .2), ("l2.in", "sr.2", .3), ("r2.com", "a2.ant", 1.0)]),
    "RELAY A-B-C-D, PROTECTED LNA": lambda: build("RELAY A-B-C-D, PROTECTED LNA", [
        ("sdr", "ADALM-Pluto", 40, 190, {}, ""), ("lna", "RX preamplifier (LNA)", 560, 60, {}, "LNA"), ("drv", "TX driver", 300, 320, {}, "DRIVER"),
        ("pa", "Power amplifier (PA)", 560, 320, {"max_in": 23.0}, "PA"), ("rel", "SPINNER relay A-B-C-D", 860, 180, {"flip": True}, "SPINNER A-B-C-D"),
        ("met", "Wattmeter", 1140, 60, {"shows": "power and SWR"}, "WATT + SWR"), ("ant", "Yagi", 1420, 90, {"swr": 1.3}, ""), ("dl", "Dummy load 100 W", 1140, 330, {}, "50 Ω LOAD")],
        [("sdr.rx", "lna.in", .5), ("lna.out", "rel.c", .2), ("sdr.tx", "drv.in", .3), ("drv.out", "pa.in", .2), ("pa.out", "rel.d", .2), ("rel.a", "met.in", .1),
         ("met.out", "ant.ant", 1.0), ("rel.b", "dl.in", .1)]),
    "MEASURING BENCH: PA UNDER TEST": lambda: build("MEASURING BENCH: PA UNDER TEST", [
        ("sdr", "ADALM-Pluto", 40, 80, {}, ""), ("drv", "TX driver", 300, 80, {}, "DRIVER"), ("pa", "Power amplifier (PA)", 560, 80, {"max_in": 23.0}, "PA UNDER TEST"),
        ("met", "Daiwa CN-801G", 820, 40, {}, ""), ("cpl", "Directional coupler 40 dB", 1080, 80, {}, "COUPLER 40 dB"), ("dl", "Dummy load 100 W", 1340, 80, {"swr": 1.1}, ""),
        ("pad", "Attenuator 10 dB", 1080, 290, {}, ""), ("sa", "Spectrum analyzer", 1340, 260, {}, "ANALYZER 1"), ("prb", "Near-field probe H (loop)", 560, 320, {"near": "pa"}, "PROBE ON THE PA"),
        ("sb", "tinySA Ultra", 820, 290, {}, ""), ("amp", "Clamp ammeter", 300, 320, {"near": "pa"}, "PA CURRENT")],
        [("sdr.tx", "drv.in", .3), ("drv.out", "pa.in", .2), ("pa.out", "met.in", .2), ("met.out", "cpl.in", .1), ("cpl.out", "dl.in", .1), ("cpl.fwd", "pad.in", .1),
         ("pad.out", "sa.in", .2), ("prb.out", "sb.in", .2)]),
    "MEASURING BENCH: RECEIVER AND ANTENNA": lambda: build("MEASURING BENCH: RECEIVER AND ANTENNA", [
        ("gen", "Signal generator", 40, 60, {"freq": 1296.0}, ""), ("pad", "Attenuator 30 dB", 300, 60, {}, ""), ("lna", "RX preamplifier (LNA)", 560, 60, {"active": "always"}, "LNA UNDER TEST"),
        ("sa", "Spectrum analyzer", 820, 40, {}, ""), ("vna", "Antenna analyzer", 40, 300, {"f_high": 1500.0}, ""), ("line", "Coax line 10 m", 300, 300, {}, ""), ("ant", "Yagi", 560, 300, {}, "ANTENNA UNDER TEST")],
        [("gen.out", "pad.in", .2), ("pad.out", "lna.in", .1), ("lna.out", "sa.in", .1), ("vna.p1", "line.in", .1), ("line.out", "ant.ant", .1)]),
    "EMPTY": lambda: clean_profile({"name": "EMPTY"}),
}


SIMPLE = ("DIRECT", "TRANSVERTER", "UPCONVERTER + LNB", "LNB ONLY")


def relays_for(profile):
    """v0.80.0: the outputs this diagram needs, in the right order (preamplifiers off, relays, converters, amplifiers on), without a port:
    (relay setup, {block id: name of its output})."""
    outs, names, used = [], {}, set()

    def add(b, role, on, off):
        name, i = b["name"][:24], 2
        while name in used:
            name, i = f"{b['name'][:21]} {i}", i + 1
        used.add(name)
        names[b["id"]] = name
        outs.append({"name": name, "role": role, "on_ms": on, "off_ms": off})
    amp = [b for b in profile["blocks"] if b["type"] == "amp"]
    conv = [b for b in profile["blocks"] if b["type"] in ("transverter", "upconverter")]
    for b in (b for b in amp if b["p"]["active"] == "rx"):
        add(b, "rx", 0, 180)
    for b in (b for b in profile["blocks"] if b["type"] in ("relay", "transfer")):
        add(b, "tx", 60, 120)
    for b in conv:
        add(b, "tx", 120, 60)
    for b in (b for b in amp if b["p"]["active"] == "tx"):
        add(b, "tx", 180, 0)
    last = max([o["on_ms"] for o in outs], default=0)
    gap = max([60] + [120 + b["p"]["ptt_ms"] - last for b in conv])
    return {"rf_gap_ms": int(gap), "outputs": outs}, names


# --- files to share ---------------------------------------------------------------------------------------------------
FILE_KIND = "pd4pdx-station"


def export(d, names=None):
    """Text of a file with profiles and models: no keys of the boards, no addresses, no relay setups."""
    profiles = {k: copy.deepcopy(v) for k, v in d["profiles"].items() if names is None or k in names}
    for p in profiles.values():
        for b in p["blocks"]:
            if b["type"] == "sensor":
                b["p"]["board"] = ""
    return json.dumps({"kind": FILE_KIND, "v": VERSION, "profiles": profiles, "models": d["models"]}, indent=1, ensure_ascii=False)


def import_text(d, text):
    """Adds what the file has; a name already used gets a number. Returns (profiles, models) added."""
    got = json.loads(text)
    if not isinstance(got, dict) or got.get("kind") != FILE_KIND:
        raise ValueError("not a file of profiles and models")
    got = clean_file(got)
    added = []
    for name, p in got["profiles"].items():
        new, i = name, 2
        while new in d["profiles"]:
            new, i = f"{name[:35]} {i}", i + 1
        d["profiles"][new] = {**p, "name": new}
        added.append(new)
    models = [x for x in got["models"] if x not in d["models"]]
    d["models"] += models
    return added, len(models)
