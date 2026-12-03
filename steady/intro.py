"""The opening moment (1.0): Steady's LED letters assemble from a field of loose dots, a green light runs through
them, and the whole thing lifts away to show Home. About 1.4 s, once per start. Off in Eco / with animations off,
and skipped by any click or key."""
import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from . import theme as T
from .dots import FONT


def _ease_out(k):
    return 1 - (1 - k) ** 3


def _ease_in_out(k):
    return 4 * k ** 3 if k < 0.5 else 1 - (-2 * k + 2) ** 3 / 2


class Intro(QWidget):
    WORD = "STEADY"
    TOTAL = 1.45

    def __init__(self, host, sub=""):
        super().__init__(host)
        self.host, self.sub = host, sub
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setFocusPolicy(Qt.StrongFocus)
        rng = random.Random(7)
        self.dots = []                                   # (col, row, start dx, start dy, delay)
        for ci, ch in enumerate(self.WORD):
            for ri, row in enumerate(FONT[ch]):
                for cj, v in enumerate(row):
                    if v == "#":
                        a = rng.uniform(0, 2 * math.pi)
                        d = rng.uniform(0.25, 0.9)
                        self.dots.append((ci * 6 + cj, ri, math.cos(a) * d, math.sin(a) * d * 0.6,
                                          (ci * 6 + cj) / (len(self.WORD) * 6) * 0.28 + rng.uniform(0, 0.08)))
        self.t0 = time.perf_counter()
        self.tm = QTimer(self, interval=16)
        self.tm.timeout.connect(self._tick)

    def start(self):
        self.setGeometry(self.host.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self.t0 = time.perf_counter()
        self.tm.start()

    def _tick(self):
        if time.perf_counter() - self.t0 >= self.TOTAL:
            self.finish()
            return
        self.update()

    def finish(self):
        self.tm.stop()
        self.hide()
        self.deleteLater()

    def mousePressEvent(self, e):
        self.finish()

    def keyPressEvent(self, e):
        self.finish()

    def resizeEvent(self, e):
        super().resizeEvent(e)

    def paintEvent(self, e):
        t = time.perf_counter() - self.t0
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        out = max(0.0, min(1.0, (t - 1.05) / 0.4))          # the final lift-away
        fade = 1.0 - _ease_in_out(out)
        bg = QColor(T.BG)
        bg.setAlphaF(fade)
        p.fillRect(self.rect(), bg)
        cols = len(self.WORD) * 6 - 1
        cell = max(6.0, min(W * 0.5 / cols, 20.0))
        x0 = (W - cols * cell) / 2
        y0 = (H - 7 * cell) / 2 - cell * 0.6 - out * 24
        r = cell * 0.32
        sweep = max(0.0, min(1.0, (t - 0.55) / 0.5))       # green light runs through once the word has formed
        p.setPen(Qt.NoPen)
        for col, row, dx, dy, delay in self.dots:
            k = max(0.0, min(1.0, (t - delay) / 0.62))
            e_ = _ease_out(k)
            tx, ty = x0 + (col + 0.5) * cell, y0 + (row + 0.5) * cell
            x = tx + dx * W * 0.5 * (1 - e_)
            y = ty + dy * H * 0.5 * (1 - e_)
            c = QColor(T.TEXT)
            front = abs(col / cols - sweep) if 0 < sweep < 1 else 1.0
            if front < 0.08:
                c = QColor(T.GREEN_HI)
            c.setAlphaF(min(1.0, 0.15 + 0.85 * e_) * fade)
            rr = r * (0.6 + 0.4 * e_) * (1.25 if front < 0.08 else 1.0)
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), rr, rr)
        if self.sub:                                          # the version, quietly, under the word
            a = max(0.0, min(1.0, (t - 0.7) / 0.3)) * fade
            c = QColor(T.MUTED)
            c.setAlphaF(a)
            p.setPen(c)
            p.setFont(T.ui_font(13))
            p.drawText(QRectF(0, y0 + 7 * cell + cell * 1.4, W, 24), Qt.AlignHCenter | Qt.AlignTop, self.sub)
