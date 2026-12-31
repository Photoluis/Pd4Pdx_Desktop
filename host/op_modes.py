"""v0.30.0 (26/12, decided by the user): OPERATING MODE of Pd4Pdx Desktop.

One mode at a time owns the receiver, the displays, the spectrum, RX START and the PTT:
  DATV QO-100  - DVB-S2 through QO-100 (WB transponder, LNB)
  DATV TROPO   - DVB-S2 between two ground stations (bands received directly, no LNB)
  SSTV, SSDV   - pictures (SSTV window: RX SSTV / RX SSDV / TX / gallery)
  CW           - CW TX (LMX2595 / Pluto / HackRF) and CW RX, RX DSP MONITOR in CW
  FONIA        - voice FM / AM / SSB with the RX DSP MONITOR (TX in a later phase)
Changing mode stops the reception of the previous one; with a transmission on the air the change is refused.
This file holds only the table and the rules (no Qt): the main window applies them."""

DATV_QO100, DATV_TROPO, SSTV, SSDV, CW, VOICE = "datv_qo100", "datv_tropo", "sstv", "ssdv", "cw", "voice"
TLM = "tlm"                                       # v0.37.0: satellite telemetry (UmKA-1 GMSK USP)
FTX = "ftx"                                       # v0.62.0: FT8 / FT4 (our codec, ftx.py)

# key, label, default view, views where the mode works
# v0.60.0 (phase E): + the HF / MF / LF / VLF bands (narrow modes only, no DATV there)
HF_VIEWS = ("vlf", "2200m", "630m", "160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m")
NARROW_VIEWS = ("qo100nb", "4m", "2m", "70cm", "23cm", "13cm", "9cm", "6cm", "3cm") + HF_VIEWS
# v0.56.0 (the user, 29/12): DVB-S2 on every terrestrial band, 4 m to 3 cm (3 cm on the 3rd harmonic)
TROPO_VIEWS = ("4m", "2m", "70cm", "23cm", "13cm", "9cm", "6cm", "3cm")
TLM_VIEWS = ("70cm", "2m", "23cm", "13cm", "qo100nb")    # v0.45.1: + QO-100 NB (BPSK beacons)
FTX_VIEWS = ("160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "4m", "2m", "70cm",
             "23cm", "qo100nb")
MODES = (
    (DATV_QO100, "DATV QO-100", "qo100", ("qo100",)),
    (DATV_TROPO, "DATV TROPO", "13cm", TROPO_VIEWS),
    (SSTV, "SSTV", "qo100nb", NARROW_VIEWS),
    (SSDV, "SSDV", "qo100nb", NARROW_VIEWS),
    (CW, "CW", "qo100nb", NARROW_VIEWS),
    (VOICE, "VOICE FM·AM·SSB", "qo100nb", NARROW_VIEWS),
    (TLM, "TELEMETRY", "70cm", TLM_VIEWS),
    (FTX, "FT8 · FT4 · FT2", "20m", FTX_VIEWS),
)
KEYS = tuple(m[0] for m in MODES)
LABELS = {m[0]: m[1] for m in MODES}
DEFAULT_VIEW = {m[0]: m[2] for m in MODES}
VIEWS_OF = {m[0]: m[3] for m in MODES}
DATV_MODES = (DATV_QO100, DATV_TROPO)
PICTURE_MODES = (SSTV, SSDV)
# v0.52.0 (the user, 29/12): the keys of the main window. One DVB-S2 key for the two DATV modes: the band chosen
# decides (QO-100 WB = through the satellite with the LNB, 70 cm - 6 cm = TROPO, received directly)
KEY_GROUPS = (("DVB-S2", DATV_MODES), ("SSTV", (SSTV,)), ("SSDV", (SSDV,)), ("CW", (CW,)),
              (LABELS[VOICE], (VOICE,)), ("TELEMETRY", (TLM,)), ("FT8·FT4·FT2", (FTX,)))


def datv_mode_for_view(view):
    """v0.52.0: the DVB-S2 key: TROPO on a terrestrial DATV band, QO-100 elsewhere (WB view)."""
    return DATV_TROPO if view in TROPO_VIEWS else DATV_QO100
SDR_MONITOR_MODES = (CW, VOICE, TLM, FTX)              # the RX DSP MONITOR is their receiver

TOOLTIPS = {
    DATV_QO100: "DVB-S2 through QO-100: WB transponder, LNB, beacon; DATV TX and RX, TX PROGRAM · RX monitor",
    DATV_TROPO: "DVB-S2 between two ground stations: 4 m - 6 cm received directly, 3 cm through the LNB",
    SSTV: "SSTV pictures: RX, TX, gallery; the receiver is the SSTV RX",
    SSDV: "SSDV pictures (RTTY / FSK) from the audio of the SSTV RX, TX, gallery",
    CW: "CW: TX with the LMX2595, the Pluto or the HackRF, CW RX, RX DSP MONITOR in CW",
    VOICE: "Voice FM / AM / SSB and digital voice (DV, RADE) with the RX DSP MONITOR; TX with the microphone",
    TLM: "Telemetry and packet: UmKA-1 (USP), AX.25 satellites (AFSK 1200, G3RUH 9600) with Doppler, terrestrial "
         "APRS / packet (tropo); MISSION CONTROL window; receive only",
    FTX: "FT8 / FT4 / FT2 weak signal modes: decoding of every 15 / 7.5 / 3.75 s slot from the RX DSP MONITOR in USB, "
         "QSO with auto sequence, TX through the sound card, the Pluto or the HackRF, ADIF log",
}


def mode_of_tx(typ, mode, cls, dl_mhz):
    """v0.45.2: OPERATING MODE for a satellite transmitter (type, mode text, class, downlink MHz)."""
    m = (mode or "").upper()
    if cls == "DATV" or "DVB" in m:
        return DATV_QO100 if dl_mhz > 10000 else DATV_TROPO
    if cls == "SSTV" or "SSTV" in m:
        return SSTV
    if cls == "SSDV" or "SSDV" in m:
        return SSDV
    if cls in ("APRS", "DATA") or any(k in m for k in ("AFSK", "FSK", "GMSK", "BPSK", "USP", "AX.25", "9K6", "1K2")):
        return TLM
    if cls == "CW" or m == "CW":
        return CW
    return VOICE                                  # FM / SSB downlinks, repeaters, linear transponders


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
    return VOICE                                  # NB from a DATV mode: narrow signals


def view_for(mode, current_view):
    """The view to show when entering a mode: the current one if allowed, else the mode's default."""
    return current_view if allows(mode, current_view) else DEFAULT_VIEW[mode]


def demod_for(mode, band_mode):
    """Demodulator of a click on the spectrum: CW in the CW mode, the band's FM / USB otherwise."""
    return "CW" if mode == CW else "USB" if mode == FTX else band_mode
