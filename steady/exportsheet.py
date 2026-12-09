"""The export sheet (7.0): pick where the video is going, see roughly how big the file will be, name it, go.

Each preset is only a combination of what the export already does (a format from Framing, a quality); nothing is
lost if you prefer the Output page - it still sets everything by hand."""
import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QSizePolicy, QVBoxLayout)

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
SIMPLE_KEYS = ("youtube", "vertical", "square", "small")     # Simple: where it is going, nothing technical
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

    def __init__(self, parent, seconds, w, h, default_path, last_key="youtube", mode="pro", store=None):
        super().__init__(parent)
        from .widgets import pop_in as _pop
        _pop(self)
        self.setWindowTitle(i18n.t("Export"))
        self.setObjectName("root")
        self.setModal(True)
        from . import modes as M
        self.mode, self.store, self.extras = M.norm(mode), store, None
        self.resize(780, 760 if M.is_max(self.mode) else 560)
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
        presets = [x for x in PRESETS if not M.is_simple(self.mode) or x[0] in SIMPLE_KEYS]
        for n, (key, name, desc, ic, fmts, q) in enumerate(presets):
            k = len(fmts) if fmts else 1
            ow, oh = (w, h) if not fmts else (1080, 1920) if fmts == ("9:16",) else (1080, 1080) if fmts == ("1:1",) else (w, h)
            mb = estimate_mb(seconds, q, ow, oh, k)
            size = (f"≈ {mb:.0f} MB" if mb >= 10 else f"≈ {mb:.1f} MB") + ("" if k == 1 else f"  ·  {k} " + i18n.t("files"))
            c = PresetCard(key, name, desc, ic, size)
            c.clicked.connect(lambda _=False, kk=key: self.pick(kk))
            grid.addWidget(c, n // 2, n % 2)
            self.cards[key] = c
        v.addLayout(grid)
        if M.is_max(self.mode):
            self._max_section(v)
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
        self.queued = False
        if M.is_max(self.mode):
            qb = QPushButton(i18n.t("Add to queue"))
            qb.setToolTip(i18n.t("Keep this edit and these settings; export several later, one after another"))
            qb.clicked.connect(self._to_queue)
            nav.addWidget(qb)
        nav.addWidget(self.go)
        v.addLayout(nav)
        self.pick(last_key if last_key in self.cards else "youtube")

    def _max_section(self, v):
        """Max: one file per platform (shape + loudness), the brand kit, a client review copy."""
        from . import business as B
        from .modes import MAX_NOTE
        st = self.store
        head = QHBoxLayout()
        cap = QLabel(i18n.t("Max: deliver"))
        cap.setObjectName("cap")
        head.addWidget(cap)
        pill = QLabel(i18n.t(MAX_NOTE))
        pill.setStyleSheet(f"QLabel {{ color:{T.GREEN}; border:1px solid {T.GREEN}; border-radius:9px; padding:1px 8px; font-size:10px; }}")
        head.addWidget(pill)
        head.addStretch(1)
        v.addLayout(head)
        note = QLabel(i18n.t("Pick platforms to get one file for each, in its shape and loudness. They replace the choice above."))
        note.setObjectName("faint")
        note.setWordWrap(True)
        v.addWidget(note)
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(4)
        saved = set(str(st.get("platforms") or "").split(",")) if st is not None else set()
        self.plat = {}
        for n, (key, name, asp, lufs) in enumerate(B.PLATFORMS):
            c = QCheckBox(f"{i18n.t(name)}  ·  {asp}")
            c.setChecked(key in saved)
            c.setToolTip(f"{asp}, {lufs} LUFS")
            g.addWidget(c, n // 4, n % 4)
            self.plat[key] = c
        v.addLayout(g)
        active, ks = B.kits(st)
        ready_kits = [n for n, k in ks.items() if B.brand_ready(k)]
        self.kit = QComboBox()
        self.kit.addItems(ready_kits)
        want = st.get("export_kit") if st is not None else ""
        self.kit.setCurrentText(want if want in ready_kits else (active if active in ready_kits else (ready_kits[0] if ready_kits else "")))
        self.kit.setToolTip(i18n.t("Which brand kit goes on this video"))
        self.kit.setVisible(len(ready_kits) > 1)
        brand = B.brand_of(st, self.kit.currentText() or None)
        self.c_brand = QCheckBox(i18n.t("Add my brand (logo, intro, outro)"))
        ready = B.brand_ready(brand) or bool(ready_kits)
        self.c_brand.setChecked(ready and bool(st.get("export_brand") if st is not None else False))
        self.c_brand.setEnabled(ready)
        if not ready:
            self.c_brand.setToolTip(i18n.t("Set up your brand kit first: Business, Brand kit."))
        self.c_loud = QCheckBox(i18n.t("Right loudness for each platform"))
        self.c_loud.setChecked(bool(st.get("export_loud")) if st is not None else True)
        self.c_review = QCheckBox(i18n.t("Client review copy and shot list"))
        self.c_review.setChecked(bool(st.get("export_review")) if st is not None else False)
        self.c_subs = QCheckBox(i18n.t("Subtitle files (SRT and VTT)"))
        self.c_subs.setToolTip(i18n.t("The captions as files for YouTube, Vimeo, LinkedIn and players, next to each video"))
        self.c_subs.setChecked(bool(st.get("export_subs")) if st is not None else False)
        row = QHBoxLayout()
        row.addWidget(self.c_brand)
        row.addWidget(self.kit)
        for c in (self.c_loud, self.c_review):
            row.addWidget(c)
        row.addStretch(1)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.c_subs)
        row.addStretch(1)
        v.addLayout(row)

    def _collect_extras(self):
        if not hasattr(self, "plat"):
            return None
        plats = [k for k, c in self.plat.items() if c.isChecked()]
        ex = dict(platforms=plats, brand=self.c_brand.isChecked(), loud=self.c_loud.isChecked(), review=self.c_review.isChecked(),
                  subs=self.c_subs.isChecked(), kit=self.kit.currentText() or None)
        if self.store is not None:
            self.store.set("export_subs", ex["subs"])
            self.store.set("export_kit", ex["kit"] or "")
            self.store.set("platforms", ",".join(plats))
            self.store.set("export_brand", ex["brand"])
            self.store.set("export_loud", ex["loud"])
            self.store.set("export_review", ex["review"])
        if not (plats or ex["brand"] or ex["loud"] or ex["review"] or ex["subs"]):
            return None
        return ex

    def _to_queue(self):
        self.queued = True
        self.accept_export()
        if not self.isHidden():                   # it did not go (no file name, or a folder that is not there)
            self.queued = False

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
        self.extras = self._collect_extras()
        fmts = tuple(p[4] or ())
        if self.extras and self.extras["platforms"]:          # the platforms decide the shapes
            from .business import PLATFORM
            need = []
            for k in self.extras["platforms"]:
                a = PLATFORM[k][1]
                if a not in need:
                    need.append(a)
            fmts = tuple(need)
        self.exportRequested.emit(out, fmts, p[5])
        self.accept()
