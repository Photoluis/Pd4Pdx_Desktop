"""v0.64.0 (the user, 30/12): PLUTO+ = an AD9361 / AD9363 board on the network (Pluto+, LibreSDR Z7020 with tezuka or
plutosdr-fw, a Pluto with a LAN adapter), beside the ADALM-Pluto on USB, with its own tile and its own address.

These boards can start with the TX local oscillator ON (seen on a LibreSDR with tezuka v0.3.24: 2450 MHz): it is
powered down when the board is recognised and before each reception, unless this program is transmitting with it.

v0.72.0 (the user, 31/12): TRANSMISSION too, only after its switch in the Settings (off by default) and with its own
level (default -40 dB). RX and TX share one baseband clock: with the PLUTO+ as TX device its receiver works at 2.4 MS/s.

Measured on a LibreSDR by gigabit LAN: 10 MS/s with 16-bit samples (40 MB/s) without a lost sample in 3 minutes, limit
about 14.5 MS/s. In the narrow modes the receiver takes 10 MS/s = 8 MHz of flat spectrum."""
import concurrent.futures
import socket
import threading

import numpy as np

import pluto
from i18n import T

NAME = "PLUTO+"
KEY = "plutoplus"
IIOD_PORT = 30431
RATES = {"10": 10.0e6, "4.8": 4.8e6, "2.4": 2.4e6}
CABLE_URI = "ip:169.254.10.20"          # given by dhcp_cable.py on the direct cable
BLOCK = 524288                           # 52 ms at 10 MS/s; x 8 kernel buffers = 0.4 s of slack


def _get(store, key, default):
    return store.value(key, default) if store not in (None, False) else default


def norm(uri):
    uri = str(uri or "").strip()
    return uri if not uri or ":" in uri else "ip:" + uri


def uri_of(store):
    """Address of the board: the one of the Settings, or on the direct cable the one our DHCP gives ('' = none)."""
    u = norm(_get(store, "plutoplus_uri", ""))
    return u or (CABLE_URI if str(_get(store, "plutoplus_link", "")) == "cable" else "")


def rate_of(store):
    return RATES.get(str(_get(store, "plutoplus_rate", "10")), 10.0e6)


def host_of(uri):
    uri = norm(uri)
    return uri[3:] if uri.lower().startswith("ip:") else ""


def reachable(uri, timeout=1.0):
    """Quick answer for a board that is not there (libiio waits several seconds)."""
    host = host_of(uri)
    if not host:
        return bool(uri)
    try:
        with socket.create_connection((host, IIOD_PORT), timeout):
            return True
    except OSError:
        return False


TX_DEFAULT_DB = -40.0
PREFIX = "plus+"                         # address of a DATV TX (tx_dvbs.py, another process): "plus+ip:..."
LOCK = threading.RLock()                 # the TX oscillator: switched on by one, never off by another
_ON_AIR = set()                          # PlusTx open in this program (id)
_WIDE = set()                            # PlusRx at 10 / 4.8 MS/s open in this program (id)
DATV_ON_AIR = lambda: False              # set by the main window: tx_dvbs.py is transmitting with the PLUTO+
NARROW_RX = lambda: False                # set by the main window: the PLUTO+ is the TX device


def on_air():
    return bool(_ON_AIR) or bool(DATV_ON_AIR())


def wide_rx_open():
    return bool(_WIDE)


def quiet_tx(ctx):
    """TX local oscillator off. True = it was on, False = already off (or we are on air); IOError if it does not obey."""
    with LOCK:
        return False if on_air() else _quiet_tx(ctx)


def _quiet_tx(ctx):
    phy = ctx.find_device("ad9361-phy")
    lo = phy.find_channel("altvoltage1", True) if phy is not None else None
    if lo is None or "powerdown" not in lo.attrs:
        raise IOError("PLUTO+: TX oscillator control not found")
    if int(lo.attrs["powerdown"].value) != 0:
        return False
    lo.attrs["powerdown"].value = "1"
    if int(lo.attrs["powerdown"].value) == 0:
        raise IOError("PLUTO+: the TX oscillator does not switch off")
    return True


def probe(uri, pluto_uri="", pluto_serial=""):
    """{'model','serial','fw','quieted','same'} of the board at uri, or None. `same` = it is the ADALM-Pluto of the other
    tile (same address or serial number): then nothing is written to it."""
    if not uri or not pluto.available() or not reachable(uri):
        return None
    try:
        ctx = pluto.load_iio().Context(uri)
        ctx.set_timeout(1500)
        a = ctx.attrs
        d = {"model": a.get("hw_model", "Pluto"), "serial": a.get("hw_serial", ""), "fw": a.get("fw_version", ""),
             "quieted": False, "error": ""}
        d["same"] = norm(uri).lower() == norm(pluto_uri).lower() or \
            bool(d["serial"] and d["serial"] == pluto_serial)
        if not d["same"]:
            try:
                d["quieted"] = quiet_tx(ctx)
            except Exception as e:
                d["error"] = str(e)
        return d
    except Exception:
        return None


def search(addresses, skip=(), timeout=0.4):
    """Boards answering as IIO servers in the /24 networks of the PC addresses given: [(uri, model, serial, fw)].
    Only on request of the user (key in the Settings); read only."""
    hosts = []
    for ip in addresses:
        base = ip.rsplit(".", 1)[0]
        hosts += [f"{base}.{k}" for k in range(1, 255)]
    if any(ip.startswith("169.254.") for ip in addresses):
        hosts.append(host_of(CABLE_URI))
    hosts = [h for h in dict.fromkeys(hosts) if h not in addresses]
    with concurrent.futures.ThreadPoolExecutor(64) as ex:
        up = [h for h, ok in zip(hosts, ex.map(lambda h: reachable("ip:" + h, timeout), hosts)) if ok]
    out = []
    for h in up:
        if norm(h) in [norm(s) for s in skip]:
            continue
        found = pluto.find("ip:" + h)
        if found:
            out.append(("ip:" + h,) + tuple(found))
    return out


class PlusRx(pluto.PlutoRx):
    """Receiver of the PLUTO+: TX oscillator off first; wide = `wide_rate` without decimation also on the network."""
    NAME = "PLUTO+"
    WIDE_BLOCK = BLOCK

    def __init__(self, freq_hz, sr, gain_db=None, uri="", wide=False, wide_rate=10.0e6, tx_idle=False):
        if not uri:
            raise IOError(T("PLUTO+: no address (Settings > PLUTO+)"))
        if not reachable(uri, 1.5):
            raise IOError(T("PLUTO+ does not answer at {u}").format(u=uri))
        self.wide_rate = float(wide_rate)
        wide = wide and (tx_idle or not NARROW_RX()) and not on_air()        # v0.72.0: the clock belongs to the TX
        super().__init__(freq_hz, sr, gain_db, uri, wide=wide and self.wide_rate > pluto.SHARED_RATE)

    def _prepare(self, phy):
        self.quieted = quiet_tx(self.ctx)

    def _wide_ok(self, uri, phy):
        return True

    def _wide_mark(self):
        _WIDE.add(id(self))                      # another board: the clock of the ADALM-Pluto TX does not follow it

    def close(self):
        _WIDE.discard(id(self))
        super().close()


def open_rx(store, freq_hz, sr, wide=False, other_uri=None, tx_idle=False):
    """PlusRx with the settings of the PLUTO+; refused on the address of the ADALM-Pluto (its TX would be cut).
    tx_idle (v0.75.1): wide also with the PLUTO+ as TX device: the caller goes narrow before the TX."""
    uri = uri_of(store)
    if uri and norm(uri).lower() == norm(_get(store, "pluto_uri", pluto.DEFAULT_URI)).lower():
        raise ValueError(T("PLUTO+ and ADALM-Pluto have the same address: give each one its own (Settings)"))
    gain = str(_get(store, "plutoplus_rx_gain", "auto"))
    return PlusRx(freq_hz, sr, None if gain == "auto" else float(gain), uri, wide=wide,
                  wide_rate=rate_of(store), tx_idle=tx_idle)


# ---- transmission (v0.72.0) --------------------------------------------------------------------------------------------
def tx_enabled(store):
    return str(_get(store, "plutoplus_tx", "false")).lower() == "true"


def tx_level(store):
    return max(-89.75, min(0.0, float(_get(store, "plutoplus_tx_gain", TX_DEFAULT_DB))))


def tx_check(store):
    """Address for a TX, or ValueError with the reason."""
    if not tx_enabled(store):
        raise ValueError(T("PLUTO+: the transmission is off (Settings > PLUTO+ > Transmission)"))
    uri = uri_of(store)
    if not uri:
        raise ValueError(T("PLUTO+: no address (Settings > PLUTO+)"))
    if norm(uri).lower() == norm(_get(store, "pluto_uri", pluto.DEFAULT_URI)).lower():
        raise ValueError(T("PLUTO+ and ADALM-Pluto have the same address: give each one its own (Settings)"))
    if wide_rx_open():
        raise ValueError(T("PLUTO+: it is receiving a wide band. RX STOP, then transmit (RX again at 2.4 MS/s)"))
    if not reachable(uri, 1.5):
        raise ValueError(T("PLUTO+ does not answer at {u}").format(u=uri))
    return uri


class PlusTx(pluto.PlutoTx):
    """Transmitter of the PLUTO+. The oscillator is switched on at the minimum level and the wanted one is set only
    when our samples (zeros) already run: the board's own test tone or old samples are never sent at full level."""
    NAME = "PLUTO+"

    def __init__(self, freq_hz, rate, gain_db=TX_DEFAULT_DB, uri=""):
        self.ctx = None
        with LOCK:
            _ON_AIR.add(id(self))
            try:
                super().__init__(freq_hz, rate, -89.75, uri, interp=False)
                second = self.phy.find_channel("voltage1", True) if self.ctx is not None else None
                if second is not None and "hardwaregain" in second.attrs:      # TX2 output: not used, minimum
                    second.attrs["hardwaregain"].value = "-89.75"
                super().write(np.zeros(2 * self.block, np.complex64))
                self.set_gain(gain_db)
            except Exception:
                try:
                    if self.ctx is not None:
                        super().close()
                finally:
                    _ON_AIR.discard(id(self))
                raise

    def close(self):
        """Level to the minimum and oscillator off, checked by reading it back."""
        ctx = self.ctx
        try:
            super().close()
        finally:
            _ON_AIR.discard(id(self))
        if ctx is not None and self.file is None:
            quiet_tx(ctx)                        # reads it: IOError if it is still on


def open_tx(store, freq_hz, rate, gain_db):
    return PlusTx(freq_hz, rate, gain_db, tx_check(store))
