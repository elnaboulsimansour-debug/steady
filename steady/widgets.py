"""Custom-painted controls (7.0): soft radii, quiet wells, green only for what is on."""
from PySide6.QtCore import QEvent, Qt, Signal, QPointF, QRectF, QSize, QPoint, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget, QApplication)

from . import theme as T
from .icons import paint_icon


class InfoPop(QFrame):
    def __init__(self, title, text, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setStyleSheet(f"QFrame#pop{{background:{T.OVER};border:1px solid {T.LINE2};border-radius:8px;}}")
        self.setObjectName("pop")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(6)
        from . import i18n
        title, text = i18n.t(title), i18n.t(text)
        a = QLabel(title)
        a.setFont(T.mono(12, True, 0))
        a.setStyleSheet(f"color:{T.TEXT};")
        b = QLabel(text)
        b.setWordWrap(True)
        b.setFixedWidth(270)
        b.setStyleSheet(f"color:{T.TEXT};")
        lay.addWidget(a)
        lay.addWidget(b)


class FitLabel(QLabel):
    """A one-line hint that gives way: when space is short (a small window, a long language) it ends in "..." instead
    of squeezing the buttons next to it. The full words stay in the tooltip."""

    def __init__(self, text=""):
        super().__init__()
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, s):
        from . import i18n
        self._full = i18n.t(s or "")
        self.setToolTip(self._full)
        self._fit()

    def text(self):
        return self._full

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + 4, super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._fit()

    def _fit(self):
        QLabel.setText(self, self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(0, self.width() - 2)))


class FitButton(QPushButton):
    """A button whose words are shortened with "..." when the panel is narrow (long German or Russian labels never
    push the inspector wider than the screen). The full words stay in the tooltip."""

    def __init__(self, text, tip=""):
        super().__init__()
        self._full, self._tip = "", tip
        self._compact = self._tight = self._styled = False
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setText(text)

    def setText(self, text):
        from . import i18n
        self._full = i18n.t(text or "")
        self.setToolTip(self._tip or self._full)
        self._fit()

    setFullText = setText

    def text(self):
        return self._full

    fullText = text

    def _text_w(self):
        import math
        from PySide6.QtGui import QFontMetricsF
        extra = 0 if self.icon().isNull() else self.iconSize().width() + 6
        return math.ceil(QFontMetricsF(self.font()).horizontalAdvance(self._full)) + 2 + extra

    def _icon_w(self):
        return 0 if self.icon().isNull() else self.iconSize().width() + 6

    def natural_width(self):
        return self._text_w() + 30

    def set_compact(self, on):
        """Narrow padding (5 px instead of 14): a crowded toolbar gives up padding before it gives up letters."""
        on = bool(on)
        if on != getattr(self, "_compact", False):
            self._compact = on
            self._style()
            self.updateGeometry()

    def sizeHint(self):
        h = super().sizeHint()
        pad = 14 if getattr(self, "_compact", False) else 30
        return QSize(self._text_w() + pad, h.height())

    def minimumSizeHint(self):
        return QSize(48, super().minimumSizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.FontChange, QEvent.StyleChange, QEvent.PolishRequest, QEvent.Polish):
            self._fit()                                   # the style sheet's font arrives after construction

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def _style(self):
        tight = getattr(self, "_compact", False) or getattr(self, "_tight", False)
        if tight != getattr(self, "_styled", False):
            self._styled = tight
            self.setStyleSheet("QPushButton { padding-left: 5px; padding-right: 5px; }" if tight else "")

    def _fit(self):
        text_w = self._text_w()
        self._tight = self.width() > 0 and text_w > self.width() - 30   # no room for the usual 14 px padding
        self._style()
        avail = max(12, self.width() - (12 if self._styled else 30))
        shown = self._full if text_w <= avail else self.fontMetrics().elidedText(self._full, Qt.ElideRight,
                                                                                   max(8, avail - self._icon_w()))
        QAbstractButton.setText(self, shown)


class ProgressButton(QPushButton):
    """The Export button doubles as the progress bar: while a job runs it fills with green from the left, and its
    words say what clicking does now ("Cancel  42%"). The fill glides between updates, a soft light runs across it
    while it works, and a finished job ends with one green flash."""

    def __init__(self, text=""):
        super().__init__(text)
        self._p = -1.0                 # target (-1 = idle)
        self._shown = 0.0              # what is drawn (eased toward the target)
        self._flash = 0.0
        from .motion import Spring
        self._sp = Spring(0.0, self._set_shown, k=120.0, c=22.0)
        from PySide6.QtCore import QVariantAnimation
        self._fa = QVariantAnimation(self)
        self._fa.setDuration(700)
        self._fa.setStartValue(1.0)
        self._fa.setEndValue(0.0)
        self._fa.valueChanged.connect(self._set_flash)
        self._sheen = QTimer(self)
        self._sheen.setInterval(33)
        self._sheen.timeout.connect(self.update)

    def _set_shown(self, v):
        self._shown = v
        self.update()

    def _set_flash(self, v):
        self._flash = float(v)
        self.update()

    def set_progress(self, v):
        was = self._p
        if v is None:
            self._p = -1.0
            self._sheen.stop()
            if was >= 0.97 and T.motion():           # it finished: one flash
                self._fa.stop()
                self._fa.start()
            self._sp.to(0.0, snap=True)
        else:
            v = max(0.0, min(1.0, float(v)))
            if was < 0:
                self._sp.to(0.0, snap=True)
                if T.motion():
                    self._sheen.start()
            self._p = v
            self._sp.to(v, snap=not T.motion())
        self.update()

    def paintEvent(self, e):
        if self._p >= 0:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SEL))
            p.drawRoundedRect(r, 6, 6)
            fill = QRectF(r.left(), r.top(), r.width() * max(0.0, min(1.0, self._shown)), r.height())
            p.save()
            p.setClipRect(fill)
            p.setBrush(QColor(T.GREEN_DIM))
            p.drawRoundedRect(r, 6, 6)
            if self._sheen.isActive():               # a soft light sweeps over the filled part
                import time as _t
                ph = (_t.perf_counter() * 0.9) % 1.0
                x = r.left() - 40 + ph * (r.width() + 80)
                from PySide6.QtGui import QLinearGradient
                g = QLinearGradient(x - 30, 0, x + 30, 0)
                g.setColorAt(0.0, QColor(255, 255, 255, 0))
                g.setColorAt(0.5, QColor(255, 255, 255, 46))
                g.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.setBrush(g)
                p.drawRoundedRect(r, 6, 6)
            p.restore()
            p.setPen(QPen(QColor(T.GREEN), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(T.TEXT))
            p.setFont(self.font())
            p.drawText(r, Qt.AlignCenter, self.text())
            return
        super().paintEvent(e)
        if self._flash > 0.01:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            c = QColor(255, 255, 255)
            c.setAlphaF(0.55 * self._flash)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)


class AdaptiveRow(QWidget):
    """A toolbar row for small screens and long languages: when its buttons no longer fit, the little help (i)
    buttons step aside first; only then do the button words shorten."""

    def __init__(self, spacing=8):
        super().__init__()
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(spacing)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._adapt()

    def showEvent(self, e):
        super().showEvent(e)
        self._adapt()

    def _adapt(self):
        infos, hints, fits, need = [], [], [], 0
        sp = self.lay.spacing()
        for i in range(self.lay.count()):
            w = self.lay.itemAt(i).widget()
            if w is None:
                continue
            if isinstance(w, FitLabel):
                hints.append(w)
            elif isinstance(w, InfoButton):
                infos.append(w)
            elif not w.isHidden():
                if isinstance(w, FitButton):
                    fits.append(w)
                need += (w.natural_width() if isinstance(w, FitButton) else w.sizeHint().width()) + sp
        compact = need > self.width()
        for b in fits:
            b.set_compact(compact)
        if compact:
            need -= 16 * len(fits)
        with_infos = need + len(infos) * (16 + sp)
        show = InfoButton.SHOW and with_infos <= self.width()
        for b in infos:
            if b.isVisibleTo(self) != show:
                b.setVisible(show)
        room = self.width() - (with_infos if show else need)
        for h in hints:                               # a hint only shows in space nobody else needs
            on = room >= 90
            if h.isVisibleTo(self) != on:
                h.setVisible(on)


def row_label(text, font, min_w=92, max_w=150):
    """The name in front of a slider: as wide as its words need (between min_w and max_w), "..." beyond that."""
    lab = FitLabel(text)
    lab.setFont(font)
    lab.setObjectName("muted")
    lab.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    lab.setMinimumWidth(min_w)
    lab.setMaximumWidth(max_w)
    lab._fit()
    return lab


class InfoButton(QAbstractButton):
    """The little (i) next to every control. Click for a plain-language explanation."""

    SHOW = True                                   # Settings -> Help buttons

    @classmethod
    def show_all(cls, root, show):
        cls.SHOW = bool(show)
        if root is not None:
            for b in root.findChildren(InfoButton):
                b.setVisible(cls.SHOW)

    def __init__(self, title, text):
        super().__init__()
        self.title, self.text_ = title, text
        if not InfoButton.SHOW:
            self.setVisible(False)
        QTimer.singleShot(0, self._lend_tip)

    def _lend_tip(self):
        """With the (i) buttons hidden (the 7.0 default) the explanation moves into the tooltip of the control it
        stood next to, so the help is one hover away instead of one more thing on screen."""
        try:
            par = self.parentWidget()
            lay = par.layout() if par is not None else None
        except RuntimeError:
            return
        if lay is None:
            return
        idx = lay.indexOf(self)
        host = None
        for j in list(range(idx - 1, -1, -1)) + list(range(idx + 1, lay.count())):
            it = lay.itemAt(j)
            w = it.widget() if it is not None else None
            if w is not None and not isinstance(w, InfoButton):
                host = w
                break
        if host is None:
            host = par
        from . import i18n
        import html
        tip = "<b>%s</b><br>%s" % (html.escape(i18n.t(self.title)), html.escape(i18n.t(self.text_)))
        old = host.toolTip()
        if not old or "<b>" not in old:
            host.setToolTip(tip if not old or old == getattr(host, "text", lambda: "")() else
                            "<b>%s</b><br>%s" % (html.escape(old), html.escape(i18n.t(self.text_))))
        self.setFixedSize(16, 16)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("What is this?")
        self.clicked.connect(self._pop)
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def _pop(self):
        pop = InfoPop(self.title, self.text_, self.window())
        pop.adjustSize()
        g = self.mapToGlobal(QPoint(0, self.height() + 6))
        scr = QApplication.screenAt(g) or QApplication.primaryScreen()
        r = scr.availableGeometry()
        x = min(max(r.left() + 8, g.x() - pop.width() + 16), r.right() - pop.width() - 8)
        y = g.y() if g.y() + pop.height() < r.bottom() else self.mapToGlobal(QPoint(0, 0)).y() - pop.height() - 6
        pop.move(x, y)
        pop.show()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(T.GREEN if self._hover else T.FAINT)
        if not self._hover:
            c.setAlphaF(0.55)
        p.setPen(QPen(c, 1.2))
        p.drawEllipse(QRectF(1.5, 1.5, 13, 13))
        p.setPen(QPen(c, 1.6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(8, 7.2), QPointF(8, 11.6))
        p.drawPoint(QPointF(8, 4.8))


class TickSlider(QWidget):
    """The 7.0 slider: a slim track, the filled part in Steady green (from zero when the range crosses zero), a soft
    white knob. Drag, scroll, arrow keys (Shift = x5); double-click puts it back to where it started; right-click
    (or just start typing) to enter an exact number.
    (The name is historical: it used to be a ruler with ticks.)"""
    valueChanged = Signal(int)

    def __init__(self, lo=0, hi=100, value=50, ticks=50, major=10, height=40):
        super().__init__()
        self.lo, self.hi, self._v, self.ticks, self.major = lo, hi, value, ticks, major
        self._default = value
        self.setFixedHeight(min(height, 26))
        self.setMinimumWidth(90)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self._drag = self._hover = False

    def value(self):
        return self._v

    def setRange(self, lo, hi):
        self.lo, self.hi = lo, max(lo + 1, hi)
        self._v = min(max(self._v, self.lo), self.hi)
        self.update()

    def setDefault(self, v):
        self._default = v

    def setValue(self, v, emit=True):
        v = int(min(max(v, self.lo), self.hi))
        if v != self._v:
            self._v = v
            self.update()
            if emit:
                self.valueChanged.emit(v)

    PAD = 9

    def _x(self, v):
        return self.PAD + (self.width() - 2 * self.PAD) * (v - self.lo) / (self.hi - self.lo)

    def _from_x(self, x):
        return self.lo + (x - self.PAD) / max(1, self.width() - 2 * self.PAD) * (self.hi - self.lo)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cy, hx = self.height() / 2, self._x(self._v)
        on = self.isEnabled()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.LINE2))
        p.drawRoundedRect(QRectF(self.PAD, cy - 2, self.width() - 2 * self.PAD, 4), 2, 2)
        zero = self._x(0) if self.lo < 0 < self.hi else self._x(self.lo)
        if self.lo < 0 < self.hi:                                    # a centre mark for two-sided controls
            p.setBrush(QColor(T.FAINT))
            p.drawRect(QRectF(zero - 0.75, cy - 5, 1.5, 10))
        p.setBrush(QColor(T.GREEN if on else T.FAINT))
        x0, x1 = sorted((zero, hx))
        p.drawRoundedRect(QRectF(x0, cy - 2, max(0.0, x1 - x0), 4), 2, 2)
        r = 7.5 if (self._hover or self._drag) else 6.5
        if self.hasFocus():
            halo = QColor(T.GREEN)
            halo.setAlpha(60)
            p.setBrush(halo)
            p.drawEllipse(QPointF(hx, cy), r + 4, r + 4)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawEllipse(QPointF(hx, cy + 1), r, r)
        p.setBrush(QColor(T.TEXT if on else T.MUTED))
        p.drawEllipse(QPointF(hx, cy), r, r)

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        self._drag = True
        self.setFocus()
        self.setValue(round(self._from_x(e.position().x())))

    def mouseDoubleClickEvent(self, e):
        self.setValue(self._default)

    def mouseMoveEvent(self, e):
        if self._drag:
            self.setValue(round(self._from_x(e.position().x())))

    def mouseReleaseEvent(self, e):
        self._drag = False
        self.update()

    def wheelEvent(self, e):
        step = 1 if abs(self.hi - self.lo) <= 200 else max(1, (self.hi - self.lo) // 100)
        self.setValue(self._v + (step if e.angleDelta().y() > 0 else -step))

    def keyPressEvent(self, e):
        k = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Down: -1, Qt.Key_Up: 1}.get(e.key())
        if k:
            self.setValue(self._v + k * (5 if e.modifiers() & Qt.ShiftModifier else 1))
        elif e.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            self.setValue(self._default)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) or (e.text() and (e.text().isdigit() or e.text() == "-")):
            self.type_value(e.text() if e.text() and (e.text().isdigit() or e.text() == "-") else None)
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        self.type_value()

    def type_value(self, first=None):
        """Type an exact number: right-click the slider (or focus it and start typing). Enter keeps it, Esc cancels."""
        from PySide6.QtWidgets import QLineEdit
        ed = QLineEdit(self)
        ed.setAlignment(Qt.AlignCenter)
        ed.setText(first if first is not None else str(self._v))
        ed.setGeometry(max(0, int(self._x(self._v)) - 32), 0, 64, self.height())
        ed.setStyleSheet(f"QLineEdit {{ padding: 0 4px; border: 1px solid {T.GREEN}; border-radius: 5px; "
                         f"background: {T.PANEL2}; }}")
        done = {"x": False}

        def commit():
            if done["x"]:
                return
            done["x"] = True
            try:
                self.setValue(int(round(float(ed.text().replace(",", ".").strip("% ")))))
            except ValueError:
                pass
            ed.deleteLater()
            self.setFocus()

        def cancel():
            done["x"] = True
            ed.deleteLater()
            self.setFocus()
        ed.returnPressed.connect(commit)
        ed.editingFinished.connect(commit)
        orig = ed.keyPressEvent

        def kp(ev):
            if ev.key() == Qt.Key_Escape:
                cancel()
            else:
                orig(ev)
        ed.keyPressEvent = kp
        ed.show()
        ed.setFocus()
        if first is None:
            ed.selectAll()


def fade_in(w, ms=180, rise=6):
    """Fade a freshly shown widget in (opacity 0 -> 1, cubic ease-out). No-op when motion is off."""
    if w is None or not T.motion():
        return
    from PySide6.QtCore import QEasingCurve, QPropertyAnimation
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    eff = QGraphicsOpacityEffect(w)
    eff.setOpacity(0.0)
    w.setGraphicsEffect(eff)
    an = QPropertyAnimation(eff, b"opacity", w)
    an.setDuration(ms)
    an.setStartValue(0.0)
    an.setEndValue(1.0)
    an.setEasingCurve(QEasingCurve.OutCubic)
    an.finished.connect(lambda: w.setGraphicsEffect(None))     # effects cost paint time; drop it when done
    an.start(QPropertyAnimation.DeleteWhenStopped)


class Ticker(QWidget):
    """A one-line status that slides: the old message rises and fades, the new one rises in under it.
    QLabel-compatible where the app uses it (setText / text / setFont / setObjectName)."""

    def __init__(self, text=""):
        super().__init__()
        self._t, self._old, self._k = text, "", 1.0
        self.setFixedHeight(22)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())
        self._tm = QTimer(self)
        self._tm.setInterval(16)
        self._tm.timeout.connect(self._step)

    def text(self):
        return self._t

    def setText(self, t):
        from . import i18n
        t = i18n.t(t or "")
        if t == self._t:
            return
        self._old, self._t = self._t, t
        if T.motion() and self.isVisible() and self._old:
            self._k = 0.0
            self._tm.start()
        else:
            self._k = 1.0
        self.update()

    def _step(self):
        self._k = min(1.0, self._k + 16 / 240)
        if self._k >= 1.0:
            self._tm.stop()
        self.update()

    def sizeHint(self):
        return QSize(260, 22)

    def minimumSizeHint(self):
        return QSize(40, 22)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setFont(self.font())
        e_ = 1 - (1 - self._k) ** 3
        h = self.height()
        col = QColor(T.MUTED)
        r = QRectF(self.rect())
        el = lambda s: p.fontMetrics().elidedText(s, Qt.ElideRight, int(r.width()))
        if self._k < 1.0 and self._old:
            c = QColor(col)
            c.setAlphaF(1 - e_)
            p.setPen(c)
            p.drawText(r.translated(0, -h * 0.6 * e_), Qt.AlignVCenter | Qt.AlignLeft, el(self._old))
        c = QColor(T.TEXT if self._k < 1.0 else col)        # a new message flashes bright, then settles
        if self._k < 1.0:
            mix = e_
            a, b = QColor(T.TEXT), QColor(col)
            c = QColor(int(a.red() + (b.red() - a.red()) * mix), int(a.green() + (b.green() - a.green()) * mix),
                       int(a.blue() + (b.blue() - a.blue()) * mix))
            c.setAlphaF(min(1.0, 0.25 + e_))
        p.setPen(c)
        p.drawText(r.translated(0, h * 0.6 * (1 - e_)), Qt.AlignVCenter | Qt.AlignLeft, el(self._t))


class Segmented(QWidget):
    """Segmented control. The selection is a pill that glides to the picked cell (160 ms, ease-out).

    rows      - wrap the cells onto several rows (the Develop tabs use 2 x 4 so nothing is truncated)
    swatches  - optional colours: a dot of that colour is drawn before each label (the HSL bands)"""
    changed = Signal(int)

    def __init__(self, labels, index=0, rows=1, swatches=None):
        super().__init__()
        self.labels, self._i, self._h, self._off = labels, index, -1, set()
        self.rows = max(1, rows)
        self.swatches = swatches
        self.setFixedHeight(32 * self.rows)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self._pill = None                    # current animated rect (None = snap to the selected cell)
        self._from = None
        self._k = 1.0
        self._anim = QTimer(self)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._step)

    def _cols(self):
        return -(-len(self.labels) // self.rows)

    def index(self):
        return self._i

    def setIndex(self, i, emit=False):
        if i != self._i:
            self._glide(i)
        self._i = i
        self.update()
        if emit:
            self.changed.emit(i)

    def setItemEnabled(self, i, on):
        (self._off.discard if on else self._off.add)(i)
        self.update()

    def _cell(self, i):
        c = self._cols()
        w = self.width() / c
        h = self.height() / self.rows
        return QRectF((i % c) * w, (i // c) * h, w, h - 1)

    def _hit(self, pos):
        c = self._cols()
        col = min(c - 1, max(0, int(pos.x() / (self.width() / c))))
        row = min(self.rows - 1, max(0, int(pos.y() / (self.height() / self.rows))))
        i = row * c + col
        return i if i < len(self.labels) else -1

    # ---- glide
    def _glide(self, to):
        if not self.isVisible() or self._i < 0 or not T.motion():
            self._pill = None
            return
        self._from = self._pill if self._pill is not None else self._cell(self._i)
        self._to_i = to
        self._k = 0.0
        self._anim.start()

    def _step(self):
        self._k = min(1.0, self._k + 16 / 160)
        e = 1 - (1 - self._k) ** 3
        a, b = self._from, self._cell(self._to_i)
        self._pill = QRectF(a.x() + (b.x() - a.x()) * e, a.y() + (b.y() - a.y()) * e,
                            a.width() + (b.width() - a.width()) * e, a.height() + (b.height() - a.height()) * e)
        if self._k >= 1.0:
            self._anim.stop()
            self._pill = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # a quiet well; the picked cell is a raised pill that glides
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.PANEL2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0, 0, 0, -1), 7, 7)
        if 0 <= self._h < len(self.labels) and self._h != self._i and self._h not in self._off:
            p.setBrush(QColor(T.HOV))
            p.drawRoundedRect(self._cell(self._h).adjusted(2, 2, -2, -2), 5, 5)
        pill = self._pill if self._pill is not None else (self._cell(self._i) if 0 <= self._i < len(self.labels) else None)
        if pill is not None:
            p.setBrush(QColor(0, 0, 0, 70))
            p.drawRoundedRect(pill.adjusted(2, 3, -2, -1), 5, 5)
            p.setBrush(QColor("#3a3b42" if T.NAME == "dark" else T.LINE2))
            p.drawRoundedRect(pill.adjusted(2, 2, -2, -2), 5, 5)
        for i, t in enumerate(self.labels):
            r, off = self._cell(i), i in self._off
            sel = i == self._i
            p.setPen(QColor(T.FAINT if off else (T.TEXT if sel or self._h == i else T.MUTED)))
            p.setFont(T.mono(12 if self.height() / self.rows >= 30 else 11, sel, 0))
            if not getattr(self, "raw", False):        # raw = the labels arrive already translated
                from . import i18n
                t = i18n.t(t)
            if self.swatches:
                fm = p.fontMetrics()
                tw = fm.horizontalAdvance(t) if t else 0
                dot = 9
                gap = 6 if t else 0
                x0 = r.center().x() - (dot + gap + tw) / 2
                p.save()
                p.setPen(QPen(QColor(T.LINE2), 1))
                p.setBrush(QColor(self.swatches[i]))
                p.drawEllipse(QRectF(x0, r.center().y() - dot / 2, dot, dot))
                p.restore()
                if t:
                    p.drawText(QRectF(x0 + dot + gap, r.top(), tw + 2, r.height()), Qt.AlignVCenter | Qt.AlignLeft, t)
            else:
                room = r.width() - 8
                if p.fontMetrics().horizontalAdvance(t) > room:      # long words (Russian, German): smaller, then "..."
                    for px in (10, 9):
                        p.setFont(T.mono(px, sel, 0))
                        if p.fontMetrics().horizontalAdvance(t) <= room:
                            break
                    t = p.fontMetrics().elidedText(t, Qt.ElideRight, int(room))
                p.drawText(r, Qt.AlignCenter, t)

    def mouseMoveEvent(self, e):
        h = self._hit(e.position())
        if h != self._h:
            self._h = h
            self.update()

    def leaveEvent(self, e):
        self._h = -1
        self.update()

    def mousePressEvent(self, e):
        i = self._hit(e.position())
        if i >= 0 and i not in self._off and i != self._i:
            self._glide(i)
            self._i = i
            self.update()
            self.changed.emit(i)


class Toggle(QAbstractButton):
    """On/off switch. The knob slides on a spring and the track blends grey -> green as it goes."""

    def __init__(self, on=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setFixedSize(34, 20)
        self.setCursor(Qt.PointingHandCursor)
        from .motion import Spring
        self._x = 1.0 if on else 0.0
        self._sp = Spring(self._x, self._set, k=420.0, c=30.0)
        self.toggled.connect(lambda v: self._sp.to(1.0 if v else 0.0, snap=not (self.isVisible() and T.motion())))

    def _set(self, v):
        self._x = v
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = max(0.0, min(1.0, self._x))
        a, b = QColor(T.LINE2), QColor(T.GREEN)
        track = QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k),
                       int(a.blue() + (b.blue() - a.blue()) * k)) if self.isEnabled() else QColor(T.LINE)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 1, 34, 18), 9, 9)
        if self.isDown():                                    # pressed: the knob stretches a little toward travel
            w = 8.5
        else:
            w = 6.5
        x = 9 + 16 * self._x
        p.setBrush(QColor(0, 0, 0, 60))
        p.drawRoundedRect(QRectF(x - w, 10 - 6.5 + 1, 2 * w, 13), 6.5, 6.5)
        p.setBrush(QColor("#ffffff" if k > 0.5 else T.TEXT))
        p.drawRoundedRect(QRectF(x - w, 10 - 6.5, 2 * w, 13), 6.5, 6.5)


class Tile(QAbstractButton):
    """Icon + label tile (footage presets, selection tools)."""

    def __init__(self, icon_name, label, size=(104, 76)):
        super().__init__()
        self.icon_name, self.label = icon_name, label
        self.setCheckable(True)
        self.setFixedSize(*size)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = False
        from .motion import Spring
        self._hv = 0.0                                       # hover amount 0..1, eased
        self._hsp = Spring(0.0, self._set_hv, k=380.0, c=34.0)
        self._pop = 0.0                                      # a small bump when it becomes the picked one
        self._psp = Spring(0.0, self._set_pop, k=520.0, c=16.0)
        self.toggled.connect(self._picked)

    def _set_hv(self, v):
        self._hv = v
        self.update()

    def _set_pop(self, v):
        self._pop = v
        self.update()

    def _picked(self, on):
        if on and self.isVisible() and T.motion():
            self._pop = 1.0
            self._psp.x, self._psp.v = 1.0, 0.0
            self._psp.to(0.0)

    def enterEvent(self, e):
        self._hover = True
        self._hsp.to(1.0, snap=not T.motion())

    def leaveEvent(self, e):
        self._hover = False
        self._hsp.to(0.0, snap=not T.motion())

    @staticmethod
    def _mix(a, b, k):
        a, b = QColor(a), QColor(b)
        k = max(0.0, min(1.0, k))
        return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k),
                      int(a.blue() + (b.blue() - a.blue()) * k))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        hv = self._hv
        p.setPen(QPen(QColor(T.GREEN) if on else self._mix(T.LINE, T.LINE2, hv), 1.2 if on else 1))
        p.setBrush(QColor(T.SEL) if on else self._mix(T.PANEL2, T.HOV, hv))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)
        lift = -2.0 * hv - 3.0 * self._pop
        ic = QRectF(0, 10 + lift, self.width(), self.height() - 36)
        paint_icon(p, self.icon_name, ic, T.GREEN if on else T.TEXT, 1.6)
        from . import i18n
        p.setPen(QColor(T.GREEN if on else T.MUTED))
        p.setFont(T.mono(11, on, 0))
        p.drawText(QRectF(4, self.height() - 24, self.width() - 8, 18), Qt.AlignCenter,
                   p.fontMetrics().elidedText(i18n.t(self.label), Qt.ElideRight, self.width() - 8))


class Tabs(QWidget):
    changed = Signal(int)

    def __init__(self, labels):
        super().__init__()
        self.labels, self._i = labels, 0
        self.setFixedHeight(40)
        self.setCursor(Qt.PointingHandCursor)
        from .motion import Spring
        self._u = 0.0                                        # underline position in cells, glides
        self._usp = Spring(0.0, self._set_u, k=300.0, c=28.0)

    def _set_u(self, v):
        self._u = v
        self.update()

    def setIndex(self, i):
        self._i = i
        self._usp.to(i, snap=not (self.isVisible() and T.motion()))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        from . import i18n
        w = self.width() / len(self.labels)
        p.setPen(QColor(T.LINE))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        for i, t in enumerate(self.labels):
            on = i == self._i
            p.setPen(QColor(T.TEXT if on else T.MUTED))
            p.setFont(T.mono(12, on, 0))
            p.drawText(QRectF(i * w, 0, w, self.height() - 2), Qt.AlignCenter, i18n.t(t))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.GREEN))
        p.drawRoundedRect(QRectF(self._u * w + 14, self.height() - 2.5, w - 28, 2.5), 1.2, 1.2)

    def mousePressEvent(self, e):
        i = min(len(self.labels) - 1, int(e.position().x() / (self.width() / len(self.labels))))
        if i != self._i:
            self.setIndex(i)
            self.changed.emit(i)


def section(title, info=None, right=None):
    """Header row: CAPS TITLE .......... (i)"""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    lb = QLabel(title)
    lb.setObjectName("cap")
    lb.setWordWrap(True)                      # a long caption (Portuguese, Russian) takes two lines, never more width
    lay.addWidget(lb, 1)
    if right is not None:
        lay.addWidget(right)
    if info:
        lay.addWidget(InfoButton(title, info))
    return w


def hairline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background:{T.LINE};")
    return f


class Led(QWidget):
    """Tiny status light: green ready, amber busy, grey idle. Soft pulse while busy."""
    COLOR = dict(ready="#3df07a", busy="#ffc24b", idle="#3a3a3a")

    def __init__(self):
        super().__init__()
        self.setFixedSize(16, 16)
        self.state = "idle"
        self._ph = 0.0
        self._t = QTimer(self, interval=60)
        self._t.timeout.connect(self._tick)

    def set_state(self, s):
        self.state = s
        if s == "busy" and not self._t.isActive():
            self._t.start()
        elif s != "busy":
            self._t.stop()
        self.update()

    def _tick(self):
        self._ph += 0.18
        self.update()

    def paintEvent(self, e):
        import math as _m
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.COLOR[self.state])
        if self.state == "busy":
            c.setAlphaF(0.55 + 0.45 * (0.5 + 0.5 * _m.sin(self._ph)))
        halo = QColor(c)
        halo.setAlpha(46)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(8, 8), 7, 7)
        p.setBrush(c)
        p.drawEllipse(QPointF(8, 8), 3.2, 3.2)


def crossfade(host, change, ms=220, slide=0):
    """Change what `host` shows without a hard cut: a picture of the old state sits on top and fades away while
    the new state is already live underneath. change() does the actual switch. Instant with motion off."""
    if host is None or not T.motion() or not host.isVisible() or host.width() < 4:
        change()
        return
    from PySide6.QtCore import QEasingCurve, QVariantAnimation
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    try:
        pm = host.grab()
    except Exception:                                   # noqa
        change()
        return
    old = getattr(host, "_xfade", None)
    if old is not None:
        try:
            old.deleteLater()
        except RuntimeError:
            pass
    change()
    lay = QLabel(host)
    lay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    lay.setPixmap(pm)
    lay.setGeometry(0, 0, host.width(), host.height())
    lay.show()
    lay.raise_()
    host._xfade = lay
    eff = QGraphicsOpacityEffect(lay)
    eff.setOpacity(1.0)
    lay.setGraphicsEffect(eff)
    an = QVariantAnimation(lay)
    an.setDuration(ms)
    an.setStartValue(1.0)
    an.setEndValue(0.0)
    an.setEasingCurve(QEasingCurve.InOutCubic)

    def step(v):
        try:
            eff.setOpacity(float(v))
            if slide:
                lay.move(int(round(-slide * (1.0 - float(v)))), 0)
        except RuntimeError:
            pass

    def done():
        try:
            if getattr(host, "_xfade", None) is lay:
                host._xfade = None
            lay.deleteLater()
        except RuntimeError:
            pass
    an.valueChanged.connect(step)
    an.finished.connect(done)
    an.start()


def pop_in(dlg, ms=180):
    """Dialogs fade in when they open instead of popping (window opacity; motion on)."""
    from PySide6.QtCore import QObject, QVariantAnimation

    class _F(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Show and T.motion():
                try:
                    obj.setWindowOpacity(0.0)
                    an = QVariantAnimation(obj)
                    an.setDuration(ms)
                    an.setStartValue(0.0)
                    an.setEndValue(1.0)
                    an.valueChanged.connect(lambda v: obj.setWindowOpacity(float(v)))
                    an.start(QVariantAnimation.DeleteWhenStopped)
                except RuntimeError:
                    pass
            return False
    f = _F(dlg)
    dlg.installEventFilter(f)
    dlg._popin = f


class DropHint(QWidget):
    """While files are dragged over a drop target: a green dashed frame and one line saying what a drop does.
    Fades in; never takes the mouse or the drop itself."""

    def __init__(self, host, text):
        super().__init__(host)
        self.text, self._k = text, 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()
        from .motion import Spring
        self._sp = Spring(0.0, self._set, k=420.0, c=34.0)

    def _set(self, v):
        self._k = v
        if v <= 0.01 and self._sp.t == 0.0:
            self.hide()
        self.update()

    def on(self):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self._sp.to(1.0, snap=not T.motion())

    def off(self):
        self._sp.to(0.0, snap=not T.motion())
        if not T.motion():
            self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = max(0.0, min(1.0, self._k))
        r = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        c = QColor(T.GREEN)
        c.setAlpha(int(28 * k))
        p.setBrush(c)
        pen = QPen(QColor(T.GREEN), 1.6, Qt.DashLine)
        col = QColor(T.GREEN)
        col.setAlphaF(k)
        pen.setColor(col)
        p.setPen(pen)
        p.drawRoundedRect(r, 10, 10)
        from . import i18n
        f = T.ui_font(14, True)
        p.setFont(f)
        t = i18n.t(self.text)
        fm = p.fontMetrics()
        pw, ph = fm.horizontalAdvance(t) + 28, 34
        pill = QRectF(r.center().x() - pw / 2, r.center().y() - ph / 2, pw, ph)
        bg = QColor(T.OVER)
        bg.setAlphaF(0.92 * k)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(pill, 17, 17)
        tc = QColor(T.GREEN_HI)
        tc.setAlphaF(k)
        p.setPen(tc)
        p.drawText(pill, Qt.AlignCenter, t)


class StepArrow(QWidget):
    """A small chevron between steps that points the way the steps are read (left in Arabic and Urdu)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(18, 32)

    def paintEvent(self, e):
        from . import i18n
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(T.FAINT), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        cx, cy, d = self.width() / 2, self.height() / 2, 3.5
        s = -1 if i18n.is_rtl() else 1
        p.drawPolyline([QPointF(cx - s * d / 1.4, cy - d), QPointF(cx + s * d / 1.4, cy), QPointF(cx - s * d / 1.4, cy + d)])
