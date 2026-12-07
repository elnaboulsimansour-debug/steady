"""The Text inspector: every typographic control for a title, organised the way designers think.

  words      - a multi-line box (Enter makes a new line)
  styles     - a gallery of one-click styles rendered with the real title engine, plus the user's own saved styles
  tabs       - Text (typeface, weight, size, case, alignment, spacing) | Colour (fill, gradient, outline, shadow,
               glow, background) | Layout (position, rotation, 3D, follow an object) | Motion (animation, timing)

Every control writes straight into the TextItem and emits `changed`; the preview redraws at once."""
import json

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QColorDialog, QComboBox, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

from . import i18n
from . import theme as T
from .icons import icon
from .widgets import FitButton, Segmented, TickSlider, Toggle, hairline, section


def _cap(text, info=None, right=None):
    return section(text, info, right)


def _row(label, widget, info=None):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    lb = QLabel(label)
    lb.setObjectName("rowLabel")
    h.addWidget(lb)
    h.addStretch()
    h.addWidget(widget)
    return w


def _val():
    lb = QLabel()
    lb.setObjectName("value")
    return lb


class ColorRow(QWidget):
    """A row of colour dots, plus one that opens the full colour picker. Emits the colour as #rrggbb."""
    changed = Signal(str)
    COLORS = ["#ffffff", "#0b0b0b", "#3df07a", "#ffd23f", "#ff8a3d", "#ff4d4d", "#ff5fd2", "#8b7bff", "#4d9dff",
              "#4dd8ff", "#9aa1a8", "#f3e7d3"]

    def __init__(self, allow_none=False):
        super().__init__()
        self.allow_none = allow_none
        self.color = "#ffffff"
        self.setFixedHeight(26)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self._hover = -2

    def set(self, c):
        self.color = c or ""
        self.update()

    def _cells(self):
        n = len(self.COLORS) + 1 + (1 if self.allow_none else 0)
        d = min(22.0, (self.width() - 2) / n - 4)
        return n, d, d + 4

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n, d, step = self._cells()
        cols = ([""] if self.allow_none else []) + self.COLORS + ["+"]
        for i, c in enumerate(cols):
            r = QRectF(1 + i * step, (self.height() - d) / 2, d, d)
            sel = (c == (self.color or "")) or (c == "+" and self.color and self.color.lower() not in self.COLORS and
                                                self.color != "")
            if c == "":
                p.setPen(QPen(QColor(T.LINE2), 1.2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(r.adjusted(2, 2, -2, -2))
                p.drawLine(r.adjusted(5, 5, -5, -5).bottomLeft(), r.adjusted(5, 5, -5, -5).topRight())
            elif c == "+":
                p.setPen(QPen(QColor(T.MUTED), 1.2))
                cc = QColor(self.color) if sel else QColor(T.PANEL2)
                p.setBrush(cc)
                p.drawEllipse(r.adjusted(2, 2, -2, -2))
                if not sel:
                    p.drawLine(r.center().x() - 4, r.center().y(), r.center().x() + 4, r.center().y())
                    p.drawLine(r.center().x(), r.center().y() - 4, r.center().x(), r.center().y() + 4)
            else:
                p.setPen(QPen(QColor(T.LINE2), 1))
                p.setBrush(QColor(c))
                p.drawEllipse(r.adjusted(2, 2, -2, -2))
            if sel or i == self._hover:
                p.setPen(QPen(QColor(T.TEXT if sel else T.MUTED), 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(r.adjusted(-0.5, -0.5, 0.5, 0.5))

    def _at(self, x):
        n, d, step = self._cells()
        i = int((x - 1) // step)
        return i if 0 <= i < n else -2

    def mouseMoveEvent(self, e):
        self._hover = self._at(e.position().x())
        self.update()

    def leaveEvent(self, e):
        self._hover = -2
        self.update()

    def mousePressEvent(self, e):
        i = self._at(e.position().x())
        if i < 0:
            return
        cols = ([""] if self.allow_none else []) + self.COLORS + ["+"]
        c = cols[i]
        if c == "+":
            start = QColor(self.color) if self.color and self.color != "transparent" else QColor("#ffffff")
            got = QColorDialog.getColor(start, self, i18n.t("Colour"))
            if not got.isValid():
                return
            c = got.name()
        self.color = c
        self.update()
        self.changed.emit(c)


class StyleGallery(QWidget):
    """One-click styles: the built-in ones and the user's saved styles (right-click a saved one to remove it)."""
    picked = Signal(dict, str)
    removed = Signal(int)

    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        self.user = []
        self.current = ""
        self._buttons = []
        self.expanded = False
        self.rebuild()

    def set_expanded(self, on):
        self.expanded = bool(on)
        for n, b in enumerate(self._buttons):
            b.setVisible(self.expanded or n < 2 * max(3, getattr(self, "_cols", 3)) or getattr(b, "_user", False)
                         or getattr(b, "_key", "") == self.current)

    def rebuild(self, user=None):
        from .titles import PRESETS, preset_thumb
        if user is not None:
            self.user = user
        for b in self._buttons:
            b.setParent(None)
            b.deleteLater()
        self._buttons = []
        items = [(k, i18n.t(lbl), d, -1) for k, lbl, d in PRESETS]
        items += [("user:%d" % i, u.get("name", "Style"), u.get("style", {}), i) for i, u in enumerate(self.user)]
        for n, (key, label, d, ui) in enumerate(items):
            b = QToolButton()
            b.setObjectName("styleTile")
            b.setCheckable(True)
            b.setChecked(key == self.current)
            b.setToolTip(label)
            img = preset_thumb(d, label, 112, 58)
            b.setIcon(QIcon(QPixmap.fromImage(img)))
            b.setIconSize(QSize(112, 58))
            b.setFixedSize(118, 64)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, d=d, key=key: self._pick(d, key))
            if ui >= 0:
                b.setContextMenuPolicy(Qt.CustomContextMenu)
                b.customContextMenuRequested.connect(lambda pos, ui=ui, b=b: self._menu(ui, b, pos))
            b._user, b._key = ui >= 0, key
            self._buttons.append(b)
        self._cols = 0
        self._place()
        self.set_expanded(self.expanded)

    TILE = 118

    def _fit_cols(self):
        return max(2, min(4, (max(self.width(), 2 * self.TILE) + 6) // (self.TILE + 6)))

    def _place(self):
        cols = self._fit_cols()
        if cols == self._cols:
            return
        self._cols = cols
        for b in self._buttons:
            self.grid.removeWidget(b)
        for n, b in enumerate(self._buttons):
            self.grid.addWidget(b, n // cols, n % cols)
        for c in range(4):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        if self._buttons:
            self.set_expanded(self.expanded)

    def minimumSizeHint(self):
        return QSize(2 * self.TILE + 6, super().minimumSizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place()


    def _pick(self, d, key):
        self.current = key
        for b in self._buttons:
            b.setChecked(False)
        self.picked.emit(dict(d), key)

    def mark(self, key):
        self.current = key or ""

    def _menu(self, ui, b, pos):
        m = QMenu(self)
        act = m.addAction(i18n.t("Remove this style"))
        if m.exec(b.mapToGlobal(pos)) == act:
            self.removed.emit(ui)


WEIGHTS = [300, 400, 500, 700, 900]
WEIGHT_LABELS = ["Light", "Regular", "Medium", "Bold", "Black"]


def _weight_name(x):
    """Weight names have their own keys: "Light" alone means light as in brightness elsewhere in the app."""
    key = x + " (font weight)"
    v = i18n.t(key)
    return x if v == key else v
CASES = ["none", "upper", "lower", "title"]
ALIGNS = ["left", "center", "right"]
BACKS = ["plain", "box", "bar", "underline"]


class TextPanel(QWidget):
    """Typography + motion controls: appears when a text chip is selected."""
    changed = Signal()
    pinRequest = Signal()
    applyAll = Signal()                 # give every title in the project this title's look
    captionStyle = Signal(str, str)     # animated captions: (style, colour) for every caption

    def __init__(self, info):
        super().__init__()
        from .titles import ANIM_LABELS, ANIMS
        from .fontpicker import FontPicker
        from . import text3d
        from .inspector import PosGrid
        self.ANIMS = ANIMS
        self.it = None
        self.store = None
        self._loading = False

        # ---------------------------------------------------------------- words + styles
        self.edit = QPlainTextEdit()
        self.edit.setObjectName("titleEdit")
        self.edit.setPlaceholderText(i18n.t("Type your title. Enter starts a new line."))
        self.edit.setFixedHeight(74)
        self.edit.setTabChangesFocus(True)
        self.gallery = StyleGallery()
        self.b_save = FitButton(i18n.t("Save style"),
                                i18n.t("Keep this look as one of your styles, for any title in any project."))
        self.b_save.setObjectName("chip")
        self.b_save.setIcon(icon("bookmark", T.TEXT, 14))

        # ---------------------------------------------------------------- Text tab
        self.fam = FontPicker()
        self._hover_restore = None
        self.weight = Segmented([_weight_name(x) for x in WEIGHT_LABELS])
        self.weight.raw = True
        self.size = TickSlider(2, 30, 7, ticks=28, major=4, height=30)
        self.sv = _val()
        self.italic = Toggle(False)
        self.case = Segmented(["Aa", "AA", "aa", "Ab"])
        self.align = Segmented([i18n.t("Left"), i18n.t("Centre"), i18n.t("Right")], index=1)
        self.track = TickSlider(-10, 60, 2, ticks=35, major=5, height=30)
        self.tv = _val()
        self.lineh = TickSlider(70, 200, 112, ticks=26, major=5, height=30)
        self.lv = _val()
        tab_text = self._page([
            _cap("Typeface", "Click to see every font writing your text. Hover a font to preview it on the video; "
                             "click to keep it. Fonts that have the letters of your language come first."), self.fam,
            _cap("Weight"), self.weight,
            _cap("Size", None, self.sv), self.size,
            _row(i18n.t("Italic"), self.italic),
            _cap("Case"), self.case,
            _cap("Alignment"), self.align,
            _cap("Letter spacing", None, self.tv), self.track,
            _cap("Line height", None, self.lv), self.lineh,
        ])

        # ---------------------------------------------------------------- Colour tab
        self.col = ColorRow()
        self.grad = Toggle(False)
        self.col2 = ColorRow()
        self.gangle = Segmented(["→", "↘", "↓", "↗"])
        self.opac = TickSlider(5, 100, 100, ticks=19, major=5, height=30)
        self.ov = _val()
        self.stroke = TickSlider(0, 20, 0, ticks=20, major=5, height=30)
        self.stv_ = _val()
        self.stroke_col = ColorRow()
        self.shadow = Toggle(True)
        self.sh_soft = TickSlider(0, 100, 25, ticks=20, major=5, height=30)
        self.sh_dist = TickSlider(0, 20, 4, ticks=20, major=5, height=30)
        self.sh_op = TickSlider(0, 100, 55, ticks=20, major=5, height=30)
        self.sh_col = ColorRow()
        self.glow = TickSlider(0, 100, 0, ticks=20, major=5, height=30)
        self.gv = _val()
        self.back = Segmented([i18n.t("None"), i18n.t("Box"), i18n.t("Bar"), i18n.t("Underline")])
        self.back_col = ColorRow(allow_none=True)
        self.back_op = TickSlider(0, 100, 62, ticks=20, major=5, height=30)
        self.back_pad = TickSlider(0, 100, 35, ticks=20, major=5, height=30)
        self.back_rad = TickSlider(0, 50, 18, ticks=10, major=5, height=30)
        self.grad_box = self._group([_cap("Second colour"), self.col2, _cap("Direction"), self.gangle])
        self.shadow_box = self._group([_cap("Softness"), self.sh_soft, _cap("Distance"), self.sh_dist,
                                       _cap("Strength"), self.sh_op, _cap("Shadow colour"), self.sh_col])
        self.back_box = self._group([_cap("Colour"), self.back_col, _cap("Opacity"), self.back_op,
                                     _cap("Padding"), self.back_pad, _cap("Roundness"), self.back_rad])
        tab_col = self._page([
            _cap("Fill"), self.col, _row(i18n.t("Gradient"), self.grad), self.grad_box,
            _cap("Opacity", None, self.ov), self.opac, hairline(),
            _cap("Outline", "A line around every letter. 0 = no outline.", self.stv_), self.stroke, self.stroke_col,
            hairline(),
            _row(i18n.t("Shadow"), self.shadow), self.shadow_box, hairline(),
            _cap("Glow", "A soft light around the letters in their own colour - neon signs, night titles.", self.gv),
            self.glow, hairline(),
            _cap("Background", "A box, a solid bar or an underline behind the words."), self.back, self.back_box,
        ])

        # ---------------------------------------------------------------- Layout tab
        self.pos = PosGrid()
        self.rot = TickSlider(-180, 180, 0, ticks=36, major=9, height=30)
        self.rv = _val()
        self.b_rot0 = QPushButton(i18n.t("Straighten"))
        self.b_rot0.setObjectName("ghost")
        self.depth = TickSlider(0, 100, 0, ticks=20, major=5, height=30)
        self.dpv = _val()
        self.look3d = QComboBox()
        self.look3d.addItems([i18n.t(x) for x in text3d.LOOK_LABELS])
        self.angle3d = Segmented(["↘", "↓", "↙", "→", "↗"])
        self.LOOKS3D, self.ANGLES = text3d.LOOKS, [45, 90, 135, 0, -45]
        self.b_pin = QPushButton(i18n.t("Pin to moving object"))
        self.b_pin.setObjectName("primary")
        self.b_pin.clicked.connect(self.pinRequest.emit)
        self.b_unpin = QPushButton(i18n.t("Unpin"))
        self.b_unpin.clicked.connect(self._unpin)
        self.pin_follow = Toggle(True)
        self.pin_follow.toggled.connect(self._pin_follow)
        self.pin_stat = QLabel("")
        self.pin_stat.setObjectName("muted")
        self.pin_stat.setWordWrap(True)
        pinrow = QWidget()
        pr = QHBoxLayout(pinrow)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(6)
        pr.addWidget(self.b_pin, 1)
        pr.addWidget(self.b_unpin)
        hint = QLabel(i18n.t("Drag the title on the video to move it. Drag a corner to resize it, the round handle to "
                             "turn it. Arrow keys nudge it; Shift moves it further."))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        rotrow = QWidget()
        rr = QHBoxLayout(rotrow)
        rr.setContentsMargins(0, 0, 0, 0)
        rr.addWidget(self.rot, 1)
        rr.addWidget(self.b_rot0)
        tab_lay = self._page([
            hint, _cap("Position", info.get("pos")), self.pos,
            _cap("Rotation", None, self.rv), rotrow, hairline(),
            _cap("3D depth", "Extruded letters with lit faces, bevelled edges and a real soft shadow. 0 = flat.", self.dpv),
            self.depth, _cap("3D finish"), self.look3d, _cap("Depth direction"), self.angle3d, hairline(),
            _cap("Follow an object", "Place the title on something that moves - a car, a face, a sign - at any moment, "
                                     "then pin it: Steady tracks that spot for as long as the title is on screen and "
                                     "the title moves with it."), pinrow,
            _row(i18n.t("Follow size and turn"), self.pin_follow), self.pin_stat,
        ])

        # ---------------------------------------------------------------- Motion tab
        self.anim = QComboBox()
        self.anim.addItems([i18n.t(x) for x in ANIM_LABELS])
        self.anim.setCurrentIndex(1)
        self.start = TickSlider(0, 600, 0, ticks=30, major=5, height=30)
        self.dur = TickSlider(5, 150, 25, ticks=29, major=5, height=30)
        self.stv, self.dv = _val(), _val()
        from .captions_fx import LABELS as _KL
        self.kstyle = QComboBox()
        self.kstyle.addItems([i18n.t(x) for x in _KL])
        self.kcol = QPushButton(i18n.t("Word colour"))
        self.kcol.clicked.connect(self._kcolour)
        krow = QWidget()
        kl = QHBoxLayout(krow)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.addWidget(self.kstyle, 1)
        kl.addWidget(self.kcol)
        self.kcap = _cap("Caption words", "How the word being spoken shows. Applies to every caption in the video.")
        self.kbox = krow
        self.kstyle.currentIndexChanged.connect(self._kstyle)
        tab_mot = self._page([
            self.kcap, self.kbox,
            _cap("Animation", info.get("anim")), self.anim,
            _cap("Starts at", None, self.stv), self.start, _cap("Lasts", None, self.dv), self.dur,
        ])

        self.tabs = Segmented([i18n.t("Text"), i18n.t("Colour"), i18n.t("Layout"), i18n.t("Motion")])
        self.stack = QStackedWidget()
        for w in (tab_text, tab_col, tab_lay, tab_mot):
            self.stack.addWidget(w)
        self.tabs.changed.connect(self._tab)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        head = QWidget()
        hh = QHBoxLayout(head)
        hh.setContentsMargins(0, 0, 0, 0)
        hh.setSpacing(6)
        hh.addWidget(section("Styles"), 1)
        self.b_more = FitButton(i18n.t("All styles"))
        self.b_more.setObjectName("ghost")
        self.b_more.setCheckable(True)
        self.b_more.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.b_more.toggled.connect(self._more)
        hh.addWidget(self.b_more)
        self.b_all = FitButton(i18n.t("Use on all titles"),
                               i18n.t("Give every title in this project the same look (their words, timing and "
                                      "place stay)."))
        self.b_all.setObjectName("chip")
        self.b_all.setIcon(icon("copy", T.TEXT, 14))
        self.b_all.clicked.connect(self.applyAll.emit)
        acts = QWidget()                            # what you do with a look sits under the looks, half and half
        ah = QHBoxLayout(acts)
        ah.setContentsMargins(0, 0, 0, 0)
        ah.setSpacing(6)
        ah.addWidget(self.b_save, 1)
        ah.addWidget(self.b_all, 1)
        for w in (_cap("Text", info.get("text")), self.edit, head, self.gallery, acts, hairline(), self.tabs,
                  self.stack):
            v.addWidget(w)
        v.addStretch()

        # ---------------------------------------------------------------- wiring
        self.edit.textChanged.connect(self._edit)
        self.fam.picked.connect(self._picked_font)
        self.fam.hovered.connect(self._hover_font)
        self.gallery.picked.connect(self._apply_style)
        self.gallery.removed.connect(self._remove_style)
        self.b_save.clicked.connect(self._save_style)
        self.b_rot0.clicked.connect(lambda: self.rot.setValue(0))
        for w in (self.size, self.track, self.lineh, self.opac, self.stroke, self.sh_soft, self.sh_dist, self.sh_op,
                  self.glow, self.back_op, self.back_pad, self.back_rad, self.rot, self.depth, self.start, self.dur):
            w.valueChanged.connect(self._edit)
        for w in (self.weight, self.case, self.align, self.gangle, self.back, self.angle3d):
            w.changed.connect(self._edit)
        for w in (self.italic, self.grad, self.shadow):
            w.toggled.connect(self._edit)
        for w in (self.col, self.col2, self.stroke_col, self.sh_col, self.back_col):
            w.changed.connect(self._edit)
        self.look3d.currentIndexChanged.connect(self._edit)
        self.anim.currentIndexChanged.connect(self._edit)
        self.pos.changed.connect(self._pos)

    # ------------------------------------------------------------------ helpers
    def _page(self, widgets):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(9)
        for x in widgets:
            v.addWidget(x)
        v.addStretch()
        return w

    def _group(self, widgets):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 0, 0, 0)
        v.setSpacing(7)
        for x in widgets:
            v.addWidget(x)
        return w

    def _more(self, on):
        self.gallery.set_expanded(on)
        self.b_more.setFullText(i18n.t("Fewer styles") if on else i18n.t("All styles"))

    def _tab(self, i):
        from .widgets import fade_in
        self.stack.setCurrentIndex(i)
        fade_in(self.stack.currentWidget(), 160)

    def set_store(self, store):
        self.store = store
        self.gallery.rebuild(self._user_styles())

    def _user_styles(self):
        if self.store is None:
            return []
        try:
            v = json.loads(self.store.get("text_presets") or "[]")
            return v if isinstance(v, list) else []
        except Exception:                                  # noqa
            return []

    def _save_user(self, lst):
        if self.store is not None:
            self.store.set("text_presets", json.dumps(lst))
        self.gallery.rebuild(lst)

    # ------------------------------------------------------------------ load / write
    def load(self, it):
        from .titles import sv
        from .inspector import PosGrid  # noqa: F401
        self._loading = True
        self.it = None
        if self.edit.toPlainText() != it.text:
            self.edit.setPlainText(it.text)
        from .captions_fx import STYLES as _KS
        cap = bool(getattr(it, "words", None))                      # only captions with word timings
        for w_ in (self.kcap, self.kbox):
            w_.setVisible(cap)
        self.kstyle.setCurrentIndex(_KS.index(it.kstyle) if getattr(it, "kstyle", "") in _KS else 0)
        self.fam.set_family(it.family, it.text)
        w = int(sv(it, "weight") or (700 if it.bold else 400))
        self.weight.setIndex(min(range(len(WEIGHTS)), key=lambda i: abs(WEIGHTS[i] - w)), emit=False)
        self.size.setValue(int(round(it.size * 100)), emit=False)
        self.italic.setChecked(bool(sv(it, "italic")))
        self.case.setIndex(CASES.index(sv(it, "caps")) if sv(it, "caps") in CASES else 0, emit=False)
        self.align.setIndex(ALIGNS.index(sv(it, "align")) if sv(it, "align") in ALIGNS else 1, emit=False)
        self.track.setValue(int(round(float(sv(it, "tracking")) * 100)), emit=False)
        self.lineh.setValue(int(round(float(sv(it, "line_h")) * 100)), emit=False)
        self.col.set(it.color)
        self.grad.setChecked(bool(sv(it, "color2")))
        self.col2.set(sv(it, "color2") or "#ffd23f")
        ga = int(sv(it, "grad_angle"))
        self.gangle.setIndex({0: 0, 45: 1, 90: 2, -45: 3}.get(ga, 2), emit=False)
        self.opac.setValue(int(round(float(sv(it, "opacity")) * 100)), emit=False)
        self.stroke.setValue(int(round(float(sv(it, "stroke")) * 200)), emit=False)
        self.stroke_col.set(sv(it, "stroke_color"))
        self.shadow.setChecked(bool(it.shadow))
        self.sh_soft.setValue(int(round(float(sv(it, "shadow_blur")) * 100)), emit=False)
        self.sh_dist.setValue(int(round(float(sv(it, "shadow_dist")) * 100)), emit=False)
        self.sh_op.setValue(int(round(float(sv(it, "shadow_op")) * 100)), emit=False)
        self.sh_col.set(sv(it, "shadow_color"))
        self.glow.setValue(int(round(float(sv(it, "glow")) * 100)), emit=False)
        st = getattr(it, "style", "plain")
        self.back.setIndex(BACKS.index(st) if st in BACKS else 0, emit=False)
        self.back_col.set(sv(it, "box_color"))
        self.back_op.setValue(int(round(float(sv(it, "box_op")) * 100)), emit=False)
        self.back_pad.setValue(int(round(float(sv(it, "box_pad")) * 100)), emit=False)
        self.back_rad.setValue(int(round(float(sv(it, "box_radius")) * 100)), emit=False)
        self.rot.setValue(int(round(float(sv(it, "rot")))), emit=False)
        self.depth.setValue(int(getattr(it, "depth", 0) or 0), emit=False)
        lk = getattr(it, "look3d", "block")
        self.look3d.setCurrentIndex(self.LOOKS3D.index(lk) if lk in self.LOOKS3D else 0)
        ang = getattr(it, "angle3d", 45)
        self.angle3d.setIndex(self.ANGLES.index(ang) if ang in self.ANGLES else 0, emit=False)
        self.pos.set(it.x, it.y)
        self.anim.setCurrentIndex(self.ANIMS.index(it.anim) if it.anim in self.ANIMS else 1)
        self.start.setValue(int(it.start * 10), emit=False)
        self.dur.setValue(int(it.dur * 10), emit=False)
        self.gallery.mark(getattr(it, "preset", ""))
        self.it = it
        self._loading = False
        self._labels()
        self._visibility()
        self._pin_ui()

    def refresh_geometry(self):
        """The title was moved, resized or turned on the video: show the new values without touching the rest."""
        if self.it is None:
            return
        self._loading = True
        self.size.setValue(int(round(self.it.size * 100)), emit=False)
        self.rot.setValue(int(round(float(getattr(self.it, "rot", 0.0) or 0.0))), emit=False)
        self.pos.set(self.it.x, self.it.y)
        self._loading = False
        self._labels()

    def _labels(self):
        self.sv.setText(f"{self.size.value()} %")
        self.tv.setText(f"{self.track.value()}")
        self.lv.setText(f"{self.lineh.value() / 100:.2f}")
        self.ov.setText(f"{self.opac.value()} %")
        self.stv_.setText(i18n.t("Off") if self.stroke.value() == 0 else f"{self.stroke.value()}")
        self.gv.setText(i18n.t("Off") if self.glow.value() == 0 else f"{self.glow.value()}")
        self.rv.setText(f"{self.rot.value()}°")
        self.stv.setText(f"{self.start.value() / 10:.1f} s")
        self.dv.setText(f"{self.dur.value() / 10:.1f} s")
        self.dpv.setText(i18n.t("Flat") if self.depth.value() == 0 else f"{self.depth.value()}")

    def _visibility(self):
        self.grad_box.setVisible(self.grad.isChecked())
        self.shadow_box.setVisible(self.shadow.isChecked())
        self.back_box.setVisible(self.back.index() != 0)
        self.stroke_col.setVisible(self.stroke.value() > 0)

    def _edit(self, *_):
        self._labels()
        self._visibility()
        if self.it is None or self._loading:
            return
        i = self.it
        new_text = self.edit.toPlainText()
        if new_text != i.text and getattr(i, "words", None):       # a corrected caption: find its words again
            from .captions_fx import attach_words
            i.words = attach_words(new_text, [(w[0], i.start + w[1], i.start + w[2]) for w in i.words], i.start)
        i.text = new_text
        i.family = self.fam.family
        self.fam.sample = i.text.split("\n")[0]
        i.weight = WEIGHTS[self.weight.index()]
        i.bold = i.weight >= 600
        i.size = self.size.value() / 100
        i.italic = self.italic.isChecked()
        i.caps = CASES[self.case.index()]
        i.align = ALIGNS[self.align.index()]
        i.tracking = self.track.value() / 100
        i.line_h = self.lineh.value() / 100
        i.color = self.col.color or i.color
        i.color2 = (self.col2.color or "#ffd23f") if self.grad.isChecked() else ""
        i.grad_angle = [0, 45, 90, -45][self.gangle.index()]
        i.opacity = self.opac.value() / 100
        i.stroke = self.stroke.value() / 200
        i.stroke_color = self.stroke_col.color or "#000000"
        i.shadow = self.shadow.isChecked()
        i.shadow_blur = self.sh_soft.value() / 100
        i.shadow_dist = self.sh_dist.value() / 100
        i.shadow_op = self.sh_op.value() / 100
        i.shadow_color = self.sh_col.color or "#000000"
        i.glow = self.glow.value() / 100
        i.style = BACKS[self.back.index()]
        i.box_color = self.back_col.color
        i.box_op = self.back_op.value() / 100
        i.box_pad = self.back_pad.value() / 100
        i.box_radius = self.back_rad.value() / 100
        i.rot = float(self.rot.value())
        i.depth = self.depth.value()
        i.look3d = self.LOOKS3D[self.look3d.currentIndex()]
        i.angle3d = self.ANGLES[self.angle3d.index()]
        i.anim = self.ANIMS[self.anim.currentIndex()]
        i.start, i.dur = self.start.value() / 10, self.dur.value() / 10
        self.changed.emit()

    def _kstyle(self, *_):
        from .captions_fx import STYLES
        if self.it is None or self._loading:
            return
        self.captionStyle.emit(STYLES[self.kstyle.currentIndex()], getattr(self.it, "kcolor", ""))

    def _kcolour(self):
        from .captions_fx import ACCENT, STYLES
        if self.it is None:
            return
        c = QColorDialog.getColor(QColor(getattr(self.it, "kcolor", "") or ACCENT), self, i18n.t("Word colour"))
        if c.isValid():
            self.captionStyle.emit(STYLES[self.kstyle.currentIndex()], c.name())

    def _pos(self, *_):
        from .inspector import PosGrid
        if self.it is None or self._loading:
            return
        self.it.x, self.it.y = PosGrid.XS[self.pos.cell[0]], PosGrid.YS[self.pos.cell[1]]
        self.changed.emit()

    # ------------------------------------------------------------------ styles
    def _apply_style(self, d, key):
        if self.it is None:
            return
        from .titles import apply_style
        apply_style(self.it, d)
        self.it.preset = key
        self.load(self.it)
        self.changed.emit()

    def _save_style(self):
        if self.it is None:
            return
        from .titles import style_of
        name, ok = QInputDialog.getText(self, i18n.t("Save style"), i18n.t("Name"), text=self.it.text.split("\n")[0][:24])
        if not ok or not name.strip():
            return
        lst = self._user_styles()
        lst.append(dict(name=name.strip()[:32], style=style_of(self.it)))
        self._save_user(lst)

    def _remove_style(self, idx):
        lst = self._user_styles()
        if 0 <= idx < len(lst):
            lst.pop(idx)
            self._save_user(lst)

    # ------------------------------------------------------------------ fonts and pin
    def _picked_font(self, fam):
        self._hover_restore = None
        if self.it is not None:
            self.it.family = fam
        self._edit()

    def _hover_font(self, fam):
        """Live preview while the pointer is over a font in the picker; restore when it leaves."""
        if self.it is None:
            return
        if fam:
            if self._hover_restore is None:
                self._hover_restore = self.it.family
            self.it.family = fam
        elif self._hover_restore is not None:
            self.it.family, self._hover_restore = self._hover_restore, None
        self.changed.emit()

    def _pin_ui(self):
        pin = getattr(self.it, "pin", None) if self.it is not None else None
        self.b_unpin.setVisible(bool(pin))
        self.b_pin.setText(i18n.t("Pin again here") if pin else i18n.t("Pin to moving object"))
        self.pin_follow.blockSignals(True)
        self.pin_follow.setChecked((pin or {}).get("follow", "all") == "all")
        self.pin_follow.blockSignals(False)
        self.pin_stat.setText(i18n.t("Pinned: follows its object for") + f" {len(pin.get('t', []))} " +
                              i18n.t("frames") if pin else "")

    def _unpin(self):
        if self.it is not None:
            self.it.pin = {}
            self._pin_ui()
            self.changed.emit()

    def _pin_follow(self, on):
        if self.it is not None and getattr(self.it, "pin", None):
            self.it.pin["follow"] = "all" if on else "move"
            self.changed.emit()

    def focus_words(self):
        """Double-click on the title in the video: jump to its words, all selected."""
        self.edit.setFocus()
        self.edit.selectAll()
