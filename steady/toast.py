"""Toasts (1.0): short messages that rise from the bottom of the window, wait a moment and fade away.

    win.toast.say("Saved clip.mp4", kind="done", action=("Show in folder", fn))

kind: "info" (grey dot), "done" (green tick), "error" (red mark). One at a time; a new one replaces the old one.
With animations off they simply appear and disappear."""
from PySide6.QtCore import QEasingCurve, QPoint, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton, QWidget

from . import i18n
from . import theme as T


class _Mark(QWidget):
    def __init__(self):
        super().__init__()
        self.kind = "info"
        self.setFixedSize(22, 22)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = {"done": T.GREEN, "error": T.RED}.get(self.kind, T.MUTED)
        if self.kind == "info":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c))
            p.drawEllipse(QRectF(7, 7, 8, 8))
            return
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c))
        p.drawEllipse(QRectF(1, 1, 20, 20))
        pen = QPen(QColor(T.ON if self.kind == "done" else "#ffffff"), 2.2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        if self.kind == "done":
            path = QPainterPath()
            path.moveTo(6.5, 11.5)
            path.lineTo(9.6, 14.4)
            path.lineTo(15.5, 8)
            p.drawPath(path)
        else:
            p.drawLine(11, 6.5, 11, 12.5)
            p.drawPoint(11, 15.6)


class Toast(QWidget):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setAttribute(Qt.WA_StyledBackground, False)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 9, 10, 9)
        h.setSpacing(10)
        self.mark = _Mark()
        self.text = QLabel("")
        self.text.setStyleSheet(f"color: {T.TEXT}; font-size: 13px; background: transparent;")
        self.btn = QPushButton("")
        self.btn.setObjectName("ghost")
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setStyleSheet(f"QPushButton {{ color: {T.GREEN}; font-weight: 600; background: transparent; border: none; padding: 2px 6px; }}"
                               f"QPushButton:hover {{ color: {T.GREEN_HI}; }}")
        self.btn.clicked.connect(self._act)
        self.btn.hide()
        h.addWidget(self.mark)
        h.addWidget(self.text)
        h.addWidget(self.btn)
        self._fn = None
        self.fx = QGraphicsOpacityEffect(self)
        self.fx.setOpacity(0.0)
        self.setGraphicsEffect(self.fx)
        self.anim = QVariantAnimation(self)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self._anim_done)
        self.hold = QTimer(self, singleShot=True)
        self.hold.timeout.connect(self.dismiss)
        self._dir = 0
        self.hide()

    # ------------------------------------------------------------------ public
    def say(self, text, kind="info", action=None, ms=None):
        self.text.setText(i18n.t(text) if text else "")
        self.mark.kind = kind
        self.mark.update()
        self._fn = action[1] if action else None
        self.btn.setVisible(bool(action))
        if action:
            self.btn.setText(i18n.t(action[0]))
        self.adjustSize()
        self._place(0.0 if not self.isVisible() else 1.0)
        self.show()
        self.raise_()
        self.hold.start(ms or (6000 if action else (4200 if kind == "error" else 2600)))
        if self._dir != 1 and self.fx.opacity() < 1.0:
            self._run(1)
        else:
            self.fx.setOpacity(1.0)
            self._place(1.0)

    def dismiss(self):
        if self.isVisible():
            self._run(-1)

    # ------------------------------------------------------------------ internals
    def _act(self):
        fn, self._fn = self._fn, None
        self.hold.stop()
        self.dismiss()
        if fn:
            fn()

    def _run(self, d):
        self._dir = d
        self.anim.stop()
        if not T.motion():
            self._step(1.0 if d == 1 else 0.0)
            self._anim_done()
            return
        self.anim.setDuration(240 if d == 1 else 220)
        self.anim.setEasingCurve(QEasingCurve.OutBack if d == 1 else QEasingCurve.InCubic)
        self.anim.setStartValue(self.fx.opacity() if d == 1 else 1.0)
        self.anim.setEndValue(1.0 if d == 1 else 0.0)
        self.anim.start()

    def _step(self, v):
        v = float(v)
        self.fx.setOpacity(max(0.0, min(1.0, v)))
        self._place(v)

    def _anim_done(self):
        if self._dir == -1:
            self.hide()
            self.fx.setOpacity(0.0)
        self._dir = 0

    def _place(self, v):
        hw = self.host.width()
        x = (hw - self.width()) // 2
        y = self.host.height() - self.height() - 28 + int(round((1.0 - v) * 16))
        self.move(QPoint(x, y))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(T.LINE2), 1))
        p.setBrush(QColor(T.OVER))
        p.drawRoundedRect(r, 11, 11)
