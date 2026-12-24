"""Full-band views for the spectrum strip (IZ7PDX edition): 13 cm and 6 cm, segments of the IARU Region 1 plans
(indicative: always check your national band plan and licence). Frequencies in MHz."""

# board -> bands it can transmit on (the firmware refuses anything else as well)
BOARD_BANDS = {
    "esp32c3": ((2300., 2450.),),
    "esp32s3": ((2300., 2450.),),
    "esp32c5": ((2300., 2450.), (5650., 5850.)),
    "pluto": ((430., 440.), (1240., 1300.), (2300., 2450.), (5650., 5850.)),
    "hackrf": ((430., 440.), (1240., 1300.), (2300., 2450.), (5650., 5850.)),
}
BOARD_LABELS = {"esp32c3": "ESP32-C3 (SP8ESA firmware)", "esp32s3": "ESP32-S3 (ESP32_PDX_DATV firmware)",
                "esp32c5": "ESP32-C5 (13 + 6 cm)", "pluto": "ADALM-Pluto (RX and TX)",
                "hackrf": "HackRF One (TX, 1-6000 MHz)"}
# modulations each firmware supports
BOARD_MODS = {"esp32c3": ("qpsk", "8psk", "16apsk", "32apsk"), "esp32s3": ("qpsk",), "esp32c5": ("qpsk",),
              "pluto": ("qpsk", "8psk", "16apsk", "32apsk"), "hackrf": ("qpsk", "8psk", "16apsk", "32apsk")}
# symbol rates offered in the SR list [kS/s]; the C5 modulator runs at 40 MS/s with 25..500 kS (66..333 proven on air)
BOARD_RATES = {"esp32c3": (33, 66, 125, 250, 333, 500, 1000), "esp32s3": (33, 66, 125, 250, 333, 500, 1000),
               "esp32c5": (66, 100, 125, 250, 333, 500), "pluto": (25, 33, 66, 125, 250, 333, 500, 1000, 1500, 2000),
               "hackrf": (25, 33, 66, 125, 250, 333, 500, 1000, 1500, 2000)}
BOARD_SR_LIMITS = {"esp32c3": (2000, 1000000), "esp32s3": (10000, 1000000), "esp32c5": (25000, 500000),
                   "pluto": (25000, 2000000), "hackrf": (25000, 2000000)}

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


# official beacon of the band: TX frequency set when that spectrum view is chosen in the settings
VIEW_BEACON = {"13cm": 2375.0, "6cm": 5750.0}
# ranges of the QO-100 views (WB: the channel grid of tx_bandplan_widget)
VIEW_RANGE = {"qo100": (2401.0, 2410.0), "qo100nb": (2400.0, 2400.5), "13cm": (2300.0, 2450.0), "6cm": (5650.0, 5850.0)}


def view_for_frequency(freq, current):
    """Spectrum view for a frequency typed by hand: the current one if it shows it (QO-100 WB/NB views stay for
    their uplink), otherwise the full band (13 cm or 6 cm). None = no band."""
    low, high = VIEW_RANGE.get(current, (0, 0))
    if low <= freq <= high:
        return current
    for view in ("13cm", "6cm"):
        low, high = VIEW_RANGE[view]
        if low <= freq <= high:
            return view
    return None


def nb_blocked(freq_mhz, bandwidth_hz):
    """True when a signal falls in the QO-100 NB uplink and is wider than a narrow-band signal."""
    v = VIEWS["qo100nb"]
    half = bandwidth_hz / 2e6
    return freq_mhz + half > v["low"] and freq_mhz - half < v["high"] and bandwidth_hz > NB_MAX_BANDWIDTH_HZ


VIEW_LABELS = {"qo100": "QO-100 WB (2401–2410 MHz)", "qo100nb": "QO-100 NB (2400.0–2400.5 MHz, narrow signals)", "13cm": "13 cm full band (2300–2450 MHz)",
               "6cm": "6 cm full band (5650–5850 MHz, ESP32-C5)"}


def board_supports(board, low, high):
    return any(a <= low and high <= b for a, b in BOARD_BANDS.get(board, BOARD_BANDS["esp32c3"]))
