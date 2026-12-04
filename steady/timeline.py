"""Spatial timeline: narrative clusters with vertically stacked takes + one context-aware trim cursor.

Hover decides the edit (no tool switching):
  just inside a clip edge  -> RIPPLE TRIM  (clip changes length, followers move)
  on the cut between clips -> ROLL EDIT    (the cut slides, total length unchanged)
  in a gap                 -> CLOSE GAP    (click to close)
Alternate takes / B-roll sit above and below the primary clip. Alt+Up / Alt+Down (or [ and ]) swaps them in place,
the timeline length never changes. Items glide with spring physics (Settings can switch that off).
"""
from PySide6.QtCore import Qt, Signal, QPointF, QRectF, QTimer
from PySide6.QtGui import QPolygonF, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QCursor
from PySide6.QtWidgets import QWidget

from . import i18n
from . import theme as T
from .motion import Spring
from .thumbs import CACHE as THUMBS, WAVES
from .project import Project

RULER, ROW, SLIM, GAP4 = 26, 52, 15, 4
EDGE, CUT = 10, 4


class Timeline(QWidget):
    selected = Signal(str, int)          # kind: video | audio | text | none
    edited = Signal()
    beforeEdit = Signal()                # emitted just before something is changed (undo snapshot)
    seek = Signal(float)                 # project time (s)
    files = Signal(list, int)            # dropped files, cluster index (-1 = new clip)

    def __init__(self, project: Project):
        super().__init__()
        self.p = project
        self.sel = ("none", -1)
        self.t = 0.0
        self.zoom = 1.0
        self.hover = None
        self.drag = None
        self.mouse = None
        self.pacing, self.show_pacing = None, False
        self.gutter = 0                   # Pro mode: track headers on the left (Titles / Video / Sound)
        self._y = {}                      # (ci, take) -> Spring offset
        self._yv = {}
        self.setMinimumHeight(168)
        THUMBS.ready.connect(lambda _p: self.update())
        WAVES.ready.connect(lambda _p: self.update())
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)

    # --------------------------------------------------------------- layout
    def set_headers(self, on):
        self.gutter = 82 if on else 0
        self.update()

    def pps(self):
        return max(14.0, (self.width() - 36 - self.gutter) / max(6.0, self.p.length)) * self.zoom

    def x_of(self, t):
        return 18 + self.gutter + t * self.pps()

    def t_of(self, x):
        return (x - 18 - self.gutter) / self.pps()

    def _header_rows(self):
        ym = self.y_main()
        H = self.height()
        return [("titles", "Titles", "type", QRectF(0, RULER + 1, self.gutter, 17)),
                ("video", "Video", "film", QRectF(0, ym, self.gutter, ROW)),
                ("sound", "Sound", "audio-lines", QRectF(0, H - 22, self.gutter, 19))]

    def _paint_headers(self, p):
        from .icons import paint_icon
        from . import i18n
        g = self.gutter
        p.fillRect(QRectF(0, 0, g, self.height()), QColor(T.PANEL))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawLine(QPointF(g - 0.5, 0), QPointF(g - 0.5, self.height()))
        muted = bool(self.p.clusters) and all(c.audio.mute for c in self.p.clusters)
        for key, label, ic, r in self._header_rows():
            col = T.FAINT if (key == "sound" and muted) else T.MUTED
            paint_icon(p, ic, QRectF(r.left() + 8, r.center().y() - 7, 14, 14), col, 1.6)
            p.setPen(QColor(col))
            p.setFont(T.mono(10, True, 0))
            p.drawText(QRectF(r.left() + 27, r.top(), g - 50, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                       i18n.t(label))
            if key == "sound":
                paint_icon(p, "volume-x" if muted else "volume-2",
                           QRectF(g - 22, r.center().y() - 7, 14, 14), T.WARN if muted else T.MUTED, 1.6)

    def _stack(self, c):
        n = len(c.takes) - 1
        above = (n + 1) // 2
        return above, n - above

    def y_main(self):
        top_chips = 16
        above = max([self._stack(c)[0] for c in self.p.clusters] + [0])
        return RULER + top_chips + 6 + above * (SLIM + GAP4)

    def slot_y(self, c, ti):
        """Vertical position of take ti. Active take = main row; others alternate above / below."""
        ym = self.y_main()
        if ti == c.active:
            return ym
        others = [k for k in range(len(c.takes)) if k != c.active]
        k = others.index(ti)
        above, below = self._stack(c)
        if k % 2 == 0:
            return ym - (k // 2 + 1) * (SLIM + GAP4)
        return ym + ROW + GAP4 + (k // 2) * (SLIM + GAP4)

    def _spring(self, ci, ti, target):
        key = (ci, ti)
        sp = self._y.get(key)
        if sp is None:
            self._yv[key] = target
            sp = self._y[key] = Spring(target, lambda v, k=key: (self._yv.__setitem__(k, v), self.update()))
        if abs(sp.t - target) > 0.5:
            sp.to(target)
        return self._yv[key]

    def block(self, ci):
        c = self.p.clusters[ci]
        return QRectF(self.x_of(c.start), self.y_main(), c.length * self.pps(), ROW)

    # ---------------------------------------------------------------- public
    def set_playhead(self, t):
        self.t = t
        self.update()

    def select(self, kind, idx):
        self.sel = (kind, idx)
        self.update()

    # ---------------------------------------------------------------- intent
    def intent(self, pos):
        x, y = pos.x(), pos.y()
        cl = self.p.clusters
        ym = self.y_main()
        if ym - 2 <= y <= ym + ROW + 2:
            for i, c in enumerate(cl):
                b = self.block(i)
                nxt = self.block(i + 1) if i + 1 < len(cl) else None
                if nxt is not None and self.p.gap_after(i) < 0.02 and abs(x - b.right()) <= CUT:
                    return ("roll", i)
                if nxt is not None and self.p.gap_after(i) >= 0.02 and b.right() < x < nxt.left():
                    return ("gap", i)
                if b.left() <= x <= b.left() + EDGE and not (i > 0 and self.p.gap_after(i - 1) < 0.02 and x - b.left() <= CUT):
                    return ("ripple_in", i)
                if b.right() - EDGE <= x <= b.right() and not (nxt is not None and self.p.gap_after(i) < 0.02 and b.right() - x <= CUT):
                    return ("ripple_out", i)
                if b.contains(pos):
                    return ("body", i)
        for i, c in enumerate(cl):                                              # takes above / below
            b = self.block(i)
            if b.left() <= x <= b.right():
                for ti in range(len(c.takes)):
                    if ti != c.active:
                        yy = self._yv.get((i, ti), self.slot_y(c, ti))
                        if yy <= y <= yy + SLIM:
                            return ("take", i, ti)
                yb = ym + ROW + 3
                if y >= self.height() - 22 and y <= self.height() - 4:
                    return ("audio", i)
        for k, tx in enumerate(self.p.texts):                                   # text chips
            r = QRectF(self.x_of(tx.start), RULER + 2, tx.dur * self.pps(), 14)
            if r.contains(pos):
                return ("text", k)
        if y < RULER:
            return ("ruler", 0)
        return None

    CURSORS = {"roll": Qt.SplitHCursor, "ripple_in": Qt.SizeHorCursor, "ripple_out": Qt.SizeHorCursor, "gap": Qt.PointingHandCursor,
               "take": Qt.PointingHandCursor, "body": Qt.OpenHandCursor, "text": Qt.OpenHandCursor, "audio": Qt.PointingHandCursor}
    LABEL = {"roll": "ROLL EDIT", "ripple_in": "RIPPLE TRIM", "ripple_out": "RIPPLE TRIM", "gap": "CLOSE GAP"}

    # ---------------------------------------------------------------- events
    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        if self.drag:
            kind, idx, last, applied = self.drag["kind"], self.drag["idx"], self.drag["x"], self.drag["applied"]
            want = (e.position().x() - last) / self.pps() - applied
            got = 0.0
            if kind == "roll":
                got = self.p.roll_edit(idx, want)
            elif kind == "ripple_out":
                got = self.p.ripple_trim(idx, "out", want)
            elif kind == "ripple_in":
                got = self.p.ripple_trim(idx, "in", want)
            elif kind == "text":
                tx = self.p.texts[idx]
                new = max(0.0, tx.start + want)
                got = new - tx.start
                tx.start = new
            self.drag["applied"] += got if kind != "ripple_in" else got
            self.edited.emit()
            self.update()
            return
        h = self.intent(e.position())
        self.hover = h
        self.setCursor(self.CURSORS.get(h[0], Qt.ArrowCursor) if h else Qt.ArrowCursor)
        self.update()

    def mousePressEvent(self, e):
        self.setFocus()
        if self.gutter and e.position().x() < self.gutter:           # track headers
            for key, _l, _i, r in self._header_rows():
                if key == "sound" and r.contains(e.position()) and self.p.clusters:
                    self.beforeEdit.emit()
                    mute = not all(c.audio.mute for c in self.p.clusters)
                    for c in self.p.clusters:
                        c.audio.mute = mute
                    self.edited.emit()
                    self.update()
            return
        h = self.intent(e.position())
        if not h:
            self.sel = ("none", -1)
            self.selected.emit("none", -1)
            self.update()
            return
        k = h[0]
        if k in ("roll", "ripple_in", "ripple_out", "text", "gap", "take"):
            self.beforeEdit.emit()
        if k in ("roll", "ripple_in", "ripple_out", "text"):
            self.drag = dict(kind=k, idx=h[1], x=e.position().x(), applied=0.0)
            if k == "text":
                self.sel = ("text", h[1])
                self.selected.emit("text", h[1])
            elif k != "roll":
                self.sel = ("video", h[1])
                self.selected.emit("video", h[1])
            self.setCursor(Qt.ClosedHandCursor if k == "text" else self.CURSORS[k])
        elif k == "gap":
            self.p.close_gap(h[1])
            self.edited.emit()
        elif k == "take":
            c = self.p.clusters[h[1]]
            c.active = h[2]
            self.sel = ("video", h[1])
            self.selected.emit("video", h[1])
            self.edited.emit()
        elif k == "body":
            self.sel = ("video", h[1])
            self.selected.emit("video", h[1])
            self.seek.emit(max(self.p.clusters[h[1]].start, min(self.t_of(e.position().x()), self.p.clusters[h[1]].end - 0.01)))
        elif k == "audio":
            self.sel = ("audio", h[1])
            self.selected.emit("audio", h[1])
        elif k == "ruler":
            self.seek.emit(max(0.0, self.t_of(e.position().x())))
        self.update()

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.drag = None
            self.setCursor(Qt.ArrowCursor)
            self.edited.emit()
        self.update()

    def leaveEvent(self, e):
        self.hover, self.mouse = None, None
        self.update()

    def wheelEvent(self, e):
        self.zoom = max(0.5, min(6.0, self.zoom * (1.12 if e.angleDelta().y() > 0 else 1 / 1.12)))
        self.update()

    def keyPressEvent(self, e):
        k, mod = e.key(), e.modifiers()
        ci = self.sel[1] if self.sel[0] in ("video", "audio") else -1
        if ci >= 0 and ((k in (Qt.Key_Up, Qt.Key_Down) and mod & Qt.AltModifier) or k in (Qt.Key_BracketLeft, Qt.Key_BracketRight)):
            self.beforeEdit.emit()
            self.p.cycle_take(ci, 1 if k in (Qt.Key_Down, Qt.Key_BracketRight) else -1)
            self.edited.emit()
            self.update()
        elif k == Qt.Key_Delete and self.sel[0] == "text":
            self.beforeEdit.emit()
            self.p.texts.pop(self.sel[1])
            self.sel = ("none", -1)
            self.selected.emit("none", -1)
            self.edited.emit()
        elif k == Qt.Key_Delete and ci >= 0 and len(self.p.clusters) > 1:
            self.beforeEdit.emit()
            self.p.delete_cluster(ci)
            self.sel = ("none", -1)
            self.selected.emit("none", -1)
            self.edited.emit()
        else:
            super().keyPressEvent(e)

    def _hint(self):
        if getattr(self, "_drop_hint", None) is None:
            from .dropzone import DropOverlay
            self._drop_hint = DropOverlay(self, "timeline")
        return self._drop_hint

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hint().show_for(e.mimeData(), has_project=True)

    def dragLeaveEvent(self, e):
        self._hint().hide_zone()

    def dropEvent(self, e):
        self._hint().hide_zone()
        urls = [u.toLocalFile() for u in e.mimeData().urls()]
        h = self.intent(e.position())
        self.files.emit(urls, h[1] if h and h[0] in ("body", "take", "audio") else -1)

    # ----------------------------------------------------------------- paint
    def _shimmer(self, p, r):
        """While the filmstrip is being read: a soft band of light sweeps across the clip (motion on)."""
        import time as _t
        p.fillRect(r, QColor(T.PANEL2))
        if not T.motion():
            return
        ph = (_t.perf_counter() * 0.8) % 1.0
        x = r.left() - 120 + ph * (r.width() + 240)
        g = QLinearGradient(x - 90, 0, x + 90, 0)
        sh = 0 if T.is_light() else 255                     # a sheen on dark, a shadow on light
        g.setColorAt(0.0, QColor(sh, sh, sh, 0))
        g.setColorAt(0.5, QColor(sh, sh, sh, 14 if T.is_light() else 18))
        g.setColorAt(1.0, QColor(sh, sh, sh, 0))
        p.fillRect(r, g)
        QTimer.singleShot(33, self.update)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        W, H = self.width(), self.height()
        tick = QColor(0, 0, 0, 45) if T.is_light() else QColor(255, 255, 255, 38)
        p.fillRect(QRectF(0, 0, W, RULER), QColor(T.PANEL))                          # ruler strip
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawLine(QPointF(0, RULER), QPointF(W, RULER))
        step = 1 if self.pps() > 46 else (5 if self.pps() > 12 else 10)
        for s in range(0, int(max(self.p.length, 6)) + 2):
            if s % step:
                continue
            x = self.x_of(s)
            big = s % (step * 5) == 0
            p.setPen(tick)
            p.drawLine(QPointF(x, RULER - (10 if big else 5)), QPointF(x, RULER))
            if big:
                p.setPen(QColor(T.FAINT))
                p.setFont(T.mono(10, False, 0))
                p.drawText(QPointF(x + (8 if s == 0 else 5), 12), f"{s // 60:d}:{s % 60:02d}")
        if not self.p.clusters:
            p.setPen(QColor(T.FAINT))
            p.setFont(T.mono(12, False, 0))
            p.drawText(QRectF(0, RULER, W, H - RULER), Qt.AlignCenter, "Drop videos or photos here")
            return
        ym = self.y_main()
        for ci, c in enumerate(self.p.clusters):
            b = self.block(ci)
            sel = self.sel == ("video", ci)
            for ti, tk in enumerate(c.takes):
                y = self._spring(ci, ti, self.slot_y(c, ti))
                if ti == c.active:
                    r = QRectF(b.left(), y, b.width(), ROW)
                    clip = QPainterPath()
                    clip.addRoundedRect(r, 6, 6)
                    p.save()
                    p.setClipPath(clip)
                    p.fillRect(r, QColor(T.SEL if sel else T.PANEL2))
                    strip = THUMBS.get(tk.path)
                    if strip:                                                        # filmstrip inside the clip
                        x = r.left()
                        dur = max(0.01, float(getattr(tk, "dur", 0) or 0))
                        sp = getattr(c, "speed", 1.0) or 1.0
                        while x < r.right() - 1:                                     # each tile shows its moment
                            pm0 = strip[0]
                            tw = max(8.0, pm0.width() * (ROW - 16) / max(1, pm0.height()))
                            tm = tk.in_s + ((x + tw / 2 - r.left()) / max(1.0, r.width())) * c.length * sp
                            k = int(tm / dur * len(strip)) if getattr(tk, "dur", 0) else int((x - r.left()) / tw)
                            pm = strip[max(0, min(len(strip) - 1, k))]
                            p.drawPixmap(QRectF(x, r.top() + 15, tw, ROW - 16), pm, QRectF(pm.rect()))
                            x += tw
                        p.fillRect(QRectF(r.left(), r.top(), r.width(), 15), QColor(T.SEL if sel else T.PANEL2))
                    else:
                        THUMBS.request(tk.path)
                        self._shimmer(p, QRectF(r.left(), r.top() + 15, r.width(), ROW - 16))
                    p.restore()
                    p.setPen(QPen(QColor(T.GREEN if sel else T.LINE2), 1.6 if sel else 1))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
                    p.setPen(QColor(T.TEXT))
                    p.setFont(T.mono(10, True, 0))
                    extra = f"  ·  take {c.active + 1}/{len(c.takes)}" if len(c.takes) > 1 else ""
                    p.drawText(QRectF(r.left() + 8, r.top(), r.width() - 14, 15), Qt.AlignLeft | Qt.AlignVCenter,
                               p.fontMetrics().elidedText(f"{tk.label[:40]}  ·  {c.length:.1f} s{extra}",
                                                          Qt.ElideRight, int(r.width() - 14)))
                else:
                    r = QRectF(b.left() + 4, y, b.width() - 8, SLIM)
                    p.setPen(QPen(QColor(T.LINE2), 1, Qt.DashLine if sel else Qt.SolidLine))
                    p.setBrush(QColor(T.OVER))
                    p.drawRoundedRect(r, 4, 4)
                    p.setPen(QColor(T.MUTED))
                    p.setFont(T.mono(10, False, 0))
                    p.drawText(r.adjusted(7, 0, -4, 0), Qt.AlignLeft | Qt.AlignVCenter, f"Take {ti + 1}  ·  {tk.label}")
            a = c.audio                                                              # audio chip
            ar = QRectF(b.left(), H - 20, b.width(), 15)
            asel = self.sel == ("audio", ci)
            p.setPen(QPen(QColor(T.GREEN if asel else T.LINE2), 1.4 if asel else 1))
            p.setBrush(QColor(T.PANEL2))
            p.drawRoundedRect(ar, 4, 4)
            mid = ar.center().y()
            src = c.take.path
            pk = WAVES.get(src) if not getattr(c.take, "photo", "") else ()
            if pk is None:
                WAVES.request(src)
            if pk is not None and (len(pk) == 0 or float(pk.max()) <= 0.0):
                p.setPen(QColor(T.FAINT))
                p.setFont(T.mono(9, False, 0))
                p.drawText(ar.adjusted(36, 0, -6, 0), Qt.AlignLeft | Qt.AlignVCenter,
                           i18n.t("No sound") if len(pk) == 0 else i18n.t("Silent"))
            else:                                                                    # the real waveform, as dots
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.MUTED if a.mute else (T.GREEN if asel else T.GREEN_DIM)))
                sp = getattr(c, "speed", 1.0) or 1.0
                gain = 10 ** (a.gain_db / 20.0)
                for k in range(max(0, int((ar.width() - 40) // 4))):
                    xx = ar.left() + 36 + k * 4
                    if pk is None:
                        v = 0.12
                    else:
                        tm = c.take.in_s + (k * 4 + 2) / max(1.0, ar.width() - 40) * c.length * sp
                        i0 = int(tm * WAVES.RATE)
                        v = float(pk[min(len(pk) - 1, max(0, i0))]) * gain if len(pk) else 0
                    v = min(1.0, v) * (0.25 if a.mute else 1.0)
                    hh = 0.9 + 5.2 * v
                    p.drawRoundedRect(QRectF(xx - 1.1, mid - hh, 2.2, hh * 2), 1.1, 1.1)
            p.setPen(QColor(T.TEXT if not a.mute else T.MUTED))
            p.setFont(T.mono(9, True, 0))
            p.drawText(QRectF(ar.left() + 7, ar.top(), 30, 15), Qt.AlignVCenter, "Mute" if a.mute else f"{a.gain_db:+.0f}")

        for k, tx in enumerate(self.p.texts):                                         # text chips
            r = QRectF(self.x_of(tx.start), RULER + 2, tx.dur * self.pps(), 15)
            sel = self.sel == ("text", k)
            p.setPen(QPen(QColor(T.GREEN if sel else T.LINE2), 1.2))
            p.setBrush(QColor(T.SEL) if sel else QColor(T.OVER))
            p.drawRoundedRect(r, 4, 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.GREEN if sel else T.MUTED))
            p.drawRoundedRect(QRectF(r.left() + 5, r.top() + 4, 2, r.height() - 8), 1, 1)
            p.setPen(QColor(T.TEXT))
            p.setFont(T.mono(10, sel, 0))
            p.drawText(r.adjusted(12, 0, -4, 0), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(tx.text.replace("\n", "  ")[:60], Qt.ElideRight, int(r.width() - 16)))
        if self.show_pacing and self.pacing is not None:                               # retention heat strip (+ red tint on slow clips)
            from .pacing import BIN
            cols = {0: QColor("#ff5a5a"), 1: QColor("#ffd23f"), 2: QColor(T.GREEN)}
            pps = self.pps()
            for tt, col in zip(self.pacing["t"], self.pacing["color"]):
                c = QColor(cols[int(col)])
                c.setAlpha(230)
                p.fillRect(QRectF(self.x_of(tt - BIN / 2), RULER - 6, BIN * pps + 0.6, 6), c)
            for ci, c in enumerate(self.p.clusters):
                if self.pacing["per_clip"].get(c.id, 1) < 0.30:
                    b = self.block(ci)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(255, 90, 90, 38))
                    p.drawRoundedRect(b, 5, 5)
            for a0, b0, why in self.pacing["flags"]:
                p.setPen(QColor("#ff5a5a"))
                p.setFont(T.mono(8, True, 1))
                p.drawText(QRectF(self.x_of(a0), H - 36, max(60, (b0 - a0) * pps), 12), Qt.AlignLeft, "SLOW")
        if self.gutter:
            self._paint_headers(p)
        x = self.x_of(self.t)                                                          # playhead
        p.setPen(QPen(QColor(T.GREEN), 1.6))
        p.drawLine(QPointF(x, 2), QPointF(x, H - 2))
        p.setBrush(QColor(T.GREEN))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(x - 5, 0), QPointF(x + 5, 0), QPointF(x + 5, 6), QPointF(x, 11),
                                 QPointF(x - 5, 6)]))
        if self.hover and self.hover[0] in self.LABEL and self.mouse is not None:      # intent pill + marker
            lab = self.LABEL[self.hover[0]]
            mx = self.mouse.x()
            if self.hover[0] in ("roll", "ripple_in", "ripple_out"):
                p.setPen(QPen(QColor(T.GREEN), 2.2))
                i = self.hover[1]
                bx = self.block(i)
                ex = bx.right() if self.hover[0] in ("roll", "ripple_out") else bx.left()
                p.drawLine(QPointF(ex, ym - 4), QPointF(ex, ym + ROW + 4))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.PANEL if T.is_light() else QColor(0, 0, 0, 215)))
            w = 12 + 7.2 * len(lab)
            r = QRectF(min(max(4, mx - w / 2), W - w - 4), ym - 26 if ym > 40 else ym + ROW + 6, w, 18)
            p.drawRoundedRect(r, 9, 9)
            p.setPen(QColor(T.GREEN))
            p.setFont(T.mono(9, True, 1.2))
            p.drawText(r, Qt.AlignCenter, lab)
