"""The export sheet (7.0): pick where the video is going, see roughly how big the file will be, name it, go.

Each preset is only a combination of what the export already does (a format from Framing, a quality); nothing is
lost if you prefer the Output page - it still sets everything by hand."""
import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QSizePolicy, QVBoxLayout)

from . import i18n
from . import theme as T
from .dots import DotHeading
from .icons import paint_icon

# key, name, what it is for, icon, formats (None = as filmed), quality
PRESETS = [
    ("youtube", "YouTube · desktop", "Widescreen, high quality", "monitor-play", None, "High"),
    ("vertical", "Reels · TikTok · Shorts", "9:16, follows your subject", "smartphone", ("9:16",), "High"),
    ("square", "Instagram feed", "1:1 square, follows your subject", "square-dashed", ("1:1",), "High"),
    ("small", "WhatsApp · small file", "Smaller file, quick to send", "share", None, "Good"),
    ("master", "Master · best quality", "Largest file, for archiving or more editing", "gem", None, "Max"),
    ("all", "Every format at once", "16:9, 9:16 and 1:1 in one go", "layers", ("9:16", "1:1", "16:9"), "High"),
]
# rough H.264 bit rates at 1080p for each quality, megabits per second (the encoder is constant-quality, so this is
# an estimate: busy, grainy footage comes out bigger, calm footage smaller)
MBPS = {"Draft": 4.0, "Good": 8.0, "High": 14.0, "Max": 26.0}


def estimate_mb(seconds, quality, w=1920, h=1080, formats=1):
    px = max(0.25, (w * h) / (1920 * 1080))
    return seconds * MBPS.get(quality, 14.0) * px / 8.0 * max(1, formats)


class PresetCard(QAbstractButton):
    def __init__(self, key, name, sub, ic, size_text):
        super().__init__()
        self.key, self.name, self.sub, self.ic, self.size_text = key, name, sub, ic, size_text
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(name)
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(T.GREEN if on else (T.LINE2 if self._hover else T.LINE)), 1.6 if on else 1))
        p.setBrush(QColor(T.SEL if on else (T.OVER if self._hover else T.PANEL)))
        p.drawRoundedRect(r, 11, 11)
        rtl = i18n.is_rtl()
        disc = QRectF(r.right() - 50 if rtl else r.left() + 14, r.top() + 14, 36, 36)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.GREEN if on else T.PANEL2))
        p.drawRoundedRect(disc, 10, 10)
        paint_icon(p, self.ic, disc.adjusted(9, 9, -9, -9), T.ON if on else T.TEXT, 1.6)
        x0 = r.left() + 62 if not rtl else r.left() + 14
        tw = r.width() - 76
        al = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignVCenter | Qt.AlignAbsolute
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(13, True))
        p.drawText(QRectF(x0, r.top() + 12, tw, 20), al, p.fontMetrics().elidedText(i18n.t(self.name), Qt.ElideRight, int(tw)))
        p.setPen(QColor(T.MUTED))
        p.setFont(T.ui_font(12))
        p.drawText(QRectF(x0, r.top() + 33, tw, 18), al, p.fontMetrics().elidedText(i18n.t(self.sub), Qt.ElideRight, int(tw)))
        p.setPen(QColor(T.GREEN if on else T.FAINT))
        p.setFont(T.mono(11, True, 0))
        p.drawText(QRectF(x0, r.bottom() - 30, tw, 18), al, self.size_text)


class ExportSheet(QDialog):
    """exportRequested(path, formats tuple, quality)"""
    exportRequested = Signal(str, tuple, str)

    def __init__(self, parent, seconds, w, h, default_path, last_key="youtube"):
        super().__init__(parent)
        from .widgets import pop_in as _pop
        _pop(self)
        self.setWindowTitle(i18n.t("Export"))
        self.setObjectName("root")
        self.setModal(True)
        self.resize(760, 560)
        self.seconds, self.w, self.h = seconds, w, h
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 22)
        v.setSpacing(14)
        v.addWidget(DotHeading("Export", cell=3.2))
        sub = QLabel(i18n.t("Where is this video going?") + "  " +
                     i18n.t("Length") + f" {int(seconds // 60)}:{int(seconds % 60):02d}  ·  {w} × {h}")
        sub.setObjectName("muted")
        v.addWidget(sub)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {}
        for n, (key, name, desc, ic, fmts, q) in enumerate(PRESETS):
            k = len(fmts) if fmts else 1
            ow, oh = (w, h) if not fmts else (1080, 1920) if fmts == ("9:16",) else (1080, 1080) if fmts == ("1:1",) else (w, h)
            mb = estimate_mb(seconds, q, ow, oh, k)
            size = (f"≈ {mb:.0f} MB" if mb >= 10 else f"≈ {mb:.1f} MB") + ("" if k == 1 else f"  ·  {k} " + i18n.t("files"))
            c = PresetCard(key, name, desc, ic, size)
            c.clicked.connect(lambda _=False, kk=key: self.pick(kk))
            grid.addWidget(c, n // 2, n % 2)
            self.cards[key] = c
        v.addLayout(grid)
        v.addStretch(1)
        cap = QLabel(i18n.t("Save as"))
        cap.setObjectName("cap")
        v.addWidget(cap)
        row = QHBoxLayout()
        self.path = QLineEdit(default_path)
        row.addWidget(self.path, 1)
        b = QPushButton(i18n.t("Change..."))
        b.clicked.connect(self.browse)
        row.addWidget(b)
        v.addLayout(row)
        nav = QHBoxLayout()
        self.note = QLabel(i18n.t("It keeps exporting in the background - you can go on editing."))
        self.note.setObjectName("faint")
        nav.addWidget(self.note, 1)
        cancel = QPushButton(i18n.t("Cancel"))
        cancel.clicked.connect(self.reject)
        self.go = QPushButton(i18n.t("Export"))
        self.go.setObjectName("primary")
        self.go.setMinimumWidth(120)
        self.go.setDefault(True)
        self.go.clicked.connect(self.accept_export)
        nav.addWidget(cancel)
        nav.addWidget(self.go)
        v.addLayout(nav)
        self.pick(last_key if last_key in self.cards else "youtube")

    def pick(self, key):
        self.key = key
        for k, c in self.cards.items():
            c.setChecked(k == key)

    def browse(self):
        out, _ = QFileDialog.getSaveFileName(self, i18n.t("Save"), self.path.text(), "MP4 (*.mp4)")
        if out:
            self.path.setText(out)

    def accept_export(self):
        out = self.path.text().strip()
        if not out:
            return
        if not out.lower().endswith(".mp4"):
            out += ".mp4"
        d = os.path.dirname(out)
        if d and not os.path.isdir(d):
            self.note.setText(i18n.t("That folder does not exist. Pick another with Change..."))
            return
        p = [x for x in PRESETS if x[0] == self.key][0]
        self.exportRequested.emit(out, tuple(p[4] or ()), p[5])
        self.accept()
