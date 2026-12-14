"""Pro effects and effect settings (Beta 1.0 (2)).

Two things live here.

1. Settings for effects. Every effect keeps its main strength slider (fx[key] = 0..100) and can now have its own
   settings, stored in the same dict as "key.setting" (for example "rays.x" = 30). Older versions of Steady simply
   ignore those extra keys, so projects stay compatible both ways. Every effect also gets an Area: the whole frame,
   only inside a shape, or only outside it (an oval or a box you place, size and feather) - pixelate a face,
   blur only the background, glow only the sky.

2. Effects rebuilt to a modern standard, plus new ones. The light effects work in linear light (sRGB decoded) and
   build their glow from the actual bright parts of the picture through a blur pyramid at reduced size, then roll
   off softly instead of clipping - so they look like a lens and film, not an overlay. Flares and rays only appear
   where there is a real light (or where you place one).

Same rules as fx.py: BGR uint8 in and out, `i` is the frame index (photos use 0), sizes are fractions of the frame
so the preview and the export match, and the result is the same for the same frame every time (Echo is the one
exception by nature: it remembers the frames before it, and resets whenever playback jumps).
"""
import functools
import math

import cv2
import numpy as np

# ==================================================================================================== settings
# kind: "s" slider (lo, hi, default) | "c" choice (labels, default index) | "h" hue 0..360
# A setting named x / y (0..100) is a point: it can also be dragged on the picture.
AREA = [
    ("area", "Area", "c", ["Whole frame", "Inside shape", "Outside shape"], 0,
     "Where the effect shows: everywhere, only inside the shape or only outside it."),
    ("shape", "Shape", "c", ["Oval", "Box"], 0, "The shape of the area."),
    ("ax", "Area X", "s", 0, 100, 50, "Left to right. You can also drag the shape on the picture."),
    ("ay", "Area Y", "s", 0, 100, 50, "Top to bottom. You can also drag the shape on the picture."),
    ("aw", "Area width", "s", 2, 100, 40, "How wide the shape is."),
    ("ah", "Area height", "s", 2, 100, 40, "How tall the shape is."),
    ("feather", "Feather", "s", 0, 100, 35, "How softly the edge of the area fades."),
]
AREA_NAMES = [a[0] for a in AREA]
# effects that move or reshape the whole frame: an area makes no sense for them
NO_AREA = {"shake", "weave", "letterbox", "collage", "pulse", "zoom_hit", "flash", "grain_size", "flicker"}

_LIGHT_SRC = [("src", "Light from", "c", ["Brightest light", "Pick a spot"], 0,
               "Let Steady find the light, or put it where you want."),
              ("x", "Light X", "s", 0, 100, 50, "Where the light is, left to right (Pick a spot). Drag it on the picture too."),
              ("y", "Light Y", "s", 0, 100, 35, "Where the light is, top to bottom (Pick a spot). Drag it on the picture too.")]
_BEAT = [("bpm", "Tempo (BPM)", "s", 60, 180, 120, "Beats per minute: match your song."),
         ("sync", "Timing", "c", ["On the beat", "All the time"], 0, "Hit on every beat, or stay on.")]

PARAMS = {
    "grain": [("size", "Grain size", "s", 0, 100, 30, "From fine 35 mm stock to coarse 16 mm.")],
    "halation": [("size", "Spread", "s", 0, 100, 40, "How far the glow reaches from the bright edges."),
                 ("hue", "Colour", "h", 0, 360, 15, "The glow's colour. Film is red-orange.")],
    "bloom": [("size", "Size", "s", 0, 100, 50, "From a tight glow to a wide soft one."),
              ("thresh", "Threshold", "s", 0, 100, 40, "Lower: more of the picture glows. Higher: only the brightest."),
              ("warmth", "Warmth", "s", -100, 100, 0, "Cooler or warmer glow.")],
    "mist": [("size", "Size", "s", 0, 100, 45, "How far the haze spreads around the highlights.")],
    "leak": [("hue", "Colour", "h", 0, 360, 28, "Warm amber by default; try pink or teal."),
             ("side", "From", "c", ["Left", "Right", "Top", "Bottom"], 0, "Which edge the light leaks in from."),
             ("speed", "Speed", "s", 0, 100, 35, "How fast the light drifts in video.")],
    "chroma": [("style", "Colours", "c", ["Red and blue", "Purple and green"], 0, "Which colours split at the edges."),
               ("centre", "Clear centre", "s", 0, 100, 50, "How much of the middle stays clean.")],
    "shake": [("style", "Style", "c", ["Walking", "Running", "Impact"], 0,
               "Walking: a calm hand. Running: big steps. Impact: hard jolts."),
              ("speed", "Speed", "s", 25, 200, 100, "Slower or faster movement."),
              ("rotate", "Rotation", "s", 0, 100, 50, "How much the frame tilts."),
              ("blur", "Motion blur", "s", 0, 100, 60, "The smear a real camera records while moving.")],
    "rays": _LIGHT_SRC + [("length", "Length", "s", 0, 100, 55, "How far the rays reach."),
                          ("warmth", "Warmth", "s", -100, 100, 30, "Cool to golden rays.")],
    "streak": _LIGHT_SRC + [("length", "Length", "s", 0, 100, 60, "How long the streaks are."),
                            ("hue", "Colour", "h", 0, 360, 205, "Blue is the classic anamorphic colour."),
                            ("count", "Lights", "s", 1, 6, 3, "How many lights get a streak.")],
    "flare": _LIGHT_SRC,
    "zoom_blur": [("x", "Centre X", "s", 0, 100, 50, "Where the zoom rushes out from. Drag it on the picture too."),
                  ("y", "Centre Y", "s", 0, 100, 50, "Where the zoom rushes out from. Drag it on the picture too.")],
    "glitch": _BEAT + [("blocks", "Blocks", "s", 0, 100, 40, "How many slices jump sideways."),
                       ("split", "Colour split", "s", 0, 100, 60, "How far red and blue separate.")],
    "pixel": [("size", "Pixel size", "s", 0, 100, 45, "Small pixels to big chunky ones."),
              ("palette", "Colours", "c", ["Natural", "Arcade", "Game Boy", "Black and white"], 0,
               "Natural keeps the shot's colours; Arcade is punchy; Game Boy is four greens."),
              ("dither", "Dither", "s", 0, 100, 20, "The checker pattern old games used to fake more colours."),
              ("grid", "Pixel grid", "s", 0, 100, 0, "Thin lines between pixels, like an LED screen.")],
    "pulse": _BEAT[:1],
    "flash": _BEAT[:1],
    "rgb_split": _BEAT + [("angle", "Angle", "s", 0, 360, 20, "Which way the colours slide.")],
    "zoom_hit": _BEAT[:1] + [("blur", "Blur", "s", 0, 100, 60, "How much the hit smears.")],
    "focus": [("pos", "Position", "s", 0, 100, 50, "Where the sharp band sits, top to bottom."),
              ("band", "Sharp band", "s", 0, 100, 30, "How tall the sharp part is."),
              ("angle", "Angle", "s", -90, 90, 0, "Tilt the band.")],
    "motion_blur": [("angle", "Angle", "s", 0, 180, 0, "The direction of the movement."),
                    ("length", "Length", "s", 0, 100, 50, "How long the smear is.")],
    "spin_blur": [("x", "Centre X", "s", 0, 100, 50, "The centre of the spin. Drag it on the picture too."),
                  ("y", "Centre Y", "s", 0, 100, 50, "The centre of the spin. Drag it on the picture too.")],
    "echo": [("length", "Length", "s", 0, 100, 55, "How long the trail lasts."),
             ("style", "Style", "c", ["Trail", "Ghost"], 0, "Trail keeps the bright parts; Ghost blends every frame.")],
    "sweep": [("angle", "Angle", "s", -90, 90, 25, "The angle of the light band."),
              ("width", "Width", "s", 0, 100, 30, "How wide the band of light is."),
              ("speed", "Speed", "s", 0, 100, 40, "How often it crosses the frame."),
              ("hue", "Colour", "h", 0, 360, 40, "The colour of the light."),
              ("pos", "Position", "s", 0, 100, 50, "Where the band is in a photo.")],
    "fisheye": [("mode", "Shape", "c", ["Bulge", "Pinch"], 0, "Push the middle out or pull it in."),
                ("x", "Centre X", "s", 0, 100, 50, "The centre of the warp. Drag it on the picture too."),
                ("y", "Centre Y", "s", 0, 100, 50, "The centre of the warp. Drag it on the picture too.")],
    "bokeh": [("kind", "Bokeh shape", "c", ["Round", "Hexagon", "Heart", "Star"], 0,
               "The shape bright lights take when out of focus."),
              ("shine", "Highlights", "s", 0, 100, 60, "How much bright points bloom into discs.")],
    "thermal": [("palette", "Camera", "c", ["Thermal", "Night vision", "Infrared"], 0,
                 "A heat camera, green night vision or infrared film (pink leaves).")],
    "vignette": [("size", "Size", "s", 0, 100, 50, "How far in the darkening reaches."),
                 ("soft", "Softness", "s", 0, 100, 60, "A hard edge or a gentle fall-off."),
                 ("round", "Roundness", "s", 0, 100, 50, "Follow the frame's shape or make a circle."),
                 ("colour", "Colour", "c", ["Black", "White"], 0, "Darken or brighten the edges.")],
    "wave": [("size", "Wave size", "s", 0, 100, 50, "Small ripples to big swells."),
             ("speed", "Speed", "s", 0, 100, 40, "How fast it moves in video."),
             ("dir", "Direction", "c", ["Sideways", "Up and down", "Both"], 2, "Which way the picture wobbles.")],
    "ribbed": [("width", "Rib width", "s", 0, 100, 35, "Thin reeds to wide flutes."),
               ("angle", "Angle", "s", -90, 90, 0, "Vertical ribs, or tilt them."),
               ("shine", "Shine", "s", 0, 100, 40, "Light catching the edge of each rib.")],
}


def schema(key):
    """All settings of an effect: its own, then the Area ones (unless the effect moves the whole frame)."""
    own = list(PARAMS.get(key, []))
    return own + ([] if key in NO_AREA else AREA)


def default(key, name):
    for s in schema(key):
        if s[0] == name:
            return float(s[4] if s[2] == "c" else s[5])
    return 0.0


def is_param(k):
    return "." in str(k)


class P:
    """Reads one effect's settings out of the fx dict: p("x") -> value or its default."""

    def __init__(self, fx, key):
        self.fx, self.key = fx or {}, key

    def __call__(self, name):
        v = self.fx.get(self.key + "." + name)
        return default(self.key, name) if v is None else float(v)


def point_names(key):
    """The (x, y) setting pair of an effect that has a point, else None."""
    names = {s[0] for s in PARAMS.get(key, [])}
    return ("x", "y") if {"x", "y"} <= names else None


# ==================================================================================================== area
@functools.lru_cache(maxsize=16)
def _area_mask(h, w, shape, ax, ay, aw, ah, feather):
    sw = 256
    sh = max(8, int(round(sw * h / w)))
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    nx, ny = (xx + 0.5) / sw, (yy + 0.5) / sh
    rx, ry = max(0.01, aw / 200.0), max(0.01, ah / 200.0)
    dx, dy = (nx - ax / 100.0) / rx, (ny - ay / 100.0) / ry
    d = np.sqrt(dx * dx + dy * dy) if shape == 0 else np.maximum(np.abs(dx), np.abs(dy))
    f = max(0.02, feather / 100.0)
    m = np.clip((1.0 + f * 0.5 - d) / f, 0, 1)
    m = m * m * (3 - 2 * m)
    return cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)


def apply_area(before, after, key, p):
    mode = int(round(p("area")))
    if key in NO_AREA or mode == 0 or before.shape != after.shape:
        return after
    h, w = before.shape[:2]
    m = _area_mask(h, w, int(round(p("shape"))), p("ax"), p("ay"), p("aw"), p("ah"), p("feather"))
    if mode == 2:
        m = 1.0 - m
    m3 = cv2.merge([m, m, m])
    out = before.astype(np.float32) + (after.astype(np.float32) - before.astype(np.float32)) * m3
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


# ==================================================================================================== light helpers
LUMA_LIN = np.float32([0.0722, 0.7152, 0.2126])          # BGR, linear light


@functools.lru_cache(maxsize=1)
def _lut_to_lin():
    x = np.arange(256, dtype=np.float32) / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


@functools.lru_cache(maxsize=1)
def _lut_to_srgb():
    """Linear 0..4 in 8192 steps -> sRGB byte, with a soft shoulder so glows roll off instead of clipping."""
    x = np.arange(8192, dtype=np.float32) / 2048.0
    x = x / (1.0 + np.maximum(x - 0.9, 0.0) * 0.9)
    x = np.clip(x, 0.0, 1.0)
    s = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return np.clip(s * 255.0 + 0.5, 0, 255).astype(np.uint8)


def to_lin(bgr):
    return _lut_to_lin()[bgr]


def to_srgb(lin):
    return _lut_to_srgb()[np.clip(lin * 2048.0, 0, 8191).astype(np.int32)]


def luma(lin):
    return lin @ LUMA_LIN


def smooth(x, sigma_frac, ref):
    """Gaussian blur, sigma = sigma_frac * short side, done at a reduced size for big radii (same look, fast)."""
    h, w = ref.shape[:2]
    sigma = max(0.5, sigma_frac * min(h, w))
    k = 1
    while sigma / k > 10 and min(h, w) / (k * 2) > 32:
        k *= 2
    if k == 1:
        return cv2.GaussianBlur(x, (0, 0), sigma)
    small = cv2.resize(x, (max(2, w // k), max(2, h // k)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / k)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def soft_step(y, lo, width):
    m = np.clip((y - lo) / max(1e-4, width), 0, 1)
    return m * m * (3 - 2 * m)


def bright_level(y, q=99.6):
    return float(np.percentile(y[::4, ::4], q))


def hue_bgr(hue, sat=1.0):
    """A colour from a hue in degrees, as linear-light BGR (bright, normalised so the brightest channel is 1)."""
    hsv = np.uint8([[[int(hue / 2) % 180, int(255 * sat), 255]]])
    c = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0]
    lin = _lut_to_lin()[c].astype(np.float32)
    return lin / max(1e-4, float(lin.max()))


def _peaks(y, top, n=3):
    """Up to n brightest separate compact lights (x, y, strength), as fractions. Open sky never counts."""
    h, w = y.shape
    sw = 160
    sh = max(8, int(sw * h / w))
    ys = cv2.GaussianBlur(cv2.resize(y, (sw, sh), interpolation=cv2.INTER_AREA), (0, 0), 1.0)
    dil = cv2.dilate(ys, np.ones((9, 9), np.uint8))
    lit = (ys > top * 0.35).astype(np.float32)               # dark objects don't count as surroundings
    around = cv2.GaussianBlur(ys * lit, (0, 0), sw * 0.08) / (cv2.GaussianBlur(lit, (0, 0), sw * 0.08) + 1e-4)
    cand = np.argwhere((ys >= dil) & (ys > top * 0.97) & (ys > around * 1.2))
    picked = []
    for v, c, r in sorted(((float(ys[r, c]), c, r) for r, c in cand), reverse=True):
        if all(abs(c - c2) > sw * 0.15 or abs(r - r2) > sh * 0.15 for _v, c2, r2 in picked):
            picked.append((v, c, r))
        if len(picked) >= n:
            break
    return [((c + 0.5) / sw, (r + 0.5) / sh, v) for v, c, r in picked]


def _lights(lin, y, p, n):
    """Where the lights are: found in the picture, or the spot the user picked."""
    top = bright_level(y, 99.8)
    if p("src") >= 0.5:
        return [(p("x") / 100.0, p("y") / 100.0, max(0.6, top))]
    if top < 0.25:
        return []
    return _peaks(y, top, n)


def _t(i, fps):
    return float(i) / max(1.0, float(fps))


# ==================================================================================================== light
def halation(bgr, amount, i, fps, p):
    """Film halation: light bouncing off the film base makes a coloured (red-orange) glow hug every bright edge while
    the picture itself stays sharp."""
    a = amount / 100.0
    lin = to_lin(bgr)
    y = luma(lin)
    top = max(0.15, bright_level(y, 99.5))
    hi = lin * soft_step(y, top * 0.45, top * 0.5)[..., None]
    s = 0.4 + p("size") / 60.0
    glow = smooth(hi, 0.004 * s, bgr) * 0.6 + smooth(hi, 0.013 * s, bgr) * 0.8
    tint = hue_bgr(p("hue"), 0.95)
    halo = (glow @ np.float32([0.2, 0.5, 0.3]))[..., None] * tint
    return to_srgb(lin + halo * (1.7 * a))


def bloom(bgr, amount, i, fps, p):
    """Soft bloom: highlights spread a wide, colour-true glow, lifting the image without washing it out."""
    a = amount / 100.0
    lin = to_lin(bgr)
    y = luma(lin)
    top = max(0.1, bright_level(y, 99.5))
    th = 0.1 + 0.75 * p("thresh") / 100.0
    hi = lin * soft_step(y, top * th, top * 0.5)[..., None]
    s = 0.35 + p("size") / 60.0
    glow = smooth(hi, 0.006 * s, bgr) * 0.35 + smooth(hi, 0.02 * s, bgr) * 0.4 + smooth(hi, 0.06 * s, bgr) * 0.45
    wm = p("warmth") / 100.0
    glow = glow * np.float32([1 - 0.35 * wm, 1.0, 1 + 0.35 * wm])
    return to_srgb(lin + glow * (1.4 * a))


def mist(bgr, amount, i, fps, p):
    """Pro-Mist haze, the black diffusion filter of music videos: highlights melt into a creamy halo and the picture
    softens a touch, while blacks stay black - no grey wash."""
    a = amount / 100.0
    lin = to_lin(bgr)
    y = luma(lin)
    top = max(0.2, bright_level(y, 99.0))
    hi = lin * soft_step(y, top * 0.55, top * 0.4)[..., None]
    s = 0.4 + p("size") / 60.0
    halo = smooth(hi, 0.012 * s, bgr) * 0.6 + smooth(hi, 0.04 * s, bgr) * 0.5
    soft = smooth(lin, 0.0025, bgr)
    out = lin * (1 - 0.35 * a) + soft * (0.35 * a) + halo * (0.7 * a)
    return to_srgb(out)


def leak(bgr, amount, i, fps, p):
    """Light leak: warm, soft light washes in from an edge and drifts - large out-of-focus shapes added as light
    (screen), so it never looks pasted on."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    t = _t(i, fps) * (0.2 + p("speed") / 40.0)
    sw = 160
    sh = max(8, int(sw * h / w))
    side = int(round(p("side")))
    base = hue_bgr(p("hue"), 0.85)
    alt = hue_bgr(p("hue") - 25, 0.75)
    hot = hue_bgr(p("hue") + 12, 0.45)
    cols = [base, alt, hot, base]
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    rng = np.random.default_rng(5)
    acc = np.zeros((sh, sw, 3), np.float32)
    for k in range(5):
        ph = rng.random() * 6.28
        along = 0.15 + 0.7 * rng.random() + 0.18 * math.sin(t * 0.6 + ph)
        depth = 0.02 + 0.14 * k / 4 + 0.08 * math.sin(t * 0.45 + ph * 1.7)
        if side == 0:
            cx, cy = depth * sw, along * sh
        elif side == 1:
            cx, cy = (1 - depth) * sw, along * sh
        elif side == 2:
            cx, cy = along * sw, depth * sh
        else:
            cx, cy = along * sw, (1 - depth) * sh
        rad = min(sw, sh) * (0.16 + 0.24 * rng.random())
        d = ((xx - cx) ** 2 + (yy - cy) ** 2) / (rad * rad)
        acc += np.exp(-d)[..., None] * cols[k % 4] * (0.55 + 0.45 * math.sin(t * 0.9 + ph * 2) ** 2)
    acc = cv2.resize(cv2.GaussianBlur(acc, (0, 0), 6), (w, h), interpolation=cv2.INTER_CUBIC)
    lin = np.clip(to_lin(bgr), 0, 1)
    out = 1 - (1 - lin) * (1 - np.clip(acc * (0.75 * a), 0, 1))
    return to_srgb(out)


def rays(bgr, amount, i, fps, p):
    """Light rays: the brightest light in the shot (or a sun placed where you pick) throws soft beams across the
    frame, cut by whatever stands in front of it. They shimmer gently in video."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    lin = to_lin(bgr)
    y = luma(lin)
    lights = _lights(lin, y, p, 1)
    if not lights:
        return bgr
    px, py, _v = lights[0]
    k = 4
    sw, sh = max(8, w // k), max(8, h // k)
    ys = cv2.resize(y, (sw, sh), interpolation=cv2.INTER_AREA)
    top = max(0.05, bright_level(y, 99.7))
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    if p("src") >= 0.5:      # a picked spot: a sun placed there, blocked by whatever dark stands in front of it
        asp = sw / float(sh)
        d2 = ((xx / sw - px) * asp) ** 2 + (yy / sh - py) ** 2
        sun = np.exp(-d2 / 0.004) * 2.5 + np.exp(-d2 / 0.02) * 0.6
        open_sky = soft_step(ys, top * 0.25, top * 0.35)
        src = (sun * open_sky)[..., None] * np.float32([0.85, 0.95, 1.0])
    else:
        src = cv2.resize(lin, (sw, sh), interpolation=cv2.INTER_AREA) * soft_step(ys, top * 0.9, top * 0.1)[..., None]
    src = src.astype(np.float32)
    scx, scy = px * sw, py * sh
    out_r = src.copy()
    step = 1.0 + 0.02 * (0.5 + 1.5 * p("length") / 100.0)
    for _ in range(7):           # radial blur by doubling: each pass twice as long as the last
        M = np.float32([[step, 0, scx * (1 - step)], [0, step, scy * (1 - step)]])
        out_r = cv2.addWeighted(out_r, 0.5, cv2.warpAffine(out_r, M, (sw, sh), flags=cv2.INTER_LINEAR,
                                                           borderMode=cv2.BORDER_CONSTANT), 0.5, 0)
        step = 1.0 + (step - 1.0) * 2
    dist = np.sqrt((xx - scx) ** 2 + (yy - scy) ** 2) / max(sw, sh)
    out_r = out_r * np.exp(-dist / (0.2 + 0.5 * p("length") / 100.0))[..., None]
    out_r = cv2.resize(cv2.GaussianBlur(out_r, (0, 0), 1.0), (w, h), interpolation=cv2.INTER_LINEAR)
    t = _t(i, fps)
    shimmer = 1.0 + 0.07 * math.sin(t * 2.1) + 0.05 * math.sin(t * 3.7 + 1)
    wm = p("warmth") / 100.0
    tint = np.float32([1.0 - 0.3 * wm, 1.0 - 0.08 * wm, 1.0])
    return to_srgb(lin + out_r * tint * (0.5 * a * shimmer))


def streak(bgr, amount, i, fps, p):
    """Anamorphic flare: each real light gets one long, razor-thin horizontal streak with a coloured core and a
    faint wider glow - the car-commercial / sci-fi look."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    lin = to_lin(bgr)
    y = luma(lin)
    lights = _lights(lin, y, p, int(round(p("count"))))
    if not lights:
        return bgr
    xs = np.arange(w, dtype=np.float32)
    ys = np.arange(h, dtype=np.float32)
    L = 0.05 + 0.3 * p("length") / 100.0
    acc = np.zeros((h, w), np.float32)
    for px, py, v in lights:
        dx = np.abs(xs - px * w) / w
        prof = np.exp(-dx / L) * 0.7 + np.exp(-dx / (L * 3.5)) * 0.3
        thin = np.exp(-0.5 * ((ys - py * h) / (0.0028 * h)) ** 2)
        wide = np.exp(-0.5 * ((ys - py * h) / (0.012 * h)) ** 2) * 0.25
        acc += np.outer(thin + wide, prof) * float(v)
    tint = hue_bgr(p("hue"), 0.85)
    return to_srgb(lin + acc[..., None] * tint * (1.1 * a))


def sweep(bgr, amount, i, fps, p):
    """Light sweep: a band of light glides across the frame, like the shine running over a car in an ad. In a photo
    it stays where you put it."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    ang = math.radians(p("angle"))
    nx = (np.arange(w, dtype=np.float32) - w / 2) / max(h, w)
    ny = (np.arange(h, dtype=np.float32) - h / 2) / max(h, w)
    coord = nx[None, :] * math.cos(ang) + ny[:, None] * math.sin(ang)
    if i == 0:
        pos = (p("pos") / 100.0 - 0.5) * 1.3
    else:
        period = 4.5 - 3.5 * p("speed") / 100.0
        ph = (_t(i, fps) % period) / period
        pos = -0.85 + 1.7 * ph
    width = 0.02 + 0.12 * p("width") / 100.0
    band = np.exp(-0.5 * ((coord - pos) / width) ** 2) + 0.35 * np.exp(-0.5 * ((coord - pos) / (width * 3.5)) ** 2)
    lin = to_lin(bgr)
    y = luma(lin)
    lift = (0.25 + 0.75 * np.sqrt(np.clip(y, 0, 1)))       # shine catches the lit surfaces most
    col = hue_bgr(p("hue"), 0.35)
    return to_srgb(lin + (band * lift)[..., None] * col * (0.9 * a))


# ==================================================================================================== lens
def chroma(bgr, amount, i, fps, p):
    """Lens fringe: two colours drift apart towards the corners like a real wide lens."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    s = 0.008 * a
    out = bgr.copy()
    for ch, sc in ((2, 1 + s), (0 if p("style") < 0.5 else 1, 1 - s)):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, sc)
        out[..., ch] = cv2.warpAffine(bgr[..., ch], M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    if p("style") >= 0.5:      # purple / green: blue rides with red
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, 1 + s)
        out[..., 0] = cv2.warpAffine(bgr[..., 0], M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    yy, xx = np.ogrid[:h, :w]
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / 1.414
    c0 = 0.6 * p("centre") / 100.0
    m = (np.clip((r - c0) / max(0.05, 1 - c0), 0, 1) ** 1.4).astype(np.float32)[..., None]
    return np.clip(bgr * (1 - m) + out * m + 0.5, 0, 255).astype(np.uint8)


def focus(bgr, amount, i, fps, p):
    """Cinematic focus (tilt-shift): the frame falls softly out of focus around a sharp band you place and tilt."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    lin = to_lin(bgr)
    b1 = smooth(lin, 0.004 + 0.006 * a, bgr)
    b2 = smooth(lin, 0.012 + 0.02 * a, bgr)
    ang = math.radians(p("angle"))
    nx = np.linspace(-1, 1, w, dtype=np.float32)[None, :] * (w / max(h, w))
    ny = np.linspace(-1, 1, h, dtype=np.float32)[:, None] * (h / max(h, w))
    c = (p("pos") / 100.0 * 2 - 1) * (h / max(h, w))
    d = np.abs(-nx * math.sin(ang) + ny * math.cos(ang) - c)
    band = 0.03 + 0.5 * p("band") / 100.0
    d = np.clip((d - band) / 0.55, 0, 1)
    m1 = np.clip(d * 2, 0, 1)[..., None]
    m2 = np.clip(d * 1.4 - 0.25, 0, 1)[..., None]
    out = lin * (1 - m1) + b1 * m1
    out = out * (1 - m2) + b2 * m2
    return to_srgb(out)


_BOKEH_SHAPES = {}


def _bokeh_kernel(shape, r):
    key = (shape, r)
    if key in _BOKEH_SHAPES:
        return _BOKEH_SHAPES[key]
    n = 2 * r + 1
    s = 4
    big = np.zeros((n * s, n * s), np.uint8)
    c = n * s / 2.0
    R = r * s
    if shape == 0:
        cv2.circle(big, (int(c), int(c)), int(R), 255, -1, cv2.LINE_AA)
    elif shape == 1:
        pts = [(c + R * math.cos(math.radians(30 + 60 * k)), c + R * math.sin(math.radians(30 + 60 * k))) for k in range(6)]
        cv2.fillPoly(big, [np.int32(pts)], 255, cv2.LINE_AA)
    elif shape == 2:
        tt = np.linspace(0, 2 * math.pi, 120)
        xs = 16 * np.sin(tt) ** 3
        ys = -(13 * np.cos(tt) - 5 * np.cos(2 * tt) - 2 * np.cos(3 * tt) - np.cos(4 * tt))
        pts = np.stack([c + xs / 17 * R, c + ys / 17 * R + R * 0.08], 1)
        cv2.fillPoly(big, [np.int32(pts)], 255, cv2.LINE_AA)
    else:
        pts = []
        for k in range(10):
            rr = R if k % 2 == 0 else R * 0.45
            an = math.radians(-90 + 36 * k)
            pts.append((c + rr * math.cos(an), c + rr * math.sin(an)))
        cv2.fillPoly(big, [np.int32(pts)], 255, cv2.LINE_AA)
    k = cv2.resize(big, (n, n), interpolation=cv2.INTER_AREA).astype(np.float32)
    k /= max(1e-6, k.sum())
    if len(_BOKEH_SHAPES) > 32:
        _BOKEH_SHAPES.clear()
    _BOKEH_SHAPES[key] = k
    return k


def bokeh(bgr, amount, i, fps, p):
    """Lens blur: a real out-of-focus look - bright points open into discs (or hexagons, hearts, stars) instead of
    smearing. Use the Area to keep your subject sharp."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    k = 2 if min(h, w) > 500 else 1
    sw, sh = max(8, w // k), max(8, h // k)
    lin = cv2.resize(to_lin(bgr), (sw, sh), interpolation=cv2.INTER_AREA)
    y = luma(lin)
    top = max(0.2, bright_level(y, 99.5))
    gain = 1.0 + 3.0 * p("shine") / 100.0 * soft_step(y, top * 0.6, top * 0.35)
    boosted = lin * gain[..., None]
    r = max(1, int(round(min(sw, sh) * 0.03 * a)))
    ker = _bokeh_kernel(int(round(p("kind"))), r)
    blurred = cv2.filter2D(boosted, -1, ker, borderType=cv2.BORDER_REFLECT)
    bl = luma(blurred)                 # bring the boosted highlights back down, keeping the shapes bright
    blurred = blurred / (1.0 + np.maximum(bl - 1.0, 0) * 0.5)[..., None]
    up = cv2.resize(blurred, (w, h), interpolation=cv2.INTER_LINEAR)
    return to_srgb(up)


def vignette(bgr, amount, i, fps, p):
    """Vignette: the edges darken (or brighten) towards the corners - size, softness and roundness are yours."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    rnd = p("round") / 100.0
    sx = 1.0 * (1 - rnd) + (max(h, w) / w) * rnd
    sy = 1.0 * (1 - rnd) + (max(h, w) / h) * rnd
    xx = np.linspace(-1, 1, w, dtype=np.float32)[None, :] / sx
    yy = np.linspace(-1, 1, h, dtype=np.float32)[:, None] / sy
    d = np.sqrt(xx * xx + yy * yy)
    inner = 1.25 - 0.8 * p("size") / 100.0
    soft = 0.15 + 0.9 * p("soft") / 100.0
    m = np.clip((d - inner + soft) / soft, 0, 1)
    m = (m * m * (3 - 2 * m) * a)[..., None]
    lin = to_lin(bgr)
    out = lin * (1 - m) + (m if p("colour") >= 0.5 else 0.0)
    return to_srgb(out)


@functools.lru_cache(maxsize=8)
def _warp_maps(h, w, kind, amt, cx, cy):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    s = float(max(h, w))
    x0, y0 = cx * w, cy * h
    dx, dy = (xx - x0) / s, (yy - y0) / s
    r = np.sqrt(dx * dx + dy * dy)
    t = np.clip(r / 0.55, 0, 1)
    if kind == 0:                                  # bulge
        f = 1.0 - amt * 0.8 * (1 - t) ** 2
    else:                                          # pinch
        f = 1.0 + amt * 0.9 * (1 - t) ** 2
    return (x0 + dx * f * s).astype(np.float32), (y0 + dy * f * s).astype(np.float32)


def fisheye(bgr, amount, i, fps, p):
    """Lens warp: the middle of the picture bulges towards you (or pinches away), centred where you choose."""
    h, w = bgr.shape[:2]
    a = round(amount / 100.0, 2)
    mx, my = _warp_maps(h, w, int(round(p("mode"))), a, round(p("x") / 100.0, 3), round(p("y") / 100.0, 3))
    return cv2.remap(bgr, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ==================================================================================================== motion
def _blur_dir(img, angle_deg, length_px):
    n = max(3, int(length_px) | 1)
    ker = np.zeros((n, n), np.float32)
    c = n // 2
    dx, dy = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    cv2.line(ker, (int(round(c - dx * c)), int(round(c - dy * c))), (int(round(c + dx * c)), int(round(c + dy * c))),
             1.0, 1, cv2.LINE_AA)
    ker /= max(1e-6, ker.sum())
    return cv2.filter2D(img, -1, ker, borderType=cv2.BORDER_REFLECT)


def motion_blur(bgr, amount, i, fps, p):
    """Motion blur: the picture smears in one direction, as if the camera whipped past - set the angle and length."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    k = 2 if min(h, w) > 500 else 1
    small = cv2.resize(bgr, (w // k, h // k), interpolation=cv2.INTER_AREA) if k > 1 else bgr
    L = min(h, w) / k * (0.01 + 0.12 * p("length") / 100.0)
    b = _blur_dir(small, p("angle"), L)
    if k > 1:
        b = cv2.resize(b, (w, h), interpolation=cv2.INTER_LINEAR)
    mix = min(1.0, 0.25 + a)
    return cv2.addWeighted(bgr, 1 - mix, b, mix, 0)


def spin_blur(bgr, amount, i, fps, p):
    """Spin blur: the picture whirls around a centre you place - sharp in the middle, spinning at the edges."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    k = 2 if min(h, w) > 500 else 1
    sw, sh = w // k, h // k
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32)
    cx, cy = p("x") / 100.0 * sw, p("y") / 100.0 * sh
    acc = np.zeros_like(small)
    n = 13
    span = 14.0 * a
    for j in range(n):
        ang = (j / (n - 1) - 0.5) * span
        M = cv2.getRotationMatrix2D((cx, cy), ang, 1.0)
        acc += cv2.warpAffine(small, M, (sw, sh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    acc = cv2.resize(acc / n, (w, h), interpolation=cv2.INTER_LINEAR)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - cx * k) / max(h, w)) ** 2 + ((yy - cy * k) / max(h, w)) ** 2)
    m = np.clip(r * 3.0 - 0.1, 0, 1)[..., None]
    return np.clip(bgr * (1 - m) + acc * m + 0.5, 0, 255).astype(np.uint8)


@functools.lru_cache(maxsize=4)
def _shake_path(seed, style, dur=120.0):
    """A handheld path sampled at 1 kHz: a hand that drifts and is pulled back to the subject, irregular step jolts."""
    hz = 1000
    n = int(dur * hz)
    rng = np.random.default_rng(seed)

    def band(sig_s, amp):
        kk = max(1, int(sig_s * hz))
        wv = rng.normal(0, 1, n + 6 * kk)
        g = np.exp(-0.5 * (np.arange(-3 * kk, 3 * kk + 1) / kk) ** 2)
        x = np.convolve(wv, g / g.sum(), "same")[3 * kk: 3 * kk + n]
        return x / (x.std() + 1e-9) * amp

    def walk(amp, sm, pull):
        # a leaky integrator (x[j] = x[j-1]*q + v[j]) done as a one-pole filter, fast
        v = band(sm, 1.0) / hz
        q = 1.0 - 1.0 / (pull * hz)
        x = _one_pole(v, q)
        return x / (x.std() + 1e-9) * amp

    dx = walk(1.0, 0.05, 0.7) + band(0.035, 0.12)
    dy = walk(0.8, 0.05, 0.7) + band(0.035, 0.12)
    rot = walk(1.0, 0.08, 0.9) + band(0.04, 0.15)
    step = {0: (0.36, 0.5, 0.9), 1: (0.27, 0.34, 1.6), 2: (0.5, 1.4, 3.2)}[style]
    tt = rng.uniform(0.05, 0.3)
    side = 1
    while tt < dur:
        i0 = int(tt * hz)
        q = np.arange(min(n - i0, 400)) / hz
        tau = rng.uniform(0.025, 0.045)
        hh = (q / tau) * np.exp(1 - q / tau)
        hard = rng.uniform(0.6, 1.3) * step[2]
        dy[i0:i0 + len(q)] += hh * 0.9 * hard
        dx[i0:i0 + len(q)] += hh * side * 0.3 * hard
        rot[i0:i0 + len(q)] += hh * side * 0.4 * hard
        side = -side
        tt += rng.uniform(step[0], step[1])
    return dx.astype(np.float32), dy.astype(np.float32), rot.astype(np.float32)


def _one_pole(v, q):
    """y[j] = q*y[j-1] + v[j], in blocks (exact, and fast in numpy)."""
    n = len(v)
    out = np.empty(n)
    B = 512
    powers = q ** np.arange(1, B + 1)
    carry = 0.0
    for s0 in range(0, n, B):
        blk = v[s0:s0 + B]
        m = len(blk)
        pw = powers[:m]
        # y_k = q^(k+1)*carry + sum_{j<=k} q^(k-j) v_j  ->  scaled cumulative sum
        inv = 1.0 / pw
        y = pw * (np.cumsum(blk * inv * q) / q)
        y = y + pw * carry
        out[s0:s0 + m] = y
        carry = y[-1]
    return out


def shake(bgr, amount, i, fps, p):
    """Camera shake: real handheld movement - the hand drifting, jolts at each step, a touch of tilt - with the
    motion blur a real camera records."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    style = int(round(p("style")))
    dx, dy, rot = _shake_path(7, style)
    s = min(h, w)
    amp = {0: 1.0, 1: 1.3, 2: 1.0}[style]
    ampx, ampy, ampr = 0.022 * s * a * amp, 0.02 * s * a * amp, 1.6 * a * p("rotate") / 50.0
    zoom = 1.02 + 0.06 * a * amp
    t0 = _t(i, fps) * p("speed") / 100.0
    blur = p("blur") / 100.0
    n = 1 if blur <= 0 else 7
    acc = np.zeros((h, w, 3), np.float32)
    for j in range(n):
        off = ((j / (n - 1) - 0.5) / (2 * max(1.0, fps)) * blur) if n > 1 else 0.0
        kk = int(((t0 + off) % 119.0) * 1000)
        M = cv2.getRotationMatrix2D((w / 2, h / 2), float(rot[kk] * ampr), zoom)
        M[0, 2] += float(dx[kk] * ampx)
        M[1, 2] += float(dy[kk] * ampy)
        acc += cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return np.clip(acc / n + 0.5, 0, 255).astype(np.uint8)


def _beat(i, fps, p, beats=1.0):
    """(phase 0..1 within the beat, envelope 1 -> 0 after each hit). 'All the time' keeps the envelope at 1."""
    period = 60.0 / max(30.0, p("bpm")) * beats
    ph = (_t(i, fps) % period) / period
    if p("sync") >= 0.5:
        return ph, 1.0
    return ph, math.exp(-ph * 5.0)


def zoom_hit(bgr, amount, i, fps, p):
    """Zoom-blur hit: on every beat the frame punches in with a radial motion blur that settles in a fraction of a
    second - the impact cut of car edits and sports reels."""
    a = amount / 100.0
    period = 60.0 / max(30.0, p("bpm"))
    ph = (_t(i, fps) % period) / period
    e = math.exp(-ph * 6.0)
    if e < 0.02:
        return bgr
    h, w = bgr.shape[:2]
    z = 1.0 + 0.10 * a * e
    blur = 0.06 * a * e * p("blur") / 60.0
    acc = np.zeros((h, w, 3), np.float32)
    n = 9 if blur > 0.002 else 1
    for j in range(n):
        sc = z * (1.0 + blur * j / max(1, n - 1))
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, sc)
        acc += cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return np.clip(acc / n * (1.0 + 0.12 * a * e) + 0.5, 0, 255).astype(np.uint8)


def zoom_blur(bgr, amount, i, fps, p):
    """Zoom blur: the picture rushes out from a centre you choose; the centre stays sharp."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    k = 2 if min(h, w) > 500 else 1
    sw, sh = w // k, h // k
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32)
    cx, cy = p("x") / 100.0 * sw, p("y") / 100.0 * sh
    acc = np.zeros_like(small)
    n = 14
    for j in range(n):
        sc = 1.0 + 0.14 * a * j / n
        M = cv2.getRotationMatrix2D((cx, cy), 0, sc)
        acc += cv2.warpAffine(small, M, (sw, sh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    acc = cv2.resize(acc / n, (w, h), interpolation=cv2.INTER_LINEAR)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - cx * k) / (w / 2)) ** 2 + ((yy - cy * k) / (h / 2)) ** 2)
    m = np.clip(r * 1.2 - 0.15, 0, 1)[..., None]
    return np.clip(bgr * (1 - m) + acc * m + 0.5, 0, 255).astype(np.uint8)


def rgb_split(bgr, amount, i, fps, p):
    """RGB split: the colour channels slide apart - on the beat or all the time - clean and modern, no torn bands."""
    a = amount / 100.0
    _ph, e = _beat(i, fps, p)
    e = 0.25 + 0.75 * e if p("sync") < 0.5 else 1.0
    h, w = bgr.shape[:2]
    off = 0.012 * min(h, w) * a * e
    ang = math.radians(p("angle"))
    ox, oy = off * math.cos(ang), off * math.sin(ang)
    out = bgr.copy()
    for ch, sgn in ((2, 1), (0, -1)):
        M = np.float32([[1, 0, sgn * ox], [0, 1, sgn * oy]])
        out[..., ch] = cv2.warpAffine(bgr[..., ch], M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return out


def glitch(bgr, amount, i, fps, p):
    """Glitch: on the beat, a few clean slices of the picture jump sideways and the colours split - a crisp digital
    hit that settles instantly, not a noisy mess."""
    a = amount / 100.0
    _ph, e = _beat(i, fps, p)
    h, w = bgr.shape[:2]
    beat_no = int(_t(i, fps) / (60.0 / max(30.0, p("bpm"))))
    hit = e if p("sync") < 0.5 else 0.6 + 0.4 * abs(math.sin(i * 1.7))
    if hit < 0.05:
        return bgr
    rng = np.random.default_rng((beat_no * 7919 + (0 if p("sync") < 0.5 else int(i))) & 0x7FFFFFFF)
    out = bgr.copy()
    nb = int(round(2 + 10 * p("blocks") / 100.0 * a))
    for _ in range(nb):
        y0 = int(rng.uniform(0, h * 0.95))
        bh = int(max(2, rng.uniform(0.01, 0.08) * h))
        dx = int(rng.normal(0, 0.06) * w * a * hit)
        if dx:
            out[y0:y0 + bh] = np.roll(bgr[y0:y0 + bh], dx, axis=1)
    off = int(round(0.015 * min(h, w) * a * hit * p("split") / 60.0))
    if off:
        r = np.roll(out[..., 2], off, axis=1)
        b = np.roll(out[..., 0], -off, axis=1)
        out = cv2.merge([b, out[..., 1], r])
    return out


_ECHO = {"acc": None, "i": None, "shape": None, "out": None}


def echo(bgr, amount, i, fps, p):
    """Echo: moving things leave a trail of light (Trail) or soft ghosts (Ghost) behind them."""
    a = amount / 100.0
    st = _ECHO
    if st["acc"] is None or st["shape"] != bgr.shape or st["i"] is None or not (0 <= i - st["i"] <= 1):
        st.update(acc=bgr.astype(np.float32), shape=bgr.shape, i=i, out=None)
        return bgr
    if i == st["i"]:
        return bgr if st["out"] is None else np.clip(st["out"] + 0.5, 0, 255).astype(np.uint8)
    decay = 0.55 + 0.42 * (p("length") / 100.0) * (0.5 + 0.5 * a)
    cur = bgr.astype(np.float32)
    if p("style") < 0.5:
        acc = np.maximum(cur, st["acc"] * decay)
    else:
        acc = cur * (1 - decay) + st["acc"] * decay
    out = cur * (1 - a) + acc * a
    st.update(acc=acc, i=i, out=out)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def wave(bgr, amount, i, fps, p):
    """Liquid warp: the picture ripples like it is seen through water - size, speed and direction are yours."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    t = _t(i, fps) * (0.3 + 3.0 * p("speed") / 100.0)
    s = float(min(h, w))
    lam = s * (0.05 + 0.35 * p("size") / 100.0)
    ampl = s * 0.012 * a * (0.5 + p("size") / 100.0)
    xs = np.arange(w, dtype=np.float32)
    ys = np.arange(h, dtype=np.float32)
    d = int(round(p("dir")))
    mx = np.tile(xs[None, :], (h, 1))
    my = np.tile(ys[:, None], (1, w))
    if d in (0, 2):
        mx = mx + (ampl * np.sin(ys / lam * 2 * math.pi + t * 2.0))[:, None] + \
            (ampl * 0.4 * np.sin(ys / (lam * 0.37) * 2 * math.pi - t * 3.1))[:, None]
    if d in (1, 2):
        my = my + (ampl * np.sin(xs / lam * 2 * math.pi + t * 1.7 + 1.0))[None, :] + \
            (ampl * 0.4 * np.sin(xs / (lam * 0.41) * 2 * math.pi - t * 2.6))[None, :]
    return cv2.remap(bgr, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ==================================================================================================== style
_BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float32) / 16.0 - 0.5
_GAMEBOY = np.float32([[15, 56, 15], [48, 98, 48], [15, 172, 139], [15, 188, 155]])[:, ::-1] / 255.0   # BGR


def pixel(bgr, amount, i, fps, p):
    """Pixel art: the picture rebuilt from crisp square pixels and a small palette, with optional checker dithering
    and a pixel grid - from a subtle retro touch to a chunky 8-bit game. Use the Area to pixelate just one part."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    across = 180 - 160 * (p("size") / 100.0) ** 0.8          # pixels across the short side: 180 -> 20
    cell = max(1.0, min(h, w) / across)
    sw, sh = max(4, int(round(w / cell))), max(4, int(round(h / cell)))
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    pal = int(round(p("palette")))
    dz = p("dither") / 100.0
    by = np.tile(_BAYER4, (sh // 4 + 1, sw // 4 + 1))[:sh, :sw, None]
    if pal == 2:                                             # Game Boy: 4 greens by brightness
        y = small @ np.float32([0.114, 0.587, 0.299])
        y = np.clip((y - 0.08) / 0.84, 0, 1)
        q = np.clip(np.round(y * 3 + by[..., 0] * dz), 0, 3).astype(np.int32)
        small = _GAMEBOY[q]
    elif pal == 3:                                           # 1-bit
        y = small @ np.float32([0.114, 0.587, 0.299])
        y = np.clip((y - 0.5) * 1.3 + 0.5, 0, 1)
        q = (y + by[..., 0] * (0.2 + 0.8 * dz) > 0.5).astype(np.float32)
        small = np.repeat(q[..., None], 3, 2) * np.float32([0.93, 0.96, 0.95]) + 0.03
    else:
        if pal == 1:                                         # arcade: punchier colour and contrast
            hsv = cv2.cvtColor((small * 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
            hsv[..., 1] = np.clip(hsv[..., 1] * 1.25, 0, 255)
            small = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32) / 255.0
            levels = 7
        else:
            levels = 10
        step = 1.0 / (levels - 1)
        if min(sw, sh) > 16:                                 # flat areas stay flat
            small = cv2.bilateralFilter(small, 5, 0.08, 3)
        small = np.round(np.clip(small + by * step * 0.9 * dz, 0, 1) / step) * step
    up = cv2.resize(np.clip(small * 255 + 0.5, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    g = p("grid") / 100.0
    if g > 0 and cell >= 4:
        gx = ((np.arange(w) * sw / w) % 1.0) < (1.2 / cell)
        gy = ((np.arange(h) * sh / h) % 1.0) < (1.2 / cell)
        line = (gx[None, :] | gy[:, None]).astype(np.float32)[..., None]
        up = np.clip(up * (1 - line * 0.55 * g) + 0.5, 0, 255).astype(np.uint8)
    mix = min(1.0, 0.35 + a)
    return cv2.addWeighted(bgr, 1 - mix, up, mix, 0)


def _gradient_lut(stops):
    xs = np.array([s[0] for s in stops], np.float32)
    cols = np.array([s[1] for s in stops], np.float32)
    x = np.linspace(0, 1, 256, dtype=np.float32)
    lut = np.stack([np.interp(x, xs, cols[:, c]) for c in range(3)], 1)
    return np.clip(lut, 0, 255).astype(np.uint8)          # BGR


_IRON = _gradient_lut([(0.0, (20, 0, 0)), (0.18, (110, 0, 40)), (0.38, (140, 20, 170)), (0.58, (30, 60, 235)),
                       (0.78, (0, 170, 255)), (0.92, (90, 235, 255)), (1.0, (235, 255, 255))])
_NIGHT = _gradient_lut([(0.0, (4, 12, 2)), (0.5, (40, 170, 45)), (0.85, (130, 255, 150)), (1.0, (220, 255, 225))])


def thermal(bgr, amount, i, fps, p):
    """Camera looks: a heat camera (iron palette), green night vision, or infrared film with pink leaves."""
    a = amount / 100.0
    mode = int(round(p("palette")))
    if mode == 2:                                  # Aerochrome: plants and dry grass turn pink-red, blues deepen
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
        hch, sat = hsv[..., 0] * 2.0, hsv[..., 1]
        plant = np.clip(1.0 - np.abs(hch - 50.0) / 48.0, 0, 1) * np.clip((sat - 35.0) / 60.0, 0, 1)
        plant = cv2.GaussianBlur(plant, (0, 0), 1.0)
        blue = np.clip(1.0 - np.abs(hch - 210.0) / 40.0, 0, 1)
        pink = np.float32([150, 60, 235])            # BGR
        v = hsv[..., 2:3] / 255.0
        tinted = np.clip(pink * (0.35 + 0.85 * v), 0, 255)
        k = (plant * 0.9)[..., None]
        out = bgr.astype(np.float32) * (1 - k) + tinted * k
        hsv2 = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv2[..., 1] = np.clip(hsv2[..., 1] * (1.0 + 0.5 * blue), 0, 255)
        hsv2[..., 2] = np.clip(hsv2[..., 2] * (1.0 - 0.15 * blue), 0, 255)
        out = cv2.cvtColor(hsv2.astype(np.uint8), cv2.COLOR_HSV2BGR)
    else:
        y = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        y = cv2.GaussianBlur(y, (0, 0), 1.5 if mode == 0 else 0.6)
        lo, hi = np.percentile(y[::4, ::4], (1, 99.5))
        y = np.clip((y - lo) / max(1.0, hi - lo), 0, 1) ** 0.9
        lut = (_IRON if mode == 0 else _NIGHT).astype(np.float32)
        idx = y * 255.0
        i0 = np.floor(idx).astype(np.int32)
        fr = (idx - i0)[..., None]
        i1 = np.minimum(i0 + 1, 255)
        out = np.clip(lut[i0] * (1 - fr) + lut[i1] * fr + 0.5, 0, 255).astype(np.uint8)
        if mode == 1:
            h, w = out.shape[:2]
            noise = np.random.default_rng(int(i) & 0xFFFF).normal(0, 10, (h, w)).astype(np.float32)
            out = np.clip(out.astype(np.float32) + noise[..., None] * np.float32([0.4, 1.0, 0.5]), 0, 255).astype(np.uint8)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


@functools.lru_cache(maxsize=4)
def _rib_maps(h, w, width, angle, strength):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    s = float(min(h, w))
    W = s * (0.015 + 0.09 * width / 100.0)
    ang = math.radians(angle)
    u = xx * math.cos(ang) + yy * math.sin(ang)
    frac = (u / W) % 1.0 - 0.5
    off = -frac * W * 1.6 * strength                       # each rib flips the view inside it, like reeded glass
    mx = xx + off * math.cos(ang)
    my = yy + off * math.sin(ang)
    shade = np.cos(frac * math.pi) ** 2                    # brighter in the middle of each rib
    edge = np.exp(-((frac - 0.42) / 0.05) ** 2)            # a thin highlight on one edge
    return mx.astype(np.float32), my.astype(np.float32), shade.astype(np.float32), edge.astype(np.float32)


def ribbed(bgr, amount, i, fps, p):
    """Ribbed glass: the picture seen through reeded glass - soft vertical (or tilted) flutes, each refracting the
    view, with a light catching every edge. The 2026 design look."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    mx, my, shade, edge = _rib_maps(h, w, round(p("width")), round(p("angle")), round(0.4 + 0.6 * a, 2))
    soft = cv2.GaussianBlur(bgr, (0, 0), max(0.6, min(h, w) * 0.0025 * a))
    warped = cv2.remap(soft, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).astype(np.float32)
    lin = warped * (0.82 + 0.18 * shade)[..., None] + (edge * 120.0 * p("shine") / 100.0)[..., None]
    out = np.clip(lin + 0.5, 0, 255).astype(np.uint8)
    return cv2.addWeighted(bgr, 1 - min(1.0, 0.3 + a), out, min(1.0, 0.3 + a), 0)


# ==================================================================================================== registry
# effects rebuilt here (their keys, names and saved values stay the same)
REPLACE = dict(halation=halation, bloom=bloom, mist=mist, leak=leak, rays=rays, streak=streak, chroma=chroma,
               shake=shake, zoom_blur=zoom_blur, glitch=glitch, pixel=pixel)

# new effects: key, label, group, video-only, help
NEW = [
    ("rgb_split",   "RGB split",      "Motion", False, "The colours slide apart on the beat and snap back - clean and modern."),
    ("zoom_hit",    "Zoom hit",       "Motion", True,  "On every beat the frame punches in with a zoom blur - the impact cut of car and sports edits."),
    ("motion_blur", "Motion blur",    "Motion", False, "The picture smears in one direction, like a fast whip pan."),
    ("spin_blur",   "Spin blur",      "Motion", False, "The picture whirls around a centre you place."),
    ("echo",        "Echo",           "Motion", True,  "Moving things leave a trail of light or soft ghosts behind them."),
    ("wave",        "Liquid warp",    "Motion", False, "The picture ripples as if seen through water."),
    ("sweep",       "Light sweep",    "Light",  False, "A band of light glides across the frame, like the shine on a car in an ad."),
    ("focus",       "Cinematic focus", "Lens",  False, "Tilt-shift: a sharp band you place, with the rest falling softly out of focus."),
    ("bokeh",       "Lens blur",      "Lens",   False, "Real out-of-focus blur: bright points open into discs, hexagons, hearts or stars."),
    ("fisheye",     "Lens warp",      "Lens",   False, "The middle bulges towards you or pinches away, centred where you choose."),
    ("vignette",    "Vignette",       "Lens",   False, "Darker (or brighter) edges that pull the eye to the middle."),
    ("thermal",     "Camera looks",   "Style",  False, "Heat camera, night vision or infrared film."),
    ("ribbed",      "Ribbed glass",   "Style",  False, "The picture seen through reeded glass, with light on every rib."),
]
NEW_FUNCS = dict(rgb_split=rgb_split, zoom_hit=zoom_hit, motion_blur=motion_blur, spin_blur=spin_blur, echo=echo,
                 wave=wave, sweep=sweep, focus=focus, bokeh=bokeh, fisheye=fisheye, vignette=vignette,
                 thermal=thermal, ribbed=ribbed)
# where the new ones go in the stack (inserted before the named effect)
NEW_ORDER = [("fisheye", "weave"), ("wave", "weave"), ("motion_blur", "chroma"), ("spin_blur", "chroma"),
             ("rgb_split", "vhs"), ("thermal", "hdr"), ("ribbed", "hdr"), ("bokeh", "halation"), ("focus", "halation"),
             ("sweep", "leak"), ("vignette", "grain"), ("echo", "pulse"), ("zoom_hit", "flash")]


# ==================================================================================================== round 3 (20 more)
def _beat_env(i, fps, bpm, every=1.0, decay=6.0):
    period = 60.0 / max(30.0, bpm) * every
    ph = (_t(i, fps) % period) / period
    return ph, math.exp(-ph * decay), int(_t(i, fps) / period)


def strobe(bgr, amount, i, fps, p):
    """Strobe: the frame flashes white, black or a colour on every beat - club lights in a few frames."""
    a = amount / 100.0
    _ph, e, _n = _beat_env(i, fps, p("bpm"), 1.0, 30.0 / max(1.0, p("length")))
    if e < 0.02:
        return bgr
    mode = int(round(p("colour")))
    if mode == 1:
        return np.clip(bgr * (1 - 0.95 * a * e) + 0.5, 0, 255).astype(np.uint8)
    col = np.float32([255, 255, 255]) if mode == 0 else np.float32(cv2.cvtColor(
        np.uint8([[[int(p("hue") / 2) % 180, 200, 255]]]), cv2.COLOR_HSV2BGR)[0, 0])
    k = 0.9 * a * e
    return np.clip(bgr * (1 - k) + col * k + 0.5, 0, 255).astype(np.uint8)


def blackout(bgr, amount, i, fps, p):
    """Blackout: the picture cuts to black for a moment every few beats - hard, rhythmic and clean."""
    a = amount / 100.0
    ph, _e, _n = _beat_env(i, fps, p("bpm"), max(1.0, round(p("every"))))
    per_beat = 1.0 / max(1.0, round(p("every")))
    if ph < per_beat * (0.1 + 0.8 * p("length") / 100.0):
        return np.clip(bgr * (1 - a) + 0.5, 0, 255).astype(np.uint8)
    return bgr


def super_zoom(bgr, amount, i, fps, p):
    """Super zoom: the shot jumps closer in sharp steps on the beat - one, two, three - then snaps back."""
    a = amount / 100.0
    steps = max(2, int(round(p("steps"))))
    _ph, e, n = _beat_env(i, fps, p("bpm"), 1.0, 10.0)
    k = n % steps
    h, w = bgr.shape[:2]
    z = 1.0 + 0.45 * a * (k / (steps - 1)) + 0.03 * a * e
    cx, cy = p("x") / 100.0 * w, p("y") / 100.0 * h
    M = cv2.getRotationMatrix2D((cx, cy), 0, z)
    return cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def bounce(bgr, amount, i, fps, p):
    """Bounce: the picture squashes and springs back on every beat, like it is bouncing to the music."""
    a = amount / 100.0
    ph, _e, _n = _beat_env(i, fps, p("bpm"))
    s = math.exp(-ph * 5.0) * math.cos(ph * math.pi * 3.0)
    h, w = bgr.shape[:2]
    sy = 1.0 + 0.10 * a * s
    sx = 1.0 - 0.06 * a * s
    z = 1.0 + 0.10 * a
    M = np.float32([[sx * z, 0, w / 2 * (1 - sx * z)], [0, sy * z, h * (1 - sy * z)]])     # anchored at the bottom
    return cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def wobble(bgr, amount, i, fps, p):
    """Jelly wobble: each line of the picture sways a little later than the one above, like a phone camera
    shaken hard - the wobbly rolling-shutter look."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    t = _t(i, fps) * (0.5 + 4.0 * p("speed") / 100.0)
    ys = np.arange(h, dtype=np.float32)
    lam = h * (0.4 + 1.6 * p("size") / 100.0)
    off = (np.sin(ys / lam * 2 * math.pi - t * 6.0) * 0.025 * w * a).astype(np.float32)
    mx = np.arange(w, dtype=np.float32)[None, :] + off[:, None]
    my = np.repeat(ys[:, None], w, 1)
    return cv2.remap(bgr, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def tunnel(bgr, amount, i, fps, p):
    """Tunnel vision: everything around a circle you place goes dark and soft, so all eyes land on one spot."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    s = float(max(h, w))
    xx = (np.arange(w, dtype=np.float32) - p("x") / 100.0 * w) / s
    yy = (np.arange(h, dtype=np.float32) - p("y") / 100.0 * h) / s
    d = np.sqrt(xx[None, :] ** 2 + yy[:, None] ** 2)
    r = 0.06 + 0.45 * p("size") / 100.0
    soft = 0.03 + 0.3 * p("soft") / 100.0
    m = np.clip((d - r) / soft, 0, 1)
    m = (m * m * (3 - 2 * m))[..., None]
    blur = cv2.GaussianBlur(bgr, (0, 0), max(1.0, min(h, w) * 0.012))
    dark = blur.astype(np.float32) * (1 - 0.85 * a)
    out = bgr * (1 - m * a) + dark * (m * a)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def swirl(bgr, amount, i, fps, p):
    """Swirl: the picture twists around a centre you place, like stirred paint. In video it can keep turning."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    s = float(min(h, w))
    cx, cy = p("x") / 100.0 * w, p("y") / 100.0 * h
    R = s * (0.15 + 0.6 * p("size") / 100.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    turn = (1 if p("dir") < 0.5 else -1) * (2.5 * a + 0.8 * math.sin(_t(i, fps) * p("speed") / 25.0) * (p("speed") > 0))
    th = turn * np.clip(1 - r / R, 0, 1) ** 2
    c, sn = np.cos(th), np.sin(th)
    mx = cx + dx * c - dy * sn
    my = cy + dx * sn + dy * c
    return cv2.remap(bgr, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


@functools.lru_cache(maxsize=4)
def _frost_maps(h, w, grain, seed):
    rng = np.random.default_rng(seed)
    k = max(1, int(round(min(h, w) / 360.0)))
    nx = rng.uniform(-1, 1, (h // k + 1, w // k + 1)).astype(np.float32)
    ny = rng.uniform(-1, 1, (h // k + 1, w // k + 1)).astype(np.float32)
    nx = cv2.resize(cv2.GaussianBlur(nx, (0, 0), 0.6), (w, h), interpolation=cv2.INTER_LINEAR)
    ny = cv2.resize(cv2.GaussianBlur(ny, (0, 0), 0.6), (w, h), interpolation=cv2.INTER_LINEAR)
    return nx, ny


def frosted(bgr, amount, i, fps, p):
    """Frosted glass: the picture is seen through sandblasted glass - soft, sparkly and diffused."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    nx, ny = _frost_maps(h, w, 0, 11)
    r = min(h, w) * (0.006 + 0.04 * p("size") / 100.0) * a
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    out = cv2.remap(bgr, xx + nx * r, yy + ny * r, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    out = cv2.GaussianBlur(out, (0, 0), max(0.5, r * 0.25))
    lift = 1.0 + 0.06 * a
    return np.clip(out.astype(np.float32) * lift + 6 * a, 0, 255).astype(np.uint8)


@functools.lru_cache(maxsize=4)
def _hex_maps(h, w, cell, mag):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    s = float(cell)
    # axial hex grid: nearest centre by rounding in cube coordinates
    q = (xx * math.sqrt(3) / 3 - yy / 3) / s
    r = (yy * 2 / 3) / s
    cx_, cz_ = q, r
    cy_ = -cx_ - cz_
    rx, ry, rz = np.round(cx_), np.round(cy_), np.round(cz_)
    dx, dy, dz = np.abs(rx - cx_), np.abs(ry - cy_), np.abs(rz - cz_)
    fix_x = (dx > dy) & (dx > dz)
    fix_y = ~fix_x & (dy > dz)
    rx = np.where(fix_x, -ry - rz, rx)
    ry = np.where(fix_y, -rx - rz, ry)
    rz = np.where(~fix_x & ~fix_y, -rx - ry, rz)
    hx = s * math.sqrt(3) * (rx + rz / 2)
    hy = s * 1.5 * rz
    ox, oy = xx - hx, yy - hy
    mx = hx + ox * mag
    my = hy + oy * mag
    d = np.sqrt(ox * ox + oy * oy) / (s * 0.866)
    rim = np.clip((d - 0.86) / 0.14, 0, 1)
    lit = np.clip(-(ox * 0.6 + oy * 0.8) / s, 0, 1) * rim
    shade = (1.0 - 0.08 * np.clip(d, 0, 1) ** 2 - 0.3 * rim ** 2 + 0.3 * lit).astype(np.float32)
    return mx.astype(np.float32), my.astype(np.float32), shade


def crystal(bgr, amount, i, fps, p):
    """Crystal glass: the picture seen through a sheet of hexagon lenses - every cell holds its own little
    view, with light on its edges."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    cell = max(6, int(min(h, w) * (0.03 + 0.12 * p("size") / 100.0)))
    mx, my, shade = _hex_maps(h, w, cell, round(0.75 - 0.45 * a, 2))
    out = cv2.remap(bgr, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).astype(np.float32)
    out = out * shade[..., None]
    out = np.clip(out + 0.5, 0, 255).astype(np.uint8)
    mix = min(1.0, 0.35 + a)
    return cv2.addWeighted(bgr, 1 - mix, out, mix, 0)


def split(bgr, amount, i, fps, p):
    """Split screen: the same shot repeated side by side or in a grid, with thin gaps - the music-video look."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    n = [(2, 1), (1, 2), (2, 2), (3, 3), (4, 4)][int(round(p("layout")))]
    cols, rows = n
    gap = int(round(min(h, w) * 0.012 * p("gap") / 50.0))
    tw, th = max(2, (w - gap * (cols - 1)) // cols), max(2, (h - gap * (rows - 1)) // rows)
    # each tile shows the middle of the frame, filled to the tile's shape
    s = max(tw / w, th / h)
    small = cv2.resize(bgr, (max(tw, int(w * s + 0.5)), max(th, int(h * s + 0.5))), interpolation=cv2.INTER_AREA)
    oy, ox = (small.shape[0] - th) // 2, (small.shape[1] - tw) // 2
    tile = small[oy:oy + th, ox:ox + tw]
    out = np.full_like(bgr, 10)
    for r in range(rows):
        for c in range(cols):
            y0, x0 = r * (th + gap), c * (tw + gap)
            t = tile
            if p("flip") >= 0.5 and (r + c) % 2 == 1:
                t = tile[:, ::-1]
            out[y0:y0 + th, x0:x0 + tw] = t
    mix = min(1.0, 0.2 + a)
    return cv2.addWeighted(bgr, 1 - mix, out, mix, 0)


def pixel_sort(bgr, amount, i, fps, p):
    """Pixel sort: bright runs of the picture melt into sorted streaks - the glitch-art look, set by how bright a
    part has to be to sort and which way it flows."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    k = 2 if min(h, w) > 540 else 1
    img = cv2.resize(bgr, (w // k, h // k), interpolation=cv2.INTER_AREA) if k > 1 else bgr
    vertical = p("dir") >= 0.5
    work = img.transpose(1, 0, 2).copy() if vertical else img.copy()     # sort along rows
    hh, ww = work.shape[:2]
    lum = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    lo = p("lo") / 100.0
    hi = max(lo + 0.02, p("hi") / 100.0)
    mask = (lum >= lo) & (lum <= hi)
    # a new run starts where the mask switches on, or at every pixel outside it
    start = mask & ~np.concatenate([np.zeros((hh, 1), bool), mask[:, :-1]], 1)
    seg = np.cumsum((start | ~mask).ravel()).reshape(hh, ww) + np.arange(hh)[:, None] * (ww + 1)
    key = np.where(mask, lum, 0.0)
    order = np.lexsort((key.ravel(), seg.ravel()))
    flatpix = work.reshape(-1, 3)[order].reshape(hh, ww, 3)
    out = np.where(mask[..., None], flatpix, work)
    if vertical:
        out = out.transpose(1, 0, 2)
    if k > 1:
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_NEAREST)
    return cv2.addWeighted(bgr, 1 - a, np.ascontiguousarray(out), a, 0)


_GLYPHS = {}


def _glyph_atlas(cell, chars):
    key = (cell, chars)
    if key not in _GLYPHS:
        atlas = np.zeros((len(chars), cell, cell), np.float32)
        for n, ch in enumerate(chars):
            g = np.zeros((cell * 4, cell * 4), np.uint8)
            sc = cell * 4 / 30.0
            (tw, th), base = cv2.getTextSize(ch, cv2.FONT_HERSHEY_PLAIN, sc, max(1, int(sc * 1.3)))
            cv2.putText(g, ch, ((cell * 4 - tw) // 2, (cell * 4 + th) // 2), cv2.FONT_HERSHEY_PLAIN, sc, 255,
                        max(1, int(sc * 1.3)), cv2.LINE_AA)
            atlas[n] = cv2.resize(g, (cell, cell), interpolation=cv2.INTER_AREA) / 255.0
        atlas = np.clip(atlas / max(1e-3, float(atlas.max())), 0, 1) ** 0.6
        _GLYPHS[key] = atlas
    return _GLYPHS[key]


def _cells(bgr, cell):
    h, w = bgr.shape[:2]
    cw, ch = max(1, w // cell), max(1, h // cell)
    return cv2.resize(bgr, (cw, ch), interpolation=cv2.INTER_AREA), cw, ch


def ascii_art(bgr, amount, i, fps, p):
    """ASCII: the picture redrawn with letters and symbols - darker parts in light characters, brighter parts in
    dense ones - in green, white or the shot's own colours."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    cell = max(6, int(min(h, w) * (0.012 + 0.05 * p("size") / 100.0)))
    chars = " .:-=+*#%@"
    small, cw, ch = _cells(bgr, cell)
    grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    grey = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(4, 4)).apply(grey)     # local contrast: shapes stay readable
    lum = grey.astype(np.float32) / 255.0
    lum = np.clip((lum - lum.min()) / max(1e-3, lum.max() - lum.min()), 0, 1) ** 1.2
    idx = np.clip((lum * (len(chars) - 1) + 0.5).astype(np.int32), 0, len(chars) - 1)
    atlas = _glyph_atlas(cell, chars)
    g = atlas[idx]                                            # (ch, cw, cell, cell)
    g = g.transpose(0, 2, 1, 3).reshape(ch * cell, cw * cell)
    mode = int(round(p("colour")))
    if mode == 2:
        col = cv2.resize(small, (cw * cell, ch * cell), interpolation=cv2.INTER_NEAREST).astype(np.float32)
        col = np.clip(col * 1.3 + 20, 0, 255)
    else:
        col = np.float32([110, 230, 60]) if mode == 0 else np.float32([245, 250, 248])
    out = np.zeros((h, w, 3), np.float32)
    out[:ch * cell, :cw * cell] = g[..., None] * col
    out = np.clip(out + 0.5, 0, 255).astype(np.uint8)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


def dots(bgr, amount, i, fps, p):
    """Dot matrix: the picture shown on a board of round lights, each one glowing with its part of the shot -
    like a stadium screen up close."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    cell = max(4, int(min(h, w) * (0.008 + 0.035 * p("size") / 100.0)))
    small, cw, ch = _cells(bgr, cell)
    yy, xx = np.mgrid[0:cell, 0:cell].astype(np.float32)
    r = np.sqrt((xx - cell / 2 + 0.5) ** 2 + (yy - cell / 2 + 0.5) ** 2) / (cell / 2)
    if p("style") >= 0.5:                                       # dot size by brightness
        lum = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        rad = (0.25 + 0.75 * np.sqrt(lum))[..., None, None]
        dot = np.clip((rad - r[None, None]) * cell * 0.5, 0, 1)
    else:
        dot = np.clip((0.85 - r) * cell * 0.5, 0, 1)[None, None].repeat(ch, 0).repeat(cw, 1)
    dot = dot.transpose(0, 2, 1, 3).reshape(ch * cell, cw * cell)
    col = cv2.resize(small, (cw * cell, ch * cell), interpolation=cv2.INTER_NEAREST).astype(np.float32)
    col = np.clip(col * 1.15 + 8, 0, 255)
    out = np.zeros((h, w, 3), np.float32)
    out[:ch * cell, :cw * cell] = col * dot[..., None]
    glow = cv2.GaussianBlur(out, (0, 0), cell * 0.6) * 0.5
    out = np.clip(out + glow + 0.5, 0, 255).astype(np.uint8)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


def _work_size(bgr, long_side=900):
    h, w = bgr.shape[:2]
    s = min(1.0, long_side / float(max(h, w)))
    return (cv2.resize(bgr, (max(8, int(w * s)), max(8, int(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else bgr), s


def oil(bgr, amount, i, fps, p):
    """Oil paint: soft brush strokes and flat patches of colour, like a painting of your shot."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    small, _s = _work_size(bgr, 720)
    size = int(2 + 6 * p("brush") / 100.0)
    if hasattr(cv2, "xphoto") and hasattr(cv2.xphoto, "oilPainting"):
        out = cv2.xphoto.oilPainting(small, size, 1)
    else:
        out = cv2.stylization(small, sigma_s=30 + 20 * size, sigma_r=0.45)
    out = cv2.edgePreservingFilter(out, flags=cv2.RECURS_FILTER, sigma_s=20, sigma_r=0.3)
    out = cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


def sketch(bgr, amount, i, fps, p):
    """Sketch: the picture drawn in pencil - grey or coloured pencil, with lines as dark as you like."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    small, _s = _work_size(bgr, 960)
    grey, colour = cv2.pencilSketch(small, sigma_s=40, sigma_r=0.07, shade_factor=0.02 + 0.06 * p("dark") / 100.0)
    out = colour if p("style") >= 0.5 else cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR)
    out = cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


def cartoon(bgr, amount, i, fps, p):
    """Cartoon: flat, bold colours with ink outlines - your shot as a comic or animated frame."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    small, _s = _work_size(bgr, 900)
    flat = cv2.stylization(small, sigma_s=60, sigma_r=0.4)
    lab = cv2.cvtColor(flat, cv2.COLOR_BGR2LAB).astype(np.float32)
    levels = max(3, min(12, int(4 + 8 * p("colours") / 100.0)))
    step = 255.0 / levels
    lab[..., 0] = np.floor(lab[..., 0] / step) * step + step * 0.6
    lab[..., 1:] = 128 + (lab[..., 1:] - 128) * 1.25
    flat = cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)
    grey = cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 7)
    edges = cv2.adaptiveThreshold(grey, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 9, 9)
    th = int(round(p("lines") / 40.0))
    if th > 0:
        edges = cv2.erode(edges, np.ones((th + 1, th + 1), np.uint8))
    out = cv2.bitwise_and(flat, flat, mask=edges)
    out = cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


def gradient_map(bgr, amount, i, fps, p):
    """Gradient map: shadows take one colour and highlights another - pick both. Bold poster colour."""
    a = amount / 100.0
    lo = np.float32(cv2.cvtColor(np.uint8([[[int(p("dark") / 2) % 180, 230, 70]]]), cv2.COLOR_HSV2BGR)[0, 0])
    hi = np.float32(cv2.cvtColor(np.uint8([[[int(p("light") / 2) % 180, 150, 255]]]), cv2.COLOR_HSV2BGR)[0, 0])
    y = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    c = 0.5 + p("contrast") / 100.0
    y = np.clip((y - 0.5) * c + 0.5, 0, 1)
    y = y * y * (3 - 2 * y)
    out = lo * (1 - y[..., None]) + hi * y[..., None]
    return np.clip(bgr * (1 - a) + out * a + 0.5, 0, 255).astype(np.uint8)


def hue_cycle(bgr, amount, i, fps, p):
    """Colour shift: every colour turns around the colour wheel - a fixed shift in a photo, a rainbow that keeps
    moving in video."""
    a = amount / 100.0
    shift = p("shift") + _t(i, fps) * p("speed") * 3.6
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hsv[..., 0] = ((hsv[..., 0].astype(np.int32) + int(round(shift / 2.0))) % 180).astype(np.uint8)
    out = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


def negative(bgr, amount, i, fps, p):
    """Negative: the picture flips like a film negative - full, colours only (brightness stays), or black and
    white."""
    a = amount / 100.0
    mode = int(round(p("style")))
    if mode == 0:
        out = 255 - bgr
    elif mode == 1:
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
        lab[..., 1] = 255 - lab[..., 1]
        lab[..., 2] = 255 - lab[..., 2]
        out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    else:
        g = 255 - cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        out = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
    return cv2.addWeighted(bgr, 1 - a, out, a, 0)


def lowres(bgr, amount, i, fps, p):
    """Low res: the shot looks like an old phone video or a badly compressed upload - soft, blocky and banded,
    on purpose."""
    a = amount / 100.0
    h, w = bgr.shape[:2]
    across = int(360 - 300 * p("size") / 100.0)                # pixels across the short side
    s = max(16, across) / float(min(h, w))
    sw, sh = max(8, int(w * s)), max(8, int(h * s))
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA)
    q = int(60 - 55 * p("blocks") / 100.0)
    ok, enc = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, max(2, q)])
    if ok:
        small = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    up = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR if p("smooth") >= 0.5 else cv2.INTER_NEAREST)
    return cv2.addWeighted(bgr, 1 - min(1.0, 0.3 + a), up, min(1.0, 0.3 + a), 0)


PARAMS.update({
    "strobe": _BEAT[:1] + [("colour", "Flash colour", "c", ["White", "Black", "Colour"], 0, "What the frame flashes to."),
                           ("hue", "Colour", "h", 0, 360, 145, "The flash colour (Colour)."),
                           ("length", "Flash length", "s", 1, 100, 30, "Short blips to long flashes.")],
    "blackout": _BEAT[:1] + [("every", "Every (beats)", "s", 1, 8, 2, "How many beats between blackouts."),
                             ("length", "Length", "s", 0, 100, 30, "How long the picture stays black.")],
    "super_zoom": _BEAT[:1] + [("steps", "Steps", "s", 2, 6, 3, "How many jumps before it snaps back."),
                               ("x", "Centre X", "s", 0, 100, 50, "Where it zooms in to. Drag it on the picture too."),
                               ("y", "Centre Y", "s", 0, 100, 45, "Where it zooms in to. Drag it on the picture too.")],
    "bounce": _BEAT[:1],
    "wobble": [("size", "Wave size", "s", 0, 100, 40, "Small ripples to big swells."),
               ("speed", "Speed", "s", 0, 100, 50, "How fast it moves in video.")],
    "tunnel": [("x", "Centre X", "s", 0, 100, 50, "The centre of the circle. Drag it on the picture too."),
               ("y", "Centre Y", "s", 0, 100, 50, "The centre of the circle. Drag it on the picture too."),
               ("size", "Size", "s", 0, 100, 40, "How big the clear circle is."),
               ("soft", "Softness", "s", 0, 100, 50, "A hard edge or a gentle fall-off.")],
    "swirl": [("x", "Centre X", "s", 0, 100, 50, "The centre of the swirl. Drag it on the picture too."),
              ("y", "Centre Y", "s", 0, 100, 50, "The centre of the swirl. Drag it on the picture too."),
              ("size", "Size", "s", 0, 100, 50, "How much of the picture twists."),
              ("dir", "Direction", "c", ["Clockwise", "Anticlockwise"], 0, "Which way it turns."),
              ("speed", "Speed", "s", 0, 100, 0, "Keep it turning in video (0 = still).")],
    "frosted": [("size", "Frost", "s", 0, 100, 40, "Fine frost to heavy, chunky glass.")],
    "crystal": [("size", "Cell size", "s", 0, 100, 35, "Small cells to big lenses.")],
    "split": [("layout", "Layout", "c", ["2 side by side", "2 stacked", "2 x 2", "3 x 3", "4 x 4"], 0,
               "How many copies, and how they're arranged."),
              ("gap", "Gap", "s", 0, 100, 40, "The thin dark line between copies."),
              ("flip", "Mirror every other", "c", ["Off", "On"], 0, "Flip every second copy.")],
    "pixel_sort": [("dir", "Direction", "c", ["Sideways", "Up and down"], 1, "Which way the pixels flow."),
                   ("lo", "From brightness", "s", 0, 100, 45, "Only parts at least this bright sort."),
                   ("hi", "To brightness", "s", 0, 100, 95, "Only parts up to this bright sort.")],
    "ascii": [("size", "Letter size", "s", 0, 100, 55, "Small letters to big ones."),
              ("colour", "Colour", "c", ["Green", "White", "Original colours"], 0, "The colour of the letters.")],
    "dots": [("size", "Dot size", "s", 0, 100, 30, "Small dots to big ones."),
             ("style", "Style", "c", ["Even dots", "Size by brightness"], 0, "Same-size lights, or bigger where it's brighter.")],
    "oil": [("brush", "Brush", "s", 0, 100, 45, "Small strokes to big ones.")],
    "sketch": [("style", "Style", "c", ["Pencil", "Colour pencil"], 0, "Grey pencil or coloured pencil."),
               ("dark", "Line darkness", "s", 0, 100, 40, "Light lines to dark ones.")],
    "cartoon": [("colours", "Colours", "s", 0, 100, 40, "Fewer, flatter colours to more of them."),
                ("lines", "Outlines", "s", 0, 100, 50, "Thin outlines to thick ones.")],
    "gradient_map": [("dark", "Shadow colour", "h", 0, 360, 250, "The colour of the dark parts."),
                     ("light", "Highlight colour", "h", 0, 360, 35, "The colour of the bright parts."),
                     ("contrast", "Contrast", "s", 0, 100, 50, "Soft to punchy.")],
    "hue_cycle": [("shift", "Shift", "h", 0, 360, 90, "How far the colours turn."),
                  ("speed", "Speed", "s", 0, 100, 25, "Keep the colours moving in video (0 = still).")],
    "negative": [("style", "Style", "c", ["Full", "Colours only", "Black and white"], 0, "What flips.")],
    "lowres": [("size", "Low res", "s", 0, 100, 55, "From slightly soft to tiny and blocky."),
               ("blocks", "Compression", "s", 0, 100, 50, "How much it looks like a squashed upload."),
               ("smooth", "Pixels", "c", ["Sharp", "Smooth"], 0, "Hard square pixels or soft blur.")],
})
NO_AREA.update({"blackout", "super_zoom", "bounce", "split"})

NEW += [
    ("strobe",       "Strobe",          "Motion",   True,  "The frame flashes white, black or a colour on every beat."),
    ("blackout",     "Blackout",        "Motion",   True,  "The picture cuts to black for a moment every few beats."),
    ("super_zoom",   "Super zoom",      "Motion",   True,  "The shot jumps closer in sharp steps on the beat, then snaps back."),
    ("bounce",       "Bounce",          "Motion",   True,  "The picture squashes and springs back on every beat."),
    ("wobble",       "Jelly wobble",    "Motion",   False, "Each line of the picture sways a little later, like a phone shaken hard."),
    ("tunnel",       "Tunnel vision",   "Lens",     False, "Everything around a circle you place goes dark and soft."),
    ("swirl",        "Swirl",           "Lens",     False, "The picture twists around a centre you place."),
    ("frosted",      "Frosted glass",   "Lens",     False, "The picture seen through sandblasted glass."),
    ("crystal",      "Crystal glass",   "Lens",     False, "The picture seen through a sheet of hexagon lenses."),
    ("split",        "Split screen",    "Creative", False, "The same shot repeated side by side or in a grid."),
    ("pixel_sort",   "Pixel sort",      "Art",      False, "Bright runs of the picture melt into sorted streaks."),
    ("ascii",        "ASCII",           "Art",      False, "The picture redrawn with letters and symbols."),
    ("dots",         "Dot matrix",      "Art",      False, "The picture on a board of round lights."),
    ("oil",          "Oil paint",       "Art",      False, "Soft brush strokes and flat patches of colour."),
    ("sketch",       "Sketch",          "Art",      False, "The picture drawn in pencil."),
    ("cartoon",      "Cartoon",         "Art",      False, "Flat, bold colours with ink outlines."),
    ("gradient_map", "Gradient map",    "Style",    False, "Shadows in one colour, highlights in another."),
    ("hue_cycle",    "Colour shift",    "Style",    False, "Every colour turns around the colour wheel."),
    ("negative",     "Negative",        "Style",    False, "The picture flips like a film negative."),
    ("lowres",       "Low res",         "Retro",    False, "An old phone video or a squashed upload, on purpose."),
]
NEW_FUNCS.update(dict(strobe=strobe, blackout=blackout, super_zoom=super_zoom, bounce=bounce, wobble=wobble,
                      tunnel=tunnel, swirl=swirl, frosted=frosted, crystal=crystal, split=split, pixel_sort=pixel_sort,
                      ascii=ascii_art, dots=dots, oil=oil, sketch=sketch, cartoon=cartoon, gradient_map=gradient_map,
                      hue_cycle=hue_cycle, negative=negative, lowres=lowres))
NEW_ORDER += [("oil", "hdr"), ("cartoon", "hdr"), ("sketch", "hdr"), ("gradient_map", "hdr"), ("hue_cycle", "hdr"),
              ("negative", "hdr"), ("pixel_sort", "vhs"), ("lowres", "vhs"), ("crystal", "weave"), ("frosted", "weave"),
              ("swirl", "weave"), ("wobble", "weave"), ("split", "letterbox"), ("tunnel", "grain"), ("ascii", "grain"),
              ("dots", "grain"), ("super_zoom", "flash"), ("bounce", "flash"), ("strobe", "letterbox"),
              ("blackout", "letterbox")]
