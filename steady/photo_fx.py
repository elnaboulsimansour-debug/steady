"""The second half of the develop engine: everything Lightroom and Snapseed have beyond basic tone.

All functions take and return BGR uint8 and never modify their input. Each one is covered by tests_photo2.py.

  texture / dehaze           - frequency-split local contrast; dark-channel haze removal
  colour grading (3-way)     - shadows / midtones / highlights hue, saturation, luminance
  lens                       - vignette correction, barrel/pincushion distortion, chromatic aberration
  perspective                - vertical / horizontal keystone, like Lightroom Transform
  grain                      - film grain with size and roughness (not just noise)
  healing                    - inpaint under a brush stroke (cv2 Telea; LaMa when its model is present)
  red-eye                    - desaturate + darken the red channel in a circle
  selective points           - Snapseed-style control points: a soft disc of local adjustment
  local masks                - linear gradient, radial, brush, luminance range, colour range,
                               each with its own set of adjustments
  lens blur                  - depth-of-field fake with a focus band
  glow / HDR / drama         - the Snapseed "looks" that are effects, not grades
  frames                     - plain, thin, film, polaroid
"""
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from .grade import Grade, apply_grade


# ===================================================================== dataclasses
@dataclass
class Effects:
    texture: float = 0.0         # -100..100
    dehaze: float = 0.0          # -100..100
    grain: float = 0.0           # 0..100
    grain_size: float = 25.0     # 0..100
    glow: float = 0.0            # 0..100
    hdr: float = 0.0             # 0..100
    drama: float = 0.0           # 0..100
    lens_blur: float = 0.0       # 0..100
    blur_focus: float = 0.5      # 0..1  (vertical position of the sharp band)
    blur_band: float = 0.25      # 0..1  (height of the sharp band)
    blur_radial: bool = False
    frame: str = "none"          # none | thin | plain | film | polaroid
    frame_colour: str = "#ffffff"
    extra: dict = field(default_factory=dict)       # fx.py effects (halation, mist, leak, ...) {key: 0..100}
    bg_blur: float = 0.0         # portrait mode: background defocus 0..100
    bg_points: list = field(default_factory=list)   # clicks on the subject [(x, y, positive)]
    look: str = ""               # the Steady Look applied (looks.py), for the browser
    look_s: float = 100.0

    def active(self):
        from . import fx as _FX
        return any(abs(v) > 1e-6 for v in (self.texture, self.dehaze, self.grain, self.glow, self.hdr,
                                            self.drama, self.lens_blur)) or self.frame != "none" or \
            _FX.active(self.extra) or (self.bg_blur > 0 and bool(self.bg_points))


@dataclass
class ColourWheels:
    """Three-way colour grading: each region has a hue (0-360), saturation (0-100) and luminance (-100..100)."""
    sh_hue: float = 0.0
    sh_sat: float = 0.0
    sh_lum: float = 0.0
    mid_hue: float = 0.0
    mid_sat: float = 0.0
    mid_lum: float = 0.0
    hi_hue: float = 0.0
    hi_sat: float = 0.0
    hi_lum: float = 0.0
    blend: float = 50.0
    balance: float = 0.0         # -100 pushes towards shadows, +100 highlights

    def active(self):
        return any(abs(v) > 1e-6 for v in (self.sh_sat, self.sh_lum, self.mid_sat, self.mid_lum, self.hi_sat, self.hi_lum))


@dataclass
class Lens:
    vignette_fix: float = 0.0    # -100..100  (+ brightens corners)
    distortion: float = 0.0      # -100..100  (+ barrel out, - pincushion)
    ca: float = 0.0              # -100..100  chromatic aberration fix
    v_keystone: float = 0.0      # -100..100  vertical perspective
    h_keystone: float = 0.0
    scale: float = 100.0         # 50..150 after transform

    def active(self):
        return any(abs(v) > 1e-6 for v in (self.vignette_fix, self.distortion, self.ca, self.v_keystone, self.h_keystone)) \
            or abs(self.scale - 100.0) > 1e-6


@dataclass
class Local:
    """One local adjustment: a mask + the adjustments that apply inside it."""
    kind: str = "radial"         # radial | linear | brush | luma | colour
    cx: float = 0.5
    cy: float = 0.5
    rx: float = 0.3
    ry: float = 0.3
    angle: float = 0.0
    feather: float = 50.0        # %
    invert: bool = False
    x0: float = 0.5              # linear: start point
    y0: float = 0.2
    x1: float = 0.5              # linear: end point
    y1: float = 0.8
    strokes: list = field(default_factory=list)     # brush: [(x, y, r)] normalised
    lo: float = 0.0              # luma range 0..1
    hi: float = 1.0
    hue: float = 0.0             # colour range: centre hue 0..360 and width
    hue_w: float = 30.0
    points: list = field(default_factory=list)      # object: [(x, y, positive)] clicks, normalised
    soft: float = 20.0           # extra softness: the mask fades out gradually instead of stopping hard (0..100)
    amount: float = 100.0        # strength of the whole mask, % (lets an adjustment be applied "a bit")
    # adjustments
    exposure: float = 0.0
    contrast: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    saturation: float = 0.0
    temp: float = 0.0
    clarity: float = 0.0
    sharpen: float = 0.0
    dehaze: float = 0.0
    blur: float = 0.0
    enabled: bool = True

    def grade(self):
        return Grade(exposure=self.exposure, contrast=self.contrast, highlights=self.highlights,
                     shadows=self.shadows, saturation=self.saturation, temp=self.temp,
                     clarity=self.clarity, sharpen=self.sharpen)

    def active(self):
        return self.enabled and any(abs(v) > 1e-6 for v in (self.exposure, self.contrast, self.highlights, self.shadows,
                                                              self.saturation, self.temp, self.clarity, self.sharpen,
                                                              self.dehaze, self.blur))


@dataclass
class Point:
    """Snapseed-style control point: soft disc, brightness/contrast/saturation/structure."""
    x: float = 0.5
    y: float = 0.5
    r: float = 0.2
    brightness: float = 0.0
    contrast: float = 0.0
    saturation: float = 0.0
    structure: float = 0.0

    def active(self):
        return any(abs(v) > 1e-6 for v in (self.brightness, self.contrast, self.saturation, self.structure))


@dataclass
class Heal:
    strokes: list = field(default_factory=list)     # [[(x, y, r), ...]] one list of dabs per stroke, normalised
    red_eyes: list = field(default_factory=list)    # [(x, y, r)]
    objects: list = field(default_factory=list)     # [[(x, y, positive), ...]] click-to-remove objects

    def active(self):
        return bool(self.strokes or self.red_eyes or self.objects)


# ====================================================================== helpers
def _luma(f32):
    return f32 @ np.float32([0.114, 0.587, 0.299])


def _feather_px(mask_u8, r):
    k = int(max(1, r)) | 1
    return cv2.GaussianBlur(mask_u8, (k, k), 0).astype(np.float32) / 255.0


# ======================================================================= texture / dehaze
def texture(bgr, amount):
    """Local contrast in the fine-detail band only (skin stays smooth, fabric and stone pop)."""
    if abs(amount) < 1e-6:
        return bgr
    f = bgr.astype(np.float32)
    s = max(1.0, min(bgr.shape[:2]) / 260.0)
    low = cv2.GaussianBlur(f, (0, 0), s)
    high = f - low
    return np.clip(low + high * (1.0 + amount / 100.0 * 1.4), 0, 255).astype(np.uint8)


def dehaze(bgr, amount):
    """Dark-channel-prior haze removal (He et al.). Negative amounts ADD atmosphere."""
    if abs(amount) < 1e-6:
        return bgr
    f = bgr.astype(np.float32) / 255.0
    if amount < 0:                                  # add haze: lift towards a light grey
        a = -amount / 100.0 * 0.45
        return np.clip((f * (1 - a) + 0.82 * a) * 255, 0, 255).astype(np.uint8)
    k = max(5, int(min(bgr.shape[:2]) / 40) | 1)
    dark = cv2.erode(f.min(2), np.ones((k, k), np.uint8))
    n = max(1, int(dark.size * 0.001))
    idx = np.argpartition(dark.ravel(), -n)[-n:]
    A = f.reshape(-1, 3)[idx].mean(0)               # atmospheric light
    t = 1.0 - 0.95 * cv2.erode((f / A).min(2), np.ones((k, k), np.uint8))
    t = cv2.GaussianBlur(t, (0, 0), k * 0.8)
    w = amount / 100.0
    t = 1.0 - w * (1.0 - t)
    t = np.clip(t, 0.12, 1.0)[..., None]
    out = (f - A) / t + A
    return np.clip(out * 255, 0, 255).astype(np.uint8)


# ======================================================================= 3-way colour
def colour_wheels(bgr, cw: ColourWheels):
    if not cw.active():
        return bgr
    f = bgr.astype(np.float32) / 255.0
    y = np.clip(_luma(f), 0, 1)
    bal = cw.balance / 100.0
    sh = np.clip(1.0 - y / (0.5 + 0.25 * bal), 0, 1) ** 1.2
    hi = np.clip((y - (0.5 - 0.25 * bal)) / (0.5 + 0.25 * bal), 0, 1) ** 1.2
    mid = np.clip(1.0 - sh - hi, 0, 1)
    out = f.copy()
    for w, hue, sat, lum in ((sh, cw.sh_hue, cw.sh_sat, cw.sh_lum), (mid, cw.mid_hue, cw.mid_sat, cw.mid_lum),
                             (hi, cw.hi_hue, cw.hi_sat, cw.hi_lum)):
        if abs(sat) < 1e-6 and abs(lum) < 1e-6:
            continue
        h = np.radians(hue)
        # tint direction in BGR from a hue angle (red at 0, green 120, blue 240)
        tint = np.float32([np.cos(h - 4.18879), np.cos(h - 2.09440), np.cos(h)])   # B, G, R
        tint = tint - tint.mean()
        amt = sat / 100.0 * cw.blend / 100.0 * 1.1
        out += (w[..., None] * amt) * tint
        out *= (1.0 + w[..., None] * lum / 100.0 * 1.0)
    return np.clip(out * 255, 0, 255).astype(np.uint8)


# ======================================================================= lens
def lens(bgr, ln: Lens):
    if not ln.active():
        return bgr
    out = bgr
    h, w = out.shape[:2]
    if abs(ln.vignette_fix) > 1e-6:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = ((xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2) * 2.0
        g = 1.0 + (ln.vignette_fix / 100.0) * 0.9 * d
        out = np.clip(out.astype(np.float32) * g[..., None], 0, 255).astype(np.uint8)
    if abs(ln.ca) > 1e-6:                            # scale R and B radially in opposite directions
        s = ln.ca / 100.0 * 0.006
        out = out.copy()
        for ch, sign in ((2, 1), (0, -1)):
            M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, 1.0 + s * sign)
            out[:, :, ch] = cv2.warpAffine(out[:, :, ch], M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if abs(ln.distortion) > 1e-6:
        k1 = -ln.distortion / 100.0 * 0.28
        f = max(w, h)
        K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], np.float32)
        D = np.array([k1, 0, 0, 0], np.float32)
        m1, m2 = cv2.initUndistortRectifyMap(K, D, None, K, (w, h), cv2.CV_32FC1)
        out = cv2.remap(out, m1, m2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if abs(ln.v_keystone) > 1e-6 or abs(ln.h_keystone) > 1e-6:
        v, hk = ln.v_keystone / 100.0 * 0.22, ln.h_keystone / 100.0 * 0.22
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        dst = np.float32([[w * max(0, -v) + w * max(0, -hk) * 0, h * max(0, -hk)],
                          [w - w * max(0, -v), h * max(0, hk)],
                          [w - w * max(0, v), h - h * max(0, hk)],
                          [w * max(0, v), h - h * max(0, -hk)]])
        # vertical keystone narrows the top (+) or bottom (-); horizontal narrows left (+) or right (-)
        dst = np.float32([[w * max(0.0, v), h * max(0.0, -hk)],
                          [w - w * max(0.0, v), h * max(0.0, hk)],
                          [w - w * max(0.0, -v), h - h * max(0.0, hk)],
                          [w * max(0.0, -v), h - h * max(0.0, -hk)]])
        M = cv2.getPerspectiveTransform(src, dst)
        out = cv2.warpPerspective(out, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if abs(ln.scale - 100.0) > 1e-6:
        s = ln.scale / 100.0
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, s)
        out = cv2.warpAffine(out, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


# ======================================================================= grain
def grain(bgr, amount, size=25.0, seed=7):
    """Film grain - the shared, film-like grain of fx.py (fine particles, midtone-weighted, detail kept)."""
    from . import fx as _FX
    return _FX.grain(bgr, amount, size, 0, seed=seed)


# ======================================================================= healing + red eye
def _dabs(strokes):
    """Strokes are stored either as bare dabs (x, y, r) or as lists of dabs (one list per stroke)."""
    for s in strokes:
        if len(s) == 3 and all(isinstance(v, (int, float)) for v in s):
            yield s
        else:
            yield from (d for d in s)


def _stroke_mask(h, w, strokes):
    m = np.zeros((h, w), np.uint8)
    pts = list(_dabs(strokes))
    for i, (x, y, r) in enumerate(pts):
        rr = max(2, int(r * min(w, h)))
        cv2.circle(m, (int(x * w), int(y * h)), rr, 255, -1)
    return m


_HEAL_CACHE = {}
HEAL_WORK = 640          # long side the patch search runs at for removed objects (~3-6 s on a laptop CPU)
HEAL_WORK_BRUSH = 360    # ... and for heal-brush strokes: ~0.9 s instead of ~5 s, still finer than the brush
THIN_PX = 6              # a stroke no thicker than this (at work size) is a wire or a spot: diffusion fill, instant


def _fill_region(img, mask, work=HEAL_WORK):
    """Content-aware fill of one masked region: patch-based shift-map on a crop around it.

    Shift-map rebuilds the hole from real patches of the surroundings (texture, edges, reflections), which
    is what removing an object needs; diffusion inpainting (Telea) only smears colour in from the rim."""
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    mw, mh = x1 - x0, y1 - y0
    pad = int(max(mw, mh) * 1.1) + 16                       # enough context to find matching patches
    cx0, cy0, cx1, cy1 = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
    crop, cm = img[cy0:cy1, cx0:cx1], mask[cy0:cy1, cx0:cx1]
    ch, cw = crop.shape[:2]
    s = min(1.0, work / max(ch, cw))
    sm = cv2.resize(crop, (max(8, int(cw * s)), max(8, int(ch * s))), interpolation=cv2.INTER_AREA) if s < 1 else crop
    mm = cv2.resize(cm, (sm.shape[1], sm.shape[0]), interpolation=cv2.INTER_NEAREST) if s < 1 else cm
    mm = cv2.dilate(mm, np.ones((3, 3), np.uint8))
    filled = None
    thin = float(cv2.distanceTransform((mm > 0).astype(np.uint8), cv2.DIST_L2, 3).max()) <= THIN_PX
    try:
        if thin:                                            # a wire, a hair, a spot: the rim's colours are right
            raise RuntimeError("thin")
        dst = np.zeros_like(sm)
        cv2.xphoto.inpaint(sm, (255 - mm).astype(np.uint8), dst, cv2.xphoto.INPAINT_SHIFTMAP)
        filled = dst
    except Exception:                                       # thin, or no contrib module: diffusion fill
        filled = cv2.inpaint(sm, mm, max(3, int(min(sm.shape[:2]) * 0.02)), cv2.INPAINT_TELEA)
    if s < 1:
        filled = cv2.resize(filled, (cw, ch), interpolation=cv2.INTER_CUBIC)
    hole = cv2.dilate(cm, np.ones((5, 5), np.uint8))
    # 1. Poisson blend: the patch takes on the exact light and colour of its new surroundings (no seam)
    try:
        ys2, xs2 = np.nonzero(hole)
        if len(xs2) and xs2.min() > 1 and ys2.min() > 1 and xs2.max() < cw - 2 and ys2.max() < ch - 2:
            centre = (int((xs2.min() + xs2.max() + 1) / 2), int((ys2.min() + ys2.max() + 1) / 2))
            filled = cv2.seamlessClone(filled, crop, hole, centre, cv2.NORMAL_CLONE)
    except cv2.error:
        pass
    # 2. grain: the upscaled patch is smoother than the photo; add noise measured on a ring around the hole
    if s < 0.98:
        ring = cv2.dilate(hole, np.ones((15, 15), np.uint8)) & ~hole
        g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
        hf = g - cv2.GaussianBlur(g, (0, 0), 1.2)
        sd = float(hf[ring > 0].std()) if (ring > 0).any() else 0.0
        fg = cv2.cvtColor(filled, cv2.COLOR_BGR2GRAY).astype(np.float32)
        have = float((fg - cv2.GaussianBlur(fg, (0, 0), 1.2))[hole > 0].std()) if (hole > 0).any() else 0.0
        add = max(0.0, sd * sd - have * have) ** 0.5
        if add > 0.3:
            n = cv2.GaussianBlur(np.random.default_rng(5).normal(0, 1, (ch, cw)).astype(np.float32), (0, 0), 0.6)
            n *= add / max(1e-6, float(n.std()))
            filled = np.clip(filled.astype(np.float32) + n[..., None], 0, 255).astype(np.uint8)
    a = cv2.GaussianBlur(hole.astype(np.float32) / 255.0, (0, 0), max(1.0, 2.0 / max(s, 0.25)))
    a = np.maximum(a, (cm > 0).astype(np.float32))[..., None]
    out = img.copy()
    out[cy0:cy1, cx0:cx1] = np.clip(filled * a + crop * (1 - a), 0, 255).astype(np.uint8)
    return out


def _heal_mask(out, m, work):
    """Fill every separate region of mask m: LaMa when its model is installed, otherwise patch fill."""
    try:
        from . import neural_fill
        eng = neural_fill.get() if neural_fill.available() else None
        if eng is not None:                                # LaMa: a network trained to repaint what is missing
            n, lab = cv2.connectedComponents((m > 0).astype(np.uint8))
            for i in range(1, n):                          # each region gets context proportional to its size
                hole = lab == i
                ys, xs = np.nonzero(hole)
                ctx = max(48, int(max(np.ptp(xs), np.ptp(ys)) * 0.75))
                out = eng(out, hole, context=ctx)
            return out
    except Exception as ex:                                # never fail a heal: fall back, but say why
        import sys
        print("heal: LaMa failed, using patch fill:", ex, file=sys.stderr)
    n, lab = cv2.connectedComponents((m > 0).astype(np.uint8))
    for i in range(1, n):                                  # each separate region is filled on its own crop
        out = _fill_region(out, ((lab == i) * 255).astype(np.uint8), work)
    return out


def _remember(key, img):
    if key in _HEAL_CACHE:
        _HEAL_CACHE.pop(key)
    _HEAL_CACHE[key] = img
    while len(_HEAL_CACHE) > 6:                            # a 12 MP photo is 36 MB per entry
        _HEAL_CACHE.pop(next(iter(_HEAL_CACHE)))


def heal(bgr, hl: Heal):
    """Strokes are healed one after another, each on top of the last, and every step is remembered: a new stroke
    costs only itself, and Undo (one stroke fewer) is instant. The old way re-healed every stroke on each change."""
    if not hl.active():
        return bgr
    out = bgr
    h, w = out.shape[:2]
    if hl.strokes or hl.objects:
        base = (out.shape, hash(out[::31, ::29].tobytes()))
        key = base + (repr(hl.strokes), repr(hl.objects))
        if key in _HEAL_CACHE:
            out = _HEAL_CACHE[key]
        else:
            n, start, cur = len(hl.strokes), 0, bgr
            for k in range(n, 0, -1):                      # the longest run of strokes already healed
                pk = base + (repr(hl.strokes[:k]), "[]")
                if pk in _HEAL_CACHE:
                    cur, start = _HEAL_CACHE[pk], k
                    break
            for k in range(start, n):
                m = cv2.dilate(_stroke_mask(h, w, [hl.strokes[k]]), np.ones((5, 5), np.uint8))
                cur = _heal_mask(cur, m, HEAL_WORK_BRUSH)
                _remember(base + (repr(hl.strokes[:k + 1]), "[]"), cur)
            if hl.objects:                                 # removed objects: their selected outline, grown a
                from . import segment                      # little so edges and contact shadows go too
                grow = max(3, int(min(h, w) * 0.012)) | 1
                m = np.zeros((h, w), np.uint8)
                for pts in hl.objects:
                    a = segment.select(bgr, [tuple(p) for p in pts])
                    om = cv2.dilate((a > 0.35).astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow, grow)))
                    m = np.maximum(m, om)
                cur = _heal_mask(cur, m, HEAL_WORK)
            _remember(key, cur)
            out = cur
    out = out.copy()
    for x, y, r in hl.red_eyes:
        cx, cy, rr = int(x * w), int(y * h), max(2, int(r * min(w, h)))
        m = np.zeros((h, w), np.uint8)
        cv2.circle(m, (cx, cy), rr, 255, -1)
        a = _feather_px(m, max(1, rr * 0.3))[..., None]
        b, g, rch = out[:, :, 0].astype(np.float32), out[:, :, 1].astype(np.float32), out[:, :, 2].astype(np.float32)
        fixed = np.minimum(rch, (b + g) / 2.0 * 0.9)
        out[:, :, 2] = np.clip(rch * (1 - a[..., 0]) + fixed * a[..., 0], 0, 255).astype(np.uint8)
    return out


# ======================================================================= selective points
def selective(bgr, points):
    pts = [p for p in points if p.active()]
    if not pts:
        return bgr
    h, w = bgr.shape[:2]
    out = bgr.astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for p in pts:
        d = np.sqrt(((xx / w - p.x) * (w / h)) ** 2 + (yy / h - p.y) ** 2) / max(0.02, p.r)
        wgt = np.clip(1.0 - d, 0, 1) ** 1.3
        g = Grade(exposure=p.brightness * 0.7, contrast=p.contrast, saturation=p.saturation, clarity=p.structure)
        adj = apply_grade(bgr, g).astype(np.float32)
        out = out * (1 - wgt[..., None]) + adj * wgt[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


# ======================================================================= local masks
OBJECT_SOURCE = {"img": None}        # the photo the object masks were clicked on (set by the editor / exporter)
_OBJ_CACHE = {}


def set_object_source(img):
    """Object masks are computed on the untouched photo, so editing other sliders never re-runs selection."""
    OBJECT_SOURCE["img"] = img


def object_alpha(points, shape):
    src = OBJECT_SOURCE["img"]
    if src is None or not points:
        return np.zeros(shape[:2], np.float32)
    key = (id(src), src.shape, tuple(tuple(p) for p in points))
    a = _OBJ_CACHE.get(key)
    if a is None:
        from . import segment
        a = segment.select(src, [tuple(p) for p in points])
        if len(_OBJ_CACHE) > 12:
            _OBJ_CACHE.pop(next(iter(_OBJ_CACHE)))
        _OBJ_CACHE[key] = a
    if a.shape[:2] != tuple(shape[:2]):
        a = cv2.resize(a, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)
    return a


def local_alpha(lc: Local, bgr):
    """0..1 alpha for a local adjustment at the image size (shape + softness + strength + invert)."""
    h, w = bgr.shape[:2]
    if lc.kind == "linear":
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        x0, y0, x1, y1 = lc.x0 * w, lc.y0 * h, lc.x1 * w, lc.y1 * h
        dx, dy = x1 - x0, y1 - y0
        L = max(1.0, (dx * dx + dy * dy) ** 0.5)
        t = ((xx - x0) * dx + (yy - y0) * dy) / (L * L)
        t = np.clip(t, 0, 1).astype(np.float32)
        a = 1.0 - (t * t * (3 - 2 * t))                # smoothstep: no visible band where the gradient ends
    elif lc.kind == "brush":
        m = _stroke_mask(h, w, lc.strokes)
        a = _feather_px(m, max(1.0, min(h, w) * 0.012 * (lc.feather / 50.0)))
    elif lc.kind == "object":
        a = object_alpha(lc.points, bgr.shape)
    elif lc.kind == "luma":
        y = _luma(bgr.astype(np.float32)) / 255.0
        soft = 0.05 + lc.feather / 100.0 * 0.2
        a = np.clip((y - lc.lo) / soft, 0, 1) * np.clip((lc.hi - y) / soft, 0, 1)
        a = cv2.GaussianBlur(a.astype(np.float32), (0, 0), 1.5)
    elif lc.kind == "colour":
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
        hh = hsv[:, :, 0] * 2.0                       # 0..360
        d = np.abs(hh - lc.hue)
        d = np.minimum(d, 360 - d)
        a = np.clip(1.0 - d / max(5.0, lc.hue_w), 0, 1) * np.clip(hsv[:, :, 1] / 60.0, 0, 1)
        a = cv2.GaussianBlur(a.astype(np.float32), (0, 0), 1.5)
    else:                                              # radial: a smooth falloff, not a blurred disc
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        ang = np.radians(lc.angle)
        dx, dy = xx - lc.cx * w, yy - lc.cy * h
        u = (dx * np.cos(ang) + dy * np.sin(ang)) / max(1.0, lc.rx * w)
        v = (-dx * np.sin(ang) + dy * np.cos(ang)) / max(1.0, lc.ry * h)
        d = np.sqrt(u * u + v * v)
        f = max(0.02, lc.feather / 100.0)
        t = np.clip((1.0 + f * 0.5 - d) / f, 0, 1)        # 1 inside, falls to 0 across the feather band
        a = (t * t * (3 - 2 * t)).astype(np.float32)
    if lc.soft > 0:                                     # Softness: the whole mask fades out further
        a = cv2.GaussianBlur(a.astype(np.float32), (0, 0), max(0.5, lc.soft / 100.0 * 0.06 * min(h, w)))
    if lc.invert:
        a = 1.0 - a
    return (a * (lc.amount / 100.0)).astype(np.float32)


def apply_locals(bgr, locals_):
    act = [lc for lc in locals_ if lc.active()]
    if not act:
        return bgr
    out = bgr
    for lc in act:
        a = local_alpha(lc, out)[..., None]
        adj = apply_grade(out, lc.grade())
        if lc.dehaze:
            adj = dehaze(adj, lc.dehaze)
        if lc.blur > 0:
            adj = cv2.GaussianBlur(adj, (0, 0), max(0.6, lc.blur / 100.0 * 14.0 * min(out.shape[:2]) / 600.0))
        out = np.clip(out * (1 - a) + adj * a + 0.5, 0, 255).astype(np.uint8)
    return out


# ======================================================================= effects
def lens_blur(bgr, amount, focus=0.5, band=0.25, radial=False):
    """Depth-of-field fake: sharp band (or disc), blur growing away from it."""
    if amount <= 0:
        return bgr
    h, w = bgr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if radial:
        d = np.sqrt(((xx / w - 0.5) * (w / h)) ** 2 + (yy / h - focus) ** 2) / max(0.05, band)
    else:
        d = np.abs(yy / h - focus) / max(0.03, band / 2)
    wgt = np.clip(d - 1.0, 0, 1)
    px = min(h, w) / 600.0                      # blur radii scale with the image
    big = cv2.GaussianBlur(bgr, (0, 0), max(0.8, amount / 100.0 * 16.0 * px))
    mid = cv2.GaussianBlur(bgr, (0, 0), max(0.6, amount / 100.0 * 6.0 * px))
    w2 = np.clip(wgt * 2, 0, 1)[..., None]
    w1 = np.clip((wgt - 0.5) * 2, 0, 1)[..., None]
    out = bgr * (1 - w2) + mid * w2
    out = out * (1 - w1) + big * w1
    return np.clip(out, 0, 255).astype(np.uint8)


def glow(bgr, amount):
    """Glamour glow: screen a blurred, brightened copy over the image."""
    if amount <= 0:
        return bgr
    f = bgr.astype(np.float32) / 255.0
    b = cv2.GaussianBlur(f, (0, 0), max(2.0, min(bgr.shape[:2]) / 60.0))
    b = np.clip(b * 1.15, 0, 1)
    scr = 1 - (1 - f) * (1 - b)
    a = amount / 100.0 * 0.75
    return np.clip((f * (1 - a) + scr * a) * 255, 0, 255).astype(np.uint8)


def hdr(bgr, amount):
    """HDR-scape: local tonemapping (compress the large-scale range, boost detail)."""
    if amount <= 0:
        return bgr
    f = bgr.astype(np.float32) / 255.0
    y = np.clip(_luma(f), 1e-3, 1)
    base = cv2.GaussianBlur(np.log(y), (0, 0), max(4.0, min(bgr.shape[:2]) / 25.0))
    detail = np.log(y) - base
    a = amount / 100.0
    newy = np.exp(base * (1 - 0.55 * a) + detail * (1 + 1.6 * a))
    newy = newy / max(1e-6, float(np.percentile(newy, 99.5)))
    ratio = (np.clip(newy, 0, 1) / y)[..., None]
    out = f * ratio
    sat = cv2.cvtColor(np.clip(out * 255, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
    sat[:, :, 1] = np.clip(sat[:, :, 1] * (1 + 0.25 * a), 0, 255)
    return cv2.cvtColor(sat.astype(np.uint8), cv2.COLOR_HSV2BGR)


def drama(bgr, amount):
    """Snapseed Drama: HDR-ish detail with a darker, moodier tone curve."""
    if amount <= 0:
        return bgr
    out = hdr(bgr, amount * 0.8)
    g = Grade(contrast=amount * 0.22, blacks=-amount * 0.12, saturation=-amount * 0.35, clarity=amount * 0.3)
    return apply_grade(out, g)


def frame(bgr, kind, colour="#ffffff"):
    if kind == "none":
        return bgr
    h, w = bgr.shape[:2]
    c = tuple(int(colour.lstrip("#")[i:i + 2], 16) for i in (4, 2, 0))
    if kind == "thin":
        b = max(2, int(min(h, w) * 0.012))
        return cv2.copyMakeBorder(bgr, b, b, b, b, cv2.BORDER_CONSTANT, value=c)
    if kind == "plain":
        b = max(4, int(min(h, w) * 0.05))
        return cv2.copyMakeBorder(bgr, b, b, b, b, cv2.BORDER_CONSTANT, value=c)
    if kind == "polaroid":
        b = max(4, int(min(h, w) * 0.05))
        return cv2.copyMakeBorder(bgr, b, int(b * 3.4), b, b, cv2.BORDER_CONSTANT, value=c)
    if kind == "film":
        b = max(6, int(min(h, w) * 0.06))
        out = cv2.copyMakeBorder(bgr, b, b, b, b, cv2.BORDER_CONSTANT, value=(12, 12, 12))
        H, W = out.shape[:2]
        step = max(8, int(W / 24))
        for x in range(step // 2, W, step):
            for y in (b // 2, H - b // 2):
                cv2.rectangle(out, (x - step // 6, y - b // 5), (x + step // 6, y + b // 5), (210, 210, 210), -1)
        return out
    return bgr


def effects(bgr, fx: Effects, scale=1.0):
    if not fx.active():
        return bgr
    out = bgr
    if fx.bg_blur > 0 and fx.bg_points:                    # portrait mode first: it defocuses the real scene
        from . import fx as _FX
        out = _FX.background_blur(out, object_alpha(fx.bg_points, out.shape), fx.bg_blur)
    if fx.dehaze:
        out = dehaze(out, fx.dehaze)
    if fx.hdr:
        out = hdr(out, fx.hdr)
    if fx.drama:
        out = drama(out, fx.drama)
    if fx.texture:
        out = texture(out, fx.texture)
    if fx.lens_blur:
        out = lens_blur(out, fx.lens_blur, fx.blur_focus, fx.blur_band, fx.blur_radial)
    if fx.glow:
        out = glow(out, fx.glow)
    if fx.extra and isinstance(fx.extra.get("_layers"), list):   # effect layers (fx_layers.py)
        from . import fx_layers as _FL
        src = out
        out = _FL.apply(out, _FL.clean(fx.extra["_layers"]), 0, 30.0, 0.0, None, lambda: _FL.photo_matte(src), photo=True)
    elif fx.extra:
        from . import fx as _FX
        out = _FX.apply_stack(out, {k: v for k, v in fx.extra.items() if k not in _FX.VIDEO_ONLY}, 0)
    if fx.grain:
        out = grain(out, fx.grain, fx.grain_size)
    if fx.frame != "none":
        out = frame(out, fx.frame, fx.frame_colour)
    return out
