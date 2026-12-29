"""v0.56.0 (the user, 29/12): SSTV QSO assistant and QR-code gallery for the TX picture.

QSO, as usual on SSTV (QO-100 NB and the bands):
  CQ      "CQ DE <MY CALL>"            + "<MY LOCATOR>"
  REPLY   "<HIS CALL> DE <MY CALL>"    + "UR RSV 595"   + a thumbnail of his picture beside his call
  FINAL   "<HIS CALL> DE <MY CALL>"    + "TNX QSO 73"   (thumbnail too, if wanted)
The callsign of the other station is read from his received picture with the OCR built into Windows 10/11
(ocr_windows.ps1, Windows.Media.Ocr; on Linux `tesseract` if installed) and corrected for the usual OCR mix-ups
(I/1, O/0, S/5, Z/2, B/8) only where a callsign needs a digit or a letter. Nothing is transmitted by this module:
it only proposes the texts of the TX picture.

QR gallery: pictures of QR codes imported once with a descriptive name (QSL page, QRZ.com, web site ...), kept in
%LOCALAPPDATA%\\Pd4Pdx_Desktop\\qr (PD4PDX_QR_DIR for the tests) with qr.json {file: name}; the checked ones go on the
TX picture."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

STEPS = ("free", "cq", "reply", "final")
STEP_LABELS = {"free": "TEXTS", "cq": "CQ", "reply": "REPLY", "final": "TNX QSO 73"}
DEFAULT_RSV = "595"

# a callsign: prefix (1-3 chars with a letter, or digit+letter), one digit, suffix of 1-4 letters, optional /P etc.
CALL_RE = re.compile(r"^(?:[A-Z]{1,2}|[0-9][A-Z]|[A-Z][0-9])[0-9][A-Z]{1,4}$")
WORDS = {"CQ", "DE", "DX", "QSO", "TNX", "TKS", "THX", "TU", "RSV", "RST", "SSTV", "QSL", "QRZ", "UR", "ES", "PSE",
         "QO100", "QO", "PSK", "HI", "OM", "YL", "DR", "MNI", "GL", "GM", "GA", "GE", "VY", "FB", "AGN", "ROBOT",
         "MARTIN", "SCOTTIE", "PD90", "PD120", "PD180", "PD240", "R36", "R72", "M1", "M2", "S1", "S2", "SDX"}
TO_DIGIT = {"I": "1", "L": "1", "O": "0", "S": "5", "Z": "2", "B": "8"}
TO_LETTER = {v: k for k, v in (("I", "1"), ("O", "0"), ("S", "5"), ("Z", "2"), ("B", "8"), ("G", "6"))}


def ocr_script():
    return Path(__file__).with_name("ocr_windows.ps1")


def ocr_lines(image_path, timeout=20):
    """Lines of text in an image (Windows OCR, or tesseract on Linux). [] when no OCR is available."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        if sys.platform == "win32":
            cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ocr_script()),
                   str(image_path)]
        elif shutil.which("tesseract"):
            cmd = ["tesseract", str(image_path), "-", "--psm", "11"]
        else:
            return []
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)
        if r.returncode != 0:
            return []
        return [ln.strip() for ln in r.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    except (OSError, subprocess.SubprocessError):
        return []


def _variants(tok):
    """The token and its corrections: one digit in the 2nd-4th place, letters after it."""
    out = {tok}
    n = len(tok)
    for d in range(1, min(4, n - 1)):                    # position of the separating digit
        chars = list(tok)
        c = chars[d]
        if not c.isdigit():
            if c not in TO_DIGIT:
                continue
            chars[d] = TO_DIGIT[c]
        for k in range(d + 1, n):                        # the suffix is all letters
            if chars[k].isdigit():
                if chars[k] not in TO_LETTER:
                    break
                chars[k] = TO_LETTER[chars[k]]
        else:
            out.add("".join(chars))
    return out


def _cost(a, b):
    return sum(1 for x, y in zip(a, b) if x != y)


def callsigns(lines, own=""):
    """Callsigns found in the OCR lines, best first (fewest corrections, then the first one met), not `own`."""
    own = (own or "").upper().split("/")[0]
    found = {}
    order = 0
    for line in lines:
        prev = ""
        for raw in re.split(r"[\s,;:.!?|'\"()\[\]<>=+*]+", line.upper()):
            tok = raw.strip("-_")
            base = tok.split("/")[0]
            if not 3 <= len(base) <= 7 or base in WORDS:
                prev = tok
                continue
            near_de = prev == "DE"                        # "CQ DE PY1QRZ": the sender, first choice
            for v in _variants(base):
                if CALL_RE.match(v) and v != own and v not in WORDS:
                    c = _cost(v, base)
                    if c and not near_de and not any(ch.isdigit() for ch in base):
                        continue                          # HELLO -> HE1LO: corrections only where a call is likely
                    c -= 2 if near_de else 0
                    dpos = next(i for i in range(1, len(v)) if v[i].isdigit() and not v[i + 1:i + 2].isdigit())
                    pref = {2: 0, 1: 1, 3: 2}.get(dpos, 3)  # two-letter prefixes (DL, PY, IZ...) are the most common
                    key = (c, pref if c else 0, order)
                    if v not in found or key < found[v]:
                        found[v] = key
            order += 1
            prev = tok
    return [k for k, _ in sorted(found.items(), key=lambda kv: kv[1])]


def qso_texts(step, my_call, my_loc="", his_call="", rsv=DEFAULT_RSV):
    """(line 1, line 2) of the TX picture for a QSO step; None for 'free' (the user's own texts)."""
    me = (my_call or "N0CALL").upper()
    his = (his_call or "").upper() or "QRZ?"
    if step == "cq":
        return f"CQ DE {me}", (my_loc or "").upper()
    if step == "reply":
        return f"{his} DE {me}", f"UR RSV {rsv or DEFAULT_RSV}"
    if step == "final":
        return f"{his} DE {me}", "TNX QSO 73"
    return None


# ================================================================================================ QR gallery ======
def qr_dir():
    env = os.environ.get("PD4PDX_QR_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / ("Pd4Pdx_Desktop" if os.environ.get("LOCALAPPDATA") else "pd4pdx_desktop") / "qr"


class QrGallery:
    EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else qr_dir()
        self.index = self.folder / "qr.json"
        self.items = {}
        self.load()

    def load(self):
        try:
            self.items = json.loads(self.index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = {}
        self.items = {k: v for k, v in self.items.items() if (self.folder / k).exists()}

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.index.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.index)

    def add(self, path, name):
        path = Path(path)
        if path.suffix.lower() not in self.EXT:
            raise ValueError("not a picture: " + path.name)
        self.folder.mkdir(parents=True, exist_ok=True)
        dest = f"qr_{uuid.uuid4().hex[:10]}{path.suffix.lower()}"
        shutil.copyfile(path, self.folder / dest)
        self.items[dest] = (name or path.stem).strip()
        self.save()
        return dest

    def rename(self, key, name):
        if key in self.items:
            self.items[key] = name.strip() or self.items[key]
            self.save()

    def remove(self, key):
        if key in self.items:
            self.items.pop(key)
            try:
                (self.folder / key).unlink()
            except OSError:
                pass
            self.save()

    def path(self, key):
        return self.folder / key

    def list(self):
        """[(key, name)] sorted by name."""
        return sorted(self.items.items(), key=lambda kv: kv[1].lower())


def temp_png():
    fd, p = tempfile.mkstemp(prefix="pd4pdx_ocr_", suffix=".png")
    os.close(fd)
    return p
