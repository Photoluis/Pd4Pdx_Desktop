"""v0.44.0: spoken alerts in English for the chosen satellite (position, in view or not, AOS, max elevation, LOS).

Speech: the voices of the operating system, offline. Windows = System.Speech (SAPI) through PowerShell, one WAV per
phrase kept in a cache; Linux = espeak-ng. Four voices: male 1/2 and female 1/2; when the PC has only one voice of a
kind, the second version is the same voice with a different pitch. The phrases come from Announcer (no Qt, tested
alone) and are played one after the other by Speaker (QSoundEffect, its own volume).
"""
import hashlib
import os
import queue
import shutil
import subprocess
import sys
import threading
import wave

import numpy as np

VOICES = {                         # key: (label, preferred names, fallback names, pitch of the fallback)
    "m1": ("Male 1", ["Microsoft David", "Microsoft David Desktop"], [], 1.0),
    "m2": ("Male 2", ["Microsoft Mark", "Microsoft George", "Microsoft Guy", "Microsoft Ryan", "Microsoft James",
                      "Microsoft Sean", "Microsoft Ravi"],
           ["Microsoft David Desktop", "Microsoft David"], 0.88),
    "f1": ("Female 1", ["Microsoft Zira", "Microsoft Zira Desktop"], [], 1.0),
    "f2": ("Female 2", ["Microsoft Hazel Desktop", "Microsoft Hazel", "Microsoft Susan", "Microsoft Linda",
                        "Microsoft Heera", "Microsoft Catherine", "Microsoft Aria", "Microsoft Jenny",
                        "Microsoft Libby", "Microsoft Sonia", "Microsoft Heather"],
           ["Microsoft Zira", "Microsoft Zira Desktop"], 1.1),
}
# v0.57.0: the English voices of Windows ("Speech" language features). en-US gives David, Zira, Mark;
# en-GB gives Hazel, George, Susan = the second female voice.
VOICE_PACKS = ["en-US", "en-GB"]
TTS_PS1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tts_windows.ps1")
ESPEAK = {"m1": ("en-us+m3", 1.0), "m2": ("en-gb+m1", 1.0), "f1": ("en-us+f2", 1.0), "f2": ("en-gb+f4", 1.0)}
EVERY = [0, 60, 120, 300]
# v0.57.0: Windows PowerShell 5.1 (on every Windows 10/11) with tts_windows.ps1: WinRT sees all the voices of
# Windows (David, Zira, Mark, Hazel...). Before, PowerShell 7 was needed for Mark and a new PC without it had
# only the voices of its own language (an Italian Windows 11: Elsa only).
PS = "powershell"


def cache_dir():
    d = os.environ.get("PD4PDX_VOICE_DIR")
    if not d:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
        d = os.path.join(base, "Pd4Pdx_Desktop", "voice_cache")
    os.makedirs(d, exist_ok=True)
    return d


_installed = None
_voices = None          # v0.57.0: [(engine, name, language, gender)]


def parse_voice_list(text):
    out = []
    for line in str(text).splitlines():
        p = line.strip().split("|")
        if len(p) >= 4 and p[0] in ("winrt", "sapi") and p[1]:
            out.append((p[0], p[1].strip(), p[2].strip(), p[3].strip()))
    return out


def voice_table(refresh=False):
    """[(engine, name, language, gender)] of Windows (WinRT first, then SAPI), [] elsewhere or on error."""
    global _voices, _installed
    if _voices is not None and not refresh:
        return _voices
    _voices = []
    _installed = None
    if sys.platform == "win32":
        try:
            out = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", TTS_PS1,
                                  "list"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=30, creationflags=0x08000000).stdout
            _voices = parse_voice_list(out)
        except (OSError, subprocess.SubprocessError):
            pass
    return _voices


def installed_voices():
    """Names of the voices (Windows: WinRT first, then SAPI), [] elsewhere or on error."""
    global _installed
    if _installed is not None:
        return _installed
    table = voice_table()                 # first: it resets _installed when it reads the list again
    names = []
    for _e, n, _l, _g in table:
        if n not in names:
            names.append(n)
    _installed = names
    return names


def engine_of(name):
    for e, n, _l, _g in voice_table():
        if n == name:
            return e
    return "sapi"


def voice_status(names=None):
    """v0.57.0: {key: (label, voice, pitch, own)} + list of missing English packs. own = the slot has its own voice
    (not the fallback with another pitch). Missing = en-US without David/Zira/Mark, en-GB without a second female."""
    names = installed_voices() if names is None else names
    slots = {}
    for key, (label, pref, _fall, _p) in VOICES.items():
        name, pitch = pick_voice(key, names)
        slots[key] = (label, name, pitch, any(n in names for n in pref))
    langs = {l for _e, _n, l, _g in voice_table()} if names is None else set()
    us = any(x in n for n in names for x in ("David", "Zira", "Mark"))
    missing = []
    if not us and "en-US" not in langs:
        missing.append("en-US")
    if not slots["f2"][3]:
        missing.append("en-GB")
    return slots, missing


def install_voices_script():
    """tools/install_voices.ps1 of the program (checks, then adds the missing Windows voices as administrator)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, "..", "tools", "install_voices.ps1"), os.path.join(here, "install_voices.ps1")):
        if os.path.exists(p):
            return os.path.normpath(p)
    return ""


def install_voices():
    """Opens the voice installer in its own console (it asks for the administrator only if voices are missing)."""
    script = install_voices_script()
    if not script or sys.platform != "win32":
        return False
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script],
                     creationflags=0x00000010)          # CREATE_NEW_CONSOLE: the user sees what happens
    return True


def pick_voice(key, names=None):
    """(voice name or '', pitch) for a key: the preferred voice, else the fallback with its pitch, else any."""
    names = installed_voices() if names is None else names
    _label, pref, fall, pitch = VOICES.get(key, VOICES["m1"])
    for n in pref:
        if n in names:
            return n, 1.0
    for n in fall:
        if n in names:
            return n, pitch
    english = [n for n in names if any(x in n for x in ("David", "Zira", "Mark", "Hazel", "George", "Susan"))]
    return (english or names or [""])[0], pitch


def shift_pitch(x, factor):
    """Higher (factor > 1) or lower voice by resampling (the speed follows: a little faster or slower)."""
    if abs(factor - 1.0) < 1e-3 or len(x) < 2:
        return x
    n = int(len(x) / factor)
    return np.interp(np.arange(n) * factor, np.arange(len(x)), x).astype(np.float32)


def read_wav(path):
    with wave.open(path, "rb") as w:
        fs, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768 if sw == 2 else \
        (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    return x, fs


def write_wav(path, x, fs):
    y = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fs)
        w.writeframes(y.tobytes())


def synthesize(text, key, path):
    """The phrase in a WAV file (22.05 kHz mono). Raises on failure."""
    tmp = path + ".raw.wav"
    if sys.platform == "win32":
        name, pitch = pick_voice(key)
        env = dict(os.environ, PDX_VOICE=name, PDX_OUT=tmp, PDX_TEXT=text, PDX_ENGINE=engine_of(name))
        subprocess.run([PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", TTS_PS1, "say"],
                       env=env, capture_output=True, timeout=30, creationflags=0x08000000, check=True)
        if not os.path.exists(tmp) and env["PDX_ENGINE"] == "winrt":      # WinRT refused: SAPI with any voice
            env["PDX_ENGINE"] = "sapi"
            subprocess.run([PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", TTS_PS1,
                            "say"], env=env, capture_output=True, timeout=30, creationflags=0x08000000, check=True)
    else:
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if not exe:
            raise RuntimeError("no speech: install espeak-ng")
        v, pitch = ESPEAK.get(key, ESPEAK["m1"])
        subprocess.run([exe, "-v", v, "-s", "160", "-w", tmp, text], capture_output=True, timeout=30, check=True)
    x, fs = read_wav(tmp)
    os.remove(tmp)
    x = shift_pitch(x, pitch)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    if peak > 0:
        x = x * (0.9 / peak)
    lead = np.zeros(int(fs * 0.08), np.float32)
    write_wav(path, np.concatenate([lead, x, lead]), fs)
    return path


def wav_for(text, key):
    h = hashlib.sha1(f"{key}|{pick_voice(key)}|{text}".encode("utf-8")).hexdigest()[:16]   # new voice = new file
    path = os.path.join(cache_dir(), f"{key}_{h}.wav")
    if not os.path.exists(path):
        synthesize(text, key, path)
    return path


# --- what to say ----------------------------------------------------------------------------------------------
def spoken(name):
    return (name or "").replace("-", " ").replace("_", " ")


def hhmm(t):
    return f"{t:%H} {t:%M} UTC"


def span(seconds):
    m = int(round(seconds / 60))
    if m < 1:
        return "less than one minute"
    if m < 60:
        return "one minute" if m == 1 else f"{m} minutes"
    h, m = divmod(m, 60)
    hs = "one hour" if h == 1 else f"{h} hours"
    return hs if m == 0 else f"{hs} {m} minutes"


class Announcer:
    """Phrases for the chosen satellite. passes = [(aos, tca, max_el, los, az_aos, az_los)] (UTC datetimes)."""

    def __init__(self):
        self.name = None
        self.done = set()
        self.last_pos = 0.0

    def select(self, name, st, passes, now):
        self.name, self.done, self.last_pos = name, set(), now.timestamp()
        n = spoken(name)
        if st is None:
            return f"{n}. No orbital elements."
        if abs(st.get("rate_kms", 1)) < 0.05 and st.get("alt_km", 0) > 30000:
            return (f"{n}. Geostationary. Azimuth {st['az']:.0f} degrees, elevation {st['el']:.0f} degrees."
                    if st["el"] > 0 else f"{n}. Geostationary, below the horizon.")
        cur = self.current(passes, now)
        if st["el"] > 0:
            msg = f"{n}. In view. Azimuth {st['az']:.0f} degrees, elevation {st['el']:.0f} degrees."
            if cur:
                msg += f" Loss of signal in {span((cur[3] - now).total_seconds())}."
            return msg
        if not cur:
            return f"{n}. Below the horizon. No pass in the next hours."
        wait = (cur[0] - now).total_seconds()
        when = f"in {span(wait)}, at {hhmm(cur[0])}" if wait < 6 * 3600 else f"at {hhmm(cur[0])}"
        return f"{n}. Below the horizon. Next pass {when}, maximum elevation {cur[2]:.0f} degrees."

    @staticmethod
    def current(passes, now):
        return next((p for p in passes or [] if p[3] > now), None)

    def step(self, st, passes, now, every_s=0):
        """Phrases due now (each one only once per pass)."""
        if self.name is None or st is None:
            return []
        out, n = [], spoken(self.name)
        cur = self.current(passes, now)
        if cur:
            aos, tca, mx, los, az0, _az1 = cur
            key = aos.isoformat()
            to_aos, to_los = (aos - now).total_seconds(), (los - now).total_seconds()

            def once(tag, cond, text):
                if cond and (key, tag) not in self.done:
                    self.done.add((key, tag))
                    out.append(text)
                    return True
                return False
            if to_aos > 0:
                once("aos5", 60 < to_aos <= 300, f"{n}. Acquisition of signal in {span(to_aos)}, from azimuth "
                                                 f"{az0:.0f}. Maximum elevation {mx:.0f} degrees.")
                once("aos1", 10 < to_aos <= 60, f"{n}. One minute to acquisition of signal.")
                once("aos10", 0 < to_aos <= 10, "Ten seconds.")
            else:
                if once("aos", -20 <= to_aos <= 0, f"Acquisition of signal. {n} is above the horizon, azimuth "
                                                   f"{st['az']:.0f}."):
                    self.last_pos = now.timestamp()
                self.done.add((key, "aos5"))
                self.done.add((key, "aos1"))
                self.done.add((key, "aos10"))
                if once("max", 0 <= (now - tca).total_seconds() <= 20, f"Maximum elevation, {mx:.0f} degrees, "
                                                                        f"azimuth {st['az']:.0f}."):
                    self.last_pos = now.timestamp()
                once("los1", 10 < to_los <= 60, "One minute to loss of signal.")
                if every_s and st["el"] > 0 and to_los > 60 and now.timestamp() - self.last_pos >= every_s:
                    self.last_pos = now.timestamp()
                    out.append(f"Azimuth {st['az']:.0f}, elevation {st['el']:.0f}.")
        for p in passes or []:                     # LOS of a pass that just ended
            key = p[0].isoformat()
            if 0 <= (now - p[3]).total_seconds() <= 30 and (key, "los") not in self.done:
                self.done.add((key, "los"))
                nxt = next((q for q in passes if q[0] > p[3]), None)
                out.append("Loss of signal." + (f" Next pass at {hhmm(nxt[0])}." if nxt else ""))
        return out


class Speaker:
    """Plays the phrases one after the other, never two at once; synthesis in a thread."""

    def __init__(self, play=None):
        self.q = queue.Queue()
        self.key, self.volume, self.on = "m1", 0.8, True
        self.play = play                            # play(path, volume) -> seconds; tests replace it
        if play is None and (os.environ.get("PD4PDX_NO_VOICE") or os.environ.get("QT_QPA_PLATFORM") == "offscreen"):
            self.play = play = lambda path, vol: 0.0     # tests and screenshots off screen: never a sound
        self.effect = None
        self.error = ""
        if play is None:
            self.bridge()                           # created in the GUI thread
        threading.Thread(target=self.run, daemon=True).start()

    def say(self, text):
        if self.on and text:
            while self.q.qsize() > 3:               # never a long backlog: the newest phrases count
                try:
                    self.q.get_nowait()
                except queue.Empty:
                    break
            self.q.put((text, self.key, self.volume))

    def run(self):
        while True:
            text, key, vol = self.q.get()
            if os.environ.get("PD4PDX_NO_VOICE"):
                continue
            try:
                path = wav_for(text, key)
            except Exception as e:                  # no voice on this PC: a note, never a crash
                self.error = str(e)
                continue
            try:
                secs = (self.play or self.qt_play)(path, vol)
            except Exception as e:
                self.error = str(e)
                secs = 0
            threading.Event().wait(max(0.0, secs) + 0.3)

    def qt_play(self, path, vol):
        from qt import QtCore
        x, fs = read_wav(path)
        QtCore.QMetaObject.invokeMethod(self.bridge(), "play", QtCore.Qt.QueuedConnection,
                                        QtCore.Q_ARG(str, path), QtCore.Q_ARG(float, float(vol)))
        return len(x) / fs

    _bridge = None

    def bridge(self):
        if Speaker._bridge is None:
            from qt import QtCore, QtMultimedia

            class Bridge(QtCore.QObject):
                @QtCore.pyqtSlot(str, float)
                def play(self, path, vol):
                    self.e = QtMultimedia.QSoundEffect(self)
                    self.e.setSource(QtCore.QUrl.fromLocalFile(path))
                    self.e.setVolume(vol)
                    self.e.play()
            Speaker._bridge = Bridge()
        return Speaker._bridge

