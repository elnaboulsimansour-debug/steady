"""The media bin (7.0): every file in the project - and any you import but have not used yet - as pictures.

Drag a tile onto the timeline to add it there (the timeline already accepts file drops), double-click to add it at
the end, or press Import to bring more in. Files that are in the edit carry a small green dot."""
import os

from PySide6.QtCore import QMimeData, QPoint, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDrag, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from . import i18n
from . import theme as T
from .icons import icon

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mts")
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
AUDIO_EXT = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg")


def kind_of(path):
    e = os.path.splitext(path)[1].lower()
    return "photo" if e in PHOTO_EXT else ("audio" if e in AUDIO_EXT else "video")


class MediaTile(QAbstractButton):
    activated = Signal(str)

    def __init__(self, path, used=False):
        super().__init__()
        self.path, self.used = path, used
        self.setFixedSize(QSize(104, 92))
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip(path)
        self.setAccessibleName(os.path.basename(path))
        self._hover = False
        self._press = None
        self.pix = None
        if kind_of(path) != "audio":
            try:
                from .home import _thumb
                self.pix = _thumb(path, os.path.getmtime(path))
            except Exception:
                self.pix = None

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        self._press = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press is not None and (e.position().toPoint() - self._press).manhattanLength() > 8:
            self._press = None
            md = QMimeData()
            md.setUrls([QUrl.fromLocalFile(self.path)])
            d = QDrag(self)
            d.setMimeData(md)
            if self.pix is not None:
                d.setPixmap(self.pix.scaled(96, 54, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
                d.setHotSpot(QPoint(48, 27))
            d.exec(Qt.CopyAction)
            self.setDown(False)

    def mouseReleaseEvent(self, e):
        self._press = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.activated.emit(self.path)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        tr = QRectF(r.left(), r.top(), r.width(), 58)
        clip = QPainterPath()
        clip.addRoundedRect(tr, 7, 7)
        p.save()
        p.setClipPath(clip)
        p.fillRect(tr, QColor(T.PANEL2))
        if self.pix is not None:
            pw, ph = self.pix.width(), self.pix.height()
            s = max(tr.width() / pw, tr.height() / ph)
            p.drawPixmap(QRectF(tr.center().x() - pw * s / 2, tr.center().y() - ph * s / 2, pw * s, ph * s),
                         self.pix, QRectF(self.pix.rect()))
        else:
            ic = icon("music" if kind_of(self.path) == "audio" else "film", T.MUTED, 22)
            p.drawPixmap(int(tr.center().x() - 11), int(tr.center().y() - 11), ic.pixmap(22, 22))
        p.restore()
        p.setPen(QPen(QColor(T.GREEN if self._hover else T.LINE), 1.3 if self._hover else 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(tr, 7, 7)
        k = kind_of(self.path)
        badge = QRectF(tr.left() + 5, tr.bottom() - 19, 16, 14)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(badge, 4, 4)
        bi = icon({"photo": "photo", "audio": "music"}.get(k, "film"), "#ffffff", 10)
        p.drawPixmap(int(badge.left() + 3), int(badge.top() + 2), bi.pixmap(10, 10))
        if self.used:                                        # in the edit
            p.setBrush(QColor(T.GREEN))
            p.drawEllipse(QRectF(tr.right() - 11, tr.top() + 5, 6, 6))
        p.setPen(QColor(T.TEXT))
        p.setFont(T.mono(10, False, 0))
        name = p.fontMetrics().elidedText(os.path.basename(self.path), Qt.ElideMiddle, int(r.width() - 2))
        p.drawText(QRectF(r.left() + 1, tr.bottom() + 5, r.width() - 2, 16), Qt.AlignLeft | Qt.AlignVCenter, name)
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(9, False, 0))
        p.drawText(QRectF(r.left() + 1, tr.bottom() + 20, r.width() - 2, 13), Qt.AlignLeft | Qt.AlignVCenter,
                   i18n.t({"photo": "Photo", "audio": "Sound"}.get(k, "Video")) + ("" if not self.used else
                                                                                  "  ·  " + i18n.t("in the edit")))


class MediaBin(QWidget):
    """addRequested(path) - double-click / Enter: put it at the end of the timeline."""
    addRequested = Signal(str)
    WIDTH = 250

    def __init__(self):
        super().__init__()
        self.setFixedWidth(self.WIDTH)
        self.extra = []                        # imported, not (yet) in the edit
        self.used = []
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 10, 10)
        v.setSpacing(10)
        head = QHBoxLayout()
        t = QLabel("Media")
        t.setObjectName("pageTitle")
        t.setStyleSheet("font-size: 15px;")
        head.addWidget(t)
        head.addStretch()
        self.b_import = QPushButton("Import")
        self.b_import.setObjectName("tool")
        self.b_import.setIcon(icon("plus", T.TEXT, 14))
        self.b_import.setToolTip("Bring videos, photos or sounds into the bin. Drag them onto the timeline when you "
                                 "need them.")
        self.b_import.clicked.connect(self.import_files)
        head.addWidget(self.b_import)
        v.addLayout(head)
        self.note = QLabel("Drag onto the timeline, or double-click to add at the end.")
        self.note.setObjectName("faint")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget()
        self.grid = QGridLayout(host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.area.setWidget(host)
        v.addWidget(self.area, 1)
        self.empty = QLabel("Nothing here yet.")
        self.empty.setObjectName("faint")
        v.addWidget(self.empty)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.PANEL))
        p.setPen(QPen(QColor(T.LINE), 1))
        x = 0 if i18n.is_rtl() else self.width() - 1
        p.drawLine(x, 0, x, self.height())

    def import_files(self):
        ps, _ = QFileDialog.getOpenFileNames(
            self, i18n.t("Import media"), "",
            "Media (" + " ".join("*" + e for e in VIDEO_EXT + PHOTO_EXT + AUDIO_EXT) + ")")
        self.add(ps)

    def add(self, paths):
        for pth in paths or []:
            if pth and os.path.isfile(pth) and pth not in self.extra and pth not in self.used:
                self.extra.append(pth)
        self.rebuild()

    def set_used(self, paths):
        """The files currently in the edit (in timeline order, no repeats)."""
        seen, out = set(), []
        for pth in paths:
            if pth and pth not in seen:
                seen.add(pth)
                out.append(pth)
        if out == self.used:
            return
        self.used = out
        self.rebuild()

    def items(self):
        return self.used + [p for p in self.extra if p not in self.used]

    def rebuild(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        items = self.items()
        for n, pth in enumerate(items):
            tile = MediaTile(pth, used=pth in self.used)
            tile.activated.connect(self.addRequested.emit)
            self.grid.addWidget(tile, n // 2, n % 2)
        self.empty.setVisible(not items)
