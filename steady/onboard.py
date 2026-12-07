"""First-run experience: a short setup wizard, then a guided tour drawn over the real interface.

SetupWizard  - language, welcome, look, this computer (what is installed), sound & updates, ready; writes the store.
Guide        - a dim overlay with a cut-out around one real widget at a time and a caption card next to it.
Both are skippable and can be re-opened from Settings or the Home screen."""
import os

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import perf
from .settings import PERF_MODES
from . import theme as T
from .dots import DotLabel
from .widgets import Segmented, hairline


# ===================================================================== wizard
class _Pane(QWidget):
    def __init__(self, title, sub):
        super().__init__()
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)
        t = QLabel(title)
        t.setStyleSheet("font-size: 24px; font-weight: 700;")
        t.setWordWrap(True)
        s = QLabel(sub)
        s.setObjectName("muted")
        s.setWordWrap(True)
        s.setStyleSheet("font-size: 13px;")
        self.v.addWidget(t)
        self.v.addWidget(s)
        self.v.addSpacing(4)

    def add(self, w):
        self.v.addWidget(w)

    def stretch(self):
        self.v.addStretch()


class _Steps(QWidget):
    """One Led per step, lit up to where you are, with the step names under them."""

    def __init__(self, names):
        super().__init__()
        self.names, self.i = names, 0
        self.setFixedHeight(40)

    def set(self, i):
        self.i = i
        self.update()

    def paintEvent(self, e):
        from PySide6.QtCore import QPointF
        from . import i18n
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.names)
        w = self.width() / n
        p.setFont(T.mono(8, True, 1.2))
        for k, name in enumerate(self.names):
            cx = w * k + w / 2
            on = k <= self.i
            if k < n - 1:
                p.setPen(QPen(QColor(T.GREEN if k < self.i else T.LINE2), 1.4))
                p.drawLine(QPointF(cx + 7, 9), QPointF(cx + w - 7, 9))
            p.setPen(Qt.NoPen)
            if k == self.i:
                g = QColor(T.GREEN)
                g.setAlpha(60)
                p.setBrush(g)
                p.drawEllipse(QPointF(cx, 9), 8, 8)
            p.setBrush(QColor(T.GREEN) if on else QColor(T.LINE2))
            p.drawEllipse(QPointF(cx, 9), 4, 4)
            p.setPen(QColor(T.TEXT if k == self.i else T.FAINT))
            txt = i18n.t(name) if not i18n.is_rtl() else i18n.t(name)
            fm = p.fontMetrics()
            p.drawText(QPointF(cx - fm.horizontalAdvance(txt) / 2, 34), txt)


class _LangTile(QPushButton):
    def __init__(self, code, native, hello):
        super().__init__()
        self.code = code
        self.setCheckable(True)
        self.setMinimumHeight(64)
        self.setCursor(Qt.PointingHandCursor)
        self.setText(f"{native}\n{hello}")
        self.setStyleSheet("QPushButton { text-align: center; font-size: 13px; padding: 8px; }")


class ModeCard(QPushButton):
    """Simple or Pro, shown as the real editor: a screenshot of that workspace (assets/onboard), a name, what it
    is for. The picked card has a green frame; hovering lifts it a little."""

    def __init__(self, key, title, sub, image):
        super().__init__()
        from PySide6.QtGui import QPixmap
        self.key, self.title_, self.sub = key, title, sub
        self.pix = QPixmap(image) if os.path.isfile(image) else None
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(250, 230)
        from PySide6.QtWidgets import QSizePolicy
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName(title)
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        from . import i18n
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self._hover and not on:
            r = r.adjusted(0, -1, 0, -1)
        p.setPen(QPen(QColor(T.GREEN if on else (T.LINE2 if self._hover else T.LINE)), 2 if on else 1))
        p.setBrush(QColor(T.SEL if on else (T.OVER if self._hover else T.PANEL)))
        p.drawRoundedRect(r, 14, 14)
        img = QRectF(r.left() + 12, r.top() + 12, r.width() - 24, r.height() - 94)
        clip = QPainterPath()
        clip.addRoundedRect(img, 8, 8)
        p.save()
        p.setClipPath(clip)
        p.fillRect(img, QColor(T.BG))
        if self.pix is not None and not self.pix.isNull():
            pw, ph = self.pix.width(), self.pix.height()
            sc = max(img.width() / pw, img.height() / ph)
            p.drawPixmap(QRectF(img.left(), img.top(), pw * sc, ph * sc), self.pix, QRectF(self.pix.rect()))
        p.restore()
        p.setPen(QPen(QColor(T.LINE), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(img, 8, 8)
        x = r.left() + 18
        rtl = i18n.is_rtl()
        al = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignVCenter | Qt.AlignAbsolute
        p.setPen(QColor(T.GREEN if on else T.TEXT))
        p.setFont(T.ui_font(17, True))
        p.drawText(QRectF(x, img.bottom() + 12, r.width() - 36, 24), al, i18n.t(self.title_))
        if on:                                            # a check in the corner of the chosen one
            c = QRectF(r.right() - 40, img.bottom() + 14, 22, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.GREEN))
            p.drawEllipse(c)
            p.setPen(QPen(QColor(T.ON), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            from PySide6.QtCore import QPointF
            p.drawPolyline([QPointF(c.left() + 6, c.center().y()), QPointF(c.center().x() - 1, c.bottom() - 7),
                            QPointF(c.right() - 5, c.top() + 7)])
        p.setPen(QColor(T.MUTED))
        p.setFont(T.ui_font(12))
        p.drawText(QRectF(x, img.bottom() + 38, r.width() - 36, 40), al | Qt.TextWordWrap, i18n.t(self.sub))


HELLO = {"en": "Welcome", "ar": "أهلاً بك", "fr": "Bienvenue", "es": "Bienvenido", "de": "Willkommen", "it": "Benvenuto",
         "pt": "Bem-vindo", "ur": "خوش آمدید", "hi": "स्वागत है", "tr": "Hoş geldiniz", "ru": "Добро пожаловать"}


class SetupWizard(QDialog):
    """Runs once on the very first launch (and from Settings). Writes straight into the settings store.

    LANGUAGE -> WELCOME -> LOOK -> THIS COMPUTER -> SOUND & UPDATES -> READY. Choosing a language rebuilds the
    wizard in that language at once; the theme previews live."""
    STEPS = ["Language", "Workspace", "Ready"]
    ROUTE = [0, 2, 5]      # the pages people see: language, workspace, ready. The others keep their defaults
                           # (Settings has every one of them), so Steady is open for editing in three clicks.

    def __init__(self, store, parent=None):
        super().__init__(parent)
        from .widgets import pop_in as _pop
        _pop(self)
        if parent is not None:                 # "Run setup again" from Settings: every page
            self.ROUTE = [0, 1, 2, 3, 4, 5]
            self.STEPS = ["Language", "Welcome", "Workspace", "This computer", "Sound & updates", "Ready"]
        self.s = store
        from . import i18n
        self._lang0 = i18n.LANG
        self.lang_changed = False
        self.want_tour = False                 # straight to editing; the tour is one click away in More
        self.setWindowTitle("Welcome to Steady")
        self.setObjectName("root")
        self.setModal(True)
        self.resize(980, 700)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(34, 28, 34, 24)
        self.root.setSpacing(16)
        self._build(0)

    # ---------------------------------------------------------------- building (again after a language change)
    def _clear(self):
        while self.root.count():
            it = self.root.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
            elif it.layout() is not None:
                lay = it.layout()
                while lay.count():
                    x = lay.takeAt(0)
                    if x.widget() is not None:
                        x.widget().deleteLater()

    def _build(self, page):
        from . import i18n
        store = self.s
        self._clear()
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
        head = QHBoxLayout()
        head.addWidget(DotLabel("STEADY", cell=4.0, bold=True))
        head.addStretch()
        from . import version_label as _vl
        ver = QLabel(f"Steady {_vl()}")
        ver.setObjectName("faint")
        ver.setFont(T.mono(10, True, 2))
        head.addWidget(ver)
        self.root.addLayout(head)
        self.steps = _Steps(self.STEPS)
        self.root.addWidget(self.steps)
        self.stack = QStackedWidget()
        self.root.addWidget(self.stack, 1)

        # 1 - language
        p = _Pane(i18n.t("Choose your language."), i18n.t("Every menu, button and help text follows it. You can change it later in Settings."))
        grid = QWidget()
        from PySide6.QtWidgets import QGridLayout
        g = QGridLayout(grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(8)
        self.lang_tiles = []
        cur = i18n.LANG
        for k, (code, native) in enumerate(i18n.LANGS.items()):
            tile = _LangTile(code, native, HELLO.get(code, ""))
            tile.setChecked(code == cur)
            tile.clicked.connect(lambda _=False, c=code: self._lang(c))
            g.addWidget(tile, k // 4, k % 4)
            self.lang_tiles.append(tile)
        p.add(grid)
        p.stretch()
        self.stack.addWidget(p)

        # 2 - welcome
        p = _Pane(i18n.t("A video, photo and audio editor that runs on your own computer."),
                  i18n.t("Nothing is uploaded, nothing needs an account, and it keeps working with the internet off."))
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(16)
        from .icons import icon as _icon
        for ic, ttl, txt in (("stab", "Stabilize", "Shaky footage becomes smooth - and you watch Steady track it, live."),
                             ("film", "Edit", "Cut, speed ramps, titles in 90 fonts with real 3D depth, titles that follow moving objects."),
                             ("sparkle", "Look", "One-click cinematic looks and effects that take hours of nodes elsewhere: glow, star filter, HDR, film."),
                             ("music", "Audio", "A full audio studio: clean voices, remove noise and hum, loudness for every platform, reverb, beats."),
                             ("photo", "Photo", "A photo editor with the same looks, AI cut-outs, healing and an upscaler.")):
            r = QHBoxLayout()
            r.setSpacing(14)
            disc = QLabel()
            disc.setFixedSize(36, 36)
            disc.setAlignment(Qt.AlignCenter)
            disc.setPixmap(_icon(ic, T.GREEN, 18).pixmap(18, 18))
            disc.setStyleSheet(f"background:{T.SEL}; border-radius:10px;")
            col = QVBoxLayout()
            col.setSpacing(2)
            a = QLabel(ttl)
            a.setStyleSheet("font-size: 14px; font-weight: 600;")
            lb = QLabel(txt)
            lb.setWordWrap(True)
            lb.setObjectName("muted")
            col.addWidget(a)
            col.addWidget(lb)
            r.addWidget(disc, 0, Qt.AlignTop)
            r.addLayout(col, 1)
            bl.addLayout(r)
        p.add(box)
        p.stretch()
        self.stack.addWidget(p)

        # 3 - workspace: Simple or Pro, shown as the real thing
        p = _Pane(i18n.t("Pick your workspace."),
                  i18n.t("Switch any time with Simple / Pro / Max in the top bar."))
        shots = os.path.join(T.ASSETS, "onboard")
        cards = QWidget()
        ch = QHBoxLayout(cards)
        ch.setContentsMargins(0, 0, 0, 0)
        ch.setSpacing(16)
        self.card_simple = ModeCard("simple", "Simple", "The essentials, big and clear: stabilise, looks, titles, export. "
                                    "Best if you are new to editing.", os.path.join(shots, "simple.jpg"))
        self.card_pro = ModeCard("pro", "Pro", "Every tool in front of you: track headers, media bin, transcript "
                                 "cutting, pacing, branches, masks.", os.path.join(shots, "pro.jpg"))
        self.card_max = ModeCard("max", "Max", "Pro plus tools for client work: brand kit, every platform at once, "
                                 "review copies, templates and hours. Free for a limited time.", os.path.join(shots, "max.jpg"))
        for c in (self.card_simple, self.card_pro, self.card_max):
            c.clicked.connect(lambda _=False, k=c.key: self._mode_pick(k))
            ch.addWidget(c, 1)
        p.v.addWidget(cards, 1)
        from . import modes as _M
        self.mode = Segmented(["Simple", "Pro", "Max"], _M.index(store.get("mode")))   # kept: _finish reads it
        self.mode.hide()
        self._mode_pick(_M.norm(store.get("mode")))
        rowl = QHBoxLayout()
        rowl.setSpacing(16)
        self.theme = Segmented(["Dark theme", "Light theme"], 1 if store.get("theme") == "light" else 0)
        self.theme.changed.connect(self._theme)
        cur_sc = float(store.get("ui_scale") or 0.85)
        self.uiscale = Segmented(["75%", "85%", "100%", "115%"],
                                 [0.75, 0.85, 1.0, 1.15].index(cur_sc) if cur_sc in (0.75, 0.85, 1.0, 1.15) else 1)
        for cap, w in (("Appearance", self.theme), ("Interface size", self.uiscale)):
            col = QVBoxLayout()
            col.setSpacing(6)
            lab = QLabel(cap)
            lab.setObjectName("cap")
            col.addWidget(lab)
            col.addWidget(w)
            rowl.addLayout(col, 1)
        p.v.addLayout(rowl)
        self.mode_note = QLabel("")
        self.mode_note.hide()
        self.stack.addWidget(p)

        # 4 - this computer
        pr = perf.profile()
        p = _Pane(i18n.t("This computer."),
                  i18n.t("Steady measured this PC and suggests") + f" {i18n.t(pr['name'])}. " +
                  i18n.t("Eco keeps older laptops smooth; Quality uses the full preview resolution."))
        modes = [m[0].capitalize() for m in PERF_MODES]
        cur_p = [m[1] for m in PERF_MODES].index(store.get("perf")) if store.get("perf") in [m[1] for m in PERF_MODES] else 0
        self.perf = Segmented(modes, cur_p)
        p.add(self.perf)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        self.out = QLabel(store.get("out_dir") or i18n.t("Next to the original video"))
        self.out.setObjectName("muted")
        b = QPushButton("CHOOSE FOLDER")
        b.clicked.connect(self._pick)
        rl.addWidget(self.out, 1)
        rl.addWidget(b)
        lab = QLabel("EXPORTS ARE SAVED TO")
        lab.setObjectName("cap")
        p.add(lab)
        p.add(row)
        lab = QLabel("WHAT IS INSTALLED")
        lab.setObjectName("cap")
        p.add(lab)
        self.checks = QLabel(i18n.t("Checking..."))
        self.checks.setFont(T.mono(11, False, 0.5))
        self.checks.setTextFormat(Qt.RichText)
        self.checks.setWordWrap(True)
        p.add(self.checks)
        p.stretch()
        self.stack.addWidget(p)

        # 5 - sound and updates
        p = _Pane(i18n.t("Sound and updates."),
                  i18n.t("Updates are checked once a day with one small request to GitHub - nothing about you is sent - and Steady "
                         "always asks before installing anything."))
        from .widgets import Toggle
        self.t_sound = Toggle(store.get("preview_sound"))
        self.t_scope = Toggle(store.get("live_scope"))
        self.t_upd = Toggle(store.get("update_check"))
        for name, tg, note in (("Sound in the preview", self.t_sound, "Hear the clip while you watch it."),
                               ("Show live analysis", self.t_scope, "Watch what Steady tracks while it analyses a clip."),
                               ("Check for updates", self.t_upd, "New versions install from inside Steady in seconds.")):
            r = QWidget()
            rh = QHBoxLayout(r)
            rh.setContentsMargins(0, 4, 0, 4)
            v = QVBoxLayout()
            v.setSpacing(2)
            a = QLabel(name)
            a.setFont(T.mono(11, True, 1))
            bnote = QLabel(note)
            bnote.setObjectName("muted")
            v.addWidget(a)
            v.addWidget(bnote)
            rh.addLayout(v, 1)
            rh.addWidget(tg)
            p.add(r)
        p.stretch()
        self.stack.addWidget(p)

        # 6 - ready
        p = _Pane(i18n.t("Ready."),
                  i18n.t("Open a video, a photo or a song from Home - or drop it on the window. Press Ctrl+K any time to search "
                         "every tool, look and effect."))
        self.tour = Segmented(["SHOW ME AROUND FIRST", "I'LL EXPLORE MYSELF"], 0 if self.want_tour else 1)
        p.add(self.tour)
        p.stretch()
        self.stack.addWidget(p)

        self.root.addWidget(hairline())
        nav = QHBoxLayout()
        self.b_skip = QPushButton("SKIP SETUP")
        self.b_skip.setObjectName("ghost")
        self.b_skip.clicked.connect(self._finish)
        self.b_back = QPushButton("BACK")
        self.b_back.clicked.connect(lambda: self.go(-1))
        self.b_next = QPushButton("NEXT")
        self.b_next.setObjectName("primary")
        self.b_next.clicked.connect(lambda: self.go(1))
        nav.addWidget(self.b_skip)
        nav.addStretch()
        nav.addWidget(self.b_back)
        nav.addWidget(self.b_next)
        self.root.addLayout(nav)
        self.stack.setCurrentIndex(page)
        self._sync()
        from . import i18n as _i
        _i.retranslate(self)

    # ---------------------------------------------------------------- helpers
    def _lang(self, code):
        from PySide6.QtWidgets import QApplication
        from . import i18n
        for t_ in self.lang_tiles:
            t_.setChecked(t_.code == code)
        if code == i18n.LANG:
            return
        i18n.load(code)
        app = QApplication.instance()
        if app:
            i18n.install(app)
        self.lang_changed = code != self._lang0
        self.s.set("lang", code)
        self._build(0)

    def _installed(self):
        """A plain checklist of what this install has, so nobody wonders later why something is missing."""
        from . import i18n
        rows = []

        def add(ok, name, note=""):
            col = T.GREEN if ok else "#f2c14e"
            rows.append(f"<span style='color:{col}'>&#9679;</span>&nbsp; {i18n.t(name)}"
                        + (f" <span style='color:{T.FAINT}'>- {i18n.t(note)}</span>" if note else ""))
        add(True, "Stabilizer, editor, looks and effects")
        try:
            from . import fonts
            add(len(fonts.entries("All")) > 50, f"{len(fonts.entries('All'))} fonts with 3D text")
        except Exception:                                            # noqa
            add(False, "Font library", "missing")
        try:
            import sounddevice  # noqa
            add(True, "Audio studio and sound output")
        except Exception:                                            # noqa
            add(False, "Audio studio", "edits work; no sound device found")
        try:
            from . import segment
            add(segment.available(), "AI cut-out (subject, sky, background)")
        except Exception:                                            # noqa
            add(False, "AI cut-out")
        try:
            from . import neural_fill
            add(neural_fill.available(), "AI edge fill")
        except Exception:                                            # noqa
            add(False, "AI edge fill")
        try:
            from . import upscale
            add(upscale.available(), "AI upscaler")
        except Exception:                                            # noqa
            add(False, "AI upscaler")
        try:
            from .transcript import whisper_available
            add(whisper_available(), "Speech to text", "its language model downloads once, the first time you transcribe")
        except Exception:                                            # noqa
            add(False, "Speech to text")
        try:
            from .core import detect_encoder, ffmpeg_path
            enc = detect_encoder(ffmpeg_path())
            names = {"h264_nvenc": "Nvidia graphics", "h264_qsv": "Intel graphics", "h264_amf": "Amd graphics",
                     "h264_videotoolbox": "Apple media engine"}
            add(True, "Fast export on " + names.get(enc, "the processor"))
        except Exception:                                            # noqa
            pass
        self.checks.setText("<br>".join(rows))

    def _theme(self, i):
        from PySide6.QtWidgets import QApplication
        T.apply("light" if i == 1 else "dark")
        app = QApplication.instance()
        if app:
            app.setStyleSheet(T.qss())
            for w in app.allWidgets():
                w.update()

    def _mode_pick(self, key):
        self.card_simple.setChecked(key == "simple")
        self.card_pro.setChecked(key == "pro")
        self.card_max.setChecked(key == "max")
        self.mode.setIndex(("simple", "pro", "max").index(key))

    def _mode_note(self, i):
        from . import i18n
        self.mode_note.setText(i18n.t("Shows: stabilize, subject, framing, titles, looks, effects, audio, export.")
                               if i == 0 else
                               i18n.t("Shows everything: clone vibe, gyro, transcript cutting, pacing, branching, manifest, masks, per-clip animation.")
                               if i == 1 else
                               i18n.t("Everything in Pro, plus brand kit, platform exports, client review copies, templates and hours."))

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, "Save exports to")
        if d:
            self.s.set("out_dir", d)
            self.out.setText(d)

    def _sync(self):
        i = self.stack.currentIndex()
        pos = self.ROUTE.index(i) if i in self.ROUTE else 0
        self.steps.set(pos)
        self.b_back.setVisible(pos > 0)
        self.b_next.setText("START EDITING" if pos == len(self.ROUTE) - 1 else "NEXT")
        if i == 3 and "&#9679;" not in self.checks.text():
            from PySide6.QtCore import QTimer
            QTimer.singleShot(60, self._installed)

    def go(self, d):
        cur = self.stack.currentIndex()
        pos = (self.ROUTE.index(cur) if cur in self.ROUTE else 0) + d
        if pos >= len(self.ROUTE):
            return self._finish()
        self.stack.setCurrentIndex(self.ROUTE[max(0, pos)])
        self._sync()

    def _finish(self):
        s = self.s
        from . import i18n
        s.set("theme", "light" if self.theme.index() == 1 else "dark")
        s.set("lang", i18n.LANG)
        self.lang_changed = i18n.LANG != self._lang0
        s.set("ui_scale", [0.75, 0.85, 1.0, 1.15][self.uiscale.index()])
        s.set("mode", ("simple", "pro", "max")[self.mode.index()])
        s.set("perf", PERF_MODES[self.perf.index()][1])
        s.set("preview_sound", self.t_sound.isChecked())
        s.set("live_scope", self.t_scope.isChecked())
        s.set("update_check", self.t_upd.isChecked())
        s.set("first_run", False)
        self.want_tour = self.tour.index() == 0
        self.accept()


# ====================================================================== guide
class Guide(QWidget):
    """Dim overlay with a hole around `widget`, plus a caption card. Steps are (widget_getter, title, text)."""
    finished = Signal()

    def __init__(self, parent, steps):
        super().__init__(parent)
        self.steps, self.i = [s for s in steps if s], 0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setGeometry(parent.rect())
        self.card = QWidget(self)
        self.card.setObjectName("guidecard")
        v = QVBoxLayout(self.card)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(9)
        self.step_lab = QLabel("")
        self.step_lab.setObjectName("cap")
        self.title = QLabel("")
        self.title.setFont(T.mono(15, True, 1.2))
        self.body = QLabel("")
        self.body.setWordWrap(True)
        self.body.setObjectName("muted")
        self.body.setFont(T.mono(12))
        v.addWidget(self.step_lab)
        v.addWidget(self.title)
        v.addWidget(self.body)
        row = QHBoxLayout()
        self.b_skip = QPushButton("SKIP TOUR")
        self.b_skip.setObjectName("ghost")
        self.b_skip.clicked.connect(self.done_)
        self.b_next = QPushButton("NEXT")
        self.b_next.setObjectName("primary")
        self.b_next.clicked.connect(self.next_)
        row.addWidget(self.b_skip)
        row.addStretch()
        row.addWidget(self.b_next)
        v.addLayout(row)
        self.card.setFixedWidth(360)
        self._place()

    def target(self):
        g = self.steps[self.i][0]
        w = g() if callable(g) else g
        if w is None or not w.isVisible():
            return None
        tl = w.mapTo(self.parent(), QPoint(0, 0))
        return QRect(tl, w.size()).adjusted(-8, -8, 8, 8)

    def _place(self):
        _, title, text = self.steps[self.i]
        self.step_lab.setText(f"STEP {self.i + 1} OF {len(self.steps)}")
        self.title.setText(title)
        self.body.setText(text)
        self.b_next.setText("DONE" if self.i == len(self.steps) - 1 else "NEXT")
        self.card.adjustSize()
        r = self.target()
        W, H = self.width(), self.height()
        cw, ch = self.card.width(), self.card.height()
        if r is None:
            self.card.move((W - cw) // 2, (H - ch) // 2)
        else:
            x = r.right() + 22 if r.right() + 22 + cw < W - 16 else r.left() - cw - 22
            y = r.center().y() - ch // 2
            if x < 16:
                x = max(16, min(W - cw - 16, r.center().x() - cw // 2))
                y = r.bottom() + 20 if r.bottom() + 20 + ch < H - 16 else r.top() - ch - 20
            self.card.move(max(16, min(W - cw - 16, x)), max(16, min(H - ch - 16, y)))
        self.anim = QPropertyAnimation(self.card, b"pos", self)
        self.anim.setDuration(220)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.update()

    def next_(self):
        if self.i >= len(self.steps) - 1:
            return self.done_()
        self.i += 1
        self._place()

    def done_(self):
        self.finished.emit()
        self.hide()
        self.deleteLater()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Escape,):
            self.done_()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space, Qt.Key_Right):
            self.next_()

    def mousePressEvent(self, e):
        r = self.target()
        if r is None or not r.contains(e.position().toPoint()):
            self.next_()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        r = self.target()
        if r is not None:
            hole = QPainterPath()
            hole.addRoundedRect(QRectF(r), 10, 10)
            path = path.subtracted(hole)
        p.fillPath(path, QColor(0, 0, 0, 165 if not T.is_light() else 120))
        if r is not None:
            p.setPen(QPen(QColor(T.GREEN), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(r), 10, 10)
        # card surface
        cr = QRectF(self.card.geometry())
        p.setPen(QPen(QColor(T.LINE2), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawRoundedRect(cr, 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.GREEN))
        p.drawRoundedRect(QRectF(cr.left(), cr.top(), 4, cr.height()), 2, 2)
