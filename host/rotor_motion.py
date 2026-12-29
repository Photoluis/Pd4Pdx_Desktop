"""v0.53.0: motion of the rotator, measured from the positions it reports (any rotator: Prosistel, Combi-Track,
GS-232, SPID, rotctld). No Qt.

Per axis: angular speed (deg/s, signed), direction, target, time to arrive and three alarms, as the Pd4Pdx on the
Raspberry (v0063f-h, Combi-Track):
  STALLED  - a GOTO and the axis does not start within START_S
  BLOCKED  - the axis started and then stands still before the target for HALT_S (motor or axis jammed)
  SLOW     - moving, but over SLOW_S slower than SLOW_FRAC of the speed this axis usually has (learned from the
             completed moves; back to normal only above SLOW_BACK, hysteresis)
Each alarm is told once per GOTO. The positions of some rotators arrive every 2 s: a sample is kept when the value
changes, or every KEEP_S when it does not (so a standing axis shows 0 deg/s)."""
import collections
import statistics

START_S = 6.0            # the Prosistel Wi-Fi reports every 2 s: 4 s (the Pi) would be too short
HALT_S = 6.0
SLOW_S = 6.0
SLOW_FRAC = 0.5
SLOW_BACK = 0.65
KEEP_S = 2.5
MOVE_MIN_DEG = 0.3       # less than this between two samples = standing still (reading resolution)
ARRIVED_DEG = 1.5
DEFAULT_SPEED = 0.75     # deg/s before any move was measured (Combi-Track, 11/11 on the Pi)
HISTORY_S = 180.0
ALARMS = ("STALLED", "BLOCKED", "SLOW")


def ang_diff(a, b, wrap):
    """a - b in degrees; wrap = azimuth of a rotator that reports 0..360 (shortest way)."""
    d = a - b
    if wrap:
        d = (d + 180.0) % 360.0 - 180.0
    return d


class Axis:
    def __init__(self, name, wrap):
        self.name, self.wrap = name, wrap
        self.samples = collections.deque()           # (t, pos)
        self.curve = collections.deque()             # (t, deg/s signed) for the chart
        self.learned = collections.deque(maxlen=10)  # average speed of the completed moves
        self.move = None
        self.speed = 0.0
        self.alert = ""

    def expected(self):
        return statistics.median(self.learned) if self.learned else DEFAULT_SPEED

    def feed(self, t, pos):
        """New position (None = unknown). Returns a newly raised alarm ('' if none)."""
        if pos is None:
            return ""
        s = self.samples
        if not s or abs(ang_diff(pos, s[-1][1], self.wrap)) > 1e-6 or t - s[-1][0] >= KEEP_S:
            s.append((t, float(pos)))
        while s and t - s[0][0] > 30:
            s.popleft()
        self.speed = self.rate(t, 1.0)
        self.curve.append((t, self.speed))
        while self.curve and t - self.curve[0][0] > HISTORY_S:
            self.curve.popleft()
        return self.check(t, pos)

    def rate(self, t, win):
        """Signed deg/s between the newest sample and the newest one at least win seconds older."""
        s = self.samples
        if len(s) < 2:
            return 0.0
        t1, p1 = s[-1]
        old = None
        for tt, pp in reversed(s):
            if t1 - tt >= win:
                old = (tt, pp)
                break
        if old is None:
            return 0.0
        if t - t1 > KEEP_S + 1.0:                    # no news for a while: unknown, say standing
            return 0.0
        return ang_diff(p1, old[1], self.wrap) / (t1 - old[0])

    def moved_since(self, t0):
        """Largest distance from the position at t0 (degrees)."""
        base = None
        for tt, pp in self.samples:
            if tt <= t0:
                base = pp
        if base is None and self.samples:
            base = self.samples[0][1]
        return max((abs(ang_diff(pp, base, self.wrap)) for tt, pp in self.samples if tt >= t0), default=0.0)

    def still_for(self, t):
        """Seconds the axis has stayed within MOVE_MIN_DEG of its newest position (fast or slow reports alike)."""
        s = self.samples
        if not s:
            return 0.0
        p1, first = s[-1][1], s[-1][0]
        for tt, pp in reversed(s):
            if abs(ang_diff(pp, p1, self.wrap)) >= MOVE_MIN_DEG:
                break
            first = tt
        return t - first

    def goto(self, t, target, pos):
        if target is None or pos is None:
            self.move = None
            return
        m = self.move
        if m is not None and abs(ang_diff(target, m["target"], self.wrap)) < 20:
            m["target"] = float(target)               # tracking: a new step of the same move keeps the clock,
            return                                    # else a GOTO every 2 s would never let STALLED come
        self.move = {"t0": t, "p0": float(pos), "target": float(target), "started": None, "told": set()}
        self.alert = ""

    def stop(self):
        self.move = None
        self.alert = ""

    def remaining(self, pos):
        m = self.move
        if m is None or pos is None:
            return None
        return abs(ang_diff(m["target"], pos, self.wrap))

    def eta(self, pos):
        rem = self.remaining(pos)
        if rem is None:
            return None
        v = abs(self.speed) if abs(self.speed) > 0.05 else self.expected()
        return rem / v

    def check(self, t, pos):
        m = self.move
        if m is None:
            self.alert = ""
            return ""
        rem = self.remaining(pos)
        dist = abs(ang_diff(m["target"], m["p0"], self.wrap))
        if m["started"] is None and abs(ang_diff(pos, m["p0"], self.wrap)) >= MOVE_MIN_DEG:
            m["started"] = t
        if dist < ARRIVED_DEG:                        # nothing to do on this axis
            self.move = None
            return ""
        if rem <= ARRIVED_DEG:                        # arrived: learn the speed of this move
            if m["started"] is not None and dist >= 3 and t > m["started"]:
                self.learned.append(dist / (t - m["started"]))
            self.move, self.alert = None, ""
            return ""
        alert = ""
        if m["started"] is None:
            if t - m["t0"] > START_S:
                alert = "STALLED"
        else:
            if self.still_for(t) > HALT_S and t - m["started"] > HALT_S:
                alert = "BLOCKED"
            elif t - m["started"] > SLOW_S and self.still_for(t) <= KEEP_S + 0.5:   # standing = wait for BLOCKED
                v = abs(self.rate(t, SLOW_S))
                lim = (SLOW_BACK if self.alert == "SLOW" else SLOW_FRAC) * self.expected()
                if v < lim:
                    alert = "SLOW"
        new = ""
        if alert != self.alert:
            self.alert = alert
            if alert and alert not in m["told"]:
                m["told"].add(alert)
                new = alert
        return new

    def direction(self):
        """'CW' / 'CCW' (AZ), 'UP' / 'DOWN' (EL), '' standing."""
        if abs(self.speed) < 0.05:
            return ""
        if self.name == "AZ":
            return "CW" if self.speed > 0 else "CCW"
        return "UP" if self.speed > 0 else "DOWN"


class Motion:
    """The two axes. feed() returns the alarms raised now as [(axis, alarm)]."""

    def __init__(self, az_wraps=True):
        self.az = Axis("AZ", az_wraps)
        self.el = Axis("EL", False)

    def goto(self, t, az, el, cur_az, cur_el):
        self.az.goto(t, az, cur_az)
        self.el.goto(t, el, cur_el)

    def stop(self):
        self.az.stop()
        self.el.stop()

    def feed(self, t, az, el):
        out = []
        for ax, pos in ((self.az, az), (self.el, el)):
            a = ax.feed(t, pos)
            if a:
                out.append((ax.name, a))
        return out

    def alerts(self):
        return [(ax.name, ax.alert) for ax in (self.az, self.el) if ax.alert]
