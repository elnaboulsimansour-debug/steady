"""Live analysis view: what Steady sees while it analyses a clip.

Drawn over the preview while ANALYZING runs. It reads Stabilizer.live (updated ~20x a second by analyze()):
  - the frame being read, dimmed;
  - every point Steady is following (green dots) with its motion since the last frame (a short trail);
  - the points it threw away because they belong to things moving on their own (people, cars, waves) - amber;
  - two frame outlines: where the camera really pointed (white, shaking) and where Steady will hold it (green);
  - the camera path so far: raw (white) against the smooth path (green), filling left to right.
"""
import math
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import i18n
from . import theme as T
from .dots import draw_dot_text
from .util import gaussian_smooth


class LiveScope(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.st, self.alpha, self._img, self._key = None, 0.0, None, None
        self._trail = []                  # last few point clouds, for motion trails
        self._t0, self._fps, self._last_i = 0.0, 0.0, 0
        self.tick = QTimer(self, interval=33)
        self.tick.timeout.connect(self._step)
        self.hide()

    # ------------------------------------------------------------------ control
    def watch(self, st, label="ANALYZING"):
        self.st, self.label = st, label
        self._trail, self._img, self._key = [], None, None
        self._t0, self._fps, self._last_i = time.perf_counter(), 0.0, 0
        self.alpha = 0.0
        self.progress = None              # the whole job's progress (proxy + analysis), set by the app
        self.setGeometry(self.parent().rect())
        self.raise_()
        self.show()
        self.tick.start()

    def stop(self):
        self.st = None                    # fades out in _step

    def _step(self):
        if self.parentWidget() is not None and self.geometry() != self.parentWidget().rect():
            self.setGeometry(self.parentWidget().rect())
        if self.st is None:
            self.alpha = max(0.0, self.alpha - 0.12)
            if self.alpha <= 0:
                self.tick.stop()
                self.hide()
                return
        else:
            self.alpha = min(1.0, self.alpha + 0.15)
            lv = getattr(self.st, "live", None)
            if lv is not None and lv.get("i") != self._key:
                self._key = lv.get("i")
                f = np.ascontiguousarray(lv["frame"][:, :, ::-1])
                self._img = QImage(f.data, f.shape[1], f.shape[0], f.shape[1] * 3, QImage.Format_RGB888).copy()
                if "p1" in lv:
                    self._trail.append((lv["p0"], lv["p1"]))
                    self._trail = self._trail[-6:]
                dt = time.perf_counter() - self._t0
                if dt > 0.5:
                    self._fps = 0.7 * self._fps + 0.3 * (lv["i"] - self._last_i) / dt if self._fps else (lv["i"] - self._last_i) / dt
                    self._t0, self._last_i = time.perf_counter(), lv["i"]
        self.update()

    # ------------------------------------------------------------------ drawing
    def paintEvent(self, e):
        if self.alpha <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.alpha)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.BG))
        st = self.st
        lv = getattr(st, "live", None) if st is not None else None
        graph_h = 118
        area = QRectF(24, 64, W - 48, H - 64 - graph_h - 30)
        # the frame, letterboxed and dimmed
        if self._img is not None and st is not None:
            ar = st.w / max(1, st.h)
            fw = min(area.width(), area.height() * ar)
            fh = fw / ar
            fr = QRectF(area.center().x() - fw / 2, area.center().y() - fh / 2, fw, fh)
            p.drawImage(fr, self._img)
            p.fillRect(fr, QColor(0, 0, 0, 120))
            k = fw / st.w                                     # source px -> screen px
            ox, oy = fr.x(), fr.y()
            # camera frames: raw (shaking) vs the steady target, the gap magnified so it reads
            steps = getattr(st, "live_steps", None)
            if steps and len(steps) > 3:
                arr = np.array(steps[-int(st.fps * 4):] if len(steps) > st.fps * 4 else steps, dtype=np.float64)
                path = np.cumsum(arr, axis=0)
                sm = gaussian_smooth(path, max(1.0, st.fps * 0.35))
                dx, dy, da = (path[-1] - sm[-1])
                mag = 2.0
                p.save()
                p.translate(fr.center())
                p.rotate(math.degrees(da) * mag)
                p.translate(dx * k * mag, dy * k * mag)
                c = QColor(T.TEXT)
                c.setAlpha(150)
                p.setPen(QPen(c, 1.2, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(-fw / 2 * 0.86, -fh / 2 * 0.86, fw * 0.86, fh * 0.86))
                p.restore()
                p.setPen(QPen(QColor(T.GREEN), 1.6))
                p.drawRect(QRectF(fr.center().x() - fw / 2 * 0.86, fr.center().y() - fh / 2 * 0.86, fw * 0.86, fh * 0.86))
                for cx, cy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):          # corner ticks on the steady frame
                    x = fr.center().x() + cx * fw / 2 * 0.86
                    y = fr.center().y() + cy * fh / 2 * 0.86
                    p.drawLine(QPointF(x, y), QPointF(x - cx * 14, y))
                    p.drawLine(QPointF(x, y), QPointF(x, y - cy * 14))
            # trails of the followed points
            g = QColor(T.GREEN)
            for n, (p0, p1) in enumerate(self._trail):
                a = 40 + 200 * (n + 1) / len(self._trail)
                g.setAlpha(int(a * 0.6))
                p.setPen(QPen(g, 1.0))
                for (x0, y0), (x1, y1) in zip(p0[::3], p1[::3]):
                    # where each point came from, doubled so small shakes read; long jumps capped
                    vx, vy = (x0 - x1) * 2 * k, (y0 - y1) * 2 * k
                    ln = math.hypot(vx, vy)
                    if ln > 22:
                        vx, vy = vx * 22 / ln, vy * 22 / ln
                    sx, sy = ox + x1 * k, oy + y1 * k
                    p.drawLine(QPointF(sx, sy), QPointF(sx + vx, sy + vy))
            if lv is not None and "p1" in lv:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GREEN))
                for x, y in lv["p1"]:
                    p.drawEllipse(QPointF(ox + x * k, oy + y * k), 2.1, 2.1)
                amber = QColor("#f2a541")
                p.setPen(QPen(amber, 1.3))
                for x, y in lv["rej"][:300]:
                    sx, sy = ox + x * k, oy + y * k
                    p.drawLine(QPointF(sx - 2.5, sy - 2.5), QPointF(sx + 2.5, sy + 2.5))
                    p.drawLine(QPointF(sx - 2.5, sy + 2.5), QPointF(sx + 2.5, sy - 2.5))
        # heading + live numbers
        n = max(1, (lv or {}).get("n") or getattr(st, "n_est", 0) or 1) if st is not None else 1
        i = (lv or {}).get("i", 0)
        pct = min(99, int(100 * i / n)) if st is not None else 100
        if self.progress is not None:     # one number from start to finish, the same as the loader showed
            pct = min(99, int(100 * self.progress))
        draw_dot_text(p, f"{i18n.t(self.label)} {pct}%", 26, 22, 2.6,
                      T.GREEN)
        p.setFont(T.mono(11, False, 1))
        kept = len(lv["p1"]) if lv and "p1" in lv else 0
        rej = len(lv["rej"]) if lv and "rej" in lv else 0
        conf = int(100 * (lv or {}).get("conf", 0))
        legend = [(T.GREEN, f"{kept} " + i18n.t("points followed")),
                  ("#f2a541", f"{rej} " + i18n.t("ignored, moving on their own")),
                  (T.TEXT, i18n.t("camera as filmed")),
                  (T.GREEN, i18n.t("held steady"))]
        x = W - 24
        p.setPen(QColor(T.MUTED))
        stats = f"{i18n.t('FRAME')} {i} / {n}   ·   {conf}% {i18n.t('SURE')}   ·   {self._fps:.0f} FPS"
        fm = p.fontMetrics()
        p.drawText(QPointF(x - fm.horizontalAdvance(stats), 34), stats)
        y = 52
        lx = 26
        for col, txt in legend:
            if lx + fm.horizontalAdvance(txt) + 12 > W - 24:
                break
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(lx + 3, y - 4), 3, 3)
            p.setPen(QColor(T.MUTED))
            p.drawText(QPointF(lx + 12, y), txt)
            lx += fm.horizontalAdvance(txt) + 34
        # camera path, filling left to right
        gr = QRectF(24, H - graph_h - 18, W - 48, graph_h)
        p.setPen(QPen(QColor(T.LINE), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawRoundedRect(gr, 8, 8)
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(9, False, 1))
        p.drawText(QPointF(gr.x() + 12, gr.y() + 16), i18n.t("CAMERA PATH  ·  white = as filmed  ·  green = after Steady"))
        steps = getattr(st, "live_steps", None) if st is not None else None
        if steps and len(steps) > 4:
            path = np.cumsum(np.array(steps, dtype=np.float64), axis=0)
            sm = gaussian_smooth(path, max(1.0, st.fps * 0.6))
            nn = len(path)
            inner = gr.adjusted(12, 24, -12, -10)
            for col_i, off in ((0, -0.25), (1, 0.25)):         # x on the top half, y on the bottom half
                raw, smo = path[:, col_i], sm[:, col_i]
                lo, hi = float(min(raw.min(), smo.min())), float(max(raw.max(), smo.max()))
                rng = max(hi - lo, st.w * 0.01)
                cy = inner.center().y() + off * inner.height()
                hh = inner.height() * 0.22

                def pt(j, v):
                    return QPointF(inner.x() + inner.width() * j / max(n, nn), cy + (0.5 - (v - lo) / rng) * 2 * hh)
                step = max(1, nn // 900)
                for arr, pen in ((raw, QPen(QColor(T.MUTED), 1)), (smo, QPen(QColor(T.GREEN), 2))):
                    pp = QPainterPath(pt(0, arr[0]))
                    for j in range(step, nn, step):
                        pp.lineTo(pt(j, arr[j]))
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawPath(pp)
            xh = inner.x() + inner.width() * nn / max(n, nn)
            p.setPen(QPen(QColor(T.GREEN), 1, Qt.DotLine))
            p.drawLine(QPointF(xh, inner.top()), QPointF(xh, inner.bottom()))
