"""Green screen and Picture in picture windows. Both change the selected clip live (you see it in the preview while
you drag) and are one Undo step each."""
import os

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)

from . import chroma as CK
from . import i18n
from . import pip as PIP
from .dots import DotHeading
from .widgets import Segmented, TickSlider, Toggle

t = i18n.t


class _Sheet(QDialog):
    KEY = ""
    DEF = {}
    TITLE = ""
    SUB = ""

    def __init__(self, w):
        super().__init__(w)
        from .widgets import pop_in
        pop_in(self)
        self.w = w
        self.setWindowTitle(t(self.TITLE))
        self.setObjectName("root")
        self.setModal(False)
        self.resize(460, 560)
        w.push_undo()
        w.say(t(self.TITLE).upper())
        self.s = dict(self.DEF, **((w.cl.settings or {}).get(self.KEY) or {}))
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(26, 22, 26, 20)
        self.v.setSpacing(10)
        self.v.addWidget(DotHeading(self.TITLE, cell=3.0))
        sub = QLabel(t(self.SUB))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        self.v.addWidget(sub)
        self.grid = QGridLayout()
        self.grid.setVerticalSpacing(8)
        self.grid.setHorizontalSpacing(12)
        self.v.addLayout(self.grid)
        self._row = 0
        self._due = QTimer(self, singleShot=True, interval=60)
        self._due.timeout.connect(self._apply)

    def row(self, label, widget):
        lb = QLabel(t(label))
        lb.setObjectName("muted")
        self.grid.addWidget(lb, self._row, 0)
        self.grid.addWidget(widget, self._row, 1)
        self._row += 1
        return widget

    def slider(self, label, key, lo=0, hi=100):
        s = TickSlider(lo, hi, int(self.s[key]), height=34)
        s.valueChanged.connect(lambda v, k=key: self.set(k, int(v)))
        return self.row(label, s)

    def toggle(self, label, key):
        tg = Toggle(bool(self.s[key]))
        tg.toggled.connect(lambda v, k=key: self.set(k, bool(v)))
        return self.row(label, tg)

    def finish(self):
        self.v.addStretch()
        nav = QHBoxLayout()
        off = QPushButton(t("Turn off"))
        off.clicked.connect(lambda: (self.set("on", False), self.accept()))
        nav.addWidget(off)
        nav.addStretch()
        done = QPushButton(t("Done"))
        done.setObjectName("primary")
        done.setMinimumWidth(110)
        done.clicked.connect(self.accept)
        nav.addWidget(done)
        self.v.addLayout(nav)

    def set(self, k, v):
        self.s[k] = v
        self._due.start()

    def _apply(self):
        cl = self.w.cl
        if cl is None:
            return
        cl.settings = dict(cl.settings or {}, **{self.KEY: dict(self.s)})
        self.w.replan()

    def done(self, r):
        self._due.stop()
        self._apply()
        super().done(r)


class GreenScreenSheet(_Sheet):
    KEY = "chroma"
    DEF = CK.DEFAULT
    TITLE = "Green screen"
    SUB = "Takes out a green or blue screen with clean hair and edges, removes the green glow on the person and lights them with the new background."

    BEHIND = ("colour", "image", "video", "blur")

    def __init__(self, w):
        super().__init__(w)
        self.s["on"] = True
        self.key_lbl = QPushButton(t("Automatic") if not self.s["key"] else self.s["key"])
        self.key_lbl.setToolTip(t("Steady finds the screen colour for you. Click to pick it yourself."))
        self.key_lbl.clicked.connect(self._pick_key)
        kr = QHBoxLayout()
        kr.addWidget(self.key_lbl, 1)
        auto = QPushButton(t("Auto"))
        auto.clicked.connect(lambda: (self.set("key", ""), self.key_lbl.setText(t("Automatic"))))
        kr.addWidget(auto)
        lbl = QLabel(t("Screen colour"))
        lbl.setObjectName("muted")
        self.grid.addWidget(lbl, self._row, 0)
        self.grid.addLayout(kr, self._row, 1)
        self._row += 1
        self.slider("Strength", "strength")
        self.slider("Soft edges", "soft")
        self.slider("Hair detail", "detail")
        self.slider("Remove green glow", "spill")
        self.slider("Blend into the scene", "wrap")
        self.seg = Segmented([t("Colour"), t("Picture"), t("Video"), t("Blurred")],
                             self.BEHIND.index(self.s["behind"]) if self.s["behind"] in self.BEHIND else 0)
        self.seg.changed.connect(self._behind)
        self.row("Behind", self.seg)
        self.pick = QPushButton("")
        self.pick.clicked.connect(self._choose)
        self.row("", self.pick)
        self._sync_pick()
        self.finish()
        self._due.start()

    def _pick_key(self):
        c = QColorDialog.getColor(QColor(self.s["key"] or "#00b140"), self, t("Screen colour"))
        if c.isValid():
            self.set("key", c.name())
            self.key_lbl.setText(c.name())

    def _behind(self, i):
        self.set("behind", self.BEHIND[i])
        self._sync_pick()

    def _sync_pick(self):
        b = self.s["behind"]
        self.pick.setVisible(b != "blur")
        if b == "colour":
            self.pick.setText(t("Pick a colour") + "  " + (self.s.get("colour") or ""))
        else:
            p = self.s.get("image") or ""
            self.pick.setText(os.path.basename(p) if p else (t("Choose a picture") if b == "image" else t("Choose a video")))

    def _choose(self):
        b = self.s["behind"]
        if b == "colour":
            c = QColorDialog.getColor(QColor(self.s.get("colour") or "#1f2a36"), self, t("Behind"))
            if c.isValid():
                self.set("colour", c.name())
        else:
            flt = "Images (*.png *.jpg *.jpeg *.webp *.bmp)" if b == "image" else "Videos (*.mp4 *.mov *.mkv *.webm *.m4v *.avi)"
            p, _ = QFileDialog.getOpenFileName(self, t("Behind"), "", flt)
            if p:
                self.set("image", os.path.abspath(p))
        self._sync_pick()


class PipSheet(_Sheet):
    KEY = "pip"
    DEF = PIP.DEFAULT
    TITLE = "Picture in picture"
    SUB = "A second video or a picture in a box over this clip: a face cam, a product, a screen recording."

    def __init__(self, w):
        super().__init__(w)
        self.pick = QPushButton("")
        self.pick.clicked.connect(self._choose)
        self.row("Video or picture", self.pick)
        names = [t("Top right"), t("Top left"), t("Bottom right"), t("Bottom left"), t("Middle")]
        seg = Segmented(names, PIP.CORNERS.index(self.s["corner"]) if self.s["corner"] in PIP.CORNERS else 2, rows=2)
        seg.changed.connect(lambda i: self.set("corner", PIP.CORNERS[i]))
        self.row("Where", seg)
        self.slider("Size", "size", 10, 70)
        self.slider("Space from the edge", "margin", 0, 15)
        self.slider("Round corners", "round", 0, 50)
        self.toggle("Border", "border")
        self.toggle("Shadow", "shadow")
        self.toggle("Remove its green screen", "chroma")
        self._sync_pick()
        self.finish()
        if not self.s.get("path"):
            QTimer.singleShot(0, self._choose)
        else:
            self.s["on"] = True
            self._due.start()

    def _sync_pick(self):
        p = self.s.get("path") or ""
        self.pick.setText(os.path.basename(p) if p else t("Choose a video or picture"))

    def _choose(self):
        p, _ = QFileDialog.getOpenFileName(self, t("Picture in picture"), "",
                                           "Video or picture (*.mp4 *.mov *.mkv *.webm *.m4v *.avi *.png *.jpg *.jpeg *.webp)")
        if p:
            self.s["path"] = os.path.abspath(p)
            self.set("on", True)
        self._sync_pick()
