"""ADIF out of the QSO log (v0.32.0, operating mode phase 3): records, .adi files and the UDP messages that the
logging programs receive.

- Log4OM 2: UDP inbound connection of type ADIF_MESSAGE (port chosen there, usually 2236) = one ADIF record as text.
- Ham Radio Deluxe Logbook: Tools > Configure > QSO Forwarding > UDP Receive (port 2333) = the packets of WSJT-X;
  we send the WSJT-X "Logged ADIF" message (type 12).
- QARTest and any other program: an .adi file to import (QARTest has no documented UDP input).

DATV is not an ADIF mode: MODE = ATV (ADIF 3.1 enumeration), the DVB-S2 details go in the comment; PROP_MODE = TR
(tropospheric ducting) for the QSO of DATV TROPO.
"""
import datetime
import os
import socket
import struct
import unicodedata

PROGRAM = "Pd4Pdx Desktop"
ADIF_VER = "3.1.4"

# kinds of destination
UDP_ADIF, UDP_WSJTX, FILE = "udp_adif", "udp_wsjtx", "file"
KIND_LABELS = ((UDP_ADIF, "UDP · ADIF text (Log4OM ADIF_MESSAGE)"),
               (UDP_WSJTX, "UDP · WSJT-X Logged ADIF (HRD Logbook QSO Forwarding)"),
               (FILE, "ADIF file (.adi) to import (QARTest, any logger)"))


def default_targets(file_dir=""):
    return [{"name": "Log4OM", "kind": UDP_ADIF, "host": "127.0.0.1", "port": 2236, "auto": False},
            {"name": "HRD Logbook", "kind": UDP_WSJTX, "host": "127.0.0.1", "port": 2333, "auto": False},
            {"name": "QARTest", "kind": FILE, "path": os.path.join(file_dir, "pd4pdx_tropo.adi") if file_dir else "",
             "auto": False}]


def ascii_text(v):
    """ADIF .adi data is ASCII: accents dropped, other characters replaced."""
    s = unicodedata.normalize("NFKD", str(v).replace("·", "-").replace("°", " deg"))
    s = s.encode("ascii", "ignore").decode("ascii")
    return "".join(c if 32 <= ord(c) < 127 else " " for c in s).strip()


def field(name, value):
    if value is None:
        return ""
    s = ascii_text(value)
    if s == "":
        return ""
    return f"<{name.upper()}:{len(s)}>{s} "


def _num(v, fmt):
    try:
        return fmt.format(float(v)) if v not in (None, "") and float(v) != 0 else None
    except (TypeError, ValueError):
        return None


def comment_of(q):
    parts = ["DATV " + (q.get("submode") or "DVB-S2")]
    if q.get("sr_ks"):
        parts.append(f"{q['sr_ks']} kS")
    if q.get("modcod"):
        parts.append(q["modcod"])
    if q.get("mer_db") is not None:
        parts.append(f"MER {float(q['mer_db']):.1f} dB")
    if q.get("service"):
        parts.append(q["service"])
    if q.get("comment"):
        parts.append(q["comment"])
    return ", ".join(parts)


def record(q, prop_mode="TR"):
    """One ADIF record (text ending with <EOR>) from a QSO of tropo.QsoLog."""
    import tropo
    out = [field("CALL", q.get("call")), field("QSO_DATE", q.get("qso_date")), field("TIME_ON", q.get("time_on")),
           field("QSO_DATE_OFF", q.get("qso_date_off") or q.get("qso_date")), field("TIME_OFF", q.get("time_off"))]
    f, frx = q.get("freq"), q.get("freq_rx")
    if f:
        out += [field("BAND", q.get("band") or tropo.adif_band(float(f))), field("FREQ", _num(f, "{:.6f}"))]
    if frx and (not f or abs(float(frx) - float(f)) > 1e-6):
        out += [field("BAND_RX", tropo.adif_band(float(frx))), field("FREQ_RX", _num(frx, "{:.6f}"))]
    out += [field("MODE", "ATV"), field("RST_SENT", q.get("rst_sent")), field("RST_RCVD", q.get("rst_rcvd")),
            field("GRIDSQUARE", q.get("gridsquare")), field("MY_GRIDSQUARE", q.get("my_gridsquare")),
            field("STATION_CALLSIGN", q.get("my_call")), field("DISTANCE", q.get("distance")),
            field("ANT_AZ", q.get("ant_az")), field("PROP_MODE", prop_mode), field("COMMENT", comment_of(q))]
    return "".join(x for x in out if x) + "<EOR>"


def header(now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return (f"Pd4Pdx Desktop QSO export\n{field('ADIF_VER', ADIF_VER)}{field('PROGRAMID', PROGRAM)}"
            f"{field('CREATED_TIMESTAMP', now.strftime('%Y%m%d %H%M%S'))}<EOH>\n")


def write_file(path, qsos, append=True):
    """Writes the records; append=True adds to an existing file (header only when the file is new or empty)."""
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    new = not append or not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "w" if new else "a", encoding="ascii", newline="\n") as f:
        if new:
            f.write(header())
        for q in qsos:
            f.write(record(q) + "\n")
    return len(qsos)


# --- WSJT-X UDP message "Logged ADIF" (NetworkMessage.hpp: magic, schema 2, type 12, id, ADIF text) ---------------
WSJTX_MAGIC = 0xADBCCBDA


def _qbytes(s):
    b = s.encode("utf-8")
    return struct.pack(">I", len(b)) + b


def wsjtx_logged_adif(adif_text, client_id=PROGRAM):
    body = "\n" + header() + adif_text + "\n"
    return struct.pack(">III", WSJTX_MAGIC, 2, 12) + _qbytes(client_id) + _qbytes(body)


def parse_wsjtx(data):
    """(type, id, text) of a WSJT-X message with one string after the id (for the tests)."""
    magic, schema, kind = struct.unpack(">III", data[:12])
    if magic != WSJTX_MAGIC:
        raise ValueError("not a WSJT-X message")
    n = struct.unpack(">I", data[12:16])[0]
    cid = data[16:16 + n].decode("utf-8")
    p = 16 + n
    m = struct.unpack(">I", data[p:p + 4])[0]
    return kind, cid, data[p + 4:p + 4 + m].decode("utf-8")


def payload(target, q):
    rec = record(q)
    if target.get("kind") == UDP_WSJTX:
        return wsjtx_logged_adif(rec)
    return (rec + "\n").encode("ascii")


def send(target, qsos):
    """Sends the QSOs to one destination. Returns (sent count, error text or '')."""
    kind = target.get("kind")
    try:
        if kind == FILE:
            path = (target.get("path") or "").strip()
            if not path:
                return 0, "no file chosen"
            return write_file(path, qsos), ""
        host, port = (target.get("host") or "127.0.0.1").strip(), int(target.get("port") or 0)
        if not (0 < port < 65536):
            return 0, "bad port"
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            for q in qsos:
                s.sendto(payload(target, q), (host, port))
        finally:
            s.close()
        return len(qsos), ""
    except (OSError, ValueError) as e:
        return 0, str(e)
