"""v0.46.0: the Qt binding of Pd4Pdx Desktop = PySide6 (Qt for Python, LGPL-3.0), in place of PyQt5 (GPL-3.0).

Every module imports Qt from here (`from qt import QtCore, QtGui, QtWidgets as W`), so the binding is in one place.
The few names that moved or were renamed between PyQt5 / Qt 5 and PySide6 / Qt 6 are given back here, so the code
keeps reading the same:
  QtCore.pyqtSignal / pyqtSlot / pyqtProperty = Signal / Slot / Property
  QtWidgets.QAction / QActionGroup / QShortcut  = moved to QtGui in Qt 6
  QtCore.QRegExp, QtGui.QRegExpValidator        = QRegularExpression(Validator)
  QtCore.Qt.MidButton                           = MiddleButton
  QWheelEvent.pos() / globalPos()               = position() / globalPosition() as points
Audio (QtMultimedia changed completely in Qt 6) is in qt_audio.py."""
import importlib

from PySide6 import QtCore, QtGui, QtWidgets

BINDING = "PySide6"
QtCore.pyqtSignal = QtCore.Signal
QtCore.pyqtSlot = QtCore.Slot
QtCore.pyqtProperty = QtCore.Property
for _n in ("QAction", "QActionGroup", "QShortcut"):
    setattr(QtWidgets, _n, getattr(QtGui, _n))
QtCore.QRegExp = QtCore.QRegularExpression
QtGui.QRegExpValidator = QtGui.QRegularExpressionValidator
QtCore.Qt.MidButton = QtCore.Qt.MiddleButton
QtGui.QWheelEvent.pos = lambda self: self.position().toPoint()
QtGui.QWheelEvent.globalPos = lambda self: self.globalPosition().toPoint()
QtGui.QWheelEvent.x = lambda self: int(self.position().x())
QtGui.QWheelEvent.y = lambda self: int(self.position().y())
if not hasattr(QtGui.QFontMetrics, "width"):
    QtGui.QFontMetrics.width = QtGui.QFontMetrics.horizontalAdvance
    QtGui.QFontMetricsF.width = QtGui.QFontMetricsF.horizontalAdvance


def alive(obj):
    """False once the C++ object of a widget is deleted (PySide6 raises when a signal reaches it while closing)."""
    import shiboken6
    return obj is not None and shiboken6.isValid(obj)


def enum_int(e):
    """Integer value of a Qt enum (PySide6 enums are Python enums: int() fails on some of them)."""
    return int(getattr(e, "value", e))


def __getattr__(name):
    """Other Qt modules on demand: `from qt import QtMultimedia` / QtTest / QtSvg ..."""
    if name.startswith("Qt"):
        mod = importlib.import_module("PySide6." + name)
        globals()[name] = mod
        return mod
    raise AttributeError(name)
