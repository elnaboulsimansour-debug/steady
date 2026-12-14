"""Inspector section for colour grading and masking (built by app.py, kept apart so app.py stays readable)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QWidget

from . import theme as T
from .dots import DotLabel
from . import fx as FX
from . import looks as LOOKS
from .grade import MASK_FX, PRESET_NAMES, Grade, Mask
from .lookbrowser import LookBrowser
from .widgets import FitButton, InfoButton, Segmented, TickSlider, Toggle, row_label
from . import i18n

# (attribute, label, min, max, default, tooltip)
SLIDERS = [
    ("exposure",   "Exposure",    -100, 100, 0, "Overall brightness, like opening the lens wider."),
    ("contrast",   "Contrast",    -100, 100, 0, "Distance between the darkest and brightest parts."),
    ("saturation", "Saturation",  -100, 100, 0, "Colour intensity. All the way down is black and white."),
    ("vibrance",   "Vibrance",    -100, 100, 0, "Lifts only the dull colours, so skin tones stay natural."),
    ("temp",       "Temperature", -100, 100, 0, "Cooler (blue) to warmer (orange). Fixes indoor or shade casts."),
    ("tint",       "Tint",        -100, 100, 0, "Green to magenta. Useful under fluorescent light."),
    ("highlights", "Highlights",  -100, 100, 0, "Only the bright areas - pull down to recover a blown sky."),
    ("shadows",    "Shadows",     -100, 100, 0, "Only the dark areas - lift to reveal detail."),
    ("whites",     "Whites",      -100, 100, 0, "The very brightest point."),
    ("blacks",     "Blacks",      -100, 100, 0, "The very darkest point."),
    ("clarity",    "Clarity",     -100, 100, 0, "Local contrast: adds punch and texture."),
    ("sharpen",    "Sharpen",     0,    100, 0, "Edge definition. A little goes a long way."),
    ("fade",       "Film fade",   0,    100, 0, "Lifts the blacks for a soft, matte, filmic look."),
    ("vignette",   "Vignette",    0,    100, 0, "Darkens the corners to draw the eye to the middle."),
    ("split",      "Split tone",  -100, 100, 0, "Teal in the shadows, orange in the highlights - the cinema look."),
    ("curve",      "Film curve",  -100, 100, 0, "A film S-curve (+) for rich contrast, or a flat log-style curve (-)."),
    ("greens",     "Greens",      -100, 100, 0, "Pushes greens toward teal (-) or olive gold (+) - the signature of most film looks."),
    ("sh_sat",     "Shadow tint", 0,    100, 0, "Tints the shadows with the colour chosen below."),
    ("sh_hue",     "Shadow hue",  0,    359, 210, "Which colour goes into the shadows."),
    ("hi_sat",     "Light tint",  0,    100, 0, "Tints the highlights with the colour chosen below."),
    ("hi_hue",     "Light hue",   0,    359, 40, "Which colour goes into the highlights."),
]


class GradePanel:
    """Mixin for Main: builds the Colour section and keeps it in sync with the selected clip."""

    def _grade_widgets(self, section, row):
        self.g_looks = LookBrowser(video=True, cols=3)
        self.g_looks.picked.connect(self._look_pick)
        self._look_src_due = True
        self.g_sliders, self.g_vals = {}, {}
        grid = QWidget()
        gl = QGridLayout(grid)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setHorizontalSpacing(10)
        gl.setVerticalSpacing(7)
        for i, (attr, label, lo, hi, dv, tip) in enumerate(SLIDERS):
            lab = row_label(label, T.mono(9, True, 1.4), 96, 150)
            val = DotLabel("0", cell=2.2, min_chars=4)
            val.live = str(int(dv))
            sl = TickSlider(lo, hi, dv, ticks=0, major=0, height=22)
            sl.valueChanged.connect(lambda v, a=attr: self._grade_changed(a, v))
            sl.setToolTip(tip)
            lab.setToolTip(tip)
            self.g_sliders[attr], self.g_vals[attr] = sl, val
            gl.addWidget(lab, i, 0)
            gl.addWidget(sl, i, 1)
            gl.addWidget(val, i, 2)
        gl.setColumnStretch(1, 1)
        self.g_grid = grid
        b_reset = FitButton("RESET COLOUR")
        b_reset.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        b_reset.clicked.connect(self._grade_reset)
        b_copy = FitButton("COPY TO ALL CLIPS")
        b_copy.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        b_copy.clicked.connect(self._grade_copy_all)
        brow = QWidget()
        bh = QHBoxLayout(brow)
        bh.setContentsMargins(0, 0, 0, 0)
        bh.addWidget(b_reset)
        bh.addWidget(b_copy)

        # ---- mask
        self.m_on = Toggle(False)
        self.m_on.toggled.connect(self._mask_changed)
        self.m_shape = Segmented(["ELLIPSE", "RECT", "DRAWN"])
        self.m_shape.changed.connect(self._mask_shape)
        self.m_fx = Segmented(["GRADE", "BLUR", "DARK", "BRIGHT", "DESAT", "SHARP"])
        self.m_fx.changed.connect(self._mask_changed)
        self.m_size = TickSlider(5, 100, 30, ticks=0, height=24)
        self.m_feather = TickSlider(0, 100, 30, ticks=0, height=24)
        self.m_amount = TickSlider(0, 100, 60, ticks=0, height=24)
        for s in (self.m_size, self.m_feather, self.m_amount):
            s.valueChanged.connect(lambda _v: self._mask_changed())
        self.m_invert = Toggle(False)
        self.m_invert.toggled.connect(self._mask_changed)
        self.m_hint = QLabel("The mask follows the frame. Drag the circle in the preview to move it.")
        self.m_hint.setObjectName("muted")
        self.m_hint.setWordWrap(True)
        self.m_hint.setFont(T.mono(10))

        return [section("Looks", "39 finished looks, rendered on your own frame. Pick one, set its strength, then fine-tune "
                                 "with the sliders underneath."), self.g_looks,
                section("Adjust", "Every slider is live: the preview updates as you drag."), grid, brow,
                section("Mask", "Apply the colour change - or a local blur, darken or sharpen - to one area only."),
                row("Use a mask", self.m_on), self.m_shape, self.m_fx,
                row("Size", QWidget()), self.m_size, row("Feather", QWidget()), self.m_feather,
                row("Strength", QWidget()), self.m_amount, row("Invert (outside instead)", self.m_invert), self.m_hint]

    # ------------------------------------------------------------- behaviour
    def _cur_grade(self):
        if self.cl is None:
            return Grade(), Mask()
        s = self.cl.settings
        g, m = s.get("grade"), s.get("mask")
        g = Grade(**g) if isinstance(g, dict) else (g or Grade())
        m = Mask(**m) if isinstance(m, dict) else (m or Mask())
        return g, m

    def _store_grade(self, g, m):
        if self.cl is not None:
            self.cl.settings["grade"] = g.dict()
            self.cl.settings["mask"] = m.dict()

    def _grade_changed(self, attr, v):
        self.g_vals[attr].setText(str(int(v)))
        if self._loading or self.cl is None:
            return
        g, m = self._cur_grade()
        setattr(g, attr, float(v))
        self._store_grade(g, m)
        self.touch()

    def _look_pick(self, name, strength):
        if self._loading or self.cl is None:
            return
        _g, m = self._cur_grade()
        g = LOOKS.grade_for(name, strength) if name else Grade()
        self._store_grade(g, m)
        self.cl.settings["fx_look"] = LOOKS.fx_for(name, strength, video=True) if name else {}
        self.cl.settings["lk"], self.cl.settings["lk_s"] = name, strength
        was, self._loading = self._loading, True
        try:
            for attr, *_rest in SLIDERS:
                v = int(round(getattr(g, attr, 0)))
                self.g_sliders[attr].setValue(v, emit=False)
                self.g_vals[attr].setText(str(v))
        finally:
            self._loading = was
        self.say(f"LOOK  {name}  {int(strength)}%" if name else "NO LOOK")
        self.touch()

    def _preset_pick(self, i):
        if self._loading:
            return
        name = self._preset_keys[i]
        g = Grade.from_preset(name)
        _, m = self._cur_grade()
        self._store_grade(g, m)
        self._load_grade_ui(g, m)
        self.touch()

    def _grade_reset(self):
        g, m = Grade(), self._cur_grade()[1]
        if self.cl is not None:
            self.cl.settings["fx_look"], self.cl.settings["lk"] = {}, ""
            self.g_looks.set_current("", 100)
        self._store_grade(g, m)
        self._load_grade_ui(g, m)
        self.touch()

    def _grade_copy_all(self):
        g, _m = self._cur_grade()
        for cl in self.project.clusters:
            cl.settings["grade"] = g.dict()
            if self.cl is not None:
                for k in ("fx_look", "lk", "lk_s", "fx"):
                    cl.settings[k] = __import__("copy").deepcopy(self.cl.settings.get(k))
        self.say("COLOUR COPIED TO ALL CLIPS")
        self.touch()

    def _mask_shape(self, _i):
        self._mask_changed()

    def _mask_changed(self, *_):
        if self._loading or self.cl is None:
            return
        g, m = self._cur_grade()
        m.on = self.m_on.isChecked()
        m.shape = ("ellipse", "rect", "poly")[self.m_shape.index()]
        m.fx = ["grade", "blur", "darken", "brighten", "desaturate", "sharpen"][self.m_fx.index()]
        s = self.m_size.value() / 100.0
        m.rx, m.ry = s, s * 0.78
        m.feather = float(self.m_feather.value())
        m.amount = float(self.m_amount.value())
        m.invert = self.m_invert.isChecked()
        self._store_grade(g, m)
        self.pv.set_mask(m if m.on else None)
        self.touch()

    def _load_grade_ui(self, g=None, m=None):
        """Push a clip's stored colour settings into the widgets (without emitting)."""
        if g is None:
            g, m = self._cur_grade()
        was, self._loading = self._loading, True
        try:
            for attr, *_rest in SLIDERS:
                v = int(round(getattr(g, attr, 0)))
                self.g_sliders[attr].setValue(v)
                self.g_vals[attr].setText(str(v))
            if self.cl is not None:
                self.g_looks.set_current(self.cl.settings.get("lk") or "", self.cl.settings.get("lk_s") or 100)
                self._load_fx_ui()
            self.m_on.setChecked(bool(m.on))
            self.m_shape.setIndex(("ellipse", "rect", "poly").index(m.shape) if m.shape in ("ellipse", "rect", "poly") else 0)
            self.m_fx.setIndex(MASK_FX.index(m.fx) if m.fx in MASK_FX else 0)
            self.m_size.setValue(int(m.rx * 100))
            self.m_feather.setValue(int(m.feather))
            self.m_amount.setValue(int(m.amount))
            self.m_invert.setChecked(bool(m.invert))
        finally:
            self._loading = was
        self.pv.set_mask(m if m.on else None)

    # ------------------------------------------------------------- effects
    def _fx_widgets(self, section, row):
        """The Effects page: preview tiles to add effects, and the clip's effect layers (fx_browser.FxPanel)."""
        from .fx_browser import FxPanel
        self.fx_sliders = {}                  # the old one-slider-per-effect list is gone (kept for old callers)
        self.fx_panel = FxPanel(_VideoFxHost(self), photo=False)
        out = [section("Effects", "Tap an effect to add it to the clip. Every effect is a layer: change its strength, "
                                  "press EDIT for its settings, where it shows, when it plays and keyframes. "
                                  "They add to the effects of the chosen look."),
               self.fx_panel]
        return out

    def _fx_route_moved(self, cx, cy):
        """The handle on the picture was dragged: True if it belonged to an open effect (not the colour mask)."""
        if self.is_photo():
            pnl = getattr(getattr(self, "photo_p", None), "fx_panel", None)
        else:
            pnl = getattr(self, "fx_panel", None)
        return bool(pnl is not None and pnl.route_moved(cx, cy))

    def _fx_show_handle(self, h):
        """Draw an effect's area or point on the picture (draggable), or put the colour mask back."""
        if h is None:
            _g, m = self._cur_grade()
            self.pv.set_mask(m if m.on else None)
            return
        cx, cy, rx, ry, shape = h
        self.pv.set_mask(Mask(on=True, shape=shape, cx=cx, cy=cy, rx=rx, ry=ry))

    def _fx_layers(self):
        if self.cl is None:
            return []
        lay = self.cl.settings.get("fx_layers")
        if isinstance(lay, list):
            return lay
        from . import fx_layers as FL
        return FL.from_fx(self.cl.settings.get("fx"))      # a project from before layers: its sliders become layers

    def _fx_set_layers(self, layers):
        if self.cl is None:
            return
        from . import fx_layers as FL
        self.cl.settings["fx_layers"] = layers
        self.cl.settings["fx"] = FL.flat(layers)          # the same effects the old way, for older versions
        self.touch()

    def _fx_clear(self):
        if hasattr(self, "fx_panel"):
            self.fx_panel.clear()

    def _fx_find_person(self):
        """The person cut-out for 'Only the person / background': the model once, then (video) the clip's mattes
        once - the same as the Background tool."""
        from . import bgremove as BG
        from . import video_bg as VB
        if not BG.available():
            if QMessageBox.question(self, i18n.t("Remove the background"),
                                    i18n.t("The background remover is a one-time download of about 178 MB. "
                                           "After that it works offline. Download it now?")) != QMessageBox.Yes:
                return
            self.start("download", lambda pr, cancel: BG.download(pr, cancel),
                       i18n.t("Downloading the background remover"), then=self._fx_find_person)
            return
        if self.is_photo():
            self.photo_p.changed.emit()
            self.photo_p.fx_panel.reload()
            return
        if self.st is None or VB.have(self.st.path):
            return
        st = self.st
        read = st.read_path

        def job(pr, cancel):
            VB.analyze(st.path, pr, cancel, n_hint=st.n, read=read)

        def done():
            self.replan()
            self.fx_panel.reload()
        self.start("export", job, i18n.t("Finding the person in every frame"), then=done)

    def _load_fx_ui(self):
        if hasattr(self, "fx_panel") and self.cl is not None:
            self.fx_panel.reload()
            self.fx_panel.refresh_tiles()


class _VideoFxHost:
    """What the Effects panel needs from the window, for a video clip."""

    def __init__(self, w):
        self.w = w

    def get_layers(self):
        return self.w._fx_layers()

    def set_layers(self, layers):
        self.w._fx_set_layers(layers)

    def frame(self):
        return shown_frame(self.w)

    def time_now(self):
        w = self.w
        if getattr(w, "st", None) is None or not hasattr(w, "tl"):
            return 0.0
        return max(0.0, w.tl.value() / max(1.0, w.st.fps))

    def duration(self):
        w = self.w
        if getattr(w, "st", None) is None or not hasattr(w, "tl"):
            return None
        return max(0.1, (getattr(w, "_n_local", 0) or (w.tl.hi + 1)) / max(1.0, w.st.fps))

    def show_handle(self, h):
        self.w._fx_show_handle(h)

    def person_ready(self):
        from . import video_bg as VB
        return bool(getattr(self.w, "st", None) is not None and VB.have(self.w.st.path))

    def find_person(self):
        self.w._fx_find_person()


def shown_frame(w):
    """The picture on screen as BGR (at most 480 wide), for the effect tiles."""
    try:
        pb = getattr(w.pv, "pb", None)
        if pb is None or pb.isNull():
            return None
        img = pb.toImage()
        if img.width() > 480:
            img = img.scaledToWidth(480)
        img = img.convertToFormat(img.Format.Format_RGB888)
        import numpy as _np
        a = _np.frombuffer(img.constBits(), _np.uint8).reshape(img.height(), img.bytesPerLine())[:, : img.width() * 3]
        return a.reshape(img.height(), img.width(), 3)[:, :, ::-1].copy()
    except Exception:
        return None
