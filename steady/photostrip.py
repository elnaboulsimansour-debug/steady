"""The photo workspace's filmstrip: every opened photo as a thumbnail, the current one outlined.

Replaces the video timeline when you are editing photos - a photo has no duration, so a timeline would
be noise. Click a thumbnail to switch; drop more photos anywhere to add them."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from . import theme as T

TH = 72


class PhotoStrip(QWidget):
    picked = Signal(int)
    addRequested = Signal()

    def __init__(self):
        super().__init__()
        self.items = []          # [(path, label)]
        self.cur = 0
        self._pix = {}
        self.setFixedHeight(TH + 34)
        self.setMouseTracking(True)
        self._hover = -1

    def set_items(self, items, cur=0):
        self.items, self.cur = list(items), cur
        for p, _ in self.items:
            if p not in self._pix:
                self._pix[p] = self._thumb(p)
        self.update()

    def set_current(self, i):
        self.cur = i
        self.update()

    def _thumb(self, path):
        try:
            import cv2
            from .stills import read_image
            img = read_image(path)
            h, w = img.shape[:2]
            tw = max(8, int(w * TH / max(1, h)))
            img = cv2.resize(img, (tw, TH), interpolation=cv2.INTER_AREA)
            q = QImage(img.data, tw, TH, 3 * tw, QImage.Format_BGR888).copy()
            return QPixmap.fromImage(q)
        except Exception:
            return None

    def _boxes(self):
        x = 14
        out = []
        for p, _ in self.items:
            pm = self._pix.get(p)
            w = pm.width() if pm else TH
            out.append(QRectF(x, 17, w, TH))
            x += w + 10
        return out, x

    def mouseMoveEvent(self, e):
        boxes, _ = self._boxes()
        self._hover = next((i for i, b in enumerate(boxes) if b.contains(e.position())), -1)
        self.setCursor(Qt.PointingHandCursor if self._hover >= 0 else Qt.ArrowCursor)
        self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def mousePressEvent(self, e):
        boxes, end = self._boxes()
        for i, b in enumerate(boxes):
            if b.contains(e.position()):
                self.picked.emit(i)
                return
        if QRectF(end, 17, TH, TH).contains(e.position()):
            self.addRequested.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.PANEL))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawLine(0, 0, self.width(), 0)
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(9, True, 2))
        p.drawText(QRectF(14, 2, 300, 13), Qt.AlignLeft | Qt.AlignVCenter,
                   (__import__("steady.i18n", fromlist=["t"]).t("PHOTOS") + f"  ·  {len(self.items)}") if self.items
                   else __import__("steady.i18n", fromlist=["t"]).t("PHOTOS"))
        boxes, end = self._boxes()
        for i, ((path, label), b) in enumerate(zip(self.items, boxes)):
            pm = self._pix.get(path)
            if pm:
                p.drawPixmap(b, pm, QRectF(pm.rect()))
            else:
                p.fillRect(b, QColor(T.PANEL2))
            sel, hov = i == self.cur, i == self._hover
            p.setPen(QPen(QColor(T.GREEN if sel else (T.LINE2 if hov else T.LINE)), 2.0 if sel else 1.0))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(b.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
            if sel:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GREEN))
                p.drawRoundedRect(QRectF(b.left(), b.bottom() + 5, b.width(), 3), 1.5, 1.5)
        add = QRectF(end, 17, TH, TH)
        p.setPen(QPen(QColor(T.LINE2), 1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(add, 5, 5)
        p.setPen(QPen(QColor(T.MUTED), 1.6))
        cx, cy = add.center().x(), add.center().y()
        p.drawLine(int(cx - 8), int(cy), int(cx + 8), int(cy))
        p.drawLine(int(cx), int(cy - 8), int(cx), int(cy + 8))
