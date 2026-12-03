"""The photo develop engine: the parts a raw editor needs that a video grade does not.

Everything here is non-destructive - a PhotoEdit is a small dataclass of numbers that is applied to the
original pixels every time, so the original file is never touched and any setting can be undone or copied
to another photo. The same object drives the on-screen preview (at preview size) and the full-resolution
export, so what you see is what you save.

Beyond `grade.py` (which both video and photos share) this adds:
  white balance   - temperature in kelvin and tint, with a neutral-point picker
  tone curve      - a smooth parametric curve plus a free 5-point spline
  colour mixer    - per-hue-band hue / saturation / luminance, the HSL panel
  detail          - unsharp masking with a radius, and chroma + luma noise reduction
  geometry        - crop, straighten, rotate and flip
  presets         - named stacks of all of the above
"""
import json
import os
from dataclasses import asdict, dataclass, field, fields

import cv2
import numpy as np

from .grade import Grade, Mask, process
from . import photo_fx as FX

# the eight hue bands of a colour mixer, as centre hue in OpenCV's 0-179 space
BANDS = [("red", 0), ("orange", 12), ("yellow", 25), ("green", 55),
         ("aqua", 85), ("blue", 110), ("purple", 135), ("magenta", 160)]
BAND_NAMES = [b[0] for b in BANDS]


@dataclass
class WhiteBalance:
    temp_k: float = 0.0        # -100..100 around "as shot" (negative = cooler)
    tint: float = 0.0          # -100..100, green to magenta

    def active(self):
        return abs(self.temp_k) > 1e-6 or abs(self.tint) > 1e-6


@dataclass
class Curve:
    """Parametric tone curve (the four Lightroom regions) plus an optional free spline."""
    highlights: float = 0.0
    lights: float = 0.0
    darks: float = 0.0
    shadows: float = 0.0
    points: list = field(default_factory=list)      # [(x, y)] in 0..1, at least 2 to take effect

    def active(self):
        return (any(abs(v) > 1e-6 for v in (self.highlights, self.lights, self.darks, self.shadows))
                or len(self.points) >= 2)

    def lut(self):
        """256-entry uint8 LUT for this curve."""
        x = np.linspace(0, 1, 256)
        y = x.copy()
        # four overlapping gaussian-weighted regions, same centres Lightroom uses
        for amt, centre, width in ((self.shadows, 0.12, 0.16), (self.darks, 0.35, 0.18),
                                   (self.lights, 0.65, 0.18), (self.highlights, 0.88, 0.16)):
            if abs(amt) > 1e-6:
                w = np.exp(-0.5 * ((x - centre) / width) ** 2)
                y = y + (amt / 250.0) * w
        if len(self.points) >= 2:
            pts = sorted(self.points)
            px = np.array([p[0] for p in pts], np.float64)
            py = np.array([p[1] for p in pts], np.float64)
            if px[0] > 0:
                px, py = np.r_[0.0, px], np.r_[py[0], py]
            if px[-1] < 1:
                px, py = np.r_[px, 1.0], np.r_[py, py[-1]]
            try:
                from scipy.interpolate import PchipInterpolator      # monotone: never loops back
                y = y + (PchipInterpolator(px, py)(x) - x)
            except Exception:
                y = y + (np.interp(x, px, py) - x)
        return np.clip(y * 255.0, 0, 255).astype(np.uint8)


@dataclass
class ColourMix:
    """Per-band hue shift, saturation and luminance. Each dict maps band name -> -100..100."""
    hue: dict = field(default_factory=dict)
    sat: dict = field(default_factory=dict)
    lum: dict = field(default_factory=dict)

    def active(self):
        return any(abs(v) > 1e-6 for d in (self.hue, self.sat, self.lum) for v in d.values())


@dataclass
class Detail:
    sharpen: float = 0.0        # 0..100
    radius: float = 1.0         # 0.5..3.0 px
    denoise_luma: float = 0.0   # 0..100
    denoise_colour: float = 0.0  # 0..100

    def active(self):
        return any(abs(v) > 1e-6 for v in (self.sharpen, self.denoise_luma, self.denoise_colour))


@dataclass
class Geometry:
    crop: tuple = ()            # (x0, y0, x1, y1) normalised; () = full frame
    angle: float = 0.0          # straighten, degrees
    rotate90: int = 0           # 0..3 quarter turns
    flip_h: bool = False
    flip_v: bool = False

    def active(self):
        return bool(self.crop) or abs(self.angle) > 1e-6 or self.rotate90 or self.flip_h or self.flip_v


@dataclass
class PhotoEdit:
    """One photo's complete, non-destructive develop state."""
    wb: WhiteBalance = field(default_factory=WhiteBalance)
    grade: Grade = field(default_factory=Grade)
    curve: Curve = field(default_factory=Curve)
    mix: ColourMix = field(default_factory=ColourMix)
    detail: Detail = field(default_factory=Detail)
    geom: Geometry = field(default_factory=Geometry)
    mask: Mask = field(default_factory=Mask)
    # second half of the engine (photo_fx.py)
    fx: "FX.Effects" = field(default_factory=lambda: FX.Effects())
    wheels: "FX.ColourWheels" = field(default_factory=lambda: FX.ColourWheels())
    lens: "FX.Lens" = field(default_factory=lambda: FX.Lens())
    locals: list = field(default_factory=list)      # [FX.Local]
    points: list = field(default_factory=list)      # [FX.Point]
    heal: "FX.Heal" = field(default_factory=lambda: FX.Heal())

    # ----------------------------------------------------------- (de)serialise
    def dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        if not d:
            return PhotoEdit()
        if isinstance(d, PhotoEdit):
            return d
        def mk(cls, v):
            keys = {f.name for f in fields(cls)}
            return cls(**{k: x for k, x in (v or {}).items() if k in keys})
        ed = PhotoEdit(wb=mk(WhiteBalance, d.get("wb")), grade=mk(Grade, d.get("grade")),
                       curve=mk(Curve, d.get("curve")), mix=mk(ColourMix, d.get("mix")),
                       detail=mk(Detail, d.get("detail")), geom=mk(Geometry, d.get("geom")),
                       mask=mk(Mask, d.get("mask")), fx=mk(FX.Effects, d.get("fx")),
                       wheels=mk(FX.ColourWheels, d.get("wheels")), lens=mk(FX.Lens, d.get("lens")),
                       heal=mk(FX.Heal, d.get("heal")))
        ed.locals = [mk(FX.Local, x) for x in d.get("locals", [])]
        ed.points = [mk(FX.Point, x) for x in d.get("points", [])]
        ed.geom.crop = tuple(ed.geom.crop) if ed.geom.crop else ()
        ed.curve.points = [tuple(p) for p in (ed.curve.points or [])]
        return ed


# ===================================================================== engine
def apply_wb(bgr, wb: WhiteBalance):
    if not wb.active():
        return bgr
    f = bgr.astype(np.float32)
    t = wb.temp_k / 100.0
    f[:, :, 2] *= 1.0 + 0.32 * t            # R up when warm
    f[:, :, 0] *= 1.0 - 0.32 * t            # B down when warm
    g = wb.tint / 100.0
    f[:, :, 1] *= 1.0 - 0.22 * g            # G down = magenta
    return np.clip(f, 0, 255).astype(np.uint8)


def neutral_from_patch(bgr, x, y, r=6):
    """Temperature/tint that would make the patch at (x, y) neutral grey - the eyedropper."""
    h, w = bgr.shape[:2]
    x0, x1 = max(0, int(x) - r), min(w, int(x) + r + 1)
    y0, y1 = max(0, int(y) - r), min(h, int(y) + r + 1)
    patch = bgr[y0:y1, x0:x1].reshape(-1, 3).mean(0)
    b, g, rr = (float(v) + 1e-6 for v in patch)
    grey = (b + g + rr) / 3.0
    temp = float(np.clip((grey / rr - 1.0) / 0.32 * 100.0, -100, 100))
    tint = float(np.clip((1.0 - grey / g) / 0.22 * 100.0, -100, 100))
    return temp, tint


def apply_curve(bgr, cv: Curve):
    if not cv.active():
        return bgr
    return cv2.LUT(bgr, cv.lut())


def apply_mix(bgr, mix: ColourMix):
    """Per-hue-band hue/sat/lum, with soft wrap-around weights so bands blend."""
    if not mix.active():
        return bgr
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    H, S, V = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    dH = np.zeros_like(H)
    mS = np.ones_like(S)
    mV = np.ones_like(V)
    width = 22.0
    for name, centre in BANDS:
        h_amt, s_amt, l_amt = mix.hue.get(name, 0), mix.sat.get(name, 0), mix.lum.get(name, 0)
        if not (h_amt or s_amt or l_amt):
            continue
        d = np.abs(H - centre)
        d = np.minimum(d, 180 - d)                       # hue wraps at 180 in OpenCV
        w = np.clip(1.0 - d / width, 0, 1) ** 1.5
        if h_amt:
            dH += w * (h_amt / 100.0) * 12.0
        if s_amt:
            mS *= 1.0 + w * (s_amt / 100.0)
        if l_amt:
            mV *= 1.0 + w * (l_amt / 100.0) * 0.8
    hsv[:, :, 0] = (H + dH) % 180
    hsv[:, :, 1] = np.clip(S * mS, 0, 255)
    hsv[:, :, 2] = np.clip(V * mV, 0, 255)
    return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)


def apply_detail(bgr, dt: Detail, scale=1.0):
    """scale < 1 when working on a preview, so the radius matches what the full image will get."""
    if not dt.active():
        return bgr
    out = bgr
    if dt.denoise_colour > 0 or dt.denoise_luma > 0:
        h_l = dt.denoise_luma / 100.0 * 10.0
        h_c = dt.denoise_colour / 100.0 * 12.0
        out = cv2.fastNlMeansDenoisingColored(out, None, max(0.01, h_l), max(0.01, h_c), 7, 15)
    if dt.sharpen > 0:
        r = max(0.4, dt.radius * max(0.25, scale))
        blur = cv2.GaussianBlur(out, (0, 0), r)
        amt = dt.sharpen / 100.0 * 1.6
        out = cv2.addWeighted(out, 1 + amt, blur, -amt, 0)
    return out


def apply_geom(bgr, gm: Geometry):
    if not gm.active():
        return bgr
    out = bgr
    if abs(gm.angle) > 1e-6:
        h, w = out.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), gm.angle, _straighten_zoom(w, h, gm.angle))
        out = cv2.warpAffine(out, M, (w, h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    if gm.crop:
        h, w = out.shape[:2]
        x0, y0, x1, y1 = gm.crop
        a, b = int(max(0, x0) * w), int(max(0, y0) * h)
        c, d = int(min(1, x1) * w), int(min(1, y1) * h)
        if c - a > 8 and d - b > 8:
            out = out[b:d, a:c]
    if gm.rotate90:
        out = np.rot90(out, gm.rotate90 % 4).copy()
    if gm.flip_h:
        out = out[:, ::-1].copy()
    if gm.flip_v:
        out = out[::-1].copy()
    return out


def _straighten_zoom(w, h, angle):
    """Zoom just enough that straightening leaves no empty corners."""
    a = abs(np.radians(angle))
    if a < 1e-6:
        return 1.0
    return float((w * np.cos(a) + h * np.sin(a)) / w)


def develop(bgr, ed: PhotoEdit, scale=1.0, for_histogram=False):
    """The full develop pipeline, in the order a raw editor uses:
    heal -> lens -> white balance -> global tone -> curve -> HSL -> 3-way colour -> local adjustments
    -> control points -> detail -> effects -> geometry (crop/straighten) -> frame."""
    out = FX.heal(bgr, ed.heal)
    out = FX.lens(out, ed.lens)
    out = apply_wb(out, ed.wb)
    out = process(out, ed.grade, ed.mask if ed.mask.on else None)
    out = apply_curve(out, ed.curve)
    out = apply_mix(out, ed.mix)
    out = FX.colour_wheels(out, ed.wheels)
    out = FX.apply_locals(out, ed.locals)
    out = FX.selective(out, ed.points)
    if not for_histogram:
        out = apply_detail(out, ed.detail, scale)
        fx = ed.fx
        if fx.active():
            frame_kind, fx.frame = fx.frame, "none"          # frame goes on after the crop
            try:
                out = FX.effects(out, fx, scale)
            finally:
                fx.frame = frame_kind
        out = apply_geom(out, ed.geom)
        if ed.fx.frame != "none":
            out = FX.frame(out, ed.fx.frame, ed.fx.frame_colour)
    return out


def histogram(bgr, bins=128):
    """Per-channel and luma histograms, normalised 0..1, for the panel."""
    out = {}
    for i, k in enumerate(("b", "g", "r")):
        h = cv2.calcHist([bgr], [i], None, [bins], [0, 256]).ravel()
        out[k] = h / max(1.0, h.max())
    y = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h = cv2.calcHist([y], [0], None, [bins], [0, 256]).ravel()
    out["y"] = h / max(1.0, h.max())
    tot = float(y.size)
    out["clipped_black"] = float((y < 3).sum() / tot)
    out["clipped_white"] = float((y > 252).sum() / tot)
    return out


def auto_tone(bgr):
    """A sane one-click starting point: stretch the histogram, neutralise an obvious cast, lift flat images."""
    y = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    lo, hi = np.percentile(y, (1.0, 99.0))
    mid = float(np.median(y))
    g = Grade()
    if hi - lo < 215:
        g.contrast = float(np.clip((215 - (hi - lo)) * 0.42, 0, 34))
    g.exposure = float(np.clip((118 - mid) * 0.42, -38, 38))
    if lo > 12:
        g.blacks = -float(np.clip((lo - 12) * 0.7, 0, 26))
    if hi < 243:
        g.whites = float(np.clip((243 - hi) * 0.6, 0, 26))
    b, gg, r = [float(bgr[:, :, i].mean()) for i in range(3)]
    grey = (b + gg + r) / 3
    wb = WhiteBalance(temp_k=float(np.clip((grey / (r + 1e-6) - 1) / 0.32 * 100, -45, 45)),
                      tint=float(np.clip((1 - grey / (gg + 1e-6)) / 0.22 * 100, -35, 35)))
    sat = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[:, :, 1].mean()
    if sat < 70:
        g.vibrance = float(np.clip((70 - sat) * 0.7, 0, 32))
    return wb, g


# =================================================================== presets
BUILT_IN = {
    "As shot": {},
    "Auto": {"_auto": True},
    "Punchy": dict(grade=dict(contrast=20, clarity=22, vibrance=16, blacks=-10)),
    "Soft portrait": dict(grade=dict(contrast=-6, highlights=-14, shadows=10, vibrance=8, clarity=-8),
                          mix=dict(sat={"orange": 8}, lum={"orange": 6})),
    "Golden hour": dict(wb=dict(temp_k=28, tint=8), grade=dict(highlights=-12, shadows=8, vibrance=14, split=16)),
    "Moody blue": dict(wb=dict(temp_k=-26, tint=-6), grade=dict(contrast=16, shadows=-14, saturation=-8, vignette=20)),
    "Film matte": dict(grade=dict(fade=22, contrast=-6, blacks=12, saturation=-8),
                       curve=dict(shadows=14, highlights=-8)),
    "Black & white": dict(grade=dict(saturation=-100, contrast=18, clarity=16)),
    "High key": dict(grade=dict(exposure=16, highlights=-10, blacks=14, contrast=-8, fade=10)),
    "Landscape": dict(grade=dict(clarity=24, vibrance=20, contrast=12),
                      mix=dict(sat={"green": 14, "blue": 12}, lum={"blue": -8})),
    "Deep teal": dict(grade=dict(split=34, contrast=14, saturation=-4),
                      mix=dict(hue={"aqua": -8}, sat={"aqua": 14})),
    "Faded red": dict(grade=dict(fade=16, saturation=-12), mix=dict(sat={"red": 18}, lum={"red": 6})),
}
PRESET_NAMES = list(BUILT_IN)


def apply_preset(name, bgr=None):
    """Return a PhotoEdit for a preset. 'Auto' needs the image, the rest do not."""
    d = BUILT_IN.get(name, {})
    ed = PhotoEdit()
    if d.get("_auto"):
        if bgr is not None:
            ed.wb, ed.grade = auto_tone(bgr)
        return ed
    if "wb" in d:
        ed.wb = WhiteBalance(**d["wb"])
    if "grade" in d:
        ed.grade = Grade(**d["grade"])
    if "curve" in d:
        ed.curve = Curve(**d["curve"])
    if "mix" in d:
        ed.mix = ColourMix(**d["mix"])
    return ed


def user_presets_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".steady")
    d = os.path.join(base, "Steady") if os.environ.get("LOCALAPPDATA") else base
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "photo_presets.json")


def load_user_presets():
    try:
        with open(user_presets_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_user_preset(name, ed: PhotoEdit):
    p = load_user_presets()
    p[name] = ed.dict()
    with open(user_presets_path(), "w", encoding="utf-8") as f:
        json.dump(p, f, indent=1)
    return p
