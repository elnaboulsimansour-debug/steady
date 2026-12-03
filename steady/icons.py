"""Line icons on a 24 px grid. 7.0 draws the interface with Lucide (ISC licence, assets/icons/lucide, bundled
offline); a few camera-motion pictograms that Lucide has no equal for (walk, run, drone...) stay hand-built."""
import math
import os

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _L(p, *pts):
    path = QPainterPath(QPointF(*pts[0]))
    for q in pts[1:]:
        path.lineTo(QPointF(*q))
    p.drawPath(path)


def _C(p, x, y, r):
    p.drawEllipse(QPointF(x, y), r, r)


def _R(p, x, y, w, h, r=0.0):
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def walk(p):
    _C(p, 12, 4.6, 1.8); _L(p, (12, 7.5), (11.2, 13)); _L(p, (11.2, 13), (8.5, 19)); _L(p, (11.2, 13), (14.2, 16), (14.6, 20.5))
    _L(p, (11.8, 8.8), (8.6, 11.2)); _L(p, (12, 8.8), (15.2, 11))


def run(p):
    _C(p, 14.2, 4.6, 1.8); _L(p, (13.2, 7.5), (10.6, 13)); _L(p, (10.6, 13), (14.8, 14.6), (14, 20)); _L(p, (10.6, 13), (7.6, 16), (4.8, 15))
    _L(p, (12.8, 9), (16.4, 9.8), (18.4, 7.6)); _L(p, (12.5, 9.2), (9, 9.6), (6.8, 12))


def drone(p):
    _R(p, 9.5, 10.5, 5, 3, 0.8)
    for x, y in ((5, 6.5), (19, 6.5), (5, 17.5), (19, 17.5)):
        _C(p, x, y, 2.2)
    _L(p, (9.5, 10.5), (6.6, 8.1)); _L(p, (14.5, 10.5), (17.4, 8.1)); _L(p, (9.5, 13.5), (6.6, 15.9)); _L(p, (14.5, 13.5), (17.4, 15.9))


def action(p):
    _R(p, 3.5, 7, 17, 10, 2); _C(p, 12, 12, 3); _L(p, (16.6, 9.6), (17.6, 9.6)); _L(p, (8, 7), (9, 5), (15, 5), (16, 7))


def handheld(p):
    _R(p, 8.5, 3.5, 7, 17, 1.6); _L(p, (11, 17.5), (13, 17.5)); _L(p, (5.8, 8), (4.6, 10), (5.8, 12)); _L(p, (18.2, 8), (19.4, 10), (18.2, 12))


def tripod(p):
    _R(p, 8.8, 3.8, 6.4, 4.4, 1); _L(p, (12, 8.2), (12, 11)); _L(p, (12, 11), (6.2, 20.4)); _L(p, (12, 11), (12, 20.4)); _L(p, (12, 11), (17.8, 20.4))


def info(p):
    _C(p, 12, 12, 9); _L(p, (12, 11), (12, 16.5)); _L(p, (12, 7.9), (12, 7.9))


def gear(p):
    _C(p, 12, 12, 3); _C(p, 12, 12, 6.6)
    for k in range(8):
        a = k * math.pi / 4
        _L(p, (12 + 6.6 * math.cos(a), 12 + 6.6 * math.sin(a)), (12 + 9.4 * math.cos(a), 12 + 9.4 * math.sin(a)))


def folder(p):
    _L(p, (3.5, 6.5), (9, 6.5), (11, 9), (20.5, 9), (20.5, 18.5), (3.5, 18.5), (3.5, 6.5))


def play(p):
    p.setBrush(p.pen().color()); _L(p, (8, 5.5), (8, 18.5), (19, 12), (8, 5.5))


def pause(p):
    p.setBrush(p.pen().color()); _R(p, 6.5, 5, 4, 14); _R(p, 13.5, 5, 4, 14)


def export(p):
    _L(p, (12, 4), (12, 15)); _L(p, (7.5, 10.5), (12, 15), (16.5, 10.5)); _L(p, (4.5, 19.5), (19.5, 19.5))


def batch(p):
    _R(p, 5, 4.5, 14, 4.2); _R(p, 5, 10, 14, 4.2); _R(p, 5, 15.5, 14, 4.2)


def tutorial(p):
    _R(p, 3.5, 5, 17, 12, 1.5); _L(p, (10.5, 8.2), (10.5, 13.8), (15, 11), (10.5, 8.2)); _L(p, (8, 19.8), (16, 19.8))


def tool_box(p):
    pen = QPen(p.pen()); pen.setStyle(Qt.DashLine); p.setPen(pen); _R(p, 5, 6, 14, 12)


def tool_ellipse(p):
    p.drawEllipse(QPointF(12, 12), 8, 6)


def tool_lasso(p):
    path = QPainterPath(QPointF(9, 16.5)); path.cubicTo(2.5, 14.5, 3, 6, 11, 5.5); path.cubicTo(19, 5, 21.5, 11.5, 16.5, 15)
    path.cubicTo(13, 17.2, 10, 15, 13, 12.8); p.drawPath(path); _L(p, (9, 16.5), (7.5, 21))


def tool_brush(p):
    pen = QPen(p.pen()); pen.setWidthF(3.4); p.setPen(pen); _L(p, (6.5, 17.5), (15.5, 8.5))
    pen.setWidthF(1.6); p.setPen(pen); _C(p, 18, 6, 2.2); _L(p, (4, 20), (7.5, 19.5))


def target(p):
    _C(p, 12, 12, 7.5); _C(p, 12, 12, 2.2); _L(p, (12, 2.5), (12, 6)); _L(p, (12, 18), (12, 21.5)); _L(p, (2.5, 12), (6, 12)); _L(p, (18, 12), (21.5, 12))


def x(p):
    _L(p, (6, 6), (18, 18)); _L(p, (18, 6), (6, 18))


def upscale(p):
    _R(p, 3.5, 10.5, 8, 8, 0.5); _R(p, 8.5, 4.5, 12, 12, 0.5); _L(p, (13, 11), (17, 7)); _L(p, (13.5, 7), (17, 7), (17, 10.5))


def film(p):
    _R(p, 3.5, 5.5, 17, 13, 1.5)
    _L(p, (7.5, 5.5), (7.5, 18.5)); _L(p, (16.5, 5.5), (16.5, 18.5))
    for y in (8.2, 12, 15.8):
        _L(p, (5.1, y), (6, y)); _L(p, (18, y), (18.9, y))
    _L(p, (10.4, 9.6), (14.2, 12), (10.4, 14.4), (10.4, 9.6))


def zap(p):
    _L(p, (13.2, 3.5), (6.8, 13.4), (11.4, 13.4), (10.6, 20.5), (17.2, 10.4), (12.6, 10.4), (13.2, 3.5))


def stab(p):
    """A frame held level inside a wider frame - the stabilizer's whole idea."""
    _R(p, 2.5, 5.5, 19, 13, 1.5)
    _R(p, 6.5, 8.2, 11, 7.6, 1.0)
    _L(p, (12, 2.2), (12, 4.4)); _L(p, (12, 19.6), (12, 21.8))


def colour(p):
    """Half-filled disc: the before/after of a grade."""
    _C(p, 12, 12, 8.2)
    _L(p, (12, 3.8), (12, 20.2))
    _L(p, (12, 6.4), (16.6, 9.0)); _L(p, (12, 10.4), (18.6, 13.4)); _L(p, (12, 14.4), (16.4, 16.9))


def crop(p):
    _L(p, (6.5, 2.5), (6.5, 17.5), (21.5, 17.5))
    _L(p, (2.5, 6.5), (17.5, 6.5), (17.5, 21.5))


def text(p):
    _L(p, (4.5, 6.5), (4.5, 4.5), (19.5, 4.5), (19.5, 6.5))
    _L(p, (12, 4.5), (12, 19.5))
    _L(p, (8.5, 19.5), (15.5, 19.5))


def palette(p):
    _C(p, 12, 12, 8.4)
    _C(p, 9, 9, 1.3); _C(p, 15.2, 9, 1.3); _C(p, 8.6, 15, 1.3); _C(p, 15.4, 14.6, 1.3)


def transcript(p):
    _R(p, 4.5, 3.5, 15, 17, 1.5)
    for y in (8, 11.4, 14.8):
        _L(p, (7.5, y), (16.5, y))
    _L(p, (7.5, 17.6), (12.5, 17.6))


def pulse(p):
    _L(p, (2.5, 12), (7, 12), (9.5, 5.5), (13, 18.5), (15.5, 12), (21.5, 12))


def branch(p):
    _C(p, 6.5, 6, 2.2); _C(p, 6.5, 18, 2.2); _C(p, 17.5, 12, 2.2)
    _L(p, (6.5, 8.2), (6.5, 15.8))
    _L(p, (8.7, 6.6), (13.4, 10.6)); _L(p, (8.7, 17.4), (13.4, 13.4))


def doc(p):
    _L(p, (5.5, 3.5), (14.5, 3.5), (18.5, 7.5), (18.5, 20.5), (5.5, 20.5), (5.5, 3.5))
    _L(p, (14.5, 3.5), (14.5, 7.5), (18.5, 7.5))
    for y in (11.5, 14.5, 17.4):
        _L(p, (8.5, y), (15.5, y))


def search(p):
    _C(p, 10.5, 10.5, 6.2)
    _L(p, (15.2, 15.2), (20.5, 20.5))


def eye(p):
    path = QPainterPath(QPointF(2.5, 12))
    path.quadTo(QPointF(12, 3.5), QPointF(21.5, 12))
    path.quadTo(QPointF(12, 20.5), QPointF(2.5, 12))
    p.drawPath(path)
    _C(p, 12, 12, 3.1)


def photo(p):
    _R(p, 2.5, 5.5, 19, 13, 1.5)
    _C(p, 8.6, 10.2, 1.6)
    _L(p, (4.2, 17.2), (10, 11.6), (14, 15.2), (16.6, 12.8), (20, 16.4))


ICONS = {k: v for k, v in globals().items() if callable(v) and not k.startswith("_") and k not in ("Qt", "QIcon", "QPainter", "QPixmap", "QPen", "QColor", "QRectF", "QPointF", "QPainterPath")}


_LUCIDE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "icons", "lucide")
# the app's own icon names -> Lucide files
LUCIDE = {"batch": "layers", "branch": "git-branch", "colour": "swatch-book", "palette": "palette", "crop": "crop",
          "doc": "file-text", "eye": "eye", "export": "share", "film": "film", "folder": "folder-open", "gear": "settings",
          "info": "info", "mic": "mic", "music": "audio-lines", "wave": "audio-waveform", "pause": "pause",
          "photo": "image", "play": "play", "pulse": "activity", "search": "search", "sparkle": "sparkles",
          "stab": "scan-line", "target": "crosshair", "text": "type", "tool_box": "square-dashed",
          "tool_brush": "paintbrush", "tool_ellipse": "circle-dashed", "tool_lasso": "lasso", "track": "locate-fixed",
          "transcript": "captions", "tutorial": "graduation-cap", "update": "refresh-cw", "upscale": "scaling",
          "x": "x", "zap": "zap"}
_svg_cache = {}


def _svg(name, color, width):
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    key = (name, color, round(width, 2))
    r = _svg_cache.get(key)
    if r is None:
        path = os.path.join(_LUCIDE_DIR, name + ".svg")
        try:
            with open(path, encoding="utf-8") as fh:
                txt = fh.read()
        except OSError:
            return None
        txt = txt.replace('stroke="currentColor"', f'stroke="{QColor(color).name()}"')
        txt = txt.replace('stroke-width="2"', f'stroke-width="{width:.2f}"')
        r = QSvgRenderer(QByteArray(txt.encode("utf-8")))
        if len(_svg_cache) > 600:
            _svg_cache.clear()
        _svg_cache[key] = r
    return r


def has(name):
    return name in ICONS or name in LUCIDE or os.path.exists(os.path.join(_LUCIDE_DIR, name + ".svg"))


def paint_icon(p, name, rect, color, width=1.6):
    lu = LUCIDE.get(name) or (name if name not in ICONS else None)
    if lu:
        # Lucide is drawn at 2 px on 24; the interface uses a finer 1.75 (same visual weight as the old 1.6 set)
        r = _svg(lu, color, 1.75 if abs(width - 1.6) < 0.05 else max(1.0, width + 0.15))
        if r is not None and r.isValid():
            s = min(rect.width(), rect.height())
            box = QRectF(rect.center().x() - s / 2, rect.center().y() - s / 2, s, s)
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            r.render(p, box)
            p.restore()
            return
    f = ICONS.get(name)
    if not f:
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    s = min(rect.width(), rect.height()) / 24.0
    p.translate(rect.center().x() - 12 * s, rect.center().y() - 12 * s)
    p.scale(s, s)
    p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    f(p)
    p.restore()


def icon(name, color="#f4f4f1", size=18):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    try:
        paint_icon(p, name, QRectF(0, 0, size, size), color)
    except Exception:                         # an icon must never take the app down (e.g. while it closes)
        pass
    finally:
        p.end()
    return QIcon(pm)


def music(p):
    """A waveform: the audio workspace."""
    for i, h in enumerate((4, 9, 14, 8, 17, 11, 6, 12, 5)):
        x = 3.0 + i * 2.25
        _L(p, (x, 12 - h / 2), (x, 12 + h / 2))


def wave(p):
    music(p)


def mic(p):
    _R(p, 9, 3, 6, 11, 3)
    path = QPainterPath(QPointF(5.5, 11))
    path.quadTo(QPointF(5.5, 18), QPointF(12, 18))
    path.quadTo(QPointF(18.5, 18), QPointF(18.5, 11))
    p.drawPath(path)
    _L(p, (12, 18), (12, 21.5))


def sparkle(p):
    """Four-point star: one-click magic."""
    path = QPainterPath(QPointF(12, 2.5))
    for a, b in (((13.6, 10.4), (21.5, 12)), ((13.6, 13.6), (12, 21.5)), ((10.4, 13.6), (2.5, 12)), ((10.4, 10.4), (12, 2.5))):
        path.quadTo(QPointF(*a), QPointF(*b))
    p.drawPath(path)


def text3d(p):
    """A letter with a shadow extrusion: depth text."""
    _L(p, (6, 5), (16, 5))
    _L(p, (11, 5), (11, 18))
    _L(p, (8, 7.5), (18, 7.5))
    _L(p, (13.5, 7.5), (13.5, 20.5))


def track(p):
    """A crosshair locked on a moving dot."""
    _C(p, 12, 12, 6.5)
    _C(p, 12, 12, 1.6)
    for a, b in (((12, 1.5), (12, 5)), ((12, 19), (12, 22.5)), ((1.5, 12), (5, 12)), ((19, 12), (22.5, 12))):
        _L(p, a, b)


def update(p):
    """Circular arrow: updates."""
    path = QPainterPath()
    path.arcMoveTo(4, 4, 16, 16, 30)
    path.arcTo(4, 4, 16, 16, 30, 280)
    p.drawPath(path)
    _L(p, (18.6, 4.8), (19.0, 9.0), (14.8, 9.2))


ICONS.update(music=music, wave=wave, mic=mic, sparkle=sparkle, text3d=text3d, track=track, update=update)
