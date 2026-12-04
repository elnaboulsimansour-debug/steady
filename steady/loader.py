"""Opening a file, shown three ways - one for each kind of media, all built from Steady's dot matrix.

  video  READING FOOTAGE  - the first frame appears as a field of dots (each dot as big as that spot is bright);
         a scan beam crosses it and turns the dots into the real picture behind it as the file is read. Frames
         from through the clip drop into a film strip underneath, with their timecodes.
  photo  DEVELOPING       - the photo resolves out of coarse dots into fine ones and then into the picture, the
         way a print comes up in the developer tray. About a second; it never holds the photo back.
  audio  LISTENING        - columns of dots breathe while the sound is decoded, then rise to the real loudness
         of the recording, left to right, and hand over to the waveform.

The overlay sits on top of the view it belongs to and paints only while it is visible. With motion off (ECO, or
the Motion setting) it is a still frame with the progress number."""
import math
import threading
import time

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import i18n
from . import theme as T
from .dots import draw_dot_text


def _qimg(bgr):
    a = np.ascontiguousarray(bgr[:, :, ::-1])
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format_RGB888).copy()


def _ease(k):
    k = min(1.0, max(0.0, k))
    return 1 - (1 - k) ** 3


def dot_field(bgr, cell, width=1280, tint=0.25, bg=(12, 13, 15), green=(63, 203, 130)):
    """The picture as a halftone of round dots (BGR uint8, `width` wide): each dot is as big as that spot is
    bright and carries its colour, pulled a little toward Steady green. Pure numpy - fast enough to make
    several in a background thread."""
    h, w = bgr.shape[:2]
    height = max(8, int(round(width * h / max(1, w))))
    cell = max(2, int(cell))
    nc, nr = max(2, width // cell), max(2, height // cell)
    lv = cv2.resize(bgr, (nc, nr), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    lum = lv[:, :, 0] * 0.11 + lv[:, :, 1] * 0.59 + lv[:, :, 2] * 0.30
    g = np.array(green[::-1], np.float32) / 255.0                 # given as RGB
    col = lv * (1 - tint) + g[None, None, :] * tint * (0.4 + lum[:, :, None])
    rad = cell * (0.12 + 0.40 * np.sqrt(np.clip(lum, 0, 1)))
    yy, xx = np.mgrid[0:cell, 0:cell].astype(np.float32)
    d = np.hypot(xx - (cell - 1) / 2, yy - (cell - 1) / 2)       # distance inside one cell
    m = np.clip(rad[:, None, :, None] - d[None, :, None, :] + 0.5, 0, 1)     # (nr, cell, nc, cell)
    m = m.reshape(nr * cell, nc * cell)[:, :, None]
    c = np.repeat(np.repeat(np.clip(col, 0, 1), cell, 0), cell, 1)
    b = np.array(bg[::-1], np.float32)[None, None, :] / 255.0
    out = (c * m + b * (1 - m)) * 255
    return cv2.resize(out.astype(np.uint8), (width, height), interpolation=cv2.INTER_LINEAR)


def _hex_rgb(c):
    q = QColor(c)
    return (q.red(), q.green(), q.blue())


def _fit(area, w, h):
    s = min(area.width() / max(1, w), area.height() / max(1, h))
    return QRectF(area.center().x() - w * s / 2, area.center().y() - h * s / 2, w * s, h * s)


class MediaLoader(QWidget):
    """play(kind, path, ...) shows it; set_progress(v) moves it on; done() fades it out (or hands over)."""

    STRIP = 8

    def __init__(self, parent, area=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.area_fn = area                     # where the picture will land (the viewer's own fit), or None
        self.kind, self.alpha, self.prog, self.shown = "", 0.0, 0.0, 0.0
        self._t0 = 0.0
        self._closing = False
        self._img = self._grid = None
        self._fields = []
        self._strip = []
        self._peaks = None
        self._peak_t = 0.0
        self._info = ""
        self._title = ""
        self.tick = QTimer(self, interval=16)
        self.tick.timeout.connect(self._step)
        self.hide()

    # ------------------------------------------------------------------ control
    def play(self, kind, path="", info="", frames=0, fps=0.0):
        self.kind, self.prog, self.shown = kind, 0.0, 0.0
        self.alpha = 0.0 if T.motion() and kind != "photo" else 1.0     # a photo never flashes up undeveloped
        self._t0, self._closing = time.perf_counter(), False
        self._img = self._grid = self._img_src = None
        self._fields = []
        self._strip, self._peaks, self._info = [], None, info
        self._title = {"video": "READING FOOTAGE", "photo": "DEVELOPING", "audio": "LISTENING"}.get(kind, "OPENING")
        self._gen = getattr(self, "_gen", 0) + 1
        if kind in ("video", "photo") and path:
            gen = self._gen
            threading.Thread(target=self._read, args=(gen, kind, path, frames), daemon=True).start()
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self.tick.start()

    def set_progress(self, v):
        self.prog = max(self.prog, min(1.0, float(v)))

    def set_info(self, info):
        self._info = info
        self.update()

    def set_peaks(self, peaks):
        """Audio: the real loudness, one value 0..1 per column - the columns rise to it."""
        self._peaks = np.asarray(peaks, dtype=np.float32)
        self._peak_t = time.perf_counter()

    def done(self, hold_ms=0):
        """Fade out (after the photo / audio reveal has had its moment)."""
        if not self.isVisible():
            return
        if hold_ms and T.motion():
            QTimer.singleShot(hold_ms, self._close)
        else:
            self._close()

    def _close(self):
        self._closing = True
        self.prog = 1.0
        if not T.motion():
            self.alpha = 0.0
            self.tick.stop()
            self.hide()

    def active(self):
        return self.isVisible() and not self._closing

    # ------------------------------------------------------------------ reading (background thread)
    def _read(self, gen, kind, path, frames):
        try:
            if kind == "photo":
                from .stills import read_image
                img = read_image(path)
                h, w = img.shape[:2]
                s = min(1.0, 1600 / max(w, h))
                if s < 1:
                    img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
                if gen == self._gen:
                    self._set_picture(img)
                return
            cap = cv2.VideoCapture(path)
            n = frames or int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            ok, f = cap.read()
            if not ok:
                return
            h, w = f.shape[:2]
            s = min(1.0, 1280 / max(w, h))
            small = lambda fr, sc=s: cv2.resize(fr, (max(2, int(fr.shape[1] * sc)), max(2, int(fr.shape[0] * sc))),  # noqa: E731
                                                interpolation=cv2.INTER_AREA)
            if gen != self._gen:
                return
            self._set_picture(small(f))
            self._strip.append((0.0, small(f, s * 0.22)))
            for k in range(1, self.STRIP):
                if gen != self._gen or n < self.STRIP:
                    break
                idx = int(n * k / self.STRIP)
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, f = cap.read()
                if not ok:
                    break
                self._strip.append((idx / fps, small(f, s * 0.22)))
            cap.release()
        except Exception:
            pass

    PHOTO_CELLS = (72, 48, 32, 22, 15, 10, 7, 5)

    def _set_picture(self, bgr):
        """The picture and its dot fields: one for the video scan, a coarse-to-fine series for the photo."""
        bg, gr = _hex_rgb(T.VIEW), _hex_rgb(T.GREEN)
        if self.kind == "video":
            fields = [dot_field(bgr, 17, 1280, 0.30, bg, gr)]
        else:
            fields = [dot_field(bgr, c * 0.75, 960, 0.22 * (c / 72), bg, gr) for c in self.PHOTO_CELLS]
        self._fields, self._img_src = fields, bgr
        self._grid = True
        self._t_ready = time.perf_counter()

    # ------------------------------------------------------------------ animation
    def _step(self):
        par = self.parentWidget()
        if par is not None and self.geometry() != par.rect():
            self.setGeometry(par.rect())
        if self._closing:
            self.alpha = max(0.0, self.alpha - 0.09)
            if self.alpha <= 0:
                self.tick.stop()
                self.hide()
                return
        else:
            self.alpha = min(1.0, self.alpha + 0.12)
        self.shown += (self.prog - self.shown) * 0.12
        self.update()

    # ------------------------------------------------------------------ drawing
    def paintEvent(self, e):
        if self.alpha <= 0.001:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.alpha)
        t = time.perf_counter() - self._t0 if T.motion() else 0.0
        if self.kind == "photo":
            self._paint_photo(p, t)
        elif self.kind == "audio":
            self._paint_audio(p, t)
        else:
            self._paint_video(p, t)

    def _heading(self, p, x, y, pct=None, right=None):
        """Title in the dot face (or the script's own font), the percentage on the other side, the file under it.
        Arabic and Urdu swap the sides."""
        rtl = i18n.is_rtl()
        W = self.width()
        draw_dot_text(p, i18n.t(self._title), x, y, 2.6, T.GREEN)       # (right-aligned by itself in RTL)
        if pct is not None:
            s = f"{pct:3d}%".strip()
            cell = 3.4
            w = (len(s) * 6 - 1) * cell
            draw_dot_text(p, s, x if rtl else (right or W - 28) - w, y - 4, cell, T.TEXT)
        if self._info:
            p.setFont(T.mono(11, False, 0.5))
            p.setPen(QColor(T.MUTED))
            r = QRectF(x, y + 24, W - 2 * x, 18)
            p.drawText(r, (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(self._info, Qt.ElideMiddle, int(r.width())))

    def _field(self, i):
        """QImage of dot field i (converted once, on the GUI thread)."""
        cache = getattr(self, "_fq", None)
        if cache is None or cache[0] is not self._fields:
            cache = self._fq = (self._fields, {})
        if i not in cache[1] and i < len(self._fields):
            cache[1][i] = _qimg(self._fields[i])
        return cache[1].get(i)

    # -------- video
    def _paint_video(self, p, t):
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.VIEW))
        pct = int(round(self.shown * 100))
        self._heading(p, 28, 26, pct)
        strip_h = 92
        area = QRectF(60, 92, W - 120, H - 92 - strip_h - 44)
        src = getattr(self, "_img_src", None)
        if self._fields and src is not None and area.width() > 40 and area.height() > 40:
            fr = _fit(area, src.shape[1], src.shape[0])
            # viewfinder corners
            p.setPen(QPen(QColor(T.FAINT), 1.4))
            L = 18
            for cx, cy in ((0, 0), (1, 0), (0, 1), (1, 1)):
                x = fr.left() - 10 + cx * (fr.width() + 20)
                y = fr.top() - 10 + cy * (fr.height() + 20)
                p.drawLine(QPointF(x, y), QPointF(x + (L if cx == 0 else -L), y))
                p.drawLine(QPointF(x, y), QPointF(x, y + (L if cy == 0 else -L)))
            # the beam: where it has passed, the real picture
            k = _ease(min(1.0, self.shown * 1.04 + 0.04))
            beam = fr.left() + fr.width() * k
            if not hasattr(self, "_qsrc") or self._qsrc_id is not src:
                self._qsrc, self._qsrc_id = _qimg(src), src
            p.save()
            p.setClipRect(QRectF(fr.left(), fr.top(), beam - fr.left(), fr.height()))
            p.drawImage(fr, self._qsrc)
            p.restore()
            dq = self._field(0)
            if dq is not None:
                p.save()
                p.setClipRect(QRectF(beam, fr.top(), fr.right() - beam + 1, fr.height()))
                p.drawImage(fr, dq)
                p.restore()
            # beam glow
            gl = QLinearGradient(beam - 46, 0, beam + 6, 0)
            c0 = QColor(T.GREEN)
            c0.setAlpha(0)
            c1 = QColor(T.GREEN)
            c1.setAlpha(110)
            gl.setColorAt(0, c0)
            gl.setColorAt(1, c1)
            p.fillRect(QRectF(beam - 46, fr.top(), 52, fr.height()), gl)
            flick = 0.75 + 0.25 * math.sin(t * 22)
            p.setPen(QPen(QColor(T.GREEN_HI), 2.0 * flick))
            p.drawLine(QPointF(beam, fr.top() - 6), QPointF(beam, fr.bottom() + 6))
            # a faint idle sweep across the part still to read
            if T.motion() and beam < fr.right() - 20:
                sx = beam + (fr.right() - beam) * ((t * 0.55) % 1.0)
                c = QColor(T.TEXT)
                c.setAlpha(26)
                p.fillRect(QRectF(sx, fr.top(), 2, fr.height()), c)
        elif area.width() > 40:
            # nothing decoded yet: an empty dot field breathing
            self._idle_field(p, area, t)
        # film strip
        sy = H - strip_h - 22
        n = self.STRIP
        gap = 10
        tw = min(150.0, (W - 120 - gap * (n - 1)) / n)
        th = tw * 9 / 16
        x0 = W / 2 - (n * tw + (n - 1) * gap) / 2
        cur = min(n - 1, int(self.shown * n))
        for i in range(n):
            r = QRectF(x0 + i * (tw + gap), sy + 8, tw, th)
            p.setPen(QPen(QColor(T.LINE2), 1))
            p.setBrush(QColor(T.PANEL))
            p.drawRoundedRect(r, 4, 4)
            if i < len(self._strip):
                ts, fimg = self._strip[i]
                if not hasattr(fimg, "_q"):
                    pass
                key = f"_sq{i}"
                q = getattr(self, key, None)
                if q is None or q[0] is not fimg:
                    q = (fimg, _qimg(fimg), time.perf_counter())
                    setattr(self, key, q)
                a = _ease((time.perf_counter() - q[2]) / 0.35) if T.motion() else 1.0
                p.save()
                p.setOpacity(self.alpha * a)
                rr = r.adjusted(1, 1 + (1 - a) * 8, -1, -1 + (1 - a) * 8)
                p.drawImage(_fit(rr, fimg.shape[1], fimg.shape[0]), q[1])
                p.restore()
                p.setPen(QColor(T.MUTED))
                p.setFont(T.mono(9, False, 0.5))
                mm, ss = divmod(int(ts), 60)
                p.drawText(QPointF(r.x(), r.bottom() + 14), f"{mm:02d}:{ss:02d}")
            if i == cur:
                p.setPen(QPen(QColor(T.GREEN), 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 5, 5)

    def _idle_field(self, p, area, t):
        cell = 22
        nc, nr = int(area.width() / cell), int(area.height() / cell)
        p.setPen(Qt.NoPen)
        for j in range(nr):
            for i in range(nc):
                v = 0.5 + 0.5 * math.sin(i * 0.35 + j * 0.22 - t * 3.2)
                c = QColor(T.GREEN)
                c.setAlpha(int(20 + 70 * v * v))
                p.setBrush(c)
                p.drawEllipse(QPointF(area.x() + (i + 0.5) * cell, area.y() + (j + 0.5) * cell), 1.2 + 1.6 * v, 1.2 + 1.6 * v)

    # -------- photo
    def _paint_photo(self, p, t):
        W, H = self.width(), self.height()
        area = self.area_fn() if self.area_fn else QRectF(24, 24, W - 48, H - 48)
        src = getattr(self, "_img_src", None)
        p.fillRect(self.rect(), QColor(T.VIEW))
        if self._grid is None or src is None:
            self._idle_field(p, area, t)
            self._heading(p, 28, 26)
            return
        fr = _fit(area, src.shape[1], src.shape[0])
        dur = 1.0
        k = min(1.0, (time.perf_counter() - self._t_ready) / dur) if T.motion() else 1.0
        if not hasattr(self, "_qsrc") or self._qsrc_id is not src:
            self._qsrc, self._qsrc_id = _qimg(src), src
        # coarse to fine: step through the dot fields, each one fading into the next
        n = len(self._fields)
        f = _ease(min(1.0, k / 0.8)) * (n - 1)
        i0 = int(f)
        real = _ease(max(0.0, (k - 0.66) / 0.34))
        if real < 1.0 and n:
            a = self._field(i0)
            if a is not None:
                p.drawImage(fr, a)
            if i0 + 1 < n and f - i0 > 0.01:
                b = self._field(i0 + 1)
                p.save()
                p.setOpacity(self.alpha * (f - i0))
                p.drawImage(fr, b)
                p.restore()
        if real > 0:
            p.save()
            p.setOpacity(self.alpha * real)
            p.drawImage(fr, self._qsrc)
            p.restore()
        # the developer line: a soft band rising up the print
        if k < 1.0:
            y = fr.bottom() - fr.height() * _ease(k)
            gl = QLinearGradient(0, y - 30, 0, y + 2)
            c0 = QColor(T.GREEN)
            c0.setAlpha(0)
            c1 = QColor(T.GREEN)
            c1.setAlpha(90)
            gl.setColorAt(0, c0)
            gl.setColorAt(1, c1)
            p.fillRect(QRectF(fr.left(), y - 30, fr.width(), 32), gl)
            p.setPen(QPen(QColor(T.GREEN_HI), 1.4))
            p.drawLine(QPointF(fr.left(), y), QPointF(fr.right(), y))
        if k < 0.9:
            p.save()
            p.setOpacity(self.alpha * (1 - _ease(k / 0.9)))
            self._heading(p, 28, 26)
            p.restore()
        if k >= 1.0 and not self._closing:
            self._close()

    # -------- audio
    def _paint_audio(self, p, t):
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.VIEW))
        self._heading(p, 28, 26, None if self._peaks is None else 100)
        area = QRectF(40, 96, W - 80, H - 150)
        cols = max(24, int(area.width() / 11))
        rows = max(6, int(area.height() / 11))
        cw, ch = area.width() / cols, area.height() / rows
        mid = area.center().y()
        peaks = self._peaks
        if peaks is not None:
            idx = (np.arange(cols) * len(peaks) / cols).astype(int).clip(0, len(peaks) - 1)
            real = peaks[idx]
            pk = (time.perf_counter() - self._peak_t) if T.motion() else 9.0
        p.setPen(Qt.NoPen)
        off = QColor(T.TEXT)
        off.setAlpha(16)
        g = QColor(T.GREEN)
        hi = QColor(T.GREEN_HI)
        for i in range(cols):
            x = area.x() + (i + 0.5) * cw
            # breathing while it decodes: two slow waves and a little noise
            idle = 0.18 + 0.32 * (0.5 + 0.5 * math.sin(i * 0.21 - t * 2.6)) * (0.6 + 0.4 * math.sin(i * 0.07 + t * 1.3))
            v = idle
            if peaks is not None:
                d = min(1.0, max(0.0, (pk - i / cols * 0.45) / 0.35))       # left to right
                v = idle + (float(real[i]) - idle) * _ease(d)
            lit = int(v * rows / 2)
            for j in range(rows // 2 + 1):
                for sgn in (-1, 1):
                    if j == 0 and sgn == 1:
                        continue
                    y = mid + sgn * j * ch
                    on = j <= lit
                    c = (hi if j == lit and peaks is None else g) if on else off
                    p.setBrush(c)
                    rad = min(cw, ch) * (0.30 if on else 0.18)
                    p.drawEllipse(QPointF(x, y), rad, rad)
        # a playhead sweeping across while it listens
        if peaks is None and T.motion():
            sx = area.x() + area.width() * ((t * 0.45) % 1.0)
            c = QColor(T.GREEN)
            c.setAlpha(140)
            p.setPen(QPen(c, 1.6))
            p.drawLine(QPointF(sx, area.top() - 6), QPointF(sx, area.bottom() + 6))
        elif peaks is not None and pk > 0.95 and not self._closing:
            self._close()
