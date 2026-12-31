"""v0.57.1 (the user, 30/12): About / credits and license window with clickable links to both projects
(IZ7PDX - Pd4Pdx Desktop and SP8ESA), the other credits and the licences; LICENSE and THIRD_PARTY.md open."""
import os

from qt import QtCore, QtGui, QtWidgets as W
from i18n import T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PD4PDX_URL = "https://github.com/Photoluis/Pd4Pdx_Desktop"
SP8ESA_URL = "https://github.com/SP8ESA"
ESP32_DATV_URL = "https://github.com/SP8ESA/ESP32-DATV"
LICENSE_URL = "https://polyformproject.org/licenses/noncommercial/1.0.0"
# (name, what, licence, link)
CREDITS = (
    ("Qt 6 / PySide6", "GUI", "LGPL-3.0", "https://www.qt.io/qt-for-python"),
    ("numpy", "DSP", "BSD-3-Clause", "https://numpy.org"),
    ("ephem (PyEphem)", "satellites, Sun, Moon", "MIT", "https://rhodesmill.org/pyephem/"),
    ("pyserial", "rotators, boards", "BSD", "https://github.com/pyserial/pyserial"),
    ("libiio / pylibiio / pyadi-iio", "ADALM-Pluto", "LGPL-2.1 / ADI BSD", "https://github.com/analogdevicesinc/libiio"),
    ("librtlsdr (osmocom)", "RTL-SDR", "GPL-2.0+", "https://osmocom.org/projects/rtl-sdr"),
    ("libhackrf", "HackRF One", "GPL-2.0", "https://github.com/greatscottgadgets/hackrf"),
    ("SDRplay API", "RSP receivers", "SDRplay licence", "https://www.sdrplay.com/api/"),
    ("leansdr / leandvb", "DVB-S2 RX", "GPL-3.0", "https://github.com/pabr/leansdr"),
    ("LDPC (Ahmet Inan)", "DVB-S2 RX", "see source", "https://github.com/xdsopl/LDPC"),
    ("ssdv (Philip Heron)", "SSDV", "GPL-3.0", "https://codeberg.org/fsphil/ssdv"),
    ("HSmodem / oscardata (DJ0ABR)", "QO-100 data", "GPL-3.0", "https://github.com/dj0abr/SSB_HighSpeed_Modem"),
    ("FFmpeg", "video / audio", "LGPL / GPL", "https://ffmpeg.org"),
    ("Natural Earth", "world maps", "public domain", "https://www.naturalearthdata.com"),
    ("CelesTrak, SatNOGS DB, AMSAT", "orbital elements, transmitters, status", "data of their owners",
     "https://celestrak.org"),
    ("BATC", "QO-100 WB spectrum", "online service", "https://eshail.batc.org.uk/wb/"),
)


def link(url, text=None):
    return f'<a style="color:#7cc4ff" href="{url}">{text or url}</a>'


def about_html(title, version):
    rows = "".join(f"<tr><td>{link(u, n)}</td><td>{T(w)}</td><td>{l}</td></tr>" for n, w, l, u in CREDITS)
    return (f"<h2 style='margin:0'>{title} · v{version}</h2>"
            f"<p><b>IZ7PDX – Pd4Pdx Desktop</b>: {link(PD4PDX_URL)}<br>"
            f"<b>SP8ESA</b>: {link(SP8ESA_URL)} · ESP32-DATV v0.1.1 {link(ESP32_DATV_URL, T('(original code)'))}</p>"
            f"<p>{T('License')}: <b>{link(LICENSE_URL, 'PolyForm Noncommercial 1.0.0')}</b> — "
            f"{T('free for noncommercial use; credit')} “Pd4Pdx Desktop by IZ7PDX”.<br>"
            "Required Notice: Copyright (c) 2026 SP8ESA<br>"
            "Required Notice: Copyright (c) 2026 IZ7PDX - Pd4Pdx Desktop</p>"
            f"<p><b>{T('Other credits and licences')}</b></p>"
            "<table cellspacing='0' cellpadding='3'>" + rows + "</table>"
            f"<p>{T('Satellite pictures: see host/sat_img/CREDITS.md. Each part keeps its own licence: THIRD_PARTY.md.')}"
            "</p>")


class AboutDialog(W.QDialog):
    def __init__(self, title, version, logo=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("About") + " · " + title)
        lay = W.QVBoxLayout(self)
        if logo and os.path.exists(logo):
            pic = W.QLabel()
            pic.setPixmap(QtGui.QPixmap(logo).scaledToHeight(90, QtCore.Qt.SmoothTransformation))
            pic.setAlignment(QtCore.Qt.AlignCenter)
            lay.addWidget(pic)
        self.text = W.QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setHtml(about_html(title, version))
        self.text.setMinimumSize(760, 460)
        lay.addWidget(self.text, 1)
        keys = W.QHBoxLayout()
        for label, name in ((T("LICENSE"), "LICENSE"), ("THIRD_PARTY.md", "THIRD_PARTY.md")):
            b = W.QPushButton(label)
            b.clicked.connect(lambda _c=False, n=name: self.open_file(n))
            keys.addWidget(b)
        keys.addStretch(1)
        close = W.QPushButton(T("Close"))
        close.clicked.connect(self.accept)
        keys.addWidget(close)
        lay.addLayout(keys)

    @staticmethod
    def open_file(name):
        p = os.path.join(ROOT, name)
        url = QtCore.QUrl.fromLocalFile(p) if os.path.exists(p) else QtCore.QUrl(PD4PDX_URL + "/blob/main/" + name)
        QtGui.QDesktopServices.openUrl(url)
