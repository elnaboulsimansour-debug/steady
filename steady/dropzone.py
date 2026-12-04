"""What happens while files are dragged over Steady.

The surface under the pointer dims and a drop zone rises out of it: a frame of dots that march around the
edge, one tile per kind of file being carried (video, photo, sound - with how many), and one plain sentence
saying exactly what letting go will do ("Open 2 videos and a photo as a new project", "Join 3 sound files in
the Audio studio"). Files Steady cannot open turn the frame amber and say so before the drop, not after.

The overlay never takes the mouse or the drop: the widget under it still receives the drop events and calls
show_for() / hide_zone() from its own dragEnter / dragLeave / drop handlers."""
import math
import os
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import i18n
from . import theme as T
from .dots import draw_dot_text

VIDEO_X = (".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mts", ".m2ts", ".3gp", ".wmv")
PHOTO_X = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
AUDIO_X = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aiff", ".aif")


def kind_of(path):
    e = os.path.splitext(path)[1].lower()
    return "video" if e in VIDEO_X else "photo" if e in PHOTO_X else "audio" if e in AUDIO_X else None


def count(paths):
    """{'video': n, 'photo': n, 'audio': n, 'bad': [names]} - a folder counts the media inside it."""
    out = {"video": 0, "photo": 0, "audio": 0, "bad": []}
    for pth in paths:
        if os.path.isdir(pth):
            try:
                for f in os.listdir(pth):
                    k = kind_of(f)
                    if k:
                        out[k] += 1
            except OSError:
                pass
            continue
        k = kind_of(pth)
        if k:
            out[k] += 1
        else:
            out["bad"].append(os.path.basename(pth) or pth)
    return out


def _n(word, n):
    """'a video' / '2 videos' in the interface language (the translations carry the plural forms)."""
    one = {"video": "a video", "photo": "a photo", "audio": "a sound file"}[word]
    many = {"video": "{} videos", "photo": "{} photos", "audio": "{} sound files"}[word]
    return i18n.t(one) if n == 1 else i18n.t(many).replace("{}", str(n))


def _and(parts):
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " " + i18n.t("and") + " " + parts[-1]


def sentence(c, where, has_project=False, has_sound=False):
    """(headline, detail, ok) for what a drop will do here."""
    vis = c["video"] + c["photo"]
    au = c["audio"]
    pics = [_n(k, c[k]) for k in ("video", "photo") if c[k]]
    if not vis and not au:
        bad = c["bad"]
        names = ", ".join(bad[:2]) + (f" +{len(bad) - 2}" if len(bad) > 2 else "")
        return (i18n.t("Steady can't open this kind of file"),
                (names + "  ·  " if names else "") + i18n.t("Videos, photos and sound files work"), False)
    extra = ""
    if c["bad"]:
        extra = i18n.t("Skipped") + ": " + ", ".join(c["bad"][:2]) + (f" +{len(c['bad']) - 2}" if len(c["bad"]) > 2 else "")
    if where == "studio":
        if au and not vis and has_sound:
            return (i18n.t("Join {} to the end of this track").replace("{}", _n("audio", au)),
                    extra or i18n.t("Undo separates them again"), True)
        if au and not vis:
            return (i18n.t("Open {} in the Audio studio").replace("{}", _n("audio", au)), extra, True)
        return (i18n.t("Open {} in the editor").replace("{}", _and(pics)), extra, True)
    if where == "timeline":
        if vis:
            return (i18n.t("Add {} to the timeline").replace("{}", _and(pics)),
                    extra or i18n.t("Drop on a clip to stack it as another take"), True)
        return (i18n.t("Sound goes to the media bin"), extra, True)
    if vis and (where == "home" or not has_project):
        head = i18n.t("Open {} as a new project").replace("{}", _and(pics))
    elif vis:
        head = i18n.t("Add {} to the end of your project").replace("{}", _and(pics))
    elif au == 1:
        return (i18n.t("Open it in the Audio studio"), extra or i18n.t("Cut, clean and mix the sound"), True)
    else:
        return (i18n.t("Join {} in the Audio studio").replace("{}", _n("audio", au)),
                extra or i18n.t("In the order you picked them"), True)
    if au:
        extra = (extra + "  ·  " if extra else "") + i18n.t("the sound files go to the media bin")
    return head, extra or i18n.t("Everything stays on this computer"), True


class DropOverlay(QWidget):
    ICON = {"video": "film", "photo": "photo", "audio": "music"}

    def __init__(self, host, where="home"):
        super().__init__(host)
        self.where = where
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.c = {"video": 0, "photo": 0, "audio": 0, "bad": []}
        self.head, self.detail, self.ok = "", "", True
        self._k = 0.0
        self._t0 = time.perf_counter()
        self._tile_t = 0.0
        self.tick = QTimer(self, interval=16)
        self.tick.timeout.connect(self.update)
        self.hide()
        from .motion import Spring
        self._sp = Spring(0.0, self._set, k=380.0, c=30.0)

    def _set(self, v):
        self._k = v
        if v <= 0.01 and self._sp.t == 0.0:
            self.tick.stop()
            self.hide()
        self.update()

    def show_for(self, mime, has_project=False, has_sound=False):
        paths = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime is not None else []
        c = count(paths)
        key = (c["video"], c["photo"], c["audio"], len(c["bad"]))
        if key != getattr(self, "_key", None) or not self.isVisible():
            self._tile_t = time.perf_counter()
        self._key = key
        self.c = c
        self.head, self.detail, self.ok = sentence(c, self.where, has_project, has_sound)
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        if T.motion():
            self.tick.start()
        self._sp.to(1.0, snap=not T.motion())
        return self.ok

    def hide_zone(self):
        self._sp.to(0.0, snap=not T.motion())
        if not T.motion():
            self.hide()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, e):
        k = max(0.0, min(1.0, self._k))
        if k <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        t = time.perf_counter() - self._t0 if T.motion() else 0.0
        dim = QColor(T.BG)
        dim.setAlphaF(0.9 * k)
        p.fillRect(self.rect(), dim)
        accent = QColor(T.GREEN if self.ok else T.WARN)
        compact = H < 240                       # the timeline: one line, no tiles
        if compact:
            zw, zh = min(W - 24, 760.0), max(60.0, H - 24)
        else:
            zw, zh = min(W - 64, 620.0), min(H - 64, 290.0)
        s = 0.94 + 0.06 * k
        zone = QRectF(W / 2 - zw * s / 2, H / 2 - zh * s / 2, zw * s, zh * s)
        # a soft fill, then the frame of marching dots
        fill = QColor(accent)
        fill.setAlpha(int(18 * k))
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        rad = 22.0 if not compact else 14.0
        p.drawRoundedRect(zone, rad, rad)
        self._dot_frame(p, zone, rad, accent, k, t)
        if compact:
            self._text(p, zone, k, accent, compact=True)
            return
        # one tile per kind of file, each with its count in the dot face
        kinds = [x for x in ("video", "photo", "audio") if self.c[x]] or ["bad"]
        tw, gap = 76.0, 18.0
        total = len(kinds) * tw + (len(kinds) - 1) * gap
        x0 = zone.center().x() - total / 2
        content = tw + 26 + 6 + 30 + 26                 # tiles, counts, headline, detail
        ty = zone.center().y() - content / 2
        from .icons import icon
        for i, kd in enumerate(kinds):
            a = min(1.0, max(0.0, ((time.perf_counter() - self._tile_t) - i * 0.07) / 0.28)) if T.motion() else 1.0
            a = 1 - (1 - a) ** 3
            lift = (1 - a) * 14
            r = QRectF(x0 + i * (tw + gap), ty + lift, tw, tw)
            p.save()
            p.setOpacity(k * a)
            p.setPen(QPen(accent, 1.4))
            bg = QColor(T.PANEL2)
            p.setBrush(bg)
            p.drawRoundedRect(r, 16, 16)
            ic = icon(self.ICON.get(kd, "x"), accent.name(), 32)
            p.drawPixmap(int(r.center().x() - 16), int(r.center().y() - 16), ic.pixmap(32, 32))
            if kd != "bad":                                     # the count, in the dot face, under its tile
                num = str(self.c[kd])
                cell = 2.2
                draw_dot_text(p, num, r.center().x() - (len(num) * 6 - 1) * cell / 2, r.bottom() + 9, cell, accent.name())
            p.restore()
        self._text(p, QRectF(zone.left(), ty + tw + 32, zone.width(), 60), k, accent)

    def _text(self, p, r, k, accent, compact=False):
        p.save()
        p.setOpacity(k)
        f = T.ui_font(15 if compact else 19, True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT if self.ok else accent))
        fm = p.fontMetrics()
        if compact:
            line = self.head + (f"   ·   {self.detail}" if self.detail else "")
            p.drawText(r, Qt.AlignCenter, fm.elidedText(self.head, Qt.ElideRight, int(r.width() - 40)))
            p.restore()
            return
        hr = QRectF(r.left() + 24, r.top(), r.width() - 48, 30)
        p.drawText(hr, Qt.AlignCenter, fm.elidedText(self.head, Qt.ElideRight, int(hr.width())))
        if self.detail:
            p.setFont(T.ui_font(12))
            p.setPen(QColor(T.MUTED))
            dr = QRectF(r.left() + 24, hr.bottom() + 4, r.width() - 48, 22)
            p.drawText(dr, Qt.AlignCenter, p.fontMetrics().elidedText(self.detail, Qt.ElideRight, int(dr.width())))
        p.restore()

    def _dot_frame(self, p, zone, rad, accent, k, t):
        path = QPainterPath()
        path.addRoundedRect(zone, rad, rad)
        L = path.length()
        step = 11.0
        n = max(8, int(L / step))
        phase = (t * 38.0) % step                      # the dots march clockwise
        p.setPen(Qt.NoPen)
        for i in range(n):
            d = (i * L / n + phase) % L
            pt = path.pointAtPercent(path.percentAtLength(d))
            # a brighter comet travels around the frame
            u = ((d / L) - (t * 0.22) % 1.0) % 1.0
            glow = max(0.0, 1 - u * 6) if T.motion() else 0.0
            c = QColor(accent)
            c.setAlphaF(min(1.0, (0.45 + 0.55 * glow) * k))
            p.setBrush(c)
            r = 1.7 + 1.3 * glow
            p.drawEllipse(QPointF(pt.x(), pt.y()), r, r)
