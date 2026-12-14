"""Steady main window: spatial timeline, contextual inspector, dark and light themes."""
import math
import os
import threading
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap, QImage
from PySide6.QtWidgets import (QDialog, QApplication, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import motion, perf, upscale
from .panel import Panel
from .photo_mode import PhotoMode
from .ai_actions import AIMixin
from .max_mixin import MaxMixin
from . import modes as M
from .photostrip import PhotoStrip
from .rail import ToolRail
from .grade_panel import GradePanel
from . import theme as T
from . import i18n
from .core import (MODE_CROP, MODE_FILL, MODE_KEEP, PRESETS, QUALITY, SUBJ_CENTER, SUBJ_FOLLOW, Stabilizer, ffmpeg_path)
from .dots import DotLabel
from .errors import install_hook, log
from .icons import icon
from .home import Home
from .inspector import Accordion, AudioPanel, MorphStack, ProjectPanel, TextPanel, body
from .look import Look
from . import business as B
from .preview import CompanionColumn, Preview, PreviewEngine
from .project import Project, TextItem
from .settings import QUALITIES, SettingsDialog, Store
from .timeline import Timeline
from .studio import StudioMixin
from .join import join as join_segments
from .widgets import AdaptiveRow, FitButton, ProgressButton, FitLabel, InfoButton, Led, Segmented, Tile, Toggle, TickSlider, Ticker, hairline, section

TILE_ICON = {"Walking": "walk", "Running": "run", "Drone": "drone", "Action cam": "action", "Handheld": "handheld", "Tripod": "tripod"}
EDGE_HINT = ["Zooms in just enough to hide the borders.", "Keeps the whole frame; borders are mirrored.",
             "Keeps the whole frame and rebuilds borders from nearby frames (slower)."]
TOOL_HINT = {"box": "Drag a rectangle over the subject.", "ellipse": "Drag to draw an ellipse around the subject.",
             "lasso": "Draw freehand around the subject. Release to close the shape.", "brush": "Paint over the subject. Scroll to change brush size."}
ASPECTS = ("9:16", "1:1", "16:9")
DEFAULT = dict(grade=None, mask=None, stab=False, smooth=55, edges=0, ax=[True, True, True], level=False, rs=False, rsa=60, mz=160, lock=0, ls=100,
               look_path="", look_s=85, look_g=50, look_k=85, fx=None, fx_look=None, lk="", lk_s=100, fr_on=False, fr_asp=[True, True, False], fr_s=50, fr_z=100, gyro=False, ai_fill=False, bg=None, chroma=None, pip=None)
INFO = dict(
    footage="Pick what you filmed. Each choice sets a good starting smoothness. Fine-tune it with the slider.",
    smooth="How much camera movement is removed. Low keeps natural motion, high gives a locked-off tripod look. Auto measures how shaky your clip is and suggests a value.",
    edges="Stabilizing moves the picture, which leaves empty borders. Crop zooms in just enough to hide them. Keep shows the full frame with mirrored edges. Fill rebuilds the borders from neighbouring frames and keeps the full frame (slower).",
    axes="Choose which movements get stabilized. Switch one off to keep that movement, for example to keep deliberate left-right pans.",
    level="Locks the horizon so it stays level even if the camera tilts. Great for drones and action cams.",
    rs="Fixes the jelly / wobble look that phone and action cameras create when they shake (rolling shutter).",
    wobble="How strongly the wobble fix is applied. Raise it if vertical lines still bend.",
    zoom="The most Steady may zoom in to hide borders in Crop mode. Higher = steadier but more cropped.",
    tool="How to mark your subject: Box, Ellipse, Lasso (freehand outline) or Brush (paint over it). Pause on a frame where the subject is clear first.",
    track="Follows the marked subject through the whole clip. Only the shape you drew is tracked, so the background cannot pull it away.",
    lock="Follow keeps the subject smooth while it moves across the frame. Center holds the subject fixed in the middle of the picture.",
    strength="How strongly the subject lock is applied. 100 = fully locked.",
    look="Clone Vibe: upload any photo or frame. Steady reads its light (contrast, shadows, where the light falls) and its colour palette and re-grades your footage to match. Skin tones are protected so people never turn green or purple.",
    look_s="How much of the reference look is applied. 100 = full clone.",
    look_g="How strongly the reference's light layout is copied: for example bright on the left, dark corners.",
    look_k="Protects people. Skin is found with a soft colour mask and barely changes while everything else is graded. Raise it if faces look off.",
    frame="Builds 9:16 (TikTok / Shorts), 1:1 (square feeds) and 16:9 versions of the same edit. A window follows your subject in each format and glides smoothly. You see all of them live next to the preview, and export them together.",
    frame_s="How calmly the framing window moves. Higher = slower, steadier glides.",
    frame_z="Zooms into the frame a little for tighter framing on the subject.",
    stab_on="Steady never changes your footage on its own. Switch this on and the shake is removed; switch it off and you get the original picture back, with any colour, titles and framing still applied.",
    colour="Colour grading: exposure, contrast, colour balance and film looks, plus an optional mask so the change only touches part of the picture. Everything is live in the preview and is burned into the export.",
    upscale="Makes the finished video larger with an offline AI model (Real-ESRGAN): 1.5x or 2x. Much slower than a normal export, so leave it running. Uses your graphics card when available.",
    engine="Photo is for real camera footage. Animation is tuned for cartoons and drawn art.",
    quality="Draft is small and quick. Max is near-lossless and large.",
    export="Renders the whole timeline to a new file (audio and titles included). With Framing on it writes every chosen format. While it runs this button becomes Cancel.",
    open="Start a new project from a video. You can also drag videos onto the timeline.",
    batch="Stabilize every video in a folder with the current settings. Results go into a 'Steady' subfolder.",
    settings="Appearance (dark/light), simple or pro interface, performance profile, preview quality, encoder, export quality, tracking precision, AI device and more.",
    tutorial="Take the guided tour: Steady opens sample files and shows every tool, live, in this window.",
    play="Plays the clip with every effect applied live. Space bar works too. Arrow keys step frame by frame.",
    timeline="Each clip is a stack: alternate takes and B-roll sit above and below it. Alt+Up / Alt+Down (or [ and ]) swaps takes in place without changing the length. Hover the cut between clips to roll it, hover just inside an edge to ripple-trim, hover a gap to close it. Drop files here to add clips, or onto a clip to add a take.",
    addclip="Add one or more videos to the end of the timeline.",
    addtake="Add an alternate take / B-roll to the selected clip. It stacks above or below and can be swapped in without changing the length.",
    addtext="Add a title at the playhead. Select it to change typeface, colour, position and motion.",
    gain="Louder or quieter, in decibels.", fade="Smoothly fades the sound in at the start of the clip / out at the end.",
    mute="Silences this clip.", norm="Evens out the loudness (about -16 LUFS, a good level for social video).",
    text="The words shown on screen.", pos="Where the text sits in the frame.", anim="How the text arrives and leaves.",
    ctx="The panel on the right changes to match what you select: a clip shows video tools, an audio chip shows the audio rack, a text chip shows typography and motion.",
)


class Worker(QThread):
    progress = Signal(float)
    done = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn, self._cancel = fn, False

    def cancel(self):
        self._cancel = True

    def run(self):
        self.exc = None
        try:
            self.fn(self.progress.emit, lambda: self._cancel)
            self.done.emit("")
        except InterruptedError:
            self.done.emit("cancelled")
        except Exception as e:      # noqa
            log(traceback.format_exc())
            self.exc = e                     # kept, so the window can say what happened in plain words
            self.done.emit(str(e) or e.__class__.__name__)


def tfmt(s):
    s = int(max(0, s))
    return f"{s // 60:02d}:{s % 60:02d}"


def scrolled(w):
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(4, 4, 8, 14)
    lay.setSpacing(2)
    for x in w:
        lay.addWidget(x)
    lay.addStretch()
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sc.setWidget(host)
    return sc


def row(label, widget, info=None):
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    l.setSpacing(8)
    lb = QLabel(label)
    lb.setFont(T.mono(11, False, 1))
    lb.setWordWrap(True)
    l.addWidget(lb, 1)
    l.addWidget(widget)
    if info:
        l.addWidget(InfoButton(label, info))
    return w


def imread(path):
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def probe(path):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    ok = cap.isOpened() and n > 0
    cap.release()
    if not ok:
        raise IOError(f"Cannot read video: {path}")
    return n / fps


def clip_remap(c, st, in_f):
    """Source-frame offsets for each output frame of a retimed clip (speed / ramp), or None at normal speed."""
    from . import speed as SP
    if SP.is_plain(getattr(c, "speed", 1.0), getattr(c, "ramp", "none")):
        return None
    m = SP.mapping(max(1, int(round(c.length * st.fps))), c.speed, c.ramp)
    keep = m < max(1, st.n - in_f - 1)
    return m[keep] if keep.any() else m[:1]


def plan_from_settings(st, d, look, cl=None, in_f=0, n=0):
    """The ONE place that turns saved controls into a Plan (used by the live preview and by export).

    Stabilization is OPT-IN: with d["stab"] off the geometry is left exactly as filmed, and only the
    creative work (colour, mask, titles, animation, framing) is applied."""
    use_gyro = bool(d.get("gyro")) and st.gyro is not None
    sub = (SUBJ_FOLLOW, SUBJ_CENTER)[d["lock"]] if (st.subj is not None and not use_gyro) else None
    asp = tuple(a_ for a_, on in zip(ASPECTS, d["fr_asp"]) if on) if d["fr_on"] else ()
    if asp and st.centers is None:
        asp = ()
    plan = st.plan(d["smooth"], (MODE_CROP, MODE_KEEP, MODE_FILL)[d["edges"]], level=d["level"], rolling=d["rs"],
                   rs_amount=d["rsa"] / 100, subject=sub, max_zoom=d["mz"] / 100, axes=tuple(d["ax"]),
                   subject_strength=d["ls"] / 100, look=look, look_strength=d["look_s"] / 100, aspects=asp,
                   frame_smooth=0.2 + 1.3 * d["fr_s"] / 100, frame_zoom=d["fr_z"] / 100, use_gyro=use_gyro, ai_fill=bool(d.get("ai_fill")))
    if cl is not None and cl.anim != "none":
        plan.anim = (cl.anim, in_f, n, dict(getattr(cl, "move", {}) or {}))
    if not d.get("stab"):
        plan.corr[:] = 0.0            # leave the picture exactly as it was filmed
        plan.zoom[:] = 1.0
        plan.homs = None
        plan.rs = 0.0
        plan.subject = None
        plan.ai_fill = False
    from .grade import Grade, Mask
    gd = d.get("grade")
    mk = d.get("mask")
    plan.grade = Grade(**gd) if isinstance(gd, dict) else gd
    plan.mask = Mask(**mk) if isinstance(mk, dict) else mk
    lay = d.get("fx_layers")
    if isinstance(lay, list):                 # effect layers (fx_layers.py): the user's effects; "fx" is only the
        from . import fx_layers as FL         # copy written for older versions, so only the look's effects stay here
        lay = FL.clean(lay)
        plan.fx = merge_fx(d.get("fx_look"), None)
        if lay:
            mattes = None
            if FL.needs_matte(lay):
                from . import video_bg as VB
                mattes = VB.load(st.path)
            plan.layers = (lay, in_f, mattes, (n / st.fps) if n else None)
    else:
        plan.fx = merge_fx(d.get("fx_look"), d.get("fx"))
    bg = d.get("bg") or {}
    if bg.get("mode") in ("blur", "colour", "dim", "image"):
        from . import video_bg as VB
        m = VB.load(st.path)
        if m is not None:
            plan.bg = (m, bg["mode"], float(bg.get("amount", 70)), bg.get("colour", "#00b140"), bg.get("image", ""))
    ck = d.get("chroma") or {}
    if ck.get("on"):
        plan.chroma = (dict(ck), in_f, {})
    pp = d.get("pip") or {}
    if pp.get("on") and pp.get("path"):
        plan.pip = (dict(pp), in_f, dict(ck) if ck else None)
    return plan


def merge_fx(look_fx, user_fx):
    """A look's effects plus the user's own Effects sliders (added together, capped at 100)."""
    out = dict(look_fx or {})
    for k, v in (user_fx or {}).items():
        if "." in str(k):                     # an effect setting ("rays.x"): the user's value, as it is
            out[k] = v
        elif k == "grain_size":
            if v:
                out[k] = v
        elif v:
            out[k] = min(100.0, out.get(k, 0.0) + v)
    return {k: v for k, v in out.items() if v or "." in str(k)}


class Main(PhotoMode, GradePanel, StudioMixin, AIMixin, MaxMixin, QWidget):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.setObjectName("root")
        self.setWindowTitle("Steady")
        ic = os.path.join(T.ASSETS, "steady.png")
        if os.path.isfile(ic):
            self.setWindowIcon(QIcon(ic))
        self.resize(1420, 880)
        self.setMinimumSize(1240, 780)
        T.apply(store.get("theme"))
        from .widgets import InfoButton
        InfoButton.SHOW = bool(store.get("help_icons7"))
        motion.set_enabled(store.get("spring") and perf.profile()["springs"])
        self.project = Project()
        self.stabs, self.looks = {}, {}
        self.st = self.cl = None
        self.cur = -1
        self.busy, self._then, self.playing = None, None, False
        self._loading, self._local0, self.look_path, self.centers_asked = False, 0, "", set()
        self.engine = PreviewEngine()
        self.engine.frame.connect(self.on_frame)
        self.engine.failed.connect(self._preview_failed)
        self.prof = perf.profile()
        self.engine.configure(width=min(store.get("preview_w"), self.prof["preview_cap"]))
        self.engine.start()
        self.ptimer = QTimer(self, interval=max(10, int(1000 / self.prof["fps_cap"])))
        self.ptimer.timeout.connect(self.pump)
        self.debounce = QTimer(self, singleShot=True, interval=25)
        self.debounce.timeout.connect(self.replan)
        self.panels = []
        self._build()
        from .toast import Toast
        self.toast = Toast(self)
        from . import recovery
        recovery.attach(self)
        self._home_resume()
        self._studio_init()
        self.apply(DEFAULT)
        self.guide = None
        self.tour = None
        self.set_mode(store.get("mode"))
        self.lock_ui(False)
        from . import shortcuts
        shortcuts.install(self)
        self.sheet = shortcuts.ShortcutSheet(self)
        from .palette import Palette
        self.palette = Palette(self)
        self.pv.zoomChanged.connect(lambda _z: self.refresh_photo(final=True) if self.is_photo() else None)
        self.hours_init()

    # ================================================================= layout
    def gpanel(self, radius=0, shadow=0, pad=14, edges="", level=0):
        g = Panel(radius, pad, edges, level)
        l = QVBoxLayout(g)
        m = shadow + pad
        l.setContentsMargins(m, max(4, m - 4), m, max(4, m - 4))
        l.setSpacing(8)
        self.panels.append(g)
        return g, l

    def _tbtn(self, icon_name, tip, slot):
        """A quiet icon button for the top bar."""
        b = QPushButton()
        b.setObjectName("bar")
        b._icon_name, b._icon_primary = icon_name, False
        b.setIcon(icon(icon_name, T.TEXT, 17))
        b.setIconSize(QSize(17, 17))
        b.setFixedSize(32, 30)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        self._icon_btns = getattr(self, "_icon_btns", [])
        self._icon_btns.append(b)
        return b

    def toggle_bin(self, on=None):
        """The media bin beside the viewer: every file in the project as a picture, drag onto the timeline."""
        on = (not self.bin.isVisible()) if on is None or not isinstance(on, bool) else on
        on = on and self.ip.isVisibleTo(self)
        if self.rail.media_btn.isChecked() != on:
            self.rail.media_btn.setChecked(on)
            return
        self.bin.setVisible(on)
        self.store.set("media_bin", bool(on))
        if on:
            self._bin_sync()
            self._bin_timer.start()
        else:
            self._bin_timer.stop()

    def _bin_sync(self):
        paths = []
        for c in self.project.clusters:
            for tk in c.takes:
                paths.append(getattr(tk, "photo", "") or tk.path)
        self.bin.set_used(paths)

    def _mode_from_bar(self, i):
        mode = M.MODES[i]
        self.store.set("mode", mode)
        self.set_mode(mode)

    def _more_menu(self):
        from PySide6.QtWidgets import QMenu
        from . import version_label as _vl
        m = QMenu(self)
        simple, mx = M.is_simple(getattr(self, "mode", "")), self.is_max()
        batch = (None, None, None) if simple else \
            ("layers", "Batch: apply this edit to a whole folder" if mx else "Batch: stabilise a whole folder", self.batch)
        has = bool(self.project.clusters) and not self.is_photo()
        nq = len([j for j in (getattr(self, "export_queue", None) or []) if j["state"] in ("waiting", "running")])
        for ic, label, slot in (("graduation-cap", "Take the tour", self.open_tutorial),
                                ("folder-open", "Open project", self.load_project),
                                *([("save", "Save project", self.save_project)] if has else []),
                                ("layout-grid", "Templates", self.open_templates),
                                *([batch] if batch[0] else []),
                                (None, None, None),
                                *([("briefcase-business", "Business: brand kits, notes, handover, hours", self.open_business),
                                   ("list-checks", "Export queue" + (f"  ({nq})" if nq else ""), self.open_queue),
                                   ("image", "Save a thumbnail", self.save_thumbnail),
                                   ("package", "Handover pack", lambda: self.open_business(4))] if mx else []),
                                *([(None, None, None)] if mx else []),
                                ("keyboard", "Keyboard shortcuts", self.show_shortcuts),
                                ("refresh-cw", "Check for updates", lambda: self.check_updates(manual=True)),
                                ("gift", "What's new", self.show_whats_new),
                                ("bug", "Report a problem", lambda: __import__("steady.feedback", fromlist=["x"]).report(self)),
                                (None, None, None),
                                ("settings", "Settings", self.open_settings)):
            if ic is None:
                m.addSeparator()
                continue
            a = m.addAction(icon(ic, T.TEXT, 16), i18n.t(label))
            a.triggered.connect(slot)
        m.addSeparator()
        a = m.addAction(i18n.t("Steady") + f" {_vl()}")
        a.setEnabled(False)
        m.exec(self.b_more.mapToGlobal(QPoint(self.b_more.width() - m.sizeHint().width(), self.b_more.height() + 4)))

    def _hbtn(self, text, icon_name, slot, info, primary=False):
        b = QPushButton("  " + text)
        b._icon_name, b._icon_primary = icon_name, primary
        self._icon_btns = getattr(self, "_icon_btns", [])
        self._icon_btns.append(b)
        b.setIcon(icon(icon_name, T.BG if primary else T.TEXT, 16))
        if primary:
            b.setObjectName("primary")
        b.clicked.connect(slot)
        w = QWidget()
        l = QHBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(5)
        l.addWidget(b)
        l.addWidget(InfoButton(text, info))
        return w, b

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        hp, hl = self.gpanel(0, 0, 14, "b", level=1)
        hp.setFixedHeight(52)
        h = QHBoxLayout()
        h.setSpacing(6)
        self.b_back = self._tbtn("arrow-left", "Back to Home  (your edit stays open)", self.go_back)
        self.b_back.hide()
        h.addWidget(self.b_back)
        self.logo = DotLabel("STEADY", cell=2.7, bold=True)
        self.logo.setCursor(Qt.PointingHandCursor)
        from . import version_label as _vl
        self.logo.setToolTip(f"Home  ·  Steady {_vl()}")
        self.logo.installEventFilter(self)
        h.addWidget(self.logo)
        from . import __version__ as _v
        if "-" in _v:                                      # a test version says so, quietly, next to the name
            from . import channel as _ch
            self.beta = QLabel(i18n.t(_ch() or "Beta"))
            self.beta.setObjectName("betaPill")
            self.beta.setStyleSheet(f"QLabel#betaPill {{ color: {T.GREEN}; border: 1px solid {T.GREEN_DIM}; border-radius: 8px;"
                                    f" padding: 1px 7px; font-size: 11px; font-weight: 600; background: {T.SEL}; }}")
            self.beta.setToolTip(i18n.t("This is a test version. More > Report a problem tells us what breaks."))
            h.addSpacing(4)
            h.addWidget(self.beta, 0, Qt.AlignVCenter)
        self.led = Led()                                   # kept for the code that sets it; not shown (Export shows work)
        self.led.hide()
        h.addSpacing(12)
        self.meta = QLabel("")
        self.meta.setObjectName("muted")
        self.meta.setFont(T.mono(12, False, 0))
        h.addWidget(self.meta)
        h.addStretch()
        self.studio_hdr = QWidget()                       # kept for the tour; the tools now live in the rail
        shl = QHBoxLayout(self.studio_hdr)
        shl.setContentsMargins(0, 0, 0, 0)
        shl.setSpacing(8)
        self._studio_header(shl)
        self.studio_hdr.hide()
        # Simple / Pro / Max, right where you work
        self.mode_seg = Segmented([M.LABELS[m] for m in M.MODES], M.index(self.store.get("mode")))
        self.mode_seg.setFixedSize(180, 30)
        self.mode_seg.setToolTip("Simple shows the essentials. Pro shows every editing tool. Max adds tools for "
                                 "client and business work (free for a limited time).")
        self.mode_seg.changed.connect(self._mode_from_bar)
        self.w_mode = self.mode_seg
        h.addWidget(self.mode_seg)
        h.addSpacing(6)
        self.b_undo = self._tbtn("undo-2", "Undo  (Ctrl+Z)", self.undo_any)
        self.b_redo = self._tbtn("redo-2", "Redo  (Ctrl+Shift+Z)", self.redo_any)
        h.addWidget(self.b_undo)
        h.addWidget(self.b_redo)
        self.b_hist = self._tbtn("history", "History: go back several steps at once", self.show_history)
        h.addWidget(self.b_hist)
        h.addSpacing(6)
        self.b_search = QPushButton("Search")
        self.b_search.setObjectName("searchbox")
        self.b_search._icon_name, self.b_search._icon_primary, self.b_search._icon_col = "search", False, "muted"
        self.b_search.setIcon(icon("search", T.MUTED, 15))
        self.b_search.setFixedSize(220, 30)
        self.b_search.setToolTip("Search every tool, look, effect and setting - and run it.  Ctrl+K")
        self.b_search.clicked.connect(self.open_palette)
        self._icon_btns = getattr(self, "_icon_btns", []) + [self.b_search]
        h.addWidget(self.b_search)
        h.addSpacing(2)
        self.b_open = self._tbtn("folder-open", "Open a video, photo or sound  (Ctrl+O)", self.pick_file)
        h.addWidget(self.b_open)
        self.b_more = self._tbtn("ellipsis", "More", self._more_menu)
        h.addWidget(self.b_more)
        self.b_quit = self._tbtn("log-out", "Save and quit", self.save_and_quit)
        self.b_quit.hide()
        h.addWidget(self.b_quit)
        # the old top-bar buttons live on in the More menu (the tour and tests still reach them)
        self.b_tut = QPushButton("Tour")
        self.b_tut.clicked.connect(self.open_tutorial)
        self.b_batch = QPushButton("Batch")
        self.b_batch.clicked.connect(self.batch)
        self.b_set = QPushButton("Settings")
        self.b_set.clicked.connect(self.open_settings)
        for b in (self.b_tut, self.b_batch, self.b_set):
            b.setParent(hp)
            b.hide()
        self.w_batch = QWidget()
        h.addSpacing(8)
        self.go = ProgressButton("Export")
        self.go.setObjectName("primary")
        self.go.setFixedHeight(32)
        self.go.setMinimumWidth(104)
        self.go._icon_name, self.go._icon_primary = "share", True
        self.go.setIcon(icon("share", T.ON, 15))
        self._icon_btns.append(self.go)
        self.go.setEnabled(False)
        self.go.setToolTip("Export the finished video  (Ctrl+E)")
        from PySide6.QtWidgets import QGraphicsDropShadowEffect
        glow = QGraphicsDropShadowEffect(self.go)          # the one green thing on screen glows a little
        gc = QColor(T.GREEN)
        gc.setAlpha(110)
        glow.setColor(gc)
        glow.setBlurRadius(22)
        glow.setOffset(0, 2)
        self.go.setGraphicsEffect(glow)
        self.go.clicked.connect(self.export_clicked)
        self.go_img = QPushButton("Save photo")
        self.go_img.setObjectName("primary")
        self.go_img.setFixedHeight(32)
        self.go_img.setVisible(False)
        self.go_img.clicked.connect(self.export_photo)
        # Simple mode keeps the whole job in one line next to Export: Stabilize -> Before / After -> Export
        self.steps = QWidget()
        sh = QHBoxLayout(self.steps)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(2)
        self.s_stab = QPushButton(i18n.t("Stabilize"))
        self.s_stab.setObjectName("chip")
        self.s_stab.setToolTip(i18n.t("Turn shake removal on and show its settings"))
        self.s_stab.clicked.connect(self._step_stabilize)
        self.s_cmp = QPushButton(i18n.t("Before / After"))
        self.s_cmp.setObjectName("chip")
        self.s_cmp.setCheckable(True)
        self.s_cmp.setToolTip(i18n.t("Show the picture as you filmed it, then click again for your edit  (\\ key: hold)"))
        self.s_cmp.clicked.connect(lambda on: self._set_orig_lock(on))
        self._step_arrows = []
        for wdg in (self.s_stab, None, self.s_cmp, None):
            if wdg is None:
                from .widgets import StepArrow
                a = StepArrow()
                self._step_arrows.append(a)
                sh.addWidget(a)
            else:
                wdg.setFixedHeight(32)
                sh.addWidget(wdg)
        sh.addSpacing(2)
        self.steps.hide()
        h.addWidget(self.steps)
        h.addWidget(self.go)
        h.addWidget(self.go_img)
        hl.addLayout(h)
        root.addWidget(hp)
        from .update_ui import UpdateBar
        self.update_bar = UpdateBar(self)
        root.addWidget(self.update_bar)

        body_ = QHBoxLayout()
        body_.setSpacing(0)
        self.rail = ToolRail()
        self.rail.picked.connect(self.rail_picked)
        self.rail.set_enabled(False)
        body_.addWidget(self.rail)
        from .mediabin import MediaBin
        self.bin = MediaBin()
        self.bin.addRequested.connect(lambda pth: self.show_audio_studio(pth) if self.kind_of(pth) == "audio"
                                      else self.on_files([pth], -1))
        self.bin.hide()
        self.rail.mediaToggled.connect(self.toggle_bin)
        body_.addWidget(self.bin)
        self._bin_timer = QTimer(self, interval=700)
        self._bin_timer.timeout.connect(self._bin_sync)
        left = QVBoxLayout()
        left.setSpacing(0)
        prow = QHBoxLayout()
        prow.setContentsMargins(8, 8, 4, 4)
        self.pv = Preview()
        self.pv.clicked.connect(self.pick_file)
        self.pv.dropped.connect(lambda ps: self.open_paths(ps, "editor"))
        self.pv.shapeChanged.connect(self.shape_changed)
        self.pv.maskMoved.connect(self._mask_moved)
        self.pv.picked.connect(self._photo_picked)
        self.pv.cropChanged.connect(self._photo_crop_changed)
        self.pv.painted.connect(self._photo_painted)
        self.pv.paintEnd.connect(self._photo_paint_end)
        self.pv.textPicked.connect(self._text_picked_on_video)
        self.pv.textEditStart.connect(self.push_undo)
        self.pv.textEdited.connect(self._text_edited_on_video)
        self.pv.textOpen.connect(self._text_open_on_video)
        from .livescope import LiveScope
        self.scope = LiveScope(self.pv)                 # what Steady sees while it analyses
        from .loader import MediaLoader
        self.loader = MediaLoader(self.pv, area=self.pv._area)     # READING FOOTAGE / DEVELOPING
        self.comp = CompanionColumn()
        self.comp.hide()
        prow.addWidget(self.pv, 1)
        prow.addWidget(self.comp)
        pv_host = QWidget()
        pv_host.setLayout(prow)
        self.home = Home(self.store)
        self.home.openFile.connect(self.pick_file)
        self.home.openPhoto.connect(self.pick_photo)
        self.home.openAudio.connect(self.pick_audio)
        self.home.searchFor.connect(self.search_for)
        self.home.aiPick.connect(self.home_ai)
        self.home.openPath.connect(lambda pth: self.open_paths([pth], "home"))
        self.home.openPaths.connect(lambda ps: self.open_paths(ps, "home"))
        self.home.tutorial.connect(self.open_tutorial)
        self.home.batchFolder.connect(self.batch)
        self.home.openTemplates.connect(self.open_templates)
        self.home.resumeEdit.connect(self.resume_or_continue)
        self.home.showGuide.connect(self.start_guide)
        self.home.showShortcuts.connect(self.show_shortcuts)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.home)
        self.stack.addWidget(pv_host)
        from .audio_studio import AudioStudio
        self.audio_studio = AudioStudio(self.store)
        self.audio_studio.back.connect(self._studio_back)
        self.audio_studio.useInVideo.connect(self._studio_use)
        self.stack.addWidget(self.audio_studio)
        left.addWidget(self.stack, 1)

        tp, tl_ = self.gpanel(0, 0, 14, "t", level=1)
        tr = QHBoxLayout()
        tr.setSpacing(12)
        self.playbtn = QPushButton()
        self.playbtn.setObjectName("play")
        self.playbtn.setIcon(icon("play", T.ON, 20))
        self.playbtn.clicked.connect(self.toggle_play)
        self.clock = DotLabel("00:00", cell=3.0, min_chars=5)
        self.tl = TickSlider(0, 1, 0, ticks=120, major=10, height=38)
        self.tl.valueChanged.connect(self.seek_local)
        self.fcount = QLabel("")
        self.fcount.setObjectName("faint")
        self.fcount.setToolTip("Frame")
        self.fcount.setFont(T.mono(11, False, 0))
        for w in (self.playbtn, self.clock):
            tr.addWidget(w)
        tr.addWidget(self.tl, 1)
        self.fcount.hide()                                 # the clock already says where you are
        self.b_orig = QPushButton("  Before")
        self.b_orig.setObjectName("orig")
        self.b_orig.setIcon(icon("eye", T.MUTED, 16))
        self.b_orig.setToolTip("Hold to see the picture before your changes (or press \\). Click to lock it on.")
        self.b_orig.setFixedHeight(30)
        self.b_orig.pressed.connect(self._orig_pressed)
        self.b_orig.released.connect(self._orig_released)
        self._orig_lock = False
        self._tr, self._tr_orig_i = tr, tr.count()
        tr.addWidget(self.b_orig)
        tr.addWidget(InfoButton("Original", "Hold Before (or the \\ key) to see the picture before your changes. A quick click locks it on until you click again."))
        tr.addWidget(InfoButton("Playback", INFO["play"]))
        tl_.addLayout(tr)
        tbar = AdaptiveRow(8)
        tb = tbar.lay
        for txt, slot, info, ic in (("Clip", self.add_clip, INFO["addclip"], "plus"),
                                    ("Take", self.add_take, INFO["addtake"], "layers"),
                                    ("Title", self.add_text, INFO["addtext"], "type"),
                                    ("Captions", self.make_captions, "Auto captions: Steady listens to the clip on this "
                                     "computer and writes what is said as timed captions you can restyle.", "captions"),
                                    ("Music", self.open_music, "Steady's own music under the whole video (free to use "
                                     "anywhere), sound effects, and Cut to the beat.", "music"),
                                    ("Templates", self.open_templates, "A whole look in one click: colour, motion, titles "
                                     "and music for a kind of video.", "layout-grid")):
            b = FitButton(txt)
            b.setObjectName("tool")
            b._icon_name, b._icon_primary = ic, False
            b.setIcon(icon(ic, T.TEXT, 15))
            self._icon_btns = getattr(self, "_icon_btns", []) + [b]
            b.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            b.setFixedHeight(28)
            b.clicked.connect(slot)
            if txt == "Captions":
                self.b_captions = b
            if txt == "Take":                          # alternate takes are a Pro idea
                self.b_take = b
            tb.addWidget(b)
            tb.addWidget(InfoButton(txt, info))
        self._studio_toolbar(tb)
        tb.addStretch(1)                               # the old hint line lives in the timeline's tooltip now
        tb.addWidget(InfoButton("Timeline", INFO["timeline"]))
        tl_.addWidget(tbar)
        self.tlw = Timeline(self.project)
        self.tlw.setToolTip(i18n.t("Drag clips to move them, hover an edge to trim. Alt+Up/Down swaps the take."))
        self.tlw.selected.connect(self.on_selected)
        self.tlw.beforeEdit.connect(self.push_undo)
        self.tlw.edited.connect(self.on_edited)
        self.tlw.seek.connect(self.on_seek)
        self.tlw.files.connect(self.on_files)
        tl_.addWidget(self.tlw)
        tp.setFixedHeight(292)
        left.addWidget(tp)
        self.strip = PhotoStrip()                      # the photo workspace's filmstrip (replaces the timeline)
        self.strip.picked.connect(self.strip_pick)
        self.strip.addRequested.connect(self.add_clip)
        self.strip_w = Panel()                         # strip + the ORIGINAL button, which moves here for photos
        sr = QHBoxLayout(self.strip_w)
        sr.setContentsMargins(0, 0, 14, 0)
        sr.setSpacing(10)
        sr.addWidget(self.strip, 1)
        self.strip_btns = QVBoxLayout()
        self.strip_btns.setContentsMargins(0, 18, 0, 0)
        self.strip_btns.addStretch()
        sr.addLayout(self.strip_btns)
        self.strip_w.hide()
        left.addWidget(self.strip_w)
        body_.addLayout(left, 1)

        ip, il = self.gpanel(0, 0, 14, "l", level=1)
        ip.setFixedWidth(450)
        ch = QHBoxLayout()
        self.ctx = QLabel("NOTHING SELECTED")
        self.ctx.setStyleSheet(f"color:{T.TEXT}; font-size: 13px; font-weight: 600;")
        ch.addWidget(self.ctx)
        ch.addStretch()
        ch.addWidget(InfoButton("Context panel", INFO["ctx"]))
        il.addLayout(ch)
        il.addWidget(hairline())
        from .guide import GuideCard                       # Simple mode: the guided steps, above the page
        self.guidecard = GuideCard()
        self.guidecard.action.connect(self.guide_action)
        self.guidecard.stepChanged.connect(self.guide_step)
        self.guidecard.hide()
        il.addWidget(self.guidecard)
        self.morph = MorphStack()
        self.ix_video = self.morph.add(self._video_panel())
        ainfo = dict(gain=INFO["gain"], fade=INFO["fade"], mute=INFO["mute"], norm=INFO["norm"])
        self.audio_p = AudioPanel(ainfo)
        self.audio_p.changed.connect(lambda: self.tlw.update())
        self.audio_p.openStudio.connect(self.edit_clip_audio)
        self.ix_audio = self.morph.add(scrolled([self.audio_p]))
        self.text_p = TextPanel(dict(text=INFO["text"], pos=INFO["pos"], anim=INFO["anim"]))
        self.text_p.changed.connect(self.on_text_edit)
        self.text_p.set_store(self.store)
        self.text_p.applyAll.connect(self._text_style_to_all)
        self.text_p.pinRequest.connect(self.pin_text)
        self.text_p.captionStyle.connect(self.caption_style)
        self.ix_text = self.morph.add(scrolled([self.text_p]))
        self.ix_photo = self.morph.add(scrolled([self._photo_init()]))
        self.proj_p = ProjectPanel()
        self.proj_p.addText.connect(self.add_text)
        self.ix_none = self.morph.add(self.proj_p)
        self._studio_contexts()
        self._ai_init()
        il.addWidget(self.morph, 1)
        il.addWidget(hairline())
        self.status = Ticker("DROP A VIDEO TO START")
        self.status.setFont(T.mono(10, False, 1))
        self.status.setObjectName("muted")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        il.addWidget(self.status)
        il.addWidget(self.bar)
        body_.addWidget(ip)
        root.addLayout(body_, 1)
        self.ip, self.tp = ip, tp
        self.proj_p.addClip.connect(self.add_clip)
        self.morph.switch(self.ix_none)
        self._editor_chrome(False)

    SIMPLE_HIDE = ("Gyro",)            # the AI page opens the rest in both modes

    def set_mode(self, mode):
        """Simple hides the advanced pages; Pro shows every editing tool; Max adds the Business tools (modes.py)."""
        mode = M.norm(mode)
        self.mode = mode
        simple = M.is_simple(mode)
        if hasattr(self, "mode_seg") and self.mode_seg.index() != M.index(mode):
            self.mode_seg.setIndex(M.index(mode))
        if hasattr(self, "tlw"):
            self.tlw.set_headers(not simple)
        for b in getattr(self, "studio_btns", []):
            b.setVisible(not simple)
        if hasattr(self, "b_take"):
            self.b_take.setVisible(not simple)
        if hasattr(self, "b_hist"):
            self.b_hist.setVisible(not simple)
        if hasattr(self, "rail"):
            self.rail.set_mode(mode)
        if hasattr(self, "home"):
            self.home.set_mode(mode)
        if getattr(self, "_ctx_kind", "") == "ai" and self.cl is not None:
            self.ai_open()                                     # Simple shows fewer AI cards: rebuild the page
        self._sync_steps()
        if getattr(self, "accs", None):
            page = getattr(self, "_page", "Looks & colour")
            if simple and any(k.lower() in page.lower() for k in self.SIMPLE_HIDE):
                page = "Looks & colour"
            self.show_page(page)
            kind = getattr(self, "_ctx_kind", "")
            if kind in ("text", "audio") and hasattr(self, "rail"):    # a title or a sound stays in front
                self.rail.select("text" if kind == "text" else "clip")

    def start_guide(self, resume=False):
        """The guided tour (steady/tour.py). It opens sample files, so ask before closing a real project."""
        from .tour import SAMPLE_PHOTO, SAMPLE_VIDEO, Tour, build_steps
        if getattr(self, "tour", None) is not None:
            return
        cur = self.cl.take.path if self.cl is not None else ""
        if cur and cur not in (SAMPLE_VIDEO, SAMPLE_PHOTO) and self.project.clusters:
            if QMessageBox.question(self, "Tour", "The tour opens sample files, so your current project will be closed "
                                    "(save it first if you want to keep it). Start the tour?") != QMessageBox.Yes:
                return
        start = int(self.store.get("tour_step") or 0) if resume else 0
        back = self.mode
        if M.is_simple(back):                              # the tour walks the full editor; Simple comes back after
            self.set_mode("pro")
        self.tour = Tour(self, build_steps(self), start)
        self.tour.finished.connect(lambda: (setattr(self, "tour", None), self.set_mode(back) if M.is_simple(back) else None))

    def _guide_done(self):
        self.guide = None
        self.store.set("guide_done", True)

    def refresh_icons(self):
        """Icons are rasterised with a colour, so they must be redrawn when the theme changes."""
        for b in getattr(self, "_icon_btns", []):
            col = T.ON if b._icon_primary else (T.MUTED if getattr(b, "_icon_col", "") == "muted" else T.TEXT)
            b.setIcon(icon(b._icon_name, col, 16))
        self.playbtn.setIcon(icon("pause" if self.playing else "play", T.ON, 20))
        self.b_orig.setIcon(icon("eye", T.GREEN if self._orig_lock else T.MUTED, 16))

    RAIL_ACC = {"stabilize": "Stabilize", "subject": "Subject", "colour": "Looks & colour", "fx": "Effects", "vibe": "Clone vibe",
                "frame": "Framing", "output": "Output", "clip": "Clip"}
    # the inspector shows ONE page at a time (picked on the rail); a page can carry extra sections under it
    PAGE_EXTRA = {"Stabilize": ("Gyro + AI fill",)}

    def rail_picked(self, key):
        """One click on the rail = open that activity and put the inspector on it."""
        if key == "business":
            return self.open_business()
        self.rail.select(key)
        if key == "ai":
            return self.ai_open()
        if key == "text":
            if self.project.texts:
                self.tlw.select("text", len(self.project.texts) - 1)
                self.set_context("text", len(self.project.texts) - 1)
            else:
                self.add_text()
            return
        if key == "transcript":
            return self.open_transcript()
        if key == "manifest":
            return self.open_manifest()
        if key == "branch":
            return self.open_multiverse()
        if key == "pacing":
            return self.b_pace.click()
        if self.is_photo() and key in ("colour", "fx", "frame"):
            self.tlw.select("video", self.cur)
            self.set_context("video", self.cur)
            if key == "frame":
                self.photo_p.b_crop.setChecked(True)
            else:                               # the photo editor's own LOOKS / EFFECTS tab
                from .photo_panel import TABS
                self.photo_p.show_tab(TABS.index("LOOKS" if key == "colour" else "FX"))
            return
        title = self.RAIL_ACC.get(key)
        if title is None:
            return
        if self._ctx_kind != "video" and self.cl is not None:
            self.tlw.select("video", self.cur)
            self.set_context("video", self.cur)
        for i, a in enumerate(self.accs):
            if a.title.lower() == title.lower():
                self.open_acc(i)
                break

    def open_acc(self, i):
        """Show section i as the inspector's page: only it (plus its extra sections) is visible, scrolled to the top."""
        main = self.accs[i]
        extra = self.PAGE_EXTRA.get(main.title, ())
        changed = getattr(self, "_page", None) != main.title
        self._page = main.title
        simple = M.is_simple(getattr(self, "mode", "simple"))
        for a in self.accs:
            adv = any(k.lower() in a.title.lower() for k in self.SIMPLE_HIDE)
            show = a is main or (a.title in extra and not (simple and adv))
            a.setVisible(show)
            a.set_page(a is main)
            if show and a is not main and a.open:
                a.toggle()
        key = next((k for k, t in self.RAIL_ACC.items() if t == main.title), None)
        if key and hasattr(self, "rail"):
            self.rail.select(key)
        sc = self.morph.items[self.ix_video].findChild(QScrollArea)
        if sc is not None:
            QTimer.singleShot(0, lambda: sc.verticalScrollBar().setValue(0))
        if changed and main.isVisible():                 # the page name lights up, the controls fade in under it
            QTimer.singleShot(0, main.page_title.reveal)
            from .widgets import fade_in
            fade_in(main.wrap, 200)

    def show_page(self, title):
        for i, a in enumerate(self.accs):
            if a.title.lower() == title.lower():
                self.open_acc(i)
                return

    def _stab_toggled(self, on):
        """Everything under Stabilize is dead until the user asks for stabilization."""
        QTimer.singleShot(0, self._sync_steps)
        for w in getattr(self, "_stab_widgets", []):
            w.setEnabled(bool(on))
        self.stab_hint.setText("Shake removal is on. Drag Smoothness, or press Auto-Tune to have Steady measure this clip."
                               if on else
                               "Your video is shown exactly as you filmed it. Turn this on to remove the shake.")
        if hasattr(self, "rsa"):
            self.rsa.setEnabled(bool(on) and self.rs.isChecked())
        self.touch()

    def _mask_moved(self, cx, cy):
        if self._fx_route_moved(cx, cy):          # an open effect's area or point, not the colour mask
            return
        if self.cl is None:
            return
        g, m = self._cur_grade()
        m.cx, m.cy = float(cx), float(cy)
        self._store_grade(g, m)
        self.touch()

    def _editor_chrome(self, on):
        """Home is full-bleed: the rail, inspector and timeline only exist once something is loaded."""
        QTimer.singleShot(0, self._sync_steps)
        for w in (self.ip, self.meta, self.mode_seg, self.b_undo, self.b_redo, self.go, self.b_back, self.b_quit):
            w.setVisible(on)
        self.go_img.setVisible(bool(on and self.cl is not None and getattr(self.cl.take, "photo", "")))
        pal = self.__dict__.get("palette")                # (QWidget.palette() is a method until the search box exists)
        if not on and pal is not None and pal.isVisible():
            pal.hide()
        self.rail.setVisible(on)
        self.rail.set_enabled(on)
        if not on:
            self.bin.hide()
            self._bin_timer.stop()
        elif self.store.get("media_bin") and not self.bin.isVisible():
            QTimer.singleShot(0, lambda: self.toggle_bin(True))
        self._workspace()
        if not on:
            self.tp.hide()
            self.strip_w.hide()

    def photo_workspace(self):
        """True when every clip in the project is a photo - then the timeline gives way to the filmstrip."""
        cl = self.project.clusters
        return bool(cl) and all(getattr(c.take, "photo", "") for c in cl)

    def _workspace(self):
        QTimer.singleShot(0, self._sync_steps)
        photo = self.photo_workspace()
        self.tp.setVisible(not photo)
        self.strip_w.setVisible(photo)
        if photo:
            self.strip.set_items([(c.take.photo, c.take.label) for c in self.project.clusters], self.cur)
            if self.b_orig.parentWidget() is not self.strip_w:
                self.strip_btns.insertWidget(0, self.b_orig)
        elif self.b_orig.parentWidget() is self.strip_w:
            self._tr.insertWidget(self._tr_orig_i, self.b_orig)
        for w in (self.playbtn, self.clock, self.tl):
            w.setVisible(not photo)
        self.go.setVisible(not photo and self.ip.isVisibleTo(self))   # photos save as photos; Home has no export
        self.go_img.setObjectName("primary")
        self.go_img.style().unpolish(self.go_img)
        self.go_img.style().polish(self.go_img)

    def strip_pick(self, i):
        if 0 <= i < len(self.project.clusters) and not self.busy:
            self.tlw.select("video", i)
            self.on_selected("video", i)
            self.strip.set_current(i)

    def eventFilter(self, obj, e):
        if obj is getattr(self, "logo", None) and e.type() == QEvent.MouseButtonRelease and not self.busy:
            if self.stack.currentIndex() in (1, 2):
                self.go_home()
            elif self.project.clusters:
                self.resume_edit()
            return True
        return super().eventFilter(obj, e)

    def show_audio_studio(self, path, for_clip=None, then=None):
        """The Audio studio, full window (Home's "Open audio", or a clip's "Edit in Audio studio"). It opens at
        once with the LISTENING loader while the sound decodes; then(ok) runs when the sound is in."""
        self.stop_play()
        was = self.stack.currentIndex()
        from .widgets import crossfade
        crossfade(self, lambda: (self.stack.setCurrentIndex(2), self._editor_chrome(False)), 260)
        self.audio_studio.setFocus()

        def done(ok):
            if not ok and self.stack.currentIndex() == 2:      # nothing to show: back where we came from
                self.stack.setCurrentIndex(was)
                self._editor_chrome(was == 1)
            if then:
                then(ok)
        self.audio_studio.open_async(path, for_clip, done)

    def edit_clip_audio(self):
        if self.cl is None or self.busy or self.st is None:
            return
        self.show_audio_studio(self.st.path, for_clip=self.cur)

    def pin_text(self):
        """Pin the selected title to whatever is under it right now; it follows that spot (pin.py)."""
        from . import pin as PIN
        it = self.text_p.it
        if it is None or not self.ready() or self.busy:
            return
        if self.is_photo():
            self.say("PIN WORKS ON VIDEO CLIPS")
            return
        c, st = self.cl, self.st
        t_now = c.start + self.tl.value() / st.fps
        if not (it.start <= t_now < it.start + it.dur):
            self.say("MOVE THE PLAYHEAD INTO THE TITLE FIRST")
            return
        t0, t1 = max(it.start, c.start), min(it.start + it.dur, c.end)
        rm = getattr(self, "_remap", None)

        def src_of(t):
            k = (t - c.start) * st.fps
            return self._in_f + (float(np.interp(k, np.arange(len(rm)), rm)) if rm is not None else k)
        ia, i0, i1 = int(round(src_of(t_now))), int(src_of(t0)), int(math.ceil(src_of(t1))) + 1
        dx, dy, _r, _s = PIN.at(it, t_now)
        nx, ny = min(0.98, max(0.02, it.x + dx)), min(0.98, max(0.02, it.y + dy))
        radius = min(0.15, max(0.045, it.size * 0.9))
        plan = getattr(st, "plan_", None)
        res = {}

        def job(pr, cancel):
            res.update(PIN.track(st, plan, ia, i0, i1, nx, ny, radius, pr, cancel))

        def done():
            if not res:
                return
            fr = np.asarray(res["frames"], np.float64) - self._in_f
            ks = np.interp(fr, rm, np.arange(len(rm))) if rm is not None else fr
            self.push_undo()
            it.x, it.y = nx, ny
            it.pin = dict(t=[round(c.start + k / st.fps, 4) for k in ks], dx=res["dx"], dy=res["dy"], rot=res["rot"], sc=res["sc"],
                          follow="all" if self.text_p.pin_follow.isChecked() else "move")
            self.text_p.load(it)
            self.pv.update()
            self.say("PINNED  -  PLAY TO SEE IT FOLLOW")
        self.start("pin", job, "PINNING", then=done)

    def check_updates(self, manual=False, report=None):
        if manual and report is None:                       # from the menu: answer with a toast
            def report(msg):
                ok = any(w in msg for w in ("latest", i18n.t("You have the latest version")))
                self.toast.say(msg, "done" if ok else "info")
        self.update_bar.check(manual, report)

    def show_whats_new(self):
        from .whatsnew import WhatsNew
        WhatsNew(self).exec()

    def _studio_back(self):
        if self.audio_studio.for_clip is not None and self.project.clusters:
            self.resume_edit()
        else:
            self.go_home()

    def _studio_use(self, path):
        i = self.audio_studio.for_clip
        if i is not None and 0 <= i < len(self.project.clusters):
            self.push_undo()
            self.project.clusters[i].audio.replace = path
            self.resume_edit()
            self.audio_p.load(self.project.clusters[i].audio)
            self.say("CLIP SOUND REPLACED")

    def go_back(self):
        """Back: from a tool page to the editor, from the editor to Home (the edit stays open to resume)."""
        if self.busy:
            return
        win = getattr(self, "_tool_win", None)
        if win is not None and win.isVisible():
            win.close()
            return
        if self.stack.currentIndex() == 2 and self.project.clusters:
            self.resume_edit()
            return
        self.go_home()

    def save_and_quit(self):
        """Save the project (to its file, or ask where the first time) and close Steady."""
        if self.busy and self.busy in ("export", "batch"):
            if QMessageBox.question(self, i18n.t("Save and quit"),
                                    i18n.t("An export is still running. Stop it and quit?")) != QMessageBox.Yes:
                return
            self.worker.cancel()
        if self.project.clusters and not self.is_photo():
            if not self.save_project(quiet=True):
                return
        from PySide6.QtWidgets import QApplication
        QApplication.instance().quit()

    def go_home(self):
        self.stop_play()
        self._home_resume()
        self.home.refresh()
        from .widgets import crossfade
        crossfade(self, lambda: (self.stack.setCurrentIndex(0), self._editor_chrome(False)), 260)

    def _home_resume(self):
        """Home's first link: back to the open edit, or continue the project from last time."""
        from . import recovery
        if self.project.clusters:
            self.home.set_resume(True, "Resume your edit", "back to the project you just closed")
        elif os.path.isfile(recovery.LAST):
            self.home.set_resume(True, "Continue where you left off", recovery.last_name())
        else:
            self.home.set_resume(False)

    def resume_or_continue(self):
        from . import recovery
        if self.project.clusters:
            self.resume_edit()
        elif os.path.isfile(recovery.LAST):
            self.restore_session(recovery.LAST)

    def resume_edit(self):
        from .widgets import crossfade
        crossfade(self, lambda: (self.stack.setCurrentIndex(1), self._editor_chrome(True)), 260)

    def _acc(self, num, title, widgets, info=None, open_=False):
        return Accordion(num, title, body(widgets), info, open_)

    def _video_panel(self):
        # ---- stabilize
        grid = QGridLayout()
        grid.setSpacing(8)
        self.tiles = []
        for k, name in enumerate(PRESETS):
            t = Tile(TILE_ICON[name], name, size=(112, 74))
            t.clicked.connect(lambda _=False, n=name: self.sm.setValue(PRESETS[n]))
            grid.addWidget(t, k // 3, k % 3)
            self.tiles.append((name, t))
        gw = QWidget()
        gw.setLayout(grid)
        self.smv = DotLabel("55", cell=2.6, min_chars=3, color="")
        self.smv.live = "55"
        self.auto = QPushButton("AUTO-TUNE")
        self.auto.setEnabled(False)
        self.auto.setFixedHeight(26)
        self.auto.clicked.connect(self.autotune)
        rt = QWidget()
        l = QHBoxLayout(rt)
        l.setContentsMargins(0, 0, 0, 0)
        l.addWidget(self.smv)
        l.addWidget(self.auto)
        self.sm = TickSlider(0, 100, 55, ticks=50, major=5)
        self.sm.valueChanged.connect(self.smooth_moved)
        self.edges = Segmented(["CROP", "KEEP", "FILL"])
        self.edges.changed.connect(self.edges_changed)
        self.ehint = QLabel(EDGE_HINT[0])
        self.ehint.setObjectName("muted")
        self.ehint.setWordWrap(True)
        self.ehint.setFont(T.mono(10))
        self.ax = [Toggle(True), Toggle(True), Toggle(True)]
        self.level, self.rs = Toggle(False), Toggle(False)
        self.rsa = TickSlider(0, 100, 60, ticks=20, major=5, height=28)
        self.mzv = DotLabel("160", cell=2.6, min_chars=3, color="")
        self.mzv.live = "160"
        self.mz = TickSlider(100, 200, 160, ticks=20, major=5, height=32)
        self.mz.valueChanged.connect(lambda v: self.mzv.setText(str(v)))
        for w in (*self.ax, self.level, self.rs):
            w.toggled.connect(self.touch)
        for w in (self.rsa, self.mz):
            w.valueChanged.connect(self.touch)
        self.rs.toggled.connect(lambda on: self.rsa.setEnabled(on))
        self.stab_on = Toggle(False)
        self.stab_on.toggled.connect(self._stab_toggled)
        self.stab_hint = QLabel("Your video is shown exactly as you filmed it. Turn this on to remove the shake.")
        self.stab_hint.setObjectName("muted")
        self.stab_hint.setWordWrap(True)
        self.stab_hint.setFont(T.mono(10))
        s_stab = [row("Stabilize this clip", self.stab_on, INFO["stab_on"]), self.stab_hint,
                  section("Footage type", INFO["footage"]), gw, section("Smoothness", INFO["smooth"], rt), self.sm,
                  section("Edges", INFO["edges"]), self.edges, self.ehint, section("Axes", INFO["axes"]),
                  row("Horizontal", self.ax[0]), row("Vertical", self.ax[1]), row("Roll / tilt", self.ax[2]),
                  row("Level horizon", self.level, INFO["level"]), row("Fix wobble", self.rs, INFO["rs"]),
                  row("Wobble strength", QWidget(), INFO["wobble"]), self.rsa, section("Max zoom %", INFO["zoom"], self.mzv), self.mz]
        self._stab_widgets = [gw, self.sm, self.edges, *self.ax, self.level, self.rs, self.rsa, self.mz, rt]
        self._stab_toggled(False)
        # ---- subject
        self.tools = {}
        tr = QHBoxLayout()
        tr.setSpacing(8)
        for name in ("box", "ellipse", "lasso", "brush"):
            t = Tile("tool_" + name, name.capitalize(), size=(80, 60))
            t.clicked.connect(lambda _=False, n=name: self.tool_clicked(n))
            self.tools[name] = t
            tr.addWidget(t)
        tw = QWidget()
        tw.setLayout(tr)
        self.thint = QLabel("Pause on a frame where the subject is clear, then pick a tool.")
        self.thint.setObjectName("muted")
        self.thint.setWordWrap(True)
        self.thint.setFont(T.mono(10))
        self.b_track = QPushButton("TRACK SUBJECT")
        self.b_track.setObjectName("primary")
        self.b_track.setEnabled(False)
        self.b_track.clicked.connect(self.track)
        self.b_clear = QPushButton("CLEAR")
        self.b_clear.clicked.connect(self.clear_subject)
        br = QHBoxLayout()
        br.addWidget(self.b_track, 1)
        br.addWidget(self.b_clear)
        br.addWidget(InfoButton("Track", INFO["track"]))
        bw = QWidget()
        bw.setLayout(br)
        self.sstat = QLabel("NO SUBJECT")
        self.sstat.setFont(T.mono(10, True, 1))
        self.lock = Segmented(["FOLLOW", "CENTER"])
        self.lock.changed.connect(self.touch)
        self.lsv = DotLabel("100", cell=2.6, min_chars=3, color="")
        self.lsv.live = "100"
        self.ls = TickSlider(0, 100, 100, ticks=20, major=5, height=32)
        self.ls.valueChanged.connect(lambda v: (self.lsv.setText(str(v)), self.touch()))
        s_sub = [section("Selection tool", INFO["tool"]), tw, self.thint, bw, self.sstat, section("Lock mode", INFO["lock"]), self.lock,
                 section("Lock strength", INFO["strength"], self.lsv), self.ls]
        # ---- clone vibe
        self.b_ref = FitButton("UPLOAD REFERENCE IMAGE")
        self.b_ref.clicked.connect(self.upload_ref)
        self.b_ref_x = FitButton("REMOVE")
        self.b_ref_x.clicked.connect(self.remove_ref)
        self.thumb = QLabel()
        self.thumb.setFixedSize(136, 76)
        self.thumb.setStyleSheet(f"border:1px solid {T.LINE2};")
        self.thumb.setAlignment(Qt.AlignCenter)
        rr = QHBoxLayout()
        rr.setSpacing(8)
        rr.addWidget(self.thumb)
        col = QVBoxLayout()
        col.addWidget(self.b_ref)
        col.addWidget(self.b_ref_x)
        rr.addLayout(col, 1)
        rw = QWidget()
        rw.setLayout(rr)
        self.lstat = QLabel("NO REFERENCE")
        self.lstat.setObjectName("muted")
        self.lstat.setFont(T.mono(10, True, 1))
        self.ls_s = TickSlider(0, 100, 85, ticks=20, major=5, height=30)
        self.ls_g = TickSlider(0, 100, 50, ticks=20, major=5, height=30)
        self.ls_k = TickSlider(0, 100, 85, ticks=20, major=5, height=30)
        for w in (self.ls_s, self.ls_g, self.ls_k):
            w.valueChanged.connect(self.touch)
        s_look = [section("Reference", INFO["look"]), rw, self.lstat, section("Strength", INFO["look_s"]), self.ls_s,
                  section("Light geometry", INFO["look_g"]), self.ls_g, section("Skin protection", INFO["look_k"]), self.ls_k]
        # ---- multi-aspect framing
        self.fr_on = Toggle(False)
        self.fr_on.toggled.connect(self.framing_toggled)
        self.fr_asp = [Toggle(True), Toggle(True), Toggle(False)]
        for t in self.fr_asp:
            t.toggled.connect(self.touch)
        self.fr_s = TickSlider(0, 100, 50, ticks=20, major=5, height=30)
        self.fr_z = TickSlider(100, 160, 100, ticks=12, major=3, height=30)
        for w in (self.fr_s, self.fr_z):
            w.valueChanged.connect(self.touch)
        self.fstat = QLabel("OFF")
        self.fstat.setObjectName("muted")
        self.fstat.setFont(T.mono(10, True, 1))
        s_fr = [row("Live companion formats", self.fr_on, INFO["frame"]), row("9:16  TikTok / Shorts", self.fr_asp[0]),
                row("1:1  Square feed", self.fr_asp[1]), row("16:9  Wide", self.fr_asp[2]), section("Glide smoothness", INFO["frame_s"]),
                self.fr_s, section("Tighten", INFO["frame_z"]), self.fr_z, self.fstat]
        # ---- output
        self.up = Segmented(["Off", "1.5×", "2×"])
        self.up.changed.connect(self.upscale_changed)
        self.eng = Segmented(["PHOTO", "ANIMATION"], 0 if self.store.get("ai_engine") == "photo" else 1)
        self.eng.changed.connect(lambda i: self.store.set("ai_engine", ("photo", "animation")[i]))
        self.ores = QLabel("Output size")
        self.ores.setFont(T.mono(11, True, 1))
        self.unote = QLabel("")
        self.unote.setObjectName("muted")
        self.unote.setWordWrap(True)
        self.unote.setFont(T.mono(10))
        self.b_dl = FitButton("GET THE HEAVIER X4PLUS MODEL  (45 MB, OPTIONAL)")
        self.b_dl.clicked.connect(self.download_ai)
        self.refresh_ai()
        self.qual = Segmented([q.capitalize() for q in QUALITIES], QUALITIES.index(self.store.get("quality")))
        self.qual.changed.connect(lambda i: self.store.set("quality", QUALITIES[i]))
        s_out = [section("AI upscale", INFO["upscale"]), self.up, section("Model", INFO["engine"]), self.eng, self.ores, self.unote, self.b_dl,
                 section("Export quality", INFO["quality"]), self.qual]
        s_col = self._grade_widgets(section, row)
        s_fx = self._fx_widgets(section, row)
        self.accs = [self._acc(1, "Stabilize", s_stab, None, True), self._acc(2, "Subject", s_sub),
                     self._acc(3, "Looks & colour", s_col, INFO["colour"]),
                     self._acc(4, "Effects", s_fx, "Film grain, halation, light leaks, mist, VHS, glitch and more."),
                     self._acc(5, "Clone vibe", s_look, INFO["look"]),
                     self._acc(6, "Framing", s_fr, INFO["frame"]),
                     self._acc(7, "Output", s_out)] + self._studio_accs()
        self._page = "Looks & colour"
        return scrolled(self.accs)

    # ================================================================ state
    def ready(self):
        return self.st is not None and self.st.motion is not None and self.cl is not None

    def _led(self):
        if hasattr(self, "led"):
            self.led.set_state("busy" if self.busy else ("ready" if self.ready() else "idle"))

    def lock_ui(self, busy):
        self._led()
        for w in (self.morph, self.tlw, self.tl, self.playbtn, self.pv, self.b_open, self.b_batch, self.b_set):
            w.setEnabled(not busy)

    def say(self, t):
        self.status.setText(t)
        hl = getattr(self, "hist_labels", None)
        if hl and not hl[-1][0] and t not in ("UNDO", "REDO"):
            hl[-1][0] = str(t)                              # the History list names the step after what it did

    def show_history(self):
        """Pro and Max: the last steps by name; pick one to go back to just before it (each is one Undo)."""
        from PySide6.QtWidgets import QMenu
        labels = list(getattr(self, "hist_labels", []))
        m = QMenu(self)
        if not labels:
            a = m.addAction(i18n.t("Nothing to undo yet"))
            a.setEnabled(False)
        for k in range(len(labels) - 1, max(-1, len(labels) - 26), -1):
            name, when = labels[k]
            a = m.addAction(f"{when}   {i18n.t(name.capitalize()) if name else i18n.t('Edit')}")
            a.triggered.connect(lambda _=False, n=len(labels) - k: [self.undo() for _ in range(n)])
        m.exec(self.b_hist.mapToGlobal(QPoint(0, self.b_hist.height() + 4)))

    def start(self, kind, fn, label, then=None):
        self.stop_play()
        self.busy, self.label, self.t_start, self._then = kind, label, time.perf_counter(), then
        self.lock_ui(True)
        self.go.setProperty("busy", kind in ("export", "batch", "download"))
        self.go.setText("Cancel" if kind in ("export", "batch", "download") else "Working")
        self.go.setEnabled(kind in ("export", "batch", "download"))
        self.go.set_progress(0.0)
        self.go.style().unpolish(self.go)
        self.go.style().polish(self.go)
        self.bar.setValue(0)
        self.say(label)
        self.worker = Worker(fn)
        self._retry = lambda: self.start(kind, fn, label, then)     # what "Try again" on a failure runs
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(lambda e, k=kind: self.finish(k, e))
        self.worker.start()

    def on_progress(self, v):
        if self.busy == "prep":
            self.loader.set_progress(v)
            self.scope.progress = v
            # the live analysis view takes over once Steady is reading motion (and the loader has been seen)
            if self.store.get("live_scope") and getattr(self.st_loading(), "live", None) is not None \
                    and time.perf_counter() - self.t_start > 1.6:
                self.loader.done()
        self.bar.setValue(int(v * 1000))
        self.go.set_progress(v)
        self.go.setText(f"{i18n.t('Cancel') if self.busy in ('export', 'batch', 'download') else i18n.t('Working')}  {int(v * 100)}%")
        el = time.perf_counter() - self.t_start
        eta = f"   ETA {tfmt(el * (1 - v) / v)}" if v > 0.02 and self.busy in ("export", "batch") else ""
        self.say(f"{self.label} {int(v * 100)}%{eta}")

    def st_loading(self):
        """The stabilizer of the clip being prepared."""
        try:
            return self.stabs.get(self.cl.take.path) if self.cl is not None else None
        except Exception:
            return None

    def finish(self, kind, err):
        if kind == "prep":
            self.scope.stop()
            self.loader.done()
        self.busy = None
        self.lock_ui(False)
        self.go.setProperty("busy", False)
        self.go.set_progress(None)
        self.go.setText("Export")
        self.go.setEnabled(self.ready())
        self.go.style().unpolish(self.go)
        self.go.style().polish(self.go)
        then, self._then = self._then, None
        qn = getattr(self, "_queue_next", None)              # the export queue goes on (even after a failure)
        if qn is not None and kind == "export":
            self._queue_next = None
            QTimer.singleShot(500, lambda: qn(err))
        if getattr(self, "_replan_due", False) and then is None:
            QTimer.singleShot(0, self.replan)
        if err:
            self.bar.setValue(0)
            if err == "cancelled":
                self.say("CANCELLED")
            else:
                self.show_job_error(getattr(self.worker, "exc", None) or RuntimeError(err))
            return
        self.bar.setValue(1000 if kind in ("export", "batch") else 0)
        if kind in ("export", "batch"):
            self.say("DONE - SAVED")
            outs = [o for o in (getattr(self, "_last_out", None) or []) if o and os.path.exists(o)]
            if outs and kind == "export":
                from . import updater as _U
                name = os.path.basename(outs[0]) + (f"  +{len(outs) - 1}" if len(outs) > 1 else "")
                self.toast.say(i18n.t("Saved") + "  " + name, "done", ("Show in folder", lambda p=outs[0]: _U.reveal(p)))
            else:
                self.toast.say("Done - saved", "done")
            self.recent_out = outs or getattr(self, "recent_out", [])   # Business > Client review starts here
            self._last_out = None
        if then:
            then()

    def show_job_error(self, exc):
        """A background job failed: one plain sentence and the one thing to do next (try again / report)."""
        from .errors import plain
        text, what = plain(exc)
        self.say("STOPPED")
        retry = getattr(self, "_retry", None)
        if what == "retry" and retry is not None:
            action = ("Try again", retry)
        elif what == "report":
            from . import feedback
            detail = f"{type(exc).__name__}: {exc}"
            action = ("Report", lambda: feedback.report(self, error=detail))
        else:
            action = None
        self.toast.say(text, "error", action, ms=12000)

    # ======================================================= settings <-> UI
    def capture(self):
        d = self._capture_video()
        # photo state is edited by PhotoMode straight into cl.settings - carry it across
        for k in ("photo_edit", "photo_history", "photo_snaps"):
            if self.cl is not None and k in self.cl.settings:
                d[k] = self.cl.settings[k]
        return d

    def _capture_video(self):
        return dict(stab=self.stab_on.isChecked(), smooth=self.sm.value(), edges=self.edges.index(), ax=[a.isChecked() for a in self.ax],
                    level=self.level.isChecked(), rs=self.rs.isChecked(), rsa=self.rsa.value(), mz=self.mz.value(),
                    lock=self.lock.index(), ls=self.ls.value(), look_path=self.look_path, look_s=self.ls_s.value(),
                    look_g=self.ls_g.value(), look_k=self.ls_k.value(), fr_on=self.fr_on.isChecked(),
                    fr_asp=[t.isChecked() for t in self.fr_asp], fr_s=self.fr_s.value(), fr_z=self.fr_z.value(), gyro=self.gyro_on.isChecked(), ai_fill=self.ai_fill.isChecked(),
                    grade=self._cur_grade()[0].dict(), mask=self._cur_grade()[1].dict(),
                    **{k: (self.cl.settings.get(k) if self.cl is not None else DEFAULT[k]) for k in ("fx", "fx_look", "lk", "lk_s", "bg", "chroma", "pip")})

    def apply(self, d):
        d = dict(DEFAULT, **d)
        self._loading = True
        try:
            self.stab_on.setChecked(bool(d.get("stab")))
            self.sm.setValue(d["smooth"], emit=False)
            self.smooth_label(d["smooth"])
            self.edges.setIndex(d["edges"])
            self.ehint.setText(EDGE_HINT[d["edges"]])
            for t, v in zip(self.ax, d["ax"]):
                t.setChecked(v)
            self.level.setChecked(d["level"])
            self.rs.setChecked(d["rs"])
            self.rsa.setValue(d["rsa"], emit=False)
            self.rsa.setEnabled(d["rs"])
            self.mz.setValue(d["mz"], emit=False)
            self.mzv.setText(str(d["mz"]))
            self.lock.setIndex(d["lock"])
            self.ls.setValue(d["ls"], emit=False)
            self.lsv.setText(str(d["ls"]))
            self.ls_s.setValue(d["look_s"], emit=False)
            self.ls_g.setValue(d["look_g"], emit=False)
            self.ls_k.setValue(d["look_k"], emit=False)
            self.set_ref(d["look_path"])
            self.fr_on.setChecked(d["fr_on"])
            for t, v in zip(self.fr_asp, d["fr_asp"]):
                t.setChecked(v)
            self.fr_s.setValue(d["fr_s"], emit=False)
            self.fr_z.setValue(d["fr_z"], emit=False)
            self.gyro_on.setChecked(bool(d["gyro"]))
            self.ai_fill.setChecked(bool(d["ai_fill"]))
        finally:
            self._loading = False
        from .grade import Grade, Mask
        g, m = d.get("grade"), d.get("mask")
        self._load_grade_ui(Grade(**g) if isinstance(g, dict) else (g or Grade()),
                            Mask(**m) if isinstance(m, dict) else (m or Mask()))
        self._look_src_due = True             # re-render the look thumbnails on this clip's next frame

    def smooth_label(self, v):
        self.smv.setText(str(v))
        for name, t in self.tiles:
            t.setChecked(PRESETS[name] == v)

    def touch(self, *_):
        if not self._loading:
            self.debounce.start()

    def smooth_moved(self, v):
        self.smooth_label(v)
        self.touch()

    def edges_changed(self, i):
        self.ehint.setText(EDGE_HINT[i])
        self.touch()

    # ============================================================== projects
    from .dropzone import VIDEO_X, PHOTO_X, AUDIO_X

    def kind_of(self, path):
        e = os.path.splitext(path)[1].lower()
        return "video" if e in self.VIDEO_X else "photo" if e in self.PHOTO_X else "audio" if e in self.AUDIO_X else None

    def open_paths(self, paths, where="home"):
        """The one way files come in - Choose a file, a drop on Home, the viewer or the timeline, a recent file.
        Videos and photos open in the editor (from Home: a new project with all of them, in order; in the editor:
        added to the end). Sound files on their own open in the Audio studio (several are joined in order). Sound
        files dropped with pictures go to the media bin. A folder brings in the media inside it. Anything else is
        skipped, and a toast says which."""
        if self.busy:
            self.toast.say("Wait for the current job to finish", "info")
            return
        files = []
        for pth in paths or []:
            if pth and os.path.isdir(pth):
                files += sorted(os.path.join(pth, f) for f in os.listdir(pth) if self.kind_of(f))
            elif pth and os.path.isfile(pth):
                files.append(pth)
        vis = [f for f in files if self.kind_of(f) in ("video", "photo")]
        aud = [f for f in files if self.kind_of(f) == "audio"]
        bad = [os.path.basename(f) for f in files if self.kind_of(f) is None]
        bad += [os.path.basename(pth) for pth in (paths or []) if pth and not os.path.exists(pth)]
        if vis:
            if where == "home" or not self.project.clusters:
                self.new_project(vis[0])
                if len(vis) > 1 and self.project.clusters:   # the first clip is being prepared: add the rest after
                    self.when_idle(lambda rest=vis[1:]: self.on_files(rest, -1))
            else:
                self.on_files(vis, -1)
            if aud:
                self.bin.add(aud)
                self.toggle_bin(True)
                self.toast.say(i18n.t("Sound files are in the media bin - double-click one to open it in the Audio studio")
                               + f" ({len(aud)})", "info")
        elif aud:
            def joined(ok, rest=aud[1:]):
                if ok and rest:
                    n = sum(1 for a in rest if self.audio_studio.append(a))
                    self.toast.say(i18n.t("Joined the sound files in order - Undo separates them") + f" ({n + 1})", "done")
            self.show_audio_studio(aud[0], then=joined)
        if bad:
            self.toast.say(i18n.t("Skipped - Steady cannot open these") + ": " + ", ".join(bad[:3])
                           + (f" +{len(bad) - 3}" if len(bad) > 3 else ""), "error")

    def when_idle(self, fn, tries=600):
        """Run fn once no job is running (checks every 200 ms, gives up after two minutes)."""
        if not self.busy:
            fn()
        elif tries > 0:
            QTimer.singleShot(200, lambda: self.when_idle(fn, tries - 1))

    def home_ai(self, key):
        """An AI tool picked on Home: choose a video, and it opens on that tool."""
        self._pending_ai = key
        self.pick_file()

    def pick_file(self):
        if self.busy:
            return
        pat = lambda xs: " ".join("*" + x for x in xs)     # noqa: E731
        ps, _ = QFileDialog.getOpenFileNames(
            self, i18n.t("Choose a file"), "",
            f"{i18n.t('Video, photo or audio')} ({pat(self.VIDEO_X + self.PHOTO_X + self.AUDIO_X)});;"
            f"{i18n.t('Video')} ({pat(self.VIDEO_X)});;{i18n.t('Photos')} ({pat(self.PHOTO_X)});;{i18n.t('Audio')} ({pat(self.AUDIO_X)})")
        if ps:
            self.open_paths(ps, "home")

    def pick_audio(self):
        """Open an audio file (or a video, for its sound) in the Audio studio."""
        from .audio_studio import pick_and_open
        pick_and_open(self)

    def pick_photo(self):
        if self.busy:
            return
        ps, _ = QFileDialog.getOpenFileNames(self, i18n.t("Open a photo"), "",
                                             f"{i18n.t('Photos')} (" + " ".join("*" + x for x in self.PHOTO_X) + ")")
        if ps:
            self.open_paths(ps, "home")

    def media_path(self, path):
        """Photos are turned into a short still clip so every editing tool works on them too."""
        from .stills import is_image, still_clip
        if not is_image(path):
            return path, None
        self.say("PREPARING PHOTO...")
        clip = still_clip(path, ffmpeg_path())
        return clip, path

    def new_project(self, path):
        if self.busy or not path:
            return
        if self.kind_of(path) == "audio":
            self.show_audio_studio(path)
            return
        try:
            path, photo = self.media_path(path)
            dur = probe(path)
        except Exception as e:      # noqa
            log(traceback.format_exc())
            QMessageBox.warning(self, "Steady", str(e))
            return
        self.stop_play()
        self.hist.clear(); self.redo_stack.clear(); self.transcripts.clear(); self.media.clear(); self.pacing, self.mv = None, None
        self.project = Project()
        self.tlw.p = self.project
        self.tlw._y.clear()
        self.tlw._yv.clear()
        self.tlw.select("none", -1)
        self.pv.texts = self.project.texts
        self.cl, self.cur, self.st = None, -1, None
        self.engine.configure(st=None)
        self.pv.clear()
        self.clear_ref_state()
        self.project.add_cluster(path, dur, photo=photo or "")
        self.store.push_recent(photo or path)
        self.home.refresh()
        from .widgets import crossfade
        crossfade(self, lambda: (self.stack.setCurrentIndex(1), self._editor_chrome(True)), 300)
        self._workspace()
        self.set_context("none", -1)
        self.activate(0)

    def clear_ref_state(self):
        self.look_path = ""

    def activate(self, ci, local=0):
        if self.busy:
            return
        QTimer.singleShot(0, self._sync_steps)
        if self.cl is not None and self.cl in self.project.clusters:
            self.cl.settings = self.capture()
        self.stop_play()
        self.cur, self.cl, self._local0 = ci, self.project.clusters[ci], local
        path = self.cl.take.path
        st = self.stabs.get(path)
        if st is not None and st.motion is not None:
            self.enter()
            return
        try:
            st = Stabilizer(path)
        except Exception as e:      # noqa
            log(traceback.format_exc())
            QMessageBox.warning(self, "Steady", str(e))
            return
        self.stabs[path] = st
        if getattr(self.cl.take, "photo", ""):          # a photo: nothing to analyse, open it straight away
            st.still()
            self.loader.play("photo", getattr(self.cl.take, "photo", ""))
            self.enter()
            return
        use_proxy = self.store.get("proxy")

        def job(pr, cancel):
            pw = perf.profile()["analysis_w"]
            if use_proxy and st.make_proxy(lambda v: pr(v * 0.35), cancel, width=max(720, pw), min_source_width=1100 if perf.eco() else 1500):
                st.analyze(lambda v: pr(0.35 + v * 0.65), cancel, track_width=pw)
            else:
                st.analyze(pr, cancel, track_width=pw)
        self.go.setEnabled(False)
        secs = st.n_est / st.fps if st.n_est else 0
        self.meta.setText(os.path.basename(path))
        self.loader.play("video", path, info=f"{os.path.basename(path)}   ·   {st.w} × {st.h}   ·   {st.fps:.0f} fps   ·   "
                         f"{int(secs // 60)}:{int(secs % 60):02d}", frames=st.n_est)
        self.start("prep", job, "PREPARING" if use_proxy and st.w >= 1500 else "ANALYZING", then=self.enter)
        if self.store.get("live_scope"):
            self.scope.watch(st, "ANALYZING")
        self.loader.raise_()

    def enter(self):
        c = self.cl
        st = self.stabs[c.take.path]
        self.st = st
        dur = st.n_est / st.fps if st.n_est else 0
        photo = getattr(self.cl.take, "photo", "")
        if photo:
            try:
                from .stills import read_image
                ph, pw = read_image(photo).shape[:2]
            except Exception:
                pw, ph = st.w, st.h
            name = os.path.basename(photo)
            tail = f"{pw} × {ph}  ·  {i18n.t('Photo')}"
        else:
            name = os.path.basename(st.path)
            tail = f"{st.w} × {st.h}  ·  {st.fps:.0f} fps"
        if len(name) > 34:
            name = name[:16] + "…" + name[-15:]
        self.meta.setText(f"{name}  ·  {tail}")
        self.apply(c.settings or DEFAULT)
        self._studio_enter()
        self._prefetch_sound()
        self.auto.setEnabled(True)
        self.go.setEnabled(True)
        self.engine.configure(st=st, width=self.store.get("preview_w"))
        self.upscale_changed()
        self.refresh_range(self._local0)
        self.say("READY" if getattr(self.cl.take, "photo", "") else f"READY  {st.n} FRAMES")
        self.replan()
        if getattr(self, "_ctx_kind", "none") == "none":
            # a fresh load lands you straight in the clip's controls, not an empty panel
            self.tlw.select("video", self.cur)
            self.set_context("video", self.cur)
        key = getattr(self, "_pending_ai", None)
        if key:                                            # came from an AI row on Home: open that tool
            self._pending_ai = None
            QTimer.singleShot(250, lambda k=key: (self.ai_open(), self.ai_p.flash(k)))

    def refresh_range(self, local=None):
        c, st = self.cl, self.st
        self._in_f = int(round(c.take.in_s * st.fps))
        self._remap = clip_remap(c, st, self._in_f)
        if self._remap is None:
            self._n_local = max(1, min(int(round(c.length * st.fps)), st.n - self._in_f))
            self._n_src = self._n_local
        else:
            self._n_local = len(self._remap)
            self._n_src = int(self._remap[-1]) + 2
        cur = self.tl.value() if local is None else local
        cur = max(0, min(cur, self._n_local - 1))
        self.tl.setRange(0, self._n_local - 1)
        self.tl.setValue(cur, emit=False)
        self.seek_local(cur)

    def add_clip(self):
        if self.busy:
            return
        ps, _ = QFileDialog.getOpenFileNames(self, "Add clips or photos", "",
                                             "Video and photos (*.mp4 *.mov *.mkv *.avi *.m4v *.webm *.mts *.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff)")
        self.on_files(ps, -1)

    def add_take(self):
        if self.busy or self.cur < 0:
            self.say("SELECT A CLIP FIRST")
            return
        ps, _ = QFileDialog.getOpenFileNames(self, "Add alternate takes / B-roll", "", "Video (*.mp4 *.mov *.mkv *.avi *.m4v *.webm *.mts)")
        self.on_files(ps, self.cur)

    def on_files(self, urls, ci):
        if self.busy or not urls:
            return
        aud = [u for u in urls if self.kind_of(u) == "audio"]
        urls = [u for u in urls if self.kind_of(u) != "audio"]
        if aud:
            self.bin.add(aud)
            self.toggle_bin(True)
            self.toast.say(i18n.t("Sound files are in the media bin - double-click one to open it in the Audio studio")
                           + f" ({len(aud)})", "info")
        if not urls:
            return
        self.push_undo()
        for u in urls:
            try:
                mp, photo = self.media_path(u)
                d = probe(mp)
            except Exception as e:      # noqa
                self.say(f"SKIPPED {os.path.basename(u)}")
                continue
            if ci >= 0:
                self.project.add_take(ci, mp, d, photo=photo or "")
            else:
                self.project.add_cluster(mp, d, photo=photo or "")
        self.update_stats()
        self.tlw.update()
        if self.project.clusters and self.stack.currentIndex() == 0:      # dropped onto the home screen
            from .widgets import crossfade
            crossfade(self, lambda: (self.stack.setCurrentIndex(1), self._editor_chrome(True)), 300)
        self._workspace()
        if self.cl is None and self.project.clusters:
            self.activate(0)

    def add_text(self):
        self.push_undo()
        t = (self.cl.start + self.tl.value() / self.st.fps) if self.ready() else 0.0
        it = TextItem(start=t, text=i18n.t("Your title"))
        lang = i18n.LANG
        if lang in ("ar", "ur"):                   # a typeface that has the letters of the app's language
            it.family = "Ibm Plex Sans Arabic"
        elif lang == "hi":
            it.family = "Noto Sans Devanagari"
        if self.project.texts:                     # a new title looks like the last one (consistent titles)
            from .titles import apply_style, style_of
            apply_style(it, style_of(self.project.texts[-1]), place=False)
            it.preset = getattr(self.project.texts[-1], "preset", "")
        else:
            self.brand_title(it)                   # Max: the first title starts in the brand colour and typeface
        self.project.texts.append(it)
        i = len(self.project.texts) - 1
        self.tlw.select("text", i)
        self.on_selected("text", i)
        self.tlw.update()

    def on_selected(self, kind, idx):
        if kind in ("video", "audio"):
            self.pv.edit_text = None
            if (idx != self.cur or self.cl is None) and not self.busy:
                self.activate(idx)
            if kind == "audio":
                self.audio_p.load(self.project.clusters[idx].audio)
            self.set_context(kind, idx)
        elif kind == "text":
            self.text_p.load(self.project.texts[idx])
            self.pv.edit_text = self.project.texts[idx]
            self.pv.texts = self.project.texts
            self.pv.update()
            self.set_context("text", idx)
        else:
            self.pv.edit_text = None
            self.set_context("none", -1)

    def set_context(self, kind, idx):
        tr = i18n.t
        names = {"transcript": tr("Transcript"), "manifest": tr("Project as text"), "ai": tr("AI tools"),
                 "video": (tr("Photo") if self.is_photo() else f"{tr('Clip')} {idx + 1}"),
                 "audio": f"{tr('Sound')}  ·  {tr('Clip')} {idx + 1}", "text": f"{tr('Title')} {idx + 1}",
                 "none": tr("Project")}
        self.ctx.setText(names[kind])
        self._ctx_kind = kind
        if hasattr(self, "rail"):
            self.rail.set_photo(self.is_photo())
            if kind in ("text", "audio"):
                self.rail.select("text" if kind == "text" else "clip")
            elif kind == "video" and self.is_photo():
                self.rail.select("colour")
        self.go_img.setVisible(bool(self.cl is not None and getattr(self.cl.take, "photo", "")))
        ix = {"transcript": self.ix_transcript, "manifest": self.ix_manifest, "video": self.ix_video, "ai": self.ix_ai,
              "audio": self.ix_audio, "text": self.ix_text, "none": self.ix_none}[kind]
        if kind == "video" and self.is_photo():                 # photos get the Develop panel, not the video one
            ix = self.ix_photo
            if getattr(self, "_zoom_photo", None) != self.cl.take.photo:   # a different photo opens at Fit
                self._zoom_photo = self.cl.take.photo
                self.pv.set_zoom(1.0, animate=False)
                try:
                    from PIL import Image
                    with Image.open(self.cl.take.photo) as im:
                        self.pv.native_w = im.size[0]
                except Exception:
                    self.pv.native_w = self.photo_src().shape[1]
            self._edit_to_panel(self.photo_edit())
            self.refresh_photo()
        else:
            self.photo_leave()
        self.morph.switch(ix)
        self.update_stats()

    def update_stats(self):
        p = self.project
        nc, nt = len(p.clusters), len(p.texts)
        self.proj_p.stats.setText(f"{nc} CLIP{'S' if nc != 1 else ''}  ·  {p.length:.1f}S  ·  {nt} TEXT" if nc or nt else "EMPTY  ·  DROP A VIDEO ANYWHERE")

    def on_edited(self):
        if self.cl is None or self.busy:
            return
        if self.st is None or self.cl.take.path != self.st.path:
            self.activate(self.cur, local=0)
            return
        self.refresh_range()
        self.update_stats()
        self.refresh_pacing()

    def on_seek(self, t):
        ci, off = self.project.locate(t)
        if ci is None:
            return
        if ci != self.cur:
            st = self.stabs.get(self.project.clusters[ci].take.path)
            self.activate(ci, local=int(off * (st.fps if st else 30)))
            self.tlw.select("video", ci)
            self.set_context("video", ci)
        elif self.ready():
            i = int(off * self.st.fps)
            self.tl.setValue(i, emit=False)
            self.seek_local(i)

    def on_text_edit(self):
        self.pv.update()
        self.tlw.update()

    def _text_picked_on_video(self, i):
        """A title was clicked on the video: select it (or, clicking away, leave titles)."""
        if 0 <= i < len(self.project.texts):
            self.tlw.select("text", i)
            self.on_selected("text", i)
            self.rail.select("text")
        else:
            self.tlw.select("none", -1)
            self.on_selected("none", -1)

    def _text_style_to_all(self):
        src = self.text_p.it
        if src is None or len(self.project.texts) < 2:
            return
        from .titles import apply_style, style_of
        self.push_undo()
        st = style_of(src)
        for it in self.project.texts:
            if it is not src:
                apply_style(it, st, place=False)
                it.preset = getattr(src, "preset", "")
        self.pv.update()
        self.tlw.update()
        self.say(i18n.t("Every title now has this look."))

    def _text_edited_on_video(self, final):
        self.text_p.refresh_geometry()
        self.tlw.update()

    def _text_open_on_video(self, i):
        self._text_picked_on_video(i)
        self.text_p.focus_words()

    # ============================================================== look / framing
    def set_ref(self, path):
        self.look_path = path
        if path and os.path.isfile(path):
            pm = QPixmap()
            pm.loadFromData(open(path, "rb").read())
            self.thumb.setPixmap(pm.scaled(self.thumb.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            self.lstat.setText("REFERENCE LOADED")
        else:
            self.look_path = ""
            self.thumb.clear()
            self.lstat.setText("NO REFERENCE")

    def upload_ref(self):
        p, _ = QFileDialog.getOpenFileName(self, "Reference image", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if p:
            self.set_ref(p)
            self.touch()

    def remove_ref(self):
        self.set_ref("")
        self.touch()

    def cur_look(self):
        if not self.look_path or self.st is None:
            return None
        L = self.looks.get((self.st.path, self.look_path))
        if L:
            L.geometry, L.skin = self.ls_g.value() / 100, self.ls_k.value() / 100
        return L

    def framing_toggled(self, on):
        self.fstat.setText("ON  -  LIVE FORMATS NEXT TO THE PREVIEW" if on else "OFF")
        self.touch()

    def deps_missing(self):
        d, st = self.capture(), self.st
        if d["look_path"] and (st.path, d["look_path"]) not in self.looks:
            return "look"
        if d["fr_on"] and st.centers is None:
            return "centers"
        return None

    def replan(self):
        if not self.ready() or self.busy:
            self._replan_due = True           # an edit while Steady is busy: apply it as soon as the job ends
            return
        self._replan_due = False
        need = self.deps_missing()
        st = self.st
        if need == "look":
            p = self.look_path

            def job(pr, c):
                L = Look(imread(p))
                st.fit_look(L)
                self.looks[(st.path, p)] = L
            self.start("look", job, "READING REFERENCE LOOK", then=self.replan)
            return
        if need == "centers":
            self.start("centers", lambda pr, c: st.ensure_centers(pr, c), "FINDING THE SUBJECT", then=self.replan)
            return
        plan = plan_from_settings(st, self.capture(), self.cur_look(), self.cl, self._in_f, getattr(self, "_n_src", self._n_local))
        self.comp.setVisible(bool(plan.aspects))
        if self.look_path:
            self.lstat.setText("LOOK ACTIVE")
        self.engine.request(idx=self._in_f + self.tl.value(), plan=plan)
        self.say("READY" if getattr(self.cl.take, "photo", "") else f"READY  {self.st.n} FRAMES")

    def _preview_failed(self, m):
        """A preview frame failed: say so on screen (it used to go only to the log, so edits looked ignored)."""
        log("preview: " + m)
        now = time.perf_counter()
        if now - getattr(self, "_pf_t", 0) > 3:
            self._pf_t = now
            self.say("PREVIEW ERROR  " + m[:70])

    def on_frame(self, idx, a, b, sub, comp):
        if self.is_photo():
            # a photo's preview is the Develop render (refresh_photo); the engine's frame of the
            # internal still-clip knows nothing about the develop edit and must not overwrite it
            return
        self.pv.set_pair(a, b, sub)
        self._look_src = a
        if getattr(self, "_look_src_due", False) and a is not None:
            self._look_src_due = False
            self.g_looks.set_source(a)
        if comp:
            self.comp.set_frames(comp)

    # ============================================================== transport
    def seek_local(self, i):
        if not self.ready():
            return
        rm = getattr(self, "_remap", None)
        self.engine.request(idx=self._in_f + (int(round(rm[min(i, len(rm) - 1)])) if rm is not None else i))
        t = i / self.st.fps
        self.clock.setText(tfmt(t))
        self.fcount.setText(f"{i + 1} / {self._n_local}")
        self.tlw.set_playhead(self.cl.start + t)
        self.pv.t = self.cl.start + t
        self.pv.texts = self.project.texts
        self.pv.update()

    def toggle_play(self):
        if not self.ready() or self.busy:
            return
        if self.playing:
            self.stop_play()
            return
        if self.tl.value() >= self._n_local - 1:
            self.tl.setValue(0, emit=False)
        self.playing, self.p0, self.i0 = True, time.perf_counter(), self.tl.value()
        self.engine.playing = True
        self.playbtn.setIcon(icon("pause", T.ON, 20))
        self.ptimer.start()
        self._play_sound((self._in_f + self.i0) / self.st.fps)

    def _prefetch_sound(self):
        """Decode the clip's sound in the background as soon as it opens, so the first play has sound."""
        try:
            if self.cl is not None and self.store.get("preview_sound"):
                self._play_sound(None)
        except Exception:                                      # noqa
            pass

    def _play_sound(self, t):
        """The clip's sound during preview playback (decoded once per file, in the background)."""
        from .audio_studio import Player
        from . import audio_fx as AF
        if not hasattr(self, "_snd"):
            self._snd = Player()
            self._snd_cache = {}
        if not self._snd.ok or self.cl is None or getattr(self, "_remap", None) is not None or getattr(self, "_vo_mute", False):
            return
        rack = self.cl.audio
        from . import music as MU
        extra = MU.settings(self.project) or getattr(self.project, "sounds", None)
        if rack.mute and not extra:
            return
        src = rack.replace if getattr(rack, "replace", "") and os.path.isfile(rack.replace) else self.st.path
        buf = self._snd_cache.get(src)
        if buf is None:
            if src not in getattr(self, "_snd_loading", set()):
                self._snd_loading = getattr(self, "_snd_loading", set()) | {src}

                def work(path=src):
                    try:
                        self._snd_cache[path] = AF.load(path)
                    except Exception:                          # noqa - silent clips just stay silent
                        self._snd_cache[path] = np.zeros((1, 2), np.float32)
                threading.Thread(target=work, daemon=True).start()
            return                                             # sound joins from the next play
        if len(buf) < 2 or t is None:
            return
        g = 10 ** (rack.gain_db / 20) if rack.gain_db else 1.0
        if extra:                                              # music and sound effects under the clip
            pt = self.cl.start + max(0.0, t - self.cl.take.in_s)
            mixed = MU.preview_mix(None if rack.mute else (buf if g == 1.0 else buf * g), int(t * AF.SR), self.project,
                                   pt, max(0.1, self.cl.end - pt))
            self._snd.play(mixed.astype(np.float32), 0)
            return
        self._snd.play(buf if g == 1.0 else (buf * g).astype(np.float32), int(t * AF.SR))

    def stop_play(self):
        self.playing = False
        self.engine.playing = False
        if hasattr(self, "_snd"):
            self._snd.stop()
        self.ptimer.stop()
        if self.ready():
            self.engine.request()             # the paused frame, at full preview size
        self.playbtn.setIcon(icon("play", T.ON, 20))

    def pump(self):
        i = self.i0 + int((time.perf_counter() - self.p0) * self.st.fps)
        if i >= self._n_local - 1:
            i = self._n_local - 1
            self.stop_play()
        self.tl.setValue(i, emit=False)
        self.seek_local(i)

    def _orig_pressed(self):
        import time as _t
        self._orig_t0 = _t.perf_counter()
        self.pv.set_original(True)

    def _orig_released(self):
        """Short tap = toggle lock; long press = momentary compare."""
        import time as _t
        held = _t.perf_counter() - getattr(self, "_orig_t0", 0.0)
        self._set_orig_lock((not self._orig_lock) if held < 0.25 else False)

    def _step_stabilize(self):
        """Simple mode's first step: open Stabilize and switch it on (a second click just shows the page)."""
        if self.cl is None:
            return
        self.rail_picked("stabilize")
        if not self.stab_on.isChecked():
            self.stab_on.setChecked(True)
            self.toast.say("Shake removal is on", "done")
        self._sync_steps()

    def _sync_steps(self):
        """Simple mode with a video open is the guided path: the step card instead of the tool rail.
        (The old Stabilize -> Before / After line is now the guide's Fix and Export steps.)"""
        if not hasattr(self, "steps"):
            return
        self.steps.setVisible(False)
        editor = self.stack.currentIndex() == 1 and getattr(self, "cl", None) is not None
        on = M.is_simple(getattr(self, "mode", "simple")) and editor and not self.is_photo()
        gc = getattr(self, "guidecard", None)
        if gc is None:
            return
        gc.setVisible(on)
        if hasattr(self, "rail"):
            self.rail.setVisible(editor and not on)
        if not on:
            return
        first = self.project.clusters[0].take.path if self.project.clusters else ""
        if getattr(self, "_guide_for", None) != first:
            self._guide_for = first
            gc.reset()
            QTimer.singleShot(0, lambda: self.guide_step(0) if gc.isVisible() and not self.busy else None)
        from . import music as MU
        gc.mark("stab", self.stab_on.isChecked())
        gc.mark("compare", bool(self._orig_lock))
        gc.mark("music", bool(MU.settings(self.project)))
        gc.mark("captions", bool(self.project.texts))
        gc.mark("voiceover", any("Voice-overs" in (x.get("path") or "") for x in getattr(self.project, "sounds", [])))
        gc.mark("greenscreen", bool(((self.cl.settings or {}).get("chroma") or {}).get("on")))
        gc.mark("vibe", bool(getattr(self, "look_path", "")))

    GUIDE_ACTIONS = {"voice": "voice", "silence": "silence", "vibe": "vibe", "greenscreen": "greenscreen",
                     "captions": "captions", "voiceover": "voiceover"}

    def guide_action(self, key):
        if self.busy and key != "compare":
            self.toast.say(i18n.t("Wait for the current job to finish"), "info")
            return
        if key in self.GUIDE_ACTIONS:
            self.ai_pick(self.GUIDE_ACTIONS[key])
        elif key == "add":
            self.pick_file()
        elif key == "bin":
            self.toggle_bin()
        elif key == "stab":
            self._step_stabilize()
        elif key == "looks":
            self.rail_picked("colour")
        elif key == "title":
            self.add_text()
        elif key == "music":
            self.open_music()
        elif key == "compare":
            self._set_orig_lock(not self._orig_lock)
        elif key == "export":
            self.export_clicked()
        QTimer.singleShot(0, self._sync_steps)

    def guide_step(self, i):
        """Put the matching page under the guide card."""
        from .guide import STEPS
        k = STEPS[i][0]
        if k == "open":
            self.rail_picked("clip")
        elif k == "fix":
            self.rail_picked("stabilize")
        elif k == "style":
            self.rail_picked("colour")
        elif k == "text" and self.project.texts:
            self.rail_picked("text")
        if self._orig_lock and k != "export":
            self._set_orig_lock(False)

    def _set_orig_lock(self, on):
        self._orig_lock = bool(on)
        self.pv.set_original(self._orig_lock)
        self._sync_steps()
        self.b_orig.setProperty("on", self._orig_lock)
        self.b_orig.setIcon(icon("eye", T.GREEN if self._orig_lock else T.MUTED, 16))
        self.b_orig.style().unpolish(self.b_orig)
        self.b_orig.style().polish(self.b_orig)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Backslash and not e.isAutoRepeat():
            self.pv.set_original(self._orig_lock)
            return
        super().keyReleaseEvent(e)

    def keyPressEvent(self, e):
        k, mod = e.key(), e.modifiers()
        if k == Qt.Key_Backslash and not e.isAutoRepeat():
            self.pv.set_original(True)
            return
        if self.is_photo() and not mod and Qt.Key_1 <= k <= Qt.Key_9:
            self.photo_p.show_tab(k - Qt.Key_1)
            return
        if mod & Qt.ControlModifier and k == Qt.Key_S:
            self.save_project()
        elif mod & Qt.ControlModifier and k == Qt.Key_O:
            self.load_project()
        elif k == Qt.Key_S and not mod:
            self.split_here()
        elif k == Qt.Key_Space:
            self.toggle_play()
        elif k in (Qt.Key_Left, Qt.Key_Right) and self.ready() and not self.busy:
            self.stop_play()
            i = max(0, min(self._n_local - 1, self.tl.value() + (1 if k == Qt.Key_Right else -1) * (10 if e.modifiers() & Qt.ShiftModifier else 1)))
            self.tl.setValue(i, emit=False)
            self.seek_local(i)
        elif (k in (Qt.Key_BracketLeft, Qt.Key_BracketRight) or (k in (Qt.Key_Up, Qt.Key_Down) and e.modifiers() & Qt.AltModifier)) and self.cur >= 0:
            self.project.cycle_take(self.cur, 1 if k in (Qt.Key_Down, Qt.Key_BracketRight) else -1)
            self.on_edited()
        else:
            super().keyPressEvent(e)

    # ============================================================== subject
    def tool_clicked(self, name):
        if not self.ready():
            self.say("LOAD A VIDEO FIRST")
            self.tools[name].setChecked(False)
            return
        on = self.tools[name].isChecked()
        for n, t in self.tools.items():
            t.setChecked(n == name and on)
        self.stop_play()
        self.pv.set_tool(name if on else None)
        self.thint.setText(TOOL_HINT[name] if on else "Pause on a frame where the subject is clear, then pick a tool.")

    def shape_changed(self, ok):
        self.b_track.setEnabled(ok and self.ready())
        if ok:
            self.sstat.setText("SHAPE READY - PRESS TRACK SUBJECT")
            self.sstat.setStyleSheet(f"color:{T.TEXT};")

    def track(self):
        mask = self.pv.mask()
        if mask is None:
            return
        idx, st, precise = self._in_f + self.tl.value(), self.st, self.store.get("precise")
        for t in self.tools.values():
            t.setChecked(False)
        self.pv.set_tool(None)
        self.start("track", lambda pr, c: st.track_subject(idx, mask, pr, c, tw=960 if precise else 640, precise=precise),
                   "TRACKING SUBJECT", then=self.track_done)

    def track_done(self):
        self.pv.clear_shape()
        self.b_track.setEnabled(False)
        how = "TEXTURE" if self.st.subj.get("textured") else "COLOUR"
        self.sstat.setText(f"SUBJECT LOCKED   {how} TRACKING")
        self.sstat.setStyleSheet(f"color:{T.GREEN};")
        self.say("SUBJECT LOCKED")
        self.st.centers = None
        self.replan()

    def clear_subject(self):
        if self.st:
            self.st.clear_subject()
            self.st.centers = None
        self.pv.clear_shape()
        self.pv.set_tool(None)
        for t in self.tools.values():
            t.setChecked(False)
        self.b_track.setEnabled(False)
        self.sstat.setText("NO SUBJECT")
        self.sstat.setStyleSheet(f"color:{T.MUTED};")
        self.replan()

    # =============================================================== output
    def factor(self):
        return (None, 1.5, 2.0)[self.up.index()]

    def refresh_ai(self):
        self.ai_ok = upscale.available()
        for i in (1, 2):
            self.up.setItemEnabled(i, self.ai_ok)
        if not self.ai_ok:
            self.up.setIndex(0, emit=True)
        self.b_dl.setVisible(upscale.can_download())
        if self.ai_ok:
            self.unote.setText("Neural upscale, runs offline on this computer. Slow but sharp - applies to the export.")
        else:
            self.unote.setText("AI upscaler unavailable: assets/models is missing, or onnxruntime is not installed.")

    def download_ai(self):
        if self.busy:
            return

        def job(pr, cancel):
            upscale.download_exe(pr, cancel)
        self.start("dl", job, "DOWNLOADING X4PLUS MODEL", then=lambda: (self.refresh_ai(), self.upscale_changed(), self.say("X4PLUS READY")))

    def upscale_changed(self, *_):
        if not self.st:
            return
        f = self.factor() or 1.0
        self.ores.setText(f"{i18n.t('Output size')}  {int(round(self.st.w * f / 2) * 2)} × {int(round(self.st.h * f / 2) * 2)}")

    def export_photo(self):
        """Save the selected photo (or every photo) at Original resolution through the full develop pipeline."""
        if self.busy or self.cl is None or not self.cl.take.photo:
            return
        self.cl.settings = self.capture()
        from .photo_export import PhotoExportDialog
        photos = [c for c in self.project.clusters if getattr(c.take, "photo", "")]
        dlg = PhotoExportDialog(self, self.cl.take.photo, len(photos), self.store)
        if dlg.exec() != QDialog.Accepted or not dlg.out:
            return
        o = dlg.options()
        jobs = [(c.take.photo, dict(c.settings)) for c in photos] if o["all"] else [(self.cl.take.photo, dict(self.cl.settings))]
        texts = list(self.project.texts)
        f, eng, dev = self.factor(), ("photo", "animation")[self.eng.index()], self.store.get("ai_device")
        out_dir, out_file = (dlg.out, None) if o["all"] else (None, dlg.out)

        def job(pr, cancel):
            from .stills import render_photo, write_image
            up = upscale.Upscaler(f, eng, dev) if f else None
            for i, (src, d) in enumerate(jobs):
                if cancel():
                    return
                pr((i + 0.2) / len(jobs))
                img = render_photo(src, d, texts, 0.0, up, opts=o)
                if out_file:
                    out = out_file
                else:
                    stem = os.path.splitext(os.path.basename(src))[0]
                    out = os.path.join(out_dir, f"{stem}_steady{o['ext']}")
                write_image(out, img, quality=o["quality"])
                pr((i + 1) / len(jobs))
        done = (f"SAVED  {len(jobs)} PHOTOS" if o["all"] else f"SAVED  {os.path.basename(dlg.out)}")
        self._last_out = [dlg.out] if out_file else [os.path.join(out_dir, os.path.splitext(os.path.basename(s_))[0] + f"_steady{o['ext']}") for s_, _ in jobs]
        self.start("export", job, "SAVING PHOTOS" if o["all"] else "SAVING PHOTO", then=lambda: self.say(done))

    def export_clicked(self):
        if self.busy in ("export", "batch", "download"):
            self.worker.cancel()
            self.say("CANCELLING...")
            return
        if not self.ready():
            return
        self.cl.settings = self.capture()
        d = self.cl.settings
        aspects = [a for a, on in zip(ASPECTS, d["fr_on"] and d["fr_asp"] or [False] * 3) if on] if d["fr_on"] else []
        src = self.project.clusters[0].take.path
        folder = self.store.get("out_dir") or os.path.dirname(src)
        default = os.path.join(folder, os.path.splitext(os.path.basename(src))[0] + "_steady.mp4")
        from .exportsheet import ExportSheet
        f = self.factor() or 1
        sheet = ExportSheet(self, max(0.5, self.project.length), int(self.st.w * f), int(self.st.h * f), default,
                            self.store.get("export_preset") or ("all" if len(aspects) > 1 else
                                                                 "vertical" if aspects == ["9:16"] else
                                                                 "square" if aspects == ["1:1"] else "youtube"),
                            mode=getattr(self, "mode", "simple"), store=self.store)
        sheet.exportRequested.connect(self._export_from_sheet)
        sheet.exec()

    def _export_from_sheet(self, out, formats, quality):
        sheet = self.sender()
        self.store.set("export_preset", getattr(sheet, "key", "") or "")
        post = getattr(sheet, "extras", None) if self.is_max() else None
        if getattr(sheet, "queued", False):
            self.queue_add(out, list(formats), quality, post or None)
            return
        keep = self.qual.index()
        try:
            self.qual.setIndex(QUALITIES.index(quality))
            self.run_export(out, list(formats), post=post or None)
        finally:
            self.qual.setIndex(keep)

    def run_export(self, out, aspects, post=None, project=None):
        """post (Max): dict(platforms=[keys], brand=bool, kit=name, loud=bool, review=bool, subs=bool) - finished
        after the render by business.deliver / review_copy / write_subtitles. project: a kept copy (the export
        queue); by default the open edit."""
        src_p = project if project is not None else self.project
        f, eng, dev = self.factor(), ("photo", "animation")[self.eng.index()], self.store.get("ai_device")
        q, enc, proxy = QUALITY[QUALITIES[self.qual.index()]], self.store.get("encoder"), self.store.get("proxy")
        clusters, texts = list(src_p.clusters), list(src_p.texts)
        stem, ext = os.path.splitext(out)
        ff = ffmpeg_path()
        proj = src_p.clone()                                  # the music settings as they are now
        fps0 = self.st.fps if self.st is not None else 30.0

        brand = B.brand_of(self.store, post.get("kit")) if post and post.get("brand") else None
        client = self.store.get("client_name") or ""

        def job(pr, cancel):
            _pr = pr
            if post:                                       # the render is 75 %, delivering the rest
                pr = lambda v: _pr(v * 0.75)               # noqa: E731
            tmp = tempfile.mkdtemp(prefix="steady_")
            try:
                N = len(clusters)
                sts = []
                for ci, c in enumerate(clusters):
                    st = self.stabs.get(c.take.path)
                    if st is None or st.motion is None:
                        st = Stabilizer(c.take.path)
                        if proxy:
                            st.make_proxy()
                        st.analyze(None, cancel)
                        self.stabs[c.take.path] = st
                    sts.append(st)
                any_audio = any(s.has_audio() for s in sts)
                up = upscale.Upscaler(f, eng, dev) if (f and not aspects) else None
                fmts = list(aspects) or [None]
                fit = None if aspects else (int(sts[0].w * (f or 1)), int(sts[0].h * (f or 1)))
                segs = {x: [] for x in fmts}
                for ci, c in enumerate(clusters):
                    st = sts[ci]
                    d = dict(DEFAULT, **(c.settings or {}))
                    L = None
                    if d["look_path"]:
                        key = (st.path, d["look_path"])
                        L = self.looks.get(key)
                        if L is None:
                            L = Look(imread(d["look_path"]))
                            st.fit_look(L)
                            self.looks[key] = L
                        L.geometry, L.skin = d["look_g"] / 100, d["look_k"] / 100
                    if aspects and st.centers is None:
                        st.ensure_centers(None, cancel)
                    d2 = dict(d, fr_on=bool(aspects), fr_asp=[a in aspects for a in ASPECTS])
                    in_f = int(round(c.take.in_s * st.fps))
                    rm = clip_remap(c, st, in_f)
                    n = max(1, min(int(round(c.length * st.fps)), st.n - in_f)) if rm is None else int(rm[-1]) + 2
                    plan = plan_from_settings(st, d2, L, c, in_f, n)
                    outs = []
                    for x in fmts:
                        pth = os.path.join(tmp, f"seg{ci}_{(x or 'full').replace(':', 'x')}.mp4")
                        outs.append(dict(path=pth, aspect=x))
                        segs[x].append(pth)
                    st.export_many(outs, quality=q, encoder=enc, upscale=up, progress=lambda v, ci=ci: pr((ci + v) / N), cancel=cancel,
                                   plan=plan, frames=(in_f, min(st.n, in_f + n)), texts=texts, time0=c.start, audio=c.audio, fit_size=fit,
                                   ensure_audio=any_audio, remap=rm, speed=getattr(c, "speed", 1.0))
                for x in fmts:
                    final = out if not aspects else f"{stem}_{x.replace(':', 'x')}{ext or '.mp4'}"
                    if len(segs[x]) > 1 and any(cl.transition.get("type", "cut") != "cut" for cl in clusters[1:]):
                        join_segments(segs[x], [cl.length for cl in clusters], [cl.transition for cl in clusters[1:]], final, q, enc, any_audio)
                    elif len(segs[x]) == 1:
                        shutil.move(segs[x][0], final)
                    else:
                        lst = os.path.join(tmp, f"list_{(x or 'full').replace(':', 'x')}.txt")
                        with open(lst, "w", encoding="utf-8") as fh:
                            for pth in segs[x]:
                                fh.write("file '" + pth.replace("\\", "/").replace("'", "'\\''") + "'\n")
                        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                                        "-movflags", "+faststart", final], check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            from . import music as MU
            if MU.settings(proj) or getattr(proj, "sounds", None):     # music and sound effects under everything
                for x in fmts:
                    fpath = out if not aspects else f"{stem}_{x.replace(':', 'x')}{ext or '.mp4'}"
                    tmpm = fpath + ".music.mp4"
                    if MU.mix_into(fpath, tmpm, proj, proj.length, cancel=cancel) == tmpm:
                        os.replace(tmpm, fpath)
            if post:
                finals = {x: (out if not aspects else f"{stem}_{x.replace(':', 'x')}{ext or '.mp4'}") for x in fmts}
                rev = post.get("review")
                done = B.deliver(finals, list(post.get("platforms") or []), brand, bool(post.get("loud")),
                                 lambda v: _pr(0.75 + v * (0.15 if rev else 0.25)), cancel)
                if rev and done:
                    r = os.path.splitext(done[0])[0] + "_review.mp4"
                    B.review_copy(done[0], r, client, progress=lambda v: _pr(0.9 + v * 0.1), cancel=cancel)
                    B.shot_list(os.path.splitext(done[0])[0] + "_shotlist.csv",
                                [(c.start, c.end, c.take.label) for c in clusters],
                                [(x.start, x.start + x.dur, x.text) for x in texts], fps0, client, os.path.basename(stem))
                    done.append(r)
                if post.get("subs"):                       # SRT + VTT next to every delivered video
                    off = B.info(brand["intro"])[3] if brand and brand.get("intro") and os.path.isfile(brand["intro"]) else 0.0
                    for fpath in [x for x in done if x.lower().endswith(".mp4") and not x.endswith("_review.mp4")]:
                        done += B.write_subtitles(texts, os.path.splitext(fpath)[0], off)
                self._last_out = done

        self._last_out = [out] if not aspects else [f"{stem}_{x.replace(':', 'x')}{ext or '.mp4'}" for x in aspects]
        label = "EXPORTING " + (f"{len(aspects)} FORMATS" if aspects else "") + (" + AI UPSCALE" if f and not aspects else "")
        if post and post.get("platforms"):
            label = f"EXPORTING FOR {len(post['platforms'])} PLATFORMS"
        self.start("export", job, label.strip())

    def batch(self):
        if self.busy:
            return
        d = QFileDialog.getExistingDirectory(self, "Choose a folder of videos")
        if not d:
            return
        exts = (".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mts", ".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
        files = [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith(exts) and "_steady" not in f]
        if not files:
            QMessageBox.information(self, "Steady", "No videos found in that folder.")
            return
        outdir = os.path.join(d, "Steady")
        os.makedirs(outdir, exist_ok=True)
        cfg = dict(DEFAULT, **self.capture())
        f, eng, dev = self.factor(), ("photo", "animation")[self.eng.index()], self.store.get("ai_device")
        q, enc = QUALITY[QUALITIES[self.qual.index()]], self.store.get("encoder")
        mx = self.is_max()                                   # Max: the whole edit (look too) and the brand kit
        brand = B.brand_of(self.store) if mx and B.brand_ready(B.brand_of(self.store)) else None
        look_img = imread(cfg["look_path"]) if mx and cfg.get("look_path") and os.path.isfile(cfg["look_path"]) else None

        def job(pr, cancel):
            up = upscale.Upscaler(f, eng, dev) if f else None
            for k, p in enumerate(files):
                s = Stabilizer(p)
                s.make_proxy() if self.store.get("proxy") else None
                s.analyze(lambda v: pr((k + v * 0.3) / len(files)), cancel)
                L = None
                if look_img is not None:
                    L = Look(look_img)
                    s.fit_look(L)
                    L.geometry, L.skin = cfg["look_g"] / 100, cfg["look_k"] / 100
                dst = os.path.join(outdir, os.path.splitext(os.path.basename(p))[0] + "_steady.mp4")
                s.export(dst, quality=q, encoder=enc, upscale=up,
                         progress=lambda v: pr((k + 0.3 + v * (0.55 if brand else 0.7)) / len(files)), cancel=cancel,
                         plan=plan_from_settings(s, dict(cfg, fr_on=False, look_path=cfg["look_path"] if L else ""), L))
                if brand:
                    B.finish(dst, dst + ".part.mp4", brand, None, lambda v: pr((k + 0.85 + v * 0.15) / len(files)), cancel)
                    os.replace(dst + ".part.mp4", dst)

        self.start("batch", job, f"BATCH {len(files)} VIDEOS")

    # ================================================================= misc
    def open_tutorial(self):
        """The tutorial is the guided tour (it replaced the tutorial video)."""
        self.start_guide(resume=True)

    def open_settings(self):
        if self.busy:
            return
        old_theme = T.NAME
        dlg = SettingsDialog(self.store, self.ai_ok, self)
        if dlg.exec():
            if getattr(dlg, "lang_changed", False):
                from PySide6.QtCore import QProcess
                from PySide6.QtWidgets import QMessageBox
                if QMessageBox.question(self, "Language", "Restart Steady now to switch the language?") == QMessageBox.Yes:
                    try:
                        self.autosave()                  # the open project comes back after the restart
                    except Exception:                    # noqa
                        pass
                    from . import updater as _U
                    _U.restart()
                    return
            self.prof = perf.resolve(self.store.get("perf"))
            if getattr(dlg, "theme_changed", False) and not getattr(dlg, "lang_changed", False):
                if self.theme_restart(old_theme):
                    return
            T.apply(old_theme if getattr(dlg, "theme_changed", False) else self.store.get("theme"))
            QApplication.instance().setStyleSheet(T.qss())
            self.refresh_icons()
            self.set_mode(self.store.get("mode"))
            motion.set_enabled(self.store.get("spring") and self.prof["springs"])
            self.engine.configure(width=min(self.store.get("preview_w"), self.prof["preview_cap"]))
            self.ptimer.setInterval(max(10, int(1000 / self.prof["fps_cap"])))
            self.qual.setIndex(QUALITIES.index(self.store.get("quality")))
            for g in self.panels:
                g.update()
            self.home.refresh()
            self.update()
            self.replan()

    def theme_restart(self, old=None):
        """Light and dark are switched with a quick restart (every panel is built in the new colours; the open
        project comes straight back). Returns True when Steady is restarting."""
        from PySide6.QtWidgets import QMessageBox
        name = i18n.t(T.THEME_LABELS.get(self.store.get("theme"), "Dark theme"))
        if QMessageBox.question(self, "Steady", i18n.t("Switch to {} now? Steady restarts and reopens your project.")
                                .replace("{}", name)) == QMessageBox.Yes:
            try:
                self.autosave()
            except Exception:                    # noqa
                pass
            from . import updater as _U
            _U.restart()
            return True
        # later: keep this session as it is; the new theme is used from the next start
        T.apply(old or T.NAME)
        QApplication.instance().setStyleSheet(T.qss())
        for wd in QApplication.instance().allWidgets():
            wd.update()
        return False

    def paintEvent(self, e):
        QPainter(self).fillRect(self.rect(), QColor(T.BG))

    def resizeEvent(self, e):
        if getattr(self, "tour", None) is not None:
            self.tour.setGeometry(self.rect())
        if getattr(self, "sheet", None) is not None and self.sheet.isVisible():
            self.sheet.setGeometry(self.rect())
        if getattr(self, "palette", None) is not None and self.palette.isVisible():
            self.palette.setGeometry(self.rect())
        if getattr(self, "toast", None) is not None and self.toast.isVisible():
            self.toast._place(1.0)
        super().resizeEvent(e)

    def shutdown(self):
        try:
            from . import recovery
            recovery.clean_exit(self if not getattr(self, "_no_last", False) else None)
        except Exception:                                # noqa
            pass
        self.engine.stop()
        self.photo_shutdown()
        self.hours_flush()

    # ================================================================= shortcuts (see shortcuts.TABLE)
    def _typing(self):
        from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QTextEdit
        f = QApplication.focusWidget()
        return isinstance(f, (QLineEdit, QTextEdit, QPlainTextEdit))

    def _in_audio_studio(self):
        return hasattr(self, "audio_studio") and self.stack.currentWidget() is self.audio_studio

    def undo_any(self):
        if self._typing():
            return
        if self._in_audio_studio():           # Ctrl+Z in the Audio studio undoes the sound edit, not the video project
            self.audio_studio.undo()
        elif self.is_photo():
            self.photo_undo()
        else:
            self.undo()

    def redo_any(self):
        if self._typing():
            return
        if self._in_audio_studio():
            self.audio_studio.redo()
        elif self.is_photo():
            self.photo_redo()
        else:
            self.redo()

    def export_any(self):
        if self.is_photo() or self.photo_workspace():
            self.export_photo()
        elif self.ready():
            self.export_clicked()

    def search_for(self, query):
        """Open the Ctrl+K search with something already typed (Home's "New" rows use this)."""
        if query == "__whatsnew":
            self.show_whats_new()
            return
        self.palette.open()
        ed = getattr(self.palette, "edit", None) or getattr(self.palette, "ed", None)
        if ed is not None:
            ed.setText(query)

    def open_palette(self):
        if self.palette.isVisible():
            self.palette.close_()
        else:
            self.palette.open()

    def show_shortcuts(self):
        if self._typing():
            return
        if self.sheet.isVisible():
            self.sheet.close_sheet()
        else:
            self.sheet.open()

    def escape_tool(self):
        if self.sheet.isVisible():
            self.sheet.close_sheet()
            return
        if getattr(self, "tour", None) is not None:
            return
        if self.is_photo():
            pp = self.photo_p
            for b in (pp.b_pick, pp.b_crop):
                if b.isChecked():
                    b.click()
            pp.disarm()
            self._photo_tool("")
        for t in getattr(self, "tools", {}).values():
            t.setChecked(False)
        self.pv.set_tool(None)

    def zoom_fit(self):
        self.pv.zoom_fit()

    def zoom_actual(self):
        self.pv.zoom_actual()

    def zoom_keys(self, seq):
        c = QPointF(self.pv.width() / 2, self.pv.height() / 2)
        self.pv.zoom_by(1.25 if seq in ("Ctrl++", "Ctrl+=") else 0.8, c)

    def _photo_key_tool(self, button, tab):
        if not self.is_photo() or self._typing():
            return False
        from .photo_panel import TABS as _T
        self.photo_p.show_tab(_T.index(tab))
        button.click()
        return True

    def tool_select(self):
        if not self._photo_key_tool(self.photo_p.b_select, "LOCAL") and not self._typing() and not self.is_photo():
            self.pick_file()                                 # O still opens a file outside the photo editor

    def tool_remove(self):
        self._photo_key_tool(self.photo_p.b_remove, "RETOUCH")

    def brush_keys(self, sq):
        if not self._typing():
            self.photo_brush_step(-1 if sq == "[" else 1)

    def tool_heal(self):
        self._photo_key_tool(self.photo_p.b_heal, "RETOUCH")

    def tool_brush(self):
        self._photo_key_tool(self.photo_p.b_paint, "LOCAL")

    def tool_wb(self):
        self._photo_key_tool(self.photo_p.b_pick, "LIGHT")

    def tool_crop(self):
        self._photo_key_tool(self.photo_p.b_crop, "GEOM")

    def toggle_mask(self):
        if self.is_photo() and not self._typing():
            from .photo_panel import TABS as _T
            self.photo_p.show_tab(_T.index("LOCAL"))
            self.photo_p.b_showmask.click()


UI_SCALES = (0.75, 0.85, 1.0, 1.15)


def close_splash():
    """Steady.exe shows a splash the instant it is clicked; close it once our own window is up."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        h = ctypes.windll.user32.FindWindowW("SteadySplash", None)
        if h:
            ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)      # WM_CLOSE
    except Exception:                                                # noqa
        pass


def main():
    # Interface size (Settings): Qt scales every pixel, font and icon together. Windows' own display
    # scaling (often 150 % on laptops) still applies on top, so the default is a little smaller than 1.
    if "QT_SCALE_FACTOR" not in os.environ:
        try:
            sc = float(Store().get("ui_scale"))
            if sc in UI_SCALES and sc != 1.0:
                os.environ["QT_SCALE_FACTOR"] = str(sc)
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("Steady")
    T.load_fonts()
    app.setStyleSheet(T.qss())
    app.setFont(T.mono(12))
    ic = os.path.join(T.ASSETS, "steady.png")
    if os.path.isfile(ic):
        app.setWindowIcon(QIcon(ic))
    install_hook(app)
    store = Store()
    from . import i18n
    i18n.load(store.get("lang") or i18n.system_lang())
    i18n.install(app)
    i18n.watch_windows(app)
    T.apply(store.get("theme"))
    app.setStyleSheet(T.qss())
    want_tour = False
    fresh = bool(store.get("first_run"))
    if store.get("first_run"):
        close_splash()
        from .onboard import SetupWizard
        wiz = SetupWizard(store)
        wiz.exec()
        want_tour = getattr(wiz, "want_tour", False)
        T.apply(store.get("theme"))
        app.setStyleSheet(T.qss())
        if store.get("lang") and store.get("lang") != i18n.LANG:    # chosen in the wizard: switch before building
            i18n.load(store.get("lang"))
            i18n.install(app)
    prof = perf.resolve(store.get("perf"))
    w = Main(store)
    i18n.retranslate(w)
    w.show()
    close_splash()
    opening_file = len(sys.argv) > 1 and os.path.isfile(sys.argv[1])
    tour_next = want_tour or (not store.get("guide_done") and not store.get("first_run"))
    if store.get("intro") and T.motion() and not fresh and not opening_file and not tour_next:
        from . import version_label as _vl
        from .intro import Intro
        Intro(w, _vl()).start()
    from . import whatsnew
    if fresh or tour_next:
        whatsnew.maybe_show(w, fresh=True)          # first start: the wizard and the tour are the welcome
    else:
        QTimer.singleShot(1700, lambda: whatsnew.maybe_show(w))
    from . import updater
    updater.mark_good()                          # an in-app update opened fine: keep it
    if updater.due(store):
        QTimer.singleShot(4000, w.check_updates)
    w._upd_timer = QTimer(w, interval=4 * 3600 * 1000)              # and again every 4 hours while it stays open
    w._upd_timer.timeout.connect(lambda: updater.due(store, 3 * 3600) and w.check_updates())
    w._upd_timer.start()
    if want_tour or (not store.get("guide_done") and not store.get("first_run")):
        QTimer.singleShot(150, w.start_guide)
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        w.new_project(sys.argv[1])
    else:
        QTimer.singleShot(300, w.restore_session)
    app.aboutToQuit.connect(w.shutdown)
    app.aboutToQuit.connect(i18n.save_harvest)
    sys.exit(app.exec())
