"""System sounds of Pd4Pdx (same tones as the Pd4Pdx EXP GUI, SYSTEM / SUONI, v0076 + v0115).

Tones synthesised once into small WAV files (22050 Hz mono, soft attack, exponential tail) and played with
QSoundEffect. Events and their default sounds as on the Pd4Pdx: key = TIC, page/menu = SOFFIO, slot change = DING,
lock (signal received) = TRE TONI, lock lost = BASSO; TX on / off = DOPPIO / BASSO.
"""
import math
import os
import struct
import tempfile

from qt import QtCore

NAMES = ("NONE", "DING", "DOUBLE", "THREE TONES", "BELL", "ALARM", "WHOOSH", "LOW", "TIC", "FLIPT")
# n notes, frequencies, duration per note, decay, gap (Pd4Pdx snd_make)
DEFS = {
    1: (1, (880,), .25, 12., 0.),
    2: (2, (660, 990), .18, 14., .04),
    3: (3, (523.3, 659.3, 784.0), .16, 10., .02),
    4: (1, (1175,), .9, 4., 0.),
    5: (3, (1000, 1000, 1000), .12, 2., .08),
    6: (1, (440,), .09, 30., 0.),
    7: (2, (330, 220), .2, 9., .03),
    8: (1, (1900,), .035, 70., 0.),
    9: (1, (1100,), .07, 35., 0.),
}
EVENTS = {           # key: (label, default sound)
    "key": ("Key", 8),
    "page": ("Page / menu", 6),
    "slot": ("Slot change", 1),
    "lock": ("RX lock", 3),
    "unlock": ("RX lock lost", 7),
    "tx_on": ("TX on", 2),
    "tx_off": ("TX off", 7),
    "rot_alarm": ("Rotator alarm", 5),        # v0.53.0: STALLED / BLOCKED / SLOW (3 beeps as the Pi)
}
RATE = 22050


def synth(t, volume=6):
    """16-bit mono samples of sound t at volume 0..10 (Pd4Pdx: amplitude 2600 * volume)."""
    if t not in DEFS:
        return b""
    n, freqs, dur, decay, gap = DEFS[t]
    out = bytearray()
    for k in range(n):
        f = freqs[k]
        for i in range(int(RATE * dur)):
            tt = i / RATE
            a = (1 - math.exp(-tt * 400)) * math.exp(-tt * decay)
            if t == 9:                                    # FLIPT: glide 1100 -> 2600 Hz in 70 ms
                x = math.sin(2 * math.pi * (f * tt + .5 * (1500 / dur) * tt * tt))
            else:
                x = math.sin(2 * math.pi * f * tt)
            if t == 4:                                    # BELL: inharmonic partial
                x = .7 * x + .3 * math.sin(2 * math.pi * f * 2.76 * tt)
            out += struct.pack("<h", max(-32767, min(32767, int(x * a * 2600 * volume))))
        out += b"\0\0" * int(RATE * gap)
    return bytes(out)


def wav_bytes(samples):
    return (b"RIFF" + struct.pack("<I", 36 + len(samples)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16) + b"data" + struct.pack("<I", len(samples)) + samples)


class Sounds(QtCore.QObject):
    """play(event): the sound chosen for the event (QSettings: snd_on, snd_vol, snd_<event>)."""

    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.store = store if store not in (None, False) else None
        self.dir = os.path.join(tempfile.gettempdir(), "pd4pdx_desktop_sounds")
        os.makedirs(self.dir, exist_ok=True)
        self.effects = {}

    def value(self, key, default):
        if self.store is None:
            return default
        try:
            return int(self.store.value(key, default))
        except (TypeError, ValueError):
            return default

    def enabled(self):
        return self.value("snd_on", 1) != 0

    def sound_of(self, event):
        return self.value("snd_" + event, EVENTS[event][1])

    def play_sound(self, t):
        from qt import QtMultimedia
        vol = self.value("snd_vol", 6)
        if t not in DEFS or vol <= 0:
            return
        key = (t, vol)
        eff = self.effects.get(key)
        if eff is None:
            path = os.path.join(self.dir, f"snd_{t}_{vol}.wav")
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(wav_bytes(synth(t, vol)))
            eff = QtMultimedia.QSoundEffect(self)
            eff.setSource(QtCore.QUrl.fromLocalFile(path))
            self.effects[key] = eff
        try:                                                     # v0.51.0: the sounds card (Settings > Sounds)
            import qt_audio
            dev = qt_audio.output_for("sounds").dev
            if eff.audioDevice().id() != dev.id():
                eff.setAudioDevice(dev)
        except Exception:
            pass
        eff.play()

    def play(self, event):
        if self.enabled() and event in EVENTS:
            self.play_sound(self.sound_of(event))


class KeySound(QtCore.QObject):
    """Application event filter: TIC on every click of a button (as the Pd4Pdx keys)."""

    def __init__(self, sounds, parent=None):
        super().__init__(parent)
        self.sounds = sounds

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.MouseButtonPress and event.button() == QtCore.Qt.LeftButton:
            from qt import QtWidgets
            if isinstance(obj, QtWidgets.QAbstractButton) and obj.isEnabled():
                self.sounds.play("key")
        return False
