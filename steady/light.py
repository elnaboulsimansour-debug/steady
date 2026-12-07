"""Steady's light engine: glows, star filters, streaks, flares and rays done the way light behaves.

The old effects screened a blurred copy of "the bright parts" over the picture. On real photos that turns a lit
building into a white smear and a city at night into a blob. This module works like a camera and a lens:

  1. the picture goes to linear light (what the sensor saw);
  2. near-white pixels are treated as the much brighter lights they were before the camera clipped them
     (a streetlight is not "white", it is 20x brighter than white) - this is what makes glows look real;
  3. for star filters and streaks only *point* lights count (much brighter than what is around them), so a lit
     facade or a bright sky does not smear;
  4. the light is spread by a lens-like kernel (star / streak / bloom / ghosts), energy-conserving;
  5. it is added in linear light and the result is rolled off with a soft filmic shoulder instead of clipping,
     so cores go white and colours stay rich around them.

Everything heavy runs at a reduced working size and is scaled back, so 4K photos and 1080p video stay fast.
"""
import functools
import math

import cv2
import numpy as np

LUMA = np.float32([0.0722, 0.7152, 0.2126])        # BGR, linear light (Rec.709)

try:
    from scipy import fft as _fft

    def _lfilter(*a, **k):                           # scipy.signal costs ~0.4 s to import: only when a streak is drawn
        from scipy.signal import lfilter
        return lfilter(*a, **k)

    def _rfft2(a, s):
        return _fft.rfft2(a, s=s, workers=-1)

    def _irfft2(a, s):
        return _fft.irfft2(a, s=s, workers=-1)
except Exception:                                    # noqa
    _lfilter = None

    def _rfft2(a, s):
        return np.fft.rfft2(a, s=s)

    def _irfft2(a, s):
        return np.fft.irfft2(a, s=s)


# ====================================================================== colour space
def to_lin(f):
    """sRGB-ish float (0..1) -> linear light."""
    return np.power(np.clip(f, 0, 1), 2.2, dtype=np.float32)


def to_srgb(x):
    return np.power(np.clip(x, 0, None), 1 / 2.2, dtype=np.float32)


def shoulder(x, knee=0.80):
    """Hue-preserving soft roll-off above `knee` (linear light): nothing below the knee changes, light above it
    compresses smoothly towards white instead of clipping into flat colour blocks."""
    m = x.max(axis=2, keepdims=True)
    over = np.maximum(m - knee, 0)
    span = 1.0 - knee
    new_m = np.where(m > knee, knee + span * (1 - np.exp(-over / span)), m)
    out = x * (new_m / np.maximum(m, 1e-6))
    # very hot light also loses its colour, like film: the core of a lamp is white
    heat = np.clip((m - 1.0) / 3.0, 0, 1) ** 0.7
    if heat.max() > 0:
        y = out.max(axis=2, keepdims=True)
        out = out * (1 - heat * 0.75) + y * heat * 0.75
    return out


def finish(f_srgb, add_lin, knee=0.80):
    """Add light (linear) to a picture (sRGB float) and roll it off. Returns uint8 BGR."""
    out = shoulder(to_lin(f_srgb) + add_lin, knee)
    return (np.clip(to_srgb(out), 0, 1) * 255 + 0.5).astype(np.uint8)


# ====================================================================== working size
def work(f, long_side=1280):
    """A downscaled copy for the heavy maths and the factor it was scaled by."""
    h, w = f.shape[:2]
    s = min(1.0, long_side / max(h, w))
    if s >= 0.999:
        return f, 1.0
    return cv2.resize(f, (max(8, int(w * s)), max(8, int(h * s))), interpolation=cv2.INTER_AREA), s


def up(small, h, w):
    if small.shape[0] == h and small.shape[1] == w:
        return small
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def blur(x, sigma):
    """Gaussian blur of any width: wide ones run on a smaller copy (same look, a fraction of the time)."""
    if sigma < 6:
        return cv2.GaussianBlur(x, (0, 0), max(0.3, sigma))
    h, w = x.shape[:2]
    k = max(1, int(sigma / 4))
    sm = cv2.resize(x, (max(4, w // k), max(4, h // k)), interpolation=cv2.INTER_AREA)
    sm = cv2.GaussianBlur(sm, (0, 0), sigma / k)
    return cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR)


# ====================================================================== what counts as light
def emission(f_srgb, threshold=0.72, boost=14.0):
    """Linear light emitted by the bright parts. Pixels near clipping are expanded to the brightness they really
    had (up to 1 + boost times white): a lamp, not a white wall."""
    v = f_srgb.max(axis=2)
    t = np.clip((v - threshold) / max(1e-3, 1.0 - threshold), 0, 1)
    t = t * t * (3 - 2 * t)
    hot = np.clip((v - 0.94) / 0.06, 0, 1) ** 2                   # clipped pixels: the light was brighter
    # ...but only small clipped areas are lights; a whole clipped sky is just a bright sky, not a sun
    short = min(v.shape)
    frac = blur(hot, max(2.0, short * 0.05))
    hot = hot * np.clip(1 - (frac - 0.12) / 0.33, 0, 1)
    gain = t * t * (1.0 + boost * hot)
    lin = to_lin(f_srgb)
    # a clipped light is mostly white in the core but keeps its colour: re-saturate a little
    m = lin.max(axis=2, keepdims=True)
    col = lin / np.maximum(m, 1e-4)
    lin = (col * 0.65 + 0.35) * m
    return lin * gain[..., None]


def compact(e, f_srgb, short, floor=0.25):
    """Emission weighted towards compact lights, so a big bright sky glows a little and a sun or lamp a lot."""
    return e * (floor + (1 - floor) * pointness(f_srgb, short * 0.03))[..., None]


def pointness(f_srgb, scale):
    """1 where a light is much brighter than its surroundings (a lamp, a window, a reflection), 0 on big bright
    areas (a lit wall, the sky). scale: the surrounding size in px."""
    y = to_lin(f_srgb) @ LUMA
    around = blur(y, max(2.0, scale))
    r = y / (around + 0.015)
    p = np.clip((r - 1.6) / 2.4, 0, 1)
    return p * p * (3 - 2 * p)


# ====================================================================== kernels
_KF = {}


def _ker_fft(ker, sh):
    key = (id(ker), sh)
    if key not in _KF:
        if len(_KF) > 12:
            _KF.clear()
        _KF[key] = [_rfft2(ker[..., c] if ker.ndim == 3 else ker, sh) for c in range(3)]
    return _KF[key]


def _good(n):
    """A fast FFT length >= n (products of 2, 3 and 5)."""
    try:
        return _fft.next_fast_len(int(n), real=True)
    except Exception:                                  # noqa
        return int(n)


def _conv_fft(img, ker):
    """Same-size linear convolution of a (h, w, c) image with a (k, k) or (k, k, c) kernel, via FFT (the kernel's
    transform is cached, so a sequence of video frames pays for it once)."""
    h, w = img.shape[:2]
    kh, kw = ker.shape[:2]
    sh = (_good(h + kh - 1), _good(w + kw - 1))
    out = np.empty_like(img)
    oy, ox = kh // 2, kw // 2
    kf = _ker_fft(ker, sh)
    for c in range(img.shape[2]):
        F = _rfft2(img[..., c], sh) * kf[c]
        full = _irfft2(F, sh)
        out[..., c] = full[oy:oy + h, ox:ox + w]
    return out


@functools.lru_cache(maxsize=16)
def star_kernel(length, points=8, angle=0.0, chroma=0.10, thin=0.6):
    """A star filter's point-spread function: sharp rays that fade out, a soft core, a touch of colour at the tips
    (red reaches further than blue, like real diffraction). Energy sums to 1 per channel."""
    L = int(max(8, length))
    n = 2 * L + 1
    yy, xx = np.mgrid[-L:L + 1, -L:L + 1].astype(np.float32)
    r = np.sqrt(xx * xx + yy * yy) + 1e-6
    th = np.arctan2(yy, xx)
    ker = np.zeros((n, n, 3), np.float32)
    n_dirs = points // 2 if points % 2 == 0 else points
    for c, reach in enumerate((1.0 - chroma, 1.0, 1.0 + chroma)):        # B, G, R
        acc = np.zeros((n, n), np.float32)
        for j in range(n_dirs):
            a = math.radians(angle) + j * math.pi / n_dirs
            long_ = 1.0 if (points < 8 or j % 2 == 0) else 0.55        # alternate long and short rays
            # distance from the ray's line, and how far along it
            d = np.abs(-np.sin(a) * xx + np.cos(a) * yy)
            if points % 2 == 1:                                         # odd: rays only go one way
                along = np.cos(a) * xx + np.sin(a) * yy
                d = np.where(along > 0, d, 1e3)
            width = thin + 0.012 * r                                    # rays widen slightly towards the tips
            line = np.exp(-0.5 * (d / width) ** 2)
            fall = np.exp(-r / (L * 0.11 * reach * long_)) + 0.10 * np.exp(-r / (L * 0.42 * reach * long_))
            acc += line * fall * long_
        core = np.exp(-0.5 * (r / 1.4) ** 2) * 6.0 + np.exp(-r / (L * 0.03)) * 2.2 + np.exp(-r / (L * 0.12)) * 0.25
        k = acc + core
        k[r > L] = 0
        ker[..., c] = k / k.sum()
    return ker


def anamorphic(e, length, tint=(1.0, 0.55, 0.22)):
    """Horizontal streaks: each light leaks sideways with an exponential tail (an IIR filter, so any length is
    cheap), thin vertically. e: (h, w, 3) linear light."""
    a = math.exp(-1.0 / max(2.0, length))
    y = e @ LUMA
    y = cv2.GaussianBlur(y, (0, 0), 0.8)
    if _lfilter is not None:
        fwd = _lfilter([1 - a], [1, -a], y, axis=1)
        bwd = _lfilter([1 - a], [1, -a], y[:, ::-1], axis=1)[:, ::-1]
        s = (fwd + bwd).astype(np.float32)
    else:                                                                  # noqa
        s = cv2.GaussianBlur(y, (0, 0), sigmaX=length, sigmaY=0.8)
    s2 = cv2.GaussianBlur(s, (0, 0), sigmaX=1.0, sigmaY=2.2)               # a soft glow either side of the line
    s = s * 0.7 + s2 * 0.6
    return s[..., None] * np.float32(tint)


def bloom_pyr(e, short, spread=1.0):
    """Lens bloom: a sum of glows of growing size (small and bright to wide and faint)."""
    out = np.zeros_like(e)
    for frac, wgt in ((0.004, 0.42), (0.012, 0.28), (0.035, 0.18), (0.09, 0.12)):
        out += blur(e, short * frac * spread) * wgt
    return out


def radial(e, cx, cy, reach, n=40):
    """God rays: light smeared outward from (cx, cy), so whatever blocks it (trees, buildings) casts shafts."""
    h, w = e.shape[:2]
    acc = np.zeros_like(e)
    wsum = 0.0
    for j in range(n):
        k = j / (n - 1)
        sc = 1.0 + reach * k
        M = np.float32([[sc, 0, cx * (1 - sc)], [0, sc, cy * (1 - sc)]])
        # sampling the picture shrunk towards the source = the light pushed outward
        Mi = cv2.invertAffineTransform(M)
        wt = (1 - k) ** 1.5
        acc += cv2.warpAffine(e, Mi, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT) * wt
        wsum += wt
    return acc / wsum


# ====================================================================== lens flare
@functools.lru_cache(maxsize=32)
def aperture(size, sides=6, soft=0.12, ring=0.0, rot=0.3):
    """A soft-edged aperture shape (what a ghost in a real lens flare looks like). Alpha (s, s)."""
    s = max(5, int(size)) | 1
    c = s // 2
    yy, xx = np.mgrid[-c:c + 1, -c:c + 1].astype(np.float32) / max(1, c)
    th = np.arctan2(yy, xx) + rot
    r = np.sqrt(xx * xx + yy * yy)
    if sides >= 3:
        seg = 2 * math.pi / sides
        edge = math.cos(math.pi / sides) / np.cos((th % seg) - seg / 2)
    else:
        edge = np.ones_like(r)
    d = r / edge
    a = np.clip((1 - d) / soft, 0, 1)
    if ring > 0:                                                            # brighter rim
        a = a * (0.35 + 0.65 * np.clip(1 - np.abs(d - 0.9) / 0.12, 0, 1) * ring + (1 - ring) * 0.65)
    return a.astype(np.float32)


def flare_layer(h, w, sx, sy, power, scale=1.0, seed=3):
    """Ghosts along the line from the light through the centre of the frame, a rainbow halo, and a faint wash."""
    lay = np.zeros((h, w, 3), np.float32)
    short = min(h, w)
    cx, cy = w / 2, h / 2
    rng = np.random.default_rng(seed)
    ghosts = [(-0.25, 0.05, (0.9, 0.6, 0.3)), (0.35, 0.03, (0.4, 0.9, 0.6)), (0.62, 0.09, (0.95, 0.55, 0.35)),
              (0.85, 0.045, (0.3, 0.6, 1.0)), (1.15, 0.13, (0.55, 0.85, 0.5)), (1.45, 0.06, (0.95, 0.75, 0.4)),
              (1.8, 0.18, (0.5, 0.4, 0.9)), (2.1, 0.035, (0.9, 0.9, 0.6))]
    for t, r, col in ghosts:
        gx, gy = sx + (cx - sx) * (2 * t), sy + (cy - sy) * (2 * t)
        size = int(short * r * scale * 2)
        if size < 6:
            continue
        a = aperture(size, 6, 0.18 if r > 0.08 else 0.35, ring=0.6 if r > 0.1 else 0.0)
        x0, y0 = int(gx - a.shape[1] / 2), int(gy - a.shape[0] / 2)
        x1, y1 = max(0, x0), max(0, y0)
        x2, y2 = min(w, x0 + a.shape[1]), min(h, y0 + a.shape[0])
        if x2 <= x1 or y2 <= y1:
            continue
        sub = a[y1 - y0:y2 - y0, x1 - x0:x2 - x0]
        lay[y1:y2, x1:x2] += sub[..., None] * np.float32(col) * (0.05 + 0.04 * rng.random()) * (0.4 / max(0.15, r)) ** 0.5
    lay = cv2.GaussianBlur(lay, (0, 0), max(1.0, short * 0.003))
    # a thin rainbow ring around the light (the "halo" of a real flare)
    yy, xx = np.ogrid[0:h, 0:w]
    d = np.sqrt((xx - sx) ** 2 + (yy - sy) ** 2) / (short * 0.42 * scale)
    for c, off in enumerate((-0.03, 0.0, 0.03)):
        lay[..., c] += np.exp(-((d - 1 - off) / 0.025) ** 2).astype(np.float32) * 0.035
    # a broad, faint veil (lowers contrast like a real flare)
    lay += np.exp(-(d * 1.4) ** 2)[..., None].astype(np.float32) * np.float32([0.10, 0.12, 0.14])
    return lay * power


def brightest(e_small, min_level=0.5):
    """(x, y, power) of the strongest light blob in a small emission map, or None."""
    y = e_small @ LUMA
    if y.max() < 1e-4:
        return None
    b = cv2.GaussianBlur(y, (0, 0), max(1.5, min(y.shape) * 0.02))
    yy, xx = np.unravel_index(int(np.argmax(b)), b.shape)
    p = float(b[yy, xx])
    if p < min_level * 0.05:
        return None
    return xx, yy, p


# ====================================================================== point lights (for star filters)
@functools.lru_cache(maxsize=16)
def ray_kernel(length, points=8, angle=0.0, chroma=0.08, thin=0.65):
    """Star rays with a peak of 1 (not energy-normalised): convolved with one impulse per light, every light gets
    the same crisp star, scaled by how strong the light is."""
    L = int(max(8, length))
    n = 2 * L + 1
    yy, xx = np.mgrid[-L:L + 1, -L:L + 1].astype(np.float32)
    r = np.sqrt(xx * xx + yy * yy) + 1e-6
    ker = np.zeros((n, n, 3), np.float32)
    n_dirs = points // 2
    for c, reach in enumerate((1.0 - chroma, 1.0, 1.0 + chroma)):        # B, G, R: red rays reach further
        acc = np.zeros((n, n), np.float32)
        for j in range(n_dirs):
            a = math.radians(angle) + j * math.pi / n_dirs
            long_ = 1.0 if (points < 8 or j % 2 == 0) else 0.5
            d = np.abs(-np.sin(a) * xx + np.cos(a) * yy)
            width = thin + 0.010 * r
            line = np.exp(-0.5 * (d / width) ** 2) * (thin / width)
            Lr = L * reach * long_
            fall = np.exp(-r / (Lr * 0.22)) * 0.85 + 0.15 * np.exp(-r / (Lr * 0.55))
            fall *= np.clip(1 - r / Lr, 0, 1) ** 0.5
            acc = np.maximum(acc, line * fall * (1.0 if long_ == 1.0 else 0.75))
        core = np.exp(-0.5 * (r / 2.0) ** 2) + 0.35 * np.exp(-r / (L * 0.05))
        ker[..., c] = np.clip(acc + core, 0, None)
    return ker


def light_points(sm, short, level=0.80, most=32):
    """One impulse per point light (its colour and strength), from a working-size picture.
    Only the real lights count - near-clipped and much brighter than their surroundings - and only the strongest
    `most` of them, spaced apart, so a lit facade gives a few lamps their stars instead of a hundred. Strength grows
    with brightness and (gently) with size. Soft thresholds: lights fade in and out instead of popping in video."""
    e = emission(sm, level, 16.0)
    pt = pointness(sm, short * 0.012)
    ey = (e @ LUMA) * pt
    sm_e = cv2.GaussianBlur(ey, (0, 0), 1.5)
    k = max(5, int(short * 0.022) | 1)                                   # neighbouring peaks merge into one light
    peak = (sm_e >= cv2.dilate(sm_e, np.ones((k, k), np.uint8))) & (sm_e > 1e-3)
    kb = max(3, int(short * 0.008) | 1)
    energy = cv2.boxFilter(ey, -1, (kb * 2 + 1, kb * 2 + 1), normalize=False)
    power = np.sqrt(np.maximum(energy, 0))
    ys, xs = np.nonzero(peak)
    imp = np.zeros_like(sm)
    if not len(ys):
        return imp, e * pt[..., None]
    pw = power[ys, xs]
    order = np.argsort(-pw)
    ref = float(pw[order[min(len(order) - 1, max(1, most // 5))]])     # a typical strong light, not the single brightest
    cut = float(pw[order[min(len(order) - 1, most)]]) if len(order) > most else 0.0
    w = np.clip(pw / max(ref, 1e-4), 0, 1.35) ** 0.7
    w *= np.clip((pw - cut) / max(1e-4, 0.35 * (ref - cut)), 0, 1)       # past the strongest `most`: fade out
    w *= np.clip((pw / max(ref, 1e-4) - 0.10) / 0.20, 0, 1)              # much weaker than the strong ones: fade out
    col = cv2.GaussianBlur(e, (0, 0), 1.5)[ys, xs]
    col = col / np.maximum(col.max(axis=1, keepdims=True), 1e-4)
    col = col * 0.5 + 0.5                                                # mostly white, tinted by the light
    imp[ys, xs] = col * w[:, None]
    return imp, e * pt[..., None]


# ====================================================================== pro star filter
@functools.lru_cache(maxsize=24)
def fine_star(length, points=6, angle=15.0, chroma=0.06):
    """A real star-filter point-spread: hair-thin rays (sub-pixel core, soft skirt) that fade smoothly to nothing,
    a faint diffraction tint towards the tips and no cartoon core. Peak 1."""
    L = int(max(6, length))
    n = 2 * L + 1
    yy, xx = np.mgrid[-L:L + 1, -L:L + 1].astype(np.float32)
    r = np.sqrt(xx * xx + yy * yy) + 1e-6
    ker = np.zeros((n, n, 3), np.float32)
    n_dirs = points // 2
    for c, reach in enumerate((1.0 - chroma, 1.0, 1.0 + chroma)):
        acc = np.zeros((n, n), np.float32)
        for j in range(n_dirs):
            a = math.radians(angle) + j * math.pi / n_dirs
            d = np.abs(-np.sin(a) * xx + np.cos(a) * yy)
            line = np.exp(-0.5 * (d / 0.42) ** 2) * 0.8 + np.exp(-0.5 * (d / 1.4) ** 2) * 0.12
            fall = np.exp(-r / (L * 0.16 * reach)) * np.clip(1 - r / (L * reach), 0, 1) ** 1.5
            acc = np.maximum(acc, line * fall)
        core = np.exp(-0.5 * (r / 1.1) ** 2) * 0.6
        ker[..., c] = acc + core
    return ker


def star_layer(sm, short, amount, points=6, most=40):
    """Stars on the real lights only, sized by how bright each light is (three tiers, like a real filter where a
    strong lamp throws long rays and a faint one only a glint)."""
    imp, e = light_points(sm, short, level=0.82, most=most)
    w = imp.max(axis=2)
    out = np.zeros_like(sm)
    base = short * (0.03 + 0.07 * amount)
    for lo, hi, scale in ((0.62, 9.0, 1.0), (0.30, 0.62, 0.62), (0.0, 0.30, 0.36)):
        m = ((w > lo) & (w <= hi))[..., None]
        if not m.any():
            continue
        out += _conv_fft(imp * m, fine_star(int(base * scale), points))
    return out, e
