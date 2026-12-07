"""The Develop panel: Steady's photo-editing interface.

Laid out the way photographers expect to work down the page - histogram, presets, white balance, tone,
curve, colour mixer, detail, geometry - with every control live and non-destructive."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QPushButton, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import theme as T
from .dots import DotLabel
from .photo import BAND_NAMES, PRESET_NAMES
from .widgets import InfoButton, Segmented, TickSlider, Toggle, fade_in, hairline, row_label, FitButton, FitLabel


class Histogram(QWidget):
    """Live RGB + luma histogram with clipping warnings, like the one above a develop panel."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.h = None

    def set_data(self, h):
        self.h = h
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.PANEL2))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QPen(QColor(T.LINE), 1))
        for k in range(1, 4):                                   # quarter guides
            x = r.width() * k / 4
            p.drawLine(QPointF(x, 4), QPointF(x, r.height() - 4))
        if not self.h:
            p.setPen(QColor(T.FAINT))
            p.setFont(T.mono(9, True, 1.5))
            p.drawText(r, Qt.AlignCenter, "HISTOGRAM")
            return
        pad = 5.0
        w, hh = r.width() - pad * 2, r.height() - pad * 2
        for key, col in (("r", QColor(255, 80, 80, 150)), ("g", QColor(80, 230, 120, 150)), ("b", QColor(90, 150, 255, 150))):
            d = self.h.get(key)
            if d is None:
                continue
            poly = QPolygonF([QPointF(pad, r.height() - pad)])
            for i, v in enumerate(d):
                poly.append(QPointF(pad + w * i / (len(d) - 1), r.height() - pad - hh * float(v)))
            poly.append(QPointF(pad + w, r.height() - pad))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawPolygon(poly)
        d = self.h.get("y")
        if d is not None:
            path = QPainterPath(QPointF(pad, r.height() - pad - hh * float(d[0])))
            for i, v in enumerate(d):
                path.lineTo(pad + w * i / (len(d) - 1), r.height() - pad - hh * float(v))
            p.setPen(QPen(QColor(T.TEXT), 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        if self.h.get("clipped_black", 0) > 0.002:              # corner warnings, as in a raw editor
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#5cc8ff"))
            p.drawRoundedRect(QRectF(4, 4, 7, 7), 2, 2)
        if self.h.get("clipped_white", 0) > 0.002:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ff6b6b"))
            p.drawRoundedRect(QRectF(r.width() - 11, 4, 7, 7), 2, 2)


class CurveEditor(QWidget):
    """Draggable 5-point tone curve. Click a point and drag; double-click resets."""
    changed = Signal(list)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(168)
        self.pts = [[0.0, 0.0], [0.25, 0.25], [0.5, 0.5], [0.75, 0.75], [1.0, 1.0]]
        self.drag = None
        self.setMouseTracking(True)

    def _box(self):
        s = min(self.width(), self.height()) - 12
        return QRectF((self.width() - s) / 2, 6, s, s)

    def set_points(self, pts):
        self.pts = [list(p) for p in pts] if pts else [[0.0, 0.0], [0.25, 0.25], [0.5, 0.5], [0.75, 0.75], [1.0, 1.0]]
        self.update()

    def is_neutral(self):
        return all(abs(x - y) < 1e-6 for x, y in self.pts)

    def mousePressEvent(self, e):
        b = self._box()
        mx = (e.position().x() - b.left()) / b.width()
        my = 1 - (e.position().y() - b.top()) / b.height()
        self.drag = min(range(len(self.pts)), key=lambda i: (self.pts[i][0] - mx) ** 2 + (self.pts[i][1] - my) ** 2)
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if self.drag is None:
            return
        b = self._box()
        my = 1 - (e.position().y() - b.top()) / b.height()
        i = self.drag
        self.pts[i][1] = float(min(1.0, max(0.0, my)))
        if 0 < i < len(self.pts) - 1:                            # interior points may slide sideways
            mx = (e.position().x() - b.left()) / b.width()
            lo, hi = self.pts[i - 1][0] + 0.04, self.pts[i + 1][0] - 0.04
            self.pts[i][0] = float(min(hi, max(lo, mx)))
        self.update()
        self.changed.emit([tuple(p) for p in self.pts])

    def mouseReleaseEvent(self, e):
        self.drag = None

    def mouseDoubleClickEvent(self, e):
        self.set_points(None)
        self.changed.emit([tuple(p) for p in self.pts])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        b = self._box()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.PANEL2))
        p.drawRoundedRect(b, 6, 6)
        p.setPen(QPen(QColor(T.LINE), 1))
        for k in range(1, 4):
            p.drawLine(QPointF(b.left() + b.width() * k / 4, b.top()), QPointF(b.left() + b.width() * k / 4, b.bottom()))
            p.drawLine(QPointF(b.left(), b.top() + b.height() * k / 4), QPointF(b.right(), b.top() + b.height() * k / 4))
        p.setPen(QPen(QColor(T.LINE2), 1, Qt.DashLine))
        p.drawLine(QPointF(b.left(), b.bottom()), QPointF(b.right(), b.top()))
        path = QPainterPath()
        for i, (x, y) in enumerate(self.pts):
            pt = QPointF(b.left() + x * b.width(), b.bottom() - y * b.height())
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        p.setPen(QPen(QColor(T.GREEN), 2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        for x, y in self.pts:
            pt = QPointF(b.left() + x * b.width(), b.bottom() - y * b.height())
            p.setPen(QPen(QColor(T.BG), 1.5))
            p.setBrush(QColor(T.GREEN))
            p.drawEllipse(pt, 4.2, 4.2)


def _slider_row(grid, i, label, lo, hi, dv, tip, on_change, key):
    lab = row_label(label, T.mono(9, True, 1.3), 92, 150)
    lab.setToolTip(tip)
    val = DotLabel("0", cell=2.1, min_chars=4)
    val.live = str(int(dv))
    sl = TickSlider(lo, hi, dv, ticks=0, height=22)
    grid.setColumnStretch(1, 1)
    sl.setToolTip(tip)
    sl.valueChanged.connect(lambda v, k=key: on_change(k, v))
    grid.addWidget(lab, i, 0)
    grid.addWidget(sl, i, 1)
    grid.addWidget(val, i, 2)
    return sl, val


HEAL_SIZE_DEFAULT = 5       # about 2 % of the short side: a blemish or a power line on a phone photo


def heal_radius(v):
    """Brush size slider value (1-20) -> brush radius as a fraction of the photo's short side. The steps grow as
    the brush grows, so small sizes are fine-grained: 1 -> 0.15 % (a dust spot), 5 -> 2 %, 10 -> 6 %, 20 -> 18 %.
    (It used to be 1 % per step, so the default 4 was already 8 % across and the small end was too coarse.)"""
    return 0.0015 * max(1, min(20, int(v))) ** 1.6


TABS = ["LOOKS", "LIGHT", "COLOUR", "DETAIL", "FX", "LOCAL", "RETOUCH", "GEOM", "HISTORY"]          # internal names
TAB_LABELS = ["LOOKS", "LIGHT", "COLOUR", "DETAIL", "EFFECTS", "MASKS", "RETOUCH", "GEOMETRY", "HISTORY"]
BAND_SWATCH = ["#e5484d", "#f08a24", "#f2d230", "#46b85a", "#3ac6c6", "#3b7cf0", "#8a5cf0", "#e05cc8"]
TAB_TIPS = ["39 finished looks on your photo", "White balance, tone, curve", "Mixer and three-way colour grading", "Texture, clarity, sharpening, noise",
            "Grain, glow, HDR, lens blur, frames", "Masks with their own adjustments", "Heal, red-eye, control points",
            "Crop, straighten, lens, perspective", "Snapshots and the edit history"]
LOCAL_KINDS = [("object", "Select object (click it)"), ("radial", "Radial"), ("linear", "Linear"), ("brush", "Brush"), ("luma", "Luminance range"), ("colour", "Colour range")]
FRAMES = [("none", "No frame"), ("thin", "Thin line"), ("plain", "Plain border"), ("film", "Film strip"), ("polaroid", "Polaroid")]


def _grid():
    g = QGridLayout()
    g.setHorizontalSpacing(9)
    g.setVerticalSpacing(6)
    return g


class PhotoPanel(QWidget):
    """The whole develop stack, in tabs. Emits `changed` whenever any control moves.

    Keys (self.value / self.set_value): the old ones (wb_*, g_*, c_*, m_*, d_*, x_angle) plus
    w_* (colour wheels), l_* (lens), f_* (effects), lc_* (selected local), pt_* (selected point)."""
    changed = Signal()
    pickWhite = Signal()
    autoTone = Signal()
    resetAll = Signal()
    cutOut = Signal()
    savePreset = Signal()
    cropToggled = Signal(bool)
    toolArmed = Signal(str)          # "heal" | "brush" | "point" | "eye" | "place" | ""
    localAdd = Signal(str)
    showMask = Signal(bool)
    localRemove = Signal()
    localSelected = Signal(int)
    pointRemove = Signal()
    pointSelected = Signal(int)
    healUndo = Signal()
    healSize = Signal(int)           # the heal brush got bigger or smaller (no re-render: it is not an edit)
    healClear = Signal()
    snapshot = Signal()
    restore = Signal(int)
    tabChanged = Signal(int)
    syncAll = Signal()
    lookPicked = Signal(str, float)

    TONE = [("exposure", "Exposure", -100, 100), ("contrast", "Contrast", -100, 100),
            ("highlights", "Highlights", -100, 100), ("shadows", "Shadows", -100, 100),
            ("whites", "Whites", -100, 100), ("blacks", "Blacks", -100, 100)]
    PRESENCE = [("clarity", "Clarity", -100, 100), ("vibrance", "Vibrance", -100, 100),
                ("saturation", "Saturation", -100, 100), ("fade", "Fade", 0, 100),
                ("vignette", "Vignette", 0, 100), ("split", "Split tone", -100, 100)]
    CURVE = [("highlights", "Highlights", -100, 100), ("lights", "Lights", -100, 100),
             ("darks", "Darks", -100, 100), ("shadows", "Shadows", -100, 100)]
    DETAIL = [("sharpen", "Sharpening", 0, 100), ("radius", "Radius x10", 5, 30),
              ("denoise_luma", "Noise (luma)", 0, 100), ("denoise_colour", "Noise (colour)", 0, 100)]
    WHEEL = [("hue", "Hue", 0, 360), ("sat", "Saturation", 0, 100), ("lum", "Luminance", -100, 100)]
    LENS = [("vignette_fix", "Corner light", -100, 100), ("distortion", "Distortion", -100, 100),
            ("ca", "Colour fringe", -100, 100), ("v_keystone", "Vertical", -100, 100),
            ("h_keystone", "Horizontal", -100, 100), ("scale", "Scale", 50, 150)]
    FX1 = [("texture", "Texture", -100, 100), ("dehaze", "Dehaze", -100, 100)]
    FX2 = [("grain", "Grain", 0, 100), ("grain_size", "Grain size", 0, 100), ("glow", "Glow", 0, 100),
           ("hdr", "HDR", 0, 100), ("drama", "Drama", 0, 100)]
    BLUR = [("lens_blur", "Lens blur", 0, 100), ("blur_focus", "Focus x100", 0, 100), ("blur_band", "Band x100", 5, 100)]
    LOCAL = [("exposure", "Exposure", -100, 100), ("contrast", "Contrast", -100, 100),
             ("highlights", "Highlights", -100, 100), ("shadows", "Shadows", -100, 100),
             ("saturation", "Saturation", -100, 100), ("temp", "Temperature", -100, 100),
             ("clarity", "Clarity", -100, 100), ("sharpen", "Sharpen", 0, 100),
             ("dehaze", "Dehaze", -100, 100), ("blur", "Blur", 0, 100)]
    LOCAL_SHAPE = [("cx", "Centre X", 0, 100), ("cy", "Centre Y", 0, 100), ("rx", "Width", 1, 100),
                   ("ry", "Height", 1, 100), ("angle", "Angle", -90, 90), ("feather", "Feather", 0, 100),
                   ("lo", "Range low", 0, 100), ("hi", "Range high", 0, 100), ("hue", "Hue", 0, 360), ("hue_w", "Hue width", 5, 120),
                   ("soft", "Softness", 0, 100), ("amount", "Strength", 0, 100)]
    POINT = [("brightness", "Brightness", -100, 100), ("contrast", "Contrast", -100, 100),
             ("saturation", "Saturation", -100, 100), ("structure", "Structure", -100, 100), ("r", "Size", 2, 60)]

    def __init__(self):
        super().__init__()
        self._loading = False
        self.sliders, self.vals = {}, {}
        self._geo = dict(rot=0, fh=False, fv=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(10)

        self.hist = Histogram()
        v.addWidget(self.hist)

        # ---- presets / auto / reset (always visible)
        prow = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(6)
        self.preset.addItems(PRESET_NAMES)
        self.preset.setToolTip("A starting point. Everything stays adjustable afterwards.")
        b_save = QPushButton("SAVE")
        b_save.setMinimumWidth(62)
        b_save.setToolTip("Save the current look as your own preset.")
        b_save.clicked.connect(self.savePreset)
        prow.addWidget(self.preset, 1)
        prow.addWidget(b_save)
        v.addLayout(prow)
        brow = QHBoxLayout()
        b_auto = QPushButton("AUTO")
        b_auto.setToolTip("Analyse the photo and set white balance and tone for it.")
        b_auto.clicked.connect(self.autoTone)
        b_reset = QPushButton("RESET")
        b_reset.setToolTip("Back to the untouched photo. Snapshots in History survive this.")
        b_reset.clicked.connect(self.resetAll)
        self.b_sync = QPushButton("SYNC ALL")
        self.b_sync.setToolTip("Copy this look (light, colour, detail, effects, lens) to every photo in the strip. "
                               "Crops, masks, points and retouching stay with each photo.")
        self.b_sync.clicked.connect(self.syncAll)
        self.b_cut = QPushButton("Cut out")
        self.b_cut.setToolTip("Remove the background: an AI finds the subject and saves it as a PNG with a "
                              "transparent background.")
        self.b_cut.clicked.connect(self.cutOut)
        for b in (b_auto, b_reset, self.b_sync, self.b_cut):
            b.setObjectName("chip")
            brow.addWidget(b)
        v.addLayout(brow)

        # ---- tabs
        self.tabs = Segmented(TAB_LABELS, rows=2)
        self.tabs.setToolTip("  ·  ".join(f"{t}: {d}" for t, d in zip(TAB_LABELS, TAB_TIPS)))
        self.tabs.changed.connect(self._tab)
        v.addWidget(self.tabs)
        self.title = QLabel(TAB_LABELS[0])
        self.title.setObjectName("cap")
        self.title.setFont(T.mono(9, True, 2))
        self.tab_tip = FitLabel(TAB_TIPS[0])
        self.tab_tip.setObjectName("muted")
        self.tab_tip.setFont(T.mono(9, False, 0.5))
        self.tab_tip.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        trow = QHBoxLayout()
        trow.addWidget(self.title)
        trow.addWidget(self.tab_tip, 1)
        v.addLayout(trow)
        self.stack = QStackedWidget()
        v.addWidget(self.stack)
        for builder in (self._p_looks, self._p_light, self._p_colour, self._p_detail, self._p_fx, self._p_local,
                        self._p_retouch, self._p_geom, self._p_history):
            page = QWidget()
            pv = QVBoxLayout(page)
            pv.setContentsMargins(0, 0, 0, 0)
            pv.setSpacing(10)
            builder(pv)
            pv.addStretch()
            self.stack.addWidget(page)
        v.addStretch()

    # ================================================================ pages
    def _p_light(self, v):
        v.addWidget(self._cap("White balance", "Neutralise a colour cast. The picker sets it from anything that should be grey."))
        self.b_pick = QPushButton("PICK A NEUTRAL")
        self.b_pick.setCheckable(True)
        self.b_pick.clicked.connect(lambda: self.pickWhite.emit())
        v.addWidget(self.b_pick)
        g = _grid()
        self._add(g, 0, "Temperature", -100, 100, 0, "Blue to yellow. Fixes shade and indoor light.", "wb_temp")
        self._add(g, 1, "Tint", -100, 100, 0, "Green to magenta. Fixes fluorescent light.", "wb_tint")
        v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Tone", "Brightness, contrast and the four tonal regions."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.TONE):
            self._add(g, i, label, lo, hi, 0, f"{label} of the photo.", "g_" + key)
        v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Tone curve", "Drag a point to bend the curve. Double-click to reset it."))
        self.curve = CurveEditor()
        self.curve.changed.connect(lambda _pts: self.changed.emit())
        v.addWidget(self.curve)
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.CURVE):
            self._add(g, i, label, lo, hi, 0, f"The {label.lower()} region of the curve.", "c_" + key)
        v.addLayout(g)

    def _p_colour(self, v):
        v.addWidget(self._cap("Presence", "Colour strength and finishing."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.PRESENCE):
            if key == "clarity":
                continue
            self._add(g, i, label, lo, hi, 0, f"{label}.", "g_" + key)
        v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Colour mixer", "Pick a colour band, then move only that colour."))
        self.band = Segmented([""] * len(BAND_NAMES), swatches=BAND_SWATCH)
        self.band.setToolTip("  ·  ".join(b.title() for b in BAND_NAMES))
        self.band.changed.connect(self._band_changed)
        v.addWidget(self.band)
        g = _grid()
        for i, (key, label) in enumerate((("hue", "Hue"), ("sat", "Saturation"), ("lum", "Luminance"))):
            self._add(g, i, label, -100, 100, 0, f"{label} of the selected colour band only.", "m_" + key)
        v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Colour grading", "Tint shadows, midtones and highlights separately - the three-way wheels."))
        self.region = Segmented(["SHADOWS", "MIDTONES", "HIGHLIGHTS"])
        self.region.changed.connect(lambda _i: self.regionChanged())
        v.addWidget(self.region)
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.WHEEL):
            self._add(g, i, label, lo, hi, 0, f"{label} of the tint in the selected region.", "w_" + key)
        self._add(g, 3, "Blend", 0, 100, 50, "How much the three regions overlap.", "w_blend")
        self._add(g, 4, "Balance", -100, 100, 0, "Push the split towards shadows (-) or highlights (+).", "w_balance")
        v.addLayout(g)

    def _p_detail(self, v):
        v.addWidget(self._cap("Presence", "Mid-frequency and fine-detail contrast, and haze."))
        g = _grid()
        self._add(g, 0, "Clarity", -100, 100, 0, "Mid-tone contrast. Punch.", "g_clarity")
        for i, (key, label, lo, hi) in enumerate(self.FX1):
            self._add(g, i + 1, label, lo, hi, 0, {"texture": "Fine detail only - fabric and stone pop, skin stays smooth.",
                                                   "dehaze": "Cut through haze (+) or add atmosphere (-)."}[key], "f_" + key)
        v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Sharpen and noise", "Check these at 100%."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.DETAIL):
            self._add(g, i, label, lo, hi, 10 if key == "radius" else 0, f"{label}.", "d_" + key)
        v.addLayout(g)

    def _p_looks(self, v):
        from .lookbrowser import LookBrowser
        from .photo import PRESET_NAMES as _PN
        self.looks = LookBrowser(video=False, cols=3, extra=[(n, n) for n in _PN if n != "As shot"])
        self.looks.picked.connect(self.lookPicked)
        v.addWidget(self.looks)

    def _p_fx(self, v):
        v.addWidget(self._cap("Portrait mode", "Click your subject: Steady keeps it sharp and defocuses everything "
                                               "behind it like a fast lens - more the further away it is."))
        prow = QHBoxLayout()
        self.b_portrait = QPushButton("CLICK SUBJECT")
        self.b_portrait.setCheckable(True)
        self.b_portrait.toggled.connect(lambda on: self.toolArmed.emit("portrait" if on else ""))
        self.b_portrait_clear = QPushButton("CLEAR")
        self.b_portrait_clear.setMinimumWidth(70)
        prow.addWidget(self.b_portrait, 1)
        prow.addWidget(self.b_portrait_clear)
        v.addLayout(prow)
        g = _grid()
        self._add(g, 0, "Bokeh", 0, 100, 0, "How strongly the background is defocused.", "f_bg_blur")
        v.addLayout(g)
        v.addWidget(hairline())
        from . import fx as _FX
        groups = {}
        for key, label, grp, vid, tip in _FX.EFFECTS:
            if vid or key in ("grain", "grain_size"):
                continue
            groups.setdefault(grp, []).append((key, label, tip))
        for grp, items in groups.items():
            v.addWidget(self._cap(grp, {"Film": "Halation and dust, like a real print.", "Light": "Glow, diffusion and light leaks.",
                                        "Lens": "Vintage lens fringing, cinema bars and zoom blur.",
                                        "Retro": "Tape, glitch and two-colour looks.",
                                        "Glow": "Lightroom-style glows: star filter, anamorphic streaks, lens flare, god rays, Orton and glamour.",
                                        "Detail": "Snapseed-style HDR scape, drama and tonal contrast.",
                                        "Style": "Edge glow, day for night and bleach bypass."}.get(grp)))
            g = _grid()
            for i, (key, label, tip) in enumerate(items):
                self._add(g, i, label, 0, 100, 0, tip, "x_" + key)
            v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Classic", "Effects, not grades: grain, glow, HDR and Drama."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.FX2):
            self._add(g, i, label, lo, hi, 25 if key == "grain_size" else 0,
                      {"grain": "Film grain, strongest in the midtones.", "grain_size": "Fine to coarse.",
                       "glow": "Soft glamour glow.", "hdr": "Local tonemapping: more detail everywhere.",
                       "drama": "HDR with a darker, moodier curve."}[key], "f_" + key)
        v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Lens blur", "Fake depth of field: a sharp band (or disc) and blur growing away from it."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.BLUR):
            self._add(g, i, label, lo, hi, {"blur_focus": 50, "blur_band": 25}.get(key, 0), f"{label}.", "f_" + key)
        v.addLayout(g)
        rrow = QHBoxLayout()
        lab = QLabel("RADIAL")
        lab.setObjectName("muted")
        lab.setFont(T.mono(9, True, 1.3))
        self.blur_radial = Toggle(False)
        self.blur_radial.toggled.connect(lambda _c: self._emit())
        rrow.addWidget(lab)
        rrow.addWidget(self.blur_radial)
        rrow.addStretch()
        v.addLayout(rrow)
        v.addWidget(hairline())
        v.addWidget(self._cap("Frame", "A border around the finished photo."))
        frow = QHBoxLayout()
        self.frame = QComboBox()
        self.frame.addItems([f[1] for f in FRAMES])
        self.frame.currentIndexChanged.connect(lambda _i: self._emit())
        self.frame_white = Segmented(["WHITE", "BLACK"])
        self.frame_white.changed.connect(lambda _i: self._emit())
        frow.addWidget(self.frame, 1)
        frow.addWidget(self.frame_white)
        v.addLayout(frow)

    def _p_local(self, v):
        v.addWidget(self._cap("Local adjustments", "Each mask carries its own adjustments. Radial and linear are dragged with the sliders; "
                                                   "brush is painted in the picture; range masks pick pixels by brightness or colour."))
        arow = QHBoxLayout()
        self.local_kind = QComboBox()
        self.local_kind.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.local_kind.setMinimumContentsLength(6)
        self.local_kind.addItems([k[1] for k in LOCAL_KINDS])
        b_add = QPushButton("ADD")
        b_add.setMinimumWidth(62)
        b_add.clicked.connect(lambda: self.localAdd.emit(LOCAL_KINDS[self.local_kind.currentIndex()][0]))
        b_rm = QPushButton("REMOVE")
        b_rm.setMinimumWidth(84)
        b_rm.clicked.connect(self.localRemove)
        arow.addWidget(self.local_kind, 1)
        arow.addWidget(b_add)
        arow.addWidget(b_rm)
        v.addLayout(arow)
        self.local_list = QListWidget()
        self.local_list.setFixedHeight(88)
        self.local_list.currentRowChanged.connect(self.localSelected)
        v.addWidget(self.local_list)
        lrow = QHBoxLayout()
        self.b_select = FitButton("CLICK OBJECT")
        self.b_select.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.b_select.setCheckable(True)
        self.b_select.setToolTip("Click an object in the picture and Steady selects exactly it (AI). "
                                 "Click again to add a part, Alt+click to take a part away.")
        self.b_select.toggled.connect(lambda on: self.toolArmed.emit("select" if on else ""))
        lrow.addWidget(self.b_select)
        self.b_showmask = FitButton("SHOW MASK")
        self.b_showmask.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.b_showmask.setCheckable(True)
        self.b_showmask.setToolTip("Keep the selected mask highlighted while you work (M).")
        self.b_showmask.toggled.connect(self.showMask)
        lrow.addWidget(self.b_showmask)
        self.b_paint = FitButton("PAINT")
        self.b_paint.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.b_paint.setCheckable(True)
        self.b_paint.setToolTip("Paint the brush mask in the picture.")
        self.b_paint.toggled.connect(lambda on: self.toolArmed.emit("brush" if on else ""))
        self.local_invert = Toggle(False)
        self.local_invert.toggled.connect(lambda _c: self._emit())
        self.local_on = Toggle(True)
        self.local_on.toggled.connect(lambda _c: self._emit())
        lrow.addWidget(self.b_paint)
        v.addLayout(lrow)
        trow = QHBoxLayout()                              # second row: the mask's switches
        for w in (QLabel("INVERT"), self.local_invert, QLabel("ON"), self.local_on):
            if isinstance(w, QLabel):
                w.setObjectName("muted")
                w.setFont(T.mono(9, True, 1.3))
            trow.addWidget(w)
        trow.addStretch()
        v.addLayout(trow)
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.LOCAL_SHAPE):
            self._add(g, i, label, lo, hi, {"cx": 50, "cy": 50, "rx": 30, "ry": 30, "feather": 50, "hi": 100, "hue_w": 30, "soft": 20, "amount": 100}.get(key, 0),
                      f"{label} of the mask.", "lc_" + key)
        v.addLayout(g)
        self.local_shape_grid = g
        v.addWidget(hairline())
        v.addWidget(self._cap("Inside the mask", "These apply only where the mask is."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.LOCAL):
            self._add(g, i, label, lo, hi, 0, f"{label}, inside this mask only.", "la_" + key)
        v.addLayout(g)

    def _p_retouch(self, v):
        v.addWidget(self._cap("Remove object", "Click a person, a sign, a bin - Steady finds its outline and paints it out with "
                                               "what should be behind it (AI). Shift+click adds to it, Alt+click takes away."))
        self.b_remove = QPushButton("CLICK TO REMOVE")
        self.b_remove.setCheckable(True)
        self.b_remove.toggled.connect(lambda on: self.toolArmed.emit("remove" if on else ""))
        v.addWidget(self.b_remove)
        v.addWidget(self._cap("Heal", "Paint over a spot, a wire, a blemish - Steady fills it from the surroundings."))
        hrow = QHBoxLayout()
        self.b_heal = QPushButton("HEAL BRUSH")
        self.b_heal.setCheckable(True)
        self.b_heal.toggled.connect(lambda on: self.toolArmed.emit("heal" if on else ""))
        b_hu = QPushButton("UNDO")
        b_hu.setMinimumWidth(62)
        b_hu.clicked.connect(self.healUndo)
        b_hc = QPushButton("CLEAR")
        b_hc.setMinimumWidth(62)
        b_hc.clicked.connect(self.healClear)
        hrow.addWidget(self.b_heal, 1)
        hrow.addWidget(b_hu)
        hrow.addWidget(b_hc)
        v.addLayout(hrow)
        g = _grid()
        self._add(g, 0, "Brush size", 1, 20, HEAL_SIZE_DEFAULT, "How big the heal brush is. The [ and ] keys change it too.", "h_size")
        v.addLayout(g)
        self.b_eye = QPushButton("RED EYE")
        self.b_eye.setCheckable(True)
        self.b_eye.setToolTip("Then click each red pupil.")
        self.b_eye.toggled.connect(lambda on: self.toolArmed.emit("eye" if on else ""))
        v.addWidget(self.b_eye)
        v.addWidget(hairline())
        v.addWidget(self._cap("Control points", "Click to drop a point; it adjusts a soft disc around itself."))
        prow = QHBoxLayout()
        self.b_point = QPushButton("ADD POINT")
        self.b_point.setCheckable(True)
        self.b_point.toggled.connect(lambda on: self.toolArmed.emit("point" if on else ""))
        b_pr = QPushButton("REMOVE")
        b_pr.setMinimumWidth(84)
        b_pr.clicked.connect(self.pointRemove)
        prow.addWidget(self.b_point, 1)
        prow.addWidget(b_pr)
        v.addLayout(prow)
        self.point_list = QListWidget()
        self.point_list.setFixedHeight(66)
        self.point_list.currentRowChanged.connect(self.pointSelected)
        v.addWidget(self.point_list)
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.POINT):
            self._add(g, i, label, lo, hi, 20 if key == "r" else 0, f"{label} around the selected point.", "pt_" + key)
        v.addLayout(g)

    def _p_geom(self, v):
        v.addWidget(self._cap("Crop and straighten", "The crop is a frame you drag in the picture."))
        self.b_crop = QPushButton("CROP")
        self.b_crop.setCheckable(True)
        self.b_crop.toggled.connect(self.cropToggled)
        self.ratio = QComboBox()
        self.ratio.addItems(["Free", "Original", "1:1", "4:5", "3:2", "16:9", "9:16"])
        self.ratio.currentIndexChanged.connect(lambda _i: self._emit())
        crow = QHBoxLayout()
        crow.addWidget(self.b_crop)
        crow.addWidget(self.ratio, 1)
        v.addLayout(crow)
        g = _grid()
        self._add(g, 0, "Straighten", -45, 45, 0, "Rotate by a small angle and zoom to fill.", "x_angle")
        v.addLayout(g)
        rrow = QHBoxLayout()
        for label, key in (("ROTATE 90", "rot"), ("FLIP H", "fh"), ("FLIP V", "fv")):
            b = FitButton(label)
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            b.clicked.connect(lambda _c=False, k=key: self._geo_button(k))
            rrow.addWidget(b)
        v.addLayout(rrow)
        v.addWidget(hairline())
        v.addWidget(self._cap("Lens", "Fix what the lens did: dark corners, bent lines, colour fringes."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.LENS[:3]):
            self._add(g, i, label, lo, hi, 0, {"vignette_fix": "Brighten (+) or darken (-) the corners.",
                                               "distortion": "Straighten barrel (+) or pincushion (-) lines.",
                                               "ca": "Remove purple/green edges."}[key], "l_" + key)
        v.addLayout(g)
        v.addWidget(hairline())
        v.addWidget(self._cap("Perspective", "Keystone: make buildings stand up straight."))
        g = _grid()
        for i, (key, label, lo, hi) in enumerate(self.LENS[3:]):
            self._add(g, i, label, lo, hi, 100 if key == "scale" else 0, f"{label} perspective." if key != "scale" else "Zoom after the transform.", "l_" + key)
        v.addLayout(g)

    def _p_history(self, v):
        v.addWidget(self._cap("Snapshots", "Save the current state with a name; click one to go back to it. Reset does not remove them."))
        b_snap = QPushButton("SNAPSHOT")
        b_snap.clicked.connect(self.snapshot)
        v.addWidget(b_snap)
        self.snap_list = QListWidget()
        self.snap_list.setFixedHeight(120)
        self.snap_list.itemDoubleClicked.connect(lambda _it: self.restore.emit(self.snap_list.currentRow()))
        v.addWidget(self.snap_list)
        b_go = QPushButton("GO TO SELECTED")
        b_go.clicked.connect(lambda: self.restore.emit(self.snap_list.currentRow()))
        v.addWidget(b_go)
        v.addWidget(hairline())
        v.addWidget(self._cap("History", "Every change, newest first. Click a step to return to it."))
        self.hist_list = QListWidget()
        self.hist_list.setFixedHeight(150)
        self.hist_list.itemClicked.connect(lambda _it: self.restore.emit(-1 - self.hist_list.currentRow()))
        v.addWidget(self.hist_list)

    # ------------------------------------------------------------- helpers
    def _tab(self, i):
        self.stack.setCurrentIndex(i)
        fade_in(self.stack.currentWidget())
        self.title.setText(TAB_LABELS[i])
        self.tab_tip.setText(TAB_TIPS[i])
        self.tabChanged.emit(i)

    def show_tab(self, i):
        self.tabs.setIndex(i)
        self._tab(i)

    def _cap(self, text, tip=None):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 2, 0, 0)
        h.setSpacing(6)
        lab = QLabel(text)
        lab.setObjectName("cap")
        lab.setFont(T.mono(9, True, 2))
        h.addWidget(lab)
        h.addStretch()
        if tip:
            h.addWidget(InfoButton(text, tip))
        return w

    def _add(self, grid, i, label, lo, hi, dv, tip, key):
        sl, val = _slider_row(grid, i, label, lo, hi, dv, tip, self._on_change, key)
        self.sliders[key], self.vals[key] = sl, val
        val.setText(str(dv))

    def _emit(self):
        if not self._loading:
            self.changed.emit()

    def _on_change(self, key, v):
        self.vals[key].setText(str(int(v)))
        if key == "h_size":                 # a brush setting, not part of the photo: nothing to render
            self.healSize.emit(int(v))
            return
        self._emit()

    def _band_changed(self, _i):
        self.bandChanged()

    def bandChanged(self):
        """Overwritten by the window: reload the three mixer sliders for the newly selected band."""

    def regionChanged(self):
        """Overwritten by the window: reload the wheel sliders for the newly selected region."""

    def _geo_button(self, key):
        if key == "rot":
            self._geo["rot"] = (self._geo["rot"] + 1) % 4
        else:
            self._geo[key] = not self._geo[key]
        self.changed.emit()

    def disarm(self, keep=""):
        """Untick every paint tool except `keep` (so only one is armed at a time)."""
        for b, name in ((self.b_heal, "heal"), (self.b_paint, "brush"), (self.b_point, "point"), (self.b_eye, "eye"),
                        (self.b_select, "select"), (self.b_remove, "remove"), (self.b_portrait, "portrait")):
            if name != keep and b.isChecked():
                b.blockSignals(True)
                b.setChecked(False)
                b.blockSignals(False)

    def set_local_shape_rows(self, kind):
        """Only show the shape sliders that mean something for this mask kind (Softness/Strength: all)."""
        show = {"radial": {"cx", "cy", "rx", "ry", "angle", "feather"}, "linear": {"cx", "cy", "ry", "angle"},
                "brush": {"feather"}, "luma": {"lo", "hi", "feather"}, "colour": {"hue", "hue_w", "feather"},
                "object": set()}.get(kind, set())
        if kind:
            show = show | {"soft", "amount"}
        g = self.local_shape_grid
        for i, (key, *_r) in enumerate(self.LOCAL_SHAPE):
            on = key in show
            for c in range(3):
                it = g.itemAtPosition(i, c)
                if it and it.widget():
                    it.widget().setVisible(on)

    # --------------------------------------------------------------- state
    def value(self, key):
        return self.sliders[key].value()

    def set_value(self, key, v):
        self.sliders[key].setValue(int(v), emit=False)
        self.vals[key].setText(str(int(v)))
