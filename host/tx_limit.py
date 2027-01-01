"""Highest level of the SDR transmitters allowed by the station in use (STATION > profile, v0.79.0), in dB below the maximum of
the SDR. Every Pluto / PLUTO+ / HackRF transmission passes here; the DATV transmitter is another process and gets it from the
environment. The ESP32 boards have another scale and are not limited."""
import os

ENV = "PD4PDX_TX_LIMIT_DB"


def set_limit(db):
    """None = no limit."""
    if db is None:
        os.environ.pop(ENV, None)
    else:
        os.environ[ENV] = f"{float(db):.2f}"


def limit():
    try:
        return float(os.environ[ENV])
    except (KeyError, ValueError):
        return None


def cap(db):
    top = limit()
    return float(db) if top is None else min(float(db), top)
