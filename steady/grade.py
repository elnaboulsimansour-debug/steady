"""Colour grading and masking, shared by the live preview and the exporter so they always match.

Grade  - exposure, contrast, saturation, vibrance, temperature, tint, highlights, shadows, whites, blacks,
         clarity, sharpen, fade and vignette, plus named looks. All in float32, one pass, no LUT files.
Mask   - an ellipse / rectangle / free polygon with feather and invert, choosing WHERE the grade lands,
         or applying blur / darken / brighten / desaturate inside the shape.

Both are plain dataclasses so they serialise into the project manifest and the undo snapshots."""
from dataclasses import dataclass, field, asdict

import cv2
import functools

import numpy as np

# ------------------------------------------------------------------ presets
PRESETS = {
    "none":       {},
    "punch":      dict(contrast=18, saturation=14, clarity=22, blacks=-8),
    "teal_orange": dict(temp=10, contrast=12, saturation=8, shadows=-10, split=1),
    "warm_film":  dict(temp=14, tint=4, contrast=8, highlights=-12, fade=12, saturation=-4),
    "cold_night": dict(temp=-18, tint=-4, contrast=14, shadows=-14, saturation=-8),
    "bw":         dict(saturation=-100, contrast=16, clarity=18),
    "bw_soft":    dict(saturation=-100, contrast=-6, fade=16),
    "pastel":     dict(saturation=-14, fade=18, highlights=-8, exposure=6),
    "vivid":      dict(saturation=26, vibrance=18, contrast=10, clarity=10),
    "matte":      dict(fade=22, contrast=-8, blacks=12, saturation=-6),
    "sunset":     dict(temp=22, tint=8, highlights=-10, shadows=6, saturation=12),
    "cinema":     dict(contrast=14, blacks=-6, saturation=-4, fade=8, vignette=22),
}
PRESET_NAMES = list(PRESETS)

SHAPES = ["ellipse", "rect", "poly"]
MASK_FX = ["grade", "blur", "darken", "brighten", "desaturate", "sharpen"]


@dataclass
class Grade:
    exposure: float = 0.0        # -100..100  (stops * 50)
    contrast: float = 0.0
    saturation: float = 0.0
    vibrance: float = 0.0
    temp: float = 0.0            # - cool  + warm
    tint: float = 0.0            # - green + magenta
    highlights: float = 0.0
    shadows: float = 0.0
    whites: float = 0.0
    blacks: float = 0.0
    clarity: float = 0.0         # local contrast
    sharpen: float = 0.0
    fade: float = 0.0            # lifted blacks, film matte
    vignette: float = 0.0
    split: float = 0.0           # teal shadows / orange highlights amount
    curve: float = 0.0           # -100..100  film S-curve (+) or flat log-ish curve (-)
    sh_hue: float = 210.0        # split toning: shadow hue (degrees) ...
    sh_sat: float = 0.0          # ... and strength 0..100
    hi_hue: float = 40.0         # highlight hue
    hi_sat: float = 0.0
    greens: float = 0.0          # -100..100  pushes greens toward teal (-) or olive/yellow (+): the film signature
    preset: str = "none"

    def active(self):
        return any(abs(getattr(self, f)) > 1e-6 for f in
                   ("exposure", "contrast", "saturation", "vibrance", "temp", "tint", "highlights", "shadows",
                    "whites", "blacks", "clarity", "sharpen", "fade", "vignette", "split", "curve",
                    "sh_sat", "hi_sat", "greens"))

    def dict(self):
        return asdict(self)

    @staticmethod
    def from_preset(name):
        g = Grade(preset=name)
        for k, v in PRESETS.get(name, {}).items():
            setattr(g, k, float(v))
        return g


@dataclass
class Mask:
    on: bool = False
    shape: str = "ellipse"
    cx: float = 0.5              # normalised centre
    cy: float = 0.5
    rx: float = 0.3
    ry: float = 0.3
    angle: float = 0.0
    feather: float = 25.0        # % of the smaller radius
    invert: bool = False
    fx: str = "grade"
    amount: float = 60.0         # strength for blur/darken/...
    poly: list = field(default_factory=list)   # [(x,y)..] normalised, for shape == "poly"

    def dict(self):
        return asdict(self)


# ------------------------------------------------------------------ helpers
def _curve_hs(y, highlights, shadows):
    """Separate highlight / shadow gain using smooth weights on luma."""
    if abs(highlights) < 1e-6 and abs(shadows) < 1e-6:
        return None
    hw = np.clip((y - 0.45) / 0.55, 0, 1) ** 1.3                  # weight for highlights
    sw = np.clip((0.55 - y) / 0.55, 0, 1) ** 1.3                  # weight for shadows
    return 1.0 + hw * (highlights / 100.0) + sw * (shadows / 100.0)


def _hue_vec(hue):
    """A zero-mean BGR tint vector for a hue in degrees (0 red, 120 green, 240 blue)."""
    hsv = np.uint8([[[int(hue % 360) // 2, 255, 255]]])
    bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0].astype(np.float32) / 255.0
    return bgr - bgr.mean()


def _pointwise(f, g):
    """Every per-pixel colour step of the grade, on float BGR in 0..1 (any shape ending in 3)."""

    if g.exposure:
        f *= 2.0 ** (g.exposure / 50.0)
    if g.temp or g.tint:
        f[..., 2] *= 1.0 + g.temp / 260.0                        # R
        f[..., 0] *= 1.0 - g.temp / 260.0                        # B
        f[..., 1] *= 1.0 - g.tint / 320.0                        # G down = magenta
    y = f @ np.float32([0.114, 0.587, 0.299])
    m = _curve_hs(y, g.highlights, g.shadows)
    if m is not None:
        f *= m[..., None]
    if g.whites or g.blacks:
        w = 1.0 + g.whites / 160.0
        b = g.blacks / 300.0
        f = f * w + b * (1.0 - np.clip(y, 0, 1))[..., None]
    if g.contrast:
        c = 1.0 + g.contrast / 100.0
        f = (f - 0.42) * c + 0.42
    if g.curve:
        k = g.curve / 100.0
        x = np.clip(f, 0, 1)
        s_curve = x * x * (3 - 2 * x)                               # smoothstep: an S around the middle
        flat = 0.08 + 0.84 * x                                      # flat, lifted / rolled-off
        f = x + (s_curve - x) * k if k > 0 else x + (flat - x) * (-k)
    if g.greens:
        yy = f @ np.float32([0.114, 0.587, 0.299])
        gm = np.clip((f[..., 1] - np.maximum(f[..., 0], f[..., 2])) * 4.0, 0, 1)   # how 'green' a pixel is
        k = g.greens / 100.0
        if k > 0:                                                   # olive: lift red, drop blue in the greens
            f[..., 2] += gm * k * 0.12
            f[..., 0] -= gm * k * 0.06
        else:                                                       # teal: lift blue, drop red
            f[..., 0] += gm * (-k) * 0.12
            f[..., 2] -= gm * (-k) * 0.06
    if g.sh_sat or g.hi_sat:
        yy = np.clip(f @ np.float32([0.114, 0.587, 0.299]), 0, 1)[..., None]
        for hue, sat, wgt in ((g.sh_hue, g.sh_sat, (1 - yy) ** 2), (g.hi_hue, g.hi_sat, yy ** 2)):
            if sat:
                f += _hue_vec(hue) * (sat / 100.0) * 0.16 * wgt
    if g.split:
        a = g.split / 100.0 if abs(g.split) > 1 else g.split
        yy = np.clip(f @ np.float32([0.114, 0.587, 0.299]), 0, 1)[..., None]
        shadow_tint = np.float32([0.10, 0.045, -0.03])            # teal in BGR
        high_tint = np.float32([-0.05, 0.02, 0.09])               # orange
        f += a * ((1 - yy) * shadow_tint + yy * high_tint)
    if g.saturation or g.vibrance:
        yy = (f @ np.float32([0.114, 0.587, 0.299]))[..., None]
        if g.saturation:
            f = yy + (f - yy) * (1.0 + g.saturation / 100.0)
        if g.vibrance:                                            # boost the least saturated pixels most
            sat = np.abs(f - yy).max(-1, keepdims=True)
            f = yy + (f - yy) * (1.0 + (g.vibrance / 100.0) * (1.0 - np.clip(sat * 2.2, 0, 1)))
    if g.fade:
        a = g.fade / 100.0
        f = f * (1.0 - 0.28 * a) + 0.11 * a
    return f


_PW_FIELDS = ("exposure", "contrast", "saturation", "vibrance", "temp", "tint", "highlights", "shadows", "whites",
              "blacks", "fade", "split", "curve", "sh_hue", "sh_sat", "hi_hue", "hi_sat", "greens")
LUT_N = 33                         # 33 x 33 x 33 grid, trilinear: the size grading apps use


@functools.lru_cache(maxsize=24)
def _lut(key):
    """The grade's per-pixel maths baked into a 3D LUT, unfolded for cv2.remap: (N, N*N, 3) float32,
    x = b_slice * N + r, y = g. Evaluating 36k grid colours takes ~2 ms, so even slider drags rebuild it freely."""
    g = Grade(**dict(zip(_PW_FIELDS, key)))
    n = LUT_N
    v = np.linspace(0, 1, n, dtype=np.float32)
    bb, gg, rr = np.meshgrid(v, v, v, indexing="ij")                # [b, g, r]
    grid = np.stack([bb, gg, rr], -1)                               # (n, n, n, 3) BGR
    out = np.clip(_pointwise(grid.reshape(-1, 1, 3).copy(), g), 0, 1).reshape(n, n, n, 3) * 255.0
    # unfold: rows = green, columns = blue slice * n + red
    return np.ascontiguousarray(out.transpose(1, 0, 2, 3).reshape(n, n * n, 3)).astype(np.float32)


def _apply_lut(bgr, lut):
    """Trilinear 3D-LUT lookup with two bilinear cv2.remap passes (one per neighbouring blue slice)."""
    n = LUT_N
    s = (n - 1) / 255.0
    f = bgr.astype(np.float32)
    f *= s
    b, gch, r = cv2.split(f)
    b0 = np.floor(b)
    np.minimum(b0, n - 2, out=b0)
    fb = b - b0
    x0 = b0 * n + r
    o0 = cv2.remap(lut, x0, gch, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    x0 += n
    o1 = cv2.remap(lut, x0, gch, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    o1 -= o0
    o1 *= fb[..., None]
    o0 += o1
    o0 += 0.5
    return o0.astype(np.uint8) if o0.max() < 256 else np.clip(o0, 0, 255).astype(np.uint8)


def apply_grade(bgr, g: "Grade", exact=False):
    """Grade a BGR uint8 frame. Returns a new uint8 frame (input untouched).

    The colour maths runs through a cached 3D LUT (about 5x faster than per-pixel numpy and within a level or two of
    it); `exact=True` evaluates every pixel directly (used by tests)."""
    if g is None or not g.active():
        return bgr
    if exact or bgr.shape[0] * bgr.shape[1] < 40000:
        f = _pointwise(bgr.astype(np.float32) / 255.0, g)
        out = np.clip(f * 255.0, 0, 255).astype(np.uint8)
    elif any(getattr(g, k) for k in _PW_FIELDS if k not in ("sh_hue", "hi_hue")):
        out = _apply_lut(bgr, _lut(tuple(float(getattr(g, k)) for k in _PW_FIELDS)))
    else:
        out = bgr.copy()
    if g.clarity:
        blur = cv2.GaussianBlur(out, (0, 0), max(1.0, min(out.shape[:2]) / 110.0))
        out = cv2.addWeighted(out, 1.0 + g.clarity / 130.0, blur, -g.clarity / 130.0, 0)
    if g.sharpen:
        blur = cv2.GaussianBlur(out, (0, 0), 1.1)
        out = cv2.addWeighted(out, 1.0 + g.sharpen / 90.0, blur, -g.sharpen / 90.0, 0)
    if g.vignette:
        h, w = out.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = ((xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2) * 2.4
        v = 1.0 - (g.vignette / 100.0) * np.clip(d - 0.22, 0, 1)
        out = np.clip(out.astype(np.float32) * v[..., None], 0, 255).astype(np.uint8)
    return out


def mask_alpha(mk: "Mask", w, h):
    """Soft 0..1 float32 alpha for the mask at frame size (w, h)."""
    a = np.zeros((h, w), np.uint8)
    if mk.shape == "poly" and len(mk.poly) >= 3:
        pts = np.array([[int(x * w), int(y * h)] for x, y in mk.poly], np.int32)
        cv2.fillPoly(a, [pts], 255)
        r = max(4.0, min(w, h) * 0.02)
    else:
        cx, cy = int(mk.cx * w), int(mk.cy * h)
        rx, ry = max(2, int(mk.rx * w)), max(2, int(mk.ry * h))
        if mk.shape == "rect":
            box = cv2.boxPoints(((cx, cy), (rx * 2, ry * 2), mk.angle))
            cv2.fillPoly(a, [box.astype(np.int32)], 255)
        else:
            cv2.ellipse(a, (cx, cy), (rx, ry), mk.angle, 0, 360, 255, -1)
        r = max(2.0, min(rx, ry) * mk.feather / 100.0)
    k = int(max(1, r)) | 1
    af = cv2.GaussianBlur(a, (k, k), 0).astype(np.float32) / 255.0
    if mk.invert:
        af = 1.0 - af
    return af


def apply_mask_fx(bgr, mk: "Mask", graded=None):
    """Apply the mask: `graded` (a fully graded copy) is blended inside for fx == 'grade',
    otherwise the chosen local effect is blended in."""
    if mk is None or not mk.on:
        return graded if graded is not None else bgr
    h, w = bgr.shape[:2]
    a = mask_alpha(mk, w, h)[..., None]
    amt = mk.amount / 100.0
    if mk.fx == "grade":
        inside = graded if graded is not None else bgr
        return np.clip(bgr * (1 - a) + inside * a, 0, 255).astype(np.uint8)
    base = graded if graded is not None else bgr
    if mk.fx == "blur":
        eff = cv2.GaussianBlur(base, (0, 0), max(0.6, 18.0 * amt))
    elif mk.fx == "darken":
        eff = (base.astype(np.float32) * (1 - 0.85 * amt))
    elif mk.fx == "brighten":
        eff = np.clip(base.astype(np.float32) * (1 + 1.2 * amt), 0, 255)
    elif mk.fx == "desaturate":
        g = cv2.cvtColor(base, cv2.COLOR_BGR2GRAY)[..., None].astype(np.float32)
        eff = base.astype(np.float32) * (1 - amt) + g * amt
    elif mk.fx == "sharpen":
        bl = cv2.GaussianBlur(base, (0, 0), 1.2)
        eff = cv2.addWeighted(base, 1 + 1.6 * amt, bl, -1.6 * amt, 0).astype(np.float32)
    else:
        eff = base.astype(np.float32)
    return np.clip(base * (1 - a) + eff * a, 0, 255).astype(np.uint8)


def process(bgr, g: "Grade" = None, mk: "Mask" = None):
    """Full colour pipeline for one frame: grade (globally or only inside the mask) + mask effects."""
    if g is None and (mk is None or not mk.on):
        return bgr
    if mk is not None and mk.on:
        graded = apply_grade(bgr, g) if (g is not None and g.active()) else bgr
        return apply_mask_fx(bgr, mk, graded)
    return apply_grade(bgr, g)
