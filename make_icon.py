"""Draws the Steady icon: a shaky dotted line that locks into a straight green one (assets/steady.png + .ico)."""
import math, os, random
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication
app = QApplication([])
S = 512
img = QImage(S, S, QImage.Format_ARGB32); img.fill(0)
p = QPainter(img); p.setRenderHint(QPainter.Antialiasing)
p.setBrush(QColor("#050505")); p.setPen(QPen(QColor("#2a2a2a"), 4)); p.drawRoundedRect(QRectF(14, 14, S - 28, S - 28), 70, 70)
p.setPen(QPen(QColor("#f4f4f1"), 9, Qt.SolidLine, Qt.SquareCap))              # viewfinder corners
a, o = 62, 62
for x, y, dx, dy in ((o, o, 1, 1), (S - o, o, -1, 1), (o, S - o, 1, -1), (S - o, S - o, -1, -1)):
    p.drawLine(QPointF(x, y), QPointF(x + dx * a, y)); p.drawLine(QPointF(x, y), QPointF(x, y + dy * a))
random.seed(11); n = 13
p.setPen(Qt.NoPen)
for i in range(n):
    t = i / (n - 1); x = 100 + t * 312
    amp = max(0.0, 1 - t / 0.62) ** 1.5 * 92
    y = 256 + amp * random.choice([-1, 1]) * random.uniform(0.45, 1.0)
    col = QColor("#f4f4f1") if t < 0.55 else QColor("#3df07a")
    p.setBrush(col); r = 15 if t > 0.55 else 13
    p.drawEllipse(QPointF(x, y), r, r)
p.end()
os.makedirs("assets", exist_ok=True)
img.save("assets/steady.png")
from PIL import Image
Image.open("assets/steady.png").save("assets/steady.ico", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("icon ok")
