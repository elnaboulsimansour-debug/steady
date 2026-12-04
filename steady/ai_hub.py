"""The AI page: every AI tool in Steady on one page, the ones you will not find in other editors first.

Each tool is a card - what it does in a few words, and one click to do it. Tools that only Steady has carry a
small "Only in Steady" mark. A card that needs a one-time download says how big it is before anything downloads.
The same page lists the photo tools when a photo is open. Nothing here runs in the cloud."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from . import i18n
from . import theme as T
from .dots import DotHeading
from .icons import icon


class AICard(QPushButton):
    """One AI tool: an icon tile, a name, one line, a state on the right ("On", "178 MB once", ...)."""

    def __init__(self, key, icon_name, title, sub, unique=False):
        super().__init__()
        self.key, self.icon_name, self.title_, self.sub, self.unique = key, icon_name, title, sub, unique
        self.state = ""
        self.on = False
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(78)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(i18n.t(title))
        self._hv = 0.0

    def set_state(self, text, on=False):
        self.state, self.on = text, on
        self.update()

    def enterEvent(self, e):
        self._hv = 1.0
        self.update()

    def leaveEvent(self, e):
        self._hv = 0.0
        self.update()

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(360, 78)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rtl = i18n.is_rtl()
        hv = self._hv or (1.0 if self.hasFocus() else 0.0)
        edge = QColor(T.GREEN_DIM if self.on else (T.LINE2 if hv else T.LINE))
        p.setPen(QPen(edge, 1))
        p.setBrush(QColor(T.SEL if self.on else (T.OVER if hv else T.PANEL2)))
        p.drawRoundedRect(r, 10, 10)
        # icon tile
        tile = QRectF(r.right() - 14 - 40, r.top() + 19, 40, 40) if rtl else QRectF(r.left() + 14, r.top() + 19, 40, 40)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.GREEN if self.unique else T.PANEL))
        p.drawRoundedRect(tile, 10, 10)
        ic = icon(self.icon_name, T.ON if self.unique else T.TEXT, 20)
        p.drawPixmap(int(tile.center().x() - 10), int(tile.center().y() - 10), ic.pixmap(20, 20))
        # state on the far side
        p.setFont(T.ui_font(11, True))
        fm = p.fontMetrics()
        st = i18n.t(self.state) if self.state else ""
        sw = fm.horizontalAdvance(st) + (16 if st else 0)
        if st:
            sr = QRectF(r.left() + 12, r.top() + 28, sw, 22) if rtl else QRectF(r.right() - 12 - sw, r.top() + 28, sw, 22)
            p.setBrush(QColor(T.GREEN if self.on else T.PANEL))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(sr, 11, 11)
            p.setPen(QColor(T.ON if self.on else T.MUTED))
            p.drawText(sr, Qt.AlignCenter, st)
        # text: the name on one line, what it does on up to two
        x0 = (r.left() + 14 + sw + 6) if rtl else tile.right() + 12
        x1 = (tile.left() - 12) if rtl else (r.right() - 14 - sw - 6)
        al = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute
        p.setFont(T.ui_font(13, True))
        p.setPen(QColor(T.TEXT))
        tfm = p.fontMetrics()
        tr_ = QRectF(x0, r.top() + 12, x1 - x0, 20)
        p.drawText(tr_, al | Qt.AlignVCenter, tfm.elidedText(i18n.t(self.title_), Qt.ElideRight, int(tr_.width())))
        p.setFont(T.ui_font(11))
        p.setPen(QColor(T.MUTED))
        sr2 = QRectF(x0, r.top() + 34, x1 - x0, r.height() - 40)
        p.drawText(sr2, al | Qt.AlignTop | Qt.TextWordWrap, i18n.t(self.sub))


class AIPanel(QWidget):
    """picked(key) when a card is clicked. set_cards(list) builds the page; refresh() asks the app for states."""
    picked = Signal(str)
    bgChanged = Signal(dict)

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(6, 8, 10, 16)
        self.lay.setSpacing(8)
        self.head = DotHeading("AI tools", cell=3.0)
        self.lay.addWidget(self.head)
        self.lead = QLabel(i18n.t("Everything runs on this computer - nothing is uploaded."))
        self.lead.setObjectName("pageDesc")
        self.lead.setWordWrap(True)
        self.lay.addWidget(self.lead)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.lay.addLayout(self.body)
        self.lay.addStretch(1)
        sc.setWidget(inner)
        v.addWidget(sc)
        self.cards = {}
        self.bg_box = None
        self._kind = None

    def _section(self, text):
        lb = QLabel(i18n.t(text))
        lb.setObjectName("cap")
        lb.setContentsMargins(2, 10, 0, 0)
        return lb

    def set_cards(self, kind, groups):
        """groups: [(heading, [(key, icon, title, sub, unique), ...]), ...]"""
        if kind == self._kind:
            return
        self._kind = kind
        while self.body.count():
            it = self.body.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.hide()
                wd.setParent(None)
                wd.deleteLater()
        self.cards = {}
        self.bg_box = None
        for heading, items in groups:
            self.body.addWidget(self._section(heading))
            for key, ic, title, sub, unique in items:
                c = AICard(key, ic, title, sub, unique)
                c.clicked.connect(lambda _=False, k=key: self.picked.emit(k))
                self.cards[key] = c
                self.body.addWidget(c)
                if key == "bg_video":
                    self.bg_box = BackgroundBox()
                    self.bg_box.changed.connect(self.bgChanged.emit)
                    self.body.addWidget(self.bg_box)

    def reveal(self):
        self.head.reveal()

    def flash(self, key):
        """Point at one card (scrolled into view, lit for a moment)."""
        c = self.cards.get(key)
        if c is None:
            return
        sc = self.findChild(QScrollArea)
        if sc is not None:
            sc.ensureWidgetVisible(c, 0, 40)
        from PySide6.QtCore import QTimer
        c._hv = 1.0
        c.setFocus()
        c.update()
        QTimer.singleShot(1600, lambda: (setattr(c, "_hv", 0.0), c.update()))


class BackgroundBox(QWidget):
    """Under the Remove background card, once the clip's mattes exist: what goes behind the subject."""
    changed = Signal(dict)
    SWATCHES = ("#00b140", "#0047bb", "#000000", "#ffffff")

    def __init__(self):
        super().__init__()
        from .widgets import Segmented, TickSlider
        self.setObjectName("bgBox")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 4, 4, 8)
        v.setSpacing(8)
        self.mode = Segmented([i18n.t("Blur"), i18n.t("Colour"), i18n.t("Darken"), i18n.t("Picture"), i18n.t("Off")], 0)
        self.mode.changed.connect(lambda _i: self._emit())
        v.addWidget(self.mode)
        self.amount = TickSlider(0, 100, 70, ticks=20, major=5, height=28)
        self.amount.valueChanged.connect(lambda _v: self._emit())
        v.addWidget(self.amount)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.sw = []
        for c in self.SWATCHES:
            b = QPushButton()
            b.setFixedSize(26, 26)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: {c}; border: 1px solid {T.LINE2}; border-radius: 13px; }}"
                            f"QPushButton:checked {{ border: 2px solid {T.GREEN}; }}")
            b.clicked.connect(lambda _=False, cc=c: self._pick_colour(cc))
            row.addWidget(b)
            self.sw.append((c, b))
        self.b_pic = QPushButton(i18n.t("Choose a picture"))
        self.b_pic.setObjectName("chip")
        self.b_pic.clicked.connect(self._pick_picture)
        row.addStretch(1)
        row.addWidget(self.b_pic)
        v.addLayout(row)
        self.note = QLabel("")
        self.note.setObjectName("faint")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        self.colour, self.image = "#00b140", ""
        self._loading = False
        self.hide()

    def set_value(self, d):
        self._loading = True
        d = d or {}
        modes = ["blur", "colour", "dim", "image", "off"]
        self.mode.setIndex(modes.index(d.get("mode", "off")) if d.get("mode", "off") in modes else 4)
        self.amount.setValue(int(d.get("amount", 70)), emit=False)
        self.colour, self.image = d.get("colour", "#00b140"), d.get("image", "")
        for c, b in self.sw:
            b.setChecked(c == self.colour)
        self._sync()
        self._loading = False

    def value(self):
        modes = ["blur", "colour", "dim", "image", "off"]
        return dict(mode=modes[self.mode.index()], amount=self.amount.value(), colour=self.colour, image=self.image)

    def _sync(self):
        m = self.value()["mode"]
        self.amount.setVisible(m in ("blur", "dim"))
        for _c, b in self.sw:
            b.setVisible(m == "colour")
        self.b_pic.setVisible(m == "image")
        self.note.setText({"blur": i18n.t("How strongly the background is blurred."),
                           "colour": i18n.t("Green or blue makes a clean key for another editor."),
                           "dim": i18n.t("The background fades to dark grey; the subject stays in full colour."),
                           "image": (self.image and i18n.t("Behind the subject:") + " " + __import__("os").path.basename(self.image))
                           or i18n.t("Pick a photo to put behind the subject."),
                           "off": i18n.t("The original background. The cut-out is kept, so switching back is instant.")}[m])

    def _pick_colour(self, c):
        self.colour = c
        for cc, b in self.sw:
            b.setChecked(cc == c)
        self._emit()

    def _pick_picture(self):
        p, _ = QFileDialog.getOpenFileName(self, i18n.t("Choose a picture"), "",
                                           f"{i18n.t('Photos')} (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff)")
        if p:
            self.image = p
            self._emit()

    def _emit(self):
        self._sync()
        if not self._loading:
            self.changed.emit(self.value())
