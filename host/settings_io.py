"""Export and import of all the settings of Pd4Pdx Desktop (QSettings) in one JSON file, to move a station to
another PC. No Qt widgets here (tests without a display).

Kept out: passwords and accounts live in their own files (QRZ.com qrz.json, IP cameras ipcams.json) and are never
exported. On import, window places (geometry, state, screen) of the other PC are skipped.
"""
import base64
import json
import time

FORMAT = "pd4pdx-desktop-settings"
VERSION = 1
SKIP_ON_IMPORT = ("geometry", "windowstate", "_screen", "dock_state", "layout_last", "station_id", "station_sent", "station_share")


def encode(value):
    """A QSettings value as JSON (bytes and QByteArray as base64)."""
    if isinstance(value, (bytes, bytearray)):
        return {"b64": base64.b64encode(bytes(value)).decode("ascii")}
    if hasattr(value, "data") and type(value).__name__ == "QByteArray":
        return {"b64": base64.b64encode(bytes(value.data())).decode("ascii")}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    if isinstance(value, dict):
        return {"dict": {str(k): encode(v) for k, v in value.items()}}
    return str(value)


def decode(value):
    if isinstance(value, dict):
        if "b64" in value:
            from PySide6 import QtCore
            return QtCore.QByteArray(base64.b64decode(value["b64"]))
        if "dict" in value:
            return {k: decode(v) for k, v in value["dict"].items()}
    if isinstance(value, list):
        return [decode(v) for v in value]
    return value


def skipped(key):
    k = key.lower()
    return any(s in k for s in SKIP_ON_IMPORT)


def export_settings(store, path, version="", extra=None):
    """Write every key of store to path. extra = keys to add if the store has none (e.g. the effective Pluto
    address). Returns the number of keys."""
    values = {k: encode(store.value(k)) for k in store.allKeys()}
    for k, v in (extra or {}).items():
        values.setdefault(k, encode(v))
    doc = {"format": FORMAT, "version": VERSION, "program": version,
           "saved_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "settings": values}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
    return len(values)


def read_export(path):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict) or doc.get("format") != FORMAT or not isinstance(doc.get("settings"), dict):
        raise ValueError("not a Pd4Pdx Desktop settings file")
    return doc


def data_dir():
    import os
    base = os.environ.get("LOCALAPPDATA")
    return (os.path.join(base, "Pd4Pdx_Desktop") if base
            else os.path.join(os.path.expanduser("~"), ".config", "pd4pdx_desktop"))


def pending_path():
    import os
    return os.environ.get("PD4PDX_SETTINGS_PENDING") or os.path.join(data_dir(), "settings_import.json")


def queue_import(path):
    """Check the file and keep a copy to apply at the next start (the running program would write its own
    values back while closing). Returns the number of keys."""
    import os
    import shutil
    doc = read_export(path)
    target = pending_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(path, target)
    return len(doc["settings"])


def apply_pending(store):
    """At start, before the settings are read: apply a queued import once. Returns (written, skipped) or None."""
    import os
    path = pending_path()
    if not os.path.exists(path):
        return None
    try:
        return import_settings(store, path)
    finally:
        try:
            os.replace(path, path + ".done")
        except OSError:
            pass


def import_settings(store, path):
    """Write the keys of the file into store (window places skipped). Returns (written, skipped)."""
    doc = read_export(path)
    done = skip = 0
    for k, v in doc["settings"].items():
        if skipped(k):
            skip += 1
            continue
        store.setValue(k, decode(v))
        done += 1
    store.sync()
    return done, skip
