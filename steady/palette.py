"""The command palette (Ctrl+K): type a few letters and run anything - a tool, a look, an effect, a transition,
a setting, a photo tab. It searches Steady's own words in the current language, so it also answers
"where is ...?" without the tour.

Every command is (title, group, hint, callable, available()). Fuzzy matching: all typed characters must appear
in order; tight runs and word starts score higher."""
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from . import i18n
from . import theme as T


def score(q, text):
    """Fuzzy score of query q in text (0 = no match)."""
    if not q:
        return 1.0
    q, t = q.lower(), text.lower()
    if q in t:
        return 100.0 - t.index(q) + (20 if t.startswith(q) else 0) - len(t) * 0.05
    i, s, run, prev = 0, 0.0, 0, -2
    for j, ch in enumerate(t):
        if i < len(q) and ch == q[i]:
            run = run + 1 if j == prev + 1 else 1
            s += 1 + run * 2 + (4 if j == 0 or t[j - 1] in " -/&" else 0)
            prev = j
            i += 1
    return s if i == len(q) else 0.0


PREFIXES = ("Title style", "Look", "Effect", "Transition", "Clip move", "Photo", "Audio", "Speed ramp", "Speed", "Theme", "Mode")


def shown(title):
    """A command's name in the current language ("Look: Moonlight" -> both halves translated)."""
    if ":" in title and title.split(":", 1)[0] in PREFIXES:
        head, tail = title.split(":", 1)
        return f"{i18n.t(head)}: {i18n.t(tail.strip())}"
    return i18n.t(title)


def build(w):
    """All commands for window w (rebuilt each time the palette opens, so it reflects the current state)."""
    C = []

    def add(title, group, run, hint="", ok=lambda: True):
        C.append((title, group, hint, run, ok))

    video = lambda: not w.is_photo() and getattr(w, "cl", None) is not None
    photo = lambda: w.is_photo()
    # ---- general
    add("Open a video or photo", "File", w.pick_file, "Ctrl+O")
    add("Open a photo", "File", w.pick_photo)
    add("Export / save photo", "File", w.export_any, "Ctrl+E")
    add("Settings", "Steady", w.open_settings, "Ctrl+,")
    add("Guided tour", "Steady", lambda: w.start_guide(resume=False))
    add("Keyboard shortcuts", "Steady", w.show_shortcuts, "F1")
    add("Undo", "Edit", w.undo_any, "Ctrl+Z")
    add("Redo", "Edit", w.redo_any, "Ctrl+Y")
    add("Fit to window", "View", w.zoom_fit, "Ctrl+0")
    add("Actual pixels (100%)", "View", w.zoom_actual, "Ctrl+1")
    add("Batch-stabilize a folder", "File", w.batch)
    add("Open audio in the Audio studio", "Audio", w.pick_audio)
    add("Check for updates", "Steady", lambda: w.check_updates(manual=True))
    add("What's new", "Steady", w.show_whats_new)
    add("Report a problem", "Steady", lambda: __import__("steady.feedback", fromlist=["x"]).report(w))
    add("Cut out the background", "Photo", w.photo_cutout, "transparent PNG", ok=photo)
    # ---- audio: one-click tools on the selected clip's sound
    from . import audio_fx as AF

    def clip_audio(k):
        if w.cl is None or w.is_photo():
            return
        w.set_context("audio", w.cur)
        ch = list(getattr(w.cl.audio, "chain", []) or [])
        if k not in ch:
            ch.append(k)
        w.cl.audio.chain = ch
        w.audio_p.load(w.cl.audio)
        w.say(AF.CATALOGUE[k][0])
    for k in getattr(w.audio_p, "CHIPS", []):
        add(f"Audio: {AF.CATALOGUE[k][0]}", "Audio", lambda k=k: clip_audio(k), AF.CATALOGUE[k][2], ok=video)
    add("Edit this clip's sound in the Audio studio", "Audio", w.edit_clip_audio, ok=video)
    # ---- speed
    from . import speed as SP
    for k in SP.RAMP_KEYS:
        add(f"Speed ramp: {SP.RAMPS[k][0]}", "Speed", lambda k=k: (w.rail_picked("clip"), w._ramp_picked(k)), SP.RAMPS[k][1], ok=video)
    for v in SP.SPEEDS:
        add(f"Speed: {v:g}x", "Speed", lambda v=v: (w.rail_picked("clip"), w._retime(speed=v)), ok=video)
    add("Pin the selected title to a moving object", "Titles", w.pin_text, ok=video)
    add("Auto captions from speech", "Titles", w.make_captions, ok=video)
    from .titles import PRESETS

    def title_style(key, d):
        w.rail_picked("text")                       # selects the last title, or makes one
        w.push_undo()
        w.text_p._apply_style(dict(d), key)
    for key, lab, d in PRESETS:
        add(f"Title style: {lab}", "Titles", lambda key=key, d=d: title_style(key, d), ok=video)
    # ---- video tools (the rail)
    for key, title in (("stabilize", "Stabilize"), ("subject", "Lock onto a subject"), ("colour", "Looks & colour"),
                       ("fx", "Effects"), ("frame", "Reframe for 9:16 / 1:1"), ("text", "Add a title"),
                       ("clip", "Transitions and clip moves"), ("output", "Export settings & AI upscale")):
        add(title, "Video", lambda k=key: w.rail_picked(k), ok=video)
    from . import looks as L
    for n in L.NAMES:
        def apply_look(n=n):
            if w.is_photo():
                w.photo_p.show_tab(__import__("steady.photo_panel", fromlist=["x"]).TABS.index("LOOKS"))
                w.photo_p.looks._pick(n)
            else:
                w.rail_picked("colour")
                w.g_looks._pick(n)
        add(f"Look: {n}", "Looks", apply_look, L.LOOKS[n][0])
    from . import fx as FX
    for key, label, grp, vid, _tip in FX.EFFECTS:
        def go_fx(key=key):
            if w.is_photo():
                from .photo_panel import TABS
                w.photo_p.show_tab(TABS.index("FX"))
                if key in w.photo_p.fx_panel.tiles:
                    w.photo_p.fx_panel.add(key)
            else:
                w.rail_picked("fx")
                if key in w.fx_panel.tiles:
                    w.fx_panel.add(key)
        add(f"Effect: {label}", "Effects", go_fx, grp, ok=(video if vid else lambda: True))
    from .join import TRANS_LABELS
    for i, lab in enumerate(TRANS_LABELS):
        def set_tr(i=i):
            w.rail_picked("clip")
            w.trans_seg.setCurrentIndex(i)
        add(f"Transition: {lab}", "Transitions", set_tr, ok=video)
    from .core import CLIP_ANIM_LABELS
    for i, lab in enumerate(CLIP_ANIM_LABELS):
        def set_mv(i=i):
            w.rail_picked("clip")
            w.anim_seg.setCurrentIndex(i)
        add(f"Clip move: {lab}", "Clip moves", set_mv, ok=video)
    # ---- photo
    from .photo_panel import TABS, TAB_LABELS
    for t, lab in zip(TABS, TAB_LABELS):
        add(f"Photo: {lab.title()}", "Photo", lambda t=t: w.photo_p.show_tab(TABS.index(t)), ok=photo)
    add("Select an object (click it)", "Photo", w.tool_select, "O", ok=photo)
    add("Remove an object (click it)", "Photo", w.tool_remove, "X", ok=photo)
    add("Portrait mode: blur the background", "Photo",
        lambda: (w.photo_p.show_tab(TABS.index("FX")), w.photo_p.b_portrait.setChecked(True)), ok=photo)
    add("Heal brush", "Photo", w.tool_heal, "H", ok=photo)
    add("Crop", "Photo", w.tool_crop, "C", ok=photo)
    add("White balance picker", "Photo", w.tool_wb, "W", ok=photo)
    add("Auto tone", "Photo", lambda: w.photo_p.autoTone.emit(), ok=photo)
    # ---- look of the app
    def theme(name):
        if T.NAME == name:
            return
        w.store.set("theme", name)
        w.theme_restart()
    add("Theme: Dark", "Appearance", lambda: theme("dark"))
    add("Theme: Light", "Appearance", lambda: theme("light"))
    add("Mode: Simple", "Appearance", lambda: (w.store.set("mode", "simple"), w.set_mode("simple")))
    add("Mode: Pro", "Appearance", lambda: (w.store.set("mode", "pro"), w.set_mode("pro")))
    add("Templates", "Start", lambda: w.open_templates())
    add("Music and sound effects", "Edit", lambda: w.open_music())
    add("Mode: Max", "Appearance", lambda: (w.store.set("mode", "max"), w.set_mode("max")))
    add("Business: brand kits, notes, handover, hours", "Max", lambda: (w.store.set("mode", "max"), w.set_mode("max"), w.open_business()))
    add("Export queue", "Max", lambda: w.open_queue())
    add("Save a thumbnail", "Max", lambda: w.save_thumbnail(), ok=video)
    add("Handover pack", "Max", lambda: (w.store.set("mode", "max"), w.set_mode("max"), w.open_business(4)))
    add("Client notes", "Max", lambda: (w.store.set("mode", "max"), w.set_mode("max"), w.open_business(3)))
    add("Remove silences", "Edit", lambda: w.ai_pick("silence"), ok=video)
    add("Green screen", "Edit", lambda: w.ai_pick("greenscreen"), ok=video)
    add("Picture in picture", "Edit", lambda: w.ai_pick("pip"), ok=video)
    add("Record a voice-over", "Edit", lambda: w.ai_pick("voiceover"), ok=video)
    add("Save and quit", "Start", lambda: w.save_and_quit())
    add("Open project", "Start", lambda: w.load_project())
    return C


class Palette(QWidget):
    """A centred, floating search box over a dimmed window."""
    ROWS = 9

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.hide()
        self.cmds, self.hits, self.sel, self._k = [], [], 0, 0.0
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText(i18n.t("Search tools, looks, effects, transitions, settings..."))
        self.edit.setFrame(False)
        self.edit.setStyleSheet(f"background:transparent; border:none; color:{T.TEXT}; font-size:17px; padding:0;")
        self.edit.textChanged.connect(self._filter)
        self.edit.installEventFilter(self)
        self._tm = QTimer(self)
        self._tm.setInterval(16)
        self._tm.timeout.connect(self._step)

    # ------------------------------------------------------------- open / close
    def open(self):
        self.cmds = build(self.win)
        self.setGeometry(self.win.rect())
        self.edit.setFont(T.ui_font(15))
        self.edit.clear()
        self._filter("")
        self._k = 0.0 if T.motion() else 1.0
        self._closing = False
        self.show()
        self.raise_()
        self._tm.start()
        self.edit.setFocus()

    def close_(self):
        self.win.setFocus()
        if T.motion() and self.isVisible() and self._k > 0.05:
            self._closing = True
            self._tm.start()
            return
        self.hide()

    def _step(self):
        if getattr(self, "_closing", False):
            self._k = max(0.0, self._k - 0.2)
            if self._k <= 0.0:
                self._tm.stop()
                self._closing = False
                self.hide()
            self.update()
            return
        self._k = min(1.0, self._k + 0.16)
        if self._k >= 1.0:
            self._tm.stop()
        self.update()

    # ------------------------------------------------------------- search
    def _filter(self, q):
        q = q.strip()
        scored = []
        for c in self.cmds:
            if not c[4]():
                continue
            title = shown(c[0])
            s = max(score(q, title), score(q, c[0]), 0.6 * score(q, c[1]), 0.5 * score(q, c[2] or ""))
            if s > 0:
                scored.append((s, c))
        scored.sort(key=lambda x: -x[0]) if q else None
        self.hits = [c for _s, c in scored]
        self.sel = 0
        self.update()

    def _run(self, i):
        if 0 <= i < len(self.hits):
            fn = self.hits[i][3]
            self.close_()
            QTimer.singleShot(10, fn)

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        if obj is self.edit and e.type() == QEvent.KeyPress:
            k = e.key()
            if k == Qt.Key_Escape:
                self.close_()
                return True
            if k in (Qt.Key_Down, Qt.Key_Tab):
                self.sel = min(len(self.hits) - 1, self.sel + 1)
                self.update()
                return True
            if k == Qt.Key_Up:
                self.sel = max(0, self.sel - 1)
                self.update()
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self._run(self.sel)
                return True
        return super().eventFilter(obj, e)

    def mousePressEvent(self, e):
        box, rows = self._geom()
        for i, r in enumerate(rows):
            if r.contains(e.position()):
                self._run(self._first + i)
                return
        if not box.contains(e.position()):
            self.close_()

    def wheelEvent(self, e):
        self.sel = max(0, min(len(self.hits) - 1, self.sel + (1 if e.angleDelta().y() < 0 else -1)))
        self.update()

    # ------------------------------------------------------------- paint
    def _geom(self):
        W = min(640.0, self.width() - 48)
        rh = 40.0
        n = min(self.ROWS, len(self.hits))
        H = 64 + n * rh + (14 if n else 0)
        x = (self.width() - W) / 2
        y = max(40.0, self.height() * 0.16)
        box = QRectF(x, y, W, max(64.0, H))
        self._first = max(0, min(self.sel - self.ROWS + 1, len(self.hits) - self.ROWS)) if self.sel >= self.ROWS else 0
        rows = [QRectF(x + 8, y + 64 + k * rh, W - 16, rh - 2) for k in range(n)]
        return box, rows

    def resizeEvent(self, e):
        self.edit.setGeometry(0, 0, 10, 10)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = 1 - (1 - self._k) ** 3
        p.fillRect(self.rect(), QColor(0, 0, 0, int(150 * k)))
        box, rows = self._geom()
        box = box.translated(0, (1 - k) * -14)
        p.setOpacity(k)
        path = QPainterPath()
        path.addRoundedRect(box, 14, 14)
        p.fillPath(path, QColor(T.PANEL))
        p.setPen(QPen(QColor(T.LINE2 or T.LINE), 1))
        p.drawPath(path)
        # search row
        self.edit.setGeometry(int(box.left() + 52), int(box.top() + 14), int(box.width() - 120), 36)
        p.setPen(QPen(QColor(T.GREEN), 2))
        p.drawEllipse(QRectF(box.left() + 20, box.top() + 23, 14, 14))
        p.drawLine(int(box.left() + 32), int(box.top() + 35), int(box.left() + 38), int(box.top() + 41))
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(9, True, 1.5))
        p.drawText(QRectF(box.right() - 70, box.top() + 14, 56, 36), Qt.AlignRight | Qt.AlignVCenter, "ESC")
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawLine(int(box.left() + 12), int(box.top() + 60), int(box.right() - 12), int(box.top() + 60))
        if not self.hits:
            return
        for k_, r in enumerate(rows):
            i = self._first + k_
            if i >= len(self.hits):
                break
            title, group, hint, _fn, _ok = self.hits[i]
            r = r.translated(0, (1 - k) * -14)
            if i == self.sel:
                hp = QPainterPath()
                hp.addRoundedRect(r, 8, 8)
                c = QColor(T.GREEN)
                c.setAlpha(34)
                p.fillPath(hp, c)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GREEN))
                p.drawRoundedRect(QRectF(r.left(), r.top() + 10, 3, r.height() - 20), 1.5, 1.5)
            p.setPen(QColor(T.TEXT if i == self.sel else T.MUTED))
            p.setFont(T.ui_font(13, i == self.sel))
            shown_ = shown(title)
            p.drawText(QRectF(r.left() + 16, r.top(), r.width() * 0.66, r.height()), Qt.AlignLeft | Qt.AlignVCenter, shown_)
            p.setPen(QColor(T.FAINT))
            p.setFont(T.mono(9, True, 1.2))
            p.drawText(QRectF(r.left(), r.top(), r.width() - 14, r.height()), Qt.AlignRight | Qt.AlignVCenter,
                       (i18n.t(hint) + "   " if hint else "") + i18n.t(group))
