"""CW with the LMX2595 (USBDAALBFER): Morse text keyed by switching output A on and off (R44 OUTA_PD, no PLL
relock). Timing in a thread with absolute deadlines (PARIS: dot = 1.2 / WPM s). The output is always left OFF at
the end, on stop() and on any error."""
import threading
import time

MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
    "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....",
    "7": "--...", "8": "---..", "9": "----.", "/": "-..-.", "?": "..--..", ".": ".-.-.-", ",": "--..--",
    "=": "-...-", "+": ".-.-.", "-": "-....-",
}
PROSIGNS = {"<AR>": ".-.-.", "<SK>": "...-.-", "<BT>": "-...-", "<KN>": "-.--."}


def elements(text):
    """[(on, units), ...] for a text: dot 1, dash 3, gap 1 inside a letter, 3 between letters, 7 between words.
    Prosigns as <AR>; unknown characters are skipped."""
    out = []
    t = text.upper()
    i = 0
    words = []
    word = []
    while i < len(t):
        if t[i] == "<" and ">" in t[i:]:
            j = t.index(">", i) + 1
            code = PROSIGNS.get(t[i:j])
            if code:
                word.append(code)
            i = j
            continue
        if t[i].isspace():
            if word:
                words.append(word)
                word = []
        elif t[i] in MORSE:
            word.append(MORSE[t[i]])
        i += 1
    if word:
        words.append(word)
    for wi, w in enumerate(words):
        if wi:
            out.append((False, 7))
        for li, code in enumerate(w):
            if li:
                out.append((False, 3))
            for ei, e in enumerate(code):
                if ei:
                    out.append((False, 1))
                out.append((True, 1 if e == "." else 3))
    return out


def char_schedule(text, wpm):
    """v0.26.0: [(start_s, end_s, i0, i1, code)] for every sent character of `text` (i0:i1 = its place in the
    text, prosigns included), in the same order and timing as elements(); for the live view of what is sent."""
    unit = 1.2 / wpm
    t = text.upper()
    words, word, i = [], [], 0
    while i < len(t):
        if t[i] == "<" and ">" in t[i:]:
            j = t.index(">", i) + 1
            code = PROSIGNS.get(t[i:j])
            if code:
                word.append((i, j, code))
            i = j
            continue
        if t[i].isspace():
            if word:
                words.append(word)
                word = []
        elif t[i] in MORSE:
            word.append((i, i + 1, MORSE[t[i]]))
        i += 1
    if word:
        words.append(word)
    out, now = [], 0.0
    for wi, w in enumerate(words):
        if wi:
            now += 7 * unit
        for li, (i0, i1, code) in enumerate(w):
            if li:
                now += 3 * unit
            units = sum(1 if e == "." else 3 for e in code) + (len(code) - 1)
            out.append((now, now + units * unit, i0, i1, code))
            now += units * unit
    return out


def duration_s(text, wpm):
    return sum(u for _on, u in elements(text)) * 1.2 / wpm


class CwKeyer:
    """Keys an Usbdaalbfer (or anything with set_output(bool)) in a thread. repeat_s > 0: send again after that pause
    (beacon). on_done(error) is called at the end from the thread."""

    def __init__(self, dev, text, wpm=20, repeat_s=0.0, on_done=None, clock=time.monotonic, sleep=time.sleep):
        if not 5 <= wpm <= 40:
            raise ValueError("CW 5..40 WPM")
        self.els = elements(text)
        if not self.els:
            raise ValueError("CW: empty text")
        self.dev, self.wpm, self.repeat_s, self.on_done = dev, wpm, float(repeat_s), on_done
        self.clock, self.sleep = clock, sleep
        self.stop_ev = threading.Event()
        self.error = ""
        self.keyed = False
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _wait_until(self, t):
        while not self.stop_ev.is_set():
            left = t - self.clock()
            if left <= 0:
                return True
            self.stop_ev.wait(min(left, 0.02)) if left > 0.003 else self.sleep(left)
        return False

    def _key(self, on):
        self.dev.set_output(on)
        self.keyed = on

    def _run(self):
        unit = 1.2 / self.wpm
        try:
            while not self.stop_ev.is_set():
                t = self.clock()
                for on, units in self.els:
                    if on != self.keyed:
                        self._key(on)
                    t += units * unit
                    if not self._wait_until(t):
                        break
                if self.keyed:
                    self._key(False)
                if self.repeat_s <= 0 or not self._wait_until(self.clock() + self.repeat_s):
                    break
        except Exception as e:
            self.error = str(e) or type(e).__name__
        finally:
            try:
                self.dev.set_output(False)
                self.keyed = False
            except Exception as e:
                self.error = self.error or f"output OFF failed: {e}"
            if self.on_done:
                self.on_done(self.error)

    def stop(self, wait_s=2.0):
        self.stop_ev.set()
        if self.thread.is_alive():
            self.thread.join(wait_s)

    def running(self):
        return self.thread.is_alive()
