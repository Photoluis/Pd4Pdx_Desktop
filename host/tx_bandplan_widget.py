"""Scalable, clickable channel diagram; no hardware or network side effects."""
from qt import QtCore, QtGui, QtWidgets
from i18n import T
from qo100_bandplan import CHANNELS, SOURCE_URL, UPLINK_MIN, UPLINK_MAX, BEACON_UPLINK, PREFERRED_UPLINK_MIN
from band_views import VIEWS, NB_MAX_BANDWIDTH_HZ, board_supports


# IZ7PDX edition: the same drawing with dark colours (light colour -> dark colour).
DARK_COLORS = {
    "#f1f5f8": "#161c24", "#20374b": "#dfe6ee", "#e2f1e9": "#14291f", "#b9c7d0": "#2f3a48", "#526573": "#8a97a6",
    "#9b5368": "#e0708c", "#18765b": "#1f9d6c", "#d6eadf": "#1d3a2c", "#dbe6f2": "#223246", "#e8edf1": "#1b222b",
    "#9baebb": "#3c4a5a", "#70818d": "#5d6b7a",
}


class BandplanWidget(QtWidgets.QWidget):
    frequency_selected = QtCore.pyqtSignal(float)
    listen_requested = QtCore.pyqtSignal(float)   # v0.28.0: RX DSP MONITOR on a band frequency
    dark = True
    view = "qo100"       # "qo100", "13cm" or "6cm" (band_views.VIEWS)
    board = "esp32c3"

    def color(self, value):
        return QtGui.QColor(DARK_COLORS.get(value, value) if self.dark else value)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.frequency = 2370.
        self.baud = 250000
        self.setMinimumHeight(190)
        self.setMaximumHeight(205)
        self.setMouseTracking(True)
        self.setToolTip("QO-100 WB spot frequencies · BATC bandplan v3")

    def set_selection(self, frequency, baud):
        self.frequency, self.baud = frequency, baud
        self.update()

    def set_view(self, view, board=None):
        self.view = view if view in VIEWS else "qo100"
        if board:
            self.board = board
        self.setToolTip("QO-100 WB spot frequencies · BATC bandplan v3" if self.view == "qo100"
                        else T("IARU Region 1 segments, indicative: check your national band plan"))
        self.update()

    def heights(self):
        """v0.76.0 (the user, 31/12): a terrestrial band needs less height: thin TX bar with the marker names over it."""
        return (190, 205) if self.view == "qo100" or VIEWS[self.view].get("dl_offset") else (148, 148)

    def bar_brush(self):
        """TX bar at half brightness with a dotted texture: the marker names stand out over it."""
        c = self.color("#18765b")
        pix = QtGui.QPixmap(4, 4)
        pix.fill(c.darker(200) if self.dark else c.lighter(190))
        q = QtGui.QPainter(pix)
        for x, y in ((0, 0), (2, 2)):
            q.fillRect(x, y, 1, 1, c)
        q.end()
        return QtGui.QBrush(pix)

    def paint_markers(self, p, markers, y, h):
        """Marker names over the TX bar, on a plate of their own; close ones (CW, FT8, SSB) are put side by side."""
        f = QtGui.QFont("Sans Serif", 9)
        f.setBold(True)
        p.setFont(f)
        fm, end = QtGui.QFontMetrics(f), 0.0
        for freq, label in sorted(markers):
            text = T(label)
            w = fm.horizontalAdvance(text) + 10
            x = min(max(self.bx(freq) - w / 2, end + 3), max(end + 3, self.width() - w))
            end = x + w
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(10, 13, 18, 150) if self.dark else QtGui.QColor(255, 255, 255, 190))
            p.drawRoundedRect(QtCore.QRectF(x, y, w, h), 4, 4)
            p.setPen(QtGui.QColor("#ff7d9c") if self.dark else self.color("#9b5368"))
            p.drawText(QtCore.QRectF(x, y, w, h), QtCore.Qt.AlignCenter, text)

    # --- full band (13 cm / 6 cm) ---------------------------------------------------------------------------
    def bx(self, frequency):
        v = VIEWS[self.view]
        return 20 + (frequency - v["low"]) / (v["high"] - v["low"]) * (self.width() - 40)

    def band_frequency(self, xpos):
        v = VIEWS[self.view]
        f = v["low"] + (xpos - 20) / max(1, self.width() - 40) * (v["high"] - v["low"])
        f = round(f / v["step"]) * v["step"]
        half = self.baud * 1.35 / 2e6
        return min(max(f, v["low"] + half), v["high"] - half)

    def paint_band(self, p):
        v = VIEWS[self.view]
        p.fillRect(self.rect(), self.color("#f1f5f8"))
        p.setFont(QtGui.QFont("Sans Serif", 9))
        p.setPen(self.color("#20374b"))
        p.drawText(10, 17, T(v["title"]))
        supported = board_supports(self.board, v["low"], v["high"])
        top = 48
        dl = bool(v.get("dl_offset"))
        bottom = 128 if dl else 124     # with a downlink scale: markers 128..144, DL labels 146..162
        for i, (a, b, label) in enumerate(v["segments"]):
            rect = QtCore.QRectF(self.bx(a), top + (i % 2) * 6, self.bx(b) - self.bx(a), 44)
            p.setPen(QtGui.QPen(self.color("#9baebb"), 1))
            p.setBrush(self.color("#dbe6f2" if "ATV" in label or "QO-100" in label else "#e8edf1"))
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(self.color("#20374b"))
            p.setFont(QtGui.QFont("Sans Serif", 8))
            text = T(label)
            if QtGui.QFontMetrics(p.font()).horizontalAdvance(text) > rect.width() - 4:
                text = text.split(" ")[0] if QtGui.QFontMetrics(p.font()).horizontalAdvance(text.split(" ")[0]) <= rect.width() - 4 else ""
            p.drawText(rect, QtCore.Qt.AlignCenter, text)
        p.setFont(QtGui.QFont("Sans Serif", 9))
        f = v["low"]
        while f <= v["high"] + 1e-6:
            xpos = self.bx(f)
            p.setPen(self.color("#b9c7d0"))
            p.drawLine(QtCore.QPointF(xpos, 100), QtCore.QPointF(xpos, bottom))
            p.setPen(self.color("#526573"))
            text = f"{f:.3f}" if v["tick"] < 1 else f"{f:g}"
            box = QtCore.QRectF(min(max(xpos - 40, 0), self.width() - 80), 25, 80, 20)   # first/last label inside
            p.drawText(box, QtCore.Qt.AlignCenter, text)
            if v.get("dl_offset"):
                box = QtCore.QRectF(min(max(xpos - 45, 20), self.width() - 90), 146, 90, 16)
                p.drawText(box, QtCore.Qt.AlignCenter, f"{f + v['dl_offset']:.3f}")
            f += v["tick"]
        for freq, label in v["markers"]:
            xpos = self.bx(freq)
            p.setPen(QtGui.QPen(self.color("#9b5368"), 1, QtCore.Qt.DashLine))
            p.drawLine(QtCore.QPointF(xpos, 100), QtCore.QPointF(xpos, bottom))
        if v["low"] <= self.frequency <= v["high"]:
            half = self.baud * 1.35 / 2e6
            x0, x1 = self.bx(self.frequency - half), self.bx(self.frequency + half)
            p.fillRect(QtCore.QRectF(x0, 104, max(3., x1 - x0), 16), self.bar_brush())
            p.setPen(QtGui.QPen(self.color("#18765b"), 2))
            p.drawLine(QtCore.QPointF(self.bx(self.frequency), 44), QtCore.QPointF(self.bx(self.frequency), bottom))
            label = f"TX {self.frequency:.3f} MHz · {self.baud * 1.35 / 1e3:.0f} kHz"
        else:
            label = f"TX {self.frequency:.3f} MHz · " + T("outside this view")
        self.paint_markers(p, v["markers"], 128 if dl else 103, 18)
        if v.get("dl_offset"):
            p.setPen(self.color("#526573"))
            p.setFont(QtGui.QFont("Sans Serif", 9))
            p.drawText(QtCore.QRectF(0, 146, 20, 16), QtCore.Qt.AlignCenter, "DL")
        # v0.27.0: no yellow 'narrow signals only' veil in the NB view any more (the DATV panels are hidden there)
        if v.get("narrow_only"):
            label = ""                                   # the DATV TX frequency means nothing in the NB view
        if not supported and not v.get("narrow_only"):
            p.fillRect(QtCore.QRectF(20, 44, self.width() - 40, bottom - 44), QtGui.QColor(0, 0, 0, 120))
            p.setPen(QtGui.QColor("#ffd21f"))
            p.setFont(QtGui.QFont("Sans Serif", 11, QtGui.QFont.Bold))
            p.drawText(QtCore.QRectF(20, 44, self.width() - 40, bottom - 44), QtCore.Qt.AlignCenter,
                       T("This board cannot transmit on this band"))
        p.setFont(QtGui.QFont("Sans Serif", 9))
        p.setPen(self.color("#20374b"))
        base = self.heights()[0] - 10
        p.drawText(9, base, label)
        p.drawText(QtCore.QRectF(self.width() - 330, base - 13, 320, 20), QtCore.Qt.AlignRight,
                   T("IARU R1, indicative: check your national plan"))

    def x(self, frequency):
        return 100 + (frequency - UPLINK_MIN) / (UPLINK_MAX - UPLINK_MIN) * (self.width() - 145)

    def channel_rect(self, channel):
        span = (1.30, .42, .22)[channel.row]
        return QtCore.QRectF(self.x(channel.uplink - span / 2), 51 + channel.row * 31,
                             self.x(channel.uplink + span / 2) - self.x(channel.uplink - span / 2), 25)

    def channel_at(self, point):
        return next((channel for channel in CHANNELS if self.channel_rect(channel).contains(point)), None)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if self.view != "qo100":
            self.paint_band(p)
            return
        p.fillRect(self.rect(), self.color("#f1f5f8"))
        p.setFont(QtGui.QFont("Sans Serif", 9))
        p.setPen(self.color("#20374b"))
        p.drawText(10, 17, T("QO-100 WB · click a channel to set TX"))
        x0, x1 = self.x(UPLINK_MIN), self.x(UPLINK_MAX)
        pref = self.x(PREFERRED_UPLINK_MIN)
        if self.baud <= 333000:
            p.fillRect(QtCore.QRectF(pref, 25, x1 - pref, 120), self.color("#e2f1e9"))
        p.setPen(self.color("#b9c7d0"))
        for step in range(10):
            frequency = UPLINK_MIN + step
            xpos = self.x(frequency)
            p.drawLine(QtCore.QPointF(xpos, 40), QtCore.QPointF(xpos, 140))
            p.setPen(self.color("#526573"))
            p.drawText(QtCore.QRectF(xpos - 31, 23, 62, 20), QtCore.Qt.AlignCenter, f"{frequency:g}")
            p.drawText(QtCore.QRectF(xpos - 35, 144, 70, 20), QtCore.Qt.AlignCenter, f"{frequency + 8089.5:g}")
            p.setPen(self.color("#b9c7d0"))
        p.setPen(self.color("#526573"))
        p.drawText(9, 37, T("TX MHz"))
        p.drawText(9, 158, T("DL MHz"))
        for row, label in enumerate(("1M", "250–500k", "33–125k")):
            p.drawText(QtCore.QRectF(5, 51 + row * 31, 68, 25), QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, label)
        beacon = self.x(BEACON_UPLINK)
        p.setPen(QtGui.QPen(self.color("#9b5368"), 1, QtCore.Qt.DashLine))
        p.drawLine(QtCore.QPointF(beacon, 43), QtCore.QPointF(beacon, 142))
        p.drawText(QtCore.QRectF(beacon - 36, 89, 72, 20), QtCore.Qt.AlignCenter, T("Beacon"))
        if UPLINK_MIN <= self.frequency <= UPLINK_MAX:
            xpos = self.x(self.frequency)
            p.setPen(QtGui.QPen(self.color("#18765b"), 2))
            p.drawLine(QtCore.QPointF(xpos, 43), QtCore.QPointF(xpos, 143))
        for channel in CHANNELS:
            selected = abs(channel.uplink - self.frequency) < .000001
            compatible = channel.supports(self.baud)
            fill = "#18765b" if selected else "#d6eadf" if compatible and channel.preferred(self.baud) else "#dbe6f2" if compatible else "#e8edf1"
            p.setPen(QtGui.QPen(self.color("#18765b" if selected else "#9baebb"), 1))
            p.setBrush(self.color(fill))
            rect = self.channel_rect(channel)
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(self.color("white" if selected else "#20374b" if compatible else "#70818d"))
            p.setFont(QtGui.QFont("Sans Serif", 8 if channel.row == 2 else 9))
            p.drawText(rect, QtCore.Qt.AlignCenter, channel.name[1:] if channel.row == 2 else channel.name)
        if UPLINK_MIN <= self.frequency <= UPLINK_MAX:
            label = f"TX {self.frequency:.3f}  →  DL {self.frequency + 8089.5:.3f} MHz"
        else:
            label = f"TX {self.frequency:.3f} MHz · " + T("local frequency")
        p.setFont(QtGui.QFont("Sans Serif", 9))
        p.setPen(self.color("#20374b"))
        p.drawText(9, 180, label)
        if self.baud <= 333000:
            p.drawText(QtCore.QRectF(self.width() - 225, 167, 215, 20), QtCore.Qt.AlignRight, T("Green: preferred narrow section"))

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self.view != "qo100":
            v = VIEWS[self.view]
            narrow_block = v.get("narrow_only") and self.baud * 1.35 > NB_MAX_BANDWIDTH_HZ
            if 40 <= event.pos().y() <= 160 and board_supports(self.board, v["low"], v["high"]) and not narrow_block \
                    and getattr(self, "datv_clicks", True):     # v0.30.0: only in the DATV modes
                self.frequency_selected.emit(self.band_frequency(event.pos().x()))
                event.accept()
                return
            if 40 <= event.pos().y() <= 160:          # v0.28.0: no DATV TX here: the RX DSP MONITOR listens there
                fx = v["low"] + (event.pos().x() - 20) / max(1, self.width() - 40) * (v["high"] - v["low"])
                self.listen_requested.emit(round(min(max(fx, v["low"]), v["high"]) + v.get("dl_offset", 0.0), 4))
                event.accept()
                return
        if event.button() == QtCore.Qt.LeftButton and self.view == "qo100":
            channel = self.channel_at(event.pos())
            if channel:
                self.frequency_selected.emit(channel.uplink)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.view != "qo100":
            if 40 <= event.pos().y() <= 160:
                self.setCursor(QtCore.Qt.CrossCursor)
                QtWidgets.QToolTip.showText(event.globalPos(), f"{self.band_frequency(event.pos().x()):.3f} MHz", self)
            else:
                self.unsetCursor()
            return super().mouseMoveEvent(event)
        channel = self.channel_at(event.pos())
        if channel:
            self.setCursor(QtCore.Qt.PointingHandCursor)
            rates = "/".join(str(rate // 1000) for rate in channel.rates)
            QtWidgets.QToolTip.showText(event.globalPos(), f"{channel.name} · TX {channel.uplink:.3f} MHz\nDL {channel.downlink:.3f} MHz · {rates} kS/s", self)
        else:
            self.unsetCursor()
            QtWidgets.QToolTip.hideText()
        super().mouseMoveEvent(event)
