"""Full-band views for the spectrum strip (IZ7PDX edition): 13 cm and 6 cm, segments of the IARU Region 1 plans
(indicative: always check your national band plan and licence). Frequencies in MHz."""

# board -> bands it can transmit on (the firmware refuses anything else as well)
BOARD_BANDS = {
    "esp32c3": ((2300., 2450.),),
    "esp32s3": ((2300., 2450.),),
    "esp32c5": ((2300., 2450.), (5650., 5850.)),
    # v0.56.0 (the user, 29/12): DVB-S2 on every terrestrial band from 4 m to 3 cm (3 cm = 3rd harmonic, harmonic.py)
    "pluto": ((70., 70.5), (144., 146.), (430., 440.), (1240., 1300.), (2300., 2450.), (3400., 3410.), (5650., 5850.),
              (10000., 10500.)),
    "plutoplus": ((70., 70.5), (144., 146.), (430., 440.), (1240., 1300.), (2300., 2450.), (3400., 3410.),
                  (5650., 5850.), (10000., 10500.)),                                                # v0.72.0
    "hackrf": ((70., 70.5), (144., 146.), (430., 440.), (1240., 1300.), (2300., 2450.), (3400., 3410.),
               (5650., 5850.), (10000., 10500.)),
}
BOARD_LABELS = {"esp32c3": "ESP32-C3 (SP8ESA firmware)", "esp32s3": "ESP32-S3 (ESP32_PDX_DATV firmware)",
                "esp32c5": "ESP32-C5 (13 + 6 cm)", "pluto": "ADALM-Pluto (RX and TX)", "plutoplus": "PLUTO+ (LAN)",
                "hackrf": "HackRF One (TX, 1-6000 MHz)"}
# modulations each firmware supports
BOARD_MODS = {"esp32c3": ("qpsk", "8psk", "16apsk", "32apsk"), "esp32s3": ("qpsk",), "esp32c5": ("qpsk",),
              "pluto": ("qpsk", "8psk", "16apsk", "32apsk"), "plutoplus": ("qpsk", "8psk", "16apsk", "32apsk"),
              "hackrf": ("qpsk", "8psk", "16apsk", "32apsk")}
# symbol rates offered in the SR list [kS/s]; the C5 modulator runs at 40 MS/s with 25..500 kS (66..333 proven on air)
BOARD_RATES = {"esp32c3": (33, 66, 125, 250, 333, 500, 1000), "esp32s3": (33, 66, 125, 250, 333, 500, 1000),
               "esp32c5": (66, 100, 125, 250, 333, 500), "pluto": (25, 33, 66, 125, 250, 333, 500, 1000, 1500, 2000),
               "plutoplus": (25, 33, 66, 125, 250, 333, 500, 1000, 1500, 2000),
               "hackrf": (25, 33, 66, 125, 250, 333, 500, 1000, 1500, 2000)}
BOARD_SR_LIMITS = {"esp32c3": (2000, 1000000), "esp32s3": (10000, 1000000), "esp32c5": (25000, 500000),
                   "pluto": (25000, 2000000), "plutoplus": (25000, 2000000), "hackrf": (25000, 2000000)}

# ESP32-C5 station outputs (firmware_c5/station_seq.c): antenna switch and a 5-relay sequencer, kept on the board
STATION_OUTPUTS = ("PTT IN", "PTT OUT", "PREAMP 1", "PREAMP 2", "EXTRA")
STATION_GPIO_OK = (0, 1, 3, 4, 5, 6, 8, 9, 10, 23, 24, 25)
STATION_DEFAULT = {"ant13": 1, "ant6": 1, "on": 0, "en": 0x1F, "k5tx": 1, "d": [20, 30, 20, 50], "hang": 300, "gpio": [3, 4, 5, 6, 8]}


def station_to_args(st):
    """'STATION' arguments: ant on en k5tx d1 d2 d3 d4 hang g1 g2 g3 g4 g5 (ant: bit 0 = 13 cm on IPEX, bit 1 = 6 cm)."""
    gpio = list(st["gpio"])
    if len(gpio) != 5 or len(set(gpio)) != 5 or any(g not in STATION_GPIO_OK for g in gpio):
        raise ValueError("Station: five different GPIO among " + " ".join(map(str, STATION_GPIO_OK)))
    if len(st["d"]) != 4 or not all(0 <= d <= 1000 for d in st["d"]) or not 0 <= st["hang"] <= 3000:
        raise ValueError("Station: delays 0..1000 ms, return to RX 0..3000 ms")
    vals = [int(bool(st["ant13"])) | int(bool(st["ant6"])) << 1, int(bool(st["on"])), int(st["en"]) & 0x1F, int(bool(st["k5tx"]))] + \
        [int(d) for d in st["d"]] + [int(st["hang"])] + [int(g) for g in gpio]
    return " ".join(map(str, vals))


def station_from_args(text, legacy=False):
    """legacy: settings of v0.5.0/0.5.1, where the first value was one antenna for both bands (1 = IPEX)."""
    try:
        v = [int(x) for x in str(text).split()]
        ant = (3 if v[0] else 0) if legacy else v[0]
        if not 0 <= ant <= 3:
            raise ValueError
        st = {"ant13": ant & 1, "ant6": ant >> 1 & 1, "on": v[1], "en": v[2], "k5tx": v[3], "d": v[4:8], "hang": v[8], "gpio": v[9:14]}
        station_to_args(st)
        return st
    except (ValueError, IndexError):
        return {k: (list(v) if isinstance(v, list) else v) for k, v in STATION_DEFAULT.items()}

VIEWS = {
    "qo100": None,   # the QO-100 WB channel grid (tx_bandplan_widget)
    "13cm": {
        "title": "13 cm · 2300–2450 MHz · click to set TX",
        "low": 2300., "high": 2450., "tick": 10., "step": .25,
        "segments": (
            (2300., 2320., "All modes"),
            (2320., 2322., "NB · EME"),
            (2322., 2390., "All modes · ATV / DATV"),
            (2390., 2400., "Wideband data"),
            (2400., 2410., "QO-100 WB uplink"),
            (2410., 2450., "Satellite"),
        ),
        "markers": ((2375., "Beacon 2375"),),
    },
    "6cm": {
        "title": "6 cm · 5650–5850 MHz · click to set TX",
        "low": 5650., "high": 5850., "tick": 20., "step": .5,
        "segments": (
            (5650., 5668., "Sat uplink · ATV"),
            (5670., 5700., "Digital · wideband"),
            (5700., 5720., "ATV"),
            (5720., 5760., "All modes"),
            (5760., 5762., "NB"),
            (5762., 5790., "All modes"),
            (5790., 5810., "ATV"),
            (5810., 5850., "All modes"),
        ),
        "markers": ((5750., "Beacon 5750"),),
    },
}
# v0.28.0: the amateur bands from 70 MHz, received directly (no LNB). IARU Region 1 segments, indicative and
# simplified: always check your national band plan and licence. narrow_only = no DATV there (RX DSP MONITOR only).
VIEWS["4m"] = {
    "title": "4 m · 70.000–70.500 MHz · click to set TX (DATV up to 333 kS)",
    "low": 70.0, "high": 70.5, "tick": .05, "step": .0005,
    "segments": ((70.000, 70.090, "Beacons"), (70.090, 70.250, "CW · SSB"), (70.250, 70.294, "All modes"),
                 (70.294, 70.500, "FM")),
    "markers": ((70.200, "SSB 70.200"), (70.450, "FM 70.450")),
}
VIEWS["2m"] = {
    "title": "2 m · 144–146 MHz · click to set TX (DATV up to 1000 kS)",
    "low": 144.0, "high": 146.0, "tick": .2, "step": .0005,
    "segments": ((144.000, 144.110, "CW · EME"), (144.110, 144.150, "CW · digital"), (144.150, 144.400, "SSB · CW"),
                 (144.400, 144.490, "Beacons"), (144.500, 144.794, "All modes"), (144.794, 144.990, "Digital · APRS"),
                 (144.990, 145.194, "FM repeater inputs"), (145.194, 145.594, "FM simplex"),
                 (145.594, 145.794, "FM repeater outputs"), (145.800, 146.000, "Satellite")),
    "markers": ((144.050, "CW"), (144.174, "FT8"), (144.300, "SSB"), (144.500, "SSTV"), (144.800, "APRS"),
                (145.500, "FM"), (145.800, "ISS")),
}
VIEWS["70cm"] = {
    "title": "70 cm · 430–440 MHz · click to set TX",
    "low": 430.0, "high": 440.0, "tick": 1.0, "step": .0005,
    "segments": ((430.000, 432.000, "FM · repeaters"), (432.000, 432.100, "CW · EME"), (432.100, 432.400, "SSB · CW"),
                 (432.400, 432.500, "Beacons"), (432.500, 433.000, "All modes"), (433.000, 434.000, "FM · APRS"),
                 (434.000, 435.000, "All modes · ATV"), (435.000, 438.000, "Satellite"),
                 (438.000, 440.000, "All modes · ATV · repeaters")),
    "markers": ((432.050, "CW"), (432.174, "FT8"), (432.200, "SSB"), (433.500, "FM"), (436.000, "SAT")),
}
VIEWS["23cm"] = {
    "title": "23 cm · 1240–1300 MHz · click to set TX",
    "low": 1240.0, "high": 1300.0, "tick": 5.0, "step": .0005,
    "segments": ((1240.0, 1243.25, "All modes"), (1243.25, 1260.0, "ATV · DATV"), (1260.0, 1270.0, "Satellite"),
                 (1270.0, 1290.0, "All modes · ATV"), (1290.0, 1296.0, "FM · repeaters"), (1296.0, 1296.15, "CW"),
                 (1296.15, 1296.8, "SSB"), (1296.8, 1297.0, "Beacons"), (1297.0, 1300.0, "FM · digital")),
    "markers": ((1296.050, "CW"), (1296.200, "SSB")),
}
VIEWS["9cm"] = {
    "title": "9 cm · 3400–3410 MHz · click to set TX",
    "low": 3400.0, "high": 3410.0, "tick": 1.0, "step": .0005,
    "segments": ((3400.0, 3400.1, "CW · EME"), (3400.1, 3400.4, "SSB"), (3400.4, 3401.0, "Beacons"),
                 (3401.0, 3410.0, "All modes")),
    "markers": ((3400.100, "SSB"),),
}
VIEWS["3cm"] = {                               # v0.56.0: received through the LNB, TX on the 3rd harmonic or fundamental
    "title": "3 cm · 10000–10500 MHz · RX through the LNB · TX 3rd harmonic or fundamental (SETTINGS)",
    "low": 10000.0, "high": 10500.0, "tick": 50.0, "step": .0005,
    "segments": ((10000.0, 10150.0, "All modes · ATV"), (10150.0, 10250.0, "All modes"),
                 (10250.0, 10350.0, "ATV · DATV"), (10350.0, 10368.0, "All modes"), (10368.0, 10370.0, "Narrow · EME"),
                 (10370.0, 10450.0, "All modes · DATV"), (10450.0, 10500.0, "Satellite")),
    "markers": ((10368.2, "10368 narrow · beacons"),),
}

# QO-100 NB transponder (AMSAT-DL bandplan, indicative): uplink 2400.000-2400.500, downlink = uplink + 8089.5 MHz.
# Narrow signals only: DATV (>= 10 kS/s, tens of kHz) is not allowed there; CW, SSB, FT8, SSTV... in a future version.
NB_OFFSET = 8089.5
NB_MAX_BANDWIDTH_HZ = 2700


def _nb(dl_low, dl_high, label):
    return (round(dl_low - NB_OFFSET, 6), round(dl_high - NB_OFFSET, 6), label)


VIEWS["qo100nb"] = {
    "title": "QO-100 NB · 2400.000–2400.500 MHz · narrow signals only",
    "low": 2400.0, "high": 2400.5, "tick": .05, "step": .0005, "dl_offset": NB_OFFSET, "narrow_only": True,
    "segments": (
        _nb(10489.500, 10489.505, "Beacon CW"),
        _nb(10489.505, 10489.540, "CW"),
        _nb(10489.540, 10489.580, "NB digital · FT8"),
        _nb(10489.580, 10489.650, "Digital"),
        _nb(10489.650, 10489.745, "SSB"),
        _nb(10489.745, 10489.755, "Beacon BPSK"),
        _nb(10489.755, 10489.850, "SSB"),
        _nb(10489.850, 10489.990, "Mixed · experimental"),
        _nb(10489.990, 10490.000, "Beacon"),
    ),
    "markers": ((round(10489.540 - NB_OFFSET, 6), "FT8"), (round(10489.750 - NB_OFFSET, 6), "BPSK beacon")),
}


# v0.60.0 (phase E): HF / MF / LF / VLF environment (quick key HF on the band row, F9). IARU Region 1 band plan,
# simplified and indicative: check your national plan and licence. Received directly (SDRplay down to 1 kHz, HackRF
# from 1 MHz). TX on HF with an SDR (HackRF from 1 MHz) only through a LOW-PASS FILTER (harmonics).
def _hf(key, title, low, high, tick, segments, markers=()):
    VIEWS[key] = {"title": title, "low": low, "high": high, "tick": tick, "step": .00001,
                  "segments": segments, "markers": markers}


_hf("vlf", "VLF · 3–30 kHz · listening (SAQ 17.2 kHz, Alpha, time signals)", 0.003, 0.030, 0.003,
    ((0.003, 0.009, "Natural radio"), (0.009, 0.030, "VLF stations · time signals")),
    ((0.0172, "SAQ 17.2"),))
_hf("2200m", "2200 m · 135.7–137.8 kHz", 0.1357, 0.1378, 0.0005,
    ((0.1357, 0.1378, "CW · QRSS · digital")), ((0.1373, "WSPR"),))
_hf("630m", "630 m · 472–479 kHz", 0.472, 0.479, 0.001,
    ((0.472, 0.475, "CW"), (0.475, 0.479, "CW · digital")), ((0.4742, "FT8"), (0.4756, "WSPR")))
_hf("160m", "160 m · 1810–2000 kHz", 1.810, 2.000, 0.02,
    ((1.810, 1.838, "CW"), (1.838, 1.843, "Digital"), (1.843, 2.000, "SSB · CW")),
    ((1.840, "FT8"), (1.850, "SSB")))
_hf("80m", "80 m · 3500–3800 kHz", 3.500, 3.800, 0.025,
    ((3.500, 3.570, "CW"), (3.570, 3.600, "Digital"), (3.600, 3.800, "SSB · CW")),
    ((3.573, "FT8"), (3.735, "SSTV"), (3.760, "SSB")))
_hf("60m", "60 m · 5351.5–5366.5 kHz", 5.3515, 5.3665, 0.0025,
    ((5.3515, 5.354, "CW · digital"), (5.354, 5.366, "USB"), (5.366, 5.3665, "Weak signals")),
    ((5.357, "FT8"),))
_hf("40m", "40 m · 7000–7200 kHz", 7.000, 7.200, 0.02,
    ((7.000, 7.040, "CW"), (7.040, 7.060, "Digital"), (7.060, 7.200, "SSB · CW")),
    ((7.074, "FT8"), (7.165, "SSTV"), (7.100, "SSB")))
_hf("30m", "30 m · 10100–10150 kHz", 10.100, 10.150, 0.005,
    ((10.100, 10.130, "CW"), (10.130, 10.150, "Digital")), ((10.136, "FT8"), (10.1476, "APRS")))
_hf("20m", "20 m · 14000–14350 kHz", 14.000, 14.350, 0.025,
    ((14.000, 14.070, "CW"), (14.070, 14.112, "Digital"), (14.112, 14.350, "SSB · CW")),
    ((14.074, "FT8"), (14.230, "SSTV"), (14.200, "SSB")))
_hf("17m", "17 m · 18068–18168 kHz", 18.068, 18.168, 0.01,
    ((18.068, 18.095, "CW"), (18.095, 18.111, "Digital"), (18.111, 18.168, "SSB · CW")), ((18.100, "FT8"),))
_hf("15m", "15 m · 21000–21450 kHz", 21.000, 21.450, 0.05,
    ((21.000, 21.070, "CW"), (21.070, 21.151, "Digital"), (21.151, 21.450, "SSB · CW")),
    ((21.074, "FT8"), (21.340, "SSTV")))
_hf("12m", "12 m · 24890–24990 kHz", 24.890, 24.990, 0.01,
    ((24.890, 24.915, "CW"), (24.915, 24.940, "Digital"), (24.940, 24.990, "SSB · CW")), ((24.915, "FT8"),))
_hf("10m", "10 m · 28.0–29.7 MHz", 28.000, 29.700, 0.1,
    ((28.000, 28.070, "CW"), (28.070, 28.190, "Digital"), (28.190, 28.300, "Beacons"), (28.300, 29.100, "SSB · CW"),
     (29.100, 29.300, "All modes"), (29.300, 29.510, "Satellite"), (29.510, 29.700, "FM · repeaters")),
    ((28.074, "FT8"), (28.680, "SSTV"), (29.600, "FM")))
_hf("6m", "6 m · 50–52 MHz", 50.000, 52.000, 0.1,
    ((50.000, 50.100, "CW · beacons"), (50.100, 50.300, "SSB · CW"), (50.300, 50.400, "Digital"),
     (50.400, 50.500, "Beacons"), (50.500, 52.000, "All modes · FM")),
    ((50.313, "FT8"), (50.150, "SSB"), (51.510, "FM")))
HF_ORDER = ("vlf", "2200m", "630m", "160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m")
HF_KEYS = {"vlf": "VLF", "2200m": "2200 m", "630m": "630 m", "160m": "160 m", "80m": "80 m", "60m": "60 m",
           "40m": "40 m", "30m": "30 m", "20m": "20 m", "17m": "17 m", "15m": "15 m", "12m": "12 m", "10m": "10 m",
           "6m": "6 m"}

# official beacon of the band: TX frequency set when that spectrum view is chosen in the settings
VIEW_BEACON = {"13cm": 2375.0, "6cm": 5750.0}
# ranges of the QO-100 views (WB: the channel grid of tx_bandplan_widget)
VIEW_RANGE = {"qo100": (2401.0, 2410.0), "qo100nb": (2400.0, 2400.5), "13cm": (2300.0, 2450.0), "6cm": (5650.0, 5850.0)}
for _k in ("4m", "2m", "70cm", "23cm", "9cm", "3cm") + HF_ORDER:
    VIEW_RANGE[_k] = (VIEWS[_k]["low"], VIEWS[_k]["high"])

# v0.28.0: band selector order, key labels, and what each device covers (MHz)
BAND_ORDER = ("4m", "2m", "70cm", "23cm", "13cm", "9cm", "6cm", "3cm", "qo100", "qo100nb")
BAND_KEYS = {"4m": "4 m", "2m": "2 m", "70cm": "70 cm", "23cm": "23 cm", "13cm": "13 cm", "9cm": "9 cm",
             "6cm": "6 cm", "3cm": "3 cm", "qo100": "QO100 WB", "qo100nb": "QO100 NB"}
BAND_KEYS.update(HF_KEYS)
LNB_VIEWS = ("qo100", "qo100nb", "3cm")     # v0.56.0: received through the LNB (3 cm: IF = f - LNB LO, 10368 -> 618)
DATV_MAX_SR = {"4m": 333000, "2m": 1000000}  # the occupied band (SR x 1.35) must stay inside these small bands
QO100_VIEWS = ("qo100", "qo100nb")          # received through the LNB (downlink 10 GHz), uplink 2400-2410
QO100_UPLINK = (2400.0, 2410.0)
RX_RANGES = {"rtl": ((24.0, 1766.0),), "pluto": ((70.0, 6000.0),), "plutoplus": ((70.0, 6000.0),), "sdrplay": ((0.001, 2000.0),),
             "hackrf": ((1.0, 6000.0),), "sim": ((0.0, 1e6),), "esp32c5": ((2300.0, 2450.0),)}
TX_RANGES = {"esp32c3": ((2300.0, 2450.0),), "esp32s3": ((2300.0, 2450.0),),
             "esp32c5": ((2300.0, 2450.0), (5650.0, 5850.0)), "pluto": ((70.0, 6000.0),), "plutoplus": ((70.0, 6000.0),),
             "hackrf": ((1.0, 6000.0),)}
SDR_TX = ("pluto", "plutoplus", "hackrf")


def span_of(ranges):
    return sum(b - a for a, b in ranges)


def covers(ranges, low, high):
    return any(a <= low and high <= b for a, b in ranges)


MEASURED = {}                                # v0.74.0: tuning range told by the board itself (a stock Pluto: 325-3800 MHz)
LNB_LO = 9750.0


def limits(table, kind):
    """Ranges of a device, cut to what the connected board says of itself."""
    r = table.get(kind, ())
    m = MEASURED.get(kind)
    return tuple((max(a, m[0]), min(b, m[1])) for a, b in r if min(b, m[1]) > max(a, m[0])) if m else r


def rx_reaches(kind, low, high, lnb_lo=LNB_LO):
    """True when the receiver tunes low..high (MHz): directly, or at the IF of the LNB above 10 GHz (LNB always on)."""
    import converters
    c = converters.overlap("rx", low, high) if kind != "sim" else None
    if c:                                        # v0.76.0: the receiver works at the IF of the converter
        lo = c[0]["rx"]["lo"]
        return covers(limits(RX_RANGES, kind), c[1] - lo, c[2] - lo)
    if low >= 10000.0 and kind != "sim":
        lo = lnb_lo if 0 < lnb_lo < low else LNB_LO
        low, high = low - lo, high - lo
    return covers(limits(RX_RANGES, kind), low, high)


def receivers_for(low, high, lnb_lo=LNB_LO):
    """Receivers of the RX tiles that tune low..high."""
    return [k for k in ("rtl", "pluto", "plutoplus", "sdrplay", "hackrf") if rx_reaches(k, low, high, lnb_lo)]


def _tx_if(ranges, low, high):
    """v0.76.0: TX through a converter: does the SDR reach its IF? None = no converter in low..high (direct)."""
    import converters
    c = converters.overlap("tx", low, high)
    return covers(ranges, c[1] - c[0]["tx"]["lo"], c[2] - c[0]["tx"]["lo"]) if c else None


def band_access(view, rx_kind, tx_board, lnb_lo=LNB_LO, tx_enabled=True):
    """(rx_ok, tx_ok) of a band. RX = ONLY the chosen RX receiver (v0.74.0, the user, 31/12: "with the RTL no green lamp
    above 23 cm"; until then a TX SDR counted as a receiver too). QO-100 and 3 cm: RX at the IF of the LNB; TX of the
    QO-100 on the 13 cm uplink, of 3 cm on the 3rd harmonic. tx_enabled: False = the transmitter is switched off."""
    tx_r = limits(TX_RANGES, tx_board) if tx_enabled else ()
    if view in QO100_VIEWS:
        dl = (10490.0, 10500.0) if view == "qo100" else (10489.5, 10490.0)
        up = QO100_UPLINK if view == "qo100" else VIEW_RANGE["qo100nb"]
        conv = _tx_if(tx_r, *up) if tx_board in SDR_TX else None
        return rx_reaches(rx_kind, *dl, lnb_lo), covers(tx_r, *up) if conv is None else conv
    low, high = VIEW_RANGE[view]
    if tx_board in SDR_TX and _tx_if(tx_r, low, high) is not None:
        return rx_reaches(rx_kind, low, high, lnb_lo), _tx_if(tx_r, low, high)
    if view == "3cm":                            # RX through the LNB; TX on the 3rd harmonic (Pluto / HackRF)
        import harmonic
        tx_ok = tx_board in SDR_TX and harmonic.CFG.get("mode") == "harmonic3" and covers(tx_r, low / 3, high / 3)
        return rx_reaches(rx_kind, low, high, lnb_lo), tx_ok
    return rx_reaches(rx_kind, low, high, lnb_lo), covers(tx_r, low, high)


def segment_at(view, mhz):
    v = VIEWS.get(view) or {}
    for a, b, label in v.get("segments", ()):
        if a <= mhz < b:
            return label
    return ""


def mode_for(view, mhz):
    """Demodulator for a click in a band: FM in the FM / satellite (below 1 GHz) segments, USB elsewhere."""
    seg = segment_at(view, mhz)
    if "FM" in seg or (seg == "Satellite" and mhz < 1000 and view not in HF_ORDER):
        return "FM"
    if 1.0 < mhz < 10.0 and view != "60m" and "SSB" in seg:
        return "LSB"                          # v0.60.0: SSB below 10 MHz is LSB (60 m: USB)
    return "USB"


def view_for_frequency(freq, current):
    """Spectrum view for a frequency typed by hand: the current one if it shows it (QO-100 WB/NB views stay for
    their uplink), otherwise the full band (13 cm or 6 cm). None = no band."""
    low, high = VIEW_RANGE.get(current, (0, 0))
    if low <= freq <= high:
        return current
    for view in ("13cm", "6cm", "70cm", "23cm", "2m", "4m", "9cm", "3cm") + HF_ORDER:
        low, high = VIEW_RANGE[view]
        if low <= freq <= high:
            return view
    return None


def nb_blocked(freq_mhz, bandwidth_hz):
    """True when a signal falls in the QO-100 NB uplink and is wider than a narrow-band signal."""
    v = VIEWS["qo100nb"]
    half = bandwidth_hz / 2e6
    return freq_mhz + half > v["low"] and freq_mhz - half < v["high"] and bandwidth_hz > NB_MAX_BANDWIDTH_HZ


VIEW_LABELS = {"4m": "4 m (70.0–70.5 MHz)", "2m": "2 m (144–146 MHz)", "70cm": "70 cm (430–440 MHz)",
               "23cm": "23 cm (1240–1300 MHz)", "9cm": "9 cm (3400–3410 MHz)",
               "qo100": "QO-100 WB (2401–2410 MHz)", "qo100nb": "QO-100 NB (2400.0–2400.5 MHz, narrow signals)", "13cm": "13 cm full band (2300–2450 MHz)",
               "6cm": "6 cm full band (5650–5850 MHz, ESP32-C5)"}


def board_supports(board, low, high):
    return any(a <= low and high <= b for a, b in BOARD_BANDS.get(board, BOARD_BANDS["esp32c3"]))
