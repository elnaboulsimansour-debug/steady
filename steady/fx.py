"""Creative effects shared by the video editor and the photo editor.

Every effect takes a BGR uint8 frame and returns a new one. `i` is the frame index (video effects that move -
grain, light leaks, VHS, dust, flicker, gate weave, shake - change per frame; a photo uses i = 0), so a clip
looks the same in the preview and in the export.

Sizes are relative to the frame (fractions of its short side), so a 960-px preview and a 4K export match.

Film grain is the centrepiece. The earlier grain upscaled a small noise field, which made soft blotches that
read as compression damage. This one is:
  - generated at the frame's own resolution, from periodic (tileable) noise banks built once with an FFT blur,
    so a particle is 0.5-3 px at 1080p instead of a smeared blob;
  - two octaves (fine particles + a weaker coarser clumping layer), renormalised so the size slider never
    changes the strength;
  - luminance-weighted like real emulsion: strongest in the midtones, quiet in deep shadows and highlights;
  - mostly monochrome with a small independent colour component (dye clouds);
  - different on every video frame (it dances), identical between preview and export.
"""
import functools
import math

import cv2
import numpy as np

from . import light as _L

LUMA = np.float32([0.114, 0.587, 0.299])     # BGR weights

# key, label, group, video-only, help
EFFECTS = [
    ("grain",      "Film grain",      "Film",   False, "Real film grain: fine particles, strongest in the midtones, alive on every video frame."),
    ("grain_size", "Grain size",      "Film",   False, "From fine 35 mm stock to coarse 16 mm."),
    ("halation",   "Halation",        "Film",   False, "The red-orange glow film gives around bright lights."),
    ("dust",       "Dust", "Film",    False, "Specks and the odd scratch of a projected print."),
    ("flicker",    "Flicker",         "Film",   True,  "The gentle exposure breathing of an old projector."),
    ("weave",      "Gate weave",      "Film",   True,  "The tiny frame drift of film running through a gate."),
    ("bloom",      "Bloom",           "Light",  False, "Highlights spill softly into the picture."),
    ("mist",       "Mist",            "Light",  False, "A diffusion filter: soft highlights, gentle contrast - the dreamy cinema look."),
    ("leak",       "Light leak",      "Light",  False, "Warm light leaking in from the edge; it drifts in video."),
    ("chroma",     "Fringe",          "Lens",   False, "Colour fringing towards the corners, like a vintage lens."),
    ("letterbox",  "Letterbox",       "Lens",   False, "Cinema bars, from widescreen to 2.76:1."),
    ("shake",      "Shake",           "Lens",   True,  "Adds handheld movement - for energy, music edits and impact."),
    ("vhs",        "VHS",             "Retro",  False, "Tape: smeared colour, scanlines and a wandering tracking line."),
    ("glitch",     "Glitch",          "Retro",  False, "Digital tears and RGB splits."),
    ("duotone",    "Duotone",         "Retro",  False, "Two-colour poster look, from deep blue to warm peach."),
]
KEYS = [e[0] for e in EFFECTS]
LABELS = {e[0]: e[1] for e in EFFECTS}
HELP = {e[0]: e[4] for e in EFFECTS}
VIDEO_ONLY = {e[0] for e in EFFECTS if e[3]}
DEFAULTS = {"grain_size": 30.0}
ORDER = ["weave", "shake", "chroma", "vhs", "glitch", "halation", "bloom", "mist", "leak", "duotone",
         "grain", "dust", "flicker", "letterbox"]


def active(fx):
    return bool(fx) and any(v and k != "grain_size" and "." not in str(k) for k, v in fx.items())


def apply_stack(bgr, fx, i=0, fps=30.0, seed=7):
    """Apply every effect in `fx` ({key: amount 0..100}) in a fixed, sensible order."""
    if not active(fx):
        return bgr
    out = bgr
    for k in ORDER:
        a = float(fx.get(k) or 0)
        if a <= 0:
            continue
        p = _PRO.P(fx, k)
        before = out
        if k == "grain":
            out = grain(out, a, fx.get("grain_size", DEFAULTS["grain_size"]), i, seed=seed)
        elif k in PFUNCS:
            out = PFUNCS[k](out, a, i, fps, p)
        else:
            out = FUNCS[k](out, a, i, fps)
        out = _PRO.apply_area(before, out, k, p)
    return out


# ============================================================================ helpers
def _f(bgr):
    return bgr.astype(np.float32) * (1.0 / 255.0)


def _u8(f):
    return np.clip(f * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _short(img):
    return min(img.shape[:2])


def _soft_blur(f, sigma_frac):
    """A wide gaussian blur done at reduced resolution (fast and smooth)."""
    h, w = f.shape[:2]
    s = max(1.0, _short(f) * sigma_frac)
    k = max(1, int(s / 3))
    small = cv2.resize(f, (max(4, w // k), max(4, h // k)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), max(0.6, s / k))
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def _rng(i, salt):
    return np.random.default_rng((int(i) * 7919 + salt * 104729) & 0x7FFFFFFF)


def _screen(base, layer):
    return 1.0 - (1.0 - base) * (1.0 - np.clip(layer, 0, None))


# ============================================================================ film grain
TILE = 1024


try:                                   # scipy's FFT runs single-precision and on every core
    from scipy import fft as _sfft

    def _rfft2(a):
        return _sfft.rfft2(a, workers=-1)

    def _irfft2(a, shape):
        return _sfft.irfft2(a, s=shape, workers=-1).astype(np.float32)
except Exception:                      # noqa
    def _rfft2(a):
        return np.fft.rfft2(a)

    def _irfft2(a, shape):
        return np.fft.irfft2(a, s=shape).astype(np.float32)


@functools.lru_cache(maxsize=8)               # 12 MB each
def _bank(sig_q, seed):
    """Three tileable grain fields at particle size sig_q px: luma, and two weaker colour layers."""
    rng = np.random.default_rng(seed)
    fy = np.fft.fftfreq(TILE).astype(np.float32)
    fx_ = np.fft.rfftfreq(TILE).astype(np.float32)
    k2r = fy[:, None] ** 2 + fx_[None, :] ** 2                     # real-input FFT: half the work

    def field(sig):
        n = rng.standard_normal((TILE, TILE)).astype(np.float32)
        if sig < 0.3:
            return n
        g = np.exp(-2.0 * (math.pi ** 2) * (sig ** 2) * k2r).astype(np.float32)  # periodic gaussian blur
        return _irfft2(_rfft2(n) * g, n.shape)

    def norm(a):
        return (a - a.mean()) / (a.std() + 1e-6)

    luma = norm(norm(field(sig_q)) + 0.45 * norm(field(sig_q * 2.4)))
    cb = norm(field(max(0.6, sig_q * 1.7)))
    cr = norm(field(max(0.6, sig_q * 1.7)))
    return luma, cb, cr


def _tiled(tile, h, w, ox, oy):
    t = np.roll(tile, (oy, ox), axis=(0, 1))
    return np.tile(t, ((h + TILE - 1) // TILE, (w + TILE - 1) // TILE))[:h, :w]


def _window(tile, h, w, ox, oy):
    """An h x w window of the periodic tile starting at (oy, ox), wrapping around - at most four block copies."""
    if h > TILE or w > TILE:
        return _tiled(tile, h, w, ox, oy)
    out = np.empty((h, w), np.float32)
    h1, w1 = min(h, TILE - oy), min(w, TILE - ox)
    out[:h1, :w1] = tile[oy:oy + h1, ox:ox + w1]
    if w1 < w:
        out[:h1, w1:] = tile[oy:oy + h1, :w - w1]
    if h1 < h:
        out[h1:, :w1] = tile[:h - h1, ox:ox + w1]
        if w1 < w:
            out[h1:, w1:] = tile[:h - h1, :w - w1]
    return out


# grain response to brightness, as a 256-entry table (was a per-pixel power): midtones heavy, shadows and highlights quiet
_Y = np.arange(256, dtype=np.float32) / 255.0
_RESP = ((0.10 + 0.90 * np.clip(4.0 * _Y * (1.0 - _Y), 0.0, 1.0) ** 0.65) * (1.0 - 0.18 * _Y)).astype(np.float32)


def grain(bgr, amount, size=30.0, i=0, colour=0.18, seed=7):
    """See the module docstring. amount 0..100, size 0..100."""
    if amount <= 0:
        return bgr
    h, w = bgr.shape[:2]
    sig = (_short(bgr) / 1080.0) * (0.45 + 1.9 * float(size) / 100.0)      # particle radius in px
    sig_q = round(max(0.0, sig) * 4) / 4.0
    bank = _bank(sig_q, seed)
    r = _rng(i, 3)
    ox, oy = int(r.integers(0, TILE)), int(r.integers(0, TILE))
    amp = (float(amount) / 100.0) * 0.075 * 255.0
    resp = _RESP[cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)]                     # (h, w) float32
    out = bgr.astype(np.float32)
    d = _window(bank[0], h, w, ox, oy) * (resp * amp)
    out += d[..., None]
    if colour > 0:
        c = resp * (amp * colour)
        out[..., 0] += _window(bank[1], h, w, oy, ox) * c
        out[..., 2] += _window(bank[2], h, w, (ox * 3) % TILE, (oy * 5) % TILE) * c
    out += 0.5
    np.clip(out, 0, 255, out=out)
    return out.astype(np.uint8)


# ============================================================================ light
def _lowres(f, div=4):
    h, w = f.shape[:2]
    return cv2.resize(f, (max(8, w // div), max(8, h // div)), interpolation=cv2.INTER_AREA)


def _up(small, like):
    return cv2.resize(small, (like.shape[1], like.shape[0]), interpolation=cv2.INTER_LINEAR)


def halation(bgr, amount, i=0, fps=30.0):
    """Film halation: a red-orange glow around bright edges (light bouncing off the back of the film)."""
    f = _f(bgr)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    sm, _s = _L.work(f, 960)
    short = min(sm.shape[:2])
    e = _L.emission(sm, 0.70, 6.0) @ _L.LUMA
    ring = _L.blur(e, short * 0.005) * 0.55 + _L.blur(e, short * 0.016) * 0.45
    add = ring[..., None] * np.float32([0.0, 0.18, 0.85]) * (0.8 + 1.2 * a)
    return _L.finish(f, _L.up(add * a, h, w))


def bloom(bgr, amount, i=0, fps=30.0):
    """Bloom: bright things glow into their surroundings, from a tight halo to a wide soft veil."""
    f = _f(bgr)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    sm, _s = _L.work(f, 960)
    e = _L.emission(sm, 0.62, 10.0)
    b = _L.bloom_pyr(e, min(sm.shape[:2]), 1.0 + a) * (0.8 + 1.6 * a)
    return _L.finish(f, _L.up(b * a, h, w))


def mist(bgr, amount, i=0, fps=30.0):
    """Diffusion ('pro mist'): a soft copy screened over the highlights, a slight lift in the blacks."""
    f = _f(bgr)
    a = float(amount) / 100.0
    soft = _up(_soft_blur(_lowres(f, 3), 0.018), f)
    y = soft @ LUMA
    w = (0.25 + 0.75 * np.clip((y - 0.35) / 0.5, 0, 1))[..., None]
    f = _screen(f, soft * w * 0.55 * a)
    f = f * (1.0 - 0.10 * a) + 0.045 * a
    return _u8(f)


@functools.lru_cache(maxsize=8)
def _leak_field(h, w):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    s = max(h, w)
    return xx / s, yy / s


def leak(bgr, amount, i=0, fps=30.0):
    """Warm light leaking in from the left edge; two blobs that drift slowly in video."""
    h, w = bgr.shape[:2]
    sh, sw = max(8, h // 6), max(8, w // 6)
    xx, yy = _leak_field(sh, sw)
    t = i / max(1.0, fps)
    f = _f(bgr)
    lay = np.zeros((sh, sw, 3), np.float32)
    for (cx, cy, r, col, sp) in ((-0.05, 0.25, 0.45, (0.10, 0.45, 1.0), 0.07),
                                 (0.10, 0.85, 0.35, (0.25, 0.75, 1.0), 0.05),
                                 (0.02, 0.55, 0.22, (0.55, 0.85, 1.0), 0.09)):
        cy_ = cy + 0.08 * math.sin(t * sp * 6.28 + cx * 9)
        cx_ = cx + 0.05 * math.sin(t * sp * 4.1 + cy * 7)
        d = np.exp(-(((xx - cx_ * sw / max(sh, sw)) ** 2) + (yy - cy_ * sh / max(sh, sw)) ** 2) / (r * r * 0.5))
        lay += d[..., None] * np.float32(col)
    lay = cv2.resize(lay, (w, h), interpolation=cv2.INTER_LINEAR)
    return _u8(_screen(f, lay * float(amount) / 100.0 * 0.85))


# ============================================================================ lens
def chroma(bgr, amount, i=0, fps=30.0):
    """Lateral chromatic aberration: red scaled out, blue scaled in, from the centre."""
    h, w = bgr.shape[:2]
    k = float(amount) / 100.0 * 0.006
    out = bgr.copy()
    for c, s in ((2, 1.0 + k), (0, 1.0 - k)):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, s)
        out[..., c] = cv2.warpAffine(bgr[..., c], M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return out


def letterbox(bgr, amount, i=0, fps=30.0):
    h, w = bgr.shape[:2]
    ratio = 1.85 + (2.76 - 1.85) * float(amount) / 100.0
    target_h = w / ratio
    if target_h >= h:
        return bgr
    bar = int(round((h - target_h) / 2))
    out = bgr.copy()
    out[:bar] = 0
    out[h - bar:] = 0
    return out


def _smooth_noise(t, salt, rate=1.0):
    """Smooth 1-D noise in about -1..1 (sum of sines with fixed random phases)."""
    r = np.random.default_rng(salt)
    ph = r.uniform(0, 6.28, 4)
    fr = r.uniform(0.6, 1.6, 4) * rate
    return float(sum(math.sin(t * f * 6.28 + p) for f, p in zip(fr, ph)) / 2.2)


def _shift(bgr, dx, dy, rot=0.0, z=1.0):
    h, w = bgr.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), rot, z)
    M[:, 2] += (dx, dy)
    return cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def shake(bgr, amount, i=0, fps=30.0):
    t = i / max(1.0, fps)
    a = float(amount) / 100.0
    s = _short(bgr)
    dx = _smooth_noise(t, 11, 2.2) * 0.018 * s * a
    dy = _smooth_noise(t, 12, 2.6) * 0.014 * s * a
    rot = _smooth_noise(t, 13, 1.7) * 0.9 * a
    return _shift(bgr, dx, dy, rot, 1.0 + 0.05 * a)


def weave(bgr, amount, i=0, fps=30.0):
    t = i / max(1.0, fps)
    a = float(amount) / 100.0
    s = _short(bgr)
    r = _rng(i, 21)
    dx = (_smooth_noise(t, 31, 0.7) * 0.6 + r.normal(0, 0.25)) * 0.0028 * s * a
    dy = (_smooth_noise(t, 32, 0.9) * 0.6 + r.normal(0, 0.25)) * 0.004 * s * a
    return _shift(bgr, dx, dy, 0.0, 1.0 + 0.012 * a)


def flicker(bgr, amount, i=0, fps=30.0):
    r = _rng(i, 41)
    t = i / max(1.0, fps)
    g = 1.0 + float(amount) / 100.0 * (0.035 * _smooth_noise(t, 42, 3.0) + 0.02 * r.normal())
    return _u8(_f(bgr) * g)


# ============================================================================ film damage
def dust(bgr, amount, i=0, fps=30.0):
    h, w = bgr.shape[:2]
    a = float(amount) / 100.0
    r = _rng(i, 51)
    s = _short(bgr)
    lay = np.zeros((h, w), np.float32)
    n = int(2 + 22 * a)
    for _ in range(n):
        x, y = int(r.uniform(0, w)), int(r.uniform(0, h))
        rad = max(1, int(r.uniform(0.0008, 0.0035) * s))
        val = r.choice([-1.0, 1.0], p=[0.75, 0.25]) * r.uniform(0.35, 0.9)
        if r.random() < 0.35:                                                # a hair / fibre
            ang = r.uniform(0, 6.28)
            L = r.uniform(0.01, 0.04) * s
            p2 = (int(x + math.cos(ang) * L), int(y + math.sin(ang) * L))
            cv2.line(lay, (x, y), p2, val, max(1, rad // 2), cv2.LINE_AA)
        else:
            cv2.circle(lay, (x, y), rad, val, -1, cv2.LINE_AA)
    if r.random() < 0.25 + 0.4 * a:                                          # a vertical scratch
        x = int(r.uniform(0.1, 0.9) * w)
        cv2.line(lay, (x, 0), (x + int(r.normal(0, 0.004 * w)), h), 0.35 * r.choice([-1.0, 1.0]), 1, cv2.LINE_AA)
    lay = cv2.GaussianBlur(lay, (0, 0), max(0.5, s / 1400.0))
    f = _f(bgr) + (lay * 0.8 * min(1.0, 0.4 + a))[..., None]
    return _u8(f)


# ============================================================================ retro
def vhs(bgr, amount, i=0, fps=30.0):
    h, w = bgr.shape[:2]
    a = float(amount) / 100.0
    s = _short(bgr)
    ycc = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    kx = max(3, int(0.012 * w * a) | 1)
    for c in (1, 2):                                                          # colour smears sideways
        ycc[..., c] = cv2.blur(ycc[..., c], (kx, 1))
    shift = int(0.004 * w * a) + 1
    ycc[..., 1] = np.roll(ycc[..., 1], shift, axis=1)
    ycc[..., 0] = cv2.GaussianBlur(ycc[..., 0], (0, 0), 0.4 + 0.9 * a)      # softer luma
    out = cv2.cvtColor(np.clip(ycc, 0, 255).astype(np.uint8), cv2.COLOR_YCrCb2BGR).astype(np.float32) / 255.0
    out = out * (1 - 0.12 * a) + 0.03 * a
    line = max(1, int(s / 360))
    out[::line * 2] *= 1.0 - 0.10 * a                                         # scanlines
    t = i / max(1.0, fps)
    band_y = int(((t * 0.13) % 1.0) * (h + 0.2 * h) - 0.1 * h)               # the tracking band crawls down
    bh = max(2, int(0.025 * h))
    r = _rng(i, 61)
    y0, y1 = max(0, band_y), min(h, band_y + bh)
    if y1 > y0:
        out[y0:y1] = np.roll(out[y0:y1], int(r.normal(0, 0.01 * w * a)), axis=1)
        out[y0:y1] += (r.random((y1 - y0, w, 1)).astype(np.float32) - 0.5) * 0.25 * a
    n = r.normal(0, 0.03 * a, (h, w, 1)).astype(np.float32)
    return _u8(out + n)


def glitch(bgr, amount, i=0, fps=30.0):
    """Datamosh-style tears on some frames; strength sets how often and how far."""
    a = float(amount) / 100.0
    r = _rng(i, 71)
    if i and r.random() > 0.15 + 0.6 * a:                                     # most frames stay clean
        return bgr
    h, w = bgr.shape[:2]
    out = bgr.copy()
    sx = int(0.01 * w * a) + 1
    out[..., 2] = np.roll(bgr[..., 2], sx, axis=1)
    out[..., 0] = np.roll(bgr[..., 0], -sx, axis=1)
    for _ in range(int(2 + 8 * a)):
        y = int(r.uniform(0, h))
        hh = int(r.uniform(0.005, 0.05) * h)
        out[y:y + hh] = np.roll(out[y:y + hh], int(r.normal(0, 0.06 * w * a)), axis=1)
    return out


def duotone(bgr, amount, i=0, fps=30.0, lo=(0.32, 0.12, 0.06), hi=(0.70, 0.85, 1.0)):
    f = _f(bgr)
    y = np.clip(f @ LUMA, 0, 1)[..., None]
    y = y * y * (3 - 2 * y)
    tone = np.float32(lo) * (1 - y) + np.float32(hi) * y
    a = float(amount) / 100.0
    return _u8(f * (1 - a) + tone * a)


FUNCS = dict(halation=halation, bloom=bloom, mist=mist, leak=leak, chroma=chroma, letterbox=letterbox,
             shake=shake, weave=weave, flicker=flicker, dust=dust, vhs=vhs, glitch=glitch, duotone=duotone)


# ============================================================================ portrait (background) blur
def bokeh(bgr, radius):
    """Lens-like defocus: a disc kernel (round highlights) at reduced size for speed."""
    if radius < 1:
        return bgr
    h, w = bgr.shape[:2]
    k = max(1, int(radius / 6))
    small = cv2.resize(bgr, (max(4, w // k), max(4, h // k)), interpolation=cv2.INTER_AREA).astype(np.float32)
    r = max(1, int(round(radius / k)))
    disc = np.zeros((2 * r + 1, 2 * r + 1), np.float32)
    cv2.circle(disc, (r, r), r, 1.0, -1, cv2.LINE_AA)
    disc /= disc.sum()
    lin = (small / 255.0) ** 2.2                                             # blur in light, not in gamma
    bl = cv2.filter2D(lin, -1, disc, borderType=cv2.BORDER_REFLECT)
    out = np.clip(bl, 0, 1) ** (1 / 2.2) * 255.0
    return cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.uint8)


def background_blur(bgr, alpha, amount):
    """Keep the subject (alpha 1) sharp; defocus everything else, more with distance from the subject."""
    if amount <= 0 or alpha is None:
        return bgr
    s = _short(bgr)
    rad = float(amount) / 100.0 * 0.03 * s
    far = bokeh(bgr, rad)
    near = bokeh(bgr, rad * 0.4)
    a = np.clip(alpha.astype(np.float32), 0, 1)
    k = max(3, int(0.004 * s) | 1)
    a_s = cv2.GaussianBlur(a, (k, k), 0)
    dist = cv2.distanceTransform(((a_s < 0.5) * 255).astype(np.uint8), cv2.DIST_L2, 3) / (0.15 * s)
    t = np.clip(dist, 0, 1)[..., None]
    bg = near.astype(np.float32) * (1 - t) + far.astype(np.float32) * t
    a3 = a_s[..., None]
    return np.clip(bgr.astype(np.float32) * a3 + bg * (1 - a3), 0, 255).astype(np.uint8)


# ============================================================================ v6.1: one-click tutorial effects
# What colourists and editors teach in long DaVinci Resolve / Lightroom / Snapseed / CapCut tutorials, as sliders:
# Lightroom's new Glow tool (bloom, halation, diffusion, motion, streak), star filters, god rays, lens flares,
# Snapseed's HDR Scape / Drama / Glamour Glow / Tonal Contrast, the Orton effect, Resolve's edge-detect glow,
# day-for-night and bleach bypass, film scratches and CapCut's zoom blur.

def _hi_mask(f, lo=0.72, soft=0.22, div=4):
    """Bright parts only (at low resolution): what lights up in a glow."""
    sm = _lowres(f, div)
    y = sm @ LUMA
    return sm, np.clip((y - lo) / soft, 0, 1) ** 1.6


def _line_kernel(length, angle_deg, decay=3.0):
    """A centred line of light that fades towards its ends - one ray of a star / streak."""
    n = max(3, int(length) | 1)
    k = np.zeros((n, n), np.float32)
    c = n // 2
    a = math.radians(angle_deg)
    for t in range(-c, c + 1):
        x, y = int(round(c + t * math.cos(a))), int(round(c + t * math.sin(a)))
        k[y, x] = math.exp(-decay * abs(t) / max(1, c))
    return k / max(1e-6, k.sum())


from . import light as _L


def _lift(f, add, knee=0.80):
    return _L.finish(f, add, knee)


def _light_in(bgr, long_side=1280):
    f = _f(bgr)
    sm, _s = _L.work(f, long_side)
    return f, sm, min(sm.shape[:2])


def streak(bgr, amount, i=0, fps=30.0):
    """Anamorphic streaks: only the real lights (lamps, headlights, reflections of them) throw a thin blue line."""
    f, sm, short = _light_in(bgr)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    imp, e = _L.light_points(sm, short, level=0.86, most=14)
    src = cv2.GaussianBlur(imp, (0, 0), 1.2) * 6.0
    line = _L.anamorphic(src, sm.shape[1] * (0.04 + 0.10 * a), tint=(1.0, 0.62, 0.30))
    glow = _L.bloom_pyr(e, short, 0.5) * 0.35
    return _L.finish(f, _L.up((line * (0.5 + 0.9 * a) + glow) * a, h, w))


def star(bgr, amount, i=0, fps=30.0, points=6):
    """Star filter: like a real glass star filter - hair-thin rays from the real lights only, longer for brighter
    lights, a soft glow around them. Bright walls and sky are left alone."""
    f, sm, short = _light_in(bgr, 1600)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    st, e = _L.star_layer(sm, short, a, points)
    glow = _L.bloom_pyr(e, short, 0.6) * 0.6
    return _L.finish(f, _L.up(st * (0.7 + 0.8 * a) + glow * a, h, w))


def flare(bgr, amount, i=0, fps=30.0):
    """A real-lens flare from the brightest light: starburst, glow, a rainbow halo and aperture-shaped ghosts."""
    f, sm, short = _light_in(bgr, 960)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    e = _L.emission(sm, 0.90, 14.0)
    src = _L.brightest(e)
    if src is None:
        return bgr
    x, y, p = src
    power = min(1.3, 0.3 + p * 0.4)
    lay = _L.flare_layer(sm.shape[0], sm.shape[1], x, y, power)
    pe = np.zeros_like(e)
    cv2.circle(pe, (int(x), int(y)), max(2, int(short * 0.005)), (1.0, 1.0, 1.0), -1)
    burst = _L._conv_fft(pe, _L.ray_kernel(int(short * 0.16), 8, 12.0, 0.14, 0.55)) * 0.35 * power
    glow = _L.bloom_pyr(e, short, 0.9) * 0.5
    return _L.finish(f, _L.up((lay + burst + glow) * a, h, w))


def rays(bgr, amount, i=0, fps=30.0):
    """God rays: light pouring out of the sun (or the brightest light), cut into shafts by whatever is in front."""
    f, sm, short = _light_in(bgr, 640)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    e = _L.emission(sm, 0.86, 12.0)
    src = _L.brightest(e)
    if src is None:
        return bgr
    x, y, _p = src
    yy, xx = np.ogrid[0:sm.shape[0], 0:sm.shape[1]]
    near = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * (short * 0.22) ** 2)).astype(np.float32)
    r = _L.radial(e * near[..., None], x, y, 0.7 + 1.6 * a, n=48)
    r = r * np.float32([0.55, 0.85, 1.0]) * (1.4 + 2.6 * a)
    return _L.finish(f, _L.up(r * a, h, w))


def motion_glow(bgr, amount, i=0, fps=30.0):
    """Lightroom's 'Motion' glow: the highlights smear in one direction, like a long exposure."""
    f, sm, short = _light_in(bgr, 960)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    e = _L.emission(sm, 0.80, 10.0) * (0.3 + 0.7 * _L.pointness(sm, short * 0.015))[..., None]
    L = max(9, int(short * (0.12 + 0.20 * a)))
    out = cv2.filter2D(e, -1, _line_kernel(L, 20, 1.6)) * (1.2 + 1.6 * a)
    return _L.finish(f, _L.up(out * a, h, w))


def orton(bgr, amount, i=0, fps=30.0):
    """The Orton effect: a bright, dreamy copy multiplied back in - glowing, painterly landscapes, same exposure."""
    f = _f(bgr)
    a = float(amount) / 100.0
    short = _short(f)
    l1 = 1 - (1 - f) ** 2
    l2 = _L.blur(l1, short * 0.012)
    out = l1 * (0.15 + 0.85 * l2)
    y0, y1 = float((f @ LUMA).mean()), float((out @ LUMA).mean())
    out = out * (y0 / max(1e-3, y1)) ** 0.6
    y = out @ LUMA
    out = y[..., None] + (out - y[..., None]) * 1.12
    return _u8(f * (1 - a) + out * a)


def glamour(bgr, amount, i=0, fps=30.0):
    """Diffusion glow (a Pro-Mist / Glimmerglass filter): highlights bloom softly into the frame, contrast relaxes a
    touch, skin and paint look smoother, sharp detail stays underneath."""
    f = _f(bgr)
    a = float(amount) / 100.0
    lin = _L.to_lin(f)
    short = _short(f)
    hi = lin * np.clip((lin @ _L.LUMA - 0.12) / 0.5, 0, 1)[..., None]
    halo = _L.blur(hi, short * 0.006) * 0.55 + _L.blur(hi, short * 0.025) * 0.45
    out = lin * (1 - 0.18 * a) + halo * (0.55 * a) + 0.004 * a        # light spreads, blacks lift a hair
    out = _L.to_srgb(out) * np.float32([1 - 0.03 * a, 1.0, 1 + 0.03 * a])
    return _u8(f * (1 - a) + np.clip(out, 0, 1) * a)


def hdr(bgr, amount, i=0, fps=30.0):
    """Snapseed's HDR Scape: local tone mapping - shadows open, skies hold, detail everywhere."""
    a = float(amount) / 100.0
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    L = lab[..., 0]
    tiles = max(2, int(round(8 * max(bgr.shape[:2]) / 1920)))
    cl = cv2.createCLAHE(clipLimit=1.5 + 2.5 * a, tileGridSize=(tiles, max(2, tiles * 9 // 16)))
    L2 = cl.apply(L).astype(np.float32)
    Lf = L.astype(np.float32)
    detail = Lf - cv2.GaussianBlur(Lf, (0, 0), max(1.0, _short(bgr) * 0.006))
    L3 = Lf * (1 - a * 0.85) + L2 * a * 0.85 + detail * 0.9 * a
    lab = lab.astype(np.float32)
    lab[..., 0] = np.clip(L3, 0, 255)
    lab[..., 1:] = 128 + (lab[..., 1:] - 128) * (1 + 0.28 * a)
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def drama(bgr, amount, i=0, fps=30.0):
    """Snapseed's Drama: gritty local contrast, muted colour, darker surroundings."""
    f = _f(bgr)
    a = float(amount) / 100.0
    y = f @ LUMA
    big = cv2.GaussianBlur(y, (0, 0), max(2.0, _short(f) * 0.03))
    loc = (y - big)
    y2 = np.clip(y + loc * 2.2 * a, 0, 1)
    out = f + (y2 - y)[..., None]
    gy = out @ LUMA
    out = gy[..., None] + (out - gy[..., None]) * (1 - 0.45 * a)
    hh, ww = y.shape
    yy, xx = np.ogrid[0:hh, 0:ww]
    vig = 1 - 0.35 * a * np.clip(((xx - ww / 2) / ww) ** 2 * 2.2 + ((yy - hh / 2) / hh) ** 2 * 2.2, 0, 1)
    return _u8(out * vig[..., None].astype(np.float32))


def tonal(bgr, amount, i=0, fps=30.0):
    """Snapseed's Tonal Contrast: detail lifted in fine, middle and broad bands."""
    f = _f(bgr)
    a = float(amount) / 100.0
    y = f @ LUMA
    s = _short(f)
    boost = np.zeros_like(y)
    for frac, wgt in ((0.002, 0.9), (0.008, 0.7), (0.025, 0.45)):
        boost += (y - cv2.GaussianBlur(y, (0, 0), max(0.8, s * frac))) * wgt
    return _u8(f + (boost * 1.6 * a)[..., None])


def edge_glow(bgr, amount, i=0, fps=30.0):
    """Resolve's edge-detect glow: outlines light up in their own colours over a darkened picture."""
    f = _f(bgr)
    a = float(amount) / 100.0
    sm = _lowres(f, 2)
    y = cv2.GaussianBlur(sm @ LUMA, (0, 0), 1.0)
    gx, gy = cv2.Sobel(y, cv2.CV_32F, 1, 0), cv2.Sobel(y, cv2.CV_32F, 0, 1)
    mag = np.sqrt(gx * gx + gy * gy)
    e = np.clip((mag - np.percentile(mag, 70)) * 3.0, 0, 1) ** 1.3       # only the strongest outlines
    col = sm / np.maximum(1e-3, sm.max(axis=2, keepdims=True))          # the pixel's hue at full brightness
    edges = col * e[..., None]
    glow = cv2.GaussianBlur(edges, (0, 0), 3.0) * 0.9 + edges * 0.6
    base = f * (1 - 0.7 * a)
    return _u8(_screen(base, _up(glow, f) * a))


def day_night(bgr, amount, i=0, fps=30.0):
    """Day for night, as cinematographers do it: about three stops under, the bright sky pulled down hardest, colour
    drained into cool moonlight, deep (never grey) blacks, and the real lights left burning warm."""
    f = _f(bgr)
    a = float(amount) / 100.0
    lin = _L.to_lin(f)
    y = lin @ _L.LUMA
    mono = lin * 0.25 + y[..., None] * 0.75
    night = mono * 0.13 / (1.0 + mono * 2.6)                            # highlights (the sky) compress the most
    night = night * np.float32([1.95, 1.18, 0.58])                      # moonlight blue
    hh = f.shape[0]
    night = night * (0.45 + 0.55 * np.clip(np.arange(hh, dtype=np.float32) / (hh * 0.7), 0, 1))[:, None, None]  # grad ND
    hot = (np.clip((f.max(axis=2) - 0.92) / 0.08, 0, 1) ** 2 * _L.pointness(f, _short(f) * 0.01))[..., None]
    night = night + lin * hot * np.float32([0.45, 0.75, 1.05])
    out = _L.to_srgb(night)
    out = np.clip((out - 0.015) * 1.12, 0, 1) ** 1.08                   # deep blacks, a little contrast
    return _u8(f * (1 - a) + out * a)


def bleach(bgr, amount, i=0, fps=30.0):
    """Bleach bypass: silver retained - muted colour, hard contrast, bright metallic highlights."""
    f = _f(bgr)
    a = float(amount) / 100.0
    y = (f @ LUMA)[..., None]
    ov = np.where(f < 0.5, 2 * f * y, 1 - 2 * (1 - f) * (1 - y))        # overlay with its own luminance
    return _u8(f * (1 - a) + ov * a)


def scratches(bgr, amount, i=0, fps=30.0):
    """Film scratches: thin vertical lines that jump from frame to frame."""
    out = bgr.copy()
    h, w = out.shape[:2]
    r = _rng(i, 41)
    n = int(1 + float(amount) / 100.0 * 5)
    for _ in range(n):
        if r.random() < 0.55:
            continue
        x = int(r.uniform(0.05, 0.95) * w)
        y0, y1 = int(r.uniform(0, 0.4) * h), int(r.uniform(0.6, 1.0) * h)
        c = 235 if r.random() < 0.7 else 25
        cv2.line(out, (x, y0), (x + int(r.normal(0, 3)), y1), (c, c, c), max(1, w // 1600), cv2.LINE_AA)
    return out


def zoom_blur(bgr, amount, i=0, fps=30.0):
    """CapCut's zoom blur: the picture rushes out from the centre."""
    f = _f(bgr)
    h, w = f.shape[:2]
    sm = _lowres(f, 2)
    hh, ww = sm.shape[:2]
    acc = np.zeros_like(sm)
    n = 16
    reach = 0.12 * float(amount) / 100.0
    for j in range(n):
        sc = 1.0 + reach * j / n
        M = cv2.getRotationMatrix2D((ww / 2, hh / 2), 0, sc)
        acc += cv2.warpAffine(sm, M, (ww, hh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    acc /= n
    # keep the centre sharp, blur more towards the edges
    yy, xx = np.ogrid[0:h, 0:w]
    m = np.clip((((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) ** 0.5 * 1.2 - 0.15, 0, 1)[..., None]
    return _u8(f * (1 - m) + _up(acc, f) * m)


_NEW = [
    ("star",       "Star filter",     "Glow",   False, "Every point light grows sharp rays - make streetlights, candles and reflections shine."),
    ("streak",     "Anamorphic streak", "Glow", False, "Bright lights stretch into long blue streaks, like a cinema anamorphic lens."),
    ("flare",      "Lens flare",      "Glow",   False, "A real-lens flare from the brightest light: glow, halo ring and coloured ghosts."),
    ("rays",       "God rays",        "Glow",   False, "Shafts of light streaming out of the sun, a window or a lamp."),
    ("motion_glow", "Motion glow",    "Glow",   False, "Highlights smear in one direction, like a long exposure (Lightroom's Motion glow)."),
    ("orton",      "Orton dream",     "Glow",   False, "A blurred, brighter copy blended in: glowing, painterly landscapes."),
    ("glamour",    "Glamour glow",    "Glow",   False, "Soft, luminous skin and highlights, slightly warmer - for portraits."),
    ("hdr",        "HDR scape",       "Detail", False, "Local tone mapping: shadows open, skies keep their detail, everything pops."),
    ("drama",      "Drama",           "Detail", False, "Gritty local contrast with muted colour and darker edges."),
    ("tonal",      "Tonal contrast",  "Detail", False, "Lifts detail in fine, middle and broad bands - texture without halos."),
    ("edge_glow",  "Edge glow",       "Style",  False, "Outlines light up in their own colours over a darkened picture."),
    ("day_night",  "Day for night",   "Style",  False, "Turns a daytime shot into moonlit night - the classic film trick."),
    ("bleach",     "Bleach bypass",   "Style",  False, "Muted colour, hard contrast, silvery highlights - war films and thrillers."),
    ("scratches",  "Scratches",       "Film",   True,  "Thin vertical scratches that jump between frames, like a worn print."),
    ("zoom_blur",  "Zoom blur",       "Lens",   False, "The picture rushes out from the centre - CapCut's impact zoom."),
]
EFFECTS.extend(_NEW)
KEYS[:] = [e[0] for e in EFFECTS]
LABELS.update({e[0]: e[1] for e in _NEW})
HELP.update({e[0]: e[4] for e in _NEW})
VIDEO_ONLY.update(e[0] for e in _NEW if e[3])
FUNCS.update(star=star, streak=streak, flare=flare, rays=rays, motion_glow=motion_glow, orton=orton,
             glamour=glamour, hdr=hdr, drama=drama, tonal=tonal, edge_glow=edge_glow, day_night=day_night,
             bleach=bleach, scratches=scratches, zoom_blur=zoom_blur)
# where they sit in the stack: detail and style before light, light before film texture
_i = ORDER.index("halation")
ORDER[_i:_i] = ["hdr", "tonal", "drama", "day_night", "bleach", "edge_glow", "zoom_blur"]
_i = ORDER.index("leak")
ORDER[_i:_i] = ["glamour", "orton", "rays", "motion_glow", "streak", "star", "flare"]
_i = ORDER.index("dust")
ORDER[_i:_i] = ["scratches"]

# Textures (textures.py): overlays like the packs editors trade online, made here; after light, before film grain
from . import textures as _TX  # noqa: E402
EFFECTS.extend(_TX.EFFECTS)
KEYS[:] = [e[0] for e in EFFECTS]
LABELS.update({e[0]: e[1] for e in _TX.EFFECTS})
HELP.update({e[0]: e[4] for e in _TX.EFFECTS})
VIDEO_ONLY.update(e[0] for e in _TX.EFFECTS if e[3])
FUNCS.update(_TX.FUNCS)
_i = ORDER.index("grain")
ORDER[_i:_i] = _TX.ORDER

# Creative effects (creative.py): collage, pixel art, colour splash, highlights only, mirror, beat zoom and flash
from . import creative as _CR  # noqa: E402
EFFECTS.extend(_CR.EFFECTS)
KEYS[:] = [e[0] for e in EFFECTS]
LABELS.update({e[0]: e[1] for e in _CR.EFFECTS})
HELP.update({e[0]: e[4] for e in _CR.EFFECTS})
VIDEO_ONLY.update(e[0] for e in _CR.EFFECTS if e[3])
FUNCS.update(_CR.FUNCS)
_i = ORDER.index("hdr")
ORDER[_i:_i] = _CR.ORDER_EARLY
_i = ORDER.index("letterbox")
ORDER[_i:_i] = _CR.ORDER_LATE

# Pro effects and effect settings (fx_pro.py): rebuilt light, lens and motion effects, new ones, and per-effect
# settings stored as "key.setting" in the same dict (older versions ignore them)
from . import fx_pro as _PRO  # noqa: E402
PFUNCS = dict(_PRO.REPLACE)
PFUNCS.update(_PRO.NEW_FUNCS)


def _flare_p(bgr, amount, i, fps, p):
    """Lens flare with Light from: the brightest light (as before) or a spot you pick."""
    if p("src") < 0.5:
        return flare(bgr, amount, i, fps)
    f, sm, short = _light_in(bgr, 960)
    h, w = f.shape[:2]
    a = float(amount) / 100.0
    e = _L.emission(sm, 0.90, 14.0)
    x, y, power = p("x") / 100.0 * sm.shape[1], p("y") / 100.0 * sm.shape[0], 0.85
    lay = _L.flare_layer(sm.shape[0], sm.shape[1], x, y, power)
    pe = np.zeros_like(e)
    cv2.circle(pe, (int(x), int(y)), max(2, int(short * 0.005)), (1.0, 1.0, 1.0), -1)
    burst = _L._conv_fft(pe, _L.ray_kernel(int(short * 0.16), 8, 12.0, 0.14, 0.55)) * 0.35 * power
    glow = _L.bloom_pyr(pe * 2.0, short, 0.9) * 0.5
    return _L.finish(f, _L.up((lay + burst + glow) * a, h, w))


PFUNCS["flare"] = _flare_p
PFUNCS["pulse"] = lambda bgr, a, i, fps, p: _CR.pulse(bgr, a, i * p("bpm") / _CR.BPM, fps)
PFUNCS["flash"] = lambda bgr, a, i, fps, p: _CR.flash(bgr, a, i * p("bpm") / _CR.BPM, fps)
EFFECTS.extend(_PRO.NEW)
KEYS[:] = [e[0] for e in EFFECTS]
LABELS.update({e[0]: e[1] for e in _PRO.NEW})
HELP.update({e[0]: e[4] for e in _PRO.NEW})
VIDEO_ONLY.update(e[0] for e in _PRO.NEW if e[3])
for _pk, _pf in PFUNCS.items():                     # plain calls (old code paths) still work, with default settings
    FUNCS[_pk] = (lambda f, key: lambda bgr, a, i=0, fps=30.0: f(bgr, a, i, fps, _PRO.P({}, key)))(_pf, _pk)
for _pk, _before in _PRO.NEW_ORDER:
    ORDER.insert(ORDER.index(_before), _pk)
# keep each group together in the panels: new effects sit with their group, Motion after Lens
_GORDER = []
for _e in EFFECTS:
    if _e[2] not in _GORDER:
        _GORDER.append(_e[2])
_GORDER.remove("Motion")
_GORDER.insert(_GORDER.index("Lens") + 1, "Motion")
EFFECTS.sort(key=lambda e: _GORDER.index(e[2]))
KEYS[:] = [e[0] for e in EFFECTS]
PARAMS = _PRO.PARAMS
