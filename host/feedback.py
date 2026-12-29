"""v0.43.0: registration and feedback of the users, points, ranks and medals (no Qt).

The program never sends anything by itself: the user registers (callsign, name, consent), writes a feedback and
presses SEND. The feedback goes to the web app of the Google Apps Script written for this program
(tools/feedback/Code.gs, installed by the author on his own Google account: address in FEEDBACK_URL or in the
settings); without an address or without internet it waits in a local queue and leaves at the next SEND.

Points: 1 = a rating only, 5 = a comment or a suggestion, 10 = a bug report with the steps or the review of a
module tested on the air. The server keeps the true total (it receives the same rules); the local total is an
estimate from what this PC sent.
"""
import datetime
import json
import os
import platform
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid

FEEDBACK_URL = "https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec"
# v0.47.0: the author's Apps Script web app; the same address without ?action= is the public leaderboard page

# (points from, rank) Italian army ranks, as asked by the author
RANKS = [(0, "Recluta"), (5, "Caporale"), (15, "Sergente"), (30, "Maresciallo"), (50, "Sottotenente"),
         (80, "Tenente"), (120, "Capitano"), (170, "Maggiore"), (240, "Colonnello"), (350, "Generale")]

KINDS = {                          # key: (label, points)
    "rating": ("Rating only", 1),
    "comment": ("Comment", 5),
    "idea": ("Suggestion", 5),
    "bug": ("Bug report (with the steps)", 10),
    "review": ("Module review (tested on the air)", 10),
}

MODULES = ["General", "DATV TX", "DATV RX", "Spectrum / band plan", "DATV TROPO", "QSO log (ADIF)",
           "SSTV", "SSDV", "CW TX", "CW RX", "Voice (FM · AM · SSB)", "RX DSP MONITOR", "Satellites",
           "Rotator", "Telemetry UmKA-1", "APRS / packet", "BPSK beacons", "HSmodem", "Installer"]
REVIEW_MODULES = MODULES[1:]       # the modules to review (General is not one)

MIN_TEXT = {"comment": 20, "idea": 20, "bug": 40, "review": 40}


def points_of(item):
    """Points of one feedback (the same rule as the server)."""
    kind = item.get("kind", "rating")
    text = (item.get("text") or "").strip()
    if kind == "rating":
        return 1
    if len(text) < MIN_TEXT.get(kind, 0):
        return 1                    # too short: counted as a rating
    return KINDS.get(kind, ("", 1))[1]


def rank_of(points):
    """(index, name, from, next_from or None)."""
    idx = 0
    for i, (lo, _name) in enumerate(RANKS):
        if points >= lo:
            idx = i
    nxt = RANKS[idx + 1][0] if idx + 1 < len(RANKS) else None
    return idx, RANKS[idx][1], RANKS[idx][0], nxt


MEDALS = [                         # key, name, how
    ("first", "First feedback", "send the first feedback"),
    ("bug_hunter", "Bug hunter", "send a bug report with the steps"),
    ("five_bugs", "Exterminator", "send 5 bug reports"),
    ("reviewer", "Reviewer", "review 5 different modules"),
    ("all_modules", "Field tester", "review all the modules"),
    ("ten", "Loyal", "send 10 feedbacks"),
    ("ideas", "Inventor", "send 5 suggestions"),
    ("qo100", "QO-100 operator", "review a module on QO-100 (DATV TX, DATV RX or RX DSP MONITOR)"),
    ("sat", "Satellite chaser", "review Satellites, Rotator or Telemetry"),
    ("general", "General", "reach the rank of Generale"),
]


def medals_of(history):
    """Medals earned with the feedbacks of this list."""
    kinds = [h.get("kind") for h in history]
    reviewed = {h.get("module") for h in history if h.get("kind") == "review" and points_of(h) >= 10}
    bugs = sum(1 for h in history if h.get("kind") == "bug" and points_of(h) >= 10)
    pts = sum(points_of(h) for h in history)
    got = set()
    if history:
        got.add("first")
    if bugs >= 1:
        got.add("bug_hunter")
    if bugs >= 5:
        got.add("five_bugs")
    if len(reviewed) >= 5:
        got.add("reviewer")
    if set(REVIEW_MODULES) <= reviewed:
        got.add("all_modules")
    if len(history) >= 10:
        got.add("ten")
    if kinds.count("idea") >= 5:
        got.add("ideas")
    if reviewed & {"DATV TX", "DATV RX", "RX DSP MONITOR"}:
        got.add("qo100")
    if reviewed & {"Satellites", "Rotator", "Telemetry UmKA-1"}:
        got.add("sat")
    if pts >= RANKS[-1][0]:
        got.add("general")
    return [m for m in MEDALS if m[0] in got]


def data_dir():
    d = os.environ.get("PD4PDX_FEEDBACK_DIR")
    if not d:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".config")
        d = os.path.join(base, "Pd4Pdx_Desktop", "feedback")
    os.makedirs(d, exist_ok=True)
    return d


def valid_call(call):
    c = (call or "").strip().upper()
    return 3 <= len(c) <= 12 and c.replace("/", "").isalnum() and any(ch.isdigit() for ch in c) \
        and any(ch.isalpha() for ch in c)


class Store:
    """profile.json (registration + token), history.jsonl (everything written here), outbox.jsonl (not sent)."""

    def __init__(self, folder=None):
        self.dir = folder or data_dir()
        self.lock = threading.Lock()

    def path(self, name):
        return os.path.join(self.dir, name)

    # --- registration
    def profile(self):
        try:
            with open(self.path("profile.json"), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def registered(self):
        p = self.profile()
        return bool(p.get("token") and p.get("call") and p.get("consent"))

    def register(self, call, name, consent, public=True, email="", privacy=True):
        if not valid_call(call):
            raise ValueError("callsign not valid")
        if not consent:
            raise ValueError("the consent is needed to send feedbacks")
        p = self.profile()
        p.update(call=call.strip().upper(), name=(name or "").strip()[:60], consent=True, public=bool(public),
                 email=(email or "").strip()[:80], token=p.get("token") or uuid.uuid4().hex,
                 registered=p.get("registered") or now(), privacy=bool(privacy))   # v0.47.3: notice accepted
        self._write("profile.json", p)
        return p

    def forget(self):
        """The registration is deleted on this PC (the history stays)."""
        try:
            os.remove(self.path("profile.json"))
        except OSError:
            pass

    def _write(self, name, obj):
        tmp = self.path(name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path(name))

    # --- feedbacks
    def _read_lines(self, name):
        out = []
        try:
            with open(self.path(name), encoding="utf-8") as fh:
                for line in fh:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
        return out

    def history(self):
        return self._read_lines("history.jsonl")

    def outbox(self):
        return self._read_lines("outbox.jsonl")

    def add(self, kind, module, rating, text, version=""):
        if not self.registered():
            raise ValueError("register first")
        if kind not in KINDS:
            raise ValueError("kind")
        item = {"id": uuid.uuid4().hex, "time": now(), "kind": kind, "module": module if module in MODULES
                else "General", "rating": max(0, min(5, int(rating or 0))), "text": (text or "").strip()[:4000],
                "version": version, "os": f"{platform.system()} {platform.release()}"}
        item["points"] = points_of(item)
        with self.lock:
            for name in ("history.jsonl", "outbox.jsonl"):
                with open(self.path(name), "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        return item

    def _set_outbox(self, items):
        with self.lock:
            tmp = self.path("outbox.jsonl.tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                for it in items:
                    fh.write(json.dumps(it, ensure_ascii=False) + "\n")
            os.replace(tmp, self.path("outbox.jsonl"))

    def points(self):
        return sum(points_of(h) for h in self.history())

    def payload(self, item):
        p = self.profile()
        return {"action": "feedback", "token": p.get("token"), "call": p.get("call"), "name": p.get("name"),
                "public": bool(p.get("public")), "email": p.get("email", ""), **item}

    def flush(self, url, post=None, timeout=15):
        """Send the queue to the web app: (sent, left, error). post(url, dict) -> dict is for the tests."""
        if not url:
            return 0, len(self.outbox()), "no address of the feedback server"
        post = post or http_post
        items, sent, err = self.outbox(), 0, ""
        left = []
        for it in items:
            if err:
                left.append(it)
                continue
            try:
                answer = post(url, self.payload(it), timeout)
                if not answer.get("ok"):
                    raise RuntimeError(answer.get("error") or "refused")
                sent += 1
                if "points" in answer:                 # the server total
                    p = self.profile()
                    p["server_points"] = int(answer["points"])
                    self._write("profile.json", p)
            except Exception as e:                     # network, server: the rest waits
                err = str(e)
                left.append(it)
        self._set_outbox(left)
        return sent, len(left), err


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def http_post(url, data, timeout=15):
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "text/plain;charset=utf-8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:     # Apps Script answers after a redirect
        return json.loads(r.read().decode("utf-8"))


def leaderboard(url, get=None, timeout=15):
    """[{call, points, rank, medals}] of the users who said yes to the public leaderboard."""
    if not url:
        raise ValueError("no address of the feedback server")
    get = get or (lambda u, t: json.loads(urllib.request.urlopen(u, timeout=t).read().decode("utf-8")))
    sep = "&" if "?" in url else "?"
    answer = get(url + sep + urllib.parse.urlencode({"action": "leaderboard"}), timeout)
    rows = answer.get("rows", []) if isinstance(answer, dict) else []
    return [{"call": str(r.get("call", "")), "points": int(r.get("points", 0)),
             "rank": rank_of(int(r.get("points", 0)))[1], "medals": int(r.get("medals", 0))} for r in rows]
