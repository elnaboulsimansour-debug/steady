"""The settings box under an effect (Beta 1.0 (2)): every effect can be opened with EDIT to show its own settings -
strength stays on the main slider; position, size, angle, colour, speed, tempo and the Area live here.

Shared by the video Effects panel (grade_panel.py) and the photo Effects tab (photo_panel.py). The box never owns
the values: it reads them with get() (the effect dict of the clip or photo) and writes each change with
put(name, value) - stored as "key.name" next to the effect's strength. reset() removes all of this effect's
settings. Settings with a point (x/y) or an Area also show a handle on the picture you can drag (on_handle).
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from . import fx_pro as PRO
from . import theme as T
from .dots import DotLabel
from .widgets import Segmented, TickSlider, row_label


def hue_hex(h):
    import colorsys
    r, g, b = colorsys.hsv_to_rgb((float(h) % 360) / 360.0, 0.75, 1.0)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


class FxSettings(QWidget):
    def __init__(self, key, get, put, reset, on_handle=None, kf=None):
        """kf = (has_key(name) -> bool, toggle(name)): adds a keyframe diamond to every setting (video layers)."""
        super().__init__()
        self.key, self.get, self.put, self.reset_cb, self.on_handle = key, get, put, reset, on_handle
        self.kf = kf
        self.diamonds = {}
        self._loading = False
        self.ctrls, self.rows = {}, {}
        g = QGridLayout(self)
        g.setContentsMargins(14, 4, 0, 10)
        g.setHorizontalSpacing(9)
        g.setVerticalSpacing(6)
        line = QWidget()
        line.setFixedWidth(2)
        line.setStyleSheet(f"background:{T.GREEN};")
        r = 0
        for spec in PRO.schema(key):
            name, label, kind = spec[0], spec[1], spec[2]
            tip = spec[-1]
            lab = row_label(label, T.mono(8, True, 1.2), 84, 130)
            lab.setToolTip(tip)
            if kind == "c":
                seg = Segmented(list(spec[3]), int(spec[4]), rows=2 if len(spec[3]) > 3 else 1)
                seg.setToolTip(tip)
                seg.changed.connect(lambda i, n=name: self._changed(n, float(i)))
                g.addWidget(lab, r, 0)
                g.addWidget(seg, r, 1, 1, 2)
                self.ctrls[name] = ("c", seg, None)
                self.rows[name] = [lab, seg]
            else:
                lo, hi, dv = (0, 360, spec[5]) if kind == "h" else (spec[3], spec[4], spec[5])
                sl = TickSlider(int(lo), int(hi), int(dv), ticks=0, major=0, height=20)
                sl.setToolTip(tip)
                if kind == "h":
                    val = QLabel()
                    val.setFixedSize(26, 14)
                    val.setStyleSheet(f"background:{hue_hex(dv)}; border-radius:3px;")
                else:
                    val = DotLabel(str(int(dv)), cell=2.0, min_chars=4)
                    val.live = str(int(dv))
                sl.valueChanged.connect(lambda v, n=name: self._changed(n, float(v)))
                g.addWidget(lab, r, 0)
                g.addWidget(sl, r, 1)
                g.addWidget(val, r, 2)
                self.ctrls[name] = (kind, sl, val)
                self.rows[name] = [lab, sl, val]
            if kf is not None:
                d = KeyButton()
                d.clicked.connect(lambda _=False, n=name: self._key(n))
                g.addWidget(d, r, 3)
                self.diamonds[name] = d
                self.rows[name].append(d)
            r += 1
        b = QPushButton("RESET SETTINGS")
        b.setToolTip("Put this effect's settings back to how they started.")
        b.clicked.connect(self._reset)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(b)
        g.addLayout(row, r, 0, 1, 3)
        g.addWidget(line, 0, 4, r + 1, 1)
        g.setColumnStretch(1, 1)
        self.load()

    # -------------------------------------------------------------- values
    def _value(self, name):
        d = self.get() or {}
        v = d.get(self.key + "." + name)
        return PRO.default(self.key, name) if v is None else float(v)

    def load(self):
        self._loading = True
        try:
            for name, (kind, w, val) in self.ctrls.items():
                v = self._value(name)
                if kind == "c":
                    w.setIndex(int(round(v)))
                else:
                    w.setValue(int(round(v)), emit=False)
                    self._show(kind, val, v)
        finally:
            self._loading = False
        if self.kf is not None:
            for n, d in self.diamonds.items():
                d.setChecked(bool(self.kf[0](n)))
        self._sync()

    def _key(self, name):
        self.kf[1](name)
        self.load()

    def _show(self, kind, val, v):
        if kind == "h":
            val.setStyleSheet(f"background:{hue_hex(v)}; border-radius:3px;")
        else:
            val.setText(str(int(round(v))))

    def _changed(self, name, v):
        kind, _w, val = self.ctrls[name]
        if kind != "c":
            self._show(kind, val, v)
        if self._loading:
            return
        self.put(name, v)
        self._sync()

    def _reset(self):
        self.reset_cb()
        self.load()

    # -------------------------------------------------------------- what's shown
    def _sync(self):
        area_on = "area" in self.ctrls and self._value("area") >= 0.5
        for n in PRO.AREA_NAMES[1:]:
            for w in self.rows.get(n, []):
                w.setVisible(area_on)
        if "src" in self.ctrls:
            picked = self._value("src") >= 0.5
            for n in ("x", "y"):
                for w in self.rows.get(n, []):
                    w.setVisible(picked)
        if self.on_handle is not None:
            self.on_handle(self.key, self.handle())

    def handle(self):
        """What to draw on the picture for this effect: (cx, cy, rx, ry, shape) or None."""
        if "area" in self.ctrls and self._value("area") >= 0.5:
            return (self._value("ax") / 100.0, self._value("ay") / 100.0, self._value("aw") / 200.0,
                    self._value("ah") / 200.0, "rect" if self._value("shape") >= 0.5 else "ellipse")
        pt = PRO.point_names(self.key)
        if pt and ("src" not in self.ctrls or self._value("src") >= 0.5):
            return (self._value("x") / 100.0, self._value("y") / 100.0, 0.025, 0.025 * 16 / 9, "ellipse")
        return None

    def moved(self, cx, cy):
        """The handle was dragged on the picture to (cx, cy) - store it as the area or the point."""
        h = self.handle()
        if h is None:
            return
        if "area" in self.ctrls and self._value("area") >= 0.5:
            nx, ny = "ax", "ay"
        else:
            nx, ny = "x", "y"
        self.put(nx, round(cx * 100.0, 1))
        self.put(ny, round(cy * 100.0, 1))
        self._loading = True
        try:
            for n, v in ((nx, cx), (ny, cy)):
                kind, w, val = self.ctrls[n]
                w.setValue(int(round(v * 100)), emit=False)
                self._show(kind, val, v * 100)
        finally:
            self._loading = False


class FxEditButton(QPushButton):
    """The small EDIT toggle at the end of an effect row."""

    def __init__(self):
        super().__init__("EDIT")
        self.setCheckable(True)
        self.setFixedWidth(52)
        self.setFont(T.mono(8, True, 1.2))
        self.setToolTip("Open this effect's settings: position, size, angle, colour, speed and where it shows.")
        self.setCursor(Qt.PointingHandCursor)


class KeyButton(QPushButton):
    """A keyframe diamond: filled when the setting has a keyframe at the playhead. Click to add or remove it."""

    def __init__(self):
        super().__init__()
        self.setCheckable(True)
        self.setFixedSize(26, 22)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Keyframe: set this value at the playhead. Add two or more and it changes over time.")
        self.setFlat(True)

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.rect().center()
        r = 5.5
        path = QPainterPath()
        path.moveTo(c.x(), c.y() - r)
        path.lineTo(c.x() + r, c.y())
        path.lineTo(c.x(), c.y() + r)
        path.lineTo(c.x() - r, c.y())
        path.closeSubpath()
        col = QColor(T.GREEN)
        if not self.isChecked():
            col = QColor(T.MUTED) if not self.underMouse() else QColor(T.GREEN)
        p.setPen(QPen(col, 1.4))
        if self.isChecked():
            p.setBrush(col)
        p.drawPath(path)
        p.end()
