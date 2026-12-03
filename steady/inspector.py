"""Contextual inspector: the right panel morphs to whatever is selected (video / audio / text / nothing).
No tabs. Video controls live in spring-animated accordions."""
import os

from PySide6.QtCore import Qt, Signal, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

from . import motion
from . import i18n
from . import theme as T
from .motion import Spring
from .widgets import InfoButton, Segmented, TickSlider, Toggle, hairline


def body(widgets, spacing=12):
    w = QWidget()
    l = QVBoxLayout(w)
    l.setContentsMargins(0, 4, 0, 14)
    l.setSpacing(spacing)
    for x in widgets:
        l.addWidget(x)
    return w


class _Head(QAbstractButton):
    def __init__(self, title, num):
        super().__init__()
        self.title, self.num, self.open = title, num, True
        self.setFixedHeight(34)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(T.GREEN if self.open else T.MUTED)
        p.setPen(QPen(c, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx, cy = 8, self.height() / 2
        pts = [QPointF(cx - 3, cy - 4), QPointF(cx + 3, cy), QPointF(cx - 3, cy + 4)] if not self.open else [QPointF(cx - 4, cy - 3), QPointF(cx, cy + 3), QPointF(cx + 4, cy - 3)]
        p.drawPolyline(QPolygonF(pts))
        p.setPen(QColor(T.MUTED))
        p.setFont(T.mono(10, False, 1.5))
        p.drawText(QRectF(24, 0, 28, self.height()), Qt.AlignVCenter, f"{self.num:02d}")
        p.setPen(QColor(T.TEXT if self.open else T.MUTED))
        p.setFont(T.mono(11, True, 1.8))
        p.drawText(QRectF(54, 0, self.width() - 54, self.height()), Qt.AlignVCenter, self.title)
        p.setPen(QColor(255, 255, 255, 26))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)


# one short line under each page title (the long explanations stay in the tooltips)
PAGE_LINE = {
    "Stabilize": "Remove camera shake. Pick what you filmed, then tune the smoothness.",
    "Subject": "Mark the person or thing that matters - Steady keeps it in frame.",
    "Looks & colour": "Film looks and colour grading, live in the preview.",
    "Effects": "Film grain, halation, light leaks, mist, VHS, glitch and more.",
    "Clone vibe": "Copy the light and colour of any photo onto your video.",
    "Framing": "9:16, 1:1 and 16:9 versions that follow your subject.",
    "Output": "Final size, AI upscale and export quality.",
    "Clip": "Speed, speed ramps, transitions and a slow camera move.",
    "Gyro + AI fill": "Use the camera's motion data and fill the edges with AI.",
}


class Accordion(QWidget):
    """Collapsible section. Opens and closes with spring physics."""

    def __init__(self, num, title, content, info=None, open_=True):
        super().__init__()
        self.title = title
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.head = _Head(title, num)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addWidget(self.head, 1)
        if info:
            h.addWidget(InfoButton(title, info))
        v.addWidget(row)
        self.head_row = row
        # page mode (the rail shows ONE section at a time): a big title and a one-line description instead of the
        # collapsible header
        self.page = False
        self.page_head = QWidget()
        ph = QVBoxLayout(self.page_head)
        ph.setContentsMargins(2, 6, 2, 12)
        ph.setSpacing(6)
        from .dots import DotHeading
        self.page_title = DotHeading(title, cell=2.6)          # the page name in Steady's LED letters
        line = PAGE_LINE.get(title, info or "")
        self.page_desc = QLabel(line)
        self.page_desc.setObjectName("pageDesc")
        self.page_desc.setWordWrap(True)
        self.page_desc.setVisible(bool(line))
        ph.addWidget(self.page_title)
        ph.addWidget(self.page_desc)
        ph.addWidget(hairline())
        self.page_head.hide()
        v.insertWidget(0, self.page_head)
        self.wrap = QWidget()
        wl = QVBoxLayout(self.wrap)
        wl.setContentsMargins(2, 0, 2, 0)
        wl.addWidget(content)
        v.addWidget(self.wrap)
        self.content, self.open = content, open_
        self.head.open = open_
        self.spring = Spring(self._natural() if open_ else 0, self._set)
        self._set(self.spring.x)
        self.head.clicked.connect(self.toggle)

    def _natural(self):
        return self.content.sizeHint().height() + 6

    def set_page(self, on):
        """Show this section as a full page (title + description, always open) or as a normal accordion."""
        self.page = bool(on)
        self.page_head.setVisible(self.page)
        self.head_row.setVisible(not self.page)
        if self.page:
            self.open = self.head.open = True
            self.spring.to(self._natural(), snap=True)
        self._set(self.spring.x)

    def _set(self, v):
        if self.page:
            self.wrap.setMaximumHeight(16777215)
            self.wrap.setVisible(True)
            return
        self.wrap.setMaximumHeight(16777215 if (self.open and abs(v - self.spring.t) < 0.6) else max(0, int(v)))
        self.wrap.setVisible(v > 0.8 or self.open)

    def toggle(self):
        self.open = not self.open
        self.head.open = self.open
        self.head.update()
        if self.open:
            self.wrap.setVisible(True)
        self.spring.to(self._natural() if self.open else 0)


class MorphStack(QWidget):
    """Swap panels with a springy slide + fade, so context changes feel physical (instant when motion is off)."""

    def __init__(self):
        super().__init__()
        self.l = QVBoxLayout(self)
        self.l.setContentsMargins(0, 0, 0, 0)
        self.items, self.cur = [], -1

    def add(self, w):
        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(w)
        host.hide()
        self.l.addWidget(host)
        self.items.append(host)
        return len(self.items) - 1

    def switch(self, i):
        if i == self.cur:
            return
        old, self.cur = (self.items[self.cur] if self.cur >= 0 else None), i
        if old is not None:
            old.hide()
        new = self.items[i]
        new.show()
        eff = QGraphicsOpacityEffect(new)
        new.setGraphicsEffect(eff)
        lay = new.layout()
        if not motion.ENABLED:
            new.setGraphicsEffect(None)
            lay.setContentsMargins(0, 0, 0, 0)
            return

        if getattr(self, "_state", None):
            self._state["done"] = True                 # an interrupted morph must never touch deleted widgets
        state = self._state = {"done": False}

        def setter(v):
            if state["done"]:
                return
            try:
                eff.setOpacity(max(0.0, min(1.0, v)))
                lay.setContentsMargins(int(max(0.0, (1 - v) * 40)), 0, 0, 0)
                if v >= 0.999:
                    state["done"] = True
                    new.setGraphicsEffect(None)
            except RuntimeError:
                state["done"] = True
        setter(0.0)
        sp = Spring(0.0, setter, k=210, c=22)
        new._spring = sp
        sp.to(1.0)


class Swatches(QWidget):
    changed = Signal(str)
    COLORS = ["#ffffff", "#3df07a", "#000000", "#ffd23f", "#ff4d4d", "#4dd8ff"]

    def __init__(self):
        super().__init__()
        self.sel = 0
        self.setFixedHeight(30)
        self.setCursor(Qt.PointingHandCursor)

    def set(self, color):
        self.sel = self.COLORS.index(color) if color in self.COLORS else -1
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, c in enumerate(self.COLORS):
            r = QRectF(i * 38, 2, 26, 26)
            p.setPen(QPen(QColor(T.GREEN if i == self.sel else T.LINE2), 2 if i == self.sel else 1))
            p.setBrush(QColor(c))
            p.drawRoundedRect(r, 5, 5)

    def mousePressEvent(self, e):
        i = int(e.position().x() // 38)
        if 0 <= i < len(self.COLORS):
            self.sel = i
            self.update()
            self.changed.emit(self.COLORS[i])


class PosGrid(QWidget):
    changed = Signal(float, float)
    XS, YS = (0.2, 0.5, 0.8), (0.15, 0.5, 0.85)

    def __init__(self):
        super().__init__()
        self.cell = (1, 2)
        self.setFixedSize(96, 60)
        self.setCursor(Qt.PointingHandCursor)

    def set(self, x, y):
        self.cell = (min(range(3), key=lambda i: abs(self.XS[i] - x)), min(range(3), key=lambda i: abs(self.YS[i] - y)))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        for cx in range(3):
            for cy in range(3):
                on = (cx, cy) == self.cell
                p.setPen(QPen(QColor(T.GREEN if on else T.LINE2), 1))
                p.setBrush(QColor(T.GREEN) if on else Qt.NoBrush)
                p.drawRect(QRectF(cx * 32 + 1, cy * 20 + 1, 30, 18))

    def mousePressEvent(self, e):
        cx, cy = min(2, int(e.position().x() // 32)), min(2, int(e.position().y() // 20))
        self.cell = (cx, cy)
        self.update()
        self.changed.emit(self.XS[cx], self.YS[cy])


def _row(label, widget, info=None):
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    l.setSpacing(8)
    lb = QLabel(label)
    lb.setFont(T.mono(11, False, 1))
    l.addWidget(lb)
    l.addStretch()
    l.addWidget(widget)
    if info:
        l.addWidget(InfoButton(label, info))
    return w


def _cap(text, info=None, right=None):
    from .widgets import section
    return section(text, info, right)


class AudioPanel(QWidget):
    """Streamlined audio rack: appears when an audio chip is selected."""
    changed = Signal()
    openStudio = Signal()

    CHIPS = ["clean", "denoise", "hum", "deess", "podcast", "radio", "phone", "walkie", "megaphone", "deep",
             "chipmunk", "robot", "underwater", "vintage", "room", "hall", "echo", "bass", "bright", "8d", "karaoke",
             "wide"]

    def __init__(self, info):
        super().__init__()
        self.rack = None
        self.gain = TickSlider(-24, 12, 0, ticks=36, major=6, height=34)
        self.fi = TickSlider(0, 50, 0, ticks=25, major=5, height=30)
        self.fo = TickSlider(0, 50, 0, ticks=25, major=5, height=30)
        self.mute, self.norm = Toggle(False), Toggle(False)
        self.gv, self.fiv, self.fov = QLabel("+0 DB"), QLabel("0.0 S"), QLabel("0.0 S")
        for l in (self.gv, self.fiv, self.fov):
            l.setFont(T.mono(11, True, 1))
            l.setStyleSheet(f"color:{T.GREEN};")
        from PySide6.QtWidgets import QGridLayout, QPushButton
        from . import audio_fx as AF
        self.studio_btn = QPushButton(i18n.t("Edit in Audio studio"))
        self.studio_btn.setObjectName("primary")
        self.studio_btn.clicked.connect(self.openStudio.emit)
        self.replaced = QLabel("")
        self.replaced.setObjectName("muted")
        self.replaced.setWordWrap(True)
        chips = QWidget()
        cg = QGridLayout(chips)
        cg.setContentsMargins(0, 0, 0, 0)
        cg.setSpacing(6)
        self.chip_btns = {}
        for i, k in enumerate(self.CHIPS):
            lab, _g, help_, *_r = AF.CATALOGUE[k]
            b = QPushButton(i18n.t(lab))
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setToolTip(i18n.t(help_))
            b.toggled.connect(self._edit)
            cg.addWidget(b, i // 2, i % 2)
            self.chip_btns[k] = b
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        for w in (self.studio_btn, self.replaced,
                  _cap("One click", "Fix or transform this clip's sound. Several can be combined; they are applied when you export."), chips, hairline(),
                  _cap("Gain", info["gain"], self.gv), self.gain, hairline(), _cap("Fade in", info["fade"], self.fiv), self.fi,
                  _cap("Fade out", None, self.fov), self.fo, hairline(), _row("Mute", self.mute, info["mute"]),
                  _row("Normalize loudness", self.norm, info["norm"])):
            v.addWidget(w)
        v.addStretch()
        for w in (self.gain, self.fi, self.fo):
            w.valueChanged.connect(self._edit)
        for w in (self.mute, self.norm):
            w.toggled.connect(self._edit)

    def load(self, rack):
        self.rack = None
        self.gain.setValue(int(rack.gain_db), emit=False)
        self.fi.setValue(int(rack.fade_in * 10), emit=False)
        self.fo.setValue(int(rack.fade_out * 10), emit=False)
        self.mute.setChecked(rack.mute)
        self.norm.setChecked(rack.normalize)
        ch = set(getattr(rack, "chain", []) or [])
        for k, b in self.chip_btns.items():
            b.blockSignals(True)
            b.setChecked(k in ch)
            b.blockSignals(False)
        rep = getattr(rack, "replace", "")
        self.replaced.setText(i18n.t("Sound edited in the Audio studio") + (": " + os.path.basename(rep) if rep else "") if rep else "")
        self.rack = rack
        self._labels()

    def _labels(self):
        self.gv.setText(f"{self.gain.value():+d} DB")
        self.fiv.setText(f"{self.fi.value() / 10:.1f} s")
        self.fov.setText(f"{self.fo.value() / 10:.1f} s")

    def _edit(self, *_):
        self._labels()
        if self.rack is None:
            return
        r = self.rack
        r.gain_db, r.fade_in, r.fade_out = float(self.gain.value()), self.fi.value() / 10, self.fo.value() / 10
        r.mute, r.normalize = self.mute.isChecked(), self.norm.isChecked()
        r.chain = [k for k, b in self.chip_btns.items() if b.isChecked()]
        self.changed.emit()


class ProjectPanel(QWidget):
    addText = Signal()
    addClip = Signal()

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(10)
        t = QLabel("PROJECT")
        t.setFont(T.mono(12, True, 2))
        t.setStyleSheet(f"color:{T.TEXT};")
        self.stats = QLabel("")
        self.stats.setFont(T.mono(10, True, 1.2))
        self.stats.setStyleSheet(f"color:{T.GREEN};")
        v.addWidget(t)
        v.addWidget(self.stats)
        v.addSpacing(2)
        v.addWidget(hairline())
        v.addSpacing(2)
        cap = QLabel("THE PANEL FOLLOWS YOUR SELECTION")
        cap.setFont(T.mono(9, True, 2))
        cap.setObjectName("faint")
        v.addWidget(cap)
        for mark, txt in (("CLIP", "Click a clip chip to stabilize, frame, grade and animate it."),
                          ("AUDIO", "Click its audio chip for gain, fades and loudness."),
                          ("TEXT", "Click a text chip for typography and motion."),
                          ("STACK", "Drop a file onto a clip to add an alternate take.")):
            row = QHBoxLayout()
            row.setSpacing(10)
            tag = QLabel(mark)
            tag.setFont(T.mono(8, True, 1.5))
            tag.setFixedWidth(52)
            tag.setAlignment(Qt.AlignCenter)
            tag.setStyleSheet(f"color:{T.GREEN}; border:1px solid {T.LINE2}; border-radius:3px; padding:3px 0;")
            lab = QLabel(txt)
            lab.setWordWrap(True)
            lab.setObjectName("muted")
            row.addWidget(tag, 0, Qt.AlignTop)
            row.addWidget(lab, 1)
            v.addLayout(row)
        v.addSpacing(4)
        bb = QHBoxLayout()
        bb.setSpacing(8)
        bc = QPushButton("+ ADD CLIP")
        bc.clicked.connect(self.addClip)
        bt = QPushButton("+ ADD TEXT")
        bt.clicked.connect(self.addText)
        bb.addWidget(bc)
        bb.addWidget(bt)
        v.addLayout(bb)
        v.addStretch()


from .textpanel import TextPanel  # noqa: E402,F401  (the Text inspector lives in its own module)
