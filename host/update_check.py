"""v0.50.0: is there a newer Pd4Pdx Desktop on GitHub? Asked once at start (background thread), only the public
'latest release' of the repository; nothing about the user is sent (generic User-Agent, no settings)."""
import json
import re
import urllib.request

API = "https://api.github.com/repos/Photoluis/Pd4Pdx_Desktop/releases/latest"
PAGE = "https://github.com/Photoluis/Pd4Pdx_Desktop/releases/latest"


def version_tuple(text):
    nums = re.findall(r"\d+", str(text or ""))
    return tuple(int(n) for n in nums[:3]) if nums else ()


def newer(remote, local):
    r, l_ = version_tuple(remote), version_tuple(local)
    return bool(r) and bool(l_) and r > l_


def fetch(timeout=8.0, opener=None):
    """{'version', 'url', 'notes'} of the latest release, or None (no internet, rate limit...)."""
    req = urllib.request.Request(API, headers={"User-Agent": "Pd4Pdx-Desktop-update-check",
                                               "Accept": "application/vnd.github+json"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None
    if data.get("draft") or data.get("prerelease") or not data.get("tag_name"):
        return None
    return {"version": str(data["tag_name"]).lstrip("vV"), "url": data.get("html_url") or PAGE,
            "notes": str(data.get("body") or "")}
