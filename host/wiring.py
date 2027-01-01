"""v0.80.0: wiring diagram of a relay: data, calculations and warnings (no Qt). The drawing is in wiring_window.py.
Only a drawing and a check: what switches the relay is the output of STATION CONTROL."""

# key: (kind, default, unit / options, English label)
SPEC = {
    "kind": ("choice", "normal", {"normal": "Normal: switched while powered", "bistable": "Bistable: a pulse for each position"}, "Relay"),
    "drive": ("choice", "coil", {"coil": "The control feeds the coil", "logic": "Own electronics: control inputs"}, "Control"),
    "active": ("choice", "gnd", {"gnd": "to ground (0 V)", "plus": "to the positive"}, "Switched by taking the pin"),
    "coil_v": ("num", 12.0, "V", "Nominal coil voltage"),
    "v_min": ("num", 10.5, "V", "Lowest voltage"),
    "v_max": ("num", 14.0, "V", "Highest voltage"),
    "coil_ma": ("num", 150.0, "mA", "Coil current"),
    "in_ma": ("num", 1.0, "mA", "Current of a control input"),
    "pulse_ms": ("num", 0.0, "ms", "Shortest pulse (0 = not known)"),
    "diode": ("choice", "ext", {"none": "none", "ext": "outside, across the coil", "int": "already in the relay"}, "Protection diode"),
    "sense": ("choice", "no", {"no": "no", "yes": "yes"}, "Position contacts"),
    "p_plus": ("text", "+", "", "Positive / common"),
    "p_minus": ("text", "−", "", "Ground / common"),
    "p_tx": ("text", "A", "", "Control: TX"),
    "p_rx": ("text", "B", "", "Control: RX"),
    "p_sc": ("text", "C", "", "Contact: common"),
    "p_stx": ("text", "S1", "", "Contact: TX"),
    "p_srx": ("text", "S2", "", "Contact: RX"),
    "board": ("choice", "esp", {"esp": "ESP32 / ESP8266 · 3.3 V", "uno": "Arduino · 5 V", "ttl": "USB-serial adapter · 5 V TTL",
                                "rs232": "RS-232 port · ±5 … 12 V", "own": "Controller of my own"}, "Board"),
    "g_tx": ("text", "GPIO 25", "", "Pin for TX"),
    "g_rx": ("text", "GPIO 26", "", "Pin for RX"),
    "driver": ("choice", "npn", {"none": "none: pin straight to the relay", "npn": "NPN transistor", "nmos": "N-channel MOSFET",
                                 "high": "high side (NPN + PNP)", "opto": "optocoupler", "module": "relay module", "own": "my own hardware"}, "Driver"),
    "r_drive": ("num", 330.0, "Ω", "Resistor at the driver (0 = none)"),
    "r_pin": ("num", 0.0, "Ω", "Limiting resistor at the relay pin (0 = none)"),
    "supply_v": ("num", 12.0, "V", "Supply voltage"),
    "supply_a": ("num", 1.0, "A", "Supply current"),
    "fuse_a": ("num", 0.5, "A", "Fuse (0 = none)"),
    "note": ("text", "", "", "Notes"),
}
GROUPS = (("RELAY", ("kind", "drive", "active", "coil_v", "v_min", "v_max", "coil_ma", "in_ma", "pulse_ms", "diode", "sense")),
          ("PINS OF THE RELAY", ("p_plus", "p_minus", "p_tx", "p_rx", "p_sc", "p_stx", "p_srx")),
          ("CONTROL BOARD AND DRIVER", ("board", "g_tx", "g_rx", "driver", "r_drive", "r_pin")),
          ("SUPPLY", ("supply_v", "supply_a", "fuse_a", "note")))
LEVEL = {"esp": 3.3, "uno": 5.0, "ttl": 5.0, "rs232": 8.0, "own": 5.0}
MAX_MA = {"esp": 12.0, "uno": 20.0, "ttl": 4.0, "rs232": 5.0, "own": 20.0}       # what a pin can give without harm
PRESETS = {
    "Coax relay 12 V": {},
    "Coax relay 24 … 28 V": {"coil_v": 28.0, "v_min": 22.0, "v_max": 30.0, "coil_ma": 100.0, "supply_v": 28.0},
    "Bistable relay, two coils 24 … 28 V": {"kind": "bistable", "coil_v": 28.0, "v_min": 22.0, "v_max": 30.0, "coil_ma": 200.0, "supply_v": 28.0,
                                            "pulse_ms": 20.0, "sense": "yes", "fuse_a": 1.0},
    "Bistable relay, two inputs to ground": {"kind": "bistable", "drive": "logic", "coil_v": 24.0, "v_min": 21.6, "v_max": 28.0, "coil_ma": 1100.0,
                                             "supply_v": 24.0, "supply_a": 2.0, "fuse_a": 2.0, "sense": "yes", "pulse_ms": 20.0, "diode": "int"},
    "SPINNER 18 … 28 V, my own control hardware": {"coil_v": 24.0, "v_min": 18.0, "v_max": 28.0, "coil_ma": 1100.0, "supply_v": 24.0, "supply_a": 2.0,
                                                   "fuse_a": 2.0, "driver": "own", "r_drive": 0.0, "diode": "int"},
    "Relay module 5 V, switched to ground": {"drive": "logic", "coil_v": 5.0, "v_min": 4.5, "v_max": 5.5, "coil_ma": 75.0, "in_ma": 2.0, "supply_v": 5.0,
                                             "driver": "none", "r_drive": 0.0, "diode": "int", "p_plus": "VCC", "p_minus": "GND", "p_tx": "IN"},
}


def clean(w):
    """A valid wiring, None if there is none."""
    if not isinstance(w, dict):
        return None
    out = {}
    for k, (kind, default, more, _label) in SPEC.items():
        v = w.get(k, default)
        if kind == "num":
            try:
                v = float(v)
                v = round(min(max(v, 0.0), 1e6), 3) if v == v else default
            except (TypeError, ValueError, OverflowError):
                v = default
        elif kind == "choice":
            v = v if isinstance(v, str) and v in more else default
        else:
            v = " ".join(str(default if v is None else v).split())[:200 if k == "note" else 16]
        out[k] = v
    return out


def first(o):
    """The wiring proposed for an output that has none."""
    w = clean({"kind": "bistable" if o.get("latch") else "normal"})
    if o.get("kind") == "esp":
        w.update(g_tx=f"OUT {o['ch']}", g_rx=f"OUT {o['ch2']}")
    elif o.get("kind") == "text":
        w.update(board="own", g_tx="OUT", g_rx="OUT 2", driver="own", r_drive=0.0)
    else:
        w.update(board="ttl", g_tx=o.get("line", "RTS"), g_rx="DTR" if o.get("line") == "RTS" else "RTS")
    w["sense"] = "yes" if o.get("sense") else "no"
    return w


def used(w):
    """The fields that matter with these choices."""
    bi, coil = w["kind"] == "bistable", w["drive"] == "coil"
    off = set()
    if not bi:
        off |= {"p_rx", "g_rx", "pulse_ms"}
    if coil:
        off.add("in_ma")
        off.add("p_minus" if w["active"] == "gnd" else "p_plus")
    if w["sense"] == "no":
        off |= {"p_sc", "p_stx", "p_srx"}
    if w["driver"] in ("none", "module", "own"):
        off.add("r_drive")
    return [k for k in SPEC if k not in off]


def pin_ma(w):
    """(mA through the relay pin, V that reach the coil) with the limiting resistor."""
    if w["drive"] == "logic":
        return w["in_ma"], w["supply_v"]
    if not (w["coil_v"] and w["coil_ma"]):
        return 0.0, w["supply_v"]
    r = w["coil_v"] / w["coil_ma"] * 1000.0
    i = w["supply_v"] / (r + w["r_pin"])
    return i * 1000.0, i * r


def best_r(w):
    """Resistor for the driver, 0 = not needed."""
    v, (ma, _) = LEVEL[w["board"]], pin_ma(w)
    if w["driver"] in ("npn", "high"):
        want = min(max(ma / (20.0 if w["driver"] == "npn" else 400.0), 1.0), MAX_MA[w["board"]])
        return round((v - 0.7) / want * 1000.0)
    return {"nmos": 100, "opto": round((v - 1.2) / min(8.0, MAX_MA[w["board"]]) * 1000.0)}.get(w["driver"], 0)


def check(w, o=None):
    """[(level, English text, values)]; level bad / warn / ok / info."""
    out = []

    def say(level, text, **k):
        out.append((level, text, {a: (f"{b:.3g}" if isinstance(b, float) and b < 1000 else f"{b:.0f}" if isinstance(b, float) else b) for a, b in k.items()}))
    bi, coil, drv = w["kind"] == "bistable", w["drive"] == "coil", w["driver"]
    ma, volts = pin_ma(w)
    level, top = LEVEL[w["board"]], MAX_MA[w["board"]]
    if w["v_min"] > w["v_max"]:
        say("bad", "lowest voltage above the highest")
    elif volts > w["v_max"] * 1.001:
        say("bad", "{v} V on the relay: more than its {m} V", v=volts, m=w["v_max"])
    elif volts < w["v_min"] * 0.999:
        say("bad", "only {v} V on the relay: it needs {m} V", v=volts, m=w["v_min"])
    else:
        say("ok", "{v} V on the relay: inside its range", v=volts)
    load = w["coil_ma"] if not coil else ma
    if load > w["supply_a"] * 1000:
        say("bad", "the supply gives {a} A, the relay takes {m} mA", a=w["supply_a"], m=load)
    if not w["fuse_a"]:
        say("warn", "no fuse on the supply of the relay")
    elif w["fuse_a"] * 1000 < load:
        say("bad", "fuse of {a} A: it blows at {m} mA", a=w["fuse_a"], m=load)
    elif w["fuse_a"] > w["supply_a"]:
        say("warn", "fuse larger than the supply: it may never blow")
    if drv == "none":
        if coil:
            if ma > top:
                say("bad", "the pin of the board gives {t} mA at most, the relay takes {m} mA: a driver is needed", t=top, m=ma)
            if w["supply_v"] > level + 0.3:
                say("bad", "{v} V of the relay on a {l} V pin: the board breaks, a driver is needed", v=w["supply_v"], l=level)
        elif w["supply_v"] > level + 0.3 and w["active"] == "gnd":
            say("bad" if w["supply_v"] > 5.5 else "warn", "the input may bring up to {v} V back to the {l} V pin: use a transistor or an optocoupler", v=w["supply_v"], l=level)
        elif w["active"] == "plus" and level < 0.6 * w["supply_v"]:
            say("warn", "{l} V may be too low for the control input", l=level)
    if drv in ("npn", "nmos") and w["active"] == "plus":
        say("bad", "an NPN or N-MOSFET switches to ground: for the positive use the high side or an optocoupler")
    if drv == "high" and w["active"] == "gnd":
        say("bad", "the high side switches the positive: for the ground use an NPN, a MOSFET or an optocoupler")
    if drv == "opto" and ma > 50:
        say("bad", "{m} mA are too many for an optocoupler: add a transistor after it", m=ma)
    if drv in ("npn", "high", "opto"):
        drop = 1.2 if drv == "opto" else 0.7
        if not w["r_drive"]:
            say("bad", "a resistor is needed between the board and the driver: about {r} Ω", r=float(best_r(w)))
        else:
            i = (level - drop) / w["r_drive"] * 1000.0
            if i > top:
                say("bad", "{i} mA from the pin of the board, {t} at most: resistor of {r} Ω", i=i, t=top, r=float(best_r(w)))
            elif drv == "npn" and i < ma / 50.0:
                say("warn", "{i} mA at the base are few for {m} mA: resistor of {r} Ω or a MOSFET", i=i, m=ma, r=float(best_r(w)))
            elif drv == "opto" and i < 3:
                say("warn", "{i} mA in the LED of the optocoupler are few: resistor of {r} Ω", i=i, r=float(best_r(w)))
            else:
                say("ok", "{i} mA from the pin of the board", i=i)
    if coil and w["diode"] == "none" and drv != "own":
        say("warn", "no diode across the coil: the voltage peak can break the driver")
    if w["r_pin"] and coil:
        say("info", "the limiting resistor dissipates {w} W", w=ma * ma * w["r_pin"] / 1e6)
    if bi:
        say("info", "the two controls must never be active together")
        if o is not None and not o.get("latch") and o.get("kind") != "text":
            say("warn", "in STATION CONTROL this output is not bistable: no pulses")
        if o is not None and o.get("latch") and w["pulse_ms"] and o.get("pulse_ms", 0) < w["pulse_ms"]:
            say("bad", "pulse of {p} ms in STATION CONTROL: the relay needs {m} ms", p=o["pulse_ms"], m=w["pulse_ms"])
        if w["sense"] == "no":
            say("warn", "without position contacts nobody knows where the relay is")
    elif o is not None and o.get("latch"):
        say("warn", "in STATION CONTROL this output is bistable: this relay is not")
    return out
