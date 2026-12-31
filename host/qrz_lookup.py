"""v0.51.0: callsign lookup on the QRZ.com XML data service (the user's own QRZ.com account; full data with an XML
subscription, name and country also without). No Qt.

The QRZ.com username and password are typed by the user in Settings and kept only on this PC: on Windows the
password is encrypted with the user's Windows account (DPAPI), elsewhere in a file readable only by the user. The
password goes only to https://xmldata.qrz.com to get a session key; lookups use the key."""
import base64
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

URL = "https://xmldata.qrz.com/xml/current/"
AGENT = "Pd4Pdx-Desktop"
CACHE_S = 24 * 3600


def config_path():
    if os.environ.get("PD4PDX_QRZ_FILE"):
        return os.environ["PD4PDX_QRZ_FILE"]
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Pd4Pdx_Desktop", "qrz.json")
    return os.path.join(os.path.expanduser("~"), ".config", "pd4pdx_desktop", "qrz.json")


# --- password kept on this PC -------------------------------------------------------------------------------------
def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = BLOB(len(data), buf), BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def seal(password):
    raw = password.encode("utf-8")
    if sys.platform == "win32":
        return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode()
    return "plain:" + base64.b64encode(raw).decode()


def unseal(text):
    kind, _, b = str(text or "").partition(":")
    if not b:
        return ""
    raw = base64.b64decode(b)
    return (_dpapi(raw, False) if kind == "dpapi" else raw).decode("utf-8")


def load_account(path=None):
    try:
        with open(path or config_path(), encoding="utf-8") as f:
            d = json.load(f)
        return str(d.get("user", "")), unseal(d.get("pw", ""))
    except (OSError, ValueError):
        return "", ""


def save_account(user, password, path=None):
    p = path or config_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"user": user.strip(), "pw": seal(password) if password else ""}, f)
    os.replace(tmp, p)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


# --- XML service ---------------------------------------------------------------------------------------------------
def _tag(el):
    return el.tag.split("}", 1)[-1]


def parse(xml_bytes):
    """-> (callsign dict, session dict): plain tag -> text."""
    root = ET.fromstring(xml_bytes)
    call, sess = {}, {}
    for child in root:
        target = call if _tag(child) == "Callsign" else sess if _tag(child) == "Session" else None
        if target is not None:
            for x in child:
                target[_tag(x)] = (x.text or "").strip()
    return call, sess


class QrzError(Exception):
    pass


class Client:
    def __init__(self, user="", password="", opener=None, clock=time.time):
        self.user, self.password = user, password
        self.opener = opener or (lambda url, timeout: urllib.request.urlopen(url, timeout=timeout))
        self.clock = clock
        self.key = ""
        self.cache = {}

    def _get(self, params):
        url = URL + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with self.opener(req, timeout=10) as r:
            return parse(r.read())

    def login(self):
        if not self.user or not self.password:
            raise QrzError("QRZ.com: username and password in Settings > QRZ.com")
        _c, s = self._get({"username": self.user, "password": self.password, "agent": AGENT})
        if not s.get("Key"):
            raise QrzError("QRZ.com: " + (s.get("Error") or "login refused"))
        self.key = s["Key"]
        return s

    def lookup(self, callsign):
        """Callsign -> dict (call, name, country, grid, lat, lon, ...) or QrzError ('Not found: X', no session...)."""
        c = callsign.strip().upper()
        hit = self.cache.get(c)
        if hit and self.clock() - hit[0] < CACHE_S:
            return hit[1]
        for attempt in range(2):
            if not self.key:
                self.login()
            data, s = self._get({"s": self.key, "callsign": c})
            if data:
                info = summary(data)
                self.cache[c] = (self.clock(), info)
                return info
            err = s.get("Error", "")
            if "Session" in err or "Invalid session" in err or not s.get("Key"):
                self.key = ""                          # expired session: log in again once
                if attempt == 0:
                    continue
            raise QrzError("QRZ.com: " + (err or "no answer"))
        raise QrzError("QRZ.com: no answer")


def summary(d):
    name = " ".join(x for x in (d.get("fname", ""), d.get("name", "")) if x).strip()
    out = {"call": d.get("call", ""), "name": name or d.get("nickname", ""), "country": d.get("country", ""),
           "grid": d.get("grid", ""), "qth": d.get("addr2", ""), "state": d.get("state", ""),
           "lat": d.get("lat", ""), "lon": d.get("lon", ""), "image": d.get("image", ""),
           "class": d.get("class", ""), "qsl": d.get("qslmgr", ""),
           # v0.74.0 (the user, 31/12): everything useful of the station in the ROTATOR window
           "street": d.get("addr1", ""), "zip": d.get("zip", ""), "county": d.get("county", ""),
           "cqzone": d.get("cqzone", ""), "ituzone": d.get("ituzone", ""), "iota": d.get("iota", ""),
           "email": d.get("email", ""), "url": d.get("url", ""), "born": d.get("born", ""),
           "aliases": d.get("aliases", ""), "expires": d.get("expdate", ""),
           "lotw": d.get("lotw", ""), "eqsl": d.get("eqsl", ""), "mqsl": d.get("mqsl", "")}
    return {k: v for k, v in out.items() if v}
