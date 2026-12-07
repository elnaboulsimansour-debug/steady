"""Templates: Steady's ready-made looks for a kind of video (colour, motion, transitions, titles, music), in every
workspace, plus your own saved ones in Max. Pick one and only the footage is yours to add."""
import json
import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import business as B
from . import i18n
from . import theme as T
from .dots import DotHeading

t = i18n.t
BUILTIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "templates")


def builtin_templates():
    """[(name, blurb, path, music key)] in a fixed order (the file names sort them)."""
    out = []
    order = ["vlog", "hook", "product", "podcast", "travel", "food", "event", "fitness", "tutorial", "realestate",
             "memories", "retro", "news", "gaming", "ramadan", "quote"]
    if not os.path.isdir(BUILTIN):
        return out
    files = sorted(os.listdir(BUILTIN), key=lambda f: order.index(f[:-5]) if f[:-5] in order else 99)
    for f in files:
        if f.endswith(".json"):
            try:
                d = json.load(open(os.path.join(BUILTIN, f), encoding="utf-8"))
                out.append((d["name"], d.get("blurb", ""), os.path.join(BUILTIN, f), (d.get("extras") or {}).get("music", "")))
            except (OSError, ValueError, KeyError):
                continue
    return out


class Card(QAbstractButton):
    """A template card: its name in the LED dots' green, what it is for, and the music it brings."""

    def __init__(self, name, blurb, extra):
        super().__init__()
        self.name, self.blurb, self.extra = name, blurb, extra
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(104)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(t(name))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(T.GREEN if on else (T.LINE2 if self.underMouse() else T.LINE)), 1.6 if on else 1))
        p.setBrush(QColor(T.SEL if on else T.PANEL))
        p.drawRoundedRect(r, 11, 11)
        al = (Qt.AlignRight if i18n.is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter | Qt.AlignAbsolute
        x, w = r.left() + 14, r.width() - 28
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(13, True))
        p.drawText(QRectF(x, r.top() + 10, w, 20), al, p.fontMetrics().elidedText(t(self.name), Qt.ElideRight, int(w)))
        p.setPen(QColor(T.MUTED))
        p.setFont(T.ui_font(11.5))
        p.drawText(QRectF(x, r.top() + 31, w, 34), al | Qt.TextWordWrap, t(self.blurb))
        if self.extra:
            p.setPen(QColor(T.GREEN if on else T.FAINT))
            p.setFont(T.mono(10, True, 0))
            p.drawText(QRectF(x, r.bottom() - 20, w, 14), al, self.extra)


class TemplatesSheet(QDialog):
    picked = Signal(str)

    def __init__(self, w):
        super().__init__(w)
        from .widgets import pop_in
        pop_in(self)
        self.w = w
        self.setWindowTitle(t("Templates"))
        self.setObjectName("root")
        self.setModal(True)
        self.resize(820, 640)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 20)
        v.setSpacing(10)
        v.addWidget(DotHeading("Templates", cell=3.2))
        sub = QLabel(t("A whole look in one click: colour, motion, titles and music. Change anything afterwards; one Undo takes it back."))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        host = QWidget()
        g = QGridLayout(host)
        g.setSpacing(10)
        g.setContentsMargins(0, 0, 6, 0)
        from . import music as MU
        self.cards, self.paths = [], []
        items = [(n, b, p, (t("Music") + ": " + t(MU.name_of(MU.builtin(m)))) if m else "") for n, b, p, m in builtin_templates()]
        if w.is_max():
            items += [(n, t("Your template") + "  ·  " + s, p, "MAX") for n, p, s in B.list_templates()]
        for k, (name, blurb, path, extra) in enumerate(items):
            c = Card(name, blurb, extra)
            c.clicked.connect(lambda _=False, i=k: self._pick(i))
            g.addWidget(c, k // 3, k % 3)
            self.cards.append(c)
            self.paths.append(path)
        sc.setWidget(host)
        v.addWidget(sc, 1)
        nav = QHBoxLayout()
        self.note = QLabel(t("With a video open it applies to that video; otherwise you choose your clips first."))
        self.note.setObjectName("faint")
        self.note.setWordWrap(True)
        nav.addWidget(self.note, 1)
        cancel = QPushButton(t("Cancel"))
        cancel.clicked.connect(self.reject)
        self.go = QPushButton(t("Use this template"))
        self.go.setObjectName("primary")
        self.go.setEnabled(False)
        self.go.clicked.connect(self._go)
        nav.addWidget(cancel)
        nav.addWidget(self.go)
        v.addLayout(nav)
        self.sel = None

    def _pick(self, i):
        self.sel = i
        for k, c in enumerate(self.cards):
            c.setChecked(k == i)
        self.go.setEnabled(True)

    def _go(self):
        if self.sel is None:
            return
        self.accept()
        self.w.use_template(self.paths[self.sel])
