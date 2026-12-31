"""Amateur satellites for tracking, the same list as the Pd4Pdx (EXP v0119 sattrack, 23/12/2026).

Sources: OscarWatch SSTV list, AMSAT-SE news (Oct-Nov 2026), SatNOGS data counts (satellites heard in the last 7
days), CelesTrak elements of 23/12/2026. Removed as inactive: IO-117 (GreenCube) and AO-123 (ASRTU-1, no SatNOGS data
since 23/01/2026). Frequencies are starting values to check by ear (UL 0 = downlink only).

Since July 2026 the NORAD catalogue is above 99999: CelesTrak gives those satellites only as OMM (JSON), so the
elements are read from JSON and turned into TLE lines with the Alpha-5 catalogue number (A0000 = 100000)."""
import datetime
import json
import os
import urllib.request

URL_GROUP_JSON = "https://celestrak.org/NORAD/elements/gp.php?GROUP=amateur&FORMAT=json"
URL_CAT_JSON = "https://celestrak.org/NORAD/elements/gp.php?CATNR=%d&FORMAT=json"
LIST_TAG = "v0119"

# (name, NORAD, kind, mode, uplink MHz, downlink MHz, note)
SATELLITES = (
    ("QO-100", 43700, "GEO", "NB/WB", 2400.250, 10489.750, "Es'hail 2: NB 10489.5-10490, WB DATV 10491-10499"),
    ("ISS", 25544, "LEO", "FM", 145.200, 145.800, "ARISS FM 145.800, APRS 145.825, SSTV 145.800 / 437.550"),
    ("RS-44", 44909, "LEO", "LIN", 145.965, 435.640, "Linear V/u, high orbit, long passes"),
    ("FO-29", 24278, "LEO", "LIN", 145.950, 435.850, "JAS-2: linear V/u, scheduled"),
    ("AO-7", 7530, "LEO", "LIN", 432.150, 145.950, "Oscar 7 (1974): U/v, V/a, sunlight only"),
    ("SO-50", 27607, "LEO", "FM", 145.850, 436.795, "SaudiSat 1C: FM, CTCSS 67 Hz"),
    ("JO-97", 43803, "LEO", "LIN", 435.110, 145.865, "JY1Sat: linear U/v, SSDV"),
    ("AO-73", 39444, "LEO", "LIN", 435.140, 145.960, "FUNcube-1: linear U/v, telemetry"),
    ("XW-3", 50466, "LEO", "LIN", 0.0, 0.0, "CAS-9: linear U/v, CW beacon"),
    ("AO-91", 43017, "LEO", "FM", 435.250, 145.960, "RadFxSat (Fox-1B): FM, sunlight"),
    ("LILACSAT-2", 40908, "LEO", "FM", 144.350, 437.200, "FM, telemetry"),
    ("SO-131", 101101, "LEO", "FM", 145.925, 436.888, "UNNE-1B (HADES-E2): FM repeater, FSK telemetry"),
    ("SO-132", 101102, "LEO", "FM", 29.472, 436.665, "HADES-L: 10 m USB up, 70 cm FM down (experimental)"),
    ("TEVEL2-1", 63217, "LEO", "FM", 0.0, 0.0, "FM transponder, scheduled"),
    ("FO-126", 68795, "LEO", "DATA", 0.0, 437.505, "OrigamiSat-2: CW and AFSK 1200"),
    ("SONATE-2", 59112, "LEO", "SSTV", 0.0, 145.880, "SSTV FM, VHF digipeater"),
    ("UMKA-1", 57172, "LEO", "SSTV", 0.0, 437.625, "RS40S: SSTV FM (Robot 36)"),
    ("VIZARD-METEO", 57189, "LEO", "SSTV", 0.0, 437.825, "RS38S: SSTV FM"),
    ("MONITOR-3", 57180, "LEO", "SSTV", 0.0, 435.290, "RS58S: SSTV FM (Robot 36)"),
    ("MONITOR-4", 57182, "LEO", "SSTV", 0.0, 436.080, "RS57S: SSTV FM"),
    ("QMR-KWT-2", 67291, "LEO", "SSTV", 0.0, 436.950, "RS95S: SSTV FM"),
    ("LOBACHEVSKY", 67284, "LEO", "SSTV", 0.0, 436.320, "RS83S: SSTV FM"),
    ("LUCA-1", 67287, "LEO", "SSTV", 0.0, 437.180, "RS90S: SSTV FM"),
    ("UTMN-2", 57203, "LEO", "SSTV", 0.0, 436.125, "RS27S: SSTV FM"),
    ("GALAPAGOS-UTE", 67279, "LEO", "SSTV", 0.0, 437.050, "GALAPAGOS-UTE-SWSU: SSTV FM"),
    ("JAMX01", 100470, "LEO", "SSTV", 145.950, 435.175, "Jing'an Dream Star: SSTV 435.075, digipeater 435.175"),
    ("MARMOTSAT", 69912, "LEO", "DATA", 0.0, 0.0, "CO-128: 2 m digipeater, 10 m beacon, DVB-S2 video"),
    ("ERMINAZ-2U", 101098, "LEO", "DATA", 0.0, 435.900, "AO-129: CW, SSDV, digipeater"),
    ("ERMINAZ-2V", 101095, "LEO", "DATA", 0.0, 145.920, "AO-130"),
    ("BY70-4", 100469, "LEO", "DATA", 0.0, 437.443, "BPSK 9600, SSDV"),
    ("MARINA", 69920, "LEO", "DATA", 0.0, 0.0, "VHF/UHF digipeater, SSDV"),
    ("GRBBETA", 60237, "LEO", "DATA", 0.0, 0.0, "VHF digipeater"),
    ("KNACKSAT-2", 67683, "LEO", "DATA", 0.0, 0.0, "VHF digipeater"),
    ("ROBUSTA-3A", 60243, "LEO", "TLM", 0.0, 0.0, "Telemetry"),
    ("INNOCUBE", 62616, "LEO", "TLM", 0.0, 0.0, "TUBSAT-31: telemetry"),
    ("CROCUBE", 62394, "LEO", "TLM", 0.0, 0.0, "UHF telemetry"),
    ("LASARSAT", 62391, "LEO", "TLM", 0.0, 0.0, "UHF telemetry"),
    ("KOSTKA", 69935, "LEO", "TLM", 0.0, 0.0, "UHF telemetry"),
    ("CUBEBEL-2", 57175, "LEO", "TLM", 0.0, 0.0, "EU11S: telemetry"),
    ("239ALFEROV", 64881, "LEO", "TLM", 0.0, 0.0, "RS61S: telemetry"),
    ("COLIBRI-S", 61746, "LEO", "TLM", 0.0, 0.0, "RS67S: telemetry"),
    ("HADES-SA", 68446, "LEO", "TLM", 0.0, 0.0, "SpinnyOne: telemetry"),
    ("ERMIS-1", 68468, "LEO", "TLM", 0.0, 0.0, "Telemetry"),
    ("PEARL-1B", 68980, "LEO", "TLM", 0.0, 0.0, "Telemetry"),
    ("BOTSAT-1", 63216, "LEO", "TLM", 0.0, 0.0, "Telemetry"),
    ("UWE-4", 43880, "LEO", "TLM", 0.0, 0.0, "Telemetry"),
    ("SPRITE", 100954, "LEO", "TLM", 0.0, 0.0, "Telemetry"),
    ("CSC-1", 58022, "LEO", "TLM", 0.0, 0.0, "Telemetry"),
    ("UO-11", 14781, "LEO", "TLM", 0.0, 0.0, "UoSat 2 (1984): telemetry"),
    # v0.58.1: the satellites of the AMSAT status page not yet in the list (NORAD from SatNOGS DB, 30/12/2026)
    ("AO-123", 61781, "LEO", "FM", 145.850, 435.400, "ASRTU-1: FM repeater, SSDV BPSK 9600"),
    ("IO-86", 40931, "LEO", "FM", 145.880, 435.880, "LAPAN-A2: FM repeater, APRS 145.825"),
    ("TEVEL2-7", 63238, "LEO", "FM", 145.970, 436.400, "FM transponder, scheduled"),
    ("NO-44", 26931, "LEO", "APRS", 145.825, 145.825, "PCSAT: APRS digipeater"),
    ("CHOLBON", 67290, "LEO", "SSTV", 0.0, 437.350, "SAKHACUBE-CHOLBON, RS18S: SSTV FM"),
    ("CAS-2T", 41847, "LEO", "TLM", 0.0, 435.710, "CW beacon"),
    ("OTP-2", 63235, "LEO", "TLM", 0.0, 400.500, "GFSK 4800 telemetry, music"),
    ("GEOSCAN-1", 64880, "LEO", "TLM", 0.0, 435.970, "RS92S1: GFSK 9600, SSDV"),
    ("GEOSCAN-2", 64890, "LEO", "TLM", 0.0, 436.160, "RS92S2: GFSK 9600, SSDV"),
    ("GEOSCAN-4", 64892, "LEO", "TLM", 0.0, 435.335, "RS92S4: GFSK 9600, SSDV"),
    ("GEOSCAN-5", 64891, "LEO", "TLM", 0.0, 436.660, "RS92S5: GFSK 9600, SSDV"),
)
SSTV_DL = {"JAMX01": 435.075}            # SSTV downlink when the listed downlink is another service
# other names of the listed satellites (R4UAB RSnnS numbers, OSCAR numbers, AMSAT status page names): one list for
# every tool of Pd4Pdx (Satellites, SSTV AUTO, telemetry, AMSAT status, pictures)
ALIASES = {"RS40S": "UMKA-1", "RS38S": "VIZARD-METEO", "RS58S": "MONITOR-3", "RS57S": "MONITOR-4",
           "RS95S": "QMR-KWT-2", "RS83S": "LOBACHEVSKY", "RS90S": "LUCA-1", "RS27S": "UTMN-2",
           "HC1PX": "GALAPAGOS-UTE", "CO-128": "MARMOTSAT", "AO-129": "ERMINAZ-2U", "AO-130": "ERMINAZ-2V",
           "RS18S": "CHOLBON", "RS92S1": "GEOSCAN-1", "RS92S2": "GEOSCAN-2", "RS92S4": "GEOSCAN-4",
           "RS92S5": "GEOSCAN-5", "RS61S": "239ALFEROV", "RS67S": "COLIBRI-S", "EU11S": "CUBEBEL-2",
           "ASRTU-1": "AO-123", "LAPAN-A2": "IO-86", "PCSAT": "NO-44", "SAKHACUBE-CHOLBON": "CHOLBON",
           "JY1SAT": "JO-97", "FUNCUBE-1": "AO-73", "SAUDISAT-1C": "SO-50", "ZARYA": "ISS", "ES'HAIL-2": "QO-100"}


def canonical(name):
    """Name of the list for any of its names (case ignored); unknown names come back in capitals."""
    n = (name or "").strip().upper()
    return ALIASES.get(n, n)
A5 = "ABCDEFGHJKLMNPQRSTUVWXYZ"          # Alpha-5: A = 10 ... Z = 33, no I and O


def by_name(name):
    name = canonical(name)
    for s in SATELLITES:
        if s[0].upper() == name:
            return s
    return None


def sstv_satellites():
    """(name, downlink MHz) of the satellites that send SSTV (FM), ISS first."""
    out = [("ISS", 145.800)]
    out += [(s[0], SSTV_DL.get(s[0], s[5])) for s in SATELLITES if s[3] == "SSTV" and s[5] > 0]
    return out


def alpha5_encode(n):
    if n < 100000:
        return "%05d" % n
    if n > 339999:
        raise ValueError("NORAD %d beyond Alpha-5" % n)
    return A5[n // 10000 - 10] + "%04d" % (n % 10000)


def alpha5_decode(f):
    f = f.strip()
    if f and f[0].isalpha():
        return (A5.index(f[0].upper()) + 10) * 10000 + int(f[1:])
    return int(f)


def tle_checksum(line):
    return sum(int(c) if c.isdigit() else 1 if c == "-" else 0 for c in line[:68]) % 10


def tle_exp(v):
    """TLE notation ' 12345-3' = 0.12345e-3"""
    if v == 0:
        return " 00000+0"
    mant, ex = ("%.4e" % abs(v)).split("e")
    e = int(ex) + 1
    if not -9 <= e <= 9:
        return " 00000+0"
    return "%s%s%s%d" % ("-" if v < 0 else " ", mant.replace(".", "")[:5], "-" if e < 0 else "+", abs(e))


def omm_to_tle(o):
    """(name, line1, line2) from a CelesTrak OMM (JSON) element, Alpha-5 catalogue number above 99999."""
    cat = int(o["NORAD_CAT_ID"])
    ep = datetime.datetime.strptime(o["EPOCH"][:26], "%Y-%m-%dT%H:%M:%S.%f")
    doy = (ep - datetime.datetime(ep.year, 1, 1)).total_seconds() / 86400.0 + 1
    oid = o.get("OBJECT_ID", "") or ""
    intl = (oid[2:4] + oid[5:]) if len(oid) > 5 and oid[4] == "-" else ""
    ndot = float(o.get("MEAN_MOTION_DOT", 0.0))
    nd = ("-" if ndot < 0 else " ") + ("%.8f" % abs(ndot))[1:]
    c5 = alpha5_encode(cat)
    l1 = "1 %s%s %-8s %02d%012.8f %s %s %s %d %4d" % (
        c5, o.get("CLASSIFICATION_TYPE", "U") or "U", intl[:8], ep.year % 100, doy, nd,
        tle_exp(float(o.get("MEAN_MOTION_DDOT", 0.0))), tle_exp(float(o.get("BSTAR", 0.0))),
        int(o.get("EPHEMERIS_TYPE", 0) or 0), int(o.get("ELEMENT_SET_NO", 999) or 0) % 10000)
    ecc = ("%.7f" % float(o["ECCENTRICITY"]))[2:9]
    l2 = "2 %s %8.4f %8.4f %s %8.4f %8.4f %11.8f%5d" % (
        c5, float(o["INCLINATION"]), float(o["RA_OF_ASC_NODE"]), ecc, float(o["ARG_OF_PERICENTER"]),
        float(o["MEAN_ANOMALY"]), float(o["MEAN_MOTION"]), int(o.get("REV_AT_EPOCH", 0) or 0) % 100000)
    return o.get("OBJECT_NAME", str(cat)), l1 + str(tle_checksum(l1)), l2 + str(tle_checksum(l2))


def parse_omm(text):
    """{norad: (name, line1, line2)} from a CelesTrak JSON answer ('No GP data found' = empty)."""
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    out = {}
    for o in data if isinstance(data, list) else []:
        try:
            out[int(o["NORAD_CAT_ID"])] = omm_to_tle(o)
        except (KeyError, ValueError, TypeError):
            pass
    return out


def cache_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    return os.path.join(base, "Pd4Pdx_Desktop", "sat_tle.txt")


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Pd4Pdx-Desktop"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def update(path=None, get=fetch):
    """Elements of the amateur group plus the listed satellites missing from it; written as 3-line TLE to `path`.
    Returns {norad: (name, l1, l2)}. Raises on no answer (the previous file stays)."""
    tle = parse_omm(get(URL_GROUP_JSON))
    for s in SATELLITES:
        if s[1] not in tle:
            try:
                tle.update(parse_omm(get(URL_CAT_JSON % s[1])))
            except Exception:
                pass
    if len(tle) < 10:
        raise IOError("CelesTrak answer too short")
    path = path or cache_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("# Pd4Pdx Desktop - CelesTrak elements (amateur + list %s), UTC %s\n" % (
            LIST_TAG, datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")))
        for c in sorted(tle):
            f.write("%s\n%s\n%s\n" % tle[c])
    os.replace(tmp, path)
    return tle


def read_tle(path=None):
    """{norad: (name, l1, l2)} from the cached file (Alpha-5 catalogue numbers decoded)."""
    try:
        lines = [l.rstrip() for l in open(path or cache_path(), encoding="utf-8") if l.strip() and not l.startswith("#")]
    except OSError:
        return {}
    out, i = {}, 0
    while i + 2 < len(lines):
        if lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
            try:
                out[alpha5_decode(lines[i + 1][2:7])] = (lines[i].strip(), lines[i + 1], lines[i + 2])
            except ValueError:
                pass
            i += 3
        else:
            i += 1
    return out
