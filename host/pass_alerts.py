"""v0.68.0: alerts of the satellite passes on the phone (no Qt here, tested alone).

ntfy (https://ntfy.sh, free app for iPhone and Android): the alerts of the next 3 days are SCHEDULED on the ntfy
server, so they arrive also with the PC off. Every alert has its own sequence id: when the elements change, the new
time replaces the old one; an alert that is no longer wanted is cancelled.
WhatsApp (https://www.callmebot.com, free, personal use): sent at the right moment, only while the program is open.

The channel name is the only secret of an ntfy channel: random, kept in pass_alerts.json (not in the settings export).
The messages hold the satellite, the times, the azimuth and the frequency: never the callsign or the locator.
"""
import datetime
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

import sat_track as S
import satellites
from i18n import T

HOURS = 71.5                    # ntfy keeps a scheduled message for 3 days at most
MIN_AHEAD_S = 30                # ntfy: at least 10 s
MAX_PENDING = 100               # alerts kept on the server
DAY_BUDGET = 220                # requests in 24 h (ntfy.sh free: 250 messages a day)
BURST = 40                      # requests of one round, the nearest alerts first (ntfy.sh: 60, then 1 every 5 s)
NEXT_BURST_S = 210              # the others after this time: the service is never blocked waiting
SAME_PASS_S = 1200              # two AOS closer than this = the same pass with newer elements
MOVED_S = 45                    # an alert is sent again only when its time moved more than this
DEFAULTS = {"on": False, "sats": ["ISS"], "min_el": 20, "leads": [30, 5], "quiet_on": True, "quiet_from": 23,
            "quiet_to": 7, "ntfy_on": True, "server": "https://ntfy.sh", "topic": "", "wa_on": False,
            "wa_phone": "", "wa_key": ""}


def path():
    p = os.environ.get("PD4PDX_PASS_ALERTS")
    if p:
        return p
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    return os.path.join(base, "Pd4Pdx_Desktop", "pass_alerts.json")


def new_topic():
    return "pd4pdx-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(14))


def load(p=None):
    """(settings, state). state = {"sent": {id: {...}}, "wa": {id: time}, "log": [times of the requests]}"""
    try:
        with open(p or path(), encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    cfg = dict(DEFAULTS)
    cfg.update({k: v for k, v in (d.get("settings") or {}).items() if k in DEFAULTS})
    if not cfg["topic"]:
        cfg["topic"] = new_topic()
    state = {"sent": {}, "wa": {}, "log": []}
    state.update({k: v for k, v in (d.get("state") or {}).items() if k in state})
    return cfg, state


def save(cfg, state, p=None):
    p = p or path()
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"settings": cfg, "state": state}, f, indent=1)
    os.replace(tmp, p)


# --- plan ----------------------------------------------------------------------------------------------------------
def ts(utc):
    return utc.replace(tzinfo=datetime.timezone.utc).timestamp()


def hhmm(t):
    return datetime.datetime.fromtimestamp(t).strftime("%H:%M")


def quiet(t, cfg):
    """True when the local hour of t is in the quiet hours (also across midnight)."""
    a, b = int(cfg["quiet_from"]), int(cfg["quiet_to"])
    if not cfg["quiet_on"] or a == b:
        return False
    h = datetime.datetime.fromtimestamp(t).hour
    return a <= h < b if a < b else h >= a or h < b


def frequency(name, txs):
    """The transmitter to show: SSTV or FM first, then the first one of the list."""
    rows = [r for r in txs.get(name.upper(), []) if r[3]]
    for cls in ("SSTV", "FM", "SSB"):
        for r in rows:
            if r[6] == cls:
                return f"{S.centre(r[3], r[4]):.3f} MHz {cls}"
    return f"{S.centre(rows[0][3], rows[0][4]):.3f} MHz {rows[0][6]}" if rows else ""


def message(name, p, lead, freq):
    """(title, text) of an alert. p = (aos, tca, max_el, los, az_aos, az_los), local time in the text."""
    aos, tca, mx, los, az0, az1 = p
    title = T("{sat} in {n} min · max {el}°").format(sat=name, n=lead, el=round(mx))
    text = f"AOS {hhmm(ts(aos))} (AZ {az0:.0f}°) · MAX {hhmm(ts(tca))} {mx:.0f}° · LOS {hhmm(ts(los))} (AZ {az1:.0f}°)"
    return title, text + (f"\n{freq}" if freq else "")


def plan(cfg, lat, lon, tle, txs, now=None, hours=HOURS):
    """Alerts due in the next hours, in order of time: [{sat, aos, lead, at, el, los, title, text}] (epoch seconds)."""
    now = time.time() if now is None else now
    start = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).replace(tzinfo=None)
    leads = sorted({int(x) for x in cfg["leads"] if int(x) > 0})
    out = []
    for name in dict.fromkeys(cfg["sats"]):
        b = S.body(name, tle)
        if b is None:
            continue
        try:
            ps = S.passes(b, S.observer(lat, lon), start, hours + 2, 60)
        except (ValueError, RuntimeError):
            continue
        freq = frequency(name, txs)
        for p in ps:
            if p[2] < cfg["min_el"]:
                continue
            for lead in leads:
                at = ts(p[0]) - lead * 60
                if not now + MIN_AHEAD_S < at < now + hours * 3600 or quiet(at, cfg):
                    continue
                title, text = message(name, p, lead, freq)
                out.append({"sat": name, "aos": ts(p[0]), "los": ts(p[3]), "el": p[2], "lead": lead, "at": at,
                            "title": title, "text": text})
    out.sort(key=lambda a: (a["at"], a["sat"]))
    return out


# --- network -------------------------------------------------------------------------------------------------------
def http(method, url, data=None, headers=None, timeout=15):
    """(status, text). Network failures raise OSError."""
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"User-Agent": "Pd4Pdx-Desktop", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(20000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(2000).decode("utf-8", "replace")


def server_of(cfg):
    s = str(cfg["server"] or DEFAULTS["server"]).strip().rstrip("/")
    return s if re.match(r"https?://", s) else "https://" + s


def channel_url(cfg):
    return f"{server_of(cfg)}/{cfg['topic']}"


def ntfy_publish(server, topic, title, text, at=None, seq=None, call=http):
    d = {"topic": topic, "title": title, "message": text, "tags": ["satellite"], "priority": 4}
    if at:
        d["delay"] = str(int(at))
    if seq:
        d["sequence_id"] = seq
    return call("POST", server, json.dumps(d).encode("utf-8"), {"Content-Type": "application/json"})


def ntfy_cancel(server, topic, seq, call=http):
    return call("DELETE", f"{server}/{topic}/{seq}")


def whatsapp(cfg, text, call=http):
    """(ok, answer) from CallMeBot."""
    phone = re.sub(r"[^\d+]", "", cfg["wa_phone"])
    q = urllib.parse.urlencode({"phone": phone, "text": text, "apikey": cfg["wa_key"].strip()})
    status, body = call("GET", "https://api.callmebot.com/whatsapp.php?" + q)
    plain = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", body)).strip()
    return status == 200 and not re.search(r"invalid|error|not (?:valid|allowed)", plain, re.I), plain[:160]


class Limit(Exception):
    """Too many requests (ours or the server's): the rest at the next round."""


def sync(cfg, state, alerts, now=None, call=http, stop=lambda: False, log=None):
    """Bring the scheduled alerts of the server to `alerts` (empty = cancel all of them). Changes `state`;
    `log(state)` after each accepted request, so nothing is lost if the program closes in the middle.
    Returns {"new", "moved", "cancelled", "pending", "left"}; raises OSError without network."""
    now = time.time() if now is None else now
    server, topic = server_of(cfg), cfg["topic"]
    sent = state["sent"]
    for k in [k for k, e in sent.items() if e["at"] <= now]:
        del sent[k]
    state["log"] = [t for t in state["log"] if t > now - 86400]
    wanted = alerts[:MAX_PENDING] if cfg["on"] and cfg["ntfy_on"] else []
    jobs, used = [], set()
    for a in wanted:
        k = next((k for k, e in sent.items() if k not in used and e["sat"] == a["sat"] and e["lead"] == a["lead"]
                  and e["server"] == server and e["topic"] == topic and abs(e["aos"] - a["aos"]) < SAME_PASS_S), None)
        fp = hashlib.sha1((a["title"].split("·")[0] + a["text"].partition("\n")[2]).encode("utf-8")).hexdigest()[:10]
        if k is not None:
            used.add(k)
            if abs(sent[k]["at"] - a["at"]) <= MOVED_S and sent[k]["fp"] == fp:
                continue
        seq = k or f"p{secrets.token_hex(6)}"
        used.add(seq)
        jobs.append((a["at"], "moved" if k else "new", seq, a, fp))
    drop = [(0, "cancelled", k, e, None) for k, e in sent.items() if k not in used]
    out = {"new": 0, "moved": 0, "cancelled": 0, "pending": 0, "left": 0}
    jobs = drop + sorted(jobs, key=lambda j: j[0])
    done = 0
    try:
        for _at, kind, seq, a, fp in jobs:
            if stop():
                break
            if done >= BURST or len(state["log"]) >= DAY_BUDGET:
                raise Limit
            if kind == "cancelled":
                status, _ = ntfy_cancel(a["server"], a["topic"], seq, call)
                if status == 404:
                    status = 200
            else:
                status, _ = ntfy_publish(server, topic, a["title"], a["text"], a["at"], seq, call)
            if status == 429:
                raise Limit
            if not 200 <= status < 300:
                raise OSError(f"ntfy: HTTP {status}")
            state["log"].append(now)
            if kind == "cancelled":
                del sent[seq]
            else:
                sent[seq] = {"sat": a["sat"], "aos": a["aos"], "lead": a["lead"], "at": a["at"], "fp": fp,
                             "server": server, "topic": topic}
            done += 1
            out[kind] += 1
            if log:
                log(state)
    except Limit:
        pass
    out["left"] = len(jobs) - done
    out["pending"] = len(sent)
    return out


def due_whatsapp(alerts, state, now=None):
    """The alerts to send now by WhatsApp (each one only once; not after a long standby)."""
    now = time.time() if now is None else now
    state["wa"] = {k: t for k, t in state["wa"].items() if t > now - 86400}
    out = []
    for a in alerts:
        k = f"{a['sat']}|{a['lead']}"
        if 0 <= now - a["at"] <= 90 and abs(state["wa"].get(k, 0) - a["at"]) > SAME_PASS_S:
            state["wa"][k] = a["at"]
            out.append(a)
    return out


def tle_age_h(p=None):
    try:
        return (time.time() - os.path.getmtime(p or satellites.cache_path())) / 3600.0
    except OSError:
        return None
