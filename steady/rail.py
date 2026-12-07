"""The left tool rail: the app's spine.

Every activity in Steady has one entry here, in the order you actually work: look at the clip, take the
shake out, pick the subject, grade it, frame it, write on it, then send it out. Clicking an entry opens
its section in the inspector and highlights it, so a beginner always knows where they are and what the
program can do - instead of hunting through a wall of panels."""
from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QVBoxLayout, QWidget

from .modes import shows
from . import theme as T
from .icons import icon

W = 76


class RailButton(QAbstractButton):
    def __init__(self, key, label, icon_name, pro=False):
        super().__init__()
        self.key, self.label, self.icon_name, self.pro = key, label, icon_name, pro
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(58)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._hover = False
        self._ha = 0.0                       # hover highlight, 0..1, eased
        self._ht = QTimer(self)
        self._ht.setInterval(16)
        self._ht.timeout.connect(self._hstep)

    def _hstep(self):
        target = 1.0 if self._hover else 0.0
        self._ha += (target - self._ha) * 0.3
        if abs(self._ha - target) < 0.02:
            self._ha = target
            self._ht.stop()
        self.update()

    def enterEvent(self, e):
        self._hover = True
        if T.motion():
            self._ht.start()
        else:
            self._ha = 1.0
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        if T.motion():
            self._ht.start()
        else:
            self._ha = 0.0
        self.update()

    def sizeHint(self):
        return QSize(W, 58)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, hov = self.isChecked(), self._hover and self.isEnabled()
        r = QRectF(8, 3, self.width() - 16, self.height() - 6)
        # the selected background is a pill the RAIL draws and glides; the button only draws hover
        if on and self.key == "media":                     # a switch, not a page: it draws its own background
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.OVER))
            p.drawRoundedRect(r, 9, 9)
        if not on and self._ha > 0.01 and self.isEnabled():
            c = QColor(T.OVER)
            c.setAlphaF(c.alphaF() * self._ha)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, 8, 8)
        col = T.GREEN if on else (T.TEXT if hov else T.MUTED)
        if not self.isEnabled():
            col = T.FAINT
        ic = icon(self.icon_name, col, 20)
        lift = -1.5 * self._ha if not on else 0.0          # the icon rises a touch under the pointer
        ic.paint(p, int(self.width() / 2 - 10), int(10 + lift), 20, 20)
        p.setPen(QColor(T.TEXT if on else col))
        p.setFont(T.mono(10, on, 0))
        from . import i18n
        lab = p.fontMetrics().elidedText(i18n.t(self.label), Qt.ElideRight, self.width() - 6)
        p.drawText(QRectF(0, 34, self.width(), 16), Qt.AlignCenter, lab)


class ToolRail(QWidget):
    """picked(key) when an entry is clicked; mediaToggled(on) for the media bin switch at the top."""
    picked = Signal(str)
    mediaToggled = Signal(bool)

    # key, label, icon, pro-only
    # The basics come first (under Media): Stabilize, Looks, Frame (Crop for a photo). Then AI, then the rest.
    # The AI page holds the tools that used to have their own entries (Vibe, Words, Pacing, Branch, As text,
    # Upscale), so the rail is one short column in both modes. (AI used to be first; it is no longer the first
    # thing people see.)
    # the 4th value is the workspace that first shows the entry (modes.shows): False = everyone, "pro", "max"
    ITEMS = [("stabilize", "Stabilize", "stab", False),
             ("colour", "Looks", "colour", False),
             ("frame", "Frame", "crop", False),
             ("ai", "AI", "sparkle", False),
             ("subject", "Subject", "target", "pro"),
             ("fx", "Effects", "zap", "pro"),
             ("text", "Text", "text", False),
             ("clip", "Clip", "film", False),
             ("business", "Business", "briefcase-business", "max")]
    GAP_AFTER = "frame"                      # a little space between the basics and the rest

    def __init__(self):
        super().__init__()
        self.setFixedWidth(W)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 10)
        v.setSpacing(2)
        self.buttons = {}
        self.media_btn = RailButton("media", "Media", "layout-grid")
        self.media_btn.setToolTip("Media bin: every file in the project, as pictures  (Ctrl+B)")
        self.media_btn.toggled.connect(self.mediaToggled.emit)
        v.addWidget(self.media_btn)
        sep = QWidget()
        sep.setFixedHeight(9)
        v.addWidget(sep)
        for key, label, ic, pro in self.ITEMS:
            b = RailButton(key, label, ic, pro)
            b.clicked.connect(lambda _c=False, k=key: self._pick(k))
            self.buttons[key] = b
            v.addWidget(b)
            if key == self.GAP_AFTER:
                v.addSpacing(8)
        v.addStretch()
        self._pill = None
        self._pill_to = None
        self._pt = QTimer(self)
        self._pt.setInterval(16)
        self._pt.timeout.connect(self._pstep)

    def _pick(self, key):
        self.select(key)
        self.picked.emit(key)

    FROM_AI = ("vibe", "output", "transcript", "pacing", "branch", "manifest")     # pages opened from the AI page

    def select(self, key):
        if key in self.FROM_AI:
            key = "ai"
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        self._glide_to(self.buttons.get(key))

    # ---- the gliding selection pill
    def _target(self, b):
        g = b.geometry()
        return QRectF(g.x() + 8, g.y() + 3, g.width() - 16, g.height() - 6)

    def _glide_to(self, b):
        if b is None or not b.isVisible():
            self._pill = None
            self.update()
            return
        to = self._target(b)
        if getattr(self, "_pill", None) is None or not T.motion() or not self.isVisible():
            self._pill, self._pill_to = to, b
            self.update()
            return
        self._pill_from, self._pill_to, self._pk = QRectF(self._pill), b, 0.0
        self._pt.start()

    def _pstep(self):
        self._pk = min(1.0, self._pk + 16 / 220)
        k = self._pk
        e = 1 - (1 - k) ** 3 if k < 1 else 1.0
        a, b = self._pill_from, self._target(self._pill_to)
        self._pill = QRectF(a.x(), a.y() + (b.y() - a.y()) * e, b.width(), a.height() + (b.height() - a.height()) * e)
        if k >= 1.0:
            self._pt.stop()
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_pill_to", None) is not None and not self._pt.isActive():
            QTimer.singleShot(0, lambda: self._glide_to(self._pill_to) if self._pill_to.isChecked() else None)

    PHOTO_KEYS = ("colour", "frame", "ai", "fx", "text", "business")
    PHOTO_LABEL = {"colour": "Looks", "frame": "Crop"}

    def set_mode(self, mode):
        """SIMPLE hides the advanced entries."""
        self._mode = mode
        for _k, b in self.buttons.items():
            b.setVisible(shows(b.pro, mode))
        if getattr(self, "_photo", False):
            self.set_photo(True)
        QTimer.singleShot(0, self._resnap)

    def set_photo(self, on):
        """A photo has no shake, no subject track and no takes - the rail says so."""
        self._photo = bool(on)
        for k, b in self.buttons.items():
            if on:
                b.setVisible(k in self.PHOTO_KEYS and (k != "business" or shows(b.pro, getattr(self, "_mode", "simple"))))
                b.label = self.PHOTO_LABEL.get(k, dict(self.ITEMS and [(i[0], i[1]) for i in self.ITEMS])[k])
            else:
                b.setVisible(shows(b.pro, getattr(self, "_mode", "simple")))
                b.label = dict([(i[0], i[1]) for i in self.ITEMS])[k]
            b.update()
        QTimer.singleShot(0, self._resnap)

    def _resnap(self):
        """Entries were shown/hidden: put the pill on the selected one without animating."""
        b = self._pill_to
        self._pill = self._target(b) if (b is not None and b.isVisible()) else None
        self.update()

    def set_enabled(self, on):
        for b in self.buttons.values():
            b.setEnabled(on)
        self.media_btn.setEnabled(on)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.PANEL))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        y = self.media_btn.geometry().bottom() + 5
        p.drawLine(18, y, self.width() - 18, y)
        sel = self._pill_to if (self._pill_to is not None and self._pill_to.isChecked() and self._pill_to.isVisible()) else None
        if sel is not None and not self._pt.isActive():
            self._pill = self._target(sel)              # entries moved (mode switch, media bin): follow them
        if sel is not None and self._pill is not None:
            r = self._pill
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.OVER))
            p.drawRoundedRect(r, 9, 9)
            p.setBrush(QColor(T.GREEN))
            p.drawRoundedRect(QRectF(0, r.top() + 14, 3, r.height() - 28), 1.5, 1.5)
