"""Flat surface panels: a tinted rectangle with hairline edges. Theme-aware, cheap to paint."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import theme as T


class Panel(QWidget):
    """edges: any of 'tblr' - which sides get a hairline. level: 0 = page, 1 = panel, 2 = raised."""

    def __init__(self, radius=0, pad=0, edges="", level=0):
        super().__init__()
        self.radius, self.pad, self.edges, self.level = radius, pad, edges, level
        self.setAttribute(Qt.WA_TranslucentBackground, False)

    def bg(self):
        return (T.BG, T.PANEL, T.PANEL2)[max(0, min(2, self.level))]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.radius:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.bg()))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius)
            if self.edges:
                p.setPen(QPen(QColor(T.LINE), 1))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius)
            return
        p.fillRect(self.rect(), QColor(self.bg()))
        if not self.edges:
            return
        p.setPen(QPen(QColor(T.LINE), 1))
        W, H = self.width() - 1, self.height() - 1
        for ch, (x0, y0, x1, y1) in dict(t=(0, 0, W, 0), b=(0, H, W, H), l=(0, 0, 0, H), r=(W, 0, W, H)).items():
            if ch in self.edges:
                p.drawLine(x0, y0, x1, y1)
