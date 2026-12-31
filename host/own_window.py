"""v0.69.0 (the user, 31/12): MY OWN SIGNAL. The glue between own_signal.py and the main window, and the small window
(Tools) with the figures and the last two minutes. The same text is on the spectrum, at my downlink, during the TX."""
import time

import numpy as np

from qt import QtCore, QtGui
from qt import QtWidgets as W

import op_modes
import own_signal as O
import sat_track as S
import sdr_audio
from i18n import T

COLOR = {"ok": "#32ff6e", "near": "#ffb020", "over": "#ff3426", "": "#6fd3ff"}


def describe(o, wide=False, approx=False):
    """(text, colour) of an OwnSignal."""
    if o.state == O.WAIT:
        return T("MY SIGNAL: waiting for the downlink…"), "#9fb4c2"
    if o.state == O.MISSING:
        return T("MY SIGNAL NOT HEARD on the downlink"), "#ffb020"
    if o.state == O.BUSY:
        return T("MY SIGNAL: the channel was already busy"), "#ffb020"
    if o.state != O.HEARD:
        return "", "#9fb4c2"
    v = o.verdict(wide)
    parts = [T("MY SIGNAL") + f" S/N {o.snr_db:.0f} dB"]
    if o.rel_db is not None:
        parts.append(("≈ " if approx else "") + f"{o.rel_db:+.1f} dB " + T("vs beacon"))
    if o.err_hz is not None:
        parts.append(f"{o.err_hz:+.0f} Hz")
    if v == "over":
        parts.append(T("TOO STRONG: lower the level"))
    return " · ".join(parts), COLOR[v]


class OwnMonitor(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, main):
        super().__init__(main)
        self.main, self.o = main, O.OwnSignal()
        self.last_wide, self.last_trace, self.info = None, 0.0, None
        self.text, self.color, self.t_text, self.source = "", "#9fb4c2", 0.0, ""
        self.summary, self.over_since, self.warned = None, None, False

    # --- what we transmit ---------------------------------------------------------------------------------------
    def transmission(self):
        """{"ul", "side", "on", "tone", "sr"} of the operating mode, or None."""
        m = self.main
        if m.op_mode in op_modes.DATV_MODES:
            try:
                return {"ul": float(m.widgets["freq"].value()), "side": "", "tone": None, "sr": float(m.value("baud")),
                        "on": m.controller.state == "running"}
            except (TypeError, ValueError, KeyError):
                return None
        if m.op_mode == op_modes.FTX:
            f = getattr(m, "ftx", None)
            if f is None or f.tx_kind.currentData() in ("none", "audio"):
                return None
            return {"ul": f.tx_dial_mhz(), "side": "USB", "tone": float(f.tx_hz.value()), "sr": None, "on": f.on_air()}
        mark = m.tx_mark()
        if not mark:
            return None
        return {"ul": mark["dl"] - m.rx_band.offset, "side": mark["side"], "tone": None, "sr": None,
                "on": mark["on_air"]}

    def transponder(self, ul):
        """(row, range rate km/s) for own_signal: (None, 0) = QO-100; False = no transponder for this uplink."""
        if 2400.0 <= ul <= 2410.0:
            return None, 0.0
        w = getattr(self.main, "sat_win", None)
        row = getattr(w, "mon_row", None) if w is not None else None
        if row is None or not row[1] or not getattr(w, "mon_sat", None):
            return False
        b = w.body(w.mon_sat)
        rate = S.state(b, w.obs)["rate_kms"] if b is not None and w.obs_ok else 0.0
        return row, rate

    # --- spectra ------------------------------------------------------------------------------------------------
    def spectra(self, chan, wide):
        """The new spectra that hold my channel: an SDR of ours first (its FFT bins are fine), else the main trace."""
        for a in sdr_audio.active():
            if a.wide is None:
                continue
            c, span, _db = a.wide
            if c - span / 2e6 < chan[0] and chan[1] < c + span / 2e6:
                out = a.wides_after(self.last_wide)
                if out:
                    self.last_wide = out[-1]
                self.source = a.kind
                return out
        r = self.main.rx_band
        t = max(r.sweep_t, r.live[3] if r.live else 0.0)
        if t <= self.last_trace or not (r.low < chan[0] and chan[1] < r.high):
            return []
        self.last_trace = t
        db, fresh = r.trace_fresh()
        self.source = r.scan_src
        return [((r.low + r.high) / 2, (r.high - r.low) * 1e6,
                 np.where(fresh, db, np.nan))]

    def tick(self):
        """After every look for new spectra (80 ms): cheap when there is nothing to do."""
        info = self.transmission()
        tr = self.transponder(info["ul"]) if info else False
        chan = O.channel(info["ul"], info["side"], tr[0], tr[1], info["tone"], info["sr"]) if tr else None
        wide = bool(info and info["sr"])
        was = self.o.was_on
        self.info = dict(info, chan=chan, wide=wide) if chan else None
        if chan is None:
            if self.o.chan is not None:
                self.o.clear()
        else:
            tone = None
            if info["side"] == "CW":
                tone = (chan[0] + chan[1]) / 2
            elif info["tone"] is not None:
                tone = (chan[0] + chan[1]) / 2
            for c, span, db in self.spectra(chan, wide):
                self.o.feed(c, span, db, chan, info["on"], tone_mhz=tone, wide=wide)
        on = bool(info and info["on"] and chan)
        if on and self.o.state != O.NONE:
            self.text, self.color = describe(self.o, wide, self.source == "BATC")
            self.t_text = time.time()
            if self.o.state in (O.HEARD, O.MISSING, O.BUSY):
                self.summary = self.text
            self.warn(wide)
        elif was and not on:
            if self.summary:
                self.main.log_line(self.summary)
            self.summary, self.over_since, self.warned = None, None, False
        elif time.time() - self.t_text > 5:
            self.text = ""
        self.changed.emit()

    def warn(self, wide):
        """Above the beacon for 2 s: the alarm sound and one line in the log, once per transmission."""
        if self.o.verdict(wide) != "over":
            self.over_since = None
            return
        now = time.time()
        self.over_since = self.over_since or now
        if now - self.over_since > 2.0 and not self.warned:
            self.warned = True
            self.main.log_line("⚠ " + self.text)
            if getattr(self.main, "sounds", None) is not None:
                self.main.sounds.play("rot_alarm")

    def mark(self):
        """Marker for the spectrum: a box on my downlink with the figures."""
        if not self.text or not self.info:
            return None
        lo, hi = self.info["chan"]
        return {"kind": "own", "lo": round(lo, 6), "hi": round(hi, 6), "text": self.text, "color": self.color}


def paint_mark(widget, p, m, top, bottom):
    """The "own" marker on the main spectrum or on the SDR band (same x functions)."""
    if m["hi"] < widget.low or m["lo"] > widget.high:
        return
    x0, x1 = widget.xd(m["lo"]), widget.xd(m["hi"])
    c = QtGui.QColor(m["color"])
    p.setPen(QtGui.QPen(c, 2))
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawRect(QtCore.QRectF(x0 - 2, top + 1, max(6.0, x1 - x0 + 4), bottom - top - 2))
    p.setFont(QtGui.QFont("Sans Serif", 9, QtGui.QFont.Bold))
    w = p.fontMetrics().horizontalAdvance(m["text"]) + 12
    left, right = widget.xd(widget.low), widget.xd(widget.high)
    x = x1 + 6 if x1 + 6 + w < right else max(left, x0 - 6 - w)
    p.fillRect(QtCore.QRectF(x, top + 3, w, 18), QtGui.QColor(5, 8, 12, 230))
    p.drawText(QtCore.QRectF(x, top + 3, w, 18), QtCore.Qt.AlignCenter, m["text"])


class History(W.QWidget):
    def __init__(self, mon, parent=None):
        super().__init__(parent)
        self.mon = mon
        self.setMinimumSize(420, 150)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(44, 8, -8, -20)
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        o = self.mon.o
        rel = o.rel_db is not None or bool(o.beacons)
        lo, hi = (-30, 10) if rel else (0, 40)
        p.setFont(QtGui.QFont("Sans Serif", 8))
        for v in range(lo, hi + 1, 10):
            y = r.bottom() - (v - lo) / (hi - lo) * r.height()
            p.setPen(QtGui.QPen(QtGui.QColor("#ff3426" if rel and v == 0 else "#1e3a50"), 1))
            p.drawLine(QtCore.QPointF(r.left(), y), QtCore.QPointF(r.right(), y))
            p.setPen(QtGui.QColor("#9fb4c2"))
            p.drawText(QtCore.QRectF(0, y - 8, 40, 16), QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, f"{v:+d}" if rel else str(v))
        p.drawText(QtCore.QRectF(r.left(), r.bottom() + 3, r.width(), 15), QtCore.Qt.AlignCenter,
                   (T("dB against the beacon") if rel else "S/N dB") + " · 120 s")
        now, last = time.time(), None
        p.setPen(QtGui.QPen(QtGui.QColor("#32ff6e"), 1.6))
        for t, v in o.history:
            if v is None:
                last = None
                continue
            q = QtCore.QPointF(r.right() - (now - t) / 120 * r.width(),
                               r.bottom() - (min(hi, max(lo, v)) - lo) / (hi - lo) * r.height())
            if last is not None and q.x() >= r.left() and q.x() - last.x() < 12:
                p.drawLine(last, q)
            last = q


class OwnWindow(W.QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main, self.mon = main, main.own
        self.setWindowTitle("Pd4Pdx Desktop · " + T("My own signal"))
        v = W.QVBoxLayout(self)
        self.big = W.QLabel()
        self.big.setWordWrap(True)
        self.big.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.big.setMinimumHeight(44)
        v.addWidget(self.big)
        self.chan = W.QLabel()
        v.addWidget(self.chan)
        self.plot = History(self.mon)
        v.addWidget(self.plot, 1)
        self.listen = W.QCheckBox(T("Satellites: hear my downlink while I transmit (use headphones)"))
        self.listen.setChecked(str(main.store.value("own_listen_sat", "false")).lower() == "true" if main.store else False)
        self.listen.toggled.connect(lambda on: main.store and main.store.setValue("own_listen_sat", "true" if on else "false"))
        v.addWidget(self.listen)
        note = W.QLabel(T("The receiver must work during the TX: Pluto (full duplex) or another SDR on the downlink. "
                          "NB: never stronger than the beacon. WB: at least 1 dB below the beacon (density)."))
        note.setWordWrap(True)
        v.addWidget(note)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(250)
        self.resize(560, 360)
        self.refresh()

    def refresh(self):
        if not self.isVisible() and self.big.text():
            return
        i = self.mon.info
        idle = T("Transmit: the figures appear here") if i else \
            T("No transponder for the TX frequency (QO-100, or a satellite transmitter chosen in SATELLITES)")
        self.big.setText(self.mon.text or idle)
        self.big.setStyleSheet("font-size: 16px; font-weight: bold; color: %s;" % (self.mon.color if self.mon.text else "#9fb4c2"))
        self.chan.setText(f"TX {i['ul']:.4f} MHz → RX {i['chan'][0]:.4f} – {i['chan'][1]:.4f} MHz" if i else "")
        self.plot.update()
