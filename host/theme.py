"""Looks for the IZ7PDX edition GUI: Pd4Pdx (default, retro CRT), dark, light."""
import os

from qt import QtGui

CHECK_SVG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_mark.svg").replace("\\", "/")

PD4PDX = {  # Portsdown 4 / Pd4Pdx keys (PORTSDOWN theme) on a black CRT background, cream text
    "bg": "#07090d", "panel": "#10141b", "field": "#181e28", "border": "#2a3445", "text": "#f6edd3",
    "muted": "#8f98a6", "accent": "#ffd21f", "ok": "#3cdc5a", "warn": "#ff9a1f", "err": "#ff3b3b",
    "start": "#148c3c", "start_hover": "#19a849", "stop": "#b92828", "log_bg": "#000000", "log_fg": "#7dff9a",
    "button": "#1e46aa", "button_text": "#f6edd3", "button_border": "#3a66d6", "title": "#ffd21f",
}
DARK = {
    "bg": "#12161c", "panel": "#1a2029", "field": "#232b36", "border": "#2f3a48", "text": "#dfe6ee",
    "muted": "#8a97a6", "accent": "#3fa7ff", "ok": "#35d08a", "warn": "#ffb020", "err": "#ff5d57",
    "start": "#1f8f5f", "start_hover": "#26a86f", "stop": "#a8323b", "log_bg": "#0b0f14", "log_fg": "#b9f5c8",
    "button": "#232b36", "button_text": "#dfe6ee", "button_border": "#2f3a48", "title": "#3fa7ff",
}
LIGHT = {
    "bg": "#f4f6f8", "panel": "#ffffff", "field": "#ffffff", "border": "#d6dee5", "text": "#172d40",
    "muted": "#596572", "accent": "#1d6fd1", "ok": "#147d58", "warn": "#b07000", "err": "#b23b35",
    "start": "#167552", "start_hover": "#1b8a61", "stop": "#a8323b", "log_bg": "#152431", "log_fg": "#dbe7f1",
    "button": "#ffffff", "button_text": "#172d40", "button_border": "#d6dee5", "title": "#1d6fd1",
}
THEMES = {"pd4pdx": PD4PDX, "dark": DARK, "light": LIGHT}
THEME_LABELS = {"pd4pdx": "Pd4Pdx (retro CRT)", "dark": "Dark", "light": "Light"}


def colors(name):
    return THEMES.get(name, PD4PDX)


def is_dark(name):
    return name != "light"


def palette(name):
    c = colors(name)
    p = QtGui.QPalette()
    roles = {
        QtGui.QPalette.Window: c["bg"], QtGui.QPalette.WindowText: c["text"], QtGui.QPalette.Base: c["field"],
        QtGui.QPalette.AlternateBase: c["panel"], QtGui.QPalette.ToolTipBase: c["panel"],
        QtGui.QPalette.ToolTipText: c["text"], QtGui.QPalette.Text: c["text"], QtGui.QPalette.Button: c["panel"],
        QtGui.QPalette.ButtonText: c["text"], QtGui.QPalette.Highlight: c["accent"] if name != "pd4pdx" else "#1e46aa",
        QtGui.QPalette.HighlightedText: "#ffffff", QtGui.QPalette.Link: c["accent"],
    }
    for role, value in roles.items():
        p.setColor(role, QtGui.QColor(value))
    for role in (QtGui.QPalette.Text, QtGui.QPalette.ButtonText, QtGui.QPalette.WindowText):
        p.setColor(QtGui.QPalette.Disabled, role, QtGui.QColor(c["muted"]))
    return p


def stylesheet(name):
    c = colors(name)
    return f"""
        QMainWindow, QDockWidget, QDialog {{ background: {c['bg']}; color: {c['text']}; }}
        QLabel#title {{ font-size: 22px; font-weight: 700; color: {c['text']}; }}
        QLabel#edition {{ font-size: 19px; color: {c['title']}; font-weight: 700; padding-bottom: 2px; }}
        QLabel#basedOn {{ font-size: 10px; color: {c['muted']}; }}
        QLabel#qrz {{ font-size: 34px; font-weight: 900; color: {c['accent']}; letter-spacing: 3px;
                       border: 2px solid {c['accent']}; border-radius: 8px; padding: 0px 14px; }}
        QPushButton#boardKey {{ padding: 3px 10px; min-width: 34px; font-weight: 800; }}
        QPushButton#boardKey:checked {{ background: {c['accent']}; color: #111; border-color: {c['accent']}; }}
        QPushButton#boardKey[absent="true"] {{ color: {c['muted']}; border-style: dashed; }}
        QPushButton#boardKey[absent="true"]:checked {{ background: {c['warn']}; color: #111; }}
        QToolButton#portsButton {{ padding: 3px 8px; font-weight: 700; border: 1px solid {c['button_border']};
                                  border-radius: 5px; background: {c['button']}; color: {c['button_text']}; }}
        QToolButton#portsButton[attention="true"] {{ background: {c['warn']}; color: #111; }}
        QToolButton#portsButton::menu-indicator {{ image: none; }}
        QLabel#status {{ font-size: 15px; font-weight: 700; padding: 3px 10px; border-radius: 4px; }}
        QLabel#estimate {{ background: {c['field']}; padding: 7px; border-radius: 4px; color: {c['text']};
                          border: 1px solid {c['border']}; }}
        QLabel#error {{ color: {c['err']}; font-weight: 600; }}
        QGroupBox {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 6px;
                    margin-top: 12px; padding-top: 10px; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {c['title']};
                           font-weight: 800; }}
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {c['field']}; border: 1px solid {c['border']};
                    border-radius: 4px; padding: 3px 5px; color: {c['text']}; }}
        QComboBox QAbstractItemView {{ background: {c['field']}; color: {c['text']};
                    selection-background-color: {c['button']}; }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {c['accent']}; }}
        QPushButton {{ background: {c['button']}; border: 1px solid {c['button_border']}; border-radius: 5px;
                      padding: 5px 12px; color: {c['button_text']}; font-weight: 600; }}
        QPushButton:hover {{ border-color: {c['accent']}; }}
        QPushButton:checked {{ background: {c['warn']}; color: #111; font-weight: 700; }}
        QPushButton:disabled {{ color: {c['muted']}; }}
        QPushButton#start {{ background: {c['start']}; color: white; font-weight: 800; font-size: 14px;
                            padding: 7px 22px; border: none; }}
        QPushButton#start:hover {{ background: {c['start_hover']}; }}
        QPushButton#stop {{ background: {c['stop']}; color: white; font-weight: 800; font-size: 14px;
                           padding: 7px 22px; border: none; }}
        QPushButton#stop:disabled, QPushButton#start:disabled {{ background: {c['field']}; color: {c['muted']}; }}
        QPlainTextEdit {{ background: {c['log_bg']}; color: {c['log_fg']}; border: 1px solid {c['border']};
                         border-radius: 4px; }}
        QScrollArea {{ background: transparent; }}
        QSlider::groove:horizontal {{ height: 6px; background: {c['field']}; border-radius: 3px; }}
        QSlider::handle:horizontal {{ background: {c['accent']}; width: 14px; margin: -5px 0; border-radius: 7px; }}
        QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 3px; }}
        QLabel#monitor {{ background: #000; border: 1px solid {c['border']}; }}
        QLabel#monitorInfo {{ color: {c['muted']}; font-size: 11px; }}
        QLabel#monitorHead {{ color: {c['accent']}; font-weight: 700; padding: 2px 6px 0 6px; }}
        QLabel#tally {{ font-weight: 800; font-size: 13px; padding: 4px; border-radius: 4px;
                       background: {c['field']}; color: {c['muted']}; }}
        QLabel#tally[mode="program"] {{ background: #c0182a; color: white; }}
        QLabel#tally[mode="preview"] {{ background: {c['warn']}; color: #111; }}
        QLabel#tally[mode="waiting"] {{ background: {c['field']}; color: {c['warn']}; }}
        QLabel#tally[mode="lock"] {{ background: #14a04a; color: white; }}
        QDockWidget::title {{ background: {c['panel']}; padding: 4px; }}
        QMenuBar {{ background: {c['panel']}; color: {c['text']}; }}
        QMenuBar::item:selected, QMenu::item:selected {{ background: {c['button']}; color: white; }}
        QMenu {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; }}
        QToolButton#audioKey {{ padding: 4px 10px; font-weight: 700; border: 1px solid {c['border']}; border-radius: 6px;
                               background: {c['log_bg'] if name != 'light' else c['field']}; color: {c['muted']}; }}
        QToolButton#audioKey:checked {{ color: {c['ok']}; border-color: {c['ok']}; }}
        QToolButton#playerKey {{ padding: 6px 14px; font-weight: 800; font-size: 13px; border: 1px solid {c['accent']};
                                border-radius: 6px; color: {c['accent']};
                                background: {c['log_bg'] if name != 'light' else c['field']}; }}
        QToolButton#playerKey:hover {{ background: {c['button']}; color: white; }}
        QToolButton#playerKey::menu-indicator {{ image: none; width: 0px; }}
        QToolButton#viewKey {{ font-weight: 800; border: 1px solid {c['border']}; border-radius: 6px;
                              background: {c['log_bg'] if name != 'light' else c['field']}; color: {c['muted']}; }}
        QToolButton#viewKey:hover {{ border-color: {c['accent']}; }}
        QToolButton#viewKey:checked {{ color: white; background: {c['button']}; border-color: {c['accent']}; }}
        QToolButton#modeKey {{ font-weight: 800; border: 1px solid {c['border']}; border-radius: 6px; padding: 0 8px;
                              background: {c['log_bg'] if name != 'light' else c['field']}; color: {c['muted']}; }}
        QToolButton#modeKey:hover {{ border-color: {c['accent']}; }}
        QToolButton#modeKey:checked {{ color: #101010; background: #ffd21e; border: 2px solid #ffffff; }}
        QPushButton#start:checked {{ background: {c['stop']}; color: white; }}
        QToolButton#memKey {{ font-weight: 700; font-size: 10px; padding: 0px; border: 1px solid {c['accent']}; border-radius: 6px;
                             background: {c['log_bg'] if name != 'light' else c['field']}; color: {c['text']}; }}
        QToolButton#memKey[empty="true"] {{ border-color: {c['border']}; color: {c['muted']}; }}
        QToolButton#memKey:hover {{ background: {c['button']}; color: white; }}
        QListWidget#sstvGallery::indicator {{ width: 14px; height: 14px; border-radius: 3px; margin: 1px;
                                           border: 1px solid {'#f2f5f8' if name != 'light' else '#33475b'};
                                           background: rgba(0, 0, 0, 150); }}
        QListWidget#sstvGallery::indicator:hover {{ border-color: {c['accent']}; }}
        QListWidget#sstvGallery::indicator:checked {{ background: {c['ok']}; border-color: #ffffff;
                                                   image: url({CHECK_SVG}); }}
        QCheckBox#autoPlay {{ color: {c['text']}; font-weight: 700; spacing: 8px; padding: 4px 8px;
                             background: {c['log_bg'] if name != 'light' else c['field']};
                             border: 1px solid {c['border']}; border-radius: 6px; }}
        QCheckBox#autoPlay:hover {{ border-color: {c['accent']}; }}
        QCheckBox#autoPlay:checked {{ color: {c['ok']}; border-color: {c['ok']}; }}
        QCheckBox#autoPlay::indicator {{ width: 16px; height: 16px; border-radius: 4px;
                                        border: 2px solid {c['muted']}; background: {c['field']}; }}
        QCheckBox#autoPlay::indicator:hover {{ border-color: {c['accent']}; }}
        QCheckBox#autoPlay::indicator:checked {{ background: {c['ok']}; border-color: {c['ok']};
                                                image: url({CHECK_SVG}); }}
    """


def status_colors(name):
    c = colors(name)
    return {"running": (c["ok"], "#dff5ea" if name == "light" else "#0b2a1c"),
            "idle": (c["muted"], "transparent"), "starting": (c["warn"], "transparent"),
            "stopping": (c["warn"], "transparent")}


CAPTION = {"bg": "#12161c", "text": "#dfe6ee"}        # v0.37.1: colours of the title bar (the dark theme's)


def _colorref(hexcolor):
    c = hexcolor.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return r | (g << 8) | (b << 16)


def dark_title_bar(widget, on=True):
    """Windows 10/11: dark title bar of a top-level window. DWMWA_USE_IMMERSIVE_DARK_MODE (20/19) and, on Windows 11,
    the caption, text and border colours set to the dark background (v0.37.1: dark mode alone left some windows
    white); the frame is redrawn at once. Remembered per native window (property pdx_dark_hwnd). No-op elsewhere."""
    import sys
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        value = ctypes.c_int(1 if on else 0)
        for attr in (20, 19):                      # 20 = Windows 11 / 10 20H1+, 19 = older Windows 10 builds
            if dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
        if on:
            for attr, col in ((35, CAPTION["bg"]), (36, CAPTION["text"]), (34, CAPTION["bg"])):
                v = ctypes.c_uint(_colorref(col))   # 35 caption, 36 text, 34 border (Windows 11 build 22000+)
                dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
        widget.setProperty("pdx_dark_hwnd", hwnd if on else 0)
        if widget.isVisible():                     # a window already on screen repaints its frame now
            u = ctypes.windll.user32
            u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
            u.RedrawWindow(hwnd, None, None, 0x0400 | 0x0001 | 0x0100)     # RDW_FRAME | INVALIDATE | UPDATENOW
    except Exception:
        pass


def dark_title_needed(widget):
    """True if this visible window has not got the dark title on its current native window (new HWND, etc.)."""
    try:
        return widget.isWindow() and widget.isVisible() and \
            widget.property("pdx_dark_hwnd") != int(widget.effectiveWinId() or 0)
    except Exception:
        return False


def title_is_dark(widget):
    """Read back the dark title attribute (tests). None outside Windows."""
    import sys
    if sys.platform != "win32":
        return None
    import ctypes
    v = ctypes.c_int(0)
    for attr in (20, 19):
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(int(widget.winId()), attr, ctypes.byref(v), ctypes.sizeof(v)) == 0:
            return bool(v.value)
    return None
