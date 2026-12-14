"""Textures: overlays laid over the picture, the packs editors trade online (liquid marble, coloured noise, light
streaks, glitter, halftone, glitches, film burn, paper, prism, scan lines) - made here, so nothing is downloaded and
nothing has a licence attached.

Each texture is one Effects slider (0..100 = how strongly it shows). Every one is built at a small size, moves on
every video frame (photos get frame 0), and is blended the way a designer would blend that pack:
  screen     - light on black (streaks, glitter, prism, burn, glitches): only adds light
  soft light - tone and colour (marble, colour noise): keeps the picture's own contrast
  multiply   - ink and paper (halftone, paper): only darkens
Speed: each texture is drawn at about 480 px on the long side and scaled up (all are soft or pattern-like), then
blended once at full size; about 10-25 ms for a 1080p frame.
"""
import math

import cv2
import numpy as np

SMALL = 480                 # long side of the generated texture


def _f(bgr):
    return bgr.astype(np.float32) * (1.0 / 255.0)


def _u8(f):
    return np.clip(f * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _small_size(h, w):
    k = SMALL / float(max(h, w))
    return max(8, int(round(w * k))), max(8, int(round(h * k)))


def _rng(i, salt):
    return np.random.default_rng((int(i) * 7919 + salt) & 0x7FFFFFFF)


def _noise(sw, sh, cells, seed, t=0.0, drift=(0.0, 0.0)):
    """Smooth value noise (0..1) of about `cells` blobs across: random grid, bicubic upscale, slowly drifting."""
    r = np.random.default_rng(seed)
    gw, gh = cells + 3, max(2, int(cells * sh / max(1, sw))) + 3
    g = r.random((gh, gw)).astype(np.float32)
    big = cv2.resize(g, (sw * (gw - 1) // cells + sw, sh * (gh - 1) // max(1, gh - 3) + sh), interpolation=cv2.INTER_CUBIC)
    ox = int((drift[0] * t) % max(1, big.shape[1] - sw))
    oy = int((drift[1] * t) % max(1, big.shape[0] - sh))
    return np.clip(big[oy:oy + sh, ox:ox + sw], 0, 1)


def _fbm(sw, sh, seed, t=0.0, octaves=4, base=4, drift=(6.0, 3.0)):
    acc = np.zeros((sh, sw), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        acc += amp * _noise(sw, sh, base * 2 ** o, seed + 17 * o, t * (1 + o * 0.6), drift)
        tot += amp
        amp *= 0.5
    return acc / tot


def _up(small, h, w):
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


# ----------------------------------------------------------------------------- blends
def _screen(f, layer, k):
    return f + (1.0 - f) * layer * k


def _soft_light(f, layer, k):
    # Pegtop soft light: smooth, never clips
    s = (1.0 - 2.0 * layer) * f * f + 2.0 * layer * f
    return f + (s - f) * k


def _multiply(f, layer, k):
    return f * (1.0 - k + k * layer)


# ----------------------------------------------------------------------------- the textures
def marble(bgr, amount, i=0, fps=30.0):
    """Liquid marble: swirling veins of deep green, cream and ink, poured over the picture."""
    h, w = bgr.shape[:2]
    sw, sh = _small_size(h, w)
    t = i / max(1.0, fps)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    q = _fbm(sw, sh, 11, t * 0.6, base=3)
    r = _fbm(sw, sh, 29, t * 0.4, base=3)
    v = np.sin((xx / sw * 3.0 + yy / sh * 1.5 + 4.0 * q + 2.5 * r) * math.pi * 2.2 + t * 0.4)
    v = (v * 0.5 + 0.5).astype(np.float32)
    vein = np.clip((v - 0.82) / 0.12, 0, 1)                       # thin bright veins
    ink = np.clip((0.22 - v) / 0.2, 0, 1)                         # dark pools
    deep, cream, black = np.float32([0.22, 0.42, 0.10]), np.float32([0.86, 0.93, 0.96]), np.float32([0.05, 0.08, 0.06])
    col = deep[None, None, :] * (1 - vein - ink)[..., None] + cream * vein[..., None] + black * ink[..., None]
    lay = _up(col, h, w)
    k = 0.85 * float(amount) / 100.0
    return _u8(_soft_light(_f(bgr), lay, k))


def colour_noise(bgr, amount, i=0, fps=30.0):
    """Coloured noise: big soft clouds of colour plus fine chroma grain - the moody fog over a photo."""
    h, w = bgr.shape[:2]
    sw, sh = _small_size(h, w)
    t = i / max(1.0, fps)
    clouds = np.stack([_noise(sw, sh, 3, 101 + c, t, (5.0, 2.0)) for c in range(3)], -1)
    clouds = (clouds - clouds.mean()) * 1.6 + 0.5
    grain = _rng(i, 5).normal(0.5, 0.18, (h // 2, w // 2, 3)).astype(np.float32)
    lay = np.clip(_up(clouds, h, w) * 0.75 + _up(grain, h, w) * 0.25, 0, 1)
    k = 0.9 * float(amount) / 100.0
    return _u8(_soft_light(_f(bgr), lay, k))


def light_streaks(bgr, amount, i=0, fps=30.0):
    """Light streaks: thin rainbow beams crossing the frame diagonally and sliding slowly, like light through glass."""
    h, w = bgr.shape[:2]
    sw, sh = _small_size(h, w)
    t = i / max(1.0, fps)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    d = (xx / sw - yy / sh * 0.75)                                 # diagonal coordinate
    lay = np.zeros((sh, sw, 3), np.float32)
    r = np.random.default_rng(42)
    for k in range(4):
        pos = r.uniform(-0.3, 0.9) + 0.06 * math.sin(t * 0.5 + k)
        width = r.uniform(0.004, 0.02)
        g = np.exp(-((d - pos) / width) ** 2)
        hue = (d - pos) / (width * 3) * 0.5 + 0.5                  # a spectrum across each beam
        col = np.stack([np.clip(1.5 - abs(hue * 3 - 2.5), 0, 1),  # blue
                        np.clip(1.5 - abs(hue * 3 - 1.5), 0, 1),  # green
                        np.clip(1.5 - abs(hue * 3 - 0.5), 0, 1)], -1)  # red
        fade = np.clip(1.0 - abs(yy / sh - r.uniform(0.3, 0.7)) * 1.6, 0, 1)
        lay += (g * fade)[..., None] * col * r.uniform(0.6, 1.0)
    lay = cv2.GaussianBlur(lay, (0, 0), 1.2)
    return _u8(_screen(_f(bgr), _up(np.clip(lay, 0, 1), h, w), float(amount) / 100.0))


def glitter(bgr, amount, i=0, fps=30.0):
    """Glitter: out-of-focus sparkles (soft discs of blue, lilac and white) that twinkle."""
    h, w = bgr.shape[:2]
    sw, sh = _small_size(h, w)
    t = i / max(1.0, fps)
    lay = np.zeros((sh, sw, 3), np.float32)
    r = np.random.default_rng(7)
    n = 70
    xs, ys = r.uniform(0, sw, n), r.uniform(0, sh, n)
    rad = r.uniform(0.02, 0.07, n) * max(sw, sh)
    cols = np.float32([[1.0, 0.75, 0.55], [0.95, 0.65, 0.85], [1.0, 0.95, 0.9], [0.9, 0.55, 0.45]])
    for k in range(n):
        tw = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * r.uniform(1.0, 3.0) + k))
        c = tuple(float(x) * tw * 0.55 for x in cols[k % 4])
        cv2.circle(lay, (int(xs[k] + 6 * math.sin(t * 0.3 + k)), int(ys[k])), int(rad[k]), c, -1, cv2.LINE_AA)
    lay = cv2.GaussianBlur(lay, (0, 0), 2.0)
    return _u8(_screen(_f(bgr), _up(np.clip(lay, 0, 1), h, w), float(amount) / 100.0))


def halftone(bgr, amount, i=0, fps=30.0):
    """Halftone: the picture printed as ink dots, like a newspaper or a poster."""
    h, w = bgr.shape[:2]
    f = _f(bgr)
    cell = max(4, int(round(min(h, w) / 110)))
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    small = cv2.resize(g, (max(1, w // cell), max(1, h // cell)), interpolation=cv2.INTER_AREA)
    dark = cv2.resize(1.0 - small, (w, h), interpolation=cv2.INTER_NEAREST)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # rotated 45 degree screen, the classic printing angle
    u = ((xx + yy) * 0.7071) % cell - cell / 2
    v = ((xx - yy) * 0.7071) % cell - cell / 2
    dist = np.sqrt(u * u + v * v) / (cell * 0.72)
    dots = np.clip((np.sqrt(dark) - dist) * cell * 0.6, 0, 1)      # 1 where ink
    ink = 1.0 - dots
    return _u8(_multiply(f, ink[..., None], float(amount) / 100.0))


def data_glitch(bgr, amount, i=0, fps=30.0):
    """Glitches: bands of the picture tear sideways and thin lines of coloured pixels flash, changing every frame."""
    h, w = bgr.shape[:2]
    a = float(amount) / 100.0
    r = _rng(i // 2, 77)
    out = bgr.copy()
    for _ in range(int(3 + 9 * a)):
        y = int(r.uniform(0, h))
        bh = int(r.uniform(0.004, 0.03) * h) + 1
        dx = int(r.normal(0, 0.06 * a) * w)
        out[y:y + bh] = np.roll(out[y:y + bh], dx, axis=1)
    f = _f(out)
    lay = np.zeros((h, w, 3), np.float32)
    for _ in range(int(6 + 30 * a)):
        y = int(r.uniform(0, h))
        x0 = int(r.uniform(0, w))
        ln = int(r.uniform(0.05, 0.4) * w)
        c = [(0.2, 0.9, 1.0), (1.0, 0.3, 0.8), (0.3, 1.0, 0.4), (1, 1, 1)][int(r.integers(0, 4))]
        cv2.line(lay, (x0, y), (min(w - 1, x0 + ln), y), c, max(1, h // 540), cv2.LINE_AA)
    return _u8(_screen(f, lay, 0.8 * a))


def film_burn(bgr, amount, i=0, fps=30.0):
    """Film burn: orange and red light flaring in from the edge, like the end of a roll."""
    h, w = bgr.shape[:2]
    sw, sh = _small_size(h, w)
    t = i / max(1.0, fps)
    n = _fbm(sw, sh, 303, t * 1.5, octaves=3, base=2, drift=(14.0, 4.0))
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    edge = np.clip(1.0 - xx / sw * 1.6 + 0.25 * math.sin(t * 0.7), 0, 1) ** 1.6
    heat = np.clip(edge * (0.6 + n) - 0.25, 0, 1)
    col = np.stack([heat ** 2.5 * 0.35, heat ** 1.4 * 0.62, np.clip(heat * 1.25, 0, 1)], -1)
    return _u8(_screen(_f(bgr), _up(col, h, w), float(amount) / 100.0))


def paper(bgr, amount, i=0, fps=30.0):
    """Paper: the picture printed on rough, warm paper - fibres, blotches and a soft darker edge."""
    h, w = bgr.shape[:2]
    sw, sh = _small_size(h, w)
    blot = _fbm(sw, sh, 404, 0.0, octaves=5, base=6)
    r = np.random.default_rng(9)
    fib = cv2.GaussianBlur(r.random((sh, sw)).astype(np.float32), (0, 0), 0.6)
    fib = cv2.filter2D(fib, -1, np.ones((1, 7), np.float32) / 7)    # fibres run one way
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    vig = 1.0 - 0.35 * ((((xx / sw - 0.5) * 2) ** 2 + ((yy / sh - 0.5) * 2) ** 2) * 0.5) ** 1.5
    tone = np.clip(0.78 + 0.16 * blot + 0.08 * fib, 0, 1) * vig
    warm = np.stack([tone * 0.90, tone * 0.97, tone], -1)
    return _u8(_multiply(_f(bgr), _up(warm, h, w), float(amount) / 100.0))


def prism(bgr, amount, i=0, fps=30.0):
    """Prism: a rainbow of refracted light along one side, drifting slowly - shot through a glass prism."""
    h, w = bgr.shape[:2]
    sw, sh = _small_size(h, w)
    t = i / max(1.0, fps)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    c = 0.18 + 0.05 * math.sin(t * 0.6)
    d = (xx / sw - c) + (yy / sh - 0.5) * 0.25
    band = np.exp(-(d / 0.09) ** 2)
    hue = np.clip(d / 0.18 + 0.5, 0, 1)
    col = np.stack([np.clip(1.6 - abs(hue * 4 - 3.4), 0, 1),
                    np.clip(1.6 - abs(hue * 4 - 2.0), 0, 1),
                    np.clip(1.6 - abs(hue * 4 - 0.6), 0, 1)], -1) * band[..., None]
    col = cv2.GaussianBlur(col, (0, 0), 3.0)
    return _u8(_screen(_f(bgr), _up(col, h, w), 0.9 * float(amount) / 100.0))


def scanlines(bgr, amount, i=0, fps=30.0):
    """Scan lines: the fine lines and RGB glow of an old monitor, with a slow rolling band."""
    h, w = bgr.shape[:2]
    f = _f(bgr)
    a = float(amount) / 100.0
    pitch = max(2, h // 360)
    yy = np.arange(h, dtype=np.float32)
    lines = 0.72 + 0.28 * (0.5 + 0.5 * np.cos(yy / pitch * math.pi * 2))
    roll = 1.0 + 0.10 * np.exp(-(((yy / h) - ((i / max(1.0, fps)) * 0.12) % 1.2 + 0.1) / 0.05) ** 2)
    out = f * (1 - a + a * (lines * roll))[:, None, None]
    sub = np.ones((1, w, 3), np.float32)                          # a faint RGB stripe mask across
    xs = np.arange(w) % 3
    for ch in range(3):
        sub[0, :, ch] = np.where(xs == (2 - ch), 1.0, 0.86)
    out = out * (1 - 0.6 * a + 0.6 * a * sub)
    return _u8(out * (1 + 0.12 * a))


# key, label, group, video-only, help (fx.EFFECTS format)
EFFECTS = [
    ("tex_marble",  "Liquid marble",  "Texture", False, "Swirling veins of green, cream and ink poured over the picture."),
    ("tex_noise",   "Coloured noise", "Texture", False, "Soft clouds of colour and fine grain - a moody fog over the shot."),
    ("tex_streaks", "Light streaks",  "Texture", False, "Thin rainbow beams crossing the frame, like light through glass."),
    ("tex_glitter", "Glitter",        "Texture", False, "Out-of-focus sparkles that twinkle on top of the picture."),
    ("tex_halftone", "Halftone",      "Texture", False, "The picture printed as ink dots, like a newspaper or a poster."),
    ("tex_glitch",  "Glitches",       "Texture", False, "Bands tear sideways and coloured pixel lines flash, new on every frame."),
    ("tex_burn",    "Film burn",      "Texture", False, "Orange and red light flaring in from the edge, like the end of a film roll."),
    ("tex_paper",   "Paper",          "Texture", False, "Printed on rough, warm paper: fibres, blotches and a darker edge."),
    ("tex_prism",   "Prism",          "Texture", False, "A rainbow of refracted light along one side, as if shot through a prism."),
    ("tex_scan",    "Scan lines",     "Texture", False, "The fine lines and RGB glow of an old monitor."),
]
FUNCS = {"tex_marble": marble, "tex_noise": colour_noise, "tex_streaks": light_streaks, "tex_glitter": glitter,
         "tex_halftone": halftone, "tex_glitch": data_glitch, "tex_burn": film_burn, "tex_paper": paper,
         "tex_prism": prism, "tex_scan": scanlines}
# order inside the effect stack: tone textures first, light on top of them, print/monitor textures last
ORDER = ["tex_marble", "tex_noise", "tex_glitch", "tex_burn", "tex_prism", "tex_streaks", "tex_glitter",
         "tex_halftone", "tex_paper", "tex_scan"]
