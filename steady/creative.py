"""Creative effects seen in today's short videos (Effects panel, group "Creative" and beside it):

  collage   - the shot split into panels: some black and white, each framed a little differently, drifting in video
  pixel     - pixel art: big pixels, a small palette and ordered (Bayer) dithering, like an 8-bit game
  splash    - colour splash: black and white except the strongest colour in the shot
  isolate   - highlights only: the brightest parts stay, the rest falls to black (cars, chrome, night lights)
  mirror    - two halves, then four corners, then a kaleidoscope
  pulse     - zoom pulse (video): a punch-in on every beat at 120 BPM, the tempo most trending sounds use
  flash     - beat flash (video): a white flash on every other beat at 120 BPM

Same rules as fx.py: BGR uint8 in and out, `i` is the frame index (photos use 0), sizes are fractions of the frame
so the preview and the export match, and every effect is deterministic for a given frame.
"""
import functools
import math

import cv2
import numpy as np

BPM = 120.0
LUMA = np.float32([0.114, 0.587, 0.299])


def _gray3(bgr):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def _mix(a, b, k):
    """a*(1-k) + b*k for uint8 frames, k 0..1."""
    k = float(max(0.0, min(1.0, k)))
    if k <= 0:
        return a
    if k >= 1:
        return b
    return cv2.addWeighted(a, 1.0 - k, b, k, 0)


# ------------------------------------------------------------------------------------------------ collage
def _layout(h, w, n):
    """Panel rectangles (x0, y0, x1, y1) for 2, 4 or 6 panels; columns follow the frame's shape."""
    tall = h > w
    if n == 2:
        return ([(0, 0, w, h // 2), (0, h // 2, w, h)] if tall else [(0, 0, w // 2, h), (w // 2, 0, w, h)])
    if n == 4:
        return [(0, 0, w // 2, h // 2), (w // 2, 0, w, h // 2), (0, h // 2, w // 2, h), (w // 2, h // 2, w, h)]
    cols, rows = (2, 3) if tall else (3, 2)
    out = []
    for r in range(rows):
        for c in range(cols):
            out.append((c * w // cols, r * h // rows, (c + 1) * w // cols, (r + 1) * h // rows))
    return out


def collage(bgr, amount, i=0, fps=30.0):
    """Split into 2, 4 or 6 panels as the amount rises. Each panel shows the whole shot framed differently (its own
    zoom and centre), every other one in black and white, with a thin dark seam; in video the framings drift
    slowly so the panels seem to breathe independently."""
    a = float(amount) / 100.0
    if a <= 0:
        return bgr
    h, w = bgr.shape[:2]
    n = 2 if a < 0.34 else (4 if a < 0.67 else 6)
    t = i / max(1.0, fps)
    gray = _gray3(bgr)
    out = np.empty_like(bgr)
    rng = np.random.default_rng(11)
    for k, (x0, y0, x1, y1) in enumerate(_layout(h, w, n)):
        pw, ph = x1 - x0, y1 - y0
        if pw < 2 or ph < 2:
            continue
        z = 1.0 + (0.12 + 0.35 * a) * rng.random()                 # how much tighter than the panel shape
        ph_r, pw_r = rng.random() * 6.283, rng.random() * 6.283
        # source window with the panel's aspect, as big as the frame allows, then zoomed in
        sc = min(w / pw, h / ph) / z
        sw, sh = pw * sc, ph * sc
        cx = w / 2 + (w - sw) / 2 * (0.75 * math.sin(pw_r + 0.35 * t * (1 + k % 3)))
        cy = h / 2 + (h - sh) / 2 * (0.75 * math.cos(ph_r + 0.30 * t * (1 + k % 2)))
        M = np.float32([[1.0 / sc, 0, -(cx - sw / 2) / sc], [0, 1.0 / sc, -(cy - sh / 2) / sc]])
        src = gray if k % 2 == 1 else bgr
        out[y0:y1, x0:x1] = cv2.warpAffine(src, M, (pw, ph), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    seam = max(1, int(round(min(h, w) * 0.006)))
    for (x0, y0, x1, y1) in _layout(h, w, n):
        if x0 > 0:
            out[y0:y1, max(0, x0 - seam // 2):x0 + (seam + 1) // 2] = 10
        if y0 > 0:
            out[max(0, y0 - seam // 2):y0 + (seam + 1) // 2, x0:x1] = 10
    return out


# ------------------------------------------------------------------------------------------------ pixel art
_BAYER4 = (np.float32([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16.0 - 0.5


def pixel(bgr, amount, i=0, fps=30.0):
    """Pixel art: the frame is rebuilt from big square pixels (about 140 across the short side at the start of the
    slider, about 36 at the top), with a little more punch and each channel cut to a few levels through a gentle 4x4
    Bayer dither - the crisp 8-bit look, not a blur and not noise."""
    a = float(amount) / 100.0
    if a <= 0:
        return bgr
    h, w = bgr.shape[:2]
    across = int(round(140 - 104 * a))                       # pixels across the short side
    cell = max(1.0, min(h, w) / float(across))
    sw, sh = max(4, int(round(w / cell))), max(4, int(round(h / cell)))
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * (1.0 + 0.35 * a), 0, 255)   # game palettes are punchy
    small = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32) / 255.0
    small = np.clip((small - 0.5) * (1.0 + 0.15 * a) + 0.5, 0, 1)
    levels = 8 - int(round(3 * a))                           # 8 -> 5 levels per channel
    step = 1.0 / (levels - 1)
    by = np.tile(_BAYER4, (sh // 4 + 1, sw // 4 + 1))[:sh, :sw, None] * 0.55
    q = np.round(np.clip(small + by * step, 0, 1) / step) * step
    up = cv2.resize(np.clip(q * 255 + 0.5, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    return _mix(bgr, up, min(1.0, 0.5 + a))


# ------------------------------------------------------------------------------------------------ colour splash
def _dominant_hue(bgr):
    """The hue (0..179) of the most vivid colour in the shot (saturation counts far more than area), from a coarse
    histogram of a small copy, so it stays put from frame to frame. (The copy is made before converting to HSV:
    averaging hue values would blend red, which sits at both ends of the hue circle, into green.)"""
    small = cv2.resize(bgr, (96, max(8, int(96 * bgr.shape[0] / max(1, bgr.shape[1])))), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0].ravel(), hsv[..., 1].ravel().astype(np.float32), hsv[..., 2].ravel()
    wgt = np.where(val > 50, np.maximum(sat - 70.0, 0.0), 0.0) ** 2      # vivid beats big: a red coat over a pale sky
    hist = np.bincount(np.minimum(hue // 10, 17).astype(np.int64), weights=wgt, minlength=18)[:18]
    hist = hist + 0.5 * (np.roll(hist, 1) + np.roll(hist, -1))
    return int(np.argmax(hist) * 10 + 5)


def splash(bgr, amount, i=0, fps=30.0):
    """Colour splash: the strongest colour in the shot keeps its colour (a soft band around its hue), everything
    else turns black and white. The amount sets how far the rest is drained."""
    a = float(amount) / 100.0
    if a <= 0:
        return bgr
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hc = _dominant_hue(bgr)
    d = np.abs(hsv[..., 0].astype(np.int16) - hc)
    d = np.minimum(d, 180 - d).astype(np.float32)
    keep = np.clip(1.0 - (d - 8.0) / 10.0, 0, 1) * np.clip(hsv[..., 1].astype(np.float32) / 60.0, 0, 1)
    keep = cv2.GaussianBlur(keep, (0, 0), 1.2)[..., None]
    g = _gray3(bgr).astype(np.float32)
    out = bgr.astype(np.float32) * keep + g * (1.0 - keep)
    return _mix(bgr, np.clip(out + 0.5, 0, 255).astype(np.uint8), a)


# ------------------------------------------------------------------------------------------------ highlights only
def isolate(bgr, amount, i=0, fps=30.0):
    """Highlights only: everything below a brightness level falls smoothly to black; the reflections and lights that
    stay get a small glow. 0 keeps everything, 100 keeps only the brightest glints."""
    a = float(amount) / 100.0
    if a <= 0:
        return bgr
    f = bgr.astype(np.float32) / 255.0
    y = f @ LUMA
    lo = 0.15 + 0.6 * a
    m = np.clip((y - lo) / 0.18, 0, 1)
    m = m * m * (3 - 2 * m)
    out = f * m[..., None]
    h, w = bgr.shape[:2]
    sm = cv2.resize(out, (max(8, w // 4), max(8, h // 4)), interpolation=cv2.INTER_AREA)
    glow = cv2.resize(cv2.GaussianBlur(sm, (0, 0), max(1.0, min(h, w) / 4 * 0.01)), (w, h))
    out = 1 - (1 - out) * (1 - glow * 0.6)
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------------------------------------ mirror
@functools.lru_cache(maxsize=6)
def _kaleido_maps(h, w, seg):
    cy, cx = (h - 1) / 2.0, (w - 1) / 2.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    th = np.arctan2(dy, dx)
    wedge = 2 * math.pi / seg
    t = np.mod(th, wedge)
    t = np.where(t > wedge / 2, wedge - t, t)               # fold every wedge onto the first half-wedge
    mx = (cx + r * np.cos(t)).astype(np.float32)
    my = (cy + r * np.sin(t)).astype(np.float32)
    return mx, my


def mirror(bgr, amount, i=0, fps=30.0):
    """Mirror: up to a third of the slider, the left half reflected onto the right; up to two thirds, four mirrored
    corners; above that a six-sided kaleidoscope (which turns slowly in video)."""
    a = float(amount) / 100.0
    if a <= 0:
        return bgr
    h, w = bgr.shape[:2]
    if a < 0.34:
        out = bgr.copy()
        half = w // 2
        out[:, w - half:] = cv2.flip(bgr[:, :half], 1)
        return out
    if a < 0.67:
        q = bgr[: (h + 1) // 2, : (w + 1) // 2]
        top = np.hstack([q, cv2.flip(q, 1)])
        full = np.vstack([top, cv2.flip(top, 0)])
        return np.ascontiguousarray(full[:h, :w])
    mx, my = _kaleido_maps(h, w, 6)
    if i:
        ang = (i / max(1.0, fps)) * 8.0                       # degrees per second
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
        bgr = cv2.warpAffine(bgr, M, (w, h), borderMode=cv2.BORDER_REFLECT)
    return cv2.remap(bgr, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ------------------------------------------------------------------------------------------------ beat effects (video)
def _beat_phase(i, fps, beats=1.0):
    """0..1 within the current beat (or group of beats) at 120 BPM."""
    period = 60.0 / BPM * beats
    t = i / max(1.0, fps)
    return (t % period) / period


def pulse(bgr, amount, i=0, fps=30.0):
    """Zoom pulse: on every beat the picture punches in (up to 12 %) and eases back out within the beat."""
    a = float(amount) / 100.0
    if a <= 0:
        return bgr
    ph = _beat_phase(i, fps)
    z = 1.0 + 0.12 * a * math.exp(-ph * 7.0)
    if z <= 1.0005:
        return bgr
    h, w = bgr.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, z)
    return cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def flash(bgr, amount, i=0, fps=30.0):
    """Beat flash: every other beat the frame flashes white and fades back in about a sixth of a second."""
    a = float(amount) / 100.0
    if a <= 0:
        return bgr
    ph = _beat_phase(i, fps, beats=2.0)
    k = 0.85 * a * math.exp(-(ph * 2 * 60.0 / BPM) / 0.06)     # seconds since the flash / 60 ms
    if k < 0.01:
        return bgr
    white = np.full_like(bgr, 255)
    return _mix(bgr, white, min(1.0, k))


# key, label, group, video-only, help (fx.EFFECTS format)
EFFECTS = [
    ("collage", "Collage",        "Creative", False, "The shot split into panels - some black and white, each framed differently, drifting in video."),
    ("pixel",   "Pixel art",      "Creative", False, "Big pixels, a small palette and retro dithering, like an 8-bit game."),
    ("splash",  "Colour splash",  "Creative", False, "Black and white, except the strongest colour in the shot."),
    ("isolate", "Highlights only", "Creative", False, "Only the brightest parts stay; the rest falls to black - for cars, chrome and night lights."),
    ("mirror",  "Mirror",         "Creative", False, "Two mirrored halves, then four corners, then a kaleidoscope as you raise it."),
    ("pulse",   "Zoom pulse",     "Creative", True,  "A punch-in zoom on every beat (120 BPM, the tempo of most trending sounds)."),
    ("flash",   "Beat flash",     "Creative", True,  "A white flash on every other beat (120 BPM), like music-video cuts."),
]
FUNCS = {"collage": collage, "pixel": pixel, "splash": splash, "isolate": isolate, "mirror": mirror,
         "pulse": pulse, "flash": flash}
# colour and layout first (before light and texture), the beat moves and the flash last
ORDER_EARLY = ["splash", "isolate", "mirror", "collage", "pixel"]
ORDER_LATE = ["pulse", "flash"]
