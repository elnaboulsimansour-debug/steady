"""Studio panels: transcript (text <-> timeline), manifest editor (Project-as-Code), multiverse node graph + compare."""
import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF, Signal, QSize
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import i18n
from . import theme as T
from .widgets import InfoButton, TickSlider, hairline, section


# ======================================================================= transcript
class WordFlow(QWidget):
    """The transcript as a document. Click / drag / shift-click words, Delete removes them And the video under them."""
    deleteRequested = Signal(list)       # [(path, index), ...]
    seekRequested = Signal(float)        # project time

    def __init__(self):
        super().__init__()
        self.items, self.rects, self.sel, self.anchor, self.playing = [], [], set(), None, None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(120)
        self.setMouseTracking(True)

    def set_items(self, items):
        self.items, self.sel, self.anchor = items, set(), None
        self._layout()
        self.update()

    def set_playing(self, key):
        if key != self.playing:
            self.playing = key
            self.update()

    def _font(self, bold=False):
        return T.mono(13, bold, 0.3)

    def _layout(self):
        fm = QFontMetricsF(self._font())
        x, y, lh, W = 6.0, 6.0, 26.0, max(80, self.width() - 12)
        self.rects = []
        for it in self.items:
            if it is None:
                x, y = 6.0, y + lh + 10
                self.rects.append(None)
                continue
            w = fm.horizontalAdvance(it["text"]) + 10
            if x + w > W and x > 6:
                x, y = 6.0, y + lh
            self.rects.append(QRectF(x, y, w, lh - 3))
            x += w + 3
        self.setMinimumHeight(int(y + lh + 12))

    def resizeEvent(self, e):
        self._layout()

    def _hit(self, p):
        for i, r in enumerate(self.rects):
            if r is not None and r.contains(p):
                return i
        return None

    def mousePressEvent(self, e):
        self.setFocus()
        i = self._hit(e.position())
        if i is None:
            self.sel, self.anchor = set(), None
        elif e.modifiers() & Qt.ShiftModifier and self.anchor is not None:
            a, b = sorted((self.anchor, i))
            self.sel = {k for k in range(a, b + 1) if self.items[k] is not None}
        else:
            self.anchor, self.sel = i, {i}
            self.seekRequested.emit(self.items[i]["t"])
        self.update()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self.anchor is not None:
            i = self._hit(e.position())
            if i is not None:
                a, b = sorted((self.anchor, i))
                self.sel = {k for k in range(a, b + 1) if self.items[k] is not None}
                self.update()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel:
            self.deleteRequested.emit([self.items[i]["key"] for i in sorted(self.sel)])
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        if not self.items:
            p.setPen(QColor(T.MUTED))
            p.setFont(T.mono(11, False, 1))
            p.drawText(QRectF(10, 10, self.width() - 20, 90), Qt.AlignLeft | Qt.TextWordWrap,
                       "NO TRANSCRIPT YET.\nPress TRANSCRIBE (local Whisper) or FIND DEAD AIR. Then click words, press Delete - the matching video is ripple-deleted.")
            return
        for i, (it, r) in enumerate(zip(self.items, self.rects)):
            if it is None or r is None:
                continue
            on = i in self.sel
            if on:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GREEN))
                p.drawRoundedRect(r, 3, 3)
            elif it["key"] == self.playing:
                p.setPen(QPen(QColor(T.GREEN), 1.4))
                p.setBrush(QColor(61, 240, 122, 36))
                p.drawRoundedRect(r, 3, 3)
            kind = it["kind"]
            p.setFont(self._font(kind == "filler"))
            p.setPen(QColor(T.BG if on else (T.GREEN if kind == "filler" else T.FAINT if kind == "pause" else T.TEXT)))
            p.drawText(r, Qt.AlignCenter, it["text"])
            if kind == "filler" and not on:
                p.setPen(QPen(QColor(T.GREEN), 1, Qt.DotLine))
                p.drawLine(QPointF(r.left() + 4, r.bottom() - 2), QPointF(r.right() - 4, r.bottom() - 2))


class TranscriptPanel(QWidget):
    transcribe, deadair, purge, captions = Signal(), Signal(), Signal(), Signal()

    def __init__(self, info):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(6)
        for txt, sig, tip in (("Transcribe", self.transcribe, info["transcribe"]), ("Find dead air", self.deadair, info["deadair"]),
                              ("Purge fillers", self.purge, info["purge"]),
                              ("Make captions", self.captions, "Turn what is said into timed captions on the video.")):
            b = QPushButton(txt)
            b.setObjectName("chip")
            b.setToolTip(tip)
            b.setFixedHeight(30)
            b.clicked.connect(sig)
            row.addWidget(b)
        row.addWidget(InfoButton("Transcript", info["transcript"]))
        v.addLayout(row)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.status.setFont(T.mono(10, False, 0.5))
        v.addWidget(self.status)
        v.addWidget(hairline())
        self.flow = WordFlow()
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.flow)
        v.addWidget(sc, 1)


# ======================================================================== manifest
class ManifestPanel(QWidget):
    refresh, copy, apply, save, load = (Signal() for _ in range(5))

    def __init__(self, info):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        for txt, sig in (("REFRESH", self.refresh), ("COPY FOR AI", self.copy), ("APPLY", self.apply)):
            b = QPushButton(txt)
            b.setFixedHeight(28)
            if txt == "APPLY":
                b.setObjectName("primary")
            b.clicked.connect(sig)
            r1.addWidget(b)
        r1.addWidget(InfoButton("Project as code", info["manifest"]))
        v.addLayout(r1)
        r2 = QHBoxLayout()
        r2.setSpacing(6)
        for txt, sig in (("SAVE PROJECT", self.save), ("OPEN PROJECT", self.load)):
            b = QPushButton(txt)
            b.setFixedHeight(26)
            b.clicked.connect(sig)
            r2.addWidget(b)
        v.addLayout(r2)
        self.edit = QPlainTextEdit()
        self.edit.setFont(T.mono(11))
        self.edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.edit.setStyleSheet(f"QPlainTextEdit{{background:{T.PANEL2};border:1px solid {T.LINE2};color:{T.TEXT};selection-background-color:{T.GREEN};selection-color:{T.ON};}}")
        v.addWidget(self.edit, 1)
        self.stat = QLabel("")
        self.stat.setWordWrap(True)
        self.stat.setFont(T.mono(10, True, 0.5))
        v.addWidget(self.stat)

    def set_status(self, errs, warns):
        if errs:
            self.stat.setStyleSheet("color:#ff6b6b;")
            self.stat.setText("INVALID - nothing will change:\n" + "\n".join("  - " + e for e in errs[:4]) + (f"\n  ... {len(errs) - 4} more" if len(errs) > 4 else ""))
        else:
            self.stat.setStyleSheet(f"color:{T.GREEN};")
            self.stat.setText("VALID" + (f" - {len(warns)} warning(s): " + "; ".join(warns[:2]) if warns else " - ready to Apply"))


# ====================================================================== multiverse
class GraphCanvas(QWidget):
    picked = Signal(str)
    activated = Signal(str)

    def __init__(self):
        super().__init__()
        self.mv, self.sel, self.score = None, None, {}
        self.rects = {}
        self.setMinimumSize(360, 300)

    def set_mv(self, mv):
        self.mv = mv
        self.sel = mv.current
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        p.fillRect(self.rect(), QColor(T.BG))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.PANEL2))
        for x in range(12, self.width(), 24):
            for y in range(12, self.height(), 24):
                p.drawEllipse(QPointF(x, y), 1, 1)
        if not self.mv:
            return
        nodes = self.mv.layout()
        dx = max(nd.pos[0] for nd in nodes.values()) + 1
        dy = max(nd.pos[1] for nd in nodes.values()) + 1
        NW, NH = 168, 62
        colw, rowh = (self.width() - 40 - NW) / max(1, dx - 1 if dx > 1 else 1), min(96, (self.height() - 40 - NH) / max(1, dy - 1 if dy > 1 else 1))
        self.rects = {}
        for nid, nd in nodes.items():
            x = 20 + nd.pos[0] * (colw if dx > 1 else 0)
            y = 20 + nd.pos[1] * (rowh if dy > 1 else 0) + (self.height() - 40 - NH - (dy - 1) * (rowh if dy > 1 else 0)) / 2
            self.rects[nid] = QRectF(x, y, NW, NH)
        for nid, nd in nodes.items():                                    # edges first
            if nd.parent:
                a, b = self.rects[nd.parent], self.rects[nid]
                path = QPainterPath(QPointF(a.right(), a.center().y()))
                path.cubicTo(a.right() + 40, a.center().y(), b.left() - 40, b.center().y(), b.left(), b.center().y())
                p.setPen(QPen(QColor(T.GREEN_DIM), 2))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
            for src in nd.merged_from:
                if src in self.rects:
                    a, b = self.rects[src], self.rects[nid]
                    p.setPen(QPen(QColor(T.TEXT), 1.2, Qt.DashLine))
                    p.drawLine(QPointF(a.center().x(), a.bottom()), QPointF(b.center().x(), b.top()))
        for nid, nd in nodes.items():
            r = self.rects[nid]
            cur, sel = nid == self.mv.current, nid == self.sel
            p.setPen(QPen(QColor(T.GREEN if cur else T.TEXT if sel else T.LINE2), 2 if (cur or sel) else 1))
            p.setBrush(QColor(T.SEL) if cur else QColor(T.PANEL))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(T.GREEN if cur else T.TEXT))
            p.setFont(T.mono(12, True, 1))
            p.drawText(QRectF(r.left() + 12, r.top() + 8, r.width() - 20, 18), Qt.AlignLeft | Qt.AlignVCenter, nd.name[:18])
            pr = nd.project
            p.setPen(QColor(T.MUTED))
            p.setFont(T.mono(10, False, 0.5))
            p.drawText(QRectF(r.left() + 12, r.top() + 28, r.width() - 20, 16), Qt.AlignLeft | Qt.AlignVCenter, f"{pr.length:.1f}S  {len(pr.clusters)} CLIPS")
            if nid in self.score:
                s = self.score[nid]
                col = QColor("#ff5a5a" if s < 0.3 else "#ffd23f" if s < 0.5 else T.GREEN)
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(r.left() + 12, r.bottom() - 12, (r.width() - 24) * min(1, s / 0.8), 4), 2, 2)
            if cur:
                p.setPen(QColor(T.GREEN))
                p.setFont(T.mono(9, True, 1.5))
                p.drawText(QRectF(r.right() - 66, r.top() + 8, 56, 14), Qt.AlignRight, "ACTIVE")

    def _at(self, pos):
        for nid, r in self.rects.items():
            if r.contains(pos):
                return nid

    def mousePressEvent(self, e):
        n = self._at(e.position())
        if n:
            self.sel = n
            self.picked.emit(n)
            self.update()

    def mouseDoubleClickEvent(self, e):
        n = self._at(e.position())
        if n:
            self.activated.emit(n)


class Viewport(QWidget):
    def __init__(self, label):
        super().__init__()
        self.label, self.img, self.note = label, None, ""
        self.setMinimumSize(300, 170)

    def set_frame(self, bgr, note=""):
        self.note = note
        if bgr is None:
            self.img = None
        else:
            h, w = bgr.shape[:2]
            self.img = QImage(np.ascontiguousarray(bgr).data, w, h, 3 * w, QImage.Format_BGR888).copy()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.BG))
        r = QRectF(self.rect()).adjusted(6, 22, -6, -6)
        if self.img is not None:
            s = min(r.width() / self.img.width(), r.height() / self.img.height())
            w, h = self.img.width() * s, self.img.height() * s
            p.drawImage(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self.img)
        else:
            p.setPen(QColor(T.MUTED))
            p.setFont(T.mono(10, False, 1))
            p.drawText(r, Qt.AlignCenter, self.note or "NO FRAME")
        p.setPen(QColor(T.GREEN))
        p.setFont(T.mono(10, True, 1.5))
        p.drawText(QRectF(8, 2, self.width() - 16, 18), Qt.AlignLeft | Qt.AlignVCenter, self.label)
        p.setPen(QPen(QColor(T.LINE2), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class MultiverseView(QWidget):
    """Branch graph + split-screen compare + range merge. Logic lives in the app; this is the view."""
    fork, switch, mergeRange, mergeAll, close = Signal(), Signal(str), Signal(float, float), Signal(), Signal()
    timeChanged = Signal(float)

    def __init__(self, info):
        super().__init__()
        self.setStyleSheet(f"MultiverseView{{background:{T.BG};}}")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(10)
        top = QHBoxLayout()
        t = QLabel("MULTIVERSE TIMELINE")
        t.setFont(T.mono(14, True, 3))
        top.addWidget(t)
        top.addWidget(InfoButton("Multiverse", info["multiverse"]))
        top.addStretch()
        self.btn_fork, self.btn_switch, self.btn_all, self.btn_close = (QPushButton(x) for x in ("FORK CURRENT", "SWITCH TO SELECTED", "MERGE ALL", "CLOSE"))
        self.btn_fork.clicked.connect(self.fork)
        self.btn_switch.clicked.connect(lambda: self.switch.emit(self.graph.sel or ""))
        self.btn_all.clicked.connect(self.mergeAll)
        self.btn_close.clicked.connect(self.close)
        self.btn_close.setObjectName("primary")
        for b in (self.btn_fork, self.btn_switch, self.btn_all, self.btn_close):
            top.addWidget(b)
        v.addLayout(top)
        v.addWidget(hairline())
        mid = QHBoxLayout()
        mid.setSpacing(12)
        self.graph = GraphCanvas()
        self.graph.activated.connect(self.switch)
        mid.addWidget(self.graph, 5)
        col = QVBoxLayout()
        self.va, self.vb = Viewport("A  -  ACTIVE BRANCH"), Viewport("B  -  SELECTED BRANCH")
        col.addWidget(self.va)
        col.addWidget(self.vb)
        mid.addLayout(col, 4)
        v.addLayout(mid, 1)
        tr = QHBoxLayout()
        self.tl = QLabel("TIME 0.0 S")
        self.tl.setFont(T.mono(11, True, 1))
        self.slider = TickSlider(0, 1000, 0, ticks=100, major=10, height=34)
        self.slider.valueChanged.connect(self._t)
        tr.addWidget(self.tl)
        tr.addWidget(self.slider, 1)
        v.addLayout(tr)
        mr = QHBoxLayout()
        self.r0, self.r1 = TickSlider(0, 1000, 0, ticks=50, major=10, height=28), TickSlider(0, 1000, 1000, ticks=50, major=10, height=28)
        for lab, w in (("FROM", self.r0), ("TO", self.r1)):
            lb = QLabel(lab)
            lb.setObjectName("cap")
            mr.addWidget(lb)
            mr.addWidget(w, 1)
        self.rl = QLabel("")
        self.rl.setFont(T.mono(10, True, 1))
        self.rl.setStyleSheet(f"color:{T.GREEN};")
        self.btn_range = QPushButton("MERGE B'S CUTS FOR THIS RANGE")
        self.btn_range.setObjectName("primary")
        self.btn_range.clicked.connect(lambda: self.mergeRange.emit(*self.range()))
        mr.addWidget(self.rl)
        mr.addWidget(self.btn_range)
        v.addLayout(mr)
        self.length = 1.0
        self.r0.valueChanged.connect(self._r)
        self.r1.valueChanged.connect(self._r)

    def paintEvent(self, e):
        QPainter(self).fillRect(self.rect(), QColor(T.BG))

    def set_length(self, L):
        self.length = max(0.1, L)
        self._r()
        self._t()

    def time(self):
        return self.slider.value() / 1000 * self.length

    def range(self):
        a, b = sorted((self.r0.value() / 1000 * self.length, self.r1.value() / 1000 * self.length))
        return a, max(b, a + 0.2)

    def _t(self, *_):
        self.tl.setText(f"{i18n.t('Time')} {self.time():.1f} s")
        self.timeChanged.emit(self.time())

    def _r(self, *_):
        a, b = self.range()
        self.rl.setText(f"{a:.1f}-{b:.1f} s")
