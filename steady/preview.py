"""Preview canvas (hold-to-compare original, viewfinder, shape selection) + threaded render engine for lag-free playback."""
import time

import numpy as np
from PySide6.QtCore import (Qt, QMutex, QThread, QTimer, QWaitCondition, Signal, Slot, QPointF, QRectF)
from PySide6.QtGui import (QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QWidget

from . import theme as T
from .dots import draw_dot_text, width_cells


class PreviewEngine(QThread):
    """Renders preview frames off the UI thread. Always renders the NEWEST requested frame (drops old ones),
    so playback never lags behind and scrubbing stays instant."""
    frame = Signal(int, object, object, object, object)
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.st = self.plan = None
        self.target, self.width, self._dirty, self._run = 0, 960, False, True
        # adaptive playback resolution: while playing, frames that take longer than the frame time are rendered
        # smaller (never below 480 px wide) so playback keeps up; paused frames are always full size
        self.playing, self._w_play = False, None
        self.m, self.cv = QMutex(), QWaitCondition()

    def configure(self, st=None, width=None):
        self.m.lock()
        if st is not None:
            self.st = st
        if width is not None:
            self.width = width
        self._dirty = True
        self.cv.wakeAll()
        self.m.unlock()

    def request(self, idx=None, plan=None):
        self.m.lock()
        if idx is not None:
            self.target = idx
        if plan is not None:
            self.plan = plan
        self._dirty = True
        self.cv.wakeAll()
        self.m.unlock()

    def stop(self):
        self.m.lock()
        self._run = False
        self.cv.wakeAll()
        self.m.unlock()
        self.wait(3000)

    def run(self):
        while True:
            self.m.lock()
            while self._run and not self._dirty:
                self.cv.wait(self.m)
            if not self._run:
                self.m.unlock()
                return
            idx, st, plan, w = self.target, self.st, self.plan, self.width
            self._dirty = False
            self.m.unlock()
            if st is None or plan is None or st.n == 0:
                continue
            budget = 1.0 / max(1.0, float(getattr(st, "fps", 30) or 30))
            if self.playing:
                w = min(w, self._w_play or w)
            t0 = time.perf_counter()
            try:
                a, b = st.preview_frame(idx, w, plan)
                if a is not None:
                    comp = st.companions(idx, b, plan) if plan.aspects else {}
                    self.frame.emit(idx, a, b, st.subject_view(idx, w, plan), comp)
            except Exception as e:      # noqa
                self.failed.emit(f"{type(e).__name__}: {e}")
            dt = time.perf_counter() - t0
            if self.playing:
                if dt > budget * 0.9:
                    self._w_play = max(480, int(w * 0.8))
                elif dt < budget * 0.45:
                    self._w_play = min(self.width, int(w * 1.15))
            else:
                self._w_play = None


def _pix(img):
    h, w = img.shape[:2]
    img = np.ascontiguousarray(img)
    return QPixmap.fromImage(QImage(img.data, w, h, 3 * w, QImage.Format_BGR888))


def perf_fx():
    try:
        from . import perf
        return bool(perf.profile().get("scene_fx", True))
    except Exception:
        return True


class Preview(QWidget):
    shapeChanged = Signal(bool)
    clicked = Signal()
    dropped = Signal(list)
    maskMoved = Signal(float, float)
    picked = Signal(float, float)          # eyedropper click, normalised
    painted = Signal(float, float)         # paint mode: every point of a drag, normalised
    paintEnd = Signal()
    cropChanged = Signal(float, float, float, float)
    cropCancel = Signal()           # Esc while the crop tool is open
    cropDone = Signal()             # Enter while the crop tool is open
    zoomChanged = Signal(float)            # zoom settled (1.0 = fit) - photos re-render at the shown size
    textPicked = Signal(int)               # a title was clicked on the video (-1 = clicked away from every title)
    textEditStart = Signal()               # a move / resize / turn of a title begins (undo point)
    textEdited = Signal(bool)              # the title changed on the video (True = the drag ended)
    textOpen = Signal(int)                 # double-click on a title: edit its words

    def __init__(self):
        super().__init__()
        self.setMinimumSize(520, 320)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.pa = self.pb = None
        self.split, self.tool, self.shape, self.brush_r = 1.0, None, None, 14
        self.original = False          # True while the ORIGINAL button is held / toggled
        self._orig_k = 0.0             # 0..1 crossfade towards the original
        self._orig_timer = QTimer(self)
        self._orig_timer.setInterval(16)
        self._orig_timer.timeout.connect(self._orig_step)
        self._drag = self._draw = False
        self.sub = None
        self._mouse = None
        self.texts, self.t = [], 0.0
        self.cmask = None          # colour-grading mask outline (grade.Mask) - NOT the subject mask() below
        self._mdrag = False
        self.picker = False        # eyedropper armed
        self.crop = None           # (x0,y0,x1,y1) normalised while the crop tool is open
        self._cdrag = None
        self.paint = None          # photo paint mode: "heal" | "brush" | "point" | "eye" | "place"
        self.paint_r = 0.04        # brush radius, fraction of the short side
        self.heal_trail = []       # [(nx, ny, r)] the heal stroke being painted (shown until the heal is done)
        self._painting = False
        self.overlays = []         # photo tool outlines: ("ellipse",cx,cy,rx,ry,ang,sel) / ("line",x0,y0,x1,y1,sel) / ("dot",x,y,sel)
        # zoom + pan (1.0 = fit). Animated: _zoom/_pan glide to their targets.
        self.zoom, self._zoom_t = 1.0, 1.0
        self.pan, self._pan_t = QPointF(0, 0), QPointF(0, 0)
        self.native_w = 0          # the photo's real width in pixels (for the 100% readout)
        self._panning = None
        self._space = False
        self._zoom_hud = 0.0
        self._ztimer = QTimer(self)
        self._ztimer.setInterval(16)
        self._ztimer.timeout.connect(self._zoom_step)
        self._zsettle = QTimer(self)
        self._zsettle.setSingleShot(True)
        self._zsettle.setInterval(180)
        self._zsettle.timeout.connect(lambda: self.zoomChanged.emit(self.zoom))
        # the selected mask, shown as a green tint that fades in and out
        self._mask_img = None
        self._mask_k, self._mask_target = 0.0, 0.0
        self._mtimer = QTimer(self)
        self._mtimer.setInterval(16)
        self._mtimer.timeout.connect(self._mask_step)
        # busy indicator (heal, smart select)
        self._busy = ""
        self._spin = 0.0
        self._btimer = QTimer(self)
        self._btimer.setInterval(16)
        self._btimer.timeout.connect(self._busy_step)

    # ------------------------------------------------------------------ data
    def set_pair(self, a, b, sub=None):
        self.pa, self.pb, self.sub = _pix(a), _pix(b), sub
        self._amb = None
        try:                                          # ambient light: the picture's own colours, very low-res
            if self.pb is not None and perf_fx():
                small = self.pb.scaled(24, 14, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).toImage()
                from PySide6.QtGui import QImage as _QI
                amb = _QI(36, 24, _QI.Format_ARGB32_Premultiplied)    # transparent margin = soft edges when blown up
                amb.fill(Qt.transparent)
                q = QPainter(amb)
                q.drawImage(6, 5, small)
                q.end()
                self._amb = amb
        except Exception:
            self._amb = None
        self.update()

    def set_picker(self, on):
        self.picker = bool(on)
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self.update()

    def set_crop(self, box):
        self.crop = tuple(box) if box else None
        if box:                                        # Esc / Enter reach the crop tool straight away
            self.setFocusPolicy(Qt.StrongFocus)
            self.setFocus()
        self.update()

    def set_paint(self, mode, radius=None):
        """Arm a photo paint tool. Every drag point arrives as painted(nx, ny); paintEnd() on release."""
        self.paint = mode
        if mode is None:
            self.heal_trail = []
        if radius is not None:
            self.paint_r = float(radius)
        self.setCursor(Qt.BlankCursor if mode in ("heal", "brush") else (Qt.PointingHandCursor if mode in ("select", "remove")
                                                                           else (Qt.CrossCursor if mode else Qt.ArrowCursor)))
        self.update()

    def set_overlays(self, items):
        self.overlays = list(items or [])
        self.update()

    def _npos(self, pos):
        r, _s = self._rect()
        return (min(1.0, max(0.0, (pos.x() - r.left()) / max(1.0, r.width()))),
                min(1.0, max(0.0, (pos.y() - r.top()) / max(1.0, r.height()))))

    def set_mask(self, mk):
        """Show a draggable outline for the colour mask (None hides it)."""
        self.cmask = mk
        self.update()

    def clear(self):
        self.pa = self.pb = self.sub = None
        self.clear_shape()
        self.update()

    def _area(self):
        return QRectF(self.rect()).adjusted(18, 18, -18, -18)

    def _rect(self):
        w, h = self.pa.width(), self.pa.height()
        area = self._area()
        s = min(area.width() / w, area.height() / h) * self.zoom
        c = area.center() + self.pan
        return QRectF(c.x() - w * s / 2, c.y() - h * s / 2, w * s, h * s), s

    # ------------------------------------------------------------------ zoom
    def _clamp_pan(self, pan, zoom):
        if self.pa is None:
            return QPointF(0, 0)
        w, h = self.pa.width(), self.pa.height()
        area = self._area()
        s = min(area.width() / w, area.height() / h) * zoom
        mx = max(0.0, (w * s - area.width()) / 2)
        my = max(0.0, (h * s - area.height()) / 2)
        return QPointF(min(mx, max(-mx, pan.x())), min(my, max(-my, pan.y())))

    def set_zoom(self, z, anchor=None, animate=True):
        """Zoom to z (1 = fit), keeping the picture point under `anchor` (widget coords) where it is."""
        if self.pa is None:
            return
        z = min(32.0, max(1.0, z))
        area = self._area()
        pan = self._pan_t
        if anchor is not None and z != self._zoom_t:
            c = area.center() + pan
            k = z / self._zoom_t
            pan = QPointF(anchor.x() - (anchor.x() - c.x()) * k - area.center().x(),
                          anchor.y() - (anchor.y() - c.y()) * k - area.center().y())
        if z <= 1.0:
            pan = QPointF(0, 0)
        self._zoom_t, self._pan_t = z, self._clamp_pan(pan, z)
        import time
        self._zoom_hud = time.monotonic() + 1.4
        QTimer.singleShot(1500, self.update)
        if animate and T.motion():
            self._ztimer.start()
        else:
            self.zoom, self.pan = self._zoom_t, QPointF(self._pan_t)
            self.update()
        self._zsettle.start()

    def zoom_fit(self):
        self.set_zoom(1.0)

    def zoom_actual(self, anchor=None):
        """100%: one photo pixel per screen pixel."""
        if self.pa is None:
            return
        area = self._area()
        fit_w = self.pa.width() * min(area.width() / self.pa.width(), area.height() / self.pa.height())
        native = self.native_w or self.pa.width()
        self.set_zoom(native / max(1.0, fit_w * self.devicePixelRatioF()), anchor)

    def zoom_by(self, k, anchor=None):
        self.set_zoom(self._zoom_t * k, anchor)

    def zoom_percent(self):
        if self.pa is None:
            return 100
        r, _s = self._rect()
        native = self.native_w or self.pa.width()
        return int(round(r.width() * self.devicePixelRatioF() / max(1, native) * 100))

    def display_width_px(self):
        """How many device pixels wide the picture is drawn now (what a photo render should deliver)."""
        if self.pa is None:
            return int(self.width() * self.devicePixelRatioF())
        r, _s = self._rect()
        return int(r.width() * self.devicePixelRatioF())

    def _zoom_step(self):
        self.zoom += (self._zoom_t - self.zoom) * 0.28
        self.pan += (self._pan_t - self.pan) * 0.28
        if abs(self.zoom - self._zoom_t) < 0.002 and abs(self.pan.x() - self._pan_t.x()) + abs(self.pan.y() - self._pan_t.y()) < 0.5:
            self.zoom, self.pan = self._zoom_t, QPointF(self._pan_t)
            self._ztimer.stop()
        self.update()

    # ------------------------------------------------------------------ mask overlay
    def set_mask_overlay(self, alpha):
        """alpha: float 0..1 array (any size) of the selected mask, or None to fade it out."""
        if alpha is None:
            self._mask_target = 0.0
        else:
            a = np.clip(alpha, 0, 1)
            h, w = a.shape[:2]
            rgba = np.empty((h, w, 4), np.uint8)
            g = (a * 255).astype(np.uint8)
            # the tint, plus a brighter rim where the mask ends so its edge reads clearly
            import cv2
            edge = cv2.morphologyEx(((a > 0.5) * 255).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
            acc = QColor(T.GREEN)                     # the theme's accent green
            rgba[..., 0] = acc.red()
            rgba[..., 1] = acc.green()
            rgba[..., 2] = acc.blue()
            rgba[..., 3] = np.maximum((g.astype(np.float32) * 0.5).astype(np.uint8), edge)
            self._mask_img = QImage(rgba.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
            self._mask_target = 1.0
        if T.motion():
            self._mtimer.start()
        else:
            self._mask_k = self._mask_target
            self.update()

    def _mask_step(self):
        self._mask_k += (self._mask_target - self._mask_k) * 0.22
        if abs(self._mask_k - self._mask_target) < 0.01:
            self._mask_k = self._mask_target
            self._mtimer.stop()
        self.update()

    # ------------------------------------------------------------------ busy
    def set_busy(self, text):
        from . import i18n
        self._busy = i18n.t(text)
        self._btimer.start()
        self.update()

    @Slot()
    def clear_busy(self):
        self._busy = ""
        self._btimer.stop()
        self.update()

    def _busy_step(self):
        self._spin = (self._spin + 7.0) % 360
        self.update()

    def _ipt(self, pos):
        r, s = self._rect()
        return QPointF((pos.x() - r.left()) / s, (pos.y() - r.top()) / s)

    # ------------------------------------------------------------- selection
    def set_tool(self, tool):
        self.tool = tool
        self.setCursor(Qt.CrossCursor if tool else Qt.SizeHorCursor)
        self.update()

    def clear_shape(self):
        self.shape = None
        self.shapeChanged.emit(False)
        self.update()

    def mask(self):
        """uint8 mask (preview-pixel size) of the drawn shape, or None."""
        if self.shape is None or self.pa is None:
            return None
        w, h = self.pa.width(), self.pa.height()
        img = QImage(w, h, QImage.Format_Grayscale8)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setBrush(QColor(255, 255, 255))
        p.setPen(Qt.NoPen)
        kind = self.shape[0]
        if kind in ("box", "ellipse"):
            rr = QRectF(self.shape[1], self.shape[2]).normalized()
            (p.drawRect if kind == "box" else p.drawEllipse)(rr)
        elif kind == "lasso":
            p.drawPolygon(QPolygonF(self.shape[1]))
        else:
            p.setBrush(Qt.NoBrush)
            for stroke in self.shape[1]:
                p.setPen(QPen(QColor(255, 255, 255), self.shape[2] * 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                if len(stroke) == 1:
                    p.drawPoint(stroke[0])
                else:
                    p.drawPolyline(QPolygonF(stroke))
        p.end()
        arr = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine())[:, :w].copy()
        return arr if arr.any() else None

    # ---------------------------------------------------------------- events
    def _hint(self):
        if getattr(self, "_drop_hint", None) is None:
            from .dropzone import DropOverlay
            self._drop_hint = DropOverlay(self, "editor")
        return self._drop_hint

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hint().show_for(e.mimeData(), has_project=self.pa is not None)

    def dragLeaveEvent(self, e):
        self._hint().hide_zone()

    def dropEvent(self, e):
        self._hint().hide_zone()
        ps = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if ps:
            self.dropped.emit(ps)

    # ----------------------------------------------------------------- titles on the video
    def _text_free(self):
        return not (self.paint or self.picker or self.tool or self.crop is not None)

    def _visible_texts(self):
        out = []
        for i, it in enumerate(self.texts or []):
            if it.text and it.start - 0.05 <= self.t < it.start + it.dur:
                out.append((i, it))
        return out

    def _text_geo(self, it):
        from .titles import bounds
        r, _s = self._rect()
        poly, c, rot = bounds(it, r, self.t)
        pts = [poly.at(k) for k in range(4)]
        top = QPointF((pts[0].x() + pts[1].x()) / 2, (pts[0].y() + pts[1].y()) / 2)
        v = top - c
        n = max(1e-3, (v.x() ** 2 + v.y() ** 2) ** 0.5)
        knob = top + QPointF(v.x() / n * 26, v.y() / n * 26)
        return poly, pts, c, knob, top

    def _text_hit(self, pos):
        """(index, part) of the title under the pointer: part is 'rotate', 'corner' or 'move'."""
        ed = getattr(self, "edit_text", None)
        vis = self._visible_texts()
        for i, it in vis:                                  # handles of the selected title first
            if it is ed:
                poly, pts, c, knob, top = self._text_geo(it)
                if (pos - knob).manhattanLength() < 14:
                    return i, "rotate"
                for q in pts:
                    if (pos - q).manhattanLength() < 14:
                        return i, "corner"
        for i, it in reversed(vis):
            poly, pts, c, knob, top = self._text_geo(it)
            if poly.containsPoint(pos, Qt.OddEvenFill):
                return i, "move"
        return -1, None

    def _text_press(self, e):
        pos = e.position()
        i, part = self._text_hit(pos)
        if i < 0:
            if getattr(self, "edit_text", None) is not None and self._area().contains(pos):
                self.textPicked.emit(-1)
            return False
        it = self.texts[i]
        if it is not getattr(self, "edit_text", None):
            self.textPicked.emit(i)
        _poly, _pts, c, _k, _t = self._text_geo(it)
        self.textEditStart.emit()
        self._tdrag = dict(it=it, part=part, p0=QPointF(pos), x=it.x, y=it.y, size=it.size,
                           rot=float(getattr(it, "rot", 0.0) or 0.0), c=QPointF(c))
        self.setCursor(Qt.ClosedHandCursor if part == "move" else Qt.CrossCursor)
        return True

    def _text_drag(self, e):
        import math as _m
        d = self._tdrag
        it, pos = d["it"], e.position()
        r, _s = self._rect()
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        self._guides = []
        if d["part"] == "move":
            dx, dy = (pos.x() - d["p0"].x()) / r.width(), (pos.y() - d["p0"].y()) / r.height()
            if shift:                                      # keep it on one axis
                if abs(dx * r.width()) > abs(dy * r.height()):
                    dy = 0.0
                else:
                    dx = 0.0
            x, y = d["x"] + dx, d["y"] + dy
            tol_x, tol_y = 7.0 / r.width(), 7.0 / r.height()
            for gx in (0.5, 0.1, 0.9):
                if abs(x - gx) < tol_x:
                    x = gx
                    self._guides.append(("v", gx))
                    break
            for gy in (0.5, 0.1, 0.9):
                if abs(y - gy) < tol_y:
                    y = gy
                    self._guides.append(("h", gy))
                    break
            it.x, it.y = min(1.2, max(-0.2, x)), min(1.2, max(-0.2, y))
        elif d["part"] == "corner":
            c = d["c"]
            d0 = max(4.0, ((d["p0"].x() - c.x()) ** 2 + (d["p0"].y() - c.y()) ** 2) ** 0.5)
            d1 = ((pos.x() - c.x()) ** 2 + (pos.y() - c.y()) ** 2) ** 0.5
            it.size = min(0.45, max(0.012, d["size"] * d1 / d0))
        else:
            c = d["c"]
            a0 = _m.degrees(_m.atan2(d["p0"].y() - c.y(), d["p0"].x() - c.x()))
            a1 = _m.degrees(_m.atan2(pos.y() - c.y(), pos.x() - c.x()))
            rot = d["rot"] + (a1 - a0)
            rot = (rot + 180.0) % 360.0 - 180.0
            if shift:
                rot = round(rot / 15.0) * 15.0
            else:
                for snap in (0.0, 90.0, -90.0, 180.0, -180.0):
                    if abs(rot - snap) < 3.0:
                        rot = snap
            it.rot = rot
        self.textEdited.emit(False)
        self.update()

    def _paint_text_selection(self, p):
        ed = getattr(self, "edit_text", None)
        if ed is None or not ed.text or not (ed.start - 0.05 <= self.t < ed.start + ed.dur) or self.tool:
            return
        poly, pts, c, knob, top = self._text_geo(ed)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 120), 3))
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(255, 255, 255, 230), 1.2))
        p.drawPolygon(poly)
        p.drawLine(top, knob)
        for q in pts:
            p.setPen(QPen(QColor(0, 0, 0, 150), 1))
            p.setBrush(QColor(255, 255, 255))
            p.drawRect(QRectF(q.x() - 4, q.y() - 4, 8, 8))
        p.setBrush(QColor(T.GREEN))
        p.setPen(QPen(QColor(0, 0, 0, 150), 1))
        p.drawEllipse(knob, 5.5, 5.5)
        r, _s = self._rect()
        for kind, v in getattr(self, "_guides", []) if getattr(self, "_tdrag", None) else []:
            pen = QPen(QColor(T.GREEN), 1, Qt.DashLine)
            p.setPen(pen)
            if kind == "v":
                x = r.left() + v * r.width()
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            else:
                y = r.top() + v * r.height()
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        p.restore()

    def mousePressEvent(self, e):
        if self.pa is None:
            self.clicked.emit()
            return
        if e.button() == Qt.LeftButton and not self._space and self._text_free() and self.texts and \
                self._text_press(e):
            return
        if e.button() == Qt.MiddleButton or (self._space and e.button() == Qt.LeftButton) or \
                (e.button() == Qt.LeftButton and self.zoom > 1.001 and not (self.paint or self.picker or self.tool
                                                                             or self.crop is not None)
                 and not (self.cmask is not None and self._on_cmask(e.position()))):
            self._panning = (e.position(), QPointF(self._pan_t))
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.picker:
            self.picked.emit(*self._npos(e.position()))
            return
        if self.paint:
            self._painting = True
            self.painted.emit(*self._npos(e.position()))
            return
        if self.crop is not None:
            self._cdrag = self._crop_handle(e.position())
            if self._cdrag:
                return
        if self.tool:
            q = self._ipt(e.position())
            self._draw = True
            if self.tool == "brush":
                strokes = self.shape[1] if self.shape and self.shape[0] == "brush" else []
                strokes.append([q])
                self.shape = ("brush", strokes, self.brush_r)
            elif self.tool == "lasso":
                self.shape = ("lasso", [q])
            else:
                self.shape = (self.tool, q, q)
        elif self.cmask is not None and self._on_cmask(e.position()):
            self._mdrag = True
        else:
            self._drag = False          # the split slider is gone; use the ORIGINAL button to compare

    def set_original(self, on):
        """Show the untouched frame (crossfades in ~140 ms, so the eye can track the change)."""
        self.original = bool(on)
        self._orig_timer.start()

    def _orig_step(self):
        target = 1.0 if self.original else 0.0
        self._orig_k += (target - self._orig_k) * 0.38
        if abs(self._orig_k - target) < 0.01:
            self._orig_k = target
            self._orig_timer.stop()
        self.update()

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        if getattr(self, "_tdrag", None):
            self._text_drag(e)
            return
        if self.texts and self._text_free() and not self._space and self._panning is None and not e.buttons():
            i, part = self._text_hit(e.position())
            want = {"move": Qt.SizeAllCursor, "corner": Qt.SizeFDiagCursor, "rotate": Qt.CrossCursor}.get(part)
            if want is not None:
                self.setCursor(want)
                self._tcursor = True
            elif getattr(self, "_tcursor", False):
                self.setCursor(Qt.ArrowCursor)
                self._tcursor = False
        if self._panning is not None:
            start, pan0 = self._panning
            self._pan_t = self._clamp_pan(pan0 + (e.position() - start), self._zoom_t)
            self.pan = QPointF(self._pan_t)
            self.update()
            return
        if self.paint:
            if self._painting and self.paint in ("heal", "brush"):   # click tools take one point per press
                self.painted.emit(*self._npos(e.position()))
            self.update()
            return
        if self._draw and self.shape:
            q = self._ipt(e.position())
            if self.shape[0] == "lasso":
                self.shape[1].append(q)
            elif self.shape[0] == "brush":
                self.shape[1][-1].append(q)
            else:
                self.shape = (self.shape[0], self.shape[1], q)
        elif self._cdrag:
            r, _s = self._rect()
            nx = min(1.0, max(0.0, (e.position().x() - r.left()) / max(1.0, r.width())))
            ny = min(1.0, max(0.0, (e.position().y() - r.top()) / max(1.0, r.height())))
            x0, y0, x1, y1 = self.crop
            if "l" in self._cdrag:
                x0 = min(nx, x1 - 0.05)
            if "r" in self._cdrag:
                x1 = max(nx, x0 + 0.05)
            if "t" in self._cdrag:
                y0 = min(ny, y1 - 0.05)
            if "b" in self._cdrag:
                y1 = max(ny, y0 + 0.05)
            if self._cdrag == "m":                     # drag inside the frame: move it, same size
                ax, ay, bx0, by0, bx1, by1 = self._cgrab
                dx = min(max(nx - ax, -bx0), 1 - bx1)
                dy = min(max(ny - ay, -by0), 1 - by1)
                x0, y0, x1, y1 = bx0 + dx, by0 + dy, bx1 + dx, by1 + dy
            self.crop = (x0, y0, x1, y1)
            self.cropChanged.emit(*self.crop)
        elif self._mdrag:
            r, _s = self._rect()
            self.cmask.cx = min(1.0, max(0.0, (e.position().x() - r.left()) / max(1.0, r.width())))
            self.cmask.cy = min(1.0, max(0.0, (e.position().y() - r.top()) / max(1.0, r.height())))
            self.maskMoved.emit(self.cmask.cx, self.cmask.cy)
        elif self._drag:
            self._set_split(e.position().x())
        self.update()

    def _on_cmask(self, pos):
        r, _s = self._rect()
        cx = r.left() + self.cmask.cx * r.width()
        cy = r.top() + self.cmask.cy * r.height()
        return (abs(pos.x() - cx) < self.cmask.rx * r.width() + 14 and
                abs(pos.y() - cy) < self.cmask.ry * r.height() + 14)

    def _crop_handle(self, pos):
        """Which corner/edge of the crop box is under the pointer ('tl', 'r', ...)."""
        r, _s = self._rect()
        x0, y0, x1, y1 = self.crop
        px, py = pos.x(), pos.y()
        gx0, gx1 = r.left() + x0 * r.width(), r.left() + x1 * r.width()
        gy0, gy1 = r.top() + y0 * r.height(), r.top() + y1 * r.height()
        tol = 16
        h = ""
        if abs(py - gy0) < tol:
            h += "t"
        elif abs(py - gy1) < tol:
            h += "b"
        if abs(px - gx0) < tol:
            h += "l"
        elif abs(px - gx1) < tol:
            h += "r"
        if not h and gx0 < px < gx1 and gy0 < py < gy1 and (x1 - x0 < 0.999 or y1 - y0 < 0.999):
            nx, ny = (px - r.left()) / max(1.0, r.width()), (py - r.top()) / max(1.0, r.height())
            self._cgrab = (nx, ny, x0, y0, x1, y1)
            return "m"
        return h or None

    def mouseDoubleClickEvent(self, e):
        if self.pa is None or self.paint or self.tool or self.picker:
            return
        if self.texts and self._text_free():
            i, _part = self._text_hit(e.position())
            if i >= 0:
                self.textOpen.emit(i)
                return
        if self._zoom_t > 1.001:
            self.zoom_fit()
        else:
            self.zoom_actual(e.position())

    def mouseReleaseEvent(self, e):
        if getattr(self, "_tdrag", None):
            self._tdrag = None
            self._guides = []
            self.setCursor(Qt.ArrowCursor)
            self.textEdited.emit(True)
            self.update()
            return
        if self._panning is not None:
            self._panning = None
            self.setCursor(Qt.OpenHandCursor if self._space else Qt.ArrowCursor)
            self._zsettle.start()
            return
        if self._painting:
            self._painting = False
            self.paintEnd.emit()
            return
        self._drag = self._mdrag = False
        self._cdrag = None
        if self._draw:
            self._draw = False
            ok = self.mask() is not None and int((self.mask() > 0).sum()) > 60
            if not ok:
                self.shape = None
            self.shapeChanged.emit(ok)
        self.update()

    def wheelEvent(self, e):
        if self.tool == "brush" and not (e.modifiers() & Qt.ControlModifier):
            self.brush_r = int(min(80, max(3, self.brush_r + (2 if e.angleDelta().y() > 0 else -2))))
            self.update()
            return
        if self.pa is None:
            return
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.zoom_by(1.18 ** steps, e.position())

    def keyPressEvent(self, e):
        if self.crop is not None and e.key() in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter):
            (self.cropCancel if e.key() == Qt.Key_Escape else self.cropDone).emit()
            return
        ed = getattr(self, "edit_text", None)
        if ed is not None and e.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            step = 0.02 if e.modifiers() & Qt.ShiftModifier else 0.004
            if not e.isAutoRepeat():
                self.textEditStart.emit()
            ed.x += {Qt.Key_Left: -step, Qt.Key_Right: step}.get(e.key(), 0.0)
            ed.y += {Qt.Key_Up: -step, Qt.Key_Down: step}.get(e.key(), 0.0)
            self.textEdited.emit(True)
            self.update()
            return
        if e.key() == Qt.Key_Space and not e.isAutoRepeat() and self._zoom_t > 1.001:
            self._space = True
            self.setCursor(Qt.OpenHandCursor)
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat() and self._space:
            self._space = False
            self.setCursor(Qt.ArrowCursor)
            return
        super().keyReleaseEvent(e)

    def leaveEvent(self, e):
        self._mouse = None
        self.update()

    def _set_split(self, x):
        r, _ = self._rect()
        self.split = min(1.0, max(0.0, (x - r.left()) / r.width()))
        self.update()

    # ----------------------------------------------------------------- paint
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.VIEW or T.BG))
        self._dots(p)
        if self.pa is None:
            self._empty(p)
            return
        r, s = self._rect()
        amb = getattr(self, "_amb", None)
        if amb is not None and self.zoom <= 1.001 and not self.tool:
            # the picture lights the room around it: its own colours, blown up soft behind the frame
            p.save()
            p.setOpacity(0.42)
            gx, gy = r.width() * 6 / 24, r.height() * 5 / 14            # the margin the soft edge lives in
            p.drawImage(r.adjusted(-gx, -gy, gx, gy), amb)
            p.restore()
            p.setPen(Qt.NoPen)
            for k in range(6):                        # a soft shadow under the frame
                c = QColor(0, 0, 0, 22)
                p.setBrush(c)
                p.drawRoundedRect(r.adjusted(-k * 2, -k * 1.5 + 4, k * 2, k * 2.5 + 4), 4 + k, 4 + k)
        p.save()
        p.setClipRect(self._area().adjusted(-18, -18, 18, 18))
        p.drawPixmap(r, self.pb, QRectF(self.pb.rect()))
        if self._orig_k > 0.0 and not self.tool:
            p.save()
            p.setOpacity(self._orig_k)
            p.drawPixmap(r, self.pa, QRectF(self.pa.rect()))
            p.restore()
        sx = r.right()
        left = QRectF(r)
        if self.texts:
            from .titles import draw_text_item
            ed = getattr(self, "edit_text", None)
            for it in self.texts:
                tt = self.t
                if it is ed and it.start - 0.05 <= tt < it.start + it.dur:
                    tt = max(tt, it.start + min(0.6, it.dur * 0.5))     # while editing, show it fully in
                draw_text_item(p, it, r, tt)
            self._paint_text_selection(p)
        if self.sub and not self.tool:
            for poly, reg in ((self.sub[0], left), (self.sub[1], QRectF(sx, r.top(), r.right() - sx, r.height()))):
                p.save()
                p.setClipRect(reg)
                pg = QPolygonF([QPointF(r.left() + x * s, r.top() + y * s) for x, y in poly])
                p.setPen(QPen(QColor(T.GREEN), 1.6))
                c = QColor(T.GREEN)
                c.setAlpha(34)
                p.setBrush(c)
                p.drawPolygon(pg)
                p.restore()
        if not self.tool:
            if self._orig_k > 0.5:
                self._tag(p, r.left() + 10, r.top() + 10, "ORIGINAL", w=86)
        else:
            self._tag(p, r.left() + 10, r.top() + 10, "SELECT SUBJECT", green=True, w=150)
            self._shape(p, r, s)
        if self._mask_k > 0.01 and self._mask_img is not None and self._orig_k < 0.5:
            p.save()
            p.setOpacity(self._mask_k)
            p.drawImage(r, self._mask_img, QRectF(self._mask_img.rect()))
            p.restore()
        self._cmask(p, r)
        self._crop_overlay(p, r)
        self._photo_overlays(p, r)
        p.restore()
        self._zoom_badge(p)
        self._busy_badge(p)

    def _photo_overlays(self, p, r):
        """Outlines for photo tools: local masks, control points, and the paint cursor."""
        if self.overlays:
            p.save()
            for ov in self.overlays:
                sel = ov[-1]
                col = QColor(T.GREEN if sel else T.TEXT)
                col.setAlpha(255 if sel else 150)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(col, 1.8 if sel else 1.2, Qt.DashLine if ov[0] != "dot" else Qt.SolidLine))
                if ov[0] == "ellipse":
                    _k, cx, cy, rx, ry, ang, _s = ov
                    p.save()
                    p.translate(r.left() + cx * r.width(), r.top() + cy * r.height())
                    p.rotate(ang)
                    p.drawEllipse(QRectF(-rx * r.width(), -ry * r.height(), 2 * rx * r.width(), 2 * ry * r.height()))
                    p.restore()
                elif ov[0] == "line":
                    _k, x0, y0, x1, y1, _s = ov
                    a = QPointF(r.left() + x0 * r.width(), r.top() + y0 * r.height())
                    b = QPointF(r.left() + x1 * r.width(), r.top() + y1 * r.height())
                    p.drawLine(a, b)
                    p.setPen(QPen(col, 1.0))
                    d = b - a
                    n = QPointF(-d.y(), d.x())
                    L = max(1.0, (n.x() ** 2 + n.y() ** 2) ** 0.5)
                    n = QPointF(n.x() / L * 40, n.y() / L * 40)
                    p.drawLine(a - n, a + n)
                    p.drawLine(b - n, b + n)
                elif ov[0] == "click":
                    _k, x, y, pos, _s = ov
                    c = QPointF(r.left() + x * r.width(), r.top() + y * r.height())
                    p.setPen(QPen(QColor(0, 0, 0, 160), 4))
                    p.setBrush(QColor(T.GREEN if pos else "#ff5c5c"))
                    p.drawEllipse(c, 7, 7)
                    p.setPen(QPen(QColor("#08090a"), 2))
                    p.drawLine(QPointF(c.x() - 3.5, c.y()), QPointF(c.x() + 3.5, c.y()))
                    if pos:
                        p.drawLine(QPointF(c.x(), c.y() - 3.5), QPointF(c.x(), c.y() + 3.5))
                elif ov[0] == "dot":
                    _k, x, y, _s = ov
                    c = QPointF(r.left() + x * r.width(), r.top() + y * r.height())
                    p.setBrush(col)
                    p.drawEllipse(c, 6, 6)
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(col, 1.0))
                    p.drawEllipse(c, 11, 11)
            p.restore()
        if self.heal_trail:                              # the stroke you just painted, softly, while it heals
            p.save()
            c = QColor(T.GREEN)
            c.setAlpha(90)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            short = min(r.width(), r.height())
            from PySide6.QtGui import QPainterPath
            path = QPainterPath()
            path.setFillRule(Qt.WindingFill)             # one even tint where dabs overlap
            for x, y, rr in self.heal_trail:
                path.addEllipse(QPointF(r.left() + x * r.width(), r.top() + y * r.height()), rr * short, rr * short)
            p.drawPath(path)
            p.restore()
        if self.paint in ("heal", "brush") and self._mouse is not None and r.contains(self._mouse):
            rad = self.paint_r * min(r.width(), r.height())
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T.GREEN if self.paint == "brush" else T.TEXT), 1.4))
            p.drawEllipse(self._mouse, rad, rad)
            p.setPen(QPen(QColor(T.TEXT), 1))
            p.drawPoint(self._mouse)
        if self.paint and not self.tool:
            label = {"heal": "PAINT OVER THE SPOT", "brush": "PAINT THE MASK", "point": "CLICK TO ADD A POINT",
                     "eye": "CLICK EACH RED EYE", "place": "CLICK TO PLACE", "select": "CLICK THE OBJECT",
                     "remove": "CLICK WHAT SHOULD GO"}.get(self.paint, "")
            if label:
                self._tag(p, r.left() + 10, r.top() + 10, label, green=True, w=12 + 8 * len(label))

    def _crop_overlay(self, p, r):
        """Darken outside the crop and draw a rule-of-thirds grid inside it."""
        if self.crop is None:
            return
        x0, y0, x1, y1 = self.crop
        a = QRectF(r.left() + x0 * r.width(), r.top() + y0 * r.height(),
                   (x1 - x0) * r.width(), (y1 - y0) * r.height())
        p.save()
        shade = QColor(0, 0, 0, 150)
        p.setPen(Qt.NoPen)
        p.setBrush(shade)
        p.drawRect(QRectF(r.left(), r.top(), r.width(), a.top() - r.top()))
        p.drawRect(QRectF(r.left(), a.bottom(), r.width(), r.bottom() - a.bottom()))
        p.drawRect(QRectF(r.left(), a.top(), a.left() - r.left(), a.height()))
        p.drawRect(QRectF(a.right(), a.top(), r.right() - a.right(), a.height()))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 120), 1))
        for k in (1, 2):
            p.drawLine(QPointF(a.left() + a.width() * k / 3, a.top()), QPointF(a.left() + a.width() * k / 3, a.bottom()))
            p.drawLine(QPointF(a.left(), a.top() + a.height() * k / 3), QPointF(a.right(), a.top() + a.height() * k / 3))
        p.setPen(QPen(QColor(T.GREEN), 2))
        p.drawRect(a)
        for cx, cy in ((a.left(), a.top()), (a.right(), a.top()), (a.left(), a.bottom()), (a.right(), a.bottom())):
            p.setBrush(QColor(T.GREEN))
            p.setPen(Qt.NoPen)
            p.drawRect(QRectF(cx - 5, cy - 5, 10, 10))
        p.restore()

    def _cmask(self, p, r):
        """Dashed outline + centre handle for the colour mask."""
        mk = self.cmask
        if mk is None or not getattr(mk, "on", False):
            return
        p.save()
        col = QColor(T.GREEN)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, 1.5, Qt.DashLine))
        cx, cy = r.left() + mk.cx * r.width(), r.top() + mk.cy * r.height()
        rx, ry = mk.rx * r.width(), mk.ry * r.height()
        if mk.shape == "rect":
            p.drawRect(QRectF(cx - rx, cy - ry, rx * 2, ry * 2))
        elif mk.shape == "poly" and len(mk.poly) >= 3:
            p.drawPolygon(QPolygonF([QPointF(r.left() + x * r.width(), r.top() + y * r.height()) for x, y in mk.poly]))
        else:
            p.drawEllipse(QRectF(cx - rx, cy - ry, rx * 2, ry * 2))
        p.setPen(QPen(col, 1.2))
        p.drawLine(QPointF(cx - 7, cy), QPointF(cx + 7, cy))
        p.drawLine(QPointF(cx, cy - 7), QPointF(cx, cy + 7))
        p.restore()

    def _shape(self, p, r, s):
        if self.shape is None:
            return
        c = QColor(T.GREEN)
        p.setPen(QPen(c, 1.6, Qt.DashLine))
        fill = QColor(T.GREEN)
        fill.setAlpha(40)
        p.setBrush(fill)
        m = lambda q: QPointF(r.left() + q.x() * s, r.top() + q.y() * s)
        k = self.shape[0]
        if k in ("box", "ellipse"):
            rr = QRectF(m(self.shape[1]), m(self.shape[2])).normalized()
            (p.drawRect if k == "box" else p.drawEllipse)(rr)
        elif k == "lasso":
            p.drawPolygon(QPolygonF([m(q) for q in self.shape[1]]))
        else:
            p.setBrush(Qt.NoBrush)
            col = QColor(T.GREEN)
            col.setAlpha(110)
            for st in self.shape[1]:
                p.setPen(QPen(col, self.shape[2] * 2 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPolyline(QPolygonF([m(q) for q in st])) if len(st) > 1 else p.drawPoint(m(st[0]))
        if self.tool == "brush" and self._mouse is not None:
            p.setPen(QPen(QColor(T.TEXT), 1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(self._mouse, self.brush_r * s, self.brush_r * s)

    def _zoom_badge(self, p):
        """Bottom-right: the zoom level, shown while zoomed (and briefly after any zoom)."""
        import time
        if self.zoom <= 1.001 and time.monotonic() > self._zoom_hud:
            return
        from . import i18n
        txt = i18n.t("FIT") if self.zoom <= 1.001 else f"{self.zoom_percent()}%"
        w = 70
        x, y = self.width() - w - 14, self.height() - 34
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRoundedRect(QRectF(x, y, w, 22), 11, 11)
        p.setPen(QColor(T.GREEN if self.zoom > 1.001 else "#ffffff"))
        p.setFont(T.mono(10, True, 1))
        p.drawText(QRectF(x, y, w, 22), Qt.AlignCenter, txt)
        p.restore()

    def _busy_badge(self, p):
        if not self._busy:
            return
        p.save()
        p.setFont(T.mono(10, True, 1.5))
        tw = p.fontMetrics().horizontalAdvance(self._busy) + 54
        x, y = (self.width() - tw) / 2, 22
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 200))
        p.drawRoundedRect(QRectF(x, y, tw, 30), 15, 15)
        p.setPen(QPen(QColor(T.GREEN), 2.4, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(x + 12, y + 8, 14, 14), int(-self._spin * 16), 100 * 16)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(x + 34, y, tw - 40, 30), Qt.AlignVCenter | Qt.AlignLeft, self._busy)
        p.restore()

    def _tag(self, p, x, y, text, green=False, w=64):
        from . import i18n
        text = i18n.t(text)
        w = max(w, p.fontMetrics().horizontalAdvance(text) + 24) if text else w
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRoundedRect(QRectF(x, y, w, 22), 6, 6)
        p.setPen(QColor(T.GREEN if green else "#ffffff"))      # always on the dark badge, never the theme text
        p.setFont(T.mono(11, True, 0))
        p.drawText(QRectF(x, y, w, 22), Qt.AlignCenter, text)

    def _corners(self, p, r):
        p.setPen(QPen(QColor(T.TEXT), 1.5))
        a, o = 16, 8
        for x, y, dx, dy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                             (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
            x0, y0 = x - dx * o, y - dy * o
            p.drawLine(QPointF(x0, y0), QPointF(x0 + dx * a, y0))
            p.drawLine(QPointF(x0, y0), QPointF(x0, y0 + dy * a))

    def _dots(self, p):
        """The Steady dot field behind the picture: a quiet grid that brightens toward the centre."""
        p.setPen(Qt.NoPen)
        base = QColor(T.PANEL2)
        cx, cy = self.width() / 2, self.height() / 2
        R = max(1.0, (cx * cx + cy * cy) ** 0.5)
        for x in range(12, self.width(), 18):
            for y in range(12, self.height(), 18):
                k = 1.0 - min(1.0, ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 / R)
                c = QColor(base)
                c.setAlphaF(0.35 + 0.65 * k)
                p.setBrush(c)
                p.drawEllipse(QPointF(x, y), 0.9, 0.9)

    def _empty(self, p):
        cx, cy = self.width() / 2, self.height() / 2
        cell = 7.0
        t = "DROP VIDEO"
        draw_dot_text(p, t, cx - width_cells(t) * cell / 2, cy - 7 * cell / 2 - 18, cell, T.TEXT, off=T.LINE)
        p.setPen(QColor(T.MUTED))
        p.setFont(T.mono(12, False, 1))
        p.drawText(QRectF(0, cy + 34, self.width(), 24), Qt.AlignCenter, "or click anywhere to browse")
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(10, False, 1))
        p.drawText(QRectF(0, cy + 62, self.width(), 20), Qt.AlignCenter, "MP4  MOV  MKV  AVI  WEBM")
        self._corners(p, QRectF(self.rect()).adjusted(40, 40, -40, -40))


class CompanionColumn(QWidget):
    """Live, synchronized 9:16 / 1:1 / 16:9 crops of the same edit."""
    LABEL = {"9:16": "9:16  TIKTOK / SHORTS", "1:1": "1:1  SQUARE FEED", "16:9": "16:9  WIDE"}

    def __init__(self):
        super().__init__()
        self.setFixedWidth(206)
        self.pm = {}

    def set_frames(self, comp):
        self.pm = {a: _pix(img) for a, img in comp.items()}
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if not self.pm:
            return
        order = [a for a in ("9:16", "1:1", "16:9") if a in self.pm]
        w = self.width() - 16
        hs = {a: w * self.pm[a].height() / self.pm[a].width() for a in order}
        total = sum(hs.values()) + 22 * len(order) + 8 * (len(order) - 1)
        k = min(1.0, (self.height() - 4) / total)
        y = 2
        for a in order:
            ww, hh = w * k, hs[a] * k
            x = (self.width() - ww) / 2
            p.setPen(QColor(T.MUTED))
            p.setFont(T.mono(9, True, 1.2))
            p.drawText(QRectF(x, y, ww, 18), Qt.AlignLeft | Qt.AlignVCenter, self.LABEL[a])
            r = QRectF(x, y + 20, ww, hh)
            p.drawPixmap(r, self.pm[a], QRectF(self.pm[a].rect()))
            p.setPen(QPen(QColor(T.GREEN), 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r)
            y += hh + 22 + 8
