"""The Looks browser: every look rendered live on YOUR frame, in a grid, with a strength slider.

Used by the video editor (Colour section) and the photo editor (LOOKS tab). Thumbnails are rendered a few at a
time on the UI thread's idle time (each is ~160 px wide, a few ms), so opening the browser never freezes."""
from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

import threading

import cv2
import numpy as np

from . import looks as L
from . import theme as T
from .widgets import Segmented, TickSlider

TW, TH = 150, 92                     # thumbnail render size (drawn smaller, crisp on HiDPI)


def _qimg(bgr):
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class LookTile(QWidget):
    clicked = Signal(str)

    def __init__(self, name, label):
        super().__init__()
        self.name, self.label = name, label
        self.img, self.sel, self.hover = None, False, 0.0
        self.setFixedHeight(84)
        self.setMinimumWidth(92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(L.description(name) if name in L.LOOKS else "Back to no look.")
        self._t = QTimer(self)
        self._t.setInterval(16)
        self._t.timeout.connect(self._anim)
        self._want = 0.0

    def set_image(self, qimg):
        first = self.img is None and qimg is not None
        self.img = qimg
        self._fade = 1.0
        if first and T.motion() and self.isVisible():          # the first picture eases in over the placeholder
            from PySide6.QtCore import QVariantAnimation
            self._fade = 0.0
            an = QVariantAnimation(self)
            an.setDuration(260)
            an.setStartValue(0.0)
            an.setEndValue(1.0)
            an.valueChanged.connect(lambda v: (setattr(self, "_fade", float(v)), self.update()))
            an.start(QVariantAnimation.DeleteWhenStopped)
        self.update()

    def set_selected(self, on):
        self.sel = on
        self.update()

    def enterEvent(self, e):
        self._want = 1.0
        self._t.start()

    def leaveEvent(self, e):
        self._want = 0.0
        self._t.start()

    def _anim(self):
        self.hover += (self._want - self.hover) * 0.3
        if abs(self._want - self.hover) < 0.02:
            self.hover = self._want
            self._t.stop()
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.name)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        img_r = QRectF(r.left(), r.top(), r.width(), r.height() - 22)
        path = QPainterPath()
        path.addRoundedRect(img_r, 7, 7)
        p.save()
        p.setClipPath(path)
        if self.img is not None:
            # cover-fit with a gentle zoom on hover
            fade = getattr(self, "_fade", 1.0)
            if fade < 1.0:
                p.fillRect(img_r, QColor(T.PANEL2))
                p.setOpacity(fade)
            iw, ih = self.img.width(), self.img.height()
            s = max(img_r.width() / iw, img_r.height() / ih) * (1.0 + 0.06 * self.hover)
            dw, dh = iw * s, ih * s
            p.drawImage(QRectF(img_r.center().x() - dw / 2, img_r.center().y() - dh / 2, dw, dh), self.img)
            p.setOpacity(1.0)
        else:
            p.fillRect(img_r, QColor(T.PANEL2 if hasattr(T, "PANEL2") else T.LINE))
        p.restore()
        pen = QPen(QColor(T.GREEN) if self.sel else QColor(255, 255, 255, int(20 + 60 * self.hover)), 2.0 if self.sel else 1.0)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(img_r.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        if self.sel:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.GREEN))
            p.drawEllipse(QRectF(img_r.right() - 14, img_r.top() + 6, 8, 8))
        p.setPen(QColor(T.TEXT) if (self.sel or self.hover > 0.5) else QColor(T.MUTED))
        p.setFont(T.ui_font(10, self.sel))
        from . import i18n
        p.drawText(QRectF(r.left(), img_r.bottom() + 2, r.width(), 20), Qt.AlignLeft | Qt.AlignVCenter,
                   i18n.t(self.label))


class LookBrowser(QWidget):
    """picked(name, strength) when a look is chosen or its strength changes; name '' = none."""
    picked = Signal(str, float)
    _thumb = Signal(int, str, object)          # (generation, look name, QImage) from the render thread

    def __init__(self, video=True, cols=3, extra=None):
        super().__init__()
        self.video, self.cols = video, cols
        self.extra = list(extra or [])            # [(name, label)] shown under 'Essentials' (photo presets)
        self.src = None
        self.current, self._queue = "", []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        cats = (["ESSENTIALS"] if self.extra else []) + ["ALL"] + [("B & W" if c == "Black & white" else c.capitalize()) for c in L.CATEGORIES]
        self.cat_keys = (["Essentials"] if self.extra else []) + ["All"] + L.CATEGORIES
        self.cats = Segmented(cats, 1 if self.extra else 0, rows=2)
        self.cats.changed.connect(self._filter)
        v.addWidget(self.cats)
        self.grid_w = QWidget()
        self.grid = QGridLayout(self.grid_w)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(6)
        self.grid.setVerticalSpacing(4)
        v.addWidget(self.grid_w)
        self.tiles = {}
        self.tiles[""] = LookTile("", "None")
        for n, lab in self.extra:
            self.tiles[n] = LookTile(n, lab)
        for n in L.NAMES:
            self.tiles[n] = LookTile(n, n)
        for t in self.tiles.values():
            t.clicked.connect(self._pick)
        srow = QHBoxLayout()
        lab = QLabel("STRENGTH")
        lab.setObjectName("muted")
        lab.setFont(T.mono(9, True, 1.4))
        self.strength = TickSlider(0, 100, 100, ticks=0, height=22)
        self.strength.setToolTip("How much of the look: 100 % is the full look, lower is a gentler version of it.")
        self.strength.valueChanged.connect(lambda _v: self._emit())
        self.s_val = QLabel("100%")
        self.s_val.setFont(T.mono(10, True))
        self.s_val.setFixedWidth(44)
        srow.addWidget(lab)
        srow.addWidget(self.strength, 1)
        srow.addWidget(self.s_val)
        v.addLayout(srow)
        self.desc = QLabel("")
        self.desc.setObjectName("muted")
        self.desc.setWordWrap(True)
        self.desc.setFont(T.ui_font(11))
        v.addWidget(self.desc)
        # thumbnails render on a background thread: opening the browser never freezes the window
        self._gen = 0
        self._thumb.connect(self._got_thumb)
        self._filter(self.cats.index())

    # ------------------------------------------------------------- data
    def set_source(self, bgr):
        """The frame every thumbnail is rendered on (the current video frame or the photo)."""
        if bgr is None:
            return
        h, w = bgr.shape[:2]
        s = max(TW / w, TH / h)
        small = cv2.resize(bgr, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        y0, x0 = (small.shape[0] - TH) // 2, (small.shape[1] - TW) // 2
        self.src = np.ascontiguousarray(small[max(0, y0):max(0, y0) + TH, max(0, x0):max(0, x0) + TW])
        self._gen += 1
        gen, src, names, extra = self._gen, self.src, list(self.tiles), self.extra_render

        def work():
            for n in names:
                if gen != self._gen:                      # a newer frame arrived: drop this batch
                    return
                try:
                    if n in L.LOOKS:
                        img = L.apply_preview(src, n, 100.0, video=False)
                    elif n and extra is not None:
                        img = extra(src, n)
                    else:
                        img = src
                    self._thumb.emit(gen, n, _qimg(img).copy())
                except Exception:                         # noqa - a thumbnail is never worth a crash
                    pass
        threading.Thread(target=work, daemon=True, name="look-thumbs").start()

    def _got_thumb(self, gen, n, qimg):
        if gen == self._gen and n in self.tiles:
            self.tiles[n].set_image(qimg)

    extra_render = None               # set by the photo editor: f(bgr, preset_name) -> bgr

    # ------------------------------------------------------------- behaviour
    def _filter(self, i):
        key = self.cat_keys[i]
        if key == "Essentials":
            names = [""] + [n for n, _l in self.extra]
        elif key == "All":
            names = [""] + L.NAMES
        else:
            names = [""] + L.by_category()[key]
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        for k, n in enumerate(names):
            t = self.tiles[n]
            t.setParent(self.grid_w)
            self.grid.addWidget(t, k // self.cols, k % self.cols)
            t.show()
        for n, t in self.tiles.items():
            if n not in names:
                t.hide()

    def _pick(self, name):
        self.current = name
        for n, t in self.tiles.items():
            t.set_selected(n == name)
        self.desc.setText(L.description(name) if name in L.LOOKS else "")
        self._emit()

    def _emit(self):
        self.s_val.setText(f"{self.strength.value()}%")
        self.picked.emit(self.current, float(self.strength.value()))

    def set_current(self, name, strength=100.0):
        """Show the clip's / photo's stored look without emitting."""
        self.current = name if name in self.tiles else ""
        for n, t in self.tiles.items():
            t.set_selected(n == self.current)
        self.strength.blockSignals(True)
        self.strength.setValue(int(strength))
        self.strength.blockSignals(False)
        self.s_val.setText(f"{int(strength)}%")
        self.desc.setText(L.description(self.current) if self.current in L.LOOKS else "")

    def sizeHint(self):
        return QSize(340, 520)
