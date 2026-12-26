"""v0.30.0 (26/12, decided by the user): OPERATING MODE of Pd4Pdx Desktop.

One mode at a time owns the receiver, the displays, the spectrum, RX START and the PTT:
  DATV QO-100  - DVB-S2 through QO-100 (WB transponder, LNB)
  DATV TROPO   - DVB-S2 between two ground stations (bands received directly, no LNB)
  SSTV, SSDV   - pictures (SSTV window: RX SSTV / RX SSDV / TX / gallery)
  CW           - CW TX (LMX2595 / Pluto / HackRF) and CW RX, MONITOR SDR in CW
  FONIA        - voice FM / AM / SSB with the MONITOR SDR (TX in a later phase)
Changing mode stops the reception of the previous one; with a transmission on the air the change is refused.
This file holds only the table and the rules (no Qt): the main window applies them."""

DATV_QO100, DATV_TROPO, SSTV, SSDV, CW, VOICE = "datv_qo100", "datv_tropo", "sstv", "ssdv", "cw", "voice"

# key, label, default view, views where the mode works
NARROW_VIEWS = ("qo100nb", "4m", "2m", "70cm", "23cm", "13cm", "9cm", "6cm")
TROPO_VIEWS = ("70cm", "23cm", "13cm", "9cm", "6cm")
MODES = (
    (DATV_QO100, "DATV QO-100", "qo100", ("qo100",)),
    (DATV_TROPO, "DATV TROPO", "13cm", TROPO_VIEWS),
    (SSTV, "SSTV", "qo100nb", NARROW_VIEWS),
    (SSDV, "SSDV", "qo100nb", NARROW_VIEWS),
    (CW, "CW", "qo100nb", NARROW_VIEWS),
    (VOICE, "VOICE FM·AM·SSB", "qo100nb", NARROW_VIEWS),
)
KEYS = tuple(m[0] for m in MODES)
LABELS = {m[0]: m[1] for m in MODES}
DEFAULT_VIEW = {m[0]: m[2] for m in MODES}
VIEWS_OF = {m[0]: m[3] for m in MODES}
DATV_MODES = (DATV_QO100, DATV_TROPO)
PICTURE_MODES = (SSTV, SSDV)
SDR_MONITOR_MODES = (CW, VOICE)                   # the MONITOR SDR is their receiver

TOOLTIPS = {
    DATV_QO100: "DVB-S2 through QO-100: WB transponder, LNB, beacon; DATV TX and RX, TX PROGRAM · RX monitor",
    DATV_TROPO: "DVB-S2 between two ground stations: 70 cm - 6 cm received directly (no LNB)",
    SSTV: "SSTV pictures: RX, TX, gallery; the receiver is the SSTV RX",
    SSDV: "SSDV pictures (RTTY / FSK) from the audio of the SSTV RX, TX, gallery",
    CW: "CW: TX with the LMX2595, the Pluto or the HackRF, CW RX, MONITOR SDR in CW",
    VOICE: "Voice FM / AM / SSB with the MONITOR SDR (TX in a later phase)",
}


def allows(mode, view):
    return view in VIEWS_OF.get(mode, ())


def mode_for_view(view, current):
    """The mode a band key leads to: the current one if it works there, else the natural one of that band."""
    if allows(current, view):
        return current
    if view == "qo100":
        return DATV_QO100
    if current == DATV_QO100 and view in TROPO_VIEWS:
        return DATV_TROPO                         # a DATV operator going to a terrestrial band
    return VOICE                                  # NB, 4 m, 2 m, 9 cm from a DATV mode: narrow signals


def view_for(mode, current_view):
    """The view to show when entering a mode: the current one if allowed, else the mode's default."""
    return current_view if allows(mode, current_view) else DEFAULT_VIEW[mode]


def demod_for(mode, band_mode):
    """Demodulator of a click on the spectrum: CW in the CW mode, the band's FM / USB otherwise."""
    return "CW" if mode == CW else band_mode
