"""v0.60.0 (phase E): memory of the settings of each band.

When the band changes, the settings below are saved for the band left and those saved for the new band (if any)
come back: receiver of the RX tile, TX board, gains and antenna of every SDR, PTT relay / sequencer. The first visit
of a band keeps the current settings (saved when leaving it). Nothing is restored while transmitting. No Qt here:
the main window applies the result (tile choice, relay port) and the receivers read the values when they open."""
import json

DEVICE_KEYS = ("rx_source", "board")
SDR_KEYS = ("rtl_gain", "pluto_rx_gain", "plutoplus_rx_gain", "pluto_tx_gain", "sdrplay_gain", "sdrplay_lna", "sdrplay_ant",
            "hackrf_lna", "hackrf_vga", "hackrf_rx_amp", "hackrf_amp", "hackrf_tx_gain")
RELAY_KEYS = ("ptt_relay_on", "ptt_relay_port", "ptt_relay_line", "ptt_relay_invert", "ptt_relay_pre_ms",
              "ptt_relay_tail_ms")
KEYS = DEVICE_KEYS + SDR_KEYS + RELAY_KEYS
PREFIX = "band_mem/"


def enabled(store):
    return store not in (None, False) and str(store.value("band_memory", "true")).lower() != "false"


def snapshot(store):
    """The current values of KEYS (only those set)."""
    out = {}
    for k in KEYS:
        v = store.value(k, None)
        if v is not None:
            out[k] = str(v)
    return out


def save(store, view):
    if enabled(store) and view:
        store.setValue(PREFIX + view, json.dumps(snapshot(store), sort_keys=True))


def load(store, view):
    if store in (None, False) or not view:
        return None
    raw = store.value(PREFIX + view, None)
    if not raw:
        return None
    try:
        d = json.loads(str(raw))
    except ValueError:
        return None
    return {k: str(v) for k, v in d.items() if k in KEYS} if isinstance(d, dict) else None


def changes(store, mem):
    """{key: new value} of the saved settings that differ from the current ones."""
    if not mem:
        return {}
    return {k: v for k, v in mem.items() if str(store.value(k, "")) != v}


def bands_saved(store):
    store.beginGroup(PREFIX.rstrip("/"))
    try:
        return sorted(store.childKeys())
    finally:
        store.endGroup()


def forget(store, view=None):
    for v in ([view] if view else bands_saved(store)):
        store.remove(PREFIX + v)


def describe(ch):
    """Short text of the changes for the log line."""
    parts = []
    if "rx_source" in ch:
        parts.append("RX " + ch["rx_source"])
    if "board" in ch:
        parts.append("TX " + ch["board"])
    n_sdr = sum(k in ch for k in SDR_KEYS)
    if n_sdr:
        parts.append(f"SDR {n_sdr}")
    if any(k in ch for k in RELAY_KEYS):
        parts.append("PTT relay")
    return ", ".join(parts)
