"""Header tiles of the TX and RX devices: a one-colour drawn icon, the name and one status line.

States: chosen (filled, red border for the TX, green for the RX), present, absent (dashed, muted),
busy (used by the other side). The icons are drawn with QPainter paths: no image files.
"""
import os
import sys

from qt import QtCore, QtGui, QtWidgets as W

TX_COLOR = QtGui.QColor("#e0313b")
RX_COLOR = QtGui.QColor("#22c55e")
TOOL_COLOR = QtGui.QColor("#37beff")             # v0.53.0: tool keys (satellites, rotator, APRS)


def _icon_esp(p, r):
    """ESP32 module: board with the shielded chip and the printed antenna meander on top, pins on the sides."""
    board = QtCore.QRectF(r.left() + r.width() * .18, r.top() + r.height() * .04, r.width() * .64, r.height() * .92)
    p.drawRoundedRect(board, 2, 2)
    chip = QtCore.QRectF(board.left() + board.width() * .2, board.top() + board.height() * .38,
                         board.width() * .6, board.height() * .48)
    p.drawRect(chip)
    y = board.top() + board.height() * .12
    path = QtGui.QPainterPath(QtCore.QPointF(board.left() + board.width() * .15, y + board.height() * .14))
    x = board.left() + board.width() * .15
    step = board.width() * .14
    for k in range(5):
        path.lineTo(x, y)
        path.lineTo(x + step / 2, y)
        path.lineTo(x + step / 2, y + board.height() * .14)
        path.lineTo(x + step, y + board.height() * .14)
        x += step
    p.drawPath(path)
    for k in range(4):
        yy = chip.top() + chip.height() * (k + .5) / 4
        p.drawLine(QtCore.QPointF(board.left() - r.width() * .08, yy), QtCore.QPointF(board.left(), yy))
        p.drawLine(QtCore.QPointF(board.right(), yy), QtCore.QPointF(board.right() + r.width() * .08, yy))


def _icon_pluto(p, r):
    """ADALM-Pluto: flat box with the two SMA connectors (TX, RX) and the USB port."""
    box = QtCore.QRectF(r.left() + r.width() * .08, r.top() + r.height() * .22, r.width() * .84, r.height() * .62)
    p.drawRoundedRect(box, 4, 4)
    for fx in (.32, .68):
        c = QtCore.QPointF(box.left() + box.width() * fx, box.top())
        p.drawRect(QtCore.QRectF(c.x() - r.width() * .06, c.y() - r.height() * .2, r.width() * .12, r.height() * .2))
    p.drawEllipse(QtCore.QPointF(box.left() + box.width() * .2, box.center().y() + box.height() * .1), 1.6, 1.6)
    p.drawLine(QtCore.QPointF(box.left() + box.width() * .4, box.bottom() - box.height() * .28),
               QtCore.QPointF(box.right() - box.width() * .12, box.bottom() - box.height() * .28))


def _icon_plutoplus(p, r):
    """v0.64.0 PLUTO+: metal box with the antenna sockets on top and the network (RJ45) socket on the front."""
    box = QtCore.QRectF(r.left() + r.width() * .06, r.top() + r.height() * .24, r.width() * .88, r.height() * .66)
    p.drawRect(box)
    for fx in (.14, .38, .62, .86):
        x = box.left() + box.width() * fx
        p.drawRect(QtCore.QRectF(x - r.width() * .045, box.top() - r.height() * .18, r.width() * .09, r.height() * .18))
    j = QtCore.QRectF(box.left() + box.width() * .3, box.top() + box.height() * .24, box.width() * .4, box.height() * .52)
    p.drawRect(j)
    for k in range(4):
        x = j.left() + j.width() * (.2 + .2 * k)
        p.drawLine(QtCore.QPointF(x, j.top()), QtCore.QPointF(x, j.top() + j.height() * .4))


def _icon_rtl(p, r):
    """RTL-SDR dongle: a stick with the USB plug on the left and the antenna socket on the right."""
    cy = r.center().y()
    body = QtCore.QRectF(r.left() + r.width() * .26, cy - r.height() * .2, r.width() * .54, r.height() * .4)
    p.drawRoundedRect(body, 5, 5)
    plug = QtCore.QRectF(r.left() + r.width() * .04, cy - r.height() * .12, r.width() * .22, r.height() * .24)
    p.drawRect(plug)
    p.drawRect(QtCore.QRectF(r.left() + r.width() * .08, cy - r.height() * .05, r.width() * .1, r.height() * .1))
    p.drawRect(QtCore.QRectF(body.right(), cy - r.height() * .09, r.width() * .14, r.height() * .18))
    p.drawLine(QtCore.QPointF(body.left() + body.width() * .2, cy), QtCore.QPointF(body.left() + body.width() * .55, cy))


def _icon_sdrplay(p, r):
    """SDRplay RSP: wide case with ventilation slots and three antenna sockets on the front."""
    box = QtCore.QRectF(r.left() + r.width() * .06, r.top() + r.height() * .2, r.width() * .88, r.height() * .6)
    p.drawRoundedRect(box, 3, 3)
    for k in range(4):
        x = box.left() + box.width() * (.12 + k * .08)
        p.drawLine(QtCore.QPointF(x, box.top() + box.height() * .25), QtCore.QPointF(x, box.bottom() - box.height() * .25))
    for k in range(3):
        p.drawEllipse(QtCore.QPointF(box.left() + box.width() * (.6 + k * .14), box.center().y()),
                      r.width() * .05, r.width() * .05)


def _icon_sim(p, r):
    """Simulation: one period of a sine wave over a baseline."""
    path = QtGui.QPainterPath()
    import math
    for k in range(41):
        x = r.left() + r.width() * (.08 + .84 * k / 40)
        y = r.center().y() - r.height() * .28 * math.sin(2 * math.pi * k / 40)
        if k == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    p.drawPath(path)
    p.drawLine(QtCore.QPointF(r.left() + r.width() * .06, r.bottom() - r.height() * .12),
               QtCore.QPointF(r.right() - r.width() * .06, r.bottom() - r.height() * .12))


def _icon_hackrf(p, r):
    """HackRF One: case with the antenna SMA on top, the two clock SMAs and a row of status LEDs."""
    box = QtCore.QRectF(r.left() + r.width() * .06, r.top() + r.height() * .3, r.width() * .88, r.height() * .5)
    p.drawRoundedRect(box, 4, 4)
    ant = QtCore.QRectF(box.left() + box.width() * .14, r.top() + r.height() * .1, r.width() * .14, r.height() * .2)
    p.drawRect(ant)
    p.drawLine(QtCore.QPointF(ant.center().x(), r.top()), QtCore.QPointF(ant.center().x(), ant.top()))
    for fx in (.62, .8):
        p.drawRect(QtCore.QRectF(box.left() + box.width() * fx - r.width() * .04, r.top() + r.height() * .2,
                                 r.width() * .08, r.height() * .1))
    for k in range(5):
        p.drawEllipse(QtCore.QPointF(box.left() + box.width() * (.16 + k * .14), box.center().y() + box.height() * .12),
                      1.4, 1.4)


def _icon_sat(p, r):
    """Satellite: body with two solar panels and a dish (v0.53.0)."""
    c = r.center()
    s = min(r.width(), r.height())
    p.save()
    p.translate(c)
    p.rotate(-35)
    body = QtCore.QRectF(-s * .12, -s * .16, s * .24, s * .32)
    p.drawRect(body)
    for sign in (-1, 1):
        x0 = sign * s * .12
        x1 = sign * s * .48
        panel = QtCore.QRectF(min(x0, x1) + (s * .04 if sign > 0 else 0), -s * .11, abs(x1 - x0) - s * .04, s * .22)
        p.drawRect(panel)
        p.drawLine(QtCore.QPointF(panel.center().x(), panel.top()), QtCore.QPointF(panel.center().x(), panel.bottom()))
    p.drawLine(QtCore.QPointF(0, -s * .16), QtCore.QPointF(0, -s * .26))
    p.drawArc(QtCore.QRectF(-s * .12, -s * .40, s * .24, s * .16), 180 * 16, 180 * 16)
    p.restore()


def _icon_rotator(p, r):
    """v0.74.0 (the user, 31/12): the blue azimuth rotator of the ROTATOR settings, in its colours: steel mast clamp,
    shaft, blue gear box with the motor on its side, flanged base."""
    s = min(r.width(), r.height())
    x0, y0 = r.center().x() - s / 2, r.bottom() - s
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    dim = p.pen().color().lightnessF() < .35                     # tile switched off: darker

    def box(x, y, w, h, light, dark, rad=.02):
        q = QtCore.QRectF(x0 + x * s, y0 + y * s, w * s, h * s)
        g = QtGui.QLinearGradient(q.left(), 0, q.right(), 0)
        for at, c in ((0, dark), (.35, light), (1, dark)):
            g.setColorAt(at, QtGui.QColor(c).darker(170) if dim else QtGui.QColor(c))
        p.setBrush(g)
        p.drawRoundedRect(q, rad * s, rad * s)
    p.setPen(QtGui.QPen(QtGui.QColor("#0a1424"), max(.5, s / 60)))
    steel, blue = ("#f4f7fa", "#7d8894"), ("#4d8dff", "#1238a0")
    box(.45, .36, .10, .16, *steel)                              # shaft
    box(.27, .00, .13, .34, *steel)                              # clamp: two jaws and the bolts between
    box(.60, .00, .13, .34, *steel)
    for y in (.06, .15, .24):
        box(.36, y, .28, .045, *steel)
    box(.20, .33, .60, .07, *steel)                              # plate
    box(.72, .53, .26, .15, *blue, rad=.05)                      # motor
    box(.13, .56, .12, .20, *blue, rad=.05)
    box(.27, .46, .46, .07, *blue)
    box(.20, .51, .60, .27, *blue, rad=.05)                      # gear box
    box(.28, .77, .44, .13, *blue)
    box(.17, .89, .66, .10, *blue, rad=.03)                      # base
    p.restore()


def _icon_aprs(p, r):
    """APRS: a map pin with radio waves (v0.53.0)."""
    s = min(r.width(), r.height())
    cx, cy = r.center().x() - s * .12, r.center().y() - s * .06
    path = QtGui.QPainterPath()
    path.moveTo(cx, cy + s * .40)
    path.cubicTo(cx - s * .30, cy + s * .02, cx - s * .22, cy - s * .32, cx, cy - s * .32)
    path.cubicTo(cx + s * .22, cy - s * .32, cx + s * .30, cy + s * .02, cx, cy + s * .40)
    p.drawPath(path)
    p.drawEllipse(QtCore.QPointF(cx, cy - s * .08), s * .08, s * .08)
    for k in (1, 2):
        rr = s * (.14 + .12 * k)
        p.drawArc(QtCore.QRectF(cx + s * .18 - rr, cy - s * .30 - rr, 2 * rr, 2 * rr), -20 * 16, 70 * 16)


ICONS = {"esp32c3": _icon_esp, "esp32s3": _icon_esp, "esp32c5": _icon_esp, "pluto": _icon_pluto, "plutoplus": _icon_plutoplus, "rtl": _icon_rtl,
         "sdrplay": _icon_sdrplay, "sim": _icon_sim, "hackrf": _icon_hackrf, "sat": _icon_sat,
         "rotator": _icon_rotator, "aprs": _icon_aprs}


class DeviceTile(W.QAbstractButton):
    """Checkable tile: icon + name + status. side = 'tx' or 'rx' (colour of the chosen state)."""

    def __init__(self, key, name, side, parent=None):
        super().__init__(parent)
        self.key, self.name, self.side = key, name, side
        self.status, self.absent, self.busy = "", False, False
        self.setCheckable(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Fixed)     # shrinks (status elided) on narrow windows
        self.colors = {"text": QtGui.QColor("#f6edd3"), "muted": QtGui.QColor("#8f98a6"),
                       "field": QtGui.QColor("#181e28"), "border": QtGui.QColor("#2a3445")}

    def set_colors(self, c):
        self.colors = {k: QtGui.QColor(c[k]) for k in ("text", "muted", "field", "border")}
        self.update()

    def set_state(self, status, absent=False, busy=False, tip=None):
        self.status, self.absent, self.busy = status, absent, busy
        if tip is not None:
            self.setToolTip(tip)
        self.setCursor(QtCore.Qt.ForbiddenCursor if absent else QtCore.Qt.PointingHandCursor)
        self.updateGeometry()
        self.update()

    def hitButton(self, pos):
        """A device that is not connected cannot be chosen with the mouse (10/12)."""
        return not self.absent and super().hitButton(pos)

    def mousePressEvent(self, event):
        if self.absent:
            W.QToolTip.showText(event.globalPos(), self.toolTip(), self)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if self.absent and event.key() in (QtCore.Qt.Key_Space, QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)

    def sizeHint(self):
        f = self.font()
        f.setBold(True)
        w = max(QtGui.QFontMetrics(f).horizontalAdvance(self.name),
                QtGui.QFontMetrics(self.small_font()).horizontalAdvance(self.status or "—"))
        return QtCore.QSize(46 + w + 10, 46)

    def minimumSizeHint(self):
        return QtCore.QSize(80, 46)

    def small_font(self):
        f = QtGui.QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() * .82))
        return f

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        accent = TX_COLOR if self.side == "tx" else RX_COLOR if self.side == "rx" else TOOL_COLOR
        dim = self.absent or self.busy
        if self.isChecked():
            bg = QtGui.QColor(accent)
            bg.setAlpha(46)
            pen = QtGui.QPen(accent, 2)
        else:
            bg = QtGui.QColor(self.colors["field"])
            pen = QtGui.QPen(self.colors["border"] if not self.underMouse() else self.colors["muted"], 1)
            if self.side == "tool":                       # v0.56.0: a faint blue edge for the module keys
                edge = QtGui.QColor(TOOL_COLOR)
                edge.setAlpha(110 if not self.underMouse() else 200)
                pen = QtGui.QPen(edge, 1)
        if dim:
            pen.setStyle(QtCore.Qt.DashLine)
        p.setPen(pen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 7, 7)
        tool = self.side == "tool"
        text = self.colors["text"]
        if tool:                                          # v0.56.0: modules = text lightly tinted, apart from RX/TX
            t, c = QtGui.QColor(text), QtGui.QColor(TOOL_COLOR)
            text = QtGui.QColor((t.red() * 45 + c.red() * 55) // 100, (t.green() * 45 + c.green() * 55) // 100,
                                (t.blue() * 45 + c.blue() * 55) // 100)
        fg = self.colors["muted"] if dim else (accent if self.isChecked() else text)
        ipen = QtGui.QPen(fg, 1.6)
        ipen.setJoinStyle(QtCore.Qt.RoundJoin)
        p.setPen(ipen)
        p.setBrush(QtCore.Qt.NoBrush)
        icon_r = QtCore.QRectF(r.left() + (7 if r.width() > 90 else 3), r.top() + 7, 32, r.height() - 14)
        ICONS.get(self.key, _icon_sim)(p, icon_r)
        f = QtGui.QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(self.colors["muted"] if dim else text)
        text_r = QtCore.QRectF(icon_r.right() + (7 if r.width() > 90 else 3), r.top() + 4, r.right() - icon_r.right() - (10 if r.width() > 90 else 5), r.height() / 2 - 2)
        # v0.72.0: a smaller name instead of "PL..." (PLUTO and PLUTO+ must be told apart on a narrow window)
        while f.pointSizeF() > 6 and QtGui.QFontMetricsF(f).horizontalAdvance(self.name) > text_r.width() - 1:
            f.setPointSizeF(f.pointSizeF() - 0.5)
        p.setFont(f)
        p.drawText(text_r, QtCore.Qt.AlignLeft | QtCore.Qt.AlignBottom,
                   QtGui.QFontMetrics(f).elidedText(self.name, QtCore.Qt.ElideRight, int(text_r.width())))
        sf = self.small_font()
        p.setFont(sf)
        sub = QtGui.QColor(text) if tool and not dim else self.colors["muted"]
        if tool:
            sub.setAlpha(170)
        p.setPen(accent if self.isChecked() and not dim else sub)
        stat_r = QtCore.QRectF(text_r.left(), r.center().y() + 1, text_r.width(), r.height() / 2 - 4)
        p.drawText(stat_r, QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop,
                   QtGui.QFontMetrics(sf).elidedText(self.status, QtCore.Qt.ElideRight, int(stat_r.width())))

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class SideLabel(W.QLabel):
    """Small vertical-looking 'TX' / 'RX' badge in front of a group of tiles."""

    def __init__(self, text, color, parent=None):
        super().__init__(text, parent)
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.setFixedWidth(30)
        self.setStyleSheet(f"color: {color.name()}; font-weight: 900; font-size: 14px;")


# ---- presence of USB receivers without opening them ------------------------------------------------------------

USB_IDS = {"rtl": ("VID_0BDA&PID_2838", "VID_0BDA&PID_2832"), "sdrplay": ("VID_1DF7&PID_",),
           "hackrf": ("VID_1D50&PID_6089",), "pluto_usb": ("VID_0456&PID_B673",)}


def present_usb_ids():
    """Upper-case device instance ids of the USB devices that are present now (Windows: cfgmgr32; Linux: sysfs)."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        cfg = ctypes.WinDLL("cfgmgr32")
        flags = 0x1 | 0x100                                              # FILTER_ENUMERATOR | FILTER_PRESENT
        size = wintypes.ULONG(0)
        if cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", flags) != 0 or not size.value:
            return []
        buf = ctypes.create_unicode_buffer(size.value)
        if cfg.CM_Get_Device_ID_ListW("USB", buf, size.value, flags) != 0:
            return []
        return [s.upper() for s in buf[:size.value].split("\x00") if s]
    out = []
    base = "/sys/bus/usb/devices"
    try:
        for d in os.listdir(base):
            try:
                with open(os.path.join(base, d, "idVendor")) as f:
                    v = f.read().strip().upper()
                with open(os.path.join(base, d, "idProduct")) as f:
                    pid = f.read().strip().upper()
                out.append(f"USB\\VID_{v}&PID_{pid}")
            except OSError:
                pass
    except OSError:
        pass
    return out


def receivers_present(ids=None):
    """{'rtl': bool, 'sdrplay': bool} from the USB ids."""
    ids = present_usb_ids() if ids is None else ids
    return {k: any(any(tag in i for tag in tags) for i in ids) for k, tags in USB_IDS.items()}
