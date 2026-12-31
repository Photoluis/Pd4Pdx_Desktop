"""v0.57.1 (the user, 30/12): AMSAT live OSCAR satellite status (https://status.amsat.org/), no Qt.

One request an hour (the page itself: every satellite/mode row, the colour of each time cell and the reports behind
it: status, callsign, grid, UTC time). The colour of the newest reported cell is the status AMSAT shows:
  #648fff active · #ffb000 telemetry / beacon only · #dc267f not heard · #fe6100 conflicting reports.
Struck-out reports ("corrected by a later report") are ignored. Last good result cached in
%LOCALAPPDATA%\\Pd4Pdx_Desktop\\amsat_status.json.
"""
import datetime
import html
import json
import os
import re
import urllib.request

URL = "https://status.amsat.org/"
COLORS = {"648fff": "active", "ffb000": "beacon", "dc267f": "not_heard", "fe6100": "conflict"}
STATUS_TEXT = {"active": "Active", "beacon": "Telemetry / beacon only", "not_heard": "Not heard",
               "conflict": "Conflicting reports", "none": "No reports"}
STATUS_COLOR = {"active": "#648fff", "beacon": "#ffb000", "not_heard": "#dc267f", "conflict": "#fe6100",
                "none": "#59636e"}
ROW_RE = re.compile(r'<tr>\s*<td align="right"><a[^>]*>([^<]+)</a></td>(.*?)</tr>', re.S)
CELL_RE = re.compile(r'<td width=9 bgcolor="#?([0-9A-Fa-f]{6})">(?:<a[^>]*docTips\.show\(\'(a\d+)\'\))?')
TIP_RE = re.compile(r"tips\.(a\d+)\s*=\s*new Array\([^']*'((?:[^'\\]|\\.)*)'\);")


def cache_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.config")
    return os.path.join(base, "Pd4Pdx_Desktop", "amsat_status.json")


def split_name(row):
    """'AO-91_[FM]' -> ('AO-91', 'FM'); 'AO-129_[U/u_Digi]' -> ('AO-129', 'U/u Digi')."""
    row = html.unescape(row).strip()
    m = re.match(r"(.+?)_\[(.*)\]$", row)
    if not m:
        return row, ""
    return m.group(1), m.group(2).replace("_", " ")


def our_name(base):
    """AMSAT row name -> name of the Pd4Pdx list (satellites.ALIASES: one list for every tool)."""
    import satellites
    return satellites.canonical(base)


def parse_tip(text):
    """Reports of one cell: [{status, call, grid, time}] (struck-out ones dropped)."""
    out = []
    for part in re.split(r"<br><br>", text):
        if "<s>" in part:
            continue
        bits = [html.unescape(re.sub(r"<[^>]+>", "", b)).strip() for b in part.split("<br>")]
        bits = [b for b in bits if b]
        if len(bits) < 4 or "UTC" not in bits[3]:
            continue
        try:
            t = datetime.datetime.strptime(bits[3].replace(" UTC", ""), "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        out.append({"status": bits[0], "call": bits[1], "grid": bits[2], "time": t.strftime("%Y-%m-%d %H:%M")})
    return out


def parse(page):
    """{satellite: {"amsat": base, "modes": [{mode, row, status, cells, reports}]}} sorted by satellite."""
    tips = {k: parse_tip(v.replace("\\'", "'")) for k, v in TIP_RE.findall(page)}
    sats = {}
    for row, body in ROW_RE.findall(page):
        base, mode = split_name(row)
        cells, status, reports = [], "none", []
        for color, tip in CELL_RE.findall(body):
            st = COLORS.get(color.lower(), "none")
            cells.append(st)
            if st != "none" and status == "none":
                status = st                         # newest cell with a report (left = newest)
            if tip:
                reports.extend(tips.get(tip, []))
        reports.sort(key=lambda r: r["time"], reverse=True)
        sats.setdefault(our_name(base), {"amsat": base, "modes": []})["modes"].append(
            {"mode": mode, "row": html.unescape(row), "status": status, "cells": cells, "reports": reports[:12]})
    return dict(sorted(sats.items()))


def overall(sat):
    """Status of a satellite from its modes: active wins, then beacon, conflict, not heard."""
    order = ("active", "beacon", "conflict", "not_heard", "none")
    have = {m["status"] for m in sat["modes"]}
    for s in order:
        if s in have:
            return s
    return "none"


def last_report(sat):
    rs = [r for m in sat["modes"] for r in m["reports"]]
    return max(rs, key=lambda r: r["time"]) if rs else None


def fetch(timeout=25):
    req = urllib.request.Request(URL, headers={"User-Agent": "Pd4Pdx-Desktop"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def update(get=fetch, path=None):
    """Fetch + parse + cache. Returns (data, fetched UTC string). Raises on failure (the cache stays)."""
    data = parse(get())
    if not data:
        raise ValueError("no satellite rows in the page")
    when = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    path = path or cache_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"fetched": when, "sats": data}, f)
    except OSError:
        pass
    return data, when


def load_cache(path=None):
    try:
        with open(path or cache_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d.get("sats", {}), d.get("fetched", "")
    except (OSError, ValueError):
        return {}, ""
