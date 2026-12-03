"""Dot-matrix type: Steady's signature display face, drawn dot by dot (no font file needed)."""
import random

from PySide6.QtCore import Qt, QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

_G = {
 'A': ".###.|#...#|#...#|#####|#...#|#...#|#...#", 'B': "####.|#...#|#...#|####.|#...#|#...#|####.",
 'C': ".###.|#...#|#....|#....|#....|#...#|.###.", 'D': "####.|#...#|#...#|#...#|#...#|#...#|####.",
 'E': "#####|#....|#....|####.|#....|#....|#####", 'F': "#####|#....|#....|####.|#....|#....|#....",
 'G': ".###.|#...#|#....|#.###|#...#|#...#|.###.", 'H': "#...#|#...#|#...#|#####|#...#|#...#|#...#",
 'I': ".###.|..#..|..#..|..#..|..#..|..#..|.###.", 'J': "..###|...#.|...#.|...#.|...#.|#..#.|.###.",
 'K': "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#", 'L': "#....|#....|#....|#....|#....|#....|#####",
 'M': "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#", 'N': "#...#|##..#|#.#.#|#..##|#...#|#...#|#...#",
 'O': ".###.|#...#|#...#|#...#|#...#|#...#|.###.", 'P': "####.|#...#|#...#|####.|#....|#....|#....",
 'Q': ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#", 'R': "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
 'S': ".####|#....|#....|.###.|....#|....#|####.", 'T': "#####|..#..|..#..|..#..|..#..|..#..|..#..",
 'U': "#...#|#...#|#...#|#...#|#...#|#...#|.###.", 'V': "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..",
 'W': "#...#|#...#|#...#|#.#.#|#.#.#|##.##|#...#", 'X': "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#",
 'Y': "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..", 'Z': "#####|....#|...#.|..#..|.#...|#....|#####",
 '0': ".###.|#...#|#...#|#.#.#|#...#|#...#|.###.", '1': "..#..|.##..|..#..|..#..|..#..|..#..|.###.",
 '2': ".###.|#...#|....#|...#.|..#..|.#...|#####", '3': "####.|....#|....#|.###.|....#|....#|####.",
 '4': "...#.|..##.|.#.#.|#..#.|#####|...#.|...#.", '5': "#####|#....|####.|....#|....#|#...#|.###.",
 '6': ".###.|#....|#....|####.|#...#|#...#|.###.", '7': "#####|....#|...#.|..#..|.#...|.#...|.#...",
 '8': ".###.|#...#|#...#|.###.|#...#|#...#|.###.", '9': ".###.|#...#|#...#|.####|....#|....#|.###.",
 '.': ".....|.....|.....|.....|.....|.....|..#..", ':': ".....|..#..|.....|.....|.....|..#..|.....",
 '-': ".....|.....|.....|#####|.....|.....|.....", '%': "##..#|##..#|...#.|..#..|.#...|#..##|#..##",
 'X': "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#", '/': "....#|....#|...#.|..#..|.#...|#....|#....",
 '+': ".....|..#..|..#..|#####|..#..|..#..|.....", ' ': ".....|.....|.....|.....|.....|.....|.....",
 '_': ".....|.....|.....|.....|.....|.....|#####", '>': "..#..|...#.|....#|#####|....#|...#.|..#..",
 '<': "..#..|.#...|#....|#####|#....|.#...|..#..", '!': "..#..|..#..|..#..|..#..|..#..|.....|..#..",
 '?': ".###.|#...#|....#|..##.|..#..|.....|..#..", ',': ".....|.....|.....|.....|.....|..#..|.#...",
 "'": "..#..|..#..|.....|.....|.....|.....|.....", '"': ".#.#.|.#.#.|.....|.....|.....|.....|.....",
 '(': "...#.|..#..|.#...|.#...|.#...|..#..|...#.", ')': ".#...|..#..|...#.|...#.|...#.|..#..|.#...",
 '[': "..###|..#..|..#..|..#..|..#..|..#..|..###", ']': "###..|..#..|..#..|..#..|..#..|..#..|###..",
 '&': ".##..|#..#.|#..#.|.##..|#..#*|#...#|.###*".replace("*", "#"),
 '#': ".#.#.|.#.#.|#####|.#.#.|#####|.#.#.|.#.#.", '@': ".###.|#...#|#.###|#.#.#|#.###|#....|.###.",
 '*': ".....|#.#.#|.###.|#####|.###.|#.#.#|.....", '=': ".....|.....|#####|.....|#####|.....|.....",
 '$': "..#..|.####|#.#..|.###.|..#.#|####.|..#..", '~': ".....|.....|.##.#|#..#.|.....|.....|.....",
 ';': ".....|..#..|.....|.....|..#..|..#..|.#...", '|': "..#..|..#..|..#..|..#..|..#..|..#..|..#..",
 '^': "..#..|.#.#.|#...#|.....|.....|.....|.....", '\\': "#....|#....|.#...|..#..|...#.|....#|....#",
}
FONT = {k: v.split("|") for k, v in _G.items()}
FONT['x'] = FONT['×'] = [".....", ".....", "#...#", ".#.#.", "..#..", ".#.#.", "#...#"]


def width_cells(text):
    return len(text) * 6 - 1


def draw_dot_text(p: QPainter, text, x, y, cell, color, ratio=0.64, jitter=0.0, seed=0, alpha=1.0, off=None, bold=False, highlight=None):
    """Draw text as a dot grid. off: colour of the unlit dots (like a real LED panel) or None.
    highlight: (colour, pos 0..1) lights a narrow vertical band, for shimmer sweeps."""
    if any(c != " " and FONT.get(c) is None and FONT.get(c.upper()) is None for c in text):
        # a script the LED font does not have (Arabic, accented letters): a clean font at the same height
        from PySide6.QtGui import QFont
        from . import i18n
        f = QFont(i18n.ui_family())
        f.setPixelSize(max(8, int(cell * 6.2)))
        f.setBold(True)
        p.save()
        p.setFont(f)
        c = QColor(color)
        c.setAlphaF(alpha)
        p.setPen(c)
        dev_w = p.device().width() if p.device() is not None else 0
        w = max(10, (dev_w - x) if dev_w > x + 10 else len(text) * 6 * cell * 1.6)
        al = (Qt.AlignRight if i18n.is_rtl() else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        p.drawText(QRectF(x, y - cell * 0.6, w, cell * 8.2), al, text)
        p.restore()
        return
    rng = random.Random(seed)
    p.setPen(Qt.NoPen)
    on_c = QColor(color)
    on_c.setAlphaF(alpha)
    off_c = QColor(off) if off else None
    hi_c, hi_pos = (QColor(highlight[0]), highlight[1]) if highlight else (None, 0.0)
    total = max(1, len(text) * 6 - 1)
    r = cell * ratio / 2
    side = cell * 0.9
    for ci, ch in enumerate(text):
        g = FONT.get(ch) or FONT.get(ch.upper()) or FONT[' ']
        for ri, row in enumerate(g):
            for cj, v in enumerate(row):
                lit = v == '#'
                if not lit and off_c is None:
                    continue
                cx, cy = x + (ci * 6 + cj + 0.5) * cell, y + (ri + 0.5) * cell
                if lit and jitter:
                    cx += rng.uniform(-jitter, jitter)
                    cy += rng.uniform(-jitter, jitter)
                use = on_c
                if lit and hi_c is not None and abs((ci * 6 + cj) / total - hi_pos) < 0.09:
                    use = hi_c
                p.setBrush(use if lit else off_c)
                if bold and lit:                                  # chunky rounded cell: heavier, joins its neighbours
                    p.drawRoundedRect(QRectF(cx - side / 2, cy - side / 2, side, side), cell * 0.34, cell * 0.34)
                else:
                    p.drawEllipse(QPointF(cx, cy), r, r)


class DotLabel(QWidget):
    """Dot-matrix readout. color/off default to the live theme (pass "" to keep following it)."""

    def __init__(self, text="", cell=3.0, color="", off="", min_chars=0, bold=False):
        super().__init__()
        self._t, self.cell, self.color, self.off, self.minc, self.bold = text, cell, color, off, min_chars, bold
        self.setFixedHeight(int(7 * cell) + 2)

    def setText(self, t):
        self._t = t
        self.updateGeometry()
        self.update()

    def setColor(self, c):
        self.color = c
        self.update()

    live = None          # a readout's resting value: lit green when the value differs from it, dim at rest

    def _colors(self):
        from . import theme as _T
        if self.live is not None and not self.color:
            on = _T.GREEN if self._t.strip() != str(self.live).strip() else _T.FAINT
        else:
            on = self.color or _T.TEXT
        if self.off:
            off = self.off
        elif self.cell >= 2.5:
            off = QColor(_T.LINE).name()              # unlit LEDs: a faint grid, like a real matrix display
        else:
            off = None                                # small readouts: only the lit dots, or it reads as noise
        return on, off

    def sizeHint(self):
        return QSize(int(width_cells(" " * max(len(self._t), self.minc) if False else "x" * max(len(self._t), self.minc)) * self.cell + self.cell), int(7 * self.cell) + 2)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        from . import i18n
        t = i18n.t(self._t)
        t = t.rjust(self.minc) if self.minc else t
        on, off = self._colors()
        draw_dot_text(p, t, 0, 1, self.cell, on, ratio=0.76, off=off, bold=self.bold)


class DotHeading(QWidget):
    """A heading in Steady's own LED letters (the same dots as the logo). Shrinks its dots to fit a narrow panel;
    scripts the LED font does not have fall back to a clean bold face at the same height."""

    def __init__(self, text, cell=3.0, color=""):
        super().__init__()
        from PySide6.QtWidgets import QSizePolicy
        self.text, self.cell, self.color = text, cell, color
        self.setFixedHeight(int(7 * cell + 6))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._k = 1.0                       # reveal progress: the dots light up left to right
        self._ra = None

    def setText(self, t):
        self.text = t
        self.update()

    def reveal(self, ms=560):
        """Light the letters up in a sweep, a green front running ahead (Steady's signature moment). No-op with
        animations off."""
        from . import theme as _T
        if not _T.motion() or not self.isVisible():
            self._k = 1.0
            self.update()
            return
        from PySide6.QtCore import QEasingCurve, QVariantAnimation
        if self._ra is None:
            self._ra = QVariantAnimation(self)
            self._ra.setStartValue(0.0)
            self._ra.setEndValue(1.0)
            self._ra.setEasingCurve(QEasingCurve.OutCubic)
            self._ra.valueChanged.connect(self._set_k)
        self._ra.stop()
        self._ra.setDuration(ms)
        self._k = 0.0
        self._ra.start()

    def _set_k(self, v):
        self._k = float(v)
        self.update()

    def paintEvent(self, e):
        from . import i18n
        from . import theme as _T
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = i18n.t(self.text).upper()
        if any(c != " " and FONT.get(c) is None for c in t):
            # a script the LED font does not have: the same height in a clean bold face, on the reading side
            from PySide6.QtGui import QFont
            f = QFont(i18n.ui_family())
            f.setPixelSize(max(10, int(self.cell * 6.4)))
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(self.color or _T.TEXT))
            al = (Qt.AlignRight if i18n.is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter | Qt.AlignAbsolute
            p.drawText(QRectF(2, 0, self.width() - 4, self.height()), al, i18n.t(self.text))
            return
        cell = min(self.cell, (self.width() - 4) / max(1, width_cells(t)))
        w = width_cells(t) * cell
        x = self.width() - w - 2 if i18n.is_rtl() else 2
        y = 3 + (7 * self.cell - 7 * cell) / 2
        k = self._k
        if k >= 0.999:
            draw_dot_text(p, t, x, y, cell, self.color or _T.TEXT, bold=True)
            return
        # mid-reveal: unlit letters wait as faint dots, the lit part grows with a green front
        draw_dot_text(p, t, x, y, cell, self.color or _T.TEXT, bold=True, alpha=0.12)
        p.save()
        p.setClipRect(QRectF(x - 2, 0, (w + 4) * k, self.height()))
        draw_dot_text(p, t, x, y, cell, self.color or _T.TEXT, bold=True, highlight=(_T.GREEN, k))
        p.restore()
