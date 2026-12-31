"""Transverters, upconverters and downconverters of the station (v0.76.0). Every frequency of the program is the one at the
antenna; the SDR works at IF = antenna - LO. The subtraction is made here and only at the point where an SDR is opened.

A converter: {"name", "on", "tx": side, "rx": side}, side = None or {"lo", "low", "high"} (MHz; low..high = its IF range).
What it covers at the antenna is always LO + IF range. Only LO below the band (no inverted spectrum).

TX: in a band with a converter switched on, a frequency outside its range is refused (never sent straight into the IF
input). RX: outside the range the reception stays direct, or through the LNB. The ESP32 boards and the LMX2595 make the band
themselves: no converter for them. No Qt here; the list is in station.json (station_ctl.py)."""
import band_views

ACTIVE = []                              # converters switched on and without problems (apply)
SIDES = ("tx", "rx")
# (name, side(s), LO, IF low, IF high): usual plans, to start from
PLANS = (("23 cm · IF 2 m", "txrx", 1152.0, 144.0, 146.0), ("13 cm · IF 70 cm", "txrx", 1888.0, 430.0, 440.0),
         ("9 cm · IF 2 m", "txrx", 3256.0, 144.0, 146.0), ("6 cm · IF 2 m", "txrx", 5616.0, 144.0, 146.0),
         ("6 cm · IF 70 cm", "txrx", 5328.0, 430.0, 440.0), ("3 cm · IF 2 m", "txrx", 10224.0, 144.0, 146.0),
         ("3 cm · IF 70 cm", "txrx", 9936.0, 430.0, 440.0), ("QO-100 uplink · IF 70 cm", "tx", 1968.0, 432.0, 442.0),
         ("QO-100 uplink · IF 2 m", "tx", 2256.0, 144.0, 146.0), ("QO-100 uplink · IF 23 cm", "tx", 1104.0, 1296.0, 1300.0))


def clean_side(s):
    try:
        lo, low, high = (round(float(s[k]), 6) for k in ("lo", "low", "high"))
    except (TypeError, KeyError, ValueError):
        return None
    return {"lo": lo, "low": low, "high": high} if all(abs(v) < 1e6 for v in (lo, low, high)) else None


def clean(items):
    out = []
    for i, c in enumerate(items if isinstance(items, list) else []):
        if isinstance(c, dict):
            tx, rx = clean_side(c.get("tx")), clean_side(c.get("rx"))
            out.append({"name": str(c.get("name") or f"LO {i + 1}")[:28], "on": bool(c.get("on")), "tx": tx, "rx": rx})
    return out


def from_plan(plan):
    name, sides, lo, low, high = plan
    return {"name": name, "on": False, **{s: {"lo": lo, "low": low, "high": high} if s in sides else None for s in SIDES}}


def antenna(side):
    return round(side["lo"] + side["low"], 6), round(side["lo"] + side["high"], 6)


def views_of(side):
    """Terrestrial bands touched by the range at the antenna (the QO-100 uplink is part of 13 cm)."""
    a, b = antenna(side)
    return [v for v, (lo, hi) in band_views.VIEW_RANGE.items() if v not in band_views.QO100_VIEWS and a < hi and b > lo]


def problem(items, i):
    """Why converter i cannot be used ('' = it can), against the others that are on."""
    c = items[i]
    if c["tx"] is None and c["rx"] is None:
        return "neither TX nor RX"
    for s in SIDES:
        v = c[s]
        if v is None:
            continue
        if v["lo"] <= 0 or v["low"] <= 0 or v["high"] <= v["low"]:
            return "LO and IF: check the numbers"
        if not views_of(v):
            return "LO + IF is not in an amateur band"
        a, b = antenna(v)
        for j, o in enumerate(items):
            if j != i and o["on"] and o[s] and antenna(o[s])[0] < b and antenna(o[s])[1] > a:
                return "same frequencies as another converter that is on"
    return ""


def apply(items):
    """The list of the station file into the running program; returns the names in use."""
    items = clean(items)
    ACTIVE[:] = [c for i, c in enumerate(items) if c["on"] and not problem(items, i)]
    return [c["name"] for c in ACTIVE]


def _find(side, mhz):
    for c in ACTIVE:
        if c[side] and antenna(c[side])[0] <= mhz <= antenna(c[side])[1]:
            return c
    return None


def rx_lo(mhz, lo=0.0):
    """LO of a reception on mhz: the converter if there is one, else the LO given (LNB, 0 = direct)."""
    c = _find("rx", float(mhz))
    return c["rx"]["lo"] if c else lo


def overlap(side, low, high):
    """(converter, low, high at the antenna) of the first one inside a view, None = none."""
    for c in ACTIVE:
        if c[side]:
            a, b = antenna(c[side])
            if a < high and b > low:
                return c, max(a, low), min(b, high)
    return None


def tx_lo(mhz, half=0.0):
    """LO of a transmission on mhz +- half (MHz), 0 = direct; ValueError in a band whose converter does not reach it."""
    mhz = float(mhz)
    c = _find("tx", mhz)
    if c:
        a, b = antenna(c["tx"])
        if mhz - half < a - 1e-9 or mhz + half > b + 1e-9:
            raise ValueError(f"{c['name']}: {mhz:.4f} MHz: the signal goes out of its range {a:g}-{b:g} MHz")
        return c["tx"]["lo"]
    for c in ACTIVE:
        if c["tx"] and any(lo <= mhz <= hi for lo, hi in (band_views.VIEW_RANGE[v] for v in views_of(c["tx"]))):
            a, b = antenna(c["tx"])
            raise ValueError(f"{c['name']} is on and covers {a:g}-{b:g} MHz: {mhz:.4f} MHz is not transmitted "
                             "(STATION CONTROL > CONVERTERS)")
    return 0.0


def tx_plan(mhz):
    """(LO MHz, harmonic) of an SDR transmission: SDR frequency = (mhz - LO) / harmonic."""
    import harmonic
    lo = tx_lo(mhz)
    return (lo, 1) if lo else (0.0, harmonic.factor(mhz))
