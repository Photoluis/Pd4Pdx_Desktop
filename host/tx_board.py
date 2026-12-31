"""v0.77.0 (the user, 31/12): the ESP32 boards (C3, S3, C5) only modulate DVB-S2. With one of them as TX tile the PTT of the
other modes gives an error and nothing is transmitted: before, the transmitter chosen in the page of the mode (a Pluto, a
HackRF) went on the air although the tile showed an ESP32.

The main window sets BOARD and SHOW; a module used alone has no tile and is never refused. A sound card (to a radio) and the
LMX2595 are transmitters of their own, not the tile: they stay allowed, as the IQ files for tests outside VOICE."""
from i18n import T

ESP32 = ("esp32c3", "esp32s3", "esp32c5")
OWN = ("audio", "lmx", "file")
BOARD = None                                             # () -> the TX tile
SHOW = None                                              # (text) -> the message to the user


def esp32():
    """'ESP32-C3' ... if the TX tile is one of them, else ''."""
    b = BOARD() if BOARD is not None else ""
    return "ESP32-" + b[5:].upper() if b in ESP32 else ""


def refused(kind, mode, quiet=False):
    """True = do not transmit. kind: transmitter of the page (pluto, plutoplus, hackrf, audio, lmx, file, none)."""
    name = esp32()
    if not name or (kind in OWN and not (kind == "file" and mode == "VOICE")):
        return False
    if not quiet and SHOW is not None:
        SHOW(T("{b} transmits only DVB-S2: for now it cannot modulate {m}.").format(b=name, m=T("VOICE FM·AM·SSB") if mode == "VOICE" else mode) +
             "\n\n" + T("Nothing was transmitted. Choose PLUTO, PLUTO+ or HACKRF among the TX tiles."))
    return True
