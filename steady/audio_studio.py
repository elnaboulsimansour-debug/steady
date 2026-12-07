"""The Audio studio: a full-window audio editor inside Steady.

Open any audio file, or a video for its sound. You see the sound as an LED waveform (or a spectrogram), select a
part by dragging, listen, and fix or transform it with one click (audio_fx.CATALOGUE) - on the selection, or on
everything when nothing is selected. Every step can be undone. Fades, cuts, speed, pitch, loudness measured to
EBU R128, beat detection with markers. Export to WAV / FLAC / MP3 / M4A, or straight back into the video clip it
came from.

Playback uses sounddevice (PortAudio). If no audio output is available the studio still edits; it says so.
"""
import math
import os
import threading
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (QFileDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import audio_fx as A
from . import i18n
from . import theme as T
from .dots import DotLabel
from .icons import icon
from .widgets import InfoButton, hairline, section

SR = A.SR
AUDIO_EXT = "*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.wma *.aiff *.aif *.mp4 *.mov *.mkv *.webm *.m4v *.avi"


def _fmt(t):
    t = max(0.0, t)
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


# ============================================================================ playback
class Player:
    """A sounddevice output stream that reads straight from the studio's buffer."""

    def __init__(self):
        self.buf, self.pos, self.playing, self.loop = None, 0, False, None
        self.stream, self.ok, self.err = None, False, ""
        try:
            import sounddevice as sd
            self.sd = sd
            self.ok = True
        except Exception as e:                       # noqa - no PortAudio: edit without sound
            self.sd, self.err = None, str(e)

    def _cb(self, out, frames, _t, _status):
        b = self.buf
        if b is None or not self.playing:
            out[:] = 0
            return
        a = self.pos
        e = a + frames
        if self.loop and e >= self.loop[1]:
            n1 = max(0, self.loop[1] - a)
            out[:n1] = b[a:a + n1]
            rest = frames - n1
            out[n1:] = b[self.loop[0]:self.loop[0] + rest]
            self.pos = self.loop[0] + rest
            return
        chunk = b[a:e]
        out[:len(chunk)] = chunk
        out[len(chunk):] = 0
        self.pos = e
        if e >= len(b):
            self.playing = False

    def play(self, buf, pos, loop=None):
        if not self.ok:
            return False
        self.buf, self.pos, self.loop, self.playing = buf, int(pos), loop, True
        try:
            if self.stream is None:
                self.stream = self.sd.OutputStream(samplerate=SR, channels=2, dtype="float32", callback=self._cb,
                                                   blocksize=1024, latency="low")
                self.stream.start()
            return True
        except Exception as e:                       # noqa
            self.ok, self.err, self.playing = False, str(e), False
            return False

    def stop(self):
        self.playing = False

    def close(self):
        self.playing = False
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:                        # noqa
                pass
            self.stream = None


# ============================================================================ the waveform
class WaveView(QWidget):
    """Led waveform (dot columns) or spectrogram; drag to select, click to place the playhead, wheel to zoom."""
    seek = Signal(int)
    selected = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.buf, self.view, self.play, self.sel, self.beats = None, (0, 1), 0, None, []
        self.spec, self._spec_img, self._spec_key = False, None, None
        self._drag, self._hover = None, None

    def _wave_images(self, W, top, bot, a, b, mid):
        """The dot waveform for the current view, as (not yet played, played) pictures, cached until the sound, the
        view, the size or the theme changes. Built from one ready-drawn dot per colour, tiled with numpy (a few ms)."""
        dpr = self.devicePixelRatioF()
        key = (a, b, W, int(top), int(bot), id(self.buf), len(self.buf), T.GREEN, T.TEXT, T.is_light(), dpr)
        if getattr(self, "_wkey", None) == key:
            return self._wimg
        pitch = 5.0
        cols = max(1, int(W / pitch))
        lo, hi, rms = A.peaks(self.buf, a, b, cols)
        rows = max(4, int((bot - top) / pitch))
        half = rows // 2
        hv = np.minimum(1.0, np.maximum(np.abs(np.asarray(hi)), np.abs(np.asarray(lo))))
        n_on = (hv * rows / 2 + 0.5).astype(int)
        n_rms = (np.minimum(1.0, np.asarray(rms) * 1.4) * rows / 2 + 0.5).astype(int)
        k = np.abs(np.arange(-half, half + 1))[:, None]                  # (R, 1) distance from the middle row
        kind = np.where(k <= n_rms[None, :], 2, np.where(k <= n_on[None, :], 1, 0))   # 0 unlit, 1 peak, 2 body
        green, dim, faint = QColor(T.GREEN), QColor(T.GREEN), QColor(T.TEXT)
        body = QColor(T.MUTED if T.is_light() else T.TEXT)      # ink on paper is lighter than light on black
        dim.setAlpha(110)
        faint.setAlpha(16 if T.is_light() else 28)
        cell = max(2, int(round(pitch * dpr)))

        def dot(col):                                          # one 3 px round dot in a cell, as premultiplied RGBA
            im = QImage(cell, cell, QImage.Format_RGBA8888_Premultiplied)
            im.fill(Qt.transparent)
            q = QPainter(im)
            q.setRenderHint(QPainter.Antialiasing)
            q.setPen(Qt.NoPen)
            q.setBrush(col)
            q.drawEllipse(QPointF(cell / 2, cell / 2), 1.5 * dpr, 1.5 * dpr)
            q.end()
            return np.frombuffer(im.constBits(), np.uint8).reshape(cell, im.bytesPerLine() // 4, 4)[:, :cell].copy()
        iw, ih = max(1, int(W * dpr)), max(1, int((bot - top) * dpr))
        y0 = int(round(((mid - top) - half * pitch - pitch / 2) * dpr))
        out = []
        for main in (body, green):
            sprites = np.stack([dot(faint), dot(dim), dot(main)])        # (3, cell, cell, 4)
            tiles = sprites[kind]                                        # (R, C, cell, cell, 4)
            block = tiles.transpose(0, 2, 1, 3, 4).reshape(kind.shape[0] * cell, kind.shape[1] * cell, 4)
            canvas = np.zeros((ih, iw, 4), np.uint8)
            ys, ye = max(0, y0), min(ih, y0 + block.shape[0])
            xe = min(iw, block.shape[1])
            if ye > ys and xe > 0:
                canvas[ys:ye, :xe] = block[ys - y0:ye - y0, :xe]
            canvas = np.ascontiguousarray(canvas)
            img = QImage(canvas.data, iw, ih, iw * 4, QImage.Format_RGBA8888_Premultiplied).copy()
            img.setDevicePixelRatio(dpr)
            out.append(img)
        self._wkey, self._wimg = key, tuple(out)
        return self._wimg

    def set_buf(self, buf):
        self.buf = buf
        self.view = (0, max(1, len(buf)))
        self.sel = None
        self._spec_key = None
        self.update()

    def changed(self):
        if self.buf is not None:
            a, b = self.view
            n = len(self.buf)
            if b > n or a >= n:
                self.view = (0, max(1, n))
        self._spec_key = None
        self.update()

    def _x2s(self, x):
        a, b = self.view
        return int(a + (b - a) * max(0.0, min(1.0, x / max(1, self.width()))))

    def _s2x(self, s):
        a, b = self.view
        return (s - a) / max(1, b - a) * self.width()

    def zoom(self, factor, at=None):
        if self.buf is None:
            return
        a, b = self.view
        c = self._x2s(at) if at is not None else (a + b) // 2
        span = int(max(SR * 0.05, min(len(self.buf), (b - a) * factor)))
        a2 = max(0, min(len(self.buf) - span, int(c - (c - a) * span / max(1, b - a))))
        self.view = (a2, a2 + span)
        self._spec_key = None
        self.update()

    def fit(self):
        if self.buf is not None:
            self.view = (0, len(self.buf))
            self._spec_key = None
            self.update()

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if e.modifiers() & Qt.ShiftModifier and self.buf is not None:
            a, b = self.view
            step = int((b - a) * 0.12) * (-1 if d > 0 else 1)
            a2 = max(0, min(len(self.buf) - (b - a), a + step))
            self.view = (a2, a2 + (b - a))
            self._spec_key = None
            self.update()
        else:
            self.zoom(0.8 if d > 0 else 1.25, e.position().x())

    def mousePressEvent(self, e):
        if self.buf is None or e.button() != Qt.LeftButton:
            return
        self._drag = self._x2s(e.position().x())
        self.sel = None
        self.update()

    def mouseMoveEvent(self, e):
        self._hover = e.position().x()
        if self._drag is not None and self.buf is not None:
            s = self._x2s(e.position().x())
            if abs(s - self._drag) > SR * 0.02:
                self.sel = (min(s, self._drag), max(s, self._drag))
        self.update()

    def leaveEvent(self, e):
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is None:
            return
        if self.sel is None:
            self.seek.emit(self._drag)
        self.selected.emit()                         # also when a click cleared the selection
        self._drag = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.PANEL))
        ruler = 22
        if self.buf is None or len(self.buf) == 0:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, i18n.t("Open an audio file or a video to see its sound here."))
            return
        a, b = self.view
        # time ruler
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(9))
        span = (b - a) / SR
        step = next(s for s in (0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300) if span / s < W / 90)
        t0 = math.ceil(a / SR / step) * step
        t = t0
        while t < b / SR:
            x = self._s2x(t * SR)
            p.drawLine(QPointF(x, ruler - 6), QPointF(x, ruler))
            p.drawText(QPointF(x + 3, ruler - 8), _fmt(t))
            t += step
        top, bot = ruler + 6, H - 6
        mid, amp = (top + bot) / 2, (bot - top) / 2
        # selection
        if self.sel:
            x1, x2 = self._s2x(self.sel[0]), self._s2x(self.sel[1])
            c = QColor(T.GREEN)
            c.setAlpha(34)
            p.fillRect(QRectF(x1, top, x2 - x1, bot - top), c)
            p.setPen(QPen(QColor(T.GREEN), 1))
            p.drawLine(QPointF(x1, top), QPointF(x1, bot))
            p.drawLine(QPointF(x2, top), QPointF(x2, bot))
        if self.spec:
            key = (a, b, W, H, id(self.buf), len(self.buf))
            if key != self._spec_key:
                img = A.spectrogram(self.buf, a, b, max(1, W // 2), max(40, int(bot - top) // 2))
                rgb = np.zeros(img.shape + (3,), np.uint8)
                g = np.clip((img - 0.28) / 0.72, 0, 1) ** 1.5      # quiet = dark panel, voices and notes glow green
                rgb[..., 1] = (g * 240).astype(np.uint8)
                rgb[..., 0] = (np.clip(g * 2 - 1, 0, 1) * 230).astype(np.uint8)
                rgb[..., 2] = (np.clip(g * 1.6 - 0.6, 0, 1) * 200).astype(np.uint8)
                rgb = np.ascontiguousarray(rgb)
                self._spec_img = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format_RGB888).copy()
                self._spec_key = key
            p.drawImage(QRectF(0, top, W, bot - top), self._spec_img)
        else:
            # LED waveform: columns of dots, brighter where already played. The dots are drawn once into two
            # pictures (as played / not yet played) and only the split point moves during playback: redrawing
            # every dot each frame took ~110 ms on a 5-minute file while playback asks for a frame every 33 ms.
            body_img, played_img = self._wave_images(W, top, bot, a, b, mid)
            xp = max(0.0, min(float(W), self._s2x(self.play)))
            if xp > 0:
                p.drawImage(QRectF(0, top, xp, bot - top), played_img, QRectF(0, 0, xp * played_img.devicePixelRatio(),
                                                                                (bot - top) * played_img.devicePixelRatio()))
            if xp < W:
                d = body_img.devicePixelRatio()
                p.drawImage(QRectF(xp, top, W - xp, bot - top), body_img, QRectF(xp * d, 0, (W - xp) * d, (bot - top) * d))
        # beats
        if self.beats:
            c = QColor(T.GREEN)
            c.setAlpha(120)
            p.setPen(QPen(c, 1, Qt.DotLine))
            for bt in self.beats:
                s = bt * SR
                if a <= s <= b:
                    x = self._s2x(s)
                    p.drawLine(QPointF(x, top), QPointF(x, top + 10))
                    p.drawLine(QPointF(x, bot - 10), QPointF(x, bot))
        # playhead and hover time
        x = self._s2x(self.play)
        if 0 <= x <= W:
            p.setPen(QPen(QColor(T.GREEN), 2))
            p.drawLine(QPointF(x, ruler), QPointF(x, bot))
        if self._hover is not None:
            p.setPen(QColor(T.MUTED))
            p.setFont(T.mono(9))
            p.drawText(QPointF(self._hover + 6, bot - 4), _fmt(self._x2s(self._hover) / SR))


class Meter(QWidget):
    """Stereo Led level meter: green to amber to red dots, with a peak hold."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(150, 26)
        self.lv, self.hold = (-90.0, -90.0), [-90.0, -90.0]

    def set(self, peaks):
        self.lv = peaks
        self.hold = [max(h - 0.6, p) for h, p in zip(self.hold, peaks)]
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        n = 24
        for ch in range(2):
            y = 7 + ch * 12
            on = int(max(0.0, min(1.0, (self.lv[ch] + 48) / 48)) * n)
            hold = int(max(0.0, min(1.0, (self.hold[ch] + 48) / 48)) * n) - 1
            for i in range(n):
                c = QColor(T.GREEN) if i < n * 0.7 else QColor("#f2c14e") if i < n * 0.9 else QColor("#ff5a4e")
                if not (i < on or i == hold):
                    c = QColor(T.PANEL2)
                p.setBrush(c)
                p.drawEllipse(QPointF(4 + i * 6, y), 2.2, 2.2)


# ============================================================================ the studio page
class AudioStudio(QWidget):
    back = Signal()
    useInVideo = Signal(str)            # path of the processed audio for the clip it came from
    _done = Signal(object, str, str)    # (new buffer or None, label, error)

    MAX_UNDO = 12

    def __init__(self, store=None):
        super().__init__()
        self.setAcceptDrops(True)
        self.store = store
        self.buf, self.path, self.for_clip = None, "", None
        self.undo_stack, self.redo_stack, self.history = [], [], []
        self.player = Player()
        self.busy = False
        self._done.connect(self._finished)

        root = QHBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(16)
        main = QVBoxLayout()
        main.setSpacing(10)
        # header
        hd = QHBoxLayout()
        self.b_back = QPushButton(i18n.t("Home"))
        self.b_back.setObjectName("ghost")
        self.b_back.setIcon(icon("chevron-left", T.TEXT, 16))
        self.b_back.clicked.connect(self._back)
        self.title = DotLabel("AUDIO STUDIO", cell=2.6)
        self.name = QLabel("")
        self.name.setObjectName("muted")
        self.b_open = QPushButton(i18n.t("Open"))
        self.b_open.setObjectName("ghost")
        self.b_open.setIcon(icon("folder-open", T.TEXT, 16))
        self.b_open.clicked.connect(lambda: pick_and_open(self))
        self.b_undo, self.b_redo = QPushButton(), QPushButton()
        for b, ic, tip in ((self.b_undo, "undo-2", "Undo"), (self.b_redo, "redo-2", "Redo")):
            b.setObjectName("tool")
            b.setIcon(icon(ic, T.TEXT, 18))
            b.setToolTip(i18n.t(tip))
            b.setFixedSize(34, 32)
        self.b_undo.clicked.connect(self.undo)
        self.b_redo.clicked.connect(self.redo)
        self.b_use = QPushButton(i18n.t("Use in video"))
        self.b_use.setObjectName("primary")
        self.b_use.clicked.connect(self._use)
        self.b_export = QPushButton(i18n.t("Export audio"))
        self.b_export.setObjectName("primary")
        self.b_export.clicked.connect(self.export)
        for w in (self.b_back, self.title):
            hd.addWidget(w)
        hd.addSpacing(10)
        hd.addWidget(self.name, 1)
        for w in (self.b_open, self.b_undo, self.b_redo, self.b_use, self.b_export):
            hd.addWidget(w)
        main.addLayout(hd)
        # waveform
        self.wave = WaveView()
        self.wave.seek.connect(self._seek)
        self.wave.selected.connect(self._sel_changed)
        main.addWidget(self.wave, 1)
        # transport
        tr = QHBoxLayout()
        tr.setSpacing(8)
        self.b_play = QPushButton()
        self.b_play.setObjectName("play")
        self.b_play.setIcon(icon("play", T.ON, 20))
        self.b_play.clicked.connect(self.toggle)
        self.clock = DotLabel("00:00.0", cell=2.4, min_chars=7)
        self.total = QLabel("")
        self.total.setObjectName("muted")
        self.b_loop = QPushButton(i18n.t("Loop selection"))
        self.b_loop.setCheckable(True)
        self.b_spec = QPushButton(i18n.t("Spectrum"))
        self.b_spec.setCheckable(True)
        self.b_spec.toggled.connect(self._spec)
        self.b_fit = QPushButton(i18n.t("Fit"))
        self.b_fit.clicked.connect(lambda: self.wave.fit())
        self.b_zin, self.b_zout = QPushButton(), QPushButton()
        self.b_zin.setIcon(icon("plus", T.TEXT, 16))
        self.b_zout.setIcon(icon("minus", T.TEXT, 16))
        self.b_zin.setToolTip(i18n.t("Zoom in"))
        self.b_zout.setToolTip(i18n.t("Zoom out"))
        self.b_fit.setIcon(icon("maximize-2", T.TEXT, 14))
        self.b_loop.setIcon(icon("refresh-cw", T.TEXT, 14))
        self.b_spec.setIcon(icon("activity", T.TEXT, 14))
        for b in (self.b_loop, self.b_spec, self.b_fit, self.b_zin, self.b_zout):
            b.setObjectName("chip")
        self.b_zin.clicked.connect(lambda: self.wave.zoom(0.6))
        self.b_zout.clicked.connect(lambda: self.wave.zoom(1.6))
        self.meter = Meter()
        self.status = QLabel("")
        self.status.setObjectName("muted")
        for w in (self.b_play, self.clock, self.total):
            tr.addWidget(w)
        tr.addSpacing(12)
        for w in (self.b_loop, self.b_spec, self.b_zout, self.b_zin, self.b_fit):
            tr.addWidget(w)
        tr.addStretch(1)
        tr.addWidget(self.status)
        tr.addWidget(self.meter)
        main.addLayout(tr)
        # history strip
        self.hist = QLabel("")
        self.hist.setObjectName("muted")
        self.hist.setWordWrap(True)
        main.addWidget(self.hist)
        root.addLayout(main, 1)

        # right: the one-click tools
        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 6, 0)
        sv.setSpacing(10)
        self.tool_btns = []
        # what the tools will change: the selection, or the whole track - always in view above the tools
        self.scope = QWidget()
        self.scope.setObjectName("scopeBox")
        sl = QVBoxLayout(self.scope)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(4)
        self.scope_t = QLabel("")
        self.scope_t.setWordWrap(True)
        self.scope_s = QLabel("")
        self.scope_s.setWordWrap(True)
        self.scope_all = QPushButton(i18n.t("Use the whole track"))
        self.scope_all.setObjectName("ghost")
        self.scope_all.setCursor(Qt.PointingHandCursor)
        self.scope_all.clicked.connect(self.select_none)
        sl.addWidget(self.scope_t)
        sl.addWidget(self.scope_s)
        sl.addWidget(self.scope_all, 0, Qt.AlignLeft)
        sv.addWidget(self.scope)
        # edit tools
        sv.addWidget(section("Edit"))
        g = QGridLayout()
        g.setSpacing(6)
        edits = [("Fade in", self.fade_in), ("Fade out", self.fade_out), ("Cut", self.cut), ("Keep selection", self.trim),
                 ("Silence", self.silence), ("Reverse", self.reverse), ("Louder +3 dB", lambda: self.gain(3)),
                 ("Quieter -3 dB", lambda: self.gain(-3)), ("Speed 0.8x", lambda: self.speed(0.8)),
                 ("Speed 1.25x", lambda: self.speed(1.25)), ("Pitch -2", lambda: self.pitch(-2)), ("Pitch +2", lambda: self.pitch(2))]
        self.sel_only = []                          # tools that need a selection (greyed without one)
        for i, (lab, fn) in enumerate(edits):
            b = QPushButton(i18n.t(lab))
            b.clicked.connect(fn)
            g.addWidget(b, i // 2, i % 2)
            self.tool_btns.append(b)
            if lab in ("Cut", "Keep selection"):
                self.sel_only.append(b)
                b.setToolTip(i18n.t("Select a part of the waveform first"))
            elif lab == "Fade in":
                b.setToolTip(i18n.t("The selection, or the first 2 seconds when nothing is selected"))
            elif lab == "Fade out":
                b.setToolTip(i18n.t("The selection, or the last 2 seconds when nothing is selected"))
        sv.addLayout(g)
        # one-click catalogue
        for grp in A.GROUPS:
            sv.addWidget(hairline())
            sv.addWidget(section(grp))
            g = QGridLayout()
            g.setSpacing(6)
            keys = [k for k, v in A.CATALOGUE.items() if v[1] == grp]
            for i, k in enumerate(keys):
                lab, _g, help_, _fn, _keep, _ch = A.CATALOGUE[k]
                b = QPushButton(i18n.t(lab))
                b.setToolTip(i18n.t(help_))
                b.clicked.connect(lambda _=False, kk=k: self.apply(kk))
                g.addWidget(b, i // 2, i % 2)
                self.tool_btns.append(b)
            sv.addLayout(g)
        # analysis
        sv.addWidget(hairline())
        sv.addWidget(section("Analyse", "Loudness as streaming services measure it (Ebu R128), and the beat."))
        row = QHBoxLayout()
        self.b_loud = QPushButton(i18n.t("Measure loudness"))
        self.b_loud.clicked.connect(self.measure)
        self.b_beats = QPushButton(i18n.t("Find the beat"))
        self.b_beats.clicked.connect(self.find_beats)
        row.addWidget(self.b_loud)
        row.addWidget(self.b_beats)
        sv.addLayout(row)
        self.readout = QLabel("")
        self.readout.setWordWrap(True)
        self.readout.setStyleSheet(f"color:{T.GREEN};")
        self.readout.setFont(T.mono(11, True, 1))
        sv.addWidget(self.readout)
        sv.addStretch(1)
        for b in self.tool_btns + [self.b_loud, self.b_beats]:
            b.setObjectName("chip")
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(side)
        sc.setFixedWidth(360)
        sc.setFrameShape(QScrollArea.NoFrame)
        root.addWidget(sc)

        self.tick = QTimer(self, interval=33)
        self.tick.timeout.connect(self._tick)
        from .loader import MediaLoader
        self.loader = MediaLoader(self.wave)
        self._refresh()

    # ------------------------------------------------------------------ loading
    def open(self, path, for_clip=None):
        self.stop()
        try:
            buf = A.load(path)
        except A.NoAudio:
            QMessageBox.information(self, "Steady", i18n.t("This file has no sound."))
            return False
        except Exception as e:                         # noqa
            from .errors import log
            log(f"audio open: {type(e).__name__}: {e}")
            QMessageBox.warning(self, "Steady", i18n.t("Steady could not read the sound of this file."))
            return False
        self.buf, self.path, self.for_clip = buf, path, for_clip
        self.undo_stack, self.redo_stack, self.history = [], [], []
        self.wave.set_buf(buf)
        self.wave.beats = []
        self.readout.setText("")
        self.name.setText(os.path.basename(path))
        self._refresh()
        return True

    def open_async(self, path, for_clip=None, done=None):
        """Open without freezing the window: the LISTENING loader plays over the waveform while FFmpeg decodes,
        then the dot columns rise to the real loudness and hand over. done(ok) runs on the GUI thread."""
        self.stop()
        self.name.setText(os.path.basename(path))
        info = os.path.basename(path)
        self.loader.play("audio", info=info)
        res = {}

        def work():
            try:
                res["buf"] = A.load(path)
            except Exception as e:                      # noqa
                res["err"] = e
        th = threading.Thread(target=work, daemon=True)
        th.start()

        def poll():
            if th.is_alive():
                QTimer.singleShot(30, poll)
                return
            err = res.get("err")
            if err is not None:
                self.loader.done()
                if isinstance(err, A.NoAudio):
                    QMessageBox.information(self, "Steady", i18n.t("This file has no sound."))
                else:
                    QMessageBox.warning(self, "Steady", i18n.t("Steady could not read the sound of this file.") + f"\n\n{err}")
                if done:
                    done(False)
                return
            buf = res["buf"]
            self.buf, self.path, self.for_clip = buf, path, for_clip
            self.undo_stack, self.redo_stack, self.history = [], [], []
            self.wave.set_buf(buf)
            self.wave.beats = []
            self.readout.setText("")
            self._refresh()
            n = len(buf)
            secs = n / A.SR
            self.loader.set_info(f"{info}   ·   {int(secs // 60)}:{int(secs % 60):02d}   ·   48 kHz")
            if n:
                cols = 160
                m = np.abs(buf).max(axis=1)
                k = max(1, n // cols)
                pk = m[: k * cols].reshape(cols, -1).max(axis=1) if n >= cols else np.resize(m, cols)
                pk = np.sqrt(np.clip(pk / max(1e-6, float(pk.max())), 0, 1))
                self.loader.set_peaks(pk)
            else:
                self.loader.done()
            if done:
                done(True)
        QTimer.singleShot(30, poll)

    def _zone(self):
        if getattr(self, "_dz", None) is None:
            from .dropzone import DropOverlay
            self._dz = DropOverlay(self, "studio")
        return self._dz

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._zone().show_for(e.mimeData(), has_sound=self.buf is not None)

    def dragLeaveEvent(self, e):
        self._zone().hide_zone()

    def dropEvent(self, e):
        """Sound dropped on the studio joins the open file; pictures go to the editor (the app's one open path)."""
        self._zone().hide_zone()
        ps = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        main = self.window()
        if not ps or not hasattr(main, "open_paths"):
            return
        snd = [q for q in ps if main.kind_of(q) == "audio"]
        if self.buf is not None and len(snd) == len(ps):
            n = sum(1 for q in snd if self.append(q))
            main.toast.say(i18n.t("Joined the sound files in order - Undo separates them") + f" ({n + 1})", "done")
        else:
            main.open_paths(ps, "home")

    def append(self, path):
        """Add another file's sound after this one (a multi-file drop). One undo step, so Undo separates them."""
        try:
            more = A.load(path)
        except Exception:                               # noqa
            return False
        if self.buf is None or not len(more):
            return False
        self._push(i18n.t("Join") + " " + os.path.basename(path))
        self._set(np.concatenate([self.buf, more]), i18n.t("Join"))
        self.wave.fit()
        return True

    # ------------------------------------------------------------------ helpers
    def _range(self):
        if self.buf is None:
            return 0, 0
        if self.wave.sel:
            return int(self.wave.sel[0]), int(self.wave.sel[1])
        return 0, len(self.buf)

    UNDO_BYTES = 1_500_000_000      # undo keeps whole copies of the sound: on a long file 12 of them can fill memory

    def _push(self, label):
        self.undo_stack.append((self.buf, label, list(self.history)))
        self.undo_stack = self.undo_stack[-self.MAX_UNDO:]
        while len(self.undo_stack) > 1 and sum(b.nbytes for b, _l, _h in self.undo_stack) > self.UNDO_BYTES:
            self.undo_stack.pop(0)                         # the oldest steps go first; the last one always stays
        self.redo_stack = []

    def _set(self, buf, label):
        self.buf = buf.astype(np.float32)
        self.history.append(label)
        self.wave.buf = self.buf
        self.wave.changed()
        if self.wave.sel and self.wave.sel[1] > len(self.buf):
            self.wave.sel = None
        self._refresh()

    def _refresh(self):
        has = self.buf is not None
        for b in self.tool_btns + [self.b_play, self.b_export, self.b_loud, self.b_beats, self.b_loop, self.b_spec]:
            b.setEnabled(has and not self.busy)
        self.b_undo.setEnabled(bool(self.undo_stack) and not self.busy)
        self.b_redo.setEnabled(bool(self.redo_stack) and not self.busy)
        for b in getattr(self, "sel_only", []):
            b.setEnabled(has and not self.busy and bool(self.wave.sel))
        self._scope_sync()
        self.b_use.setVisible(self.for_clip is not None)
        self.b_use.setEnabled(has and not self.busy)
        self.total.setText("/ " + _fmt(len(self.buf) / SR) if has else "")
        self.hist.setText(("  >  ".join(" · ".join(i18n.t(x) for x in h.split(" · ")) for h in self.history[-8:]))
                          if self.history else "")
        if not self.player.ok and has:
            self.status.setText(i18n.t("No sound device"))
        elif self.busy:
            self.status.setText(i18n.t("Working..."))
        else:
            self.status.setText("")

    # ------------------------------------------------------------------ processing (in a thread)
    def _run(self, label, fn, whole=False, tail=False):
        """fn(segment) -> new segment; applied to the selection (spliced back) or to everything."""
        if self.buf is None or self.busy:
            return
        self.stop()
        a, b = (0, len(self.buf)) if whole else self._range()
        label = self._scoped(label) if not whole else f"{label} · whole track"
        buf = self.buf
        self.busy = True
        self._refresh()

        def work():
            try:
                seg = fn(buf[a:b])
                if a == 0 and b == len(buf):
                    out = seg
                else:                                      # splice back with 10 ms crossfades at both edges
                    x = int(SR * 0.01)
                    pre, post = buf[:a].copy(), buf[b:].copy()
                    seg = seg.copy()
                    if len(pre) > x and len(seg) > 2 * x:
                        r = np.linspace(0, 1, x, dtype=np.float32)[:, None]
                        seg[:x] = seg[:x] * r + buf[a:a + x] * (1 - r)
                    if len(post) > x and len(seg) > 2 * x:
                        r = np.linspace(1, 0, x, dtype=np.float32)[:, None]
                        seg[-x:] = seg[-x:] * r + buf[b - x:b] * (1 - r)
                    if tail and len(seg) > b - a:              # a reverb/echo tail rings on over what follows
                        extra = seg[b - a:]
                        seg = seg[:b - a]
                        n = min(len(extra), len(post))
                        post[:n] += extra[:n]
                    out = np.concatenate([pre, seg, post])
                self._done.emit(out, label, "")
            except Exception as e:                         # noqa
                self._last_exc = e
                self._done.emit(None, label, str(e) or type(e).__name__)
        threading.Thread(target=work, daemon=True).start()

    def _finished(self, out, label, err):
        self.busy = False
        if err or out is None:
            from .errors import log, plain
            exc = getattr(self, "_last_exc", None) or RuntimeError(err)
            log(f"audio tool {label}: {type(exc).__name__}: {exc}")
            QMessageBox.warning(self, "Steady", i18n.t(label) + ": " + i18n.t(plain(exc)[0]))
            self._refresh()
            return
        self._push(label)
        self._set(out, label)

    def apply(self, key):
        lab = A.CATALOGUE[key][0]
        self._run(lab, lambda seg: A.apply(key, seg), tail=key in ("room", "hall", "cathedral", "plate", "echo"))

    def fade_in(self):
        a, b = self._range()
        if not self.wave.sel:
            b = min(len(self.buf), int(SR * 2))
        lab = self._scoped("Fade in")
        self._push(lab)
        self._set(A.fade(self.buf, a, b, "in"), lab)

    def fade_out(self):
        a, b = self._range()
        if not self.wave.sel:
            a = max(0, len(self.buf) - int(SR * 2))
        lab = self._scoped("Fade out")
        self._push(lab)
        self._set(A.fade(self.buf, a, b, "out"), lab)

    def cut(self):
        if not self.wave.sel:
            return
        a, b = self._range()
        self._push("Cut")
        self.wave.sel = None
        self._set(np.concatenate([self.buf[:a], self.buf[b:]]), "Cut")

    def trim(self):
        if not self.wave.sel:
            return
        a, b = self._range()
        self._push("Keep selection")
        self.wave.sel = None
        self._set(self.buf[a:b].copy(), "Keep selection")

    def silence(self):
        a, b = self._range()
        out = self.buf.copy()
        out[a:b] = 0
        lab = self._scoped("Silence")
        self._push(lab)
        self._set(out, lab)

    def reverse(self):
        a, b = self._range()
        out = self.buf.copy()
        out[a:b] = out[a:b][::-1]
        lab = self._scoped("Reverse")
        self._push(lab)
        self._set(out, lab)

    def gain(self, db):
        lab = "Louder +3 dB" if db > 0 else "Quieter -3 dB"
        self._run(lab, lambda seg: np.clip(A.gain(seg, db), -1, 1))

    def speed(self, f):
        self._run(f"Speed {f}x", lambda seg: A.speed(seg, f))

    def pitch(self, s):
        self._run(f"Pitch {s:+d}", lambda seg: A.pitch(seg, s))

    def undo(self):
        if not self.undo_stack:
            return
        buf, label, hist = self.undo_stack.pop()
        self.redo_stack.append((self.buf, label, list(self.history)))
        self.buf, self.history = buf, hist
        self.wave.buf = buf
        self.wave.changed()
        self._refresh()

    def redo(self):
        if not self.redo_stack:
            return
        buf, label, hist = self.redo_stack.pop()
        self.undo_stack.append((self.buf, label, list(self.history)))
        self.buf, self.history = buf, hist + [label]
        self.wave.buf = buf
        self.wave.changed()
        self._refresh()

    # ------------------------------------------------------------------ analysis
    def measure(self):
        a, b = self._range()
        m = A.loudness(self.buf[a:b])
        if not math.isfinite(m.get("lufs", float("nan"))):
            self.readout.setText(i18n.t("Too short to measure."))
            return
        verdict = ("YOUTUBE / SPOTIFY READY" if -15.5 <= m["lufs"] <= -12.5 and m["peak"] <= -0.5 else
                   "TOO QUIET FOR SOCIAL" if m["lufs"] < -15.5 else "LOUDER THAN PLATFORMS PLAY")
        self.readout.setText(f"{m['lufs']:.1f} LUFS   ·   {m['peak']:.1f} dBTP   ·   LRA {m['lra']:.1f} LU\n{i18n.t(verdict)}")

    def find_beats(self):
        bpm, bt = A.beats(self.buf)
        self.wave.beats = bt
        self.wave.update()
        self.readout.setText(f"{bpm:.0f} BPM   ·   {len(bt)} " + i18n.t("beats marked") if bpm else i18n.t("No steady beat found."))

    # ------------------------------------------------------------------ transport
    def toggle(self):
        if self.player.playing:
            self.stop()
        else:
            self.play()

    def play(self):
        if self.buf is None:
            return
        loop = None
        if self.b_loop.isChecked() and self.wave.sel:
            loop = (int(self.wave.sel[0]), int(self.wave.sel[1]))
        start = self.wave.play if self.wave.play < len(self.buf) - SR * 0.05 else 0
        if loop and not (loop[0] <= start < loop[1]):
            start = loop[0]
        if self.player.play(self.buf, start, loop):
            self.b_play.setIcon(icon("pause", T.ON, 20))
            self.tick.start()
        self._refresh()

    def stop(self):
        self.player.stop()
        self.b_play.setIcon(icon("play", T.ON, 20))
        self.tick.stop()

    def _seek(self, s):
        self.wave.play = int(s)
        if self.player.playing:
            self.player.pos = int(s)
        self.clock.setText(_fmt(s / SR))
        self.wave.update()

    def _sel_changed(self):
        if self.wave.sel:
            a, b = self.wave.sel
            self.status.setText(f"{i18n.t('Selected')} {_fmt((b - a) / SR)}")
        self._refresh()

    def select_none(self):
        self.wave.sel = None
        self.wave.update()
        self._refresh()

    def _scope(self):
        return "selection" if (self.buf is not None and self.wave.sel) else "whole"

    def _scoped(self, label):
        """History entries say what they changed: 'Fade in · selection'."""
        return f"{label} · {'selection' if self._scope() == 'selection' else 'whole track'}"

    def _scope_sync(self):
        if not hasattr(self, "scope"):
            return
        sel = self._scope() == "selection"
        if sel:
            a, b = self.wave.sel
            self.scope_t.setText(i18n.t("Effects change the selection"))
            self.scope_s.setText(f"{_fmt(a / SR)} - {_fmt(b / SR)}  ({_fmt((b - a) / SR)})")
        else:
            self.scope_t.setText(i18n.t("Effects change the whole track"))
            self.scope_s.setText(i18n.t("Drag on the waveform to change only a part."))
        self.scope_all.setVisible(sel)
        self.scope.setStyleSheet(
            f"QWidget#scopeBox {{ background: {T.SEL if sel else T.PANEL2}; border: 1px solid {T.GREEN_DIM if sel else T.LINE};"
            f" border-radius: 10px; }}")
        self.scope_t.setStyleSheet(f"color: {T.GREEN_HI if sel else T.TEXT}; font-weight: 600; font-size: 13px; background: transparent; border: none;")
        self.scope_s.setStyleSheet(f"color: {T.MUTED}; font-size: 12px; background: transparent; border: none;")

    def _spec(self, on):
        self.wave.spec = on
        self.wave.update()

    def _tick(self):
        pos = self.player.pos
        self.wave.play = pos
        self.clock.setText(_fmt(pos / SR))
        if self.buf is not None:
            pk, _rm = A.level(self.buf, pos - 2048, pos)
            self.meter.set(pk)
        a, b = self.wave.view
        if pos > b and self.buf is not None:                 # follow the playhead
            span = b - a
            a2 = min(max(0, len(self.buf) - span), pos - span // 10)
            self.wave.view = (a2, a2 + span)
            self.wave._spec_key = None
        self.wave.update()
        if not self.player.playing:
            self.stop()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Space:
            self.toggle()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.cut()
        elif e.matches(QKeySequence.StandardKey.Undo):    # the standard keys live on QKeySequence, not the event
            self.undo()
        elif e.matches(QKeySequence.StandardKey.Redo):
            self.redo()
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------------ out
    def export(self):
        if self.buf is None:
            return
        base = os.path.splitext(os.path.basename(self.path))[0] or "audio"
        p, _ = QFileDialog.getSaveFileName(self, i18n.t("Export audio"), base + " (Steady).wav",
                                           "WAV (*.wav);;FLAC (*.flac);;MP3 (*.mp3);;M4A (*.m4a)")
        if not p:
            return
        try:
            A.save(p, self.buf)
            self.status.setText(i18n.t("Saved") + "  " + os.path.basename(p))
        except Exception as e:                             # noqa
            from .errors import log, plain
            log(f"audio save: {type(e).__name__}: {e}")
            QMessageBox.warning(self, "Steady", i18n.t(plain(e)[0]))

    def _use(self):
        if self.buf is None or self.for_clip is None:
            return
        folder = os.path.join(os.path.expanduser("~"), ".steady", "audio")
        os.makedirs(folder, exist_ok=True)
        out = os.path.join(folder, f"clip_{int(time.time())}.wav")
        A.save(out, self.buf)
        self.useInVideo.emit(out)

    def _back(self):
        self.stop()
        self.back.emit()

    def hideEvent(self, e):
        self.stop()
        super().hideEvent(e)


def pick_and_open(app):
    """Home's "Open audio" and the studio's own Open button."""
    main = app if hasattr(app, "show_audio_studio") else app.window()
    ps, _ = QFileDialog.getOpenFileNames(main, i18n.t("Open audio"), "", f"{i18n.t('Audio or video')} ({AUDIO_EXT})")
    if not ps or not hasattr(main, "show_audio_studio"):
        return
    def joined(ok, rest=ps[1:]):                       # several: joined in order, like a multi-file drop
        if ok and rest:
            n = sum(1 for a in rest if main.audio_studio.append(a))
            main.toast.say(i18n.t("Joined the sound files in order - Undo separates them") + f" ({n + 1})", "done")
    main.show_audio_studio(ps[0], then=joined)
