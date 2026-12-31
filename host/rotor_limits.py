"""v0.57.0 (the user, 30/12): manual travel limits of the rotator and a soft start / soft stop ramp.

Rotators are often installed where they cannot reach their full end stops (a wall, a cable, a mast guy, an
elevation axis that touches the tower). The limits here are ours, in front of the controller's own stops:
every GOTO (button, tracking, TROPO, map) is clamped into them, and a target outside is reported.

Azimuth range: the arc from AZ MIN clockwise to AZ MAX (it may cross North, e.g. 300 -> 60). 0 -> 360 = no limit.
The rotator is assumed to move along the arc without crossing the dead zone (as a controller with stops does).

Ramp: our controllers are on/off (GS-232, Prosistel, Combi-Track, SPID: no speed command we can rely on), so the
ramp is made with GOTO steps: short ones while it starts, one long one in the middle, short ones while it
arrives. Each step is sent when the previous one is reached (within the tolerance) or after a time-out. Mode:
off, near the limits only (start or end within the ramp distance of a limit), always (moves longer than 2 ramps).
"""

AZ_FULL = (0.0, 360.0)
EL_FULL = (0.0, 90.0)
RAMP_MODES = ("off", "limits", "always")
ACCEL = (0.25, 0.6, 1.0)        # fractions of the ramp distance, start
DECEL = (1.0, 0.45, 0.15)       # fractions of the ramp distance before the target, end


class Limits:
    def __init__(self, az_min=0.0, az_max=360.0, el_min=0.0, el_max=90.0):
        self.az_min, self.az_max = float(az_min) % 360, float(az_max)
        if self.az_max != 360.0:
            self.az_max %= 360
        self.el_min, self.el_max = float(min(el_min, el_max)), float(max(el_min, el_max))

    @classmethod
    def from_settings(cls, get):
        def f(key, d):
            try:
                return float(get(key, d))
            except (TypeError, ValueError):
                return d
        return cls(f("rot_az_min", 0.0), f("rot_az_max", 360.0), f("rot_el_min", 0.0), f("rot_el_max", 90.0))

    def az_full(self):
        return self.az_min == 0.0 and self.az_max == 360.0

    def arc(self):
        """Length of the allowed azimuth arc (degrees)."""
        if self.az_full():
            return 360.0
        return (self.az_max - self.az_min) % 360 or 360.0

    def u(self, az):
        """Position along the arc (0 = AZ MIN). Full range: the azimuth itself."""
        return float(az) % 360 if self.az_full() else (float(az) - self.az_min) % 360

    def az_of(self, u):
        return u % 360 if self.az_full() else (self.az_min + u) % 360

    def az_ok(self, az):
        return self.az_full() or self.u(az) <= self.arc() + 1e-9

    def clamp(self, az, el=None):
        """(az, el, clipped): the target moved into the limits (azimuth to the nearer end of the arc)."""
        clipped = False
        if az is not None and not self.az_ok(az):
            u, arc = self.u(az), self.arc()
            az = self.az_max if (u - arc) < (360 - u) else self.az_min
            clipped = True
        if el is not None:
            e = max(self.el_min, min(self.el_max, float(el)))
            clipped = clipped or abs(e - float(el)) > 1e-9
            el = e
        return az, el, clipped

    def describe(self):
        a = "AZ 0-360" if self.az_full() else f"AZ {self.az_min:.0f}→{self.az_max:.0f}"
        return f"{a} · EL {self.el_min:.0f}-{self.el_max:.0f}"


def near_limit(limits, u, e, ramp):
    """True if the arc position u / elevation e is within `ramp` degrees of a limit of a limited axis."""
    if u < ramp or limits.arc() - u < ramp:          # also the controller's own stops at 0 / 360
        return True
    if e is not None and (e - limits.el_min < ramp or limits.el_max - e < ramp):
        return True
    return False


def plan(limits, cur_az, cur_el, az, el, ramp=10.0, mode="limits"):
    """Way-points [(az, el), ...] from the present position to the (already clamped) target; the last is the
    target. One point = direct GOTO."""
    if mode == "off" or ramp <= 0 or cur_az is None:
        return [(az, el)]
    u0, u1 = limits.u(cur_az), limits.u(az)
    du = u1 - u0          # along the arc (full range: 0..360 with the stops at North), never through the stops
    de = (el - cur_el) if (el is not None and cur_el is not None) else 0.0
    dist = max(abs(du), abs(de))
    if dist <= ramp:
        return [(az, el)]
    if mode == "limits" and not (near_limit(limits, u0, cur_el, ramp) or near_limit(limits, u1, el, ramp)):
        return [(az, el)]
    if mode == "limits":
        start = near_limit(limits, u0, cur_el, ramp)
        end = near_limit(limits, u1, el, ramp)
    else:
        start = end = True
    if dist < 2 * ramp:                          # short move: only the end (or start) ramp, half size
        ramp = dist / 2
    fr = []
    if start:
        fr += [a * ramp / dist for a in ACCEL]
    if end:
        fr += [1 - d * ramp / dist for d in DECEL]
    fr = sorted(f for f in set(round(x, 6) for x in fr) if 0 < f < 1)
    pts = []
    for f in fr:
        pa = limits.az_of(u0 + du * f)
        pe = None if el is None else (cur_el + de * f if cur_el is not None else el)
        pts.append((round(pa, 1), None if pe is None else round(pe, 1)))
    pts.append((az, el))
    return pts


class RampDriver:
    """Sends the way-points one after the other. feed() -> the next (az, el) to send, or None."""
    TOL = 2.0
    TIMEOUT_S = 40.0

    def __init__(self):
        self.points = []
        self.sent_t = 0.0

    def start(self, points, t):
        self.points = list(points)
        self.sent_t = t
        return self.points[0] if self.points else None

    def active(self):
        return len(self.points) > 1

    def stop(self):
        self.points = []

    def feed(self, t, az, el):
        if len(self.points) < 2 or az is None:
            return None
        ta, te = self.points[0]
        d_az = abs((ta - az + 180) % 360 - 180)
        ok = d_az <= self.TOL and (te is None or el is None or abs(te - el) <= self.TOL)
        if ok or t - self.sent_t > self.TIMEOUT_S:
            self.points.pop(0)
            self.sent_t = t
            return self.points[0]
        return None
