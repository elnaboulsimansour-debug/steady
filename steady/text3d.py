"""3D depth text: extruded letters with lit faces, bevelled edges and a soft contact shadow.

Rendered offscreen at 2x into an ARGB image (clean edges at any size), the shadow is a real Gaussian blur of the
letters' silhouette, then the image is scaled down and cached - so a title costs one render, and per-letter
animations reuse each glyph.

Looks (each sets the face, the sides, the edge light and the shadow):
  block   solid colour, darker sides             gold    polished gold, warm brown sides
  chrome  mirror bands, steel sides              neon    glowing tube outline, dark face, faint sides
  retro   80s chrome-cyan face, hot pink depth   glass   frosted translucent face, tinted sides
  stone   carved stone, deep shadow              candy   glossy colour with a big white highlight
"""
import functools
import math

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen

LOOKS = ["block", "gold", "chrome", "neon", "retro", "glass", "stone", "candy"]
LOOK_LABELS = ["Block", "Gold", "Chrome", "Neon", "Retro 80s", "Glass", "Stone", "Candy"]
SS = 2                                  # supersampling


def _qc(c, a=255):
    q = QColor(c)
    q.setAlpha(a)
    return q


def _mix(c1, c2, k):
    a, b = QColor(c1), QColor(c2)
    return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k),
                  int(a.blue() + (b.blue() - a.blue()) * k), int(a.alpha() + (b.alpha() - a.alpha()) * k))


def _face_brush(look, color, top, bottom):
    g = QLinearGradient(0, top, 0, bottom)
    c = QColor(color)
    if look == "gold":
        for pos, col in ((0, "#fff6c8"), (0.35, "#f2c94c"), (0.55, "#b8860b"), (0.75, "#f7d774"), (1, "#8a5a00")):
            g.setColorAt(pos, QColor(col))
    elif look == "chrome":
        for pos, col in ((0, "#ffffff"), (0.45, "#c9d2dc"), (0.5, "#4a5560"), (0.62, "#9aa6b2"), (1, "#f2f5f8")):
            g.setColorAt(pos, QColor(col))
    elif look == "retro":
        for pos, col in ((0, "#e9fbff"), (0.48, "#5fd3ff"), (0.52, "#1b2a6b"), (0.75, "#ff7ad9"), (1, "#ffe1f4")):
            g.setColorAt(pos, QColor(col))
    elif look == "neon":
        g.setColorAt(0, QColor(12, 14, 18))
        g.setColorAt(1, QColor(6, 7, 9))
    elif look == "glass":
        g.setColorAt(0, _qc("#ffffff", 150))
        g.setColorAt(0.5, _qc(c.lighter(150), 90))
        g.setColorAt(1, _qc(c, 120))
    elif look == "stone":
        g.setColorAt(0, QColor("#c9c3b8"))
        g.setColorAt(1, QColor("#7d776d"))
    elif look == "candy":
        g.setColorAt(0, c.lighter(150))
        g.setColorAt(0.5, c)
        g.setColorAt(1, c.darker(140))
    else:                                                   # block: the user's colour, lit from above
        g.setColorAt(0, c.lighter(118))
        g.setColorAt(1, c.darker(108))
    return QBrush(g)


def _side_colours(look, color):
    """(near, far) colour of the extruded sides."""
    c = QColor(color)
    return {
        "gold": (QColor("#8a5a00"), QColor("#3b2400")),
        "chrome": (QColor("#5b6670"), QColor("#1a1f24")),
        "retro": (QColor("#ff3cac"), QColor("#2b0a5c")),
        "neon": (_qc(c, 120), _qc(c, 10)),
        "glass": (_qc(c.darker(130), 140), _qc(c.darker(200), 60)),
        "stone": (QColor("#5e5850"), QColor("#2a2622")),
        "candy": (c.darker(160), c.darker(260)),
    }.get(look, (c.darker(190), c.darker(330)))


@functools.lru_cache(maxsize=256)
def _render(text, family, px, bold, depth, angle, look, color, spacing=0.0):
    """-> (QImage ARGB premultiplied at 1x, origin offset (ox, oy) of the text box's top-left inside it)."""
    f = QFont(family)
    f.setPixelSize(max(4, int(px * SS)))
    f.setBold(bold)
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing * SS)
    fm = QFontMetricsF(f)
    w = fm.horizontalAdvance(text) + 4 * SS
    h = fm.height()
    d = depth / 100.0 * h * 0.34                             # extrusion length (px at 2x)
    a = math.radians(angle)
    ux, uy = math.cos(a), math.sin(a)
    pad = int(d + h * 0.45 + 12 * SS)
    W, H = int(w + 2 * pad), int(h + 2 * pad)
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    base = QPointF(pad + 2 * SS, pad + fm.ascent())
    path = QPainterPath()
    path.addText(base, f, text)
    near, far = _side_colours(look, color)
    # extrusion: copies from the back to the front, each a little lighter (light comes from the front)
    steps = max(1, min(160, int(d / (0.75 * SS))))
    p.setPen(Qt.NoPen)
    for i in range(steps, 0, -1):
        k = i / steps
        p.setBrush(_mix(near, far, k))
        p.drawPath(path.translated(ux * d * k, uy * d * k))
    # the side edge nearest the face: a thin dark line so the letter separates from its depth
    if d > 0:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_qc(far, 160), 1.0 * SS))
        p.drawPath(path.translated(ux * 1.2 * SS, uy * 1.2 * SS))
    # the face
    top = base.y() - fm.ascent()
    p.setPen(Qt.NoPen)
    p.fillPath(path, _face_brush(look, color, top, top + h))
    # bevel: light on the top-left edges, shade on the bottom-right edges, kept inside the letters
    p.save()
    p.setClipPath(path)
    bw = max(1.2 * SS, h * 0.035)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(_qc("#ffffff", 120 if look not in ("neon", "glass") else 60), bw))
    p.drawPath(path.translated(bw * 0.6, bw * 0.6))
    p.setPen(QPen(_qc("#000000", 90), bw))
    p.drawPath(path.translated(-bw * 0.6, -bw * 0.6))
    if look in ("candy", "glass", "chrome"):                 # a big soft gloss on the upper half
        gl = QLinearGradient(0, top, 0, top + h * 0.55)
        gl.setColorAt(0, _qc("#ffffff", 150 if look == "candy" else 90))
        gl.setColorAt(1, _qc("#ffffff", 0))
        p.fillRect(QRectF(0, top, W, h * 0.5), QBrush(gl))
    p.restore()
    if look == "neon":                                       # the tube: a bright stroke and its glow
        tube = QColor(color)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(tube.lighter(160), max(1.5 * SS, h * 0.03)))
        p.drawPath(path)
    elif look == "retro":
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#ffffff"), max(1.0 * SS, h * 0.018)))
        p.drawPath(path)
    p.end()

    # to numpy for the shadow and the glow (real blurs), then back
    arr = np.frombuffer(img.constBits(), np.uint8).reshape(H, img.bytesPerLine() // 4, 4)[:, :W].astype(np.float32)
    alpha = arr[..., 3] / 255.0
    sil = cv2.GaussianBlur(alpha, (0, 0), max(1.0, h * 0.06))
    shift = int(d + h * 0.05)
    sh = np.zeros_like(sil)
    sx, sy = int(ux * shift), int(abs(uy) * shift + h * 0.04)
    sh[max(0, sy):, max(0, sx):] = sil[:H - max(0, sy), :W - max(0, sx)]
    out = arr.copy()
    if look == "neon":                                       # glow around the tube in its own colour
        tube = QColor(color)
        glow = cv2.GaussianBlur(alpha, (0, 0), h * 0.12) * 0.9
        gcol = np.float32([tube.blue(), tube.green(), tube.red()])
        out[..., :3] = out[..., :3] + (1 - alpha[..., None]) * glow[..., None] * gcol
        out[..., 3] = np.maximum(out[..., 3], glow * 255 * 0.85)
    sa = sh * (0.55 if look != "glass" else 0.3)
    # shadow under everything (premultiplied black)
    a1 = out[..., 3] / 255.0
    out[..., 3] = (a1 + sa * (1 - a1)) * 255.0
    out = np.clip(out, 0, 255)
    small = cv2.resize(out, (W // SS, H // SS), interpolation=cv2.INTER_AREA).astype(np.uint8)
    q = QImage(small.data, small.shape[1], small.shape[0], small.shape[1] * 4, QImage.Format_ARGB32_Premultiplied).copy()
    return q, (pad / SS, (pad - 0) / SS)


def draw(p: QPainter, box: QRectF, f: QFont, text: str, it, depth=None):
    """Draw `text` as 3D letters into `box` (the same box the flat text would use, AlignLeft | AlignVCenter)."""
    if not text.strip():
        return
    fm = QFontMetricsF(f)
    px = f.pixelSize()
    dep = getattr(it, "depth", 0) if depth is None else depth
    img, (ox, oy) = _render(text, f.family(), int(px), bool(f.bold()), int(round(dep)),
                            int(getattr(it, "angle3d", 45)), getattr(it, "look3d", "block"), str(it.color),
                            round(f.letterSpacing(), 1))
    top = box.center().y() - fm.height() / 2
    p.drawImage(QPointF(box.left() - ox, top - oy), img)
