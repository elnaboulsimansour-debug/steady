"""The Business page (Max): brand kit, templates, client review copies and hours, in one sheet.

The work itself is in business.py; this is only the interface. `w` is the main window: the sheet asks it for the
open project and hands it jobs (it never edits the project behind the window's back)."""
import os

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from . import business as B
from . import i18n
from . import theme as T
from .dots import DotHeading
from .modes import MAX_NOTE
from .widgets import Segmented, Tabs, TickSlider

t = i18n.t
TABS = ["Brand kit", "Templates", "Client review", "Notes", "Handover", "Hours"]
CORNER_LABELS = ["Top left", "Top right", "Bottom left", "Bottom right"]


class Pill(QLabel):
    """A small green-outlined label: 'Free for a limited time'."""

    def __init__(self, text):
        super().__init__(text)
        self.setStyleSheet(f"QLabel {{ color:{T.GREEN}; border:1px solid {T.GREEN}; border-radius:10px; padding:2px 10px;"
                           f" font-size:11px; font-weight:600; }}")


class BrandPreview(QWidget):
    """A 16:9 frame showing where the logo goes, how big and how strong (the real logo when there is one)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(240, 135)
        self.b = dict(B.BRAND_DEFAULT)
        self.pix = None

    def set_brand(self, b):
        self.b = b
        self.pix = QPixmap(b["logo"]) if b.get("logo") and os.path.isfile(b["logo"]) else None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(T.LINE2), 1))
        p.setBrush(QColor(T.PANEL2))
        p.drawRoundedRect(r, 8, 8)
        b = self.b
        lw = r.width() * b["size"] / 100
        lh = lw * (self.pix.height() / max(1, self.pix.width()) if self.pix and not self.pix.isNull() else 0.5)
        m = min(r.width(), r.height()) * 0.035 + 1
        x = r.left() + m if b["corner"] in ("tl", "bl") else r.right() - m - lw
        y = r.top() + m if b["corner"] in ("tl", "tr") else r.bottom() - m - lh
        p.setOpacity(b["opacity"] / 100)
        if self.pix is not None and not self.pix.isNull():
            p.drawPixmap(QRectF(x, y, lw, lh).toRect(), self.pix)
        else:
            p.setPen(QPen(QColor(T.GREEN), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(x, y, lw, lh), 3, 3)
        p.setOpacity(1)


class BusinessSheet(QDialog):
    def __init__(self, w, tab=0):
        super().__init__(w)
        from .widgets import pop_in
        pop_in(self)
        self.w, self.store = w, w.store
        self.setWindowTitle(t("Business"))
        self.setObjectName("root")
        self.setModal(True)
        self.resize(840, 660)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 20)
        v.setSpacing(12)
        v.addWidget(DotHeading("Business", cell=3.2))
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(Pill("Max  ·  " + t(MAX_NOTE)), 0, Qt.AlignVCenter)
        sub = QLabel(t("Tools for editing for clients and money. Everything stays on this computer."))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        top.addWidget(sub, 1)
        v.addLayout(top)
        self.tabs = Tabs(TABS)
        v.addWidget(self.tabs)
        self.stack = QStackedWidget()
        for build in (self._brand, self._templates, self._review, self._notes, self._handover, self._hours):
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 8, 0, 0)
            lay.setSpacing(10)
            build(lay)
            lay.addStretch(1)
            self.stack.addWidget(page)
        v.addWidget(self.stack, 1)
        self.tabs.changed.connect(self.stack.setCurrentIndex)
        self.tabs.setIndex(tab)
        self.stack.setCurrentIndex(tab)
        nav = QHBoxLayout()
        nav.addStretch(1)
        done = QPushButton(t("Done"))
        done.setObjectName("primary")
        done.setMinimumWidth(110)
        done.clicked.connect(self.accept)
        nav.addWidget(done)
        v.addLayout(nav)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _cap(text):
        lb = QLabel(t(text))
        lb.setObjectName("cap")
        return lb

    @staticmethod
    def _note(text):
        lb = QLabel(t(text))
        lb.setObjectName("faint")
        lb.setWordWrap(True)
        return lb

    def _file_row(self, key, title, filt):
        """[name of the file]  Choose...  Remove"""
        row = QHBoxLayout()
        name = QLabel()
        name.setObjectName("muted")
        name.setMinimumWidth(200)
        pick = QPushButton(t("Choose..."))
        rm = QPushButton(t("Remove"))

        def show():
            p = self.brand.get(key, "")
            name.setText(os.path.basename(p) if p and os.path.isfile(p) else t("None"))
            rm.setEnabled(bool(p))

        def choose():
            p, _ = QFileDialog.getOpenFileName(self, t(title), os.path.dirname(self.brand.get(key) or ""), filt)
            if p:
                self.brand[key] = p
                self._save_brand()
                show()

        def remove():
            self.brand[key] = ""
            self._save_brand()
            show()
        pick.clicked.connect(choose)
        rm.clicked.connect(remove)
        self._shows = getattr(self, "_shows", []) + [show]
        row.addWidget(name, 1)
        row.addWidget(pick)
        row.addWidget(rm)
        show()
        return row

    # ------------------------------------------------------------ brand kit
    def _brand(self, lay):
        self.kit_active, self.kits = B.kits(self.store)
        self.brand = dict(self.kits[self.kit_active])
        kr = QHBoxLayout()
        kr.addWidget(QLabel(t("Kit")))
        self.kit_box = QComboBox()
        self.kit_box.setMinimumWidth(220)
        self.kit_box.setToolTip(t("One kit per client or brand. Export uses the kit you pick there."))
        self._kit_fill()
        self.kit_box.currentTextChanged.connect(self._kit_pick)
        kr.addWidget(self.kit_box, 1)
        for label, fn in (("New kit", self._kit_new), ("Rename", self._kit_rename), ("Delete", self._kit_delete)):
            b = QPushButton(t(label))
            b.clicked.connect(fn)
            kr.addWidget(b)
        lay.addLayout(kr)
        g = QGridLayout()
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(self._cap("Logo (PNG with a clear background works best)"))
        col.addLayout(self._file_row("logo", "Choose a logo", "Images (*.png *.jpg *.jpeg *.webp)"))
        col.addWidget(self._cap("Corner"))
        self.corner = Segmented([t(x) for x in CORNER_LABELS], B.CORNERS.index(self.brand["corner"]))
        self.corner.changed.connect(lambda i: self._brand_set("corner", B.CORNERS[i]))
        col.addWidget(self.corner)
        self._sliders = {}
        for key, label, lo, hi in (("size", "Logo size", 3, 40), ("opacity", "Logo strength", 10, 100)):
            r = QHBoxLayout()
            lb = QLabel(t(label))
            lb.setMinimumWidth(110)
            s = TickSlider(lo, hi, self.brand[key])
            self._sliders[key] = s
            s.valueChanged.connect(lambda val, k=key: self._brand_set(k, val))
            r.addWidget(lb)
            r.addWidget(s, 1)
            col.addLayout(r)
        g.addLayout(col, 0, 0)
        self.preview = BrandPreview()
        self.preview.set_brand(self.brand)
        g.addWidget(self.preview, 0, 1, Qt.AlignTop)
        g.setColumnStretch(0, 1)
        lay.addLayout(g)
        lay.addWidget(self._cap("Intro clip (plays before every video)"))
        lay.addLayout(self._file_row("intro", "Choose an intro clip", "Video (*.mp4 *.mov *.mkv *.m4v *.webm)"))
        lay.addWidget(self._cap("Outro clip (plays after every video)"))
        lay.addLayout(self._file_row("outro", "Choose an outro clip", "Video (*.mp4 *.mov *.mkv *.m4v *.webm)"))
        lay.addWidget(self._cap("Brand colours and typeface for new titles"))
        row = QHBoxLayout()
        self.swatches = []
        for i in range(3):
            b = QPushButton()
            b.setFixedSize(40, 28)
            b.setAccessibleName(t("Brand colour") + f" {i + 1}")
            b.clicked.connect(lambda _=False, i=i: self._pick_colour(i))
            self.swatches.append(b)
            row.addWidget(b)
        row.addSpacing(14)
        self.font_lb = QLabel()
        self.font_lb.setObjectName("muted")
        row.addWidget(self.font_lb, 1)
        take = QPushButton(t("Use my last title's typeface"))
        take.clicked.connect(self._take_font)
        row.addWidget(take)
        lay.addLayout(row)
        self._paint_swatches()
        lay.addWidget(self._note("In Max, Export has Add my brand: the logo goes on the video and the intro and outro "
                                 "around it. New titles start in the first brand colour and your typeface."))

    def _brand_set(self, k, v):
        self.brand[k] = v
        self._save_brand()

    def _save_brand(self):
        self.kits[self.kit_active] = dict(self.brand)
        B.save_kits(self.store, self.kit_active, self.kits)
        self.preview.set_brand(self.brand)

    # several kits: one per client
    def _kit_fill(self):
        self.kit_box.blockSignals(True)
        self.kit_box.clear()
        self.kit_box.addItems(list(self.kits))
        self.kit_box.setCurrentText(self.kit_active)
        self.kit_box.blockSignals(False)

    def _kit_pick(self, name):
        if name not in self.kits:
            return
        self.kit_active = name
        self.brand = dict(self.kits[name])
        B.save_kits(self.store, self.kit_active, self.kits)
        self.corner.setIndex(B.CORNERS.index(self.brand["corner"]))
        for k, sl in self._sliders.items():
            sl.setValue(self.brand[k], emit=False)
        for show in self._shows:
            show()
        self._paint_swatches()
        self.preview.set_brand(self.brand)

    def _kit_new(self):
        if len(self.kits) >= B.MAX_KITS:
            return
        name, ok = QInputDialog.getText(self, t("New kit"), t("Client or brand name"))
        name = B.kit_name(name)
        if ok and name and name not in self.kits:
            self.kits[name] = dict(B.BRAND_DEFAULT)
            self.kit_active = name
            self._kit_fill()
            self._kit_pick(name)

    def _kit_rename(self):
        name, ok = QInputDialog.getText(self, t("Rename"), t("Client or brand name"), text=self.kit_active)
        name = B.kit_name(name)
        if ok and name and name not in self.kits:
            self.kits = {(name if k == self.kit_active else k): v for k, v in self.kits.items()}
            self.kit_active = name
            B.save_kits(self.store, self.kit_active, self.kits)
            self._kit_fill()

    def _kit_delete(self):
        if len(self.kits) < 2:
            self.w.toast.say(t("Keep at least one kit."), "info")
            return
        if QMessageBox.question(self, "Steady", t("Delete this kit?")) != QMessageBox.Yes:
            return
        self.kits.pop(self.kit_active, None)
        self.kit_active = next(iter(self.kits))
        self._kit_fill()
        self._kit_pick(self.kit_active)

    def _paint_swatches(self):
        for b, c in zip(self.swatches, self.brand["colors"] + ["#ffffff"] * 3):
            b.setStyleSheet(f"QPushButton {{ background:{c}; border:1px solid {T.LINE2}; border-radius:6px; }}")
        self.font_lb.setText(t("Typeface") + ": " + (self.brand["font"] or t("Steady's default")))

    def _pick_colour(self, i):
        cols = (self.brand["colors"] + ["#ffffff"] * 3)[:3]
        c = QColorDialog.getColor(QColor(cols[i]), self, t("Brand colour"))
        if c.isValid():
            cols[i] = c.name()
            self.brand["colors"] = cols
            self._save_brand()
            self._paint_swatches()

    def _take_font(self):
        texts = self.w.project.texts
        if not texts:
            self.w.toast.say(t("Add a title first, set its typeface, then try again."), "info")
            return
        self.brand["font"] = texts[-1].family
        self._save_brand()
        self._paint_swatches()

    # ------------------------------------------------------------ templates
    def _templates(self, lay):
        lay.addWidget(self._note("A template keeps a whole edit: stabilise, look, frame, effects, sound and the titles "
                                 "with their style. Apply it to the open video and only the footage changes."))
        row = QHBoxLayout()
        self.tname = QLineEdit()
        self.tname.setPlaceholderText(t("Template name, for example Weekly podcast"))
        save = QPushButton(t("Save this edit as a template"))
        save.setObjectName("primary")
        save.clicked.connect(self._tsave)
        save.setEnabled(bool(self.w.project.clusters))
        row.addWidget(self.tname, 1)
        row.addWidget(save)
        lay.addLayout(row)
        self.tlist = QListWidget()
        self.tlist.setMinimumHeight(220)
        lay.addWidget(self.tlist, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.t_apply = QPushButton(t("Apply to the open video"))
        self.t_apply.clicked.connect(self._tapply)
        self.t_del = QPushButton(t("Delete"))
        self.t_del.clicked.connect(self._tdel)
        row.addWidget(self.t_del)
        row.addWidget(self.t_apply)
        lay.addLayout(row)
        self.tlist.currentRowChanged.connect(lambda _i: self._tbuttons())
        self._tfill()

    def _tfill(self):
        self.tlist.clear()
        for name, path, saved in B.list_templates():
            it = QListWidgetItem(f"{name}    {saved}")
            it.setData(Qt.UserRole, path)
            self.tlist.addItem(it)
        if not self.tlist.count():
            it = QListWidgetItem(t("No templates yet. Edit a video the way you like, name it above and save."))
            it.setFlags(Qt.NoItemFlags)
            self.tlist.addItem(it)
        self._tbuttons()

    def _tsel(self):
        it = self.tlist.currentItem()
        return it.data(Qt.UserRole) if it is not None else None

    def _tbuttons(self):
        p = self._tsel()
        self.t_apply.setEnabled(bool(p) and bool(self.w.project.clusters) and not self.w.is_photo())
        self.t_del.setEnabled(bool(p))

    def _tsave(self):
        name = self.tname.text().strip()
        if not name:
            self.tname.setFocus()
            return
        self.w.save_template(name)
        self.tname.clear()
        self._tfill()

    def _tapply(self):
        p = self._tsel()
        if p and self.w.apply_template(p):
            self.accept()

    def _tdel(self):
        p = self._tsel()
        if p and QMessageBox.question(self, "Steady", t("Delete this template?")) == QMessageBox.Yes:
            try:
                os.remove(p)
            except OSError:
                pass
            self._tfill()

    # ------------------------------------------------------------ client review
    def _review(self, lay):
        lay.addWidget(self._note("A review copy is small and quick to send: REVIEW COPY across the picture, the client's "
                                 "name and the date at the top, running timecode at the bottom, so notes can say "
                                 "exactly where. A shot list (CSV, opens in Excel) comes with it for notes."))
        lay.addWidget(self._cap("Client"))
        self.client = QLineEdit(self.store.get("client_name") or "")
        self.client.setPlaceholderText(t("Client or company name"))
        self.client.textChanged.connect(lambda s: self.store.set("client_name", s.strip()))
        lay.addWidget(self.client)
        row = QHBoxLayout()
        row.addStretch(1)
        mk = QPushButton(t("Make a review copy of a video..."))
        mk.setObjectName("primary")
        mk.clicked.connect(self._make_review)
        row.addWidget(mk)
        lay.addLayout(row)
        lay.addWidget(self._note("Or tick Client review copy when you export: the copy is made from the finished video."))

    def _make_review(self):
        last = (getattr(self.w, "recent_out", None) or [""])[0]
        p, _ = QFileDialog.getOpenFileName(self, t("Choose the finished video"), last, "Video (*.mp4 *.mov *.mkv *.m4v)")
        if p:
            self.accept()
            self.w.make_review(p)

    # ------------------------------------------------------------ notes
    def _notes(self, lay):
        lay.addWidget(self._note("Client notes with the time they are about. Add one at the playhead, tick them off "
                                 "as you fix them. They go into the handover pack."))
        row = QHBoxLayout()
        self.nedit = QLineEdit()
        self.nedit.setPlaceholderText(t("For example: make the logo bigger here"))
        self.nedit.returnPressed.connect(self._nadd)
        add = QPushButton(t("Add at the playhead"))
        add.setObjectName("primary")
        add.clicked.connect(self._nadd)
        row.addWidget(self.nedit, 1)
        row.addWidget(add)
        lay.addLayout(row)
        self.nlist = QListWidget()
        self.nlist.setMinimumHeight(240)
        self.nlist.itemChanged.connect(self._ntick)
        self.nlist.itemDoubleClicked.connect(self._ngo)
        lay.addWidget(self.nlist, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        go = QPushButton(t("Go to the note"))
        go.clicked.connect(lambda: self._ngo(self.nlist.currentItem()))
        rm = QPushButton(t("Delete"))
        rm.clicked.connect(self._ndel)
        cp = QPushButton(t("Copy all"))
        cp.clicked.connect(self._ncopy)
        for b in (go, rm, cp):
            row.addWidget(b)
        lay.addLayout(row)
        self._nkey = self.w.project_key()[0] or ""
        self.notes = B.notes_of(self.store, self._nkey) if self._nkey else []
        self._nfill()

    def _nfill(self):
        self.nlist.blockSignals(True)
        self.nlist.clear()
        for i, n in enumerate(self.notes):
            it = QListWidgetItem(f"{B.tc(n['t'], 30)[:8]}   {n['text']}")
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n["done"] else Qt.Unchecked)
            it.setData(Qt.UserRole, i)
            self.nlist.addItem(it)
        if not self.notes:
            it = QListWidgetItem(t("No notes yet.") if self._nkey else t("Open a video first."))
            it.setFlags(Qt.NoItemFlags)
            self.nlist.addItem(it)
        self.nlist.blockSignals(False)

    def _nsave(self):
        if self._nkey:
            B.save_notes(self.store, self._nkey, self.notes)

    def _nadd(self):
        txt = self.nedit.text().strip()
        w = self.w
        if not txt or not self._nkey:
            return
        now = (w.cl.start + w.tl.value() / w.st.fps) if w.ready() else 0.0
        self.notes.append(dict(t=round(now, 2), text=txt[:500], done=False))
        self.notes.sort(key=lambda n: n["t"])
        self.nedit.clear()
        self._nsave()
        self._nfill()

    def _ntick(self, it):
        i = it.data(Qt.UserRole)
        if isinstance(i, int) and 0 <= i < len(self.notes):
            self.notes[i]["done"] = it.checkState() == Qt.Checked
            self._nsave()

    def _ngo(self, it):
        i = it.data(Qt.UserRole) if it is not None else None
        if isinstance(i, int) and 0 <= i < len(self.notes):
            self.w.on_seek(self.notes[i]["t"])

    def _ndel(self):
        it = self.nlist.currentItem()
        i = it.data(Qt.UserRole) if it is not None else None
        if isinstance(i, int) and 0 <= i < len(self.notes):
            self.notes.pop(i)
            self._nsave()
            self._nfill()

    def _ncopy(self):
        lines = [f"{B.tc(n['t'], 30)[:8]}  {n['text']}" + ("  [done]" if n["done"] else "") for n in self.notes]
        if lines:
            QApplication.clipboard().setText("\n".join(lines))
            self.w.toast.say(t("Copied"), "done")

    # ------------------------------------------------------------ handover
    def _handover(self, lay):
        lay.addWidget(self._note("One folder with everything a client or another editor needs: the project, every "
                                 "media file it uses, your finished videos, subtitles and the notes. Moves to any "
                                 "computer as it is."))
        self.h_zip = QCheckBox(t("Also pack it into one zip file"))
        self.h_zip.setChecked(bool(self.store.get("handover_zip")))
        self.h_zip.toggled.connect(lambda v: self.store.set("handover_zip", bool(v)))
        lay.addWidget(self.h_zip)
        outs = [o for o in (getattr(self.w, "recent_out", None) or []) if o and os.path.isfile(o)]
        self.h_info = QLabel(t("Finished videos to include: {n}").replace("{n}", str(len(outs))))
        self.h_info.setObjectName("muted")
        lay.addWidget(self.h_info)
        row = QHBoxLayout()
        row.addStretch(1)
        mk = QPushButton(t("Make the handover pack..."))
        mk.setObjectName("primary")
        mk.setEnabled(bool(self.w.project.clusters) and not self.w.is_photo())
        mk.clicked.connect(self._hmake)
        row.addWidget(mk)
        lay.addLayout(row)

    def _hmake(self):
        d = QFileDialog.getExistingDirectory(self, t("Where should the pack go?"),
                                             os.path.dirname(self.w.project.clusters[0].take.path))
        if d:
            self.accept()
            self.w.make_handover(d, self.h_zip.isChecked())

    # ------------------------------------------------------------ hours
    def _hours(self, lay):
        lay.addWidget(self._note("Time is counted only while Steady is in front and you are working: two minutes with "
                                 "no mouse or keys pauses it. It stays on this computer."))
        self.hlist = QListWidget()
        self.hlist.setMinimumHeight(220)
        lay.addWidget(self.hlist, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel(t("Rate per hour")))
        self.rate = QLineEdit(str(self.store.get("hour_rate") or ""))
        self.rate.setFixedWidth(90)
        self.rate.setPlaceholderText("0")
        self.cur = QLineEdit(self.store.get("currency") or "")
        self.cur.setFixedWidth(70)
        self.cur.setPlaceholderText("SAR")
        self.rate.textChanged.connect(lambda s: self.store.set("hour_rate", s.strip()))
        self.cur.textChanged.connect(lambda s: self.store.set("currency", s.strip()))
        row.addWidget(self.rate)
        row.addWidget(self.cur)
        row.addStretch(1)
        rs = QPushButton(t("Reset"))
        rs.clicked.connect(self._hreset)
        cp = QPushButton(t("Copy for invoice"))
        cp.setObjectName("primary")
        cp.clicked.connect(self._hcopy)
        row.addWidget(rs)
        row.addWidget(cp)
        lay.addLayout(row)
        self._hfill()

    def _hfill(self):
        self.hours = getattr(self.w, "hours", None) or B.Hours()     # the window's own counter: always current
        self.hlist.clear()
        for key, name, sec, last in self.hours.rows():
            m = int(round(sec / 60))
            it = QListWidgetItem(f"{name}    {m // 60} {t('h')} {m % 60:02d} {t('min')}    {last}")
            it.setData(Qt.UserRole, key)
            self.hlist.addItem(it)
        if not self.hlist.count():
            it = QListWidgetItem(t("Nothing yet. Open a video and edit: the time appears here."))
            it.setFlags(Qt.NoItemFlags)
            self.hlist.addItem(it)
        else:
            self.hlist.setCurrentRow(0)

    def _hrow(self):
        it = self.hlist.currentItem()
        k = it.data(Qt.UserRole) if it is not None else None
        return (k, self.hours.d.get(k)) if k in self.hours.d else (None, None)

    def _hcopy(self):
        k, e = self._hrow()
        if not k:
            return
        try:
            rate = float(self.rate.text().replace(",", ".") or 0)
        except ValueError:
            rate = 0.0
        q = max(0.25, -(-float(e["seconds"]) // 900) * 0.25)
        line = f"{t('Video editing')} - {e.get('name', '')}: {q:.2f} {t('h')}"
        if rate:
            cur = self.cur.text().strip()
            line += f" x {rate:g} {cur}".rstrip() + f" = {q * rate:,.2f} {cur}".rstrip()
        QApplication.clipboard().setText(line)
        self.w.toast.say(t("Copied") + ": " + line, "done")

    def _hreset(self):
        k, _e = self._hrow()
        if k and QMessageBox.question(self, "Steady", t("Reset the time for this project?")) == QMessageBox.Yes:
            self.hours.reset(k)
            self.hours.save()
            QTimer.singleShot(0, self._hfill)
