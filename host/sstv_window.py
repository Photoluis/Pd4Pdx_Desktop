"""SSTV station of Pd4Pdx Desktop (menu Tools): RX, TX and GALLERY.

RX: audio from a sound card or from an audio file (WAV, FLAC, MP3, OGG... through ffmpeg; listened to or decoded at
full speed), spectrum + waterfall of the audio beside the picture, VIS or sync start, every picture archived with
its audio and its telemetry (JSON). GALLERY: pictures with telemetry, audio played in the internal player (with its
spectrum) or in the Windows player, picture in the Windows viewer. TX: picture + texts -> SSTV audio played on an
audio output (to a radio) or saved; the spectrum of what goes out. The SDRs (SSB demodulator) come in a next phase.
Also runnable alone: python sstv_window.py [audio file]."""
import json
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np
from qt import QtCore, QtGui
from qt import QtWidgets as W
import qt_audio as M

import sstv
from sstv_widgets import AudioPlayer, AudioScope, LiveOut, RfScope
import sdr_audio
import rtty
import ssdv_rx
import sdr_tx
import tx_board
import ptt_relay

try:
    from i18n import T
except Exception:
    def T(text):
        return text

FS = sstv.FS
ATT_KEYS = {"hackrf": "sstvtx_hk_level", "plutoplus": "sstvtx_plus_att", "pluto": "sstvtx_att"}
SDR_OUT = ("pluto", "plutoplus", "hackrf")          # v0.72.0: outputs that go on the air
RAW_KEEP_S = 360                     # audio kept for the archive (PD 240 lasts ~4 min)


def default_dir():
    pics = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.PicturesLocation) or Path.home())
    return pics / "Pd4Pdx_SSTV"


def to_qimage(img):
    img = np.ascontiguousarray(img)
    h, w = img.shape[:2]
    return QtGui.QImage(img.data, w, h, 3 * w, QtGui.QImage.Format_RGB888).copy()


def from_qimage(q):
    q = q.convertToFormat(QtGui.QImage.Format_RGB888)
    ptr = bytes(q.constBits())[:q.sizeInBytes()]          # v0.46.0: PySide6 gives a memoryview
    return np.frombuffer(ptr, np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 3] \
        .reshape(q.height(), q.width(), 3).copy()


SSDV_MARK, SSDV_SPACE = 2000.0, 1500.0             # RTTY tones of the SSDV TX (USB audio, 500 Hz shift)


def sweep_fraction(mode, seconds):
    """Part of the picture already sent after `seconds` of a transmission (VIS and leading tones first)."""
    head = sum(t[2] for t in sstv.vis_tones(mode.vis) + mode.pre) / 1000
    return max(0.0, min(1.0, (seconds - head) / (mode.frames * mode.frame_ms / 1000)))


def open_external(path):
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))


class Picture(W.QWidget):
    """A picture scaled with its aspect ratio on the dark background."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.image = None
        self.text = text
        self.sweep = None                     # TX: fraction of the picture already sent (None = picture at 100 %)
        self.setMinimumSize(240, 180)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def set_array(self, img):
        self.image = to_qimage(img) if img is not None else None
        self.update()

    def set_qimage(self, q):
        self.image = q if q is not None and not q.isNull() else None
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        if self.image is None:
            p.setPen(QtGui.QColor("#788c96"))
            p.drawText(self.rect(), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.text)
            return
        img = self.image.scaled(self.size(), QtCore.Qt.KeepAspectRatio,
                                QtCore.Qt.SmoothTransformation if self.image.width() >= 160 else
                                QtCore.Qt.FastTransformation)
        x0, y0 = (self.width() - img.width()) // 2, (self.height() - img.height()) // 2
        p.drawImage(x0, y0, img)
        if self.sweep is None:
            return
        # TX: what is still to be sent at 50 % brightness, a soft band from 50 to 100 % just under the line on air,
        # what is already sent at 100 %; a bright scan line where the transmission is now
        w, h = img.width(), img.height()
        y = y0 + int(round(max(0.0, min(1.0, self.sweep)) * h))
        band = max(6, h // 14)
        dim = QtGui.QColor(0, 0, 0, 128)
        if y + band < y0 + h:
            p.fillRect(x0, y + band, w, y0 + h - y - band, dim)
        g = QtGui.QLinearGradient(0, y, 0, y + band)
        g.setColorAt(0, QtGui.QColor(0, 0, 0, 0))
        g.setColorAt(1, dim)
        p.fillRect(QtCore.QRect(x0, y, w, min(band, y0 + h - y)), g)
        if self.sweep < 1:
            glow = QtGui.QLinearGradient(0, y - 5, 0, y + 5)
            glow.setColorAt(0, QtGui.QColor(255, 52, 38, 0))
            glow.setColorAt(.5, QtGui.QColor(255, 90, 70, 230))
            glow.setColorAt(1, QtGui.QColor(255, 52, 38, 0))
            p.fillRect(QtCore.QRect(x0, y - 5, w, 10), glow)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 240, 220), 1))
            p.drawLine(x0, y, x0 + w - 1, y)


def big(label, k=1.25):
    f = label.font()
    f.setPointSizeF(f.pointSizeF() * k)
    f.setBold(True)
    label.setFont(f)
    return label


# ======================================================================================================== RX ======
class RxTab(W.QWidget):
    saved = QtCore.pyqtSignal(str)                # json path of a new archived picture
    identified = QtCore.pyqtSignal(str, str)             # v0.71.0: json of the picture, call of its FSK ID

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.dec = None
        self.audio = self.io = None
        self.file_x, self.file_pos, self.file_name = None, 0, ""
        self.player = AudioPlayer(self)
        self.player.finished.connect(self.stop)
        self.raw, self.raw_base, self.total = np.zeros(0, np.float32), 0, 0
        self.snrs = []
        lay = W.QVBoxLayout(self)
        row = W.QHBoxLayout()
        self.source = W.QComboBox()
        for dev in M.QAudioDeviceInfo.availableDevices(M.QAudio.AudioInput):
            self.source.addItem("🎙 " + dev.deviceName(), dev)
        self.source.addItem("📁 " + T("Audio file (WAV, FLAC, MP3, OGG…)"), "file")
        self.source.addItem("📡 " + T("SDR receiver (SSB / FM demodulator)"), "sdr")
        last = win.setting("sstvrx_source", "")
        if last and self.source.findText(last) >= 0:
            self.source.setCurrentIndex(self.source.findText(last))
        self.listen = W.QCheckBox(T("Listen"))
        self.listen.setToolTip(T("Play the audio on the speakers while it is decoded (file: real time; SDR: live)"))
        self.listen.setChecked(str(win.setting("sstvrx_listen", "true")).lower() == "true")
        self.rx_vol = W.QSlider(QtCore.Qt.Horizontal)        # speaker volume of the listening (SDR live and file)
        self.rx_vol.setRange(0, 100)
        self.rx_vol.setValue(int(win.setting("sstvrx_vol", 80)))
        self.rx_vol.setFixedWidth(110)
        self.rx_vol.setToolTip(T("Volume"))
        self.rx_vol.valueChanged.connect(self.set_rx_volume)
        self.fast = W.QCheckBox(T("Full speed"))
        self.fast.setToolTip(T("Audio file without listening: decoded as fast as possible"))
        self.fast.setChecked(str(win.setting("sstvrx_fast", "false")).lower() == "true")
        self.auto_sync = W.QCheckBox(T("Also without VIS"))
        self.auto_sync.setToolTip(T("Start also a picture already in progress, recognised from its sync pulses"))
        self.auto_sync.setChecked(str(win.setting("sstvrx_autosync", "true")).lower() == "true")
        self.start_button = W.QPushButton("▶ START")
        self.start_button.setCheckable(True)
        self.start_button.setMinimumWidth(130)
        self.start_button.toggled.connect(self.toggle)
        row.addWidget(W.QLabel(T("Source")))
        row.addWidget(self.source, 1)
        lay.addLayout(row)
        self.sdr_row = W.QWidget()
        sr = W.QHBoxLayout(self.sdr_row)
        sr.setContentsMargins(0, 0, 0, 0)
        self.receiver = W.QComboBox()
        for k, name in sdr_audio.RECEIVERS.items():
            self.receiver.addItem(name, k)
        self.receiver.setCurrentIndex(max(0, self.receiver.findData(win.setting("sstv_sdr_kind", "rtl"))))
        self.dial = W.QDoubleSpinBox()
        self.dial.setDecimals(6)
        self.dial.setRange(1.0, 20000.0)
        self.dial.setSingleStep(0.00001)
        self.dial.setSuffix(" MHz")
        self.dial.setKeyboardTracking(False)
        self.dial.setToolTip(T("Dial frequency (suppressed carrier) as on the air: the receiver tunes to dial - LO"))
        self.dial.setValue(float(win.setting("sstv_sdr_dial", 10489.87)))
        self.dial.setMinimumWidth(170)
        self.lo = W.QDoubleSpinBox()
        self.lo.setDecimals(6)
        self.lo.setRange(0.0, 30000.0)
        self.lo.setSingleStep(1.0)
        self.lo.setSuffix(" MHz")
        self.lo.setSpecialValueText(T("0 = direct"))
        self.lo.setKeyboardTracking(False)
        self.lo.setToolTip(T("LO of this window: LNB or converter in front of the receiver (QO-100: 9750 or 9739). "
                             "0 = direct reception (2 m, 70 cm, HF). Independent of the LNB LO of the DATV RX."))
        self.lo.setValue(float(win.setting("sstv_sdr_lo", win.setting("lnb_lo", 9750.0))))
        self.lo.setMinimumWidth(120)
        self.dmode = W.QComboBox()
        for m in sdr_audio.MODES:
            self.dmode.addItem(m, m)
        self.dmode.setCurrentIndex(max(0, self.dmode.findData(win.setting("sstv_sdr_mode", "USB"))))
        self.preset = W.QComboBox()
        for key, label, *_ in sdr_audio.RX_PRESETS:
            self.preset.addItem(T(label), key)
        self.preset.setToolTip(T("Frequency presets: QO-100 through the LNB or direct reception"))
        self.sync_preset()
        self.preset.activated.connect(lambda _i: self.apply_preset())
        for t, wdg in ((T("Receiver"), self.receiver), ("", self.preset), (T("Dial"), self.dial), ("LO", self.lo),
                       (T("Mode"), self.dmode)):
            if t:
                sr.addWidget(W.QLabel(t))
            sr.addWidget(wdg)
        row.addWidget(self.sdr_row)                     # v0.49.0: one row of controls (more room for the picture)
        for w in (self.listen, W.QLabel("🔊"), self.rx_vol, self.fast, self.auto_sync, self.start_button):
            row.addWidget(w)
        self.sdr = None
        self.sinks = []                               # other decoders of the same audio (SSDV / RTTY)
        self.src_label = ""
        self.live = LiveOut(self)
        self.source.currentIndexChanged.connect(lambda _i: self.show_sdr())
        self.dial.valueChanged.connect(self.dial_changed)
        self.lo.valueChanged.connect(self.lo_changed)
        self.dmode.currentIndexChanged.connect(lambda _i: self.mode_changed())
        info = W.QHBoxLayout()                        # v0.49.0: state and meters in the right column
        info.setContentsMargins(0, 0, 0, 0)
        self.state = big(W.QLabel(T("stopped")))
        self.state.setWordWrap(True)
        self.tone = W.QLabel("— Hz")
        self.tone.setToolTip(T("Audio frequency now: 1200 sync, 1500 black, 2300 white, 1900 leader of the VIS"))
        self.snr = W.QLabel("S/N —")
        self.level = W.QProgressBar()
        self.level.setRange(0, 100)
        self.level.setFormat(T("level") + " %p %")
        self.level.setMaximumWidth(200)
        # v0.57.0 (the user, 30/12): noise reduction of the picture (picture_nr.py), AUTO = from its own grain
        import picture_nr
        self.img_nr = W.QComboBox()
        for lv in (-1, 0, 1, 2, 3):
            self.img_nr.addItem(picture_nr.LEVELS[lv], lv)
        self.img_nr.setCurrentIndex(max(0, self.img_nr.findData(int(self.win.setting("sstv_img_nr", -1)))))
        self.img_nr.setToolTip(T("Noise reduction of the received picture (the haze of the noise): AUTO = level from "
                                 "the noise measured in the picture. The original is kept in the raw folder of the gallery"))
        self.img_nr.currentIndexChanged.connect(self.img_nr_changed)
        # v0.61.0 (the user, 30/12): in series after the NR: MASK (sharpening) and colour contrast
        self.img_mask = W.QComboBox()
        for lv in (0, 1, 2, 3):
            self.img_mask.addItem(picture_nr.MASK_LEVELS[lv], lv)
        self.img_mask.setCurrentIndex(max(0, self.img_mask.findData(int(self.win.setting("sstv_img_mask", 1)))))
        self.img_mask.setToolTip(T("Sharpening of the picture after the NR (unsharp mask): edges and letters "
                                   "sharper, the grain left by the NR is not sharpened"))
        self.img_mask.currentIndexChanged.connect(self.img_nr_changed)
        self.img_color = W.QComboBox()
        for lv in (0, 1, 2, 3):
            self.img_color.addItem(T(picture_nr.COLOR_LEVELS[lv]), lv)
        self.img_color.setCurrentIndex(max(0, self.img_color.findData(int(self.win.setting("sstv_img_color", 1)))))
        self.img_color.setToolTip(T("Colour contrast after NR and MASK: contrast stretched on the picture and "
                                    "stronger colours. NR + MASK + COLOUR = processed picture"))
        self.img_color.currentIndexChanged.connect(self.img_nr_changed)
        self.nr_note = W.QLabel("")
        self._nr_t = 0.0
        for w in (self.tone, self.snr, self.level, self.img_nr, self.img_mask, self.img_color, self.nr_note):
            info.addWidget(w)
        info.addStretch(1)
        split = W.QSplitter(QtCore.Qt.Horizontal)
        self.picture = Picture(T("Waiting for a VIS code (start of an SSTV picture)"))
        self.scope = AudioScope("#32ff6e", "RX")
        self.rf = RfScope()
        self.rf.tune.connect(lambda mhz: self.dial.setValue(mhz))
        # v0.29.0: with the main window, the RF spectrum is shown there and this space describes the source
        import source_info
        self.info = source_info.SourceInfo(win.store)
        self.info.note.hide()                             # v0.36.0: the RF spectrum is here too
        self.info.hide()
        meters = W.QWidget()
        ml = W.QVBoxLayout(meters)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.state)
        ml.addLayout(info)
        right = W.QSplitter(QtCore.Qt.Vertical)
        right.addWidget(meters)
        right.addWidget(self.info)
        right.addWidget(self.rf)
        right.addWidget(self.scope)
        right.setSizes([70, 300, 230, 260])
        right.setStretchFactor(0, 0)
        split.addWidget(self.picture)
        split.addWidget(right)
        split.setStretchFactor(0, 3)                  # v0.49.0: the received picture first
        split.setStretchFactor(1, 2)
        split.setSizes([1000, 620])
        self.split = split
        lay.addWidget(split, 1)
        self.position = W.QProgressBar()
        self.position.setFormat("%v / %m s")
        self.position.hide()
        lay.addWidget(self.position)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)
        self.show_sdr()

    # --- SDR ------------------------------------------------------------------------------------------------------
    def show_sdr(self):
        on = self.source.currentData() == "sdr"
        self.sdr_row.setVisible(on)
        self.rf.setVisible(on)                            # v0.36.0: card + narrow RF spectrum, also with the main
        self.info.setVisible(on)                          # window (which shows the same RF spectrum)
        self.fast.setEnabled(not on)
        self.update_info()

    def update_info(self):
        if not self.info.isHidden() or getattr(self.win, "rf_host", None) is not None:
            self.info.update_source(self.preset.currentData(), self.dial.value(), self.lo.value(),
                                    self.dmode.currentData(), self.receiver.currentText())

    def panel_text(self):
        """Title of the RF spectrum in the main window."""
        return f"SSTV RX · {self.receiver.currentText()} · {self.dial.value():.6f} MHz {self.dmode.currentData()}" + \
            (f" · LO {self.lo.value():.6f}" if self.lo.value() > 0 else "")

    def rf_view(self):
        """The RF spectrum in use: the one in the main window (v0.29.0) or this window's own."""
        host = getattr(self.win, "rf_host", None)
        return host if host is not None else self.rf

    def own_window(self):
        """v0.48.1: the SSTV window is a window of its own on the screen (not a page of the main window)."""
        w = self.win
        return w.isWindow() and w.isVisible()

    def feed_rf(self, z):
        """v0.48.1: ONE RF spectrum only (two big waterfalls on two monitors made everything jerky): the SSTV
        window's own when it is a window of its own, otherwise the one in the main window."""
        host = getattr(self.win, "rf_host", None)
        own = host is None or self.own_window()
        if self.rf.isHidden() == own:
            self.rf.setVisible(own)
        if own:
            self.rf.feed(z)
            if host is not None and host.owner == "SSTV" and not getattr(host, "elsewhere", False):
                host.elsewhere = True
                host.scope.message = T("RF spectrum in the SSTV window")
                host.scope.update()
        else:
            if host is not None:
                host.elsewhere = False
                host.feed(z)

    def rf_setup(self, rate, dial, mode):
        host = getattr(self.win, "rf_host", None)
        if host is not None:
            host.setup(rate, dial, mode, self.panel_text())
        self.rf.setup(rate, dial, mode)
        self.update_info()

    def sdr_name(self):
        lo = f" LO {self.lo.value():g}" if self.lo.value() > 0 else ""
        return f"SDR {self.receiver.currentText().split(' ')[0]} {self.dial.value():.6f} {self.dmode.currentData()}{lo}"

    def open_sdr(self):
        kind, dial, mode = self.receiver.currentData(), self.dial.value(), self.dmode.currentData()
        self.win.save_setting("sstv_sdr_kind", kind)
        self.win.save_setting("sstv_sdr_dial", dial)
        self.win.save_setting("sstv_sdr_mode", mode)
        self.win.save_setting("sstv_sdr_lo", self.lo.value())
        self.sdr = sdr_audio.SdrAudio(kind, dial, mode, self.win.store, lo_mhz=self.lo.value(), owner="SSTV")
        self.rf_setup(self.sdr.mid, dial, mode)
        self.src_label = self.sdr_name()

    def close_sdr(self):
        if self.sdr is not None:
            self.sdr.close()
        self.sdr = None

    def sync_preset(self):
        """Shows the preset that the dial / LO / mode are (or Direct / Custom)."""
        key = sdr_audio.match_rx_preset(self.lo.value(), self.dial.value(), self.dmode.currentData(), self.win.store)
        self.preset.setCurrentIndex(max(0, self.preset.findData(key)))

    def apply_preset(self):
        key = self.preset.currentData()
        p = {k: (lo, dial, mode) for k, _l, lo, dial, mode in sdr_audio.RX_PRESETS}[key]
        lo, dial, mode = p
        if lo is None:                                  # Custom: nothing to set
            return
        lo = sdr_audio.preset_lo(lo, self.win.store)
        if dial is None and lo == 0 and self.dial.value() > 6000:
            dial = 144.500                              # Direct from a QO-100 dial: a sensible start
        reopen = self.sdr is not None and abs(lo - self.lo.value()) > 1e-9
        for w in (self.lo, self.dial, self.dmode):
            w.blockSignals(True)
        self.lo.setValue(lo)
        if dial is not None:
            self.dial.setValue(dial)
        if mode is not None:
            self.dmode.setCurrentIndex(max(0, self.dmode.findData(mode)))
        for w in (self.lo, self.dial, self.dmode):
            w.blockSignals(False)
        self.win.save_setting("sstv_sdr_lo", self.lo.value())
        self.win.save_setting("sstv_sdr_mode", self.dmode.currentData())
        if reopen:
            self.reopen_sdr()
        self.dial_changed(self.dial.value())
        self.mode_changed()
        self.sync_preset()

    def lo_changed(self, v):
        self.win.save_setting("sstv_sdr_lo", v)
        self.sync_preset()
        self.update_info()
        if self.sdr is not None:                        # another LO = another hardware frequency: open again
            self.reopen_sdr()
            if self.sdr is not None:
                self.rf_setup(self.sdr.mid, self.dial.value(), self.dmode.currentData())

    def reopen_sdr(self):
        self.close_sdr()
        try:
            self.open_sdr()
        except Exception as e:
            self.state.setText(f"SDR: {e}")
            self.stop()

    def dial_changed(self, v):
        self.win.save_setting("sstv_sdr_dial", v)
        self.sync_preset()
        self.update_info()
        if self.sdr is None:
            return
        if not self.sdr.set_dial(v):                     # outside the hardware window: open it again there
            self.close_sdr()
            try:
                self.open_sdr()
            except Exception as e:
                self.state.setText(f"SDR: {e}")
                self.stop()
                return
        self.rf_setup(self.sdr.mid, v, self.dmode.currentData())
        self.src_label = self.sdr_name()

    def mode_changed(self):
        mode = self.dmode.currentData()
        self.win.save_setting("sstv_sdr_mode", mode)
        self.sync_preset()
        self.update_info()
        if self.sdr is not None:
            self.sdr.set_mode(mode)
            self.rf_setup(self.sdr.mid, self.dial.value(), mode)
            self.src_label = self.sdr_name()

    # --- start / stop ---------------------------------------------------------------------------------------------
    def toggle(self, on):
        self.start() if on else self.stop()

    def start(self, path=None):
        self.stop(quiet=True)
        self.dec = sstv.SstvDecoder(FS)
        import sstv_fskid
        self.ids = sstv_fskid.Listener(self.id_found)      # v0.71.0: callsign in tones after the picture
        self.src_label = ""
        self.dec.auto_sync = self.auto_sync.isChecked()
        self.raw, self.raw_base, self.total = np.zeros(0, np.float32), 0, 0
        self.scope.clear()
        src = self.source.currentData()
        w = self.win
        w.save_setting("sstvrx_source", self.source.currentText())
        w.save_setting("sstvrx_listen", self.listen.isChecked())
        w.save_setting("sstvrx_fast", self.fast.isChecked())
        w.save_setting("sstvrx_autosync", self.auto_sync.isChecked())
        if src == "sdr" and not path:
            self.file_name = ""
            try:
                self.open_sdr()
            except Exception as e:
                self.state.setText(f"SDR: {e}")
                self.set_checked(False)
                return
            if self.listen.isChecked():
                self.live.start(volume=self.rx_vol.value() / 100)
            self.timer.start()
        elif path or src == "file":
            if not path:
                path = W.QFileDialog.getOpenFileName(self, T("Audio file"), str(w.setting("sstv_last_file", "")),
                                                     T("Audio") + f" ({sstv.AUDIO_FILES});;*.*",
                                                     options=W.QFileDialog.DontUseNativeDialog)[0]
            if not path:
                self.set_checked(False)
                return
            w.save_setting("sstv_last_file", str(Path(path).parent))
            try:
                self.file_x, self.file_pos, self.file_name = sstv.read_audio(path), 0, Path(path).name
            except Exception as e:
                self.state.setText(f"{T('Audio file')}: {e}")
                self.set_checked(False)
                return
            self.position.setRange(0, int(len(self.file_x) / FS))
            self.position.show()
            if self.listen.isChecked():
                self.player.set_volume(self.rx_vol.value() / 100)
                self.player.play(self.file_x, tap=self.feed)
            else:
                self.timer.start()
        else:
            self.file_name = ""
            fmt = M.QAudioFormat()
            fmt.setSampleRate(FS)
            fmt.setChannelCount(1)
            fmt.setSampleSize(16)
            fmt.setCodec("audio/pcm")
            fmt.setByteOrder(M.QAudioFormat.LittleEndian)
            fmt.setSampleType(M.QAudioFormat.SignedInt)
            if not src.isFormatSupported(fmt):
                fmt = src.nearestFormat(fmt)
            self.fmt = fmt
            self.audio = M.QAudioInput(src, fmt, self)
            self.audio.setBufferSize(fmt.sampleRate() * fmt.channelCount() * fmt.sampleSize() // 8)
            self.io = self.audio.start()
            self.timer.start()
        self.set_checked(True)
        self.state.setText(T("waiting for a VIS code"))

    def set_checked(self, on):
        self.start_button.blockSignals(True)
        self.start_button.setChecked(on)
        self.start_button.blockSignals(False)
        self.start_button.setText("■ STOP" if on else "▶ START")

    def stop(self, quiet=False):
        self.timer.stop()
        self.player.stop()
        self.close_sdr()
        self.live.stop()
        if self.audio:
            self.audio.stop()
        self.audio = self.io = None
        if self.dec is not None and not quiet:
            self.handle(self.dec.flush())
            self.ids.poll(self.raw, self.raw_base, final=True)
        self.file_x = None
        self.position.hide()
        self.set_checked(False)
        if not quiet and (self.dec is None or getattr(self.dec, "last_image", None) is None):
            self.state.setText(T("stopped"))

    # --- audio in -------------------------------------------------------------------------------------------------
    def samples_from_input(self):
        data = bytes(self.io.readAll()) if self.io else b""
        if not data:
            return None
        f = self.fmt
        if f.sampleSize() == 16:
            x = np.frombuffer(data[:len(data) // 2 * 2], "<i2").astype(np.float32) / 32768
        elif f.sampleSize() == 32 and f.sampleType() == M.QAudioFormat.Float:
            x = np.frombuffer(data[:len(data) // 4 * 4], "<f4")
        elif f.sampleSize() == 32:
            x = np.frombuffer(data[:len(data) // 4 * 4], "<i4").astype(np.float32) / 2 ** 31
        else:
            x = (np.frombuffer(data, np.uint8).astype(np.float32) - 128) / 128
        return sstv.resample(x[::max(1, f.channelCount())], f.sampleRate(), FS)

    def set_rx_volume(self, v):
        """Volume of the listening, at once (live SDR audio and file being played)."""
        self.win.save_setting("sstvrx_vol", v)
        if self.live.out is not None:
            self.live.out.setVolume(v / 100)
        self.player.set_volume(v / 100)

    def poll(self):
        if self.file_x is not None:
            fast = self.fast.isChecked()
            n = int(FS * (3.0 if fast else self.timer.interval() / 1000))
            x = self.file_x[self.file_pos:self.file_pos + n]
            self.file_pos += n
            if len(x) == 0:
                self.stop()
                return
            self.feed(x)
        elif self.sdr is not None:
            z = self.sdr.rf()
            self.feed_rf(z)
            x = self.sdr.take()
            if len(x):
                self.live.write(x)
                self.feed(x)
            if not self.sdr.running:
                self.state.setText(f"SDR: {self.sdr.error or T('stopped')}")
                err = self.state.text()
                self.stop()
                self.state.setText(err)
        else:
            x = self.samples_from_input()
            if x is not None:
                self.feed(x)

    def feed(self, x):
        """Every block of audio: archive ring, scope, decoder."""
        self.raw = np.concatenate([self.raw, x])
        self.total += len(x)
        cut = len(self.raw) - RAW_KEEP_S * FS
        if cut > 0:
            self.raw, self.raw_base = self.raw[cut:], self.raw_base + cut
        self.scope.feed(x)
        for sink in self.sinks:
            sink(x)
        self.level.setValue(int(min(100, np.sqrt(np.mean(x ** 2)) * 141)))
        if self.file_x is not None or self.player.playing():
            self.position.setValue(int(self.total / FS))
        self.handle(self.dec.feed(x))
        self.ids.poll(self.raw, self.raw_base)
        f = self.dec.last_freq
        self.tone.setText(f"{f:.0f} Hz" if 900 < f < 2600 else "— Hz")
        s = self.dec.snr_db() if self.dec.mode is not None else None
        if s is not None:                                  # measured on the sync pulses of the picture
            self.snr.setText(f"S/N {s:.0f} dB")
        else:                                              # between pictures: rough estimate from the spectrum
            s = self.scope.snr_db()
            self.snr.setText(f"S/N ~{s:.0f} dB" if s is not None else "S/N —")

    def handle(self, events):
        d = self.dec
        frames = False
        for kind, value in events:
            if kind in ("vis", "sync"):
                self.snrs = []
                self.show_picture(d.image, force=True)
                self.win.sound("lock")
            elif kind == "frame":
                frames = True
            elif kind == "abort":
                self.picture.set_array(None)
            elif kind == "done":
                self.show_picture(d.last_image, force=True)
                path = self.archive(d)
                info = d.last_info
                self.ids.offer(str(path or ""), d.last_end, info.get("tone_offset_hz", 0))
                late = info.get("placed") == "bottom"           # v0.29.0: joined late, the end of the picture
                self.state.setText(f"{info['mode']} · {T(value)} · {info['lines']}/{info['height']} " + T("lines") +
                                   (f" · {T('joined late: lines at the bottom')}" if late else "") +
                                   (f" · {T('saved')}" if path else ""))
                self.win.sound("slot")
        if d.mode is not None:
            if frames:
                self.show_picture(d.image)
            m = d.mode
            start = "VIS" if d.started_by == "VIS" else T("sync")
            self.state.setText(f"{m.name} ({start}) · {d.frames_done * m.lines_per_frame}/{m.height} "
                               f"{T('lines')} · {T('clock')} {d.slant_ppm:+.0f} ppm · AFC {d.foff:+.0f} Hz")

    def id_found(self, js, call):
        """v0.71.0: FSK ID heard after a picture: in its data (gallery) and in the QSO page."""
        self.state.setText(self.state.text() + f" · ID {call}")
        if js:
            try:
                info = json.loads(Path(js).read_text(encoding="utf-8"))
                info["fsk_id"] = call
                Path(js).write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
            except (OSError, ValueError):
                pass
        self.identified.emit(js, call)

    # --- picture noise reduction (v0.57.0) ------------------------------------------------------------------------
    def nr_picture(self, img):
        import picture_nr
        if img is None:
            return None, 0, 0.0
        return picture_nr.process(img, int(self.img_nr.currentData()), int(self.img_mask.currentData()),
                                  int(self.img_color.currentData()))      # v0.61.0: NR -> MASK -> COLOUR

    def show_picture(self, img, force=False):
        """The picture being received, cleaned (at most every 0.4 s while it is drawn: CPU)."""
        now = time.monotonic()
        if img is None or (not force and now - self._nr_t < 0.4):
            if img is None:
                self.picture.set_array(None)
            return
        self._nr_t = now
        out, lv, sigma = self.nr_picture(img)
        self.picture.set_array(out)
        auto = int(self.img_nr.currentData()) == -1
        mk, co = int(self.img_mask.currentData()), int(self.img_color.currentData())
        self.nr_note.setText((f"NR {lv}" if lv else "NR —") + (" (auto)" if auto else "") +
                             (f" + MASK {mk}" if mk else "") + (f" + {T('COLOUR')} {co}" if co else "") +
                             f" · grain {sigma:.0f}")

    def img_nr_changed(self, _i=None):
        self.win.save_setting("sstv_img_nr", int(self.img_nr.currentData()))
        self.win.save_setting("sstv_img_mask", int(self.img_mask.currentData()))
        self.win.save_setting("sstv_img_color", int(self.img_color.currentData()))
        d = self.dec
        img = d.image if d.mode is not None else getattr(d, "last_image", None)
        if img is not None:
            self.show_picture(img, force=True)

    # --- archive --------------------------------------------------------------------------------------------------
    def archive(self, d):
        """PNG + WAV (the transmission, 0.5 s before and after) + JSON telemetry in the gallery folder."""
        try:
            folder = self.win.folder()
            folder.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
            base = folder / f"{stamp}_{d.last_info['mode'].replace(' ', '')}"
            k = 2
            while base.with_suffix(".png").exists():             # two pictures in the same second (files)
                base = folder / f"{stamp}_{d.last_info['mode'].replace(' ', '')}_{k}"
                k += 1
            png, wav, js = base.with_suffix(".png"), base.with_suffix(".wav"), base.with_suffix(".json")
            clean, lv, sigma = self.nr_picture(d.last_image)
            if not to_qimage(clean).save(str(png)):
                return None
            raw_png = ""
            if lv or int(self.img_mask.currentData()) or int(self.img_color.currentData()):   # v0.57.0: the untouched picture beside the cleaned one
                (folder / "raw").mkdir(exist_ok=True)         # not in the gallery list
                raw = folder / "raw" / (base.name + "_raw.png")
                if to_qimage(d.last_image).save(str(raw)):
                    raw_png = "raw/" + raw.name
            a, b = d.last_span
            a, b = max(self.raw_base, a - FS // 2), min(self.raw_base + len(self.raw), b + FS // 2)
            audio = self.raw[a - self.raw_base:b - self.raw_base]
            if len(audio):
                sstv.write_wav(wav, audio)
            info = dict(d.last_info)
            info.update({"utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
                         "source": self.file_name or self.src_label or self.source.currentText().lstrip("🎙 "),
                         "from_file": bool(self.file_name),
                         "snr_db": d.last_info.get("snr_db"),
                         "seconds": round(len(audio) / FS, 1),
                         "image": png.name, "audio": wav.name if len(audio) else "",
                         "picture_nr": lv, "grain": round(sigma, 1), "image_raw": raw_png,
                         "picture_mask": int(self.img_mask.currentData()),          # v0.61.0
                         "picture_colour": int(self.img_color.currentData())})
            js.write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
            self.saved.emit(str(js))
            return js
        except OSError:
            return None


# ====================================================================================================== SSDV ======
class SsdvTab(W.QWidget):
    """RTTY / FSK -> SSDV packets + telemetry text, from the audio of the RX tab (SDR, sound card or file)."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.rx = None
        self.recv = ssdv_rx.SsdvReceiver()
        self.items = {}                                 # image key -> list item
        lay = W.QVBoxLayout(self)
        row = W.QHBoxLayout()
        self.on = W.QCheckBox(T("Decode RTTY / SSDV from the audio of the RX tab"))
        self.on.setChecked(str(win.setting("ssdv_on", "true")).lower() == "true")
        self.on.toggled.connect(lambda v: (win.save_setting("ssdv_on", v), self.reset()))
        row.addWidget(self.on)
        row.addStretch(1)
        self.baud = W.QComboBox()
        for b in rtty.BAUDS:
            self.baud.addItem(f"{b} baud", b)
        self.baud.setCurrentIndex(max(0, self.baud.findData(int(win.setting("ssdv_baud", 300)))))
        self.bits = W.QComboBox()
        for b in (8, 7):
            self.bits.addItem(f"{b} bit", b)
        self.bits.setCurrentIndex(max(0, self.bits.findData(int(win.setting("ssdv_bits", 8)))))
        self.stop = W.QComboBox()
        for v in (2.0, 1.5, 1.0):
            self.stop.addItem(f"{v:g} stop", v)
        self.stop.setCurrentIndex(max(0, self.stop.findData(float(win.setting("ssdv_stop", 2.0)))))
        self.reverse = W.QCheckBox(T("Reverse"))
        self.reverse.setChecked(str(win.setting("ssdv_rev", "false")).lower() == "true")
        retry = W.QPushButton(T("Find tones again"))
        retry.clicked.connect(self.reset)
        for w in (self.baud, self.bits, self.stop, self.reverse, retry):
            row.addWidget(w)
        for w in (self.baud, self.bits, self.stop):
            w.currentIndexChanged.connect(lambda _i: self.reset())
        self.reverse.toggled.connect(lambda _v: self.reset())
        lay.addLayout(row)
        self.state = big(W.QLabel(""), 1.1)
        lay.addWidget(self.state)
        split = W.QSplitter(QtCore.Qt.Horizontal)
        left = W.QWidget()
        ll = W.QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.list = W.QListWidget()
        self.list.currentItemChanged.connect(lambda it, _p: self.show_image(it))
        ll.addWidget(W.QLabel(T("Images (callsign · ID · packets)")))
        ll.addWidget(self.list, 2)
        ll.addWidget(W.QLabel(T("Text and telemetry")))
        self.text = W.QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(500)
        self.text.setObjectName("log")
        ll.addWidget(self.text, 3)
        split.addWidget(left)
        right = W.QWidget()
        rl = W.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.picture = Picture(T("SSDV picture"))
        rl.addWidget(self.picture, 1)
        self.detail = W.QLabel()
        self.detail.setWordWrap(True)
        rl.addWidget(self.detail)
        self.tool_note = W.QLabel()
        self.tool_note.setWordWrap(True)
        self.tool_note.setObjectName("monitorInfo")
        rl.addWidget(self.tool_note)
        keys = W.QHBoxLayout()
        rebuild = W.QPushButton(T("Rebuild JPEG"))
        rebuild.clicked.connect(lambda: self.rebuild(self.current_image()))
        open_f = W.QPushButton(T("Open folder"))
        open_f.clicked.connect(lambda: open_external(self.folder()))
        keys.addStretch(1)
        keys.addWidget(rebuild)
        keys.addWidget(open_f)
        rl.addLayout(keys)
        split.addWidget(right)
        split.setSizes([500, 700])
        lay.addWidget(split, 1)
        self.tick = QtCore.QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self.status)
        self.tick.start()
        self.reset()

    def folder(self):
        return self.win.folder() / "ssdv"

    def attach(self, rx):
        self.rx = rx
        rx.sinks.append(self.feed)

    def reset(self):
        w = self.win
        for k, v in (("ssdv_baud", self.baud.currentData()), ("ssdv_bits", self.bits.currentData()),
                     ("ssdv_stop", self.stop.currentData()), ("ssdv_rev", self.reverse.isChecked())):
            w.save_setting(k, v)
        self.demod = rtty.Rtty(self.baud.currentData(), self.bits.currentData(), self.stop.currentData(),
                               reverse=self.reverse.isChecked())
        tool = ssdv_rx.ssdv_tool()
        self.tool_note.setText(T("JPEG rebuilt by the ssdv decoder: ") + tool if tool else
                               T("The packets are saved (.bin). To rebuild the JPEG the ssdv decoder (Philip Heron, "
                                 "GPL-3.0) is needed: tools/build_ssdv.sh puts it in sdr/ssdv."))
        self.status()

    def feed(self, x):
        if not self.on.isChecked():
            return
        data = self.demod.feed(x)
        if not data:
            return
        for kind, v in self.recv.feed(data):
            if kind == "text":
                self.text.appendPlainText(time.strftime("%H:%M:%S ", time.gmtime()) + v)
            elif kind == "image":
                self.update_item(v)

    def update_item(self, img):
        it = self.items.get(img.key())
        if it is None:
            it = W.QListWidgetItem()
            it.setData(QtCore.Qt.UserRole, img.key())
            self.items[img.key()] = it
            self.list.insertItem(0, it)
            self.list.setCurrentItem(it)
            self.win.sound("lock")
        total = img.total if img.total is not None else "?"
        it.setText(f"{img.call} · ID {img.id} · {len(img.good)}/{total} · {img.width}x{img.height}"
                   + (" · " + T("complete") if img.complete() else ""))
        try:
            ssdv_rx.save_bin(img, self.folder())
        except OSError:
            pass
        # live preview: rebuilt every 3 packets (ssdv fills the missing parts); archived in the gallery once the
        # last packet has arrived (complete or not; with a missing packet "Rebuild JPEG" archives it again)
        ended = img.total is not None
        if ended and not getattr(img, "archived", False):
            self.rebuild(img, archive=True)
            img.archived = True
            self.win.sound("slot")
        elif ssdv_rx.ssdv_tool() and len(img.packets) % 3 == 0:
            self.rebuild(img, archive=False)
        if self.list.currentItem() is it:
            self.show_image(it)

    def current_image(self):
        it = self.list.currentItem()
        if it is None:
            return None
        key = it.data(QtCore.Qt.UserRole)
        return next((im for im in self.recv.images.values() if im.key() == key), None)

    def rebuild(self, img, archive=True):
        if img is None:
            return
        jpg = ssdv_rx.rebuild_jpeg(img, self.folder())
        img.jpeg = jpg or ""
        if jpg and archive:
            q = QtGui.QImage(jpg)
            if not q.isNull():                                   # into the gallery too, with its telemetry
                folder = self.win.folder()
                stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime(img.first))
                png = folder / f"{stamp}_SSDV_{img.key()}.png"
                q.save(str(png))
                info = {"mode": "SSDV", "vis": "-", "start": "", "utc": img.utc, "callsign": img.call,
                        "image_id": img.id, "packets": len(img.good), "total": img.total,
                        "width": img.width, "height": img.height,
                        "lines": img.height, "end": "complete" if img.complete() else "incomplete",
                        "source": (self.rx.src_label if self.rx else "") or "RTTY",
                        "rtty": f"{self.demod.baud:g} baud {self.demod.bits}N{self.demod.stop:g}",
                        "missing": img.missing(), "packets_corrected": len(img.packets) - len(img.good),
                        "image": png.name, "audio": ""}
                png.with_suffix(".json").write_text(json.dumps(info, indent=1), encoding="utf-8")
                self.win.gallery.add(png)
        self.show_image(self.items.get(img.key()))

    def show_image(self, it):
        img = self.current_image() if it is not None else None
        if img is None:
            self.picture.set_qimage(None)
            self.detail.setText("")
            return
        if img.jpeg:
            self.picture.set_qimage(QtGui.QImage(img.jpeg))
        else:
            self.picture.set_qimage(self.packet_map(img))
        miss = img.missing()
        self.detail.setText(f"{img.call} · ID {img.id} · {img.width}x{img.height} · {T('packets')} "
                            f"{len(img.good)}/{img.total if img.total is not None else '?'} · "
                            f"{T('missing')}: {', '.join(map(str, miss[:30])) + (' …' if len(miss) > 30 else '') or '0'}"
                            f" · {T('first')} {img.utc} UTC")

    def packet_map(self, img):
        """Without the JPEG: one square per packet, green received, red missing, grey not yet known."""
        n = max(img.total or 0, (max(img.packets) + 1) if img.packets else 1)
        cols = max(1, int(np.ceil(np.sqrt(n * 4 / 3))))
        rows = int(np.ceil(n / cols))
        q = QtGui.QImage(cols * 12, rows * 12, QtGui.QImage.Format_RGB888)
        q.fill(QtGui.QColor("#05080c"))
        p = QtGui.QPainter(q)
        for i in range(n):
            c = "#32c86e" if i in img.good else "#b4321e" if (img.total is not None or i < max(img.good, default=0)) \
                else "#3c4650"
            p.fillRect((i % cols) * 12 + 1, (i // cols) * 12 + 1, 10, 10, QtGui.QColor(c))
        p.end()
        return q

    def status(self):
        d = self.demod
        tones = f"mark {d.mark:.0f} / space {d.space:.0f} Hz" if d.mark else T("looking for the two tones…")
        self.state.setText(f"RTTY {d.baud:g} baud · {tones} · {T('bytes')} {d.bytes_ok} ({d.bytes_bad} "
                           f"{T('bad stop')}) · SSDV {T('packets')} {self.recv.ok} ok, {self.recv.bad} {T('to correct')}"
                           if self.on.isChecked() else T("off"))


# =================================================================================================== GALLERY ======
class GalleryTab(W.QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.current = None                              # dict of the selected picture (json + paths)
        self.player = AudioPlayer(self)
        self.player.finished.connect(self.stopped)
        lay = W.QHBoxLayout(self)
        self.list = W.QListWidget()
        self.list.setObjectName("sstvGallery")          # v0.38.1: well visible mark box (theme)
        self.list.setViewMode(W.QListView.IconMode)
        self.list.setIconSize(QtCore.QSize(160, 120))
        self.list.setGridSize(QtCore.QSize(178, 178))
        self.list.setTextElideMode(QtCore.Qt.ElideNone)
        self.list.setResizeMode(W.QListView.Adjust)
        self.list.setMovement(W.QListView.Static)
        self.list.setWordWrap(True)
        self.list.setMinimumWidth(380)
        # v0.29.0: many pictures marked at once (check box, or Ctrl / Shift click) for delete and export
        self.list.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.list.currentItemChanged.connect(lambda it, _p: self.select(it))
        self.list.itemDoubleClicked.connect(lambda it: self.play())
        self.list.itemChanged.connect(lambda _it: self.count_marked())
        self.list.itemSelectionChanged.connect(self.count_marked)
        left = W.QVBoxLayout()
        left.addWidget(self.list, 1)
        marks = W.QHBoxLayout()
        all_b = W.QPushButton(T("Mark all"))
        all_b.clicked.connect(lambda: self.mark_all(True))
        none_b = W.QPushButton(T("Mark none"))
        none_b.clicked.connect(lambda: self.mark_all(False))
        self.marked_label = W.QLabel("")
        self.export_button = W.QPushButton(T("Export…"))
        self.export_button.setToolTip(T("Copy the marked pictures (or the selected ones) to a folder you choose, "
                                        "as JPEG or PNG"))
        self.export_button.clicked.connect(self.export)
        self.delete_marked = W.QPushButton(T("Delete marked"))
        self.delete_marked.setToolTip(T("Delete the marked pictures (or the selected ones) with their audio and "
                                        "telemetry"))
        self.delete_marked.clicked.connect(self.delete)
        for w in (all_b, none_b, self.marked_label):
            marks.addWidget(w)
        marks.addStretch(1)
        marks.addWidget(self.export_button)
        marks.addWidget(self.delete_marked)
        left.addLayout(marks)
        lay.addLayout(left, 2)
        right = W.QVBoxLayout()
        self.picture = Picture(T("Choose a picture"))
        right.addWidget(self.picture, 3)
        self.telemetry = W.QLabel()
        self.telemetry.setTextFormat(QtCore.Qt.RichText)
        self.telemetry.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.telemetry.setWordWrap(True)
        right.addWidget(self.telemetry)
        self.scope = AudioScope("#3cc8ff", T("PLAYER"))
        self.scope.setMinimumHeight(150)
        right.addWidget(self.scope, 2)
        keys = W.QHBoxLayout()
        self.play_button = W.QPushButton("▶ " + T("Play"))
        self.play_button.setToolTip(T("Play the recorded audio here, with its spectrum (double click on a picture too)"))
        self.play_button.clicked.connect(self.play)
        stop = W.QPushButton("■ STOP")
        stop.clicked.connect(self.stop)
        self.volume = W.QSlider(QtCore.Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(win.setting("sstv_play_vol", 80)))
        self.volume.setFixedWidth(120)
        self.volume.valueChanged.connect(lambda v: (self.player.set_volume(v / 100), win.save_setting("sstv_play_vol", v)))
        self.time = W.QLabel("")
        ext = W.QPushButton(T("Windows player"))
        ext.setToolTip(T("Open the audio in the default player of the system"))
        ext.clicked.connect(lambda: self.current and self.current.get("audio_path") and
                            open_external(self.current["audio_path"]))
        view = W.QPushButton(T("Picture viewer"))
        view.clicked.connect(lambda: self.current and open_external(self.current["image_path"]))
        redo = W.QPushButton(T("Decode again"))
        redo.setToolTip(T("Send the recorded audio to the RX tab"))
        redo.clicked.connect(lambda: self.current and self.current.get("audio_path") and
                             win.decode_file(self.current["audio_path"]))
        delete = W.QPushButton(T("Delete"))
        delete.clicked.connect(self.delete)
        for w in (self.play_button, stop, self.volume, self.time):
            keys.addWidget(w)
        keys.addStretch(1)
        for w in (ext, view, redo, delete):
            keys.addWidget(w)
        right.addLayout(keys)
        folder_row = W.QHBoxLayout()
        self.folder_label = W.QLabel()
        self.folder_label.setObjectName("monitorInfo")
        open_f = W.QPushButton(T("Open folder"))
        open_f.clicked.connect(lambda: open_external(win.folder()))
        change = W.QPushButton(T("Change folder…"))
        change.clicked.connect(win.change_folder)
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(open_f)
        folder_row.addWidget(change)
        right.addLayout(folder_row)
        lay.addLayout(right, 3)
        self.clock = QtCore.QTimer(self)
        self.clock.setInterval(250)
        self.clock.timeout.connect(self.show_time)

    def load(self):
        self.stop()
        folder = self.win.folder()
        self.folder_label.setText(str(folder))
        self.list.clear()
        try:
            pngs = sorted(folder.glob("*.png"), reverse=True)[:300]
        except OSError:
            pngs = []
        for png in pngs:
            self.add(png, select=False)
        if self.list.count():
            self.list.setCurrentRow(0)

    def add(self, png, select=True):
        png = Path(png)
        info = {}
        js = png.with_suffix(".json")
        if js.exists():
            try:
                info = json.loads(js.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                info = {}
        info["image_path"] = str(png)
        wav = png.with_name(info.get("audio") or png.with_suffix(".wav").name)
        info["audio_path"] = str(wav) if wav.exists() else ""
        label = info.get("mode", "") + "\n" + (info.get("utc", "")[5:16] if info.get("utc") else png.stem[:15])
        label = label.strip()
        it = W.QListWidgetItem(QtGui.QIcon(str(png)), label)
        it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
        it.setCheckState(QtCore.Qt.Unchecked)
        it.setData(QtCore.Qt.UserRole, info)
        it.setToolTip(png.name)
        for k in range(self.list.count()):                      # the same picture again: replace it
            old = self.list.item(k).data(QtCore.Qt.UserRole)
            if old and old.get("image_path") == str(png):
                self.list.takeItem(k)
                break
        if select:
            self.list.insertItem(0, it)
            self.list.setCurrentRow(0)
        else:
            self.list.addItem(it)

    def select(self, it):
        self.stop()
        if it is None:
            self.current = None
            self.picture.set_qimage(None)
            self.telemetry.setText("")
            return
        info = it.data(QtCore.Qt.UserRole)
        self.current = info
        self.picture.set_qimage(QtGui.QImage(info["image_path"]))
        rows = [(T("Mode"), f"{info.get('mode', '?')} (VIS {info.get('vis', '?')})"),
                (T("Started by"), "VIS" if info.get("start") == "VIS" else T("sync pulses (no VIS)") if info.get("start") else ""),
                (T("Received (UTC)"), info.get("utc", "")),
                (T("Callsign (FSK ID)"), info.get("fsk_id", "")),
                (T("Source"), info.get("source", "")),
                (T("Lines"), f"{info.get('lines', '?')}/{info.get('height', '?')} · {info.get('width', '?')} px · "
                             f"{T(info.get('end', ''))}" if info.get("lines") else ""),
                (T("Joined late"), T("yes: no VIS, the lines received are the end of the picture")
                 if info.get("placed") == "bottom" else ""),
                (T("Sound card clock"), f"{info['clock_ppm']:+.0f} ppm" if "clock_ppm" in info else ""),
                ("AFC", f"{info['tone_offset_hz']:+d} Hz" if "tone_offset_hz" in info else ""),
                (T("S/N (sync pulses, 3 kHz)"), f"{info['snr_db']:.0f} dB" if info.get("snr_db") is not None else ""),
                (T("Audio"), f"{Path(info['audio_path']).name} · {info.get('seconds', '?')} s" if info["audio_path"]
                 else T("not recorded")),
                (T("Picture"), Path(info["image_path"]).name)]
        html = "<table cellspacing=2>" + "".join(
            f"<tr><td style='color:#9fb4c2;padding-right:12px'>{k}</td><td><b>{v}</b></td></tr>" for k, v in rows if v) \
            + "</table>"
        self.telemetry.setText(html)
        self.play_button.setEnabled(bool(info["audio_path"]))

    def play(self):
        if not self.current or not self.current.get("audio_path"):
            return
        try:
            x = sstv.read_audio(self.current["audio_path"])
        except Exception as e:
            self.time.setText(str(e))
            return
        self.scope.clear()
        self.player.set_volume(self.volume.value() / 100)
        self.player.play(x, tap=self.scope.feed)
        self.clock.start()

    def show_time(self):
        a, b = self.player.progress()
        self.time.setText(f"{a:.0f} / {b:.0f} s" if b else "")

    def stop(self):
        self.player.stop()
        self.stopped()

    def stopped(self):
        self.clock.stop()
        self.time.setText("")

    # --- marked pictures (v0.29.0) -----------------------------------------------------------------------------------
    def items(self):
        return [self.list.item(k) for k in range(self.list.count())]

    def marked(self):
        """The checked pictures; without any, the selected ones (Ctrl / Shift click); else the current one."""
        out = [it for it in self.items() if it.checkState() == QtCore.Qt.Checked]
        if not out:
            out = self.list.selectedItems()
        if not out and self.list.currentItem() is not None:
            out = [self.list.currentItem()]
        return out

    def mark_all(self, on):
        self.list.blockSignals(True)
        for it in self.items():
            it.setCheckState(QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
        self.list.blockSignals(False)
        self.count_marked()

    def count_marked(self):
        n = sum(1 for it in self.items() if it.checkState() == QtCore.Qt.Checked)
        sel = len(self.list.selectedItems())
        self.marked_label.setText(T("{n} marked").format(n=n) if n else
                                  (T("{n} selected").format(n=sel) if sel > 1 else ""))

    def delete(self):
        items = self.marked()
        if not items:
            return
        infos = [it.data(QtCore.Qt.UserRole) for it in items]
        if len(items) == 1:
            ask = T("Delete this picture, its audio and its telemetry?") + f"\n{Path(infos[0]['image_path']).name}"
        else:
            ask = T("Delete {n} pictures, with their audio and telemetry?").format(n=len(items))
        if W.QMessageBox.question(self, T("Delete"), ask) != W.QMessageBox.Yes:
            return
        self.stop()
        for it, info in zip(items, infos):
            png = Path(info["image_path"])
            raw = png.parent / info["image_raw"] if info.get("image_raw") else None      # v0.57.0
            for p in (png, png.with_suffix(".json"), Path(info["audio_path"]) if info["audio_path"] else None, raw):
                try:
                    if p is not None and p.exists():
                        p.unlink()
                except OSError:
                    pass
            self.list.takeItem(self.list.row(it))
        self.count_marked()

    def export(self):
        items = self.marked()
        if not items:
            return
        dlg = ExportDialog(self, len(items), str(self.win.setting("sstv_export_dir", "") or self.win.folder()),
                           str(self.win.setting("sstv_export_fmt", "JPEG")))
        if dlg.exec_() != W.QDialog.Accepted:
            return
        folder, fmt, with_audio = Path(dlg.folder.text()), dlg.fmt.currentText(), dlg.audio.isChecked()
        self.win.save_setting("sstv_export_dir", str(folder))
        self.win.save_setting("sstv_export_fmt", fmt)
        try:
            names = export_pictures([it.data(QtCore.Qt.UserRole) for it in items], folder, fmt, with_audio)
        except OSError as e:
            W.QMessageBox.warning(self, T("Export…"), str(e))
            return
        box = W.QMessageBox(self)
        box.setWindowTitle(T("Export…"))
        box.setText(T("{n} pictures exported to").format(n=len(names)) + f"\n{folder}")
        open_b = box.addButton(T("Open folder"), W.QMessageBox.AcceptRole)
        box.addButton(W.QMessageBox.Close)
        box.exec_()
        if box.clickedButton() is open_b:
            open_external(folder)


def export_pictures(infos, folder, fmt="JPEG", with_audio=False, quality=92):
    """Copies the pictures to folder as JPEG or PNG (name = archive name); with_audio also the WAV and the JSON.
    Returns the names written. An existing file is never overwritten (_2, _3 ...)."""
    import shutil
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ext = ".jpg" if fmt.upper().startswith("J") else ".png"
    out = []
    for info in infos:
        src = Path(info["image_path"])
        base, k = folder / src.stem, 2
        while base.with_suffix(ext).exists():
            base, k = folder / f"{src.stem}_{k}", k + 1
        img = QtGui.QImage(str(src))
        if img.isNull():
            continue
        if ext == ".jpg":
            ok = img.convertToFormat(QtGui.QImage.Format_RGB888).save(str(base.with_suffix(ext)), "JPG", quality)
        else:
            ok = img.save(str(base.with_suffix(ext)), "PNG")
        if not ok:
            raise OSError(T("cannot write") + f" {base.with_suffix(ext)}")
        out.append(base.with_suffix(ext).name)
        if with_audio:
            for extra in ([info["audio_path"]] if info.get("audio_path") else []) + [str(src.with_suffix(".json"))]:
                p = Path(extra)
                if p.exists():
                    shutil.copy2(p, base.with_suffix(p.suffix))
    return out


class ExportDialog(W.QDialog):
    """Folder (remembered), JPEG / PNG, also audio + telemetry."""

    def __init__(self, parent, n, folder, fmt):
        super().__init__(parent)
        self.setWindowTitle(T("Export…"))
        lay = W.QFormLayout(self)
        lay.addRow(W.QLabel(T("{n} pictures").format(n=n)))
        row = W.QHBoxLayout()
        self.folder = W.QLineEdit(folder)
        self.folder.setMinimumWidth(380)
        pick = W.QPushButton(T("Choose…"))
        pick.clicked.connect(self.choose)
        row.addWidget(self.folder, 1)
        row.addWidget(pick)
        lay.addRow(T("Folder"), row)
        self.fmt = W.QComboBox()
        self.fmt.addItems(["JPEG", "PNG"])
        self.fmt.setCurrentIndex(max(0, self.fmt.findText(fmt)))
        lay.addRow(T("Format"), self.fmt)
        self.audio = W.QCheckBox(T("Also the audio (WAV) and the telemetry (JSON)"))
        lay.addRow("", self.audio)
        keys = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        keys.accepted.connect(self.accept)
        keys.rejected.connect(self.reject)
        lay.addRow(keys)

    def choose(self):
        d = W.QFileDialog.getExistingDirectory(self, T("Folder"), self.folder.text(), W.QFileDialog.DontUseNativeDialog)
        if d:
            self.folder.setText(d)


# ======================================================================================================== TX ======
class TxTab(W.QWidget):
    ocr_done = QtCore.pyqtSignal(str, list)               # v0.56.0: picture path, callsigns found

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.source_image = None                        # QImage loaded by the user (None = test card)
        self.audio = None
        self.player = AudioPlayer(self)
        self.player.finished.connect(self.stopped)
        self.sender = None                              # PlutoSender while the Pluto transmits
        self.fed = 0                                    # samples of the TX audio shown in the scope (Pluto)
        lay = W.QVBoxLayout(self)
        top = W.QHBoxLayout()
        form = W.QFormLayout()
        load = W.QPushButton(T("Load picture…"))
        load.clicked.connect(self.load_picture)
        card = W.QPushButton(T("Test card"))
        card.clicked.connect(lambda: (setattr(self, "source_image", None), self.compose()))
        pics = W.QHBoxLayout()
        pics.addWidget(load)
        pics.addWidget(card)
        form.addRow(T("Picture"), pics)
        self.fmt = W.QComboBox()
        self.fmt.addItem("SSTV", "sstv")
        for b in (300, 600):
            self.fmt.addItem(f"SSDV · RTTY {b} baud 8N2", b)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(win.setting("sstvtx_fmt", "sstv"))))
        self.fmt.setToolTip(T("SSDV: the picture as a JPEG in packets (as the balloons), sent in RTTY; the receiver "
                              "rebuilds it even with missing packets"))
        form.addRow(T("Format"), self.fmt)
        self.ssdv_row = W.QWidget()
        sr_ = W.QHBoxLayout(self.ssdv_row)
        sr_.setContentsMargins(0, 0, 0, 0)
        self.ssdv_size = W.QComboBox()
        for wh in ((320, 240), (640, 480)):
            self.ssdv_size.addItem(f"{wh[0]}x{wh[1]}", wh)
        self.ssdv_size.setCurrentIndex(int(win.setting("sstvtx_ssdv_size", 0)))
        self.ssdv_id = W.QSpinBox()
        self.ssdv_id.setRange(0, 255)
        self.ssdv_id.setPrefix("ID ")
        self.ssdv_id.setValue(int(win.setting("sstvtx_ssdv_id", 0)))
        self.ssdv_id.setToolTip(T("Image ID of the packets: it goes up by one after every transmission"))
        self.ssdv_q = W.QSpinBox()
        self.ssdv_q.setRange(0, 7)
        self.ssdv_q.setPrefix("Q ")
        self.ssdv_q.setValue(int(win.setting("sstvtx_ssdv_q", 4)))
        self.ssdv_q.setToolTip(T("SSDV quality 0-7: higher = better picture, more packets, longer"))
        for wdg in (self.ssdv_size, self.ssdv_id, self.ssdv_q):
            sr_.addWidget(wdg)
        form.addRow("SSDV", self.ssdv_row)
        self.mode = W.QComboBox()
        for m in sstv.MODES:
            self.mode.addItem(f"{m.name}  ·  {m.width}x{m.height}  ·  {m.seconds:.0f} s", m.name)
        i = self.mode.findData(win.setting("sstvtx_mode", "Robot 36"))
        self.mode.setCurrentIndex(max(0, i))
        form.addRow(T("Mode"), self.mode)
        self.text1 = W.QLineEdit(str(win.setting("sstvtx_text1", "") or win.setting("qrz", "")).upper())
        self.text2 = W.QLineEdit(str(win.setting("sstvtx_text2", "QO-100 SSTV")))
        form.addRow(T("Text 1"), self.text1)
        form.addRow(T("Text 2"), self.text2)
        self.fsk_id = W.QCheckBox(T("My callsign in tones after the picture (FSK ID)"))      # v0.71.0
        self.fsk_id.setToolTip(T("As MMSSTV and QSSTV: about 2 s more; their programs show who sent the picture"))
        self.fsk_id.setChecked(str(win.setting("sstvtx_fskid", "true")).lower() == "true")
        self.fsk_id.toggled.connect(lambda on: (win.save_setting("sstvtx_fskid", on), self.compose()))
        form.addRow(self.fsk_id)
        self.where = W.QComboBox()
        self.where.addItem(T("top"), "top")
        self.where.addItem(T("bottom"), "bottom")
        self.where.setCurrentIndex(max(0, self.where.findData(win.setting("sstvtx_where", "top"))))
        form.addRow(T("Texts at"), self.where)
        self.build_qso(form)                             # v0.56.0: SSTV QSO assistant + QR gallery
        self.duration = big(W.QLabel(""), 1.1)
        form.addRow(T("Duration"), self.duration)
        self.device = W.QComboBox()
        for dev in AudioPlayer.devices():
            self.device.addItem(dev.deviceName(), dev)
        last = win.setting("sstvtx_device", "")
        if last and self.device.findText(last) >= 0:
            self.device.setCurrentIndex(self.device.findText(last))
        self.output = W.QComboBox()
        self.output.addItem(T("Sound card (to a radio)"), "audio")
        self.output.addItem(T("ADALM-Pluto SSB · FM (uplink)"), "pluto")
        self.output.addItem(T("PLUTO+ SSB · FM (uplink)"), "plutoplus")
        self.output.addItem(T("HackRF One SSB · FM (uplink)"), "hackrf")
        self.output.addItem(T("IQ file of the Pluto (test, no RF)"), "file")
        self.output.setCurrentIndex(max(0, self.output.findData(win.setting("sstvtx_output", "audio"))))
        form.addRow(T("Output"), self.output)
        form.addRow(T("Audio output"), self.device)
        self.pluto_row = W.QWidget()
        pr = W.QHBoxLayout(self.pluto_row)
        pr.setContentsMargins(0, 0, 0, 0)
        self.up = W.QDoubleSpinBox()
        self.up.setDecimals(6)
        self.up.setRange(70.0, 6000.0)
        self.up.setSingleStep(0.0001)
        self.up.setSuffix(" MHz")
        self.up.setValue(float(win.setting("sstvtx_up", 2400.37)))
        self.up.setToolTip(T("Uplink dial frequency (suppressed carrier). QO-100 NB: 2400.000-2400.500 MHz"))
        self.side = W.QComboBox()
        self.side.addItems(["USB", "LSB", "FM", "FM wide"])            # v0.57.0: FM too (±2.5 / ±5 kHz)
        self.side.setToolTip(T("USB / LSB = SSB (QO-100, HF, 2 m SSB). FM = ±2.5 kHz (12.5 kHz channel), FM wide = "
                               "±5 kHz (25 kHz channel, ISS style)"))
        self.side.setCurrentText(str(win.setting("sstvtx_side", "USB")))
        self.att = W.QDoubleSpinBox()
        self.att.setRange(-89.75, 0.0)
        self.att.setSingleStep(1.0)
        self.att.setSuffix(" dB")
        self.att.setValue(float(win.setting("sstvtx_att", win.setting("pluto_tx_gain", -20.0))))
        self.att.setToolTip(T("Pluto TX attenuation (0 = maximum power)"))
        self.up_preset = W.QComboBox()
        for key, label, *_ in sdr_audio.TX_PRESETS:
            self.up_preset.addItem(T(label), key)
        self.up_preset.setToolTip(T("Uplink presets (the Pluto transmits directly on 70-6000 MHz)"))
        self.up_preset.activated.connect(lambda _i: self.apply_up_preset())
        self.up.valueChanged.connect(lambda _v: self.sync_up_preset())
        self.side.currentIndexChanged.connect(lambda _i: self.sync_up_preset())
        self.sync_up_preset()
        for wdg in (self.up_preset, self.up, self.side, self.att):
            pr.addWidget(wdg)
        self.sdr_label = W.QLabel(T("Pluto"))
        form.addRow(self.sdr_label, self.pluto_row)
        self.output.currentIndexChanged.connect(lambda _i: self.show_output())
        self.volume = W.QSlider(QtCore.Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(win.setting("sstvtx_vol", 70)))
        self.volume.valueChanged.connect(lambda v: (self.player.set_volume(v / 100), win.save_setting("sstvtx_vol", v)))
        form.addRow(T("Volume"), self.volume)
        keys = W.QHBoxLayout()
        self.play_button = W.QPushButton("▶ " + T("PLAY TX AUDIO"))
        self.play_button.setObjectName("txPlay")
        self.play_button.setStyleSheet("QPushButton#txPlay { background:#b4321e; color:white; font-weight:bold; }")
        self.play_button.clicked.connect(self.play)
        stop = W.QPushButton("■ STOP")
        stop.clicked.connect(self.stop)
        save = W.QPushButton(T("Save audio…"))
        save.clicked.connect(self.save)
        keys.addWidget(self.play_button)
        keys.addWidget(stop)
        keys.addWidget(save)
        form.addRow(keys)
        note = W.QLabel(T("Sound card: if it is connected to a transmitter, PLAY puts it on the air. ADALM-Pluto / HackRF: "
                          "PLAY transmits on the uplink at once (no confirmation). IQ file: nothing goes on the air."))
        note.setWordWrap(True)
        note.setObjectName("monitorInfo")
        form.addRow(note)
        self.time = W.QLabel("")
        self.time.setStyleSheet("font-size:18px; font-weight:bold; color:#ff5a4c")
        form.addRow(self.time)
        box = W.QWidget()
        box.setLayout(form)
        box.setMaximumWidth(520)
        boxs = W.QScrollArea()                          # v0.56.0: the TX controls scroll in the main window
        boxs.setWidget(box)
        boxs.setWidgetResizable(True)
        boxs.setFrameShape(W.QFrame.NoFrame)
        boxs.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        boxs.setMaximumWidth(540)
        boxs.setMinimumWidth(min(540, box.sizeHint().width() + 18))
        boxs.setMinimumHeight(220)
        top.addWidget(boxs)
        self.picture = Picture()
        top.addWidget(self.picture, 1)
        topw = W.QWidget()                              # v0.49.0: picture | TX list + TX AUTO | scopes
        topw.setLayout(top)
        import sstv_playlist
        self.playlist = sstv_playlist.PlaylistBox(self)
        self.playlist.chosen.connect(self.show_listed)
        vsplit = W.QSplitter(QtCore.Qt.Vertical)
        vsplit.addWidget(topw)
        vsplit.addWidget(self.playlist)
        self.scope = AudioScope("#ff3426", "TX")
        self.scope.setMinimumHeight(110)
        self.rx_scope = AudioScope("#32ff6e", "RX")
        self.rx_scope.setToolTip(T("RX (audio of the RX tab: SDR, sound card or file)"))
        self.rx_scope.setMinimumHeight(110)
        self.rx_scope.clear(T("Start the RX tab (for example the SDR on your downlink) to see here what comes back"))
        scopes = W.QSplitter(QtCore.Qt.Horizontal)
        scopes.addWidget(self.scope)
        scopes.addWidget(self.rx_scope)
        vsplit.addWidget(scopes)
        vsplit.setStretchFactor(0, 4)
        vsplit.setStretchFactor(1, 0)
        vsplit.setStretchFactor(2, 2)
        vsplit.setSizes([560, 170, 220])
        lay.addWidget(vsplit, 1)
        for w in (self.mode, self.where, self.fmt, self.ssdv_size):
            w.currentIndexChanged.connect(lambda _i: self.compose())
        self.ssdv_q.valueChanged.connect(lambda _v: self.compose())
        self.ssdv_id.valueChanged.connect(lambda v: (self.win.save_setting("sstvtx_ssdv_id", v), self.drop_track()))
        for w in (self.text1, self.text2):
            w.textChanged.connect(lambda _t: self.compose())
        self.clock = QtCore.QTimer(self)
        self.clock.setInterval(250)
        self.clock.timeout.connect(self.show_time)
        self.compose()
        self.show_output()

    def sync_up_preset(self):
        key = "custom"
        for k, _l, f, side in sdr_audio.TX_PRESETS:
            if f is not None and abs(f - self.up.value()) < 1e-6 and side == self.side.currentText():
                key = k
        self.up_preset.setCurrentIndex(max(0, self.up_preset.findData(key)))

    def apply_up_preset(self):
        p = {k: (f, side) for k, _l, f, side in sdr_audio.TX_PRESETS}[self.up_preset.currentData()]
        if p[0] is not None:
            self.up.setValue(p[0])
            self.side.setCurrentText(p[1])

    def show_output(self):
        out = self.output.currentData()
        prev = getattr(self, "_att_kind", None)
        kind = out if out in ("hackrf", "plutoplus") else "pluto"
        if prev != kind:                                 # level: Pluto attenuation or HackRF TX VGA, kept apart
            if prev is not None:
                self.win.save_setting(ATT_KEYS[prev], self.att.value())
            self._att_kind = kind
            if kind == "hackrf":
                self.att.setRange(-47.0, 0.0)
                self.att.setValue(float(self.win.setting("sstvtx_hk_level", self.win.setting("hackrf_tx_gain", -20.0))))
                self.att.setToolTip(T("HackRF level below the maximum (TX VGA 0..47 dB); RF amp in the Settings"))
                self.up.setRange(1.0, 6000.0)
            else:
                self.att.setRange(-89.75, 0.0)
                self.att.setValue(float(self.win.setting("sstvtx_plus_att", self.win.setting("plutoplus_tx_gain", -40.0))
                                        if kind == "plutoplus" else
                                        self.win.setting("sstvtx_att", self.win.setting("pluto_tx_gain", -20.0))))
                self.att.setToolTip(T("Pluto TX attenuation (0 = maximum power)"))
                self.up.setRange(70.0, 6000.0)
        self.sdr_label.setText({"hackrf": "HackRF", "plutoplus": "PLUTO+"}.get(kind, T("Pluto")))
        self.win.save_setting("sstvtx_output", out)
        self.pluto_row.setVisible(out != "audio")
        self.device.setEnabled(out == "audio")
        self.volume.setEnabled(out == "audio")
        self.play_button.setText(self.idle_text())

    def idle_text(self):
        out = self.output.currentData()
        return "▶ " + (T("PLAY TX AUDIO") if out == "audio" else T("TX PLUTO") if out == "pluto" else "TX PLUTO+" if out == "plutoplus" else
                       T("TX HACKRF") if out == "hackrf" else T("WRITE IQ FILE"))

    def current_mode(self):
        return sstv.BY_NAME[self.mode.currentData()]

    # --- v0.49.0: TX list and TX AUTO ---------------------------------------------------------------------------
    def on_air(self):
        return self.player.playing() or (self.sender is not None and self.sender.running)

    def show_listed(self, path):
        if self.on_air():
            return
        img = QtGui.QImage(path)
        if not img.isNull():
            self.source_image = img
            self.compose()

    def send_picture(self, path):
        """TX AUTO: this picture with the mode, texts and output of the tab."""
        img = QtGui.QImage(path)
        if img.isNull():
            self.time.setText(T("picture not readable") + f": {Path(path).name}")
            return
        self.source_image = img
        self.compose()
        self._auto_send = True
        try:
            self.play()
        finally:
            self._auto_send = False

    def load_picture(self):
        path = W.QFileDialog.getOpenFileName(self, T("Picture"), str(self.win.setting("sstvtx_dir", "")),
                                             T("Pictures") + " (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
                                             options=W.QFileDialog.DontUseNativeDialog)[0]
        if path:
            img = QtGui.QImage(path)
            if not img.isNull():
                self.win.save_setting("sstvtx_dir", str(Path(path).parent))
                self.source_image = img
                self.compose()

    def test_card(self, w, h):
        img = QtGui.QImage(w, h, QtGui.QImage.Format_RGB888)
        p = QtGui.QPainter(img)
        g = QtGui.QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QtGui.QColor("#1e46aa"))
        g.setColorAt(1, QtGui.QColor("#05080c"))
        p.fillRect(img.rect(), g)
        bars = ["#ffffff", "#ffff00", "#00ffff", "#00ff00", "#ff00ff", "#ff0000", "#0000ff", "#000000"]
        bw = w / len(bars)
        for i, c in enumerate(bars):
            p.fillRect(QtCore.QRectF(i * bw, h * .66, bw + 1, h * .1), QtGui.QColor(c))
        logo = QtGui.QImage(str(Path(__file__).with_name("pd4pdx_logo.png")))
        if not logo.isNull():
            lg = logo.scaled(int(w * .8), int(h * .35), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
            p.drawImage((w - lg.width()) // 2, int(h * .27), lg)
        p.end()
        return img

    # --- what goes out: SSTV or SSDV in RTTY --------------------------------------------------------------------
    def is_ssdv(self):
        return self.fmt.currentData() != "sstv"

    def target_size(self):
        if self.is_ssdv():
            return self.ssdv_size.currentData()
        m = self.current_mode()
        return m.width, m.height

    def tx_name(self):
        return f"SSDV {self.fmt.currentData()} baud" if self.is_ssdv() else self.current_mode().name

    def callsign(self):
        for t in (self.text1.text(), str(self.win.setting("qrz", ""))):
            c = "".join(ch for ch in t.split()[0].upper() if ch.isalnum())[:6] if t.split() else ""
            if c:
                return c
        return "PD4PDX"

    def drop_track(self):
        self.track = self.audio = None
        self.packets = b""

    def make_track(self):
        """Tone frequency per sample of the whole transmission (cached until the picture or the settings change)."""
        if getattr(self, "track", None) is None:
            if self.is_ssdv():
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    jpg = os.path.join(tmp, "tx.jpg")
                    self.image.save(jpg, "JPG", 85)
                    self.packets = ssdv_rx.encode_jpeg(jpg, self.callsign(), self.ssdv_id.value(), self.ssdv_q.value())
                self.track = rtty.freq_track(self.packets, self.fmt.currentData(), 8, 2.0, SSDV_MARK, SSDV_SPACE)
            else:
                self.track = np.concatenate([sstv.freq_track(from_qimage(self.image), self.current_mode()),
                                             self.id_track()])
        return self.track

    def id_track(self):
        """v0.71.0: tones of my callsign after the picture (nothing without a callsign in the Settings)."""
        import sstv_fskid
        on = self.fsk_id.isChecked() and not self.is_ssdv()
        return sstv_fskid.freq_track(self.win.setting("qrz", "") if on else "")

    def tx_seconds(self):
        return len(self.make_track()) / FS

    def progress_text(self, seconds):
        """v0.26.0: what is on the air now: line of the SSTV picture or SSDV packet."""
        f = self.fraction(seconds)
        if self.is_ssdv():
            n = max(1, len(getattr(self, "packets", b"")) // 256)
            return f"{T('packet')} {min(n, int(f * n) + 1)} / {n}"
        h = self.target_size()[1]
        return f"{T('line')} {min(h, int(f * h) + (1 if f < 1 else 0))} / {h}"

    def fraction(self, seconds):
        if self.is_ssdv():
            return max(0.0, min(1.0, seconds / max(1e-3, self.tx_seconds())))
        return sweep_fraction(self.current_mode(), seconds)

    def compose(self):
        """Picture of the mode size: the loaded picture cut to fill, texts with an outline."""
        m = self.current_mode()
        w, h = self.target_size()
        out = QtGui.QImage(w, h, QtGui.QImage.Format_RGB888)
        out.fill(QtGui.QColor("black"))
        p = QtGui.QPainter(out)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        src = self.source_image if self.source_image is not None else self.test_card(w, h)
        s = src.scaled(w, h, QtCore.Qt.KeepAspectRatioByExpanding, QtCore.Qt.SmoothTransformation)
        p.drawImage(QtCore.QPoint(0, 0), s, QtCore.QRect((s.width() - w) // 2, (s.height() - h) // 2, w, h))
        qso = self.qso_lines()
        lines = [t for t in (qso if qso else (self.text1.text().strip(), self.text2.text().strip())) if t]
        thumb = self.qso_thumb_rect(w, h)
        room = (thumb.left() - w * .06) if thumb is not None else w * .92
        size = h * .11
        y = h * .03 if self.where.currentData() == "top" or qso else h - size * 1.25 * len(lines) - h * .03
        for k, t in enumerate(lines):
            f = QtGui.QFont("Segoe UI")
            f.setPixelSize(int(size if k == 0 else size * .7))
            f.setBold(True)
            while f.pixelSize() > 8 and QtGui.QFontMetricsF(f).horizontalAdvance(t) > room:
                f.setPixelSize(f.pixelSize() - 1)          # v0.56.0: the call beside the thumbnail must fit
            path = QtGui.QPainterPath()
            path.addText(w * .04, y + f.pixelSize(), f, t)
            p.strokePath(path, QtGui.QPen(QtGui.QColor("black"), max(2, h / 90)))
            p.fillPath(path, QtGui.QColor("#ffff40" if k == 0 else "white"))
            y += f.pixelSize() * 1.25
        self.paint_qso_extras(p, w, h, thumb)
        p.end()
        self.image = out
        self.picture.set_qimage(out)
        self.drop_track()                                        # made again at PLAY / save
        ssdv = self.is_ssdv()
        self.mode.setEnabled(not ssdv)
        self.ssdv_row.setVisible(ssdv)
        if ssdv:
            try:
                self.make_track()
                self.duration.setText(f"{self.tx_seconds():.0f} s  (SSDV · {len(self.packets) // 256} "
                                      f"{T('packets')} · {self.callsign()})")
            except (IOError, OSError) as e:
                self.duration.setText(str(e))
        else:
            n = len(self.id_track())                             # v0.71.0
            self.duration.setText(f"{m.seconds + n / FS:.0f} s  ({m.name}" + (" + ID)" if n else ")"))
        w_ = self.win
        w_.save_setting("sstvtx_fmt", self.fmt.currentData())
        w_.save_setting("sstvtx_ssdv_size", self.ssdv_size.currentIndex())
        w_.save_setting("sstvtx_ssdv_q", self.ssdv_q.value())
        w_.save_setting("sstvtx_mode", m.name)
        w_.save_setting("sstvtx_text1", self.text1.text())
        w_.save_setting("sstvtx_text2", self.text2.text())
        w_.save_setting("sstvtx_where", self.where.currentData())
        self.preview_spectrum()

    # ---------------------------------------------------------------- v0.56.0: SSTV QSO assistant + QR gallery
    def build_qso(self, form):
        import sstv_qso as SQ
        self.SQ = SQ
        self.qso_step = "free"
        self.his_thumb = None                            # QImage of his last picture
        self.his_png = ""
        box = W.QGroupBox(T("SSTV QSO"))
        g = W.QGridLayout(box)
        g.setContentsMargins(6, 4, 6, 4)
        self.qso_keys = {}
        keys = W.QHBoxLayout()
        for st in SQ.STEPS:
            b = W.QToolButton()
            b.setText(T(SQ.STEP_LABELS[st]))
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setObjectName("modeKey")
            b.setMinimumWidth(70)
            b.clicked.connect(lambda _c=False, s=st: self.set_qso_step(s))
            keys.addWidget(b)
            self.qso_keys[st] = b
        self.qso_keys["free"].setChecked(True)
        self.qso_keys["free"].setToolTip(T("Your own Text 1 and Text 2"))
        self.qso_keys["cq"].setToolTip(T("CQ DE <your call> + your locator"))
        self.qso_keys["reply"].setToolTip(T("<his call> DE <your call> + UR RSV + his picture beside his call"))
        self.qso_keys["final"].setToolTip(T("<his call> DE <your call> + TNX QSO 73"))
        g.addLayout(keys, 0, 0, 1, 4)
        self.his_call = W.QComboBox()
        self.his_call.setEditable(True)
        self.his_call.setInsertPolicy(W.QComboBox.NoInsert)
        self.his_call.setMinimumWidth(120)
        self.his_call.lineEdit().setPlaceholderText(T("his call"))
        self.his_call.editTextChanged.connect(lambda _t: self.compose() if self.qso_step in ("reply", "final")
                                              else None)
        self.rsv = W.QLineEdit(str(self.win.setting("sstv_qso_rsv", SQ.DEFAULT_RSV)))
        self.rsv.setMaximumWidth(56)
        self.rsv.setToolTip(T("RSV report: readability 1-5, signal 1-9, video 1-5"))
        self.rsv.textChanged.connect(lambda t: (self.win.save_setting("sstv_qso_rsv", t), self.compose()))
        read = W.QPushButton(T("Read the call"))
        read.setToolTip(T("Read the callsign from the last received picture (or the one chosen in the GALLERY) "
                          "with the OCR of Windows"))
        read.clicked.connect(lambda: self.read_his_call(self.pick_his_picture()))
        g.addWidget(W.QLabel(T("Correspondent")), 1, 0)
        g.addWidget(self.his_call, 1, 1)
        g.addWidget(read, 1, 2)
        g.addWidget(self.rsv, 1, 3)
        self.use_thumb = W.QCheckBox(T("his picture beside his call"))
        self.use_thumb.setChecked(str(self.win.setting("sstv_qso_thumb", "true")).lower() == "true")
        self.use_thumb.toggled.connect(lambda on: (self.win.save_setting("sstv_qso_thumb", on), self.compose()))
        self.auto_qso = W.QCheckBox(T("propose the REPLY at every picture received"))
        self.auto_qso.setToolTip(T("Only the TX picture is prepared: nothing is transmitted until you press PLAY / PTT"))
        self.auto_qso.setChecked(str(self.win.setting("sstv_qso_auto", "true")).lower() == "true")
        self.auto_qso.toggled.connect(lambda on: self.win.save_setting("sstv_qso_auto", on))
        g.addWidget(self.use_thumb, 2, 0, 1, 2)
        g.addWidget(self.auto_qso, 2, 2, 1, 2)
        self.qso_note = W.QLabel("")
        self.qso_note.setWordWrap(True)
        self.qso_note.setStyleSheet("color:#9fb4c2")
        g.addWidget(self.qso_note, 3, 0, 1, 4)
        form.addRow(box)
        # QR gallery
        qbox = W.QGroupBox(T("QR codes on the picture"))
        q = W.QGridLayout(qbox)
        q.setContentsMargins(6, 4, 6, 4)
        self.qr = SQ.QrGallery()
        self.qr_list = W.QListWidget()
        self.qr_list.setViewMode(W.QListView.IconMode)
        self.qr_list.setIconSize(QtCore.QSize(56, 56))
        self.qr_list.setGridSize(QtCore.QSize(96, 92))
        self.qr_list.setMovement(W.QListView.Static)
        self.qr_list.setResizeMode(W.QListView.Adjust)
        self.qr_list.setWordWrap(True)
        self.qr_list.setFixedHeight(104)
        self.qr_list.setObjectName("sstvGallery")
        self.qr_list.itemChanged.connect(lambda _it: self.qr_changed())
        self.qr_list.itemDoubleClicked.connect(self.rename_qr)
        imp = W.QPushButton(T("Import QR…"))
        imp.clicked.connect(self.import_qr)
        rem = W.QPushButton(T("Remove"))
        rem.clicked.connect(self.remove_qr)
        self.qr_where = W.QComboBox()
        for k, label in (("br", T("bottom right")), ("bl", T("bottom left")), ("tr", T("top right"))):
            self.qr_where.addItem(label, k)
        self.qr_where.setCurrentIndex(max(0, self.qr_where.findData(self.win.setting("sstv_qr_where", "br"))))
        self.qr_where.currentIndexChanged.connect(lambda _i: (self.win.save_setting("sstv_qr_where",
                                                                                    self.qr_where.currentData()),
                                                              self.compose()))
        self.qr_size = W.QSpinBox()
        self.qr_size.setRange(15, 60)
        self.qr_size.setSuffix(" %")
        self.qr_size.setValue(int(self.win.setting("sstv_qr_size", 34)))
        self.qr_size.setToolTip(T("Size of each QR code, % of the picture height (Robot 36 is 240 lines: "
                                  "under ~30 % a dense QR is hard to read after the reception)"))
        self.qr_size.valueChanged.connect(lambda v: (self.win.save_setting("sstv_qr_size", v), self.compose()))
        q.addWidget(self.qr_list, 0, 0, 1, 4)
        q.addWidget(imp, 1, 0)
        q.addWidget(rem, 1, 1)
        q.addWidget(self.qr_where, 1, 2)
        q.addWidget(self.qr_size, 1, 3)
        form.addRow(qbox)
        self.fill_qr()
        self.ocr_done.connect(self.ocr_result)

    def my_call(self):
        return str(self.win.setting("qrz", "") or "N0CALL").upper()

    def my_loc(self):
        return str(self.win.setting("locator", "") or "").upper()

    def qso_lines(self):
        if getattr(self, "qso_step", "free") == "free":
            return None
        return self.SQ.qso_texts(self.qso_step, self.my_call(), self.my_loc(), self.his_call.currentText().strip(),
                                 self.rsv.text().strip())

    def set_qso_step(self, step):
        self.qso_step = step
        self.qso_keys[step].setChecked(True)
        self.text1.setEnabled(step == "free")
        self.text2.setEnabled(step == "free")
        self.compose()

    def qso_thumb_rect(self, w, h):
        if getattr(self, "qso_step", "free") not in ("reply", "final") or self.his_thumb is None \
                or not self.use_thumb.isChecked() or self.his_thumb.isNull():
            return None
        tw = w * .36
        th = tw * self.his_thumb.height() / max(1, self.his_thumb.width())
        th = min(th, h * .45)
        tw = th * self.his_thumb.width() / max(1, self.his_thumb.height())
        return QtCore.QRectF(w - tw - w * .03, h * .03, tw, th)

    def paint_qso_extras(self, p, w, h, thumb):
        if thumb is not None:
            p.drawImage(thumb, self.his_thumb)
            p.setPen(QtGui.QPen(QtGui.QColor("#ffff40"), max(2, h / 120)))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(thumb)
        qrs = [self.qr.path(k) for k in self.checked_qr()]
        if not qrs:
            return
        side = h * self.qr_size.value() / 100
        pad = side * .08
        where = self.qr_where.currentData()
        for i, path in enumerate(qrs):
            img = QtGui.QImage(str(path))
            if img.isNull():
                continue
            k = i * (side + pad * 3)
            x = w - w * .03 - side - k if where in ("br", "tr") else w * .03 + k
            y = h * .03 if where == "tr" else h - h * .03 - side
            if where == "tr" and thumb is not None:
                y = thumb.bottom() + h * .03
            r = QtCore.QRectF(x, y, side, side)
            p.fillRect(r.adjusted(-pad, -pad, pad, pad), QtGui.QColor("white"))   # quiet zone
            p.drawImage(r, img.scaled(int(side) * 2, int(side) * 2, QtCore.Qt.KeepAspectRatio,
                                      QtCore.Qt.FastTransformation))

    def pick_his_picture(self):
        g = getattr(self.win, "gallery", None)
        cur = getattr(g, "current", None) if g is not None else None
        if self.win.tabs.currentWidget() is g and cur and cur.get("image_path"):
            return cur["image_path"]
        return self.his_png or (cur.get("image_path") if cur else "")

    def qso_received(self, png):
        """A picture received (RX tab): his thumbnail, OCR of his call, and the REPLY proposed if wanted."""
        png = str(png)
        img = QtGui.QImage(png)
        if img.isNull():
            return
        self.his_png, self.his_thumb = png, img
        self.read_his_call(png, auto=self.auto_qso.isChecked())

    def read_his_call(self, png, auto=False):
        if not png:
            self.qso_note.setText(T("No received picture yet"))
            return
        img = QtGui.QImage(str(png))
        if img.isNull():
            return
        self.his_png, self.his_thumb = str(png), img
        self.qso_note.setText(T("Reading the call…"))
        big_png = self.SQ.temp_png()                      # SSTV pictures are small: 3x for the OCR
        img.scaled(img.width() * 3, img.height() * 3, QtCore.Qt.KeepAspectRatio,
                   QtCore.Qt.SmoothTransformation).save(big_png)
        own = self.my_call()
        self._ocr_auto = auto

        def work():
            try:
                calls = self.SQ.callsigns(self.SQ.ocr_lines(big_png), own)
            finally:
                try:
                    os.remove(big_png)
                except OSError:
                    pass
            self.ocr_done.emit(str(png), calls)
        threading.Thread(target=work, daemon=True).start()

    def id_received(self, png, call):
        """v0.71.0: the call sent in tones after the picture: sure, so it goes before what the OCR reads."""
        if call == self.my_call():
            return
        self.id_call = (png, call)
        if png and png == self.his_png and self.qso_note.text() != T("Reading the call…"):
            self.ocr_result(png, [self.his_call.itemText(i) for i in range(self.his_call.count())])

    def ocr_result(self, png, calls):
        if png != self.his_png:
            return
        tagged = getattr(self, "id_call", ("", ""))
        if png and tagged[0] == png:
            calls = [tagged[1]] + [c for c in calls if c != tagged[1]]
        self.his_call.blockSignals(True)
        cur = self.his_call.currentText()
        self.his_call.clear()
        for c in calls:
            self.his_call.addItem(c)
        self.his_call.setEditText(calls[0] if calls else cur)
        self.his_call.blockSignals(False)
        self.qso_note.setText((T("Calls read in the picture: ") + ", ".join(calls)) if calls else
                              T("No call read in the picture: write it by hand"))
        if self._ocr_auto and calls:
            self.set_qso_step("reply")
        else:
            self.compose()

    def fill_qr(self):
        checked = set(json.loads(str(self.win.setting("sstv_qr_checked", "[]")) or "[]"))
        self.qr_list.blockSignals(True)
        self.qr_list.clear()
        for key, name in self.qr.list():
            it = W.QListWidgetItem(QtGui.QIcon(str(self.qr.path(key))), name)
            it.setData(QtCore.Qt.UserRole, key)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if key in checked else QtCore.Qt.Unchecked)
            it.setToolTip(name + "\n" + T("tick = on the picture · double click = rename"))
            self.qr_list.addItem(it)
        self.qr_list.blockSignals(False)

    def checked_qr(self):
        out = []
        for i in range(self.qr_list.count()):
            it = self.qr_list.item(i)
            if it.checkState() == QtCore.Qt.Checked:
                out.append(it.data(QtCore.Qt.UserRole))
        return out

    def qr_changed(self):
        self.win.save_setting("sstv_qr_checked", json.dumps(self.checked_qr()))
        self.compose()

    def import_qr(self):
        path, _f = W.QFileDialog.getOpenFileName(self, T("QR code picture"), "",
                                                 T("Pictures") + " (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if not path:
            return
        name, ok = W.QInputDialog.getText(self, T("QR code"), T("Name (what the QR code opens):"),
                                          text=Path(path).stem)
        if not ok:
            return
        try:
            self.qr.add(path, name)
        except (OSError, ValueError) as e:
            W.QMessageBox.warning(self, T("QR code"), str(e))
            return
        self.fill_qr()

    def rename_qr(self, it):
        key = it.data(QtCore.Qt.UserRole)
        name, ok = W.QInputDialog.getText(self, T("QR code"), T("Name (what the QR code opens):"), text=it.text())
        if ok and name.strip():
            self.qr.rename(key, name)
            self.fill_qr()

    def remove_qr(self):
        it = self.qr_list.currentItem()
        if it is None:
            return
        self.qr.remove(it.data(QtCore.Qt.UserRole))
        self.fill_qr()
        self.qr_changed()

    def make_audio(self):
        if self.audio is None:
            self.audio = (0.7 * np.sin(np.cumsum(2 * np.pi * self.make_track() / FS, dtype=np.float64))).astype(np.float32)
        return self.audio

    def preview_spectrum(self):
        """At rest: the spectrum of the first 8 s of what would go out (no sound)."""
        if self.player.playing():
            return
        try:
            a = self.make_audio()[:FS * 8] if self.is_ssdv() else \
                sstv.encode(from_qimage(self.image), self.current_mode(), max_seconds=8)
        except (IOError, OSError):
            return
        self.scope.clear()
        self.scope.feed(a)
        self.scope.message = ""

    def play(self):
        if self.player.playing() or (self.sender is not None and self.sender.running):
            return
        if self.output.currentData() != "audio":
            self.play_pluto()
            return
        try:
            x = self.make_audio()
        except (IOError, OSError) as e:
            self.time.setText(str(e))
            return
        self.win.save_setting("sstvtx_device", self.device.currentText())
        if not self.relays_ready():                        # v0.51.0: external relay ON + pre-delay
            return
        self.scope.clear()
        self.player.set_volume(self.volume.value() / 100)
        self.player.play(x, device=self.device.currentData(), tap=self.scope.feed)
        self.bump_id = self.is_ssdv()
        self.play_button.setText("● " + T("ON AIR (audio)"))
        self.picture.sweep = 0.0
        self.picture.update()
        self.clock.setInterval(40)
        self.clock.start()
        self.win.sound("tx_on")

    def relays_ready(self):
        """v0.73.0: False = STATION CONTROL could not switch the station: nothing goes on the air."""
        import station_ctl
        try:
            ptt_relay.before_tx()
            return True
        except station_ctl.StationError as e:
            self.sender = None
            if getattr(self, "playlist", None) is not None:
                self.playlist.stop_auto()
            self.time.setText(f"STATION CONTROL: {e}")
            return False

    def play_pluto(self):
        out = self.output.currentData()
        if tx_board.refused(out, "SSTV / SSDV"):           # v0.77.0: ESP32 as TX tile
            if getattr(self, "playlist", None) is not None:
                self.playlist.stop_auto()
            return
        w = self.win
        for k, v in (("sstvtx_up", self.up.value()), ("sstvtx_side", self.side.currentText()),
                     (ATT_KEYS.get(out, "sstvtx_att"), self.att.value())):
            w.save_setting(k, v)
        try:
            track = self.make_track()
        except (IOError, OSError) as e:
            self.time.setText(str(e))
            return
        name = self.tx_name()
        if out in SDR_OUT:
            # v0.41.0 (the user): PLAY = on the air at once, no confirmation
            uri = "hackrf" if out == "hackrf" else str(w.setting("pluto_uri", sdr_tx.pluto.DEFAULT_URI))
        elif getattr(self, "_auto_send", False):        # TX AUTO to the IQ file: no question, one file each
            path = str(w.folder() / time.strftime(f"TX_AUTO_{name.replace(' ', '')}_%Y%m%d_%H%M%S.cf32"))
            uri = "file:" + path
        else:
            path = W.QFileDialog.getSaveFileName(self, T("IQ file"), str(w.folder() / f"TX_{name.replace(' ', '')}"
                                                 f"_{sdr_tx.RATE / 1e6:g}MSps.cf32"), "IQ complex64 (*.cf32)",
                                                 options=W.QFileDialog.DontUseNativeDialog)[0]
            if not path:
                return
            uri = "file:" + path
        tones = sdr_tx.make_tones(track, FS, self.side.currentText())
        if out in SDR_OUT and getattr(w, "takeover", None) is not None:
            w.takeover("SSTV TX", out)                  # v0.29.0: the main window stops receiving first
        if out == "hackrf":
            import hackrf
            self.sender = hackrf.HackrfSender(tones, self.up.value(), self.att.value(),
                                              str(w.setting("hackrf_amp", "false")).lower() == "true", uri,
                                              log=lambda *_: None)
        else:
            self.sender = sdr_tx.plus_sender(tones, self.up.value(), self.att.value(), w.store, log=lambda *_: None) \
                if out == "plutoplus" else \
                sdr_tx.PlutoSender(tones, self.up.value(), self.att.value(), uri, log=lambda *_: None)
        if out != "file" and not self.relays_ready():      # v0.51.0
            return
        self.sender.start()
        self.bump_id = self.is_ssdv()
        self.audio_now = self.make_audio()
        self.fed = 0
        self.scope.clear()
        self.play_button.setText("● " + (T("ON AIR (Pluto)") if out == "pluto" else T("ON AIR (PLUTO+)") if out == "plutoplus" else T("ON AIR (HackRF)")
                                         if out == "hackrf" else T("writing IQ…")))
        self.picture.sweep = 0.0
        self.picture.update()
        self.clock.setInterval(40)
        self.clock.start()
        if out in SDR_OUT:
            w.sound("tx_on")

    def show_time(self):
        if self.sender is not None:
            s = self.sender
            a, b = s.sent_s, s.tones.seconds()
            n = int(min(a, b) * FS)
            if n > self.fed:
                self.scope.feed(self.audio_now[self.fed:n])
                self.fed = n
            if not s.running:
                err = s.error
                self.sender = None
                self.stopped()
                dev = {"hackrf": "HackRF", "plutoplus": "PLUTO+"}.get(self.output.currentData(), "Pluto")
                self.time.setText(f"{dev}: {err}" if err else T("transmission ended"))
                if self.output.currentData() in SDR_OUT:
                    self.win.sound("tx_off")
                return
            self.time.setText(f"{a:.0f} / {b:.0f} s · " + self.progress_text(a))
            self.picture.sweep = self.fraction(a)
            self.picture.update()
            return
        a, b = self.player.progress()
        self.time.setText(f"{a:.0f} / {b:.0f} s · " + self.progress_text(a) if b else "")
        if b:
            self.picture.sweep = self.fraction(a)
            self.picture.update()

    def stop(self):
        if getattr(self, "playlist", None) is not None:   # v0.49.0: STOP (or the PTT) ends the TX AUTO too
            self.playlist.stop_auto()
        was = self.player.playing() or (self.sender is not None and self.sender.running)
        if self.sender is not None:
            self.sender.stop()
            self.sender = None
        self.player.stop()
        self.stopped()
        if was:
            self.win.sound("tx_off")

    def stopped(self):
        self.clock.stop()
        self.time.setText("")
        self.play_button.setText(self.idle_text())
        if getattr(self, "bump_id", False):              # SSDV: next transmission = next image ID
            self.bump_id = False
            self.ssdv_id.setValue((self.ssdv_id.value() + 1) % 256)
        self.picture.sweep = None                        # back to the picture at 100 %
        self.picture.update()

    def save(self):
        path = W.QFileDialog.getSaveFileName(self, T("Save audio…"),
                                             str(self.win.folder() / f"TX_{self.tx_name().replace(' ', '')}.wav"),
                                             "WAV (*.wav);;FLAC (*.flac);;MP3 (*.mp3)",
                                             options=W.QFileDialog.DontUseNativeDialog)[0]
        if not path:
            return
        x = self.make_audio()
        if path.lower().endswith(".wav"):
            sstv.write_wav(path, x)
        else:                                                    # through ffmpeg
            import subprocess
            tmp = str(Path(path).with_suffix(".tmp.wav"))
            sstv.write_wav(tmp, x)
            flags = {"creationflags": 0x08000000} if hasattr(subprocess, "STARTUPINFO") else {}
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", tmp, path], **flags)
            os.remove(tmp)
        self.time.setText(T("saved") + f": {Path(path).name}")


# ==================================================================================================== window ======
class SstvWindow(W.QWidget):
    def __init__(self, store=None, sounds=None, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.setWindowTitle("Pd4Pdx Desktop · SSTV")
        self.store = store
        self.sounds = sounds
        self.rf_host = None             # v0.29.0: ModulePanel of the main window (RF spectrum shown there)
        self.takeover = None            # v0.29.0: main window callback (owner, kind) before an SDR TX
        lay = W.QVBoxLayout(self)
        self.tabs = W.QTabWidget()
        self.rx = RxTab(self)
        self.tx = TxTab(self)
        self.gallery = GalleryTab(self)
        self.ssdv = SsdvTab(self)
        self.ssdv.attach(self.rx)
        self.rx.sinks.append(self.tx.rx_scope.feed)
        self.tabs.addTab(self.rx, "RX SSTV")
        self.tabs.addTab(self.ssdv, "RX SSDV / RTTY")
        self.tabs.addTab(self.tx, "TX SSTV / SSDV")
        self.tabs.addTab(self.gallery, T("GALLERY"))
        self.tabs.setCurrentIndex(int(self.setting("sstv_tab", 0)))
        self.tabs.currentChanged.connect(lambda i: self.save_setting("sstv_tab", i))
        # v0.56.0: only the tab shown sizes the window (the TX tab, hidden, kept the RX page 800 px tall in the main
        # window: with the bars above, the window went past the bottom of a 1440 screen)
        self.tabs.currentChanged.connect(self.size_tabs)
        self.size_tabs(self.tabs.currentIndex())
        lay.addWidget(self.tabs)
        self.rx.saved.connect(lambda js: self.gallery.add(Path(js).with_suffix(".png")))
        self.rx.identified.connect(lambda js, call: js and self.gallery.add(Path(js).with_suffix(".png")))   # v0.71.0
        self.rx.identified.connect(lambda js, call: self.tx.id_received(str(Path(js).with_suffix(".png")) if js else "", call))
        self.rx.saved.connect(lambda js: self.tx.qso_received(Path(js).with_suffix(".png")))   # v0.56.0: QSO
        self.gallery.load()

    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def size_tabs(self, index):
        for i in range(self.tabs.count()):
            pol = W.QSizePolicy.Preferred if i == index else W.QSizePolicy.Ignored
            self.tabs.widget(i).setSizePolicy(pol, pol)
        self.tabs.updateGeometry()

    def save_setting(self, key, value):
        if self.store is not None:
            self.store.setValue(key, value)

    def sound(self, event):
        if self.sounds is not None:
            try:
                self.sounds.play(event)
            except Exception:
                pass

    def folder(self):
        return Path(self.setting("sstv_dir", "") or default_dir())

    def change_folder(self):
        d = W.QFileDialog.getExistingDirectory(self, T("Folder of the SSTV pictures"), str(self.folder()),
                                               W.QFileDialog.DontUseNativeDialog)
        if d:
            self.save_setting("sstv_dir", d)
            self.gallery.load()

    def decode_file(self, path):
        self.tabs.setCurrentWidget(self.rx)
        self.rx.start(path)

    def closeEvent(self, e):
        self.rx.stop(quiet=True)
        self.tx.stop()
        self.gallery.stop()
        super().closeEvent(e)


def main():
    app = W.QApplication(sys.argv)
    try:
        import theme
        app.setStyle("Fusion")
        app.setPalette(theme.palette("pd4pdx"))
        app.setStyleSheet(theme.stylesheet("pd4pdx"))
    except Exception:
        pass
    store = QtCore.QSettings(os.environ["SSTV_INI"], QtCore.QSettings.IniFormat) if os.environ.get("SSTV_INI") else \
        QtCore.QSettings("SP8ESA", "ESP32-DATV")
    w = SstvWindow(store)
    w.resize(1400, 860)
    w.show()
    if len(sys.argv) > 1:
        w.decode_file(sys.argv[1])
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
