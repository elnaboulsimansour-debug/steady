"""Text overlays: one drawing routine used by the live preview AND the exporter (so they always match).

Every animation is a pure function of the local time, so scrubbing anywhere in the timeline draws exactly
what the export will contain. Per-letter moves (rise, cascade, wave, glitch, counter) are drawn glyph by
glyph; the rest transform the whole line."""
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
import cv2
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen


def _dt(p, *a):
    """Draw the title exactly as typed (the UI translation hook must not touch user text)."""
    from . import i18n
    return (i18n.draw_raw or QPainter.drawText)(p, *a)


ANIMS = ["none", "fade", "slide", "type", "rise", "cascade", "pop", "wave", "glitch",
         "wipe", "zoom", "blur_in", "counter", "track_in", "bounce",
         "drop", "shrink", "neon", "split", "mask_rise", "flip", "scatter",
         "extrude", "spin", "tilt", "orbit", "glow_on", "blur_slide"]

# user-facing labels, same order
ANIM_LABELS = ["None", "Fade", "Slide up", "Typewriter", "Rise per letter", "Cascade", "Pop", "Wave",
               "Glitch", "Wipe", "Zoom", "Soft focus", "Counter", "Tracking in", "Bounce",
               "Drop in", "Shrink in", "Neon flicker", "Split reveal", "Mask rise", "Flip per letter", "Scatter",
               "3D extrude", "3D spin in", "3D tilt up", "3D orbit", "Glow on", "Motion-blur slide"]

STYLES = ["plain", "box", "underline", "bar", "shadow_hard", "outline"]


def _ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _ease_back(t):
    """Overshoot then settle."""
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def _bounce(t):
    t = max(0.0, min(1.0, t))
    n1, d1 = 7.5625, 2.75
    if t < 1 / d1:
        return n1 * t * t
    if t < 2 / d1:
        t -= 1.5 / d1
        return n1 * t * t + 0.75
    if t < 2.5 / d1:
        t -= 2.25 / d1
        return n1 * t * t + 0.9375
    t -= 2.625 / d1
    return n1 * t * t + 0.984375


# ============================================================================ style
# Every style field a title can have, with its default. Old projects (bold/shadow/style only) render as before.
STYLE_DEFAULTS = dict(weight=0, italic=False, tracking=0.02, line_h=1.12, align="center", caps="none", opacity=1.0,
                      rot=0.0, color2="", grad_angle=90, stroke=0.0, stroke_color="#000000", shadow_blur=0.25,
                      shadow_dist=0.035, shadow_angle=45.0, shadow_color="#000000", shadow_op=0.55, box_color="",
                      box_op=0.62, box_pad=0.35, box_radius=0.18, glow=0.0, glow_color="")
STYLE_KEYS = tuple(STYLE_DEFAULTS) + ("color", "family", "size", "bold", "shadow", "style", "depth", "look3d", "angle3d")
WEIGHTS = [(100, QFont.Thin), (200, QFont.ExtraLight), (300, QFont.Light), (400, QFont.Normal), (500, QFont.Medium),
           (600, QFont.DemiBold), (700, QFont.Bold), (800, QFont.ExtraBold), (900, QFont.Black)]

# fonts that hold each script, tried in order when the chosen typeface has no letters for it
FALLBACK = {"arabic": ["IBM Plex Sans Arabic", "Noto Kufi Arabic", "Cairo", "Tajawal", "Amiri"],
            "devanagari": ["Noto Sans Devanagari", "Hind", "Yatra One"],
            "cyrillic": ["Inter", "Montserrat", "Rubik", "Oswald"],
            "hebrew": ["Arial", "Noto Sans Hebrew"],
            "latin": ["Inter"]}
COMPLEX = ("arabic", "devanagari", "hebrew")       # letters join or stack: never split, never letter-space


def script_of(text):
    """The script that dominates a piece of text (decides fallbacks, spacing and whether letters may be split)."""
    n = dict(arabic=0, devanagari=0, cyrillic=0, hebrew=0, latin=0)
    for ch in text or "":
        o = ord(ch)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0x08A0 <= o <= 0x08FF or 0xFB50 <= o <= 0xFEFF:
            n["arabic"] += 1
        elif 0x0900 <= o <= 0x097F:
            n["devanagari"] += 1
        elif 0x0400 <= o <= 0x04FF:
            n["cyrillic"] += 1
        elif 0x0590 <= o <= 0x05FF:
            n["hebrew"] += 1
        elif ch.isalpha():
            n["latin"] += 1
    best = max(n, key=n.get)
    return best if n[best] else "latin"


def is_rtl_text(text):
    return script_of(text) in ("arabic", "hebrew")


def sv(it, key):
    """A style value of a title, with the default for items made before the field existed."""
    v = getattr(it, key, None)
    return STYLE_DEFAULTS.get(key) if v is None else v


def _legacy(it):
    """Map the old one-word styles onto the new fields (without changing the item)."""
    style = getattr(it, "style", "plain") or "plain"
    stroke, stroke_col = float(sv(it, "stroke")), sv(it, "stroke_color")
    sh_blur, sh_dist, sh_op = float(sv(it, "shadow_blur")), float(sv(it, "shadow_dist")), float(sv(it, "shadow_op"))
    if style == "outline" and stroke <= 0:
        stroke, stroke_col = 0.06, "#000000"
    if style == "shadow_hard":
        sh_blur, sh_dist, sh_op = 0.0, max(sh_dist, 0.055), max(sh_op, 0.8)
    return stroke, stroke_col, sh_blur, sh_dist, sh_op


def display_text(it):
    t = it.text or ""
    caps = sv(it, "caps")
    if caps == "upper":
        t = t.upper()
    elif caps == "lower":
        t = t.lower()
    elif caps == "title":
        t = " ".join(w[:1].upper() + w[1:] for w in t.split(" "))
    return t


def _font(it, rect, text=None):
    from . import fonts
    fonts.ensure_loaded()
    text = display_text(it) if text is None else text
    scr = script_of(text)
    f = QFont()
    fams = [it.family] + [x for x in FALLBACK.get(scr, []) if x != it.family]
    if scr != "latin":
        fams += [x for x in FALLBACK["latin"] if x not in fams]
    f.setFamilies(fams)
    px = max(6, int(it.size * rect.height()))
    f.setPixelSize(px)
    w = int(sv(it, "weight") or (700 if it.bold else 400))
    f.setWeight(min(WEIGHTS, key=lambda kv: abs(kv[0] - w))[1])
    f.setItalic(bool(sv(it, "italic")))
    if scr not in COMPLEX:
        f.setLetterSpacing(QFont.AbsoluteSpacing, float(sv(it, "tracking")) * px)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


class Layout:
    """Where every line of a title sits (centre cx, cy in rect coordinates), before any animation."""

    def __init__(self, it, rect, text=None):
        self.text = display_text(it) if text is None else text
        self.f = _font(it, rect, self.text)
        fm = self.fm = QFontMetricsF(self.f)
        self.lines = self.text.split("\n") or [""]
        self.px = self.f.pixelSize()
        self.lh = fm.height() * float(sv(it, "line_h"))
        self.asc = fm.ascent()
        self.widths = [fm.horizontalAdvance(l) for l in self.lines]
        self.w = max(self.widths + [1.0])
        self.h = self.lh * (len(self.lines) - 1) + fm.height()
        self.cx = rect.left() + it.x * rect.width()
        self.cy = rect.top() + it.y * rect.height()
        self.script = script_of(self.text)
        self.complex = self.script in COMPLEX
        al = sv(it, "align")
        self.align = al

    def line_x(self, i):
        w = self.widths[i]
        left = self.cx - self.w / 2
        if self.align == "left":
            return left
        if self.align == "right":
            return left + self.w - w
        return self.cx - w / 2

    def baseline(self, i):
        return self.cy - self.h / 2 + i * self.lh + self.asc

    def box(self):
        return QRectF(self.cx - self.w / 2, self.cy - self.h / 2, self.w, self.h)


def _decorate(p, it, lay, alpha, pad_scale=1.0):
    """Backing shapes drawn under the glyphs: a box, a solid bar, or an underline."""
    style = getattr(it, "style", "plain") or "plain"
    if style not in ("box", "bar", "underline"):
        return
    box = lay.box()
    px = lay.px
    pad = float(sv(it, "box_pad")) * px * pad_scale
    rad = float(sv(it, "box_radius")) * px
    bc = sv(it, "box_color")
    if style == "box":
        c = QColor(bc or "#000000")
        c.setAlphaF(max(0.0, min(1.0, float(sv(it, "box_op")) * alpha)))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(box.adjusted(-pad, -pad * 0.55, pad, pad * 0.55), rad, rad)
    elif style == "bar":
        c = QColor(bc or it.color)
        c.setAlphaF(0.94 * alpha)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(box.adjusted(-pad, -pad * 0.4, pad, pad * 0.4), rad * 0.5, rad * 0.5)
    elif style == "underline":
        c = QColor(sv(it, "color2") or bc or it.color)
        pen = QPen(c, max(2.0, px * 0.07))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        y = box.bottom() + px * 0.12
        x0 = lay.line_x(len(lay.lines) - 1) if len(lay.lines) > 1 else box.left()
        w = lay.widths[-1] if len(lay.lines) > 1 else box.width()
        p.drawLine(QPointF(x0, y), QPointF(x0 + w * alpha, y))


def _text_colour(it):
    """On a solid bar in the text's own colour the glyphs flip to black or white."""
    if (getattr(it, "style", "plain") == "bar") and not sv(it, "box_color"):
        c = QColor(it.color)
        return QColor("#000000") if c.lightnessF() > 0.5 else QColor("#ffffff")
    return QColor(it.color)


def _fill_brush(it, lay):
    c2 = sv(it, "color2")
    col = _text_colour(it)
    if not c2:
        return QBrush(col)
    b = lay.box()
    a = math.radians(float(sv(it, "grad_angle")))
    cx, cy = b.center().x(), b.center().y()
    r = 0.5 * (abs(math.cos(a)) * b.width() + abs(math.sin(a)) * b.height())
    g = QLinearGradient(QPointF(cx - math.cos(a) * r, cy - math.sin(a) * r), QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r))
    g.setColorAt(0.0, col)
    g.setColorAt(1.0, QColor(c2))
    return QBrush(g)


def _run_path(lay, text, x, base):
    path = QPainterPath()
    path.addText(QPointF(x, base), lay.f, text)
    return path


def _soft(p, paths, lay, color, blur_px, offset, opacity, spread=0.0):
    """A soft shadow or glow: the glyph shapes, blurred, tinted, drawn under the text."""
    if not paths or opacity <= 0.005:
        return
    br = QRectF()
    for pa, _a in paths:
        br = br.united(pa.boundingRect())
    m = blur_px * 3 + 4 + spread
    br = br.adjusted(-m, -m, m, m)
    w, h = int(br.width()) + 1, int(br.height()) + 1
    if w * h > 9_000_000 or w <= 2 or h <= 2:
        return
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    q = QPainter(img)
    q.setRenderHint(QPainter.Antialiasing)
    q.translate(-br.left(), -br.top())
    q.setPen(QPen(QColor(255, 255, 255), spread * 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin) if spread > 0 else Qt.NoPen)
    for pa, a in paths:
        q.setOpacity(max(0.0, min(1.0, a)))
        q.setBrush(QColor(255, 255, 255))
        q.drawPath(pa)
    q.end()
    arr = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine())[:, : 4 * w].reshape(h, w, 4)
    alpha = arr[..., 3].astype(np.float32)
    if blur_px > 0.6:
        alpha = cv2.GaussianBlur(alpha, (0, 0), blur_px)
    c = QColor(color)
    out = np.empty((h, w, 4), np.uint8)
    a = np.clip(alpha, 0, 255) / 255.0
    out[..., 0] = (a * c.blue()).astype(np.uint8)
    out[..., 1] = (a * c.green()).astype(np.uint8)
    out[..., 2] = (a * c.red()).astype(np.uint8)
    out[..., 3] = (a * 255).astype(np.uint8)
    sh = QImage(out.data, w, h, 4 * w, QImage.Format_ARGB32_Premultiplied).copy()
    p.save()
    p.setOpacity(p.opacity() * opacity)
    p.drawImage(QPointF(br.left() + offset[0], br.top() + offset[1]), sh)
    p.restore()


def _paint_runs(p, it, lay, runs, dep, alpha_all=1.0, ghost=None):
    """Draw text runs [(text, x, baseline, alpha)] with the item's shadow, glow, outline, fill (or 3D)."""
    if not runs:
        return
    px = lay.px
    stroke, stroke_col, sh_blur, sh_dist, sh_op = _legacy(it)
    paths = [(_run_path(lay, tx, x, b), a) for tx, x, b, a in runs if tx]
    base_op = p.opacity()
    flat = dep <= 0.5
    if flat and it.shadow and not (getattr(it, "style", "") == "bar"):
        ang = math.radians(float(sv(it, "shadow_angle")))
        d = sh_dist * px
        off = (math.cos(ang) * d, math.sin(ang) * d)
        if sh_blur * px < 0.8:
            p.save()
            c = QColor(sv(it, "shadow_color"))
            for pa, a in paths:
                p.setOpacity(base_op * sh_op * a)
                p.fillPath(pa.translated(*off), c)
            p.restore()
        else:
            # a soft shadow keeps a little body (spread) so thin and light weights still read on bright skies
            _soft(p, paths, lay, sv(it, "shadow_color"), sh_blur * px, off, sh_op,
                  spread=stroke * px + min(sh_blur, 1.0) * px * 0.10)
    glow = float(sv(it, "glow"))
    if glow > 0.01 and flat:
        gc = sv(it, "glow_color") or it.color
        _soft(p, paths, lay, gc, px * 0.35, (0, 0), min(1.0, glow * 1.1))
        _soft(p, paths, lay, gc, px * 0.10, (0, 0), min(1.0, glow * 0.9))
    if ghost:
        ghost(paths)
    if not flat:
        from . import text3d
        for tx, x, b, a in runs:
            if not tx:
                continue
            p.save()
            p.setOpacity(base_op * a)
            text3d.draw(p, QRectF(x, b - lay.asc, lay.fm.horizontalAdvance(tx) + 4, lay.fm.height()), lay.f, tx, it, dep)
            p.restore()
        return
    brush = _fill_brush(it, lay)
    if stroke > 0:
        pen = QPen(QColor(stroke_col), stroke * px * 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        for pa, a in paths:
            p.setOpacity(base_op * a)
            p.strokePath(pa, pen)
    p.setPen(Qt.NoPen)
    for pa, a in paths:
        p.setOpacity(base_op * a)
        p.fillPath(pa, brush)
    p.setOpacity(base_op)


def _pin_and_rotate(p, it, lay, t):
    if getattr(it, "pin", None):                       # pinned to a moving object (pin.py)
        from .pin import at as _pin_at
        rect_w, rect_h = lay._rw, lay._rh
        pdx, pdy, prot, psc = _pin_at(it, t)
        lay.cx += pdx * rect_w
        lay.cy += pdy * rect_h
        if prot or abs(psc - 1) > 1e-3:
            from PySide6.QtGui import QTransform as _QT
            ptr = _QT()
            ptr.translate(lay.cx, lay.cy)
            ptr.rotate(prot)
            ptr.scale(psc, psc)
            ptr.translate(-lay.cx, -lay.cy)
            p.setTransform(ptr, True)
    rot = float(sv(it, "rot"))
    if abs(rot) > 0.01:
        p.translate(lay.cx, lay.cy)
        p.rotate(rot)
        p.translate(-lay.cx, -lay.cy)


def bounds(it, rect, t=None):
    """The title's outline on screen at time t (or its start): 4 corners, rotated and pinned, for hit tests
    and the selection handles in the preview."""
    from PySide6.QtGui import QPolygonF, QTransform
    lay = Layout(it, rect)
    cx, cy = lay.cx, lay.cy
    tr = QTransform()
    if getattr(it, "pin", None):
        from .pin import at as _pin_at
        pdx, pdy, prot, psc = _pin_at(it, it.start if t is None else t)
        cx += pdx * rect.width()
        cy += pdy * rect.height()
        tr.translate(cx, cy)
        tr.rotate(prot)
        tr.scale(psc, psc)
        tr.translate(-cx, -cy)
    rot = float(sv(it, "rot"))
    tr2 = QTransform()
    tr2.translate(cx, cy)
    tr2.rotate(rot)
    tr2.translate(-cx, -cy)
    pad = lay.px * 0.18
    style = getattr(it, "style", "plain")
    if style in ("box", "bar"):
        pad = max(pad, float(sv(it, "box_pad")) * lay.px)
    b = QRectF(cx - lay.w / 2 - pad, cy - lay.h / 2 - pad * 0.6, lay.w + 2 * pad, lay.h + 1.2 * pad)
    poly = QPolygonF([b.topLeft(), b.topRight(), b.bottomRight(), b.bottomLeft()])
    return tr.map(tr2.map(poly)), QPointF(cx, cy), rot


def draw_text_item(p: QPainter, it, rect: QRectF, t: float):
    """Draw TextItem `it` into `rect` (the video frame area) at project time t."""
    if not (it.start - 1e-3 <= t < it.start + it.dur) or not it.text:
        return
    if getattr(it, "words", None) and getattr(it, "kstyle", ""):     # animated captions: word by word
        from .captions_fx import draw as _caption
        _caption(p, it, rect, t, Layout(it, rect))
        return
    local, left = t - it.start, it.start + it.dur - t
    dur_in = min(0.55, it.dur * 0.35)
    a_in, a_out = _ease(local / dur_in), _ease(left / 0.45)
    anim = getattr(it, "anim", "fade")
    lay = Layout(it, rect)
    lay._rw, lay._rh = rect.width(), rect.height()
    fm, h = lay.fm, lay.fm.height()
    p.save()
    p.setFont(lay.f)
    _pin_and_rotate(p, it, lay, t)
    cx, cy = lay.cx, lay.cy
    alpha = min(a_in, a_out)
    scale, dx, dy, spacing_extra = 1.0, 0.0, 0.0, 0.0
    per_letter = anim in ("rise", "cascade", "wave", "glitch", "counter", "flip", "scatter")
    dep = float(getattr(it, "depth", 0) or 0)
    if anim == "extrude":
        dep = (dep or 60.0) * min(1.0, _ease_back(min(1.0, local / (dur_in * 1.4))))
    from PySide6.QtGui import QTransform
    rot3 = None
    if anim == "spin":
        rot3 = (Qt.YAxis, 90.0 * (1 - _ease(local / (dur_in * 1.3))))
        dep = dep or 45.0
    elif anim == "tilt":
        rot3 = (Qt.XAxis, 75.0 * (1 - _ease(local / (dur_in * 1.3))))
        dep = dep or 45.0
    elif anim == "orbit":
        rot3 = (Qt.YAxis, 22.0 * math.sin(local * 1.6))
        dep = dep or 55.0
    if rot3 is not None and rot3[1] != 0:
        tr = QTransform()
        tr.translate(cx, cy)
        tr.rotate(rot3[1], rot3[0], 1024.0 * rect.height() / 1080.0)
        tr.translate(-cx, -cy)
        p.setTransform(tr, True)

    lines = list(lay.lines)
    if anim == "none":
        alpha = 1.0 if left > 0 else 0.0
    elif anim == "slide":
        dy = (1 - a_in) * 0.06 * rect.height() - (1 - a_out) * 0.03 * rect.height()
    elif anim == "type":                                # letters appear one by one, line after line
        n_show = max(0, int(local / 0.055))
        out_l = []
        for ln in lines:
            out_l.append(ln[: max(0, n_show)])
            n_show -= len(ln)
        lines = out_l
        alpha = a_out
    elif anim == "pop":
        scale = 0.55 + 0.45 * _ease_back(local / dur_in) if local < dur_in else 1.0
    elif anim == "zoom":
        scale = 1.0 + 0.22 * (1 - a_in)
    elif anim == "bounce":
        dy = -(1 - _bounce(min(1.0, local / max(0.1, dur_in * 1.6)))) * rect.height() * 0.10
    elif anim == "track_in":
        spacing_extra = 0.0 if lay.complex else (1 - a_in) * h * 0.55
    elif anim == "blur_in":
        scale = 1.0 + 0.05 * (1 - a_in)
    elif anim == "drop":
        dy = -(1 - _ease_back(min(1.0, local / dur_in))) * rect.height() * 0.12
    elif anim == "shrink":
        scale = 1.0 + 1.6 * (1 - _ease(local / (dur_in * 0.8)))
        alpha = min(alpha, _ease(local / (dur_in * 0.5)))
    elif anim == "neon":
        if local < dur_in * 1.6:
            r = np.random.default_rng(int(local * 30))
            on = local > 0.12 and r.random() < min(0.95, 0.25 + local / (dur_in * 1.6))
            alpha = a_out * (1.0 if on else 0.12)

    box = lay.box()
    if anim == "mask_rise":
        p.setClipRect(QRectF(box.left() - h, box.top() - h * 0.12, box.width() + 2 * h, box.height() + h * 0.24))
        dy = (1 - _ease(local / dur_in)) * lay.h * 1.1
        alpha = a_out
    if anim == "wipe":
        p.setClipRect(QRectF(box.left() - 4, box.top() - h, box.width() * _ease(local / dur_in) + 8, box.height() + 2 * h))
        alpha = a_out

    p.setOpacity(max(0.0, min(1.0, alpha)) * float(sv(it, "opacity")))
    if scale != 1.0:
        p.translate(cx, cy)
        p.scale(scale, scale)
        p.translate(-cx, -cy)
    if dx or dy:
        p.translate(dx, dy)

    def whole_runs(extra_dx=0.0):
        return [(ln, lay.line_x(i) + extra_dx, lay.baseline(i), 1.0) for i, ln in enumerate(lines)]

    if anim == "split":                                # top and bottom halves slide in from opposite sides
        sp = (1 - _ease(local / dur_in)) * rect.width() * 0.25
        _decorate(p, it, lay, min(1.0, a_in))
        for sgn, top in ((-1, True), (1, False)):
            p.save()
            p.setClipRect(QRectF(box.left() - rect.width(), box.top() - h if top else box.center().y(),
                                 box.width() + 2 * rect.width(), box.height() / 2 + h))
            _paint_runs(p, it, lay, whole_runs(sgn * sp), dep)
            p.restore()
        p.restore()
        return

    _decorate(p, it, lay, min(1.0, a_in))

    ghost = None
    if anim == "blur_slide":                           # whips in from the left with motion blur, settles
        k = _ease(local / dur_in)
        p.translate(-(1 - k) * rect.width() * 0.35, 0)
        if k < 0.999:
            def ghost(paths, k=k):
                c = _text_colour(it)
                o = p.opacity()
                for j in range(1, 7):
                    p.setOpacity(o * 0.16)
                    for pa, _a in paths:
                        p.fillPath(pa.translated(-j * (1 - k) * h * 0.35, 0), c)
                p.setOpacity(o)
    elif anim == "blur_in" and local < dur_in:         # soft focus: stacked faint copies pulling in
        spread = (1 - a_in) * h * 0.12

        def ghost(paths, spread=spread):
            c = _text_colour(it)
            o = p.opacity()
            p.setOpacity(o * 0.30)
            for ox, oy in ((-spread, 0), (spread, 0), (0, -spread), (0, spread)):
                for pa, _a in paths:
                    p.fillPath(pa.translated(ox, oy), c)
            p.setOpacity(o)
    elif anim == "glow_on" and local < dur_in * 2:     # the letters light up with a halo that settles
        k = 1 - _ease(local / (dur_in * 2))

        def ghost(paths, k=k):
            _soft(p, paths, lay, sv(it, "glow_color") or it.color, h * 0.18, (0, 0), 0.9 * (0.4 + k))

    if not per_letter or lay.complex:
        if per_letter and lay.complex:                  # joined scripts: whole lines move, never single letters
            runs = []
            for i, ln in enumerate(lines):
                lt = local - i * 0.12
                la = _ease(lt / max(0.12, dur_in * 0.8)) if lt > 0 else 0.0
                off = (1 - la) * h * (0.8 if anim != "cascade" else -0.7)
                if anim == "wave":
                    la, off = 1.0, math.sin(local * 4.2 + i * 0.9) * h * 0.06
                runs.append((ln, lay.line_x(i), lay.baseline(i) + off, la))
        else:
            runs = whole_runs()
        if spacing_extra:
            runs = []
            for i, ln in enumerate(lines):
                x = lay.line_x(i) - spacing_extra * (len(ln) - 1) / 2
                for ch in ln:
                    runs.append((ch, x, lay.baseline(i), 1.0))
                    x += fm.horizontalAdvance(ch) + spacing_extra
        _paint_runs(p, it, lay, runs, dep, ghost=ghost)
        p.restore()
        return

    # ---------------------------------------------------------- per-letter (latin, cyrillic ...)
    runs = []
    k_all = 0
    for li, ln in enumerate(lines):
        x = lay.line_x(li)
        base = lay.baseline(li)
        for ch in ln:
            i = k_all
            k_all += 1
            adv = fm.horizontalAdvance(ch)
            lt = local - i * (0.055 if anim in ("cascade", "counter") else 0.035)
            la = _ease(lt / max(0.12, dur_in * 0.7)) if lt > 0 else 0.0
            oy = ody = 0.0
            glyph = ch
            if anim == "rise":
                oy = (1 - la) * h * 0.8
            elif anim == "cascade":
                oy = (1 - la) * -h * 0.7
            elif anim == "wave":
                la = 1.0 if local > 0 else 0.0
                oy = math.sin(local * 4.2 + i * 0.55) * h * 0.09
            elif anim == "glitch":
                la = 1.0 if lt > 0 else 0.0
                if local < dur_in:
                    rng = np.random.default_rng(int(local * 60) * 97 + i)
                    oy = float(rng.normal(0, h * 0.10 * (1 - local / dur_in)))
                    ody = float(rng.normal(0, h * 0.06 * (1 - local / dur_in)))
            elif anim == "flip":                       # each letter turns over on its horizontal axis
                oy = 0.0
                if la < 0.999:
                    p.save()
                    p.translate(0, base - lay.asc / 2)
                    p.scale(1.0, max(0.02, la))
                    p.translate(0, -(base - lay.asc / 2))
                    _paint_runs(p, it, lay, [(ch, x, base, min(1.0, la * 1.5))], dep)
                    p.restore()
                    x += adv
                    continue
            elif anim == "scatter":
                rr = np.random.default_rng(i * 131 + 7)
                ang = rr.uniform(0, 6.283)
                dist = (1 - la) * h * 2.2
                ody, oy = math.cos(ang) * dist, math.sin(ang) * dist
            elif anim == "counter":
                if la < 1.0 and ch.isdigit():
                    glyph = str(int(np.random.default_rng(int(local * 45) + i).integers(0, 10)))
            a = la if anim not in ("wave", "glitch") else 1.0
            runs.append((glyph, x + ody, base + oy, a))
            x += adv
    _paint_runs(p, it, lay, runs, dep, ghost=ghost)
    p.restore()


def overlay(bgr: np.ndarray, items, t: float) -> np.ndarray:
    """Burn the active text items into a BGR frame (export path)."""
    act = [i for i in items if i.start <= t < i.start + i.dur]
    if not act:
        return bgr
    h, w = bgr.shape[:2]
    img = QImage(np.ascontiguousarray(bgr).data, w, h, 3 * w, QImage.Format_BGR888).copy()
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    for it in act:
        draw_text_item(p, it, QRectF(0, 0, w, h), t)
    p.end()
    return np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine())[:, : 3 * w].reshape(h, w, 3).copy()


# ============================================================================ style presets
# One click sets every style field (never the words, timing or animation). "pos" also places the title.
_BASE = dict(STYLE_DEFAULTS, bold=True, shadow=True, style="plain", depth=0, look3d="block", angle3d=45, color="#ffffff")


def _p(**kw):
    d = dict(_BASE)
    d.update(kw)
    return d


PRESETS = [
    ("clean", "Clean", _p(family="Inter", weight=600, size=0.065, tracking=0.0)),
    ("cinematic", "Cinematic", _p(family="Inter", weight=300, size=0.05, tracking=0.32, caps="upper", shadow_blur=0.6,
                                  shadow_dist=0.0, shadow_op=0.45)),
    ("headline", "Headline", _p(family="Inter", weight=900, size=0.11, tracking=-0.01)),
    ("lower", "Lower third", _p(family="Inter", weight=600, size=0.045, align="left", style="box", box_color="#000000",
                                box_op=0.55, box_pad=0.45, box_radius=0.12, shadow=False, pos=(0.27, 0.84))),
    ("subtitle", "Subtitle", _p(family="Inter", weight=500, size=0.042, shadow_blur=0.45, shadow_dist=0.02,
                                shadow_op=0.85, pos=(0.5, 0.88))),
    ("editorial", "Editorial", _p(family="Playfair Display", weight=400, italic=True, size=0.085, tracking=0.0)),
    ("tag", "Tag", _p(family="Inter", weight=700, size=0.04, tracking=0.1, caps="upper", style="bar",
                      box_color="#3df07a", color="#0b0f0c", shadow=False, box_pad=0.5, box_radius=0.2)),
    ("outline", "Outline", _p(family="Inter", weight=900, size=0.1, caps="upper", color="transparent", stroke=0.025,
                              stroke_color="#ffffff", shadow=False)),
    ("gradient", "Gradient", _p(family="Inter", weight=900, size=0.1, color="#ff6a3d", color2="#ffd23f", grad_angle=0)),
    ("purple_pop", "Purple pop", _p(family="Poppins", weight=900, size=0.1, color="#a855f7", color2="#ec4899", grad_angle=0)),
    ("lime_pop", "Lime pop", _p(family="Poppins", weight=900, size=0.1, color="#d9f99d", color2="#facc15", grad_angle=0)),
    ("neon", "Neon", _p(family="Inter", weight=600, size=0.07, caps="upper", tracking=0.12, color="#7df9ff",
                        glow=0.9, glow_color="#2bd8ff", shadow=False)),
    ("script", "Signature", _p(family="Great Vibes", weight=400, size=0.11, bold=False, tracking=0.0)),
    ("poster", "Poster", _p(family="Anton", weight=400, bold=False, size=0.13, caps="upper", tracking=0.01)),
    ("gold3d", "Gold 3D", _p(family="Playfair Display", weight=800, size=0.1, depth=45, look3d="gold")),
    ("retro3d", "Retro 3D", _p(family="Archivo Black", weight=400, bold=False, size=0.1, depth=60, look3d="retro")),
    ("kufi", "Kufi", _p(family="Cairo", weight=700, size=0.08, tracking=0.0)),
    ("caption", "Captions", _p(family="Inter", weight=600, size=0.046, style="box", box_color="#000000", box_op=0.58,
                               box_pad=0.38, box_radius=0.16, shadow=False, line_h=1.18, pos=(0.5, 0.86))),
    ("news", "Breaking", _p(family="Inter", weight=800, size=0.045, caps="upper", align="left", style="bar",
                            box_color="#e8322f", color="#ffffff", shadow=False, box_pad=0.45, box_radius=0.05,
                            pos=(0.22, 0.86))),
]
PRESET_KEYS = [k for k, _l, _d in PRESETS]


def style_of(it):
    """The style fields of a title, as a plain dict (for saving a preset)."""
    return {k: getattr(it, k) for k in STYLE_KEYS if hasattr(it, k)}


def apply_style(it, d, place=True):
    """Apply a preset / saved style to a title. Words, timing, animation and (unless the preset has one) position stay."""
    for k, v in d.items():
        if k in STYLE_KEYS:
            setattr(it, k, v)
    if place and d.get("pos"):
        it.x, it.y = d["pos"]


def preset_thumb(d, label, w=150, h=78, dpr=2.0):
    """A small card showing a style on dark footage-like ground (for the style gallery)."""
    from types import SimpleNamespace
    img = QImage(int(w * dpr), int(h * dpr), QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor("#2a2f36"))
    g.setColorAt(1, QColor("#14171b"))
    from PySide6.QtGui import QPainterPath as _PP
    path = _PP()
    path.addRoundedRect(QRectF(0, 0, w, h), 7, 7)
    p.fillPath(path, g)
    p.setClipPath(path)
    it = SimpleNamespace(**{k: v for k, v in d.items() if k != "pos"})
    it.text, it.start, it.dur, it.anim, it.pin = label, 0.0, 10.0, "none", {}
    it.x, it.y = 0.5, 0.52
    it.size = 0.30
    rect = QRectF(0, 0, w, h)
    for _ in range(6):                                   # shrink until it fits the card
        lay = Layout(it, rect)
        if lay.w <= w * 0.82:
            break
        it.size *= (w * 0.82) / max(1.0, lay.w)
    if getattr(it, "style", "") in ("box", "bar", "underline"):
        it.size *= 0.82
    draw_text_item(p, it, rect, 5.0)
    p.end()
    return img
