"""v0.57.0 (the user, 30/12): noise reduction of the received SSTV pictures, against the grey/coloured "haze" that
the noise of the radio channel leaves on every pixel.

Our own image DSP (numpy only). The picture is split into luminance Y and colour Cb/Cr:
  * colour: SSTV noise is worst in the colour (each colour line carries the noise of its own tones, Robot / PD
    share it between two lines): smoothed with a box filter that grows with the level;
  * luminance: an edge preserving guided filter (He, Sun, Tang), self guided: flat areas lose the grain, the
    edges of letters and objects stay sharp; eps (what counts as "noise") follows the measured noise.
Levels: 0 off, 1 light, 2 medium, 3 strong; AUTO = level from the noise measured in the picture itself (median
absolute deviation of a high-pass of Y = sigma of the grain), so it works also on files and recordings.
The original picture is kept beside the cleaned one in the gallery (_raw.png).
"""
import numpy as np

LEVELS = {0: "IMG NR OFF", 1: "IMG NR 1", 2: "IMG NR 2", 3: "IMG NR 3", -1: "IMG NR AUTO"}
#        level: (colour box radius, Y guided radius, eps factor x sigma^2, blend of the filtered Y)
PARAMS = {1: (1, 1, 2.5, 0.85), 2: (2, 2, 3.5, 1.0), 3: (3, 3, 5.0, 1.0)}


def box(a, r):
    """Mean over a (2r+1)^2 window, edges replicated (cumulative sums: cost independent of r)."""
    if r <= 0:
        return a
    p = np.pad(np.asarray(a, np.float64), ((r + 1, r), (r + 1, r)), mode="edge")
    c = p.cumsum(0).cumsum(1)
    k = 2 * r + 1
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return s / (k * k)


def to_ycc(img):
    x = img.astype(np.float32)
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    return y, (b - y) * 0.564, (r - y) * 0.713


def from_ycc(y, cb, cr):
    r = y + 1.403 * cr
    b = y + 1.773 * cb
    g = (y - 0.299 * r - 0.114 * b) / 0.587
    return np.clip(np.stack([r, g, b], -1) + 0.5, 0, 255).astype(np.uint8)


def noise_sigma(img):
    """Grain of the picture (sigma of Y, 0..255): MAD of the difference with the 3x3 mean, rows not yet drawn
    (black) left out."""
    if img is None or img.size == 0:
        return 0.0
    y = to_ycc(img)[0]
    rows = y.max(1) > 2
    y = y[rows]
    if y.shape[0] < 8 or y.shape[1] < 8:
        return 0.0
    hp = (y - box(y, 1))[1:-1, 1:-1]
    return float(np.median(np.abs(hp - np.median(hp))) * 1.4826 * 1.13)


def auto_level(sigma):
    return 0 if sigma < 3.0 else 1 if sigma < 6.0 else 2 if sigma < 11.0 else 3


def guided(y, r, eps):
    m = box(y, r)
    v = np.maximum(box(y * y, r) - m * m, 0.0)
    a = v / (v + eps)
    b = m - a * m
    return box(a, r) * y + box(b, r)


def clean(img, level, sigma=None):
    """Cleaned copy of an RGB uint8 picture (H, W, 3). level -1 = AUTO. Returns (picture, level used, sigma)."""
    if img is None:
        return None, 0, 0.0
    sigma = noise_sigma(img) if sigma is None else sigma
    lv = auto_level(sigma) if level == -1 else int(level)
    if lv not in PARAMS:
        return img, 0, sigma
    rc, ry, ke, blend = PARAMS[lv]
    y, cb, cr = to_ycc(img)
    s = max(sigma, 2.0)
    yf = guided(y, ry, ke * s * s)
    y2 = blend * yf + (1 - blend) * y
    cb2, cr2 = box(cb, rc), box(cr, rc)
    out = from_ycc(y2, cb2, cr2)
    drawn = img.max(axis=(1, 2)) > 2                  # rows not received yet stay black
    out[~drawn] = img[~drawn]
    return out, lv, sigma


# --- v0.61.0 (the user, 30/12): in series after the NR: MASK (sharpening) and colour contrast ---------------------
# NR + MASK + IMAGE = PROCESSED PICTURE. Both work on the luminance / colour split of the NR:
#   MASK  = unsharp mask of Y (Y + k * (Y - blur)), soft threshold from the grain left after the NR so the noise is
#           not sharpened back;
#   COLOR = contrast stretch of Y between its 1st and 99th percentile (only the rows already drawn) and a gain on
#           the colour (Cb, Cr): the washed-out colours of a weak picture come back.
MASK_LEVELS = {0: "MASK OFF", 1: "MASK 1", 2: "MASK 2", 3: "MASK 3"}
MASK_PARAMS = {1: (1, 0.6), 2: (1, 1.0), 3: (2, 1.4)}                 # blur radius, amount
COLOR_LEVELS = {0: "COLOUR OFF", 1: "COLOUR 1", 2: "COLOUR 2", 3: "COLOUR 3"}
COLOR_PARAMS = {1: (0.35, 1.15), 2: (0.65, 1.30), 3: (1.0, 1.50)}    # share of the stretch, colour gain


def sharpen_y(y, level, sigma=0.0):
    if level not in MASK_PARAMS:
        return y
    r, k = MASK_PARAMS[level]
    d = y - box(y, r)
    t = max(1.0, 0.8 * sigma)                                         # below t: grain, not an edge
    w = np.clip((np.abs(d) - t) / t, 0.0, 1.0)
    return y + k * d * w


def color_contrast(y, cb, cr, level, drawn=None):
    if level not in COLOR_PARAMS:
        return y, cb, cr
    share, gain = COLOR_PARAMS[level]
    ref = y[drawn] if drawn is not None and drawn.any() else y
    lo, hi = np.percentile(ref, 1), np.percentile(ref, 99)
    if hi - lo > 20:
        ys = (y - lo) * (255.0 / (hi - lo))
        y = (1 - share) * y + share * ys
    return y, cb * gain, cr * gain


def process(img, nr_level=-1, mask_level=0, color_level=0, sigma=None):
    """NR -> MASK -> COLOUR on an RGB uint8 picture. Returns (picture, NR level used, sigma)."""
    if img is None:
        return None, 0, 0.0
    out, lv, sigma = clean(img, nr_level, sigma)
    if mask_level not in MASK_PARAMS and color_level not in COLOR_PARAMS:
        return out, lv, sigma
    drawn = img.max(axis=(1, 2)) > 2
    y, cb, cr = to_ycc(out)
    left = noise_sigma(out) if lv else sigma                          # grain left after the NR
    y = sharpen_y(y, mask_level, left)
    y, cb, cr = color_contrast(y, cb, cr, color_level, drawn)
    res = from_ycc(y, cb, cr)
    res[~drawn] = img[~drawn]
    return res, lv, sigma
