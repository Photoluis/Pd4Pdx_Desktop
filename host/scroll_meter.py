"""Speed of a waterfall against the expected one (v0.66.0).

Each spectrum counts the rows really added to its waterfall in the last seconds and compares them with the rhythm of
its source: "4.0/s · 100 %" green, below 90 % amber, below 70 % red (receiver or PC too slow, blocks lost).
Rows of a scan have no fixed rhythm: only the rate is shown, in grey. View > Waterfall speed switches it on and off."""
from collections import deque
import time

from qt import QtCore, QtGui

ON = True
LOWERED_FROM = 0                  # v0.67.0: speed chosen by the user while the sensor keeps a lower one, 0 = none
WINDOW_S = 6.0                    # rows of the last seconds (bursts of the GUI must not make it jump)
MIN_S = 2.5                       # nothing is shown before
GAP_S = 5.0                       # no rows for longer = the reception was stopped: a new count
GOOD, LOW = 90, 70


class ScrollMeter:
    def __init__(self, expected=None, clock=time.monotonic):
        self.expected, self.clock = expected, clock      # rows per second, None = no fixed rhythm
        self.rows, self.start = deque(), None

    def reset(self):
        self.rows.clear()
        self.start = None

    def add(self, n=1, expected=None):
        """n rows added now; another expected rhythm (another source) starts a new count."""
        now = self.clock()
        if expected != self.expected or (self.rows and now - self.rows[-1][0] > GAP_S):
            self.reset()
        self.expected = expected
        if self.start is None:
            self.start = now                              # these rows belong to the time before
            return
        self.rows.append((now, n))
        while self.rows and self.rows[0][0] <= now - WINDOW_S:
            self.rows.popleft()

    def value(self):
        """(rows per second, % of the expected or None), None = not known (just started or stopped)."""
        now = self.clock()
        if self.start is None or not self.rows or now - self.start < MIN_S or now - self.rows[-1][0] > GAP_S:
            return None
        first = max(self.start, now - WINDOW_S)
        rate = sum(n for t, n in self.rows if t > first) / (now - first)
        return rate, None if not self.expected else min(100, int(round(100 * rate / self.expected)))


def color(pct):
    return "#9fb4c2" if pct is None else "#32ff6e" if pct >= GOOD else "#ffb020" if pct >= LOW else "#ff5050"


def paint(p, right, top, meter):
    """Small label with its right edge at `right`; returns its width (0 = nothing drawn)."""
    v = meter.value() if ON else None
    if v is None:
        return 0
    text = f"▼ {v[0]:.1f}/s" + ("" if v[1] is None else f" · {v[1]} %")
    col = color(v[1])
    if LOWERED_FROM and v[1] is not None:                 # as expected, but the PC cannot do the speed chosen
        text += f" · PC ↓ {LOWERED_FROM}/s"
        col = "#ffb020" if v[1] >= GOOD else col
    p.save()
    p.setFont(QtGui.QFont("Sans Serif", 9, QtGui.QFont.Bold))
    fm = p.fontMetrics()
    w, h = fm.horizontalAdvance(text) + 12, fm.height() + 4
    box = QtCore.QRectF(right - w, top, w, h)
    p.fillRect(box, QtGui.QColor(5, 8, 12, 215))
    p.setPen(QtGui.QColor(col))
    p.drawText(box, QtCore.Qt.AlignCenter, text)
    p.restore()
    return w
