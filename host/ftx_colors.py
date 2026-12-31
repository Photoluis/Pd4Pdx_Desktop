"""v0.75.0 (the user, 31/12): colours of the FT8 / FT4 / FT2 messages as in MSHV (LZ2HV), dark scheme. Only the words
that matter are painted, on dark rows:
  green  CQ, QRZ, RRR, RR73, 73 and a locator not worked yet   red   a call already worked (same band and mode)
  teal   a locator already worked (same band and mode)         blue  the DX call        brown my call
  dark red row = a message we transmitted (right list)
The painting code is ours; only the meaning of the colours and their values follow MSHV."""
import os
import re

from qt import QtCore, QtGui, QtWidgets as W

CQ, B4, LOC, TX, QSY, MY, HIS = "#007d00", "#820000", "#147878", "#6e2c2c", "#64643b", "#644628", "#32648c"
ROW_BAND, ROW_RX, TEXT = "#2d2d2d", "#191919", "#ffffff"
GREEN_WORDS = ("CQ", "QRZ", "RRR", "RR73", "RR73;", "73")
GRID = re.compile(r"^[A-R]{2}\d\d([A-X]{2})?$")
LEGEND = ((CQ, "CQ · 73 · new locator"), (B4, "Call already worked"), (LOC, "Locator already worked"), (HIS, "DX call"),
          (MY, "My call"), (TX, "My transmission"))


class Worked:
    """Calls and locators in the FT8 / FT4 / FT2 log (ADIF), per band and mode."""

    def __init__(self, path=""):
        self.calls, self.grids = set(), set()
        if path and os.path.exists(path):
            try:
                text = open(path, encoding="ascii", errors="replace").read()
            except OSError:
                text = ""
            for rec in re.split(r"<EOR>", text.split("<EOH>", 1)[-1], flags=re.I):
                f = {}
                for m in re.finditer(r"<([A-Z_]+):(\d+)(?::[A-Z])?>", rec, re.I):
                    f[m.group(1).upper()] = rec[m.end():m.end() + int(m.group(2))].strip().upper()
                if f.get("CALL"):
                    self.add(f["CALL"], f.get("GRIDSQUARE", ""), f.get("BAND", ""), f.get("SUBMODE") or f.get("MODE", ""))

    def add(self, call, grid, band, mode):
        k = (band.lower(), mode.upper())
        self.calls.add((call.upper(),) + k)
        if grid:
            self.grids.add((grid.upper()[:4],) + k)


def marks(text, me="", dx="", worked=None, band="", mode=""):
    """[(start, length, colour)] of the words to paint, left to right."""
    out = []
    me, dx = me.upper(), dx.upper()
    k = (band.lower(), mode.upper())
    words = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    for n, (i, w) in enumerate(words):
        bare = w.strip("<>;").upper()
        col = None
        if w in GREEN_WORDS:
            col = CQ
        elif me and bare == me:
            col = MY
        elif worked is not None and (bare,) + k in worked.calls:
            col = B4
        elif dx and bare == dx:
            col = HIS
        elif n and n == len(words) - 1 and GRID.match(bare):
            col = LOC if worked is not None and (bare[:4],) + k in worked.grids else CQ
        if col:
            out.append((i, len(w), col))
    return out


MARKS = QtCore.Qt.UserRole + 1


class MessageDelegate(W.QStyledItemDelegate):
    """Paints the marked words of the message column."""

    def paint(self, p, opt, index):
        ms = index.data(MARKS)
        if not ms:
            return super().paint(p, opt, index)
        o = W.QStyleOptionViewItem(opt)
        self.initStyleOption(o, index)
        text, o.text = o.text, ""
        style = o.widget.style() if o.widget else W.QApplication.style()
        style.drawControl(W.QStyle.CE_ItemViewItem, o, p, o.widget)
        r = style.subElementRect(W.QStyle.SE_ItemViewItemText, o, o.widget)
        x0 = r.left() + style.pixelMetric(W.QStyle.PM_FocusFrameHMargin, o, o.widget) + 1
        p.save()
        p.setClipRect(o.rect)
        p.setFont(o.font)
        fm = QtGui.QFontMetricsF(o.font)
        h = min(r.height(), int(fm.height()) + 2)
        top = r.center().y() - h // 2
        for i, n, col in ms:
            a = fm.horizontalAdvance(text[:i])
            p.fillRect(QtCore.QRectF(x0 + a - 2, top, fm.horizontalAdvance(text[i:i + n]) + 4, h), QtGui.QColor(col))
        p.setPen(QtGui.QColor(TEXT))
        p.drawText(QtCore.QRectF(x0, r.top(), max(1, r.width()), r.height()),
                   int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter), text)
        p.restore()
