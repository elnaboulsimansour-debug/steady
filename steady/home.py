"""Steady home screen - a workbench, not a poster.

Left: the LED panel. It is the drop target and the open button in one; the message is written by its own dots,
dots near the cursor light up, and the whole panel lights when a file is dragged over Steady.
Right: the files you worked on (the most common reason to be here), then the few other ways in.
Everything is painted, so it follows the theme accent (a brighter green in Dark, a deeper one in Light) and the language."""
import functools
import math
import os
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from . import i18n
from . import perf
from . import theme as T
from .dots import DotHeading, draw_dot_text, width_cells
from .icons import icon


def _ease(k):
    k = min(1.0, max(0.0, k))
    return 1 - (1 - k) ** 3


def _col(hexs, a=255):
    c = QColor(hexs)
    c.setAlpha(a)
    return c


@functools.lru_cache(maxsize=32)
def _thumb(path, mtime):
    try:
        import cv2
        from .stills import is_image, read_image
        if is_image(path):
            img = read_image(path)
        else:
            cap = cv2.VideoCapture(path)
            cap.set(cv2.CAP_PROP_POS_FRAMES, 15)
            ok, img = cap.read()
            cap.release()
            if not ok:
                return None
        h, w = img.shape[:2]
        s = min(1.0, 560 / max(w, h * 16 / 9))          # sharp on a 2x screen at card size
        img = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        q = QImage(img.data, img.shape[1], img.shape[0], 3 * img.shape[1], QImage.Format_BGR888).copy()
        return QPixmap.fromImage(q)
    except Exception:
        return None



def _mirror(r, box, rtl):
    """Flip a rect left-right inside r for right-to-left languages."""
    if not rtl:
        return box
    return QRectF(r.left() + r.right() - box.right(), box.top(), box.width(), box.height())


def _dt(p, *a):
    """Draw already-translated text (the i18n hook, when installed, would translate it again)."""
    (i18n.draw_raw or QPainter.drawText)(p, *a)


def _start(rtl):
    return Qt.AlignAbsolute | (Qt.AlignRight if rtl else Qt.AlignLeft)


def _end(rtl):
    return Qt.AlignAbsolute | (Qt.AlignLeft if rtl else Qt.AlignRight)


def _ago(path):
    try:
        d = time.time() - os.path.getmtime(path)
    except OSError:
        return ""
    for n, unit in ((86400 * 7, "w"), (86400, "d"), (3600, "h"), (60, "min")):
        if d >= n:
            return f"{int(d // n)} {unit}"
    return i18n.t("now")


class ImportCard(QFrame):
    """The drop target: a compact graphite card - one media icon, a plain heading, one line about what it takes,
    and a real "Choose a file" button. Built from layouts, so Arabic mirrors it. While a file is dragged over Steady
    the border turns green and the heading says what letting go will do. No idle animation."""
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("importCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(i18n.t("Drag and drop a file here"))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(112)
        self.hot = False
        h = QHBoxLayout(self)
        h.setContentsMargins(22, 20, 22, 20)
        h.setSpacing(18)
        self.ic = QLabel()
        self.ic.setFixedSize(52, 52)
        self.ic.setAlignment(Qt.AlignCenter)
        h.addWidget(self.ic, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.head = QLabel(i18n.t("Drag and drop a file here"))
        self.head.setWordWrap(True)
        self.sub = QLabel(i18n.t("Video, photo or audio. Several at once work too - everything stays on this computer."))
        self.sub.setWordWrap(True)
        col.addStretch(1)
        col.addWidget(self.head)
        col.addWidget(self.sub)
        col.addStretch(1)
        h.addLayout(col, 1)
        self.btn = QPushButton(i18n.t("Choose a file"))
        self.btn.setObjectName("primary")
        self.btn.setCursor(Qt.PointingHandCursor)
        from .icons import icon as _ic
        self.btn.setIcon(_ic("folder-open", T.ON, 16))
        self.btn.setMinimumHeight(38)
        self.btn.clicked.connect(self.clicked.emit)
        h.addWidget(self.btn, 0, Qt.AlignVCenter)
        self._style()

    def _style(self):
        from .icons import icon as _ic
        hot = self.hot
        foc = self.hasFocus() and not hot
        self.setStyleSheet(
            f"QFrame#importCard {{ background: {T.SEL if hot else T.PANEL2}; border-radius: 12px;"
            f" border: {'2px' if hot else '1px'} solid {T.GREEN if hot else (T.LINE2 if foc else T.LINE)}; }}")
        self.ic.setStyleSheet(f"background: {T.GREEN_DIM if hot else T.OVER}; border-radius: 14px;")
        self.ic.setPixmap(_ic("clapperboard", T.GREEN_HI if hot else T.TEXT, 24).pixmap(24, 24))
        self.head.setText(i18n.t("Release to open it") if hot else i18n.t("Drag and drop a file here"))
        self.head.setStyleSheet(f"color: {T.GREEN_HI if hot else T.TEXT}; font-size: 17px; font-weight: 600; background: transparent; border: none;")
        self.sub.setStyleSheet(f"color: {T.MUTED}; font-size: 13px; background: transparent; border: none;")

    def set_hot(self, on):
        if bool(on) != self.hot:
            self.hot = bool(on)
            self._style()

    def restart(self):
        pass

    def focusInEvent(self, e):
        self._style()
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self._style()
        super().focusOutEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


class RecentRow(QPushButton):
    """One file you worked on: a frame from it, its name, where it lives, how long ago."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(64)
        self.setAccessibleName(os.path.basename(path))
        self._hover = False
        try:
            self.pix = _thumb(path, os.path.getmtime(path))
        except OSError:
            self.pix = None

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        rtl = i18n.is_rtl()
        M = lambda box: _mirror(r, box, rtl)     # noqa: E731
        if self._hover or self.hasFocus():
            p.fillRect(r, QColor(T.PANEL))
            p.fillRect(M(QRectF(r.left(), r.top() + 8, 2, r.height() - 16)), QColor(T.GREEN))
        tr = M(QRectF(r.left() + 10, r.top() + 8, 86, r.height() - 16))
        clip = QPainterPath()
        clip.addRoundedRect(tr, 3, 3)
        p.save()
        p.setClipPath(clip)
        p.fillRect(tr, QColor(T.PANEL2))
        if self.pix is not None:
            pw, ph = self.pix.width(), self.pix.height()
            s = max(tr.width() / pw, tr.height() / ph)
            p.drawPixmap(QRectF(tr.center().x() - pw * s / 2, tr.center().y() - ph * s / 2, pw * s, ph * s), self.pix,
                         QRectF(self.pix.rect()))
        p.restore()
        from .stills import is_image
        x = r.left() + 10 + 86 + 14
        right = 64
        tw = r.width() - x - right
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(13, True))
        name = p.fontMetrics().elidedText(os.path.basename(self.path), Qt.ElideMiddle, int(tw))
        _dt(p, M(QRectF(x, r.top() + 12, tw, 20)), _start(rtl) | Qt.AlignVCenter, name)
        p.setPen(QColor(T.FAINT))
        p.setFont(T.ui_font(12))
        kind = i18n.t("Photo") if is_image(self.path) else i18n.t("Video")
        folder = os.path.basename(os.path.dirname(self.path)) or self.path[:3]
        sub = p.fontMetrics().elidedText(f"{kind}  /  {folder}", Qt.ElideRight, int(tw))
        _dt(p, M(QRectF(x, r.top() + 32, tw, 18)), _start(rtl) | Qt.AlignVCenter, sub)
        _dt(p, M(QRectF(r.right() - right, r.top(), right - 10, r.height())), _end(rtl) | Qt.AlignVCenter,
                      _ago(self.path))


class LinkRow(QPushButton):
    """A quiet way in: icon, a plain verb phrase, and what it does."""

    def __init__(self, icon_name, title, sub):
        super().__init__()
        self.icon_name, self.title_, self.sub = icon_name, title, sub
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(48)
        self.setAccessibleName(title)
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        rtl = i18n.is_rtl()
        M = lambda box: _mirror(r, box, rtl)     # noqa: E731
        hot = self._hover or self.hasFocus()
        if hot:
            p.fillRect(r, QColor(T.PANEL))
        ic = icon(self.icon_name, T.GREEN if hot else T.MUTED, 18)
        ib = M(QRectF(r.left() + 12, r.center().y() - 9, 18, 18))
        p.drawPixmap(int(ib.left()), int(ib.top()), ic.pixmap(18, 18))
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(13, True))
        t = i18n.t(self.title_)
        tw = p.fontMetrics().horizontalAdvance(t)
        _dt(p, M(QRectF(r.left() + 42, r.top(), tw + 4, r.height())), _start(rtl) | Qt.AlignVCenter, t)
        p.setPen(QColor(T.FAINT))
        p.setFont(T.ui_font(12))
        rest = int(r.width() - 42 - tw - 24)
        if rest > 60:
            sub = p.fontMetrics().elidedText(i18n.t(self.sub), Qt.ElideRight, rest)
            _dt(p, M(QRectF(r.left() + 42 + tw + 14, r.top(), rest, r.height())), _start(rtl) | Qt.AlignVCenter, sub)


def _hover_init(w):
    """Eased hover amount w._hv (0..1) for the home cards; hover/leave glide instead of snapping."""
    from .motion import Spring
    w._hv = 0.0

    def _set(v):
        w._hv = v
        w.update()
    w._hsp = Spring(0.0, _set, k=320.0, c=30.0)


def _hover_to(w, on):
    w._hover = on
    w._hsp.to(1.0 if on else 0.0, snap=not T.motion())


def _mix(a, b, k):
    a, b = QColor(a), QColor(b)
    k = max(0.0, min(1.0, k))
    return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k),
                  int(a.blue() + (b.blue() - a.blue()) * k))


class StartCard(QPushButton):
    """One way to start: a big quiet tile - icon in a soft disc, what it is, what it is for, the file types."""

    def __init__(self, icon_name, title, sub, formats, primary=False):
        super().__init__()
        self.icon_name, self.title_, self.sub, self.formats, self.primary = icon_name, title, sub, formats, primary
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(title)
        self._hover = False
        _hover_init(self)

    def enterEvent(self, e):
        _hover_to(self, True)

    def leaveEvent(self, e):
        _hover_to(self, False)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rtl = i18n.is_rtl()
        M = lambda box: _mirror(r, box, rtl)     # noqa: E731
        hot = self._hover or self.hasFocus()
        hv = max(self._hv, 1.0 if self.hasFocus() else 0.0)
        edge = _mix(T.LINE, T.GREEN_DIM if self.primary else T.LINE2, hv)
        p.setPen(QPen(edge, 1))
        p.setBrush(_mix(T.PANEL, T.OVER, hv))
        p.drawRoundedRect(r, 12, 12)
        if self.primary and hv > 0.01:                   # the main way in breathes a soft green glow on hover
            from PySide6.QtGui import QRadialGradient
            g = QRadialGradient(M(QRectF(r.left() + 38, r.top() + 38, 1, 1)).center(), r.width() * 0.7)
            c = QColor(T.GREEN)
            c.setAlpha(int(26 * hv))
            g.setColorAt(0.0, c)
            g.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(g)
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 12, 12)
        disc = M(QRectF(r.left() + 18, r.top() + 18 - 2.0 * hv, 40, 40))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.GREEN) if self.primary else QColor(T.PANEL2 if not hot else T.LINE2))
        p.drawRoundedRect(disc, 11, 11)
        ic = icon(self.icon_name, T.ON if self.primary else T.TEXT, 20)
        p.drawPixmap(int(disc.center().x() - 10), int(disc.center().y() - 10), ic.pixmap(20, 20))
        x, w = r.left() + 18, r.width() - 36
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(15, True))
        _dt(p, M(QRectF(x, r.top() + 66, w, 20)), _start(rtl) | Qt.AlignVCenter, i18n.t(self.title_))
        p.setPen(QColor(T.MUTED))
        p.setFont(T.ui_font(12))
        _dt(p, M(QRectF(x, r.top() + 88, w, 18)), _start(rtl) | Qt.AlignVCenter,
            p.fontMetrics().elidedText(i18n.t(self.sub), Qt.ElideRight, int(w)))
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(10, False, 0))
        fw = min(w * 0.5, p.fontMetrics().horizontalAdvance(self.formats) + 4)
        _dt(p, M(QRectF(r.right() - 18 - fw, r.top() + 18, fw, 16)), _end(rtl) | Qt.AlignVCenter, self.formats)


class RecentCard(QPushButton):
    """A file you worked on, as a picture: the frame fills the card, the name and age sit under it."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(150)
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(os.path.basename(path))
        self.setToolTip(path)
        self._hover = False
        _hover_init(self)
        try:
            self.pix = _thumb(path, os.path.getmtime(path))
        except OSError:
            self.pix = None

    def enterEvent(self, e):
        _hover_to(self, True)

    def leaveEvent(self, e):
        _hover_to(self, False)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rtl = i18n.is_rtl()
        hot = self._hover or self.hasFocus()
        tr = QRectF(r.left(), r.top(), r.width(), r.height() - 44)
        clip = QPainterPath()
        clip.addRoundedRect(tr, 10, 10)
        p.save()
        p.setClipPath(clip)
        p.fillRect(tr, QColor(T.PANEL2))
        hv = max(self._hv, 1.0 if self.hasFocus() else 0.0)
        if self.pix is not None:                          # the picture eases in a touch closer on hover
            pw, ph = self.pix.width(), self.pix.height()
            sc = max(tr.width() / pw, tr.height() / ph) * (1.0 + 0.045 * hv)
            p.drawPixmap(QRectF(tr.center().x() - pw * sc / 2, tr.center().y() - ph * sc / 2, pw * sc, ph * sc),
                         self.pix, QRectF(self.pix.rect()))
        p.fillRect(tr, QColor(0, 0, 0, int(40 * (1 - hv))))
        p.restore()
        p.setPen(QPen(_mix(T.LINE, T.GREEN, hv), 1 + 0.4 * hv))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(tr, 10, 10)
        from .stills import is_image
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(12, True))
        name = p.fontMetrics().elidedText(os.path.basename(self.path), Qt.ElideMiddle, int(r.width() - 4))
        _dt(p, QRectF(r.left() + 2, tr.bottom() + 6, r.width() - 4, 18), _start(rtl) | Qt.AlignVCenter, name)
        p.setPen(QColor(T.FAINT))
        p.setFont(T.ui_font(11))
        kind = i18n.t("Photo") if is_image(self.path) else i18n.t("Video")
        ago = _ago(self.path)
        _dt(p, QRectF(r.left() + 2, tr.bottom() + 24, r.width() - 4, 16), _start(rtl) | Qt.AlignVCenter,
            f"{kind}  ·  {ago}" if ago else kind)


def _heading(text, px=26):
    lb = QLabel(text)
    lb.setObjectName("homeHead")
    lb.setStyleSheet(f"QLabel#homeHead {{ font-family: '{T.DISPLAY or T.FAMILY}'; font-size: {px}px; font-weight: 800; "
                     f"color: {T.TEXT}; background: transparent; }}")
    return lb


def _sans():
    from . import i18n as _i
    return _i.sans_family()


def _note(text, colour=None, px=13):
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setStyleSheet(f"color:{colour or T.MUTED}; background:transparent; font-family:'{_sans()}'; font-size:{px}px;")
    return lb


class Home(QWidget):
    openFile = Signal()
    openPhoto = Signal()
    openAudio = Signal()
    openTemplates = Signal()
    searchFor = Signal(str)
    aiPick = Signal(str)
    openPath = Signal(str)
    openPaths = Signal(list)
    tutorial = Signal()
    batchFolder = Signal()
    resumeEdit = Signal()
    showGuide = Signal()
    showShortcuts = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.shown_at = time.time()
        self.fx = perf.profile().get("scene_fx", True)
        self.anim = QTimer(self, interval=33)
        self.anim.timeout.connect(self._tick)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(48, 36, 48, 28)
        outer.setSpacing(44)

        # ---- left: start something, the drop panel, then your recent files as pictures
        left = QVBoxLayout()
        left.setSpacing(14)
        self.start_head = DotHeading("New project", cell=3.4)
        left.addWidget(self.start_head)
        left.addSpacing(2)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.c_open = StartCard("film", "Video", "Stabilise, colour, titles, export", "MP4 · MOV · MKV", primary=True)
        self.c_photo = StartCard("photo", "Photo", "Looks, light, retouch, crop", "JPG · PNG · WEBP · TIFF")
        self.c_audio = StartCard("music", "Audio", "Clean voices, music, podcasts", "WAV · MP3 · M4A")
        self.c_tpl = StartCard("layout-grid", "Template", "A whole look with titles and music", "16 READY")
        for c in (self.c_open, self.c_photo, self.c_audio, self.c_tpl):
            cards.addWidget(c, 1)
        left.addLayout(cards)
        self.panel = ImportCard()
        self.panel.clicked.connect(self.openFile.emit)
        left.addWidget(self.panel)
        left.addSpacing(10)
        rh = QHBoxLayout()
        self.rec_head = DotHeading("Recent")
        rh.addWidget(self.rec_head, 1)
        self.eco = QLabel("")
        self.eco.setFont(T.mono(10, True, 0))
        rh.addWidget(self.eco)
        left.addLayout(rh)
        self.c_resume = LinkRow("film", "Resume your edit", "back to the project you just closed")
        self.c_resume.hide()
        left.addWidget(self.c_resume)
        from PySide6.QtWidgets import QGridLayout
        self.rec_box = QGridLayout()
        self.rec_box.setHorizontalSpacing(14)
        self.rec_box.setVerticalSpacing(10)
        left.addLayout(self.rec_box)
        self.rec_empty = _note("Nothing yet. The videos and photos you open will be listed here, with a picture.",
                               T.FAINT)
        left.addWidget(self.rec_empty)
        left.addStretch(1)
        outer.addLayout(left, 3)

        # ---- right: learn the app, and what is new
        right = QVBoxLayout()
        right.setSpacing(4)
        self.more_head = DotHeading("Learn")
        right.addWidget(self.more_head)
        right.addSpacing(4)
        self.c_tut = LinkRow("tutorial", "Take the tour", "every tool, shown in the app")
        self.c_batch = LinkRow("batch", "Stabilize a folder", "every video in it, in one go")
        self.c_keys = LinkRow("keyboard", "Keyboard shortcuts", "all of them on one sheet")
        for c in (self.c_tut, self.c_batch, self.c_keys):
            right.addWidget(c)
        right.addSpacing(26)
        # below the basics: AI tools. Each row asks for a file, then opens that tool on it. Simple mode lists
        # the first three; Pro all five.
        self.new_head = DotHeading("AI tools")
        right.addWidget(self.new_head)
        right.addSpacing(4)
        self.new_rows = []
        for ic, title, sub, key in (("scissors", "Cut the ums and pauses", "in one click", "ghost"),
                                    ("user-round-x", "Remove the background", "from a whole video", "bg_video"),
                                    ("palette", "Copy a photo's look", "from any photo", "vibe"),
                                    ("ratio", "Every format at once", "9:16, 1:1, 16:9", "formats"),
                                    ("doc", "Edit with any AI chat", "ChatGPT or any other", "astext")):
            row = LinkRow(ic, title, sub)
            row.key = key
            row.clicked.connect(lambda _=False, k=key: self.aiPick.emit(k))
            right.addWidget(row)
            self.new_rows.append(row)
        self.set_mode(store.get("mode") or "simple")
        right.addStretch(1)
        from . import version_label as _vl
        self.ver = _note(i18n.t("Steady {}. Free, and it works offline.").replace("{}", _vl()), T.FAINT, 12)
        right.addWidget(self.ver)
        rw = QWidget()
        rw.setLayout(right)
        rw.setMinimumWidth(300)
        rw.setMaximumWidth(400)
        outer.addWidget(rw, 2)

        self.c_resume.clicked.connect(self.resumeEdit.emit)
        self.c_open.clicked.connect(self.openFile.emit)
        self.c_photo.clicked.connect(self.openPhoto.emit)
        self.c_audio.clicked.connect(self.openAudio.emit)
        self.c_tpl.clicked.connect(self.openTemplates.emit)
        self.c_tut.clicked.connect(self.tutorial.emit)
        self.c_batch.clicked.connect(self.batchFolder.emit)
        self.c_keys.clicked.connect(self.showShortcuts.emit)
        self.refresh()

    SIMPLE_ROWS = 3

    def set_mode(self, mode):
        for i, row in enumerate(self.new_rows):
            row.setVisible(mode in ("pro", "max") or i < self.SIMPLE_ROWS)

    def _tick(self):
        self.anim.stop()                      # Home has no idle animation

    # ------------------------------------------------------------------ data
    def set_resume(self, on, title=None, sub=None):
        if title:
            self.c_resume.title_, self.c_resume.sub = title, sub or ""
            self.c_resume.update()
        self.c_resume.setVisible(bool(on))
        if on:                                   # "nothing yet" would contradict the continue link
            self.rec_empty.hide()

    def refresh(self):
        prof = perf.profile()
        self.fx = prof.get("scene_fx", True)
        self.eco.setText(i18n.t("ECO MODE") if prof["name"] == "eco" else "")
        self.eco.setStyleSheet(f"color:{T.GREEN}; background:transparent;")
        self.ver.setStyleSheet(f"color:{T.FAINT}; background:transparent; font-family:'{_sans()}'; font-size:12px;")
        while self.rec_box.count():
            it = self.rec_box.takeAt(0)
            if it.widget():
                wdg = it.widget()
                wdg.hide()
                wdg.setParent(None)     # deleteLater alone leaves ghosts: processEvents skips deferred deletes
                wdg.deleteLater()
        recents = [r for r in self.store.recents() if os.path.isfile(r)]
        self.rec_empty.setVisible(not recents and self.c_resume.isHidden())
        for n, pth in enumerate(recents[:8]):
            card = RecentCard(pth)
            card.clicked.connect(lambda _=False, q=pth: self.openPath.emit(q))
            self.rec_box.addWidget(card, n // 4, n % 4)
        for c in range(4):
            self.rec_box.setColumnStretch(c, 1)

    def intro(self):
        """Home arrives: its headings light up one after another (motion on)."""
        for k, h in enumerate((self.start_head, self.more_head, self.rec_head, self.new_head)):
            QTimer.singleShot(60 + 110 * k, h.reveal)

    def showEvent(self, e):
        self.shown_at = time.time()
        self.intro()
        super().showEvent(e)

    def hideEvent(self, e):
        self.anim.stop()
        super().hideEvent(e)

    # ---------------------------------------------------------------- events
    def _zone(self):
        if getattr(self, "_dz", None) is None:
            from .dropzone import DropOverlay
            self._dz = DropOverlay(self, "home")
        return self._dz

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._zone().show_for(e.mimeData())

    def dragLeaveEvent(self, e):
        self._zone().hide_zone()

    def dropEvent(self, e):
        self._zone().hide_zone()
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.openPaths.emit(paths)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
